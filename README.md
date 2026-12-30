# Fuel route planner

A Django API that plans a drive between two US locations and works out where to buy fuel for the
lowest cost. It returns the route, the fuel stops, the total fuel cost and a link to a map.

- **One external call per new route.** Only routing uses an external API. Place lookup is offline.
- **Fast.** New York to Los Angeles takes about 1 second the first time, nearly all of it waiting
  for the routing API, and about 0.1 seconds after that.

Built with Django 6.1, Django REST Framework, NumPy and SciPy.

## Limitations: read this first

- **Many West Coast trips fail, because the supplied price list barely covers California.** It has
  16 California rows (8 stations), all in the far southeast near Coachella, El Centro and the
  Mexican border.
  San Diego to Portland has no listed station for its first 997 miles, twice the vehicle's range.
  The API returns a 422 `fuel_data_gap` error that says where the gap is and how many stations each
  state has. Trips that fit in one tank, or that leave California eastwards, work normally.
- **Alaska and Hawaii have no listed stations**, so only trips within one tank work there.
- **Station positions are approximate.** The price list has no coordinates, so each station is
  placed at the centre of its town. It can be a few miles off, and the detour to it is not counted.
- **Street addresses are not supported**, because they would need an extra geocoding call.
- **The OSRM demo server has no uptime guarantee.** Set `OSRM_BASE_URL` to use another OSRM server.

## Setup

Requires Python 3.12 or newer. Developed and tested on Python 3.13.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py import_stations
python manage.py runserver
```

Then open http://127.0.0.1:8000/ for a short introduction and a sample trip.

## Usage

```bash
curl -X POST http://127.0.0.1:8000/api/route/ \
  -H "Content-Type: application/json" \
  -d '{"start": "Dallas, TX", "finish": "Atlanta, GA"}'
```

`start` and `finish` each accept a city and state (`Chicago, IL`), a ZIP code (`60601`) or
coordinates (`41.88,-87.63`). The trailing slash in the URL is optional.

City names are flexible about:

- **Case and spacing:** `chicago,il`
- **State and country:** `Chicago, Illinois`, `Washington, D.C.`, `Chicago, IL, USA`
- **Saint, Fort and Mount:** `St. Louis, MO` or `Saint Louis, MO`
- **An added "City" or "City of":** `New York City, NY` or `City of Chicago, IL`. Names that really
  end in "City", such as `Kansas City, MO`, are matched as they are.
- **New York:** `NYC` and `New York City` also work without a state. Other cities need one.

A shortened response:

```json
{
  "map_url": "http://127.0.0.1:8000/api/route/map/?start=Dallas%2C+TX&finish=Atlanta%2C+GA",
  "distance_miles": 789.0,
  "duration_hours": 14.3,
  "fuel_cost": {
    "starting_tank": 143.2,
    "purchased_at_stops": 81.27,
    "total": 224.47,
    "note": "total = starting_tank + purchased_at_stops. ..."
  },
  "fuel_gallons": {"starting_tank": 50.0, "purchased_at_stops": 28.9, "total": 78.9},
  "starting_tank_priced_at": {"name": "RaceTrac #2626", "price_per_gallon": 2.864},
  "fuel_stops": [
    {
      "name": "MR FUEL #1203", "city": "Meridian", "state": "MS", "price_per_gallon": 2.812,
      "route_mile": 496.0, "gallons": 28.9, "cost": 81.27
    }
  ],
  "assumptions": {"vehicle_range_miles": 500.0, "miles_per_gallon": 10.0, "fuel_stop_penalty": 1.0},
  "route": {"type": "LineString", "coordinates": [[-96.77762, 32.76723], [-96.7777, 32.76717]]}
}
```

### Reading the fuel cost

The trip starts with a full tank, and `fuel_cost` separates that fuel from what is bought on the
way. For New York to Los Angeles:

| Field | Amount | Meaning |
| --- | --- | --- |
| `starting_tank` | $162.95 | The 50 gallons already in the tank, at the price nearest the start |
| `purchased_at_stops` | $696.38 | Paid at the nine fuel stops |
| `total` | $859.33 | All fuel used over the 2,797 miles |

Open `map_url` in a browser to see the route and numbered stops. `route` is GeoJSON, so any map
library can draw it. `postman_collection.json` has ready-made requests, including error cases.

### Errors

Every error looks like `{"error": {"code": "...", "message": "..."}}`. Validation errors add
`fields`, and data gaps add `details`.

| Status | Code | Meaning |
| --- | --- | --- |
| 400 | `invalid_request`, `parse_error` | A field is missing or the body is not valid JSON |
| 400 | `invalid_location` | The place is unknown, outside the USA, or both places are the same |
| 422 | `no_route` | No road connects the two places |
| 422 | `fuel_data_gap` | The price list has no station for over 500 miles of the route |
| 429 | `throttled` | Too many requests from one client |
| 502, 504 | `routing_unavailable`, `routing_timeout` | The routing API failed or was too slow |
| 503 | `stations_not_loaded` | `import_stations` has not been run |

## How it works

1. **Places** (`services/places.py`): both inputs are looked up in a bundled postal dataset.
2. **Routing** (`services/routing.py`): one call to the [OSRM](https://project-osrm.org/) demo
   server, which is free and needs no key. Routes are cached for 24 hours.
3. **Stations** (`services/stations.py`): the route is sampled every mile into a KD-tree, which
   finds all stations within 10 miles of it.
4. **Fuel** (`services/fuel_optimizer.py`): dynamic programming finds the purchases with the lowest
   fuel cost plus stop penalties. The tests check it against an exhaustive search.

`services/trip_planner.py` joins these steps together.

## Fewer stops or lowest cost

Optimizing for price alone produces plans with many tiny purchases, some under two gallons to save
a few cents. So each stop must save at least `FUEL_STOP_PENALTY` dollars, $1 by default. The penalty
only steers the choice of stops and is never added to the reported cost.

| Trip | Penalty | Stops | Total fuel cost |
| --- | --- | --- | --- |
| New York to Los Angeles | $0 | 18 | $857.66 |
| | **$1 (default)** | **9** | **$859.33** |
| | $2 | 7 | $862.55 |
| Dallas to Atlanta | $0 | 4 | $224.22 |
| | **$1 (default)** | **1** | **$224.47** |

Set it to `0` for the lowest possible fuel cost, or higher for fewer stops.

## Assumptions

- **The trip starts with a full tank**, and the total includes the starting fuel that is used.
- **The full 500-mile range is usable.** A plan may reach a station with an empty tank.
- **Repeated stations use their median price.** Several hundred are listed more than once at different
  prices, with nothing to show which is current.
- **Canadian stations are ignored**, although OSRM may route through Canada when that is faster.

## Configuration

Settings come from environment variables or `.env`. See `.env.example` for the full list.
`SECRET_KEY` is required and `DEBUG` is off by default. To run a production server:

```bash
gunicorn config.wsgi --workers 4
```

Serve it over HTTPS behind a reverse proxy. Restart it after running `import_stations`, since
each process keeps the stations in memory.

## Tests

```bash
pip install -r requirements-dev.txt
python manage.py test
ruff check . && ruff format --check .
```

The tests make no network calls.

## Data sources

- Fuel prices: the CSV supplied with the assignment.
- `data/us_postal_codes.zip`: [GeoNames](https://www.geonames.org/) postal codes, CC BY 4.0.
- `data/us_boundary.geojson`: US Census Bureau 1:5,000,000 national boundary (2023), with island
  territories removed.
- Map tiles: © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.
