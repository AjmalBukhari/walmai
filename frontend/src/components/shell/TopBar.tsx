/**
 * TopBar — the desktop system bar (master prompt §6): brand (the user's AI
 * name), command trigger, real system status (health, orb state), approvals,
 * theme and — inside the frameless desktop shell — custom window controls.
 * On mobile it compacts to brand + status + bell (navigation lives in the
 * bottom nav).
 */

import { useNavigate } from 'react-router';
import { Moon, Sun, Monitor, Search, PanelLeftClose, PanelLeft } from 'lucide-react';
import { useAppStore } from '../../lib/store';
import { useIdentity } from '../../lib/identity';
import { useOrbState, type OrbState } from '../../lib/orbState';
import { ApprovalBell } from '../ApprovalBell';
import { WindowControls } from './WindowControls';
import { chromeMouseDown } from '../../lib/windowControls';

const ORB_LABEL: Record<OrbState, string> = {
  idle: 'Idle',
  listening: 'Listening',
  thinking: 'Thinking',
  speaking: 'Speaking',
  error: 'Error',
  connecting: 'Connecting',
  disconnected: 'Offline',
};

const ORB_COLOR: Record<OrbState, string> = {
  idle: 'var(--color-accent)',
  listening: 'var(--color-accent-highlight)',
  thinking: 'var(--color-accent-secondary)',
  speaking: 'var(--color-success)',
  error: 'var(--color-error)',
  connecting: 'var(--color-warning)',
  disconnected: 'var(--color-text-tertiary)',
};

export function TopBar({ apiReachable }: { apiReachable: boolean | null }) {
  const navigate = useNavigate();
  const sidebarOpen = useAppStore((s) => s.sidebarOpen);
  const toggleSidebar = useAppStore((s) => s.toggleSidebar);
  const selectedModel = useAppStore((s) => s.selectedModel);
  const serverInfo = useAppStore((s) => s.serverInfo);
  const settings = useAppStore((s) => s.settings);
  const updateSettings = useAppStore((s) => s.updateSettings);
  const setCommandPaletteOpen = useAppStore((s) => s.setCommandPaletteOpen);
  const identity = useIdentity();
  const orbState = useOrbState();

  const nextTheme = settings.theme === 'dark' ? 'light' : settings.theme === 'light' ? 'system' : 'dark';
  const ThemeIcon = settings.theme === 'light' ? Sun : settings.theme === 'dark' ? Moon : Monitor;

  // Inside the frameless desktop shell the header doubles as the title bar:
  // empty space drags the window; the outer 8px resize from any edge.
  const handleHeaderMouseDown = (e: React.MouseEvent) => {
    const target = e.target as HTMLElement;
    if (target.closest('button, input, select, a, kbd, textarea')) return;
    chromeMouseDown(e);
  };

  const isDefaultName = identity.name === 'WalmAI';

  return (
    <header
      className="flex items-center gap-2 px-3 h-12 shrink-0 relative z-40"
      style={{
        background: 'var(--color-sidebar)',
        backdropFilter: 'blur(20px)',
        WebkitBackdropFilter: 'blur(20px)',
        borderBottom: '1px solid var(--color-border)',
      }}
      onMouseDown={handleHeaderMouseDown}
    >
      {/* Rail toggle (desktop) */}
      <button
        onClick={toggleSidebar}
        className="hidden md:flex p-2 rounded-lg cursor-pointer transition-colors"
        style={{ color: 'var(--color-text-tertiary)' }}
        title={sidebarOpen ? 'Collapse nav' : 'Expand nav'}
        aria-label={sidebarOpen ? 'Collapse navigation' : 'Expand navigation'}
      >
        {sidebarOpen ? <PanelLeftClose size={17} /> : <PanelLeft size={17} />}
      </button>

      {/* Brand — the AI's name (WalmAI until the user picks one) */}
      <button
        onClick={() => navigate('/')}
        className="flex items-center gap-2 px-1.5 py-1 rounded-lg cursor-pointer transition-colors group"
        title={`Home — your AI: ${identity.name}`}
      >
        <span
          className="font-semibold tracking-tight"
          style={{ fontFamily: 'var(--font-display)', fontSize: '1.0625rem', color: 'var(--color-text)' }}
        >
          {isDefaultName ? (
            <>
              Walm<span style={{ color: 'var(--color-accent)' }}>AI</span>
            </>
          ) : (
            identity.name
          )}
        </span>
      </button>

      {/* Command trigger (center) */}
      <button
        onClick={() => setCommandPaletteOpen(true)}
        className="flex-1 flex items-center gap-2 mx-2 px-3 py-1.5 rounded-lg text-sm cursor-pointer transition-colors max-w-[420px]"
        style={{
          background: 'var(--color-bg-secondary)',
          border: '1px solid var(--color-border)',
          color: 'var(--color-text-tertiary)',
        }}
        title="Command palette (Ctrl+K)"
      >
        <Search size={14} style={{ color: 'var(--color-accent)' }} />
        <span className="flex-1 text-left truncate hidden sm:block">
          {selectedModel || serverInfo?.model || 'Ask anything…'}
        </span>
        <kbd
          className="hidden md:block text-[10px] px-1.5 py-0.5 rounded"
          style={{ background: 'var(--color-bg-tertiary)', color: 'var(--color-text-tertiary)', fontFamily: 'var(--font-hud)' }}
        >
          Ctrl+K
        </kbd>
      </button>

      <div className="flex items-center gap-1 ml-auto">
        {/* Orb state chip (real machine state) */}
        <span
          className="hidden lg:flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px]"
          style={{
            fontFamily: 'var(--font-hud)',
            border: '1px solid var(--color-border)',
            color: 'var(--color-text-secondary)',
            background: 'var(--color-bg-secondary)',
          }}
          title="Assistant state"
        >
          <span
            className="w-1.5 h-1.5 rounded-full"
            style={{
              background: ORB_COLOR[orbState],
              boxShadow: `0 0 6px ${ORB_COLOR[orbState]}`,
              animation: orbState === 'connecting' || orbState === 'error' ? 'wm-blink 1.2s ease-in-out infinite' : undefined,
            }}
          />
          {ORB_LABEL[orbState]}
        </span>

        {/* Health dot */}
        <span
          className="flex items-center px-1.5"
          title={apiReachable === null ? 'Checking backend…' : apiReachable ? 'Backend online' : 'Backend offline'}
        >
          <span
            className="w-2 h-2 rounded-full"
            style={{
              background:
                apiReachable === null ? 'var(--color-text-tertiary)' : apiReachable ? 'var(--color-success)' : 'var(--color-error)',
              boxShadow: apiReachable ? '0 0 8px var(--color-success)' : apiReachable === false ? '0 0 8px var(--color-error)' : 'none',
            }}
          />
        </span>

        <ApprovalBell />

        {/* Theme cycle */}
        <button
          onClick={() => updateSettings({ theme: nextTheme })}
          className="p-2 rounded-lg cursor-pointer transition-colors"
          style={{ color: 'var(--color-text-tertiary)' }}
          title={`Theme: ${settings.theme} → ${nextTheme}`}
          aria-label={`Theme: ${settings.theme}. Switch to ${nextTheme}`}
        >
          <ThemeIcon size={16} />
        </button>

        {/* Custom window controls (desktop shell only) */}
        <WindowControls />
      </div>
    </header>
  );
}