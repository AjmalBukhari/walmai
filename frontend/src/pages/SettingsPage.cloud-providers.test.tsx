import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';

describe('desktop cloud provider settings', () => {
  it('offers Atlas Cloud as a selectable provider in the unified panel', async () => {
    vi.stubGlobal('localStorage', { getItem: () => null });
    vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
    const { SettingsPage } = await import('./SettingsPage');
    const html = renderToStaticMarkup(<SettingsPage initialCategory="models" />);

    // Atlas Cloud is now a first-class provider option (key handled by the
    // panel), not a dead per-provider input row.
    expect(html).toContain('Atlas Cloud');
    expect(html).toContain('value="atlascloud"');
    expect(html).not.toContain('Atlas Cloud API key');
    vi.unstubAllGlobals();
  });

  it('leads with the single provider flow and hides extras under Advanced', async () => {
    vi.stubGlobal('localStorage', { getItem: () => null });
    vi.stubGlobal('window', { __TAURI_INTERNALS__: {} });
    const { SettingsPage } = await import('./SettingsPage');
    const html = renderToStaticMarkup(<SettingsPage initialCategory="models" />);

    // One generic flow up top...
    expect(html).toContain('Inference provider');
    expect(html).toContain('Save &amp; apply');
    // Model is an auto-fetch dropdown (always visible, even auto-discover).
    expect(html).toContain('aria-label="Model"');
    // ...everything else collapsed behind Advanced (not rendered by default).
    expect(html).toContain('Advanced settings');
    expect(html).not.toContain('Model Defaults');
    vi.unstubAllGlobals();
  });
});
