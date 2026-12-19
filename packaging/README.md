# WalmAI Packaging

This folder contains Windows packaging assets for WalmAI.

## Outputs

- `build\exe\WalmAI\` - PyInstaller onedir build
- `WalmAI-Setup-<version>.exe` - Inno Setup installer

## Build

```powershell
cd walmai
.\scripts\build-release.ps1
```

The build bundles the WalmAI backend, built frontend (`frontend/dist`), and runtime assets.
