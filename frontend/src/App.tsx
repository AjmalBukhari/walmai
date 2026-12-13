import { useEffect, useState, useCallback, useRef } from 'react';
import { Routes, Route, useNavigate } from 'react-router';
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
import { TeamsPage } from './pages/TeamsPage';
import { SkillsPage } from './pages/SkillsPage';
import { DataSourcesPage } from './pages/DataSourcesPage';
import { LogsPage } from './pages/LogsPage';
import { UltronPage } from './pages/UltronPage';
import { CommandPalette } from './components/CommandPalette';
import { SetupScreen } from './components/SetupScreen';
import { Toaster } from './components/ui/sonner';
import { useAppStore } from './lib/store';
import { orbMachine } from './lib/orbState';
import { identityStore } from './lib/identity';
import { fetchModels, fetchServerInfo, fetchSavings, submitSavings, isTauri } from './lib/api';
import { OptInModal } from './components/OptInModal';
import { UpdateChecker } from './components/Desktop/UpdateChecker';
import { track, hashId } from './lib/analytics';
import { offerAnalyticsChoice } from './lib/analytics-invitation';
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
      track('setup_completed', { preset: 'default' });
    }
  }, []);
  const prevModelRef = useRef<string>('');
  const setModels = useAppStore((s) => s.setModels);
  const setModelsLoading = useAppStore((s) => s.setModelsLoading);
  const selectedModel = useAppStore((s) => s.selectedModel);
  const setServerInfo = useAppStore((s) => s.setServerInfo);
  const setSavings = useAppStore((s) => s.setSavings);
  const settings = useAppStore((s) => s.settings);
  const commandPaletteOpen = useAppStore((s) => s.commandPaletteOpen);
  const setCommandPaletteOpen = useAppStore((s) => s.setCommandPaletteOpen);
  const optInEnabled = useAppStore((s) => s.optInEnabled);
  const optInDisplayName = useAppStore((s) => s.optInDisplayName);
  const optInEmail = useAppStore((s) => s.optInEmail);
  const optInAnonId = useAppStore((s) => s.optInAnonId);
  const optInModalSeen = useAppStore((s) => s.optInModalSeen);
  const optInModalOpen = useAppStore((s) => s.optInModalOpen);
  const setOptInModalOpen = useAppStore((s) => s.setOptInModalOpen);
  const markOptInModalSeen = useAppStore((s) => s.markOptInModalSeen);
  const savings = useAppStore((s) => s.savings);
  const updateSettings = useAppStore((s) => s.updateSettings);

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

  // Poll savings and optionally share to Supabase
  useEffect(() => {
    const refresh = () =>
      fetchSavings()
        .then((data) => {
          setSavings(data);
          if (optInEnabled && optInDisplayName && data) {
            const claudeEntry = data.per_provider.find(
              (p) => p.provider === 'claude-fable-5',
            );
            const dollarSavings = claudeEntry ? claudeEntry.total_cost : 0;
            const energySaved = data.per_provider.reduce(
              (sum, p) => sum + (p.energy_wh || 0),
              0,
            );
            const flopsSaved = data.per_provider.reduce(
              (sum, p) => sum + (p.flops || 0),
              0,
            );
            submitSavings({
              anon_id: optInAnonId,
              display_name: optInDisplayName,
              email: optInEmail,
              total_calls: data.total_calls,
              total_tokens: data.total_tokens,
              dollar_savings: dollarSavings,
              energy_wh_saved: energySaved,
              flops_saved: flopsSaved,
              token_counting_version: data.token_counting_version ?? 1,
            });
          }
        })
        .catch(() => {});
    refresh();
    const interval = setInterval(refresh, 30000);
    return () => clearInterval(interval);
  }, [optInEnabled, optInDisplayName, optInEmail, optInAnonId]); // eslint-disable-line react-hooks/exhaustive-deps

  // Wait for desktop setup before fetching identity or marking the dialog seen.
  useEffect(() => offerAnalyticsChoice({
    ready: setupDone,
    sharingModalSeen: optInModalSeen,
    open: () => setOptInModalOpen(true),
    markSharingModalSeen: markOptInModalSeen,
  }), [setupDone, optInModalSeen, setOptInModalOpen, markOptInModalSeen]);

  // Fire model_changed when the user switches models. First mount is
  // not a "change" — only emit when both prev and current are real and
  // differ.
  useEffect(() => {
    const prev = prevModelRef.current;
    const curr = selectedModel || '';
    prevModelRef.current = curr;
    if (!prev || !curr || prev === curr) return;
    void (async () => {
      const [fromHash, toHash] = await Promise.all([
        hashId(prev),
        hashId(curr),
      ]);
      track('model_changed', {
        from_model_hash: fromHash,
        to_model_hash: toHash,
      });
    })();
  }, [selectedModel]);

  // app_opened — one-shot per app launch, fires after analytics has had
  // a chance to initialize. platform + version are super-properties
  // registered in analytics.ts initAnalytics, so no per-call props needed.
  useEffect(() => {
    const t = setTimeout(() => {
      track('app_opened', {});
    }, 500);
    return () => clearTimeout(t);
  }, []);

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
          <Route path="teams" element={<TeamsPage />} />
          <Route path="skills" element={<SkillsPage />} />
          <Route path="settings" element={<SettingsPage />} />
        </Route>
        {/* Full-screen, outside the sidebar layout. */}
        <Route path="voice" element={<UltronPage />} />
        <Route path="ultron" element={<UltronPage />} />
      </Routes>
      <Toaster position="bottom-right" />
      {commandPaletteOpen && <CommandPalette />}
      {optInModalOpen && (
        <OptInModal onClose={() => setOptInModalOpen(false)} />
      )}
    </>
  );
}
