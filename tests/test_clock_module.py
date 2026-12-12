from __future__ import annotations

import unittest
from datetime import datetime

import clock_module
from pet_settings import normalize_state


class ClockModuleTests(unittest.TestCase):
    def test_time_and_timer_rows_follow_enabled_flags(self) -> None:
        rows = clock_module.clock_rows(
            {"time": True, "timer": False},
            {},
            now=1_700_000_000.0,
            moment=datetime(2026, 9, 10, 21, 4, 8),
        )
        self.assertIn("clk", rows)
        self.assertNotIn("tmr", rows)
        self.assertEqual(rows["clk"]["value_text"], "21:04:08")
        self.assertEqual(clock_module.visible_clock_rows({"time": True, "timer": False}), ("clk",))
        self.assertEqual(clock_module.visible_clock_rows({}), ())

    def test_toggle_timer_accumulates_and_reset_clears(self) -> None:
        state = clock_module.toggle_timer({}, 100.0)
        self.assertTrue(state["timer_running"])
        paused = clock_module.toggle_timer(state, 112.5)
        self.assertFalse(paused["timer_running"])
        self.assertEqual(paused["timer_accumulated_ms"], 12500.0)
        self.assertEqual(clock_module.format_elapsed(12500), "00:12")
        resumed = clock_module.toggle_timer(paused, 200.0)
        later = clock_module.timer_elapsed_ms(resumed, 205.0)
        self.assertEqual(later, 17500.0)
        cleared = clock_module.reset_timer(resumed)
        self.assertFalse(cleared["timer_running"])
        self.assertEqual(cleared["timer_accumulated_ms"], 0.0)

    def test_legacy_settings_gain_clock_defaults_without_touching_quota(self) -> None:
        state = normalize_state({"enabled": {"sg": False, "bot": True, "cm": True, "om": True, "cx": True}})
        self.assertFalse(state["enabled"]["sg"])
        self.assertNotIn("time", state["enabled"])
        self.assertTrue(state["modules"]["clock"]["enabled"]["time"])
        self.assertTrue(state["modules"]["clock"]["enabled"]["timer"])

    def test_clock_panel_view_uses_weekday_and_labels(self) -> None:
        view = clock_module.clock_panel_view(
            {"time": True, "timer": True},
            {"timer_running": False, "timer_accumulated_ms": 0},
            now=1_700_000_000.0,
            moment=datetime(2026, 9, 10, 21, 4, 8),
        )
        self.assertEqual(view["weekday"], "周四")
        self.assertEqual(view["date"], "9月10日")
        self.assertEqual(view["hours"], "21")
        self.assertEqual(view["minutes"], "04")
        self.assertEqual(view["seconds"], "08")
        self.assertEqual(view["caption"], "本地时间")
        self.assertEqual(view["timer_caption"], "倒计时")
        self.assertEqual(view["timer_status"], "待开始")
        self.assertEqual(view["toggle_label"], "开始")
        self.assertEqual(view["timer_text"], "05:00")
        self.assertFalse(view["timer_ringing"])
        self.assertTrue(clock_module.clock_panel_available({"time": True, "timer": False}))
        self.assertFalse(clock_module.clock_panel_available({}))

    def test_legacy_state_keeps_quota_panel_by_default(self) -> None:
        state = normalize_state({"skin": "original"})
        self.assertEqual(state["info_panel"], "quota")
        self.assertEqual(state["interaction"]["info_panel"], "quota")

    def test_countdown_reaches_zero_and_rings(self) -> None:
        state = clock_module.set_countdown_minutes({}, 1)
        self.assertEqual(state["timer_mode"], "countdown")
        self.assertEqual(state["countdown_ms"], 60_000)
        started = clock_module.toggle_timer(state, 10.0)
        later = clock_module.advance_timer(started, 10.0 + 61)
        self.assertTrue(later["timer_ringing"])
        self.assertFalse(later["timer_running"])
        ringing_view = clock_module.clock_panel_view(
            {"time": False, "timer": True},
            later,
            now=80.0,
        )
        self.assertEqual(ringing_view["timer_status"], "时间到")
        self.assertTrue(ringing_view["timer_ringing"])
        self.assertEqual(ringing_view["toggle_label"], "关掉")
        dismissed = clock_module.toggle_timer(later, 80.0)
        self.assertFalse(dismissed["timer_ringing"])
        hour, minute, second = clock_module.alarm_hand_angles(0, 15_000, countdown=True)
        self.assertEqual(second, 90.0)
        self.assertEqual(minute, 1.5)

    def test_clock_module_never_requests_network_refresh(self) -> None:
        module = clock_module.ClockModule()
        self.assertFalse(module.wants_refresh({"time": True, "timer": True}))
        self.assertTrue(module.refresh().ok)


