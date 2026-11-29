from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


def _payload(username: str, role: str, **extra):
    return {"username": username, "password": "longenough1", "role": role, "full_name": "Test", **extra}


def test_family_signup_stays_open():
    with TestClient(app) as client:
        res = client.post("/api/auth/signup", json=_payload("fam_open_1", "user"))
        assert res.status_code == 200
        assert res.json()["user"]["role"] == "user"


def test_privileged_signup_disabled_when_no_code_configured(monkeypatch):
    monkeypatch.setattr(settings, "privileged_signup_code", "")
    with TestClient(app) as client:
        for role in ("doctor", "asha"):
            res = client.post("/api/auth/signup", json=_payload(f"{role}_nocode", role, invite_code=""))
            assert res.status_code == 403


def test_privileged_signup_requires_matching_code(monkeypatch):
    monkeypatch.setattr(settings, "privileged_signup_code", "s3cret-invite")
    with TestClient(app) as client:
        bad = client.post("/api/auth/signup", json=_payload("dr_bad", "doctor", invite_code="wrong"))
        assert bad.status_code == 403
        missing = client.post("/api/auth/signup", json=_payload("dr_missing", "doctor"))
        assert missing.status_code == 403
        ok = client.post("/api/auth/signup", json=_payload("dr_good", "doctor", invite_code="s3cret-invite"))
        assert ok.status_code == 200
        assert ok.json()["user"]["role"] == "doctor"
