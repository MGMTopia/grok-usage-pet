"""Render the token usage panel with the shared canvas design language.

The layout is computed by ``plan`` without a canvas, so the window height and
the drawing always agree. Every block is stacked from the top; nothing is
placed at a fixed offset from the panel bottom.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime

import ui_kit
import ui_tokens
import usage_stats
from local_usage_sources import CSV_STALE_DAYS, csv_note, format_cost, spend_overview, terminal_note
from localization import tr

PAD_X = 16
HEADLINE_H = 70
TREND_TOP_GAP = 6
TREND_H = 28
SOURCE_ROW_H = 18
GROUP_GAP = 10
LINE_H = 17
NOTICE_H = 32
BUTTON_H = 24
BOTTOM_PAD = 12


@dataclass(frozen=True)
class Line:
    caption: str
    amount: str = ""


@dataclass(frozen=True)
class Spend:
    """What the "today's spend" block shows; ``None`` when it has nothing useful."""
    lines: tuple[Line, ...]
    grok: tuple[Line, ...]
    csv_hint: str
    # The CSV is missing or more than a week old: the hint uses the warning colour.
    csv_due: bool = False


def grok_present(view, *, capture: bool) -> bool:
    """True when Grok Build, its former Cursor desktop source or a Cursor CSV is in use here."""
    if view is None:
        return False
    terminal, missing, desktop = view.today_spend
    _ticks, csv_priced, csv_unpriced = view.cursor_summary
    return bool(view.grok_seen or capture or terminal is not None or missing or desktop or csv_priced or csv_unpriced
                or any(source == "grok_build" for source, _values in view.sources))


def spend(view, *, today: bool, capture: bool, estimate: bool, language: str) -> Spend | None:
    """Lines for the spend block, or ``None`` when every line would say "no amount".

    Claude Code and Codex only have amounts when API estimates are on;
    Grok Build rows appear only for people who use Grok Build or Cursor.
    """
    if view is None or not view.has_data:
        return None
    grok = grok_present(view, capture=capture)
    if not (grok or estimate):
        return None
    terminal, missing, desktop = view.today_spend if today else (None, 0, 0)
    estimates = view.source_estimates if today and estimate else {}
    lines = tuple(
        Line(f"{ui_tokens.SOURCE_NAMES[source]} · {status}", format_cost(ticks, compact=True))
        for source, status, ticks in spend_overview(language, terminal, None, estimates, estimate_today=True)
        if grok or source != "grok_build"
    )
    csv_hint, csv_due = "", False
    details = ()
    if grok:
        csv_due = True
        if not view.csv_last_day:
            csv_hint = tr(language, "usage.csv_hint_missing", "CSV 未导入")
        else:
            age = (datetime.now().date() - date.fromisoformat(view.csv_last_day)).days
            csv_due = age > CSV_STALE_DAYS
            csv_hint = (tr(language, "usage.csv_hint_stale", "CSV 已 {days} 天未更新", days=age) if csv_due
                        else tr(language, "usage.csv_hint_fresh", "CSV 截至 {day}",
                                day=view.csv_last_day[5:].lstrip("0").replace("-0", "-")))
        terminal_label = tr(language, "usage.grok_terminal", "终端") + " · " + (
            tr(language, "usage.grok_spend_partial", "{count} 轮无金额", count=missing) if missing
            else terminal_note(language, view.grok_last_minute, view.grok_unrecorded, short=True)
            or tr(language, "usage.grok_history_in_report", "在报表查看历史"))
        # Grok Build desktop and Grok Bot keep no per-turn tokens on this PC;
        # the Cursor CSV export is their record. Older desktop-hook rows still show.
        csv_status, _stale = csv_note(language, view.csv_last_day, datetime.now().date(), short=True)
        csv_label = tr(language, "usage.grok_csv", "Cursor CSV") + " · " + csv_status
        details = (Line(terminal_label),)
        if desktop:
            details += (Line(tr(language, "usage.grok_desktop", "桌面（原 Cursor）") + " · "
                             + tr(language, "usage.grok_desktop_turns", "{count} 轮，仅 Token", count=desktop)),)
        details += (Line(csv_label),)
    return Spend(lines, details, csv_hint, csv_due)


@dataclass(frozen=True)
class Plan:
    parts: tuple[tuple[str, int, int], ...]
    height: int

    def top(self, name: str) -> int | None:
        return next((top for part, top, _h in self.parts if part == name), None)


def plan(view, *, spend_block: Spend | None, grok_open: bool, compact: bool, notice: bool) -> Plan:
    parts = []
    y = 8

    def add(name: str, height: int, gap: int = 0) -> None:
        nonlocal y
        y += gap
        parts.append((name, y, height))
        y += height

    if view is None or not view.has_data:
        add("empty", 44)
    else:
        add("headline", HEADLINE_H)
        if not compact:
            add("trend", TREND_H, TREND_TOP_GAP)
            if view.sources:
                add("sources", SOURCE_ROW_H * math.ceil(len(view.sources) / 2), 6)
        if spend_block is not None:
            add("spend", ui_tokens.CLICK_SIZE, GROUP_GAP)
            add("spend_lines", LINE_H * len(spend_block.lines), 4)
            if grok_open and spend_block.grok:
                add("grok_lines", LINE_H * len(spend_block.grok), 8)
    if notice and view is not None and view.has_data:
        add("notice", NOTICE_H, GROUP_GAP)
    add("footer", BUTTON_H, GROUP_GAP + 4)
    return Plan(tuple(parts), y + BOTTOM_PAD)


def _fit(canvas, item, text: str, right: float, left: float) -> None:
    edge = canvas.bbox(item)[2]
    if edge <= right:
        return
    visible = max(1, int((right - left) * len(text) // max(1, edge - left)) - 1)
    canvas.itemconfigure(item, text=text[:visible].rstrip() + "…")
    while visible > 1 and canvas.bbox(item)[2] > right:
        visible -= 1
        canvas.itemconfigure(item, text=text[:visible].rstrip() + "…")


def _line(canvas, colors, fonts, left, right, y, line: Line) -> None:
    body, amount_font = fonts
    caption_right = right
    if line.amount:
        item = canvas.create_text(right, y, anchor="ne", text=line.amount, fill=colors["data_text"], font=amount_font)
        caption_right = canvas.bbox(item)[0] - 8
    item = canvas.create_text(left, y, anchor="nw", text=line.caption, fill=colors["text_muted"], font=body)
    _fit(canvas, item, line.caption, caption_right, left)


def draw(canvas, skin, bounds, view, layout: Plan, *, spend_block: Spend | None, grok_open: bool,
         language: str, notice: str, budget_limit, budget_level: int, muted: bool,
         busy: bool, disabled_report: bool, hover, pressed, focus):
    """Draw the panel and return hit boxes as ``(key, x0, y0, x1, y1)``."""
    x0, x1, top = bounds
    colors = skin.colors
    left, right = x0 + PAD_X, x1 - PAD_X
    body = skin.font("body")
    fonts = body, (skin.digits, -ui_tokens.TYPE_SIZE["body"])
    hits = []
    fmt = usage_stats.format_tokens
    at = {name: top + offset for name, offset, _h in layout.parts}

    if "empty" in at:
        ui_kit.empty_state(canvas, skin, left, at["empty"], right - left, notice)

    if "headline" in at:
        y = at["headline"]
        comparison = ""
        if view.yesterday_so_far:
            delta = round(100 * (view.today - view.yesterday_so_far) / view.yesterday_so_far)
            mark = f"↑ {delta}%" if delta > 0 else f"↓ {-delta}%" if delta < 0 else "0%"
            comparison = tr(language, "usage.comparison", "较昨日 {value}", value=mark)
        ui_kit.big_number(canvas, skin, left, right, y,
                          tr(language, "usage.today", "今日 token · 不含缓存读取"), fmt(view.today), comparison,
                          tone="data_text")
        if comparison:
            hits.append(("usage:comparison", right - 112, y + 12, right, y + 40))
        cache = tr(language, "usage.cache", "缓存读取 {count}", count=fmt(view.cache_read))
        canvas.create_text(left, y + 47, anchor="nw", text=cache, fill=colors["text_muted"], font=body)
        if budget_limit:
            tone = "danger" if budget_level == 100 else "warn" if budget_level == 80 else "text_muted"
            label = (tr(language, "usage.budget_level", "预算 {limit} · 已达 {level}%", limit=fmt(budget_limit), level=budget_level)
                     if budget_level else tr(language, "usage.budget_label", "预算 {limit}", limit=fmt(budget_limit)))
            canvas.create_text(right, y + 47, anchor="ne", text=label, fill=colors[tone], font=skin.font("small"))

    if "trend" in at:
        values = tuple(total for _day, total in view.days)
        hits.extend(ui_kit.sparkline(canvas, skin, left, right, at["trend"], TREND_H, values, hover))

    if "sources" in at:
        half = (right - left) // 2
        for index, (source, (input_count, write, _read, output)) in enumerate(view.sources):
            start = left + (index % 2) * half
            line = at["sources"] + SOURCE_ROW_H * (index // 2)
            name = canvas.create_text(start, line, anchor="nw", text=ui_tokens.SOURCE_NAMES[source],
                                      fill=colors["text_muted"], font=body)
            canvas.create_text(canvas.bbox(name)[2] + 6, line, anchor="nw", text=fmt(input_count + write + output),
                               fill=colors["data_text"], font=fonts[1])
            hits.append((f"usage:source:{source}", start, line - 2, start + half, line + SOURCE_ROW_H - 2))

    if "spend" in at:
        y = at["spend"]
        box = (left, y, right, y + ui_tokens.CLICK_SIZE)
        title = tr(language, "usage.spend_today", "今日花费")
        if spend_block.grok:
            key = "usage:grok_details"
            ui_kit.panel_disclosure(canvas, skin, box, title, expanded=grok_open,
                                    hovered=hover == key, pressed=pressed == key, focus=focus == key)
            hits.append((key, *box))
        else:
            canvas.create_line(left, y, right, y, fill=colors["track"])
            canvas.create_text(left + 4, y + ui_tokens.CLICK_SIZE / 2, anchor="w", text=title,
                               fill=colors["text"], font=body)
        if spend_block.csv_hint:
            canvas.create_text(right, y + ui_tokens.CLICK_SIZE / 2, anchor="e", text=spend_block.csv_hint,
                               fill=colors["warn" if spend_block.csv_due else "text_muted"], font=skin.font("small"))
        for index, line in enumerate(spend_block.lines):
            _line(canvas, colors, fonts, left, right, at["spend_lines"] + LINE_H * index, line)

    if "grok_lines" in at:
        y = at["grok_lines"]
        canvas.create_line(left, y - 4, right, y - 4, fill=colors["track"])
        for index, line in enumerate(spend_block.grok):
            _line(canvas, colors, fonts, left, right, y + LINE_H * index, line)

    if "notice" in at:
        canvas.create_text(left, at["notice"], anchor="nw", text=notice, width=right - left,
                           fill=colors["text_muted"], font=skin.font("small"))

    y = at["footer"]
    if budget_limit:
        box = (left, y, left + 116, y + BUTTON_H)
        key = "usage:budget_mute"
        label = (tr(language, "usage.budget_unmute", "取消今日静音") if muted
                 else tr(language, "usage.budget_mute", "今日静音"))
        ui_kit.panel_button(canvas, skin, box, label, hover == key, pressed == key, focus == key)
        hits.append((key, *box))
    box = (right - 116, y, right, y + BUTTON_H)
    key = "usage:report"
    label = (tr(language, "usage.report_preparing", "正在生成报表…") if busy
             else tr(language, "usage.report", "打开报表 ›"))
    ui_kit.panel_button(canvas, skin, box, label, hover == key, pressed == key, focus == key,
                        disabled=busy or disabled_report)
    hits.append((key, *box))
    return hits
