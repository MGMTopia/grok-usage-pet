#!/usr/bin/env python3
"""Desktop pet that shows SuperGrok + Grok Bot remaining usage."""

from __future__ import annotations

import json
import math
import os
import queue
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import Menu, filedialog, messagebox, simpledialog
from tkinter import font as tkfont

if getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))))
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import fetch_usage as fu
import cursor_hooks
import local_usage_sources
import skin_catalog
import app_update
import info_modules
import clock_module
import ui_kit
import ui_tokens
import usage_budget
import usage_pricing
import usage_stats
from token_ledger import usage_day
from localization import LANGUAGE_NAMES, SUPPORTED_LANGUAGES, normalize_language, tr
from app_version import APP_DISPLAY_NAME, APP_VERSION, INSTALL_MARKER_NAME, INSTALL_MARKER_VALUE
from snapshot_store import write_text_atomic
from pet_settings import (
    CURSOR_MODEL_ROWS,
    DEFAULT_QUOTA_ENABLED,
    LEGACY_QUOTA_SOURCE_IDS,
    SESSION_LAYOUT_KEYS,
    clamp_info_panel,
    normalize_enabled,
    normalize_info_panel,
    normalize_state,
    normalize_usage_settings,
)
from pet_view_model import (
    GROK_USAGE_URL,
    POOL_META,
    QUOTA_FAQ_URL,
    build_pools,
    format_pool_pct,
    pool_remainings,
    pool_tip_lines,
    remaining_bar_level,
    visible_quota_rows,
)
from skin_catalog import SkinCatalog

DATA_DIR = fu.data_dir()
LOCK_FILE = DATA_DIR / "pet.lock"
RAISE_FILE = DATA_DIR / "pet.raise"
STATE_FILE = DATA_DIR / "pet_state.json"
SKINS_DIR = fu.resource_dir() / "skins"
LEGACY_ASSETS = fu.resource_dir() / "assets"
DEFAULT_SKIN_ID = "crt-crab"
DEFAULT_THEME_PRESET = "soft"
ASSETS = LEGACY_ASSETS
SPRITE_EDGE_MODE = "matte-free"
HOOK_FILE = fu.grok_home() / "hooks" / "usage-pet.json"
CURSOR_HOOK_FILE = Path.home() / ".cursor" / "hooks.json"
CURSOR_HOOK_MARKER = cursor_hooks.MARKER
GROK_HOOK_MARKER = "grok-usage-pet"
BG = "#1b1b1f"
CHROMA = "#ff00ff"
CHROMA_RGB = (255, 0, 255)
_ALPHA_HARD_LUT = bytes(255 if value >= 96 else 0 for value in range(256))
_ALPHA_SOFT_LUT = bytes(0 if value < 16 else value for value in range(256))
REFRESH_MS = 60_000
TICK_MS = 40
USAGE_ACTIONS = ("usage:report", "usage:budget_mute")
MAX_ANIM_ELAPSED_MS = 250
LOOK_SECTORS = 16
LOOK_STEP_DEGREES = 360.0 / LOOK_SECTORS
LOOK_TRANSITION_MS = 55
LOOK_SECTOR_HYSTERESIS_DEGREES = 2.5
LOOK_ENTER_DISTANCE = (48, 330)
LOOK_STAY_DISTANCE = (32, 360)
COLLAPSE_MS = 380
IDLE_WAVE_S = 300.0
CELL_W = 192
CELL_H = 208
SPRITE_W = 192
SPRITE_H = 208
# Skin manifests pick a preset via theme.preset. "classic" is compatibility-only.
STYLES = {
    "classic": {
        "row_h": 38,
        "bubble_w": 280,
        "bubble_top": 8,
        "bubble_fill": "#111111",
        "bubble_outline": "#333333",
        "bubble_shadow": "#111111",
        "label": "#9aa0a6",
        "label_hot": "#e8e8e8",
        "bar_track": "#2a2a2a",
        "bar_ok": "#3ddc97",
        "bar_mid": "#f5c542",
        "bar_low": "#ff6b6b",
        "bar_layer_light": "#86e0b8",
        "bar_layer_dark": "#1f9a64",
        "pct": "#ffffff",
        "tip_fill": "#16161c",
        "tip_outline": "#5eead4",
        "tip_title": "#5eead4",
        "tip_text": "#f4f4f5",
        "spinner": "#5eead4",
        "font": ("Microsoft YaHei UI", 8),
        "font_title": ("Microsoft YaHei UI", 8, "bold"),
        "font_ui": ("Microsoft YaHei UI", 10),
        "settings_bg": "#1b1b1f",
        "settings_fg": "#e8e8e8",
        "settings_muted": "#9aa0a6",
        "settings_text": "#f4f4f5",
        "settings_select": "#111111",
        "settings_active": "#ffffff",
        "muted": "#9aa0a6",
        "radius": 0,
        "accent": "#5eead4",
        "inner": "#16161c",
        "decoration": "none",
        "bar_style": "square",
        "bubble_style": "classic",
        "tip_style": "square",
    },
    "kawaii": {
        "row_h": 44,
        "bubble_w": 292,
        "bubble_top": 20,
        "bubble_bottom": 14,
        "bubble_fill": "#fff7f2",
        "bubble_outline": "#e4b6ad",
        "bubble_shadow": "#efd2c8",
        "label": "#7a5348",
        "label_hot": "#c4453c",
        "bar_track": "#f4e0d8",
        "bar_ok": "#e07a7a",
        "bar_mid": "#e0b36a",
        "bar_low": "#c94b4b",
        "bar_layer_light": "#e8a49a",
        "bar_layer_dark": "#c4453c",
        "pct": "#7a5348",
        "tip_fill": "#fffaf6",
        "tip_outline": "#e4b6ad",
        "tip_title": "#c4453c",
        "tip_text": "#6b4a42",
        "spinner": "#c94b4b",
        "font": ("Microsoft YaHei UI", 9),
        "font_title": ("Microsoft YaHei UI", 9, "bold"),
        "font_ui": ("Microsoft YaHei UI", 10),
        "settings_bg": "#fff7f2",
        "settings_fg": "#5a4038",
        "settings_muted": "#a07a72",
        "settings_text": "#5a4038",
        "settings_select": "#f4e0d8",
        "settings_active": "#c4453c",
        "muted": "#a07a72",
        "radius": 18,
        "accent": "#c94b4b",
        "inner": "#ffffff",
        "decoration": "bow",
        "bar_style": "rounded",
        "bubble_style": "rounded",
        "tip_style": "rounded",
    },
}
STYLES["soft"] = dict(STYLES["kawaii"])
STYLES["soft"]["radius"] = 28
STYLES["tech"] = {
    "row_h": 44,
    "bubble_w": 292,
    "bubble_top": 20,
    "bubble_bottom": 14,
    "bubble_fill": "#10243A",
    "bubble_outline": "#2A6B7A",
    "bubble_shadow": "#0A1826",
    "label": "#9ED8E0",
    "label_hot": "#45DFF2",
    "bar_track": "#163044",
    "bar_ok": "#3DDC97",
    "bar_mid": "#E0B36A",
    "bar_low": "#E05A5A",
    "bar_layer_light": "#7BE7C4",
    "bar_layer_dark": "#2BB07A",
    "pct": "#D7F6FA",
    "tip_fill": "#10243A",
    "tip_outline": "#45DFF2",
    "tip_title": "#45DFF2",
    "tip_text": "#D7F6FA",
    "spinner": "#45DFF2",
    "font": ("Microsoft YaHei UI", 9),
    "font_title": ("Microsoft YaHei UI", 9, "bold"),
    "font_ui": ("Microsoft YaHei UI", 10),
    "settings_bg": "#0C1C2A",
    "settings_fg": "#D7F6FA",
    "settings_muted": "#7AA3A8",
    "settings_text": "#D7F6FA",
    "settings_select": "#163044",
    "settings_active": "#45DFF2",
    "muted": "#7AA3A8",
    "radius": 28,
    "accent": "#45DFF2",
    "inner": "#163044",
    "decoration": "circuit",
    "bar_style": "rounded",
    "bubble_style": "rounded",
    "tip_style": "rounded",
}
_THEME_COLOR_KEYS = {
    "bubbleFill": "bubble_fill",
    "bubbleOutline": "bubble_outline",
    "bubbleShadow": "bubble_shadow",
    "label": "label",
    "labelHot": "label_hot",
    "barTrack": "bar_track",
    "barOk": "bar_ok",
    "barMid": "bar_mid",
    "barLow": "bar_low",
    "percentage": "pct",
    "tipFill": "tip_fill",
    "tipOutline": "tip_outline",
    "tipTitle": "tip_title",
    "tipText": "tip_text",
    "spinner": "spinner",
    "accent": "accent",
    "inner": "inner",
    "settingsBackground": "settings_bg",
    "settingsForeground": "settings_fg",
    "settingsMuted": "settings_muted",
    "muted": "muted",
    "barLayerLight": "bar_layer_light",
    "barLayerDark": "bar_layer_dark",
}
_THEME_ENUM_KEYS = {
    "bubbleStyle": ("bubble_style", {"rounded", "classic"}),
    "barStyle": ("bar_style", {"rounded", "square"}),
    "tipStyle": ("tip_style", {"rounded", "square"}),
    "decoration": ("decoration", {"none", "bow", "circuit"}),
    "bubbleDecoration": ("bubble_decoration", {"none", "bow", "circuit", "paw", "beret", "pcb"}),
}
_SESSION_LAYOUT_KEYS = SESSION_LAYOUT_KEYS
_ACTIVE_STYLE: dict | None = None
_THEME_PRESETS = ("tech", "soft", "classic")
BUBBLE_ROWS = ("sg", "bot", "cm", "om", "cx", "cl")
ROW_LABELS = {key: POOL_META[key]["title"] for key in BUBBLE_ROWS}
DEFAULT_ENABLED = dict(DEFAULT_QUOTA_ENABLED)
ATLAS_NAME = "spritesheet.webp"
ATLAS_SIZE = (1536, 2288)
ANIMATIONS = {
    "idle": (0, 6),
    "running-right": (1, 8),
    "running-left": (2, 8),
    "waving": (3, 4),
    "jumping": (4, 5),
    "failed": (5, 8),
    "waiting": (6, 6),
    "running": (7, 6),
    "review": (8, 6),
}
ANIM_MS = {
    "idle": 260,
    "running-right": 110,
    "running-left": 110,
    "waving": 170,
    "jumping": 140,
    "failed": 200,
    "waiting": 200,
    "running": 140,
    "review": 200,
}
ONESHOT_ANIMS = {"jumping", "waving", "failed", "waiting"}
LOOK_ROWS = ((9, 8), (10, 8))

try:
    from PIL import Image, ImageDraw, ImageTk
except ImportError:
    Image = None
    ImageDraw = None
    ImageTk = None


SKIN_CATALOG = SkinCatalog(
    SKINS_DIR,
    DEFAULT_SKIN_ID,
    ANIMATIONS,
    ANIM_MS,
)


def _frame_clock_steps(accumulator_ms: float, elapsed_ms: float, delay_ms: int) -> tuple[int, float]:
    """Return due animation steps while preserving sub-frame timing remainder."""
    delay = max(1, int(delay_ms))
    elapsed = max(0.0, min(float(elapsed_ms), float(MAX_ANIM_ELAPSED_MS)))
    total = max(0.0, float(accumulator_ms)) + elapsed
    steps = int(total // delay)
    return steps, total - steps * delay


def quota_fetch_oneshot(
    remainings: list[float],
    *,
    error: bool = False,
    has_snap: bool = True,
) -> str | None:
    """Pick the one-shot to play after a usable quota fetch."""
    worst = min(remainings) if remainings else None
    if worst is not None and worst < 20:
        return "failed"
    if not remainings and error and has_snap:
        return "failed"
    if worst is not None and worst > 20:
        return "waiting"
    return None


def idle_wave_due(last_activity: float, now: float, idle_s: float = IDLE_WAVE_S) -> bool:
    return (now - last_activity) >= idle_s


def quota_sources_enabled(enabled: dict[str, bool] | None) -> bool:
    """Return whether any optional quota provider is enabled.

    The desktop-pet core must remain usable when every information source is
    disabled.  Keep this check limited to the known provider keys so legacy
    or future settings cannot accidentally enable network work.
    """
    values = enabled or {}
    return any(bool(values.get(key, False)) for key in BUBBLE_ROWS)


def resolve_animation_state(
    *,
    dragging: bool,
    drag_dx: int,
    oneshot: str | None,
    look_target: int | None,
    snapshot_present: bool,
    busy: bool,
    bars_visible: bool,
    animations: dict[str, list] | set[str],
    quota_enabled: bool = True,
    current_animation: str | None = None,
) -> str | None:
    """Resolve the explicit animation priority without touching UI state."""
    available = set(animations)
    if dragging:
        if drag_dx < 0 and "running-left" in available:
            return "running-left"
        if drag_dx > 0 and "running-right" in available:
            return "running-right"
        if current_animation in ("running-left", "running-right") and current_animation in available:
            return current_animation
        if "idle" in available:
            return "idle"
    if oneshot and oneshot in available:
        return oneshot
    # Look frames live in the separate `_looks` collection rather than the
    # ordinary animation map, so the target itself is the availability signal.
    if look_target is not None:
        return "look"
    if not quota_enabled:
        return "idle" if "idle" in available else None
    if not snapshot_present and "waiting" in available:
        return "waiting"
    if busy and "running" in available:
        return "running"
    if bars_visible and "review" in available:
        return "review"
    if "idle" in available:
        return "idle"
    return None


def _angular_distance_degrees(left: float, right: float) -> float:
    """Smallest unsigned distance between two headings."""
    return abs((float(left) - float(right) + 180.0) % 360.0 - 180.0)


def _step_circular_index(current: int, target: int, size: int = LOOK_SECTORS) -> int:
    """Move one slot toward target using the shortest path around a ring."""
    if size <= 0:
        raise ValueError("size must be positive")
    current %= size
    target %= size
    delta = (target - current) % size
    if delta == 0:
        return current
    if delta > size // 2:
        return (current - 1) % size
    return (current + 1) % size


def skin_folder(skin_id: str) -> Path:
    return SKIN_CATALOG.folder(skin_id)


def load_skin_spec(skin_id: str) -> dict:
    return SKIN_CATALOG.load_spec(skin_id)


def skin_atlas_path(skin_id: str) -> Path | None:
    return SKIN_CATALOG.atlas_path(skin_id)


def skin_ready(skin_id: str) -> bool:
    return SKIN_CATALOG.ready(skin_id)


def list_skins() -> list[dict]:
    return SKIN_CATALOG.list_specs()


def app_icon_paths(skin_id: str) -> tuple[Path, Path]:
    folder = skin_folder(skin_id)
    return folder / "app.ico", folder / "app.png"


def load_skin_icon_image(skin_id: str, size: int | None = None):
    if Image is None:
        return None
    ico, png = app_icon_paths(skin_id)
    for path in (png, ico):
        if not path.is_file():
            continue
        try:
            image = Image.open(path).convert("RGBA")
        except OSError:
            continue
        if size is not None:
            side = max(16, int(size))
            if image.size != (side, side):
                resample = getattr(getattr(Image, "Resampling", Image), "NEAREST", Image.NEAREST)
                image = image.resize((side, side), resample)
        return image
    return None


def active_skin_id() -> str:
    name = ASSETS.name
    if (SKINS_DIR / name / "pet.json").is_file():
        return name
    return DEFAULT_SKIN_ID


def activate_skin(skin_id: str) -> str:
    global ASSETS, CELL_W, CELL_H, SPRITE_W, SPRITE_H, ATLAS_SIZE, ATLAS_NAME, ANIMATIONS, ANIM_MS, LOOK_ROWS, _ACTIVE_STYLE, SPRITE_EDGE_MODE
    if not skin_ready(skin_id):
        skin_id = DEFAULT_SKIN_ID
    spec = load_skin_spec(skin_id)
    atlas = spec.get("atlas") or {}
    CELL_W = int(atlas.get("cellWidth") or 192)
    CELL_H = int(atlas.get("cellHeight") or 208)
    SPRITE_W = CELL_W
    SPRITE_H = CELL_H
    ATLAS_SIZE = (int(atlas.get("width") or 1536), int(atlas.get("height") or 2288))
    ATLAS_NAME = str(spec.get("spritesheetPath") or "spritesheet.webp")
    parsed: dict[str, tuple[int, int]] = {}
    ms: dict[str, int] = {}
    for name, cfg in (spec.get("animations") or {}).items():
        if not isinstance(cfg, dict):
            continue
        parsed[name] = (int(cfg["row"]), int(cfg["frames"]))
        if cfg.get("ms") is not None:
            ms[name] = int(cfg["ms"])
    if parsed:
        ANIMATIONS = parsed
    if ms:
        ANIM_MS = {**ANIM_MS, **ms}
    look = spec.get("look") or {}
    rows = look.get("rows") or [9, 10]
    fpr = int(look.get("framesPerRow") or 8)
    LOOK_ROWS = tuple((int(row), fpr) for row in rows)
    folder = skin_folder(skin_id)
    if not (folder / ATLAS_NAME).exists() and skin_id == "original":
        folder = LEGACY_ASSETS
    ASSETS = folder
    SPRITE_EDGE_MODE = str(spec["spriteEdgeMode"])
    _ACTIVE_STYLE = resolve_theme(spec.get("theme"))
    return str(spec.get("id") or skin_id)


def _parse_hex_color(value: object) -> str | None:
    if not isinstance(value, str) or len(value) != 7 or not value.startswith("#"):
        return None
    body = value[1:]
    if all(ch in "0123456789abcdefABCDEF" for ch in body):
        return value
    return None


def _blend_hex(left: str, right: str, amount: float) -> str:
    src = _parse_hex_color(left)
    dst = _parse_hex_color(right)
    if src is None or dst is None:
        return left
    t = max(0.0, min(1.0, float(amount)))
    mixed = []
    for i in (1, 3, 5):
        a = int(src[i : i + 2], 16)
        b = int(dst[i : i + 2], 16)
        mixed.append(int(a + (b - a) * t))
    return f"#{mixed[0]:02x}{mixed[1]:02x}{mixed[2]:02x}"


def remaining_bar_fill(value, ui: dict, *, tone: str | None = None) -> str:
    level = remaining_bar_level(value)
    fill = ui[{"ok": "bar_ok", "mid": "bar_mid", "low": "bar_low"}[level]]
    if tone == "dark":
        return _blend_hex(fill, "#000000", 0.18)
    return fill


def resolve_theme(theme: object) -> dict:
    payload = theme if isinstance(theme, dict) else {}
    preset_name = payload.get("preset")
    if preset_name not in _THEME_PRESETS:
        preset_name = DEFAULT_THEME_PRESET
    resolved = dict(STYLES[preset_name])
    resolved["bubble_decoration"] = resolved["decoration"]
    for json_key, (style_key, allowed) in _THEME_ENUM_KEYS.items():
        raw = payload.get(json_key)
        if isinstance(raw, str) and raw in allowed:
            resolved[style_key] = raw
    bubble_mark = payload.get("bubbleDecoration")
    if not isinstance(bubble_mark, str) or bubble_mark not in {"none", "bow", "circuit", "paw", "beret", "pcb"}:
        resolved["bubble_decoration"] = resolved["decoration"]
    for json_key, style_key in _THEME_COLOR_KEYS.items():
        parsed = _parse_hex_color(payload.get(json_key))
        if parsed is not None:
            resolved[style_key] = parsed
    radius = payload.get("radius")
    if radius is not None:
        try:
            resolved["radius"] = max(0, min(28, int(radius)))
        except (TypeError, ValueError):
            pass
    return resolved


def _hex_rgb(value: str) -> tuple[int, int, int]:
    parsed = _parse_hex_color(value) or "#000000"
    return int(parsed[1:3], 16), int(parsed[3:5], 16), int(parsed[5:7], 16)


def bubble_decoration_ops(mark: str, ui: dict) -> list[dict]:
    """Canvas ops for the quota-bubble emblem, centered at (0, 0)."""
    kind = mark if mark in {"bow", "circuit", "paw", "beret", "pcb"} else "none"
    if kind == "bow":
        red = ui.get("accent", "#c94b4b")
        edge = _blend_hex(red, "#000000", 0.25)
        inner = _blend_hex(red, "#ffffff", 0.28)
        return [
            {"op": "oval", "xy": (-8, -5, -1, 5), "fill": red, "outline": edge, "width": 1},
            {"op": "oval", "xy": (1, -5, 8, 5), "fill": red, "outline": edge, "width": 1},
            {"op": "oval", "xy": (-2.5, -3, 2.5, 3), "fill": inner, "outline": edge, "width": 1},
        ]
    if kind == "circuit":
        accent = ui.get("accent", "#45DFF2")
        return [
            {"op": "line", "xy": (-20, 0, -7, 0), "fill": accent, "width": 2},
            {"op": "line", "xy": (7, 0, 20, 0), "fill": accent, "width": 2},
            {"op": "line", "xy": (0, -9, 0, 9), "fill": accent, "width": 2},
            {"op": "oval", "xy": (-5, -5, 5, 5), "fill": "", "outline": accent, "width": 2},
            {"op": "oval", "xy": (-22, -3, -16, 3), "fill": "", "outline": accent, "width": 1},
            {"op": "oval", "xy": (16, -3, 22, 3), "fill": "", "outline": accent, "width": 1},
        ]
    if kind == "paw":
        pad = ui["label"]
        edge = ui["bubble_outline"]
        ops = [
            {"op": "oval", "xy": (dx - 3, dy - 3, dx + 3, dy + 3), "fill": pad, "outline": edge, "width": 1}
            for dx, dy in ((-12, -6), (-4, -10), (4, -10), (12, -6))
        ]
        ops.append({"op": "oval", "xy": (-9, 0, 9, 11), "fill": pad, "outline": edge, "width": 1})
        return ops
    if kind == "beret":
        ivory = "#FCF9FD"
        fold = "#EAE3EE"
        underside = _blend_hex(ui["label"], ui["bubble_outline"], 0.45)
        return [
            {
                "op": "polygon",
                "xy": (-18, 2, -8, -3, 9, -1, 19, 5, 13, 8, -8, 8),
                "fill": underside,
                "outline": ui["label"],
                "width": 1,
                "smooth": True,
            },
            {
                "op": "polygon",
                "xy": (-23, 2, -24, -8, -15, -16, 2, -19, 18, -13, 22, -4, 17, 2, 6, -2, -8, -2, -18, 5),
                "fill": ivory,
                "outline": ui["label"],
                "width": 2,
                "smooth": True,
            },
            {
                "op": "line",
                "xy": (-16, -2, -6, -8, 7, -9, 16, -4),
                "fill": fold,
                "width": 2,
                "smooth": True,
            },
        ]
    if kind == "pcb":
        board = ui["bar_track"]
        trace = ui["accent"]
        edge = ui["bubble_outline"]
        ops = [
            {"op": "rect", "xy": (-22, -12, 22, 12), "fill": board, "outline": edge, "width": 2},
        ]
        for px in (-18, 18):
            for py in (-8, 8):
                ops.append({
                    "op": "oval",
                    "xy": (px - 1.5, py - 1.5, px + 1.5, py + 1.5),
                    "fill": ui["bubble_fill"],
                    "outline": trace,
                    "width": 1,
                })
        ops.extend([
            {"op": "line", "xy": (-13, -5, -4, -5, -4, 4, 11, 4), "fill": trace, "width": 2},
            {"op": "line", "xy": (13, -6, 3, -6, 3, -2), "fill": trace, "width": 2},
            {"op": "rect", "xy": (-2, -3, 6, 5), "fill": board, "outline": trace, "width": 1},
            {"op": "oval", "xy": (-16, -7, -12, -3), "fill": trace, "outline": "", "width": 0},
            {"op": "oval", "xy": (9, 2, 13, 6), "fill": trace, "outline": "", "width": 0},
        ])
        return ops
    return []


def paint_bubble_decoration(canvas, x: float, y: float, ui: dict, mark: str | None = None) -> None:
    kind = mark if mark is not None else (ui.get("bubble_decoration") or "none")
    for item in bubble_decoration_ops(kind, ui):
        xy = tuple(coord + (x if i % 2 == 0 else y) for i, coord in enumerate(item["xy"]))
        op = item["op"]
        fill = item.get("fill") or ""
        outline = item.get("outline") or ""
        width = int(item.get("width") or 0)
        smooth = bool(item.get("smooth"))
        if op == "oval":
            canvas.create_oval(*xy, fill=fill, outline=outline, width=width)
        elif op == "rect":
            canvas.create_rectangle(*xy, fill=fill, outline=outline, width=width)
        elif op == "polygon":
            canvas.create_polygon(*xy, fill=fill, outline=outline, width=max(1, width), smooth=smooth)
        elif op == "line":
            canvas.create_line(*xy, fill=fill or outline, width=max(1, width), smooth=smooth)


def render_bubble_decoration_icon(ui: dict, size: int = 256):
    if Image is None or ImageDraw is None:
        raise RuntimeError("Pillow is required to render theme icons")
    canvas = max(64, int(size))
    img = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = canvas * 0.08
    draw.rounded_rectangle(
        (pad, pad, canvas - pad, canvas - pad),
        radius=canvas * 0.22,
        fill=_hex_rgb(ui["bubble_fill"]) + (255,),
        outline=_hex_rgb(ui["bubble_outline"]) + (255,),
        width=max(2, canvas // 64),
    )
    ops = bubble_decoration_ops(ui.get("bubble_decoration") or "none", ui)
    if not ops:
        return img
    xs: list[float] = []
    ys: list[float] = []
    for item in ops:
        xy = item["xy"]
        xs.extend(xy[0::2])
        ys.extend(xy[1::2])
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    box_w = max(8.0, max_x - min_x)
    box_h = max(8.0, max_y - min_y)
    inner = canvas * 0.62
    scale = min(inner / box_w, inner / box_h)
    ox = canvas / 2 - (min_x + max_x) / 2 * scale
    oy = canvas / 2 - (min_y + max_y) / 2 * scale

    def mapped(xy: tuple[float, ...]) -> list[float]:
        out = []
        for i, coord in enumerate(xy):
            out.append(coord * scale + (ox if i % 2 == 0 else oy))
        return out

    for item in ops:
        pts = mapped(item["xy"])
        fill = item.get("fill") or ""
        outline = item.get("outline") or ""
        width = max(1, int(round((item.get("width") or 1) * scale)))
        fill_rgb = _hex_rgb(fill) + (255,) if fill else None
        outline_rgb = _hex_rgb(outline) + (255,) if outline else None
        box = (pts[0], pts[1], pts[2], pts[3]) if len(pts) == 4 else None
        if item["op"] == "oval" and box is not None:
            draw.ellipse(box, fill=fill_rgb, outline=outline_rgb, width=width if outline_rgb else 0)
        elif item["op"] == "rect" and box is not None:
            draw.rectangle(box, fill=fill_rgb, outline=outline_rgb, width=width if outline_rgb else 0)
        elif item["op"] == "polygon":
            draw.polygon(list(zip(pts[0::2], pts[1::2])), fill=fill_rgb, outline=outline_rgb)
        elif item["op"] == "line":
            draw.line(list(zip(pts[0::2], pts[1::2])), fill=outline_rgb or fill_rgb, width=width)
    return img


def style() -> dict:
    return _ACTIVE_STYLE if _ACTIVE_STYLE is not None else resolve_theme({})


def _apply_ui_fonts(family: str) -> None:
    fonts = {
        "font": (family, 9),
        "font_title": (family, 9, "bold"),
        "font_ui": (family, 10),
    }
    for name in ("kawaii", "soft", "tech"):
        STYLES[name].update(fonts)
    if _ACTIVE_STYLE is not None:
        _ACTIVE_STYLE.update(fonts)


def pick_ui_fonts(root: tk.Tk) -> None:
    families = {name.lower() for name in tkfont.families(root)}
    cute = None
    for name in ("幼圆", "YouYuan", "Yu Gothic", "Microsoft YaHei UI", "Segoe UI"):
        if name.lower() in families:
            cute = name
            break
    if not cute:
        cute = "Microsoft YaHei UI"
    _apply_ui_fonts(cute)


def canvas_round_rect(canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float, r: float = 12, **kwargs):
    r = max(0.0, min(float(r), (x2 - x1) / 2, (y2 - y1) / 2))
    points = [
        x1 + r, y1,
        x1 + r, y1,
        x2 - r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1 + r,
        x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, splinesteps=20, **kwargs)


def pid_running(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not handle:
                return False
            try:
                buf = ctypes.create_unicode_buffer(260)
                size = wintypes.DWORD(260)
                ok = ctypes.windll.kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
                name = buf.value.lower() if ok else ""
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
            return "python" in name or "grokusagepet" in name
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def claim_singleton() -> bool:
    if LOCK_FILE.exists():
        try:
            old = int(LOCK_FILE.read_text(encoding="utf-8").strip() or "0")
        except ValueError:
            old = 0
        if old and old != os.getpid() and pid_running(old):
            RAISE_FILE.write_text("1", encoding="utf-8")
            return False
    LOCK_FILE.write_text(str(os.getpid()), encoding="utf-8")
    return True


def load_state() -> dict:
    raw: dict = {}
    if STATE_FILE.exists():
        try:
            loaded = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            loaded = {}
        if isinstance(loaded, dict):
            raw = loaded
    return normalize_state(raw)


def save_state(data: dict) -> None:
    current = load_state()
    current.update(data)
    current = normalize_state(current)
    write_text_atomic(STATE_FILE, json.dumps(current, ensure_ascii=False, indent=2) + "\n")


def load_enabled() -> dict[str, bool]:
    if not STATE_FILE.exists():
        return dict(DEFAULT_ENABLED)
    return normalize_enabled(load_state().get("enabled"))


def load_clock_state() -> dict:
    clock = ((load_state().get("modules") or {}).get("clock") or {}) if STATE_FILE.exists() else {}
    return clock_module.normalize_clock_state(clock)


def _windows_sprite_rgb(im, *, hard_edge: bool):
    """Produce a color-keyed RGB sprite without a magenta matte on Chujiu."""
    im = im.convert("RGBA")
    alpha = im.getchannel("A")
    bg = Image.new("RGBA", im.size, (*CHROMA_RGB, 255))
    if hard_edge:
        # Windows -transparentcolor removes only exact key pixels. Blending a
        # translucent fur pixel against the key leaves a visible purple rim.
        # Keep the pet's own RGB at the silhouette; make the key binary.
        # Use a 256-byte LUT; a Python callback here freezes skin loads.
        mask = alpha.point(_ALPHA_HARD_LUT)
        bg.paste(im, (0, 0), mask)
    else:
        im.putalpha(alpha.point(_ALPHA_SOFT_LUT))
        bg.alpha_composite(im)
    return bg.convert("RGB")


def _to_photo(im):
    im = im.convert("RGBA")
    if os.name == "nt":
        return ImageTk.PhotoImage(
            _windows_sprite_rgb(im, hard_edge=SPRITE_EDGE_MODE == "matte-free")
        )
    alpha = im.getchannel("A").point(_ALPHA_SOFT_LUT)
    im.putalpha(alpha)
    return ImageTk.PhotoImage(im)


def _open_skin_image(
    path: Path,
    allowed_formats: set[str],
    *,
    expected_size: tuple[int, int] | None = None,
):
    if Image is None:
        return None
    try:
        with Image.open(path) as source:
            image_format = str(source.format or "").upper()
            width, height = source.size
            if image_format not in allowed_formats:
                return None
            if width <= 0 or height <= 0 or width * height > skin_catalog.MAX_ATLAS_PIXELS:
                return None
            if expected_size is not None and source.size != expected_size:
                return None
            source.load()
            return source.convert("RGBA")
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return None


def load_sprite(name: str, height: int):
    if Image is None or ImageTk is None:
        return None
    path = ASSETS / name
    if not path.exists():
        return None
    im = _open_skin_image(path, {"ICO", "PNG", "WEBP"})
    if im is None:
        return None
    ratio = height / im.height
    im = im.resize((max(1, int(im.width * ratio)), height), Image.Resampling.NEAREST)
    return _to_photo(im)


def load_atlas_frames() -> dict[str, list]:
    if Image is None or ImageTk is None:
        return {}
    path = ASSETS / ATLAS_NAME
    if not path.exists():
        return {}
    atlas = _open_skin_image(path, {"WEBP"}, expected_size=ATLAS_SIZE)
    if atlas is None:
        return {}
    scale = SPRITE_H / CELL_H
    dw = max(1, int(CELL_W * scale))
    dh = SPRITE_H
    resample = Image.Resampling.NEAREST
    frames: dict[str, list] = {}
    for name, (row, count) in ANIMATIONS.items():
        clip: list = []
        for column in range(count):
            box = (
                column * CELL_W,
                row * CELL_H,
                (column + 1) * CELL_W,
                (row + 1) * CELL_H,
            )
            im = atlas.crop(box)
            if (dw, dh) != (CELL_W, CELL_H):
                im = im.resize((dw, dh), resample)
            clip.append(_to_photo(im))
        frames[name] = clip
    looks: list = []
    for row, count in LOOK_ROWS:
        for column in range(count):
            box = (
                column * CELL_W,
                row * CELL_H,
                (column + 1) * CELL_W,
                (row + 1) * CELL_H,
            )
            im = atlas.crop(box)
            if (dw, dh) != (CELL_W, CELL_H):
                im = im.resize((dw, dh), resample)
            looks.append(_to_photo(im))
    frames["_looks"] = looks
    return frames


CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200


def spawn_kwargs() -> dict:
    kwargs: dict = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
        "cwd": str(fu.install_dir()),
    }
    if os.name == "nt":
        kwargs["creationflags"] = (
            CREATE_NO_WINDOW
            | DETACHED_PROCESS
            | CREATE_NEW_PROCESS_GROUP
            | 0x01000000  # CREATE_BREAKAWAY_FROM_JOB
        )
    else:
        kwargs["start_new_session"] = True
    return kwargs


def gui_command() -> tuple[str, list[str]]:
    if fu.is_frozen():
        exe = str(Path(sys.executable).resolve())
        return exe, [exe]
    python = Path(sys.executable)
    if os.name == "nt":
        pythonw = python.with_name("pythonw.exe")
        if pythonw.exists():
            python = pythonw
    script = str((fu.resource_dir() / "pet.py").resolve())
    return str(python), [str(python), script]


def hook_command() -> str:
    _target, args = gui_command()
    parts = args + ["--hook"]
    if os.name == "nt":
        return " ".join(f'"{part}"' for part in parts)
    return " ".join(shlex.quote(part) for part in parts)


def launch_task_name() -> str:
    return "GrokUsagePetKawaiiLaunch" if fu.pack_id() == "kawaii" else "GrokUsagePetLaunch"


def watch_task_name() -> str:
    return "GrokUsagePetKawaiiWatch" if fu.pack_id() == "kawaii" else "GrokUsagePetWatch"


def launch_detached() -> None:
    import watch_apps

    procs = watch_apps.running_procs()
    if not watch_apps.allow_autostart(procs):
        return
    watch_apps.clear_dismissed()
    if os.name == "nt":
        flags = CREATE_NO_WINDOW
        ran = subprocess.run(
            ["schtasks", "/Run", "/TN", launch_task_name()],
            capture_output=True,
            creationflags=flags,
        )
        if ran.returncode == 0:
            return
    _target, args = gui_command()
    subprocess.Popen(args, **spawn_kwargs())


def launcher_bat() -> Path | None:
    if os.name != "nt":
        return None
    bat = fu.install_dir() / "start_pet.bat"
    return bat if bat.exists() else None


def install_hook() -> Path:
    HOOK_FILE.parent.mkdir(parents=True, exist_ok=True)
    command = str(launcher_bat().resolve()) if launcher_bat() else hook_command()
    payload = _grok_hook_payload(command)
    if HOOK_FILE.exists():
        try:
            existing = json.loads(HOOK_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError("Grok hook 配置无法读取，未作修改") from exc
        if not _is_our_grok_hook_payload(existing, command):
            raise RuntimeError("Grok hook 路径已被其他配置使用，未作修改")
    write_text_atomic(HOOK_FILE, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return HOOK_FILE


def _grok_hook_payload(command: str) -> dict:
    return {
        "managedBy": GROK_HOOK_MARKER,
        "hooks": {
            "SessionStart": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": command,
                            "timeout": 15,
                        }
                    ],
                }
            ]
        }
    }


