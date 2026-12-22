# Changelog

## 0.7.0 — 2026-12-23

An internal rework with no visible changes. Git tag: `v0.7.0`.

- The settings window, dialogs, right-click menu, pet animation and each platform's usage fetching now live in their own modules. Panels, settings, skins and motions look and behave as before.
- The background watcher that starts the pet when Claude, ChatGPT, Cursor or Grok opens no longer loads the pet's window code.

## 0.6.10 — 2026-12-22

A fix for Megumi's hair. Git tag: `v0.6.10`.

- Megumi's hair no longer breaks apart for a moment when she comes to rest after moving left.

## 0.6.9 — 2026-12-22

Megumi moves more naturally. Git tag: `v0.6.9`.

- Megumi glances toward the pointer before turning her head, follows broad movements through a forward-facing pose, and gathers her trailing foot with a small smile after a drag.

## 0.6.8 — 2026-12-22

Much lower idle CPU use, and updates keep working when the GitHub repository is renamed. Git tag: `v0.6.8`.

- The background watcher no longer runs `tasklist` every two seconds while the pet is open. On a PC with about 400 processes it had used about 14% of one core.
- An open panel is repainted only when what it shows changes. Measured on that PC, an open quota panel fell from 7–16% of one core to about 3%, and an open clock from 14–21% to about 3%.
- The repository moves to `MGMTopia/ai-quota-pet`. This version finds updates under either name. Versions 0.6.7 and earlier stop finding updates after the move: download the latest ZIP from the release page once.
- The READMEs explain which sign-ins the app reads, where tokens are sent and how to check a download.

## 0.6.7 — 2026-12-12

Grok Build and Grok Bot usage from a Cursor CSV export now appears in the usage charts, with clear guidance on how to export it. Git tag: `v0.6.7`.

- An imported Cursor usage CSV now counts toward the daily trend, model ranking and source share: grok-bot models as Grok Bot, which has its own quota on the same plan, and the rest as Grok Build. It keeps the export's uncached input, cache write, cache read and output columns, so the main figure still leaves out cache reads. Desktop hook rows for the period the CSV covers are dropped, so nothing is counted twice. Import the original CSV again once: earlier imports kept only totals.
- Grok Build and Grok Bot are left out of API estimates; they have recorded amounts or are included in a plan.
- When recent Grok Build terminal sessions have no usage records, the panel and report give the date of the last record and how many later sessions had none, instead of only "no records".
- Grok Build's desktop app (formerly Cursor) and Grok Bot keep no per-turn tokens on this PC, and Cursor's stop hook carries none. The Cursor usage hook is no longer installed, and packaged builds remove it at startup. Settings now open the Cursor usage export page and import the CSV instead.
- The panel shows how recent the imported CSV is beside **Today's spend**, in the warning colour when it is missing or more than 7 days old. The report links to the export page.
- When the dashboard call for the Grok Bot allowance fails, the quota row uses the Grok Bot app's own cached reading from the last 24 hours and says so. Only that one cache file is opened.
- Packaged builds repoint the autostart hooks they installed in Grok and Cursor when the program moves or an older copy wrote them. Other tools' hooks are untouched.

## 0.6.6 — 2026-12-12

- All five skins now ease into pointer tracking, settle after a drag and have separate timer and budget reactions. Alarm sounds and banners still trigger on time while the character finishes its movement.
- Chujiu keeps a steadier size and ground position when looking around, crouching and resting. Pip stays grounded when deflating, and CRT Crab has a smoother landing.
- Lizhu has bamboo-green panels, cream cards and a chestnut clock with round ears. Its animation art and timing are unchanged.
- The optional fan theme is now listed as 惠 / Megumi. Existing skin selections carry over.
- Windows builds check all declared motion sheets, frame timings and occupied cells. Older skin packs still work without extra sheets.

## 0.6.2 — 2026-12-12

Lizhu has a more consistent palette across its animations. Git tag: `v0.6.2`.

- Match Lizhu's cream fur and chestnut tones to the idle animation across its standard and optional motions, including walking, looking up, sitting down, and reacting to the alarm.
- Document the plan for distinct alarm and budget reactions in other skins, starting with CRT Crab.

## 0.6.1 — 2026-12-12

Lizhu keeps the bamboo shoot. Git tag: `v0.6.1`.

- Lizhu now carries the bamboo shoot in its mouth while walking left or right, instead of putting it away.
- After you drag Lizhu, it sits down in six frames and moves the shoot from its mouth to its paws, so the shoot no longer disappears.
- The roadmap now matches the released versions; the `pet.py` split moves to v0.7.0.

