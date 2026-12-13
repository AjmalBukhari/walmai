/**
 * HomePage — the command center (master prompt §6): the AI orb, a premium
 * command input, quick actions and REAL system status. Everything here is
 * functional: the command input hands the prompt to the chat pipeline, the
 * mic records real speech (orb goes audio-reactive via audioEngine), the
 * status row shows live backend state.
 */

import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import {
  ArrowUp,
  Mic,
  MessagesSquare,
  AudioLines,
  Cpu,
  Database,
  ScrollText,
  PlusSquare,
  Loader2,
  Workflow,
  Users,
  Sparkles,
} from 'lucide-react';
import { AIOrb } from '../components/orb/AIOrb';
import { AudioVisualizer } from '../components/audio/AudioVisualizer';
import { useIdentity } from '../lib/identity';
import { useOrbState } from '../lib/orbState';
import { useSpeech } from '../hooks/useSpeech';
import { useAppStore } from '../lib/store';

function useOrbSize(): number {
  const [size, setSize] = useState(() =>
    typeof window !== 'undefined' && window.innerWidth < 640 ? 150 : 210,
  );
  useEffect(() => {
    const fn = () => setSize(window.innerWidth < 640 ? 150 : 210);
    window.addEventListener('resize', fn);
    return () => window.removeEventListener('resize', fn);
  }, []);
  return size;
}

const ORB_STATE_LABEL: Record<string, string> = {
  idle: 'idle',
  listening: 'listening',
  thinking: 'thinking',
  speaking: 'speaking',
  error: 'error',
  connecting: 'connecting',
  disconnected: 'offline',
};

