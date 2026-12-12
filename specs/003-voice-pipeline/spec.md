# Feature Specification: Voice Pipeline (voicestudio + low latency)

**Feature Branch**: `003-voice-pipeline` | **Created**: 2026-12-12 | **Status**: Phase 1 implemented (2026-12-12)

## Background
User directive (2026-12-12): integrate **voicestudio** for voice; everything must
run at **low latency**. Investigation findings (explore agent, 2026-12-12):

- VoiceStudio = FastAPI service on `127.0.0.1:3900`, ~40 routers, OpenAI-compatible
  surface (`/v1/audio/speech`, `/v1/audio/transcriptions`) + WS streaming
  (`/ws/tts` PCM16@24k chunks, `/v1/audio/transcriptions/stream` partial→final).
- Engine matrix on this machine: TTS omnivoice (600+ langs, **licence-gated**),
  kittentts (available, English-only), ASR pytorch-whisper + sherpa-onnx
  (available; default whisper-large-v3-turbo **too heavy for 12GB VRAM** → 504s).
- **Licence layers**: app code AGPL-3.0; default OmniVoice weights CC-BY-NC
  (non-commercial — blocks selling); some per-model options are permissive
  (dots.tts SOAR Apache-2.0, whisper.cpp MIT). WalmAI integrates VoiceStudio
  strictly as an **external process behind HTTP** (no code import) — the
  AGPL-safe boundary (ATTRIBUTION.md). Commercial sale additionally requires
  permissive weights or a vendor commercial licence — user decision, flagged.

## Decision (Phase 1 — implemented)
WalmAI voice.py gained switchable backends (config `[voice]`, env overrides,
live-read):
- `tts_backend`: `edge` (default; online neural, hi-IN/ur-PK/en — best Hinglish)
  | `voicestudio` (local service → edge → SAPI fallback chain) | `auto`.
- `stt_backend`: `faster-whisper` (default; local, cached, multilingual)
  | `voicestudio` (→ faster-whisper fallback).
- CLI: `walmai voice-backend <tts> --stt <stt>`; `walmai doctor` probes
  VoiceStudio `/engines` and reports active engines.
- `/v1/walmai/info` exposes both backends. 8 routing tests (28 total green).

Measured (dev box, RTX 3060 12GB): VoiceStudio TTS (kittentts, cold model)
4.9s / 279KB wav via WalmAI `/v1/walmai/speak`; warm expected <1s (their
docstring claims <100ms TTFA on warm models via WS streaming — Phase 2).
VoiceStudio ASR default model 504s at 300s on this GPU (VRAM contention) —
WalmAI default STT stays faster-whisper-base (verified exact round-trip).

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
- ~~What is voicestudio exactly?~~ → Full voice studio (TTS/ASR/dubbing/cloning); answered above.
- ~~Integration shape?~~ → External HTTP service (Phase 1 done); WS streaming = Phase 2.
- ~~Hindi/Urdu?~~ → Hindi: edge-tts hi-IN (online) or omnivoice 600+ langs (licence). Urdu: edge-tts ur-PK (online); omnivoice (licence); MMS-TTS urd weights NOT cached.
- **SELL DECISION (user)**: VoiceStudio omnivoice weights CC-BY-NC cannot ship in a sold product. Options: (a) vendor commercial licence, (b) permissive weights only (dots.tts/whisper-class), (c) edge-tts online voices (Microsoft terms — commercial use review needed), (d) keep WalmAI default = edge and treat VoiceStudio as optional pro feature.
- **Phase 2 (low latency)**: WS streaming TTS (`/ws/tts` PCM chunks → UI playback) + WS streaming ASR (partial→final) behind `stt_backend=voicestudio-stream`; pre-warm models at server start; VoiceStudio ASR model downshift (smaller weights or CPU) to fix VRAM 504s.