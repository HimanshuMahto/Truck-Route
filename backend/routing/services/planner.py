from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo

from . import alerts as nws
from . import hos, ors, osrm, routes, weather
from .geo import LatLon, bearing, cumulative, interpolate, lerp, point_at, simplify, slice_polyline
from .heatmap import build_heatmap
from .risk import Level, assess

RULES = ("extended", "brief")
RULE_LABELS = {
    "extended": "Extended: the brief's wind, rain, snow and load rules plus crosswind, visibility, ice and official alerts",
    "brief": "Brief only: wind, rain, snow and load rules exactly as in the assessment brief",
}
BEARING_SPAN_MI = 1.0
MAX_FACT_STOPS = 8

ALLOWED_INTERVALS = (10, 25, 50)
ROUTE_NAMES = "ABC"
MILES_ROUND = 1
DEPARTURE_SCAN_HOURS = 24
AVG_RISK_SLACK = 0.1


@dataclass
class Checkpoint:
    mile: float
    lat: float
    lon: float
    eta: datetime
    zone_start: float
    zone_end: float
    drive_s: float = 0.0
    bearing: float | None = None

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


def road_bearing(route: osrm.RawRoute, cum_mi: list[float], mile: float) -> float | None:
    total = cum_mi[-1]
    a = point_at(route.coords, cum_mi, max(0.0, mile - BEARING_SPAN_MI))
    b = point_at(route.coords, cum_mi, min(total, mile + BEARING_SPAN_MI))
    if a == b:
        return None
    return bearing(a, b)


def build_checkpoints(
    route: osrm.RawRoute, departure: datetime, interval_mi: float, timeline: hos.Timeline | None = None
) -> list[Checkpoint]:
    cum_mi = cumulative(route.seg_miles)
    cum_s = cumulative(route.seg_seconds)
    miles = checkpoint_miles(cum_mi[-1], interval_mi)
    out = []
    for mile, (z0, z1) in zip(miles, zones(miles)):
        i, t = interpolate(cum_mi, mile)
        lat, lon = point_at(route.coords, cum_mi, mile)
        drive = lerp(cum_s[i], cum_s[i + 1], t)
        elapsed = timeline.elapsed(drive) if timeline else drive
        out.append(
            Checkpoint(
                mile=mile,
                lat=lat,
                lon=lon,
                eta=departure + timedelta(seconds=elapsed),
                zone_start=z0,
                zone_end=z1,
                drive_s=drive,
                bearing=road_bearing(route, cum_mi, mile),
            )
        )
    return out


def route_timeline(route: osrm.RawRoute, rules: hos.BreakRules) -> hos.Timeline:
    return hos.Timeline(hos.schedule(route.duration_s, rules))


def stop_views(route: osrm.RawRoute, timeline: hos.Timeline, departure: datetime) -> list[dict]:
    cum_mi = cumulative(route.seg_miles)
    cum_s = cumulative(route.seg_seconds)
    out = []
    for stop in timeline.stops:
        i, t = interpolate(cum_s, stop.drive_s)
        mile = lerp(cum_mi[i], cum_mi[i + 1], t)
        lat, lon = point_at(route.coords, cum_mi, mile)
        arrive = departure + timedelta(seconds=timeline.elapsed(stop.drive_s))
        out.append(
            {
                "kind": stop.kind,
                "mile": round(mile, 1),
                "lat": round(lat, 5),
                "lon": round(lon, 5),
                "arrive": arrive.isoformat(),
                "leave": (arrive + timedelta(seconds=stop.rest_s)).isoformat(),
                "rest_min": round(stop.rest_s / 60),
                "driven_s": round(stop.drive_s),
            }
        )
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


def _summarize(cps: list[Checkpoint], levels: list[Level], total_mi: float, duration_s: float) -> dict:
    miles_by_level = {lvl.label: 0.0 for lvl in Level}
    weighted = 0.0
    for cp, lvl in zip(cps, levels):
        miles_by_level[lvl.label] += cp.zone_miles
        weighted += int(lvl) * cp.zone_miles
    return {
        "miles_by_level": {k: round(v, 1) for k, v in miles_by_level.items()},
        "avg_risk": round(weighted / total_mi, 3) if total_mi else 0.0,
        "duration_s": round(duration_s),
        "max_level": int(max(levels)),
    }


