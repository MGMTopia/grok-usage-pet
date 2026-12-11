"""Render the token usage panel with the shared canvas design language.

The layout is computed by ``plan`` without a canvas, so the window height and
the drawing always agree. Every block is stacked from the top; nothing is
placed at a fixed offset from the panel bottom.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import ui_kit
import ui_tokens
import usage_stats
from local_usage_sources import format_cost
from localization import tr

PAD_X = 16
HEADLINE_H = 70
TREND_TOP_GAP = 6
TREND_H = 28
SOURCE_ROW_H = 18
GROUP_GAP = 10
BUTTON_H = 24
LINE_H = 19
NOTICE_H = 32
BOTTOM_PAD = 12


@dataclass(frozen=True)
class GrokLine:
    caption: str
    amount: str = ""


def grok_lines(view, *, capture: bool, language: str) -> tuple[GrokLine, ...]:
    """Detail lines for the Grok Build group, or ``()`` when it has nothing to show.

    The group covers Grok Build's terminal history, Cursor desktop turns
    recorded by the optional hook, and an imported Cursor usage CSV. Users
    who never used any of them do not see the group at all.
    """
    if view is None:
        return ()
    terminal, missing, desktop = view.spend
    has_tokens = any(source == "grok_build" for source, _values in view.sources)
    if not (terminal is not None or missing or desktop or capture or view.cursor_imported or has_tokens):
        return ()
    lines = []
    if terminal is not None or missing:
        caption = tr(language, "usage.grok_terminal", "终端")
        if missing:
            caption += " · " + tr(language, "usage.grok_spend_partial", "{count} 轮缺金额", count=missing)
        lines.append(GrokLine(caption, format_cost(terminal, compact=True)))
    if desktop:
        lines.append(GrokLine(tr(language, "usage.grok_desktop_turns", "Cursor 桌面 · {count} 轮，无金额", count=desktop)))
    elif capture:
        lines.append(GrokLine(tr(language, "usage.grok_desktop_wait", "Cursor 桌面 · 还没有记录")))
    if view.cursor_imported:
        if view.cursor_cost is None:
            lines.append(GrokLine(tr(language, "usage.grok_csv_empty", "Cursor CSV · 文件中没有金额")))
        else:
            lines.append(GrokLine(tr(language, "usage.grok_csv", "Cursor CSV"), format_cost(view.cursor_cost, compact=True)))
    if terminal is not None and view.cursor_cost is not None:
        lines.append(GrokLine(tr(language, "usage.grok_spend_separate", "终端和 CSV 可能含同一笔，未合计")))
    if not lines:
        lines.append(GrokLine(tr(language, "usage.grok_no_spend", "还没有金额记录")))
    return tuple(lines)


def grok_summary(view, language: str) -> str:
    """One amount shown beside the collapsed Grok Build button, when unambiguous."""
    terminal, _missing, _desktop = view.spend
    if terminal is not None and view.cursor_cost is None:
        return f"{tr(language, 'usage.grok_terminal', '终端')} · {format_cost(terminal, compact=True)}"
    if view.cursor_cost is not None and terminal is None:
        return f"CSV · {format_cost(view.cursor_cost, compact=True)}"
    return ""


@dataclass(frozen=True)
class Plan:
    parts: tuple[tuple[str, int, int], ...]
    height: int

    def top(self, name: str) -> int | None:
        return next((top for part, top, _h in self.parts if part == name), None)


def plan(view, *, grok: tuple[GrokLine, ...], grok_open: bool, compact: bool,
         estimate: bool, notice: bool) -> Plan:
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
        if grok:
            add("grok", BUTTON_H, GROUP_GAP)
            if grok_open:
                add("grok_lines", LINE_H * len(grok), 6)
        if estimate:
            add("estimate", LINE_H, GROUP_GAP)
    if notice and view is not None and view.has_data:
        add("notice", NOTICE_H, GROUP_GAP)
    add("footer", BUTTON_H, GROUP_GAP + 4)
    return Plan(tuple(parts), y + BOTTOM_PAD)


def _fit(canvas, item, text: str, right: int, left: int) -> None:
    edge = canvas.bbox(item)[2]
    if edge <= right:
        return
    visible = max(1, (right - left) * len(text) // max(1, edge - left) - 1)
    canvas.itemconfigure(item, text=text[:visible].rstrip() + "…")
    while visible > 1 and canvas.bbox(item)[2] > right:
        visible -= 1
        canvas.itemconfigure(item, text=text[:visible].rstrip() + "…")


def draw(canvas, skin, bounds, view, layout: Plan, *, grok: tuple[GrokLine, ...], grok_open: bool,
         language: str, notice: str, budget_limit, budget_level: int, muted: bool, estimate_line,
         busy: bool, disabled_report: bool, hover, pressed, focus):
    """Draw the panel and return hit boxes as ``(key, x0, y0, x1, y1)``."""
    x0, x1, top = bounds
    colors = skin.colors
    left, right = x0 + PAD_X, x1 - PAD_X
    body = skin.font("body")
    amount_font = (skin.digits, -ui_tokens.TYPE_SIZE["body"])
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
                               fill=colors["data_text"], font=amount_font)
            hits.append((f"usage:source:{source}", start, line - 2, start + half, line + SOURCE_ROW_H - 2))

    if "grok" in at:
        y = at["grok"]
        box = (left, y, left + 120, y + BUTTON_H)
        key = "usage:grok_details"
        ui_kit.panel_button(canvas, skin, box, f"Grok Build {'▾' if grok_open else '▸'}",
                            hover == key, pressed == key, focus == key)
        hits.append((key, *box))
        summary = "" if grok_open else grok_summary(view, language)
        if summary:
            item = canvas.create_text(right, y + BUTTON_H / 2, anchor="e", text=summary,
                                      fill=colors["data_text"], font=amount_font)
            if canvas.bbox(item)[0] < box[2] + 8:
                canvas.delete(item)

    if "grok_lines" in at:
        for index, line in enumerate(grok):
            y = at["grok_lines"] + LINE_H * index
            caption_right = right
            if line.amount:
                item = canvas.create_text(right, y, anchor="ne", text=line.amount,
                                          fill=colors["data_text"], font=amount_font)
                caption_right = canvas.bbox(item)[0] - 8
            item = canvas.create_text(left, y, anchor="nw", text=line.caption, fill=colors["text_muted"], font=body)
            _fit(canvas, item, line.caption, caption_right, left)

    if "estimate" in at:
        caption, amount = estimate_line
        y = at["estimate"]
        item = canvas.create_text(right, y, anchor="ne", text=amount, fill=colors["data_text"], font=amount_font)
        label = canvas.create_text(left, y, anchor="nw", text=caption, fill=colors["text_muted"], font=body)
        _fit(canvas, label, caption, canvas.bbox(item)[0] - 8, left)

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
