from django.test import SimpleTestCase

from routing.services.risk import Level, apply_load_rules, assess, classify_rain, classify_snow, classify_wind


class WindTests(SimpleTestCase):
    def test_bands(self):
        cases = [
            (0, Level.LOW), (24.9, Level.LOW),
            (25, Level.MODERATE), (34.9, Level.MODERATE),
            (35, Level.HIGH), (44.9, Level.HIGH),
            (45, Level.SEVERE), (54.9, Level.SEVERE),
            (55, Level.NO_TRAVEL), (80, Level.NO_TRAVEL),
        ]
        for mph, expected in cases:
            with self.subTest(mph=mph):
                self.assertEqual(classify_wind(mph), expected)


class RainTests(SimpleTestCase):
    def test_bands(self):
        cases = [
            (0.0, Level.LOW), (0.099, Level.LOW),
            (0.10, Level.MODERATE), (0.24, Level.MODERATE),
            (0.25, Level.HIGH), (0.49, Level.HIGH),
            (0.50, Level.SEVERE), (1.00, Level.SEVERE),
            (1.01, Level.NO_TRAVEL),
        ]
        for v, expected in cases:
            with self.subTest(rain=v):
                self.assertEqual(classify_rain(v), expected)


class SnowTests(SimpleTestCase):
    def test_bands(self):
        cases = [
            (0.0, Level.LOW), (0.49, Level.LOW),
            (0.5, Level.MODERATE), (0.99, Level.MODERATE),
            (1.0, Level.HIGH), (1.99, Level.HIGH),
            (2.0, Level.SEVERE), (3.0, Level.SEVERE),
            (3.01, Level.NO_TRAVEL),
        ]
        for v, expected in cases:
            with self.subTest(snow=v):
                self.assertEqual(classify_snow(v), expected)


class LoadRuleTests(SimpleTestCase):
    def test_55_mph_no_travel_for_any_load(self):
        self.assertEqual(assess(55, 0, 0, 0).level, Level.NO_TRAVEL)
        self.assertEqual(assess(60, 0, 0, 10_000).level, Level.NO_TRAVEL)

    def test_45_54_mph_over_30k_is_no_travel(self):
        self.assertEqual(assess(50, 0, 0, 30_001).level, Level.NO_TRAVEL)
        self.assertEqual(assess(50, 0, 0, 30_000).level, Level.SEVERE)

    def test_35_44_mph_over_40k_is_severe(self):
        self.assertEqual(assess(40, 0, 0, 40_001).level, Level.SEVERE)
        self.assertEqual(assess(40, 0, 0, 40_000).level, Level.HIGH)

    def test_load_rules_do_not_touch_lower_wind(self):
        self.assertEqual(apply_load_rules(Level.MODERATE, 80_000), Level.MODERATE)

    def test_heavy_load_at_45_54_goes_straight_to_no_travel(self):
        self.assertEqual(assess(46, 0, 0, 45_000).level, Level.NO_TRAVEL)


class CombinedTests(SimpleTestCase):
    def test_worst_condition_wins(self):
        a = assess(wind_mph=10, rain_in_hr=0.3, snow_in_hr=2.5, load_lb=20_000)
        self.assertEqual(a.rain_level, Level.HIGH)
        self.assertEqual(a.snow_level, Level.SEVERE)
        self.assertEqual(a.level, Level.SEVERE)

    def test_reasons_explain_load_escalation(self):
        a = assess(40, 0, 0, 42_000)
        self.assertTrue(any("42,000 lb" in r and "Severe" in r for r in a.reasons))

    def test_calm_has_no_reasons(self):
        self.assertEqual(assess(5, 0, 0, 10_000).reasons, [])
