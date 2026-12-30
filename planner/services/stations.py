"""Finds fuel stations close to a route."""

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from scipy.spatial import KDTree

from ..exceptions import StationsNotLoaded
from ..models import Station
from .geo import (
    chord_to_miles,
    haversine_miles,
    miles_to_chord,
    points_at_miles,
    to_unit_vectors,
)

SAMPLE_SPACING_MILES = 1.0


@dataclass(frozen=True)
class RouteStation:
    """A station placed at the point of the route it is closest to."""

    station: Station
    route_mile: float
    miles_from_route: float

    @property
    def price(self):
        """Dollars per gallon, as a float for use in calculations."""
        return float(self.station.price_per_gallon)


class StationIndex:
    """All stations, held in memory because they only change when prices are re-imported."""

    def __init__(self, stations):
        self._stations = list(stations)
        if not self._stations:
            raise StationsNotLoaded(
                "No fuel prices are loaded. Run 'python manage.py import_stations'."
            )
        self._latitudes = np.array([s.latitude for s in self._stations])
        self._longitudes = np.array([s.longitude for s in self._stations])
        self._vectors = to_unit_vectors(self._latitudes, self._longitudes)

    def count_by_state(self):
        """Return the number of stations for each two-letter state code."""
        return Counter(station.state for station in self._stations)

    def along_route(self, points, route_miles, corridor_miles):
        """Return stations within `corridor_miles` of the route, in driving order.

        `points` is the decoded route and `route_miles` is its length.
        """
        # Route points are dense in towns and sparse on straight highways. Even spacing means no
        # station is missed between two distant points, and keeps the tree small.
        sample_count = max(2, int(np.ceil(route_miles / SAMPLE_SPACING_MILES)) + 1)
        sample_miles = np.linspace(0.0, route_miles, sample_count)
        samples = points_at_miles(points, route_miles, sample_miles)
        tree = KDTree(to_unit_vectors(*samples.T))

        chords, nearest = tree.query(
            self._vectors, distance_upper_bound=miles_to_chord(corridor_miles)
        )
        found = [
            RouteStation(
                station=self._stations[i],
                route_mile=float(sample_miles[nearest[i]]),
                miles_from_route=float(chord_to_miles(chords[i])),
            )
            for i in np.flatnonzero(np.isfinite(chords))
        ]
        return sorted(found, key=lambda s: (s.route_mile, s.price))

    def nearest(self, coordinates):
        """Return (station, miles) for the closest station, the cheapest if several tie."""
        distances = haversine_miles(*coordinates, self._latitudes, self._longitudes)
        closest = distances.min()
        tied = (self._stations[i] for i in np.flatnonzero(distances == closest))
        return min(tied, key=lambda s: s.price_per_gallon), float(closest)


@lru_cache(maxsize=1)
def get_station_index():
    """Load the index once per process. A failed load is not cached, so it is retried."""
    return StationIndex(Station.objects.all())
