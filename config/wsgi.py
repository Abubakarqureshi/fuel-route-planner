"""WSGI entry point, used by both `runserver` and production servers."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_wsgi_application()

# Imported here because it needs the app registry that get_wsgi_application() sets up.
from planner.services.trip_planner import warm_up  # noqa: E402

warm_up()
