// The conversation. Quiet chrome: user messages sit on a surface step, the
// AI's replies on the quieter surface. The status dot in the rail carries the
// state — nothing here glows or pulses.
import { useEffect, useRef, useState } from 'react';
import { api, type ChatMessage } from '../lib/api';
import { IconSend } from '../components/icons';

export type StatusSetter = (s: 'idle' | 'thinking' | 'error') => void;

export function ChatView({
  aiName,
  placeholder,
  onStatus,
}: {
  aiName: string;
  placeholder: string;
  onStatus: StatusSetter;
}) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const taRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end' });
  }, [messages, busy]);

  const send = async () => {
    const text = input.trim();
    if (!text || busy) return;
    setInput('');
    setBusy(true);
    onStatus('thinking');
    const next: ChatMessage[] = [...messages, { role: 'user', content: text }];
    setMessages(next);
    try {
      const reply = await api.chat(next.slice(-40));
      setMessages((m) => [...m, { role: 'assistant', content: reply }]);
      onStatus('idle');
    } catch {
      setMessages((m) => [
        ...m,
        { role: 'assistant', content: 'The request failed. Check the server (walmai status).' },
      ]);
      onStatus('error');
      setTimeout(() => onStatus('idle'), 2500);
    } finally {
      setBusy(false);
      taRef.current?.focus();
    }
  };

  return (
    <div className="view">
      <div className="thread">
        <div className="thread-inner">
          {messages.length === 0 && (
            <div className="empty">
              <p>
                Start the conversation with {aiName}. Everything stays on your
                devices.
              </p>
            </div>
          )}
          {messages.map((m, i) => (
            <div key={i} className={`msg ${m.role === 'user' ? 'user' : 'assistant'}`}>
              <span className="msg-role">
                {m.role === 'user' ? 'You' : aiName}
              </span>
              <div className="msg-body">{m.content}</div>
            </div>
          ))}
          {busy && (
            <div className="msg assistant">
              <span className="msg-role">{aiName}</span>
              <div className="msg-body" style={{ color: 'var(--text-3)' }}>
                …
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>
      </div>
      <div className="composer">
        <div className="composer-box">
          <textarea
            ref={taRef}
            className="composer-input"
            rows={1}
            value={input}
            placeholder={placeholder}
            onChange={(e) => {
              setInput(e.target.value);
              e.target.style.height = 'auto';
              e.target.style.height = `${Math.min(e.target.scrollHeight, 160)}px`;
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                send();
              }
            }}
          />
          <button
            className="btn btn-primary btn-icon"
            onClick={send}
            disabled={busy || !input.trim()}
            aria-label="Send"
          >
            <IconSend />
          </button>
        </div>
      </div>
    </div>
  );
}
