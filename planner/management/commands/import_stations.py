import csv
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from statistics import median

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from planner.models import Station
from planner.services.places import US_STATES, get_gazetteer

PRICE_PRECISION = Decimal("0.00001")
REQUIRED_COLUMNS = {
    "OPIS Truckstop ID",
    "Truckstop Name",
    "Address",
    "City",
    "State",
    "Retail Price",
}


class Command(BaseCommand):
    help = "Replace all fuel stations with the contents of the fuel price CSV."

    def add_arguments(self, parser):
        parser.add_argument(
            "--path",
            type=Path,
            default=settings.FUEL_PRICES_CSV,
            help="CSV file to import (default: %(default)s)",
        )

    def handle(self, *args, **options):
        rows_by_id, foreign_rows = self._read_us_rows(options["path"])
        gazetteer = get_gazetteer()

        stations, unlocated = [], []
        for opis_id, rows in rows_by_id.items():
            details = rows[0]
            coordinates = gazetteer.find_city(details["City"], details["State"])
            if coordinates is None:
                unlocated.append(f"{details['City']}, {details['State']}")
                continue
            # Repeated stations carry different prices with no date to choose between them.
            # The median avoids favouring an outlier in either direction.
            price = median(row["Retail Price"] for row in rows).quantize(PRICE_PRECISION)
            stations.append(
                Station(
                    opis_id=opis_id,
                    name=details["Truckstop Name"],
                    address=details["Address"],
                    city=details["City"],
                    state=details["State"],
                    price_per_gallon=price,
                    latitude=coordinates.latitude,
                    longitude=coordinates.longitude,
                )
            )

        if not stations:
            raise CommandError("The file has no usable US stations. Existing data was kept.")

        # The file is a full price list, so replace everything, or nothing if it fails.
        with transaction.atomic():
            Station.objects.all().delete()
            Station.objects.bulk_create(stations, batch_size=1000)

        if unlocated:
            self.stderr.write(
                f"Skipped {len(unlocated)} stations in unknown towns: "
                + "; ".join(sorted(set(unlocated)))
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"Imported {len(stations)} stations. Ignored {foreign_rows} non-US rows. "
                "Restart any running server to use the new prices."
            )
        )

    def _read_us_rows(self, path):
        """Group cleaned US rows by station ID and count the rows outside the US."""
        rows_by_id = defaultdict(list)
        foreign_rows = 0
        try:
            with open(path, encoding="utf-8-sig", newline="") as file:
                reader = csv.DictReader(file)
                if missing := REQUIRED_COLUMNS - set(reader.fieldnames or ()):
                    raise CommandError(f"Missing columns: {', '.join(sorted(missing))}")
                for row in reader:
                    # Many cells are padded, and some names contain runs of spaces.
                    clean = {name: " ".join((row[name] or "").split()) for name in REQUIRED_COLUMNS}
                    if clean["State"] not in US_STATES:
                        foreign_rows += 1
                        continue
                    opis_id = self._parse_numbers(clean, reader.line_num)
                    rows_by_id[opis_id].append(clean)
        except (OSError, UnicodeDecodeError) as exc:
            raise CommandError(f"Could not read {path}: {exc}") from exc
        return rows_by_id, foreign_rows

    @staticmethod
    def _parse_numbers(row, line_number):
        """Convert the price in place and return the station ID."""
        try:
            row["Retail Price"] = Decimal(row["Retail Price"])
            opis_id = int(row["OPIS Truckstop ID"])
        except (InvalidOperation, ValueError) as exc:
            raise CommandError(f"Line {line_number}: invalid station ID or price.") from exc
        if not row["Retail Price"].is_finite() or row["Retail Price"] <= 0:
            raise CommandError(f"Line {line_number}: the price must be a positive number.")
        return opis_id
