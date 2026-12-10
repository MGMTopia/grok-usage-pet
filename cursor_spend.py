"""Import only dates and dollar amounts from Cursor's Usage CSV."""

import csv
import io
import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from snapshot_store import write_text_atomic

SNAPSHOT = "cursor-spend.json"
MAX_EXPORT_BYTES = 16 * 1024 * 1024


def import_export(source: Path, target: Path) -> None:
    with source.open("rb") as stream:
        raw = stream.read(MAX_EXPORT_BYTES + 1)
    if len(raw) > MAX_EXPORT_BYTES:
        raise ValueError("Cursor export is too large")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if not {"Date", "Kind", "Cost"}.issubset(reader.fieldnames or ()):
        raise ValueError("Expected a Cursor usage export")

    daily = defaultdict(lambda: [0, 0, 0])
    for row in reader:
        timestamp = datetime.fromisoformat(row["Date"] or "")
        if timestamp.tzinfo is None:
            raise ValueError("Expected a timestamp with a time zone")
        day = timestamp.astimezone(UTC).date().isoformat()
        day_total = daily[day]
        amount = (row["Cost"] or "").strip()
        if re.fullmatch(r"(?:\$|USD\s*)?(?:[0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3})(?:\.[0-9]{1,10})?", amount):
            amount = amount.removeprefix("$").removeprefix("USD").strip().replace(",", "")
            day_total[0] += int(Decimal(amount).scaleb(10))
            day_total[1] += 1
        else:
            day_total[2] += 1
    if not daily:
        raise ValueError("Cursor export is empty")
    write_text_atomic(target, json.dumps(sorted(daily.items())))


def load_spend(path: Path) -> tuple[tuple[str, tuple[int, int, int]], ...]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return tuple((datetime.fromisoformat(day).date().isoformat(), (int(ticks), int(priced), int(missing)))
                     for day, (ticks, priced, missing) in data)
    except (OSError, ValueError, TypeError):
        return ()
