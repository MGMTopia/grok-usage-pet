"""Build the public CRT Crab demo from the shipped atlas and synthetic quota values."""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / "skins" / "crt-crab"
OUT = ROOT / "docs" / "preview.gif"
ROWS = (
    ("Codex", 67, 81),
    ("Claude Code", 90, 76),
)
BG = "#E2EBE7"
TEXT = "#273F36"
WIDTH, HEIGHT = 410, 329
SPRITE_GAP = 12


def font(size: int):
    try:
        return ImageFont.truetype("segoeui.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def panel(theme: dict) -> Image.Image:
    card = Image.new("RGBA", (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(card)
    first_row, row_height = 57, 31
    bottom = first_row + len(ROWS) * row_height + 9
    draw.rounded_rectangle((23, 19, 391, bottom + 4), radius=20, fill=theme["bubbleShadow"])
    draw.rounded_rectangle(
        (19, 15, 387, bottom), radius=20, fill=theme["bubbleFill"],
        outline=theme["bubbleOutline"], width=2,
    )
    draw.text((36, 28), "Quota", fill=TEXT, font=font(16))
    draw.text((370, 30), "Sample data", fill=TEXT, font=font(13), anchor="ra")
    # All sample values are above 50%. The UI darkens the weekly fill by 18%.
    primary_fill = theme["barOk"]
    weekly_fill = tuple(int(channel * 0.82) for channel in ImageColor.getrgb(primary_fill))
    for index, (name, remaining, weekly) in enumerate(ROWS):
        top = first_row + index * row_height
        draw.text((36, top), name, fill=TEXT, font=font(14))
        value = f"{remaining}% (5h)  /  {weekly}% (7d)"
        draw.text((370, top), value, fill=TEXT, font=font(14), anchor="ra")
        y = top + 19
        draw.rounded_rectangle((36, y, 370, y + 6), 3, fill=theme["barTrack"])
        layers = ((remaining, primary_fill), (weekly, weekly_fill))
        for pct, fill in sorted(layers, key=lambda layer: -layer[0]):
            end = 36 + round(334 * pct / 100)
            draw.rounded_rectangle((36, y, end, y + 6), 3, fill=fill)
    return card


def main() -> None:
    spec = json.loads((SKIN / "pet.json").read_text(encoding="utf-8"))
    atlas = spec["atlas"]
    cell_w, cell_h = atlas["cellWidth"], atlas["cellHeight"]
    with Image.open(SKIN / spec["spritesheetPath"]) as source:
        sheet = source.convert("RGBA")
    card = panel(spec["theme"])
    frames, delays = [], []
    sprite_x, sprite_y = (WIDTH - cell_w) // 2, HEIGHT - cell_h + 6
    card_bottom = card.getbbox()[3]

    def sequence(name: str, columns: list[int], expanded: bool, delay: int | None = None) -> None:
        anim = spec["animations"][name]
        y = anim["row"] * cell_h
        for index in columns:
            x = index * cell_w
            sprite = sheet.crop((x, y, x + cell_w, y + cell_h))
            frame = Image.new("RGBA", (WIDTH, HEIGHT), BG)
            if expanded:
                if sprite_y + sprite.getbbox()[1] < card_bottom + SPRITE_GAP:
                    raise ValueError(f"The quota panel is too close to {name} frame {index}")
                frame.alpha_composite(card)
            frame.alpha_composite(sprite, (sprite_x, sprite_y))
            frames.append(frame.convert("RGB"))
            delays.append(delay if delay is not None else anim["ms"])

    sequence("review", [0], True, 3600)
    sequence("idle", [0, 2, 3, 4, 5], False, 340)
    sequence("jumping", list(range(spec["animations"]["jumping"]["frames"])), True)
    # A shared palette keeps GIF delta frames using the same color indices.
    contact_sheet = Image.new("RGB", (WIDTH, HEIGHT * len(frames)))
    for index, frame in enumerate(frames):
        contact_sheet.paste(frame, (0, HEIGHT * index))
    palette = contact_sheet.quantize(colors=256)
    gif_frames = [frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in frames]
    gif_frames[0].save(
        OUT, save_all=True, append_images=gif_frames[1:], duration=delays,
        loop=0, optimize=False, disposal=2,
    )
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
