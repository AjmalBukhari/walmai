/**
 * Onboarding — the immersive 4-screen first-run flow (master prompt §3).
 *
 *  0. Welcome      — product promise, the orb wakes up
 *  1. Name         — the user names their AI (server-validated, live preview)
 *  2. Personalize  — voice / language / speed / theme, with a REAL voice test
 *  3. Initialize   — genuine connection sequence (synthesis probe + engine info)
 *
 * Everything here is real: the voice test synthesizes through the actual TTS
 * backend, the engine row shows the actual backends, the name persists to the
 * server identity. No simulated progress, no fake telemetry.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowRight,
  ArrowLeft,
  Check,
  Loader2,
  Mic,
  Moon,
  ShieldCheck,
  Sun,
  Volume2,
  Sparkles,
  Gauge,
  Globe,
  Cpu,
} from 'lucide-react';
import { AIOrb, type OrbVisualState } from './orb/AIOrb';
import { AudioVisualizer } from './audio/AudioVisualizer';
import { audioEngine, useAudioEngineState } from '../lib/audioEngine';
import { identityStore, speakLine, useIdentity, type IdentityTheme } from '../lib/identity';
import { fetchVoices, fetchWalmAIBranding, applyBrandingToDocument, type VoiceOption } from '../lib/walmai';

const NAME_SUGGESTIONS = ['JARVIS', 'NOVA', 'AURA', 'ORION', 'ATLAS'];

/** Offline-safe fallback voices (all real Azure/edge voices). */
const FALLBACK_VOICES: VoiceOption[] = [
  { id: 'en-US-ChristopherNeural', locale: 'en-US', gender: 'Male' },
  { id: 'en-US-AriaNeural', locale: 'en-US', gender: 'Female' },
  { id: 'en-GB-RyanNeural', locale: 'en-GB', gender: 'Male' },
  { id: 'en-GB-SoniaNeural', locale: 'en-GB', gender: 'Female' },
];

const SAMPLE_LINE = 'Namaste! Main {name} hoon. Bataiye kya madad karun?';

// --------------------------------------------------------------------- gate

