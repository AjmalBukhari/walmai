"""Settings → Models & Keys: one generic provider flow with live apply.

Covers engine_resolve.build_engine (honest ``None`` for an unreachable
provider — OpenJarvis get_engine health-checks over real HTTP and never
substitutes for an explicit choice), apply_engine_to_app (state swap +
automation re-bridge + MCP/CLI engine-cache clear), and the POST
/inference/provider route (applied/apply_error honesty; the current engine
is left untouched when the new provider is down).
"""

from types import SimpleNamespace


def _wcfg(provider="", model="", base_url="", api_key=""):
    from walmai.config import WalmAIConfig

    cfg = WalmAIConfig()
    cfg.inference.provider = provider
    cfg.inference.model = model
    cfg.inference.base_url = base_url
    cfg.inference.api_key = api_key
    return cfg


# ---------------------------------------------------------------------------
# build_engine
# ---------------------------------------------------------------------------


def test_build_engine_unreachable_provider_returns_none():
    """An explicit provider that is down must yield None — never a silent
    substitute engine. get_engine health-checks with a real HTTP GET."""
    from walmai.engine_resolve import build_engine

    cfg = _wcfg(provider="llamacpp", base_url="http://127.0.0.1:1", model="nope")
    assert build_engine(cfg) is None


def test_cloud_provider_env_key_mapping():
    """Cloud selections map onto env keys the OpenJarvis cloud engine reads."""
    from walmai import engine_resolve

    assert engine_resolve._CLOUD_ENV_KEYS["openai"] == "OPENAI_API_KEY"
    assert engine_resolve._CLOUD_ENV_KEYS["anthropic"] == "ANTHROPIC_API_KEY"
    assert engine_resolve._CLOUD_ENV_KEYS["gemini"] == "GEMINI_API_KEY"
    assert engine_resolve._CLOUD_ENV_KEYS["openrouter"] == "OPENROUTER_API_KEY"
    assert engine_resolve._CLOUD_ENV_KEYS["atlascloud"] == "ATLASCLOUD_API_KEY"


# ---------------------------------------------------------------------------
# apply_engine_to_app
# ---------------------------------------------------------------------------


def test_apply_engine_to_app_swaps_state():
    from walmai import automation, mcp_cmd
    from walmai.engine_resolve import apply_engine_to_app

    class FakeEngine:
        pass

    old, new = FakeEngine(), FakeEngine()
    app = SimpleNamespace(
        state=SimpleNamespace(
            engine=old, bus=None, agent=None, engine_name="old-engine", model="old-model"
        )
    )
    prev_engine = automation.bridge._engine
    prev_model = automation.bridge._model
    mcp_cmd._ENGINE_CACHE.update({"name": "stale", "engine": old, "model": "stale"})
    try:
        out = apply_engine_to_app(app, "llamacpp", new, "qwen-test")
        assert out == {"engine": "llamacpp", "model": "qwen-test"}
        assert app.state.engine is new
        assert app.state.engine_name == "llamacpp"
        assert app.state.model == "qwen-test"
        assert automation.bridge._engine is new  # workflows/teams re-bridged
        assert not mcp_cmd._ENGINE_CACHE  # CLI/MCP engine cache dropped
    finally:
        automation.bridge.configure(prev_engine, prev_model)
        mcp_cmd._ENGINE_CACHE.clear()


# ---------------------------------------------------------------------------
# routes: honesty
# ---------------------------------------------------------------------------


def test_upgrade_http_scheme_strict(monkeypatch):
    """http->https is followed ONLY when the server's own redirect keeps
    host+path (nginx TLS enforcement). www aliases, dead hosts and https
    inputs are left untouched."""
    import httpx

    from walmai import engine_resolve

    class FakeResp:
        def __init__(self, url):
            self.url = url

    probed: list[str] = []

    def fake_get(url, **kw):
        probed.append(url)
        if url == "http://redirecting.example":
            return FakeResp("https://redirecting.example/")
        if url == "http://alias.example":
            return FakeResp("https://www.alias.example/")
        if url == "http://down.example":
            raise httpx.ConnectError("nope")
        return FakeResp(url)

    monkeypatch.setattr(httpx, "get", fake_get)
    assert engine_resolve._upgrade_http_scheme("http://redirecting.example") == "https://redirecting.example"
    assert engine_resolve._upgrade_http_scheme("http://alias.example") == "http://alias.example"
    assert engine_resolve._upgrade_http_scheme("http://down.example") == "http://down.example"
    # https input: never probed, never touched
    assert engine_resolve._upgrade_http_scheme("https://secure.example") == "https://secure.example"
    assert "https://secure.example" not in probed


def test_models_route_lists_running_engine_models():
    """GET /inference/models — the Settings model dropdown's auto-fetch
    source: whatever the RUNNING engine serves (deduped/sorted) + the
    active model, which the UI selects by default."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from walmai.automation_routes import router

    class FakeEngine:
        def list_models(self):
            return ["b-model", "a-model", "a-model"]

    app = FastAPI()
    app.include_router(router)
    app.state.engine = FakeEngine()
    app.state.engine_name = "llamacpp"
    app.state.model = "a-model"
    app.state.bus = None
    app.state.agent = None

    with TestClient(app) as c:
        r = c.get("/v1/walmai/inference/models")
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is True
    assert d["engine"] == "llamacpp"
    assert d["active_model"] == "a-model"
    assert d["models"] == ["a-model", "b-model"]  # sorted + deduped


def test_models_route_without_engine_is_honest():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from walmai.automation_routes import router

    app = FastAPI()
    app.include_router(router)
    app.state.engine = None

    with TestClient(app) as c:
        r = c.get("/v1/walmai/inference/models")
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is False
    assert d["models"] == []


def test_provider_routes_active_field_and_failed_apply_keeps_engine():
    """GET reports the RUNNING engine; a POST for a dead provider is saved
    honestly (applied=false + reason) and leaves the live engine untouched."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from walmai import config as wconfig
    from walmai.automation_routes import router

    # Snapshot the user's live inference config — the route persists to the
    # real config file; restore it afterwards.
    before = wconfig.load_config().inference
    snap = (
        before.provider,
        before.model,
        before.base_url,
        before.api_key,
        before.llamacpp_host,
        before.llamacpp_api_key,
    )

    class FakeEngine:
        pass

    fake = FakeEngine()
    app = FastAPI()
    app.include_router(router)
    app.state.engine = fake
    app.state.engine_name = "current-engine"
    app.state.model = "current-model"
    app.state.bus = None
    app.state.agent = None

    try:
        with TestClient(app) as c:
            g = c.get("/v1/walmai/inference/provider")
            assert g.status_code == 200
            assert g.json()["active"] == {
                "engine": "current-engine",
                "model": "current-model",
            }

            r = c.post(
                "/v1/walmai/inference/provider",
                json={"provider": "llamacpp", "base_url": "http://127.0.0.1:1", "model": "nope"},
            )
            assert r.status_code == 200
            d = r.json()
            assert d["ok"] is True
            assert d["applied"] is False  # honest: nothing was swapped
            assert d["apply_error"]  # and it says why
            assert d["restart_required"] is True
            assert app.state.engine is fake  # live engine untouched
    finally:
        cfg = wconfig.load_config()
        (
            cfg.inference.provider,
            cfg.inference.model,
            cfg.inference.base_url,
            cfg.inference.api_key,
            cfg.inference.llamacpp_host,
            cfg.inference.llamacpp_api_key,
        ) = snap
        wconfig.save_config(cfg)
