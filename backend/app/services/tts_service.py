import logging
from typing import Optional
import httpx

from app.config import settings

logger = logging.getLogger(__name__)


async def synthesize_speech_b64(text: str, language_code: str = "ta-IN") -> Optional[str]:
    """
    Synthesize warm Tamil, Tanglish, or English speech via Sarvam TTS.
    Returns base64-encoded WAV audio, or None if unavailable (frontend falls back to Web Speech).
    """
    if not text.strip():
        return None
    if not settings.sarvam_api_key or settings.sarvam_api_key.startswith("your_"):
        return None

    sarvam_lang = "en-IN" if language_code in {"en-IN", "tanglish"} else "ta-IN"
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            headers = {
                "api-subscription-key": settings.sarvam_api_key,
                "Content-Type": "application/json",
            }
            payload = {
                "inputs": [text[:480]],
                "target_language_code": sarvam_lang,
                "speaker": settings.sarvam_tts_speaker,
                "model": settings.sarvam_tts_model,
                "pace": 0.92,
                "enable_preprocessing": True,
            }
            resp = await client.post(
                "https://api.sarvam.ai/text-to-speech",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            audios = data.get("audios") or []
            if audios:
                return audios[0]
    except Exception as exc:
        logger.warning("Sarvam TTS failed (frontend will use Web Speech fallback): %s", exc)

    return None
