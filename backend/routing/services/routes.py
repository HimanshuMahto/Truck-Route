from __future__ import annotations

import logging
from dataclasses import dataclass

from . import ors, osrm
from .geo import LatLon

log = logging.getLogger(__name__)

NOT_SET_UP = "Truck routing isn't set up on this server, so these routes are not checked for truck restrictions."
UNAVAILABLE = "Truck routing is unavailable right now, so these routes are not checked for truck restrictions."
NO_TRUCK_ROUTE = (
    "No route was found that this truck is allowed to take. These are ordinary road routes and are "
    "not checked for truck restrictions; check height, weight and truck bans before driving."
)
MAPPED_ONLY = "Checked against truck restrictions mapped in OpenStreetMap only. City truck entry hours are not included."


@dataclass
class RoutingResult:
    routes: list[osrm.RawRoute]
    truck_checked: bool
    note: str
    truck: ors.Truck | None = None

    def info(self) -> dict:
        return {
            "engine": "openrouteservice" if self.truck_checked else "osrm",
            "truck_checked": self.truck_checked,
            "note": self.note,
            "truck": self.truck.to_dict() if self.truck and self.truck_checked else None,
        }


def find_routes(origin: LatLon, destination: LatLon, truck: ors.Truck | None, want: int = 3) -> RoutingResult:
    if not ors.enabled():
        return RoutingResult(osrm.get_routes(origin, destination, want=want), False, NOT_SET_UP)
    try:
        found = ors.get_routes(origin, destination, truck, want=want)
        return RoutingResult(found, True, MAPPED_ONLY, truck)
    except ors.NoTruckRoute as exc:
        log.info("no truck route: %s", exc)
        note = NO_TRUCK_ROUTE
    except ors.OrsUnavailable as exc:
        log.warning("truck routing unavailable: %s", exc)
        note = UNAVAILABLE
    return RoutingResult(osrm.get_routes(origin, destination, want=want), False, note)
