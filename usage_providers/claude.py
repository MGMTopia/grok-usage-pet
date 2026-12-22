"""Claude Code / Claude Desktop: credentials file, Credential Manager, desktop token cache,
OAuth refresh, usage requests and the local usage-history fallback."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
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
    _auth_revision,
    _epoch_to_iso,
    _read_auth_json,
    _replace_auth_file,
    _write_auth,
    redact_sensitive_text,
)
from .windows_crypto import (
    _CURSOR_AES_PREFIX,
    _CURSOR_KEY_PREFIX,
    _windows_aes_gcm_decrypt,
    _windows_aes_gcm_encrypt,
    _windows_dpapi_unprotect,
)


CLAUDE_USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
CLAUDE_TOKEN_URL = "https://console.anthropic.com/v1/oauth/token"
CLAUDE_OAUTH_BETA = "oauth-2025-04-20"
CLAUDE_USAGE_HOST = "api.anthropic.com"
CLAUDE_TOKEN_HOST = "console.anthropic.com"
_CLAUDE_CRED_TARGET = "Claude Code-credentials"

def claude_config_dir() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env) if env else Path.home() / ".claude"


def claude_credentials_file() -> Path:
    return claude_config_dir() / ".credentials.json"


def _claude_https_url(url: str, *, host: str, path: str) -> str:
    parsed = urllib.parse.urlparse(str(url or "").strip())
    if (
        parsed.scheme != "https"
        or (parsed.hostname or "").lower() != host
        or parsed.port not in (None, 443)
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path.rstrip("/") != path.rstrip("/")
    ):
        raise RuntimeError("Claude 额度地址无效")
    return urllib.parse.urlunparse(("https", host, path, "", "", ""))


def _claude_plan_label(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = re.sub(r"[^A-Za-z0-9_-]", "", value)[:32]
    return text or None


def _claude_used_percent(value: object) -> float | None:
    """Claude reports utilization as percent already used, on a 0–100 scale."""
    used = as_float(value)
    if used is None or used < 0:
        return None
    return min(100.0, used)


def _claude_bucket(raw: object, *, hint: str) -> dict:
    data = raw if isinstance(raw, dict) else {}
    used = _claude_used_percent(data.get("utilization"))
    remaining = max(0.0, 100.0 - used) if used is not None else None
    resets = data.get("resets_at")
    resets_at = resets if isinstance(resets, str) and resets else _epoch_to_iso(resets)
    return {
        "used_percent": used,
        "remaining_percent": remaining,
        "resets_at": resets_at,
        "hint": hint,
    }


def _claude_oauth_block(data: dict) -> dict | None:
    block = data.get("claudeAiOauth")
    if isinstance(block, dict) and isinstance(block.get("accessToken"), str) and block.get("accessToken"):
        return block
    if isinstance(data.get("accessToken"), str) and data.get("accessToken") and not isinstance(block, dict):
        return data
    return None


def _claude_is_api_key(data: dict) -> bool:
    if _claude_oauth_block(data) is not None:
        return False
    for key in ("apiKey", "primaryApiKey", "ANTHROPIC_API_KEY"):
        if data.get(key):
            return True
    return False


def _claude_expiry(oauth: dict) -> datetime | None:
    number = as_float(oauth.get("expiresAt"))
    if number is None:
        return None
    if number >= 1e11:
        number /= 1000.0
    try:
        return datetime.fromtimestamp(number, tz=timezone.utc)
    except (OSError, OverflowError, ValueError):
        return None


def _claude_expires_at_value(previous: object, expires_in: int) -> int:
    epoch_s = (datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))).timestamp()
    prev = as_float(previous)
    if prev is not None and prev < 1e11:
        return int(epoch_s)
    return int(epoch_s * 1000)


def _claude_credman_targets() -> tuple[str, ...]:
    suffix = hashlib.sha256(str(claude_config_dir()).encode("utf-8")).hexdigest()[:8]
    return (_CLAUDE_CRED_TARGET, f"{_CLAUDE_CRED_TARGET}-{suffix}")


def _read_windows_credential(target: str) -> tuple[bytes, str | None] | None:
    """Read one generic credential blob. Missing targets return None."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    adv.CredReadW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(CREDENTIAL)),
    ]
    adv.CredReadW.restype = wintypes.BOOL
    adv.CredFree.argtypes = [ctypes.c_void_p]
    found = ctypes.POINTER(CREDENTIAL)()
    if not adv.CredReadW(target, 1, 0, ctypes.byref(found)):
        if ctypes.get_last_error() == 1168:
            return None
        raise RuntimeError("无法读取 Claude 本机登录")
    try:
        item = found.contents
        blob = b""
        if item.CredentialBlob and item.CredentialBlobSize:
            blob = ctypes.string_at(item.CredentialBlob, item.CredentialBlobSize)
        username = item.UserName or None
        return bytes(blob), username, int(item.Persist or 2)
    finally:
        adv.CredFree(found)


