from flask import Blueprint, jsonify, request
from flask_jwt_extended import create_access_token, get_jwt, get_jwt_identity, jwt_required
from werkzeug.security import check_password_hash, generate_password_hash
from app.extensions import db
from app.models import Election, ElectionVoter, Organization, Role, User, Voter
from app.security.rbac import record_audit

auth_bp = Blueprint("auth", __name__, url_prefix="/api")

PUBLIC_REGISTER_ROLES = {"voter", "candidate", "election_officer", "independent_auditor"}


def _next_org_admin_uid(org_id: int) -> str:
    """Generate a collision-free unique identifier for an organization admin."""
    candidate_uid = f"OX-ORG-{org_id:03d}"
    suffix = 1
    while User.query.filter_by(unique_identifier=candidate_uid).first():
        candidate_uid = f"OX-ORG-{org_id:03d}-{suffix}"
        suffix += 1
    return candidate_uid


@auth_bp.post("/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    org_code = (data.get("org_code") or "").strip().upper()
    role_name = (data.get("role") or "").strip().lower()
    identifier = (data.get("identifier") or "").strip()
    password = data.get("password") or ""

    if not identifier or not password:
        return jsonify({"error": "Identifier and password are required."}), 400

    user = User.query.filter(
        (User.unique_identifier == identifier) | (User.email == identifier)
    ).first()

    if not user or not check_password_hash(user.password_hash, password):
        return jsonify({"error": "Invalid credentials."}), 401

    if not user.is_active:
        return jsonify({"error": "Account is deactivated."}), 403

    user_role = user.role.name if user.role else ""
    if role_name and user_role != role_name:
        return jsonify({"error": f"Role mismatch. Account role is '{user_role}'."}), 403

    org_obj = user.organization
    if user_role not in ("super_admin", "senior_admin"):
        if not org_obj or org_obj.status != "ACTIVE":
            return jsonify({"error": "Organization is suspended or inactive."}), 403
        if org_code and org_code != "GLOBAL" and org_obj.code != org_code:
            return jsonify({"error": "Organization code does not match this account."}), 403

    claims = {
        "role": user_role,
        "organization_id": org_obj.id if org_obj else None,
        "org_code": org_obj.code if org_obj else "GLOBAL",
        "unique_identifier": user.unique_identifier,
        "full_name": user.full_name,
    }

    # Attach live election & voter lock claims if a registered Voter logs in via password
    if user_role == "voter" and org_obj:
        live_election = (
            Election.query.filter_by(organization_id=org_obj.id, status="LIVE")
            .order_by(Election.id.desc())
            .first()
        )
        if live_election:
            voter_rec = Voter.query.filter_by(
                organization_id=org_obj.id, voter_identifier=user.unique_identifier
            ).first()
            if not voter_rec:
                voter_rec = Voter(
                    organization_id=org_obj.id,
                    voter_identifier=user.unique_identifier,
                    full_name=user.full_name,
                    email=user.email,
                    is_eligible=True,
                )
                db.session.add(voter_rec)
                db.session.flush()

            ev = ElectionVoter.query.filter_by(
                election_id=live_election.id, voter_id=voter_rec.id
            ).first()
            if not ev:
                db.session.add(
                    ElectionVoter(election_id=live_election.id, voter_id=voter_rec.id, has_voted=False)
                )

            claims["election_id"] = live_election.id
            claims["voter_id"] = voter_rec.id
            claims["voter_identifier"] = voter_rec.voter_identifier

    token = create_access_token(identity=str(user.id), additional_claims=claims)

    record_audit("USER_LOGIN", f"{user.unique_identifier} signed in as {user_role}", claims["organization_id"])
    db.session.commit()

    return jsonify({
        "token": token,
        "user": {
            "id": user.id,
            "unique_identifier": user.unique_identifier,
            "full_name": user.full_name,
            "email": user.email,
            "role": user_role,
            "org_code": claims["org_code"],
        },
    }), 200


@auth_bp.post("/auth/register")
def register_member():
    data = request.get_json(silent=True) or {}
    org_code = (data.get("org_code") or "").strip().upper()
    role_name = (data.get("role") or "candidate").strip().lower()
    full_name = (data.get("full_name") or "").strip()
    identifier = (data.get("voter_id") or data.get("unique_identifier") or "").strip().upper()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if role_name not in PUBLIC_REGISTER_ROLES:
        return jsonify({"error": f"Public registration is not allowed for role '{role_name}'."}), 403

    if not org_code or not full_name or not identifier or not email or len(password) < 8:
        return jsonify({"error": "All fields are required and password must be at least 8 characters."}), 400

    org = Organization.query.filter_by(code=org_code, status="ACTIVE").first()
    if not org:
        return jsonify({"error": f"Active organization '{org_code}' not found."}), 404

    if User.query.filter((User.unique_identifier == identifier) | (User.email == email)).first():
        return jsonify({"error": "Unique ID or email already exists."}), 409

    role = Role.query.filter_by(name=role_name).first()
    if not role:
        return jsonify({"error": "Invalid role."}), 400

    user = User(
        organization_id=org.id,
        role_id=role.id,
        unique_identifier=identifier,
        full_name=full_name,
        email=email,
        password_hash=generate_password_hash(password),
    )
    db.session.add(user)
    record_audit("MEMBER_REGISTERED", f"{identifier} registered under {org.code} as {role_name}", org.id)
    db.session.commit()

    return jsonify({"message": "Account registered successfully.", "unique_identifier": identifier}), 201


@auth_bp.post("/organizations/register")
def register_organization():
    data = request.get_json(silent=True) or {}
    org_name = (data.get("name") or "").strip()
    org_type = (data.get("type") or "College / University").strip()
    org_code = (data.get("org_code") or "").strip().upper()
    admin_name = (data.get("admin_name") or "").strip()
    admin_email = (data.get("admin_email") or "").strip().lower()
    password = data.get("password") or ""

    if not org_name or not org_code or not admin_name or not admin_email or len(password) < 8:
        return jsonify({"error": "All organization and admin fields are required (min 8 char password)."}), 400

    if Organization.query.filter_by(code=org_code).first():
        return jsonify({"error": f"Organization code '{org_code}' already exists."}), 409

    if User.query.filter_by(email=admin_email).first():
        return jsonify({"error": "Admin email is already registered."}), 409

    org_role = Role.query.filter_by(name="organization_admin").first()
    org = Organization(code=org_code, name=org_name, org_type=org_type, status="ACTIVE")
    db.session.add(org)
    db.session.flush()

    admin_uid = _next_org_admin_uid(org.id)
    admin_user = User(
        organization_id=org.id,
        role_id=org_role.id,
        unique_identifier=admin_uid,
        full_name=admin_name,
        email=admin_email,
        password_hash=generate_password_hash(password),
    )
    db.session.add(admin_user)

    # Create a starter election so the new Organization Admin portal opens cleanly
    starter_election = Election(
        organization_id=org.id,
        title=f"{org_name} Election 2026",
        description="Starter election workspace created during organization onboarding.",
        status="LIVE",
        verification_mode="EMAIL_OTP",
    )
    db.session.add(starter_election)

    record_audit("ORGANIZATION_REGISTERED", f"{org_code} created with admin {admin_uid}", org.id)
    db.session.commit()

    return jsonify({
        "message": "Organization and admin created.",
        "org_code": org_code,
        "admin_unique_id": admin_uid,
    }), 201


@auth_bp.get("/auth/me")
@jwt_required()
def get_current_user():
    claims = get_jwt()
    return jsonify({
        "user_id": get_jwt_identity(),
        "claims": claims,
    }), 200