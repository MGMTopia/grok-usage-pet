import base64
import hashlib
import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

import pet
from token_ledger import UsageRow
from ui_tokens import theme
from usage_report import report_data, write_report


class ScriptReader(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self._script = None

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self._script = []

    def handle_data(self, data):
        if self._script is not None:
            self._script.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._script is not None:
            self.scripts.append("".join(self._script))
            self._script = None


def report_scripts(document):
    reader = ScriptReader()
    reader.feed(document)
    reader.close()
    return reader.scripts


class UsageReportTests(unittest.TestCase):
    def test_local_hour_project_alias_and_day_boundary(self):
        zone = timezone(timedelta(hours=5, minutes=30))
        instant = datetime(2026, 12, 1, 20, 45, tzinfo=UTC)
        row = UsageRow(int(instant.timestamp() // 60), "claude_code", "fixture", "private label", 1, 2, 3, 4, 0, 1)
        data = report_data((row,), 4, True, now=instant, zone=zone)
        self.assertEqual(data["today"], "2026-12-01")
        self.assertEqual(data["rows"], [("2026-12-01", 2, "claude_code", "fixture", 1, 1, 2, 3, 4)])
        self.assertEqual(data["projects"], [])

    def test_report_inlines_safe_data_and_matching_script_hash(self):
        malicious = "</script><script>alert(1)</script>"
        row = UsageRow(30_000_000, "codex", "model", malicious, 1, 2, 3, 4, 0, 1)
        skin = theme(pet.style())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "usage.html"
            write_report(path, (row,), skin, "en", 0, False, icon=pet.app_icon_paths("crt-crab")[1])
            document = path.read_text(encoding="utf-8")
            self.assertIn("default-src 'none'", document)
            self.assertIn("src=\"data:image/png;base64,", document)
            self.assertNotIn(malicious, document)
            data, script = report_scripts(document)
            self.assertEqual(json.loads(data)["projects"], [malicious])
            sha256 = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
            self.assertIn(f"script-src 'sha256-{sha256}'", document)
            write_report(path, (row,), skin, "zh-CN", 0, True)
            document = path.read_text(encoding="utf-8")
            data, _ = report_scripts(document)
            self.assertEqual(json.loads(data)["projects"], [])
            self.assertNotIn("alert(1)", document)

    def test_historical_spend_is_visible_without_javascript(self):
        minute = int(datetime(2020, 1, 2, 12, tzinfo=UTC).timestamp() // 60)
        priced = UsageRow(minute, "grok_build", "fixture", "hidden", 1, 0, 0, 1, 0, 1, 123456)
        unknown = UsageRow(minute, "grok_build", "fixture", "hidden", 1, 0, 0, 1, 0, 1)
        cursor = UsageRow(minute, "cursor_ide", "fixture", "hidden", 1, 0, 0, 1, 0, 1)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "usage.html"
            write_report(path, (priced, unknown, cursor), theme(pet.style()), "en", 0, True,
                         cursor_capture=True, cursor_spend=(("2020-01-02", (123456, 1, 1)),))
            document = path.read_text(encoding="utf-8")
            static_html = document.partition('<script id="data"')[0]
            data, _ = report_scripts(document)
            self.assertEqual(json.loads(data)["sources"], ["grok_build"])
        self.assertIn('<details id="grok-source-details">', static_html)
        self.assertIn('id="grok-cost-overlap"', static_html)
        self.assertIn('<th scope="row">Grok Build</th><td>By source</td><td class="cost-value">—', static_html)
        self.assertIn('<th scope="row">Codex</th><td>No local amount</td><td class="cost-value">—', static_html)
        self.assertIn('<th scope="row">Claude Code</th><td>No local amount</td><td class="cost-value">—', static_html)
        self.assertIn('<details id="grok-daily-details"><summary>View by day</summary>', static_html)
        self.assertIn('title="USD 0.0000123456">USD &lt;0.01</span> · 1 priced · 1 unpriced', static_html)
        self.assertIn("2020-01-02", static_html)
        self.assertIn('id="cursor-cost-days"', static_html)
        self.assertNotIn('USD 0.0000246912', static_html)
        for heading in ('Desktop (formerly Cursor)', 'Terminal', 'Cursor CSV'):
            self.assertIn(f'<dt>{heading}</dt>', static_html)
        self.assertIn("Recorded turns 1 (tokens only)", static_html)

    def test_single_terminal_total_is_displayed_once_at_cent_precision(self):
        minute = int(datetime(2020, 1, 2, 12, tzinfo=UTC).timestamp() // 60)
        row = UsageRow(minute, "grok_build", "fixture", "", 1, 0, 0, 1, 0, 1, 874643225280)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "usage.html"
            write_report(path, (row,), theme(pet.style()), "en", 0, True)
            static = path.read_text(encoding="utf-8").partition('<script id="data"')[0]
        self.assertEqual(static.count('>USD 87.46</span>'), 1)
        self.assertIn('title="USD 87.464322528">USD 87.46', static)
        self.assertIn('title="USD 87.464322528">87.46', static)
        self.assertIn('<dt>Cursor CSV</dt><dd>No file imported · <a id="cursor-export-link"', static)

    def test_cursor_history_keeps_included_tokens_outside_local_usage(self):
        cursor = (("2026-12-11 11:36:00", "Included", "grok-bot-default", 159100, None, "Included"),
                  ("2026-12-11 11:35:00", "Credit", "</script>", None, None, "Free"))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "usage.html"
            write_report(path, (), theme(pet.style()), "en", 0, True,
                         cursor_spend=(("2026-12-11", (0, 0, 2)),), cursor_entries=cursor)
            report = path.read_text(encoding="utf-8")
        data, _ = report_scripts(report)
        payload = json.loads(data)
        self.assertEqual(payload["rows"], [])
        self.assertEqual(payload["cursorHistory"][0], list(cursor[0][:4]) + ["Included"])
        self.assertEqual(payload["cursorHistory"][1][2], "</script>")
        self.assertIn('id="cursor-token-total">159,100', report)
        self.assertIn('id="cursor-entries"', report)
