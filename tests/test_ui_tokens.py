import unittest
from types import SimpleNamespace
from unittest.mock import patch

import pet
import ui_kit
import ui_tokens


class UsageThemeTests(unittest.TestCase):
    def test_builtin_palettes_keep_text_and_data_legible(self):
        for manifest in sorted(pet.SKINS_DIR.glob("*/pet.json")):
            with self.subTest(skin=manifest.parent.name):
                raw = pet.load_skin_spec(manifest.parent.name)
                skin = ui_tokens.theme(pet.resolve_theme(raw.get("theme")))
                colors = skin.colors
                for key in ("text", "text_strong", "text_muted", "accent", "ok", "warn", "danger"):
                    self.assertGreaterEqual(ui_tokens.contrast(colors[key], colors["surface"]), 4.5, key)
                    self.assertGreaterEqual(ui_tokens.contrast(colors[key + "_inner"], colors["surface_inner"]), 4.5, key)
                self.assertGreaterEqual(ui_tokens.contrast(colors["accent_text"], colors["accent_fill"]), 4.5)
                self.assertGreaterEqual(ui_tokens.contrast(colors["tip_text"], colors["tip_surface"]), 4.5)
                self.assertGreaterEqual(ui_tokens.contrast(colors["text_muted"], colors["surface"]), 5.5)
                self.assertGreaterEqual(ui_tokens.contrast(colors["text_muted_inner"], colors["surface_inner"]), 5.5)
                self.assertGreaterEqual(ui_tokens.contrast(colors["data_text"], colors["surface"]), 6)
                self.assertGreaterEqual(ui_tokens.contrast(colors["data_text_inner"], colors["surface_inner"]), 6)
                for label in ("input", "cache_write", "output", *ui_tokens.SOURCE_NAMES):
                    self.assertGreaterEqual(ui_tokens.contrast(colors[label], colors["surface"]), 3, label)
                self.assertIn(f"--surface: {colors['surface']};", ui_tokens.css_variables(skin))

    def test_megumi_uses_warm_white_type_on_berry_surfaces(self):
        style = pet.resolve_theme(pet.load_skin_spec("megumi-kato")["theme"])
        skin = ui_tokens.theme(style)
        colors = skin.colors
        for key in ("text", "text_strong", "data_text", "data_text_inner", "tip_text", "accent_text"):
            self.assertEqual(colors[key].upper(), "#FFF7F2", key)
        self.assertEqual(colors["surface"].upper(), "#4D2336")
        self.assertGreaterEqual(ui_tokens.contrast(colors["text"], colors["surface"]), 12)
        self.assertGreaterEqual(ui_tokens.contrast(colors["accent_text"], colors["accent_fill"]), 5.5)
        self.assertGreaterEqual(ui_tokens.contrast(colors["warn"], colors["surface"]), 7)
        self.assertNotEqual(colors["warn"], colors["danger"])
        self.assertIn("--color-scheme: dark;", ui_tokens.css_variables(skin))

    def test_tooltip_delay(self):
        self.assertFalse(ui_kit.tooltip_ready(0.399))
        self.assertTrue(ui_kit.tooltip_ready(0.4))

    def test_canvas_focus_ring_contrasts_with_both_control_states(self):
        for skin_id in ("crt-crab", "megumi-kato", "chujiu", "original"):
            skin = ui_tokens.theme(pet.resolve_theme(pet.load_skin_spec(skin_id)["theme"]))
            for selected in (False, True):
                with self.subTest(skin=skin_id, selected=selected):
                    rectangles = []
                    canvas = SimpleNamespace(
                        create_rectangle=lambda *box, **style: rectangles.append((box, style)),
                        create_text=lambda *args, **kwargs: None,
                    )
                    ui_kit.panel_button(canvas, skin, (0, 0, 80, 24), "Tab", False, False, True, selected=selected)
                    (body, base), (inset, ring) = rectangles
                    self.assertEqual(body, (0, 0, 80, 24))
                    self.assertEqual(inset, (3, 3, 77, 21))
                    self.assertGreaterEqual(ui_tokens.contrast(ring["outline"], base["fill"]), 4.5)

    def test_all_hover_tips_wait_but_keyboard_details_open_immediately(self):
        app = pet.UsagePet.__new__(pet.UsagePet)
        app.language = "en"
        app._hover_since = 1.0
        app._keyboard_tip = None
        app._usage_view = SimpleNamespace()
        app._busy = False
        app.snap = pet.visual_smoke_snapshot()
        for key in ("cx", "tmr_toggle", "tab:clock", "usage:comparison"):
            with self.subTest(key=key):
                app._hover = key
                with patch.object(pet.time, "monotonic", return_value=1.399):
                    self.assertEqual(app._reset_lines(), [])
                with patch.object(pet.time, "monotonic", return_value=1.401):
                    self.assertTrue(app._reset_lines())
        app._keyboard_tip = "cx"
        with patch.object(pet.time, "monotonic", return_value=1.0):
            self.assertTrue(app._reset_lines())
