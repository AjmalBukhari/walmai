import { useEffect, useState, useCallback } from 'react';
import { Routes, Route, Navigate, useNavigate } from 'react-router';
import { Layout } from './components/Layout';
import { HomePage } from './pages/HomePage';
import { ChatPage } from './pages/ChatPage';
import { ConversationsPage } from './pages/ConversationsPage';
import { ModelsPage } from './pages/ModelsPage';
import { FilesPage } from './pages/FilesPage';
import { SettingsPage } from './pages/SettingsPage';
import { AgentsPage } from './pages/AgentsPage';
import { VisionPage } from './pages/VisionPage';
import { BrowserPage } from './pages/BrowserPage';
import { WorkflowsPage } from './pages/WorkflowsPage';
import { SkillsPage } from './pages/SkillsPage';
import { DataSourcesPage } from './pages/DataSourcesPage';
import { LogsPage } from './pages/LogsPage';
import { CommandPalette } from './components/CommandPalette';
import { SetupScreen } from './components/SetupScreen';
import { Toaster } from './components/ui/sonner';
import { useAppStore } from './lib/store';
import { orbMachine } from './lib/orbState';
import { identityStore } from './lib/identity';
import { fetchModels, fetchServerInfo, fetchSavings, isTauri } from './lib/api';
import { applyAccentScheme, isDarkTheme } from './lib/accent';
import { UpdateChecker } from './components/Desktop/UpdateChecker';
import { registerInAppBrowserNavigator } from './lib/in-app-browser';

