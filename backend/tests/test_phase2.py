from fastapi.testclient import TestClient

from app.main import app


def test_phase2_skip_logic_crying_pause_and_readback():
    with TestClient(app) as client:
        login_res = client.post("/api/auth/login", json={"username": "asha_rohtak", "password": "asha123"})
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Male age 50 -> Id10104 (pregnancy) should be skipped automatically
        case_res = client.post(
            "/api/cases",
            headers=headers,
            json={
                "entry_mode": "asha",
                "deceased_name": "Suresh",
                "age_years": 50,
                "sex": "male",
                "respondent_relation": "wife",
                "respondent_present_at_death": False,
                "consent_given": True,
            },
        )
        assert case_res.status_code == 201
        case_id = case_res.json()["id"]
        assert len(case_res.json()["who_answers"]) == 18

        start_res = client.post(f"/api/interview/{case_id}/start", headers=headers)
        assert start_res.status_code == 200
        consent_res = client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": "yes"})
        assert consent_res.json()["next_who_question_id"] == "Id10019"

        # Answer Id10019 (timing) -> next should be Id10077
        r1 = client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": "illa ponna vaaram nadandhuchu", "current_question_id": "Id10019"})
        assert r1.json()["next_who_question_id"] == "Id10077"

        # Answer Id10077 = No -> Id10078 (injury details) AND Id10104 (maternal) must be skipped -> jumps to Id10147
        r2 = client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"text_input": "no injury at all", "current_question_id": "Id10077"})
        assert r2.json()["next_who_question_id"] == "Id10147"
        skipped_ids = {w["who_question_id"] for w in r2.json()["who_answers"] if w["status"] == "skipped"}
        assert "Id10078" in skipped_ids
        assert "Id10104" in skipped_ids

        # Trigger gentle pause on silence
        pause_res = client.post(f"/api/interview/{case_id}/turn", headers=headers, data={"silence_detected": "true", "current_question_id": "Id10147"})
        assert pause_res.status_code == 200
        assert pause_res.json()["paused_for_care"] is True
        assert pause_res.json()["status"] == "paused"

        # Read-back & confirm
        rb = client.post(f"/api/cases/{case_id}/readback", headers=headers)
        assert rb.status_code == 200
        assert len(rb.json()["summary_hi"]) > 10

        conf = client.post(f"/api/cases/{case_id}/readback/confirm", headers=headers, data={"confirmed": "true"})
        assert conf.status_code == 200
        assert conf.json()["readback_confirmed"] is True
