"""Client for the OSRM routing API."""

import logging
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache

from ..exceptions import NoRouteFound, RoutingTimeout, RoutingUnavailable
from .geo import METERS_PER_MILE

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_SECONDS = 5
NO_ROUTE_CODES = {"NoRoute", "NoSegment"}

# Reusing connections avoids a TLS handshake on every request.
_session = requests.Session()
_session.headers["User-Agent"] = "fuel-route-planner/1.0"


@dataclass(frozen=True)
class Route:
    """A driving route. `polyline` is encoded, which keeps cache entries small."""

    distance_miles: float
    duration_seconds: float
    polyline: str


def get_route(start, finish):
    """Return the driving route between two Coordinates, making at most one external call."""
    # OSRM takes longitude first. Five decimals is about one metre.
    waypoints = ";".join(f"{p.longitude:.5f},{p.latitude:.5f}" for p in (start, finish))
    cache_key = f"route:v1:{waypoints}"

    route = cache.get(cache_key)
    if route is None:
        route = _fetch_route(waypoints)
        cache.set(cache_key, route, settings.ROUTE_CACHE_SECONDS)
    return route


def _fetch_route(waypoints):
    url = f"{settings.OSRM_BASE_URL.rstrip('/')}/route/v1/driving/{waypoints}"
    try:
        response = _session.get(
            url,
            params={"overview": "full", "geometries": "polyline"},
            timeout=(CONNECT_TIMEOUT_SECONDS, settings.OSRM_TIMEOUT_SECONDS),
        )
        payload = response.json()
    except requests.Timeout as exc:
        logger.warning("Routing request timed out: %s", exc)
        raise RoutingTimeout("The routing service took too long to respond.") from exc
    except requests.RequestException as exc:  # Includes responses that are not valid JSON
        logger.warning("Routing request failed: %s", exc)
        raise RoutingUnavailable("The routing service could not be reached.") from exc

    code = payload.get("code") if isinstance(payload, dict) else None
    if code in NO_ROUTE_CODES:
        raise NoRouteFound("There is no driving route between these locations.")
    if not response.ok or code != "Ok":
        logger.warning("Routing service returned HTTP %s, code %s", response.status_code, code)
        raise RoutingUnavailable("The routing service returned an error. Try again shortly.")

    try:
        best = payload["routes"][0]
        return Route(
            distance_miles=best["distance"] / METERS_PER_MILE,
            duration_seconds=best["duration"],
            polyline=best["geometry"],
        )
    except (KeyError, IndexError, TypeError) as exc:
        logger.warning("Routing service returned an unexpected body: %r", exc)
        raise RoutingUnavailable("The routing service returned an unexpected response.") from exc
