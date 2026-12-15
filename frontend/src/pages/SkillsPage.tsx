/**
 * SkillsPage — the built-in skill library.
 *
 * Every skill ships built-in (4459+ SKILL.md packages). A skill becomes
 * ACTIVE when the user toggles it: active skill documents are injected into
 * the assistant's system prompt on every chat request, so they genuinely
 * shape its answers (verified live: the accessibility skill's WCAG POUR
 * guidance reaches the model). Click any row to activate/deactivate.
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import { toast } from 'sonner';
import { RefreshCw, Search, X, Sparkles, Check } from 'lucide-react';
import type { SkillsPayload } from '../lib/automation';
import { fetchSkills, activateSkills } from '../lib/automation';

export function SkillsPage() {
  const [data, setData] = useState<SkillsPayload>({
    installed: [],
    library: [],
    active: [],
    library_dirs: [],
  });
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState('');
  const [toggling, setToggling] = useState('');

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
  // (deduplicated by name).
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

  const activeSet = useMemo(() => new Set(data.active.map((n) => n.toLowerCase())), [data.active]);

  const toggle = async (name: string) => {
    const key = name.toLowerCase();
    const isActive = activeSet.has(key);
    setToggling(name);
    try {
      const next = isActive ? data.active.filter((n) => n.toLowerCase() !== key) : [...data.active, name];
      const res = await activateSkills(next);
      setData((d) => ({ ...d, active: res.active }));
      toast.success(
        isActive
          ? `Deactivated '${name}'.`
          : `Activated '${name}' — its guidance now shapes every answer.`,
      );
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Toggle failed');
    } finally {
      setToggling('');
    }
  };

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
                : `${skills.length} built-in skill${skills.length === 1 ? '' : 's'} · ${data.active.length} active`}
            </p>
          </div>
          <button className="wm-btn wm-btn-ghost" onClick={() => void refresh()} title="Refresh">
            <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
          </button>
        </div>

        {/* Honest note: activation is what shapes the assistant */}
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
            Every skill is built in — click one to <strong>activate</strong> it. Active skill
            documents are injected into the assistant&apos;s system prompt on every request, so
            they genuinely shape its answers. Nothing to install.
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

        {/* Skill list — click to activate/deactivate */}
        {skills.length === 0 ? (
          <div className="wm-card flex flex-col items-center gap-3 py-14 text-center">
            <Sparkles size={28} style={{ color: 'var(--color-text-tertiary)' }} />
            <div style={{ color: 'var(--color-text-secondary)', fontSize: '0.875rem' }}>
              {query ? 'No skills match your search.' : 'No skills discovered yet.'}
            </div>
          </div>
        ) : (
          <div className="flex flex-col gap-1.5">
            {skills.slice(0, 300).map((skill) => {
              const key = skill.name.toLowerCase();
              const isActive = activeSet.has(key);
              const isToggling = toggling === skill.name;
              return (
                <button
                  key={skill.name}
                  onClick={() => void toggle(skill.name)}
                  disabled={isToggling}
                  className="wm-card flex items-center gap-2 text-left cursor-pointer disabled:opacity-60"
                  style={{
                    padding: '0.5rem 0.75rem',
                    border: isActive ? '1px solid var(--color-accent)' : undefined,
                  }}
                  title={isActive ? 'Click to deactivate' : 'Click to activate'}
                >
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
                    className="hud-mono shrink-0 px-2 py-0.5 rounded-full flex items-center gap-1"
                    style={{
                      fontSize: '0.625rem',
                      background: isActive ? 'rgba(34,197,94,0.12)' : 'var(--color-bg-tertiary)',
                      color: isActive ? 'var(--color-success, #22c55e)' : 'var(--color-text-tertiary)',
                      border: isActive ? '1px solid rgba(34,197,94,0.35)' : '1px solid var(--color-border)',
                    }}
                  >
                    {isActive && <Check size={10} />}
                    {isToggling ? '…' : isActive ? 'ACTIVE' : 'BUILT-IN'}
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}