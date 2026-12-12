/**
 * AIOrb — the signature WalmAI presence (master prompt §4).
 *
 * A real animated orb, not a GIF:
 *  - Desktop/Android-WebGL: Three.js (R3F) particle shell + fresnel core + HUD
 *    rings. ~2.6k points, one draw call for the shell — cheap enough for
 *    mobile GPUs.
 *  - Fallback (no WebGL / prefers-reduced-motion): a 2D-canvas point cloud,
 *    or a static frame when the user asked for reduced motion.
 *
 * All 7 states (idle/listening/thinking/speaking/error/connecting/disconnected)
 * have distinct colour + motion signatures. Audio-reactive levels come from the
 * REAL Web Audio analysers (audioEngine) — never simulated values.
 */

import { useEffect, useMemo, useRef, useState } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import * as THREE from 'three';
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
  spin: number; // rad/s around Y
  jitter: number; // 0..1 positional noise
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

// ---------------------------------------------------------------- detection

function useWebGLAvailable(): boolean {
  const [ok] = useState(() => {
    try {
      const c = document.createElement('canvas');
      return !!(c.getContext('webgl2') || c.getContext('webgl'));
    } catch {
      return false;
    }
  });
  return ok;
}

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

/** Fibonacci sphere point cloud (even distribution, no poles clumping). */
function fibonacciSphere(count: number): Float32Array {
  const pts = new Float32Array(count * 3);
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < count; i++) {
    const y = 1 - (i / (count - 1)) * 2;
    const r = Math.sqrt(Math.max(0, 1 - y * y));
    const theta = golden * i;
    pts[i * 3] = Math.cos(theta) * r;
    pts[i * 3 + 1] = y;
    pts[i * 3 + 2] = Math.sin(theta) * r;
  }
  return pts;
}

// ------------------------------------------------------------------ 3D scene

const SHELL_VERT = /* glsl */ `
  uniform float uTime;
  uniform float uLevel;
  uniform float uJitter;
  uniform float uSize;
  uniform float uPulse;
  attribute float aRand;
  varying float vRand;
  varying float vGlow;
  void main() {
    vRand = aRand;
    float breathe = 1.0 + uPulse * sin(uTime * 1.1 + aRand * 6.28318);
    float wave = 0.5 + 0.5 * sin(aRand * 47.0 + uTime * 5.5 + position.y * 4.0);
    float jitter = uJitter * 0.22 * sin(aRand * 917.0 + uTime * 43.0);
    float r = breathe + uLevel * (0.16 + 0.34 * wave) + jitter;
    vec4 mvPosition = modelViewMatrix * vec4(position * r, 1.0);
    gl_PointSize = uSize * (0.5 + aRand) * (1.0 + uLevel * 1.4) * (2.8 / max(0.001, -mvPosition.z));
    vGlow = uLevel;
    gl_Position = projectionMatrix * mvPosition;
  }
`;

const SHELL_FRAG = /* glsl */ `
  uniform vec3 uColorA;
  uniform vec3 uColorB;
  uniform float uOpacity;
  varying float vRand;
  varying float vGlow;
  void main() {
    vec2 uv = gl_PointCoord - 0.5;
    float d = length(uv);
    if (d > 0.5) discard;
    float alpha = smoothstep(0.5, 0.08, d);
    vec3 col = mix(uColorA, uColorB, vRand * 0.85) + vGlow * 0.3;
    gl_FragColor = vec4(col, alpha * uOpacity * (0.35 + 0.65 * vRand));
  }
`;

const CORE_VERT = /* glsl */ `
  varying vec3 vNormal;
  varying vec3 vViewPos;
  void main() {
    vNormal = normalize(normalMatrix * normal);
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vViewPos = mv.xyz;
    gl_Position = projectionMatrix * mv;
  }
`;

const CORE_FRAG = /* glsl */ `
  uniform vec3 uColor;
  uniform float uLevel;
  uniform float uOpacity;
  varying vec3 vNormal;
  varying vec3 vViewPos;
  void main() {
    vec3 viewDir = normalize(-vViewPos);
    float fres = pow(1.0 - abs(dot(vNormal, viewDir)), 2.4);
    float glow = 0.3 + uLevel * 1.1;
    gl_FragColor = vec4(uColor * (fres * 1.7 + 0.06) * glow, (fres * 0.85 + 0.04) * uOpacity);
  }
`;

