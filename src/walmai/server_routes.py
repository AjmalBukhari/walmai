"""WalmAI API routes — mounted onto the OpenJarvis FastAPI app.

Endpoints (all under ``/v1/walmai``):

* ``GET  /name``      — current AI name + setup state
* ``POST /name``      — set/rename the AI (the WalmAI flow)
* ``GET  /branding``  — every user-facing string with the name applied
* ``POST /speak``      — text -> WAV (WalmAI voice)
* ``GET  /info``      — name, version, engines, wake-word state
* ``GET  /wake/status``— wake-word availability + suggested models
"""

from __future__ import annotations

from fastapi import APIRouter, File, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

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


def _transcribe_path(path: str) -> str:
    from walmai import voice

    model = voice.get_stt()
    segments, _info = model.transcribe(path, vad_filter=True)
    return " ".join(seg.text.strip() for seg in segments).strip()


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
