import codecs
import csv
import io
import tempfile
import unittest
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from token_ledger import UsageRow
from usage_csv import CSV_COLUMNS, project_labels, report_csv, write_csv
from usage_stats import UsageStatsModule


def row(moment, project="项目,甲", model="模型", **values):
    counts = {"input": 10, "cache_write": 6, "cache_read": 88, "output": 4, "reasoning": 2, "calls": 1}
    counts.update(values)
    return UsageRow(int(datetime.fromisoformat(moment).timestamp() // 60), "codex", model, project, **counts)


class UsageCsvTests(unittest.TestCase):
    def test_export_uses_local_day_range_and_keeps_all_six_counters(self):
        rows = (
            row("2026-12-08T22:45+00:00"), row("2026-12-08T23:00+00:00", input=15),
            row("2026-12-01T22:00+00:00"), row("2026-12-10T22:00+00:00", project="future"),
        )
        zone = timezone(timedelta(hours=5, minutes=30))
        now = datetime(2026, 12, 9, 1, tzinfo=UTC)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tokens.csv"
            write_csv(path, rows, day_start=4, days=7, hide_projects=False, prefix="项目", now=now, zone=zone)
            raw = path.read_bytes()
            self.assertTrue(raw.startswith(codecs.BOM_UTF8))
            self.assertIn(b"\r\n", raw)
            contents = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
        self.assertEqual(contents, [list(CSV_COLUMNS),
            ["2026-12-09", "codex", "模型", "项目,甲", "25", "12", "176", "8", "4", "2"]])

    def test_report_export_shares_alias_order_and_escapes_formula_cells(self):
        rows = (
            row("2026-12-10T08:00+00:00", project="z,甲", model='  =MODEL("x")'),
            row("2026-12-10T08:00+00:00", project="@private", model="safe"),
        )
        payload = report_csv(rows, project_labels(rows), 0, False, "项目")
        _day, named, anonymous = payload["blocks"][0]
        named_rows = list(csv.reader(io.StringIO(named)))
        self.assertEqual(named_rows[0][2:4], ['\'  =MODEL("x")', "z,甲"])
        self.assertEqual(named_rows[1][3], "'@private")
        self.assertNotIn("@private", anonymous)
        self.assertEqual([record[3] for record in csv.reader(io.StringIO(anonymous))], ["项目 2", "项目 1"])
        hidden = report_csv(rows, project_labels(rows), 0, True, "项目")
        self.assertEqual(hidden["blocks"][0][1:], ("", anonymous))

    def test_export_from_saved_ledger_uses_no_session_scan(self):
        with tempfile.TemporaryDirectory() as folder:
            module = UsageStatsModule(Path(folder), ())
            path = Path(folder) / "empty.csv"
            self.assertTrue(module.request_csv(path, day_start=0, days=None, hide_projects=False, prefix="Project"))
            job, result = module.results.get(timeout=5)
            module._thread.join(5)
            self.assertEqual(job, "csv")
            self.assertTrue(result.ok)
            self.assertFalse(module.ledger.database.exists())
            self.assertEqual(next(csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig")))), list(CSV_COLUMNS))
