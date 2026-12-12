# WalmAI Architecture

**Formula:** OpenJarvis brain + OpenUltron voice/interface features, one name
setup flow, two sellable editions (Desktop app, Mobile APK), low-latency voice.

```
┌─────────────────────────────────────────────────────────────────┐
│  User surfaces                                                  │
│  • CLI (walmai chat/voice/serve/doctor/lan/voice-backend)        │
│  • Desktop edition: native window (pywebview/WebView2) + tray      │
│    + Ultron orb overlay (churning mesh, state-reactive)            │
│  • Mobile edition: Capacitor APK (same frontend codebase)          │
│  Interface = OpenUltron-style UI (frontend/: React 19 + Vite +     │
│  Tailwind 4 + shadcn; zinc/slate + cyan; Chakra Petch)             │
└───────────────┬─────────────────────────────────────────────────────┘
                │ HTTP (/v1/*) — same contract for both editions
                ▼
┌─────────────────────────────────────────────────────────────────┐
│  WalmAI API server  (serve_cmd.py → uvicorn, auto-port)          │
│                                                                  │
│  ┌────────────────────────┐  ┌─────────────────────────────────┐ │
│  │ OpenJarvis create_app │  │ walmai router /v1/walmai/*      │ │
│  │ (brain, path dep)     │  │ name, branding, speak, stt,      │ │
│  │ chat, models, memory, │  │ info, wake/status, state (orb)    │ │
│  │ agents, tools, telemetry│ └─────────────────────────────────┘ │
│  └────────────────────────┘  ┌─────────────────────────────────┐ │
│                             │ ultron_mount (feature parity)    │ │
│                             │ managed-agents, templates,        │ │
│                             │ approvals, connectors, research,  │ │
│                             │ savings, speech, traces — all      │ │
│                             │ optional, guarded, sys.path import │ │
│                             └─────────────────────────────────┘ │
└───────────────┬─────────────────────────────────────────────────────┘
                │
   ┌────────────┼──────────────┬──────────────────┬────────────────┐
   ▼            ▼              ▼                  ▼                ▼
config.py   branding.py    voice.py           services.py      orb_state.py
~/.walmai/  name → every   TTS: edge-tts |   tray/orb/auto-   file bridge:
config.toml user string     voicestudio |     start, port       server → orb
(atomic      templates       SAPI fallback;    supervision       (thinking/
save)        {name}/{Name}/  STT: faster-     (never kills       speaking/
            {NAME}           whisper | voice   8000/8001)        hearing)
                            studio; wake-word
                            (openwakeword extra)
```

## Design rules (constitution: `.specify/memory/constitution.md`)

1. **Integration over duplication.** OpenJarvis = uv path dependency (brain:
   engines, memory, agents, tools, telemetry). OpenUltron = runtime `sys.path`
   integration for its *extended* routes (its distribution name collides with
   OpenJarvis, so pip cannot install both; `ultron_mount.py` imports its
   routers as a library, every group guarded). No code copied.

2. **One source of truth for the name.** `branding.py` owns every user-facing
   string; the UI pulls it from `/v1/walmai/branding` (`lib/walmai.ts`,
   NameSetupGate). Nothing in the shipped UI hardcodes the assistant name.

3. **Two editions, one contract.** Desktop (pywebview) and Mobile (Capacitor
   APK) consume the same `/v1` + `/v1/walmai/*` API from the same `frontend/`
   codebase. Mobile reaches the PC via a user-set base URL (Connect screen).

4. **VoiceStudio stays behind a boundary.** AGPL-3.0 app code + CC-BY-NC
   default weights: WalmAI calls it strictly as an external HTTP service
   (`voice.tts_backend/stt_backend`, default edge/faster-whisper). Never
   imported, never bundled. Sellable-weight decisions tracked in spec 003.

5. **Low latency is a feature.** Streaming chat (SSE), STT in threadpool
   (never blocks the loop), warm models, VoiceStudio WS streaming planned
   (spec 003 Phase 2). Budgets are measured, recorded in specs.

6. **Local-first.** Default bind 127.0.0.1; `walmai lan on` exposes to the
   phone with a printed security note. Analytics neutralized in the shipped
   frontend build. Cloud engines are opt-in via OpenJarvis config.

7. **Ports are hints.** Auto-pick free ports; WalmAI state lives in
   `~/.walmai/server.json` and never fights OpenJarvis/OpenUltron's
   `~/.openjarvis/server.pid`. Ports 8000/8001 on a dev box may belong to
   other apps — WalmAI adapts, never kills.

## Data flow: a chat turn

1. User types/speaks → UI (Ultron-style sidebar chat) → `POST /v1/chat/completions` (SSE).
2. OpenJarvis routes inject memory/tools; WalmAI persona is folded into
   `default_system_prompt` at server start, so every reply carries the name.
3. Engine (llama.cpp / Ollama / vLLM / cloud per OpenJarvis config) generates.
4. Voice loop: mic audio → `POST /v1/walmai/stt` (faster-whisper, threadpool)
   → transcript → chat → `POST /v1/walmai/speak` → WAV playback.
   Orb state follows via `orb_state.json` (thinking → speaking → idle).

## Naming lifecycle

| Stage | Who | What |
|---|---|---|
| First run | NameSetupGate (UI) / `namesetup.run_setup_cli` | asks for the AI's name |
| Store | `branding.set_name` → `config` | `~/.walmai/config.toml`, `name_locked` |
| Apply | branding payload → UI title/wordmark, TTS, persona, orb label, tray | every surface |
| Rename | `walmai name "X"` / Settings | same path, anytime |

## Editions & packaging

- **Desktop**: `pythonw -m walmai.desktop` → pywebview native window + tray +
  orb; autostart via registry Run key; services supervised by `services.py`
  (vite dev server in dev; prebuilt `frontend/dist` for shipped builds).
- **Mobile**: Capacitor 9 packages `frontend/dist` (`frontend/android`);
  debug APK today, signed release keystore before sale (spec 005/006).
- The retired unslop-designed prototype lives in `app/` (reference only).