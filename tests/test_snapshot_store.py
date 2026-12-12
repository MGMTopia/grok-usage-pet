import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import snapshot_store
from snapshot_store import write_snapshot_files, write_text_atomic


class AtomicWriteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def leftovers(self, folder: Path):
        return [path.name for path in folder.iterdir() if path.name.endswith(".tmp")]

    def test_creates_folders_and_writes_utf8_with_lf(self):
        target = self.root / "nested" / "state.json"
        write_text_atomic(target, "额度\nline two\n")
        self.assertEqual(target.read_bytes(), "额度\nline two\n".encode("utf-8"))
        self.assertEqual(self.leftovers(target.parent), [])

    def test_replaces_an_existing_file_completely(self):
        target = self.root / "state.json"
        target.write_text("old content that is longer than the new one", encoding="utf-8")
        write_text_atomic(target, "new")
        self.assertEqual(target.read_text(encoding="utf-8"), "new")

    def test_failed_write_keeps_the_old_file_and_removes_the_temp_file(self):
        target = self.root / "state.json"
        target.write_text("last good", encoding="utf-8")
        with patch.object(snapshot_store.os, "replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                write_text_atomic(target, "half written")
        self.assertEqual(target.read_text(encoding="utf-8"), "last good")
        self.assertEqual(self.leftovers(self.root), [])

    def test_snapshot_files_are_readable_json_and_one_line_summary(self):
        snap = {"sources": {"codex": {"status": "ok", "label": "五小时"}}}
        write_snapshot_files(self.root, snap, "Codex 5h 40%")
        self.assertEqual(json.loads((self.root / "usage.json").read_text(encoding="utf-8")), snap)
        self.assertIn("五小时", (self.root / "usage.json").read_text(encoding="utf-8"))
        self.assertEqual((self.root / "usage.txt").read_text(encoding="utf-8"), "Codex 5h 40%\n")
        self.assertEqual(self.leftovers(self.root), [])


class LogRotationTests(unittest.TestCase):
    def test_large_log_moves_aside_and_small_log_stays(self):
        import pet

        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "pet.log"
            log.write_text("x" * 20, encoding="utf-8")
            pet.rotate_log(log, limit=50)
            self.assertEqual(log.read_text(encoding="utf-8"), "x" * 20)
            log.write_text("y" * 60, encoding="utf-8")
            (Path(directory) / "pet.log.1").write_text("older", encoding="utf-8")
            pet.rotate_log(log, limit=50)
            self.assertFalse(log.exists())
            self.assertEqual((Path(directory) / "pet.log.1").read_text(encoding="utf-8"), "y" * 60)
            pet.rotate_log(log, limit=50)  # missing log is fine

if __name__ == "__main__":
    unittest.main()
