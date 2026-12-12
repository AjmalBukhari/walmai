# WalmAI Mobile App

Mobile app **native APK** hai — Capacitor WebView shell ke andar wahi
`app/` frontend chalta hai. Koi web app / PWA distribute nahi hota.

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
cd app
npm install --engine-strict=false
npx vite build          # dist/ — Capacitor isi ko package karta hai
npx cap sync android
cd android
$env:JAVA_HOME = "$env:LOCALAPPDATA\walmai-toolchain\jdk21"
.\gradlew.bat assembleDebug
```

APK milega: `app\android\app\build\outputs\apk\debug\app-debug.apk`

Phone par copy karke install karein (unknown sources allow karein), ya:

```powershell
$adb = "$env:LOCALAPPDATA\walmai-toolchain\android-sdk\platform-tools\adb.exe"
& $adb install -r "C:\Users\Black Prince PC\Desktop\test\walmai\app\android\app\build\outputs\apk\debug\app-debug.apk"
```

## Phone se connect

1. PC par: `walmai lan on` → server `0.0.0.0` par bind hota hai; command
   aapko LAN IP deta hai (jaise `192.168.1.10:8002`).
2. Windows Firewall → Python ke liye inbound allow (pehli baar prompt aata hai).
3. Phone (same Wi-Fi) par app kholein → **Connect screen** → wahi address
   daalein → Connect.
4. Pehli baar naam poocha jayega (WalmAI flow) — uske baad har jagah wahi naam.

Address localStorage mein save hota hai; badalne ke liye app data clear karein
ya `adb shell` se.

## Voice on mobile

- Voice view ka mic button `RECORD_AUDIO` permission use karta hai (manifest mein
  declared). Android WebView mein getUserMedia permission grant hone par chalta
  hai; agar mute rahe to app permissions mein mic allow karein.
- Audio → PC par `POST /v1/walmai/stt` (faster-whisper, local) → reply →
  `POST /v1/walmai/speak` → WAV playback. Sab kuch aapke network par, cloud nahi.

## Release build (Play Store)

```powershell
cd app\android
# signing: keytool se debug ke jagah release key use karein (android/app/build.gradle)
.\gradlew.bat assembleRelease
```

iOS chahiye to: same `app/` + `npx cap add ios` (macOS + Xcode zaroori hai —
Windows par possible nahi).
