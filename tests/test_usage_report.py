import base64
import hashlib
import json
import re
import tempfile
import unittest
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pet
from token_ledger import UsageRow
from ui_tokens import theme
from usage_report import report_data, write_report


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
            data, script = re.findall(r"<script[^>]*>(.*?)</script>", document, re.S)
            self.assertEqual(json.loads(data)["projects"], [malicious])
            sha256 = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
            self.assertIn(f"script-src 'sha256-{sha256}'", document)
            write_report(path, (row,), skin, "zh-CN", 0, True)
            document = path.read_text(encoding="utf-8")
            data = re.search(r'<script id="data"[^>]*>(.*?)</script>', document, re.S)[1]
            self.assertEqual(json.loads(data)["projects"], [])
            self.assertNotIn("alert(1)", document)
