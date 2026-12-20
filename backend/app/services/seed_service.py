import hashlib
import json
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash
from app.extensions import db
from app.models import (
    Role,
    Organization,
    User,
    Election,
    Candidate,
    Manifesto,
    ElectionCandidate,
    LedgerEntry,
)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def seed_defaults():
    """
    Populate single-system admin account (admin / Admin@123), default election,
    initial candidates, and genesis ledger entry. Idempotent for existing databases.
    """
    # 1. Ensure core roles exist
    admin_role = Role.query.filter_by(name="admin").first()
    if not admin_role:
        admin_role = Role(name="admin", description="Single-system election administrator")
        db.session.add(admin_role)

    voter_role = Role.query.filter_by(name="voter").first()
    if not voter_role:
        voter_role = Role(name="voter", description="Verified voter casting an encrypted anonymous ballot")
        db.session.add(voter_role)

    db.session.flush()

    # 2. Ensure primary organization namespace exists
    org = Organization.query.order_by(Organization.id.asc()).first()
    is_fresh_db = org is None
    if not org:
        org = Organization(
            code="OX-MAIN",
            name="OX SMARTVOTE Election System",
            org_type="Single System",
            status="ACTIVE",
        )
        db.session.add(org)
        db.session.flush()

    # 3. Ensure single admin login (username: admin, password: Admin@123) exists
    if not User.query.filter_by(unique_identifier="admin").first():
        email = "admin@ox7.local"
        if User.query.filter_by(email=email).first():
            email = "sysadmin@ox7.local"
        db.session.add(
            User(
                organization_id=org.id,
                role_id=admin_role.id,
                unique_identifier="admin",
                full_name="Election Administrator",
                email=email,
                password_hash=generate_password_hash("Admin@123"),
            )
        )

    # 4. On brand-new database, seed initial election, candidates, and genesis ledger
    if is_fresh_db:
        election = Election(
            organization_id=org.id,
            title="Student Council General Election 2026",
            description="Unified single-system election with Email OTP and Iris Biometric verification.",
            status="LIVE",
            verification_mode="EMAIL_OTP",
        )
        db.session.add(election)
        db.session.flush()

        candidate_data = [
            (
                "CAND-101",
                "Aarav Krish",
                "Tech & Innovation Alliance",
                "B.E. Computer Science (Final Year)",
                "Smart Campus, Open Wi-Fi & 24/7 Innovation Labs",
                "Focused on modernizing lab infrastructure, student hackathons, and transparent club funding.",
                [
                    "24/7 coding lab & high-speed campus Wi-Fi upgrade",
                    "Monthly inter-department hackathons & placement bootcamps",
                    "Public real-time dashboard for student council budget",
                ],
                {
                    "academics": "24/7 Lab Access & Free Cloud Credits",
                    "welfare": "Subsidized Hostel Meal Upgrades",
                    "transparency": "Monthly Open Budget Audit",
                    "events": "Annual Tech & AI Summit",
                },
            ),
            (
                "CAND-102",
                "Divya Bharathi",
                "Student Welfare Front",
                "B.Tech IT (Final Year)",
                "Inclusive Campus, Mental Wellness & Career Bridges",
                "Dedicated to student mental health support, hostel improvements, and alumni mentorship.",
                [
                    "Dedicated campus wellness & career counseling cell",
                    "Extended library hours during exam months",
                    "Alumni mentorship bridge for internships & placements",
                ],
                {
                    "academics": "Extended Library Hours & Study Pods",
                    "welfare": "24/7 Wellness Desk & Transport Shuttle",
                    "transparency": "Quarterly Townhall Q&A",
                    "events": "Cultural & Career Expo",
                },
            ),
            (
                "CAND-103",
                "Sanjay Kumar",
                "Independent",
                "B.E. Mechanical (Final Year)",
                "Sustainable Campus & Upgraded Sports Facilities",
                "Championing solar-powered campus zones, clean water stations, and inter-college sports.",
                [
                    "Solar charging benches & plastic-free green campus",
                    "New floodlights and equipment for sports grounds",
                    "Fast digital grievance portal with 48-hour SLA",
                ],
                {
                    "academics": "Skill Workshop Grants",
                    "welfare": "Solar Campus & Clean Water Kiosks",
                    "transparency": "48-Hour Digital Grievance Tracker",
                    "events": "Inter-College Sports League",
                },
            ),
        ]

        for code, name, party, dept, slogan, bio, promises, compare in candidate_data:
            cand = Candidate(
                organization_id=org.id,
                candidate_code=code,
                full_name=name,
                party=party,
                department=dept,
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
            db.session.add(ElectionCandidate(election_id=election.id, candidate_id=cand.id))

        prev_hash = "0" * 64
        summary = f"Election '{election.title}' opened"
        entry_hash = _sha256(f"1|ELECTION_OPENED|{summary}|{prev_hash}")
        db.session.add(
            LedgerEntry(
                organization_id=org.id,
                election_id=election.id,
                block_index=1,
                event_type="ELECTION_OPENED",
                event_summary=summary,
                prev_hash=prev_hash,
                entry_hash=entry_hash,
            )
        )

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