## 0.6.0 — 2026-12-12

Lizhu (栗竹) joins AI Quota Pet as an optional skin. Choose it under **Settings → Appearance**. Git tag: `v0.6.0`.

- Lizhu is an original pixel-art brown panda that pauses halfway through a bamboo shoot to look at the pointer, then goes back to eating. It has animated left and right steps, 16 gaze directions, and a sit-down after dragging.
- The quota, clock, and token panels use Lizhu's cream and bamboo-green palette, with a bamboo emblem and matching alarm clock. Lizhu has dedicated reactions for countdowns and daily budget reminders.
- CRT Crab remains the default. Existing skins and their selections are preserved.

## 0.5.3 — 2026-12-12

A maintenance release with no visible changes. Git tag: `v0.5.3`.

- The pet no longer writes a line to `pet.log` every time its window changes size. These lines made up most of the log, which grew without limit. `pet.log` is now moved to `pet.log.1` at start once it passes 1 MB, so existing large logs shrink too.
- New tests cover the first-run guide (the choice is saved and the guide never returns), atomic writes of settings and usage snapshots (a failed write keeps the last good file), log rotation, and how the Grok Build rows decide this PC uses Grok Build.
- The test suite cleans up its temporary folders without resource warnings, and CI compiles every module instead of a hand-kept list.

## 0.5.2 — 2026-12-12

Clearer spend and a tidier usage panel and report. Git tag: `v0.5.2`.

- **Today's spend** lists every tool on the same row in the panel and the report: Grok Build amounts recorded locally, and Claude Code and Codex API estimates when estimates are on. Each amount shows the dates it covers.
- Importing a legacy Cursor CSV now confirms how many rows and dollar amounts were read and refreshes the report, which keeps the CSV's model and token history. The desktop source is labeled "desktop (formerly Cursor)".
- Grok Build and Cursor rows only appear on PCs that use Grok Build, record desktop usage or imported a CSV. Claude Code and Codex users get a shorter panel, and the spend section only appears once estimates are on.
- The report's charts use each skin's own colors, matching the seven-day bars in the panel, instead of the same purple for every skin. The spend section follows the token totals, and history shorter than a week opens on the seven-day range.
- The usage panel is laid out from top to bottom, so tool totals, spend rows and buttons no longer crowd each other or leave an empty gap.

## 0.5.1 — 2026-12-11

Build tooling update. No changes to features or settings. Git tag: `v0.5.1`.

- Package the Windows app with PyInstaller 6.22.3 and pyinstaller-hooks-contrib 2026.10 (from 6.22.2 and 2026.7), with the build lock and its hashes regenerated.
- Update the GitHub Actions used to test and publish releases (setup-python 7.1.0, upload-artifact 7.0.2, download-artifact 8.0.2).

## 0.5.0 — 2026-12-11

One design across every panel, a clock for each skin, and safer upgrades. Git tag: `v0.5.0`.

- Settings, the right-click menu, notices, and the quota, clock and usage panels now share one set of controls, colors and spacing, and stay inside the monitor's work area on small, portrait and multi-monitor screens.
- New installs get a short first-run guide that lists the AI tools found on this PC and lets you choose which panels to show. Existing installs keep their settings and skip it.
- Skin colors now come from each character. Megumi Kato returns to warm white panels with wine-brown text from her hair and her cardigan red as the accent.
- Every skin has its own alarm clock: an old terminal monitor for CRT Crab and a ragdoll clock with ears, whiskers and paws for Chujiu, alongside Pip's circuit clock and Megumi's bow clock. Skin authors can choose one with `clockStyle`.
- Local data survives damage: an unreadable usage database is set aside and rebuilt from the CLI logs, and a truncated or corrupted settings file no longer stops the pet or its watcher from starting. The usage database is now versioned so future updates can migrate it safely.

## 0.4.2 — 2026-12-11

- Optionally estimate API-equivalent token costs offline. The usage panel shows today's estimate, the report flags unpriced models, and CSV adds an estimate column.
- Show local Grok Build cost history and support manually importing Cursor Usage cost CSVs without making a network request.

## 0.4.1 — 2026-12-11

- Export daily token totals to CSV from Settings or the offline usage report. CSV uses UTF-8 with a BOM and respects the report date range and project-name privacy setting.
- Set a daily token budget with reminders at 80% and 100%. Reminders respect the day boundary, can be muted for the day, and wait for direct interaction to finish.

