# Architecture

AI Quota Pet has two independent product layers:

```text
AI Quota Pet
├── Pet engine
│   ├── 旧壳寄居蟹 / CRT Crab theme (default, skins/crt-crab)
│   ├── Original / Pip theme (skins/original)
│   ├── 布偶猫初九 / Chujiu theme (skins/chujiu)
│   ├── 栗竹 / Lizhu theme (skins/lizhu)
│   └── 惠 / Megumi fan theme (skins/megumi-kato)
└── Information modules
    ├── Quota (Codex, Claude; legacy SuperGrok, Grok Bot, Cursor opt-in)
    ├── Clock (local time, stopwatch and countdown)
    └── Usage (local Claude Code, Codex and Grok Build token counts; imported Cursor CSV)
```

## Quota engine

`fetch_usage.py` reads existing local sessions and normalizes provider results
into `complete`, `partial`, or `failed` snapshots from SuperGrok, Cursor
(Grok Bot plus two monthly pools), ChatGPT-login Codex, and Claude Code
subscription quota. Each platform's login, decryption and requests live in
its own module under `usage_providers/` (see the module map below);
`fetch_usage.py` aggregates them into one snapshot and re-exports every
provider name, so `import fetch_usage` callers are unchanged. `snapshot_store.py`
writes snapshots atomically into the OS app-data folder. When a refresh falls
back to the previous reading, the UI marks that value with `~`. Explicitly
unsupported or unrecognized quota responses clear the affected old readings.
The X Subscription shared meter remains unsupported; see the [quota FAQ](QUOTA-FAQ.md).

## Pet engine

`skin_catalog.py` discovers theme manifests and assets. `pet.py` maps normalized
quota values into the Tk view model and resolves UI tokens defined by the
active theme; `pet_motion.py` loads the sprites and selects animation rows and
frames. Each `pet.json` may select a `theme.preset`
and override validated colors, card, bar, tooltip, radius, and decoration styles.
Manifests without `theme` retain the soft compatibility preset. Themes use the
Codex-compatible v2 8×11 atlas contract: nine
standard animation rows and sixteen look directions. An optional
`motions.webp` sheet adds the `peek`, `settle`, `alarm` and `budget` motions
declared under `extensionAnimations`; a skin without it still works. A skin
may also ship `turns.webp` for directional transitions (Megumi does).

`crt-crab` is the default. `original`, `chujiu` and `lizhu` are additional
original themes, and `megumi-kato` is the optional fan theme. All five are in
`skins/` and in the Windows release (`pack-windows.ps1`). Core startup must
remain functional when the fan theme is absent.

## Stage A core boundary

`UsagePet` keeps the existing UI lifecycle, but animation selection now passes
through the pure `resolve_animation_state()` resolver. Its compatibility order
is explicit and tested: drag direction, one-shot action, pointer look,
waiting, active refresh, quota review, then idle. Pointer look remains
available independently of quota modules.

Quota providers are optional information modules. When every provider switch
is off, the core skips refresh threads and remains in ordinary idle/interaction
behavior; it does not show a perpetual loading state.

`pet_settings.py` migrates v0.3 flat `pet_state.json` keys into `pet`,
`interaction`, `modules`, and `system` layers while keeping flat aliases
(`skin`, `x`, `y`, `enabled`, `check_updates`) so older readers still work.
The quota module lives at `modules.quota.enabled`. A broken quota blob must
not drop pet-core fields. Autostart remains in hooks and scheduled tasks, not
in this settings file.

`info_modules.py` hosts optional modules behind a refresh/permission
interface. `quota_module.py` calls `fetch_usage.py` and must catch provider errors.
`clock_module.py` is a local module: current time plus a themed alarm clock
(countdown or stopwatch). Tech skins draw a circuit chronometer; Megumi/soft
skins draw a round twin-bell alarm. It does not refresh over the network.
When a countdown reaches zero the pet switches to the clock panel, shows a
topmost done banner, beeps, and may jump; waving and dragging still win.
Quota and clock are separate hover panels with a themed switcher. The host isolates a module that raises.
Disabled modules are not refreshed. Clock rows do not feed quota remaining
reactions. Module reactions still go through `resolve_animation_state()`, so
they cannot beat drag or an in-flight waving oneshot.

## Local token usage

