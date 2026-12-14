/**
 * SkillsPage — the built-in skill display.
 *
 * Every skill ships built-in and active: the assistant selects the right
 * skill for each user request on its own, so there is nothing to configure —
 * no tabs, no library folders, no activation toggles. This page simply shows
 * what is available, all marked ACTIVE.
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import { toast } from 'sonner';
import { RefreshCw, Search, X, Sparkles } from 'lucide-react';
import type { SkillsPayload } from '../lib/automation';
import { fetchSkills } from '../lib/automation';

export function SkillsPage() {
  const [data, setData] = useState<SkillsPayload>({
    installed: [],
    library: [],
    active: [],
    library_dirs: [],
  });
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState('');

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      setData(await fetchSkills());
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to load skills');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // One merged list: installed manifests first, then library packages
  // (deduplicated by name). Everything is built-in and active.
  const skills = useMemo(() => {
    const seen = new Set<string>();
    const merged: Array<{ name: string; description: string; category?: string; source: string }> = [];
    for (const s of data.installed) {
      seen.add(s.name.toLowerCase());
      merged.push({ name: s.name, description: s.description, category: 'manifest', source: 'built-in' });
    }
    for (const s of data.library) {
      const key = s.name.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      merged.push({ name: s.name, description: s.description, category: s.category, source: 'built-in' });
    }
    const q = query.trim().toLowerCase();
    if (!q) return merged;
    return merged.filter(
      (s) =>
        s.name.toLowerCase().includes(q) ||
        s.description.toLowerCase().includes(q) ||
        (s.category || '').toLowerCase().includes(q),
    );
  }, [data, query]);

  return (
    <div className="flex-1 overflow-y-auto wm-aurora">
      <div className="px-4 py-6" style={{ maxWidth: 900, margin: '0 auto' }}>
        {/* Header */}
        <div className="flex items-center gap-3 mb-4">
          <div className="flex-1 min-w-0">
            <h1 className="hud-title" style={{ fontSize: '1.25rem', color: 'var(--color-text)' }}>
              Skills
            </h1>
            <p className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
              {loading
                ? 'loading…'
                : `${skills.length} skill${skills.length === 1 ? '' : 's'} — all built-in and active`}
            </p>
          </div>
          <button className="wm-btn wm-btn-ghost" onClick={() => void refresh()} title="Refresh">
            <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
          </button>
        </div>

        {/* Always-on note */}
        <div
          className="flex items-start gap-2.5 px-3 py-2.5 mb-4"
          style={{
            background: 'var(--color-accent-subtle)',
            border: '1px solid var(--color-accent)',
            borderRadius: 'var(--radius-md)',
          }}
        >
          <Sparkles size={15} style={{ color: 'var(--color-accent)', marginTop: 2, flexShrink: 0 }} />
          <div style={{ fontSize: '0.8125rem', color: 'var(--color-text-secondary)' }}>
            All skills are built-in and active. The assistant picks the right skill for each request
            automatically — nothing to install, enable or configure.
          </div>
        </div>

        {/* Search */}
        {skills.length > 8 && (
          <div
            className="flex items-center gap-2 px-3 py-2 mb-3"
            style={{
              background: 'var(--color-bg-secondary)',
              border: '1px solid var(--color-border)',
              borderRadius: 'var(--radius-md)',
            }}
          >
            <Search size={15} style={{ color: 'var(--color-text-tertiary)' }} />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search skills by name, description or category…"
              aria-label="Search skills"
              style={{ flex: 1, background: 'transparent', border: 'none', outline: 'none', color: 'var(--color-text)', fontSize: '0.875rem' }}
            />
            {query && (
              <button className="wm-btn wm-btn-ghost" onClick={() => setQuery('')} title="Clear">
                <X size={13} />
              </button>
            )}
          </div>
        )}

        {/* Skill list — every entry built-in + active */}
        {skills.length === 0 ? (
          <div className="wm-card flex flex-col items-center gap-3 py-14 text-center">
            <Sparkles size={28} style={{ color: 'var(--color-text-tertiary)' }} />
            <div style={{ color: 'var(--color-text-secondary)', fontSize: '0.875rem' }}>
              {query ? 'No skills match your search.' : 'No skills discovered yet.'}
            </div>
          </div>
        ) : (
          <div className="flex flex-col gap-1.5">
            {skills.slice(0, 300).map((skill) => (
              <div key={skill.name} className="wm-card flex items-center gap-2" style={{ padding: '0.5rem 0.75rem' }}>
                <div className="flex-1 min-w-0">
                  <div className="truncate" style={{ color: 'var(--color-text)', fontSize: '0.8125rem', fontWeight: 500 }}>
                    {skill.name}
                    {skill.category && (
                      <span className="hud-mono ml-2" style={{ fontSize: '0.625rem', color: 'var(--color-text-tertiary)' }}>
                        {skill.category}
                      </span>
                    )}
                  </div>
                  <div className="truncate" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
                    {skill.description || 'no description'}
                  </div>
                </div>
                <span
                  className="hud-mono shrink-0 px-2 py-0.5 rounded-full"
                  style={{
                    fontSize: '0.625rem',
                    background: 'rgba(34,197,94,0.12)',
                    color: 'var(--color-success, #22c55e)',
                    border: '1px solid rgba(34,197,94,0.35)',
                  }}
                >
                  BUILT-IN · ACTIVE
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}