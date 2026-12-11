"""Guards for users who can only be fixed by shipping a new package.

An installed copy is updated by the updater of the *old* version, may be rolled
back to the old version if the new one fails to start, and keeps its local data
across all of that. These tests pin the contracts that make that safe.
"""

from __future__ import annotations

import json
import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import app_update
import app_version
import pet
import pet_settings
import token_ledger

ROOT = Path(__file__).resolve().parents[1]

# Frozen copies of what released builds created. Never edit these: they are
# what real users have on disk.
LEDGER_V040 = """
CREATE TABLE IF NOT EXISTS cursor (
    source TEXT, session TEXT, size INTEGER, mtime INTEGER, offset INTEGER,
    fingerprint TEXT, state TEXT NOT NULL, PRIMARY KEY (source, session)
);
CREATE TABLE IF NOT EXISTS events (
    source TEXT, session TEXT, id TEXT, minute INTEGER,
    model TEXT, project TEXT, output INTEGER, reasoning INTEGER,
    PRIMARY KEY (source, session, id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS usage (
    minute INTEGER, source TEXT, model TEXT, project TEXT,
    input INTEGER, cache_write INTEGER, cache_read INTEGER,
    output INTEGER, reasoning INTEGER, calls INTEGER,
    PRIMARY KEY (minute, source, model, project)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS paused (source TEXT PRIMARY KEY);
"""
LOCAL_V042 = """
CREATE TABLE IF NOT EXISTS local_turns (
    source TEXT NOT NULL, id TEXT NOT NULL, minute INTEGER NOT NULL,
    model TEXT NOT NULL, project TEXT NOT NULL,
    input INTEGER NOT NULL, cache_write INTEGER NOT NULL, cache_read INTEGER NOT NULL,
    output INTEGER NOT NULL, reasoning INTEGER NOT NULL, calls INTEGER NOT NULL,
    cost_ticks INTEGER, PRIMARY KEY (source, id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS local_turns_minute ON local_turns(minute);
CREATE TABLE IF NOT EXISTS grok_files (
    id TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime INTEGER NOT NULL
) WITHOUT ROWID;
"""
USAGE_ROW = (29_000_000, "codex", "gpt", "demo", 100, 5, 900, 40, 10, 2)


class LedgerUpgradeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Path(self._tmp.name) / "token_ledger.sqlite"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _make(self, *scripts: str, version: int = 0) -> None:
        with closing(sqlite3.connect(self.db)) as db, db:
            for script in scripts:
                db.executescript(script)
            db.execute("INSERT INTO usage VALUES (?,?,?,?,?,?,?,?,?,?)", USAGE_ROW)
            db.execute("INSERT INTO paused VALUES ('claude_code')")
            if version:
                db.execute(f"PRAGMA user_version = {version}")

    def _ledger(self) -> token_ledger.TokenLedger:
        return token_ledger.TokenLedger(self.db, (), grok_sessions=None)

    def _version(self) -> int:
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute("PRAGMA user_version").fetchone()[0]

    def test_released_ledgers_upgrade_and_keep_their_history(self) -> None:
        for scripts in ((LEDGER_V040,), (LEDGER_V040, LOCAL_V042)):
            with self.subTest(tables=len(scripts)):
                self.db.unlink(missing_ok=True)
                self._make(*scripts)
                ledger = self._ledger()
                result = ledger.scan()
                self.assertEqual(ledger.rows(), (token_ledger.UsageRow(*USAGE_ROW),))
                self.assertEqual(result.paused, ())  # no collectors, nothing to pause
                self.assertEqual(self._version(), token_ledger.SCHEMA_VERSION)
                with closing(sqlite3.connect(self.db)) as db:
                    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    self.assertTrue({"usage", "cursor", "local_turns", "grok_files"} <= tables)
                    self.assertEqual(db.execute("SELECT source FROM paused").fetchall(), [("claude_code",)])

    def test_rolled_back_build_reads_a_newer_ledger_without_downgrading_it(self) -> None:
        self._make(LEDGER_V040, LOCAL_V042, version=token_ledger.SCHEMA_VERSION + 5)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("ALTER TABLE usage ADD COLUMN future_field INTEGER DEFAULT 0")
            db.execute("CREATE TABLE future_table (x INTEGER)")
        ledger = self._ledger()
        ledger.scan()
        self.assertEqual(ledger.rows(), (token_ledger.UsageRow(*USAGE_ROW),))
        self.assertEqual(self._version(), token_ledger.SCHEMA_VERSION + 5)

    def test_unreadable_ledger_is_set_aside_and_rebuilt(self) -> None:
        garbage = b"not a database" * 100
        self.db.write_bytes(garbage)
        ledger = self._ledger()
        ledger.scan()
        self.assertEqual(ledger.rows(), ())
        self.assertEqual(self._version(), token_ledger.SCHEMA_VERSION)
        kept = list(self.db.parent.glob("token_ledger.sqlite.corrupt-*"))
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0].read_bytes(), garbage)

    def test_only_two_corrupt_copies_are_kept(self) -> None:
        for stamp in ("20260101000000", "20260102000000", "20260103000000"):
            (self.db.parent / f"token_ledger.sqlite.corrupt-{stamp}").write_bytes(b"x")
        self.db.write_bytes(b"y")
        token_ledger.quarantine(self.db)
        kept = sorted(p.name for p in self.db.parent.glob("token_ledger.sqlite.corrupt-*"))
        self.assertEqual(len(kept), 2)
        self.assertNotIn("token_ledger.sqlite.corrupt-20260101000000", kept)

    def test_a_locked_ledger_is_never_treated_as_corrupt(self) -> None:
        self.assertFalse(token_ledger._is_corruption(sqlite3.OperationalError("database is locked")))
        self.assertTrue(token_ledger._is_corruption(sqlite3.DatabaseError("file is not a database")))
        self.assertFalse(token_ledger._is_corruption(OSError("disk full")))

    def test_schema_changes_come_with_a_version_bump(self) -> None:
        # Editing SCHEMA without a migration would strand existing users.
        current = token_ledger.SCHEMA + token_ledger.local_usage_sources.SCHEMA
        frozen = {1: LEDGER_V040 + LOCAL_V042}
        self.assertIn(token_ledger.SCHEMA_VERSION, frozen,
                      "Add the new schema to `frozen` and a migration in token_ledger._migrate")
        self.assertEqual(" ".join(current.split()), " ".join(frozen[token_ledger.SCHEMA_VERSION].split()))


