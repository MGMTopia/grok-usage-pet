"""Local-only tool discovery for the first-run guide."""

import os
import shutil
from pathlib import Path


def detected_tools() -> tuple[str, ...]:
    home = Path.home()
    cursor = Path(os.environ["APPDATA"]) / "Cursor" if os.environ.get("APPDATA") else home / ".cursor"
    tools = (
        ("Codex", "codex", Path(os.environ.get("CODEX_HOME") or home / ".codex")),
        ("Claude Code", "claude", Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude")),
        ("Grok Build", "grok", Path(os.environ.get("GROK_HOME") or home / ".grok")),
        ("Cursor", "cursor", cursor),
    )
    return tuple(name for name, command, folder in tools if folder.is_dir() or shutil.which(command))
