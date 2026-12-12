# WalmAI Mobile Edition (APK)

Mobile app **native APK** hai — Capacitor WebView shell ke andar wahi
`frontend/` UI chalta hai (OpenUltron-style interface: zinc/slate + cyan,
Chakra Petch, sidebar + command palette). Koi web app / PWA distribute nahi hota.

## Toolchain (ek baar setup)

`scripts/toolchain.ps1` sab kuch `%LOCALAPPDATA%\walmai-toolchain` mein install
karta hai (bina admin ke):

- `jdk21\` — Temurin JDK 21 (Gradle + Android build ke liye)
- `android-sdk\` — command-line tools, platform-tools, platforms;android-34 + 37.2, build-tools

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\toolchain.ps1
```

(Already installed hai agar toolchain folder maujood hai.)

## APK build

```powershell
cd frontend
npm install --engine-strict=false
npx vite build          # dist/ — Capacitor isi ko package karta hai
npx cap sync android
$env:JAVA_HOME = "$env:LOCALAPPDATA\walmai-toolchain\jdk21"
cd android; .\gradlew.bat assembleDebug
```

APK milega: `frontend\android\app\build\outputs\apk\debug\app-debug.apk`

Phone par install karein (sideload), ya:

```powershell
$adb = "$env:LOCALAPPDATA\walmai-toolchain\android-sdk\platform-tools\adb.exe"
& $adb install -r "C:\Users\Black Prince PC\Desktop\test\walmai\frontend\android\app\build\outputs\apk\debug\app-debug.apk"
```

## Phone se connect

1. PC par: `walmai lan on` → server `0.0.0.0` par bind hota hai; command
   aapko LAN IP deta hai (jaise `192.168.1.10:8000`).
2. Windows Firewall → Python ke liye inbound allow (pehli baar prompt aata hai).
3. Phone (same Wi-Fi) par app kholein → **Connect screen** → wahi address
   daalein → Connect.
4. Pehli baar naam poocha jayega (WalmAI flow) — uske baad har jagah wahi naam.

Address localStorage mein save hota hai; badalne ke liye app data clear karein.

## Voice on mobile

- Mic button `RECORD_AUDIO` permission use karta hai (manifest mein declared).
  Permission deny ho to app graceful UI dikhata hai.
- Audio → PC par `POST /v1/walmai/stt` (faster-whisper, local) → reply →
  `POST /v1/walmai/speak` → playback. Sab kuch aapke LAN par, cloud nahi
  (jab tak aap cloud engine opt-in na karein).
- TTS backend switch: `walmai voice-backend voicestudio|edge` (PC par) —
  dono editions same `/v1/walmai/*` contract use karte hain (Constitution II).

## Release build (sellable)

```powershell
cd frontend\android
# 1) signing key (ek baar, offline safe rakhein):
#    keytool -genkeypair -v -keystore walmai-release.keystore -alias walmai -keyalg RSA -keysize 2048 -validity 10000
# 2) android/app/build.gradle mein signingConfigs release add karein (keystore path + properties se creds)
.\gradlew.bat assembleRelease
```

Release APK **debug key se ship nahi hoti** (Constitution VI). iOS chahiye to:
same `frontend/` + `npx cap add ios` (macOS + Xcode zaroori hai).

## Licence note

Interface OpenUltron (Apache-2.0) se hai — redistribution par license/NOTICE
retain karna zaroori hai (ATTRIBUTION.md checklist).