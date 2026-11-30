"""ElevenLabs integration, against a pretend server: no real key or network is used."""
import asyncio
import base64
import json

import httpx
import pytest

from app.config import settings
from app.services import breaker, consent_service, elevenlabs_service, stt_service, tts_service

_REAL_CLIENT = httpx.AsyncClient


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(settings, "elevenlabs_api_key", "el-secret")
    monkeypatch.setattr(settings, "elevenlabs_voice_id", "voice-1")
    for reset in (breaker.reset, tts_service.clear_cache, elevenlabs_service.reset_voice_cache):
        reset()
    yield
    for reset in (breaker.reset, tts_service.clear_cache, elevenlabs_service.reset_voice_cache):
        reset()


def _serve(monkeypatch, handler):
    # the three services share the httpx module, so one patch covers all of them
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _REAL_CLIENT(transport=httpx.MockTransport(handler), **kw))


def _speak(text="hello", lang="ta-IN"):
    return asyncio.run(tts_service.synthesize_speech_b64(text, language_code=lang))


def _hear(lang="ta-IN"):
    return asyncio.run(
        stt_service.transcribe_audio(b"audio", mime_type="audio/webm;codecs=opus", language_code=lang)
    )


def test_speech_is_asked_for_as_wav_in_the_family_language(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, content=b"RIFFwav")

    _serve(monkeypatch, handler)
    assert base64.b64decode(_speak("vanakkam", "ta-IN")) == b"RIFFwav"
    _speak("mixed", "tanglish")
    first, second = seen
    assert first.url.path == "/v1/text-to-speech/voice-1" and first.url.params["output_format"] == "wav_24000"
    assert first.headers["xi-api-key"] == "el-secret"
    assert json.loads(first.content) == {"text": "vanakkam", "model_id": "eleven_flash_v2_5", "language_code": "ta"}
    assert "language_code" not in json.loads(second.content)


def test_without_a_chosen_voice_the_accounts_first_default_voice_is_used_and_remembered(monkeypatch):
    paths = []

    def handler(request):
        paths.append(request.url.path)
        if request.url.path == "/v2/voices":
            assert request.url.params["voice_type"] == "default"
            return httpx.Response(200, json={"voices": [{"voice_id": "mine"}]})
        return httpx.Response(200, content=b"x")

    monkeypatch.setattr(settings, "elevenlabs_voice_id", "")
    _serve(monkeypatch, handler)
    _speak("one")
    _speak("two")
    assert paths == ["/v2/voices", "/v1/text-to-speech/mine", "/v1/text-to-speech/mine"]


def test_when_elevenlabs_refuses_the_next_provider_speaks_and_the_reason_is_logged(monkeypatch, caplog):
    hosts = []

    def handler(request):
        hosts.append(request.url.host)
        if "elevenlabs" in request.url.host:
            return httpx.Response(402, json={"detail": {"status": "paid_plan_required"}})
        return httpx.Response(200, json={"audios": ["QUJD"]})

    monkeypatch.setattr(settings, "sarvam_api_key", "s-key")
    _serve(monkeypatch, handler)
    assert _speak("one") == "QUJD" and _speak("two") == "QUJD"
    assert sum("elevenlabs" in h for h in hosts) == 1  # not asked again for every sentence
    assert "paid_plan_required" in caplog.text and "el-secret" not in caplog.text


def test_transcription_sends_the_recording_and_language(monkeypatch):
    sent = {}

    def handler(request):
        sent.update(path=request.url.path, body=request.content)
        return httpx.Response(200, json={"text": " ஆமாம் "})

    _serve(monkeypatch, handler)
    assert _hear() == ("ஆமாம்", "elevenlabs")
    assert sent["path"] == "/v1/speech-to-text"
    for part in (b"scribe_v3", b"tam", b"tag_audio_events", b"Content-Type: audio/webm\r\n"):
        assert part in sent["body"]


def test_silence_stops_there_but_a_failure_moves_on(monkeypatch):
    hosts = []
    replies = [httpx.Response(200, json={"text": ""}), httpx.Response(503, json={})]

    def handler(request):
        hosts.append(request.url.host)
        if "elevenlabs" in request.url.host:
            return replies.pop(0)
        return httpx.Response(200, json={"transcript": "from sarvam"})

    monkeypatch.setattr(settings, "sarvam_api_key", "s-key")
    _serve(monkeypatch, handler)
    assert _hear() == ("", "none") and len(hosts) == 1
    assert _hear() == ("from sarvam", "sarvam")


def test_without_a_key_elevenlabs_is_never_contacted(monkeypatch):
    monkeypatch.setattr(settings, "elevenlabs_api_key", "")

    def handler(request):
        raise AssertionError(f"unexpected request to {request.url}")

    _serve(monkeypatch, handler)
    assert _speak() is None and _hear() == ("", "none")


@pytest.mark.parametrize("lang", ["en-IN", "tanglish", "ta-IN"])
def test_families_are_told_about_elevenlabs_only_when_it_is_used(monkeypatch, lang):
    monkeypatch.setattr(settings, "openai_api_key", "o")
    assert "ElevenLabs" in consent_service.consent_script(lang)
    assert len(consent_service.consent_script(lang)) < 470
    monkeypatch.setattr(settings, "elevenlabs_api_key", "")
    assert "ElevenLabs" not in consent_service.consent_script(lang)
