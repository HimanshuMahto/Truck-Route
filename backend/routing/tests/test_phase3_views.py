import json
from datetime import datetime, timedelta, timezone
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings

from routing.models import Trip
from routing.services.osrm import RawRoute
from routing.services.weather import HourlySeries

H = 3600


def long_routes(origin, dest, want=3):
    def route(offset):
        coords = [(20 + offset, 75 + i * 0.5) for i in range(13)]
        return RawRoute(coords=coords, seg_miles=[50] * 12, seg_seconds=[H] * 12, source="osrm")

    return [route(0), route(0.4), route(0.8)]


def foggy_weather(points, start, end):
    start = start.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    hours = int((end - start).total_seconds() // 3600) + 2
    out = []
    for lat, _lon in points:
        vis = 150.0 if abs(lat - 20.0) < 0.05 else 20_000.0
        wind = 20.0 if abs(lat - 20.4) < 0.05 else 3.0
        out.append(
            HourlySeries(
                start=start,
                wind_mph=[wind] * hours,
                gust_mph=[wind] * hours,
                rain_in=[0.0] * hours,
                snow_in=[0.0] * hours,
                wind_dir=[0.0] * hours,
                visibility_m=[vis] * hours,
                temp_c=[12.0] * hours,
                code=[45] * hours,
            )
        )
    return out


@override_settings(GEMINI_API_KEY="")
@mock.patch("routing.services.weather.fetch_hourly", side_effect=foggy_weather)
@mock.patch("routing.services.osrm.get_routes", side_effect=long_routes)
class ExtendedPlanTests(TestCase):
    def setUp(self):
        cache.clear()

    def body(self, **overrides):
        dep = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
        data = {
            "origin": {"lat": 20.0, "lon": 75.0, "label": "Start"},
            "destination": {"lat": 20.0, "lon": 81.0, "label": "End"},
            "departure": dep.isoformat(),
            "load_lb": 35_000,
            "interval_mi": 50,
            "timezone": "Asia/Kolkata",
            "rules": "extended",
            "breaks": {"preset": "india"},
            "truck": {"height_m": 3.8, "width_m": 2.6, "length_m": 12, "weight_t": 25, "hazmat": False},
        }
        data.update(overrides)
        return data

    def post(self, data):
        return self.client.post("/api/plan", data=json.dumps(data), content_type="application/json")

    def test_breaks_extend_trip_and_appear_as_stops(self, *_):
        data = self.post(self.body()).json()
        route = data["routes"][0]
        self.assertEqual(route["drive_s"], 12 * H)
        self.assertEqual([(s["kind"], s["mile"]) for s in route["stops"]], [("break", 250), ("overnight", 400)])
        self.assertEqual(route["duration_s"], 12 * H + 30 * 60 + 10 * H)
        dep = datetime.fromisoformat(data["routes"][0]["departure"])
        self.assertEqual(datetime.fromisoformat(route["arrival"]) - dep, timedelta(hours=22, minutes=30))
        mile_450 = next(c for c in route["checkpoints"] if c["mile"] == 450)
        self.assertEqual(datetime.fromisoformat(mile_450["eta"]) - dep, timedelta(hours=19, minutes=30))
        self.assertEqual(data["breaks"]["preset"], "india")

    def test_extended_rules_rank_fog_and_crosswind(self, *_):
        data = self.post(self.body()).json()
        a, b, c = data["routes"]
        self.assertEqual(a["max_level_label"], "Severe")
        self.assertEqual(b["max_level_label"], "Moderate")
        self.assertEqual(c["max_level_label"], "Low")
        self.assertEqual(data["recommended_id"], 2)
        self.assertTrue(any("Visibility" in r for r in a["checkpoints"][1]["reasons"]))
        self.assertTrue(any("Crosswind 20 mph" in r for r in b["checkpoints"][1]["reasons"]))
        self.assertEqual(data["heatmap"]["includes"], ["wind", "rain", "snow", "visibility", "ice"])

    def test_brief_rules_ignore_new_factors(self, *_):
        data = self.post(self.body(rules="brief", breaks={"preset": "none"})).json()
        self.assertTrue(all(r["max_level_label"] == "Low" for r in data["routes"]))
        self.assertEqual(data["routes"][0]["stops"], [])
        self.assertEqual(data["routes"][0]["duration_s"], 12 * H)
        self.assertEqual(data["heatmap"]["includes"], ["wind", "rain", "snow"])

    def test_routing_and_alert_notes(self, *_):
        data = self.post(self.body()).json()
        self.assertFalse(data["routing"]["truck_checked"])
        self.assertFalse(data["routes"][0]["truck_checked"])
        self.assertFalse(data["alerts"]["checked"])

    def test_request_is_stored_for_replans(self, *_):
        data = self.post(self.body()).json()
        trip = Trip.objects.get(slug=data["trip_id"])
        self.assertEqual(trip.request["rules"], "extended")
        self.assertEqual(trip.request["breaks"]["preset"], "india")
        self.assertEqual(trip.request["truck"]["weight_t"], 25)
        self.assertIn("India", trip.facts["trip"]["driving_rules"])
        self.assertIn("door_to_door_time", trip.facts["routes"][0])
        self.assertTrue(trip.facts["routes"][0]["stops"][1].startswith("Overnight rest 10h 00m near mile 400"))

    def test_rejects_bad_options(self, *_):
        self.assertEqual(self.post(self.body(rules="strict")).status_code, 400)
        self.assertEqual(self.post(self.body(breaks={"preset": "mars"})).status_code, 400)
        self.assertEqual(self.post(self.body(truck={"height_m": 12, "width_m": 2.6, "length_m": 12, "weight_t": 25})).status_code, 400)

    def test_old_requests_keep_brief_behaviour(self, *_):
        body = self.body()
        for key in ("rules", "breaks", "truck"):
            body.pop(key)
        data = self.post(body).json()
        self.assertEqual(data["rules"], "brief")
        self.assertEqual(data["breaks"]["preset"], "none")


class StopsViewTests(TestCase):
    def setUp(self):
        cache.clear()

    @mock.patch("routing.services.places.nearby", return_value=[{"name": "NH44 Plaza", "kind": "Service area"}])
    def test_returns_places(self, nearby):
        resp = self.client.get("/api/stops", {"lat": 28.6, "lon": 77.2})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["places"][0]["name"], "NH44 Plaza")
        nearby.assert_called_once_with(28.6, 77.2)

    def test_rejects_bad_coords(self):
        self.assertEqual(self.client.get("/api/stops", {"lat": "x", "lon": 1}).status_code, 400)

    def test_health_reports_truck_routing(self):
        self.assertIn("truck_routing", self.client.get("/api/health").json())
