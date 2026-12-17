/**
 * AIOrb — the signature WalmAI presence (master prompt §4), v0.14.1 redesign.
 *
 * A pure-SVG "reactor core" orb — no WebGL, no canvas, no black backing:
 *  - Layered HUD architecture: tick ring, dashed orbit, twin tilted ellipse
 *    orbits, a scanning iris arc, two satellites, twinkling sparks and a
 *    white-hot breathing core with a radial gradient + soft glow.
 *  - Infinite loops (twinkle, dash march) are CSS @keyframes; continuous
 *    state-driven rotation runs in ONE requestAnimationFrame loop that only
 *    writes CSS custom properties (no React re-renders, no per-frame
 *    object allocation — motion-skill performance rules).
 *  - Audio-reactive levels come from the REAL Web Audio analysers
 *    (audioEngine) — never simulated values.
 *  - Transparent by construction: an SVG has no background, which is also
 *    why the floating mini overlay can never show a black box again.
 *  - prefers-reduced-motion → a static frame per state (no rAF, no loops).
 *
 * All 7 states (idle/listening/thinking/speaking/error/connecting/
 * disconnected) have distinct colour + motion signatures.
 */

import { useEffect, useId, useRef, useState } from 'react';
import { audioEngine } from '../../lib/audioEngine';
import { useOrbState } from '../../lib/orbState';

export type OrbVisualState =
  | 'idle'
  | 'listening'
  | 'thinking'
  | 'speaking'
  | 'error'
  | 'connecting'
  | 'disconnected';

interface StateStyle {
  a: string; // core colour
  b: string; // edge colour
  spin: number; // rad/s — drives every rotation speed below
  jitter: number; // 0..1 positional shake (error only)
  pulse: number; // breathing amplitude
  level: 'mic' | 'out' | 'none'; // which real audio level drives the orb
  opacity: number;
}

export const ORB_STATE_STYLE: Record<OrbVisualState, StateStyle> = {
  idle: { a: '#00d9ff', b: '#168bff', spin: 0.07, jitter: 0, pulse: 0.035, level: 'none', opacity: 0.95 },
  listening: { a: '#9ceeff', b: '#00d9ff', spin: 0.2, jitter: 0, pulse: 0.05, level: 'mic', opacity: 1 },
  thinking: { a: '#168bff', b: '#9ceeff', spin: 0.95, jitter: 0, pulse: 0.07, level: 'none', opacity: 1 },
  speaking: { a: '#00d9a0', b: '#00d9ff', spin: 0.24, jitter: 0, pulse: 0.05, level: 'out', opacity: 1 },
  error: { a: '#ff5368', b: '#ff8896', spin: 0.4, jitter: 1, pulse: 0.09, level: 'none', opacity: 1 },
  connecting: { a: '#ffb84d', b: '#00d9ff', spin: 0.1, jitter: 0, pulse: 0.11, level: 'none', opacity: 0.95 },
  disconnected: { a: '#5f7d90', b: '#3a4a56', spin: 0, jitter: 0, pulse: 0, level: 'none', opacity: 0.5 },
};

// ---------------------------------------------------------------- static geometry

const CENTER = 100;

/** 72 gauge ticks around the rim; every 6th is a longer, brighter major tick. */
const TICKS = Array.from({ length: 72 }, (_, i) => {
  const a = (i / 72) * Math.PI * 2 - Math.PI / 2;
  const major = i % 6 === 0;
  const r1 = major ? 79 : 83.5;
  const r2 = major ? 89.5 : 87.5;
  return {
    x1: CENTER + Math.cos(a) * r1,
    y1: CENTER + Math.sin(a) * r1,
    x2: CENTER + Math.cos(a) * r2,
    y2: CENTER + Math.sin(a) * r2,
    major,
  };
});

/** Eight twinkling sparks on a golden-angle spiral shell (stable positions). */
const SPARKLES = Array.from({ length: 8 }, (_, i) => {
  const a = i * 2.399963 - Math.PI / 2;
  const r = 58 + (i % 3) * 7;
  return {
    x: CENTER + Math.cos(a) * r,
    y: CENTER + Math.sin(a) * r,
    r: 1 + (i % 3) * 0.45,
    delay: (i * 0.42) % 2.8,
  };
});

function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(() => {
    try {
      return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    } catch {
      return false;
    }
  });
  useEffect(() => {
    try {
      const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
      const fn = () => setReduced(mq.matches);
      mq.addEventListener('change', fn);
      return () => mq.removeEventListener('change', fn);
    } catch {
      return undefined;
    }
  }, []);
  return reduced;
}

// --------------------------------------------------------------------- public

export interface AIOrbProps {
  /** Pixel size of the square orb (default 240). */
  size?: number;
  /** Force a state; omit to follow the global orb state machine. */
  state?: OrbVisualState;
  className?: string;
  style?: React.CSSProperties;
}

