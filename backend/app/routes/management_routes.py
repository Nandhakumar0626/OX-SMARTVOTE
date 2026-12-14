import json
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity
from werkzeug.security import generate_password_hash
from app.extensions import db
from app.models import (
    Candidate,
    Election,
    ElectionCandidate,
    Manifesto,
    Organization,
    Role,
    User,
    VoterIrisRecord,
)
from app.models.core_models import to_utc_iso
from app.security.rbac import record_audit, require_roles, resolve_isolated_org_id

management_bp = Blueprint("management", __name__, url_prefix="/api")

VALID_VERIFICATION_MODES = {
    "EMAIL_OTP",
    "IRIS_BIOMETRIC",
}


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


def _next_org_admin_uid(org_id: int) -> str:
    uid = f"OX-ORG-{org_id:03d}"
    suffix = 1
    while User.query.filter_by(unique_identifier=uid).first():
        uid = f"OX-ORG-{org_id:03d}-{suffix}"
        suffix += 1
    return uid


# ---------------- ORGANIZATIONS (SUPER / SENIOR ADMIN) ----------------
@management_bp.get("/organizations")
@require_roles("super_admin", "senior_admin")
def list_organizations():
    orgs = Organization.query.order_by(Organization.id.asc()).all()
    return jsonify({
        "organizations": [
            {
                "id": o.id,
                "code": o.code,
                "name": o.name,
                "type": o.org_type,
                "status": o.status,
                "admin_ids": [
                    u.unique_identifier
                    for u in o.users
                    if u.role and u.role.name == "organization_admin"
                ],
            }
            for o in orgs
        ]
    }), 200


@management_bp.post("/organizations")
@require_roles("super_admin")
def create_organization():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    code = (data.get("code") or "").strip().upper()
    org_type = (data.get("type") or "College / University").strip()

    admin_name = (data.get("admin_name") or "").strip()
    admin_email = (data.get("admin_email") or "").strip().lower()
    admin_password = data.get("admin_password") or ""

    if not name or not code:
        return jsonify({"error": "Organization name and code are required."}), 400
    if Organization.query.filter_by(code=code).first():
        return jsonify({"error": f"Organization code '{code}' already exists."}), 409

    if admin_email or admin_password:
        if not admin_email or len(admin_password) < 8:
            return jsonify({"error": "Admin email and password (min 8 chars) are required to create Org Admin."}), 400
        if User.query.filter_by(email=admin_email).first():
            return jsonify({"error": "Admin email is already registered."}), 409

    org = Organization(code=code, name=name, org_type=org_type, status="ACTIVE")
    db.session.add(org)
    db.session.flush()

    admin_uid = None
    if admin_email and admin_password:
        org_role = Role.query.filter_by(name="organization_admin").first()
        admin_uid = _next_org_admin_uid(org.id)
        db.session.add(
            User(
                organization_id=org.id,
                role_id=org_role.id,
                unique_identifier=admin_uid,
                full_name=admin_name or f"{name} Admin",
                email=admin_email,
                password_hash=generate_password_hash(admin_password),
            )
        )

    # Create a starter election for the new organization
    db.session.add(
        Election(
            organization_id=org.id,
            title=f"{name} Election 2026",
            description="Starter election created during organization setup.",
            status="LIVE",
            verification_mode="EMAIL_OTP",
        )
    )

    record_audit("ORG_CREATED", f"Created organization {code}", org.id)
    db.session.commit()

    return jsonify({
        "id": org.id,
        "code": org.code,
        "name": org.name,
        "type": org.org_type,
        "status": org.status,
        "admin_unique_id": admin_uid,
    }), 201


@management_bp.patch("/organizations/<int:org_id>/status")
@require_roles("super_admin", "senior_admin")
def update_organization_status(org_id):
    org = db.session.get(Organization, org_id)
    if not org:
        return jsonify({"error": "Organization not found."}), 404

    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip().upper()
    if new_status not in ("ACTIVE", "SUSPENDED"):
        return jsonify({"error": "Status must be ACTIVE or SUSPENDED."}), 400

    org.status = new_status
    record_audit("ORG_STATUS_UPDATED", f"{org.code} set to {new_status}", org.id)
    db.session.commit()
    return jsonify({"id": org.id, "code": org.code, "status": org.status}), 200