export function OnboardingGate({ children }: { children: React.ReactNode }) {
  const [phase, setPhase] = useState<'loading' | 'onboarding' | 'ready'>('loading');

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const id = await identityStore.hydrate();
      if (!cancelled) setPhase(id.is_setup ? 'ready' : 'onboarding');
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Once the flow is done, brand the document title from the server payload.
  useEffect(() => {
    if (phase !== 'ready') return;
    let cancelled = false;
    fetchWalmAIBranding()
      .then((b) => {
        if (!cancelled) applyBrandingToDocument(b);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [phase]);

  if (phase === 'ready') return <>{children}</>;
  if (phase === 'onboarding') return <OnboardingFlow onDone={() => setPhase('ready')} />;
  return <OnboardingSplash />;
}

function OnboardingSplash() {
  return (
    <div className="wm-onb-shell wm-aurora" style={{ justifyContent: 'center' }}>
      <AIOrb size={140} state="connecting" />
      <div className="wm-shimmer-text" style={{ fontFamily: 'var(--font-display)', fontWeight: 600, fontSize: '1.125rem' }}>
        WalmAI
      </div>
    </div>
  );
}

// ------------------------------------------------------------------- flow

export function OnboardingFlow({ onDone }: { onDone: () => void }) {
  const [step, setStep] = useState(0);

  // Identity form state (server confirms each save).
  const [name, setName] = useState('');
  const [nameError, setNameError] = useState('');
  const [savingName, setSavingName] = useState(false);
  const [voice, setVoice] = useState('');
  const [voices, setVoices] = useState<VoiceOption[]>([]);
  const [voicesSource, setVoicesSource] = useState<'loading' | 'live' | 'cached' | 'fallback'>('loading');
  const [voiceQuery, setVoiceQuery] = useState('');
  const [language, setLanguage] = useState('');
  const [speed, setSpeed] = useState(1);
  const [theme, setTheme] = useState<IdentityTheme>('dark');
  const [testing, setTesting] = useState(false);
  const [testError, setTestError] = useState('');

  // Init sequence (step 3) — real probes.
  const [initOrb, setInitOrb] = useState<OrbVisualState>('connecting');
  const [initRows, setInitRows] = useState<{ label: string; detail: string; state: 'pending' | 'active' | 'done' | 'fail' }[]>([
    { label: 'Identity save', detail: '', state: 'pending' },
    { label: 'Voice check', detail: '', state: 'pending' },
    { label: 'Engine connect', detail: '', state: 'pending' },
  ]);

  const engineState = useAudioEngineState();

  // Pre-fill from any cached identity (rename flows, retries).
  useEffect(() => {
    const id = identityStore.get();
    if (id.name && !id.name_is_default) setName(id.name);
    if (id.voice) setVoice(id.voice);
    if (id.language) setLanguage(id.language);
    if (id.speed) setSpeed(id.speed);
    setTheme(id.theme === 'light' ? 'light' : 'dark');
  }, []);

  // Load the real voice catalogue when the personalize step opens.
  useEffect(() => {
    if (step !== 2 || voices.length > 0) return;
    let cancelled = false;
    fetchVoices()
      .then(({ voices: list, source }) => {
        if (cancelled) return;
        if (list.length > 0) {
          setVoices(list);
          setVoicesSource(source === 'edge' ? 'live' : 'cached');
          if (!voice) setVoice(list[0].id);
        } else {
          setVoices(FALLBACK_VOICES);
          setVoicesSource('fallback');
        }
      })
      .catch(() => {
        if (cancelled) return;
        setVoices(FALLBACK_VOICES);
        setVoicesSource('fallback');
      });
    return () => {
      cancelled = true;
    };
  }, [step, voices.length, voice]);

  const locales = useMemo(() => {
    const set = new Set<string>();
    for (const v of voices) if (v.locale) set.add(v.locale);
    return [...set].sort();
  }, [voices]);

  const filteredVoices = useMemo(() => {
    const q = voiceQuery.trim().toLowerCase();
    const list = q ? voices.filter((v) => v.id.toLowerCase().includes(q) || v.locale.toLowerCase().includes(q)) : voices;
    return list.slice(0, 60);
  }, [voices, voiceQuery]);

  const saveName = useCallback(async (): Promise<boolean> => {
    const trimmed = name.trim();
    if (!trimmed) {
      setNameError('Naam khaali nahi ho sakta — ek naam chunein.');
      return false;
    }
    setSavingName(true);
    setNameError('');
    try {
      await identityStore.update({ name: trimmed });
      setSavingName(false);
      return true;
    } catch (err) {
      setSavingName(false);
      setNameError(err instanceof Error ? err.message.replace(/^identity update failed:\s*\d*\s*/, '') : 'Save nahi ho paya');
      return false;
    }
  }, [name]);

  const testVoice = useCallback(async (): Promise<void> => {
    setTesting(true);
    setTestError('');
    audioEngine.ensureContext();
    try {
      // Persist the slice first so the server synthesizes with these settings.
      await identityStore.update({ voice, language, speed, theme });
      await speakLine(SAMPLE_LINE, false);
      if (audioEngine.getState() !== 'playing') {
        setTestError('Awaaz play nahi hui — backend check karein.');
      }
    } catch (err) {
      setTestError(err instanceof Error ? err.message : 'Test fail hua');
    } finally {
      setTesting(false);
    }
  }, [voice, language, speed, theme]);

  // ---------------------------------------------------------- init sequence
  const [retryCount, setRetryCount] = useState(0);
  useEffect(() => {
    if (step !== 3) return;
    let cancelled = false;

    const setRow = (
      i: number,
      patch: Partial<{ label: string; detail: string; state: 'pending' | 'active' | 'done' | 'fail' }>,
    ) => {
      if (!cancelled) setInitRows((rows) => rows.map((r, idx) => (idx === i ? { ...r, ...patch } : r)));
    };

    (async () => {
      // 1. Identity — real round-trip.
      setRow(0, { state: 'active' });
      try {
        const res = await fetch('/v1/walmai/name', { cache: 'no-store' });
        const body = await res.json();
        setRow(0, {
          state: body.is_set ? 'done' : 'fail',
          detail: body.is_set ? `"${body.name}" server par saved` : 'name set nahi hua',
        });
      } catch {
        setRow(0, { state: 'fail', detail: 'server reachable nahi' });
      }

      // 2. Voice — synthesize a real sample and measure it.
      setRow(1, { state: 'active' });
      const t0 = performance.now();
      try {
        const res = await fetch('/v1/walmai/speak', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: 'Voice check.', name_it: false }),
        });
        const ms = Math.round(performance.now() - t0);
        if (res.ok) {
          const blob = await res.blob();
          setRow(1, { state: 'done', detail: `${ms}ms · ${(blob.size / 1024).toFixed(0)} KB audio` });
        } else {
          setRow(1, { state: 'fail', detail: `TTS ${res.status}` });
        }
      } catch {
        setRow(1, { state: 'fail', detail: 'TTS backend offline' });
      }

      // 3. Engine — real backend info.
      setRow(2, { state: 'active' });
      try {
        const res = await fetch('/v1/walmai/info', { cache: 'no-store' });
        const body = await res.json();
        setRow(2, {
          state: 'done',
          detail: `TTS: ${body.tts_backend} · STT: ${body.stt_backend} · v${body.version}`,
        });
      } catch {
        setRow(2, { state: 'fail', detail: 'engine info nahi mila' });
      }

      if (!cancelled) setInitOrb('idle');
    })();
    return () => {
      cancelled = true;
    };
  }, [step, retryCount]);

  const allInitDone = initRows.every((r) => r.state === 'done');
  const anyInitFail = initRows.some((r) => r.state === 'fail');

  // ------------------------------------------------------------- rendering
  return (
    <div className="wm-onb-shell wm-aurora">
      <div className="wm-onb-progress" role="progressbar" aria-valuemin={1} aria-valuemax={4} aria-valuenow={step + 1}>
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className={`wm-onb-seg ${i <= step ? 'wm-onb-seg-done' : ''}`} />
        ))}
      </div>

      {step === 0 && <WelcomeStep onNext={() => setStep(1)} />}

      {step === 1 && (
        <NameStep
          name={name}
          setName={setName}
          error={nameError}
          saving={savingName}
          onBack={() => setStep(0)}
          onContinue={async () => {
            if (await saveName()) setStep(2);
          }}
        />
      )}

      {step === 2 && (
        <PersonalizeStep
          voices={filteredVoices}
          voicesSource={voicesSource}
          voiceQuery={voiceQuery}
          setVoiceQuery={setVoiceQuery}
          voice={voice}
          setVoice={setVoice}
          locales={locales}
          language={language}
          setLanguage={setLanguage}
          speed={speed}
          setSpeed={setSpeed}
          theme={theme}
          setTheme={setTheme}
          testing={testing}
          testError={testError}
          engineState={engineState}
          onTest={testVoice}
          onBack={() => setStep(1)}
          onContinue={() => setStep(3)}
        />
      )}

      {step === 3 && (
        <InitStep
          orbState={initOrb}
          rows={initRows}
          allDone={allInitDone}
          anyFail={anyInitFail}
          onDone={onDone}
          onRetry={() => {
            setInitRows((rows) => rows.map((r) => ({ ...r, state: 'pending', detail: '' })));
            setInitOrb('connecting');
            setRetryCount((c) => c + 1);
          }}
        />
      )}
    </div>
  );
}

