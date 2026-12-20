import json
import secrets
from flask import Blueprint, jsonify, request
from flask_jwt_extended import create_access_token
from app.extensions import db
from app.models import AuditLog, Election, ElectionVoter, Organization, SecurityAlert, Voter
from app.models.core_models import sync_election_status, to_utc_iso
from app.security.rbac import record_audit
from app.verification.iris_service import find_duplicate_iris, normalize_iris_vector
from app.verification.otp_service import create_and_send_email_otp, verify_email_otp

verification_bp = Blueprint("verification", __name__, url_prefix="/api")

ACTIVE_VERIFICATION_MODES = ["EMAIL_OTP", "IRIS_BIOMETRIC"]


def _normalize_active_mode(mode: str) -> str:
    """Map any legacy cancelled verification mode cleanly to one of the two active modes."""
    val = (mode or "EMAIL_OTP").strip().upper()
    if val in ACTIVE_VERIFICATION_MODES:
        return val
    if "FACE" in val or "LIVENESS" in val or "IRIS" in val:
        return "IRIS_BIOMETRIC"
    return "EMAIL_OTP"


def _get_live_org_election(org_code: str = None, election_id=None):
    """Fetch target LIVE election by explicit election_id, org_code, or primary org."""
    if election_id:
        election = db.session.get(Election, int(election_id))
        if not election:
            return None, None, (jsonify({"error": "Selected election not found."}), 404)
        org = db.session.get(Organization, election.organization_id)
        if not org or org.status != "ACTIVE":
            return org, None, (jsonify({"error": "Election host is inactive."}), 404)
        if election.status != "LIVE" or sync_election_status(election):
            return org, None, (jsonify({"error": f"Election '{election.title}' is not currently LIVE."}), 404)
        return org, election, None

    org = None
    if org_code:
        org = Organization.query.filter_by(code=org_code.strip().upper(), status="ACTIVE").first()
    if not org:
        org = Organization.query.filter_by(status="ACTIVE").order_by(Organization.id.asc()).first()
    if not org:
        return None, None, (jsonify({"error": "Active election system not found."}), 404)

    candidates = (
        Election.query.filter_by(organization_id=org.id, status="LIVE")
        .order_by(Election.id.desc())
        .all()
    )
    election = next((e for e in candidates if not sync_election_status(e)), None)
    if not election:
        return org, None, (jsonify({"error": "No LIVE election is currently open."}), 404)

    return org, election, None


def _get_or_create_election_voter(org: Organization, election: Election, identifier: str, email: str = None):
    """Get or create walk-in voter and ElectionVoter lock record."""
    voter = Voter.query.filter_by(organization_id=org.id, voter_identifier=identifier).first()
    if not voter:
        voter = Voter(
            organization_id=org.id,
            voter_identifier=identifier,
            full_name=identifier,
            email=email,
            is_eligible=True,
        )
        db.session.add(voter)
        db.session.flush()

    ev = ElectionVoter.query.filter_by(election_id=election.id, voter_id=voter.id).first()
    if not ev:
        ev = ElectionVoter(election_id=election.id, voter_id=voter.id, has_voted=False)
        db.session.add(ev)
        db.session.flush()

    return voter, ev


def _issue_email_voter_session(org: Organization, election: Election, voter: Voter, ev: ElectionVoter):
    """Enforce One Person, One Vote before issuing an Email OTP voter JWT."""
    if not voter.is_eligible:
        return jsonify({"error": "Voter is not eligible in this organization."}), 403
    if ev.has_voted:
        return jsonify({"error": "One Person, One Vote: You have already cast your ballot."}), 403

    claims = {
        "role": "voter",
        "organization_id": org.id,
        "org_code": org.code,
        "election_id": election.id,
        "voter_id": voter.id,
        "voter_identifier": voter.voter_identifier,
        "verification_method": "EMAIL_OTP",
    }
    token = create_access_token(identity=f"voter:{voter.id}", additional_claims=claims)
    record_audit("VOTER_VERIFIED", f"{voter.voter_identifier} verified via EMAIL_OTP", org.id)
    db.session.commit()

    return jsonify({
        "verified": True,
        "token": token,
        "verification_method": "EMAIL_OTP",
        "election": {
            "id": election.id,
            "title": election.title,
            "verification_mode": _normalize_active_mode(election.verification_mode),
        },
        "user": {
            "name": voter.full_name or voter.voter_identifier,
            "identifier": voter.voter_identifier,
            "role": "voter",
        },
    }), 200


@verification_bp.get("/verification/config")
@verification_bp.get("/verification/config/<org_code>")
def get_verification_config(org_code=None):
    """Return active election verification mode chosen by Organizer/Admin."""
    el_id = request.args.get("election_id", type=int)
    org, election, err = _get_live_org_election(org_code, election_id=el_id)
    if err:
        return err
    return jsonify({
        "org_code": org.code,
        "org_name": org.name,
        "election_id": election.id,
        "election_title": election.title,
        "verification_mode": _normalize_active_mode(election.verification_mode),
        "end_time": to_utc_iso(election.end_time),
        "available_modes": ACTIVE_VERIFICATION_MODES,
    }), 200


