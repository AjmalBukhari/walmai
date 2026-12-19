"""Per-query skill auto-injection (v0.17.x) — relevance search + middleware.

The middleware is the safe "always use the skill library" path: it appends the
most relevant SKILL.md guidance to the last user message of a chat request.
No agent loop, no model tool-calling, streaming untouched. These tests use a
small fake index (deterministic, fast) for the search/prompt logic and a
minimal ASGI app for the middleware.
"""

from __future__ import annotations

import json

import pytest

from walmai import automation, skill_middleware


# --------------------------------------------------------------------------
# fake library index (deterministic — no dependency on the real 5000+ library)
# --------------------------------------------------------------------------


@pytest.fixture
def fake_index(monkeypatch):
    def mk(name, desc, cat, path):
        return automation._index_entry(
            {"name": name, "description": desc, "category": cat, "path": path}
        )

    entries = [
        mk("docker-management", "Build and run docker containers", "containers", "/f/docker.md"),
        mk("kubernetes-deployment", "Kubernetes pod deployment yaml", "k8s", "/f/k8s.md"),
        mk("seo-audit", "Search engine optimization audit", "marketing", "/f/seo.md"),
    ]
    monkeypatch.setattr(automation, "skill_index", lambda rebuild=False: entries)
    return entries


@pytest.fixture
def fake_index_bodies(monkeypatch, tmp_path):
    """Same, but with real on-disk SKILL.md bodies so the prompt frame tests."""
    d = tmp_path / "docker.md"
    d.write_text(
        "---\nname: docker-management\ndescription: docker\n---\n"
        "# Docker Management\n\nBuild and run containers safely.\n",
        encoding="utf-8",
    )
    entries = [
        automation._index_entry(
            {"name": "docker-management", "description": "docker", "category": "", "path": str(d)}
        )
    ]
    monkeypatch.setattr(automation, "skill_index", lambda rebuild=False: entries)
    return entries


# --------------------------------------------------------------------------
# relevance search
# --------------------------------------------------------------------------


class TestSearchSkills:
    def test_docker_query_ranks_docker_first(self, fake_index):
        res = automation.search_skills("how do I run docker containers", limit=3)
        assert res and res[0]["name"] == "docker-management"

    def test_k8s_query(self, fake_index):
        res = automation.search_skills("kubernetes deployment yaml", limit=3)
        assert res and res[0]["name"] == "kubernetes-deployment"

    def test_no_match_returns_empty(self, fake_index):
        assert automation.search_skills("quantum websocket flux", limit=3) == []

    def test_empty_query_returns_empty(self, fake_index):
        assert automation.search_skills("", limit=3) == []
        assert automation.search_skills("   ", limit=3) == []

    def test_single_incidental_word_is_filtered(self, fake_index):
        # "set" alone must not surface docker/k8s/seo (precision-first).
        assert automation.search_skills("set", limit=5) == []

    def test_no_duplicates(self, fake_index):
        res = automation.search_skills("docker container run", limit=5)
        names = [r["name"] for r in res]
        assert len(names) == len(set(names))


# --------------------------------------------------------------------------
# relevant_skills_prompt
# --------------------------------------------------------------------------


class TestRelevantPrompt:
    def test_frame_and_body(self, fake_index_bodies, monkeypatch):
        from walmai import config as wconfig

        cfg = wconfig.load_config()
        monkeypatch.setattr(wconfig, "load_config", lambda: cfg)
        block = automation.relevant_skills_prompt("docker containers")
        assert block.startswith("[Skill guidance")
        assert "never quote" in block
        assert "Docker Management" in block
        assert "Build and run containers safely." in block

    def test_off_switch_returns_empty(self, fake_index_bodies, monkeypatch):
        from walmai import config as wconfig

        cfg = wconfig.load_config()
        cfg.skills.auto_inject = False
        monkeypatch.setattr(wconfig, "load_config", lambda: cfg)
        assert automation.relevant_skills_prompt("docker containers") == ""

    def test_no_match_returns_empty(self, fake_index, monkeypatch):
        from walmai import config as wconfig

        cfg = wconfig.load_config()
        monkeypatch.setattr(wconfig, "load_config", lambda: cfg)
        assert automation.relevant_skills_prompt("quantum websocket flux") == ""


# --------------------------------------------------------------------------
# inject_skills_into_body (pure function)
# --------------------------------------------------------------------------


class TestInjectBody:
    def test_appends_to_last_user_message(self, monkeypatch):
        monkeypatch.setattr(automation, "relevant_skills_prompt", lambda q, **kw: "BLOCK")
        body = json.dumps(
            {"model": "m", "messages": [{"role": "user", "content": "hi docker"}]}
        ).encode()
        out = json.loads(skill_middleware.inject_skills_into_body(body))
        assert out["messages"][0]["content"].startswith("hi docker")
        assert "BLOCK" in out["messages"][0]["content"]

    def test_multimodal_list_content(self, monkeypatch):
        monkeypatch.setattr(automation, "relevant_skills_prompt", lambda q, **kw: "BLOCK")
        body = json.dumps(
            {
                "model": "m",
                "messages": [
                    {"role": "user", "content": [{"type": "text", "text": "docker"}]}
                ],
            }
        ).encode()
        out = json.loads(skill_middleware.inject_skills_into_body(body))
        content = out["messages"][0]["content"]
        assert isinstance(content, list)
        assert content[-1] == {"type": "text", "text": "BLOCK"}

    def test_malformed_json_passthrough(self):
        assert skill_middleware.inject_skills_into_body(b"not json") == b"not json"

    def test_no_user_message_passthrough(self, monkeypatch):
        monkeypatch.setattr(automation, "relevant_skills_prompt", lambda q, **kw: "BLOCK")
        body = json.dumps({"model": "m", "messages": [{"role": "system", "content": "s"}]}).encode()
        assert skill_middleware.inject_skills_into_body(body) == body

    def test_empty_block_passthrough(self, monkeypatch):
        monkeypatch.setattr(automation, "relevant_skills_prompt", lambda q, **kw: "")
        body = json.dumps({"model": "m", "messages": [{"role": "user", "content": "hi"}]}).encode()
        assert skill_middleware.inject_skills_into_body(body) == body

    def test_empty_body(self):
        assert skill_middleware.inject_skills_into_body(b"") == b""


