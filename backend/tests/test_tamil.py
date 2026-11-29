from fastapi.testclient import TestClient

from app.main import app


def test_tamil_tanglish_interview_and_readback():
    with TestClient(app) as client:
        login_res = client.post("/api/auth/login", json={"username": "asha_rohtak", "password": "asha123"})
        headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

        case_res = client.post(
            "/api/cases",
            headers=headers,
            json={
                "entry_mode": "family",
                "language_code": "ta-IN",
                "deceased_name": "Murugan",
                "age_years": 52,
                "sex": "male",
                "respondent_relation": "child",
                "consent_given": True,
            },
        )
        assert case_res.status_code == 201
        case_id = case_res.json()["id"]
        assert case_res.json()["language_code"] == "ta-IN"

        start_res = client.post(f"/api/interview/{case_id}/start", headers=headers)
        assert start_res.status_code == 200
        assert "இரங்கல்" in start_res.json()["vajah_text_hi"]
        assert "Sarvam" in start_res.json()["vajah_text_hi"]  # tells the family who processes their voice
        consent_res = client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": "ஆம்"})
        assert consent_res.json()["next_who_question_id"] == "Id10019"

        # Answer Id10019 (timing) in Tanglish
        r0 = client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": "illa ponna vaaram", "current_question_id": "Id10019"})
        assert r0.status_code == 200
        assert r0.json()["next_who_question_id"] == "Id10077"

        # Answer Id10077 (injury) with "theriyala" -> DK
        r1 = client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": "theriyala", "current_question_id": "Id10077"})
        assert r1.status_code == 200
        ans_77 = next(w for w in r1.json()["who_answers"] if w["who_question_id"] == "Id10077")
        assert ans_77["normalized_value"] == "DK"

        # Tamil read-back
        rb = client.post(f"/api/cases/{case_id}/readback", headers=headers)
        assert rb.status_code == 200
        assert "வயது" in rb.json()["summary_hi"]
