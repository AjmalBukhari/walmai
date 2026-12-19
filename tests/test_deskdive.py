"""DeskDive integration batch (v0.13.0): MCP stdio server, doctor --json,
bench, screen-aware conversation, voice interrupt, takeover listener.

Everything here tests the *ported* DeskDive features against the real
WalmAI surfaces — no mocks beyond what the machine itself forces (the
destructive shutdown gate is recorded, not executed).
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner


# ---------------------------------------------------------------------------
# MCP stdio server
# ---------------------------------------------------------------------------


def _rpc(method: str, params: dict | None = None, req_id: int | None = 1) -> dict | None:
    from walmai import mcp_cmd

    msg: dict = {"jsonrpc": "2.0", "method": method}
    if req_id is not None:
        msg["id"] = req_id
    if params is not None:
        msg["params"] = params
    return mcp_cmd.handle_message(msg)


def test_mcp_initialize_echoes_protocol():
    resp = _rpc("initialize", {"protocolVersion": "2024-11-05"})
    assert resp is not None
    result = resp["result"]
    assert result["protocolVersion"] == "2024-11-05"
    assert result["serverInfo"]["name"] == "walmai"
    assert "tools" in result["capabilities"]


def test_mcp_tools_list_exposes_full_surface():
    resp = _rpc("tools/list")
    names = {t["name"] for t in resp["result"]["tools"]}
    assert {
        "ask", "system_vitals", "volume_get", "volume_set", "screenshot",
        "foreground_window", "window_action", "power_action", "mouse_position",
        "skills_list", "skills_set_active", "audit_tail", "session_status",
    } <= names
    for tool in resp["result"]["tools"]:
        assert tool["description"]
        assert tool["inputSchema"]["type"] == "object"


def test_mcp_notification_gets_no_response():
    assert _rpc("notifications/initialized", req_id=None) is None


def test_mcp_unknown_tool_is_an_error():
    resp = _rpc("tools/call", {"name": "no_such_tool", "arguments": {}})
    assert resp["error"]["code"] == -32602
    assert "no_such_tool" in resp["error"]["message"]


def test_mcp_unknown_method_is_an_error():
    resp = _rpc("resources/list")
    assert resp["error"]["code"] == -32601


def test_mcp_power_confirm_gate(monkeypatch):
    """DeskDive's Confirm gate: destructive shutdown needs confirm=true."""
    from walmai import mcp_cmd, system_access

    calls: list[str] = []
    monkeypatch.setattr(system_access, "power_action", lambda action: calls.append(action) or "ok")

    gated = mcp_cmd._tool_power_action({"action": "shutdown"})
    assert gated["needs_confirm"] is True
    assert gated["destructive"] is True
    assert calls == []  # nothing executed without confirm

    executed = mcp_cmd._tool_power_action({"action": "shutdown", "confirm": True})
    assert executed["ok"] is True
    assert calls == ["shutdown"]

    lock = mcp_cmd._tool_power_action({"action": "lock"})
    assert lock["ok"] is True
    assert calls == ["shutdown", "lock"]


def test_mcp_volume_disabled_is_honest(monkeypatch):
    """Access off -> the tool answers {disabled: true}, not an exception."""
    from types import SimpleNamespace

    from walmai import mcp_cmd, system_access

    monkeypatch.setattr(
        system_access, "load_config",
        lambda: SimpleNamespace(system=SimpleNamespace(access_enabled=False)),
    )
    resp = _rpc("tools/call", {"name": "volume_get", "arguments": {}})
    payload = json.loads(resp["result"]["content"][0]["text"])
    assert payload["disabled"] is True
    assert resp["result"]["isError"] is False


def test_mcp_session_status_snapshot():
    resp = _rpc("tools/call", {"name": "session_status", "arguments": {}})
    payload = json.loads(resp["result"]["content"][0]["text"])
    assert payload["ai_name"]
    assert "server" in payload  # running true/false — honest either way
    assert "engine" in payload


def test_mcp_print_config():
    runner = CliRunner()
    result = runner.invoke(_cli(), ["mcp", "--print-config"])
    assert result.exit_code == 0, result.output
    assert "mcpServers" in result.output
    assert "walmai" in result.output
    assert "mcp_servers.walmai" in result.output  # Codex snippet


# ---------------------------------------------------------------------------
# doctor --json
# ---------------------------------------------------------------------------


