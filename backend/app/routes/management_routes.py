import base64
import io
import json
from datetime import datetime, timezone
import qrcode
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, verify_jwt_in_request
from app.extensions import db
from app.ledger.ledger_service import append_ledger_entry
from app.models import (
    Candidate,
    Election,
    ElectionCandidate,
    ElectionVoter,
    Manifesto,
    Organization,
    Vote,
    VoteReceipt,
    VoterIrisRecord,
)
from app.models.core_models import sync_election_status, to_utc_iso
from app.security.crypto_service import decrypt_ballot
from app.security.rbac import record_audit, require_roles, resolve_isolated_org_id

management_bp = Blueprint("management", __name__, url_prefix="/api")

VALID_VERIFICATION_MODES = {
    "EMAIL_OTP",
    "IRIS_BIOMETRIC",
}


def _parse_optional_datetime(raw):
    if not raw:
        return None
    val = str(raw).strip()
    if not val:
        return None
    if val.endswith("Z"):
        val = val[:-1] + "+00:00"
    dt = datetime.fromisoformat(val)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_expected_voters(raw):
    if raw is None or str(raw).strip() == "":
        return None
    try:
        num = int(raw)
        return num if num > 0 else None
    except (TypeError, ValueError):
        return None


def _serialize_election(el: Election) -> dict:
    sync_election_status(el)
    return {
        "id": el.id,
        "title": el.title,
        "status": el.status,
        "verification_mode": _normalize_mode(el.verification_mode),
        "end_time": to_utc_iso(el.end_time),
        "expected_voters": el.expected_voters,
    }


def _normalize_mode(mode: str) -> str:
    val = (mode or "EMAIL_OTP").strip().upper()
    if val in VALID_VERIFICATION_MODES:
        return val
    if "FACE" in val or "LIVENESS" in val or "IRIS" in val:
        return "IRIS_BIOMETRIC"
    return "EMAIL_OTP"


def _resolve_election_context(election_id=None, org_code: str = None):
    """
    Resolve target (organization, election):
    1. Explicit election_id query/body param (used by voter portal & shared links)
    2. Authenticated admin JWT organization_id (used by organizer dashboard)
    3. Explicit org_code or fallback to primary organization.
    """
    if election_id:
        el = db.session.get(Election, int(election_id))
        if el:
            org = db.session.get(Organization, el.organization_id)
            return org, el

    org = None
    try:
        verify_jwt_in_request(optional=True)
        claims = get_jwt() or {}
        tok_org_id = claims.get("organization_id")
        if tok_org_id:
            org = db.session.get(Organization, tok_org_id)
    except Exception:
        pass

    if not org and org_code:
        org = Organization.query.filter_by(code=org_code.strip().upper()).first()
    if not org:
        org = Organization.query.order_by(Organization.id.asc()).first()
    if not org:
        return None, None

    el = Election.query.filter_by(organization_id=org.id).order_by(Election.id.desc()).first()
    return org, el


def _serialize_candidate(cand: Candidate) -> dict:
    m = cand.manifesto
    return {
        "id": cand.candidate_code,
        "db_id": cand.id,
        "name": cand.full_name,
        "party": cand.party,
        "department": cand.department,
        "photo": cand.photo_data or "",
        "slogan": m.slogan if m else "",
        "bio": m.bio if m else "",
        "promises": json.loads(m.promises_json) if m and m.promises_json else [],
        "compare": json.loads(m.compare_json) if m and m.compare_json else {},
    }


# ---------------- ELECTIONS ----------------
@management_bp.get("/elections/list")
def list_public_elections():
    """Return active/recent elections so voters can pick one by title without typing codes."""
    elections = Election.query.order_by(Election.id.desc()).all()
    items = []
    for el in elections:
        org = db.session.get(Organization, el.organization_id)
        if not org or org.status != "ACTIVE":
            continue
        sync_election_status(el)
        items.append({
            "id": el.id,
            "election_id": el.id,
            "title": el.title,
            "status": el.status,
            "verification_mode": _normalize_mode(el.verification_mode),
            "end_time": to_utc_iso(el.end_time),
            "expected_voters": el.expected_voters,
            "host": org.name,
        })
    return jsonify({"elections": items}), 200


