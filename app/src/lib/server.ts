// Where the WalmAI API lives.
//
// Desktop (pywebview / browser): the Vite proxy makes /v1/* same-origin, so
// the base is ''. Mobile (Capacitor): the app runs from its own origin and
// must point at the PC — the user sets it once (Connect screen), stored in
// localStorage.
const KEY = 'walmai-server-base';

export function isNative(): boolean {
  try {
    return !!(window as any).Capacitor?.isNativePlatform?.();
  } catch {
    return false;
  }
}

export function getServerBase(): string {
  try {
    return localStorage.getItem(KEY) || '';
  } catch {
    return '';
  }
}

export function setServerBase(base: string) {
  try {
    localStorage.setItem(KEY, base.replace(/\/+$/, ''));
  } catch {
    /* private mode */
  }
}

/** Normalise whatever the user typed into a usable origin. */
export function normalizeBase(input: string): string {
  let v = input.trim();
  if (!v) return '';
  if (!/^https?:\/\//i.test(v)) v = `http://${v}`;
  return v.replace(/\/+$/, '');
}

/** Probe a candidate base until /v1/walmai/name answers. */
export async function probeServer(base: string): Promise<boolean> {
  try {
    const res = await fetch(`${base}/v1/walmai/name`, { signal: AbortSignal.timeout(6000) });
    return res.ok;
  } catch {
    return false;
  }
}