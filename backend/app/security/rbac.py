from functools import wraps
from flask import jsonify
from flask_jwt_extended import get_jwt, get_jwt_identity, verify_jwt_in_request
from app.extensions import db
from app.models import AuditLog, Organization


def require_roles(*allowed_roles):
    """Decorator enforcing JWT auth and strict role separation (admin vs voter)."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            claims = get_jwt()
            role = claims.get("role")
            if allowed_roles and role not in allowed_roles:
                return jsonify({
                    "error": f"Access denied for role '{role}'."
                }), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def resolve_isolated_org_id(requested_org_id=None):
    """Resolve the active single-system election scope (defaulting to primary organization)."""
    claims = get_jwt()
    token_org_id = claims.get("organization_id")
    if token_org_id:
        return token_org_id
    if requested_org_id:
        return requested_org_id
    first_org = Organization.query.order_by(Organization.id.asc()).first()
    return first_org.id if first_org else None


def record_audit(action: str, details: str = "", org_id=None):
    """Write a non-ballot administrative/system audit event."""
    claims = {}
    user_id = None
    try:
        verify_jwt_in_request(optional=True)
        claims = get_jwt() or {}
        raw_id = get_jwt_identity()
        user_id = int(raw_id) if raw_id and str(raw_id).isdigit() else None
    except Exception:
        pass

    resolved_org = org_id if org_id is not None else claims.get("organization_id")
    if resolved_org is None:
        first_org = Organization.query.order_by(Organization.id.asc()).first()
        resolved_org = first_org.id if first_org else None

    entry = AuditLog(
        organization_id=resolved_org,
        actor_user_id=user_id,
        actor_role=claims.get("role", "system"),
        action=action,
        details=details[:255],
    )
    db.session.add(entry)
