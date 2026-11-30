from pathlib import Path
import logging
import secrets
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]


def _resolve_jwt_secret(configured: str, secrets_dir: Path) -> str:
    val = configured.strip()
    if len(val) >= 32 and val != "change-this-in-production-vajah-secret":
        return val
    secret_file = secrets_dir / ".local_jwt_secret"
    if secret_file.exists():
        stored = secret_file.read_text(encoding="utf-8").strip()
        if len(stored) >= 32:
            return stored
    generated = secrets.token_urlsafe(48)
    secrets_dir.mkdir(parents=True, exist_ok=True)
    secret_file.write_text(generated, encoding="utf-8")
    secret_file.chmod(0o600)
    return generated


class Settings(BaseSettings):
    """Application settings loaded from .env."""

    model_config = SettingsConfigDict(
        env_file=[str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ElevenLabs speech: used first for both directions when a key is set.
    elevenlabs_api_key: str = ""
    elevenlabs_tts_model: str = "eleven_flash_v2_5"  # low latency, includes Tamil
    elevenlabs_voice_id: str = ""  # empty: the first default voice of the account
    elevenlabs_stt_model: str = "scribe_v3"

    sarvam_api_key: str = ""
    sarvam_stt_model: str = "saaras:v3"
    sarvam_tts_model: str = "bulbul:v3"
    sarvam_tts_speaker: str = "kavitha"  # must be a speaker of the chosen model

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    # Speech through Gemini: used whenever Sarvam is unavailable (no key, no credits, error).
    gemini_tts_model: str = "gemini-3.8-flash-lite-tts"
    gemini_tts_voice: str = "Kore"
    gemini_stt_model: str = "gemini-3.5-flash-lite"  # fast: a live conversation cannot wait
    gemini_stt_backup_model: str = "gemini-3.5-flash"  # tried once if the first one errors or times out

    openai_api_key: str = ""

    # Shared invitation code required to self-register as 'asha' or 'doctor'.
    # Empty (default) disables privileged self-signup entirely; family ('user') signup stays open.
    privileged_signup_code: str = ""

    # Doctor assignment: how long a doctor has to answer an invite before it passes to the next
    # best doctor, how recently a doctor must have been active to count as 'active', how many
    # automatic hand-overs to try, and how often the background sweep checks for overdue invites.
    invite_response_hours: float = 12.0
    doctor_active_window_hours: float = 48.0
    invite_max_escalations: int = 5
    invite_sweep_seconds: int = 60

    # Demo accounts/cases have passwords published in the README. Turn this off outside development.
    seed_demo_data: bool = True

    # Sessions: short-lived access token + rotating refresh token kept in an HttpOnly cookie.
    access_token_minutes: int = 15
    session_idle_minutes: int = 120  # sign-in is required again after this long without activity
    session_max_hours: int = 12  # hard limit on a session, however active
    refresh_reuse_grace_seconds: int = 15  # tolerates two browser tabs refreshing at the same moment
    refresh_cookie_name: str = "vajah_refresh"
    cookie_secure: bool = False  # set COOKIE_SECURE=true behind HTTPS
    cookie_samesite: str = "lax"  # "none" (with COOKIE_SECURE=true) only if the app and API are on different sites

    audio_encryption_key: str = ""
    jwt_secret: str = ""
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'vajah.db').as_posix()}"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    max_audio_bytes: int = 10 * 1024 * 1024  # 10 MB cap

    encrypted_audio_dir: Path = BACKEND_DIR / "encrypted_audio"
    # Where keys generated for you are kept when JWT_SECRET / AUDIO_ENCRYPTION_KEY are not set. They must live as long
    # as the data they protect, so in Docker this points into the data volume.
    local_secrets_dir: Path = BACKEND_DIR
    audio_storage_backend: str = "local"  # 'local' | 's3'
    audio_s3_bucket: str = ""
    audio_s3_prefix: str = "vajah-audio"
    audio_s3_endpoint_url: str = ""
    audio_s3_region: str = "ap-south-1"

    redis_url: str = ""
    api_rate_limit_per_minute: int = 0  # 0 disables global rate limit; set e.g. 120 in production
    notify_webhook_url: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = "noreply@vajah.local"

    @model_validator(mode="before")
    @classmethod
    def _ignore_empty_and_placeholder_values(cls, data):
        """
        'NAME=' and the 'your_..._here' placeholders of .env.example mean "not set": use the default. Docker Compose
        passes unset variables as empty text, which would otherwise break numbers and erase default model names.
        """
        if isinstance(data, dict):
            return {
                k: v for k, v in data.items()
                if not (isinstance(v, str) and (not v.strip() or v.strip().startswith("your_")))
            }
        return data

    @model_validator(mode="after")
    def _replace_retired_models(self):
        """Old .env files name models the providers now reject, which would silently disable AI and speech."""
        log = logging.getLogger(__name__)
        if self.gemini_model == "gemini-2.5-flash":
            log.warning("GEMINI_MODEL=gemini-2.5-flash is no longer available; using gemini-3.5-flash-lite")
            self.gemini_model = "gemini-3.5-flash-lite"
        if self.sarvam_tts_model == "bulbul:v2":
            log.warning("SARVAM_TTS_MODEL=bulbul:v2 has been retired; using bulbul:v3")
            self.sarvam_tts_model = "bulbul:v3"
        if self.sarvam_tts_model == "bulbul:v3" and self.sarvam_tts_speaker in {
            "anushka", "manisha", "vidya", "arya", "abhilash", "karun", "hitesh"  # bulbul:v2-only voices
        }:
            self.sarvam_tts_speaker = "kavitha"
        return self


settings = Settings()
settings.jwt_secret = _resolve_jwt_secret(settings.jwt_secret, settings.local_secrets_dir)
settings.encrypted_audio_dir.mkdir(parents=True, exist_ok=True)
