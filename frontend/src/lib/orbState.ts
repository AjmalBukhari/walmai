/**
 * Orb state machine — the single source of truth for the signature orb's
 * interaction states (master prompt §4).
 *
 * Inputs (all real, never simulated):
 *  - server voice-loop state (GET /v1/walmai/state — the orb-state bridge)
 *  - live microphone (audioEngine: listening/denied)
 *  - assistant voice playback (audioEngine: playing)
 *  - backend health (disconnected)
 *  - explicit errors (error)
 *
 * Priority: disconnected > error > connecting > listening > speaking >
 *           thinking > idle.
 */

import { useSyncExternalStore } from 'react';
import { audioEngine } from './audioEngine';

export type OrbState =
  | 'idle'
  | 'listening'
  | 'thinking'
  | 'speaking'
  | 'error'
  | 'connecting'
  | 'disconnected';

type Listener = () => void;

class OrbStateMachine {
  private server: OrbState = 'idle';
  private micActive = false;
  private playing = false;
  private healthy = true;
  private connecting = false;
  private errorMessage = '';
  private resolved: OrbState = 'idle';
  private listeners = new Set<Listener>();
  private started = false;
  private timers: number[] = [];
  private unsubAudio: (() => void) | null = null;

  getState(): OrbState {
    return this.resolved;
  }

  getErrorMessage(): string {
    return this.errorMessage;
  }

  subscribe(fn: Listener): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  private notify(): void {
    const next = this.resolve();
    if (next !== this.resolved) {
      this.resolved = next;
      this.listeners.forEach((fn) => {
        try {
          fn();
        } catch {
          /* listener errors never break the machine */
        }
      });
    }
  }

  private resolve(): OrbState {
    if (!this.healthy) return 'disconnected';
    if (this.errorMessage) return 'error';
    if (this.connecting) return 'connecting';
    if (this.micActive) return 'listening';
    if (this.playing) return 'speaking';
    if (this.server === 'thinking') return 'thinking';
    if (this.server === 'speaking') return 'speaking';
    if (this.server === 'listening') return 'listening';
    return 'idle';
  }

  // ------------------------------------------------------------------ inputs

  setServerState(server: OrbState): void {
    if (this.server !== server) {
      this.server = server;
      this.notify();
    }
  }

  setHealthy(healthy: boolean): void {
    if (this.healthy !== healthy) {
      this.healthy = healthy;
      this.notify();
    }
  }

  setConnecting(connecting: boolean): void {
    if (this.connecting !== connecting) {
      this.connecting = connecting;
      this.notify();
    }
  }

  setError(message: string): void {
    if (this.errorMessage !== message) {
      this.errorMessage = message;
      this.notify();
    }
  }

  clearError(): void {
    if (this.errorMessage) {
      this.errorMessage = '';
      this.notify();
    }
  }

  // ------------------------------------------------------------------ wiring

  /** Start all real input polls. Idempotent; call once from the app shell. */
  start(): void {
    if (this.started) return;
    this.started = true;

    // 1. Server voice-loop state (the orb-state bridge)
    const pollServer = async () => {
      try {
        const res = await fetch('/v1/walmai/state', { cache: 'no-store' });
        if (!res.ok) throw new Error(String(res.status));
        const body = (await res.json()) as { state?: string; engine_connected?: boolean };
        // A reachable server WITHOUT a reachable engine is still disconnected —
        // the orb must not pretend to be idle while chat cannot answer.
        if (body.engine_connected === false) {
          this.setHealthy(false);
          return;
        }
        this.setHealthy(true);
        this.setServerState(mapServerState(body.state));
      } catch {
        this.setHealthy(false);
      }
    };
    void pollServer();
    this.timers.push(window.setInterval(pollServer, 1500));

    // 2. Audio engine: mic + playback
    this.unsubAudio = audioEngine.subscribe(() => {
      const s = audioEngine.getState();
      const mic = s === 'listening';
      const playing = s === 'playing';
      if (mic !== this.micActive || playing !== this.playing) {
        this.micActive = mic;
        this.playing = playing;
      }
      if (s === 'denied') this.setError('Microphone permission denied');
      else if (s === 'error') this.setError(audioEngine.getLastError() || 'Audio error');
      else this.clearError();
      this.notify();
    });
  }

  stop(): void {
    this.started = false;
    this.timers.forEach((t) => window.clearInterval(t));
    this.timers = [];
    this.unsubAudio?.();
    this.unsubAudio = null;
  }
}

function mapServerState(state?: string): OrbState {
  switch ((state ?? '').toLowerCase()) {
    case 'hearing':
      return 'listening';
    case 'thinking':
      return 'thinking';
    case 'speaking':
      return 'speaking';
    case 'starting':
      return 'connecting';
    case 'error':
      return 'error';
    case 'paused':
      return 'idle';
    default:
      return 'idle';
  }
}

export const orbMachine = new OrbStateMachine();

/** Reactive orb state for React components. */
export function useOrbState(): OrbState {
  return useSyncExternalStore(
    (cb) => orbMachine.subscribe(cb),
    () => orbMachine.getState(),
    () => orbMachine.getState(),
  );
}