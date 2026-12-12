"""Estimate standard API-equivalent USD from the bundled rate snapshot."""

import json
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from local_usage_sources import usage_group

@lru_cache(maxsize=1)
def load_pricing() -> tuple[date, dict[str, tuple[int, ...]]]:
    data = json.loads(Path(__file__).with_name("pricing.json").read_text(encoding="utf-8"), parse_float=Decimal)
    rates = {model: tuple(int(rate * 10_000) for rate in prices)
             for provider in data["providers"] for model, prices in provider["models"].items()}
    return date.fromisoformat(data["effective_date"]), rates


def estimate_ticks(model: str, input_tokens: int, cache_write: int, cache_read: int, output: int) -> int | None:
    _, rates = load_pricing()
    # Match dated snapshots only. Variants such as -pro and -fast can have different rates.
    base = re.sub(r"-(?:\d{8}|\d{4}-\d{2}-\d{2})$", "", model)
    price = rates.get(model) or rates.get(base)
    if price is None:
        return None
    return sum(rate * count for rate, count in zip(price, (input_tokens, cache_write, cache_read, output), strict=True))


def summarize_estimate(rows) -> tuple[int | None, tuple[str, ...]]:
    total = None
    unpriced = set()
    for row in rows:
        ticks = estimate_ticks(row.model, row.input, row.cache_write, row.cache_read, row.output)
        if ticks is None:
            unpriced.add(row.model)
        else:
            total = (total or 0) + ticks
    return total, tuple(sorted(unpriced))


def estimate_by_source(rows):
    groups = defaultdict(list)
    for row in rows:
        # Grok Build and Grok Bot record real amounts or are included in a plan;
        # API list prices only apply to Claude Code and Codex.
        if usage_group(row.source) not in ("grok_build", "grok_bot"):
            groups[usage_group(row.source)].append(row)
    return {source: summarize_estimate(records) for source, records in groups.items()}


def combine_estimates(estimates):
    priced = [ticks for ticks, _ in estimates.values() if ticks is not None]
    unpriced = {model for _, models in estimates.values() for model in models}
    return (sum(priced) if priced else None), tuple(sorted(unpriced))
