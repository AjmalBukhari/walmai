"""WalmAI branding — the single source of truth for the AI's name.

The WalmAI flow: on first start the user picks the AI's name (e.g. "Jarivs").
From then on *every* user-facing string flows through this module, so the name
replaces "WalmAI" everywhere at once:

* CLI prompts, greetings, status output
* TTS voice lines ("I am {name}...")
* The chat persona / system prompt
* The HUD/frontend (via ``GET /v1/walmai/branding``)
* The desktop tray tooltip and orb title

Templates use ``{name}`` (lowercase), ``{Name}`` (title case) and
``{NAME}`` (upper case) placeholders.
"""

from __future__ import annotations

import re

from walmai import config as _config
from walmai.config import DEFAULT_AI_NAME

_PLACEHOLDER = re.compile(r"\{(name|Name|NAME)\}")

#: The neutral pre-setup name (re-exported for routes/UI).
DEFAULT_NAME = DEFAULT_AI_NAME

# ---------------------------------------------------------------------------
# Name access
# ---------------------------------------------------------------------------


def get_name() -> str:
    """The user-chosen AI name (falls back to ``WalmAI`` pre-setup)."""
    return _config.get_ai_name()


def is_setup() -> bool:
    """True once the user has chosen their AI name."""
    return bool(_config.load_config().ai_name)


def set_name(name: str) -> str:
    """Validate + persist the new AI name. Returns the stored name."""
    cleaned = validate_name(name)
    _config.set_ai_name(cleaned)
    return cleaned


def validate_name(name: str) -> str:
    """Normalise and validate a candidate AI name.

    Rules: 1-24 chars, letters/digits/underscore/space/hyphen, must contain at
    least one letter. Empty input falls back to the default so the flow can
    never dead-end.
    """
    cleaned = (name or "").strip()
    if not cleaned:
        return DEFAULT_AI_NAME
    cleaned = re.sub(r"\s+", " ", cleaned)
    if len(cleaned) > 24:
        raise ValueError("Naam zyada lamba hai (max 24 characters).")
    if not re.search(r"[A-Za-z]", cleaned):
        raise ValueError("Naam mein kam se kam ek letter hona chahiye.")
    if not re.fullmatch(r"[A-Za-z0-9_ \-]+", cleaned):
        raise ValueError(
            "Naam mein sirf letters, numbers, space, '_' aur '-' allowed hain."
        )
    return cleaned


# ---------------------------------------------------------------------------
# Template application
# ---------------------------------------------------------------------------


def apply(template: str, *, name: str | None = None) -> str:
    """Replace ``{name}`` / ``{Name}`` / ``{NAME}`` in *template*."""
    n = name if name is not None else get_name()
    return _PLACEHOLDER.sub(lambda m: _case(m.group(1), n), template)


def _case(spec: str, name: str) -> str:
    if spec == "NAME":
        return name.upper()
    if spec == "Name":
        return name[:1].upper() + name[1:]
    return name


# ---------------------------------------------------------------------------
# The string catalogue — everything the UI/voice ever says
# ---------------------------------------------------------------------------


def ui_strings() -> dict[str, str]:
    """All user-facing strings with the current AI name applied."""
    n = get_name()
    return {
        "name": n,
        "is_default_name": n == DEFAULT_AI_NAME,
        "app_title": apply("WalmAI — {Name}, aapka personal AI"),
        "greeting": apply("Namaste! Main {name} hoon. Bataiye kya madad karun?"),
        "greeting_en": apply("Hello! I am {name}, your personal AI assistant."),
        "first_run_prompt": apply("{Name} ka naam setup kar rahe hain..."),
        "name_prompt": apply("Apne AI ka naam kya rakhein? (abhi: {name})"),
        "name_saved": apply("{Name} set ho gaya! Ab har jagah sirf {name}."),
        "tts_intro": apply("Main {name} hoon. Aapka personal AI assistant."),
        "tts_listening": apply("Sun raha hoon..."),
        "tts_thinking": apply("Soch raha hoon..."),
        "placeholder": apply("{name} se baat karein..."),
        "sidebar_title": apply("{Name} Assistant"),
        "tray_tooltip": apply("{Name} — personal AI"),
        "orb_title": apply("{Name}"),
        "wake_phrase": apply("{name}"),
        "status_running": apply("{name} chal raha hai"),
        "status_stopped": apply("{name} band hai"),
    }


def branding_payload() -> dict:
    """Everything the frontend needs to brand itself as the user's AI."""
    from walmai import __version__

    strings = ui_strings()
    strings["version"] = __version__
    strings["persona_system_prompt"] = persona_system_prompt()
    return strings


# ---------------------------------------------------------------------------
# Persona / prompts
# ---------------------------------------------------------------------------


def persona_system_prompt() -> str:
    """System prompt that gives the model its identity."""
    n = get_name()
    return (
        f"You are {n}, a personal AI assistant running locally on the user's own "
        "device. You are helpful, concise, and privacy-preserving. "
        f"When the user asks for your name, say you are {n}. "
        "Answer in the same language the user writes in (Hindi/Urdu Roman script "
        "or English, as they use)."
    )


def tts_line(text: str, *, name_it: bool = False) -> str:
    """Prepare *text* for speech; optionally prefix the AI name."""
    text = apply(text)
    if name_it:
        return f"{get_name()} {text}" if text else ui_strings()["tts_intro"]
    return text