def _is_our_grok_hook_payload(payload: object, command: str | None = None) -> bool:
    if not isinstance(payload, dict):
        return False
    if command is None:
        command = str(launcher_bat().resolve()) if launcher_bat() else hook_command()
    expected = _grok_hook_payload(command)
    if payload == expected:
        return True
    legacy = dict(expected)
    legacy.pop("managedBy", None)
    return payload == legacy


def uninstall_hook() -> None:
    if not HOOK_FILE.exists():
        return
    try:
        payload = json.loads(HOOK_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("Grok hook 配置无法读取，未作修改") from exc
    if not _is_our_grok_hook_payload(payload):
        raise RuntimeError("Grok hook 不属于本程序，未作修改")
    HOOK_FILE.unlink()


def cursor_hook_command() -> str:
    bat = launcher_bat()
    if bat is not None:
        return str(bat.resolve())
    return hook_command()


def _is_our_cursor_hook(entry: object) -> bool:
    return cursor_hooks.is_managed_entry(entry, cursor_hook_command())


def install_cursor_hook() -> Path:
    return cursor_hooks.install(CURSOR_HOOK_FILE, cursor_hook_command())


def sync_watcher() -> None:
    if os.name != "nt":
        return
    ps1 = fu.install_dir() / "register_watch.ps1"
    if not ps1.exists():
        return
    action = "Enable" if any_autostart_on() else "Disable"
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = CREATE_NO_WINDOW
    subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ps1),
            "-Action",
            action,
        ],
        timeout=45,
        **kwargs,
    )


def grok_autostart_on() -> bool:
    if not HOOK_FILE.exists():
        return False
    try:
        return _is_our_grok_hook_payload(json.loads(HOOK_FILE.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError):
        return False


def cursor_autostart_on() -> bool:
    return cursor_hooks.is_enabled(CURSOR_HOOK_FILE, cursor_hook_command())


def _desktop_autostart_on(kind: str) -> bool:
    system = load_state().get("system") or {}
    return bool(system.get(f"autostart_{kind}"))


def chatgpt_autostart_on() -> bool:
    return _desktop_autostart_on("chatgpt")


def claude_autostart_on() -> bool:
    return _desktop_autostart_on("claude")


def any_autostart_on() -> bool:
    return grok_autostart_on() or cursor_autostart_on() or chatgpt_autostart_on() or claude_autostart_on()


def set_desktop_autostart(kind: str, enabled: bool) -> None:
    system = dict(load_state().get("system") or {})
    system[f"autostart_{kind}"] = bool(enabled)
    save_state({"system": system})
    sync_watcher()


def uninstall_cursor_hook(*, all_hooks: bool = False) -> None:
    cursor_hooks.uninstall(CURSOR_HOOK_FILE, cursor_hook_command())
    if all_hooks:
        cursor_hooks.set_usage_hook(CURSOR_HOOK_FILE, None)


APP_TASK_NAMES = (
    "GrokUsagePetLaunch",
    "GrokUsagePetWatch",
    "GrokUsagePetKawaiiLaunch",
    "GrokUsagePetKawaiiWatch",
)
WATCH_TASK_NAMES = tuple(name for name in APP_TASK_NAMES if name.endswith("Watch"))
APP_SHORTCUT_NAMES = (
    "AI Quota Pet.lnk",
    "AI Quota Pet.command",
    "Grok额度宠物.lnk",
    "Grok额度宠物-可爱版.lnk",
    "Grok额度宠物.command",
    "Grok额度宠物-可爱版.command",
)
LEGACY_DATA_NAMES = ("GrokUsagePetKawaii",)


def app_data_directories() -> list[Path]:
    dirs = [DATA_DIR]
    parent = DATA_DIR.parent
    for name in LEGACY_DATA_NAMES:
        path = parent / name
        if path != DATA_DIR:
            dirs.append(path)
    return dirs


_REMOVE_OWNED_TASKS_PS = r"""
$ErrorActionPreference = 'Stop'
$installRoot = [IO.Path]::GetFullPath($env:GROK_USAGE_PET_INSTALL_ROOT).TrimEnd('\')
$taskNames = $env:GROK_USAGE_PET_TASK_NAMES -split '\|'
$productNames = @('GrokUsagePet.exe', 'GrokUsagePetKawaii.exe')
$pythonNames = @('python.exe', 'pythonw.exe')
$sourceScripts = @(
    (Join-Path $installRoot 'pet.py'),
    (Join-Path $installRoot 'watch_apps.py')
)

foreach ($name in $taskNames) {
    try {
        $task = Get-ScheduledTask -TaskPath '\' -TaskName $name -ErrorAction SilentlyContinue
        if (-not $task) { continue }
        $owned = $true
        $seenAction = $false
        foreach ($action in $task.Actions) {
            $seenAction = $true
            $actionOwned = $false
            $raw = [Environment]::ExpandEnvironmentVariables([string]$action.Execute).Trim('"')
            $rawArgs = [Environment]::ExpandEnvironmentVariables([string]$action.Arguments).Trim()
            if (-not [IO.Path]::IsPathRooted($raw)) {
                $owned = $false
                break
            }
            $candidate = [IO.Path]::GetFullPath($raw)
            if (($productNames -icontains [IO.Path]::GetFileName($candidate)) -and
                ([IO.Path]::GetDirectoryName($candidate) -ieq $installRoot)) {
                $actionOwned = $true
            }
            if ((-not $actionOwned) -and ($pythonNames -icontains [IO.Path]::GetFileName($candidate))) {
                foreach ($sourceScript in $sourceScripts) {
                    if (($rawArgs -ieq $sourceScript) -or ($rawArgs -ieq ('"' + $sourceScript + '"'))) {
                        $actionOwned = $true
                        break
                    }
                }
            }
            if (-not $actionOwned) {
                $owned = $false
                break
            }
        }
        if (-not $seenAction) { $owned = $false }
        if (-not $owned) { continue }
        if ($name -like '*Watch') {
            Stop-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
        }
        Unregister-ScheduledTask -TaskPath '\' -TaskName $name -Confirm:$false -ErrorAction Stop
        Write-Output $name
    } catch {
        Write-Output ('ERROR::' + $name + '::' + $_.Exception.Message)
    }
}
"""


def remove_scheduled_tasks() -> tuple[list[str], list[str]]:
    removed: list[str] = []
    errors: list[str] = []
    if os.name != "nt":
        return removed, errors
    env = os.environ.copy()
    env["GROK_USAGE_PET_INSTALL_ROOT"] = str(fu.install_dir().resolve())
    env["GROK_USAGE_PET_TASK_NAMES"] = "|".join(APP_TASK_NAMES)
    try:
        ran = subprocess.run(
            ["powershell", "-NoProfile", "-Command", _REMOVE_OWNED_TASKS_PS],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=CREATE_NO_WINDOW,
            timeout=30,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return removed, [f"task cleanup: {fu.redact_sensitive_text(exc)}"]
    if ran.returncode != 0:
        errors.append(f"task cleanup: {fu.redact_sensitive_text(ran.stderr or ran.returncode)}")
    for line in ran.stdout.splitlines():
        if line.startswith("ERROR::"):
            errors.append(fu.redact_sensitive_text(line.removeprefix("ERROR::")))
        elif line in APP_TASK_NAMES:
            removed.append(line)
    return removed, errors


_STOP_APP_PROCESSES_PS = r"""
$ErrorActionPreference = 'Stop'
$currentPid = [int]$env:GROK_USAGE_PET_CURRENT_PID
$installRoot = [IO.Path]::GetFullPath($env:GROK_USAGE_PET_INSTALL_ROOT).TrimEnd('\')
$sourcePattern = [regex]::Escape($installRoot + '\')
$productNames = @('GrokUsagePet.exe', 'GrokUsagePetKawaii.exe')
$pythonNames = @('python.exe', 'pythonw.exe')

Get-CimInstance Win32_Process | Where-Object {
    if ($_.ProcessId -eq $currentPid) { return $false }
    $name = [string]$_.Name
    if ($productNames -icontains $name) {
        $rawPath = [string]$_.ExecutablePath
        if (-not $rawPath) { return $false }
        try {
            $candidate = [IO.Path]::GetFullPath([Environment]::ExpandEnvironmentVariables($rawPath).Trim('"'))
            return [IO.Path]::GetDirectoryName($candidate) -ieq $installRoot
        } catch {
            return $false
        }
    }
    if ($pythonNames -inotcontains $name) { return $false }
    $command = [string]$_.CommandLine
    return $command -match ('(?i)"?' + $sourcePattern + '(?:pet|watch_apps)\.py"?(?:\s|$)')
} | ForEach-Object {
    $processId = [int]$_.ProcessId
    try {
        Stop-Process -Id $processId -Force -ErrorAction Stop
    } catch {
        if (Get-Process -Id $processId -ErrorAction SilentlyContinue) { throw }
    }
    for ($attempt = 0; $attempt -lt 25; $attempt++) {
        if (-not (Get-Process -Id $processId -ErrorAction SilentlyContinue)) { break }
        Start-Sleep -Milliseconds 100
    }
    if (Get-Process -Id $processId -ErrorAction SilentlyContinue) {
        throw "Could not stop managed process $processId"
    }
    Write-Output $processId
}
"""


def stop_app_processes() -> list[str]:
    """Stop other pet/watcher instances without touching unrelated processes."""
    if os.name != "nt":
        return []
    env = os.environ.copy()
    env["GROK_USAGE_PET_CURRENT_PID"] = str(os.getpid())
    env["GROK_USAGE_PET_INSTALL_ROOT"] = str(fu.install_dir().resolve())
    ran = subprocess.run(
        ["powershell", "-NoProfile", "-Command", _STOP_APP_PROCESSES_PS],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        creationflags=CREATE_NO_WINDOW,
        timeout=30,
        env=env,
    )
    if ran.returncode != 0:
        detail = (ran.stderr or "").strip()
        raise RuntimeError(detail or f"PowerShell exited with {ran.returncode}")
    stopped = {line.strip() for line in ran.stdout.splitlines() if line.strip().isdigit()}
    stopped.discard(str(os.getpid()))
    return sorted(stopped, key=int)


def remove_desktop_shortcuts(desktop: Path | None = None) -> list[Path]:
    folder = desktop if desktop is not None else desktop_dir()
    gone: list[Path] = []
    for name in APP_SHORTCUT_NAMES:
        path = folder / name
        try:
            if path.is_file() or path.is_symlink():
                path.unlink()
                gone.append(path)
        except OSError:
            continue
    return gone


def purge_local_residue() -> dict[str, list[str]]:
    """Remove autostart, shortcuts, and app data. Never touch product logins."""
    errors: list[str] = []
    try:
        uninstall_hook()
    except Exception as exc:
        errors.append(f"Grok hook: {exc}")
    try:
        uninstall_cursor_hook(all_hooks=True)
    except Exception as exc:
        errors.append(f"Cursor hook: {exc}")
    tasks: list[str] = []
    try:
        tasks, task_errors = remove_scheduled_tasks()
        errors.extend(f"scheduled tasks: {detail}" for detail in task_errors)
    except Exception as exc:
        errors.append(f"scheduled tasks: {exc}")
    processes: list[str] = []
    try:
        processes = stop_app_processes()
    except Exception as exc:
        errors.append(f"running processes: {exc}")
    shortcuts: list[str] = []
    try:
        shortcuts = [str(path) for path in remove_desktop_shortcuts()]
    except Exception as exc:
        errors.append(f"shortcuts: {exc}")
    data: list[str] = []
    for path in app_data_directories():
        if not path.exists():
            continue
        try:
            shutil.rmtree(path)
            data.append(str(path))
        except OSError as exc:
            errors.append(f"{path}: {exc}")
    return {
        "tasks": tasks,
        "processes": processes,
        "shortcuts": shortcuts,
        "data": data,
        "errors": errors,
    }


def _is_reparse_point(path: Path) -> bool:
    try:
        attrs = getattr(path.stat(follow_symlinks=False), "st_file_attributes", 0)
    except OSError:
        return True
    return bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def validated_self_delete_dir(
    install_dir: Path | None = None,
    executable: Path | None = None,
    *,
    frozen: bool | None = None,
) -> Path | None:
    """Return a narrowly validated portable install tree, never a broad folder."""
    if os.name != "nt":
        return None
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if not frozen:
        return None
    try:
        destination = Path(install_dir or fu.install_dir()).resolve()
        exe = Path(executable or sys.executable).resolve()
        home = Path.home().resolve()
    except OSError:
        return None
    if destination.parent == destination or destination == home or exe.parent != destination:
        return None
    if exe.name.casefold() != "grokusagepet.exe":
        return None
    if not re.fullmatch(r"GrokUsagePet-v\d+\.\d+\.\d+-Windows-x64", destination.name):
        return None
    marker = destination / INSTALL_MARKER_NAME
    runtime = destination / "_internal"
    try:
        marker_value = marker.read_text(encoding="ascii").strip()
    except OSError:
        return None
    if marker_value != INSTALL_MARKER_VALUE or not runtime.is_dir():
        return None
    for path in (destination, exe, marker, runtime):
        if path.is_symlink() or _is_reparse_point(path):
            return None
    try:
        for path in destination.rglob("*"):
            if path.is_symlink() or _is_reparse_point(path):
                return None
    except OSError:
        return None
    return destination


def _build_self_delete_script(destination: Path, wait_pid: int) -> str:
    return f"""
$ErrorActionPreference = 'Stop'
$dst = {_ps_quote(str(destination))}
$waitPid = {int(wait_pid)}
$markerName = {_ps_quote(INSTALL_MARKER_NAME)}
$markerValue = {_ps_quote(INSTALL_MARKER_VALUE)}

try {{
    for ($i = 0; $i -lt 80; $i++) {{
        if (-not (Get-Process -Id $waitPid -ErrorAction SilentlyContinue)) {{ break }}
        Start-Sleep -Milliseconds 250
    }}
    if (Get-Process -Id $waitPid -ErrorAction SilentlyContinue) {{ throw 'application did not exit' }}
    if (-not (Test-Path -LiteralPath $dst -PathType Container)) {{ return }}
    if ((Get-Item -LiteralPath $dst -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {{
        throw 'install directory is a reparse point'
    }}
    $marker = Join-Path $dst $markerName
    $exe = Join-Path $dst 'GrokUsagePet.exe'
    $runtime = Join-Path $dst '_internal'
    if (-not (Test-Path -LiteralPath $marker -PathType Leaf)) {{ throw 'install marker missing' }}
    if ((Get-Content -LiteralPath $marker -Raw).Trim() -ne $markerValue) {{ throw 'install marker invalid' }}
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {{ throw 'application executable missing' }}
    if (-not (Test-Path -LiteralPath $runtime -PathType Container)) {{ throw 'application runtime missing' }}
    $reparse = Get-ChildItem -LiteralPath $dst -Recurse -Force -ErrorAction Stop | Where-Object {{
        $_.Attributes -band [IO.FileAttributes]::ReparsePoint
    }} | Select-Object -First 1
    if ($reparse) {{ throw 'install tree contains a reparse point' }}
    for ($attempt = 0; $attempt -lt 20; $attempt++) {{
        try {{
            Remove-Item -LiteralPath $dst -Recurse -Force -ErrorAction Stop
            break
        }} catch {{
            if ($attempt -eq 19) {{ throw }}
            Start-Sleep -Milliseconds 500
        }}
    }}
    if (Test-Path -LiteralPath $dst) {{ throw 'install directory was not removed' }}
}} finally {{
    Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
}}
"""


def schedule_self_delete(wait_pid: int | None = None) -> bool:
    destination = validated_self_delete_dir()
    if destination is None:
        return False
    pid = os.getpid() if wait_pid is None else int(wait_pid)
    script = _build_self_delete_script(destination, pid)
    handle, name = tempfile.mkstemp(prefix="grok-usage-pet-uninstall-", suffix=".ps1")
    os.close(handle)
    script_path = Path(name)
    try:
        script_path.write_text(script, encoding="utf-8")
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script_path)],
            close_fds=True,
            creationflags=DETACHED_PROCESS | CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        script_path.unlink(missing_ok=True)
        raise
    return True


