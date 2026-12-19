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
    hotkey: str = "<ctrl>+<alt>+w"  # global activate combo (pynput syntax)
    orb_click_through: bool = False  # DeskDive HUD port: clicks pass through the orb to the desktop
    conversation_screen: bool = False  # screen-aware conversation turns (foreground + cursor + screenshot)
    always_listening: bool = True  # mic stays hot: the conversation loop auto-starts at boot and
    # auto-recovers after failures (DeskDive-style voice-first mode). A deliberate stop
    # (stop phrase / tray / API) is respected until the user starts it again.


@dataclass
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8000
    hud_port: int = 5173


@dataclass
class SystemConfig:
    """OS-level control (mouse/keyboard/screen). Opt-in, audited."""

    access_enabled: bool = False  # master switch for system control endpoints


@dataclass
class InferenceConfig:
    """Custom inference endpoint overrides (llama.cpp first)."""

    llamacpp_host: str = ""  # custom llama.cpp base URL ("" = engine default)
    llamacpp_api_key: str = ""  # Bearer key for the llama.cpp endpoint
    provider: str = ""  # engine/provider key the user picked ("" = auto-discover)
    model: str = ""  # model the user picked ("" = engine default)
    base_url: str = ""  # provider base URL for the picked provider ("" = SDK default)
    api_key: str = ""  # provider API key for the picked provider ("" = env/default)


@dataclass
class SkillsConfig:
    """SKILL.md library roots + user-activated skills.

    ``library_dirs`` holds extra roots scanned by the skills library (the
    Walmind-Chat library, caveman skills, anything the user points at).
    ``active`` lists skill names whose content is injected into the persona.
    ``auto_inject`` turns on per-query skill injection: every chat message
    searches the library index for the most relevant SKILL.md files and
    appends their guidance to the request as an internal reference. It is
    deliberately safe — no agent loop, no model function-calling, and the
    streaming response is untouched.
    """

    library_dirs: list[str] = field(default_factory=list)
    active: list[str] = field(default_factory=list)
    auto_inject: bool = True
    auto_inject_max: int = 3
    auto_inject_max_chars: int = 6000


@dataclass
class TokenSaverConfig:
    """Token-saving integrations (RTK / caveman-style voice)."""

    rtk_enabled: bool = False
    caveman_mode: bool = False


@dataclass
class UpdateConfig:
    """Self-update from the GitHub repo the user pushes to.

    ``repo`` is ``owner/repo``; empty means auto-detect from the install's
    ``git remote origin``. The updater only ever replaces CODE files —
    ``~/.walmai`` (config, models, telemetry), ``.venv`` and build caches are
    protected, and every apply keeps a backup for rollback.
    """

    repo: str = ""
    auto_apply: bool = True  # download + apply + restart automatically when a newer release shows up
    check_interval_min: int = 30


