"""Pack the CRT crab key poses and pixel animation into the app's atlas."""
from pathlib import Path
import argparse
import math

from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parent
CELL = (192, 208)
BASELINE = 181
COUNTS = (6, 8, 8, 4, 6, 8, 6, 6, 6, 8, 8)
POSES = ("idle", "right", "left", "wave", "jump", "alert", "wait", "work", "review")
MINT = "#7ADDA4"
AMBER = "#FFD16B"
# Sprite-local screen origins, measured once on the nine cropped key poses.
# The horizontal axis follows the slight CRT tilt; left-facing poses reverse it.
SCREEN_ORIGINS = {
    "idle": (77, 43, 1), "right": (76, 44, 1), "left": (66, 44, -1),
    "wave": (74, 42, 1), "jump": (77, 37, 1), "alert": (82, 43, 1),
    "wait": (76, 43, 1), "work": (76, 43, 1), "review": (76, 43, 1),
}
# The source marks include a fringe. These boxes enclose it and sit inside the
# glass. The two rows sampled above and below each box are unmarked glass.
SOURCE_MARKS = {
    "idle": (57, 47, 71, 54), "wave": (65, 26, 94, 53),
    "alert": (79, 25, 94, 54), "work": (74, 45, 82, 53),
    "review": (56, 45, 73, 53),
}
EYE_OPENINGS = (
    ((33, 48), (33, 48), (33, 47), (33, 47), (34, 46), (34, 45), (35, 44), (37, 42)),
    ((58, 73), (58, 73), (58, 73), (58, 73), (58, 72), (59, 71), (60, 70), (62, 69)),
)


