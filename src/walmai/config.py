"""WalmAI configuration.

WalmAI keeps its own config at ``~/.walmai/config.toml`` for everything
WalmAI-specific (AI name/branding, voice, desktop shell, server ports).

The inference brain (engine, model, agent, memory, tools) is delegated to
OpenJarvis — its ``~/.openjarvis/config.toml`` is read through
``openjarvis.core.config.load_config()`` exactly like ``jarvis serve`` does,
so WalmAI inherits the whole engine-discovery/auto-fallback machinery.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from pathlib import Path

import tomlkit

_LOCK = threading.Lock()


def walmai_home() -> Path:
    """Root directory for WalmAI state (``~/.walmai``)."""
    override = os.environ.get("WALMAI_HOME")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".walmai"


def config_path() -> Path:
    return walmai_home() / "config.toml"


def state_dir() -> Path:
    return walmai_home()


DEFAULT_AI_NAME = "WalmAI"


@dataclass
class VoiceConfig:
    """Text-to-speech / speech-to-text tuning.

    Backend routing (spec 003): WalmAI treats VoiceStudio as an *external*
    speech service behind an HTTP boundary (AGPL-safe process separation —
    see ATTRIBUTION.md). ``tts_backend``/``stt_backend`` select the engine;
    ``auto`` prefers the built-in path and falls back gracefully.
    """

    tts_voice: str = "en-US-ChristopherNeural"  # deep neural voice (Edge TTS)
    pitch: str = "-12Hz"
    rate: str = "-6%"  # speech speed (identity: "speed")
    language: str = ""  # preferred speech language (identity: "language"); "" = auto
    fx: float = 1.0  # 0 = clean, 1 = default metallic, 2 = heavy
    stt_model: str = "base"  # faster-whisper model name/size
    tts_backend: str = "edge"  # "edge" | "voicestudio" | "auto"
    stt_backend: str = "faster-whisper"  # "faster-whisper" | "voicestudio"
    voicestudio_url: str = "http://127.0.0.1:3900"


@dataclass
class DesktopConfig:
    """Floating orb / tray shell settings."""

    orb_color: str = "#e10600"  # WalmAI red — branding applies on top
    autostart: bool = False


@dataclass
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8000
    hud_port: int = 5173


@dataclass
class WalmAIConfig:
    ai_name: str | None = None  # None => first-run setup required
    name_locked: bool = False  # user confirmed the name on purpose
    theme: str = "dark"  # identity: "dark" | "light" | "system"
    voice: VoiceConfig = field(default_factory=VoiceConfig)
    desktop: DesktopConfig = field(default_factory=DesktopConfig)
    server: ServerConfig = field(default_factory=ServerConfig)


def _default_document() -> tomlkit.TOMLDocument:
    doc = tomlkit.document()
    doc.add(tomlkit.comment("WalmAI configuration"))
    walmai = tomlkit.table()
    walmai.add(tomlkit.comment("ai_name is set by the first-run name setup flow"))
    walmai.add("ai_name", tomlkit.string(""))
    walmai.add("name_locked", False)
    walmai.add("theme", "dark")
    doc.add("walmai", walmai)

    voice = tomlkit.table()
    voice.add("tts_voice", "en-US-ChristopherNeural")
    voice.add("pitch", "-12Hz")
    voice.add("rate", "-6%")
    voice.add(tomlkit.comment("preferred speech language (identity); empty = auto"))
    voice.add("language", "")
    voice.add("fx", 1.0)
    voice.add("stt_model", "base")
    voice.add(tomlkit.comment("TTS engine: edge (online neural) | voicestudio (local service) | auto"))
    voice.add("tts_backend", "edge")
    voice.add(tomlkit.comment("STT engine: faster-whisper (built-in, local) | voicestudio"))
    voice.add("stt_backend", "faster-whisper")
    voice.add(tomlkit.comment("VoiceStudio backend URL (separate process, AGPL boundary)"))
    voice.add("voicestudio_url", "http://127.0.0.1:3900")
    doc.add("voice", voice)

    desktop = tomlkit.table()
    desktop.add("orb_color", "#e10600")
    desktop.add("autostart", False)
    doc.add("desktop", desktop)

    server = tomlkit.table()
    server.add("host", "127.0.0.1")
    server.add("port", 8000)
    server.add("hud_port", 5173)
    doc.add("server", server)
    return doc


def load_config() -> WalmAIConfig:
    """Load ``~/.walmai/config.toml``, creating defaults on first run."""
    with _LOCK:
        path = config_path()
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(tomlkit.dumps(_default_document()), encoding="utf-8")
            return WalmAIConfig()

        try:
            raw = tomlkit.parse(path.read_text(encoding="utf-8"))
        except Exception:
            raw = _default_document()

        walmai_tbl = raw.get("walmai", None)
        ai_name = None
        name_locked = False
        theme = "dark"
        if walmai_tbl is not None:
            value = walmai_tbl.get("ai_name", "")
            if isinstance(value, str) and value.strip():
                ai_name = value.strip()
            name_locked = bool(walmai_tbl.get("name_locked", False))
            theme_value = walmai_tbl.get("theme", "dark")
            if isinstance(theme_value, str) and theme_value in ("dark", "light", "system"):
                theme = theme_value

        voice_tbl = raw.get("voice", None)
        voice = VoiceConfig()
        if voice_tbl is not None:
            voice = VoiceConfig(
                tts_voice=str(voice_tbl.get("tts_voice", voice.tts_voice)),
                pitch=str(voice_tbl.get("pitch", voice.pitch)),
                rate=str(voice_tbl.get("rate", voice.rate)),
                language=str(voice_tbl.get("language", voice.language)),
                fx=float(voice_tbl.get("fx", voice.fx)),
                stt_model=str(voice_tbl.get("stt_model", voice.stt_model)),
                tts_backend=str(voice_tbl.get("tts_backend", voice.tts_backend)),
                stt_backend=str(voice_tbl.get("stt_backend", voice.stt_backend)),
                voicestudio_url=str(voice_tbl.get("voicestudio_url", voice.voicestudio_url)),
            )

        desktop_tbl = raw.get("desktop", None)
        desktop = DesktopConfig()
        if desktop_tbl is not None:
            desktop = DesktopConfig(
                orb_color=str(desktop_tbl.get("orb_color", desktop.orb_color)),
                autostart=bool(desktop_tbl.get("autostart", False)),
            )

        server_tbl = raw.get("server", None)
        server = ServerConfig()
        if server_tbl is not None:
            server = ServerConfig(
                host=str(server_tbl.get("host", server.host)),
                port=int(server_tbl.get("port", server.port)),
                hud_port=int(server_tbl.get("hud_port", server.hud_port)),
            )

        return WalmAIConfig(
            ai_name=ai_name, name_locked=name_locked, theme=theme,
            voice=voice, desktop=desktop, server=server,
        )


def save_config(cfg: WalmAIConfig) -> None:
    """Persist the config, keeping comments/unknown keys when possible."""
    with _LOCK:
        path = config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            try:
                doc = tomlkit.parse(path.read_text(encoding="utf-8"))
            except Exception:
                doc = _default_document()
        else:
            doc = _default_document()

        if "walmai" not in doc:
            doc.add("walmai", tomlkit.table())
        walmai_tbl = doc["walmai"]
        walmai_tbl["ai_name"] = cfg.ai_name or ""
        walmai_tbl["name_locked"] = cfg.name_locked
        walmai_tbl["theme"] = cfg.theme if cfg.theme in ("dark", "light", "system") else "dark"

        if "voice" not in doc:
            doc.add("voice", tomlkit.table())
        voice_tbl = doc["voice"]
        voice_tbl["tts_voice"] = cfg.voice.tts_voice
        voice_tbl["pitch"] = cfg.voice.pitch
        voice_tbl["rate"] = cfg.voice.rate
        voice_tbl["language"] = cfg.voice.language
        voice_tbl["fx"] = cfg.voice.fx
        voice_tbl["stt_model"] = cfg.voice.stt_model
        voice_tbl["tts_backend"] = cfg.voice.tts_backend
        voice_tbl["stt_backend"] = cfg.voice.stt_backend
        voice_tbl["voicestudio_url"] = cfg.voice.voicestudio_url

        if "desktop" not in doc:
            doc.add("desktop", tomlkit.table())
        desktop_tbl = doc["desktop"]
        desktop_tbl["orb_color"] = cfg.desktop.orb_color
        desktop_tbl["autostart"] = cfg.desktop.autostart

        if "server" not in doc:
            doc.add("server", tomlkit.table())
        server_tbl = doc["server"]
        server_tbl["host"] = cfg.server.host
        server_tbl["port"] = cfg.server.port
        server_tbl["hud_port"] = cfg.server.hud_port

        tmp = path.with_suffix(".toml.tmp")
        tmp.write_text(tomlkit.dumps(doc), encoding="utf-8")
        os.replace(tmp, path)


def set_ai_name(name: str) -> WalmAIConfig:
    """Set the AI name (the branding heart of WalmAI) and persist it."""
    cfg = load_config()
    cfg.ai_name = name
    cfg.name_locked = True
    save_config(cfg)
    return cfg


def get_ai_name() -> str:
    """Current AI name, or the neutral default before first-run setup."""
    name = load_config().ai_name
    return name if name else DEFAULT_AI_NAME
