import json
from datetime import datetime, timedelta, timezone
from unittest import mock

from django.test import TestCase, override_settings

from routing.models import Trip
from routing.services import briefing as briefing_service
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


@override_settings(GEMINI_API_KEY="")
@mock.patch("routing.services.weather.fetch_hourly", side_effect=fake_weather)
@mock.patch("routing.services.osrm.get_routes", side_effect=fake_routes)
class PlanViewTests(TestCase):
    def body(self, **overrides):
        dep = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
        data = {
            "origin": {"lat": 40.0, "lon": -100.0, "label": "Start town"},
            "destination": {"lat": 40.0, "lon": -98.55, "label": "End town"},
            "departure": dep,
            "load_lb": 35_000,
            "interval_mi": 25,
            "timezone": "America/Denver",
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

    def test_returns_departure_options(self, *_):
        data = self.post(self.body()).json()
        options = data["departure_options"]
        self.assertEqual(len(options["hours"]), 25)
        self.assertEqual(options["hours"][0]["offset_h"], 0)
        self.assertEqual(options["hours"][0]["route"], "B")
        self.assertEqual(options["best"], {"start_h": 0, "end_h": 24})

    def test_stores_trip_without_exposing_facts(self, *_):
        data = self.post(self.body()).json()
        self.assertNotIn("facts", data)
        self.assertFalse(data["briefing_enabled"])
        trip = Trip.objects.get(slug=data["trip_id"])
        self.assertFalse(trip.saved)
        self.assertEqual(trip.facts["recommended_route"], "B")
        self.assertEqual(trip.facts["trip"]["from"], "Start town")
        self.assertEqual(trip.facts["trip"]["times_are_in"], "America/Denver")
        self.assertEqual(trip.request["timezone"], "America/Denver")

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

    def test_rejects_unknown_timezone(self, *_):
        resp = self.post(self.body(timezone="Mars/Olympus"))
        self.assertEqual(resp.status_code, 400)


def make_trip(**kwargs) -> Trip:
    defaults = {
        "request": {"origin": {"lat": 1, "lon": 2, "label": "A"}},
        "result": {"routes": [], "recommended_id": 0},
        "facts": {"recommended_route": "A", "routes": []},
    }
    defaults.update(kwargs)
    return Trip.objects.create(**defaults)


class SavedTripTests(TestCase):
    def test_unsaved_trip_is_not_shareable(self):
        trip = make_trip()
        self.assertEqual(self.client.get(f"/api/trips/{trip.slug}").status_code, 404)

    def test_save_then_open(self):
        trip = make_trip()
        resp = self.client.post(f"/api/trips/{trip.slug}/save")
        self.assertEqual(resp.status_code, 200)
        trip.refresh_from_db()
        self.assertTrue(trip.saved)
        self.assertIsNotNone(trip.saved_at)
        data = self.client.get(f"/api/trips/{trip.slug}").json()
        self.assertEqual(data["trip_id"], trip.slug)
        self.assertEqual(data["result"]["trip_id"], trip.slug)
        self.assertNotIn("facts", data)
        self.assertNotIn("facts", data["result"])

    def test_save_unknown_trip(self):
        self.assertEqual(self.client.post("/api/trips/doesnotexist/save").status_code, 404)

    def test_saving_twice_keeps_first_saved_time(self):
        trip = make_trip()
        first = self.client.post(f"/api/trips/{trip.slug}/save").json()["saved_at"]
        second = self.client.post(f"/api/trips/{trip.slug}/save").json()["saved_at"]
        self.assertEqual(first, second)


class BriefingViewTests(TestCase):
    @override_settings(GEMINI_API_KEY="")
    def test_not_configured(self):
        trip = make_trip()
        resp = self.client.post(f"/api/trips/{trip.slug}/briefing")
        self.assertEqual(resp.status_code, 503)
        self.assertFalse(resp.json()["retryable"])

    @override_settings(GEMINI_API_KEY="test-key")
    def test_generates_once_then_reuses(self):
        trip = make_trip()
        with mock.patch.object(briefing_service, "generate", return_value=("Take Route A.", "test-model")) as gen:
            first = self.client.post(f"/api/trips/{trip.slug}/briefing")
            second = self.client.post(f"/api/trips/{trip.slug}/briefing")
        self.assertEqual(first.json(), {"briefing": "Take Route A.", "model": "test-model"})
        self.assertEqual(second.json()["briefing"], "Take Route A.")
        self.assertEqual(gen.call_count, 1)
        gen.assert_called_once_with(trip.facts)
        trip.refresh_from_db()
        self.assertEqual(trip.briefing, "Take Route A.")

    @override_settings(GEMINI_API_KEY="test-key")
    def test_unavailable_is_retryable(self):
        trip = make_trip()
        with mock.patch.object(briefing_service, "generate", side_effect=briefing_service.BriefingUnavailable("busy")):
            resp = self.client.post(f"/api/trips/{trip.slug}/briefing")
        self.assertEqual(resp.status_code, 503)
        self.assertTrue(resp.json()["retryable"])

    @override_settings(GEMINI_API_KEY="test-key", BRIEFINGS_PER_IP_PER_HOUR=1)
    def test_rate_limited_per_ip(self):
        a, b = make_trip(), make_trip()
        with mock.patch.object(briefing_service, "generate", return_value=("ok", "m")):
            self.assertEqual(self.client.post(f"/api/trips/{a.slug}/briefing", REMOTE_ADDR="9.9.9.9").status_code, 200)
            self.assertEqual(self.client.post(f"/api/trips/{b.slug}/briefing", REMOTE_ADDR="9.9.9.9").status_code, 429)

    def test_unknown_trip(self):
        self.assertEqual(self.client.post("/api/trips/nope/briefing").status_code, 404)
