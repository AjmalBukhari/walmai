import type { CapacitorConfig } from '@capacitor/cli';

// WalmAI mobile edition (spec 005): the Capacitor WebView shell packages
// frontend/dist — the Ultron-style interface — as the native APK.
// Version line matches the android platform project (Capacitor 9.x).
const config: CapacitorConfig = {
  appId: 'com.walmai.app',
  appName: 'WalmAI',
  webDir: 'dist',
};

export default config;