@management_bp.get("/elections/my")
@require_roles("admin")
def list_my_elections():
    """Return all elections owned by the authenticated user."""
    org_id = resolve_isolated_org_id()
    if not org_id:
        return jsonify({"error": "System scope required."}), 400
    elections = Election.query.filter_by(organization_id=org_id).order_by(Election.id.desc()).all()
    return jsonify({"elections": [_serialize_election(el) for el in elections]}), 200


@management_bp.post("/elections/create")
@require_roles("admin")
def create_new_election():
    """Create another election inside the authenticated user's workspace."""
    data = request.get_json(silent=True) or {}
    org_id = resolve_isolated_org_id(data.get("organization_id"))
    if not org_id:
        return jsonify({"error": "System organization scope missing."}), 400

    title = (data.get("title") or "").strip()
    status = (data.get("status") or "LIVE").strip().upper()
    verification_mode = _normalize_mode(data.get("verification_mode") or "EMAIL_OTP")
    try:
        end_time = _parse_optional_datetime(data.get("end_time"))
    except ValueError:
        return jsonify({"error": "Invalid end date/time format."}), 400
    expected_voters = _parse_expected_voters(data.get("expected_voters"))

    if not title:
        return jsonify({"error": "Election title is required."}), 400
    if status not in ("UPCOMING", "LIVE", "CLOSED"):
        status = "LIVE"

    el = Election(
        organization_id=org_id,
        title=title,
        status=status,
        verification_mode=verification_mode,
        end_time=end_time,
        expected_voters=expected_voters,
    )
    db.session.add(el)
    db.session.flush()

    append_ledger_entry(org_id, el.id, "ELECTION_CREATED", f"Created election '{title}' ({status}, {verification_mode})")
    record_audit("ELECTION_CREATED", f"Created election '{title}' (#{el.id})", org_id)
    db.session.commit()
    return jsonify({"election": _serialize_election(el)}), 201


@management_bp.get("/elections/active")
def get_active_election():
    el_id = request.args.get("election_id", type=int)
    org, election = _resolve_election_context(election_id=el_id, org_code=request.args.get("org_code"))
    if not org:
        return jsonify({"error": "Election system not initialized."}), 404
    if not election:
        return jsonify({"error": "No active election found."}), 404

    sync_election_status(election)
    links = ElectionCandidate.query.filter_by(election_id=election.id).all()
    cand_ids = [link.candidate_id for link in links]
    candidates = Candidate.query.filter(Candidate.id.in_(cand_ids)).all() if cand_ids else []

    my_elections = []
    try:
        verify_jwt_in_request(optional=True)
        claims = get_jwt() or {}
        if claims.get("organization_id") == org.id:
            own = Election.query.filter_by(organization_id=org.id).order_by(Election.id.desc()).all()
            my_elections = [_serialize_election(e) for e in own]
    except Exception:
        pass

    return jsonify({
        "organization_id": org.id,
        "election": _serialize_election(election),
        "my_elections": my_elections,
        "candidates": [_serialize_candidate(c) for c in candidates],
    }), 200


@management_bp.post("/elections/active")
@require_roles("admin")
def save_active_election():
    data = request.get_json(silent=True) or {}
    org_id = resolve_isolated_org_id(data.get("organization_id"))
    if not org_id:
        return jsonify({"error": "System organization scope missing."}), 400

    el_id = data.get("election_id")
    title = (data.get("title") or "").strip()
    status = (data.get("status") or "LIVE").strip().upper()
    verification_mode = (data.get("verification_mode") or "EMAIL_OTP").strip().upper()
    try:
        end_time = _parse_optional_datetime(data.get("end_time")) if "end_time" in data else "__KEEP__"
    except ValueError:
        return jsonify({"error": "Invalid end date/time format."}), 400
    expected_voters = _parse_expected_voters(data.get("expected_voters")) if "expected_voters" in data else "__KEEP__"

    if not title:
        return jsonify({"error": "Election title is required."}), 400
    if verification_mode not in VALID_VERIFICATION_MODES:
        return jsonify({"error": "Invalid verification mode."}), 400

    election = None
    if el_id:
        election = Election.query.filter_by(id=int(el_id), organization_id=org_id).first()
    if not election:
        election = Election.query.filter_by(organization_id=org_id).order_by(Election.id.desc()).first()

    if election:
        election.title = title
        election.status = status
        election.verification_mode = verification_mode
        if end_time != "__KEEP__":
            election.end_time = end_time
        if expected_voters != "__KEEP__":
            election.expected_voters = expected_voters
    else:
        election = Election(
            organization_id=org_id,
            title=title,
            status=status,
            verification_mode=verification_mode,
            end_time=None if end_time == "__KEEP__" else end_time,
            expected_voters=None if expected_voters == "__KEEP__" else expected_voters,
        )
        db.session.add(election)

    record_audit("ELECTION_SAVED", f"Election '{title}' ({status}, {verification_mode})", org_id)
    db.session.commit()

    return jsonify(_serialize_election(election)), 200


