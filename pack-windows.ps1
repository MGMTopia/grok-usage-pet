param(
    [string]$PythonExe = "",
    [switch]$SkipTests
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$version = (Get-Content (Join-Path $PSScriptRoot "VERSION") -Raw).Trim()
if ($version -notmatch '^\d+\.\d+\.\d+$') {
    throw "VERSION must be a numeric semantic version (for example 0.3.8)"
}
$name = "GrokUsagePet"
$artifactName = "$name-v$version-Windows-x64"
$dist = Join-Path $PSScriptRoot "dist\$name"
$out = Join-Path $PSScriptRoot "release\$artifactName"
$zip = Join-Path $PSScriptRoot "release\$artifactName.zip"
$checksum = "$zip.sha256"

# Remove only this version's stale outputs before the test phase. Release smoke
# tests must never inspect an archive left by an older packaging implementation.
foreach ($staleOutput in @($out, $zip, $checksum)) {
    if (Test-Path -LiteralPath $staleOutput) {
        Remove-Item -LiteralPath $staleOutput -Recurse -Force
    }
}

if (-not $PythonExe) {
    $venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    $localPython = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
    if (Test-Path $venvPython) {
        $PythonExe = $venvPython
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        $PythonExe = (Get-Command python).Source
    } elseif (Test-Path $localPython) {
        $PythonExe = $localPython
    } else {
        throw "Python 3.12 not found. Pass -PythonExe or create .venv."
    }
}

$dependencyCheckCode = @'
import importlib.metadata as metadata
import sys
from pathlib import Path

pins = {}
for raw in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    line = raw.strip().rstrip("\\").strip()
    if not line or line.startswith(("#", "--")) or "==" not in line:
        continue
    name, expected = line.split("==", 1)
    pins[name.strip()] = expected.strip()

mismatches = []
for name, expected in pins.items():
    try:
        actual = metadata.version(name)
    except metadata.PackageNotFoundError:
        actual = "missing"
    if actual != expected:
        mismatches.append(f"{name}: expected {expected}, found {actual}")

if mismatches:
    raise SystemExit("build dependency mismatch: " + "; ".join(mismatches))
print("locked build dependencies OK: " + ", ".join(f"{name} {version}" for name, version in pins.items()))
'@
$dependencyCheckCode | & $PythonExe - (Join-Path $PSScriptRoot "requirements-build.lock")
if ($LASTEXITCODE -ne 0) {
    throw "Build dependencies do not match the release lock. Run: $PythonExe -m pip install --require-hashes -r requirements-build.lock"
}

if (-not $SkipTests) {
    & (Join-Path $PSScriptRoot "run-tests.ps1") -PythonExe $PythonExe
    if ($LASTEXITCODE -ne 0) { throw "Tests failed" }
}

& $PythonExe -m PyInstaller --noconfirm --clean "GrokUsagePet.spec"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
if (-not (Test-Path $dist)) { throw "PyInstaller did not produce $dist" }

$builtExe = Join-Path $dist "$name.exe"
& $builtExe --smoke-test
if ($LASTEXITCODE -ne 0) { throw "Frozen executable smoke test failed" }
& $builtExe --visual-smoke-test
if ($LASTEXITCODE -ne 0) { throw "Frozen executable visual smoke test failed" }

if (Test-Path $out) { Remove-Item -LiteralPath $out -Recurse -Force }
New-Item -ItemType Directory -Path (Split-Path $out) -Force | Out-Null
Copy-Item -LiteralPath $dist -Destination $out -Recurse
foreach ($file in @("使用说明.txt", "CHANGELOG.md", "LICENSE", "NOTICE.md", "ASSETS_NOTICE.md", "SECURITY.md", "THIRD_PARTY_NOTICES.md")) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination (Join-Path $out $file) -Force
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot "packaging\windows\start_pet.bat") -Destination (Join-Path $out "start_pet.bat") -Force
Copy-Item -LiteralPath (Join-Path $PSScriptRoot "packaging\windows\register_watch.ps1") -Destination (Join-Path $out "register_watch.ps1") -Force
Set-Content -LiteralPath (Join-Path $out ".grok-usage-pet-install") -Value "grok-usage-pet-portable-v1" -Encoding ascii -NoNewline

$thirdPartyDir = Join-Path $out "THIRD_PARTY_LICENSES"
New-Item -ItemType Directory -Path $thirdPartyDir -Force | Out-Null
$pythonRoot = (& $PythonExe -c "import sys; print(sys.base_prefix)").Trim()
if ($LASTEXITCODE -ne 0 -or -not $pythonRoot) { throw "could not locate Python base prefix" }
$pythonLicense = Join-Path $pythonRoot "LICENSE.txt"
$packageLicenseCode = @'
import importlib.metadata as metadata
import sys

dist = metadata.distribution(sys.argv[1])
candidates = [
    item for item in (dist.files or [])
    if item.name.lower() in {"license", "license.txt", "copying", "copying.txt"}
    and "licenses" in str(item).lower()
]
if not candidates:
    raise SystemExit(f"license file not found for {sys.argv[1]}")
