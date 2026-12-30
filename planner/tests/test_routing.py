from unittest.mock import Mock, patch

import requests
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from planner.exceptions import NoRouteFound, RoutingTimeout, RoutingUnavailable
from planner.services.geo import Coordinates
from planner.services.routing import get_route

START, FINISH = Coordinates(40.0, -100.0), Coordinates(41.0, -101.0)
OK_BODY = {"code": "Ok", "routes": [{"distance": 160934.4, "duration": 3600, "geometry": "abc"}]}
LOCAL_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


def osrm_response(body, status=200):
    return Mock(ok=status < 400, status_code=status, json=Mock(return_value=body))


@override_settings(CACHES=LOCAL_CACHE)
@patch("planner.services.routing._session.get")
class GetRouteTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_parses_the_route_and_sends_longitude_first(self, get):
        get.return_value = osrm_response(OK_BODY)
        route = get_route(START, FINISH)
        self.assertAlmostEqual(route.distance_miles, 100)
        self.assertEqual(route.polyline, "abc")
        self.assertTrue(
            get.call_args.args[0].endswith("/driving/-100.00000,40.00000;-101.00000,41.00000")
        )

    def test_repeat_requests_use_the_cache(self, get):
        get.return_value = osrm_response(OK_BODY)
        self.assertEqual(get_route(START, FINISH), get_route(START, FINISH))
        get.assert_called_once()

    def test_failures_become_domain_errors_and_are_not_cached(self, get):
        invalid_json = Mock(ok=True, json=Mock(side_effect=requests.JSONDecodeError("bad", "", 0)))
        cases = (
            (requests.ReadTimeout(), RoutingTimeout),
            (requests.ConnectTimeout(), RoutingTimeout),
            (requests.ConnectionError(), RoutingUnavailable),
            (invalid_json, RoutingUnavailable),
            (osrm_response({"code": "NoRoute"}, 400), NoRouteFound),
            (osrm_response({"message": "Too many requests"}, 429), RoutingUnavailable),
            (osrm_response({"code": "Ok", "routes": []}), RoutingUnavailable),
            (osrm_response([]), RoutingUnavailable),
        )
        for outcome, expected in cases:
            with self.subTest(outcome=outcome, expected=expected.__name__):
                get.side_effect = [outcome]
                with (
                    self.assertRaises(expected),
                    self.assertLogs("planner", "WARNING")
                    if expected is not NoRouteFound
                    else self.assertNoLogs("planner", "WARNING"),
                ):
                    get_route(START, FINISH)
        self.assertEqual(get.call_count, len(cases))
