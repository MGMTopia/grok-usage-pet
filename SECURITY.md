# Security and privacy

AI Quota Pet is local-first and has no telemetry, analytics, advertising,
crash-reporting service, or machine fingerprinting. Optional update checks
query only the GitHub Releases API for this repository. Installing an update
requires an explicit click, HTTPS, a strict versioned filename allowlist, an
immutable GitHub Release, matching API asset digests, and a matching SHA256
checksum file. There is no silent replacement and no other update server.

## Local credentials

The app does not require a separate account. It uses existing local sessions:

Legacy SuperGrok, Grok Bot, and Cursor quota are opt-in in the desktop app.
When those switches are off, the desktop app skips their credential reads
and quota requests. The X Subscription shared allowance is not fetched.

- Reads the first Grok account from `GROK_HOME/auth.json`, or
  `%USERPROFILE%\.grok\auth.json` by default.
- Opens Cursor's `state.vscdb` in read-only SQLite mode to obtain the local
  access token and account metadata. When that token is stored with the
  `cursor-safe-storage:v1:` prefix, the app also reads Cursor's `Local State`
  `os_crypt.encrypted_key`, unwraps it with the current user's DPAPI on
  Windows, and decrypts the token in memory. The decrypted token is not
  written to the snapshot or back to Cursor's files.
- Never writes to Cursor's database or `Local State`.
- Reads ChatGPT-login Codex credentials from `%USERPROFILE%\.codex\auth.json`
  (or `CODEX_HOME`). It never copies that file into a release and never stores
  `access_token`, `refresh_token`, or `account_id` in usage snapshots.
- Reads a Claude Code subscription from `%USERPROFILE%\.claude\.credentials.json`
  (or `CLAUDE_CONFIG_DIR`). On Windows, if that file is absent, it reads only
  the generic credential targets `Claude Code-credentials` and
  `Claude Code-credentials-<hash>` from Credential Manager. If those are also
  absent, it reads Claude Desktop's `oauth:tokenCacheV2` from
  `%LOCALAPPDATA%\Claude-Data\...\config.json`, unwraps the Chromium key in
  `Local State` with the current user's DPAPI, and decrypts the cache in
  memory. It never writes that token into a plaintext file, a release, or a
  snapshot, and it never stores `accessToken`, `refreshToken`, or account
  identifiers. API key, Bedrock, Vertex, and Foundry sessions have no
  remaining-percent pool and are treated as unavailable.
- When a Grok access token expires, follows the account's OIDC discovery
  metadata, refreshes the token, and atomically updates the existing Grok
  `auth.json`. The issuer and token endpoint must be `https://auth.x.ai`
  (no other host, scheme, port, or userinfo). On platforms that support POSIX
  modes, private file permissions are preserved.
- When a Codex access token expires, refreshes it at `https://auth.openai.com`
  and writes the updated tokens back to the existing Codex `auth.json`. API Key
  Codex mode has no remaining-percentage pool and is treated as unavailable.
- When a Claude access token expires, refreshes it at
  `https://console.anthropic.com/v1/oauth/token` and writes the updated tokens
  back to the same credentials file or Credential Manager entry. Other fields
  in that login are kept. The usage and token URLs are fixed allowlisted
  HTTPS paths; no other Anthropic host is contacted.
- Before replacing either auth file, verifies that another process has not
  changed it since it was read. On Windows, replacement uses `ReplaceFileW` to
  preserve DACLs, encryption, and named streams; on POSIX, private mode bits
  are preserved.

## Network access

Quota retrieval contacts only:

- the Grok account's configured OIDC issuer (normally `https://auth.x.ai`) for
  discovery and token refresh;
- `https://cli-chat-proxy.grok.com` for SuperGrok billing and settings;
- `https://api2.cursor.sh` for Cursor and Grok Bot quota information;
- `https://auth.openai.com` to refresh a ChatGPT-login Codex session;
- `https://chatgpt.com/backend-api/wham/usage` for Codex 5-hour and weekly
  remaining percentages;
- `https://console.anthropic.com` to refresh a Claude Code subscription session;
- `https://api.anthropic.com/api/oauth/usage` for Claude 5-hour and weekly
  remaining percentages;
- this repository's GitHub Releases latest API when update checks are enabled,
  plus GitHub download hosts for the versioned Windows zip and `.sha256` files
  after the user chooses to install.

The OIDC token endpoint is discovered dynamically from the configured issuer,
so it is not necessarily a single fixed URL.

The app does not upload source code, project files, chats, or prompts.
GitHub CDN redirects are accepted only when they originate from an allowlisted
versioned release-asset URL; arbitrary CDN URLs cannot be requested directly.

## Local token usage

