import json
import numpy as np
import pytest
from config import TestConfig
from app import create_app
from app.extensions import db
from app.models import LedgerEntry, SecurityAlert
from app.services.seed_service import seed_defaults


@pytest.fixture()
def client():
    """Create isolated in-memory test database and Flask test client per test."""
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        seed_defaults()
        yield app.test_client()
        db.session.remove()
        db.drop_all()


def _login(client, org_code, role, identifier, password="Pass@123"):
    res = client.post(
        "/api/auth/login",
        json={
            "org_code": org_code,
            "role": role,
            "identifier": identifier,
            "password": password,
        },
    )
    assert res.status_code == 200
    return res.get_json()["token"]


def test_health_check(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.get_json()["status"] == "ok"


def test_rbac_separation_and_org_isolation(client):
    # Election Officer cannot add or modify candidates
    eo_token = _login(client, "OX-DEMO-2026", "election_officer", "OX-EO-01")
    res = client.post(
        "/api/candidates",
        headers={"Authorization": f"Bearer {eo_token}"},
        json={"name": "Unauthorized Cand", "party": "Test"},
    )
    assert res.status_code == 403

    # Organization Admin cannot view platform-wide organization list
    org_token = _login(client, "OX-DEMO-2026", "organization_admin", "OX-ORG-01")
    res_orgs = client.get(
        "/api/organizations",
        headers={"Authorization": f"Bearer {org_token}"},
    )
    assert res_orgs.status_code == 403


def test_email_otp_and_one_person_one_vote(client):
    # 1. Request Email OTP
    otp_res = client.post(
        "/api/verification/send-otp",
        json={"org_code": "OX-DEMO-2026", "email": "student1@college.edu"},
    )
    assert otp_res.status_code == 200
    demo_otp = otp_res.get_json()["demo_otp"]

    # 2. Verify OTP -> get voter JWT
    ver_res = client.post(
        "/api/verification/verify-otp",
        json={"org_code": "OX-DEMO-2026", "email": "student1@college.edu", "otp": demo_otp},
    )
    assert ver_res.status_code == 200
    voter_token = ver_res.get_json()["token"]

    # 3. Cast encrypted vote
    cast_res = client.post(
        "/api/voting/cast",
        headers={"Authorization": f"Bearer {voter_token}"},
        json={"candidate_id": "CAND-101"},
    )
    assert cast_res.status_code == 201
    receipt = cast_res.get_json()["receipt"]
    assert receipt["receipt_code"].startswith("OX7-RCPT-")
    assert "CAND-101" not in json.dumps(receipt)

    # 4. Second vote attempt must fail (One Person, One Vote)
    second_cast = client.post(
        "/api/voting/cast",
        headers={"Authorization": f"Bearer {voter_token}"},
        json={"candidate_id": "CAND-102"},
    )
    assert second_cast.status_code == 403

    # 5. Public receipt verification confirms inclusion without exposing choice
    rcpt_res = client.get(f"/api/receipts/verify/{receipt['receipt_code']}")
    assert rcpt_res.status_code == 200
    rcpt_data = rcpt_res.get_json()
    assert rcpt_data["verified"] is True
    assert "CAND-101" not in json.dumps(rcpt_data)

    # 6. Aggregate tally reflects 1 vote for CAND-101
    results_res = client.get("/api/results/OX-DEMO-2026")
    assert results_res.status_code == 200
    results_data = results_res.get_json()
    assert results_data["total_votes"] == 1
    cand_101 = next(c for c in results_data["standings"] if c["id"] == "CAND-101")
    assert cand_101["votes"] == 1


def test_verification_config_only_exposes_two_active_modes(client):
    cfg_res = client.get("/api/verification/config/OX-DEMO-2026")
    assert cfg_res.status_code == 200
    assert cfg_res.get_json()["available_modes"] == ["EMAIL_OTP", "IRIS_BIOMETRIC"]

    org_token = _login(client, "OX-DEMO-2026", "organization_admin", "OX-ORG-01")
    bad_mode = client.post(
        "/api/elections/active",
        headers={"Authorization": f"Bearer {org_token}"},
        json={"title": "Test", "status": "LIVE", "verification_mode": "ONE_TIME_TOKEN"},
    )
    assert bad_mode.status_code == 400


def test_tamper_evident_ledger_detection(client):
    auditor_token = _login(client, "OX-DEMO-2026", "independent_auditor", "OX-AUD-01")

    ok_res = client.get(
        "/api/integrity/ledger",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert ok_res.status_code == 200
    assert ok_res.get_json()["intact"] is True

    # Simulate database tampering on Block #1
    with client.application.app_context():
        entry = LedgerEntry.query.filter_by(block_index=1).first()
        entry.event_summary = "TAMPERED_DATA"
        db.session.commit()

    bad_res = client.get(
        "/api/integrity/ledger",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert bad_res.status_code == 200
    bad_data = bad_res.get_json()
    assert bad_data["intact"] is False
    assert 1 in bad_data["broken_blocks"]


def test_offline_sync_conflict_blocking(client):
    eo_token = _login(client, "OX-DEMO-2026", "election_officer", "OX-EO-01")

    sync_1 = client.post(
        "/api/offline/sync",
        headers={"Authorization": f"Bearer {eo_token}"},
        json={
            "booth_name": "Auditorium Booth",
            "packets": [{"voter_identifier": "22CS001", "candidate_code": "CAND-102"}],
        },
    )
    assert sync_1.status_code == 201
    assert sync_1.get_json()["accepted_votes"] == 1

    # Duplicate packet for same voter must be flagged and blocked
    sync_2 = client.post(
        "/api/offline/sync",
        headers={"Authorization": f"Bearer {eo_token}"},
        json={
            "booth_name": "Auditorium Booth",
            "packets": [{"voter_identifier": "22CS001", "candidate_code": "CAND-102"}],
        },
    )
    assert sync_2.status_code == 201
    data_2 = sync_2.get_json()
    assert data_2["accepted_votes"] == 0
    assert data_2["status"] == "CONFLICT"


def test_ai_anomaly_burst_detection(client):
    for idx in range(6):
        client.post(
            "/api/verification/send-otp",
            json={"org_code": "OX-DEMO-2026", "email": f"burst{idx}@college.edu"},
        )

    auditor_token = _login(client, "OX-DEMO-2026", "independent_auditor", "OX-AUD-01")
    scan_res = client.post(
        "/api/ai/scan",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert scan_res.status_code == 200
    alert_types = [a["alert_type"] for a in scan_res.get_json()["alerts"]]
    assert "OTP_BURST_DETECTED" in alert_types


def _make_iris_vector(seed_phase: float, dims: int = 512) -> list[float]:
    """Generate a deterministic non-flat vector mimicking a normalized dual-iris crop."""
    x = np.linspace(0.0, 6.0 * np.pi, dims)
    raw = np.sin(x + seed_phase) + 0.4 * np.cos(2.0 * x - seed_phase)
    return [round(float(v), 6) for v in raw]


def test_iris_biometric_verification_and_duplicate_detection(client):
    vec_voter_1 = _make_iris_vector(0.5)

    # 1. First voter iris check passes
    v1_res = client.post(
        "/api/verify-iris",
        json={"org_code": "OX-DEMO-2026", "iris_vector": vec_voter_1},
    )
    assert v1_res.status_code == 200
    v1_data = v1_res.get_json()
    assert v1_data["verified"] is True
    v1_token = v1_data["token"]

    # 2. First voter submits ballot via POST /api/vote saving iris vector
    vote1 = client.post(
        "/api/vote",
        headers={"Authorization": f"Bearer {v1_token}"},
        json={"candidate_id": "CAND-101", "iris_vector": vec_voter_1},
    )
    assert vote1.status_code == 201
    assert vote1.get_json()["receipt"]["receipt_code"].startswith("OX7-RCPT-")

    # 3. Same voter tries again (even with slight lighting/noise shift >= 0.65 cosine sim) -> BLOCKED
    noisy_same = [round(float(v * 1.15 + 0.05), 6) for v in vec_voter_1]
    dup_res = client.post(
        "/api/verify-iris",
        json={"org_code": "OX-DEMO-2026", "iris_vector": noisy_same},
    )
    assert dup_res.status_code == 409
    dup_data = dup_res.get_json()
    assert dup_data["duplicate"] is True
    assert "DUPLICATE DETECTED" in dup_data["error"]
    assert dup_data["similarity_percent"] >= 65.0
    assert dup_data["original_vote_timestamp"] is not None

    with client.application.app_context():
        alert = SecurityAlert.query.filter_by(alert_type="IRIS_DUPLICATE_ATTEMPT").first()
        assert alert is not None

    # 4. Different voter (orthogonal pattern) succeeds cleanly
    vec_voter_2 = _make_iris_vector(2.2)
    v2_res = client.post(
        "/api/verify-iris",
        json={"org_code": "OX-DEMO-2026", "iris_vector": vec_voter_2},
    )
    assert v2_res.status_code == 200
    v2_token = v2_res.get_json()["token"]

    vote2 = client.post(
        "/api/vote",
        headers={"Authorization": f"Bearer {v2_token}"},
        json={"candidate_id": "CAND-102", "iris_vector": vec_voter_2},
    )
    assert vote2.status_code == 201

    # 5. Org Admin sees saved iris records and deleting Voter 1's lock lets Voter 1 vote again
    org_token = _login(client, "OX-DEMO-2026", "organization_admin", "OX-ORG-01")
    list_res = client.get(
        "/api/iris-records",
        headers={"Authorization": f"Bearer {org_token}"},
    )
    assert list_res.status_code == 200
    records = list_res.get_json()["records"]
    assert len(records) == 2

    # Earliest record (#1) belongs to Voter 1
    voter1_record = min(records, key=lambda r: r["id"])
    del_res = client.delete(
        f"/api/iris-records/{voter1_record['id']}",
        headers={"Authorization": f"Bearer {org_token}"},
    )
    assert del_res.status_code == 200

    # After deletion, Voter 1 passes iris verification again
    retry_res = client.post(
        "/api/verify-iris",
        json={"org_code": "OX-DEMO-2026", "iris_vector": vec_voter_1},
    )
    assert retry_res.status_code == 200
    assert retry_res.get_json()["verified"] is True


def test_multi_org_registration_and_isolation(client):
    reg_res = client.post(
        "/api/organizations/register",
        json={
            "name": "PSG Tech Council",
            "type": "College / University",
            "org_code": "OX-PSG-26",
            "admin_name": "PSG Admin",
            "admin_email": "admin@psg.edu",
            "password": "Password@123",
        },
    )
    assert reg_res.status_code == 201
    admin_uid = reg_res.get_json()["admin_unique_id"]
    assert admin_uid.startswith("OX-ORG-")

    # Starter election should already exist for newly onboarded organization
    el_res = client.get("/api/elections/active?org_code=OX-PSG-26")
    assert el_res.status_code == 200
    assert el_res.get_json()["org_code"] == "OX-PSG-26"

    # Separate org admin can log in using their generated OX-ORG-XXX ID
    new_token = _login(client, "OX-PSG-26", "organization_admin", admin_uid, password="Password@123")
    assert new_token

    # Org Admin can add a candidate without party (defaults to Independent) and with photo
    cand_res = client.post(
        "/api/candidates",
        headers={"Authorization": f"Bearer {new_token}"},
        json={
            "name": "Priya Nair",
            "party": "",
            "photo": "data:image/jpeg;base64,/9j/4AAQSkZJRg==",
        },
    )
    assert cand_res.status_code == 201
    cand = cand_res.get_json()["candidate"]
    assert cand["party"] == "Independent"
    assert cand["photo"].startswith("data:image/jpeg;base64,")