@management_bp.patch("/elections/<int:election_id>/status")
@require_roles("admin")
def update_election_status(election_id):
    org_id = resolve_isolated_org_id()
    election = Election.query.filter_by(id=election_id, organization_id=org_id).first()
    if not election:
        return jsonify({"error": "Election not found."}), 404

    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip().upper()
    if new_status not in ("UPCOMING", "LIVE", "CLOSED"):
        return jsonify({"error": "Status must be UPCOMING, LIVE, or CLOSED."}), 400

    election.status = new_status
    record_audit("ELECTION_STATUS_CHANGED", f"Election #{election.id} set to {new_status}", org_id)
    db.session.commit()
    return jsonify({"id": election.id, "status": election.status}), 200


# ---------------- CANDIDATES & MANIFESTOS ----------------
@management_bp.get("/candidates")
def list_candidates():
    el_id = request.args.get("election_id", type=int)
    org, election = _resolve_election_context(election_id=el_id, org_code=request.args.get("org_code"))
    if not org:
        return jsonify({"error": "System organization not found."}), 404
    if election:
        links = ElectionCandidate.query.filter_by(election_id=election.id).all()
        cand_ids = [link.candidate_id for link in links]
        cands = Candidate.query.filter(Candidate.id.in_(cand_ids)).order_by(Candidate.id.asc()).all() if cand_ids else []
    else:
        cands = Candidate.query.filter_by(organization_id=org.id).order_by(Candidate.id.asc()).all()
    return jsonify({"candidates": [_serialize_candidate(c) for c in cands]}), 200


@management_bp.post("/candidates")
@require_roles("admin")
def upsert_candidate():
    data = request.get_json(silent=True) or {}
    org_id = resolve_isolated_org_id(data.get("organization_id"))
    if not org_id:
        return jsonify({"error": "Organization scope required."}), 400

    code = (data.get("id") or data.get("candidate_code") or "").strip().upper()
    name = (data.get("name") or "").strip()
    party = (data.get("party") or "").strip() or "Independent"
    dept = (data.get("department") or "Student Representative").strip()
    slogan = (data.get("slogan") or "Committed to Campus Excellence").strip()
    bio = (data.get("bio") or "").strip()
    promises = data.get("promises") or []
    compare = data.get("compare") or {}
    photo_data = data.get("photo")
    clear_photo = bool(data.get("clear_photo"))

    if not name:
        return jsonify({"error": "Candidate name is required."}), 400
    if not code:
        count = Candidate.query.filter_by(organization_id=org_id).count()
        code = f"CAND-{101 + count}"

    cand = Candidate.query.filter_by(organization_id=org_id, candidate_code=code).first()
    if cand:
        cand.full_name = name
        cand.party = party
        cand.department = dept
        if clear_photo:
            cand.photo_data = None
        elif photo_data:
            cand.photo_data = photo_data
        if cand.manifesto:
            cand.manifesto.slogan = slogan
            cand.manifesto.bio = bio
            cand.manifesto.promises_json = json.dumps(promises)
            cand.manifesto.compare_json = json.dumps(compare)
    else:
        cand = Candidate(
            organization_id=org_id,
            candidate_code=code,
            full_name=name,
            party=party,
            department=dept,
            photo_data=photo_data if photo_data else None,
        )
        db.session.add(cand)
        db.session.flush()
        db.session.add(
            Manifesto(
                candidate_id=cand.id,
                slogan=slogan,
                bio=bio,
                promises_json=json.dumps(promises),
                compare_json=json.dumps(compare),
            )
        )

    election_id = data.get("election_id")
    target_el = (
        Election.query.filter_by(id=int(election_id), organization_id=org_id).first()
        if election_id
        else Election.query.filter_by(organization_id=org_id).order_by(Election.id.desc()).first()
    )
    if target_el and not ElectionCandidate.query.filter_by(election_id=target_el.id, candidate_id=cand.id).first():
        db.session.add(ElectionCandidate(election_id=target_el.id, candidate_id=cand.id))

    record_audit("CANDIDATE_SAVED", f"Saved candidate {code} ({name})", org_id)
    db.session.commit()
    return jsonify({"candidate": _serialize_candidate(cand)}), 201


