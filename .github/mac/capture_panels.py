"""Render the panels, settings window and menu on macOS and save screenshots.

Used by .github/workflows/mac-check.yml. Runs from source with a temporary
data folder, so it never touches a real install.

Usage: python capture_panels.py <repo> <out_dir>
"""
import io
import json
import sys
import tempfile
import time as _real_time
import traceback
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

repo, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
out.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(repo))

import tkinter as tk  # noqa: E402
from PIL import Image, ImageDraw, ImageGrab  # noqa: E402

import pet  # noqa: E402

FIXED = 1_798_000_000.0  # fixed clock moment so runs are comparable


class FakeTime:
    def __getattr__(self, name):
        return getattr(_real_time, name)

    @staticmethod
    def time():
        return FIXED


SKINS = sorted(p.parent.name for p in (repo / "skins").glob("*/pet.json"))
LANGS = ("zh-CN", "en")
PANELS = ("quota", "clock", "usage")


def pump(app, ms=400):
    end = _real_time.monotonic() + ms / 1000
    while _real_time.monotonic() < end:
        app.root.update()
        _real_time.sleep(0.02)


def grab(widget, path, height=None):
    widget.update_idletasks()
    x, y = widget.winfo_rootx(), widget.winfo_rooty()
    w, h = widget.winfo_width(), height or widget.winfo_height()
    if w < 2 or h < 2:
        raise RuntimeError(f"{path.name}: window is {w}x{h}")
    image = ImageGrab.grab()
    scale = image.width / widget.winfo_screenwidth()  # Retina screens grab at 2x
    image.crop((int(x * scale), int(y * scale), int((x + w) * scale), int((y + h) * scale))).save(path)


def launch(skin, lang, panel, root):
    state = root / "pet_state.json"
    state.write_text(json.dumps({
        "skin": skin, "language": lang, "x": 400, "y": 200,
        "pinned": True, "info_panel": panel, "first_run_done": True,
        "modules": {
            "quota": {"enabled": {"codex": True, "claude": True}},
            "clock": {"enabled": {"clock": True}},
            "usage": {"enabled": True},
        },
    }), encoding="utf-8")
    patches = [
        mock.patch.object(pet, "STATE_FILE", state),
        mock.patch.object(pet, "DATA_DIR", root),
        mock.patch.object(pet, "time", FakeTime()),
        mock.patch.object(pet.UsagePet, "_start_panel_refreshes"),
        mock.patch.object(pet.UsagePet, "_check_update_now"),
        mock.patch.object(pet, "normalize_language", side_effect=lambda value, _l=lang: _l),
        mock.patch.object(pet, "activate_skin", side_effect=lambda value, _s=skin, _r=pet.activate_skin: _r(_s)),
    ]
    for p in patches:
        p.start()
    with redirect_stdout(io.StringIO()):
        app = pet.UsagePet(preview_snapshot=pet.visual_smoke_snapshot())
    app.pinned = True
    app.usage_state["enabled"] = True
    app.info_panel = panel
    app._apply_layout()
    app._draw_frame()
    pump(app)
    app._draw_frame()
    pump(app, 200)
    return app, patches


def close(app, patches):
    try:
        app.quit(keep_data=False, mark_dismissed=False)
    except tk.TclError:
        pass
    for p in patches:
        p.stop()


results = []
for skin in SKINS:
    for lang in LANGS:
        for panel in PANELS:
            name = f"{skin}-{lang}-{panel}"
            with tempfile.TemporaryDirectory() as temp:
                app = patches = None
                try:
                    app, patches = launch(skin, lang, panel, Path(temp))
                    grab(app.root, out / f"{name}.png")
                    if skin == "crt-crab" and panel == "quota":
                        app.open_settings()
                        pump(app, 800)
                        grab(app._settings, out / f"{skin}-{lang}-settings.png")
                        app._settings.destroy()
                        app._settings = None
                        pump(app, 200)
                        app._show_context_menu(app.root.winfo_rootx() + 40, app.root.winfo_rooty() + 40)
                        pump(app, 500)
                        menu = app._context_menu
                        grab(menu, out / f"{skin}-{lang}-menu.png")
                    results.append((name, "ok"))
                except Exception:
                    results.append((name, traceback.format_exc().strip().splitlines()[-1]))
                    (out / f"{name}.error.txt").write_text(traceback.format_exc(), encoding="utf-8")
                finally:
                    if app is not None:
                        close(app, patches)

# One overview sheet: a row per skin, columns zh/en x quota/clock/usage.
cols = [(lang, panel) for lang in LANGS for panel in PANELS]
tiles = {}
for skin in SKINS:
    for lang, panel in cols:
        path = out / f"{skin}-{lang}-{panel}.png"
        if path.exists():
            tiles[(skin, lang, panel)] = Image.open(path).convert("RGB")
if tiles:
    cw = max(i.width for i in tiles.values())
    rows = {s: max((tiles[k].height for k in tiles if k[0] == s), default=40) for s in SKINS}
    sheet = Image.new("RGB", (120 + cw * len(cols), 24 + sum(rows.values())), "white")
    draw = ImageDraw.Draw(sheet)
    for j, (lang, panel) in enumerate(cols):
        draw.text((120 + j * cw + 4, 6), f"{lang} {panel}", fill="black")
    y = 24
    for skin in SKINS:
        draw.text((4, y + 6), skin, fill="black")
        for j, (lang, panel) in enumerate(cols):
            if (skin, lang, panel) in tiles:
                sheet.paste(tiles[(skin, lang, panel)], (120 + j * cw, y))
        y += rows[skin]
    sheet.save(out / "overview.png")

(out / "results.txt").write_text("\n".join(f"{n}: {r}" for n, r in results), encoding="utf-8")
failed = [r for r in results if r[1] != "ok"]
print(f"{len(results) - len(failed)} ok, {len(failed)} failed")
for name, reason in failed:
    print(f"  {name}: {reason}")
sys.exit(1 if failed else 0)
