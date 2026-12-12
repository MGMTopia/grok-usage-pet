"""Render a self-contained HTML snapshot of local token usage."""

from __future__ import annotations

import base64
import hashlib
import html
import json
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path

from cursor_spend import UsageEntry, summarize_spend
from local_usage_sources import CURSOR_EXPORT_URL, csv_note, format_cost, spend_overview, terminal_note, usage_group
from localization import normalize_language, tr
from snapshot_store import write_text_atomic
from token_ledger import UsageRow, usage_day
from ui_tokens import SOURCE_NAMES, Theme, css_variables
from usage_csv import project_labels, report_csv
from usage_pricing import combine_estimates, estimate_by_source, load_pricing

_STYLE = """
* { box-sizing: border-box }
:root { color-scheme: var(--color-scheme) }
body { margin: 0; font: 16px/1.5 var(--font-ui); color: var(--text-inner); background: var(--surface-inner) }
main { max-width: 1090px; margin: auto; padding: var(--space-5) }
header, section { background: var(--surface); color: var(--text); border: 1px solid var(--outline); border-radius: var(--radius);
  padding: var(--space-5); margin-bottom: var(--space-4); }
header { display: flex; align-items: center; gap: var(--space-4); box-shadow: 3px 4px var(--shadow) }
header img { width: 64px; height: 64px; object-fit: contain; image-rendering: pixelated }
h1, h2, p { margin: 0 0 var(--space-2) }
h1 { color: var(--text-strong); font-size: 1.65rem }
h2 { color: var(--text-strong); font-size: 1.125rem }
h3 { color: var(--text-strong); font-size: 1rem; margin: var(--space-4) 0 var(--space-2) }
p, small { color: var(--text-muted) }
details > summary { cursor: pointer; width: fit-content; padding: 4px 0 }
details table { margin-bottom: var(--space-4) }
#grok-source-details { margin-top: var(--space-2) }
.spend-sources { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); max-width: 36rem;
  gap: var(--space-1) var(--space-4); margin: var(--space-2) 0 }
.spend-sources dt { font-weight: 600 }
.spend-sources dd { margin: 0; color: var(--text-muted) }
.spend-daily :is(th, td):not(:first-child) { text-align: right }
#cursor-usage-history table :is(td, th):nth-child(4) { text-align: right; font-variant-numeric: tabular-nums }
#cursor-usage-history fieldset { margin-top: var(--space-3) }
#cursor-usage-history nav { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2) }
a { color: var(--accent) }
fieldset { border: 0; padding: 0; display: flex; gap: var(--space-4); flex-wrap: wrap; margin: 0 0 var(--space-4) }
label { display: inline-flex; gap: 6px; align-items: center; min-height: 24px }
select, button { font: inherit; background: var(--surface-inner); border: 1px solid var(--outline);
  color: var(--text-inner); border-radius: 8px; padding: 4px 8px }
button { cursor: pointer }
input { accent-color: var(--accent-inner) }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px }
.totals { display: grid; grid-template-columns: repeat(auto-fit, minmax(12em, 1fr)); gap: var(--space-3); white-space: nowrap }
.metric { padding: var(--space-3); background: var(--surface-inner); border-radius: 8px; color: var(--text-inner) }
.metric strong { display: block; font: 700 1.375rem var(--font-digits); color: var(--data-text-inner); margin: 4px 0 }
.cost-value { color: var(--data-text); font-family: var(--font-digits); font-variant-numeric: tabular-nums }
.metric small { color: var(--text-muted-inner) }
.split { display: grid; gap: var(--space-4); grid-template-columns: repeat(auto-fit, minmax(min(100%, 20em), 1fr)) }
.plot { overflow-x: auto }
svg { display: block; width: 100%; min-width: 560px; height: auto; color: var(--text-muted) }
.legend { display: flex; flex-wrap: wrap; gap: var(--space-3); font-size: .875rem; margin-top: var(--space-2) }
.swatch { display: inline-block; width: .8em; height: .8em; margin-inline-end: 5px; border-radius: 2px }
table { width: 100%; border-collapse: collapse; text-align: left; overflow-wrap: anywhere }
th, td { padding: 6px 0; border-bottom: 1px solid var(--track) }
td:last-child, th:last-child { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; padding-left: 12px }
@media (max-width: 560px) { main { padding: 12px } header, section { padding: 16px } }
"""

