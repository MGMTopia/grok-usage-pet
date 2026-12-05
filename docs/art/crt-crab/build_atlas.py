"""Pack the CRT crab key poses and pixel animation into the app's atlas."""
from pathlib import Path
import argparse
import math

from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parent
CELL = (192, 208)
BASELINE = 181
COUNTS = (6, 8, 8, 4, 5, 8, 6, 6, 6, 8, 8)
POSES = ("idle", "right", "left", "wave", "jump", "alert", "wait", "work", "review")
MINT = "#7ADDA4"
AMBER = "#FFD16B"


def load_poses():
    source = Image.open(ROOT / "key-poses.png").convert("RGBA")
    result = {}
    for index, name in enumerate(POSES):
        row, col = divmod(index, 3)
        tile = source.crop((col * 512, row * 1024 // 3, (col + 1) * 512, (row + 1) * 1024 // 3))
        alpha = tile.getchannel("A").point(lambda value: 255 if value >= 128 else 0)
        tile.putalpha(alpha)
        tile = tile.crop(alpha.getbbox())
        result[name] = tile.resize(tuple(round(side * .49) for side in tile.size), Image.Resampling.NEAREST)
    result["left-rest"] = ImageOps.mirror(result["idle"])
    return result


def screen_pixel(pixel):
    red, green, blue, alpha = pixel
    return alpha and 19 <= red <= 38 and 38 <= green <= 64 and 31 <= blue <= 57


def screen_center(sprite):
    # Locate the flat dark-green face; the coil and the eyes are below this range.
    points = [
        (x, y)
        for y in range(9, min(72, sprite.height))
        for x in range(sprite.width)
        if screen_pixel(sprite.getpixel((x, y)))
    ]
    if not points:
        raise ValueError("Cannot locate CRT face")
    return round(sum(x for x, _ in points) / len(points))


def replace_display(sprite, mark):
    result = sprite.copy()
    cx, cy = screen_center(sprite), 48
    draw = ImageDraw.Draw(result)
    # Preserve the glass highlights and shading. Remove only the generated glyph.
    for y in range(15, 69):
        for x in range(max(0, cx - 25), min(sprite.width, cx + 25)):
            red, green, blue, alpha = sprite.getpixel((x, y))
            if alpha and green > 130 and (green - red > 28 or (red > 185 and blue < 110)):
                sample_x = cx - 20 if x >= cx else cx + 20
                result.putpixel((x, y), sprite.getpixel((sample_x, y)) if 33 <= y <= 61 else (30, 56, 45, 255))
    def block(x, y, w=2, h=2, color=MINT):
        draw.rectangle((cx+x, cy+y, cx+x+w-1, cy+y+h-1), fill=color)

    if mark in {"_", "thin", "left", "right"}:
        offset = {"left": -4, "right": 4}.get(mark, 0)
        block(-7 + offset, 5, 13, 1 if mark == "thin" else 2)
    elif mark in {"1", "2", "3"}:
        for i in range(int(mark)):
            block(-7 + i * 6, 3, 3, 3)
    elif mark == "!":
        block(-1, -9, 3, 10, AMBER)
        block(-1, 4, 3, 3, AMBER)
    elif mark in {"z", "smile"}:
        glyph = ("111", "001", "010", "100", "111") if mark == "z" else ("10001", "00000", "10001", "01110")
        for y, line in enumerate(glyph):
            for x, pixel in enumerate(line):
                if pixel == "1":
                    block(x*2-5, y*2-4)
    return result


def gaze(sprite, angle):
    """Draw small pupils inside the two cream eye openings of the neutral pose."""
    output = sprite.copy()
    paint = ImageDraw.Draw(output)
    horizontal = round(math.sin(angle) * 3)
    vertical = round(-math.cos(angle) * 2)
    for left, top in ((34, 75), (58, 75)):
        paint.polygon([(left, top), (left+12, top), (left+12, top+3),
                       (left+8, top+8), (left+3, top+7), (left, top+4)], fill="#F5CE98")
        x, y = left+5+horizontal, top+3+vertical
        paint.rectangle((x, y, x+3, y+3), fill="#48231E")
        paint.point((x, y), fill="#FFF1C7")
    return output


def make_frame(poses, name, mark, dx=0, dy=0, tilt=0, angle=None):
    sprite = replace_display(poses[name], mark)
    if angle is not None:
        sprite = gaze(sprite, angle)
    if tilt:
        sprite = sprite.rotate(tilt, resample=Image.Resampling.NEAREST, expand=True)
        sprite = sprite.crop(sprite.getchannel("A").getbbox())
    frame = Image.new("RGBA", CELL)
    frame.alpha_composite(sprite, ((CELL[0] - sprite.width) // 2 + dx, BASELINE - sprite.height + dy))
    return frame


def paint_rows(poses):
    # Shared key poses, with timing set by repeats and motion by integer pixel offsets.
    keys = [
        [("idle", "_"), ("idle", "_"), ("idle", ""), ("wait", "z"), ("wait", ""), ("idle", "_")],
        [("idle", "_"), ("right", "left", -1, 0, 2), ("right", "_", 1, -2), ("right", "_", 3, -1),
         ("idle", "_", 2), ("right", "_", 0, -1), ("right", "_", -2, 0, -2), ("idle", "_")],
        [("left-rest", "_"), ("left", "right", 1, 0, -2), ("left", "_", -1, -2), ("left", "_", -3, -1),
         ("left-rest", "_", -2), ("left", "_", 0, -1), ("left", "_", 2, 0, 2), ("left-rest", "_")],
        [("idle", "_"), ("wave", "_", 0, -1), ("wave", "smile", 0, -2), ("idle", "smile")],
        [("wait", "_", 0, 2), ("jump", "_", 0, -14, 2), ("jump", "_", 0, -29),
         ("idle", "thin", 0, 2, -2), ("idle", "_")],
        [("idle", "_"), ("alert", "!", 0, -3), ("alert", "!", 0, -1), ("review", "!", 0, 0, 1),
         ("review", "!", 0, 0, 1), ("review", "", 0, 0, -1), ("idle", ""), ("idle", "_")],
        [("idle", "_"), ("wait", "_"), ("wait", "_", 0, 2), ("wait", "", 0, 2),
         ("wait", "", 0, 1), ("wait", "_")],
        [("review", ""), ("work", "1", 0, -1), ("review", "1"), ("work", "2", 0, -1),
         ("review", "2"), ("review", "3")],
        [("review", "_"), ("review", "_"), ("review", "_", 0, -1), ("review", "_", 0, -1),
         ("review", "_"), ("review", "_")],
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
    durations = (460, 112, 112, 180, 120, 155, 245, 150, 250)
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
        duration=[150]*6 + [245]*6 + [120]*5 + [250]*6, loop=0, disposal=2,
    )
    preview = Image.new("RGBA", (768, 1144), "#E8DED1")
    preview.alpha_composite(atlas.resize(preview.size, Image.Resampling.NEAREST))
    preview.save(output / "atlas-preview.png")


if __name__ == "__main__":
    main()
