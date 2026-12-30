import tempfile
from decimal import Decimal
from io import StringIO
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import TestCase

from planner.models import Station

HEADER = "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"


class ImportStationsTests(TestCase):
    def run_import(self, content):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "prices.csv"
            path.write_text(content, encoding="utf-8")
            stderr = StringIO()
            call_command("import_stations", path=path, stdout=StringIO(), stderr=stderr)
        return stderr.getvalue()

    def test_cleans_merges_and_locates_stations(self):
        self.run_import(
            HEADER
            + '7,FIRST   NAME,"I-44, EXIT 283",Big Cabin    ,OK,307,3.00\n'
            + '7,SECOND NAME,"I-44, EXIT 283",Big Cabin,OK,307,3.10\n'
            + '7,THIRD NAME,"I-44, EXIT 283",Big Cabin,OK,307,3.90\n'
            + "8,CANADIAN STOP,HWY 1,Toronto,ON,1,4.00\n"
        )
        station = Station.objects.get()
        self.assertEqual((station.name, station.city), ("FIRST NAME", "Big Cabin"))
        self.assertEqual(station.price_per_gallon, Decimal("3.10"))
        self.assertAlmostEqual(station.latitude, 36.5, delta=0.3)

    def test_running_again_replaces_the_data(self):
        self.run_import(HEADER + "7,OLD,X,Tomah,WI,1,3.00\n")
        self.run_import(HEADER + "9,NEW,X,Tomah,WI,1,3.00\n")
        self.assertEqual(Station.objects.get().opis_id, 9)

    def test_reports_stations_in_unknown_towns(self):
        errors = self.run_import(HEADER + "7,A,X,Tomah,WI,1,3.00\n8,B,X,Nowhereville,WI,1,3.00\n")
        self.assertIn("Nowhereville, WI", errors)
        self.assertEqual(Station.objects.count(), 1)

    def test_bad_files_keep_existing_data(self):
        self.run_import(HEADER + "7,KEPT,X,Tomah,WI,1,3.00\n")
        bad_files = {
            "missing columns": "a,b\n1,2\n",
            "empty": "",
            "no US rows": HEADER,
            "invalid price": HEADER + "8,A,X,Tomah,WI,1,abc\n",
            "negative price": HEADER + "8,A,X,Tomah,WI,1,-1\n",
            "NaN price": HEADER + "8,A,X,Tomah,WI,1,NaN\n",
        }
        for name, content in bad_files.items():
            with self.subTest(name), self.assertRaises(CommandError):
                self.run_import(content)
        self.assertEqual(Station.objects.get().name, "KEPT")

    def test_missing_file(self):
        with self.assertRaises(CommandError):
            call_command("import_stations", path=Path("/does/not/exist.csv"))
