"""The background watcher stays light, and hook paths have one owner."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class WatcherImportTests(unittest.TestCase):
    def test_watcher_loads_without_the_pet_window_or_tk(self) -> None:
        code = (
            "import sys; sys.path.insert(0, sys.argv[1]); import watch_apps; "
            "print(sorted(m for m in ('pet', 'tkinter', 'settings_window', 'pet_motion') if m in sys.modules))"
        )
        out = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT)],
                             capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(out.stdout.strip(), "[]")

    def test_hook_paths_and_commands_live_only_in_pet_runtime(self) -> None:
        import pet
        import pet_runtime

        # Patching one of these on pet would silently miss pet_runtime and
        # touch the real hook files, so pet must not keep its own copy.
        for name in ("HOOK_FILE", "CURSOR_HOOK_FILE", "hook_command", "launcher_bat",
                     "cursor_hook_command", "launch_detached", "pid_running"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(pet, name))
                self.assertTrue(hasattr(pet_runtime, name))


if __name__ == "__main__":
    unittest.main()
