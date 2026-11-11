from __future__ import annotations

import copy
import json
import re
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings

from . import ai, gemini, geocode

SYSTEM_INSTRUCTION = """You write short pre-trip weather briefings for truck drivers.

You receive facts computed by a routing app's risk engine. Follow these rules:
- Use only the facts provided. Never invent weather, places, times, distances or numbers.
- The risk levels and the recommended route are decided by the engine. Explain them; do not change, question or re-rank them.
- Start with which route to take and the main reason.
- If the recommended route has risky stretches, say what the weather is, roughly where and when it happens.
- If the recommended route has an overnight stop, say roughly where and when. Mention official weather alerts on the recommended route by name.
- If the facts say the routes are not checked for truck restrictions, add one short sentence saying so.
- If the safest departure window is not the planned departure, say when it is and what leaving then avoids. If the planned departure is already in the safest window, say so briefly.
- Times are already in the driver's local time zone. Use them as written.
- Write 3 to 5 plain sentences. No markdown, no lists, no headings, no greeting, no sign-off."""

BriefingNotConfigured = gemini.GeminiNotConfigured
BriefingUnavailable = gemini.GeminiUnavailable


def enabled() -> bool:
    return ai.enabled()


def prompt_facts(facts: dict) -> dict:
    out = copy.deepcopy(facts)
    stretches = [s for r in out.get("routes", []) for s in r.get("risky_stretches", [])]
    if stretches:
        with ThreadPoolExecutor(max_workers=4) as pool:
            names = list(pool.map(lambda s: geocode.reverse(s["lat"], s["lon"]), stretches))
    else:
        names = []
    for s, name in zip(stretches, names):
        s.pop("lat", None)
        s.pop("lon", None)
        if name:
            s["near"] = name
    return out


def clean(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL)
    text = re.sub(r"[*_#`]+", "", text)
    text = re.sub(r"^\s*[-•]\s+", "", text, flags=re.MULTILINE)
    return re.sub(r"\s+", " ", text).strip()


def _with_gemini(contents: str) -> str:
    from google.genai import types

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_INSTRUCTION,
        max_output_tokens=1024,
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
        http_options=gemini.http_options(),
    )
    text = clean(gemini.call(contents, config).text or "")
    if not text:
        raise BriefingUnavailable("Gemini returned an empty briefing")
    return text


def _with_compatible(client, contents: str) -> str:
    message = client.chat([{"role": "system", "content": SYSTEM_INSTRUCTION}, {"role": "user", "content": contents}])
    text = clean(message.get("content") or "")
    if not text:
        raise BriefingUnavailable("The AI returned an empty briefing")
    return text


def generate(facts: dict) -> tuple[str, str]:
    if not enabled():
        raise BriefingNotConfigured("AI briefings are not set up on this server")
    contents = "Trip facts (JSON):\n" + json.dumps(prompt_facts(facts), ensure_ascii=False)
    tasks = {"gemini": lambda: _with_gemini(contents)}
    tasks.update({name: (lambda c=client: _with_compatible(c, contents)) for name, client in ai.COMPATIBLE.items()})
    text, provider = ai.run(tasks, feature="briefing")
    return text, ai.model_name(provider)
