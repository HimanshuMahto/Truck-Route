from django.test import SimpleTestCase

from routing.services.geo import bearing
from routing.services.risk import (
    Conditions,
    Level,
    assess,
    classify_crosswind,
    classify_ice,
    classify_visibility,
    compass,
    crosswind_mph,
)


class CrosswindTests(SimpleTestCase):
    def test_component_is_wind_times_sine(self):
        self.assertAlmostEqual(crosswind_mph(30, 0, 90), 30)
        self.assertAlmostEqual(crosswind_mph(30, 90, 90), 0, places=6)
        self.assertAlmostEqual(crosswind_mph(30, 270, 90), 0, places=6)
        self.assertAlmostEqual(crosswind_mph(30, 30, 90), 30 * 0.8660254, places=4)

    def test_bands(self):
        heavy = 30_000
        self.assertEqual(classify_crosswind(14.9, heavy)[1], Level.LOW)
        self.assertEqual(classify_crosswind(15, heavy)[1], Level.MODERATE)
        self.assertEqual(classify_crosswind(25, heavy)[1], Level.HIGH)
        self.assertEqual(classify_crosswind(35, heavy)[1], Level.SEVERE)
        self.assertEqual(classify_crosswind(45, heavy)[1], Level.NO_TRAVEL)

    def test_light_load_raises_one_step(self):
        self.assertEqual(classify_crosswind(16, 6_000), (Level.MODERATE, Level.HIGH))
        self.assertEqual(classify_crosswind(46, 6_000), (Level.NO_TRAVEL, Level.NO_TRAVEL))
        self.assertEqual(classify_crosswind(10, 6_000), (Level.LOW, Level.LOW))
        self.assertEqual(classify_crosswind(16, 10_000), (Level.MODERATE, Level.MODERATE))

    def test_compass_and_bearing(self):
        self.assertEqual(compass(0), "N")
        self.assertEqual(compass(350), "N")
        self.assertEqual(compass(95), "E")
        self.assertEqual(compass(225), "SW")
        self.assertAlmostEqual(bearing((0, 0), (0, 1)), 90, places=3)
        self.assertAlmostEqual(bearing((0, 0), (1, 0)), 0, places=3)


class VisibilityIceTests(SimpleTestCase):
    def test_visibility_bands(self):
        self.assertEqual(classify_visibility(None), Level.LOW)
        self.assertEqual(classify_visibility(2000), Level.LOW)
        self.assertEqual(classify_visibility(1609), Level.LOW)
        self.assertEqual(classify_visibility(1000), Level.MODERATE)
        self.assertEqual(classify_visibility(500), Level.HIGH)
        self.assertEqual(classify_visibility(200), Level.SEVERE)
        self.assertEqual(classify_visibility(99), Level.NO_TRAVEL)

    def test_freezing_codes(self):
        self.assertEqual(classify_ice(5, 0, 66)[0], Level.SEVERE)
        self.assertEqual(classify_ice(5, 0, 56)[0], Level.SEVERE)
        self.assertEqual(classify_ice(5, 0, 67)[0], Level.NO_TRAVEL)

    def test_rain_at_or_below_freezing(self):
        self.assertEqual(classify_ice(-1, 0.02, 61)[0], Level.HIGH)
        self.assertEqual(classify_ice(0, 0, 53)[0], Level.HIGH)
        self.assertEqual(classify_ice(1, 0.02, 61)[0], Level.LOW)
        self.assertEqual(classify_ice(-3, 0, 3)[0], Level.LOW)
        self.assertEqual(classify_ice(None, 0.2, 61)[0], Level.LOW)


class AssessTests(SimpleTestCase):
    def test_brief_mode_ignores_new_factors(self):
        a = assess(10, 0, 0, 35_000)
        self.assertEqual(a.level, Level.LOW)
        self.assertEqual(a.crosswind_level, Level.LOW)
        self.assertIsNone(a.crosswind_mph)

    def test_crosswind_drives_level(self):
        c = Conditions(wind_from_deg=0, road_bearing_deg=90)
        a = assess(30, 0, 0, 35_000, c)
        self.assertEqual(a.wind_level, Level.MODERATE)
        self.assertEqual(a.crosswind_level, Level.HIGH)
        self.assertEqual(a.level, Level.HIGH)
        self.assertTrue(any("Crosswind 30 mph (wind from the N, road heading E): High" in r for r in a.reasons))

    def test_no_crosswind_without_road_direction(self):
        a = assess(40, 0, 0, 35_000, Conditions(wind_from_deg=0))
        self.assertEqual(a.crosswind_level, Level.LOW)
        self.assertEqual(a.level, Level.HIGH)

    def test_fog_and_ice_in_reasons(self):
        a = assess(5, 0.05, 0, 35_000, Conditions(visibility_m=300, temp_c=-2, weather_code=61))
        self.assertEqual(a.visibility_level, Level.SEVERE)
        self.assertEqual(a.ice_level, Level.HIGH)
        self.assertEqual(a.level, Level.SEVERE)
        self.assertTrue(any(r.startswith("Visibility 0.19 mi") for r in a.reasons))
        self.assertTrue(any("28°F" in r for r in a.reasons))

    def test_alerts_set_a_floor(self):
        alerts = [{"event": "Winter Storm Warning", "level": 2}, {"event": "Special Weather Statement", "level": None}]
        a = assess(5, 0, 0, 35_000, Conditions(alerts=alerts))
        self.assertEqual(a.alert_level, Level.HIGH)
        self.assertEqual(a.level, Level.HIGH)
        self.assertIn("Official alert, Winter Storm Warning: High", a.reasons)

    def test_to_dict_has_new_fields(self):
        d = assess(30, 0, 0, 35_000, Conditions(wind_from_deg=0, road_bearing_deg=90)).to_dict()
        for key in ("crosswind_level", "visibility_level", "ice_level", "alert_level", "crosswind_mph"):
            self.assertIn(key, d)
        self.assertEqual(d["crosswind_mph"], 30.0)
