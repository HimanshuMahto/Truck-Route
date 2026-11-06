from __future__ import annotations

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


@dataclass
class Assessment:
    level: Level
    wind_level: Level
    rain_level: Level
    snow_level: Level
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "level": int(self.level),
            "level_label": self.level.label,
            "wind_level": int(self.wind_level),
            "rain_level": int(self.rain_level),
            "snow_level": int(self.snow_level),
            "reasons": self.reasons,
        }


def assess(wind_mph: float, rain_in_hr: float, snow_in_hr: float, load_lb: float) -> Assessment:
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

    return Assessment(level=max(wind, rain, snow), wind_level=wind, rain_level=rain, snow_level=snow, reasons=reasons)
