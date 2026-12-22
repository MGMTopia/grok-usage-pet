from __future__ import annotations

import atexit
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock


# Isolate user folders for the whole test run and remove them when it ends
# (an implicit TemporaryDirectory cleanup would raise ResourceWarning).
_IMPORT_ROOT = tempfile.mkdtemp(prefix="pet-tests-")
atexit.register(shutil.rmtree, _IMPORT_ROOT, True)
os.environ["LOCALAPPDATA"] = str(Path(_IMPORT_ROOT) / "local")
os.environ["GROK_HOME"] = str(Path(_IMPORT_ROOT) / "grok")
_HOME_PATCH = mock.patch.object(Path, "home", return_value=Path(_IMPORT_ROOT) / "home")
_HOME_PATCH.start()

from PIL import Image, ImageChops  # noqa: E402

import fetch_usage  # noqa: E402
import pet  # noqa: E402
import pet_runtime  # noqa: E402
import watch_apps  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]


class SourceSmokeTests(unittest.TestCase):
    def test_entry_modules_import_without_gui_or_network(self) -> None:
        self.assertTrue(callable(fetch_usage.snapshot))
        self.assertTrue(callable(pet.main))
        self.assertTrue(callable(watch_apps.main))

    def test_application_smoke_check_passes_without_tk_window(self) -> None:
        pet.smoke_test()

    def test_visual_smoke_snapshot_is_complete_and_offline(self) -> None:
        snap = pet.visual_smoke_snapshot()
        self.assertEqual(snap["status"], fetch_usage.STATUS_COMPLETE)
        self.assertIsNone(snap["errors"])
        self.assertEqual(set(pet.build_pools(snap)), {"sg", "bot", "cm", "om", "cx", "cl"})

    def test_default_skin_metadata_matches_sprite_dimensions(self) -> None:
        folder = ROOT / "skins" / pet.DEFAULT_SKIN_ID
        spec = json.loads((folder / "pet.json").read_text(encoding="utf-8"))
        atlas = spec["atlas"]
        sprite = folder / spec["spritesheetPath"]
        with Image.open(sprite) as image:
            self.assertEqual(image.size, (atlas["width"], atlas["height"]))
            image.verify()
        self.assertEqual(atlas["columns"] * atlas["cellWidth"], atlas["width"])
        self.assertEqual(atlas["rows"] * atlas["cellHeight"], atlas["height"])

    def test_all_skin_metadata_is_valid_json(self) -> None:
        specs = list((ROOT / "skins").glob("*/pet.json"))
        self.assertGreaterEqual(len(specs), 2)
        for path in specs:
            with self.subTest(path=path):
                payload = json.loads(path.read_text(encoding="utf-8"))
                self.assertTrue(payload["id"])
                self.assertTrue(payload["spritesheetPath"])
                self.assertIn("atlas", payload)
                self.assertIn("animations", payload)
                self.assertIn("theme", payload)
                atlas = payload["atlas"]
                self.assertEqual(atlas["columns"] * atlas["cellWidth"], atlas["width"])
                self.assertEqual(atlas["rows"] * atlas["cellHeight"], atlas["height"])

    def test_skin_loader_rejects_disguised_non_webp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spritesheet.webp"
            Image.new("RGBA", (8, 8), (0, 0, 0, 0)).save(path, format="PNG")

            self.assertIsNone(
                pet._open_skin_image(path, {"WEBP"}, expected_size=(8, 8))
            )

    def test_crt_crab_is_the_default_and_pip_is_still_selectable(self) -> None:
        specs = pet.list_skins()
        self.assertGreaterEqual(len(specs), 2)
        self.assertEqual(pet.DEFAULT_SKIN_ID, "crt-crab")
        self.assertEqual(specs[0]["id"], "crt-crab")
        self.assertEqual(pet.activate_skin("original"), "original")
        self.assertEqual(pet.activate_skin("missing-theme"), "crt-crab")
        self.assertEqual(pet.activate_skin("..\\evil"), "crt-crab")
        self.assertEqual(pet.activate_skin("../evil"), "crt-crab")
        self.assertFalse(pet.skin_ready(".."))
        self.assertFalse(pet.skin_ready("original/../../evil"))

    def test_crt_crab_atlas_has_art_only_in_declared_cells(self) -> None:
        spec = pet.load_skin_spec("crt-crab")
        atlas = spec["atlas"]
        used = {
            action["row"]: action["frames"] for action in spec["animations"].values()
        }
        used.update(dict.fromkeys(spec["look"]["rows"], spec["look"]["framesPerRow"]))
        with Image.open(pet.skin_atlas_path("crt-crab")) as image:
            self.assertEqual(image.mode, "RGBA")
            alpha = image.getchannel("A")
            width, height = atlas["cellWidth"], atlas["cellHeight"]
            for row in range(atlas["rows"]):
                for column in range(atlas["columns"]):
                    with self.subTest(row=row, column=column):
                        x, y = column * width, row * height
                        bounds = alpha.crop((x, y, x + width, y + height)).getbbox()
                        self.assertEqual(bool(bounds), column < used.get(row, 0))
                        if bounds:
                            left, top, right, bottom = bounds
                            self.assertTrue(0 < left < right < width and 0 < top < bottom < height)

    def test_crt_crab_gaze_and_screen_effects_stay_in_place(self) -> None:
        with Image.open(pet.skin_atlas_path("crt-crab")) as atlas:
            def visible_frame(row: int, column: int) -> Image.Image:
                x, y = column * 192, row * 208
                sprite = atlas.crop((x, y, x + 192, y + 208))
                backdrop = Image.new("RGBA", sprite.size, "#E8DED1")
                backdrop.alpha_composite(sprite)
                return backdrop.convert("RGB")

            blank_screen = visible_frame(0, 4)
            sleepy_screen = visible_frame(0, 3)
            self.assertEqual(ImageChops.difference(blank_screen, sleepy_screen).getbbox(), (89, 75, 99, 85))

            refresh = [visible_frame(7, i) for i in range(6)]
            dot_changes = ((86, 83, 89, 86), None, (94, 85, 97, 88), None, (102, 87, 105, 90))
            for previous, current, expected in zip(refresh, refresh[1:], dot_changes, strict=False):
                self.assertEqual(ImageChops.difference(previous, current).getbbox(), expected)

            looks = [visible_frame(row, column) for row in (9, 10) for column in range(8)]
            self.assertEqual(len({frame.tobytes() for frame in looks}), 16)
            for index, frame in enumerate(looks[1:], start=1):
                with self.subTest(look_direction=index):
                    left, top, right, bottom = ImageChops.difference(looks[0], frame).getbbox()
                    self.assertTrue(54 <= left < right <= 92 and 113 <= top < bottom <= 121)

    def test_skin_themes_are_distinct_and_invalid_tokens_fall_back(self) -> None:
        try:
            pet.activate_skin("original")
            original = dict(pet.style())
            pet.activate_skin("megumi-kato")
            megumi = dict(pet.style())
        finally:
            pet.activate_skin("original")
        self.assertEqual(original["decoration"], "circuit")
        self.assertEqual(megumi["decoration"], "bow")
        self.assertNotEqual(original["bubble_fill"], megumi["bubble_fill"])

        fallback = pet.resolve_theme(
            {"preset": "missing", "bubbleFill": "red", "barStyle": "pill", "radius": 999}
        )
        self.assertEqual(fallback["bubble_fill"], pet.STYLES[pet.DEFAULT_THEME_PRESET]["bubble_fill"])
        self.assertEqual(fallback["bar_style"], "rounded")
        self.assertEqual(fallback["radius"], 28)

        custom = pet.resolve_theme({"preset": "tech", "accent": "#ABCDEF"})
        self.assertEqual(custom["accent"], "#ABCDEF")

    def test_quota_decorations_are_skin_specific_and_offline(self) -> None:
        class RecordingCanvas:
            def __init__(self) -> None:
                self.calls: list[tuple[str, tuple]] = []

            def __getattr__(self, name: str):
                if not name.startswith("create_"):
                    raise AttributeError(name)

                def record(*args, **_kwargs):
                    self.calls.append((name, args))
                    return len(self.calls)

                return record

        expected = {
            "crt-crab": ("crt", "create_polygon"),
            "megumi-kato": ("beret", "create_polygon"),
            "original": ("pcb", "create_rectangle"),
            "chujiu": ("paw", "create_oval"),
            "lizhu": ("bamboo", "create_polygon"),
        }
        try:
            for skin_id, (mark, required_shape) in expected.items():
                with self.subTest(skin=skin_id):
                    pet.activate_skin(skin_id)
                    self.assertEqual(pet.style()["bubble_decoration"], mark)
                    app = pet.UsagePet.__new__(pet.UsagePet)
                    app.canvas = RecordingCanvas()
                    app._draw_decoration(100, 20)
                    self.assertIn(required_shape, {name for name, _args in app.canvas.calls})
                    self.assertTrue(app.canvas.calls)
        finally:
            pet.activate_skin("original")
        legacy = pet.resolve_theme({"preset": "soft", "decoration": "bow"})
        self.assertEqual(legacy["bubble_decoration"], "bow")
        no_mark = pet.resolve_theme({"preset": "soft", "decoration": "none"})
        self.assertEqual(no_mark["bubble_decoration"], "none")
        invalid = pet.resolve_theme({"bubbleDecoration": "cat"})
        self.assertEqual(invalid["bubble_decoration"], invalid["decoration"])

    def test_builtin_skin_names_follow_the_ui_language(self) -> None:
        from skin_catalog import display_name

        names = {
            "crt-crab": ("旧壳寄居蟹", "CRT Crab"),
            "original": ("经典机器人皮普", "Classic Pip"),
            "megumi-kato": ("惠", "Megumi"),
            "chujiu": ("布偶猫初九", "Chujiu the Ragdoll"),
            "lizhu": ("栗竹", "Lizhu"),
        }
        for skin_id, pair in names.items():
            with self.subTest(skin=skin_id):
                spec = pet.load_skin_spec(skin_id)
                self.assertEqual(tuple(display_name(spec, lang) for lang in ("zh-CN", "en")), pair)
        self.assertEqual(display_name({"displayName": "Older skin"}, "en"), "Older skin")

    def test_lizhu_standard_and_extension_atlases_load(self) -> None:
        try:
            pet.activate_skin("lizhu")
            with mock.patch.object(pet, "_to_photo", side_effect=lambda image: image):
                frames = pet.load_atlas_frames()
            self.assertEqual(len(frames["_looks"]), 16)
            for name, count in {"peek": 6, "settle": 6, "alarm": 6, "budget": 5}.items():
                self.assertEqual(len(frames[name]), count)
                self.assertTrue(all(frame.getchannel("A").getbbox() for frame in frames[name]))
            with mock.patch.object(pet.SKIN_CATALOG, "extension_path", return_value=None), mock.patch.object(
                pet, "_to_photo", side_effect=lambda image: image
            ):
                fallback = pet.load_atlas_frames()
            self.assertEqual(len(fallback["_looks"]), 16)
            self.assertNotIn("alarm", fallback)
        finally:
            pet.activate_skin("original")

    def test_all_builtin_reminders(self) -> None:
        from skin_catalog import RELEASE_SKIN_IDS
        previous = pet.active_skin_id()
        try:
            for skin in RELEASE_SKIN_IDS:
                with self.subTest(skin=skin), mock.patch.object(pet, "_to_photo", side_effect=lambda image: image):
                    pet.activate_skin(skin)
                    frames = pet.load_atlas_frames()
                    for name in ("alarm", "budget"):
                        self.assertGreater(len({im.tobytes() for im in frames[name]}), 1)
                    self.assertNotEqual([im.tobytes() for im in frames["alarm"]],
                                        [im.tobytes() for im in frames["budget"]])
        finally:
            pet.activate_skin(previous)

    def test_theme_app_icons_are_skin_portraits(self) -> None:
        import skin_catalog

        for skin_id in skin_catalog.RELEASE_SKIN_IDS:
            with self.subTest(skin=skin_id):
                spec = pet.load_skin_spec(skin_id)
                ui = pet.resolve_theme(spec.get("theme"))
                decoration = pet.render_bubble_decoration_icon(ui, 256)
                ico, png = pet.app_icon_paths(skin_id)
                self.assertTrue(ico.is_file(), ico)
                self.assertTrue(png.is_file(), png)
                stored = Image.open(png).convert("RGBA")
                self.assertEqual(stored.size, (256, 256))
                self.assertNotEqual(decoration.tobytes(), stored.tobytes())
                portrait = pet.load_skin_icon_image(skin_id, 256)
                self.assertIsNotNone(portrait)
                self.assertEqual(portrait.size, (256, 256))
                self.assertEqual(portrait.tobytes(), stored.tobytes())
                pet.activate_skin(skin_id)
                self.assertEqual(pet.active_skin_id(), skin_id)
        pet.activate_skin("original")

    def test_hard_edge_has_no_magenta_blend(self) -> None:
        image = Image.new("RGBA", (3, 1))
        image.putdata([(20, 11, 11, 53), (20, 11, 11, 160), (20, 11, 11, 255)])
        keyed = pet._windows_sprite_rgb(image, hard_edge=True)
        legacy = pet._windows_sprite_rgb(image, hard_edge=False)
        self.assertEqual(keyed.getpixel((0, 0)), pet.CHROMA_RGB)
        self.assertEqual(keyed.getpixel((1, 0)), (20, 11, 11))
        self.assertEqual(keyed.getpixel((2, 0)), (20, 11, 11))
        self.assertNotEqual(legacy.getpixel((1, 0)), (20, 11, 11))
        self.assertEqual(legacy.getpixel((2, 0)), (20, 11, 11))

    def test_windows_sprite_conversion_uses_lookup_table(self) -> None:
        import ast

        tree = ast.parse((ROOT / "pet.py").read_text(encoding="utf-8"))
        func = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_windows_sprite_rgb"
        )
        self.assertFalse(
            any(isinstance(node, ast.Lambda) for node in ast.walk(func)),
            "Python point() callbacks freeze Windows skin loads",
        )
        source = ast.get_source_segment((ROOT / "pet.py").read_text(encoding="utf-8"), func) or ""
        self.assertIn("_ALPHA_HARD_LUT", source)
        self.assertIn("_ALPHA_SOFT_LUT", source)

    def test_sprite_edge_mode_is_generic_and_switches_with_skin(self) -> None:
        try:
            pet.activate_skin("megumi-kato")
            self.assertEqual(pet.SPRITE_EDGE_MODE, "legacy-matte")
            pet.activate_skin("original")
            self.assertEqual(pet.SPRITE_EDGE_MODE, "matte-free")
        finally:
            pet.activate_skin("original")
        with mock.patch.object(pet.SKIN_CATALOG, "read_json", return_value={"spriteEdgeMode": []}):
            self.assertEqual(pet.load_skin_spec("original")["spriteEdgeMode"], "matte-free")

    def test_legacy_fixed_open_state_is_not_restored(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            state_file = Path(td) / "pet_state.json"
            state_file.write_text(
                json.dumps({"x": 12, "pinned": True, "expanded": True, "skin": "original"}),
                encoding="utf-8",
            )
            with mock.patch.object(pet, "STATE_FILE", state_file):
                state = pet.load_state()
                self.assertEqual(state["x"], 12)
                self.assertNotIn("pinned", state)
                self.assertNotIn("expanded", state)
                pet.save_state({"skin": "original"})
            persisted = json.loads(state_file.read_text(encoding="utf-8"))
            self.assertNotIn("pinned", persisted)
            self.assertNotIn("expanded", persisted)

    def test_legacy_codex_toggles_merge_into_one_row(self) -> None:
        cases = (
            ({"cx5": True, "cxw": True}, True),
            ({"cx5": False, "cxw": True}, True),
            ({"cx5": True, "cxw": False}, True),
            ({"cx5": False, "cxw": False}, False),
            ({"cx": False, "cx5": True, "cxw": True}, False),
        )
        for raw, expected in cases:
            with self.subTest(raw=raw):
                with tempfile.TemporaryDirectory() as td:
                    state_file = Path(td) / "pet_state.json"
                    state_file.write_text(json.dumps({"enabled": raw}), encoding="utf-8")
                    with mock.patch.object(pet, "STATE_FILE", state_file):
                        enabled = pet.load_enabled()
                self.assertNotIn("cx5", enabled)
                self.assertNotIn("cxw", enabled)
                self.assertEqual(enabled["cx"], expected)

    def test_watcher_launch_policy_is_pure(self) -> None:
        with (
            mock.patch.object(pet_runtime, "grok_autostart_on", return_value=True),
            mock.patch.object(pet_runtime, "cursor_autostart_on", return_value=False),
        ):
            self.assertTrue(watch_apps.want_launch({"grok.exe"}))
            self.assertFalse(watch_apps.want_launch({"cursor.exe"}))

    @unittest.skipUnless(os.name == "nt", "Toolhelp snapshot is Windows-only")
    def test_watcher_lists_processes_without_spawning_tasklist(self) -> None:
        with mock.patch.object(watch_apps.subprocess, "check_output", side_effect=AssertionError("spawned")):
            procs = watch_apps.running_procs()
        self.assertIn(os.getpid(), set().union(*procs.values()))
        self.assertTrue(all(name == name.lower() for name in procs))

    def test_watcher_skips_the_process_list_while_the_pet_runs(self) -> None:
        with (
            mock.patch.object(watch_apps, "pet_running", return_value=True),
            mock.patch.object(watch_apps, "running_procs", side_effect=AssertionError("listed")),
            mock.patch.object(pet_runtime, "launch_detached") as launch,
        ):
            self.assertFalse(watch_apps.watch_once())
        launch.assert_not_called()

    def test_watcher_launches_only_when_the_pet_is_down_and_allowed(self) -> None:
        for allowed in (True, False):
            with (
                self.subTest(allowed=allowed),
                mock.patch.object(watch_apps, "pet_running", return_value=False),
                mock.patch.object(watch_apps, "running_procs", return_value={"grok.exe": {10}}),
                mock.patch.object(watch_apps, "allow_autostart", return_value=allowed),
                mock.patch.object(pet_runtime, "launch_detached") as launch,
            ):
                self.assertEqual(watch_apps.watch_once(), allowed)
                self.assertEqual(launch.called, allowed)

    def test_manual_close_blocks_autostart_until_app_restarts(self) -> None:
        dismiss = {"dismissed": True, "grok_pids": [10], "cursor_pids": [20]}
        with (
            mock.patch.object(pet_runtime, "grok_autostart_on", return_value=True),
            mock.patch.object(pet_runtime, "cursor_autostart_on", return_value=True),
        ):
            self.assertFalse(watch_apps.allow_autostart({"grok.exe": {10}, "cursor.exe": {20}}, dismiss=dismiss))
            self.assertFalse(watch_apps.allow_autostart({"grok.exe": {10}, "agent.exe": {99}}, dismiss=dismiss))
            self.assertTrue(watch_apps.allow_autostart({"grok.exe": {11}, "cursor.exe": {20}}, dismiss=dismiss))
            self.assertTrue(watch_apps.allow_autostart({"grok.exe": {10}, "cursor.exe": {21}}, dismiss=dismiss))
            self.assertTrue(watch_apps.allow_autostart({"grok.exe": {10}}, dismiss=None))

    def test_desktop_process_names_follow_without_reading_accounts(self) -> None:
        dismiss = {"dismissed": True, "chatgpt_pids": [30], "claude_pids": [40]}
        with (
            mock.patch.object(pet_runtime, "grok_autostart_on", return_value=False),
            mock.patch.object(pet_runtime, "cursor_autostart_on", return_value=False),
            mock.patch.object(pet_runtime, "chatgpt_autostart_on", return_value=True),
            mock.patch.object(pet_runtime, "claude_autostart_on", return_value=False),
        ):
            self.assertTrue(watch_apps.want_launch({"chatgpt.exe"}))
            self.assertFalse(watch_apps.want_launch({"claude.exe"}))
            self.assertFalse(watch_apps.allow_autostart({"chatgpt.exe": {30}}, dismiss=dismiss))
            self.assertTrue(watch_apps.allow_autostart({"chatgpt.exe": {31}}, dismiss=dismiss))
        with (
            mock.patch.object(pet_runtime, "grok_autostart_on", return_value=False),
            mock.patch.object(pet_runtime, "cursor_autostart_on", return_value=False),
            mock.patch.object(pet_runtime, "chatgpt_autostart_on", return_value=False),
            mock.patch.object(pet_runtime, "claude_autostart_on", return_value=True),
        ):
            self.assertTrue(watch_apps.want_launch({"claude"}))
            self.assertFalse(watch_apps.want_launch({"chatgpt"}))
            self.assertFalse(watch_apps.allow_autostart({"claude.exe": {40}}, dismiss=dismiss))
            self.assertTrue(watch_apps.allow_autostart({"claude.exe": {41}}, dismiss=dismiss))


class ReleaseSafetySmokeTests(unittest.TestCase):
    def test_existing_zip_contains_no_user_secrets(self) -> None:
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        archive = ROOT / "release" / f"GrokUsagePet-v{version}-Windows-x64.zip"
        if not archive.exists():
            self.skipTest("release archive not built")
        forbidden = {
            "auth.json",
            "state.vscdb",
            "pet_state.json",
            "usage.json",
            "usage.txt",
            "pet.log",
            "watch.log",
        }
        with zipfile.ZipFile(archive) as package:
            packaged_names = {Path(name.replace("\\", "/")).name.lower() for name in package.namelist()}
            marker_names = [name for name in package.namelist() if Path(name).name == pet.INSTALL_MARKER_NAME]
            self.assertEqual(len(marker_names), 1)
            marker_value = package.read(marker_names[0]).decode("ascii").strip()
        self.assertEqual(packaged_names & forbidden, set())
        self.assertEqual(marker_value, pet.INSTALL_MARKER_VALUE)


if __name__ == "__main__":
    unittest.main()