export default function App() {
  const navigate = useNavigate();
  const [setupDone, setSetupDone] = useState(!isTauri());

  // Product rule: WalmAI never launches an external browser. Every external
  // link opened anywhere in the app routes into the in-app Browser page.
  useEffect(() => {
    registerInAppBrowserNavigator((url) => navigate(`/browser?url=${encodeURIComponent(url)}`));
    return () => registerInAppBrowserNavigator(null);
  }, [navigate]);
  const handleSetupReady = useCallback(() => {
    setSetupDone(true);
    // Only fire once per install — guard against setup screen re-appearing
    // on reinstalls or dev reloads.
    if (!localStorage.getItem('oj-setup-completed')) {
      localStorage.setItem('oj-setup-completed', '1');
    }
  }, []);
  const setModels = useAppStore((s) => s.setModels);
  const setModelsLoading = useAppStore((s) => s.setModelsLoading);
  const setServerInfo = useAppStore((s) => s.setServerInfo);
  const setSavings = useAppStore((s) => s.setSavings);
  const settings = useAppStore((s) => s.settings);
  const commandPaletteOpen = useAppStore((s) => s.commandPaletteOpen);
  const setCommandPaletteOpen = useAppStore((s) => s.setCommandPaletteOpen);

  // Orb state machine: server voice-loop state + live mic/playback levels.
  // Started once for the app lifetime (start() is idempotent).
  useEffect(() => {
    orbMachine.start();
  }, []);

  // Android back button (Capacitor): walk in-app history first, minimise at
  // the root — never kill the process out from under the user (master prompt §7).
  useEffect(() => {
    let remove: (() => void) | undefined;
    let cancelled = false;
    (async () => {
      try {
        const { Capacitor } = await import('@capacitor/core');
        if (Capacitor.getPlatform() !== 'android' || cancelled) return;
        const { App: CapacitorApp } = await import('@capacitor/app');
        const handle = await CapacitorApp.addListener('backButton', () => {
          if (window.history.length > 1) window.history.back();
          else void CapacitorApp.minimizeApp();
        });
        remove = () => void handle.remove();
      } catch {
        /* web/desktop: no back button */
      }
    })();
    return () => {
      cancelled = true;
      remove?.();
    };
  }, []);

  // The server identity is the source of truth for the theme: hydrate and
  // adopt it into local settings so the whole app follows one identity.
  useEffect(() => {
    void identityStore.hydrate().then((id) => {
      if (id.theme && id.theme !== useAppStore.getState().settings.theme) {
        useAppStore.getState().updateSettings({ theme: id.theme });
      }
    });
  }, []);

  // Apply theme class to <html>
  useEffect(() => {
    const root = document.documentElement;
    root.classList.remove('dark', 'light');
    if (settings.theme === 'dark') root.classList.add('dark');
    else if (settings.theme === 'light') root.classList.add('light');
  }, [settings.theme]);

  // Sync overlay conversations into the main app
  const importOverlay = useAppStore((s) => s.importOverlayConversation);
  useEffect(() => {
    if (!isTauri()) return;
    importOverlay();
    const interval = setInterval(importOverlay, 5000);
    return () => clearInterval(interval);
  }, [importOverlay]);

  // Wait for desktop setup so a startup request cannot clear the models
  // SetupScreen loaded before handing off to chat.
  useEffect(() => {
    if (!setupDone) return;
    let cancelled = false;
    setModelsLoading(true);
    fetchModels()
      .then((m) => {
        if (!cancelled) setModels(m);
      })
      // Preserve models already loaded by setup if this refresh fails.
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setModelsLoading(false);
      });
    return () => { cancelled = true; };
  }, [setupDone, setModels, setModelsLoading]);

  // Fetch server info
  useEffect(() => {
    if (!setupDone) return;
    fetchServerInfo().then(setServerInfo).catch(() => {});
  }, [setupDone, setServerInfo]);

  // Poll savings — real local usage accounting (the System panel's Session,
  // Device and Cost Comparison sections all read this). Nothing is shared
  // anywhere: the leaderboard was removed completely.
  useEffect(() => {
    const refresh = () => fetchSavings().then(setSavings).catch(() => {});
    refresh();
    const interval = setInterval(refresh, 30000);
    return () => clearInterval(interval);
  }, []);

  // Accent colour scheme (Appearance): override the accent CSS custom
  // properties on <html> so every WalmAI colour follows the user's pick.
  useEffect(() => {
    applyAccentScheme(settings.accentScheme, isDarkTheme(settings.theme));
  }, [settings.accentScheme, settings.theme]);

  const toggleSystemPanel = useAppStore((s) => s.toggleSystemPanel);

  // Global keyboard shortcuts
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault();
        setCommandPaletteOpen(!commandPaletteOpen);
      }
      if ((e.metaKey || e.ctrlKey) && e.key === 'i') {
        e.preventDefault();
        toggleSystemPanel();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [commandPaletteOpen, setCommandPaletteOpen, toggleSystemPanel]);


  if (!setupDone) {
    return <SetupScreen onReady={handleSetupReady} />;
  }

  return (
    <>
      <UpdateChecker />
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<HomePage />} />
          <Route path="chat" element={<ChatPage />} />
          <Route path="conversations" element={<ConversationsPage />} />
          <Route path="models" element={<ModelsPage />} />
          <Route path="knowledge" element={<DataSourcesPage />} />
          <Route path="data-sources" element={<DataSourcesPage />} />
          <Route path="files" element={<FilesPage />} />
          <Route path="activity" element={<LogsPage />} />
          <Route path="logs" element={<LogsPage />} />
          <Route path="agents" element={<AgentsPage />} />
          <Route path="vision" element={<VisionPage />} />
          <Route path="browser" element={<BrowserPage />} />
          <Route path="workflows" element={<WorkflowsPage />} />
          <Route path="teams" element={<Navigate to="/agents" replace />} />
          <Route path="skills" element={<SkillsPage />} />
          <Route path="settings" element={<SettingsPage />} />
        </Route>
        {/* Merged into home (v0.10.0): the voice assistant lives on "/" now. */}
        <Route path="voice" element={<Navigate to="/" replace />} />
        <Route path="legacy" element={<Navigate to="/" replace />} />
      </Routes>
      <Toaster position="bottom-right" />
      {commandPaletteOpen && <CommandPalette />}
    </>
  );
}
