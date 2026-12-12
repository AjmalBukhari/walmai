import path from 'path';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// The desktop shell (services.py) sets this so the Vite origin proxies /v1/*
// to the WalmAI API server, whatever port it auto-picked. No absolute API
// URL ever reaches the browser.
const apiTarget =
  process.env.OPENJARVIS_VITE_PROXY_TARGET ||
  process.env.VITE_API_URL ||
  'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': path.resolve(import.meta.dirname, './src') },
  },
  server: {
    port: 5173,
    proxy: {
      '/v1': { target: apiTarget, changeOrigin: true, ws: true },
      '/health': apiTarget,
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    target: ['es2020', 'edge88', 'firefox78', 'chrome87', 'safari14'],
  },
});
