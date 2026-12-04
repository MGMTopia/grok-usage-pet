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

## Test

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run-tests.ps1
```

Tests are offline. They do not open the production Tk window, access the
network, or read real Grok/Cursor credentials.

## Modules

- `pet.py`: Tk controller, animation, settings, and hover panels
- `fetch_usage.py`: Grok/Cursor/Codex/Claude adapters and snapshot aggregation
- `usage_model.py`: pure status and text formatting
- `snapshot_store.py`: atomic last-known-good snapshot persistence
- `cursor_hooks.py`: safe shared Cursor hook management
- `skin_catalog.py`: theme discovery and validation
- `docs/THEMING.md`: data-driven skin theme tokens and compatibility rules
- `docs/SPRITE_EDGES.md`: Windows color-key sprite edge policy (`matte-free` / `legacy-matte`)
- `skins/original`, `skins/megumi-kato`, `skins/chujiu`: pack-ready themes (drafts stay in `skins-archive/` / `work/`)
- `pet_view_model.py`: pure UI quota mapping
- `pet_settings.py`: layered `pet_state.json` with v0.3 flat aliases
- `info_modules.py`: optional module host
- `quota_module.py`: quota as an optional information module
- `clock_module.py`: local clock panel and themed alarm
- `app_update.py`: GitHub Release check and verified portable update
- `tests/`: offline unit and smoke tests

Keep credential access inside the provider layer. New tests must use temporary
fixtures and mocks rather than real local sessions.
