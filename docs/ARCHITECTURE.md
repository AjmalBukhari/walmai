# WalmAI Architecture

WalmAI is an independent local-first AI assistant with two client surfaces
(desktop and mobile) and one local API contract.

## Runtime

```text
UI (desktop window / mobile webview / browser dev)
  -> WalmAI FastAPI server
     -> /v1/chat/completions (OpenAI-compatible chat)
     -> /v1/models
     -> /v1/walmai/* (name, branding, voice, state, system, updates, etc.)
  -> Engine resolver -> configured OpenAI-compatible inference endpoint
  -> Voice (STT/TTS), automation, vision, browser, system services
```

## Design Rules

1. **WalmAI-owned core.** The server, branding, config, and engine wiring are native to WalmAI.
2. **One name source of truth.** `branding.py` owns user-facing identity strings and persona.
3. **One API contract.** Desktop and mobile use the same backend routes.
4. **Local-first.** Default host is `127.0.0.1`; remote/LAN exposure is explicit.
5. **Graceful degradation.** If an inference engine is unavailable, server starts in disconnected mode and can recover when provider becomes reachable.

## Key Flows

### Name setup
1. First run asks for AI name.
2. Name is saved in `~/.walmai/config.toml`.
3. UI/voice/persona/tray/orb read the same branding payload.

### Chat
1. UI sends chat request to `/v1/chat/completions`.
2. Server ensures WalmAI persona/system prompt.
3. Native engine forwards to configured OpenAI-compatible endpoint.
4. Response streams back as SSE.

### Voice
1. Mic audio -> STT (`faster-whisper` or configured backend).
2. Text -> chat.
3. Reply -> TTS (Edge TTS / configured backend + local FX).
4. Orb/UI state follows listening/thinking/speaking.
