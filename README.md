# WalmAI

**Aapka personal AI — aapke device par, aapke naam se.**

WalmAI do amazing projects ka combination hai:

- **[OpenJarvis](https://github.com/open-jarvis/OpenJarvis)** (Stanford) — local-first AI framework: inference engines, agents, memory, tools, skills, telemetry, evals. WalmAI isay **brain** ke tor par use karta hai (path dependency, code duplicate nahi hota).
- **[OpenUltron](https://github.com/codeWithNitish01/OpenUltron)** — voice assistant pattern: wake word, speech-to-text, deep metallic TTS, floating orb + tray desktop shell.
- **WalmAI khud** — dono ko joorning layer: **first-run naam setup flow**, branding engine (naam har jagah replace hota hai), **do editions — Desktop app (native window + tray + orb) aur Mobile APK (Capacitor)** — aur ek single CLI. Interface jaan-boojh kar **OpenUltron-style** hai (zinc/slate + cyan, Chakra Petch, sidebar layout, command palette).

---

## ✨ WalmAI Flow (sabse khaas feature)

Jesy hi WalmAI pehli baar start hoga, woh aapse poochega:

> **"Apne AI ka naam kya rakhein?"**

Aapne jawab diya (jaise **"Jarivs"**) — bas, ab **har jagah sirf wahi naam chalega**:

| Jagah | Naam kaise pohanchta hai |
|---|---|
| App title + wordmark | `/v1/walmai/name` → `document.title`, UI headers |
| Setup screen | NameSetupGate (first-run, Ultron-style) |
| Voice/TTS greetings | `voice.synth()` + `branding.tts_line()` |
| Chat persona (system prompt) | `branding.persona_system_prompt()` → `agent.default_system_prompt` |
| Overlay circle label | `orb_widget.py` (Ultron wala churning-web orb) |
| CLI greetings/prompts | `branding.ui_strings()` |

Naam kabhi bhi badla ja sakta hai: `walmai name "Friday"` (ya Settings screen se)

## 🎨 UI/UX — interface sirf OpenUltron jaisa

Decision (v0.2): WalmAI ka interface **OpenUltron frontend hi hai** — `frontend/`
(React 19 + Vite + Tailwind 4 + shadcn):

- Zinc/slate neutrals + cyan accent; light/dark dono (system pref follow)
- Chakra Petch display font, sidebar layout, command palette (Ctrl+K)
- Pages: Chat, Dashboard, Settings, GetStarted, Agents, DataSources, Logs, UltronPage (orb)
- WalmAI layer sirf seam par: `NameSetupGate` (first-run naam), `lib/walmai.ts`
  (branding → title/wordmark), analytics neutralized (local-first)
- Desktop overlay orb = OpenUltron ka churning-web mesh (`src/walmai/orb_widget.py`)

Purana unslop-designed prototype `app/` mein hai — retired reference ke tor
par, ship nahi hota. Methodology notes: `specs/002-ui-ultron-interface/spec.md`.

---

## 🚀 Install & Run

### Requirements

| | |
|---|---|
| OS | Windows 10/11 (desktop orb/tray), macOS/Linux (server+CLI+HUD) |
| Python | 3.11 – 3.13 |
| [uv](https://docs.astral.sh/uv/) | Python package manager |
| Node.js | 22+ (HUD frontend) |
| Inference engine | llama.cpp / Ollama / vLLM (ya cloud keys) — OpenJarvis auto-detect karta hai |
| Microphone | voice mode ke liye |

### Setup

```powershell
cd walmai
uv sync --extra dev
cd frontend; npm install --engine-strict=false; cd ..
```

### Run

```powershell
# Desktop shell (tray + floating orb + server + HUD browser)
.\Start WalmAI.cmd

# Ya CLI se:
.venv\Scripts\walmai.exe            # bare command = first-run naam setup + chat
.venv\Scripts\walmai.exe doctor     # health checks
.venv\Scripts\walmai.exe voice      # voice mode (bolein, sunen)
.venv\Scripts\walmai.exe start      # server daemon
.venv\Scripts\walmai.exe stop
.venv\Scripts\walmai.exe status
```

> **Note (Windows):** `frontend/.npmrc` mein `engine-strict=true` hai aur package
> `npm >= 11.19` maangta hai. Agar aapka npm purana hai to install command mein
> `--engine-strict=false` lagayein (ya `npm install -g npm@latest` karein).

---

## 📱 Mobile App (APK — web app nahi)

Mobile edition **Capacitor** se native APK banata hai — same `frontend/` UI
(Ultron-style interface), WebView shell ke andar. Toolchain (ek baar, ~1.5GB):
JDK 21 + Android SDK `scripts/toolchain.ps1` install karta hai
(`%LOCALAPPDATA%\walmai-toolchain`).

### APK build

```powershell
cd frontend
npm install --engine-strict=false
npx vite build
npx cap sync android
cd android; .\gradlew.bat assembleDebug
# APK: frontend\android\app\build\outputs\apk\debug\app-debug.apk
```

Phone par install karein (sideload), phir:

1. PC par server LAN expose karein: `walmai lan on` (firewall prompt allow karein)
2. App kholein → **Connect screen** → PC ka address daalein (jaise
   `192.168.1.10:8002`) → Connect
3. Naam setup → chat/voice — sab kuch phone se, AI PC par (local-first).

Voice mode ke liye mic permission app mangta hai (manifest mein
`RECORD_AUDIO` declared hai). Release APK (signed) ke liye:
`gradlew assembleRelease` + apna signing key.

**Desktop app** = native window (pywebview/WebView2), tray icon, aur Ultron wala
overlay circle — koi browser tab nahi.

---

## 🏗️ Architecture

```
 aap (voice/text) ──▶ Orb/HUD/CLI
                         │
                         ▼
              WalmAI API server (FastAPI, 127.0.0.1:8000)
              ├── OpenJarvis create_app()  ← brain: /v1/chat/completions,
              │     engine discovery (llama.cpp/Ollama/vLLM/cloud),
              │     memory, agents, telemetry, skills
              └── walmai router            ← /v1/walmai/name, /branding,
                    /speak, /info, /wake/status
                         │
        ┌────────────────┼─────────────────┐
        ▼                ▼                 ▼
   voice.py          branding.py         config.py
   edge-tts + FX     naam har jagah      ~/.walmai/config.toml
   faster-whisper    replace               (ai_name, voice, ports)
   (STT local)
```

**Design principle:** WalmAI brain ka code duplicate nahi karta — OpenJarvis ko
`pyproject.toml` ke `[tool.uv.sources]` se path dependency ke tor par install
karta hai. Voice layer OpenUltron ke pattern par bana hai. Naam ka control ek
single jagah hai: `branding.py`.

### Key modules

| Module | Kaam |
|---|---|
| `config.py` | `~/.walmai/config.toml` (ya `WALMAI_HOME` override) — naam, voice, ports; atomic save |
| `branding.py` | Naam replacement engine: `{name}/{Name}/{NAME}` templates, persona prompt, UI strings |
| `namesetup.py` | First-run flow (CLI prompt, env override `WALMAI_AI_NAME`) |
| `voice.py` | TTS (Edge neural + metallic FX + SAPI offline fallback), STT (faster-whisper), wake-word (optional extra) |
| `server_routes.py` | `/v1/walmai/*` API routes |
| `serve_cmd.py` | Server: OpenJarvis engine resolve → create_app → WalmAI router → uvicorn |
| `desktop.py` | Tray icon + floating orb + autostart + service supervision |
| `cli.py` | `walmai` command: chat, voice, start/stop/status, doctor, name, setup |
| `frontend/` | React HUD (OpenUltron se rebranded) + NameSetupGate + PWA manifest |

---

## 🧪 Tests

```powershell
uv sync --extra dev
uv run pytest tests/ -q
```

Tests `WALMAI_HOME` ko temp dir mein point karte hain — aapki real config safe rehti hai.

---

## 🔒 Privacy

- Sab kuch `127.0.0.1` par default — network se reachable nahi.
- STT local hai (faster-whisper); audio machine se bahar nahi jata.
- TTS Edge neural use karta hai (internet chahiye) — offline SAPI fallback available.
- Cloud models (OmniRoute/OpenAI/etc.) siradag opt-in hain, OpenJarvis ke config se.

## 📄 License

Apache-2.0 (OpenJarvis + OpenUltron dono Apache-2.0 hain; WalmAI bhi wahi follow karta hai).
