import base64
import io
import json
import secrets
import qrcode
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt
from app.extensions import db
from app.ledger.ledger_service import append_ledger_entry
from app.models import (
    AuditLog,
    Candidate,
    Election,
    ElectionCandidate,
    ElectionVoter,
    Organization,
    SecurityAlert,
    Vote,
    VoteReceipt,
    VoterIrisRecord,
)
from app.models.core_models import sync_election_status, to_utc_iso, utc_now
from app.security.crypto_service import decrypt_ballot, encrypt_ballot
from app.security.rbac import record_audit, require_roles
from app.verification.iris_service import find_duplicate_iris, normalize_iris_vector

voting_bp = Blueprint("voting", __name__, url_prefix="/api")


def _generate_qr_base64(payload) -> str:
    qr_text = payload if isinstance(payload, str) else json.dumps(payload)
    img = qrcode.make(qr_text)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
    return f"data:image/png;base64,{b64}"


@voting_bp.post("/vote")
@voting_bp.post("/voting/cast")
@require_roles("voter")
def cast_vote():
    """
    Cast an encrypted anonymous ballot.
    Supports Email OTP voters (ElectionVoter.has_voted) and Iris Biometric voters
    (saves normalized iris vector in VoterIrisRecord upon vote submission).
    """
    claims = get_jwt()
    election_id = claims.get("election_id")
    voter_id = claims.get("voter_id")
    iris_token_id = claims.get("iris_token_id")
    org_id = claims.get("organization_id")
    method = claims.get("verification_method") or ""

    data = request.get_json(silent=True) or {}
    candidate_code = (data.get("candidate_id") or data.get("candidate_code") or "").strip().upper()
    if not candidate_code:
        return jsonify({"error": "Candidate ID is required."}), 400

    election = db.session.get(Election, election_id)
    if not election or sync_election_status(election) or election.status != "LIVE":
        return jsonify({"error": "Election is not currently LIVE."}), 403

    cand = Candidate.query.filter_by(organization_id=org_id, candidate_code=candidate_code).first()
    if not cand or not ElectionCandidate.query.filter_by(election_id=election.id, candidate_id=cand.id).first():
        return jsonify({"error": "Selected candidate is not part of this election."}), 404

    now_ts = utc_now()
    bio_type = "FACE" if method == "FACE_RECOGNITION" else "IRIS"
    raw_iris = (
        data.get("face_vector")
        if bio_type == "FACE" and data.get("face_vector") is not None
        else data.get("iris_vector")
    )
    normalized_iris = None

    if method in ("IRIS_BIOMETRIC", "FACE_RECOGNITION") or iris_token_id:
        if not iris_token_id:
            return jsonify({"error": "Invalid biometric session token."}), 403
        if VoterIrisRecord.query.filter_by(iris_token_id=iris_token_id).first():
            return jsonify({"error": "One Person, One Vote: Ballot already cast for this biometric session."}), 403
        try:
            normalized_iris = normalize_iris_vector(raw_iris)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        # Re-check cosine similarity right before storing vote to block race duplicates
        dup_thresh = 0.78 if bio_type == "FACE" else 0.65
        match = find_duplicate_iris(election.id, normalized_iris, threshold=dup_thresh, biometric_type=bio_type)
        if match:
            desc = (
                f"Duplicate {'face' if bio_type == 'FACE' else 'iris'} blocked during ballot submit ({match['similarity_percent']}% similarity; "
                f"original vote at {match['original_vote_timestamp']})"
            )
            db.session.add(
                AuditLog(
                    organization_id=org_id,
                    actor_user_id=None,
                    actor_role="voter",
                    action="FACE_DUPLICATE_BLOCKED" if bio_type == "FACE" else "IRIS_DUPLICATE_BLOCKED",
                    details=desc[:255],
                )
            )
            db.session.add(
                SecurityAlert(
                    organization_id=org_id,
                    election_id=election.id,
                    severity="HIGH",
                    alert_type="FACE_DUPLICATE_ATTEMPT" if bio_type == "FACE" else "IRIS_DUPLICATE_ATTEMPT",
                    description=desc[:255],
                    risk_score=0.95,
                    is_resolved=False,
                )
            )
            db.session.commit()
            return jsonify({
                "duplicate": True,
                "error": "DUPLICATE DETECTED — Already voted",
                "similarity": match["similarity"],
                "similarity_percent": match["similarity_percent"],
                "original_vote_timestamp": match["original_vote_timestamp"],
            }), 409
    else:
        ev = ElectionVoter.query.filter_by(election_id=election.id, voter_id=voter_id).first()
        if not ev:
            return jsonify({"error": "Voter record not registered for this election."}), 403
        if ev.has_voted:
            return jsonify({"error": "One Person, One Vote: Ballot already cast."}), 403
        ev.has_voted = True
        ev.voted_at = now_ts

    # Save normalized biometric vector (IRIS or FACE) separated from ballot choice
    if normalized_iris is not None:
        db.session.add(
            VoterIrisRecord(
                organization_id=org_id,
                election_id=election.id,
                iris_token_id=iris_token_id,
                biometric_type=bio_type,
                iris_vector_json=json.dumps(normalized_iris),
                voted_at=now_ts,
            )
        )

    # Store encrypted anonymous ballot (zero voter_id or iris_vector column)
    encrypted_token, ballot_hash = encrypt_ballot(election.id, cand.candidate_code)
    db.session.add(
        Vote(
            election_id=election.id,
            encrypted_ballot=encrypted_token,
            ballot_hash=ballot_hash,
        )
    )

    # Issue anonymous receipt & QR code (zero candidate choice & zero voter_id)
    receipt_code = f"OX7-RCPT-{secrets.token_hex(4).upper()}"
    receipt = VoteReceipt(
        election_id=election.id,
        receipt_code=receipt_code,
        ballot_hash=ballot_hash,
    )
    db.session.add(receipt)

    # Append proof event to tamper-evident ledger
    append_ledger_entry(
        org_id,
        election.id,
        "BALLOT_CAST",
        f"Anonymous encrypted ballot anchored ({receipt_code})",
    )
    record_audit("BALLOT_CAST", f"Ballot receipt {receipt_code} issued", org_id)
    db.session.commit()

    base_url = (request.host_url or "").rstrip("/")
    verify_url = (
        f"{base_url}/pages/receipts/receipt.html?code={receipt_code}"
        if base_url
        else ""
    )
    qr_payload = verify_url or {
        "platform": "OX-SMARTVOTE",
        "receipt_code": receipt_code,
        "ballot_hash": ballot_hash[:24],
    }
    qr_data_url = _generate_qr_base64(qr_payload)

    return jsonify({
        "message": "Encrypted ballot recorded anonymously.",
        "receipt": {
            "receipt_code": receipt_code,
            "ballot_hash": ballot_hash,
            "election_title": election.title,
            "issued_at": to_utc_iso(receipt.issued_at),
            "status": "RECORDED_ANONYMOUSLY",
            "verify_url": verify_url,
            "qr_image": qr_data_url,
        },
    }), 201


