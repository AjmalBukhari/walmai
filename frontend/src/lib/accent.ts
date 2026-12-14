/**
 * Accent colour schemes — the theme-colour-scheme option (OpenUltron-style).
 *
 * Each scheme overrides the accent CSS custom properties on <html> so EVERY
 * WalmAI colour follows the pick: buttons, links, focus rings, bubbles, the
 * orb overlay, the tray… The 'default' scheme applies no override (the
 * stylesheet cyan identity) and leaves the orb on its configured colour.
 */

export type AccentScheme =
  | 'default'
  | 'ember'
  | 'violet'
  | 'emerald'
  | 'amber'
  | 'rose'
  | 'blue';

export interface AccentPreset {
  id: AccentScheme;
  label: string;
  /** Base accent for the light theme. */
  light: string;
  /** Base accent for the dark theme. */
  dark: string;
  /** Hex posted to the backend so the overlay orb follows the scheme. */
  orb: string;
}

export const ACCENT_SCHEMES: AccentPreset[] = [
  { id: 'default', label: 'Cyan', light: '#0090b8', dark: '#00d9ff', orb: '#e10600' },
  { id: 'ember', label: 'Ember', light: '#e10600', dark: '#ff4d3d', orb: '#e10600' },
  { id: 'violet', label: 'Violet', light: '#7c3aed', dark: '#a78bfa', orb: '#7c3aed' },
  { id: 'emerald', label: 'Emerald', light: '#059669', dark: '#34d399', orb: '#059669' },
  { id: 'amber', label: 'Amber', light: '#b45309', dark: '#fbbf24', orb: '#d97706' },
  { id: 'rose', label: 'Rose', light: '#db2777', dark: '#f472b6', orb: '#db2777' },
  { id: 'blue', label: 'Blue', light: '#2563eb', dark: '#60a5fa', orb: '#2563eb' },
];

export function getScheme(id: AccentScheme | undefined): AccentPreset {
  return ACCENT_SCHEMES.find((s) => s.id === id) ?? ACCENT_SCHEMES[0];
}

function hexToRgb(hex: string): [number, number, number] {
  const v = parseInt(hex.replace('#', ''), 16);
  return [(v >> 16) & 255, (v >> 8) & 255, v & 255];
}

function rgba(hex: string, alpha: number): string {
  const [r, g, b] = hexToRgb(hex);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

/** Mix a hex colour toward white (t=1) or black (t=0) — for hover states. */
function shade(hex: string, t: number): string {
  const [r, g, b] = hexToRgb(hex);
  const target = t > 0.5 ? 255 : 0;
  const f = Math.abs(t - 0.5) * 2;
  const mix = (c: number) => Math.round(c + (target - c) * f);
  return `#${[mix(r), mix(g), mix(b)].map((c) => c.toString(16).padStart(2, '0')).join('')}`;
}

const ACCENT_VARS = [
  '--color-accent',
  '--color-accent-hover',
  '--color-accent-highlight',
  '--color-accent-secondary',
  '--color-accent-subtle',
  '--color-accent-glow',
  '--color-accent-blue-subtle',
  '--color-user-bubble',
] as const;

/**
 * Apply the scheme to <html>. 'default' clears every inline override so the
 * stylesheet identity shows through untouched; other schemes override the
 * accent custom properties (inline styles win over all stylesheet rules,
 * light AND dark).
 */
export function applyAccentScheme(schemeId: AccentScheme | undefined, dark: boolean): void {
  const root = document.documentElement;
  const scheme = getScheme(schemeId);
  if (scheme.id === 'default') {
    for (const name of ACCENT_VARS) root.style.removeProperty(name);
    return;
  }
  const base = dark ? scheme.dark : scheme.light;
  const hover = dark ? shade(base, 0.75) : shade(base, 0.25);
  root.style.setProperty('--color-accent', base);
  root.style.setProperty('--color-accent-hover', hover);
  root.style.setProperty('--color-accent-highlight', base);
  root.style.setProperty('--color-accent-secondary', base);
  root.style.setProperty('--color-accent-subtle', rgba(base, dark ? 0.08 : 0.08));
  root.style.setProperty('--color-accent-glow', rgba(base, dark ? 0.35 : 0.25));
  root.style.setProperty('--color-accent-blue-subtle', rgba(base, 0.1));
  root.style.setProperty('--color-user-bubble', rgba(base, dark ? 0.12 : 0.1));
}

/** Resolve whether the UI is currently dark (settings theme + OS preference). */
export function isDarkTheme(theme: string): boolean {
  if (theme === 'dark') return true;
  if (theme === 'light') return false;
  try {
    return window.matchMedia('(prefers-color-scheme: dark)').matches;
  } catch {
    return false;
  }
}