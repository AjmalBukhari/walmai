/**
 * MobileOrbOverlay — the mobile app's floating orb overlay: the on-screen
 * equivalent of the desktop's native orb widget. Visible on <md viewports for
 * every route except home (home already owns the big chrome-less orb), floats
 * above the bottom nav, and follows the *real* orb state machine (server
 * voice-loop state + microphone + playback — never simulated).
 *
 * Tap → opens the Voice page.
 */

import { useNavigate, useLocation } from 'react-router';
import { AIOrb } from '../orb/AIOrb';

export function MobileOrbOverlay() {
  const navigate = useNavigate();
  const location = useLocation();

  if (location.pathname === '/') return null; // home has the full orb screen

  return (
    <button
      onClick={() => navigate('/voice')}
      className="md:hidden fixed z-50 cursor-pointer"
      style={{
        right: 14,
        bottom: 'calc(64px + env(safe-area-inset-bottom))',
        width: 64,
        height: 64,
        borderRadius: '50%',
        border: 'none',
        background: 'transparent',
        padding: 0,
        WebkitTapHighlightColor: 'transparent',
      }}
      aria-label="Open the voice assistant"
      title="Voice"
    >
      <AIOrb size={64} />
    </button>
  );
}
