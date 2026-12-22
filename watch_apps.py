#!/usr/bin/env python3
"""Launch the pet when a chosen desktop app is running.

The watcher looks only at process names. It does not read command lines,
window titles, or account files.
"""

from __future__ import annotations

import ctypes
import functools
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_usage as fu  # noqa: E402
import pet_runtime  # noqa: E402

CREATE_NO_WINDOW = 0x08000000
GROK_PROCS = {"grok.exe", "agent.exe"}
CURSOR_PROCS = {"cursor.exe"}
CHATGPT_PROCS = {"chatgpt.exe", "chatgpt"}
CLAUDE_PROCS = {"claude.exe", "claude"}
GROK_MAIN_PROCS = {"grok.exe"}
CURSOR_MAIN_PROCS = {"cursor.exe"}
CHATGPT_MAIN_PROCS = CHATGPT_PROCS
CLAUDE_MAIN_PROCS = CLAUDE_PROCS
DISMISS_NAME = "dismissed.json"
POLL_SECONDS = 2
TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


def dismiss_file() -> Path:
    return pet_runtime.DATA_DIR / DISMISS_NAME


@functools.lru_cache(maxsize=1)
def _toolhelp_api():
    """The Toolhelp functions and entry type, or None where they are missing."""
    try:
        from ctypes import wintypes

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260),
            ]

        # A private handle so these argtypes never leak into other ctypes users.
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel32.CreateToolhelp32Snapshot
        create.argtypes = (wintypes.DWORD, wintypes.DWORD)
        create.restype = wintypes.HANDLE
        entry_ptr = ctypes.POINTER(PROCESSENTRY32W)
        first = kernel32.Process32FirstW
        first.argtypes = (wintypes.HANDLE, entry_ptr)
        first.restype = wintypes.BOOL
        following = kernel32.Process32NextW
        following.argtypes = (wintypes.HANDLE, entry_ptr)
        following.restype = wintypes.BOOL
        close = kernel32.CloseHandle
        close.argtypes = (wintypes.HANDLE,)
        close.restype = wintypes.BOOL
    except (AttributeError, ImportError, OSError, ValueError):
        return None
    return PROCESSENTRY32W, create, first, following, close


