# Feature Specification: Desktop Edition

**Feature Branch**: `004-desktop-edition` | **Created**: 2026-12-12 | **Status**: Planned

## User Scenarios & Testing

### User Story 1 — Native window, no browser (P1)
`walmai gui` (or tray start) opens a native desktop window (pywebview/WebView2)
showing the Ultron-interface UI; tray icon with name; close-to-tray; single
instance per machine.

### User Story 2 — Orb companion (P1)
Ultron's churning-web orb widget sits beside/over the window, reacting to
assistant state (idle/hearing/thinking/speaking) — state bridge app→server→orb.

### User Story 3 — Autostart & services (P2)
Optional autostart (registry Run key); `walmai start/stop/status/restart`
manage the API server; services auto-pick free ports and never touch 8000/8001.

### User Story 4 — Sellable install (P2)
Installer or portable build carrying WalmAI name/icon/version (Constitution VI).
Approach decision in plan.md (PyInstaller onefile vs Inno Setup vs both).

## Functional Requirements
- FR-1 Window title = branding name; tray tooltip = branding name.
- FR-2 Orb states driven by server events (SSE/poll), not timers alone.
- FR-3 Desktop never requires Node at runtime for shipped builds (frontend prebuilt; dev mode may use vite).
- FR-4 Exit cleans up child services or leaves them documented as supervised.

## Success Criteria
- SC-1: Fresh machine: install → first-run name gate → chat works, no console.
- SC-2: Orb visibly changes state during a voice conversation.
- SC-3: `walmai doctor` reports green for a healthy install.