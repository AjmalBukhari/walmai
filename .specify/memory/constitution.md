# WalmAI Constitution

Project: **WalmAI** — a personal AI assistant combining the OpenJarvis brain with the
OpenUltron voice layer, wearing the OpenUltron interface. Two sellable editions:
Desktop app and Mobile APK.

## Core Principles

### I. Local-First, Private-by-Default
Every core capability (chat, voice, memory, name/branding) works with zero cloud
dependency on the user's LAN/PC. Telemetry is OFF by default; analytics code paths
are neutralized in shipped builds. Cloud providers (LLM/TTS) are opt-in per user
choice in Settings, never assumed.

### II. Two Editions, One Contract
Desktop (pywebview/WebView2 + tray + orb) and Mobile (Capacitor APK) consume the
same HTTP contract (`/v1/*`, `/v1/walmai/*`) from the same frontend codebase.
A feature ships only when both editions can reach it, or its edition-specific
gap is documented in the spec. No edition gets a forked API.

### III. Low Latency Is a Feature
Latency budgets are written into specs and measured, not guessed:
chat first token, STT round-trip, TTS first audio. Streaming beats buffering
everywhere (SSE chat, chunked audio, VAD-cut STT). Models stay warm; cold-start
is hidden behind the setup/health flow.

### IV. One Interface Language
The interface IS the OpenUltron interface (zinc/slate neutrals, cyan accent,
Chakra Petch display font, sidebar layout, command palette). The assistant's
name is never hardcoded in UI code — it flows from `/v1/walmai/branding`
(first-run NameSetupGate). No glow-slop, no emoji labels, no gradient text;
Ultron's existing design system is the source of truth.

### V. Spec-Driven Development
Every feature: `specs/NNN-name/spec.md` → `plan.md` → `tasks.md` → code →
review. Templates live in `.specify/templates/`. Contracts (endpoints, events)
get tests in the same commit as the implementation.

### VI. Sellable Means Attributed, Licensed, Signed
Third-party code (OpenJarvis, OpenUltron, unslop, voicestudio, spec-kit) is
tracked in `ATTRIBUTION.md` with license + version at integration time.
Releases are semver-tagged with a CHANGELOG. Android release builds are
signed with a dedicated keystore (never the debug key). Desktop installers
carry the WalmAI name and icon, not upstream branding.

### VII. Integration, Not Duplication
OpenJarvis is consumed as a path dependency (brain: engine, agents, tools,
server factory). OpenUltron contributes the voice layer (orb, mesh, colors)
and interface patterns — ported with attribution, not silently rewritten.
When upstream and WalmAI behavior diverge, WalmAI overrides at the seam
(branding, routes), never by forking whole modules.

## Governance
- Constitution amendments require a spec update in the same change.
- Any principle violation found in review blocks the merge until resolved or
  explicitly amended here.
- All times in specs are budgets to measure; "fast" is not a requirement.

**Version 1.0.0 | Ratified: 2026-12-12**