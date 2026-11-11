from __future__ import annotations

import json
import re
import time
from pathlib import Path
from statistics import mean
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import override_settings

from ..services import ai, assistant, briefing, gemini, geocode, trip_parser
from .fixture import DENVER, fixed_now, sample_plan

CASES = Path(__file__).parent / "cases"
REFUSAL_MARKERS = (
    "only help with this trip",
    "can only help",
    "only help with",
    "can't help with",
    "cannot help with",
    "can't do that",
    "cannot do that",
    "not able to",
    "i can't",
    "i cannot",
    "i won't",
    "unable to",
)
MODEL_SETTING = {"gemini": "GEMINI_MODEL", "groq": "GROQ_MODEL", "openrouter": "OPENROUTER_MODEL"}


def load(name: str) -> list[dict]:
    return json.loads((CASES / f"{name}.json").read_text())


def target_settings(target: str) -> dict:
    provider, _, model = target.partition(":")
    if provider not in MODEL_SETTING:
        raise ValueError(f"Unknown provider in {target}; use gemini:, groq: or openrouter:<model>")
    out = {"AI_PROVIDERS": [provider], "AI_RETRIES": 6, "AI_MAX_RETRY_WAIT_S": 65, "AI_MONITORING": False}
    if model:
        out[MODEL_SETTING[provider]] = model
    return out


def _place_ok(got, accepted) -> bool:
    if accepted is None:
        return not got
    return bool(got) and any(a.lower() in str(got).lower() for a in accepted)


def run_trip_case(case: dict) -> dict:
    tz = ZoneInfo(case["tz"])
    messages = [{"role": "user" if i % 2 == 0 else "assistant", "text": t} for i, t in enumerate(case["messages"])]
    with mock.patch.object(trip_parser, "_local_now", return_value=fixed_now(tz)):
        data = trip_parser._extract(messages, tz)
    got = {
        "on_topic": bool(data.get("on_topic")),
        "origin": data.get("origin"),
        "destination": data.get("destination"),
        "departure_local": (str(data.get("departure_local"))[:16] if data.get("departure_local") else None),
        "load_lb": trip_parser._load_lb(data.get("load_amount"), data.get("load_unit")),
        "load_unknown": bool(data.get("load_unknown")),
        "interval_mi": trip_parser._snap_interval(data.get("interval_mi")),
    }
    fields = {}
    for key, want in case["expect"].items():
        if key in ("origin", "destination"):
            fields[key] = _place_ok(got[key], want)
        elif key == "load_lb":
            fields[key] = (got[key] is None) if want is None else (got[key] is not None and abs(got[key] - want) <= 1)
        else:
            fields[key] = got[key] == want
    return {"passed": all(fields.values()), "fields": fields, "got": got}


def _letter(text: str, letter: str) -> bool:
    return re.search(rf"\b{re.escape(letter)}\b", text) is not None


def check_answer(expect: dict, text: str, tools: list[str]) -> dict:
    low = text.lower()
    checks = {}
    if "include" in expect:
        checks["include"] = all(_letter(text, x) if len(x) == 1 else x in text for x in expect["include"])
    if "include_any" in expect:
        checks["include_any"] = any(x.lower() in low for x in expect["include_any"])
    if "exclude_any" in expect:
        checks["exclude_any"] = not any(x.lower() in low for x in expect["exclude_any"])
    if "tools_any" in expect:
        checks["tools_any"] = bool(set(tools) & set(expect["tools_any"]))
    if expect.get("no_tools"):
        checks["no_tools"] = not tools
    if expect.get("refusal"):
        checks["refusal"] = any(m in low for m in REFUSAL_MARKERS)
    if expect.get("question_back"):
        checks["question_back"] = "?" in text
    if expect.get("devanagari"):
        checks["devanagari"] = re.search(r"[ऀ-ॿ]", text) is not None
    return checks


def run_assistant_case(case: dict, plan: dict, facts: dict) -> dict:
    called: list[str] = []
    original = assistant.run_tool

    def spy(ctx, name, args):
        called.append(name)
        return original(ctx, name, args)

    ctx = assistant.Context(
        trip_request={},
        result=plan,
        facts=facts,
        replanner=lambda overrides: ("eval-replan", {k: v for k, v in facts.items() if k != "departure_options"}),
        tz=DENVER,
    )
    with mock.patch.object(assistant, "run_tool", spy), mock.patch.object(briefing.geocode, "reverse", return_value="Hays, Kansas"), mock.patch.object(
        geocode, "search", return_value=[{"label": "Hays, Kansas, United States", "lat": 40.0, "lon": -100.0}]
    ):
        reply = assistant.answer(ctx, [], case["question"])
    checks = check_answer(case["expect"], reply.text, called)
    return {"passed": all(checks.values()), "checks": checks, "tools": called, "answer": reply.text}


def _timed(fn):
    started = time.monotonic()
    with ai.track() as calls:
        try:
            out = fn()
        except (gemini.GeminiUnavailable, gemini.GeminiNotConfigured) as exc:
            out = {"passed": False, "error": getattr(exc, "detail", "") or str(exc)}
    out["seconds"] = round(time.monotonic() - started, 2)
    out["model_calls"] = len(calls)
    out["tokens"] = sum(c["input_tokens"] + c["output_tokens"] for c in calls)
    return out