This module reads local Claude Code `projects/**/*.jsonl` and Codex
`sessions/**/rollout-*.jsonl` files. It honors `CLAUDE_CONFIG_DIR` and
`CODEX_HOME`. When turned off, it stops scanning session files. This module
uses no credentials or network services.

Grok Build history reads `sessions/*/*/usage.json` under `GROK_HOME` and
retains costs already present in completed turns. The optional Cursor desktop
stop hook saves allowlisted numeric counters, a model name and a project-folder
label. Event identifiers are hashed. The hook reads no login files, writes no
dialogue, and sends no network requests. It is independent of the startup hook.

`token_ledger.sqlite` stores token counts, model names, project folder labels,
and incremental scan metadata. It never stores prompts, chat content, source
code, or full project paths. The self-contained `report/usage.html` is generated
when requested and can include local model and project names. Enable **Hide
project names** before generating a report for others. **Clear token usage
data** removes the ledger and the report and pauses collection. Uninstall also
removes those files.

Cursor CSV import reads the file the user selects. `cursor-usage.json` stores UTC
timestamps, usage types, models, reported token counts and cost fields, plus daily
amount summaries. Other columns, including account and project identifiers, are
discarded. The report displays this history separately from local session totals.
Clear token usage and uninstall also remove the import. The optional API cost
estimate reads the bundled rate table locally.

CSV exports contain the selected local daily totals. The project-name setting
also applies to CSV. Text fields that could otherwise start a formula are
exported as text. Exported files are managed separately by the user.

## Local data

The app stores UI state, logs, and the last usable quota snapshot under
`%LOCALAPPDATA%\GrokUsagePet`. On first v0.3 run it copies state and snapshots
from the historical `%LOCALAPPDATA%\GrokUsagePetKawaii` directory only when the
new destination file does not already exist. A quota snapshot can contain
Cursor plan labels, reset times, bounded service display messages, and error details.
Treat these files as private local data. Command-line refreshes report only
whether the local snapshot was updated; they do not print authenticated quota
values or provider error details to stdout/stderr. The plain-text summary also
omits provider error details.

The optional ChatGPT and Claude launch switches are off by default. The
watcher matches local process names without inspecting command lines, window
titles, or account files for those launch checks. Claude Code shares Claude's
process name and can trigger the Claude switch.

If Cursor launch integration is enabled, the app updates
`%USERPROFILE%\.cursor\hooks.json`. It preserves unrelated fields and removes
only entries marked `managedBy: grok-usage-pet`.
The separate Grok hook file carries the same ownership marker; an unknown or
invalid file at that path is preserved and reported instead of overwritten or
deleted.

Settings → 卸载, or `pet.py --uninstall` / `GrokUsagePet.exe --uninstall`,
removes owned autostart hooks, GrokUsagePet scheduled tasks whose executable
belongs to the current install (including legacy kawaii names), running pet or
watcher instances from that same install, the desktop
shortcut, and the `%LOCALAPPDATA%\GrokUsagePet` / `GrokUsagePetKawaii` data
directories. It never deletes Grok, Cursor, Codex, or Claude login files. A frozen
portable release also deletes its own folder after exit only when the folder has
the pack-time marker, exact release-directory format, expected executable and
runtime, and contains no symbolic links or Windows reparse points. Source clones,
renamed folders, and unmarked directories are never recursively deleted.

## Windows SmartScreen and antivirus

The portable executable is not Authenticode-signed. Windows may show SmartScreen
or Controlled Folder Access prompts for an unsigned download. The app never
disables antivirus, never adds Defender exclusions, and never strips the
download mark-of-the-web. Desktop shortcuts are created in-process with the
Windows Shell COM interfaces rather than hidden PowerShell. If the desktop is
blocked, the `.lnk` is written next to the program folder instead.

## Release safety

Tests are offline and use temporary credentials. The release script rejects
credential databases, quota snapshots, state files, and logs before creating
the ZIP. Published archives include a SHA256 checksum, exact third-party
license copies, and GitHub build-provenance attestations. Skin sprite sheets
must be bounded WebP images; untrusted manifest dimensions and animation
values are clamped to safe limits. GitHub CodeQL default setup scans Python and
GitHub Actions on protected-branch pushes and weekly.

In-app updates reject path traversal, symbolic links, Windows special names,
case-colliding paths, excessive entry counts, and excessive aggregate expanded
size. The new tree is copied beside the current installation and smoke-tested;
the current app exits only after an explicit preflight readiness signal. A
failed preflight keeps the current tree running and restores the watcher, while
a failed switch restores and restarts the old tree. Staging, readiness, and
helper files are removed on completion or failure.

## Reporting a vulnerability

Do not open a public issue containing credentials, database contents, logs, or
private paths. Use this repository's **Security → Advisories → New advisory**
form on GitHub
and send only a minimal reproduction with all secrets and personal data removed.
