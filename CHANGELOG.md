# Changelog

WalmAI follows semantic versioning. One quiet entry per change; see
`.specify/memory/constitution.md` for the rules that govern releases.

## [Unreleased]

### Changed
- **Everything WalmAI-owned now lives inside the project folder.** Release
  artifacts (APK + installer) are written to `<repo>/releases/` instead of
  `~/.walmai/releases/`, and the release keystore moves to
  `<repo>/.walmai/walmai-release.keystore`. Pointing `WALMAI_HOME` at
  `<repo>/.walmai` also redirects runtime state (config, logs, models,
  updates) into the project for dev runs and the installed app.
  `release-key.ps1` now replaces stale `walmai.*` Gradle credentials instead
  of only appending, so a moved key can never leave Gradle signing with a
  dead path. Server-failure and audit-log messages print the real state path.
- **Note:** the pre-consolidation release keystore was lost with the old
  `~/.walmai` folder. APKs signed with the new project key carry a different
  signature: existing Android installs must be uninstalled before the next
  update install.

## [0.17.3] — 2026-12-19

### Added
- **The orb is draggable again.** Drag the top-centre overlay anywhere on
  the desktop and its position is remembered (`orb-pos.json`); a plain click
  still opens the app (4 px threshold separates click from drag), and the
  right-click menu gains "Reset position (top centre)". On every show the
  position is clamped to the virtual screen, so a resolution change can
  never strand the orb off-screen.

## [0.17.2] — 2026-12-19

### Fixed
- **Chat streaming no longer truncates after the first token.** The 0.17.1
  skill-injection middleware returned an extra (empty) `http.request` after
  delivering the request body. Starlette's disconnect listener rejects a second
  `http.request` ("Unexpected message received"), which aborted SSE streams
  after the first role-delta chunk. The middleware now delegates to the
  original `receive()` once the body is delivered, keeping the ASGI receive
  contract intact — token-by-token streaming works with auto-injection on.
  Adds a deterministic receive-contract regression test and an end-to-end
  multi-chunk streaming test (both fail against 0.17.1, pass against 0.17.2).

## [0.17.1] — 2026-12-19

### Added
- **Per-query skill auto-injection** — the safe "always use the skill library"
  path. Every chat request searches the SKILL.md library (a cached index of
  ~5 000 skills, keyword relevance with a precision-first threshold) and
  appends the most relevant skill guidance to the user's message as an
  internal reference. Deliberately no agent loop and no model tool-calling,
  and the streaming response passes through untouched — chat never breaks
  because of it. The index is pre-built in a background thread at boot, so
  requests never pay the scan cost. Toggle: `skills.auto_inject` (default on),
  `skills.auto_inject_max` (3), `skills.auto_inject_max_chars` (6000).
- **Teams confirmed real and wired**: the role-pipeline team feature
  (`automation.run_team` + `/v1/walmai/teams*` routes + the teams UI) runs
  each role through the engine with the earlier outputs in context.

### Changed
- Config `[skills]` gains `auto_inject`, `auto_inject_max` and
  `auto_inject_max_chars`; existing config files keep working (defaults).

## [0.17.0] — 2026-12-19

### Added
- **Live Mode — tenmin-grade real-time voice** (the headline upgrade):
  - **Turbo STT with live captions**: while you speak, the conversation loop
    transcribes PARTIALLY in the background and the new **Live panel** shows
    your words as they land (`/v1/walmai/conversation/status` → `partial`).
    The final pass over the whole recording stays authoritative; a clipped
    ending falls back to the last partial instead of silence.
  - **Turbo TTS (streaming)**: `speak_fast` splits the reply into sentences and
    streams them — the first sentence is audible (~250-450ms) while the rest
    synthesizes, through one seamless output stream. Per-sentence fallback to
    the classic synth chain keeps it robust when the edge engine is offline.
    `interrupt()` now halts the active player. Wake-word activation rides the
    same streaming path (and finally *plays* the reply — the old
    `speak(blocking=False)` path synthesised without playing).
  - **Whiteboard**: the loop publishes cards to `status()["visual"]` —
    vocabulary (practice), pronunciation feedback (practice) and "what JARVIS
    sees" (screen-aware turns). Served from a fixed state-dir file via
    `/v1/walmai/live/screenshot` (never an arbitrary client path).
  - **Language-practice mode** (`/v1/walmai/practice/start|stop|status`): the
    conversation loop becomes a tutor — language-locked STT, tutor-only replies
    in the target language, gentle correction, `VOCAB:` marker lines become
    whiteboard cards (never spoken), and low-confidence words become
    pronunciation-feedback cards. Ending practice is an explicit stop the
    always-listening watchdog respects.
  - **Live panel UI**: a new collapsible panel on the home screen polls the
    conversation status every 600ms and renders live captions, the whiteboard
    card and the practice controls (language / level / topic, start / end).

### Changed
- Conversation `_state` gains `partial`, `visual` and `practice`; `_screen_context`
  now returns `(context_text, screenshot_path)` so the screenshot can feed the
  whiteboard card.
- Conversation turns use `voice.listen_stream` (live partials) and
  `voice.speak_fast` (streaming playback); practice mode overlays tutor
  instructions on the learner's utterance.

### Fixed
- Wake-word activation never played the spoken reply (`speak(blocking=False)`
  synthesised without playback) — now streams via `speak_fast(blocking=True)`.

## [0.16.0] — 2026-12-18

### Added
- **Always-listening voice mode (the default)**: with the mic hot, JARVIS
  hears every utterance and *performs* it — DeskDive/Skydive-style, no wake
  word needed. A new desktop watchdog keeps the server-side conversation
  loop running: it starts at boot, resurrects after failures (a re-plugged
  mic or a returned provider recovers on its own, with exponential backoff),
  and stops the moment the setting is turned off. A deliberate stop (stop
  phrase / tray / API) is always respected — never resurrected. Toggle:
  `desktop.always_listening` (default on) or the tray's **Always listening**
  item.
