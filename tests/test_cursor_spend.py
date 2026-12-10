import tempfile
import unittest
from pathlib import Path

from cursor_spend import import_export, load_spend


class CursorSpendTests(unittest.TestCase):
    def test_replaces_snapshot_and_keeps_only_aggregate_costs(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "usage.csv"
            snapshot = Path(folder) / "spend.json"
            header = "Date,Kind,Cost,User,Cloud Agent ID\n"
            priced = "2026-09-01T23:32:00-02:30,Usage-based,$0.125,private@example.test,private-id\n"
            included = "2026-09-02T12:00:00Z,Included,-,private@example.test,private-id\n"
            source.write_text(header + priced + included, encoding="utf-8-sig")
            import_export(source, snapshot)
            self.assertEqual(load_spend(snapshot), (("2026-09-02", (1250000000, 1, 1)),))
            for sensitive in ("private", "23:32"):
                self.assertNotIn(sensitive, snapshot.read_text(encoding="utf-8"))

            source.write_text(header + included, encoding="utf-8")
            import_export(source, snapshot)
            self.assertEqual(load_spend(snapshot), (("2026-09-02", (0, 0, 1)),))

            source.write_text("Date,Amount\n2026-09-02,1\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                import_export(source, snapshot)
            self.assertEqual(load_spend(snapshot), (("2026-09-02", (0, 0, 1)),))
