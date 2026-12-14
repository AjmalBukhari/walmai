"""Hotkeys module tests — combo parsing and key-identity folding (no real hook
required for the logic tests; the listener test skips when pynput is absent)."""

from __future__ import annotations

import time

import pytest

from walmai import hotkeys


class TestParseCombo:
    def test_default_combo(self):
        mods, main = hotkeys.parse_combo("<ctrl>+<alt>+w")
        assert mods == {"ctrl", "alt"}
        assert main == "w"

    def test_single_key(self):
        mods, main = hotkeys.parse_combo("<f5>")
        assert mods == set()
        assert main == "f5"

    def test_shift_letter(self):
        mods, main = hotkeys.parse_combo("<shift>+<ctrl>+k")
        assert mods == {"shift", "ctrl"}
        assert main == "k"

    def test_win_variant(self):
        mods, _ = hotkeys.parse_combo("<win>+<ctrl>+e")
        assert mods == {"win", "ctrl"}

    def test_empty(self):
        mods, main = hotkeys.parse_combo("")
        assert mods == set()
        assert main == ""


class FakeKey:
    """Mimics a pynput key object with a vk attribute."""

    def __init__(self, vk: int):
        self.vk = vk

    def __str__(self) -> str:
        return f"<{self.vk}>"


class NamedKey:
    """Mimics pynput's named keys (Key.ctrl_l etc.)."""

    def __init__(self, name: str):
        self._name = name

    def __str__(self) -> str:
        return f"Key.{self._name}"


class TestKeyId:
    def test_vk_control_variants_fold(self):
        # Windows reports VK_CONTROL (0x11), VK_LCONTROL (0xA2), VK_RCONTROL (0xA3)
        for vk in (0x11, 0xA2, 0xA3):
            assert hotkeys._key_id(FakeKey(vk)) == "ctrl"

    def test_vk_alt_variants_fold(self):
        for vk in (0x12, 0xA4, 0xA5):
            assert hotkeys._key_id(FakeKey(vk)) == "alt"

    def test_vk_shift_variants_fold(self):
        for vk in (0x10, 0xA0, 0xA1):
            assert hotkeys._key_id(FakeKey(vk)) == "shift"

    def test_vk_letter(self):
        assert hotkeys._key_id(FakeKey(0x57)) == "w"  # VK 'W' = 87
        assert hotkeys._key_id(FakeKey(0x41)) == "a"

    def test_vk_fkey(self):
        assert hotkeys._key_id(FakeKey(0x74)) == "f5"  # VK F5 = 116

    def test_named_keys(self):
        assert hotkeys._key_id(NamedKey("ctrl_l")) == "ctrl"
        assert hotkeys._key_id(NamedKey("ctrl_r")) == "ctrl"
        assert hotkeys._key_id(NamedKey("alt_gr")) == "alt"
        assert hotkeys._key_id(NamedKey("shift_l")) == "shift"
        assert hotkeys._key_id(NamedKey("cmd")) == "win"
        assert hotkeys._key_id(NamedKey("f5")) == "f5"

    def test_char_key(self):
        assert hotkeys._key_id("W") == "w"
        assert hotkeys._key_id("5") == "5"

    def test_angle_bracket_vk(self):
        # injected synthetic keys can arrive as '<87>' strings
        assert hotkeys._key_id("<87>") == "w"
        assert hotkeys._key_id("<162>") == "ctrl"


class TestComboValidation:
    @pytest.mark.parametrize(
        "combo",
        ["<ctrl>+<alt>+w", "<ctrl>+<alt>+f12", "<shift>+k", "<ctrl>+<alt>+9", "f5", "<win>+<ctrl>+e"],
    )
    def test_valid_combos(self, combo):
        ok, reason = hotkeys.validate_combo(combo)
        assert ok, reason

    @pytest.mark.parametrize("combo", ["", "+++", "<ctrl>+", "<ctrl>+<bogus key>!"])
    def test_invalid_combos(self, combo):
        ok, _reason = hotkeys.validate_combo(combo)
        assert not ok

    def test_set_combo_validates(self):
        with pytest.raises(ValueError):
            hotkeys.set_combo("<ctrl>+")

    def test_set_combo_while_stopped_only_validates(self):
        # not running -> no restart, status stays stopped
        hotkeys.stop()
        st = hotkeys.set_combo("<ctrl>+<alt>+m")
        assert st["running"] is False


class TestListener:
    def test_start_stop_status(self):
        if not hotkeys.available():
            pytest.skip("pynput not installed")
        fired = []
        st = hotkeys.start(on_activate=lambda: fired.append(time.time()))
        assert st["running"], st
        assert st["error"] == ""
        try:
            st2 = hotkeys.status()
            assert st2["running"] is True
            assert st2["hotkey"] == hotkeys.DEFAULT_HOTKEY
            assert st2["available"] is True
            # idempotent start
            st3 = hotkeys.start(on_activate=lambda: None)
            assert st3["running"] is True
        finally:
            hotkeys.stop()
        assert hotkeys.status()["running"] is False
        # idempotent stop
        hotkeys.stop()
        assert hotkeys.status()["running"] is False

    def test_start_without_callback(self):
        if not hotkeys.available():
            pytest.skip("pynput not installed")
        st = hotkeys.start(on_activate=None)
        try:
            assert st["running"], st
        finally:
            hotkeys.stop()
        assert hotkeys.status()["running"] is False

    def test_custom_combo_status(self):
        if not hotkeys.available():
            pytest.skip("pynput not installed")
        st = hotkeys.start(on_activate=None, hotkey="<ctrl>+<shift>+k")
        try:
            assert st["running"], st
            assert st["hotkey"] == "<ctrl>+<shift>+k"
        finally:
            hotkeys.stop()