@management_bp.delete("/candidates/<candidate_code>")
@require_roles("admin")
def delete_candidate(candidate_code):
    org_id = resolve_isolated_org_id()
    el_id = request.args.get("election_id", type=int)
    cand = Candidate.query.filter_by(organization_id=org_id, candidate_code=candidate_code.upper()).first()
    if not cand:
        return jsonify({"error": "Candidate not found."}), 404

    links = (
        ElectionCandidate.query.filter_by(election_id=el_id, candidate_id=cand.id).all()
        if el_id
        else ElectionCandidate.query.filter_by(candidate_id=cand.id).all()
    )
    for link in links:
        votes = Vote.query.filter_by(election_id=link.election_id).all()
        for v in votes:
            try:
                if decrypt_ballot(v.encrypted_ballot).get("candidate_code") == cand.candidate_code:
                    return jsonify({
                        "error": f"Cannot delete {cand.candidate_code}: votes already recorded. Clear Test Votes first if restarting."
                    }), 409
            except Exception:
                pass

    if el_id:
        ElectionCandidate.query.filter_by(election_id=el_id, candidate_id=cand.id).delete()
        if not ElectionCandidate.query.filter_by(candidate_id=cand.id).first():
            db.session.delete(cand)
    else:
        ElectionCandidate.query.filter_by(candidate_id=cand.id).delete()
        db.session.delete(cand)

    record_audit("CANDIDATE_DELETED", f"Deleted candidate {candidate_code.upper()}", org_id)
    db.session.commit()
    return jsonify({"message": f"Candidate {candidate_code.upper()} deleted."}), 200


@management_bp.put("/candidates/<candidate_code>/manifesto")
@require_roles("admin")
def update_manifesto(candidate_code):
    org_id = resolve_isolated_org_id()
    cand = Candidate.query.filter_by(organization_id=org_id, candidate_code=candidate_code.upper()).first()
    if not cand or not cand.manifesto:
        return jsonify({"error": "Candidate manifesto not found."}), 404

    data = request.get_json(silent=True) or {}
    if "party" in data:
        cand.party = (data["party"] or "").strip() or "Independent"
    if data.get("department"):
        cand.department = data["department"].strip()
    if data.get("slogan"):
        cand.manifesto.slogan = data["slogan"].strip()
    if "bio" in data:
        cand.manifesto.bio = (data["bio"] or "").strip()
    if "promises" in data:
        cand.manifesto.promises_json = json.dumps(data["promises"])
    if "compare" in data:
        cand.manifesto.compare_json = json.dumps(data["compare"])

    record_audit("MANIFESTO_UPDATED", f"Manifesto updated for {cand.candidate_code}", org_id)
    db.session.commit()
    return jsonify({"candidate": _serialize_candidate(cand)}), 200


# ---------------- IRIS BIOMETRIC LOCKS (ADMIN VIEW & RESET) ----------------
@management_bp.get("/iris-records")
@require_roles("admin")
def list_iris_records():
    """List saved biometric (IRIS & FACE) vote locks for the organizer's election."""
    org_id = resolve_isolated_org_id(request.args.get("organization_id", type=int))
    el_id = request.args.get("election_id", type=int)
    if not org_id:
        return jsonify({"error": "System scope required."}), 400

    query = VoterIrisRecord.query.filter_by(organization_id=org_id)
    if el_id:
        query = query.filter_by(election_id=el_id)
    records = query.order_by(VoterIrisRecord.id.desc()).all()

    items = []
    for r in records:
        try:
            dims = len(json.loads(r.iris_vector_json))
        except (TypeError, ValueError):
            dims = 0
        b_type = (getattr(r, "biometric_type", None) or "IRIS").upper()
        tag = f"{b_type}-{(r.iris_token_id or str(r.id))[:8].upper()}"
        items.append({
            "id": r.id,
            "election_id": r.election_id,
            "biometric_type": b_type,
            "tag": tag,
            "vector_dims": dims,
            "voted_at": to_utc_iso(r.voted_at),
        })

    return jsonify({"records": items}), 200


