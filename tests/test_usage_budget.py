import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

import pet
from pet_settings import normalize_usage_settings
from usage_budget import budget_level, crossed_levels, remember_levels


class UsageBudgetTests(unittest.TestCase):
    def test_thresholds_are_exact_and_jump_can_cross_both(self):
        self.assertEqual([budget_level(total, 101) for total in (80, 81, 100, 101)], [0, 80, 80, 100])
        self.assertEqual(crossed_levels({"limit": 100}, "2026-12-10", 120), (80, 100))
        self.assertEqual(crossed_levels({}, "2026-12-10", 120), ())

    def test_saved_reminders_survive_restart_and_reset_for_new_day(self):
        budget = remember_levels({"limit": 100}, "2026-12-10", (80,))
        restored = normalize_usage_settings({"budget": budget})["budget"]
        self.assertEqual(crossed_levels(restored, "2026-12-10", 99), ())
        self.assertEqual(crossed_levels(restored, "2026-12-10", 100), (100,))
        self.assertEqual(crossed_levels(restored, "2026-12-11", 100), (80, 100))
        self.assertNotIn("budget", normalize_usage_settings({"budget": {
            "limit": True, "muted_day": "bad", "notified": {"2026-12-10": 50},
        }}))

    def app(self):
        app = pet.UsagePet.__new__(pet.UsagePet)
        app.usage_state = {"enabled": True, "day_start": 4, "budget": {"limit": 100}}
        app._usage_budget_pending = app._usage_budget_notice = None
        app._usage_budget_day = Mock(return_value="2026-12-10")
        app._play_module_reaction = Mock()
        app.persist = Mock()
        app.draw = Mock()
        app._drag = None
        app._oneshot = None
        return app

    def view(self, total, *, day=10, pending=False):
        return SimpleNamespace(scan=SimpleNamespace(pending=pending), has_data=True,
                               days=((date(2026, 12, day), total),), today=total)

    def test_alert_waits_for_drag_and_interaction_only_then_records_it(self):
        app = self.app()
        app._collect_usage_budget(self.view(80, pending=True))
        self.assertIsNone(app._usage_budget_pending)
        app._collect_usage_budget(self.view(80, day=9))
        self.assertIsNone(app._usage_budget_pending)
        app._drag = (1, 2)
        app._collect_usage_budget(self.view(80))
        app._deliver_usage_budget()
        app._play_module_reaction.assert_not_called()
        app.persist.assert_not_called()
        app._drag = None
        app._oneshot = "waving"
        app._deliver_usage_budget()
        app._play_module_reaction.assert_not_called()
        app._oneshot = None
        app._deliver_usage_budget()
        app._play_module_reaction.assert_called_once_with("jumping")
        self.assertEqual(app._usage_budget_notice[1], (80,))
        self.assertEqual(app.usage_state["budget"]["notified"], {"2026-12-10": 80})
        app._collect_usage_budget(self.view(99))
        self.assertIsNone(app._usage_budget_pending)
        app._collect_usage_budget(self.view(100))
        app._deliver_usage_budget()
        self.assertEqual(app._usage_budget_notice[1], (100,))

    def test_mute_records_thresholds_silently_and_expires_on_day_boundary(self):
        app = self.app()
        app._toggle_usage_budget_mute()
        app._collect_usage_budget(self.view(110))
        app._deliver_usage_budget()
        app._play_module_reaction.assert_not_called()
        self.assertIsNone(app._usage_budget_notice)
        self.assertEqual(app.usage_state["budget"]["notified"], {"2026-12-10": 100})
        app._usage_budget_day.return_value = "2026-12-11"
        app._collect_usage_budget(self.view(110, day=11))
        app._deliver_usage_budget()
        app._play_module_reaction.assert_called_once_with("jumping")
        self.assertEqual(app._usage_budget_notice[1], (80, 100))