@voting_bp.get("/receipts/verify/<receipt_code>")
def verify_receipt(receipt_code):
    """Public verification that a receipt exists in the ballot box (never reveals choice)."""
    code = receipt_code.strip().upper()
    receipt = VoteReceipt.query.filter_by(receipt_code=code).first()
    if not receipt:
        return jsonify({"error": f"Receipt '{code}' not found."}), 404

    vote_exists = Vote.query.filter_by(
        election_id=receipt.election_id, ballot_hash=receipt.ballot_hash
    ).first() is not None
    election = db.session.get(Election, receipt.election_id)

    return jsonify({
        "verified": vote_exists,
        "receipt_code": receipt.receipt_code,
        "ballot_hash": receipt.ballot_hash,
        "election_title": election.title if election else "",
        "issued_at": to_utc_iso(receipt.issued_at),
        "status": "VERIFIED_ANONYMOUS_INCLUSION" if vote_exists else "HASH_MISSING",
    }), 200


@voting_bp.get("/results")
@voting_bp.get("/results/<org_code>")
def get_election_results(org_code=None):
    """Decrypt anonymous ballots only in aggregate to compute candidate standings."""
    el_id = request.args.get("election_id", type=int)
    election = None
    org = None

    if el_id:
        election = db.session.get(Election, el_id)
        if election:
            org = db.session.get(Organization, election.organization_id)
    if not election:
        if org_code:
            org = Organization.query.filter_by(code=org_code.strip().upper()).first()
        if not org:
            org = Organization.query.order_by(Organization.id.asc()).first()
        if org:
            election = Election.query.filter_by(organization_id=org.id).order_by(Election.id.desc()).first()

    if not org:
        return jsonify({"error": "Election system not found."}), 404
    if not election:
        return jsonify({"error": "No election found."}), 404

    sync_election_status(election)
    links = ElectionCandidate.query.filter_by(election_id=election.id).all()
    candidates = Candidate.query.filter(Candidate.id.in_([l.candidate_id for l in links])).all() if links else []

    counts = {c.candidate_code: 0 for c in candidates}
    hour_buckets = {}
    votes = Vote.query.filter_by(election_id=election.id).order_by(Vote.cast_at.asc()).all()
    for v in votes:
        data = decrypt_ballot(v.encrypted_ballot)
        code = data.get("candidate_code")
        if code in counts:
            counts[code] += 1
        if v.cast_at:
            bucket_dt = v.cast_at.replace(minute=0, second=0, microsecond=0)
            bucket_key = to_utc_iso(bucket_dt)
            hour_buckets[bucket_key] = hour_buckets.get(bucket_key, 0) + 1

    hourly_votes = [{"hour": k, "count": hour_buckets[k]} for k in sorted(hour_buckets.keys())]
    expected = election.expected_voters
    turnout_percent = round((len(votes) / expected) * 100.0, 1) if expected and expected > 0 else None

    standings = [
        {
            "id": c.candidate_code,
            "name": c.full_name,
            "party": c.party,
            "photo": c.photo_data or "",
            "votes": counts[c.candidate_code],
        }
        for c in candidates
    ]
    standings.sort(key=lambda x: x["votes"], reverse=True)

    return jsonify({
        "org_code": org.code,
        "election_id": election.id,
        "election_title": election.title,
        "election_status": election.status,
        "end_time": to_utc_iso(election.end_time),
        "expected_voters": expected,
        "turnout_percent": turnout_percent,
        "total_votes": len(votes),
        "hourly_votes": hourly_votes,
        "standings": standings,
    }), 200
