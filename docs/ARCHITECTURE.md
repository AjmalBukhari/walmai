# WalmAI Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│  User surfaces                                                  │
│  • CLI (walmai / walmai chat / walmai voice)                    │
│  • Desktop shell (tray + floating orb, pythonw)                  │
│  • HUD frontend (React PWA — desktop browser + mobile install)    │
└───────────────┬─────────────────────────────────────────────────┘
                │ HTTP (/v1/*)
                ▼
┌─────────────────────────────────────────────────────────────────┐
│  WalmAI API server  (serve_cmd.py → uvicorn)                   │
│                                                                  │
│  ┌────────────────────────┐   ┌──────────────────────────────┐  │
│  │ OpenJarvis create_app │   │ walmai router                │  │
│  │ (brain, as dependency)│   │ /v1/walmai/name  (GET/POST)  │  │
│  │ • /v1/chat/completions│   │ /v1/walmai/branding (GET)    │  │
│  │ • engines: llamacpp,  │   │ /v1/walmai/speak   (POST→WAV)│  │
│  │   ollama, vllm, cloud │   │ /v1/walmai/info    (GET)     │  │
│  │ • memory, agents,     │   │ /v1/walmai/wake/status (GET)  │  │
│  │   tools, telemetry    │   └──────────────────────────────┘  │
│  └────────────────────────┘                                      │
└───────────────┬─────────────────────────────────────────────────┘
                │
   ┌────────────┼──────────────┬──────────────────┐
   ▼            ▼              ▼                  ▼
config.py   branding.py    voice.py         services.py
~/.walmai/  name → every   TTS: edge-tts +  tray/orb
config.toml user string     scipy FX; SAPI   supervision,
(atomic      templates       offline fallback;  autostart
 save)       {name}/{Name}/  STT: faster-whisper
            {NAME}           wake: openwakeword
                            (optional extra)
```

## Design rules

1. **Integration over duplication.** WalmAI depends on OpenJarvis via a uv path
   source (`{ path = "../OpenJarvis" }`). The brain (engines, memory, agents,
   tools, telemetry) is *not* copied — only composed. The voice layer follows
   OpenUltron's patterns (edge-tts + metallic FX, tray + orb shell).

2. **One source of truth for the name.** `branding.py` owns every user-facing
   string. Templates use `{name}` / `{Name}` / `{NAME}` placeholders. Nothing
   else hardcodes "WalmAI" — the default is only the *fallback* until the
   first-run setup stores a real name in `~/.walmai/config.toml`.

3. **First-run flow.** `branding.is_setup()` is false until a name is stored.
   Every entry point (CLI, desktop, server) checks this and runs
   `namesetup.run_setup_cli()` or accepts `WALMAI_AI_NAME` from the environment.

4. **Persona injection.** `serve_cmd.py` overwrites
   `oj_config.agent.default_system_prompt` with
   `branding.persona_system_prompt()` so every chat completion carries the
   user-chosen identity — the model *becomes* the name, not just labels itself.

5. **Ports are hints.** Every component auto-picks a free port when the default
   is occupied (WalmAI state lives in `~/.walmai/server.json`, never fights
   OpenJarvis/OpenUltron's `~/.openjarvis/server.pid`).

6. **Local-first.** Default bind is 127.0.0.1. STT runs locally
   (faster-whisper). Cloud engines are opt-in through OpenJarvis config.

## Data flow: a chat turn

1. User types/speaks → HUD/CLI → `POST /v1/chat/completions`.
2. OpenJarvis routes inject memory context, ensure an identity system prompt
   (WalmAI persona already folded into `default_system_prompt`).
3. Engine (llama.cpp → 127.0.0.1:8080 by default) generates the reply.
4. Response streams back; optional `POST /v1/walmai/speak` renders the reply
   as WAV (edge-tts + FX) for voice playback.

## Naming lifecycle

| Stage | Who | What |
|---|---|---|
| First run | `namesetup.run_setup_cli` | asks "Apne AI ka naam kya rakhein?" |
| Store | `config.set_ai_name` | writes `~/.walmai/config.toml`, sets `name_locked` |
| Apply | `branding.apply/ui_strings` | replaces in every string at render time |
| Rename | `walmai name "X"` / tray menu | same path, anytime |

## Mobile

The HUD is a PWA (vite-plugin-pwa): installable from the browser on Android
(iChrome "Install app") and iOS (Safari "Add to Home Screen"). The Vite proxy
keeps the browser same-origin, so no CORS and no absolute API URLs leak into
the app. Native store packaging is a future step (Capacitor/Tauri-mobile wrap
of the same `frontend/`).
