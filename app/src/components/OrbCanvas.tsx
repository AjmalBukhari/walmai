// The orb — Ultron's mind, ported: a churning web of nodes wired to nearest
// neighbours, synapses firing along the strands, a white-hot core. On the
// desktop it is the tkinter widget (walmai/orb_widget.py); here, the same idea
// in canvas for the voice view. This is the one rich moment of the interface;
// everything around it stays quiet.
import { useEffect, useRef } from 'react';

export type OrbState = 'idle' | 'listening' | 'thinking' | 'speaking' | 'error';

const STATE_RGB: Record<OrbState, [number, number, number]> = {
  idle: [224, 118, 58], // ember, dimmed by the renderer
  listening: [147, 168, 126], // muted good green
  thinking: [235, 154, 104], // accent-text
  speaking: [255, 120, 70], // warm ember
  error: [207, 106, 94], // muted bad
};

const ACTIVE: OrbState[] = ['listening', 'thinking', 'speaking'];

function mulberry32(seed: number) {
  let a = seed;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

interface Mesh {
  pts: Float32Array; // (n,3)
  edges: Uint32Array; // pairs
  seed: Float32Array;
  sparks: Array<[number, number]>;
}

function buildMesh(shell = 180, inner = 60, links = 3): Mesh {
  const rng = mulberry32(7);
  const pts: number[] = [];
  // fibonacci sphere shell
  for (let i = 0; i < shell; i++) {
    const y = 1 - (i / (shell - 1)) * 2;
    const ring = Math.sqrt(Math.max(0, 1 - y * y));
    const a = Math.PI * (3 - Math.sqrt(5)) * i;
    const r = 0.72 + rng() * 0.32;
    pts.push(Math.cos(a) * ring * r, y * r, Math.sin(a) * ring * r);
  }
  // inner cloud
  for (let i = 0; i < inner; i++) {
    let x = rng() * 2 - 1, y = rng() * 2 - 1, z = rng() * 2 - 1;
    const n = Math.hypot(x, y, z) || 1;
    const r = 0.08 + Math.pow(rng(), 0.7) * 0.6;
    pts.push((x / n) * r, (y / n) * r, (z / n) * r);
  }
  const n = pts.length / 3;
  const P = Array.from({ length: n }, (_, i) => [pts[i * 3], pts[i * 3 + 1], pts[i * 3 + 2]]);
  // nearest neighbours per node
  const edges = new Set<number>();
  for (let i = 0; i < n; i++) {
    const d = P.map((p, j) =>
      j === i ? 9 : (p[0] - P[i][0]) ** 2 + (p[1] - P[i][1]) ** 2 + (p[2] - P[i][2]) ** 2,
    );
    const near = d
      .map((v, j) => [v, j] as const)
      .sort((a, b) => a[0] - b[0])
      .slice(0, links);
    for (const [, j] of near) edges.add(Math.min(i, j) * 100000 + Math.max(i, j));
  }
  const edgeArr: number[] = [];
  for (const key of edges) {
    edgeArr.push(Math.floor(key / 100000), key % 100000);
  }
  const seed = new Float32Array(n);
  for (let i = 0; i < n; i++) seed[i] = rng() * Math.PI * 2;
  const sparks: Array<[number, number]> = [];
  const edgeCount = edgeArr.length / 2;
  for (let i = 0; i < 40; i++) sparks.push([Math.floor(rng() * edgeCount), rng()]);
  return {
    pts: new Float32Array(pts),
    edges: new Uint32Array(edgeArr),
    seed,
    sparks,
  };
}

let MESH: Mesh | null = null;

export function OrbCanvas({ state, size = 192 }: { state: OrbState; size?: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const stateRef = useRef(state);
  stateRef.current = state;

  useEffect(() => {
    if (!MESH) MESH = buildMesh();
    const canvas = ref.current;
    if (!canvas) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    const ctx = canvas.getContext('2d')!;
    ctx.scale(dpr, dpr);

    const { pts, edges, seed, sparks } = MESH;
    const n = pts.length / 3;
    const X = new Float32Array(n), Y = new Float32Array(n), Z = new Float32Array(n);
    const active = () => ACTIVE.includes(stateRef.current);
    let raf = 0;
    let t0 = performance.now();

    const frame = (now: number) => {
      const el = (now - t0) / 1000;
      const th = (el * 0.5) % (Math.PI * 2); // one full turn per ~12.6s
      const act = active();
      const [colR, colG, colB] = STATE_RGB[stateRef.current];
      const c = size / 2;
      const R = size * 0.3 * (1 + 0.1 * Math.sin(th) + (act ? 0.06 : 0));
      const churn = act ? 1.35 : 1;

      for (let i = 0; i < n; i++) {
        const px = pts[i * 3], py = pts[i * 3 + 1], pz = pts[i * 3 + 2];
        const k =
          1 +
          0.2 * Math.sin(px * 5.2 + th) * Math.cos(py * 4.1 - th) +
          0.13 * Math.sin(pz * 6.3 + py * 2 + 2 * th) +
          (act ? 0.08 * Math.sin(4 * th + seed[i] * 3) : 0) * churn;
        const sw = th + 0.7 * Math.sin(th + py * 2.4);
        const x0 = px * k, y0 = py * k, z0 = pz * k;
        const x1 = x0 * Math.cos(sw) + z0 * Math.sin(sw);
        const z1 = -x0 * Math.sin(sw) + z0 * Math.cos(sw);
        const y2 = y0 * Math.cos(0.35) - z1 * Math.sin(0.35);
        const z2 = y0 * Math.sin(0.35) + z1 * Math.cos(0.35);
        const p = 3.2 / (3.2 - z2);
        X[i] = c + x1 * R * p;
        Y[i] = c + y2 * R * p;
        Z[i] = z2;
      }

      ctx.clearRect(0, 0, size, size);
      // strands: far dim, near bright+warm
      const order = Array.from({ length: edges.length / 2 }, (_, i) => i).sort(
        (a, i) => Z[edges[a * 2]] + Z[edges[a * 2 + 1]] - (Z[edges[i * 2]] + Z[edges[i * 2 + 1]]),
      );
      ctx.lineWidth = 1;
      for (const e of order) {
        const a = edges[e * 2], b = edges[e * 2 + 1];
        const depth = (Z[a] + Z[b]) / 4 + 0.5;
        const shade = 0.18 + 0.72 * depth;
        ctx.strokeStyle = `rgba(${Math.round(colR * shade + 255 * 0.1 * depth ** 3)},${Math.round(
          colG * shade + 200 * 0.1 * depth ** 3,
        )},${Math.round(colB * shade + 170 * 0.1 * depth ** 3)},${0.25 + 0.6 * depth})`;
        ctx.beginPath();
        ctx.moveTo(X[a], Y[a]);
        ctx.lineTo(X[b], Y[b]);
        ctx.stroke();
      }
      // synapses running along strands
      const count = act ? 40 : 14;
      ctx.lineWidth = 2;
      for (let s = 0; s < count; s++) {
        const [e, off] = sparks[s];
        const a = edges[e * 2], b = edges[e * 2 + 1];
        const u = (off + el * (act ? 0.35 : 0.12)) % 1;
        const t0u = Math.max(0, u - 0.6);
        ctx.strokeStyle = 'rgba(255,170,140,0.9)';
        ctx.beginPath();
        ctx.moveTo(X[a] + (X[b] - X[a]) * t0u, Y[a] + (Y[b] - Y[a]) * t0u);
        ctx.lineTo(X[a] + (X[b] - X[a]) * u, Y[a] + (Y[b] - Y[a]) * u);
        ctx.stroke();
        const hx = X[a] + (X[b] - X[a]) * u, hy = Y[a] + (Y[b] - Y[a]) * u;
        ctx.fillStyle = 'rgba(255,240,230,0.95)';
        ctx.beginPath();
        ctx.arc(hx, hy, 2, 0, Math.PI * 2);
        ctx.fill();
      }
      // white-hot core
      const cr = size * (0.05 + 0.012 * Math.sin(2 * th) + (act ? 0.02 : 0));
      const grad = ctx.createRadialGradient(c, c, 0, c, c, cr * 3);
      grad.addColorStop(0, 'rgba(255,235,220,0.9)');
      grad.addColorStop(1, 'rgba(255,235,220,0)');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(c, c, cr * 3, 0, Math.PI * 2);
      ctx.fill();

      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  }, [size]);

  return <canvas ref={ref} className="orb-canvas" style={{ width: size, height: size }} />;
}
