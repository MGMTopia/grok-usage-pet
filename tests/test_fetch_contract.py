from __future__ import annotations

import atexit
import base64
import json
import os
import shutil
import sys
import tempfile
import unittest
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

import fetch_usage as fu  # noqa: E402
import pet  # noqa: E402
from pet_settings import SETTINGS_SCHEMA  # noqa: E402
from quota_module import QuotaModule  # noqa: E402

# This machine may have a fresh Claude Desktop usage history. Keep contract
# tests on the mocked provider instead of that local file.
_NO_CLAUDE_DESKTOP = mock.patch.object(fu, "claude_desktop_dir", return_value=None)
_NO_CLAUDE_DESKTOP.start()
# Nor the Grok Bot app's cached reading on this machine.
_NO_GROK_BOT_CACHE = mock.patch.object(fu, "_grok_bot_cache_dir", return_value=Path(_IMPORT_ROOT) / "no-grok-bot")
_NO_GROK_BOT_CACHE.start()


def cursor_result(*, status: str = fu.SOURCE_OK) -> dict:
    return {
        "source_status": status,
        "grok_bot": {
            "used_percent": 25.0 if status == fu.SOURCE_OK else None,
            "remaining_percent": 75.0 if status == fu.SOURCE_OK else None,
            "resets_at": "2030-01-01T00:00:00Z",
        },
        "cursor_monthly": {
            "cursor_models": {"remaining_percent": None},
            "other_models": {"remaining_percent": None},
        },
        "errors": None,
    }


def billing_result() -> dict:
    return {
        "config": {
            "creditUsagePercent": 20,
            "currentPeriod": {"end": "2030-01-01T00:00:00Z"},
            "productUsage": [],
        }
    }


class DataDirectoryMigrationTests(unittest.TestCase):
    def test_legacy_state_is_copied_without_overwriting_newer_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            legacy = base / "GrokUsagePetKawaii"
            destination = base / "GrokUsagePet"
            legacy.mkdir()
            destination.mkdir()
            (legacy / "pet_state.json").write_text('{"skin":"megumi-kato"}', encoding="utf-8")
            (legacy / "usage.json").write_text('{"status":"partial"}', encoding="utf-8")
            (destination / "usage.json").write_text('{"status":"complete"}', encoding="utf-8")

            fu._migrate_legacy_data(base, destination)

            self.assertIn("megumi-kato", (destination / "pet_state.json").read_text(encoding="utf-8"))
            self.assertIn("complete", (destination / "usage.json").read_text(encoding="utf-8"))
            self.assertFalse((destination / "pet.lock").exists())


