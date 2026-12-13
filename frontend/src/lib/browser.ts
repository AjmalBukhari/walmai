/**
 * browser.ts — WalmAI's own browser API client.
 *
 * Talks to the WalmAI browser backend (/v1/walmai/browser/*), which runs
 * web search and page fetching through the Obscura headless engine on the
 * server. No external browser is ever involved; everything renders inside
 * the app. Errors surface as thrown messages the page shows verbatim.
 */

import { apiFetch, getBase } from './api';

export interface BrowserSearchResult {
  title: string;
  url: string;
  snippet: string;
}

export interface BrowserSearchResponse {
  results: BrowserSearchResult[];
  engine: string;
  via: string;
  count: number;
  ms: number;
}

export interface BrowserStatus {
  installed: boolean;
  engine: string;
  version: string;
  path: string;
  size: number;
  license: string;
  download_active: boolean;
  download_done: boolean;
  download_error: string;
  download_bytes: number;
  download_total: number;
  download_verified: boolean;
  source: string;
}

export interface BrowserFetchResult {
  url: string;
  title: string;
  format: string;
  content: string;
  truncated: boolean;
  ms: number;
}

/**
 * Decide whether the address-bar input should navigate (URL-like) or search.
 * Mirrors mainstream browser behaviour: a host with a dot, a localhost or a
 * bare IP navigates; anything else is a search query.
 */
export function isUrlLike(input: string): boolean {
  const s = (input || '').trim();
  if (!s || /\s/.test(s)) return false;
  if (/^https?:\/\//i.test(s)) return true;
  const stripped = s.replace(/^[a-z][a-z0-9+.-]*:\/\//i, '');
  const host = stripped.split(/[/?#]/)[0];
  if (!host) return false;
  if (/^localhost(:\d+)?$/i.test(host)) return true;
  if (/^\d{1,3}(\.\d{1,3}){3}(:\d+)?$/.test(host)) return true;
  // host.tld[:port] — at least one dot between alphanumerics
  if (/^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+(:\d+)?/i.test(host)) {
    // A trailing dot pattern alone is not enough for things like "v1.2";
    // require a plausible TLD (2+ letters) on the last label.
    const lastLabel = host.split(':')[0].split('.').pop() || '';
    return /^[a-z]{2,}$/i.test(lastLabel) || /^\d{1,3}(\.\d{1,3}){3}$/.test(host.split(':')[0]);
  }
  return false;
}

/** Add a scheme when the user typed a bare host (localhost/IP → http). */
export function normalizeUrl(input: string): string {
  const s = (input || '').trim();
  if (!s) return s;
  if (/^https?:\/\//i.test(s)) return s;
  const host = s.split(/[/?#]/)[0].split(':')[0];
  if (/^localhost$/i.test(host) || /^\d{1,3}(\.\d{1,3}){3}$/.test(host)) {
    return `http://${s}`;
  }
  return `https://${s}`;
}

async function errorDetail(res: Response, fallback: string): Promise<string> {
  try {
    const body = (await res.json()) as { error?: string };
    if (body?.error) return String(body.error);
  } catch {
    /* keep the status fallback */
  }
  return `${fallback} (HTTP ${res.status})`;
}

export async function fetchBrowserStatus(): Promise<BrowserStatus> {
  const res = await apiFetch('/v1/walmai/browser/status');
  if (!res.ok) throw new Error(await errorDetail(res, 'Browser status failed'));
  return (await res.json()) as BrowserStatus;
}

export async function postEngineDownload(): Promise<void> {
  const res = await apiFetch('/v1/walmai/browser/engine/download', { method: 'POST' });
  if (!res.ok) throw new Error(await errorDetail(res, 'Engine download failed'));
}

export async function browserSearch(query: string, limit = 10): Promise<BrowserSearchResponse> {
  const res = await apiFetch('/v1/walmai/browser/search', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, limit }),
  });
  if (!res.ok) throw new Error(await errorDetail(res, 'Search failed'));
  return (await res.json()) as BrowserSearchResponse;
}

export async function browserFetch(
  url: string,
  format: 'markdown' | 'text' | 'html' = 'markdown',
): Promise<BrowserFetchResult> {
  const res = await apiFetch('/v1/walmai/browser/fetch', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url, format }),
  });
  if (!res.ok) throw new Error(await errorDetail(res, 'Page fetch failed'));
  return (await res.json()) as BrowserFetchResult;
}

/** URL for the engine-rendered PNG screenshot (cache-busted per request). */
export function screenshotUrl(url: string, bust: number | string = 0): string {
  const base = `${getBase()}/v1/walmai/browser/screenshot`;
  const sep = base.includes('?') ? '&' : '?';
  return `${base}?url=${encodeURIComponent(url)}${sep}b=${bust}`;
}