// ------------------------------------------------------------------- steps

function WelcomeStep({ onNext }: { onNext: () => void }) {
  return (
    <div className="wm-onb-step wm-anim-fade-up" key="welcome">
      <div style={{ position: 'relative' }}>
        <AIOrb size={200} state="idle" />
        <div className="wm-orb-rings" aria-hidden="true">
          <div className="wm-orb-ring" />
          <div className="wm-orb-ring wm-orb-ring-2" />
        </div>
      </div>
      <h1 className="wm-onb-title" style={{ fontSize: 'clamp(2rem, 6vw, 2.75rem)' }}>
        Walm<span style={{ color: 'var(--color-accent)' }}>AI</span>
      </h1>
      <p className="wm-onb-sub">
        Aapka personal AI — <strong style={{ color: 'var(--color-text)' }}>aapke device par</strong>,{' '}
        <strong style={{ color: 'var(--color-text)' }}>aapke naam se</strong>. Koi cloud dependency nahi, koi data
        leak nahi.
      </p>
      <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', justifyContent: 'center' }} className="wm-anim-fade-up wm-anim-delay-1">
        <FeaturePill icon={<ShieldCheck size={14} />} label="Local-first brain" />
        <FeaturePill icon={<Mic size={14} />} label="Real voice in/out" />
        <FeaturePill icon={<Sparkles size={14} />} label="Aapka naam, aapka AI" />
      </div>
      <div className="wm-onb-footer wm-anim-fade-up wm-anim-delay-2">
        <button className="wm-btn wm-btn-primary" onClick={onNext} style={{ minWidth: 200 }}>
          Shuru karein <ArrowRight size={16} />
        </button>
      </div>
    </div>
  );
}

