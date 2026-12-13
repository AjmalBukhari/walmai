/**
 * MobileNav — the dedicated mobile bottom navigation (master prompt §7).
 * Home / Chat / Voice / Activity / Settings — thumb-reachable, safe-area
 * aware, NOT a shrunk desktop rail. Hidden on >= md where the NavRail shows.
 */

import { useNavigate, useLocation } from 'react-router';
import { Home, MessageSquare, AudioLines, ScanEye, Globe, ScrollText, Settings } from 'lucide-react';

const ITEMS = [
  { path: '/', label: 'Home', icon: Home },
  { path: '/chat', label: 'Chat', icon: MessageSquare },
  { path: '/voice', label: 'Voice', icon: AudioLines },
  { path: '/vision', label: 'Vision', icon: ScanEye },
  { path: '/browser', label: 'Browser', icon: Globe },
  { path: '/activity', label: 'Activity', icon: ScrollText },
  { path: '/settings', label: 'Settings', icon: Settings },
];

export function MobileNav() {
  const navigate = useNavigate();
  const location = useLocation();

  const isActive = (path: string): boolean =>
    path === '/' ? location.pathname === '/' : location.pathname.startsWith(path);

  return (
    <nav
      className="md:hidden fixed bottom-0 left-0 right-0 z-40"
      style={{
        background: 'var(--color-sidebar)',
        backdropFilter: 'blur(20px)',
        WebkitBackdropFilter: 'blur(20px)',
        borderTop: '1px solid var(--color-border)',
        paddingBottom: 'env(safe-area-inset-bottom)',
      }}
      aria-label="Primary"
    >
      <div className="flex">
        {ITEMS.map((item) => {
          const active = isActive(item.path);
          const Icon = item.icon;
          return (
            <button
              key={item.label}
              onClick={() => navigate(item.path)}
              className="flex-1 flex flex-col items-center gap-1 py-2 cursor-pointer transition-colors relative"
              style={{
                background: 'transparent',
                border: 'none',
                color: active ? 'var(--color-accent)' : 'var(--color-text-tertiary)',
                WebkitTapHighlightColor: 'transparent',
              }}
              aria-current={active ? 'page' : undefined}
            >
              {active && (
                <span
                  aria-hidden="true"
                  className="absolute top-0 left-1/4 right-1/4 h-[2px] rounded-full"
                  style={{ background: 'var(--color-accent)', boxShadow: '0 0 8px var(--color-accent-glow)' }}
                />
              )}
              <Icon size={20} />
              <span style={{ fontSize: '0.625rem', fontWeight: active ? 600 : 400, fontFamily: 'var(--font-body)' }}>
                {item.label}
              </span>
            </button>
          );
        })}
      </div>
    </nav>
  );
}