def test_doctor_json_structured():
    runner = CliRunner()
    result = runner.invoke(_cli(), ["doctor", "--json"])
    assert result.exit_code == 0, result.output
    doc = json.loads(result.output)
    assert doc["ai_name"]
    checks = doc["checks"]
    assert len(checks) >= 8
    for c in checks:
        assert c["status"] in ("ok", "warn", "fail", "info")
        assert c["check"] and c["detail"]
    names = {c["check"] for c in checks}
    assert {"AI name", "Engine", "Server", "MCP server", "HUD frontend"} <= names


# ---------------------------------------------------------------------------
# bench
# ---------------------------------------------------------------------------


def test_bench_json():
    runner = CliRunner()
    result = runner.invoke(_cli(), ["bench", "--json", "--runs", "1"])
    assert result.exit_code == 0, result.output
    doc = json.loads(result.output)
    results = doc["results"]
    assert len(results) >= 5  # capture, volume, window, cursor, engine
    for row in results:
        assert row["benchmark"]
        assert row["runs"] >= 0
        if "p50_ms" in row:
            assert row["p50_ms"] >= 0
            assert row["p95_ms"] >= row["p50_ms"] - 0.001


# ---------------------------------------------------------------------------
# Screen-aware conversation
# ---------------------------------------------------------------------------


def test_conversation_screen_flag_roundtrip():
    from walmai import conversation

    st = conversation.start(max_minutes=0.0, screen=True)
    try:
        assert st["running"] is True
        assert st["screen"] is True
        assert st["phase"] in ("listening", "thinking", "speaking")
    finally:
        conversation.stop()
    st = conversation.status()
    assert st["running"] is False


def test_conversation_screen_default_from_config():
    from walmai import conversation

    st = conversation.start(max_minutes=0.0)  # None -> config decides (default False)
    try:
        assert st["screen"] in (True, False)  # honest either way
    finally:
        conversation.stop()


def test_screen_context_shape():
    from walmai import conversation

    # v0.17.0: (context text, screenshot path or None)
    ctx, shot = conversation._screen_context()
    assert isinstance(ctx, str)
    assert shot is None or isinstance(shot, str)
    # foreground + cursor are Windows-gated; on this machine at least one part exists
    if ctx:
        assert "foreground window:" in ctx or "cursor at (" in ctx or "screenshot saved to" in ctx


def test_takeover_listener_lifecycle():
    from walmai import conversation

    listeners = conversation._start_takeover_listener()
    assert listeners is None or isinstance(listeners, list)
    conversation._stop_takeover_listener(listeners)  # must not raise


# ---------------------------------------------------------------------------
# Voice interrupt (barge-in hook)
# ---------------------------------------------------------------------------


def test_voice_interrupt_never_raises():
    from walmai import voice

    voice.interrupt()  # no active playback: silent no-op, must not raise


def test_walmai_savings_route_honest():
    """GET /v1/walmai/savings — real telemetry only, no default rate card.

    The OpenJarvis /v1/savings fixture providers (GPT-5.6 Sol, Claude Fable 5,
    Gemini 3.1 Pro) must never leak into the WalmAI panel data.
    """
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from walmai.server_routes import router

    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as c:
        r = c.get("/v1/walmai/savings")
    assert r.status_code == 200
    d = r.json()
    assert {"session", "local", "cloud", "models"} <= set(d)
    assert d["local"]["api_cost_usd"] == 0.0  # local inference has no API bill
    blob = json.dumps(d).lower()
    for fixture in ("gpt-5.6-sol", "claude-fable-5", "gemini-3.1-pro"):
        assert fixture not in blob, f"fixture provider {fixture} leaked into savings"


def test_conversation_screen_routes_roundtrip():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from walmai import config as wconfig
    from walmai.server_routes import router

    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as c:
        before = wconfig.load_config().desktop.conversation_screen
        try:
            r = c.post("/v1/walmai/conversation/screen", json={"screen": not before})
            assert r.status_code == 200
            assert r.json()["screen"] == (not before)
            r = c.get("/v1/walmai/conversation/screen")
            assert r.json()["screen"] == (not before)
        finally:
            cfg = wconfig.load_config()
            cfg.desktop.conversation_screen = before
            wconfig.save_config(cfg)


def _cli():
    from walmai.cli import build_cli

    return build_cli()