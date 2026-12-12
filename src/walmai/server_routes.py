"""WalmAI API routes — mounted onto the OpenJarvis FastAPI app.

Endpoints (all under ``/v1/walmai``):

* ``GET  /name``      — current AI name + setup state
* ``POST /name``      — set/rename the AI (the WalmAI flow)
* ``GET  /branding``  — every user-facing string with the name applied
* ``POST /speak``      — text -> WAV (WalmAI voice, with metallic FX)
* ``POST /stt``        — uploaded audio -> transcript (faster-whisper)
* ``GET/POST /state``  — orb state bridge (voice-loop states)
* ``WS   /ws/tts``     — streaming TTS: chunks as synthesized (Phase 2)
* ``WS   /ws/stt``     — chunked STT: audio in, transcript out (Phase 2)
* ``GET  /info``      — name, version, engines, wake-word state
* ``GET  /wake/status``— wake-word availability + suggested models
"""

from __future__ import annotations

from fastapi import APIRouter, File, Response, UploadFile, WebSocket
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.websockets import WebSocketDisconnect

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
    return Response(content=data, media_type="audio/wav")


@router.get("/state")
def get_state() -> JSONResponse:
    """Current voice-loop state (orb bridge): idle/hearing/thinking/speaking."""
    from walmai import orb_state

    return JSONResponse({"state": orb_state.get_state()})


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


@router.get("/info")
def info() -> JSONResponse:
    from walmai import config as wconfig
    from walmai import ultron_mount

    vc = wconfig.load_config().voice
    return JSONResponse(
        {
            "app": "walmai",
            "name": branding.get_name(),
            "version": __version__,
            "is_setup": branding.is_setup(),
            "wake_word": voice.wake_word_available(),
            "wake_word_models": voice.wake_word_models(),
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
    return JSONResponse(
        {
            "available": voice.wake_word_available(),
            "models": voice.wake_word_models(),
            "hint": (
                "pip install walmai[wakeword] for offline wake-word listening"
                if not voice.wake_word_available()
                else "openwakeword ready"
            ),
        }
    )