def assess_at(
    cp: Checkpoint, s: weather.HourlySeries, when: datetime, load_lb: float, extended: bool, cp_alerts: list[dict]
):
    wx = s.at(when)
    active = [a for a in cp_alerts if nws.active_at(a, when)]
    conditions = s.conditions(s.index_at(when), cp.bearing, active) if extended else None
    return wx, active, assess(wx["wind_mph"], wx["rain_in_hr"], wx["snow_in_hr"], load_lb, conditions)


def _levels_at(
    cps: list[Checkpoint],
    series: list[weather.HourlySeries],
    shift: timedelta,
    load_lb: float,
    extended: bool = False,
    cp_alerts: list[list[dict]] | None = None,
) -> list[Level]:
    cp_alerts = cp_alerts or [[] for _ in cps]
    return [assess_at(cp, s, cp.eta + shift, load_lb, extended, al)[2].level for cp, s, al in zip(cps, series, cp_alerts)]


def best_window(hours: list[dict]) -> dict | None:
    if not hours:
        return None

    def key(h: dict) -> tuple:
        m = h["miles_by_level"]
        return (round(m["No Travel"], MILES_ROUND), round(m["Severe"], MILES_ROUND), round(m["High"], MILES_ROUND), h["avg_risk"])

    best = min(key(h) for h in hours)
    good = [key(h)[:3] == best[:3] and key(h)[3] <= best[3] + AVG_RISK_SLACK for h in hours]
    start = good.index(True)
    end = start
    while end + 1 < len(hours) and good[end + 1]:
        end += 1
    return {"start_h": hours[start]["offset_h"], "end_h": hours[end]["offset_h"]}


def scan_departures(
    raw_routes: list[osrm.RawRoute],
    all_cps: list[list[Checkpoint]],
    route_series: list[list[weather.HourlySeries]],
    departure: datetime,
    load_lb: float,
    hours: int = DEPARTURE_SCAN_HOURS,
    extended: bool = False,
    route_alerts: list[list[list[dict]]] | None = None,
    durations: list[float] | None = None,
) -> dict:
    durations = durations or [r.duration_s for r in raw_routes]
    route_alerts = route_alerts or [None] * len(raw_routes)
    options = []
    for h in range(hours + 1):
        shift = timedelta(hours=h)
        candidates = []
        for idx, (raw, cps, series) in enumerate(zip(raw_routes, all_cps, route_series)):
            levels = _levels_at(cps, series, shift, load_lb, extended, route_alerts[idx])
            summary = _summarize(cps, levels, raw.distance_mi, durations[idx])
            candidates.append({"route_id": idx, "route": ROUTE_NAMES[idx], **summary})
        winner = min(candidates, key=rank_key)
        options.append({"offset_h": h, "departure": (departure + shift).isoformat(), **winner})
    return {"hours": options, "best": best_window(options)}


def clock(dt: datetime, tz: tzinfo) -> str:
    local = dt.astimezone(tz)
    hour = local.hour % 12 or 12
    return f"{local:%a} {hour}:{local:%M} {'AM' if local.hour < 12 else 'PM'}"


