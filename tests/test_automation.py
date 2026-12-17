"""Automation backend tests — workflows, teams, schedules, skills, system access.

Everything here is real machinery exercised against an isolated state dir
(WALMAI_HOME + OPENJARVIS_HOME via conftest/module fixtures). No test moves
the user's mouse: system-control tests cover gating, audit and read-only
actions (screenshot) only.
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def isolated_oj_home(tmp_path, monkeypatch):
    """Isolate OpenJarvis state too (skills dir, config mirror)."""
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path / "oj-home"))
    from walmai import automation

    automation._reset_state()
    yield
    automation._reset_state()


class FakeEngine:
    """Deterministic engine double: echoes a function of the message count."""

    def __init__(self):
        self.calls = []

    def generate(self, messages, *, model=None, temperature=0.7, max_tokens=1024):
        self.calls.append(messages)
        last = _msg_content(messages[-1])
        return {"content": f"fake-reply({len(messages)}):{last[:40]}"}


def _msg_content(m) -> str:
    """Content of a message in either wire shape (dict or Message object).

    The bridge normalizes OpenAI-style dicts to OpenJarvis ``Message``
    objects before hitting the engine (v0.13.0), so tests must accept both.
    """
    if isinstance(m, dict):
        return str(m.get("content", "") or "")
    return str(getattr(m, "content", "") or "")


@pytest.fixture()
def bridged():
    from walmai import automation

    engine = FakeEngine()
    automation.init(engine, "test-model")
    return engine


# ---------------------------------------------------------------------------
# Config sections (system / inference / skills / token_saver)
# ---------------------------------------------------------------------------


def test_config_roundtrip_new_sections():
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    assert cfg.system.access_enabled is False
    assert cfg.inference.llamacpp_host == ""
    assert cfg.skills.library_dirs == []
    assert cfg.token_saver.caveman_mode is False

    cfg.system.access_enabled = True
    cfg.inference.llamacpp_host = "http://localhost:1111"
    cfg.inference.llamacpp_api_key = "sk-test"
    cfg.skills.library_dirs = ["/tmp/libs"]
    cfg.skills.active = ["my-skill"]
    cfg.token_saver.caveman_mode = True
    wconfig.save_config(cfg)

    again = wconfig.load_config()
    assert again.system.access_enabled is True
    assert again.inference.llamacpp_host == "http://localhost:1111"
    assert again.inference.llamacpp_api_key == "sk-test"
    assert again.skills.library_dirs == ["/tmp/libs"]
    assert again.skills.active == ["my-skill"]
    assert again.token_saver.caveman_mode is True


# ---------------------------------------------------------------------------
# Workflows
# ---------------------------------------------------------------------------


def test_workflow_crud_and_ai_step(bridged):
    from walmai import automation

    wf = automation.save_workflow(
        {"id": "demo1", "name": "Demo", "steps": [{"type": "ai", "prompt": "hello {name}", "output_key": "answer"}]}
    )
    assert wf["id"] == "demo1"
    assert [w["id"] for w in automation.list_workflows()] == ["demo1"]

    rec = automation.run_workflow("demo1", {"name": "Jarivs"})
    assert rec["ok"] is True
    assert rec["steps"][0]["ok"] is True
    assert rec["context"]["answer"].startswith("fake-reply")
    assert "hello Jarivs" in str(_msg_content(bridged.calls[0][-1])) or "hello Jarivs" in str(bridged.calls)

    runs = automation.workflow_runs()
    assert runs and runs[-1]["wf_id"] == "demo1"

    automation.delete_workflow("demo1")
    assert automation.list_workflows() == []
    with pytest.raises(KeyError):
        automation.get_workflow("demo1")


def test_workflow_step_validation(bridged):
    from walmai import automation

    with pytest.raises(ValueError):
        automation.save_workflow({"steps": [{"type": "bogus"}]})
    with pytest.raises(ValueError):
        automation.save_workflow({"steps": [{"type": "ai"}]})  # no prompt


def test_workflow_tool_wait_condition_steps(bridged):
    import openjarvis.tools  # noqa: F401 — populate the registry
    from walmai import automation

    automation.save_workflow(
        {
            "id": "multi1",
            "steps": [
                {"type": "tool", "tool": "calculator", "args": {"expression": "6*7"}, "output_key": "math"},
                {"type": "wait", "seconds": 0},
                {"type": "condition", "expr": "math == '42.0'", "output_key": "check"},
                {"type": "ai", "prompt": "result was {math}", "output_key": "say"},
            ],
        }
    )
    rec = automation.run_workflow("multi1")
    assert rec["ok"] is True, rec
    assert rec["steps"][0]["ok"] is True
    assert str(rec["context"].get("math", "")).rstrip(".0") in ("42", "")  # calculator -> "42.0"


def test_workflow_condition_stops_on_false(bridged):
    from walmai import automation

    automation.save_workflow(
        {
            "id": "cond1",
            "steps": [
                {"type": "condition", "expr": "1 == 2", "stop_on_false": True},
                {"type": "ai", "prompt": "should not run"},
            ],
        }
    )
    rec = automation.run_workflow("cond1")
    assert rec["ok"] is False
    assert len(rec["steps"]) == 1  # second step never ran


def test_workflow_system_step_gated(bridged):
    from walmai import automation, system_access

    automation.save_workflow({"id": "sys1", "steps": [{"type": "system", "command": "echo hello", "output_key": "out"}]})

    # Disabled -> honest denial recorded, workflow fails, nothing executed.
    rec = automation.run_workflow("sys1")
    assert rec["ok"] is False
    assert "disabled" in rec["steps"][0]["detail"].lower()

    # Enabled -> real command runs, output lands in the context.
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    cfg.system.access_enabled = True
    wconfig.save_config(cfg)
    rec = automation.run_workflow("sys1")
    assert rec["ok"] is True
    assert rec["context"]["out"] == "hello"

    audit = system_access.audit_tail()
    assert any(e["action"] == "system_command" for e in audit)


# ---------------------------------------------------------------------------
# System access gating (no real mouse movement in tests)
# ---------------------------------------------------------------------------


def test_system_access_denied_when_disabled():
    from walmai import system_access

    with pytest.raises(system_access.SystemAccessDenied):
        system_access.mouse_move(10, 10)
    with pytest.raises(system_access.SystemAccessDenied):
        system_access.keyboard_text("x")
    with pytest.raises(system_access.SystemAccessDenied):
        system_access.screenshot()
    with pytest.raises(system_access.SystemAccessDenied):
        system_access.run_command("echo hi")


def test_system_access_enabled_allows_audit_and_screenshot():
    from walmai import config as wconfig
    from walmai import system_access

    cfg = wconfig.load_config()
    cfg.system.access_enabled = True
    wconfig.save_config(cfg)

    assert system_access.info()["access_enabled"] is True
    path = system_access.screenshot()  # real capture, read-only
    assert path.exists() and path.stat().st_size > 0
    entries = system_access.audit_tail()
    assert any(e["action"] == "screenshot" for e in entries)


def test_system_run_command_gated_and_audited():
    from walmai import config as wconfig
    from walmai import system_access

    cfg = wconfig.load_config()
    cfg.system.access_enabled = True
    wconfig.save_config(cfg)
    out, code = system_access.run_command("echo automation-ok")
    assert code == 0
    assert "automation-ok" in out


# ---------------------------------------------------------------------------
# Schedules
# ---------------------------------------------------------------------------


def test_schedule_crud_and_run_now(bridged):
    from walmai import automation

    task = automation.create_schedule("say hello", "interval", "3600")
    tasks = automation.list_schedules()
    assert len(tasks) == 1
    assert tasks[0]["id"] == task["id"]

    rec = automation.run_schedule_now(task["id"])
    assert rec["ok"] is True
    runs = automation.schedule_runs(task["id"])
    assert runs and bool(runs[-1]["success"]) is True  # sqlite stores 1/0

    automation.scheduler().pause_task(task["id"])
    assert automation.list_schedules()[0]["status"] == "paused"
    automation.scheduler().resume_task(task["id"])
    assert automation.list_schedules()[0]["status"] == "active"
    automation.delete_schedule(task["id"])
    assert automation.list_schedules() == []


def test_schedule_invalid_type_rejected(bridged):
    from walmai import automation

    with pytest.raises(ValueError):
        automation.create_schedule("x", "weekly", "5")


# ---------------------------------------------------------------------------
# Teams
# ---------------------------------------------------------------------------


def test_team_pipeline_runs_roles_in_order(bridged):
    from walmai import automation

    team = automation.save_team(
        {
            "id": "t1",
            "name": "Review team",
            "roles": [
                {"name": "drafter", "system_prompt": "Draft."},
                {"name": "reviewer", "system_prompt": "Review."},
            ],
        }
    )
    assert team["id"] == "t1"
    assert [t["id"] for t in automation.list_teams()] == ["t1"]

    rec = automation.run_team("t1", "write a haiku")
    assert len(rec["outputs"]) == 2
    assert rec["outputs"][0]["role"] == "drafter"
    assert rec["outputs"][1]["role"] == "reviewer"
    # The reviewer sees the drafter's output in its transcript.
    reviewer_messages = bridged.calls[-1]
    assert any("fake-reply" in str(_msg_content(m)) for m in reviewer_messages)

    runs = automation.team_runs("t1")
    assert runs and runs[0]["team_id"] == "t1"

    automation.delete_team("t1")
    assert automation.list_teams() == []


def test_team_requires_roles(bridged):
    from walmai import automation

    with pytest.raises(ValueError):
        automation.save_team({"name": "empty", "roles": []})


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------


def test_skill_create_discover_run_delete(bridged):
    from walmai import automation

    path = automation.create_skill_toml(
        "test-skill",
        "A test skill",
        [{"tool": "calculator", "args": '{"expression": "2+2"}', "output_key": "result"}],
    )
    names = automation.skill_manager().skill_names()
    assert "test-skill" in names

    result = automation.run_skill("test-skill")
    assert result["success"] is True
    assert str(result["context"].get("result", "")).strip() in ("4", "4.0") or "4" in str(result["steps"])

    removed = automation.delete_skill("test-skill")
    assert removed
    automation._reset_state()
    # Re-import fresh manager state happened via reset; names no longer include it.


def test_library_scan_and_activation(bridged, tmp_path):
    from walmai import automation, branding
    from walmai import config as wconfig

    lib = tmp_path / "mylibs"
    (lib / "demo-skill").mkdir(parents=True)
    (lib / "demo-skill" / "SKILL.md").write_text(
        "---\nname: demo-skill\ndescription: Demo skill for tests\ncategory: test\n---\n\n## Body\nBe terse.\n",
        encoding="utf-8",
    )
    automation.set_library_dirs([str(lib)])

    libskills = automation.library_skills()
    assert any(s["name"] == "demo-skill" for s in libskills)

    automation.set_active_skills(["demo-skill"])
    assert automation.active_skill_names() == ["demo-skill"]
    prompt = branding.persona_system_prompt()
    assert "demo-skill" in prompt
    assert "Be terse." in prompt

    automation.set_active_skills([])
    assert automation.active_skill_names() == []


# ---------------------------------------------------------------------------
# HTTP routes
# ---------------------------------------------------------------------------


@pytest.fixture()
def client(bridged):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from walmai.automation_routes import router

    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as c:
        yield c


def test_routes_workflows_lifecycle(client):
    r = client.post("/v1/walmai/workflows", json={"name": "W", "steps": [{"type": "wait", "seconds": 0}]})
    assert r.status_code == 200
    wf_id = r.json()["workflow"]["id"]

    r = client.get("/v1/walmai/workflows")
    assert r.status_code == 200
    assert any(w["id"] == wf_id for w in r.json()["workflows"])

    r = client.get(f"/v1/walmai/workflows/{wf_id}")
    assert r.status_code == 200

    r = client.post(f"/v1/walmai/workflows/{wf_id}/run", json={"context": {}})
    assert r.status_code == 200
    assert r.json()["ok"] is True

    r = client.delete(f"/v1/walmai/workflows/{wf_id}")
    assert r.status_code == 200

    r = client.get("/v1/walmai/workflows/nope-nope")
    assert r.status_code == 404


def test_routes_system_gating(client):
    r = client.get("/v1/walmai/system/info")
    assert r.status_code == 200
    assert r.json()["access_enabled"] is False

    r = client.post("/v1/walmai/system/mouse", json={"action": "move", "x": 5, "y": 5})
    assert r.status_code == 403

    r = client.post("/v1/walmai/system/access", json={"enabled": True})
    assert r.status_code == 200
    assert r.json()["access_enabled"] is True

    # Enabled: keyboard TEXT would move focus — only test the audit-visible
    # no-op path (empty key+text is a 400) and the read-only screenshot.
    r = client.post("/v1/walmai/system/keyboard", json={"text": "", "key": ""})
    assert r.status_code == 400

    r = client.post("/v1/walmai/system/screenshot")
    assert r.status_code == 200
    body = r.json()
    assert body["mime"] == "image/png" and body["bytes"] > 0


def test_routes_system_volume_media_window_power(client):
    # --- Volume: gated while disabled --------------------------------------
    r = client.get("/v1/walmai/system/volume")
    assert r.status_code == 403
    r = client.post("/v1/walmai/system/volume", json={"action": "set", "level": 0.5})
    assert r.status_code == 403

    client.post("/v1/walmai/system/access", json={"enabled": True})

    # Real waveOut round-trip: set 0.5 -> read it back (None only when the
    # machine truly has no waveOut device — honest, not faked).
    r = client.post("/v1/walmai/system/volume", json={"action": "set", "level": 0.5})
    assert r.status_code == 200
    v = r.json()["volume"]
    assert v is None or abs(v - 0.5) < 0.01
    r = client.get("/v1/walmai/system/volume")
    assert r.status_code == 200

    # --- Media keys: unknown action -> honest 400 ---------------------------
    r = client.post("/v1/walmai/system/media", json={"action": "bogus-action"})
    assert r.status_code == 400
    r = client.post("/v1/walmai/system/media", json={"action": "play_pause"})
    assert r.status_code == 200  # real keybd_event, harmless

    # --- Window: real foreground read; move without geometry -> 400 ---------
    r = client.get("/v1/walmai/system/window")
    assert r.status_code == 200
    assert "title" in r.json()
    r = client.post("/v1/walmai/system/window", json={"action": "move"})
    assert r.status_code == 400

    # --- Power: unknown action rejected; cancel_shutdown is always safe -----
    r = client.post("/v1/walmai/system/power", json={"action": "explode"})
    assert r.status_code == 422  # pydantic pattern rejects it
    r = client.post("/v1/walmai/system/power", json={"action": "cancel_shutdown"})
    assert r.status_code == 200

    # --- Audit clear: removes everything, the clear itself is audited -------
    r = client.delete("/v1/walmai/system/audit")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    r = client.get("/v1/walmai/system/audit")
    actions = [e["action"] for e in r.json()["entries"]]
    assert actions == ["audit_cleared"]


def test_wave_out_packing():
    from walmai import system_access

    assert system_access._wave_out_packed(0.0) == 0
    assert system_access._wave_out_packed(1.0) == 0xFFFFFFFF
    # 0.25 -> 16383.75 rounds to 16384 (0x4000) in both channels
    assert system_access._wave_out_packed(0.25) == (0x4000 << 16) | 0x4000
    # clamped, never overflows the 16-bit channels
    assert system_access._wave_out_packed(-1.0) == 0
    assert system_access._wave_out_packed(2.0) == 0xFFFFFFFF


def test_routes_schedules_and_teams(client):
    r = client.post("/v1/walmai/schedules", json={"prompt": "hi", "schedule_type": "interval", "schedule_value": "60"})
    assert r.status_code == 200
    task_id = r.json()["task"]["id"]
    r = client.get("/v1/walmai/schedules")
    assert any(t["id"] == task_id for t in r.json()["tasks"])
    r = client.delete(f"/v1/walmai/schedules/{task_id}")
    assert r.status_code == 200

    r = client.post("/v1/walmai/schedules", json={"prompt": "hi", "schedule_type": "bogus", "schedule_value": "60"})
    assert r.status_code == 422  # pydantic pattern rejects it

    r = client.post("/v1/walmai/teams", json={"name": "T", "roles": [{"name": "a", "system_prompt": "A"}]})
    assert r.status_code == 200
    team_id = r.json()["team"]["id"]
    r = client.post(f"/v1/walmai/teams/{team_id}/run", json={"task": "do the thing"})
    assert r.status_code == 200
    assert len(r.json()["outputs"]) == 1
    r = client.delete(f"/v1/walmai/teams/{team_id}")
    assert r.status_code == 200


def test_routes_skills(client):
    r = client.post(
        "/v1/walmai/skills",
        json={"name": "route-skill", "description": "d", "steps": [{"tool": "calculator", "args": {"expression": "1+1"}, "output_key": "v"}]},
    )
    assert r.status_code == 200
    r = client.get("/v1/walmai/skills")
    body = r.json()
    assert any(s["name"] == "route-skill" for s in body["installed"])
    r = client.post("/v1/walmai/skills/route-skill/run", json={"context": {}})
    assert r.status_code == 200
    r = client.delete("/v1/walmai/skills/route-skill")
    assert r.status_code == 200


def test_routes_llamacpp_inference(client, tmp_path):
    r = client.post("/v1/walmai/inference/llamacpp", json={"host": "http://127.0.0.1:9999", "api_key": "sk-x"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and body["restart_required"] is True
    r = client.get("/v1/walmai/inference/llamacpp")
    assert r.json()["host"] == "http://127.0.0.1:9999"
    assert r.json()["api_key_set"] is True

    r = client.post("/v1/walmai/inference/llamacpp", json={"host": "", "clear": True})
    assert r.status_code == 200
    r = client.get("/v1/walmai/inference/llamacpp")
    assert r.json()["host"] == ""
    assert r.json()["api_key_set"] is False