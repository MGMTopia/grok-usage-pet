"""Codex / ChatGPT: ~/.codex/auth.json login, OAuth refresh and usage requests."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from usage_model import (
    SOURCE_ERROR,
    SOURCE_OK,
    SOURCE_UNAVAILABLE,
    as_float,
)
from .common import (
    AuthFileChangedError,
    REFRESH_SKEW_SECS,
    _AUTH_REVISION_UNSET,
    _epoch_to_iso,
    _jwt_expiry,
    _read_auth_json,
    _write_auth,
    redact_sensitive_text,
)


CODEX_USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"
CODEX_TOKEN_URL = "https://auth.openai.com/oauth/token"

CODEX_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"

def codex_home() -> Path:
    env = os.environ.get("CODEX_HOME")
    return Path(env) if env else Path.home() / ".codex"


def codex_auth_file() -> Path:
    return codex_home() / "auth.json"


def _codex_window(raw: dict | None) -> dict:
    data = raw if isinstance(raw, dict) else {}
    used = as_float(data.get("used_percent"))
    remaining = max(0.0, 100.0 - used) if used is not None else None
    seconds = as_float(data.get("limit_window_seconds"))
    hint = ""
    if seconds is not None:
        hours = int(seconds) // 3600
        if hours >= 24:
            hint = f"{hours // 24} 天窗口"
        elif hours:
            hint = f"{hours} 小时窗口"
    resets_at = _epoch_to_iso(data.get("reset_at"))
    if resets_at is None and data.get("reset_after_seconds") is not None:
        try:
            resets_at = _epoch_to_iso(time.time() + float(data["reset_after_seconds"]))
        except (TypeError, ValueError):
            resets_at = None
    return {
        "used_percent": used,
        "remaining_percent": remaining,
        "resets_at": resets_at,
        "window_seconds": int(seconds) if seconds is not None else None,
        "hint": hint,
    }


def refresh_codex_auth(
    data: dict,
    *,
    expected_revision: str | None | object = _AUTH_REVISION_UNSET,
) -> dict:
    tokens = data.get("tokens")
    if not isinstance(tokens, dict):
        raise RuntimeError("Codex 登录已过期，请先运行 codex login")
    refresh = tokens.get("refresh_token")
    if not refresh:
        raise RuntimeError("Codex 登录已过期，请先运行 codex login")
    body = urllib.parse.urlencode(
        {
            "grant_type": "refresh_token",
            "refresh_token": refresh,
            "client_id": CODEX_CLIENT_ID,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        CODEX_TOKEN_URL,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError("Codex 登录已过期，请先运行 codex login") from exc
    access = payload.get("access_token")
    if not access:
        raise RuntimeError("Codex 登录刷新失败，请先运行 codex login")
    tokens["access_token"] = access
    if payload.get("refresh_token"):
        tokens["refresh_token"] = payload["refresh_token"]
    if payload.get("id_token"):
        tokens["id_token"] = payload["id_token"]
    data["tokens"] = tokens
    data["last_refresh"] = datetime.now(timezone.utc).isoformat()
    _write_auth(codex_auth_file(), data, expected_revision=expected_revision)
    return data


def load_codex_auth(*, force_refresh: bool = False, _allow_revision_retry: bool = True) -> dict | None:
    path = codex_auth_file()
    if not path.exists():
        return None
    try:
        data, revision = _read_auth_json(path)
    except (OSError, json.JSONDecodeError):
        raise RuntimeError("Codex 登录文件损坏，请先运行 codex login")
    if not isinstance(data, dict):
        raise RuntimeError("Codex 登录文件损坏，请先运行 codex login")
    mode = str(data.get("auth_mode") or "").lower()
    if mode in {"apikey", "api_key", "api"} or (data.get("OPENAI_API_KEY") and not (data.get("tokens") or {}).get("access_token")):
        return {"mode": "apikey"}
    tokens = data.get("tokens")
    if not isinstance(tokens, dict) or not tokens.get("access_token"):
        return None
    access = str(tokens.get("access_token"))
    exp = _jwt_expiry(access)
    stale = force_refresh or (exp is not None and exp <= datetime.now(timezone.utc) + timedelta(seconds=REFRESH_SKEW_SECS))
    if stale:
        try:
            data = refresh_codex_auth(data, expected_revision=revision)
            tokens = data.get("tokens") or {}
            access = str(tokens.get("access_token") or "")
        except AuthFileChangedError:
            if _allow_revision_retry:
                return load_codex_auth(force_refresh=False, _allow_revision_retry=False)
            raise
        except RuntimeError:
            if force_refresh or not access:
                raise
            if exp is not None and exp <= datetime.now(timezone.utc):
                raise
    if not access:
        raise RuntimeError("Codex 登录无 token，请先运行 codex login")
    return {
        "mode": "chatgpt",
        "access_token": access,
        "account_id": tokens.get("account_id") or None,
    }


def _codex_get(url: str, access: str, account_id: str | None) -> dict:
    headers = {
        "Authorization": f"Bearer {access}",
        "Accept": "application/json",
        "User-Agent": "codex-cli",
    }
    if account_id:
        headers["ChatGPT-Account-Id"] = str(account_id)
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError("Codex 额度接口返回异常")
    return payload


def fetch_codex() -> dict | None:
    try:
        creds = load_codex_auth()
    except RuntimeError as exc:
        return {"source_status": SOURCE_ERROR, "errors": {"codex": redact_sensitive_text(exc)}}
    if creds is None:
        return None
    if creds.get("mode") == "apikey":
        return {
            "source_status": SOURCE_UNAVAILABLE,
            "plan_type": "api",
            "primary": {"remaining_percent": None, "used_percent": None, "resets_at": None, "hint": "API Key 按量计费，没有套餐剩余百分比"},
            "secondary": {"remaining_percent": None, "used_percent": None, "resets_at": None, "hint": ""},
            "errors": {"codex": "Codex 当前为 API Key 计费，没有套餐剩余百分比。请用 ChatGPT 登录 Codex。"},
        }
    access = str(creds.get("access_token") or "")
    account_id = creds.get("account_id")
    try:
        try:
            payload = _codex_get(CODEX_USAGE_URL, access, account_id)
        except urllib.error.HTTPError as exc:
            if exc.code not in (401, 403):
                raise
            creds = load_codex_auth(force_refresh=True) or {}
            access = str(creds.get("access_token") or "")
            account_id = creds.get("account_id")
            payload = _codex_get(CODEX_USAGE_URL, access, account_id)
    except Exception as exc:
        return {"source_status": SOURCE_ERROR, "errors": {"codex": redact_sensitive_text(exc)}}
    rate = payload.get("rate_limit") if isinstance(payload.get("rate_limit"), dict) else {}
    primary = _codex_window(rate.get("primary_window"))
    secondary = _codex_window(rate.get("secondary_window"))
    credits = payload.get("credits") if isinstance(payload.get("credits"), dict) else {}
    extras: list[str] = []
    plan = payload.get("plan_type")
    if plan:
        extras.append(f"ChatGPT {plan}")
    balance = credits.get("balance")
    if balance not in (None, ""):
        extras.append(f"额外 credits {balance}")
    usable = primary.get("remaining_percent") is not None or secondary.get("remaining_percent") is not None
    if not primary.get("hint"):
        primary["hint"] = "5 小时窗口"
    if not secondary.get("hint"):
        secondary["hint"] = "7 天窗口"
    primary["extra"] = extras
    secondary["extra"] = extras
    return {
        "source_status": SOURCE_OK if usable else SOURCE_ERROR,
        "plan_type": plan,
        "primary": primary,
        "secondary": secondary,
        "errors": None if usable else {"codex": "Codex 接口未返回有效额度数据"},
    }
