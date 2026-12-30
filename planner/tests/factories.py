"""Shared builders for test data."""

from planner.models import Station
from planner.services.stations import RouteStation


def build_station(opis_id=1, price="3.00", latitude=40.0, longitude=-100.0, **overrides):
    """Return an unsaved Station."""
    fields = {
        "name": f"STATION {opis_id}",
        "address": "I-80, EXIT 1",
        "city": "Testville",
        "state": "NE",
        **overrides,
    }
    return Station(
        opis_id=opis_id,
        price_per_gallon=price,
        latitude=latitude,
        longitude=longitude,
        **fields,
    )


def build_stop(route_mile, price):
    return RouteStation(build_station(price=price), route_mile, miles_from_route=0.0)


def encode_polyline(points, precision=5):
    """Inverse of `decode_polyline`, for (latitude, longitude) pairs."""
    encoded = []
    previous = (0, 0)
    for point in points:
        scaled = tuple(round(value * 10**precision) for value in point)
        for value, before in zip(scaled, previous, strict=True):
            delta = value - before
            remaining = ~(delta << 1) if delta < 0 else delta << 1
            while remaining >= 0x20:
                encoded.append(chr((0x20 | (remaining & 0x1F)) + 63))
                remaining >>= 5
            encoded.append(chr(remaining + 63))
        previous = scaled
    return "".join(encoded)