export function HomePage() {
  const navigate = useNavigate();
  const identity = useIdentity();
  const orbState = useOrbState();
  const orbSize = useOrbSize();
  const [command, setCommand] = useState('');
  const speech = useSpeech();
  const serverInfo = useAppStore((s) => s.serverInfo);
  const selectedModel = useAppStore((s) => s.selectedModel);
  const modelLoading = useAppStore((s) => s.modelLoading);

  const submit = useCallback(() => {
    const text = command.trim();
    if (!text) return;
    setCommand('');
    navigate('/chat', { state: { prompt: text } });
  }, [command, navigate]);

  const handleMic = useCallback(async () => {
    if (speech.state === 'recording') {
      try {
        const text = await speech.stopRecording();
        if (text) setCommand((prev) => (prev ? `${prev} ${text}` : text));
      } catch {
        /* error surfaced via speech.error */
      }
    } else {
      await speech.startRecording();
    }
  }, [speech]);

  const quickActions = [
    { label: 'New conversation', icon: PlusSquare, onClick: () => navigate('/chat') },
    { label: 'Voice assistant', icon: AudioLines, onClick: () => navigate('/voice') },
    { label: 'Conversations', icon: MessagesSquare, onClick: () => navigate('/conversations') },
    { label: 'AI models', icon: Cpu, onClick: () => navigate('/models') },
    { label: 'Workflows', icon: Workflow, onClick: () => navigate('/workflows') },
    { label: 'Teams', icon: Users, onClick: () => navigate('/teams') },
    { label: 'Skills', icon: Sparkles, onClick: () => navigate('/skills') },
    { label: 'Knowledge', icon: Database, onClick: () => navigate('/knowledge') },
    { label: 'Activity', icon: ScrollText, onClick: () => navigate('/activity') },
  ];

  return (
    <div className="flex-1 overflow-y-auto wm-aurora">
      <div
        className="min-h-full flex flex-col items-center justify-center gap-6 px-4 py-10"
        style={{ maxWidth: 760, margin: '0 auto' }}
      >
        {/* The orb — real state, real audio reactivity */}
        <div style={{ position: 'relative' }}>
          <AIOrb size={orbSize} />
          {speech.state === 'recording' && (
            <div style={{ position: 'absolute', left: '50%', transform: 'translateX(-50%)', bottom: -8, width: orbSize * 0.8 }}>
              <AudioVisualizer source="mic" bars={32} height={28} />
            </div>
          )}
        </div>

        {/* Greeting */}
        <div className="text-center wm-anim-fade-up">
          <h1
            className="wm-onb-title"
            style={{ fontSize: 'clamp(1.375rem, 4vw, 1.875rem)' }}
          >
            Hello! I am <span style={{ color: 'var(--color-accent)' }}>{identity.name}</span>.
          </h1>
          <p className="wm-onb-sub" style={{ margin: '0.375rem auto 0' }}>
            How can I help you today?
          </p>
        </div>

        {/* Command input */}
        <div
          className="wm-card wm-panel-glow wm-anim-fade-up wm-anim-delay-1"
          style={{ width: '100%', padding: '0.75rem', display: 'flex', flexDirection: 'column', gap: '0.5rem' }}
        >
          <div className="flex items-end gap-2">
            <textarea
              value={command}
              onChange={(e) => setCommand(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  submit();
                }
              }}
              placeholder={`Ask ${identity.name} anything…`}
              rows={1}
              aria-label="Command"
              style={{
                flex: 1,
                resize: 'none',
                background: 'transparent',
                border: 'none',
                outline: 'none',
                color: 'var(--color-text)',
                fontSize: '1rem',
                fontFamily: 'var(--font-body)',
                lineHeight: 1.5,
                maxHeight: 160,
                padding: '0.5rem 0.25rem',
              }}
            />
            <button
              onClick={handleMic}
              disabled={speech.state === 'transcribing'}
              className="p-2.5 rounded-lg cursor-pointer transition-colors shrink-0"
              style={{
                background: speech.state === 'recording' ? 'var(--color-error)' : 'var(--color-bg-secondary)',
                color: speech.state === 'recording' ? '#fff' : 'var(--color-text-secondary)',
                border: '1px solid var(--color-border)',
                opacity: speech.state === 'transcribing' ? 0.5 : 1,
              }}
              title={speech.state === 'recording' ? 'Stop & transcribe' : 'Voice input'}
              aria-label={speech.state === 'recording' ? 'Stop recording' : 'Start voice input'}
            >
              {speech.state === 'transcribing' ? <Loader2 size={17} className="animate-spin" /> : <Mic size={17} />}
            </button>
            <button
              onClick={submit}
              disabled={!command.trim()}
              className="wm-btn wm-btn-primary p-2.5 shrink-0"
              style={{ borderRadius: 'var(--radius-lg)' }}
              title="Send (Enter)"
              aria-label="Send command"
            >
              <ArrowUp size={17} />
            </button>
          </div>
          {speech.error && (
            <div role="alert" style={{ color: 'var(--color-error)', fontSize: '0.75rem', paddingLeft: 4 }}>
              {speech.error}
            </div>
          )}
          <div className="flex items-center justify-between px-1" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
            <span className="hud-mono">Enter — send · Shift+Enter — new line</span>
            <span className="hud-mono hidden sm:block">Ctrl+K — command palette</span>
          </div>
        </div>

        {/* Quick actions */}
        <div
          className="wm-anim-fade-up wm-anim-delay-2"
          style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '0.5rem', width: '100%' }}
        >
          {quickActions.map((action) => (
            <button
              key={action.label}
              onClick={action.onClick}
              className="wm-card cursor-pointer transition-all flex items-center gap-2.5"
              style={{
                padding: '0.75rem 0.875rem',
                color: 'var(--color-text-secondary)',
                fontSize: '0.8125rem',
                fontWeight: 500,
                textAlign: 'left',
              }}
              onMouseEnter={(e) => {
                e.currentTarget.style.borderColor = 'var(--color-accent)';
                e.currentTarget.style.color = 'var(--color-text)';
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.borderColor = 'var(--color-border)';
                e.currentTarget.style.color = 'var(--color-text-secondary)';
              }}
            >
              <action.icon size={16} style={{ color: 'var(--color-accent)' }} />
              {action.label}
            </button>
          ))}
        </div>

        {/* Real system status */}
        <div
          className="wm-anim-fade-up wm-anim-delay-3 flex flex-wrap items-center justify-center gap-x-4 gap-y-1 hud-mono"
          style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}
        >
          <span>
            engine: <span style={{ color: 'var(--color-text-secondary)' }}>{serverInfo?.engine ?? '—'}</span>
          </span>
          <span>
            model:{' '}
            <span style={{ color: modelLoading ? 'var(--color-warning)' : 'var(--color-text-secondary)' }}>
              {modelLoading ? 'loading…' : selectedModel || serverInfo?.model || 'none'}
            </span>
          </span>
          <span>
            state: <span style={{ color: 'var(--color-text-secondary)' }}>{ORB_STATE_LABEL[orbState] ?? orbState}</span>
          </span>
        </div>
      </div>
    </div>
  );
}