from __future__ import annotations

import math
from datetime import datetime, timedelta

from . import weather
from .geo import LatLon, haversine_mi, resample, simplify
from .risk import assess

HOURS = 48
CORRIDOR_MI = 40.0
PAD_DEG = 0.6
MAX_CELLS = 400
MIN_STEP_DEG = 0.12


def _grid(bbox: tuple[float, float, float, float], step_lat: float):
    s, w, n, e = bbox
    mid = math.radians((s + n) / 2)
    step_lon = step_lat / max(0.2, math.cos(mid))
    ny = int(math.ceil((n - s) / step_lat)) + 1
    nx = int(math.ceil((e - w) / step_lon)) + 1
    return ny, nx, step_lon


def _corridor_cells(routes: list[list[LatLon]], bbox, step_lat: float):
    ny, nx, step_lon = _grid(bbox, step_lat)
    s, w = bbox[0], bbox[1]
    samples = [p for r in routes for p in resample(simplify(r, 0.002), 8.0)]
    lat_tol = CORRIDOR_MI / 69.0
    cells = []
    for iy in range(ny):
        lat = s + iy * step_lat
        near = [q for q in samples if abs(q[0] - lat) <= lat_tol]
        if not near:
            continue
        for ix in range(nx):
            p = (lat, w + ix * step_lon)
            if any(haversine_mi(p, q) <= CORRIDOR_MI for q in near):
                cells.append((iy, ix, p))
    return ny, nx, step_lon, cells


def build_heatmap(routes: list[list[LatLon]], departure: datetime, load_lb: float, extended: bool = False) -> dict:
    lats = [p[0] for r in routes for p in r]
    lons = [p[1] for r in routes for p in r]
    bbox = (min(lats) - PAD_DEG, min(lons) - PAD_DEG, max(lats) + PAD_DEG, max(lons) + PAD_DEG)

    span = max(bbox[2] - bbox[0], (bbox[3] - bbox[1]) * math.cos(math.radians((bbox[0] + bbox[2]) / 2)))
    step = max(MIN_STEP_DEG, span / 24)
    while True:
        ny, nx, step_lon, cells = _corridor_cells(routes, bbox, step)
        if len(cells) <= MAX_CELLS:
            break
        step *= 1.2

    start = weather.floor_hour(departure)
    series = weather.fetch_hourly([c[2] for c in cells], start, start + timedelta(hours=HOURS))

    hours = [(start + timedelta(hours=h)).isoformat() for h in range(HOURS + 1)]
    levels = []
    for h in range(HOURS + 1):
        row = []
        for s in series:
            i = min(h, len(s.wind_mph) - 1)
            conditions = s.conditions(i) if extended else None
            row.append(int(assess(s.wind_mph[i], s.rain_in[i], s.snow_in[i], load_lb, conditions).level))
        levels.append(row)

    return {
        "grid": {"lat0": bbox[0], "lon0": bbox[1], "dlat": step, "dlon": step_lon, "ny": ny, "nx": nx},
        "cells": [[iy, ix] for iy, ix, _ in cells],
        "hours": hours,
        "levels": levels,
        "includes": ["wind", "rain", "snow", "visibility", "ice"] if extended else ["wind", "rain", "snow"],
    }
