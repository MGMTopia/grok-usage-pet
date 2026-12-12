"""Import statistical columns from Cursor's Usage CSV for offline reporting."""

import csv
import io
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from snapshot_store import write_text_atomic

SNAPSHOT = "cursor-spend.json"
HISTORY_SNAPSHOT = "cursor-usage.json"
MAX_EXPORT_BYTES = 16 * 1024 * 1024
SpendDays = tuple[tuple[str, tuple[int, int, int]], ...]
UsageEntry = tuple[str, str, str, int | None, int | None, str]


@dataclass(frozen=True)
class CursorHistory:
    days: SpendDays = ()
    entries: tuple[UsageEntry, ...] = ()


def import_export(source: Path, target: Path) -> CursorHistory:
    with source.open("rb") as stream:
        raw = stream.read(MAX_EXPORT_BYTES + 1)
    if len(raw) > MAX_EXPORT_BYTES:
        raise ValueError("Cursor export is too large")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    fields = set(reader.fieldnames or ())
    kind_column = "Kind" if "Kind" in fields else "Type"
    token_column = "Total Tokens" if "Total Tokens" in fields else "Tokens"
    if not {"Date", kind_column, "Cost"}.issubset(fields):
        raise ValueError("Expected a Cursor usage export")

    daily = defaultdict(lambda: [0, 0, 0])
    entries = []
    for row in reader:
        timestamp = datetime.fromisoformat(row["Date"] or "")
        if timestamp.tzinfo is None:
            raise ValueError("Expected a timestamp with a time zone")
        stamp = timestamp.astimezone(UTC).isoformat(sep=" ", timespec="seconds").removesuffix("+00:00")
        day = stamp[:10]
        day_total = daily[day]
        amount = (row["Cost"] or "").strip()
        ticks = None
        status = {"included": "Included", "free": "Free"}.get(amount.casefold(), "")
        if re.fullmatch(r"(?:\$|USD\s*)?(?:[0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3})(?:\.[0-9]{1,10})?", amount):
            amount = amount.removeprefix("$").removeprefix("USD").strip().replace(",", "")
            ticks = int(Decimal(amount).scaleb(10))
            day_total[0] += ticks
            day_total[1] += 1
        else:
            day_total[2] += 1
        if token_column in fields or "Model" in fields:
            value = (row.get(token_column) or "").strip().replace(",", "")
            tokens = int(value) if value.isascii() and value.isdecimal() and len(value) <= 15 else None
            kind = (row[kind_column] or "").strip()[:40]
            model = (row.get("Model") or "").strip()[:120]
            entries.append((stamp, kind, model, tokens, ticks, status))
    if not daily:
        raise ValueError("Cursor export is empty")
    days = tuple((day, tuple(totals)) for day, totals in sorted(daily.items()))
    entries.sort(key=lambda entry: entry[0], reverse=True)
    write_text_atomic(target, json.dumps({"days": days, "entries": entries}, separators=(",", ":")))
    return CursorHistory(days, tuple(entries))


def _load(path: Path) -> CursorHistory:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        day_rows = data["days"] if isinstance(data, dict) else data
        days = tuple((datetime.fromisoformat(day).date().isoformat(), (int(ticks), int(priced), int(missing)))
                     for day, (ticks, priced, missing) in day_rows)
        detail_rows = data["entries"] if isinstance(data, dict) else ()
        entries = tuple((str(stamp), str(kind), str(model), None if tokens is None else int(tokens),
                         None if ticks is None else int(ticks), str(status))
                        for stamp, kind, model, tokens, ticks, status in detail_rows)
        return CursorHistory(days, entries)
    except (OSError, ValueError, TypeError, KeyError):
        return CursorHistory()


def load_spend(path: Path) -> SpendDays:
    return _load(path).days


def load_history(directory: Path) -> CursorHistory:
    history = _load(directory / HISTORY_SNAPSHOT)
    return history if history.days else _load(directory / SNAPSHOT)


def summarize_spend(days: SpendDays) -> tuple[int | None, int, int]:
    priced = sum(counts[1] for _, counts in days)
    missing = sum(counts[2] for _, counts in days)
    return (sum(counts[0] for _, counts in days) if priced else None), priced, missing
