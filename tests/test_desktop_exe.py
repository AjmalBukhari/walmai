"""Desktop .exe packaging: production UI serving + frozen-mode dispatch.

These cover the pieces that let the app run as a single frozen executable:
the API server serving the built React UI itself (no Vite/Node), the frozen
self-relaunch command, and the entry-point argument parsing.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from walmai import services, serve_cmd  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
DIST = REPO / "frontend" / "dist"


# ------------------------------------------------------------------ dist path

def test_frontend_dist_dev_points_at_repo_dist():
    """In a source checkout the resolver finds <repo>/frontend/dist."""
    if not (DIST / "index.html").is_file():
        pytest.skip("frontend/dist not built in this checkout")
    got = serve_cmd.frontend_dist()
    assert got is not None
    assert (got / "index.html").is_file()


def test_frontend_dist_frozen_missing_is_none(monkeypatch, tmp_path):
    """A frozen build with no bundled UI reports None (API-only), never raises."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "nomap"), raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "WalmAI.exe"), raising=False)
    assert serve_cmd.frontend_dist() is None


def test_frontend_dist_frozen_bundle_found(monkeypatch, tmp_path):
    """A frozen build whose _MEIPASS carries frontend/dist resolves to it."""
    bundle = tmp_path / "_internal"
    (bundle / "frontend" / "dist").mkdir(parents=True)
    (bundle / "frontend" / "dist" / "index.html").write_text("<html></html>", encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "WalmAI.exe"), raising=False)
    got = serve_cmd.frontend_dist()
    assert got is not None
    assert (got / "index.html").is_file()


# --------------------------------------------------------------- static mount

def test_mount_frontend_serves_index_at_root():
    """mount_frontend serves the built UI at / when dist exists."""
    if not (DIST / "index.html").is_file():
        pytest.skip("frontend/dist not built in this checkout")
    app = fastapi.FastAPI()
    assert serve_cmd.mount_frontend(app) is True
    client = TestClient(app)
    r = client.get("/")
    assert r.status_code == 200
    assert "<" in r.text  # html


def test_mount_frontend_api_router_wins_over_static():
    """An API route registered before the mount still answers (no shadowing)."""
    app = fastapi.FastAPI()

    @app.get("/v1/walmai/ping")
    def ping():
        return {"pong": True}

    serve_cmd.mount_frontend(app)
    client = TestClient(app)
    assert client.get("/v1/walmai/ping").json() == {"pong": True}


def test_mount_frontend_no_dist_is_noop(monkeypatch, tmp_path):
    """No built UI -> mount_frontend returns False and adds nothing."""
    monkeypatch.setattr(serve_cmd, "frontend_dist", lambda: None)
    app = fastapi.FastAPI()
    assert serve_cmd.mount_frontend(app) is False


# ------------------------------------------------------------ server command

def test_server_command_source_checkout():
    """Non-frozen: the server runs as a module (`python -m walmai serve`)."""
    monkey_frozen = getattr(services, "FROZEN", False)
    assert monkey_frozen is False, "test assumes a source checkout"
    cmd = services.server_command(8123)
    assert cmd[-2:] == ["--port", "8123"]
    assert "serve" in cmd


def test_server_command_frozen_relaunches_exe(monkeypatch):
    """Frozen: the exe re-launches *itself* with --walmai-serve."""
    monkeypatch.setattr(services, "FROZEN", True, raising=False)
    monkeypatch.setattr(services.sys, "executable", r"C:\apps\WalmAI\WalmAI.exe", raising=False)
    cmd = services.server_command(8123)
    assert cmd[0] == r"C:\apps\WalmAI\WalmAI.exe"
    assert "--walmai-serve" in cmd
    assert cmd[-2:] == ["--port", "8123"]


# ------------------------------------------------------------ frozen dispatch

def test_serve_port_parses_both_forms():
    from walmai import frozen_main

    assert frozen_main.serve_port(["--walmai-serve", "--port", "8000"]) == 8000
    assert frozen_main.serve_port(["--walmai-serve", "--port=9000"]) == 9000
    assert frozen_main.serve_port(["--walmai-serve"]) is None
    assert frozen_main.serve_port(["--walmai-serve", "--port", "abc"]) is None


def test_frozen_main_mcp_dispatch(monkeypatch):
    """``--walmai-mcp`` runs the stdio MCP server (the command MCP hosts spawn)."""
    from walmai import frozen_main, mcp_cmd

    called: list[bool] = []
    monkeypatch.setattr(mcp_cmd, "serve_stdio", lambda: called.append(True))
    frozen_main.main(["--walmai-mcp"])
    assert called == [True]


# ------------------------------------------------------------ desktop command

def test_desktop_command_source_checkout():
    """Non-frozen: the venv's pythonw runs the desktop module."""
    assert services.FROZEN is False, "test assumes a source checkout"
    cmd = services.desktop_command()
    assert cmd[-2:] == ["-m", "walmai.desktop"]
    assert cmd[0].endswith("pythonw.exe")


def test_desktop_command_frozen_is_the_exe(monkeypatch):
    """Frozen: autostart/relaunch points at the installed exe itself."""
    monkeypatch.setattr(services, "FROZEN", True, raising=False)
    monkeypatch.setattr(services.sys, "executable", r"C:\apps\WalmAI\WalmAI.exe", raising=False)
    assert services.desktop_command() == [r"C:\apps\WalmAI\WalmAI.exe"]


# ------------------------------------------------------------- MCP registration

def test_mcp_command_frozen_uses_exe_flag(monkeypatch):
    """Frozen builds have no console script and no -m: the exe flag is the
    only command an MCP host can spawn."""
    from walmai import mcp_cmd

    monkeypatch.setattr(mcp_cmd.sys, "frozen", True, raising=False)
    monkeypatch.setattr(mcp_cmd.sys, "executable", r"C:\apps\WalmAI\WalmAI.exe", raising=False)
    assert mcp_cmd._command() == [r"C:\apps\WalmAI\WalmAI.exe", "--walmai-mcp"]