def risky_stretches(cps: list[Checkpoint], assessed: list, tz: tzinfo, limit: int = 3) -> list[dict]:
    runs: list[list[int]] = []
    for i, a in enumerate(assessed):
        if a.level >= Level.MODERATE:
            if runs and runs[-1][-1] == i - 1:
                runs[-1].append(i)
            else:
                runs.append([i])
    stretches = []
    for run in runs:
        worst_i = max(run, key=lambda i: assessed[i].level)
        mid = cps[run[len(run) // 2]]
        stretches.append(
            {
                "level": assessed[worst_i].level.label,
                "level_rank": int(assessed[worst_i].level),
                "from_mile": round(cps[run[0]].zone_start),
                "to_mile": round(cps[run[-1]].zone_end),
                "between": f"{clock(cps[run[0]].eta, tz)} and {clock(cps[run[-1]].eta, tz)}",
                "cause": "; ".join(assessed[worst_i].reasons),
                "lat": round(mid.lat, 4),
                "lon": round(mid.lon, 4),
            }
        )
    stretches.sort(key=lambda s: (-s["level_rank"], -(s["to_mile"] - s["from_mile"])))
    top = sorted(stretches[:limit], key=lambda s: s["from_mile"])
    for s in top:
        s.pop("level_rank")
    return top


def stop_line(stop: dict, tz: tzinfo) -> str:
    arrive = clock(datetime.fromisoformat(stop["arrive"]), tz)
    leave = clock(datetime.fromisoformat(stop["leave"]), tz)
    what = "Overnight rest" if stop["kind"] == "overnight" else "Rest"
    return f"{what} {_fmt_duration(stop['rest_min'] * 60)} near mile {round(stop['mile'])}, {arrive} to {leave}"


def alert_line(alert: dict, tz: tzinfo) -> str:
    miles = (
        f"mile {round(alert['from_mile'])}"
        if round(alert["from_mile"]) == round(alert["to_mile"])
        else f"miles {round(alert['from_mile'])} to {round(alert['to_mile'])}"
    )
    until = f", until {clock(datetime.fromisoformat(alert['ends']), tz)}" if alert.get("ends") else ""
    return f"{alert['event']} at {miles}{until}"


def route_alert_summary(checkpoints: list[dict]) -> list[dict]:
    found: dict[str, dict] = {}
    for cp in checkpoints:
        for a in cp.get("alerts", []):
            entry = found.get(a["id"])
            if entry is None:
                found[a["id"]] = {**a, "from_mile": cp["mile"], "to_mile": cp["mile"]}
            else:
                entry["to_mile"] = cp["mile"]
    return sorted(found.values(), key=lambda a: (-(a["level"] if a["level"] is not None else -1), a["from_mile"]))


def build_facts(
    labels: tuple[str, str],
    departure: datetime,
    load_lb: float,
    tz: tzinfo,
    routes: list[dict],
    route_stretches: list[list[dict]],
    best: dict,
    comparisons: list[dict],
    departures: dict,
    breaks: hos.BreakRules | None = None,
    rules: str = "brief",
    routing: dict | None = None,
    alerts_info: dict | None = None,
) -> dict:
    breaks = breaks or hos.PRESETS["none"]
    window = departures["best"]
    by_hour = [
        f"{clock(datetime.fromisoformat(h['departure']), tz)}: Route {h['route']}, worst {Level(h['max_level']).label}"
        for h in departures["hours"]
    ]
    return {
        "trip": {
            "from": labels[0],
            "to": labels[1],
            "planned_departure": clock(departure, tz),
            "load_lb": round(load_lb),
            "times_are_in": str(tz),
            "driving_rules": breaks.label,
            "risk_rules": RULE_LABELS[rules],
            "truck_routing": (routing or {}).get("note"),
            "weather_alerts": (alerts_info or {}).get("note"),
        },
        "recommended_route": best["name"],
        "why_recommended": [
            f"Over Route {c['route']}: {c['reason']}" + (f" ({c['best']} vs {c['other']})" if c["best"] else "")
            for c in comparisons
        ],
        "routes": [
            {
                "name": r["name"],
                "drive_time": _fmt_duration(r["drive_s"]),
                **({"door_to_door_time": _fmt_duration(r["duration_s"])} if r["stops"] else {}),
                "distance_mi": round(r["distance_mi"]),
                "arrives": clock(datetime.fromisoformat(r["arrival"]), tz),
                "miles_by_risk": {k: v for k, v in r["miles_by_level"].items() if v >= 0.5},
                "worst_risk": r["max_level_label"],
                "risky_stretches": stretches,
                **({"stops": [stop_line(st, tz) for st in r["stops"][:MAX_FACT_STOPS]]} if r["stops"] else {}),
                **({"official_alerts": [alert_line(a, tz) for a in r["alerts"]]} if r["alerts"] else {}),
            }
            for r, stretches in zip(routes, route_stretches)
        ],
        "departure_options": {
            "safest_window": (
                f"{clock(departure + timedelta(hours=window['start_h']), tz)} to "
                f"{clock(departure + timedelta(hours=window['end_h']), tz)}"
                if window
                else None
            ),
            "planned_departure_is_in_safest_window": bool(window and window["start_h"] == 0),
            "by_hour": by_hour,
        },
    }


def plan_trip(
    origin: LatLon,
    destination: LatLon,
    departure: datetime,
    load_lb: float,
    interval_mi: int,
    tz: tzinfo = timezone.utc,
    labels: tuple[str, str] = ("Origin", "Destination"),
    breaks: hos.BreakRules | None = None,
    rules: str = "brief",
    truck: ors.Truck | None = None,
) -> dict:
    breaks = breaks or hos.PRESETS["none"]
    extended = rules == "extended"
    routing = routes.find_routes(origin, destination, truck, want=3)
    raw_routes = routing.routes
    timelines = [route_timeline(r, breaks) for r in raw_routes]
    durations = [r.duration_s + tl.total_rest_s for r, tl in zip(raw_routes, timelines)]
    all_cps = [build_checkpoints(r, departure, interval_mi, tl) for r, tl in zip(raw_routes, timelines)]

    flat = [cp for cps in all_cps for cp in cps]
    window_end = max(cp.eta for cp in flat) + timedelta(hours=DEPARTURE_SCAN_HOURS)

    with ThreadPoolExecutor(max_workers=3) as pool:
        series_future = pool.submit(weather.fetch_hourly, [(cp.lat, cp.lon) for cp in flat], departure, window_end)
        heat_future = pool.submit(build_heatmap, [r.coords for r in raw_routes], departure, load_lb, extended)
        alerts_future = pool.submit(nws.for_routes, [[(cp.mile, cp.lat, cp.lon) for cp in cps] for cps in all_cps])
        series = series_future.result()
        heatmap = heat_future.result()
        route_alerts = alerts_future.result()

    route_series: list[list[weather.HourlySeries]] = []
    k = 0
    for cps in all_cps:
        route_series.append(series[k : k + len(cps)])
        k += len(cps)

    out_routes: list[dict] = []
    route_stretches: list[list[dict]] = []
    for idx, (raw, cps, rs) in enumerate(zip(raw_routes, all_cps, route_series)):
        checkpoints = []
        assessed = []
        for cp, s, cp_alerts in zip(cps, rs, route_alerts.per_route[idx]):
            wx, active, a = assess_at(cp, s, cp.eta, load_lb, extended, cp_alerts)
            assessed.append(a)
            checkpoints.append(
                {
                    "mile": round(cp.mile, 1),
                    "lat": round(cp.lat, 5),
                    "lon": round(cp.lon, 5),
                    "eta": cp.eta.isoformat(),
                    "bearing": None if cp.bearing is None else round(cp.bearing),
                    "weather": {k2: (round(v, 2) if isinstance(v, float) else v) for k2, v in wx.items()},
                    "alerts": [{key: al[key] for key in ("id", "event", "headline", "level", "ends")} for al in active],
                    **a.to_dict(),
                }
            )
        levels = [a.level for a in assessed]
        summary = _summarize(cps, levels, raw.distance_mi, durations[idx])
        stops = stop_views(raw, timelines[idx], departure)
        out_routes.append(
            {
                "id": idx,
                "name": ROUTE_NAMES[idx],
                "source": raw.source,
                "truck_checked": routing.truck_checked,
                "distance_mi": round(raw.distance_mi, 1),
                "duration_s": summary["duration_s"],
                "drive_s": round(raw.duration_s),
                "rest_s": round(timelines[idx].total_rest_s),
                "departure": departure.isoformat(),
                "arrival": (departure + timedelta(seconds=durations[idx])).isoformat(),
                "miles_by_level": summary["miles_by_level"],
                "avg_risk": summary["avg_risk"],
                "max_level": summary["max_level"],
                "max_level_label": Level(summary["max_level"]).label,
                "travelable": summary["max_level"] < Level.NO_TRAVEL,
                "checkpoints": checkpoints,
                "stops": stops,
                "alerts": route_alert_summary(checkpoints),
                "segments": _segments(raw, cps, levels),
                "path": [[round(a, 5), round(b, 5)] for a, b in simplify(raw.coords)],
            }
        )
        route_stretches.append(risky_stretches(cps, assessed, tz))

    ranked = sorted(out_routes, key=rank_key)
    for rank, r in enumerate(ranked, start=1):
        r["rank"] = rank
    best = ranked[0]
    comparisons = compare(best, ranked[1:])
    departures = scan_departures(
        raw_routes, all_cps, route_series, departure, load_lb,
        extended=extended, route_alerts=route_alerts.per_route, durations=durations,
    )

    return {
        "recommended_id": best["id"],
        "recommendation": explain(best, ranked[1:]),
        "comparisons": comparisons,
        "interval_mi": interval_mi,
        "load_lb": load_lb,
        "timezone": str(tz),
        "rules": rules,
        "breaks": breaks.to_dict(),
        "routing": routing.info(),
        "alerts": route_alerts.info(),
        "routes": out_routes,
        "departure_options": departures,
        "heatmap": heatmap,
        "facts": build_facts(
            labels, departure, load_lb, tz, out_routes, route_stretches, best, comparisons, departures,
            breaks=breaks, rules=rules, routing=routing.info(), alerts_info=route_alerts.info(),
        ),
    }