/** CSS-variable defaults so the first paint (and SSR/test markup) is sane. */
const INITIAL_VARS = {
  '--wa-rot-tick': '0deg',
  '--wa-rot-ring': '0deg',
  '--wa-rot-iris': '0deg',
  '--wa-rot-sat-a': '0deg',
  '--wa-rot-sat-b': '140deg',
  '--wa-core': '1',
  '--wa-level': '0',
  '--wa-jx': '0px',
  '--wa-jy': '0px',
} as React.CSSProperties;

const SPIN_ORIGIN: React.CSSProperties = {
  transformBox: 'view-box',
  transformOrigin: '100px 100px',
};

export function AIOrb({ size = 240, state, className, style }: AIOrbProps) {
  const machineState = useOrbState();
  const effective = state ?? machineState;
  const reducedMotion = usePrefersReducedMotion();
  const uid = useId().replace(/[^a-zA-Z0-9]/g, '');
  const svgRef = useRef<SVGSVGElement>(null);

  const st = ORB_STATE_STYLE[effective];
  const stateRef = useRef(effective);
  stateRef.current = effective;

  // ONE rAF loop: integrates the state's rotation speeds and the real audio
  // level, then writes CSS custom properties. Mutates refs only — no
  // allocations beyond the small property strings the DOM API needs.
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return undefined;

    if (reducedMotion) {
      // Static frame per state: no continuous animation at all.
      const set = INITIAL_VARS as Record<string, string>;
      for (const k of Object.keys(set)) svg.style.setProperty(k, set[k]);
      return undefined;
    }

    let raf = 0;
    let last = performance.now();
    let t = 0;
    let level = 0;
    const rot = { tick: 0, ring: 0, iris: 0, satA: 0, satB: 140 };

    const loop = (now: number) => {
      const dt = Math.min(0.1, (now - last) / 1000);
      last = now;
      t += dt;
      const s = ORB_STATE_STYLE[stateRef.current];

      const target =
        s.level === 'mic' ? audioEngine.level.mic : s.level === 'out' ? audioEngine.level.out : 0;
      level += (Math.min(1, target) - level) * (1 - Math.exp(-dt * 9));

      // Dead states (disconnected) hold still; everything else integrates.
      const alive = s.spin > 0 ? 1 : 0;
      rot.tick += s.spin * 170 * alive * dt;
      rot.ring -= s.spin * 240 * alive * dt;
      rot.iris += s.spin * 200 * alive * dt;
      rot.satA += (16 + s.spin * 80) * alive * dt;
      rot.satB -= (11 + s.spin * 62) * alive * dt;

      const core = 1 + s.pulse * Math.sin(t * 1.1) + level * 0.1;
      const jx = s.jitter * (Math.sin(t * 37.7) * 1.7 + Math.sin(t * 23.13) * 0.9);
      const jy = s.jitter * (Math.cos(t * 41.3) * 1.7 + Math.cos(t * 19.7) * 0.9);

      svg.style.setProperty('--wa-rot-tick', `${rot.tick % 360}deg`);
      svg.style.setProperty('--wa-rot-ring', `${rot.ring % 360}deg`);
      svg.style.setProperty('--wa-rot-iris', `${rot.iris % 360}deg`);
      svg.style.setProperty('--wa-rot-sat-a', `${rot.satA % 360}deg`);
      svg.style.setProperty('--wa-rot-sat-b', `${rot.satB % 360}deg`);
      svg.style.setProperty('--wa-core', core.toFixed(4));
      svg.style.setProperty('--wa-level', level.toFixed(3));
      svg.style.setProperty('--wa-jx', `${jx.toFixed(2)}px`);
      svg.style.setProperty('--wa-jy', `${jy.toFixed(2)}px`);
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [reducedMotion]);

  const gradCore = `wa-core-${uid}`;
  const gradAura = `wa-aura-${uid}`;
  const glow = `wa-glow-${uid}`;

  return (
    <div
      className={className}
      style={{
        width: size,
        height: size,
        position: 'relative',
        flexShrink: 0,
        opacity: st.opacity,
        transition: 'opacity 0.6s ease',
        ...style,
      }}
      data-orb-state={effective}
    >
      <svg
        ref={svgRef}
        viewBox="0 0 200 200"
        width="100%"
        height="100%"
        aria-hidden="true"
        style={{ display: 'block', overflow: 'visible', ...INITIAL_VARS }}
      >
        <defs>
          <radialGradient id={gradCore}>
            <stop offset="0%" stopColor="#ffffff" stopOpacity="0.95" style={{ transition: 'stop-color 0.7s' }} />
            <stop offset="30%" stopColor={st.a} stopOpacity="0.9" style={{ transition: 'stop-color 0.7s' }} />
            <stop offset="62%" stopColor={st.a} stopOpacity="0.42" style={{ transition: 'stop-color 0.7s' }} />
            <stop offset="100%" stopColor={st.b} stopOpacity="0" style={{ transition: 'stop-color 0.7s' }} />
          </radialGradient>
          <radialGradient id={gradAura}>
            <stop offset="0%" stopColor={st.a} stopOpacity="0.2" style={{ transition: 'stop-color 0.7s' }} />
            <stop offset="55%" stopColor={st.a} stopOpacity="0.07" style={{ transition: 'stop-color 0.7s' }} />
            <stop offset="100%" stopColor={st.b} stopOpacity="0" style={{ transition: 'stop-color 0.7s' }} />
          </radialGradient>
          <filter id={glow} x="-40%" y="-40%" width="180%" height="180%">
            <feGaussianBlur stdDeviation="2.6" result="blurred" />
            <feMerge>
              <feMergeNode in="blurred" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>

        {/* Jitter wrapper (error state shake) — translates the whole orb. */}
        <g style={{ transform: 'translate(var(--wa-jx), var(--wa-jy))' }}>
          {/* Soft aura behind everything. */}
          <circle cx={CENTER} cy={CENTER} r={96} fill={`url(#${gradAura})`} />

          {/* Gauge tick ring — slow rotation. */}
          <g style={{ ...SPIN_ORIGIN, transform: 'rotate(var(--wa-rot-tick))' }}>
            {TICKS.map((tk, i) => (
              <line
                key={i}
                x1={tk.x1}
                y1={tk.y1}
                x2={tk.x2}
                y2={tk.y2}
                stroke={tk.major ? st.a : st.b}
                strokeOpacity={tk.major ? 0.75 : 0.4}
                strokeWidth={tk.major ? 1.6 : 1}
                strokeLinecap="round"
                style={{ transition: 'stroke 0.7s' }}
              />
            ))}
          </g>

          {/* Dashed orbit ring — counter-rotation. */}
          <g style={{ ...SPIN_ORIGIN, transform: 'rotate(var(--wa-rot-ring))' }}>
            <circle
              cx={CENTER}
              cy={CENTER}
              r={74}
              fill="none"
              stroke={st.b}
              strokeOpacity={0.55}
              strokeWidth={1.2}
              strokeDasharray="1.6 8.6"
              strokeLinecap="round"
              style={{ transition: 'stroke 0.7s' }}
            />
          </g>

          {/* Twin tilted ellipse orbits — the atom silhouette (static). */}
          <ellipse
            cx={CENTER}
            cy={CENTER}
            rx={62}
            ry={21}
            fill="none"
            stroke={st.a}
            strokeOpacity={0.3}
            strokeWidth={1}
            transform="rotate(-22 100 100)"
            style={{ transition: 'stroke 0.7s' }}
          />
          <ellipse
            cx={CENTER}
            cy={CENTER}
            rx={62}
            ry={21}
            fill="none"
            stroke={st.b}
            strokeOpacity={0.25}
            strokeWidth={1}
            transform="rotate(22 100 100)"
            style={{ transition: 'stroke 0.7s' }}
          />

          {/* Audio ring — real mic/speaker level drives brightness + dash march. */}
          <circle
            className="waorb-dash"
            cx={CENTER}
            cy={CENTER}
            r={57}
            fill="none"
            stroke={st.a}
            strokeWidth={2}
            strokeDasharray="3 7"
            strokeLinecap="round"
            style={{
              transition: 'stroke 0.7s',
              opacity: 'calc(0.12 + var(--wa-level) * 0.75)',
            }}
          />

          {/* Scanning iris arc — the state's spin speed made visible. */}
          <g style={{ ...SPIN_ORIGIN, transform: 'rotate(var(--wa-rot-iris))' }}>
            <circle
              cx={CENTER}
              cy={CENTER}
              r={47}
              fill="none"
              stroke={st.a}
              strokeWidth={2.5}
              strokeDasharray="73 222"
              strokeLinecap="round"
              filter={`url(#${glow})`}
              style={{ transition: 'stroke 0.7s' }}
            />
          </g>

          {/* Breathing core: radial gradient + white-hot iris. */}
          <g style={{ ...SPIN_ORIGIN, transform: 'scale(var(--wa-core))' }}>
            <circle cx={CENTER} cy={CENTER} r={40} fill={`url(#${gradCore})`} filter={`url(#${glow})`} />
            <circle cx={CENTER} cy={CENTER} r={17} fill="#ffffff" fillOpacity={0.9} />
            <circle cx={CENTER} cy={CENTER} r={17} fill={st.a} fillOpacity={0.25} style={{ transition: 'fill 0.7s' }} />
          </g>

          {/* Two satellites on circular orbits, opposite directions. */}
          <g style={{ ...SPIN_ORIGIN, transform: 'rotate(var(--wa-rot-sat-a))' }}>
            <circle cx={CENTER} cy={16} r={2.6} fill={st.b} style={{ transition: 'fill 0.7s' }} />
          </g>
          <g style={{ ...SPIN_ORIGIN, transform: 'rotate(var(--wa-rot-sat-b))' }}>
            <circle cx={CENTER} cy={16} r={2} fill={st.a} fillOpacity={0.85} style={{ transition: 'fill 0.7s' }} />
          </g>

          {/* Twinkling sparks (CSS keyframes, staggered). */}
          {SPARKLES.map((sp, i) => (
            <circle
              key={i}
              className="waorb-tw"
              cx={sp.x}
              cy={sp.y}
              r={sp.r}
              fill="#ffffff"
              style={{ animationDelay: `${sp.delay}s` }}
            />
          ))}
        </g>
      </svg>
    </div>
  );
}

export default AIOrb;
