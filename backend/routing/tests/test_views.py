import json
from datetime import datetime, timedelta, timezone
from unittest import mock

from django.test import SimpleTestCase

from routing.services.osrm import RawRoute
from routing.services.weather import HourlySeries


def fake_routes(origin, dest, want=3):
    def route(offset):
        coords = [(40 + offset, -100 + i * 0.29) for i in range(6)]
        return RawRoute(coords=coords, seg_miles=[20] * 5, seg_seconds=[1440] * 5, source="osrm")

    return [route(0), route(0.3), route(0.6)]


def fake_weather(points, start, end):
    start = start.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    hours = int((end - start).total_seconds() // 3600) + 2
    out = []
    for lat, _lon in points:
        wind = 47.0 if abs(lat - 40.0) < 0.05 else 5.0
        snow = 1.5 if abs(lat - 40.6) < 0.05 else 0.0
        out.append(HourlySeries(start=start, wind_mph=[wind] * hours, gust_mph=[wind] * hours,
                                rain_in=[0.0] * hours, snow_in=[snow] * hours))
    return out


@mock.patch("routing.services.weather.fetch_hourly", side_effect=fake_weather)
@mock.patch("routing.services.osrm.get_routes", side_effect=fake_routes)
class PlanViewTests(SimpleTestCase):
    def body(self, **overrides):
        dep = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
        data = {
            "origin": {"lat": 40.0, "lon": -100.0, "label": "A"},
            "destination": {"lat": 40.0, "lon": -98.55, "label": "B"},
            "departure": dep,
            "load_lb": 35_000,
            "interval_mi": 25,
        }
        data.update(overrides)
        return json.dumps(data)

    def post(self, body):
        return self.client.post("/api/plan", data=body, content_type="application/json")

    def test_recommends_calm_route(self, *_):
        resp = self.post(self.body())
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()
        self.assertEqual(len(data["routes"]), 3)
        best = next(r for r in data["routes"] if r["id"] == data["recommended_id"])
        self.assertEqual(best["name"], "B")
        route_a = data["routes"][0]
        self.assertFalse(route_a["travelable"])
        self.assertAlmostEqual(route_a["miles_by_level"]["No Travel"], 100.0)
        self.assertAlmostEqual(data["routes"][2]["miles_by_level"]["High"], 100.0)
        self.assertEqual([c["mile"] for c in best["checkpoints"]], [0, 25, 50, 75, 100])
        self.assertEqual(len(data["heatmap"]["hours"]), 49)
        self.assertEqual(len(data["heatmap"]["levels"][0]), len(data["heatmap"]["cells"]))

    def test_rejects_bad_interval(self, *_):
        resp = self.post(self.body(interval_mi=30))
        self.assertEqual(resp.status_code, 400)

    def test_rejects_naive_datetime(self, *_):
        resp = self.post(self.body(departure="2026-01-01T10:00"))
        self.assertEqual(resp.status_code, 400)

    def test_rejects_missing_coords(self, *_):
        resp = self.post(self.body(origin={"label": "x"}))
        self.assertEqual(resp.status_code, 400)

    def test_rejects_far_future_departure(self, *_):
        dep = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
        resp = self.post(self.body(departure=dep))
        self.assertEqual(resp.status_code, 400)
