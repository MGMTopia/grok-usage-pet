import csv
import io
import tempfile
import unittest
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pet
from local_usage_sources import spend_overview
from pet_settings import normalize_usage_settings
from token_ledger import ScanResult, UsageRow
from ui_tokens import theme
from usage_csv import report_csv, write_csv
from usage_pricing import estimate_ticks, summarize_estimate
from usage_report import write_report
from usage_stats import summarize


class UsagePricingTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2020, 1, 2, 12, tzinfo=UTC)
        minute = int(self.now.timestamp() // 60)
        self.priced = UsageRow(minute, "claude_code", "claude-sonnet-4-5-20250929",
                               "private", 1_000_000, 1_000_000, 1_000_000, 1_000_000, 500_000, 1)
        self.unpriced = UsageRow(minute, "codex", "gpt-5.4-pro<script>", "private", 1, 0, 0, 1, 0, 1)
        self.rows = (self.priced, self.unpriced)

    def test_rate_math_and_strict_dated_model_matching(self):
        self.assertEqual(summarize_estimate(self.rows), (220_500_000_000, (self.unpriced.model,)))
        self.assertEqual(estimate_ticks("gpt-5.4-2026-03-05", 0, 0, 1_000_000, 0), 2_500_000_000)
        self.assertEqual(estimate_ticks("gpt-6.2-sol", 0, 0, 0, 0), 0)
        self.assertIsNone(estimate_ticks("gpt-5.4-pro-2026-03-05", 1, 0, 0, 0))
        self.assertIsNone(summarize_estimate((self.unpriced,))[0])

    def test_today_estimate_is_opt_in_and_uses_local_day_boundary(self):
        scan = ScanResult(False, (), (), 0, 0)
        older = UsageRow(self.priced.minute - 24 * 60, "codex", "gpt-5.4", "", 1_000_000, 0, 0, 0, 0, 1)
        rows = (*self.rows, older)
        self.assertNotIn("estimate_cost", normalize_usage_settings({}))
        self.assertTrue(normalize_usage_settings({"estimate_cost": True})["estimate_cost"])
        with patch("usage_stats.estimate_by_source", side_effect=AssertionError):
            view = summarize(rows, older.minute, scan, 4, now=self.now, zone=UTC)
        self.assertEqual(view.estimate, (None, ()))
        view = summarize(rows, older.minute, scan, 4, now=self.now, zone=UTC, estimate=True)
        self.assertEqual(view.estimate, (220_500_000_000, (self.unpriced.model,)))
        self.assertEqual(view.source_estimates, {
            "claude_code": (220_500_000_000, ()), "codex": (None, (self.unpriced.model,)),
        })
        overview = tuple(spend_overview("zh-CN", 123456, None, view.source_estimates, estimate_today=True))
        self.assertEqual(overview[1:], (("claude_code", "今日 API 估算", 220_500_000_000),
                                        ("grok_build", "今日终端花费", 123456)))
        empty = tuple(spend_overview("zh-CN", None, 999000, {"grok_build": (222222, ())}, estimate_today=True))
        self.assertEqual(empty[-1], ("grok_build", "今日终端暂无金额", None))

    def test_both_csv_paths_match_and_leave_unknown_amount_blank(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "estimate.csv"
            write_csv(path, self.rows, day_start=0, days=None, hide_projects=True,
                      prefix="Project", now=self.now, zone=UTC, estimate=True)
            rows = list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))))
        csv_data = report_csv(self.rows, ["private"], 0, True, "Project", estimate=True)
        payload = csv_data["header"] + "".join(block[2] for block in csv_data["blocks"])
        self.assertEqual(rows, list(csv.DictReader(io.StringIO(payload))))
        self.assertEqual(Decimal(rows[0]["est_cost_usd"]), Decimal("22.05"))
        self.assertEqual(rows[1]["est_cost_usd"], "")
        self.assertNotIn("private", payload)

    def test_report_escapes_unpriced_model_and_hides_estimate_by_default(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "usage.html"
            skin = theme(pet.style())
            write_report(path, self.rows, skin, "en", 0, True)
            plain = path.read_text(encoding="utf-8")
            self.assertNotIn("est-cost-total", plain)
            self.assertNotIn("est_cost_usd", plain)
            write_report(path, self.rows, skin, "en", 0, True, estimate=True)
            rendered = path.read_text(encoding="utf-8")
        self.assertIn('id="est-cost-total" class="cost-value"><span title="USD 22.05">USD 22.05', rendered)
        self.assertIn('<th scope="row">Claude Code</th><td>Historical API estimate</td><td class="cost-value"><span title="USD 22.05">USD 22.05', rendered)
        self.assertIn('<th scope="row">Codex</th><td>Missing rates</td><td class="cost-value">—', rendered)
        self.assertIn("gpt-5.4-pro&lt;script&gt;", rendered)
        self.assertNotIn(self.unpriced.model, rendered)
        self.assertIn("est_cost_usd", rendered)
