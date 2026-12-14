import { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import {
  Palette,
  Globe,
  Cpu,
  Database,
  Info,
  Check,
  Sun,
  Moon,
  Monitor,
  Download,
  Upload,
  Trash2,
  Mic,
  Key,
  Search,
  Brain,
  RefreshCw,
  User,
  Shield,
} from 'lucide-react';
import { useAppStore, type ThemeMode } from '../lib/store';
import { aiName } from '../lib/walmai';
import { IdentityPanel } from '../components/IdentityPanel';
import { deviceTimeZone, listTimeZones, resolveTimeZone, utcOffsetLabel } from '../lib/timezone';
import {
  checkHealth,
  fetchSpeechHealth,
  fetchTtsHealth,
  getMemoryStats,
  getInferenceSource,
  setInferenceSource,
  getCloudKeyStatus,
  saveCloudKey,
  fetchToolCredentialStatus,
  saveToolCredentials,
  deleteToolCredential,
  isTauri,
  apiFetch,
  fetchConversationStatus,
  startConversation,
  stopConversation,
  fetchVoiceEngines,
  setVoiceBackend,
  fetchVoiceDevices,
  fetchVisionCameras,
  fetchHotkey,
  setHotkey,
  fetchWakeStatus,
  startWakeWord,
  stopWakeWord,
  type ConversationStatus,
  type VoiceEngines,
  type AudioDevices,
  type CameraScan,
  type HotkeyStatus,
  type WakeStatus,
  type InferenceSource,
  type MemoryStats,
} from '../lib/api';
import { isAutoUpdateDisabled, setAutoUpdateDisabled } from '../components/Desktop/UpdateChecker';
import { toast } from 'sonner';
import {
  fetchLlamaCpp,
  setLlamaCpp,
  fetchProvider,
  setProvider,
  fetchSystemInfo,
  setSystemAccess,
  takeScreenshot,
  fetchAudit,
  type SystemInfo,
  type AuditEntry,
} from '../lib/automation';

const CLOUD_KEY_STATUS_CHANGED = 'openjarvis-cloud-key-status-changed';

function OllamaModelList() {
  const [models, setModels] = useState<Array<{ name: string; size: number }>>([]);
  useEffect(() => {
    fetch('http://localhost:11434/api/tags')
      .then(r => r.json())
      .then(data => setModels((data.models || []).map((m: any) => ({ name: m.name, size: m.size }))))
      .catch(() => setModels([]));
  }, []);
  if (models.length === 0) return <span className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>No models loaded</span>;
  return (
    <div className="flex flex-wrap gap-1">
      {models.map(m => (
        <span key={m.name} className="flex items-center gap-1 px-2 py-0.5 rounded text-[10px]"
          style={{ background: 'var(--color-bg-tertiary)', color: 'var(--color-text)' }}>
          <span style={{ width: 6, height: 6, borderRadius: '50%', background: 'var(--color-success)', display: 'inline-block' }} />
          {m.name} ({(m.size / 1e9).toFixed(1)} GB)
        </span>
      ))}
    </div>
  );
}

function ApiKeyInput({
  keyName,
  placeholder,
  toolName,
}: {
  keyName: string;
  placeholder: string;
  toolName?: string;
}) {
  const [value, setValue] = useState('');
  const [saved, setSaved] = useState(false);
  const [hasKey, setHasKey] = useState(false);
  const [error, setError] = useState('');
  const desktopKeyStorage = isTauri();
  const serverToolStorage = !desktopKeyStorage && !!toolName;
  const canManage = desktopKeyStorage || serverToolStorage;

  const refresh = useCallback(async () => {
    if (!canManage) {
      setHasKey(false);
      return;
    }
    try {
      const status = desktopKeyStorage
        ? await getCloudKeyStatus()
        : await fetchToolCredentialStatus(toolName!);
      setHasKey(!!status[keyName]);
    } catch {
      setHasKey(false);
    }
  }, [canManage, desktopKeyStorage, keyName, toolName]);

  useEffect(() => {
    void refresh();
    window.addEventListener(CLOUD_KEY_STATUS_CHANGED, refresh);
    return () => window.removeEventListener(CLOUD_KEY_STATUS_CHANGED, refresh);
  }, [refresh]);

  const save = async (v: string) => {
    const next = v.trim();
    if (!next) return;
    setError('');
    try {
      if (desktopKeyStorage) {
        await saveCloudKey(keyName, next);
      } else if (toolName) {
        await saveToolCredentials(toolName, { [keyName]: next });
      } else {
        return;
      }
      setValue('');
      setHasKey(true);
      setSaved(true);
      window.dispatchEvent(new Event(CLOUD_KEY_STATUS_CHANGED));
      setTimeout(() => setSaved(false), 2000);
    } catch (e: any) {
      setError(e?.message || 'Failed to save API key');
    }
  };

  const remove = async () => {
    setError('');
    try {
      if (desktopKeyStorage) {
        await saveCloudKey(keyName, '');
      } else if (toolName) {
        await deleteToolCredential(toolName, keyName);
      } else {
        return;
      }
      setValue('');
      setHasKey(false);
      setSaved(true);
      window.dispatchEvent(new Event(CLOUD_KEY_STATUS_CHANGED));
      setTimeout(() => setSaved(false), 2000);
    } catch (e: any) {
      setError(e?.message || 'Failed to remove API key');
    }
  };

  return (
    <div className="flex items-center gap-2">
      <input
        type="password"
        value={value}
        onChange={e => setValue(e.target.value)}
        onBlur={() => { if (value.trim()) void save(value); }}
        placeholder={hasKey ? (desktopKeyStorage ? 'Saved in secure storage' : 'Saved by local server') : placeholder}
        disabled={!canManage}
        className="w-48 px-2 py-1 rounded text-xs"
        style={{ background: 'var(--color-bg)', border: '1px solid var(--color-border)', color: 'var(--color-text)' }} />
      {hasKey && (
        <button
          onClick={() => void remove()}
          className="px-2 py-1 rounded text-[10px] cursor-pointer"
          style={{ color: 'var(--color-error)', border: '1px solid var(--color-error)' }}
        >
          Remove
        </button>
      )}
      {saved && <span className="text-[10px]" style={{ color: 'var(--color-success)' }}>Saved</span>}
      {error && <span className="text-[10px]" style={{ color: 'var(--color-error)' }}>{error}</span>}
    </div>
  );
}

function CloudProviderStatus({ label, keyName }: { label: string; keyName: string }) {
  const [hasKey, setHasKey] = useState(false);
  const desktopKeyStorage = isTauri();

  const refresh = useCallback(async () => {
    if (!desktopKeyStorage) {
      setHasKey(false);
      return;
    }
    try {
      const status = await getCloudKeyStatus();
      setHasKey(!!status[keyName]);
    } catch {
      setHasKey(false);
    }
  }, [desktopKeyStorage, keyName]);

  useEffect(() => {
    void refresh();
    window.addEventListener(CLOUD_KEY_STATUS_CHANGED, refresh);
    return () => window.removeEventListener(CLOUD_KEY_STATUS_CHANGED, refresh);
  }, [refresh]);

  return (
    <span className="flex items-center gap-1 text-xs" style={{ color: 'var(--color-text-secondary)' }}>
      <span style={{
        width: 6, height: 6, borderRadius: '50%', display: 'inline-block',
        background: hasKey ? 'var(--color-success)' : 'var(--color-text-tertiary)',
      }} />
      {label}
    </span>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div
      className="rounded-xl p-5"
      style={{ background: 'var(--color-surface)', border: '1px solid var(--color-border)' }}
    >
      <h3 className="text-sm font-semibold mb-4" style={{ color: 'var(--color-text)' }}>
        {title}
      </h3>
      {children}
    </div>
  );
}

function SettingRow({ label, description, children }: { label: string; description?: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between py-3" style={{ borderBottom: '1px solid var(--color-border-subtle)' }}>
      <div className="min-w-0">
        <div className="text-sm" style={{ color: 'var(--color-text)' }}>{label}</div>
        {description && (
          <div className="text-xs mt-0.5 break-words" style={{ color: 'var(--color-text-tertiary)' }}>{description}</div>
        )}
      </div>
      <div>{children}</div>
    </div>
  );
}

type MemoryStatus =
  | { kind: 'loading' }
  | { kind: 'ready'; stats: MemoryStats }
  | { kind: 'error'; message: string };

export function MemoryStatusRow({
  status,
  onRetry,
}: {
  status: MemoryStatus;
  onRetry: () => void;
}) {
  const stats = status.kind === 'ready' ? status.stats : null;
  const description = status.kind === 'error'
    ? status.message
    : status.kind === 'loading'
      ? 'Checking memory backend...'
      : stats?.backend === 'none'
        ? 'Memory is not configured'
        : `${stats?.backend} backend — ${stats?.entries} entries`;
  const label = status.kind === 'loading'
    ? 'Checking...'
    : stats?.backend === 'none'
      ? 'Not configured'
      : stats
        ? `${stats.entries} entries`
        : 'Unavailable';

  return (
    <SettingRow label="Memory status" description={description}>
      <div className="flex items-center gap-2">
        <Brain size={14} style={{ color: stats && stats.backend !== 'none' ? 'var(--color-accent)' : 'var(--color-text-tertiary)' }} />
        <span className="text-xs whitespace-nowrap" style={{ color: 'var(--color-text-secondary)' }}>
          {label}
        </span>
        {status.kind === 'error' && (
          <button
            type="button"
            onClick={onRetry}
            className="text-xs underline cursor-pointer whitespace-nowrap"
            style={{ color: 'var(--color-accent)' }}
          >
            Retry
          </button>
        )}
      </div>
    </SettingRow>
  );
}

const themeOptions: { value: ThemeMode; label: string; icon: typeof Sun }[] = [
  { value: 'light', label: 'Light', icon: Sun },
  { value: 'dark', label: 'Dark', icon: Moon },
  { value: 'system', label: 'System', icon: Monitor },
];

/**
 * Settings categories — the master list of the master-detail layout.
 * Order matters: it matches the on-file order of the <Section> blocks so the
 * detail pane renders them top-to-bottom exactly as listed here.
 */
const CATEGORIES = [
  { id: 'identity', label: 'Identity', icon: User },
  { id: 'appearance', label: 'Appearance', icon: Palette },
  { id: 'connection', label: 'Connection', icon: Globe },
  { id: 'inference', label: 'Inference', icon: Cpu },
  { id: 'system', label: 'System access', icon: Shield },
  { id: 'models', label: 'Models & keys', icon: Key },
  { id: 'memory', label: 'Memory', icon: Database },
  { id: 'speech', label: 'Speech', icon: Mic },
  { id: 'data', label: 'Data', icon: Download },
  { id: 'about', label: 'About', icon: Info },
] as const;

type CategoryId = (typeof CATEGORIES)[number]['id'];

// ---------------------------------------------------------------------------
// WalmAI-owned endpoints (work on every platform — web, desktop, mobile)
// ---------------------------------------------------------------------------

const settingsInputStyle: React.CSSProperties = {
  background: 'var(--color-bg-secondary)',
  color: 'var(--color-text)',
  border: '1px solid var(--color-border)',
  borderRadius: 'var(--radius-md, 8px)',
  padding: '0.375rem 0.625rem',
  fontSize: '0.8125rem',
  outline: 'none',
  width: 260,
};

function LlamaCppEndpoint() {
  const [host, setHost] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [keySet, setKeySet] = useState(false);
  const [msg, setMsg] = useState('');
  const [loaded, setLoaded] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const s = await fetchLlamaCpp();
      setHost(s.host);
      setKeySet(s.api_key_set);
    } catch {
      /* offline — keep defaults */
    } finally {
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const save = async () => {
    try {
      const r = await setLlamaCpp({ host: host.trim(), api_key: apiKey.trim() });
      setKeySet(r.api_key_set);
      setApiKey('');
      setMsg('Saved — restart the WalmAI server to use this endpoint.');
      toast.success('llama.cpp endpoint saved');
      await refresh();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Save failed');
      toast.error(err instanceof Error ? err.message : 'Save failed');
    }
  };

  const clear = async () => {
    try {
      await setLlamaCpp({ clear: true });
      setHost('');
      setKeySet(false);
      setMsg('Cleared — restart the WalmAI server to use engine defaults.');
      toast.success('llama.cpp endpoint cleared');
      await refresh();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Clear failed');
    }
  };

  return (
    <>
      <SettingRow
        label="llama.cpp host"
        description="Custom llama.cpp server URL (e.g. http://127.0.0.1:8080). Empty = engine default. Applies after restart."
      >
        <input
          type="text"
          value={host}
          onChange={(e) => { setHost(e.target.value); setMsg(''); }}
          placeholder="http://127.0.0.1:8080"
          style={settingsInputStyle}
        />
      </SettingRow>
      <SettingRow
        label="API key"
        description={keySet ? 'A key is stored — type a new one to replace it, or clear to remove.' : 'Bearer key for the endpoint (optional).'}
      >
        <input
          type="password"
          value={apiKey}
          onChange={(e) => { setApiKey(e.target.value); setMsg(''); }}
          placeholder={keySet ? '(stored — leave blank to keep)' : 'leave blank if none'}
          style={settingsInputStyle}
        />
      </SettingRow>
      <SettingRow label="" description={msg || (loaded ? 'Restart required after changes.' : 'loading…')}>
        <div className="flex gap-2">
          <button
            onClick={() => void save()}
            className="text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer"
            style={{ background: 'var(--color-accent, var(--color-bg-tertiary))', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
          >
            Save endpoint
          </button>
          <button
            onClick={() => void clear()}
            className="text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer"
            style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text-secondary)', border: '1px solid var(--color-border)' }}
          >
            Clear
          </button>
        </div>
      </SettingRow>
    </>
  );
}

function ProviderModelPanel() {
  const [provider, setProviderVal] = useState('');
  const [model, setModelVal] = useState('');
  const [engines, setEngines] = useState<string[]>([]);
  const [msg, setMsg] = useState('');
  const [loaded, setLoaded] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const s = await fetchProvider();
      setProviderVal(s.provider || '');
      setModelVal(s.model || '');
      setEngines(s.engines || []);
    } catch {
      /* offline — keep defaults */
    } finally {
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const save = async () => {
    try {
      await setProvider({ provider: provider.trim(), model: model.trim() });
      setMsg('Saved — restart the WalmAI server to apply.');
      toast.success('Provider saved');
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Save failed');
      toast.error(err instanceof Error ? err.message : 'Save failed');
    }
  };

  const clear = async () => {
    try {
      await setProvider({ provider: '', model: '' });
      setProviderVal('');
      setModelVal('');
      setMsg('Cleared — restart to use auto-discovery again.');
      toast.success('Provider cleared');
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Clear failed');
    }
  };

  return (
    <>
      <SettingRow
        label="Provider"
        description="The engine WalmAI must use. Your choice is authoritative — it is never silently swapped for another engine. Applies after restart."
      >
        {engines.length > 0 ? (
          <select
            value={provider}
            onChange={(e) => { setProviderVal(e.target.value); setMsg(''); }}
            style={settingsInputStyle}
          >
            <option value="">Auto-discover (first available engine)</option>
            {engines.map((key) => (
              <option key={key} value={key}>{key}</option>
            ))}
          </select>
        ) : (
          <input
            type="text"
            value={provider}
            onChange={(e) => { setProviderVal(e.target.value); setMsg(''); }}
            placeholder="e.g. ollama, nim, llamacpp"
            style={settingsInputStyle}
          />
        )}
      </SettingRow>
      <SettingRow
        label="Model"
        description="The exact model id you want served. Empty = the engine's default model."
      >
        <input
          type="text"
          value={model}
          onChange={(e) => { setModelVal(e.target.value); setMsg(''); }}
          placeholder="e.g. llama3.1:8b-instruct-q4_K_M"
          style={settingsInputStyle}
        />
      </SettingRow>
      <SettingRow label="" description={msg || (loaded ? 'Restart required after changes.' : 'loading…')}>
        <div className="flex gap-2">
          <button
            onClick={() => void save()}
            className="text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer"
            style={{ background: 'var(--color-accent, var(--color-bg-tertiary))', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
          >
            Save provider
          </button>
          <button
            onClick={() => void clear()}
            className="text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer"
            style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text-secondary)', border: '1px solid var(--color-border)' }}
          >
            Use auto-discovery
          </button>
        </div>
      </SettingRow>
    </>
  );
}

function SystemAccessPanel() {
  const [info, setInfo] = useState<SystemInfo | null>(null);
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [shot, setShot] = useState('');
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState('');

  const refresh = useCallback(async () => {
    try {
      const sysInfo = await fetchSystemInfo();
      setInfo(sysInfo);
      setMsg('');
      try {
        setAudit(await fetchAudit(15));
      } catch {
        /* audit is best-effort */
      }
    } catch (err) {
      setInfo(null);
      setMsg(err instanceof Error ? err.message : 'Backend unreachable');
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const toggle = async (on: boolean) => {
    setBusy('access');
    try {
      await setSystemAccess(on);
      toast.success(on ? 'System access enabled — every action is audited.' : 'System access disabled.');
      await refresh();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Toggle failed');
      toast.error(err instanceof Error ? err.message : 'Toggle failed');
    } finally {
      setBusy('');
    }
  };

  const capture = async () => {
    setBusy('shot');
    try {
      const r = await takeScreenshot();
      setShot(`data:${r.mime};base64,${r.data}`);
      toast.success(`Screenshot captured (${Math.round(r.bytes / 1024)} KB)`);
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Screenshot failed');
    } finally {
      setBusy('');
    }
  };

  const enabled = info?.access_enabled ?? false;

  return (
    <>
      <SettingRow
        label="System access"
        description="Lets the assistant move the mouse, type and capture the screen (workflow 'system' steps). Off by default; every action is logged to ~/.walmai/system-audit.jsonl."
      >
        <button
          onClick={() => void toggle(!enabled)}
          disabled={busy === 'access' || !info}
          className="text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer"
          style={{
            background: enabled ? 'var(--color-error, #ef4444)' : 'var(--color-bg-secondary)',
            color: enabled ? '#fff' : 'var(--color-text)',
            border: '1px solid var(--color-border)',
          }}
        >
          {busy === 'access' ? '…' : enabled ? 'Enabled — click to disable' : 'Disabled — click to enable'}
        </button>
      </SettingRow>
      <SettingRow label="Screen capture" description={info ? `Platform: ${info.platform}${info.supported ? '' : ' (control unsupported here)'}` : msg}>
        <div className="flex gap-2 items-center">
          <button
            onClick={() => void capture()}
            disabled={!enabled || busy === 'shot'}
            className="text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer"
            style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
          >
            {busy === 'shot' ? 'Capturing…' : 'Capture screenshot'}
          </button>
          {shot && (
            <img src={shot} alt="Screenshot preview" style={{ maxHeight: 80, borderRadius: 6, border: '1px solid var(--color-border)' }} />
          )}
        </div>
      </SettingRow>
      <SettingRow label="Audit log" description={audit.length ? `${audit.length} recent action(s) — newest first` : 'No actions recorded yet.'}>
        {audit.length > 0 && (
          <div className="hud-mono flex flex-col gap-0.5" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)', maxHeight: 120, overflowY: 'auto' }}>
            {audit.map((e, i) => (
              <div key={i} className="truncate">
                {new Date(e.ts * 1000).toLocaleTimeString()} — <span style={{ color: 'var(--color-text-secondary)' }}>{e.action}</span> {e.detail}
              </div>
            ))}
          </div>
        )}
      </SettingRow>
    </>
  );
}

export function SettingsPage({ initialCategory }: { initialCategory?: CategoryId } = {}) {
  const settings = useAppStore((s) => s.settings);
  const timeZones = useMemo(listTimeZones, []);
  const updateSettings = useAppStore((s) => s.updateSettings);
  const conversations = useAppStore((s) => s.conversations);
  const serverInfo = useAppStore((s) => s.serverInfo);
  const [healthy, setHealthy] = useState<boolean | null>(null);
  const [speechBackendAvailable, setSpeechBackendAvailable] = useState<boolean | null>(null);
  const [ttsBackend, setTtsBackend] = useState<{ available: boolean; backend?: string; voice_id?: string } | null>(null);
  // WalmAI voice control (v0.9.0): engines, conversation mode, wake word, hotkey
  const [engines, setEngines] = useState<VoiceEngines | null>(null);
  // Hardware truth (v0.11.0): real audio devices + real camera scan
  const [devices, setDevices] = useState<AudioDevices | null>(null);
  const [camScan, setCamScan] = useState<CameraScan | null>(null);
  const [conv, setConv] = useState<ConversationStatus | null>(null);
  const [wake, setWake] = useState<WakeStatus | null>(null);
  const [hotkey, setHotkeyState] = useState<HotkeyStatus | null>(null);
  const [hotkeyDraft, setHotkeyDraft] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [category, setCategory] = useState<CategoryId>(initialCategory ?? 'identity');

  const [autoUpdateEnabled, setAutoUpdateEnabled] = useState(() => !isAutoUpdateDisabled());
  const [updateCheckState, setUpdateCheckState] = useState<'idle' | 'checking' | 'available' | 'latest'>('idle');

  const handleAutoUpdateToggle = useCallback((enabled: boolean) => {
    setAutoUpdateEnabled(enabled);
    setAutoUpdateDisabled(!enabled);
  }, []);

  const handleCheckNow = useCallback(async () => {
    if (!(window as any).__TAURI_INTERNALS__) return;
    setUpdateCheckState('checking');
    try {
      const { check } = await import('@tauri-apps/plugin-updater');
      const update = await check();
      setUpdateCheckState(update ? 'available' : 'latest');
      setTimeout(() => setUpdateCheckState('idle'), 4000);
    } catch {
      setUpdateCheckState('idle');
    }
  }, []);

  const [memoryStatus, setMemoryStatus] = useState<MemoryStatus>({ kind: 'loading' });
  const memoryRequestId = useRef(0);
  const [memoryEnabled, setMemoryEnabled] = useState(() => {
    try { return localStorage.getItem('openjarvis-memory-enabled') !== 'false'; } catch { return true; }
  });
  const [memoryBackend, setMemoryBackend] = useState(() => {
    try { return localStorage.getItem('openjarvis-memory-backend') || 'sqlite'; } catch { return 'sqlite'; }
  });
  const [memoryTopK, setMemoryTopK] = useState(() => {
    try { return parseInt(localStorage.getItem('openjarvis-memory-top-k') || '5'); } catch { return 5; }
  });
  const [memoryMinScore, setMemoryMinScore] = useState(() => {
    try { return parseFloat(localStorage.getItem('openjarvis-memory-min-score') || '0.1'); } catch { return 0.1; }
  });
  const [memoryMaxTokens, setMemoryMaxTokens] = useState(() => {
    try { return parseInt(localStorage.getItem('openjarvis-memory-max-tokens') || '2048'); } catch { return 2048; }
  });

  const [srcKind, setSrcKind] = useState<InferenceSource['kind']>('ollama');
  const [customHost, setCustomHost] = useState('http://localhost:1234/v1');
  const [customModel, setCustomModel] = useState('');
  const [customEngine, setCustomEngine] = useState('lmstudio');
  const [customKey, setCustomKey] = useState('');
  const [srcMsg, setSrcMsg] = useState('');

  useEffect(() => {
    getInferenceSource().then((s) => {
      setSrcKind(s.kind);
      if (s.host) setCustomHost(s.host);
      if (s.model) setCustomModel(s.model);
      if (s.engine) setCustomEngine(s.engine);
    }).catch(() => {});
  }, []);

  const saveSource = useCallback(async () => {
    try {
      if (srcKind === 'custom') {
        await setInferenceSource({ kind: 'custom', host: customHost, model: customModel, engine: customEngine, apiKey: customKey || undefined });
      } else {
        await setInferenceSource({ kind: 'ollama' });
      }
      setSrcMsg('Saved — restart the app to apply.');
    } catch (e: any) {
      setSrcMsg(e?.message ?? 'Failed to save.');
    }
  }, [srcKind, customHost, customModel, customEngine, customKey]);

  const refreshMemoryStatus = useCallback(async () => {
    const requestId = ++memoryRequestId.current;
    setMemoryStatus({ kind: 'loading' });
    try {
      const stats = await getMemoryStats();
      if (requestId === memoryRequestId.current) {
        setMemoryStatus({ kind: 'ready', stats });
      }
    } catch (error) {
      if (requestId === memoryRequestId.current) {
        setMemoryStatus({
          kind: 'error',
          message: error instanceof Error ? error.message : String(error),
        });
      }
    }
  }, []);

  useEffect(() => {
    void refreshMemoryStatus();
    const onFocus = () => { void refreshMemoryStatus(); };
    window.addEventListener('focus', onFocus);
    return () => {
      window.removeEventListener('focus', onFocus);
      ++memoryRequestId.current;
    };
  }, [refreshMemoryStatus, settings.apiUrl]);

  // WalmAI voice control: poll conversation/wake status while the Speech tab
  // is open; engines + hotkey load once per open.
  useEffect(() => {
    if (category !== 'speech') return;
    let alive = true;
    const loadEngines = () => {
      fetchVoiceEngines().then((e) => { if (alive) setEngines(e); }).catch(() => undefined);
      fetchHotkey().then((h) => {
        if (alive) {
          setHotkeyState(h);
          setHotkeyDraft((d) => d ?? h.combo);
        }
      }).catch(() => undefined);
      fetchVisionCameras().then((c) => { if (alive) setCamScan(c); }).catch(() => undefined);
    };
    const loadLive = () => {
      fetchConversationStatus().then((c) => { if (alive) setConv(c); }).catch(() => undefined);
      fetchWakeStatus().then((w) => { if (alive) setWake(w); }).catch(() => undefined);
      fetchVoiceDevices().then((d) => { if (alive) setDevices(d); }).catch(() => undefined);
    };
    loadEngines();
    loadLive();
    const id = setInterval(loadLive, 2500);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [category]);

  // ---- WalmAI voice control handlers ------------------------------------
  const refreshEngines = useCallback(() => {
    fetchVoiceEngines().then(setEngines).catch(() => undefined);
  }, []);

  const changeTtsBackend = useCallback(
    async (v: string) => {
      try {
        await setVoiceBackend({ tts_backend: v });
        toast.success(`TTS engine: ${v}`);
        refreshEngines();
      } catch (e: any) {
        toast.error(e?.message ?? 'Failed to change TTS engine');
      }
    },
    [refreshEngines],
  );

  const changeSttBackend = useCallback(
    async (v: string) => {
      try {
        await setVoiceBackend({ stt_backend: v });
        toast.success(`STT engine: ${v}`);
        refreshEngines();
      } catch (e: any) {
        toast.error(e?.message ?? 'Failed to change STT engine');
      }
    },
    [refreshEngines],
  );

  const saveVsUrl = useCallback(async () => {
    const url = engines?.voicestudio?.url ?? '';
    try {
      await setVoiceBackend({ voicestudio_url: url });
      toast.success('VoiceStudio URL saved');
      refreshEngines();
    } catch (e: any) {
      toast.error(e?.message ?? 'Failed to save URL');
    }
  }, [engines, refreshEngines]);

  const testVoice = useCallback(async () => {
    try {
      const res = await apiFetch('/v1/walmai/speak', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: `${aiName()} voice engine test. One two three.` }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const audio = new Audio(URL.createObjectURL(blob));
      audio.play().catch(() => undefined);
    } catch (e: any) {
      toast.error(e?.message ?? 'Voice test failed');
    }
  }, []);

  const convStart = useCallback(async () => {
    try {
      const st = await startConversation(10);
      setConv(st);
      toast.success('Conversation mode started — speak freely');
    } catch (e: any) {
      toast.error(e?.message ?? 'Conversation start failed');
    }
  }, []);

  const convStop = useCallback(async () => {
    try {
      setConv(await stopConversation());
    } catch (e: any) {
      toast.error(e?.message ?? 'Conversation stop failed');
    }
  }, []);

  const wakeToggle = useCallback(async () => {
    try {
      if (wake?.listening) setWake(await stopWakeWord());
      else setWake(await startWakeWord(wake?.active_model || 'alexa'));
    } catch (e: any) {
      toast.error(e?.message ?? 'Wake-word failed');
      fetchWakeStatus().then(setWake).catch(() => undefined);
    }
  }, [wake]);

  const saveHotkeyCombo = useCallback(async () => {
    const combo = (hotkeyDraft ?? '').trim();
    if (!combo) return;
    try {
      const st = await setHotkey(combo);
      setHotkeyState(st);
      toast.success(`Hotkey saved: ${st.combo} (desktop applies on next start)`);
    } catch (e: any) {
      toast.error(e?.message ?? 'Invalid hotkey');
    }
  }, [hotkeyDraft]);

  useEffect(() => {
    checkHealth().then(setHealthy);
    fetchSpeechHealth()
      .then((h) => setSpeechBackendAvailable(h.available))
      .catch(() => setSpeechBackendAvailable(false));
    fetchTtsHealth()
      .then((h) => setTtsBackend(h))
      .catch(() => setTtsBackend({ available: false }));
  }, []);

  const showSaved = () => {
    setSaved(true);
    setTimeout(() => setSaved(false), 1500);
  };

  const handleExport = () => {
    const data = localStorage.getItem('openjarvis-conversations') || '{}';
    const blob = new Blob([data], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `openjarvis-export-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleImport = () => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.json';
    input.onchange = (e) => {
      const file = (e.target as HTMLInputElement).files?.[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = (ev) => {
        try {
          const data = JSON.parse(ev.target?.result as string);
          if (data.version === 1) {
            localStorage.setItem('openjarvis-conversations', JSON.stringify(data));
            useAppStore.getState().loadConversations();
            showSaved();
          }
        } catch {}
      };
      reader.readAsText(file);
    };
    input.click();
  };

  const [confirmClear, setConfirmClear] = useState(false);
  const handleClear = () => {
    if (!confirmClear) {
      setConfirmClear(true);
      setTimeout(() => setConfirmClear(false), 3000);
      return;
    }
    localStorage.removeItem('openjarvis-conversations');
    useAppStore.getState().loadConversations();
    setConfirmClear(false);
    showSaved();
  };

  const activeCategory = CATEGORIES.find((c) => c.id === category) ?? CATEGORIES[0];

  return (
    <div className="flex-1 flex min-h-0">
      {/* Master: category list (desktop) */}
      <nav
        className="hidden md:flex flex-col gap-0.5 w-48 shrink-0 overflow-y-auto py-4 px-2"
        style={{ borderRight: '1px solid var(--color-border)' }}
        aria-label="Settings categories"
      >
        {CATEGORIES.map((c) => {
          const isActive = c.id === category;
          return (
            <button
              key={c.id}
              onClick={() => setCategory(c.id)}
              className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm text-left transition-colors cursor-pointer"
              style={{
                background: isActive ? 'var(--color-bg-secondary)' : 'transparent',
                color: isActive ? 'var(--color-text)' : 'var(--color-text-secondary)',
                fontWeight: isActive ? 600 : 400,
              }}
              aria-current={isActive ? 'page' : undefined}
            >
              <c.icon size={15} style={{ color: isActive ? 'var(--color-accent)' : 'var(--color-text-tertiary)' }} />
              {c.label}
            </button>
          );
        })}
      </nav>

      {/* Detail pane */}
      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        {/* Master: category tabs (mobile) */}
        <div
          className="md:hidden flex gap-1 overflow-x-auto px-3 py-2 shrink-0"
          style={{ borderBottom: '1px solid var(--color-border)' }}
          role="tablist"
          aria-label="Settings categories"
        >
          {CATEGORIES.map((c) => {
            const isActive = c.id === category;
            return (
              <button
                key={c.id}
                onClick={() => setCategory(c.id)}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs whitespace-nowrap transition-colors cursor-pointer"
                style={{
                  background: isActive ? 'var(--color-bg-secondary)' : 'transparent',
                  color: isActive ? 'var(--color-text)' : 'var(--color-text-tertiary)',
                  border: `1px solid ${isActive ? 'var(--color-border)' : 'transparent'}`,
                  fontWeight: isActive ? 600 : 400,
                }}
                role="tab"
                aria-selected={isActive}
              >
                <c.icon size={13} />
                {c.label}
              </button>
            );
          })}
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-10">
          <div className="max-w-2xl mx-auto">
            <header className="mb-6">
              <div className="flex items-center justify-between gap-3">
                <h1 className="text-lg font-semibold" style={{ color: 'var(--color-text)' }}>
                  Settings
                </h1>
                {saved && (
                  <span className="flex items-center gap-1 text-xs px-2 py-1 rounded-full" style={{
                    background: 'var(--color-accent-subtle)',
                    color: 'var(--color-success)',
                  }}>
                    <Check size={12} /> Saved
                  </span>
                )}
              </div>
              <p className="text-sm mt-2 max-w-2xl" style={{ color: 'var(--color-text-secondary)' }}>
                {activeCategory.label} — WalmAI preferences for this device.
              </p>
            </header>

            <div className="flex flex-col gap-4">
          {/* Identity */}
          {category === 'identity' && <IdentityPanel />}

          {/* Appearance */}
          {category === 'appearance' && (
          <>
          <Section title="Appearance">
            <SettingRow label="Theme" description="Choose how WalmAI looks">
              <div className="flex gap-1 p-0.5 rounded-lg" style={{ background: 'var(--color-bg-secondary)' }}>
                {themeOptions.map((opt) => {
                  const isActive = settings.theme === opt.value;
                  return (
                    <button
                      key={opt.value}
                      onClick={() => { updateSettings({ theme: opt.value }); showSaved(); }}
                      className="flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors cursor-pointer"
                      style={{
                        background: isActive ? 'var(--color-surface)' : 'transparent',
                        color: isActive ? 'var(--color-text)' : 'var(--color-text-tertiary)',
                        boxShadow: isActive ? 'var(--shadow-sm)' : 'none',
                      }}
                    >
                      <opt.icon size={14} />
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </SettingRow>
            <SettingRow label="Font size">
              <select
                value={settings.fontSize}
                onChange={(e) => { updateSettings({ fontSize: e.target.value as any }); showSaved(); }}
                className="text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer"
                style={{
                  background: 'var(--color-bg-secondary)',
                  color: 'var(--color-text)',
                  border: '1px solid var(--color-border)',
                }}
              >
                <option value="small">Small</option>
                <option value="default">Default</option>
                <option value="large">Large</option>
              </select>
            </SettingRow>
            <SettingRow
              label="Time zone"
              description={`Dates and times in answers use this zone. Now: ${resolveTimeZone(settings.timeZone)} (${utcOffsetLabel(resolveTimeZone(settings.timeZone))})`}
            >
              <select
                aria-label="Time zone"
                value={settings.timeZone}
                onChange={(e) => { updateSettings({ timeZone: e.target.value }); showSaved(); }}
                className="text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer max-w-[14rem]"
                style={{
                  background: 'var(--color-bg-secondary)',
                  color: 'var(--color-text)',
                  border: '1px solid var(--color-border)',
                }}
              >
                <option value="">Automatic ({deviceTimeZone()})</option>
                {timeZones.map((zone) => (
                  <option key={zone} value={zone}>{zone}</option>
                ))}
              </select>
            </SettingRow>
          </Section>
          </>
          )}

          {/* Connection */}
          {category === 'connection' && (
          <>
          <Section title="Connection">
            <SettingRow label="Server status" description={serverInfo ? `${serverInfo.engine} / ${serverInfo.model}` : 'Not connected'}>
              <div className="flex items-center gap-2">
                <span
                  className="w-2 h-2 rounded-full"
                  style={{ background: healthy === true ? 'var(--color-success)' : healthy === false ? 'var(--color-error)' : 'var(--color-text-tertiary)' }}
                />
                <span className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>
                  {healthy === true ? 'Connected' : healthy === false ? 'Disconnected' : 'Checking...'}
                </span>
              </div>
            </SettingRow>
            <SettingRow label="API URL" description="Set if backend runs on a different port or host">
              <input
                type="text"
                value={settings.apiUrl}
                onChange={(e) => { updateSettings({ apiUrl: e.target.value }); showSaved(); }}
                placeholder="http://localhost:8000"
                className="text-sm px-3 py-1.5 rounded-lg outline-none w-56"
                style={{
                  background: 'var(--color-bg-secondary)',
                  color: 'var(--color-text)',
                  border: '1px solid var(--color-border)',
                }}
              />
            </SettingRow>
            <SettingRow label="API key" description="Required only if the server was started with an API key">
              <input
                type="password"
                value={settings.apiKey}
                onChange={(e) => { updateSettings({ apiKey: e.target.value }); showSaved(); }}
                placeholder="OPENJARVIS_API_KEY"
                autoComplete="off"
                className="text-sm px-3 py-1.5 rounded-lg outline-none w-56"
                style={{
                  background: 'var(--color-bg-secondary)',
                  color: 'var(--color-text)',
                  border: '1px solid var(--color-border)',
                }}
              />
            </SettingRow>
          </Section>
          </>
          )}

          {/* Inference source */}
          {category === 'inference' && (
          <>
          <Section title="Inference source">
            <SettingRow label="Source" description="Where the app runs models. Applies after restart.">
              <select
                value={srcKind}
                onChange={(e) => { setSrcKind(e.target.value as InferenceSource['kind']); setSrcMsg(''); }}
                className="text-sm px-3 py-1.5 rounded-lg outline-none w-56"
                style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
              >
                <option value="ollama">Bundled Ollama (default)</option>
                <option value="custom">Custom OpenAI-compatible server</option>
              </select>
            </SettingRow>
            {srcKind === 'custom' && (
              <>
                <SettingRow label="Server URL" description="e.g. LM Studio: http://localhost:1234/v1">
                  <input type="text" value={customHost} onChange={(e) => { setCustomHost(e.target.value); setSrcMsg(''); }} placeholder="http://localhost:1234/v1"
                    className="text-sm px-3 py-1.5 rounded-lg outline-none w-56"
                    style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }} />
                </SettingRow>
                <SettingRow label="Model" description="Model id served by your endpoint">
                  <input type="text" value={customModel} onChange={(e) => { setCustomModel(e.target.value); setSrcMsg(''); }} placeholder="qwen2.5-7b-instruct"
                    className="text-sm px-3 py-1.5 rounded-lg outline-none w-56"
                    style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }} />
                </SettingRow>
                <SettingRow label="Server type" description="OpenAI-compatible engine">
                  <select value={customEngine} onChange={(e) => { setCustomEngine(e.target.value); setSrcMsg(''); }}
                    className="text-sm px-3 py-1.5 rounded-lg outline-none w-56"
                    style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}>
                    <option value="lmstudio">LM Studio</option>
                    <option value="vllm">vLLM</option>
                    <option value="sglang">SGLang</option>
                    <option value="llamacpp">llama.cpp</option>
                    <option value="mlx">MLX</option>
                  </select>
                </SettingRow>
                <SettingRow label="API key (optional)" description="Only if your server requires one">
                  <input type="password" value={customKey} onChange={(e) => { setCustomKey(e.target.value); setSrcMsg(''); }} placeholder="leave blank if none"
                    className="text-sm px-3 py-1.5 rounded-lg outline-none w-56"
                    style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }} />
                </SettingRow>
              </>
            )}
            <SettingRow label="" description={srcMsg}>
              <button onClick={saveSource}
                className="text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer"
                style={{ background: 'var(--color-accent, var(--color-bg-tertiary))', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}>
                Save inference source
              </button>
            </SettingRow>
          </Section>

          {/* Custom llama.cpp endpoint (WalmAI-owned, all platforms) */}
          <Section title="Custom llama.cpp endpoint">
            <LlamaCppEndpoint />
          </Section>

          {/* Provider / model preference — the authoritative engine choice */}
          <Section title="Provider & model">
            <ProviderModelPanel />
          </Section>
          </>
          )}

          {/* System access (opt-in, audited OS control) */}
          {category === 'system' && (
          <Section title="System access">
            <SystemAccessPanel />
          </Section>
          )}

          {/* Models */}
          {category === 'models' && (
          <>
          <Section title="Models">
            <SettingRow label="Local models (Ollama)" description="Models available for local inference">
              <OllamaModelList />
            </SettingRow>
            <div className="text-xs mt-2 px-1" style={{ color: 'var(--color-text-tertiary)' }}>
              Run <code className="px-1 py-0.5 rounded text-[11px]" style={{ background: 'var(--color-bg-tertiary)' }}>ollama pull &lt;model-name&gt;</code> in your terminal to add more models
            </div>
            <SettingRow label="Cloud providers" description="Green dot means API key is configured">
              <div className="flex flex-wrap gap-3">
                <CloudProviderStatus label="OpenAI" keyName="OPENAI_API_KEY" />
                <CloudProviderStatus label="Anthropic" keyName="ANTHROPIC_API_KEY" />
                <CloudProviderStatus label="Google" keyName="GEMINI_API_KEY" />
                <CloudProviderStatus label="OpenRouter" keyName="OPENROUTER_API_KEY" />
                <CloudProviderStatus label="Atlas Cloud" keyName="ATLASCLOUD_API_KEY" />
              </div>
            </SettingRow>
          </Section>

          {/* API Keys */}
          <Section title="API Keys">
            <SettingRow label="OpenAI" description="GPT-4, GPT-3.5, etc.">
              <ApiKeyInput keyName="OPENAI_API_KEY" placeholder="sk-..." />
            </SettingRow>
            <SettingRow label="Anthropic" description="Claude models">
              <ApiKeyInput keyName="ANTHROPIC_API_KEY" placeholder="sk-ant-..." />
            </SettingRow>
            <SettingRow label="Google" description="Gemini models">
              <ApiKeyInput keyName="GEMINI_API_KEY" placeholder="AI..." />
            </SettingRow>
            <SettingRow label="OpenRouter" description="Multi-provider routing">
              <ApiKeyInput keyName="OPENROUTER_API_KEY" placeholder="sk-or-..." />
            </SettingRow>
            <SettingRow label="Atlas Cloud" description="Models routed through Atlas Cloud">
              <ApiKeyInput keyName="ATLASCLOUD_API_KEY" placeholder="Atlas Cloud API key" />
            </SettingRow>
          </Section>

          {/* Tools */}
          <Section title="Tools">
            <SettingRow label="Web Search" description="Tavily key for web search tool">
              <ApiKeyInput keyName="TAVILY_API_KEY" placeholder="tvly-..." toolName="web_search" />
            </SettingRow>
          </Section>
          </>
          )}

          {/* Memory */}
          {category === 'memory' && (
          <>
          <Section title="Memory">
            <MemoryStatusRow status={memoryStatus} onRetry={() => { void refreshMemoryStatus(); }} />
            <SettingRow label="Use memory context" description="Automatically inject relevant memories into conversations">
              <button
                onClick={() => {
                  const next = !memoryEnabled;
                  setMemoryEnabled(next);
                  try { localStorage.setItem('openjarvis-memory-enabled', String(next)); } catch {}
                  showSaved();
                }}
                className="relative w-11 h-6 rounded-full transition-colors cursor-pointer"
                style={{
                  background: memoryEnabled ? 'var(--color-accent)' : 'var(--color-bg-tertiary)',
                }}
              >
                <span
                  className="absolute top-0.5 left-0.5 w-5 h-5 rounded-full transition-transform bg-white"
                  style={{
                    transform: memoryEnabled ? 'translateX(20px)' : 'translateX(0)',
                    boxShadow: '0 1px 3px rgba(0,0,0,0.2)',
                  }}
                />
              </button>
            </SettingRow>
            <SettingRow label="Memory backend" description="Which retrieval engine to use">
              <select
                value={memoryBackend}
                onChange={(e) => {
                  setMemoryBackend(e.target.value);
                  try { localStorage.setItem('openjarvis-memory-backend', e.target.value); } catch {}
                  showSaved();
                }}
                className="text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer"
                style={{
                  background: 'var(--color-bg-secondary)',
                  color: 'var(--color-text)',
                  border: '1px solid var(--color-border)',
                }}
              >
                <option value="sqlite">sqlite</option>
                <option value="faiss">faiss</option>
                <option value="bm25">bm25</option>
                <option value="colbert">colbert</option>
                <option value="hybrid">hybrid</option>
              </select>
            </SettingRow>
            <SettingRow label="Results to inject" description={`${memoryTopK}`}>
              <input
                type="range"
                min="1"
                max="20"
                step="1"
                value={memoryTopK}
                onChange={(e) => {
                  const v = parseInt(e.target.value);
                  setMemoryTopK(v);
                  try { localStorage.setItem('openjarvis-memory-top-k', String(v)); } catch {}
                  showSaved();
                }}
                className="w-32 cursor-pointer accent-[var(--color-accent)]"
              />
            </SettingRow>
            <SettingRow label="Min relevance score" description={`${memoryMinScore}`}>
              <input
                type="range"
                min="0"
                max="1"
                step="0.05"
                value={memoryMinScore}
                onChange={(e) => {
                  const v = parseFloat(e.target.value);
                  setMemoryMinScore(v);
                  try { localStorage.setItem('openjarvis-memory-min-score', String(v)); } catch {}
                  showSaved();
                }}
                className="w-32 cursor-pointer accent-[var(--color-accent)]"
              />
            </SettingRow>
            <SettingRow label="Max context tokens" description={`${memoryMaxTokens}`}>
              <input
                type="range"
                min="256"
                max="8192"
                step="256"
                value={memoryMaxTokens}
                onChange={(e) => {
                  const v = parseInt(e.target.value);
                  setMemoryMaxTokens(v);
                  try { localStorage.setItem('openjarvis-memory-max-tokens', String(v)); } catch {}
                  showSaved();
                }}
                className="w-32 cursor-pointer accent-[var(--color-accent)]"
              />
            </SettingRow>
          </Section>
          </>
          )}

          {/* Model defaults */}
          {category === 'inference' && (
          <Section title="Model Defaults">
            <SettingRow label="Temperature" description={`${settings.temperature}`}>
              <input
                type="range"
                min="0"
                max="2"
                step="0.1"
                value={settings.temperature}
                onChange={(e) => { updateSettings({ temperature: parseFloat(e.target.value) }); showSaved(); }}
                className="w-32 cursor-pointer accent-[var(--color-accent)]"
              />
            </SettingRow>
            <SettingRow label="Max tokens" description={`${settings.maxTokens}`}>
              <input
                type="range"
                min="256"
                max="32768"
                step="256"
                value={settings.maxTokens}
                onChange={(e) => { updateSettings({ maxTokens: parseInt(e.target.value) }); showSaved(); }}
                className="w-32 cursor-pointer accent-[var(--color-accent)]"
              />
            </SettingRow>
          </Section>
          )}

          {/* Speech */}
          {category === 'speech' && (
          <>
          <Section title="Speech">
            <SettingRow label="Hardware" description="Real device state — nothing simulated; plug a mic/camera in and it shows up live">
              <div className="flex items-center gap-2 flex-wrap">
                <span
                  className="flex items-center gap-1.5 px-2 py-1 rounded-lg text-xs"
                  style={{ border: '1px solid var(--color-border)', color: 'var(--color-text-secondary)' }}
                  title={devices?.default_input ? `Default input: ${devices.default_input}` : devices?.error ?? 'checking…'}
                >
                  <span className="w-1.5 h-1.5 rounded-full" style={{ background: devices ? (devices.has_input ? 'var(--color-success)' : 'var(--color-text-tertiary)') : 'var(--color-border)' }} />
                  {devices ? (devices.has_input ? `${devices.inputs.length} mic input${devices.inputs.length === 1 ? '' : 's'}` : 'no microphone — voice input unavailable') : 'checking…'}
                </span>
                <span
                  className="flex items-center gap-1.5 px-2 py-1 rounded-lg text-xs"
                  style={{ border: '1px solid var(--color-border)', color: 'var(--color-text-secondary)' }}
                >
                  <span className="w-1.5 h-1.5 rounded-full" style={{ background: devices ? (devices.has_output ? 'var(--color-success)' : 'var(--color-text-tertiary)') : 'var(--color-border)' }} />
                  {devices ? `${devices.outputs.length} speaker output${devices.outputs.length === 1 ? '' : 's'}` : 'checking…'}
                </span>
                <span
                  className="flex items-center gap-1.5 px-2 py-1 rounded-lg text-xs"
                  style={{ border: '1px solid var(--color-border)', color: 'var(--color-text-secondary)' }}
                  title={camScan && camScan.cameras.length ? `Camera indices: ${camScan.cameras.join(', ')}` : 'no camera found on indices 0-3'}
                >
                  <span className="w-1.5 h-1.5 rounded-full" style={{ background: camScan ? (camScan.count > 0 ? 'var(--color-success)' : 'var(--color-text-tertiary)') : 'var(--color-border)' }} />
                  {camScan ? (camScan.count > 0 ? `${camScan.count} camera${camScan.count === 1 ? '' : 's'}` : 'no camera') : 'scanning…'}
                </span>
              </div>
            </SettingRow>
            <SettingRow label="Speech-to-Text" description="Enable microphone input for voice dictation">
              <button
                onClick={() => { updateSettings({ speechEnabled: !settings.speechEnabled }); showSaved(); }}
                className="relative w-11 h-6 rounded-full transition-colors cursor-pointer"
                style={{
                  background: settings.speechEnabled ? 'var(--color-accent)' : 'var(--color-bg-tertiary)',
                }}
              >
                <span
                  className="absolute top-0.5 left-0.5 w-5 h-5 rounded-full transition-transform bg-white"
                  style={{
                    transform: settings.speechEnabled ? 'translateX(20px)' : 'translateX(0)',
                    boxShadow: '0 1px 3px rgba(0,0,0,0.2)',
                  }}
                />
              </button>
            </SettingRow>
            <SettingRow label="Text-to-Speech" description="Show a read-aloud button on assistant replies">
              <button
                onClick={() => { updateSettings({ voiceOutputEnabled: !settings.voiceOutputEnabled }); showSaved(); }}
                className="relative w-11 h-6 rounded-full transition-colors cursor-pointer"
                style={{
                  background: settings.voiceOutputEnabled ? 'var(--color-accent)' : 'var(--color-bg-tertiary)',
                }}
              >
                <span
                  className="absolute top-0.5 left-0.5 w-5 h-5 rounded-full transition-transform bg-white"
                  style={{
                    transform: settings.voiceOutputEnabled ? 'translateX(20px)' : 'translateX(0)',
                    boxShadow: '0 1px 3px rgba(0,0,0,0.2)',
                  }}
                />
              </button>
            </SettingRow>
            <SettingRow label="Speak replies automatically" description="Read every assistant reply aloud as soon as it finishes">
              <button
                onClick={() => { updateSettings({ voiceAutoplay: !settings.voiceAutoplay }); showSaved(); }}
                disabled={!settings.voiceOutputEnabled}
                className="relative w-11 h-6 rounded-full transition-colors cursor-pointer"
                style={{
                  background: settings.voiceAutoplay && settings.voiceOutputEnabled ? 'var(--color-accent)' : 'var(--color-bg-tertiary)',
                  opacity: settings.voiceOutputEnabled ? 1 : 0.4,
                  cursor: settings.voiceOutputEnabled ? 'pointer' : 'default',
                }}
              >
                <span
                  className="absolute top-0.5 left-0.5 w-5 h-5 rounded-full transition-transform bg-white"
                  style={{
                    transform: settings.voiceAutoplay && settings.voiceOutputEnabled ? 'translateX(20px)' : 'translateX(0)',
                    boxShadow: '0 1px 3px rgba(0,0,0,0.2)',
                  }}
                />
              </button>
            </SettingRow>
            <SettingRow label="Voice" description="Backend and voice used for spoken replies">
              <div className="flex items-center gap-2">
                <span
                  className="w-2 h-2 rounded-full"
                  style={{
                    background: ttsBackend?.available ? 'var(--color-success)' : 'var(--color-text-tertiary)',
                  }}
                />
                <span className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>
                  {ttsBackend === null ? 'Checking...'
                    : ttsBackend.available ? `${ttsBackend.backend}${ttsBackend.voice_id ? ` / ${ttsBackend.voice_id}` : ''}`
                    : 'Not configured'}
                </span>
              </div>
            </SettingRow>
            <SettingRow label="Backend status" description="Requires Whisper, Deepgram, or another speech backend">
              <div className="flex items-center gap-2">
                <span
                  className="w-2 h-2 rounded-full"
                  style={{
                    background: speechBackendAvailable === true ? 'var(--color-success)'
                      : speechBackendAvailable === false ? 'var(--color-text-tertiary)'
                      : 'var(--color-text-tertiary)',
                  }}
                />
                <span className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>
                  {speechBackendAvailable === null ? 'Checking...'
                    : speechBackendAvailable ? 'Available'
                    : 'Not configured'}
                </span>
              </div>
            </SettingRow>
            {!speechBackendAvailable && speechBackendAvailable !== null && (
              <div className="text-xs mt-2 px-1" style={{ color: 'var(--color-text-tertiary)' }}>
                Set up a speech backend to use voice input.
                See the <a href="https://codeWithNitish01.github.io/OpenUltron/user-guide/tools/" target="_blank" rel="noopener noreferrer" style={{ color: 'var(--color-accent)' }}>documentation</a> for details.
              </div>
            )}
          </Section>

          <Section title="Voice engines">
            <SettingRow label="Text-to-speech engine" description="edge = online neural · voicestudio = local low-latency service · auto = local first, edge fallback">
              <select
                aria-label="TTS engine"
                value={engines?.tts_backend ?? ''}
                onChange={(e) => changeTtsBackend(e.target.value)}
                className="text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer"
                style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
              >
                {(engines?.tts_options ?? ['edge', 'voicestudio', 'auto']).map((b) => (
                  <option key={b} value={b}>{b}</option>
                ))}
              </select>
            </SettingRow>
            <SettingRow label="Speech-to-text engine" description="faster-whisper = built-in local · voicestudio = external service">
              <select
                aria-label="STT engine"
                value={engines?.stt_backend ?? ''}
                onChange={(e) => changeSttBackend(e.target.value)}
                className="text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer"
                style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
              >
                {(engines?.stt_options ?? ['faster-whisper', 'voicestudio']).map((b) => (
                  <option key={b} value={b}>{b}</option>
                ))}
              </select>
            </SettingRow>
            <SettingRow label="VoiceStudio service" description={engines?.voicestudio?.reachable ? `reachable · TTS: ${engines.voicestudio.tts_active ?? '?'} · ASR: ${engines.voicestudio.asr_active ?? '?'}` : engines?.voicestudio?.error ? `not reachable: ${engines.voicestudio.error}` : 'checking…'}>
              <div className="flex items-center gap-2">
                <span
                  className="w-2 h-2 rounded-full shrink-0"
                  style={{ background: engines?.voicestudio?.reachable ? 'var(--color-success)' : 'var(--color-text-tertiary)' }}
                />
                <input
                  aria-label="VoiceStudio URL"
                  value={engines?.voicestudio?.url ?? ''}
                  onChange={(e) => setEngines((cur) => cur ? { ...cur, voicestudio: { ...cur.voicestudio, url: e.target.value } } : cur)}
                  className="text-xs px-2 py-1 rounded-lg outline-none w-44"
                  style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
                />
                <button onClick={saveVsUrl} className="text-xs px-2 py-1 rounded-lg cursor-pointer" style={{ border: '1px solid var(--color-border)', color: 'var(--color-text-secondary)' }}>
                  Save
                </button>
                <button onClick={testVoice} className="text-xs px-2 py-1 rounded-lg cursor-pointer" style={{ background: 'var(--color-accent)', color: '#fff' }}>
                  Test voice
                </button>
              </div>
            </SettingRow>
          </Section>

          <Section title="Conversation mode">
            <SettingRow
              label="Server-driven voice loop"
              description={
                conv?.running
                  ? `listening · ${conv.turns} turn${conv.turns === 1 ? '' : 's'} · say “goodbye” or “stop conversation” to end`
                  : conv?.stopped_reason
                    ? `stopped: ${conv.stopped_reason}${conv.error ? ` · last error: ${conv.error}` : ''}`
                    : 'off — the server listens, answers and speaks, turn after turn'
              }
            >
              <div className="flex items-center gap-2">
                {conv?.running ? (
                  <button onClick={convStop} className="text-xs px-3 py-1.5 rounded-lg cursor-pointer" style={{ background: 'var(--color-danger, #e0763a)', color: '#fff' }}>
                    Stop
                  </button>
                ) : (
                  <button onClick={convStart} className="text-xs px-3 py-1.5 rounded-lg cursor-pointer" style={{ background: 'var(--color-accent)', color: '#fff' }}>
                    Start
                  </button>
                )}
                <span className="w-2 h-2 rounded-full" style={{ background: conv?.running ? 'var(--color-success)' : 'var(--color-text-tertiary)' }} />
              </div>
            </SettingRow>
            {conv && conv.recent.length > 0 && (
              <div className="mt-3 flex flex-col gap-1">
                {conv.recent.slice(-4).map((t, i) => (
                  <div key={i} className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                    <span style={{ color: 'var(--color-text-secondary)' }}>you:</span> {t.user}
                    {t.reply ? <span> · <span style={{ color: 'var(--color-accent)' }}>{aiName()}:</span> {t.reply.slice(0, 120)}</span> : null}
                  </div>
                ))}
              </div>
            )}
          </Section>

          <Section title="Wake word & hotkey">
            <SettingRow
              label="Offline wake word (openwakeword)"
              description={
                wake
                  ? wake.listening
                    ? `listening for “${wake.active_model}” · ${wake.detections} detection${wake.detections === 1 ? '' : 's'}${wake.error ? ` · ${wake.error}` : ''}`
                    : wake.error
                      ? `not listening: ${wake.error}`
                      : wake.available
                        ? 'installed — start to listen offline'
                        : 'openwakeword not installed'
                  : 'checking…'
              }
            >
              <div className="flex items-center gap-2">
                <select
                  aria-label="Wake-word model"
                  value={wake?.active_model?.replace(/_v0\.1\.onnx$/, '') || 'alexa'}
                  onChange={(e) => setWake((cur) => cur ? { ...cur, active_model: e.target.value } : cur)}
                  disabled={wake?.listening || !wake?.available}
                  className="text-xs px-2 py-1 rounded-lg outline-none cursor-pointer disabled:opacity-50"
                  style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
                >
                  {(wake?.models ?? ['alexa']).map((m) => (
                    <option key={m} value={m}>{m}</option>
                  ))}
                </select>
                <button
                  onClick={wakeToggle}
                  disabled={!wake?.available}
                  className="text-xs px-3 py-1.5 rounded-lg cursor-pointer disabled:opacity-40"
                  style={{ background: wake?.listening ? 'var(--color-danger, #e0763a)' : 'var(--color-accent)', color: '#fff' }}
                >
                  {wake?.listening ? 'Stop' : 'Start'}
                </button>
              </div>
            </SettingRow>
            <SettingRow
              label="Global activate hotkey"
              description={
                hotkey
                  ? `${hotkey.combo}${hotkey.running ? ' · listening in the API process' : ''} · default ${hotkey.default} · pynput syntax, e.g. <ctrl>+<alt>+f12`
                  : 'checking…'
              }
            >
              <div className="flex items-center gap-2">
                <input
                  aria-label="Hotkey combo"
                  value={hotkeyDraft ?? ''}
                  onChange={(e) => setHotkeyDraft(e.target.value)}
                  className="text-xs px-2 py-1 rounded-lg outline-none w-40 font-mono"
                  style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
                />
                <button
                  onClick={saveHotkeyCombo}
                  disabled={!hotkeyDraft?.trim() || hotkeyDraft.trim() === hotkey?.combo}
                  className="text-xs px-3 py-1.5 rounded-lg cursor-pointer disabled:opacity-40"
                  style={{ background: 'var(--color-accent)', color: '#fff' }}
                >
                  Save
                </button>
              </div>
            </SettingRow>
          </Section>
          </>
          )}

          {/* Data */}
          {category === 'data' && (
          <>
          <Section title="Data">
            <SettingRow label="Conversations" description={`${conversations.length} stored locally`}>
              <div className="flex gap-2">
                <button
                  onClick={handleExport}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors cursor-pointer"
                  style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text-secondary)', border: '1px solid var(--color-border)' }}
                  onMouseEnter={(e) => (e.currentTarget.style.background = 'var(--color-bg-tertiary)')}
                  onMouseLeave={(e) => (e.currentTarget.style.background = 'var(--color-bg-secondary)')}
                >
                  <Download size={12} /> Export
                </button>
                <button
                  onClick={handleImport}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors cursor-pointer"
                  style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text-secondary)', border: '1px solid var(--color-border)' }}
                  onMouseEnter={(e) => (e.currentTarget.style.background = 'var(--color-bg-tertiary)')}
                  onMouseLeave={(e) => (e.currentTarget.style.background = 'var(--color-bg-secondary)')}
                >
                  <Upload size={12} /> Import
                </button>
              </div>
            </SettingRow>
            <SettingRow label="Clear all data" description="Permanently delete all conversations">
              <button
                onClick={handleClear}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors cursor-pointer"
                style={{
                  color: confirmClear ? 'white' : 'var(--color-error)',
                  background: confirmClear ? 'var(--color-error)' : 'transparent',
                  border: '1px solid var(--color-error)',
                }}
                onMouseEnter={(e) => { if (!confirmClear) e.currentTarget.style.background = 'rgba(220,38,38,0.1)'; }}
                onMouseLeave={(e) => { if (!confirmClear) e.currentTarget.style.background = 'transparent'; }}
              >
                <Trash2 size={12} /> {confirmClear ? 'Click again to confirm' : 'Clear'}
              </button>
            </SettingRow>
          </Section>

          {/* Updates */}
          <Section title="Updates">
            <SettingRow label="Auto-update" description="Check for new desktop builds automatically every 30 minutes">
              <button
                onClick={() => handleAutoUpdateToggle(!autoUpdateEnabled)}
                className="relative inline-flex h-5 w-9 items-center rounded-full transition-colors"
                style={{ background: autoUpdateEnabled ? 'var(--color-accent)' : 'var(--color-bg-tertiary)', border: '1px solid var(--color-border)' }}
              >
                <span
                  className="inline-block h-3.5 w-3.5 rounded-full transition-transform"
                  style={{
                    background: 'white',
                    transform: autoUpdateEnabled ? 'translateX(18px)' : 'translateX(2px)',
                  }}
                />
              </button>
            </SettingRow>
            <SettingRow label="Check for updates" description="Manually check for a new version right now">
              <button
                onClick={handleCheckNow}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors"
                style={{ background: 'var(--color-bg-tertiary)', border: '1px solid var(--color-border)', color: 'var(--color-text)', cursor: 'pointer' }}
                disabled={updateCheckState === 'checking'}
              >
                <RefreshCw size={12} className={updateCheckState === 'checking' ? 'animate-spin' : ''} />
                {updateCheckState === 'checking' && 'Checking...'}
                {updateCheckState === 'available' && 'Update available — see banner above'}
                {updateCheckState === 'latest' && 'Already up to date'}
                {updateCheckState === 'idle' && 'Check now'}
              </button>
            </SettingRow>
          </Section>
          </>
          )}

          {/* About */}
          {category === 'about' && (
          <Section title="About">
            <div className="text-sm" style={{ color: 'var(--color-text-secondary)' }}>
              <p className="mb-2">
                <span className="font-semibold" style={{ color: 'var(--color-text)' }}>{aiName()}</span> — WalmAI: your personal AI, on your devices, named by you.
              </p>
              <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                WalmAI is built on open-source components (Apache-2.0) — see ATTRIBUTION.md.
              </p>
              <div className="flex gap-3 mt-3 text-xs">
                <a
                  href="https://openjarvis.stanford.edu/"
                  target="_blank"
                  rel="noopener noreferrer"
                  style={{ color: 'var(--color-accent)' }}
                >
                  Project site
                </a>
                <a
                  href="https://codeWithNitish01.github.io/OpenUltron/"
                  target="_blank"
                  rel="noopener noreferrer"
                  style={{ color: 'var(--color-accent)' }}
                >
                  Documentation
                </a>
              </div>
            </div>
          </Section>
          )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
