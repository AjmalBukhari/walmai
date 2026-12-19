"""WalmAI voice pipeline — the OpenUltron layer.

* **TTS out**: Edge neural voice (deep, metallic FX via numpy/scipy filters —
  comb resonance + layered late voice + low-pass + ring mod). Fully offline
  fallback to Windows SAPI when Edge/network is unavailable. Optional local
  engine: **VoiceStudio** backend (external service on 127.0.0.1:3900,
  OpenAI-compatible `/v1/audio/speech`) — see specs/003-voice-pipeline.
* **STT in**: faster-whisper (local, offline). Optional: VoiceStudio
  `/v1/audio/transcriptions` (streaming/partial support lives on their WS).
* **Wake word**: openwakeword when installed (``pip install walmai[wakeword]``);
  otherwise a push-to-talk / Enter-key loop.

Tuning lives in ``~/.walmai/config.toml`` ([voice]) or the environment
(``WALMAI_VOICE``, ``WALMAI_PITCH``, ``WALMAI_RATE``, ``WALMAI_FX``,
``WALMAI_TTS_BACKEND``, ``WALMAI_STT_BACKEND``, ``WALMAI_VS_URL``).

VoiceStudio is consumed strictly as a separate process behind HTTP — WalmAI
never imports its code (AGPL boundary, ATTRIBUTION.md).
"""

from __future__ import annotations

import io
import os
import queue
import re
import threading
from typing import Any

import numpy as np

from walmai import config as _config

_env_voice = os.environ.get("WALMAI_VOICE")
_env_pitch = os.environ.get("WALMAI_PITCH")
_env_rate = os.environ.get("WALMAI_RATE")
_env_fx = os.environ.get("WALMAI_FX")


def _voice_cfg():
    return _config.load_config().voice


def tts_backend_name() -> str:
    """Effective TTS backend: edge | voicestudio | auto.

    Env wins over config, read live (tests/user flips must not need reimport).
    """
    return (os.environ.get("WALMAI_TTS_BACKEND") or _voice_cfg().tts_backend or "edge").strip().lower()


def stt_backend_name() -> str:
    """Effective STT backend: faster-whisper | voicestudio (env wins, live)."""
    return (os.environ.get("WALMAI_STT_BACKEND") or _voice_cfg().stt_backend or "faster-whisper").strip().lower()


def voicestudio_url() -> str:
    return (os.environ.get("WALMAI_VS_URL") or _voice_cfg().voicestudio_url or "http://127.0.0.1:3900").rstrip("/")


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


def synth(
    text: str,
    voice: str | None = None,
    rate: str | None = None,
    pitch: str | None = None,
) -> tuple[np.ndarray, int]:
    """Text -> (mono float32 audio with WalmAI FX, sample rate).

    Backend routing (config ``voice.tts_backend``):
    * ``edge``        — Edge neural (needs internet) → Windows SAPI fallback
    * ``voicestudio`` — local VoiceStudio service → edge → SAPI fallback
    * ``auto``        — VoiceStudio when reachable, else edge → SAPI

    ``rate``/``pitch`` override the config per call (edge-tts style strings,
    e.g. rate="+10%"); ``None`` keeps the configured values.
    """
    backend = tts_backend_name()
    chain: list = []
    if backend == "voicestudio":
        chain = [_synth_voicestudio, _synth_edge]
    elif backend == "auto":
        chain = [_synth_voicestudio, _synth_edge]
    else:
        chain = [_synth_edge]
    # Only forward overrides the caller actually set — keeps the monkeypatched
    # (text, voice) fns in the test suite working unchanged.
    kwargs: dict = {}
    if rate is not None:
        kwargs["rate"] = rate
    if pitch is not None:
        kwargs["pitch"] = pitch
    last_exc: Exception | None = None
    for step in chain:
        try:
            return step(text, voice, **kwargs)
        except Exception as exc:  # noqa: BLE001 — fall through to next engine
            last_exc = exc
    try:
        return _synth_sapi(text, voice, **kwargs)
    except Exception:
        if last_exc is not None:
            raise last_exc
        raise


