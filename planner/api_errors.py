"""Gives every API error the same shape: {"error": {"code", "message", ...}}.

Invalid fields are listed under "fields", and some planner errors add "details".
"""

from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from .exceptions import PlannerError


def exception_handler(exc, context):
    """Convert planner and REST framework exceptions into the common error shape."""
    if isinstance(exc, PlannerError):
        error = {"code": exc.code, "message": str(exc)}
        if exc.details:
            error["details"] = exc.details
        return Response({"error": error}, status=exc.status_code)

    response = drf_exception_handler(exc, context)
    if response is None:
        return None  # Unexpected error: let Django log it and return a 500.

    if isinstance(exc, ValidationError):
        error = {
            "code": "invalid_request",
            "message": "The request is missing or has invalid fields.",
            "fields": response.data,
        }
    elif isinstance(exc, APIException):
        error = {"code": exc.default_code, "message": str(exc.detail)}
    else:  # Http404 and PermissionDenied, which DRF converts itself
        error = {"code": "request_failed", "message": str(response.data.get("detail", exc))}

    response.data = {"error": error}
    return response
