"""WalmAI voice pipeline — the OpenUltron layer.

* **TTS out**: Edge neural voice (deep, metallic FX via numpy/scipy filters —
  comb resonance + layered late voice + low-pass + ring mod). Fully offline
  fallback to Windows SAPI when Edge/network is unavailable.
* **STT in**: faster-whisper (local, offline).
* **Wake word**: openwakeword when installed (``pip install walmai[wakeword]``);
  otherwise a push-to-talk / Enter-key loop.

Tuning lives in ``~/.walmai/config.toml`` ([voice]) or the environment
(``WALMAI_VOICE``, ``WALMAI_PITCH``, ``WALMAI_RATE``, ``WALMAI_FX``).
"""

from __future__ import annotations

import io
import os

import numpy as np

from walmai import config as _config

_env_voice = os.environ.get("WALMAI_VOICE")
_env_pitch = os.environ.get("WALMAI_PITCH")
_env_rate = os.environ.get("WALMAI_RATE")
_env_fx = os.environ.get("WALMAI_FX")


def _voice_cfg():
    return _config.load_config().voice


def fx(audio: np.ndarray, sr: int, amount: float | None = None) -> np.ndarray:
    """Metallic resonance + a second, slightly late voice + a faint buzz."""
    from scipy.signal import butter, lfilter

    cfg = _voice_cfg()
    k = cfg.fx if amount is None else amount
    if _env_fx is not None:
        try:
            k = float(_env_fx)
        except ValueError:
            pass
    x = audio.mean(axis=1) if audio.ndim > 1 else audio
    x = x.astype(np.float32)
    if k <= 0:
        return x
    d = int(sr * 0.0085)  # ~118 Hz comb = hollow metal-mask ring
    a = np.zeros(d + 1)
    a[0], a[d] = 1.0, -0.5
    comb = lfilter([1.0], a, x)
    late = np.concatenate([np.zeros(int(sr * 0.021), np.float32), x])[: len(x)]
    b, a2 = butter(2, 260 / (sr / 2))
    low = lfilter(b, a2, x)
    t = np.arange(len(x)) / sr
    ring = x * np.sin(2 * np.pi * 46 * t)
    y = x + k * (0.32 * comb + 0.28 * late + 0.55 * low + 0.12 * ring)
    peak = float(np.max(np.abs(y))) or 1.0
    return (y / peak * 0.9).astype(np.float32)


def synth(text: str, voice: str | None = None) -> tuple[np.ndarray, int]:
    """Text -> (mono float32 audio with WalmAI FX, sample rate).

    Uses Edge TTS (needs internet). Falls back to Windows SAPI offline voice.
    """
    try:
        return _synth_edge(text, voice)
    except Exception:
        return _synth_sapi(text)


def _synth_edge(text: str, voice: str | None = None) -> tuple[np.ndarray, int]:
    import asyncio

    import edge_tts
    import soundfile as sf

    cfg = _voice_cfg()
    voice = voice or _env_voice or cfg.tts_voice
    pitch = _env_pitch or cfg.pitch
    rate = _env_rate or cfg.rate

    async def grab() -> bytes:
        buf = b""
        async for chunk in edge_tts.Communicate(
            text, voice, rate=rate, pitch=pitch
        ).stream():
            if chunk["type"] == "audio":
                buf += chunk["data"]
        return buf

    data, sr = sf.read(io.BytesIO(asyncio.run(grab())), dtype="float32")
    return fx(data, sr), sr


def _synth_sapi(text: str) -> tuple[np.ndarray, int]:
    """Offline fallback: Windows SAPI via PowerShell (always available on win32)."""
    import subprocess
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as fh:
        out_path = fh.name
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.Speak('{text.replace(chr(39), chr(39)*2)}') | Out-Null; "
        f"$s.SetOutputToWaveFile('{out_path}'); "
        "$s.Speak('') | Out-Null; $s.Dispose()"
    )
    # SetOutputToWaveFile must come before Speak; do it properly:
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Synthesis.SpeechSynthesizer; "
        f"$s.SetOutputToWaveFile('{out_path}'); "
        f"$s.Speak('{text.replace(chr(39), chr(39)*2)}'); "
        "$s.Dispose()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", script], check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    import soundfile as sf

    data, sr = sf.read(out_path, dtype="float32")
    os.unlink(out_path)
    return fx(data, sr), sr


