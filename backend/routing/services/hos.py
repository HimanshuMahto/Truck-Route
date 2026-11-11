from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass

SKIP_NEAR_END_S = 15 * 60

CUSTOM_LIMITS = {
    "every_h": (1.0, 12.0),
    "break_min": (10, 120),
    "daily_h": (1.0, 16.0),
    "overnight_h": (4.0, 14.0),
}


class RulesError(ValueError):
    pass


@dataclass(frozen=True)
class BreakRules:
    preset: str
    every_h: float = 0.0
    break_min: int = 0
    daily_h: float = 0.0
    overnight_h: float = 0.0

    @property
    def active(self) -> bool:
        return self.preset != "none"

    @property
    def label(self) -> str:
        if not self.active:
            return "No breaks"
        name = {"india": "India", "us": "US (FMCSA)", "custom": "Custom"}[self.preset]
        return (
            f"{name}: {self.break_min} min rest after every {_hours(self.every_h)} of driving, "
            f"at most {_hours(self.daily_h)} of driving a day, then {_hours(self.overnight_h)} overnight"
        )

    def to_dict(self) -> dict:
        return {
            "preset": self.preset,
            "every_h": self.every_h,
            "break_min": self.break_min,
            "daily_h": self.daily_h,
            "overnight_h": self.overnight_h,
            "label": self.label,
        }


def _hours(h: float) -> str:
    whole = int(h)
    mins = round((h - whole) * 60)
    if mins == 0:
        return f"{whole} h"
    return f"{whole} h {mins} min" if whole else f"{mins} min"


PRESETS = {
    "india": BreakRules("india", every_h=5.0, break_min=30, daily_h=8.0, overnight_h=10.0),
    "us": BreakRules("us", every_h=8.0, break_min=30, daily_h=11.0, overnight_h=10.0),
    "none": BreakRules("none"),
}


def parse(value) -> BreakRules:
    if value is None:
        return PRESETS["none"]
    if isinstance(value, str):
        value = {"preset": value}
    if not isinstance(value, dict):
        raise RulesError("breaks must be an object with a preset")
    preset = str(value.get("preset") or "none")
    if preset in PRESETS:
        return PRESETS[preset]
    if preset != "custom":
        raise RulesError("breaks.preset must be one of india, us, custom, none")
    nums = {}
    for key, (lo, hi) in CUSTOM_LIMITS.items():
        try:
            n = float(value.get(key))
        except (TypeError, ValueError):
            raise RulesError(f"breaks.{key} must be a number")
        if not (lo <= n <= hi):
            raise RulesError(f"breaks.{key} must be between {lo:g} and {hi:g}")
        nums[key] = n
    return BreakRules(
        "custom",
        every_h=round(nums["every_h"], 2),
        break_min=int(round(nums["break_min"])),
        daily_h=round(nums["daily_h"], 2),
        overnight_h=round(nums["overnight_h"], 2),
    )


@dataclass(frozen=True)
class Stop:
    kind: str
    drive_s: float
    rest_s: float


def schedule(total_drive_s: float, rules: BreakRules) -> list[Stop]:
    if not rules.active or total_drive_s <= 0:
        return []
    every = rules.every_h * 3600
    daily = rules.daily_h * 3600
    stops: list[Stop] = []
    driven = since_break = today = 0.0
    while True:
        step = min(every - since_break, daily - today)
        if driven + step >= total_drive_s - SKIP_NEAR_END_S:
            return stops
        driven += step
        since_break += step
        today += step
        if today >= daily - 1e-6:
            stops.append(Stop("overnight", driven, rules.overnight_h * 3600))
            today = since_break = 0.0
        else:
            stops.append(Stop("break", driven, rules.break_min * 60))
            since_break = 0.0


class Timeline:
    def __init__(self, stops: list[Stop]):
        self.stops = stops
        self._at = [s.drive_s for s in stops]
        self._rest = [0.0]
        for s in stops:
            self._rest.append(self._rest[-1] + s.rest_s)

    def elapsed(self, drive_s: float) -> float:
        return drive_s + self._rest[bisect_left(self._at, drive_s)]

    def rest_before(self, index: int) -> float:
        return self._rest[index]

    @property
    def total_rest_s(self) -> float:
        return self._rest[-1]
