/**
 * windowControls — desktop window chrome bridge.
 *
 * The WalmAI desktop shell (pywebview / WebView2) runs frameless on Windows:
 * the app draws its own minimize / maximize / close controls and handles
 * dragging natively via the Win32 message trick (WM_NCLBUTTONDOWN +
 * HTCAPTION / HTLEFT...). This module exposes those operations to React in a
 * way that degrades to `null` everywhere else (browser, Android, Tauri-web).
 */

export interface WindowControlsApi {
  minimize(): void;
  maximize(): void;
  close(): void;
  /** True when the native window is maximised (source of truth). */
  isMaximized(): Promise<boolean>;
  /** Begin a native window drag (title-bar behaviour, incl. snap). */
  drag(): void;
  /** Native edge-resize hit test at client coords (x, y). */
  hitTest(x: number, y: number): void;
}

declare global {
  interface Window {
    pywebview?: { api?: Record<string, (...args: unknown[]) => Promise<unknown>> };
  }
}

export function isPywebview(): boolean {
  return typeof window !== 'undefined' && !!window.pywebview && !!window.pywebview.api;
}

/** Resize margin (px) treated as "grabbing a window border". */
const EDGE_MARGIN = 8;

/** True when the pointer sits within the resize margin of a window edge. */
export function isNearWindowEdge(point: { clientX: number; clientY: number }): boolean {
  if (typeof window === 'undefined') return false;
  const m = EDGE_MARGIN;
  return (
    point.clientX <= m ||
    point.clientY <= m ||
    point.clientX >= window.innerWidth - m ||
    point.clientY >= window.innerHeight - m
  );
}

/**
 * Mousedown handler for draggable chrome (header, home backdrop): near an
 * edge → native resize; otherwise → native title-bar drag. No-op outside the
 * desktop shell.
 */
export function chromeMouseDown(e: { clientX: number; clientY: number }): void {
  const controls = getWindowControls();
  if (!controls) return;
  if (isNearWindowEdge(e)) controls.hitTest(e.clientX, e.clientY);
  else controls.drag();
}

let cached: WindowControlsApi | null | undefined;

/** Resolve the window-control API once the pywebview bridge is ready. */
export function getWindowControls(): WindowControlsApi | null {
  if (cached !== undefined) return cached;
  if (!isPywebview()) {
    cached = null;
    return cached;
  }
  const api = window.pywebview!.api!;
  if (typeof api.win_minimize !== 'function') {
    cached = null;
    return cached;
  }
  cached = {
    minimize: () => void api.win_minimize(),
    maximize: () => void api.win_maximize(),
    close: () => void api.win_close(),
    isMaximized: async () => {
      try {
        const fn = api.win_is_maximized;
        return fn ? Boolean(await fn()) : false;
      } catch {
        return false;
      }
    },
    drag: () => void api.win_drag(),
    hitTest: (x: number, y: number) => void api.win_hit_test(x, y),
  };
  return cached;
}

/**
 * Wait for the pywebview bridge to appear (it is injected slightly after page
 * load). Returns null quickly when not running inside pywebview at all.
 */
export function whenPywebviewReady(timeoutMs = 4000): Promise<WindowControlsApi | null> {
  return new Promise((resolve) => {
    if (isPywebview()) {
      resolve(getWindowControls());
      return;
    }
    const started = Date.now();
    const timer = window.setInterval(() => {
      if (isPywebview()) {
        window.clearInterval(timer);
        resolve(getWindowControls());
      } else if (Date.now() - started > timeoutMs) {
        window.clearInterval(timer);
        resolve(null);
      }
    }, 150);
  });
}