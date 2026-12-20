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


def _admin_login(client, username="admin", password="Admin@123"):
    res = client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
    )
    assert res.status_code == 200
    data = res.get_json()
    assert data["user"]["role"] == "admin"
    return data["token"]


def test_health_check(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.get_json()["status"] == "ok"


def test_single_admin_login_and_voter_rbac_separation(client):
    # Wrong password rejected
    bad_res = client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
    assert bad_res.status_code == 401

    # Valid single username+password login succeeds
    admin_token = _admin_login(client)

    # Admin can add a candidate without party (defaults to Independent) and with photo
    cand_res = client.post(
        "/api/candidates",
        headers={"Authorization": f"Bearer {admin_token}"},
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

    # Voter JWT cannot access admin endpoints (strict separation)
    otp_res = client.post("/api/verification/send-otp", json={"email": "v@college.edu"})
    demo_otp = otp_res.get_json()["demo_otp"]
    ver_res = client.post("/api/verification/verify-otp", json={"email": "v@college.edu", "otp": demo_otp})
    voter_token = ver_res.get_json()["token"]

    denied = client.post(
        "/api/candidates",
        headers={"Authorization": f"Bearer {voter_token}"},
        json={"name": "Voter Hack"},
    )
    assert denied.status_code == 403

    ledger_denied = client.get(
        "/api/integrity/ledger",
        headers={"Authorization": f"Bearer {voter_token}"},
    )
    assert ledger_denied.status_code == 403


def test_email_otp_and_one_person_one_vote(client):
    otp_res = client.post(
        "/api/verification/send-otp",
        json={"email": "student1@college.edu"},
    )
    assert otp_res.status_code == 200
    demo_otp = otp_res.get_json()["demo_otp"]

    ver_res = client.post(
        "/api/verification/verify-otp",
        json={"email": "student1@college.edu", "otp": demo_otp},
    )
    assert ver_res.status_code == 200
    voter_token = ver_res.get_json()["token"]

    cast_res = client.post(
        "/api/voting/cast",
        headers={"Authorization": f"Bearer {voter_token}"},
        json={"candidate_id": "CAND-101"},
    )
    assert cast_res.status_code == 201
    receipt = cast_res.get_json()["receipt"]
    assert receipt["receipt_code"].startswith("OX7-RCPT-")
    assert "CAND-101" not in json.dumps(receipt)

    # Second vote attempt must fail (One Person, One Vote)
    second_cast = client.post(
        "/api/voting/cast",
        headers={"Authorization": f"Bearer {voter_token}"},
        json={"candidate_id": "CAND-102"},
    )
    assert second_cast.status_code == 403

    # Public receipt verification confirms inclusion without exposing choice
    rcpt_res = client.get(f"/api/receipts/verify/{receipt['receipt_code']}")
    assert rcpt_res.status_code == 200
    rcpt_data = rcpt_res.get_json()
    assert rcpt_data["verified"] is True
    assert "CAND-101" not in json.dumps(rcpt_data)

    # Aggregate tally reflects 1 vote for CAND-101
    results_res = client.get("/api/results")
    assert results_res.status_code == 200
    results_data = results_res.get_json()
    assert results_data["total_votes"] == 1
    cand_101 = next(c for c in results_data["standings"] if c["id"] == "CAND-101")
    assert cand_101["votes"] == 1


def test_verification_config_only_exposes_two_active_modes(client):
    cfg_res = client.get("/api/verification/config")
    assert cfg_res.status_code == 200
    assert cfg_res.get_json()["available_modes"] == ["EMAIL_OTP", "IRIS_BIOMETRIC"]

    admin_token = _admin_login(client)
    bad_mode = client.post(
        "/api/elections/active",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"title": "Test", "status": "LIVE", "verification_mode": "ONE_TIME_TOKEN"},
    )
    assert bad_mode.status_code == 400


def test_tamper_evident_ledger_detection(client):
    admin_token = _admin_login(client)

    ok_res = client.get(
        "/api/integrity/ledger",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert ok_res.status_code == 200
    assert ok_res.get_json()["intact"] is True

    with client.application.app_context():
        entry = LedgerEntry.query.filter_by(block_index=1).first()
        entry.event_summary = "TAMPERED_DATA"
        db.session.commit()

    bad_res = client.get(
        "/api/integrity/ledger",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert bad_res.status_code == 200
    bad_data = bad_res.get_json()
    assert bad_data["intact"] is False
    assert 1 in bad_data["broken_blocks"]


def test_offline_sync_conflict_blocking(client):
    admin_token = _admin_login(client)

    sync_1 = client.post(
        "/api/offline/sync",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "booth_name": "Auditorium Booth",
            "packets": [{"voter_identifier": "22CS001", "candidate_code": "CAND-102"}],
        },
    )
    assert sync_1.status_code == 201
    assert sync_1.get_json()["accepted_votes"] == 1

    sync_2 = client.post(
        "/api/offline/sync",
        headers={"Authorization": f"Bearer {admin_token}"},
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
            json={"email": f"burst{idx}@college.edu"},
        )

    admin_token = _admin_login(client)
    scan_res = client.post(
        "/api/ai/scan",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert scan_res.status_code == 200
    alert_types = [a["alert_type"] for a in scan_res.get_json()["alerts"]]
    assert "OTP_BURST_DETECTED" in alert_types


def _make_iris_vector(seed_phase: float, dims: int = 512) -> list[float]:
    x = np.linspace(0.0, 6.0 * np.pi, dims)
    raw = np.sin(x + seed_phase) + 0.4 * np.cos(2.0 * x - seed_phase)
    return [round(float(v), 6) for v in raw]


def test_iris_biometric_verification_and_duplicate_detection(client):
    vec_voter_1 = _make_iris_vector(0.5)

    v1_res = client.post("/api/verify-iris", json={"iris_vector": vec_voter_1})
    assert v1_res.status_code == 200
    v1_token = v1_res.get_json()["token"]

    vote1 = client.post(
        "/api/vote",
        headers={"Authorization": f"Bearer {v1_token}"},
        json={"candidate_id": "CAND-101", "iris_vector": vec_voter_1},
    )
    assert vote1.status_code == 201
    assert vote1.get_json()["receipt"]["receipt_code"].startswith("OX7-RCPT-")

    noisy_same = [round(float(v * 1.15 + 0.05), 6) for v in vec_voter_1]
    dup_res = client.post("/api/verify-iris", json={"iris_vector": noisy_same})
    assert dup_res.status_code == 409
    dup_data = dup_res.get_json()
    assert dup_data["duplicate"] is True
    assert "DUPLICATE DETECTED" in dup_data["error"]
    assert dup_data["similarity_percent"] >= 65.0
    assert dup_data["original_vote_timestamp"] is not None

    with client.application.app_context():
        alert = SecurityAlert.query.filter_by(alert_type="IRIS_DUPLICATE_ATTEMPT").first()
        assert alert is not None

    vec_voter_2 = _make_iris_vector(2.2)
    v2_res = client.post("/api/verify-iris", json={"iris_vector": vec_voter_2})
    assert v2_res.status_code == 200
    v2_token = v2_res.get_json()["token"]

    vote2 = client.post(
        "/api/vote",
        headers={"Authorization": f"Bearer {v2_token}"},
        json={"candidate_id": "CAND-102", "iris_vector": vec_voter_2},
    )
    assert vote2.status_code == 201

    # Admin deletes Voter 1 iris lock -> Voter 1 can verify and vote again
    admin_token = _admin_login(client)
    list_res = client.get("/api/iris-records", headers={"Authorization": f"Bearer {admin_token}"})
    assert list_res.status_code == 200
    records = list_res.get_json()["records"]
    assert len(records) == 2

    voter1_record = min(records, key=lambda r: r["id"])
    del_res = client.delete(
        f"/api/iris-records/{voter1_record['id']}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert del_res.status_code == 200

    retry_res = client.post("/api/verify-iris", json={"iris_vector": vec_voter_1})
    assert retry_res.status_code == 200
    assert retry_res.get_json()["verified"] is True


def test_organizer_register_and_private_workspace_isolation(client):
    reg_a = client.post(
        "/api/auth/register",
        json={
            "username": "nandha",
            "password": "Password123!",
            "full_name": "Nandha Election",
            "email": "nandha@example.com",
        },
    )
    assert reg_a.status_code == 201
    token_a = reg_a.get_json()["token"]
    org_a = reg_a.get_json()["user"]["organization_id"]

    reg_b = client.post(
        "/api/auth/register",
        json={
            "username": "ram_org",
            "password": "Password123!",
            "full_name": "Ram Election",
        },
    )
    assert reg_b.status_code == 201
    token_b = reg_b.get_json()["token"]
    org_b = reg_b.get_json()["user"]["organization_id"]
    assert org_a != org_b

    # Duplicate username blocked
    dup_reg = client.post(
        "/api/auth/register",
        json={"username": "nandha", "password": "Password123!"},
    )
    assert dup_reg.status_code == 409

    # Organizer A adds a candidate to their private election
    add_cand = client.post(
        "/api/candidates",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"id": "NANDHA-1", "name": "Priya K", "department": "CSE"},
    )
    assert add_cand.status_code == 201

    # Organizer B sees zero candidates in their own empty workspace
    active_b = client.get(
        "/api/elections/active",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert active_b.status_code == 200
    assert active_b.get_json()["candidates"] == []

    # Public elections list contains seeded + registered elections
    list_res = client.get("/api/elections/list")
    assert list_res.status_code == 200
    elections = list_res.get_json()["elections"]
    active_a = client.get(
        "/api/elections/active",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    el_a_id = active_a.get_json()["election"]["id"]
    assert any(e["election_id"] == el_a_id for e in elections)

    # Voter verifies & votes specifically inside Organizer A's election via election_id
    vec = _make_iris_vector(1.1)
    iris_ok = client.post(
        "/api/verify-iris",
        json={"election_id": el_a_id, "iris_vector": vec},
    )
    assert iris_ok.status_code == 200
    voter_token = iris_ok.get_json()["token"]

    vote_res = client.post(
        "/api/vote",
        headers={"Authorization": f"Bearer {voter_token}"},
        json={"candidate_id": "NANDHA-1", "iris_vector": vec},
    )
    assert vote_res.status_code == 201

    # Results scoped by election_id show 1 vote in Organizer A's election and 0 in Organizer B's
    res_a = client.get(f"/api/results?election_id={el_a_id}")
    assert res_a.status_code == 200
    assert res_a.get_json()["total_votes"] == 1

    el_b_id = active_b.get_json()["election"]["id"]
    res_b = client.get(f"/api/results?election_id={el_b_id}")
    assert res_b.status_code == 200
    assert res_b.get_json()["total_votes"] == 0

    # QR code generation works for shareable link
    qr_res = client.get(f"/api/elections/qr?election_id={el_a_id}")
    assert qr_res.status_code == 200
    assert qr_res.get_json()["qr_image"].startswith("data:image/png;base64,")

    # Reset votes clears Organizer A's votes cleanly while keeping candidates
    reset_res = client.post(
        "/api/elections/reset-votes",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert reset_res.status_code == 200
    assert reset_res.get_json()["cleared"]["votes"] == 1

    res_a_after = client.get(f"/api/results?election_id={el_a_id}")
    assert res_a_after.status_code == 200
    assert res_a_after.get_json()["total_votes"] == 0
    assert len(res_a_after.get_json()["standings"]) == 1


def test_multiple_elections_turnout_expiry_and_change_password(client):
    reg = client.post(
        "/api/auth/register",
        json={"username": "host_multi", "password": "OldPass123!"},
    )
    assert reg.status_code == 201
    tok = reg.get_json()["token"]

    # Create a 2nd election with expected_voters = 20
    create_res = client.post(
        "/api/elections/create",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "title": "Sports Secretary 2026",
            "status": "LIVE",
            "verification_mode": "IRIS_BIOMETRIC",
            "expected_voters": 20,
        },
    )
    assert create_res.status_code == 201
    el2_id = create_res.get_json()["election"]["id"]

    my_res = client.get(
        "/api/elections/my",
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert my_res.status_code == 200
    assert len(my_res.get_json()["elections"]) == 2

    # Add candidate to 2nd election & cast 1 vote -> turnout 5.0% + 1 hourly bucket
    c_res = client.post(
        "/api/candidates",
        headers={"Authorization": f"Bearer {tok}"},
        json={"election_id": el2_id, "id": "SPORT-1", "name": "Karthik S"},
    )
    assert c_res.status_code == 201

    vec = _make_iris_vector(0.8)
    v_res = client.post("/api/verify-iris", json={"election_id": el2_id, "iris_vector": vec})
    assert v_res.status_code == 200
    v_tok = v_res.get_json()["token"]

    vote_res = client.post(
        "/api/vote",
        headers={"Authorization": f"Bearer {v_tok}"},
        json={"candidate_id": "SPORT-1", "iris_vector": vec},
    )
    assert vote_res.status_code == 201

    results_res = client.get(f"/api/results?election_id={el2_id}")
    assert results_res.status_code == 200
    r_json = results_res.get_json()
    assert r_json["expected_voters"] == 20
    assert r_json["turnout_percent"] == 5.0
    assert len(r_json["hourly_votes"]) == 1

    # Setting a past end_time auto-closes the election cleanly
    save_past = client.post(
        "/api/elections/active",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "election_id": el2_id,
            "title": "Sports Secretary 2026",
            "status": "LIVE",
            "verification_mode": "IRIS_BIOMETRIC",
            "end_time": "2020-01-01T00:00:00+00:00",
        },
    )
    assert save_past.status_code == 200
    assert save_past.get_json()["status"] == "CLOSED"

    blocked_cfg = client.get(f"/api/verification/config?election_id={el2_id}")
    assert blocked_cfg.status_code == 404

    # Change password works & new password signs in
    pw_res = client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {tok}"},
        json={"current_password": "OldPass123!", "new_password": "NewPass456!"},
    )
    assert pw_res.status_code == 200

    relogin = client.post(
        "/api/auth/login",
        json={"username": "host_multi", "password": "NewPass456!"},
    )
    assert relogin.status_code == 200


def test_secondary_face_verification_and_duplicate_detection(client):
    iris_vec = _make_iris_vector(0.4, dims=512)
    face_vec = _make_iris_vector(1.7, dims=1024)

    # Voter 1 votes via Iris
    v1_iris = client.post("/api/verify-iris", json={"iris_vector": iris_vec})
    assert v1_iris.status_code == 200
    vote1 = client.post(
        "/api/vote",
        headers={"Authorization": f"Bearer {v1_iris.get_json()['token']}"},
        json={"candidate_id": "CAND-101", "iris_vector": iris_vec},
    )
    assert vote1.status_code == 201

    # Voter 2 (with eye problem) switches to secondary Face verification and votes cleanly
    v2_face = client.post("/api/verify-face", json={"face_vector": face_vec})
    assert v2_face.status_code == 200
    assert v2_face.get_json()["verification_method"] == "FACE_RECOGNITION"

    vote2 = client.post(
        "/api/vote",
        headers={"Authorization": f"Bearer {v2_face.get_json()['token']}"},
        json={"candidate_id": "CAND-102", "face_vector": face_vec},
    )
    assert vote2.status_code == 201

    # Repeat attempt using nearly identical face vector is blocked (threshold >= 0.78)
    same_face = [round(float(v * 1.1 + 0.02), 6) for v in face_vec]
    dup_face = client.post("/api/verify-face", json={"face_vector": same_face})
    assert dup_face.status_code == 409
    assert dup_face.get_json()["duplicate"] is True

    # Organizer sees both IRIS and FACE locks in /api/iris-records
    admin_tok = _admin_login(client)
    recs = client.get("/api/iris-records", headers={"Authorization": f"Bearer {admin_tok}"})
    assert recs.status_code == 200
    types = {r["biometric_type"] for r in recs.get_json()["records"]}
    assert types == {"IRIS", "FACE"}

    # Cannot delete candidate who already has votes (Hole #2 guard)
    del_voted = client.delete(
        "/api/candidates/CAND-101",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert del_voted.status_code == 409

    # Candidate with 0 votes can still be deleted cleanly
    del_unvoted = client.delete(
        "/api/candidates/CAND-103",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert del_unvoted.status_code == 200

    # Reusing a candidate code in a 2nd election links it cleanly to that election
    el2_res = client.post(
        "/api/elections/create",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"title": "Second Poll 2026", "status": "LIVE", "verification_mode": "EMAIL_OTP"},
    )
    assert el2_res.status_code == 201
    el2_id = el2_res.get_json()["election"]["id"]

    reuse_res = client.post(
        "/api/candidates",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"election_id": el2_id, "id": "CAND-101", "name": "Aarav Kumar"},
    )
    assert reuse_res.status_code == 201

    el2_cands = client.get(f"/api/candidates?election_id={el2_id}")
    assert el2_cands.status_code == 200
    assert [c["id"] for c in el2_cands.get_json()["candidates"]] == ["CAND-101"]