def _synth_edge(
    text: str, voice: str | None = None, rate: str | None = None, pitch: str | None = None
) -> tuple[np.ndarray, int]:
    import asyncio

    import edge_tts
    import soundfile as sf

    cfg = _voice_cfg()
    voice = voice or _env_voice or cfg.tts_voice
    pitch = pitch or _env_pitch or cfg.pitch
    rate = rate or _env_rate or cfg.rate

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


# ---------------------------------------------------------------------------
# Voice catalogue — the REAL edge-tts voice list, disk-cached for offline use
# ---------------------------------------------------------------------------

_VoicesCache: list[dict] | None = None


def _voices_cache_path():
    from walmai.config import state_dir

    return state_dir() / "voices-cache.json"


def _read_voices_cache() -> list[dict] | None:
    try:
        import json

        data = json.loads(_voices_cache_path().read_text(encoding="utf-8"))
        return data if isinstance(data, list) and data else None
    except Exception:
        return None


def _write_voices_cache(voices: list[dict]) -> None:
    try:
        import json

        p = _voices_cache_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(voices), encoding="utf-8")
        os.replace(tmp, p)
    except Exception:
        pass  # cache is best-effort


async def _fetch_edge_voices_async() -> list[dict]:
    import edge_tts

    raw = await edge_tts.list_voices()
    out = []
    for v in raw:
        short = str(v.get("ShortName", ""))
        if not short:
            continue
        out.append(
            {
                "id": short,
                "locale": str(v.get("Locale", "")),
                "gender": str(v.get("Gender", "")),
            }
        )
    out.sort(key=lambda v: (v["locale"], v["id"]))
    return out


def list_tts_voices() -> tuple[list[dict], str]:
    """(voices, source) with source in ``edge`` (live) | ``cache`` | ``none``.

    Live-fetches the edge-tts catalogue and caches it to disk, so the voice
    picker keeps working on later offline runs. Never raises.
    """
    global _VoicesCache
    if _VoicesCache is not None:
        return _VoicesCache, "edge"
    try:
        import asyncio

        voices = asyncio.run(_fetch_edge_voices_async())
        if voices:
            _VoicesCache = voices
            _write_voices_cache(voices)
            return voices, "edge"
    except Exception:
        pass
    cached = _read_voices_cache()
    if cached:
        _VoicesCache = cached
        return cached, "cache"
    return [], "none"


def _synth_voicestudio(
    text: str,
    voice: str | None = None,
    rate: str | None = None,
    pitch: str | None = None,
) -> tuple[np.ndarray, int]:
    """Text -> audio via an external VoiceStudio service (OpenAI-compatible).

    POST {voicestudio_url}/v1/audio/speech — the service keeps its models
    warm, which is the low-latency path (spec 003). WalmAI applies its own
    metallic FX on top unless ``voice.fx = 0``.
    """
    import soundfile as sf

    import httpx

    url = voicestudio_url()
    payload: dict = {"model": "tts-1", "input": text, "response_format": "wav"}
    v = voice or _env_voice
    cfg = _voice_cfg()
    # Edge-style voice ids are meaningless to VoiceStudio; send an alias and
    # let the service map it to its active engine's default voice.
    payload["voice"] = "alloy" if not v or "@" in v or v.count("-") >= 2 else v
    if rate:
        # "+10%" / "-20%" -> OpenAI speed (1.0 = normal), clamped sane.
        try:
            pct = int(rate.replace("%", "").replace("+", ""))
            payload["speed"] = max(0.1, min(4.0, 1.0 + pct / 100.0))
        except ValueError:
            pass
    with httpx.Client(timeout=httpx.Timeout(120.0, connect=5.0)) as client:
        resp = client.post(f"{url}/v1/audio/speech", json=payload)
        resp.raise_for_status()
        data = resp.content
    audio, sr = sf.read(io.BytesIO(data), dtype="float32")
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    return fx(audio, sr, cfg.fx if _env_fx is None else None), sr


def voicestudio_status() -> dict:
    """Probe the VoiceStudio service: reachable? which engines are active?"""
    import httpx

    url = voicestudio_url()
    try:
        with httpx.Client(timeout=httpx.Timeout(5.0, connect=2.0)) as client:
            resp = client.get(f"{url}/engines")
            resp.raise_for_status()
            j = resp.json()
        tts = j.get("tts", {}) or {}
        asr = j.get("asr", {}) or {}
        return {
            "reachable": True,
            "url": url,
            "tts_active": tts.get("active"),
            "asr_active": asr.get("active"),
            "tts_backends_available": [
                b.get("id") for b in (tts.get("backends") or []) if b.get("available")
            ],
            "asr_backends_available": [
                b.get("id") for b in (asr.get("backends") or []) if b.get("available")
            ],
        }
    except Exception as exc:  # noqa: BLE001 — doctor surface, never fatal
        return {"reachable": False, "url": url, "error": str(exc)}