function FeaturePill({ icon, label }: { icon: React.ReactNode; label: string }) {
  return (
    <span
      className="wm-chip"
      style={{ cursor: 'default', fontFamily: 'var(--font-body)', letterSpacing: 0 }}
    >
      <span style={{ color: 'var(--color-accent)' }}>{icon}</span> {label}
    </span>
  );
}

function NameStep({
  name,
  setName,
  error,
  saving,
  onBack,
  onContinue,
}: {
  name: string;
  setName: (v: string) => void;
  error: string;
  saving: boolean;
  onBack: () => void;
  onContinue: () => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  return (
    <div className="wm-onb-step wm-anim-fade-up" key="name">
      <AIOrb size={110} state={name.trim() ? 'listening' : 'idle'} />
      <h2 className="wm-onb-title">Apne AI ka naam kya rakhein?</h2>
      <p className="wm-onb-sub">
        Jo naam aap denge, wahi har jagah use hoga — chat, voice, greetings, tray. Badla ja sakta hai settings se.
      </p>
      <input
        ref={inputRef}
        className="wm-input wm-onb-name-input"
        placeholder="NAAM LIKHEIN…"
        value={name}
        maxLength={24}
        onChange={(e) => setName(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') onContinue();
        }}
        aria-label="AI ka naam"
      />
      <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', justifyContent: 'center' }}>
        {NAME_SUGGESTIONS.map((s) => (
          <button
            key={s}
            className={`wm-chip ${name.toUpperCase() === s ? 'wm-chip-active' : ''}`}
            onClick={() => setName(s)}
          >
            {s}
          </button>
        ))}
      </div>
      {name.trim() && (
        <div className="wm-card wm-anim-fade-in" style={{ padding: '0.875rem 1.25rem', maxWidth: 420, width: '100%' }}>
          <div className="hud-label" style={{ marginBottom: 4 }}>Live preview</div>
          <div style={{ color: 'var(--color-text)', fontSize: '0.9375rem' }}>
            Namaste! Main <strong style={{ color: 'var(--color-accent)' }}>{name.trim()}</strong> hoon. Bataiye kya madad
            karun?
          </div>
        </div>
      )}
      {error && (
        <div role="alert" style={{ color: 'var(--color-error)', fontSize: '0.8125rem', maxWidth: 420 }}>
          {error}
        </div>
      )}
      <div className="wm-onb-footer">
        <button className="wm-btn wm-btn-ghost" onClick={onBack} aria-label="Peeche">
          <ArrowLeft size={16} />
        </button>
        <button className="wm-btn wm-btn-primary" onClick={onContinue} disabled={saving || !name.trim()} style={{ flex: 1, maxWidth: 320 }}>
          {saving ? <Loader2 size={16} className="animate-spin" /> : 'Aage badhein'} <ArrowRight size={16} />
        </button>
      </div>
    </div>
  );
}

function PersonalizeStep(props: {
  voices: VoiceOption[];
  voicesSource: string;
  voiceQuery: string;
  setVoiceQuery: (v: string) => void;
  voice: string;
  setVoice: (v: string) => void;
  locales: string[];
  language: string;
  setLanguage: (v: string) => void;
  speed: number;
  setSpeed: (v: number) => void;
  theme: IdentityTheme;
  setTheme: (v: IdentityTheme) => void;
  testing: boolean;
  testError: string;
  engineState: string;
  onTest: () => void;
  onBack: () => void;
  onContinue: () => void;
}) {
  const {
    voices, voicesSource, voiceQuery, setVoiceQuery, voice, setVoice,
    locales, language, setLanguage, speed, setSpeed, theme, setTheme,
    testing, testError, engineState, onTest, onBack, onContinue,
  } = props;

  return (
    <div className="wm-onb-step wm-anim-fade-up" key="personalize" style={{ justifyContent: 'flex-start', paddingTop: '2rem' }}>
      <h2 className="wm-onb-title" style={{ fontSize: 'clamp(1.375rem, 4vw, 1.75rem)' }}>Apni awaaz chunein</h2>
      <p className="wm-onb-sub" style={{ marginBottom: 0 }}>
        Voice, language, speed aur theme — sab badal sakte hain. Test se sun kar confirm karein.
      </p>

      {/* Voice */}
      <section style={{ width: '100%', maxWidth: 460, textAlign: 'left' }}>
        <SectionLabel icon={<Volume2 size={13} />} text="Voice" hint={voicesSource === 'fallback' ? 'offline — limited list' : `${voices.length} voices`} />
        <input
          className="wm-input"
          placeholder="Voice search (e.g. hi-IN, aria)…"
          value={voiceQuery}
          onChange={(e) => setVoiceQuery(e.target.value)}
          style={{ fontSize: '0.875rem', padding: '0.5rem 0.875rem' }}
          aria-label="Voice search"
        />
        <div
          style={{
            marginTop: 8, maxHeight: 180, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 2,
            border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: 6,
            background: 'var(--color-bg-secondary)',
          }}
        >
          {voices.length === 0 && (
            <div style={{ padding: '0.75rem', color: 'var(--color-text-tertiary)', fontSize: '0.8125rem' }}>
              {voicesSource === 'loading' ? 'Voices load ho rahi hain…' : 'Koi voice nahi mili'}
            </div>
          )}
          {voices.map((v) => (
            <button
              key={v.id}
              className={`wm-voice-row ${voice === v.id ? 'wm-voice-row-active' : ''}`}
              onClick={() => setVoice(v.id)}
            >
              <span className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-accent)', minWidth: 52 }}>
                {v.locale}
              </span>
              <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{v.id}</span>
              <span className="hud-label" style={{ fontSize: '0.625rem' }}>{v.gender}</span>
            </button>
          ))}
        </div>
      </section>

      {/* Language + speed + theme */}
      <section style={{ width: '100%', maxWidth: 460, textAlign: 'left', display: 'flex', flexDirection: 'column', gap: '1rem' }}>
        <div>
          <SectionLabel icon={<Globe size={13} />} text="STT language" hint="speech recognition" />
          <div style={{ display: 'flex', gap: '0.375rem', flexWrap: 'wrap' }}>
            <button className={`wm-chip ${language === '' ? 'wm-chip-active' : ''}`} onClick={() => setLanguage('')}>
              Auto (detect)
            </button>
            {locales.slice(0, 10).map((loc) => (
              <button key={loc} className={`wm-chip ${language === loc ? 'wm-chip-active' : ''}`} onClick={() => setLanguage(loc)}>
                {loc}
              </button>
            ))}
          </div>
        </div>

        <div>
          <SectionLabel icon={<Gauge size={13} />} text="Speed" hint={`×${speed.toFixed(2)}`} />
          <input
            type="range"
            className="wm-slider"
            min={0.5}
            max={2}
            step={0.05}
            value={speed}
            onChange={(e) => setSpeed(Number(e.target.value))}
            aria-label="Speech speed"
          />
          <div style={{ display: 'flex', justifyContent: 'space-between' }} className="hud-label">
            <span>0.5×</span><span>1×</span><span>2×</span>
          </div>
        </div>

        <div>
          <SectionLabel icon={theme === 'dark' ? <Moon size={13} /> : <Sun size={13} />} text="Theme" />
          <div className="wm-seg-control" role="group" aria-label="Theme">
            <button className={`wm-seg-btn ${theme === 'dark' ? 'wm-seg-btn-active' : ''}`} onClick={() => setTheme('dark')}>
              <Moon size={13} style={{ verticalAlign: -2 }} /> Dark
            </button>
            <button className={`wm-seg-btn ${theme === 'light' ? 'wm-seg-btn-active' : ''}`} onClick={() => setTheme('light')}>
              <Sun size={13} style={{ verticalAlign: -2 }} /> Light
            </button>
          </div>
        </div>
      </section>

      {/* Test + nav */}
      <section style={{ width: '100%', maxWidth: 460, display: 'flex', flexDirection: 'column', gap: '0.625rem', alignItems: 'stretch' }}>
        {engineState === 'playing' && <AudioVisualizer source="out" bars={40} height={40} />}
        {testError && (
          <div role="alert" style={{ color: 'var(--color-error)', fontSize: '0.8125rem' }}>{testError}</div>
        )}
        <div className="wm-onb-footer" style={{ maxWidth: 460 }}>
          <button className="wm-btn wm-btn-ghost" onClick={onBack} aria-label="Peeche">
            <ArrowLeft size={16} />
          </button>
          <button className="wm-btn wm-btn-ghost" onClick={onTest} disabled={testing} style={{ flex: 1 }}>
            {testing ? <Loader2 size={15} className="animate-spin" /> : <Volume2 size={15} />}
            Awaaz test karein
          </button>
          <button className="wm-btn wm-btn-primary" onClick={onContinue} style={{ flex: 1 }}>
            Initialize <ArrowRight size={16} />
          </button>
        </div>
      </section>
    </div>
  );
}