## 0.4.0 — 2026-12-10

- Read Claude Code and Codex CLI logs locally to show today's token usage, cache reads, and a seven-day trend.
- Add an offline HTML report with daily trends, tool and model totals, hourly distribution, and project rankings.
- Add a configurable day boundary and settings to hide project names, pause collection, and clear local usage data.
- Fix read-only SQLite paths for legacy Cursor quota on Windows.

## 0.3.23 — 2026-12-08

Start with Codex and Claude Code quota. Legacy Grok and Cursor meters are opt-in. Git tag: `v0.3.23`.

**The X Subscription shared weekly quota is not supported.** Use the [official Grok usage page](https://grok.com/dashboard/usage). 新统一套餐用户请查看官方用量页，桌宠暂不读取共享周额度。

- Update the bundled Pillow to 13.0.0 to resolve the image-processing
  security advisories affecting 12.3.0.
- Give legacy Cursor one monthly quota switch and use the shared two-layer
  bar for the first-party and other-model meters. Keep the X Subscription help separate
  from the legacy switches and prevent long labels from squeezing the switches.

- Link to the official Grok usage page and the quota FAQ from Settings.
  Mark cached readings and avoid guessing reset times, on-demand status,
  or billed amounts when the provider omits them.

- Turn off legacy SuperGrok, Grok Bot, and Cursor meters and background reads
  by default. Reset those switches once on upgrade so old implicit defaults
  do not carry forward; compatible legacy users can opt back in from Settings.

- Guard legacy Grok/Cursor quota against incompatible billing responses.
  Explicit The X Subscription labels show a dashboard hint instead of old
  quota numbers. Missing Grok usage percentages no longer display as 100%.

## 0.3.22 — 2026-12-05

Start with the ChatGPT and Claude desktop apps by process name only. Git tag: `v0.3.22`.

- Add settings switches that watch `ChatGPT.exe` and `claude.exe`. The check
  reads no command lines, window titles, or account files.
- Claude Code shares Claude's process name, so the command-line app can start
  the pet when that switch is on. Both switches stay off until enabled.
- Quitting the pet still suppresses relaunch until that desktop app starts again.

## 0.3.21 — 2026-12-05

Keep CRT Crab's screen and eyes steady while it animates. Git tag: `v0.3.21`.

- Hold the screen frame still during refresh dots, and keep gaze changes inside
  the eyes. Remove leftover pixels from the CRT glyphs and align the cursor
  and refresh dots.

## 0.3.20 — 2026-12-05

Keep Claude quota on screen without a separate real-time channel. Git tag: `v0.3.20`.

- Claude Code learns remaining quota from rate-limit headers on its own chat
  responses. This pet is not on that path, so it reads the usage endpoint about
  every 2 minutes instead of every minute. SuperGrok, Cursor, and Codex stay on
  the one-minute refresh.
- When that endpoint returns 429, show Claude Desktop's local usage sample
  instead of clearing the bar.
- When any provider hits a timeout, 429, or 5xx, keep that provider's last good
  numbers for up to 6 hours. A missing login or a decrypt failure still clears
  the bar.
- Add CRT Crab as the default skin for fresh installs, with a matching app icon,
  theme colors, and animated terminal. Existing skin selections carry forward,
  and Pip remains available in Settings → Appearance.

## 0.3.19 — 2026-12-04

Show Claude Code subscription quota from the local login. Git tag: `v0.3.19`.

- Add a Claude row with the same 5-hour and weekly layers as Codex. It reads
  an existing Claude Code subscription from `%USERPROFILE%\.claude\.credentials.json`,
  the Windows Credential Manager entry `Claude Code-credentials`, or Claude
  Desktop's encrypted sign-in in `%LOCALAPPDATA%\Claude-Data`. The desktop
  token is decrypted in memory with the current user's DPAPI key and is never
  written out as plaintext. API keys and Bedrock, Vertex, or Foundry sessions
  stay unavailable because they have no remaining-percent pool.
- Refresh an expired Claude OAuth token in place and write it back to the same
  file or credential entry. Snapshots never store `accessToken`, `refreshToken`,
  or account identifiers. Usage and refresh requests stay on
  `api.anthropic.com` and `console.anthropic.com`.

## 0.3.18 — 2026-11-16

Read Cursor quota again after Cursor encrypts the local access token. Git tag: `v0.3.18`.

- Decrypt `cursor-safe-storage:v1:` access tokens on Windows before calling the
  usage RPCs. Current Cursor builds encrypt `cursorAuth/accessToken` at rest,
  so sending the database value as a Bearer token returns 401.

## 0.3.17 — 2026-09-16

Stop Settings → Check now from freezing the pet. Git tag: `v0.3.17`.

- After a manual GitHub update check, write the result into the Settings
  status line instead of opening a modal notice that stole the mouse while
  Settings was still in front.
- Keep ordinary notices parented to Settings, without `grab_set`, and open
  release pages from a detached process so Tk callbacks cannot hang pythonw.
- Ignore color-key `<Leave>` events over the sprite cell so quota animation
  updates cannot expand and collapse the window in a loop.

## 0.3.16 — 2026-09-15

Official 初九 theme, matching chrome emblems, and a leaner Windows zip. Git tag: `v0.3.16`.

- Promote archived 初九 v4 to the official `skins/chujiu` theme (display name
  布偶猫初九). `pack-windows.ps1` and `RELEASE_SKIN_IDS` now ship Original,
  Megumi Kato, and Chujiu. Older 初九 drafts stay in `skins-archive/`.
- Theme `app.ico` / `app.png` are the character portraits for appearance chips
  and a newly created desktop shortcut. The right-click menu and Settings
  titlebar use the same quota-bubble emblem as the usage panel (Original PCB,
  Megumi beret, Chujiu paw).
- Pack only `pet.json`, `spritesheet.webp`, `app.ico`, and `app.png` per
  release skin, and require those four files for every theme including
  Megumi Kato.

## 0.3.15 — 2026-09-11

Unified themed windows, flicker-free skin switching, and AI Quota Pet branding. Git tag: `v0.3.15`.

- Rename the public product identity to **AI Quota Pet / AI 额度桌宠** so it
  reflects Grok, Cursor, Codex, and future optional information modules. Keep
  the executable, data directory, repository URL, and updater identifiers
  unchanged throughout v0.x for safe upgrades.

- Finish English copy in the Settings usage panel, including every source name,
  period label, and privacy/network permission note.
- Unify Settings around the active skin: themed drop-down menus, accent header,
  section rails, card borders, full-row switches, and consistent primary,
  secondary, and destructive actions now follow each skin's visual tokens.
- Replace the platform-styled right-click menu with a readable themed popup
  that supports hover, keyboard focus, Escape, focus dismissal, and screen-edge
  positioning. Apply the same themed shell and button hierarchy to notices,
  countdown alerts, and uninstall confirmation.
- Replace native title bars on Settings and dialogs with draggable custom chrome
  derived directly from the quota bubble's fill, outline, accent, and text
  tokens. Keep strong title/content/action hierarchy and bounded positioning.
- Make skin switching flicker-free: build the replacement Settings window while
  hidden, preserve its exact geometry, atomically swap it over the old window,
  cache decoded Tk frames per skin, and show immediate themed progress feedback
  while blocking duplicate switches.

## 0.3.14 — 2026-09-11

Readable settings and complete English UI switching. Merged as PR #14 (`85a92e1`) but never tagged or published as a GitHub Release; the source is marked by the non-release tag `archive/v0.3.14`.

- Replace the overly tall settings page with a category drop-down that shows
  one focused section at a time and leaves more room for explanatory copy.
- Add a persistent Simplified Chinese / English selector with immediate updates
  for settings, the context menu, usage and clock panels, timer controls,
  update status, shortcuts, alerts, and uninstall confirmation.
- Refresh the Chinese and English install, usage, version, and packaging copy.

## 0.3.13 — 2026-09-11

Make countdown-done obvious. Git tag: `v0.3.13`.

- Switch to the clock panel when a countdown finishes, show a topmost
  "时间到" banner, play a short beep, jump up to four times, and shake the
  themed alarm until dismissed. Waving and dragging still beat the jump.
- Document the clock alarm on the README landing pages and in the Chinese
  usage notes.

## 0.3.12 — 2026-09-10

Information modules, clock panel, and settings migration. Git tag: `v0.3.12`.

- Migrate v0.3 flat `pet_state.json` into pet / interaction / modules / system
  layers while keeping flat aliases so existing installs do not need reconfig.
- Extract AI quota as the first optional information module, with isolated
  refresh, permission text, and a host that other local modules can join.
- Add a local clock module as a separate themed panel from quota, with a
  switcher, weekday/time face, and a per-theme alarm clock (countdown or
  stopwatch). Countdown presets are 1/5/10/25 minutes.
- Put companion interaction ahead of quota: settings and panel tabs list
  clock before quota, module reactions do not interrupt waving or dragging,
  and clock/quota chrome share the same type scale and chip contrast.

## 0.3.11 — 2026-09-05

Desktop shortcut reliability, quota-bar colors, and install FAQ. Git tag: `v0.3.11`.

- Create desktop shortcuts with Windows Shell COM instead of hidden
  PowerShell `-Command` or `-EncodedCommand`, so Chinese `.lnk` names work on
  English code pages and portable zip users do not trip common antivirus
  heuristics. If the desktop is blocked, write the `.lnk` next to the program
  and tell the user how to allow the app in Windows Security.
- Document SmartScreen, download-unblock, antivirus, blank meters, sleep-wake
  login, and quit-vs-autostart in the Chinese and English README.
- Color quota bars from remaining percent (`< 20` low, `< 50` mid, else ok).
  Codex 5-hour uses that exact fill; the week layer is the same hue, slightly
  darkened.

## 0.3.10 — 2026-09-03

Mouse-direction interaction reliability fix. Git tag: `v0.3.10`.

- Let the 16-direction pointer look animation override ambient login, refresh,
  and open-quota-bubble states, while preserving drag and one-shot actions.
- Add regression coverage for fresh-login, busy-refresh, bubble-open, drag, and
  one-shot animation priority.

## 0.3.9 — 2026-09-03

GitHub owner retarget after the account rename. Git tag: `v0.3.9`.

- Point in-app update checks at `MGMTopia/grok-usage-pet`.
- Put a Pip preview GIF and Chinese/English install steps on the GitHub README,
  with the Release zip first so people do not have to compile.
- 0.3.8 portable installs cannot self-update after the GitHub username change;
  download this zip from Releases instead.

## 0.3.8 — 2026-09-03

Optional GitHub update checks. Git tag: `v0.3.8`.

- Add optional GitHub Latest Release checks and a verified in-app Windows zip
  install (HTTPS, strict filename allowlist, immutable-release asset digests,
  SHA256, no silent replace).
- Settings: 启动后检查 GitHub 新版本 (default on), 现在检查, 下载并安装.
- Source checkouts only open the GitHub release page; they do not rewrite the
  working tree. Frozen installs stage under `%LOCALAPPDATA%\GrokUsagePet\update-staging`.
- Preflight archive entry count, aggregate extraction size, Windows special
  paths, case collisions, and symbolic links before writing extracted files.
- Smoke-test a complete sibling copy and wait for its explicit readiness signal
  before the current app exits; switch directories transactionally, roll back on
  failure, restore the watcher when enabled, and remove staging/helper files.
- Feed pack-time Python snippets through stdin so Windows PowerShell does not
  strip quotes from `python -c`.
- Complete uninstall now removes a verified portable release folder after the
  app exits, while refusing broad, renamed, unmarked, symlink, or reparse-point
  directories and never deleting Grok, Cursor, or Codex login files.
- Mark Grok hook ownership, preserve unknown hook files, and remove only tasks
  and processes whose executable belongs to the current install directory.

## 0.3.7 — 2026-09-02

Privacy and code-scanning patch. Git tag: `v0.3.7`.

- Stop printing authenticated quota values and provider errors to stdout/stderr;
  detailed snapshots remain local to the application data directory.
- Keep provider error details out of the plain-text usage summary.
- Refuse local release builds when installed dependencies differ from the
  hash-locked release versions.
- Enable GitHub CodeQL default scanning for Python and GitHub Actions.

## 0.3.6 — 2026-09-02

Complete-uninstall patch. Git tag: `v0.3.6`.

- Stop running watcher task instances before unregistering their scheduled tasks.
- Stop remaining source and frozen pet/watcher processes with project-scoped matching.
- Continue removing the other known tasks if one task command fails or times out.
- Keep Grok, Cursor, and Codex login files and the portable program directory untouched.

## 0.3.5 — 2026-09-01

Cleanup and uninstall update. Git tag: `v0.3.5`.

- Add a confirmed in-app purge that removes autostart, shortcuts, and local
  quota data without touching Grok, Cursor, or Codex login files.
- Keep `pet.py --uninstall` / `GrokUsagePet.exe --uninstall` on the same path.
- Document the cleanup steps in user-facing instructions.

## 0.3.4 — 2026-09-01

Security and release-integrity patch. Git tag: `v0.3.4`.

- Upgrade Pillow from 11.0.0 to 12.3.0 to resolve current image-processing advisories.
- Accept only bounded WebP sprite atlases and sanitize untrusted skin dimensions, rows, frame counts, and timing.
- Abort OAuth credential writes when another process updates the auth file during refresh.
- Preserve Windows credential-file ACLs, encryption, and named streams with `ReplaceFileW`.
- Add a hash-locked Windows release dependency set and monthly Dependabot checks.
- Package exact Python, Tcl/Tk, Pillow, native image-library, and PyInstaller license terms.
- Pin GitHub Actions to immutable commit SHAs and separate read-only build permissions from release permissions.
- Generate GitHub build-provenance attestations and publish releases through a recoverable draft step.
- Remove workstation-specific Git metadata instructions from the public README.

## 0.3.3 — 2026-08-31

Quota, animation, launcher, and hardening release. Git tag: `v0.3.3`. It also contains the 0.3.2 changes (Codex 5-hour and weekly quota, local Codex token refresh, no autostart after a manual quit), which were only built locally and never committed or released.

- Add Codex 5-hour and weekly remaining on one bar (dark = 5-hour, light = weekly) from local ChatGPT-login `~/.codex/auth.json`.
- Refresh Codex OAuth tokens locally; never store Codex tokens in usage snapshots.
- After a manual quit, do not autostart again until Grok Build or Cursor is restarted, or the user opens the pet.
- Play `failed` after every usable fetch below 20% remaining, and one-shot `waiting` above 20%.
- Play `waving` on first appearance, after a skin switch, and every 5 minutes without user input.
- Preserve real frame timing and smooth 16-direction look transitions across skins.
- Align quota rows (name, period tag, remaining) across SuperGrok, Cursor, and Codex.
- Fix the desktop shortcut so `pythonw` receives the pet script path without extra quotes.
- Tolerate Tk menu cleanup racing with application shutdown.
- Allow Grok OAuth refresh only against `https://auth.x.ai`.
- Keep skin ids and asset filenames inside `skins/<id>/`.
- Document Codex network endpoints in `SECURITY.md`.
- Add structured public feedback forms and contribution/privacy guidance.
- Require release tags to match `VERSION` before packaging.

## 0.3.1 — 2026-08-30

Theme and hover-behavior update. Git tag: `v0.3.1`.

- Let every skin select a validated, data-driven UI theme in `pet.json`.
- Give Original/Pip a cyan-on-navy technology theme with circuit decoration.
- Keep Megumi Kato visually distinct with the existing warm, soft card theme.
- Apply skin themes to quota cards, progress bars, reset tips, and settings.
- Treat fixed-open quota cards as a session-only interaction and discard legacy
  `pinned`/`expanded` state that could make the quota window appear stuck open.
- Document the theme manifest contract and retain safe fallbacks for older skins.

## 0.3.0 — 2026-08-29

Product and release-foundation update. Git tag: `v0.3.0`.

- Establish **Grok Usage Pet** as the product identity and remove `kawaii` from
  the executable, archive, scheduled-task, shortcut, and data-directory names.
- Add Pip, an original pixel robot, as the complete default theme.
- Keep Megumi Kato as an optional unofficial fan theme with a separate asset
  notice; the MIT license applies to code, not third-party character artwork.
- Load every theme from `skins/<id>/` and fall back safely to Original.
- Migrate existing state and snapshots from `GrokUsagePetKawaii` on first run
  without overwriting newer files.
- Add privacy/security documentation, repository hygiene checks, MIT licensing,
  Windows CI, and tag-driven GitHub Releases.
- Publish versioned Windows x64 archives with SHA256 checksums.

## 0.2.0 — 2026-08-29

Reliability release for the Kato Megumi kawaii line. Git tag: `v0.2.0`.

- Protect Grok auth refreshes with private, atomic file replacement.
- Preserve Cursor hooks and remove only entries explicitly managed by this app.
- Add explicit `complete`, `partial`, and `failed` snapshot states.
- Keep the last usable snapshot when every source fails.
- Add stable CLI exit codes: `0` usable, `1` no source available, `2` internal failure.
- Move Tk updates to the main thread through a result queue.
- Split usage formatting, snapshot storage, Cursor hooks, skins, and UI view mapping into focused modules.
- Add locked build dependencies, automated tests, package safety checks, and frozen executable smoke tests.
- Add a deterministic, offline `--visual-smoke-test` that renders the real Tk UI and exits automatically.
- Package the complete `skins` directory in the kawaii release.

## 0.1.0 — 2026-08-28

First GitHub kawaii snapshot (not tagged at the time): Kato Megumi pet, `skins/`, and dual-repo backup notes.
