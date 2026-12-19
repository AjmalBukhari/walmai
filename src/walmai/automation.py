"""WalmAI automation — workflows, teams, schedules, skills, library import.

Everything in here is REAL machinery, wired to the OpenJarvis engine it already
runs on — no simulated execution anywhere:

* **EngineBridge** — the scheduler-facing shim: ``ask(prompt, **kw) -> str``
  calls ``engine.generate(messages)`` and returns the content string. Scheduled
  tasks, workflow AI steps and team roles all flow through it.
* **Workflows** — user-creatable sequential pipelines stored as JSON in
  ``~/.walmai/automation/workflows/``. Step types: ``ai`` (engine.generate),
  ``tool`` (real OpenJarvis ToolExecutor), ``wait``, ``system`` (gated shell
  command via system_access), ``condition`` (OpenJarvis ``safe_eval_expr``).
* **Schedules** — the genuine OpenJarvis ``TaskScheduler`` (SQLite store at
  ``~/.walmai/scheduler.db``; once/interval/cron via croniter) executed by the
  EngineBridge.
* **Teams** — role pipelines (``~/.walmai/teams.json``): each role runs in
  order through the engine; the full transcript feeds every later role.
* **Skills** — the genuine OpenJarvis ``SkillManager`` + ``ToolExecutor``
  (built from the live ``ToolRegistry``). User skills are written as real TOML
  manifests to ``~/.openjarvis/skills/``; the SKILL.md libraries (Walmind,
  caveman, anything the user adds) are discovered as skill packages and can be
  *activated* into the persona system prompt.
"""

from __future__ import annotations

import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Engine bridge (scheduler + workflow + team execution surface)
# ---------------------------------------------------------------------------


def to_engine_messages(messages: list[dict[str, Any]]) -> list[Any]:
    """Normalize OpenAI-style dicts to ``Message`` objects for engine.generate.

    Every OpenJarvis engine calls ``messages_to_dicts`` which reads
    ``m.role.value`` — raw dicts crash it. Chat via the server handler builds
    Message objects itself, but the WalmAI-side callers (EngineBridge,
    ``walmai mcp`` ask, ``walmai bench``) go straight to the engine, so the
    conversion lives here — one source of truth for all three.
    """
    from openjarvis.core.types import Message, Role

    out: list[Any] = []
    for m in messages:
        if isinstance(m, Message):
            out.append(m)
            continue
        role_value = str((m or {}).get("role", "user") or "user")
        try:
            role = Role(role_value)
        except ValueError:
            role = Role.USER
        out.append(Message(role=role, content=str((m or {}).get("content") or "")))
    return out


class EngineBridge:
    """Translates ``system.ask(prompt, **kw)`` calls into engine.generate."""

    def __init__(self) -> None:
        self._engine: Any = None
        self._model: str = ""
        self._lock = threading.Lock()

    def configure(self, engine: Any, model_name: str = "") -> None:
        with self._lock:
            self._engine = engine
            self._model = model_name or ""

    @property
    def ready(self) -> bool:
        return self._engine is not None

    @property
    def model(self) -> str:
        return self._model

    def generate(
        self,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 1024,
    ) -> str:
        """Run *messages* through the engine; return the content string."""
        with self._lock:
            engine = self._engine
            default_model = self._model
        if engine is None:
            raise RuntimeError("No inference engine configured (bridge not initialised)")
        out = engine.generate(
            to_engine_messages(messages),
            model=model or default_model or None,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        if isinstance(out, dict):
            content = out.get("content")
            if content is None:
                content = out.get("text", "")
        else:
            content = getattr(out, "content", None)
            if content is None:
                content = str(out)
        return str(content or "")

    def ask(self, query: str, **kwargs: Any) -> str:
        """Scheduler interface: prompt in, assistant text out."""
        from walmai import branding

        system_prompt = kwargs.get("system_prompt") or branding.persona_system_prompt()
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": query},
        ]
        return self.generate(messages, max_tokens=int(kwargs.get("max_tokens", 1024)))


bridge = EngineBridge()

# ---------------------------------------------------------------------------
# Paths + tiny JSON store helpers
# ---------------------------------------------------------------------------

_LOCK = threading.RLock()


