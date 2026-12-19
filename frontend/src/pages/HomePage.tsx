/**
 * HomePage — the WalmAI command home: everything on one screen.
 *
 * Top strip: the AI's name, centred (stylised W.A.L.M.A.I until the user
 * renames it) + live date/time on the right. Left column: the vision mini
 * screen (click to expand over the orb; it glows while the AI speaks), the
 * transcript panel with a chat-box input (voice turns and typed messages in
 * one stream), and the system panel — each toggleable. Centre: the orb and
 * the mic (server-driven conversation mode). The floating overlay orb
 * (bottom-right, native) shows the same orb with the same name.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { Mic, MicOff, Loader2, Send, CameraOff, Maximize2, X } from 'lucide-react';
import { AIOrb } from '../components/orb/AIOrb';
import { LivePanel } from '../components/LivePanel';
import { WindowControls } from '../components/shell/WindowControls';
import { SystemPanel } from '../components/Chat/SystemPanel';
import { useOrbState } from '../lib/orbState';
import { useIdentity } from '../lib/identity';
import { useAppStore } from '../lib/store';
import {
  getBase,
  authHeaders,
  fetchConversationStatus,
  startConversation,
  stopConversation,
  fetchVoiceDevices,
  type ConversationStatus,
  type AudioDevices,
} from '../lib/api';
import { streamChat } from '../lib/sse';
import { toast } from 'sonner';

function useOrbSize(): number {
  const [size, setSize] = useState(() =>
    typeof window !== 'undefined' && window.innerWidth < 640 ? 170 : 240,
  );
  useEffect(() => {
    const fn = () => setSize(window.innerWidth < 640 ? 170 : 240);
    window.addEventListener('resize', fn);
    return () => window.removeEventListener('resize', fn);
  }, []);
  return size;
}

/** Live clock for the top strip (right side). */
function useClock(): string {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);
  return `${now.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })} · ${now.toLocaleTimeString()}`;
}

/** The name, stylised letter by letter: WalmAI → W.A.L.M.A.I (user's name replaces it). */
function dottedName(name: string): string {
  const clean = name.replace(/\s+/g, '');
  return clean.split('').join('.');
}

type Entry = { ts: number; role: 'user' | 'ai'; text: string; voice?: boolean };

