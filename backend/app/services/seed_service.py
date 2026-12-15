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
    """Populate initial roles, root admin, demo org, election, candidates, and genesis ledger."""
    # Skip if roles already exist (idempotent)
    if Role.query.first() is not None:
        return

    # 1. Seed 7 finalized user roles
    role_defs = [
        ("super_admin", "Platform owner managing all organizations"),
        ("senior_admin", "Platform escalation and compliance oversight team"),
        ("organization_admin", "Manages a single organization's elections and roster"),
        ("election_officer", "Operates polling day status and offline booth sync"),
        ("candidate", "Manages own profile and digital manifesto"),
        ("voter", "Verified voter casting an encrypted anonymous ballot"),
        ("independent_auditor", "Read-only observer verifying ledger and AI alerts"),
    ]
    role_map = {}
    for name, desc in role_defs:
        r = Role(name=name, description=desc)
        db.session.add(r)
        role_map[name] = r
    db.session.flush()

    # 2. Seed Demo Organization
    demo_org = Organization(
        code="OX-DEMO-2026",
        name="Demo College Student Council",
        org_type="College / University",
        status="ACTIVE",
    )
    db.session.add(demo_org)
    db.session.flush()

    # 3. Seed Demo Staff & Admin Users (Default academic dev password: Pass@123)
    default_pw = generate_password_hash("Pass@123")
    seed_users = [
        (None, "super_admin", "OX-SUPER-01", "Platform Super Admin", "superadmin@ox7.local"),
        (None, "senior_admin", "OX-SNR-01", "Platform Senior Admin", "senioradmin@ox7.local"),
        (demo_org.id, "organization_admin", "OX-ORG-01", "College Org Admin", "orgadmin@ox7.local"),
        (demo_org.id, "election_officer", "OX-EO-01", "Booth Election Officer", "officer@ox7.local"),
        (demo_org.id, "independent_auditor", "OX-AUD-01", "Independent Auditor", "auditor@ox7.local"),
    ]
    for org_id, role_name, uid, full_name, email in seed_users:
        db.session.add(
            User(
                organization_id=org_id,
                role_id=role_map[role_name].id,
                unique_identifier=uid,
                full_name=full_name,
                email=email,
                password_hash=default_pw,
            )
        )

    # 4. Seed Default Election (EMAIL_OTP by default; Org Admin can switch between EMAIL_OTP & IRIS_BIOMETRIC)
    demo_election = Election(
        organization_id=demo_org.id,
        title="Student Council General Election 2026",
        description="Annual student leadership election with isolated org workspace.",
        status="LIVE",
        verification_mode="EMAIL_OTP",
    )
    db.session.add(demo_election)
    db.session.flush()

    # 5. Seed 3 Demo Candidates & Manifestos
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
            "Green & Sports Movement",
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
            organization_id=demo_org.id,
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
        db.session.add(ElectionCandidate(election_id=demo_election.id, candidate_id=cand.id))

    # 6. Seed Genesis Ledger Entry
    prev_hash = "0" * 64
    summary = f"Election '{demo_election.title}' opened for {demo_org.code}"
    entry_hash = _sha256(f"1|ELECTION_OPENED|{summary}|{prev_hash}")
    db.session.add(
        LedgerEntry(
            organization_id=demo_org.id,
            election_id=demo_election.id,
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