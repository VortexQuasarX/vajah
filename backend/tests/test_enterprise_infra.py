import io
import tempfile
from pathlib import Path
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
import pytest

from app import crypto
from app.config import BACKEND_DIR, settings
from app.main import app, reset_rate_limit_for_tests
from app.models import Case, CaseInvite, User
from app.services.notifications import notify_doctor_invite


class _FakeS3Client:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, ContentType="application/octet-stream"):
        self.objects[(Bucket, Key)] = Body

    def get_object(self, Bucket, Key):
        data = self.objects[(Bucket, Key)]
        return {"Body": io.BytesIO(data)}

    def list_objects_v2(self, Bucket, Prefix):
        matches = [{"Key": k} for (b, k) in self.objects if b == Bucket and k.startswith(Prefix)]
        return {"Contents": matches}

    def delete_objects(self, Bucket, Delete):
        for item in Delete.get("Objects", []):
            self.objects.pop((Bucket, item["Key"]), None)


def test_s3_audio_backend_encrypts_enforces_bucket_and_purges(monkeypatch):
    fake = _FakeS3Client()
    monkeypatch.setattr(settings, "audio_storage_backend", "s3")
    monkeypatch.setattr(settings, "audio_s3_bucket", "vajah-bucket")
    monkeypatch.setattr(settings, "audio_s3_prefix", "vajah-audio")
    monkeypatch.setattr(crypto, "_get_s3_client", lambda: fake)

    raw = b"RIFF-SECRET-AUDIO-WAVE"
    uri = crypto.save_encrypted_audio("case-s3-1", raw, ext="wav")
    assert uri.startswith("s3://vajah-bucket/vajah-audio/case-s3-1/")
    stored_blob = next(iter(fake.objects.values()))
    assert b"SECRET" not in stored_blob
    assert crypto.read_decrypted_audio(uri) == raw

    with pytest.raises(ValueError):
        crypto.read_decrypted_audio("s3://other-bucket/vajah-audio/case-s3-1/x.wav.enc")
    with pytest.raises(ValueError):
        crypto.read_decrypted_audio("s3://vajah-bucket/wrong-prefix/case-s3-1/x.wav.enc")
    with pytest.raises(ValueError):
        crypto.read_decrypted_audio("s3://vajah-bucket/vajah-audio/../etc/passwd")

    removed = crypto.purge_case_audio("case-s3-1")
    assert removed >= 1
    assert len(fake.objects) == 0


def test_doctor_notification_webhook_and_failure_resilience(monkeypatch):
    captured = []

    class _FakeResp:
        def raise_for_status(self):
            return None

    def _fake_post(url, json, timeout):
        captured.append((url, json, timeout))
        return _FakeResp()

    monkeypatch.setattr(settings, "notify_webhook_url", "https://hooks.example.test/vajah")
    monkeypatch.setattr("app.services.notifications.httpx.post", _fake_post)

    doc = User(id="d1", username="dr_notify", password_hash="x", role="doctor", full_name="Dr. Notify", district="Chennai")
    case = Case(id="c-notify-1", created_by="u1", deceased_name="Private Name", age_years=64, sex="female")
    inv = CaseInvite(id="i1", case_id=case.id, doctor_id=doc.id, invited_by="u1", status="pending", source="escalation")

    assert notify_doctor_invite(doc, case, inv) is True
    assert len(captured) == 1
    url, body, _ = captured[0]
    assert url == "https://hooks.example.test/vajah"
    assert body["case_id"] == "c-notify-1"
    assert body["source"] == "escalation"
    assert "deceased_name" not in body and "Private Name" not in str(body)

    # Transport failures must never raise out of notification dispatch
    def _broken_post(url, json, timeout):
        raise RuntimeError("network timeout")

    monkeypatch.setattr("app.services.notifications.httpx.post", _broken_post)
    assert notify_doctor_invite(doc, case, inv) is False


def test_api_rate_limit_middleware(monkeypatch):
    reset_rate_limit_for_tests()
    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 2)
    try:
        with TestClient(app) as client:
            # Health endpoint stays exempt from rate limiting
            for _ in range(4):
                assert client.get("/api/health").status_code == 200

            assert client.get("/api/cases").status_code == 401
            assert client.get("/api/cases").status_code == 401
            blocked = client.get("/api/cases")
            assert blocked.status_code == 429
            assert "Retry-After" in blocked.headers
    finally:
        reset_rate_limit_for_tests()


def test_alembic_initial_migration_applies_cleanly(monkeypatch):
    tmp_dir = Path(tempfile.mkdtemp(prefix="vajah_alembic_test_"))
    db_url = f"sqlite:///{(tmp_dir / 'alembic.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    cfg = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    alembic_command.upgrade(cfg, "head")
    alembic_command.check(cfg)
