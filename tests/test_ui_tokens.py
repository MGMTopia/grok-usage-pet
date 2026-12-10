import unittest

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
                self.assertGreaterEqual(ui_tokens.contrast(colors["accent_text"], colors["accent_inner"]), 4.5)
                self.assertGreaterEqual(ui_tokens.contrast(colors["tip_text"], colors["tip_surface"]), 4.5)
                for label in ("input", "cache_write", "output", *ui_tokens.SOURCE_NAMES):
                    self.assertGreaterEqual(ui_tokens.contrast(colors[label], colors["surface"]), 3, label)
                self.assertIn(f"--surface: {colors['surface']};", ui_tokens.css_variables(skin))

    def test_tooltip_delay(self):
        self.assertFalse(ui_kit.tooltip_ready(0.399))
        self.assertTrue(ui_kit.tooltip_ready(0.4))
