import logging
from typing import Tuple
import httpx

from app.config import settings

logger = logging.getLogger(__name__)


async def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "audio.webm",
    mime_type: str = "audio/webm",
    language_code: str = "ta-IN",
) -> Tuple[str, str]:
    """
    Transcribe Tamil, Tanglish, or English audio using Sarvam AI STT as primary,
    falling back to OpenAI Whisper if Sarvam fails or is unconfigured.
    Returns (transcript_text, provider_name).
    """
    sarvam_lang = "en-IN" if language_code == "en-IN" else "ta-IN"
    whisper_lang = "en" if language_code == "en-IN" else "ta"

    if settings.sarvam_api_key and not settings.sarvam_api_key.startswith("your_"):
        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                files = {"file": (filename, audio_bytes, mime_type)}
                data = {
                    "model": settings.sarvam_stt_model,
                    "language_code": sarvam_lang,
                }
                headers = {"api-subscription-key": settings.sarvam_api_key}
                resp = await client.post(
                    "https://api.sarvam.ai/speech-to-text",
                    headers=headers,
                    data=data,
                    files=files,
                )
                resp.raise_for_status()
                payload = resp.json()
                transcript = (payload.get("transcript") or "").strip()
                if transcript:
                    return transcript, "sarvam"
        except Exception as exc:
            logger.warning("Sarvam STT failed, trying Whisper fallback: %s", exc)

    if settings.openai_api_key:
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                files = {"file": (filename, audio_bytes, mime_type)}
                data = {"model": "whisper-1", "language": whisper_lang}
                headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
                resp = await client.post(
                    "https://api.openai.com/v1/audio/transcriptions",
                    headers=headers,
                    data=data,
                    files=files,
                )
                resp.raise_for_status()
                payload = resp.json()
                transcript = (payload.get("text") or "").strip()
                if transcript:
                    return transcript, "whisper"
        except Exception as exc:
            logger.warning("Whisper STT fallback failed: %s", exc)

    return "", "none"
