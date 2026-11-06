from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import osrm, weather
from .geo import LatLon, cumulative, interpolate, lerp, point_at, simplify, slice_polyline
from .heatmap import build_heatmap
from .risk import Level, assess

ALLOWED_INTERVALS = (10, 25, 50)
ROUTE_NAMES = "ABC"
MILES_ROUND = 1


@dataclass
class Checkpoint:
    mile: float
    lat: float
    lon: float
    eta: datetime
    zone_start: float
    zone_end: float

    @property
    def zone_miles(self) -> float:
        return self.zone_end - self.zone_start


def checkpoint_miles(total_mi: float, interval_mi: float) -> list[float]:
    miles = [0.0]
    m = interval_mi
    while m < total_mi:
        miles.append(m)
        m += interval_mi
    if len(miles) > 1 and total_mi - miles[-1] < 1.0:
        miles[-1] = total_mi
    else:
        miles.append(total_mi)
    return miles


def zones(miles: list[float]) -> list[tuple[float, float]]:
    out = []
    for i, m in enumerate(miles):
        start = 0.0 if i == 0 else (miles[i - 1] + m) / 2
        end = miles[-1] if i == len(miles) - 1 else (m + miles[i + 1]) / 2
        out.append((start, end))
    return out


def build_checkpoints(route: osrm.RawRoute, departure: datetime, interval_mi: float) -> list[Checkpoint]:
    cum_mi = cumulative(route.seg_miles)
    cum_s = cumulative(route.seg_seconds)
    miles = checkpoint_miles(cum_mi[-1], interval_mi)
    out = []
    for mile, (z0, z1) in zip(miles, zones(miles)):
        i, t = interpolate(cum_mi, mile)
        lat, lon = point_at(route.coords, cum_mi, mile)
        eta = departure + timedelta(seconds=lerp(cum_s[i], cum_s[i + 1], t))
        out.append(Checkpoint(mile=mile, lat=lat, lon=lon, eta=eta, zone_start=z0, zone_end=z1))
    return out


def rank_key(summary: dict) -> tuple:
    m = summary["miles_by_level"]
    return (
        round(m["No Travel"], MILES_ROUND),
        round(m["Severe"], MILES_ROUND),
        round(m["High"], MILES_ROUND),
        round(summary["avg_risk"], 3),
        summary["duration_s"],
    )


CRITERIA = [
    ("fewer No Travel miles", lambda s: f"{s['miles_by_level']['No Travel']:.1f} mi"),
    ("fewer Severe miles", lambda s: f"{s['miles_by_level']['Severe']:.1f} mi"),
    ("fewer High miles", lambda s: f"{s['miles_by_level']['High']:.1f} mi"),
    ("lower average risk", lambda s: f"{s['avg_risk']:.2f}"),
    ("shorter travel time", lambda s: _fmt_duration(s["duration_s"])),
]


def _fmt_duration(seconds: float) -> str:
    h, rem = divmod(int(round(seconds / 60)), 60)
    return f"{h}h {rem:02d}m"


def compare(best: dict, others: list[dict]) -> list[dict]:
    out = []
    bk = rank_key(best)
    for o in others:
        ok = rank_key(o)
        for idx, (phrase, fmt) in enumerate(CRITERIA):
            if bk[idx] != ok[idx]:
                out.append({"route": o["name"], "reason": phrase, "best": fmt(best), "other": fmt(o)})
                break
        else:
            out.append({"route": o["name"], "reason": "tied on every criterion", "best": "", "other": ""})
    return out


def explain(best: dict, others: list[dict]) -> str:
    if not others:
        return "Only one route was available."
    parts = [
        f"vs Route {c['route']}: {c['reason']}" + (f" ({c['best']} vs {c['other']})" if c["best"] else "")
        for c in compare(best, others)
    ]
    return f"Route {best['name']} recommended - " + "; ".join(parts) + "."


def _segments(route: osrm.RawRoute, cps: list[Checkpoint], levels: list[Level]) -> list[dict]:
    cum_mi = cumulative(route.seg_miles)
    runs: list[tuple[float, float, Level]] = []
    for cp, lvl in zip(cps, levels):
        if runs and runs[-1][2] == lvl:
            runs[-1] = (runs[-1][0], cp.zone_end, lvl)
        else:
            runs.append((cp.zone_start, cp.zone_end, lvl))
    out = []
    for start, end, lvl in runs:
        if end - start <= 0:
            continue
        pts = simplify(slice_polyline(route.coords, cum_mi, start, end))
        out.append({"level": int(lvl), "coords": [[round(a, 5), round(b, 5)] for a, b in pts]})
    return out


def plan_trip(origin: LatLon, destination: LatLon, departure: datetime, load_lb: float, interval_mi: int) -> dict:
    raw_routes = osrm.get_routes(origin, destination, want=3)
    all_cps = [build_checkpoints(r, departure, interval_mi) for r in raw_routes]

    flat = [cp for cps in all_cps for cp in cps]
    last_eta = max(cp.eta for cp in flat)

    with ThreadPoolExecutor(max_workers=2) as pool:
        series_future = pool.submit(weather.fetch_hourly, [(cp.lat, cp.lon) for cp in flat], departure, last_eta)
        heat_future = pool.submit(build_heatmap, [r.coords for r in raw_routes], departure, load_lb)
        series = series_future.result()
        heatmap = heat_future.result()

    routes: list[dict] = []
    k = 0
    for idx, (raw, cps) in enumerate(zip(raw_routes, all_cps)):
        checkpoints = []
        levels: list[Level] = []
        miles_by_level = {lvl.label: 0.0 for lvl in Level}
        weighted = 0.0
        for cp in cps:
            wx = series[k].at(cp.eta)
            k += 1
            a = assess(wx["wind_mph"], wx["rain_in_hr"], wx["snow_in_hr"], load_lb)
            levels.append(a.level)
            miles_by_level[a.level.label] += cp.zone_miles
            weighted += int(a.level) * cp.zone_miles
            checkpoints.append(
                {
                    "mile": round(cp.mile, 1),
                    "lat": round(cp.lat, 5),
                    "lon": round(cp.lon, 5),
                    "eta": cp.eta.isoformat(),
                    "weather": {k2: (round(v, 2) if isinstance(v, float) else v) for k2, v in wx.items()},
                    **a.to_dict(),
                }
            )
        total = raw.distance_mi
        routes.append(
            {
                "id": idx,
                "name": ROUTE_NAMES[idx],
                "source": raw.source,
                "distance_mi": round(total, 1),
                "duration_s": round(raw.duration_s),
                "departure": departure.isoformat(),
                "arrival": (departure + timedelta(seconds=raw.duration_s)).isoformat(),
                "miles_by_level": {kk: round(v, 1) for kk, v in miles_by_level.items()},
                "avg_risk": round(weighted / total, 3) if total else 0.0,
                "max_level": int(max(levels)),
                "max_level_label": max(levels).label,
                "travelable": max(levels) < Level.NO_TRAVEL,
                "checkpoints": checkpoints,
                "segments": _segments(raw, cps, levels),
                "path": [[round(a, 5), round(b, 5)] for a, b in simplify(raw.coords)],
            }
        )

    ranked = sorted(routes, key=rank_key)
    for rank, r in enumerate(ranked, start=1):
        r["rank"] = rank
    best = ranked[0]

    return {
        "recommended_id": best["id"],
        "recommendation": explain(best, ranked[1:]),
        "comparisons": compare(best, ranked[1:]),
        "interval_mi": interval_mi,
        "load_lb": load_lb,
        "routes": routes,
        "heatmap": heatmap,
    }
