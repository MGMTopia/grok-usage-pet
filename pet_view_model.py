"""Pure presentation mapping for the desktop pet UI."""

from __future__ import annotations

from datetime import datetime

from pet_settings import CURSOR_MODEL_ROWS, normalize_enabled
from usage_model import LEGACY_QUOTA_UNRECOGNIZED, SHARED_QUOTA_UNVERIFIED, SOURCE_UNAVAILABLE, as_float

QUOTA_ROWS_BY_PROVIDER = {"grok": ("sg",), "cursor": ("bot", "cm", "om")}
GROK_USAGE_URL = "https://grok.com/dashboard/usage"
QUOTA_FAQ_URL = "https://github.com/MGMTopia/grok-usage-pet/blob/main/docs/QUOTA-FAQ.md"
POOL_META = {
    "sg": {"title": "SuperGrok", "tag": "周", "period": "周额度", "cover": "Chat / Build / Imagine 共用"},
    "bot": {"title": "Grok Bot", "tag": "周", "period": "周额度", "cover": "旧版 Bot 独立计量，关联权益不叠加"},
    "cm": {"title": "Cursor", "tag": "月", "period": "月额度", "cover": "自有模型和其他模型分别计量"},
    "om": {"title": "其他模型", "tag": "月", "period": "月额度", "cover": "GPT / Claude 等"},
    "cx": {"title": "Codex", "tag": "5h+周", "period": "5小时 + 周额度", "cover": "5小时同其它条 · 周额度略深"},
    "cl": {"title": "Claude", "tag": "5h+周", "period": "5小时 + 周额度", "cover": "Claude Code 订阅 · 5小时同色 · 周额度略深"},
}


