#!/usr/bin/env python3
"""Fetch remaining subscription quota and write it to local snapshot files.

Reads (leave these where the apps put them):
  ~/.grok/auth.json                                  SuperGrok / Grok Build login
  %APPDATA%/Cursor/User/globalStorage/state.vscdb    Cursor login (Grok Bot)
  %APPDATA%/Cursor/Local State                       Cursor at-rest token key (Windows)
  ~/.codex/auth.json                                 Codex / ChatGPT login
  %USERPROFILE%/.claude/.credentials.json            Claude Code subscription login
  Windows Credential Manager "Claude Code-credentials"  same Claude login, when the file is absent

Writes snapshots to the OS app-data folder (%%LOCALAPPDATA%%/GrokUsagePet on
Windows, ~/Library/Application Support/GrokUsagePet on macOS).

Default sources: Codex (ChatGPT login) and Claude Code. Legacy sources, off by
default and turned on under Settings → Quota panel:
  SuperGrok  — Chat / Build / Imagine / Voice (CLI-proxy billing)
  Grok Bot   — metered on the Cursor account (DashboardService/GetSandUsageStatus)
  Cursor     — monthly included and on-demand meters

Each provider lives in its own module under usage_providers/ (login, decryption
and requests); this module aggregates them into one snapshot and re-exports
every provider name so ``import fetch_usage`` keeps working unchanged.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import time
import types
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pet_settings import legacy_quota_fetch_options, normalize_state
from snapshot_store import write_snapshot_files
from usage_model import (
    LEGACY_QUOTA_UNRECOGNIZED,
    SHARED_QUOTA_UNVERIFIED,
    SOURCE_ERROR,
    SOURCE_OK,
    SOURCE_UNAVAILABLE,
    STATUS_COMPLETE,
    STATUS_FAILED,
    STATUS_PARTIAL,
    as_float,
    exit_code_for_snapshot,
    ms_to_iso,
    one_line,
    seconds_until,
    snapshot_is_usable,
    snapshot_updates_display,
)

from usage_providers import common as _common_provider
from usage_providers import windows_crypto as _windows_crypto_provider
from usage_providers import grok as _grok_provider
from usage_providers import cursor as _cursor_provider
from usage_providers import codex as _codex_provider
from usage_providers import claude as _claude_provider
from usage_providers.common import (  # noqa: F401  (re-exported)
    APP_NAME,
    AuthFileChangedError,
    REFRESH_SKEW_SECS,
    _AUTH_REVISION_UNSET,
    _SENSITIVE_TEXT_PATTERNS,
    _SOURCE_ROOT,
    _auth_revision,
    _b64url_json,
    _epoch_to_iso,
    _explicit_x_subscription,
    _jwt_expiry,
    _migrate_legacy_data,
    _parse_expires,
    _read_auth_json,
    _replace_auth_file,
    _token_expired,
    _used_percent,
    _windows_replace_file,
    _write_auth,
    app_data_name,
    bounded_service_text,
    data_dir,
    install_dir,
    is_frozen,
    pack_id,
    redact_sensitive_text,
    resource_dir,
)
from usage_providers.windows_crypto import (  # noqa: F401  (re-exported)
    _CURSOR_AES_PREFIX,
    _CURSOR_KEY_PREFIX,
    _windows_aes_gcm_decrypt,
    _windows_aes_gcm_encrypt,
    _windows_dpapi_unprotect,
)
from usage_providers.grok import (  # noqa: F401  (re-exported)
    BILLING_URL,
    GROK_OIDC_HOST,
    GROK_OIDC_ISSUER,
    SETTINGS_URL,
    _grok_https_url,
    _oidc_token_url,
    get_json,
    grok_auth_file,
    grok_home,
    load_token,
    refresh_grok_auth,
)
from usage_providers.cursor import (  # noqa: F401  (re-exported)
    CURSOR_RPC,
    CURSOR_SAFE_STORAGE_PREFIX,
    GROK_BOT_CACHE_MAX_AGE,
    GROK_BOT_CACHE_MAX_BYTES,
    GROK_BOT_CACHE_SUFFIX,
    _cursor_local_state_path,
    _cursor_os_crypt_key,
    _empty_cursor_result,
    _grok_bot_cache_dir,
    cursor_rpc,
    fetch_cursor,
    find_cursor_db,
    load_cursor_token,
    read_grok_bot_cache,
    reveal_cursor_stored_token,
)
from usage_providers.codex import (  # noqa: F401  (re-exported)
    CODEX_CLIENT_ID,
    CODEX_TOKEN_URL,
    CODEX_USAGE_URL,
    _codex_get,
    _codex_window,
    codex_auth_file,
    codex_home,
    fetch_codex,
    load_codex_auth,
    refresh_codex_auth,
)
from usage_providers.claude import (  # noqa: F401  (re-exported)
    CLAUDE_HISTORY_MAX_AGE_SECS,
    CLAUDE_OAUTH_BETA,
    CLAUDE_POLL_SECS,
    CLAUDE_TOKEN_HOST,
    CLAUDE_TOKEN_URL,
    CLAUDE_USAGE_HOST,
    CLAUDE_USAGE_URL,
    _CLAUDE_CRED_TARGET,
    _claude_api_key_result,
    _claude_bucket,
    _claude_credman_targets,
    _claude_desktop_session,
    _claude_expires_at_value,
    _claude_expiry,
    _claude_get,
    _claude_history_result,
    _claude_https_url,
    _claude_is_api_key,
    _claude_non_subscription_mode,
    _claude_oauth_block,
    _claude_pick_desktop_entry,
    _claude_plan_label,
    _claude_session_from_payload,
    _claude_used_percent,
    _decrypt_safe_storage,
    _encrypt_safe_storage,
    _os_crypt_key,
    _read_claude_credman,
    _read_claude_desktop_cache,
    _read_windows_credential,
    _remember_claude,
    _write_claude_credman,
    _write_claude_desktop_tokens,
    _write_windows_credential,
    claude_config_dir,
    claude_credentials_file,
    claude_desktop_dir,
    fetch_claude,
    load_claude_auth,
    refresh_claude_auth,
)


_PROVIDER_MODULES = (
    _common_provider,
    _windows_crypto_provider,
    _grok_provider,
    _cursor_provider,
    _codex_provider,
    _claude_provider,
)
# Mutable provider state is read and written on its owner, never copied here.
_PROVIDER_STATE = {
    "_claude_cached": _claude_provider,
    "_claude_cached_until": _claude_provider,
}
_MISSING = object()


def __getattr__(name: str):
    owner = _PROVIDER_STATE.get(name)
    if owner is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(owner, name)


class _FetchUsageModule(types.ModuleType):
    """Keep ``fetch_usage.X = value`` (and ``mock.patch.object(fetch_usage, "X")``)
    visible to the provider modules, as it was when they all lived in this file.

    The new value replaces every provider-module binding that still points at the
    old value, so a patched helper is seen by whichever provider calls it.
    """

    def __setattr__(self, name: str, value) -> None:
        owner = _PROVIDER_STATE.get(name)
        if owner is not None:
            setattr(owner, name, value)
            return
        old = self.__dict__.get(name, _MISSING)
        super().__setattr__(name, value)
        if old is _MISSING:
            return
        for module in _PROVIDER_MODULES:
            if module.__dict__.get(name, _MISSING) is old:
                setattr(module, name, value)


sys.modules[__name__].__class__ = _FetchUsageModule

WATCH_SECS = 60


def snapshot(*, include_grok: bool = True, include_cursor: bool = True) -> dict:
    now = datetime.now(timezone.utc)
    errors: dict[str, str] = {}
    grok_status = SOURCE_UNAVAILABLE
    cursor_status = SOURCE_UNAVAILABLE
    codex_status = SOURCE_UNAVAILABLE
    claude_status = SOURCE_UNAVAILABLE
    entry: dict = {}
    cfg: dict = {}
    tier = None
    grok_quota_schema = None
    if include_grok:
        if grok_auth_file().exists():
            grok_status = SOURCE_ERROR
        try:
            token, entry = load_token()
            try:
                billing = get_json(BILLING_URL, token)
            except urllib.error.HTTPError as exc:
                if exc.code not in (401, 403):
                    raise
                token, entry = load_token(force_refresh=True)
                billing = get_json(BILLING_URL, token)
            payload = billing.get("config")
            cfg = payload if isinstance(payload, dict) else {}
            grok_status = SOURCE_OK
            try:
                settings = get_json(SETTINGS_URL, token)
                tier = settings.get("subscription_tier_display")
            except Exception as exc:
                errors["grok_settings"] = redact_sensitive_text(exc)
        except Exception as exc:
            errors["grok"] = redact_sensitive_text(exc)

    if _explicit_x_subscription(tier):
        grok_status = SOURCE_UNAVAILABLE
        grok_quota_schema = SHARED_QUOTA_UNVERIFIED
        cfg = {}
    used_pct = _used_percent(cfg.get("creditUsagePercent"))
    if used_pct is None and grok_status == SOURCE_OK:
        grok_status = SOURCE_ERROR
        grok_quota_schema = LEGACY_QUOTA_UNRECOGNIZED
        errors["grok"] = "Grok 账单未返回可识别的用量百分比"
    period = cfg.get("currentPeriod")
    period = period if isinstance(period, dict) else {}
    remaining_pct = max(0.0, 100.0 - used_pct) if used_pct is not None else None
    products = {}
    if used_pct is not None and isinstance(cfg.get("productUsage"), list):
        for item in cfg["productUsage"]:
            if not isinstance(item, dict):
                continue
            name = item.get("product")
            value = _used_percent(item.get("usagePercent"))
            if isinstance(name, str) and value is not None:
                products[name] = value

    reset_iso = (period.get("end") or cfg.get("billingPeriodEnd")) if used_pct is not None else None

    cursor = None
    if include_cursor:
        try:
            cursor = fetch_cursor()
            if cursor is None:
                errors["cursor"] = "未找到 Cursor 登录，请先打开 Cursor 并登录"
                cursor_status = SOURCE_UNAVAILABLE
            else:
                cursor_status = str(cursor.get("source_status") or SOURCE_ERROR)
                cursor_errors = cursor.get("errors") or {}
                if isinstance(cursor_errors, dict):
                    for key, value in cursor_errors.items():
                        name = key if str(key).startswith("cursor_") else f"cursor_{key}"
                        errors[name] = str(value)
                if cursor_status == SOURCE_ERROR and not cursor_errors:
                    errors["cursor"] = "Cursor 接口未返回有效额度数据"
        except Exception as exc:
            cursor = {"error": redact_sensitive_text(exc)}
            errors["cursor"] = redact_sensitive_text(exc)
            cursor_status = SOURCE_ERROR

    codex = None
    try:
        codex = fetch_codex()
        if codex is None:
            errors["codex"] = "未找到 Codex 登录，请先运行 codex login"
            codex_status = SOURCE_UNAVAILABLE
        else:
            codex_status = str(codex.get("source_status") or SOURCE_ERROR)
            codex_errors = codex.get("errors") or {}
            if isinstance(codex_errors, dict):
                for key, value in codex_errors.items():
                    errors[str(key)] = str(value)
            if codex_status == SOURCE_ERROR and "codex" not in errors:
                errors["codex"] = "Codex 接口未返回有效额度数据"
    except Exception as exc:
        codex = {"error": redact_sensitive_text(exc)}
        errors["codex"] = redact_sensitive_text(exc)
        codex_status = SOURCE_ERROR

    claude = None
    try:
        claude = fetch_claude()
        if claude is None:
            errors["claude"] = "未找到 Claude 登录。请先打开 Claude 桌面版，或在 Claude Code 中运行 /login"
            claude_status = SOURCE_UNAVAILABLE
        else:
            claude_status = str(claude.get("source_status") or SOURCE_ERROR)
            claude_errors = claude.get("errors") or {}
            if isinstance(claude_errors, dict):
                for key, value in claude_errors.items():
                    errors[str(key)] = str(value)
            if claude_status == SOURCE_ERROR and "claude" not in errors:
                errors["claude"] = "Claude 接口未返回有效额度数据"
    except Exception as exc:
        claude = {"error": redact_sensitive_text(exc)}
        errors["claude"] = redact_sensitive_text(exc)
        claude_status = SOURCE_ERROR

    source_states = (grok_status, cursor_status, codex_status, claude_status)
    active = [state for state in source_states if state != SOURCE_UNAVAILABLE]
    if not active:
        status = STATUS_FAILED
    elif all(state == SOURCE_OK for state in active):
        status = STATUS_COMPLETE
    elif any(state == SOURCE_OK for state in active):
        status = STATUS_PARTIAL
    else:
        status = STATUS_FAILED

    sources = {
        "grok": {"status": grok_status},
        "cursor": {"status": cursor_status},
        "codex": {"status": codex_status},
        "claude": {"status": claude_status},
    }
    if grok_quota_schema:
        sources["grok"]["quota_schema"] = grok_quota_schema
    if cursor and cursor.get("quota_schema"):
        sources["cursor"]["quota_schema"] = cursor["quota_schema"]
    if errors.get("grok"):
        sources["grok"]["error"] = errors["grok"]
    if errors.get("cursor"):
        sources["cursor"]["error"] = errors["cursor"]
    if errors.get("codex"):
        sources["codex"]["error"] = errors["codex"]
    if errors.get("claude"):
        sources["claude"]["error"] = errors["claude"]

    snap = {
        "status": status,
        "sources": sources,
        "fetched_at": now.isoformat(),
        "plan": tier,
        "period": {"end": reset_iso},
        "used_percent": used_pct,
        "remaining_percent": remaining_pct,
        "products_used_percent": products,
        "cursor": cursor,
        "codex": codex,
        "claude": claude,
        "errors": errors or None,
    }
    return retain_last_good_sources(snap)


_TRANSIENT_ERROR_MARKERS = (
    "429",
    "500",
    "502",
    "503",
    "504",
    "timeout",
    "timed out",
    "temporarily",
    "urlopen error",
    "暂时繁忙",
)
_RETAIN_MAX_AGE_SECS = 6 * 60 * 60


def _is_transient_provider_error(text: object) -> bool:
    low = str(text or "").lower()
    return any(marker in low for marker in _TRANSIENT_ERROR_MARKERS)


def _snapshot_age_secs(snap: dict) -> float | None:
    fetched = snap.get("fetched_at")
    if not isinstance(fetched, str):
        return None
    try:
        moment = datetime.fromisoformat(fetched.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (datetime.now(timezone.utc) - moment).total_seconds()


def _load_previous_snapshot() -> dict | None:
    path = data_dir() / "usage.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return None
    if not isinstance(payload, dict):
        return None
    age = _snapshot_age_secs(payload)
    if age is None or age < 0 or age > _RETAIN_MAX_AGE_SECS:
        return None
    return payload


def _cursor_has_numbers(cursor: dict | None) -> bool:
    if not isinstance(cursor, dict):
        return False
    bot = (cursor.get("grok_bot") or {}).get("remaining_percent")
    monthly = cursor.get("cursor_monthly") or {}
    pools = (
        bot,
        (monthly.get("cursor_models") or {}).get("remaining_percent"),
        (monthly.get("other_models") or {}).get("remaining_percent"),
    )
    return any(value is not None for value in pools)


def _window_has_numbers(block: dict | None) -> bool:
    if not isinstance(block, dict):
        return False
    return (block.get("primary") or {}).get("remaining_percent") is not None or (
        block.get("secondary") or {}
    ).get("remaining_percent") is not None


def _previous_source_is_usable(previous: dict, name: str) -> bool:
    status = ((previous.get("sources") or {}).get(name) or {}).get("status")
    if status != SOURCE_OK:
        return False
    if name == "grok":
        return previous.get("remaining_percent") is not None
    if name == "cursor":
        return _cursor_has_numbers(previous.get("cursor"))
    if name == "codex":
        return _window_has_numbers(previous.get("codex"))
    if name == "claude":
        return _window_has_numbers(previous.get("claude"))
    return False


def retain_last_good_sources(snap: dict, previous: dict | None = None) -> dict:
    """Keep the last good numbers when one provider has a temporary failure.

    A logged-out source stays unavailable. Auth and decrypt errors stay visible.
    Only rate limits, timeouts, and 5xx responses fall back to the previous
    successful reading, and only for six hours.
    """
    prior = _load_previous_snapshot() if previous is None else previous
    if not isinstance(prior, dict):
        return snap
    errors = dict(snap.get("errors") or {})
    sources = snap.setdefault("sources", {})
    for name, error_key in (
        ("grok", "grok"),
        ("cursor", "cursor"),
        ("codex", "codex"),
        ("claude", "claude"),
    ):
        current = sources.get(name) or {}
        if current.get("status") != SOURCE_ERROR:
            continue
        if not _is_transient_provider_error(current.get("error") or errors.get(error_key)):
            continue
        if not _previous_source_is_usable(prior, name):
            continue
        if name == "grok":
            for key in ("plan", "period", "used_percent", "remaining_percent", "products_used_percent"):
                if key in prior:
                    snap[key] = prior[key]
        else:
            snap[name] = prior.get(name)
        sources[name] = {"status": SOURCE_OK, "retained": True}
        errors.pop(error_key, None)
    snap["errors"] = errors or None
    states = [((snap.get("sources") or {}).get(name) or {}).get("status") for name in ("grok", "cursor", "codex", "claude")]
    active = [state for state in states if state != SOURCE_UNAVAILABLE]
    if not active:
        snap["status"] = STATUS_FAILED
    elif all(state == SOURCE_OK for state in active):
        snap["status"] = STATUS_COMPLETE
    elif any(state == SOURCE_OK for state in active):
        snap["status"] = STATUS_PARTIAL
    else:
        snap["status"] = STATUS_FAILED
    return snap


def write_snapshot(snap: dict) -> bool:
    if not snapshot_updates_display(snap):
        return False
    out_dir = data_dir()
    write_snapshot_files(out_dir, snap, one_line(snap))
    return True


def fetch_once(quiet: bool = False) -> dict:
    try:
        state = json.loads((data_dir() / "pet_state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = None
    enabled = normalize_state(state)["enabled"]
    snap = snapshot(**legacy_quota_fetch_options(enabled))
    written = write_snapshot(snap)
    if not quiet:
        if written:
            print("updated local usage snapshot")
        else:
            print("usage unavailable; kept previous local snapshot", file=sys.stderr)
    return snap


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Map Grok remaining usage to a local snapshot"
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help=f"poll every {WATCH_SECS}s (Grok's own subscription watch interval)",
    )
    parser.add_argument("--interval", type=int, default=WATCH_SECS, help="watch interval seconds")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    try:
        snap = fetch_once(quiet=args.quiet)
        if args.watch:
            while True:
                time.sleep(max(15, args.interval))
                try:
                    fetch_once(quiet=args.quiet)
                except Exception as exc:
                    print(f"refresh failed: {redact_sensitive_text(exc)}", file=sys.stderr)
        return exit_code_for_snapshot(snap)
    except urllib.error.HTTPError as exc:
        print(f"HTTP {exc.code}: {redact_sensitive_text(exc.reason)}", file=sys.stderr)
        if exc.code in (401, 403):
            print("token rejected; run `grok login`", file=sys.stderr)
        return 1
    except SystemExit as exc:
        print(redact_sensitive_text(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"fatal: {redact_sensitive_text(exc)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
