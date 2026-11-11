from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import IntEnum


class Level(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return LEVEL_LABELS[self]


LEVEL_LABELS = {
    Level.LOW: "Low",
    Level.MODERATE: "Moderate",
    Level.HIGH: "High",
    Level.SEVERE: "Severe",
    Level.NO_TRAVEL: "No Travel",
}

WIND_BANDS = [(55.0, Level.NO_TRAVEL), (45.0, Level.SEVERE), (35.0, Level.HIGH), (25.0, Level.MODERATE)]
RAIN_BANDS = [(0.50, Level.SEVERE), (0.25, Level.HIGH), (0.10, Level.MODERATE)]
SNOW_BANDS = [(2.0, Level.SEVERE), (1.0, Level.HIGH), (0.5, Level.MODERATE)]
RAIN_NO_TRAVEL_ABOVE = 1.00
SNOW_NO_TRAVEL_ABOVE = 3.0

HEAVY_LOAD_NO_TRAVEL_LB = 30_000
HEAVY_LOAD_SEVERE_LB = 40_000

CROSSWIND_BANDS = [(45.0, Level.NO_TRAVEL), (35.0, Level.SEVERE), (25.0, Level.HIGH), (15.0, Level.MODERATE)]
LIGHT_LOAD_LB = 10_000
METERS_PER_MILE = 1609.344
VISIBILITY_BANDS_M = [(100.0, Level.NO_TRAVEL), (402.0, Level.SEVERE), (805.0, Level.HIGH), (1609.0, Level.MODERATE)]
FREEZING_CODES = {56: Level.SEVERE, 57: Level.SEVERE, 66: Level.SEVERE, 67: Level.NO_TRAVEL}
DRIZZLE_CODES = {51, 53, 55}
ICE_TEMP_C = 0.0
ICE_LEVEL = Level.HIGH
COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def _band(value: float, bands: list[tuple[float, Level]]) -> Level:
    for threshold, level in bands:
        if value >= threshold:
            return level
    return Level.LOW


def classify_wind(mph: float) -> Level:
    return _band(mph, WIND_BANDS)


def classify_rain(in_per_hr: float) -> Level:
    if in_per_hr > RAIN_NO_TRAVEL_ABOVE:
        return Level.NO_TRAVEL
    return _band(in_per_hr, RAIN_BANDS)


def classify_snow(in_per_hr: float) -> Level:
    if in_per_hr > SNOW_NO_TRAVEL_ABOVE:
        return Level.NO_TRAVEL
    return _band(in_per_hr, SNOW_BANDS)


def apply_load_rules(wind_level: Level, load_lb: float) -> Level:
    if wind_level == Level.SEVERE and load_lb > HEAVY_LOAD_NO_TRAVEL_LB:
        return Level.NO_TRAVEL
    if wind_level == Level.HIGH and load_lb > HEAVY_LOAD_SEVERE_LB:
        return Level.SEVERE
    return wind_level


def compass(deg: float) -> str:
    return COMPASS[int(((deg % 360) + 22.5) // 45) % 8]


def crosswind_mph(wind_mph: float, wind_from_deg: float, road_bearing_deg: float) -> float:
    return abs(wind_mph * math.sin(math.radians(wind_from_deg - road_bearing_deg)))


def classify_crosswind(mph: float, load_lb: float) -> tuple[Level, Level]:
    base = _band(mph, CROSSWIND_BANDS)
    if base >= Level.MODERATE and load_lb < LIGHT_LOAD_LB:
        return base, Level(min(Level.NO_TRAVEL, base + 1))
    return base, base


def classify_visibility(meters: float | None) -> Level:
    if meters is None:
        return Level.LOW
    for threshold, level in VISIBILITY_BANDS_M:
        if meters < threshold:
            return level
    return Level.LOW


def classify_ice(temp_c: float | None, rain_in_hr: float, code: int | None) -> tuple[Level, str]:
    if code in FREEZING_CODES:
        heavy = FREEZING_CODES[code] == Level.NO_TRAVEL
        kind = "Heavy freezing rain" if heavy else ("Freezing drizzle" if code in (56, 57) else "Freezing rain")
        return FREEZING_CODES[code], kind
    wet = rain_in_hr > 0 or code in DRIZZLE_CODES
    if temp_c is not None and temp_c <= ICE_TEMP_C and wet:
        return ICE_LEVEL, "Rain at or below freezing"
    return Level.LOW, ""


@dataclass
class Conditions:
    wind_from_deg: float | None = None
    road_bearing_deg: float | None = None
    visibility_m: float | None = None
    temp_c: float | None = None
    weather_code: int | None = None
    alerts: list[dict] = field(default_factory=list)


@dataclass
class Assessment:
    level: Level
    wind_level: Level
    rain_level: Level
    snow_level: Level
    reasons: list[str] = field(default_factory=list)
    crosswind_level: Level = Level.LOW
    visibility_level: Level = Level.LOW
    ice_level: Level = Level.LOW
    alert_level: Level = Level.LOW
    crosswind_mph: float | None = None

    def to_dict(self) -> dict:
        return {
            "level": int(self.level),
            "level_label": self.level.label,
            "wind_level": int(self.wind_level),
            "rain_level": int(self.rain_level),
            "snow_level": int(self.snow_level),
            "crosswind_level": int(self.crosswind_level),
            "visibility_level": int(self.visibility_level),
            "ice_level": int(self.ice_level),
            "alert_level": int(self.alert_level),
            "crosswind_mph": None if self.crosswind_mph is None else round(self.crosswind_mph, 1),
            "reasons": self.reasons,
        }


def _extended(a: Assessment, wind_mph: float, rain_in_hr: float, load_lb: float, c: Conditions) -> None:
    if c.wind_from_deg is not None and c.road_bearing_deg is not None:
        cross = crosswind_mph(wind_mph, c.wind_from_deg, c.road_bearing_deg)
        base, final = classify_crosswind(cross, load_lb)
        a.crosswind_mph = cross
        a.crosswind_level = final
        where = f"wind from the {compass(c.wind_from_deg)}, road heading {compass(c.road_bearing_deg)}"
        if final != base:
            a.reasons.append(
                f"Crosswind {cross:.0f} mph ({where}) with a light {load_lb:,.0f} lb load: {base.label} -> {final.label}"
            )
        elif final > Level.LOW:
            a.reasons.append(f"Crosswind {cross:.0f} mph ({where}): {final.label}")

    a.visibility_level = classify_visibility(c.visibility_m)
    if a.visibility_level > Level.LOW:
        miles = c.visibility_m / METERS_PER_MILE
        a.reasons.append(f"Visibility {miles:.2f} mi ({c.visibility_m:,.0f} m), fog or heavy precipitation: {a.visibility_level.label}")

    a.ice_level, kind = classify_ice(c.temp_c, rain_in_hr, c.weather_code)
    if a.ice_level > Level.LOW:
        if c.temp_c is not None:
            temp_f = c.temp_c * 9 / 5 + 32
            a.reasons.append(f"{kind} ({temp_f:.0f}°F / {c.temp_c:.0f}°C), ice on the road: {a.ice_level.label}")
        else:
            a.reasons.append(f"{kind}, ice on the road: {a.ice_level.label}")

    for alert in c.alerts:
        level = alert.get("level")
        if level is None:
            continue
        level = Level(level)
        if level > a.alert_level:
            a.alert_level = level
        a.reasons.append(f"Official alert, {alert['event']}: {level.label}")

    a.level = max(a.level, a.crosswind_level, a.visibility_level, a.ice_level, a.alert_level)


def assess(
    wind_mph: float,
    rain_in_hr: float,
    snow_in_hr: float,
    load_lb: float,
    conditions: Conditions | None = None,
) -> Assessment:
    base_wind = classify_wind(wind_mph)
    wind = apply_load_rules(base_wind, load_lb)
    rain = classify_rain(rain_in_hr)
    snow = classify_snow(snow_in_hr)

    reasons: list[str] = []
    if wind != base_wind:
        reasons.append(
            f"Wind {wind_mph:.0f} mph with {load_lb:,.0f} lb load: {base_wind.label} -> {wind.label}"
        )
    elif wind > Level.LOW:
        reasons.append(f"Wind {wind_mph:.0f} mph: {wind.label}")
    if rain > Level.LOW:
        reasons.append(f"Rain {rain_in_hr:.2f} in/hr: {rain.label}")
    if snow > Level.LOW:
        reasons.append(f"Snow {snow_in_hr:.2f} in/hr: {snow.label}")

    result = Assessment(level=max(wind, rain, snow), wind_level=wind, rain_level=rain, snow_level=snow, reasons=reasons)
    if conditions is not None:
        _extended(result, wind_mph, rain_in_hr, load_lb, conditions)
    return result
