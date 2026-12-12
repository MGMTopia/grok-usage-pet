from __future__ import annotations

import unittest
import math
from unittest import mock

import pet


class AnimationTimingTests(unittest.TestCase):
    def test_animation_priority_resolver_matrix(self) -> None:
        animations = {
            "idle": [],
            "running-left": [],
            "running-right": [],
            "waving": [],
            "look": [],
            "waiting": [],
            "running": [],
            "review": [],
        }
        resolve = pet.resolve_animation_state
        self.assertEqual(resolve(dragging=True, drag_dx=-1, oneshot="waving", look_target=4,
                                 snapshot_present=True, busy=True, bars_visible=True,
                                 animations=animations), "running-left")
        self.assertEqual(resolve(dragging=False, drag_dx=0, oneshot="waving", look_target=4,
                                 snapshot_present=True, busy=True, bars_visible=True,
                                 animations=animations), "waving")
        self.assertEqual(resolve(dragging=False, drag_dx=0, oneshot=None, look_target=4,
                                 snapshot_present=False, busy=True, bars_visible=True,
                                 animations=animations), "look")
        self.assertEqual(resolve(dragging=False, drag_dx=0, oneshot=None, look_target=None,
                                 snapshot_present=False, busy=True, bars_visible=True,
                                 animations=animations), "waiting")
        self.assertEqual(resolve(dragging=False, drag_dx=0, oneshot=None, look_target=None,
                                 snapshot_present=True, busy=True, bars_visible=True,
                                 animations=animations), "running")
        self.assertEqual(resolve(dragging=False, drag_dx=0, oneshot=None, look_target=None,
                                 snapshot_present=True, busy=False, bars_visible=True,
                                 animations=animations), "review")
        self.assertEqual(resolve(dragging=False, drag_dx=0, oneshot=None, look_target=None,
                                 snapshot_present=True, busy=False, bars_visible=False,
                                 animations=animations), "idle")
        self.assertEqual(resolve(dragging=False, drag_dx=0, oneshot=None, look_target=4,
                                 snapshot_present=False, busy=True, bars_visible=True,
                                 animations=animations, quota_enabled=False), "look")
        self.assertEqual(resolve(dragging=False, drag_dx=0, oneshot=None, look_target=None,
                                 snapshot_present=False, busy=True, bars_visible=True,
                                 animations=animations, quota_enabled=False), "idle")

    def test_frame_clock_preserves_remainder(self) -> None:
        steps, remainder = pet._frame_clock_steps(80, 40, 110)
        self.assertEqual(steps, 1)
        self.assertEqual(remainder, 10)

        steps, remainder = pet._frame_clock_steps(remainder, 100, 110)
        self.assertEqual(steps, 1)
        self.assertEqual(remainder, 0)

    def test_frame_clock_clamps_long_ui_pause(self) -> None:
        steps, remainder = pet._frame_clock_steps(0, 5000, 100)
        self.assertEqual(steps, pet.MAX_ANIM_ELAPSED_MS // 100)
        self.assertEqual(remainder, pet.MAX_ANIM_ELAPSED_MS % 100)

    def test_circular_step_uses_shortest_wraparound_path(self) -> None:
        self.assertEqual(pet._step_circular_index(15, 1), 0)
        self.assertEqual(pet._step_circular_index(0, 15), 15)
        self.assertEqual(pet._step_circular_index(5, 5), 5)

    def test_angular_distance_wraps_at_north(self) -> None:
        self.assertEqual(pet._angular_distance_degrees(359, 1), 2)
        self.assertEqual(pet._angular_distance_degrees(10, 350), 20)

    def test_look_direction_holds_near_a_sector_boundary(self) -> None:
        class PointerRoot:
            def __init__(self, heading: float, distance: float = 100) -> None:
                radians = math.radians(heading)
                self.px = 96 + math.sin(radians) * distance
                self.py = 104 - math.cos(radians) * distance

            def winfo_pointerx(self):
                return self.px

            def winfo_pointery(self):
                return self.py

            def winfo_rootx(self):
                return 0

            def winfo_rooty(self):
                return 0

        instance = pet.UsagePet.__new__(pet.UsagePet)
        instance._looks = [object()] * pet.LOOK_SECTORS
        instance._sprite_box = (0, 0, 192, 208)
        instance._anim = "look"
        instance._look_target = 0

        instance.root = PointerRoot(12)
        self.assertEqual(instance._look_index(), 0)

        instance.root = PointerRoot(15)
        self.assertEqual(instance._look_index(), 1)

    def test_look_distance_uses_enter_and_stay_hysteresis(self) -> None:
        class PointerRoot:
            def __init__(self, distance: float) -> None:
                self.distance = distance

            def winfo_pointerx(self):
                return 96

            def winfo_pointery(self):
                return 104 - self.distance

            def winfo_rootx(self):
                return 0

            def winfo_rooty(self):
                return 0

        instance = pet.UsagePet.__new__(pet.UsagePet)
        instance._looks = [object()] * pet.LOOK_SECTORS
        instance._sprite_box = (0, 0, 192, 208)
        instance.root = PointerRoot(40)
        instance._anim = "idle"
        instance._look_target = None
        self.assertIsNone(instance._look_index())

        instance._anim = "look"
        instance._look_target = 0
        self.assertEqual(instance._look_index(), 0)

    def test_pointer_look_beats_ambient_login_and_bubble_states(self) -> None:
        instance = pet.UsagePet.__new__(pet.UsagePet)
        instance._drag = None
        instance._oneshot = None
        instance._anims = {
            "idle": [object()],
            "waiting": [object()],
            "running": [object()],
            "review": [object()],
        }
        instance._look_target = None
        instance._look_index = lambda: 6
        instance.bars_visible = lambda: True

        for snap, busy in ((None, False), ({"status": "complete"}, True), ({}, False)):
            with self.subTest(snap=snap, busy=busy):
                instance.snap = snap
                instance._busy = busy
                self.assertEqual(instance._current_anim(), "look")
                self.assertEqual(instance._look_target, 6)

    def test_drag_and_oneshot_still_beat_pointer_look(self) -> None:
        instance = pet.UsagePet.__new__(pet.UsagePet)
        instance._anims = {
            "idle": [object()],
            "running-right": [object()],
            "waving": [object()],
        }
        instance._look_target = None
        instance._look_index = lambda: 4
        instance.snap = {}
        instance._busy = False
        instance.bars_visible = lambda: False

        instance._drag = (0, 0, 0, 0)
        instance._drag_dx = 1
        instance._oneshot = None
        self.assertEqual(instance._current_anim(), "running-right")

        instance._drag = None
        instance._oneshot = "waving"
        self.assertEqual(instance._current_anim(), "waving")

    def test_quota_fetch_oneshot_uses_low_and_healthy_thresholds(self) -> None:
        self.assertEqual(pet.quota_fetch_oneshot([19.9]), "failed")
        self.assertEqual(pet.quota_fetch_oneshot([5.0, 88.0]), "failed")
        self.assertEqual(pet.quota_fetch_oneshot([20.0]), None)
        self.assertEqual(pet.quota_fetch_oneshot([20.1]), "waiting")
        self.assertEqual(pet.quota_fetch_oneshot([72.0, 41.0]), "waiting")
        self.assertIsNone(pet.quota_fetch_oneshot([]))
        self.assertEqual(
            pet.quota_fetch_oneshot([], error=True, has_snap=True),
            "failed",
        )
        self.assertIsNone(pet.quota_fetch_oneshot([], error=True, has_snap=False))

    def test_idle_wave_due_after_five_minutes(self) -> None:
        self.assertFalse(pet.idle_wave_due(0.0, 299.9))
        self.assertTrue(pet.idle_wave_due(0.0, 300.0))
        self.assertFalse(pet.idle_wave_due(100.0, 399.9, idle_s=300.0))
        self.assertTrue(pet.idle_wave_due(100.0, 400.0, idle_s=300.0))

    def test_waving_oneshot_beats_loading_wait(self) -> None:
        instance = pet.UsagePet.__new__(pet.UsagePet)
        instance._drag = None
        instance._looks = []
        instance._look_target = None
        instance.snap = None
        instance._oneshot = "waving"
        instance._anims = {"waving": [object()], "waiting": [object()], "idle": [object()]}
        self.assertEqual(instance._current_anim(), "waving")
        instance._oneshot = None
        self.assertEqual(instance._current_anim(), "waiting")

    def test_all_quota_sources_disabled_keeps_desktop_pet_idle(self) -> None:
        instance = pet.UsagePet.__new__(pet.UsagePet)
        instance._drag = None
        instance._oneshot = None
        instance._looks = []
        instance._look_target = None
        instance.snap = None
        instance._busy = False
        instance.enabled = {key: False for key in pet.BUBBLE_ROWS}
        instance._anims = {
            "idle": [object()],
            "waiting": [object()],
            "running": [object()],
            "review": [object()],
        }
        instance._look_index = lambda: None
        instance.bars_visible = lambda: False
        self.assertFalse(pet.quota_sources_enabled(instance.enabled))
        self.assertEqual(instance._current_anim(), "idle")

    def test_all_quota_sources_disabled_skips_refresh_thread(self) -> None:
        instance = pet.UsagePet.__new__(pet.UsagePet)
        instance._busy = False
        instance._closing = False
        instance.enabled = {key: False for key in pet.BUBBLE_ROWS}
        with mock.patch.object(pet.threading, "Thread") as thread:
            instance.refresh_now()
        thread.assert_not_called()

    def test_module_reaction_does_not_interrupt_waving_or_drag(self) -> None:
        instance = pet.UsagePet.__new__(pet.UsagePet)
        instance._anims = {"waving": [object()], "failed": [object()], "waiting": [object()]}
        instance._anim = "waving"
        instance._frame = 2
        instance._frame_acc = 0.0
        instance._drag = None
        instance._oneshot = "waving"
        instance._play_module_reaction("failed")
        self.assertEqual(instance._oneshot, "waving")
        instance._oneshot = None
        instance._drag = (0, 0, 0, 0)
        instance._play_module_reaction("failed")
        self.assertIsNone(instance._oneshot)

    def test_raise_alarm_does_not_interrupt_waving_or_drag(self) -> None:
        instance = pet.UsagePet.__new__(pet.UsagePet)
        instance._anims = {"waving": [object()], "jumping": [object()]}
        instance._drag = None
        instance._oneshot = "waving"
        instance._closing = False
        instance._hover_open = False
        instance.info_panel = "quota"
        instance.available_panels = lambda: ("clock", "quota")
        instance._apply_layout = lambda: None
        instance._play_alarm_sound = lambda: None
        instance._show_alarm_banner = lambda: None
        instance._raise_alarm()
        self.assertEqual(instance._oneshot, "waving")
        self.assertEqual(instance.info_panel, "clock")
        self.assertTrue(instance._hover_open)
        instance._oneshot = None
        instance._drag = (0, 0, 0, 0)
        instance._raise_alarm()
        self.assertIsNone(instance._oneshot)

        instance._anims["alarm"] = [object()]
        instance._anim = "idle"
        instance._play_alarm_sound = mock.Mock()
        instance._show_alarm_banner = mock.Mock()
        instance._raise_alarm()
        instance._play_alarm_sound.assert_called_once()
        instance._show_alarm_banner.assert_called_once()
        self.assertEqual(instance._alarm_pulses, 0)
        instance._drag = None
        instance._oneshot = "settle"
        instance._play_alarm_pulse()
        self.assertEqual(instance._oneshot, "settle")
        instance._oneshot = None
        instance._play_alarm_pulse()
        self.assertEqual(instance._oneshot, "alarm")
        self.assertEqual(instance._alarm_pulses, 1)


if __name__ == "__main__":
    unittest.main()
