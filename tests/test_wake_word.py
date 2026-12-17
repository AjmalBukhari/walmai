"""Wake-word listener + bundled skills library tests.

The listener tests never open a microphone: they exercise the honest-failure
paths (unknown model, missing dependency) and the status surface, which must
work everywhere.
"""

from __future__ import annotations

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from walmai import wake_word  # noqa: E402
from walmai.server_routes import router  # noqa: E402


@pytest.fixture()
def client():
    app = fastapi.FastAPI()
    app.include_router(router)
    return TestClient(app)


# ---------------------------------------------------------------------------
# Module surface
# ---------------------------------------------------------------------------


def test_available_matches_import():
    try:
        import openwakeword  # noqa: F401

        expected = True
    except ImportError:
        expected = False
    assert wake_word.available() is expected


def test_available_models_lists_known_names(tmp_path, monkeypatch):
    """Hermetic: the scan reads the managed model dirs, which the shared
    conftest isolates to a temp home — so seed the temp dir with the known
    files instead of depending on whatever the machine happens to have. The
    package-bundled openwakeword.MODELS merge is neutralised too, so the
    result does not drift with the installed openwakeword version."""
    for name in ("alexa_v0.1.onnx", "hey_jarvis_v0.1.onnx", "embedding_model.onnx"):
        (tmp_path / name).write_bytes(b"\x00")
    monkeypatch.setattr(wake_word, "models_dir", lambda: tmp_path)
    monkeypatch.setattr(wake_word, "custom_dir", lambda: tmp_path)
    try:
        import openwakeword

        monkeypatch.setattr(openwakeword, "MODELS", {}, raising=False)
    except ImportError:
        pass
    names = wake_word.available_models()
    assert isinstance(names, list)
    # base feature models (embedding/melspectrogram/silero) are filtered out
    assert set(names) == {"alexa", "hey_jarvis"}


def test_ensure_model_unknown_is_honest():
    assert wake_word.ensure_model("definitely-not-a-wake-word-xyz") is None


def test_start_unknown_model_fails_cleanly():
    st = wake_word.start(model="definitely-not-a-wake-word-xyz")
    assert st["running"] is False
    assert st["error"]
    wake_word.stop()  # idempotent, must not raise


def test_status_shape():
    st = wake_word.status()
    for key in ("running", "model", "threshold", "detections", "available", "models"):
        assert key in st
    wake_word.stop()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


def test_wake_status_route(client):
    r = client.get("/v1/walmai/wake/status")
    assert r.status_code == 200
    body = r.json()
    assert "available" in body
    assert "models" in body
    assert "listening" in body
    assert "hint" in body


def test_wake_start_bogus_model_503(client):
    r = client.post(
        "/v1/walmai/wake/start",
        json={"model": "definitely-not-a-wake-word-xyz"},
    )
    assert r.status_code == 503
    assert r.json()["running"] is False


def test_wake_stop_route(client):
    r = client.post("/v1/walmai/wake/stop")
    assert r.status_code == 200
    assert r.json()["running"] is False


# ---------------------------------------------------------------------------
# Bundled skills library (30 community repos -> skills-library/)
# ---------------------------------------------------------------------------


def test_bundled_skills_root_seeded():
    from walmai import automation

    automation._reset_state()
    automation._seed_library_dirs()
    dirs = automation.library_dirs()
    bundled = str(automation.bundled_skills_root())
    repo_root_bundled = any(d.replace("\\", "/").endswith("skills-library") for d in dirs)
    if automation.bundled_skills_root().is_dir():
        assert repo_root_bundled, f"bundled root missing from {dirs}"


def test_bundled_skills_discoverable():
    from walmai import automation

    if not automation.bundled_skills_root().is_dir():
        pytest.skip("skills-library not bundled in this checkout")
    automation._reset_state()
    automation._seed_library_dirs()
    libs = automation.library_skills()
    assert len(libs) > 100  # the bundle alone ships 1,800+ SKILL.md packages
    # skills from the bundled root are discoverable through the library scan
    bundled_prefix = str(automation.bundled_skills_root()).rstrip("\\/").lower()
    from_bundled = [s for s in libs if s["path"].lower().startswith(bundled_prefix)]
    assert len(from_bundled) > 100
    # every bundled SKILL.md carries attribution frontmatter (category added)
    assert all(s.get("category") for s in from_bundled[:50])
