import tempfile
import unittest
from pathlib import Path

from cursor_spend import HISTORY_SNAPSHOT, SNAPSHOT, import_export, load_history, load_spend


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

    def test_loads_old_summary_and_keeps_only_statistical_columns_on_reimport(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / SNAPSHOT).write_text('[ ["2026-12-11", [0, 0, 2]] ]', encoding="utf-8")
            self.assertEqual(load_history(root).entries, ())
            source = root / "usage.csv"
            source.write_text('Date,Kind,Model,Total Tokens,Cost,Email\n'
                              '2026-12-11T11:36:04Z,Included,grok-bot-default,"159,100",Included,private@example.test\n'
                              '2026-12-11T11:35:03Z,Credit,alias,,Free,private@example.test\n', encoding="utf-8")
            target = root / HISTORY_SNAPSHOT
            imported = import_export(source, target)
            self.assertEqual(imported.days, load_spend(root / SNAPSHOT))
            self.assertEqual(imported.entries, (("2026-12-11 11:36:04", "Included", "grok-bot-default", 159100, None, "Included"),
                                                ("2026-12-11 11:35:03", "Credit", "alias", None, None, "Free")))
            self.assertEqual(load_history(root), imported)
            self.assertNotIn("private", target.read_text(encoding="utf-8"))