The usage module scans local CLI session logs on its own worker. It commits
SQLite aggregates and scan positions together, then sends the desktop view
through a queue. The same database feeds the single-file HTML report.
The desktop usage panel and report share theme tokens. UTC-minute buckets
preserve local day boundaries in half-hour and quarter-hour time zones.

## Local integrations

The app can create Windows scheduled tasks, a managed Grok `SessionStart`
hook (`~/.grok/hooks/usage-pet.json`) and a managed Cursor `sessionStart`
hook. `pet_runtime.py` holds the launch and autostart helpers that the pet and
`watch_apps.py` share; the watcher imports it instead of `pet.py`, so it does
not load the Tk window code. These integrations use stable ownership markers so disabling the feature
does not remove third-party configuration.

## Optional updates

`app_update.py` can query this repository's GitHub Latest Release. Installing
replaces only a frozen `GrokUsagePet.exe` tree after HTTPS, immutable-release
metadata, asset digest, SHA256, bounded extraction, and zip-layout checks. The
complete new tree is copied to a sibling directory and smoke-tested. The current
app exits only after the detached helper emits a preflight readiness signal; the
old directory is then renamed, and failures roll back to and restart the previous
tree. An enabled watcher is restored if preflight fails and re-registered after
the switch. The helper removes its readiness file and script. Source checkouts
open the release page and do not rewrite the working tree. There is no silent
replacement.

## Module map

`pet.py` still owns the main window: the `UsagePet` class, the hover panels'
layout, dragging and startup. The pieces moved out of it for v0.7.0 take the
running `UsagePet` as `app` and reach helpers that remain in `pet.py` through
the module that defines the app's class, so tests that patch `pet.<name>`
keep working and there is no circular import.

| Module | Responsibility |
| --- | --- |
| `pet.py` | Tk controller: main window, hover panels, layout, drag and startup |
| `settings_window.py` | The settings window: opening and replacing it, skin chips and skin choice, syncing setting variables |
| `dialogs.py` | Themed dialogs and window frames, the alarm banner, toasts, the purge confirmation and the first-run guide |
| `context_menu.py` | The right-click menu: building, showing and dismissing it |
| `pet_motion.py` | The pet's state and animation: sprite loading, mood, one-shot clips, module reactions, pointer look, frame timing and drawing the sprite |
| `pet_runtime.py` | Process, launch and autostart helpers shared by the pet and `watch_apps.py` (state file, lock file, detached launch, Grok and Cursor hook detection); imports no Tk |
| `watch_apps.py` | Background watcher that launches the pet when a chosen desktop app runs |
| `fetch_usage.py` | Aggregates provider results into one snapshot, writes it, and re-exports every provider name |
| `usage_providers/grok.py` | SuperGrok / Grok Build: `~/.grok/auth.json` login, OIDC refresh and CLI-proxy billing requests |
| `usage_providers/cursor.py` | Cursor and Grok Bot: `state.vscdb` login, token decryption, DashboardService requests |
| `usage_providers/codex.py` | Codex / ChatGPT: `~/.codex/auth.json` login, OAuth refresh and usage requests |
| `usage_providers/claude.py` | Claude Code / Claude Desktop: credentials file, Credential Manager, desktop token cache, OAuth refresh, usage requests and the local usage-history fallback |
| `usage_providers/common.py` | App paths, redaction, auth-file IO and parsing helpers shared by the providers |
| `usage_providers/windows_crypto.py` | Windows DPAPI and AES-GCM used by the Cursor and Claude Desktop readers |
| `skin_catalog.py` | Skin discovery, manifest defaults and atlas validation |
| `info_modules.py`, `quota_module.py`, `clock_module.py` | Optional module host and the quota and clock modules |
| `quota_panel.py`, `clock_panel.py`, `usage_panel.py` | Rendering and hit targets for the three panels |
| `token_ledger.py`, `local_usage_sources.py`, `cursor_spend.py`, `usage_stats.py` | Local token collection (Claude Code and Codex logs, Grok Build history, recorded Cursor desktop events, the imported Cursor usage CSV), and the usage module with its background worker |
| `usage_report.py`, `usage_csv.py`, `usage_pricing.py`, `usage_budget.py` | Offline HTML report, CSV export, API-equivalent estimates and the daily budget |
| `ui_tokens.py`, `ui_kit.py`, `window_geometry.py` | Shared palette and typography, themed controls, and placement inside the monitor work area |
| `app_update.py` | GitHub Release check and verified portable update |