def _windows_process_snapshot() -> dict[str, set[int]] | None:
    """Process names and pids from one Toolhelp snapshot, or None if it fails.

    A snapshot takes a few milliseconds, where ``tasklist`` starts a new
    process and can spend over a second of CPU on a busy machine.
    """
    api = _toolhelp_api()
    if api is None:
        return None
    entry_type, create, first, following, close = api
    snapshot = create(TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == INVALID_HANDLE_VALUE:
        return None
    procs: dict[str, set[int]] = {}
    try:
        entry = entry_type()
        entry.dwSize = ctypes.sizeof(entry_type)
        ok = first(snapshot, ctypes.byref(entry))
        if not ok:
            return None
        while ok:
            name = entry.szExeFile.lower()
            if name:
                procs.setdefault(name, set()).add(int(entry.th32ProcessID))
            ok = following(snapshot, ctypes.byref(entry))
    finally:
        close(snapshot)
    return procs


def running_procs() -> dict[str, set[int]]:
    procs: dict[str, set[int]] = {}
    if os.name == "nt":
        snapshot = _windows_process_snapshot()
        if snapshot is not None:
            return snapshot
        try:
            out = subprocess.check_output(
                ["tasklist", "/FO", "CSV", "/NH"],
                creationflags=CREATE_NO_WINDOW,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="ignore",
            )
        except Exception:
            return procs
        for line in out.splitlines():
            if not line.startswith('"'):
                continue
            parts = line.split('","')
            if len(parts) < 2:
                continue
            name = parts[0].strip('"').lower()
            try:
                pid = int(parts[1].strip('"'))
            except ValueError:
                continue
            procs.setdefault(name, set()).add(pid)
        return procs
    try:
        out = subprocess.check_output(["ps", "-ax", "-o", "pid=,comm="], text=True, errors="ignore")
    except Exception:
        return procs
    for line in out.splitlines():
        raw = line.strip()
        if not raw:
            continue
        pid_text, _, rest = raw.partition(" ")
        try:
            pid = int(pid_text)
        except ValueError:
            continue
        name = Path(rest.strip()).name.lower()
        if name:
            procs.setdefault(name, set()).add(pid)
    return procs


def running_names(procs: dict[str, set[int]] | None = None) -> set[str]:
    if procs is None:
        procs = running_procs()
    return {name for name, pids in procs.items() if pids}


def family_pids(procs: dict[str, set[int]], names: set[str]) -> set[int]:
    pids: set[int] = set()
    for name in names:
        pids |= set(procs.get(name) or ())
    return pids


def want_launch(running: set[str]) -> bool:
    if pet_runtime.grok_autostart_on() and running & GROK_PROCS:
        return True
    if pet_runtime.cursor_autostart_on() and running & CURSOR_PROCS:
        return True
    if pet_runtime.chatgpt_autostart_on() and running & CHATGPT_PROCS:
        return True
    if pet_runtime.claude_autostart_on() and running & CLAUDE_PROCS:
        return True
    return False


def load_dismiss() -> dict | None:
    path = dismiss_file()
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def save_dismiss(data: dict) -> None:
    pet_runtime.DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = dismiss_file()
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def mark_dismissed(procs: dict[str, set[int]] | None = None) -> None:
    if procs is None:
        procs = running_procs()
    save_dismiss(
        {
            "dismissed": True,
            "at": time.time(),
            "grok_pids": sorted(family_pids(procs, GROK_MAIN_PROCS)),
            "cursor_pids": sorted(family_pids(procs, CURSOR_MAIN_PROCS)),
            "chatgpt_pids": sorted(family_pids(procs, CHATGPT_MAIN_PROCS)),
            "claude_pids": sorted(family_pids(procs, CLAUDE_MAIN_PROCS)),
        }
    )


def clear_dismissed() -> None:
    path = dismiss_file()
    try:
        path.unlink()
    except OSError:
        pass


def _pid_set(values) -> set[int]:
    pids: set[int] = set()
    for value in values or []:
        try:
            pids.add(int(value))
        except (TypeError, ValueError):
            continue
    return pids


def allow_autostart(
    procs: dict[str, set[int]],
    *,
    dismiss: dict | None = None,
) -> bool:
    """Whether an automatic launch may run. Manual GUI starts do not use this."""
    if not want_launch(running_names(procs)):
        return False
    if dismiss is None:
        dismiss = load_dismiss()
    if not dismiss or not dismiss.get("dismissed"):
        return True
    families = (
        (pet_runtime.grok_autostart_on, GROK_MAIN_PROCS, "grok_pids"),
        (pet_runtime.cursor_autostart_on, CURSOR_MAIN_PROCS, "cursor_pids"),
        (pet_runtime.chatgpt_autostart_on, CHATGPT_MAIN_PROCS, "chatgpt_pids"),
        (pet_runtime.claude_autostart_on, CLAUDE_MAIN_PROCS, "claude_pids"),
    )
    for enabled, names, saved_key in families:
        if not enabled():
            continue
        current = family_pids(procs, names)
        if current and not current <= _pid_set(dismiss.get(saved_key)):
            return True
    return False


def pet_running() -> bool:
    try:
        pid = int(pet_runtime.LOCK_FILE.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        pid = 0
    return pet_runtime.pid_running(pid)


def watch_once() -> bool:
    """One watcher pass. Returns True when it asked for the pet to start."""
    # The pet is already up most of the time, and its lock file is far
    # cheaper to check than the process list, so look there first.
    if pet_running():
        return False
    procs = running_procs()
    if not allow_autostart(procs):
        return False
    pet_runtime.launch_detached()
    return True


def main() -> None:
    log = pet_runtime.DATA_DIR / "watch.log"
    pet_runtime.DATA_DIR.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            watch_once()
        except Exception as exc:
            try:
                with log.open("a", encoding="utf-8") as fh:
                    fh.write(fu.redact_sensitive_text(exc) + "\n")
            except OSError:
                pass
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
