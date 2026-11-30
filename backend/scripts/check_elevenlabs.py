"""
Live check of the ElevenLabs integration with your own key (it uses a little of your credit).

    cd backend && uv run python -m scripts.check_elevenlabs

For Tamil, Tanglish and English it speaks a made-up sentence, saves the WAV so you can listen to it,
then transcribes that audio again and shows the timings. The key is never printed.
Machine-made audio is much easier to transcribe than a real person, so this is not an accuracy test.
"""
import asyncio
import base64
import logging
import tempfile
import time
from pathlib import Path

import httpx

from app.config import settings
from app.services import elevenlabs_service as eleven

SAMPLES = {
    "ta-IN": "உங்கள் குடும்பத்தின் இழப்புக்கு ஆழ்ந்த இரங்கல். அவருக்கு காய்ச்சல் இருந்ததா?",
    "tanglish": "Avarukku fever irundhucha? Eththana naal irundhuchu nu sollunga.",
    "en-IN": "I am very sorry for your loss. Did your father have a fever before he died?",
}


async def show_voices() -> None:
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(
                f"{eleven.API_BASE}/v2/voices",
                headers={"xi-api-key": settings.elevenlabs_api_key},
                params={"voice_type": "default", "page_size": 100},
            )
            if resp.is_error:
                print(f"Could not list voices: HTTP {resp.status_code} {resp.text[:300]}")
            else:
                for voice in resp.json().get("voices", []):
                    print(f"  {voice.get('voice_id')}  {voice.get('name')}")
            print(f"Voice that will be used: {await eleven.voice_id(client)}")
    except httpx.HTTPError as exc:
        print(f"Could not reach ElevenLabs: {exc}")


async def main() -> int:
    if not eleven.is_configured():
        print("ELEVENLABS_API_KEY is not set. Add it to the .env file in the project folder, then run this again.")
        return 1
    print(f"Speech model: {settings.elevenlabs_tts_model}   Transcription model: {settings.elevenlabs_stt_model}")
    print("Default voices on this account:")
    await show_voices()

    out_dir = Path(tempfile.mkdtemp(prefix="elevenlabs_check_"))
    failures = 0
    for language, sentence in SAMPLES.items():
        print(f"\n[{language}] said:  {sentence}")
        started = time.monotonic()
        audio_b64 = await eleven.text_to_speech(sentence, language)
        if not audio_b64:
            print("  speech FAILED (the reason is in the log line above)")
            failures += 1
            continue
        audio = base64.b64decode(audio_b64)
        path = out_dir / f"{language}.wav"
        path.write_bytes(audio)
        print(f"  speech ok in {time.monotonic() - started:.1f}s  ->  {path}")

        started = time.monotonic()
        heard = await eleven.speech_to_text(audio, path.name, "audio/wav", language)
        if not heard:
            print("  transcription FAILED or heard nothing")
            failures += 1
            continue
        print(f"  heard in {time.monotonic() - started:.1f}s:  {heard}")

    print(f"\n{'All checks passed' if not failures else f'{failures} check(s) failed'}. Listen to the files in {out_dir}")
    return 1 if failures else 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="  log: %(message)s")
    raise SystemExit(asyncio.run(main()))
