#!/usr/bin/env python3
"""Fetch remaining Grok usage and map it to local files.

Reads (leave these where the apps put them):
  ~/.grok/auth.json                                  SuperGrok / Grok Build login
  %APPDATA%/Cursor/User/globalStorage/state.vscdb    Cursor login (Grok Bot)
  %APPDATA%/Cursor/Local State                       Cursor at-rest token key (Windows)
  ~/.codex/auth.json                                 Codex / ChatGPT login
  %USERPROFILE%/.claude/.credentials.json            Claude Code subscription login
  Windows Credential Manager "Claude Code-credentials"  same Claude login, when the file is absent

Writes snapshots to the OS app-data folder (%%LOCALAPPDATA%%/GrokUsagePet on
Windows, ~/Library/Application Support/GrokUsagePet on macOS).

Legacy weekly meters (the unified paid plan shares its allowance):
  SuperGrok  — Chat / Build / Imagine / Voice (CLI-proxy billing)
  Grok Bot   — metered on the Cursor account (DashboardService/GetSandUsageStatus)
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

APP_NAME = "GrokUsagePet"
BILLING_URL = "https://cli-chat-proxy.grok.com/v1/billing?format=credits"
SETTINGS_URL = "https://cli-chat-proxy.grok.com/v1/settings"
CURSOR_RPC = "https://api2.cursor.sh/aiserver.v1.DashboardService"
CURSOR_SAFE_STORAGE_PREFIX = "cursor-safe-storage:v1:"
_CURSOR_KEY_PREFIX = b"DPAPI"
_CURSOR_AES_PREFIX = b"v10"
CODEX_USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"
CODEX_TOKEN_URL = "https://auth.openai.com/oauth/token"
CLAUDE_USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
CLAUDE_TOKEN_URL = "https://console.anthropic.com/v1/oauth/token"
CLAUDE_OAUTH_BETA = "oauth-2025-04-20"
CLAUDE_USAGE_HOST = "api.anthropic.com"
CLAUDE_TOKEN_HOST = "console.anthropic.com"
_CLAUDE_CRED_TARGET = "Claude Code-credentials"
GROK_OIDC_ISSUER = "https://auth.x.ai"
GROK_OIDC_HOST = "auth.x.ai"
CODEX_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
WATCH_SECS = 60
REFRESH_SKEW_SECS = 300
_AUTH_REVISION_UNSET = object()
_SENSITIVE_TEXT_PATTERNS = (
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{12,}"),
    re.compile(
        r"(?i)\b(?:access_token|refresh_token|id_token|accessToken|refreshToken|authorization|api[_-]?key)"
        r"\b\s*[:=]\s*['\"]?[^'\"\s,;]{8,}"
    ),
    re.compile(r"\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9_]{12,})\b", re.IGNORECASE),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"),
)


def redact_sensitive_text(value: object, *, limit: int = 500) -> str:
    """Bound diagnostic text and remove common credential and URL-query shapes."""
    text = str(value).replace("\r", " ").replace("\n", " ")
    text = re.sub(r"(https://[^\s?]+)\?[^\s]+", r"\1?[redacted]", text, flags=re.IGNORECASE)
    for pattern in _SENSITIVE_TEXT_PATTERNS:
        text = pattern.sub("[redacted]", text)
    if len(text) > limit:
        text = text[: max(0, limit - 1)] + "…"
    return text


def bounded_service_text(value: object, *, limit: int = 240) -> str | None:
    """Return one bounded, redacted service label or None for non-text values."""
    if not isinstance(value, str):
        return None
    return redact_sensitive_text(value, limit=limit)


class AuthFileChangedError(RuntimeError):
    """Raised when another process updates an auth file during refresh."""


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def pack_id() -> str:
    return "windows" if is_frozen() else "source"


def app_data_name() -> str:
    return APP_NAME


def _migrate_legacy_data(base: Path, destination: Path) -> None:
    legacy = base / "GrokUsagePetKawaii"
    if not legacy.is_dir():
        return
    for name in ("pet_state.json", "usage.json", "usage.txt"):
        source = legacy / name
        target = destination / name
        if source.is_file() and not target.exists():
            try:
                shutil.copy2(source, target)
            except OSError:
                pass


def resource_dir() -> Path:
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def install_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def data_dir() -> Path:
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    path = base / app_data_name()
    path.mkdir(parents=True, exist_ok=True)
    _migrate_legacy_data(base, path)
    return path


def grok_home() -> Path:
    env = os.environ.get("GROK_HOME")
    return Path(env) if env else Path.home() / ".grok"


def grok_auth_file() -> Path:
    return grok_home() / "auth.json"


def codex_home() -> Path:
    env = os.environ.get("CODEX_HOME")
    return Path(env) if env else Path.home() / ".codex"


def codex_auth_file() -> Path:
    return codex_home() / "auth.json"


def claude_config_dir() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env) if env else Path.home() / ".claude"


def claude_credentials_file() -> Path:
    return claude_config_dir() / ".credentials.json"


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


def _parse_expires(iso: str | None) -> datetime | None:
    if not iso:
        return None
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None


def _token_expired(entry: dict, skew_secs: int = 0) -> bool:
    exp = _parse_expires(entry.get("expires_at"))
    if exp is None:
        return False
    return exp <= datetime.now(timezone.utc) + timedelta(seconds=skew_secs)


def _grok_https_url(url: str) -> str:
    parsed = urllib.parse.urlparse(str(url or "").strip())
    if (
        parsed.scheme != "https"
        or parsed.hostname != GROK_OIDC_HOST
        or parsed.port not in (None, 443)
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise RuntimeError("Grok 登录刷新地址无效")
    return urllib.parse.urlunparse(parsed)


def _oidc_token_url(issuer: str) -> str:
    base = _grok_https_url(issuer or GROK_OIDC_ISSUER).rstrip("/")
    url = f"{base}/.well-known/openid-configuration"
    req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    with urllib.request.urlopen(req, timeout=20) as resp:
        cfg = json.loads(resp.read().decode("utf-8"))
    token_url = cfg.get("token_endpoint")
    if not token_url:
        raise RuntimeError("无法发现 Grok 登录刷新地址")
    return _grok_https_url(str(token_url))


def _auth_revision(path: Path) -> str | None:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return None
    return hashlib.sha256(raw).hexdigest()


def _read_auth_json(path: Path) -> tuple[dict, str]:
    raw = path.read_bytes()
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError("登录文件顶层必须是对象")
    return payload, hashlib.sha256(raw).hexdigest()


def _windows_replace_file(replaced: Path, replacement: Path) -> None:
    import ctypes
    from ctypes import wintypes

    replace_file = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
    replace_file.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.LPVOID,
    ]
    replace_file.restype = wintypes.BOOL
    if not replace_file(str(replaced), str(replacement), None, 0, None, None):
        error = ctypes.get_last_error()
        raise OSError(error, ctypes.FormatError(error), str(replaced))


def _replace_auth_file(tmp: Path, path: Path) -> None:
    if os.name == "nt" and path.exists():
        # ReplaceFileW preserves the replaced file's DACL, encryption, and streams.
        _windows_replace_file(path, tmp)
    else:
        os.replace(tmp, path)


def _write_auth(
    path: Path,
    data: dict,
    *,
    expected_revision: str | None | object = _AUTH_REVISION_UNSET,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if expected_revision is not _AUTH_REVISION_UNSET and _auth_revision(path) != expected_revision:
        raise AuthFileChangedError("登录文件已被其他进程更新，已保留较新内容")
    original_mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
    # Auth files must never become group/world-readable after token refresh.
    secure_mode = original_mode & 0o700
    if not secure_mode:
        secure_mode = 0o600
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        if os.name != "nt":
            os.chmod(tmp, secure_mode)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        if expected_revision is not _AUTH_REVISION_UNSET and _auth_revision(path) != expected_revision:
            raise AuthFileChangedError("登录文件已被其他进程更新，已保留较新内容")
        _replace_auth_file(tmp, path)
        if os.name != "nt":
            os.chmod(path, secure_mode)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def refresh_grok_auth(
    data: dict,
    account_id: str,
    entry: dict,
    *,
    expected_revision: str | None | object = _AUTH_REVISION_UNSET,
) -> dict:
    refresh = entry.get("refresh_token")
    client_id = entry.get("oidc_client_id")
    issuer = entry.get("oidc_issuer") or GROK_OIDC_ISSUER
    if not refresh or not client_id:
        raise RuntimeError("Grok 登录已过期，请先运行 grok login")
    body = urllib.parse.urlencode(
        {
            "grant_type": "refresh_token",
            "refresh_token": refresh,
            "client_id": client_id,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        _oidc_token_url(str(issuer)),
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
        raise RuntimeError("Grok 登录已过期，请先运行 grok login") from exc
    access = payload.get("access_token")
    if not access:
        raise RuntimeError("Grok 登录刷新失败，请先运行 grok login")
    entry["key"] = access
    if payload.get("refresh_token"):
        entry["refresh_token"] = payload["refresh_token"]
    expires_in = payload.get("expires_in")
    if expires_in:
        end = datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))
        entry["expires_at"] = end.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    data[account_id] = entry
    _write_auth(grok_auth_file(), data, expected_revision=expected_revision)
    return entry


def load_token(*, force_refresh: bool = False, _allow_revision_retry: bool = True) -> tuple[str, dict]:
    auth_file = grok_auth_file()
    if not auth_file.exists():
        raise RuntimeError("未找到 Grok 登录，请先运行 grok login")
    data, revision = _read_auth_json(auth_file)
    if not data:
        raise RuntimeError("Grok 登录文件为空，请先运行 grok login")
    account_id, entry = next(iter(data.items()))
    if not isinstance(entry, dict):
        raise RuntimeError("Grok 登录文件损坏，请先运行 grok login")
    stale = force_refresh or _token_expired(entry, REFRESH_SKEW_SECS)
    if stale:
        try:
            entry = refresh_grok_auth(
                data,
                str(account_id),
                entry,
                expected_revision=revision,
            )
        except AuthFileChangedError:
            if _allow_revision_retry:
                return load_token(force_refresh=False, _allow_revision_retry=False)
            raise
        except RuntimeError:
            if force_refresh or _token_expired(entry, 0) or not entry.get("key"):
                raise
    token = entry.get("key")
    if not token:
        raise RuntimeError("Grok 登录无 token，请先运行 grok login")
    if _token_expired(entry, 0):
        raise RuntimeError("Grok 登录已过期，请先运行 grok login")
    return token, entry


def _cursor_local_state_path(db: Path) -> Path:
    # state.vscdb -> globalStorage -> User -> <Cursor app data>
    return db.parents[2] / "Local State"


def _windows_dpapi_unprotect(data: bytes) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    in_buf = ctypes.create_string_buffer(data)
    blob_in = DATA_BLOB(len(data), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    )
    if not ok:
        raise OSError(ctypes.get_last_error(), "CryptUnprotectData failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _windows_aes_gcm_decrypt(key: bytes, nonce: bytes, cipher_and_tag: bytes) -> bytes:
    import ctypes
    from ctypes import wintypes

    if len(cipher_and_tag) < 16:
        raise OSError("AES-GCM payload is truncated")

    class AUTH_INFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.ULONG),
            ("dwInfoVersion", wintypes.ULONG),
            ("pbNonce", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbNonce", wintypes.ULONG),
            ("pbAuthData", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbAuthData", wintypes.ULONG),
            ("pbTag", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbTag", wintypes.ULONG),
            ("pbMacContext", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbMacContext", wintypes.ULONG),
            ("cbAAD", wintypes.ULONG),
            ("cbData", ctypes.c_ulonglong),
            ("dwFlags", wintypes.ULONG),
        ]

    data = cipher_and_tag[:-16]
    tag = cipher_and_tag[-16:]
    bcrypt = ctypes.WinDLL("bcrypt", use_last_error=True)
    alg = ctypes.c_void_p()
    status = bcrypt.BCryptOpenAlgorithmProvider(
        ctypes.byref(alg), "AES", "Microsoft Primitive Provider", 0
    )
    if status != 0:
        raise OSError(f"BCryptOpenAlgorithmProvider {status:#x}")
    try:
        mode = ctypes.create_unicode_buffer("ChainingModeGCM")
        status = bcrypt.BCryptSetProperty(alg, "ChainingMode", mode, ctypes.sizeof(mode), 0)
        if status != 0:
            raise OSError(f"BCryptSetProperty {status:#x}")
        key_handle = ctypes.c_void_p()
        key_buf = ctypes.create_string_buffer(key)
        status = bcrypt.BCryptGenerateSymmetricKey(
            alg, ctypes.byref(key_handle), None, 0, key_buf, len(key), 0
        )
        if status != 0:
            raise OSError(f"BCryptGenerateSymmetricKey {status:#x}")
        try:
            nonce_buf = (ctypes.c_ubyte * len(nonce)).from_buffer_copy(nonce)
            tag_buf = (ctypes.c_ubyte * len(tag)).from_buffer_copy(tag)
            info = AUTH_INFO()
            info.cbSize = ctypes.sizeof(AUTH_INFO)
            info.dwInfoVersion = 1
            info.pbNonce = ctypes.cast(nonce_buf, ctypes.POINTER(ctypes.c_ubyte))
            info.cbNonce = len(nonce)
            info.pbTag = ctypes.cast(tag_buf, ctypes.POINTER(ctypes.c_ubyte))
            info.cbTag = len(tag)
            in_buf = ctypes.create_string_buffer(data)
            out_buf = ctypes.create_string_buffer(len(data))
            written = wintypes.ULONG(0)
            status = bcrypt.BCryptDecrypt(
                key_handle,
                in_buf,
                len(data),
                ctypes.byref(info),
                None,
                0,
                out_buf,
                len(data),
                ctypes.byref(written),
                0,
            )
            if status != 0:
                raise OSError(f"BCryptDecrypt {status:#x}")
            return out_buf.raw[: written.value]
        finally:
            bcrypt.BCryptDestroyKey(key_handle)
    finally:
        bcrypt.BCryptCloseAlgorithmProvider(alg, 0)


def _windows_aes_gcm_encrypt(key: bytes, nonce: bytes, plain: bytes) -> bytes:
    """Return ciphertext plus the 16-byte GCM tag."""
    import ctypes
    from ctypes import wintypes

    class AUTH_INFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.ULONG),
            ("dwInfoVersion", wintypes.ULONG),
            ("pbNonce", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbNonce", wintypes.ULONG),
            ("pbAuthData", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbAuthData", wintypes.ULONG),
            ("pbTag", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbTag", wintypes.ULONG),
            ("pbMacContext", ctypes.POINTER(ctypes.c_ubyte)),
            ("cbMacContext", wintypes.ULONG),
            ("cbAAD", wintypes.ULONG),
            ("cbData", ctypes.c_ulonglong),
            ("dwFlags", wintypes.ULONG),
        ]

    bcrypt = ctypes.WinDLL("bcrypt", use_last_error=True)
    alg = ctypes.c_void_p()
    status = bcrypt.BCryptOpenAlgorithmProvider(
        ctypes.byref(alg), "AES", "Microsoft Primitive Provider", 0
    )
    if status != 0:
        raise OSError(f"BCryptOpenAlgorithmProvider {status:#x}")
    try:
        mode = ctypes.create_unicode_buffer("ChainingModeGCM")
        status = bcrypt.BCryptSetProperty(alg, "ChainingMode", mode, ctypes.sizeof(mode), 0)
        if status != 0:
            raise OSError(f"BCryptSetProperty {status:#x}")
        key_handle = ctypes.c_void_p()
        key_buf = ctypes.create_string_buffer(key)
        status = bcrypt.BCryptGenerateSymmetricKey(
            alg, ctypes.byref(key_handle), None, 0, key_buf, len(key), 0
        )
        if status != 0:
            raise OSError(f"BCryptGenerateSymmetricKey {status:#x}")
        try:
            nonce_buf = (ctypes.c_ubyte * len(nonce)).from_buffer_copy(nonce)
            tag_buf = (ctypes.c_ubyte * 16)()
            info = AUTH_INFO()
            info.cbSize = ctypes.sizeof(AUTH_INFO)
            info.dwInfoVersion = 1
            info.pbNonce = ctypes.cast(nonce_buf, ctypes.POINTER(ctypes.c_ubyte))
            info.cbNonce = len(nonce)
            info.pbTag = ctypes.cast(tag_buf, ctypes.POINTER(ctypes.c_ubyte))
            info.cbTag = 16
            in_buf = ctypes.create_string_buffer(plain)
            out_buf = ctypes.create_string_buffer(len(plain))
            written = wintypes.ULONG(0)
            status = bcrypt.BCryptEncrypt(
                key_handle,
                in_buf,
                len(plain),
                ctypes.byref(info),
                None,
                0,
                out_buf,
                len(plain),
                ctypes.byref(written),
                0,
            )
            if status != 0:
                raise OSError(f"BCryptEncrypt {status:#x}")
            return out_buf.raw[: written.value] + bytes(tag_buf)
        finally:
            bcrypt.BCryptDestroyKey(key_handle)
    finally:
        bcrypt.BCryptCloseAlgorithmProvider(alg, 0)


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


def _explicit_x_subscription(plan: object) -> bool:
    # Tier names such as "Super" and installed app names alone don't identify
    # the account's billing scheme. Use only an explicit subscription label.
    return isinstance(plan, str) and re.fullmatch(
        r"(?:the )?x subscription(?:[\s:–—-]+(?:free|plus|premium|super|ultra|teams))?",
        " ".join(plan.casefold().split()),
    ) is not None


def _used_percent(value: object) -> float | None:
    number = None if isinstance(value, bool) else as_float(value)
    return number if number is not None and math.isfinite(number) and number >= 0 else None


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


def _b64url_json(segment: str) -> dict | None:
    try:
        padded = segment + "=" * (-len(segment) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def _jwt_expiry(token: str) -> datetime | None:
    parts = token.split(".")
    if len(parts) < 2:
        return None
    payload = _b64url_json(parts[1]) or {}
    try:
        return datetime.fromtimestamp(int(payload["exp"]), tz=timezone.utc)
    except (KeyError, TypeError, ValueError, OSError, OverflowError):
        return None


def _epoch_to_iso(value) -> str | None:
    number = as_float(value)
    if number is None:
        return None
    if number > 1e12:
        number /= 1000.0
    try:
        return datetime.fromtimestamp(number, tz=timezone.utc).isoformat()
    except (OSError, OverflowError, ValueError):
        return None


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


def get_json(url: str, token: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "x-xai-token-auth": "xai-grok-cli",
            "Accept": "application/json",
            "User-Agent": "grok-cli",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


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
