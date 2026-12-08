"""Pure usage snapshot conversions and presentation helpers."""

from __future__ import annotations

from datetime import datetime, timezone


STATUS_COMPLETE = "complete"
STATUS_PARTIAL = "partial"
STATUS_FAILED = "failed"
SOURCE_OK = "ok"
SOURCE_UNAVAILABLE = "unavailable"
SOURCE_ERROR = "error"
SHARED_QUOTA_UNVERIFIED = "shared_unverified"
LEGACY_QUOTA_UNRECOGNIZED = "legacy_unrecognized"


def as_float(value) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def ms_to_iso(ms) -> str | None:
    try:
        return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def seconds_until(iso: str | None) -> int | None:
    if not iso:
        return None
    try:
        end = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return max(0, int((end - datetime.now(timezone.utc)).total_seconds()))
    except ValueError:
        return None


def one_line(snap: dict) -> str:
    if snap.get("status") == STATUS_FAILED:
        # Detailed provider errors remain in the private local JSON snapshot and
        # must not be duplicated into the plain-text summary or console logs.
        return "usage unavailable"
    products = snap.get("products_used_percent") or {}
    bits = [f"{key.replace('Grok', '')} {value:.0f}%" for key, value in sorted(products.items())]
    product_part = " · ".join(bits) if bits else "no product split"
    reset = snap.get("period", {}).get("end") or "?"
    plan = snap.get("plan") or "Grok"
    remaining = snap.get("remaining_percent")
    line = ""
    if remaining is not None:
        used = snap.get("used_percent")
        used_txt = f"{used:.0f}%" if used is not None else "—"
        line = f"{plan} remaining {remaining:.0f}% (used {used_txt}) | {product_part} | resets {reset}"
    bot = ((snap.get("cursor") or {}).get("grok_bot") or {})
    if bot.get("remaining_percent") is not None:
        bot_reset = bot.get("resets_at") or "?"
        separator = " || " if line else ""
        line += (
            f"{separator}Grok Bot remaining {bot['remaining_percent']:.1f}% "
            f"(used {bot.get('used_percent', 0):.1f}%) | resets {bot_reset}"
        )
    monthly = ((snap.get("cursor") or {}).get("cursor_monthly") or {})
    for key, label in (("cursor_models", "Cursor模型"), ("other_models", "其他模型")):
        pool = monthly.get(key) or {}
        if pool.get("remaining_percent") is not None:
            separator = " || " if line else ""
            line += f"{separator}{label} remaining {pool['remaining_percent']:.1f}%"
    codex = snap.get("codex") or {}
    for key, label in (("primary", "Codex 5小时"), ("secondary", "Codex 周额度")):
        pool = codex.get(key) or {}
        if pool.get("remaining_percent") is not None:
            separator = " || " if line else ""
            line += f"{separator}{label} remaining {pool['remaining_percent']:.1f}%"
    claude = snap.get("claude") or {}
    for key, label in (("primary", "Claude 5小时"), ("secondary", "Claude 周额度")):
        pool = claude.get(key) or {}
        if pool.get("remaining_percent") is not None:
            separator = " || " if line else ""
            line += f"{separator}{label} remaining {pool['remaining_percent']:.1f}%"
    for key, label in (("opus", "Claude Opus"), ("sonnet", "Claude Sonnet"), ("cowork", "Claude Cowork")):
        pool = (claude.get("models") or {}).get(key) or {}
        if pool.get("remaining_percent") is not None:
            separator = " || " if line else ""
            line += f"{separator}{label} remaining {pool['remaining_percent']:.1f}%"
    return line or "usage unavailable"


def snapshot_is_usable(snap: dict) -> bool:
    return snap.get("status") in (STATUS_COMPLETE, STATUS_PARTIAL)


def snapshot_updates_display(snap: dict) -> bool:
    """An explicit incompatible response clears old numbers even without fresh quota."""
    return snapshot_is_usable(snap) or any(
        source.get("quota_schema") in (SHARED_QUOTA_UNVERIFIED, LEGACY_QUOTA_UNRECOGNIZED)
        for source in (snap.get("sources") or {}).values()
    )


def exit_code_for_snapshot(snap: dict) -> int:
    return 0 if snapshot_is_usable(snap) else 1
