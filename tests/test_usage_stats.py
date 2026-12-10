from __future__ import annotations

import tempfile
import threading
import unittest
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import info_modules
from pet_settings import normalize_state
from token_ledger import ScanResult, UsageRow
from usage_stats import REPORT, UsageStatsModule, format_tokens, summarize


class UsageStatsTests(unittest.TestCase):
    def test_day_start_and_yesterday_same_local_time(self):
        zone = timezone(timedelta(hours=5, minutes=30))
        now = datetime(2026, 12, 1, 20, 30, tzinfo=UTC)

        def record(month, day, hour):
            minute = int(datetime(2026, month, day, hour, tzinfo=UTC).timestamp() // 60)
            return UsageRow(minute, "codex", "model", "project", 2, 3, 100, 5, 2, 1)

        rows = (record(11, 30, 20), record(11, 30, 21), record(12, 1, 19), record(12, 1, 20))
        # At 02:00 on December 2, the 04:00 cutoff still places today on December 1.
        view = summarize(rows, rows[0].minute, ScanResult(False, (), (), 0, 0),
                         4, now=now, zone=zone)
        self.assertEqual(view.days[-1][0], date(2026, 12, 1))
        self.assertEqual(view.yesterday_so_far, 10)
        self.assertEqual(view.today, 20)
        self.assertEqual(view.cache_read, 200)

    def test_formatting_uses_three_significant_digits(self):
        self.assertEqual([format_tokens(n) for n in (9, 999, 1_280_000, 960_000, 999_999, 1_005)],
                         ["9", "999", "1.28M", "960k", "1M", "1k"])

    def test_settings_preserve_explicit_disable_and_old_layout(self):
        old = normalize_state({"x": 15})
        self.assertNotIn("usage", old["modules"])
        raw = {"modules": {"usage": {"enabled": False, "day_start": 4, "hide_projects": True}}, "info_panel": "usage"}
        state = normalize_state(raw)
        self.assertEqual(state["info_panel"], "usage")
        self.assertEqual(state["modules"]["usage"], raw["modules"]["usage"])
        self.assertEqual(normalize_state(state), state)

    def test_disabled_module_does_not_scan_or_create_files(self):
        with tempfile.TemporaryDirectory() as directory:
            module = UsageStatsModule(Path(directory), ())
            host = info_modules.default_host(module)
            with patch.object(module.ledger, "scan", side_effect=AssertionError("must not scan")):
                self.assertFalse(module.wants_refresh({"cx": True}))
                self.assertTrue(module.refresh({"usage": False}).ok)
            self.assertIs(host.get("usage"), module)
            self.assertFalse(module.ledger.database.exists())

    def test_worker_never_publishes_cancelled_results_and_clear_removes_files(self):
        with tempfile.TemporaryDirectory() as directory:
            module = UsageStatsModule(Path(directory), ())
            entered = threading.Event()
            resume = threading.Event()

            def scan(*, cancelled):
                entered.set()
                self.assertTrue(resume.wait(5))
                self.assertTrue(cancelled())
                return ScanResult(False, (), (), 0, 0)

            with patch.object(module.ledger, "scan", side_effect=scan):
                self.assertTrue(module.request(4))
                self.assertTrue(entered.wait(5))
                self.assertFalse(module.request(4))
                module.stop()
                resume.set()
                module._thread.join(5)
            self.assertTrue(module.results.empty())
            report = module.data_dir / REPORT
            report.parent.mkdir()
            report.write_text("local report", encoding="utf-8")
            module.ledger.database.write_bytes(b"data")
            other = module.data_dir / "pet_state.json"
            other.write_text("settings", encoding="utf-8")
            module.clear()
            self.assertFalse(report.exists())
            self.assertFalse(module.ledger.database.exists())
            self.assertTrue(other.exists())
