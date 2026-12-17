"""Self-update tests: check → download → validate → swap → finalize → rollback.

Everything runs against temp dirs and a fake httpx transport — no network, no
real installs touched. The conftest isolates ~/.walmai via WALMAI_HOME.
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest


# --------------------------------------------------------------------- helpers

def _make_tree_zip(root: Path, version: str, wrap: bool = True) -> Path:
    """Build a GitHub-style source archive with a minimal WalmAI tree."""
    buf = io.BytesIO()
    top = f"walmai-{version}/" if wrap else ""
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            f"{top}src/walmai/__init__.py",
            f'__version__ = "{version}"\n',
        )
        z.writestr(f"{top}src/walmai/new_module.py", "# new in this release\n")
        z.writestr(f"{top}pyproject.toml", f'[project]\nname = "walmai"\nversion = "{version}"\n')
        z.writestr(f"{top}.venv/should/never/be/copied.txt", "protected")
        z.writestr(f"{top}node_modules/also/protected.txt", "protected")
        z.writestr(f"{top}frontend/src/App.tsx", "export default function App() { return null; }\n")
    dest = root / f"archive-{version}.zip"
    dest.write_bytes(buf.getvalue())
    return dest


class _FakeResponse:
    def __init__(self, status_code: int = 200, json_data=None, content: bytes = b""):
        self.status_code = status_code
        self._json = json_data
        self.content = content

    def json(self):
        if self._json is None:
            raise ValueError("no json")
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _FakeClient:
    """Records requests; answers from a route table keyed by (method, url-suffix)."""

    routes: dict[str, _FakeResponse] = {}
    calls: list[tuple[str, str]] = []

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get(self, url, params=None):
        _FakeClient.calls.append(("GET", url))
        for suffix, resp in _FakeClient.routes.items():
            if url.endswith(suffix):
                return resp
        return _FakeResponse(404)


@pytest.fixture
def fake_httpx(monkeypatch):
    _FakeClient.routes = {}
    _FakeClient.calls = []
    import types

    import walmai.update_cmd as uc

    # Patch only the update_cmd module's httpx reference — starlette's
    # TestClient subclasses the real httpx.Client and must keep working.
    monkeypatch.setattr(uc, "httpx", types.SimpleNamespace(Client=_FakeClient))
    return _FakeClient


# ------------------------------------------------------------------ repo detect

def test_resolve_repo_configured_wins(tmp_path):
    from walmai import update_cmd

    assert update_cmd.resolve_repo(tmp_path, "me/walmai") == "me/walmai"


def test_resolve_repo_git_remote(tmp_path, monkeypatch):
    from walmai import update_cmd

    def fake_run(cmd, **kwargs):
        class R:
            stdout = "git@github.com:owner/WalmAI.git\n"
            returncode = 0

        return R()

    monkeypatch.setattr(update_cmd.subprocess, "run", fake_run)
    assert update_cmd.resolve_repo(tmp_path, "") == "owner/WalmAI"


def test_resolve_repo_https_remote(tmp_path, monkeypatch):
    from walmai import update_cmd

    def fake_run(cmd, **kwargs):
        class R:
            stdout = "https://github.com/BlackPrince/walmai\n"
            returncode = 0

        return R()

    monkeypatch.setattr(update_cmd.subprocess, "run", fake_run)
    assert update_cmd.resolve_repo(tmp_path, "") == "BlackPrince/walmai"


def test_resolve_repo_no_remote(tmp_path, monkeypatch):
    from walmai import update_cmd

    def fake_run(cmd, **kwargs):
        raise OSError("git not found")

    monkeypatch.setattr(update_cmd.subprocess, "run", fake_run)
    assert update_cmd.resolve_repo(tmp_path, "") == ""


# ----------------------------------------------------------------------- check

def test_check_update_no_repo_is_honest():
    from walmai import update_cmd

    info = update_cmd.check_update("")
    assert info["ok"] is False
    assert "No update repo" in info["error"]


def test_check_update_release_newer(fake_httpx):
    from walmai import update_cmd

    fake_httpx.routes["/releases/latest"] = _FakeResponse(
        200,
        {
            "tag_name": "v9.9.9",
            "assets": [{"browser_download_url": "https://x/walmAI-9.9.9-update.zip"}],
        },
    )
    info = update_cmd.check_update("me/walmai", current="0.14.2")
    assert info["ok"] and info["available"] and info["latest"] == "v9.9.9"
    assert info["source"] == "release"
    assert info["assets"] == ["https://x/walmAI-9.9.9-update.zip"]


def test_check_update_release_same_version(fake_httpx):
    from walmai import update_cmd

    fake_httpx.routes["/releases/latest"] = _FakeResponse(200, {"tag_name": "v0.14.2", "assets": []})
    info = update_cmd.check_update("me/walmai", current="0.14.2")
    assert info["ok"] and not info["available"]


def test_check_update_tag_fallback(fake_httpx):
    from walmai import update_cmd

    fake_httpx.routes["/releases/latest"] = _FakeResponse(404)
    fake_httpx.routes["/tags"] = _FakeResponse(
        200, [{"name": "v0.13.0"}, {"name": "v0.15.0"}, {"name": "v0.14.2"}]
    )
    info = update_cmd.check_update("me/walmai", current="0.14.2")
    assert info["ok"] and info["available"] and info["latest"] == "v0.15.0"
    assert info["source"] == "tags"


def test_check_update_repo_empty(fake_httpx):
    from walmai import update_cmd

    fake_httpx.routes["/releases/latest"] = _FakeResponse(404)
    fake_httpx.routes["/tags"] = _FakeResponse(200, [])
    info = update_cmd.check_update("me/walmai", current="0.14.2")
    assert info["ok"] and not info["available"]
    assert "No releases or tags" in info["error"]


def test_check_update_prefixed_tag(fake_httpx):
    """Tags like ``desktop-v1.0.5`` still yield a version to compare."""
    from walmai import update_cmd

    fake_httpx.routes["/releases/latest"] = _FakeResponse(200, {"tag_name": "desktop-v1.0.5", "assets": []})
    info = update_cmd.check_update("me/walmai", current="0.14.2")
    assert info["available"] is True
    # a tag with no version numbers at all sorts as 0.0.0 → never "newer"
    fake_httpx.routes["/releases/latest"] = _FakeResponse(200, {"tag_name": "nightly", "assets": []})
    info = update_cmd.check_update("me/walmai", current="0.14.2")
    assert info["available"] is False


def test_check_update_api_error_is_honest(fake_httpx):
    from walmai import update_cmd

    fake_httpx.routes["/releases/latest"] = _FakeResponse(500)
    info = update_cmd.check_update("me/walmai", current="0.14.2")
    assert info["ok"] is False
    assert "HTTP 500" in info["error"]


# -------------------------------------------------------------------- download

def test_download_update_prefers_update_asset(tmp_path, fake_httpx):
    from walmai import update_cmd

    fake_httpx.routes["refs/tags/v1.0.0"] = _FakeResponse(200, content=b"SOURCE-ARCHIVE")
    fake_httpx.routes["walmAI-1.0.0-update.zip"] = _FakeResponse(200, content=b"UPDATE-ZIP")
    dest = tmp_path / "u.zip"
    update_cmd.download_update(
        "me/walmai", "v1.0.0", ["https://x/other.zip", "https://x/walmAI-1.0.0-update.zip"], dest
    )
    assert dest.read_bytes() == b"UPDATE-ZIP"


def test_download_update_falls_back_to_source_archive(tmp_path, fake_httpx):
    from walmai import update_cmd

    fake_httpx.routes["refs/tags/v1.0.0"] = _FakeResponse(200, content=b"SOURCE-ARCHIVE")
    dest = tmp_path / "u.zip"
    update_cmd.download_update("me/walmai", "v1.0.0", [], dest)
    assert dest.read_bytes() == b"SOURCE-ARCHIVE"
    assert any("codeload.github.com" in url for _, url in fake_httpx.calls)


# -------------------------------------------------------------------- validate

def test_extract_and_validate_accepts_newer_tree(tmp_path):
    from walmai import update_cmd

    zip_path = _make_tree_zip(tmp_path, "0.15.0")
    root, version = update_cmd.extract_and_validate(zip_path, tmp_path / "stage", current="0.14.2")
    assert version == "0.15.0"
    assert (root / "src" / "walmai" / "__init__.py").exists()


def test_extract_and_validate_rejects_foreign_zip(tmp_path):
    from walmai import update_cmd

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("not-walmai/README.md", "hello")
    zip_path = tmp_path / "foreign.zip"
    zip_path.write_bytes(buf.getvalue())
    with pytest.raises(ValueError, match="WalmAI source tree"):
        update_cmd.extract_and_validate(zip_path, tmp_path / "stage", current="0.14.2")


def test_extract_and_validate_rejects_old_version(tmp_path):
    from walmai import update_cmd

    zip_path = _make_tree_zip(tmp_path, "0.14.2")
    with pytest.raises(ValueError, match="not newer"):
        update_cmd.extract_and_validate(zip_path, tmp_path / "stage", current="0.14.2")


# ----------------------------------------------------------------------- apply

def test_apply_files_swaps_code_and_protects(tmp_path):
    from walmai import update_cmd

    install = tmp_path / "install"
    (install / "src" / "walmai").mkdir(parents=True)
    (install / "src" / "walmai" / "__init__.py").write_text('__version__ = "0.14.2"\n', encoding="utf-8")
    (install / ".venv").mkdir()
    (install / ".venv" / "keep.txt").write_text("venv", encoding="utf-8")
    (install / "node_modules").mkdir()
    (install / "node_modules" / "keep.txt").write_text("nm", encoding="utf-8")

    staging = tmp_path / "stage"
    (staging / "src" / "walmai").mkdir(parents=True)
    (staging / "src" / "walmai" / "__init__.py").write_text('__version__ = "0.15.0"\n', encoding="utf-8")
    (staging / "src" / "walmai" / "new_module.py").write_text("# new\n", encoding="utf-8")
    (staging / ".venv" / "should" / "never").mkdir(parents=True)
    (staging / ".venv" / "should" / "never" / "x.txt").write_text("x", encoding="utf-8")
    (staging / "node_modules" / "pack").mkdir(parents=True)
    (staging / "node_modules" / "pack" / "y.txt").write_text("y", encoding="utf-8")

    backup = tmp_path / "backups"
    res = update_cmd.apply_files(staging, install, backup)
    assert res["swapped"] == 2
    assert (install / "src" / "walmai" / "new_module.py").exists()
    assert "0.15.0" in (install / "src" / "walmai" / "__init__.py").read_text(encoding="utf-8")
    assert not (install / ".venv" / "should").exists()
    assert not (install / "node_modules" / "pack").exists()
    assert (install / ".venv" / "keep.txt").exists()
    # backup generation holds the pre-swap code
    gens = list(backup.iterdir())
    assert len(gens) == 1
    assert (gens[0] / "src" / "walmai" / "__init__.py").exists()


def test_rollback_restores_backup(tmp_path):
    from walmai import update_cmd

    install = tmp_path / "install"
    (install / "src" / "walmai").mkdir(parents=True)
    old = install / "src" / "walmai" / "__init__.py"
    old.write_text('__version__ = "0.14.2"\n', encoding="utf-8")

    backup = tmp_path / "backups"
    gen = backup / "20260101-000000"
    (gen / "src" / "walmai").mkdir(parents=True)
    (gen / "src" / "walmai" / "__init__.py").write_text('__version__ = "0.14.2"\n', encoding="utf-8")

    # "bad update" overwrites the file
    old.write_text('__version__ = "9.9.9"\n', encoding="utf-8")
    res = update_cmd.rollback(install, backup)
    assert res["ok"] and res["restored"] >= 1
    assert "0.14.2" in old.read_text(encoding="utf-8")


def test_backup_is_file_across_the_whole_swapped_set(tmp_path):
    """A file outside the old code-entry list (frontend/package.json) is still
    backed up and restored — the backup mirrors exactly what the swap touches."""
    from walmai import update_cmd

    install = tmp_path / "install"
    (install / "frontend").mkdir(parents=True)
    pkg = install / "frontend" / "package.json"
    pkg.write_text('{"name":"walmai","version":"0.14.2"}', encoding="utf-8")
    (install / "src" / "walmai").mkdir(parents=True)
    (install / "src" / "walmai" / "__init__.py").write_text('__version__ = "0.14.2"\n', encoding="utf-8")

    staging = tmp_path / "stage"
    (staging / "frontend").mkdir(parents=True)
    (staging / "frontend" / "package.json").write_text('{"name":"walmai","version":"0.15.0"}', encoding="utf-8")
    (staging / "src" / "walmai").mkdir(parents=True)
    (staging / "src" / "walmai" / "__init__.py").write_text('__version__ = "0.15.0"\n', encoding="utf-8")
    # a brand-new file the install never had — copied in, nothing to back up
    (staging / "src" / "walmai" / "brand_new.py").write_text("# new\n", encoding="utf-8")

    backup = tmp_path / "backups"
    res = update_cmd.apply_files(staging, install, backup)
    assert res["swapped"] == 3
    assert '"version":"0.15.0"' in pkg.read_text(encoding="utf-8")

    # simulate a bad finalize: restore the backup
    rb = update_cmd.rollback(install, backup)
    assert rb["ok"]
    assert '"version":"0.14.2"' in pkg.read_text(encoding="utf-8")
    assert "0.14.2" in (install / "src" / "walmai" / "__init__.py").read_text(encoding="utf-8")
    # apply never deletes, so the new file survives rollback (inert)
    assert (install / "src" / "walmai" / "brand_new.py").exists()


# -------------------------------------------------------------------- finalize

def test_finalize_self_check_mismatch(monkeypatch, tmp_path):
    from walmai import update_cmd

    def fake_run(cmd, **kwargs):
        class R:
            returncode = 0
            stdout = "0.14.2\n"
            stderr = ""

        return R()

    monkeypatch.setattr(update_cmd.subprocess, "run", fake_run)
    res = update_cmd.finalize_update(tmp_path, "0.15.0", run_uv_sync=False)
    assert res["ok"] is False
    assert "self-check" in res["error"]


def test_finalize_uv_sync_failure(monkeypatch, tmp_path):
    from walmai import update_cmd

    def fake_run(cmd, **kwargs):
        class R:
            returncode = 1
            stdout = ""
            stderr = "resolution failed"

        return R()

    monkeypatch.setattr(update_cmd.subprocess, "run", fake_run)
    res = update_cmd.finalize_update(tmp_path, "0.15.0", run_uv_sync=True)
    assert res["ok"] is False
    assert "uv sync failed" in res["error"]


def test_finalize_uv_sync_keeps_extras_and_groups(monkeypatch, tmp_path):
    """A bare `uv sync` prunes the wakeword/dev extras and the native group
    (openjarvis-rust) — the update sync must request the full project."""
    from walmai import update_cmd

    seen_cmds: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        seen_cmds.append(list(cmd))

        class R:
            returncode = 0
            stdout = "0.15.0\n"
            stderr = ""

        return R()

    monkeypatch.setattr(update_cmd.subprocess, "run", fake_run)
    res = update_cmd.finalize_update(tmp_path, "0.15.0", run_uv_sync=True)
    assert res["ok"] is True
    uv_cmds = [c for c in seen_cmds if c and c[0] == "uv"]
    assert uv_cmds, "uv sync was not run"
    assert "--all-extras" in uv_cmds[0] and "--all-groups" in uv_cmds[0]


# ------------------------------------------------------------- perform_update

def test_perform_update_end_to_end(monkeypatch, tmp_path, fake_httpx):
    from walmai import config as wconfig
    from walmai import update_cmd

    # Config points at the fake repo; state dirs live under the isolated WALMAI_HOME.
    cfg = wconfig.load_config()
    cfg.update.repo = "me/walmai"
    wconfig.save_config(cfg)

    # Published release is newer than what the test process reports as installed.
    fake_httpx.routes["/releases/latest"] = _FakeResponse(200, {"tag_name": "v0.15.0", "assets": []})
    fake_httpx.routes["refs/tags/v0.15.0"] = _FakeResponse(
        200, content=_make_tree_zip(tmp_path, "0.15.0").read_bytes()
    )

    install = tmp_path / "install"
    (install / "src" / "walmai").mkdir(parents=True)
    (install / "src" / "walmai" / "__init__.py").write_text('__version__ = "0.14.2"\n', encoding="utf-8")

    seen: list[str] = []
    monkeypatch.setattr(update_cmd, "INSTALL_ROOT", install)

    # finalize: pretend uv sync + import self-check both pass at the new version.
    def fake_run(cmd, **kwargs):
        class R:
            returncode = 0
            stdout = "0.15.0\n"
            stderr = ""

        return R()

    monkeypatch.setattr(update_cmd.subprocess, "run", fake_run)

    res = update_cmd.perform_update(install_root=install, log=seen.append, current="0.14.2")
    assert res["ok"] and res["stage"] == "done"
    assert res["from"] == "0.14.2" and res["to"] == "0.15.0"
    assert (install / "src" / "walmai" / "new_module.py").exists()
    assert "0.15.0" in (install / "src" / "walmai" / "__init__.py").read_text(encoding="utf-8")
    # .venv / node_modules in the archive were never copied over
    assert not (install / ".venv").exists()
    assert not (install / "node_modules").exists()


def test_perform_update_rolls_back_when_finalize_fails(monkeypatch, tmp_path, fake_httpx):
    from walmai import config as wconfig
    from walmai import update_cmd

    cfg = wconfig.load_config()
    cfg.update.repo = "me/walmai"
    wconfig.save_config(cfg)

    fake_httpx.routes["/releases/latest"] = _FakeResponse(200, {"tag_name": "v0.15.0", "assets": []})
    fake_httpx.routes["refs/tags/v0.15.0"] = _FakeResponse(
        200, content=_make_tree_zip(tmp_path, "0.15.0").read_bytes()
    )

    install = tmp_path / "install"
    (install / "src" / "walmai").mkdir(parents=True)
    init = install / "src" / "walmai" / "__init__.py"
    init.write_text('__version__ = "0.14.2"\n', encoding="utf-8")

    monkeypatch.setattr(update_cmd, "INSTALL_ROOT", install)

    def fake_run(cmd, **kwargs):
        class R:
            returncode = 0
            stdout = "0.14.2\n"  # self-check sees the OLD version → finalize fails
            stderr = ""

        return R()

    monkeypatch.setattr(update_cmd.subprocess, "run", fake_run)

    res = update_cmd.perform_update(install_root=install, current="0.14.2")
    assert res["ok"] is False
    assert res["stage"] == "finalize"
    assert res.get("rollback", {}).get("ok") is True
    # rollback restored the pre-update code
    assert "0.14.2" in init.read_text(encoding="utf-8")


def test_perform_update_noop_when_current(monkeypatch, tmp_path, fake_httpx):
    from walmai import config as wconfig
    from walmai import update_cmd

    cfg = wconfig.load_config()
    cfg.update.repo = "me/walmai"
    wconfig.save_config(cfg)
    fake_httpx.routes["/releases/latest"] = _FakeResponse(200, {"tag_name": "v0.14.2", "assets": []})

    res = update_cmd.perform_update(install_root=tmp_path / "install", current="0.14.2")
    assert res["ok"] and res["stage"] == "noop"


# ------------------------------------------------------------ frozen (exe) mode

def test_perform_update_frozen_refuses_source_swap(monkeypatch, tmp_path, fake_httpx):
    """A frozen build has no source tree to swap: apply must point at the
    installer instead of writing files into the install directory."""
    from walmai import config as wconfig
    from walmai import update_cmd

    cfg = wconfig.load_config()
    cfg.update.repo = "me/walmai"
    wconfig.save_config(cfg)
    fake_httpx.routes["/releases/latest"] = _FakeResponse(
        200,
        {
            "tag_name": "v9.9.9",
            "assets": [{"browser_download_url": "https://x/WalmAI-Setup-9.9.9.exe"}],
        },
    )
    monkeypatch.setattr(update_cmd.sys, "frozen", True, raising=False)

    res = update_cmd.perform_update(install_root=tmp_path / "install", current="0.14.2")
    assert res["ok"] is False
    assert res["stage"] == "installer-only"
    assert res["latest"] == "v9.9.9"
    assert "installer" in res["error"]
    # Only the version check ran — no download, no extraction, no file writes.
    assert [m for m, _ in fake_httpx.calls] == ["GET"]


def test_perform_update_frozen_noop_when_current(monkeypatch, tmp_path, fake_httpx):
    from walmai import config as wconfig
    from walmai import update_cmd

    cfg = wconfig.load_config()
    cfg.update.repo = "me/walmai"
    wconfig.save_config(cfg)
    fake_httpx.routes["/releases/latest"] = _FakeResponse(200, {"tag_name": "v0.14.2", "assets": []})
    monkeypatch.setattr(update_cmd.sys, "frozen", True, raising=False)

    res = update_cmd.perform_update(install_root=tmp_path / "install", current="0.14.2")
    assert res["ok"] and res["stage"] == "noop"


def test_record_check_drops_stale_keys(tmp_path, monkeypatch):
    """A check result is a complete snapshot: old assets/errors must not
    linger next to fresh results; only last_action (worker history) stays."""
    from walmai import update_cmd

    monkeypatch.setattr(update_cmd, "status_path", lambda: tmp_path / "update-status.json")

    update_cmd.write_status(
        {"ok": False, "repo": "old/repo", "error": "stale failure",
         "assets": ["https://old/asset"], "last_action": {"action": "apply", "ok": True}}
    )
    merged = update_cmd.record_check(
        {"ok": True, "repo": "new/repo", "latest": "v1.0.0", "available": False, "source": "tags"}
    )
    assert merged["repo"] == "new/repo"
    assert "error" not in merged          # stale error gone
    assert "assets" not in merged         # stale assets gone
    assert merged["last_action"] == {"action": "apply", "ok": True}  # history kept
    assert "checked_at" in merged
    # and the stored file matches what we returned
    assert update_cmd.read_status() == merged


# ---------------------------------------------------------------------- routes

def _update_client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from walmai.update_routes import router

    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_route_status_reports_config():
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    cfg.update.repo = "me/walmai"
    cfg.update.auto_apply = False
    cfg.update.check_interval_min = 45
    wconfig.save_config(cfg)

    client = _update_client()
    data = client.get("/v1/walmai/update/status").json()
    assert data["repo"] == "me/walmai"
    assert data["auto_apply"] is False
    assert data["check_interval_min"] == 45


def test_route_settings_roundtrip():
    client = _update_client()
    res = client.post(
        "/v1/walmai/update/settings",
        json={"repo": "owner/repo", "auto_apply": True, "check_interval_min": 10},
    ).json()
    assert res == {"ok": True, "repo": "owner/repo", "auto_apply": True, "check_interval_min": 10}

    from walmai.config import load_config

    cfg = load_config()
    assert cfg.update.repo == "owner/repo"
    assert cfg.update.check_interval_min == 10


def test_route_settings_clamps_interval():
    client = _update_client()
    res = client.post("/v1/walmai/update/settings", json={"check_interval_min": 1}).json()
    assert res["check_interval_min"] == 5


def test_route_check_writes_status(fake_httpx):
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    cfg.update.repo = "me/walmai"
    wconfig.save_config(cfg)
    # v99: newer than ANY installed version — the assertion must not rot
    # when the project version is bumped (the check compares against the
    # live __version__).
    fake_httpx.routes["/releases/latest"] = _FakeResponse(200, {"tag_name": "v99.0.0", "assets": []})

    client = _update_client()
    data = client.post("/v1/walmai/update/check").json()
    assert data["available"] is True and data["latest"] == "v99.0.0"

    from walmai import update_cmd

    stored = update_cmd.read_status()
    assert stored.get("latest") == "v99.0.0"


def test_route_apply_queues_request():
    from walmai import update_cmd

    client = _update_client()
    res = client.post("/v1/walmai/update/apply").json()
    assert res["queued"] is True
    req = update_cmd.consume_request()
    assert req is not None and req["action"] == "apply"
    # consumed: a second consume is empty
    assert update_cmd.consume_request() is None