def _write_windows_credential(target: str, blob: bytes, username: str | None, persist: int = 2) -> None:
    if os.name != "nt":
        raise RuntimeError("Claude 登录刷新失败，请先在 Claude Code 中运行 /login")
    import ctypes
    from ctypes import wintypes

    class FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    buffer = ctypes.create_string_buffer(blob)
    cred = CREDENTIAL()
    cred.Type = 1
    cred.TargetName = target
    cred.CredentialBlobSize = len(blob)
    cred.CredentialBlob = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))
    cred.Persist = int(persist or 2)
    cred.UserName = username
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    adv.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIAL), wintypes.DWORD]
    adv.CredWriteW.restype = wintypes.BOOL
    if not adv.CredWriteW(ctypes.byref(cred), 0):
        raise RuntimeError("Claude 登录刷新失败，请先在 Claude Code 中运行 /login")


def _read_claude_credman() -> dict | None:
    if os.name != "nt":
        return None
    for target in _claude_credman_targets():
        found = _read_windows_credential(target)
        if found is None:
            continue
        blob, username, persist = found
        try:
            payload = json.loads(blob.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError):
            raise RuntimeError("Claude 登录文件损坏，请先在 Claude Code 中运行 /login")
        if not isinstance(payload, dict):
            raise RuntimeError("Claude 登录文件损坏，请先在 Claude Code 中运行 /login")
        return {
            "data": payload,
            "revision": hashlib.sha256(blob).hexdigest(),
            "target": target,
            "username": username,
            "persist": persist,
            "store": "credman",
        }
    return None


def _write_claude_credman(loaded: dict, data: dict) -> None:
    target = str(loaded.get("target") or "")
    if target not in _claude_credman_targets():
        raise RuntimeError("Claude 登录刷新失败，请先在 Claude Code 中运行 /login")
    current = _read_windows_credential(target)
    current_revision = hashlib.sha256(current[0]).hexdigest() if current else None
    if current_revision != loaded.get("revision"):
        raise AuthFileChangedError("登录文件已被其他进程更新，已保留较新内容")
    raw = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    _write_windows_credential(target, raw, loaded.get("username"), int(loaded.get("persist") or 2))


def claude_desktop_dir() -> Path | None:
    env = os.environ.get("CLAUDE_DESKTOP_DATA")
    if env:
        path = Path(env)
        if (path / "config.json").is_file() and (path / "Local State").is_file():
            return path
        return None
    base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "Claude-Data"
    if not base.is_dir():
        return None
    found = [
        child
        for child in base.iterdir()
        if child.is_dir() and (child / "config.json").is_file() and (child / "Local State").is_file()
    ]
    if not found:
        return None
    found.sort(key=lambda child: (child / "config.json").stat().st_mtime, reverse=True)
    return found[0]


def _os_crypt_key(local_state: Path) -> bytes:
    try:
        state = json.loads(local_state.read_text(encoding="utf-8"))
        encoded = state["os_crypt"]["encrypted_key"]
        if not isinstance(encoded, str):
            raise TypeError("encrypted_key")
        raw = base64.b64decode(encoded)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("Claude 桌面登录无法解密，请保持 Claude 已登录后重试") from exc
    if raw.startswith(_CURSOR_KEY_PREFIX):
        raw = raw[len(_CURSOR_KEY_PREFIX) :]
    try:
        return _windows_dpapi_unprotect(raw)
    except OSError as exc:
        raise RuntimeError("Claude 桌面登录无法解密，请保持 Claude 已登录后重试") from exc


def _decrypt_safe_storage(text: str, key: bytes) -> str:
    try:
        blob = base64.b64decode(text, validate=True)
    except (ValueError, TypeError) as exc:
        raise RuntimeError("Claude 桌面登录加密数据已损坏") from exc
    if not blob.startswith(_CURSOR_AES_PREFIX) or len(blob) < 3 + 12 + 16:
        raise RuntimeError("Claude 桌面登录使用了无法识别的加密格式")
    try:
        plain = _windows_aes_gcm_decrypt(key, blob[3:15], blob[15:])
    except OSError as exc:
        raise RuntimeError("Claude 桌面登录无法解密，请保持 Claude 已登录后重试") from exc
    try:
        return plain.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise RuntimeError("Claude 桌面登录解密结果无效") from exc


