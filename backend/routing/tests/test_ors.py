from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from routing.services import ors, routes
from routing.services.osrm import RawRoute


def feature(coords, distance_m, duration_s, steps):
    return {
        "geometry": {"coordinates": [[lon, lat] for lat, lon in coords]},
        "properties": {
            "summary": {"distance": distance_m, "duration": duration_s},
            "segments": [{"steps": [{"duration": d, "way_points": wp} for d, wp in steps]}],
        },
    }


class FakeResponse:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload

    def json(self):
        return self._payload


TRUCK = ors.Truck(height_m=4.0, width_m=2.5, length_m=12, weight_t=30, hazmat=True)


@override_settings(ORS_API_KEY="test-key", TRUCK_MAX_SPEED_MPH=200)
class OrsClientTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_parses_geometry_and_step_durations(self):
        f = feature([(0, 0), (0, 0.1), (0, 0.2), (0, 0.3)], 30_000, 1200, [(600, [0, 1]), (600, [1, 3]), (0, [3, 3])])
        raw = ors._to_raw(f, "ors")
        self.assertEqual(len(raw.coords), 4)
        self.assertAlmostEqual(raw.distance_mi, 30_000 / 1609.344, places=3)
        self.assertAlmostEqual(raw.duration_s, 1200, places=3)
        self.assertAlmostEqual(raw.seg_seconds[0], 600, places=3)
        self.assertAlmostEqual(raw.seg_seconds[1], 300, places=3)

    @mock.patch("routing.services.ors.requests.post")
    def test_sends_truck_restrictions_and_key(self, post):
        post.return_value = FakeResponse(200, {"features": [feature([(0, 0), (0, 1)], 111_000, 5000, [(5000, [0, 1])])]})
        out = ors.route([(0, 0), (0, 1)], 0, TRUCK)
        self.assertEqual(len(out), 1)
        body = post.call_args.kwargs["json"]
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "test-key")
        self.assertEqual(body["coordinates"], [[0, 0], [1, 0]])
        self.assertEqual(body["options"]["vehicle_type"], "hgv")
        self.assertEqual(body["options"]["profile_params"]["restrictions"], {"height": 4.0, "width": 2.5, "length": 12, "weight": 30, "hazmat": True})
        self.assertNotIn("alternative_routes", body)

    @mock.patch("routing.services.ors.requests.post")
    def test_asks_for_alternatives_on_short_trips(self, post):
        post.return_value = FakeResponse(200, {"features": [feature([(0, 0), (0, 0.2)], 22_000, 900, [(900, [0, 1])])]})
        ors.route([(0, 0), (0, 0.2)], 3, None)
        self.assertEqual(post.call_args.kwargs["json"]["alternative_routes"]["target_count"], 3)

    @mock.patch("routing.services.ors.requests.post")
    def test_retries_without_alternatives_when_over_limit(self, post):
        ok = FakeResponse(200, {"features": [feature([(0, 0), (0, 0.2)], 22_000, 900, [(900, [0, 1])])]})
        post.side_effect = [FakeResponse(400, {"error": {"code": 2004, "message": "too far"}}), ok]
        out = ors.route([(0, 0), (0, 0.2)], 3, None)
        self.assertEqual(len(out), 1)
        self.assertNotIn("alternative_routes", post.call_args.kwargs["json"])

    @mock.patch("routing.services.ors.requests.post")
    def test_no_route_codes(self, post):
        post.return_value = FakeResponse(404, {"error": {"code": 2009, "message": "Route could not be found"}})
        with self.assertRaises(ors.NoTruckRoute):
            ors.route([(0, 0), (0, 1)], 0, TRUCK)

    @mock.patch("routing.services.ors.requests.post")
    def test_bad_key_is_unavailable(self, post):
        post.return_value = FakeResponse(403, {"error": "Access to this API has been disallowed"})
        with self.assertRaises(ors.OrsUnavailable):
            ors.route([(0, 0), (0, 1)], 0, TRUCK)


class TruckParseTests(SimpleTestCase):
    def test_parse(self):
        t = ors.parse_truck({"height_m": "3.8", "width_m": 2.6, "length_m": 12, "weight_t": 25, "hazmat": False})
        self.assertEqual(t, ors.DEFAULT_TRUCK)
        self.assertIsNone(ors.parse_truck(None))

    def test_out_of_range(self):
        with self.assertRaises(ors.TruckError):
            ors.parse_truck({"height_m": 9, "width_m": 2.6, "length_m": 12, "weight_t": 25})


def osrm_routes(origin, dest, want=3):
    return [RawRoute(coords=[origin, dest], seg_miles=[10], seg_seconds=[600], source="osrm")]


@mock.patch("routing.services.osrm.get_routes", side_effect=osrm_routes)
class FallbackTests(SimpleTestCase):
    @override_settings(ORS_API_KEY="")
    def test_without_key_uses_osrm(self, _osrm):
        result = routes.find_routes((0, 0), (0, 1), TRUCK)
        self.assertFalse(result.truck_checked)
        self.assertEqual(result.note, routes.NOT_SET_UP)
        self.assertEqual(result.info()["engine"], "osrm")

    @override_settings(ORS_API_KEY="k")
    @mock.patch("routing.services.ors.get_routes", side_effect=ors.NoTruckRoute("blocked"))
    def test_no_truck_route_falls_back_with_warning(self, *_):
        result = routes.find_routes((0, 0), (0, 1), TRUCK)
        self.assertFalse(result.truck_checked)
        self.assertEqual(result.note, routes.NO_TRUCK_ROUTE)

    @override_settings(ORS_API_KEY="k")
    @mock.patch("routing.services.ors.get_routes", side_effect=ors.OrsUnavailable("down"))
    def test_outage_falls_back(self, *_):
        self.assertEqual(routes.find_routes((0, 0), (0, 1), TRUCK).note, routes.UNAVAILABLE)

    @override_settings(ORS_API_KEY="k")
    @mock.patch("routing.services.ors.get_routes")
    def test_truck_route_used(self, ors_routes, osrm_mock):
        ors_routes.return_value = [RawRoute(coords=[(0, 0), (0, 1)], seg_miles=[10], seg_seconds=[600], source="ors")]
        result = routes.find_routes((0, 0), (0, 1), TRUCK)
        self.assertTrue(result.truck_checked)
        self.assertEqual(result.info()["truck"]["height_m"], 4.0)
        osrm_mock.assert_not_called()
