"""Desktop window chrome: the HWND bridge must survive pythonnet's IntPtr.

``int(IntPtr)`` raises TypeError — that silently killed drag/minimize/maximize
(every caller swallows exceptions), so the conversion is pinned by a test.
"""

from __future__ import annotations

import ctypes

import pytest

from walmai.desktop import _WindowApi


class _FakeIntPtr:
    """Mimics pythonnet's IntPtr: only ToInt64() works, int() raises."""

    def __init__(self, value: int) -> None:
        self._value = value

    def ToInt64(self) -> int:
        return self._value

    def __int__(self) -> int:  # pragma: no cover - must NOT be relied on
        raise TypeError("int() argument must be ... not 'IntPtr'")


class _FakeNative:
    def __init__(self, handle) -> None:
        self.Handle = handle


class _FakeWin:
    def __init__(self, native) -> None:
        self.native = native


def test_hwnd_converts_intptr():
    assert _WindowApi._hwnd(_FakeWin(_FakeNative(_FakeIntPtr(4392664)))) == 4392664


def test_hwnd_plain_int_passthrough():
    assert _WindowApi._hwnd(_FakeWin(_FakeNative(999))) == 999


def test_hwnd_missing_native_is_zero():
    assert _WindowApi._hwnd(object()) == 0
    assert _WindowApi._hwnd(_FakeWin(None)) == 0


def test_hwnd_real_ctypes_intptr():
    # A genuine ctypes pointer also converts (c_void_p has no ToInt64 -> int() path)
    ptr = ctypes.c_void_p(1234)
    assert _WindowApi._hwnd(_FakeWin(_FakeNative(ptr.value))) == 1234


def test_window_api_methods_fail_silently_without_window():
    api = _WindowApi([])
    # No window attached: every method must degrade, never raise.
    api.win_minimize()
    api.win_maximize()
    api.win_close()
    assert api.win_is_maximized() is False