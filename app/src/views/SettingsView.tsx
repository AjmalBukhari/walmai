// Settings — quiet panels on surface steps. Rename the AI, check the server,
// hear the voice, credit the sources.
import { useEffect, useState } from 'react';
import { api } from '../lib/api';

export function SettingsView({
  aiName,
  onRenamed,
}: {
  aiName: string;
  onRenamed: (name: string) => void;
}) {
  const [newName, setNewName] = useState('');
  const [info, setInfo] = useState<Record<string, unknown> | null>(null);
  const [msg, setMsg] = useState('');

  useEffect(() => {
    api.getInfo().then(setInfo).catch(() => setInfo(null));
  }, [aiName]);

  const rename = async () => {
    const trimmed = newName.trim();
    if (!trimmed) return;
    try {
      await api.setName(trimmed);
      setNewName('');
      setMsg('');
      onRenamed(trimmed);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : 'Rename failed');
    }
  };

  const testVoice = async () => {
    setMsg('');
    const url = await api.speak(`Hello, I am ${aiName}. This is my voice.`, true);
    if (url) {
      new Audio(url).play().catch(() => setMsg('Audio playback blocked'));
      setTimeout(() => URL.revokeObjectURL(url), 15000);
    } else {
      setMsg('Voice unavailable — check the server');
    }
  };

  return (
    <div className="view">
      <div className="settings">
        <div className="settings-inner">
          <div className="panel">
            <h2 className="panel-title">AI name</h2>
            <div className="panel-row">
              <span className="panel-row-label">Current name</span>
              <span className="panel-row-value">{aiName}</span>
            </div>
            <div className="panel-row">
              <input
                className="setup-input"
                style={{ flex: 1, height: 36 }}
                placeholder="New name"
                value={newName}
                maxLength={24}
                onChange={(e) => setNewName(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && rename()}
              />
              <button className="btn btn-primary" onClick={rename} disabled={!newName.trim()}>
                Rename
              </button>
            </div>
            {msg && <p className="setup-error">{msg}</p>}
          </div>

          <div className="panel">
            <h2 className="panel-title">Voice</h2>
            <div className="panel-row">
              <span className="panel-row-label">Hear {aiName}</span>
              <button className="btn btn-quiet" onClick={testVoice}>
                Play greeting
              </button>
            </div>
          </div>

          <div className="panel">
            <h2 className="panel-title">Server</h2>
            {info ? (
              <>
                <div className="panel-row">
                  <span className="panel-row-label">Version</span>
                  <span className="panel-row-value num">{String(info.version ?? '')}</span>
                </div>
                <div className="panel-row">
                  <span className="panel-row-label">Wake word</span>
                  <span className="panel-row-value">
                    {info.wake_word ? 'ready' : 'not installed'}
                  </span>
                </div>
                <div className="panel-row">
                  <span className="panel-row-label">TTS voice</span>
                  <span className="panel-row-value num">{String(info.tts_voice ?? '')}</span>
                </div>
              </>
            ) : (
              <div className="panel-row">
                <span className="panel-row-label" style={{ color: 'var(--bad)' }}>
                  Server unreachable
                </span>
              </div>
            )}
          </div>

          <div className="panel">
            <h2 className="panel-title">About</h2>
            <p className="setup-sub">
              WalmAI combines OpenJarvis (brain) and OpenUltron (voice layer),
              running fully local on your devices. Interface design follows the
              unslop skill by Damir Sokolovsky (CC BY 4.0).
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
