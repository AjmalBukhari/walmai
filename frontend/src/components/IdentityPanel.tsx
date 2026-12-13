/**
 * IdentityPanel — the AssistantIdentity settings section (master prompt §3):
 * rename the AI, pick voice/language/speed/theme, re-run onboarding. Every
 * control writes through to the server identity (the source of truth) and the
 * whole UI follows via the identity store.
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import { Save, Sparkles, Loader2, RotateCcw } from 'lucide-react';
import { toast } from 'sonner';
import { identityStore, useIdentity, speakLine } from '../lib/identity';
import { fetchVoices, type VoiceOption } from '../lib/walmai';
import { useAppStore } from '../lib/store';
import { OnboardingFlow } from './Onboarding';

function Row({ label, description, children }: { label: string; description?: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 py-3" style={{ borderBottom: '1px solid var(--color-border-subtle)' }}>
      <div className="min-w-0">
        <div className="text-sm" style={{ color: 'var(--color-text)' }}>{label}</div>
        {description && (
          <div className="text-xs mt-0.5 break-words" style={{ color: 'var(--color-text-tertiary)' }}>{description}</div>
        )}
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}

export function IdentityPanel() {
  const identity = useIdentity();
  const updateSettings = useAppStore((s) => s.updateSettings);
  const [name, setName] = useState(identity.name);
  const [nameSaving, setNameSaving] = useState(false);
  const [voices, setVoices] = useState<VoiceOption[]>([]);
  const [rerunOnb, setRerunOnb] = useState(false);

  useEffect(() => setName(identity.name), [identity.name]);

  useEffect(() => {
    let cancelled = false;
    fetchVoices()
      .then(({ voices: list }) => {
        if (!cancelled) setVoices(list);
      })
      .catch(() => {
        /* offline: keep the current voice id editable via the select fallback */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const locales = useMemo(() => {
    const set = new Set<string>();
    for (const v of voices) if (v.locale) set.add(v.locale);
    return [...set].sort();
  }, [voices]);

  const grouped = useMemo(() => {
    const byLocale = new Map<string, VoiceOption[]>();
    for (const v of voices) {
      const key = v.locale || 'other';
      if (!byLocale.has(key)) byLocale.set(key, []);
      byLocale.get(key)!.push(v);
    }
    return [...byLocale.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  }, [voices]);

  const saveName = useCallback(async () => {
    const trimmed = name.trim();
    if (!trimmed || trimmed === identity.name) return;
    setNameSaving(true);
    try {
      await identityStore.update({ name: trimmed });
      toast.success(`Ab har jagah sirf ${trimmed}.`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Naam save nahi hua');
      setName(identity.name);
    } finally {
      setNameSaving(false);
    }
  }, [name, identity.name]);

  const setThemeBoth = useCallback(
    async (theme: 'dark' | 'light' | 'system') => {
      updateSettings({ theme });
      try {
        await identityStore.update({ theme });
      } catch {
        toast.error('Theme server par sync nahi hui');
      }
    },
    [updateSettings],
  );

  return (
    <>
      <div className="rounded-xl p-5" style={{ background: 'var(--color-surface)', border: '1px solid var(--color-border)' }}>
        <h3 className="text-sm font-semibold mb-1" style={{ color: 'var(--color-text)' }}>
          Assistant Identity
        </h3>
        <p className="text-xs mb-2" style={{ color: 'var(--color-text-tertiary)' }}>
          Aapke AI ka naam, awaaz aur speed — server par save, har device/jagah apply.
        </p>

        <Row label="AI naam" description="Yahi naam chat, voice, greetings mein use hota hai">
          <div className="flex items-center gap-1.5">
            <input
              className="wm-input"
              style={{ fontSize: '0.8125rem', padding: '0.375rem 0.625rem', width: 180 }}
              value={name}
              maxLength={24}
              onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && void saveName()}
              aria-label="AI name"
            />
            <button
              className="wm-btn wm-btn-primary"
              style={{ padding: '0.375rem 0.75rem', fontSize: '0.75rem' }}
              onClick={() => void saveName()}
              disabled={nameSaving || !name.trim() || name.trim() === identity.name}
            >
              {nameSaving ? <Loader2 size={13} className="animate-spin" /> : <Save size={13} />} Save
            </button>
          </div>
        </Row>

        <Row label="Voice" description={voices.length ? `${voices.length} voices available` : 'offline — current voice id editable'}>
          <div className="flex items-center gap-1.5">
            <select
              className="text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer max-w-[220px]"
              style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
              value={identity.voice}
              onChange={async (e) => {
                try {
                  await identityStore.update({ voice: e.target.value });
                } catch {
                  toast.error('Voice save nahi hui');
                }
              }}
              aria-label="TTS voice"
            >
              {!voices.some((v) => v.id === identity.voice) && <option value={identity.voice}>{identity.voice}</option>}
              {grouped.map(([locale, list]) => (
                <optgroup key={locale} label={locale}>
                  {list.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.id} ({v.gender})
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
            <button
              className="wm-btn wm-btn-ghost"
              style={{ padding: '0.375rem 0.75rem', fontSize: '0.75rem' }}
              onClick={() => void speakLine('Namaste! Main {name} hoon. Aapki awaaz test.', false)}
              title="Test this voice"
            >
              <Sparkles size={13} /> Test
            </button>
          </div>
        </Row>

        <Row label="STT language" description="speech recognition ki preferred language">
          <select
            className="text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer"
            style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
            value={identity.language}
            onChange={async (e) => {
              try {
                await identityStore.update({ language: e.target.value });
              } catch {
                toast.error('Language save nahi hui');
              }
            }}
            aria-label="STT language"
          >
            <option value="">Auto (detect)</option>
            {locales.map((loc) => (
              <option key={loc} value={loc}>{loc}</option>
            ))}
          </select>
        </Row>

        <Row label="Speed" description={`awaaz ki raftaar — ×${identity.speed.toFixed(2)}`}>
          <div className="flex items-center gap-2" style={{ width: 200 }}>
            <input
              type="range"
              className="wm-slider"
              min={0.5}
              max={2}
              step={0.05}
              value={identity.speed}
              onChange={(e) => {
                // optimistic local; server confirms on release
                identityStore.update({ speed: Number(e.target.value) }).catch(() => {});
              }}
              aria-label="Speech speed"
            />
            <span className="hud-mono text-xs" style={{ color: 'var(--color-text-secondary)', minWidth: 44 }}>
              ×{identity.speed.toFixed(2)}
            </span>
          </div>
        </Row>

        <Row label="Theme" description="identity theme — poori app follow karti hai">
          <div className="wm-seg-control" role="group" aria-label="Theme">
            {(['dark', 'light', 'system'] as const).map((t) => (
              <button
                key={t}
                className={`wm-seg-btn ${identity.theme === t ? 'wm-seg-btn-active' : ''}`}
                onClick={() => void setThemeBoth(t)}
                style={{ textTransform: 'capitalize' }}
              >
                {t}
              </button>
            ))}
          </div>
        </Row>

        <Row label="Onboarding" description="poora first-run flow dobara chalaen (naam, voice, theme)">
          <button className="wm-btn wm-btn-ghost" style={{ padding: '0.375rem 0.75rem', fontSize: '0.75rem' }} onClick={() => setRerunOnb(true)}>
            <RotateCcw size={13} /> Re-run
          </button>
        </Row>
      </div>

      {rerunOnb && <OnboardingFlow onDone={() => setRerunOnb(false)} />}
    </>
  );
}