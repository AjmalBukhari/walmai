# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the WalmAI desktop .exe (onedir).

Build (from the repo root, with the project venv active):

    pyinstaller packaging/walmai.spec --noconfirm --distpath build/exe

Produces ``build/exe/WalmAI/WalmAI.exe`` plus its ``_internal`` bundle. The
Inno Setup script (packaging/walmai-setup.iss) wraps that folder into
``WalmAI-Setup-<ver>.exe``.

Design notes
------------
* ONEDIR (not onefile): the stack carries heavy native libraries (onnxruntime,
  OpenCV, ctranslate2/faster-whisper, tokenizers, av, pythonnet/clr). Onedir
  keeps those DLLs beside the exe — far more reliable to load and fast to
  start; onefile re-extracts gigabytes to a temp dir on every launch.
* The UI is the *built* React app (frontend/dist), served by the API server
  itself (serve_cmd.mount_frontend) — no Node/Vite is bundled.
* Models (whisper STT, wake-word, vision) are NOT bundled: they download on
  first use, keeping the installer manageable. Offline-first stays intact for
  everything that ships in the box.
"""

import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

repo = os.path.abspath(os.path.join(SPECPATH, os.pardir))
src = os.path.join(repo, "src")
dist_ui = os.path.join(repo, "frontend", "dist")
entry = os.path.join(src, "walmai", "frozen_main.py")

# --- hidden imports -------------------------------------------------------
hiddenimports = []
for pkg in ("walmai", "openjarvis"):
    try:
        hiddenimports += collect_submodules(pkg)
    except Exception:
        pass
# Native / extension / dynamically-imported modules the analysis cannot see.
hiddenimports += [
    "openjarvis_rust",
    "uvicorn",
    "fastapi",
    "python_multipart",
    "multipart",
    # pythonnet (pywebview's Edge Chromium backend on Windows)
    "clr",
    "pythonnet",
    "System",
    # pywebview + tray + orb. NOTE: the module name is ``webview`` —
    # "pywebview" is only the distribution name (hidden imports need the
    # module name, else PyInstaller logs "Hidden import not found").
    "webview",
    "pystray",
    "PIL",
    "pynput",
    # voice / vision / inference engines
    "edge_tts",
    "faster_whisper",
    "ctranslate2",
    "tokenizers",
    "av",
    "sounddevice",
    "soundfile",
    "cv2",
    "onnxruntime",
    "numpy",
    "scipy",
]

# --- data files + native binaries ----------------------------------------
datas = []
binaries = []
if os.path.isdir(dist_ui):
    datas.append((dist_ui, "frontend/dist"))

# Native payloads for the heavy packages (DLLs + package data).
for pkg in (
    "onnxruntime", "cv2", "scipy", "numpy", "ctranslate2",
    "tokenizers", "av", "sounddevice", "soundfile", "PIL", "webview",
    "pythonnet", "openjarvis", "openjarvis_rust",
):
    try:
        datas += collect_data_files(pkg)
    except Exception:
        pass
    try:
        binaries += collect_dynamic_libs(pkg)
    except Exception:
        pass

# --- icon (optional) ------------------------------------------------------
icon = None
for cand in (
    os.path.join(repo, "packaging", "walmai.ico"),
    os.path.join(repo, "frontend", "public", "favicon.ico"),
):
    if os.path.isfile(cand):
        icon = cand
        break

a = Analysis(
    [entry],
    pathex=[src],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # NOTE: tkinter stays IN — the orb overlay (orb_widget) is tkinter-based.
    excludes=["matplotlib", "PyQt5", "PySide6", "notebook", "IPython"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="WalmAI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # GUI app — no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="WalmAI",
)