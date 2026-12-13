"""The animation tick repaints the panel only when what it shows changes."""

from __future__ import annotations

import io
import tempfile
import tkinter as tk
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import pet


class DrawFrameTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            tk.Tk().destroy()
        except tk.TclError as exc:
            raise unittest.SkipTest(f"Tk unavailable: {exc}")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        patches = (
            mock.patch.object(pet, "STATE_FILE", root / "pet_state.json"),
            mock.patch.object(pet, "DATA_DIR", root),
            mock.patch.object(pet.UsagePet, "_start_panel_refreshes"),
        )
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        with redirect_stdout(io.StringIO()):
            self.app = pet.UsagePet(preview_snapshot=pet.visual_smoke_snapshot())
            self.app.root.update()
        self.addCleanup(self._close)
        self.canvas = self.app.canvas

    def _close(self) -> None:
        try:
            self.app.quit(keep_data=False, mark_dismissed=False)
        except tk.TclError:
            pass

    def _overlay(self) -> tuple[int, ...]:
        return self.canvas.find_withtag(pet.OVERLAY_TAG)

    def _show(self, panel: str) -> None:
        self.app.pinned = True
        self.app.info_panel = panel
        self.app._apply_layout()
        self.app.draw()

    def test_quiet_ticks_keep_the_panel_and_sprite_items(self) -> None:
        self._show("quota")
        self.assertFalse(self.app._overlay_live)
        overlay = self._overlay()
        sprite = self.app._sprite_item
        self.assertTrue(overlay)
        for _ in range(5):
            self.app._draw_frame()
        self.assertEqual(self._overlay(), overlay)
        self.assertEqual(self.app._sprite_item, sprite)
        self.assertEqual(self.canvas.find_all()[0], sprite, "the sprite stays below the panel")

    def test_state_changes_and_the_safety_net_repaint(self) -> None:
        self._show("quota")
        overlay = self._overlay()
        self.app._hover = "tab:quota"
        self.app._draw_frame()
        self.assertNotEqual(self._overlay(), overlay)

        overlay = self._overlay()
        later = self.app._overlay_drawn_at + pet.OVERLAY_MAX_AGE_S + 0.01
        with mock.patch.object(pet.time, "monotonic", return_value=later):
            self.app._draw_frame()
        self.assertNotEqual(self._overlay(), overlay)

    def test_loading_bars_repaint_on_every_tick(self) -> None:
        self.app.snap = None
        self._show("quota")
        self.assertTrue(self.app._overlay_live)
        overlay = self._overlay()
        self.app._draw_frame()
        self.assertNotEqual(self._overlay(), overlay)

    def test_idle_clock_repaints_once_a_second(self) -> None:
        self.app.clock_enabled = {"time": True}
        with mock.patch.object(pet.time, "time", return_value=1_800_000_000.2):
            self._show("clock")
            overlay = self._overlay()
            self.app._draw_frame()
            self.assertEqual(self._overlay(), overlay)
        with mock.patch.object(pet.time, "time", return_value=1_800_000_001.2):
            self.app._draw_frame()
        self.assertNotEqual(self._overlay(), overlay)

    def test_collapsed_pet_only_touches_the_sprite(self) -> None:
        self.app.pinned = False
        self.app._hover_open = False
        self.app._apply_layout()
        self.app.draw()
        self.assertEqual(self._overlay(), ())
        sprite = self.app._sprite_item
        with mock.patch.object(self.canvas, "delete", wraps=self.canvas.delete) as delete:
            self.app._draw_frame()
        delete.assert_not_called()
        self.assertEqual(self.app._sprite_item, sprite)


if __name__ == "__main__":
    unittest.main()
