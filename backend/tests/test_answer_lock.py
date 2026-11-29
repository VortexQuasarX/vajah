import pytest
from fastapi.testclient import TestClient

import app.database as database_mod
from app.main import app
from app.models import CauseSignature, WhoAnswer

CASE = {"entry_mode": "family", "language_code": "en-IN", "deceased_name": "Lock Test", "age_years": 50, "sex": "male"}
LOCKED = "can no longer be changed"


def _auth(res):
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _turn(client, h, cid, text, **extra):
    return client.post(f"/api/interview/{cid}/turn", headers=h, data={"text_input": text, **extra})


def _signed_case(client, name):
    """A family case with real answers, read back, confirmed and signed by an assigned doctor."""
    owner = _auth(client.post("/api/auth/signup", json={"username": name, "password": "a fine passphrase 1", "role": "user", "full_name": name}))
    doctor = _auth(client.post("/api/auth/login", json={"username": "dr_rohtak", "password": "doctor123"}))
    cid = client.post("/api/cases", json=CASE, headers=owner).json()["id"]
    client.post(f"/api/interview/{cid}/start", headers=owner)
    _turn(client, owner, cid, "yes")
    _turn(client, owner, cid, "no, it was last week", current_question_id="Id10019")
    _turn(client, owner, cid, "yes he had a fever", current_question_id="Id10077")
    assert client.post(f"/api/cases/{cid}/readback", headers=owner).status_code == 200
    client.patch(f"/api/cases/{cid}/status", json={"status": "ready_for_review"}, headers=owner)
    client.post(f"/api/cases/{cid}/readback/confirm", headers=owner, data={"confirmed": "true"})
    inv = client.post(f"/api/cases/{cid}/invites", json={"doctor_username": "dr_rohtak"}, headers=owner).json()["id"]
    client.post(f"/api/invites/{inv}/accept", headers=doctor)
    client.post(f"/api/cases/{cid}/cause/compute", headers=doctor)
    signed = client.post(f"/api/cases/{cid}/cause/sign", json={"final_cause": "Heart attack", "final_icd10": "I21"}, headers=doctor)
    assert signed.status_code == 200
    return cid, owner, doctor, signed.json()


def _answers(client, h, cid):
    return {a["who_question_id"]: (a["status"], a["normalized_value"]) for a in client.get(f"/api/cases/{cid}", headers=h).json()["who_answers"]}


def test_signed_case_rejects_every_way_of_changing_answers_or_status():
    with TestClient(app) as client:
        cid, owner, doctor, _ = _signed_case(client, "lock_a")
        before = _answers(client, owner, cid)
        assert any(v[0] == "answered" for v in before.values())  # there really are answers to protect

        attempts = [
            client.post(f"/api/interview/{cid}/start", headers=owner),
            _turn(client, owner, cid, "actually no fever, he had a cough", current_question_id="Id10147"),
            _turn(client, owner, cid, "", silence_detected="true"),
            client.post(f"/api/cases/{cid}/readback/confirm", headers=owner, data={"correction_text": "no fever at all"}),
            client.post(f"/api/cases/{cid}/readback/confirm", headers=owner, data={"confirmed": "true"}),
            client.post(f"/api/cases/{cid}/cause/compute", headers=doctor),
        ]
        for status in ("in_progress", "paused", "stopped", "ready_for_review"):
            attempts.append(client.patch(f"/api/cases/{cid}/status", json={"status": status}, headers=owner))
        for res in attempts:
            assert res.status_code == 409, res.request.url
            assert LOCKED in res.json()["detail"] and "amend" in res.json()["detail"]

        case = client.get(f"/api/cases/{cid}", headers=owner).json()
        assert case["status"] == "signed" and case["readback_confirmed"] is True
        assert _answers(client, owner, cid) == before


