import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';

import { AIOrb } from './AIOrb';

describe('AIOrb — the SVG reactor redesign (v0.14.1)', () => {
  it('renders a pure-SVG orb: no canvas, no WebGL backing (so never a black box)', () => {
    const html = renderToStaticMarkup(<AIOrb size={64} state="idle" />);
    expect(html).toContain('<svg');
    expect(html).not.toContain('<canvas');
    expect(html).toContain('data-orb-state="idle"');
  });

  it('has the layered reactor architecture (ticks, orbits, iris, satellites, sparks)', () => {
    const html = renderToStaticMarkup(<AIOrb size={240} state="thinking" />);
    expect(html).toContain('data-orb-state="thinking"');
    // 72 gauge ticks of the rim ring.
    expect((html.match(/<line/g) ?? []).length).toBe(72);
    // dashed orbit + audio ring use dash arrays; atom silhouette = ellipses.
    expect(html).toContain('stroke-dasharray');
    expect((html.match(/<ellipse/g) ?? []).length).toBe(2);
    // the two CSS-keyframe loops live on the orb itself.
    expect(html).toContain('waorb-tw');
    expect(html).toContain('waorb-dash');
  });

  it('carries the explicit state for every one of the seven states', () => {
    const states = [
      'idle',
      'listening',
      'thinking',
      'speaking',
      'error',
      'connecting',
      'disconnected',
    ] as const;
    for (const s of states) {
      const html = renderToStaticMarkup(<AIOrb size={48} state={s} />);
      expect(html).toContain(`data-orb-state="${s}"`);
    }
  });
});
