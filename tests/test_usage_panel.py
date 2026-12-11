import itertools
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


def view(sources=TWO_TOOLS, *, spend=(None, 0, 0), cursor_cost=None, cursor_imported=False, has_data=True):
    return UsageView(5000, 4000, 900, WEEK, sources, has_data, SCAN, spend, cursor_cost, cursor_imported)


class GrokGroupTests(unittest.TestCase):
    def test_claude_and_codex_users_do_not_see_grok_or_cursor(self):
        self.assertEqual(usage_panel.grok_lines(view(), capture=False, language="zh-CN"), ())
        self.assertEqual(usage_panel.grok_lines(None, capture=False, language="zh-CN"), ())

    def test_group_lists_only_sources_with_something_to_say(self):
        lines = usage_panel.grok_lines(view(WITH_GROK, spend=(126_000_000_000, 1, 0)), capture=False, language="en")
        self.assertEqual([line.caption for line in lines], ["Terminal · 1 missing cost"])
        self.assertEqual(lines[0].amount, "USD 12.60")

        lines = usage_panel.grok_lines(view(), capture=True, language="en")
        self.assertEqual([line.caption for line in lines], ["Cursor desktop · nothing recorded yet"])

        lines = usage_panel.grok_lines(view(spend=(10**10, 0, 3), cursor_cost=2 * 10**10, cursor_imported=True),
                                       capture=True, language="en")
        captions = [line.caption for line in lines]
        self.assertEqual(captions[0], "Terminal")
        self.assertEqual(captions[1], "Cursor desktop · recorded turns 3, no cost")
        self.assertEqual(captions[2], "Cursor CSV")
        self.assertIn("not added", captions[3])
        self.assertFalse(any("Legacy" in caption or "旧" in caption for caption in captions))

    def test_collapsed_summary_only_shows_an_unambiguous_amount(self):
        self.assertEqual(usage_panel.grok_summary(view(spend=(10**10, 0, 0)), "en"), "Terminal · USD 1.00")
        both = view(spend=(10**10, 0, 0), cursor_cost=10**10, cursor_imported=True)
        self.assertEqual(usage_panel.grok_summary(both, "en"), "")


class PlanTests(unittest.TestCase):
    def test_blocks_are_stacked_without_overlap_in_every_combination(self):
        for sources, grok_open, compact, estimate, notice in itertools.product(
                (TWO_TOOLS, WITH_GROK), (False, True), (False, True), (False, True), (False, True)):
            current = view(sources, spend=(10**10, 1, 2), cursor_cost=10**10, cursor_imported=True)
            grok = usage_panel.grok_lines(current, capture=True, language="zh-CN")
            layout = usage_panel.plan(current, grok=grok, grok_open=grok_open, compact=compact,
                                      estimate=estimate, notice=notice)
            bottom = 0
            for name, top, height in layout.parts:
                self.assertGreaterEqual(top, bottom, (name, layout.parts))
                bottom = top + height
            self.assertEqual(layout.parts[-1][0], "footer")
            self.assertGreaterEqual(layout.height, bottom + usage_panel.BOTTOM_PAD)
            self.assertEqual("trend" in dict((n, t) for n, t, _ in layout.parts), not compact)

    def test_panel_without_grok_has_no_gap_for_it(self):
        plain = usage_panel.plan(view(), grok=(), grok_open=False, compact=False, estimate=False, notice=False)
        names = [name for name, _top, _height in plain.parts]
        self.assertEqual(names, ["headline", "trend", "sources", "footer"])
        sources_end = plain.top("sources") + plain.parts[2][2]
        self.assertLessEqual(plain.top("footer") - sources_end, usage_panel.GROUP_GAP + 4)

    def test_window_height_follows_the_plan(self):
        app = pet.UsagePet.__new__(pet.UsagePet)
        app._usage_view = view()
        app.usage_state = {"cursor_capture": False, "estimate_cost": False}
        app.language = "zh-CN"
        app._usage_error = None
        app._grok_details_open = True
        app._grok_details_compact = False
        _grok, grok_open, layout = app._usage_layout()
        self.assertFalse(grok_open)
        self.assertNotIn("grok", [name for name, _top, _height in layout.parts])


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

    def test_every_item_stays_in_the_panel_and_text_never_overlaps(self):
        import tkinter as tk
        for skin_id in ("crt-crab", "original", "megumi-kato", "chujiu"):
            pet.activate_skin(skin_id)
            skin = ui_tokens.theme(pet.style())
            for language, sources, grok_open, estimate, limit in itertools.product(
                    ("zh-CN", "en"), (TWO_TOOLS, WITH_GROK), (False, True), (False, True), (None, 500_000)):
                current = view(sources, spend=(126 * 10**9, 1, 3), cursor_cost=275 * 10**8, cursor_imported=True)
                grok = usage_panel.grok_lines(current, capture=True, language=language)
                layout = usage_panel.plan(current, grok=grok, grok_open=grok_open, compact=False,
                                          estimate=estimate, notice=False)
                canvas = tk.Canvas(self.root, width=ui_tokens.PANEL_WIDTH, height=layout.height + 40)
                x0, x1, top = 10, ui_tokens.PANEL_WIDTH - 10, 20
                hits = usage_panel.draw(
                    canvas, skin, (x0, x1, top), current, layout, grok=grok, grok_open=grok_open,
                    language=language, notice="", budget_limit=limit, budget_level=80 if limit else 0,
                    muted=False, estimate_line=("今日 API 估算（非账单）", "USD 1.77") if estimate else None,
                    busy=False, disabled_report=False, hover=None, pressed=None, focus=None)
                case = (skin_id, language, sources is WITH_GROK, grok_open, estimate, limit)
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
                keys = [key for key, *_ in hits]
                self.assertEqual("usage:grok_details" in keys, True)
                canvas.destroy()

    def test_claude_and_codex_panel_has_no_grok_button(self):
        import tkinter as tk
        pet.activate_skin("crt-crab")
        skin = ui_tokens.theme(pet.style())
        current = view()
        layout = usage_panel.plan(current, grok=(), grok_open=False, compact=False, estimate=False, notice=False)
        canvas = tk.Canvas(self.root, width=320, height=400)
        hits = usage_panel.draw(canvas, skin, (10, 310, 0), current, layout, grok=(), grok_open=False,
                                language="zh-CN", notice="", budget_limit=None, budget_level=0, muted=False,
                                estimate_line=None, busy=False, disabled_report=False,
                                hover=None, pressed=None, focus=None)
        self.assertNotIn("usage:grok_details", [key for key, *_ in hits])
        texts = " ".join(canvas.itemcget(item, "text") for item in canvas.find_all() if canvas.type(item) == "text")
        self.assertNotIn("Grok", texts)
        self.assertNotIn("Cursor", texts)
        canvas.destroy()


