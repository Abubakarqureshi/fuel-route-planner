from django.test import SimpleTestCase

from planner.services.geo import (
    chord_to_miles,
    decode_polyline,
    haversine_miles,
    miles_to_chord,
)


class GeoTests(SimpleTestCase):
    def test_haversine_matches_known_distance(self):
        new_york_to_los_angeles = haversine_miles(40.7128, -74.0060, 34.0522, -118.2437)
        self.assertAlmostEqual(new_york_to_los_angeles, 2446, delta=2)

    def test_chord_conversion_round_trips(self):
        self.assertAlmostEqual(chord_to_miles(miles_to_chord(10)), 10)

    def test_decodes_the_example_from_the_format_specification(self):
        points = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
        self.assertEqual(points.tolist(), [[38.5, -120.2], [40.7, -120.95], [43.252, -126.453]])
