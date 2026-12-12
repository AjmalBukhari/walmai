/**
 * AssistantIdentity — the centralized identity of the user's AI (master prompt §3).
 *
 * One place owns name / voice / language / speed / theme: the server
 * (/v1/walmai/identity). This module keeps a reactive local mirror, caches it
 * in localStorage for instant offline startup, and hydrates from the server on
 * load. Every UI string and voice path reads the AI name from here — nothing
 * hardcodes "Jarvis"/"WalmAI" anymore.
 */

import { useSyncExternalStore } from 'react';

export type IdentityTheme = 'dark' | 'light' | 'system';

export interface AssistantIdentity {
  name: string;
  name_is_default: boolean;
  is_setup: boolean;
  voice: string;
  language: string;
  speed: number; // 0.5 .. 2.0
  theme: IdentityTheme;
}

const CACHE_KEY = 'walmai-identity';

const DEFAULTS: AssistantIdentity = {
  name: 'WalmAI',
  name_is_default: true,
  is_setup: false,
  voice: 'en-US-ChristopherNeural',
  language: '',
  speed: 1,
  theme: 'dark',
};

function readCache(): AssistantIdentity | null {
  try {
    if (typeof localStorage === 'undefined') return null;
    const raw = localStorage.getItem(CACHE_KEY);
    if (!raw) return null;
    return { ...DEFAULTS, ...(JSON.parse(raw) as Partial<AssistantIdentity>) };
  } catch {
    return null;
  }
}

function writeCache(identity: AssistantIdentity): void {
  try {
    localStorage.setItem(CACHE_KEY, JSON.stringify(identity));
  } catch {
    /* private mode — server remains the source of truth */
  }
}

type Listener = () => void;

class IdentityStore {
  private current: AssistantIdentity;
  private listeners = new Set<Listener>();
  private hydrated = false;

  constructor() {
    this.current = readCache() ?? DEFAULTS;
    // Apply the cached theme immediately so first paint matches the identity.
    applyThemeClass(this.current.theme);
  }

  get(): AssistantIdentity {
    return this.current;
  }

  subscribe(fn: Listener): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  private set(next: AssistantIdentity): void {
    this.current = next;
    writeCache(next);
    applyThemeClass(next.theme);
    this.listeners.forEach((fn) => {
      try {
        fn();
      } catch {
        /* listener errors never break identity */
      }
    });
  }

  /** Pull the server identity (source of truth). Call once at app start. */
  async hydrate(): Promise<AssistantIdentity> {
    try {
      const res = await fetch('/v1/walmai/identity', { cache: 'no-store' });
      if (!res.ok) throw new Error(String(res.status));
      const body = (await res.json()) as AssistantIdentity;
      this.hydrated = true;
      this.set({ ...DEFAULTS, ...body });
      return this.current;
    } catch {
      return this.current; // offline: keep cache/defaults
    }
  }

  get isHydrated(): boolean {
    return this.hydrated;
  }

  /**
   * Update a slice of the identity. Optimistic locally, confirmed by the
   * server; reverts on failure and rethrows so callers can toast.
   */
  async update(
    partial: Partial<Pick<AssistantIdentity, 'name' | 'voice' | 'language' | 'speed' | 'theme'>>,
  ): Promise<AssistantIdentity> {
    const prev = this.current;
    // Map to the server field names (server: voice_id; local: voice).
    const body: Record<string, unknown> = { ...partial };
    if ('voice' in body) {
      body.voice_id = body.voice;
      delete body.voice;
    }
    this.set({ ...prev, ...(partial as Partial<AssistantIdentity>) });
    try {
      const res = await fetch('/v1/walmai/identity', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        const text = await res.text().catch(() => '');
        throw new Error(`identity update failed: ${res.status} ${text}`);
      }
      const confirmed = (await res.json()) as AssistantIdentity;
      this.set({ ...DEFAULTS, ...confirmed });
      return this.current;
    } catch (err) {
      this.set(prev); // revert optimistic update
      throw err;
    }
  }
}

function applyThemeClass(theme: IdentityTheme): void {
  try {
    if (typeof document === 'undefined') return; // node test env / SSR
    const root = document.documentElement;
    root.classList.remove('dark', 'light');
    if (theme === 'dark') root.classList.add('dark');
    else if (theme === 'light') root.classList.add('light');
    // 'system' => no class; the CSS media query decides.
  } catch {
    /* theme application is best-effort outside the browser */
  }
}

export const identityStore = new IdentityStore();

/** Reactive AssistantIdentity for React components. */
export function useIdentity(): AssistantIdentity {
  return useSyncExternalStore(
    (cb) => identityStore.subscribe(cb),
    () => identityStore.get(),
    () => identityStore.get(),
  );
}

/** The AI name, safe to call anywhere (cached value; server confirms async). */
export function aiName(): string {
  return identityStore.get().name;
}

/** Convenience: speak a line through the server voice (best-effort). */
export async function speakLine(text: string, nameIt = false): Promise<void> {
  try {
    const res = await fetch('/v1/walmai/speak', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, name_it: nameIt }),
    });
    if (!res.ok) return;
    const { audioEngine } = await import('./audioEngine');
    audioEngine.ensureContext();
    await audioEngine.playBlob(await res.blob());
  } catch {
    /* voice is best-effort everywhere */
  }
}