class _RecordingCanvas:
    """Collects every coordinate a clock drawing uses."""

    def __init__(self) -> None:
        self.points: list[tuple[float, float]] = []

    def __getattr__(self, name):
        if not name.startswith("create_"):
            raise AttributeError(name)

        def create(*coords, **_options):
            flat = [float(v) for v in coords]
            self.points.extend(zip(flat[0::2], flat[1::2]))
            return len(self.points)

        return create


class AlarmClockStyleTests(unittest.TestCase):
    def test_clock_style_follows_theme_and_legacy_decoration(self) -> None:
        import pet

        self.assertEqual(pet.resolve_theme({"preset": "tech"})["clock_style"], "circuit")
        self.assertEqual(pet.resolve_theme({"preset": "soft"})["clock_style"], "bow")
        self.assertEqual(pet.resolve_theme({"decoration": "none"})["clock_style"], "plain")
        self.assertEqual(pet.resolve_theme({"decoration": "none", "clockStyle": "crt"})["clock_style"], "crt")
        self.assertEqual(pet.resolve_theme({"decoration": "none", "clockStyle": "sundial"})["clock_style"], "plain")

    def test_every_shipped_skin_has_its_own_clock(self) -> None:
        import pet

        styles = {}
        for manifest in sorted(pet.SKINS_DIR.glob("*/pet.json")):
            styles[manifest.parent.name] = pet.resolve_theme(pet.load_skin_spec(manifest.parent.name)["theme"])["clock_style"]
        self.assertNotIn("plain", styles.values(), styles)
        self.assertEqual(len(set(styles.values())), len(styles), styles)

    def test_clock_drawings_stay_inside_the_dial_slot(self) -> None:
        import clock_panel
        import pet

        cx, cy, radius = 100.0, 100.0, 24
        for skin in ("original", "megumi-kato", "crt-crab", "chujiu", "lizhu"):
            ui = pet.resolve_theme(pet.load_skin_spec(skin)["theme"])
            for ringing in (False, True):
                view = {"timer_mode": "countdown", "progress": 0.6, "timer_ringing": ringing,
                        "hour_deg": 30, "minute_deg": 200, "second_deg": 300}
                canvas = _RecordingCanvas()
                clock_panel._draw_alarm_clock(canvas, cx, cy, radius, ui, view, tick=3)
                xs = [x for x, _ in canvas.points]
                ys = [y for _, y in canvas.points]
                with self.subTest(skin=skin, ringing=ringing):
                    self.assertTrue(canvas.points)
                    # Status text starts 41 px right of the dial; mode buttons end 45 px above it.
                    self.assertLessEqual(max(xs), cx + 6 + 34, skin)
                    self.assertGreaterEqual(min(xs), cx - 6 - 35, skin)
                    self.assertGreaterEqual(min(ys), cy - 44, skin)
                    if skin == "lizhu":
                        # First preset starts at y + 99, 22 px below the dial origin.
                        self.assertLess(max(ys) + 1, cy + 22)


if __name__ == "__main__":
    unittest.main()
