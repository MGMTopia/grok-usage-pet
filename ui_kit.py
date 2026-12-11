"""Themed controls for the desktop panels and settings."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ui_tokens import CLICK_SIZE, SPACE, TOOLTIP_MS


def settings_button(parent, skin, text, command, *, primary=False, danger=False, **options):
    colors = skin.colors
    fill = colors["accent_fill"] if primary else colors["surface_inner"]
    ink = colors["accent_text"] if primary else colors["danger_inner"] if danger else colors["text_inner"]
    edge = colors["danger_inner"] if danger else colors["outline"]
    button = tk.Button(
        parent, text=text, command=command, bg=fill, fg=ink,
        activebackground=fill if primary else colors["surface"],
        activeforeground=ink if primary else colors["danger"] if danger else colors["text"], disabledforeground=colors["text_muted_inner"],
        font=skin.font("body"), cursor="hand2", relief="flat", bd=0,
        highlightthickness=2, highlightbackground=edge, highlightcolor=colors["text_strong_inner"],
        padx=SPACE[2], pady=SPACE[1], takefocus=True, **options,
    )
    def invoke(_event):
        button.invoke()
        return "break"

    button.bind("<Return>", invoke)
    return button


def settings_select(parent, skin, value, choices, command):
    colors = skin.colors
    style = ttk.Style(parent)
    name = "PetSettings.TCombobox"
    if "PetSettings.field" not in style.element_names():
        style.element_create("PetSettings.field", "from", "clam", "Combobox.field")
        style.element_create("PetSettings.arrow", "from", "clam", "Combobox.downarrow")
        style.layout(name, [("PetSettings.field", {"sticky": "nsew", "children": [
            ("PetSettings.arrow", {"side": "right", "sticky": "ns"}),
            ("Combobox.padding", {"sticky": "nsew", "children": [
                ("Combobox.textarea", {"sticky": "nsew"}),
            ]}),
        ]})])
    surface, text = colors["surface_inner"], colors["text_inner"]
    style.configure(name, padding=(8, 6), foreground=text, fieldbackground=surface, background=surface,
                    bordercolor=colors["outline"], lightcolor=surface, darkcolor=surface, arrowcolor=text,
                    selectbackground=colors["accent_fill"], selectforeground=colors["accent_text"])
    style.map(name, bordercolor=[("focus", colors["accent_inner"])],
              fieldbackground=[("readonly", surface)], foreground=[("readonly", text)],
              selectbackground=[("focus", colors["accent_fill"])], selectforeground=[("focus", colors["accent_text"])])
    values = [label for _, label in choices]
    control = ttk.Combobox(parent, values=values, style=name, font=skin.font("body"),
                           state="readonly", takefocus=True)
    control.current(next((index for index, (key, _) in enumerate(choices) if key == value), 0))

    def select(_event):
        index = control.current()
        if index >= 0:
            command(choices[index][0])

    def post(_event):
        control.event_generate("<Alt-KeyPress-Down>")
        return "break"

    control.bind("<<ComboboxSelected>>", select)
    control.bind("<Return>", post)
    control.bind("<space>", post)
    return control


def settings_switch(parent, skin, text, var, command, *, round_rect):
    colors = skin.colors
    bg = colors["surface_inner"]
    row = tk.Frame(parent, bg=bg, cursor="hand2")
    row.pack(fill="x", pady=SPACE[0])
    control = tk.Canvas(
        row, width=46, height=26, bg=bg, bd=0, takefocus=True, highlightthickness=2,
        highlightcolor=colors["accent_inner"], highlightbackground=bg,
    )
    control.pack(side="right", padx=(SPACE[1], 0))
    label = tk.Label(row, text=text, bg=bg, fg=colors["text_inner"], font=skin.font("body"),
                     anchor="w", justify="left", cursor="hand2")
    label.pack(side="left", fill="x", expand=True)
    row.bind("<Configure>", lambda event: label.configure(wraplength=max(1, event.width - 62)))

    def paint():
        control.delete("all")
        on = bool(var.get())
        fill = colors["accent_fill"] if on else colors["track"]
        knob = colors["accent_text"] if on else colors["text_muted_inner"]
        x = 33 if on else 13
        if skin.rounded:
            round_rect(control, 3, 4, 45, 24, 10, fill=fill, outline=colors["outline"])
            control.create_oval(x - 6, 8, x + 6, 20, fill=knob, outline="")
        else:
            control.create_rectangle(3, 4, 45, 24, fill=fill, outline=colors["outline"])
            control.create_rectangle(x - 6, 8, x + 6, 20, fill=knob, outline="")

    def toggle(_event):
        control.focus_set()
        var.set(not var.get())
        paint()
        command()
        return "break"

    for widget in (row, label, control):
        widget.bind("<ButtonRelease-1>", toggle)
    for key in ("<space>", "<Return>"):
        control.bind(key, toggle)
    paint()
    return paint

def scrollable(parent, win, skin, *, width, height, background=None):
    colors = skin.colors
    bg = background or colors["surface"]
    scroll_host = tk.Frame(parent, bg=bg)
    scroll_host.pack(fill="both", expand=True)
    viewport = tk.Canvas(scroll_host, bg=bg, highlightthickness=0, bd=0, takefocus=False,
                         width=width, height=height,
                         yscrollincrement=12)
    scrollbar = tk.Scrollbar(scroll_host, orient="vertical", command=viewport.yview,
                             takefocus=False, bg=colors["surface_inner"], troughcolor=colors["track"])
    viewport.pack(side="left", fill="both", expand=True)

    def update_scrollbar(first, last):
        scrollbar.set(first, last)
        needs_scroll = float(first) > 0 or float(last) < 1
        if needs_scroll and not scrollbar.winfo_manager():
            scrollbar.pack(side="right", fill="y", before=viewport, padx=(8, 0))
        elif not needs_scroll and scrollbar.winfo_manager():
            scrollbar.pack_forget()

    viewport.configure(yscrollcommand=update_scrollbar)
    pages_host = tk.Frame(viewport, bg=bg)
    position = viewport.create_window(0, 0, window=pages_host, anchor="nw")
    viewport.bind("<Configure>", lambda event=None: event and viewport.itemconfigure(position, width=event.width))
    page_size = None
    pending = None

    def update_region(event=None):
        nonlocal page_size
        if event is None:
            return
        size = event.width, event.height
        if size != page_size:
            page_size = size
            viewport.configure(scrollregion=viewport.bbox(position))
            schedule_reveal()

    pages_host.bind("<Configure>", update_region)

    def wheel(event=None):
        if event is not None and event.delta:
            steps = int(event.delta / 120) or (1 if event.delta > 0 else -1)
            viewport.yview_scroll(-3 * steps, "units")
            return "break"

    def reveal_focus():
        nonlocal pending
        pending = None
        widget = win.focus_get()
        if not str(widget).startswith(str(pages_host) + "."):
            return
        if widget.winfo_height() <= 1:
            return
        top = 0
        ancestor = widget
        while ancestor != pages_host:
            top += ancestor.winfo_y()
            ancestor = ancestor.master
        bottom = top + widget.winfo_height()
        scroll_top = viewport.canvasy(0)
        scroll_bottom = scroll_top + viewport.winfo_height()
        extent = max(1, pages_host.winfo_height())
        if top < scroll_top or bottom - top > viewport.winfo_height():
            viewport.yview_moveto(max(0, top - 12) / extent)
        elif bottom > scroll_bottom:
            viewport.yview_moveto((bottom - viewport.winfo_height() + 12) / extent)

    def schedule_reveal(_event=None):
        nonlocal pending
        if pending is None:
            pending = viewport.after_idle(reveal_focus)

    def cancel_reveal(_event=None):
        if pending is not None:
            viewport.after_cancel(pending)

    win.bind("<MouseWheel>", wheel)
    win.bind("<Button-4>", lambda _event=None: viewport.yview_scroll(-1, "units"))
    win.bind("<Button-5>", lambda _event=None: viewport.yview_scroll(1, "units"))
    win.bind("<Prior>", lambda _event=None: viewport.yview_scroll(-1, "pages"))
    win.bind("<Next>", lambda _event=None: viewport.yview_scroll(1, "pages"))
    win.bind("<FocusIn>", schedule_reveal, add="+")
    viewport.bind("<Destroy>", cancel_reveal)
    return viewport, pages_host


def bubble(canvas, skin, box, tail, round_rect):
    x0, y0, x1, y1 = box
    colors = skin.colors
    if skin.rounded:
        round_rect(canvas, x0 + 4, y0 + 4, x1 + 4, y1 + 4, skin.radius, fill=colors["shadow"], outline="")
        round_rect(canvas, *box, skin.radius, fill=colors["surface"], outline=colors["outline"], width=1)
    else:
        canvas.create_rectangle(*box, fill=colors["surface"], outline=colors["outline"], width=1)
    canvas.create_polygon(tail - 12, y1 - 4, tail + 12, y1 - 4, tail, y1 + 12,
                          fill=colors["surface"])
    canvas.create_line(tail - 12, y1, tail, y1 + 12, tail + 12, y1, fill=colors["outline"])


def _control(canvas, skin, box, label, *, selected=False, hovered=False, pressed=False, focus=False, disabled=False):
    colors = skin.colors
    ink = "accent_text" if selected else "text_muted_inner" if disabled else "text_inner"
    fill = "accent_fill" if selected else "surface_inner"
    outline = "accent_inner" if selected or hovered or pressed else fill
    canvas.create_rectangle(*box, fill=colors[fill], outline=colors[outline], width=2 if pressed else 1)
    x0, y0, x1, y1 = box
    if focus:
        ring = "accent_text" if selected else "text_strong_inner"
        canvas.create_rectangle(x0 + 3, y0 + 3, x1 - 3, y1 - 3, outline=colors[ring], width=2)
    canvas.create_text((x0 + x1) / 2, (y0 + y1) / 2 + int(pressed), text=label,
                       font=skin.font("body"), fill=colors[ink])


def tabs(canvas, skin, x0, x1, top, labels, active, hover, pressed, focus):
    left = x0 + SPACE[1]
    step = (x1 - x0 - 2 * SPACE[1]) / len(labels)
    hits = []
    for index, (panel, label) in enumerate(labels):
        key = f"tab:{panel}"
        start = round(left + index * step)
        end = round(left + (index + 1) * step)
        box = (start, top + SPACE[0], end - SPACE[0], top + SPACE[0] + CLICK_SIZE)
        _control(canvas, skin, box, label, selected=panel == active, hovered=key == hover,
                 pressed=key == pressed, focus=key == focus)
        hits.append((key, *box))
    return hits


def big_number(canvas, skin, x, right, y, caption, value, comparison, *, tone="text_strong"):
    colors = skin.colors
    canvas.create_text(x, y, anchor="nw", text=caption, font=skin.font("small"), fill=colors["text_muted"])
    canvas.create_text(x, y + SPACE[3], anchor="nw", text=value, font=skin.font("number"), fill=colors[tone])
    canvas.create_text(right, y + SPACE[3], anchor="ne", text=comparison, font=skin.font("body"), fill=colors["text"])


def sparkline(canvas, skin, x, right, y, height, values, hover):
    high = max(max(values, default=0), 1)
    step = (right - x) / len(values)
    for index, value in enumerate(values):
        key = f"usage:day:{index}"
        start = round(x + index * step)
        end = round(x + (index + 1) * step)
        color = "accent" if index == len(values) - 1 or key == hover else "text_muted"
        bar_height = max(2, round(height * value / high))
        canvas.create_rectangle(start + 4, y + height - bar_height, end - 4, y + height,
                                fill=skin.colors[color], outline="")
        yield key, start, y, end, y + height


def panel_button(canvas, skin, box, label, hover, pressed, focus, *, selected=False, disabled=False):
    _control(canvas, skin, box, label, hovered=hover, pressed=pressed, focus=focus,
             selected=selected, disabled=disabled)


def panel_disclosure(canvas, skin, box, label, *, expanded, hovered, pressed, focus):
    x0, y0, x1, y1 = box
    colors = skin.colors
    canvas.create_line(x0, y0, x1, y0, fill=colors["track"])
    if focus:
        canvas.create_rectangle(x0, y0, x1, y1, outline=colors["accent"], width=2)
    marker = "▾" if expanded else "▸"
    canvas.create_text(x0 + 4, (y0 + y1) / 2 + int(pressed), anchor="w", text=f"{marker}  {label}",
                       fill=colors["accent"] if hovered or pressed else colors["text"], font=skin.font("body"))


def meter_bar(canvas, box, *, track, fills, rounded, round_rect, loading=None):
    x, y, width, height = box

    def strip(left, right, color):
        if rounded:
            round_rect(canvas, left, y, right, y + height, height / 2, fill=color, outline="")
        else:
            canvas.create_rectangle(left, y, right, y + height, fill=color, outline="")

    strip(x, x + width, track)
    for pct, color in fills:
        if pct > 0:
            strip(x, x + min(width, max(2, round(width * pct / 100))), color)
    if loading is not None:
        offset, length, shade, spinner, phase = loading
        strip(x + offset, x + offset + length, shade)
        cx, cy = x + width - 10, y + height / 2
        canvas.create_arc(cx - 5, cy - 5, cx + 5, cy + 5, start=phase, extent=270,
                          style=tk.ARC, outline=spinner, width=2)


def tooltip(canvas, skin, box, lines, fonts, line_height, *, rounded, round_rect):
    x, y, width, height = box
    colors = skin.colors
    if rounded:
        round_rect(canvas, x, y, x + width, y + height, 8, fill=colors["tip_surface"],
                   outline=colors["tip_outline"], width=1)
    else:
        canvas.create_rectangle(x, y, x + width, y + height, fill=colors["tip_surface"],
                                outline=colors["tip_outline"], width=1)
    line_y = y + 8
    for item in lines:
        if item is None:
            line_y += 6
            continue
        piece, title = item
        canvas.create_text(x + 10, line_y, text=piece, fill=colors["tip_text"],
                           font=fonts[int(title)], anchor="nw")
        line_y += line_height


def empty_state(canvas, skin, x, y, width, message):
    canvas.create_text(x, y, width=width, anchor="nw", text=message,
                       font=skin.font("body"), fill=skin.colors["text"])


def tooltip_ready(elapsed_seconds):
    return elapsed_seconds * 1000 >= TOOLTIP_MS
