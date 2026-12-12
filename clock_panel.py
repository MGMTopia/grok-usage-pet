"""Render the local clock and timer with shared panel controls."""

import math
import tkinter as tk

import clock_module
import ui_kit
from localization import tr


def _alarm_hand(c, cx: float, cy: float, length: float, angle: float, color: str, width: float) -> None:
    rad = math.radians(float(angle) - 90.0)
    c.create_line(
        cx, cy,
        cx + length * math.cos(rad),
        cy + length * math.sin(rad),
        fill=color, width=width, capstyle=tk.ROUND,
    )

def _draw_alarm_clock(c, cx: float, cy: float, radius: float, ui: dict, view: dict, tick: int) -> None:
    shake = math.sin(tick / 1.6) * 6.0 if view.get("timer_ringing") else 0.0
    cx += shake
    style_key = ui.get("clock_style") or ui.get("decoration") or "plain"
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
        _alarm_hand(c, cx, cy, radius * 0.45, hour_deg, pct, 3)
        _alarm_hand(c, cx, cy, radius * 0.68, minute_deg, accent, 2)
        _alarm_hand(c, cx, cy, radius * 0.78, second_deg, low, 1)
        c.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, fill=accent, outline="")
        return
    if style_key == "bow":
        face_accent = ui.get("accent_fill", accent)
        hour_ink = ui.get("accent_fill", ui["label"])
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
        c.create_oval(cx - 4, bell_y - 6, cx + 4, bell_y + 6, fill=accent, outline=outline)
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
                fill=face_accent, outline="",
            )
        c.create_line(cx - 7, cy + radius + 2, cx - 11, cy + radius + 10, fill=outline, width=2)
        c.create_line(cx + 7, cy + radius + 2, cx + 11, cy + radius + 10, fill=outline, width=2)
        if view.get("timer_mode") == "countdown":
            extent = max(8.0, min(359.0, 360.0 * float(view.get("progress") or 0)))
            c.create_arc(
                cx - radius + 6, cy - radius + 6, cx + radius - 6, cy + radius - 6,
                start=90, extent=-extent, style=tk.ARC, outline=face_accent, width=3,
            )
        _alarm_hand(c, cx, cy, radius * 0.42, hour_deg, hour_ink, 3)
        _alarm_hand(c, cx, cy, radius * 0.62, minute_deg, face_accent, 2)
        _alarm_hand(c, cx, cy, radius * 0.72, second_deg, face_accent, 1)
        c.create_oval(cx - 3.5, cy - 3.5, cx + 3.5, cy + 3.5, fill=face_accent, outline="")
        return
    if style_key == "crt":
        _draw_crt_clock(c, cx, cy, radius, ui, view, tick, hour_deg, minute_deg, second_deg)
        return
    if style_key == "paw":
        _draw_paw_clock(c, cx, cy, radius, ui, view, hour_deg, minute_deg, second_deg)
        return
    if style_key == "bamboo":
        _draw_bamboo_clock(c, cx, cy, radius, ui, view, hour_deg, minute_deg, second_deg, accent)
        return
    c.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, fill=face, outline=outline, width=2)
    c.create_rectangle(cx - 14, cy - radius - 8, cx - 4, cy - radius + 2, fill=outline, outline="")
    c.create_rectangle(cx + 4, cy - radius - 8, cx + 14, cy - radius + 2, fill=outline, outline="")
    _alarm_hand(c, cx, cy, radius * 0.4, hour_deg, pct, 3)
    _alarm_hand(c, cx, cy, radius * 0.5, minute_deg, accent, 2)
    _alarm_hand(c, cx, cy, radius * 0.7, second_deg, pct, 1)
    c.create_oval(cx - 2, cy - 2, cx + 2, cy + 2, fill=accent, outline="")

def _countdown_arc(c, cx: float, cy: float, r: float, view: dict, color: str) -> None:
    if view.get("timer_mode") != "countdown":
        return
    extent = max(8.0, min(359.0, 360.0 * float(view.get("progress") or 0)))
    c.create_arc(cx - r, cy - r, cx + r, cy + r, start=90, extent=-extent, style=tk.ARC, outline=color, width=3)


