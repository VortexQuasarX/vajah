from fastapi.testclient import TestClient

from app.main import app

CASE_BODY = {
    "entry_mode": "family",
    "language_code": "en-IN",
    "deceased_name": "Access Test",
    "age_years": 50,
    "sex": "male",
    "respondent_relation": "son",
    "consent_given": True,
}


def _login(client, username, password):
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _family(client, name):
    res = client.post(
        "/api/auth/signup",
        json={"username": name, "password": "longenough1", "role": "user", "full_name": name},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_users_only_see_and_touch_their_own_cases():
    with TestClient(app) as client:
        alice = _family(client, "alice_ac")
        bob = _family(client, "bob_ac")

        case_id = client.post("/api/cases", json=CASE_BODY, headers=alice).json()["id"]

        assert [c["id"] for c in client.get("/api/cases", headers=alice).json()] == [case_id]
        assert client.get("/api/cases", headers=bob).json() == []

        assert client.get(f"/api/cases/{case_id}", headers=alice).status_code == 200
        probes = [
            ("get", f"/api/cases/{case_id}"),
            ("patch", f"/api/cases/{case_id}/status"),
            ("delete", f"/api/cases/{case_id}/audio"),
            ("post", f"/api/cases/{case_id}/readback"),
            ("post", f"/api/cases/{case_id}/cause/compute"),
            ("get", f"/api/cases/{case_id}/cause"),
            ("post", f"/api/interview/{case_id}/start"),
            ("get", f"/api/claims/{case_id}"),
        ]
        for method, url in probes:
            kwargs = {"json": {"status": "stopped"}} if method == "patch" else {}
            res = getattr(client, method)(url, headers=bob, **kwargs)
            assert res.status_code == 404, (method, url, res.status_code)

        assert client.delete(f"/api/cases/{case_id}/audio", headers=alice).status_code == 200


def test_metrics_are_scoped_to_visible_cases():
    with TestClient(app) as client:
        carol = _family(client, "carol_ac")
        assert client.get("/api/cases/metrics/summary", headers=carol).json()["total_cases"] == 0
        client.post("/api/cases", json=CASE_BODY, headers=carol)
        assert client.get("/api/cases/metrics/summary", headers=carol).json()["total_cases"] == 1


def test_doctor_has_no_access_without_an_accepted_invite():
    with TestClient(app) as client:
        dave = _family(client, "dave_ac")
        doctor = _login(client, "dr_rohtak", "doctor123")
        case_id = client.post("/api/cases", json=CASE_BODY, headers=dave).json()["id"]

        assert client.get(f"/api/cases/{case_id}", headers=doctor).status_code == 404
        assert client.post(f"/api/cases/{case_id}/cause/compute", headers=doctor).status_code == 404
        assert client.get(f"/api/claims/{case_id}", headers=doctor).status_code == 404
        assert all(c["id"] != case_id for c in client.get("/api/cases", headers=doctor).json())

        # a pending invite is still not access
        client.post(f"/api/cases/{case_id}/invites", json={"doctor_username": "dr_rohtak"}, headers=dave)
        assert client.get(f"/api/cases/{case_id}", headers=doctor).status_code == 404


def test_invite_accept_flow_grants_review_only_for_that_case():
    with TestClient(app) as client:
        gina = _family(client, "gina_ac")
        doctor = _login(client, "dr_rohtak", "doctor123")
        case_id = client.post("/api/cases", json=CASE_BODY, headers=gina).json()["id"]
        other_id = client.post("/api/cases", json=CASE_BODY, headers=gina).json()["id"]

        inv = client.post(f"/api/cases/{case_id}/invites", json={"doctor_username": "dr_rohtak"}, headers=gina)
        assert inv.status_code == 201
        invite_id = inv.json()["id"]
        # idempotent
        assert client.post(f"/api/cases/{case_id}/invites", json={"doctor_username": "dr_rohtak"}, headers=gina).json()["id"] == invite_id

        pending = client.get("/api/invites", headers=doctor).json()
        mine = next(i for i in pending if i["id"] == invite_id)
        assert set(mine) == {"id", "case_id", "invited_by_name", "age_years", "sex", "status", "created_at", "expires_at"}

        assert client.post(f"/api/invites/{invite_id}/accept", headers=doctor).status_code == 200
        assert client.post(f"/api/invites/{invite_id}/accept", headers=doctor).status_code == 409

        assert client.get(f"/api/cases/{case_id}", headers=doctor).status_code == 200
        assert client.post(f"/api/cases/{case_id}/cause/compute", headers=doctor).status_code == 200
        assert client.get(f"/api/claims/{case_id}", headers=doctor).status_code == 200
        assert [c["id"] for c in client.get("/api/cases", headers=doctor).json()] == [case_id]

        # assigned doctor still cannot run interview, purge audio, or touch the other case
        assert client.delete(f"/api/cases/{case_id}/audio", headers=doctor).status_code == 404
        assert client.post(f"/api/interview/{case_id}/start", headers=doctor).status_code == 404
        assert client.get(f"/api/cases/{other_id}", headers=doctor).status_code == 404

        # revoking removes access immediately
        assert client.delete(f"/api/cases/{case_id}/invites/{invite_id}", headers=gina).status_code == 200
        assert client.get(f"/api/cases/{case_id}", headers=doctor).status_code == 404


def test_invite_permissions_and_validation():
    with TestClient(app) as client:
        hal = _family(client, "hal_ac")
        ivy = _family(client, "ivy_ac")
        doctor = _login(client, "dr_rohtak", "doctor123")
        case_id = client.post("/api/cases", json=CASE_BODY, headers=hal).json()["id"]

        # only the owner can invite; target must be a doctor
        assert client.post(f"/api/cases/{case_id}/invites", json={"doctor_username": "dr_rohtak"}, headers=ivy).status_code == 404
        assert client.post(f"/api/cases/{case_id}/invites", json={"doctor_username": "asha_rohtak"}, headers=hal).status_code == 404
        assert client.post(f"/api/cases/{case_id}/invites", json={"doctor_username": "nobody"}, headers=hal).status_code == 404
        # doctors cannot invite, non-doctors have no invite inbox
        assert client.post(f"/api/cases/{case_id}/invites", json={"doctor_username": "dr_rohtak"}, headers=doctor).status_code == 404
        assert client.get("/api/invites", headers=hal).status_code == 403

        inv_id = client.post(f"/api/cases/{case_id}/invites", json={"doctor_username": "dr_rohtak"}, headers=hal).json()["id"]
        # a different user cannot answer or revoke it
        assert client.post(f"/api/invites/{inv_id}/accept", headers=ivy).status_code == 403
        assert client.delete(f"/api/cases/{case_id}/invites/{inv_id}", headers=ivy).status_code == 404

        # decline, then owner can re-invite
        assert client.post(f"/api/invites/{inv_id}/decline", headers=doctor).status_code == 200
        assert client.get(f"/api/cases/{case_id}", headers=doctor).status_code == 404
        again = client.post(f"/api/cases/{case_id}/invites", json={"doctor_username": "dr_rohtak"}, headers=hal).json()
        assert again["status"] == "pending"


def test_only_assigned_doctor_can_sign():
    with TestClient(app) as client:
        jo = _family(client, "jo_ac")
        doctor = _login(client, "dr_rohtak", "doctor123")
        case_id = client.post("/api/cases", json=CASE_BODY, headers=jo).json()["id"]
        sign = {"final_cause": "Heart attack", "final_icd10": "I21", "doctor_override_note": ""}

        assert client.post(f"/api/cases/{case_id}/cause/sign", json=sign, headers=doctor).status_code == 404
        inv_id = client.post(f"/api/cases/{case_id}/invites", json={"doctor_username": "dr_rohtak"}, headers=jo).json()["id"]
        client.post(f"/api/invites/{inv_id}/accept", headers=doctor)
        client.post(f"/api/cases/{case_id}/cause/compute", headers=doctor)
        assert client.post(f"/api/cases/{case_id}/cause/sign", json=sign, headers=doctor).status_code == 200


def test_claim_update_requires_case_ownership():
    with TestClient(app) as client:
        erin = _family(client, "erin_ac")
        frank = _family(client, "frank_ac")
        case_id = client.post("/api/cases", json=CASE_BODY, headers=erin).json()["id"]
        claims = client.post(
            f"/api/claims/{case_id}/assess",
            headers=erin,
            json={"is_main_earner": True, "has_bpl_card": True, "has_pmjjby": False, "has_pmsby": False, "has_widow": False},
        ).json()
        claim_id = claims[0]["id"]

        assert client.patch(f"/api/claims/{claim_id}", headers=frank, json={"claim_status": "submitted"}).status_code == 404
        assert client.patch(f"/api/claims/{claim_id}", headers=erin, json={"claim_status": "submitted"}).status_code == 200