_SCRIPT = r"""
"use strict";
const data = JSON.parse(document.getElementById("data").textContent);
const byId = id => document.getElementById(id);
const number = new Intl.NumberFormat(document.documentElement.lang);
const svgNS = "http://www.w3.org/2000/svg";
const color = key => "var(--" + key.replaceAll("_", "-") + ")";
const make = (tag, text) => {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  return element;
};
const graphic = (tag, attrs, title) => {
  const element = document.createElementNS(svgNS, tag);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
  if (title) {
    const label = document.createElementNS(svgNS, "title");
    label.textContent = title;
    element.append(label);
  }
  return element;
};
const sum = row => row[5] + row[6] + row[8];
function dateFromToday(days) {
  const date = new Date(data.today + "T12:00:00Z");
  date.setUTCDate(date.getUTCDate() - days);
  return date.toISOString().slice(0, 10);
}
function add(mapping, key, count) {
  mapping.set(key, (mapping.get(key) || 0) + count);
}
function drawTable(id, items, shares = false) {
  const body = byId(id);
  body.replaceChildren();
  const total = items.reduce((sum, entry) => sum + entry[1], 0);
  for (const [name, count] of items.sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, 10)) {
    const tr = make("tr");
    tr.append(make("td", name), make("td", number.format(count)));
    if (shares) tr.append(make("td", total ? (100 * count / total).toFixed(1) + "%" : "—"));
    body.append(tr);
  }
  if (!body.children.length) {
    const cell = make("td", data.labels.empty);
    cell.colSpan = shares ? 3 : 2;
    const tr = make("tr");
    tr.append(cell);
    body.append(tr);
  }
}
function drawTrend(days, rows) {
  const groupSource = byId("by-source").checked;
  const includeCache = byId("show-cache").checked;
  const keys = groupSource ? data.sources : ["input", "cache_write", "output"];
  const buckets = new Map(days.map(day => [day, {groups: keys.map(() => 0), cache: 0}]));
  for (const row of rows) {
    const bucket = buckets.get(row[0]);
    if (!bucket) continue;
    if (groupSource) {
      const index = keys.indexOf(row[2]);
      if (index >= 0) bucket.groups[index] += sum(row);
    } else {
      [5, 6, 8].forEach((field, i) => bucket.groups[i] += row[field]);
    }
    bucket.cache += row[7];
  }
  const chart = byId("trend");
  chart.replaceChildren();
  const high = [...buckets.values()].reduce((max, value) =>
    Math.max(max, value.groups.reduce((a, b) => a + b, 0)), 1);
  const highCache = [...buckets.values()].reduce((max, value) => Math.max(max, value.cache), 1);
  const left = 80, top = 24, bottom = 174, width = includeCache ? 525 : 590;
  const gap = width / days.length;
  for (let i = 0; i <= 4; i++) {
    const y = bottom - (bottom - top) * i / 4;
    chart.append(graphic("line", {x1: left, y1: y, x2: left + width, y2: y, stroke: color("track")}));
    const text = graphic("text", {x: left - 6, y: y + 4, "text-anchor": "end", fill: "currentColor", "font-size": 11});
    text.textContent = number.format(Math.round(high * i / 4));
    chart.append(text);
    if (includeCache) {
      const cacheTick = graphic("text", {x: left + width + 6, y: y + 4, fill: "currentColor", "font-size": 11});
      cacheTick.textContent = number.format(Math.round(highCache * i / 4));
      chart.append(cacheTick);
    }
  }
  const points = [];
  days.forEach((day, i) => {
    let base = bottom;
    const start = left + gap * i;
    const bucket = buckets.get(day);
    bucket.groups.forEach((value, layer) => {
      const height = (bottom - top) * value / high;
      base -= height;
      chart.append(graphic("rect", {x: start, y: base, width: Math.max(0.45, gap * .82),
        height, fill: color(keys[layer])}, day + " · " + data.labels[keys[layer]] + " " + number.format(value)));
    });
    if (includeCache) points.push([start + gap * .4, bottom - (bottom - top) * bucket.cache / highCache, day, bucket.cache]);
    if (i % Math.ceil(days.length / 6) === 0 || i === days.length - 1) {
      const tick = graphic("text", {x: start, y: bottom + 17, fill: "currentColor", "font-size": 11});
      tick.textContent = day.slice(5);
      chart.append(tick);
    }
  });
  if (points.length) {
    chart.append(graphic("polyline", {points: points.map(([x, y]) => x + "," + y).join(" "),
      fill: "none", stroke: color("text-muted"), "stroke-width": 2, "stroke-dasharray": "4 3"}));
    for (const [x, y, day, value] of points) {
      chart.append(graphic("circle", {cx: x, cy: y, r: 2, fill: color("text-muted")},
        day + " · " + data.labels.cache_read + " " + number.format(value)));
    }
  }
  const legend = byId("legend");
  legend.replaceChildren();
  for (const key of includeCache ? [...keys, "cache_read"] : keys) {
    const entry = make("span");
    const swatch = make("i");
    swatch.className = "swatch";
    swatch.style.backgroundColor = color(key === "cache_read" ? "text-muted" : key);
    entry.append(swatch, document.createTextNode(data.labels[key]));
    legend.append(entry);
  }
}
function drawHeatmap(days, rows) {
  const chart = byId("heatmap");
  const grid = new Map(days.map(day => [day, Array(24).fill(0)]));
  for (const row of rows) {
    if (grid.has(row[0])) grid.get(row[0])[row[1]] += sum(row);
  }
  const high = [...grid.values()].reduce((max, line) => Math.max(max, ...line), 1);
  chart.replaceChildren();
  chart.setAttribute("viewBox", "0 0 680 " + (25 + days.length * 12));
  for (let group = 0; group < 24; group += 3) {
    const label = graphic("text", {x: 67 + group * 25, y: 12, fill: "currentColor", "font-size": 11});
    label.textContent = String(group).padStart(2, "0") + ":00";
    chart.append(label);
  }
  days.forEach((day, index) => {
    const label = graphic("text", {x: 5, y: 30 + index * 12, fill: "currentColor", "font-size": 10});
    label.textContent = day.slice(5);
    chart.append(label);
    grid.get(day).forEach((count, hour) => {
      const title = day + " · " + String(hour).padStart(2, "0") + ":00 · " + number.format(count);
      chart.append(graphic("rect", {x: 67 + hour * 25, y: 21 + index * 12, width: 23, height: 10,
        fill: count ? color("accent") : color("track"), opacity: count ? .22 + .78 * Math.sqrt(count / high) : 1}, title));
    });
  });
}
function selectedStart() {
  const selected = byId("range").value;
  return selected === "all" ? data.earliest || data.today : dateFromToday(Number(selected) - 1);
}
function downloadCSV() {
  const start = selectedStart();
  const column = byId("hide").checked ? 2 : 1;
  const chunks = data.csv.blocks.filter(row => row[0] >= start && row[0] <= data.today)
    .map(row => row[column]);
  const url = URL.createObjectURL(new Blob(["\uFEFF", data.csv.header, ...chunks], {type: "text/csv;charset=utf-8"}));
  const link = make("a");
  link.href = url;
  link.download = "token-usage-" + data.today + ".csv";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function render() {
  const start = selectedStart();
  const rows = data.rows.filter(row => row[0] >= start && row[0] <= data.today);
  const models = new Map(), sources = new Map(), projects = new Map();
  for (const row of rows) {
    add(models, row[3] || data.labels.unknown, sum(row));
    add(sources, data.labels[row[2]], sum(row));
    const alias = data.labels.project + " " + row[4];
    const name = byId("hide").checked ? alias : data.projects[row[4] - 1] || data.labels.unknown;
    add(projects, row[4] ? name : data.labels.unknown, sum(row));
  }
  drawTable("models", [...models], true);
  drawTable("sources", [...sources], true);
  drawTable("projects", [...projects]);
  const dates = [];
  for (let day = new Date(start + "T12:00:00Z"); day.toISOString().slice(0, 10) <= data.today;
    day.setUTCDate(day.getUTCDate() + 1)) dates.push(day.toISOString().slice(0, 10));
  drawTrend(dates, rows);
  drawHeatmap(dates.slice(-30), rows);
}
function showCursorHistory() {
  if (!data.cursorHistory) return;
  const filter = byId("cursor-model"), from = byId("cursor-from"), to = byId("cursor-to");
  const previous = byId("cursor-previous"), next = byId("cursor-next"), pageSize = 25;
  let page = 0, matches = [];
  for (const name of [...new Set(data.cursorHistory.map(row => row[2]).filter(Boolean))].sort()) {
    const option = make("option", name);
    option.value = name;
    filter.append(option);
  }
  const paint = () => {
    const start = page * pageSize, pages = Math.max(1, Math.ceil(matches.length / pageSize));
    const fragment = document.createDocumentFragment();
    for (const [stamp, kind, model, tokens, cost] of matches.slice(start, start + pageSize)) {
      const row = make("tr");
      for (const value of [stamp, kind, model, tokens === null ? "—" : number.format(tokens), cost]) {
        row.append(make("td", value || "—"));
      }
      fragment.append(row);
    }
    if (!matches.length) {
      const row = make("tr"), cell = make("td", data.labels.empty);
      cell.colSpan = 5;
      row.append(cell);
      fragment.append(row);
    }
    byId("cursor-entries").replaceChildren(fragment);
    byId("cursor-page").textContent = `${number.format(page + 1)} / ${number.format(pages)}`;
    previous.disabled = page === 0;
    next.disabled = page + 1 === pages;
  };
  const applyFilters = () => {
    matches = data.cursorHistory.filter(([stamp, , model]) => {
      const day = stamp.slice(0, 10);
      return (!filter.value || filter.value === model) && (!from.value || day >= from.value) && (!to.value || day <= to.value);
    });
    const known = matches.filter(row => row[3] !== null);
    byId("cursor-filtered-count").textContent = number.format(matches.length);
    byId("cursor-filtered-tokens").textContent = known.length
      ? number.format(known.reduce((total, row) => total + BigInt(row[3]), 0n)) : "—";
    page = 0;
    paint();
  };
  for (const control of [filter, from, to]) control.addEventListener("change", applyFilters);
  previous.addEventListener("click", () => { page--; paint(); });
  next.addEventListener("click", () => { page++; paint(); });
  applyFilters();
}
for (const span of [1, 7, 30]) {
  const rows = data.rows.filter(row => row[0] >= dateFromToday(span - 1) && row[0] <= data.today);
  byId("total-" + span).textContent = number.format(rows.reduce((total, row) => total + sum(row), 0));
  byId("cache-" + span).textContent = number.format(rows.reduce((total, row) => total + row[7], 0));
}
for (const id of ["range", "by-source", "show-cache", "hide"]) byId(id).addEventListener("change", render);
byId("export-csv").addEventListener("click", downloadCSV);
render();
showCursorHistory();
"""