- **Voice turns now ride the full agent pipeline**: each spoken turn is
  posted to the server's own `/v1/chat/completions` (the exact route the UI
  uses) — the agent's tools EXECUTE, so spoken commands perform (open apps,
  control the system, search…) instead of returning raw text. A rolling
  session history gives follow-ups and spoken confirmations ("yes do it")
  their context. Wake-word activation upgraded to the same pipeline. Without
  an attached server the loop honestly falls back to the text-only bridge.
- **Tray voice toggles steer the server** (where the engine lives) instead
  of running dead-in-the-water loops in the shell process; failures raise a
  tray notification instead of failing silently.

### Changed
- **The overlay orb is fixed at the TOP CENTRE of the screen**: no more
  dragging or saved position — it always lives at the same place and
  re-centres itself on every show (resolution changes snap it back).
- **Whisper never sees pure silence**: an always-hot mic would otherwise
  feed room tone to the model, which hallucinates words into junk
  "commands"; silent captures now return empty before transcription (also
  saves CPU).

### Fixed
- **Honest mic failure**: when the loop stops after repeated microphone
  errors the orb shows the *error* state (it clears by itself once the
  watchdog gets the loop running again) instead of pretending to idle.

### Tests
- pytest +26 (orb top-centre geometry, watchdog decisions, ask_engine
  pipeline + history + honest errors, loop integration with context,
  silence skip, wake-word activation); suite 305.

## [0.15.0] — 2026-12-17

### Added
- **Windows desktop .exe + installer** (`packaging/`): a PyInstaller **onedir**
  bundle (Python runtime + OpenJarvis brain + voice/vision engines + the
  built React UI — no Node/Vite needed) wrapped by an Inno Setup installer.
  One command builds it: `scripts/build-desktop-exe.ps1` →
  `~\.walmai\releases\WalmAI-Setup-<ver>.exe` (or a portable .zip when Inno
  Setup is absent). Install on any Windows 10/11 PC (WebView2 runtime
  required; the installer warns if missing). User data in `~\.walmai` is
  untouched by install/uninstall.
- **Production UI serving**: the API server serves the built `frontend/dist`
  itself (`serve_cmd.mount_frontend`, mounted last so every API route wins) —
  the frozen build has no dev-server dependency, and window + API share one
  origin so the frontend's same-origin base just works.
- **Frozen-mode dispatch** (`frozen_main.py`): `WalmAI.exe` = desktop shell,
  `--walmai-serve` = API server, `--walmai-mcp` = stdio MCP server. Models
  (whisper STT, wake-word, vision) are not bundled — they download on first
  use.
- **Frozen-aware supervision**: server/desktop/autostart commands point at
  the installed exe (a frozen interpreter cannot run `-m`); MCP host
  registration emits `WalmAI.exe --walmai-mcp`; the tray omits the two
  CLI-only helpers in installed builds (Settings covers both).

### Fixed
- **Updater in installed builds**: the code-swap update makes no sense for a
  compiled bundle — apply now honestly reports "download the new installer"
  (stage `installer-only`) instead of writing source files into the install
  directory, while the version check keeps running.
- **Post-update dependency sync**: `uv sync` after an update now runs with
  `--all-extras --all-groups` — a bare `uv sync` pruned the wakeword/dev
  extras and the `native` group (openjarvis-rust, the native memory
  extension), silently breaking features after every update.

### Tests
- pytest +20 (desktop-exe packaging, frozen updater guard, frozen commands,
  uv-sync surface); suite 278.

## [0.14.2] — 2026-12-17

### Fixed
- **`Start WalmAI.cmd` no longer dies when the saved provider is offline**:
  a boot with an unreachable engine used to `sys.exit(1)` — the app never
  opened, so Settings (the place to fix the provider) was unreachable too.
  The server now boots **DISCONNECTED**: it keeps serving, the orb shows
  `disconnected` (`GET /v1/walmai/state` gained `engine_connected`), chat
  answers an actionable 503 instead of a bare 500, and a background
  **watchdog re-checks the saved provider every 20s and hot-applies it the
  moment it returns** — no restart, no silent substitute.
- Verified live: with the provider down the app opens and recovers on its
  own; with it up, chat round-trips in ~1.3s.

### Tests
- pytest +3 (disconnected-guard 503, watchdog hot-apply step,
  `engine_connected` state route); suite 233.

## [0.14.1] — 2026-12-17

### Added
- **Model field is now an auto-fetch dropdown** (Settings → Models & Keys):
  `GET /v1/walmai/inference/models` reports whatever the RUNNING engine
  serves (deduped/sorted) plus the active model; the dropdown defaults to
  the saved model when the provider really serves it, else the active
  model, else the first. When the picked provider is not the running
  engine the panel asks THAT provider directly (test route). Out-of-list
  values stay selectable as "(current)"; empty lists disable the field
  with an honest hint. Re-fetches after save/apply/clear.
- **Providers behind TLS-enforcing nginx now work**: the server's own
  http→https redirect is followed strictly (same host+path only) before
  the engine is built, and the canonical URL is what gets stored — the
  engine client does not follow redirects, so this was a silent failure.

### Changed
- **The orb was redesigned everywhere** ("reactor core"): gauge tick ring,
  dashed orbit, twin tilted ellipse orbits, scanning iris arc, two
  counter-rotating satellites, twinkling sparks and a white-hot breathing
  core. The frontend `AIOrb` is now **pure SVG** (no WebGL, no canvas):
  transparent by construction, one rAF loop writing CSS custom properties
  for state-driven rotation, CSS keyframes only for the two fixed-cycle
  loops, and a static frame under `prefers-reduced-motion`. The desktop's
  native mini overlay renders the same design language in PIL.
