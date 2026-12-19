"""WalmAI API routes — mounted onto the OpenJarvis FastAPI app.

Endpoints (all under ``/v1/walmai``):

* ``GET  /name``      — current AI name + setup state
* ``POST /name``      — set/rename the AI (the WalmAI flow)
* ``GET  /branding``  — every user-facing string with the name applied
* ``GET/POST /identity`` — centralized AssistantIdentity (name, voice, language, speed, theme)
* ``POST /speak``      — text -> WAV (WalmAI voice, with metallic FX)
* ``POST /stt``        — uploaded audio -> transcript (faster-whisper)
* ``GET/POST /state``  — orb state bridge (voice-loop states)
* ``WS   /ws/tts``     — streaming TTS: chunks as synthesized (Phase 2)
* ``WS   /ws/stt``     — chunked STT: audio in, transcript out (Phase 2)
* ``GET  /info``      — name, version, engines, wake-word state
* ``GET  /wake/status``— wake-word availability + suggested models
* ``GET/POST /conversation/{status,start,stop}`` — server-driven voice loop
* ``GET/POST /voice/{engines,backend}`` — voice engine selection (live)
* ``GET/POST /hotkey`` — global activate combo (validated, persisted)
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid

from fastapi import APIRouter, File, Request, Response, UploadFile, WebSocket
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.websockets import WebSocketDisconnect
from typing import Any

from walmai import __version__, branding, voice

router = APIRouter(prefix="/v1/walmai", tags=["walmai"])


class NameBody(BaseModel):
    name: str = Field(..., max_length=64)


class SpeakBody(BaseModel):
    text: str = Field(..., max_length=5000)
    name_it: bool = False


@router.get("/name")
def get_name() -> JSONResponse:
    return JSONResponse(
        {
            "name": branding.get_name(),
            "is_set": branding.is_setup(),
            "is_default": branding.get_name() == "WalmAI",
        }
    )


@router.post("/name")
def set_name(body: NameBody) -> JSONResponse:
    try:
        stored = branding.set_name(body.name)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse(
        {
            "name": stored,
            "is_set": True,
            "branding": branding.branding_payload(),
        }
    )


@router.get("/branding")
def get_branding() -> JSONResponse:
    return JSONResponse(branding.branding_payload())


@router.get("/voices")
def list_voices(locale: str = "") -> JSONResponse:
    """The REAL TTS voice catalogue (edge-tts), disk-cached for offline runs.

    Optional ``?locale=hi-IN`` prefix filter; empty returns everything.
    """
    voices, source = voice.list_tts_voices()
    if locale:
        prefix = locale.strip().lower()
        voices = [v for v in voices if str(v.get("locale", "")).lower().startswith(prefix)]
    return JSONResponse({"voices": voices, "source": source, "total": len(voices)})


class IdentityBody(BaseModel):
    """Partial AssistantIdentity update — every field optional."""

    name: str | None = Field(default=None, max_length=64)
    voice_id: str | None = Field(default=None, max_length=128)
    language: str | None = Field(default=None, max_length=32)
    speed: float | None = Field(default=None, ge=0.5, le=2.0)
    theme: str | None = Field(default=None, max_length=16)


def _speed_to_rate(speed: float) -> str:
    """Map a 0.5–2.0 speed multiplier to the config rate string ("-6%")."""
    pct = round((speed - 1.0) * 100)
    return f"{pct:+d}%"


def _rate_to_speed(rate: str) -> float:
    """Parse a rate string like "-6%" or "+10%" back to a multiplier."""
    try:
        return max(0.5, min(2.0, 1.0 + float(str(rate).replace("%", "").strip()) / 100.0))
    except (ValueError, TypeError):
        return 1.0


@router.get("/identity")
def get_identity() -> JSONResponse:
    """The centralized AssistantIdentity: name, voice, language, speed, theme."""
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    return JSONResponse(
        {
            "name": branding.get_name(),
            "name_is_default": branding.get_name() == branding.DEFAULT_NAME,
            "is_setup": branding.is_setup(),
            "voice": cfg.voice.tts_voice,
            "language": cfg.voice.language,
            "speed": _rate_to_speed(cfg.voice.rate),
            "theme": cfg.theme,
        }
    )


@router.post("/identity")
def post_identity(body: IdentityBody) -> JSONResponse:
    """Persist whatever slice of the identity the client sends (onboarding, settings)."""
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    changed = False
    if body.name is not None and body.name.strip():
        try:
            cleaned = branding.validate_name(body.name)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        if cleaned != cfg.ai_name:
            cfg.ai_name = cleaned
            cfg.name_locked = True
            changed = True
    if body.voice_id is not None and body.voice_id.strip():
        cfg.voice.tts_voice = body.voice_id.strip()
        changed = True
    if body.language is not None:
        cfg.voice.language = body.language.strip()
        changed = True
    if body.speed is not None:
        cfg.voice.rate = _speed_to_rate(body.speed)
        changed = True
    if body.theme is not None and body.theme in ("dark", "light", "system"):
        cfg.theme = body.theme
        changed = True
    if changed:
        wconfig.save_config(cfg)
    return get_identity()


@router.post("/speak")
def speak(body: SpeakBody) -> Response:
    from walmai import branding as _b
    from walmai import orb_state

    text = _b.tts_line(body.text, name_it=body.name_it)
    orb_state.set_state("speaking")
    try:
        audio, sr = voice.synth(text)
        data = voice.wav_bytes(audio, sr)
    except Exception as exc:  # voice is best-effort; never 500 the chat
        orb_state.set_state("idle")
        return JSONResponse({"error": f"TTS failed: {exc}"}, status_code=503)
    # Utterance synthesized; the client drives 'speaking' visuals from the
    # real playback level (audioEngine), so the bridge state returns to idle.
    orb_state.set_state("idle")
    return Response(content=data, media_type="audio/wav")


@router.get("/state")
def get_state(request: Request) -> JSONResponse:
    """Current voice-loop state (orb bridge): idle/hearing/thinking/speaking.

    Also reports ``engine_connected`` — false while the server runs without a
    reachable engine (disconnected boot), so the orb shows 'disconnected'
    instead of pretending to be idle.
    """
    from walmai import orb_state

    connected = getattr(request.app.state, "engine", None) is not None
    return JSONResponse({"state": orb_state.get_state(), "engine_connected": connected})


class StateBody(BaseModel):
    state: str


@router.post("/state")
def post_state(body: StateBody) -> JSONResponse:
    """Client-announced state (e.g. UI sets 'hearing' while the mic is open)."""
    from walmai import orb_state

    s = (body.state or "").strip().lower()
    if s not in orb_state.VALID:
        return JSONResponse({"error": f"state must be one of {sorted(orb_state.VALID)}"}, status_code=400)
    orb_state.set_state(s)
    return JSONResponse({"state": s, "ok": True})


# ---------------------------------------------------------------------------
# Files — real local file storage for chat attachments (~/.walmai/uploads)
# ---------------------------------------------------------------------------

UPLOAD_MAX_BYTES = 25 * 1024 * 1024
_FID_RE = re.compile(r"^[a-f0-9]{12}$")


def _uploads_dir():
    from walmai.config import state_dir

    d = state_dir() / "uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


@router.post("/upload")
async def upload_file(file: UploadFile = File(...)) -> JSONResponse:
    """Store an uploaded file locally; returns its id + metadata."""
    data = await file.read()
    if not data:
        return JSONResponse({"error": "empty file"}, status_code=400)
    if len(data) > UPLOAD_MAX_BYTES:
        return JSONResponse({"error": "file too large (max 25 MB)"}, status_code=413)
    ext = os.path.splitext(file.filename or "")[1].lower()
    ext = "".join(ch for ch in ext if ch.isalnum())[:10]
    fid = uuid.uuid4().hex[:12]
    disk_name = f"{fid}.{ext}" if ext else fid
    path = _uploads_dir() / disk_name
    try:
        path.write_bytes(data)
    except OSError as exc:
        return JSONResponse({"error": f"write failed: {exc}"}, status_code=500)
    meta = {
        "id": fid,
        "name": os.path.basename(file.filename or f"file{ext}")[:200],
        "mime": file.content_type or "application/octet-stream",
        "size": len(data),
        "created": time.time(),
    }
    try:
        (_uploads_dir() / f"{fid}.json").write_text(json.dumps(meta), encoding="utf-8")
    except OSError:
        pass  # sidecar is best-effort; the file itself is the source of truth
    return JSONResponse(meta)


@router.get("/files")
def list_files() -> JSONResponse:
    """List stored uploads (newest first)."""
    d = _uploads_dir()
    out = []
    try:
        entries = sorted(d.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        entries = []
    for p in entries:
        if p.suffix == ".json" or not p.is_file():
            continue
        fid = p.stem
        if not _FID_RE.match(fid):
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        meta = {
            "id": fid,
            "name": p.name,
            "size": st.st_size,
            "mime": "application/octet-stream",
            "created": st.st_ctime,
        }
        sidecar = d / f"{fid}.json"
        if sidecar.exists():
            try:
                meta.update(json.loads(sidecar.read_text(encoding="utf-8")))
            except Exception:
                pass
        out.append(meta)
    return JSONResponse({"files": out})


def _resolve_upload(fid: str):
    """(path, meta) for a valid file id, or (None, None)."""
    if not _FID_RE.match(fid or ""):
        return None, None
    d = _uploads_dir()
    for p in d.iterdir():
        if p.stem == fid and p.suffix != ".json" and p.is_file():
            return p, d / f"{fid}.json"
    return None, None


@router.get("/files/{fid}")
def get_file(fid: str) -> Response:
    """Serve an uploaded file (inline; browsers download non-media types)."""
    path, sidecar = _resolve_upload(fid)
    if path is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    mime = "application/octet-stream"
    if sidecar is not None and sidecar.exists():
        try:
            mime = str(json.loads(sidecar.read_text(encoding="utf-8")).get("mime", mime))
        except Exception:
            pass
    return FileResponse(path, media_type=mime)


@router.delete("/files/{fid}")
def delete_file(fid: str) -> JSONResponse:
    """Delete an uploaded file + its metadata sidecar."""
    path, sidecar = _resolve_upload(fid)
    if path is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    try:
        path.unlink()
        if sidecar is not None and sidecar.exists():
            sidecar.unlink()
    except OSError as exc:
        return JSONResponse({"error": f"delete failed: {exc}"}, status_code=500)
    return JSONResponse({"ok": True, "id": fid})


@router.get("/info")
def info() -> JSONResponse:
    from walmai import config as wconfig
    from walmai import conversation as conversation_mod
    from walmai import hotkeys as hotkeys_mod
    from walmai import ultron_mount
    from walmai import wake_word as wake_word_mod

    cfg = wconfig.load_config()
    vc = cfg.voice
    hk = hotkeys_mod.status()
    wl = wake_word_mod.status()
    cv = conversation_mod.status()
    return JSONResponse(
        {
            "app": "walmai",
            "name": branding.get_name(),
            "version": __version__,
            "is_setup": branding.is_setup(),
            "wake_word": voice.wake_word_available(),
            "wake_word_models": voice.wake_word_models(),
            "wake_word_listening": bool(wl.get("running")),
            "conversation": {"running": bool(cv.get("running")), "turns": cv.get("turns", 0)},
            "hotkey": {
                "available": hk.get("available"),
                "running": hk.get("running"),
                "combo": cfg.desktop.hotkey or hotkeys_mod.DEFAULT_HOTKEY,
                "error": hk.get("error", ""),
            },
            "tts_voice": vc.tts_voice,
            "tts_backend": voice.tts_backend_name(),
            "stt_backend": voice.stt_backend_name(),
            "ultron_mount": ultron_mount.mount_report(),
        }
    )


@router.post("/stt")
async def stt(file: UploadFile = File(...)) -> JSONResponse:
    """Speech-to-text: upload recorded audio (webm/wav), get the transcript.

    faster-whisper decodes the file directly (PyAV), so browser MediaRecorder
    output works as-is. Local, offline — audio never leaves the machine.
    """
    import os
    import tempfile

    suffix = os.path.splitext(file.filename or "audio.webm")[1] or ".webm"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as fh:
        fh.write(await file.read())
        path = fh.name
    try:
        from fastapi.concurrency import run_in_threadpool

        from walmai import orb_state

        orb_state.set_state("thinking")
        text = await run_in_threadpool(_transcribe_path, path)
        orb_state.set_state("idle")
    except Exception as exc:
        from walmai import orb_state

        orb_state.set_state("idle")
        return JSONResponse({"error": f"STT failed: {exc}"}, status_code=503)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    return JSONResponse({"text": text})


def _transcribe_path(path: str, language: str | None = None) -> str:
    from walmai import voice

    model = voice.get_stt()
    segments, _info = model.transcribe(path, language=language, vad_filter=True)
    return " ".join(seg.text.strip() for seg in segments).strip()


# ---------------------------------------------------------------------------
# WebSocket streaming (spec 003, Phase 2 — low latency)
# ---------------------------------------------------------------------------

MAX_STT_BYTES = 64 * 1024 * 1024  # 64 MB guard against runaway clients


@router.websocket("/ws/tts")
async def ws_tts(ws: WebSocket) -> None:
    """Streaming TTS: JSON in -> binary audio chunks out.

    Protocol (one utterance per connection):
      client -> {"text": "...", "name_it": false}
      server -> {"type":"meta","mime":...,"backend":...}
             -> <binary audio frames as synthesized>
             -> {"type":"done","chunks":N}   or   {"type":"error",...}

    Streaming mode carries no metallic FX (latency first); POST /speak is the
    FX path. Mime tells the client the container: audio/mpeg (Edge) chunks
    concatenate into a playable MP3 stream; audio/wav (VoiceStudio) into a WAV.
    """
    import json as _json

    from walmai import branding as _b
    from walmai import orb_state

    await ws.accept()
    try:
        raw = await ws.receive_text()
        try:
            body = _json.loads(raw)
            if not isinstance(body, dict):
                body = {"text": raw}
        except Exception:
            body = {"text": raw}
        text = _b.tts_line(str(body.get("text") or ""), name_it=bool(body.get("name_it", False)))
        if not text.strip():
            await ws.send_json({"type": "error", "error": "empty text"})
            return
        backend = voice.tts_backend_name()
        orb_state.set_state("speaking")
        try:
            await ws.send_json(
                {"type": "meta", "mime": voice.stream_mime(backend), "backend": backend}
            )
            chunks = 0
            async for data in voice.synth_stream(text):
                await ws.send_bytes(data)
                chunks += 1
            if chunks == 0:
                raise RuntimeError("TTS stream produced no audio")
        finally:
            orb_state.set_state("idle")
        await ws.send_json({"type": "done", "chunks": chunks})
    except WebSocketDisconnect:
        pass
    except Exception as exc:  # noqa: BLE001 — report, never crash the server
        try:
            await ws.send_json({"type": "error", "error": f"TTS failed: {exc}"})
        except Exception:
            pass
    finally:
        try:
            await ws.close()
        except Exception:
            pass


@router.websocket("/ws/stt")
async def ws_stt(ws: WebSocket) -> None:
    """Streaming STT: binary audio chunks in, transcript out.

    Protocol:
      server -> {"type":"ready"}
      client -> <binary audio frames: webm/opus, wav, mp3 — anything PyAV
                 decodes> ... -> {"type":"end"} (optionally {"language":"hi"})
      server -> {"type":"text","text":"..."}

    The whisper model is prewarmed at server start, so per-utterance latency
    is decode+infer only — no model load, no HTTP/temp-file round trip.
    """
    import json as _json
    import os
    import tempfile

    from fastapi.concurrency import run_in_threadpool

    from walmai import orb_state

    await ws.accept()
    await ws.send_json({"type": "ready"})
    buf = bytearray()
    language: str | None = None
    try:
        while True:
            msg = await ws.receive()
            mtype = msg.get("type")
            if mtype == "websocket.disconnect":
                break
            data = msg.get("bytes")
            if data:
                buf.extend(data)
                if len(buf) > MAX_STT_BYTES:
                    await ws.send_json({"type": "error", "error": "audio too large"})
                    break
            txt = msg.get("text")
            if txt:
                try:
                    ctrl = _json.loads(txt)
                except Exception:
                    ctrl = None
                if isinstance(ctrl, dict):
                    if ctrl.get("language"):
                        language = str(ctrl["language"])
                    if str(ctrl.get("type", "end")).lower() in (
                        "end",
                        "flush",
                        "transcribe",
                        "done",
                    ):
                        break
                else:
                    break  # bare text frame = end signal
        if not buf:
            await ws.send_json({"type": "text", "text": ""})
            return
        orb_state.set_state("thinking")
        try:
            head = bytes(buf[:4])
            if head == b"RIFF":
                suffix = ".wav"
            elif head[:3] == b"ID3" or head[:2] in (b"\xff\xfb", b"\xff\xf3"):
                suffix = ".mp3"
            else:
                suffix = ".webm"  # browser MediaRecorder default
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as fh:
                fh.write(bytes(buf))
                path = fh.name
            try:
                text = await run_in_threadpool(_transcribe_path, path, language)
            finally:
                try:
                    os.unlink(path)
                except OSError:
                    pass
        finally:
            orb_state.set_state("idle")
        await ws.send_json({"type": "text", "text": text})
    except WebSocketDisconnect:
        pass
    except Exception as exc:  # noqa: BLE001 — report, never crash the server
        try:
            await ws.send_json({"type": "error", "error": f"STT failed: {exc}"})
        except Exception:
            pass
    finally:
        try:
            await ws.close()
        except Exception:
            pass


@router.get("/wake/status")
def wake_status() -> JSONResponse:
    from walmai import wake_word

    listener = wake_word.status()
    return JSONResponse(
        {
            "available": voice.wake_word_available(),
            "models": voice.wake_word_models(),
            "available_models": listener.get("models", []),
            "listening": bool(listener.get("running")),
            "active_model": listener.get("model", ""),
            "threshold": listener.get("threshold", 0.5),
            "detections": listener.get("detections", 0),
            "last_detection": listener.get("last_detection", 0.0),
            "error": listener.get("error", ""),
            "hint": (
                "pip install walmai[wakeword] for offline wake-word listening"
                if not voice.wake_word_available()
                else "openwakeword ready"
            ),
        }
    )


class WakeStartBody(BaseModel):
    model: str = "alexa"
    threshold: float = 0.5


@router.post("/wake/start")
def wake_start(body: WakeStartBody) -> JSONResponse:
    """Start the offline wake-word listener (openwakeword, local mic)."""
    from walmai import wake_word

    st = wake_word.start(model=body.model, threshold=body.threshold)
    code = 200 if st.get("running") else 503
    return JSONResponse(st, status_code=code)


@router.post("/wake/stop")
def wake_stop() -> JSONResponse:
    from walmai import wake_word

    return JSONResponse(wake_word.stop())


# ---------------------------------------------------------------------------
# Conversation mode — the server-driven, hands-free voice loop (v0.9.0)
# ---------------------------------------------------------------------------


class ConversationStartBody(BaseModel):
    max_minutes: float = Field(default=10.0, ge=0.0, le=1440.0)
    screen: bool | None = Field(
        default=None,
        description="Screen-aware turns (foreground window + cursor + screenshot per turn); None = config default.",
    )


@router.get("/conversation/status")
def conversation_status() -> JSONResponse:
    from walmai import conversation

    return JSONResponse(conversation.status())


@router.post("/conversation/start")
def conversation_start(body: ConversationStartBody) -> JSONResponse:
    """Start the continuous listen → answer → speak loop. 503 when it cannot
    run (already-running is reported honestly in the body, not an error)."""
    from walmai import conversation

    st = conversation.start(max_minutes=body.max_minutes, screen=body.screen)
    return JSONResponse(st, status_code=200 if st.get("running") else 503)


@router.post("/conversation/stop")
def conversation_stop() -> JSONResponse:
    from walmai import conversation

    return JSONResponse(conversation.stop())


class ConversationScreenBody(BaseModel):
    screen: bool


@router.get("/conversation/screen")
def conversation_screen_get() -> JSONResponse:
    """Whether conversation turns carry screen context (foreground + cursor + screenshot)."""
    from walmai import config as wconfig

    return JSONResponse({"screen": bool(wconfig.load_config().desktop.conversation_screen)})


@router.post("/conversation/screen")
def conversation_screen_set(body: ConversationScreenBody) -> JSONResponse:
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    cfg.desktop.conversation_screen = bool(body.screen)
    wconfig.save_config(cfg)
    return JSONResponse({"ok": True, "screen": cfg.desktop.conversation_screen})


# ---------------------------------------------------------------------------
# Language practice + live feed (v0.17.0) — tenmin-grade tutor mode
# ---------------------------------------------------------------------------


class PracticeStartBody(BaseModel):
    language: str = Field(min_length=1, max_length=64)
    level: str = Field(default="beginner", max_length=32)
    topic: str = Field(default="", max_length=200)
    max_minutes: float = Field(default=0.0, ge=0.0, le=1440.0)


@router.get("/practice/status")
def practice_status() -> JSONResponse:
    """Practice-mode state: active flag + tutor context + full loop status."""
    from walmai import conversation

    st = conversation.status()
    return JSONResponse(
        {"active": bool(st.get("practice")), "practice": st.get("practice"), "conversation": st}
    )


@router.post("/practice/start")
def practice_start(body: PracticeStartBody) -> JSONResponse:
    """Start a language-practice session (the conversation loop as tutor)."""
    from walmai import conversation

    try:
        st = conversation.start_practice(
            body.language,
            level=body.level,
            topic=body.topic,
            max_minutes=body.max_minutes,
        )
    except ValueError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=422)
    return JSONResponse(st, status_code=200 if st.get("running") else 503)


@router.post("/practice/stop")
def practice_stop() -> JSONResponse:
    """End practice — an explicit stop the always-listening watchdog respects."""
    from walmai import conversation

    return JSONResponse(conversation.stop_practice())


@router.get("/live/screenshot")
def live_screenshot():
    """The latest screen-aware turn's screenshot for the whiteboard card.

    Serves a FIXED state-dir file (the conversation loop copies each turn's
    capture there) — never an arbitrary client-supplied path.
    """
    from fastapi.responses import FileResponse

    from walmai.config import state_dir

    p = state_dir() / "live-screenshot.png"
    if not p.exists():
        return JSONResponse({"detail": "no live screenshot yet"}, status_code=404)
    return FileResponse(p, media_type="image/png")


# ---------------------------------------------------------------------------
# Honest session cost — real telemetry only, no default rate card
# ---------------------------------------------------------------------------

# Engines that bill money. Everything else (llamacpp, ollama, gemma_cpp,
# apple_fm, ...) runs on the user's own hardware: $0 API, measured energy.
_CLOUD_ENGINES = ("cloud", "openai", "anthropic", "gemini", "openrouter", "litellm", "nim")


def _engine_row(e: Any) -> dict[str, Any]:
    return {
        "engine": e.engine,
        "calls": e.call_count,
        "tokens": e.total_tokens,
        "energy_joules": e.total_energy_joules,
        "throughput_tok_s": round(e.avg_throughput_tok_per_sec, 2),
    }


@router.get("/savings")
def walmai_savings(request: Request) -> JSONResponse:
    """What this session ACTUALLY cost — the honest replacement for the
    default-provider rows in OpenJarvis's /v1/savings.

    OpenJarvis computes hypothetical costs against a hardcoded fixture rate
    card (GPT-5.6 Sol / Claude Fable 5 / Gemini 3.1 Pro). This route reports
    only real data: per-engine call/token counts from the session telemetry,
    measured energy (NVML-backed), $0 API cost for local inference, and the
    actual cloud engines called when the session really used them.
    """
    from openjarvis.core.config import DEFAULT_CONFIG_DIR
    from openjarvis.telemetry.aggregator import TelemetryAggregator

    db_path = DEFAULT_CONFIG_DIR / "telemetry.db"
    if not db_path.exists():
        return JSONResponse(
            {
                "session": {"calls": 0, "tokens": 0, "energy_joules": 0.0},
                "local": {"engines": [], "api_cost_usd": 0.0},
                "cloud": {"engines": [], "calls": 0},
                "models": [],
            }
        )
    session_start = getattr(request.app.state, "session_start", None)
    agg = TelemetryAggregator(db_path)
    try:
        s = agg.summary(since=session_start, current_methodology_only=True)
    finally:
        agg.close()
    local = [e for e in s.per_engine if e.engine not in _CLOUD_ENGINES]
    cloud = [e for e in s.per_engine if e.engine in _CLOUD_ENGINES]
    return JSONResponse(
        {
            "session": {
                "calls": s.total_calls,
                "tokens": s.total_tokens,
                "energy_joules": s.total_energy_joules,
            },
            "local": {
                "engines": [_engine_row(e) for e in local],
                "api_cost_usd": 0.0,  # local inference has no API bill — a fact
            },
            "cloud": {
                "engines": [_engine_row(e) for e in cloud],
                "calls": sum(e.call_count for e in cloud),
            },
            "models": [
                {"model": m.model_id, "calls": m.call_count, "tokens": m.total_tokens}
                for m in s.per_model
            ],
        }
    )


# ---------------------------------------------------------------------------
# Voice engine control — backend selection lives in config, applied live
# ---------------------------------------------------------------------------


class VoiceBackendBody(BaseModel):
    tts_backend: str = ""  # "" = leave unchanged; edge | voicestudio | auto
    stt_backend: str = ""  # "" = leave; faster-whisper | voicestudio
    voicestudio_url: str = ""  # "" = leave; any http(s) URL


_TTS_BACKENDS = ("edge", "voicestudio", "auto")
_STT_BACKENDS = ("faster-whisper", "voicestudio")


@router.get("/voice/devices")
def voice_devices() -> JSONResponse:
    """Honest audio hardware: the input/output devices that actually exist.

    ``has_input=false`` means no microphone — the voice loop will back off
    honestly; the UI surfaces this instead of pretending.
    """
    from walmai import voice

    return JSONResponse(voice.device_report())


@router.get("/voice/engines")
def voice_engines() -> JSONResponse:
    from walmai import voice

    return JSONResponse(
        {
            "tts_backend": voice.tts_backend_name(),
            "stt_backend": voice.stt_backend_name(),
            "voicestudio_url": voice.voicestudio_url(),
            "tts_options": list(_TTS_BACKENDS),
            "stt_options": list(_STT_BACKENDS),
            "voicestudio": voice.voicestudio_status(),
        }
    )


@router.post("/voice/backend")
def voice_backend_set(body: VoiceBackendBody) -> JSONResponse:
    """Persist the voice engine choice (live — voice.py reads config per call,
    no restart). Invalid values are rejected honestly with 400."""
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    if body.tts_backend:
        b = body.tts_backend.strip().lower()
        if b not in _TTS_BACKENDS:
            return JSONResponse(
                {"error": f"unknown tts backend '{body.tts_backend}'", "options": list(_TTS_BACKENDS)},
                status_code=400,
            )
        cfg.voice.tts_backend = b
    if body.stt_backend:
        s = body.stt_backend.strip().lower()
        if s not in _STT_BACKENDS:
            return JSONResponse(
                {"error": f"unknown stt backend '{body.stt_backend}'", "options": list(_STT_BACKENDS)},
                status_code=400,
            )
        cfg.voice.stt_backend = s
    if body.voicestudio_url.strip():
        u = body.voicestudio_url.strip()
        if not u.startswith(("http://", "https://")):
            return JSONResponse({"error": "voicestudio_url must be an http(s) URL"}, status_code=400)
        cfg.voice.voicestudio_url = u.rstrip("/")
    wconfig.save_config(cfg)
    from walmai import voice

    return JSONResponse(
        {
            "ok": True,
            "tts_backend": voice.tts_backend_name(),
            "stt_backend": voice.stt_backend_name(),
            "voicestudio_url": voice.voicestudio_url(),
        }
    )


# ---------------------------------------------------------------------------
# Global hotkey — combo customization (persisted; live in this process)
# ---------------------------------------------------------------------------


class HotkeyBody(BaseModel):
    combo: str = Field(..., max_length=120)


@router.get("/hotkey")
def hotkey_get() -> JSONResponse:
    from walmai import config as wconfig
    from walmai import hotkeys as hotkeys_mod

    cfg_combo = wconfig.load_config().desktop.hotkey
    st = hotkeys_mod.status()
    return JSONResponse(
        {
            "combo": st.get("hotkey") or cfg_combo or hotkeys_mod.DEFAULT_HOTKEY,
            "configured": cfg_combo,
            "default": hotkeys_mod.DEFAULT_HOTKEY,
            "available": st.get("available"),
            "running": st.get("running"),
            "error": st.get("error", ""),
        }
    )


@router.post("/hotkey")
def hotkey_set(body: HotkeyBody) -> JSONResponse:
    """Validate + persist a new global hotkey combo. The desktop app picks the
    new combo up on its next start; a running hook in *this* process restarts
    immediately. Invalid combos are rejected with 400 — never silently."""
    from walmai import config as wconfig
    from walmai import hotkeys as hotkeys_mod

    ok, reason = hotkeys_mod.validate_combo(body.combo)
    if not ok:
        return JSONResponse({"error": reason}, status_code=400)
    combo = body.combo.strip()
    cfg = wconfig.load_config()
    cfg.desktop.hotkey = combo
    wconfig.save_config(cfg)
    st = hotkeys_mod.status()
    restarted = False
    if st.get("running"):
        try:
            hotkeys_mod.set_combo(combo)
            restarted = True
        except Exception:
            restarted = False
    return JSONResponse(
        {"ok": True, "combo": combo, "restarted_live": restarted,
         "note": "the desktop app applies the new combo on its next start"}
    )
