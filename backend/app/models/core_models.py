from datetime import datetime, timezone
from app.extensions import db


def utc_now():
    return datetime.now(timezone.utc)


def to_utc_iso(dt):
    """Serialize SQLite naive-UTC or aware datetimes with explicit UTC offset (+00:00)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def sync_election_status(election):
    """Automatically mark a LIVE election as CLOSED once its scheduled end_time passes."""
    if not election or election.status != "LIVE" or not election.end_time:
        return False
    end_dt = election.end_time
    if end_dt.tzinfo is None:
        end_dt = end_dt.replace(tzinfo=timezone.utc)
    if end_dt <= utc_now():
        election.status = "CLOSED"
        db.session.commit()
        return True
    return False


class Role(db.Model):
    """User roles supporting 7-role RBAC across the platform."""

    __tablename__ = "roles"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)
    description = db.Column(db.String(200), nullable=True)

    users = db.relationship("User", back_populates="role", lazy=True)


class Organization(db.Model):
    """Isolated tenant representing a college, university, club, or association."""

    __tablename__ = "organizations"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), unique=True, nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False)
    org_type = db.Column(db.String(80), nullable=False, default="College / University")
    status = db.Column(db.String(20), nullable=False, default="ACTIVE")
    created_at = db.Column(db.DateTime(timezone=True), default=utc_now, nullable=False)

    users = db.relationship("User", back_populates="organization", lazy=True)
    elections = db.relationship("Election", back_populates="organization", lazy=True)


class User(db.Model):
    """Authenticated staff, admin, candidate, or auditor account."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id"), nullable=True, index=True
    )
    role_id = db.Column(db.Integer, db.ForeignKey("roles.id"), nullable=False)
    unique_identifier = db.Column(db.String(80), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utc_now, nullable=False)

    organization = db.relationship("Organization", back_populates="users")
    role = db.relationship("Role", back_populates="users")