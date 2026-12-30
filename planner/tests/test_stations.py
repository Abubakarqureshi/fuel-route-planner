import numpy as np
from django.test import SimpleTestCase

from planner.exceptions import StationsNotLoaded
from planner.services.geo import Coordinates, haversine_miles
from planner.services.stations import StationIndex

from .factories import build_station


class StationIndexTests(SimpleTestCase):
    def test_finds_stations_in_driving_order_between_distant_route_points(self):
        # Only the two ends are given, so stations are found only if the line is sampled.
        points = np.array([[35.0, -100.0], [39.0, -100.0]])
        length = float(haversine_miles(35.0, -100.0, 39.0, -100.0))
        index = StationIndex(
            [
                build_station(1, latitude=38.0),
                build_station(2, latitude=36.0),
                build_station(3, latitude=37.0, longitude=-99.0),  # About 55 miles away
            ]
        )

        found = index.along_route(points, length, corridor_miles=10)

        self.assertEqual([s.station.opis_id for s in found], [2, 1])
        self.assertAlmostEqual(found[0].route_mile, length / 4, delta=1)
        self.assertAlmostEqual(found[1].route_mile, length * 3 / 4, delta=1)

    def test_corridor_is_measured_in_miles(self):
        points = np.array([[40.0, -101.0], [40.0, -99.0]])
        length = float(haversine_miles(40.0, -101.0, 40.0, -99.0))
        index = StationIndex([build_station(latitude=40.1)])  # About 6.9 miles away

        self.assertEqual(index.along_route(points, length, corridor_miles=6), [])
        [found] = index.along_route(points, length, corridor_miles=8)
        self.assertAlmostEqual(found.miles_from_route, 6.9, delta=0.1)

    def test_positions_use_the_routers_distance(self):
        points = np.array([[35.0, -100.0], [37.0, -100.0]])
        index = StationIndex([build_station(latitude=36.0)])
        [found] = index.along_route(points, 200.0, corridor_miles=10)
        self.assertAlmostEqual(found.route_mile, 100, delta=1)

    def test_nearest_prefers_the_cheapest_at_the_same_place(self):
        index = StationIndex(
            [build_station(1, price=4), build_station(2, price=3), build_station(3, 1, latitude=45)]
        )
        station, miles = index.nearest(Coordinates(40.0, -100.0))
        self.assertEqual(station.opis_id, 2)
        self.assertEqual(miles, 0)

    def test_requires_stations(self):
        with self.assertRaises(StationsNotLoaded):
            StationIndex([])