# ---------------- ELECTIONS ----------------
@management_bp.get("/elections/active")
def get_active_election():
    org_code = (request.args.get("org_code") or "OX-DEMO-2026").strip().upper()
    org = Organization.query.filter_by(code=org_code).first()
    if not org:
        return jsonify({"error": f"Organization '{org_code}' not found."}), 404

    election = (
        Election.query.filter_by(organization_id=org.id)
        .order_by(Election.id.desc())
        .first()
    )
    if not election:
        return jsonify({"error": "No election found for this organization."}), 404

    links = ElectionCandidate.query.filter_by(election_id=election.id).all()
    cand_ids = [link.candidate_id for link in links]
    candidates = Candidate.query.filter(Candidate.id.in_(cand_ids)).all() if cand_ids else []

    return jsonify({
        "organization_id": org.id,
        "org_code": org.code,
        "org_name": org.name,
        "election": {
            "id": election.id,
            "title": election.title,
            "status": election.status,
            "verification_mode": (
                election.verification_mode
                if election.verification_mode in VALID_VERIFICATION_MODES
                else ("IRIS_BIOMETRIC" if "FACE" in election.verification_mode or "LIVENESS" in election.verification_mode else "EMAIL_OTP")
            ),
        },
        "candidates": [_serialize_candidate(c) for c in candidates],
    }), 200


@management_bp.post("/elections/active")
@require_roles("organization_admin", "super_admin")
def save_active_election():
    data = request.get_json(silent=True) or {}
    org_id = resolve_isolated_org_id(data.get("organization_id"))
    if not org_id:
        return jsonify({"error": "Organization scope is required."}), 400

    title = (data.get("title") or "").strip()
    status = (data.get("status") or "LIVE").strip().upper()
    verification_mode = (data.get("verification_mode") or "EMAIL_OTP").strip().upper()

    if not title:
        return jsonify({"error": "Election title is required."}), 400
    if verification_mode not in VALID_VERIFICATION_MODES:
        return jsonify({"error": "Invalid verification mode."}), 400

    election = Election.query.filter_by(organization_id=org_id).order_by(Election.id.desc()).first()
    if election:
        election.title = title
        election.status = status
        election.verification_mode = verification_mode
    else:
        election = Election(
            organization_id=org_id,
            title=title,
            status=status,
            verification_mode=verification_mode,
        )
        db.session.add(election)

    record_audit("ELECTION_SAVED", f"Election '{title}' ({status}, {verification_mode})", org_id)
    db.session.commit()

    return jsonify({
        "id": election.id,
        "title": election.title,
        "status": election.status,
        "verification_mode": election.verification_mode,
    }), 200


@management_bp.patch("/elections/<int:election_id>/status")
@require_roles("organization_admin", "election_officer", "super_admin")
def update_election_status(election_id):
    org_id = resolve_isolated_org_id()
    election = Election.query.filter_by(id=election_id, organization_id=org_id).first()
    if not election:
        return jsonify({"error": "Election not found in your organization."}), 404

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
    org_code = (request.args.get("org_code") or "OX-DEMO-2026").strip().upper()
    org = Organization.query.filter_by(code=org_code).first()
    if not org:
        return jsonify({"error": "Organization not found."}), 404
    cands = Candidate.query.filter_by(organization_id=org.id).order_by(Candidate.id.asc()).all()
    return jsonify({"candidates": [_serialize_candidate(c) for c in cands]}), 200


@management_bp.post("/candidates")
@require_roles("organization_admin", "super_admin")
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
        election = Election.query.filter_by(organization_id=org_id).order_by(Election.id.desc()).first()
        if election:
            db.session.add(ElectionCandidate(election_id=election.id, candidate_id=cand.id))

    record_audit("CANDIDATE_SAVED", f"Saved candidate {code} ({name})", org_id)
    db.session.commit()
    return jsonify({"candidate": _serialize_candidate(cand)}), 201


