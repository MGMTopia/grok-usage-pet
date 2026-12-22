"""Cursor and Grok Bot: state.vscdb login, token decryption, DashboardService requests."""

from __future__ import annotations

import base64
import json
import os
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from usage_model import (
    LEGACY_QUOTA_UNRECOGNIZED,
    SHARED_QUOTA_UNVERIFIED,
    SOURCE_ERROR,
    SOURCE_OK,
    SOURCE_UNAVAILABLE,
    ms_to_iso,
)
from .common import (
    _explicit_x_subscription,
    _used_percent,
    bounded_service_text,
    redact_sensitive_text,
)
from .windows_crypto import (
    _CURSOR_AES_PREFIX,
    _CURSOR_KEY_PREFIX,
    _windows_aes_gcm_decrypt,
    _windows_dpapi_unprotect,
)


CURSOR_RPC = "https://api2.cursor.sh/aiserver.v1.DashboardService"
CURSOR_SAFE_STORAGE_PREFIX = "cursor-safe-storage:v1:"

def find_cursor_db() -> Path | None:
    home = Path.home()
    if sys.platform == "darwin":
        roots = [home / "Library" / "Application Support"]
    elif os.name == "nt":
        roots = [home / "AppData" / "Roaming"]
    else:
        roots = [home / ".config"]
    for root in roots:
        for name in ("Cursor", "Cursor Nightly", "Cursor Dev"):
            path = root / name / "User" / "globalStorage" / "state.vscdb"
            if path.exists():
                return path
    return None


def _cursor_local_state_path(db: Path) -> Path:
    # state.vscdb -> globalStorage -> User -> <Cursor app data>
    return db.parents[2] / "Local State"


def _cursor_os_crypt_key(db: Path) -> bytes:
    path = _cursor_local_state_path(db)
    if not path.is_file():
        raise RuntimeError("找不到 Cursor 的本机加密密钥，请先打开 Cursor 并登录")
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        encoded = state["os_crypt"]["encrypted_key"]
        if not isinstance(encoded, str):
            raise TypeError("encrypted_key")
        raw = base64.b64decode(encoded)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("Cursor 本机加密密钥无法读取") from exc
    if raw.startswith(_CURSOR_KEY_PREFIX):
        raw = raw[len(_CURSOR_KEY_PREFIX) :]
    try:
        return _windows_dpapi_unprotect(raw)
    except OSError as exc:
        raise RuntimeError("Cursor 本机加密密钥无法解密") from exc


def reveal_cursor_stored_token(stored: str, db: Path) -> str:
    """Return a usable Cursor access token.

    Current Cursor builds store accessToken with a cursor-safe-storage prefix.
    The bytes after that prefix are Chromium OSCrypt (v10 AES-GCM). The AES key
    lives in Local State and is wrapped with the current user's DPAPI. Older
    plaintext tokens are returned unchanged.
    """
    if not stored.startswith(CURSOR_SAFE_STORAGE_PREFIX):
        return stored
    if os.name != "nt":
        raise RuntimeError("Cursor 登录已在本机加密，当前系统还不能解密")
    try:
        blob = base64.b64decode(stored[len(CURSOR_SAFE_STORAGE_PREFIX) :], validate=True)
    except (ValueError, TypeError) as exc:
        raise RuntimeError("Cursor 登录加密数据已损坏") from exc
    if not blob.startswith(_CURSOR_AES_PREFIX) or len(blob) < 3 + 12 + 16:
        raise RuntimeError("Cursor 登录使用了无法识别的加密格式")
    key = _cursor_os_crypt_key(db)
    try:
        plain = _windows_aes_gcm_decrypt(key, blob[3:15], blob[15:])
    except OSError as exc:
        raise RuntimeError("Cursor 登录无法解密，请保持 Cursor 已登录后重试") from exc
    try:
        text = plain.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise RuntimeError("Cursor 登录解密结果无效") from exc
    if not text:
        raise RuntimeError("Cursor 登录解密结果为空")
    return text


