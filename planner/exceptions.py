"""Failures the planner can explain to the caller.

Services raise these without knowing about HTTP rendering. `api_errors` turns them into responses.
"""


class PlannerError(Exception):
    """Base class.

    `code` is stable for clients, `status_code` is the HTTP status and `details` holds optional
    machine-readable facts about the failure.
    """

    code = "planner_error"
    status_code = 500

    def __init__(self, message, details=None):
        super().__init__(message)
        self.details = details


class InvalidLocation(PlannerError):
    """The input is not a recognizable place within the USA."""

    code = "invalid_location"
    status_code = 400


class NoRouteFound(PlannerError):
    """No road connects the two places."""

    code = "no_route"
    status_code = 422


class FuelDataGap(PlannerError):
    """The price list has no station for longer than one tank along the route."""

    code = "fuel_data_gap"
    status_code = 422


class RoutingUnavailable(PlannerError):
    """The routing service failed or sent an unusable response."""

    code = "routing_unavailable"
    status_code = 502


class RoutingTimeout(PlannerError):
    """The routing service did not answer in time."""

    code = "routing_timeout"
    status_code = 504


class StationsNotLoaded(PlannerError):
    """`import_stations` has not been run."""

    code = "stations_not_loaded"
    status_code = 503
