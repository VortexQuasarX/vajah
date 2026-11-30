import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.database as db_mod
from app.crypto import decrypt_text, encrypt_text, read_decrypted_audio, save_encrypted_audio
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


def test_sensitive_db_fields_encrypted_at_rest():
    assert decrypt_text("legacy plain") == "legacy plain"
    token = encrypt_text("sensitive")
    assert token is not None and token.startswith("enc::")
    assert decrypt_text(token) == "sensitive"

    with TestClient(app) as client:
        signup = client.post(
            "/api/auth/signup",
            json={
                "username": "enc_family_check",
                "password": "a fine passphrase 1",
                "role": "user",
                "full_name": "Encrypted Family",
            },
        )
        assert signup.status_code == 200
        headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}

        cid = client.post(
            "/api/cases",
            headers=headers,
            json={
                "entry_mode": "family",
                "language_code": "en-IN",
                "deceased_name": "Arjun Coimbatore",
                "age_years": 58,
                "sex": "male",
                "consent_given": True,
            },
        ).json()["id"]
        client.post(f"/api/interview/{cid}/start", headers=headers)
        client.post(f"/api/interview/{cid}/turn", headers=headers, data={"text_input": "yes"})
        secret_phrase = "Chest pain for two hours in Coimbatore"
        t_res = client.post(
            f"/api/interview/{cid}/turn",
            headers=headers,
            data={"text_input": secret_phrase, "current_question_id": "Id10147"},
        )
        assert t_res.status_code == 200
        assert client.post(f"/api/cases/{cid}/readback", headers=headers).status_code == 200
        assert client.post(f"/api/cases/{cid}/cause/compute", headers=headers).status_code == 200
        assert client.post(f"/api/claims/{cid}/assess", headers=headers, json={"is_main_earner": True}).status_code == 200

        with db_mod.engine.connect() as conn:
            turns_raw = [
                r[0]
                for r in conn.execute(
                    text("SELECT transcript_text FROM interview_turns WHERE case_id = :cid AND speaker = 'family'"),
                    {"cid": cid},
                ).fetchall()
                if r[0]
            ]
            assert turns_raw
            assert all(val.startswith("enc::") for val in turns_raw)
            assert all("Coimbatore" not in val and "Chest pain" not in val for val in turns_raw)

            who_raw = [
                r[0]
                for r in conn.execute(
                    text("SELECT raw_value FROM who_answers WHERE case_id = :cid AND raw_value IS NOT NULL"),
                    {"cid": cid},
                ).fetchall()
                if r[0]
            ]
            assert who_raw and all(val.startswith("enc::") for val in who_raw)

            summary_raw = conn.execute(
                text("SELECT readback_summary_hi FROM cases WHERE id = :cid"),
                {"cid": cid},
            ).scalar()
            assert summary_raw is not None and summary_raw.startswith("enc::")

            case_pii = conn.execute(
                text("SELECT deceased_name, consent_text FROM cases WHERE id = :cid"),
                {"cid": cid},
            ).fetchone()
            assert case_pii is not None
            assert case_pii[0] is not None and case_pii[0].startswith("enc::") and "Arjun" not in case_pii[0]
            assert case_pii[1] is not None and case_pii[1].startswith("enc::")

            evidence_raw = conn.execute(
                text("SELECT evidence_lines_json FROM cause_assessments WHERE case_id = :cid"),
                {"cid": cid},
            ).scalar()
            assert evidence_raw is not None and evidence_raw.startswith("enc::")

            claim_raw = conn.execute(
                text("SELECT prefilled_form_json FROM benefit_claims WHERE case_id = :cid"),
                {"cid": cid},
            ).fetchall()
            assert claim_raw and all(r[0].startswith("enc::") for r in claim_raw if r[0])

        case_json = client.get(f"/api/cases/{cid}", headers=headers).json()
        assert case_json["deceased_name"] == "Arjun Coimbatore"
        assert any(secret_phrase in (t.get("transcript_text") or "") for t in case_json["turns"])
        assert case_json["readback_summary_hi"]


