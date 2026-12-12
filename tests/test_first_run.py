import io
import tempfile
import tkinter
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import first_run


class FirstRunTests(unittest.TestCase):
    def test_discovers_folders_and_commands_without_reading_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            codex = home / "codex-config"
            codex.mkdir()
            roaming = home / "roaming"
            (roaming / "Cursor").mkdir(parents=True)
            with patch.object(first_run.Path, "home", return_value=home), patch.dict(
                first_run.os.environ, {"CODEX_HOME": str(codex), "APPDATA": str(roaming)}, clear=True
            ), patch.object(first_run.shutil, "which", side_effect=lambda name: str(home / name) if name == "claude" else None):
                self.assertEqual(first_run.detected_tools(), ("Codex", "Claude Code", "Cursor"))


class FirstRunFlowTests(unittest.TestCase):
    """The guide appears once, saves the choice and never comes back."""

    def setUp(self):
        import pet
        import tkinter as tk

        try:
            tk.Tk().destroy()
        except tk.TclError as exc:
            raise unittest.SkipTest(f"Tk unavailable: {exc}")
        self.pet = pet
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.state_file = self.root / "pet_state.json"
        patches = (
            patch.object(pet, "STATE_FILE", self.state_file),
            patch.object(pet, "DATA_DIR", self.root),
            patch.object(pet.UsagePet, "_start_panel_refreshes"),
        )
        self.refreshes = [p.start() for p in patches][-1]
        for p in patches:
            self.addCleanup(p.stop)

    def _launch(self, switches=None):
        created = []
        real = self.pet.tk.BooleanVar

        def record(*args, **kwargs):
            var = real(*args, **kwargs)
            created.append(var)
            return var

        # The app logs its start-up steps to stdout (pet.log when installed).
        with patch.object(self.pet.tk, "BooleanVar", side_effect=record), redirect_stdout(io.StringIO()):
            app = self.pet.UsagePet()
            self.addCleanup(self._close, app)
            app.root.update()
        dialog = getattr(app, "_onboarding_dialog", None)
        return app, dialog, created

    @staticmethod
    def _close(app):
        try:
            app.quit(keep_data=False, mark_dismissed=False)
        except tkinter.TclError:
            pass  # already closed by the test

    def _buttons(self, widget):
        for child in widget.winfo_children():
            if child.winfo_class() == "Button":
                yield child
            yield from self._buttons(child)

    def test_apply_saves_the_choice_and_later_launches_skip_the_guide(self):
        app, dialog, variables = self._launch()
        self.assertTrue(app._onboarding_pending)
        self.assertTrue(dialog is not None and dialog.winfo_exists())
        self.refreshes.assert_not_called()
        quota, usage, clock = variables[-3:]
        quota.set(False)
        usage.set(True)
        clock.set(False)
        apply = next(button for button in self._buttons(dialog) if button.cget("text") in ("应用选择", "Apply"))
        apply.invoke()

        self.assertFalse(app._onboarding_pending)
        self.assertFalse(dialog.winfo_exists())
        self.refreshes.assert_called_once()
        saved = self.pet.load_state()
        self.assertTrue(self.state_file.is_file())
        self.assertFalse(any(saved["enabled"].values()))
        self.assertFalse(any(saved["modules"]["clock"]["enabled"].values()))
        self.assertTrue(saved["modules"]["usage"]["enabled"])
        app.quit(keep_data=False, mark_dismissed=False)

        again, guide, _variables = self._launch()
        self.assertFalse(again._onboarding_pending)
        self.assertIsNone(guide)
        self.assertEqual(self.refreshes.call_count, 2)

    def test_closing_the_guide_keeps_defaults_and_does_not_ask_again(self):
        app, dialog, _variables = self._launch()
        defaults = dict(app.enabled)
        dialog._theme_close_action()
        self.assertFalse(app._onboarding_pending)
        self.assertTrue(self.state_file.is_file())
        self.assertEqual(self.pet.load_state()["enabled"], defaults)
        app.quit(keep_data=False, mark_dismissed=False)
        again, guide, _variables = self._launch()
        self.assertFalse(again._onboarding_pending)
        self.assertIsNone(guide)
