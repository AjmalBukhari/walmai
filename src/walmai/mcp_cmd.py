"""``walmai mcp`` — WalmAI as a stdio MCP server (DeskDive's ``mcp`` port).

Exposes the WalmAI tool surface — the JARVIS brain, system control, skills,
vitals — to MCP hosts (OpenCode, Claude Code, Cursor, Codex) over
newline-delimited JSON-RPC 2.0 on stdin/stdout. Everything diagnostic goes
to stderr so stdout stays pure protocol.

Tools
-----
ask               JARVIS answers (persona + LIVE system context per request)
system_vitals     RAM / disk / uptime / OS / hostname / battery
volume_get        master volume (waveOut round-trip)
volume_set        set master volume 0..1
screenshot        primary monitor -> PNG path
foreground_window focused window title + hwnd (DeskDive ``desktop_observe``)
window_action     minimise / restore / move / close (``desktop_act``)
power_action      lock / sleep / shutdown / cancel_shutdown
mouse_position    cursor coordinates
skills_list       installed skills + which are activated
skills_set_active replace the activated-skill set
audit_tail        recent system-access actions
session_status    server + engine + skills readiness snapshot

Destructive gate
----------------
``power_action("shutdown")`` requires ``confirm: true`` — the MCP port of
DeskDive's ``Confirm`` gate. Without it the call answers what *would*
happen and changes nothing.
"""

from __future__ import annotations

import json
import os
import sys
import time
import traceback
from typing import Any

_PROTOCOL_VERSION = "2024-11-05"


def _log(msg: str) -> None:
    """Diagnostics -> stderr (stdout is the protocol channel)."""
    try:
        err = sys.stderr
        if err is None:
            return
        err.write(f"[walmai mcp] {msg}\n")
        err.flush()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Engine resolution (mirrors serve_cmd: the Settings provider choice wins)
# ---------------------------------------------------------------------------

_ENGINE_CACHE: dict[str, Any] = {}


def resolve_engine() -> tuple[str, Any, str]:
    """Return ``(engine_name, engine, model)`` — cached per process."""
    if _ENGINE_CACHE:
        return _ENGINE_CACHE["name"], _ENGINE_CACHE["engine"], _ENGINE_CACHE["model"]
    from openjarvis.core.config import load_config as oj_load_config
    from openjarvis.engine import get_engine
    from openjarvis.intelligence import register_builtin_models

    register_builtin_models()
    oj_config = oj_load_config()

    from walmai import config as wconfig

    wcfg = wconfig.load_config()
    preferred_provider = (wcfg.inference.provider or "").strip()
    preferred_model = (wcfg.inference.model or "").strip()
    if preferred_model:
        try:
            oj_config.intelligence.default_model = preferred_model
        except Exception:
            pass
    from walmai.automation_routes import _CLOUD_ENV_KEYS

    engine_key = preferred_provider
    if engine_key in _CLOUD_ENV_KEYS:
        engine_key = "cloud"
    # WalmAI's custom llama.cpp host (Settings → Inference) routes discovery
    # to the user's server — exactly like serve_cmd does, so the MCP server,
    # bench and CLI chat all talk to the same engine the API server uses.
    if wcfg.inference.llamacpp_host:
        try:
            oj_config.engine.llamacpp.host = wcfg.inference.llamacpp_host
        except Exception:
            pass
    if engine_key and wcfg.inference.base_url:
        try:
            from openjarvis.engine._discovery import _HOST_MAP
            from openjarvis.engine.openai_compat_engines import normalize_openai_base_url

            host_attr = _HOST_MAP.get(engine_key)
            if host_attr:
                setattr(oj_config.engine, host_attr, normalize_openai_base_url(wcfg.inference.base_url))
        except Exception:
            pass

    resolved = get_engine(oj_config, engine_key=engine_key or None)
    if resolved is None:
        raise RuntimeError(
            f"No inference engine available for '{preferred_provider or 'auto'}'. "
            "Start llama.cpp / Ollama / vLLM, or set cloud API keys (walmai doctor)."
        )
    engine_name, engine = resolved
    model = getattr(getattr(oj_config, "intelligence", None), "default_model", "") or ""
    try:
        available = engine.list_models() or []
        if available and (not model or model not in available):
            model = available[0]
    except Exception:
        pass
    model = model or engine_name
    _ENGINE_CACHE.update({"name": engine_name, "engine": engine, "model": model})
    return engine_name, engine, model


def _persona_and_context() -> str:
    """JARVIS persona + activated skills + LIVE system context, per request."""
    from walmai import automation, branding, system_access

    parts = [branding.persona_system_prompt()]
    try:
        skills = automation.active_skills_prompt()
        if skills and skills.strip():
            parts.append(skills.strip())
    except Exception:
        pass
    try:
        ctx = system_access.context_prompt()
        if ctx and ctx.strip():
            parts.append(ctx.strip())
    except Exception:
        pass
    return "\n\n".join(p for p in parts if p and p.strip())


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------


