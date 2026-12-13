/**
 * vision.ts — real-time camera object detection API client.
 *
 * Talks to the WalmAI vision backend (/v1/walmai/vision/*): the server owns
 * the camera, runs NanoDet (ONNX, CPU) over every frame and serves the live
 * JPEG stream + normalized detection boxes. Everything here is honest: the
 * status payload reports the real dependency/model state and errors surface
 * as thrown messages the page renders verbatim.
 */

import { apiFetch, getBase } from './api';

export interface Detection {
  label: string;
  class_id: number;
  score: number;
  /** All box geometry is a fraction (0..1) of the source frame. */
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface VisionModelStatus {
  present: boolean;
  path: string;
  size: number;
  url: string;
  license: string;
  download_active: boolean;
  download_error: string;
  download_bytes: number;
  load_error: string;
}

export interface VisionStatus {
  running: boolean;
  camera: number;
  fps: number;
  infer_ms: number;
  frame: [number, number];
  detections: number;
  error: string;
  opencv: boolean;
  onnxruntime: boolean;
  model: VisionModelStatus;
}

export async function fetchVisionStatus(): Promise<VisionStatus> {
  const res = await apiFetch('/v1/walmai/vision/status');
  if (!res.ok) {
    throw new Error(`Vision status failed (HTTP ${res.status})`);
  }
  return (await res.json()) as VisionStatus;
}

export async function startVision(opts: {
  camera?: number;
  conf?: number;
  max_fps?: number;
} = {}): Promise<VisionStatus> {
  const res = await apiFetch('/v1/walmai/vision/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      camera: opts.camera ?? 0,
      conf: opts.conf ?? 0.35,
      max_fps: opts.max_fps ?? 30,
    }),
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { error?: string };
      if (body?.error) detail = body.error;
    } catch {
      /* keep the status detail */
    }
    throw new Error(detail);
  }
  return (await res.json()) as VisionStatus;
}

export async function stopVision(): Promise<VisionStatus> {
  const res = await apiFetch('/v1/walmai/vision/stop', { method: 'POST' });
  if (!res.ok) {
    throw new Error(`Vision stop failed (HTTP ${res.status})`);
  }
  return (await res.json()) as VisionStatus;
}

export async function fetchDetections(): Promise<Detection[]> {
  const res = await apiFetch('/v1/walmai/vision/detections');
  if (!res.ok) {
    throw new Error(`Detections request failed (HTTP ${res.status})`);
  }
  const body = (await res.json()) as { detections?: Detection[] };
  return body.detections ?? [];
}

export async function downloadModel(): Promise<void> {
  const res = await apiFetch('/v1/walmai/vision/model/download', {
    method: 'POST',
  });
  if (!res.ok) {
    throw new Error(`Model download failed (HTTP ${res.status})`);
  }
}

/** MJPEG stream URL for an <img> tag (the browser renders multipart streams). */
export function visionStreamUrl(): string {
  return `${getBase()}/v1/walmai/vision/stream.mjpg`;
}
