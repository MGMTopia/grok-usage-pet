import io
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import cursor_hooks
import cursor_spend
import local_usage_sources
import pet
import ui_tokens
from token_ledger import ScanResult, UsageRow
from usage_pricing import estimate_by_source
from usage_report import write_report
from usage_stats import UsageStatsModule

HEADER = ("Date,Cloud Agent ID,Automation ID,Kind,Model,Max Mode,Input (w/ Cache Write),"
          "Input (w/o Cache Write),Cache Read,Output Tokens,Total Tokens,Cost\n")


def minute(stamp: str) -> int:
    return int(datetime.fromisoformat(stamp).timestamp() // 60)


class Temp(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)


class CsvImportTests(Temp):
    def test_split_columns_become_chart_rows_without_cache_reads_in_the_total(self):
        source = self.root / "usage.csv"
        source.write_text(HEADER
                          + '2026-12-11T11:36:58.000Z,,,Included,grok-bot-default,No,"1,000",200,"50,000",30,"51,230",Included\n'
                          + "2026-12-10T08:00:00.000Z,,,Usage-based,claude-4,No,0,10,0,5,15,$0.02\n",
                          encoding="utf-8")
        imported = cursor_spend.import_export(source, self.root / cursor_spend.HISTORY_SNAPSHOT)
        self.assertEqual(imported.rows, ((minute("2026-12-10T08:00:00+00:00"), "claude-4", 10, 0, 0, 5),
                                         (minute("2026-12-11T11:36:58+00:00"), "grok-bot-default", 200, 1000, 50000, 30)))
        self.assertEqual(cursor_spend.load_history(self.root), imported)
        rows = cursor_spend.usage_rows(imported)
        self.assertEqual([row.source for row in rows], ["cursor_csv", "grok_bot"])
        self.assertEqual(rows[1].total, 1230)  # Total Tokens minus cache reads
        self.assertEqual(rows[1].cache_read, 50000)
        self.assertEqual(cursor_spend.usage_rows(imported, start=rows[1].minute), rows[1:])
        self.assertEqual(local_usage_sources.usage_group("cursor_csv"), "grok_build")
        self.assertEqual(local_usage_sources.usage_group("grok_bot"), "grok_bot")

    def test_exports_without_split_columns_and_older_snapshots_add_no_chart_rows(self):
        source = self.root / "old.csv"
        source.write_text("Date,Kind,Model,Total Tokens,Cost\n2026-12-11T01:00:00Z,Included,auto,99,Included\n",
                          encoding="utf-8")
        imported = cursor_spend.import_export(source, self.root / cursor_spend.HISTORY_SNAPSHOT)
        self.assertEqual(imported.rows, ())
        self.assertEqual(len(imported.entries), 1)
        legacy = self.root / "legacy"
        legacy.mkdir()
        (legacy / cursor_spend.HISTORY_SNAPSHOT).write_text(
            json.dumps({"days": [["2026-12-11", [0, 0, 1]]], "entries": [["2026-12-11 01:00:00", "Included", "auto", 99, None, "Included"]]}),
            encoding="utf-8")
        self.assertEqual(cursor_spend.load_history(legacy).rows, ())


class MergedRowsTests(Temp):
    def test_csv_replaces_desktop_hook_rows_it_covers_and_counts_as_grok_build(self):
        module = UsageStatsModule(self.root, ())
        now = int(datetime.now(UTC).timestamp() // 60)
        covered, later = now - 120, now - 30
        (self.root / cursor_spend.HISTORY_SNAPSHOT).write_text(json.dumps({
            "days": [], "entries": [], "rows": [[covered - 1, "grok-bot-default", 40, 0, 0, 4],
                                                [covered, "cursor-grok-4.6-high", 100, 0, 900, 10]]}), encoding="utf-8")
        ledger_rows = (UsageRow(covered - 5, "cursor_ide", "grok", "app", 7, 0, 0, 1, 0, 1),
                       UsageRow(later, "cursor_ide", "grok", "app", 3, 0, 0, 1, 0, 1),
                       UsageRow(later, "codex", "gpt", "app", 50, 0, 5, 5, 0, 1))
        with patch.object(module.ledger, "rows", return_value=ledger_rows), \
                patch.object(module.ledger, "scan", return_value=ScanResult(False, (), (), 0, 0)):
            rows = module._rows()
            view = module.refresh({"usage": True}).snapshot["view"]
        self.assertEqual([(row.source, row.minute) for row in rows],
                         [("grok_bot", covered - 1), ("cursor_csv", covered), ("cursor_ide", later), ("codex", later)])
        grok = dict(view.sources)["grok_build"]
        self.assertEqual(grok, (103, 0, 900, 11))
        self.assertEqual(dict(view.sources)["grok_bot"], (40, 0, 0, 4))

    def test_api_estimates_leave_grok_build_out(self):
        rows = (UsageRow(1, "cursor_csv", "cursor-grok-4.6-high", "", 10, 0, 0, 1, 0, 1),
                UsageRow(1, "grok_bot", "grok-bot-default", "", 10, 0, 0, 1, 0, 1),
                UsageRow(1, "grok_build", "grok-4.5-build", "", 10, 0, 0, 1, 0, 1, 10**9),
                UsageRow(1, "codex", "gpt-5", "", 10, 0, 0, 1, 0, 1))
        self.assertEqual(set(estimate_by_source(rows)), {"codex"})


class GrokTerminalTests(Temp):
    def test_counts_sessions_newer_than_the_last_usage_file(self):
        root = self.root / "sessions" / "C%3A%5Cwork"
        old = time.time() - 90 * 86400
        for name, has_usage, age in (("a", True, old), ("b", False, old - 10), ("c", False, time.time()),
                                     ("d", False, time.time())):
            folder = root / name
            folder.mkdir(parents=True)
            if has_usage:
                (folder / "usage.json").write_text("{}", encoding="utf-8")
            os.utime(folder, (age, age))
        self.assertEqual(local_usage_sources.grok_unrecorded_sessions(self.root / "sessions"), 2)
        self.assertEqual(local_usage_sources.grok_unrecorded_sessions(self.root / "missing"), 0)
        self.assertEqual(local_usage_sources.grok_unrecorded_sessions(None), 0)

    def test_notes_name_the_last_record_and_the_hook_state(self):
        last = minute("2026-09-16T00:45:00+00:00")
        self.assertIn("2026-09-16", local_usage_sources.terminal_note("zh-CN", last, 3))
        self.assertIn("3", local_usage_sources.terminal_note("en", last, 3, short=True))
        self.assertEqual(local_usage_sources.terminal_note("en", last, 0), "")
        self.assertEqual(local_usage_sources.hook_note("en", True, (0, 0, None)), "Hook has not run")
        self.assertIn("5", local_usage_sources.hook_note("en", True, (5, 0, 1)))
        self.assertEqual(local_usage_sources.hook_note("en", True, (5, 2, 1)), "")
        self.assertEqual(local_usage_sources.hook_note("en", False, (0, 0, None)), "")


class HookStatsTests(Temp):
    def test_every_run_is_counted_without_storing_the_payload(self):
        database = self.root / "token_ledger.sqlite"
        payload = json.dumps({"hook_event_name": "stop", "conversation_id": "secret-conversation",
                              "generation_id": "g1", "prompt": "private words"}).encode()

        class Stdin:
            buffer = None

        for _ in range(2):
            stdin = Stdin()
            stdin.buffer = io.BytesIO(payload)
            with patch.object(local_usage_sources.sys, "stdin", stdin):
                local_usage_sources.cursor_hook(database, lambda: True)
        calls, with_tokens, last = local_usage_sources.hook_stats(self.root)
        self.assertEqual((calls, with_tokens), (2, 0))
        self.assertIsNotNone(last)
        saved = (self.root / local_usage_sources.HOOK_STATS).read_text(encoding="utf-8")
        self.assertNotIn("secret", saved)
        self.assertNotIn("private", saved)
        local_usage_sources.cursor_hook(database, lambda: False)
        self.assertEqual(local_usage_sources.hook_stats(self.root)[0], 2)
        (self.root / local_usage_sources.HOOK_STATS).write_text("not json", encoding="utf-8")
        self.assertEqual(local_usage_sources.hook_stats(self.root), (0, 0, None))


class HookRefreshTests(Temp):
    def setUp(self):
        super().setUp()
        self.grok = self.root / "grok" / "hooks" / "usage-pet.json"
        self.cursor = self.root / "cursor" / "hooks.json"
        for name, value in (("HOOK_FILE", self.grok), ("CURSOR_HOOK_FILE", self.cursor)):
            patcher = patch.object(pet, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for name, command in (("cursor_hook_command", "C:\\new\\start_pet.bat"),
                              ("cursor_usage_hook_command", "C:\\new\\GrokUsagePet.exe --cursor-usage-hook")):
            patcher = patch.object(pet, name, return_value=command)
            patcher.start()
            self.addCleanup(patcher.stop)

    def write_stale(self):
        self.grok.parent.mkdir(parents=True)
        self.grok.write_text(json.dumps(pet._grok_hook_payload("D:\\ai\\start_pet.bat")), encoding="utf-8")
        self.cursor.parent.mkdir(parents=True)
        self.cursor.write_text(json.dumps({"version": 1, "hooks": {
            "sessionStart": [{"command": "D:\\ai\\start_pet.bat", "timeout": 15, "managedBy": cursor_hooks.MARKER},
                             {"command": "other-tool.exe", "timeout": 5}],
            "stop": [{"command": "D:\\old\\GrokUsagePet.exe --cursor-usage-hook", "timeout": 5,
                      "managedBy": cursor_hooks.USAGE_MARKER}]}}), encoding="utf-8")

    def test_packaged_build_repoints_only_its_own_hooks(self):
        self.write_stale()
        with patch.object(sys, "frozen", True, create=True):
            self.assertEqual(pet.refresh_managed_hooks(), ["grok", "cursor", "cursor-usage"])
            self.assertEqual(pet.refresh_managed_hooks(), [])
        grok = json.loads(self.grok.read_text(encoding="utf-8"))
        self.assertEqual(pet._managed_hook_commands(grok), ["C:\\new\\start_pet.bat"])
        hooks = json.loads(self.cursor.read_text(encoding="utf-8"))["hooks"]
        self.assertEqual([entry["command"] for entry in hooks["sessionStart"]], ["other-tool.exe", "C:\\new\\start_pet.bat"])
        self.assertEqual([entry["command"] for entry in hooks["stop"]], ["C:\\new\\GrokUsagePet.exe --cursor-usage-hook"])

    def test_source_runs_and_foreign_hooks_are_left_alone(self):
        self.write_stale()
        before = self.grok.read_text(encoding="utf-8"), self.cursor.read_text(encoding="utf-8")
        self.assertEqual(pet.refresh_managed_hooks(), [])
        self.assertEqual((self.grok.read_text(encoding="utf-8"), self.cursor.read_text(encoding="utf-8")), before)
        self.grok.write_text(json.dumps({"hooks": {"SessionStart": []}}), encoding="utf-8")
        with patch.object(sys, "frozen", True, create=True):
            pet.refresh_managed_hooks()
        self.assertEqual(json.loads(self.grok.read_text(encoding="utf-8")), {"hooks": {"SessionStart": []}})


class ReportTests(Temp):
    def report(self, rows, **options):
        path = self.root / "usage.html"
        pet.activate_skin("crt-crab")
        write_report(path, rows, ui_tokens.theme(pet.style()), "en", 0, False, **options)
        text = path.read_text(encoding="utf-8")
        static, _, data = text.partition('<script id="data" type="application/json">')
        return static, json.loads(data.partition("</script>")[0])

    def test_imported_csv_rows_are_charted_as_grok_build(self):
        now = int(datetime.now(UTC).timestamp() // 60)
        rows = (UsageRow(now, "cursor_csv", "cursor-grok-4.6-high", "", 100, 5, 900, 10, 0, 1),
                UsageRow(now, "grok_bot", "grok-bot-default", "", 40, 0, 0, 4, 0, 1),
                UsageRow(now, "codex", "gpt", "app", 10, 0, 5, 2, 0, 1))
        entries = (("2026-12-11 01:00:00", "Included", "grok-bot-default", 1015, None, "Included"),)
        static, data = self.report(rows, cursor_entries=entries, cursor_spend=(("2026-12-11", (0, 0, 1)),))
        self.assertIn("grok_build", data["sources"])
        self.assertIn("grok_bot", data["sources"])
        self.assertIn("cursor-grok-4.6-high", {row[3] for row in data["rows"]})
        self.assertNotIn('id="cursor-reimport-split"', static)
        static, _data = self.report(rows[2:], cursor_entries=entries, cursor_spend=(("2026-12-11", (0, 0, 1)),))
        self.assertIn('id="cursor-reimport-split"', static)

    def test_terminal_and_desktop_rows_explain_missing_usage(self):
        now = int(datetime.now(UTC).timestamp() // 60)
        rows = (UsageRow(now - 90 * 1440, "grok_build", "grok-4", "cli", 10, 0, 0, 1, 0, 1, 10**9),)
        static, _data = self.report(rows, cursor_capture=True, status={
            "grok_last_minute": now - 90 * 1440, "grok_unrecorded": 4, "hook_stats": (6, 0, now)})
        self.assertIn("4 later sessions wrote no usage", static)
        self.assertIn("Hook ran 6 times without token counts", static)


if __name__ == "__main__":
    unittest.main()
