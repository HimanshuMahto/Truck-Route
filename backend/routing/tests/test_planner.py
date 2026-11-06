from datetime import datetime, timedelta, timezone

from django.test import SimpleTestCase

from routing.services.geo import haversine_mi, simplify, slice_polyline, cumulative
from routing.services.osrm import RawRoute, _via_point
from routing.services.planner import build_checkpoints, checkpoint_miles, explain, rank_key, zones


def summary(name, nt=0.0, severe=0.0, high=0.0, avg=0.0, duration=3600):
    return {
        "name": name,
        "miles_by_level": {"Low": 0, "Moderate": 0, "High": high, "Severe": severe, "No Travel": nt},
        "avg_risk": avg,
        "duration_s": duration,
    }


class CheckpointMilesTests(SimpleTestCase):
    def test_regular_spacing_includes_end(self):
        self.assertEqual(checkpoint_miles(60, 25), [0, 25, 50, 60])

    def test_exact_multiple(self):
        self.assertEqual(checkpoint_miles(50, 25), [0, 25, 50])

    def test_tiny_stub_is_merged(self):
        self.assertEqual(checkpoint_miles(50.4, 25), [0, 25, 50.4])

    def test_short_trip(self):
        self.assertEqual(checkpoint_miles(7, 10), [0, 7])

    def test_zones_partition_the_route(self):
        z = zones([0, 25, 50, 60])
        self.assertEqual(z, [(0, 12.5), (12.5, 37.5), (37.5, 55), (55, 60)])
        self.assertAlmostEqual(sum(b - a for a, b in z), 60)


class EtaTests(SimpleTestCase):
    def test_eta_uses_cumulative_segment_time(self):
        route = RawRoute(
            coords=[(0, 0), (0, 1), (0, 2)], seg_miles=[50, 50], seg_seconds=[3600, 7200], source="test"
        )
        dep = datetime(2026, 1, 1, 8, tzinfo=timezone.utc)
        cps = build_checkpoints(route, dep, 25)
        self.assertEqual([c.mile for c in cps], [0, 25, 50, 75, 100])
        self.assertEqual(cps[0].eta, dep)
        self.assertEqual(cps[1].eta, dep + timedelta(minutes=30))
        self.assertEqual(cps[2].eta, dep + timedelta(hours=1))
        self.assertEqual(cps[3].eta, dep + timedelta(hours=2))
        self.assertEqual(cps[4].eta, dep + timedelta(hours=3))


class RankingTests(SimpleTestCase):
    def test_priority_order(self):
        routes = [
            summary("A", severe=10, high=0, avg=0.5, duration=100),
            summary("B", severe=0, high=50, avg=1.5, duration=900),
            summary("C", severe=0, high=20, avg=1.9, duration=800),
            summary("D", severe=0, high=20, avg=1.2, duration=999),
        ]
        ranked = [r["name"] for r in sorted(routes, key=rank_key)]
        self.assertEqual(ranked, ["D", "C", "B", "A"])

    def test_travel_time_breaks_full_ties(self):
        a, b = summary("A", duration=5000), summary("B", duration=4000)
        self.assertEqual(sorted([a, b], key=rank_key)[0]["name"], "B")

    def test_no_travel_dominates_severe(self):
        a = summary("A", nt=10, severe=0)
        b = summary("B", nt=0, severe=15)
        self.assertEqual(sorted([a, b], key=rank_key)[0]["name"], "B")

    def test_explanation_names_deciding_criterion(self):
        best = summary("B", severe=0, high=5)
        other = summary("A", severe=12, high=0)
        text = explain(best, [other])
        self.assertIn("fewer Severe miles", text)
        self.assertIn("Route B", text)


class GeoTests(SimpleTestCase):
    def test_haversine_one_degree_longitude_at_equator(self):
        self.assertAlmostEqual(haversine_mi((0, 0), (0, 1)), 69.09, places=1)

    def test_simplify_drops_collinear_points(self):
        line = [(0, i * 0.01) for i in range(100)]
        self.assertEqual(simplify(line), [line[0], line[-1]])

    def test_slice_polyline_endpoints(self):
        coords = [(0, 0), (0, 1), (0, 2)]
        cum = cumulative([haversine_mi(a, b) for a, b in zip(coords, coords[1:])])
        part = slice_polyline(coords, cum, cum[-1] * 0.25, cum[-1] * 0.75)
        self.assertAlmostEqual(part[0][1], 0.5)
        self.assertEqual(part[1], (0, 1))
        self.assertAlmostEqual(part[-1][1], 1.5)

    def test_via_point_is_perpendicular_to_midpoint(self):
        lat, lon = _via_point((0, 0), (0, 2), 0.25)
        self.assertAlmostEqual(lon, 1.0)
        self.assertAlmostEqual(abs(lat), 0.5)
