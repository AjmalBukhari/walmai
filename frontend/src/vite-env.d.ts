/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

/** Injected by vite.config.ts from package.json — the one source of truth
 *  for the version shown in Settings → Updates / About. */
declare const __APP_VERSION__: string;