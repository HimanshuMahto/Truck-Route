import json
import logging
import random
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.core.cache import cache
from django.db import DatabaseError
from django.http import HttpRequest, JsonResponse
from django.utils import timezone as dj_timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .models import Trip
from .services import briefing as briefing_service
from .services import geocode as geocode_service
from .services.osrm import RoutingError
from .services.planner import ALLOWED_INTERVALS, plan_trip
from .services.weather import WeatherError

log = logging.getLogger(__name__)

MAX_LOAD_LB = 200_000
FORECAST_HORIZON = timedelta(days=13)
MAX_PAST = timedelta(hours=24)
MAX_LABEL = 200
TRIPS_UNAVAILABLE = "Saved trips are unavailable right now"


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

    tz_name = str(body.get("timezone") or "UTC")
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValidationError("timezone must be an IANA time zone such as America/Denver")

    return {
        "origin": origin,
        "destination": destination,
        "departure": departure,
        "load_lb": load_lb,
        "interval_mi": interval,
        "tz": tz,
        "labels": (_label(body.get("origin"), "Origin"), _label(body.get("destination"), "Destination")),
    }


def _label(value, default: str) -> str:
    label = value.get("label") if isinstance(value, dict) else None
    return str(label)[:MAX_LABEL] if label else default


def _client_ip(request: HttpRequest) -> str:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR", "")


def _cleanup_unsaved() -> None:
    if random.random() < 0.1:
        cutoff = dj_timezone.now() - timedelta(hours=settings.UNSAVED_TRIP_TTL_HOURS)
        Trip.objects.filter(saved=False, created_at__lt=cutoff).delete()


def _store_trip(body: dict, args: dict, result: dict, facts: dict) -> str | None:
    request_data = {
        "origin": body["origin"],
        "destination": body["destination"],
        "departure": args["departure"].isoformat(),
        "load_lb": args["load_lb"],
        "interval_mi": args["interval_mi"],
        "timezone": str(args["tz"]),
    }
    try:
        trip = Trip.objects.create(request=request_data, result=result, facts=facts)
        _cleanup_unsaved()
    except DatabaseError:
        log.exception("could not store trip")
        return None
    return trip.slug


def _get_trip(slug: str) -> Trip | None:
    return Trip.objects.filter(slug=slug).first()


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

    facts = result.pop("facts")
    result["origin"] = body["origin"]
    result["destination"] = body["destination"]
    result["trip_id"] = _store_trip(body, args, result, facts)
    result["briefing_enabled"] = briefing_service.enabled() and result["trip_id"] is not None
    return JsonResponse(result)


@csrf_exempt
@require_POST
def trip_briefing(request: HttpRequest, slug: str) -> JsonResponse:
    try:
        trip = _get_trip(slug)
    except DatabaseError:
        return _error(TRIPS_UNAVAILABLE, 503)
    if trip is None:
        return _error("Trip not found", 404)
    if trip.briefing:
        return JsonResponse({"briefing": trip.briefing, "model": trip.briefing_model})
    if not briefing_service.enabled():
        return JsonResponse({"error": "AI briefings are not set up on this server", "retryable": False}, status=503)

    rate_key = f"brief-rate:{_client_ip(request)}"
    cache.add(rate_key, 0, 3600)
    if cache.incr(rate_key) > settings.BRIEFINGS_PER_IP_PER_HOUR:
        return JsonResponse({"error": "Too many briefings requested. Try again later.", "retryable": False}, status=429)

    try:
        text, model = briefing_service.generate(trip.facts)
    except briefing_service.BriefingNotConfigured as exc:
        return JsonResponse({"error": str(exc), "retryable": False}, status=503)
    except briefing_service.BriefingUnavailable as exc:
        return JsonResponse({"error": str(exc), "retryable": True}, status=503)

    try:
        Trip.objects.filter(pk=trip.pk).update(briefing=text, briefing_model=model)
    except DatabaseError:
        log.exception("could not store briefing")
    return JsonResponse({"briefing": text, "model": model})


@csrf_exempt
@require_POST
def trip_save(request: HttpRequest, slug: str) -> JsonResponse:
    try:
        trip = _get_trip(slug)
        if trip is None:
            return _error("Trip not found", 404)
        if not trip.saved:
            trip.saved = True
            trip.saved_at = dj_timezone.now()
            trip.save(update_fields=["saved", "saved_at"])
    except DatabaseError:
        return _error(TRIPS_UNAVAILABLE, 503)
    return JsonResponse({"trip_id": trip.slug, "saved_at": trip.saved_at.isoformat()})


@require_GET
def trip_detail(request: HttpRequest, slug: str) -> JsonResponse:
    try:
        trip = Trip.objects.filter(slug=slug, saved=True).first()
    except DatabaseError:
        return _error(TRIPS_UNAVAILABLE, 503)
    if trip is None:
        return _error("This saved trip doesn't exist or was never saved", 404)
    result = dict(trip.result)
    result["trip_id"] = trip.slug
    result["briefing_enabled"] = briefing_service.enabled()
    return JsonResponse(
        {
            "trip_id": trip.slug,
            "created_at": trip.created_at.isoformat(),
            "saved_at": trip.saved_at.isoformat() if trip.saved_at else None,
            "request": trip.request,
            "result": result,
            "briefing": trip.briefing or None,
        }
    )