- **Settings → Speech → "Wake word & hotkey" moved to Settings → Identity**
  (identity-level attention controls), with its own status polling on the
  Identity tab.
- `three` / `@react-three/fiber` removed — nothing imports them any more.

### Fixed
- **Mini overlay black background gone**: Windows tkinter only removes
  EXACT key-colour pixels, and the old renderer left ~40% of every frame
  as near-black non-key haze (a black box around the orb). Frames are now
  composited over the key colour through a smooth luminance ramp — faint
  background dissolves into see-through, glow edges stay soft. Verified on
  the live desktop (screen capture) and locked by `tests/test_orb_widget.py`.

### Tests
- pytest 230 (+4 orb-widget contract tests), vitest 124 (+SVG-orb and
  wake-word-move suites), smoke sweep 60/60.

## [0.14.0] — 2026-12-17

### Added
- **Settings → Models & Keys is now ONE generic provider flow**: pick a
  provider (cloud: OpenAI / Anthropic / Gemini / OpenRouter / Atlas Cloud;
  local: every registered engine) → only that provider's URL / API key /
  model fields appear → **Test connection** (real server-side network
  check) → **Save & apply**.
- **Live provider switching — no restart**: `POST /inference/provider`
  rebuilds the engine from the saved config (shared
  `engine_resolve.build_engine` — the same builder serve uses at startup)
  and hot-swaps it into the running app (`app.state.engine` is read per
  request; telemetry bus/monitors, managed agent, automation bridge and
  the MCP/CLI engine cache are all re-pointed). An unreachable provider is
  reported honestly (`applied: false` + reason) and the live engine is left
  untouched — OpenJarvis `get_engine` health-checks over real HTTP and
  never substitutes for an explicit choice.
- `GET /inference/provider` reports `active` — the engine/model the running
  server uses right now; the panel shows an "Active now" status row.
- Atlas Cloud is a first-class provider option (key managed in the panel,
  env-mirrored like the other cloud providers).

### Changed
- Models & Keys page consolidated: the dead per-provider "API Keys" rows
  (no-ops outside Tauri) are removed — keys are managed per provider in the
  panel; Connection / Local models / Tools / Model Defaults moved under a
  collapsed **Advanced settings** section.
- `serve_cmd` engine resolution refactored onto `engine_resolve.build_engine`
  (single source of truth for startup + hot apply).

### Verified
- Live: explicit llamacpp choice POSTed → `applied: true`, engine
  hot-swapped in-process, chat completion through the swapped engine
  returned "HOTSWAP-OK" — zero restarts. pytest 223 (+4), vitest 119 (+1),
  smoke 59/59.

## [0.13.1] — 2026-12-17

### Fixed
- **Cost Comparison panel now shows real data only.** The right-panel
  "Cost Comparison" in a new conversation displayed OpenJarvis's hardcoded
  fixture rate card (GPT-5.6 Sol / Claude Fable 5 / Gemini 3.1 Pro) with
  invented costs — nothing the user ever called. Replaced with
  `GET /v1/walmai/savings`: per-engine call/token counts from this session's
  real telemetry, measured energy (kJ), $0 API cost for local inference,
  and cloud rows only when the session actually called cloud engines.
  Fixture providers can never leak in (pytest asserts it).
- **Config persistence gap**: `desktop.orb_click_through` and
  `desktop.conversation_screen` were missing from load/save/default
  document — settings silently reverted on every save. Now persisted.

## [0.13.0] — 2026-12-17

### Added
- **MCP stdio server (`walmai mcp`)**: 13 tools for coding agents (OpenCode,
  Claude Code, Cursor, Codex) over newline-delimited JSON-RPC — `ask`
  (JARVIS brain: persona + activated skills + LIVE system context per
  request), `system_vitals`, `volume_get`/`volume_set`, `screenshot`,
  `foreground_window`, `window_action`, `power_action`, `mouse_position`,
  `skills_list`, `skills_set_active`, `audit_tail`, `session_status`.
  `walmai mcp --print-config` prints ready host snippets (OpenCode,
  Claude Code/Cursor, Codex). Destructive `power_action("shutdown")`
  requires `confirm: true` — the MCP port of DeskDive's `Confirm` gate.
- **`walmai doctor --json`**: structured health checks — every row carries
  a status (`ok`/`warn`/`fail`/`info`) and a one-line fix hint
  (DeskDive-style machine-readable diagnostics).
- **`walmai bench`**: real latency benchmarks — screen capture, volume
  round-trip, foreground window, mouse position, engine generate (one warm
  call + measured p50/p95/min/max). `--json` for machines, rich table for
  humans; DeskDive's native-Rust reference numbers printed for honesty.
- **Screen-aware conversation turns**: `walmai conversation start --screen`
  (or Settings → Conversation mode → "Screen-aware turns", or
  `desktop.conversation_screen` config, or `POST /conversation/start
  {"screen": true}`) appends the foreground window, cursor position and a
  fresh screenshot path to every turn's query — DeskDive's voice+screen
  live session in text form, no vision model required. New routes
  `GET/POST /v1/walmai/conversation/screen`.
- **Physical takeover pause**: during conversation, a real mouse click or
  keypress while the AI is thinking or speaking pauses it — the answer is
  ready but stays unsaid and the loop returns to listening (DeskDive's
  physical-takeover port, pynput listeners).
- **Voice barge-in**: the user's voice during TTS playback interrupts the
  playback (`voice.interrupt()` + `record_until_silence(on_speech=…)` hooks).
