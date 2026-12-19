/**
 * MobileOrbOverlay - floating mini orb overlay.
 * Visible on <md viewports for every route except home (home already owns the big orb).
 * Tap opens home. Drag moves it and position is remembered.
 */
import { useEffect, useRef, useState } from 'react';
import { useNavigate, useLocation } from 'react-router';
import { AIOrb } from '../orb/AIOrb';
import { useIdentity } from '../../lib/identity';

type Pos = { x: number; y: number };
const POS_KEY = 'walmai.mobile-orb-pos';
const ORB_SIZE = 72; // approx visual footprint

function clamp(pos: Pos): Pos {
  const maxX = Math.max(8, window.innerWidth - ORB_SIZE - 8);
  const maxY = Math.max(8, window.innerHeight - ORB_SIZE - 8);
  return {
    x: Math.min(maxX, Math.max(8, pos.x)),
    y: Math.min(maxY, Math.max(8, pos.y)),
  };
}

function defaultPos(): Pos {
  if (typeof window === 'undefined') return { x: 16, y: 120 };
  return clamp({
    x: window.innerWidth - ORB_SIZE - 14,
    y: window.innerHeight - ORB_SIZE - 96,
  });
}

function loadPos(): Pos {
  try {
    const raw = localStorage.getItem(POS_KEY);
    if (!raw) return defaultPos();
    const parsed = JSON.parse(raw) as Pos;
    if (typeof parsed?.x === 'number' && typeof parsed?.y === 'number') return clamp(parsed);
  } catch {}
  return defaultPos();
}

export function MobileOrbOverlay() {
  const navigate = useNavigate();
  const location = useLocation();
  const identity = useIdentity();
  const [pos, setPos] = useState<Pos>(() => loadPos());
  const dragRef = useRef<{ px: number; py: number; ox: number; oy: number; moved: boolean } | null>(null);
  const movedRef = useRef(false);

  useEffect(() => {
    const onResize = () => setPos((p) => clamp(p));
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  useEffect(() => {
    try { localStorage.setItem(POS_KEY, JSON.stringify(pos)); } catch {}
  }, [pos]);

  if (location.pathname === '/') return null; // home has the full orb screen

  const onPointerDown = (e: React.PointerEvent<HTMLButtonElement>) => {
    if (e.button !== 0) return;
    dragRef.current = { px: e.clientX, py: e.clientY, ox: pos.x, oy: pos.y, moved: false };
    movedRef.current = false;
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
  };

  const onPointerMove = (e: React.PointerEvent<HTMLButtonElement>) => {
    const d = dragRef.current;
    if (!d) return;
    const dx = e.clientX - d.px;
    const dy = e.clientY - d.py;
    if (!d.moved && Math.hypot(dx, dy) < 6) return;
    d.moved = true;
    movedRef.current = true;
    setPos(clamp({ x: d.ox + dx, y: d.oy + dy }));
  };

  const onPointerUp = (e: React.PointerEvent<HTMLButtonElement>) => {
    const d = dragRef.current;
    dragRef.current = null;
    (e.currentTarget as HTMLElement).releasePointerCapture?.(e.pointerId);
    if (d?.moved) {
      e.preventDefault();
      e.stopPropagation();
      // keep movedRef true briefly so click doesn't fire
      setTimeout(() => { movedRef.current = false; }, 0);
    }
  };

  const onClick = () => {
    if (movedRef.current) return;
    navigate('/');
  };

  return (
    <button
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      onClick={onClick}
      className="md:hidden fixed z-50 cursor-pointer flex flex-col items-center touch-none select-none"
      style={{
        left: pos.x,
        top: pos.y,
        border: 'none',
        background: 'transparent',
        padding: 0,
        WebkitTapHighlightColor: 'transparent',
      }}
      aria-label={`Open ${identity.name}`}
      title={identity.name}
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
