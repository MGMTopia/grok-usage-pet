"""Import-layer checks for the per-platform split of fetch_usage into usage_providers/."""

from __future__ import annotations

import importlib
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_IMPORT_ROOT = tempfile.mkdtemp(prefix="pet-providers-")
os.environ.setdefault("LOCALAPPDATA", str(Path(_IMPORT_ROOT) / "local"))

import fetch_usage as fu  # noqa: E402
from usage_providers import claude, codex, common, cursor, grok, windows_crypto  # noqa: E402

# Every top-level name fetch_usage.py had before the split (v0.6.9).
LEGACY_NAMES = """
APP_NAME AuthFileChangedError BILLING_URL CLAUDE_HISTORY_MAX_AGE_SECS CLAUDE_OAUTH_BETA CLAUDE_POLL_SECS
CLAUDE_TOKEN_HOST CLAUDE_TOKEN_URL CLAUDE_USAGE_HOST CLAUDE_USAGE_URL CODEX_CLIENT_ID CODEX_TOKEN_URL
CODEX_USAGE_URL CURSOR_RPC CURSOR_SAFE_STORAGE_PREFIX GROK_BOT_CACHE_MAX_AGE GROK_BOT_CACHE_MAX_BYTES
GROK_BOT_CACHE_SUFFIX GROK_OIDC_HOST GROK_OIDC_ISSUER LEGACY_QUOTA_UNRECOGNIZED Path REFRESH_SKEW_SECS
SETTINGS_URL SHARED_QUOTA_UNVERIFIED SOURCE_ERROR SOURCE_OK SOURCE_UNAVAILABLE STATUS_COMPLETE STATUS_FAILED
STATUS_PARTIAL WATCH_SECS _AUTH_REVISION_UNSET _CLAUDE_CRED_TARGET _CURSOR_AES_PREFIX _CURSOR_KEY_PREFIX
_RETAIN_MAX_AGE_SECS _SENSITIVE_TEXT_PATTERNS _TRANSIENT_ERROR_MARKERS _auth_revision _b64url_json
_claude_api_key_result _claude_bucket _claude_cached _claude_cached_until _claude_credman_targets
_claude_desktop_session _claude_expires_at_value _claude_expiry _claude_get _claude_history_result
_claude_https_url _claude_is_api_key _claude_non_subscription_mode _claude_oauth_block
_claude_pick_desktop_entry _claude_plan_label _claude_session_from_payload _claude_used_percent _codex_get
_codex_window _cursor_has_numbers _cursor_local_state_path _cursor_os_crypt_key _decrypt_safe_storage
_empty_cursor_result _encrypt_safe_storage _epoch_to_iso _explicit_x_subscription _grok_bot_cache_dir
_grok_https_url _is_transient_provider_error _jwt_expiry _load_previous_snapshot _migrate_legacy_data
_oidc_token_url _os_crypt_key _parse_expires _previous_source_is_usable _read_auth_json _read_claude_credman
_read_claude_desktop_cache _read_windows_credential _remember_claude _replace_auth_file _snapshot_age_secs
_token_expired _used_percent _window_has_numbers _windows_aes_gcm_decrypt _windows_aes_gcm_encrypt
_windows_dpapi_unprotect _windows_replace_file _write_auth _write_claude_credman _write_claude_desktop_tokens
_write_windows_credential app_data_name argparse as_float base64 bounded_service_text claude_config_dir
claude_credentials_file claude_desktop_dir codex_auth_file codex_home cursor_rpc data_dir datetime
exit_code_for_snapshot fetch_claude fetch_codex fetch_cursor fetch_once find_cursor_db get_json grok_auth_file
grok_home hashlib install_dir is_frozen json legacy_quota_fetch_options load_claude_auth load_codex_auth
load_cursor_token load_token main math ms_to_iso normalize_state one_line os pack_id re read_grok_bot_cache
redact_sensitive_text refresh_claude_auth refresh_codex_auth refresh_grok_auth resource_dir
retain_last_good_sources reveal_cursor_stored_token seconds_until shutil snapshot snapshot_is_usable
snapshot_updates_display sqlite3 stat sys tempfile time timedelta timezone urllib write_snapshot
write_snapshot_files
""".split()