def wav_bytes(audio: np.ndarray, sr: int, fmt: str = "WAV", subtype: str | None = None) -> bytes:
    import soundfile as sf

    out = io.BytesIO()
    sf.write(out, audio, sr, format=fmt, subtype=subtype)
    return out.getvalue()


def speak(text: str, blocking: bool = True) -> None:
    """Say *text* out loud (WalmAI voice)."""
    from walmai import branding

    text = branding.tts_line(text)
    audio, sr = synth(text)
    if blocking:
        _play(audio, sr)


def _play(audio: np.ndarray, sr: int) -> None:
    try:
        import sounddevice as sd

        sd.play(audio, sr)
        sd.wait()
    except Exception:
        # Last resort: write a temp file and let the OS play it.
        import subprocess
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as fh:
            fh.write(wav_bytes(audio, sr))
            path = fh.name
        if os.name == "nt":
            subprocess.Popen(
                ["powershell", "-NoProfile", "-c",
                 f"(New-Object Media.SoundPlayer '{path}').PlaySync()"],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )


# ---------------------------------------------------------------------------
# Speech-to-text
# ---------------------------------------------------------------------------

_WHISPER = None


def get_stt(model_size: str | None = None):
    """Lazily load a faster-whisper model (local, offline)."""
    global _WHISPER
    if _WHISPER is None:
        from faster_whisper import WhisperModel

        size = model_size or _voice_cfg().stt_model
        _WHISPER = WhisperModel(size, device="auto", compute_type="auto")
    return _WHISPER


def transcribe(audio: np.ndarray, sr: int, language: str | None = None) -> str:
    """Run STT over float32 mono audio."""
    model = get_stt()
    segments, _info = model.transcribe(
        audio, language=language, vad_filter=True
    )
    return " ".join(seg.text.strip() for seg in segments).strip()


def record_until_silence(
    samplerate: int = 16000,
    silence_thresh: float = 0.01,
    max_seconds: float = 15.0,
) -> tuple[np.ndarray, int]:
    """Microphone capture with silence detection (push-to-talk style)."""
    import sounddevice as sd

    frames: list[np.ndarray] = []
    silenced = 0
    block = int(samplerate * 0.1)
    max_blocks = int(max_seconds / 0.1)
    threshold = silence_thresh * 32768

    def callback(indata, _frames_count, _time, status):
        if status:
            return
        frames.append(indata.copy())

    with sd.InputStream(samplerate=samplerate, channels=1, dtype="int16",
                        callback=callback, blocksize=block):
        import time

        start = time.time()
        while time.time() - start < max_seconds:
            time.sleep(0.1)
            if len(frames) >= 3:
                recent = np.concatenate(frames[-3:]).flatten()
                if np.max(np.abs(recent.astype(np.float32) / 32768.0)) < silence_thresh:
                    # silence after having heard speech -> stop
                    heard = np.concatenate(frames[:-3]).flatten() if len(frames) > 3 else None
                    if heard is not None and np.max(np.abs(heard.astype(np.float32) / 32768.0)) > silence_thresh:
                        break
    if not frames:
        return np.zeros(block, dtype=np.float32), samplerate
    data = np.concatenate(frames).flatten().astype(np.float32) / 32768.0
    return data, samplerate


def listen_once(language: str | None = None) -> str:
    """Record one utterance from the mic and transcribe it."""
    audio, sr = record_until_silence()
    return transcribe(audio, sr, language=language)


# ---------------------------------------------------------------------------
# Wake word (optional extra)
# ---------------------------------------------------------------------------


def wake_word_available() -> bool:
    try:
        import openwakeword  # noqa: F401

        return True
    except ImportError:
        return False


def wake_word_models() -> list[str]:
    """Best built-in wake-word model for the current AI name.

    openwakeword ships pretrained English models; "hey_jarvis" responds well
    to Jarvis-like names. Custom-name models can be trained later
    (openwakeword training) and dropped into ~/.walmai/wakewords/.
    """
    from walmai import branding

    name = branding.get_name().lower()
    jarvis_names = ("jarvis", "jarivs", "jarves", "jarsis")
    if any(j in name for j in jarvis_names):
        return ["hey_jarvis"]
    return ["alexa", "hey_jarvis", "americano", "blueberry", "google_home"]
