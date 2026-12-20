import re
import secrets
from flask import Blueprint, jsonify, request
from flask_jwt_extended import create_access_token, get_jwt, get_jwt_identity, jwt_required
from sqlalchemy import func
from werkzeug.security import check_password_hash, generate_password_hash
from app.extensions import db
from app.ledger.ledger_service import append_ledger_entry
from app.models import Election, Organization, Role, User
from app.security.rbac import record_audit

auth_bp = Blueprint("auth", __name__, url_prefix="/api")


def _issue_admin_payload(user: User, org_obj: Organization) -> dict:
    claims = {
        "role": "admin",
        "organization_id": org_obj.id if org_obj else None,
        "org_code": org_obj.code if org_obj else "OX-MAIN",
        "username": user.unique_identifier,
        "full_name": user.full_name,
    }
    token = create_access_token(identity=str(user.id), additional_claims=claims)
    return {
        "token": token,
        "user": {
            "id": user.id,
            "username": user.unique_identifier,
            "full_name": user.full_name,
            "email": user.email,
            "role": "admin",
            "organization_id": claims["organization_id"],
        },
    }


@auth_bp.post("/auth/register")
def register_organizer():
    """Register a new election organizer with Username + Password and private workspace."""
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    full_name = (data.get("full_name") or "").strip() or username
    raw_email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if len(username) < 3:
        return jsonify({"error": "Username must be at least 3 characters."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters."}), 400

    lowered_u = username.lower()
    if User.query.filter(func.lower(User.unique_identifier) == lowered_u).first():
        return jsonify({"error": f"Username '{username}' is already taken."}), 409

    if raw_email:
        if "@" not in raw_email:
            return jsonify({"error": "Please enter a valid email address."}), 400
        if User.query.filter(func.lower(User.email) == raw_email).first():
            return jsonify({"error": "Email address is already registered."}), 409
        email_val = raw_email
    else:
        slug = re.sub(r"[^a-z0-9]", "", lowered_u)[:12] or "admin"
        email_val = f"{slug}-{secrets.token_hex(3)}@ox7.local"

    admin_role = Role.query.filter_by(name="admin").first()
    if not admin_role:
        admin_role = Role(name="admin", description="Election organizer administrator")
        db.session.add(admin_role)
        db.session.flush()

    org = Organization(
        code=f"EL-{secrets.token_hex(3).upper()}",
        name=f"{full_name}'s Election",
        org_type="Single Organizer",
        status="ACTIVE",
    )
    db.session.add(org)
    db.session.flush()

    user = User(
        organization_id=org.id,
        role_id=admin_role.id,
        unique_identifier=username,
        full_name=full_name,
        email=email_val,
        password_hash=generate_password_hash(password),
    )
    db.session.add(user)
    db.session.flush()

    election = Election(
        organization_id=org.id,
        title=f"{full_name} Election 2026",
        description="Private election workspace.",
        status="LIVE",
        verification_mode="EMAIL_OTP",
    )
    db.session.add(election)
    db.session.flush()

    append_ledger_entry(org.id, election.id, "ELECTION_OPENED", f"Election '{election.title}' opened by {username}")
    record_audit("ADMIN_REGISTERED", f"Organizer '{username}' registered", org.id)
    db.session.commit()

    payload = _issue_admin_payload(user, org)
    return jsonify({"message": "Account created successfully.", **payload}), 201


@auth_bp.post("/auth/login")
def login():
    """Organizer/Admin login using only username and password."""
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or data.get("identifier") or "").strip()
    password = data.get("password") or ""

    if not username or not password:
        return jsonify({"error": "Username and password are required."}), 400

    lowered = username.lower()
    user = User.query.filter(
        (func.lower(User.unique_identifier) == lowered)
        | (func.lower(User.email) == lowered)
    ).first()

    if not user or not check_password_hash(user.password_hash, password):
        return jsonify({"error": "Invalid username or password."}), 401

    if not user.is_active:
        return jsonify({"error": "Account is deactivated."}), 403

    user_role = user.role.name if user.role else "admin"
    if user_role not in ("admin", "organization_admin", "super_admin", "senior_admin", "independent_auditor"):
        return jsonify({"error": "Only administrator accounts can sign in here."}), 403

    org_obj = user.organization or Organization.query.order_by(Organization.id.asc()).first()
    payload = _issue_admin_payload(user, org_obj)

    record_audit("ADMIN_LOGIN", f"{user.unique_identifier} signed in", payload["user"]["organization_id"])
    db.session.commit()
    return jsonify(payload), 200


@auth_bp.get("/auth/me")
@jwt_required()
def get_current_user():
    claims = get_jwt()
    return jsonify({
        "user_id": get_jwt_identity(),
        "claims": claims,
    }), 200


@auth_bp.post("/auth/change-password")
@jwt_required()
def change_password():
    """Allow an authenticated user/organizer to change their password."""
    user_id = get_jwt_identity()
    user = db.session.get(User, int(user_id)) if user_id else None
    if not user:
        return jsonify({"error": "User account not found."}), 404

    data = request.get_json(silent=True) or {}
    current_pw = data.get("current_password") or ""
    new_pw = data.get("new_password") or ""

    if not current_pw or not check_password_hash(user.password_hash, current_pw):
        return jsonify({"error": "Current password is incorrect."}), 401
    if len(new_pw) < 6:
        return jsonify({"error": "New password must be at least 6 characters."}), 400

    user.password_hash = generate_password_hash(new_pw)
    record_audit("PASSWORD_CHANGED", f"User '{user.unique_identifier}' updated password", user.organization_id)
    db.session.commit()
    return jsonify({"message": "Password updated successfully."}), 200