PLATFORMS = {
    grok: ("load_token", "refresh_grok_auth", "get_json", "grok_auth_file", "BILLING_URL"),
    cursor: ("fetch_cursor", "load_cursor_token", "reveal_cursor_stored_token", "cursor_rpc", "read_grok_bot_cache"),
    codex: ("fetch_codex", "load_codex_auth", "refresh_codex_auth", "_codex_get", "CODEX_USAGE_URL"),
    claude: ("fetch_claude", "load_claude_auth", "refresh_claude_auth", "_claude_get", "CLAUDE_USAGE_URL"),
}


def tearDownModule() -> None:
    shutil.rmtree(_IMPORT_ROOT, ignore_errors=True)


class UsageProviderImportTests(unittest.TestCase):
    def test_every_legacy_name_still_imports_from_fetch_usage(self) -> None:
        missing = [name for name in LEGACY_NAMES if not hasattr(fu, name)]
        self.assertEqual(missing, [])

    def test_each_platform_owns_its_login_and_requests(self) -> None:
        for module, names in PLATFORMS.items():
            for name in names:
                with self.subTest(module=module.__name__, name=name):
                    self.assertIs(getattr(fu, name), getattr(module, name))
                    value = getattr(module, name)
                    if callable(value):
                        self.assertEqual(value.__module__, module.__name__)

    def test_platform_modules_do_not_import_each_other(self) -> None:
        platform_names = {"grok", "cursor", "codex", "claude"}
        for module in PLATFORMS:
            source = Path(module.__file__).read_text(encoding="utf-8")
            own = module.__name__.rsplit(".", 1)[-1]
            for other in platform_names - {own}:
                with self.subTest(module=own, other=other):
                    self.assertNotIn(f"from .{other} import", source)
                    self.assertNotIn(f"usage_providers.{other}", source)

    def test_provider_modules_import_on_their_own(self) -> None:
        for name in ("common", "windows_crypto", "grok", "cursor", "codex", "claude"):
            with self.subTest(module=name):
                module = importlib.import_module(f"usage_providers.{name}")
                self.assertTrue(module.__doc__)

    def test_source_paths_still_point_at_the_checkout(self) -> None:
        self.assertEqual(fu.install_dir(), ROOT)
        self.assertEqual(fu.resource_dir(), ROOT)
        self.assertIs(fu.data_dir, common.data_dir)
        self.assertTrue((fu.resource_dir() / "skins").is_dir())

    def test_patching_fetch_usage_reaches_the_provider_that_calls_it(self) -> None:
        original = common._write_auth
        with mock.patch.object(fu, "_write_auth") as fake:
            self.assertIs(common._write_auth, fake)
            self.assertIs(grok._write_auth, fake)
            self.assertIs(codex._write_auth, fake)
            self.assertIs(claude._write_auth, fake)
        self.assertIs(fu._write_auth, original)
        self.assertIs(grok._write_auth, original)
        self.assertIs(claude._write_auth, original)

        with mock.patch.object(fu, "_windows_dpapi_unprotect", return_value=b"k") as fake:
            self.assertIs(windows_crypto._windows_dpapi_unprotect, fake)
            self.assertIs(cursor._windows_dpapi_unprotect, fake)
            self.assertIs(claude._windows_dpapi_unprotect, fake)
        self.assertIsNot(cursor._windows_dpapi_unprotect, fake)

    def test_claude_poll_cache_lives_on_the_claude_provider(self) -> None:
        saved = (claude._claude_cached, claude._claude_cached_until)
        try:
            fu._claude_cached = {"source_status": "ok"}
            fu._claude_cached_until = 123.0
            self.assertEqual(claude._claude_cached, {"source_status": "ok"})
            self.assertEqual(claude._claude_cached_until, 123.0)
            claude._claude_cached = None
            self.assertIsNone(fu._claude_cached)
        finally:
            claude._claude_cached, claude._claude_cached_until = saved


if __name__ == "__main__":
    unittest.main()