- **Double-Escape kill switch**: Escape twice within 600 ms hides the orb
  and stops a running conversation session (DeskDive's double-Escape Stop).
- **Orb click-through**: right-click-menu + tray toggle — mouse clicks pass
  through the orb to the desktop (`WS_EX_TRANSPARENT`, persisted in
  `desktop.orb_click_through`, applied from the first frame). DeskDive HUD
  exclusion port.
- **About page**: MCP server hint with the `walmai mcp --print-config`
  command.

### Fixed
- **One source of truth for engine resolution**: CLI chat, `walmai bench`,
  `walmai doctor` and MCP `ask` now apply WalmAI's inference choices
  (custom llama.cpp host, provider, model) before engine discovery. The
  CLI path used to fall back to a default engine that might not exist
  (NIM 404) while the API server talked to the user's own server.
- **EngineBridge message shape**: dict messages are normalized to
  OpenJarvis `Message` objects before `engine.generate` — engines call
  `messages_to_dicts`, which reads `m.role.value` and crashed on raw dicts
  (latent bug in every direct bridge call: conversation turns, workflows,
  teams, MCP `ask`, bench).

## [0.12.0] — 2026-12-15

### Added
- **Models & Keys (merged)**: Settings loses the separate Connection and
  Inference categories — everything inference-related now lives under one
  "Models & Keys" page: a professional provider dropdown (OpenAI, Anthropic,
  Google Gemini, OpenRouter + every local engine), per-provider fields
  (API key / server URL / model), a real **Test connection** button
  (`POST /v1/walmai/inference/test` — server-side network check that lists
  the provider's models and measures latency), connection status rows, model
  defaults, the Ollama model list, cloud key status and tool keys.
- **Colour schemes (Appearance)**: seven accent schemes (Cyan, Ember,
  Violet, Emerald, Amber, Rose, Blue) override every accent CSS custom
  property on `<html>`, and the overlay orb follows 1:1 via the new
  `GET/POST /v1/walmai/orb-color` endpoint → `desktop.orb_color` → a
  config watcher thread re-renders the orb in the new colour live.
- **Memory tuning persists**: `POST /v1/memory/config` (OpenJarvis) writes
  `[memory]` default_backend / context_top_k / context_min_score /
  context_max_tokens and `[agent].context_from_memory` through tomlkit and
  updates the live config — memory settings now survive restarts.
- **Real GPU temperature**: telemetry serves the actual GPU temperature via
  NVML (pynvml) when an NVIDIA GPU is present; CPU temperature appears only
  when WMI permits it (honest hiding otherwise).
- **Native memory extension made reproducible**: `openjarvis-rust` moved
  into a documented `native` dependency group so `uv sync` never strips it.

### Changed
- **Cost Comparison is now server truth**: the System panel renders the
  backend's `savings.per_provider` figures (single source of truth, real
  provider rates from `openjarvis.server.savings`) instead of recomputing
  with frontend-hardcoded prices; the frontend `CLOUD_PRICING` table is
  deleted.
- **Leaderboard removed completely**: OptInModal, analytics, supabase
  client, savings upload and the Share Your Savings toggle are gone — no
  name/email/usage ever leaves the device. Local usage accounting (Session
  stats) remains, powered by `/v1/savings`.
- **Orb transparency fixed**: near-black frame pixels are mapped to the
  exact `-transparentcolor` key (#010203), so the overlay no longer shows
  a black box on Windows regardless of tkinter alpha support.
- **Activity log persists**: log entries are stored in localStorage (capped
  at 500) and survive restarts.
- **Updates section is honest**: the desktop app never phones home — the
  page explains manual release updates and only shows the auto-update
  controls on Tauri builds where they actually work. Current version is
  injected from package.json (`__APP_VERSION__`).
- **About links are real**: OpenJarvis (github.com/open-jarvis/OpenJarvis +
  its docs site) and OpenUltron (github.com/codeWithNitish01/OpenUltron).
- **Identity test text is English** (was Hinglish); Workflow vs Knowledge
  explained on the Workflows and Data Sources pages.
- Provider base URLs entered in Settings reach the engine at startup
  (mirrored into `config.engine.*_host`, `/v1` normalised) so custom
  endpoints actually serve.

### Verified
- pytest 198 passed (walmai) · OpenJarvis server/memory/telemetry 1088
  passed · vitest 118 passed · tsc clean · vite build clean.

## [0.11.0] — 2026-12-14

### Added
- **Hardware-truth endpoints**: `GET /v1/walmai/voice/devices` (real
  sounddevice enumeration — input/output devices, channels, default input)
  and `GET /v1/walmai/vision/cameras` (honest scan of camera indices 0-3,
  a frame is actually read to confirm each device). Settings → Speech now
  shows live hardware chips (mic / speakers / camera): a degraded machine
  says so instead of pretending.
- **Home no-mic honesty**: when no audio input device exists, the home
  screen states "no microphone detected — voice input unavailable (speech
  output works)" right under the mic button.
- **Services log rotation**: `desktop-services.log` rotates to `.log.old`
  at 20 MB (single generation) instead of growing unbounded (it had reached
  53 MB).
- **Smoke suite**: +2 checks (voice/devices, vision/cameras) — 51 total.
- **Tests**: `tests/test_hardware_report.py` (+6) — route shape, wiring
  with fakes, and the never-raise guarantee of the device report.

### Changed
- Chat verified live end-to-end against the local model server (real
  completion round trip); TTS "Test voice" path confirmed real
  (`POST /v1/walmai/speak` → WAV blob → playback).

## [0.10.0] — 2026-12-14

### Changed
- **Home is the command centre**: the voice assistant merged into home — the
  mic button starts/stops the server-driven conversation loop, and voice turns
  plus typed chat share one left-side Transcript panel (show/hide) with a
  chat-box input. The System panel sits at the bottom of the left column
  (show/hide). A top strip shows the AI name centred (stylised W.A.L.M.A.I
  until the user renames it) with a live date/time on the right.
- **Vision merged into home**: a mini camera screen tops the left column;
  clicking it expands the live detection stream into a large centred overlay
  (Esc / backdrop click closes) that glows while the AI speaks.
- **Navigation simplified**: Voice Assistant and Teams items removed from the
  desktop rail and mobile nav; `/voice` and `/ultron` redirect to home, `/teams`
  redirects to Agents — agents remain the single home for multi-role work.
- **Skills page is display-only**: every skill shows as BUILT-IN · ACTIVE with
  one note — the assistant selects the right skill per request automatically.
  The installed / library / library-folders tabs are gone from the UI.
- **No window drag anywhere**: click-and-hold no longer moves the frameless
  window from the header or any content area; minimise / maximise / close keep
  working through the custom chrome.
- **Mobile orb overlay** now shows the AI's name under the orb (same as the
  desktop widget) and opens home on tap.

