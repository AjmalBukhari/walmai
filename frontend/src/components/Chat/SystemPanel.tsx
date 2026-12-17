import { useState, useEffect, useCallback } from 'react';
import {
  Zap,
  Activity,
  Thermometer,
  Cloud,
  HardDrive,
  Hash,
  X,
} from 'lucide-react';
import { useAppStore } from '../../lib/store';
import { getBase, authHeaders, fetchWalmaiSavings, type WalmaiSavings } from '../../lib/api';

interface EnergyData {
  total_energy_j?: number;
  energy_per_token_j?: number;
  avg_power_w?: number;
  cpu_temp_c?: number | null;
  gpu_temp_c?: number | null;
}

interface TelemetryStats {
  total_requests?: number;
  total_tokens?: number;
}

export function SystemPanel() {
  const toggleSystemPanel = useAppStore((s) => s.toggleSystemPanel);
  const liveEnergy = useAppStore((s) => s.liveEnergy);
  const [energy, setEnergy] = useState<EnergyData | null>(null);
  const [telemetry, setTelemetry] = useState<TelemetryStats | null>(null);
  const [wsavings, setWsavings] = useState<WalmaiSavings | null>(null);

  const fetchData = useCallback(async () => {
    try {
      const base = getBase();
      const [energyRes, telRes, wsavingsRes] = await Promise.allSettled([
        fetch(`${base}/v1/telemetry/energy`, { headers: authHeaders() }).then((r) => (r.ok ? r.json() : null)),
        fetch(`${base}/v1/telemetry/stats`, { headers: authHeaders() }).then((r) => (r.ok ? r.json() : null)),
        fetchWalmaiSavings(),
      ]);
      if (energyRes.status === 'fulfilled' && energyRes.value) {
        setEnergy(energyRes.value as EnergyData);
      }
      if (telRes.status === 'fulfilled' && telRes.value) {
        setTelemetry(telRes.value as TelemetryStats);
      }
      if (wsavingsRes.status === 'fulfilled' && wsavingsRes.value) {
        setWsavings(wsavingsRes.value as WalmaiSavings);
      }
    } catch {
      // best-effort
    }
  }, []);

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 3000);
    return () => clearInterval(interval);
  }, [fetchData]);

  return (
    <div
      className="flex flex-col h-full overflow-y-auto"
      style={{
        width: 280,
        minWidth: 280,
        background: 'var(--color-bg)',
        borderLeft: '1px solid var(--color-border)',
      }}
    >
      {/* Header */}
      <div
        className="flex items-center justify-between px-4 py-3 shrink-0"
        style={{ borderBottom: '1px solid var(--color-border)' }}
      >
        <span className="text-xs font-semibold tracking-wide uppercase" style={{ color: 'var(--color-text-secondary)' }}>
          System
        </span>
        <button
          onClick={toggleSystemPanel}
          className="p-1 rounded-md transition-colors cursor-pointer"
          style={{ color: 'var(--color-text-tertiary)' }}
          title="Close panel"
        >
          <X size={14} />
        </button>
      </div>

      <div className="flex flex-col gap-4 p-4">
        {/* Session Stats */}
        <section>
          <h4 className="text-[11px] font-medium uppercase tracking-wide mb-2" style={{ color: 'var(--color-text-tertiary)' }}>
            Session
          </h4>
          <div className="grid grid-cols-2 gap-2">
            <MiniStat icon={Hash} label="Requests" value={String(wsavings?.session.calls ?? telemetry?.total_requests ?? 0)} />
            <MiniStat icon={Hash} label="Tokens" value={formatNumber(wsavings?.session.tokens ?? telemetry?.total_tokens ?? 0)} />
          </div>
        </section>

        {/* Device — real hardware readings; temps appear only when a sensor
            actually answers (NVML for GPU, WMI for CPU). */}
        <section>
          <h4 className="text-[11px] font-medium uppercase tracking-wide mb-2" style={{ color: 'var(--color-text-tertiary)' }}>
            Device
          </h4>
          <div className="grid grid-cols-2 gap-2">
            {energy?.cpu_temp_c != null && (
              <MiniStat icon={Thermometer} label="CPU Temp" value={String(Math.round(energy.cpu_temp_c))} unit="°C" />
            )}
            {energy?.gpu_temp_c != null && (
              <MiniStat icon={Thermometer} label="GPU Temp" value={String(Math.round(energy.gpu_temp_c))} unit="°C" />
            )}
            <MiniStat
              icon={Zap}
              label="Power"
              value={(liveEnergy?.power_w ?? energy?.avg_power_w ?? 0).toFixed(1)}
              unit="W"
            />
            <MiniStat
              icon={Activity}
              label="Energy"
              value={(
                ((liveEnergy?.energy_j ?? energy?.total_energy_j ?? 0) / 1000)
              ).toFixed(1)}
              unit="kJ"
            />
          </div>
        </section>


        {/* Session cost — REAL data only: $0 API cost for local inference,
            measured energy, the engines actually called. No default rate
            card, no invented prices. */}
        <section>
          <h4 className="text-[11px] font-medium uppercase tracking-wide mb-2" style={{ color: 'var(--color-text-tertiary)' }}>
            Session cost
          </h4>

          {/* Local */}
          <div
            className="flex items-center gap-2 rounded-lg px-3 py-2 mb-2"
            style={{ background: 'var(--color-accent-subtle)', border: '1px solid var(--color-accent)' }}
          >
            <HardDrive size={14} style={{ color: 'var(--color-accent)' }} />
            <div className="flex-1 min-w-0">
              <div className="text-xs font-medium truncate" style={{ color: 'var(--color-text)' }}>Local (your hardware)</div>
              {(wsavings?.local.engines.length ?? 0) > 0 ? (
                <div className="text-[10px] truncate" style={{ color: 'var(--color-text-tertiary)' }}>
                  {wsavings!.local.engines
                    .map(
                      (e) =>
                        `${e.engine} · ${e.tokens} tok${e.throughput_tok_s > 0 ? ` · ${e.throughput_tok_s} tok/s` : ''}`,
                    )
                    .join(' · ')}
                </div>
              ) : (
                <div className="text-[10px]" style={{ color: 'var(--color-text-tertiary)' }}>
                  no inference yet this session
                </div>
              )}
            </div>
            <div className="text-right shrink-0">
              <div className="text-sm font-semibold" style={{ color: 'var(--color-success)' }}>
                ${wsavings?.local.api_cost_usd.toFixed(4) ?? '0.0000'}
              </div>
              <div className="text-[9px]" style={{ color: 'var(--color-text-tertiary)' }}>API cost</div>
            </div>
          </div>

          {/* Measured energy — real NVML-backed joules from this session */}
          <div
            className="flex items-center gap-2 rounded-lg px-3 py-2 mb-2"
            style={{ background: 'var(--color-bg-secondary)', border: '1px solid transparent' }}
          >
            <Zap size={14} style={{ color: 'var(--color-text-tertiary)' }} />
            <div className="flex-1 text-xs" style={{ color: 'var(--color-text-secondary)' }}>
              Measured energy (session)
            </div>
            <div className="text-xs font-mono" style={{ color: 'var(--color-text)' }}>
              {((wsavings?.session.energy_joules ?? 0) / 1000).toFixed(1)} kJ
            </div>
          </div>

          {/* Cloud — only shown when the session ACTUALLY called cloud engines */}
          {(wsavings?.cloud.calls ?? 0) > 0 ? (
            <div className="flex flex-col gap-1.5">
              {wsavings!.cloud.engines.map((e) => (
                <div
                  key={e.engine}
                  className="flex items-center gap-2 rounded-lg px-3 py-2"
                  style={{ background: 'var(--color-bg-secondary)', border: '1px solid transparent' }}
                >
                  <Cloud size={14} style={{ color: 'var(--color-text-tertiary)' }} />
                  <div className="flex-1 min-w-0">
                    <div className="text-xs truncate" style={{ color: 'var(--color-text-secondary)' }}>
                      Cloud · {e.engine}
                    </div>
                    <div className="text-[10px] truncate" style={{ color: 'var(--color-text-tertiary)' }}>
                      {e.calls} call{e.calls === 1 ? '' : 's'} · {e.tokens} tokens
                    </div>
                  </div>
                </div>
              ))}
              <div className="text-[10px] px-1" style={{ color: 'var(--color-text-tertiary)' }}>
                Cloud billing lives in your provider dashboard — WalmAI never invents prices.
              </div>
            </div>
          ) : (
            <div className="text-[11px] px-1" style={{ color: 'var(--color-text-tertiary)' }}>
              {(wsavings?.session.calls ?? 0) > 0
                ? 'No cloud API calls this session — 100% on your hardware.'
                : 'No usage yet this session — chat with your AI and the real costs appear here.'}
            </div>
          )}


        </section>
      </div>
    </div>
  );
}

function MiniStat({
  icon: Icon,
  label,
  value,
  unit,
}: {
  icon: typeof Zap;
  label: string;
  value: string;
  unit?: string;
}) {
  return (
    <div
      className="rounded-lg px-2.5 py-2"
      style={{ background: 'var(--color-bg-secondary)', border: '1px solid var(--color-border)' }}
    >
      <div className="flex items-center gap-1 mb-0.5">
        <Icon size={10} style={{ color: 'var(--color-accent)' }} />
        <span className="text-[10px]" style={{ color: 'var(--color-text-tertiary)' }}>
          {label}
        </span>
      </div>
      <div className="text-sm font-semibold" style={{ color: 'var(--color-text)' }}>
        {value}
        {unit && (
          <span className="text-[10px] font-normal ml-0.5" style={{ color: 'var(--color-text-tertiary)' }}>
            {unit}
          </span>
        )}
      </div>
    </div>
  );
}

function formatNumber(n: number): string {
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(1) + 'M';
  if (n >= 1_000) return (n / 1_000).toFixed(1) + 'K';
  return String(n);
}