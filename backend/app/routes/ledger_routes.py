from flask import Blueprint, jsonify
from app.ledger.ledger_service import verify_ledger_chain
from app.models import AuditLog
from app.models.core_models import to_utc_iso
from app.security.rbac import require_roles, resolve_isolated_org_id

ledger_bp = Blueprint("ledger", __name__, url_prefix="/api/integrity")


@ledger_bp.get("/ledger")
@require_roles("independent_auditor", "senior_admin", "super_admin", "organization_admin")
def get_ledger_verification():
    """Verify full SHA-256 chain and return entries scoped to the caller's organization."""
    org_id = resolve_isolated_org_id()
    result = verify_ledger_chain(organization_id=org_id)
    return jsonify(result), 200


@ledger_bp.get("/replay")
@require_roles("independent_auditor", "senior_admin", "super_admin", "organization_admin")
def get_election_replay():
    """Return chronological non-ballot audit timeline for election activity replay."""
    org_id = resolve_isolated_org_id()
    query = AuditLog.query
    if org_id is not None:
        query = query.filter_by(organization_id=org_id)
    logs = query.order_by(AuditLog.id.asc()).limit(200).all()

    return jsonify({
        "events": [
            {
                "index": idx + 1,
                "actor_role": log.actor_role,
                "action": log.action,
                "details": log.details,
                "created_at": to_utc_iso(log.created_at),
            }
            for idx, log in enumerate(logs)
        ]
    }), 200