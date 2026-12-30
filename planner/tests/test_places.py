from django.test import SimpleTestCase

from planner.exceptions import InvalidLocation
from planner.services.geo import haversine_miles
from planner.services.places import get_gazetteer


class GazetteerTests(SimpleTestCase):
    """Runs against the bundled datasets, since their coverage is what matters."""

    def setUp(self):
        self.gazetteer = get_gazetteer()

    def assertNear(self, place, latitude, longitude, miles=10):
        distance = haversine_miles(*place.coordinates, latitude, longitude)
        self.assertLess(distance, miles)

    def test_accepted_city_formats(self):
        for text in (
            "Chicago, IL",
            "chicago,il",
            "  Chicago ,  Illinois ",
            "Chicago, IL, USA",
            "Chicago, IL, United States",
        ):
            with self.subTest(text=text):
                self.assertNear(self.gazetteer.resolve(text), 41.88, -87.63)

    def test_abbreviated_names_match_full_names(self):
        self.assertEqual(
            self.gazetteer.resolve("St. Louis, MO").coordinates,
            self.gazetteer.resolve("Saint Louis, MO").coordinates,
        )

    def test_new_york_city_variants(self):
        new_york = self.gazetteer.resolve("New York, NY")
        for text in (
            "New York City, NY",
            "new york city, new york",
            "City of New York, NY",
            "NYC, NY",
            "NYC",
            "New York City",
            "New York City, N.Y., USA",
        ):
            with self.subTest(text=text):
                place = self.gazetteer.resolve(text)
                self.assertEqual(place.coordinates, new_york.coordinates)
                self.assertEqual(place.label.upper(), "NEW YORK, NY")

    def test_city_variants_work_for_other_cities(self):
        chicago = self.gazetteer.resolve("Chicago, IL")
        self.assertEqual(self.gazetteer.resolve("City of Chicago, IL"), chicago)
        self.assertEqual(self.gazetteer.resolve("Chicago City, IL"), chicago)

    def test_names_that_really_end_in_city_are_kept(self):
        self.assertEqual(self.gazetteer.resolve("Kansas City, MO").label, "Kansas City, MO")
        self.assertNear(self.gazetteer.resolve("Oklahoma City, OK"), 35.47, -97.52)

    def test_zip_codes(self):
        self.assertNear(self.gazetteer.resolve("10001"), 40.75, -73.99)
        self.assertNear(self.gazetteer.resolve("10001-1234"), 40.75, -73.99)

    def test_coordinates(self):
        place = self.gazetteer.resolve("39.7392, -104.9903")
        self.assertEqual(place.coordinates, (39.7392, -104.9903))

    def test_coordinates_in_alaska_and_hawaii_are_in_the_usa(self):
        self.assertTrue(self.gazetteer.contains(61.2181, -149.9003))
        self.assertTrue(self.gazetteer.contains(21.3069, -157.8583))

    def test_states_along_a_route_skip_foreign_points(self):
        points = [(32.72, -117.16), (38.58, -121.49), (45.5, -122.6), (49.9, -119.5)]
        self.assertEqual(self.gazetteer.states_along(points), ["California", "Oregon"])

    def test_rejects_unusable_input(self):
        cases = {
            "unknown city": "Nowhereville, TX",
            "missing state": "Chicago",
            "nickname in another state": "NYC, CA",
            "only an affix": "City, IL",
            "missing city": ", IL",
            "Canadian province": "Toronto, ON",
            "unknown ZIP": "00000",
            "Toronto": "43.6532,-79.3832",
            "Tijuana, just over the border": "32.5149,-117.0382",
            "Atlantic Ocean": "35.0,-60.0",
            "out of range": "999,999",
            "San Juan, a territory": "18.4,-66.06",
        }
        for name, text in cases.items():
            with self.subTest(name), self.assertRaises(InvalidLocation):
                self.gazetteer.resolve(text)
