"""Build the public CRT Crab demo from the shipped atlas and synthetic quota values."""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / "skins" / "crt-crab"
OUT = ROOT / "docs" / "preview.gif"
ROWS = (
    ("SuperGrok", 72, None),
    ("Grok Bot", 61, None),
    ("Cursor models", 48, None),
    ("Other Cursor models", 84, None),
    ("Codex", 67, 81),
    ("Claude Code", 90, 76),
)
BG = "#E2EBE7"
TEXT = "#273F36"
WIDTH, HEIGHT = 410, 452


def font(size: int):
    try:
        return ImageFont.truetype("segoeui.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def panel(theme: dict) -> Image.Image:
    card = Image.new("RGBA", (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(card)
    draw.rounded_rectangle((23, 23, 391, 274), radius=20, fill=theme["bubbleShadow"])
    draw.rounded_rectangle(
        (19, 19, 387, 270), radius=20, fill=theme["bubbleFill"],
        outline=theme["bubbleOutline"], width=2,
    )
    draw.text((36, 34), "Quota", fill=TEXT, font=font(16))
    draw.text((370, 35), "Sample data", fill=TEXT, font=font(13), anchor="ra")
    for index, (name, remaining, weekly) in enumerate(ROWS):
        top = 64 + index * 32
        draw.text((36, top), name, fill=TEXT, font=font(14))
        value = f"{remaining}%" if weekly is None else f"{remaining}% (5h)  /  {weekly}% (7d)"
        draw.text((370, top), value, fill=TEXT, font=font(14), anchor="ra")
        y = top + 19
        draw.rounded_rectangle((36, y, 370, y + 6), 3, fill=theme["barTrack"])
        color = theme["barMid"] if remaining < 50 else theme["barOk"]
        end = 36 + round(334 * remaining / 100)
        if weekly is None:
            draw.rounded_rectangle((36, y, end, y + 6), 3, fill=color)
        else:
            draw.rectangle((36, y, end, y + 2), fill=color)
            draw.rectangle((36, y + 4, 36 + round(334 * weekly / 100), y + 6), fill=theme["barLayerDark"])
    return card


def main() -> None:
    spec = json.loads((SKIN / "pet.json").read_text(encoding="utf-8"))
    atlas = spec["atlas"]
    cell_w, cell_h = atlas["cellWidth"], atlas["cellHeight"]
    with Image.open(SKIN / spec["spritesheetPath"]) as source:
        sheet = source.convert("RGBA")
    card = panel(spec["theme"])
    frames, delays = [], []

    def sequence(name: str, columns: list[int], expanded: bool, delay: int | None = None) -> None:
        anim = spec["animations"][name]
        y = anim["row"] * cell_h
        for index in columns:
            x = index * cell_w
            sprite = sheet.crop((x, y, x + cell_w, y + cell_h))
            frame = Image.new("RGBA", (WIDTH, HEIGHT), BG)
            if expanded:
                frame.alpha_composite(card)
            frame.alpha_composite(sprite, ((WIDTH - cell_w) // 2, HEIGHT - cell_h + 6))
            frames.append(frame.convert("P", palette=Image.Palette.ADAPTIVE, colors=192, dither=Image.Dither.NONE))
            delays.append(delay if delay is not None else anim["ms"])

    sequence("review", [0], True, 3600)
    sequence("idle", [0, 2, 3, 4, 5], False, 340)
    sequence("jumping", list(range(spec["animations"]["jumping"]["frames"])), True)
    frames[0].save(OUT, save_all=True, append_images=frames[1:], duration=delays, loop=0, optimize=True, disposal=2)
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
