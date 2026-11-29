import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.services.consent_service import CONSENT_VERSION, classify_consent, consent_script

CASE = {"entry_mode": "family", "language_code": "en-IN", "deceased_name": "Consent Test", "age_years": 50, "sex": "male"}


def _owner(client, name):
    res = client.post(
        "/api/auth/signup", json={"username": name, "password": "longenough1", "role": "user", "full_name": name}
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _new_case(client, headers, **extra):
    res = client.post("/api/cases", json={**CASE, **extra}, headers=headers)
    assert res.status_code == 201
    return res.json()


def _turn(client, headers, case_id, text, audio=False):
    kwargs = {"files": {"audio_file": ("a.webm", b"fake-audio-bytes", "audio/webm")}} if audio else {}
    return client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": text}, **kwargs)


def _case(client, headers, case_id):
    return client.get(f"/api/cases/{case_id}", headers=headers).json()


def _audio_files(case_id):
    d = settings.encrypted_audio_dir / case_id
    return list(d.glob("*.enc")) if d.exists() else []


@pytest.mark.parametrize(
    "reply,expected",
    [
        ("yes", "given"), ("Yes, I agree", "given"), ("okay", "given"), ("aam", "given"), ("சரி", "given"), ("ஆம்", "given"),
        ("no", "declined"), ("I do not agree", "declined"), ("illa", "declined"), ("sari illa", "declined"),
        ("இல்லை", "declined"), ("stop", "declined"), ("no I dont agree", "declined"),
        ("I don't know", "unclear"), ("not sure", "unclear"), ("theriyala", "unclear"), ("maybe", "unclear"),
        ("I am crying", "unclear"), ("hmm", "unclear"), ("", "unclear"), ("yes, I don't know about the rest", "unclear"),
    ],
)
def test_consent_classifier_is_conservative(reply, expected):
    assert classify_consent(reply) == expected


@pytest.mark.parametrize("lang", ["en-IN", "tanglish", "ta-IN"])
def test_consent_script_fits_tts_and_names_processors(lang, monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "")
    plain = consent_script(lang)
    assert "Sarvam AI" in plain and "Google" in plain and "OpenAI" not in plain
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    with_openai = consent_script(lang)
    assert "OpenAI" in with_openai
    assert len(plain) < 470 and len(with_openai) < 470  # text-to-speech accepts ~480 characters


def test_creating_a_case_never_pre_grants_consent():
    with TestClient(app) as client:
        h = _owner(client, "consent_a")
        case = _new_case(client, h, consent_given=True)  # the old client-side flag is ignored
        assert case["consent_given"] is False and case["consent_status"] == "pending"


def test_only_a_clear_yes_grants_consent_and_it_is_recorded():
    with TestClient(app) as client:
        h = _owner(client, "consent_b")
        cid = _new_case(client, h)["id"]
        start = client.post(f"/api/interview/{cid}/start", headers=h).json()
        assert start["next_who_question_id"] is None
        assert "Sarvam AI" in start["vajah_text_hi"] and "yes or no" in start["vajah_text_hi"]

        for reply in ("I am crying", "I don't know", "hmm"):
            res = _turn(client, h, cid, reply).json()
            assert res["next_who_question_id"] is None, reply
            assert "yes" in res["vajah_text_hi"].lower()
            c = _case(client, h, cid)
            assert c["consent_status"] == "pending" and c["consent_given"] is False

        res = _turn(client, h, cid, "yes").json()
        assert res["next_who_question_id"] == "Id10019"
        c = _case(client, h, cid)
        assert (c["consent_status"], c["consent_given"], c["consent_method"]) == ("given", True, "typed")
        assert c["consent_given_at"] and c["consent_text_version"] == CONSENT_VERSION
        # the consent answer is not mistaken for a medical answer
        assert all(w["status"] != "answered" for w in c["who_answers"])


def test_declining_stops_everything_and_deletes_audio():
    with TestClient(app) as client:
        h = _owner(client, "consent_c")
        cid = _new_case(client, h)["id"]
        client.post(f"/api/interview/{cid}/start", headers=h)

        res = _turn(client, h, cid, "no", audio=True).json()
        assert res["status"] == "stopped"
        c = _case(client, h, cid)
        assert (c["consent_status"], c["consent_given"], c["status"]) == ("declined", False, "stopped")
        assert _audio_files(cid) == []

        # nothing more can be processed
        assert _turn(client, h, cid, "yes").status_code == 409
        assert client.post(f"/api/interview/{cid}/start", headers=h).status_code == 409
        assert client.patch(f"/api/cases/{cid}/status", json={"status": "in_progress"}, headers=h).status_code == 409
        assert client.post(f"/api/cases/{cid}/readback", headers=h).status_code == 409


def test_withdrawing_consent_stops_processing_and_deletes_audio():
    with TestClient(app) as client:
        h = _owner(client, "consent_d")
        other = _owner(client, "consent_d_other")
        cid = _new_case(client, h)["id"]
        client.post(f"/api/interview/{cid}/start", headers=h)
        _turn(client, h, cid, "yes", audio=True)
        _turn(client, h, cid, "no it was not recent", audio=True)
        assert len(_audio_files(cid)) == 2

        assert client.post(f"/api/cases/{cid}/consent/withdraw", headers=other).status_code == 404
        res = client.post(f"/api/cases/{cid}/consent/withdraw", headers=h)
        assert res.status_code == 200
        c = res.json()
        assert (c["consent_status"], c["consent_given"], c["status"]) == ("withdrawn", False, "stopped")
        assert c["consent_withdrawn_at"]
        assert _audio_files(cid) == []
        assert client.post(f"/api/cases/{cid}/consent/withdraw", headers=h).status_code == 200  # idempotent

        assert _turn(client, h, cid, "yes").status_code == 409
        assert client.post(f"/api/cases/{cid}/readback", headers=h).status_code == 409
        assert client.post(f"/api/cases/{cid}/readback/confirm", headers=h, data={"confirmed": "true"}).status_code == 409
        assert client.patch(f"/api/cases/{cid}/status", json={"status": "in_progress"}, headers=h).status_code == 409
        body = {"is_main_earner": True, "has_bpl_card": True, "has_pmjjby": False, "has_pmsby": False, "has_widow": False}
        assert client.post(f"/api/claims/{cid}/assess", headers=h, json=body).status_code == 409


def test_withdrawal_after_signing_keeps_the_signed_status_and_blocks_amendments():
    with TestClient(app) as client:
        h = _owner(client, "consent_e")
        cid = _new_case(client, h)["id"]
        client.post(f"/api/interview/{cid}/start", headers=h)
        _turn(client, h, cid, "yes")
        doctor = client.post("/api/auth/login", json={"username": "dr_rohtak", "password": "doctor123"}).json()["access_token"]
        dh = {"Authorization": f"Bearer {doctor}"}
        inv = client.post(f"/api/cases/{cid}/invites", json={"doctor_username": "dr_rohtak"}, headers=h).json()["id"]
        client.post(f"/api/invites/{inv}/accept", headers=dh)
        client.post(f"/api/cases/{cid}/cause/compute", headers=dh)
        client.patch(f"/api/cases/{cid}/status", json={"status": "ready_for_review"}, headers=h)
        client.post(f"/api/cases/{cid}/readback/confirm", headers=h, data={"confirmed": "true"})
        sign = {"final_cause": "Heart attack", "final_icd10": "I21"}
        assert client.post(f"/api/cases/{cid}/cause/sign", json=sign, headers=dh).status_code == 200

        c = client.post(f"/api/cases/{cid}/consent/withdraw", headers=h).json()
        assert c["consent_status"] == "withdrawn" and c["status"] == "signed"
        amend = {"final_cause": "Stroke", "final_icd10": "I64", "amendment_reason": "Reviewed again"}
        assert client.post(f"/api/cases/{cid}/cause/amend", json=amend, headers=dh).status_code == 409


def test_doctors_cannot_withdraw_a_familys_consent():
    with TestClient(app) as client:
        h = _owner(client, "consent_f")
        cid = _new_case(client, h)["id"]
        doctor = client.post("/api/auth/login", json={"username": "dr_rohtak", "password": "doctor123"}).json()["access_token"]
        assert client.post(f"/api/cases/{cid}/consent/withdraw", headers={"Authorization": f"Bearer {doctor}"}).status_code == 404
