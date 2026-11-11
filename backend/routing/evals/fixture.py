from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import override_settings

from ..services.osrm import RawRoute
from ..services.planner import plan_trip
from ..services.weather import HourlySeries

DENVER = ZoneInfo("America/Denver")
DEPARTURE = datetime(2026, 11, 12, 13, 0, tzinfo=timezone.utc)


def _routes(origin, dest, want=3):
    def route(offset):
        coords = [(40 + offset, -100 + i * 0.29) for i in range(6)]
        return RawRoute(coords=coords, seg_miles=[20] * 5, seg_seconds=[1440] * 5, source="osrm")

    return [route(0), route(0.3), route(0.6)]


def _weather(points, start, end):
    start = start.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    hours = int((end - start).total_seconds() // 3600) + 2
    out = []
    for lat, _lon in points:
        wind = 47.0 if abs(lat - 40.0) < 0.05 else 5.0
        snow = 1.5 if abs(lat - 40.6) < 0.05 else 0.0
        out.append(HourlySeries(start=start, wind_mph=[wind] * hours, gust_mph=[wind] * hours, rain_in=[0.0] * hours, snow_in=[snow] * hours))
    return out


def sample_plan() -> tuple[dict, dict]:
    with override_settings(ORS_API_KEY="", WEATHER_ALERTS=False), mock.patch("routing.services.osrm.get_routes", side_effect=_routes), mock.patch(
        "routing.services.weather.fetch_hourly", side_effect=_weather
    ):
        result = plan_trip((40.0, -100.0), (40.0, -98.55), DEPARTURE, 35_000, 25, tz=DENVER, labels=("Hays, Kansas", "Salina, Kansas"))
    facts = result.pop("facts")
    return result, facts


def fixed_now(tz: ZoneInfo) -> str:
    return datetime(2026, 11, 11, 10, 0, tzinfo=tz).strftime("%A %Y-%m-%d %H:%M")


