"""Geographic helpers. Coordinates are (latitude, longitude) in degrees; distances are miles."""

from typing import NamedTuple

import numpy as np

EARTH_RADIUS_MILES = 3958.7613
METERS_PER_MILE = 1609.344


class Coordinates(NamedTuple):
    """A point in degrees."""

    latitude: float
    longitude: float


def haversine_miles(lat1, lng1, lat2, lng2):
    """Great-circle distance. Accepts scalars or NumPy arrays."""
    lat1, lng1, lat2, lng2 = map(np.radians, (lat1, lng1, lat2, lng2))
    a = (
        np.sin((lat2 - lat1) / 2) ** 2
        + np.cos(lat1) * np.cos(lat2) * np.sin((lng2 - lng1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def to_unit_vectors(latitudes, longitudes):
    """Project onto the unit sphere so that a Euclidean KD-tree gives correct neighbours."""
    lat, lng = np.radians(latitudes), np.radians(longitudes)
    return np.column_stack((np.cos(lat) * np.cos(lng), np.cos(lat) * np.sin(lng), np.sin(lat)))


def miles_to_chord(miles):
    """Straight-line distance between unit vectors that are `miles` apart on the ground."""
    return 2 * np.sin(miles / (2 * EARTH_RADIUS_MILES))


def chord_to_miles(chord):
    """Inverse of `miles_to_chord`."""
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.clip(chord / 2, 0, 1))


def points_at_miles(points, route_miles, miles):
    """Return the (n, 2) route coordinates at each distance in `miles` from the start.

    Distances are scaled to the router's own `route_miles`, because summing the straight segments
    between `points` comes out slightly different.
    """
    latitudes, longitudes = points.T
    segments = haversine_miles(latitudes[:-1], longitudes[:-1], latitudes[1:], longitudes[1:])
    cumulative = np.concatenate(([0.0], np.cumsum(segments)))
    if cumulative[-1] > 0:
        cumulative *= route_miles / cumulative[-1]
    return np.column_stack(
        (np.interp(miles, cumulative, latitudes), np.interp(miles, cumulative, longitudes))
    )


def decode_polyline(encoded, precision=5):
    """Decode a Google-format polyline into an (n, 2) array of latitude, longitude.

    Each number is a delta from the previous point, zigzag-encoded and split into 5-bit chunks,
    least significant first. Bit 0x20 marks that more chunks follow.
    """
    deltas = []
    value = shift = 0
    for byte in encoded.encode("ascii"):
        chunk = byte - 63
        value |= (chunk & 0x1F) << shift
        if chunk & 0x20:
            shift += 5
        else:
            deltas.append(~(value >> 1) if value & 1 else value >> 1)
            value = shift = 0
    return np.cumsum(np.array(deltas, dtype=np.int64).reshape(-1, 2), axis=0) / 10**precision
