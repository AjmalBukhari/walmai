// WalmAI API client — every string of the user-chosen AI name flows through
// here. Same-origin via the Vite proxy (/v1/*), so no absolute URL leaks.

export interface NameState {
  name: string;
  is_set: boolean;
  is_default: boolean;
}

export interface Branding extends Record<string, unknown> {
  name: string;
  version?: string;
  app_title?: string;
  greeting?: string;
  placeholder?: string;
}

export interface ChatMessage {
  role: 'system' | 'user' | 'assistant';
  content: string;
}

import { getServerBase } from './server';

// Same-origin on desktop (Vite proxy); absolute origin on mobile (Capacitor
// points at the PC). One helper keeps every call consistent.
const u = (p: string) => getServerBase() + p;

async function jsonFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(u(url), {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`${url} failed: ${res.status} ${text.slice(0, 200)}`);
  }
  return (await res.json()) as T;
}

export const api = {
  getName: () => jsonFetch<NameState>('/v1/walmai/name'),
  setName: (name: string) =>
    jsonFetch<Branding>('/v1/walmai/name', {
      method: 'POST',
      body: JSON.stringify({ name }),
    }),
  getBranding: () => jsonFetch<Branding>('/v1/walmai/branding'),
  getInfo: () => jsonFetch<Record<string, unknown>>('/v1/walmai/info'),

  chat: async (messages: ChatMessage[], model?: string): Promise<string> => {
    const body: Record<string, unknown> = { messages, stream: false };
    if (model) body.model = model;
    const res = await fetch(u('/v1/chat/completions'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`chat failed: ${res.status}`);
    const data = await res.json();
    return data.choices?.[0]?.message?.content ?? '';
  },

  // TTS: returns a WAV blob URL the caller can play.
  speak: async (text: string, nameIt = false): Promise<string | null> => {
    try {
      const res = await fetch(u('/v1/walmai/speak'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, name_it: nameIt }),
      });
      if (!res.ok) return null;
      const blob = await res.blob();
      return URL.createObjectURL(blob);
    } catch {
      return null;
    }
  },

  // STT: send recorded audio (WAV) -> transcript.
  transcribe: async (wav: Blob): Promise<string> => {
    const form = new FormData();
    form.append('file', wav, 'speech.wav');
    const res = await fetch(u('/v1/walmai/stt'), { method: 'POST', body: form });
    if (!res.ok) throw new Error(`stt failed: ${res.status}`);
    const data = await res.json();
    return data.text ?? '';
  },
};
