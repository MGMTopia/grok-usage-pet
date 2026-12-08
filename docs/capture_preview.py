"""Open the real quota panel with sample data for a README screenshot."""

import argparse
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=("en", "zh-CN"))
    args = parser.parse_args()

    with TemporaryDirectory(prefix="quota-pet-preview-") as profile:
        os.environ["LOCALAPPDATA"] = profile
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import pet

        pet.STATE_FILE.write_text(
            json.dumps({
                "skin": "crt-crab",
                "language": args.language,
                "info_panel": "quota",
                "x": 440 if args.language == "zh-CN" else 48,
                "y": 120,
            }),
            encoding="utf-8",
        )
        # Replace the Windows transparency key with the screenshot backdrop
        # before the app prepares the atlas frames.
        pet.CHROMA = "#e8efeb"
        pet.CHROMA_RGB = (232, 239, 235)
        app = pet.UsagePet(preview_snapshot=pet.visual_smoke_snapshot(), auto_close_ms=240_000)
        app.root.title(f"AI Quota Pet capture ({args.language})")
        app.root.overrideredirect(False)
        app.root.wm_attributes("-transparentcolor", "")
        app.run()


if __name__ == "__main__":
    main()
