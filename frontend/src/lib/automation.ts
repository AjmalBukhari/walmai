// WalmAI automation API client — workflows, teams, schedules, skills,
// system access and the custom llama.cpp endpoint. All strings English.

async function jsonFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) {
    let detail = '';
    try {
      const body = await res.json();
      detail = body?.error ? String(body.error) : '';
    } catch {
      /* non-JSON error body */
    }
    throw new Error(detail || `Request failed: ${res.status}`);
  }
  return (await res.json()) as T;
}

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export type WorkflowStepType = 'ai' | 'tool' | 'wait' | 'system' | 'condition';

export interface WorkflowStep {
  type: WorkflowStepType;
  prompt?: string;
  system?: string;
  output_key?: string;
  model?: string;
  tool?: string;
  args?: string;
  seconds?: number;
  command?: string;
  timeout?: number;
  expr?: string;
  stop_on_false?: boolean;
}

export interface Workflow {
  id: string;
  name: string;
  description?: string;
  created?: number;
  updated?: number;
  steps: WorkflowStep[];
}

export interface WorkflowRun {
  wf_id: string;
  name: string;
  started: number;
  finished: number;
  duration: number;
  ok: boolean;
  steps: Array<{ i: number; type: string; ok: boolean; detail: string }>;
  context: Record<string, string>;
}

export interface Team {
  id: string;
  name: string;
  description?: string;
  created?: number;
  roles: Array<{ name: string; system_prompt: string }>;
}

export interface TeamRun {
  team_id: string;
  team_name: string;
  task: string;
  outputs: Array<{ role: string; output: string }>;
  started: number;
  finished: number;
}

export interface ScheduledTask {
  id: string;
  prompt: string;
  schedule_type: 'once' | 'interval' | 'cron';
  schedule_value: string;
  status: string;
  next_run: string | null;
  last_run: string | null;
  agent: string;
  tools: string;
  metadata: Record<string, unknown>;
}

export interface SkillRunLog {
  task_id: string;
  started_at: string;
  finished_at: string;
  success: boolean | number;
  result: string;
  error: string;
}

export interface InstalledSkill {
  name: string;
  version?: string;
  description: string;
  steps: number;
  source: string;
}

export interface LibrarySkill {
  name: string;
  description: string;
  category: string;
  path: string;
  root: string;
  active: boolean;
  source: string;
}

export interface SkillsPayload {
  installed: InstalledSkill[];
  library: LibrarySkill[];
  active: string[];
  library_dirs: string[];
}

export interface SystemVitals {
  cpu_percent?: number;
  ram?: { used: number; total: number; percent: number };
  disk?: { used: number; total: number; percent: number; drive: string };
  uptime_s?: number;
  battery?: { percent: number; plugged_in: boolean } | null;
  os?: string;
  hostname?: string;
}

export interface ForegroundWindow {
  title: string;
  hwnd: number;
  x: number | null;
  y: number | null;
  width: number | null;
  height: number | null;
}

export interface SystemInfo {
  platform: string;
  supported: boolean;
  access_enabled: boolean;
  screen: Record<string, number>;
  cursor: { x: number; y: number };
  audit_entries: number;
  vitals?: SystemVitals;
  foreground_window?: ForegroundWindow | null;
  volume?: number | null;
}

export interface AuditEntry {
  ts: number;
  action: string;
  detail: string;
}

// ---------------------------------------------------------------------------
// Workflows
// ---------------------------------------------------------------------------

export async function fetchWorkflows(): Promise<Workflow[]> {
  const body = await jsonFetch<{ workflows: Workflow[] }>('/v1/walmai/workflows');
  return body.workflows ?? [];
}

export async function saveWorkflow(wf: Partial<Workflow>): Promise<Workflow> {
  const body = await jsonFetch<{ ok: boolean; workflow: Workflow }>('/v1/walmai/workflows', {
    method: 'POST',
    body: JSON.stringify(wf),
  });
  return body.workflow;
}

