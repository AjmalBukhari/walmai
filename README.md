# WalmAI

**Aapka personal AI - aapke device par, aapke naam se.**

WalmAI ek local-first personal AI assistant hai jo aapke apne device par chalta hai.
Iska sabse khas feature **name-first setup** hai: pehli baar app start hoti hai to
WalmAI aapse AI ka naam poochta hai, aur phir wahi naam poori app mein use hota hai.

## Key Features

- **Personal AI name**: first-run setup ke baad UI, voice, chat persona, tray/orb, aur CLI sab jagah aapka chosen name.
- **Local-first**: default server `127.0.0.1` par bind hota hai.
- **Chat + Voice**: text chat, speech-to-text (faster-whisper), text-to-speech (Edge TTS + local FX), wake/conversation flow.
- **Desktop app**: native window + tray + overlay orb.
- **Mobile app**: same frontend se Capacitor Android build.
- **OpenAI-compatible inference config**: local/cloud OpenAI-compatible endpoints ko base URL + API key + model se connect karein.

## Quick Start

### Requirements

| | |
|---|---|
| OS | Windows 10/11 (full desktop shell), macOS/Linux (server + CLI) |
| Python | 3.11 - 3.13 |
| uv | Python package manager |
| Node.js | 22+ (frontend build/dev) |
| Inference | Ollama / llama.cpp / vLLM / LM Studio / OpenAI-compatible endpoint |

### Setup

```powershell
cd walmai
uv sync --extra dev
cd frontend; npm install --engine-strict=false; cd ..
```

### Run

```powershell
# Desktop shell
.\Start WalmAI.cmd

# Or CLI
.\.venv\Scripts\walmai.exe            # first run = name setup + chat
.\.venv\Scripts\walmai.exe serve      # API server
.\.venv\Scripts\walmai.exe doctor     # health checks
.\.venv\Scripts\walmai.exe name "Nova"
```

## Mobile (Android)

```powershell
cd frontend
npm install --engine-strict=false
npx vite build
npx cap sync android
cd android; .\gradlew.bat assembleDebug
```

APK output: `frontend\android\app\build\outputs\apk\debug\app-debug.apk`

Phone par app open karein, PC server ka address set karein (jaise `192.168.1.10:8000`), phir connect karein.

## Architecture

```text
User (text/voice)
   -> Desktop/Mobile/Web UI
   -> WalmAI FastAPI server (/v1/chat/completions + /v1/walmai/*)
   -> WalmAI engine resolver (OpenAI-compatible provider)
   -> WalmAI voice/branding/config/services
```

Main modules:
- `src/walmai/branding.py` - name/identity strings
- `src/walmai/config.py` - local config (`~/.walmai/config.toml`)
- `src/walmai/engine.py` / `engine_resolve.py` - inference connection
- `src/walmai/serve_cmd.py` - API server
- `src/walmai/server_routes.py` - WalmAI API routes
- `src/walmai/voice.py` - STT/TTS
- `src/walmai/desktop.py` - desktop shell
- `frontend/` - UI

## Tests

```powershell
uv run pytest tests -q
```

## Privacy

- Default bind: `127.0.0.1` (local-only).
- Config/state: `~/.walmai/` (or `WALMAI_HOME`).
- STT is local (faster-whisper).
- TTS default uses Edge TTS when available; local/offline fallbacks exist.

## License

Apache-2.0
