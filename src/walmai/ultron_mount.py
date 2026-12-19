"""Compatibility stub.

WalmAI is fully independent and does not mount external router packs.
This module remains only so older imports do not fail.
"""

from __future__ import annotations

from pathlib import Path


_mounted: list[str] = []
_failed: list[tuple[str, str]] = []


def find_legacy_src() -> Path | None:
    return None


def ensure_on_path() -> Path | None:
    return None


def mount(app, *, with_agent_manager: bool = True) -> list[str]:
    _mounted.clear()
    _failed.clear()
    return []


def status() -> dict:
    return {"mounted": list(_mounted), "failed": list(_failed), "source": None}
