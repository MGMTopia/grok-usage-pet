"""Behaviour of the settings window: open, change, save and close.

The window has no Save or Cancel button: each control applies and saves
its change at once, and closing the window keeps what was already applied.
These tests pin that behaviour so the window can be moved out of pet.py.
"""

from __future__ import annotations

import io
import json
import tempfile
import tkinter as tk
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import pet

SECTIONS = ("appearance", "clock", "quota", "usage", "startup", "update", "uninstall")


class SettingsWindowTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            tk.Tk().destroy()
        except tk.TclError as exc:
            raise unittest.SkipTest(f"Tk unavailable: {exc}")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.state_file = root / "pet_state.json"
        # An existing state file means this is not a first run, so no guide.
        self.state_file.write_text(json.dumps({"skin": "crt-crab", "language": "zh-CN"}), encoding="utf-8")
        patches = (
            mock.patch.object(pet, "STATE_FILE", self.state_file),
            mock.patch.object(pet, "DATA_DIR", root),
            mock.patch.object(pet.UsagePet, "_start_panel_refreshes"),
            mock.patch.object(pet.UsagePet, "_check_update_now"),
        )
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        with redirect_stdout(io.StringIO()):
            self.app = pet.UsagePet()
            self.app.root.update()
        self.addCleanup(self._close)

    def _close(self) -> None:
        try:
            self.app.quit(keep_data=False, mark_dismissed=False)
        except tk.TclError:
            pass

    # helpers -----------------------------------------------------------------

    def _open(self) -> tk.Toplevel:
        with redirect_stdout(io.StringIO()):
            self.app.open_settings()
            self.app.root.update()
        win = self.app._settings
        self.assertTrue(win is not None and win.winfo_exists())
        return win

    def _saved(self) -> dict:
        return json.loads(self.state_file.read_text(encoding="utf-8"))

    def _widgets(self, widget, cls: str):
        for child in widget.winfo_children():
            if child.winfo_class() == cls:
                yield child
            yield from self._widgets(child, cls)

    def _settings_toplevels(self) -> list:
        title = "v" + pet.APP_VERSION
        return [w for w in self.app.root.winfo_children()
                if isinstance(w, tk.Toplevel) and w.winfo_exists() and title in w.title()]

    def _click_switch(self, win, section: str, text: str) -> None:
        self._choose(self._combo(win, 0), section)
        label = next(w for w in self._widgets(win, "Label") if text in str(w.cget("text"))
                     and w.master.winfo_children()[0].winfo_class() == "Canvas")
        with redirect_stdout(io.StringIO()):
            label.event_generate("<ButtonRelease-1>")
            self.app.root.update()

    def _combo(self, win, index: int):
        return list(self._widgets(win, "TCombobox"))[index]

    def _choose(self, combo, label: str) -> None:
        values = list(combo.cget("values"))
        combo.current(values.index(label))
        with redirect_stdout(io.StringIO()):
            combo.event_generate("<<ComboboxSelected>>")
            self.app.root.update()

    def _close_window(self, win) -> None:
        win._theme_close_action()
        self.app.root.update()

    # open --------------------------------------------------------------------

    def test_open_shows_every_section_and_the_version(self) -> None:
        win = self._open()
        self.assertIn(pet.APP_VERSION, win.title())
        category = self._combo(win, 0)
        self.assertEqual(len(category.cget("values")), len(SECTIONS))
        self.assertEqual(category.get(), "形象")
        self.assertEqual(set(self.app._skin_chips), {str(s["id"]) for s in pet.list_skins()})
        self.assertEqual(set(self.app._clock_vars), {"time", "timer"})
        self.assertTrue(self.app._enabled_vars)

    def test_opening_twice_reuses_one_window(self) -> None:
        first = self._open()
        second = self._open()
        self.assertIs(first, second)
        self.assertEqual(len(self._settings_toplevels()), 1)

    def test_reopening_shows_the_current_state(self) -> None:
        win = self._open()
        key = next(iter(self.app._enabled_vars))
        self.app.enabled[key] = not self.app._enabled_vars[key].get()
        self.app.check_updates = not self.app._check_updates_var.get()
        self.assertIs(self._open(), win)
        self.assertEqual(self.app._enabled_vars[key].get(), self.app.enabled[key])
        self.assertEqual(self.app._check_updates_var.get(), self.app.check_updates)

    # change and save ------------------------------------------------------------

    def test_quota_switch_applies_and_saves_at_once(self) -> None:
        win = self._open()
        before = self.app.enabled["cx"]
        self._click_switch(win, "额度板块", "Codex")
        self.assertEqual(self.app.enabled["cx"], not before)
        self.assertEqual(self._saved()["enabled"]["cx"], not before)
        self.assertEqual(self._saved()["modules"]["quota"]["enabled"]["cx"], not before)

    def test_clock_switch_applies_and_saves_at_once(self) -> None:
        win = self._open()
        before = self.app.clock_enabled.get("timer", True)
        self._click_switch(win, "时钟板块", "闹钟与秒表")
        self.assertEqual(self.app.clock_enabled["timer"], not before)
        self.assertEqual(self._saved()["modules"]["clock"]["enabled"]["timer"], not before)

    def test_update_switch_saves_without_checking(self) -> None:
        win = self._open()
        before = self.app.check_updates
        self._click_switch(win, "更新", "启动后检查 GitHub 新版本")
        self.assertEqual(self.app.check_updates, not before)
        self.assertEqual(self._saved()["check_updates"], not before)
        self.app._check_update_now.assert_not_called()

    def test_day_start_dropdown_saves(self) -> None:
        win = self._open()
        self._choose(self._combo(win, 0), "Token 用量")
        day_start = next(c for c in self._widgets(win, "TCombobox") if "3:00" in c.cget("values"))
        self._choose(day_start, "3:00")
        self.assertEqual(self.app.usage_state["day_start"], 3)
        self.assertEqual(self._saved()["modules"]["usage"]["day_start"], 3)

    def test_language_change_rebuilds_the_window_in_place(self) -> None:
        win = self._open()
        self._choose(self._combo(win, 0), "时钟板块")
        self._choose(self._combo(win, 1), pet.LANGUAGE_NAMES["en"])
        new = self.app._settings
        self.assertIsNot(new, win)
        self.assertFalse(win.winfo_exists())
        self.assertTrue(new.winfo_exists())
        self.assertEqual(self.app.language, "en")
        self.assertEqual(self._saved()["language"], "en")
        self.assertIn("Settings", new.title())
        self.assertEqual(self.app._settings_category, "clock")
        self.assertEqual(len(self._settings_toplevels()), 1)

    def test_picking_a_skin_switches_and_saves(self) -> None:
        win = self._open()
        self.app._skin_chips["original"].invoke()
        for _ in range(5):
            self.app.root.after(30)
            self.app.root.update()
        self.assertEqual(self.app.skin_id, "original")
        self.assertEqual(self._saved()["skin"], "original")
        self.assertFalse(self.app._skin_switching)
        self.assertFalse(win.winfo_exists())
        self.assertTrue(self.app._settings_is_open())

    # close (there is no cancel) ---------------------------------------------------

    def test_close_keeps_applied_changes_and_saves_nothing_else(self) -> None:
        win = self._open()
        self._click_switch(win, "额度板块", "Codex")
        saved = self._saved()
        self._close_window(win)
        self.assertFalse(self.app._settings_is_open())
        self.assertIs(self.app._front_parent(), self.app.root)
        self.assertEqual(self._saved(), saved)

    def test_reopen_after_close_builds_a_new_window_on_the_last_section(self) -> None:
        win = self._open()
        self._choose(self._combo(win, 0), "更新")
        self._close_window(win)
        again = self._open()
        self.assertIsNot(again, win)
        self.assertEqual(self._combo(again, 0).get(), "更新")
        self.assertEqual(len(self._settings_toplevels()), 1)


if __name__ == "__main__":
    unittest.main()