export async function deleteWorkflow(id: string): Promise<void> {
  await jsonFetch(`/v1/walmai/workflows/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

export async function runWorkflow(id: string, context: Record<string, unknown> = {}): Promise<WorkflowRun> {
  return jsonFetch<WorkflowRun>(`/v1/walmai/workflows/${encodeURIComponent(id)}/run`, {
    method: 'POST',
    body: JSON.stringify({ context }),
  });
}

export async function fetchWorkflowRuns(limit = 50): Promise<WorkflowRun[]> {
  const body = await jsonFetch<{ runs: WorkflowRun[] }>(`/v1/walmai/workflows/runs?limit=${limit}`);
  return body.runs ?? [];
}

// ---------------------------------------------------------------------------
// Teams
// ---------------------------------------------------------------------------

export async function fetchTeams(): Promise<Team[]> {
  const body = await jsonFetch<{ teams: Team[] }>('/v1/walmai/teams');
  return body.teams ?? [];
}

export async function saveTeam(team: Partial<Team>): Promise<Team> {
  const body = await jsonFetch<{ ok: boolean; team: Team }>('/v1/walmai/teams', {
    method: 'POST',
    body: JSON.stringify(team),
  });
  return body.team;
}

export async function deleteTeam(id: string): Promise<void> {
  await jsonFetch(`/v1/walmai/teams/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

export async function runTeam(id: string, task: string): Promise<TeamRun> {
  return jsonFetch<TeamRun>(`/v1/walmai/teams/${encodeURIComponent(id)}/run`, {
    method: 'POST',
    body: JSON.stringify({ task }),
  });
}

export async function fetchTeamRuns(teamId = '', limit = 20): Promise<TeamRun[]> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (teamId) params.set('team_id', teamId);
  const body = await jsonFetch<{ runs: TeamRun[] }>(`/v1/walmai/teams/runs?${params}`);
  return body.runs ?? [];
}

// ---------------------------------------------------------------------------
// Schedules
// ---------------------------------------------------------------------------

export async function fetchSchedules(): Promise<ScheduledTask[]> {
  const body = await jsonFetch<{ tasks: ScheduledTask[] }>('/v1/walmai/schedules');
  return body.tasks ?? [];
}

export async function createSchedule(input: {
  prompt: string;
  schedule_type: 'once' | 'interval' | 'cron';
  schedule_value: string;
  agent?: string;
  tools?: string;
  timezone?: string;
}): Promise<ScheduledTask> {
  const body = await jsonFetch<{ ok: boolean; task: ScheduledTask }>('/v1/walmai/schedules', {
    method: 'POST',
    body: JSON.stringify(input),
  });
  return body.task;
}

export async function pauseSchedule(id: string): Promise<void> {
  await jsonFetch(`/v1/walmai/schedules/${encodeURIComponent(id)}/pause`, { method: 'POST' });
}

export async function resumeSchedule(id: string): Promise<void> {
  await jsonFetch(`/v1/walmai/schedules/${encodeURIComponent(id)}/resume`, { method: 'POST' });
}

export async function cancelSchedule(id: string): Promise<void> {
  await jsonFetch(`/v1/walmai/schedules/${encodeURIComponent(id)}/cancel`, { method: 'POST' });
}

export async function deleteSchedule(id: string): Promise<void> {
  await jsonFetch(`/v1/walmai/schedules/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

export async function runScheduleNow(id: string): Promise<{ ok: boolean }> {
  return jsonFetch(`/v1/walmai/schedules/${encodeURIComponent(id)}/run-now`, { method: 'POST' });
}

export async function fetchScheduleRuns(id: string, limit = 20): Promise<SkillRunLog[]> {
  const body = await jsonFetch<{ runs: SkillRunLog[] }>(
    `/v1/walmai/schedules/${encodeURIComponent(id)}/runs?limit=${limit}`,
  );
  return body.runs ?? [];
}

// ---------------------------------------------------------------------------
// Skills
// ---------------------------------------------------------------------------

export async function fetchSkills(): Promise<SkillsPayload> {
  return jsonFetch<SkillsPayload>('/v1/walmai/skills');
}

export async function createSkill(input: {
  name: string;
  description: string;
  steps: Array<{ tool: string; args: string; output_key?: string }>;
}): Promise<{ ok: boolean; path: string }> {
  return jsonFetch('/v1/walmai/skills', { method: 'POST', body: JSON.stringify(input) });
}

export async function deleteSkill(name: string): Promise<void> {
  await jsonFetch(`/v1/walmai/skills/${encodeURIComponent(name)}`, { method: 'DELETE' });
}

export async function runSkill(name: string, context: Record<string, unknown> = {}): Promise<{
  skill: string;
  success: boolean;
  steps: Array<{ tool: string; content: string; success: boolean }>;
  context: Record<string, string>;
}> {
  return jsonFetch(`/v1/walmai/skills/${encodeURIComponent(name)}/run`, {
    method: 'POST',
    body: JSON.stringify({ context }),
  });
}

export async function updateLibraryDir(path: string, remove = false): Promise<{ ok: boolean; library_dirs: string[] }> {
  return jsonFetch('/v1/walmai/skills/library-dirs', {
    method: 'POST',
    body: JSON.stringify({ path, remove }),
  });
}

export async function activateSkills(names: string[]): Promise<{ ok: boolean; active: string[] }> {
  return jsonFetch('/v1/walmai/skills/activate', { method: 'POST', body: JSON.stringify({ names }) });
}

// ---------------------------------------------------------------------------
// System access
// ---------------------------------------------------------------------------

export async function fetchSystemInfo(): Promise<SystemInfo> {
  return jsonFetch<SystemInfo>('/v1/walmai/system/info');
}

export async function setSystemAccess(enabled: boolean): Promise<{ ok: boolean; access_enabled: boolean }> {
  return jsonFetch('/v1/walmai/system/access', {
    method: 'POST',
    body: JSON.stringify({ enabled }),
  });
}

export async function takeScreenshot(): Promise<{ ok: boolean; mime: string; bytes: number; data: string }> {
  return jsonFetch('/v1/walmai/system/screenshot', { method: 'POST' });
}

export async function mouseAction(input: {
  action: 'move' | 'click' | 'scroll';
  x?: number;
  y?: number;
  button?: string;
  clicks?: number;
  amount?: number;
}): Promise<{ ok: boolean }> {
  return jsonFetch('/v1/walmai/system/mouse', { method: 'POST', body: JSON.stringify(input) });
}

export async function keyboardAction(input: { text?: string; key?: string }): Promise<{ ok: boolean }> {
  return jsonFetch('/v1/walmai/system/keyboard', { method: 'POST', body: JSON.stringify(input) });
}

export async function launchTarget(target: string): Promise<{ ok: boolean }> {
  return jsonFetch('/v1/walmai/system/launch', { method: 'POST', body: JSON.stringify({ target }) });
}

export async function fetchAudit(limit = 50): Promise<AuditEntry[]> {
  const body = await jsonFetch<{ entries: AuditEntry[] }>(`/v1/walmai/system/audit?limit=${limit}`);
  return body.entries ?? [];
}

export async function clearAudit(): Promise<{ ok: boolean; removed: number }> {
  return jsonFetch('/v1/walmai/system/audit', { method: 'DELETE' });
}

export async function fetchVolume(): Promise<{ volume: number | null }> {
  return jsonFetch('/v1/walmai/system/volume');
}

export async function postVolume(input: {
  action: 'up' | 'down' | 'mute' | 'set';
  level?: number;
  steps?: number;
}): Promise<{ ok: boolean; volume: number | null }> {
  return jsonFetch('/v1/walmai/system/volume', { method: 'POST', body: JSON.stringify(input) });
}

export async function postMedia(action: string): Promise<{ ok: boolean }> {
  return jsonFetch('/v1/walmai/system/media', { method: 'POST', body: JSON.stringify({ action }) });
}

export async function fetchWindow(): Promise<ForegroundWindow> {
  return jsonFetch<ForegroundWindow>('/v1/walmai/system/window');
}

export async function postWindow(input: {
  action: 'minimize' | 'maximize' | 'restore' | 'move' | 'resize';
  x?: number;
  y?: number;
  width?: number;
  height?: number;
}): Promise<ForegroundWindow> {
  return jsonFetch('/v1/walmai/system/window', { method: 'POST', body: JSON.stringify(input) });
}

export async function postPower(action: 'lock' | 'sleep' | 'shutdown' | 'cancel_shutdown'): Promise<{ ok: boolean; result: string }> {
  return jsonFetch('/v1/walmai/system/power', { method: 'POST', body: JSON.stringify({ action }) });
}

// ---------------------------------------------------------------------------
// Inference — custom llama.cpp endpoint
// ---------------------------------------------------------------------------

export async function fetchLlamaCpp(): Promise<{ host: string; api_key_set: boolean }> {
  return jsonFetch('/v1/walmai/inference/llamacpp');
}

export async function setLlamaCpp(input: {
  host?: string;
  api_key?: string;
  clear?: boolean;
}): Promise<{ ok: boolean; host: string; api_key_set: boolean; restart_required: boolean }> {
  return jsonFetch('/v1/walmai/inference/llamacpp', { method: 'POST', body: JSON.stringify(input) });
}

// ---------------------------------------------------------------------------
// Inference — provider / model preference (authoritative engine choice)
// ---------------------------------------------------------------------------

export interface ProviderStatus {
  provider: string;
  model: string;
  base_url: string;
  api_key_set: boolean;
  engines: string[];
  /** What the RUNNING server uses right now (after Save & apply). */
  active: { engine: string; model: string };
}

export interface ProviderSetResult {
  ok: boolean;
  provider: string;
  model: string;
  base_url: string;
  api_key_set: boolean;
  /** True when the new engine was hot-swapped into the running server. */
  applied: boolean;
  active_engine: string;
  active_model: string;
  apply_error: string;
  restart_required: boolean;
}

export async function fetchProvider(): Promise<ProviderStatus> {
  return jsonFetch('/v1/walmai/inference/provider');
}

export async function setProvider(input: {
  provider?: string;
  model?: string;
  base_url?: string;
  api_key?: string;
}): Promise<ProviderSetResult> {
  return jsonFetch('/v1/walmai/inference/provider', { method: 'POST', body: JSON.stringify(input) });
}

/** Models the RUNNING engine actually serves (model dropdown auto-fetch). */
export interface LiveModels {
  ok: boolean;
  engine: string;
  active_model: string;
  models: string[];
}

export async function fetchLiveModels(): Promise<LiveModels> {
  return jsonFetch('/v1/walmai/inference/models');
}

export interface ProviderTestResult {
  ok: boolean;
  provider?: string;
  url?: string;
  model_count?: number;
  models?: string[];
  error?: string;
  latency_ms?: number;
}

/** Actually connect to the chosen provider and list its models — a real check. */
export async function testProvider(input: {
  provider: string;
  base_url?: string;
  api_key?: string;
}): Promise<ProviderTestResult> {
  const res = await fetch('/v1/walmai/inference/test', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok && body?.error) return { ok: false, error: String(body.error) };
  return body as ProviderTestResult;
}

// ---------------------------------------------------------------------------
// Orb overlay theme colour
// ---------------------------------------------------------------------------

export async function fetchOrbColor(): Promise<string> {
  const body = await jsonFetch<{ color: string }>('/v1/walmai/orb-color');
  return body.color;
}

export async function setOrbColor(color: string): Promise<string> {
  const body = await jsonFetch<{ ok: boolean; color: string }>('/v1/walmai/orb-color', {
    method: 'POST',
    body: JSON.stringify({ color }),
  });
  return body.color;
}