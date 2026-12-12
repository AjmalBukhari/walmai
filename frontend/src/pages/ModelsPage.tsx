/**
 * ModelsPage — the AI Models center (master prompt §6): browse the models the
 * engine actually exposes, pick the default, search. Real data from the
 * OpenAI-compatible /v1/models endpoint via the store.
 */

import { useMemo, useState } from 'react';
import { Search, Cpu, Check, RefreshCw, Loader2 } from 'lucide-react';
import { useAppStore } from '../lib/store';
import { fetchModels } from '../lib/api';
import { toast } from 'sonner';

export function ModelsPage() {
  const models = useAppStore((s) => s.models);
  const modelsLoading = useAppStore((s) => s.modelsLoading);
  const selectedModel = useAppStore((s) => s.selectedModel);
  const setSelectedModel = useAppStore((s) => s.setSelectedModel);
  const setModels = useAppStore((s) => s.setModels);
  const setModelsLoading = useAppStore((s) => s.setModelsLoading);

  const [query, setQuery] = useState('');

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return models;
    return models.filter((m) => m.id.toLowerCase().includes(q) || m.owned_by?.toLowerCase().includes(q));
  }, [models, query]);

  const refresh = () => {
    setModelsLoading(true);
    fetchModels()
      .then((list) => {
        setModels(list);
        toast.success(`${list.length} models available`);
      })
      .catch(() => toast.error('Models load nahi ho paye — backend check karein'))
      .finally(() => setModelsLoading(false));
  };

  return (
    <div className="flex-1 overflow-y-auto wm-aurora">
      <div className="px-4 py-6" style={{ maxWidth: 760, margin: '0 auto' }}>
        <div className="flex items-center gap-3 mb-4">
          <div className="flex-1 min-w-0">
            <h1 className="hud-title" style={{ fontSize: '1.25rem', color: 'var(--color-text)' }}>
              AI Models
            </h1>
            <p className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
              {modelsLoading ? 'loading…' : `${models.length} models exposed by the engine`}
            </p>
          </div>
          <button className="wm-btn wm-btn-ghost" onClick={refresh} disabled={modelsLoading} title="Refresh model list">
            {modelsLoading ? <Loader2 size={15} className="animate-spin" /> : <RefreshCw size={15} />}
          </button>
        </div>

        {/* Search */}
        <div
          className="flex items-center gap-2 px-3 py-2 mb-4"
          style={{ background: 'var(--color-bg-secondary)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }}
        >
          <Search size={15} style={{ color: 'var(--color-text-tertiary)' }} />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search models…"
            aria-label="Search models"
            style={{ flex: 1, background: 'transparent', border: 'none', outline: 'none', color: 'var(--color-text)', fontSize: '0.875rem' }}
          />
        </div>

        {modelsLoading && models.length === 0 ? (
          <div className="flex flex-col items-center gap-3 py-16">
            <Loader2 size={24} className="animate-spin" style={{ color: 'var(--color-accent)' }} />
            <span style={{ fontSize: '0.8125rem', color: 'var(--color-text-tertiary)' }}>Engine se models aa rahe hain…</span>
          </div>
        ) : filtered.length === 0 ? (
          <div className="wm-card flex flex-col items-center gap-3 py-14 text-center">
            <Cpu size={28} style={{ color: 'var(--color-text-tertiary)' }} />
            <div style={{ color: 'var(--color-text-secondary)', fontSize: '0.875rem' }}>
              {query ? 'No matching models' : 'Koi model available nahi — engine offline ho sakta hai.'}
            </div>
            <button className="wm-btn wm-btn-ghost" onClick={refresh}>
              <RefreshCw size={15} /> Dobara try karein
            </button>
          </div>
        ) : (
          <div className="flex flex-col gap-1.5">
            {filtered.map((model) => {
              const isSelected = model.id === selectedModel;
              return (
                <div
                  key={model.id}
                  className="wm-card flex items-center gap-3 transition-colors"
                  style={{
                    padding: '0.75rem 1rem',
                    borderColor: isSelected ? 'var(--color-accent)' : 'var(--color-border)',
                    background: isSelected ? 'var(--color-accent-subtle)' : 'var(--color-surface)',
                  }}
                >
                  <Cpu size={16} style={{ color: isSelected ? 'var(--color-accent)' : 'var(--color-text-tertiary)' }} />
                  <div className="flex-1 min-w-0">
                    <div className="hud-mono truncate" style={{ fontSize: '0.8125rem', color: 'var(--color-text)', fontWeight: isSelected ? 600 : 400 }}>
                      {model.id}
                    </div>
                    {model.owned_by && (
                      <div className="hud-label" style={{ fontSize: '0.625rem' }}>{model.owned_by}</div>
                    )}
                  </div>
                  {isSelected ? (
                    <span className="flex items-center gap-1.5 hud-label" style={{ color: 'var(--color-accent)', fontSize: '0.6875rem' }}>
                      <Check size={14} /> active
                    </span>
                  ) : (
                    <button
                      className="wm-btn wm-btn-ghost"
                      style={{ padding: '0.375rem 0.875rem', fontSize: '0.75rem' }}
                      onClick={() => {
                        setSelectedModel(model.id);
                        toast.success(`Model set: ${model.id}`);
                      }}
                    >
                      Use this
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}