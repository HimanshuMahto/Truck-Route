from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

import requests
from django.conf import settings

from . import gemini

log = logging.getLogger(__name__)

TIMEOUT_S = 40
RETRY_DELAY_S = 1.5
RETRYABLE_CODES = {429, 500, 502, 503, 504}
DAILY_MARKERS = ("per day", "tokens per day", "requests per day", "(tpd)", "(rpd)", "free-models-per-day", "insufficient credits")


@dataclass(frozen=True)
class Provider:
    name: str
    label: str
    key_setting: str
    model_setting: str
    url_setting: str
    headers: dict = field(default_factory=dict)

    def enabled(self) -> bool:
        return bool(getattr(settings, self.key_setting, ""))

    def model(self) -> str:
        return getattr(settings, self.model_setting)

    def chat(self, messages: list[dict], *, tools: list[dict] | None = None, tool_choice: str | None = None, json_mode: bool = False, max_tokens: int = 1024) -> dict:
        if not self.enabled():
            raise gemini.GeminiNotConfigured("AI features are not set up on this server")
        from . import ai

        body: dict = {"model": self.model(), "messages": messages, "max_tokens": max_tokens, "temperature": 0.2}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = tool_choice or "auto"
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {getattr(settings, self.key_setting)}", "Content-Type": "application/json", **self.headers}
        url = f"{getattr(settings, self.url_setting).rstrip('/')}/chat/completions"

        last = "no response"
        attempts = max(1, settings.AI_RETRIES)
        for attempt in range(attempts):
            wait = RETRY_DELAY_S * (2**attempt)
            started = time.monotonic()
            try:
                resp = requests.post(url, json=body, headers=headers, timeout=TIMEOUT_S)
            except requests.RequestException as exc:
                last = str(exc)
                log.warning("%s request failed on attempt %d: %s", self.label, attempt + 1, exc)
            else:
                data = _json(resp)
                error = data.get("error") if isinstance(data, dict) else None
                if resp.status_code == 200 and not error and data.get("choices"):
                    usage = data.get("usage") or {}
                    ai.record(self.name, self.model(), usage.get("prompt_tokens"), usage.get("completion_tokens"), time.monotonic() - started)
                    return data["choices"][0]["message"]
                last = _message(error) or f"HTTP {resp.status_code}"
                status = resp.status_code if resp.status_code != 200 else (error or {}).get("code", 502) if isinstance(error, dict) else 502
                log.warning("%s error %s on attempt %d: %s", self.label, status, attempt + 1, last[:200])
                if status in (402, 429) and any(m in last.lower() for m in DAILY_MARKERS):
                    raise gemini.GeminiQuotaExhausted(
                        "The AI has reached its daily free limit. AI features will work again after the limit resets."
                    )
                if status not in RETRYABLE_CODES:
                    break
                wait = max(wait, _retry_after(resp))
            if attempt < attempts - 1:
                time.sleep(min(wait, settings.AI_MAX_RETRY_WAIT_S))
        raise gemini.GeminiUnavailable("The AI service is unavailable right now", detail=f"{self.label}: {last[:200]}")


def _retry_after(resp) -> float:
    try:
        return float(resp.headers.get("retry-after") or 0)
    except (TypeError, ValueError, AttributeError):
        return 0.0


def _json(resp) -> dict:
    try:
        data = resp.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _message(error) -> str:
    if isinstance(error, dict):
        return str(error.get("message") or "")
    return str(error or "")