def format_reset(iso: str | None, *, language: str = "zh-CN") -> tuple[str, str]:
    english = str(language).lower().startswith("en")
    unknown = ("Reset time unavailable" if english else "重置时间未知"), ""
    if not isinstance(iso, str):
        return unknown
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return unknown
        local = dt.astimezone()
    except (ValueError, OverflowError, OSError):
        return unknown
    now = datetime.now().astimezone()
    seconds = max(0, int((local - now).total_seconds()))
    days, remainder = divmod(seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes = remainder // 60
    if days:
        left = f"{days}d {hours}h remaining" if english else f"还剩 {days} 天 {hours} 小时"
    elif hours:
        left = f"{hours}h {minutes}m remaining" if english else f"还剩 {hours} 小时 {minutes} 分"
    else:
        left = f"{minutes}m remaining" if english else f"还剩 {minutes} 分钟"
    stamp = local.strftime("%b %d %H:%M") if english else local.strftime("%m月%d日 %H:%M")
    return (f"Resets {stamp}" if english else f"重置 {stamp}"), left


def cursor_extra(monthly: dict, key: str, *, language: str = "zh-CN") -> list[str]:
    english = str(language).lower().startswith("en")
    lines: list[str] = []
    limit = monthly.get("included_limit_cents")
    used = monthly.get("included_used_cents")
    if key == "other_models":
        used_value, limit_value = as_float(used), as_float(limit)
        if (
            used_value is not None and 0 <= used_value < float("inf")
            and limit_value is not None and 0 < limit_value < float("inf")
        ):
            amount = f"${used_value / 100:.2f} / ${limit_value / 100:.2f}"
            lines.append(f"Cursor plan billing: {amount}" if english else f"Cursor 套餐账单：{amount}")
    on_demand = monthly.get("on_demand_allowed")
    if on_demand is True:
        lines.append("On-demand enabled" if english else "按量付费 开")
    elif on_demand is False:
        lines.append("On-demand disabled" if english else "按量付费 关")
    return [line for line in lines if line]


def remaining_bar_level(value) -> str:
    """Map remaining percent to bar color band.

    Matches the fetch animation: remaining < 20 is low, 20–50 is mid, >= 50 is ok.
    """
    pct = max(0.0, min(100.0, float(value)))
    if pct < 20:
        return "low"
    if pct < 50:
        return "mid"
    return "ok"


def format_remaining_pct(value) -> str:
    if value is None:
        return "…"
    return f"{max(0.0, min(100.0, float(value))):.0f}%"


def format_pool_pct(pool: dict) -> str:
    if pool.get("value_text") is not None:
        return str(pool.get("value_text") or "")
    layers = pool.get("layers") or []
    if layers:
        if all(layer.get("remaining") is None for layer in layers):
            return "…"
        value = "  ".join(_layer_pct(pool, layer) for layer in layers)
    else:
        value = format_remaining_pct(pool.get("remaining"))
    return f"~{value}" if pool.get("cached") and value != "…" else value


def _layer_pct(pool: dict, layer: dict) -> str:
    value = layer.get("remaining")
    return "—" if value is None and pool.get("shared_reset") else format_remaining_pct(value)


def pool_remainings(pool: dict) -> list[float]:
    layers = pool.get("layers") or []
    if layers:
        vals: list[float] = []
        for layer in layers:
            remaining = layer.get("remaining")
            if remaining is not None:
                vals.append(float(remaining))
        return vals
    remaining = pool.get("remaining")
    return [float(remaining)] if remaining is not None else []


def _window_layer(source: dict, key: str, *, label: str, tone: str) -> dict:
    pool = source.get(key) or {}
    return {
        "id": key,
        "label": label,
        "tone": tone,
        "remaining": pool.get("remaining_percent"),
        "reset": pool.get("resets_at"),
        "hint": pool.get("hint") or "",
    }


def _layered_pool_extra(source: dict, cover: str, *, empty_hint: str) -> list[str]:
    primary = source.get("primary") or {}
    secondary = source.get("secondary") or {}
    lines = [cover]
    if primary.get("remaining_percent") is None and secondary.get("remaining_percent") is None:
        lines.append(empty_hint)
        for pool in (primary, secondary):
            if pool.get("hint"):
                lines.append(str(pool["hint"]))
    return [line for line in lines if line]


def _claude_detail_lines(claude: dict, *, english: bool) -> list[str]:
    lines: list[str] = []
    plan = claude.get("plan_type")
    if isinstance(plan, str) and plan and plan != "api":
        lines.append(f"Claude {plan}")
    models = claude.get("models") or {}
    for key, zh, en in (
        ("opus", "Opus 周", "Opus weekly"),
        ("sonnet", "Sonnet 周", "Sonnet weekly"),
        ("cowork", "Cowork 周", "Cowork weekly"),
    ):
        remaining = (models.get(key) or {}).get("remaining_percent")
        if remaining is None:
            continue
        label = en if english else zh
        lines.append(f"{label} {float(remaining):.0f}%")
    extra_used = claude.get("extra_usage_percent")
    if extra_used is not None:
        lines.append(
            f"Extra usage {float(extra_used):.0f}% used" if english else f"额外用量已用 {float(extra_used):.0f}%"
        )
    return lines


def pool_tip_lines(pool: dict, *, fetching: bool = False, language: str = "zh-CN") -> list[str]:
    english = str(language).lower().startswith("en")
    lines = [str(pool.get("title") or "")]
    if pool.get("period"):
        lines.append(str(pool["period"]))
    layers = pool.get("layers") or []
    empty = ("Fetching…" if fetching else "Unavailable; retrying") if english else ("正在获取…" if fetching else "暂时没拿到，正在重试")
    if not fetching and pool.get("source_status") == SOURCE_UNAVAILABLE:
        empty = "No readable sign-in or eligible plan" if english else "未找到可读取的登录或适用套餐"
    if pool.get("cached"):
        lines.append("Last successful reading (~)" if english else "上次成功读数（~）")
    if pool.get("value_text") is not None:
        lines.append(str(pool.get("value_text") or ""))
        for extra in pool.get("extra") or []:
            lines.append(str(extra))
        return [line for line in lines if line]
    if layers:
        if not pool_remainings(pool):
            lines.append(empty)
        else:
            lines.append(format_pool_pct(pool))
            for layer in layers:
                rem = layer.get("remaining")
                value = _layer_pct(pool, layer)
                lines.append(f"{layer['label']}  {value}")
                if rem is None or pool.get("shared_reset"):
                    continue
                when, left = format_reset(layer.get("reset"), language=language)
                lines.append(when)
                if left:
                    lines.append(left)
            if pool.get("shared_reset"):
                when, left = format_reset(pool.get("reset"), language=language)
                lines.append(when)
                if left:
                    lines.append(left)
    elif pool.get("remaining") is None:
        lines.append(empty)
    else:
        lines.append(format_remaining_pct(pool.get("remaining")))
        when, left = format_reset(pool.get("reset"), language=language)
        lines.append(when)
        if left:
            lines.append(left)
    for extra in pool.get("extra") or []:
        lines.append(str(extra))
    return [line for line in lines if line]


def visible_quota_rows(keys, enabled: dict, snap: dict | None) -> tuple[str, ...]:
    enabled = normalize_enabled(enabled)
    sources = (snap or {}).get("sources") or {}
    shared = {
        key for provider, rows in QUOTA_ROWS_BY_PROVIDER.items()
        if (sources.get(provider) or {}).get("quota_schema") == SHARED_QUOTA_UNVERIFIED
        for key in rows
    }
    shown = []
    shared_shown = False
    for key in keys:
        if key == CURSOR_MODEL_ROWS[1] or not enabled.get(key, False):
            continue
        if key in shared:
            if shared_shown:
                continue
            shared_shown = True
        shown.append(key)
    return tuple(shown)


def _bot_cache_note(bot: dict, english: bool) -> list[str]:
    """Name the Grok Bot app's own cached reading when the dashboard call failed."""
    if bot.get("source") != "grok_bot_app":
        return []
    try:
        when = datetime.fromisoformat(str(bot.get("read_at"))).astimezone().strftime("%m-%d %H:%M")
    except ValueError:
        return []
    return [f"Read from the Grok Bot app at {when}" if english else f"来自 Grok Bot 本机读数 {when}"]


def build_pools(snap: dict | None, *, language: str = "zh-CN", cached: bool = False) -> dict:
    english = str(language).lower().startswith("en")
    meta = POOL_META if not english else {
        "sg": {"title": "SuperGrok", "tag": "Weekly", "period": "Weekly allowance", "cover": "Shared by Chat / Build / Imagine"},
        "bot": {"title": "Grok Bot", "tag": "Weekly", "period": "Weekly allowance", "cover": "Legacy Bot meter; linked allowances do not stack"},
        "cm": {"title": "Cursor", "tag": "Monthly", "period": "Monthly allowance", "cover": "Separate meters for first-party and other models"},
        "om": {"title": "Other models", "tag": "Monthly", "period": "Monthly allowance", "cover": "GPT / Claude and others"},
        "cx": {"title": "Codex", "tag": "5h + weekly", "period": "5-hour + weekly allowance", "cover": "5-hour window plus weekly allowance"},
        "cl": {"title": "Claude", "tag": "5h + weekly", "period": "5-hour + weekly allowance", "cover": "Claude Code subscription, 5-hour plus weekly"},
    }
    data = snap or {}
    cursor = data.get("cursor") or {}
    monthly = cursor.get("cursor_monthly") or {}
    codex = data.get("codex") or {}
    claude = data.get("claude") or {}
    pools = {
        "sg": {
            "title": meta["sg"]["title"],
            "tag": meta["sg"]["tag"],
            "period": meta["sg"]["period"],
            "remaining": data.get("remaining_percent"),
            "reset": (data.get("period") or {}).get("end"),
            "extra": [meta["sg"]["cover"]],
        },
        "bot": {
            "title": meta["bot"]["title"],
            "tag": meta["bot"]["tag"],
            "period": meta["bot"]["period"],
            "remaining": (cursor.get("grok_bot") or {}).get("remaining_percent"),
            "reset": (cursor.get("grok_bot") or {}).get("resets_at"),
            "extra": [meta["bot"]["cover"], *_bot_cache_note(cursor.get("grok_bot") or {}, english)],
        },
        "cm": {
            "title": meta["cm"]["title"],
            "tag": meta["cm"]["tag"],
            "period": meta["cm"]["period"],
            "remaining": None,
            "reset": monthly.get("billing_cycle_end"),
            "layers": [
                _window_layer(monthly, "cursor_models", label="First-party models" if english else "自有模型", tone="light"),
                _window_layer(monthly, "other_models", label="Other models" if english else "其他模型", tone="dark"),
            ],
            "shared_reset": True,
            "extra": [meta["cm"]["cover"], *cursor_extra(monthly, "other_models", language=language)],
        },
        "om": {
            "title": meta["om"]["title"],
            "tag": meta["om"]["tag"],
            "period": meta["om"]["period"],
            "remaining": (monthly.get("other_models") or {}).get("remaining_percent"),
            "reset": monthly.get("billing_cycle_end"),
            "extra": [line for line in (meta["om"]["cover"], *cursor_extra(monthly, "other_models", language=language)) if line],
        },
        "cx": {
            "title": meta["cx"]["title"],
            "tag": meta["cx"]["tag"],
            "period": meta["cx"]["period"],
            "remaining": None,
            "reset": None,
            "layers": [
                _window_layer(codex, "primary", label="5 hours" if english else "5小时", tone="light"),
                _window_layer(codex, "secondary", label="Weekly" if english else "周额度", tone="dark"),
            ],
            "extra": (
                [meta["cx"]["cover"], "Read-only local ChatGPT plan session"]
                if english
                else _layered_pool_extra(codex, meta["cx"]["cover"], empty_hint="ChatGPT 套餐内，本机登录只读")
            ),
        },
        "cl": {
            "title": meta["cl"]["title"],
            "tag": meta["cl"]["tag"],
            "period": meta["cl"]["period"],
            "remaining": None,
            "reset": None,
            "layers": [
                _window_layer(claude, "primary", label="5 hours" if english else "5小时", tone="light"),
                _window_layer(claude, "secondary", label="Weekly" if english else "周额度", tone="dark"),
            ],
            "extra": (
                (
                    [meta["cl"]["cover"], "Read-only local Claude subscription"]
                    if english
                    else _layered_pool_extra(claude, meta["cl"]["cover"], empty_hint="Claude Code 订阅，本机登录只读")
                )
                + _claude_detail_lines(claude, english=english)
            ),
        },
    }
    sources = data.get("sources") or {}
    for source, keys in {**QUOTA_ROWS_BY_PROVIDER, "codex": ("cx",), "claude": ("cl",)}.items():
        state = sources.get(source) or {}
        for key in keys:
            pools[key]["source_status"] = state.get("status")
            pools[key]["cached"] = bool((cached or state.get("retained")) and pool_remainings(pools[key]))
    for source, keys in QUOTA_ROWS_BY_PROVIDER.items():
        schema = (sources.get(source) or {}).get("quota_schema")
        if schema == SHARED_QUOTA_UNVERIFIED:
            title = "X Subscription"
            hint = (
                "The shared weekly quota is not read here. Open Grok usage in Settings."
                if english else "共享周额度请在设置中打开 Grok 官方用量页查看。"
            )
        elif schema == LEGACY_QUOTA_UNRECOGNIZED:
            title = None
            hint = (
                "The provider did not return a recognized usage percentage."
                if english else "服务未返回可识别的用量百分比。"
            )
        else:
            continue
        for key in keys:
            pool = pools[key]
            pool.update(
                title=title or pool["title"], tag="", period="",
                remaining=None, reset=None, extra=[hint], cached=False, layers=[],
                value_text="Unavailable" if english else "暂不可用",
            )
    for key in ("cm", "cx", "cl"):
        values = pool_remainings(pools[key])
        pools[key]["remaining"] = min(values) if values else None
    return pools