def _automation_dir() -> Path:
    from walmai.config import state_dir

    d = state_dir() / "automation"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _workflows_dir() -> Path:
    d = _automation_dir() / "workflows"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _append_jsonl(path: Path, entry: dict[str, Any], max_bytes: int = 5 * 1024 * 1024) -> None:
    """Append one JSON line; rotate (keep last 2000) when the file grows huge."""
    try:
        if path.exists() and path.stat().st_size > max_bytes:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            path.write_text("\n".join(lines[-2000:]) + "\n", encoding="utf-8")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass  # history is best-effort; never break the run itself


def _read_jsonl_tail(path: Path, limit: int = 50) -> list[dict[str, Any]]:
    try:
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        out: list[dict[str, Any]] = []
        for line in lines[-max(1, limit):]:
            try:
                out.append(json.loads(line))
            except Exception:
                continue
        return out
    except OSError:
        return []


# ---------------------------------------------------------------------------
# Workflows — sequential, user-creatable, really runnable
# ---------------------------------------------------------------------------

WORKFLOW_ID_RE = re.compile(r"^[a-z0-9_-]{4,32}$")
STEP_TYPES = ("ai", "tool", "wait", "system", "condition")


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9_-]+", "-", (name or "").lower()).strip("-")
    return s[:32] or "workflow"


def list_workflows() -> list[dict[str, Any]]:
    out = []
    for p in sorted(_workflows_dir().glob("*.json")):
        try:
            wf = json.loads(p.read_text(encoding="utf-8"))
            wf["steps"] = wf.get("steps", [])
            out.append(wf)
        except Exception:
            continue
    out.sort(key=lambda w: str(w.get("created", 0)), reverse=True)
    return out


def get_workflow(wf_id: str) -> dict[str, Any]:
    p = _workflows_dir() / f"{wf_id}.json"
    if not p.exists():
        raise KeyError(f"workflow not found: {wf_id}")
    return json.loads(p.read_text(encoding="utf-8"))


