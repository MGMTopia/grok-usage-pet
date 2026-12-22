"""SuperGrok / Grok Build: ~/.grok/auth.json login, OIDC refresh and CLI-proxy requests."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .common import (
    AuthFileChangedError,
    REFRESH_SKEW_SECS,
    _AUTH_REVISION_UNSET,
    _read_auth_json,
    _token_expired,
    _write_auth,
)


BILLING_URL = "https://cli-chat-proxy.grok.com/v1/billing?format=credits"
SETTINGS_URL = "https://cli-chat-proxy.grok.com/v1/settings"

GROK_OIDC_ISSUER = "https://auth.x.ai"
GROK_OIDC_HOST = "auth.x.ai"

def grok_home() -> Path:
    env = os.environ.get("GROK_HOME")
    return Path(env) if env else Path.home() / ".grok"


def grok_auth_file() -> Path:
    return grok_home() / "auth.json"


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
