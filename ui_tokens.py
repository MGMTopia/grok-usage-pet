"""Shared palette and typography for the usage panel and report."""

from __future__ import annotations

import sys
from dataclasses import dataclass

SPACE = (4, 8, 12, 16, 24)
TYPE_SIZE = {"small": 10, "body": 11, "title": 14, "number": 22}
CLICK_SIZE = 24
PANEL_MIN_WIDTH = 292
PANEL_WIDTH = 320
TOOLTIP_MS = 400
SOURCE_NAMES = {"claude_code": "Claude Code", "codex": "Codex", "grok_build": "Grok Build", "cursor_ide": "Cursor",
                "cursor_csv": "Cursor CSV", "grok_bot": "Grok Bot"}

_COLOR_KEYS = {
    "surface": "bubble_fill", "surface_inner": "inner", "outline": "bubble_outline",
    "shadow": "bubble_shadow", "text": "label", "text_strong": "label_hot",
    "text_muted": "muted", "accent": "accent", "ok": "bar_ok", "warn": "bar_mid",
    "danger": "bar_low", "track": "bar_track", "tip_surface": "tip_fill",
    "tip_outline": "tip_outline", "tip_text": "tip_text",
}


def _rgb(color):
    return tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))


def _luminance(color):
    channels = [n / 255 for n in _rgb(color)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return sum(value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722)))


def contrast(a, b):
    dark, light = sorted((_luminance(a), _luminance(b)))
    return (light + 0.05) / (dark + 0.05)


def _blend(a, b, weight):
    rgb = [round(x + (y - x) * weight) for x, y in zip(_rgb(a), _rgb(b))]
    return "#" + "".join(f"{n:02x}" for n in rgb)


def legible(color, background, threshold=4.5):
    if contrast(color, background) >= threshold:
        return color
    target = max(("#000000", "#ffffff"), key=lambda value: contrast(value, background))
    for step in range(1, 21):
        candidate = _blend(color, target, step / 20)
        if contrast(candidate, background) >= threshold:
            return candidate
    return target


@dataclass(frozen=True)
class Theme:
    colors: dict[str, str]
    radius: int
    rounded: bool
    family: str
    digits: str

    def font(self, role):
        weight = "bold" if role in ("title", "number") else "normal"
        return (self.digits if role == "number" else self.family, -TYPE_SIZE[role], weight)


def theme(style: dict) -> Theme:
    colors = {key: style[value] for key, value in _COLOR_KEYS.items()}
    surface = colors["surface"]
    inner = colors["surface_inner"]
    for key in ("text", "text_strong", "text_muted", "accent", "ok", "warn", "danger"):
        threshold = 5.5 if key == "text_muted" else 4.5
        colors[key] = legible(colors[key], surface, threshold)
        colors[f"{key}_inner"] = legible(colors[key], inner, threshold)
    colors["data_text"] = legible(colors["text"], surface, 6.0)
    colors["data_text_inner"] = legible(colors["text_inner"], inner, 6.0)
    fill = style.get("accent_fill")
    colors["accent_fill"] = fill or colors["accent_inner"]
    colors["accent_text"] = legible(colors["text_inner"] if fill else surface, colors["accent_fill"])
    colors["tip_text"] = legible(colors["tip_text"], colors["tip_surface"])
    colors["claude_code"] = legible("#c9753d", surface)
    colors["codex"] = legible("#7c65da", surface)
    colors["grok_build"] = legible("#006b81", surface)
    colors["cursor_ide"] = legible("#237a53", surface)
    colors["cursor_csv"] = colors["cursor_ide"]
    colors["grok_bot"] = legible("#9a4f8c", surface)
    # Token kinds use the skin's own chart colors so the report matches the
    # panel's sparkline: neutral bars for usage, the accent for output.
    colors["input"] = colors["text_muted"]
    colors["cache_write"] = legible(_blend(colors["text_muted"], surface, 0.35), surface, 3)
    colors["output"] = colors["accent"]
    apple = sys.platform == "darwin"
    return Theme(colors, int(style.get("radius") or 0), style.get("bubble_style") != "classic",
                 "PingFang SC" if apple else "Microsoft YaHei UI", "SF Pro Text" if apple else "Segoe UI")


def css_variables(skin: Theme) -> str:
    properties = {key.replace("_", "-"): value for key, value in skin.colors.items()}
    properties.update({f"font-{key}": f"{value}px" for key, value in TYPE_SIZE.items()})
    properties.update({f"space-{i}": f"{value}px" for i, value in enumerate(SPACE, 1)})
    properties.update({"radius": f"{skin.radius if skin.rounded else 0}px",
                       "color-scheme": "dark" if _luminance(skin.colors["surface_inner"]) < _luminance(skin.colors["text_inner"]) else "light",
                       "font-ui": f'"{skin.family}", system-ui, sans-serif',
                       "font-digits": f'"{skin.digits}", system-ui, sans-serif'})
    return "\n".join(f"  --{key}: {value};" for key, value in properties.items())
