from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from django.utils import timezone

from ..models import AICall

MAX_ROWS = 20_000
FEATURE_ORDER = ["trip_entry", "chat", "briefing"]
RECENT_FAILURES = 10


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))], 2)


def _rate(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


def _block(rows: list[dict]) -> dict:
    n = len(rows)
    ok = [r for r in rows if r["status"] == "ok"]
    seconds = [r["seconds"] for r in ok]
    return {
        "requests": n,
        "ok": len(ok),
        "failed": sum(1 for r in rows if r["status"] == "failed"),
        "quota": sum(1 for r in rows if r["status"] == "quota"),
        "fell_back": sum(1 for r in rows if r["fell_back"]),
        "success_rate": _rate(len(ok), n),
        "fallback_rate": _rate(sum(1 for r in rows if r["fell_back"]), n),
        "p50_seconds": _percentile(seconds, 0.5),
        "p95_seconds": _percentile(seconds, 0.95),
        "model_calls": sum(r["model_calls"] for r in rows),
        "input_tokens": sum(r["input_tokens"] for r in rows),
        "output_tokens": sum(r["output_tokens"] for r in rows),
        "avg_tokens": round(sum(r["input_tokens"] + r["output_tokens"] for r in rows) / n) if n else None,
    }


def _providers(rows: list[dict]) -> list[dict]:
    acc: dict[tuple[str, str], dict] = defaultdict(lambda: {"tried": 0, "answered": 0, "failed": 0, "quota": 0, "seconds": []})
    for r in rows:
        for a in r["attempts"] or []:
            entry = acc[(a.get("provider", ""), a.get("model", ""))]
            entry["tried"] += 1
            if a.get("ok"):
                entry["answered"] += 1
                entry["seconds"].append(a.get("seconds") or 0)
            elif a.get("quota"):
                entry["quota"] += 1
            else:
                entry["failed"] += 1
    out = []
    for (provider, model), e in acc.items():
        out.append(
            {
                "provider": provider,
                "model": model,
                "tried": e["tried"],
                "answered": e["answered"],
                "failed": e["failed"],
                "quota": e["quota"],
                "success_rate": _rate(e["answered"], e["tried"]),
                "p50_seconds": _percentile(e["seconds"], 0.5),
                "p95_seconds": _percentile(e["seconds"], 0.95),
            }
        )
    return sorted(out, key=lambda p: -p["tried"])


def _daily(rows: list[dict], days: int) -> list[dict]:
    today = timezone.now().date()
    buckets = {today - timedelta(days=i): {"requests": 0, "failed": 0, "fell_back": 0} for i in range(days)}
    for r in rows:
        day = r["created_at"].date()
        if day in buckets:
            buckets[day]["requests"] += 1
            buckets[day]["failed"] += r["status"] != "ok"
            buckets[day]["fell_back"] += r["fell_back"]
    return [{"date": d.isoformat(), **v} for d, v in sorted(buckets.items())]


def _failures(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        failed_attempts = [a for a in r["attempts"] or [] if not a.get("ok")]
        if r["status"] == "ok" and not failed_attempts:
            continue
        out.append(
            {
                "at": r["created_at"].isoformat(),
                "feature": r["feature"],
                "status": r["status"],
                "answered_by": r["provider"] or None,
                "problems": [f"{a.get('provider')}: {a.get('error', '')}"[:160] for a in failed_attempts],
            }
        )
        if len(out) >= RECENT_FAILURES:
            break
    return out


def stats(days: int) -> dict:
    since = timezone.now() - timedelta(days=days)
    rows = list(
        AICall.objects.filter(created_at__gte=since)
        .order_by("-created_at")
        .values("created_at", "feature", "status", "provider", "model", "fell_back", "attempts", "model_calls", "input_tokens", "output_tokens", "seconds")[:MAX_ROWS]
    )
    features = sorted({r["feature"] for r in rows}, key=lambda f: (FEATURE_ORDER.index(f) if f in FEATURE_ORDER else 99, f))
    return {
        "days": days,
        "generated_at": timezone.now().isoformat(),
        "totals": _block(rows),
        "by_feature": [{"feature": f, **_block([r for r in rows if r["feature"] == f])} for f in features],
        "by_provider": _providers(rows),
        "daily": _daily(rows, days),
        "recent_problems": _failures(rows),
    }