def load_poses():
    source = Image.open(ROOT / "key-poses.png").convert("RGBA")
    result = {}
    for index, name in enumerate(POSES):
        row, col = divmod(index, 3)
        tile = source.crop((col * 512, row * 1024 // 3, (col + 1) * 512, (row + 1) * 1024 // 3))
        alpha = tile.getchannel("A").point(lambda value: 255 if value >= 128 else 0)
        tile.putalpha(alpha)
        tile = tile.crop(alpha.getbbox())
        sprite = tile.resize(tuple(round(side * .49) for side in tile.size), Image.Resampling.NEAREST)
        result[name] = clean_glass(sprite, name)
    result["left-rest"] = ImageOps.mirror(gaze(result["idle"], 2, 0))
    return result


def clean_glass(sprite, name):
    if name not in SOURCE_MARKS:
        return sprite
    left, top, right, bottom = SOURCE_MARKS[name]
    clean = sprite.copy()
    for x in range(left, right):
        upper = sprite.getpixel((x, top - 1))
        lower = sprite.getpixel((x, bottom))
        for y in range(top, bottom):
            blend = (y - top + 1) / (bottom - top + 1)
            clean.putpixel((x, y), tuple(round(a + (b - a) * blend) for a, b in zip(upper, lower)))
    return clean


def draw_display(sprite, name, mark):
    if not mark:
        return sprite
    result = sprite.copy()
    if name == "left-rest":
        idle_x, cy, _ = SCREEN_ORIGINS["idle"]
        cx, lean = sprite.width - 1 - idle_x, -1
    else:
        cx, cy, lean = SCREEN_ORIGINS[name]
    draw = ImageDraw.Draw(result)

    def block(x, y, w=2, h=2, color=MINT):
        draw.rectangle((cx + x, cy + y, cx + x + w - 1, cy + y + h - 1), fill=color)

    if mark in {"_", "thin", "left", "right"}:
        offset = {"left": -4, "right": 4}.get(mark, 0)
        for column in range(-7 + offset, 6 + offset):
            block(column, 5 + round(column * lean / 5), 1, 1 if mark == "thin" else 2)
    elif mark in {"1", "2", "3"}:
        for i in range(int(mark)):
            x = -9 + i * 8
            block(x, 5 + round((x + 1) * lean / 5), 3, 3)
    elif mark == "!":
        block(-1, -9, 3, 10, AMBER)
        block(-1, 4, 3, 3, AMBER)
    elif mark in {"z", "smile"}:
        glyph = ("11111", "00010", "00100", "01000", "11111") if mark == "z" else ("10001", "00000", "10001", "01110")
        for y, line in enumerate(glyph):
            for x, pixel in enumerate(line):
                if pixel == "1":
                    block(x * 2 - len(line), y * 2 - len(glyph))
    return result


def gaze(sprite, horizontal, vertical):
    """Clear both old pupils and repaint only the measured sclera scanlines."""
    output = sprite.copy()
    paint = ImageDraw.Draw(output)
    for center, opening in zip((40, 66), EYE_OPENINGS):
        pupil_x = center + horizontal
        pupil_y = 81 + vertical
        for y, (left, right) in enumerate(opening, start=78):
            shade = "#FFE2AD" if y < 80 else "#F6CE9B" if y < 84 else "#EFB88A"
            paint.line((left, y, right, y), fill=shade)
            if abs(y - pupil_y) <= 2:
                left_edge = max(left, pupil_x - 2)
                right_edge = min(right, pupil_x + 2)
                if left_edge <= right_edge:
                    paint.line((left_edge, y, right_edge, y), fill="#48231E")
                    if y == pupil_y - 1 and left_edge <= pupil_x - 1 <= right_edge:
                        paint.point((pupil_x - 1, y), fill="#FFF0C4")
    return output


def make_frame(poses, name, mark, dx=0, dy=0, angle=None):
    sprite = poses[name]
    if name == "idle":
        horizontal, vertical = (2, 0) if angle is None else (
            round(math.sin(angle) * 3), round(-math.cos(angle) * 2)
        )
        sprite = gaze(sprite, horizontal, vertical)
    sprite = draw_display(sprite, name, mark)
    frame = Image.new("RGBA", CELL)
    frame.alpha_composite(sprite, ((CELL[0] - sprite.width) // 2 + dx, BASELINE - sprite.height + dy))
    return frame


def paint_rows(poses):
    # Shared key poses, with timing set by repeats and motion by integer pixel offsets.
    keys = [
        [("idle", "_"), ("idle", "_"), ("idle", ""), ("wait", "z"), ("wait", ""), ("idle", "_")],
        [("idle", "_"), ("right", "left", -1), ("right", "_", 1, -2), ("right", "_", 3, -1),
         ("idle", "_", 2), ("right", "_", 0, -1), ("right", "_", -2), ("idle", "_")],
        [("left-rest", "_"), ("left", "right", 1), ("left", "_", -1, -2), ("left", "_", -3, -1),
         ("left-rest", "_", -2), ("left", "_", 0, -1), ("left", "_", 2), ("left-rest", "_")],
        [("idle", "_"), ("wave", "_", 0, -1), ("wave", "smile", 0, -2), ("idle", "smile")],
        [("wait", "_", 0, 2), ("jump", "_", 0, -14), ("jump", "_", 0, -29),
         ("jump", "_", 0, -14), ("idle", "thin", 0, 2), ("idle", "_")],
        [("idle", "_"), ("alert", "!", 0, -1), ("alert", "!", 0, -1), ("alert", "!"),
         ("alert", "!"), ("alert", ""), ("idle", ""), ("idle", "_")],
        [("idle", "_"), ("wait", "_"), ("wait", "_", 0, 2), ("wait", "", 0, 2),
         ("wait", "", 0, 1), ("wait", "_")],
        [("work", ""), ("work", "1"), ("work", "1"), ("work", "2"), ("work", "2"), ("work", "3")],
        [("review", "_")] * 6,
    ]
    rows = [[make_frame(poses, *key) for key in row] for row in keys]
    look = [make_frame(poses, "idle", "_", angle=i * math.tau / 16) for i in range(16)]
    return rows + [look[:8], look[8:]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Directory for the atlas, icons and optional previews")
    parser.add_argument("--previews", action="store_true", help="Also write animated previews and contact sheet")
    args = parser.parse_args()
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    rows = paint_rows(load_poses())
    atlas = Image.new("RGBA", (1536, 2288))
    for row, frames in enumerate(rows):
        assert len(frames) == COUNTS[row]
        for col, image in enumerate(frames):
            atlas.paste(image, (col * CELL[0], row * CELL[1]))
    atlas.save(output / "spritesheet.webp", lossless=True, method=6)
    icon = Image.new("RGBA", (256, 256))
    sprite = rows[0][0].crop(rows[0][0].getbbox())
    scale = 224 / max(sprite.size)
    sprite = sprite.resize(tuple(round(side * scale) for side in sprite.size), Image.Resampling.NEAREST)
    icon.alpha_composite(sprite, ((256 - sprite.width)//2, (256 - sprite.height)//2))
    icon.save(output / "app.png")
    icon.save(output / "app.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    if not args.previews:
        return
    durations = (460, 112, 112, 180, 100, 155, 245, 150, 250)
    for index, name in ((0,"idle"), (4,"jump"), (7,"refresh")):
        frames = []
        for sprite in rows[index]:
            canvas = Image.new("RGBA", CELL, "#E8DED1")
            canvas.alpha_composite(sprite)
            frames.append(canvas)
        frames[0].save(output / f"preview-{name}.gif", save_all=True, append_images=frames[1:],
                       duration=durations[index], loop=0, disposal=2)
    sequence = [*rows[7], *rows[6], *rows[4], *rows[8]]
    composite_frames = []
    for sprite in sequence:
        canvas = Image.new("RGBA", CELL, "#E8DED1")
        canvas.alpha_composite(sprite)
        composite_frames.append(canvas.resize((384, 416), Image.Resampling.NEAREST))
    composite_frames[0].save(
        output / "preview-sequence.gif", save_all=True, append_images=composite_frames[1:],
        duration=[150]*6 + [245]*6 + [100]*6 + [250]*6, loop=0, disposal=2,
    )
    preview = Image.new("RGBA", (768, 1144), "#E8DED1")
    preview.alpha_composite(atlas.resize(preview.size, Image.Resampling.NEAREST))
    preview.save(output / "atlas-preview.png")


if __name__ == "__main__":
    main()
