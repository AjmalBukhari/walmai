import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';

/**
 * v0.14.1: "Wake word & hotkey" moved from Settings → Speech to
 * Settings → Identity (it is identity-level "how do I get your attention"
 * control, not voice-engine config).
 */
describe('wake word & hotkey live under Identity', () => {
  it('renders the section on the Identity tab', async () => {
    vi.stubGlobal('localStorage', { getItem: () => null });
    vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
    const { SettingsPage } = await import('./SettingsPage');
    const html = renderToStaticMarkup(<SettingsPage initialCategory="identity" />);
    expect(html).toContain('Wake word &amp; hotkey');
    expect(html).toContain('Offline wake word');
    expect(html).toContain('Global activate hotkey');
    vi.unstubAllGlobals();
  });

  it('no longer renders it on the Speech tab', async () => {
    vi.stubGlobal('localStorage', { getItem: () => null });
    vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
    const { SettingsPage } = await import('./SettingsPage');
    const html = renderToStaticMarkup(<SettingsPage initialCategory="speech" />);
    expect(html).not.toContain('Wake word &amp; hotkey');
    expect(html).not.toContain('Global activate hotkey');
    vi.unstubAllGlobals();
  });
});
