"""Shared fixtures: every test runs against an isolated ~/.walmai (WALMAI_HOME)."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Point WalmAI state at a temp dir for every test."""
    monkeypatch.setenv("WALMAI_HOME", str(tmp_path / "walmai-home"))
    monkeypatch.delenv("WALMAI_AI_NAME", raising=False)
    yield
