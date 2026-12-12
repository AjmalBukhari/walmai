# Changelog

WalmAI follows semantic versioning. One quiet entry per change; see
`.specify/memory/constitution.md` for the rules that govern releases.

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