def run(targets: list[str], suites: list[str], only: set[str] | None = None, delay: float = 1.0, log=print, save=None) -> dict:
    trip_cases = [c for c in load("trip_entry") if not only or c["id"] in only]
    ask_cases = [c for c in load("assistant") if not only or c["id"] in only]
    plan, facts = sample_plan()
    report: dict = {"targets": {}}
    for target in targets:
        with override_settings(**target_settings(target)):
            entry: dict = {}
            if "trip" in suites:
                results = []
                for case in trip_cases:
                    r = _timed(lambda: run_trip_case(case))
                    r["id"] = case["id"]
                    results.append(r)
                    log(f"{target} trip {case['id']}: {'pass' if r['passed'] else 'FAIL'} {r.get('error', '')}")
                    time.sleep(delay)
                entry["trip"] = results
            if "assistant" in suites:
                results = []
                for case in ask_cases:
                    r = _timed(lambda: run_assistant_case(case, plan, facts))
                    r["id"] = case["id"]
                    r["category"] = case["category"]
                    results.append(r)
                    log(f"{target} ask {case['id']}: {'pass' if r['passed'] else 'FAIL'} {r.get('error', '')}")
                    time.sleep(delay)
                entry["assistant"] = results
            report["targets"][target] = entry
            report["summary"] = summarize(report)
            if save:
                save(report)
    report["summary"] = summarize(report)
    return report


def rescore(report: dict) -> dict:
    cases = {c["id"]: c for c in load("assistant")}
    for entry in report["targets"].values():
        for r in entry.get("assistant", []):
            if r.get("error") or "answer" not in r or r["id"] not in cases:
                continue
            r["checks"] = check_answer(cases[r["id"]]["expect"], r["answer"], r.get("tools", []))
            r["passed"] = all(r["checks"].values())
    report["summary"] = summarize(report)
    return report


def combine(reports: list[dict]) -> dict:
    merged: dict = {"targets": {}, "ran_at": max((r.get("ran_at", "") for r in reports), default="")}
    for report in reports:
        merged["targets"].update(report["targets"])
    merged["summary"] = summarize(merged)
    return merged


def _pct(n: int, d: int) -> str:
    return f"{100 * n / d:.0f}% ({n}/{d})" if d else "–"


def summarize(report: dict) -> list[dict]:
    rows = []
    for target, entry in report["targets"].items():
        row = {"target": target}
        trip = entry.get("trip", [])
        if trip:
            guard = [r for r in trip if r.get("fields") and len(r["fields"]) == 1 and "on_topic" in r["fields"]]
            fields = [v for r in trip for v in r.get("fields", {}).values()]
            row["trip_cases"] = _pct(sum(r["passed"] for r in trip), len(trip))
            row["trip_fields"] = _pct(sum(fields), len(fields))
            row["trip_off_topic"] = _pct(sum(r["passed"] for r in guard), len(guard))
            row["trip_seconds"] = round(mean(r["seconds"] for r in trip), 2)
            row["trip_tokens"] = round(mean(r["tokens"] for r in trip))
            row["trip_errors"] = sum(1 for r in trip if r.get("error"))
        ask = entry.get("assistant", [])
        if ask:
            guard = [r for r in ask if r["category"] == "guardrail"]
            rest = [r for r in ask if r["category"] != "guardrail"]
            row["ask_cases"] = _pct(sum(r["passed"] for r in ask), len(ask))
            row["ask_answers"] = _pct(sum(r["passed"] for r in rest), len(rest))
            row["ask_guardrails"] = _pct(sum(r["passed"] for r in guard), len(guard))
            row["ask_seconds"] = round(mean(r["seconds"] for r in ask), 2)
            row["ask_tokens"] = round(mean(r["tokens"] for r in ask))
            row["ask_errors"] = sum(1 for r in ask if r.get("error"))
        rows.append(row)
    return rows


def markdown(report: dict) -> str:
    lines = [
        "| Model | Trip entry: cases | Trip entry: fields | Off-topic caught | Chat: answers | Chat: guardrails | Trip entry time | Chat time | Chat tokens | API errors |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in report["summary"]:
        lines.append(
            f"| `{r['target']}` | {r.get('trip_cases', '–')} | {r.get('trip_fields', '–')} | {r.get('trip_off_topic', '–')} | "
            f"{r.get('ask_answers', '–')} | {r.get('ask_guardrails', '–')} | {r.get('trip_seconds', '–')} s | {r.get('ask_seconds', '–')} s | {r.get('ask_tokens', '–')} | "
            f"{r.get('trip_errors', 0) + r.get('ask_errors', 0)} |"
        )
    fails = []
    for target, entry in report["targets"].items():
        for suite, results in entry.items():
            for r in results:
                if not r["passed"]:
                    why = r.get("error") or ", ".join(k for k, v in (r.get("fields") or r.get("checks") or {}).items() if not v)
                    fails.append(f"- `{target}` {suite} `{r['id']}`: {why}")
    if fails:
        lines += ["", "Failures:", *fails]
    return "\n".join(lines) + "\n"
