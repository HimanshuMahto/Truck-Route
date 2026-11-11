from __future__ import annotations

import requests
from django.conf import settings
from django.core.cache import cache

from .geo import haversine_mi

TIMEOUT_S = 18
RADIUS_M = 10_000
LIMIT = 6
CACHE_TTL_S = 24 * 3600

QUERY = """[out:json][timeout:15];
(
  nwr(around:{r},{lat},{lon})["highway"~"^(rest_area|services)$"];
  nwr(around:{r},{lat},{lon})["amenity"="fuel"];
  nwr(around:{r},{lat},{lon})["amenity"="parking"]["hgv"~"^(yes|designated)$"];
  nwr(around:{r},{lat},{lon})["amenity"~"^(restaurant|fast_food|cafe)$"]["name"~"dhaba",i];
);
out center tags 80;"""


class PlacesError(Exception):
    pass


def _kind(tags: dict) -> tuple[str, int]:
    name = (tags.get("name") or "").lower()
    truck_ok = tags.get("hgv") in ("yes", "designated")
    if tags.get("highway") == "services":
        return "Service area", 0
    if tags.get("amenity") == "parking" and truck_ok:
        return "Truck parking", 0
    if tags.get("highway") == "rest_area":
        return "Rest area", 1
    if "dhaba" in name:
        return "Dhaba", 1
    if tags.get("amenity") == "fuel":
        return ("Fuel, trucks welcome" if truck_ok or tags.get("fuel:HGV_diesel") == "yes" else "Fuel station"), (1 if truck_ok else 2)
    return "Stop", 3


def nearby(lat: float, lon: float) -> list[dict]:
    key = f"stops:{lat:.2f},{lon:.2f}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    query = QUERY.format(r=RADIUS_M, lat=f"{lat:.5f}", lon=f"{lon:.5f}")
    elements = None
    error = "Place search is unavailable right now"
    for url in settings.OVERPASS_URLS:
        try:
            resp = requests.post(url, data={"data": query}, headers={"User-Agent": settings.HTTP_USER_AGENT}, timeout=TIMEOUT_S)
        except requests.RequestException:
            continue
        if resp.status_code != 200:
            error = "Place search is busy right now"
            continue
        try:
            elements = resp.json().get("elements", [])
            break
        except ValueError:
            error = "Place search returned an unreadable answer"
    if elements is None:
        raise PlacesError(error)

    seen = set()
    out = []
    for el in elements:
        tags = el.get("tags") or {}
        plat = el.get("lat") or (el.get("center") or {}).get("lat")
        plon = el.get("lon") or (el.get("center") or {}).get("lon")
        if plat is None or plon is None:
            continue
        kind, rank = _kind(tags)
        name = tags.get("name") or tags.get("brand") or tags.get("operator")
        dedupe = (name or kind, round(plat, 3), round(plon, 3))
        if dedupe in seen:
            continue
        seen.add(dedupe)
        miles = haversine_mi((lat, lon), (plat, plon))
        out.append(
            {
                "name": name or kind,
                "kind": kind,
                "lat": round(plat, 5),
                "lon": round(plon, 5),
                "miles_away": round(miles, 1),
                "open_24h": tags.get("opening_hours") == "24/7",
                "_rank": (rank if name else rank + 1, miles),
            }
        )
    out.sort(key=lambda p: p["_rank"])
    for p in out:
        p.pop("_rank")
    out = out[:LIMIT]
    cache.set(key, out, CACHE_TTL_S)
    return out