def format_purge_report(result: dict[str, list[str]], *, program_scheduled: bool = False, language: str = "zh-CN") -> str:
    if normalize_language(language) == "en":
        lines = [
            "Grok, Cursor, Codex, and Claude sessions were not removed.",
            f"Scheduled tasks: {', '.join(result['tasks']) or 'none'}",
            f"Background processes: {len(result['processes'])}",
            f"Shortcuts: {len(result['shortcuts'])}",
            f"Data folders: {len(result['data'])}",
            "Program folder: removed automatically after exit" if program_scheduled else "Program folder: remove source/unverified folders manually",
        ]
        if result["errors"]:
            lines.append("Incomplete: " + "; ".join(result["errors"]))
        return "\n".join(lines)
    lines = [
        "不会删除 Grok / Cursor / Codex / Claude 登录。",
        f"计划任务：{', '.join(result['tasks']) or '无'}",
        f"后台进程：{len(result['processes'])} 个",
        f"快捷方式：{len(result['shortcuts'])} 个",
        f"数据目录：{len(result['data'])} 个",
        "程序文件夹：退出后自动删除" if program_scheduled else "程序文件夹：源码/未验证目录请手动删除",
    ]
    if result["errors"]:
        lines.append("未完成：" + "；".join(result["errors"]))
    return "\n".join(lines)


def _windows_guid(text: str):
    import ctypes
    import uuid
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    value = uuid.UUID(text)
    return GUID(
        value.time_low,
        value.time_mid,
        value.time_hi_version,
        (ctypes.c_ubyte * 8).from_buffer_copy(value.bytes[8:]),
    )


def _windows_hr_error(hr: int, action: str) -> OSError:
    return OSError(f"{action} failed (0x{hr & 0xFFFFFFFF:08X})")


def _windows_known_folder_desktop() -> Path | None:
    import ctypes
    from ctypes import wintypes

    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    shell32.SHGetKnownFolderPath.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_wchar_p),
    ]
    shell32.SHGetKnownFolderPath.restype = ctypes.HRESULT
    folder_id = _windows_guid("B4BFCC3A-DB2C-424C-B029-7FE99A87C641")
    ppath = ctypes.c_wchar_p()
    hr = shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(ppath))
    try:
        if hr < 0 or not ppath.value:
            return None
        path = Path(ppath.value)
    finally:
        ole32.CoTaskMemFree(ppath)
    return path if str(path) else None


def desktop_dir() -> Path:
    if os.name == "nt":
        try:
            known = _windows_known_folder_desktop()
            if known is not None and (known.is_dir() or not known.exists()):
                return known
        except Exception:
            pass
    home = Path.home()
    for candidate in (
        home / "Desktop",
        home / "OneDrive" / "Desktop",
        home / "OneDrive" / "Documents" / "Desktop",
    ):
        if candidate.exists():
            return candidate
    return home / "Desktop"


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _shortcut_argument_string(parts: list[str]) -> str:
    bits: list[str] = []
    for part in parts:
        if any(ch.isspace() for ch in part) or any(ch in part for ch in "&()[]{}^=;!'+,`~"):
            bits.append('"' + part.replace('"', '\\"') + '"')
        else:
            bits.append(part)
    return " ".join(bits)


def _shortcut_icon_path() -> Path | None:
    try:
        skin_id = str((load_state() or {}).get("skin") or "")
    except Exception:
        skin_id = ""
    if not skin_id or not skin_ready(skin_id):
        skin_id = active_skin_id()
        if not skin_ready(skin_id):
            skin_id = DEFAULT_SKIN_ID
    ico, _png = app_icon_paths(skin_id)
    candidates = [
        ico,
        app_icon_paths(DEFAULT_SKIN_ID)[0],
        fu.resource_dir() / "skins" / DEFAULT_SKIN_ID / "app.ico",
    ]
    if fu.is_frozen():
        candidates.append(Path(sys.executable))
    for path in candidates:
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return None


def desktop_shortcut_spec(*, desktop: Path | None = None) -> dict[str, object]:
    target, args = gui_command()
    folder = desktop if desktop is not None else desktop_dir()
    if os.name == "nt":
        name = "Grok额度宠物-可爱版.lnk" if fu.pack_id() == "kawaii" else "AI Quota Pet.lnk"
    else:
        name = "Grok额度宠物-可爱版.command" if fu.pack_id() == "kawaii" else "AI Quota Pet.command"
    icon = _shortcut_icon_path()
    return {
        "path": folder / name,
        "target": target,
        "arguments": _shortcut_argument_string(args[1:]),
        "working_directory": str(fu.install_dir()),
        "icon": str(icon.resolve()) if icon is not None else "",
        "description": "Grok remaining usage pet",
    }


def _windows_com_fn(interface, index, restype, *argtypes):
    import ctypes

    vtbl_ptr = ctypes.cast(interface, ctypes.POINTER(ctypes.c_void_p))[0]
    vtbl = ctypes.cast(vtbl_ptr, ctypes.POINTER(ctypes.c_void_p))
    prototype = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    return prototype(vtbl[index])


def _write_windows_lnk_com(spec: dict[str, object]) -> None:
    import ctypes
    from ctypes import wintypes

    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    ole32.CoInitializeEx.restype = ctypes.HRESULT
    ole32.CoCreateInstance.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    ole32.CoCreateInstance.restype = ctypes.HRESULT
    ole32.CoUninitialize.argtypes = []

    clsid = _windows_guid("00021401-0000-0000-C000-000000000046")
    iid_link = _windows_guid("000214F9-0000-0000-C000-000000000046")
    iid_file = _windows_guid("0000010b-0000-0000-C000-000000000046")
    link = ctypes.c_void_p()
    persist = ctypes.c_void_p()
    initialized = False
    hr = ole32.CoInitializeEx(None, 0x2)
    if hr == 0:
        initialized = True
    elif hr not in (1, -2147417850):
        raise _windows_hr_error(hr, "CoInitializeEx")
    try:
        hr = ole32.CoCreateInstance(
            ctypes.byref(clsid),
            None,
            1,
            ctypes.byref(iid_link),
            ctypes.byref(link),
        )
        if hr < 0 or not link.value:
            raise _windows_hr_error(hr, "CoCreateInstance(ShellLink)")
        set_path = _windows_com_fn(link, 20, ctypes.HRESULT, wintypes.LPCWSTR)
        set_description = _windows_com_fn(link, 7, ctypes.HRESULT, wintypes.LPCWSTR)
        set_working_directory = _windows_com_fn(link, 9, ctypes.HRESULT, wintypes.LPCWSTR)
        set_arguments = _windows_com_fn(link, 11, ctypes.HRESULT, wintypes.LPCWSTR)
        set_show_cmd = _windows_com_fn(link, 15, ctypes.HRESULT, ctypes.c_int)
        set_icon_location = _windows_com_fn(link, 17, ctypes.HRESULT, wintypes.LPCWSTR, ctypes.c_int)
        query_interface = _windows_com_fn(
            link,
            0,
            ctypes.HRESULT,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        )
        release_link = _windows_com_fn(link, 2, wintypes.ULONG)
        hr = set_path(link, str(spec["target"]))
        if hr < 0:
            raise _windows_hr_error(hr, "SetPath")
        hr = set_arguments(link, str(spec["arguments"]))
        if hr < 0:
            raise _windows_hr_error(hr, "SetArguments")
        hr = set_working_directory(link, str(spec["working_directory"]))
        if hr < 0:
            raise _windows_hr_error(hr, "SetWorkingDirectory")
        hr = set_description(link, str(spec["description"]))
        if hr < 0:
            raise _windows_hr_error(hr, "SetDescription")
        hr = set_show_cmd(link, 1)
        if hr < 0:
            raise _windows_hr_error(hr, "SetShowCmd")
        icon = str(spec.get("icon") or "")
        if icon:
            hr = set_icon_location(link, icon, 0)
            if hr < 0:
                raise _windows_hr_error(hr, "SetIconLocation")
        hr = query_interface(link, ctypes.byref(iid_file), ctypes.byref(persist))
        if hr < 0 or not persist.value:
            raise _windows_hr_error(hr, "QueryInterface(IPersistFile)")
        save = _windows_com_fn(persist, 6, ctypes.HRESULT, wintypes.LPCWSTR, wintypes.BOOL)
        release_file = _windows_com_fn(persist, 2, wintypes.ULONG)
        hr = save(persist, str(spec["path"]), True)
        release_file(persist)
        persist.value = None
        if hr < 0:
            raise _windows_hr_error(hr, "IPersistFile.Save")
        release_link(link)
        link.value = None
    finally:
        if persist.value:
            _windows_com_fn(persist, 2, wintypes.ULONG)(persist)
        if link.value:
            _windows_com_fn(link, 2, wintypes.ULONG)(link)
        if initialized:
            ole32.CoUninitialize()


def _shortcut_blocked_by_system(detail: str) -> bool:
    text = detail.casefold()
    return any(
        token in text
        for token in (
            "0x80070005",
            "access is denied",
            "拒绝访问",
            "0x800704ec",
        )
    )


def _shortcut_block_message(errors: list[str]) -> str:
    detail = "；".join(item for item in errors if item)
    if _shortcut_blocked_by_system(detail):
        return (
            "无法写入桌面快捷方式：Windows 可能拦截了桌面写入"
            "（SmartScreen 或受控文件夹访问）。"
            "可在 Windows 安全中心把本程序加入允许应用，"
            "或右键 GrokUsagePet.exe → 发送到 → 桌面快捷方式。"
            "本程序不会关闭杀毒或自动添加排除项。"
        )
    return "无法写入桌面快捷方式：" + (detail or "文件没有出现")


def create_desktop_shortcut() -> Path:
    spec = desktop_shortcut_spec()
    name = Path(spec["path"])
    name.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        errors: list[str] = []
        try:
            _write_windows_lnk_com(spec)
        except Exception as exc:
            errors.append(str(exc))
        if name.is_file():
            return name
        fallback = fu.install_dir() / name.name
        if fallback.resolve() != name.resolve():
            fallback_spec = dict(spec)
            fallback_spec["path"] = fallback
            try:
                fallback.parent.mkdir(parents=True, exist_ok=True)
                _write_windows_lnk_com(fallback_spec)
            except Exception as exc:
                errors.append(str(exc))
            if fallback.is_file():
                return fallback
        raise RuntimeError(_shortcut_block_message(errors))
    quoted = " ".join(shlex.quote(part) for part in gui_command()[1])
    name.write_text(
        "#!/bin/bash\n"
        f"cd {shlex.quote(str(fu.install_dir()))}\n"
        f"exec {quoted}\n",
        encoding="utf-8",
    )
    name.chmod(name.stat().st_mode | 0o111)
    return name


def pointer_over_pet_content(
    local_x: float,
    local_y: float,
    *,
    sprite_box: tuple[float, float, float, float],
    bars_visible: bool,
    win_w: int,
    sprite_y: int,
    pad: int = 16,
) -> bool:
    """True when the pointer is over the sprite cell or the quota/clock card.

    Windows color-key holes fire Tk <Leave> while the cursor is still on the
    pet. Treat the full sprite cell (not the opaque silhouette) as content so
    animation updates cannot expand/collapse the window in a loop.
    """
    x0, y0, x1, y1 = sprite_box
    if (x0 - pad) <= local_x <= (x1 + pad) and (y0 - pad) <= local_y <= (y1 + pad):
        return True
    if bars_visible and win_w > 0 and sprite_y > 0:
        if (8 - pad) <= local_x <= (win_w - 8 + pad) and (-pad) <= local_y <= (sprite_y + pad):
            return True
    return False