def report_data(rows: tuple[UsageRow, ...], day_start: int, hide_projects: bool,
                *, now: datetime | None = None, zone: tzinfo | None = None) -> dict:
    now = (now or datetime.now(UTC)).astimezone(zone)
    today = (now - timedelta(hours=day_start)).date().isoformat()
    projects = project_labels(rows)
    ids = {name: i for i, name in enumerate(projects, 1)}
    buckets = defaultdict(lambda: [0, 0, 0, 0])
    grok_cost = defaultdict(lambda: [0, 0, 0])
    for row in rows:
        local = datetime.fromtimestamp(row.minute * 60, UTC).astimezone(zone)
        day = (local - timedelta(hours=day_start)).date().isoformat()
        key = day, local.hour, usage_group(row.source), row.model, ids.get(row.project, 0)
        for i, count in enumerate((row.input, row.cache_write, row.cache_read, row.output)):
            buckets[key][i] += count
        if row.source == "grok_build":
            daily = grok_cost[day]
            if row.cost_ticks is None:
                daily[2] += 1
            else:
                daily[0] += row.cost_ticks
                daily[1] += 1
    return {
        "today": today, "earliest": min((key[0] for key in buckets), default=None),
        "rows": [(*key, *buckets[key]) for key in sorted(buckets)],
        "projects": [] if hide_projects else projects,
        "grok_cost": [(day, str(ticks), priced, missing)
                      for day, (ticks, priced, missing) in sorted(grok_cost.items())],
    }


