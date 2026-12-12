// NameSetupGate — the WalmAI flow.
//
// On first start the AI has no name yet. This gate blocks the app with a
// full-screen setup: the user types the name they want their AI to have
// (e.g. "Jarivs"). From then on that name replaces the default everywhere —
// tab title, greetings, voice, chat persona — because every string flows
// through the server-side branding module (/v1/walmai/*).
import { useCallback, useEffect, useState } from 'react';
import {
  applyBrandingToDocument,
  fetchWalmAIName,
  setWalmAIName,
  type WalmAIBranding,
} from '../lib/walmai';

const SUGGESTIONS = ['Jarvis', 'Friday', 'Ultron', 'WalmAI', 'Alexa', 'Sam'];

export function NameSetupGate({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<'loading' | 'setup' | 'ready'>('loading');
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await fetchWalmAIName();
        if (cancelled) return;
        if (res.is_set) {
          // Already named — pull full branding for the document title.
          const branding = await fetchBrandingSafe();
          if (!cancelled && branding) applyBrandingToDocument(branding);
          setState('ready');
        } else {
          setState('setup');
        }
      } catch {
        // Server unreachable: let the app render; API errors surface in-UI.
        if (!cancelled) setState('ready');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const submit = useCallback(async () => {
    const trimmed = name.trim();
    if (!trimmed) {
      setError('Naam khaali nahi ho sakta.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      const branding = (await setWalmAIName(trimmed)) as WalmAIBranding;
      applyBrandingToDocument(branding ?? { name: trimmed });
      // Brief celebration, then hand over to the app.
      setState('ready');
    } catch (e: any) {
      setError(e?.message ?? 'Naam set nahi ho saka — dobara koshish karein.');
    } finally {
      setSaving(false);
    }
  }, [name]);

  if (state === 'loading') {
    return (
      <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-black text-neutral-300">
        <div className="animate-pulse text-sm tracking-widest">WALM AI…</div>
      </div>
    );
  }

  if (state === 'ready') return <>{children}</>;

  return (
    <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-gradient-to-b from-black via-neutral-950 to-black p-6">
      <div className="w-full max-w-lg rounded-2xl border border-red-900/40 bg-neutral-950/80 p-8 shadow-[0_0_80px_rgba(225,6,0,0.15)]">
        <div className="mb-2 flex items-center gap-3">
          <span className="inline-block h-4 w-4 animate-pulse rounded-full bg-red-600 shadow-[0_0_18px_rgba(225,6,0,0.9)]" />
          <h1 className="text-2xl font-bold tracking-tight text-white">WalmAI</h1>
        </div>
        <p className="mb-6 text-sm text-neutral-400">
          Personal AI, on personal devices. Pehla qadam: <strong className="text-red-400">apne AI ka naam rakhein</strong> —
          uske baad har jagah sirf wahi naam chalega.
        </p>

        <label className="mb-2 block text-xs uppercase tracking-widest text-neutral-500">
          AI ka naam
        </label>
        <input
          autoFocus
          value={name}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && submit()}
          placeholder="jaise: Jarvis"
          maxLength={24}
          className="mb-3 w-full rounded-lg border border-neutral-800 bg-black px-4 py-3 text-lg text-white outline-none focus:border-red-600"
        />
        <div className="mb-4 flex flex-wrap gap-2">
          {SUGGESTIONS.map((s) => (
            <button
              key={s}
              onClick={() => setName(s)}
              className="rounded-full border border-neutral-800 px-3 py-1 text-xs text-neutral-400 transition hover:border-red-700 hover:text-red-300"
            >
              {s}
            </button>
          ))}
        </div>
        {error && <p className="mb-3 text-sm text-red-400">{error}</p>}
        <button
          onClick={submit}
          disabled={saving}
          className="w-full rounded-lg bg-red-600 px-4 py-3 font-semibold text-white transition hover:bg-red-500 disabled:opacity-50"
        >
          {saving ? 'Set ho raha hai…' : 'Naam set karein →'}
        </button>
        <p className="mt-4 text-center text-[11px] text-neutral-600">
          Naam baad mein bhi badla ja sakta hai: <code className="text-neutral-500">walmai name "X"</code>
        </p>
      </div>
    </div>
  );
}

async function fetchBrandingSafe(): Promise<WalmAIBranding | null> {
  try {
    const res = await fetch('/v1/walmai/branding');
    if (!res.ok) return null;
    return (await res.json()) as WalmAIBranding;
  } catch {
    return null;
  }
}
