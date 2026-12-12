# Mobile build toolchain -> %LOCALAPPDATA%\walmai-toolchain (no admin needed)
$ErrorActionPreference = 'Continue'
$tl = "$env:LOCALAPPDATA\walmai-toolchain"
$log = "$tl\toolchain.log"
New-Item -ItemType Directory -Force -Path $tl | Out-Null
function Log($m) { $line = "{0} {1}" -f (Get-Date -Format 'HH:mm:ss'), $m; Add-Content -Path $log -Value $line; Write-Host $line }

# ---- JDK 21 (Temurin) ----
$jdk = "$tl\jdk21"
if (-not (Test-Path "$jdk\bin\java.exe")) {
  Log "downloading Temurin JDK 21 ..."
  try {
    $zip = "$tl\jdk21.zip"
    Invoke-WebRequest -Uri "https://api.adoptium.net/v3/binary/latest/21/ga/windows/x64/jdk/hotspot/normal/eclipse" -OutFile $zip -UseBasicParsing
    Log ("jdk zip: {0:N0} bytes" -f (Get-Item $zip).Length)
    Expand-Archive -Path $zip -DestinationPath $tl -Force
    $ex = Get-ChildItem $tl -Directory -Filter "jdk-21*" | Select-Object -First 1
    if ($ex) { if (Test-Path $jdk) { Remove-Item $jdk -Recurse -Force }; Rename-Item $ex.FullName $jdk }
    Remove-Item $zip -Force -ErrorAction SilentlyContinue
    Log "jdk21 ready: $(Test-Path "$jdk\bin\java.exe")"
  } catch { Log "JDK download failed: $_" }
} else { Log "jdk21 already present" }

# ---- Android command-line tools + SDK packages ----
$sdk = "$tl\android-sdk"
$sdkmanager = Get-ChildItem $sdk -Recurse -Filter "sdkmanager.bat" -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $sdkmanager) {
  Log "downloading Android command-line tools ..."
  try {
    $zip = "$tl\cmdline-tools.zip"
    Invoke-WebRequest -Uri "https://dl.google.com/android/repository/commandlinetools-win-11076708_latest.zip" -OutFile $zip -UseBasicParsing
    Log ("cmdline zip: {0:N0} bytes" -f (Get-Item $zip).Length)
    Expand-Archive -Path $zip -DestinationPath "$tl\_ctmp" -Force
    New-Item -ItemType Directory -Force -Path "$sdk\cmdline-tools" | Out-Null
    if (Test-Path "$sdk\cmdline-tools\latest") { Remove-Item "$sdk\cmdline-tools\latest" -Recurse -Force }
    Move-Item "$tl\_ctmp\cmdline-tools" "$sdk\cmdline-tools\latest"
    Remove-Item "$tl\_ctmp" -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item $zip -Force -ErrorAction SilentlyContinue
    $sdkmanager = Get-ChildItem $sdk -Recurse -Filter "sdkmanager.bat" | Select-Object -First 1
    Log "cmdline tools ready: $($null -ne $sdkmanager)"
  } catch { Log "cmdline tools download failed: $_" }
} else { Log "android cmdline tools already present" }

if ($sdkmanager -and (Test-Path "$jdk\bin\java.exe")) {
  $env:JAVA_HOME = $jdk
  Log "accepting licenses + installing platform-tools, android-34, build-tools ..."
  $yes = ("y`n" * 30)
  $yes | & $sdkmanager --sdk_root=$sdk --licenses 2>&1 | Select-Object -Last 2 | ForEach-Object { Log "lic: $_" }
  & $sdkmanager --sdk_root=$sdk "platform-tools" "platforms;android-34" "build-tools;34.0.0" 2>&1 | Select-Object -Last 5 | ForEach-Object { Log "sdk: $_" }
  Log "toolchain done"
}
