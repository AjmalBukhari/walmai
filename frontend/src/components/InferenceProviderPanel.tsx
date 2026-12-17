/**
 * InferenceProviderPanel — the professional provider picker for Settings →
 * Models & Keys. One dropdown for every provider WalmAI can route to:
 *
 *  - Cloud APIs: OpenAI, Anthropic, Google Gemini, OpenRouter (API key)
 *  - Local engines: every engine registered in OpenJarvis (Ollama,
 *    llama.cpp, LM Studio, vLLM, SGLang, MLX, exo, …) — URL + optional key
 *
 * Per-provider fields adapt to what the provider actually needs, and the
 * "Test connection" button performs a REAL network check server-side
 * (models listed, latency measured, or the honest error).
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import { Loader2, PlugZap, Save, ShieldAlert } from 'lucide-react';
import { toast } from 'sonner';
import { fetchLiveModels, fetchProvider, setProvider, testProvider, type ProviderTestResult } from '../lib/automation';

interface ProviderSpec {
  id: string;
  label: string;
  group: 'cloud' | 'local';
  /** What this provider needs: key / url / model fields. */
  needsKey: boolean;
  keyRequired: boolean;
  needsUrl: boolean;
  urlPlaceholder?: string;
  modelPlaceholder?: string;
  note?: string;
}

const CLOUD_PROVIDERS: ProviderSpec[] = [
  {
    id: 'openai',
    label: 'OpenAI',
    group: 'cloud',
    needsKey: true,
    keyRequired: true,
    needsUrl: false,
    modelPlaceholder: 'gpt-5.6-sol, gpt-4o, …',
    note: 'API key from platform.openai.com. The model name decides which OpenAI model serves you.',
  },
  {
    id: 'anthropic',
    label: 'Anthropic (Claude)',
    group: 'cloud',
    needsKey: true,
    keyRequired: true,
    needsUrl: false,
    modelPlaceholder: 'claude-fable-5, claude-sonnet-4.5, …',
    note: 'API key from console.anthropic.com.',
  },
  {
    id: 'gemini',
    label: 'Google Gemini',
    group: 'cloud',
    needsKey: true,
    keyRequired: true,
    needsUrl: false,
    modelPlaceholder: 'gemini-3.1-pro, gemini-2.5-flash, …',
    note: 'API key from Google AI Studio.',
  },
  {
    id: 'openrouter',
    label: 'OpenRouter',
    group: 'cloud',
    needsKey: true,
    keyRequired: true,
    needsUrl: false,
    modelPlaceholder: 'openrouter/auto, openrouter/…',
    note: 'One key, hundreds of models — the model id selects the route.',
  },
  {
    id: 'atlascloud',
    label: 'Atlas Cloud',
    group: 'cloud',
    needsKey: true,
    keyRequired: true,
    needsUrl: false,
    modelPlaceholder: 'atlascloud/openai/gpt-4.1-mini, …',
    note: 'Aggregator — model ids carry the atlascloud/ prefix. API key from atlascloud.ai.',
  },
];

const LOCAL_DEFAULT_URLS: Record<string, string> = {
  ollama: 'http://localhost:11434',
  llamacpp: 'http://localhost:8080',
  lmstudio: 'http://localhost:1234',
  vllm: 'http://localhost:8000',
  sglang: 'http://localhost:30000',
  mlx: 'http://localhost:8080',
  exo: 'http://localhost:52415',
  nexa: 'http://localhost:18181',
  uzu: 'http://localhost:8000',
  lemonade: 'http://localhost:13305',
  apple_fm: 'http://localhost:8079',
  nim: 'https://integrate.api.nvidia.com/v1',
  litellm: 'http://localhost:4000',
};

const LOCAL_LABELS: Record<string, string> = {
  ollama: 'Ollama (local)',
  llamacpp: 'llama.cpp (local server)',
  lmstudio: 'LM Studio (local)',
  vllm: 'vLLM (GPU server)',
  sglang: 'SGLang (GPU server)',
  mlx: 'MLX (Apple Silicon server)',
  exo: 'exo (distributed)',
  nexa: 'Nexa (local)',
  uzu: 'Uzu (local)',
  lemonade: 'Lemonade (AMD local)',
  gemma_cpp: 'Gemma.cpp (local)',
  nim: 'NVIDIA NIM',
  litellm: 'LiteLLM (proxy)',
  apple_fm: 'Apple Foundation Models (on-device)',
  afm: 'Apple Foundation Models (on-device)',
};