interface SceneProps {
  state: OrbVisualState;
  particleCount: number;
  pixelRatio: number;
}

function OrbScene({ state, particleCount, pixelRatio }: SceneProps) {
  const stateRef = useRef(state);
  stateRef.current = state;

  const groupRef = useRef<THREE.Group>(null);
  const ringARef = useRef<THREE.Mesh>(null);
  const ringBRef = useRef<THREE.Mesh>(null);

  // Damped animation values (mutated in useFrame — no React re-renders).
  const anim = useRef({
    time: 0,
    level: 0,
    spin: ORB_STATE_STYLE.idle.spin,
    jitter: 0,
    pulse: ORB_STATE_STYLE.idle.pulse,
    opacity: ORB_STATE_STYLE.idle.opacity,
    colorA: new THREE.Color(ORB_STATE_STYLE.idle.a),
    colorB: new THREE.Color(ORB_STATE_STYLE.idle.b),
    rotY: 0,
  });

  const positions = useMemo(() => fibonacciSphere(particleCount), [particleCount]);
  const randoms = useMemo(() => {
    const arr = new Float32Array(particleCount);
    for (let i = 0; i < particleCount; i++) arr[i] = Math.random();
    return arr;
  }, [particleCount]);

  const shellGeo = useMemo(() => {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geo.setAttribute('aRand', new THREE.BufferAttribute(randoms, 1));
    return geo;
  }, [positions, randoms]);

  const shellMat = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: SHELL_VERT,
        fragmentShader: SHELL_FRAG,
        uniforms: {
          uTime: { value: 0 },
          uLevel: { value: 0 },
          uJitter: { value: 0 },
          uSize: { value: 3.1 * pixelRatio },
          uPulse: { value: ORB_STATE_STYLE.idle.pulse },
          uColorA: { value: new THREE.Color(ORB_STATE_STYLE.idle.a) },
          uColorB: { value: new THREE.Color(ORB_STATE_STYLE.idle.b) },
          uOpacity: { value: ORB_STATE_STYLE.idle.opacity },
        },
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      }),
    [pixelRatio],
  );

  const coreMat = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: CORE_VERT,
        fragmentShader: CORE_FRAG,
        uniforms: {
          uColor: { value: new THREE.Color(ORB_STATE_STYLE.idle.a) },
          uLevel: { value: 0 },
          uOpacity: { value: 1 },
        },
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      }),
    [],
  );

  useEffect(() => {
    return () => {
      shellGeo.dispose();
      shellMat.dispose();
      coreMat.dispose();
    };
  }, [shellGeo, shellMat, coreMat]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.1);
    const a = anim.current;
    const style = ORB_STATE_STYLE[stateRef.current];
    a.time += dt;

    // Real audio level for this state (mic while listening, speakers while speaking).
    const targetLevel =
      style.level === 'mic'
        ? audioEngine.level.mic
        : style.level === 'out'
          ? audioEngine.level.out
          : 0;

    // Exponential damping — frame-rate independent smoothing.
    const kLevel = 1 - Math.exp(-dt * 9);
    const kSlow = 1 - Math.exp(-dt * 4.5);
    a.level += (Math.min(1, targetLevel) - a.level) * kLevel;
    a.spin += (style.spin - a.spin) * kSlow;
    a.jitter += (style.jitter - a.jitter) * kSlow;
    a.pulse += (style.pulse - a.pulse) * kSlow;
    a.opacity += (style.opacity - a.opacity) * kSlow;
    a.colorA.lerp(new THREE.Color(style.a), kSlow);
    a.colorB.lerp(new THREE.Color(style.b), kSlow);
    a.rotY += a.spin * dt;

    const u = shellMat.uniforms;
    u.uTime.value = a.time;
    u.uLevel.value = a.level;
    u.uJitter.value = a.jitter;
    u.uPulse.value = a.pulse;
    u.uOpacity.value = a.opacity;
    (u.uColorA.value as THREE.Color).copy(a.colorA);
    (u.uColorB.value as THREE.Color).copy(a.colorB);

    const cu = coreMat.uniforms;
    cu.uLevel.value = a.level;
    cu.uOpacity.value = a.opacity;
    (cu.uColor.value as THREE.Color).copy(a.colorA);

    if (groupRef.current) {
      groupRef.current.rotation.y = a.rotY;
      groupRef.current.rotation.x = Math.sin(a.time * 0.22) * 0.09;
    }
    if (ringARef.current) {
      ringARef.current.rotation.z += dt * (0.12 + a.spin * 0.35);
      const m = ringARef.current.material as THREE.MeshBasicMaterial;
      m.opacity = 0.16 + a.level * 0.5 + a.pulse;
      m.color.copy(a.colorB);
    }
    if (ringBRef.current) {
      ringBRef.current.rotation.z -= dt * (0.08 + a.spin * 0.22);
      const m = ringBRef.current.material as THREE.MeshBasicMaterial;
      m.opacity = 0.1 + a.level * 0.35 + a.pulse * 0.6;
      m.color.copy(a.colorA);
    }
  });

  return (
    <group ref={groupRef}>
      <points geometry={shellGeo} material={shellMat} frustumCulled={false} />
      <mesh material={coreMat}>
        <icosahedronGeometry args={[0.52, 4]} />
      </mesh>
      <mesh ref={ringARef} rotation={[Math.PI / 2.35, 0, 0]}>
        <torusGeometry args={[1.34, 0.0035, 6, 160]} />
        <meshBasicMaterial transparent opacity={0.2} blending={THREE.AdditiveBlending} depthWrite={false} />
      </mesh>
      <mesh ref={ringBRef} rotation={[Math.PI / 1.7, 0.4, 0]}>
        <torusGeometry args={[1.52, 0.0025, 6, 160]} />
        <meshBasicMaterial transparent opacity={0.12} blending={THREE.AdditiveBlending} depthWrite={false} />
      </mesh>
    </group>
  );
}