def test_a_signed_case_can_still_be_read_and_its_cause_amended():
    with TestClient(app) as client:
        cid, owner, doctor, _ = _signed_case(client, "lock_b")
        stored = client.get(f"/api/cases/{cid}", headers=owner).json()["readback_summary_hi"]
        assert stored

        res = client.post(f"/api/cases/{cid}/readback", headers=owner)  # the review page loads this
        assert res.status_code == 200 and res.json()["summary_hi"] == stored
        assert client.get(f"/api/cases/{cid}/cause", headers=doctor).status_code == 200

        amend = {"final_cause": "Stroke", "final_icd10": "I64", "amendment_reason": "Imaging report received"}
        assert client.post(f"/api/cases/{cid}/cause/amend", json=amend, headers=doctor).status_code == 200
        assert client.delete(f"/api/cases/{cid}/audio", headers=owner).status_code == 200  # privacy actions still work
        c = client.post(f"/api/cases/{cid}/consent/withdraw", headers=owner).json()
        assert c["consent_status"] == "withdrawn" and c["status"] == "signed"


def test_unsigned_cases_can_still_be_corrected_during_review():
    with TestClient(app) as client:
        owner = _auth(client.post("/api/auth/signup", json={"username": "lock_c", "password": "a fine passphrase 1", "role": "user", "full_name": "lock_c"}))
        cid = client.post("/api/cases", json=CASE, headers=owner).json()["id"]
        client.post(f"/api/interview/{cid}/start", headers=owner)
        _turn(client, owner, cid, "yes")
        _turn(client, owner, cid, "yes he had a fever", current_question_id="Id10147")
        res = client.post(f"/api/cases/{cid}/readback/confirm", headers=owner, data={"correction_text": "no fever"})
        assert res.status_code == 200 and res.json()["readback_confirmed"] is False


def test_answers_are_fingerprinted_when_signed_and_tampering_is_flagged():
    with TestClient(app) as client:
        cid, owner, doctor, signed = _signed_case(client, "lock_d")
        assert signed["answers_intact"] is True
        assert client.get(f"/api/cases/{cid}/cause", headers=doctor).json()["answers_intact"] is True

        # someone edits the database directly, bypassing the API
        db = database_mod.SessionLocal()
        try:
            row = db.query(WhoAnswer).filter(WhoAnswer.case_id == cid, WhoAnswer.status == "answered").first()
            row.normalized_value = "TAMPERED"
            db.commit()
        finally:
            db.close()
        assert client.get(f"/api/cases/{cid}/cause", headers=doctor).json()["answers_intact"] is False

        # an amendment must not "launder" the change by re-fingerprinting the altered answers
        amend = {"final_cause": "Stroke", "final_icd10": "I64", "amendment_reason": "Reviewed again"}
        res = client.post(f"/api/cases/{cid}/cause/amend", json=amend, headers=doctor)
        assert res.status_code == 200 and res.json()["answers_intact"] is False


def test_cases_signed_before_fingerprints_existed_report_unknown_and_are_still_locked():
    with TestClient(app) as client:
        cid, owner, doctor, _ = _signed_case(client, "lock_e")
        # simulate a case signed by an older version: the signature has no fingerprint
        db = database_mod.SessionLocal()
        try:
            for sig in db.query(CauseSignature).filter(CauseSignature.case_id == cid).all():
                sig.answers_digest = None
                sig.answers_snapshot = None
            db.commit()
        finally:
            db.close()

        assert client.get(f"/api/cases/{cid}/cause", headers=doctor).json()["answers_intact"] is None
        assert client.patch(f"/api/cases/{cid}/status", json={"status": "in_progress"}, headers=owner).status_code == 409
        res = client.post(f"/api/cases/{cid}/readback/confirm", headers=owner, data={"correction_text": "no fever"})
        assert res.status_code == 409

        # amending such a case fingerprints the answers as they are at that point
        amend = {"final_cause": "Stroke", "final_icd10": "I64", "amendment_reason": "Reviewed again"}
        assert client.post(f"/api/cases/{cid}/cause/amend", json=amend, headers=doctor).json()["answers_intact"] is True
