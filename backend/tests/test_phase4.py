from fastapi.testclient import TestClient

from app.main import app


def test_phase4_benefits_assessment_and_claim_lifecycle():
    with TestClient(app) as client:
        login_res = client.post("/api/auth/login", json={"username": "asha_rohtak", "password": "asha123"})
        headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

        # Use seeded 45yo farmer (Murugan S)
        cases = client.get("/api/cases", headers=headers).json()
        farmer = next(c for c in cases if "Murugan S" in (c.get("deceased_name") or ""))

        assess = client.post(
            f"/api/claims/{farmer['id']}/assess",
            headers=headers,
            json={
                "is_main_earner": True,
                "has_bpl_card": True,
                "has_pmjjby": True,
                "has_pmsby": False,
                "has_widow": True,
                "bank_name": "SBI Rohtak",
            },
        )
        assert assess.status_code == 200
        claims = assess.json()
        by_code = {c["scheme_code"]: c for c in claims}

        assert by_code["NFBS"]["amount_inr"] == 20000
        assert by_code["NFBS"]["eligibility_status"] == "likely_eligible"
        assert by_code["PMJJBY"]["amount_inr"] == 200000
        assert by_code["PMJJBY"]["eligibility_status"] == "likely_eligible"
        assert by_code["PMSBY"]["eligibility_status"] == "not_eligible"
        assert by_code["WIDOW_PENSION"]["eligibility_status"] == "likely_eligible"

        # Update document checklist & claim status drafted -> submitted -> paid
        nfbs_id = by_code["NFBS"]["id"]
        docs = by_code["NFBS"]["required_docs"]
        docs[0]["checked"] = True
        upd1 = client.patch(
            f"/api/claims/{nfbs_id}",
            headers=headers,
            json={"claim_status": "submitted", "required_docs": docs},
        )
        assert upd1.status_code == 200
        assert upd1.json()["claim_status"] == "submitted"
        assert upd1.json()["required_docs"][0]["checked"] is True

        upd2 = client.patch(f"/api/claims/{nfbs_id}", headers=headers, json={"claim_status": "paid"})
        assert upd2.status_code == 200
        assert upd2.json()["claim_status"] == "paid"
