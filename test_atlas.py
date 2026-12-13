"""End-to-end offline checks with a private temporary warehouse."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch

import openpyxl

import reports
import series
import stats


class AtlasTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(stats, "ROOT", self.root / "warehouse"))
        self.enterContext(patch.object(reports, "REPORTS", self.root / "reports"))
        self.enterContext(patch.object(reports, "RECIPES", self.root / "analyses"))
        reports.RECIPES.mkdir()
        self.enterContext(patch.dict("os.environ", ATLAS_CALLER=tmp.name))
        self.enterContext(
            patch.object(stats, "download", side_effect=AssertionError("network"))
        )

    def cli(self, *args):
        with patch("sys.argv", ["atlas", *args]), redirect_stdout(io.StringIO()) as out:
            reports.main()
            return out.getvalue()

    def test_import_history_and_pinned_replay(self):
        path = self.root / "region.csv"

        def ingest(n):
            path.write_text(f"area,quarter,sales\nEast,2025Q4,10\nEast,2026Q1,{n}\n")
            return self.cli(
                "import",
                path.name,
                "--name",
                "sales",
                "--place",
                "area",
                "--period",
                "quarter",
                "--value",
                "sales",
            )

        ingest(15)
        ingest(15)
        with stats.connect(read_only=True) as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM snapshots").fetchall(), [(1,)]
            )
        query = 'SELECT sum("Value") FROM sources."local:sales"'
        self.assertIn("25.0", self.cli("sql", query))
        sql_id = self.cli("history").split()[0]
        old = self.cli("compare", "sales", "--offline").split()[-1]
        ingest(22)
        self.assertIn("32.0", self.cli("sql", query))
        self.assertIn("25.0", self.cli("replay", sql_id))
        self.assertIn("+50.00%", self.cli("replay", old))
        self.assertIn("+120.00%", self.cli("compare", "sales", "--offline"))

    def test_raw_xlsx_and_nested_json(self):
        book = openpyxl.Workbook()
        sheet = book.create_sheet("Rent")
        sheet.append(["Name", "Value"])
        sheet.append(["A", 5])
        book.save(self.root / "sample.xlsx")
        self.cli("import", "sample.xlsx", "--name", "sheet", "--sheet", "Rent")
        self.assertIn("A,5", self.cli("sql", 'SELECT * FROM sources."local:sheet"'))
        (self.root / "sample.json").write_text(
            json.dumps({"data": [{"year": 2000, "n": 0}, {"year": 2002, "n": 8}]})
        )
        self.cli(
            "import",
            "sample.json",
            "--records",
            "data",
            "--name",
            "annual",
            "--period",
            "year",
            "--value",
            "n",
        )
        with stats.connect(read_only=True) as db:
            item = series.analyse({"series": ["annual"]}, db, offline=True)["series"][0]
        self.assertEqual(item["values"], [0, None, 8])
        self.assertIsNone(series.endpoints(item)[2])

    def test_compatible_monthly_and_incompatible_mixed_periods(self):
        for area in ["east", "west"]:
            (self.root / f"{area}.jsonl").write_text(
                '{"period":"2025-12","n":10}\n{"period":"2026-02","n":15}\n'
            )
            self.cli(
                "import",
                f"{area}.jsonl",
                "--name",
                area,
                "--location",
                area,
                "--period",
                "period",
                "--value",
                "n",
                "--measure",
                "visits",
                "--statistic",
                "count",
                "--unit",
                "people",
                "--geography",
                "region",
            )
        text = self.cli("compare", "east", "west", "--offline", "--report", "example")
        self.assertIn("Comparable on recorded fields", text)
        self.assertIn("example", (reports.REPORTS / "index.html").read_text())
        self.assertIn("2026-01", (reports.REPORTS / "example.html").read_text())
        (self.root / "quarter.csv").write_text("period,n\n2025Q4,1\n2026Q1,5\n")
        self.cli(
            "import",
            "quarter.csv",
            "--name",
            "quarter",
            "--period",
            "period",
            "--value",
            "n",
        )
        self.assertIn(
            "No common observation window",
            self.cli("compare", "east", "quarter", "--offline"),
        )
        self.cli("build", "example", "--offline")

    def test_reject_duplicate_observations_and_failed_ingest(self):
        (self.root / "bad.csv").write_text("period,n\n2025Q3,1\n2025Q3,2\n")
        with redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit):
            self.cli(
                "import",
                "bad.csv",
                "--name",
                "bad",
                "--period",
                "period",
                "--value",
                "n",
            )
        self.assertIn("Duplicate observation", errors.getvalue())
        self.assertFalse((stats.ROOT / "local" / "bad").exists())

    def test_annual_intervals_and_no_unmatched_endpoints(self):
        (self.root / "a.csv").write_text("year,x\n2020,10\n2022,20\n")
        self.cli("import", "a.csv", "--name", "a", "--period", "year", "--value", "x")
        with redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit):
            self.cli("compare", "a", "--start", "2021", "--offline")
        self.assertIn("Need observed start", errors.getvalue())