def _picture(icon: Path | None) -> str:
    if icon is None:
        return ""
    try:
        with icon.open("rb") as file:
            content = file.read(512 * 1024 + 1)
    except OSError:
        return ""
    if not content.startswith(b"\x89PNG\r\n\x1a\n") or len(content) > 512 * 1024:
        return ""
    encoded = base64.b64encode(content).decode("ascii")
    return f'<img src="data:image/png;base64,{encoded}" alt="">'


def _report_amount(ticks: int | None, *, unit: bool = True) -> str:
    if ticks is None:
        return "—"
    exact = format_cost(ticks)
    display = "USD &lt;0.01" if 0 < ticks < 100_000_000 else format_cost(ticks, compact=True)
    if not unit:
        display = display.removeprefix("USD ")
    return f'<span title="{exact}">{display}</span>'


def write_report(path: Path, rows: tuple[UsageRow, ...], skin: Theme, language: str, day_start: int,
                 hide_projects: bool, *, icon: Path | None = None, scanning: bool = False,
                 cursor_capture: bool = False,
                 cursor_spend: tuple[tuple[str, tuple[int, int, int]], ...] = (),
                 cursor_entries: tuple[UsageEntry, ...] = (),
                 estimate: bool = False, status: dict | None = None) -> None:
    language = normalize_language(language)

    def label(key, zh, **values):
        return tr(language, f"report.{key}", zh, **values)

    def esc(key, zh, **values):
        return html.escape(label(key, zh, **values))

    def daily_table(records, body_id, date_heading):
        daily_rows = "".join(
            f'<tr><td>{html.escape(day)}</td><td class="cost-value">{_report_amount(ticks if priced else None, unit=False)}</td>'
            f'<td>{priced}</td><td>{missing}</td></tr>'
            for day, ticks, priced, missing in reversed(records)
        )
        return f'''<table class="spend-daily"><thead><tr><th scope="col">{date_heading}</th><th scope="col">USD</th>
<th scope="col">{esc("grok_cost_priced", "有金额")}</th><th scope="col">{esc("grok_cost_missing", "缺金额")}</th>
</tr></thead><tbody id="{body_id}">{daily_rows}</tbody></table>'''

    data = report_data(rows, day_start, hide_projects)
    cost_days = [(day, int(ticks), priced, missing)
                 for day, ticks, priced, missing in data.pop("grok_cost") if day <= data["today"]]
    priced_count = sum(priced for _, _, priced, _ in cost_days)
    missing_count = sum(missing for _, _, _, missing in cost_days)
    terminal_cost = sum(ticks for _, ticks, _, _ in cost_days) if priced_count else None
    terminal_status = (esc("grok_turn_counts", "{priced} 轮有金额 · {missing} 轮缺金额",
                           priced=priced_count, missing=missing_count) if cost_days else esc("grok_no_terminal", "暂无终端记录"))
    status = status or {}
    note = terminal_note(language, status.get("grok_last_minute"), status.get("grok_unrecorded", 0))
    if note:
        terminal_status += f" · {html.escape(note)}"

    desktop_rows = [row for row in rows if row.source == "cursor_ide"]
    desktop_turns = sum(row.calls for row in desktop_rows)
    desktop_status = ""
    if desktop_turns:
        desktop_status = tr(language, "usage.grok_desktop_turns", "{count} 轮，仅 Token", count=desktop_turns)
        total = sum(row.total for row in desktop_rows)
        cache_read = sum(row.cache_read for row in desktop_rows)
        desktop_status += f" · {total:,} Token · {label('cache_read', '缓存读取')} {cache_read:,}"

    cursor_cost = None
    csv_last_day = status.get("csv_last_day")
    csv_text, csv_due = csv_note(language, csv_last_day, date.today())
    export_link = (f'<a id="cursor-export-link" href="{CURSOR_EXPORT_URL}" target="_blank" rel="noopener noreferrer">'
                   f'{esc("cursor_export", "到 Cursor 官网导出")}</a>')
    cursor_status = html.escape(csv_text) if csv_last_day else esc("grok_csv_missing", "尚未导入")
    cursor_receipt = ""
    cursor_history = ""
    terminal_name = esc("grok_terminal", "终端")
    csv_name = esc("grok_csv", "Cursor CSV")
    daily_history = []
    if cost_days:
        daily_history.append(f'<h3>{terminal_name}</h3>{daily_table(cost_days, "grok-cost-days", esc("date", "日期"))}')
    if cursor_spend:
        csv_dates = [(day, ticks, priced, missing) for day, (ticks, priced, missing) in cursor_spend]
        cursor_cost, csv_priced, csv_unpriced = summarize_spend(cursor_spend)
        if csv_priced:
            cursor_status += " · " + esc("grok_turn_counts", "{priced} 轮有金额 · {missing} 轮缺金额",
                                         priced=f"{csv_priced:,}", missing=f"{csv_unpriced:,}")
        csv_amounts = (label("grok_turn_counts", "{priced} 轮有金额 · {missing} 轮缺金额", priced=f"{csv_priced:,}",
                             missing=f"{csv_unpriced:,}") if csv_priced else label("grok_csv_no_amount", "无美元金额"))
        cursor_receipt = f'''<p id="cursor-import-summary">{esc("grok_csv_receipt",
            "Cursor CSV · {total} 条 · {start} 至 {end}（UTC） · {amount}", total=f"{csv_priced + csv_unpriced:,}",
            start=cursor_spend[0][0], end=cursor_spend[-1][0], amount=csv_amounts)}</p>'''
        if not cursor_entries:
            cursor_history = f'<p>{esc("cursor_reimport", "此前导入只保存了金额摘要。重新导入原 CSV 可查看模型和 Token。")}</p>'
        daily_history.append(f'<h3>{csv_name}</h3>{daily_table(csv_dates, "cursor-cost-days", esc("date_utc", "日期（UTC）"))}')
    if csv_due:
        cursor_status += " · " + export_link
    csv_guide = (f'<p id="cursor-export-guide">{esc("cursor_export_guide", "Grok Build 桌面端和 Grok Bot 不在本机记录每轮 Token。在 Cursor 官网 Dashboard → Usage 选好日期范围，点 Export CSV，再在桌宠「设置 → 用量」导入。新文件会替换上次导入，不会重复计算。")} {export_link}</p>')
    spend_note = ""
    if priced_count and cursor_cost is not None:
        terminal_status = f'{_report_amount(terminal_cost)} · {terminal_status}'
        cursor_status = f'{_report_amount(cursor_cost)} · {cursor_status}'
        spend_note = f'<small id="grok-cost-overlap">{esc("grok_spend_separate", "终端与 CSV 可能重叠，金额按来源显示。")}</small>'
    daily_details = ""
    if daily_history:
        daily_details = (f'<details id="grok-daily-details"><summary>{esc("grok_daily", "按日查看")}</summary>'
                         f'{"".join(daily_history)}</details>')
    estimate_report = ""
    source_estimates = {}
    if estimate:
        price_date, _ = load_pricing()
        through_today = tuple(row for row in rows if usage_day(row.minute, day_start).isoformat() <= data["today"])
        source_estimates = estimate_by_source(through_today)
        total, unpriced = combine_estimates(source_estimates)
        unknown = label("unknown", "未知")
        models = html.escape(", ".join(model or unknown for model in unpriced))
        missing_prices = f'<p>{esc("estimate_unpriced", "无价格")} {models}</p>' if unpriced else ""
        stale = ""
        if (date.fromisoformat(data["today"]) - price_date).days > 180:
            stale = f'<p>{esc("estimate_stale", "价格表已超过 180 天，请以最新公开价格为准。")}</p>'
        estimate_report = f'''<section>
<h2>{esc("estimate_title", "历史 API 等价估算（非账单）")}</h2>
<p><strong id="est-cost-total" class="cost-value">{_report_amount(total)}</strong></p>
<p>{esc("estimate_scope", "以随程序发布的标准 API 基础单价计算，缓存写入采用短时单价。订阅实际费用以账单为准。")}</p>
<p>{esc("estimate_date", "价格表日期 {date}", date=price_date.isoformat())}</p>
{missing_prices}{stale}
</section>'''
    # Grok Build, its former Cursor desktop source and the legacy Cursor CSV
    # are optional; people who never used them see no Grok Build rows.
    grok_present = bool(cost_days or desktop_turns or cursor_capture or cursor_spend
                        or any(row.source == "grok_build" for row in rows))
    overview = [item for item in spend_overview(language, terminal_cost, cursor_cost, source_estimates, estimate_today=False)
                if grok_present or item[0] != "grok_build"]
    spend_rows = "".join(
        f'<tr><th scope="row">{SOURCE_NAMES[source]}</th><td>{html.escape(status)}</td>'
        f'<td class="cost-value">{_report_amount(ticks)}</td></tr>'
        for source, status, ticks in overview
    )
    if cursor_entries:
        known_tokens = [tokens for _, _, _, tokens, _, _ in cursor_entries if tokens is not None]
        csv_total = f"{sum(known_tokens):,}" if known_tokens else "—"
        cursor_receipt += f'<p><a href="#cursor-usage-history">{esc("cursor_history", "Cursor CSV 历史用量")}</a></p>'
        data["cursorHistory"] = [(stamp, kind, model, tokens, format_cost(ticks, compact=True) if ticks is not None else status)
                                 for stamp, kind, model, tokens, ticks, status in cursor_entries]
        cursor_history = f'''<section id="cursor-usage-history">
<h2>{esc("cursor_history", "Cursor CSV 历史用量")}</h2>
<p>{esc("cursor_token_total", "CSV Token 合计")} <strong class="cost-value" id="cursor-token-total">{csv_total}</strong>
 · {esc("cursor_token_rows", "{count} 条有 Token 数", count=f"{len(known_tokens):,}")}</p>
{"" if any(row.source in ("cursor_csv", "grok_bot") for row in rows) else f'<p id="cursor-reimport-split">{esc("cursor_reimport_split", "这份导入来自旧版本，只保存了合计。重新导入原 CSV 后才会计入趋势和排行。")}</p>'}
<p>{esc("cursor_history_scope", "合计采用导出文件的 Total Tokens，含缓存读取。重新导入后，各列会计入每日趋势和排行（grok-bot 模型归入 Grok Bot，其余归入 Grok Build），并替代同一时段的桌面采集，不重复统计。")}</p>
<details><summary>{esc("cursor_entries", "查看逐条记录")}</summary>
<fieldset>
<label>{esc("model", "模型")} <select id="cursor-model"><option value="">{esc("all_models", "所有模型")}</option></select></label>
<label>{esc("date_from", "起始日（UTC）")} <input id="cursor-from" type="date"></label>
<label>{esc("date_to", "结束日（UTC）")} <input id="cursor-to" type="date"></label>
</fieldset>
<p>{esc("cursor_matches", "符合条件的记录")} <span id="cursor-filtered-count"></span>
 · Token <span id="cursor-filtered-tokens"></span></p>
<table><thead><tr><th scope="col">{esc("date_utc", "日期（UTC）")}</th><th scope="col">{esc("cursor_kind", "类型")}</th>
<th scope="col">{esc("model", "模型")}</th><th scope="col">Token</th>
<th scope="col">{esc("cursor_cost", "金额")}</th></tr></thead><tbody id="cursor-entries"></tbody></table>
<nav aria-label="{esc("cursor_pages", "CSV 记录分页")}">
<button type="button" id="cursor-previous">{esc("previous_page", "上一页")}</button>
<span id="cursor-page" aria-live="polite"></span>
<button type="button" id="cursor-next">{esc("next_page", "下一页")}</button>
</nav>
</details>
</section>'''
    data["labels"] = {
        "input": label("input", "未命中输入"), "cache_write": label("cache_write", "缓存写入"),
        "cache_read": label("cache_read", "缓存读取"), "output": label("output", "输出"),
        **SOURCE_NAMES,
        "unknown": label("unknown", "未知"), "project": label("project", "项目"), "empty": label("empty", "所选范围暂无数据"),
    }
    data["csv"] = report_csv(rows, project_labels(rows), day_start, hide_projects, data["labels"]["project"],
                             estimate=estimate)
    present_sources = {row[2] for row in data["rows"]}
    data["sources"] = [source for source in SOURCE_NAMES if source in present_sources]
    data_json = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    script_hash = base64.b64encode(hashlib.sha256(_SCRIPT.encode()).digest()).decode()
    summary = "".join(
        f'<div class="metric">{esc(key, caption)}<strong id="total-{span}">0</strong>'
        f'<small>{esc("cache_read", "缓存读取")} <span id="cache-{span}">0</span></small></div>'
        for span, key, caption in ((1, "today", "今日"), (7, "week", "近 7 天"), (30, "month", "近 30 天"))
    )
    lists = "".join(
        f'<section><h2>{esc(key, caption)}</h2><table><thead><tr><th scope="col">{esc(name, header)}</th>'
        f'<th scope="col">Token</th>{f"<th scope=col>{esc('share', '占比')}</th>" if key != "projects" else ""}'
        f'</tr></thead><tbody id="{key}"></tbody></table></section>'
        for key, caption, name, header in (
            ("models", "模型排行", "model", "模型"), ("sources", "来源占比", "source", "来源"),
            ("projects", "项目排行", "project", "项目"),
        )
    )
    grok_details = f'''<details id="grok-source-details">
<summary>{esc("grok_details", "Grok Build 明细")}</summary>
<dl class="spend-sources">
<dt>{terminal_name}</dt><dd>{terminal_status}</dd>
{f'<dt>{html.escape(tr(language, "usage.grok_desktop", "桌面（原 Cursor）"))}</dt><dd>{html.escape(desktop_status)}</dd>' if desktop_status else ""}
<dt>{csv_name}</dt><dd>{cursor_status}</dd>
</dl>
{csv_guide}
{spend_note}
{daily_details}
</details>
''' if grok_present else ""
    spend_section = ""
    if grok_present or estimate:
        spend_section = f'''<section>
<h2>{html.escape(tr(language, "usage.spend_details", "花费与来源"))}</h2>
<table><thead><tr><th scope="col">{esc("source", "工具")}</th><th scope="col">{esc("spend_basis", "金额口径")}</th>
<th scope="col">USD</th></tr></thead><tbody id="spend-overview">{spend_rows}</tbody></table>
{cursor_receipt}
{grok_details}</section>
'''
    recent = data["earliest"] and (date.fromisoformat(data["today"]) - date.fromisoformat(data["earliest"])).days < 7
    week_selected, month_selected = (" selected", "") if recent else ("", " selected")
    title = esc("title", "Token 用量报表")
    partial = f'<p>{esc("scanning", "历史日志仍在扫描中。稍后重新打开报表可查看更新。")}</p>' if scanning else ""
    hidden = ' checked disabled' if hide_projects else ""
    content = f"""<!doctype html>
<html lang="{language}">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'sha256-{script_hash}'; base-uri 'none'; form-action 'none'">
<title>{title}</title>
<style>:root {{
{css_variables(skin)}
}}
{_STYLE}</style>
<main>
<header>{_picture(icon)}<div><h1>{title}</h1><p>{esc("scope", "主数字为未命中输入、缓存写入和输出之和。缓存读取单独显示。")}</p></div></header>
<section aria-label="{esc("overview", "用量概览")}">
<div class="totals">{summary}</div>
<p>{esc("earliest", "最早可用日期 {date} · 日界线 {hour}:00", date=data["earliest"] or "—", hour=day_start)}</p>{partial}
</section>
{spend_section}{cursor_history}
{estimate_report}
<section><h2>{esc("trend", "每日趋势")}</h2>
<fieldset>
<label>{esc("range", "范围")} <select id="range"><option value="7"{week_selected}>{esc("week", "近 7 天")}</option>
<option value="30"{month_selected}>{esc("month", "近 30 天")}</option><option value="90">{esc("quarter", "近 90 天")}</option>
<option value="all">{esc("all", "全部")}</option></select></label>
<label><input id="by-source" type="checkbox">{esc("by_source", "按工具分色")}</label>
<label><input id="show-cache" type="checkbox">{esc("show_cache", "显示缓存读取（右轴）")}</label>
<label><input id="hide" type="checkbox"{hidden}>{esc("hide", "隐藏项目名")}</label>
<button type="button" id="export-csv">{esc("export_csv", "导出 CSV")}</button>
</fieldset>
<div class="plot"><svg id="trend" viewBox="0 0 680 199" role="img" aria-label="{esc("trend", "每日趋势")}"></svg></div>
<div class="legend" id="legend"></div></section>
<div class="split">{lists}</div>
<section><h2>{esc("heatmap", "24 小时分布")}</h2>
<div class="plot"><svg id="heatmap" role="img" aria-label="{esc("heatmap", "24 小时分布")}"></svg></div></section>
</main>
<script id="data" type="application/json">{data_json}</script>
<script>{_SCRIPT}</script>
"""
    write_text_atomic(path, content)
