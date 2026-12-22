"""Shared helpers for every usage provider: app paths, redaction, auth-file IO, parsing."""

from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import shutil
import stat
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from usage_model import as_float


APP_NAME = "GrokUsagePet"
# fetch_usage.py and pet.py sit one folder above this package when run from source.
_SOURCE_ROOT = Path(__file__).resolve().parent.parent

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
    return _SOURCE_ROOT


def install_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return _SOURCE_ROOT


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
