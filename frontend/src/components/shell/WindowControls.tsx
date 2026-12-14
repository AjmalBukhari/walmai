/**
 * WindowControls — custom desktop window chrome (minimize / maximize / close).
 *
 * Only rendered inside the WalmAI pywebview desktop shell (frameless window).
 * Buttons are styled to the WalmAI HUD design language instead of the typical
 * Windows caption buttons: HUD-ghost hover, accent close hover, mono glyphs.
 * Renders nothing in browser / Android contexts.
 */

import { useEffect, useState } from 'react';
import { Minus, Square, X, Copy } from 'lucide-react';
import { whenPywebviewReady, type WindowControlsApi } from '../../lib/windowControls';

export function WindowControls({ floating = false }: { floating?: boolean }) {
  const [controls, setControls] = useState<WindowControlsApi | null>(null);
  const [maximized, setMaximized] = useState(false);

  // The native window state is the source of truth: ask the backend after
  // every maximize click, on mount, and whenever the window regains focus
  // (covers snap layouts, Win+arrow, taskbar restores).
  const syncMaximized = () => {
    void controls?.isMaximized().then(setMaximized).catch(() => undefined);
  };

  useEffect(() => {
    let alive = true;
    void whenPywebviewReady().then((c) => {
      if (alive) setControls(c);
    });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (!controls) return;
    syncMaximized();
    window.addEventListener('focus', syncMaximized);
    window.addEventListener('resize', syncMaximized);
    return () => {
      window.removeEventListener('focus', syncMaximized);
      window.removeEventListener('resize', syncMaximized);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [controls]);

  if (!controls) return null;

  const btn = (
    key: string,
    title: string,
    onClick: () => void,
    icon: React.ReactNode,
    danger?: boolean,
  ) => (
    <button
      key={key}
      onClick={(e) => {
        e.stopPropagation();
        e.preventDefault();
        onClick();
      }}
      onMouseDown={(e) => e.stopPropagation()}
      title={title}
      aria-label={title}
      className="flex items-center justify-center cursor-pointer transition-all"
      style={{
        width: floating ? 34 : 38,
        height: floating ? 34 : 30,
        borderRadius: floating ? 10 : 8,
        background: 'transparent',
        border: 'none',
        color: 'var(--color-text-tertiary)',
      }}
      onMouseEnter={(e) => {
        e.currentTarget.style.background = danger
          ? 'color-mix(in srgb, var(--color-error) 18%, transparent)'
          : 'var(--color-accent-subtle)';
        e.currentTarget.style.color = danger ? 'var(--color-error)' : 'var(--color-accent)';
      }}
      onMouseLeave={(e) => {
        e.currentTarget.style.background = 'transparent';
        e.currentTarget.style.color = 'var(--color-text-tertiary)';
      }}
    >
      {icon}
    </button>
  );

  return (
    <div
      className="flex items-center gap-0.5"
      style={{
        border: floating ? '1px solid var(--color-border)' : 'none',
        borderRadius: floating ? 12 : 0,
        background: floating ? 'color-mix(in srgb, var(--color-sidebar) 85%, transparent)' : 'transparent',
        backdropFilter: floating ? 'blur(12px)' : undefined,
        padding: floating ? 3 : 0,
      }}
    >
      {btn('min', 'Minimize', controls.minimize, <Minus size={floating ? 15 : 14} />)}
      {btn(
        'max',
        maximized ? 'Restore' : 'Maximize',
        () => {
          controls.maximize();
          // Re-read the real native state a beat later (ShowWindow is async
          // across the pywebview bridge).
          window.setTimeout(syncMaximized, 120);
        },
        maximized ? <Copy size={floating ? 13 : 12} /> : <Square size={floating ? 13 : 12} />,
      )}
      {btn('close', 'Close', controls.close, <X size={floating ? 16 : 14} />, true)}
    </div>
  );
}