def _encrypt_safe_storage(text: str, key: bytes) -> str:
    nonce = os.urandom(12)
    try:
        cipher_and_tag = _windows_aes_gcm_encrypt(key, nonce, text.encode("utf-8"))
    except OSError as exc:
        raise RuntimeError("Claude 登录刷新失败，请先打开 Claude 桌面版") from exc
    return base64.b64encode(_CURSOR_AES_PREFIX + nonce + cipher_and_tag).decode("ascii")


def _claude_pick_desktop_entry(cache: dict) -> tuple[str, dict] | None:
    best_name = ""
    best_entry: dict | None = None
    best_score = -1
    for name, entry in cache.items():
        if not isinstance(name, str) or not isinstance(entry, dict):
            continue
        token = entry.get("token")
        if not isinstance(token, str) or not token.startswith("sk-ant-"):
            continue
        if "api.anthropic.com" not in name:
            continue
        score = 0
        if "user:sessions:claude_code" in name:
            score += 4
        if "user:inference" in name:
            score += 2
        if isinstance(entry.get("refreshToken"), str) and entry.get("refreshToken"):
            score += 1
        if score > best_score:
            best_score = score
            best_name = name
            best_entry = entry
    if best_entry is None:
        return None
    return best_name, best_entry


def _read_claude_desktop_cache() -> dict | None:
    if os.name != "nt":
        return None
    folder = claude_desktop_dir()
    if folder is None:
        return None
    config_path = folder / "config.json"
    try:
        raw = config_path.read_bytes()
        cfg = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Claude 桌面登录无法读取，请保持 Claude 已登录后重试") from exc
    if not isinstance(cfg, dict):
        raise RuntimeError("Claude 桌面登录无法读取，请保持 Claude 已登录后重试")
    field = "oauth:tokenCacheV2" if isinstance(cfg.get("oauth:tokenCacheV2"), str) else "oauth:tokenCache"
    encoded = cfg.get(field)
    if not isinstance(encoded, str) or not encoded:
        return None
    key = _os_crypt_key(folder / "Local State")
    cache = json.loads(_decrypt_safe_storage(encoded, key))
    if not isinstance(cache, dict):
        raise RuntimeError("Claude 桌面登录无法读取，请保持 Claude 已登录后重试")
    picked = _claude_pick_desktop_entry(cache)
    if picked is None:
        return None
    entry_name, entry = picked
    return {
        "config_path": config_path,
        "revision": hashlib.sha256(raw).hexdigest(),
        "field": field,
        "encoded": encoded,
        "entry": entry_name,
        "token": entry.get("token"),
        "refresh_token": entry.get("refreshToken") or None,
        "expires_at": entry.get("expiresAt"),
        "subscription": _claude_plan_label(entry.get("subscriptionType")),
    }


def _claude_desktop_session(loaded: dict) -> dict:
    return {
        "mode": "oauth",
        "access_token": str(loaded.get("token") or ""),
        "refresh_token": loaded.get("refresh_token") or None,
        "expires_at": _claude_expiry({"expiresAt": loaded.get("expires_at")}),
        "subscription": loaded.get("subscription"),
        "store": "desktop",
        "revision": loaded.get("revision"),
        "config_path": loaded.get("config_path"),
        "cache_field": loaded.get("field"),
        "cache_entry": loaded.get("entry"),
        "encoded": loaded.get("encoded"),
        "data": None,
    }