def device_report() -> dict:
    """Honest audio hardware report — real sounddevice enumeration, never faked.

    ``inputs``/``outputs`` list the devices that actually exist (index, name,
    channels); ``has_input`` is the truth the voice loop lives or dies by.
    """
    try:
        import sounddevice as sd

        devs = sd.query_devices()
        inputs = [
            {"index": i, "name": str(d.get("name", "")), "channels": int(d.get("max_input_channels", 0))}
            for i, d in enumerate(devs)
            if d.get("max_input_channels", 0) > 0
        ]
        outputs = [
            {"index": i, "name": str(d.get("name", "")), "channels": int(d.get("max_output_channels", 0))}
            for i, d in enumerate(devs)
            if d.get("max_output_channels", 0) > 0
        ]
        default_input: str | None = None
        try:
            di = sd.default.device
            in_idx = di[0] if isinstance(di, (tuple, list)) else di
            if in_idx is not None and 0 <= int(in_idx) < len(devs):
                default_input = str(devs[int(in_idx)].get("name", ""))
        except Exception:
            pass
        return {
            "inputs": inputs,
            "outputs": outputs,
            "has_input": bool(inputs),
            "has_output": bool(outputs),
            "default_input": default_input,
        }
    except Exception as exc:  # noqa: BLE001 — honest diagnostics, never fatal
        return {
            "inputs": [],
            "outputs": [],
            "has_input": False,
            "has_output": False,
            "default_input": None,
            "error": f"{type(exc).__name__}: {exc}",
        }


def _synth_sapi(
    text: str,
    voice: str | None = None,
    rate: str | None = None,
    pitch: str | None = None,
) -> tuple[np.ndarray, int]:
    """Offline fallback: Windows SAPI via PowerShell (always available on win32).

    ``voice``/``rate``/``pitch`` are accepted for contract parity; SAPI uses
    the system default voice (per-call overrides would need COM, not PS).
    """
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


# ---------------------------------------------------------------------------
# Streaming (spec 003, Phase 2 — low latency)
# ---------------------------------------------------------------------------


async def synth_edge_stream(text: str, voice: str | None = None):
    """Async generator: MP3 chunks as soon as Edge synthesizes them.

    First audio arrives with Edge's first chunk (~100-300 ms), not after the
    whole utterance — the low-latency TTS path. No WalmAI FX here (filters
    need the full signal); POST /speak remains the FX path.
    """
    import edge_tts

    cfg = _voice_cfg()
    voice = voice or _env_voice or cfg.tts_voice
    pitch = _env_pitch or cfg.pitch
    rate = _env_rate or cfg.rate

    async for chunk in edge_tts.Communicate(
        text, voice, rate=rate, pitch=pitch
    ).stream():
        if chunk["type"] == "audio" and chunk.get("data"):
            yield chunk["data"]


