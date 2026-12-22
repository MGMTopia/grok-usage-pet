"""Process, launch and autostart helpers shared by the pet and its watcher.

watch_apps.py imports this module instead of pet.py, so the background
watcher does not load the Tk window code. Nothing here imports tkinter.
The pet reaches these names as ``pet_runtime.<name>``; patch them here.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import cursor_hooks
import fetch_usage as fu
from pet_settings import normalize_state

DATA_DIR = fu.data_dir()
LOCK_FILE = DATA_DIR / "pet.lock"
STATE_FILE = DATA_DIR / "pet_state.json"


def read_state(path: Path) -> dict:
    raw: dict = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # ValueError also covers UnicodeDecodeError from a half-written or
            # binary file; a broken settings file must never stop the pet starting.
            loaded = {}
        if isinstance(loaded, dict):
            raw = loaded
    return normalize_state(raw)


def desktop_autostart_on(kind: str, state: dict | None = None) -> bool:
    system = (read_state(STATE_FILE) if state is None else state).get("system") or {}
    return bool(system.get(f"autostart_{kind}"))


def chatgpt_autostart_on() -> bool:
    return desktop_autostart_on("chatgpt")


def claude_autostart_on() -> bool:
    return desktop_autostart_on("claude")


HOOK_FILE = fu.grok_home() / "hooks" / "usage-pet.json"
CURSOR_HOOK_FILE = Path.home() / ".cursor" / "hooks.json"
GROK_HOOK_MARKER = "grok-usage-pet"


def pid_running(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not handle:
                return False
            try:
                buf = ctypes.create_unicode_buffer(260)
                size = wintypes.DWORD(260)
                ok = ctypes.windll.kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
                name = buf.value.lower() if ok else ""
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
            return "python" in name or "grokusagepet" in name
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200


def spawn_kwargs() -> dict:
    kwargs: dict = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
        "cwd": str(fu.install_dir()),
    }
    if os.name == "nt":
        kwargs["creationflags"] = (
            CREATE_NO_WINDOW
            | DETACHED_PROCESS
            | CREATE_NEW_PROCESS_GROUP
            | 0x01000000  # CREATE_BREAKAWAY_FROM_JOB
        )
    else:
        kwargs["start_new_session"] = True
    return kwargs


def gui_command() -> tuple[str, list[str]]:
    if fu.is_frozen():
        exe = str(Path(sys.executable).resolve())
        return exe, [exe]
    python = Path(sys.executable)
    if os.name == "nt":
        pythonw = python.with_name("pythonw.exe")
        if pythonw.exists():
            python = pythonw
    script = str((fu.resource_dir() / "pet.py").resolve())
    return str(python), [str(python), script]


def hook_command() -> str:
    _target, args = gui_command()
    parts = args + ["--hook"]
    if os.name == "nt":
        return " ".join(f'"{part}"' for part in parts)
    return " ".join(shlex.quote(part) for part in parts)


def launch_task_name() -> str:
    return "GrokUsagePetKawaiiLaunch" if fu.pack_id() == "kawaii" else "GrokUsagePetLaunch"


def launch_detached() -> None:
    import watch_apps

    procs = watch_apps.running_procs()
    if not watch_apps.allow_autostart(procs):
        return
    watch_apps.clear_dismissed()
    if os.name == "nt":
        flags = CREATE_NO_WINDOW
        ran = subprocess.run(
            ["schtasks", "/Run", "/TN", launch_task_name()],
            capture_output=True,
            creationflags=flags,
        )
        if ran.returncode == 0:
            return
    _target, args = gui_command()
    subprocess.Popen(args, **spawn_kwargs())


def launcher_bat() -> Path | None:
    if os.name != "nt":
        return None
    bat = fu.install_dir() / "start_pet.bat"
    return bat if bat.exists() else None


def _grok_hook_payload(command: str) -> dict:
    return {
        "managedBy": GROK_HOOK_MARKER,
        "hooks": {
            "SessionStart": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": command,
                            "timeout": 15,
                        }
                    ],
                }
            ]
        }
    }


def _is_our_grok_hook_payload(payload: object, command: str | None = None) -> bool:
    if not isinstance(payload, dict):
        return False
    if command is None:
        command = str(launcher_bat().resolve()) if launcher_bat() else hook_command()
    expected = _grok_hook_payload(command)
    if payload == expected:
        return True
    legacy = dict(expected)
    legacy.pop("managedBy", None)
    return payload == legacy


def cursor_hook_command() -> str:
    bat = launcher_bat()
    if bat is not None:
        return str(bat.resolve())
    return hook_command()


def grok_autostart_on() -> bool:
    if not HOOK_FILE.exists():
        return False
    try:
        return _is_our_grok_hook_payload(json.loads(HOOK_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return False


def cursor_autostart_on() -> bool:
    return cursor_hooks.is_enabled(CURSOR_HOOK_FILE, cursor_hook_command())
