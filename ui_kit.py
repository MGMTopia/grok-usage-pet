"""Canvas components for the usage panel."""

from __future__ import annotations

from ui_tokens import CLICK_SIZE, SPACE, TOOLTIP_MS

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
    fill = "accent_inner" if selected else "surface_inner"
    outline = "text_strong_inner" if focus else "accent_inner" if hovered or pressed else "surface_inner"
    canvas.create_rectangle(*box, fill=colors[fill], outline=colors[outline], width=2 if focus or pressed else 1)
    x0, y0, x1, y1 = box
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


def panel_button(canvas, skin, box, label, hover, pressed, focus, *, disabled=False):
    _control(canvas, skin, box, label, hovered=hover, pressed=pressed, focus=focus, disabled=disabled)


def empty_state(canvas, skin, x, y, width, message):
    canvas.create_text(x, y, width=width, anchor="nw", text=message,
                       font=skin.font("body"), fill=skin.colors["text"])


def tooltip_ready(elapsed_seconds):
    return elapsed_seconds * 1000 >= TOOLTIP_MS
