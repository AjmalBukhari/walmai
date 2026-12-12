# Feature Specification: Mobile APK Edition

**Feature Branch**: `005-mobile-edition` | **Created**: 2026-12-12 | **Status**: Planned

## User Scenarios & Testing

### User Story 1 — APK installs and connects (P1)
User sideloads `walmai-mobile.apk` → opens → Connect screen → enters PC
address (or discovers it) → chats/voices with the assistant running on the PC.

### User Story 2 — Smooth on mobile (P1)
UI is usable one-handed: sidebar collapses, input docked, mic prominent;
theme follows system; no desktop-only dead ends (Tauri invoke guards degrade).

### User Story 3 — Voice on device (P2)
Mic permission flow works in WebView; recorded audio posts to `/v1/walmai/stt`;
reply audio plays with low latency over LAN/WiFi.

### User Story 4 — Release signing (P2)
Release APK signed with a dedicated keystore (never debug key shipped);
versionName from project version; Play-ready AAB path documented.

## Functional Requirements
- FR-1 Capacitor webDir = `frontend/dist` (Ultron interface), not legacy app/.
- FR-2 Server base URL configurable at runtime (Connect screen), persisted; default attempts LAN discovery (mDNS/UDP broadcast) later.
- FR-3 Cleartext LAN allowed only for user-configured base (AndroidManifest usesCleartextTraffic + network security config scoping in release).
- FR-4 RECORD_AUDIO permission requested in-flow, graceful denial UI.
- FR-5 Same `/v1` contract as desktop (Constitution II).

## Success Criteria
- SC-1: Debug APK installs on Android 10+ device, connects, chats.
- SC-2: Voice round-trip on device over WiFi within 003 budgets + network.
- SC-3: Signed release APK builds reproducibly via documented command.