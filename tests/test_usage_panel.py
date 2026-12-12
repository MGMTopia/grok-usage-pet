import itertools
from dataclasses import replace
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pet
import ui_tokens
import usage_panel
from token_ledger import ScanResult, UsageRow
from usage_report import write_report
from usage_stats import UsageView

SCAN = ScanResult(False, (), (), 0, 0)
WEEK = tuple((date(2026, 12, 6) + timedelta(days=n), 1000 * n) for n in range(7))
TWO_TOOLS = (("claude_code", (10, 1, 50, 2)), ("codex", (20, 0, 80, 3)))
WITH_GROK = TWO_TOOLS + (("grok_build", (30, 0, 90, 4)),)
ESTIMATES = {"codex": (10**10, ()), "claude_code": (2 * 10**10, ("unknown-model",))}
SKINS = ("crt-crab", "original", "megumi-kato", "chujiu", "lizhu")


def view(sources=TWO_TOOLS, *, today_spend=(None, 0, 0), cursor=(None, 0, 0), grok_seen=False, has_data=True):
    return UsageView(5000, 4000, 900, WEEK, sources, has_data, SCAN, today_spend, cursor, (None, ()),
                     ESTIMATES, grok_seen)


def spend_for(current, *, capture=False, estimate=False, language="zh-CN"):
    return usage_panel.spend(current, today=True, capture=capture, estimate=estimate, language=language)


class SpendBlockTests(unittest.TestCase):
    def test_claude_and_codex_users_without_estimates_get_no_spend_block(self):
        self.assertIsNone(spend_for(view()))
        self.assertIsNone(spend_for(None))
        self.assertIsNone(spend_for(view(has_data=False), estimate=True))

    def test_estimates_alone_list_only_claude_and_codex(self):
        block = spend_for(view(), estimate=True, language="en")
        self.assertEqual(block.grok, ())
        captions = " ".join(line.caption for line in block.lines)
        self.assertIn("Codex", captions)
        self.assertIn("Claude Code", captions)
        self.assertNotIn("Grok", captions)
        self.assertNotIn("Cursor", captions)

    def test_grok_users_keep_the_group_on_days_without_grok(self):
        for current, capture in ((view(grok_seen=True), False), (view(), True), (view(cursor=(None, 0, 3)), False),
                                 (view(WITH_GROK), False), (view(today_spend=(10**10, 0, 0)), False)):
            block = spend_for(current, capture=capture, language="en")
            self.assertIsNotNone(block)
            self.assertEqual(len(block.grok), 3 if current.today_spend[2] else 2)
            self.assertIn("Grok Build", " ".join(line.caption for line in block.lines))


class CsvHintTests(unittest.TestCase):
    def test_header_hint_asks_for_a_new_export_when_missing_or_old(self):
        today = datetime.now().date()
        cases = ((None, "CSV not imported", True),
                 ((today - timedelta(days=2)).isoformat(), "CSV through ", False),
                 ((today - timedelta(days=9)).isoformat(), "CSV 9 days old", True))
        for last_day, text, due in cases:
            block = spend_for(replace(view(grok_seen=True), csv_last_day=last_day), language="en")
            self.assertTrue(block.csv_hint.startswith(text), block.csv_hint)
            self.assertEqual(block.csv_due, due)
            self.assertTrue(block.grok[-1].caption.startswith("Cursor CSV · "))
        self.assertEqual(spend_for(view(), estimate=True, language="en").csv_hint, "")


class PlanTests(unittest.TestCase):
    def test_blocks_are_stacked_without_overlap_in_every_combination(self):
        for grok_seen, estimate, grok_open, compact, notice in itertools.product((False, True), repeat=5):
            current = view(WITH_GROK if grok_seen else TWO_TOOLS, grok_seen=grok_seen,
                           today_spend=(10**10, 1, 2) if grok_seen else (None, 0, 0))
            block = spend_for(current, estimate=estimate)
            layout = usage_panel.plan(current, spend_block=block, grok_open=grok_open, compact=compact, notice=notice)
            bottom = 0
            for name, top, height in layout.parts:
                self.assertGreaterEqual(top, bottom, (name, layout.parts))
                bottom = top + height
            names = [name for name, _top, _height in layout.parts]
            self.assertEqual(names[-1], "footer")
            self.assertGreaterEqual(layout.height, bottom + usage_panel.BOTTOM_PAD)
            self.assertEqual("trend" in names, not compact)
            self.assertEqual("spend" in names, grok_seen or estimate)
            self.assertEqual("grok_lines" in names, grok_seen and grok_open)

    def test_plain_panel_has_no_gap_above_the_buttons(self):
        layout = usage_panel.plan(view(), spend_block=None, grok_open=False, compact=False, notice=False)
        self.assertEqual([name for name, _top, _height in layout.parts], ["headline", "trend", "sources", "footer"])
        sources_end = layout.top("sources") + layout.parts[2][2]
        self.assertLessEqual(layout.top("footer") - sources_end, usage_panel.GROUP_GAP + 4)

    def test_window_height_follows_the_plan(self):
        app = pet.UsagePet.__new__(pet.UsagePet)
        app._usage_view = view()
        app.usage_state = {"cursor_capture": False, "estimate_cost": False, "day_start": 0}
        app.language = "zh-CN"
        app._usage_error = None
        app._grok_details_open = True
        app._grok_details_compact = False
        block, grok_open, layout = app._usage_layout()
        self.assertIsNone(block)
        self.assertFalse(grok_open)
        self.assertNotIn("spend", [name for name, _top, _height in layout.parts])


class DrawTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tkinter as tk
        try:
            cls.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest(f"Tk unavailable: {exc}")
        cls.root.withdraw()

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def _draw(self, skin, current, block, *, grok_open, language="zh-CN", limit=None):
        import tkinter as tk
        layout = usage_panel.plan(current, spend_block=block, grok_open=grok_open, compact=False, notice=False)
        canvas = tk.Canvas(self.root, width=ui_tokens.PANEL_WIDTH, height=layout.height + 40)
        bounds = (10, ui_tokens.PANEL_WIDTH - 10, 20)
        hits = usage_panel.draw(canvas, skin, bounds, current, layout, spend_block=block, grok_open=grok_open,
                                language=language, notice="", budget_limit=limit, budget_level=80 if limit else 0,
                                muted=False, busy=False, disabled_report=False, hover=None, pressed=None, focus=None)
        return canvas, layout, bounds, hits

    def test_every_item_stays_in_the_panel_and_text_never_overlaps(self):
        for skin_id in SKINS:
            pet.activate_skin(skin_id)
            skin = ui_tokens.theme(pet.style())
            for language, grok_seen, estimate, grok_open, limit in itertools.product(
                    ("zh-CN", "en"), (False, True), (False, True), (False, True), (None, 500_000)):
                # English runs show the longest notes: last Grok record and an old CSV.
                current = view(WITH_GROK if grok_seen else TWO_TOOLS, grok_seen=grok_seen,
                               today_spend=(126 * 10**9, int(language != "en"), 0 if language == "en" else 3)
                               if grok_seen else (None, 0, 0),
                               cursor=(275 * 10**8, 4, 1) if grok_seen else (None, 0, 0))
                current = replace(current, grok_last_minute=29_800_000, grok_unrecorded=12, csv_last_day="2026-08-01")
                block = spend_for(current, capture=grok_seen, estimate=estimate, language=language)
                canvas, layout, (x0, x1, top), hits = self._draw(skin, current, block, grok_open=grok_open,
                                                                language=language, limit=limit)
                case = (skin_id, language, grok_seen, estimate, grok_open, limit)
                texts = []
                for item in canvas.find_all():
                    box = canvas.bbox(item)
                    self.assertGreaterEqual(box[0], x0, case)
                    self.assertLessEqual(box[2], x1, case)
                    self.assertGreaterEqual(box[1], top, case)
                    self.assertLessEqual(box[3], top + layout.height, case)
                    if canvas.type(item) == "text" and canvas.itemcget(item, "text"):
                        texts.append(box)
                for a, b in itertools.combinations(texts, 2):
                    overlap = min(a[2], b[2]) - max(a[0], b[0]) > 1 and min(a[3], b[3]) - max(a[1], b[1]) > 1
                    self.assertFalse(overlap, (case, a, b))
                self.assertEqual("usage:grok_details" in [key for key, *_ in hits], grok_seen, case)
                canvas.destroy()

    def test_claude_and_codex_panel_never_mentions_grok_or_cursor(self):
        pet.activate_skin("crt-crab")
        skin = ui_tokens.theme(pet.style())
        for estimate in (False, True):
            current = view()
            canvas, _layout, _bounds, hits = self._draw(skin, current, spend_for(current, estimate=estimate),
                                                        grok_open=True)
            self.assertNotIn("usage:grok_details", [key for key, *_ in hits])
            texts = " ".join(canvas.itemcget(item, "text") for item in canvas.find_all() if canvas.type(item) == "text")
            self.assertNotIn("Grok", texts)
            self.assertNotIn("Cursor", texts)
            canvas.destroy()


class ReportTests(unittest.TestCase):
    def _report(self, rows, **options):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "usage.html"
            write_report(path, rows, ui_tokens.theme(pet.style()), "en", 0, True, **options)
            return path.read_text(encoding="utf-8").partition('<script id="data"')[0]

    def test_report_for_claude_and_codex_has_no_grok_or_cursor_rows(self):
        minute = int(datetime.now(UTC).timestamp() // 60)
        rows = (UsageRow(minute, "codex", "gpt", "app", 10, 0, 5, 2, 0, 1),
                UsageRow(minute - 2 * 1440, "claude_code", "claude", "site", 10, 0, 5, 2, 0, 1))
        pet.activate_skin("megumi-kato")
        for estimate in (False, True):
            static_html = self._report(rows, estimate=estimate)
            self.assertNotIn("Grok Build", static_html)
            self.assertNotIn("Cursor", static_html)
            self.assertEqual('id="spend-overview"' in static_html, estimate)
        # Fewer than seven days of history open on the seven-day range.
        self.assertIn('<option value="7" selected>', static_html)

    def test_spend_section_follows_the_token_overview(self):
        minute = int(datetime.now(UTC).timestamp() // 60)
        rows = (UsageRow(minute, "codex", "gpt", "app", 10, 0, 5, 2, 0, 1),
                UsageRow(minute, "grok_build", "grok", "cli", 10, 0, 5, 2, 0, 1, 10**9))
        static_html = self._report(rows)
        self.assertLess(static_html.index('id="total-1"'), static_html.index('id="spend-overview"'))
        self.assertLess(static_html.index('id="spend-overview"'), static_html.index('id="trend"'))
        self.assertIn('<details id="grok-source-details">', static_html)


class TokenColorTests(unittest.TestCase):
    def test_token_kinds_use_each_skins_own_chart_colors(self):
        for skin_id in SKINS:
            pet.activate_skin(skin_id)
            colors = ui_tokens.theme(pet.style()).colors
            self.assertEqual(colors["input"], colors["text_muted"], skin_id)
            self.assertEqual(colors["output"], colors["accent"], skin_id)
            self.assertNotIn(colors["cache_write"], (colors["input"], colors["output"]), skin_id)
            self.assertGreaterEqual(ui_tokens.contrast(colors["cache_write"], colors["surface"]), 3, skin_id)


if __name__ == "__main__":
    unittest.main()
