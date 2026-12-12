"""Incremental local token usage collection for Claude Code and Codex."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path, PureWindowsPath
import local_usage_sources

SCAN_BYTES = 64 * 1024 * 1024
MAX_RECORD_BYTES = 8 * 1024 * 1024
CHUNK_BYTES = 64 * 1024
UUID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$", re.I)
ZERO = (0, 0, 0, 0, 0)

SCHEMA = """
CREATE TABLE IF NOT EXISTS cursor (
    source TEXT, session TEXT, size INTEGER, mtime INTEGER, offset INTEGER,
    fingerprint TEXT, state TEXT NOT NULL, PRIMARY KEY (source, session)
);
CREATE TABLE IF NOT EXISTS events (
    source TEXT, session TEXT, id TEXT, minute INTEGER,
    model TEXT, project TEXT, output INTEGER, reasoning INTEGER,
    PRIMARY KEY (source, session, id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS usage (
    minute INTEGER, source TEXT, model TEXT, project TEXT,
    input INTEGER, cache_write INTEGER, cache_read INTEGER,
    output INTEGER, reasoning INTEGER, calls INTEGER,
    PRIMARY KEY (minute, source, model, project)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS paused (source TEXT PRIMARY KEY);
"""


# Bump only with a new migration below. Migrations must stay additive (new
# tables or indexes, never renamed/dropped columns) so an older build that the
# updater rolls back to can still read the database. See docs/DEVELOPMENT.md.
SCHEMA_VERSION = 1
USAGE_COLUMNS = "minute, source, model, project, input, cache_write, cache_read, output, reasoning, calls"


def _migrate(db: sqlite3.Connection) -> None:
    """Bring a ledger from any earlier release up to SCHEMA_VERSION."""
    version = db.execute("PRAGMA user_version").fetchone()[0]
    # v0.4.0-v0.4.2 wrote no version (0). Their tables are a subset of v1, and
    # CREATE ... IF NOT EXISTS fills in whatever is missing.
    db.executescript(SCHEMA)
    db.executescript(local_usage_sources.SCHEMA)
    if version < SCHEMA_VERSION:
        db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    # A newer build may have migrated further before the user rolled back.
    # Its changes are additive, so keep working and never lower the version.


def _is_corruption(exc: BaseException) -> bool:
    # OperationalError covers "database is locked" and similar transient states;
    # those must never cause the file to be set aside.
    return isinstance(exc, sqlite3.DatabaseError) and not isinstance(exc, sqlite3.OperationalError)


def quarantine(database: Path) -> Path | None:
    """Move an unreadable ledger aside so the next scan rebuilds it from the logs."""
    if not database.exists():
        return None
    stamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
    target = database.with_name(f"{database.name}.corrupt-{stamp}")
    database.replace(target)
    for suffix in ("-journal", "-wal", "-shm"):
        database.with_name(database.name + suffix).unlink(missing_ok=True)
    # Keep only the two most recent copies for diagnosis.
    for old in sorted(database.parent.glob(f"{database.name}.corrupt-*"))[:-2]:
        old.unlink(missing_ok=True)
    return target


@dataclass(frozen=True)
class UsageRow:
    minute: int
    source: str
    model: str
    project: str
    input: int
    cache_write: int
    cache_read: int
    output: int
    reasoning: int
    calls: int
    cost_ticks: int | None = None

    @property
    def total(self) -> int:
        return self.input + self.cache_write + self.output


@dataclass(frozen=True)
class SourceFile:
    path: Path
    session: str
    parent: str = ""


@dataclass(frozen=True)
class ScanResult:
    pending: bool
    paused: tuple[str, ...]
    errors: tuple[str, ...]
    unrecognized: int
    inferred_time: int


class Unrecognized(ValueError):
    pass


class FormatChanged(Exception):
    pass


def _object(value: object) -> dict:
    if not isinstance(value, dict):
        raise Unrecognized
    return value


def _string(value: object) -> str:
    if not isinstance(value, str) or not value or len(value) > 4096:
        raise Unrecognized
    return value


def _counter(usage: dict, key: str, *, optional: bool = False) -> int:
    value = usage.get(key, 0 if optional else None)
    if type(value) is not int or not 0 <= value < 2**48:
        raise Unrecognized
    return value


def _hash(*fields: object) -> str:
    return hashlib.sha256(json.dumps(fields, ensure_ascii=True).encode()).hexdigest()


def _label(value: object) -> str:
    return PureWindowsPath(_string(value)).name


def _minute(value: object, mtime: float, state: dict) -> int:
    try:
        timestamp = datetime.fromisoformat(_string(value))
        if timestamp.tzinfo is None:
            raise Unrecognized
        return int(timestamp.timestamp() // 60)
    except (ValueError, OverflowError, OSError):
        state["inferred"] = state.get("inferred", 0) + 1
        return int(mtime // 3600) * 60


def _codex_counts(usage: dict) -> tuple[int, int, int, int, int]:
    read = _counter(usage, "cached_input_tokens", optional=True)
    input_tokens = _counter(usage, "input_tokens")
    output = _counter(usage, "output_tokens")
    reasoning = _counter(usage, "reasoning_output_tokens", optional=True)
    if read > input_tokens or reasoning > output:
        raise Unrecognized
    return input_tokens - read, _counter(usage, "cache_write_input_tokens", optional=True), read, output, reasoning


class ClaudeCodeCollector:
    source_id = "claude_code"
    markers = (b'"usage"', b'"assistant"')

    def __init__(self, config_dir: Path):
        self.root = config_dir / "projects"

    def discover(self):
        files = self.root.glob("**/*.jsonl")
        for path in sorted(files, key=lambda path: (len(path.parts), path)):
            if path.is_symlink():
                continue
            relative = path.relative_to(self.root)
            if len(relative.parts) == 2 and UUID.fullmatch(path.stem):
                yield SourceFile(path, path.stem.lower())
            elif (
                len(relative.parts) == 4 and relative.parts[2] == "subagents"
                and UUID.fullmatch(relative.parts[1]) and path.stem.startswith("agent-")
            ):
                parent = relative.parts[1].lower()
                yield SourceFile(path, f"{parent}:{_hash(path.stem)}", parent)

    def parse(self, row: dict, state: dict, mtime: float):
        if row.get("type") != "assistant":
            return None
        message = _object(row.get("message"))
        if "usage" not in message:
            return None
        usage = _object(message["usage"])
        output = _counter(usage, "output_tokens")
        thinking = _object(usage.get("output_tokens_details", {}))
        reasoning = _counter(thinking, "thinking_tokens", optional=True)
        if reasoning > output:
            raise Unrecognized
        request = row.get("requestId")
        identity = _hash(_string(message.get("id")), "" if request is None else _string(request))
        model = _string(message.get("model"))
        project = _label(row["cwd"]) if "cwd" in row else state.get("project", "")
        counts = (
            _counter(usage, "input_tokens"),
            _counter(usage, "cache_creation_input_tokens", optional=True),
            _counter(usage, "cache_read_input_tokens", optional=True),
            output,
            reasoning,
        )
        state["project"] = project
        return identity, _minute(row.get("timestamp"), mtime, state), model, project, counts


class CodexCollector:
    source_id = "codex"
    markers = (b'"token_count"', b'"turn_context"', b'"session_meta"')

    def __init__(self, config_dir: Path):
        self.root = config_dir / "sessions"

    def discover(self):
        for path in sorted(self.root.glob("**/rollout-*.jsonl")):
            match = UUID.search(path.stem)
            if match and not path.is_symlink():
                yield SourceFile(path, match[0].lower())

    def parse(self, row: dict, state: dict, mtime: float):
        kind = row.get("type")
        if kind == "session_meta":
            state["project"] = _label(_object(row.get("payload")).get("cwd"))
        elif kind == "turn_context":
            state["model"] = _string(_object(row.get("payload")).get("model"))
        elif kind == "event_msg":
            payload = _object(row.get("payload"))
            if payload.get("type") != "token_count" or payload.get("info") is None:
                return None
            info = _object(payload["info"])
            cumulative = _codex_counts(_object(info.get("total_token_usage")))
            previous = state.get("counts", ZERO)
            if tuple(previous) == cumulative:
                return None
            # Cache and reasoning are subsets. Detect resets in the raw totals.
            delta = tuple(new - old for new, old in zip(cumulative, previous))
            if delta[0] + delta[2] < 0 or any(value < 0 for value in delta[1:]):
                delta = _codex_counts(_object(info.get("last_token_usage")))
            if delta[0] < 0 or delta[4] > delta[3]:
                raise Unrecognized
            state["counts"] = cumulative
            try:
                timestamp = _string(row.get("timestamp"))
            except Unrecognized:
                timestamp = None
            # Preserve distinct resets even for events sharing one timestamp.
            time_key = _hash(timestamp) if timestamp is not None else ""
            if time_key != state.get("event_time"):
                state["event_keys"] = {}
                state["missing_time_events"] = 0
            state["event_time"] = time_key
            events_at_time = state.setdefault("event_keys", {})
            total_key = _hash(cumulative)
            if time_key:
                occurrence = events_at_time.get(total_key, 0) + 1
                events_at_time[total_key] = occurrence
            else:
                occurrence = state.get("missing_time_events", 0) + 1
                state["missing_time_events"] = occurrence
            identity = _hash(time_key, total_key, occurrence)
            return identity, _minute(timestamp, mtime, state), state.get("model", ""), state.get("project", ""), delta
        return None


def local_collectors():
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    codex = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    return ClaudeCodeCollector(claude), CodexCollector(codex)


def _fingerprint(file, offset: int) -> str:
    file.seek(0)
    prefix = file.read(min(offset, 1024))
    file.seek(max(0, offset - 1024))
    suffix = file.read(min(offset, 1024))
    return hashlib.sha256(prefix + suffix).hexdigest()


def _record(db, collector, source_file, row, state, mtime):
    parsed = collector.parse(row, state, mtime)
    if parsed is None:
        return
    identity, minute, model, project, counts = parsed
    source = collector.source_id
    if source_file.parent:
        parent = db.execute(
            "SELECT state FROM cursor WHERE source = ? AND session = ?", (source, source_file.parent)
        ).fetchone()
        if parent:
            project = json.loads(parent[0]).get("project") or project
    key = source, source_file.session, identity
    previous = db.execute(
        "SELECT minute, model, project, output, reasoning FROM events WHERE source=? AND session=? AND id=?",
        key,
    ).fetchone()
    if previous:
        if source != "claude_code" or counts[3] <= previous[3]:
            return
        minute, model, project, old_output, old_reasoning = previous
        counts = (0, 0, 0, counts[3] - old_output, max(0, counts[4] - old_reasoning))
        db.execute(
            "UPDATE events SET output = output + ?, reasoning = reasoning + ? WHERE source=? AND session=? AND id=?",
            (counts[3], counts[4], *key),
        )
    else:
        db.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (*key, minute, model, project, *counts[3:]))
    db.execute(
        """INSERT INTO usage VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT DO UPDATE SET input=input+excluded.input, cache_write=cache_write+excluded.cache_write,
        cache_read=cache_read+excluded.cache_read, output=output+excluded.output,
        reasoning=reasoning+excluded.reasoning, calls=calls+excluded.calls""",
        (minute, source, model, project, *counts, int(previous is None)),
    )


def _read_file(db, collector, source_file, budget, cancelled):
    key = collector.source_id, source_file.session
    previous = db.execute("SELECT * FROM cursor WHERE source=? AND session=?", key).fetchone()
    with source_file.path.open("rb") as file:
        info = os.fstat(file.fileno())
        size, mtime_ns = info.st_size, info.st_mtime_ns
        offset, state = 0, {}
        if previous:
            _, _, old_size, old_mtime, old_offset, fingerprint, old_state = previous
            identity = [info.st_dev, info.st_ino]
            saved = json.loads(old_state)
            if saved.get("file") == identity:
                if size == old_size and mtime_ns == old_mtime:
                    if not saved.get("pending"):
                        return 0, False, 0, 0
                    offset, state = old_offset, saved
                elif size > old_size and _fingerprint(file, old_offset) == fingerprint:
                    offset, state = old_offset, saved

        file.seek(offset)
        read = 0
        finished = False
        bad_before, inferred_before = state.get("bad", 0), state.get("inferred", 0)
        while read < budget and not cancelled():
            # Retain only a bounded record. Drain oversized lines in resumable chunks.
            limit = CHUNK_BYTES if state.get("skipping") else MAX_RECORD_BYTES + 1
            part = file.readline(min(limit, budget - read))
            read += len(part)
            if not part:
                finished = True
                break
            if state.get("skipping"):
                offset = file.tell()
                if not part.endswith(b"\n"):
                    continue
                candidate = state.pop("skipping") == "candidate"
                if not candidate:
                    continue
                state["bad"] = state.get("bad", 0) + 1
            elif not part.endswith(b"\n"):
                if len(part) > MAX_RECORD_BYTES:
                    state["skipping"] = "candidate" if any(m in part for m in collector.markers) else "ignored"
                    offset = file.tell()
                    continue
                finished = file.tell() >= size
                break
            elif any(marker in part for marker in collector.markers):
                offset = file.tell()
                try:
                    row = _object(json.loads(part))
                    _record(db, collector, source_file, row, state, info.st_mtime)
                except (ValueError, RecursionError):
                    state["bad"] = state.get("bad", 0) + 1
            else:
                offset = file.tell()
                continue

            state["candidates"] = state.get("candidates", 0) + 1
            bad = state.get("bad", 0)
            if bad > 50 and bad * 5 > state["candidates"]:
                raise FormatChanged(state["bad"] - bad_before)

        pending = not finished and offset < size
        state["pending"] = pending
        state["file"] = [info.st_dev, info.st_ino]
        db.execute(
            "INSERT OR REPLACE INTO cursor VALUES (?, ?, ?, ?, ?, ?, ?)",
            (*key, size, mtime_ns, offset, _fingerprint(file, offset), json.dumps(state)),
        )
        return read, pending, state.get("bad", 0) - bad_before, state.get("inferred", 0) - inferred_before


class TokenLedger:
    def __init__(self, database: Path, collectors=None, *, grok_sessions: Path | None = None):
        self.database = Path(database)
        self.grok_sessions = local_usage_sources.grok_root() if collectors is None else grok_sessions
        self.collectors = local_collectors() if collectors is None else tuple(collectors)
        self._checked = False

    def scan(self, byte_budget: int = SCAN_BYTES, *, cancelled=lambda: False) -> ScanResult:
        if cancelled():
            return ScanResult(False, (), (), 0, 0)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        try:
            return self._scan(byte_budget, cancelled)
        except sqlite3.DatabaseError as exc:
            if not _is_corruption(exc):
                raise
            quarantine(self.database)
            return self._scan(byte_budget, cancelled)

    def _scan(self, byte_budget: int, cancelled) -> ScanResult:
        paused, errors = [], []
        pending, bad, inferred = False, 0, 0
        with closing(sqlite3.connect(self.database)) as db, db:
            if not self._checked:
                check = db.execute("PRAGMA quick_check").fetchone()
                if not check or check[0] != "ok":
                    raise sqlite3.DatabaseError("database disk image is malformed")
                self._checked = True
            _migrate(db)
            db.execute("BEGIN IMMEDIATE")
            if self.grok_sessions is not None and not cancelled():
                pending, bad, failed = local_usage_sources.scan_grok(db, self.grok_sessions, byte_budget, cancelled)
                if failed:
                    errors.append("grok_build")
            for index, collector in enumerate(self.collectors):
                if cancelled():
                    break
                source = collector.source_id
                if db.execute("SELECT 1 FROM paused WHERE source=?", (source,)).fetchone():
                    paused.append(source)
                    continue
                # Leave room for the other source during first scans.
                budget = byte_budget // (len(self.collectors) - index)
                if budget <= MAX_RECORD_BYTES:
                    raise ValueError("Scan budget per source must exceed the maximum record size")
                db.execute("SAVEPOINT source_scan")
                source_pending, source_bad, source_inferred = False, 0, 0
                try:
                    for source_file in collector.discover():
                        if cancelled() or budget <= 0:
                            source_pending = True
                            break
                        try:
                            read, more, unknown, fallback = _read_file(db, collector, source_file, budget, cancelled)
                        except FileNotFoundError:
                            # A CLI may archive a session between discovery and open.
                            continue
                        budget -= read
                        byte_budget -= read
                        source_pending |= more
                        source_bad += unknown
                        source_inferred += fallback
                except FormatChanged as exc:
                    db.execute("ROLLBACK TO source_scan")
                    db.execute("INSERT INTO paused VALUES (?)", (source,))
                    paused.append(source)
                    bad += exc.args[0]
                except sqlite3.Error:
                    raise
                except Exception:
                    db.execute("ROLLBACK TO source_scan")
                    errors.append(source)
                else:
                    pending |= source_pending
                    bad += source_bad
                    inferred += source_inferred
                finally:
                    db.execute("RELEASE source_scan")
        return ScanResult(pending, tuple(paused), tuple(errors), bad, inferred)

    def rows(self, start_minute: int | None = None) -> tuple[UsageRow, ...]:
        if not self.database.is_file():
            return ()
        # Read-only so the UI cannot recreate a database while data is being cleared.
        with closing(sqlite3.connect(self.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            start = -2**63 if start_minute is None else start_minute
            rows = []
            if "usage" in tables:
                rows.extend(UsageRow(*row) for row in db.execute(
                    f"SELECT {USAGE_COLUMNS} FROM usage WHERE minute >= ?", (start,)))
            if "local_turns" in tables:
                rows.extend(UsageRow(*row) for row in db.execute(
                    """SELECT minute, source, model, project, input, cache_write, cache_read,
                       output, reasoning, calls, cost_ticks FROM local_turns WHERE minute >= ?""", (start,)))
            return tuple(sorted(rows, key=lambda row: row.minute))

    def earliest_minute(self) -> int | None:
        if not self.database.is_file():
            return None
        with closing(sqlite3.connect(self.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            earliest = []
            if "usage" in tables:
                earliest.append(db.execute("SELECT min(minute) FROM usage").fetchone()[0])
            if "local_turns" in tables:
                earliest.append(db.execute("SELECT min(minute) FROM local_turns").fetchone()[0])
            return min((minute for minute in earliest if minute is not None), default=None)

    def latest_minute(self, source: str) -> int | None:
        """Newest recorded Grok Build turn, so the panel can say how old it is."""
        if not self.database.is_file():
            return None
        with closing(sqlite3.connect(self.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='local_turns'").fetchone():
                return None
            return db.execute("SELECT max(minute) FROM local_turns WHERE source=?", (source,)).fetchone()[0]

    def spend_summary(self) -> tuple[int | None, int, int]:
        """All-time Grok recorded ticks, unpriced Grok turns, and Cursor turns."""
        if not self.database.is_file():
            return None, 0, 0
        with closing(sqlite3.connect(self.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='local_turns'").fetchone():
                return None, 0, 0
            # Sum in Python so extremely large histories cannot overflow SQLite's integer SUM.
            known = None
            missing = cursor = 0
            for source, cost in db.execute("SELECT source, cost_ticks FROM local_turns"):
                if source == "cursor_ide":
                    cursor += 1
                elif source == "grok_build":
                    if cost is None:
                        missing += 1
                    else:
                        known = (known or 0) + cost
            return known, missing, cursor


def usage_day(minute: int, day_start: int = 0, zone: tzinfo | None = None) -> date:
    local = datetime.fromtimestamp(minute * 60, UTC).astimezone(zone)
    return (local - timedelta(hours=day_start)).date()


def daily_totals(rows, day_start: int = 0, zone: tzinfo | None = None) -> dict[date, int]:
    days = defaultdict(int)
    for row in rows:
        days[usage_day(row.minute, day_start, zone)] += row.total
    return dict(days)
