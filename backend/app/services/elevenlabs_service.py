"""ElevenLabs speech: text-to-speech and Scribe speech-to-text, used first when ELEVENLABS_API_KEY is set."""
import logging
from base64 import b64encode
from typing import Optional

import httpx

from app.config import settings
from app.services import breaker

logger = logging.getLogger(__name__)

API_BASE = "https://api.elevenlabs.io"
# A stock voice used in ElevenLabs' examples; only used if the account's own list cannot be read.
FALLBACK_VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"
TTS_OUTPUT_FORMAT = "wav_24000"  # the app plays WAV; only the 44.1 kHz formats need a higher plan
_SHORT_COOL_DOWN_SECONDS = 30  # "too many requests at once" clears quickly

# Tanglish mixes two languages, so no language is forced on it.
_TTS_LANGUAGE = {"ta-IN": "ta", "en-IN": "en"}
_STT_LANGUAGE = {"ta-IN": "tam", "en-IN": "eng"}

_default_voice: Optional[str] = None


def is_configured() -> bool:
    key = settings.elevenlabs_api_key
    return bool(key) and not key.startswith("your_")


def reset_voice_cache() -> None:
    global _default_voice
    _default_voice = None


def _headers() -> dict:
    return {"xi-api-key": settings.elevenlabs_api_key}


def _block(name: str, resp: httpx.Response) -> None:
    if resp.status_code == 429:
        breaker.block(name, _SHORT_COOL_DOWN_SECONDS)
    elif resp.status_code in breaker.BLOCKING_STATUSES:
        breaker.block(name)


async def voice_id(client: httpx.AsyncClient) -> str:
    """The configured voice, otherwise the first default voice of this account (library voices need a paid plan)."""
    global _default_voice
    if settings.elevenlabs_voice_id:
        return settings.elevenlabs_voice_id
    if _default_voice:
        return _default_voice
    try:
        resp = await client.get(f"{API_BASE}/v2/voices", headers=_headers(), params={"voice_type": "default"})
        resp.raise_for_status()
        _default_voice = resp.json()["voices"][0]["voice_id"]
        return _default_voice
    except Exception as exc:  # e.g. a restricted key without permission to read voices
        logger.warning("Could not list ElevenLabs voices, using the fallback voice: %s", str(exc)[:200])
        return FALLBACK_VOICE_ID


async def text_to_speech(text: str, language_code: str) -> Optional[str]:
    """Base64 WAV, or None so the caller can try the next provider."""
    if not is_configured() or breaker.is_blocked("elevenlabs_tts"):
        return None
    payload = {"text": text, "model_id": settings.elevenlabs_tts_model}
    language = _TTS_LANGUAGE.get(language_code)
    if language and settings.elevenlabs_tts_model != "eleven_multilingual_v2":  # that model rejects language_code
        payload["language_code"] = language
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{API_BASE}/v1/text-to-speech/{await voice_id(client)}",
                headers=_headers(),
                params={"output_format": TTS_OUTPUT_FORMAT},
                json=payload,
            )
        if resp.is_error:
            logger.error("ElevenLabs TTS failed: HTTP %s %s", resp.status_code, resp.text[:300])
            _block("elevenlabs_tts", resp)
            return None
        return b64encode(resp.content).decode("ascii") if resp.content else None
    except Exception as exc:
        logger.warning("ElevenLabs TTS failed: %s", str(exc)[:300])
        return None


async def speech_to_text(audio_bytes: bytes, filename: str, mime_type: str, language_code: str) -> Optional[str]:
    """The transcript ('' when no speech was heard), or None if ElevenLabs could not serve the request."""
    if not is_configured() or breaker.is_blocked("elevenlabs_stt"):
        return None
    data = {"model_id": settings.elevenlabs_stt_model, "tag_audio_events": "false"}  # no "(crying)" in answers
    if language_code in _STT_LANGUAGE:
        data["language_code"] = _STT_LANGUAGE[language_code]
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{API_BASE}/v1/speech-to-text",
                headers=_headers(),
                data=data,
                files={"file": (filename, audio_bytes, mime_type)},
            )
        if resp.is_error:
            logger.error("ElevenLabs STT failed: HTTP %s %s", resp.status_code, resp.text[:300])
            if resp.status_code != 400:  # one unreadable recording must not switch transcription off
                _block("elevenlabs_stt", resp)
            return None
        return (resp.json().get("text") or "").strip()
    except Exception as exc:
        logger.warning("ElevenLabs STT failed: %s", str(exc)[:300])
        return None