class ReportTests(unittest.TestCase):
    def test_report_for_claude_and_codex_has_no_grok_or_cursor_section(self):
        minute = int(datetime.now(UTC).timestamp() // 60)
        rows = (UsageRow(minute, "codex", "gpt", "app", 10, 0, 5, 2, 0, 1),
                UsageRow(minute - 2 * 1440, "claude_code", "claude", "site", 10, 0, 5, 2, 0, 1))
        pet.activate_skin("megumi-kato")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "usage.html"
            write_report(path, rows, ui_tokens.theme(pet.style()), "en", 0, True)
            static_html = path.read_text(encoding="utf-8").partition('<script id="data"')[0]
        self.assertNotIn("Grok Build", static_html)
        self.assertNotIn("Cursor", static_html)
        # Fewer than seven days of history open on the seven-day range.
        self.assertIn('<option value="7" selected>', static_html)

    def test_grok_section_follows_the_main_figures(self):
        minute = int(datetime.now(UTC).timestamp() // 60)
        rows = (UsageRow(minute, "codex", "gpt", "app", 10, 0, 5, 2, 0, 1),
                UsageRow(minute, "grok_build", "grok", "cli", 10, 0, 5, 2, 0, 1, 10**9))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "usage.html"
            write_report(path, rows, ui_tokens.theme(pet.style()), "en", 0, True)
            static_html = path.read_text(encoding="utf-8").partition('<script id="data"')[0]
        self.assertLess(static_html.index('id="sources"'), static_html.index("<h2>Grok Build</h2>"))
        self.assertLess(static_html.index("<h2>Grok Build</h2>"), static_html.index('id="heatmap"'))


class TokenColorTests(unittest.TestCase):
    def test_token_kinds_use_each_skins_own_chart_colors(self):
        for skin_id in ("crt-crab", "original", "megumi-kato", "chujiu"):
            pet.activate_skin(skin_id)
            colors = ui_tokens.theme(pet.style()).colors
            self.assertEqual(colors["input"], colors["text_muted"], skin_id)
            self.assertEqual(colors["output"], colors["accent"], skin_id)
            self.assertNotIn(colors["cache_write"], (colors["input"], colors["output"]), skin_id)
            self.assertGreaterEqual(ui_tokens.contrast(colors["cache_write"], colors["surface"]), 3, skin_id)


if __name__ == "__main__":
    unittest.main()
