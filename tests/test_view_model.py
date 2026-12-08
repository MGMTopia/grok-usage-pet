from __future__ import annotations

import re
import unittest

from pet_view_model import (
    POOL_META,
    build_pools,
    cursor_extra,
    format_pool_pct,
    format_reset,
    pool_remainings,
    pool_tip_lines,
    remaining_bar_level,
    visible_quota_rows,
)


class PetViewModelTests(unittest.TestCase):
    def test_english_pool_copy_is_complete(self) -> None:
        pools = build_pools({}, language="en")
        self.assertEqual(pools["cm"]["title"], "Cursor")
        self.assertEqual(pools["cx"]["layers"][0]["label"], "5 hours")
        self.assertIn("Fetching…", pool_tip_lines(pools["sg"], fetching=True, language="en"))
        visible_copy = " ".join(
            str(pool.get(field) or "")
            for pool in pools.values()
            for field in ("title", "tag", "period")
        )
        self.assertIsNone(re.search(r"[\u3400-\u9fff]", visible_copy))

    def test_legacy_cursor_is_one_monthly_row_with_two_independent_meters(self) -> None:
        monthly = {
            "billing_cycle_end": "2030-01-02T00:00:00Z",
            "cursor_models": {"remaining_percent": 74},
            "other_models": {"remaining_percent": 22},
        }
        snap = {"cursor": {"cursor_monthly": monthly}}
        rows = visible_quota_rows(("sg", "bot", "cm", "om", "cx", "cl"), {"om": True}, snap)
        self.assertEqual(rows, ("cm", "cx", "cl"))
        pool = build_pools(snap)["cm"]
        self.assertEqual(pool["tag"], "月")
        self.assertEqual(format_pool_pct(pool), "74% / 22%")
        self.assertEqual(pool_remainings(pool), [74, 22])
        tip = pool_tip_lines(pool)
        self.assertIn("自有模型  74%", tip)
        self.assertIn("其他模型  22%", tip)
        self.assertEqual(sum(line.startswith("重置 ") for line in tip), 1)
        monthly.pop("other_models")
        self.assertEqual(format_pool_pct(build_pools(snap)["cm"]), "74% / —")

    def test_build_pools_handles_empty_snapshot(self) -> None:
        pools = build_pools(None)
        self.assertEqual(set(pools), {"sg", "bot", "cm", "om", "cx", "cl"})
        self.assertTrue(all(pool["remaining"] is None for pool in pools.values()))
        self.assertEqual(len(pools["cx"]["layers"]), 2)
        for key, meta in POOL_META.items():
            self.assertEqual(pools[key]["title"], meta["title"])
            self.assertEqual(pools[key]["tag"], meta["tag"])
            self.assertEqual(pools[key]["period"], meta["period"])

    def test_codex_layers_use_light_hour_and_dark_week(self) -> None:
        pools = build_pools(
            {
                "codex": {
                    "primary": {"remaining_percent": 19.0, "resets_at": "2030-01-01T05:00:00Z"},
                    "secondary": {"remaining_percent": 87.0, "resets_at": "2030-01-07T00:00:00Z"},
                }
            }
        )
        cx = pools["cx"]
        self.assertEqual(cx["title"], "Codex")
        self.assertEqual(cx["remaining"], 19.0)
        self.assertEqual(format_pool_pct(cx), "19%  87%")
        self.assertEqual(pool_remainings(cx), [19.0, 87.0])
        hour, week = cx["layers"]
        self.assertEqual(hour["label"], "5小时")
        self.assertEqual(hour["tone"], "light")
        self.assertEqual(hour["remaining"], 19.0)
        self.assertEqual(week["label"], "周额度")
        self.assertEqual(week["tone"], "dark")
        self.assertEqual(week["remaining"], 87.0)
        self.assertEqual(cx["period"], "5小时 + 周额度")
        self.assertIn("5小时同其它条 · 周额度略深", cx["extra"])
        tip = pool_tip_lines(cx)
        self.assertEqual(tip[0], "Codex")
        self.assertEqual(tip[1], "5小时 + 周额度")
        self.assertEqual(cx["tag"], "5h+周")
        self.assertEqual(tip[2], "19%  87%")

    def test_claude_layers_match_codex_and_keep_model_detail(self) -> None:
        pools = build_pools(
            {
                "claude": {
                    "plan_type": "max",
                    "primary": {"remaining_percent": 40.0, "resets_at": "2030-01-01T05:00:00Z"},
                    "secondary": {"remaining_percent": 70.0, "resets_at": "2030-01-07T00:00:00Z"},
                    "models": {"opus": {"remaining_percent": 55.0}},
                    "extra_usage_percent": 12.0,
                }
            }
        )
        claude = pools["cl"]
        self.assertEqual(claude["title"], "Claude")
        self.assertEqual(claude["remaining"], 40.0)
        self.assertEqual(format_pool_pct(claude), "40%  70%")
        hour, week = claude["layers"]
        self.assertEqual(hour["tone"], "light")
        self.assertEqual(week["tone"], "dark")
        self.assertIn("Opus 周 55%", claude["extra"])
        self.assertIn("额外用量已用 12%", claude["extra"])
        english = build_pools(
            {"claude": {"models": {"opus": {"remaining_percent": 55.0}}, "extra_usage_percent": 12}},
            language="en",
        )["cl"]
        self.assertIn("Opus weekly 55%", english["extra"])
        self.assertIn("Extra usage 12% used", english["extra"])

    def test_cursor_money_values_accept_numeric_strings(self) -> None:
        monthly = {
            "included_limit_cents": "2000",
            "included_used_cents": "125",
            "other_models": {},
        }
        extra = cursor_extra(monthly, "other_models")
        self.assertIn("Cursor 套餐账单：$1.25 / $20.00", extra)
        self.assertFalse(any(line.startswith("按量付费") for line in extra))
        self.assertFalse(any("On-Demand" in line or "display_message" in line for line in extra))

    def test_absent_or_invalid_reset_does_not_guess_a_time(self) -> None:
        for value in (None, 123, "not-a-date", "2030-01-01T00:00:00"):
            with self.subTest(value=value):
                self.assertEqual(format_reset(value), ("重置时间未知", ""))
        self.assertTrue(format_reset("2030-01-01T00:00:00Z")[0].startswith("重置 "))

    def test_retained_reading_is_marked_without_marking_other_provider(self) -> None:
        snap = {
            "remaining_percent": 60,
            "codex": {"primary": {"remaining_percent": 20}},
            "sources": {"grok": {"status": "ok", "retained": True}},
        }
        pools = build_pools(snap)
        self.assertEqual(format_pool_pct(pools["sg"]), "~60%")
        self.assertIn("上次成功读数（~）", pool_tip_lines(pools["sg"]))
        self.assertEqual(format_pool_pct(pools["cx"]), "20%  …")
        self.assertEqual(format_pool_pct(build_pools(snap, cached=True)["cx"]), "~20%  …")

    def test_no_legacy_allowance_does_not_display_free_spend_or_disabled_billing(self) -> None:
        monthly = {"included_limit_cents": 2000, "included_used_cents": None, "on_demand_allowed": None}
        self.assertEqual(cursor_extra(monthly, "other_models"), [])
        monthly["on_demand_allowed"] = False
        self.assertEqual(cursor_extra(monthly, "other_models"), ["按量付费 关"])

    def test_remaining_bar_level_matches_animation_thresholds(self) -> None:
        self.assertEqual(remaining_bar_level(0), "low")
        self.assertEqual(remaining_bar_level(19.9), "low")
        self.assertEqual(remaining_bar_level(20), "mid")
        self.assertEqual(remaining_bar_level(49.9), "mid")
        self.assertEqual(remaining_bar_level(50), "ok")
        self.assertEqual(remaining_bar_level(100), "ok")

    def test_remaining_bar_fill_tints_codex_layers(self) -> None:
        import pet

        ui = {"bar_ok": "#00aa00", "bar_mid": "#cccc00", "bar_low": "#cc0000"}
        self.assertEqual(pet.remaining_bar_fill(80, ui), "#00aa00")
        self.assertEqual(pet.remaining_bar_fill(10, ui), "#cc0000")
        self.assertEqual(pet.remaining_bar_fill(80, ui, tone="light"), "#00aa00")
        dark = pet.remaining_bar_fill(80, ui, tone="dark")
        self.assertNotEqual(dark, "#00aa00")
        self.assertTrue(dark.lower().startswith("#"))


if __name__ == "__main__":
    unittest.main()
