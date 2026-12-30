"""Offline lookup of US places, so that geocoding never costs an external call."""

import csv
import io
import json
import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from django.conf import settings

from ..exceptions import InvalidLocation
from .geo import Coordinates, haversine_miles

US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}  # fmt: skip
STATE_CODES = {name.upper(): code for code, name in US_STATES.items()} | {
    code: code for code in US_STATES
}

# Columns of the GeoNames postal file
ZIP_CODE, PLACE_NAME, STATE_CODE, LATITUDE, LONGITUDE = 1, 2, 4, 9, 10

COORDINATES_PATTERN = re.compile(r"^(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)$", re.ASCII)
ZIP_PATTERN = re.compile(r"^(\d{5})(?:-\d{4})?$", re.ASCII)
COUNTRY_SUFFIX_PATTERN = re.compile(r",?\s+(?:USA|U\.S\.A\.|US|U\.S\.|United States)$", re.I)
ABBREVIATIONS = {"SAINT": "ST", "MOUNT": "MT", "FORT": "FT"}

# "New York City" and "City of New York" both mean "New York".
CITY_AFFIX_PATTERN = re.compile(r"^City of\s+|\s+City$", re.I)
# Only New York needs special cases: an abbreviation that no rule could derive, and names that are
# clear enough to be used without a state.
CITY_NICKNAMES = {("NYC", "NY"): "New York"}
IMPLIED_STATES = {"NYC": "NY", "NEW YORK CITY": "NY"}

ACCEPTED_FORMATS = "Use 'City, ST', a 5-digit ZIP code or 'latitude,longitude'."


@dataclass(frozen=True)
class Place:
    """A resolved location with a label to show the user."""

    label: str
    coordinates: Coordinates


def normalize_city(name):
    """Make spellings comparable: 'St. Louis' == 'Saint Louis', 'De Kalb' == 'DeKalb'."""
    words = re.sub(r"[^A-Z0-9 ]", "", name.upper().replace("-", " ")).split()
    return "".join(ABBREVIATIONS.get(word, word) for word in words)


def _most_central(points):
    """Pick the point nearest the median.

    Choosing a real point, not an average, avoids landing between two same-named towns.
    """
    lat, lng = np.array(points).T
    nearest = int(np.argmin(haversine_miles(np.median(lat), np.median(lng), lat, lng)))
    return Coordinates(*points[nearest])


class Gazetteer:
    """Resolves cities, ZIP codes and coordinates within the 50 states and DC."""

    def __init__(self, postal_rows, boundary_polygons):
        self._zip_places = {}
        zip_states, zip_points = [], []
        self._city_points = defaultdict(list)
        for row in postal_rows:
            state = row[STATE_CODE]
            if state not in US_STATES:  # Military mail codes and territories
                continue
            point = Coordinates(float(row[LATITUDE]), float(row[LONGITUDE]))
            label = f"{row[PLACE_NAME]}, {state} {row[ZIP_CODE]}"
            self._zip_places[row[ZIP_CODE]] = Place(label, point)
            zip_states.append(state)
            zip_points.append(point)
            self._city_points[normalize_city(row[PLACE_NAME]), state].append(point)

        self._zip_states = np.array(zip_states)
        self._zip_points = np.array(zip_points)

        # Every ring edge as (start, end), in longitude/latitude order as in GeoJSON.
        rings = [np.array(ring) for polygon in boundary_polygons for ring in polygon]
        self._edge_starts = np.concatenate([ring[:-1] for ring in rings])
        self._edge_ends = np.concatenate([ring[1:] for ring in rings])

    @classmethod
    def from_files(cls, postal_zip_path, boundary_path):
        """Build a gazetteer from the GeoNames archive and the Census boundary."""
        with open(boundary_path, encoding="utf-8") as file:
            polygons = json.load(file)["geometry"]["coordinates"]
        with zipfile.ZipFile(postal_zip_path) as archive, archive.open("US.txt") as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8", newline="")
            rows = csv.reader(text, delimiter="\t", quoting=csv.QUOTE_NONE)
            return cls(rows, polygons)

    def find_city(self, city, state_code):
        """Return the city's coordinates, or None if it is unknown."""
        points = self._city_points.get((normalize_city(city), state_code))
        return _most_central(points) if points else None

    def resolve(self, text):
        """Turn user input into a Place, or raise InvalidLocation saying what is wrong."""
        text = " ".join(text.split())

        if match := COORDINATES_PATTERN.match(text):
            return self._resolve_coordinates(float(match[1]), float(match[2]))

        text = COUNTRY_SUFFIX_PATTERN.sub("", text)
        if match := ZIP_PATTERN.match(text):
            if place := self._zip_places.get(match[1]):
                return place
            raise InvalidLocation(f"'{text}' is not a known US ZIP code.")

        if implied_state := IMPLIED_STATES.get(text.upper()):
            text = f"{text}, {implied_state}"

        city, separator, state = (part.strip() for part in text.rpartition(","))
        if not separator or not city:
            raise InvalidLocation(f"Could not understand '{text}'. {ACCEPTED_FORMATS}")
        state_code = STATE_CODES.get(state.upper().replace(".", ""))
        if state_code is None:
            raise InvalidLocation(f"'{state}' is not a US state. {ACCEPTED_FORMATS}")

        # The name as typed comes first, so that Kansas City and Oklahoma City stay themselves.
        names = (
            CITY_NICKNAMES.get((city.upper(), state_code), city),
            CITY_AFFIX_PATTERN.sub("", city),
        )
        for name in names:
            if coordinates := self.find_city(name, state_code):
                return Place(f"{name}, {state_code}", coordinates)
        raise InvalidLocation(f"No city named '{city}' was found in {US_STATES[state_code]}.")

    def states_along(self, points):
        """Return the names of the states that `points` pass through, in order, without repeats.

        Each point takes the state of its nearest ZIP code. Points outside the USA are ignored.
        """
        names = {}  # A dict keeps insertion order
        for latitude, longitude in points:
            if self.contains(latitude, longitude):
                distances = haversine_miles(latitude, longitude, *self._zip_points.T)
                names[US_STATES[self._zip_states[np.argmin(distances)]]] = None
        return list(names)

    def _resolve_coordinates(self, latitude, longitude):
        if not self.contains(latitude, longitude):
            raise InvalidLocation(f"'{latitude},{longitude}' is not within the USA.")
        return Place(f"{latitude},{longitude}", Coordinates(latitude, longitude))

    def contains(self, latitude, longitude):
        """Even-odd test: a point is inside if a ray cast east crosses the border an odd number
        of times. Working over all rings at once handles islands and holes too.
        """
        (x1, y1), (x2, y2) = self._edge_starts.T, self._edge_ends.T
        spans = (y1 > latitude) != (y2 > latitude)
        x1, y1, x2, y2 = x1[spans], y1[spans], x2[spans], y2[spans]
        crossings = x1 + (latitude - y1) * (x2 - x1) / (y2 - y1)
        return bool(np.count_nonzero(crossings > longitude) % 2)


@lru_cache(maxsize=1)
def get_gazetteer():
    """Load the gazetteer once per process."""
    return Gazetteer.from_files(settings.POSTAL_CODES_ZIP, settings.US_BOUNDARY_GEOJSON)