### Fixed
- **Orb label follows renames live**: the desktop overlay polls the backed-up
  name (1 Hz) so renaming the AI from any process updates the orb instantly.
- **openwakeword properly installed** (wakeword extra restored after a sync):
  `available_models()` now lists the six built-in wake words for real.
- **pynput is now a base dependency**: the global activate hotkey
  (desktop shortcut keys) is live out of the box instead of degrading to
  "unavailable"; the three listener tests run for real again.

## [0.9.0] — 2026-12-14

### Added
- **Conversation mode — server-driven voice loop**: new `walmai/conversation.py`.
  `POST /v1/walmai/conversation/start` spins a background turn loop: the server
  listens (`voice.listen_once`), answers through the engine bridge and speaks —
  turn after turn, no client needed. Saying "goodbye", "bye", "stop conversation",
  "end chat", "bas karo" … ends it (anchored regex, optional AI-name prefix).
  Honest error backoff: 5 consecutive microphone failures self-stops the loop and
  reports the real PortAudio error. `GET /conversation/status` exposes running,
  turns, error, stopped_reason and a 50-turn ring buffer; `POST
  /conversation/stop` is idempotent. CLI: `walmai conversation start|stop|status`.
- **Voice engine control — live switching**: `GET/POST /v1/walmai/voice/backend`
  picks TTS (`edge` | `voicestudio` | `auto`) and STT (`faster-whisper` |
  `voicestudio`) engines; changes take effect on the next call with no restart
  (voice.py reads config per call). `GET /v1/walmai/voice/engines` reports both
  backends, the VoiceStudio URL, and a live reachability probe (TTS/ASR active).
  CLI: `walmai voice-backend [edge|voicestudio|auto] --stt <engine>`. Invalid
  engine names are rejected with a real 400.
- **Customizable activate hotkey**: the global hotkey combo is now configurable
  (`GET/POST /v1/walmai/hotkey`, CLI `walmai hotkey [--combo "<ctrl>+<alt>+f12"]`,
  persisted in `[desktop] hotkey`). Combo validation accepts pynput syntax,
  rejects garbage with an honest 400. The desktop tray applies the new combo on
  restart; the API process re-arms its listener live when running.
- **Settings → Speech control center**: TTS/STT engine selects, VoiceStudio
  reachability chip + URL save + "Test voice" round trip, conversation-mode
  start/stop with live turn transcript, wake-word start/stop with model select,
  and hotkey combo editor — all backed by the new routes, polling status every
  2.5 s while the tab is open.
- **Smoke suite extended**: `scripts/smoke-endpoints.ps1` adds conversation
  status/start/stop round-trip, engines GET/POST echo, invalid-backend 400,
  hotkey get/set/invalid checks (49 checks total, all passing live).

### Fixed
- **Window chrome — drag & caption buttons actually work now**: the Win32
  bridge converted the HWND with `int(IntPtr)`, which raises TypeError on
  pythonnet — every native window call (drag, edge-resize, minimize,
  maximize) was silently swallowed by the `except Exception: pass` guards.
  `_hwnd` now converts via `ToInt64()`, verified against the live OS:
  maximize 484x321 → 1920x1080 → restore, minimize showState=2 (6/6 checks).
  Maximize/restore is driven by `IsZoomed` (real window state, not pywebview
  bookkeeping) and the caption icon re-syncs from the OS on focus/resize.
- **Drag no longer hijacks content**: holding and dragging anywhere moved the
  whole window (the home backdrop was wired as a drag surface). Window
  movement now lives only in the top bar (the title-bar strip); content areas
  select/scroll normally.
- **Orb overlay thread crash**: `tk.Tk()` was created on the main thread but
  `mainloop()` ran on the orb thread — "Calling Tcl from different apartment"
  killed the orb on every start. The whole Tk tree is now built on the orb
  thread and cross-thread calls (`set_label`/`show`/`stop`) are marshalled
  through a queue pumped by the Tk thread.

### Notes
- **Branding display cleanup**: every user-visible "OpenJarvis"/"OpenUltron"
  string is gone — Settings → About now reads "WalmAI is built on open-source
  components", the doctor CLI row is "Feature-parity routes". Internal
  identifiers (localStorage keys, HTTP header names, upstream URLs) stay: they
  are functional, not display. The default identity remains WalmAI until the
  user renames it.
- New tests: `tests/test_conversation.py` (stop-phrase regex, error backoff,
  ring buffer, idempotent stop — all with a fake mic/engine, no audio hardware),
  `tests/test_voice_control_routes.py` (routes 400/200 shapes), extended
  `tests/test_hotkeys.py` (validate_combo / set_combo), `tests/test_desktop_window.py`
  (IntPtr HWND conversion + silent-degradation contract). Test totals: pytest 192
  passed, vitest 128 passed (26 files), `tsc -b` + vite build green.