function SectionLabel({ icon, text, hint }: { icon: React.ReactNode; text: string; hint?: string }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 6 }}>
      <span style={{ color: 'var(--color-accent)', display: 'flex' }}>{icon}</span>
      <span className="hud-label">{text}</span>
      {hint && <span className="hud-mono" style={{ fontSize: '0.625rem', color: 'var(--color-text-tertiary)' }}>{hint}</span>}
    </div>
  );
}

function InitStep({
  orbState,
  rows,
  allDone,
  anyFail,
  onDone,
  onRetry,
}: {
  orbState: OrbVisualState;
  rows: { label: string; detail: string; state: 'pending' | 'active' | 'done' | 'fail' }[];
  allDone: boolean;
  anyFail: boolean;
  onDone: () => void;
  onRetry: () => void;
}) {
  const identity = useIdentity();
  return (
    <div className="wm-onb-step wm-anim-fade-up" key="init">
      <div style={{ position: 'relative' }}>
        <AIOrb size={170} state={orbState} />
      </div>
      <h2 className="wm-onb-title" style={{ fontSize: 'clamp(1.25rem, 4vw, 1.625rem)' }}>
        {allDone ? 'Sab ready hai.' : 'Initialize ho raha hai…'}
      </h2>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, width: '100%', maxWidth: 420 }}>
        {rows.map((row, i) => (
          <div
            key={row.label}
            className={`wm-init-row ${row.state === 'done' ? 'wm-init-row-done' : ''} ${row.state === 'active' ? 'wm-init-row-active' : ''}`}
            style={{ animationDelay: `${i * 80}ms` }}
          >
            <span style={{ display: 'flex', color: row.state === 'done' ? 'var(--color-success)' : row.state === 'fail' ? 'var(--color-error)' : 'var(--color-accent)' }}>
              {row.state === 'done' ? <Check size={16} /> : row.state === 'fail' ? <Cpu size={16} /> : row.state === 'active' ? <Loader2 size={16} className="animate-spin" /> : <span style={{ width: 16, height: 16, borderRadius: '50%', border: '1px solid var(--color-border)', display: 'inline-block' }} />}
            </span>
            <span style={{ flex: 1, color: 'var(--color-text)', fontWeight: 500 }}>{row.label}</span>
            {row.detail && (
              <span className="hud-mono" style={{ fontSize: '0.6875rem', color: row.state === 'fail' ? 'var(--color-error)' : 'var(--color-text-tertiary)', textAlign: 'right' }}>
                {row.detail}
              </span>
            )}
          </div>
        ))}
      </div>
      {allDone ? (
        <button className="wm-btn wm-btn-primary wm-anim-fade-up" onClick={onDone} style={{ minWidth: 240, marginTop: 4 }}>
          <Sparkles size={16} /> {identity.name} shuru karein
        </button>
      ) : anyFail ? (
        <button className="wm-btn wm-btn-ghost" onClick={onRetry}>
          Dobara check karein
        </button>
      ) : (
        <div className="hud-label" style={{ animation: 'wm-fade-in 300ms ease both' }}>please wait…</div>
      )}
    </div>
  );
}

export default OnboardingFlow;