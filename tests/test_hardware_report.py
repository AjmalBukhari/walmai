"""Route tests for the v0.11.0 hardware-truth surface:

* ``GET /v1/walmai/voice/devices`` — real audio device enumeration
* ``GET /v1/walmai/vision/cameras`` — honest camera index scan

Shape-only assertions where the truth depends on the machine (a box with a
microphone must pass too); monkeypatched fakes verify the route wiring.
"""

from __future__ import annotations

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from walmai import vision  # noqa: E402
from walmai.server_routes import router as walmai_router  # noqa: E402
from walmai.vision_routes import router as vision_router  # noqa: E402


@pytest.fixture()
def client():
    app = fastapi.FastAPI()
    app.include_router(walmai_router)
    app.include_router(vision_router)
    return TestClient(app)


class TestVoiceDevices:
    def test_devices_shape(self, client):
        r = client.get("/v1/walmai/voice/devices")
        assert r.status_code == 200
        body = r.json()
        assert isinstance(body["inputs"], list)
        assert isinstance(body["outputs"], list)
        assert isinstance(body["has_input"], bool)
        assert isinstance(body["has_output"], bool)
        # The report never lies about its own contents.
        assert body["has_input"] == bool(body["inputs"])
        assert body["has_output"] == bool(body["outputs"])
        for d in body["inputs"] + body["outputs"]:
            assert "index" in d and "name" in d and "channels" in d

    def test_devices_route_wiring(self, client, monkeypatch):
        from walmai import voice

        monkeypatch.setattr(
            voice,
            "device_report",
            lambda: {
                "inputs": [{"index": 0, "name": "fake mic", "channels": 1}],
                "outputs": [],
                "has_input": True,
                "has_output": False,
                "default_input": "fake mic",
            },
        )
        r = client.get("/v1/walmai/voice/devices")
        assert r.status_code == 200
        body = r.json()
        assert body["has_input"] is True
        assert body["inputs"][0]["name"] == "fake mic"

    def test_device_report_never_raises(self, monkeypatch):
        """Even when sounddevice explodes, the report degrades honestly."""
        import builtins

        real_import = builtins.__import__

        def boom(name, *args, **kwargs):
            if name == "sounddevice":
                raise RuntimeError("no audio subsystem")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", boom)
        from walmai import voice

        report = voice.device_report()
        assert report["has_input"] is False
        assert report["inputs"] == []
        assert report.get("error")


class TestCameraScan:
    def test_cameras_route_shape(self, client):
        r = client.get("/v1/walmai/vision/cameras")
        assert r.status_code == 200
        body = r.json()
        assert isinstance(body["cameras"], list)
        assert body["count"] == len(body["cameras"])
        assert all(isinstance(i, int) for i in body["cameras"])

    def test_cameras_route_wiring(self, client, monkeypatch):
        monkeypatch.setattr(vision, "scan_cameras", lambda max_index=4: [0, 2])
        r = client.get("/v1/walmai/vision/cameras")
        assert r.status_code == 200
        assert r.json() == {"cameras": [0, 2], "count": 2}

    def test_scan_cameras_returns_honest_list(self):
        """The real scan never raises and returns a list of indices."""
        found = vision.scan_cameras(max_index=2)
        assert isinstance(found, list)
        assert all(isinstance(i, int) and 0 <= i < 2 for i in found)