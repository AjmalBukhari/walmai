"""WalmAI - a personal local-first AI assistant.

WalmAI provides:
* A local AI assistant with chat, voice, and desktop/mobile UI.
* First-run name setup so the assistant answers to your chosen name everywhere.
* Local configuration, voice pipeline, automation, and packaging.

Entry points
------------
* ``walmai``                  - CLI (bare command = chat, first run = name setup)
* ``python -m walmai``        - same CLI
* ``pythonw -m walmai.desktop`` - desktop shell (tray + orb)
"""

from walmai.config import DEFAULT_AI_NAME  # noqa: F401

__version__ = "0.17.3"

__all__ = ["__version__", "DEFAULT_AI_NAME"]
