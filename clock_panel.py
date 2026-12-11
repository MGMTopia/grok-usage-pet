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
    c.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, fill=face, outline=outline, width=2)
    c.create_rectangle(cx - 14, cy - radius - 8, cx - 4, cy - radius + 2, fill=outline, outline="")
    c.create_rectangle(cx + 4, cy - radius - 8, cx + 14, cy - radius + 2, fill=outline, outline="")
    _alarm_hand(c, cx, cy, radius * 0.4, hour_deg, pct, 3)
    _alarm_hand(c, cx, cy, radius * 0.5, minute_deg, accent, 2)
    _alarm_hand(c, cx, cy, radius * 0.7, second_deg, pct, 1)
    c.create_oval(cx - 2, cy - 2, cx + 2, cy + 2, fill=accent, outline="")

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
