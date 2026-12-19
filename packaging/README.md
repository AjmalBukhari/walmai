# WalmAI desktop .exe — build & install

This folder holds everything needed to turn the WalmAI source tree into a
Windows desktop application: a frozen `WalmAI.exe` and an installer.

## What gets built

| Artifact | Where | What it is |
|---|---|---|
| `WalmAI.exe` (+ `_internal\`) | `build\exe\WalmAI\` | The frozen app (PyInstaller **onedir**): Python runtime, the OpenJarvis brain, voice/vision engines, the orb, the tray, and the **built** React UI. |
| `WalmAI-Setup-<ver>.exe` | `<repo>\releases\` | The installer (Inno Setup) — installs to `Program Files\WalmAI`, adds Start-menu + desktop shortcuts. |
| `WalmAI-<ver>-portable.zip` | `<repo>\releases\` | Fallback when Inno Setup is absent: extract anywhere, run `WalmAI.exe`. |

## How the exe works

The app is a **Python API server + a React UI + a pywebview desktop shell**.
For the frozen build:

1. **The UI is served by the API server itself.** `serve_cmd.mount_frontend()`
   mounts the pre-built `frontend/dist` at `/`, so there is **no Node/Vite
   process** to bundle. The window and the API share one origin, so the
   frontend's same-origin `getBase()` just works.
2. **The exe re-launches itself for the server.** A frozen interpreter cannot
   run `python -m walmai`, so `services.server_command()` starts
   `WalmAI.exe --walmai-serve --port N`. `frozen_main.py` dispatches on that
   flag: `--walmai-serve` runs the API server, otherwise the desktop shell.
3. **Models are not bundled.** Whisper STT, wake-word and vision models
   download on first use, keeping the installer manageable. Everything that
   ships in the box works offline.
4. **Updates arrive as a new installer.** The source-checkout updater swaps
   Python files over the repo — that makes no sense for a compiled bundle.
   An installed (frozen) build still *checks* for new versions, but apply
   honestly reports "download the latest installer" instead of writing source
   files into the install directory.
5. **MCP hosts use the exe flag.** `walmai mcp --print-config` emits
   `WalmAI.exe --walmai-mcp` for installed builds (no console script or
   `-m` module path exists there); source checkouts keep the usual command.

## Build it

From the repo root, with the project venv populated (`uv sync --extra dev
--extra wakeword --group native`) and Node.js installed:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build-desktop-exe.ps1
```

The script: builds the frontend (`vite build`) -> freezes with PyInstaller
(`packaging\walmai.spec`) -> wraps with Inno Setup (`packaging\walmai-setup.iss`)
or zips a portable build. PyInstaller is installed on first run; Inno Setup 6
is optional (a portable zip is produced without it).

> **Keep `scripts\*.ps1` pure ASCII.** Windows PowerShell 5.1 reads `.ps1` as
> ANSI; a UTF-8 em dash decodes to a smart-quote byte and breaks parsing.

## Install / uninstall

Run `WalmAI-Setup-<ver>.exe` on any Windows 10/11 PC. The **Microsoft Edge
WebView2 Runtime** is required to render the window (ships with Windows 10/11;
the installer warns if it is missing). Uninstall from *Settings -> Apps* or the
Start-menu shortcut. User data (config, memories, models, API keys) lives in
the state directory — `~\.walmai` by default, or wherever `WALMAI_HOME` points
(this machine: the project's `.walmai\` folder) — and is untouched by
install/uninstall.

## Files

- `walmai.spec` — PyInstaller build recipe (onedir, hidden imports, native
  payloads for onnxruntime / OpenCV / ctranslate2 / tokenizers / av / pythonnet).
- `walmai-setup.iss` — Inno Setup installer (per-user by default, WebView2 check).
- `..\scripts\build-desktop-exe.ps1` — the one-command pipeline.