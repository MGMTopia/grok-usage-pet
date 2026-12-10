"""Daily token budget thresholds and persisted notification state."""

from __future__ import annotations

from datetime import date

MAX_BUDGET = 999_999_999_999
LEVELS = (80, 100)


def _valid_day(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def normalize_budget(raw: object) -> dict:
    if not isinstance(raw, dict):
        return {}
    result = {}
    limit = raw.get("limit")
    if type(limit) is int and 1 <= limit <= MAX_BUDGET:
        result["limit"] = limit
    muted = raw.get("muted_day")
    if _valid_day(muted):
        result["muted_day"] = muted
    remembered = raw.get("notified")
    if isinstance(remembered, dict):
        valid = {day: level for day, level in remembered.items()
                 if _valid_day(day) and type(level) is int and level in LEVELS}
        if valid:
            result["notified"] = {day: valid[day] for day in sorted(valid)[-7:]}
    return result


def budget_level(total: int, limit: int | None) -> int:
    if not limit:
        return 0
    if total >= limit:
        return 100
    return 80 if total * 5 >= limit * 4 else 0


def crossed_levels(budget: dict, day: str, total: int) -> tuple[int, ...]:
    current = budget_level(total, budget.get("limit"))
    notified = budget.get("notified", {}).get(day, 0)
    return tuple(level for level in LEVELS if notified < level <= current)


def remember_levels(budget: dict, day: str, levels: tuple[int, ...]) -> dict:
    notified = dict(budget.get("notified", {}))
    notified[day] = max(notified.get(day, 0), max(levels))
    return normalize_budget({**budget, "notified": notified})
