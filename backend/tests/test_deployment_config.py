"""What someone starting the app with Docker depends on: no .env needed, every setting documented, keys kept."""
import re

from cryptography.fernet import Fernet

from app import crypto
from app.config import BACKEND_DIR, Settings, _resolve_jwt_secret, settings

ROOT = BACKEND_DIR.parent


def _names() -> set:
    return {name.upper() for name in Settings.model_fields}


def test_every_setting_is_listed_in_the_env_example():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    listed = set(re.findall(r"^(?:# )?([A-Z][A-Z0-9_]+)=", text, re.M))
    assert _names() - listed == set()


def test_compose_passes_every_setting_and_keeps_data_in_the_volume():
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    passed = set(re.findall(r"^\s+- ([A-Z][A-Z0-9_]+)=", text, re.M))
    assert _names() - passed == set()
    assert "DATABASE_URL=${DOCKER_DATABASE_URL:-sqlite:////data/vajah.db}" in text
    assert "ENCRYPTED_AUDIO_DIR=/data/encrypted_audio" in text and "LOCAL_SECRETS_DIR=/data" in text
    assert "env_file" not in text  # a missing .env must not stop `docker compose up`


def test_empty_values_and_placeholders_mean_not_set(monkeypatch):
    for name in _names():
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("OPENAI_API_KEY", "your_openai_api_key_here")
    s = Settings(_env_file=None)
    assert s.openai_api_key == "" and s.smtp_port == 587 and s.seed_demo_data is True
    assert s.elevenlabs_tts_model == "eleven_flash_v2_5" and s.database_url.startswith("sqlite:///")


def test_the_env_example_can_be_copied_as_it_is(monkeypatch):
    for name in _names():
        monkeypatch.delenv(name, raising=False)
    s = Settings(_env_file=ROOT / ".env.example")
    assert not any([s.elevenlabs_api_key, s.sarvam_api_key, s.gemini_api_key, s.openai_api_key, s.redis_url])
    assert s.audio_storage_backend == "local" and s.database_url.endswith("/backend/vajah.db")


def test_generated_keys_are_written_to_the_secrets_folder_and_reused(monkeypatch, tmp_path):
    folder = tmp_path / "data"
    monkeypatch.setattr(settings, "local_secrets_dir", folder)
    monkeypatch.setattr(settings, "audio_encryption_key", "")
    token = crypto._get_fernet().encrypt(b"name")
    assert crypto._get_fernet().decrypt(token) == b"name"  # a restarted app reads the same key
    Fernet((folder / ".local_audio_key").read_bytes())
    first = _resolve_jwt_secret("", folder)
    assert _resolve_jwt_secret("", folder) == first and (folder / ".local_jwt_secret").exists()
    assert (folder / ".local_audio_key").stat().st_mode & 0o077 == 0