# ---------------- MODE 1: EMAIL OTP ----------------
@verification_bp.post("/verification/send-otp")
def send_email_otp_route():
    data = request.get_json(silent=True) or {}
    org_code = data.get("org_code") or ""
    el_id = data.get("election_id")
    email = (data.get("email") or "").strip().lower()

    if not email or "@" not in email:
        return jsonify({"error": "Valid email address is required."}), 400

    org, election, err = _get_live_org_election(org_code, election_id=el_id)
    if err:
        return err

    otp_info = create_and_send_email_otp(org.id, org.code, email)
    return jsonify({"message": f"OTP generated for {email}.", **otp_info}), 200


@verification_bp.post("/verification/verify-otp")
def verify_email_otp_route():
    data = request.get_json(silent=True) or {}
    org_code = data.get("org_code") or ""
    el_id = data.get("election_id")
    email = (data.get("email") or "").strip().lower()
    otp = (data.get("otp") or "").strip()

    if not email or not otp:
        return jsonify({"error": "Email and 6-digit OTP are required."}), 400

    org, election, err = _get_live_org_election(org_code, election_id=el_id)
    if err:
        return err

    ok, msg = verify_email_otp(org.id, email, otp)
    if not ok:
        return jsonify({"error": msg}), 401

    voter, ev = _get_or_create_election_voter(org, election, email, email=email)
    return _issue_email_voter_session(org, election, voter, ev)


def _verify_biometric_common(biometric_type: str, raw_vector, org_code: str, el_id, threshold: float):
    """Shared verification and duplicate check handler for Iris and secondary Face scan."""
    org, election, err = _get_live_org_election(org_code, election_id=el_id)
    if err:
        return err

    try:
        normalized_vec = normalize_iris_vector(raw_vector)
    except ValueError as exc:
        return jsonify({"verified": False, "error": str(exc)}), 400

    bio_type = biometric_type.upper()
    is_face = bio_type == "FACE"
    match = find_duplicate_iris(election.id, normalized_vec, threshold=threshold, biometric_type=bio_type)
    if match:
        desc = (
            f"Duplicate {'face' if is_face else 'iris'} biometric blocked ({match['similarity_percent']}% similarity; "
            f"original vote at {match['original_vote_timestamp']})"
        )
        db.session.add(
            AuditLog(
                organization_id=org.id,
                actor_user_id=None,
                actor_role="voter",
                action="FACE_DUPLICATE_BLOCKED" if is_face else "IRIS_DUPLICATE_BLOCKED",
                details=desc[:255],
            )
        )
        db.session.add(
            SecurityAlert(
                organization_id=org.id,
                election_id=election.id,
                severity="HIGH",
                alert_type="FACE_DUPLICATE_ATTEMPT" if is_face else "IRIS_DUPLICATE_ATTEMPT",
                description=desc[:255],
                risk_score=0.95,
                is_resolved=False,
            )
        )
        db.session.commit()
        return jsonify({
            "verified": False,
            "duplicate": True,
            "biometric_type": bio_type,
            "error": "DUPLICATE DETECTED — Already voted",
            "similarity": match["similarity"],
            "similarity_percent": match["similarity_percent"],
            "original_vote_timestamp": match["original_vote_timestamp"],
        }), 409

    token_id = secrets.token_hex(12)
    voter_label = f"{'FACE' if is_face else 'IRIS'}-{token_id[:8].upper()}"
    method_name = "FACE_RECOGNITION" if is_face else "IRIS_BIOMETRIC"
    claims = {
        "role": "voter",
        "organization_id": org.id,
        "org_code": org.code,
        "election_id": election.id,
        "verification_method": method_name,
        "iris_token_id": token_id,
        "voter_identifier": voter_label,
    }
    token = create_access_token(identity=f"{'face' if is_face else 'iris'}:{token_id}", additional_claims=claims)
    record_audit(
        "FACE_VERIFIED" if is_face else "IRIS_VERIFIED",
        f"{voter_label} passed {'secondary face' if is_face else 'dual-iris'} check",
        org.id,
    )
    db.session.commit()

    return jsonify({
        "verified": True,
        "duplicate": False,
        "biometric_type": bio_type,
        "token": token,
        "verification_method": method_name,
        "election": {
            "id": election.id,
            "title": election.title,
            "verification_mode": _normalize_active_mode(election.verification_mode),
        },
        "user": {
            "name": "Face Verified Voter" if is_face else "Iris Verified Voter",
            "identifier": voter_label,
            "role": "voter",
        },
    }), 200


# ---------------- MODE 2: IRIS BIOMETRIC VERIFICATION ----------------
@verification_bp.post("/verify-iris")
def verify_iris_route():
    """Verify voter via dual-iris scan (cosine similarity >= 0.65 duplicate check)."""
    data = request.get_json(silent=True) or {}
    return _verify_biometric_common(
        biometric_type="IRIS",
        raw_vector=data.get("iris_vector"),
        org_code=data.get("org_code") or "",
        el_id=data.get("election_id"),
        threshold=0.65,
    )


# ---------------- MODE 3 (FALLBACK): SECONDARY FACE VERIFICATION ----------------
@verification_bp.post("/verify-face")
def verify_face_route():
    """Secondary face verification for voters with eye problems (cosine similarity >= 0.78 duplicate check)."""
    data = request.get_json(silent=True) or {}
    raw_vec = data.get("face_vector") if data.get("face_vector") is not None else data.get("iris_vector")
    return _verify_biometric_common(
        biometric_type="FACE",
        raw_vector=raw_vec,
        org_code=data.get("org_code") or "",
        el_id=data.get("election_id"),
        threshold=0.78,
    )
