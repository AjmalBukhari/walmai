/**
 * TeamsPage — role-pipeline teams. Each team runs its roles sequentially
 * through the real engine: every role sees the task plus the outputs of all
 * earlier roles (drafter → reviewer → polisher style pipelines).
 */

import { useCallback, useEffect, useState } from 'react';
import { toast } from 'sonner';
import { Plus, Trash2, Play, RefreshCw, Users, X, Loader2 } from 'lucide-react';
import type { Team, TeamRun } from '../lib/automation';
import { fetchTeams, saveTeam, deleteTeam, runTeam, fetchTeamRuns } from '../lib/automation';

const inputStyle: React.CSSProperties = {
  width: '100%',
  background: 'var(--color-bg-secondary)',
  border: '1px solid var(--color-border)',
  borderRadius: 'var(--radius-md)',
  color: 'var(--color-text)',
  fontSize: '0.8125rem',
  padding: '0.4rem 0.5rem',
};

interface DraftRole {
  name: string;
  system_prompt: string;
}

export function TeamsPage() {
  const [teams, setTeams] = useState<Team[]>([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState<Team | null>(null);
  const [taskFor, setTaskFor] = useState<string>('');
  const [taskText, setTaskText] = useState('');
  const [runningTeam, setRunningTeam] = useState<string>('');
  const [lastRun, setLastRun] = useState<TeamRun | null>(null);
  const [history, setHistory] = useState<TeamRun[]>([]);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const [ts, runs] = await Promise.all([fetchTeams(), fetchTeamRuns('', 20)]);
      setTeams(ts);
      setHistory(runs);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to load teams');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const startCreate = () =>
    setEditing({
      id: '',
      name: '',
      description: '',
      roles: [{ name: 'assistant', system_prompt: '' }],
    });

  const handleSave = async () => {
    if (!editing) return;
    if (!editing.name.trim()) {
      toast.error('Team name is required');
      return;
    }
    if (!editing.roles.length) {
      toast.error('A team needs at least one role');
      return;
    }
    try {
      await saveTeam(editing);
      toast.success(`Team "${editing.name}" saved`);
      setEditing(null);
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Save failed');
    }
  };

  const handleDelete = async (team: Team) => {
    try {
      await deleteTeam(team.id);
      toast.success('Team deleted');
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Delete failed');
    }
  };

  const handleRun = async (team: Team) => {
    if (!taskText.trim()) {
      toast.error('Enter a task for the team');
      return;
    }
    setRunningTeam(team.id);
    try {
      const rec = await runTeam(team.id, taskText.trim());
      setLastRun(rec);
      toast.success(`Team "${rec.team_name}" finished ${rec.outputs.length} role(s)`);
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Run failed');
    } finally {
      setRunningTeam('');
    }
  };

  return (
    <div className="flex-1 overflow-y-auto wm-aurora">
      <div className="px-4 py-6" style={{ maxWidth: 860, margin: '0 auto' }}>
        {/* Header */}
        <div className="flex items-center gap-3 mb-4">
          <div className="flex-1 min-w-0">
            <h1 className="hud-title" style={{ fontSize: '1.25rem', color: 'var(--color-text)' }}>
              Teams
            </h1>
            <p className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
              {loading ? 'loading…' : `${teams.length} teams · role pipelines run sequentially`}
            </p>
          </div>
          <button className="wm-btn wm-btn-ghost" onClick={() => void refresh()} title="Refresh">
            <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
          </button>
          <button className="wm-btn wm-btn-primary" onClick={startCreate}>
            <Plus size={15} /> New team
          </button>
        </div>

        {/* Team list */}
        {!loading && teams.length === 0 && (
          <div className="wm-card flex flex-col items-center gap-3 py-14 text-center mb-4">
            <Users size={28} style={{ color: 'var(--color-text-tertiary)' }} />
            <div style={{ color: 'var(--color-text-secondary)', fontSize: '0.875rem' }}>
              No teams yet — group specialist roles into a pipeline.
            </div>
            <button className="wm-btn wm-btn-primary" onClick={startCreate}>
              <Plus size={15} /> New team
            </button>
          </div>
        )}

        <div className="flex flex-col gap-2 mb-6">
          {teams.map((team) => (
            <div key={team.id} className="wm-card" style={{ padding: '0.75rem 0.875rem' }}>
              <div className="flex items-center gap-2 mb-2">
                <div className="flex-1 min-w-0">
                  <div style={{ color: 'var(--color-text)', fontSize: '0.875rem', fontWeight: 500 }} className="truncate">
                    {team.name}
                  </div>
                  <div className="hud-mono truncate" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
                    {team.roles.map((r) => r.name).join(' → ') || 'no roles'}
                  </div>
                </div>
                <button
                  className="wm-btn wm-btn-primary"
                  onClick={() => {
                    setTaskFor(team.id);
                    setTaskText('');
                  }}
                  disabled={runningTeam === team.id}
                  title="Run team"
                >
                  {runningTeam === team.id ? <Loader2 size={14} className="animate-spin" /> : <Play size={14} />}
                  Run
                </button>
                <button className="wm-btn wm-btn-ghost" onClick={() => setEditing({ ...team, roles: team.roles.map((r) => ({ ...r })) })} title="Edit">
                  Edit
                </button>
                <button className="wm-btn wm-btn-ghost" onClick={() => void handleDelete(team)} title="Delete">
                  <Trash2 size={14} />
                </button>
              </div>
              {taskFor === team.id && (
                <div className="flex gap-2 items-start">
                  <textarea
                    value={taskText}
                    onChange={(e) => setTaskText(e.target.value)}
                    placeholder="Task for the team…"
                    rows={2}
                    autoFocus
                    style={{ ...inputStyle, resize: 'vertical' }}
                  />
                  <button className="wm-btn wm-btn-primary" onClick={() => void handleRun(team)} disabled={runningTeam === team.id}>
                    {runningTeam === team.id ? <Loader2 size={14} className="animate-spin" /> : <Play size={14} />}
                    Go
                  </button>
                  <button className="wm-btn wm-btn-ghost" onClick={() => setTaskFor('')}>
                    <X size={14} />
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>

        {/* Last run outputs */}
        {lastRun && (
          <div className="wm-card mb-6" style={{ padding: '0.75rem' }}>
            <div className="flex items-center gap-2 mb-2">
              <span className="hud-label" style={{ fontSize: '0.75rem', color: 'var(--color-text-secondary)' }}>
                {lastRun.team_name} — pipeline output
              </span>
              <div className="flex-1" />
              <button className="wm-btn wm-btn-ghost" onClick={() => setLastRun(null)} title="Close">
                <X size={14} />
              </button>
            </div>
            <div className="flex flex-col gap-2">
              {lastRun.outputs.map((o, i) => (
                <div key={i} style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '0.5rem' }}>
                  <div className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-accent)', marginBottom: 4 }}>
                    {o.role}
                  </div>
                  <div style={{ fontSize: '0.8125rem', color: 'var(--color-text-secondary)', whiteSpace: 'pre-wrap', maxHeight: 240, overflowY: 'auto' }}>
                    {o.output}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* History */}
        {history.length > 0 && (
          <>
            <h2 className="hud-label mb-2" style={{ fontSize: '0.75rem', color: 'var(--color-text-tertiary)' }}>
              Recent team runs
            </h2>
            <div className="flex flex-col gap-1">
              {history.slice(0, 10).map((r, i) => (
                <button
                  key={i}
                  className="hud-mono flex items-center gap-2 text-left"
                  style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)', background: 'transparent', border: 'none', cursor: 'pointer' }}
                  onClick={() => setLastRun(r)}
                  title="Show outputs"
                >
                  <span style={{ color: 'var(--color-accent)' }}>▶</span>
                  <span style={{ color: 'var(--color-text-secondary)' }}>{r.team_name}</span>
                  <span className="truncate" style={{ maxWidth: 320 }}>{r.task}</span>
                  <span>{new Date(r.started * 1000).toLocaleString()}</span>
                  <span>{r.outputs.length} roles</span>
                </button>
              ))}
            </div>
          </>
        )}
      </div>

      {/* Editor modal */}
      {editing && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          style={{ background: 'rgba(0,0,0,0.6)' }}
          onClick={() => setEditing(null)}
        >
          <div
            className="wm-card wm-anim-fade-up"
            style={{ width: '100%', maxWidth: 640, maxHeight: '85vh', overflowY: 'auto', padding: '1rem' }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center gap-2 mb-3">
              <h2 className="hud-title flex-1" style={{ fontSize: '1rem', color: 'var(--color-text)' }}>
                {editing.id ? 'Edit team' : 'New team'}
              </h2>
              <button className="wm-btn wm-btn-ghost" onClick={() => setEditing(null)} title="Close">
                <X size={15} />
              </button>
            </div>
            <input
              value={editing.name}
              onChange={(e) => setEditing({ ...editing, name: e.target.value })}
              placeholder="Team name"
              style={{ ...inputStyle, marginBottom: 8 }}
            />
            <textarea
              value={editing.description ?? ''}
              onChange={(e) => setEditing({ ...editing, description: e.target.value })}
              placeholder="Description (optional)"
              rows={2}
              style={{ ...inputStyle, marginBottom: 12, resize: 'vertical' }}
            />

            <div className="flex flex-col gap-2 mb-3">
              {editing.roles.map((role, i) => (
                <div
                  key={i}
                  className="flex flex-col gap-1.5"
                  style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '0.625rem' }}
                >
                  <div className="flex items-center gap-2">
                    <span className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
                      Role {i + 1}
                    </span>
                    <input
                      value={role.name}
                      onChange={(e) => {
                        const roles = [...editing.roles];
                        roles[i] = { ...role, name: e.target.value };
                        setEditing({ ...editing, roles });
                      }}
                      placeholder="role name (e.g. drafter)"
                      style={inputStyle}
                    />
                    {editing.roles.length > 1 && (
                      <button
                        className="wm-btn wm-btn-ghost"
                        onClick={() => setEditing({ ...editing, roles: editing.roles.filter((_, j) => j !== i) })}
                        title="Remove role"
                      >
                        <Trash2 size={13} />
                      </button>
                    )}
                  </div>
                  <textarea
                    value={role.system_prompt}
                    onChange={(e) => {
                      const roles = [...editing.roles];
                      roles[i] = { ...role, system_prompt: e.target.value };
                      setEditing({ ...editing, roles });
                    }}
                    placeholder="System prompt for this role"
                    rows={3}
                    style={{ ...inputStyle, resize: 'vertical' }}
                  />
                </div>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <button
                className="wm-btn wm-btn-ghost"
                onClick={() => setEditing({ ...editing, roles: [...editing.roles, { name: '', system_prompt: '' }] })}
              >
                <Plus size={14} /> Add role
              </button>
              <div className="flex-1" />
              <button className="wm-btn wm-btn-ghost" onClick={() => setEditing(null)}>
                Cancel
              </button>
              <button className="wm-btn wm-btn-primary" onClick={() => void handleSave()}>
                Save team
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}