@management_bp.delete("/candidates/<candidate_code>")
@require_roles("organization_admin", "super_admin")
def delete_candidate(candidate_code):
    org_id = resolve_isolated_org_id()
    cand = Candidate.query.filter_by(organization_id=org_id, candidate_code=candidate_code.upper()).first()
    if not cand:
        return jsonify({"error": "Candidate not found in your organization."}), 404

    ElectionCandidate.query.filter_by(candidate_id=cand.id).delete()
    db.session.delete(cand)
    record_audit("CANDIDATE_DELETED", f"Deleted candidate {candidate_code.upper()}", org_id)
    db.session.commit()
    return jsonify({"message": f"Candidate {candidate_code.upper()} deleted."}), 200


@management_bp.put("/candidates/<candidate_code>/manifesto")
@require_roles("candidate", "organization_admin", "super_admin")
def update_manifesto(candidate_code):
    org_id = resolve_isolated_org_id()
    cand = Candidate.query.filter_by(organization_id=org_id, candidate_code=candidate_code.upper()).first()
    if not cand or not cand.manifesto:
        return jsonify({"error": "Candidate manifesto not found in your organization."}), 404

    claims = get_jwt()
    if claims.get("role") == "candidate" and cand.user_id is not None:
        if str(cand.user_id) != str(get_jwt_identity()):
            return jsonify({"error": "You can only edit your own manifesto."}), 403

    data = request.get_json(silent=True) or {}
    if data.get("party"):
        cand.party = data["party"].strip()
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
@require_roles("organization_admin", "election_officer", "super_admin")
def list_iris_records():
    """List saved iris vote locks for the caller's isolated organization."""
    org_id = resolve_isolated_org_id(request.args.get("organization_id", type=int))
    if not org_id:
        return jsonify({"error": "Organization scope required."}), 400

    records = (
        VoterIrisRecord.query.filter_by(organization_id=org_id)
        .order_by(VoterIrisRecord.id.desc())
        .all()
    )

    items = []
    for r in records:
        try:
            dims = len(json.loads(r.iris_vector_json))
        except (TypeError, ValueError):
            dims = 0
        tag = f"IRIS-{(r.iris_token_id or str(r.id))[:8].upper()}"
        items.append({
            "id": r.id,
            "election_id": r.election_id,
            "tag": tag,
            "vector_dims": dims,
            "voted_at": to_utc_iso(r.voted_at),
        })

    return jsonify({"records": items}), 200


@management_bp.delete("/iris-records/<int:record_id>")
@require_roles("organization_admin", "super_admin")
def delete_iris_record(record_id):
    """Delete one saved iris vote lock so that voter can scan and vote again."""
    org_id = resolve_isolated_org_id(request.args.get("organization_id", type=int))
    if not org_id:
        return jsonify({"error": "Organization scope required."}), 400

    rec = VoterIrisRecord.query.filter_by(id=record_id, organization_id=org_id).first()
    if not rec:
        return jsonify({"error": "Iris record not found in your organization."}), 404

    db.session.delete(rec)
    record_audit("IRIS_LOCK_DELETED", f"Deleted iris vote lock #{record_id}", org_id)
    db.session.commit()
    return jsonify({"message": f"Iris lock #{record_id} deleted. Voter can now vote again."}), 200


@management_bp.delete("/iris-records")
@require_roles("organization_admin", "super_admin")
def clear_iris_records():
    """Clear all saved iris vote locks for the active organization."""
    org_id = resolve_isolated_org_id(request.args.get("organization_id", type=int))
    if not org_id:
        return jsonify({"error": "Organization scope required."}), 400

    deleted = VoterIrisRecord.query.filter_by(organization_id=org_id).delete()
    record_audit("IRIS_LOCKS_CLEARED", f"Cleared {deleted} iris vote lock(s)", org_id)
    db.session.commit()
    return jsonify({"deleted": deleted, "message": f"Cleared {deleted} iris lock(s)."}), 200