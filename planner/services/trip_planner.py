"""Combines place lookup, routing, station search and fuel optimization into one trip plan."""

import logging
from dataclasses import dataclass

import numpy as np
from django.conf import settings
from django.db import DatabaseError

from ..exceptions import FuelDataGap, InvalidLocation, PlannerError
from ..models import Station
from .fuel_optimizer import find_unreachable_gap, plan_purchases
from .geo import decode_polyline, points_at_miles
from .places import STATE_CODES, Place, get_gazetteer
from .routing import get_route
from .stations import RouteStation, get_station_index

logger = logging.getLogger(__name__)

# How closely a gap in station data is sampled to name the states it crosses.
GAP_SAMPLE_COUNT = 40


@dataclass(frozen=True)
class FuelStop:
    """A station to stop at, with the amount to buy and what it costs."""

    location: RouteStation
    gallons: float
    cost: float


@dataclass(frozen=True)
class StartingFuel:
    """Fuel used from the tank the trip began with, priced at the station nearest the start."""

    gallons: float
    cost: float
    priced_at: Station
    station_distance_miles: float


@dataclass(frozen=True)
class TripPlan:
    """Everything the API reports about a trip."""

    start: Place
    finish: Place
    distance_miles: float
    duration_seconds: float
    points: np.ndarray
    starting_fuel: StartingFuel
    stops: list[FuelStop]

    @property
    def gallons_at_stops(self):
        """Fuel bought during the trip."""
        return sum(stop.gallons for stop in self.stops)

    @property
    def total_gallons(self):
        """Fuel used over the whole trip, including from the starting tank."""
        return self.distance_miles / settings.VEHICLE_MILES_PER_GALLON

    @property
    def cost_at_stops(self):
        """Dollars paid during the trip."""
        return round(sum(stop.cost for stop in self.stops), 2)

    @property
    def total_cost(self):
        """Dollars for all fuel used, including from the starting tank."""
        return round(self.starting_fuel.cost + self.cost_at_stops, 2)


def plan_trip(start_text, finish_text):
    """Plan the cheapest way to fuel a drive between two US locations."""
    gazetteer = get_gazetteer()
    start, finish = gazetteer.resolve(start_text), gazetteer.resolve(finish_text)
    if start.coordinates == finish.coordinates:
        raise InvalidLocation("Start and finish are the same place.")

    # Checked before routing, so a missing import does not waste an external call.
    index = get_station_index()
    route = get_route(start.coordinates, finish.coordinates)
    points = decode_polyline(route.polyline)

    nearby = index.along_route(points, route.distance_miles, settings.STATION_CORRIDOR_MILES)
    if gap := find_unreachable_gap(nearby, route.distance_miles, settings.VEHICLE_RANGE_MILES):
        raise _fuel_data_gap(gap, points, route.distance_miles, gazetteer, index)
    purchases = plan_purchases(
        nearby,
        route.distance_miles,
        settings.VEHICLE_RANGE_MILES,
        settings.VEHICLE_MILES_PER_GALLON,
        settings.FUEL_STOP_PENALTY,
    )

    # Costs are rounded to cents per line so that the lines add up exactly to the total.
    stops = [
        FuelStop(
            location=purchase.stop,
            gallons=purchase.gallons,
            cost=round(purchase.gallons * purchase.stop.price, 2),
        )
        for purchase in purchases
    ]

    trip_gallons = route.distance_miles / settings.VEHICLE_MILES_PER_GALLON
    starting_gallons = trip_gallons - sum(purchase.gallons for purchase in purchases)
    station, station_distance = index.nearest(start.coordinates)
    starting_fuel = StartingFuel(
        gallons=starting_gallons,
        cost=round(starting_gallons * float(station.price_per_gallon), 2),
        priced_at=station,
        station_distance_miles=station_distance,
    )
    return TripPlan(
        start=start,
        finish=finish,
        distance_miles=route.distance_miles,
        duration_seconds=route.duration_seconds,
        points=points,
        starting_fuel=starting_fuel,
        stops=stops,
    )


def _fuel_data_gap(gap, points, route_miles, gazetteer, index):
    """Build an error that shows the trip failed on missing price data, and where."""
    start_mile, end_mile = gap
    gap_points = points_at_miles(
        points, route_miles, np.linspace(start_mile, end_mile, GAP_SAMPLE_COUNT)
    )
    counts = index.count_by_state()
    stations_by_state = {
        state: counts[STATE_CODES[state.upper()]] for state in gazetteer.states_along(gap_points)
    }

    vehicle_range, corridor = settings.VEHICLE_RANGE_MILES, settings.STATION_CORRIDOR_MILES
    message = (
        "This trip cannot be planned because of a gap in the supplied fuel price list, not "
        f"because no route exists. The list has no US station within {corridor:.0f} miles of the "
        f"route between mile {start_mile:.0f} and mile {end_mile:.0f}. That is "
        f"{end_mile - start_mile:.0f} miles, and the vehicle can drive {vehicle_range:.0f} on a "
        "full tank."
    )
    if stations_by_state:
        coverage = ", ".join(f"{state} {count}" for state, count in stations_by_state.items())
        message += f" Stations listed in each state along the gap: {coverage}."
    return FuelDataGap(
        message,
        details={
            "gap_start_mile": round(start_mile, 1),
            "gap_end_mile": round(end_mile, 1),
            "vehicle_range_miles": vehicle_range,
            "search_distance_miles": corridor,
            "stations_listed_by_state": stations_by_state,
        },
    )


def warm_up():
    """Load the in-memory data at startup so that the first request is as fast as the rest."""
    get_gazetteer()
    try:
        get_station_index()
    except (DatabaseError, PlannerError) as exc:
        # Not fatal: requests report the problem, and work once the data has been imported.
        logger.warning("Fuel stations are not available yet: %s", exc)
