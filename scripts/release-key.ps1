# WalmAI release signing key (spec 006) - idempotent, never touches the repo.
#
# Creates:
#   <repo>/.walmai/walmai-release.keystore    (RSA 2048, valid 10000 days)
#   ~/.gradle/gradle.properties               (walmai.* credentials, replaced)
#
# frontend/android/app/build.gradle picks the key up automatically via the
# GRADLE_USER_HOME properties, then `gradlew.bat assembleRelease` produces a
# signed APK. BACK UP the keystore + password somewhere safe (offline copy):
# losing them means you cannot ship updates under the same signature.

$ErrorActionPreference = "Stop"

$repo = Split-Path $PSScriptRoot -Parent
$tl = Join-Path $env:LOCALAPPDATA "walmai-toolchain"
$keytoolCandidates = @(
    (Join-Path $tl "jdk21\bin\keytool.exe"),
    "keytool.exe"
)
$keytool = $null
foreach ($c in $keytoolCandidates) {
    if (Test-Path $c) { $keytool = $c; break }
    if (-not $c.Contains("\")) {
        $cmd = Get-Command $c -ErrorAction SilentlyContinue
        if ($cmd) { $keytool = $cmd.Source; break }
    }
}
if (-not $keytool) {
    Write-Error "keytool not found. Run scripts\toolchain.ps1 first (installs JDK 21)."
    exit 1
}

$walmaiDir = Join-Path $repo ".walmai"
$gradleDir = Join-Path $env:USERPROFILE ".gradle"
$keystore = Join-Path $walmaiDir "walmai-release.keystore"
$gradleProps = Join-Path $gradleDir "gradle.properties"

New-Item -ItemType Directory -Force -Path $walmaiDir | Out-Null
New-Item -ItemType Directory -Force -Path $gradleDir | Out-Null

if (Test-Path $keystore) {
    Write-Host "Release key already exists: $keystore"
    Write-Host "Back it up somewhere safe if you haven't. Done."
    exit 0
}

# Random 48-hex-char password (never reused, never committed)
$bytes = New-Object byte[] 24
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$pass = -join ($bytes | ForEach-Object { $_.ToString("x2") })

Write-Host "Generating release keystore: $keystore"
& $keytool -genkeypair -v `
    -keystore $keystore `
    -alias walmai `
    -keyalg RSA -keysize 2048 -validity 10000 `
    -storepass $pass -keypass $pass `
    -dname "CN=WalmAI Release, O=WalmAI, C=US"
if ($LASTEXITCODE -ne 0) { Write-Error "keytool failed"; exit 1 }

# Credentials for Gradle (GRADLE_USER_HOME properties load as project properties).
# NOTE: java.util.Properties eats backslashes as escapes — store paths with
# forward slashes (File handles them on Windows too).
$ksFwd = $keystore.Replace('\', '/')
$lines = @(
    "walmai.keystoreFile=$ksFwd",
    "walmai.storePassword=$pass",
    "walmai.keyAlias=walmai",
    "walmai.keyPassword=$pass"
)
# Replace, don't just append: a stale walmai.keystoreFile from a previous
# location would make Gradle sign with the wrong (or a missing) key.
$existing = @()
if (Test-Path $gradleProps) { $existing = @(Get-Content $gradleProps) }
$kept = @($existing | Where-Object { $_ -notmatch '^walmai\.' })
Set-Content -Path $gradleProps -Value ($kept + $lines) -Encoding ascii

Write-Host ""
Write-Host "Release key created and wired into Gradle."
Write-Host "  Keystore   : $keystore"
Write-Host "  Credentials: $gradleProps"
Write-Host "BACK UP THE KEYSTORE - you cannot ship signed updates without it."