def _tool_ask(arguments: dict[str, Any]) -> dict[str, Any]:
    prompt = str(arguments.get("prompt") or "").strip()
    if not prompt:
        return {"error": "prompt is required"}
    max_tokens = int(arguments.get("max_tokens") or 2048)
    system = arguments.get("system") or _persona_and_context()
    _name, engine, model = resolve_engine()
    from walmai.automation import to_engine_messages

    messages = to_engine_messages(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]
    )
    out = engine.generate(messages, model=model, temperature=0.7, max_tokens=max_tokens)
    if isinstance(out, dict):
        content = out.get("content")
        if content is None:
            content = out.get("text", "")
    else:
        content = getattr(out, "content", None)
        if content is None:
            content = str(out)
    return {"reply": str(content or ""), "model": model}


def _tool_system_vitals(_arguments: dict[str, Any]) -> dict[str, Any]:
    from walmai import system_access

    return system_access.info()


def _tool_volume_get(_arguments: dict[str, Any]) -> dict[str, Any]:
    from walmai import system_access

    level = system_access.volume_get()
    return {"volume": level, "available": level is not None}


def _tool_volume_set(arguments: dict[str, Any]) -> dict[str, Any]:
    from walmai import system_access

    level = float(arguments.get("level", -1))
    if not 0.0 <= level <= 1.0:
        return {"error": f"level must be 0..1, got {level}"}
    applied = system_access.volume_set(level)
    return {"ok": True, "volume": applied}


def _tool_screenshot(_arguments: dict[str, Any]) -> dict[str, Any]:
    from walmai import system_access

    path = system_access.screenshot()
    return {"ok": True, "path": str(path)}


def _tool_foreground_window(_arguments: dict[str, Any]) -> dict[str, Any]:
    from walmai import system_access

    return system_access.foreground_window()


def _tool_window_action(arguments: dict[str, Any]) -> dict[str, Any]:
    from walmai import system_access

    action = str(arguments.get("action") or "").strip()
    if action not in ("minimise", "minimize", "restore", "move", "close", "maximise", "maximize"):
        return {"error": f"unknown window action '{action}'", "allowed": ["minimise", "restore", "move", "close", "maximise"]}
    x = arguments.get("x")
    y = arguments.get("y")
    result = system_access.window_action(
        action,
        int(x) if x is not None else None,
        int(y) if y is not None else None,
    )
    return {"ok": True, "action": action, "result": result}


_DESTRUCTIVE_POWERS = ("shutdown",)


def _tool_power_action(arguments: dict[str, Any]) -> dict[str, Any]:
    from walmai import system_access

    action = str(arguments.get("action") or "").strip()
    if action not in ("lock", "sleep", "shutdown", "cancel_shutdown"):
        return {"error": f"unknown power action '{action}'", "allowed": ["lock", "sleep", "shutdown", "cancel_shutdown"]}
    # DeskDive's Confirm gate: destructive actions need an explicit confirm.
    if action in _DESTRUCTIVE_POWERS and not arguments.get("confirm"):
        return {
            "ok": False,
            "destructive": True,
            "needs_confirm": True,
            "detail": "Shutdown is destructive - repeat with confirm=true to execute.",
        }
    result = system_access.power_action(action)
    return {"ok": True, "action": action, "result": result}


def _tool_mouse_position(_arguments: dict[str, Any]) -> dict[str, Any]:
    from walmai import system_access

    x, y = system_access.cursor_pos()
    return {"x": x, "y": y}


def _tool_skills_list(_arguments: dict[str, Any]) -> dict[str, Any]:
    from walmai import automation

    skills = automation.installed_skills()
    active = set(automation.active_skill_names())
    return {
        "installed": len(skills),
        "active": sorted(active),
        "skills": [
            {
                "name": s.get("name"),
                "description": (s.get("description") or "")[:120],
                "active": s.get("name") in active,
            }
            for s in skills[:200]
        ],
    }


def _tool_skills_set_active(arguments: dict[str, Any]) -> dict[str, Any]:
    from walmai import automation

    names = arguments.get("names")
    if not isinstance(names, list):
        return {"error": "names must be a list of skill names"}
    applied = automation.set_active_skills([str(n) for n in names])
    return {"ok": True, "active": applied}


def _tool_audit_tail(arguments: dict[str, Any]) -> dict[str, Any]:
    from walmai import system_access

    limit = int(arguments.get("limit") or 20)
    return {"entries": system_access.audit_tail(max(1, min(limit, 500)))}


