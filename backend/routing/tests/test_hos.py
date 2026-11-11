from datetime import datetime, timedelta, timezone

from django.test import SimpleTestCase

from routing.services import hos
from routing.services.osrm import RawRoute
from routing.services.planner import build_checkpoints, route_timeline, stop_views

H = 3600


class ScheduleTests(SimpleTestCase):
    def test_india_rest_every_five_hours_and_overnight_after_eight(self):
        stops = hos.schedule(20 * H, hos.PRESETS["india"])
        self.assertEqual(
            [(s.kind, s.drive_s / H) for s in stops],
            [("break", 5), ("overnight", 8), ("break", 13), ("overnight", 16)],
        )
        self.assertEqual(stops[0].rest_s, 30 * 60)
        self.assertEqual(stops[1].rest_s, 10 * H)

    def test_us_rules(self):
        stops = hos.schedule(12 * H, hos.PRESETS["us"])
        self.assertEqual([(s.kind, s.drive_s / H) for s in stops], [("break", 8), ("overnight", 11)])

    def test_short_trip_has_no_stops(self):
        self.assertEqual(hos.schedule(4 * H, hos.PRESETS["india"]), [])

    def test_no_stop_just_before_arrival(self):
        self.assertEqual(hos.schedule(5 * H + 600, hos.PRESETS["india"]), [])
        self.assertEqual(len(hos.schedule(5 * H + 1800, hos.PRESETS["india"])), 1)

    def test_none_preset(self):
        self.assertEqual(hos.schedule(30 * H, hos.PRESETS["none"]), [])

    def test_timeline_adds_rest_after_each_stop(self):
        tl = hos.Timeline(hos.schedule(20 * H, hos.PRESETS["india"]))
        self.assertEqual(tl.elapsed(4 * H), 4 * H)
        self.assertEqual(tl.elapsed(5 * H), 5 * H)
        self.assertEqual(tl.elapsed(6 * H), 6.5 * H)
        self.assertEqual(tl.elapsed(9 * H), 9 * H + 30 * 60 + 10 * H)
        self.assertEqual(tl.total_rest_s, 2 * (30 * 60 + 10 * H))


class ParseTests(SimpleTestCase):
    def test_presets_and_default(self):
        self.assertEqual(hos.parse(None).preset, "none")
        self.assertEqual(hos.parse("india"), hos.PRESETS["india"])
        self.assertEqual(hos.parse({"preset": "us"}), hos.PRESETS["us"])

    def test_custom(self):
        rules = hos.parse({"preset": "custom", "every_h": 4, "break_min": 20, "daily_h": 9, "overnight_h": 8})
        self.assertEqual((rules.every_h, rules.break_min, rules.daily_h, rules.overnight_h), (4, 20, 9, 8))
        self.assertIn("20 min rest after every 4 h", rules.label)

    def test_custom_out_of_range(self):
        with self.assertRaises(hos.RulesError):
            hos.parse({"preset": "custom", "every_h": 0.2, "break_min": 20, "daily_h": 9, "overnight_h": 8})

    def test_unknown_preset(self):
        with self.assertRaises(hos.RulesError):
            hos.parse({"preset": "mars"})


class PlannerBreakTests(SimpleTestCase):
    def route(self):
        return RawRoute(coords=[(20, 75), (20, 76), (20, 77)], seg_miles=[300, 300], seg_seconds=[6 * H, 6 * H], source="test")

    def test_checkpoint_etas_include_rest(self):
        route = self.route()
        dep = datetime(2026, 1, 1, 6, tzinfo=timezone.utc)
        tl = route_timeline(route, hos.PRESETS["india"])
        cps = build_checkpoints(route, dep, 50, tl)
        by_mile = {c.mile: c for c in cps}
        self.assertEqual(by_mile[250].eta, dep + timedelta(hours=5))
        self.assertEqual(by_mile[300].eta, dep + timedelta(hours=6, minutes=30))
        self.assertEqual(by_mile[450].eta, dep + timedelta(hours=9, minutes=30) + timedelta(hours=10))

    def test_stop_views_place_stops_on_route(self):
        route = self.route()
        dep = datetime(2026, 1, 1, 6, tzinfo=timezone.utc)
        tl = route_timeline(route, hos.PRESETS["india"])
        stops = stop_views(route, tl, dep)
        self.assertEqual([(s["kind"], s["mile"]) for s in stops], [("break", 250), ("overnight", 400)])
        self.assertEqual(stops[1]["arrive"], (dep + timedelta(hours=8, minutes=30)).isoformat())
        self.assertEqual(stops[1]["leave"], (dep + timedelta(hours=18, minutes=30)).isoformat())
        self.assertEqual(stops[1]["rest_min"], 600)