@dataclass
class WalmAIConfig:
    ai_name: str | None = None  # None => first-run setup required
    name_locked: bool = False  # user confirmed the name on purpose
    theme: str = "dark"  # identity: "dark" | "light" | "system"
    voice: VoiceConfig = field(default_factory=VoiceConfig)
    desktop: DesktopConfig = field(default_factory=DesktopConfig)
    server: ServerConfig = field(default_factory=ServerConfig)
    system: SystemConfig = field(default_factory=SystemConfig)
    inference: InferenceConfig = field(default_factory=InferenceConfig)
    skills: SkillsConfig = field(default_factory=SkillsConfig)
    token_saver: TokenSaverConfig = field(default_factory=TokenSaverConfig)
    update: UpdateConfig = field(default_factory=UpdateConfig)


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
    desktop.add(tomlkit.comment("global activate hotkey (pynput syntax: <ctrl>+<alt>+w)"))
    desktop.add("hotkey", "<ctrl>+<alt>+w")
    desktop.add(tomlkit.comment("mouse clicks pass through the orb to the desktop (DeskDive HUD exclusion)"))
    desktop.add("orb_click_through", False)
    desktop.add(tomlkit.comment("screen-aware conversation turns (foreground + cursor + screenshot per turn)"))
    desktop.add("conversation_screen", False)
    doc.add("desktop", desktop)

    server = tomlkit.table()
    server.add("host", "127.0.0.1")
    server.add("port", 8000)
    server.add("hud_port", 5173)
    doc.add("server", server)

    system = tomlkit.table()
    system.add(tomlkit.comment("master switch for OS control (mouse/keyboard/screen); opt-in, audited"))
    system.add("access_enabled", False)
    doc.add("system", system)

    inference = tomlkit.table()
    inference.add(tomlkit.comment("custom llama.cpp endpoint (host + Bearer API key); empty = engine default"))
    inference.add("llamacpp_host", "")
    inference.add("llamacpp_api_key", "")
    inference.add(tomlkit.comment("engine/provider key the user picked in Settings; empty = auto-discover"))
    inference.add("provider", "")
    inference.add(tomlkit.comment("model the user picked; empty = engine default (never silently substituted)"))
    inference.add("model", "")
    doc.add("inference", inference)

    skills = tomlkit.table()
    skills.add(tomlkit.comment("extra SKILL.md library roots scanned by the skills library"))
    skills.add("library_dirs", tomlkit.array())
    skills.add(tomlkit.comment("skill names activated into the persona system prompt"))
    skills.add("active", tomlkit.array())
    skills.add(
        tomlkit.comment(
            "per-query skill auto-injection: search the library for the most "
            "relevant SKILL.md files and append their guidance to each chat request"
        )
    )
    skills.add("auto_inject", True)
    skills.add("auto_inject_max", 3)
    skills.add("auto_inject_max_chars", 6000)
    doc.add("skills", skills)

    token_saver = tomlkit.table()
    token_saver.add("rtk_enabled", False)
    token_saver.add("caveman_mode", False)
    doc.add("token_saver", token_saver)

    update = tomlkit.table()
    update.add(tomlkit.comment("GitHub repo (owner/repo) the updater checks; empty = auto-detect from git remote origin"))
    update.add("repo", "")
    update.add(tomlkit.comment("download + apply + restart automatically when a newer release shows up"))
    update.add("auto_apply", True)
    update.add(tomlkit.comment("minutes between update checks"))
    update.add("check_interval_min", 30)
    doc.add("update", update)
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
                hotkey=str(desktop_tbl.get("hotkey", desktop.hotkey)),
                orb_click_through=bool(desktop_tbl.get("orb_click_through", False)),
                conversation_screen=bool(desktop_tbl.get("conversation_screen", False)),
            )

        server_tbl = raw.get("server", None)
        server = ServerConfig()
        if server_tbl is not None:
            server = ServerConfig(
                host=str(server_tbl.get("host", server.host)),
                port=int(server_tbl.get("port", server.port)),
                hud_port=int(server_tbl.get("hud_port", server.hud_port)),
            )

        system = SystemConfig()
        system_tbl = raw.get("system", None)
        if system_tbl is not None:
            system = SystemConfig(access_enabled=bool(system_tbl.get("access_enabled", False)))

        inference = InferenceConfig()
        inference_tbl = raw.get("inference", None)
        if inference_tbl is not None:
            inference = InferenceConfig(
                llamacpp_host=str(inference_tbl.get("llamacpp_host", "")),
                llamacpp_api_key=str(inference_tbl.get("llamacpp_api_key", "")),
                provider=str(inference_tbl.get("provider", "")),
                model=str(inference_tbl.get("model", "")),
                base_url=str(inference_tbl.get("base_url", "")),
                api_key=str(inference_tbl.get("api_key", "")),
            )

        skills = SkillsConfig()
        skills_tbl = raw.get("skills", None)
        if skills_tbl is not None:
            lib_dirs = skills_tbl.get("library_dirs", None)
            active = skills_tbl.get("active", None)
            auto_inject = skills_tbl.get("auto_inject", None)
            auto_max = skills_tbl.get("auto_inject_max", None)
            auto_chars = skills_tbl.get("auto_inject_max_chars", None)
            skills = SkillsConfig(
                library_dirs=[str(d) for d in lib_dirs] if lib_dirs is not None else [],
                active=[str(s) for s in active] if active is not None else [],
                auto_inject=True if auto_inject is None else bool(auto_inject),
                auto_inject_max=3 if auto_max is None else int(auto_max),
                auto_inject_max_chars=6000 if auto_chars is None else int(auto_chars),
            )

        token_saver = TokenSaverConfig()
        ts_tbl = raw.get("token_saver", None)
        if ts_tbl is not None:
            token_saver = TokenSaverConfig(
                rtk_enabled=bool(ts_tbl.get("rtk_enabled", False)),
                caveman_mode=bool(ts_tbl.get("caveman_mode", False)),
            )

        update = UpdateConfig()
        up_tbl = raw.get("update", None)
        if up_tbl is not None:
            update = UpdateConfig(
                repo=str(up_tbl.get("repo", "")),
                auto_apply=bool(up_tbl.get("auto_apply", True)),
                check_interval_min=int(up_tbl.get("check_interval_min", 30)),
            )

        return WalmAIConfig(
            ai_name=ai_name, name_locked=name_locked, theme=theme,
            voice=voice, desktop=desktop, server=server,
            system=system, inference=inference, skills=skills,
            token_saver=token_saver, update=update,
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
        desktop_tbl["hotkey"] = cfg.desktop.hotkey
        desktop_tbl["orb_click_through"] = cfg.desktop.orb_click_through
        desktop_tbl["conversation_screen"] = cfg.desktop.conversation_screen

        if "server" not in doc:
            doc.add("server", tomlkit.table())
        server_tbl = doc["server"]
        server_tbl["host"] = cfg.server.host
        server_tbl["port"] = cfg.server.port
        server_tbl["hud_port"] = cfg.server.hud_port

        if "system" not in doc:
            doc.add("system", tomlkit.table())
        doc["system"]["access_enabled"] = cfg.system.access_enabled

        if "inference" not in doc:
            doc.add("inference", tomlkit.table())
        inf_tbl = doc["inference"]
        inf_tbl["llamacpp_host"] = cfg.inference.llamacpp_host
        inf_tbl["llamacpp_api_key"] = cfg.inference.llamacpp_api_key
        inf_tbl["provider"] = cfg.inference.provider
        inf_tbl["model"] = cfg.inference.model
        inf_tbl["base_url"] = cfg.inference.base_url
        inf_tbl["api_key"] = cfg.inference.api_key

        if "skills" not in doc:
            doc.add("skills", tomlkit.table())
        sk_tbl = doc["skills"]
        sk_tbl["library_dirs"] = list(cfg.skills.library_dirs)
        sk_tbl["active"] = list(cfg.skills.active)
        sk_tbl["auto_inject"] = bool(cfg.skills.auto_inject)
        sk_tbl["auto_inject_max"] = int(cfg.skills.auto_inject_max)
        sk_tbl["auto_inject_max_chars"] = int(cfg.skills.auto_inject_max_chars)

        if "token_saver" not in doc:
            doc.add("token_saver", tomlkit.table())
        ts_tbl = doc["token_saver"]
        ts_tbl["rtk_enabled"] = cfg.token_saver.rtk_enabled
        ts_tbl["caveman_mode"] = cfg.token_saver.caveman_mode

        if "update" not in doc:
            doc.add("update", tomlkit.table())
        up_tbl = doc["update"]
        up_tbl["repo"] = cfg.update.repo
        up_tbl["auto_apply"] = cfg.update.auto_apply
        up_tbl["check_interval_min"] = cfg.update.check_interval_min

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
