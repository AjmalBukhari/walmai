// The shell: quiet rail (wordmark, status dot, nav), one view at a time.
// First run shows the name setup; after that the chosen name is everywhere.
import { useCallback, useEffect, useState } from 'react';
import { api } from './lib/api';
import { getServerBase, isNative } from './lib/server';
import { NameSetup } from './views/NameSetup';
import { ConnectScreen } from './views/ConnectScreen';
import { ChatView } from './views/ChatView';
import { VoiceView } from './views/VoiceView';
import { SettingsView } from './views/SettingsView';
import { IconChat, IconSettings, IconVoice } from './components/icons';
import type { OrbState } from './components/OrbCanvas';

type View = 'chat' | 'voice' | 'settings';
type ChatStatus = 'idle' | 'thinking' | 'error';
type Phase = 'loading' | 'connect' | 'setup' | 'ready';

const STATUS_TEXT: Record<string, string> = {
  idle: 'Ready',
  listening: 'Listening',
  thinking: 'Thinking',
  speaking: 'Speaking',
  error: 'Error',
};

export default function App() {
  const [phase, setPhase] = useState<Phase>('loading');
  const [aiName, setAiName] = useState('WalmAI');
  const [view, setView] = useState<View>('chat');
  const [chatStatus, setChatStatus] = useState<ChatStatus>('idle');
  const [orbState, setOrbState] = useState<OrbState>('idle');

  // The status dot is the signature detail: one place, one meaning.
  const status: string =
    chatStatus === 'error' || orbState === 'error'
      ? 'error'
      : orbState !== 'idle'
        ? orbState
        : chatStatus;

  // Boot: native apps must first point at the PC; everyone else checks the
  // name state directly.
  const boot = useCallback(async () => {
    if (isNative() && !getServerBase()) {
      setPhase('connect');
      return;
    }
    try {
      const res = await api.getName();
      setAiName(res.name);
      document.title = res.is_set ? `${res.name} — WalmAI` : 'WalmAI';
      setPhase(res.is_set ? 'ready' : 'setup');
    } catch {
      setPhase('setup');
    }
  }, []);

  useEffect(() => {
    boot();
  }, [boot]);

  const onRenamed = useCallback((name: string) => {
    setAiName(name);
    document.title = `${name} — WalmAI`;
  }, []);

  const onSetupDone = useCallback(
    (name: string) => {
      setAiName(name);
      document.title = `${name} — WalmAI`;
      setPhase('ready');
    },
    [],
  );

  if (phase === 'loading') {
    return (
      <div className="setup">
        <div className="setup-kicker">
          <span className="status-dot" />
          <span>WalmAI</span>
        </div>
      </div>
    );
  }

  if (phase === 'connect') {
    return <ConnectScreen onConnected={boot} />;
  }

  if (phase === 'setup') {
    return <NameSetup onDone={onSetupDone} />;
  }

  const navItems: Array<{ id: View; label: string; icon: React.ReactNode }> = [
    { id: 'chat', label: 'Chat', icon: <IconChat /> },
    { id: 'voice', label: 'Voice', icon: <IconVoice /> },
    { id: 'settings', label: 'Settings', icon: <IconSettings /> },
  ];

  return (
    <div className="shell">
      <aside className="rail">
        <div className="rail-brand">
          <span className="wordmark">{aiName}</span>
        </div>
        <nav className="rail-nav">
          {navItems.map((item) => (
            <button
              key={item.id}
              className={`nav-row ${view === item.id ? 'active' : ''}`}
              onClick={() => setView(item.id)}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          ))}
        </nav>
        <div className="rail-foot">
          <div className="status">
            <span className={`status-dot ${status}`} />
            <span>{STATUS_TEXT[status] ?? status}</span>
          </div>
        </div>
      </aside>
      <main className="main">
        {view === 'chat' && (
          <ChatView aiName={aiName} placeholder={`Message ${aiName}`} onStatus={setChatStatus} />
        )}
        {view === 'voice' && <VoiceView aiName={aiName} onOrbState={setOrbState} />}
        {view === 'settings' && (
          <SettingsView aiName={aiName} onRenamed={onRenamed} />
        )}
      </main>
    </div>
  );
}