def _tool_session_status(_arguments: dict[str, Any]) -> dict[str, Any]:
    """Readiness snapshot: what THIS process can honestly see."""
    from walmai import automation, branding
    from walmai.cli import _server_state, _pid_alive

    out: dict[str, Any] = {"ai_name": branding.get_name()}
    state = _server_state()
    if state and _pid_alive(state.get("pid", -1)):
        out["server"] = {"running": True, "url": f"http://{state['host']}:{state['port']}"}
    else:
        out["server"] = {"running": False}
    try:
        engine_name, _engine, model = resolve_engine()
        out["engine"] = {"name": engine_name, "model": model}
    except Exception as exc:
        out["engine"] = {"name": None, "error": str(exc)}
    try:
        out["skills"] = {
            "installed": len(automation.installed_skills()),
            "active": automation.active_skill_names(),
        }
    except Exception:
        pass
    return out


# ---------------------------------------------------------------------------
# Tool registry (name -> {description, inputSchema, handler})
# ---------------------------------------------------------------------------

TOOLS: dict[str, dict[str, Any]] = {
    "ask": {
        "description": (
            "Ask the AI (persona + live system context). Returns the assistant's "
            "markdown-formatted reply. This is the brain - use it for anything "
            "conversational or analytical."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "The question or instruction."},
                "max_tokens": {"type": "integer", "description": "Response budget (default 2048)."},
                "system": {"type": "string", "description": "Override the system prompt (default: JARVIS persona + live context)."},
            },
            "required": ["prompt"],
        },
        "handler": _tool_ask,
    },
    "system_vitals": {
        "description": "Real device vitals: RAM, disk, uptime, OS, hostname, battery (measured, never modelled).",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": _tool_system_vitals,
    },
    "volume_get": {
        "description": "Master output volume 0..1 via the waveOut endpoint (None when no audio endpoint exists).",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": _tool_volume_get,
    },
    "volume_set": {
        "description": "Set the master output volume (0..1).",
        "inputSchema": {
            "type": "object",
            "properties": {"level": {"type": "number", "description": "Volume level 0..1."}},
            "required": ["level"],
        },
        "handler": _tool_volume_set,
    },
    "screenshot": {
        "description": "Capture the primary monitor to a PNG; returns the file path.",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": _tool_screenshot,
    },
    "foreground_window": {
        "description": "The focused window: title and hwnd (empty title/hwnd 0 when nothing is focused).",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": _tool_foreground_window,
    },
    "window_action": {
        "description": "Control the focused window: minimise, restore, move (x,y), close, maximise.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["minimise", "restore", "move", "close", "maximise"]},
                "x": {"type": "integer", "description": "Target x for 'move'."},
                "y": {"type": "integer", "description": "Target y for 'move'."},
            },
            "required": ["action"],
        },
        "handler": _tool_window_action,
    },
    "power_action": {
        "description": "OS power action: lock, sleep, shutdown (destructive - needs confirm=true), cancel_shutdown.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["lock", "sleep", "shutdown", "cancel_shutdown"]},
                "confirm": {"type": "boolean", "description": "Required true for destructive actions (shutdown)."},
            },
            "required": ["action"],
        },
        "handler": _tool_power_action,
    },
    "mouse_position": {
        "description": "Current cursor coordinates in physical pixels.",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": _tool_mouse_position,
    },
    "skills_list": {
        "description": "Installed SKILL.md skills and which are activated (injected into the persona).",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": _tool_skills_list,
    },
    "skills_set_active": {
        "description": "Replace the activated-skill set (activated skills are injected into every chat persona).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "names": {"type": "array", "items": {"type": "string"}, "description": "Skill names to activate."},
            },
            "required": ["names"],
        },
        "handler": _tool_skills_set_active,
    },
    "audit_tail": {
        "description": "Recent system-access audit entries (newest last).",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "description": "Max entries (default 20)."}},
        },
        "handler": _tool_audit_tail,
    },
    "session_status": {
        "description": "Readiness snapshot: AI name, server, engine/model, skills counts.",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": _tool_session_status,
    },
}


def tool_specs() -> list[dict[str, Any]]:
    return [
        {"name": name, "description": spec["description"], "inputSchema": spec["inputSchema"]}
        for name, spec in TOOLS.items()
    ]


# ---------------------------------------------------------------------------
# JSON-RPC dispatch
# ---------------------------------------------------------------------------


