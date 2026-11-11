from __future__ import annotations

import math
from bisect import bisect_right

EARTH_RADIUS_MI = 3958.8
METERS_PER_MILE = 1609.344

LatLon = tuple[float, float]


def haversine_mi(a: LatLon, b: LatLon) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(min(1.0, math.sqrt(h)))


def cumulative(values: list[float]) -> list[float]:
    out = [0.0]
    for v in values:
        out.append(out[-1] + v)
    return out


def interpolate(cum: list[float], target: float) -> tuple[int, float]:
    if target <= cum[0]:
        return 0, 0.0
    if target >= cum[-1]:
        return len(cum) - 2, 1.0
    i = bisect_right(cum, target) - 1
    span = cum[i + 1] - cum[i]
    t = 0.0 if span == 0 else (target - cum[i]) / span
    return i, t


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def point_at(coords: list[LatLon], cum_mi: list[float], mile: float) -> LatLon:
    i, t = interpolate(cum_mi, mile)
    (lat1, lon1), (lat2, lon2) = coords[i], coords[i + 1]
    return (lerp(lat1, lat2, t), lerp(lon1, lon2, t))


def slice_polyline(coords: list[LatLon], cum_mi: list[float], start: float, end: float) -> list[LatLon]:
    out = [point_at(coords, cum_mi, start)]
    for idx, d in enumerate(cum_mi):
        if start < d < end:
            out.append(coords[idx])
    out.append(point_at(coords, cum_mi, end))
    return out


def simplify(coords: list[LatLon], tolerance_deg: float = 0.0005) -> list[LatLon]:
    n = len(coords)
    if n < 3:
        return list(coords)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    tol2 = tolerance_deg**2
    while stack:
        s, e = stack.pop()
        (ay, ax), (by, bx) = coords[s], coords[e]
        dx, dy = bx - ax, by - ay
        seg2 = dx * dx + dy * dy
        best_i, best_d = -1, tol2
        for i in range(s + 1, e):
            py, px = coords[i]
            if seg2 == 0:
                d2 = (px - ax) ** 2 + (py - ay) ** 2
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
                d2 = (px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2
            if d2 > best_d:
                best_i, best_d = i, d2
        if best_i != -1:
            keep[best_i] = True
            stack.append((s, best_i))
            stack.append((best_i, e))
    return [c for c, k in zip(coords, keep) if k]


def resample(coords: list[LatLon], step_mi: float) -> list[LatLon]:
    cum = cumulative([haversine_mi(a, b) for a, b in zip(coords, coords[1:])])
    total = cum[-1]
    if total == 0:
        return [coords[0]]
    n = max(1, int(total // step_mi))
    pts = [point_at(coords, cum, k * step_mi) for k in range(n + 1)]
    if total - n * step_mi > 1e-6:
        pts.append(coords[-1])
    return pts


def bearing(a: LatLon, b: LatLon) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlon = lon2 - lon1
    x = math.sin(dlon) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360) % 360
