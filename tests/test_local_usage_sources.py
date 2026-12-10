import json
import tempfile
import unittest
from pathlib import Path

import cursor_hooks
from local_usage_sources import record_cursor
from token_ledger import TokenLedger
from usage_report import report_data


class LocalSourcesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.ledger = TokenLedger(self.root / "tokens.sqlite", (), grok_sessions=self.root / "sessions")

    def grok_file(self, name, turns):
        path = self.root / "sessions" / "C%3A%5Cprivate%5CExample" / name / "usage.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"turns": turns}), encoding="utf-8")
        return path

    def test_grok_cost_deduplication_and_missing_amount(self):
        turn = {"endedAt": "2026-09-11T12:00:00Z", "inputTokens": 200, "outputTokens": 30,
                "cachedReadTokens": 100, "cacheCreationTokens": 40, "reasoningTokens": 10,
                "primaryModelId": "sample-model", "modelCalls": 3, "costUsdTicks": 123456}
        first = self.grok_file("original", [turn])
        self.grok_file("fork", [turn, dict(turn, endedAt="2026-09-12T15:00:00Z", costUsdTicks=None)])
        self.ledger.scan()
        first.unlink()
        self.ledger.scan()
        rows = self.ledger.rows()
        self.assertEqual(len(rows), 2)
        self.assertEqual((rows[0].total, rows[0].cache_read, rows[0].calls, rows[0].cost_ticks, rows[0].project),
                         (130, 100, 3, 123456, "Example"))
        self.assertIsNone(rows[1].cost_ticks)
        self.assertEqual(self.ledger.spend_summary(), (123456, 1, 0))
        payload = report_data(rows, 0, True)
        self.assertEqual(sum(row[2] for row in payload["grok_cost"]), 1)
        self.assertEqual(sum(row[3] for row in payload["grok_cost"]), 1)

    def test_cursor_records_only_opted_in_numeric_events(self):
        event = {"hook_event_name": "stop", "conversation_id": "private-session",
                 "generation_id": "turn-1", "model": "sample", "workspace_roots": ["D:/private/Example"],
                 "user_email": "private-email", "text": "private-prompt",
                 "input_tokens": 100, "output_tokens": 40, "cache_write_tokens": 20, "cache_read_tokens": 500}
        self.assertFalse(record_cursor(self.ledger.database, event, lambda: False))
        self.assertFalse(self.ledger.database.exists())
        self.assertTrue(record_cursor(self.ledger.database, event, lambda: True))
        self.assertTrue(record_cursor(self.ledger.database, event, lambda: True))
        row, = self.ledger.rows()
        self.assertEqual((row.source, row.total, row.cache_read, row.project), ("cursor_ide", 160, 500, "Example"))
        self.assertEqual(self.ledger.spend_summary(), (None, 0, 1))
        raw = self.ledger.database.read_bytes()
        for secret in (b"private-session", b"private-email", b"private-prompt", b"D:/private"):
            self.assertNotIn(secret, raw)

    def test_hook_management_preserves_existing_hooks(self):
        path = self.root / "hooks.json"
        original = {"version": 1, "hooks": {"sessionStart": [{"command": "original"}],
                    "stop": [{"command": "another"}]}}
        path.write_text(json.dumps(original), encoding="utf-8")
        cursor_hooks.set_usage_hook(path, "local-usage")
        cursor_hooks.set_usage_hook(path, "local-usage")
        self.assertEqual(len(json.loads(path.read_text(encoding="utf-8"))["hooks"]["stop"]), 2)
        cursor_hooks.set_usage_hook(path, None)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), original)
