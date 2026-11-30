import asyncio
import logging
from typing import Tuple
import httpx

from app.config import settings
from app.services import breaker, elevenlabs_service
from app.services.gemini_client import make_client

logger = logging.getLogger(__name__)

_LANGUAGE_HINT = {
    "ta-IN": "Tamil (write it in Tamil script)",
    "tanglish": "Tamil mixed with English (write Tamil words in Tamil script and English words in English)",
    "en-IN": "Indian English",
}
_NO_SPEECH = "NOSPEECH"


def _gemini_transcribe_blocking(audio_bytes: bytes, mime_type: str, language_code: str, model: str) -> str:
    from google.genai import types

    client = make_client(timeout_ms=12000)
    prompt = (
        f"Transcribe this audio word for word. The speaker is most likely speaking "
        f"{_LANGUAGE_HINT.get(language_code, _LANGUAGE_HINT['ta-IN'])}. Output only the transcript. "
        f"If there is no clear speech, output exactly {_NO_SPEECH}. Never guess or invent words."
    )
    response = client.models.generate_content(
        model=model,
        contents=[types.Part.from_bytes(data=audio_bytes, mime_type=mime_type), prompt],
    )
    text = (response.text or "").strip()
    return "" if _NO_SPEECH in text.upper() else text


async def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "audio.webm",
    mime_type: str = "audio/webm",
    language_code: str = "ta-IN",
) -> Tuple[str, str]:
    """
    Transcribe Tamil, Tanglish, or English audio using ElevenLabs Scribe when configured,
    then Sarvam AI STT, Gemini Audio transcription and OpenAI Whisper.
    Returns (transcript_text, provider_name).
    """
    # Browsers label recordings "audio/webm;codecs=opus"; the speech services only accept the plain type.
    mime_type = (mime_type or "audio/webm").split(";")[0].strip()
    sarvam_lang = "en-IN" if language_code == "en-IN" else "ta-IN"
    whisper_lang = "en" if language_code == "en-IN" else "ta"

    heard = await elevenlabs_service.speech_to_text(audio_bytes, filename, mime_type, language_code)
    if heard is not None:
        # An empty result means no speech: asking other services would only add delay.
        return (heard, "elevenlabs") if heard else ("", "none")

    if settings.sarvam_api_key and not settings.sarvam_api_key.startswith("your_") and not breaker.is_blocked("sarvam_stt"):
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
                if resp.status_code in breaker.BLOCKING_STATUSES - {400}:
                    breaker.block("sarvam_stt")
                if resp.is_error:
                    logger.error("Sarvam STT failed: HTTP %s %s", resp.status_code, resp.text[:300])
                resp.raise_for_status()
                payload = resp.json()
                transcript = (payload.get("transcript") or "").strip()
                if transcript:
                    return transcript, "sarvam"
        except Exception as exc:
            logger.warning("Sarvam STT failed, trying fallback: %s", exc)

    # Gemini audio transcription, told which language to expect and what kind of audio it is receiving.
    if settings.gemini_api_key and not settings.gemini_api_key.startswith("your_"):
        for model in dict.fromkeys([settings.gemini_stt_model, settings.gemini_stt_backup_model]):
            try:
                text = await asyncio.to_thread(_gemini_transcribe_blocking, audio_bytes, mime_type, language_code, model)
            except Exception as exc:
                logger.warning("Gemini Audio STT failed (%s): %s", model, str(exc)[:300])
                continue
            if text:
                return text, "gemini_audio"
            break  # the model heard no speech: asking another one only adds delay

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
