from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime

import requests
from django.conf import settings
from django.core.cache import cache

from .risk import Level

log = logging.getLogger(__name__)

TIMEOUT_S = 8
CACHE_TTL_S = 10 * 60
SAMPLE_MI = 40.0
MAX_POINTS = 45
WORKERS = 6

US_BOXES = [
    (24.4, -125.0, 49.5, -66.9),
    (51.0, -170.0, 71.5, -129.0),
    (18.8, -160.3, 22.3, -154.7),
]

EVENT_LEVELS = {
    "Extreme Wind Warning": Level.NO_TRAVEL,
    "Hurricane Warning": Level.NO_TRAVEL,
    "Blizzard Warning": Level.SEVERE,
    "Ice Storm Warning": Level.SEVERE,
    "Dust Storm Warning": Level.SEVERE,
    "Tornado Warning": Level.SEVERE,
    "Winter Storm Warning": Level.HIGH,
    "High Wind Warning": Level.HIGH,
    "Lake Effect Snow Warning": Level.HIGH,
    "Snow Squall Warning": Level.HIGH,
    "Tropical Storm Warning": Level.HIGH,
    "Flash Flood Warning": Level.HIGH,
    "Winter Weather Advisory": Level.MODERATE,
    "Wind Advisory": Level.MODERATE,
    "Dense Fog Advisory": Level.MODERATE,
    "Freezing Fog Advisory": Level.MODERATE,
    "Blowing Dust Advisory": Level.MODERATE,
}

NOT_US = "Official weather alerts are only available for routes in the United States (National Weather Service)."
UNAVAILABLE = "Official weather alerts couldn't be checked right now."
PARTIAL = "Official weather alerts couldn't be checked for part of the route."
CHECKED = "Checked against active National Weather Service alerts."
OFF = "Official weather alerts are turned off on this server."


def in_us(lat: float, lon: float) -> bool:
    return any(s <= lat <= n and w <= lon <= e for s, w, n, e in US_BOXES)


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _normalize(feature: dict) -> dict | None:
    p = feature.get("properties") or {}
    event = p.get("event")
    if not event or p.get("status", "Actual") != "Actual":
        return None
    level = EVENT_LEVELS.get(event)
    return {
        "id": p.get("id") or feature.get("id"),
        "event": event,
        "severity": p.get("severity"),
        "headline": p.get("headline") or event,
        "area": p.get("areaDesc"),
        "starts": p.get("onset") or p.get("effective"),
        "ends": p.get("ends") or p.get("expires"),
        "level": None if level is None else int(level),
    }


def fetch_point(lat: float, lon: float) -> list[dict]:
    key = f"nws:{lat:.1f},{lon:.1f}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    url = f"{settings.NWS_URL.rstrip('/')}/alerts/active"
    resp = requests.get(
        url,
        params={"point": f"{lat:.4f},{lon:.4f}", "status": "actual"},
        headers={"User-Agent": settings.HTTP_USER_AGENT, "Accept": "application/geo+json"},
        timeout=TIMEOUT_S,
    )
    if resp.status_code != 200:
        raise requests.HTTPError(f"NWS HTTP {resp.status_code}")
    alerts = [a for a in (_normalize(f) for f in resp.json().get("features", [])) if a]
    cache.set(key, alerts, CACHE_TTL_S)
    return alerts


def active_at(alert: dict, when: datetime) -> bool:
    starts = _parse_time(alert.get("starts"))
    ends = _parse_time(alert.get("ends"))
    if starts and when < starts:
        return False
    if ends and when > ends:
        return False
    return True


@dataclass
class RouteAlerts:
    checked: bool
    note: str
    per_route: list[list[list[dict]]] = field(default_factory=list)

    def info(self) -> dict:
        return {"checked": self.checked, "note": self.note}


def _samples(points: list[tuple[float, float, float]], spacing: float) -> list[int]:
    picks: list[int] = []
    last = None
    for i, (mile, lat, lon) in enumerate(points):
        if not in_us(lat, lon):
            continue
        if last is None or mile - last >= spacing:
            picks.append(i)
            last = mile
    return picks


def for_routes(routes: list[list[tuple[float, float, float]]]) -> RouteAlerts:
    empty = [[[] for _ in pts] for pts in routes]
    if not settings.WEATHER_ALERTS:
        return RouteAlerts(False, OFF, empty)
    if not any(in_us(lat, lon) for pts in routes for _, lat, lon in pts):
        return RouteAlerts(False, NOT_US, empty)

    spacing = SAMPLE_MI
    while True:
        picks = [_samples(pts, spacing) for pts in routes]
        keys = {(round(routes[r][i][1], 1), round(routes[r][i][2], 1)) for r, idx in enumerate(picks) for i in idx}
        if len(keys) <= MAX_POINTS:
            break
        spacing *= 1.4

    def load(key):
        try:
            return key, fetch_point(*key)
        except (requests.RequestException, ValueError) as exc:
            log.info("nws lookup failed for %s: %s", key, exc)
            return key, None

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        found = dict(pool.map(load, sorted(keys)))
    failed = sum(1 for v in found.values() if v is None)
    if keys and failed == len(keys):
        return RouteAlerts(False, UNAVAILABLE, empty)

    per_route: list[list[list[dict]]] = []
    for pts, idx in zip(routes, picks):
        out: list[list[dict]] = []
        for mile, lat, lon in pts:
            if not idx or not in_us(lat, lon):
                out.append([])
                continue
            nearest = min(idx, key=lambda i: abs(pts[i][0] - mile))
            key = (round(pts[nearest][1], 1), round(pts[nearest][2], 1))
            out.append(list(found.get(key) or []))
        per_route.append(out)
    return RouteAlerts(True, PARTIAL if failed else CHECKED, per_route)
