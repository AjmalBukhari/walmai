/**
 * in-app-browser.ts — routes external links into WalmAI's own browser.
 *
 * Product rule: WalmAI never launches an external browser. Every external
 * http(s) link the user clicks (chat messages, search results) is opened
 * inside the app's Browser page, which renders it through the Obscura
 * engine on the WalmAI server.
 *
 * The SPA navigator is registered once by App (it has router context);
 * without a registration we fall back to a full navigation, which keeps
 * the rule true even for components rendered outside the router.
 */

type NavigatorFn = (url: string) => void;

let navigatorFn: NavigatorFn | null = null;

/** Register the SPA navigation callback (called once from App). */
export function registerInAppBrowserNavigator(fn: NavigatorFn | null): void {
  navigatorFn = fn;
}

/** True when a registration exists (used by tests / diagnostics). */
export function isInAppBrowserReady(): boolean {
  return navigatorFn !== null;
}

/** Open an external URL inside WalmAI's own browser — never outside. */
export function openInAppBrowser(url: string): void {
  const target = (url || '').trim();
  if (!target) return;
  if (navigatorFn) {
    navigatorFn(target);
    return;
  }
  // Fallback: full navigation to the Browser page route.
  window.location.href = `/browser?url=${encodeURIComponent(target)}`;
}