def _draw_bamboo_clock(c, cx, cy, radius, ui, view, hour_deg, minute_deg, second_deg, accent) -> None:
    # Leave space above the preset buttons, including during the lateral shake.
    cy -= 6
    ink, green, shell = ui["label"], ui["accent"], ui["bubble_outline"]
    cream = ui["inner"]
    honey = _mix(shell, cream, .38)
    rim = accent if view.get("timer_ringing") else shell
    for sign in (-1, 1):
        x, y = cx + 17*sign, cy - 17
        c.create_oval(x-9, y-9, x+9, y+9, fill=rim, outline=ink, width=2)
        c.create_oval(x-5, y-5, x+5, y+5, fill=honey, outline="")
        x = cx + 12*sign
        c.create_oval(x-6, cy+17, x+6, cy+25, fill=shell, outline=ink)
    # Two small bamboo leaves sit between the ears, clear of the dial.
    c.create_polygon(cx, cy-21, cx-8, cy-25, cx-10, cy-32, cx-3, cy-29,
                     fill=green, outline=ink)
    c.create_polygon(cx, cy-21, cx+3, cy-28, cx+11, cy-30, cx+7, cy-24,
                     fill=_mix(green, cream, .28), outline=green)
    r = radius - 1
    c.create_oval(cx-r, cy-r, cx+r, cy+r, fill=rim, outline=ink, width=2)
    r -= 3
    c.create_oval(cx-r, cy-r, cx+r, cy+r, fill=cream, outline=honey)
    _countdown_arc(c, cx, cy, r-2, view, accent)
    for i in range(12):
        theta = math.pi*i/6
        x, y = cx + 14*math.sin(theta), cy - 14*math.cos(theta)
        size = 1.5 if i % 3 == 0 else .8
        c.create_oval(x-size, y-size, x+size, y+size, fill=ink if i%3 == 0 else honey, outline="")
    _alarm_hand(c, cx, cy, 8, hour_deg, ink, 3)
    _alarm_hand(c, cx, cy, 12, minute_deg, green, 2)
    _alarm_hand(c, cx, cy, 15, second_deg, ui["bar_low"], 1)
    c.create_oval(cx-2, cy-2, cx+2, cy+2, fill=honey, outline=ink)


def _draw_crt_clock(c, cx, cy, radius, ui, view, tick, hour_deg, minute_deg, second_deg) -> None:
    """An old terminal monitor, like the one on CRT Crab's back, with a phosphor dial."""
    ringing = bool(view.get("timer_ringing"))
    shell = ui.get("bubble_shadow") or ui["bubble_outline"]
    ink = ui.get("pct") or ui["label"]
    screen = ui.get("tip_fill") or "#213C32"
    phosphor = ui.get("tip_outline") or ui["accent"]
    glow = ui.get("tip_title") or phosphor
    low = ui.get("bar_low") or ui["accent"]
    if ringing and tick % 2:
        screen = _mix(screen, low, 0.45)
    w, h = radius + 4, radius - 6
    c.create_rectangle(cx - 6, cy + h, cx + 6, cy + h + 3, fill=shell, outline=ink)
    c.create_rectangle(cx - 12, cy + h + 3, cx + 12, cy + h + 5, fill=ink, outline="")
    c.create_rectangle(cx - w, cy - h - 2, cx + w, cy + h, fill=shell, outline=ink, width=2)
    c.create_rectangle(cx - w + 4, cy - h + 2, cx + w - 4, cy + h - 4, fill=screen, outline=ink)
    for row in range(int(cy - h + 5), int(cy + h - 5), 4):
        c.create_line(cx - w + 6, row, cx + w - 6, row, fill=_mix(screen, phosphor, 0.18))
    r = h - 6
    for deg in range(0, 360, 90):
        rad = math.radians(deg - 90)
        c.create_rectangle(cx + r * math.cos(rad) - 1, cy - 1 + r * math.sin(rad) - 1,
                           cx + r * math.cos(rad) + 1, cy - 1 + r * math.sin(rad) + 1,
                           fill=phosphor, outline="")
    cy -= 1
    _countdown_arc(c, cx, cy, r + 1, view, low if ringing else phosphor)
    _alarm_hand(c, cx, cy, r * 0.6, hour_deg, glow, 3)
    _alarm_hand(c, cx, cy, r * 0.85, minute_deg, phosphor, 2)
    _alarm_hand(c, cx, cy, r * 0.95, second_deg, low, 1)
    c.create_rectangle(cx - 2, cy - 2, cx + 2, cy + 2, fill=glow, outline="")
    cy += 1
    c.create_oval(cx + w - 8, cy + h - 3, cx + w - 5, cy + h, fill=low if ringing else phosphor, outline="")
    coil_x = cx + w + 2
    for i in range(3):
        top = cy - 8 + i * 5
        c.create_arc(coil_x - 3, top, coil_x + 3, top + 6, start=90, extent=-180, style=tk.ARC, outline=ink, width=2)