async def synth_voicestudio_stream(text: str, voice: str | None = None):
    """Async generator: WAV body chunks as the VoiceStudio service streams them.

    The service keeps its models warm, so chunks start flowing quickly; the
    client concatenates the binary frames into one playable WAV.
    """
    import httpx

    url = voicestudio_url()
    payload: dict = {"model": "tts-1", "input": text, "response_format": "wav"}
    v = voice or _env_voice
    payload["voice"] = "alloy" if not v or "@" in v or v.count("-") >= 2 else v
    timeout = httpx.Timeout(120.0, connect=5.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        async with client.stream("POST", f"{url}/v1/audio/speech", json=payload) as resp:
            resp.raise_for_status()
            async for chunk in resp.aiter_bytes(65536):
                if chunk:
                    yield chunk


async def synth_stream(text: str, voice: str | None = None):
    """Async generator with the same backend routing as ``synth()``.

    Yields raw container bytes (MP3 chunks for Edge, WAV chunks for
    VoiceStudio/auto); the meta frame on the WS route tells the client which.
    """
    backend = tts_backend_name()
    if backend in ("voicestudio", "auto"):
        try:
            async for chunk in synth_voicestudio_stream(text, voice):
                yield chunk
            return
        except Exception:  # noqa: BLE001 — fall through to Edge
            pass
    async for chunk in synth_edge_stream(text, voice):
        yield chunk


def stream_mime(backend: str) -> str:
    """Content type of the streaming chunks for a TTS backend."""
    return "audio/wav" if backend == "voicestudio" else "audio/mpeg"


def prewarm() -> None:
    """Warm the STT model at server start so the first utterance is instant.

    Best-effort: failures are silent (the model also loads lazily on demand).
    """
    try:
        get_stt()
    except Exception:  # noqa: BLE001 — prewarm never fatal
        pass


def speak(text: str, blocking: bool = True) -> None:
    """Say *text* out loud (WalmAI voice)."""
    from walmai import branding, orb_state

    text = branding.tts_line(text)
    audio, sr = synth(text)
    if blocking:
        orb_state.set_state("speaking")
        try:
            _play(audio, sr)
        finally:
            orb_state.set_state("idle")
    else:
        orb_state.set_state("speaking")


def interrupt() -> None:
    """Stop any in-flight TTS playback (barge-in / physical takeover).

    Stops the streaming player (``speak_fast``) first — it owns the output
    stream and its queued sentences — then ``sd.stop()`` cancels any legacy
    ``_play`` playback and releases ``sd.wait()``. No-op when the last-resort
    PowerShell player is the one running.
    """
    with _active_player_lock:
        player = _active_player
    if player is not None:
        try:
            player.stop()
        except Exception:
            pass
    try:
        import sounddevice as sd

        sd.stop()
    except Exception:
        pass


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
# Turbo TTS (v0.17.0) — streaming sentence pipeline, tenmin-grade latency
# ---------------------------------------------------------------------------

# Sentence boundary: . ! ? … (and the Devanagari danda) followed by whitespace.
_SENTENCE_END_RE = re.compile(r"(?<=[.!?…।])\s+")


def _split_sentences(text: str, max_chars: int = 220) -> list[str]:
    """Split reply text into speakable chunks (pure — unit-tested).

    Sentence-per-chunk keeps the pipeline honest: each chunk is one TTS call,
    so the first audio starts after the FIRST sentence, not the whole reply.
    A chunk still longer than ``max_chars`` (a wall of text with no punctuation)
    is hard-split on whitespace so no single call can stall the stream.
    """
    text = (text or "").strip()
    if not text:
        return []
    parts = [p.strip() for p in _SENTENCE_END_RE.split(text) if p and p.strip()]
    out: list[str] = []
    for part in parts or [text]:
        while len(part) > max_chars:
            cut = part.rfind(" ", 0, max_chars)
            cut = cut if cut > max_chars // 2 else max_chars
            out.append(part[:cut].strip())
            part = part[cut:].strip()
        if part:
            out.append(part)
    return out


def _synth_edge_mp3(text: str) -> bytes:
    """Raw Edge-tts MP3 bytes for ONE sentence (no FX, no decode)."""
    import asyncio

    import edge_tts

    cfg = _voice_cfg()
    voice = _env_voice or cfg.tts_voice
    pitch = _env_pitch or cfg.pitch
    rate = _env_rate or cfg.rate

    async def grab() -> bytes:
        buf = b""
        async for chunk in edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).stream():
            if chunk["type"] == "audio":
                buf += chunk["data"]
        return buf

    return asyncio.run(grab())


