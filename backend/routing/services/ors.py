from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache

from .geo import METERS_PER_MILE, LatLon, haversine_mi
from .osrm import RawRoute, RoutingError, cap_speed, with_detours

TIMEOUT_S = 30
CACHE_TTL_S = 15 * 60
SNAP_RADIUS_M = 5000
ALTERNATIVES_MAX_MI = 40
NO_ROUTE_CODES = {2009, 2010}
LIMIT_CODE = 2004

TRUCK_LIMITS = {
    "height_m": (2.0, 5.0),
    "width_m": (1.5, 3.5),
    "length_m": (4.0, 30.0),
    "weight_t": (3.5, 60.0),
}


class OrsUnavailable(Exception):
    pass


class NoTruckRoute(Exception):
    pass


class _LimitExceeded(OrsUnavailable):
    pass


class TruckError(ValueError):
    pass


@dataclass(frozen=True)
class Truck:
    height_m: float
    width_m: float
    length_m: float
    weight_t: float
    hazmat: bool = False

    def to_dict(self) -> dict:
        return {
            "height_m": self.height_m,
            "width_m": self.width_m,
            "length_m": self.length_m,
            "weight_t": self.weight_t,
            "hazmat": self.hazmat,
        }

    def restrictions(self) -> dict:
        return {
            "height": self.height_m,
            "width": self.width_m,
            "length": self.length_m,
            "weight": self.weight_t,
            "hazmat": self.hazmat,
        }

    def describe(self) -> str:
        text = f"{self.height_m:g} m high, {self.width_m:g} m wide, {self.length_m:g} m long, {self.weight_t:g} t gross"
        return text + ", carrying hazardous goods" if self.hazmat else text


DEFAULT_TRUCK = Truck(height_m=3.8, width_m=2.6, length_m=12.0, weight_t=25.0)


def parse_truck(value) -> Truck | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise TruckError("truck must be an object")
    nums = {}
    for key, (lo, hi) in TRUCK_LIMITS.items():
        try:
            n = float(value.get(key))
        except (TypeError, ValueError):
            raise TruckError(f"truck.{key} must be a number")
        if not (lo <= n <= hi):
            raise TruckError(f"truck.{key} must be between {lo:g} and {hi:g}")
        nums[key] = round(n, 2)
    return Truck(**nums, hazmat=bool(value.get("hazmat")))


def enabled() -> bool:
    return bool(settings.ORS_API_KEY)


def _post(body: dict) -> list[dict]:
    key = "ors:" + hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()
    cached = cache.get(key)
    if cached is not None:
        return cached
    url = f"{settings.ORS_URL.rstrip('/')}/v2/directions/driving-hgv/geojson"
    headers = {
        "Authorization": settings.ORS_API_KEY,
        "Content-Type": "application/json",
        "Accept": "application/geo+json, application/json",
        "User-Agent": settings.HTTP_USER_AGENT,
    }
    try:
        resp = requests.post(url, json=body, headers=headers, timeout=TIMEOUT_S)
    except requests.RequestException as exc:
        raise OrsUnavailable(f"Truck routing unreachable: {exc}") from exc
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code == 200 and data.get("features"):
        cache.set(key, data["features"], CACHE_TTL_S)
        return data["features"]
    error = data.get("error") if isinstance(data, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    message = (error.get("message") if isinstance(error, dict) else error) or f"HTTP {resp.status_code}"
    if code in NO_ROUTE_CODES:
        raise NoTruckRoute(str(message))
    if code == LIMIT_CODE:
        raise _LimitExceeded(str(message))
    if resp.status_code in (401, 403):
        raise OrsUnavailable("Truck routing key was rejected")
    if resp.status_code == 429:
        raise OrsUnavailable("Truck routing daily or per-minute limit reached")
    raise OrsUnavailable(f"Truck routing failed: {message}")


def _to_raw(feature: dict, source: str) -> RawRoute:
    coords = [(c[1], c[0]) for c in feature["geometry"]["coordinates"]]
    n = len(coords) - 1
    seg_mi = [haversine_mi(a, b) for a, b in zip(coords, coords[1:])]
    props = feature.get("properties", {})
    summary = props.get("summary", {})
    total_mi = float(summary.get("distance", 0)) / METERS_PER_MILE
    total_s = float(summary.get("duration", 0))
    geo_mi = sum(seg_mi)
    if total_mi > 0 and geo_mi > 0:
        seg_mi = [m * total_mi / geo_mi for m in seg_mi]

    seg_s = [0.0] * n
    for segment in props.get("segments", []):
        for step in segment.get("steps", []):
            a, b = step.get("way_points", [0, 0])
            b = min(b, n)
            if b <= a:
                continue
            span = sum(seg_mi[a:b])
            for j in range(a, b):
                seg_s[j] = float(step.get("duration", 0)) * (seg_mi[j] / span if span else 1 / (b - a))
    found = sum(seg_s)
    if found > 0 and total_s > 0:
        seg_s = [s * total_s / found for s in seg_s]
    elif total_s > 0:
        dist = sum(seg_mi) or 1.0
        seg_s = [total_s * m / dist for m in seg_mi]
    return RawRoute(coords=coords, seg_miles=seg_mi, seg_seconds=cap_speed(seg_mi, seg_s), source=source)


def route(points: list[LatLon], alternatives: int, truck: Truck | None) -> list[RawRoute]:
    body: dict = {
        "coordinates": [[round(lon, 6), round(lat, 6)] for lat, lon in points],
        "radiuses": [SNAP_RADIUS_M] * len(points),
        "instructions": True,
        "units": "m",
    }
    if truck is not None:
        body["options"] = {"vehicle_type": "hgv", "profile_params": {"restrictions": truck.restrictions()}}
    direct = haversine_mi(points[0], points[-1])
    if alternatives and len(points) == 2 and direct <= ALTERNATIVES_MAX_MI:
        body["alternative_routes"] = {"target_count": alternatives, "weight_factor": 1.6, "share_factor": 0.6}
    try:
        features = _post(body)
    except _LimitExceeded:
        if "alternative_routes" not in body:
            raise
        body.pop("alternative_routes")
        features = _post(body)
    return [_to_raw(f, "ors") for f in features]


def get_routes(origin: LatLon, dest: LatLon, truck: Truck | None, want: int = 3) -> list[RawRoute]:
    try:
        return with_detours(
            lambda pts, alt: route(pts, alt, truck),
            origin,
            dest,
            want,
            "ors-detour",
            skip=(RoutingError, OrsUnavailable, NoTruckRoute),
        )
    except RoutingError as exc:
        raise NoTruckRoute(str(exc)) from exc
