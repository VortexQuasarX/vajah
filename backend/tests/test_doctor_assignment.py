from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import app.database as database_mod
from app.config import settings
from app.main import app
from app.models import CaseInvite, User
from app.services.assignment_service import expire_overdue_invites, now_utc

CASE_BODY = {
    "entry_mode": "family",
    "language_code": "en-IN",
    "deceased_name": "Assign Test",
    "age_years": 50,
    "sex": "male",
    "respondent_relation": "son",
    "consent_given": True,
}


@pytest.fixture(autouse=True)
def _signup_code(monkeypatch):
    monkeypatch.setattr(settings, "privileged_signup_code", "invite-code-for-tests")


def _auth(res):
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _family(client, name, district):
    return _auth(
        client.post(
            "/api/auth/signup",
            json={"username": name, "password": "longenough1", "role": "user", "full_name": name, "district": district},
        )
    )


def _doctor(client, name, district, active_hours_ago=1.0):
    headers = _auth(
        client.post(
            "/api/auth/signup",
            json={
                "username": name,
                "password": "longenough1",
                "role": "doctor",
                "full_name": f"Dr {name}",
                "district": district,
                "invite_code": "invite-code-for-tests",
            },
        )
    )
    db = database_mod.SessionLocal()
    try:
        u = db.query(User).filter(User.username == name).first()
        u.last_active_at = None if active_hours_ago is None else now_utc() - timedelta(hours=active_hours_ago)
        db.commit()
    finally:
        db.close()
    return headers


def _new_case(client, headers):
    return client.post("/api/cases", json=CASE_BODY, headers=headers).json()["id"]


def _force_overdue(invite_id):
    db = database_mod.SessionLocal()
    try:
        inv = db.query(CaseInvite).filter(CaseInvite.id == invite_id).first()
        inv.expires_at = now_utc() - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()


def test_doctor_options_are_ranked_local_active_then_least_busy():
    with TestClient(app) as client:
        d = "Rank-town"
        owner = _family(client, "rank_owner", d)
        _doctor(client, "rank_far", "Elsewhere-ville", active_hours_ago=1)
        _doctor(client, "rank_idle", d, active_hours_ago=500)
        _doctor(client, "rank_busy", d, active_hours_ago=1)
        _doctor(client, "rank_free", d, active_hours_ago=2)

        # make rank_busy busier than rank_free by giving it an accepted case
        other_owner = _family(client, "rank_other_owner", d)
        busy_headers = _auth(client.post("/api/auth/login", json={"username": "rank_busy", "password": "longenough1"}))
        other_case = _new_case(client, other_owner)
        inv = client.post(f"/api/cases/{other_case}/invites", json={"doctor_username": "rank_busy"}, headers=other_owner).json()
        client.post(f"/api/invites/{inv['id']}/accept", headers=busy_headers)

        case_id = _new_case(client, owner)
        options = client.get(f"/api/cases/{case_id}/doctors", headers=owner).json()
        order = [o["username"] for o in options if o["username"].startswith("rank_") and o["username"] != "rank_owner"]
        assert order == ["rank_free", "rank_busy", "rank_idle", "rank_far"]
        by = {o["username"]: o for o in options}
        assert by["rank_free"]["same_district"] and by["rank_free"]["active"]
        assert not by["rank_idle"]["active"]
        assert not by["rank_far"]["same_district"]
        assert by["rank_busy"]["open_cases"] == 1
        assert "email" not in by["rank_free"] and "professional_id" not in by["rank_free"]


def test_auto_assign_picks_best_doctor_and_is_idempotent():
    with TestClient(app) as client:
        d = "Auto-town"
        owner = _family(client, "auto_owner", d)
        _doctor(client, "auto_idle", d, active_hours_ago=900)
        _doctor(client, "auto_best", d, active_hours_ago=1)
        case_id = _new_case(client, owner)

        res = client.post(f"/api/cases/{case_id}/invites/auto", headers=owner)
        assert res.status_code == 201
        assert res.json()["doctor_username"] == "auto_best"
        assert res.json()["source"] == "auto"
        assert res.json()["expires_at"] is not None

        again = client.post(f"/api/cases/{case_id}/invites/auto", headers=owner)
        assert again.json()["id"] == res.json()["id"]
        assert len(client.get(f"/api/cases/{case_id}/invites", headers=owner).json()) == 1


