import tempfile
import unittest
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
