/**
 * WorkflowsPage — user-creatable automation workflows (sequential pipelines).
 *
 * Step types (all real):
 *  - ai        → engine.generate with a {placeholder}-templated prompt
 *  - tool      → a real OpenJarvis tool through the ToolExecutor
 *  - wait      → sleep N seconds
 *  - system    → gated shell command (Settings → System Access)
 *  - condition → safe expression evaluated against the run context
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import { toast } from 'sonner';
import {
  Plus,
  Trash2,
  Play,
  RefreshCw,
  Workflow as WorkflowIcon,
  Loader2,
  X,
} from 'lucide-react';
import type { Workflow, WorkflowStep, WorkflowStepType, WorkflowRun } from '../lib/automation';
import {
  fetchWorkflows,
  saveWorkflow,
  deleteWorkflow,
  runWorkflow,
  fetchWorkflowRuns,
} from '../lib/automation';

const STEP_TYPES: WorkflowStepType[] = ['ai', 'tool', 'wait', 'system', 'condition'];

function emptyStep(): WorkflowStep {
  return { type: 'ai', prompt: '', output_key: '' };
}

function stepSummary(steps: WorkflowStep[]): string {
  if (!steps.length) return 'no steps';
  return steps.map((s) => s.type).join(' → ');
}

export function WorkflowsPage() {
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [runs, setRuns] = useState<WorkflowRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState<Workflow | null>(null);
  const [runningId, setRunningId] = useState<string>('');
  const [lastRun, setLastRun] = useState<WorkflowRun | null>(null);
  const [contextText, setContextText] = useState('{}');

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const [wfs, rn] = await Promise.all([fetchWorkflows(), fetchWorkflowRuns(20)]);
      setWorkflows(wfs);
      setRuns(rn);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to load workflows');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const startCreate = () =>
    setEditing({ id: '', name: '', description: '', steps: [emptyStep()] });

  const handleSave = async () => {
    if (!editing) return;
    if (!editing.name.trim()) {
      toast.error('Workflow name is required');
      return;
    }
    try {
      await saveWorkflow(editing);
      toast.success(`Workflow "${editing.name}" saved`);
      setEditing(null);
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Save failed');
    }
  };

  const handleDelete = async (wf: Workflow) => {
    try {
      await deleteWorkflow(wf.id);
      toast.success('Workflow deleted');
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Delete failed');
    }
  };

  const handleRun = async (wf: Workflow) => {
    setRunningId(wf.id);
    try {
      let ctx: Record<string, unknown> = {};
      try {
        ctx = JSON.parse(contextText || '{}');
      } catch {
        toast.error('Initial context is not valid JSON');
        return;
      }
      const rec = await runWorkflow(wf.id, ctx);
      setLastRun(rec);
      if (rec.ok) toast.success(`Workflow "${rec.name}" completed`);
      else toast.error(`Workflow "${rec.name}" failed — see step details`);
      await refresh();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Run failed');
    } finally {
      setRunningId('');
    }
  };

  const totalRuns = useMemo(() => runs.length, [runs]);

  return (
    <div className="flex-1 overflow-y-auto wm-aurora">
      <div className="px-4 py-6" style={{ maxWidth: 860, margin: '0 auto' }}>
        {/* Header */}
        <div className="flex items-center gap-3 mb-4">
          <div className="flex-1 min-w-0">
            <h1 className="hud-title" style={{ fontSize: '1.25rem', color: 'var(--color-text)' }}>
              Workflows
            </h1>
            <p className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
              {loading ? 'loading…' : `${workflows.length} workflows · ${totalRuns} recent runs`}
            </p>
          </div>
          <button className="wm-btn wm-btn-ghost" onClick={() => void refresh()} title="Refresh">
            <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
          </button>
          <button className="wm-btn wm-btn-primary" onClick={startCreate}>
            <Plus size={15} /> New workflow
          </button>
        </div>

        {/* What is this? — Workflow vs Knowledge, plainly explained */}
        <div className="wm-card mb-4" style={{ padding: '0.75rem 1rem', borderLeft: '3px solid var(--color-accent)' }}>
          <div className="text-sm font-semibold mb-1" style={{ color: 'var(--color-text)' }}>What are Workflows?</div>
          <div className="text-xs" style={{ color: 'var(--color-text-secondary)', lineHeight: 1.6 }}>
            A <strong style={{ color: 'var(--color-text)' }}>Workflow</strong> is an automated step pipeline you build:
            each step runs in order — an AI prompt, a tool call, a wait, a condition, or a system command — and each
            step's result feeds the next via <code className="hud-mono">{'{placeholders}'}</code>. Use them to automate
            repeatable jobs ("summarise this file, then translate it, then save the result").<br />
            <strong style={{ color: 'var(--color-text)' }}>Workflows ≠ Knowledge:</strong> Workflows are <em>what the AI
            does</em> (actions); the <strong style={{ color: 'var(--color-text)' }}>Data Sources</strong> page is <em>what
            the AI knows</em> (information it retrieves from your documents when answering).
          </div>
        </div>

        {/* Initial context for runs */}
        <div className="wm-card mb-4" style={{ padding: '0.75rem' }}>
          <label className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)', display: 'block', marginBottom: 4 }}>
            Initial run context (JSON) — available to steps as {'{key}'} placeholders
          </label>
          <textarea
            value={contextText}
            onChange={(e) => setContextText(e.target.value)}
            rows={2}
            spellCheck={false}
            className="hud-mono"
            style={{
              width: '100%',
              background: 'var(--color-bg-secondary)',
              border: '1px solid var(--color-border)',
              borderRadius: 'var(--radius-md)',
              color: 'var(--color-text)',
              fontSize: '0.75rem',
              padding: '0.5rem',
              resize: 'vertical',
            }}
          />
        </div>

        {/* Workflow list */}
        {!loading && workflows.length === 0 && (
          <div className="wm-card flex flex-col items-center gap-3 py-14 text-center">
            <WorkflowIcon size={28} style={{ color: 'var(--color-text-tertiary)' }} />
            <div style={{ color: 'var(--color-text-secondary)', fontSize: '0.875rem' }}>
              No workflows yet — create your first automation pipeline.
            </div>
            <button className="wm-btn wm-btn-primary" onClick={startCreate}>
              <Plus size={15} /> New workflow
            </button>
          </div>
        )}

        <div className="flex flex-col gap-2 mb-6">
          {workflows.map((wf) => (
            <div key={wf.id} className="wm-card" style={{ padding: '0.75rem 0.875rem' }}>
              <div className="flex items-center gap-2">
                <div className="flex-1 min-w-0">
                  <div style={{ color: 'var(--color-text)', fontSize: '0.875rem', fontWeight: 500 }} className="truncate">
                    {wf.name}
                  </div>
                  <div className="hud-mono truncate" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
                    {wf.steps.length} steps · {stepSummary(wf.steps)}
                  </div>
                </div>
                <button
                  className="wm-btn wm-btn-primary"
                  onClick={() => void handleRun(wf)}
                  disabled={runningId === wf.id}
                  title="Run now"
                >
                  {runningId === wf.id ? <Loader2 size={14} className="animate-spin" /> : <Play size={14} />}
                  Run
                </button>
                <button className="wm-btn wm-btn-ghost" onClick={() => setEditing({ ...wf, steps: [...wf.steps] })} title="Edit">
                  Edit
                </button>
                <button className="wm-btn wm-btn-ghost" onClick={() => void handleDelete(wf)} title="Delete">
                  <Trash2 size={14} />
                </button>
              </div>
            </div>
          ))}
        </div>

        {/* Last run detail */}
        {lastRun && (
          <div className="wm-card mb-6" style={{ padding: '0.75rem' }}>
            <div className="flex items-center gap-2 mb-2">
              <span
                className="px-2 py-0.5 rounded-full"
                style={{
                  fontSize: '0.6875rem',
                  background: lastRun.ok ? 'var(--color-success, #22c55e)20' : 'var(--color-error, #ef4444)20',
                  color: lastRun.ok ? 'var(--color-success, #22c55e)' : 'var(--color-error, #ef4444)',
                }}
              >
                {lastRun.ok ? 'success' : 'failed'}
              </span>
              <span className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
                {lastRun.name} · {lastRun.duration}s
              </span>
              <div className="flex-1" />
              <button className="wm-btn wm-btn-ghost" onClick={() => setLastRun(null)} title="Close">
                <X size={14} />
              </button>
            </div>
            <div className="flex flex-col gap-1">
              {lastRun.steps.map((s, i) => (
                <div key={i} className="hud-mono flex items-start gap-2" style={{ fontSize: '0.6875rem' }}>
                  <span style={{ color: s.ok ? 'var(--color-success, #22c55e)' : 'var(--color-error, #ef4444)' }}>
                    {s.ok ? '✓' : '✗'}
                  </span>
                  <span style={{ color: 'var(--color-text-tertiary)' }}>[{s.type}]</span>
                  <span style={{ color: 'var(--color-text-secondary)' }} className="break-all">{s.detail}</span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Run history */}
        {runs.length > 0 && (
          <>
            <h2 className="hud-label mb-2" style={{ fontSize: '0.75rem', color: 'var(--color-text-tertiary)' }}>
              Recent runs
            </h2>
            <div className="flex flex-col gap-1 mb-4">
              {runs.slice(0, 10).map((r, i) => (
                <div key={i} className="hud-mono flex items-center gap-2" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
                  <span style={{ color: r.ok ? 'var(--color-success, #22c55e)' : 'var(--color-error, #ef4444)' }}>
                    {r.ok ? '✓' : '✗'}
                  </span>
                  <span style={{ color: 'var(--color-text-secondary)' }}>{r.name}</span>
                  <span>{new Date(r.started * 1000).toLocaleString()}</span>
                  <span>{r.duration}s</span>
                  <span>{r.steps.length} steps</span>
                </div>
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
                {editing.id ? 'Edit workflow' : 'New workflow'}
              </h2>
              <button className="wm-btn wm-btn-ghost" onClick={() => setEditing(null)} title="Close">
                <X size={15} />
              </button>
            </div>
            <input
              value={editing.name}
              onChange={(e) => setEditing({ ...editing, name: e.target.value })}
              placeholder="Workflow name"
              style={{
                width: '100%',
                background: 'var(--color-bg-secondary)',
                border: '1px solid var(--color-border)',
                borderRadius: 'var(--radius-md)',
                color: 'var(--color-text)',
                fontSize: '0.875rem',
                padding: '0.5rem 0.625rem',
                marginBottom: 8,
              }}
            />
            <textarea
              value={editing.description ?? ''}
              onChange={(e) => setEditing({ ...editing, description: e.target.value })}
              placeholder="Description (optional)"
              rows={2}
              style={{
                width: '100%',
                background: 'var(--color-bg-secondary)',
                border: '1px solid var(--color-border)',
                borderRadius: 'var(--radius-md)',
                color: 'var(--color-text)',
                fontSize: '0.8125rem',
                padding: '0.5rem 0.625rem',
                marginBottom: 12,
                resize: 'vertical',
              }}
            />

            <div className="flex flex-col gap-2 mb-3">
              {editing.steps.map((step, i) => (
                <StepEditor
                  key={i}
                  step={step}
                  index={i}
                  onChange={(next) => {
                    const steps = [...editing.steps];
                    steps[i] = next;
                    setEditing({ ...editing, steps });
                  }}
                  onRemove={() => {
                    const steps = editing.steps.filter((_, j) => j !== i);
                    setEditing({ ...editing, steps });
                  }}
                />
              ))}
            </div>

            <div className="flex items-center gap-2">
              <button
                className="wm-btn wm-btn-ghost"
                onClick={() => setEditing({ ...editing, steps: [...editing.steps, emptyStep()] })}
              >
                <Plus size={14} /> Add step
              </button>
              <div className="flex-1" />
              <button className="wm-btn wm-btn-ghost" onClick={() => setEditing(null)}>
                Cancel
              </button>
              <button className="wm-btn wm-btn-primary" onClick={() => void handleSave()}>
                Save workflow
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Step editor row
// ---------------------------------------------------------------------------

const inputStyle: React.CSSProperties = {
  width: '100%',
  background: 'var(--color-bg-secondary)',
  border: '1px solid var(--color-border)',
  borderRadius: 'var(--radius-md)',
  color: 'var(--color-text)',
  fontSize: '0.8125rem',
  padding: '0.4rem 0.5rem',
};

function StepEditor({
  step,
  index,
  onChange,
  onRemove,
}: {
  step: WorkflowStep;
  index: number;
  onChange: (next: WorkflowStep) => void;
  onRemove: () => void;
}) {
  const set = (patch: Partial<WorkflowStep>) => onChange({ ...step, ...patch });
  return (
    <div
      className="flex flex-col gap-1.5"
      style={{ border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)', padding: '0.625rem' }}
    >
      <div className="flex items-center gap-2">
        <span className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
          #{index + 1}
        </span>
        <select
          value={step.type}
          onChange={(e) => onChange({ ...emptyStep(), type: e.target.value as WorkflowStepType })}
          style={{ ...inputStyle, width: 'auto' }}
        >
          {STEP_TYPES.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
        <div className="flex-1" />
        <button className="wm-btn wm-btn-ghost" onClick={onRemove} title="Remove step">
          <Trash2 size={13} />
        </button>
      </div>

      {step.type === 'ai' && (
        <>
          <textarea
            value={step.prompt ?? ''}
            onChange={(e) => set({ prompt: e.target.value })}
            placeholder="Prompt — use {key} placeholders from the context"
            rows={2}
            style={{ ...inputStyle, resize: 'vertical' }}
          />
          <div className="flex gap-2">
            <input value={step.output_key ?? ''} onChange={(e) => set({ output_key: e.target.value })} placeholder="output_key (e.g. answer)" style={inputStyle} />
            <input value={step.system ?? ''} onChange={(e) => set({ system: e.target.value })} placeholder="system prompt (optional)" style={inputStyle} />
          </div>
        </>
      )}

      {step.type === 'tool' && (
        <>
          <input value={step.tool ?? ''} onChange={(e) => set({ tool: e.target.value })} placeholder="tool name (e.g. calculator, web_search, file_read)" style={inputStyle} />
          <textarea
            value={step.args ?? '{}'}
            onChange={(e) => set({ args: e.target.value })}
            placeholder='args JSON — e.g. {"expression": "6*7"}'
            rows={2}
            spellCheck={false}
            className="hud-mono"
            style={{ ...inputStyle, resize: 'vertical' }}
          />
          <input value={step.output_key ?? ''} onChange={(e) => set({ output_key: e.target.value })} placeholder="output_key (optional)" style={inputStyle} />
        </>
      )}

      {step.type === 'wait' && (
        <input
          type="number"
          min={0}
          max={3600}
          value={step.seconds ?? 1}
          onChange={(e) => set({ seconds: Number(e.target.value) })}
          placeholder="seconds"
          style={inputStyle}
        />
      )}

      {step.type === 'system' && (
        <>
          <input value={step.command ?? ''} onChange={(e) => set({ command: e.target.value })} placeholder="shell command (requires System Access in Settings)" style={inputStyle} />
          <input value={step.output_key ?? ''} onChange={(e) => set({ output_key: e.target.value })} placeholder="output_key (optional)" style={inputStyle} />
        </>
      )}

      {step.type === 'condition' && (
        <>
          <input value={step.expr ?? ''} onChange={(e) => set({ expr: e.target.value })} placeholder="expression — e.g. answer != '' and math == '42'" style={inputStyle} />
          <input value={step.output_key ?? ''} onChange={(e) => set({ output_key: e.target.value })} placeholder="output_key (optional)" style={inputStyle} />
        </>
      )}
    </div>
  );
}