function localSpec(key: string): ProviderSpec {
  const needsUrl = key in LOCAL_DEFAULT_URLS && key !== 'nim';
  return {
    id: key,
    label: LOCAL_LABELS[key] ?? key,
    group: 'local',
    needsKey: key === 'nim' || key === 'litellm',
    keyRequired: false,
    needsUrl,
    urlPlaceholder: LOCAL_DEFAULT_URLS[key],
    modelPlaceholder: 'empty = engine default model',
  };
}

const inputStyle: React.CSSProperties = {
  background: 'var(--color-bg-secondary)',
  color: 'var(--color-text)',
  border: '1px solid var(--color-border)',
  borderRadius: 8,
  padding: '0.375rem 0.625rem',
  fontSize: '0.8125rem',
  outline: 'none',
  width: 260,
};

export function InferenceProviderPanel() {
  const [provider, setProviderVal] = useState('');
  const [model, setModelVal] = useState('');
  const [baseUrl, setBaseUrl] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [keySet, setKeySet] = useState(false);
  const [engines, setEngines] = useState<string[]>([]);
  const [active, setActive] = useState<{ engine: string; model: string }>({ engine: '', model: '' });
  const [msg, setMsg] = useState('');
  const [loaded, setLoaded] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<ProviderTestResult | null>(null);
  const [models, setModels] = useState<string[]>([]);
  const [modelsHint, setModelsHint] = useState('');
  const [fetchingModels, setFetchingModels] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const s = await fetchProvider();
      setProviderVal(s.provider || '');
      setModelVal(s.model || '');
      setBaseUrl(s.base_url || '');
      setKeySet(!!s.api_key_set);
      setEngines(s.engines || []);
      setActive(s.active || { engine: '', model: '' });
    } catch {
      /* offline — keep defaults */
    } finally {
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // ---- Model dropdown: auto-fetch ---------------------------------------
  // Selection priority: the saved/typed model (if the provider really
  // serves it) → the currently ACTIVE model (the default) → first model.
  const applyModels = useCallback((list: string[], activeModel?: string) => {
    setModels(list);
    setModelVal((prev) => {
      if (prev && list.includes(prev)) return prev;
      if (activeModel && list.includes(activeModel)) return activeModel;
      return list[0] ?? '';
    });
  }, []);

  const fetchModels = useCallback(
    async (prov: string) => {
      setFetchingModels(true);
      setModelsHint('');
      try {
        const live = await fetchLiveModels();
        const provIsCloud = CLOUD_PROVIDERS.some((p) => p.id === prov);
        const matches =
          !prov || !live.engine || prov === live.engine || (provIsCloud && live.engine === 'cloud');
        if (live.ok && live.models.length > 0 && matches) {
          applyModels(live.models, live.active_model);
          return;
        }
        if (!prov) {
          setModels(live.models);
          if (live.models.length === 0) {
            setModelsHint('No models from the running engine — start it, or pick a provider.');
          }
          return;
        }
        // Picked provider is not the running engine — ask IT directly (the
        // test route falls back to the stored key for the stored provider).
        const t = await testProvider({ provider: prov, base_url: baseUrl.trim(), api_key: '' });
        if (t.ok && (t.models?.length ?? 0) > 0) {
          applyModels(t.models as string[], undefined);
        } else {
          setModels([]);
          setModelsHint(t.error || 'No models listed — start the provider or check its URL/key.');
        }
      } catch {
        setModels([]);
        setModelsHint('Could not fetch models — is the WalmAI server running?');
      } finally {
        setFetchingModels(false);
      }
    },
    [baseUrl, applyModels],
  );

  // Auto-fetch whenever the panel loads or the provider selection changes.
  useEffect(() => {
    if (!loaded) return;
    void fetchModels(provider);
  }, [loaded, provider, fetchModels]);

  const spec = useMemo<ProviderSpec | null>(() => {
    if (!provider) return null;
    const cloud = CLOUD_PROVIDERS.find((p) => p.id === provider);
    if (cloud) return cloud;
    return localSpec(provider);
  }, [provider]);

  const save = async () => {
    try {
      const res = await setProvider({
        provider: provider.trim(),
        model: model.trim(),
        base_url: baseUrl.trim(),
        api_key: apiKey.trim(),
      });
      setApiKey('');
      setKeySet(true);
      if (res.applied) {
        setMsg(`Applied — now serving via ${res.active_engine}${res.active_model ? ` · ${res.active_model}` : ''}. No restart needed.`);
        toast.success(`Applied — ${res.active_engine}${res.active_model ? ` · ${res.active_model}` : ''}`);
      } else {
        setMsg(res.apply_error || 'Saved — will apply at next start.');
        toast.warning('Saved, not applied yet');
      }
      await refresh();
      void fetchModels(provider.trim());
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Save failed');
      toast.error(err instanceof Error ? err.message : 'Save failed');
    }
  };

  const clear = async () => {
    try {
      const res = await setProvider({ provider: '', model: '', base_url: '', api_key: '' });
      setProviderVal('');
      setModelVal('');
      setBaseUrl('');
      setApiKey('');
      setKeySet(false);
      setTestResult(null);
      setMsg(
        res.applied
          ? `Auto-discovery applied — now serving via ${res.active_engine}${res.active_model ? ` · ${res.active_model}` : ''}.`
          : res.apply_error || 'Cleared — will apply at next start.',
      );
      toast.success(res.applied ? 'Auto-discovery applied' : 'Provider cleared');
      await refresh();
      void fetchModels('');
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Clear failed');
      toast.error(err instanceof Error ? err.message : 'Clear failed');
    }
  };

  const runTest = async () => {
    if (!provider) {
      setMsg('Pick a provider first.');
      return;
    }
    setTesting(true);
    setTestResult(null);
    try {
      const result = await testProvider({ provider, base_url: baseUrl.trim(), api_key: apiKey.trim() });
      setTestResult(result);
      if (result.ok) {
        toast.success(`Connected — ${result.model_count ?? 0} model(s), ${result.latency_ms ?? '?'} ms`);
      } else {
        toast.error(result.error ?? 'Connection failed');
      }
    } catch (err) {
      setTestResult({ ok: false, error: err instanceof Error ? err.message : String(err) });
      toast.error(err instanceof Error ? err.message : 'Test failed');
    } finally {
      setTesting(false);
    }
  };

  const localEngineKeys = engines.filter((e) => e !== 'cloud');

  return (
    <>
      <div className="flex items-center justify-between py-3" style={{ borderBottom: '1px solid var(--color-border-subtle)' }}>
        <div className="min-w-0">
          <div className="text-sm" style={{ color: 'var(--color-text)' }}>Provider</div>
          <div className="text-xs mt-0.5" style={{ color: 'var(--color-text-tertiary)' }}>
            Where your AI runs. Your choice is authoritative — never silently swapped. Applies immediately on save.
          </div>
        </div>
        <select
          value={provider}
          onChange={(e) => { setProviderVal(e.target.value); setMsg(''); setTestResult(null); }}
          style={{ ...inputStyle, cursor: 'pointer' }}
          aria-label="Inference provider"
        >
          <option value="">Auto-discover (first available engine)</option>
          <optgroup label="Cloud APIs">
            {CLOUD_PROVIDERS.map((p) => (
              <option key={p.id} value={p.id}>{p.label}</option>
            ))}
          </optgroup>
          <optgroup label="Local engines">
            {localEngineKeys.map((key) => (
              <option key={key} value={key}>{localSpec(key).label}</option>
            ))}
          </optgroup>
        </select>
      </div>

      <div className="flex items-center gap-2 py-2" style={{ borderBottom: '1px solid var(--color-border-subtle)' }}>
        <span
          className="w-2 h-2 rounded-full shrink-0"
          style={{ background: active.engine ? 'var(--color-success)' : 'var(--color-text-tertiary)' }}
        />
        <span className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>
          {active.engine
            ? `Active now: ${active.engine}${active.model ? ` · ${active.model}` : ''}`
            : 'Active engine: — (server not reporting)'}
        </span>
      </div>

      {spec && (
        <>
          {(spec.needsKey) && (
            <div className="flex items-center justify-between gap-3 py-3" style={{ borderBottom: '1px solid var(--color-border-subtle)' }}>
              <div className="min-w-0">
                <div className="text-sm" style={{ color: 'var(--color-text)' }}>API key{spec.keyRequired ? '' : ' (optional)'}</div>
                {spec.note && <div className="text-xs mt-0.5" style={{ color: 'var(--color-text-tertiary)' }}>{spec.note}</div>}
              </div>
              <input
                type="password"
                value={apiKey}
                onChange={(e) => { setApiKey(e.target.value); setMsg(''); }}
                placeholder={keySet ? '(stored — type to replace)' : spec.keyRequired ? 'required' : 'optional'}
                style={inputStyle}
                autoComplete="off"
              />
            </div>
          )}
          {spec.needsUrl && (
            <div className="flex items-center justify-between gap-3 py-3" style={{ borderBottom: '1px solid var(--color-border-subtle)' }}>
              <div className="min-w-0">
                <div className="text-sm" style={{ color: 'var(--color-text)' }}>Server URL</div>
                <div className="text-xs mt-0.5" style={{ color: 'var(--color-text-tertiary)' }}>
                  Empty = engine default{spec.urlPlaceholder ? ` (${spec.urlPlaceholder})` : ''}.
                </div>
              </div>
              <input
                type="text"
                value={baseUrl}
                onChange={(e) => { setBaseUrl(e.target.value); setMsg(''); setTestResult(null); }}
                placeholder={spec.urlPlaceholder || 'http://host:port'}
                style={inputStyle}
                autoComplete="off"
              />
            </div>
          )}
        </>
      )}

      {/* Model — auto-fetched dropdown, always visible (even in auto-discover
          mode it shows the live engine's models; the active one is the
          default selection). */}
      <div className="flex items-center justify-between gap-3 py-3" style={{ borderBottom: '1px solid var(--color-border-subtle)' }}>
        <div className="min-w-0">
          <div className="text-sm" style={{ color: 'var(--color-text)' }}>Model</div>
          <div
            className="text-xs mt-0.5"
            style={{ color: modelsHint ? 'var(--color-warning, #b87a1e)' : 'var(--color-text-tertiary)' }}
          >
            {fetchingModels
              ? 'Fetching models…'
              : modelsHint ||
                (models.length
                  ? `${models.length} model(s) available — the active one is selected by default.`
                  : 'No models yet — pick a provider or test the connection.')}
          </div>
        </div>
        <select
          value={model}
          onChange={(e) => {
            setModelVal(e.target.value);
            setMsg('');
          }}
          disabled={models.length === 0 && !model}
          style={{ ...inputStyle, cursor: models.length ? 'pointer' : 'default', opacity: models.length === 0 ? 0.5 : 1 }}
          aria-label="Model"
        >
          {models.length === 0 && <option value="">{model || '— no models fetched —'}</option>}
          {model && !models.includes(model) && <option value={model}>{model} (current)</option>}
          {models.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>
      </div>

      <div className="flex items-center justify-between gap-3 py-3">
        <div className="text-xs min-w-0" style={{ color: testResult ? (testResult.ok ? 'var(--color-success)' : 'var(--color-error)') : 'var(--color-text-tertiary)' }}>
          {msg || (testResult
            ? testResult.ok
              ? `Connected to ${testResult.url} — ${testResult.model_count} model(s) in ${testResult.latency_ms} ms${testResult.models?.length ? ` · e.g. ${testResult.models.slice(0, 3).join(', ')}` : ''}`
              : `Connection failed: ${testResult.error}`
            : loaded ? 'Changes apply immediately on save — no restart.' : 'loading…')}
        </div>
        <div className="flex gap-2 shrink-0">
          <button
            onClick={() => void runTest()}
            disabled={testing || !provider}
            className="flex items-center gap-1.5 text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer disabled:opacity-50"
            style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }}
          >
            {testing ? <Loader2 size={13} className="animate-spin" /> : <PlugZap size={13} />}
            {testing ? 'Testing…' : 'Test connection'}
          </button>
          <button
            onClick={() => void save()}
            disabled={!provider}
            className="flex items-center gap-1.5 text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer disabled:opacity-50"
            style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)', border: '1px solid var(--color-border)' }}
          >
            <Save size={13} /> Save &amp; apply
          </button>
          <button
            onClick={() => void clear()}
            className="text-sm px-3 py-1.5 rounded-lg outline-none cursor-pointer"
            style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text-secondary)', border: '1px solid var(--color-border)' }}
          >
            Use auto-discovery
          </button>
        </div>
      </div>
      {provider && (
        <div className="flex items-start gap-2 text-xs px-1 pb-2" style={{ color: 'var(--color-text-tertiary)' }}>
          <ShieldAlert size={13} className="shrink-0 mt-0.5" style={{ color: 'var(--color-accent)' }} />
          <span>
            Keys are stored in the local WalmAI config on this device only — never uploaded anywhere.
            {keySet && ' A stored key exists; leave the field blank to keep it.'}
          </span>
        </div>
      )}
      {loaded && engines.length === 0 && (
        <div className="text-xs px-1 pb-2" style={{ color: 'var(--color-warning, #b87a1e)' }}>
          No engines registered by the backend right now — the cloud options above still work.
        </div>
      )}
    </>
  );
}