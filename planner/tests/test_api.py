from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings

from planner.exceptions import NoRouteFound, RoutingTimeout, RoutingUnavailable
from planner.models import Station
from planner.services.routing import Route
from planner.services.stations import get_station_index

from .factories import build_station, encode_polyline

LOCAL_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
# A straight, made-up road from Denver heading east.
ROAD = encode_polyline([(39.74, -104.99), (39.74, -90.0)])
TRIP = {"start": "Denver, CO", "finish": "Springfield, IL"}


@override_settings(CACHES=LOCAL_CACHE)
class RouteApiTests(TestCase):
    def setUp(self):
        cache.clear()
        get_station_index.cache_clear()
        self.addCleanup(get_station_index.cache_clear)
        build_station(1, "4.00", 39.74, -104.99, name="<b>Start & Go</b>").save()
        build_station(2, "3.00", 39.74, -97.5, name="</script><b>Halfway</b>").save()

        patcher = patch(
            "planner.services.trip_planner.get_route", return_value=Route(800.0, 43200, ROAD)
        )
        self.get_route = patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, data, path="/api/route/"):
        return self.client.post(path, data, content_type="application/json")

    def test_returns_route_stops_and_cost(self):
        response = self.post(TRIP)
        self.assertEqual(response.status_code, 200)
        body = response.json()

        self.assertEqual(body["distance_miles"], 800)
        self.assertEqual(body["duration_hours"], 12)
        self.assertEqual(body["route"]["coordinates"], [[-104.99, 39.74], [-90.0, 39.74]])
        # 800 miles is 80 gallons: 50 already in the tank at $4 and 30 bought at $3.
        gallons, cost = body["fuel_gallons"], body["fuel_cost"]
        self.assertEqual(gallons, {"starting_tank": 50, "purchased_at_stops": 30, "total": 80})
        self.assertIn("full tank", cost.pop("note"))
        self.assertEqual(cost, {"starting_tank": 200, "purchased_at_stops": 90, "total": 290})
        self.assertEqual(body["starting_tank_priced_at"]["opis_id"], 1)
        [stop] = body["fuel_stops"]
        self.assertEqual((stop["opis_id"], stop["gallons"], stop["cost"]), (2, 30, 90))
        self.get_route.assert_called_once()

    def test_trailing_slash_is_optional(self):
        with_slash, without_slash = self.post(TRIP), self.post(TRIP, path="/api/route")
        self.assertEqual(with_slash.status_code, 200)
        self.assertEqual(without_slash.status_code, 200)
        self.assertEqual(with_slash.json(), without_slash.json())

        for path in ("/api/route/map/", "/api/route/map"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path, TRIP).status_code, 200)

    def test_new_york_city_is_accepted(self):
        response = self.post({"start": "New York City, NY", "finish": "Denver, CO"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["start"]["name"], "New York, NY")

    def test_short_trip_is_still_charged_for_fuel_used(self):
        self.get_route.return_value = Route(100.0, 5400, ROAD)
        body = self.post(TRIP).json()
        self.assertEqual(body["fuel_stops"], [])
        self.assertEqual(body["fuel_cost"]["total"], 40)

    def test_penalty_setting_reduces_stops_and_is_not_charged(self):
        # One cent cheaper than the halfway station, but too early to finish the trip from.
        build_station(3, "2.99", 39.74, -98.44).save()
        self.get_route.return_value = Route(990.0, 54000, ROAD)

        with override_settings(FUEL_STOP_PENALTY=0):
            cheapest = self.post(TRIP).json()
        with override_settings(FUEL_STOP_PENALTY=1):
            fewer_stops = self.post(TRIP).json()

        self.assertEqual([s["opis_id"] for s in cheapest["fuel_stops"]], [3, 2])
        self.assertEqual([s["opis_id"] for s in fewer_stops["fuel_stops"]], [2])
        # 49 gallons at $3, with no penalty added.
        self.assertEqual(fewer_stops["fuel_cost"]["purchased_at_stops"], 147)
        extra = fewer_stops["fuel_cost"]["total"] - cheapest["fuel_cost"]["total"]
        self.assertGreater(extra, 0)
        self.assertLess(extra, 1)

    def test_map_url_shows_the_same_trip_with_data_escaped(self):
        response = self.client.get(self.post(TRIP).json()["map_url"])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Referrer-Policy"], "strict-origin-when-cross-origin")
        self.assertContains(response, "$290.00")
        self.assertNotContains(response, "<b>Halfway")

    def test_map_errors_are_readable_pages(self):
        response = self.client.get("/api/route/map/", {**TRIP, "start": "<i>Oz</i>, KS"})
        self.assertContains(response, "No city named", status_code=400)
        self.assertNotContains(response, "<i>Oz", status_code=400)
        response = self.client.get("/api/route/map/")
        self.assertContains(response, "This field is required.", status_code=400)

    def test_invalid_requests(self):
        cases = (
            ({}, "invalid_request"),
            ({"start": "Denver, CO"}, "invalid_request"),
            ({**TRIP, "finish": "  "}, "invalid_request"),
            ({**TRIP, "finish": "x" * 101}, "invalid_request"),
            ({**TRIP, "finish": "Toronto, ON"}, "invalid_location"),
            ({**TRIP, "finish": "denver, colorado"}, "invalid_location"),
            ("not json", "parse_error"),
            ([], "invalid_request"),
        )
        for data, code in cases:
            with self.subTest(data=data):
                response = self.post(data)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"]["code"], code)
        self.get_route.assert_not_called()

    def test_wrong_method(self):
        response = self.client.get("/api/route/")
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.json()["error"]["code"], "method_not_allowed")

    def test_planner_errors_have_matching_statuses(self):
        cases = ((NoRouteFound, 422), (RoutingUnavailable, 502), (RoutingTimeout, 504))
        for error, status in cases:
            with self.subTest(error=error.__name__):
                self.get_route.side_effect = error("Explanation")
                response = self.post(TRIP)
                self.assertEqual(response.status_code, status)
                self.assertEqual(
                    response.json(), {"error": {"code": error.code, "message": "Explanation"}}
                )

    def test_station_gap_explains_the_missing_data(self):
        self.get_route.return_value = Route(2000.0, 108000, ROAD)
        response = self.post(TRIP)
        self.assertEqual(response.status_code, 422)
        error = response.json()["error"]
        self.assertEqual(error["code"], "fuel_data_gap")
        self.assertIn("gap in the supplied fuel price list", error["message"])
        self.assertEqual(error["details"]["gap_start_mile"], 0)
        self.assertAlmostEqual(error["details"]["gap_end_mile"], 1000, delta=2)
        self.assertEqual(error["details"]["stations_listed_by_state"], {"Colorado": 0, "Kansas": 0})

    def test_missing_station_data_does_not_use_a_routing_call(self):
        Station.objects.all().delete()
        response = self.post(TRIP)
        self.assertEqual(response.status_code, 503)
        self.get_route.assert_not_called()
