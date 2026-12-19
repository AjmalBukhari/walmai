/**
 * LivePanel — v0.17.0 "Live Mode" feed (tenmin-grade real-time voice).
 *
 * Polls the conversation status FAST (600ms) and renders the three things the
 * slow transcript panel can't show:
 *   1. Live captions — the user's utterance transcribed WHILE they speak
 *      (streaming STT partials), so the question is effectively answered the
 *      moment they stop.
 *   2. The whiteboard — cards published by the loop: vocabulary (practice),
 *      pronunciation feedback (practice) and "what the AI sees" (screen).
 *   3. Language-practice controls — start / stop a tutor session in any
 *      language, with level and topic.
 *
 * It is self-contained (its own polling + state) so it can be dropped anywhere;
 * HomePage mounts it in the left column.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { Activity, BookOpen, GraduationCap, Play, Square, Eye, Volume2 } from 'lucide-react';
import { toast } from 'sonner';
import {
  fetchConversationStatus,
  startPractice,
  stopPractice,
  getBase,
  type ConversationStatus,
  type LiveVisualCard,
} from '../lib/api';
import { useIdentity } from '../lib/identity';

const LEVELS = ['beginner', 'elementary', 'intermediate', 'advanced'] as const;

function cardIcon(kind: LiveVisualCard['kind']) {
  if (kind === 'vocab') return <BookOpen size={13} />;
  if (kind === 'feedback') return <Volume2 size={13} />;
  return <Eye size={13} />;
}

export function LivePanel() {
  const identity = useIdentity();
  const [conv, setConv] = useState<ConversationStatus | null>(null);
  const [open, setOpen] = useState(false);

  // Practice form state.
  const [language, setLanguage] = useState('');
  const [level, setLevel] = useState<string>('beginner');
  const [topic, setTopic] = useState('');
  const [practiceBusy, setPracticeBusy] = useState(false);

  // Fast live-feed polling (600ms). Only while something is worth watching.
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    const load = () => {
      fetchConversationStatus()
        .then((c) => {
          if (alive.current) setConv(c);
        })
        .catch(() => undefined);
    };
    load();
    const id = setInterval(load, 600);
    return () => {
      alive.current = false;
      clearInterval(id);
    };
  }, []);

  const running = conv?.running === true;
  const practice = conv?.practice ?? null;
  const partial = (conv?.partial ?? '').trim();
  const visual = conv?.visual ?? null;

  // Auto-reveal the panel when the feed becomes active.
  useEffect(() => {
    if (running || practice || visual) setOpen(true);
  }, [running, practice, visual]);

  const startPracticeSession = useCallback(async () => {
    const lang = language.trim();
    if (!lang) {
      toast.error('Pick a target language first');
      return;
    }
    setPracticeBusy(true);
    try {
      await startPractice({ language: lang, level, topic: topic.trim(), maxMinutes: 0 });
      toast.success(`Practice on — ${identity.name} is now your ${lang} tutor`);
      setTopic('');
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : String(e);
      toast.error(msg || 'Practice start failed');
    } finally {
      setPracticeBusy(false);
    }
  }, [language, level, topic, identity.name]);

  const stopPracticeSession = useCallback(async () => {
    setPracticeBusy(true);
    try {
      await stopPractice();
      toast.success('Practice ended');
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : String(e);
      toast.error(msg || 'Practice stop failed');
    } finally {
      setPracticeBusy(false);
    }
  }, []);

  const phase = conv?.phase ?? 'idle';
  const active = running || !!practice || !!visual;

  return (
    <div
      className="rounded-xl overflow-hidden shrink-0"
      style={{ border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)' }}
    >
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex items-center justify-between w-full px-3 py-2 cursor-pointer"
        style={{ borderBottom: open ? '1px solid var(--color-border-subtle)' : '1px solid transparent' }}
        title={open ? 'Hide live feed' : 'Show live feed'}
      >
        <span className="flex items-center gap-1.5">
          <Activity
            size={13}
            style={{ color: active ? 'var(--color-accent)' : 'var(--color-text-tertiary)' }}
            className={running ? 'animate-pulse' : undefined}
          />
          <span
            className="text-xs font-semibold tracking-wide uppercase"
            style={{ color: 'var(--color-text-secondary)' }}
          >
            Live
          </span>
          {practice && (
            <span
              className="text-[10px] px-1.5 py-0.5 rounded-full"
              style={{ background: 'color-mix(in srgb, var(--color-accent) 22%, transparent)', color: 'var(--color-accent)' }}
            >
              {practice.language}
            </span>
          )}
        </span>
        <span className="text-[10px]" style={{ color: 'var(--color-text-tertiary)' }}>
          {open ? (running ? phase : 'off') : 'show'}
        </span>
      </button>

      {open && (
        <div className="px-3 py-2 flex flex-col gap-2">
          {/* ---- live caption (streaming STT partial) ---- */}
          <div
            className="rounded-lg px-2.5 py-2 min-h-[44px] flex items-start"
            style={{ background: 'var(--color-bg)', border: '1px solid var(--color-border-subtle)' }}
          >
            {partial ? (
              <div className="text-xs break-words w-full">
                <span
                  className="text-[10px] uppercase tracking-wide block mb-0.5"
                  style={{ color: 'var(--color-text-tertiary)' }}
                >
                  you · live
                </span>
                <span style={{ color: 'var(--color-text)' }}>{partial}</span>
                <span
                  className="inline-block w-1.5 h-3.5 ml-0.5 align-middle animate-pulse"
                  style={{ background: 'var(--color-accent)' }}
                />
              </div>
            ) : (
              <div className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                {running
                  ? 'listening — speak, your words appear here as you talk'
                  : 'start the mic to see live captions'}
              </div>
            )}
          </div>

          {/* ---- whiteboard card ---- */}
          {visual && (
            <div
              className="rounded-lg px-2.5 py-2"
              style={{ background: 'var(--color-bg)', border: '1px solid var(--color-border)' }}
            >
              <div className="flex items-center gap-1.5 mb-1">
                <span style={{ color: 'var(--color-accent)' }}>{cardIcon(visual.kind)}</span>
                <span
                  className="text-[10px] uppercase tracking-wide"
                  style={{ color: 'var(--color-text-tertiary)' }}
                >
                  {visual.kind === 'screen' ? 'whiteboard · screen' : `whiteboard · ${visual.kind}`}
                </span>
              </div>
              {visual.kind === 'screen' && visual.url ? (
                <img
                  src={`${getBase()}${visual.url}?t=${visual.ts}`}
                  alt="What the AI sees"
                  className="w-full rounded-md"
                  style={{ border: '1px solid var(--color-border-subtle)', display: 'block' }}
                />
              ) : (
                <>
                  <div className="text-xs font-semibold" style={{ color: 'var(--color-text)' }}>
                    {visual.title}
                  </div>
                  {visual.body && (
                    <div className="text-xs mt-0.5" style={{ color: 'var(--color-text-secondary)' }}>
                      {visual.body}
                    </div>
                  )}
                </>
              )}
            </div>
          )}

          {/* ---- practice controls ---- */}
          {practice ? (
            <div
              className="rounded-lg px-2.5 py-2 flex items-center justify-between gap-2"
              style={{ background: 'color-mix(in srgb, var(--color-accent) 10%, transparent)', border: '1px solid var(--color-border)' }}
            >
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <GraduationCap size={13} style={{ color: 'var(--color-accent)' }} />
                  <span className="text-xs font-semibold truncate" style={{ color: 'var(--color-text)' }}>
                    {practice.language} · {practice.level}
                  </span>
                </div>
                {practice.topic && (
                  <div className="text-[11px] truncate" style={{ color: 'var(--color-text-secondary)' }}>
                    topic: {practice.topic}
                  </div>
                )}
              </div>
              <button
                onClick={() => void stopPracticeSession()}
                disabled={practiceBusy}
                className="shrink-0 flex items-center gap-1 text-xs px-2.5 py-1.5 rounded-lg cursor-pointer disabled:opacity-50"
                style={{ background: 'var(--color-error, #ef4444)', color: '#fff' }}
                title="End practice"
              >
                <Square size={11} /> End
              </button>
            </div>
          ) : (
            <div className="flex flex-col gap-1.5">
              <div className="flex items-center gap-1.5">
                <GraduationCap size={13} style={{ color: 'var(--color-text-tertiary)' }} />
                <span
                  className="text-[10px] uppercase tracking-wide"
                  style={{ color: 'var(--color-text-tertiary)' }}
                >
                  language practice
                </span>
              </div>
              <div className="flex gap-1.5">
                <input
                  value={language}
                  onChange={(e) => setLanguage(e.target.value)}
                  placeholder="language (e.g. Spanish)"
                  className="flex-1 min-w-0 text-xs px-2 py-1.5 rounded-lg outline-none"
                  style={{ background: 'var(--color-bg)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
                />
                <select
                  value={level}
                  onChange={(e) => setLevel(e.target.value)}
                  className="text-xs px-1.5 py-1.5 rounded-lg outline-none"
                  style={{ background: 'var(--color-bg)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
                  title="Level"
                >
                  {LEVELS.map((l) => (
                    <option key={l} value={l}>
                      {l}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex gap-1.5">
                <input
                  value={topic}
                  onChange={(e) => setTopic(e.target.value)}
                  placeholder="topic (optional)"
                  className="flex-1 min-w-0 text-xs px-2 py-1.5 rounded-lg outline-none"
                  style={{ background: 'var(--color-bg)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
                />
                <button
                  onClick={() => void startPracticeSession()}
                  disabled={practiceBusy || !language.trim()}
                  className="shrink-0 flex items-center gap-1 text-xs px-2.5 py-1.5 rounded-lg cursor-pointer disabled:opacity-40"
                  style={{ background: 'var(--color-accent)', color: '#fff' }}
                  title="Start practice"
                >
                  <Play size={11} /> Start
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
