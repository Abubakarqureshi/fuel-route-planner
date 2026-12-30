from django.conf import settings
from rest_framework import serializers

FUEL_COST_NOTE = (
    "total = starting_tank + purchased_at_stops. The trip starts with a full tank, so "
    "starting_tank is the value of the fuel used from it, at the price of the station nearest "
    "the start. purchased_at_stops is what is paid during the trip."
)


class TripRequestSerializer(serializers.Serializer):
    """Validates presence and size. Whether a place exists is decided by the gazetteer."""

    start = serializers.CharField(max_length=100)
    finish = serializers.CharField(max_length=100)


def serialize_trip(plan):
    """Build the public representation of a TripPlan."""
    return {
        "start": _serialize_place(plan.start),
        "finish": _serialize_place(plan.finish),
        "distance_miles": round(plan.distance_miles, 1),
        "duration_hours": round(plan.duration_seconds / 3600, 1),
        # Costs and gallons share the same keys, so each cost can be matched to its fuel.
        "fuel_cost": {
            "starting_tank": plan.starting_fuel.cost,
            "purchased_at_stops": plan.cost_at_stops,
            "total": plan.total_cost,
            "note": FUEL_COST_NOTE,
        },
        "fuel_gallons": {
            "starting_tank": round(plan.starting_fuel.gallons, 2),
            "purchased_at_stops": round(plan.gallons_at_stops, 2),
            "total": round(plan.total_gallons, 2),
        },
        "starting_tank_priced_at": {
            **_serialize_station(plan.starting_fuel.priced_at),
            "miles_from_start": round(plan.starting_fuel.station_distance_miles, 1),
        },
        "fuel_stops": [_serialize_stop(stop) for stop in plan.stops],
        "assumptions": {
            "vehicle_range_miles": settings.VEHICLE_RANGE_MILES,
            "miles_per_gallon": settings.VEHICLE_MILES_PER_GALLON,
            "fuel_stop_penalty": settings.FUEL_STOP_PENALTY,
        },
        "route": {
            "type": "LineString",
            # GeoJSON puts longitude first.
            "coordinates": plan.points[:, ::-1].tolist(),
        },
    }


def _serialize_place(place):
    return {
        "name": place.label,
        "latitude": place.coordinates.latitude,
        "longitude": place.coordinates.longitude,
    }


def _serialize_station(station):
    return {
        "opis_id": station.opis_id,
        "name": station.name,
        "address": station.address,
        "city": station.city,
        "state": station.state,
        "price_per_gallon": round(float(station.price_per_gallon), 3),
    }


def _serialize_stop(stop):
    station = stop.location.station
    return {
        **_serialize_station(station),
        "latitude": station.latitude,
        "longitude": station.longitude,
        "route_mile": round(stop.location.route_mile, 1),
        "miles_from_route": round(stop.location.miles_from_route, 1),
        "gallons": round(stop.gallons, 2),
        "cost": stop.cost,
    }