print(dist.locate_file(candidates[0]))
'@
$pillowLicense = ($packageLicenseCode | & $PythonExe - "Pillow").Trim()
if ($LASTEXITCODE -ne 0 -or -not $pillowLicense) { throw "could not locate Pillow license" }
$pyInstallerLicense = ($packageLicenseCode | & $PythonExe - "PyInstaller").Trim()
if ($LASTEXITCODE -ne 0 -or -not $pyInstallerLicense) { throw "could not locate PyInstaller license" }
$tclTkLicense = Get-ChildItem -LiteralPath (Join-Path $pythonRoot "tcl") -Filter "license.terms" -Recurse -File | Select-Object -First 1
if (-not (Test-Path $pythonLicense)) { throw "could not locate Python license" }
if (-not $tclTkLicense) { throw "could not locate Tcl/Tk license" }
Copy-Item -LiteralPath $pythonLicense -Destination (Join-Path $thirdPartyDir "PYTHON_LICENSE.txt") -Force
Copy-Item -LiteralPath $pillowLicense -Destination (Join-Path $thirdPartyDir "PILLOW_LICENSE.txt") -Force
Copy-Item -LiteralPath $pyInstallerLicense -Destination (Join-Path $thirdPartyDir "PYINSTALLER_COPYING.txt") -Force
Copy-Item -LiteralPath $tclTkLicense.FullName -Destination (Join-Path $thirdPartyDir "TCL_TK_LICENSE.txt") -Force

$skinRoot = Join-Path $out "_internal\skins"
$releaseSkins = @("crt-crab", "original", "megumi-kato", "chujiu", "lizhu")
$allowedSkinFiles = @("pet.json", "spritesheet.webp", "app.ico", "app.png")
$packedSkinDirs = @(Get-ChildItem -LiteralPath $skinRoot -Directory | ForEach-Object { $_.Name })
$extraSkins = @($packedSkinDirs | Where-Object { $releaseSkins -notcontains $_ })
if ($extraSkins.Count -gt 0) {
    throw "pack contains extra skins (move drafts out of skins/): $($extraSkins -join ', ')"
}
$missingSkins = @($releaseSkins | Where-Object { $packedSkinDirs -notcontains $_ })
if ($missingSkins.Count -gt 0) {
    throw "pack missing required skin dirs: $($missingSkins -join ', ')"
}
foreach ($skinId in $releaseSkins) {
    $skinDir = Join-Path $skinRoot $skinId
    $skinFiles = $allowedSkinFiles
    $manifest = Get-Content -LiteralPath (Join-Path $skinDir "pet.json") -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($manifest.extensionAnimations) { $skinFiles += "motions.webp" }
    if ($manifest.directionalTransitions -eq $true) { $skinFiles += "turns.webp" }
    Get-ChildItem -LiteralPath $skinDir -Force | Where-Object {
        $_.PSIsContainer -or ($skinFiles -notcontains $_.Name)
    } | Remove-Item -Recurse -Force
    foreach ($need in $skinFiles) {
        if (-not (Test-Path (Join-Path $skinDir $need))) { throw "pack missing skins\$skinId\$need" }
    }
}

& $PythonExe -m packaging_check_motions $skinRoot
if ($LASTEXITCODE -ne 0) { throw "Invalid skin motion assets" }

$forbidden = @("auth.json", ".credentials.json", "state.vscdb", "pet_state.json", "usage.json", "usage.txt", "pet.log", "pet.log.1", "watch.log",
    "cursor-spend.json", "token_ledger.sqlite", "token_ledger.sqlite-journal", "token_ledger.sqlite-wal", "token_ledger.sqlite-shm", "usage.html")
$leaks = Get-ChildItem -LiteralPath $out -Recurse -File | Where-Object {
    $forbidden -contains $_.Name.ToLowerInvariant() -or $_.Name -like "token-usage.csv" -or $_.Name -like "token-usage-*.csv"
}
if ($leaks) { throw "pack contains forbidden user data: $($leaks.FullName -join ', ')" }

$secretPatterns = @(
    'C:\\Users\\[A-Za-z0-9._-]+\\',
    'sk-[A-Za-z0-9_-]{20,}',
    'gh[pousr]_[A-Za-z0-9_]{20,}',
    'AKIA[0-9A-Z]{16}',
    '-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----'
)
$textFiles = Get-ChildItem -LiteralPath $out -Recurse -File | Where-Object { $_.Extension -in @('.txt', '.md', '.json', '.py', '.ps1', '.bat', '.xml', '.yml', '.yaml') }
foreach ($file in $textFiles) {
    $content = Get-Content -LiteralPath $file.FullName -Raw -ErrorAction Stop
    foreach ($pattern in $secretPatterns) {
        if ($content -match $pattern) { throw "pack content check failed: $($file.FullName) matched $pattern" }
    }
    if ($content -match '(?i)lirui') { throw "pack content check failed: $($file.FullName) matched lirui" }
}
$packRoot = (Resolve-Path -LiteralPath $out).Path.TrimEnd('\')
Get-ChildItem -LiteralPath $out -Recurse | ForEach-Object {
    $relative = $_.FullName.Substring($packRoot.Length)
    if ($relative -match '(?i)lirui|skins-archive|hatch-pet-|\\work\\|\\test\\') {
        throw "pack path check failed: $relative"
    }
}

if (Test-Path $zip) { Remove-Item -LiteralPath $zip -Force }
if (Test-Path $checksum) { Remove-Item -LiteralPath $checksum -Force }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory($out, $zip, [System.IO.Compression.CompressionLevel]::Optimal, $true)
$zipHash = Get-FileHash -LiteralPath $zip -Algorithm SHA256
"$($zipHash.Hash) *$([IO.Path]::GetFileName($zip))" | Set-Content -LiteralPath $checksum -Encoding ascii

Write-Host "packed $out"
Write-Host "zip $zip"
$zipHash | Format-Table Path, Hash
Get-Item -LiteralPath $checksum, $zip | Format-Table Name, Length, LastWriteTime
