"""Local usage module and its background worker."""

from __future__ import annotations

import queue
import sqlite3
import threading
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path

import cursor_spend
import local_usage_sources
from info_modules import ModulePermission, ModuleRefreshResult, ModuleSpec
from local_usage_sources import usage_group
from token_ledger import ScanResult, TokenLedger, UsageRow
from ui_tokens import Theme
from usage_report import write_report
from usage_csv import write_csv
from usage_pricing import combine_estimates, estimate_by_source

DATABASE = "token_ledger.sqlite"
REPORT = Path("report") / "usage.html"
REFRESH_MS = 300_000


def format_tokens(count: int) -> str:
    if count < 1000:
        return str(count)
    for scale, suffix in ((10**9, "B"), (10**6, "M"), (10**3, "k")):
        if count >= scale - scale // 2000:
            value = count / scale
            decimals = max(0, 3 - len(str(max(1, int(value)))))
            text = f"{value:.{decimals}f}"
            return (text.rstrip("0").rstrip(".") if "." in text else text) + suffix
    return str(count)


@dataclass(frozen=True)
class UsageView:
    today: int
    yesterday_so_far: int
    cache_read: int
    days: tuple[tuple[date, int], ...]
    sources: tuple[tuple[str, tuple[int, int, int, int]], ...]
    has_data: bool
    scan: ScanResult
    today_spend: tuple[int | None, int, int] = (None, 0, 0)
    cursor_summary: tuple[int | None, int, int] = (None, 0, 0)
    estimate: tuple[int | None, tuple[str, ...]] = (None, ())
    source_estimates: dict[str, tuple[int | None, tuple[str, ...]]] = field(default_factory=dict)
    # Grok Build is installed on this PC, even if it was not used today.
    grok_seen: bool = False
    # Newest Grok Build terminal turn and newer sessions that recorded no usage.
    grok_last_minute: int | None = None
    grok_unrecorded: int = 0
    # Last day (UTC) in the imported Cursor CSV, the only record of Grok Build and Grok Bot tokens.
    csv_last_day: str | None = None


def summarize(rows: tuple[UsageRow, ...], earliest: int | None, scan: ScanResult, day_start: int,
              *, now: datetime | None = None, zone: tzinfo | None = None,
              cursor_summary: tuple[int | None, int, int] = (None, 0, 0),
              estimate: bool = False) -> UsageView:
    now = (now or datetime.now(UTC)).astimezone(zone)
    today = (now - timedelta(hours=day_start)).date()
    yesterday = today - timedelta(days=1)
    clock_offset = (now.hour - day_start) % 24, now.minute
    days: dict[date, int] = defaultdict(int)
    sources = defaultdict(lambda: [0, 0, 0, 0])
    previous = 0
    today_rows = []
    terminal_cost = None
    terminal_unpriced = desktop_turns = 0
    for row in rows:
        wall_time = datetime.fromtimestamp(row.minute * 60, UTC).astimezone(zone)
        day = (wall_time - timedelta(hours=day_start)).date()
        days[day] += row.total
        if day == today:
            if row.source == "grok_build":
                if row.cost_ticks is None:
                    terminal_unpriced += 1
                else:
                    terminal_cost = (terminal_cost or 0) + row.cost_ticks
            elif row.source == "cursor_ide":
                desktop_turns += row.calls
            if estimate:
                today_rows.append(row)
            source_totals = sources[usage_group(row.source)]
            source_totals[0] += row.input
            source_totals[1] += row.cache_write
            source_totals[2] += row.cache_read
            source_totals[3] += row.output
        elif day == yesterday and ((wall_time.hour - day_start) % 24, wall_time.minute) <= clock_offset:
            previous += row.total
    week = tuple((day, days.get(day, 0)) for day in (today - timedelta(days=n) for n in range(6, -1, -1)))
    breakdown = estimate_by_source(today_rows) if estimate else {}
    cost = combine_estimates(breakdown)
    return UsageView(days[today], previous, sum(values[2] for values in sources.values()), week,
                     tuple((source, tuple(values)) for source, values in sorted(sources.items())),
                     earliest is not None, scan, (terminal_cost, terminal_unpriced, desktop_turns),
                     cursor_summary, cost, breakdown)


