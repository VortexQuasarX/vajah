import asyncio

import httpx
import pytest

from app.config import settings
from app.services import breaker, stt_service

_REAL_CLIENT = httpx.AsyncClient


@pytest.fixture(autouse=True)
def _fresh():
    breaker.reset()
    yield
    breaker.reset()


def _transcribe(**kw):
    return asyncio.run(stt_service.transcribe_audio(b"audio", **kw))


def test_browser_recording_type_is_cleaned_before_it_is_sent(monkeypatch):
    sent = {}

    def handler(request):
        sent["body"] = request.content
        return httpx.Response(200, json={"transcript": "hello"})

    monkeypatch.setattr(settings, "sarvam_api_key", "k")
    monkeypatch.setattr(stt_service.httpx, "AsyncClient", lambda **kw: _REAL_CLIENT(transport=httpx.MockTransport(handler), **kw))
    assert _transcribe(mime_type="audio/webm;codecs=opus") == ("hello", "sarvam")
    assert b"Content-Type: audio/webm\r\n" in sent["body"] and b"codecs" not in sent["body"]


def test_gemini_uses_the_backup_model_only_when_the_first_one_fails(monkeypatch):
    tried = []

    def fake(audio, mime, lang, model):
        tried.append((model, mime))
        if model == settings.gemini_stt_model:
            raise TimeoutError("504 deadline")
        return "ஆமாம்"

    monkeypatch.setattr(settings, "gemini_api_key", "g")
    monkeypatch.setattr(stt_service, "_gemini_transcribe_blocking", fake)
    assert _transcribe(mime_type="audio/webm;codecs=opus") == ("ஆமாம்", "gemini_audio")
    assert [m for m, _ in tried] == [settings.gemini_stt_model, settings.gemini_stt_backup_model]
    assert {mime for _, mime in tried} == {"audio/webm"}


def test_silence_does_not_trigger_a_second_attempt(monkeypatch):
    tried = []
    monkeypatch.setattr(settings, "gemini_api_key", "g")
    monkeypatch.setattr(stt_service, "_gemini_transcribe_blocking", lambda *a: tried.append(a) or "")
    assert _transcribe() == ("", "none")
    assert len(tried) == 1