def test_overdue_invite_expires_and_passes_to_next_doctor():
    with TestClient(app) as client:
        d = "Expire-town"
        owner = _family(client, "exp_owner", d)
        first = _doctor(client, "exp_first", d, active_hours_ago=1)
        _doctor(client, "exp_second", d, active_hours_ago=5)
        case_id = _new_case(client, owner)

        inv = client.post(f"/api/cases/{case_id}/invites/auto", headers=owner).json()
        assert inv["doctor_username"] == "exp_first"
        _force_overdue(inv["id"])

        invites = client.get(f"/api/cases/{case_id}/invites", headers=owner).json()
        by_doc = {i["doctor_username"]: i for i in invites}
        assert by_doc["exp_first"]["status"] == "expired"
        assert by_doc["exp_second"]["status"] == "pending"
        assert by_doc["exp_second"]["source"] == "escalation"

        # the first doctor can no longer accept
        assert client.post(f"/api/invites/{inv['id']}/accept", headers=first).status_code == 409
        assert client.get(f"/api/cases/{case_id}", headers=first).status_code == 404


def test_background_sweep_function_escalates_without_any_request():
    with TestClient(app) as client:
        d = "Sweep-town"
        owner = _family(client, "sweep_owner", d)
        _doctor(client, "sweep_a", d, active_hours_ago=1)
        _doctor(client, "sweep_b", d, active_hours_ago=2)
        case_id = _new_case(client, owner)
        inv = client.post(f"/api/cases/{case_id}/invites/auto", headers=owner).json()
        _force_overdue(inv["id"])

        db = database_mod.SessionLocal()
        try:
            assert expire_overdue_invites(db) >= 1
        finally:
            db.close()
        statuses = {i["doctor_username"]: i["status"] for i in client.get(f"/api/cases/{case_id}/invites", headers=owner).json()}
        assert statuses == {"sweep_a": "expired", "sweep_b": "pending"}


def test_decline_hands_case_to_next_doctor_and_respects_cap(monkeypatch):
    with TestClient(app) as client:
        d = "Decline-town"
        owner = _family(client, "dec_owner", d)
        first = _doctor(client, "dec_first", d, active_hours_ago=1)
        second = _doctor(client, "dec_second", d, active_hours_ago=2)
        _doctor(client, "dec_third", d, active_hours_ago=3)
        case_id = _new_case(client, owner)

        i1 = client.post(f"/api/cases/{case_id}/invites", json={"doctor_username": "dec_first"}, headers=owner).json()
        assert client.post(f"/api/invites/{i1['id']}/decline", headers=first).status_code == 200
        pend = [i for i in client.get(f"/api/cases/{case_id}/invites", headers=owner).json() if i["status"] == "pending"]
        assert [p["doctor_username"] for p in pend] == ["dec_second"]

        # with the cap reached, another decline does not create more invites
        monkeypatch.setattr(settings, "invite_max_escalations", 2)
        assert client.post(f"/api/invites/{pend[0]['id']}/decline", headers=second).status_code == 200
        statuses = [i["status"] for i in client.get(f"/api/cases/{case_id}/invites", headers=owner).json()]
        assert statuses == ["declined", "declined"]
        # owner can still fall back to auto, which skips doctors already asked
        res = client.post(f"/api/cases/{case_id}/invites/auto", headers=owner)
        assert res.status_code == 201 and res.json()["doctor_username"] == "dec_third"


def test_revoking_an_invite_does_not_trigger_escalation():
    with TestClient(app) as client:
        d = "Revoke-town"
        owner = _family(client, "rev_owner", d)
        _doctor(client, "rev_a", d, active_hours_ago=1)
        _doctor(client, "rev_b", d, active_hours_ago=2)
        case_id = _new_case(client, owner)
        a = client.post(f"/api/cases/{case_id}/invites", json={"doctor_username": "rev_a"}, headers=owner).json()
        client.delete(f"/api/cases/{case_id}/invites/{a['id']}", headers=owner)
        invites = client.get(f"/api/cases/{case_id}/invites", headers=owner).json()
        assert [i["status"] for i in invites] == ["revoked"]
