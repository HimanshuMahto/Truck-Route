from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from typing import Callable

import requests
from django.conf import settings

from .geo import METERS_PER_MILE, LatLon, haversine_mi, resample

TIMEOUT_S = 20
MAX_DETOUR_RATIO = 1.6
DUPLICATE_OVERLAP = 0.8
VIA_OFFSETS = [0.12, -0.12, 0.25, -0.25]


class RoutingError(Exception):
    pass


@dataclass
class RawRoute:
    coords: list[LatLon]
    seg_miles: list[float]
    seg_seconds: list[float]
    source: str

    @property
    def distance_mi(self) -> float:
        return sum(self.seg_miles)

    @property
    def duration_s(self) -> float:
        return sum(self.seg_seconds)


def _request(points: list[LatLon], alternatives: int) -> list[dict]:
    coord_str = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
    url = f"{settings.OSRM_URL.rstrip('/')}/route/v1/driving/{coord_str}"
    params = {
        "overview": "full",
        "geometries": "geojson",
        "annotations": "distance,duration",
        "alternatives": str(alternatives) if alternatives else "false",
        "steps": "false",
    }
    try:
        resp = requests.get(url, params=params, timeout=TIMEOUT_S, headers={"User-Agent": settings.HTTP_USER_AGENT})
    except requests.RequestException as exc:
        raise RoutingError(f"Routing service unreachable: {exc}") from exc
    data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
    if resp.status_code != 200 or data.get("code") != "Ok":
        msg = data.get("message") or data.get("code") or f"HTTP {resp.status_code}"
        raise RoutingError(f"Routing failed: {msg}")
    return data["routes"]


def _to_raw(route: dict, source: str) -> RawRoute:
    coords = [(lat, lon) for lon, lat in route["geometry"]["coordinates"]]
    dists: list[float] = []
    durs: list[float] = []
    for leg in route["legs"]:
        ann = leg.get("annotation") or {}
        dists.extend(ann.get("distance", []))
        durs.extend(ann.get("duration", []))

    n = len(coords) - 1
    if len(dists) != n or len(durs) != n:
        seg_mi = [haversine_mi(a, b) for a, b in zip(coords, coords[1:])]
        total_mi = sum(seg_mi) or 1.0
        seg_s = [route["duration"] * m / total_mi for m in seg_mi]
    else:
        seg_mi = [d / METERS_PER_MILE for d in dists]
        seg_s = list(durs)

    return RawRoute(coords=coords, seg_miles=seg_mi, seg_seconds=cap_speed(seg_mi, seg_s), source=source)


def cap_speed(seg_mi: list[float], seg_s: list[float]) -> list[float]:
    cap_mps = settings.TRUCK_MAX_SPEED_MPH * METERS_PER_MILE / 3600
    return [max(s, (m * METERS_PER_MILE) / cap_mps) for m, s in zip(seg_mi, seg_s)]


def _overlap(candidate: RawRoute, existing: RawRoute) -> float:
    cand_pts = resample(candidate.coords, 5.0)
    ref_pts = resample(existing.coords, 1.0)
    close = 0
    for p in cand_pts:
        if any(abs(p[0] - q[0]) < 0.03 and haversine_mi(p, q) <= 1.0 for q in ref_pts):
            close += 1
    return close / len(cand_pts)


def _via_point(origin: LatLon, dest: LatLon, offset_frac: float) -> LatLon:
    mid_lat = (origin[0] + dest[0]) / 2
    mid_lon = (origin[1] + dest[1]) / 2
    kx = math.cos(math.radians(mid_lat))
    dx = (dest[1] - origin[1]) * kx
    dy = dest[0] - origin[0]
    length = math.hypot(dx, dy) or 1e-9
    nx, ny = -dy / length, dx / length
    off = offset_frac * length
    return (mid_lat + ny * off, mid_lon + (nx * off) / kx)


Fetcher = Callable[[list[LatLon], int], list[RawRoute]]


def with_detours(
    fetch: Fetcher,
    origin: LatLon,
    dest: LatLon,
    want: int,
    detour_source: str,
    skip: tuple[type[Exception], ...] = (RoutingError,),
) -> list[RawRoute]:
    routes = fetch([origin, dest], want)[:want]
    if not routes:
        raise RoutingError("No route found between these locations.")
    if len(routes) >= want:
        return routes

    vias = [_via_point(origin, dest, f) for f in VIA_OFFSETS]

    def try_via(via: LatLon) -> RawRoute | None:
        try:
            found = fetch([origin, via, dest], 0)
        except skip:
            return None
        return replace(found[0], source=detour_source) if found else None

    with ThreadPoolExecutor(max_workers=len(vias)) as pool:
        candidates = [c for c in pool.map(try_via, vias) if c is not None]

    shortest = min(r.distance_mi for r in routes)
    for cand in sorted(candidates, key=lambda r: r.duration_s):
        if len(routes) >= want:
            break
        if cand.distance_mi > shortest * MAX_DETOUR_RATIO:
            continue
        if any(_overlap(cand, r) >= DUPLICATE_OVERLAP for r in routes):
            continue
        routes.append(cand)
    return routes


def route(points: list[LatLon], alternatives: int) -> list[RawRoute]:
    return [_to_raw(r, "osrm") for r in _request(points, alternatives)]


def get_routes(origin: LatLon, dest: LatLon, want: int = 3) -> list[RawRoute]:
    return with_detours(route, origin, dest, want, "via-detour")