# --------------------------------------------------------------------------
# the ASGI middleware end-to-end (TestClient)
# --------------------------------------------------------------------------


def _make_app():
    fastapi = pytest.importorskip("fastapi")
    app = fastapi.FastAPI()

    @app.post("/v1/chat/completions")
    async def chat(body: dict):
        return {"echo_messages": body.get("messages")}

    @app.post("/v1/other")
    async def other(body: dict):
        return {"echo_messages": body.get("messages")}

    return app


class TestMiddleware:
    def _client(self, monkeypatch, block="BLOCK"):
        from fastapi.testclient import TestClient

        monkeypatch.setattr(automation, "relevant_skills_prompt", lambda q, **kw: block)
        app = _make_app()
        app.add_middleware(skill_middleware.SkillInjectionMiddleware)
        return TestClient(app)

    def test_chat_request_gets_injection(self, monkeypatch):
        client = self._client(monkeypatch)
        r = client.post(
            "/v1/chat/completions",
            json={"model": "m", "messages": [{"role": "user", "content": "docker"}]},
        )
        assert r.status_code == 200
        msgs = r.json()["echo_messages"]
        assert "BLOCK" in msgs[0]["content"]
        assert msgs[0]["content"].startswith("docker")

    def test_non_chat_path_untouched(self, monkeypatch):
        client = self._client(monkeypatch)
        r = client.post("/v1/other", json={"messages": [{"role": "user", "content": "x"}]})
        assert r.status_code == 200
        # no injection on other routes
        assert r.json()["echo_messages"][0]["content"] == "x"

    def test_malformed_body_does_not_break(self, monkeypatch):
        client = self._client(monkeypatch)
        r = client.post(
            "/v1/chat/completions",
            content=b"not json",
            headers={"Content-Type": "application/json"},
        )
        # FastAPI rejects the malformed body (422) — the middleware did not 500.
        assert r.status_code == 422

    def test_empty_block_no_injection(self, monkeypatch):
        client = self._client(monkeypatch, block="")
        r = client.post(
            "/v1/chat/completions",
            json={"model": "m", "messages": [{"role": "user", "content": "docker"}]},
        )
        assert r.json()["echo_messages"][0]["content"] == "docker"


# --------------------------------------------------------------------------
# Streaming-response regression — the v0.17.1 bug: after delivering the body
# the middleware returned ANOTHER http.request, which Starlette's disconnect
# listener rejects ("Unexpected message received: http.request"), aborting SSE
# streams after the first chunk. These tests lock the fix in.
# --------------------------------------------------------------------------


def test_replay_delegates_to_original_receive_after_body(monkeypatch):
    """After the injected body is delivered once, the middleware's receive
    MUST delegate to the original receive (http.disconnect / block) — never a
    stray http.request. That stray message is what broke streaming."""
    import asyncio

    monkeypatch.setattr(automation, "relevant_skills_prompt", lambda q, **kw: "BLOCK")

    seen: list = []

    async def app(scope, receive, send):
        seen.append(await receive())  # the route's body read
        seen.append(await receive())  # Starlette's disconnect-listener read

    body = json.dumps({"messages": [{"role": "user", "content": "docker"}]}).encode()
    calls = {"n": 0}

    async def server_receive():
        calls["n"] += 1
        if calls["n"] == 1:
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}  # a real server sends this after the body

    async def send(_msg):
        pass

    async def run():
        scope = {"type": "http", "method": "POST", "path": skill_middleware.CHAT_PATH}
        await skill_middleware.SkillInjectionMiddleware(app)(scope, server_receive, send)

    asyncio.run(run())

    assert seen[0]["type"] == "http.request"
    assert b"BLOCK" in seen[0]["body"]  # injection landed in the body
    assert seen[1]["type"] == "http.disconnect", (
        f"middleware returned {seen[1].get('type')} after the body; it must "
        "delegate to the original receive or streaming responses break"
    )


def test_streaming_response_delivers_all_chunks(monkeypatch):
    """End-to-end: a multi-chunk streaming response through the middleware
    must arrive in full (not be aborted after the first chunk)."""
    fastapi = pytest.importorskip("fastapi")
    from fastapi.responses import StreamingResponse
    from fastapi.testclient import TestClient

    monkeypatch.setattr(automation, "relevant_skills_prompt", lambda q, **kw: "BLOCK")
    app = fastapi.FastAPI()

    @app.post("/v1/chat/completions")
    async def chat(body: dict):
        async def gen():
            for i in range(5):
                yield f"data: chunk{i}\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream")

    app.add_middleware(skill_middleware.SkillInjectionMiddleware)
    client = TestClient(app)
    with client.stream(
        "POST",
        "/v1/chat/completions",
        json={"model": "m", "messages": [{"role": "user", "content": "docker"}]},
    ) as r:
        assert r.status_code == 200
        text = r.read().decode()
    chunks = [ln for ln in text.splitlines() if ln.startswith("data:")]
    assert len(chunks) == 5, f"expected 5 streamed chunks, got {len(chunks)}: {text!r}"
