import secrets
from flask import Blueprint, jsonify, request
from app.ai.anomaly_detector import scan_election_anomalies
from app.extensions import db
from app.ledger.ledger_service import append_ledger_entry
from app.models import (
    Candidate,
    Election,
    ElectionVoter,
    OfflineSyncLog,
    SecurityAlert,
    Vote,
    VoteReceipt,
    Voter,
)
from app.models.core_models import to_utc_iso, utc_now
from app.security.crypto_service import encrypt_ballot
from app.security.rbac import record_audit, require_roles, resolve_isolated_org_id

ai_offline_bp = Blueprint("ai_offline", __name__, url_prefix="/api")


# ---------------- AI ANOMALY ALERTS ----------------
@ai_offline_bp.get("/ai/alerts")
@require_roles("admin")
def list_security_alerts():
    org_id = resolve_isolated_org_id()
    el_id = request.args.get("election_id", type=int)
    query = SecurityAlert.query
    if org_id is not None:
        query = query.filter_by(organization_id=org_id)
    if el_id:
        query = query.filter_by(election_id=el_id)
    alerts = query.order_by(SecurityAlert.id.desc()).all()

    return jsonify({
        "alerts": [
            {
                "id": a.id,
                "severity": a.severity,
                "alert_type": a.alert_type,
                "description": a.description,
                "risk_score": a.risk_score,
                "is_resolved": a.is_resolved,
                "created_at": to_utc_iso(a.created_at),
            }
            for a in alerts
        ]
    }), 200


@ai_offline_bp.post("/ai/scan")
@require_roles("admin")
def run_ai_scan():
    org_id = resolve_isolated_org_id()
    if not org_id:
        return jsonify({"error": "Organization scope required."}), 400
    data = request.get_json(silent=True) or {}
    el_id = data.get("election_id")
    election = (
        Election.query.filter_by(id=int(el_id), organization_id=org_id).first()
        if el_id
        else Election.query.filter_by(organization_id=org_id).order_by(Election.id.desc()).first()
    )
    alerts = scan_election_anomalies(org_id, election.id if election else None)
    record_audit("AI_ANOMALY_SCAN", f"AI scan completed ({len(alerts)} alerts)", org_id)
    db.session.commit()
    return jsonify({"alerts": alerts, "total": len(alerts)}), 200


@ai_offline_bp.patch("/ai/alerts/<int:alert_id>/resolve")
@require_roles("admin")
def resolve_security_alert(alert_id):
    org_id = resolve_isolated_org_id()
    query = SecurityAlert.query.filter_by(id=alert_id)
    if org_id is not None:
        query = query.filter_by(organization_id=org_id)
    alert = query.first()
    if not alert:
        return jsonify({"error": "Security alert not found."}), 404

    alert.is_resolved = not alert.is_resolved
    record_audit("ALERT_REVIEWED", f"Alert #{alert.id} resolved={alert.is_resolved}", alert.organization_id)
    db.session.commit()
    return jsonify({"id": alert.id, "is_resolved": alert.is_resolved}), 200


# ---------------- CONTROLLED OFFLINE SYNC ----------------
@ai_offline_bp.get("/offline/logs")
@require_roles("admin")
def list_offline_logs():
    org_id = resolve_isolated_org_id()
    el_id = request.args.get("election_id", type=int)
    query = OfflineSyncLog.query
    if org_id is not None:
        query = query.filter_by(organization_id=org_id)
    if el_id:
        query = query.filter_by(election_id=el_id)
    logs = query.order_by(OfflineSyncLog.id.desc()).all()

    return jsonify({
        "logs": [
            {
                "id": l.id,
                "batch_code": l.batch_code,
                "booth_name": l.booth_name,
                "packet_count": l.packet_count,
                "status": l.status,
                "conflict_notes": l.conflict_notes,
                "synced_at": to_utc_iso(l.synced_at),
            }
            for l in logs
        ]
    }), 200


@ai_offline_bp.post("/offline/sync")
@require_roles("admin")
def sync_offline_packets():
    """
    Reconcile controlled offline booth ballot packets with conflict checks:
    rejects duplicate voters who already cast a ballot online or earlier.
    """
    data = request.get_json(silent=True) or {}
    org_id = resolve_isolated_org_id(data.get("organization_id"))
    booth_name = (data.get("booth_name") or "Offline Booth A").strip()
    packets = data.get("packets") or []

    if not org_id:
        return jsonify({"error": "Organization scope required."}), 400
    if not isinstance(packets, list) or len(packets) == 0:
        return jsonify({"error": "At least one offline packet is required."}), 400

    el_id = data.get("election_id")
    election = (
        Election.query.filter_by(id=int(el_id), organization_id=org_id, status="LIVE").first()
        if el_id
        else Election.query.filter_by(organization_id=org_id, status="LIVE").order_by(Election.id.desc()).first()
    )
    if not election:
        return jsonify({"error": "No LIVE election available for offline sync."}), 404

    accepted = 0
    conflicts = []

    for pkt in packets:
        v_id = (pkt.get("voter_identifier") or "").strip()
        c_code = (pkt.get("candidate_code") or "").strip().upper()
        if not v_id or not c_code:
            conflicts.append("Missing voter_identifier or candidate_code")
            continue

        cand = Candidate.query.filter_by(organization_id=org_id, candidate_code=c_code).first()
        if not cand:
            conflicts.append(f"Invalid candidate {c_code}")
            continue

        voter = Voter.query.filter_by(organization_id=org_id, voter_identifier=v_id).first()
        if not voter:
            voter = Voter(organization_id=org_id, voter_identifier=v_id, full_name=v_id, is_eligible=True)
            db.session.add(voter)
            db.session.flush()

        ev = ElectionVoter.query.filter_by(election_id=election.id, voter_id=voter.id).first()
        if ev and ev.has_voted:
            conflicts.append(f"Duplicate vote blocked for {v_id}")
            continue
        if not ev:
            ev = ElectionVoter(election_id=election.id, voter_id=voter.id, has_voted=True, voted_at=utc_now())
            db.session.add(ev)
        else:
            ev.has_voted = True
            ev.voted_at = utc_now()

        token, b_hash = encrypt_ballot(election.id, cand.candidate_code)
        db.session.add(Vote(election_id=election.id, encrypted_ballot=token, ballot_hash=b_hash))
        rcpt = f"OX7-OFF-{secrets.token_hex(3).upper()}"
        db.session.add(VoteReceipt(election_id=election.id, receipt_code=rcpt, ballot_hash=b_hash))
        accepted += 1

    batch_code = f"SYNC-{secrets.token_hex(3).upper()}"
    status = "CONFLICT" if conflicts and accepted == 0 else ("SYNCED" if not conflicts else "CONFLICT")
    notes = "; ".join(conflicts)[:250] if conflicts else "Clean offline sync with zero conflicts."

    log = OfflineSyncLog(
        organization_id=org_id,
        election_id=election.id,
        batch_code=batch_code,
        booth_name=booth_name,
        packet_count=accepted,
        status=status,
        conflict_notes=notes,
    )
    db.session.add(log)
    append_ledger_entry(org_id, election.id, "OFFLINE_SYNC", f"{batch_code}: {accepted} synced from {booth_name}")
    record_audit("OFFLINE_SYNC", f"{batch_code} accepted={accepted}, conflicts={len(conflicts)}", org_id)
    db.session.commit()

    return jsonify({
        "batch_code": batch_code,
        "accepted_votes": accepted,
        "conflicts": conflicts,
        "status": status,
    }), 201