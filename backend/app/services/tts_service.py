import logging
from collections import OrderedDict
from typing import Optional

import httpx

from app.config import settings
from app.services import breaker, elevenlabs_service

logger = logging.getLogger(__name__)

MAX_TTS_CHARS = 2500  # per-request limit of Sarvam bulbul:v3
_CACHE_SIZE = 128
_cache: "OrderedDict[tuple, str]" = OrderedDict()  # many call prompts repeat; reuse saves time and quota


def clear_cache() -> None:
    _cache.clear()


async def _sarvam_tts(text: str, language_code: str) -> Optional[str]:
    if not settings.sarvam_api_key or settings.sarvam_api_key.startswith("your_") or breaker.is_blocked("sarvam_tts"):
        return None
    sarvam_lang = "en-IN" if language_code in {"en-IN", "tanglish"} else "ta-IN"
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            headers = {"api-subscription-key": settings.sarvam_api_key, "Content-Type": "application/json"}
            payload = {
                "text": text[:MAX_TTS_CHARS],
                "target_language_code": sarvam_lang,
                "speaker": settings.sarvam_tts_speaker,
                "model": settings.sarvam_tts_model,
                "pace": 0.92,
            }
            resp = await client.post("https://api.sarvam.ai/text-to-speech", headers=headers, json=payload)
            if resp.is_error:
                # Log Sarvam's own explanation (retired model, wrong speaker, no credits ...); it holds no key.
                logger.error("Sarvam TTS failed: HTTP %s %s", resp.status_code, resp.text[:300])
                if resp.status_code in breaker.BLOCKING_STATUSES:
                    breaker.block("sarvam_tts")
                return None
            audios = resp.json().get("audios") or []
            return audios[0] if audios else None
    except Exception as exc:
        logger.warning("Sarvam TTS failed: %s", exc)
        return None


GEMINI_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"


def _audio_from(body: dict) -> Optional[str]:
    """The base64 WAV inside an interaction response: steps[] -> content[] -> {type: 'audio', data}."""
    for step in body.get("steps") or []:
        for part in step.get("content") or []:
            if part.get("type") == "audio" and part.get("data"):
                return part["data"]
    return None


async def _gemini_tts(text: str) -> Optional[str]:
    """Called directly (not through the library) so that a refusal returns at once instead of being retried."""
    if not settings.gemini_api_key or settings.gemini_api_key.startswith("your_") or breaker.is_blocked("gemini_tts"):
        return None
    payload = {
        "model": settings.gemini_tts_model,
        "input": [{"type": "user_input", "content": [{"type": "text", "text": text[:MAX_TTS_CHARS]}]}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": settings.gemini_tts_voice}]},
        "store": False,  # do not keep what is said to a grieving family on the provider's side
    }
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                GEMINI_INTERACTIONS_URL, headers={"x-goog-api-key": settings.gemini_api_key}, json=payload
            )
        if resp.is_error:
            logger.error("Gemini TTS failed: HTTP %s %s", resp.status_code, resp.text[:300])
            if resp.status_code in {401, 403, 429}:
                # a daily limit can ask for a long wait: stay away that long (checking again within the hour)
                wait = resp.headers.get("retry-after", "")
                breaker.block("gemini_tts", min(float(wait), 3600) if wait.isdigit() else breaker.COOL_DOWN_SECONDS)
            return None
        return _audio_from(resp.json())
    except Exception as exc:
        logger.warning("Gemini TTS failed: %s", str(exc)[:300])
        return None


async def synthesize_speech_b64(text: str, language_code: str = "ta-IN") -> Optional[str]:
    """
    Spoken audio (base64 WAV) from ElevenLabs, else Sarvam, else Gemini.
    Returns None if none of them works; the app then shows the words on screen.
    """
    if not text.strip():
        return None
    key = (text, language_code)
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    audio = (
        await elevenlabs_service.text_to_speech(text[:MAX_TTS_CHARS], language_code)
        or await _sarvam_tts(text, language_code)
        or await _gemini_tts(text)
    )
    if audio:
        _cache[key] = audio
        while len(_cache) > _CACHE_SIZE:
            _cache.popitem(last=False)
    return audio
