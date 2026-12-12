# Feature Specification: Release Hardening & Sellability

**Feature Branch**: `006-release-hardening` | **Created**: 2026-12-12 | **Status**: Backlog

## User Scenarios & Testing

### User Story 1 — Trustworthy repo (P1)
LICENSE (WalmAI's own), ATTRIBUTION.md ledger (OpenJarvis, OpenUltron,
unslop, voicestudio, spec-kit + licenses/versions), CHANGELOG.md, semver tags.

### User Story 2 — Safe defaults (P1)
CORS allow-all is a DEV convenience only: release builds scope origins or use
token auth for LAN exposure; `walmai lan on` prints security warning; API key
auth option for the server.

### User Story 3 — Quality gate (P2)
`walmai doctor` + CI-style local gate: pytest, tsc, vite build, APK build,
orb-state bridge test, STT route test (monkeypatched transcriber).

### User Story 4 — Feature parity backlog (P2)
Mount OpenUltron routers (savings, agents, data-sources, logs, memory) into
WalmAI server so Ultron pages are functional, not empty. Decision recorded in
plan.md (mount vs reimplement vs hide pages).

## Functional Requirements
- FR-1 Version single source (`walmai.__version__`) → CLI, APK versionName, installer, branding payload.
- FR-2 No upstream brand strings in shipped WalmAI surfaces (window title, tray, APK label, icons).
- FR-3 Docs: README (both editions), mobile/README, docs/ARCHITECTURE.md refreshed (no stale PWA refs).

## Success Criteria
- SC-1: Clean-clone → documented commands → both editions run.
- SC-2: Attribution ledger complete for every third-party code path.
- SC-3: Security defaults sane for a sold product (no wildcard CORS in release).