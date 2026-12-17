"""WalmAI — a personal voice AI assistant.

The combination that makes WalmAI, WalmAI:

* **OpenJarvis** (Stanford) supplies the brain: inference engines, agents,
  memory, tools, skills, telemetry, evals — consumed as a path dependency.
* **OpenUltron** supplies the voice pattern: wake-word/STT/TTS pipeline,
  floating orb + tray desktop shell, metallic voice FX.
* **WalmAI** adds what ties it together for *you*: the first-run AI-name
  setup flow (``branding.py``) so the assistant answers to **your** name
  everywhere — CLI, voice, HUD, tray — plus the desktop/mobile packaging.

Entry points
------------
* ``walmai``            — CLI (bare command = chat, first run = name setup)
* ``python -m walmai``  — same CLI
* ``pythonw -m walmai.desktop`` — desktop shell (tray + orb)
"""

from walmai.config import DEFAULT_AI_NAME  # noqa: F401

__version__ = "0.14.2"

__all__ = ["__version__", "DEFAULT_AI_NAME"]
