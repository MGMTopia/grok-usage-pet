"""Offline Grok Build history and accepted Cursor desktop usage events."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path, PureWindowsPath

from localization import tr

SCHEMA = """
CREATE TABLE IF NOT EXISTS local_turns (
    source TEXT NOT NULL, id TEXT NOT NULL, minute INTEGER NOT NULL,
    model TEXT NOT NULL, project TEXT NOT NULL,
    input INTEGER NOT NULL, cache_write INTEGER NOT NULL, cache_read INTEGER NOT NULL,
    output INTEGER NOT NULL, reasoning INTEGER NOT NULL, calls INTEGER NOT NULL,
    cost_ticks INTEGER, PRIMARY KEY (source, id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS local_turns_minute ON local_turns(minute);
CREATE TABLE IF NOT EXISTS grok_files (
    id TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime INTEGER NOT NULL
) WITHOUT ROWID;
"""
MAX_FILE_BYTES = 8 * 1024 * 1024


# Days after the last imported CSV entry before the panel asks for a new export.
CSV_STALE_DAYS = 7
# Cursor dashboard page with the "Export CSV" button; opened in the browser.
CURSOR_EXPORT_URL = "https://cursor.com/dashboard?tab=usage"


def usage_group(source: str) -> str:
    """Grok Build's desktop source (formerly Cursor) and its CSV rows count as Grok Build.

    Grok Bot rows from the same export keep their own group: separate quota.
    """
    return "grok_build" if source in ("cursor_ide", "cursor_csv") else source


def format_cost(ticks: int | None, *, compact: bool = False) -> str:
    if ticks is None:
        return "—"
    amount = Decimal(ticks).scaleb(-10)
    if compact and amount >= Decimal("0.01"):
        return f"USD {amount:,.2f}"
    whole, decimal = f"{amount:.10f}".split(".")
    return f"USD {whole}.{decimal.rstrip('0').ljust(2, '0')}"


def spend_overview(language, terminal, csv_cost, estimates, *, estimate_today: bool):
    """Use the same source and amount order in the desktop panel and report."""
    for source in ("codex", "claude_code", "grok_build"):
        ticks, unpriced = estimates.get(source, (None, ()))
        if source == "grok_build" and estimate_today:
            if terminal is None:
                key, caption, ticks = "spend_terminal_empty_today", "今日终端暂无金额", None
            else:
                key, caption, ticks = "spend_terminal_today", "今日终端花费", terminal
        elif source == "grok_build" and terminal is not None and csv_cost is not None:
            key, caption, ticks = "spend_split", "按来源列出", None
        elif source == "grok_build" and terminal is not None:
            key, caption, ticks = "spend_recorded", "终端历史累计", terminal
        elif source == "grok_build" and csv_cost is not None:
            key, caption, ticks = "spend_csv", "CSV 导入范围", csv_cost
        elif ticks is not None:
            if estimate_today:
                key, caption = "spend_estimated_today", "今日 API 估算"
            else:
                key, caption = "spend_estimated_history", "历史 API 估算"
            status = tr(language, f"usage.{key}", caption)
            if unpriced:
                status += tr(language, "usage.spend_partial_suffix", "（部分）")
            yield source, status, ticks
            continue
        elif unpriced:
            key, caption = "spend_unpriced", "缺少模型价格"
        else:
            key, caption = "spend_missing", "无本机金额"
        yield source, tr(language, f"usage.{key}", caption), ticks


def grok_root() -> Path:
    return Path(os.environ.get("GROK_HOME") or Path.home() / ".grok") / "sessions"


def _digest(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=True).encode()).hexdigest()


def _counter(row, key, default=0):
    number = row.get(key, default)
    if type(number) is not int or not 0 <= number < 2**48:
        raise ValueError(key)
    return number


def _timestamp(value) -> datetime:
    if not isinstance(value, str) or len(value) > 50:
        raise ValueError("timestamp")
    timestamp = datetime.fromisoformat(value)
    if timestamp.tzinfo is None:
        raise ValueError("timezone")
    return timestamp.astimezone(UTC)


def _label(value) -> str:
    return value[:120] if isinstance(value, str) else ""


def _insert(db, source, identity, minute, model, project, counts, cost):
    db.execute(
        """INSERT INTO local_turns VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(source, id) DO UPDATE SET cost_ticks=excluded.cost_ticks
        WHERE local_turns.cost_ticks IS NULL AND excluded.cost_ticks IS NOT NULL""",
        (source, identity, minute, model, project, *counts, cost),
    )


def _grok_turn(db, row, project):
    timestamp = _timestamp(row.get("endedAt"))
    minute = int(timestamp.timestamp() // 60)
    read = _counter(row, "cachedReadTokens")
    write = _counter(row, "cacheCreationTokens")
    output = _counter(row, "outputTokens", None)
    reasoning = _counter(row, "reasoningTokens")
    uncached = _counter(row, "inputTokens", None) - read - write
    if uncached < 0 or reasoning > output:
        raise ValueError("token breakdown")
    counts = (uncached, write, read, output, reasoning, _counter(row, "modelCalls", 1))
    by_model = row.get("modelUsage")
    model = "Multiple models" if isinstance(by_model, dict) and len(by_model) > 1 else _label(row.get("primaryModelId"))
    cost = None if row.get("costUsdTicks") is None else _counter(row, "costUsdTicks", None)
    # Forks copy previously recorded turns with the same end time and counters.
    identity = _digest(timestamp.isoformat(), model, counts)
    _insert(db, "grok_build", identity, minute, model, project, counts, cost)


def grok_unrecorded_sessions(root: Path | None) -> int:
    """Sessions newer than the last one with usage.json that have none.

    Newer Grok Build releases stopped writing per-turn usage, so their
    sessions leave nothing to count; only folder names and times are read.
    """
    if root is None or not root.is_dir():
        return 0
    try:
        sessions = [(path.stat().st_mtime, (path / "usage.json").is_file())
                    for path in root.glob("*/*") if path.is_dir() and not path.is_symlink()]
    except OSError:
        return 0
    last = max((mtime for mtime, recorded in sessions if recorded), default=None)
    return sum(1 for mtime, recorded in sessions if not recorded and (last is None or mtime > last))


def terminal_note(language, last_minute: int | None, unrecorded: int, *, short: bool = False) -> str:
    """Say why Grok Build terminal usage stops instead of only showing "no records"."""
    if not unrecorded:
        return ""
    if last_minute is None:
        return tr(language, "usage.grok_unrecorded", "{count} 个会话没有用量记录", count=unrecorded)
    when = datetime.fromtimestamp(last_minute * 60, UTC).astimezone()
    day = f"{when.month}-{when.day}" if short else when.date().isoformat()
    return tr(language, "usage.grok_last_record", "最近记录 {day}，之后 {count} 个会话没有用量记录",
              day=day, count=unrecorded)


def csv_note(language, last_day: str | None, today: date, *, short: bool = False) -> tuple[str, bool]:
    """Where the imported Cursor CSV stops, and whether it is due for a new export.

    Grok Build and Grok Bot keep no per-turn tokens on this PC, so the CSV
    exported from the Cursor dashboard is their only record.
    """
    if not last_day:
        return tr(language, "usage.csv_missing", "未导入 · 到 Cursor 官网导出"), True
    try:
        last = date.fromisoformat(last_day[:10])
    except ValueError:
        return tr(language, "usage.csv_imported", "已导入"), False
    shown = f"{last.month}-{last.day}" if short else last.isoformat()
    age = (today - last).days
    if age > CSV_STALE_DAYS:
        return tr(language, "usage.csv_stale", "截至 {day}，已 {days} 天未更新", day=shown, days=age), True
    return tr(language, "usage.csv_through", "截至 {day}", day=shown), False


def scan_grok(db, root: Path, budget: int, cancelled) -> tuple[bool, int, bool]:
    """Keep recorded turns after the CLI rotates, rewinds or removes a session."""
    invalid = 0
    failed = False
    for path in sorted(root.glob("*/*/usage.json")):
        if cancelled():
            return True, invalid, failed
        if path.is_symlink() or path.parent.is_symlink() or path.parent.parent.is_symlink():
            continue
        key = _digest(path.parent.parent.name, path.parent.name)
        try:
            info = path.stat()
            signature = (info.st_size, info.st_mtime_ns)
            old = db.execute("SELECT size, mtime FROM grok_files WHERE id=?", (key,)).fetchone()
            if old == signature:
                continue
            if info.st_size > MAX_FILE_BYTES:
                invalid += 1
                continue
            if info.st_size > budget:
                return True, invalid, failed
            with path.open("rb") as file:
                raw = file.read(info.st_size + 1)
            budget -= len(raw)
            if len(raw) != info.st_size:
                continue
            turns = json.loads(raw).get("turns")
            if not isinstance(turns, list):
                raise ValueError("turns")
        except FileNotFoundError:
            continue
        except OSError:
            failed = True
            continue
        except (AttributeError, ValueError, RecursionError):
            invalid += 1
            continue
        # The parent folder name encodes cwd. Keep only its final component.
        project = _label(re.split(r"%2f|%5c", path.parent.parent.name, flags=re.IGNORECASE)[-1])
        for turn in turns:
            if cancelled():
                return True, invalid, failed
            try:
                if not isinstance(turn, dict):
                    raise ValueError("turn")
                _grok_turn(db, turn, project)
            except (ValueError, OverflowError, OSError):
                invalid += 1
        db.execute("INSERT OR REPLACE INTO grok_files VALUES (?, ?, ?)", (key, *signature))
    return False, invalid, failed


def record_cursor(database: Path, payload: dict, allowed) -> bool:
    """Record numeric stop data. Conversation identifiers stay hashed."""
    if not isinstance(payload, dict) or payload.get("hook_event_name") != "stop":
        return False
    conversation = payload.get("conversation_id")
    generation = payload.get("generation_id")
    if not all(isinstance(key, str) and 0 < len(key) <= 200 for key in (conversation, generation)):
        return False
    usage = payload.get("usage", payload.get("token_usage", payload))
    if not isinstance(usage, dict):
        return False
    try:
        counts = (_counter(usage, "input_tokens", None), _counter(usage, "cache_write_tokens"),
                  _counter(usage, "cache_read_tokens"), _counter(usage, "output_tokens", None),
                  _counter(usage, "reasoning_tokens"), 1)
    except ValueError:
        return False
    if not any(counts[:4]) or counts[4] > counts[3] or not allowed():
        return False
    roots = payload.get("workspace_roots")
    workspace = roots[0] if isinstance(roots, list) and roots and isinstance(roots[0], str) else ""
    project = _label(PureWindowsPath(workspace).name)
    minute = int(datetime.now(UTC).timestamp() // 60)
    with closing(sqlite3.connect(database, timeout=2)) as db, db:
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        if not allowed():
            return False
        _insert(db, "cursor_ide", _digest(conversation, generation), minute, _label(payload.get("model")),
                project, counts, None)
    return True


def cursor_hook(database: Path, allowed) -> None:
    """Handle Cursor's redirected stdin even in windowed Windows builds."""
    if not allowed():
        return
    try:
        stream = sys.stdin.buffer if sys.stdin is not None else None
        if stream is None and os.name == "nt":
            import ctypes
            import msvcrt

            get_handle = ctypes.windll.kernel32.GetStdHandle
            get_handle.restype = ctypes.c_void_p
            handle = get_handle(-10)
            if handle not in (None, ctypes.c_void_p(-1).value):
                stream = os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY), "rb")
        if stream is not None:
            raw = stream.read(2 * 1024 * 1024 + 1)
            if len(raw) <= 2 * 1024 * 1024:
                record_cursor(database, json.loads(raw), allowed)
    except (OSError, ValueError, RecursionError, sqlite3.Error):
        pass
