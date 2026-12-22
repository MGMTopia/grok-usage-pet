# Development

## Requirements

- Windows 10 or 11 for the packaged application
- Python 3.12
- Dependencies from `requirements.txt`
- Build dependencies from `requirements-build.txt`

## Run from source

```powershell
pythonw pet.py
```

Source runs store data under `%LOCALAPPDATA%\GrokUsagePet`.

## Refresh the README screenshots

On Windows, open each localized preview using the same Python environment as the app.

```powershell
python docs/capture_preview.py en
python docs/capture_preview.py zh-CN
```

The capture script renders the real quota panel with the CRT Crab skin and sample
data in a temporary profile. Capture only the preview window and crop out its
title bar and border. Save the results as `docs/preview-en.png` and
`docs/preview-zh-CN.png`.

## Test

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run-tests.ps1
```

Tests are offline. They do not open the production Tk window, access the
network, or read real Grok/Cursor credentials.

## Upgrade safety

Once a user installs a release, the only way to fix it is the next release.
That release is downloaded and applied by the updater of the version the user
already has, and if the new build fails its smoke test or exits early the
updater rolls back to the old build, which then reads whatever the new one
wrote. `tests/test_upgrade_safety.py` pins these rules:

- **Release layout is frozen.** Keep the asset names
  `GrokUsagePet-vX.Y.Z-Windows-x64.zip` and `.zip.sha256`, one top-level
  folder of the same name containing `GrokUsagePet.exe`, `_internal` and the
  `.grok-usage-pet-install` marker, plus `register_watch.ps1 -Action Enable`
  and `GrokUsagePet.exe --smoke-test`. Always build with `pack-windows.ps1`.
- **Local data only grows.** `token_ledger.sqlite` carries `PRAGMA
  user_version`. A schema change adds new tables or indexes with a new
  migration in `token_ledger._migrate` and bumps `SCHEMA_VERSION`; never rename,
  drop or add columns to an existing table, because released builds still
  read those tables (v0.4.x uses `SELECT *` on `usage`). Never lower
  `user_version`. Add the new schema to the frozen copies in the test.
- **Settings stay readable both ways.** `pet_state.json` keeps its flat
  aliases. Any reader of a local file must tolerate missing, empty, truncated
  and non-UTF-8 content (catch `ValueError`, not only `JSONDecodeError`).
- **Broken local state heals itself.** An unreadable ledger is moved aside as
  `token_ledger.sqlite.corrupt-<time>` (two copies kept) and rebuilt from the
  CLI logs; a locked database is never treated as corrupt.
- **Startup never depends on local data.** Missing or broken settings, ledger,
  snapshots or hook files may disable a feature but must not stop the pet.

## Release process

Releases are small and deliberate. Users can only be fixed by the next
release, and the updater never downgrades, so a bad release is reverted by
shipping a new patch, never by deleting a tag or Release.

- **Patch (`0.x.Y`)**: crashes, failure to start, data safety, wrong numbers,
  or a provider format change. Ship as soon as it is fixed, with the smallest
  diff that fixes that one problem.
- **Minor (`0.X.0`)**: one coherent, user-visible theme. Release when the theme
  is complete and checked. If a branch lives longer than about two weeks or
  twenty commits, split it.
- **Dependencies and toolchain** (Python, PyInstaller, Pillow, Actions) go in
  their own patch release with an extra smoke run on a clean Windows install,
  unless they fix a security issue.
- Keep large internal refactors out of releases that also change the UI.
- Ship at most two or three releases a day, apart from urgent fixes, and
  batch small same-day fixes into one release so users are not asked to
  update repeatedly.

Before tagging `vX.Y.Z`:

1. Bump `VERSION` and `app_version.py`, add the CHANGELOG section, and update
   the version in both READMEs (`tests/test_build_config.py` checks this).
2. If panels changed, refresh the README screenshots (see below).
3. Build a preview with `pack-windows.ps1` from a clean `git archive`, deploy
   it to the local install, and check the quota, clock and usage panels for
   every shipped skin in Chinese and English.
4. Run the upgrade checks: `tests/test_upgrade_safety.py` and a migration of
   a copy of a real `token_ledger.sqlite`.
5. Open a PR to `main`, merge when CI is green, then push the tag. The release
   workflow builds, tests and publishes the zip and checksum.
6. Never push another `v*` tag for an older commit: the workflow would publish
   it as the latest release. Mark historical commits with `archive/v*` tags.

## Display changes

Settings, the pet menu, and custom notices fit the active Windows monitor's
work area. Test small windows, portrait screens, taskbar insets, large windows,
and negative monitor coordinates. Settings and menu controls should stay
reachable by scrolling or Tab, and a dismissed notice should return focus to
its opener. Verify that the pet remains reachable on small work areas and the
right-click menu can open its usage report when its bubble cannot expand.
Test Chinese and English at 100%, 125%, 150%, and 200% scaling.
A simulated work area or Tk scale does not substitute for a physical
mixed-DPI or hot-plug check.

## Modules

- `pet.py`: Tk controller, main window, hover panels, layout and drag
- `settings_window.py`: the settings window
- `dialogs.py`: themed dialogs, alarm banner, toasts, purge confirmation and first-run guide
- `context_menu.py`: the right-click menu
- `pet_motion.py`: pet state and animation (mood, one-shot clips, pointer look, frame timing, sprite)
- `pet_runtime.py`: process, launch and autostart helpers shared with `watch_apps.py` (no Tk)
- `watch_apps.py`: background watcher that launches the pet with chosen desktop apps
- `fetch_usage.py`: snapshot aggregation; re-exports every provider name
- `usage_providers/`: one module per platform (`grok`, `cursor`, `codex`, `claude`) plus `common` and `windows_crypto`
- `usage_model.py`: pure status and text formatting
- `snapshot_store.py`: atomic last-known-good snapshot persistence
- `cursor_hooks.py`: safe shared Cursor hook management
- `skin_catalog.py`: theme discovery and validation
- `docs/THEMING.md`: data-driven skin theme tokens and compatibility rules
- `docs/SPRITE_EDGES.md`: Windows color-key sprite edge policy (`matte-free` / `legacy-matte`)
- `skins/crt-crab` (default), `skins/original`, `skins/chujiu`, `skins/lizhu`, `skins/megumi-kato`: pack-ready themes (drafts stay in `skins-archive/` / `work/`)
- `pet_view_model.py`: pure UI quota mapping
- `pet_settings.py`: layered `pet_state.json` with v0.3 flat aliases
- `info_modules.py`: optional module host
- `quota_module.py`: quota as an optional information module
- `clock_module.py`: local clock panel and themed alarm
- `token_ledger.py`: local session parsing, incremental scan positions and SQLite token totals
- `usage_stats.py`: background usage worker and daily summaries
- `local_usage_sources.py`: persisted Grok Build USD amounts. It no longer receives Cursor desktop stop events: the Cursor usage hook has not been installed since v0.6.7, and Cursor desktop rows recorded before then stay in the ledger and keep showing
- `cursor_spend.py`: Cursor usage CSV import
- `usage_report.py`: standalone offline HTML report
- `usage_csv.py`: daily CSV aggregation and spreadsheet-safe text fields
- `usage_pricing.py` and `pricing.json`: offline API-equivalent token cost estimates and their public sources
- `usage_budget.py`: daily budget thresholds and persisted notification state
- `quota_panel.py`, `clock_panel.py` and `usage_panel.py`: display and hit targets for the three panels
- `first_run.py`: local installation discovery for the first-run guide
- `ui_tokens.py` and `ui_kit.py`: usage theme tokens and canvas controls
- `window_geometry.py`: monitor work areas and window bounds
- `app_update.py`: GitHub Release check and verified portable update
- `tests/`: offline unit and smoke tests

Keep credential access inside the provider layer. Use temporary synthetic
session logs and mocks in automated tests. The report and token database are
machine-local artifacts.
