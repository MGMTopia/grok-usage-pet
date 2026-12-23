#!/bin/bash
# Run this on a Mac. Windows cannot cross-compile a .app.
# Experimental: macOS is not a shipped platform. Hidden imports match
# GrokUsagePet.spec (tests/test_build_config.py keeps them in step).
set -euo pipefail
cd "$(dirname "$0")"
python3 -m pip install -q "Pillow==13.0.0" "PyInstaller==6.22.3" "pyinstaller-hooks-contrib==2026.10"
hidden=()
for module in \
  fetch_usage usage_providers usage_providers.common usage_providers.windows_crypto \
  usage_providers.grok usage_providers.cursor usage_providers.codex usage_providers.claude \
  watch_apps app_version usage_model snapshot_store \
  cursor_hooks skin_catalog pet_view_model pet_settings info_modules \
  quota_module clock_module app_update localization PIL._tkinter_finder \
  token_ledger local_usage_sources usage_stats usage_report usage_csv usage_budget ui_tokens ui_kit \
  settings_window dialogs context_menu pet_motion pet_runtime; do
  hidden+=(--hidden-import "$module")
done
python3 -m PyInstaller --noconfirm --clean --windowed --onedir \
  --name GrokUsagePet \
  --icon skins/crt-crab/app.png \
  --add-data "pricing.json:." \
  --add-data "skins:skins" \
  "${hidden[@]}" \
  --exclude-module numpy \
  --exclude-module pandas \
  --exclude-module scipy \
  pet.py
rm -rf release/GrokUsagePet-mac
mkdir -p release
cp -R dist/GrokUsagePet release/GrokUsagePet-mac
cp "使用说明.txt" release/GrokUsagePet-mac/
echo "packed release/GrokUsagePet-mac"
