from urllib.parse import urlencode

from django.conf import settings
from django.urls import reverse
from django.views.generic import TemplateView
from rest_framework.renderers import TemplateHTMLRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import TripRequestSerializer, serialize_trip
from .services.trip_planner import plan_trip


def _plan_from(data):
    """Validate the locations in `data` and return them with the serialized plan."""
    request_serializer = TripRequestSerializer(data=data)
    request_serializer.is_valid(raise_exception=True)
    locations = request_serializer.validated_data
    return locations, serialize_trip(plan_trip(locations["start"], locations["finish"]))


class HomeView(TemplateView):
    """Introduce the API to anyone who opens the server's address in a browser."""

    template_name = "planner/home.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            api_url=self.request.build_absolute_uri(reverse("route")),
            repository_url=settings.REPOSITORY_URL,
            **kwargs,
        )


class RouteView(APIView):
    """POST a start and finish to get the route, its cheapest fuel stops and the fuel cost."""

    def post(self, request):
        locations, trip = _plan_from(request.data)
        map_path = f"{reverse('route-map')}?{urlencode(locations)}"
        return Response({"map_url": request.build_absolute_uri(map_path), **trip})


class RouteMapView(APIView):
    """Show the same plan on an interactive map.

    The link carries the locations instead of a stored ID, so it can be shared and never expires.
    The route itself normally comes from the cache.
    """

    renderer_classes = (TemplateHTMLRenderer,)

    def get(self, request):
        _, trip = _plan_from(request.query_params)
        return Response({"trip": trip}, template_name="planner/map.html")
