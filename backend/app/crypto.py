import re
import uuid
from pathlib import Path
from typing import Optional
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.config import BACKEND_DIR, settings

_ENC_PREFIX = "enc::"


def _get_fernet() -> Fernet:
    """Return Fernet cipher from AUDIO_ENCRYPTION_KEY or a local dev key file."""
    key = settings.audio_encryption_key.strip()
    if not key:
        key_file = BACKEND_DIR / ".local_audio_key"
        if key_file.exists():
            key = key_file.read_text(encoding="utf-8").strip()
        else:
            key = Fernet.generate_key().decode("utf-8")
            key_file.write_text(key, encoding="utf-8")
    return Fernet(key.encode("utf-8"))


def encrypt_text(plain: Optional[str]) -> Optional[str]:
    """Encrypt sensitive text at rest with Fernet (prefixed so legacy rows stay readable)."""
    if plain is None:
        return None
    if plain.startswith(_ENC_PREFIX):
        return plain
    token = _get_fernet().encrypt(plain.encode("utf-8")).decode("utf-8")
    return f"{_ENC_PREFIX}{token}"


def decrypt_text(stored: Optional[str]) -> Optional[str]:
    """Decrypt Fernet-encrypted database text, passing through legacy unencrypted strings."""
    if stored is None:
        return None
    if not stored.startswith(_ENC_PREFIX):
        return stored
    token = stored[len(_ENC_PREFIX):].encode("utf-8")
    try:
        return _get_fernet().decrypt(token).decode("utf-8")
    except InvalidToken:
        return stored


class EncryptedText(TypeDecorator):
    """SQLAlchemy column type that encrypts sensitive text transparently at rest."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return encrypt_text(value)

    def process_result_value(self, value, dialect):
        return decrypt_text(value)


def _safe_case_dir(case_id: str) -> Path:
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", case_id)
    if not safe_id:
        raise ValueError("Invalid case_id for audio storage")
    base = settings.encrypted_audio_dir.resolve()
    target = (base / safe_id).resolve()
    if not target.is_relative_to(base):
        raise ValueError("Path traversal detected")
    return target


def save_encrypted_audio(case_id: str, audio_bytes: bytes, ext: str = "webm") -> str:
    """Encrypt raw audio bytes at rest and return the stored file path."""
    if len(audio_bytes) > settings.max_audio_bytes:
        raise ValueError("Audio upload exceeds maximum allowed size (10 MB)")
    safe_ext = re.sub(r"[^a-zA-Z0-9]", "", ext)[:10] or "webm"
    cipher = _get_fernet()
    encrypted = cipher.encrypt(audio_bytes)
    case_dir = _safe_case_dir(case_id)
    case_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4()}.{safe_ext}.enc"
    target = (case_dir / filename).resolve()
    if not target.is_relative_to(case_dir):
        raise ValueError("Invalid target audio path")
    target.write_bytes(encrypted)
    return str(target)


def read_decrypted_audio(enc_path: str) -> bytes:
    """Decrypt stored audio bytes after verifying path stays within encrypted_audio_dir."""
    base = settings.encrypted_audio_dir.resolve()
    target = Path(enc_path).resolve()
    if not target.is_relative_to(base):
        raise ValueError("Unauthorized audio path")
    cipher = _get_fernet()
    return cipher.decrypt(target.read_bytes())


def purge_case_audio(case_id: str) -> int:
    """Delete all encrypted audio files for a case when consent is withdrawn."""
    case_dir = _safe_case_dir(case_id)
    if not case_dir.exists():
        return 0
    count = 0
    for f in case_dir.glob("*.enc"):
        f.unlink(missing_ok=True)
        count += 1
    return count