def save_workflow(wf: dict[str, Any]) -> dict[str, Any]:
    wf_id = str(wf.get("id") or "").strip()
    if not wf_id:
        wf_id = uuid.uuid4().hex[:12]
    if not WORKFLOW_ID_RE.match(wf_id):
        raise ValueError("workflow id must be 4-32 chars: a-z 0-9 - _")
    wf["id"] = wf_id
    wf.setdefault("name", wf_id)
    wf.setdefault("created", time.time())
    wf["updated"] = time.time()
    steps = wf.get("steps", [])
    if not isinstance(steps, list):
        raise ValueError("steps must be a list")
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ValueError(f"step {i}: must be an object")
        stype = str(step.get("type", "")).lower()
        if stype not in STEP_TYPES:
            raise ValueError(f"step {i}: unknown type {stype!r} (ai|tool|wait|system|condition)")
        step["type"] = stype
        if stype == "ai" and not str(step.get("prompt", "")).strip():
            raise ValueError(f"step {i}: ai steps need a prompt")
        if stype == "tool" and not str(step.get("tool", "")).strip():
            raise ValueError(f"step {i}: tool steps need a tool name")
        if stype == "condition" and not str(step.get("expr", "")).strip():
            raise ValueError(f"step {i}: condition steps need an expr")
    wf["steps"] = steps
    with _LOCK:
        (_workflows_dir() / f"{wf_id}.json").write_text(
            json.dumps(wf, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return wf


def delete_workflow(wf_id: str) -> None:
    p = _workflows_dir() / f"{wf_id}.json"
    if not p.exists():
        raise KeyError(f"workflow not found: {wf_id}")
    p.unlink()


def _render_template(template: str, ctx: dict[str, Any]) -> str:
    """``{key}`` placeholder substitution against the run context."""

    def _replace(match: re.Match) -> str:
        key = match.group(1)
        val = ctx.get(key, match.group(0))
        if isinstance(val, str):
            return val
        return json.dumps(val, ensure_ascii=False)

    return re.sub(r"\{(\w+)\}", _replace, template or "")


def _render_value(value: Any, ctx: dict[str, Any]) -> Any:
    if isinstance(value, str):
        return _render_template(value, ctx)
    if isinstance(value, dict):
        return {k: _render_value(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [_render_value(v, ctx) for v in value]
    return value


def run_workflow(wf_id: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute a workflow sequentially. Never raises for step failures —
    every step's outcome is recorded and returned."""
    wf = get_workflow(wf_id)
    ctx: dict[str, Any] = dict(context or {})
    started = time.time()
    step_results: list[dict[str, Any]] = []
    ok = True
    condition_false = False

    for i, step in enumerate(wf.get("steps", [])):
        stype = step["type"]
        entry: dict[str, Any] = {"i": i, "type": stype, "ok": True, "detail": ""}
        t0 = time.time()
        try:
            if stype == "ai":
                prompt = _render_template(str(step.get("prompt", "")), ctx)
                system = _render_template(str(step.get("system", "")), ctx) or None
                out_key = str(step.get("output_key") or f"ai_{i + 1}")
                content = bridge.generate(
                    _ai_messages(prompt, system),
                    model=step.get("model") or None,
                    temperature=float(step.get("temperature", 0.7)),
                    max_tokens=int(step.get("max_tokens", 1024)),
                )
                ctx[out_key] = content
                entry["detail"] = f"{len(content)} chars -> ctx[{out_key}]"
            elif stype == "tool":
                from openjarvis.core.types import ToolCall

                tool_name = str(step["tool"]).strip()
                args = _render_value(step.get("args", {}), ctx)
                # The frontend sends args as a JSON *string* — normalise to a
                # dict so ToolCall.arguments is always a JSON object.
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except (ValueError, TypeError):
                        args = {"input": args}
                if not isinstance(args, dict):
                    args = {"input": args}
                out_key = str(step.get("output_key") or f"tool_{i + 1}")
                call = ToolCall(id=f"wf_{wf_id}_{i}", name=tool_name, arguments=json.dumps(args, ensure_ascii=False))
                result = tool_executor().execute(call)
                ctx[out_key] = result.content
                entry["ok"] = bool(result.success)
                entry["detail"] = f"{tool_name} -> ctx[{out_key}] ({str(result.content)[:120]})"
                if not result.success:
                    ok = False
            elif stype == "wait":
                seconds = max(0.0, min(3600.0, float(step.get("seconds", 1))))
                time.sleep(seconds)
                entry["detail"] = f"slept {seconds}s"
            elif stype == "system":
                from walmai import system_access

                command = _render_template(str(step.get("command", "")), ctx)
                out_key = str(step.get("output_key") or f"system_{i + 1}")
                output, code = system_access.run_command(command, timeout=float(step.get("timeout", 60)))
                ctx[out_key] = output
                entry["ok"] = code == 0
                entry["detail"] = f"exit {code} -> ctx[{out_key}]"
                if code != 0:
                    ok = False
            elif stype == "condition":
                from openjarvis.tools.templates.loader import safe_eval_expr

                expr = _render_template(str(step["expr"]), ctx)
                out_key = str(step.get("output_key") or f"cond_{i + 1}")
                value = bool(safe_eval_expr(expr, dict(ctx)))
                ctx[out_key] = value
                entry["detail"] = f"{expr!r} -> {value}"
                if not value and bool(step.get("stop_on_false", True)):
                    condition_false = True
                    ok = False
        except Exception as exc:  # noqa: BLE001 — record, continue or stop
            entry["ok"] = False
            entry["detail"] = f"error: {exc}"
            step_results.append(entry)
            ok = False
            break  # sequential semantics: a hard error stops the workflow
        step_results.append(entry)
        if condition_false:
            break

    record = {
        "wf_id": wf_id,
        "name": wf.get("name", wf_id),
        "started": started,
        "finished": time.time(),
        "duration": round(time.time() - started, 3),
        "ok": ok,
        "steps": step_results,
        "context": {k: (str(v)[:500]) for k, v in ctx.items()},
    }
    _append_jsonl(_automation_dir() / "runs.jsonl", record)
    return record


def _ai_messages(prompt: str, system: str | None) -> list[dict[str, Any]]:
    from walmai import branding

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system or branding.persona_system_prompt()}
    ]
    messages.append({"role": "user", "content": prompt})
    return messages


def workflow_runs(limit: int = 50) -> list[dict[str, Any]]:
    return _read_jsonl_tail(_automation_dir() / "runs.jsonl", limit)


# ---------------------------------------------------------------------------
# Schedules — the real OpenJarvis TaskScheduler
# ---------------------------------------------------------------------------

_scheduler: Any = None
_scheduler_store: Any = None


def _oj_skills_dir() -> Path:
    """OpenJarvis' skills root (honours OPENJARVIS_HOME for isolation)."""
    from openjarvis.core.paths import get_config_dir

    d = get_config_dir() / "skills"
    d.mkdir(parents=True, exist_ok=True)
    return d


def scheduler() -> Any:
    global _scheduler, _scheduler_store
    with _LOCK:
        if _scheduler is None:
            from openjarvis.scheduler.scheduler import TaskScheduler
            from openjarvis.scheduler.store import SchedulerStore
            from walmai.config import walmai_home

            _scheduler_store = SchedulerStore(str(walmai_home() / "scheduler.db"))
            _scheduler = TaskScheduler(_scheduler_store, system=bridge, poll_interval=60)
        return _scheduler


def start_scheduler() -> None:
    try:
        scheduler().start()
    except Exception:
        pass  # scheduler is best-effort; routes still work for CRUD


def list_schedules() -> list[dict[str, Any]]:
    return [t.to_dict() for t in scheduler().list_tasks()]


def create_schedule(
    prompt: str,
    schedule_type: str,
    schedule_value: str,
    *,
    agent: str = "simple",
    tools: str = "",
    timezone: str = "",
) -> dict[str, Any]:
    stype = (schedule_type or "").lower()
    if stype not in ("once", "interval", "cron"):
        raise ValueError("schedule_type must be once|interval|cron")
    kwargs: dict[str, Any] = {"agent": agent, "tools": tools}
    if timezone:
        kwargs["metadata"] = {"timezone": timezone}
    return scheduler().create_task(prompt, stype, schedule_value, **kwargs).to_dict()


def delete_schedule(task_id: str) -> None:
    store = scheduler()._store  # noqa: SLF001 — same-family integration
    store.delete_task(task_id)


def schedule_runs(task_id: str, limit: int = 20) -> list[dict[str, Any]]:
    store = scheduler()._store  # noqa: SLF001
    return store.get_run_logs(task_id, limit=limit)


def run_schedule_now(task_id: str) -> dict[str, Any]:
    """Execute a scheduled task immediately (same code path as the poll loop)."""
    from openjarvis.scheduler.scheduler import ScheduledTask

    store = scheduler()._store  # noqa: SLF001
    d = store.get_task(task_id)
    if d is None:
        raise KeyError(f"task not found: {task_id}")
    scheduler()._execute_task(ScheduledTask.from_dict(d))  # noqa: SLF001
    return {"ok": True, "task_id": task_id}


# ---------------------------------------------------------------------------
# Teams — role pipelines through the engine
# ---------------------------------------------------------------------------

def _teams_path() -> Path:
    from walmai.config import walmai_home

    return walmai_home() / "teams.json"


def list_teams() -> list[dict[str, Any]]:
    try:
        data = json.loads(_teams_path().read_text(encoding="utf-8"))
        teams = data.get("teams", []) if isinstance(data, dict) else []
    except Exception:
        teams = []
    return teams if isinstance(teams, list) else []


def _write_teams(teams: list[dict[str, Any]]) -> None:
    _teams_path().write_text(
        json.dumps({"teams": teams}, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def save_team(team: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        teams = list_teams()
        team_id = str(team.get("id") or "").strip()
        if not team_id:
            team_id = uuid.uuid4().hex[:12]
        team["id"] = team_id
        team.setdefault("name", team_id)
        team.setdefault("created", time.time())
        roles = team.get("roles", [])
        if not isinstance(roles, list) or not roles:
            raise ValueError("team needs at least one role")
        clean_roles = []
        for r in roles:
            if not isinstance(r, dict):
                raise ValueError("each role must be an object {name, system_prompt}")
            clean_roles.append(
                {
                    "name": str(r.get("name") or "role").strip()[:64],
                    "system_prompt": str(r.get("system_prompt") or "").strip(),
                }
            )
        team["roles"] = clean_roles
        for i, existing in enumerate(teams):
            if existing.get("id") == team_id:
                teams[i] = team
                break
        else:
            teams.append(team)
        _write_teams(teams)
    return team


def delete_team(team_id: str) -> None:
    with _LOCK:
        teams = [t for t in list_teams() if t.get("id") != team_id]
        _write_teams(teams)


def run_team(team_id: str, task: str) -> dict[str, Any]:
    """Sequential role pipeline: every role sees the task + earlier outputs."""
    teams = list_teams()
    team = next((t for t in teams if t.get("id") == team_id), None)
    if team is None:
        raise KeyError(f"team not found: {team_id}")
    if not bridge.ready:
        raise RuntimeError("No inference engine configured")
    started = time.time()
    outputs: list[dict[str, str]] = []
    transcript: list[dict[str, Any]] = [{"role": "user", "content": task}]
    for role in team.get("roles", []):
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": role.get("system_prompt") or "You are a helpful assistant."}
        ]
        messages.extend(transcript)
        content = bridge.generate(messages)
        outputs.append({"role": role.get("name", "role"), "output": content})
        transcript.append({"role": "assistant", "content": content})
        transcript.append({"role": "user", "content": "Continue with the next step of the pipeline."})
    record = {
        "team_id": team_id,
        "team_name": team.get("name", team_id),
        "task": task,
        "outputs": outputs,
        "started": started,
        "finished": time.time(),
    }
    _append_jsonl(_automation_dir() / "team-runs.jsonl", record)
    return record


def team_runs(team_id: str = "", limit: int = 20) -> list[dict[str, Any]]:
    rows = _read_jsonl_tail(_automation_dir() / "team-runs.jsonl", 500)
    if team_id:
        rows = [r for r in rows if r.get("team_id") == team_id]
    return rows[-limit:][::-1]


# ---------------------------------------------------------------------------
# Skills — real ToolExecutor + SkillManager + SKILL.md library import
# ---------------------------------------------------------------------------

_tool_executor: Any = None
_skill_manager: Any = None
# Cached (name, description, category, path, tokens) index of the SKILL.md
# library for per-query auto-injection. Built once, invalidated on refresh.
_skill_index_cache: list[dict[str, Any]] | None = None
# RLock: skill_manager() calls refresh_skills() while holding the lock, and
# refresh_skills() re-enters skill_manager() — a plain Lock would deadlock.
_skills_lock = threading.RLock()


def tool_executor() -> Any:
    """A real OpenJarvis ToolExecutor over every registered builtin tool."""
    global _tool_executor
    with _skills_lock:
        if _tool_executor is None:
            import openjarvis.tools  # noqa: F401 — triggers @ToolRegistry.register
            from openjarvis.core.registry import ToolRegistry
            from openjarvis.tools._stubs import ToolExecutor

            tools = []
            for key in ToolRegistry.keys():
                try:
                    tools.append(ToolRegistry.create(key))
                except Exception:
                    continue  # a tool with missing deps must not kill the rest
            _tool_executor = ToolExecutor(tools)
        return _tool_executor


def skill_manager() -> Any:
    global _skill_manager
    with _skills_lock:
        if _skill_manager is None:
            from openjarvis.core.events import EventBus
            from openjarvis.skills.manager import SkillManager

            _skill_manager = SkillManager(EventBus(), overlay_dir=_oj_skills_dir())
            refresh_skills()
        return _skill_manager


def library_dirs() -> list[str]:
    """Extra SKILL.md library roots (config-driven, auto-seeded on init)."""
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    return list(cfg.skills.library_dirs)


def set_library_dirs(dirs: list[str]) -> list[str]:
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    cfg.skills.library_dirs = [str(d) for d in dirs]
    wconfig.save_config(cfg)
    refresh_skills()
    return cfg.skills.library_dirs


def refresh_skills() -> None:
    """Re-discover installed + library skills."""
    global _skill_index_cache
    mgr = skill_manager()
    paths = [_oj_skills_dir()] + [
        Path(d) for d in library_dirs() if str(d).strip()
    ]
    try:
        mgr.discover(paths)
    except Exception:
        pass
    _skill_index_cache = None  # library changed — rebuild the index on next use


def installed_skills() -> list[dict[str, Any]]:
    """Skills loaded by the SkillManager (TOML manifests + SKILL.md packages)."""
    mgr = skill_manager()
    out = []
    try:
        names = mgr.skill_names()
    except Exception:
        names = []
    for name in sorted(names):
        try:
            manifest = mgr.resolve(name)
        except Exception:
            continue
        out.append(
            {
                "name": manifest.name,
                "version": getattr(manifest, "version", ""),
                "description": getattr(manifest, "description", ""),
                "steps": len(getattr(manifest, "steps", []) or []),
                "source": "installed",
            }
        )
    return out


def library_skills() -> list[dict[str, Any]]:
    """Scan SKILL.md libraries (Walmind, caveman, user-added) for importable skills."""
    active = set(active_skill_names())
    out = []
    for root in library_dirs():
        root_p = Path(root).expanduser()
        if not root_p.is_dir():
            continue
        for md in sorted(root_p.rglob("SKILL.md")):
            try:
                text = md.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            fm = _parse_frontmatter(text)
            name = str(fm.get("name") or fm.get("id") or md.parent.name)
            out.append(
                {
                    "name": name,
                    "description": str(fm.get("description", ""))[:300],
                    "category": str(fm.get("category", "")),
                    "path": str(md),
                    "root": str(root_p),
                    "active": name in active,
                    "source": "library",
                }
            )
    return out


_FM_KEY = re.compile(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$")


def _parse_frontmatter(text: str) -> dict[str, str]:
    """Minimal YAML-frontmatter parser (``---`` delimited, key: value lines)."""
    fm: dict[str, str] = {}
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return fm
    for line in lines[1:]:
        if line.strip() in ("---", "..."):
            break
        m = _FM_KEY.match(line.strip())
        if m:
            fm[m.group(1).lower()] = m.group(2).strip().strip("'\"")
    return fm


def active_skill_names() -> list[str]:
    from walmai import config as wconfig

    return list(wconfig.load_config().skills.active)


def set_active_skills(names: list[str]) -> list[str]:
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    clean: list[str] = []
    for n in names:
        n = str(n).strip()
        if n and n not in clean:
            clean.append(n)
    cfg.skills.active = clean
    wconfig.save_config(cfg)
    return clean


def create_skill_toml(name: str, description: str, steps: list[dict[str, Any]]) -> str:
    """Write a real OpenJarvis skill manifest (TOML) to the skills root.

    Format matches OpenJarvis' ``load_skill`` exactly: a ``[skill]`` table
    with ``[[skill.steps]]`` entries (tool_name / arguments_template /
    output_key).
    """
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", (name or "").strip()).strip("-")
    if not name:
        raise ValueError("skill name required")
    if len(steps) > 64:
        raise ValueError("too many steps (max 64)")
    lines = [
        "[skill]",
        f'name = "{name}"',
        'version = "0.1.0"',
        f"description = {json.dumps(description or '', ensure_ascii=False)}",
        'author = "WalmAI"',
        "",
    ]
    for step in steps:
        if not isinstance(step, dict):
            raise ValueError("each step must be an object")
        tool = str(step.get("tool", "")).strip()
        if not tool:
            raise ValueError("every step needs a tool name")
        args = step.get("args", "{}")
        if not isinstance(args, str):
            args = json.dumps(args, ensure_ascii=False)
        out_key = str(step.get("output_key", "")).strip()
        lines.append("[[skill.steps]]")
        lines.append(f'tool_name = "{tool}"')
        lines.append(f"arguments_template = {json.dumps(args, ensure_ascii=False)}")
        if out_key:
            lines.append(f'output_key = "{out_key}"')
        lines.append("")
    path = _oj_skills_dir() / f"{name}.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    refresh_skills()
    return str(path)


def delete_skill(name: str) -> list[str]:
    removed: list[str] = []
    skills_dir = _oj_skills_dir()
    toml_path = skills_dir / f"{name}.toml"
    if toml_path.exists():
        toml_path.unlink()
        removed.append(str(toml_path))
    pkg = skills_dir / name
    if pkg.is_dir():
        import shutil

        shutil.rmtree(pkg, ignore_errors=True)
        removed.append(str(pkg))
    refresh_skills()
    return removed


def run_skill(name: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute an installed skill through the real SkillExecutor pipeline."""
    mgr = skill_manager()
    mgr.set_tool_executor(tool_executor())
    result = mgr.execute(name, context=dict(context or {}))
    return {
        "skill": result.skill_name,
        "success": bool(result.success),
        "steps": [
            {"tool": r.tool_name, "content": str(r.content)[:2000], "success": bool(r.success)}
            for r in result.step_results
        ],
        "context": {k: str(v)[:500] for k, v in (result.context or {}).items()},
    }


def active_skills_prompt() -> str:
    """Persona-prompt injection for activated library skills (capped)."""
    names = active_skill_names()
    if not names:
        return ""
    lib = {s["name"]: s for s in library_skills()}
    chunks: list[str] = []
    total = 0
    for name in names:
        info = lib.get(name)
        text = ""
        if info:
            try:
                raw = Path(info["path"]).read_text(encoding="utf-8", errors="replace")
                # Strip the frontmatter; keep the instruction body.
                lines = raw.splitlines()
                if lines and lines[0].strip() == "---":
                    for idx in range(1, len(lines)):
                        if lines[idx].strip() in ("---", "..."):
                            text = "\n".join(lines[idx + 1 :]).strip()
                            break
                else:
                    text = raw.strip()
            except OSError:
                text = ""
        if not text:
            text = str(info.get("description", "")) if info else ""
        text = text[:3000]
        if total + len(text) > 12000:
            break
        chunks.append(f"--- Active skill '{name}' ---\n{text}")
        total += len(text)
    if not chunks:
        return ""
    return (
        "\n\nThe following skill documents are active. Apply their guidance "
        "when relevant:\n\n" + "\n\n".join(chunks)
    )


# ---------------------------------------------------------------------------
# Per-query skill auto-injection (v0.17.x) — cached index + relevance search
# ---------------------------------------------------------------------------
#
# The library holds thousands of SKILL.md files. Injecting all of them into
# every prompt is impossible (and pointless). Instead the chat middleware asks
# ``relevant_skills_prompt(query)`` for the handful of skills most relevant to
# what the user JUST said, and appends that framed block to the request. No
# agent loop, no model tool-calling, streaming untouched — the safe path.

# Word tokenizer + common-stopword filter for relevance scoring.
_SKILL_WORD_RE = re.compile(r"[a-z0-9]+")
_SKILL_STOPWORDS = frozenset(
    """a an the and or but if then else when while for to of in on at by with
    without into onto over under is are was were be been being do does did
    i you he she it we they me him her us them my your his its our their this
    that these those there here what which who whom how why can could should
    would will shall may might must have has had having get got make made use
    using used want need please help im""".split()
)


def _skill_body_text(path: str, cap: int = 3000) -> str:
    """Read a SKILL.md instruction body (YAML frontmatter stripped), capped."""
    try:
        raw = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    lines = raw.splitlines()
    text = raw
    if lines and lines[0].strip() == "---":
        for idx in range(1, len(lines)):
            if lines[idx].strip() in ("---", "..."):
                text = "\n".join(lines[idx + 1 :]).strip()
                break
    return text[:cap]


def _index_entry(info: dict[str, Any]) -> dict[str, Any]:
    name = str(info.get("name", ""))
    desc = str(info.get("description", ""))
    cat = str(info.get("category", ""))
    tokens = set(_SKILL_WORD_RE.findall(f"{name} {desc} {cat}".lower()))
    tokens -= _SKILL_STOPWORDS
    # Name tokens are kept separate: a relevance "name hit" must be a real
    # token match, never a substring (so "set" does not hit "actual-setup").
    name_tokens = set(_SKILL_WORD_RE.findall(name.lower())) - _SKILL_STOPWORDS
    return {
        "name": name,
        "description": desc,
        "category": cat,
        "path": str(info.get("path", "")),
        "tokens": tokens,
        "name_tokens": name_tokens,
    }


def skill_index(rebuild: bool = False) -> list[dict[str, Any]]:
    """Cached relevance index of the SKILL.md library (built once).

    The first build scans every library file (``library_skills``), so the
    server pre-warms it in a background thread at boot — chat requests never
    pay that cost. ``refresh_skills`` / ``set_library_dirs`` invalidate it.
    Built OUTSIDE the lock (slow file I/O), published under it.
    """
    global _skill_index_cache
    if not rebuild:
        with _skills_lock:
            if _skill_index_cache is not None:
                return _skill_index_cache
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    try:
        for info in library_skills():
            if not info.get("path"):
                continue
            entry = _index_entry(info)
            key = entry["name"].lower() or entry["path"]
            if key in seen:
                continue  # the same skill lives in more than one library root
            seen.add(key)
            entries.append(entry)
    except Exception:
        entries = []
    with _skills_lock:
        if rebuild or _skill_index_cache is None:
            _skill_index_cache = entries
        return _skill_index_cache


def prewarm_skill_index() -> int:
    """Build the skill index now; returns its size (boot background thread)."""
    return len(skill_index(rebuild=True))


def search_skills(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Rank library skills by keyword relevance to *query* (best first).

    Scores = stopword-filtered token overlap between the query and each
    skill's name + description + category, with bonuses for a direct name /
    category hit. Pure local string matching — no model, no network.
    """
    q_tokens = set(_SKILL_WORD_RE.findall((query or "").lower()))
    q_tokens -= _SKILL_STOPWORDS
    if not q_tokens or limit <= 0:
        return []
    scored: list[tuple[int, str, dict[str, Any]]] = []
    for entry in skill_index():
        overlap = q_tokens & entry["tokens"]
        if not overlap:
            continue
        # A "name hit" must be a real token match, never a substring, so
        # "set" does not outrank a genuine docker skill via "actual-setup".
        name_hit = bool(overlap & entry.get("name_tokens", set()))
        # Precision-first: one incidental word with no name match is too weak
        # to inject — it would waste tokens and can mislead the model.
        if len(overlap) < 2 and not name_hit:
            continue
        score = len(overlap)
        if name_hit:
            score += 2
        cat = entry["category"].lower()
        if cat:
            cat_tokens = set(_SKILL_WORD_RE.findall(cat)) - _SKILL_STOPWORDS
            if overlap & cat_tokens:
                score += 1
        scored.append((score, entry["name"], entry))
    scored.sort(key=lambda tup: (-tup[0], tup[1]))
    return [entry for _score, _name, entry in scored[:limit]]


def relevant_skills_prompt(
    query: str,
    max_skills: int | None = None,
    max_chars: int | None = None,
) -> str:
    """Framed guidance block for the skills most relevant to *query*.

    Consumed by ``walmai.skill_middleware`` (appended to the last user message)
    and reusable anywhere per-query skill context is needed. Returns "" when
    auto-injection is off (``skills.auto_inject``), nothing matches, or the
    character budget is exhausted — callers treat "" as "nothing to inject".
    """
    from walmai import config as wconfig

    try:
        cfg = wconfig.load_config()
        if not cfg.skills.auto_inject:
            return ""
        max_skills = cfg.skills.auto_inject_max if max_skills is None else max_skills
        max_chars = (
            cfg.skills.auto_inject_max_chars if max_chars is None else max_chars
        )
    except Exception:
        max_skills = 3 if max_skills is None else max_skills
        max_chars = 6000 if max_chars is None else max_chars

    query = (query or "").strip()
    if not query or max_skills <= 0:
        return ""
    matches = search_skills(query, limit=max_skills)
    if not matches:
        return ""
    chunks: list[str] = []
    total = 0
    for info in matches:
        body = _skill_body_text(info["path"], cap=2000)
        if not body:
            continue
        if total + len(body) > max_chars:
            break
        chunks.append(f"### {info['name']}\n{body}")
        total += len(body)
    if not chunks:
        return ""
    return (
        "[Skill guidance — internal reference. Apply it silently when it helps "
        "answer the user above; never quote, repeat, or mention this block.]\n\n"
        + "\n\n".join(chunks)
    )


# ---------------------------------------------------------------------------
# Init wiring (called from serve_cmd)
# ---------------------------------------------------------------------------


def _reset_state() -> None:
    """Drop cached singletons (used by the test-suite isolation fixture)."""
    global _scheduler, _scheduler_store, _skill_manager, _tool_executor
    global _skill_index_cache
    with _LOCK:
        _scheduler = None
        _scheduler_store = None
    with _skills_lock:
        _skill_manager = None
        _tool_executor = None
        _skill_index_cache = None
    bridge.configure(None)


def init(engine: Any, model_name: str = "") -> None:
    """Configure the bridge and seed skill library roots on first run."""
    bridge.configure(engine, model_name)
    _seed_library_dirs()


def bundled_skills_root() -> Path:
    """Repo-bundled community skills library (``skills-library/``)."""
    here = Path(__file__).resolve()  # .../test/walmai/src/walmai/automation.py
    return here.parents[2] / "skills-library"


def _seed_library_dirs() -> None:
    """Point the skills library at known WalmAI skill sources.

    The bundled ``skills-library/`` root (30 community skill repos, curated
    by category) is merged in on *every* start; the first-run candidates
    (Walmind-Chat library, caveman checkout) are only added when the user
    has no library dirs yet.
    """
    from walmai import config as wconfig

    cfg = wconfig.load_config()
    merged = list(cfg.skills.library_dirs)
    bundled = bundled_skills_root()
    if bundled.is_dir() and str(bundled) not in merged:
        merged.insert(0, str(bundled))
    if not cfg.skills.library_dirs:
        # The user's Walmind-Chat skills library (Desktop sibling of the repo root).
        merged.append(str(Path.home() / "Desktop" / "walmai-models" / "skills"))
        # A caveman checkout next to the walmai repo (Desktop\test\caveman).
        here = Path(__file__).resolve()  # .../test/walmai/src/walmai/automation.py
        repo_root = here.parents[2]
        merged.append(str(repo_root.parent / "caveman" / "skills"))
    # keep only dirs that exist, dedupe, preserve order
    seen: list[str] = []
    for d in merged:
        if d and d not in seen and Path(d).is_dir():
            seen.append(d)
    if seen != cfg.skills.library_dirs:
        cfg.skills.library_dirs = seen
        try:
            wconfig.save_config(cfg)
        except Exception:
            pass