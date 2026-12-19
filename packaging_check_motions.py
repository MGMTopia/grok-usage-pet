"""Validate packaged motion sheets against the raw manifests before release."""
import json
from pathlib import Path
import sys

from PIL import Image

from skin_catalog import MAX_ANIMATION_MS, MIN_ANIMATION_MS, OPTIONAL_ANIMATIONS


def validate(folder: Path) -> None:
    spec = json.loads((folder / "pet.json").read_text(encoding="utf-8"))
    clips = spec.get("extensionAnimations", {})
    if not isinstance(clips, dict) or clips.keys() - set(OPTIONAL_ANIMATIONS):
        raise ValueError(f"{folder}: invalid extensionAnimations")
    if spec.get("directionalTransitions") is True:
        if any(clips.get(name, {}).get("frames") != 8 for name in ("peek", "settle")):
            raise ValueError(f"{folder}: directional clips require eight frames")
        w, h = spec["atlas"]["cellWidth"], spec["atlas"]["cellHeight"]
        with Image.open(folder / "turns.webp", formats=["WEBP"]) as turns:
            if turns.size != (6*w, 17*h) or "A" not in turns.getbands():
                raise ValueError(f"{folder}: invalid directional sheet")
            alpha = turns.getchannel("A")
            for row in range(17):
                for col in range(6):
                    if not alpha.crop((col*w, row*h, (col+1)*w, (row+1)*h)).getbbox():
                        raise ValueError(f"{folder}: empty directional frame {row}/{col}")
    if not clips:
        return
    atlas = spec["atlas"]
    w, h, cols = (atlas[key] for key in ("cellWidth", "cellHeight", "columns"))
    with Image.open(folder / "motions.webp", formats=["WEBP"]) as sheet:
        if sheet.size != (cols * w, len(OPTIONAL_ANIMATIONS) * h) or "A" not in sheet.getbands():
            raise ValueError(f"{folder}: invalid motion sheet size or alpha")
        alpha = sheet.getchannel("A")
        for name, clip in clips.items():
            count, ms = clip["frames"], clip["ms"]
            if type(count) is not int or not 1 <= count <= cols:
                raise ValueError(f"{folder}: invalid {name} frame count")
            if type(ms) is not int or not MIN_ANIMATION_MS <= ms <= MAX_ANIMATION_MS:
                raise ValueError(f"{folder}: invalid {name} duration")
            if "frameMs" in clip:
                times = clip["frameMs"]
                if (not isinstance(times, list) or len(times) != count or
                        any(type(t) is not int or not MIN_ANIMATION_MS <= t <= MAX_ANIMATION_MS for t in times)):
                    raise ValueError(f"{folder}: invalid {name} frame timing")
            if "mirrorOn" in clip and (name != "settle" or clip["mirrorOn"] not in ("left", "right")):
                raise ValueError(f"{folder}: invalid mirror direction")
            y = OPTIONAL_ANIMATIONS.index(name) * h
            for x in range(0, w * count, w):
                if not alpha.crop((x, y, x + w, y + h)).getbbox():
                    raise ValueError(f"{folder}: empty {name} frame {x // w}")


if __name__ == "__main__":
    for directory in Path(sys.argv[1]).iterdir():
        if directory.is_dir():
            validate(directory)
