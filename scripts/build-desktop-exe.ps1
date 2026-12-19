# WalmAI desktop .exe + installer - one command (spec 006, desktop edition).
#
# Pipeline: vite build -> PyInstaller (onedir) -> Inno Setup installer
#           (or a portable .zip when Inno Setup is not installed).
#
# Output: <repo>/releases/WalmAI-Setup-<ver>.exe   (installer)
#         <repo>/releases/WalmAI-<ver>-portable.zip (fallback)
#
# Requires: the project venv (.venv) with the app's dependencies, Node.js for
# the frontend build, and (optionally) Inno Setup 6 for the installer.
#
# NOTE: keep this file pure ASCII. Windows PowerShell 5.1 reads .ps1 as ANSI;
# a UTF-8 em dash decodes to a smart-quote byte and breaks parsing.

$ErrorActionPreference = "Stop"

$repo = Split-Path $PSScriptRoot -Parent
$py = Join-Path $repo ".venv\Scripts\python.exe"
$pyi = Join-Path $repo ".venv\Scripts\pyinstaller.exe"
$spec = Join-Path $repo "packaging\walmai.spec"
$iss = Join-Path $repo "packaging\walmai-setup.iss"
$dist = Join-Path $repo "build\exe"
$releases = Join-Path $repo "releases"

# 0) Version from pyproject.toml (single source of truth)
$ver = "0.0.0"
$pp = Get-Content (Join-Path $repo "pyproject.toml") -Raw
if ($pp -match '(?m)^version\s*=\s*"([^"]+)"') { $ver = $Matches[1] }
Write-Host "Building WalmAI desktop v$ver"

# 1) Frontend production build (the UI the exe serves statically)
Set-Location (Join-Path $repo "frontend")
if (-not (Test-Path "node_modules")) {
    Write-Host "npm install..."
    npm install --engine-strict=false
    if ($LASTEXITCODE -ne 0) { Write-Error "npm install failed"; exit 1 }
}
Write-Host "vite build..."
# vite and its plugins can write warnings to stderr; under
# ErrorActionPreference = Stop those would abort the script before we ever
# reach PyInstaller. Same guard the PyInstaller step below uses.
$prevEAP = $ErrorActionPreference
$ErrorActionPreference = "Continue"
npx vite build 2>&1 | ForEach-Object { $_ }
$viteExit = $LASTEXITCODE
$ErrorActionPreference = $prevEAP
if ($viteExit -ne 0) { Write-Error "vite build failed"; exit 1 }
if (-not (Test-Path "dist\index.html")) { Write-Error "frontend/dist missing after build"; exit 1 }

# 2) PyInstaller (install on first run)
if (-not (Test-Path $pyi)) {
    Write-Host "installing PyInstaller..."
    $uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
    if (-not $uv) { $uv = Join-Path $env:USERPROFILE ".local\bin\uv.exe" }
    & $uv pip install --python $py pyinstaller
    if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller install failed"; exit 1 }
}
Set-Location $repo
if (Test-Path $dist) { Remove-Item $dist -Recurse -Force }
Write-Host "PyInstaller (this takes several minutes - heavy native deps)..."
# PyInstaller writes progress to stderr; keep it from tripping ErrorActionPreference.
$prevEAP = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $pyi $spec --noconfirm --distpath $dist --workpath (Join-Path $repo "build\pyi-work") 2>&1 |
    ForEach-Object { $_ }
$pyiExit = $LASTEXITCODE
$ErrorActionPreference = $prevEAP
if ($pyiExit -ne 0) { Write-Error "PyInstaller build failed (exit $pyiExit)"; exit 1 }

$exeDir = Join-Path $dist "WalmAI"
$exe = Join-Path $exeDir "WalmAI.exe"
if (-not (Test-Path $exe)) { Write-Error "frozen exe missing: $exe"; exit 1 }

New-Item -ItemType Directory -Force -Path $releases | Out-Null

# 3) Installer (Inno Setup) or portable zip fallback
$iscc = $null
foreach ($c in @(
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe",
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    (Join-Path $env:LOCALAPPDATA "Inno Setup 6\ISCC.exe")
)) { if (Test-Path $c) { $iscc = $c; break } }
$cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
if ($cmd) { $iscc = $cmd.Source }

if ($iscc) {
    Write-Host "Inno Setup installer..."
    & $iscc "/DMyAppVersion=$ver" "/DReleasesDir=$releases" $iss
    if ($LASTEXITCODE -ne 0) { Write-Error "Inno Setup compile failed"; exit 1 }
    $setup = Join-Path $releases "WalmAI-Setup-$ver.exe"
    if (Test-Path $setup) {
        $mb = [math]::Round((Get-Item $setup).Length / 1MB, 1)
        Write-Host ""
        Write-Host "INSTALLER: $setup ($mb MB)"
        Write-Host "Install it on any Windows 10/11 PC (WebView2 runtime required)."
    }
} else {
    Write-Host "Inno Setup not found - packaging a portable .zip instead."
    $zip = Join-Path $releases "WalmAI-$ver-portable.zip"
    if (Test-Path $zip) { Remove-Item $zip -Force }
    Compress-Archive -Path (Join-Path $exeDir "*") -DestinationPath $zip
    $mb = [math]::Round((Get-Item $zip).Length / 1MB, 1)
    Write-Host ""
    Write-Host "PORTABLE: $zip ($mb MB)"
    Write-Host "Extract anywhere and run WalmAI.exe. (Install Inno Setup 6 for a real installer.)"
}

Write-Host "Frozen exe folder: $exeDir"