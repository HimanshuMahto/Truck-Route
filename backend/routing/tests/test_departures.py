from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from routing.services.osrm import RawRoute
from routing.services.planner import best_window, build_checkpoints, clock, risky_stretches, scan_departures
from routing.services.risk import assess
from routing.services.weather import HourlySeries

DEP = datetime(2026, 1, 1, 8, tzinfo=timezone.utc)


def hour(offset, nt=0.0, severe=0.0, high=0.0, avg=0.0):
    return {
        "offset_h": offset,
        "miles_by_level": {"Low": 0, "Moderate": 0, "High": high, "Severe": severe, "No Travel": nt},
        "avg_risk": avg,
    }


class BestWindowTests(SimpleTestCase):
    def test_picks_first_contiguous_safest_run(self):
        hours = [hour(0, severe=20), hour(1, severe=5), hour(2), hour(3, avg=0.05), hour(4, high=10), hour(5)]
        self.assertEqual(best_window(hours), {"start_h": 2, "end_h": 3})

    def test_avg_risk_slack(self):
        hours = [hour(0, avg=0.5), hour(1, avg=0.3), hour(2, avg=0.38), hour(3, avg=0.9)]
        self.assertEqual(best_window(hours), {"start_h": 1, "end_h": 2})

    def test_empty(self):
        self.assertIsNone(best_window([]))


class ScanDeparturesTests(SimpleTestCase):
    def setUp(self):
        self.route = RawRoute(coords=[(0, 0), (0, 1), (0, 2)], seg_miles=[50, 50], seg_seconds=[3600, 3600], source="test")
        self.cps = build_checkpoints(self.route, DEP, 25)

    def series(self, windy_hours: int) -> list[HourlySeries]:
        n = 40
        wind = [47.0 if i < windy_hours else 5.0 for i in range(n)]
        return [HourlySeries(start=DEP, wind_mph=wind, gust_mph=wind, rain_in=[0.0] * n, snow_in=[0.0] * n) for _ in self.cps]

    def test_storm_clears_later(self):
        result = scan_departures([self.route], [self.cps], [self.series(6)], DEP, load_lb=35_000)
        hours = result["hours"]
        self.assertEqual(len(hours), 25)
        self.assertEqual(hours[0]["max_level"], 4)
        self.assertEqual(hours[0]["miles_by_level"]["No Travel"], 100.0)
        self.assertEqual(hours[6]["max_level"], 0)
        self.assertEqual(result["best"], {"start_h": 6, "end_h": 24})
        self.assertEqual(hours[3]["departure"], (DEP + timedelta(hours=3)).isoformat())

    def test_calm_all_day(self):
        result = scan_departures([self.route], [self.cps], [self.series(0)], DEP, load_lb=35_000)
        self.assertEqual(result["best"], {"start_h": 0, "end_h": 24})


class FactsTests(SimpleTestCase):
    def test_clock_uses_local_time(self):
        self.assertEqual(clock(DEP, ZoneInfo("America/Denver")), "Thu 1:00 AM")
        self.assertEqual(clock(DEP + timedelta(hours=6), timezone.utc), "Thu 2:00 PM")

    def test_risky_stretches_group_consecutive_checkpoints(self):
        route = RawRoute(coords=[(0, 0), (0, 1), (0, 2)], seg_miles=[50, 50], seg_seconds=[3600, 3600], source="test")
        cps = build_checkpoints(route, DEP, 25)
        assessed = [assess(*w, load_lb=10_000) for w in [(5, 0, 0), (30, 0, 0), (47, 0, 0), (5, 0, 0), (5, 0, 0)]]
        stretches = risky_stretches(cps, assessed, timezone.utc)
        self.assertEqual(len(stretches), 1)
        s = stretches[0]
        self.assertEqual(s["level"], "Severe")
        self.assertEqual((s["from_mile"], s["to_mile"]), (12, 62))
        self.assertIn("Wind 47 mph", s["cause"])
        self.assertEqual(s["between"], "Thu 8:30 AM and Thu 9:00 AM")
