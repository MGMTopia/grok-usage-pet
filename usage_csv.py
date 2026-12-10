"""Daily token totals shared by the desktop and offline report CSV exports."""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from decimal import Decimal
from datetime import UTC, datetime, timedelta, tzinfo
from itertools import groupby
from pathlib import Path

from snapshot_store import write_text_atomic
from token_ledger import UsageRow, usage_day

from usage_pricing import estimate_ticks

CSV_COLUMNS = ("date", "source", "model", "project", "input", "cache_write",
               "cache_read", "output", "reasoning", "calls")


def project_labels(rows: tuple[UsageRow, ...]) -> list[str]:
    return sorted({row.project for row in rows if row.project}, key=lambda name: (name.casefold(), name))


def _daily_rows(rows, day_start, zone, *, start=None, end=None):
    totals = defaultdict(lambda: [0, 0, 0, 0, 0, 0])
    for row in rows:
        day = usage_day(row.minute, day_start, zone)
        if (start is not None and day < start) or (end is not None and day > end):
            continue
        counts = totals[day.isoformat(), row.source, row.model, row.project]
        for index, value in enumerate((row.input, row.cache_write, row.cache_read,
                                       row.output, row.reasoning, row.calls)):
            counts[index] += value
    return [(*key, *totals[key]) for key in sorted(totals)]


def _text_cell(value: str) -> str:
    # Log-derived cells are plain text even when opened in a spreadsheet.
    if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")):
        return "'" + value
    return value


def _write_rows(lines, aliases=None, *, estimate: bool = False) -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out, quoting=csv.QUOTE_NONNUMERIC)
    for day, source, model, project, *counts in lines:
        label = aliases.get(project, "") if aliases is not None else project
        cells = (day, _text_cell(source), _text_cell(model), _text_cell(label), *counts)
        if estimate:
            ticks = estimate_ticks(model, *counts[:4])
            cells += (Decimal(ticks).scaleb(-10) if ticks is not None else None,)
        writer.writerow(cells)
    return out.getvalue()


def _aliases(projects, prefix):
    return {name: f"{prefix} {number}" for number, name in enumerate(projects, 1)}


def _header(estimate: bool) -> str:
    out = io.StringIO(newline="")
    csv.writer(out).writerow(CSV_COLUMNS + (("est_cost_usd",) if estimate else ()))
    return out.getvalue()


def report_csv(rows: tuple[UsageRow, ...], projects: list[str], day_start: int,
               hide_projects: bool, prefix: str, *, estimate: bool = False) -> dict:
    aliases = _aliases(projects, prefix)
    blocks = []
    for day, records in groupby(_daily_rows(rows, day_start, None), key=lambda row: row[0]):
        records = tuple(records)
        named = "" if hide_projects else _write_rows(records, estimate=estimate)
        blocks.append((day, named, _write_rows(records, aliases, estimate=estimate)))
    return {"header": _header(estimate), "blocks": blocks}


def write_csv(path: Path, rows: tuple[UsageRow, ...], *, day_start: int, days: int | None,
              hide_projects: bool, prefix: str, now: datetime | None = None, zone: tzinfo | None = None,
              estimate: bool = False) -> None:
    if path.suffix.lower() != ".csv":
        raise ValueError("Usage export requires a .csv filename")
    now = now or datetime.now(UTC)
    today = usage_day(int(now.timestamp() // 60), day_start, zone)
    start = today - timedelta(days=days - 1) if days is not None else None
    records = _daily_rows(rows, day_start, zone, start=start, end=today)
    aliases = _aliases(project_labels(rows), prefix) if hide_projects else None
    write_text_atomic(path, "\ufeff" + _header(estimate) + _write_rows(records, aliases, estimate=estimate))
