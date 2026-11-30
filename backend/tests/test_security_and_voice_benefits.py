import pytest
from fastapi.testclient import TestClient

from app.crypto import read_decrypted_audio, save_encrypted_audio
from app.main import app


def test_audio_security_guards():
    with pytest.raises(ValueError):
        read_decrypted_audio("C:/Windows/System32/drivers/etc/hosts")

    oversized = b"x" * (10 * 1024 * 1024 + 10)
    with pytest.raises(ValueError):
        save_encrypted_audio("case-size-check", oversized, ext="webm")


def test_voice_benefits_and_pilot_metrics():
    with TestClient(app) as client:
        login_res = client.post("/api/auth/login", json={"username": "asha_rohtak", "password": "asha123"})
        headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

        cases = client.get("/api/cases", headers=headers).json()
        farmer = next(c for c in cases if "Murugan S" in (c.get("deceased_name") or ""))

        res = client.post(
            f"/api/claims/{farmer['id']}/assess-voice",
            headers=headers,
            data={"text_input": "Main earner, BPL card irukku, bank-la PMJJBY insurance irundhuchu, wife irukkanga"},
        )
        assert res.status_code == 200
        by_code = {c["scheme_code"]: c for c in res.json()}
        assert by_code["NFBS"]["eligibility_status"] == "likely_eligible"
        assert by_code["PMJJBY"]["eligibility_status"] == "likely_eligible"
        assert by_code["WIDOW_PENSION"]["eligibility_status"] == "likely_eligible"

        metrics = client.get("/api/cases/metrics/summary", headers=headers)
        assert metrics.status_code == 200
        data = metrics.json()
        assert data["total_cases"] >= 10
        assert data["total_potential_inr"] >= 200000

        # Editable prefilled_form persistence
        nfbs_id = by_code["NFBS"]["id"]
        patched = client.patch(
            f"/api/claims/{nfbs_id}",
            headers=headers,
            json={"prefilled_form": {**by_code["NFBS"]["prefilled_form"], "bank_name": "Indian Bank Chengalpattu"}},
        )
        assert patched.status_code == 200
        assert patched.json()["prefilled_form"]["bank_name"] == "Indian Bank Chengalpattu"


def test_multi_symptom_single_breath_and_health_capabilities():
    with TestClient(app) as client:
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["database"] == "ok"
        assert "capabilities" in h.json()

        login_res = client.post("/api/auth/login", json={"username": "asha_rohtak", "password": "asha123"})
        headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

        c = client.post(
            "/api/cases",
            headers=headers,
            json={"entry_mode": "family", "language_code": "tanglish", "age_years": 62, "sex": "male", "consent_given": True},
        ).json()
        case_id = c["id"]

        client.post(f"/api/interview/{case_id}/start", headers=headers)
        client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": "yes"})

        # Answer Id10019 with > 1 year ago
        r0 = client.post(
            f"/api/interview/{case_id}/turn",
            headers=headers,
            data={"text_input": "oru varushathukku mela aachu", "current_question_id": "Id10019"},
        )
        assert r0.status_code == 200
        assert r0.json()["death_over_one_year"] is True

        # Single-breath multi-symptom utterance: fever + cough + breathing difficulty
        r_multi = client.post(
            f"/api/interview/{case_id}/turn",
            headers=headers,
            data={"text_input": "Avangalukku 3 days kaichal, irumal, moochu thinaral irundhuchu", "current_question_id": "Id10147"},
        )
        assert r_multi.status_code == 200
        answered = {w["who_question_id"]: w["normalized_value"] for w in r_multi.json()["who_answers"] if w["status"] == "answered"}
        assert "Id10147" in answered
        assert "Id10154" in answered
        assert "Id10159" in answered


def test_full_case_erasure_and_claims_speech_and_size_guard():
    with TestClient(app) as client:
        login_res = client.post("/api/auth/login", json={"username": "asha_rohtak", "password": "asha123"})
        headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

        # Speak endpoint returns gracefully even without Sarvam API key
        speak_res = client.post(
            "/api/claims/speak",
            headers=headers,
            data={"text": "Was the deceased the main earner?", "language_code": "en-IN"},
        )
        assert speak_res.status_code == 200
        assert "audio_b64" in speak_res.json()

        # Transcribe endpoint enforces 10 MB upload cap
        oversized = b"a" * (10 * 1024 * 1024 + 5)
        too_big = client.post(
            "/api/claims/transcribe",
            headers=headers,
            files={"audio_file": ("big.webm", oversized, "audio/webm")},
        )
        assert too_big.status_code == 413

        # Full erasure of unsigned case owned by requester
        c = client.post(
            "/api/cases",
            headers=headers,
            json={"entry_mode": "asha", "language_code": "ta-IN", "age_years": 40, "sex": "male"},
        ).json()
        cid = c["id"]
        client.post(f"/api/interview/{cid}/start", headers=headers)
        del_res = client.delete(f"/api/cases/{cid}", headers=headers)
        assert del_res.status_code == 200
        assert del_res.json()["erased"] is True
        assert client.get(f"/api/cases/{cid}", headers=headers).status_code == 404
