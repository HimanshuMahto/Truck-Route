from __future__ import annotations

import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import requests
from django.conf import settings
from django.core.cache import cache

from .geo import LatLon
from .risk import Conditions

TIMEOUT_S = 25
CHUNK = 100
MAX_CONCURRENT = 2
RETRIES = 3
_slots = threading.BoundedSemaphore(MAX_CONCURRENT)
HOURLY_VARS = "wind_speed_10m,wind_gusts_10m,wind_direction_10m,rain,showers,snowfall,visibility,temperature_2m,weather_code"
CACHE_TTL_S = 15 * 60


class WeatherError(Exception):
    pass


@dataclass
class HourlySeries:
    start: datetime
    wind_mph: list[float]
    gust_mph: list[float]
    rain_in: list[float]
    snow_in: list[float]
    wind_dir: list[float | None] = field(default_factory=list)
    visibility_m: list[float | None] = field(default_factory=list)
    temp_c: list[float | None] = field(default_factory=list)
    code: list[int | None] = field(default_factory=list)

    def index_at(self, when: datetime) -> int:
        idx = round((when - self.start).total_seconds() / 3600)
        return max(0, min(len(self.wind_mph) - 1, idx))

    def at(self, when: datetime) -> dict:
        i = self.index_at(when)
        return {
            "forecast_time": (self.start + timedelta(hours=i)).isoformat(),
            "wind_mph": self.wind_mph[i],
            "gust_mph": self.gust_mph[i],
            "rain_in_hr": self.rain_in[i],
            "snow_in_hr": self.snow_in[i],
            "wind_dir_deg": _pick(self.wind_dir, i),
            "visibility_m": _pick(self.visibility_m, i),
            "temp_c": _pick(self.temp_c, i),
            "weather_code": _pick(self.code, i),
        }

    def conditions(self, i: int, road_bearing: float | None = None, alerts: list[dict] | None = None) -> Conditions:
        code = _pick(self.code, i)
        return Conditions(
            wind_from_deg=_pick(self.wind_dir, i),
            road_bearing_deg=road_bearing,
            visibility_m=_pick(self.visibility_m, i),
            temp_c=_pick(self.temp_c, i),
            weather_code=None if code is None else int(code),
            alerts=alerts or [],
        )


def _pick(values: list, i: int):
    return values[i] if i < len(values) else None


def floor_hour(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


def _to_inches(values: list[float], unit: str) -> list[float]:
    factor = {"inch": 1.0, "cm": 1 / 2.54, "mm": 1 / 25.4}.get(unit, 1.0)
    return [v * factor for v in values]


def _clean(values: list) -> list[float]:
    return [float(v) if v is not None else 0.0 for v in values]


def _optional(values: list | None, factor: float = 1.0) -> list[float | None]:
    return [float(v) * factor if v is not None else None for v in (values or [])]


def _visibility(values: list | None, unit: str) -> list[float | None]:
    return _optional(values, 0.3048 if unit in ("ft", "feet") else 1.0)


def _fetch_chunk(points: list[LatLon], start: datetime, end: datetime) -> list[HourlySeries]:
    params = {
        "latitude": ",".join(f"{p[0]:.3f}" for p in points),
        "longitude": ",".join(f"{p[1]:.3f}" for p in points),
        "hourly": HOURLY_VARS,
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "GMT",
        "start_hour": start.strftime("%Y-%m-%dT%H:00"),
        "end_hour": end.strftime("%Y-%m-%dT%H:00"),
    }
    key = "om:" + hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()
    payload = cache.get(key)
    if payload is None:
        resp = None
        for attempt in range(RETRIES + 1):
            try:
                with _slots:
                    resp = requests.get(
                        settings.OPEN_METEO_URL, params=params, timeout=TIMEOUT_S,
                        headers={"User-Agent": settings.HTTP_USER_AGENT},
                    )
            except requests.RequestException as exc:
                if attempt == RETRIES:
                    raise WeatherError(f"Weather service unreachable: {exc}") from exc
            else:
                if resp.status_code != 429 and resp.status_code < 500:
                    break
            time.sleep(0.6 * (2**attempt))
        if resp is None or resp.status_code != 200:
            try:
                reason = resp.json().get("reason") if resp is not None else None
            except ValueError:
                reason = None
            status = resp.status_code if resp is not None else "n/a"
            raise WeatherError(f"Weather request failed: {reason or f'HTTP {status}'}")
        payload = resp.json()
        cache.set(key, payload, CACHE_TTL_S)

    items = payload if isinstance(payload, list) else [payload]
    out: list[HourlySeries] = []
    for item in items:
        h = item["hourly"]
        units = item.get("hourly_units", {})
        rain = [r + s for r, s in zip(_clean(h["rain"]), _clean(h["showers"]))]
        out.append(
            HourlySeries(
                start=start,
                wind_mph=_clean(h["wind_speed_10m"]),
                gust_mph=_clean(h["wind_gusts_10m"]),
                rain_in=_to_inches(rain, units.get("rain", "inch")),
                snow_in=_to_inches(_clean(h["snowfall"]), units.get("snowfall", "inch")),
                wind_dir=_optional(h.get("wind_direction_10m")),
                visibility_m=_visibility(h.get("visibility"), units.get("visibility", "m")),
                temp_c=_optional(h.get("temperature_2m")),
                code=[int(v) if v is not None else None for v in h.get("weather_code") or []],
            )
        )
    return out


def fetch_hourly(points: list[LatLon], start: datetime, end: datetime) -> list[HourlySeries]:
    start = floor_hour(start)
    end = floor_hour(end) + timedelta(hours=1)
    chunks = [points[i : i + CHUNK] for i in range(0, len(points), CHUNK)]
    with ThreadPoolExecutor(max_workers=max(1, min(MAX_CONCURRENT, len(chunks)))) as pool:
        results = list(pool.map(lambda c: _fetch_chunk(c, start, end), chunks))
    return [s for chunk in results for s in chunk]