def test_family_to_health_worker_case_handoff():
    with TestClient(app) as client:
        owner_signup = client.post(
            "/api/auth/signup",
            json={
                "username": "handoff_family_user",
                "password": "a fine passphrase 1",
                "role": "user",
                "full_name": "Handoff Family",
            },
        )
        assert owner_signup.status_code == 200
        owner = {"Authorization": f"Bearer {owner_signup.json()['access_token']}"}
        asha = {
            "Authorization": "Bearer "
            + client.post("/api/auth/login", json={"username": "asha_rohtak", "password": "asha123"}).json()["access_token"]
        }

        cid = client.post(
            "/api/cases",
            headers=owner,
            json={"entry_mode": "family", "language_code": "ta-IN", "age_years": 55, "sex": "male", "consent_given": True},
        ).json()["id"]
        client.post(f"/api/interview/{cid}/start", headers=owner)
        client.post(f"/api/interview/{cid}/turn", headers=owner, data={"text_input": "yes"})
        assert client.post(f"/api/cases/{cid}/cause/compute", headers=owner).status_code == 200

        # Before sharing, health worker cannot access another user's family case
        assert client.get(f"/api/cases/{cid}", headers=asha).status_code == 404
        assert client.get(f"/api/claims/{cid}", headers=asha).status_code == 404

        # Validation guards on target user
        assert client.post(f"/api/cases/{cid}/share", headers=owner, json={"username": "nonexistent_worker"}).status_code == 404
        assert client.post(f"/api/cases/{cid}/share", headers=owner, json={"username": "dr_rohtak"}).status_code == 400
        assert client.post(f"/api/cases/{cid}/share", headers=owner, json={"username": "handoff_family_user"}).status_code == 400

        # Share with health worker
        share_res = client.post(f"/api/cases/{cid}/share", headers=owner, json={"username": "asha_rohtak"})
        assert share_res.status_code == 200
        assert share_res.json()["shared_with_username"] == "asha_rohtak"

        # Health worker can list, inspect, inspect cause, and assess/update benefit claims
        assert any(c["id"] == cid for c in client.get("/api/cases", headers=asha).json())
        assert client.get(f"/api/cases/{cid}", headers=asha).status_code == 200
        assert client.get(f"/api/cases/{cid}/cause", headers=asha).status_code == 200
        assert client.get(f"/api/cases/{cid}/cause/history", headers=asha).status_code == 200

        claims_res = client.post(f"/api/claims/{cid}/assess", headers=asha, json={"is_main_earner": True, "has_bpl_card": True})
        assert claims_res.status_code == 200
        claim_id = claims_res.json()[0]["id"]
        assert client.get(f"/api/claims/{cid}", headers=asha).status_code == 200
        assert client.patch(f"/api/claims/{claim_id}", headers=asha, json={"claim_status": "submitted"}).status_code == 200

        # Destructive owner controls stay blocked (404) for the shared helper
        assert client.post(f"/api/cases/{cid}/share", headers=asha, json={"username": "asha_rohtak"}).status_code == 404
        assert client.delete(f"/api/cases/{cid}/share", headers=asha).status_code == 404
        assert client.post(f"/api/cases/{cid}/consent/withdraw", headers=asha).status_code == 404
        assert client.delete(f"/api/cases/{cid}/audio", headers=asha).status_code == 404
        assert client.delete(f"/api/cases/{cid}", headers=asha).status_code == 404

        # Owner revokes handoff -> helper loses access cleanly
        unshare_res = client.delete(f"/api/cases/{cid}/share", headers=owner)
        assert unshare_res.status_code == 200
        assert unshare_res.json()["shared_with_username"] is None
        assert client.get(f"/api/cases/{cid}", headers=asha).status_code == 404
        assert client.get(f"/api/claims/{cid}", headers=asha).status_code == 404
