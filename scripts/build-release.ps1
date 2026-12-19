# WalmAI signed release APK - one command, zero guesswork (spec 006).
#
# Pipeline: release key (if missing) -> vite build -> cap sync -> gradle
# assembleRelease -> apksigner verify -> copy to <repo>/releases/walmai-<ver>.apk
#
# versionName/versionCode are read from the repo-root pyproject.toml by
# frontend/android/app/build.gradle, so the APK always matches the package.

$ErrorActionPreference = "Stop"

$repo = Split-Path $PSScriptRoot -Parent
$tl = Join-Path $env:LOCALAPPDATA "walmai-toolchain"
$env:JAVA_HOME = Join-Path $tl "jdk21"
$env:PATH = "$env:JAVA_HOME\bin;$env:PATH"

# 0) Release key must exist (creates one on first run) - lives inside the
# repo (.walmai/, gitignored) so nothing WalmAI-owned lands outside it.
$keystore = Join-Path $repo ".walmai\walmai-release.keystore"
if (-not (Test-Path $keystore)) {
    Write-Host "No release key found - creating one..."
    & (Join-Path $PSScriptRoot "release-key.ps1")
    if ($LASTEXITCODE -ne 0) { exit 1 }
}

# 1) Frontend production build
Set-Location (Join-Path $repo "frontend")
if (-not (Test-Path "node_modules")) {
    npm install --engine-strict=false
    if ($LASTEXITCODE -ne 0) { Write-Error "npm install failed"; exit 1 }
}
# vite and cap sync (and their plugins) can write warnings to stderr; under
# ErrorActionPreference = Stop those abort the script before gradle ever runs.
# Same guard the desktop exe build script uses.
$prevEAP = $ErrorActionPreference
$ErrorActionPreference = "Continue"
npx vite build 2>&1 | ForEach-Object { $_ }
$viteExit = $LASTEXITCODE
npx cap sync android 2>&1 | ForEach-Object { $_ }
$capExit = $LASTEXITCODE
$ErrorActionPreference = $prevEAP
if ($viteExit -ne 0) { Write-Error "vite build failed"; exit 1 }
if ($capExit -ne 0) { Write-Error "cap sync failed"; exit 1 }

# 2) Signed Android release
Set-Location (Join-Path $repo "frontend\android")
.\gradlew.bat assembleRelease --console=plain
if ($LASTEXITCODE -ne 0) { Write-Error "gradle assembleRelease failed"; exit 1 }

# 3) Verify signature + version, collect artifact
$bt = (Get-ChildItem (Join-Path $tl "android-sdk\build-tools") -Directory |
    Sort-Object Name -Descending | Select-Object -First 1).FullName
$apk = Join-Path $repo "frontend\android\app\build\outputs\apk\release\app-release.apk"
if (-not (Test-Path $apk)) { Write-Error "release APK missing: $apk"; exit 1 }

& "$bt\apksigner.bat" verify $apk
if ($LASTEXITCODE -ne 0) { Write-Error "APK signature verification FAILED"; exit 1 }

$badging = & "$bt\aapt.exe" dump badging $apk
$pkgLine = $badging | Select-String -Pattern "^package:" | Select-Object -First 1
$ver = "0.0.0"
if ($pkgLine.Line -match "versionName='([^']+)'") { $ver = $Matches[1] }

$dest = Join-Path $repo "releases"
New-Item -ItemType Directory -Force -Path $dest | Out-Null
$out = Join-Path $dest "walmai-$ver.apk"
Copy-Item $apk $out -Force

$sizeMB = [math]::Round((Get-Item $out).Length / 1MB, 2)
Write-Host ""
Write-Host "SIGNED RELEASE APK: $out ($sizeMB MB, versionName $ver)"
Write-Host "Signature verified. Back up the keystore: $keystore"