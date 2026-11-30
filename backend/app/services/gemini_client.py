"""
One way to build a Gemini client. By default the library retries a refused request and can wait as long as the
provider asks ("retry in 37 minutes"), which would freeze a live conversation. Fail at once instead, and let the
caller fall back.
"""
from google import genai
from google.genai import types

from app.config import settings


def make_client(timeout_ms: int = 20000) -> genai.Client:
    return genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(timeout=timeout_ms, retry_options=types.HttpRetryOptions(attempts=1)),
    )
