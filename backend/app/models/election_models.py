from app.extensions import db
from app.models.core_models import utc_now


class Election(db.Model):
    """Organization-scoped election with configurable voter verification mode."""

    __tablename__ = "elections"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    title = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), nullable=False, default="UPCOMING")
    # Admin-selectable modes: EMAIL_OTP, IRIS_BIOMETRIC
    verification_mode = db.Column(db.String(40), nullable=False, default="EMAIL_OTP")
    start_time = db.Column(db.DateTime(timezone=True), nullable=True)
    end_time = db.Column(db.DateTime(timezone=True), nullable=True)
    expected_voters = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utc_now, nullable=False)

    organization = db.relationship("Organization", back_populates="elections")


class Candidate(db.Model):
    """Candidate profile scoped strictly to one organization."""

    __tablename__ = "candidates"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    candidate_code = db.Column(db.String(40), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    party = db.Column(db.String(120), nullable=False, default="Independent")
    department = db.Column(db.String(120), nullable=False, default="Student Representative")
    photo_data = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utc_now, nullable=False)

    manifesto = db.relationship(
        "Manifesto", back_populates="candidate", uselist=False, cascade="all, delete-orphan"
    )

    __table_args__ = (
        db.UniqueConstraint("organization_id", "candidate_code", name="uq_org_candidate_code"),
    )


class Manifesto(db.Model):
    """Digital manifesto & comparison fields for a candidate."""

    __tablename__ = "manifestos"

    id = db.Column(db.Integer, primary_key=True)
    candidate_id = db.Column(
        db.Integer, db.ForeignKey("candidates.id"), unique=True, nullable=False
    )
    slogan = db.Column(db.String(250), nullable=False)
    bio = db.Column(db.Text, nullable=True)
    promises_json = db.Column(db.Text, nullable=False, default="[]")
    compare_json = db.Column(db.Text, nullable=False, default="{}")
    updated_at = db.Column(
        db.DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    candidate = db.relationship("Candidate", back_populates="manifesto")


class ElectionCandidate(db.Model):
    """Mapping table linking approved candidates to an election."""

    __tablename__ = "election_candidates"

    id = db.Column(db.Integer, primary_key=True)
    election_id = db.Column(db.Integer, db.ForeignKey("elections.id"), nullable=False, index=True)
    candidate_id = db.Column(db.Integer, db.ForeignKey("candidates.id"), nullable=False)

    __table_args__ = (
        db.UniqueConstraint("election_id", "candidate_id", name="uq_election_candidate"),
    )


class Voter(db.Model):
    """Eligible voter record (strictly separated from anonymous ballot choices)."""

    __tablename__ = "voters"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    voter_identifier = db.Column(db.String(120), nullable=False)
    full_name = db.Column(db.String(120), nullable=True)
    email = db.Column(db.String(150), nullable=True)
    is_eligible = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("organization_id", "voter_identifier", name="uq_org_voter_id"),
    )


class ElectionVoter(db.Model):
    """Per-election voter check-in, one-vote lock, token, and QR pass status."""

    __tablename__ = "election_voters"

    id = db.Column(db.Integer, primary_key=True)
    election_id = db.Column(db.Integer, db.ForeignKey("elections.id"), nullable=False, index=True)
    voter_id = db.Column(db.Integer, db.ForeignKey("voters.id"), nullable=False)
    has_voted = db.Column(db.Boolean, default=False, nullable=False)
    voted_at = db.Column(db.DateTime(timezone=True), nullable=True)
    access_token_hash = db.Column(db.String(128), nullable=True, index=True)
    qr_pass_code = db.Column(db.String(80), nullable=True, index=True)

    __table_args__ = (
        db.UniqueConstraint("election_id", "voter_id", name="uq_election_voter_once"),
    )


class OtpVerification(db.Model):
    """Time-limited Email OTP verification records."""

    __tablename__ = "otp_verifications"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    target_email = db.Column(db.String(150), nullable=False, index=True)
    otp_hash = db.Column(db.String(128), nullable=False)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False)
    is_used = db.Column(db.Boolean, default=False, nullable=False)
    attempts = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utc_now, nullable=False)


class VoterIrisRecord(db.Model):
    """Normalized dual-iris feature vectors saved upon vote cast for duplicate prevention."""

    __tablename__ = "voter_iris_records"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer, db.ForeignKey("organizations.id"), nullable=False, index=True
    )
    election_id = db.Column(
        db.Integer, db.ForeignKey("elections.id"), nullable=False, index=True
    )
    iris_token_id = db.Column(db.String(64), unique=True, nullable=True, index=True)
    biometric_type = db.Column(db.String(20), nullable=False, default="IRIS")
    iris_vector_json = db.Column(db.Text, nullable=False)
    voted_at = db.Column(db.DateTime(timezone=True), default=utc_now, nullable=False)