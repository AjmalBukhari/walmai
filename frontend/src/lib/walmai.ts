// WalmAI branding layer — talks to the /v1/walmai/* API and applies the
// user-chosen AI name across the whole UI (title, setup gate, headers).

import { aiName as centralAiName } from './identity';

export interface WalmAINameState {
  name: string;
  is_set: boolean;
  is_default: boolean;
}

export interface WalmAIBranding extends Record<string, unknown> {
  name: string;
  version?: string;
  app_title?: string;
  greeting?: string;
  placeholder?: string;
  sidebar_title?: string;
  persona_system_prompt?: string;
}

export interface VoiceOption {
  id: string;
  locale: string;
  gender: string;
}

const WALMAI_BASE = ''; // same-origin via the Vite proxy (/v1/*)

/** The AI's name — centralized in AssistantIdentity (server is the source of truth). */
export function aiName(): string {
  return centralAiName();
}

/** The REAL edge-tts voice catalogue (disk-cached server-side for offline runs). */
export async function fetchVoices(localePrefix = ''): Promise<{ voices: VoiceOption[]; source: string }> {
  const url = localePrefix
    ? `/v1/walmai/voices?locale=${encodeURIComponent(localePrefix)}`
    : '/v1/walmai/voices';
  const res = await fetch(url, { cache: 'no-store' });
  if (!res.ok) throw new Error(`voices fetch failed: ${res.status}`);
  const body = (await res.json()) as { voices: VoiceOption[]; source: string };
  return { voices: body.voices ?? [], source: body.source ?? 'none' };
}

async function jsonFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${WALMAI_BASE}${url}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`WalmAI API ${url} failed: ${res.status} ${text}`);
  }
  return (await res.json()) as T;
}

export async function fetchWalmAIName(): Promise<WalmAINameState> {
  return jsonFetch<WalmAINameState>('/v1/walmai/name');
}

export async function setWalmAIName(name: string): Promise<WalmAIBranding> {
  return jsonFetch<WalmAIBranding>('/v1/walmai/name', {
    method: 'POST',
    body: JSON.stringify({ name }),
  });
}

export async function fetchWalmAIBranding(): Promise<WalmAIBranding> {
  return jsonFetch<WalmAIBranding>('/v1/walmai/branding');
}

/** Apply the AI name to browser chrome (tab title). */
export function applyBrandingToDocument(branding: WalmAIBranding) {
  if (branding.app_title) {
    document.title = String(branding.app_title);
  } else if (branding.name) {
    document.title = String(branding.name);
  }
  try {
    localStorage.setItem('walmai-name', String(branding.name ?? ''));
  } catch {
    /* private mode */
  }
}

/** Speak a line through the WalmAI voice (POST /v1/walmai/speak). */
export async function speakWalmAI(text: string, nameIt = false): Promise<void> {
  const res = await fetch('/v1/walmai/speak', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, name_it: nameIt }),
  });
  if (!res.ok) return; // voice is best-effort
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  try {
    const audio = new Audio(url);
    await audio.play();
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), 30_000);
  }
}
