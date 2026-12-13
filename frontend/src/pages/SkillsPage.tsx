/**
 * SkillsPage — the skills hub.
 *
 * Three real views:
 *  - Installed: OpenJarvis skill manifests (TOML) in the skills root —
 *    create, run (real ToolExecutor pipeline), delete.
 *  - Library: SKILL.md skill packages discovered from the configured library
 *    folders (Walmind-Chat library, caveman, anything the user adds).
 *    Activated skills are injected into the assistant's persona prompt.
 *  - Library folders: manage the scanned roots.
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import { toast } from 'sonner';
import {
  Plus,
  Trash2,
  Play,
  RefreshCw,
  Sparkles,
  Search,
  X,
  Loader2,
  FolderOpen,
  Check,
} from 'lucide-react';
import type { SkillsPayload } from '../lib/automation';
import {
  fetchSkills,
  createSkill,
  deleteSkill,
  runSkill,
  updateLibraryDir,
  activateSkills,
} from '../lib/automation';

type Tab = 'installed' | 'library' | 'folders';

const inputStyle: React.CSSProperties = {
  width: '100%',
  background: 'var(--color-bg-secondary)',
  border: '1px solid var(--color-border)',
  borderRadius: 'var(--radius-md)',
  color: 'var(--color-text)',
  fontSize: '0.8125rem',
  padding: '0.4rem 0.5rem',
};

interface DraftStep {
  tool: string;
  args: string;
  output_key: string;
}

export function SkillsPage() {
  const [data, setData] = useState<SkillsPayload>({
    installed: [],
    library: [],
    active: [],
    library_dirs: [],
  });
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<Tab>('installed');
  const [query, setQuery] = useState('');
  const [creating, setCreating] = useState(false);
  const [draftName, setDraftName] = useState('');
  const [draftDesc, setDraftDesc] = useState('');
  const [draftSteps, setDraftSteps] = useState<DraftStep[]>([{ tool: '', args: '{}', output_key: '' }]);
  const [runTarget, setRunTarget] = useState<string>('');
  const [runContext, setRunContext] = useState('{}');
  const [runResult, setRunResult] = useState<{
    skill: string;
    success: boolean;
    steps: Array<{ tool: string; content: string; success: boolean }>;
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const [newDir, setNewDir] = useState('');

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

  const filteredLibrary = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = q
      ? data.library.filter(
          (s) => s.name.toLowerCase().includes(q) || s.description.toLowerCase().includes(q) || s.category.toLowerCase().includes(q),
        )
      : data.library;
    return list;
  }, [data.library, query]);

  const handleCreate = async () => {
    if (!draftName.trim()) {
      toast.error('Skill name is required');
      return;
    }
    const steps = draftSteps
      .filter((s) => s.tool.trim())
      .map((s) => {
        let args = s.args.trim() || '{}';
        try {
          JSON.parse(args);
        } catch {
          args = JSON.stringify({ input: args });
        }
        return { tool: s.tool.trim(), args, output_key: s.output_key.trim() || undefined };
      });
    try {
      await createSkill({ name: draftName.trim(), description: draftDesc, steps });
      toast.success(`Skill "${draftName.trim()}" created`);
      setCreating(false);
      setDraftName('');
      setDraftDesc('');
      setDraftSteps([{ tool: '', args: '{}', output_key: '' }]);
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Create failed');
    }
  };

  const handleDelete = async (name: string) => {
    try {
      await deleteSkill(name);
      toast.success(`Skill "${name}" deleted`);
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Delete failed');
    }
  };

  const handleRun = async (name: string) => {
    setBusy(true);
    try {
      let ctx: Record<string, unknown> = {};
      try {
        ctx = JSON.parse(runContext || '{}');
      } catch {
        toast.error('Run context is not valid JSON');
        return;
      }
      const result = await runSkill(name, ctx);
      setRunResult(result);
      if (result.success) toast.success(`Skill "${name}" completed`);
      else toast.error(`Skill "${name}" failed — see steps`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Run failed');
    } finally {
      setBusy(false);
    }
  };

  const toggleActive = async (name: string, active: boolean) => {
    const next = active ? data.active.filter((n) => n !== name) : [...data.active, name];
    try {
      await activateSkills(next);
      toast.success(active ? `Deactivated "${name}"` : `Activated "${name}" into the persona`);
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Activation failed');
    }
  };

  const handleAddDir = async () => {
    const path = newDir.trim();
    if (!path) return;
    try {
      await updateLibraryDir(path, false);
      setNewDir('');
      toast.success('Library folder added');
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Add failed');
    }
  };

  const handleRemoveDir = async (path: string) => {
    try {
      await updateLibraryDir(path, true);
      toast.success('Library folder removed');
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Remove failed');
    }
  };

  const tabButton = (id: Tab, label: string, count: number) => (
    <button
      key={id}
      onClick={() => setTab(id)}
      className="px-3 py-1.5 rounded-lg transition-colors cursor-pointer"
      style={{
        background: tab === id ? 'var(--color-accent-subtle)' : 'transparent',
        color: tab === id ? 'var(--color-text)' : 'var(--color-text-secondary)',
        border: '1px solid ' + (tab === id ? 'var(--color-accent)' : 'var(--color-border)'),
        fontSize: '0.8125rem',
        fontWeight: tab === id ? 500 : 400,
      }}
    >
      {label} <span className="hud-mono" style={{ fontSize: '0.6875rem', opacity: 0.7 }}>({count})</span>
    </button>
  );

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
              {loading ? 'loading…' : `${data.installed.length} installed · ${data.library.length} in library · ${data.active.length} active`}
            </p>
          </div>
          <button className="wm-btn wm-btn-ghost" onClick={() => void refresh()} title="Refresh">
            <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
          </button>
          <button className="wm-btn wm-btn-primary" onClick={() => setCreating(true)}>
            <Plus size={15} /> New skill
          </button>
        </div>

        {/* Tabs */}
        <div className="flex items-center gap-2 mb-4 flex-wrap">
          {tabButton('installed', 'Installed', data.installed.length)}
          {tabButton('library', 'Skill library', data.library.length)}
          {tabButton('folders', 'Library folders', data.library_dirs.length)}
        </div>

        {/* Installed */}
        {tab === 'installed' && (
          <div className="flex flex-col gap-2">
            {data.installed.length === 0 && (
              <div className="wm-card flex flex-col items-center gap-3 py-14 text-center">
                <Sparkles size={28} style={{ color: 'var(--color-text-tertiary)' }} />
                <div style={{ color: 'var(--color-text-secondary)', fontSize: '0.875rem' }}>
                  No installed skill manifests yet — create one, or scan a SKILL.md library in the Library folders tab.
                </div>
              </div>
            )}
            {data.installed.map((skill) => (
              <div key={skill.name} className="wm-card" style={{ padding: '0.75rem 0.875rem' }}>
                <div className="flex items-center gap-2">
                  <div className="flex-1 min-w-0">
                    <div className="truncate" style={{ color: 'var(--color-text)', fontSize: '0.875rem', fontWeight: 500 }}>
                      {skill.name}
                      {data.active.includes(skill.name) && (
                        <span className="hud-mono ml-2" style={{ fontSize: '0.625rem', color: 'var(--color-accent)' }}>ACTIVE</span>
                      )}
                    </div>
                    <div className="hud-mono truncate" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
                      {skill.description || 'no description'} · {skill.steps} step(s)
                    </div>
                  </div>
                  <button
                    className="wm-btn wm-btn-primary"
                    onClick={() => {
                      setRunTarget(runTarget === skill.name ? '' : skill.name);
                      setRunResult(null);
                    }}
                    disabled={busy}
                    title="Run skill"
                  >
                    <Play size={14} /> Run
                  </button>
                  <button className="wm-btn wm-btn-ghost" onClick={() => void handleDelete(skill.name)} title="Delete">
                    <Trash2 size={14} />
                  </button>
                </div>
                {runTarget === skill.name && (
                  <div className="flex gap-2 mt-2 items-start">
                    <textarea
                      value={runContext}
                      onChange={(e) => setRunContext(e.target.value)}
                      placeholder='Context JSON — e.g. {"query": "…"}'
                      rows={2}
                      spellCheck={false}
                      className="hud-mono"
                      style={{ ...inputStyle, resize: 'vertical' }}
                    />
                    <button className="wm-btn wm-btn-primary" onClick={() => void handleRun(skill.name)} disabled={busy}>
                      {busy ? <Loader2 size={14} className="animate-spin" /> : <Play size={14} />}
                      Go
                    </button>
                    <button className="wm-btn wm-btn-ghost" onClick={() => setRunTarget('')}>
                      <X size={14} />
                    </button>
                  </div>
                )}
              </div>
            ))}
            {runResult && (
              <div className="wm-card" style={{ padding: '0.75rem' }}>
                <div className="flex items-center gap-2 mb-2">
                  <span
                    className="px-2 py-0.5 rounded-full"
                    style={{
                      fontSize: '0.6875rem',
                      background: runResult.success ? 'rgba(34,197,94,0.15)' : 'rgba(239,68,68,0.15)',
                      color: runResult.success ? 'var(--color-success, #22c55e)' : 'var(--color-error, #ef4444)',
                    }}
                  >
                    {runResult.success ? 'success' : 'failed'}
                  </span>
                  <span className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
                    {runResult.skill}
                  </span>
                  <div className="flex-1" />
                  <button className="wm-btn wm-btn-ghost" onClick={() => setRunResult(null)} title="Close">
                    <X size={14} />
                  </button>
                </div>
                {runResult.steps.map((s, i) => (
                  <div key={i} className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-text-secondary)' }}>
                    [{s.tool}] {s.success ? '✓' : '✗'} {s.content.slice(0, 300)}
                  </div>
                ))}
                {runResult.steps.length === 0 && (
                  <div className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
                    No tool steps ran (prompt-only skill — its guidance reaches the assistant via activation).
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* Library */}
        {tab === 'library' && (
          <div>
            <div
              className="flex items-center gap-2 px-3 py-2 mb-3"
              style={{ background: 'var(--color-bg-secondary)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }}
            >
              <Search size={15} style={{ color: 'var(--color-text-tertiary)' }} />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search library skills by name, description or category…"
                aria-label="Search library skills"
                style={{ flex: 1, background: 'transparent', border: 'none', outline: 'none', color: 'var(--color-text)', fontSize: '0.875rem' }}
              />
              {query && (
                <button className="wm-btn wm-btn-ghost" onClick={() => setQuery('')} title="Clear">
                  <X size={13} />
                </button>
              )}
            </div>
            <p className="hud-mono mb-2" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
              {filteredLibrary.length} skill(s) found{filteredLibrary.length > 200 ? ' — showing first 200, refine the search' : ''}. Activated skills are injected into the persona system prompt.
            </p>
            <div className="flex flex-col gap-1.5">
              {filteredLibrary.slice(0, 200).map((skill) => {
                const isActive = data.active.includes(skill.name);
                return (
                  <div key={skill.path} className="wm-card flex items-center gap-2" style={{ padding: '0.5rem 0.75rem' }}>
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
                    <button
                      className="wm-btn wm-btn-ghost"
                      onClick={() => void toggleActive(skill.name, isActive)}
                      title={isActive ? 'Deactivate (remove from persona)' : 'Activate (inject into persona)'}
                      style={isActive ? { borderColor: 'var(--color-accent)', color: 'var(--color-accent)' } : undefined}
                    >
                      {isActive ? <Check size={14} /> : <Plus size={14} />}
                      {isActive ? 'Active' : 'Activate'}
                    </button>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Library folders */}
        {tab === 'folders' && (
          <div className="flex flex-col gap-2">
            <p className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
              Folders scanned for SKILL.md skill packages (Walmind-Chat library, caveman skills, anything you add).
            </p>
            {data.library_dirs.length === 0 && (
              <div className="wm-card" style={{ padding: '0.75rem', color: 'var(--color-text-secondary)', fontSize: '0.8125rem' }}>
                No library folders configured yet.
              </div>
            )}
            {data.library_dirs.map((dir) => (
              <div key={dir} className="wm-card flex items-center gap-2" style={{ padding: '0.5rem 0.75rem' }}>
                <FolderOpen size={15} style={{ color: 'var(--color-accent)' }} />
                <span className="hud-mono flex-1 truncate" style={{ fontSize: '0.75rem', color: 'var(--color-text-secondary)' }}>
                  {dir}
                </span>
                <button className="wm-btn wm-btn-ghost" onClick={() => void handleRemoveDir(dir)} title="Remove folder">
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
            <div className="flex gap-2 mt-1">
              <input
                value={newDir}
                onChange={(e) => setNewDir(e.target.value)}
                placeholder="Path to a skills folder (e.g. C:\Users\you\Desktop\walmai-models\skills)"
                onKeyDown={(e) => e.key === 'Enter' && void handleAddDir()}
                style={inputStyle}
              />
              <button className="wm-btn wm-btn-primary" onClick={() => void handleAddDir()}>
                <Plus size={14} /> Add
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Create-skill modal */}
      {creating && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          style={{ background: 'rgba(0,0,0,0.6)' }}
          onClick={() => setCreating(false)}
        >
          <div
            className="wm-card wm-anim-fade-up"
            style={{ width: '100%', maxWidth: 600, maxHeight: '85vh', overflowY: 'auto', padding: '1rem' }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center gap-2 mb-3">
              <h2 className="hud-title flex-1" style={{ fontSize: '1rem', color: 'var(--color-text)' }}>
                New skill
              </h2>
              <button className="wm-btn wm-btn-ghost" onClick={() => setCreating(false)} title="Close">
                <X size={15} />
              </button>
            </div>
            <input value={draftName} onChange={(e) => setDraftName(e.target.value)} placeholder="skill-name" style={{ ...inputStyle, marginBottom: 8 }} />
            <input value={draftDesc} onChange={(e) => setDraftDesc(e.target.value)} placeholder="Description" style={{ ...inputStyle, marginBottom: 12 }} />
            <div className="flex flex-col gap-2 mb-3">
              {draftSteps.map((step, i) => (
                <div key={i} className="flex gap-2 items-start">
                  <input
                    value={step.tool}
                    onChange={(e) => {
                      const steps = [...draftSteps];
                      steps[i] = { ...step, tool: e.target.value };
                      setDraftSteps(steps);
                    }}
                    placeholder="tool (e.g. calculator)"
                    style={{ ...inputStyle, flex: 1 }}
                  />
                  <input
                    value={step.args}
                    onChange={(e) => {
                      const steps = [...draftSteps];
                      steps[i] = { ...step, args: e.target.value };
                      setDraftSteps(steps);
                    }}
                    placeholder='args JSON {"expression": "1+1"}'
                    className="hud-mono"
                    style={{ ...inputStyle, flex: 1.4 }}
                  />
                  <input
                    value={step.output_key}
                    onChange={(e) => {
                      const steps = [...draftSteps];
                      steps[i] = { ...step, output_key: e.target.value };
                      setDraftSteps(steps);
                    }}
                    placeholder="output_key"
                    style={{ ...inputStyle, flex: 0.8 }}
                  />
                  {draftSteps.length > 1 && (
                    <button className="wm-btn wm-btn-ghost" onClick={() => setDraftSteps(draftSteps.filter((_, j) => j !== i))} title="Remove step">
                      <Trash2 size={13} />
                    </button>
                  )}
                </div>
              ))}
            </div>
            <div className="flex items-center gap-2">
              <button className="wm-btn wm-btn-ghost" onClick={() => setDraftSteps([...draftSteps, { tool: '', args: '{}', output_key: '' }])}>
                <Plus size={14} /> Add step
              </button>
              <div className="flex-1" />
              <button className="wm-btn wm-btn-ghost" onClick={() => setCreating(false)}>
                Cancel
              </button>
              <button className="wm-btn wm-btn-primary" onClick={() => void handleCreate()}>
                Create skill
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}