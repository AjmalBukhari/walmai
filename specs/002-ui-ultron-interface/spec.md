# Feature Specification: Ultron-Style Interface Edition

**Feature Branch**: `002-ui-ultron-interface` | **Created**: 2026-12-12 | **Status**: In progress

## Background
Decision (user, 2026-12-12): WalmAI combines OpenJarvis + OpenUltron
logic/features/settings, but the **interface is only like OpenUltron**. The
OpenUltron frontend (React 19 + Vite + Tailwind 4 + shadcn, zinc/slate +
cyan, Chakra Petch) is adopted as the WalmAI UI, lives at `walmai/frontend/`.
The earlier unslop-designed `walmai/app/` becomes legacy (kept for reference,
not shipped).

## User Scenarios & Testing

### User Story 1 — Chat like Ultron (P1)
Open the desktop app or mobile APK → Ultron sidebar layout → chat with the
assistant; streaming replies, markdown, tool-call cards, mic input.

**Independent test**: UI loads from WalmAI server; chat round-trip works with
the OpenJarvis engine; name from NameSetupGate appears in title/wordmark.

### User Story 2 — First-run name gate (P1)
NameSetupGate blocks until `/v1/walmai/name` is set; suggestions chips;
Enter submits; on success the document title + wordmark use the name.

### User Story 3 — Settings & models (P2)
SettingsPage reads/writes server settings (engine, model, theme, API URL/key);
model list from `/v1/models`.

### User Story 4 — Ultron pages (P2)
Dashboard/Agents/DataSources/Logs/UltronPage(orb) render against WalmAI
server. Pages whose routers are not mounted show a graceful empty state —
tracked in 006 backlog (mount OpenUltron routers).

## Functional Requirements
- FR-1 `services.py` FRONTEND points at `frontend/`; vite dev proxy target = WalmAI API port.
- FR-2 No hardcoded assistant name in UI code: everything via `lib/walmai.ts` (branding fetch).
- FR-3 Analytics (posthog/Supabase) neutralized in WalmAI build (Constitution I).
- FR-4 Mobile edition reaches the API via configurable base URL (ConnectScreen equivalent); desktop uses same-origin.
- FR-5 Theme: respect Ultron light/dark tokens; default follows system.

## Success Criteria
- SC-1: `tsc -b && vite build` clean in `frontend/`.
- SC-2: Desktop window shows Ultron-layout UI chatting with WalmAI persona.
- SC-3: APK packages `frontend/dist` and connects to PC.
- SC-4: Zero telemetry requests observed in network log during a session.

## Out of Scope
Voice engine quality (003), installers/signing (004/005/006), OpenUltron
router mounting (006 backlog).