// ------------------------------------------------------------------ 2D fallback

function OrbCanvas2D({
  state,
  size,
  reducedMotion,
}: {
  state: OrbVisualState;
  size: number;
  reducedMotion: boolean;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const stateRef = useRef(state);
  stateRef.current = state;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    const ctx = canvas.getContext('2d');
    if (!ctx) return undefined;

    const dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = size * dpr;
    canvas.height = size * dpr;

    const count = size < 160 ? 420 : 760;
    const pts = fibonacciSphere(count);
    const rnds = new Float32Array(count);
    for (let i = 0; i < count; i++) rnds[i] = Math.random();

    let raf = 0;
    let time = 0;
    let level = 0;
    let rotY = 0;
    let last = performance.now();
    const colorA = new THREE.Color(ORB_STATE_STYLE.idle.a);
    const targetA = new THREE.Color();

    const draw = (now: number) => {
      const dt = Math.min(0.1, (now - last) / 1000);
      last = now;
      const style = ORB_STATE_STYLE[stateRef.current];
      time += dt;

      const targetLevel =
        style.level === 'mic'
          ? audioEngine.level.mic
          : style.level === 'out'
            ? audioEngine.level.out
            : 0;
      level += (Math.min(1, targetLevel) - level) * (1 - Math.exp(-dt * 9));
      rotY += style.spin * dt;
      targetA.set(style.a);
      colorA.lerp(targetA, 1 - Math.exp(-dt * 4.5));

      const w = canvas.width;
      const h = canvas.height;
      ctx.clearRect(0, 0, w, h);
      const cx = w / 2;
      const cy = h / 2;
      const baseR = Math.min(w, h) * 0.3;
      const breathe = 1 + style.pulse * Math.sin(time * 1.1);
      const rgb = `${Math.round(colorA.r * 255)},${Math.round(colorA.g * 255)},${Math.round(colorA.b * 255)}`;

      // Rings (HUD feel).
      ctx.save();
      ctx.translate(cx, cy);
      for (const [ringR, tilt, speed] of [
        [baseR * 1.42, 0.42, 0.12],
        [baseR * 1.62, -0.3, -0.08],
      ] as const) {
        ctx.save();
        ctx.rotate(tilt + rotY * speed);
        ctx.scale(1, 0.32);
        ctx.beginPath();
        ctx.arc(0, 0, ringR * breathe, 0, Math.PI * 2);
        ctx.strokeStyle = `rgba(${rgb},${0.14 + level * 0.4})`;
        ctx.lineWidth = 1.2 * dpr;
        ctx.stroke();
        ctx.restore();
      }
      ctx.restore();

      // Point cloud (perspective-projected sphere).
      const camZ = 3.1;
      const fov = (baseR * camZ) / (baseR * camZ); // ~1
      for (let i = 0; i < count; i++) {
        const x0 = pts[i * 3];
        const y0 = pts[i * 3 + 1];
        const z0 = pts[i * 3 + 2];
        // Rotate around Y.
        const cosR = Math.cos(rotY);
        const sinR = Math.sin(rotY);
        const xr = x0 * cosR + z0 * sinR;
        const zr = -x0 * sinR + z0 * cosR;
        const wave = 0.5 + 0.5 * Math.sin(rnds[i] * 47 + time * 5.5 + y0 * 4);
        const r = breathe + level * (0.16 + 0.34 * wave);
        const persp = camZ / (camZ - zr * r * 0.9);
        const px = cx + xr * r * baseR * persp * fov * 0.92;
        const py = cy + y0 * r * baseR * persp * fov * 0.92;
        const depth = (zr + 1) / 2; // 0 back .. 1 front
        const alpha = (0.12 + 0.55 * depth) * style.opacity * (0.5 + rnds[i] * 0.5);
        const radius = (0.7 + rnds[i] * 1.1) * dpr * (1 + level * 1.1) * persp * 0.8;
        ctx.beginPath();
        ctx.arc(px, py, Math.max(0.4, radius), 0, Math.PI * 2);
        ctx.fillStyle = `rgba(${rgb},${alpha.toFixed(3)})`;
        ctx.fill();
      }

      if (!reducedMotion) {
        raf = requestAnimationFrame(draw);
      }
    };

    if (reducedMotion) {
      // Static frame per state change; no continuous loop.
      draw(performance.now());
      const id = window.setInterval(() => draw(performance.now()), 1200);
      return () => window.clearInterval(id);
    }
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [size, reducedMotion]);

  return (
    <canvas
      ref={canvasRef}
      style={{ width: size, height: size, display: 'block' }}
      aria-hidden="true"
    />
  );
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

export function AIOrb({ size = 240, state, className, style }: AIOrbProps) {
  const machineState = useOrbState();
  const effective = state ?? machineState;
  const webgl = useWebGLAvailable();
  const reducedMotion = usePrefersReducedMotion();

  const particleCount = size < 160 ? 1400 : typeof window !== 'undefined' && window.innerWidth < 640 ? 1700 : 2600;
  const pixelRatio = Math.min(2, typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1);

  const useCanvas3D = webgl && !reducedMotion;

  return (
    <div
      className={className}
      style={{
        width: size,
        height: size,
        position: 'relative',
        flexShrink: 0,
        ...style,
      }}
      data-orb-state={effective}
    >
      {useCanvas3D ? (
        <Canvas
          dpr={[1, pixelRatio]}
          camera={{ position: [0, 0, 3.1], fov: 50 }}
          gl={{ antialias: false, alpha: true, powerPreference: 'high-performance' }}
          style={{ width: '100%', height: '100%' }}
        >
          <OrbScene state={effective} particleCount={particleCount} pixelRatio={pixelRatio} />
        </Canvas>
      ) : (
        <div style={{ width: '100%', height: '100%', display: 'grid', placeItems: 'center' }}>
          <OrbCanvas2D state={effective} size={size} reducedMotion={reducedMotion} />
        </div>
      )}
    </div>
  );
}

export default AIOrb;