class SnapshotContractTests(unittest.TestCase):
    def test_legacy_grok_distinguishes_missing_usage_from_an_explicit_zero(self) -> None:
        for config, remaining in (
            (None, None),
            ({"currentPeriod": {"end": "2030-01-01T00:00:00Z"}}, None),
            ({"creditUsagePercent": "NaN"}, None),
            ({"creditUsagePercent": False}, None),
            ({"creditUsagePercent": 0}, 100.0),
        ):
            with (
                self.subTest(config=config),
                mock.patch.object(fu, "load_token", return_value=("token", {})),
                mock.patch.object(fu, "get_json", side_effect=[
                    {"config": config}, {"subscription_tier_display": "SuperGrok"}
                ]),
                mock.patch.object(fu, "fetch_cursor", return_value=None),
                mock.patch.object(fu, "fetch_codex", return_value=None),
                mock.patch.object(fu, "fetch_claude", return_value=None),
            ):
                snap = fu.snapshot()
                self.assertEqual(snap["remaining_percent"], remaining)
                self.assertTrue(fu.snapshot_updates_display(snap))
                self.assertEqual(fu.snapshot_is_usable(snap), remaining is not None)
                if remaining is None:
                    self.assertIsNone(snap["period"]["end"])
                    self.assertEqual(pet.build_pools(snap)["sg"]["value_text"], "暂不可用")

    def test_unified_cursor_does_not_hide_a_separate_legacy_grok_account(self) -> None:
        def cursor_rpc(_token, name):
            return {
                "GetPlanInfo": {"planInfo": {"planName": "The X Subscription — Premium"}},
                "GetSandUsageStatus": {"usagePercent": 20},
                "GetCurrentPeriodUsage": {"planUsage": {"autoPercentUsed": 10, "apiPercentUsed": 5}},
                "GetHardLimit": {},
            }[name]

        with (
            mock.patch.object(fu, "load_cursor_token", return_value={"token": "fixture"}),
            mock.patch.object(fu, "cursor_rpc", side_effect=cursor_rpc),
            mock.patch.object(fu, "load_token", return_value=("fixture", {})),
            mock.patch.object(fu, "get_json", side_effect=[
                billing_result(), {"subscription_tier_display": "SuperGrok"}
            ]),
            mock.patch.object(fu, "fetch_codex", return_value=None),
            mock.patch.object(fu, "fetch_claude", return_value=None),
        ):
            snap = fu.snapshot()
        app = pet.UsagePet.__new__(pet.UsagePet)
        app.snap = snap
        app.enabled = {"sg": True, "om": True, "bot": False}
        self.assertEqual(app.visible_rows(), ("sg", "cm", "cx", "cl"))
        pools = pet.build_pools(snap, language="en")
        self.assertEqual(pools["sg"]["remaining"], 80.0)
        self.assertEqual(pools["cm"]["title"], "X Subscription")
        self.assertIsNone(pools["cm"]["remaining"])
        self.assertIsNone(pools["bot"]["remaining"])

    def test_unified_grok_clears_a_stale_meter_even_without_other_quota(self) -> None:
        with (
            mock.patch.object(fu, "load_token", return_value=("fixture", {})),
            mock.patch.object(fu, "get_json", side_effect=[
                billing_result(), {"subscription_tier_display": "The X Subscription"}
            ]),
            mock.patch.object(fu, "fetch_cursor", return_value=None),
            mock.patch.object(fu, "fetch_codex", return_value=None),
            mock.patch.object(fu, "fetch_claude", return_value=None),
            tempfile.TemporaryDirectory() as directory,
            mock.patch.object(fu, "data_dir", return_value=Path(directory)),
        ):
            root = Path(directory)
            (root / "usage.json").write_text('{"remaining_percent": 88}', encoding="utf-8")
            result = QuotaModule().refresh({"sg": True})
            self.assertFalse(result.ok)
            self.assertIsNotNone(result.snapshot)
            disk = json.loads((root / "usage.json").read_text(encoding="utf-8"))
            self.assertIsNone(disk["remaining_percent"])
            self.assertEqual(pet.build_pools(result.snapshot)["sg"]["title"], "X Subscription")
            app = pet.UsagePet.__new__(pet.UsagePet)
            app.snap = {"remaining_percent": 88}
            app.language = "zh-CN"
            app.enabled = {}
            app._apply_layout = mock.Mock()
            app.draw = mock.Mock()
            app._play_module_reaction = mock.Mock()
            app._apply_fetch_result(result.snapshot, result.error)
            self.assertIsNone(pet.build_pools(app.snap)["sg"]["remaining"])

    def test_grok_only_is_partial_and_usable(self) -> None:
        def get_json(url: str, _token: str) -> dict:
            if url == fu.BILLING_URL:
                return billing_result()
            return {"subscription_tier_display": "SuperGrok"}

        with (
            mock.patch.object(fu, "load_token", return_value=("token", {})),
            mock.patch.object(fu, "get_json", side_effect=get_json),
            mock.patch.object(fu, "fetch_cursor", return_value=None),
            mock.patch.object(fu, "fetch_codex", return_value=None),
            mock.patch.object(fu, "fetch_claude", return_value=None),
        ):
            snap = fu.snapshot()

        self.assertEqual(snap["status"], fu.STATUS_COMPLETE)
        self.assertEqual(snap["sources"]["grok"]["status"], fu.SOURCE_OK)
        self.assertEqual(snap["sources"]["cursor"]["status"], fu.SOURCE_UNAVAILABLE)
        self.assertEqual(snap["sources"]["codex"]["status"], fu.SOURCE_UNAVAILABLE)
        self.assertEqual(snap["sources"]["claude"]["status"], fu.SOURCE_UNAVAILABLE)
        self.assertTrue(fu.snapshot_is_usable(snap))
        self.assertEqual(fu.exit_code_for_snapshot(snap), 0)

    def test_cursor_only_is_complete_when_other_sources_are_absent(self) -> None:
        with (
            mock.patch.object(fu, "load_token", side_effect=RuntimeError("未找到 Grok 登录")),
            mock.patch.object(fu, "fetch_cursor", return_value=cursor_result()),
            mock.patch.object(fu, "fetch_codex", return_value=None),
            mock.patch.object(fu, "fetch_claude", return_value=None),
        ):
            snap = fu.snapshot()

        self.assertEqual(snap["status"], fu.STATUS_COMPLETE)
        self.assertEqual(snap["sources"]["grok"]["status"], fu.SOURCE_UNAVAILABLE)
        self.assertEqual(snap["sources"]["cursor"]["status"], fu.SOURCE_OK)
        self.assertEqual(fu.exit_code_for_snapshot(snap), 0)

    def test_no_sources_is_failed(self) -> None:
        with (
            mock.patch.object(fu, "load_token", side_effect=RuntimeError("未找到 Grok 登录")),
            mock.patch.object(fu, "fetch_cursor", return_value=None),
            mock.patch.object(fu, "fetch_codex", return_value=None),
            mock.patch.object(fu, "fetch_claude", return_value=None),
        ):
            snap = fu.snapshot()

        self.assertEqual(snap["status"], fu.STATUS_FAILED)
        self.assertFalse(fu.snapshot_is_usable(snap))
        self.assertEqual(fu.exit_code_for_snapshot(snap), 1)
        self.assertNotIn("remaining 0%", fu.one_line(snap))

    def test_disabled_legacy_sources_do_not_read_credentials_or_query_usage(self) -> None:
        with (
            mock.patch.object(fu, "grok_auth_file") as grok,
            mock.patch.object(fu, "load_token") as token,
            mock.patch.object(fu, "fetch_cursor") as cursor,
            mock.patch.object(fu, "fetch_codex", return_value=None),
            mock.patch.object(fu, "fetch_claude", return_value=None),
        ):
            snap = fu.snapshot(include_grok=False, include_cursor=False)
        grok.assert_not_called()
        token.assert_not_called()
        cursor.assert_not_called()
        self.assertEqual(snap["sources"]["grok"], {"status": fu.SOURCE_UNAVAILABLE})
        self.assertEqual(snap["sources"]["cursor"], {"status": fu.SOURCE_UNAVAILABLE})

    def test_cli_refresh_respects_saved_legacy_opt_in(self) -> None:
        with (
            tempfile.TemporaryDirectory() as directory,
            mock.patch.object(fu, "data_dir", return_value=Path(directory)),
            mock.patch.object(fu, "snapshot", return_value={"status": "failed"}) as fetch,
        ):
            fu.fetch_once(quiet=True)
            fetch.assert_called_once_with(include_grok=False, include_cursor=False)
            fetch.reset_mock()
            (Path(directory) / "pet_state.json").write_text(
                json.dumps({"schema": SETTINGS_SCHEMA, "enabled": {"bot": True}}), encoding="utf-8"
            )
            fu.fetch_once(quiet=True)
            fetch.assert_called_once_with(include_grok=False, include_cursor=True)

    def test_fetch_once_does_not_print_private_usage_data(self) -> None:
        private = {
            "status": fu.STATUS_COMPLETE,
            "plan": "private-plan",
            "remaining_percent": 42,
            "errors": {"grok": "private-provider-error"},
        }
        with (
            mock.patch.object(fu, "snapshot", return_value=private),
            mock.patch.object(fu, "write_snapshot", return_value=True),
            mock.patch("builtins.print") as printer,
        ):
            self.assertIs(fu.fetch_once(), private)

        rendered = " ".join(str(arg) for call in printer.call_args_list for arg in call.args)
        self.assertEqual(rendered, "updated local usage snapshot")
        self.assertNotIn("private", rendered)

    def test_diagnostics_redact_credentials_queries_and_newlines(self) -> None:
        github_token = "ghp_" + ("a" * 26)
        diagnostic = (
            "Authorization: Bearer abcdefghijklmnopqrstuvwxyz "
            "refresh_token=refresh-secret-value "
            "https://service.example/path?token=query-secret\n"
            + github_token
        )
        rendered = fu.redact_sensitive_text(diagnostic)
        self.assertNotIn(github_token, rendered)
        self.assertNotIn("refresh-secret-value", rendered)
        self.assertNotIn("query-secret", rendered)
        self.assertNotIn("\n", rendered)
        self.assertIn("[redacted]", rendered)

    def test_service_text_is_bounded_and_redacts_email(self) -> None:
        rendered = fu.bounded_service_text("contact person@example.com " + ("x" * 500), limit=80)
        self.assertIsNotNone(rendered)
        self.assertNotIn("person@example.com", rendered)
        self.assertLessEqual(len(rendered), 80)
        self.assertIsNone(fu.bounded_service_text({"unexpected": "shape"}))

    def test_provider_failures_do_not_copy_tokens_into_snapshot(self) -> None:
        canary = "opaque-provider-token-canary"
        with (
            mock.patch.object(fu, "load_token", return_value=(canary, {})),
            mock.patch.object(fu, "get_json", side_effect=TimeoutError("offline")),
            mock.patch.object(fu, "fetch_cursor", return_value=None),
            mock.patch.object(fu, "fetch_codex", return_value=None),
            mock.patch.object(fu, "fetch_claude", return_value=None),
        ):
            snap = fu.snapshot()
        self.assertNotIn(canary, json.dumps(snap, ensure_ascii=False))

    def test_provider_exception_text_redacts_bearer_token_canary(self) -> None:
        canary = "provider-secret-" + ("z" * 24)
        with (
            mock.patch.object(fu, "load_token", return_value=(canary, {})),
            mock.patch.object(
                fu,
                "get_json",
                side_effect=RuntimeError(f"Authorization: Bearer {canary}"),
            ),
            mock.patch.object(fu, "fetch_cursor", return_value=None),
            mock.patch.object(fu, "fetch_codex", return_value=None),
            mock.patch.object(fu, "fetch_claude", return_value=None),
        ):
            snap = fu.snapshot()

        self.assertNotIn(canary, json.dumps(snap, ensure_ascii=False))
        self.assertIn("[redacted]", snap["errors"]["grok"])

    def test_failed_summary_omits_private_provider_errors(self) -> None:
        snap = {
            "status": fu.STATUS_FAILED,
            "errors": {"grok": "private-provider-error"},
        }
        self.assertEqual(fu.one_line(snap), "usage unavailable")

    def test_both_sources_are_complete_even_if_optional_settings_fail(self) -> None:
        def get_json(url: str, _token: str) -> dict:
            if url == fu.BILLING_URL:
                return billing_result()
            raise TimeoutError("settings timeout")

        with (
            mock.patch.object(fu, "load_token", return_value=("token", {})),
            mock.patch.object(fu, "get_json", side_effect=get_json),
            mock.patch.object(fu, "fetch_cursor", return_value=cursor_result()),
            mock.patch.object(fu, "fetch_codex", return_value=None),
            mock.patch.object(fu, "fetch_claude", return_value=None),
        ):
            snap = fu.snapshot()

        self.assertEqual(snap["status"], fu.STATUS_COMPLETE)
        self.assertIn("grok_settings", snap["errors"])

    def test_cursor_rpc_total_failure_is_error_not_unavailable(self) -> None:
        with (
            mock.patch.object(fu, "load_cursor_token", return_value={"token": "cursor-token"}),
            mock.patch.object(fu, "cursor_rpc", side_effect=TimeoutError("offline")),
        ):
            result = fu.fetch_cursor()

        self.assertIsNotNone(result)
        self.assertEqual(result["source_status"], fu.SOURCE_ERROR)
        self.assertTrue(result["errors"])