def _draw_paw_clock(c, cx, cy, radius, ui, view, hour_deg, minute_deg, second_deg) -> None:
    """A ragdoll-cat clock: dark-point ears, whiskers and two paws as feet."""
    accent = ui["accent"]
    outline = ui["bubble_outline"]
    point = ui["label"]
    face = ui.get("inner") or ui["bubble_fill"]
    pink = "#E8B4A8"
    if view.get("timer_ringing"):
        accent = ui.get("bar_low") or accent
    for sign in (-1, 1):
        c.create_polygon(cx + sign * 6, cy - radius + 3, cx + sign * 21, cy - radius - 11, cx + sign * 22, cy - radius + 9,
                         fill=point, outline=point)
        c.create_polygon(cx + sign * 11, cy - radius + 4, cx + sign * 19, cy - radius - 5, cx + sign * 19, cy - radius + 6,
                         fill=pink, outline="")
    for sign in (-1, 1):
        c.create_oval(cx + sign * 10 - 7, cy + radius - 4, cx + sign * 10 + 7, cy + radius + 6, fill=face, outline=outline, width=2)
    c.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, fill=face, outline=outline, width=2)
    for sign in (-1, 1):
        for dy in (-2, 4):
            c.create_line(cx + sign * (radius - 3), cy + dy, cx + sign * (radius + 9), cy + dy * 1.5,
                          fill=point, width=1)
    for deg in (0, 90, 180, 270):
        rad = math.radians(deg - 90)
        c.create_oval(cx + (radius - 7) * math.cos(rad) - 2, cy + (radius - 7) * math.sin(rad) - 2,
                      cx + (radius - 7) * math.cos(rad) + 2, cy + (radius - 7) * math.sin(rad) + 2,
                      fill=outline, outline="")
    pad_y = cy + radius * 0.5
    c.create_oval(cx - 4, pad_y - 2, cx + 4, pad_y + 3, fill=pink, outline="")
    for dx in (-5, 0, 5):
        c.create_oval(cx + dx - 1.5, pad_y - 6, cx + dx + 1.5, pad_y - 3, fill=pink, outline="")
    _countdown_arc(c, cx, cy, radius - 6, view, accent)
    _alarm_hand(c, cx, cy, radius * 0.42, hour_deg, point, 3)
    _alarm_hand(c, cx, cy, radius * 0.62, minute_deg, accent, 2)
    _alarm_hand(c, cx, cy, radius * 0.72, second_deg, accent, 1)
    c.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, fill=accent, outline="")


def _mix(a: str, b: str, weight: float) -> str:
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * weight):02x}" for x, y in zip(pa, pb))


def draw(canvas, skin, bounds, ui, view, *, tick, language, hover, pressed, focus, round_rect):
    x0, x1, y = bounds
    colors = skin.colors
    left, right = x0 + 16, x1 - 16
    center = (left + right) / 2
    if view["show_time"]:
        canvas.create_text(left, y + 12, text=f"{view['weekday']}  {view['date']}", anchor="w",
                           font=skin.font("small"), fill=colors["text_muted"])
        colon = ":" if view["colon_on"] else " "
        canvas.create_text(center, y + 48, text=f"{view['hours']}{colon}{view['minutes']}",
                           font=skin.font("number"), fill=colors["data_text"])
        canvas.create_text(right, y + 48, text=view["seconds"], anchor="e",
                           font=(skin.digits, -14, "bold"), fill=colors["text_muted"])
        y += clock_module.CLOCK_TIME_H
    if not view["show_timer"]:
        return

    bottom = y + clock_module.CLOCK_TIMER_H - 8
    if skin.rounded:
        round_rect(canvas, left, y, right, bottom, skin.radius, fill=colors["surface_inner"], outline=colors["outline"])
    else:
        canvas.create_rectangle(left, y, right, bottom, fill=colors["surface_inner"], outline=colors["outline"])

    def control(key, label, box, *, selected=False):
        ui_kit.panel_button(canvas, skin, box, label, hover == key, pressed == key, focus == key, selected=selected)
        return key, *box

    mode_top = y + 8
    button_height = ui_kit.CLICK_SIZE
    countdown = view["timer_mode"] == "countdown"
    yield control("tmr_mode_countdown", tr(language, "timer.alarm", "闹钟"),
                  (left + 8, mode_top, center - 4, mode_top + button_height), selected=countdown)
    yield control("tmr_mode_stopwatch", tr(language, "timer.stopwatch", "秒表"),
                  (center + 4, mode_top, right - 8, mode_top + button_height), selected=not countdown)
    _draw_alarm_clock(canvas, left + 43, y + 77, 24, ui, view, tick)
    text_x = left + 84
    canvas.create_text(text_x, y + 52, text=view["timer_status"], anchor="w",
                       font=skin.font("small"), fill=colors["danger_inner"] if view["timer_ringing"] else colors["text_muted_inner"])
    canvas.create_text(text_x, y + 78, text=view["timer_text"], anchor="w",
                       font=skin.font("number"), fill=colors["data_text_inner"])
    if countdown:
        preset_top = y + 99
        step = (right - left - 12) / len(view["presets"])
        for i, preset in enumerate(view["presets"]):
            start = left + 8 + i * step
            yield control(f"tmr_preset_{preset['minutes']}", preset["label"],
                          (start, preset_top, start + step - 4, preset_top + button_height),
                          selected=preset["selected"])
    action_y = bottom - button_height - 8
    yield control("tmr_toggle", view["toggle_label"], (left + 8, action_y, center - 4, action_y + button_height),
                  selected=True)
    yield control("tmr_reset", view["reset_label"], (center + 4, action_y, right - 8, action_y + button_height))
