"""Orb state bridge (spec 004): set/get, validation, stale auto-idle."""

from __future__ import annotations

import json
import time

from walmai import orb_state


def test_set_get_roundtrip():
    orb_state.set_state("thinking")
    assert orb_state.get_state() == "thinking"
    orb_state.set_state("speaking")
    assert orb_state.get_state() == "speaking"
    orb_state.set_state("idle")
    assert orb_state.get_state() == "idle"


def test_invalid_state_is_ignored():
    orb_state.set_state("idle")
    orb_state.set_state("bogus-state")
    assert orb_state.get_state() == "idle"


def test_stale_active_state_degrades_to_idle():
    p = orb_state._path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps({"state": "speaking", "ts": time.time() - 300}), encoding="utf-8"
    )
    assert orb_state.get_state() == "idle"
    # fresh active state stays active
    orb_state.set_state("hearing")
    assert orb_state.get_state() == "hearing"


def test_missing_file_is_idle():
    orb_state._path().unlink(missing_ok=True)
    assert orb_state.get_state() == "idle"