class CursorStoredTokenTests(unittest.TestCase):
    def test_plaintext_cursor_token_is_not_decrypted(self) -> None:
        db = Path("C:/unused/Cursor/User/globalStorage/state.vscdb")
        with mock.patch.object(fu, "_cursor_os_crypt_key") as key_reader:
            revealed = fu.reveal_cursor_stored_token("legacy-session-token", db)
        self.assertEqual(revealed, "legacy-session-token")
        key_reader.assert_not_called()

    def test_safe_storage_blob_is_decrypted_with_local_state_key(self) -> None:
        db = Path("C:/unused/Cursor/User/globalStorage/state.vscdb")
        nonce = b"n" * 12
        cipher = b"c" * 20
        stored = fu.CURSOR_SAFE_STORAGE_PREFIX + base64.b64encode(
            b"v10" + nonce + cipher
        ).decode("ascii")
        with (
            mock.patch.object(fu.os, "name", "nt"),
            mock.patch.object(fu, "_cursor_os_crypt_key", return_value=b"k" * 32) as key_reader,
            mock.patch.object(fu, "_windows_aes_gcm_decrypt", return_value=b"usable-token") as decrypt,
        ):
            revealed = fu.reveal_cursor_stored_token(stored, db)
        self.assertEqual(revealed, "usable-token")
        key_reader.assert_called_once_with(db)
        self.assertEqual(decrypt.call_args.args[1], nonce)
        self.assertEqual(decrypt.call_args.args[2], cipher)

    def test_decrypt_failure_hides_stored_secret(self) -> None:
        db = Path("C:/unused/Cursor/User/globalStorage/state.vscdb")
        secret = "cursor-safe-storage-secret-value"
        stored = fu.CURSOR_SAFE_STORAGE_PREFIX + base64.b64encode(
            b"v10" + (b"n" * 12) + (b"c" * 20)
        ).decode("ascii")
        with (
            mock.patch.object(fu.os, "name", "nt"),
            mock.patch.object(fu, "_cursor_os_crypt_key", return_value=b"k" * 32),
            mock.patch.object(fu, "_windows_aes_gcm_decrypt", side_effect=OSError(secret)),
        ):
            with self.assertRaises(RuntimeError) as caught:
                fu.reveal_cursor_stored_token(stored, db)
        message = str(caught.exception)
        self.assertNotIn(secret, message)
        self.assertNotIn(stored, message)
        self.assertIn("无法解密", message)

    def test_unknown_encryption_does_not_read_the_key_or_call_rpc(self) -> None:
        db = Path("C:/unused/Cursor/User/globalStorage/state.vscdb")
        stored = fu.CURSOR_SAFE_STORAGE_PREFIX + base64.b64encode(b"v20" + (b"x" * 40)).decode("ascii")
        with mock.patch.object(fu.os, "name", "nt"), mock.patch.object(fu, "_cursor_os_crypt_key") as key_reader:
            with self.assertRaises(RuntimeError) as caught:
                fu.reveal_cursor_stored_token(stored, db)
        key_reader.assert_not_called()
        self.assertIn("无法识别", str(caught.exception))

        with (
            mock.patch.object(fu, "load_cursor_token", side_effect=RuntimeError("Cursor 登录使用了无法识别的加密格式")),
            mock.patch.object(fu, "cursor_rpc") as rpc,
        ):
            result = fu.fetch_cursor()
        rpc.assert_not_called()
        self.assertEqual(result["source_status"], fu.SOURCE_ERROR)
        self.assertIn("无法识别", result["errors"]["cursor"])