class UsagePet:
    def __init__(self, *, preview_snapshot: dict | None = None, auto_close_ms: int | None = None) -> None:
        self._preview_mode = preview_snapshot is not None
        self.snap: dict | None = preview_snapshot
        self.error: str | None = None
        self._quota_cached = False
        self.pinned = True if self._preview_mode else False
        self.skin_id = activate_skin(str(load_state().get("skin") or DEFAULT_SKIN_ID))
        self.enabled = load_enabled()
        self.clock_state = load_clock_state()
        self.clock_enabled = dict(self.clock_state.get("enabled") or {})
        self.info_panel = normalize_info_panel(load_state().get("info_panel"))
        self.language = normalize_language(load_state().get("language"))
        self._panel_hits: list[tuple[str, int, int, int, int]] = []
        self._alarm_dlg: tk.Toplevel | None = None
        self._alarm_pulses = 0
        self._usage = usage_stats.UsageStatsModule(DATA_DIR)
        self.usage_state = normalize_usage_settings(load_state()["modules"].get("usage"))
        if self._preview_mode:
            self.usage_state["enabled"] = False
        elif "enabled" not in self.usage_state:
            self.usage_state["enabled"] = self._usage.detected()
        self._usage_view = None
        self._usage_error = False
        self._usage_due = 0.0
        self._usage_requested_day = self.usage_state["day_start"]
        self._usage_clearing = False
        self._usage_csv_due = None
        self._usage_budget_pending = None
        self._usage_budget_notice = None
        self._usage_report_due = False
        self._usage_report_options = None
        self._usage_focus = None
        self._usage_theme_cache = None
        self._hover_since = 0.0
        self._modules = info_modules.default_host(self._usage)
        self.check_updates = bool(load_state().get("check_updates", True))
        self._update_info: app_update.LatestRelease | None = None
        self._update_busy = False
        self._update_results: queue.Queue = queue.Queue()
        self._settings: tk.Toplevel | None = None
        self._skin_switching = False
        self._context_menu: tk.Toplevel | None = None
        self._menu_items: list[tuple[str, str, object, str]] = []
        self._drag = None
        self._drag_dx = 0
        self._last_drag_x = 0
        self._tick = 0
        self._busy = False
        self._closing = False
        self._fetch_results: queue.Queue[tuple[dict | None, str | None]] = queue.Queue()
        self._photos: dict[str, object] = {}
        self._anims: dict[str, list] = {}
        self._looks: list = []
        self._skin_frame_cache: dict[str, tuple[dict[str, list], list]] = {}
        self._anim = "idle"
        self._frame = 0
        self._frame_acc = 0.0
        self._last_anim_at = time.monotonic()
        self._look_target: int | None = None
        self._look_frame: int | None = None
        self._look_acc = 0.0
        self._oneshot: str | None = None
        self._last_activity = time.monotonic()
        self._hover: str | None = None
        self._hover_open = False
        self._hover_armed = False
        self._collapse_job: str | None = None
        self._layout_busy = False
        self._chroma_applied = False
        self._tk_font_cache = None
        self._mouse = (0, 0)
        self._sprite_box = (0, 0, 0, 0)
        self._win_w = SPRITE_W
        self._win_h = SPRITE_H
        self._sprite_y = 0
        self._geom = f"{SPRITE_W}x{SPRITE_H}+48+48"

        print("creating Tk", flush=True)
        self.root = tk.Tk()
        print("Tk created", flush=True)
        pick_ui_fonts(self.root)
        self.root.title(f"{APP_DISPLAY_NAME} v{APP_VERSION} · {tr(self.language, 'usage.spend_preview', 'v0.4.2 费用估算开发预览')}")
        self._apply_app_icon(self.root)
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.resizable(False, False)
        self.root.configure(bg=CHROMA)
        self.root.update_idletasks()
        print("tk ready", flush=True)
        self.root.geometry(self._geom)

        self.canvas = tk.Canvas(
            self.root,
            width=SPRITE_W,
            height=SPRITE_H,
            bg=CHROMA,
            highlightthickness=0,
            bd=0,
            takefocus=True,
        )
        self.canvas.pack(fill="both", expand=True)

        self.menu = Menu(self.root, tearoff=0)
        self._rebuild_menu()

        for seq, fn in (
            ("<ButtonPress-1>", self.on_press),
            ("<B1-Motion>", self.on_drag),
            ("<ButtonRelease-1>", self.on_release),
            ("<Double-Button-1>", self.on_double),
            ("<Button-3>", self.on_menu),
            ("<Button-2>", self.on_menu),
            ("<Control-Button-1>", self.on_menu),
            ("<Motion>", self.on_motion),
            ("<Enter>", self.on_enter),
            ("<Leave>", self.on_leave),
        ):
            self.canvas.bind(seq, fn)
            self.root.bind(seq, fn)

        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.canvas.bind("<Tab>", self._usage_tab_key)
        self.canvas.bind("<Shift-Tab>", lambda event: self._usage_tab_key(event, backwards=True))
        self.canvas.bind("<Return>", self._usage_activate_key)
        self.canvas.bind("<space>", self._usage_activate_key)
        self._load_sprites()
        self._play_oneshot("waving")
        self._note_activity()
        self._apply_chrome(refresh_color_key=True)
        self._apply_layout(initial=True)
        self.draw()
        self._apply_chrome(refresh_color_key=True)
        self.root.deiconify()
        self.root.geometry(self._geom)
        self.root.after(100, self._poll_fetch_results)
        self.root.after(100, self._poll_update_results)
        if not self._preview_mode:
            self.root.after(12_000, self._auto_check_update)
        if self._preview_mode:
            if auto_close_ms is not None:
                self.root.after(max(500, auto_close_ms), self.quit)
        else:
            self.refresh_now()
            self.root.after(100, self._poll_usage)
        self.root.after(TICK_MS, self.animate)
        self.root.after(400, self.watch_raise)
        self.root.after(200, self._force_front)
        self.root.after(700, self._arm_hover)

    def _arm_hover(self) -> None:
        self._hover_armed = True

    def _force_front(self) -> None:
        self.root.deiconify()
        self.root.geometry(self._geom)
        self.root.lift()
        self.root.attributes("-topmost", True)

    def _theme_decoration_mark(
        self,
        parent,
        ui: dict,
        *,
        bg: str,
        width: int = 52,
        height: int = 32,
        cursor: str = "",
    ) -> tk.Canvas:
        canvas = tk.Canvas(
            parent,
            width=width,
            height=height,
            bg=bg,
            highlightthickness=0,
            bd=0,
            cursor=cursor,
        )
        paint_bubble_decoration(canvas, width / 2, height / 2, ui)
        return canvas

    def _skin_icon_photo(self, skin_id: str, size: int):
        if ImageTk is None:
            return None
        key = f"_icon:{skin_id}:{int(size)}"
        cached = self._photos.get(key)
        if cached is not None:
            return cached
        image = load_skin_icon_image(skin_id, size)
        if image is None:
            return None
        photo = ImageTk.PhotoImage(image)
        self._photos[key] = photo
        return photo

    def _apply_app_icon(self, win: tk.Misc) -> None:
        ico, _png = app_icon_paths(self.skin_id)
        if ico.is_file():
            try:
                win.iconbitmap(str(ico))
            except tk.TclError:
                pass
        image = load_skin_icon_image(self.skin_id)
        if ImageTk is None or image is None:
            return
        photo = ImageTk.PhotoImage(image)
        self._photos["_app_icon"] = photo
        try:
            win.iconphoto(True, photo)
        except tk.TclError:
            try:
                win.iconphoto(False, photo)
            except tk.TclError:
                pass

    def _apply_chrome(self, *, refresh_color_key: bool = False) -> None:
        self.root.overrideredirect(True)
        self.root.configure(bg=CHROMA)
        self.canvas.configure(bg=CHROMA)
        try:
            if os.name == "nt":
                if refresh_color_key or not getattr(self, "_chroma_applied", False):
                    self.root.wm_attributes("-transparentcolor", CHROMA)
                    self._chroma_applied = True
            elif sys.platform == "darwin":
                self.root.wm_attributes("-transparent", True)
                self.root.configure(bg="systemTransparent")
                self.canvas.configure(bg="systemTransparent")
        except tk.TclError:
            pass

    def available_panels(self) -> tuple[str, ...]:
        panels: list[str] = []
        if quota_sources_enabled(getattr(self, "enabled", DEFAULT_ENABLED)):
            panels.append("quota")
        if clock_module.clock_panel_available(getattr(self, "clock_enabled", {})):
            panels.append("clock")
        if getattr(self, "usage_state", {}).get("enabled"):
            panels.append("usage")
        return tuple(panels)

    def active_panel(self) -> str | None:
        available = self.available_panels()
        if not available:
            return None
        return clamp_info_panel(getattr(self, "info_panel", "quota"), available)

    def bars_visible(self) -> bool:
        return bool(
            (getattr(self, "pinned", False) or getattr(self, "_hover_open", False))
            and self.available_panels()
        )

    def _layout_metrics(self) -> tuple[int, int, int]:
        ui = style()
        extra = int(ui.get("bubble_bottom") or 0)
        if not self.bars_visible():
            return SPRITE_W, SPRITE_H, 0
        panel = self.active_panel()
        tabs = len(self.available_panels()) > 1
        if panel == "clock":
            bubble_h = ui["bubble_top"] + clock_module.clock_panel_height(
                getattr(self, "clock_enabled", {}),
                tabs=tabs,
            ) + extra
        elif panel == "usage":
            bubble_h = ui["bubble_top"] + (clock_module.PANEL_TAB_H if tabs else 0) + 246 + 20 * int(self.usage_state.get("estimate_cost", False)) + extra
        else:
            rows = self.visible_rows()
            tab_h = clock_module.PANEL_TAB_H if tabs else 0
            bubble_h = ui["bubble_top"] + tab_h + len(rows) * ui["row_h"] + extra
        win_w = max(320, ui["bubble_w"]) if panel == "usage" else ui["bubble_w"]
        return win_w, bubble_h + SPRITE_H, bubble_h

    def _clamp_pos(self, x: int, y: int, w: int, h: int) -> tuple[int, int]:
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = max(-w + 40, min(x, sw - 40))
        y = max(-h + 40, min(y, sh - 40))
        return x, y

    def _collapsed_origin(self) -> tuple[int, int]:
        try:
            x = self.root.winfo_x() + (self._win_w - SPRITE_W) // 2
            y = self.root.winfo_y() + self._sprite_y
        except tk.TclError:
            return 48, 48
        return x, y

    def _begin_layout_repaint(self, *, initial: bool) -> float | None:
        """Hide a visible Windows layer while its geometry and canvas diverge."""
        if initial or os.name != "nt":
            return None
        previous: float | None = None
        try:
            if not self.root.winfo_viewable():
                return None
            previous = float(self.root.attributes("-alpha"))
            self.root.attributes("-alpha", 0.0)
            # Force the compositor to stop presenting the old canvas before
            # Tk applies the new size/position and sprite coordinates.
            self.root.update_idletasks()
            return previous
        except (tk.TclError, TypeError, ValueError):
            if previous is not None:
                try:
                    self.root.attributes("-alpha", previous)
                except tk.TclError:
                    pass
            return None

    def _finish_layout_repaint(self, previous_alpha: float | None) -> None:
        if previous_alpha is None:
            return
        try:
            # Paint the complete new layout while the layered window is hidden,
            # then reveal it as one finished frame. This avoids a sprite being
            # composited briefly at the old quota-bubble origin.
            self.draw()
            self.root.update_idletasks()
        finally:
            try:
                self.root.attributes("-alpha", previous_alpha)
            except tk.TclError:
                pass

    def _apply_layout(self, initial: bool = False) -> None:
        if getattr(self, "_layout_busy", False):
            return
        win_w, win_h, sprite_y = self._layout_metrics()
        if (
            not initial
            and win_w == self._win_w
            and win_h == self._win_h
            and sprite_y == self._sprite_y
        ):
            return
        try:
            old_x = self.root.winfo_x()
            old_y = self.root.winfo_y()
        except tk.TclError:
            old_x, old_y = 48, 48
        old_cx = old_x + self._win_w // 2
        new_x = old_cx - win_w // 2
        new_y = old_y + self._sprite_y - sprite_y
        if initial:
            st = load_state()
            sx, sy = st.get("x"), st.get("y")
            if isinstance(sx, int) and isinstance(sy, int):
                new_x, new_y = sx, sy
            else:
                new_x, new_y = 48, 48
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            new_x = max(0, min(new_x, max(0, sw - win_w)))
            new_y = max(0, min(new_y, max(0, sh - win_h)))
        else:
            new_x, new_y = self._clamp_pos(new_x, new_y, win_w, win_h)
            if sprite_y and self.active_panel() == "usage":
                sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
                if 0 <= old_cx < sw and 0 <= old_y + self._sprite_y < sh:
                    new_x = max(0, min(new_x, max(0, sw - win_w)))
                    new_y = max(0, min(new_y, max(0, sh - win_h)))
        self._layout_busy = True
        previous_alpha = self._begin_layout_repaint(initial=initial)
        try:
            self._win_w, self._win_h, self._sprite_y = win_w, win_h, sprite_y
            self._geom = f"{win_w}x{win_h}+{new_x}+{new_y}"
            self.canvas.config(width=win_w, height=win_h)
            self.root.geometry(self._geom)
            self._apply_chrome()
            self._finish_layout_repaint(previous_alpha)
        except Exception:
            if previous_alpha is not None:
                try:
                    self.root.attributes("-alpha", previous_alpha)
                except tk.TclError:
                    pass
            raise
        finally:
            self._layout_busy = False
        print(
            f"layout {self._geom} hover_open={self._hover_open} pinned={self.pinned}",
            flush=True,
        )

    def _load_sprites(self) -> None:
        if ImageTk is None:
            return
        cached = self._skin_frame_cache.get(self.skin_id)
        if cached is not None:
            anims, looks = cached
            self._anims = anims
            self._looks = looks
            return
        loaded = load_atlas_frames()
        self._looks = list(loaded.pop("_looks", []))
        self._anims = loaded
        if self._anims:
            self._skin_frame_cache[self.skin_id] = (self._anims, self._looks)
            return
        for key, name in (
            ("idle", "pet_idle.png"),
            ("happy", "pet_happy.png"),
            ("low", "pet_low.png"),
        ):
            photo = load_sprite(name, SPRITE_H)
            if photo is not None:
                self._photos[key] = photo

    def mood(self) -> str:
        remaining = self._remainings()
        if not remaining:
            return "idle"
        worst = min(remaining)
        if worst < 20:
            return "low"
        if worst >= 55:
            return "happy"
        return "idle"

    def _note_activity(self) -> None:
        self._last_activity = time.monotonic()

    def _maybe_idle_wave(self, now: float) -> None:
        if self._drag or self._oneshot or self._closing:
            return
        if not idle_wave_due(self._last_activity, now):
            return
        self._play_oneshot("waving")
        self._last_activity = now

    def _play_oneshot(self, name: str) -> None:
        if name not in self._anims:
            return
        self._oneshot = name
        if self._anim == name:
            self._frame = 0
            self._frame_acc = 0.0

    def _play_module_reaction(self, name: str) -> None:
        if self._drag or self._oneshot in {"waving", "jumping"}:
            return
        self._play_oneshot(name)

    def _look_index(self) -> int | None:
        if len(self._looks) < 16:
            return None
        try:
            px = self.root.winfo_pointerx()
            py = self.root.winfo_pointery()
            wx = self.root.winfo_rootx()
            wy = self.root.winfo_rooty()
        except tk.TclError:
            return None
        x0, y0, x1, y1 = self._sprite_box
        cx = wx + (x0 + x1) / 2
        cy = wy + (y0 + y1) / 2
        dx = px - cx
        dy = py - cy
        dist = math.hypot(dx, dy)
        active = self._anim == "look" and self._look_target is not None
        min_dist, max_dist = LOOK_STAY_DISTANCE if active else LOOK_ENTER_DISTANCE
        if dist < min_dist or dist > max_dist:
            return None
        ang = math.degrees(math.atan2(dx, -dy))
        if ang < 0:
            ang += 360
        if active:
            target_center = self._look_target * LOOK_STEP_DEGREES
            hold_angle = LOOK_STEP_DEGREES / 2 + LOOK_SECTOR_HYSTERESIS_DEGREES
            if _angular_distance_degrees(ang, target_center) <= hold_angle:
                return self._look_target
        return int((ang + LOOK_STEP_DEGREES / 2) / LOOK_STEP_DEGREES) % LOOK_SECTORS

    def _current_anim(self) -> str:
        # Pointer interaction is an explicit user action. Keep it ahead of the
        # ambient waiting/running/review states; otherwise a fresh machine with
        # no snapshot yet, an in-flight refresh, or an open quota bubble can
        # calculate a look target but never display any of the 16 look frames.
        self._look_target = self._look_index()
        resolved = resolve_animation_state(
            dragging=bool(self._drag),
            drag_dx=getattr(self, "_drag_dx", 0),
            oneshot=getattr(self, "_oneshot", None),
            look_target=self._look_target,
            snapshot_present=self.snap is not None,
            busy=getattr(self, "_busy", False),
            bars_visible=self.bars_visible(),
            animations=self._anims,
            quota_enabled=quota_sources_enabled(getattr(self, "enabled", DEFAULT_ENABLED)),
            current_animation=getattr(self, "_anim", "idle"),
        )
        if resolved is not None:
            return resolved
        return self.mood()

    def _current_photo(self):
        if self._anim == "look":
            if self._look_frame is not None and len(self._looks) >= LOOK_SECTORS:
                return self._looks[self._look_frame % len(self._looks)]
        frames = self._anims.get(self._anim) or self._anims.get("idle") or []
        if frames:
            return frames[self._frame % len(frames)]
        mood = self.mood()
        return self._photos.get(mood) or self._photos.get("idle")

    def visible_rows(self) -> tuple[str, ...]:
        return visible_quota_rows(BUBBLE_ROWS, self.enabled, self.snap)

    def persist(self) -> None:
        x, y = self._collapsed_origin()
        clock = clock_module.normalize_clock_state(getattr(self, "clock_state", {}))
        clock["enabled"] = dict(getattr(self, "clock_enabled", clock.get("enabled") or {}))
        payload = {
            "x": x,
            "y": y,
            "enabled": dict(self.enabled),
            "skin": self.skin_id,
            "check_updates": self.check_updates,
            "info_panel": self.active_panel() or "quota",
            "language": self.language,
            "modules": {
                "quota": {"enabled": dict(self.enabled)},
                "clock": clock,
            },
        }
        if hasattr(self, "usage_state"):
            payload["modules"]["usage"] = dict(self.usage_state)
        try:
            save_state(payload)
        except tk.TclError:
            save_state(
                {
                    "enabled": dict(self.enabled),
                    "skin": self.skin_id,
                    "check_updates": self.check_updates,
                    "info_panel": payload.get("info_panel") or "quota",
                    "language": self.language,
                    "modules": payload["modules"],
                }
            )

    def _remainings(self) -> list[float]:
        if not self.snap:
            return []
        vals: list[float] = []
        pools = self._pools()
        for key in self.visible_rows():
            if key not in BUBBLE_ROWS:
                continue
            vals.extend(pool_remainings(pools[key]))
        return vals

    def _reveal_bars(self, *, jump: bool = True) -> None:
        was = self.bars_visible()
        self._hover_open = True
        if jump and not was:
            self._play_oneshot("jumping")
        if not was and self.active_panel() == "usage":
            self._refresh_usage()
        self._apply_layout()

    def on_enter(self, event) -> None:
        if not self._hover_armed:
            return
        self._note_activity()
        self._cancel_collapse()
        if self._drag:
            return
        if not self._hover_open:
            self._reveal_bars()
            self._hover = "pet"
            self.draw()

    def on_motion(self, event) -> None:
        if not self._hover_armed:
            return
        self._note_activity()
        self._mouse = (event.x, event.y)
        self._cancel_collapse()
        if self._drag:
            return
        if not self._hover_open:
            self._reveal_bars()
            self._hover = "pet"
            self.draw()
            return
        target = self._hit_target(event.x, event.y)
        if target != self._hover:
            self._hover = target
            self._hover_since = time.monotonic()
            self.draw()

    def on_leave(self, event) -> None:
        if self._pointer_over_content():
            return
        self._hover = None
        self._schedule_collapse()
        self.draw()

    def _pointer_over_content(self) -> bool:
        try:
            px = self.root.winfo_pointerx() - self.root.winfo_rootx()
            py = self.root.winfo_pointery() - self.root.winfo_rooty()
        except tk.TclError:
            return False
        return pointer_over_pet_content(
            px,
            py,
            sprite_box=self._sprite_box,
            bars_visible=self.bars_visible(),
            win_w=self._win_w,
            sprite_y=self._sprite_y,
        )

    def _cancel_collapse(self) -> None:
        if self._collapse_job is not None:
            try:
                self.root.after_cancel(self._collapse_job)
            except tk.TclError:
                pass
            self._collapse_job = None

    def _schedule_collapse(self) -> None:
        if self.pinned or self._drag:
            return
        self._cancel_collapse()
        self._collapse_job = self.root.after(COLLAPSE_MS, self._collapse)

    def _collapse(self) -> None:
        self._collapse_job = None
        if self.pinned or self._drag:
            return
        if self._hover_open:
            self._hover_open = False
            self._hover = None
            if self._oneshot == "jumping":
                self._oneshot = None
            self._apply_layout()
            self.draw()

    def _hit_target(self, x: int, y: int) -> str | None:
        for key, x0, y0, x1, y1 in getattr(self, "_panel_hits", []):
            if x0 <= x <= x1 and y0 <= y <= y1:
                return key
        if self.bars_visible() and self.active_panel() == "quota":
            ui = style()
            rows = self.visible_rows()
            tabs = len(self.available_panels()) > 1
            origin = ui["bubble_top"] + (clock_module.PANEL_TAB_H if tabs else 0)
            for i, key in enumerate(rows):
                top = origin + i * ui["row_h"]
                if top <= y < top + ui["row_h"]:
                    return key
        x0, y0, x1, y1 = self._sprite_box
        if x0 <= x < x1 and y0 <= y < y1:
            return "pet"
        return None

    def on_press(self, event) -> None:
        self._note_activity()
        self._press_root = (event.x_root, event.y_root)
        self._press_hit = self._hit_target(event.x, event.y)
        if "usage" in self.available_panels():
            self.canvas.focus_set()
            key = self._press_hit or ""
            self._usage_focus = key if key.startswith("tab:") or key in USAGE_ACTIONS else None
        self._drag = (event.x_root, event.y_root, self.root.winfo_x(), self.root.winfo_y())
        self._last_drag_x = event.x_root
        self._drag_dx = 0

    def on_drag(self, event) -> None:
        if not self._drag:
            return
        self._note_activity()
        sx, sy, wx, wy = self._drag
        dx = event.x_root - self._last_drag_x
        if abs(dx) >= 2:
            self._drag_dx = dx
        self._last_drag_x = event.x_root
        new_x = wx + (event.x_root - sx)
        new_y = wy + (event.y_root - sy)
        self._geom = f"{self._win_w}x{self._win_h}+{new_x}+{new_y}"
        self.root.geometry(f"+{new_x}+{new_y}")

    def on_release(self, event) -> None:
        press = getattr(self, "_press_root", None)
        hit = getattr(self, "_press_hit", None)
        self._drag = None
        self._drag_dx = 0
        self._press_root = None
        self._press_hit = None
        if press is not None:
            dx = event.x_root - press[0]
            dy = event.y_root - press[1]
            if dx * dx + dy * dy <= 36:
                if str(hit or "").startswith("tab:"):
                    self._set_info_panel(hit.split(":")[1])
                    return
                if hit == "usage:report":
                    self._open_usage_report()
                    return
                if hit == "usage:budget_mute":
                    self._toggle_usage_budget_mute()
                    return
                if hit == "tmr_toggle":
                    self._toggle_timer()
                    return
                if hit == "tmr_reset":
                    self._reset_timer()
                    return
                if hit == "tmr_mode_stopwatch":
                    self._set_timer_mode("stopwatch")
                    return
                if hit == "tmr_mode_countdown":
                    self._set_timer_mode("countdown")
                    return
                if str(hit or "").startswith("tmr_preset_"):
                    try:
                        minutes = int(str(hit).split("_")[-1])
                    except ValueError:
                        minutes = 5
                    self._set_countdown_minutes(minutes)
                    return
        self.persist()

    def on_double(self, event) -> None:
        hit = self._hit_target(event.x, event.y)
        if hit in {"tmr_toggle", "tmr_reset", "tmr_mode_stopwatch", "tmr_mode_countdown"} or str(hit or "").startswith(("tmr_preset_", "tab:", "usage:")):
            return
        self.toggle_expand()

    def _set_info_panel(self, panel: str) -> None:
        self._note_activity()
        available = self.available_panels()
        self.info_panel = clamp_info_panel(panel, available)
        if self.info_panel == "usage":
            self._refresh_usage()
        self.persist()
        self._rebuild_menu()
        self._apply_layout()
        self.draw()

    def _rebuild_menu(self) -> None:
        menu = getattr(self, "menu", None)
        if menu is None or not hasattr(menu, "delete") or not hasattr(menu, "add_command"):
            return
        try:
            menu.delete(0, "end")
            lang = getattr(self, "language", "zh-CN")
            _t = lambda key, zh, **values: tr(lang, key, zh, **values)
            items: list[tuple[str, str, object, str]] = []

            def add(label: str, command, role: str = "normal") -> None:
                items.append(("command", label, command, role))
                menu.add_command(label=label, command=command)

            def separator() -> None:
                items.append(("separator", "", None, "normal"))
                menu.add_separator()

            add(_t("menu.pin", "固定 / 取消固定面板"), self.toggle_expand)
            add(_t("menu.settings", "设置…"), self.open_settings, "primary")
            available = self.available_panels()
            if self.active_panel() == "usage":
                if "clock" in available:
                    add(_t("menu.to_clock", "切换到时钟"), lambda: self._set_info_panel("clock"))
                if "quota" in available:
                    add(_t("menu.to_quota", "切换到额度"), lambda: self._set_info_panel("quota"))
            elif "quota" in available and "clock" in available:
                other = "clock" if self.active_panel() == "quota" else "quota"
                add(
                    _t("menu.to_clock", "切换到时钟") if other == "clock" else _t("menu.to_quota", "切换到额度"),
                    lambda p=other: self._set_info_panel(p),
                )
            if "usage" in available and self.active_panel() != "usage":
                add(_t("menu.to_usage", "切换到用量"), lambda: self._set_info_panel("usage"))
            if getattr(self, "clock_enabled", {}).get("timer") and self.active_panel() == "clock":
                state = clock_module.normalize_clock_state(getattr(self, "clock_state", {}))
                running = bool(state.get("timer_running"))
                ringing = bool(state.get("timer_ringing"))
                timer_label = _t("menu.stop_alarm", "关掉铃声") if ringing else (_t("menu.pause_timer", "暂停闹钟") if running else _t("menu.start_timer", "开始闹钟"))
                add(timer_label, self._toggle_timer)
                add(_t("menu.reset_timer", "计时归零"), self._reset_timer)
            if quota_sources_enabled(getattr(self, "enabled", DEFAULT_ENABLED)):
                add(_t("menu.refresh", "刷新额度"), self.refresh_now)
            add(_t("menu.shortcut", "创建桌面快捷方式"), self.install_shortcut)
            separator()
            add(_t("menu.data", "打开数据目录"), self.open_data_dir)
            add(_t("menu.exit", "退出宠物"), self.quit, "danger")
            self._menu_items = items
            ui = style()
            menu.configure(
                bg=ui.get("inner", ui["settings_bg"]),
                fg=ui["settings_text"],
                activebackground=ui["accent"],
                activeforeground="#10243A" if ui.get("decoration") == "circuit" else "#ffffff",
                font=ui["font_ui"],
                bd=0,
                relief="flat",
            )
        except tk.TclError:
            return

    def _dismiss_context_menu(self, _event=None) -> None:
        popup = getattr(self, "_context_menu", None)
        self._context_menu = None
        if popup is not None:
            try:
                popup.destroy()
            except tk.TclError:
                pass
        if popup is not None and not getattr(self, "_closing", False) and not getattr(self, "pinned", False):
            try:
                self._schedule_collapse()
            except (AttributeError, tk.TclError):
                pass

    def _show_context_menu(self, x: int, y: int) -> bool:
        if not getattr(self, "_menu_items", None) or not hasattr(getattr(self, "root", None), "winfo_screenwidth"):
            return False
        self._dismiss_context_menu()
        ui = style()
        card_bg = ui.get("inner", ui["settings_bg"])
        accent = ui.get("accent", "#c94b4b")
        accent_text = "#10243A" if ui.get("decoration") == "circuit" else "#ffffff"
        popup = tk.Toplevel(self.root)
        self._context_menu = popup
        popup.withdraw()
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)
        popup.configure(bg=ui["bubble_outline"])
        shell = tk.Frame(popup, bg=card_bg, highlightbackground=ui["bubble_outline"], highlightthickness=1, bd=0)
        shell.pack(fill="both", expand=True, padx=1, pady=1)
        header = tk.Frame(shell, bg=ui["bubble_fill"])
        header.pack(fill="x")
        self._theme_decoration_mark(header, ui, bg=ui["bubble_fill"], width=52, height=28).pack(side="left", padx=(6, 0), pady=2)
        tk.Label(header, text=tr(self.language, "menu.title", "宠物菜单"), bg=ui["bubble_fill"], fg=ui.get("pct") or ui["settings_text"], font=ui["font_title"], anchor="w", padx=9, pady=6).pack(side="left", fill="x", expand=True)
        tk.Frame(shell, height=2, bg=accent).pack(fill="x")
        body = tk.Frame(shell, bg=card_bg)
        body.pack(fill="both", expand=True, padx=6, pady=6)
        buttons: list[tk.Button] = []

        def run(command) -> None:
            self._dismiss_context_menu()
            command()

        for kind, label, command, role in self._menu_items:
            if kind == "separator":
                tk.Frame(body, height=1, bg=ui["bubble_outline"]).pack(fill="x", padx=5, pady=5)
                continue
            danger = role == "danger"
            primary = role == "primary"
            normal_bg = accent if primary else card_bg
            normal_fg = accent_text if primary else ((ui.get("bar_low") or "#ff6b6b") if danger else ui["settings_text"])
            button = tk.Button(
                body,
                text=label,
                command=lambda action=command: run(action),
                bg=normal_bg,
                fg=normal_fg,
                activebackground=ui.get("settings_select", ui["bar_track"]),
                activeforeground=ui["settings_text"],
                font=ui["font_ui"],
                anchor="w",
                relief="flat",
                bd=0,
                highlightthickness=0,
                padx=12,
                pady=6,
                cursor="hand2",
                takefocus=True,
            )
            button.pack(fill="x", pady=1)
            button.bind("<Enter>", lambda _e, b=button: b.configure(bg=ui.get("settings_select", ui["bar_track"]), fg=ui["settings_text"]))
            button.bind("<Leave>", lambda _e, b=button, bg=normal_bg, fg=normal_fg: b.configure(bg=bg, fg=fg))
            buttons.append(button)
        popup.bind("<Escape>", self._dismiss_context_menu)
        popup.bind("<FocusOut>", lambda _e: popup.after(80, lambda: self._dismiss_context_menu() if popup.winfo_exists() and popup.focus_get() is None else None))
        popup.update_idletasks()
        width, height = max(238, popup.winfo_reqwidth()), popup.winfo_reqheight()
        screen_w, screen_h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        px = max(4, min(int(x), screen_w - width - 4))
        py = max(4, min(int(y), screen_h - height - 4))
        popup.geometry(f"{width}x{height}+{px}+{py}")
        popup.deiconify()
        popup.lift()
        if buttons:
            buttons[0].focus_set()
        return True

    def _toggle_timer(self) -> None:
        self._note_activity()
        now = time.time()
        self.clock_state = clock_module.toggle_timer(getattr(self, "clock_state", {}), now)
        self.clock_enabled = dict(self.clock_state.get("enabled") or self.clock_enabled)
        self.persist()
        self._rebuild_menu()
        if not self.clock_state.get("timer_ringing"):
            self._dismiss_alarm_banner()
        self.draw()

    def _reset_timer(self) -> None:
        self._note_activity()
        self.clock_state = clock_module.reset_timer(getattr(self, "clock_state", {}))
        self.clock_enabled = dict(self.clock_state.get("enabled") or self.clock_enabled)
        self.persist()
        self._rebuild_menu()
        self._dismiss_alarm_banner()
        self.draw()

    def _raise_alarm(self) -> None:
        if getattr(self, "_closing", False):
            return
        self._alarm_pulses = 0
        if "clock" in self.available_panels():
            self.info_panel = "clock"
        self._hover_open = True
        self._apply_layout()
        if not self._drag:
            self._play_module_reaction("jumping")
            if self._oneshot == "jumping":
                self._alarm_pulses = 1
        self._play_alarm_sound()
        self._show_alarm_banner()

    def _play_alarm_sound(self) -> None:
        def work() -> None:
            if os.name != "nt":
                return
            try:
                import winsound

                for _ in range(3):
                    winsound.Beep(880, 160)
                    time.sleep(0.08)
                    winsound.Beep(1175, 200)
                    time.sleep(0.16)
            except Exception:
                return

        threading.Thread(target=work, daemon=True).start()

    def _themed_dialog(self, title: str, *, parent=None, urgent: bool = False):
        ui = style()
        owner = parent or self.root
        dlg = tk.Toplevel(owner)
        dlg.title(title)
        dlg.attributes("-topmost", True)
        dlg.resizable(False, False)
        self._apply_app_icon(dlg)
        content = self._themed_window_frame(dlg, title, urgent=urgent)
        surface = ui.get("inner", ui["bubble_fill"])
        card = tk.Frame(content, bg=surface, highlightbackground=ui["bubble_outline"], highlightthickness=1, bd=0)
        card.pack(fill="both", expand=True, padx=14, pady=14)
        body = tk.Frame(card, bg=surface)
        body.pack(fill="both", expand=True, padx=16, pady=14)
        return dlg, body, ui

    def _themed_dialog_button(self, parent: tk.Frame, text: str, command, *, primary: bool = False, danger: bool = False) -> tk.Button:
        ui = style()
        accent = (ui.get("bar_low") or ui["accent"]) if danger else ui["accent"]
        fill = accent if primary or danger else ui.get("settings_select", ui.get("inner", ui["settings_bg"]))
        foreground = "#ffffff" if danger else (("#10243A" if ui.get("decoration") == "circuit" else "#ffffff") if primary else ui["settings_text"])
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=fill,
            fg=foreground,
            activebackground=ui.get("bar_track", fill),
            activeforeground=ui["settings_text"],
            font=ui["font_title"] if primary or danger else ui["font_ui"],
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=16,
            pady=7,
            cursor="hand2",
        )

    def _show_alarm_banner(self) -> None:
        if getattr(self, "_closing", False):
            return
        existing = getattr(self, "_alarm_dlg", None)
        if existing is not None:
            try:
                if existing.winfo_exists():
                    existing.lift()
                    existing.attributes("-topmost", True)
                    return
            except tk.TclError:
                pass
        title = tr(self.language, "timer.done", "时间到")
        dlg, body, ui = self._themed_dialog(title, urgent=True)
        tk.Label(
            body,
            text=tr(self.language, "timer.done_body", "倒计时结束"),
            bg=ui.get("inner", ui["settings_bg"]),
            fg=ui.get("bar_low") or ui["accent"],
            font=ui["font_title"],
        ).pack(padx=22, pady=(16, 4))
        tk.Label(
            body,
            text=tr(self.language, "timer.done_hint", "点「关掉」或闹钟上的开始按钮即可停止。"),
            bg=ui.get("inner", ui["settings_bg"]),
            fg=ui["settings_text"],
            font=ui["font_ui"],
            wraplength=260,
            justify="left",
        ).pack(padx=22, pady=(0, 10))
        def close(_event=None) -> None:
            self._dismiss_alarm_banner()
            if clock_module.normalize_clock_state(getattr(self, "clock_state", {})).get("timer_ringing"):
                self._toggle_timer()

        dlg._theme_close_action = close
        btn = self._themed_dialog_button(body, tr(self.language, "timer.stop", "关掉"), close, danger=True)
        btn.pack(fill="x", pady=(4, 0))
        dlg.bind("<Return>", close)
        dlg.bind("<Escape>", close)
        dlg.protocol("WM_DELETE_WINDOW", close)
        self._place_themed_window(dlg, self.root)
        self._alarm_dlg = dlg
        dlg.after(12000, lambda: close() if dlg.winfo_exists() else None)

    def _dismiss_alarm_banner(self) -> None:
        dlg = getattr(self, "_alarm_dlg", None)
        self._alarm_dlg = None
        self._alarm_pulses = 0
        if dlg is None:
            return
        try:
            if dlg.winfo_exists():
                dlg.destroy()
        except tk.TclError:
            return

    def _set_timer_mode(self, mode: str) -> None:
        self._note_activity()
        self.clock_state = clock_module.set_timer_mode(getattr(self, "clock_state", {}), mode)
        self.clock_enabled = dict(self.clock_state.get("enabled") or self.clock_enabled)
        self.persist()
        self._rebuild_menu()
        self.draw()

    def _set_countdown_minutes(self, minutes: int) -> None:
        self._note_activity()
        self.clock_state = clock_module.set_countdown_minutes(getattr(self, "clock_state", {}), minutes)
        self.clock_enabled = dict(self.clock_state.get("enabled") or self.clock_enabled)
        self.persist()
        self._rebuild_menu()
        self.draw()

    def on_menu(self, event) -> None:
        self._note_activity()
        self._cancel_collapse()
        if not self._hover_open:
            self._reveal_bars(jump=False)
            self.draw()
        self._rebuild_menu()
        if self._show_context_menu(event.x_root, event.y_root):
            return
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            try:
                self.menu.grab_release()
            except tk.TclError:
                pass
            if not self._closing and not self.pinned:
                try:
                    self._schedule_collapse()
                except tk.TclError:
                    pass

    def toggle_expand(self) -> None:
        self._note_activity()
        self.pinned = not self.pinned
        if self.pinned:
            self._reveal_bars()
        elif self._hover is None:
            self._hover_open = False
            self._oneshot = None
        self.persist()
        self._apply_layout()
        self.draw()

    def _themed_window_frame(self, win: tk.Toplevel, title: str, *, urgent: bool = False) -> tk.Frame:
        """Install draggable custom chrome derived from the active quota bubble."""
        ui = style()
        bubble = ui["bubble_fill"]
        outline = ui["bubble_outline"]
        accent = (ui.get("bar_low") or ui["accent"]) if urgent else ui["accent"]
        title_fg = ui.get("pct") or ui["settings_text"]
        mark_fg = "#ffffff" if urgent or ui.get("decoration") != "circuit" else "#10243A"
        mark = "!" if urgent else ("⌁" if ui.get("decoration") == "circuit" else ("♥" if ui.get("decoration") == "bow" else "◆"))
        win.overrideredirect(True)
        win.configure(bg=outline)
        border = tk.Frame(win, bg=ui["settings_bg"], highlightbackground=outline, highlightcolor=outline, highlightthickness=1, bd=0)
        border.pack(fill="both", expand=True, padx=1, pady=1)
        titlebar = tk.Frame(border, bg=bubble, cursor="fleur")
        titlebar.pack(fill="x")
        if urgent:
            mark_label = tk.Label(titlebar, text=mark, bg=accent, fg=mark_fg, font=(ui["font_title"][0], 12, "bold"), padx=10, pady=7, cursor="fleur")
            mark_label.pack(side="left", fill="y")
        else:
            mark_label = self._theme_decoration_mark(titlebar, ui, bg=bubble, cursor="fleur")
            mark_label.pack(side="left", padx=(6, 0), pady=2)
        title_label = tk.Label(titlebar, text=title, bg=bubble, fg=title_fg, font=ui["font_title"], anchor="w", padx=10, pady=7, cursor="fleur")
        title_label.pack(side="left", fill="x", expand=True)
        close = tk.Button(
            titlebar,
            text="×",
            command=lambda: getattr(win, "_theme_close_action", win.destroy)(),
            bg=bubble,
            fg=ui["settings_muted"],
            activebackground=accent,
            activeforeground=mark_fg,
            font=(ui["font_title"][0], 13, "bold"),
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=11,
            pady=4,
            cursor="hand2",
        )
        close.pack(side="right", fill="y")
        tk.Frame(border, height=2, bg=accent).pack(fill="x")
        content = tk.Frame(border, bg=ui["settings_bg"])
        content.pack(fill="both", expand=True)
        win._theme_close_action = win.destroy
        drag = {"x": 0, "y": 0}

        def start(event) -> None:
            drag["x"], drag["y"] = event.x_root - win.winfo_x(), event.y_root - win.winfo_y()

        def move(event) -> None:
            width, height = win.winfo_width(), win.winfo_height()
            screen_w, screen_h = win.winfo_screenwidth(), win.winfo_screenheight()
            x = max(0, min(event.x_root - drag["x"], screen_w - width))
            y = max(0, min(event.y_root - drag["y"], screen_h - height))
            win.geometry(f"+{x}+{y}")

        for widget in (titlebar, mark_label, title_label):
            widget.bind("<ButtonPress-1>", start)
            widget.bind("<B1-Motion>", move)
        win.bind("<Escape>", lambda _e: getattr(win, "_theme_close_action", win.destroy)())
        return content

    def _place_themed_window(self, win: tk.Toplevel, parent=None) -> None:
        try:
            win.update_idletasks()
            owner = parent or self._front_parent()
            width, height = win.winfo_reqwidth(), win.winfo_reqheight()
            screen_w, screen_h = win.winfo_screenwidth(), win.winfo_screenheight()
            x = owner.winfo_rootx() + max(12, (owner.winfo_width() - width) // 2)
            y = owner.winfo_rooty() + 48
            x = max(8, min(x, screen_w - width - 8))
            y = max(8, min(y, screen_h - height - 8))
            win.geometry(f"+{x}+{y}")
            win.lift()
            win.attributes("-topmost", True)
            win.focus_force()
        except tk.TclError:
            pass

    def _settings_is_open(self) -> bool:
        settings = getattr(self, "_settings", None)
        try:
            return settings is not None and settings.winfo_exists()
        except tk.TclError:
            return False

    def _front_parent(self):
        if self._settings_is_open():
            return self._settings
        return self.root

    def open_settings(self) -> None:
        self._note_activity()
        if self._settings is not None and self._settings.winfo_exists():
            self._sync_setting_vars()
            self._settings.deiconify()
            self._settings.lift()
            self._settings.focus_force()
            return
        ui = style()
        lang = self.language
        _t = lambda key, zh, **values: tr(lang, key, zh, **values)
        win = tk.Toplevel(self.root)
        win.withdraw()
        self._settings = win
        window_title = _t("settings.title", f"设置 · v{APP_VERSION}", version=APP_VERSION)
        win.title(window_title)
        self._apply_app_icon(win)
        win.attributes("-topmost", True)
        win.resizable(False, False)
        bg = ui["settings_bg"]
        card_bg = ui.get("inner", "#ffffff")
        window_content = self._themed_window_frame(win, window_title)
        wrap = 420
        self._settings_paints: list = []
        self._skin_chips: dict[str, tk.Frame] = {}
        self._skin_var = tk.StringVar(value=self.skin_id)

        shell = tk.Frame(window_content, bg=bg)
        shell.pack(fill="both", expand=True, padx=18, pady=(14, 18))

        accent = ui.get("accent", "#c94b4b")
        select_bg = ui.get("settings_select", card_bg)
        active_bg = ui.get("bar_track", select_bg)
        accent_text = "#10243A" if ui.get("decoration") == "circuit" else "#ffffff"

        hero = tk.Frame(
            shell,
            bg=card_bg,
            highlightbackground=accent,
            highlightcolor=accent,
            highlightthickness=2,
            bd=0,
        )
        hero.pack(fill="x", pady=(0, 12))
        self._theme_decoration_mark(hero, ui, bg=card_bg, width=56, height=36).pack(side="left", padx=8, pady=6)
        hero_copy = tk.Frame(hero, bg=card_bg)
        hero_copy.pack(side="left", fill="both", expand=True, padx=12, pady=7)
        tk.Label(hero_copy, text=_t("settings.title_short", "个性化设置"), bg=card_bg, fg=ui["settings_fg"], font=ui["font_title"], anchor="w").pack(fill="x")
        current_skin = load_skin_spec(self.skin_id)
        skin_name = str(current_skin.get("displayName") or self.skin_id)
        if lang == "en" and self.skin_id == "megumi-kato":
            skin_name = "Megumi Kato"
        elif lang == "en" and self.skin_id == "chujiu":
            skin_name = "Chujiu"
        tk.Label(hero_copy, text=_t("settings.theme_active", "当前主题：{name}", name=skin_name), bg=card_bg, fg=ui["settings_muted"], font=ui["font"], anchor="w").pack(fill="x")

        controls_wrap = tk.Frame(shell, bg=card_bg, highlightbackground=ui["bubble_outline"], highlightthickness=1, bd=0)
        controls_wrap.pack(fill="x", pady=(0, 12))
        controls = tk.Frame(controls_wrap, bg=card_bg)
        controls.pack(fill="x", padx=12, pady=10)

        def themed_dropdown(parent: tk.Frame, value: str, choices: list[tuple[str, str]], command) -> tk.Menubutton:
            display = tk.StringVar(value=dict(choices).get(value, value) + "   ▾")
            button = tk.Menubutton(
                parent,
                textvariable=display,
                bg=select_bg,
                fg=ui["settings_text"],
                activebackground=active_bg,
                activeforeground=ui["settings_text"],
                font=ui["font_ui"],
                relief="flat",
                bd=0,
                highlightthickness=1,
                highlightbackground=ui["bubble_outline"],
                highlightcolor=accent,
                anchor="w",
                padx=10,
                pady=5,
                cursor="hand2",
            )
            popup = tk.Menu(
                button,
                tearoff=0,
                bg=card_bg,
                fg=ui["settings_text"],
                activebackground=accent,
                activeforeground=accent_text,
                font=ui["font_ui"],
                bd=0,
            )
            for choice, label in choices:
                def select(selected=choice, shown=label) -> None:
                    display.set(shown + "   ▾")
                    command(selected)
                popup.add_command(label=label, command=select)
            button.configure(menu=popup)
            return button

        section_labels = {
            "appearance": _t("section.appearance", "形象"),
            "clock": _t("section.clock", "时钟板块"),
            "quota": _t("section.quota", "额度板块"),
            "usage": _t("section.usage", "Token 用量"),
            "startup": _t("section.startup", "随软件启动"),
            "update": _t("section.update", "更新"),
            "uninstall": _t("section.uninstall", "卸载"),
        }
        selected_category = getattr(self, "_settings_category", "appearance")
        if selected_category not in section_labels:
            selected_category = "appearance"

        tk.Label(controls, text=_t("settings.language", "语言"), bg=card_bg, fg=ui["settings_muted"], font=ui["font"], anchor="w").grid(row=0, column=0, sticky="w", padx=(0, 12), pady=(0, 8))
        tk.Label(controls, text=_t("settings.category", "设置分类"), bg=card_bg, fg=ui["settings_muted"], font=ui["font"], anchor="w").grid(row=1, column=0, sticky="w", padx=(0, 12))
        controls.columnconfigure(1, weight=1)

        pages_host = tk.Frame(shell, bg=bg, width=440, height=330)
        pages_host.pack(fill="both", expand=True)
        pages_host.pack_propagate(False)
        pages: dict[str, tk.Frame] = {}
        current_page: tk.Frame | None = None

        def heading(key: str) -> None:
            nonlocal current_page
            current_page = tk.Frame(pages_host, bg=bg)
            pages[key] = current_page
            title_row = tk.Frame(current_page, bg=bg)
            title_row.pack(fill="x", pady=(2, 8))
            tk.Frame(title_row, width=5, height=22, bg=accent).pack(side="left", padx=(0, 9))
            tk.Label(
                title_row,
                text=section_labels[key],
                bg=bg,
                fg=ui["settings_fg"],
                font=ui["font_title"],
                anchor="w",
            ).pack(side="left", fill="x", expand=True)

        def hint(text: str) -> None:
            tk.Label(
                current_page,
                text=text,
                bg=bg,
                fg=ui["settings_muted"],
                font=ui["font"],
                wraplength=wrap,
                justify="left",
                anchor="w",
            ).pack(fill="x", pady=(4, 0))

        def card() -> tk.Frame:
            wrap_fr = tk.Frame(
                current_page,
                bg=card_bg,
                highlightbackground=ui["bubble_outline"],
                highlightcolor=ui["bubble_outline"],
                highlightthickness=1,
                bd=0,
            )
            wrap_fr.pack(fill="x")
            inner = tk.Frame(wrap_fr, bg=card_bg)
            inner.pack(fill="x", padx=12, pady=8)
            return inner

        def add_action(parent: tk.Frame, text: str, command, *, primary: bool = False, danger: bool = False) -> None:
            fill = (ui.get("bar_low") or accent) if danger else (accent if primary else select_bg)
            foreground = "#ffffff" if danger else (accent_text if primary else ui["settings_text"])
            tk.Button(
                parent,
                text=text,
                command=command,
                bg=fill,
                fg=foreground,
                activebackground=active_bg if not primary and not danger else fill,
                activeforeground=foreground,
                font=ui["font_ui"],
                relief="flat",
                bd=0,
                highlightthickness=0,
                cursor="hand2",
                anchor="center",
                padx=12,
                pady=7,
            ).pack(fill="x", pady=4)

        def add_switch(parent: tk.Frame, text: str, var: tk.BooleanVar, command, *, keyboard: bool = False) -> None:
            row = tk.Frame(parent, bg=card_bg)
            row.pack(fill="x", pady=5)
            cv = tk.Canvas(row, width=46, height=26, bg=card_bg, highlightthickness=0, bd=0)
            cv.pack(side="right", padx=(8, 0))
            label = tk.Label(
                row,
                text=text,
                bg=card_bg,
                fg=ui["settings_text"],
                font=ui["font_ui"],
                anchor="w",
                justify="left",
            )
            label.pack(side="left", fill="x", expand=True)
            row.bind("<Configure>", lambda event: label.configure(wraplength=max(1, event.width - 58)))

            def paint(_var=var, _cv=cv) -> None:
                _cv.delete("all")
                on = bool(_var.get())
                fill = ui.get("accent", "#c94b4b") if on else ui["bar_track"]
                rounded = ui.get("bar_style") != "square"
                if rounded:
                    canvas_round_rect(_cv, 2, 4, 44, 22, 9, fill=fill, outline="")
                    knob = 33 if on else 13
                    _cv.create_oval(knob - 8, 5, knob + 8, 21, fill="#ffffff", outline="")
                else:
                    _cv.create_rectangle(2, 4, 44, 22, fill=fill, outline="")
                    knob = 30 if on else 10
                    _cv.create_rectangle(knob - 6, 6, knob + 10, 20, fill="#ffffff", outline="")

            def click(_event=None, _var=var, _cmd=command) -> None:
                _var.set(not bool(_var.get()))
                paint()
                _cmd()

            cv.bind("<Button-1>", click)
            if keyboard:
                cv.configure(takefocus=True, highlightthickness=2, highlightcolor=accent, highlightbackground=card_bg)
                cv.bind("<space>", click)
                cv.bind("<Return>", click)
            row.bind("<Button-1>", click)
            for child in row.winfo_children():
                if child is not cv:
                    child.bind("<Button-1>", click)
            self._settings_paints.append(paint)
            paint()

        heading("appearance")
        chips = tk.Frame(current_page, bg=bg)
        chips.pack(fill="x")
        skins = list_skins()
        for i, spec in enumerate(skins):
            sid = str(spec.get("id") or "")
            ready = bool(spec.get("_ready"))
            chip = tk.Frame(chips, bg=card_bg, highlightthickness=2, bd=0)
            chip.pack(side="left", fill="x", expand=True, padx=(0, 8) if i < len(skins) - 1 else 0)
            icon_photo = self._skin_icon_photo(sid, 56)
            if icon_photo is not None:
                mark_cv = tk.Label(chip, image=icon_photo, bg=card_bg, bd=0)
                mark_cv.pack(pady=(8, 0))
            else:
                preview_ui = resolve_theme(spec.get("theme") or {})
                mark_cv = tk.Canvas(chip, width=72, height=44, bg=card_bg, highlightthickness=0, bd=0)
                mark_cv.pack(pady=(8, 0))
                paint_bubble_decoration(mark_cv, 36, 22, preview_ui)
            name = tk.Label(
                chip,
                text=(
                    "Megumi Kato" if lang == "en" and sid == "megumi-kato"
                    else "Chujiu" if lang == "en" and sid == "chujiu"
                    else str(spec.get("displayName") or sid)
                ),
                bg=card_bg,
                fg=ui["settings_fg"],
                font=ui["font_title"],
            )
            name.pack(anchor="w", padx=10, pady=(8, 0))
            sub = tk.Label(
                chip,
                text=_t("skin.ready", "已就绪") if ready else _t("skin.missing", "待补素材"),
                bg=card_bg,
                fg=ui["accent"] if ready else ui["settings_muted"],
                font=ui["font"],
            )
            sub.pack(anchor="w", padx=10, pady=(0, 8))

            def bind(widget, skin_id=sid, ok=ready) -> None:
                widget.bind("<Button-1>", lambda _e, s=skin_id, r=ok: self._pick_skin(s, r))

            bind(chip)
            bind(mark_cv)
            bind(name)
            bind(sub)
            self._skin_chips[sid] = chip
        self._paint_skin_chips()
        hint(_t("skin.hint", "形象决定角色、配色和装饰。Original 是科技蓝，加藤惠是暖色圆角。"))

        heading("clock")
        inner = card()
        self._clock_vars = {}
        clock_labels = {"time": _t("clock.time", "显示时间"), "timer": _t("clock.timer", "闹钟与秒表")}
        for key in ("time", "timer"):
            var = tk.BooleanVar(value=self.clock_enabled.get(key, True))
            self._clock_vars[key] = var
            add_switch(inner, clock_labels[key], var, lambda k=key: self._on_toggle_clock(k))
        clock_mod = self._modules.get("clock")
        clock_perm = clock_mod.spec.permission_hint() if clock_mod is not None else ""
        permission = f" {clock_perm}。" if lang == "zh-CN" and clock_perm else " " + _t("clock.permission", "")
        hint(_t("clock.hint", "本地功能，不需要账号。展开后点顶部「时钟 / 额度」切换。闹钟按主题绘制，可倒计时或秒表。时间到会弹窗、跳跃，并响一声短提示音。") + permission)

        heading("quota")
        self._enabled_vars = {}
        settings_pools = build_pools(None, language=lang)

        def quota_switches(parent, keys, *, legacy=False) -> None:
            suffix = _t("quota.legacy_suffix", "（旧套餐）") if legacy else ""
            for key in keys:
                var = tk.BooleanVar(value=self.enabled.get(key, DEFAULT_ENABLED[key]))
                self._enabled_vars[key] = var
                meta = settings_pools[key]
                add_switch(parent, f"{meta['title']}{suffix}  {meta['tag']}", var, lambda k=key: self._on_toggle(k))

        quota_switches(card(), (key for key in BUBBLE_ROWS if key not in LEGACY_QUOTA_SOURCE_IDS))
        hint(_t("quota.legacy_hint", "以下开关仅适用于旧套餐。旧 Cursor 的两种模型各有月额度，由一个开关控制。"))
        legacy_card = card()
        quota_switches(legacy_card, (key for key in LEGACY_QUOTA_SOURCE_IDS if key != CURSOR_MODEL_ROWS[1]), legacy=True)
        hint(_t("quota.x_unsupported", "The X Subscription 的共享周额度暂不支持自动查询。"))
        quota_help = card()
        add_action(quota_help, _t("quota.open_grok_usage", "打开 Grok 官方用量页"), lambda: self._open_url(GROK_USAGE_URL))
        add_action(quota_help, _t("quota.open_faq", "额度帮助与支持范围"), lambda: self._open_url(QUOTA_FAQ_URL))
        quota_mod = self._modules.get("quota")
        perm = quota_mod.spec.permission_hint() if quota_mod is not None else ""
        permission = f" {perm}。" if lang == "zh-CN" and perm else " " + _t("quota.permission", "")
        hint(_t("quota.hint", "可选信息模块。关掉全部来源后不再显示该板块，桌宠仍可单独使用。") + permission)

        heading("usage")
        inner = card()
        self._usage_enabled_var = tk.BooleanVar(value=self.usage_state["enabled"])
        hidden = tk.BooleanVar(value=self.usage_state["hide_projects"])
        add_switch(inner, _t("usage.enabled", "显示 Token 用量"), self._usage_enabled_var,
                   lambda: self._set_usage_option("enabled", self._usage_enabled_var.get()), keyboard=True)
        add_switch(inner, _t("usage.hide_projects", "在报表和 CSV 中隐藏项目名"), hidden,
                   lambda: self._set_usage_option("hide_projects", hidden.get()), keyboard=True)
        cursor_capture = tk.BooleanVar(value=self.usage_state.get("cursor_capture", False))
        add_switch(inner, _t("usage.cursor_capture", "记录今后的 Cursor 桌面用量"), cursor_capture,
                   lambda: self._set_cursor_usage_hook(cursor_capture), keyboard=True)
        add_action(inner, _t("usage.cursor_import", "导入 Cursor 用量 CSV…"), self._import_cursor_usage)
        hint(_t("usage.cursor_import_hint", "读取 Cursor 导出的 Cost 列。新文件替换上次导入。"))
        hint(_t("usage.permission", "读取 Claude Code、Codex 和 Grok Build 的本机记录。Cursor 桌面采集可单独启用。"))
        inner = card()
        estimate = tk.BooleanVar(value=self.usage_state.get("estimate_cost", False))
        add_switch(inner, _t("usage.estimate_cost", "显示 API 等价费用估算"), estimate,
                   lambda: self._set_usage_estimate(estimate.get()), keyboard=True)
        tk.Label(inner, text=_t("usage.day_start", "一天从几点开始"), bg=card_bg,
                 fg=ui["settings_text"], font=ui["font_ui"]).pack(anchor="w")
        choices = [(str(hour), f"{hour}:00") for hour in range(7)]
        timing = tk.Frame(inner, bg=card_bg)
        timing.pack(fill="x", pady=(4, 0))
        themed_dropdown(timing, str(self.usage_state["day_start"]), choices,
                        lambda hour: self._set_usage_option("day_start", int(hour))).pack(side="left", fill="x", expand=True)
        self._usage_budget_button = self._themed_dialog_button(timing, self._usage_budget_button_text(), self._edit_usage_budget)
        self._usage_budget_button.pack(side="right", padx=(8, 0))
        hint(_t("usage.day_start_hint", "这个时间之前的用量算作前一天。"))
        export_row = card()
        export_range = tk.StringVar(value="30")
        ranges = [(value, _t(f"report.{key}", caption)) for value, key, caption in
                  (("7", "week", "近 7 天"), ("30", "month", "近 30 天"),
                   ("90", "quarter", "近 90 天"), ("all", "all", "全部"))]
        self._themed_dialog_button(export_row, _t("usage.clear", "清除用量数据"),
                                   self._confirm_clear_usage, danger=True).pack(side="right", padx=(8, 0))
        self._themed_dialog_button(export_row, _t("usage.csv_export", "导出 CSV…"),
                                   lambda: self._export_usage_csv(export_range.get())).pack(side="right", padx=(8, 0))
        themed_dropdown(export_row, export_range.get(), ranges, export_range.set).pack(side="left", fill="x", expand=True)

        heading("startup")
        inner = card()
        self._grok_start_var = tk.BooleanVar(value=grok_autostart_on())
        self._cursor_start_var = tk.BooleanVar(value=cursor_autostart_on())
        self._chatgpt_start_var = tk.BooleanVar(value=chatgpt_autostart_on())
        self._claude_start_var = tk.BooleanVar(value=claude_autostart_on())
        add_switch(inner, _t("startup.grok", "随 Grok Build 启动"), self._grok_start_var, self._on_toggle_grok_start)
        add_switch(inner, _t("startup.cursor", "随 Cursor 启动"), self._cursor_start_var, self._on_toggle_cursor_start)
        add_switch(inner, _t("startup.chatgpt", "随 ChatGPT 桌面版启动"), self._chatgpt_start_var, self._on_toggle_chatgpt_start)
        add_switch(inner, _t("startup.claude", "随 Claude 桌面版启动"), self._claude_start_var, self._on_toggle_claude_start)
        hint(_t("startup.hint", "打开已勾选的桌面程序后几秒内出现。只看进程名，不读命令行，也不读账号。Claude Code 与桌面版同名，打开命令行时也可能出现。"))

        heading("update")
        inner = card()
        self._check_updates_var = tk.BooleanVar(value=self.check_updates)
        add_switch(inner, _t("update.check_start", "启动后检查 GitHub 新版本"), self._check_updates_var, self._on_toggle_check_updates)
        self._update_status = tk.Label(
            inner,
            text=self._update_status_text(),
            bg=card_bg,
            fg=ui["settings_muted"],
            font=ui["font"],
            wraplength=260,
            justify="left",
            anchor="w",
        )
        self._update_status.pack(fill="x", pady=(4, 4))
        add_action(inner, _t("update.check_now", "现在检查"), lambda: self._check_update_now(manual=True))
        add_action(inner, _t("update.install", "下载并安装"), self._apply_update, primary=True)
        hint(_t("update.hint", "只从 GitHub Release 下载官方 zip，校验 SHA256 后才会替换。不会静默安装。源码运行只能打开网页，不会改源码目录。"))

        heading("uninstall")
        inner = card()
        add_action(inner, _t("uninstall.action", "清除本机数据并退出"), self._confirm_purge, danger=True)
        hint(_t("uninstall.hint", "删除自启、桌面快捷方式、额度快照和本地用量数据，然后退出。"))

        def show_page(selected: str) -> None:
            self._settings_category = selected
            for key, page in pages.items():
                page.pack_forget()
                if key == selected:
                    page.pack(fill="both", expand=True)

        def change_language(selected: str) -> None:
            if selected == self.language:
                return
            self.language = selected
            self.persist()
            self._rebuild_menu()
            self.draw()
            self._replace_settings_window()

        language_box = themed_dropdown(controls, self.language, [(key, LANGUAGE_NAMES[key]) for key in SUPPORTED_LANGUAGES], change_language)
        language_box.grid(row=0, column=1, sticky="ew", pady=(0, 8))
        category_box = themed_dropdown(controls, selected_category, list(section_labels.items()), show_page)
        category_box.grid(row=1, column=1, sticky="ew")
        show_page(selected_category)

        win._theme_close_action = win.destroy
        restore_geometry = getattr(self, "_settings_restore_geometry", None)
        self._settings_restore_geometry = None
        if restore_geometry:
            win.geometry(restore_geometry)
        else:
            self._place_themed_window(win, self.root)
        win.update_idletasks()
        win.deiconify()
        win.lift()
        win.focus_force()

    def _replace_settings_window(self) -> None:
        old = getattr(self, "_settings", None)
        geometry = None
        if old is not None:
            try:
                if old.winfo_exists():
                    geometry = old.geometry()
            except tk.TclError:
                old = None
        self._settings = None
        self._settings_restore_geometry = geometry
        self.open_settings()
        if old is not None and old is not self._settings:
            try:
                old.destroy()
            except tk.TclError:
                pass

    def _paint_skin_chips(self) -> None:
        ui = style()
        card_bg = ui.get("inner", "#ffffff")
        for sid, chip in (getattr(self, "_skin_chips", {}) or {}).items():
            selected = sid == self.skin_id
            edge = ui.get("accent", "#c94b4b") if selected else ui["bubble_outline"]
            chip.configure(highlightbackground=edge, highlightcolor=edge, bg=card_bg)
            for child in chip.winfo_children():
                if isinstance(child, tk.Label):
                    child.configure(bg=card_bg)
                elif isinstance(child, tk.Canvas):
                    child.configure(bg=card_bg)

    def _pick_skin(self, skin_id: str, ready: bool) -> None:
        self._skin_var.set(skin_id)
        if not ready:
            self._on_skin()
            self._paint_skin_chips()
            return
        self._on_skin()
        self._paint_skin_chips()

    def _sync_setting_vars(self) -> None:
        if not hasattr(self, "_grok_start_var"):
            return
        self._grok_start_var.set(grok_autostart_on())
        self._cursor_start_var.set(cursor_autostart_on())
        if hasattr(self, "_chatgpt_start_var"):
            self._chatgpt_start_var.set(chatgpt_autostart_on())
        if hasattr(self, "_claude_start_var"):
            self._claude_start_var.set(claude_autostart_on())
        if hasattr(self, "_check_updates_var"):
            self._check_updates_var.set(self.check_updates)
        if hasattr(self, "_update_status"):
            self._update_status.configure(text=self._update_status_text())
        if hasattr(self, "_skin_var"):
            self._skin_var.set(self.skin_id)
        for key, var in self._enabled_vars.items():
            var.set(self.enabled.get(key, True))
        for key, var in getattr(self, "_clock_vars", {}).items():
            var.set(self.clock_enabled.get(key, True))
        for paint in getattr(self, "_settings_paints", []):
            paint()
        self._paint_skin_chips()

    def _on_skin(self) -> None:
        want = str(self._skin_var.get() or "")
        if not want or want == self.skin_id or self._skin_switching:
            return
        if not skin_ready(want):
            self._skin_var.set(self.skin_id)
            path = skin_folder(want)
            self._toast(tr(self.language, "skin.assets_missing", "还没有图集。\n请把 spritesheet.webp 放到：\n" + str(path) + "\n（说明见 素材说明.txt）", path=path))
            return
        settings = self._settings
        if settings is None or not settings.winfo_exists():
            self._finish_skin_switch(want)
            return
        self._skin_switching = True
        ui = style()
        spec = load_skin_spec(want)
        name = str(spec.get("displayName") or want)
        if self.language == "en" and want == "megumi-kato":
            name = "Megumi Kato"
        elif self.language == "en" and want == "chujiu":
            name = "Chujiu"
        overlay = tk.Frame(
            settings,
            bg=ui["bubble_fill"],
            highlightbackground=ui["accent"],
            highlightthickness=2,
            bd=0,
            cursor="watch",
        )
        overlay.place(relx=0.5, rely=0.5, anchor="center")
        icon_photo = self._skin_icon_photo(want, 64)
        if icon_photo is not None:
            tk.Label(overlay, image=icon_photo, bg=ui["bubble_fill"], bd=0, pady=8).pack()
        else:
            mark_cv = tk.Canvas(overlay, width=80, height=48, bg=ui["accent"], highlightthickness=0, bd=0)
            mark_cv.pack(fill="x")
            paint_bubble_decoration(mark_cv, 40, 24, ui)
        tk.Label(
            overlay,
            text=tr(self.language, "settings.applying_theme", "正在应用 {name}…", name=name),
            bg=ui["bubble_fill"],
            fg=ui.get("pct") or ui["settings_text"],
            font=ui["font_title"],
            padx=26,
            pady=14,
            cursor="watch",
        ).pack(fill="x")
        settings.configure(cursor="watch")
        settings.update_idletasks()
        self.root.after(16, lambda: self._finish_skin_switch(want))

    def _finish_skin_switch(self, want: str) -> None:
        try:
            self.skin_id = activate_skin(want)
            self._photos.pop("_app_icon", None)
            self._load_sprites()
        except Exception as exc:
            self._skin_switching = False
            settings = getattr(self, "_settings", None)
            if settings is not None:
                try:
                    settings.configure(cursor="")
                except tk.TclError:
                    pass
            self._toast(tr(self.language, "settings.theme_failed", f"无法应用主题：{exc}", error=exc))
            return
        self._play_oneshot("waving")
        self._note_activity()
        self._apply_app_icon(self.root)
        settings_open = self._settings is not None and self._settings.winfo_exists()
        self.persist()
        self._apply_layout()
        self.draw()
        if settings_open:
            self._replace_settings_window()
        else:
            self._paint_skin_chips()
        self._skin_switching = False

    def _on_toggle(self, key: str) -> None:
        var = self._enabled_vars.get(key)
        if var is None:
            return
        self._note_activity()
        enabled = bool(var.get())
        keys = CURSOR_MODEL_ROWS if key == CURSOR_MODEL_ROWS[0] else (key,)
        self.enabled.update(dict.fromkeys(keys, enabled))
        self.info_panel = self.active_panel() or "quota"
        self.persist()
        self._rebuild_menu()
        self._apply_layout()
        self.draw()
        if enabled:
            self.refresh_now()

    def _on_toggle_clock(self, key: str) -> None:
        var = getattr(self, "_clock_vars", {}).get(key)
        if var is None:
            return
        self._note_activity()
        self.clock_enabled[key] = bool(var.get())
        self.clock_state = clock_module.normalize_clock_state(self.clock_state)
        self.clock_state["enabled"] = dict(self.clock_enabled)
        self.info_panel = self.active_panel() or "quota"
        self.persist()
        self._rebuild_menu()
        self._apply_layout()
        self.draw()

    def _on_toggle_grok_start(self) -> None:
        want = bool(self._grok_start_var.get())
        try:
            if want:
                install_hook()
            else:
                uninstall_hook()
        except Exception as exc:
            self._grok_start_var.set(not want)
            self._toast(tr(self.language, "startup.grok_failed", f"无法更改 Grok 启动：{exc}", error=exc))
            return
        self._grok_start_var.set(grok_autostart_on())
        sync_watcher()

    def _on_toggle_cursor_start(self) -> None:
        want = bool(self._cursor_start_var.get())
        try:
            if want:
                install_cursor_hook()
            else:
                uninstall_cursor_hook()
        except Exception as exc:
            self._cursor_start_var.set(not want)
            self._toast(tr(self.language, "startup.cursor_failed", f"无法更改 Cursor 启动：{exc}", error=exc))
            return
        self._cursor_start_var.set(cursor_autostart_on())
        sync_watcher()

    def _on_toggle_chatgpt_start(self) -> None:
        set_desktop_autostart("chatgpt", bool(self._chatgpt_start_var.get()))

    def _on_toggle_claude_start(self) -> None:
        set_desktop_autostart("claude", bool(self._claude_start_var.get()))

    def _update_status_text(self) -> str:
        lang = getattr(self, "language", "zh-CN")
        if self._update_busy:
            return tr(lang, "update.busy", "正在检查或下载…")
        info = self._update_info
        if info is None:
            return tr(lang, "update.current", f"当前 v{APP_VERSION}。有新版本时会提示，需手动安装。", version=APP_VERSION)
        if app_update.is_newer(info.version):
            key = "update.found_install" if app_update.can_apply_inplace() else "update.found_page"
            zh = f"发现 v{info.version}。" + ("可下载安装。" if app_update.can_apply_inplace() else "请打开发布页自行下载。")
            return tr(lang, key, zh, version=info.version)
        return tr(lang, "update.latest", f"已是最新 v{APP_VERSION}。", version=APP_VERSION)

    def _refresh_update_status(self) -> None:
        if getattr(self, "_update_status", None) is not None:
            try:
                if self._update_status.winfo_exists():
                    self._update_status.configure(text=self._update_status_text())
            except tk.TclError:
                pass

    def _on_toggle_check_updates(self) -> None:
        self._note_activity()
        self.check_updates = bool(self._check_updates_var.get())
        self.persist()

    def _auto_check_update(self) -> None:
        if self._closing or not self.check_updates:
            return
        last = load_state().get("last_update_check")
        try:
            last_ts = float(last)
        except (TypeError, ValueError):
            last_ts = 0.0
        if time.time() - last_ts < app_update.CHECK_INTERVAL_S:
            return
        self._check_update_now(manual=False)

    def _check_update_now(self, *, manual: bool) -> None:
        if self._update_busy or self._closing:
            return
        self._update_busy = True
        self._refresh_update_status()

        def work() -> None:
            try:
                release = app_update.fetch_latest_release()
                self._update_results.put(("checked", release, manual, ""))
            except Exception as exc:
                self._update_results.put(("checked", None, manual, fu.redact_sensitive_text(exc)))

        threading.Thread(target=work, daemon=True).start()

    def _apply_update(self) -> None:
        if self._update_busy or self._closing:
            return
        info = self._update_info
        if info is None or not app_update.is_newer(info.version):
            self._toast(tr(self.language, "update.check_first", "请先检查更新。"))
            return
        if not app_update.can_apply_inplace():
            self._open_release_page(info)
            self._toast(tr(self.language, "update.source_opened", "源码运行不会改文件。已打开 GitHub 发布页。"))
            return
        self._update_busy = True
        self._refresh_update_status()
        release = info

        def work() -> None:
            try:
                work_dir = DATA_DIR / "update-staging"
                payload = app_update.download_verified_payload(release, work_dir)
                self._update_results.put(("ready", payload, True, ""))
            except Exception as exc:
                self._update_results.put(("ready", None, True, fu.redact_sensitive_text(exc)))

        threading.Thread(target=work, daemon=True).start()

    def _open_release_page(self, info: app_update.LatestRelease | None) -> None:
        url = app_update.HTML_RELEASE_PREFIX + "latest"
        if info is not None and app_update.allowed_html_url(info.html_url):
            url = info.html_url
        self.root.after(50, lambda: self._open_url(url))

    def _open_url(self, url: str) -> None:
        try:
            if os.name == "nt":
                subprocess.Popen(
                    ["cmd", "/c", "start", "", url],
                    close_fds=True,
                    creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
                )
            elif sys.platform == "darwin":
                subprocess.Popen(["open", url], start_new_session=True)
            else:
                subprocess.Popen(["xdg-open", url], start_new_session=True)
        except Exception:
            webbrowser.open(url)

    def _poll_update_results(self) -> None:
        if self._closing:
            return
        try:
            while True:
                kind, payload, manual, err = self._update_results.get_nowait()
                self._apply_update_result(kind, payload, manual, err)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_update_results)

    def _apply_update_result(self, kind: str, payload, manual: bool, err: str) -> None:
        self._update_busy = False
        if kind == "checked":
            if err:
                self._refresh_update_status()
                if manual:
                    self._notify_update(tr(self.language, "update.check_failed", f"检查失败：{err}", error=err))
                return
            save_state({"last_update_check": time.time()})
            info = payload
            self._update_info = info
            self._refresh_update_status()
            if info is not None and app_update.is_newer(info.version):
                self._notify_update(tr(self.language, "update.new", f"有新版本 v{info.version}。", version=info.version))
            elif manual:
                self._notify_update(tr(self.language, "update.latest", f"已是最新 v{APP_VERSION}。", version=APP_VERSION))
            return
        if err:
            self._refresh_update_status()
            if kind == "launched":
                self._toast(tr(self.language, "update.install_failed", f"无法开始安装：{err}", error=err))
            else:
                self._toast(tr(self.language, "update.download_failed", f"下载失败：{err}", error=err))
            return
        if kind == "ready":
            self._update_busy = True
            self._refresh_update_status()
            prepared = payload

            def launch() -> None:
                restart_watcher = any_autostart_on()
                try:
                    stop_app_processes()
                    app_update.launch_apply(
                        prepared,
                        fu.install_dir(),
                        os.getpid(),
                        restart_watcher=restart_watcher,
                    )
                except Exception as exc:
                    try:
                        app_update.discard_prepared_update(prepared)
                    except Exception:
                        pass
                    if restart_watcher:
                        try:
                            sync_watcher()
                        except Exception:
                            pass
                    self._update_results.put(("launched", None, True, fu.redact_sensitive_text(exc)))
                    return
                self._update_results.put(("launched", None, True, ""))

            threading.Thread(target=launch, daemon=True).start()
            return
        if kind != "launched":
            self._refresh_update_status()
            self._toast(tr(self.language, "update.invalid", "更新状态无效。"))
            return
        self._toast(tr(self.language, "update.installing", "将退出并安装新版本。"))
        self.root.after(400, lambda: self.quit(mark_dismissed=False))

    def quit(self, *, keep_data: bool = True, mark_dismissed: bool = True) -> None:
        self._closing = True
        if hasattr(self, "_usage"):
            self._usage.stop()
        self._dismiss_context_menu()
        self._dismiss_alarm_banner()
        if keep_data and not self._preview_mode:
            self.persist()
            if mark_dismissed:
                try:
                    import watch_apps

                    watch_apps.mark_dismissed()
                except Exception:
                    pass
        try:
            if LOCK_FILE.exists() and LOCK_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
                LOCK_FILE.unlink()
        except OSError:
            pass
        self.root.destroy()

    def watch_raise(self) -> None:
        if RAISE_FILE.exists():
            try:
                RAISE_FILE.unlink()
            except OSError:
                pass
            self._force_front()
        self.root.after(400, self.watch_raise)

    def install_shortcut(self) -> None:
        try:
            path = create_desktop_shortcut()
            try:
                on_desktop = path.parent.resolve() == desktop_dir().resolve()
            except OSError:
                on_desktop = False
            if on_desktop:
                self._toast(tr(self.language, "shortcut.created", f"快捷方式：\n{path}", path=path))
            else:
                self._toast(tr(self.language, "shortcut.fallback", "桌面写入被拦截，已放在程序目录：\n" f"{path}\n" "可把它拖到桌面，或在 Windows 安全中心允许本程序访问桌面。", path=path))
        except Exception as exc:
            self._toast(tr(self.language, "shortcut.failed", f"创建失败：{exc}", error=exc))

    def _notify_update(self, text: str) -> None:
        self._refresh_update_status()
        if self._settings_is_open():
            return
        self._toast(text)

    def _toast(self, text: str) -> None:
        title = tr(self.language, "generic.notice", "提示")
        parent = self._front_parent()
        dlg, body, ui = self._themed_dialog(title, parent=parent)
        tk.Label(
            body,
            text=text,
            bg=ui.get("inner", ui["settings_bg"]),
            fg=ui["settings_text"],
            font=ui["font_ui"],
            wraplength=280,
            justify="left",
        ).pack(fill="x", pady=(0, 12))
        btn = self._themed_dialog_button(body, tr(self.language, "generic.ok", "好"), dlg.destroy, primary=True)
        btn.pack(fill="x")
        dlg.bind("<Return>", lambda _e: dlg.destroy())
        dlg.bind("<Escape>", lambda _e: dlg.destroy())
        dlg.transient(parent)
        self._place_themed_window(dlg, parent)

    def _confirm_purge(self) -> None:
        remove_program = validated_self_delete_dir() is not None
        parent = self._settings if self._settings is not None and self._settings.winfo_exists() else self.root
        title = tr(self.language, "purge.title", "清除本机数据")
        dlg, body, ui = self._themed_dialog(title, parent=parent, urgent=True)
        tk.Label(
            body,
            text=tr(self.language, "purge.body_portable" if remove_program else "purge.body_source", (
                "将删除自启、桌面快捷方式、额度快照和本地用量数据，然后退出宠物。\n"
                "不会动 Grok / Cursor / Codex / Claude 的登录。\n"
                + (
                    "退出后会自动删除整个便携程序文件夹。"
                    if remove_program
                    else "源码 clone 或未验证目录请自行删除。"
                )
            )),
            bg=ui.get("inner", ui["settings_bg"]),
            fg=ui["settings_text"],
            font=ui["font_ui"],
            wraplength=300,
            justify="left",
        ).pack(fill="x", pady=(0, 14))
        row = tk.Frame(body, bg=ui.get("inner", ui["settings_bg"]))
        row.pack(fill="x")

        def cancel() -> None:
            dlg.destroy()

        def confirm() -> None:
            dlg.destroy()
            self._run_purge()

        dlg._theme_close_action = cancel
        self._themed_dialog_button(row, tr(self.language, "generic.cancel", "取消"), cancel).pack(side="right")
        confirm_text = tr(self.language, "purge.full", "完整卸载并退出") if remove_program else tr(self.language, "purge.clear", "清除并退出")
        self._themed_dialog_button(row, confirm_text, confirm, danger=True).pack(side="right", padx=(0, 8))
        dlg.bind("<Escape>", lambda _e: cancel())
        dlg.transient(parent)
        dlg.grab_set()
        dlg.focus_force()
        self._place_themed_window(dlg, parent)

    def _run_purge(self) -> None:
        if hasattr(self, "_usage"):
            self._usage_uninstalling = True
            self._usage.stop()
            if self._usage.busy:
                self.root.after(50, self._run_purge)
                return
        result = purge_local_residue()
        if result["errors"]:
            self._toast(format_purge_report(result, language=self.language))
            self.root.after(50, lambda: self.quit(keep_data=False))
            return
        try:
            program_scheduled = schedule_self_delete()
        except Exception as exc:
            result["errors"].append(f"程序文件夹：{exc}")
            self._toast(format_purge_report(result, language=self.language))
            self.root.after(50, lambda: self.quit(keep_data=False))
            return
        if not program_scheduled and getattr(sys, "frozen", False):
            self._toast(format_purge_report(result, language=self.language))
            self.root.after(800, lambda: self.quit(keep_data=False))
            return
        self.quit(keep_data=False)

    def open_data_dir(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        path = str(DATA_DIR)
        # os.startfile() inside a Tk menu callback can take down pythonw on Windows.
        self.root.after(50, lambda: self._open_folder(path))

    def _open_folder(self, path: str) -> None:
        try:
            if os.name == "nt":
                subprocess.Popen(
                    ["explorer.exe", path],
                    close_fds=True,
                    creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
                )
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path], start_new_session=True)
            else:
                subprocess.Popen(["xdg-open", path], start_new_session=True)
        except Exception as exc:
            self._toast(tr(self.language, "data.open_failed", f"无法打开目录：{exc}", error=exc))
            return
        self.root.after(200, self._force_front)

    def refresh_now(self) -> None:
        host = getattr(self, "_modules", None)
        if self._busy or self._closing:
            return
        if host is not None:
            if not host.wants_refresh(self.enabled):
                return
        elif not quota_sources_enabled(self.enabled):
            return
        self._busy = True
        threading.Thread(target=self._fetch, daemon=True).start()

    def _fetch(self) -> None:
        host = getattr(self, "_modules", None) or info_modules.default_host()
        results = host.refresh_enabled(self.enabled)
        quota = results.get("quota")
        if quota is None:
            self._fetch_results.put((None, None))
            return
        self._fetch_results.put((quota.snapshot, quota.error))

    def _set_usage_option(self, key: str, value) -> None:
        if self._usage_clearing or self.usage_state.get(key) == value:
            return
        self.usage_state[key] = value
        if key in {"enabled", "day_start"}:
            self._usage_budget_pending = None
            self._usage_budget_notice = None
        if key == "enabled" and not value:
            self._usage.stop()
            self._usage_focus = None
            self._usage_report_due = False
            self._usage_report_options = None
        elif key != "hide_projects":
            self._refresh_usage()
        self.persist()
        self._rebuild_menu()
        self._apply_layout()
        self.draw()

    def _set_usage_estimate(self, enabled: bool) -> None:
        if self._usage_clearing:
            return
        if enabled:
            messagebox.showinfo(
                tr(self.language, "usage.estimate_cost", "显示 API 等价费用估算"),
                tr(self.language, "usage.estimate_help",
                   "用本地 Token 数和公开 API 单价计算。订阅实际费用以账单为准。"),
                parent=self._settings or self.root,
            )
        self._set_usage_option("estimate_cost", enabled)

    def _set_cursor_usage_hook(self, var) -> None:
        if self._usage_clearing:
            var.set(self.usage_state.get("cursor_capture", False))
            return
        capture = bool(var.get())
        try:
            parts = gui_command()[1] + ["--cursor-usage-hook"]
            command = subprocess.list2cmdline(parts) if os.name == "nt" else shlex.join(parts)
            cursor_hooks.set_usage_hook(CURSOR_HOOK_FILE, command if capture else None)
        except (RuntimeError, OSError):
            var.set(self.usage_state.get("cursor_capture", False))
            for paint in self._settings_paints:
                paint()
            self._toast(tr(self.language, "usage.cursor_capture_failed", "无法更新 Cursor 用量 Hook，原有设置已保留。"))
            return
        if capture and not self.usage_state["enabled"]:
            self._set_usage_option("enabled", True)
            self._usage_enabled_var.set(True)
            for paint in self._settings_paints:
                paint()
        self._set_usage_option("cursor_capture", capture)

    def _import_cursor_usage(self) -> None:
        if self._preview_mode or self._usage_clearing:
            return
        lang = self.language
        path = filedialog.askopenfilename(parent=self._settings or self.root,
                                          title=tr(lang, "usage.cursor_import", "导入 Cursor 用量 CSV…"),
                                          filetypes=[("CSV", "*.csv")])
        if not path:
            return
        if not self._usage.request_cursor_import(Path(path)):
            self._toast(tr(lang, "usage.cursor_import_busy", "本地用量正在刷新，请稍后重试。"))
            return
        if not self.usage_state["enabled"]:
            self._set_usage_option("enabled", True)
            self._usage_enabled_var.set(True)
            for paint in self._settings_paints:
                paint()

    def _confirm_clear_usage(self) -> None:
        lang = self.language
        if self._usage_clearing or not messagebox.askyesno(
            tr(lang, "usage.clear", "清除用量数据"),
            tr(lang, "usage.clear_confirm", "删除本地用量汇总和报表？统计将暂停，重新开启后可再次读取日志。原始日志和其他设置会保留。"),
            parent=self._settings or self.root, default=messagebox.NO, icon=messagebox.WARNING,
        ):
            return
        self._set_usage_option("enabled", False)
        self._usage_csv_due = None
        self._usage.stop()
        self._usage_enabled_var.set(False)
        for paint in self._settings_paints:
            paint()
        self._usage_clearing = True

    def _refresh_usage(self) -> None:
        if getattr(self, "_preview_mode", False) or getattr(self, "_usage_uninstalling", False):
            return
        if self.usage_state["enabled"] and not self._usage_clearing:
            self._usage_due = 0

    def _open_usage_report(self) -> None:
        if self._preview_mode or self._usage_clearing or not self.usage_state["enabled"]:
            return
        if not self._usage_report_options:
            self._usage_report_due = True

    def _export_usage_csv(self, selected: str) -> None:
        if self._preview_mode or self._usage_clearing or self._usage_csv_due is not None:
            return
        lang = self.language
        path = filedialog.asksaveasfilename(
            parent=self._settings or self.root, title=tr(lang, "usage.csv_export", "导出 CSV…"),
            initialfile="token-usage.csv", defaultextension=".csv", filetypes=[("CSV", "*.csv")],
        )
        if path:
            self._usage_csv_due = (Path(path), self.usage_state["day_start"],
                                   None if selected == "all" else int(selected),
                                   self.usage_state["hide_projects"], tr(lang, "report.project", "项目"),
                                   self.usage_state.get("estimate_cost", False))

    def _report_options(self):
        return (self.usage_state["day_start"], self.usage_state["hide_projects"], self.skin_id,
                self.language, self.usage_state.get("cursor_capture", False),
                self.usage_state.get("estimate_cost", False))

    def _usage_budget_button_text(self) -> str:
        limit = self.usage_state.get("budget", {}).get("limit")
        if limit:
            return tr(self.language, "usage.budget_configured", "预算 · {limit}", limit=usage_stats.format_tokens(limit))
        return tr(self.language, "usage.budget", "每日预算")

    def _edit_usage_budget(self) -> None:
        if self._usage_clearing:
            return
        lang = self.language
        budget = dict(self.usage_state.get("budget", {}))
        limit = simpledialog.askinteger(
            tr(lang, "usage.budget", "每日预算"),
            tr(lang, "usage.budget_prompt", "输入每日 Token 上限，填 0 可关闭预算。主数字不含缓存读取，提醒可能延迟最多 5 分钟。"),
            parent=self._settings or self.root, initialvalue=budget.get("limit", 0),
            minvalue=0, maxvalue=usage_budget.MAX_BUDGET,
        )
        if limit is None or limit == budget.get("limit", 0):
            return
        if limit:
            budget["limit"] = limit
        else:
            budget.pop("limit", None)
        self._usage_budget_pending = None
        self._usage_budget_notice = None
        self._set_usage_option("budget", budget)
        self._usage_budget_button.configure(text=self._usage_budget_button_text())

    def _usage_budget_day(self) -> str:
        return usage_day(int(time.time() // 60), self.usage_state["day_start"]).isoformat()

    def _toggle_usage_budget_mute(self) -> None:
        budget = dict(self.usage_state.get("budget", {}))
        if not budget.get("limit"):
            return
        day = self._usage_budget_day()
        if budget.get("muted_day") == day:
            budget.pop("muted_day")
        else:
            budget["muted_day"] = day
            self._usage_budget_notice = None
        self.usage_state["budget"] = budget
        self._deliver_usage_budget()
        self.persist()
        self.draw()

    def _collect_usage_budget(self, view) -> None:
        if view.scan.pending or not view.has_data:
            return
        day = view.days[-1][0].isoformat()
        budget = self.usage_state.get("budget", {})
        levels = usage_budget.crossed_levels(budget, day, view.today)
        if day == self._usage_budget_day() and levels:
            self._usage_budget_pending = day, levels

    def _deliver_usage_budget(self) -> None:
        if self._usage_budget_pending is None:
            return
        day, levels = self._usage_budget_pending
        budget = self.usage_state.get("budget", {})
        if day != self._usage_budget_day() or not self.usage_state["enabled"] or not budget.get("limit"):
            self._usage_budget_pending = None
            return
        muted = budget.get("muted_day") == day
        if not muted and (self._drag or self._oneshot):
            return
        self._usage_budget_pending = None
        self.usage_state["budget"] = usage_budget.remember_levels(budget, day, levels)
        self.persist()
        if not muted:
            self._usage_budget_notice = time.monotonic() + 5, levels
            self._play_module_reaction("jumping")

    def _show_usage_report(self, path: Path) -> None:
        try:
            if os.name == "nt":
                os.startfile(path)
            else:
                command = "open" if sys.platform == "darwin" else "xdg-open"
                subprocess.Popen([command, str(path)], start_new_session=True)
        except OSError:
            self._toast(tr(self.language, "usage.report_error", "无法打开用量报表，请重试。"))

    def _poll_usage(self) -> None:
        if self._closing or getattr(self, "_usage_uninstalling", False):
            return
        while True:
            try:
                job, result = self._usage.results.get_nowait()
            except queue.Empty:
                break
            if job == "cursor-import":
                if not self._usage_clearing:
                    key, message = ("usage.cursor_imported", "Cursor 用量已导入。") if result.ok else (
                        "usage.cursor_import_failed", "无法导入，请选择 Cursor 用量页导出的 CSV。")
                    self._toast(tr(self.language, key, message))
                    if result.ok:
                        self._refresh_usage()
                continue
            if job == "csv":
                if not self._usage_clearing:
                    key, message = ("usage.csv_saved", "CSV 已保存。") if result.ok else (
                        "usage.csv_failed", "无法保存 CSV，请选择其他位置后重试。")
                    self._toast(tr(self.language, key, message))
                continue
            if job == "report":
                options, self._usage_report_options = self._usage_report_options, None
                if self.usage_state["enabled"] and options == self._report_options():
                    if result.ok and result.snapshot and "report" in result.snapshot:
                        self._show_usage_report(result.snapshot["report"])
                    else:
                        self._toast(tr(self.language, "usage.report_error", "无法打开用量报表，请重试。"))
                elif self.usage_state["enabled"] and options is not None:
                    self._usage_report_due = True
            if not self.usage_state["enabled"] or self._usage_requested_day != self.usage_state["day_start"]:
                continue
            self._usage_error = not result.ok
            if result.snapshot:
                self._usage_view = result.snapshot["view"]
                self._collect_usage_budget(self._usage_view)
                if self._usage_view.scan.pending:
                    self._usage_due = time.monotonic() + 0.1
        if self._usage_clearing and not self._usage.busy:
            try:
                self._usage.clear()
            except OSError:
                self._toast(tr(self.language, "usage.clear_failed", "部分用量数据未能删除。关闭报表后可重试。"))
            else:
                self._usage_view = None
                self._usage_error = False
                budget = self.usage_state.get("budget", {})
                if "notified" in budget:
                    budget.pop("notified")
                    self.persist()
                self._toast(tr(self.language, "usage.cleared", "用量数据已清除。"))
            self._usage_clearing = False
        if not self._usage_clearing and not self._usage.busy and self._usage_csv_due is not None:
            path, day_start, days, hide_projects, prefix, estimate = self._usage_csv_due
            if self._usage.request_csv(path, day_start=day_start, days=days, hide_projects=hide_projects,
                                       prefix=prefix, estimate=estimate):
                self._usage_csv_due = None
        elif self.usage_state["enabled"] and not self._usage.busy:
            if self._usage_report_due:
                options = self._report_options()
                day_start, hide_projects, skin, lang, cursor_capture, estimate = options
                self._usage_requested_day = day_start
                if self._usage.request_report(day_start, hide_projects, self._usage_theme(style()), lang,
                                              app_icon_paths(skin)[1], cursor_capture=cursor_capture, estimate=estimate):
                    self._usage_report_due = False
                    self._usage_report_options = options
                    self._usage_due = time.monotonic() + usage_stats.REFRESH_MS / 1000
            elif time.monotonic() >= self._usage_due:
                self._usage_requested_day = self.usage_state["day_start"]
                if self._usage.request(self._usage_requested_day, estimate=self.usage_state.get("estimate_cost", False)):
                    self._usage_due = time.monotonic() + usage_stats.REFRESH_MS / 1000
        self._deliver_usage_budget()
        self.root.after(150, self._poll_usage)

    def _usage_tab_key(self, _event, *, backwards: bool = False):
        if "usage" not in self.available_panels():
            return None
        if not self.bars_visible():
            self._reveal_bars(jump=False)
            self.draw()
        self._cancel_collapse()
        keys = [key for key, *_box in self._panel_hits if key.startswith("tab:") or key in USAGE_ACTIONS]
        if keys:
            step = -1 if backwards else 1
            index = keys.index(self._usage_focus) + step if self._usage_focus in keys else (len(keys) - 1 if backwards else 0)
            self._usage_focus = keys[index % len(keys)]
            self.draw()
        return "break"

    def _usage_activate_key(self, _event):
        key = getattr(self, "_usage_focus", None)
        if self.bars_visible() and key and key.startswith("tab:"):
            self._set_info_panel(key.split(":")[1])
            return "break"
        if self.bars_visible() and self.active_panel() == "usage" and key == "usage:report":
            self._open_usage_report()
            return "break"
        if self.bars_visible() and self.active_panel() == "usage" and key == "usage:budget_mute":
            self._toggle_usage_budget_mute()
            return "break"
        return None

    def _poll_fetch_results(self) -> None:
        if self._closing:
            return
        try:
            while True:
                snap, err = self._fetch_results.get_nowait()
                self._apply_fetch_result(snap, err)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_fetch_results)

    def _apply_fetch_result(self, snap: dict | None, err: str | None) -> None:
        self._busy = False
        if snap is not None and fu.snapshot_updates_display(snap):
            self.snap = snap
            self.error = err
            self._quota_cached = False
            reaction = quota_fetch_oneshot(
                self._remainings(),
                error=bool(self.error),
                has_snap=self.snap is not None,
            )
            if reaction:
                self._play_module_reaction(reaction)
        else:
            self.error = err
            self._quota_cached = self.snap is not None
        self._apply_layout()
        self.draw()

    def animate(self) -> None:
        self._tick += 1
        now = time.monotonic()
        elapsed_ms = (now - self._last_anim_at) * 1000.0
        self._last_anim_at = now
        self._maybe_idle_wave(now)
        name = self._current_anim()
        frames = self._anims.get(name) or []
        if name != self._anim:
            self._anim = name
            self._frame = 0
            self._frame_acc = 0.0
            self._look_acc = 0.0
            if name == "look":
                self._look_frame = self._look_target
        else:
            if name == "look" and self._look_target is not None:
                if self._look_frame is None:
                    self._look_frame = self._look_target
                steps, self._look_acc = _frame_clock_steps(
                    self._look_acc,
                    elapsed_ms,
                    LOOK_TRANSITION_MS,
                )
                for _ in range(min(steps, LOOK_SECTORS)):
                    if self._look_frame == self._look_target:
                        break
                    self._look_frame = _step_circular_index(
                        self._look_frame,
                        self._look_target,
                    )
            elif frames:
                delay = ANIM_MS.get(name, 200)
                steps, self._frame_acc = _frame_clock_steps(
                    self._frame_acc,
                    elapsed_ms,
                    delay,
                )
                last = len(frames) - 1
                if steps and self._oneshot == name and name in ONESHOT_ANIMS:
                    next_frame = self._frame + steps
                    if next_frame > last:
                        self._frame = last
                        self._frame_acc = 0.0
                        if self._oneshot == name:
                            self._oneshot = None
                    else:
                        self._frame = next_frame
                elif steps:
                    self._frame = (self._frame + steps) % len(frames)
        if getattr(self, "clock_enabled", {}).get("timer"):
            was_ringing = bool(clock_module.normalize_clock_state(getattr(self, "clock_state", {})).get("timer_ringing"))
            self.clock_state = clock_module.advance_timer(getattr(self, "clock_state", {}), time.time())
            if self.clock_state.get("timer_ringing") and not was_ringing:
                self._raise_alarm()
                self.persist()
            elif self.clock_state.get("timer_ringing") and not self._drag:
                pulses = getattr(self, "_alarm_pulses", 0)
                if self._oneshot is None and pulses < 4:
                    self._play_module_reaction("jumping")
                    if self._oneshot == "jumping":
                        self._alarm_pulses = pulses + 1
        self.draw()
        self.root.after(TICK_MS, self.animate)
        host = getattr(self, "_modules", None)
        interval = host.refresh_ms(self.enabled) if host is not None else (
            REFRESH_MS if quota_sources_enabled(self.enabled) else None
        )
        if interval and self._tick * TICK_MS % interval < TICK_MS:
            self.refresh_now()

    def draw(self) -> None:
        c = self.canvas
        c.delete("all")
        sprite_y = self._sprite_y
        cx = self._win_w // 2
        photo = self._current_photo()
        if photo is not None:
            h = photo.height()
            w = photo.width()
            c.create_image(cx, sprite_y + h // 2, image=photo)
            self._sprite_box = (cx - w // 2, sprite_y, cx + w // 2, sprite_y + h)
        else:
            c.create_oval(
                cx - 48,
                sprite_y + 20,
                cx + 48,
                sprite_y + 120,
                fill="#f7f7f7",
                outline="#222",
                width=2,
            )
            c.create_text(cx, sprite_y + 70, text=":)", font=("Segoe UI", 18, "bold"))
            self._sprite_box = (cx - 48, sprite_y + 20, cx + 48, sprite_y + 120)

        if self.bars_visible():
            self._draw_bubble()
        if getattr(self, "_usage_budget_notice", None):
            self._draw_usage_budget_notice()
        if self._hover in BUBBLE_ROWS or str(self._hover or "").startswith(("tmr_", "tab:", "usage:")):
            self._draw_reset_tip()

    def _pools(self) -> dict:
        return build_pools(self.snap, language=self.language, cached=getattr(self, "_quota_cached", False))

    def _draw_panel_tabs(self, c, x0: int, x1: int, y0: int, ui: dict) -> int:
        if "usage" in self.available_panels():
            labels = (("clock", tr(self.language, "tab.clock", "时钟")),
                      ("quota", tr(self.language, "tab.quota", "额度")),
                      ("usage", tr(self.language, "tab.usage", "用量")))
            visible = tuple((key, label) for key, label in labels if key in self.available_panels())
            self._panel_hits.extend(ui_kit.tabs(c, self._usage_theme(ui), x0, x1, y0, visible, self.active_panel(),
                                                self._hover, getattr(self, "_press_hit", None), self._usage_focus))
            return y0 + clock_module.PANEL_TAB_H
        pad = 14
        track_y = y0 + 2
        track_h = clock_module.PANEL_TAB_H - 6
        tx0, tx1 = x0 + pad, x1 - pad
        mid = (tx0 + tx1) / 2
        rounded = ui.get("bar_style") != "square"
        inner = ui.get("inner") or ui["bar_track"]
        if rounded:
            canvas_round_rect(c, tx0, track_y, tx1, track_y + track_h, track_h / 2, fill=inner, outline="")
        else:
            c.create_rectangle(tx0, track_y, tx1, track_y + track_h, fill=inner, outline=ui["bubble_outline"])
        active = self.active_panel()
        for pid, label, left, right in (
            ("clock", tr(self.language, "tab.clock", "时钟"), tx0, mid),
            ("quota", tr(self.language, "tab.quota", "额度"), mid, tx1),
        ):
            on = pid == active
            if on:
                if rounded:
                    canvas_round_rect(
                        c, left + 3, track_y + 2, right - 3, track_y + track_h - 2,
                        (track_h - 4) / 2, fill=ui["accent"], outline="",
                    )
                else:
                    c.create_rectangle(left + 2, track_y + 2, right - 2, track_y + track_h - 2, fill=ui["accent"], outline="")
            if on:
                text_fill = "#10243A" if ui.get("decoration") == "circuit" else "#ffffff"
            else:
                text_fill = ui["label"]
            c.create_text(
                (left + right) / 2,
                track_y + track_h / 2,
                text=label,
                fill=text_fill,
                font=ui["font_title"],
            )
            self._panel_hits.append((f"tab:{pid}", int(left), int(track_y), int(right), int(track_y + track_h)))
        return y0 + clock_module.PANEL_TAB_H

    def _alarm_hand(self, c, cx: float, cy: float, length: float, angle: float, color: str, width: float) -> None:
        rad = math.radians(float(angle) - 90.0)
        c.create_line(
            cx, cy,
            cx + length * math.cos(rad),
            cy + length * math.sin(rad),
            fill=color, width=width, capstyle=tk.ROUND,
        )

    def _draw_alarm_clock(self, c, cx: float, cy: float, radius: float, ui: dict, view: dict) -> None:
        tick = getattr(self, "_tick", 0)
        shake = math.sin(tick / 1.6) * 6.0 if view.get("timer_ringing") else 0.0
        cx += shake
        style_key = ui.get("decoration") or "none"
        accent = ui["accent"]
        outline = ui["bubble_outline"]
        face = ui.get("inner") or ui["bubble_fill"]
        pct = ui["pct"]
        low = ui.get("bar_low") or accent
        if view.get("timer_ringing"):
            accent = low
        hour_deg = float(view.get("hour_deg") or 0)
        minute_deg = float(view.get("minute_deg") or 0)
        second_deg = float(view.get("second_deg") or 0)
        if style_key == "circuit":
            c.create_oval(cx - radius - 3, cy - radius - 3, cx + radius + 3, cy + radius + 3, outline=outline, width=2)
            c.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, fill=face, outline=accent, width=2)
            for deg in range(0, 360, 30):
                rad = math.radians(deg - 90)
                inner = radius - 4 if deg % 90 else radius - 7
                c.create_line(
                    cx + inner * math.cos(rad), cy + inner * math.sin(rad),
                    cx + (radius - 1) * math.cos(rad), cy + (radius - 1) * math.sin(rad),
                    fill=accent, width=2 if deg % 90 == 0 else 1,
                )
            fin = radius * 0.42
            for sign in (-1, 1):
                c.create_polygon(
                    cx + sign * 8, cy - radius - 2,
                    cx + sign * (8 + fin), cy - radius - 10,
                    cx + sign * (4 + fin), cy - radius - 16,
                    cx + sign * 4, cy - radius - 6,
                    fill=outline, outline=accent,
                )
            c.create_rectangle(cx - 3, cy - radius - 8, cx + 3, cy - radius - 2, fill=accent, outline="")
            if view.get("timer_mode") == "countdown":
                extent = max(8.0, min(359.0, 360.0 * float(view.get("progress") or 0)))
                c.create_arc(
                    cx - radius + 5, cy - radius + 5, cx + radius - 5, cy + radius - 5,
                    start=90, extent=-extent, style=tk.ARC, outline=accent, width=3,
                )
            self._alarm_hand(c, cx, cy, radius * 0.45, hour_deg, pct, 3)
            self._alarm_hand(c, cx, cy, radius * 0.68, minute_deg, accent, 2)
            self._alarm_hand(c, cx, cy, radius * 0.78, second_deg, low, 1)
            c.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, fill=accent, outline="")
            return
        if style_key == "bow":
            bell_y = cy - radius - 4
            for sign in (-1, 1):
                c.create_oval(
                    cx + sign * 12 - 11, bell_y - 11,
                    cx + sign * 12 + 11, bell_y + 9,
                    fill=accent, outline=outline, width=1,
                )
                c.create_oval(
                    cx + sign * 12 - 6, bell_y - 8,
                    cx + sign * 12 + 2, bell_y - 1,
                    fill="#fff7f2", outline="",
                )
            c.create_oval(cx - 4, bell_y - 6, cx + 4, bell_y + 6, fill=ui.get("label_hot") or accent, outline=outline)
            c.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, fill="#fffaf6", outline=outline, width=2)
            c.create_oval(cx - radius + 4, cy - radius + 4, cx + radius - 4, cy + radius - 4, fill="#fff7f2", outline="")
            c.create_oval(cx - 16, cy + 4, cx - 6, cy + 12, fill="#f4c4bc", outline="")
            c.create_oval(cx + 6, cy + 4, cx + 16, cy + 12, fill="#f4c4bc", outline="")
            for deg in (0, 90, 180, 270):
                rad = math.radians(deg - 90)
                c.create_oval(
                    cx + (radius - 8) * math.cos(rad) - 2,
                    cy + (radius - 8) * math.sin(rad) - 2,
                    cx + (radius - 8) * math.cos(rad) + 2,
                    cy + (radius - 8) * math.sin(rad) + 2,
                    fill=accent, outline="",
                )
            c.create_line(cx - 7, cy + radius + 2, cx - 11, cy + radius + 10, fill=outline, width=2)
            c.create_line(cx + 7, cy + radius + 2, cx + 11, cy + radius + 10, fill=outline, width=2)
            if view.get("timer_mode") == "countdown":
                extent = max(8.0, min(359.0, 360.0 * float(view.get("progress") or 0)))
                c.create_arc(
                    cx - radius + 6, cy - radius + 6, cx + radius - 6, cy + radius - 6,
                    start=90, extent=-extent, style=tk.ARC, outline=accent, width=3,
                )
            self._alarm_hand(c, cx, cy, radius * 0.42, hour_deg, ui["label"], 3)
            self._alarm_hand(c, cx, cy, radius * 0.62, minute_deg, accent, 2)
            self._alarm_hand(c, cx, cy, radius * 0.72, second_deg, ui.get("label_hot") or accent, 1)
            c.create_oval(cx - 3.5, cy - 3.5, cx + 3.5, cy + 3.5, fill=accent, outline="")
            return
        c.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, fill=face, outline=outline, width=2)
        c.create_rectangle(cx - 14, cy - radius - 8, cx - 4, cy - radius + 2, fill=outline, outline="")
        c.create_rectangle(cx + 4, cy - radius - 8, cx + 14, cy - radius + 2, fill=outline, outline="")
        self._alarm_hand(c, cx, cy, radius * 0.5, minute_deg, accent, 2)
        self._alarm_hand(c, cx, cy, radius * 0.7, second_deg, pct, 1)
        c.create_oval(cx - 2, cy - 2, cx + 2, cy + 2, fill=accent, outline="")

    def _draw_clock_button(self, c, x0: int, y0: int, x1: int, y1: int, text: str, key: str, ui: dict, *, primary: bool) -> None:
        rounded = ui.get("bar_style") != "square"
        fill = ui["accent"] if primary else ui["bar_track"]
        if rounded:
            canvas_round_rect(c, x0, y0, x1, y1, (y1 - y0) / 2, fill=fill, outline="")
        else:
            c.create_rectangle(x0, y0, x1, y1, fill=fill, outline=ui["bubble_outline"])
        if primary:
            text_fill = "#10243A" if ui.get("decoration") == "circuit" else "#ffffff"
        else:
            text_fill = ui["label"]
        c.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=text, fill=text_fill, font=ui["font_title"])
        self._panel_hits.append((key, int(x0), int(y0), int(x1), int(y1)))

    def _draw_clock_panel(self, c, x0: int, x1: int, y: int, ui: dict) -> None:
        view = clock_module.clock_panel_view(
            getattr(self, "clock_enabled", {}),
            getattr(self, "clock_state", {}),
            now=time.time(),
            language=self.language,
        )
        family = ui["font_title"][0]
        pad = 16
        cx = (x0 + x1) / 2
        rounded = ui.get("bubble_style") != "classic"
        if view["show_time"]:
            c.create_text(
                x0 + pad, y + 12,
                text=f"{view['weekday']}  {view['date']}",
                fill=ui["muted"], font=ui["font_title"], anchor="w",
            )
            colon = ":" if view["colon_on"] else " "
            c.create_text(cx - 10, y + 54, text=view["hours"], fill=ui["pct"], font=(family, 24, "bold"), anchor="e")
            c.create_text(cx, y + 50, text=colon, fill=ui["accent"], font=(family, 22, "bold"))
            c.create_text(cx + 10, y + 54, text=view["minutes"], fill=ui["pct"], font=(family, 24, "bold"), anchor="w")
            c.create_text(x1 - pad, y + 54, text=view["seconds"], fill=ui["accent"], font=ui["font_title"], anchor="e")
            y += clock_module.CLOCK_TIME_H
        if view["show_timer"]:
            inner = ui.get("inner") or ui["bar_track"]
            card_y0 = y
            card_y1 = y + clock_module.CLOCK_TIMER_H - 8
            if rounded:
                canvas_round_rect(c, x0 + pad, card_y0, x1 - pad, card_y1, 16, fill=inner, outline="")
            else:
                c.create_rectangle(x0 + pad, card_y0, x1 - pad, card_y1, fill=inner, outline=ui["bubble_outline"])
            mode_y = card_y0 + 10
            mode_h = 22
            mid = (x0 + x1) / 2
            self._draw_clock_button(
                c, x0 + pad + 10, mode_y, mid - 4, mode_y + mode_h, tr(self.language, "timer.alarm", "闹钟"), "tmr_mode_countdown", ui,
                primary=view["timer_mode"] == "countdown",
            )
            self._draw_clock_button(
                c, mid + 4, mode_y, x1 - pad - 10, mode_y + mode_h, tr(self.language, "timer.stopwatch", "秒表"), "tmr_mode_stopwatch", ui,
                primary=view["timer_mode"] == "stopwatch",
            )
            face_cx = x0 + pad + 40
            face_cy = card_y0 + 72
            self._draw_alarm_clock(c, face_cx, face_cy, 28, ui, view)
            text_x = face_cx + 42
            c.create_text(text_x, card_y0 + 48, text=view["timer_status"], fill=ui["accent"], font=ui["font"], anchor="w")
            c.create_text(text_x, card_y0 + 74, text=view["timer_text"], fill=ui["pct"], font=(family, 18, "bold"), anchor="w")
            if view["timer_mode"] == "countdown":
                chip_y0 = card_y0 + 98
                chip_y1 = chip_y0 + 20
                chip_x = text_x
                for preset in view["presets"]:
                    right = chip_x + 34
                    self._draw_clock_button(
                        c, chip_x, chip_y0, right, chip_y1, preset["label"],
                        f"tmr_preset_{preset['minutes']}", ui, primary=bool(preset["selected"]),
                    )
                    chip_x = right + 6
            bw, bh = 54, 22
            by1 = card_y1 - 10
            by0 = by1 - bh
            reset_x1 = x1 - pad - 12
            reset_x0 = reset_x1 - bw
            tog_x1 = reset_x0 - 8
            tog_x0 = tog_x1 - bw
            self._draw_clock_button(c, tog_x0, by0, tog_x1, by1, view["toggle_label"], "tmr_toggle", ui, primary=True)
            self._draw_clock_button(c, reset_x0, by0, reset_x1, by1, view["reset_label"], "tmr_reset", ui, primary=False)

    def _ui_fonts(self):
        ui = style()
        key = (tuple(ui["font"]), tuple(ui["font_title"]))
        cached = getattr(self, "_tk_font_cache", None)
        if cached is not None and cached[0] == key:
            return cached[1], cached[2]
        body = tkfont.Font(font=ui["font"])
        title = tkfont.Font(font=ui["font_title"])
        self._tk_font_cache = (key, body, title)
        return body, title

    def _usage_theme(self, ui):
        cache = self._usage_theme_cache
        if cache is None or cache[0] != self.skin_id:
            cache = self._usage_theme_cache = self.skin_id, ui_tokens.theme(ui)
        return cache[1]

    def _usage_notice(self, view):
        lang = self.language
        if self._usage_error:
            return tr(lang, "usage.unavailable", "暂时无法读取用量。重新打开板块可重试。")
        if view is None or view.scan.pending:
            return tr(lang, "usage.first_scan", "正在统计历史用量…")
        if view.scan.paused:
            names = " / ".join(ui_tokens.SOURCE_NAMES[source] for source in view.scan.paused)
            return tr(lang, "usage.paused", "日志格式已变化 · {source} 已暂停", source=names)
        if view.scan.errors:
            names = " / ".join(ui_tokens.SOURCE_NAMES[source] for source in view.scan.errors)
            return tr(lang, "usage.source_error", "无法读取日志 · {source}", source=names)
        if not view.has_data:
            return tr(lang, "usage.empty", "暂无本机用量。运行一次 Claude Code、Codex 或 Grok Build 请求后即可开始统计。")
        return ""

    def _draw_usage_panel(self, c, x0, x1, y, ui) -> None:
        skin = self._usage_theme(ui)
        colors = skin.colors
        left, right = x0 + 12, x1 - 12
        lang = self.language
        view = self._usage_view
        notice = self._usage_notice(view)
        busy = self._usage_report_due or self._usage_report_options is not None
        budget = self.usage_state.get("budget", {})
        limit = budget.get("limit")
        day = self._usage_budget_day()
        muted = budget.get("muted_day") == day
        show_estimate = self.usage_state.get("estimate_cost", False)
        button_y = y + (230 if show_estimate else 210)
        if limit:
            mute = (left, button_y, left + 116, button_y + 24)
            key = "usage:budget_mute"
            label = tr(lang, "usage.budget_unmute", "取消今日静音") if muted else tr(lang, "usage.budget_mute", "今日静音")
            ui_kit.panel_button(c, skin, mute, label, self._hover == key,
                                getattr(self, "_press_hit", None) == key, self._usage_focus == key)
            self._panel_hits.append((key, *mute))
        button = (right - 116, button_y, right, button_y + 24)
        label = tr(lang, "usage.report_preparing", "正在生成报表…") if busy else tr(lang, "usage.report", "打开报表 ›")
        ui_kit.panel_button(c, skin, button, label, self._hover == "usage:report",
                             getattr(self, "_press_hit", None) == "usage:report", self._usage_focus == "usage:report",
                             disabled=busy or self._preview_mode)
        self._panel_hits.append(("usage:report", *button))
        grok, missing, cursor = view.spend if view is not None else (None, 0, 0)
        cost = tr(lang, "usage.grok_spend", "Grok Build 历史 · {amount}",
                  amount=local_usage_sources.format_cost(grok, compact=True))
        if missing:
            cost += " · " + tr(lang, "usage.grok_spend_partial", "{count} 轮无金额", count=missing)
        if view is not None and view.cursor_cost is not None:
            cursor_status = tr(lang, "usage.cursor_csv_spend", "Cursor CSV · {amount}",
                               amount=local_usage_sources.format_cost(view.cursor_cost, compact=True))
        elif view is not None and view.cursor_imported:
            cursor_status = tr(lang, "usage.cursor_csv_empty", "Cursor CSV · 文件中无金额")
        elif cursor:
            cursor_status = tr(lang, "usage.cursor_spend_tokens", "Cursor · 已记录 {count} 轮，未提供金额", count=cursor)
        elif self.usage_state.get("cursor_capture"):
            cursor_status = tr(lang, "usage.cursor_spend_wait", "Cursor · 等待桌面 Agent 完成一轮")
        else:
            cursor_status = tr(lang, "usage.cursor_spend_off", "Cursor · 本地采集未开启")
        c.create_text(left, y + 150, anchor="nw", text=cost, fill=colors["text_strong"], font=skin.font("small"))
        c.create_text(left, y + 166, anchor="nw", text=cursor_status, fill=colors["text_muted"], font=skin.font("small"))
        if show_estimate:
            ticks, unpriced = view.estimate if view is not None else (None, ())
            amount = local_usage_sources.format_cost(ticks, compact=True)
            if ticks is None and unpriced:
                amount = tr(lang, "report.estimate_unpriced", "无价格")
            estimate_label = tr(lang, "usage.estimate_today", "今日 API 估算（非账单） · {amount}", amount=amount)
            if ticks is not None and unpriced:
                estimate_label += " · " + tr(lang, "usage.estimate_partial", "部分模型")
            c.create_text(left, y + 182, anchor="nw", text=estimate_label, width=right - left,
                          fill=colors["text_muted"], font=skin.font("small"))
        if view is None or not view.has_data:
            ui_kit.empty_state(c, skin, left, y + 16, right - left, notice)
            return
        fmt = usage_stats.format_tokens
        if view.yesterday_so_far:
            delta = round(100 * (view.today - view.yesterday_so_far) / view.yesterday_so_far)
            mark = f"↑ {delta}%" if delta > 0 else f"↓ {-delta}%" if delta < 0 else "0%"
            comparison = tr(lang, "usage.comparison", "较昨日 {value}", value=mark)
        else:
            comparison = ""
        level = usage_budget.budget_level(view.today, limit) if view.days[-1][0].isoformat() == day else 0
        tone = "danger" if level == 100 else "warn" if level == 80 else "text_strong"
        ui_kit.big_number(c, skin, left, right, y + 8,
                          tr(lang, "usage.today", "今日 token · 不含缓存读取"), fmt(view.today), comparison, tone=tone)
        self._panel_hits.append(("usage:comparison", right - 112, y + 24, right, y + 48))
        cache = tr(lang, "usage.cache", "缓存读取 {count}", count=fmt(view.cache_read))
        c.create_text(left, y + 55, anchor="nw", text=cache, fill=colors["text_muted"], font=skin.font("body"))
        if limit:
            label = (tr(lang, "usage.budget_level", "预算 {limit} · 已达 {level}%", limit=fmt(limit), level=level)
                     if level else tr(lang, "usage.budget_label", "预算 {limit}", limit=fmt(limit)))
            c.create_text(right, y + 55, anchor="ne", text=label, fill=colors[tone], font=skin.font("small"))
        values = tuple(total for _day, total in view.days)
        self._panel_hits.extend(ui_kit.sparkline(c, skin, left, right, y + 76, 28, values, self._hover))
        for index, (source, (input_count, write, _read, output)) in enumerate(view.sources):
            start = left + (index % 2) * (right - left) // 2
            line = y + 112 + 18 * (index // 2)
            c.create_text(start, line, anchor="nw", text=f"{ui_tokens.SOURCE_NAMES[source]} {fmt(input_count + write + output)}",
                          fill=colors[source], font=skin.font("body"))
            self._panel_hits.append((f"usage:source:{source}", start, line - 2, start + (right - left) // 2, line + 16))
        if notice:
            c.create_text(left, button_y - 29, anchor="nw", text=notice, width=right - left,
                          fill=colors["text_muted"], font=skin.font("small"))

    def _draw_usage_budget_notice(self) -> None:
        expiry, levels = self._usage_budget_notice
        if time.monotonic() >= expiry:
            self._usage_budget_notice = None
            return
        if self._drag:
            return
        skin = self._usage_theme(style())
        tone = "danger" if levels[-1] == 100 else "warn"
        lang = self.language
        message = (tr(lang, "usage.budget_reached_both", "每日预算已达 80% 和 100%") if len(levels) == 2 else
                   tr(lang, "usage.budget_reached", "每日预算已达 {level}%", level=levels[-1]))
        canvas = self.canvas
        top = self._sprite_y + 7
        width = min(self._win_w - 16, 220)
        center = self._win_w / 2
        left, right = center - width / 2, center + width / 2
        canvas_round_rect(canvas, left, top, right, top + 34, 8, fill=skin.colors["surface"], outline=skin.colors[tone])
        canvas.create_text(center, top + 17, text=message, width=width - 12, justify="center",
                           font=skin.font("body"), fill=skin.colors[tone])

    def _draw_bubble(self) -> None:
        self._panel_hits = []
        panel = self.active_panel()
        if panel is None:
            return
        c = self.canvas
        ui = style()
        rounded = ui.get("bubble_style") != "classic"
        y0 = ui["bubble_top"]
        _w, _h, bubble_h = self._layout_metrics()
        y1 = bubble_h
        x0, x1 = 10, self._win_w - 10
        r = ui.get("radius") or 0
        cx = self._win_w // 2
        if panel == "usage":
            ui_kit.bubble(c, self._usage_theme(ui), (x0, y0, x1, y1), cx, canvas_round_rect)
            self._draw_decoration(cx, y0)
        elif rounded:
            canvas_round_rect(
                c, x0 + 3, y0 + 4, x1 + 3, y1 + 4, r,
                fill=ui["bubble_shadow"], outline="",
            )
            canvas_round_rect(
                c, x0, y0, x1, y1, r,
                fill=ui["bubble_fill"], outline=ui["bubble_outline"], width=2,
            )
            c.create_polygon(
                cx - 12, y1 - 8,
                cx + 12, y1 - 8,
                cx, y1 + 12,
                fill=ui["bubble_outline"], outline=ui["bubble_outline"],
            )
            c.create_polygon(
                cx - 10, y1 - 10,
                cx + 10, y1 - 10,
                cx, y1 + 10,
                fill=ui["bubble_fill"], outline=ui["bubble_fill"],
            )
            if panel == "quota":
                self._draw_decoration(cx, y0)
        else:
            c.create_rectangle(x0, y0, x1, y1, fill=ui["bubble_fill"], outline=ui["bubble_outline"], width=1)
            c.create_polygon(
                cx - 8, y1, cx + 8, y1, cx, y1 + 10,
                fill=ui["bubble_fill"], outline=ui["bubble_fill"],
            )
        tabs = len(self.available_panels()) > 1
        content_top = self._draw_panel_tabs(c, x0, x1, y0, ui) if tabs else y0
        if panel == "clock":
            self._draw_clock_panel(c, x0, x1, content_top, ui)
            return
        if panel == "usage":
            self._draw_usage_panel(c, x0, x1, content_top, ui)
            return
        rows = self.visible_rows()
        if not rows:
            return
        pools = self._pools()
        pad = 16
        title_x = x0 + pad
        pct_right = x1 - pad
        title_font, pct_font = self._ui_fonts()
        max_title = max((title_font.measure(pools[key]["title"]) for key in rows), default=0)
        max_pct = max((pct_font.measure(format_pool_pct(pools[key])) for key in rows), default=0)
        max_pct = max(max_pct, pct_font.measure("100%  100%"))
        period_x = title_x + max_title + 12
        pct_left = pct_right - max_pct
        for i, key in enumerate(rows):
            top = content_top + i * ui["row_h"]
            hot = self._hover in (key, "both")
            fill = ui["label_hot"] if hot else ui["label"]
            pool = pools[key]
            c.create_text(
                title_x,
                top + 14,
                text=pool["title"],
                fill=fill,
                font=ui["font_title"] if hot else ui["font"],
                anchor="w",
            )
            tag = str(pool.get("tag") or "")
            if tag and period_x + title_font.measure(tag) <= pct_left - 8:
                c.create_text(
                    period_x,
                    top + 14,
                    text=tag,
                    fill=ui.get("muted") or ui["label"],
                    font=ui["font"],
                    anchor="w",
                )
            c.create_text(
                pct_right,
                top + 14,
                text=format_pool_pct(pool),
                fill=ui["pct"] if not hot else ui["label_hot"],
                font=ui["font_title"],
                anchor="e",
            )
            if pool.get("show_bar", True):
                self._bar(
                    title_x,
                    top + 24,
                    (x1 - x0) - pad * 2,
                    12,
                    pool["remaining"],
                    layers=pool.get("layers"),
                )

    def _draw_bow(self, x: float, y: float) -> None:
        paint_bubble_decoration(self.canvas, x, y, style(), "bow")

    def _draw_circuit(self, x: float, y: float) -> None:
        paint_bubble_decoration(self.canvas, x, y, style(), "circuit")

    def _draw_paw(self, x: float, y: float) -> None:
        paint_bubble_decoration(self.canvas, x, y, style(), "paw")

    def _draw_beret(self, x: float, y: float) -> None:
        paint_bubble_decoration(self.canvas, x, y, style(), "beret")

    def _draw_pcb(self, x: float, y: float) -> None:
        paint_bubble_decoration(self.canvas, x, y, style(), "pcb")

    def _draw_decoration(self, x: float, y: float) -> None:
        paint_bubble_decoration(self.canvas, x, y, style())

    def _wrap_text(self, text: str, font: tkfont.Font, max_px: int) -> list[str]:
        if max_px <= 8 or font.measure(text) <= max_px:
            return [text]
        lines: list[str] = []
        current = ""
        for ch in text:
            trial = current + ch
            if current and font.measure(trial) > max_px:
                lines.append(current.rstrip())
                current = "" if ch == " " else ch
            else:
                current = trial
        if current:
            lines.append(current.rstrip())
        return lines or [text]

    def _reset_lines(self) -> list[str]:
        hover = self._hover
        english = getattr(self, "language", "zh-CN") == "en"
        if hover == "tab:quota":
            return ["Quota panel", "View remaining AI tool allowances"] if english else ["额度板块", "查看 AI 工具剩余额度"]
        if hover == "tab:clock":
            return ["Clock panel", "Local time, stopwatch, and countdown"] if english else ["时钟板块", "本地时间、秒表和倒计时闹钟"]
        if hover == "tab:usage":
            return ["Local token usage"] if english else ["本地 Token 用量"]
        if str(hover or "").startswith("usage:"):
            view = self._usage_view
            if view is None or not ui_kit.tooltip_ready(time.monotonic() - self._hover_since):
                return []
            fmt = usage_stats.format_tokens
            if hover.startswith("usage:day:"):
                day, count = view.days[int(hover.rsplit(":", 1)[-1])]
                return [str(day), f"{fmt(count)} token"]
            if hover.startswith("usage:source:"):
                source = hover.rsplit(":", 1)[-1]
                values = dict(view.sources).get(source)
                if values is not None:
                    breakdown = tr(self.language, "usage.source_tip", "输入 {input} · 缓存写入 {write}\n缓存读取 {read} · 输出 {output}",
                                   **dict(zip(("input", "write", "read", "output"), map(fmt, values))))
                    return [ui_tokens.SOURCE_NAMES[source], *breakdown.splitlines()]
            if hover == "usage:comparison":
                return [tr(self.language, "usage.comparison_tip", "与昨日同一当地时刻之前的用量比较。")]
            return []
        if hover == "tmr_toggle":
            state = clock_module.normalize_clock_state(getattr(self, "clock_state", {}))
            if state.get("timer_ringing"):
                return ["Alarm", "Stop sound"] if english else ["闹钟", "关掉铃声"]
            label = ("Countdown" if state.get("timer_mode") == "countdown" else "Stopwatch") if english else ("倒计时" if state.get("timer_mode") == "countdown" else "秒表")
            return [label, ("Pause" if state.get("timer_running") else "Start") if english else ("暂停" if state.get("timer_running") else "开始")]
        if hover == "tmr_reset":
            return ["Alarm", "Reset"] if english else ["闹钟", "归零"]
        if hover == "tmr_mode_stopwatch":
            return ["Stopwatch", "Count upward"] if english else ["秒表", "正向计时"]
        if hover == "tmr_mode_countdown":
            return ["Alarm", "Countdown"] if english else ["闹钟", "倒计时"]
        if str(hover or "").startswith("tmr_preset_"):
            minutes = str(hover).split('_')[-1]
            return ["Countdown", f"{minutes} minutes"] if english else ["倒计时", f"{minutes} 分钟"]
        pools = self._pools()
        if hover == "both":
            keys = list(self.visible_rows())
        elif hover in BUBBLE_ROWS:
            keys = [hover]
        else:
            keys = []
        lines: list[str] = []
        fetching = self._busy or self.snap is None
        for i, key in enumerate(keys):
            if i:
                lines.append("")
            lines.extend(pool_tip_lines(pools[key], fetching=fetching, language=self.language))
        return lines

    def _draw_reset_tip(self) -> None:
        if self._drag:
            return
        rows = self._reset_lines()
        if not any(rows):
            return
        c = self.canvas
        mx, my = self._mouse
        ui = style()
        pad_x, pad_y = 10, 8
        width = max(160, min(240, self._win_w - 16))
        inner = width - 2 * pad_x
        font_n, font_b = self._ui_fonts()
        line_h = max(font_n.metrics("linespace"), 16)
        chunks: list[tuple[str, bool] | None] = []
        height = pad_y * 2
        for line in rows:
            if line == "":
                chunks.append(None)
                height += 6
                continue
            title = line in ROW_LABELS.values() or line in {meta["title"] for meta in POOL_META.values()}
            font = font_b if title else font_n
            wrapped = self._wrap_text(line, font, inner)
            for i, piece in enumerate(wrapped):
                chunks.append((piece, title and i == 0))
                height += line_h
        tx = mx + 14
        ty = my + 16
        if tx + width > self._win_w - 6:
            tx = mx - width - 8
        if ty + height > self._win_h - 6:
            ty = my - height - 8
        tx = max(6, min(tx, self._win_w - width - 6))
        ty = max(6, min(ty, self._win_h - height - 6))
        rounded = style().get("tip_style") != "square"
        if rounded:
            canvas_round_rect(
                c, tx, ty, tx + width, ty + height, 12,
                fill=ui["tip_fill"], outline=ui["tip_outline"], width=2,
            )
        else:
            c.create_rectangle(
                tx,
                ty,
                tx + width,
                ty + height,
                fill=ui["tip_fill"],
                outline=ui["tip_outline"],
                width=1,
            )
        y = ty + pad_y + 2
        for item in chunks:
            if item is None:
                y += 6
                continue
            piece, title = item
            c.create_text(
                tx + pad_x,
                y,
                text=piece,
                fill=ui["tip_title"] if title else ui["tip_text"],
                font=ui["font_title"] if title else ui["font"],
                anchor="nw",
            )
            y += line_h

    def _draw_spinner(self, cx: float, cy: float, radius: float = 6, color: str | None = None) -> None:
        if color is None:
            color = style()["spinner"]
        start = (-self._tick * 16) % 360
        self.canvas.create_arc(
            cx - radius,
            cy - radius,
            cx + radius,
            cy + radius,
            start=start,
            extent=270,
            style=tk.ARC,
            outline=color,
            width=2,
        )

    def _fill_bar(self, x: int, y: int, w: int, h: int, pct: float, fill: str, cute: bool) -> None:
        if pct <= 0:
            return
        fw = max(2, int(round(w * pct / 100.0)))
        x2 = x + min(w, fw)
        if cute:
            canvas_round_rect(self.canvas, x, y, x2, y + h, h / 2, fill=fill, outline="")
        else:
            self.canvas.create_rectangle(x, y, x2, y + h, fill=fill, outline="")

    def _bar(self, x: int, y: int, w: int, h: int, remaining, layers=None) -> None:
        c = self.canvas
        ui = style()
        cute = ui.get("bar_style") != "square"
        if cute:
            canvas_round_rect(c, x, y, x + w, y + h, h / 2, fill=ui["bar_track"], outline="")
        else:
            c.create_rectangle(x, y, x + w, y + h, fill=ui["bar_track"], outline="")
        fills: list[tuple[float, str, str]] = []
        for layer in layers or []:
            rem = layer.get("remaining")
            if rem is None:
                continue
            pct = max(0.0, min(100.0, float(rem)))
            tone = layer.get("tone") or "dark"
            color = remaining_bar_fill(pct, ui, tone=tone)
            fills.append((pct, color, tone))
        if fills:
            for pct, color, _tone in sorted(
                fills, key=lambda item: (-item[0], 0 if item[2] == "light" else 1)
            ):
                self._fill_bar(x, y, w, h, pct, color, cute)
            return
        if remaining is None:
            pulse = 0.55 + 0.25 * math.sin(self._tick / 7.0)
            fill = _blend_hex(ui["bar_track"], ui.get("spinner") or ui["bar_ok"], pulse)
            sweep = int((w - 22) * (0.35 + 0.2 * math.sin(self._tick / 8.0)))
            offset = int((w - 22 - sweep) * (0.5 + 0.5 * math.sin(self._tick / 11.0)))
            x1 = x + offset
            x2 = x + offset + max(8, sweep)
            if cute:
                canvas_round_rect(c, x1, y, x2, y + h, h / 2, fill=fill, outline="")
            else:
                c.create_rectangle(x1, y, x2, y + h, fill=fill, outline="")
            self._draw_spinner(x + w - 10, y + h / 2, radius=5)
            return
        pct = max(0.0, min(100.0, float(remaining)))
        self._fill_bar(x, y, w, h, pct, remaining_bar_fill(pct, ui), cute)

    def run(self) -> None:
        print("entering mainloop", flush=True)
        self.root.mainloop()
        print("mainloop exit", flush=True)


def smoke_test() -> None:
    if Image is None:
        raise RuntimeError("Pillow is not available")
    default_spec = load_skin_spec(DEFAULT_SKIN_ID)
    atlas_path = skin_atlas_path(DEFAULT_SKIN_ID)
    if atlas_path is None:
        raise RuntimeError("default spritesheet is missing")
    atlas = default_spec.get("atlas") or {}
    expected = (int(atlas.get("width") or 0), int(atlas.get("height") or 0))
    with Image.open(atlas_path) as image:
        if image.size != expected:
            raise RuntimeError(f"spritesheet size {image.size} does not match {expected}")
        image.verify()
    icon_dir = skin_folder(DEFAULT_SKIN_ID)
    if not (icon_dir / "app.ico").exists() or not (icon_dir / "app.png").exists():
        raise RuntimeError("application icons are missing")
    if usage_pricing.estimate_ticks("gpt-5.2-codex", 1, 0, 0, 0) is None:
        raise RuntimeError("bundled model rates are missing")
    print(f"smoke test OK: v{APP_VERSION} {atlas_path} {expected}")


def visual_smoke_snapshot() -> dict:
    return {
        "status": fu.STATUS_COMPLETE,
        "plan": "Visual Smoke",
        "period": {"end": "2030-01-01T00:00:00Z"},
        "used_percent": 28.0,
        "remaining_percent": 72.0,
        "products_used_percent": {"GrokChat": 28.0},
        "cursor": {
            "source_status": fu.SOURCE_OK,
            "grok_bot": {
                "used_percent": 39.0,
                "remaining_percent": 61.0,
                "resets_at": "2030-01-02T00:00:00Z",
            },
            "cursor_monthly": {
                "billing_cycle_end": "2030-01-31T00:00:00Z",
                "included_limit_cents": 2000,
                "included_used_cents": 650,
                "on_demand_allowed": False,
                "cursor_models": {"remaining_percent": 48.0, "hint": "Visual smoke test"},
                "other_models": {"remaining_percent": 84.0, "hint": "Visual smoke test"},
            },
        },
        "codex": {
            "source_status": fu.SOURCE_OK,
            "plan_type": "pro",
            "primary": {
                "remaining_percent": 67.0,
                "resets_at": "2030-01-01T05:00:00Z",
                "hint": "5 小时窗口",
            },
            "secondary": {
                "remaining_percent": 81.0,
                "resets_at": "2030-01-07T00:00:00Z",
                "hint": "7 天窗口",
            },
        },
        "claude": {
            "source_status": fu.SOURCE_OK,
            "plan_type": "pro",
            "primary": {
                "remaining_percent": 90.0,
                "resets_at": "2030-01-01T05:00:00Z",
                "hint": "5 小时窗口",
            },
            "secondary": {
                "remaining_percent": 76.0,
                "resets_at": "2030-01-07T00:00:00Z",
                "hint": "7 天窗口",
            },
            "models": {"opus": {"remaining_percent": 64.0}},
            "extra_usage_percent": None,
        },
        "errors": None,
    }


def main() -> None:
    args = sys.argv[1:]
    if args == ["--cursor-usage-hook"]:
        def allowed():
            settings = load_state()["modules"].get("usage", {})
            return settings.get("enabled") is True and settings.get("cursor_capture") is True

        local_usage_sources.cursor_hook(DATA_DIR / usage_stats.DATABASE, allowed)
        return
    if "--smoke-test" in args:
        smoke_test()
        return
    if "--visual-smoke-test" in args:
        UsagePet(preview_snapshot=visual_smoke_snapshot(), auto_close_ms=3000).run()
        return
    if "--hook" in args:
        launch_detached()
        return
    if "--watch" in args:
        import watch_apps

        watch_apps.main()
        return
    if "--install" in args:
        activate_skin(str(load_state().get("skin") or DEFAULT_SKIN_ID))
        print(install_hook())
        print(create_desktop_shortcut())
        return
    if "--uninstall" in args:
        result = purge_local_residue()
        program_scheduled = False
        if not result["errors"]:
            try:
                program_scheduled = schedule_self_delete()
            except Exception as exc:
                result["errors"].append(f"program folder: {exc}")
        print(format_purge_report(result, program_scheduled=program_scheduled), flush=True)
        if result["errors"]:
            raise SystemExit(1)
        return
    if "--cli" in args:
        snap = fu.snapshot()
        if fu.write_snapshot(snap):
            print("updated local usage snapshot")
        else:
            print("usage unavailable; kept previous local snapshot", file=sys.stderr)
        raise SystemExit(fu.exit_code_for_snapshot(snap))

    log = DATA_DIR / "pet.log"
    try:
        sys.stderr = open(log, "a", encoding="utf-8")
        sys.stdout = sys.stderr
        print(f"start pid={os.getpid()}", flush=True)
    except OSError:
        pass
    try:
        if not claim_singleton():
            return
        try:
            import watch_apps

            watch_apps.clear_dismissed()
        except Exception:
            pass
        UsagePet().run()
    except Exception:
        import traceback

        try:
            log.write_text(fu.redact_sensitive_text(traceback.format_exc(), limit=4000), encoding="utf-8")
        except OSError:
            pass
        raise


if __name__ == "__main__":
    main()
