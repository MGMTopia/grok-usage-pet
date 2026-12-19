"""Parity, ground contact, and interaction checks for the bundled characters."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

import pet
from skin_catalog import OPTIONAL_ANIMATIONS, RELEASE_SKIN_IDS


class MotionParityTests(unittest.TestCase):
    def test_megumi_turns_join_the_exact_standing_and_tracking_poses(self):
        previous = pet.active_skin_id()
        self.addCleanup(pet.activate_skin, previous)
        pet.activate_skin("megumi-kato")
        with patch.object(pet, "_to_photo", side_effect=lambda im: im):
            frames = pet.load_atlas_frames()
            with patch.object(pet.SKIN_CATALOG, "turns_path", return_value=None):
                fallback = pet.load_atlas_frames()
        self.assertNotIn("_turns", fallback)
        self.assertEqual(len(fallback["peek"]), 8)
        self.assertEqual(len(fallback["_settle_left"]), 2)
        self.assertEqual(len(frames["_turns"]), 16)
        self.assertEqual(len(frames["_settle_left"]), 6)
        # Foot height alone cannot catch a shear through the knees. Compare the
        # entire visible lower silhouette including the shoes, ignoring RGB at zero alpha.
        def legs(cell):
            return cell.crop((0, 147, 192, 208)).convert("RGBa").tobytes()

        neutral = legs(frames["idle"][0])
        for cell in frames["_settle_left"] + frames["settle"]:
            self.assertTrue(legs(cell) == neutral, "hem movement changed a planted leg")
        for i, row in enumerate(frames["_turns"]):
            self.assertEqual(len(row), 8)
            self.assertEqual(row[0].tobytes(), frames["idle"][0].tobytes())
            self.assertIs(row[-1], frames["_looks"][i])
            target = legs(row[-1])
            sequence = [legs(cell) for cell in row]
            self.assertTrue(all(stance in (neutral, target) for stance in sequence))
            self.assertLessEqual(sum(a != b for a, b in zip(sequence, sequence[1:])), 1)
            for cell in row + frames["_settle_left"] + frames["settle"]:
                l, t, r, b = cell.getbbox()
                self.assertTrue(0 < l < r < 192 and 0 < t < b == 203)

    def test_opposite_glance_crosses_front_and_reverses_on_exit(self):
        p = pet.UsagePet.__new__(pet.UsagePet)
        turns = [[(i, j) for j in range(8)] for i in range(16)]
        p._anims = {"peek": list(range(8)), "_turns": turns, "idle": [0]}
        p._looks = [row[-1] for row in turns]
        p._anim = "look"
        p._look_frame = p._look_target = 4
        p._look_index = lambda: 12
        p._drag = p._oneshot = None
        p.snap = {}
        p.bars_visible = lambda: False
        self.assertEqual(p._current_anim(), "peek")
        self.assertTrue(p._reverse_oneshot)
        p._anim = "peek"
        p._frame = 3
        self.assertEqual(p._current_anim(), "peek")
        self.assertEqual(p._current_photo(), (4, 4))
        p._frame = 5
        self.assertEqual(p._current_anim(), "peek")
        self.assertEqual(p._current_photo(), (12, 2))
        self.assertFalse(p._reverse_oneshot)
        p._frame = 4
        p._look_index = lambda: None
        self.assertEqual(p._current_anim(), "peek")
        self.assertTrue(p._reverse_oneshot)
        self.assertEqual(p._current_photo(), (12, 4))

    def test_all_skins_have_distinct_clips_and_gaze(self):
        for skin in RELEASE_SKIN_IDS:
            with self.subTest(skin=skin):
                clips = pet.load_skin_spec(skin)["extensionAnimations"]
                self.assertEqual(set(clips), set(OPTIONAL_ANIMATIONS))
                with Image.open(pet.SKIN_CATALOG.extension_path(skin)) as sheet:
                    for name in ("peek", "settle"):
                        count = 6 if skin == "lizhu" else 8
                        self.assertEqual(clips[name]["frames"], count)
                        if skin != "lizhu":
                            self.assertEqual(len(clips[name]["frameMs"]), count)
                        y = clips[name]["row"] * 208
                        cells = [sheet.crop((x, y, x+192, y+208)) for x in range(0, count*192, 192)]
                        self.assertGreaterEqual(len({im.tobytes() for im in cells}), 4)
                        for im in cells:
                            l, t, r, b = im.getbbox()
                            self.assertTrue(0 < l < r < 192 and 0 < t < b < 208)
                with Image.open(pet.skin_atlas_path(skin)) as sheet:
                    frames = [sheet.crop((x, y, x+192, y+208)).tobytes()
                              for y in (9*208, 10*208) for x in range(0, 1536, 192)]
                    self.assertEqual(len(set(frames)), 16)

    def test_chujiu_ground_and_scale(self):
        with Image.open(pet.skin_atlas_path("chujiu")) as sheet:
            for row in (1, 2, 9, 10):
                for x in range(0, 1536, 192):
                    y = row * 208
                    l, t, r, b = sheet.crop((x, y, x+192, y+208)).getbbox()
                    self.assertLessEqual(abs(b - 194), 2 if row < 9 else 0)
                    self.assertTrue(178 <= r-l <= 184)
                    self.assertGreater(t, 0)

    def test_resting_poses_keep_ground_contact(self):
        for skin, rows, baseline in (("chujiu", (5, 6, 7, 8), 194), ("original", (5, 6), 203)):
            with Image.open(pet.skin_atlas_path(skin)) as sheet:
                for clip in pet.load_skin_spec(skin)["animations"].values():
                    if clip["row"] not in rows:
                        continue
                    y = clip["row"] * 208
                    for x in range(0, clip["frames"] * 192, 192):
                        with self.subTest(skin=skin, row=clip["row"], col=x//192):
                            _, top, _, bottom = sheet.crop((x, y, x+192, y+208)).getbbox()
                            self.assertGreater(top, 0)
                            self.assertLessEqual(abs(bottom - baseline), 3)

    def test_jump_has_takeoff_and_descent(self):
        for skin, expected in (("chujiu", [194, 190, 186, 190, 194]),
                               ("crt-crab", [183, 167, 152, 167, 183, 181])):
            clip = pet.load_skin_spec(skin)["animations"]["jumping"]
            with Image.open(pet.skin_atlas_path(skin)) as sheet:
                y = clip["row"] * 208
                self.assertEqual([sheet.crop((x, y, x+192, y+208)).getbbox()[3]
                                  for x in range(0, clip["frames"] * 192, 192)], expected)

    def test_timing_reverses_and_preserves_remainder(self):
        times = (120, 80, 40)
        self.assertEqual(pet._clip_steps(10, 80, times, 0, False), (0, 90))
        self.assertEqual(pet._clip_steps(10, 80, times, 0, True), (1, 50))
        self.assertEqual(pet._clip_steps(50, 80, times, 1, False), (2, 10))

    def test_landing_uses_last_direction_then_returns_to_front(self):
        p = pet.UsagePet.__new__(pet.UsagePet)
        p._anims = {"settle": list(range(8)), "_settle_left": [10, 11]}
        p._press_root, p._oneshot, p._anim = (0, 0), None, "idle"
        p._apply_layout = p.persist = lambda: None
        p._drag_dx = -5
        p.on_release(SimpleNamespace(x_root=40, y_root=0))
        p._anim = "settle"
        for p._frame, expected in enumerate((10, 11, 2, 3)):
            self.assertEqual(p._current_photo(), expected)

    def test_peek_reverses_without_skipping_and_keeps_legacy_fallback(self):
        p = pet.UsagePet.__new__(pet.UsagePet)
        p._anims = {"idle": [0], "peek": list(range(6))}
        p._look_target = p._drag = p._oneshot = None
        p._anim = "idle"
        p._look_index = Mock(side_effect=[2, None, 3, 3, None, 4])
        p.bars_visible = lambda: False
        p.snap = {}
        self.assertEqual(p._current_anim(), "peek")
        p._anim, p._frame = "peek", 2
        for reverse in (True, False):
            self.assertEqual(p._current_anim(), "peek")
            self.assertEqual(p._reverse_oneshot, reverse)
            self.assertEqual(p._current_photo(), 2)
        p._oneshot = None
        self.assertEqual(p._current_anim(), "look")
        p._anim = "look"
        self.assertEqual(p._current_anim(), "peek")
        self.assertTrue(p._reverse_oneshot)
        del p._anims["peek"]
        p._oneshot = None
        self.assertEqual(p._current_anim(), "look")

    def test_settle_after_motion_only(self):
        for dx in (-40, 0, 40):
            p = pet.UsagePet.__new__(pet.UsagePet)
            p._anims = {"settle": list(range(6))}
            p._press_root, p._oneshot, p._anim = (0, 0), None, "idle"
            p._apply_layout = p.persist = lambda: None
            p._run_panel_action = lambda hit: False
            p.on_release(SimpleNamespace(x_root=dx, y_root=0))
            self.assertEqual(p._oneshot, "settle" if dx else None)
