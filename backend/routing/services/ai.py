from __future__ import annotations

import logging
import random
import time
from datetime import timedelta
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Callable, TypeVar

from django.conf import settings
from django.db import DatabaseError
from django.utils import timezone

from . import gemini, groq, openrouter

log = logging.getLogger(__name__)

T = TypeVar("T")

AINotConfigured = gemini.GeminiNotConfigured
AIUnavailable = gemini.GeminiUnavailable
AIQuotaExhausted = gemini.GeminiQuotaExhausted

PROVIDERS = {"gemini": gemini, "groq": groq, "openrouter": openrouter}
COMPATIBLE = {"groq": groq, "openrouter": openrouter}

_usage: ContextVar[tuple] = ContextVar("ai_usage", default=())
CLEANUP_CHANCE = 0.02


def order() -> list[str]:
    return [name for name in settings.AI_PROVIDERS if name in PROVIDERS and PROVIDERS[name].enabled()]


def enabled() -> bool:
    return bool(order())


def model_name(provider: str) -> str:
    return PROVIDERS[provider].model()


def record(provider: str, model: str, input_tokens: int | None, output_tokens: int | None, seconds: float) -> None:
    entry = {"provider": provider, "model": model, "input_tokens": input_tokens or 0, "output_tokens": output_tokens or 0, "seconds": seconds}
    for calls in _usage.get():
        calls.append(dict(entry))


@contextmanager
def track():
    calls: list = []
    token = _usage.set(_usage.get() + (calls,))
    try:
        yield calls
    finally:
        _usage.reset(token)


def _save(feature: str, status: str, provider: str, attempts: list[dict], calls: list[dict], seconds: float, error: str = "") -> None:
    if not settings.AI_MONITORING:
        return
    from ..models import AICall

    try:
        AICall.objects.create(
            feature=feature,
            status=status,
            provider=provider,
            model=model_name(provider) if provider else "",
            fell_back=status == "ok" and len(attempts) > 1,
            attempts=attempts,
            model_calls=len(calls),
            input_tokens=sum(c["input_tokens"] for c in calls),
            output_tokens=sum(c["output_tokens"] for c in calls),
            seconds=round(seconds, 3),
            error=error[:300],
        )
        if random.random() < CLEANUP_CHANCE:
            AICall.objects.filter(created_at__lt=timezone.now() - timedelta(days=settings.AI_MONITORING_DAYS)).delete()
    except DatabaseError:
        log.exception("could not store AI call stats")


def run(tasks: dict[str, Callable[[], T]], feature: str = "other") -> tuple[T, str]:
    providers = [name for name in order() if name in tasks]
    if not providers:
        raise AINotConfigured("AI features are not set up on this server")
    last: Exception | None = None
    attempts: list[dict] = []
    started_all = time.monotonic()
    with track() as calls:
        for name in providers:
            started = time.monotonic()
            try:
                result = tasks[name]()
            except AINotConfigured as exc:
                last = exc
                continue
            except AIUnavailable as exc:
                detail = getattr(exc, "detail", "") or str(exc)
                log.warning("%s failed after %.1fs, trying the next provider: %s", name, time.monotonic() - started, detail)
                attempts.append(
                    {"provider": name, "model": model_name(name), "ok": False, "seconds": round(time.monotonic() - started, 3), "error": detail[:200], "quota": isinstance(exc, AIQuotaExhausted)}
                )
                last = exc
                continue
            attempts.append({"provider": name, "model": model_name(name), "ok": True, "seconds": round(time.monotonic() - started, 3)})
            _save(feature, "ok", name, attempts, calls, time.monotonic() - started_all)
            return result, name
        assert last is not None
        status = "quota" if isinstance(last, AIQuotaExhausted) else "failed"
        _save(feature, status, "", attempts, calls, time.monotonic() - started_all, getattr(last, "detail", "") or str(last))
    raise last