def _write_claude_desktop_tokens(session: dict, access: str, refresh: str | None, expires_in: object) -> dict:
    path = session.get("config_path")
    if not isinstance(path, Path):
        raise RuntimeError("Claude 登录刷新失败，请先打开 Claude 桌面版")
    old = session.get("encoded")
    entry_name = session.get("cache_entry")
    if not isinstance(old, str) or not old or not isinstance(entry_name, str) or not entry_name:
        raise RuntimeError("Claude 登录刷新失败，请先打开 Claude 桌面版")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise RuntimeError("Claude 登录刷新失败，请先打开 Claude 桌面版") from exc
    if hashlib.sha256(raw).hexdigest() != session.get("revision"):
        raise AuthFileChangedError("登录文件已被其他进程更新，已保留较新内容")
    text = raw.decode("utf-8")
    if text.count(old) != 1:
        raise RuntimeError("Claude 登录刷新失败，请先打开 Claude 桌面版")
    key = _os_crypt_key(path.parent / "Local State")
    cache = json.loads(_decrypt_safe_storage(old, key))
    entry = cache.get(entry_name) if isinstance(cache, dict) else None
    if not isinstance(entry, dict):
        raise RuntimeError("Claude 登录刷新失败，请先打开 Claude 桌面版")
    entry["token"] = access
    if isinstance(refresh, str) and refresh:
        entry["refreshToken"] = refresh
    if expires_in:
        entry["expiresAt"] = int((datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))).timestamp() * 1000)
    updated = text.replace(old, _encrypt_safe_storage(json.dumps(cache, ensure_ascii=False, separators=(",", ":")), key), 1)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(updated, encoding="utf-8", newline="\n")
        if hashlib.sha256(path.read_bytes()).hexdigest() != session.get("revision"):
            raise AuthFileChangedError("登录文件已被其他进程更新，已保留较新内容")
        _replace_auth_file(tmp, path)
    except AuthFileChangedError:
        raise
    except OSError as exc:
        raise RuntimeError("Claude 登录刷新失败，请先打开 Claude 桌面版") from exc
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    refreshed = dict(session)
    refreshed["access_token"] = access
    if isinstance(refresh, str) and refresh:
        refreshed["refresh_token"] = refresh
    if expires_in:
        refreshed["expires_at"] = datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))
    try:
        refreshed["revision"] = hashlib.sha256(path.read_bytes()).hexdigest()
        cfg = json.loads(path.read_text(encoding="utf-8"))
        field = str(session.get("cache_field") or "")
        encoded = cfg.get(field) if isinstance(cfg, dict) else None
        if isinstance(encoded, str):
            refreshed["encoded"] = encoded
    except (OSError, json.JSONDecodeError, UnicodeError):
        pass
    return refreshed


def _claude_non_subscription_mode() -> str | None:
    names = (
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CODE_USE_VERTEX",
        "CLAUDE_CODE_USE_FOUNDRY",
    )
    if any(os.environ.get(name) for name in names):
        return "apikey"
    return None


def _claude_session_from_payload(data: dict, *, store: str, revision: str | None, loaded: dict | None = None) -> dict:
    if _claude_is_api_key(data):
        return {"mode": "apikey"}
    oauth = _claude_oauth_block(data)
    if oauth is None:
        return {"mode": "missing"}
    access = str(oauth.get("accessToken") or "")
    session = {
        "mode": "oauth",
        "access_token": access,
        "refresh_token": oauth.get("refreshToken") or None,
        "expires_at": _claude_expiry(oauth),
        "subscription": _claude_plan_label(oauth.get("subscriptionType")),
        "store": store,
        "revision": revision,
        "data": data,
    }
    if loaded:
        session["target"] = loaded.get("target")
        session["username"] = loaded.get("username")
        session["persist"] = loaded.get("persist")
    return session


def refresh_claude_auth(session: dict) -> dict:
    refresh = session.get("refresh_token")
    if not refresh:
        raise RuntimeError("Claude 登录已过期，请先在 Claude Code 中运行 /login")
    url = _claude_https_url(CLAUDE_TOKEN_URL, host=CLAUDE_TOKEN_HOST, path="/v1/oauth/token")
    body = json.dumps({"grant_type": "refresh_token", "refresh_token": refresh}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "anthropic-beta": CLAUDE_OAUTH_BETA,
            "User-Agent": "claude-cli",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 401, 403):
            raise RuntimeError("Claude 登录已过期，请先在 Claude Code 中运行 /login") from exc
        raise RuntimeError("Claude 登录刷新暂时失败") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("Claude 登录刷新失败，请先在 Claude Code 中运行 /login")
    access = payload.get("access_token")
    if not isinstance(access, str) or not access:
        raise RuntimeError("Claude 登录刷新失败，请先在 Claude Code 中运行 /login")
    new_refresh = payload.get("refresh_token") if isinstance(payload.get("refresh_token"), str) else None
    if session.get("store") == "desktop":
        return _write_claude_desktop_tokens(session, access, new_refresh, payload.get("expires_in"))
    data = session.get("data")
    if not isinstance(data, dict):
        raise RuntimeError("Claude 登录刷新失败，请先在 Claude Code 中运行 /login")
    oauth = _claude_oauth_block(data)
    if oauth is None:
        raise RuntimeError("Claude 登录刷新失败，请先在 Claude Code 中运行 /login")
    oauth["accessToken"] = access
    if isinstance(payload.get("refresh_token"), str) and payload.get("refresh_token"):
        oauth["refreshToken"] = payload["refresh_token"]
    expires_in = payload.get("expires_in")
    if expires_in:
        oauth["expiresAt"] = _claude_expires_at_value(oauth.get("expiresAt"), int(expires_in))
    if session.get("store") == "credman":
        _write_claude_credman(session, data)
    else:
        _write_auth(claude_credentials_file(), data, expected_revision=session.get("revision"))
    return _claude_session_from_payload(
        data,
        store=str(session.get("store") or "file"),
        revision=_auth_revision(claude_credentials_file()) if session.get("store") != "credman" else None,
        loaded=session if session.get("store") == "credman" else None,
    )


