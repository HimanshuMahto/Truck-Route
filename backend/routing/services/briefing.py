from __future__ import annotations

import copy
import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from django.conf import settings

from . import geocode

log = logging.getLogger(__name__)

TIMEOUT_MS = 30_000
RETRY_DELAY_S = 1.5
RETRYABLE_CODES = {429, 500, 502, 503, 504}

SYSTEM_INSTRUCTION = """You write short pre-trip weather briefings for truck drivers.

You receive facts computed by a routing app's risk engine. Follow these rules:
- Use only the facts provided. Never invent weather, places, times, distances or numbers.
- The risk levels and the recommended route are decided by the engine. Explain them; do not change, question or re-rank them.
- Start with which route to take and the main reason.
- If the recommended route has risky stretches, say what the weather is, roughly where and when it happens.
- If the safest departure window is not the planned departure, say when it is and what leaving then avoids. If the planned departure is already in the safest window, say so briefly.
- Times are already in the driver's local time zone. Use them as written.
- Write 3 to 5 plain sentences. No markdown, no lists, no headings, no greeting, no sign-off."""


class BriefingNotConfigured(Exception):
    pass


class BriefingUnavailable(Exception):
    pass


def enabled() -> bool:
    return bool(settings.GEMINI_API_KEY)


@lru_cache(maxsize=2)
def _client(api_key: str):
    from google import genai

    return genai.Client(api_key=api_key)


def prompt_facts(facts: dict) -> dict:
    out = copy.deepcopy(facts)
    stretches = [s for r in out.get("routes", []) for s in r.get("risky_stretches", [])]
    with ThreadPoolExecutor(max_workers=4) as pool:
        names = list(pool.map(lambda s: geocode.reverse(s["lat"], s["lon"]), stretches))
    for s, name in zip(stretches, names):
        s.pop("lat", None)
        s.pop("lon", None)
        if name:
            s["near"] = name
    return out


def clean(text: str) -> str:
    text = re.sub(r"[*_#`]+", "", text or "")
    text = re.sub(r"^\s*[-•]\s+", "", text, flags=re.MULTILINE)
    return re.sub(r"\s+", " ", text).strip()


def generate(facts: dict) -> tuple[str, str]:
    if not enabled():
        raise BriefingNotConfigured("AI briefings are not set up on this server")

    from google.genai import errors, types

    model = settings.GEMINI_MODEL
    contents = "Trip facts (JSON):\n" + json.dumps(prompt_facts(facts), ensure_ascii=False)
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_INSTRUCTION,
        max_output_tokens=1024,
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
        http_options=types.HttpOptions(timeout=TIMEOUT_MS),
    )
    client = _client(settings.GEMINI_API_KEY)

    last_error: Exception | None = None
    for attempt in range(2):
        try:
            response = client.models.generate_content(model=model, contents=contents, config=config)
        except errors.APIError as exc:
            last_error = exc
            log.warning("Gemini error %s on attempt %d: %s", exc.code, attempt + 1, exc.message)
            if exc.code in RETRYABLE_CODES and attempt == 0:
                time.sleep(RETRY_DELAY_S)
                continue
            break
        except Exception as exc:
            last_error = exc
            log.warning("Gemini request failed on attempt %d: %s", attempt + 1, exc)
            if attempt == 0:
                time.sleep(RETRY_DELAY_S)
                continue
            break
        text = clean(response.text or "")
        if text:
            return text, model
        last_error = BriefingUnavailable("Gemini returned an empty briefing")
        break

    raise BriefingUnavailable("The AI briefing is unavailable right now") from last_error