- Fixed a latent bug found by the new tests: `hotkeys.set_combo` referenced
  `_last_callback` without a `global` declaration (UnboundLocalError).
- Conversation mode is turn-based by design: the mic listens between replies,
  never during, so there is no echo/self-trigger loop. On machines without an
  audio input device the loop starts, hits the real PortAudio error five times
  and self-stops honestly — visible in status, never faked.

## [0.8.0] — 2026-12-14

### Added
- **Voice — VoiceStudio low-latency backend, live**: WalmAI can now run its
  voice pipeline on a [VoiceStudio](https://voicestudio.app) backend
  (`walmai voice-backend voicestudio --stt faster-whisper`) instead of the
  built-in edge engines. The backend runs as a separate process behind an HTTP
  boundary (AGPL-safe: no code linkage), TTS/STT backends are read live per
  call — no restart needed to switch. Verified end-to-end through the WalmAI
  API: `POST /v1/walmai/speak` → 366 KB WAV in ~5.9 s cold (kittentts, CUDA),
  `WS /v1/walmai/ws/tts` streams audio chunks (first chunk ~3.7 s), and the
  TTS→STT round trip transcribes correctly ("while my smoke test speech.").
- **Wake word — offline activation**: new `walmai/wake_word.py` on
  openwakeword (ONNX, CPU): `walmai wake-word start|stop|status` CLI, tray
  toggle ("Wake-word listening"), and `/v1/walmai/wake/{status,start,stop}`
  routes. Detection pipeline: wake word → orb hearing → record until silence →
  transcribe → engine bridge → speak, with 3 s debounce. Unknown models get an
  honest 503; missing microphone surfaces as a real PortAudio error in status —
  never faked. Built-in models filtered so feature models (embedding /
  melspectrogram / silero VAD) never masquerade as wake words.
- **Hotkeys — global desktop activation**: new `walmai/hotkeys.py`
  (pynput low-level keyboard hook). Default **Ctrl+Alt+W** raises the WalmAI
  window from anywhere, even when minimised. Key matching folds every VK
  variant (left/right/generic modifiers, synthetic `<87>`-style keys) into one
  canonical identity, so real and injected presses match the same combo.
  End-to-end verified: minimise → hotkey → window restored. `/v1/walmai/info`
  now reports hotkey + wake-listener state.
- **Mobile overlay**: floating orb overlay (`MobileOrbOverlay`) on every
  mobile route except home — follows the real orb state machine, tap opens the
  Voice page. The desktop overlay (native orb widget) is unchanged and now
  shares the quit path with hotkeys/wake-word cleanup.
- **30 community skill repositories bundled**: `scripts/bundle-skills.py`
  extracts 1,862 SKILL.md packages (204.6 MB, 25,069 files) into
  `walmai/skills-library/` under 5 categories, with additive provenance
  frontmatter (category/source/license) and a full `ATTRIBUTION.md` ledger.
  The bundled root is merged into skill discovery on every start, so all
  packaged skills appear in the Skills page → Library tab and can be activated
  as persona injections. Licenses recorded per repo (MIT/Apache majority;
  OpenMontage AGPL-3.0 kept process-separated as content/methodology only;
  anthropic document skills noted proprietary; karpathy skills flagged
  no-license → reference use).
- **Endpoint smoke suite**: `scripts/smoke-endpoints.ps1` — 38 checks over
  every WalmAI-owned HTTP surface (read sweep, identity/settings round trips,
  voice pipeline, skills/workflows/schedules/teams lifecycles, browser
  search+fetch, honest-hardware vision). Full run: **38 passed, 0 failed**.

### Notes
- Self-application of the bundled skills shaped this release: minimal careful
  code (karpathy-style), terse honest error surfaces, and GSD-style shipping
  discipline (every claim in this changelog was measured, not assumed).
- Test totals: pytest 132 passed, vitest 128 passed (26 files), `tsc -b` +
  vite build green.
- Wake-word live-mic detection could not be exercised on this machine (no
  audio input devices); the listener degrades honestly and the API surfaces
  the real error.

## [0.7.0] — 2026-12-13

### Added
- **Browser — WalmAI's own browser (Obscura engine)**: web search and page
  browsing now run through [Obscura](https://github.com/h4ckf0r0day/obscura)
  (Apache-2.0 Rust headless engine, real V8 + rendering) on the WalmAI
  server — never through an external browser, on desktop or mobile. New
  `/v1/walmai/browser/*` backend (`browser.py` + `browser_routes.py`):
  on-demand engine download (~73 MB, SHA-256 verified against the release
  checksums when available), Bing web search via engine-side JS extraction
  with redirect-URL unwrapping, page fetch as engine-rendered
  markdown/text/HTML, and engine screenshots. New **Browser page** (`/browser`)
  with address bar (URL-or-search), back/forward history, search results
  list, markdown reading view, raw-source toggle and screenshot button;
  nav entries on the desktop rail and mobile bar.
- **No external browser, ever**: external links inside chat messages now
  open in the in-app Browser page (`MarkdownLink` + `in-app-browser.ts`),
  on every platform.
- Browser page fetching allows private/LAN addresses (user-driven browsing
  of local servers is a first-class home-assistant use); the engine's own
  SSRF guard still applies to everything else.

### Notes
- The Obscura engine binary is downloaded once, on demand, into
  `~/.walmai/tools/obscura/` — no silent network access at startup.
- Mobile uses the same server-side engine: the APK stays a thin client, so
  one engine install serves desktop + phone.

## [0.6.0] — 2026-12-13

### Added
- **Vision — real-time object detection**: new `/v1/walmai/vision/*` backend
  (`vision.py` + `vision_routes.py`) running NanoDet-m-plus (416×416, COCO 80
  classes, Apache-2.0 weights, ~3.8 MB) on ONNX Runtime CPU — measured ~15 ms
  per frame on desktop hardware. Camera capture thread, MJPEG live stream,
  normalized detection boxes, honest errors (no camera / busy / model missing)
  and on-demand model download with progress. New **Vision page** (`/vision`)
  in the nav (desktop rail + mobile bar): live view with detection overlay,
  FPS / inference-time stats, camera picker, confidence threshold, start/stop.
- Vision dependencies declared in `pyproject.toml`
  (`opencv-python-headless`, `onnxruntime`).
- **Android: full permission set** — camera, location (fine/coarse), contacts,
  phone state, media (granular on API 33+ / legacy storage below),
  notifications, vibration, wake lock, Bluetooth headsets, Wi-Fi state;
  `MainActivity` now requests every dangerous permission at runtime so the
  phone grants real access (denials degrade gracefully — the app stays usable).

### Changed
- **Name defaults audit**: no Jarvis/Ultron/Friday/Alexa-style names are
  pre-set or suggested anywhere until the user picks one — suggestion lists
  (first-run CLI + onboarding) are now neutral, the chat input placeholder and
  voice wake-word/stop-word matching follow the user's chosen name, and all
  user-facing setup instructions say WalmAI.
- Until the user sets a name, **WalmAI** is the only identity shown everywhere.

## [0.5.0] — 2026-12-13

### Added
- **Custom window chrome (desktop)**: the pywebview window runs frameless on
  Windows with WalmAI-styled minimize / maximize-restore / close controls
  (`WindowControls.tsx` + `windowControls.ts` bridge), native title-bar drag
  (WM_NCLBUTTONDOWN + HTCAPTION) from the header and home backdrop, and real
  edge-resize via a Win32 hit test (`_WindowApi` in `desktop.py`).
- **Orb-only home**: the `/` route is now the pure voice-first screen — orb
  (click opens the console), mic on/off, live mic visualizer; no top bar, nav
  rail or quick actions on home.
- **Settings master-detail redesign**: category rail on the left (tabs on
  mobile) — Identity, Appearance, Connection, Inference, System access,
  Models & keys, Memory, Speech, Data, About.
- **Provider / model preference**: Settings → Inference → Provider & model
  (`GET/POST /v1/walmai/inference/provider`, engine list from the live
  OpenJarvis registry). The chosen provider is authoritative — the server
  never silently substitutes another engine, and a user-chosen model is kept
  (with an honest warning) instead of being swapped out.
- **Rust memory extension built** (`openjarvis_rust` via the GNU toolchain):
  fixes the Memory backend 503 — store / search / stats verified live.

### Changed
- Default identity shows **WalmAI** everywhere until the user picks a name;
  the stored test name was reset so first-run branding is clean.
- All remaining UI strings English (command trigger placeholder, name
  validation errors).

## [0.4.0] — 2026-12-13

### Added
- **Automation workflows**: user-creatable sequential pipelines (ai / tool /
  wait / system / condition steps) with JSON stores under
  `~/.walmai/automation/`, run history in `runs.jsonl`, and a full
  Workflows page (editor, run-with-context, step-by-step results).
- **Teams**: role-pipeline teams — every role runs through the real engine
  and sees all earlier roles' outputs (drafter → reviewer → polisher).
- **Schedules**: real OpenJarvis TaskScheduler-backed recurring/interval/once
  prompts with pause / resume / cancel / run-now and per-task run logs.
- **Skills hub**: installed OpenJarvis TOML manifests (create, run through the
  real ToolExecutor, delete) plus a scanned **skill library** — 4,692+
  SKILL.md packages (walmai-models + caveman) auto-seeded and searchable.
  Activated skills are injected into the persona system prompt.
- **System access (opt-in, audited)**: master switch in Settings; real
  mouse move/click/scroll, keyboard typing via Win32 SendInput, real screen
  capture; every action appended to `~/.walmai/system-audit.jsonl`.
- **Custom llama.cpp endpoint**: host + API key fields in Settings, mirrored
  into the engine config, honest "restart required" banner.
- **External skill sources flowed in permanently**: caveman and rtk cloned
  and imported; walmai-models skills discovered natively by the SkillManager.
- New nav group (Workflows / Teams / Skills), English everywhere in the UI.

### Changed
- All frontend display strings converted to English (Onboarding, Files,
  Conversations, Identity, Ultron voice-detection regex kept functional).
- Backend CLI and serve messages fully English.

## [0.3.0] — 2026-12-13

### Added
- **WalmAI command-center shell** (master prompt phase 2): collapsible nav
  rail + top bar (identity chip, orb state, health, approvals, theme cycle)
  + mobile bottom nav with safe-area insets. New routes: `/` Home, `/chat`,
  `/conversations`, `/models`, `/knowledge`, `/files`, `/activity` (legacy
  paths keep working as aliases).
- **AI Orb** (`components/orb/AIOrb.tsx`): real Three.js/R3F particle-sphere
  with 7 states (idle/listening/thinking/speaking/error/connecting/disconnected),
  audio-reactive via Web Audio AnalyserNodes; 2D-canvas + reduced-motion
  fallbacks.
- **AudioVisualizer**: real FFT speech-band bars (mic/playback/both) — no fake
  waveforms anywhere in the app.
- **audioEngine** (`lib/audioEngine.ts`): shared Web Audio plumbing; the mic
  button now feeds live levels into the orb + visualizers.
- **Orb state machine** (`lib/orbState.ts`): server voice-loop state + mic +
  playback + health resolve into one orb state.
- **AssistantIdentity** end-to-end: server-authoritative
  name/voice/language/speed/theme (`GET/POST /v1/walmai/identity`), optimistic
  identity store with localStorage cache, Settings → Identity panel (rename,
  voice picker, speed, theme, re-run onboarding), and the immersive 4-screen
  onboarding flow (Welcome → Name → Personalize → Initialize) replacing the
  old name gate.
- **Conversations page**: search title+content, inline rename, pin, delete
  with confirm, export JSON/Markdown.
- **Files**: real local upload store — backend `/v1/walmai/upload` +
  `/v1/walmai/files` CRUD (25 MB cap, sanitized extensions, sidecar metadata,
  `~/.walmai/uploads`), drag & drop, open/download/delete in the Files page.
- **Voice catalogue**: `/v1/walmai/voices` serves the real edge-tts voice
  list (315 voices), disk-cached for offline use.
- **Streaming voice** (phase 2): WebSocket `/v1/walmai/ws/tts` (chunks as
  synthesized) and `/v1/walmai/ws/stt` (prewarmed whisper); the speech-bridge
  adapter exposes WalmAI inside OpenUltron's `/v1/speech/*` contracts.
- **Android back button** (`@capacitor/app`): walks in-app history, minimises
  at the root — never kills the process.
- Tests: 67 backend + 121 frontend green.

### Changed
- **WalmAI visual identity** (master prompt phase 1): design tokens retuned
  to the WalmAI palette (dark-cyan HUD), Inter + Space Grotesk + IBM Plex
  Mono bundled offline, dark default theme, syntax-highlight theme retuned;
  legacy voice-HUD/dashboard colours remapped onto the same palette.
- Voice page branding: header reads W·A·L·M·A·I; assistant-facing strings
  flow from the identity name (`aiName()`).
- `/speak` resets the orb bridge state after synthesising — the client drives
  "speaking" visuals from the real playback level instead.
- Removed orphaned legacy screens (fake-telemetry dashboard, external-download
  get-started page, unused desktop panels, old sidebar) so the shipped bundle
  contains no dead or fake functionality.

## [0.2.0] — 2026-12-12

### Added
- **Interface edition swap**: the shipped UI is now the OpenUltron-style
  frontend (`frontend/`: React 19 + Vite + Tailwind 4 + shadcn, zinc/slate +
  cyan, Chakra Petch, sidebar + command palette). The unslop-designed
  prototype (`app/`) is retired to reference-only.
- **Feature parity mount** (`ultron_mount.py`): OpenUltron's extended routes
  (managed-agents, templates, approvals, connectors, research, digests,
  upload, analytics, traces, speech, ultron_brain) mount onto the WalmAI
  server via runtime sys.path integration — all guarded, graceful degradation.
  `/v1/walmai/info` reports the mount report; `walmai doctor` shows status.
- **Voice backends** (spec 003): switchable TTS (`edge` | `voicestudio` |
  `auto`) and STT (`faster-whisper` | `voicestudio`) with fallback chains,
  env overrides, `walmai voice-backend` CLI. VoiceStudio integrated strictly
  as an external HTTP service (AGPL boundary — ATTRIBUTION.md).
- **Orb state bridge** (spec 004): `orb_state.py` file bridge; the desktop
  orb reacts to the voice loop (hearing/thinking/speaking); new
  `/v1/walmai/state` GET/POST for client-announced states.
- **Mobile edition APK** rebuilt from the new interface
  (`frontend/android`, Capacitor 9, debug 6.4 MB).
- **Release signing** (spec 006): `scripts/release-key.ps1` generates the
  release keystore OUTSIDE the repo (`~/.walmai/walmai-release.keystore`,
  creds via Gradle user properties — never committed); `scripts/build-release.ps1`
  runs the whole signed pipeline (vite → cap sync → assembleRelease →
  apksigner verify → `~/.walmai/releases/walmai-<ver>.apk`). First signed
  APK: 2.81 MB (R8-minified), versionName 0.2.0 / versionCode 200,
  certificate `CN=WalmAI Release` verified.
- Spec-driven development scaffolding: constitution + specs 001–006,
  ATTRIBUTION.md licence ledger (OpenJarvis/OpenUltron Apache-2.0,
  VoiceStudio AGPL-3.0 + CC-BY-NC weights flagged for the sale decision).
- Tests: +12 (voice backend routing, orb state bridge) — 32 total green.

### Changed
- **CORS scoped, not wildcard** (spec 006 / Constitution VI): origins are now
  exactly the WalmAI clients (Vite dev servers, Capacitor WebView origins,
  loopback) via OpenJarvis `create_app(cors_origins=...)`; the duplicate
  wildcard middleware is gone. Live-verified: `evil.com` and `null` origins
  rejected, `https://localhost` + `http://127.0.0.1:5173` allowed.
  `OPENJARVIS_CORS_ORIGINS` still overrides for exotic setups.
- Mobile APK versionName/versionCode auto-sync from `pyproject.toml`
  (single source of truth; versionCode = major*10000 + minor*100 + patch).
- `services.py` serves the UI from `frontend/` (vite dev in dev mode).
- Frontend rebrand pass: assistant-name strings flow from branding
  (`aiName()`), About section is WalmAI's own, analytics stay neutralized.
- README / mobile README / ARCHITECTURE rewritten for the two-edition reality.

## [0.1.0] — 2026-12-11

### Added
- First release line: OpenJarvis brain (path dependency) + WalmAI voice layer
  (edge-tts + metallic FX, faster-whisper STT, wake-word extra).
- First-run name setup: the AI's name replaces "WalmAI" everywhere
  (title, TTS, persona, orb label, tray, CLI).
- Desktop shell: pywebview native window + tray + Ultron orb overlay.
- API: `/v1/walmai/{name,branding,speak,stt,info,wake/status}`, auto-port,
  LAN expose (`walmai lan on`), CORS for the mobile WebView origin.
- CLI: chat, voice, serve, start/stop/status/restart, gui, doctor, say,
  listen, lan, name, version.