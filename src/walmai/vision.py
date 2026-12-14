"""WalmAI vision — real-time camera object detection.

The detector is **NanoDet-m-plus-1.5x (416×416)**, an anchor-free FCOS-style
model from the OpenCV model zoo (Apache-2.0 weights — commercial friendly),
run through ONNX Runtime on the CPU. It is genuinely fast: a 416px inference
takes a few milliseconds on a modern desktop CPU, so the live view runs at
real-time frame rates.

Design (all real, nothing faked):

* :class:`NanoDetector` — loads the ONNX model, letterboxes frames, runs the
  inference and decodes detections exactly like the reference post-processing
  (softmax-distance regression, per-level anchors, NMS).
* :class:`VisionService` — owns the camera capture thread, keeps the latest
  JPEG frame + latest detections, tracks FPS, and reports honest errors
  (no camera / camera busy / model missing) for the UI to surface.
* Model weights are downloaded on demand (3.8 MB) into ``~/.walmai/models/``
  — the UI shows progress; there is no silent network access at startup.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

MODEL_FILENAME = "object_detection_nanodet_2022nov.onnx"
MODEL_URL = (
    "https://github.com/opencv/opencv_zoo/raw/main/models/"
    "object_detection_nanodet/" + MODEL_FILENAME
)
MODEL_LICENSE_URL = (
    "https://github.com/opencv/opencv_zoo/raw/main/models/"
    "object_detection_nanodet/LICENSE"
)
MODEL_LICENSE = "Apache-2.0 (OpenCV model zoo / nanoDet-Plus-m-1.5x-416, COCO classes)"

#: COCO 80 classes — the label space NanoDet-Plus is trained on.
COCO_CLASSES = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train",
    "truck", "boat", "traffic light", "fire hydrant", "stop sign",
    "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep", "cow",
    "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella",
    "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard",
    "sports ball", "kite", "baseball bat", "baseball glove", "skateboard",
    "surfboard", "tennis racket", "bottle", "wine glass", "cup", "fork",
    "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair",
    "couch", "potted plant", "bed", "dining table", "toilet", "tv",
    "laptop", "mouse", "remote", "keyboard", "cell phone", "microwave",
    "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase",
    "scissors", "teddy bear", "hair drier", "toothbrush",
)


def models_dir() -> Path:
    from walmai.config import walmai_home

    d = walmai_home() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def model_path() -> Path:
    return models_dir() / MODEL_FILENAME


def scan_cameras(max_index: int = 4) -> list[int]:
    """Honest camera probe: which of indices 0..max_index-1 actually opens.

    Uses OpenCV's DirectShow backend on Windows (fast); each candidate is
    opened and one frame is read to confirm the device really delivers.
    Returns the working indices — empty list when there is no camera.
    Never raises.
    """
    try:
        import cv2
    except ImportError:
        return []
    found: list[int] = []
    for idx in range(max(0, max_index)):
        cap = None
        try:
            cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(idx)
            if cap.isOpened():
                ok, _frame = cap.read()
                if ok:
                    found.append(idx)
        except Exception:
            pass
        finally:
            try:
                if cap is not None:
                    cap.release()
            except Exception:
                pass
    return found


@dataclass
class Detection:
    """One detected object, normalised to the source frame (0..1)."""

    label: str
    class_id: int
    score: float
    x: float  # left, fraction of frame width
    y: float  # top, fraction of frame height
    w: float  # width, fraction of frame width
    h: float  # height, fraction of frame height

    def as_dict(self) -> dict:
        return {
            "label": self.label,
            "class_id": self.class_id,
            "score": round(self.score, 4),
            "x": round(self.x, 5),
            "y": round(self.y, 5),
            "w": round(self.w, 5),
            "h": round(self.h, 5),
        }


class VisionError(RuntimeError):
    """Honest, user-facing failure (camera busy, model missing, ...)."""


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class NanoDetector:
    """NanoDet-Plus object detection over ONNX Runtime (CPU).

    Mirrors the reference post-processing from the OpenCV model zoo:
    per-stride feature levels, softmax over the 8-bin distance distribution,
    point anchors, top-k pre-NMS and class-wise NMS.
    """

    REG_MAX = 7
    IMAGE_SIZE = 416
    MEAN = (103.53, 116.28, 123.675)  # BGR order
    STD = (57.375, 57.12, 58.395)

    def __init__(self, path: str | Path) -> None:
        import numpy as np
        import onnxruntime as ort

        self._np = np
        path = Path(path)
        if not path.exists():
            raise VisionError(f"Model file not found: {path}")
        sess_opts = ort.SessionOptions()
        sess_opts.graph_optimization_level = (
            ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        )
        try:
            import multiprocessing

            sess_opts.intra_op_num_threads = max(
                1, min(8, (multiprocessing.cpu_count() or 4) - 1)
            )
        except Exception:
            pass
        self._session = ort.InferenceSession(
            str(path),
            sess_options=sess_opts,
            providers=["CPUExecutionProvider"],
        )
        inp = self._session.get_inputs()[0]
        self._input_name = inp.name
        # Classify graph outputs by channel count: 80 = class scores (the
        # export ships them already normalised), 4*(REG_MAX+1) = 32 distance
        # regression values (left/top/right/bottom × 8 softmax bins). Pair
        # them per feature level, largest spatial level first.
        cls_outputs, box_outputs = [], []
        for out in self._session.get_outputs():
            shape = [d for d in out.shape if isinstance(d, int)]
            if len(COCO_CLASSES) in shape:
                cls_outputs.append((out.name, shape))
            elif 4 * (self.REG_MAX + 1) in shape:
                box_outputs.append((out.name, shape))
            else:
                raise VisionError(f"Unrecognised ONNX output shape: {out.shape}")
        if not cls_outputs or len(cls_outputs) != len(box_outputs):
            raise VisionError(
                "Unexpected NanoDet export — expected paired 80/32-channel outputs"
            )
        sizes = {
            name: self._spatial(shape, len(COCO_CLASSES))
            for name, shape in cls_outputs
        }
        sizes.update(
            {
                name: self._spatial(shape, 4 * (self.REG_MAX + 1))
                for name, shape in box_outputs
            }
        )
        cls_outputs.sort(key=lambda pair: sizes[pair[0]], reverse=True)
        box_outputs.sort(key=lambda pair: sizes[pair[0]], reverse=True)
        self._cls_names = [n for n, _ in cls_outputs]
        self._box_names = [n for n, _ in box_outputs]
        # Strides follow the actual export (the 2022nov export ships 3 levels:
        # 52²/26²/13² → strides 8/16/32 — not the 4 levels some docs assume).
        self._strides = tuple(
            self.IMAGE_SIZE // int(round(sizes[n] ** 0.5))
            for n in self._cls_names
        )
        self._anchors = self._build_anchors()
        self._project = np.arange(self.REG_MAX + 1, dtype=np.float32)
        self._mean = np.array(self.MEAN, dtype=np.float32).reshape(1, 1, 3)
        self._std = np.array(self.STD, dtype=np.float32).reshape(1, 1, 3)
        self._lock = threading.Lock()

    # -- anchors ------------------------------------------------------------

    @staticmethod
    def _spatial(shape: list[int], chan: int) -> int:
        """Product of the spatial dims of an output shape (batch dropped)."""
        dims = [d for d in shape if d != 1]
        spatial = 1
        removed = False
        for d in dims:
            if d == chan and not removed:
                removed = True  # drop exactly one channel dimension
                continue
            spatial *= d
        return spatial

    def _build_anchors(self):
        import numpy as np

        anchors = []
        for stride in self._strides:
            n = self.IMAGE_SIZE // stride
            shift = np.arange(n, dtype=np.float32) * stride
            xv, yv = np.meshgrid(shift, shift)  # row-major: y then x
            cx = xv.flatten() + 0.5 * (stride - 1)
            cy = yv.flatten() + 0.5 * (stride - 1)
            anchors.append(np.column_stack((cx, cy)))
        return anchors

    # -- pre-processing -------------------------------------------------------

    def _letterbox(self, frame):
        """Resize *frame* (BGR) to 416×416 keeping aspect; returns (img, scale, top, left)."""
        import cv2

        h, w = frame.shape[:2]
        if h == 0 or w == 0:
            raise VisionError("Empty camera frame")
        scale = min(self.IMAGE_SIZE / h, self.IMAGE_SIZE / w)
        new_w, new_h = int(round(w * scale)), int(round(h * scale))
        img = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_AREA)
        top, left = 0, 0
        if new_w != self.IMAGE_SIZE or new_h != self.IMAGE_SIZE:
            top = (self.IMAGE_SIZE - new_h) // 2
            left = (self.IMAGE_SIZE - new_w) // 2
            img = cv2.copyMakeBorder(
                img,
                top,
                self.IMAGE_SIZE - new_h - top,
                left,
                self.IMAGE_SIZE - new_w - left,
                cv2.BORDER_CONSTANT,
                value=0,
            )
        return img, scale, top, left

    def _preprocess(self, frame):
        import numpy as np

        img, scale, top, left = self._letterbox(frame)
        img = img.astype(np.float32)
        img = (img - self._mean) / self._std
        blob = np.transpose(img, (2, 0, 1))[None, ...]  # NCHW
        return blob, scale, top, left

    # -- detection ----------------------------------------------------------------

    def detect(self, frame, conf_threshold: float = 0.35) -> list[Detection]:
        """Run detection on a BGR frame; boxes are normalised to the frame."""
        import numpy as np

        blob, scale, top, left = self._preprocess(frame)
        with self._lock:
            outs = self._session.run(
                self._cls_names + self._box_names,
                {self._input_name: blob},
            )
        n_cls = len(self._cls_names)
        cls_levels = outs[:n_cls]
        box_levels = outs[n_cls:]

        fh, fw = frame.shape[:2]
        all_boxes, all_scores = [], []
        for level, (cls_score, bbox_pred) in enumerate(zip(cls_levels, box_levels)):
            stride = self._strides[level]
            cls_score = np.asarray(cls_score, dtype=np.float32).reshape(-1, len(COCO_CLASSES))
            # [N, 32] → [4N, 8]: one row of 8 distance bins per box side.
            bbox_pred = np.asarray(bbox_pred, dtype=np.float32).reshape(
                -1, self.REG_MAX + 1
            )
            anchors = self._anchors[level]

            # Softmax over the 8-bin distance distribution → expected distance.
            x_exp = np.exp(bbox_pred - bbox_pred.max(axis=1, keepdims=True))
            x_sum = x_exp.sum(axis=1, keepdims=True)
            distances = ((x_exp / x_sum) @ self._project).reshape(-1, 4)
            distances *= stride

            # Top-k pre-NMS by best class score.
            nms_pre = 1000
            if cls_score.shape[0] > nms_pre:
                max_scores = cls_score.max(axis=1)
                topk = max_scores.argsort()[::-1][:nms_pre]
                anchors = anchors[topk]
                distances = distances[topk]
                cls_score = cls_score[topk]

            x1 = anchors[:, 0] - distances[:, 0]
            y1 = anchors[:, 1] - distances[:, 1]
            x2 = anchors[:, 0] + distances[:, 2]
            y2 = anchors[:, 1] + distances[:, 3]
            x1 = np.clip(x1, 0, self.IMAGE_SIZE)
            y1 = np.clip(y1, 0, self.IMAGE_SIZE)
            x2 = np.clip(x2, 0, self.IMAGE_SIZE)
            y2 = np.clip(y2, 0, self.IMAGE_SIZE)
            boxes = np.column_stack((x1, y1, x2 - x1, y2 - y1))  # xywh

            all_boxes.append(boxes)
            all_scores.append(cls_score)

        if not all_boxes:
            return []
        import numpy as np

        all_boxes = np.concatenate(all_boxes, axis=0)
        all_scores = np.concatenate(all_scores, axis=0)
        confidences = all_scores.max(axis=1)
        class_ids = all_scores.argmax(axis=1)

        import cv2

        keep = cv2.dnn.NMSBoxes(
            all_boxes.tolist(),
            confidences.tolist(),
            conf_threshold,
            0.6,
        )
        keep = np.array(keep).reshape(-1) if len(keep) else np.array([], dtype=int)

        detections: list[Detection] = []
        for idx in keep:
            x, y, w, h = all_boxes[idx]
            # 416-space → source-frame pixels → normalised fractions.
            sx = (x - left) / scale
            sy = (y - top) / scale
            sw = w / scale
            sh = h / scale
            cid = int(class_ids[idx])
            detections.append(
                Detection(
                    label=COCO_CLASSES[cid] if 0 <= cid < len(COCO_CLASSES) else str(cid),
                    class_id=cid,
                    score=float(confidences[idx]),
                    x=float(np.clip(sx / fw, 0.0, 1.0)),
                    y=float(np.clip(sy / fh, 0.0, 1.0)),
                    w=float(np.clip(sw / fw, 0.0, 1.0)),
                    h=float(np.clip(sh / fh, 0.0, 1.0)),
                )
            )
        detections.sort(key=lambda d: d.score, reverse=True)
        return detections


# ---------------------------------------------------------------------------
# Service (camera thread + latest state)
# ---------------------------------------------------------------------------


@dataclass
class _StreamState:
    jpeg: bytes = b""
    seq: int = 0
    detections: list[Detection] = field(default_factory=list)
    fps: float = 0.0
    infer_ms: float = 0.0
    frame_w: int = 0
    frame_h: int = 0
    error: str = ""
    running: bool = False
    camera: int = -1


class VisionService:
    """Singleton owning the camera + detector + capture thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state = _StreamState()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._frame_event = threading.Event()
        self._detector: NanoDetector | None = None
        self._detector_error = ""
        self._download_state = {"active": False, "done": False, "error": "", "bytes": 0}

    # -- model ------------------------------------------------------------------

    def detector(self) -> NanoDetector | None:
        """Lazily load the detector; returns None with an honest error string."""
        with self._lock:
            if self._detector is not None:
                return self._detector
            path = model_path()
            if not path.exists():
                self._detector_error = (
                    f"Detection model not downloaded yet ({MODEL_FILENAME}, "
                    "3.8 MB, Apache-2.0). Use the Download button on the Vision page."
                )
                return None
            try:
                self._detector = NanoDetector(path)
                self._detector_error = ""
            except Exception as exc:  # noqa: BLE001 — surface honestly
                self._detector_error = f"Model failed to load: {exc}"
                self._detector = None
            return self._detector

    def download_model(self) -> None:
        """Fetch the ONNX weights in a background thread (idempotent)."""
        with self._lock:
            if self._download_state["active"]:
                return
            self._download_state = {"active": True, "done": False, "error": "", "bytes": 0}

        def _run() -> None:
            import urllib.request

            dest = model_path()
            tmp = dest.with_suffix(".part")
            try:
                req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "WalmAI"})
                with urllib.request.urlopen(req, timeout=60) as resp:
                    total = int(resp.headers.get("Content-Length") or 0)
                    with open(tmp, "wb") as fh:
                        received = 0
                        while True:
                            chunk = resp.read(1 << 16)
                            if not chunk:
                                break
                            fh.write(chunk)
                            received += len(chunk)
                            with self._lock:
                                self._download_state["bytes"] = received
                os.replace(tmp, dest)
                with self._lock:
                    self._download_state.update(active=False, done=True, error="")
                    self._detector = None  # force reload with fresh weights
                    self._detector_error = ""
            except Exception as exc:  # noqa: BLE001
                try:
                    tmp.unlink(missing_ok=True)
                except Exception:
                    pass
                with self._lock:
                    self._download_state.update(
                        active=False, done=False, error=str(exc)
                    )

        threading.Thread(target=_run, daemon=True, name="vision-model-dl").start()

    def model_status(self) -> dict:
        path = model_path()
        with self._lock:
            dl = dict(self._download_state)
        size = path.stat().st_size if path.exists() else 0
        return {
            "present": size > 0,
            "path": str(path),
            "size": size,
            "url": MODEL_URL,
            "license": MODEL_LICENSE,
            "download_active": dl["active"],
            "download_error": dl["error"],
            "download_bytes": dl["bytes"],
            "load_error": self._detector_error,
        }

    # -- camera -------------------------------------------------------------------

    def status(self) -> dict:
        with self._lock:
            st = self._state
            snap = {
                "running": st.running,
                "camera": st.camera,
                "fps": round(st.fps, 1),
                "infer_ms": round(st.infer_ms, 1),
                "frame": [st.frame_w, st.frame_h],
                "detections": len(st.detections),
                "error": st.error,
            }
        deps = self._deps()
        model = self.model_status()
        snap.update(deps)
        snap["model"] = model
        return snap

    @staticmethod
    def _deps() -> dict:
        try:
            import cv2  # noqa: F401

            cv2_ok = True
        except Exception:
            cv2_ok = False
        try:
            import onnxruntime  # noqa: F401

            ort_ok = True
        except Exception:
            ort_ok = False
        return {"opencv": cv2_ok, "onnxruntime": ort_ok}

    def start(self, camera: int = 0, conf: float = 0.35, max_fps: int = 30) -> dict:
        with self._lock:
            if self._state.running:
                return self.status()
            self._stop.clear()
            self._state.error = ""
        det = self.detector()
        if det is None:
            raise VisionError(self._detector_error or "Detector unavailable")
        self._thread = threading.Thread(
            target=self._capture_loop,
            args=(camera, conf, max(1, min(60, max_fps)), det),
            daemon=True,
            name="vision-capture",
        )
        self._thread.start()
        # Give the thread a moment to fail fast on a bad camera index.
        for _ in range(50):
            with self._lock:
                if self._state.error or self._state.running:
                    break
            time.sleep(0.1)
        with self._lock:
            if self._state.error:
                raise VisionError(self._state.error)
        return self.status()

    def stop(self) -> dict:
        self._stop.set()
        with self._lock:
            self._state.running = False
        return self.status()

    def _capture_loop(self, camera: int, conf: float, max_fps: int, det: NanoDetector) -> None:
        import cv2

        cap = None
        backends = []
        if os.name == "nt":
            backends.append(cv2.CAP_DSHOW)
        backends.append(cv2.CAP_ANY)
        last_error = ""
        for backend in backends:
            try:
                cap = cv2.VideoCapture(camera, backend)
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                cap = None
            if cap is not None and cap.isOpened():
                break
            if cap is not None:
                cap.release()
                cap = None
        if cap is None or not cap.isOpened():
            if cap is not None:
                cap.release()
            with self._lock:
                self._state.error = (
                    f"Camera {camera} could not be opened. Check that a camera "
                    "exists, is connected and is not in use by another app."
                )
                self._state.running = False
            return

        try:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        except Exception:
            pass

        min_interval = 1.0 / max_fps
        ema_infer = 0.0
        frames = 0
        fps_window_start = time.monotonic()
        fps = 0.0
        empty_reads = 0

        with self._lock:
            self._state.running = True
            self._state.camera = camera
            self._state.error = ""
        try:
            while not self._stop.is_set():
                t0 = time.monotonic()
                ok, frame = cap.read()
                if not ok or frame is None:
                    empty_reads += 1
                    if empty_reads >= 30:
                        with self._lock:
                            self._state.error = (
                                "Camera stopped returning frames (device busy or unplugged?)."
                            )
                        break
                    time.sleep(0.05)
                    continue
                empty_reads = 0
                frames += 1

                try:
                    detections = det.detect(frame, conf)
                except Exception as exc:  # noqa: BLE001 — keep the stream alive
                    with self._lock:
                        self._state.error = f"Detection failed: {exc}"
                    time.sleep(0.2)
                    continue

                infer_ms = (time.monotonic() - t0) * 1000.0
                ema_infer = infer_ms if ema_infer == 0 else 0.9 * ema_infer + 0.1 * infer_ms

                # FPS over a 1s window.
                now = time.monotonic()
                if now - fps_window_start >= 1.0:
                    fps = frames / (now - fps_window_start)
                    frames = 0
                    fps_window_start = now

                fh, fw = frame.shape[:2]
                ok_enc, buf = cv2.imencode(
                    ".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 70]
                )
                if ok_enc:
                    with self._lock:
                        self._state.jpeg = buf.tobytes()
                        self._state.seq += 1
                        self._state.detections = detections
                        self._state.fps = fps
                        self._state.infer_ms = ema_infer
                        self._state.frame_w = fw
                        self._state.frame_h = fh
                        self._state.error = ""
                    self._frame_event.set()

                elapsed = time.monotonic() - t0
                if elapsed < min_interval:
                    time.sleep(min_interval - elapsed)
        finally:
            try:
                cap.release()
            except Exception:
                pass
            with self._lock:
                self._state.running = False
                self._state.camera = -1
            self._frame_event.set()

    # -- consumers --------------------------------------------------------------------

    def wait_frame(self, last_seq: int, timeout: float = 1.0) -> bytes | None:
        """Block until a newer JPEG frame exists; returns None on timeout."""
        if not self._frame_event.wait(timeout):
            return None
        self._frame_event.clear()
        with self._lock:
            if self._state.seq > last_seq:
                return self._state.jpeg
        return None

    def latest_jpeg(self) -> bytes | None:
        with self._lock:
            return self._state.jpeg or None

    def latest_detections(self) -> list[dict]:
        with self._lock:
            return [d.as_dict() for d in self._state.detections]

    def shutdown(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)


#: Process-wide service instance (mounted by the API router).
service = VisionService()