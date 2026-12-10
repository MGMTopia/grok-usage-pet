from __future__ import annotations

import ast
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import token_ledger
from token_ledger import ClaudeCodeCollector, CodexCollector, TokenLedger, daily_totals

SESSION = "01234567-89ab-cdef-0123-456789abcdef"
TIME = "2026-11-30T18:35:00Z"


def claude(number=0, output=10, *, cwd="D:/private-directory/project", timestamp=TIME):
    return {
        "type": "assistant", "timestamp": timestamp, "cwd": cwd, "requestId": "request-1",
        "message": {
            "id": f"reply-{number}", "model": "claude-fixture",
            "content": [{"type": "text", "text": "PRIVATE conversation contents"}],
            "usage": {
                "input_tokens": 20, "cache_creation_input_tokens": 8, "cache_read_input_tokens": 100,
                "output_tokens": output, "output_tokens_details": {"thinking_tokens": output // 2},
            },
        },
    }


def codex_counts(input_tokens, cached, output, reasoning):
    return {
        "input_tokens": input_tokens, "cached_input_tokens": cached,
        "output_tokens": output, "reasoning_output_tokens": reasoning,
    }


def codex_event(counts, minute, last=None):
    return {
        "type": "event_msg", "timestamp": f"2026-11-30T18:{minute:02}:00Z",
        "payload": {"type": "token_count", "info": {
            "total_token_usage": counts, "last_token_usage": last or counts,
        }},
    }


def lines(*rows):
    return b"".join(json.dumps(row).encode() + b"\n" for row in rows)


class TokenLedgerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.claude = root / "claude" / "projects" / "encoded-project" / f"{SESSION}.jsonl"
        self.codex = root / "codex" / "sessions" / "2026" / "11" / "30" / f"rollout-fixture-{SESSION}.jsonl"
        for path in (self.claude, self.codex):
            path.parent.mkdir(parents=True)
        self.ledger = TokenLedger(root / "data" / "token_ledger.sqlite", (
            ClaudeCodeCollector(root / "claude"), CodexCollector(root / "codex"),
        ))

    def test_claude_replay_after_more_than_200_replies_and_late_update(self):
        initial = [claude(i) for i in range(205)]
        self.claude.write_bytes(lines(*initial, initial[0]))
        self.ledger.scan()
        self.claude.write_bytes(lines(initial[0], claude(output=18)))
        self.ledger.scan()
        row, = self.ledger.rows()
        self.assertEqual(row.project, "project")
        self.assertEqual(
            (row.total, row.cache_read, row.output, row.reasoning, row.calls),
            (205 * 38 + 8, 205 * 100, 205 * 10 + 8, 205 * 5 + 4, 205),
        )
        raw = self.ledger.database.read_bytes()
        for protected in (b"PRIVATE", b"private-directory", b"reply-0", str(self.claude).encode()):
            self.assertNotIn(protected, raw)

    def test_claude_subagent_uses_parent_project(self):
        agent = self.claude.with_suffix("") / "subagents" / "agent-fixture.jsonl"
        agent.parent.mkdir(parents=True)
        agent.write_bytes(lines(claude(1, cwd="/some/other-project")))
        self.claude.write_bytes(lines(claude()))
        self.ledger.scan()
        row, = self.ledger.rows()
        self.assertEqual((row.project, row.calls), ("project", 2))

    def test_codex_delta_repeat_reset_and_rewrite(self):
        header = (
            {"type": "session_meta", "payload": {"cwd": r"D:\private-directory\workspace"}},
            {"type": "turn_context", "payload": {"model": "api/model-a"}},
        )
        first = codex_event(codex_counts(60, 40, 20, 10), 30)
        repeat = codex_event(codex_counts(60, 40, 20, 10), 31)
        second = codex_event(codex_counts(150, 110, 50, 20), 32)
        reset = codex_event(codex_counts(16, 11, 10, 5), 33, codex_counts(14, 11, 6, 2))
        data = lines(*header, first, repeat, second, reset)
        self.codex.write_bytes(data)
        self.ledger.scan()
        before = self.ledger.rows()
        self.assertEqual([row.total for row in before], [40, 50, 9])
        self.assertEqual([row.cache_read for row in before], [40, 70, 11])
        self.assertEqual([row.reasoning for row in before], [10, 10, 2])
        self.assertEqual({(row.project, row.model) for row in before}, {("workspace", "api/model-a")})
        moved = self.codex.parent / "archive" / self.codex.name
        moved.parent.mkdir()
        self.codex.rename(moved)
        self.ledger.scan()
        self.assertEqual(self.ledger.rows(), before)
        moved.write_bytes(lines(*header, second, reset))
        self.ledger.scan()
        self.assertEqual(self.ledger.rows(), before)
        with moved.open("ab") as stream:
            stream.write(lines({"type": "turn_context", "payload": {"model": "model-b"}},
                               codex_event(codex_counts(26, 17, 14, 6), 34)))
        self.ledger.scan()
        self.assertEqual([(r.model, r.total) for r in self.ledger.rows()][-1], ("model-b", 8))

    def test_partial_line_is_read_only_after_newline_arrives(self):
        second = lines(claude(1))
        self.claude.write_bytes(lines(claude()) + second[: len(second) // 2])
        self.assertFalse(self.ledger.scan().pending)
        self.assertEqual(self.ledger.rows()[0].calls, 1)
        with self.claude.open("ab") as stream:
            stream.write(second[len(second) // 2 :])
        self.ledger.scan()
        self.assertEqual(self.ledger.rows()[0].calls, 2)

    def test_database_failure_rolls_back_usage_and_offsets(self):
        self.claude.write_bytes(lines(claude(), claude(1)))
        parse = self.ledger.collectors[0].parse
        with patch.object(self.ledger.collectors[0], "parse",
                          side_effect=[parse(claude(), {}, 0), sqlite3.OperationalError("interrupted")]):
            with self.assertRaisesRegex(sqlite3.OperationalError, "interrupted"):
                self.ledger.scan()
        self.assertEqual(self.ledger.rows(), ())
        self.ledger.scan()
        self.assertEqual(self.ledger.rows()[0].calls, 2)

    def test_collector_failure_rolls_back_only_its_source(self):
        self.claude.write_bytes(lines(claude(), claude(1)))
        self.codex.write_bytes(lines(codex_event(codex_counts(60, 40, 20, 10), 30)))
        parse = self.ledger.collectors[0].parse
        with patch.object(self.ledger.collectors[0], "parse",
                          side_effect=[parse(claude(), {}, 0), RuntimeError("collector failed")]):
            self.assertEqual(self.ledger.scan().errors, ("claude_code",))
        self.assertEqual([row.source for row in self.ledger.rows()], ["codex"])
        self.ledger.scan()
        self.assertEqual({row.source: row.calls for row in self.ledger.rows()}, {"claude_code": 2, "codex": 1})

    def test_format_change_pauses_only_broken_source(self):
        self.claude.write_bytes(lines(claude()))
        self.ledger.scan()
        self.claude.write_bytes(self.claude.read_bytes() + lines(*[{"type": "assistant", "message": False}] * 51))
        self.codex.write_bytes(lines(codex_event(codex_counts(60, 40, 20, 10), 30)))
        self.assertEqual(self.ledger.scan().paused, ("claude_code",))
        self.assertEqual({r.source: r.calls for r in self.ledger.rows()}, {"claude_code": 1, "codex": 1})
        with patch.object(self.ledger.collectors[0], "discover", side_effect=AssertionError("paused source scanned")):
            self.assertEqual(self.ledger.scan().paused, ("claude_code",))

    def test_oversized_irrelevant_line_resumes_across_byte_budgets(self):
        self.claude.write_bytes(b'{"type":"user","content":"' + b"x" * 1800 + b'"}\n' + lines(claude()))
        with patch.object(token_ledger, "MAX_RECORD_BYTES", 512), patch.object(token_ledger, "CHUNK_BYTES", 128):
            scans = [self.ledger.scan(1200) for _ in range(5)]
        self.assertTrue(scans[0].pending)
        self.assertFalse(scans[-1].pending)
        self.assertEqual(sum(s.unrecognized for s in scans), 0)
        self.assertEqual(self.ledger.rows()[0].total, 38)

    def test_timezone_and_cutoff_reassign_history(self):
        self.claude.write_bytes(lines(claude(), claude(1, timestamp="bad")))
        os.utime(self.claude, (0, 0))
        self.assertEqual(self.ledger.scan().inferred_time, 1)
        recent = tuple(row for row in self.ledger.rows() if row.minute > 0)
        zone = timezone(timedelta(hours=5, minutes=30))
        self.assertEqual(daily_totals(recent, 0, zone), {date(2026, 12, 1): 38})
        self.assertEqual(daily_totals(recent, 4, zone), {date(2026, 11, 30): 38})

    def test_cancellation_before_scan_keeps_logs_and_database_untouched(self):
        with patch.object(self.ledger.collectors[0], "discover", side_effect=AssertionError("logs scanned")):
            self.ledger.scan(cancelled=lambda: True)
        self.assertFalse(self.ledger.database.exists())

    def test_collector_imports_do_not_use_network_clients(self):
        names = {
            alias.name.split(".")[0]
            for node in ast.walk(ast.parse(Path(token_ledger.__file__).read_text(encoding="utf-8")))
            if isinstance(node, ast.Import)
            for alias in node.names
        }
        self.assertFalse(names & {"requests", "http", "urllib", "socket"})