def _resample(audio: np.ndarray, from_sr: int, to_sr: int) -> np.ndarray:
    """Linear resample (only used when a fallback engine picks a different rate)."""
    if from_sr == to_sr or audio.size == 0:
        return audio
    n_out = int(round(audio.size * to_sr / from_sr))
    x_old = np.linspace(0.0, 1.0, num=audio.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
    return np.interp(x_new, x_old, audio).astype(np.float32)


class _StreamPlayer:
    """Queue-backed seamless playback for the streaming TTS pipeline.

    A producer thread pushes sentence audio as Edge synthesizes it; the
    OutputStream callback drains a deque and fills silence when briefly empty
    (keeps the device stream alive — no clicks, no gaps). ``stop()`` is what
    barge-in / physical takeover call: it halts playback immediately and
    unblocks the waiting ``speak_fast`` call.
    """

    def __init__(self) -> None:
        self._buf: "queue.Queue[np.ndarray | None]" = queue.Queue(maxsize=8)
        self._stream: Any = None
        self._sr = 24000
        self._stopped = threading.Event()
        self._drained = threading.Event()
        self._producer: threading.Thread | None = None

    # -- producer side ---------------------------------------------------
    def push(self, audio: np.ndarray, sr: int) -> None:
        if self._stopped.is_set():
            return
        audio = _resample(np.asarray(audio, dtype=np.float32).flatten(), sr, self._sr)
        # Never block the producer forever on a stopped/abandoned player.
        try:
            self._buf.put(audio, timeout=5.0)
        except queue.Full:
            pass

    def finish(self) -> None:
        try:
            self._buf.put(None, timeout=5.0)
        except queue.Full:
            pass

    # -- consumer side ---------------------------------------------------
    def _callback(self, outdata, _frames, _time, status) -> None:  # noqa: ANN001
        if status:
            pass  # overflow: drop a frame rather than stall the device
        n = outdata.shape[0]
        chunk = np.zeros((n, 1), dtype=np.float32)
        filled = 0
        while filled < n:
            try:
                item = self._buf.get_nowait()
            except queue.Empty:
                break
            if item is None:  # sentinel: producer done
                self._buf.put(None)  # keep it available for the drain check
                self._drained.set()
                break
            take = min(len(item), n - filled)
            chunk[filled : filled + take, 0] = item[:take]
            filled += take
            if take < len(item):
                # remainder goes back for the next callback
                self._buf.put(item[take:])
        outdata[:, 0] = chunk[:, 0]

    def start(self, first_sr: int) -> None:
        import sounddevice as sd

        self._sr = first_sr
        self._stream = sd.OutputStream(
            samplerate=self._sr, channels=1, dtype="float32", callback=self._callback
        )
        self._stream.start()

    def stop(self) -> None:
        """Halt playback now (barge-in / takeover / session stop)."""
        self._stopped.set()
        # Drop queued audio so a late producer cannot resurrect playback.
        try:
            while True:
                self._buf.get_nowait()
        except queue.Empty:
            pass
        if self._stream is not None:
            try:
                self._stream.abort()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def wait_done(self, timeout: float = 600.0) -> bool:
        """Block until the producer finished AND the buffer is empty."""
        return self._drained.wait(timeout)


_active_player: _StreamPlayer | None = None
_active_player_lock = threading.Lock()


def speak_fast(text: str, blocking: bool = True) -> None:
    """Say *text* with streaming latency: first sentence audibly starts while
    the rest is still synthesizing (tenmin-grade responsiveness).

    Pipeline: sentences are synthesized one-by-one (Edge MP3 per sentence,
    decoded + FX'd) and pushed into a seamless stream player; playback starts
    with the FIRST chunk (~250-450 ms), not after the whole reply. Engine
    failures fall back per-sentence to the normal ``synth()`` chain
    (VoiceStudio → Edge → SAPI). ``interrupt()`` stops it instantly.
    """
    from walmai import branding, orb_state

    text = branding.tts_line((text or "").strip())
    if not text:
        return
    sentences = _split_sentences(text)
    if not sentences:
        return

    player = _StreamPlayer()
    global _active_player
    with _active_player_lock:
        _active_player = player

    def produce() -> None:
        import soundfile as sf

        first = True
        try:
            for sent in sentences:
                if player._stopped.is_set():
                    return
                try:
                    import numpy as _np

                    mp3 = _synth_edge_mp3(sent)
                    audio, sr = sf.read(io.BytesIO(mp3), dtype="float32")
                    audio = _np.asarray(audio, dtype=_np.float32)
                    if audio.ndim > 1:
                        audio = audio.mean(axis=1)
                    audio = fx(audio, int(sr))  # per-sentence WalmAI FX
                except Exception:  # noqa: BLE001 — per-sentence fallback chain
                    audio, sr = synth(sent)
                if first:
                    try:
                        player.start(int(sr))
                        first = False
                    except Exception:
                        # No output device: synthesize nothing further, be honest.
                        return
                player.push(audio, int(sr))
        finally:
            player.finish()

    orb_state.set_state("speaking")
    try:
        if blocking:
            threading.Thread(target=produce, daemon=True, name="tts-produce").start()
            # The producer starts the stream on the first chunk; wait for it
            # to exist before waiting for the drain (bounded, then give up).
            for _ in range(120):
                if player._stream is not None or player._stopped.is_set():
                    break
                threading.Event().wait(0.05)
            player.wait_done(timeout=600.0)
        else:
            t = threading.Thread(target=produce, daemon=True, name="tts-produce")
            t.start()
    finally:
        with _active_player_lock:
            if _active_player is player:
                _active_player = None
        if blocking:
            orb_state.set_state("idle")


def listen_stream(
    language: str | None = None,
    on_partial: Any = None,
    partial_interval: float = 0.8,
    max_seconds: float = 15.0,
    feedback: list[dict[str, Any]] | None = None,
) -> str:
    """Record one utterance with LIVE partial transcription (v0.17.0).

    While the user speaks, a background thread transcribes the audio captured
    so far every ``partial_interval`` seconds and feeds ``on_partial(text)`` —
    the HUD shows live captions (tenmin-style) and the engine question is
    effectively pre-answered by the time the utterance ends. The final pass
    over the whole recording stays authoritative; when it comes up empty (a
    clipped ending) the last partial is used instead of silence.

    ``feedback`` (optional list): when given, a word-level confidence pass
    runs afterwards and low-confidence words are appended as
    ``{"word", "confidence"}`` dicts — the pronunciation-feedback source for
    language-practice mode (only practice passes a list, so normal turns pay
    nothing for it).

    Pure silence never reaches the model (same guard as ``listen_once``).
    """
    from walmai import orb_state

    orb_state.set_state("hearing")
    frames: list[np.ndarray] = []  # int16 blocks, shared with the partial worker
    stop_partial = threading.Event()
    last_partial = ""

    def partial_worker() -> None:
        nonlocal last_partial
        while not stop_partial.wait(partial_interval):
            try:
                if not frames:
                    continue
                data = np.concatenate(frames).flatten().astype(np.float32) / 32768.0
                if data.size == 0 or float(np.max(np.abs(data))) < 0.05:
                    continue  # nothing voiced yet — do not burn CPU
                text = transcribe(data, 16000, language=language)
                if text:
                    # tracked even without a UI callback: it is the safety net
                    # for a clipped ending (the final pass coming up empty).
                    last_partial = text
                    if on_partial is not None:
                        try:
                            on_partial(text)
                        except Exception:
                            pass
            except Exception:
                return  # partials are best-effort; the final pass decides

    worker = threading.Thread(target=partial_worker, daemon=True, name="stt-partial")
    worker.start()
    try:
        audio, sr = _capture(max_seconds=max_seconds, on_block=frames.append)
    finally:
        stop_partial.set()
        worker.join(timeout=3.0)

    if audio.size == 0 or float(np.max(np.abs(audio))) < 0.01:
        orb_state.set_state("idle")
        return ""
    orb_state.set_state("thinking")
    try:
        final = transcribe(audio, sr, language=language)
        result = final or last_partial
        if feedback is not None and audio.size:
            try:
                feedback.extend(pronunciation_feedback(audio, sr, language=language))
            except Exception:
                pass  # feedback is an enhancement, never a turn blocker
        return result
    finally:
        orb_state.set_state("idle")


def pronunciation_feedback(
    audio: np.ndarray, sr: int, language: str | None = None, threshold: float = 0.5
) -> list[dict[str, Any]]:
    """Per-word confidence pass for language practice (tenmin's feedback).

    Runs faster-whisper with word timestamps and returns the LOW-confidence
    words (probability below ``threshold``) — the pronunciation candidates
    the tutor should flag. Empty list when the backend is not local whisper
    (honest: no fake confidence from a service that does not report it).
    """
    try:
        model = get_stt()
        segments, _info = model.transcribe(
            audio, language=language, vad_filter=True, word_timestamps=True
        )
        out: list[dict[str, Any]] = []
        for seg in segments:
            for w in getattr(seg, "words", None) or []:
                try:
                    prob = float(getattr(w, "probability", 1.0))
                    word = str(getattr(w, "word", "")).strip()
                except (TypeError, ValueError):
                    continue
                if word and len(word) > 1 and prob < threshold:
                    out.append({"word": word, "confidence": round(prob, 2)})
        # Worst first, capped — feedback must stay actionable, not a wall.
        out.sort(key=lambda d: d["confidence"])
        return out[:3]
    except Exception:
        return []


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
    """Run STT over float32 mono audio (backend per ``voice.stt_backend``)."""
    if stt_backend_name() == "voicestudio":
        try:
            return _transcribe_voicestudio(audio, sr, language)
        except Exception:  # noqa: BLE001 — local whisper is the safety net
            pass
    model = get_stt()
    segments, _info = model.transcribe(
        audio, language=language, vad_filter=True
    )
    return " ".join(seg.text.strip() for seg in segments).strip()


def _transcribe_voicestudio(audio: np.ndarray, sr: int, language: str | None) -> str:
    """STT via the external VoiceStudio service (OpenAI-compatible multipart)."""
    import httpx

    data = wav_bytes(audio, sr)
    files = {"file": ("audio.wav", data, "audio/wav")}
    payload = {"model": "whisper-1"}
    if language:
        payload["language"] = language
    url = voicestudio_url()
    with httpx.Client(timeout=httpx.Timeout(300.0, connect=5.0)) as client:
        resp = client.post(f"{url}/v1/audio/transcriptions", data=payload, files=files)
        resp.raise_for_status()
        return str(resp.json().get("text", "")).strip()


def _capture(
    samplerate: int = 16000,
    silence_thresh: float = 0.01,
    max_seconds: float = 15.0,
    on_speech: Any = None,
    stop_event: Any = None,
    on_block: Any = None,
) -> tuple[np.ndarray, int]:
    """Microphone capture with silence endpointing — the raw capture layer.

    ``on_speech`` fires once on the first voiced block — the barge-in hook
    (DeskDive's physical-takeover pause, voice form). ``stop_event`` ends
    the capture early when set (playback finished, session stopped).
    ``on_block`` receives every captured block (a copy) — the streaming-STT
    hook that feeds the partial transcriber while the user is still talking.
    """
    import sounddevice as sd

    frames: list[np.ndarray] = []
    silenced = 0
    block = int(samplerate * 0.1)
    max_blocks = int(max_seconds / 0.1)
    threshold = silence_thresh * 32768
    speech_fired = False

    def callback(indata, _frames_count, _time, status):
        nonlocal speech_fired
        if status:
            return
        frames.append(indata.copy())
        if on_block is not None:
            try:
                on_block(indata.copy())
            except Exception:
                pass
        if on_speech is not None and not speech_fired:
            voiced = np.max(np.abs(indata.astype(np.float32) / 32768.0)) > silence_thresh
            if voiced:
                speech_fired = True
                try:
                    on_speech()
                except Exception:
                    pass

    with sd.InputStream(samplerate=samplerate, channels=1, dtype="int16",
                        callback=callback, blocksize=block):
        import time

        start = time.time()
        while time.time() - start < max_seconds:
            if stop_event is not None and stop_event.is_set():
                break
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


def record_until_silence(
    samplerate: int = 16000,
    silence_thresh: float = 0.01,
    max_seconds: float = 15.0,
    on_speech: Any = None,
    stop_event: Any = None,
) -> tuple[np.ndarray, int]:
    """Microphone capture with silence detection (push-to-talk style)."""
    return _capture(samplerate, silence_thresh, max_seconds, on_speech, stop_event)


def listen_once(language: str | None = None) -> str:
    """Record one utterance from the mic and transcribe it.

    Pure silence never reaches the model: with an always-hot mic that skip is
    what keeps whisper from hallucinating words out of room tone (every quiet
    minute would otherwise become a junk "command") — and it saves the CPU.
    The threshold matches ``record_until_silence``'s silence detection.
    """
    from walmai import orb_state

    orb_state.set_state("hearing")
    audio, sr = record_until_silence()
    if audio.size == 0 or float(np.max(np.abs(audio))) < 0.01:
        orb_state.set_state("idle")
        return ""
    orb_state.set_state("thinking")
    try:
        return transcribe(audio, sr, language=language)
    finally:
        orb_state.set_state("idle")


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
