/**
 * VisionPage — real-time camera object detection.
 *
 * The server owns the camera and the NanoDet detector; this page shows the
 * live MJPEG stream with detection boxes overlaid, live FPS / inference-time
 * stats, and honest state for everything (model download, camera errors,
 * missing dependencies). Nothing is faked: if the camera cannot open, the
 * server's real error is shown here.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Camera,
  CameraOff,
  Download,
  Loader2,
  ScanEye,
  Square,
  TriangleAlert,
} from 'lucide-react';
import {
  downloadModel,
  fetchDetections,
  fetchVisionStatus,
  startVision,
  stopVision,
  visionStreamUrl,
  type Detection,
  type VisionStatus,
} from '../lib/vision';

const MAX_BOXES = 24;

export function VisionPage() {
  const [status, setStatus] = useState<VisionStatus | null>(null);
  const [detections, setDetections] = useState<Detection[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [conf, setConf] = useState(0.35);
  const [camera, setCamera] = useState(0);
  const [streamKey, setStreamKey] = useState(0);
  const pollingRef = useRef(false);

  const refreshStatus = useCallback(async () => {
    try {
      const st = await fetchVisionStatus();
      setStatus(st);
      setError('');
      return st;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return null;
    }
  }, []);

  // Status polling: fast while running (stats are live), slow while idle.
  useEffect(() => {
    let cancelled = false;
    pollingRef.current = true;
    const tick = async () => {
      if (cancelled || !pollingRef.current) return;
      await refreshStatus();
      const st = statusRef.current;
      const delay = st?.running ? 700 : 2500;
      timer = window.setTimeout(tick, delay);
    };
    let timer = window.setTimeout(tick, 0);
    return () => {
      cancelled = true;
      pollingRef.current = false;
      window.clearTimeout(timer);
    };
  }, [refreshStatus]);

  // Keep a ref of the latest status so the polling loop can read it.
  const statusRef = useRef<VisionStatus | null>(null);
  statusRef.current = status;

  // Detection polling while the camera runs.
  useEffect(() => {
    if (!status?.running) {
      setDetections([]);
      return;
    }
    let cancelled = false;
    let timer = 0;
    const tick = async () => {
      if (cancelled) return;
      try {
        const dets = await fetchDetections();
        if (!cancelled) setDetections(dets.slice(0, MAX_BOXES));
      } catch {
        /* status polling surfaces the real error */
      }
      timer = window.setTimeout(tick, 250);
    };
    timer = window.setTimeout(tick, 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [status?.running]);

  const running = !!status?.running;

  const onStart = async () => {
    setBusy(true);
    setError('');
    try {
      const st = await startVision({ camera, conf });
      setStatus(st);
      setStreamKey((k) => k + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const onStop = async () => {
    setBusy(true);
    try {
      const st = await stopVision();
      setStatus(st);
      setDetections([]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const onDownload = async () => {
    setError('');
    try {
      await downloadModel();
      await refreshStatus();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const model = status?.model;
  const depsOk = status ? status.opencv && status.onnxruntime : true;
  const modelReady = !!model?.present;
  const dlActive = !!model?.download_active;
  const dlBytes = model?.download_bytes ?? 0;

  return (
    <div className="p-4 md:p-6 max-w-6xl mx-auto flex flex-col gap-4">
      {/* Header */}
      <div className="flex items-center gap-3">
        <ScanEye size={22} style={{ color: 'var(--color-accent)' }} />
        <div className="flex-1">
          <h1 className="text-lg font-semibold" style={{ color: 'var(--color-text)' }}>
            Vision
          </h1>
          <p className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>
            Real-time object detection — NanoDet on your device camera
          </p>
        </div>
        {status && (
          <div className="flex items-center gap-3 text-xs" style={{ color: 'var(--color-text-secondary)' }}>
            <span title="Frames per second">
              {running ? `${status.fps.toFixed(1)} fps` : 'idle'}
            </span>
            <span title="Average detection time per frame">
              {running && status.infer_ms > 0 ? `${status.infer_ms.toFixed(0)} ms/frame` : ''}
            </span>
            <span title="Current detections">
              {running ? `${status.detections} object${status.detections === 1 ? '' : 's'}` : ''}
            </span>
          </div>
        )}
      </div>

      {/* Honest error banner */}
      {error && (
        <div
          className="flex items-start gap-2 px-3 py-2 rounded-lg text-sm"
          style={{ background: 'var(--color-error-bg, rgba(255,83,104,0.12))', color: 'var(--color-error, #ff5368)' }}
          role="alert"
        >
          <TriangleAlert size={16} style={{ marginTop: 2, flexShrink: 0 }} />
          <span>{error}</span>
        </div>
      )}

      {/* Dependency warnings (honest, actionable) */}
      {status && !depsOk && (
        <div
          className="px-3 py-2 rounded-lg text-sm"
          style={{ background: 'var(--color-bg-tertiary, #1c1c22)', color: 'var(--color-text-secondary)' }}
        >
          Missing dependencies: {!status.opencv && 'OpenCV (pip install opencv-python-headless)'}
          {!status.opencv && !status.onnxruntime && ', '}
          {!status.onnxruntime && 'onnxruntime (pip install onnxruntime)'} — install them into the
          WalmAI environment and restart the server.
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-[1fr_280px] gap-4">
        {/* Live view */}
        <div
          className="relative rounded-xl overflow-hidden flex items-center justify-center"
          style={{
            background: '#000',
            // Match the container to the real frame aspect so the overlay
            // boxes (frame fractions) align exactly with the video.
            aspectRatio:
              status && status.frame[0] > 0 && status.frame[1] > 0
                ? `${status.frame[0]} / ${status.frame[1]}`
                : '4 / 3',
            border: '1px solid var(--color-border)',
            minHeight: 320,
          }}
        >
          {running ? (
            <>
              <img
                key={streamKey}
                src={visionStreamUrl()}
                alt="Live camera stream"
                className="w-full h-full object-contain"
                style={{ display: 'block' }}
              />
              {/* Detection overlay: coordinates are fractions of the frame */}
              <div className="absolute inset-0 pointer-events-none">
                {detections.map((d, i) => (
                  <div
                    key={`${d.label}-${i}`}
                    className="absolute"
                    style={{
                      left: `${d.x * 100}%`,
                      top: `${d.y * 100}%`,
                      width: `${d.w * 100}%`,
                      height: `${d.h * 100}%`,
                      border: '2px solid var(--color-accent, #00d9ff)',
                      borderRadius: 4,
                      boxShadow: '0 0 8px rgba(0,217,255,0.35)',
                    }}
                  >
                    <span
                      className="absolute -top-5 left-0 px-1.5 py-0.5 rounded text-[10px] font-medium whitespace-nowrap"
                      style={{ background: 'var(--color-accent, #00d9ff)', color: '#000' }}
                    >
                      {d.label} {(d.score * 100).toFixed(0)}%
                    </span>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="flex flex-col items-center gap-3 text-center px-6">
              <CameraOff size={40} style={{ color: 'var(--color-text-tertiary)' }} />
              <p className="text-sm" style={{ color: 'var(--color-text-secondary)' }}>
                Camera is off. Start it to see live object detection.
              </p>
            </div>
          )}
        </div>

        {/* Controls */}
        <div className="flex flex-col gap-4">
          <div
            className="rounded-xl p-4 flex flex-col gap-3"
            style={{ background: 'var(--color-bg-secondary, #141418)', border: '1px solid var(--color-border)' }}
          >
            <h2 className="text-sm font-semibold" style={{ color: 'var(--color-text)' }}>
              Camera
            </h2>
            <label className="flex flex-col gap-1 text-xs" style={{ color: 'var(--color-text-secondary)' }}>
              Camera index
              <select
                value={camera}
                disabled={running || busy}
                onChange={(e) => setCamera(Number(e.target.value))}
                className="rounded-lg px-2 py-1.5 text-sm"
                style={{ background: 'var(--color-bg)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
              >
                {[0, 1, 2, 3].map((i) => (
                  <option key={i} value={i}>
                    Camera {i}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-xs" style={{ color: 'var(--color-text-secondary)' }}>
              Confidence threshold: {(conf * 100).toFixed(0)}%
              <input
                type="range"
                min={5}
                max={90}
                value={Math.round(conf * 100)}
                disabled={running}
                onChange={(e) => setConf(Number(e.target.value) / 100)}
              />
            </label>
            {running ? (
              <button
                onClick={onStop}
                disabled={busy}
                className="flex items-center justify-center gap-2 px-3 py-2 rounded-lg text-sm font-medium cursor-pointer"
                style={{ background: 'var(--color-error, #ff5368)', color: '#fff', border: 'none' }}
              >
                <Square size={14} /> Stop camera
              </button>
            ) : (
              <button
                onClick={onStart}
                disabled={busy || !depsOk}
                className="flex items-center justify-center gap-2 px-3 py-2 rounded-lg text-sm font-medium cursor-pointer"
                style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent, #000)', border: 'none', opacity: busy ? 0.6 : 1 }}
              >
                {busy ? <Loader2 size={14} className="animate-spin" /> : <Camera size={14} />}
                {busy ? 'Starting…' : 'Start camera'}
              </button>
            )}
          </div>

          {/* Model card */}
          <div
            className="rounded-xl p-4 flex flex-col gap-2"
            style={{ background: 'var(--color-bg-secondary, #141418)', border: '1px solid var(--color-border)' }}
          >
            <h2 className="text-sm font-semibold" style={{ color: 'var(--color-text)' }}>
              Detection model
            </h2>
            {modelReady ? (
              <p className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>
                NanoDet-m-plus (416×416, COCO 80 classes) — {(model!.size / 1e6).toFixed(1)} MB,{' '}
                {model!.license}
              </p>
            ) : dlActive ? (
              <p className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>
                Downloading… {(dlBytes / 1e6).toFixed(1)} MB received
              </p>
            ) : (
              <>
                <p className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>
                  The 3.8 MB NanoDet weights (Apache-2.0) are not downloaded yet.
                </p>
                <button
                  onClick={onDownload}
                  className="flex items-center justify-center gap-2 px-3 py-2 rounded-lg text-sm font-medium cursor-pointer"
                  style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent, #000)', border: 'none' }}
                >
                  <Download size={14} /> Download model
                </button>
              </>
            )}
            {model?.load_error && (
              <p className="text-xs" style={{ color: 'var(--color-error, #ff5368)' }}>
                {model.load_error}
              </p>
            )}
            {model?.download_error && (
              <p className="text-xs" style={{ color: 'var(--color-error, #ff5368)' }}>
                {model.download_error}
              </p>
            )}
          </div>

          {/* Live detection list */}
          <div
            className="rounded-xl p-4 flex flex-col gap-2 min-h-[120px]"
            style={{ background: 'var(--color-bg-secondary, #141418)', border: '1px solid var(--color-border)' }}
          >
            <h2 className="text-sm font-semibold" style={{ color: 'var(--color-text)' }}>
              Detections
            </h2>
            {!running ? (
              <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                Start the camera to see live detections.
              </p>
            ) : detections.length === 0 ? (
              <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                No objects above the confidence threshold.
              </p>
            ) : (
              <ul className="flex flex-col gap-1 text-xs" style={{ color: 'var(--color-text-secondary)' }}>
                {detections.map((d, i) => (
                  <li key={`${d.label}-${i}`} className="flex items-center justify-between gap-2">
                    <span>{d.label}</span>
                    <span style={{ color: 'var(--color-accent)' }}>{(d.score * 100).toFixed(0)}%</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
