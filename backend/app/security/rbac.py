from functools import wraps
from flask import jsonify
from flask_jwt_extended import get_jwt, get_jwt_identity, verify_jwt_in_request
from app.extensions import db
from app.models import AuditLog


def require_roles(*allowed_roles):
    """Decorator enforcing JWT auth and strict 7-role RBAC permissions."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            claims = get_jwt()
            role = claims.get("role")
            if allowed_roles and role not in allowed_roles:
                return jsonify({
                    "error": f"Access denied for role '{role}'. Required: {', '.join(allowed_roles)}"
                }), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def resolve_isolated_org_id(requested_org_id=None):
    """
    Enforce organization-wise isolation:
    - Platform admins (super_admin, senior_admin) may inspect any requested org_id.
    - Org-scoped roles are strictly locked to their own token organization_id.
    """
    claims = get_jwt()
    role = claims.get("role")
    token_org_id = claims.get("organization_id")

    if role in ("super_admin", "senior_admin"):
        return requested_org_id or token_org_id

    return token_org_id


def record_audit(action: str, details: str = "", org_id=None):
    """Write a non-ballot administrative/system audit event."""
    claims = {}
    user_id = None
    try:
        verify_jwt_in_request(optional=True)
        claims = get_jwt() or {}
        raw_id = get_jwt_identity()
        user_id = int(raw_id) if raw_id else None
    except Exception:
        pass

    entry = AuditLog(
        organization_id=org_id if org_id is not None else claims.get("organization_id"),
        actor_user_id=user_id,
        actor_role=claims.get("role", "system"),
        action=action,
        details=details[:255],
    )
    db.session.add(entry)