def _result(result: Any, req_id: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _error(code: int, message: str, req_id: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def handle_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """One JSON-RPC message in, one response out (None for notifications)."""
    method = str(msg.get("method") or "")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    if method == "initialize":
        client_pv = params.get("protocolVersion")
        return _result(
            {
                "protocolVersion": client_pv if isinstance(client_pv, str) and client_pv else _PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "walmai", "version": _version()},
            },
            req_id,
        )
    if method in ("notifications/initialized", "initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return _result({}, req_id)
    if method == "tools/list":
        return _result({"tools": tool_specs()}, req_id)
    if method == "tools/call":
        name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        spec = TOOLS.get(name)
        if spec is None:
            return _error(-32602, f"Unknown tool '{name}'. Available: {', '.join(sorted(TOOLS))}", req_id)
        try:
            payload = spec["handler"](arguments if isinstance(arguments, dict) else {})
        except Exception as exc:
            from walmai import system_access as _sa

            if isinstance(exc, _sa.SystemAccessDenied):
                return _result(
                    {"content": [{"type": "text", "text": json.dumps({"disabled": True, "detail": str(exc)})}],
                     "isError": False},
                    req_id,
                )
            if isinstance(exc, _sa.SystemAccessUnsupported):
                return _result(
                    {"content": [{"type": "text", "text": json.dumps({"unsupported": True, "detail": str(exc)})}],
                     "isError": False},
                    req_id,
                )
            _log(f"tool {name} failed: {exc}\n{traceback.format_exc(limit=3)}")
            return _result(
                {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}], "isError": True},
                req_id,
            )
        text = payload.get("reply") if isinstance(payload, dict) and "reply" in payload else json.dumps(payload, ensure_ascii=False, indent=2)
        return _result(
            {
                "content": [{"type": "text", "text": str(text)}],
                "isError": bool(isinstance(payload, dict) and payload.get("error")),
            },
            req_id,
        )
    if req_id is None:
        return None  # unknown notification
    return _error(-32601, f"Method not found: {method}", req_id)


def _version() -> str:
    from walmai import __version__

    return __version__


# ---------------------------------------------------------------------------
# stdio loop
# ---------------------------------------------------------------------------


def serve_stdio() -> None:
    """Read newline-delimited JSON-RPC from stdin, answer on stdout, log to stderr."""
    from walmai import branding

    _log(f"{branding.get_name()} MCP server starting (protocol {_PROTOCOL_VERSION}, {len(TOOLS)} tools)")
    out = sys.stdout
    if out is None:  # pythonw: no stdout - protocol replies would vanish
        out = open(os.devnull, "w", encoding="utf-8")
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError as exc:
                _log(f"bad JSON line ignored: {exc}")
                continue
            if not isinstance(msg, dict):
                continue
            try:
                resp = handle_message(msg)
            except Exception:
                _log(f"dispatch crash:\n{traceback.format_exc(limit=4)}")
                resp = _error(-32603, "Internal error", msg.get("id"))
            if resp is not None:
                out.write(json.dumps(resp, ensure_ascii=False) + "\n")
                out.flush()
    except (KeyboardInterrupt, EOFError):
        pass
    except BrokenPipeError:
        pass
    finally:
        _log("MCP server stopped (stdin closed)")


# ---------------------------------------------------------------------------
# print-config (host snippets with the resolved executable path)
# ---------------------------------------------------------------------------


def _command() -> list[str]:
    """The resolved command a host should spawn: absolute, space-safe."""
    exe = sys.executable
    if getattr(sys, "frozen", False):
        # Frozen build: the exe itself runs the stdio server (no console
        # script, no -m module search path exists in an installed build).
        return [exe, "--walmai-mcp"]
    # Prefer the console script when running under pythonw (no stdout pipe).
    try:
        scripts = os.path.join(os.path.dirname(os.path.dirname(exe)), "Scripts")
        walmai_exe = os.path.join(scripts, "walmai.exe")
        if os.name == "nt" and os.path.exists(walmai_exe):
            return [walmai_exe, "mcp"]
    except Exception:
        pass
    return [exe, "-m", "walmai", "mcp"]


def print_config() -> None:
    """Print MCP host config snippets (OpenCode, Claude Code, Cursor, Codex)."""
    cmd = _command()
    payload = {"mcpServers": {"walmai": {"command": cmd[0], "args": cmd[1:]}}}
    opencode_entry = {
        "type": "local",
        "command": cmd,
        "enabled": True,
    }
    out = sys.stdout
    if out is None:
        out = open(os.devnull, "w", encoding="utf-8")
    out.write("# WalmAI MCP server - add ONE of these entries to your host config:\n\n")
    out.write("## OpenCode (~/.config/opencode/opencode.json)\n")
    out.write(json.dumps({"mcp": {"servers": {"walmai": opencode_entry}}}, indent=2) + "\n\n")
    out.write("## Claude Code (.mcp.json) / Cursor (.cursor/mcp.json)\n")
    out.write(json.dumps(payload, indent=2) + "\n\n")
    out.write("## Codex (~/.codex/config.toml)\n")
    out.write("[mcp_servers.walmai]\n")
    out.write(f'command = "{cmd[0]}"\n')
    out.write("args = [" + ", ".join(json.dumps(a) for a in cmd[1:]) + "]\n")
    out.flush()


__all__ = ["serve_stdio", "print_config", "handle_message", "tool_specs", "TOOLS", "resolve_engine"]