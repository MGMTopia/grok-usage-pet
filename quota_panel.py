"""Render quota rows using the shared canvas design language."""

from tkinter import font as tkfont

from pet_view_model import format_pool_pct


def draw(canvas, skin, bounds, rows, pools, *, row_height, hover, focus, meter):
    x0, x1, y = bounds
    colors = skin.colors
    left, right = x0 + 16, x1 - 16
    fonts = skin.font("body"), skin.font("small"), (skin.digits, -14, "bold")
    cache = getattr(canvas, "_quota_fonts", None)
    if cache is None or cache[0] != fonts:
        cache = canvas._quota_fonts = fonts, tuple(tkfont.Font(root=canvas, font=font) for font in fonts)
    body, small, amounts = cache[1]
    for index, key in enumerate(rows):
        pool = pools[key]
        top = y + index * row_height
        if focus == key:
            canvas.create_rectangle(left - 4, top + 2, right + 4, top + row_height - 3,
                                    outline=colors["accent"], width=2)
        label = pool["title"]
        tag = str(pool.get("tag") or "")
        value = format_pool_pct(pool)
        active = hover in (key, "both") or focus == key
        tag_x = left + body.measure(label) + 8
        if tag and tag_x + small.measure(tag) <= right - amounts.measure(value) - 8:
            canvas.create_text(tag_x, top + 15, text=tag, font=small, fill=colors["text_muted"], anchor="w")
        canvas.create_text(left, top + 15, text=label, font=body,
                           fill=colors["text_strong"] if active else colors["text"], anchor="w")
        canvas.create_text(right, top + 15, text=value, font=amounts, fill=colors["text_strong"], anchor="e")
        if pool.get("show_bar", True):
            meter(left, top + 25, right - left, 8, pool["remaining"], layers=pool.get("layers"))
        yield key, left - 4, top, right + 4, top + row_height - 1
