from fastapi.testclient import TestClient

from app.main import app


def test_phase3_seeded_cases_and_doctor_signoff():
    with TestClient(app) as client:
        # Login as ASHA and check 10 seeded demo cases
        asha_res = client.post("/api/auth/login", json={"username": "asha_rohtak", "password": "asha123"})
        assert asha_res.status_code == 200
        asha_headers = {"Authorization": f"Bearer {asha_res.json()['access_token']}"}

        cases = client.get("/api/cases", headers=asha_headers).json()
        assert len(cases) >= 10
        farmer = next((c for c in cases if "Murugan S" in (c.get("deceased_name") or "")), None)
        assert farmer is not None
        assert farmer["age_years"] == 45

        # ASHA cannot sign cause of death
        forbid = client.post(
            f"/api/cases/{farmer['id']}/cause/sign",
            headers=asha_headers,
            json={"final_cause": "Heart attack", "final_icd10": "I21"},
        )
        assert forbid.status_code == 403

        # Login as Doctor, inspect disagreement case & sign farmer case
        doc_res = client.post("/api/auth/login", json={"username": "dr_rohtak", "password": "doctor123"})
        assert doc_res.status_code == 200
        doc_headers = {"Authorization": f"Bearer {doc_res.json()['access_token']}"}

        # Doctor has no access until the ASHA invites them and they accept
        assert client.get(f"/api/cases/{farmer['id']}/cause", headers=doc_headers).status_code == 404
        invite = client.post(
            f"/api/cases/{farmer['id']}/invites",
            headers=asha_headers,
            json={"doctor_username": "dr_rohtak"},
        )
        assert invite.status_code == 201
        assert client.post(f"/api/invites/{invite.json()['id']}/accept", headers=doc_headers).status_code == 200

        card = client.get(f"/api/cases/{farmer['id']}/cause", headers=doc_headers)
        assert card.status_code == 200
        assert card.json()["interva_top3"][0]["icd10"] == "I21"

        signed = client.post(
            f"/api/cases/{farmer['id']}/cause/sign",
            headers=doc_headers,
            json={"final_cause": "Acute myocardial infarction", "final_icd10": "I21"},
        )
        assert signed.status_code == 200
        assert signed.json()["final_icd10"] == "I21"
        assert signed.json()["signed_at"] is not None
