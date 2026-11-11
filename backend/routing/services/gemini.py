from __future__ import annotations

import logging
import time
from functools import lru_cache

from django.conf import settings

log = logging.getLogger(__name__)

TIMEOUT_MS = 30_000
RETRY_DELAY_S = 1.5
RETRYABLE_CODES = {429, 500, 502, 503, 504}


class GeminiNotConfigured(Exception):
    pass


class GeminiUnavailable(Exception):
    retryable = True

    def __init__(self, message: str = "The AI service is unavailable right now", detail: str = ""):
        super().__init__(message)
        self.detail = detail


class GeminiQuotaExhausted(GeminiUnavailable):
    retryable = False


def _is_daily_quota(exc) -> bool:
    message = (getattr(exc, "message", "") or str(exc)).lower()
    return getattr(exc, "code", None) == 429 and ("per day" in message or "perday" in message)


def enabled() -> bool:
    return bool(settings.GEMINI_API_KEY)


def model() -> str:
    return settings.GEMINI_MODEL


@lru_cache(maxsize=2)
def _client(api_key: str):
    from google import genai

    return genai.Client(api_key=api_key)


def http_options():
    from google.genai import types

    return types.HttpOptions(timeout=TIMEOUT_MS)


def call(contents, config):
    if not enabled():
        raise GeminiNotConfigured("AI features are not set up on this server")

    from google.genai import errors

    from . import ai

    client = _client(settings.GEMINI_API_KEY)
    last_error: Exception | None = None
    attempts = max(1, settings.AI_RETRIES)
    for attempt in range(attempts):
        started = time.monotonic()
        try:
            response = client.models.generate_content(model=settings.GEMINI_MODEL, contents=contents, config=config)
            usage = getattr(response, "usage_metadata", None)
            ai.record(
                "gemini",
                settings.GEMINI_MODEL,
                getattr(usage, "prompt_token_count", None),
                getattr(usage, "candidates_token_count", None),
                time.monotonic() - started,
            )
            return response
        except errors.APIError as exc:
            last_error = exc
            log.warning("Gemini error %s on attempt %d: %s", exc.code, attempt + 1, (exc.message or "")[:200])
            if _is_daily_quota(exc):
                raise GeminiQuotaExhausted(
                    "The AI has reached its daily free limit. AI features will work again after the limit resets."
                ) from exc
            if exc.code not in RETRYABLE_CODES:
                break
        except Exception as exc:
            last_error = exc
            log.warning("Gemini request failed on attempt %d: %s", attempt + 1, exc)
        if attempt < attempts - 1:
            time.sleep(min(RETRY_DELAY_S * (2**attempt), settings.AI_MAX_RETRY_WAIT_S))
    raise GeminiUnavailable("The AI service is unavailable right now") from last_error
