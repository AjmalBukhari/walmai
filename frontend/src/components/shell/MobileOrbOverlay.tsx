/**
 * MobileOrbOverlay — the mobile app's floating orb overlay: the on-screen
 * equivalent of the desktop's native orb widget. Visible on <md viewports for
 * every route except home (home already owns the big chrome-less orb), floats
 * above the bottom nav, and follows the *real* orb state machine (server
 * voice-loop state + microphone + playback — never simulated).
 *
 * Tap → opens home (the voice assistant lives there now). The AI's name sits
 * under the orb, exactly like the desktop widget.
 */

import { useNavigate, useLocation } from 'react-router';
import { AIOrb } from '../orb/AIOrb';
import { useIdentity } from '../../lib/identity';

export function MobileOrbOverlay() {
  const navigate = useNavigate();
  const location = useLocation();
  const identity = useIdentity();

  if (location.pathname === '/') return null; // home has the full orb screen

  return (
    <button
      onClick={() => navigate('/')}
      className="md:hidden fixed z-50 cursor-pointer flex flex-col items-center"
      style={{
        right: 14,
        bottom: 'calc(64px + env(safe-area-inset-bottom))',
        border: 'none',
        background: 'transparent',
        padding: 0,
        WebkitTapHighlightColor: 'transparent',
      }}
      aria-label="Open WalmAI"
      title="WalmAI"
    >
      <AIOrb size={64} />
      <span
        className="hud-mono"
        style={{
          fontSize: 10,
          fontWeight: 700,
          color: 'var(--color-accent, #7dd3fc)',
          textShadow: '0 1px 3px rgba(0,0,0,0.9)',
          marginTop: 2,
        }}
      >
        {identity.name}
      </span>
    </button>
  );
}
