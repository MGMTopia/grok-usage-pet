"""Offline matrix of quota environments.

Each row is one machine shape: which local logins exist, and in what form.
HTTP is mocked. The real loaders and parsers still run, and every snapshot
must come back without the canary credentials.
"""

from __future__ import annotations

import base64
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fetch_usage as fu

# Keep the matrix off the Grok Bot app's cached reading on this machine.
_NO_GROK_BOT_CACHE = mock.patch.object(fu, "_grok_bot_cache_dir", return_value=Path(tempfile.gettempdir()) / "no-grok-bot-cache")
_NO_GROK_BOT_CACHE.start()
from pet_view_model import build_pools


CANARY = {
    "grok": "grok-canary-token",
    "grok_refresh": "grok-refresh-canary",
    "cursor": "cursor-canary-token",
    "codex": "codex-canary-token",
    "codex_account": "codex-account-canary",
    "codex_api": "codex-api-canary",
    "claude": "claude-canary-token",
    "claude_refresh": "claude-refresh-canary",
    "claude_api": "claude-api-canary",
}

# name, grok, cursor, codex, claude, expected snapshot status
# modes: absent | ok | plain | encrypted | plan | apikey | file | desktop | credman
SCENARIOS = (
    ("all_absent", "absent", "absent", "absent", "absent", fu.STATUS_FAILED),
    ("grok_only", "ok", "absent", "absent", "absent", fu.STATUS_COMPLETE),
    ("cursor_plain", "absent", "plain", "absent", "absent", fu.STATUS_COMPLETE),
    ("cursor_encrypted", "absent", "encrypted", "absent", "absent", fu.STATUS_COMPLETE),
    ("codex_plan", "absent", "absent", "plan", "absent", fu.STATUS_COMPLETE),
    ("codex_apikey", "absent", "absent", "apikey", "absent", fu.STATUS_FAILED),
    ("claude_file", "absent", "absent", "absent", "file", fu.STATUS_COMPLETE),
    ("claude_desktop", "absent", "absent", "absent", "desktop", fu.STATUS_COMPLETE),
    ("claude_credman", "absent", "absent", "absent", "credman", fu.STATUS_COMPLETE),
    ("claude_apikey", "absent", "absent", "absent", "apikey", fu.STATUS_FAILED),
    ("cursor_and_codex", "absent", "plain", "plan", "absent", fu.STATUS_COMPLETE),
    ("grok_and_claude_desktop", "ok", "absent", "absent", "desktop", fu.STATUS_COMPLETE),
    ("all_subscribed", "ok", "encrypted", "plan", "file", fu.STATUS_COMPLETE),
    ("subscribed_with_api_keys", "ok", "plain", "apikey", "apikey", fu.STATUS_COMPLETE),
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _cursor_db(path: Path, token: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    try:
        con.execute("CREATE TABLE ItemTable (key TEXT UNIQUE, value TEXT)")
        con.execute(
            "INSERT INTO ItemTable (key, value) VALUES (?, ?)",
            ("cursorAuth/accessToken", token),
        )
        con.commit()
    finally:
        con.close()


def _encrypted_cursor_token() -> str:
    blob = b"v10" + (b"n" * 12) + (b"c" * 20)
    return fu.CURSOR_SAFE_STORAGE_PREFIX + base64.b64encode(blob).decode("ascii")


class QuotaScenarioTests(unittest.TestCase):
    def test_environment_matrix_reads_each_quota_without_leaking_secrets(self) -> None:
        for name, grok, cursor, codex, claude, status in SCENARIOS:
            with self.subTest(name=name):
                self._run_scenario(grok, cursor, codex, claude, status)

    def _run_scenario(self, grok: str, cursor: str, codex: str, claude: str, status: str) -> None:
        fu._claude_cached = None
        fu._claude_cached_until = 0.0
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            grok_auth = root / "grok" / "auth.json"
            codex_auth = root / "codex" / "auth.json"
            claude_auth = root / "claude" / ".credentials.json"
            cursor_db = root / "cursor" / "state.vscdb"
            self._write_logins(grok, cursor, codex, claude, grok_auth, codex_auth, claude_auth, cursor_db)

            def get_json(url: str, token: str) -> dict:
                self.assertEqual(token, CANARY["grok"])
                if url == fu.BILLING_URL:
                    return {
                        "config": {
                            "creditUsagePercent": 20,
                            "currentPeriod": {"end": "2030-01-01T00:00:00Z"},
                            "productUsage": [{"product": "GrokChat", "usagePercent": 20}],
                        }
                    }
                if url == fu.SETTINGS_URL:
                    return {"subscription_tier_display": "SuperGrok"}
                raise AssertionError(url)

            def cursor_rpc(token: str, method: str, body: dict | None = None) -> dict:
                self.assertEqual(token, CANARY["cursor"])
                if method == "GetSandUsageStatus":
                    return {"usagePercent": 20, "nextResetTimestampUtc": "2030-01-02T00:00:00Z"}
                if method == "GetCurrentPeriodUsage":
                    return {
                        "billingCycleEnd": 1893456000000,
                        "planUsage": {
                            "autoPercentUsed": 30,
                            "apiPercentUsed": 10,
                            "limit": 2000,
                            "includedSpend": 100,
                        },
                    }
                if method == "GetPlanInfo":
                    return {"planInfo": {"planName": "pro"}}
                if method == "GetHardLimit":
                    return {"noUsageBasedAllowed": True}
                raise AssertionError(method)

            def codex_get(url: str, access: str, account_id: str | None) -> dict:
                self.assertEqual(url, fu.CODEX_USAGE_URL)
                self.assertEqual(access, CANARY["codex"])
                self.assertEqual(account_id, CANARY["codex_account"])
                return {
                    "plan_type": "pro",
                    "rate_limit": {
                        "primary_window": {"used_percent": 25, "reset_at": 1893456000, "limit_window_seconds": 18000},
                        "secondary_window": {
                            "used_percent": 10,
                            "reset_at": 1894000000,
                            "limit_window_seconds": 604800,
                        },
                    },
                }

            def claude_get(access: str) -> dict:
                self.assertEqual(access, CANARY["claude"])
                return {
                    "five_hour": {"utilization": 9, "resets_at": "2030-01-01T05:00:00Z"},
                    "seven_day": {"utilization": 2, "resets_at": "2030-01-08T00:00:00Z"},
                    "spend": {"usd": 12},
                }

            desktop = None
            if claude == "desktop":
                desktop = {
                    "token": CANARY["claude"],
                    "refresh_token": CANARY["claude_refresh"],
                    "expires_at": 9_000_000_000_000,
                    "subscription": "pro",
                    "revision": "rev",
                    "entry": "desktop-entry",
                }
            credman = None
            if claude == "credman":
                credman = {
                    "data": self._claude_oauth(),
                    "revision": "rev",
                    "target": "Claude Code-credentials",
                    "username": None,
                    "persist": 2,
                    "store": "credman",
                }

            with (
                mock.patch.object(fu, "grok_auth_file", return_value=grok_auth),
                mock.patch.object(fu, "find_cursor_db", return_value=cursor_db if cursor != "absent" else None),
                mock.patch.object(fu, "codex_auth_file", return_value=codex_auth),
                mock.patch.object(fu, "claude_credentials_file", return_value=claude_auth),
                mock.patch.object(fu, "_read_claude_credman", return_value=credman),
                mock.patch.object(fu, "claude_desktop_dir", return_value=None),
                mock.patch.object(fu, "_read_claude_desktop_cache", return_value=desktop),
                mock.patch.object(fu, "_claude_non_subscription_mode", return_value=None),
                mock.patch.object(fu, "get_json", side_effect=get_json),
                mock.patch.object(fu, "cursor_rpc", side_effect=cursor_rpc),
                mock.patch.object(fu, "_codex_get", side_effect=codex_get),
                mock.patch.object(fu, "_claude_get", side_effect=claude_get),
                mock.patch.object(fu, "_cursor_os_crypt_key", return_value=b"k" * 32),
                mock.patch.object(fu, "_windows_aes_gcm_decrypt", return_value=CANARY["cursor"].encode("utf-8")),
            ):
                snap = fu.snapshot()

        self.assertEqual(snap["status"], status)
        dumped = json.dumps(snap, ensure_ascii=False)
        for secret in CANARY.values():
            self.assertNotIn(secret, dumped)
        self.assertNotIn("spend", dumped)

        if grok == "ok":
            self.assertEqual(snap["remaining_percent"], 80.0)
            self.assertEqual(snap["sources"]["grok"]["status"], fu.SOURCE_OK)
        else:
            self.assertEqual(snap["sources"]["grok"]["status"], fu.SOURCE_UNAVAILABLE)

        if cursor in {"plain", "encrypted"}:
            self.assertEqual(snap["sources"]["cursor"]["status"], fu.SOURCE_OK)
            self.assertEqual(snap["cursor"]["grok_bot"]["remaining_percent"], 80.0)
            self.assertEqual(snap["cursor"]["grok_bot"]["resets_at"], "2030-01-02T00:00:00Z")
            self.assertEqual(snap["cursor"]["cursor_monthly"]["billing_cycle_end"], "2030-01-01T00:00:00+00:00")
            self.assertEqual(snap["cursor"]["cursor_monthly"]["cursor_models"]["remaining_percent"], 70.0)
            self.assertEqual(snap["cursor"]["cursor_monthly"]["other_models"]["remaining_percent"], 90.0)
        else:
            self.assertEqual(snap["sources"]["cursor"]["status"], fu.SOURCE_UNAVAILABLE)

        if codex == "plan":
            self.assertEqual(snap["sources"]["codex"]["status"], fu.SOURCE_OK)
            self.assertEqual(snap["codex"]["primary"]["remaining_percent"], 75.0)
            self.assertEqual(snap["codex"]["secondary"]["remaining_percent"], 90.0)
        elif codex == "apikey":
            self.assertEqual(snap["sources"]["codex"]["status"], fu.SOURCE_UNAVAILABLE)
            self.assertIsNone(snap["codex"]["primary"]["remaining_percent"])
        else:
            self.assertEqual(snap["sources"]["codex"]["status"], fu.SOURCE_UNAVAILABLE)

        if claude in {"file", "desktop", "credman"}:
            self.assertEqual(snap["sources"]["claude"]["status"], fu.SOURCE_OK)
            self.assertEqual(snap["claude"]["primary"]["remaining_percent"], 91.0)
            self.assertEqual(snap["claude"]["secondary"]["remaining_percent"], 98.0)
            self.assertIn("Claude 5小时 remaining 91.0%", fu.one_line(snap))
            pools = build_pools(snap)
            self.assertEqual(pools["cl"]["remaining"], 91.0)
            self.assertEqual([layer["tone"] for layer in pools["cl"]["layers"]], ["light", "dark"])
        elif claude == "apikey":
            self.assertEqual(snap["sources"]["claude"]["status"], fu.SOURCE_UNAVAILABLE)
            self.assertIsNone(snap["claude"]["primary"]["remaining_percent"])
        else:
            self.assertEqual(snap["sources"]["claude"]["status"], fu.SOURCE_UNAVAILABLE)

        if status == fu.STATUS_COMPLETE:
            self.assertTrue(fu.snapshot_is_usable(snap))
        else:
            self.assertFalse(fu.snapshot_is_usable(snap))

    def _write_logins(
        self,
        grok: str,
        cursor: str,
        codex: str,
        claude: str,
        grok_auth: Path,
        codex_auth: Path,
        claude_auth: Path,
        cursor_db: Path,
    ) -> None:
        if grok == "ok":
            _write_json(
                grok_auth,
                {
                    "acct": {
                        "key": CANARY["grok"],
                        "refresh_token": CANARY["grok_refresh"],
                        "expires_at": "2035-01-01T00:00:00.000Z",
                        "oidc_client_id": "client",
                        "oidc_issuer": "https://auth.x.ai",
                    }
                },
            )
        if cursor == "plain":
            _cursor_db(cursor_db, CANARY["cursor"])
        elif cursor == "encrypted":
            _cursor_db(cursor_db, _encrypted_cursor_token())
        if codex == "plan":
            _write_json(
                codex_auth,
                {
                    "auth_mode": "chatgpt",
                    "tokens": {
                        "access_token": CANARY["codex"],
                        "refresh_token": "codex-refresh-canary",
                        "account_id": CANARY["codex_account"],
                    },
                },
            )
        elif codex == "apikey":
            _write_json(codex_auth, {"auth_mode": "apikey", "OPENAI_API_KEY": CANARY["codex_api"]})
        if claude == "file":
            _write_json(claude_auth, self._claude_oauth())
        elif claude == "apikey":
            _write_json(claude_auth, {"apiKey": CANARY["claude_api"]})

    @staticmethod
    def _claude_oauth() -> dict:
        return {
            "claudeAiOauth": {
                "accessToken": CANARY["claude"],
                "refreshToken": CANARY["claude_refresh"],
                "expiresAt": 9_000_000_000_000,
                "subscriptionType": "pro",
                "scopes": ["user:inference"],
            }
        }


if __name__ == "__main__":
    unittest.main()