export function HomePage() {
  const navigate = useNavigate();
  const orbState = useOrbState();
  const orbSize = useOrbSize();
  const identity = useIdentity();
  const clock = useClock();
  const selectedModel = useAppStore((s) => s.selectedModel);
  const systemPanelOpen = useAppStore((s) => s.systemPanelOpen);
  const toggleSystemPanel = useAppStore((s) => s.toggleSystemPanel);
  const [transcriptOpen, setTranscriptOpen] = useState(true);

  // ---- conversation mode (the voice assistant, merged into home) -------------
  const [conv, setConv] = useState<ConversationStatus | null>(null);
  const [convBusy, setConvBusy] = useState(false);
  const [devices, setDevices] = useState<AudioDevices | null>(null);

  useEffect(() => {
    let alive = true;
    const load = () => {
      fetchVoiceDevices().then((d) => { if (alive) setDevices(d); }).catch(() => undefined);
    };
    load();
    const id = setInterval(load, 5000);
    return () => { alive = false; clearInterval(id); };
  }, []);

  useEffect(() => {
    let alive = true;
    const load = () => {
      fetchConversationStatus().then((c) => { if (alive) setConv(c); }).catch(() => undefined);
    };
    load();
    const id = setInterval(load, 2500);
    return () => { alive = false; clearInterval(id); };
  }, []);

  const toggleConversation = useCallback(async () => {
    setConvBusy(true);
    try {
      if (conv?.running) {
        setConv(await stopConversation());
      } else {
        setConv(await startConversation(0));
        toast.success('Conversation mode on — speak; say “goodbye” to end');
      }
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : String(e);
      toast.error(msg || 'Conversation failed');
      fetchConversationStatus().then(setConv).catch(() => undefined);
    } finally {
      setConvBusy(false);
    }
  }, [conv?.running]);

  // ---- transcript: voice turns + typed chat in one stream -------------------
  const [chatLog, setChatLog] = useState<Entry[]>([]);
  const [draft, setDraft] = useState('');
  const [sending, setSending] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);

  const entries = useMemo(() => {
    const recent = conv?.recent ?? [];
    const voiceEntries: Entry[] = [];
    for (const t of recent) {
      voiceEntries.push({ ts: t.ts, role: 'user', text: t.user, voice: true });
      if (t.reply) voiceEntries.push({ ts: t.ts + 0.5, role: 'ai', text: t.reply, voice: true });
    }
    return [...voiceEntries, ...chatLog].sort((a, b) => a.ts - b.ts);
  }, [conv, chatLog]);

  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [entries.length]);

  const sendChat = useCallback(async () => {
    const text = draft.trim();
    if (!text || sending) return;
    if (!selectedModel) {
      toast.error('Pick a model first (Ctrl+K → Models)');
      return;
    }
    setDraft('');
    setSending(true);
    const ts = Date.now() / 1000;
    setChatLog((log) => [...log, { ts, role: 'user', text }]);
    setChatLog((log) => [...log, { ts: ts + 0.01, role: 'ai', text: '' }]);
    try {
      const history = [...chatLog, { ts, role: 'user' as const, text }].map((m) => ({
        role: m.role === 'user' ? 'user' : 'assistant',
        content: m.text,
      }));
      let reply = '';
      for await (const ev of streamChat({ model: selectedModel, messages: [...history, { role: 'user', content: text }], stream: true })) {
        const data = ev.data as string;
        try {
          const parsed = JSON.parse(data);
          const delta = parsed?.choices?.[0]?.delta?.content ?? parsed?.choices?.[0]?.message?.content ?? '';
          if (delta) reply += delta;
        } catch {
          /* keep-alive / non-JSON chunk */
        }
        if (reply) {
          setChatLog((log) => {
            const next = [...log];
            next[next.length - 1] = { ts: ts + 0.01, role: 'ai', text: reply };
            return next;
          });
        }
      }
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : String(e);
      setChatLog((log) => {
        const next = [...log];
        next[next.length - 1] = { ts: ts + 0.01, role: 'ai', text: `⚠ ${msg}` };
        return next;
      });
    } finally {
      setSending(false);
    }
  }, [draft, sending, selectedModel, chatLog]);

  // ---- vision mini screen --------------------------------------------------
  const base = getBase();
  const [visionRunning, setVisionRunning] = useState(false);
  const [visionError, setVisionError] = useState('');
  const [visionExpanded, setVisionExpanded] = useState(false);
  const [visionStarting, setVisionStarting] = useState(false);

  useEffect(() => {
    let alive = true;
    const load = () => {
      fetch(`${base}/v1/walmai/vision/status`, { headers: authHeaders() })
        .then((r) => (r.ok ? r.json() : null))
        .then((j) => { if (alive && j) setVisionRunning(Boolean(j.running)); })
        .catch(() => undefined);
    };
    load();
    const id = setInterval(load, 3000);
    return () => { alive = false; clearInterval(id); };
  }, [base]);

  const startVision = useCallback(async () => {
    setVisionStarting(true);
    setVisionError('');
    try {
      const r = await fetch(`${base}/v1/walmai/vision/start`, {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ camera: 0 }),
      });
      if (!r.ok) {
        const body = await r.json().catch(() => ({}));
        throw new Error(body.error || `HTTP ${r.status}`);
      }
      setVisionRunning(true);
    } catch (e: unknown) {
      setVisionError(e instanceof Error ? e.message : String(e));
    } finally {
      setVisionStarting(false);
    }
  }, [base]);

  const speaking = orbState === 'speaking';
  const recording = conv?.running === true;

  // Esc closes the expanded vision overlay.
  useEffect(() => {
    if (!visionExpanded) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setVisionExpanded(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [visionExpanded]);

  const visionScreen = visionRunning ? (
    <img
      src={`${base}/v1/walmai/vision/stream.mjpg`}
      alt="Camera"
      className="w-full h-full object-cover"
      style={{ display: 'block' }}
    />
  ) : null;

  return (
    <div className="flex-1 overflow-hidden wm-aurora relative flex flex-col min-h-0">
      {/* ---- top strip: name centred, date/time right, window controls ---- */}
      <div
        className="relative flex items-center h-12 shrink-0 px-3"
        style={{ borderBottom: '1px solid var(--color-border-subtle)' }}
      >
        <div className="flex-1" />
        <div
          className="absolute left-1/2 -translate-x-1/2 font-semibold tracking-[0.18em] select-none"
          style={{ fontFamily: 'var(--font-display)', fontSize: '1.0625rem', color: 'var(--color-text)' }}
          title={`Your AI: ${identity.name} (rename in Settings)`}
        >
          {dottedName(identity.name)}
        </div>
        <div
          className="hud-mono text-xs pr-32 select-none"
          style={{ color: 'var(--color-text-tertiary)' }}
        >
          {clock}
        </div>
        <div className="absolute top-2 right-2 z-30">
          <WindowControls floating />
        </div>
      </div>

      <div className="flex flex-1 min-h-0">
        {/* ---- left column: vision / transcript / system ---- */}
        <aside
          className="hidden md:flex flex-col w-[300px] shrink-0 min-h-0 gap-2 p-2"
          style={{ borderRight: '1px solid var(--color-border-subtle)' }}
        >
          {/* Vision mini screen */}
          <div
            className="relative rounded-xl overflow-hidden shrink-0 cursor-pointer group"
            style={{ height: 168, background: 'var(--color-bg-secondary)', border: `1px solid ${speaking ? 'var(--color-accent)' : 'var(--color-border)'}`, boxShadow: speaking ? '0 0 18px color-mix(in srgb, var(--color-accent) 55%, transparent)' : 'none', transition: 'box-shadow 200ms' }}
            onClick={() => visionRunning && setVisionExpanded(true)}
            title={visionRunning ? 'Expand camera' : 'Camera off'}
          >
            {visionScreen}
            {!visionRunning && (
              <div className="absolute inset-0 flex flex-col items-center justify-center gap-2">
                <CameraOff size={20} style={{ color: 'var(--color-text-tertiary)' }} />
                <div className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                  {visionError ? visionError.slice(0, 60) : 'Camera off'}
                </div>
                <button
                  onClick={(e) => { e.stopPropagation(); void startVision(); }}
                  disabled={visionStarting}
                  className="text-xs px-2.5 py-1 rounded-lg cursor-pointer disabled:opacity-50"
                  style={{ background: 'var(--color-accent)', color: '#fff' }}
                >
                  {visionStarting ? 'Starting…' : 'Start camera'}
                </button>
              </div>
            )}
            {visionRunning && (
              <span className="absolute top-1.5 right-1.5 opacity-0 group-hover:opacity-100 transition-opacity">
                <Maximize2 size={14} style={{ color: '#fff' }} />
              </span>
            )}
          </div>

          {/* Live feed: live captions + whiteboard + practice controls (v0.17.0) */}
          <LivePanel />

          {/* Transcript panel (show/hide) with chat input */}
          <div
            className={`flex flex-col rounded-xl overflow-hidden ${transcriptOpen ? 'flex-1 min-h-0' : 'shrink-0'}`}
            style={{ border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)' }}
          >
            <button
              onClick={() => setTranscriptOpen((o) => !o)}
              className="flex items-center justify-between px-3 py-2 shrink-0 cursor-pointer"
              style={{ borderBottom: transcriptOpen ? '1px solid var(--color-border-subtle)' : '1px solid transparent', background: 'transparent' }}
              title={transcriptOpen ? 'Hide transcript' : 'Show transcript'}
            >
              <span className="text-xs font-semibold tracking-wide uppercase" style={{ color: 'var(--color-text-secondary)' }}>
                Transcript
              </span>
              <span className="text-[10px]" style={{ color: 'var(--color-text-tertiary)' }}>
                {transcriptOpen ? `${entries.length} · ${recording ? 'listening' : 'voice off'} · hide` : 'show'}
              </span>
            </button>
            {transcriptOpen && (
            <>
            <div ref={listRef} className="flex-1 min-h-0 overflow-y-auto px-3 py-2 flex flex-col gap-1.5">
              {entries.length === 0 && (
                <div className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                  Speak with the mic or type below — everything lands here.
                </div>
              )}
              {entries.map((m, i) => (
                <div key={i} className="text-xs break-words">
                  <span className="font-semibold" style={{ color: m.role === 'user' ? 'var(--color-text-secondary)' : 'var(--color-accent)' }}>
                    {m.role === 'user' ? 'You' : identity.name}
                    {m.voice ? ' ·voice' : ''}:
                  </span>{' '}
                  <span style={{ color: 'var(--color-text)' }}>{m.text || '…'}</span>
                </div>
              ))}
              {sending && (
                <div className="text-xs flex items-center gap-1" style={{ color: 'var(--color-text-tertiary)' }}>
                  <Loader2 size={10} className="animate-spin" /> generating…
                </div>
              )}
            </div>
            {/* chat-box input */}
            <div className="shrink-0 flex items-center gap-1.5 px-2 py-2" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
              <input
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void sendChat(); } }}
                placeholder={selectedModel ? `Message ${identity.name}…` : 'Pick a model first (Ctrl+K)'}
                className="flex-1 min-w-0 text-xs px-2.5 py-1.5 rounded-lg outline-none"
                style={{ background: 'var(--color-bg)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
              />
              <button
                onClick={() => void sendChat()}
                disabled={sending || !draft.trim()}
                className="p-1.5 rounded-lg cursor-pointer disabled:opacity-40"
                style={{ background: 'var(--color-accent)', color: '#fff' }}
                title="Send"
                aria-label="Send message"
              >
                <Send size={13} />
              </button>
            </div>
            </>
            )}
          </div>

          {/* System panel (show/hide) */}
          <div className="shrink-0 flex items-center justify-between px-1">
            <span className="text-[10px] uppercase tracking-wide" style={{ color: 'var(--color-text-tertiary)' }}>System</span>
            <button
              onClick={toggleSystemPanel}
              className="text-[10px] px-2 py-0.5 rounded cursor-pointer"
              style={{ border: '1px solid var(--color-border)', color: 'var(--color-text-secondary)' }}
            >
              {systemPanelOpen ? 'Hide' : 'Show'}
            </button>
          </div>
          {systemPanelOpen && (
            <div className="shrink-0 rounded-xl overflow-hidden" style={{ height: 220, border: '1px solid var(--color-border)', overflowY: 'auto' }}>
              <SystemPanel />
            </div>
          )}
        </aside>

        {/* ---- centre: orb + mic ---- */}
        <main className="flex-1 flex flex-col items-center justify-center gap-7 px-4 min-h-0 relative">
          <button
            onClick={() => navigate('/chat')}
            className="relative cursor-pointer rounded-full transition-transform hover:scale-[1.03] active:scale-[0.99] focus-visible:outline-2 focus-visible:outline-offset-8 focus-visible:outline-[var(--color-accent)]"
            style={{ background: 'transparent', border: 'none', padding: 0, lineHeight: 0 }}
            title="Open the console"
            aria-label="Open the console"
          >
            <AIOrb size={orbSize} />
          </button>

          <div className="flex flex-col items-center gap-3">
            <button
              onClick={() => void toggleConversation()}
              disabled={convBusy}
              className="flex items-center justify-center cursor-pointer transition-all"
              style={{
                width: 64,
                height: 64,
                borderRadius: '50%',
                background: recording
                  ? 'color-mix(in srgb, var(--color-error) 85%, transparent)'
                  : 'var(--color-bg-secondary)',
                border: `1px solid ${recording ? 'var(--color-error)' : 'var(--color-border)'}`,
                color: recording ? '#fff' : 'var(--color-text-secondary)',
                boxShadow: recording ? '0 0 24px color-mix(in srgb, var(--color-error) 45%, transparent)' : 'none',
                opacity: convBusy ? 0.6 : 1,
              }}
              title={recording ? 'Stop conversation' : 'Start conversation mode'}
              aria-label={recording ? 'Stop conversation mode' : 'Start conversation mode'}
            >
              {convBusy ? (
                <Loader2 size={24} className="animate-spin" />
              ) : recording ? (
                <MicOff size={24} />
              ) : (
                <Mic size={24} />
              )}
            </button>
            <div
              className="hud-mono text-center max-w-md"
              style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}
            >
              {recording
                ? `conversation · ${conv?.turns ?? 0} turn${(conv?.turns ?? 0) === 1 ? '' : 's'} — say “goodbye” to end`
                : conv?.stopped_reason
                  ? `stopped: ${conv.stopped_reason}${conv.error ? ` · ${conv.error}` : ''}`
                  : `${orbState} · click the orb for the console`}
            </div>
            {devices && !devices.has_input && (
              <div
                className="hud-mono text-center max-w-md"
                style={{ fontSize: '0.6875rem', color: 'var(--color-error, #ef4444)' }}
                title="Connect a microphone to enable voice input"
              >
                no microphone detected — voice input unavailable (speech output works)
              </div>
            )}
          </div>
        </main>
      </div>

      {/* ---- expanded vision overlay (click outside / Esc to close) ---- */}
      {visionExpanded && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-6"
          style={{ background: 'color-mix(in srgb, #000 72%, transparent)' }}
          onClick={() => setVisionExpanded(false)}
        >
          <div
            className={`relative rounded-2xl overflow-hidden${speaking ? ' wm-vision-glow' : ''}`}
            style={{ width: 'min(860px, 92vw)', height: 'min(560px, 80vh)', border: '1px solid var(--color-border)' }}
            onClick={(e) => e.stopPropagation()}
          >
            {visionScreen}
            <button
              onClick={() => setVisionExpanded(false)}
              className="absolute top-2 right-2 p-1.5 rounded-lg cursor-pointer"
              style={{ background: 'color-mix(in srgb, #000 55%, transparent)', color: '#fff' }}
              title="Close (Esc)"
              aria-label="Close expanded camera"
            >
              <X size={16} />
            </button>
            {speaking && (
              <div className="absolute left-3 bottom-3 text-[10px] hud-mono px-2 py-1 rounded" style={{ background: 'color-mix(in srgb, #000 60%, transparent)', color: 'var(--color-accent)' }}>
                {identity.name} is speaking…
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}