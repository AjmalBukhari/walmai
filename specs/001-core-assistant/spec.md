# Feature Specification: WalmAI Core Assistant

**Feature Branch**: `001-core-assistant` | **Created**: 2026-12-12 | **Status**: Implemented (v0.1.0), contract frozen

## User Scenarios & Testing

### User Story 1 — First-run name setup (P1)
On first start the AI has no name. A full-screen gate asks the user to name it
(e.g. "Jarivs"). From then on that name replaces the default everywhere:
tab title, sidebar wordmark, TTS greetings, chat persona system prompt,
orb label, CLI strings, tray tooltip.

**Independent test**: fresh `~/.walmai` → UI shows NameSetupGate → set name →
`GET /v1/walmai/name` returns `is_set: true`; `GET /v1/walmai/branding`
carries the name; chat replies address the user accordingly.

### User Story 2 — Chat with persona (P1)
User chats in the UI; replies stream from the local engine (OpenJarvis brain:
engine selection, tools, agents) under a system prompt that embeds the AI name.

**Independent test**: `POST /v1/chat/completions` (SSE) → non-empty streamed
completion; persona prompt contains the configured name.

### User Story 3 — Voice loop (P1)
User speaks → audio captured in UI → `POST /v1/walmai/stt` (multipart) →
transcript → chat → reply → `POST /v1/walmai/speak` → WAV/PCM playback.
TTS→STT round-trip must return the spoken text (verified in CI smoke).

### User Story 4 — CLI control (P2)
`walmai chat|voice|serve|start|stop|status|restart|gui|doctor|say|listen|lan|name|version`
— every UI capability reachable headless.

### User Story 5 — Wake word (P3)
Optional wake word triggers listening (OpenUltron wake layer).

## Functional Requirements
- FR-1 Name is server-side state (`~/.walmai/config.toml`); UI never stores its own copy.
- FR-2 Branding payload (`/v1/walmai/branding`) is the single source for every user-facing name string.
- FR-3 STT route must not block the event loop (threadpool).
- FR-4 Server auto-picks a free port; state in `~/.walmai/server.json`; never kills other apps' ports (8000/8001 belong to OpenUltron/user).

## Success Criteria
- SC-1: 20+ pytest contract tests green.
- SC-2: tsc --noEmit clean; vite build succeeds.
- SC-3: TTS→STT round-trip transcript matches spoken text on dev machine.
- SC-4: Name change propagates to title/TTS/persona without app restart of the UI.

## Out of Scope (this spec)
Voice engine choice/quality (→ 003), packaging/installers (→ 004/005),
OpenUltron feature routers (savings/agents/data-sources — tracked in 006 backlog).