@management_bp.delete("/iris-records/<int:record_id>")
@require_roles("admin")
def delete_iris_record(record_id):
    """Delete one saved iris vote lock so that voter can scan and vote again."""
    org_id = resolve_isolated_org_id(request.args.get("organization_id", type=int))
    if not org_id:
        return jsonify({"error": "System scope required."}), 400

    rec = VoterIrisRecord.query.filter_by(id=record_id, organization_id=org_id).first()
    if not rec:
        return jsonify({"error": "Iris record not found."}), 404

    db.session.delete(rec)
    record_audit("IRIS_LOCK_DELETED", f"Deleted iris vote lock #{record_id}", org_id)
    db.session.commit()
    return jsonify({"message": f"Iris lock #{record_id} deleted. Voter can now vote again."}), 200


@management_bp.delete("/iris-records")
@require_roles("admin")
def clear_iris_records():
    """Clear all saved biometric locks for the organizer's selected election or workspace."""
    org_id = resolve_isolated_org_id(request.args.get("organization_id", type=int))
    el_id = request.args.get("election_id", type=int)
    if not org_id:
        return jsonify({"error": "System scope required."}), 400

    query = VoterIrisRecord.query.filter_by(organization_id=org_id)
    if el_id:
        query = query.filter_by(election_id=el_id)
    deleted = query.delete()
    record_audit("IRIS_LOCKS_CLEARED", f"Cleared {deleted} biometric lock(s)", org_id)
    db.session.commit()
    return jsonify({"deleted": deleted, "message": f"Cleared {deleted} biometric lock(s)."}), 200


@management_bp.post("/elections/reset-votes")
@require_roles("admin")
def reset_election_votes():
    """Clear all cast votes, receipts, voter locks, and iris locks for a fresh election round."""
    org_id = resolve_isolated_org_id()
    if not org_id:
        return jsonify({"error": "System scope required."}), 400

    data = request.get_json(silent=True) or {}
    el_id = data.get("election_id") or request.args.get("election_id", type=int)
    election = (
        Election.query.filter_by(id=int(el_id), organization_id=org_id).first()
        if el_id
        else Election.query.filter_by(organization_id=org_id).order_by(Election.id.desc()).first()
    )
    if not election:
        return jsonify({"error": "No active election found."}), 404

    votes_del = Vote.query.filter_by(election_id=election.id).delete()
    receipts_del = VoteReceipt.query.filter_by(election_id=election.id).delete()
    voters_del = ElectionVoter.query.filter_by(election_id=election.id).delete()
    iris_del = VoterIrisRecord.query.filter_by(election_id=election.id).delete()

    summary = f"Reset election '{election.title}': cleared {votes_del} vote(s), {voters_del} OTP lock(s), {iris_del} iris lock(s)"
    append_ledger_entry(org_id, election.id, "ELECTION_VOTES_RESET", summary)
    record_audit("ELECTION_VOTES_RESET", summary, org_id)
    db.session.commit()
    return jsonify({
        "message": "Election reset complete! Ready for a fresh round with 0 votes.",
        "cleared": {
            "votes": votes_del,
            "receipts": receipts_del,
            "otp_locks": voters_del,
            "iris_locks": iris_del,
        },
    }), 200


@management_bp.get("/elections/qr")
def get_election_qr():
    """Generate a QR code PNG data URL for any shareable voting link."""
    target_url = (request.args.get("url") or "").strip()
    el_id = request.args.get("election_id", type=int)
    if not target_url:
        base = request.host_url.rstrip("/")
        target_url = f"{base}/vote?election_id={el_id}" if el_id else f"{base}/vote"
    img = qrcode.make(target_url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
    return jsonify({"url": target_url, "qr_image": f"data:image/png;base64,{b64}"}), 200
