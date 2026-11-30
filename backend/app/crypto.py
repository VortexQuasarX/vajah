import re
import uuid
from pathlib import Path
from typing import Optional
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.config import settings

_ENC_PREFIX = "enc::"


def _get_fernet() -> Fernet:
    """Return Fernet cipher from AUDIO_ENCRYPTION_KEY or a local dev key file."""
    key = settings.audio_encryption_key.strip()
    if not key:
        key_file = settings.local_secrets_dir / ".local_audio_key"
        if key_file.exists():
            key = key_file.read_text(encoding="utf-8").strip()
        else:
            key = Fernet.generate_key().decode("utf-8")
            key_file.parent.mkdir(parents=True, exist_ok=True)
            key_file.write_text(key, encoding="utf-8")
            key_file.chmod(0o600)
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


def _safe_case_id(case_id: str) -> str:
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", case_id)
    if not safe_id:
        raise ValueError("Invalid case_id for audio storage")
    return safe_id


def _safe_case_dir(case_id: str) -> Path:
    safe_id = _safe_case_id(case_id)
    base = settings.encrypted_audio_dir.resolve()
    target = (base / safe_id).resolve()
    if not target.is_relative_to(base):
        raise ValueError("Path traversal detected")
    return target


def _use_s3() -> bool:
    return settings.audio_storage_backend.strip().lower() == "s3" and bool(settings.audio_s3_bucket.strip())


def _get_s3_client():
    import boto3

    kwargs = {"region_name": settings.audio_s3_region or "ap-south-1"}
    if settings.audio_s3_endpoint_url.strip():
        kwargs["endpoint_url"] = settings.audio_s3_endpoint_url.strip()
    return boto3.client("s3", **kwargs)


def _s3_prefix_for_case(case_id: str) -> str:
    safe_id = _safe_case_id(case_id)
    prefix = settings.audio_s3_prefix.strip().strip("/")
    return f"{prefix}/{safe_id}/" if prefix else f"{safe_id}/"


def save_encrypted_audio(case_id: str, audio_bytes: bytes, ext: str = "webm") -> str:
    """Encrypt raw audio bytes at rest and store locally or in an S3-compatible bucket."""
    if len(audio_bytes) > settings.max_audio_bytes:
        raise ValueError("Audio upload exceeds maximum allowed size (10 MB)")
    safe_ext = re.sub(r"[^a-zA-Z0-9]", "", ext)[:10] or "webm"
    cipher = _get_fernet()
    encrypted = cipher.encrypt(audio_bytes)
    filename = f"{uuid.uuid4()}.{safe_ext}.enc"

    if _use_s3():
        bucket = settings.audio_s3_bucket.strip()
        key = f"{_s3_prefix_for_case(case_id)}{filename}"
        _get_s3_client().put_object(Bucket=bucket, Key=key, Body=encrypted, ContentType="application/octet-stream")
        return f"s3://{bucket}/{key}"

    case_dir = _safe_case_dir(case_id)
    case_dir.mkdir(parents=True, exist_ok=True)
    target = (case_dir / filename).resolve()
    if not target.is_relative_to(case_dir):
        raise ValueError("Invalid target audio path")
    target.write_bytes(encrypted)
    return str(target)


def read_decrypted_audio(enc_path: str) -> bytes:
    """Decrypt stored audio bytes after verifying bucket/prefix or directory containment."""
    cipher = _get_fernet()
    if enc_path.startswith("s3://"):
        remainder = enc_path[len("s3://"):]
        if "/" not in remainder:
            raise ValueError("Invalid S3 audio URI")
        bucket, key = remainder.split("/", 1)
        expected_bucket = settings.audio_s3_bucket.strip()
        expected_prefix = settings.audio_s3_prefix.strip().strip("/")
        if not expected_bucket or bucket != expected_bucket:
            raise ValueError("Unauthorized S3 audio bucket")
        if expected_prefix and not key.startswith(f"{expected_prefix}/"):
            raise ValueError("Unauthorized S3 audio key prefix")
        if ".." in key.split("/"):
            raise ValueError("Path traversal detected in S3 key")
        obj = _get_s3_client().get_object(Bucket=bucket, Key=key)
        return cipher.decrypt(obj["Body"].read())

    base = settings.encrypted_audio_dir.resolve()
    target = Path(enc_path).resolve()
    if not target.is_relative_to(base):
        raise ValueError("Unauthorized audio path")
    return cipher.decrypt(target.read_bytes())


def purge_case_audio(case_id: str) -> int:
    """Delete all encrypted audio files for a case (local and/or configured S3 bucket)."""
    count = 0
    if _use_s3():
        bucket = settings.audio_s3_bucket.strip()
        prefix = _s3_prefix_for_case(case_id)
        client = _get_s3_client()
        listed = client.list_objects_v2(Bucket=bucket, Prefix=prefix)
        keys = [{"Key": item["Key"]} for item in listed.get("Contents", []) if "Key" in item]
        if keys:
            client.delete_objects(Bucket=bucket, Delete={"Objects": keys})
            count += len(keys)

    case_dir = _safe_case_dir(case_id)
    if case_dir.exists():
        for f in case_dir.glob("*.enc"):
            f.unlink(missing_ok=True)
            count += 1
    return count
