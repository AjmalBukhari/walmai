# Feature Specification: Voice Pipeline (voicestudio + low latency)

**Feature Branch**: `003-voice-pipeline` | **Created**: 2026-12-12 | **Status**: Pending investigation (voicestudio)

## Background
User directive (2026-12-12): integrate **voicestudio** (`test/voicestudio`)
for voice; everything must run at **low latency**. Current WalmAI voice layer:
faster-whisper STT (`/v1/walmai/stt`) + TTS via `/v1/walmai/speak` (WAV),
OpenUltron orb visuals. voicestudio investigation is in progress (explore
agent); this spec is finalized after findings land.

## User Scenarios & Testing

### User Story 1 — Push-to-talk conversation (P1)
User holds/clicks mic → speech → transcript appears in < budget → reply
streams → audio starts playing with minimal delay. Hindi/Urdu/English (Hinglish)
must work as well as English.

**Independent test**: scripted audio fixture → `/v1/walmai/stt` returns exact
transcript within budget; TTS of reply audible within budget.

### User Story 2 — Voice choice (P2)
User picks voice(s) in Settings (language, gender, style per voicestudio
capabilities); TTS honors selection; persists in config.

### User Story 3 — Streaming (P2)
TTS streams first audio chunk before full synthesis; STT uses VAD chunking so
mid-utterance partials can appear (budget-driven, not required for MVP).

### User Story 4 — Wake word (P3)
Optional always-listening wake word (OpenUltron wake layer) hands off to STT.

## Latency Budgets (measure, then tighten)
- STT round-trip (5s utterance): target ≤ 1.5s on dev hardware (int8, VAD).
- TTS time-to-first-audio: target ≤ 0.8s for < 200-char replies.
- Chat first token: engine-bound; UI must not add > 100ms (SSE passthrough).

## Functional Requirements
- FR-1 voicestudio integrated at the seam: WalmAI voice module exposes
  `speak()`/`transcribe()`; engine backend switchable (voicestudio | faster-whisper | edge) without UI churn.
- FR-2 No cloud round-trip for core voice unless user opts in (Constitution I).
- FR-3 Audio formats: capture webm/pcm → server transcribe; synth → stream PCM/WAV chunks to clients.
- FR-4 Models/voices warm: server keeps STT model resident; first request after boot is not a cold-load surprise (health endpoint reports readiness).

## Success Criteria
- SC-1: Budgets above measured and recorded in `specs/003-voice-pipeline/metrics.md`.
- SC-2: Hinglish fixture transcript accurate enough for chat comprehension.
- SC-3: Voice selection persists and changes output audibly.
- SC-4: Both editions use the same voice endpoints.

## Open Questions (resolve during investigation)
- What is voicestudio exactly (TTS studio? voice cloning? ASR?) and its license (sellable?).
- Integration shape: HTTP service, Python import, or subprocess?
- Which engines behind it support Hindi/Urdu?