def load_claude_auth(*, force_refresh: bool = False, _allow_revision_retry: bool = True) -> dict | None:
    path = claude_credentials_file()
    session: dict | None = None
    if path.exists():
        try:
            data, revision = _read_auth_json(path)
        except (OSError, json.JSONDecodeError, RuntimeError):
            raise RuntimeError("Claude 登录文件损坏，请先在 Claude Code 中运行 /login")
        session = _claude_session_from_payload(data, store="file", revision=revision)
    else:
        loaded = _read_claude_credman()
        if loaded is not None:
            session = _claude_session_from_payload(
                loaded["data"],
                store="credman",
                revision=loaded.get("revision"),
                loaded=loaded,
            )
    if session is None or session.get("mode") == "missing":
        desktop = _read_claude_desktop_cache()
        if desktop is not None:
            session = _claude_desktop_session(desktop)
    if session is None or session.get("mode") == "missing":
        if _claude_non_subscription_mode():
            return {"mode": "apikey"}
        return None
    if session.get("mode") != "oauth":
        return session
    exp = session.get("expires_at")
    stale = force_refresh or (isinstance(exp, datetime) and exp <= datetime.now(timezone.utc) + timedelta(seconds=REFRESH_SKEW_SECS))
    if stale and session.get("refresh_token"):
        try:
            session = refresh_claude_auth(session)
        except AuthFileChangedError:
            if _allow_revision_retry:
                return load_claude_auth(force_refresh=False, _allow_revision_retry=False)
            raise
        except RuntimeError:
            access = str(session.get("access_token") or "")
            if force_refresh or not access:
                raise
            if isinstance(exp, datetime) and exp <= datetime.now(timezone.utc):
                raise
    if session.get("mode") == "oauth" and not session.get("access_token"):
        raise RuntimeError("Claude 登录无 token，请先在 Claude Code 中运行 /login")
    return session


def _claude_get(access: str) -> dict:
    url = _claude_https_url(CLAUDE_USAGE_URL, host=CLAUDE_USAGE_HOST, path="/api/oauth/usage")
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {access}",
            "Accept": "application/json",
            "anthropic-beta": CLAUDE_OAUTH_BETA,
            "User-Agent": "claude-cli",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError("Claude 额度接口返回异常")
    return payload


def _claude_api_key_result() -> dict:
    return {
        "source_status": SOURCE_UNAVAILABLE,
        "plan_type": "api",
        "primary": {"remaining_percent": None, "used_percent": None, "resets_at": None, "hint": "API Key 按量计费，没有套餐剩余百分比"},
        "secondary": {"remaining_percent": None, "used_percent": None, "resets_at": None, "hint": ""},
        "models": {},
        "errors": {"claude": "Claude 当前为 API Key 或云厂商计费，没有套餐剩余百分比。请用 Claude Code 订阅登录。"},
    }


_claude_cached: dict | None = None
_claude_cached_until = 0.0
CLAUDE_POLL_SECS = 120
CLAUDE_HISTORY_MAX_AGE_SECS = 24 * 60 * 60


