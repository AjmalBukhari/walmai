/**
 * HomePage — the pure orb experience: just the AI orb and the mic.
 *
 * Master-prompt intent: the home route is the "voice first" screen — no top
 * bar, no nav rail, no quick-action grid (the shell hides all of it on "/").
 * Everything here is real: the orb reflects the live assistant state and is
 * audio-reactive; the mic records real speech and hands the transcript to the
 * chat pipeline. Clicking the orb opens the console (/chat).
 */

import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { Mic, MicOff, Loader2 } from 'lucide-react';
import { AIOrb } from '../components/orb/AIOrb';
import { AudioVisualizer } from '../components/audio/AudioVisualizer';
import { WindowControls } from '../components/shell/WindowControls';
import { useOrbState } from '../lib/orbState';
import { useSpeech } from '../hooks/useSpeech';
import { chromeMouseDown } from '../lib/windowControls';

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

const STATE_LABEL: Record<string, string> = {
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
  const orbState = useOrbState();
  const orbSize = useOrbSize();
  const speech = useSpeech();
  const [hint, setHint] = useState('');

  const handleMic = useCallback(async () => {
    if (speech.state === 'recording') {
      try {
        const text = await speech.stopRecording();
        if (text) {
          navigate('/chat', { state: { prompt: text } });
        }
      } catch {
        setHint(speech.error || 'Voice input failed');
      }
    } else {
      setHint('');
      await speech.startRecording();
    }
  }, [speech, navigate]);

  // Pressing the empty space around the orb drags the desktop window
  // (outer 8px of any edge resizes it instead).
  const handleBackgroundMouseDown = useCallback((e: React.MouseEvent) => {
    const target = e.target as HTMLElement;
    if (target.closest('button')) return;
    chromeMouseDown(e);
  }, []);

  const recording = speech.state === 'recording';
  const transcribing = speech.state === 'transcribing';

  return (
    <div
      className="flex-1 overflow-hidden wm-aurora relative"
      onMouseDown={handleBackgroundMouseDown}
    >
      {/* Custom window chrome (desktop shell only) */}
      <div className="absolute top-2 right-2 z-30">
        <WindowControls floating />
      </div>

      <div
        className="h-full flex flex-col items-center justify-center gap-7 px-4"
        style={{ minHeight: '100%' }}
      >
        {/* The orb — real state, real audio reactivity; click opens the console */}
        <button
          onClick={() => navigate('/chat')}
          className="relative cursor-pointer rounded-full transition-transform hover:scale-[1.03] active:scale-[0.99] focus-visible:outline-2 focus-visible:outline-offset-8 focus-visible:outline-[var(--color-accent)]"
          style={{ background: 'transparent', border: 'none', padding: 0, lineHeight: 0 }}
          title="Open the console"
          aria-label="Open the console"
        >
          <AIOrb size={orbSize} />
          {recording && (
            <span
              className="absolute left-1/2 -translate-x-1/2"
              style={{ bottom: -14, width: orbSize * 0.8 }}
            >
              <AudioVisualizer source="mic" bars={32} height={26} />
            </span>
          )}
        </button>

        {/* Mic on/off — the whole voice interface */}
        <div className="flex flex-col items-center gap-3">
          <button
            onClick={handleMic}
            disabled={transcribing}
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
              opacity: transcribing ? 0.6 : 1,
            }}
            title={recording ? 'Stop & send' : 'Speak'}
            aria-label={recording ? 'Stop recording and send' : 'Start voice input'}
          >
            {transcribing ? (
              <Loader2 size={24} className="animate-spin" />
            ) : recording ? (
              <MicOff size={24} />
            ) : (
              <Mic size={24} />
            )}
          </button>
          <div
            className="hud-mono text-center"
            style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}
          >
            {transcribing
              ? 'transcribing…'
              : recording
                ? 'listening — click to send'
                : hint || `${STATE_LABEL[orbState] ?? orbState} · click the orb for the console`}
          </div>
        </div>
      </div>
    </div>
  );
}