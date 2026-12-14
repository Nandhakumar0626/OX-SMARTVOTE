from app.extensions import db
from app.models.core_models import utc_now


class Vote(db.Model):
    """Strictly anonymous encrypted ballot record (zero link to voter identity)."""

    __tablename__ = "votes"

    id = db.Column(db.Integer, primary_key=True)
    election_id = db.Column(db.Integer, db.ForeignKey("elections.id"), nullable=False, index=True)
    encrypted_ballot = db.Column(db.Text, nullable=False)
    ballot_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    cast_at = db.Column(db.DateTime(timezone=True), default=utc_now, nullable=False)


class VoteReceipt(db.Model):
    """Public verifiable receipt without exposing candidate choice or voter ID."""

    __tablename__ = "vote_receipts"

    id = db.Column(db.Integer, primary_key=True)
    election_id = db.Column(db.Integer, db.ForeignKey("elections.id"), nullable=False, index=True)
    receipt_code = db.Column(db.String(40), unique=True, nullable=False, index=True)
    ballot_hash = db.Column(db.String(64), nullable=False, index=True)
    issued_at = db.Column(db.DateTime(timezone=True), default=utc_now, nullable=False)


class LedgerEntry(db.Model):
    """Append-only SHA-256 hash-chained tamper-evident ledger."""

    __tablename__ = "ledger_entries"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id"), nullable=True, index=True
    )
    election_id = db.Column(db.Integer, db.ForeignKey("elections.id"), nullable=True, index=True)
    block_index = db.Column(db.Integer, nullable=False, index=True)
    event_type = db.Column(db.String(60), nullable=False)
    event_summary = db.Column(db.String(255), nullable=False)
    prev_hash = db.Column(db.String(64), nullable=False)
    entry_hash = db.Column(db.String(64), unique=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utc_now, nullable=False)


class AuditLog(db.Model):
    """Chronological system & administrative audit log (no ballot choices)."""

    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id"), nullable=True, index=True
    )
    actor_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    actor_role = db.Column(db.String(40), nullable=False)
    action = db.Column(db.String(100), nullable=False)
    details = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utc_now, nullable=False)


class SecurityAlert(db.Model):
    """AI/ML anomaly detection flags for suspicious election activity."""

    __tablename__ = "security_alerts"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id"), nullable=True, index=True
    )
    election_id = db.Column(db.Integer, db.ForeignKey("elections.id"), nullable=True)
    severity = db.Column(db.String(20), nullable=False, default="MEDIUM")
    alert_type = db.Column(db.String(80), nullable=False)
    description = db.Column(db.String(255), nullable=False)
    risk_score = db.Column(db.Float, nullable=False, default=0.5)
    is_resolved = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utc_now, nullable=False)


class OfflineSyncLog(db.Model):
    """Controlled offline booth packet sync & conflict reconciliation logs."""

    __tablename__ = "offline_sync_logs"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    election_id = db.Column(db.Integer, db.ForeignKey("elections.id"), nullable=False)
    batch_code = db.Column(db.String(40), unique=True, nullable=False)
    booth_name = db.Column(db.String(120), nullable=False)
    packet_count = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(db.String(20), nullable=False, default="PENDING")
    conflict_notes = db.Column(db.String(255), nullable=True)
    synced_at = db.Column(db.DateTime(timezone=True), default=utc_now, nullable=False)