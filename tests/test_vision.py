"""Vision route tests — honest state, no camera required.

These tests run against an isolated WALMAI_HOME (conftest), so the detection
model is never present: every endpoint must report that state truthfully.
"""

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from walmai.vision_routes import router  # noqa: E402


@pytest.fixture()
def client():
    app = fastapi.FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_status_reports_honest_state(client):
    r = client.get("/v1/walmai/vision/status")
    assert r.status_code == 200
    body = r.json()
    assert body["running"] is False
    assert body["model"]["present"] is False
    assert body["model"]["path"].endswith("object_detection_nanodet_2022nov.onnx")
    assert "opencv" in body and "onnxruntime" in body
    assert isinstance(body["frame"], list)


def test_start_without_model_fails_honestly(client):
    r = client.post("/v1/walmai/vision/start", json={"camera": 0})
    assert r.status_code == 503
    body = r.json()
    assert "error" in body
    # The honest message points at the missing model / camera, not a crash.
    assert body["error"]


def test_start_rejects_bad_camera_index(client):
    r = client.post("/v1/walmai/vision/start", json={"camera": 99})
    assert r.status_code == 422  # pydantic ge=0 le=9 validation


def test_detections_empty_when_not_running(client):
    r = client.get("/v1/walmai/vision/detections")
    assert r.status_code == 200
    assert r.json() == {"detections": []}


def test_frame_404_when_no_camera(client):
    r = client.get("/v1/walmai/vision/frame.jpg")
    assert r.status_code == 404
    assert "error" in r.json()


def test_stop_when_not_running_is_idempotent(client):
    r = client.post("/v1/walmai/vision/stop")
    assert r.status_code == 200
    assert r.json()["running"] is False


def test_model_download_endpoint_reports_state(client, monkeypatch):
    # Hermetic: never hit the network in tests — stub the downloader and
    # verify the endpoint contract (it reports state and triggers download).
    from walmai import vision as vision_mod

    calls = {"n": 0}

    def fake_download():
        calls["n"] += 1

    monkeypatch.setattr(vision_mod.service, "download_model", fake_download)
    r = client.post("/v1/walmai/vision/model/download")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body.get("started") is True
    assert calls["n"] == 1
