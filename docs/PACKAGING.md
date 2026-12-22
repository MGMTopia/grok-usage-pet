# Packaging and releases

The verified Windows toolchain is Python 3.12, Pillow 13.0.0, PyInstaller
6.22.3, and pyinstaller-hooks-contrib 2026.10.

## Build locally

```powershell
python -m pip install --require-hashes -r requirements-build.lock
powershell -NoProfile -ExecutionPolicy Bypass -File .\pack-windows.ps1
```

The current script:

1. verifies dependency versions;
2. runs the offline unit tests;
3. runs the source smoke test;
4. builds the PyInstaller spec;
5. runs frozen non-GUI and three-second Tk visual smoke tests;
6. verifies required themes, keeps only `pet.json` / `spritesheet.webp` /
   `app.ico` / `app.png` per skin plus declared `motions.webp` and `turns.webp` sheets, and rejects user-data files;
7. copies exact dependency license files from the build environment;
8. creates a Windows x64 ZIP and matching SHA256 file.

`pack-kawaii.ps1` remains only as a temporary compatibility wrapper. Public
artifacts, executable names, scheduled tasks, and data paths use
`GrokUsagePet`.

## Release contract

Release artifacts must be built on Windows from a version tag and include:

```text
GrokUsagePet-v<version>-Windows-x64.zip
GrokUsagePet-v<version>-Windows-x64.zip.sha256
```

Before tagging a release, verify the bundled `pricing.json` against the
official sources listed in the file. Confirm the price snapshot date and
verify that frozen smoke tests can load the rate table.

Keep credentials, quota snapshots, token ledgers, offline usage reports, CSV exports, state
files, logs, and populated data directories out of release artifacts. The CI release workflow is the preferred
source of public binaries. It builds with read-only repository permissions,
attests the ZIP with GitHub's Sigstore-backed provenance service, creates a
draft release, uploads both assets, and only then publishes the release.
