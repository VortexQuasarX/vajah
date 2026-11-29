from fastapi.testclient import TestClient

from app.crypto import purge_case_audio, read_decrypted_audio, save_encrypted_audio
from app.main import app


def test_audio_encryption_roundtrip_and_purge():
    sample = b"fake-webm-audio-payload"
    enc_path = save_encrypted_audio("test-case-crypto", sample, ext="webm")
    assert read_decrypted_audio(enc_path) == sample
    assert purge_case_audio("test-case-crypto") == 1


def test_phase1_five_question_voice_loop():
    with TestClient(app) as client:
        login_res = client.post("/api/auth/login", json={"username": "asha_rohtak", "password": "asha123"})
        assert login_res.status_code == 200
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        case_res = client.post(
            "/api/cases",
            headers=headers,
            json={
                "entry_mode": "asha",
                "deceased_name": "Ramesh",
                "age_years": 45,
                "sex": "male",
                "respondent_relation": "wife",
                "consent_given": True,
            },
        )
        assert case_res.status_code == 201
        case_id = case_res.json()["id"]
        assert len(case_res.json()["who_answers"]) >= 5

        # Vajah first asks for consent; only a clear yes starts the questions
        start_res = client.post(f"/api/interview/{case_id}/start", headers=headers)
        assert start_res.status_code == 200
        assert start_res.json()["next_who_question_id"] is None
        consent_res = client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": "yes"})
        assert consent_res.json()["next_who_question_id"] == "Id10019"

        # 0. Death timing -> recent
        r0 = client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": "no, it happened last week", "current_question_id": "Id10019"})
        assert r0.status_code == 200
        assert r0.json()["next_who_question_id"] == "Id10077"

        # 1. Injury/Accident -> No
        r1 = client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": "no, there was no injury", "current_question_id": "Id10077"})
        assert r1.status_code == 200
        assert r1.json()["next_who_question_id"] == "Id10147"

        # 2. Fever -> unclear twice, then "theriyala"
        r2_unclear = client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": "hmm maybe", "current_question_id": "Id10147"})
        assert r2_unclear.status_code == 200
        assert r2_unclear.json()["next_who_question_id"] == "Id10147"

        r2_dk = client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": "theriyala", "current_question_id": "Id10147"})
        assert r2_dk.status_code == 200
        assert r2_dk.json()["next_who_question_id"] == "Id10154"

        # 3. Cough -> No
        r3 = client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": "illa", "current_question_id": "Id10154"})
        assert r3.status_code == 200
        assert r3.json()["next_who_question_id"] == "Id10159"

        # 4. Breathing -> Yes
        r4 = client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": "aam moochu vida kashtama irundhuchu", "current_question_id": "Id10159"})
        assert r4.status_code == 200
        assert r4.json()["next_who_question_id"] == "Id10174"

        # 5. Chest pain -> Yes
        r5 = client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": "yes he had chest pain", "current_question_id": "Id10174"})
        assert r5.status_code == 200
        assert any(w["who_question_id"] == "Id10174" and w["status"] == "answered" for w in r5.json()["who_answers"])
