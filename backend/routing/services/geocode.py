from __future__ import annotations

import requests
from django.conf import settings
from django.core.cache import cache

TIMEOUT_S = 10


class GeocodeError(Exception):
    pass


def _label(props: dict) -> str:
    parts = [props.get("name"), props.get("city"), props.get("state"), props.get("country")]
    seen: list[str] = []
    for p in parts:
        if p and p not in seen:
            seen.append(p)
    return ", ".join(seen)


def search(query: str, limit: int = 6) -> list[dict]:
    query = query.strip()
    if len(query) < 2:
        return []
    key = f"geo:{limit}:{query.lower()}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        resp = requests.get(
            settings.PHOTON_URL,
            params={"q": query, "limit": limit, "lang": "en"},
            timeout=TIMEOUT_S,
            headers={"User-Agent": settings.HTTP_USER_AGENT},
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise GeocodeError(f"Geocoding failed: {exc}") from exc

    results = []
    for f in resp.json().get("features", []):
        lon, lat = f["geometry"]["coordinates"]
        results.append({"label": _label(f.get("properties", {})), "lat": lat, "lon": lon})
    cache.set(key, results, 24 * 3600)
    return results


def reverse(lat: float, lon: float) -> str | None:
    key = f"rev:{lat:.2f}:{lon:.2f}"
    cached = cache.get(key)
    if cached is not None:
        return cached or None
    try:
        resp = requests.get(
            settings.PHOTON_REVERSE_URL,
            params={"lat": lat, "lon": lon, "lang": "en"},
            timeout=5,
            headers={"User-Agent": settings.HTTP_USER_AGENT},
        )
        resp.raise_for_status()
        features = resp.json().get("features", [])
    except (requests.RequestException, ValueError):
        return None
    name = ""
    if features:
        props = features[0].get("properties", {})
        place = props.get("city") or props.get("town") or props.get("village") or props.get("county") or props.get("name")
        name = ", ".join(p for p in (place, props.get("state")) if p)
    cache.set(key, name, 7 * 24 * 3600)
    return name or None
