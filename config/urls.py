from django.urls import include, path

from planner.views import HomeView

urlpatterns = [
    path("", HomeView.as_view(), name="home"),
    path("api/", include("planner.urls")),
]