class CodexContractTests(unittest.TestCase):
    def test_missing_codex_login_is_unavailable(self) -> None:
        self.assertIsNone(fu.fetch_codex())

    def test_api_key_mode_has_no_percent_pool(self) -> None:
        with mock.patch.object(fu, "load_codex_auth", return_value={"mode": "apikey"}):
            result = fu.fetch_codex()
        self.assertEqual(result["source_status"], fu.SOURCE_UNAVAILABLE)
        self.assertIsNone(result["primary"]["remaining_percent"])
        dumped = json.dumps(result)
        self.assertNotIn("access_token", dumped)
        self.assertNotIn("refresh_token", dumped)

    def test_codex_windows_map_to_remaining_percent(self) -> None:
        payload = {
            "plan_type": "pro",
            "rate_limit": {
                "primary_window": {
                    "used_percent": 25,
                    "reset_at": 1893456000,
                    "limit_window_seconds": 18000,
                },
                "secondary_window": {
                    "used_percent": 10,
                    "reset_after_seconds": 1000,
                    "limit_window_seconds": 604800,
                },
            },
            "credits": {"balance": "3"},
        }
        with (
            mock.patch.object(
                fu,
                "load_codex_auth",
                return_value={"mode": "chatgpt", "access_token": "secret-token", "account_id": "acct"},
            ),
            mock.patch.object(fu, "_codex_get", return_value=payload),
        ):
            result = fu.fetch_codex()
        self.assertEqual(result["source_status"], fu.SOURCE_OK)
        self.assertEqual(result["primary"]["remaining_percent"], 75.0)
        self.assertEqual(result["secondary"]["remaining_percent"], 90.0)
        dumped = json.dumps(result)
        self.assertNotIn("secret-token", dumped)
        self.assertNotIn("acct", dumped)