class UsageStatsModule:
    spec = ModuleSpec(
        id="usage", title="用量", refresh_ms=REFRESH_MS,
        permissions=(ModulePermission("本地用量记录", "读取 Claude Code、Codex 和 Grok Build 的用量数字。可选的 Cursor 桌面 Hook 只保存统计字段。"),),
    )

    def __init__(self, data_dir: Path, collectors=None):
        self.data_dir = data_dir
        self.ledger = TokenLedger(data_dir / DATABASE, collectors)
        self.results = queue.SimpleQueue()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def detected(self) -> bool:
        grok = self.ledger.grok_sessions
        return (grok is not None and grok.is_dir()) or any(collector.root.is_dir() for collector in self.ledger.collectors)

    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def wants_refresh(self, enabled: dict[str, bool] | None) -> bool:
        return bool(enabled and enabled.get("usage"))

    def refresh(self, enabled: dict[str, bool] | None = None, *, day_start: int = 0,
                estimate: bool = False) -> ModuleRefreshResult:
        if not self.wants_refresh(enabled) or self._stop.is_set():
            return ModuleRefreshResult(ok=True)
        scan = self.ledger.scan(cancelled=self._stop.is_set)
        if self._stop.is_set():
            return ModuleRefreshResult(ok=True)
        now = datetime.now(UTC)
        start = int(now.timestamp() // 60) - 9 * 24 * 60
        cursor = cursor_spend.load_history(self.data_dir)
        rows = self._rows(cursor, start)
        earliest = min((minute for minute in (self.ledger.earliest_minute(), cursor.rows[0][0] if cursor.rows else None)
                        if minute is not None), default=None)
        view = summarize(rows, earliest, scan, day_start,
                         now=now, cursor_summary=cursor_spend.summarize_spend(cursor.days), estimate=estimate)
        view = replace(view, **self.local_status(cursor))
        return ModuleRefreshResult(ok=True, snapshot={"view": view})

    def local_status(self, cursor=None) -> dict:
        cursor = cursor_spend.load_history(self.data_dir) if cursor is None else cursor
        grok = self.ledger.grok_sessions
        return {"grok_seen": grok is not None and grok.is_dir(),
                "grok_last_minute": self.ledger.latest_minute("grok_build"),
                "grok_unrecorded": local_usage_sources.grok_unrecorded_sessions(grok),
                "csv_last_day": cursor.entries[0][0][:10] if cursor.entries else None}

    def _rows(self, cursor=None, start: int | None = None) -> tuple:
        """Ledger rows plus the imported Cursor CSV.

        The CSV is the complete record for the time it covers, so desktop
        hook rows up to its last entry are dropped instead of counted twice.
        """
        cursor = cursor_spend.load_history(self.data_dir) if cursor is None else cursor
        ledger = self.ledger.rows(start) if start is not None else self.ledger.rows()
        if not cursor.rows:
            return ledger
        covered = cursor.rows[-1][0]
        kept = tuple(row for row in ledger if not (row.source == "cursor_ide" and row.minute <= covered))
        return tuple(sorted(kept + cursor_spend.usage_rows(cursor, start), key=lambda row: row.minute))

    def request(self, day_start: int, *, estimate: bool = False) -> bool:
        return self._start("scan", lambda: self.refresh({"usage": True}, day_start=day_start, estimate=estimate))

    def request_csv(self, path: Path, *, day_start: int, days: int | None, hide_projects: bool, prefix: str,
                    estimate: bool = False) -> bool:
        def export():
            rows = self._rows()
            if not self._stop.is_set():
                write_csv(path, rows, day_start=day_start, days=days, hide_projects=hide_projects, prefix=prefix, estimate=estimate)
            return ModuleRefreshResult(ok=True)

        return self._start("csv", export)

    def request_cursor_import(self, path: Path, day_start: int, hide_projects: bool, skin: Theme, language: str,
                              icon: Path, *, cursor_capture: bool = False, estimate: bool = False) -> bool:
        def import_usage():
            imported = cursor_spend.import_export(path, self.data_dir / cursor_spend.HISTORY_SNAPSHOT)
            snapshot = {"cursor_summary": cursor_spend.summarize_spend(imported.days),
                        "cursor_token_rows": sum(row[3] is not None for row in imported.entries)}
            try:
                snapshot["report"] = self._save_report(day_start, hide_projects, skin, language, icon,
                                                       cursor_capture=cursor_capture, estimate=estimate)
            except (OSError, sqlite3.Error):
                snapshot["report"] = None
            return ModuleRefreshResult(ok=True, snapshot=snapshot)

        return self._start("cursor-import", import_usage)

    def request_report(self, day_start: int, hide_projects: bool, skin: Theme, language: str, icon: Path,
                       *, cursor_capture: bool = False, estimate: bool = False) -> bool:
        def render():
            result = self.refresh({"usage": True}, day_start=day_start, estimate=estimate)
            if self._stop.is_set() or result.snapshot is None:
                return result
            path = self._save_report(day_start, hide_projects, skin, language, icon,
                                     scanning=result.snapshot["view"].scan.pending,
                                     cursor_capture=cursor_capture, estimate=estimate)
            if path is not None:
                result.snapshot["report"] = path
            return result

        return self._start("report", render)

    def _save_report(self, day_start, hide_projects, skin, language, icon, *, scanning=False,
                     cursor_capture=False, estimate=False) -> Path | None:
        cursor = cursor_spend.load_history(self.data_dir)
        rows = self._rows(cursor)
        if self._stop.is_set():
            return None
        path = self.data_dir / REPORT
        write_report(path, rows, skin, language, day_start, hide_projects, icon=icon, scanning=scanning,
                     cursor_capture=cursor_capture, estimate=estimate,
                     cursor_spend=cursor.days, cursor_entries=cursor.entries, status=self.local_status(cursor))
        return path

    def _start(self, job, action) -> bool:
        if self.busy:
            return False
        self._stop.clear()

        def worker():
            try:
                result = action()
            except Exception:
                result = ModuleRefreshResult(ok=False)
            if not self._stop.is_set():
                self.results.put((job, result))

        self._thread = threading.Thread(target=worker, name=f"usage-{job}", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()

    def clear(self) -> None:
        if self.busy:
            raise RuntimeError("Usage operation still running")
        (self.data_dir / REPORT).unlink(missing_ok=True)
        (self.data_dir / cursor_spend.HISTORY_SNAPSHOT).unlink(missing_ok=True)
        (self.data_dir / cursor_spend.SNAPSHOT).unlink(missing_ok=True)
        # Written by an unreleased preview that counted hook runs.
        (self.data_dir / "cursor-hook.json").unlink(missing_ok=True)
        for suffix in ("", "-journal", "-wal", "-shm"):
            (self.data_dir / (DATABASE + suffix)).unlink(missing_ok=True)