class SettingsSurvivalTests(unittest.TestCase):
    def test_unreadable_settings_file_falls_back_to_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pet_state.json"
            for content in (b"\xff\xfe\x00garbage", b"{\"skin\": ", b"[1, 2]", b"null", b""):
                with self.subTest(content=content):
                    path.write_bytes(content)
                    with patch.object(pet, "STATE_FILE", path):
                        state = pet.load_state()
                    self.assertIsInstance(state, dict)
                    self.assertEqual(state, pet_settings.normalize_state({}))

    def test_settings_with_wrong_types_from_any_version_still_normalize(self) -> None:
        baseline = pet_settings.normalize_state({})
        for key in baseline:
            for value in (None, 7, "x", [], {}, True, -1.5):
                with self.subTest(key=key, value=value):
                    self.assertIsInstance(pet_settings.normalize_state({**baseline, key: value}), dict)


class ReleaseContractTests(unittest.TestCase):
    """Installed copies update themselves with their own (old) updater code."""

    def test_asset_names_and_install_marker_never_change(self) -> None:
        self.assertEqual(app_update.ZIP_NAME_RE.pattern, r"^GrokUsagePet-v(\d+\.\d+\.\d+)-Windows-x64\.zip$")
        self.assertEqual(app_update.SHA_NAME_RE.pattern, r"^GrokUsagePet-v(\d+\.\d+\.\d+)-Windows-x64\.zip\.sha256$")
        self.assertEqual(app_version.INSTALL_MARKER_NAME, ".grok-usage-pet-install")
        self.assertEqual(app_version.INSTALL_MARKER_VALUE, "grok-usage-pet-portable-v1")

    def test_pack_script_produces_the_layout_old_updaters_expect(self) -> None:
        script = (ROOT / "pack-windows.ps1").read_text(encoding="utf-8")
        self.assertIn('$name = "GrokUsagePet"', script)
        self.assertIn('$artifactName = "$name-v$version-Windows-x64"', script)
        self.assertIn('$checksum = "$zip.sha256"', script)
        self.assertRegex(script, r'Set-Content .*"\.grok-usage-pet-install"\) -Value "grok-usage-pet-portable-v1"')
        self.assertIn('packaging\\windows\\register_watch.ps1', script)
        spec = (ROOT / "GrokUsagePet.spec").read_text(encoding="utf-8")
        self.assertIn("name='GrokUsagePet'", spec)

    def test_watcher_script_keeps_the_interface_old_updaters_call(self) -> None:
        # Old updaters run `<new install>\register_watch.ps1 -Action Enable` after swapping folders.
        script = (ROOT / "packaging" / "windows" / "register_watch.ps1").read_text(encoding="utf-8")
        self.assertRegex(script, r'\[ValidateSet\("Enable", "Disable"\)\]\s*\[string\]\$Action')
        self.assertIn('"GrokUsagePetWatch"', script)
        self.assertIn('"GrokUsagePetLaunch"', script)

    def test_new_build_answers_the_smoke_test_flag(self) -> None:
        # The updater refuses a payload whose `GrokUsagePet.exe --smoke-test` fails.
        source = (ROOT / "pet.py").read_text(encoding="utf-8")
        self.assertIn('"--smoke-test"', source)

    def test_version_strings_stay_plain_semver(self) -> None:
        self.assertRegex(app_version.APP_VERSION, r"^\d+\.\d+\.\d+$")
        self.assertEqual((ROOT / "VERSION").read_text(encoding="utf-8").strip(), app_version.APP_VERSION)


if __name__ == "__main__":
    unittest.main()
