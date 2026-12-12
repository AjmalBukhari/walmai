// First-run: the AI has no name yet. One question, one field, one action.
// After this, the chosen name replaces every string in the interface.
import { useState } from 'react';
import { api } from '../lib/api';

const SUGGESTIONS = ['Jarvis', 'Friday', 'Ultron', 'WalmAI', 'Sam'];

export function NameSetup({ onDone }: { onDone: (name: string) => void }) {
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  const submit = async () => {
    const trimmed = name.trim();
    if (!trimmed) {
      setError('Enter a name first');
      return;
    }
    setSaving(true);
    setError('');
    try {
      await api.setName(trimmed);
      onDone(trimmed);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save the name');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="setup">
      <div className="setup-card">
        <div className="setup-kicker">
          <span className="status-dot" />
          <span>WalmAI · first run</span>
        </div>
        <h1 className="setup-title">What should your AI be called?</h1>
        <p className="setup-sub">
          The name you choose replaces WalmAI everywhere — the interface, the
          voice, the chat. It lives on your devices and answers to you.
        </p>
        <div className="setup-field">
          <label className="setup-label" htmlFor="ai-name">
            AI name
          </label>
          <input
            id="ai-name"
            className="setup-input"
            autoFocus
            value={name}
            maxLength={24}
            placeholder="Jarvis"
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && submit()}
          />
        </div>
        <div className="setup-chips">
          {SUGGESTIONS.map((s) => (
            <button key={s} className="chip" onClick={() => setName(s)}>
              {s}
            </button>
          ))}
        </div>
        {error && <p className="setup-error">{error}</p>}
        <button className="btn btn-primary" disabled={saving} onClick={submit}>
          {saving ? 'Saving…' : 'Start'}
        </button>
        <p className="setup-foot">
          Rename anytime with <code>walmai name</code>
        </p>
      </div>
    </div>
  );
}
