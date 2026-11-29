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


def _confirm_readback(client, case_id, headers):
    res = client.post(f"/api/cases/{case_id}/readback/confirm", headers=headers, data={"confirmed": "true"})
    assert res.status_code == 200 and res.json()["readback_confirmed"] is True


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
        client.patch(f"/api/cases/{case_id}/status", json={"status": "ready_for_review"}, headers=jo)
        _confirm_readback(client, case_id, jo)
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


def test_signing_is_blocked_until_case_is_ready_for_review():
    with TestClient(app) as client:
        kim = _family(client, "kim_ac")
        doctor = _login(client, "dr_rohtak", "doctor123")
        case_id = client.post("/api/cases", json=CASE_BODY, headers=kim).json()["id"]
        inv_id = client.post(f"/api/cases/{case_id}/invites", json={"doctor_username": "dr_rohtak"}, headers=kim).json()["id"]
        client.post(f"/api/invites/{inv_id}/accept", headers=doctor)
        client.post(f"/api/cases/{case_id}/cause/compute", headers=doctor)
        sign = {"final_cause": "Heart attack", "final_icd10": "I21"}

        # a new case is in_progress; a paused case is not signable either
        for status in ("in_progress", "paused", "stopped"):
            client.patch(f"/api/cases/{case_id}/status", json={"status": status}, headers=kim)
            res = client.post(f"/api/cases/{case_id}/cause/sign", json=sign, headers=doctor)
            assert res.status_code == 409, status
            assert "not ready for signing" in res.json()["detail"]

        # status alone is not enough: the family must also have confirmed the read-back
        client.patch(f"/api/cases/{case_id}/status", json={"status": "ready_for_review"}, headers=kim)
        res = client.post(f"/api/cases/{case_id}/cause/sign", json=sign, headers=doctor)
        assert res.status_code == 409 and "read-back" in res.json()["detail"]

        _confirm_readback(client, case_id, kim)
        assert client.post(f"/api/cases/{case_id}/cause/sign", json=sign, headers=doctor).status_code == 200

        # once signed, it cannot be signed again
        again = client.post(f"/api/cases/{case_id}/cause/sign", json=sign, headers=doctor)
        assert again.status_code == 409 and "already been signed" in again.json()["detail"]


def _signed_case(client, owner_name):
    owner = _family(client, owner_name)
    doctor = _login(client, "dr_rohtak", "doctor123")
    case_id = client.post("/api/cases", json=CASE_BODY, headers=owner).json()["id"]
    inv_id = client.post(f"/api/cases/{case_id}/invites", json={"doctor_username": "dr_rohtak"}, headers=owner).json()["id"]
    client.post(f"/api/invites/{inv_id}/accept", headers=doctor)
    client.post(f"/api/cases/{case_id}/cause/compute", headers=doctor)
    client.patch(f"/api/cases/{case_id}/status", json={"status": "ready_for_review"}, headers=owner)
    _confirm_readback(client, case_id, owner)
    res = client.post(
        f"/api/cases/{case_id}/cause/sign", json={"final_cause": "Heart attack", "final_icd10": "I21"}, headers=doctor
    )
    assert res.status_code == 200 and res.json()["version"] == 1
    return case_id, owner, doctor


def test_amendment_keeps_full_history():
    with TestClient(app) as client:
        case_id, owner, doctor = _signed_case(client, "lee_ac")
        amend = {"final_cause": "Stroke", "final_icd10": "I64", "amendment_reason": "Imaging report received later"}

        res = client.post(f"/api/cases/{case_id}/cause/amend", json=amend, headers=doctor)
        assert res.status_code == 200
        assert res.json()["final_cause"] == "Stroke" and res.json()["version"] == 2

        second = {"final_cause": "Hemorrhagic stroke", "final_icd10": "I61", "amendment_reason": "Refined by neurologist"}
        assert client.post(f"/api/cases/{case_id}/cause/amend", json=second, headers=doctor).json()["version"] == 3

        for headers in (doctor, owner):  # both the assigned doctor and the case owner can read history
            hist = client.get(f"/api/cases/{case_id}/cause/history", headers=headers).json()
            assert [(h["version"], h["action"], h["final_icd10"]) for h in hist] == [
                (1, "sign", "I21"),
                (2, "amend", "I64"),
                (3, "amend", "I61"),
            ]
            assert hist[0]["amendment_reason"] is None
            assert hist[1]["amendment_reason"] == "Imaging report received later"
            assert hist[2]["signed_by_name"]


def test_amendment_rules():
    with TestClient(app) as client:
        case_id, owner, doctor = _signed_case(client, "max_ac")
        outsider = _family(client, "outsider_ac")
        amend = {"final_cause": "Stroke", "final_icd10": "I64", "amendment_reason": "New information"}

        assert client.post(f"/api/cases/{case_id}/cause/amend", json=amend, headers=owner).status_code == 403
        assert client.post(f"/api/cases/{case_id}/cause/amend", json=amend, headers=outsider).status_code == 403
        assert client.get(f"/api/cases/{case_id}/cause/history", headers=outsider).status_code == 404

        # reason required, and the amendment must actually change something
        assert client.post(f"/api/cases/{case_id}/cause/amend", json={**amend, "amendment_reason": ""}, headers=doctor).status_code == 422
        same = {"final_cause": "Heart attack", "final_icd10": "I21", "amendment_reason": "No real change"}
        assert client.post(f"/api/cases/{case_id}/cause/amend", json=same, headers=doctor).status_code == 400

        # an unsigned case cannot be amended
        fresh = client.post("/api/cases", json=CASE_BODY, headers=owner).json()["id"]
        assert client.post(f"/api/cases/{fresh}/cause/amend", json=amend, headers=doctor).status_code in (404, 409)

        # a doctor whose access was revoked can no longer amend
        invites = client.get(f"/api/cases/{case_id}/invites", headers=owner).json()
        client.delete(f"/api/cases/{case_id}/invites/{invites[0]['id']}", headers=owner)
        assert client.post(f"/api/cases/{case_id}/cause/amend", json=amend, headers=doctor).status_code == 404


def test_legacy_signed_case_gets_original_as_version_one():
    with TestClient(app) as client:
        asha = _login(client, "asha_rohtak", "asha123")
        doctor = _login(client, "dr_rohtak", "doctor123")
        cases = client.get("/api/cases", headers=asha).json()
        signed = next(c for c in cases if c["status"] == "signed")  # seeded before history existed
        inv_id = client.post(f"/api/cases/{signed['id']}/invites", json={"doctor_username": "dr_rohtak"}, headers=asha).json()["id"]
        client.post(f"/api/invites/{inv_id}/accept", headers=doctor)

        before = client.get(f"/api/cases/{signed['id']}/cause/history", headers=doctor).json()
        assert [h["version"] for h in before] == [1]
        original_cause = before[0]["final_cause"]

        amend = {"final_cause": "Revised cause", "final_icd10": "R99", "amendment_reason": "Reviewed on second look"}
        assert client.post(f"/api/cases/{signed['id']}/cause/amend", json=amend, headers=doctor).json()["version"] == 2
        after = client.get(f"/api/cases/{signed['id']}/cause/history", headers=doctor).json()
        assert [(h["version"], h["final_cause"]) for h in after] == [(1, original_cause), (2, "Revised cause")]
