from datetime import datetime, timezone
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from routing.services import alerts, places


def nws_feature(event, onset="2026-01-01T00:00:00Z", ends="2026-01-02T00:00:00Z"):
    return {"properties": {"id": f"urn:{event}", "event": event, "status": "Actual", "onset": onset, "ends": ends, "headline": event, "severity": "Severe"}}


class FakeResponse:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload

    def json(self):
        return self._payload


@override_settings(WEATHER_ALERTS=True)
class AlertTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_us_boxes(self):
        self.assertTrue(alerts.in_us(39.7, -104.9))
        self.assertTrue(alerts.in_us(61.2, -149.9))
        self.assertFalse(alerts.in_us(28.6, 77.2))

    def test_outside_us_is_not_checked(self):
        result = alerts.for_routes([[(0, 28.6, 77.2), (25, 28.9, 77.5)]])
        self.assertFalse(result.checked)
        self.assertEqual(result.note, alerts.NOT_US)
        self.assertEqual(result.per_route, [[[], []]])

    @override_settings(WEATHER_ALERTS=False)
    def test_switched_off(self):
        self.assertEqual(alerts.for_routes([[(0, 39.7, -104.9)]]).note, alerts.OFF)

    @mock.patch("routing.services.alerts.requests.get")
    def test_maps_alerts_to_checkpoints(self, get):
        get.return_value = FakeResponse(200, {"features": [nws_feature("Winter Storm Warning"), nws_feature("Special Weather Statement")]})
        pts = [(0, 39.7, -104.9), (25, 39.9, -105.3), (50, 40.1, -105.7)]
        result = alerts.for_routes([pts])
        self.assertTrue(result.checked)
        first = result.per_route[0][0]
        self.assertEqual([a["event"] for a in first], ["Winter Storm Warning", "Special Weather Statement"])
        self.assertEqual(first[0]["level"], 2)
        self.assertIsNone(first[1]["level"])

    @mock.patch("routing.services.alerts.requests.get")
    def test_all_lookups_failing(self, get):
        get.return_value = FakeResponse(500, {})
        result = alerts.for_routes([[(0, 39.7, -104.9)]])
        self.assertFalse(result.checked)
        self.assertEqual(result.note, alerts.UNAVAILABLE)

    def test_active_window(self):
        a = alerts._normalize(nws_feature("High Wind Warning"))
        self.assertTrue(alerts.active_at(a, datetime(2026, 1, 1, 12, tzinfo=timezone.utc)))
        self.assertFalse(alerts.active_at(a, datetime(2026, 1, 2, 1, tzinfo=timezone.utc)))
        self.assertFalse(alerts.active_at(a, datetime(2025, 12, 31, 23, tzinfo=timezone.utc)))


class PlacesTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    @mock.patch("routing.services.places.requests.post")
    def test_ranks_truck_friendly_stops_first(self, post):
        post.return_value = FakeResponse(200, {"elements": [
            {"type": "node", "lat": 28.61, "lon": 77.21, "tags": {"amenity": "fuel", "name": "City Fuel"}},
            {"type": "node", "lat": 28.65, "lon": 77.25, "tags": {"amenity": "restaurant", "name": "Sher-e-Punjab Dhaba"}},
            {"type": "way", "center": {"lat": 28.7, "lon": 77.3}, "tags": {"highway": "services", "name": "NH44 Plaza"}},
            {"type": "node", "lat": 28.6, "lon": 77.2, "tags": {"amenity": "fuel"}},
        ]})
        found = places.nearby(28.6, 77.2)
        self.assertEqual([p["kind"] for p in found], ["Service area", "Dhaba", "Fuel station", "Fuel station"])
        self.assertEqual(found[0]["name"], "NH44 Plaza")
        self.assertIn("data", post.call_args.kwargs["data"])

    @override_settings(OVERPASS_URLS=["https://main", "https://mirror"])
    @mock.patch("routing.services.places.requests.post")
    def test_falls_back_to_mirror(self, post):
        ok = FakeResponse(200, {"elements": [{"type": "node", "lat": 1.0, "lon": 2.0, "tags": {"amenity": "fuel", "name": "Mirror Fuel"}}]})
        post.side_effect = [FakeResponse(502, {}), ok]
        found = places.nearby(1.0, 2.0)
        self.assertEqual(found[0]["name"], "Mirror Fuel")
        self.assertEqual([c.args[0] for c in post.call_args_list], ["https://main", "https://mirror"])

    @mock.patch("routing.services.places.requests.post")
    def test_busy(self, post):
        post.return_value = FakeResponse(429, {})
        with self.assertRaises(places.PlacesError):
            places.nearby(1, 2)