def cursor_rpc(token: str, method: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        f"{CURSOR_RPC}/{method}",
        data=json.dumps(body or {}).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_cursor_token() -> dict | None:
    db = find_cursor_db()
    if db is None or not db.exists():
        return None
    con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        cur = con.cursor()

        def get(key: str) -> str | None:
            cur.execute("SELECT value FROM ItemTable WHERE key=?", (key,))
            row = cur.fetchone()
            if not row:
                return None
            val = row[0]
            return val.decode("utf-8") if isinstance(val, bytes) else val

        token = get("cursorAuth/accessToken")
        if not token:
            return None
        token = reveal_cursor_stored_token(token, db)
        return {
            "token": token,
            "email": get("cursorAuth/cachedEmail"),
            "plan": get("cursorAuth/stripeMembershipType"),
            "status": get("cursorAuth/stripeSubscriptionStatus"),
        }
    finally:
        con.close()


def _empty_cursor_result(message: str, plan: str | None = None) -> dict:
    return {
        "source_status": SOURCE_ERROR,
        "cursor_plan": bounded_service_text(plan, limit=120),
        "grok_bot": {
            "used_percent": None,
            "remaining_percent": None,
            "resets_at": None,
        },
        "cursor_monthly": {
            "billing_cycle_end": None,
            "included_limit_cents": None,
            "included_used_cents": None,
            "display_message": None,
            "on_demand_allowed": None,
            "cursor_models": {
                "hint": "Composer / Cursor Grok 等自有模型",
                "used_percent": None,
                "remaining_percent": None,
                "display_message": None,
            },
            "other_models": {
                "hint": "GPT / Claude 等第三方模型",
                "used_percent": None,
                "remaining_percent": None,
                "display_message": None,
            },
        },
        "errors": {"cursor": message},
    }


GROK_BOT_CACHE_SUFFIX = ".weekly-usage.cache"
GROK_BOT_CACHE_MAX_AGE = timedelta(hours=24)
GROK_BOT_CACHE_MAX_BYTES = 64 * 1024


def _grok_bot_cache_dir() -> Path:
    roaming = os.environ.get("APPDATA")
    base = Path(roaming) if roaming else Path.home() / "AppData" / "Roaming"
    return base / "Grok Bot" / "sand-client-persistence"


def read_grok_bot_cache(now: datetime | None = None) -> dict | None:
    """Grok Bot's own cached weekly-usage reading, for when the dashboard call fails.

    The desktop app keeps each slice in a file whose name is the base32 slice
    key. Only files named ``…weekly-usage.cache`` are opened, so transcripts
    and other slices are never read.
    """
    now = now or datetime.now(timezone.utc)
    best = None
    try:
        names = os.listdir(_grok_bot_cache_dir())
    except OSError:
        return None
    for name in names:
        stem = name[:-5] if name.endswith(".blob") else name
        try:
            key = base64.b32decode(stem.upper() + "=" * (-len(stem) % 8)).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        if not key.endswith(GROK_BOT_CACHE_SUFFIX):
            continue
        path = _grok_bot_cache_dir() / name
        try:
            if path.is_symlink() or path.stat().st_size > GROK_BOT_CACHE_MAX_BYTES:
                continue
            reading = json.loads(path.read_text(encoding="utf-8"))["value"]["reading"]
            used = _used_percent(reading["usage"]["percentUsed"])
            read_at = datetime.fromtimestamp(float(reading["readAtMs"]) / 1000, timezone.utc)
            reset_ms = reading["usage"].get("nextResetMs")
            reset = (datetime.fromtimestamp(float(reset_ms) / 1000, timezone.utc).isoformat()
                     if isinstance(reset_ms, (int, float)) and not isinstance(reset_ms, bool) else None)
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            continue
        if used is None or not timedelta(minutes=-5) <= now - read_at <= GROK_BOT_CACHE_MAX_AGE:
            continue
        if best is None or read_at > best["read_at"]:
            best = {"used_percent": min(used, 100.0), "resets_at": reset, "read_at": read_at}
    if best is not None:
        best["read_at"] = best["read_at"].isoformat()
    return best


def fetch_cursor() -> dict | None:
    try:
        creds = load_cursor_token()
    except RuntimeError as exc:
        return _empty_cursor_result(str(exc))
    if not creds:
        return None
    token = creds["token"]
    bot = {}
    period = {}
    plan = {}
    hard = {}
    errors = {}
    try:
        bot = cursor_rpc(token, "GetSandUsageStatus")
    except Exception as exc:
        errors["grok_bot"] = redact_sensitive_text(exc)
    try:
        period = cursor_rpc(token, "GetCurrentPeriodUsage")
    except Exception as exc:
        errors["cursor_period"] = redact_sensitive_text(exc)
    try:
        plan = cursor_rpc(token, "GetPlanInfo")
    except Exception as exc:
        errors["cursor_plan"] = redact_sensitive_text(exc)
    try:
        hard = cursor_rpc(token, "GetHardLimit")
    except Exception as exc:
        errors["cursor_hard_limit"] = redact_sensitive_text(exc)

    plan_info = plan.get("planInfo") or {}
    plan_name = plan_info.get("planName") or creds.get("plan")
    if _explicit_x_subscription(plan_name):
        return {
            "source_status": SOURCE_UNAVAILABLE,
            "quota_schema": SHARED_QUOTA_UNVERIFIED,
            "cursor_plan": bounded_service_text(plan_name, limit=120),
        }

    used = _used_percent(bot.get("usagePercent"))
    reset = bot.get("nextResetTimestampUtc") if bot else None
    bot_cache = None
    if used is None:
        # Offline fallback: the Grok Bot app's own last reading on this PC.
        bot_cache = read_grok_bot_cache()
        if bot_cache is not None:
            used, reset = bot_cache["used_percent"], bot_cache["resets_at"]
            errors.pop("grok_bot", None)
    plan_usage = period.get("planUsage") or {}
    limit_cents = plan_usage.get("limit")
    included_cents = plan_usage.get("includedSpend")
    models_used = _used_percent(plan_usage.get("autoPercentUsed"))
    other_used = _used_percent(plan_usage.get("apiPercentUsed"))

    bot_remaining = max(0.0, 100.0 - used) if used is not None else None
    cursor_remaining = max(0.0, 100.0 - models_used) if models_used is not None else None
    other_remaining = max(0.0, 100.0 - other_used) if other_used is not None else None
    usable = any(value is not None for value in (bot_remaining, cursor_remaining, other_remaining))
    quota_schema = (
        LEGACY_QUOTA_UNRECOGNIZED
        if not usable and "grok_bot" not in errors and "cursor_period" not in errors
        else None
    )

    return {
        "source_status": SOURCE_OK if usable else SOURCE_ERROR,
        "quota_schema": quota_schema,
        "cursor_plan": bounded_service_text(plan_name, limit=120),
        "grok_bot": {
            "used_percent": used,
            "remaining_percent": bot_remaining,
            "resets_at": reset,
            **({"source": "grok_bot_app", "read_at": bot_cache["read_at"]} if bot_cache else {}),
        },
        "cursor_monthly": {
            "billing_cycle_end": ms_to_iso(period.get("billingCycleEnd")),
            "included_limit_cents": limit_cents,
            "included_used_cents": included_cents,
            "display_message": bounded_service_text(period.get("displayMessage")),
            "on_demand_allowed": (
                not hard["noUsageBasedAllowed"] if isinstance(hard.get("noUsageBasedAllowed"), bool) else None
            ),
            "cursor_models": {
                "hint": "Composer / Cursor Grok 等自有模型",
                "used_percent": models_used,
                "remaining_percent": cursor_remaining,
                "display_message": bounded_service_text(period.get("autoModelSelectedDisplayMessage")),
            },
            "other_models": {
                "hint": "GPT / Claude 等第三方模型",
                "used_percent": other_used,
                "remaining_percent": other_remaining,
                "display_message": bounded_service_text(period.get("namedModelSelectedDisplayMessage")),
            },
        },
        "errors": errors or None,
    }