def _claude_history_result(*, max_age_secs: float = CLAUDE_HISTORY_MAX_AGE_SECS) -> dict | None:
    """Read Claude Desktop's local usage samples without calling the network.

    ``fh`` and ``sd`` are used percents for the 5-hour and 7-day windows.
    """
    folder = claude_desktop_dir()
    if folder is None:
        return None
    path = folder / "plan-usage-history.json"
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return None
    samples = payload.get("samples") if isinstance(payload, dict) else None
    if not isinstance(samples, list):
        return None
    chosen: dict | None = None
    chosen_at: float | None = None
    for sample in samples:
        if not isinstance(sample, dict):
            continue
        usage = sample.get("u") if isinstance(sample.get("u"), dict) else {}
        if _claude_used_percent(usage.get("fh")) is None and _claude_used_percent(usage.get("sd")) is None:
            continue
        stamp = as_float(sample.get("t"))
        if stamp is None:
            continue
        if stamp > 1e12:
            stamp /= 1000.0
        if chosen_at is None or stamp >= chosen_at:
            chosen = usage
            chosen_at = stamp
    if chosen is None or chosen_at is None:
        return None
    if time.time() - chosen_at > max_age_secs:
        return None

    def window(used: object, hint: str) -> dict:
        used_pct = _claude_used_percent(used)
        remaining = max(0.0, 100.0 - used_pct) if used_pct is not None else None
        return {
            "used_percent": used_pct,
            "remaining_percent": remaining,
            "resets_at": None,
            "hint": hint,
        }

    primary = window(chosen.get("fh"), "5 小时窗口")
    secondary = window(chosen.get("sd"), "7 天窗口")
    if primary.get("remaining_percent") is None and secondary.get("remaining_percent") is None:
        return None
    return {
        "source_status": SOURCE_OK,
        "plan_type": None,
        "primary": primary,
        "secondary": secondary,
        "models": {},
        "extra_usage_percent": None,
        "errors": None,
    }


def _remember_claude(result: dict) -> dict:
    global _claude_cached, _claude_cached_until
    _claude_cached = result
    _claude_cached_until = time.time() + CLAUDE_POLL_SECS
    return result


def fetch_claude() -> dict | None:
    if _claude_cached is not None and time.time() < _claude_cached_until:
        return _claude_cached
    try:
        session = load_claude_auth()
    except RuntimeError as exc:
        return {"source_status": SOURCE_ERROR, "errors": {"claude": redact_sensitive_text(exc)}}
    if session is None or session.get("mode") == "missing":
        return None
    if session.get("mode") == "apikey":
        return _claude_api_key_result()
    access = str(session.get("access_token") or "")
    try:
        try:
            payload = _claude_get(access)
        except urllib.error.HTTPError as exc:
            if exc.code not in (401, 403):
                raise
            session = load_claude_auth(force_refresh=True) or {}
            if session.get("mode") != "oauth":
                raise RuntimeError("Claude 登录已过期，请先在 Claude Code 中运行 /login")
            payload = _claude_get(str(session.get("access_token") or ""))
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            history = _claude_history_result()
            if history is not None:
                return _remember_claude(history)
            return _remember_claude(
                {
                    "source_status": SOURCE_ERROR,
                    "errors": {"claude": "Claude 额度接口暂时繁忙，请稍后再试"},
                }
            )
        return {"source_status": SOURCE_ERROR, "errors": {"claude": redact_sensitive_text(exc)}}
    except Exception as exc:
        return {"source_status": SOURCE_ERROR, "errors": {"claude": redact_sensitive_text(exc)}}
    primary = _claude_bucket(payload.get("five_hour"), hint="5 小时窗口")
    secondary = _claude_bucket(payload.get("seven_day"), hint="7 天窗口")
    models = {}
    for key, raw in (
        ("opus", payload.get("seven_day_opus")),
        ("sonnet", payload.get("seven_day_sonnet")),
        ("cowork", payload.get("seven_day_cowork")),
    ):
        bucket = _claude_bucket(raw, hint="")
        if bucket.get("remaining_percent") is not None:
            models[key] = bucket
    if secondary.get("remaining_percent") is None and models:
        worst = min(float(bucket["remaining_percent"]) for bucket in models.values())
        secondary["remaining_percent"] = worst
        secondary["used_percent"] = max(0.0, 100.0 - worst)
        secondary["hint"] = "模型周额度"
    plan = _claude_plan_label(session.get("subscription"))
    extra_usage = payload.get("extra_usage") if isinstance(payload.get("extra_usage"), dict) else {}
    extra_used = _claude_used_percent(extra_usage.get("utilization")) if extra_usage.get("is_enabled") else None
    usable = primary.get("remaining_percent") is not None or secondary.get("remaining_percent") is not None or bool(models)
    return _remember_claude(
        {
            "source_status": SOURCE_OK if usable else SOURCE_ERROR,
            "plan_type": plan,
            "primary": primary,
            "secondary": secondary,
            "models": models,
            "extra_usage_percent": extra_used,
            "errors": None if usable else {"claude": "Claude 接口未返回有效额度数据"},
        }
    )
