"""WalmAI vision routes — real-time camera object detection.

Mounted under ``/v1/walmai/vision``. Everything here is real: the status
endpoint reports the actual dependency state (OpenCV / ONNX Runtime / model
file), the start endpoint opens the actual camera, and the stream endpoint
serves the actual detected frames as MJPEG. Errors are honest (camera busy,
model missing, detection failure) — never faked.
"""

from __future__ import annotations

import time

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from walmai import vision

router = APIRouter(prefix="/v1/walmai/vision", tags=["walmai-vision"])


def _err(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


class StartBody(BaseModel):
    camera: int = Field(default=0, ge=0, le=9)
    conf: float = Field(default=0.35, ge=0.05, le=0.95)
    max_fps: int = Field(default=30, ge=1, le=60)


@router.get("/status")
def get_status() -> JSONResponse:
    return JSONResponse(vision.service.status())


@router.get("/cameras")
def get_cameras() -> JSONResponse:
    """Honest camera probe: scans indices 0-3 and reports which ones really
    open and deliver a frame. Empty list = no camera on this machine."""
    found = vision.scan_cameras()
    return JSONResponse({"cameras": found, "count": len(found)})


@router.post("/start")
def post_start(body: StartBody) -> JSONResponse:
    try:
        status = vision.service.start(
            camera=body.camera, conf=body.conf, max_fps=body.max_fps
        )
    except vision.VisionError as exc:
        return _err(str(exc), 503)
    except Exception as exc:  # noqa: BLE001 — surface honestly
        return _err(f"Camera start failed: {exc}", 503)
    return JSONResponse(status)


@router.post("/stop")
def post_stop() -> JSONResponse:
    return JSONResponse(vision.service.stop())


@router.get("/detections")
def get_detections() -> JSONResponse:
    return JSONResponse({"detections": vision.service.latest_detections()})


@router.get("/frame.jpg")
def get_frame() -> Response:
    jpeg = vision.service.latest_jpeg()
    if not jpeg:
        return _err("No camera frame yet — start the camera first.", 404)
    return Response(content=jpeg, media_type="image/jpeg")


@router.get("/stream.mjpg")
def get_stream() -> StreamingResponse:
    """MJPEG multipart stream of the live camera frames."""

    def _frames():
        last_seq = -1
        idle_since = time.monotonic()
        while True:
            jpeg = vision.service.wait_frame(last_seq, timeout=1.0)
            if jpeg is None:
                # No new frame for a while: report honestly and stop if the
                # camera is not running (client stays connected otherwise).
                if time.monotonic() - idle_since > 10.0:
                    snap = vision.service.status()
                    if not snap.get("running"):
                        break
                    idle_since = time.monotonic()
                continue
            last_seq += 1
            yield (
                b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
            )

    return StreamingResponse(
        _frames(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


@router.post("/model/download")
def post_model_download() -> JSONResponse:
    snap = vision.service.model_status()
    if snap["present"]:
        return JSONResponse({"ok": True, "already": True, **snap})
    if snap["download_active"]:
        return JSONResponse({"ok": True, "started": False, "already_active": True})
    vision.service.download_model()
    return JSONResponse({"ok": True, "started": True})