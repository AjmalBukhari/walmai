import { useEffect, useState } from 'react';
import { Outlet, useNavigate } from 'react-router';
import { TopBar } from './shell/TopBar';
import { NavRail } from './shell/NavRail';
import { MobileNav } from './shell/MobileNav';
import { SystemPulse } from './SystemPulse';
import { checkHealth } from '../lib/api';

/**
 * Layout — the WalmAI command-center shell (master prompt §6/§7):
 * top system bar + collapsible left nav rail on desktop, bottom nav on
 * mobile. Pages render inside <Outlet />.
 */
export function Layout() {
  const [apiReachable, setApiReachable] = useState<boolean | null>(null);

  useEffect(() => {
    const check = () => checkHealth().then(setApiReachable);
    check();
    const interval = setInterval(check, 30000);
    const onFocus = () => check();
    window.addEventListener('focus', onFocus);
    return () => {
      clearInterval(interval);
      window.removeEventListener('focus', onFocus);
    };
  }, []);

  const navigate = useNavigate();

  return (
    <div className="flex flex-col h-full w-full overflow-hidden relative">
      <SystemPulse apiReachable={apiReachable} />

      {/* Health banner — real connectivity state, never simulated */}
      {apiReachable === false && (
        <div
          className="flex items-center gap-3 px-4 py-2 text-sm shrink-0"
          style={{
            background: 'color-mix(in srgb, var(--color-error) 8%, transparent)',
            borderBottom: '1px solid color-mix(in srgb, var(--color-error) 15%, transparent)',
            color: 'var(--color-text)',
          }}
        >
          <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: 'var(--color-error)' }} />
          <span>Cannot reach the assistant backend</span>
          <button
            onClick={() => navigate('/settings')}
            className="text-sm underline cursor-pointer ml-auto shrink-0"
            style={{ color: 'var(--color-accent)' }}
          >
            Change URL
          </button>
        </div>
      )}

      <TopBar apiReachable={apiReachable} />

      <div className="flex flex-1 min-h-0 relative">
        <NavRail />
        <main
          className="flex-1 flex flex-col min-w-0 h-full relative overflow-hidden"
          style={{ background: 'transparent' }}
        >
          <div className="flex-1 flex flex-col min-w-0 min-h-0 relative z-[2] pb-[calc(56px+env(safe-area-inset-bottom))] md:pb-0">
            <Outlet />
          </div>
        </main>
      </div>

      <MobileNav />
    </div>
  );
}