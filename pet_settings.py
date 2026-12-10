"""Compatible settings layout for the pet core and information modules."""

from __future__ import annotations

from localization import normalize_language
from usage_budget import normalize_budget

SETTINGS_SCHEMA = 3
SESSION_LAYOUT_KEYS = ("pinned", "expanded")
QUOTA_MODULE_ID = "quota"
QUOTA_SOURCE_IDS = ("sg", "bot", "cm", "om", "cx", "cl")
CURSOR_MODEL_ROWS = ("cm", "om")
LEGACY_QUOTA_SOURCE_IDS = ("sg", "bot", "cm", "om")
DEFAULT_QUOTA_ENABLED = {key: key not in LEGACY_QUOTA_SOURCE_IDS for key in QUOTA_SOURCE_IDS}
CLOCK_MODULE_ID = "clock"
CLOCK_SOURCE_IDS = ("time", "timer")
DEFAULT_CLOCK_ENABLED = {key: True for key in CLOCK_SOURCE_IDS}
USAGE_MODULE_ID = "usage"
INFO_PANELS = ("quota", "clock", USAGE_MODULE_ID)
LAYERS = ("pet", "interaction", "modules", "system")


def _as_dict(value: object) -> dict:
    return dict(value) if isinstance(value, dict) else {}


def normalize_enabled(raw: object) -> dict[str, bool]:
    enabled = dict(DEFAULT_QUOTA_ENABLED)
    if not isinstance(raw, dict):
        return enabled
    for key in QUOTA_SOURCE_IDS:
        if key in raw:
            enabled[key] = bool(raw[key])
    # The settings switch covers both model meters. Preserve any earlier
    # Cursor opt-in when loading settings written with separate switches.
    cursor_enabled = any(enabled[key] for key in CURSOR_MODEL_ROWS)
    enabled.update(dict.fromkeys(CURSOR_MODEL_ROWS, cursor_enabled))
    if "cx" not in raw and ("cx5" in raw or "cxw" in raw):
        enabled["cx"] = bool(raw.get("cx5", True)) or bool(raw.get("cxw", True))
    return enabled


def legacy_quota_fetch_options(raw: object) -> dict[str, bool]:
    enabled = normalize_enabled(raw)
    return {
        "include_grok": enabled["sg"],
        "include_cursor": any(enabled[key] for key in ("bot", "cm", "om")),
    }


def quota_module_enabled(state: dict | None) -> bool:
    values = (state or {}).get("enabled") or {}
    return any(bool(values.get(key, False)) for key in QUOTA_SOURCE_IDS)


def normalize_clock_enabled(raw: object) -> dict[str, bool]:
    enabled = dict(DEFAULT_CLOCK_ENABLED)
    if not isinstance(raw, dict):
        return enabled
    for key in CLOCK_SOURCE_IDS:
        if key in raw:
            enabled[key] = bool(raw[key])
    return enabled


def clock_module_enabled(state: dict | None) -> bool:
    clock = _as_dict(_as_dict((state or {}).get("modules")).get(CLOCK_MODULE_ID))
    enabled = normalize_clock_enabled(clock.get("enabled"))
    return any(bool(enabled.get(key, False)) for key in CLOCK_SOURCE_IDS)


def normalize_info_panel(value: object) -> str:
    text = str(value or "").strip()
    return text if text in INFO_PANELS else "quota"


def normalize_usage_settings(raw: object) -> dict:
    settings = _as_dict(raw)
    hour = settings.get("day_start")
    result = {"day_start": hour if type(hour) is int and 0 <= hour <= 6 else 0,
              "hide_projects": settings.get("hide_projects") is True}
    if type(settings.get("enabled")) is bool:
        result["enabled"] = settings["enabled"]
    if settings.get("estimate_cost") is True:
        result["estimate_cost"] = True
    if settings.get("cursor_capture") is True:
        result["cursor_capture"] = True
    budget = normalize_budget(settings.get("budget"))
    if budget:
        result["budget"] = budget
    return result


def clamp_info_panel(panel: str, available: tuple[str, ...]) -> str:
    if panel in available:
        return panel
    return available[0] if available else "quota"


def _quota_enabled_from(data: dict, modules: dict) -> dict[str, bool]:
    if isinstance(data.get("enabled"), dict):
        return normalize_enabled(data["enabled"])
    quota = _as_dict(modules.get(QUOTA_MODULE_ID))
    return normalize_enabled(quota.get("enabled"))


def normalize_state(raw: object) -> dict:
    """Classify v0.3 flat keys into pet / interaction / modules / system.

    Flat aliases stay in the result so current callers and older installs keep
    working. A broken quota blob must not drop pet-core fields.
    Autostart lives in hooks and scheduled tasks, not this file.
    """
    data = _as_dict(raw)
    for key in SESSION_LAYOUT_KEYS:
        data.pop(key, None)

    pet = _as_dict(data.get("pet"))
    interaction = _as_dict(data.get("interaction"))
    modules = _as_dict(data.get("modules"))
    system = _as_dict(data.get("system"))

    if "skin" in data:
        pet["skin"] = data["skin"]
    if "x" in data:
        pet["x"] = data["x"]
    if "y" in data:
        pet["y"] = data["y"]
    if "check_updates" in data:
        system["check_updates"] = data["check_updates"]
    if "last_update_check" in data:
        system["last_update_check"] = data["last_update_check"]
    if "language" in data:
        system["language"] = normalize_language(data["language"])
    else:
        system["language"] = normalize_language(system.get("language"))
    panel = data.get("info_panel")
    if panel is None:
        panel = interaction.get("info_panel")
    interaction["info_panel"] = normalize_info_panel(panel)

    enabled = _quota_enabled_from(data, modules)
    schema = data.get("schema")
    if not isinstance(schema, int) or schema < SETTINGS_SCHEMA:
        # Earlier versions saved all four defaults as True with no record of
        # which switches the user touched. Require a fresh opt-in after upgrade.
        enabled.update(dict.fromkeys(LEGACY_QUOTA_SOURCE_IDS, False))
    quota = _as_dict(modules.get(QUOTA_MODULE_ID))
    quota["enabled"] = enabled
    modules[QUOTA_MODULE_ID] = quota

    clock = _as_dict(modules.get(CLOCK_MODULE_ID))
    clock["enabled"] = normalize_clock_enabled(clock.get("enabled"))
    if "timer_running" in clock:
        clock["timer_running"] = bool(clock.get("timer_running"))
    if "timer_accumulated_ms" in clock:
        try:
            clock["timer_accumulated_ms"] = max(0.0, float(clock.get("timer_accumulated_ms") or 0))
        except (TypeError, ValueError):
            clock["timer_accumulated_ms"] = 0.0
    modules[CLOCK_MODULE_ID] = clock
    if USAGE_MODULE_ID in modules:
        modules[USAGE_MODULE_ID] = normalize_usage_settings(modules[USAGE_MODULE_ID])

    out = dict(data)
    out["schema"] = SETTINGS_SCHEMA
    out["pet"] = pet
    out["interaction"] = interaction
    out["modules"] = modules
    out["system"] = system
    out["enabled"] = enabled
    if "skin" in pet:
        out["skin"] = pet["skin"]
    if "x" in pet:
        out["x"] = pet["x"]
    if "y" in pet:
        out["y"] = pet["y"]
    if "check_updates" in system:
        out["check_updates"] = system["check_updates"]
    if "last_update_check" in system:
        out["last_update_check"] = system["last_update_check"]
    out["language"] = system["language"]
    out["info_panel"] = interaction["info_panel"]
    return out
