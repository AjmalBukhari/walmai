"""WalmAI self-update — the updater behind Settings and ``walmai update``.

Channel: the GitHub repo the user pushes to (``update.repo``, or auto-detected
from ``git remote origin``). A new tag/release means a new version; the
updater downloads the archive, validates it, swaps ONLY code files over the
install (``~/.walmai`` state, ``.venv`` and build caches are protected),
re-syncs dependencies, self-checks the swapped tree, and keeps a backup so a
bad release rolls back instead of bricking the install.

Everything here is pure functions over explicit paths — the desktop shell's
worker thread, the HTTP routes and the CLI all share this one implementation.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

import httpx

from walmai import __version__

#: Install root (…/walmai) — update_cmd.py lives in <root>/src/walmai/.
INSTALL_ROOT = Path(__file__).resolve().parents[2]

#: Path components the updater never replaces (venv, git, caches, build output).
PROTECTED_PARTS = {".venv", ".git", "node_modules", "__pycache__", ".gradle", "dist"}

UA = {"User-Agent": "WalmAI-updater", "Accept": "application/vnd.github+json"}


# --------------------------------------------------------------------- helpers

def _semver(tag: str) -> tuple[int, int, int]:
    """First x.y.z anywhere in the tag (handles ``v1.2.3``, ``desktop-v1.2.3``,
    ``release-1.2.3`` …). Tags without any version number sort as 0.0.0."""
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", tag or "")
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)  # type: ignore[return-value]


def resolve_repo(install_root: Path | None = None, configured: str = "") -> str:
    """``owner/repo`` from config, else from the install's git remote origin."""
    if configured.strip():
        return configured.strip()
    root = str(install_root or INSTALL_ROOT)
    try:
        url = subprocess.run(
            ["git", "-C", root, "remote", "get-url", "origin"],
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()
    except Exception:
        return ""
    m = re.search(r"github\.com[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url)
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def status_path() -> Path:
    from walmai.config import state_dir

    return state_dir() / "update-status.json"


def request_path() -> Path:
    from walmai.config import state_dir

    return state_dir() / "update-request.json"


def read_status() -> dict:
    try:
        return json.loads(status_path().read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_status(info: dict) -> None:
    try:
        status_path().parent.mkdir(parents=True, exist_ok=True)
        tmp = status_path().with_suffix(".json.tmp")
        tmp.write_text(json.dumps(info, indent=1), encoding="utf-8")
        tmp.replace(status_path())
    except Exception:
        pass


def record_check(info: dict) -> dict:
    """Store a fresh check result and return it.

    A check result is a COMPLETE snapshot: only ``last_action`` (the apply
    worker's history, written separately) survives from the previous status.
    Stale keys — an old ``assets`` list, an ``error`` from a previous failed
    check — are dropped, so the UI never shows leftovers next to fresh
    results.
    """
    import time as _time

    previous = read_status()
    merged = {k: previous[k] for k in ("last_action",) if k in previous}
    merged.update(info)
    merged["checked_at"] = _time.time()
    write_status(merged)
    return merged


def request_apply() -> None:
    """Queue an apply for the desktop worker (cross-process signal)."""
    try:
        request_path().parent.mkdir(parents=True, exist_ok=True)
        request_path().write_text(json.dumps({"action": "apply", "at": time.time()}), encoding="utf-8")
    except Exception:
        pass


def consume_request() -> dict | None:
    try:
        p = request_path()
        if not p.exists():
            return None
        req = json.loads(p.read_text(encoding="utf-8"))
        p.unlink(missing_ok=True)
        return req if isinstance(req, dict) else None
    except Exception:
        return None


# ----------------------------------------------------------------------- check

def check_update(repo: str, current: str = __version__, timeout: float = 15) -> dict:
    """Latest published version vs the installed one. Honest on every failure:
    no repo configured, offline, 404s and empty repos all say so plainly."""
    base = {"ok": False, "current": current, "latest": None, "available": False, "repo": repo}
    if not repo:
        return {**base, "error": "No update repo configured — set update.repo or add a git remote origin."}
    api = f"https://api.github.com/repos/{repo}"
    try:
        with httpx.Client(timeout=timeout, headers=UA) as c:
            r = c.get(f"{api}/releases/latest")
            if r.status_code == 200:
                data = r.json()
                tag = str(data.get("tag_name") or "")
                assets = [
                    str(a.get("browser_download_url"))
                    for a in data.get("assets", [])
                    if a.get("browser_download_url")
                ]
                return {
                    "ok": True, "repo": repo, "current": current, "latest": tag,
                    "available": bool(tag) and _semver(tag) > _semver(current),
                    "source": "release", "assets": assets,
                }
            if r.status_code == 404:
                # No release published yet — fall back to published tags.
                t = c.get(f"{api}/tags", params={"per_page": 30})
                t.raise_for_status()
                tags = [str(x.get("name")) for x in t.json() if x.get("name")]
                if not tags:
                    return {**base, "ok": True, "error": "No releases or tags published yet."}
                latest = max(tags, key=_semver)
                return {
                    "ok": True, "repo": repo, "current": current, "latest": latest,
                    "available": _semver(latest) > _semver(current),
                    "source": "tags", "assets": [],
                }
            return {**base, "error": f"GitHub API returned HTTP {r.status_code}."}
    except Exception as exc:
        return {**base, "error": f"Update check failed: {exc}"}


# -------------------------------------------------------------------- download

def download_update(repo: str, tag: str, assets: list[str] | None, dest: Path, timeout: float = 180) -> Path:
    """Prefer a published ``*-update.zip`` asset, else the tag's source archive."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    zips = [u for u in (assets or []) if u.lower().endswith(".zip")]
    preferred = [u for u in zips if "update" in u.lower()] or zips
    url = preferred[0] if preferred else f"https://codeload.github.com/{repo}/zip/refs/tags/{tag}"
    with httpx.Client(timeout=timeout, follow_redirects=True) as c:
        r = c.get(url)
        r.raise_for_status()
        dest.write_bytes(r.content)
    return dest


def extract_and_validate(zip_path: Path, workdir: Path, current: str = __version__) -> tuple[Path, str]:
    """Unpack and prove the archive really is a NEWER WalmAI tree.

    Returns ``(tree_root, new_version)``. Raises ValueError on anything that
    is not a WalmAI tree or not newer than what is installed.
    """
    workdir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        if not any(n.endswith("src/walmai/__init__.py") for n in names):
            raise ValueError("archive does not contain a WalmAI source tree (src/walmai/__init__.py missing)")
        z.extractall(workdir)
    # GitHub archives wrap everything in one top-level folder; a hand-made
    # update zip may not — find the tree root either way.
    root = workdir
    if not (root / "src" / "walmai" / "__init__.py").exists():
        # GitHub archives wrap everything in one top-level folder; a hand-made
        # update zip may not — descend only when that folder holds the tree.
        tops = [p for p in workdir.iterdir() if p.is_dir()]
        if len(tops) == 1 and (tops[0] / "src" / "walmai" / "__init__.py").exists():
            root = tops[0]
    init = root / "src" / "walmai" / "__init__.py"
    if not init.exists():
        raise ValueError("archive root has no src/walmai/__init__.py")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', init.read_text(encoding="utf-8"))
    new = m.group(1) if m else ""
    if not new or _semver(new) <= _semver(current):
        raise ValueError(f"archive version {new or '?'} is not newer than installed {current}")
    return root, new


# ----------------------------------------------------------------------- apply

def apply_files(staging_root: Path, install_root: Path, backup_root: Path | None = None) -> dict:
    """Swap code files over the install. Protected parts are never touched.

    Backs up *exactly* the files it is about to overwrite (single generation)
    so a bad release can be rolled back file-for-file. Files the archive adds
    that did not exist before are simply copied in — apply never deletes, so
    every pre-update file survives on disk and rollback always has something
    to restore.
    """
    # Pass 1: collect the non-protected files we will write.
    swaps: list[tuple[Path, Path]] = []  # (relative path, staging source)
    for path in staging_root.rglob("*"):
        rel = path.relative_to(staging_root)
        if any(part in PROTECTED_PARTS for part in rel.parts):
            continue
        if path.is_file():
            swaps.append((rel, path))

    # Pass 2: back up the current version of each file we are about to touch.
    backup: Path | None = None
    if backup_root is not None:
        backup = backup_root / time.strftime("%Y%m%d-%H%M%S")
        backup.mkdir(parents=True, exist_ok=True)
        for rel, _src in swaps:
            current = install_root / rel
            if current.is_file():
                target = backup / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(current, target)

    # Pass 3: write the new files.
    swapped = 0
    for rel, src in swaps:
        dst = install_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        swapped += 1
    return {"swapped": swapped, "backup": str(backup) if backup else None}


def rollback(install_root: Path, backup_root: Path) -> dict:
    """Restore the newest backup generation over the install (file-for-file)."""
    gens = sorted(p for p in backup_root.iterdir() if p.is_dir()) if backup_root.is_dir() else []
    if not gens:
        return {"ok": False, "error": "no backup generation found"}
    latest = gens[-1]
    restored = 0
    for path in latest.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(latest)
        dst = install_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dst)
        restored += 1
    return {"ok": True, "restored": restored, "from": str(latest)}


def finalize_update(
    install_root: Path,
    expected_version: str,
    run_uv_sync: bool = True,
    timeout: float = 600,
) -> dict:
    """Re-sync dependencies and prove the swapped tree imports at the new version."""
    if run_uv_sync:
        try:
            # --all-extras --all-groups, deliberately: a bare `uv sync` would
            # PRUNE the optional extras (wakeword, dev, voice-cloud) and the
            # `native` dependency group (openjarvis-rust — the native memory
            # extension) that the running app needs. Sync the full project
            # surface so an update never strips a working feature.
            r = subprocess.run(
                ["uv", "sync", "--all-extras", "--all-groups"],
                cwd=str(install_root), capture_output=True, text=True, timeout=timeout,
            )
            if r.returncode != 0:
                return {"ok": False, "error": f"uv sync failed: {(r.stderr or r.stdout)[-400:]}"}
        except FileNotFoundError:
            return {"ok": False, "error": "uv not on PATH — dependency sync skipped is unsafe; update aborted."}
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "uv sync timed out"}
    py = install_root / ".venv" / "Scripts" / "python.exe"
    if not py.exists():
        py = install_root / ".venv" / "bin" / "python"
    code = (
        "import sys; sys.path.insert(0, %r); import walmai; print(walmai.__version__)"
        % str(install_root / "src")
    )
    try:
        r = subprocess.run([str(py), "-c", code], capture_output=True, text=True, timeout=90)
    except Exception as exc:
        return {"ok": False, "error": f"self-check could not run: {exc}"}
    got = (r.stdout or "").strip().splitlines()[-1] if (r.stdout or "").strip() else ""
    if got != expected_version:
        return {
            "ok": False,
            "error": f"self-check: expected {expected_version}, got {got or (r.stderr or '')[-300:]}",
        }
    return {"ok": True, "version": got}


def backup_root() -> Path:
    from walmai.config import state_dir

    return state_dir() / "update-backup"


def updates_dir() -> Path:
    from walmai.config import state_dir

    return state_dir() / "updates"


# ---------------------------------------------------------------- one-shot flow

def perform_update(
    install_root: Path | None = None,
    log: Any = None,
    run_uv_sync: bool = True,
    current: str = __version__,
) -> dict:
    """check → download → validate → backup+swap → sync → self-check (→ rollback).

    Used by the CLI and by the desktop worker thread. Never touches the live
    process: the shell restarts its services afterwards.

    Frozen (installed) builds are different: the app ships as a compiled
    bundle with no source tree to swap over, so an update arrives as a NEW
    INSTALLER. The check still runs — Settings can then honestly point at the
    newer release — but apply refuses instead of scattering source files into
    the install directory.
    """
    if getattr(sys, "frozen", False):
        from walmai import config as wconfig

        cfg = wconfig.load_config()
        repo = resolve_repo(install_root, cfg.update.repo)
        info = check_update(repo, current)
        if info.get("available"):
            # **info first: our ok/stage/error must WIN over info's keys.
            return {
                **info,
                "ok": False,
                "stage": "installer-only",
                "error": (
                    "Installed builds update with a new installer — download "
                    f"the latest release ({info.get('latest')}) and run it."
                ),
            }
        return {"ok": bool(info.get("ok")), "stage": "noop", **info}

    root = Path(install_root or INSTALL_ROOT)
    say = log or (lambda msg: None)
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    repo = resolve_repo(root, cfg.update.repo)
    info = check_update(repo, current)
    say(f"check: {json.dumps({k: info.get(k) for k in ('current', 'latest', 'available', 'source', 'error')})}")
    if not info.get("ok"):
        return {"ok": False, "stage": "check", **info}
    if not info.get("available"):
        return {"ok": True, "stage": "noop", **info}

    udir = updates_dir()
    udir.mkdir(parents=True, exist_ok=True)
    zip_path = udir / f"{info['latest']}.zip"
    try:
        download_update(repo, str(info["latest"]), info.get("assets"), zip_path)
    except Exception as exc:
        return {"ok": False, "stage": "download", "error": f"download failed: {exc}"}
    try:
        stage_dir = udir / f"{info['latest']}-stage"
        if stage_dir.exists():
            shutil.rmtree(stage_dir)  # stale files from a previous attempt must not leak in
        staging, new_version = extract_and_validate(zip_path, stage_dir, current)
    except Exception as exc:
        return {"ok": False, "stage": "validate", "error": f"validation failed: {exc}"}

    say(f"applying {info['latest']} ({staging})")
    applied = apply_files(staging, root, backup_root())
    final = finalize_update(root, new_version, run_uv_sync=run_uv_sync)
    if not final.get("ok"):
        rb = rollback(root, backup_root())
        return {"ok": False, "stage": "finalize", "error": final.get("error"), "rollback": rb}
    return {
        "ok": True, "stage": "done", "from": current, "to": new_version,
        "swapped": applied["swapped"], "backup": applied["backup"],
    }
