from django.urls import path

from .views import RouteMapView, RouteView

# Each URL also works without its trailing slash. Django cannot redirect a POST to the slashed URL
# without losing the body, so both forms are served directly. The named one is used for links.
urlpatterns = [
    path("route/", RouteView.as_view(), name="route"),
    path("route", RouteView.as_view()),
    path("route/map/", RouteMapView.as_view(), name="route-map"),
    path("route/map", RouteMapView.as_view()),
]
