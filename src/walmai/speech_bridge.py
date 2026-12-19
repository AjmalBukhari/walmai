"""WalmAI speech bridge.

Provides the /v1/speech/* backend contract used by the WalmAI UI:
* ``POST /v1/speech/synthesize`` -> TTS audio
* ``POST /v1/speech/transcribe`` -> STT transcript
* ``GET  /v1/speech/health`` -> backend health

The adapter is wired in ``serve_cmd.py`` by setting app.state.speech_backend and
app.state.tts_backend to a WalmSpeechBackend instance.
"""

from __future__ import annotations

import io
import os
import tempfile
import time
from types import SimpleNamespace

_last_error: str = ""


def _record_error(exc: BaseException) -> None:
    global _last_error
    _last_error = f"{type(exc).__name__}: {exc}"


class WalmSpeechBackend:
    """Adapter: WalmAI voice pipeline for the UI speech contract."""

    backend_id = "walmai"

    # -- TTS -----------------------------------------------------------------

    def synthesize(
        self,
        text: str,
        voice_id: str = "",
        speed: float = 1.0,
        output_format: str = "wav",
    ) -> SimpleNamespace:
        """text -> WAV bytes via WalmAI's TTS chain (edge | voicestudio | SAPI)."""
        from walmai import voice

        vid = (voice_id or "").strip()
        kwargs: dict = {}
        rate = _speed_to_rate(speed)
        if rate is not None:
            kwargs["rate"] = rate
        try:
            audio, sr = voice.synth(text, voice=vid or None, **kwargs)
            data = voice.wav_bytes(audio, sr, subtype="PCM_16")
        except Exception as exc:  # noqa: BLE001 — contract: record, re-raise
            _record_error(exc)
            raise
        return SimpleNamespace(audio=data, voice_id=vid, sample_rate=sr)

    # -- STT -------------------------------------------------------------------

    def transcribe(
        self,
        audio_bytes: bytes,
        format: str = "wav",  # noqa: A002 — speech contract keyword
        language: str | None = None,
    ) -> SimpleNamespace:
        """audio bytes -> transcript via faster-whisper (local, offline)."""
        from walmai import voice

        ext = f".{format}" if format and format not in ("", "wav") else ".wav"
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as fh:
            fh.write(audio_bytes)
            path = fh.name
        try:
            model = voice.get_stt()
            segments, info = model.transcribe(path, language=language, vad_filter=True)
            parts: list[str] = []
            logprobs: list[float] = []
            for seg in segments:
                t = (seg.text or "").strip()
                if t:
                    parts.append(t)
                lp = getattr(seg, "avg_logprob", None)
                if lp is not None:
                    try:
                        logprobs.append(float(lp))
                    except (TypeError, ValueError):
                        pass
            text = " ".join(parts).strip()
            confidence: float | None = None
            if logprobs:
                import math

                mean_lp = sum(logprobs) / len(logprobs)
                confidence = max(0.0, min(1.0, math.exp(mean_lp)))
            language_out = getattr(info, "language", None) or language
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        duration = _duration_seconds(audio_bytes)
        return SimpleNamespace(
            text=text,
            language=language_out,
            confidence=confidence,
            duration_seconds=duration,
        )

    # -- health ------------------------------------------------------------------

    def health(self) -> bool:
        """Can this backend produce audio at all?

        Windows always has the SAPI offline floor; elsewhere it depends on the
        configured chain (Edge needs network, VoiceStudio needs the service).
        """
        if os.name == "nt":
            return True
        from walmai import voice

        backend = voice.tts_backend_name()
        if backend in ("voicestudio", "auto"):
            if voice.voicestudio_status().get("reachable"):
                return True
        return backend != "voicestudio"  # "edge" on non-Windows: trust the chain

    def last_error(self) -> str:
        return _last_error


# -- helpers -------------------------------------------------------------------------


def _speed_to_rate(speed: float | None) -> str | None:
    """OpenAI-style speed (1.0 = normal) -> edge-tts rate string ("+10%")."""
    if speed is None:
        return None
    try:
        s = float(speed)
    except (TypeError, ValueError):
        return None
    if abs(s - 1.0) < 0.005:
        return None
    pct = int(round((s - 1.0) * 100))
    return f"{pct:+d}%"


def _duration_seconds(audio_bytes: bytes) -> float:
    """Best-effort duration of an uploaded blob (0.0 when undecodable)."""
    try:
        import soundfile as sf

        data, sr = sf.read(io.BytesIO(audio_bytes), dtype="float32")
        n = data.shape[0] if hasattr(data, "shape") and data.ndim else len(data)
        return round(float(n) / float(sr), 3) if sr else 0.0
    except Exception:
        return 0.0


def wire(app) -> WalmSpeechBackend:
    """Plug the adapter into a WalmAI FastAPI app (idempotent)."""
    backend = WalmSpeechBackend()
    try:
        app.state.speech_backend = backend
        app.state.tts_backend = backend
        app.state.tts_resolved = True
    except Exception:  # noqa: BLE001 — frozen state is unlikely but fatal-free
        pass
    return backend