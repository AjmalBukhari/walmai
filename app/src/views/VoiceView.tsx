// Voice view — the orb is the moment. Record → transcript → reply → spoken
// aloud. State lives in the status dot and the orb colour; nothing loops for
// no reason.
import { useRef, useState } from 'react';
import { api, type ChatMessage } from '../lib/api';
import { OrbCanvas, type OrbState } from '../components/OrbCanvas';
import { IconStop, IconVoice } from '../components/icons';

interface Turn {
  who: 'user' | 'ai';
  text: string;
}

export function VoiceView({
  aiName,
  onOrbState,
}: {
  aiName: string;
  onOrbState: (s: OrbState) => void;
}) {
  const [recording, setRecording] = useState(false);
  const [busy, setBusy] = useState(false);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [micError, setMicError] = useState('');
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const historyRef = useRef<ChatMessage[]>([]);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const stopRecording = () => {
    recorderRef.current?.stop();
    setRecording(false);
  };

  const startRecording = async () => {
    setMicError('');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      recorderRef.current = rec;
      chunksRef.current = [];
      rec.ondataavailable = (e) => e.data.size && chunksRef.current.push(e.data);
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunksRef.current, { type: rec.mimeType || 'audio/webm' });
        if (blob.size > 0) handleAudio(blob);
      };
      rec.start();
      setRecording(true);
      onOrbState('listening');
    } catch {
      setMicError('Microphone permission denied');
      onOrbState('error');
      setTimeout(() => onOrbState('idle'), 2500);
    }
  };

  const handleAudio = async (blob: Blob) => {
    setBusy(true);
    onOrbState('thinking');
    try {
      const text = await api.transcribe(blob);
      if (!text.trim()) {
        onOrbState('idle');
        setBusy(false);
        return;
      }
      setTurns((t) => [...t, { who: 'user', text }]);
      historyRef.current.push({ role: 'user', content: text });
      const reply = await api.chat(historyRef.current.slice(-40));
      historyRef.current.push({ role: 'assistant', content: reply });
      setTurns((t) => [...t, { who: 'ai', text: reply }]);
      onOrbState('speaking');
      const url = await api.speak(reply);
      if (url) {
        const audio = new Audio(url);
        audioRef.current = audio;
        audio.onended = () => {
          URL.revokeObjectURL(url);
          onOrbState('idle');
          setBusy(false);
        };
        audio.onerror = () => {
          onOrbState('idle');
          setBusy(false);
        };
        await audio.play().catch(() => {
          onOrbState('idle');
          setBusy(false);
        });
      } else {
        onOrbState('idle');
        setBusy(false);
      }
    } catch {
      setMicError('Speech step failed — is the server running?');
      onOrbState('error');
      setTimeout(() => onOrbState('idle'), 2500);
      setBusy(false);
    }
  };

  const toggle = () => {
    if (busy) return;
    recording ? stopRecording() : startRecording();
  };

  return (
    <div className="view">
      <div className="voice">
        <OrbCanvas state={recording ? 'listening' : busy ? 'thinking' : 'idle'} size={192} />
        <div className="voice-name">{aiName}</div>
        <div className="voice-transcript">
          {turns.length === 0 && (
            <p className="t-empty">
              {recording ? 'Listening…' : 'Press the button and speak'}
            </p>
          )}
          {turns.map((t, i) => (
            <p key={i} className={t.who === 'user' ? 't-user' : undefined}>
              {t.who === 'user' ? 'You: ' : `${aiName}: `}
              {t.text}
            </p>
          ))}
        </div>
        <div className="voice-controls">
          <button
            className={`btn ${recording ? '' : 'btn-primary'}`}
            onClick={toggle}
            disabled={busy}
            style={recording ? { boxShadow: 'inset 0 0 0 1px var(--hairline-strong)', color: 'var(--bad)' } : undefined}
          >
            {recording ? <IconStop /> : <IconVoice />}
            {recording ? 'Stop' : busy ? '…' : 'Speak'}
          </button>
        </div>
        {micError && <p className="setup-error">{micError}</p>}
      </div>
    </div>
  );
}
