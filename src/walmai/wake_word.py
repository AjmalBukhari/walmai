"""WalmAI wake-word listening — openwakeword, fully local and offline.

Pipeline (all on-system, no cloud):

    microphone (16 kHz int16) -> openwakeword Model.predict per 80 ms frame
    -> score >= threshold (debounced) -> activation callback.

Default activation (``_default_activate``) is the full voice-command loop:
orb goes *hearing*, the utterance is recorded until silence, transcribed
(faster-whisper / VoiceStudio), answered through the agent chat pipeline
(``conversation.ask_engine`` — tools execute, so spoken commands perform)
and spoken back (edge-tts / VoiceStudio).

Model files live in ``<WALMAI_HOME>/models/openwakeword/`` (downloaded on
demand from the openWakeWord GitHub release); custom trained models can be
dropped into ``<WALMAI_HOME>/wakewords/`` as ``<name>.onnx``.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable

_FRAME = 1280  # openwakeword expects 80 ms @ 16 kHz
_RATE = 16000
_DEBOUNCE_S = 3.0
_BASE_MODELS = ("embedding_model", "melspectrogram", "silero_vad")

_lock = threading.RLock()
_thread: threading.Thread | None = None
_stop = threading.Event()
_state: dict[str, Any] = {
    "running": False,
    "model": "",
    "threshold": 0.5,
    "detections": 0,
    "last_detection": 0.0,
    "error": "",
}
_last_fire = 0.0


# ---------------------------------------------------------------------------
# Model files
# ---------------------------------------------------------------------------


def models_dir() -> Path:
    from walmai.config import state_dir

    return state_dir() / "models" / "openwakeword"


def custom_dir() -> Path:
    from walmai.config import state_dir

    return state_dir() / "wakewords"


def _package_resources() -> Path | None:
    try:
        import openwakeword

        return Path(openwakeword.__file__).parent / "resources" / "models"
    except ImportError:
        return None


def available() -> bool:
    """openwakeword importable?"""
    try:
        import openwakeword  # noqa: F401

        return True
    except ImportError:
        return False


def available_models() -> list[str]:
    """Wake-word model names present locally (managed + custom drops).

    Base feature models (embedding/melspectrogram/silero VAD) are not wake
    words — they are filtered out of the scan.
    """
    names: set[str] = set()
    for d in (models_dir(), custom_dir()):
        if d.is_dir():
            for p in d.glob("*.onnx"):
                n = p.name
                for suffix in ("_v0.1.onnx", ".onnx"):
                    if n.endswith(suffix):
                        stem = n[: -len(suffix)]
                        if stem not in _BASE_MODELS:
                            names.add(stem)
                        break
    try:
        import openwakeword

        names.update(getattr(openwakeword, "MODELS", {}).keys())
    except ImportError:
        pass
    return sorted(names)


def ensure_model(name: str) -> Path | None:
    """Resolve a wake-word model to a local .onnx path, downloading if needed.

    ``name`` may be a bare built-in key (``alexa``, ``hey_jarvis``) or a
    path/stem. Returns None when the model cannot be provided (offline and
    absent) — callers surface that honestly.
    """
    name = (name or "").strip()
    if not name:
        return None
    # direct path?
    candidate = Path(name)
    if candidate.is_file():
        return candidate
    # local drop (managed or custom dir)?
    for d in (models_dir(), custom_dir()):
        for pattern in (f"{name}_v0.1.onnx", f"{name}.onnx"):
            p = d / pattern
            if p.is_file():
                return p
    # download the built-in from the openWakeWord release
    try:
        import openwakeword

        entry = getattr(openwakeword, "MODELS", {}).get(name)
        url = ""
        if isinstance(entry, dict):
            url = str(entry.get("download_url", ""))
        elif isinstance(entry, str):
            url = entry
        if url:
            onnx_url = url.rsplit(".", 1)[0] + ".onnx"
            dest = models_dir() / f"{name}_v0.1.onnx"
            dest.parent.mkdir(parents=True, exist_ok=True)
            _download(onnx_url, dest)
            if dest.is_file() and dest.stat().st_size > 0:
                return dest
    except Exception:
        pass
    return None


def _download(url: str, dest: Path) -> None:
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "walmai"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as fh:
        fh.write(resp.read())


def ensure_base_models() -> None:
    """openwakeword's Model loads base models from its package dir; seed them
    from the managed models dir when present (idempotent, cheap)."""
    res = _package_resources()
    if res is None:
        return
    try:
        res.mkdir(parents=True, exist_ok=True)
        src = models_dir()
        if not src.is_dir():
            return
        for stem in _BASE_MODELS:
            f = f"{stem}.onnx"
            s = src / f
            d = res / f
            if s.is_file() and (not d.is_file() or d.stat().st_size == 0):
                d.write_bytes(s.read_bytes())
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Activation (default action on detection)
# ---------------------------------------------------------------------------


def _default_activate(model_name: str) -> None:
    """Wake word heard -> listen, transcribe, answer, speak. Never raises."""
    from walmai import orb_state

    try:
        orb_state.set_state("hearing")
        from walmai import voice

        text = voice.listen_once()
        if not text:
            orb_state.set_state("idle")
            return
        orb_state.set_state("thinking")
        try:
            # Same pipeline as the conversation loop: the agent's tools
            # execute, so a spoken command performs instead of describing.
            from walmai.conversation import ask_engine

            reply = ask_engine(text)
        except Exception:
            reply = ""
        if reply:
            orb_state.set_state("speaking")
            try:
                # Streaming TTS (v0.17.0): first sentence audible immediately,
                # the rest synthesizes while it plays. (blocking=True also
                # fixes the old speak(blocking=False) bug: that path
                # synthesized the reply but never played it.)
                voice.speak_fast(reply, blocking=True)
            except Exception:
                pass
        orb_state.set_state("idle")
    except Exception as exc:  # noqa: BLE001 — listener must survive
        with _lock:
            _state["error"] = f"{type(exc).__name__}: {exc}"
        try:
            orb_state.set_state("idle")
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Listener
# ---------------------------------------------------------------------------


def _run(model_path: Path, threshold: float, on_detected: Callable[[str], None] | None) -> None:
    global _last_fire
    import numpy as np
    import sounddevice as sd
    from openwakeword.model import Model

    ensure_base_models()
    model = Model(wakeword_models=[str(model_path)], inference_framework="onnx")
    key = next(iter(model.models), "")
    buf = bytearray()
    buf_lock = threading.Lock()

    def _callback(indata, _frames, _time, status):
        if status:
            return
        with buf_lock:
            buf.extend(bytes(indata))

    def _fire() -> None:
        global _last_fire
        with _lock:
            _state["detections"] = int(_state["detections"]) + 1
            _state["last_detection"] = time.time()
        cb = on_detected or _default_activate
        t = threading.Thread(target=cb, args=(key,), daemon=True)
        t.start()

    with sd.RawInputStream(
        samplerate=_RATE, channels=1, dtype="int16", blocksize=_FRAME, callback=_callback
    ):
        while not _stop.is_set():
            _stop.wait(timeout=0.08)
            if _stop.is_set():
                break
            with buf_lock:
                if len(buf) < _FRAME * 2:
                    continue
                frame = bytes(buf[: _FRAME * 2])
                del buf[: _FRAME * 2]
            try:
                scores = model.predict(np.frombuffer(frame, dtype=np.int16))
            except Exception:
                continue
            score = float(scores.get(key, 0.0)) if isinstance(scores, dict) else 0.0
            if score >= threshold:
                now = time.time()
                if now - _last_fire >= _DEBOUNCE_S:
                    _last_fire = now
                    _fire()


def start(
    model: str = "alexa",
    threshold: float = 0.5,
    on_detected: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Start listening for the wake word. Returns the status dict."""
    global _thread
    with _lock:
        if _state["running"]:
            return dict(_state)
        if not available():
            _state["error"] = "openwakeword not installed (pip install walmai[wakeword])"
            return dict(_state)
        try:
            threshold = float(threshold)
        except (TypeError, ValueError):
            threshold = 0.5
        threshold = min(max(threshold, 0.01), 0.99)
        path = ensure_model(model or "alexa")
        if path is None:
            _state["error"] = f"wake-word model '{model}' not available (offline and not downloaded)"
            return dict(_state)
        _state.update(
            {"running": False, "model": path.name, "threshold": threshold, "error": ""}
        )
        _stop.clear()
        _thread = threading.Thread(target=_safe_run, args=(path, threshold, on_detected), daemon=True)
        _thread.start()
        _state["running"] = True
        return dict(_state)


def _safe_run(path: Path, threshold: float, cb: Callable[[str], None] | None) -> None:
    try:
        _run(path, threshold, cb)
    except Exception as exc:  # noqa: BLE001
        with _lock:
            _state["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        with _lock:
            _state["running"] = False


def stop() -> dict[str, Any]:
    """Stop the wake-word listener (idempotent)."""
    global _thread
    with _lock:
        _stop.set()
        t = _thread
        _thread = None
    if t is not None:
        t.join(timeout=3.0)
    with _lock:
        _state["running"] = False
    return dict(_state)


def status() -> dict[str, Any]:
    with _lock:
        st = dict(_state)
    st["available"] = available()
    st["models"] = available_models()
    return st
