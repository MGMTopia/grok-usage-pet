# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['pet.py'],
    pathex=[],
    binaries=[],
    datas=[('skins', 'skins'), ('pricing.json', '.')],
    hiddenimports=[
        'fetch_usage', 'usage_providers', 'usage_providers.common', 'usage_providers.windows_crypto',
        'usage_providers.grok', 'usage_providers.cursor', 'usage_providers.codex', 'usage_providers.claude',
        'watch_apps', 'app_version', 'usage_model', 'snapshot_store',
        'cursor_hooks', 'skin_catalog', 'pet_view_model', 'pet_settings', 'info_modules',
        'quota_module', 'clock_module', 'app_update', 'localization', 'PIL._tkinter_finder',
        'token_ledger', 'local_usage_sources', 'usage_stats', 'usage_report', 'usage_csv', 'usage_budget', 'ui_tokens', 'ui_kit',
        'settings_window', 'dialogs', 'context_menu', 'pet_motion', 'pet_runtime',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['numpy', 'numpy.core', 'pandas', 'scipy', 'charset_normalizer', 'psutil', 'multiprocessing'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='GrokUsagePet',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['skins/crt-crab/app.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='GrokUsagePet',
)