class ClaudeContractTests(unittest.TestCase):
    def setUp(self) -> None:
        fu._claude_cached = None
        fu._claude_cached_until = 0.0

    def test_missing_claude_login_is_unavailable(self) -> None:
        with (
            mock.patch.object(fu, "_read_claude_credman", return_value=None),
            mock.patch.object(fu, "_read_claude_desktop_cache", return_value=None),
        ):
            self.assertIsNone(fu.fetch_claude())

    def test_desktop_cache_prefers_claude_code_and_hides_identity(self) -> None:
        account = "account-id-should-stay-private"
        picked = fu._claude_pick_desktop_entry(
            {
                f"acct:{account}|client:https://api.anthropic.com:user:profile": {
                    "token": "sk-ant-profile-secret",
                    "refreshToken": "sk-ant-prefresh",
                },
                f"acct:{account}|client:https://api.anthropic.com:user:inference user:sessions:claude_code": {
                    "token": "sk-ant-desktop-secret",
                    "refreshToken": "sk-ant-drefresh",
                    "subscriptionType": "pro",
                },
            }
        )
        self.assertEqual(picked[1]["token"], "sk-ant-desktop-secret")
        loaded = {
            "token": "sk-ant-desktop-secret",
            "refresh_token": "sk-ant-drefresh",
            "expires_at": 9_000_000_000_000,
            "subscription": "pro",
            "revision": "abc",
            "entry": f"acct:{account}|client:https://api.anthropic.com:user:sessions:claude_code",
        }
        payload = {
            "five_hour": {"utilization": 9, "resets_at": "2030-01-01T05:00:00Z"},
            "seven_day": {"utilization": 2, "resets_at": "2030-01-08T00:00:00Z"},
            "seven_day_cowork": {"utilization": 15, "resets_at": "2030-01-08T00:00:00Z"},
            "spend": {"usd": 12},
        }
        with (
            mock.patch.object(fu, "claude_credentials_file", return_value=Path("C:/missing/.credentials.json")),
            mock.patch.object(fu, "_read_claude_credman", return_value=None),
            mock.patch.object(fu, "_read_claude_desktop_cache", return_value=loaded),
            mock.patch.object(fu, "_claude_get", return_value=payload) as getter,
        ):
            result = fu.fetch_claude()
        self.assertEqual(getter.call_args.args[0], "sk-ant-desktop-secret")
        self.assertEqual(result["primary"]["remaining_percent"], 91.0)
        self.assertEqual(result["secondary"]["remaining_percent"], 98.0)
        self.assertEqual(result["models"]["cowork"]["remaining_percent"], 85.0)
        self.assertEqual(result["plan_type"], "pro")
        dumped = json.dumps(result)
        self.assertNotIn("sk-ant-desktop-secret", dumped)
        self.assertNotIn("sk-ant-drefresh", dumped)
        self.assertNotIn(account, dumped)
        self.assertNotIn("spend", dumped)

    def test_rate_limit_uses_desktop_history_and_hides_account(self) -> None:
        account = "history-account-private"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            root.mkdir(exist_ok=True)
            (root / "plan-usage-history.json").write_text(
                json.dumps(
                    {
                        "version": 2,
                        "samples": [
                            {"t": 1_700_000_000_000, "org": account, "u": {"fh": 9, "sd": 2}},
                            {"t": int(fu.time.time() * 1000), "org": account, "u": {"fh": 27, "sd": 9}},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            limited = fu.urllib.error.HTTPError(
                fu.CLAUDE_USAGE_URL,
                429,
                "Too Many Requests",
                hdrs=None,
                fp=None,
            )
            fu._claude_cached = None
            fu._claude_cached_until = 0.0
            try:
                with (
                    mock.patch.object(fu, "claude_desktop_dir", return_value=root),
                    mock.patch.object(fu, "load_claude_auth", return_value={"mode": "oauth", "access_token": "claude-live-token", "subscription": "pro"}),
                    mock.patch.object(fu, "_claude_get", side_effect=limited) as getter,
                ):
                    result = fu.fetch_claude()
                    again = fu.fetch_claude()
                self.assertEqual(getter.call_count, 1)
                self.assertEqual(result["primary"]["remaining_percent"], 73.0)
                self.assertEqual(result["secondary"]["remaining_percent"], 91.0)
                self.assertEqual(again["primary"]["remaining_percent"], 73.0)
                dumped = json.dumps(result)
                self.assertNotIn(account, dumped)
                self.assertNotIn("claude-live-token", dumped)
            finally:
                fu._claude_cached = None
                fu._claude_cached_until = 0.0

    @unittest.skipUnless(os.name == "nt", "AES-GCM helpers are Windows-only")
    def test_safe_storage_roundtrip_does_not_keep_plaintext(self) -> None:
        key = os.urandom(32)
        secret = "sk-ant-round"
        encoded = fu._encrypt_safe_storage(secret, key)
        self.assertNotIn(secret, encoded)
        self.assertEqual(fu._decrypt_safe_storage(encoded, key), secret)

    def test_api_key_file_has_no_percent_pool(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".credentials.json"
            path.write_text('{"apiKey":"sk-ant-secret-value"}\n', encoding="utf-8")
            with mock.patch.object(fu, "claude_credentials_file", return_value=path):
                result = fu.fetch_claude()
        self.assertEqual(result["source_status"], fu.SOURCE_UNAVAILABLE)
        self.assertIsNone(result["primary"]["remaining_percent"])
        dumped = json.dumps(result)
        self.assertNotIn("sk-ant-secret-value", dumped)
        self.assertNotIn("accessToken", dumped)
        self.assertNotIn("refreshToken", dumped)

    def test_usage_windows_map_to_remaining_percent_without_tokens(self) -> None:
        payload = {
            "five_hour": {"utilization": 25, "resets_at": "2030-01-01T05:00:00Z"},
            "seven_day": {"utilization": 10, "resets_at": "2030-01-08T00:00:00Z"},
            "seven_day_opus": {"utilization": 40, "resets_at": "2030-01-08T00:00:00Z"},
            "seven_day_sonnet": None,
            "extra_usage": {"is_enabled": True, "utilization": 12.5, "monthly_limit": 100},
        }
        with (
            mock.patch.object(
                fu,
                "load_claude_auth",
                return_value={
                    "mode": "oauth",
                    "access_token": "sk-ant-oat-secret",
                    "refresh_token": "sk-ant-ort-secret",
                    "subscription": "max",
                },
            ),
            mock.patch.object(fu, "_claude_get", return_value=payload),
        ):
            result = fu.fetch_claude()
        self.assertEqual(result["source_status"], fu.SOURCE_OK)
        self.assertEqual(result["primary"]["remaining_percent"], 75.0)
        self.assertEqual(result["secondary"]["remaining_percent"], 90.0)
        self.assertEqual(result["models"]["opus"]["remaining_percent"], 60.0)
        self.assertNotIn("sonnet", result["models"])
        self.assertEqual(result["extra_usage_percent"], 12.5)
        dumped = json.dumps(result)
        self.assertNotIn("sk-ant-oat-secret", dumped)
        self.assertNotIn("sk-ant-ort-secret", dumped)
        self.assertNotIn("monthly_limit", dumped)
        self.assertNotIn("accessToken", dumped)

    def test_refresh_keeps_unrelated_fields_and_millisecond_expiry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".credentials.json"
            original = {
                "claudeAiOauth": {
                    "accessToken": "old-access",
                    "refreshToken": "old-refresh",
                    "expiresAt": 1_700_000_000_000,
                    "scopes": ["user:inference"],
                    "subscriptionType": "pro",
                    "rateLimitTier": "default_claude_ai",
                }
            }
            path.write_text(json.dumps(original), encoding="utf-8")

            class FakeResp:
                def read(self):
                    return json.dumps(
                        {"access_token": "new-access", "refresh_token": "new-refresh", "expires_in": 3600}
                    ).encode("utf-8")

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

            with (
                mock.patch.object(fu, "claude_credentials_file", return_value=path),
                mock.patch.object(fu.urllib.request, "urlopen", return_value=FakeResp()) as opened,
            ):
                session = fu.load_claude_auth(force_refresh=True)

            request = opened.call_args.args[0]
            self.assertEqual(request.full_url, fu.CLAUDE_TOKEN_URL)
            self.assertNotIn(b"old-refresh", request.full_url.encode("utf-8"))
            self.assertIn(b"grant_type", request.data)
            saved = json.loads(path.read_text(encoding="utf-8"))
            oauth = saved["claudeAiOauth"]
            self.assertEqual(oauth["accessToken"], "new-access")
            self.assertEqual(oauth["refreshToken"], "new-refresh")
            self.assertEqual(oauth["scopes"], ["user:inference"])
            self.assertEqual(oauth["subscriptionType"], "pro")
            self.assertEqual(oauth["rateLimitTier"], "default_claude_ai")
            self.assertGreaterEqual(oauth["expiresAt"], 10**11)
            self.assertEqual(session["access_token"], "new-access")
            public = {k: v for k, v in session.items() if k not in {"data", "expires_at"}}
            rendered = json.dumps(public)
            self.assertNotIn("old-refresh", rendered)
            self.assertNotIn("old-access", rendered)

    def test_usage_and_token_urls_reject_other_hosts(self) -> None:
        for url in (
            "http://api.anthropic.com/api/oauth/usage",
            "https://evil.anthropic.com/api/oauth/usage",
            "https://api.anthropic.com.evil/api/oauth/usage",
            "https://api.anthropic.com/api/oauth/usage?token=secret",
            "https://user@api.anthropic.com/api/oauth/usage",
        ):
            with self.subTest(url=url):
                with self.assertRaises(RuntimeError):
                    fu._claude_https_url(url, host=fu.CLAUDE_USAGE_HOST, path="/api/oauth/usage")
        self.assertEqual(
            fu._claude_https_url(fu.CLAUDE_USAGE_URL, host=fu.CLAUDE_USAGE_HOST, path="/api/oauth/usage"),
            fu.CLAUDE_USAGE_URL,
        )


class LastGoodRetentionTests(unittest.TestCase):
    def test_transient_errors_keep_each_previous_source(self) -> None:
        previous = {
            "fetched_at": "2030-01-01T00:00:00+00:00",
            "sources": {
                "grok": {"status": fu.SOURCE_OK},
                "cursor": {"status": fu.SOURCE_OK},
                "codex": {"status": fu.SOURCE_OK},
                "claude": {"status": fu.SOURCE_OK},
            },
            "plan": "SuperGrok",
            "period": {"end": "2030-01-08T00:00:00Z"},
            "used_percent": 20.0,
            "remaining_percent": 80.0,
            "products_used_percent": {},
            "cursor": {
                "grok_bot": {"remaining_percent": 70.0},
                "cursor_monthly": {
                    "cursor_models": {"remaining_percent": 60.0},
                    "other_models": {"remaining_percent": 50.0},
                },
            },
            "codex": {"primary": {"remaining_percent": 75.0}, "secondary": {"remaining_percent": 90.0}},
            "claude": {"primary": {"remaining_percent": 91.0}, "secondary": {"remaining_percent": 98.0}},
        }
        # fetched_at is in the future relative to the test clock only if the
        # machine clock is before 2030. Use a timestamp a minute ago instead.
        from datetime import datetime, timedelta, timezone

        previous["fetched_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        fresh = {
            "status": fu.STATUS_FAILED,
            "sources": {
                "grok": {"status": fu.SOURCE_ERROR, "error": "HTTP Error 503"},
                "cursor": {"status": fu.SOURCE_ERROR, "error": "timed out"},
                "codex": {"status": fu.SOURCE_UNAVAILABLE, "error": "未找到 Codex 登录"},
                "claude": {"status": fu.SOURCE_ERROR, "error": "HTTP Error 429: Too Many Requests"},
            },
            "remaining_percent": None,
            "cursor": {"source_status": fu.SOURCE_ERROR},
            "codex": None,
            "claude": {"source_status": fu.SOURCE_ERROR},
            "errors": {
                "grok": "HTTP Error 503",
                "cursor": "timed out",
                "codex": "未找到 Codex 登录",
                "claude": "HTTP Error 429: Too Many Requests",
            },
        }
        kept = fu.retain_last_good_sources(fresh, previous)
        self.assertEqual(kept["remaining_percent"], 80.0)
        self.assertEqual(kept["cursor"]["grok_bot"]["remaining_percent"], 70.0)
        self.assertEqual(kept["claude"]["primary"]["remaining_percent"], 91.0)
        self.assertIsNone(kept["codex"])
        self.assertEqual(kept["sources"]["codex"]["status"], fu.SOURCE_UNAVAILABLE)
        self.assertTrue(kept["sources"]["claude"]["retained"])
        self.assertNotIn("claude", kept["errors"])

    def test_login_errors_are_not_replaced_with_old_numbers(self) -> None:
        previous = {
            "fetched_at": "2030-01-01T00:00:00+00:00",
            "sources": {"grok": {"status": fu.SOURCE_OK}, "claude": {"status": fu.SOURCE_OK}},
            "remaining_percent": 80.0,
            "claude": {"primary": {"remaining_percent": 91.0}, "secondary": {"remaining_percent": 98.0}},
        }
        from datetime import datetime, timedelta, timezone

        previous["fetched_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        fresh = {
            "status": fu.STATUS_FAILED,
            "sources": {
                "grok": {"status": fu.SOURCE_ERROR, "error": "Grok 登录已过期，请先运行 grok login"},
                "claude": {"status": fu.SOURCE_UNAVAILABLE, "error": "未找到 Claude 登录"},
            },
            "remaining_percent": None,
            "claude": None,
            "errors": {"grok": "Grok 登录已过期，请先运行 grok login", "claude": "未找到 Claude 登录"},
        }
        kept = fu.retain_last_good_sources(fresh, previous)
        self.assertIsNone(kept["remaining_percent"])
        self.assertIsNone(kept["claude"])
        self.assertEqual(kept["sources"]["claude"]["status"], fu.SOURCE_UNAVAILABLE)


class SnapshotStorageTests(unittest.TestCase):
    def test_failed_snapshot_never_overwrites_last_good_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            old_json = '{"status": "partial", "marker": "old"}\n'
            old_text = "old snapshot\n"
            (out / "usage.json").write_text(old_json, encoding="utf-8")
            (out / "usage.txt").write_text(old_text, encoding="utf-8")
            failed = {"status": fu.STATUS_FAILED, "errors": {"grok": "offline"}}

            with mock.patch.object(fu, "data_dir", return_value=out):
                written = fu.write_snapshot(failed)

            self.assertFalse(written)
            self.assertEqual((out / "usage.json").read_text(encoding="utf-8"), old_json)
            self.assertEqual((out / "usage.txt").read_text(encoding="utf-8"), old_text)

    def test_partial_snapshot_is_written_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            snap = {
                "status": fu.STATUS_PARTIAL,
                "remaining_percent": 80.0,
                "used_percent": 20.0,
                "period": {"end": "2030-01-01T00:00:00Z"},
                "products_used_percent": {},
                "cursor": None,
                "errors": None,
            }

            with mock.patch.object(fu, "data_dir", return_value=out):
                written = fu.write_snapshot(snap)

            self.assertTrue(written)
            self.assertEqual(json.loads((out / "usage.json").read_text(encoding="utf-8"))["status"], "partial")
            self.assertEqual(list(out.glob(".usage.*.tmp")), [])


class CliContractTests(unittest.TestCase):
    def test_fetch_main_returns_failed_exit_code(self) -> None:
        failed = {"status": fu.STATUS_FAILED}
        with (
            mock.patch.object(sys, "argv", ["fetch_usage.py", "--quiet"]),
            mock.patch.object(fu, "fetch_once", return_value=failed),
        ):
            self.assertEqual(fu.main(), 1)

    def test_fetch_main_returns_two_for_internal_error(self) -> None:
        with (
            mock.patch.object(sys, "argv", ["fetch_usage.py", "--quiet"]),
            mock.patch.object(fu, "fetch_once", side_effect=OSError("disk full")),
            mock.patch.object(sys, "stderr"),
        ):
            self.assertEqual(fu.main(), 2)

    def test_pet_cli_uses_same_failed_exit_code(self) -> None:
        failed = {"status": fu.STATUS_FAILED, "errors": {"grok": "private-provider-error"}}
        with (
            mock.patch.object(sys, "argv", ["pet.py", "--cli"]),
            mock.patch.object(pet.fu, "snapshot", return_value=failed),
            mock.patch.object(pet.fu, "write_snapshot", return_value=False),
            mock.patch("builtins.print") as printer,
        ):
            with self.assertRaises(SystemExit) as caught:
                pet.main()

        self.assertEqual(caught.exception.code, 1)
        rendered = " ".join(str(arg) for call in printer.call_args_list for arg in call.args)
        self.assertNotIn("private-provider-error", rendered)
        self.assertIn("usage unavailable", rendered)


class GrokBotCacheTests(unittest.TestCase):
    """Offline fallback for the Grok Bot quota when the dashboard call fails."""

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        patcher = mock.patch.object(fu, "_grok_bot_cache_dir", return_value=self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.now = fu.datetime(2026, 12, 12, 8, 0, tzinfo=fu.timezone.utc)

    def write(self, key: str, payload) -> Path:
        name = base64.b32encode(key.encode()).decode().rstrip("=").lower() + ".blob"
        path = self.dir / name
        path.write_text(payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8")
        return path

    def reading(self, used, *, read_hours_ago=1.0):
        read_ms = (self.now.timestamp() - read_hours_ago * 3600) * 1000
        return {"schemaVersion": 1, "value": {"reading": {"readAtMs": read_ms, "usage": {
            "percentUsed": used, "nextResetMs": self.now.timestamp() * 1000 + 5 * 86400 * 1000,
            "grokPlanLabel": "Grok Bot Plan"}}}}

    def test_reads_only_the_weekly_usage_slice(self) -> None:
        self.write("sand.client.slice.account.a.weekly-usage.cache", self.reading(22.5))
        transcript = self.write("sand.client.slice.account.a.transcript.replicas.x", self.reading(99))
        opened = []
        real = Path.read_text

        def spy(path, *args, **kwargs):
            opened.append(path.name)
            return real(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", spy):
            cache = fu.read_grok_bot_cache(self.now)
        self.assertEqual(cache["used_percent"], 22.5)
        self.assertTrue(cache["resets_at"].startswith("2026-12-17"))
        self.assertNotIn(transcript.name, opened)
        self.assertEqual(len(opened), 1)

    def test_stale_broken_or_missing_readings_are_ignored(self) -> None:
        self.assertIsNone(fu.read_grok_bot_cache(self.now))
        self.write("sand.client.slice.account.a.weekly-usage.cache", self.reading(10, read_hours_ago=30))
        self.write("sand.client.slice.account.b.weekly-usage.cache", "not json")
        self.write("sand.client.slice.account.c.weekly-usage.cache", self.reading(None))
        (self.dir / "not-base32!.blob").write_text("{}", encoding="utf-8")
        self.assertIsNone(fu.read_grok_bot_cache(self.now))
        self.write("sand.client.slice.account.d.weekly-usage.cache", self.reading(30, read_hours_ago=2))
        self.write("sand.client.slice.account.e.weekly-usage.cache", self.reading(40, read_hours_ago=0.5))
        self.assertEqual(fu.read_grok_bot_cache(self.now)["used_percent"], 40)

    def test_dashboard_failure_falls_back_and_says_so(self) -> None:
        # fetch_cursor() checks the cache age against the real clock, so this
        # reading must be fresh now, not relative to the fixed setUp date.
        self.now = fu.datetime.now(fu.timezone.utc)
        self.write("sand.client.slice.account.a.weekly-usage.cache", self.reading(25, read_hours_ago=0))

        def cursor_rpc(_token, name):
            if name == "GetSandUsageStatus":
                raise RuntimeError("HTTP 401")
            return {"GetPlanInfo": {"planInfo": {"planName": "Pro"}}, "GetHardLimit": {},
                    "GetCurrentPeriodUsage": {"planUsage": {"autoPercentUsed": 10, "apiPercentUsed": 5}}}[name]

        with (
            mock.patch.object(fu, "load_cursor_token", return_value={"token": "fixture"}),
            mock.patch.object(fu, "cursor_rpc", side_effect=cursor_rpc),
        ):
            result = fu.fetch_cursor()
        bot = result["grok_bot"]
        self.assertEqual((bot["remaining_percent"], bot["source"]), (75.0, "grok_bot_app"))
        self.assertNotIn("grok_bot", result.get("errors") or {})
        pools = pet.build_pools({"cursor": result}, language="en")
        self.assertEqual(pools["bot"]["remaining"], 75.0)
        self.assertTrue(any(line.startswith("Read from the Grok Bot app") for line in pools["bot"]["extra"]))
        with mock.patch.object(fu, "load_cursor_token", return_value={"token": "fixture"}), \
                mock.patch.object(fu, "cursor_rpc", side_effect=lambda _t, name: {"GetSandUsageStatus": {"usagePercent": 5}}.get(name, {})):
            live = fu.fetch_cursor()["grok_bot"]
        self.assertEqual(live["remaining_percent"], 95.0)
        self.assertNotIn("source", live)


if __name__ == "__main__":
    unittest.main()
