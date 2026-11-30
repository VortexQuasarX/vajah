import asyncio
import json

import httpx
import pytest

from app.config import settings
from app.services import breaker, tts_service


@pytest.fixture(autouse=True)
def _fresh_speech_state():
    breaker.reset()
    tts_service.clear_cache()
    yield
    breaker.reset()
    tts_service.clear_cache()


_REAL_CLIENT = httpx.AsyncClient


def _run(monkeypatch, handler, text="hello", lang="ta-IN"):
    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
    monkeypatch.setattr(
        tts_service.httpx, "AsyncClient", lambda **kw: _REAL_CLIENT(transport=httpx.MockTransport(handler), **kw)
    )
    return asyncio.run(tts_service.synthesize_speech_b64(text, language_code=lang))


def test_request_uses_the_current_sarvam_format(monkeypatch):
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content))
        return httpx.Response(200, json={"audios": ["QUJD"]})

    assert _run(monkeypatch, handler, text="a" * 3000) == "QUJD"
    assert sent["model"] == "bulbul:v3" and sent["speaker"] == "kavitha"
    assert sent["target_language_code"] == "ta-IN"
    assert len(sent["text"]) == tts_service.MAX_TTS_CHARS and "inputs" not in sent


def test_sarvam_error_message_is_logged_not_hidden(monkeypatch, caplog):
    def handler(request):
        return httpx.Response(402, json={"error": {"message": "No credits available."}})

    assert _run(monkeypatch, handler) is None
    assert "402" in caplog.text and "No credits available" in caplog.text
    assert "test-key" not in caplog.text


def _gemini_ok(audio="R0VNSU5J"):
    return httpx.Response(200, json={"steps": [{"type": "model_output", "content": [{"type": "audio", "data": audio}]}]})


def test_when_sarvam_cannot_serve_gemini_speaks_and_sarvam_is_left_alone(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request.url.host)
        if "sarvam" in request.url.host:
            return httpx.Response(402, json={"error": {"message": "No credits available."}})
        assert json.loads(request.content)["store"] is False  # nothing is kept on the provider's side
        return _gemini_ok()

    monkeypatch.setattr(settings, "gemini_api_key", "g-key")
    assert _run(monkeypatch, handler, text="first") == "R0VNSU5J"
    assert _run(monkeypatch, handler, text="second") == "R0VNSU5J"
    assert sum("sarvam" in h for h in seen) == 1  # after "no credits" we do not wait on Sarvam for every sentence


def test_a_daily_limit_fails_at_once_and_is_not_asked_again(monkeypatch, caplog):
    gemini_calls = []

    def handler(request):
        if "sarvam" in request.url.host:
            return httpx.Response(402, json={})
        gemini_calls.append(1)
        return httpx.Response(429, headers={"retry-after": "2240"}, json={"error": {"message": "limit: 10 requests per day"}})

    monkeypatch.setattr(settings, "gemini_api_key", "g-key")
    assert _run(monkeypatch, handler, text="one") is None
    assert _run(monkeypatch, handler, text="two") is None
    assert len(gemini_calls) == 1 and "10 requests per day" in caplog.text and "g-key" not in caplog.text


def test_repeated_sentences_are_not_synthesised_twice(monkeypatch):
    made = []

    def handler(request):
        if "sarvam" in request.url.host:
            return httpx.Response(402, json={})
        made.append(1)
        return _gemini_ok("QQ==")

    monkeypatch.setattr(settings, "gemini_api_key", "g-key")
    _run(monkeypatch, handler, text="same")
    _run(monkeypatch, handler, text="same")
    assert len(made) == 1


def test_retired_models_in_an_old_env_file_are_replaced():
    from app.config import Settings

    s = Settings(_env_file=None, gemini_model="gemini-2.5-flash", sarvam_tts_model="bulbul:v2", sarvam_tts_speaker="anushka")
    assert (s.gemini_model, s.sarvam_tts_model, s.sarvam_tts_speaker) == ("gemini-3.5-flash-lite", "bulbul:v3", "kavitha")
