import json
import logging
from datetime import datetime, timedelta, timezone

from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .services import geocode as geocode_service
from .services.osrm import RoutingError
from .services.planner import ALLOWED_INTERVALS, plan_trip
from .services.weather import WeatherError

log = logging.getLogger(__name__)

MAX_LOAD_LB = 200_000
FORECAST_HORIZON = timedelta(days=13)
MAX_PAST = timedelta(hours=24)


class ValidationError(Exception):
    pass


def _error(message: str, status: int) -> JsonResponse:
    return JsonResponse({"error": message}, status=status)


@require_GET
def health(_request: HttpRequest) -> JsonResponse:
    return JsonResponse({"status": "ok"})


@require_GET
def geocode(request: HttpRequest) -> JsonResponse:
    try:
        return JsonResponse({"results": geocode_service.search(request.GET.get("q", ""))})
    except geocode_service.GeocodeError as exc:
        return _error(str(exc), 502)


def _point(value, name: str) -> tuple[float, float]:
    try:
        lat, lon = float(value["lat"]), float(value["lon"])
    except (TypeError, KeyError, ValueError):
        raise ValidationError(f"{name} must be an object with numeric lat and lon")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValidationError(f"{name} coordinates are out of range")
    return lat, lon


def parse_plan_request(body: dict) -> dict:
    origin = _point(body.get("origin"), "origin")
    destination = _point(body.get("destination"), "destination")
    if origin == destination:
        raise ValidationError("origin and destination must differ")

    raw_dep = body.get("departure")
    try:
        departure = datetime.fromisoformat(str(raw_dep).replace("Z", "+00:00"))
    except ValueError:
        raise ValidationError("departure must be an ISO 8601 datetime")
    if departure.tzinfo is None:
        raise ValidationError("departure must include a timezone offset")
    departure = departure.astimezone(timezone.utc)
    now = datetime.now(timezone.utc)
    if departure < now - MAX_PAST or departure > now + FORECAST_HORIZON:
        raise ValidationError("departure must be between 24 hours ago and 13 days from now (forecast range)")

    try:
        load_lb = float(body.get("load_lb"))
    except (TypeError, ValueError):
        raise ValidationError("load_lb must be a number")
    if not (0 <= load_lb <= MAX_LOAD_LB):
        raise ValidationError(f"load_lb must be between 0 and {MAX_LOAD_LB:,}")

    try:
        interval = int(body.get("interval_mi", 25))
    except (TypeError, ValueError):
        interval = -1
    if interval not in ALLOWED_INTERVALS:
        raise ValidationError(f"interval_mi must be one of {ALLOWED_INTERVALS}")

    return {"origin": origin, "destination": destination, "departure": departure, "load_lb": load_lb, "interval_mi": interval}


@csrf_exempt
@require_POST
def plan(request: HttpRequest) -> JsonResponse:
    try:
        body = json.loads(request.body or b"{}")
        args = parse_plan_request(body)
    except json.JSONDecodeError:
        return _error("Request body must be JSON", 400)
    except ValidationError as exc:
        return _error(str(exc), 400)

    try:
        result = plan_trip(**args)
    except RoutingError as exc:
        return _error(str(exc), 422 if "No route" in str(exc) else 502)
    except WeatherError as exc:
        return _error(str(exc), 502)
    except Exception:
        log.exception("plan failed")
        return _error("Unexpected server error", 500)

    result["origin"] = body["origin"]
    result["destination"] = body["destination"]
    return JsonResponse(result)
