/**
 * WalmAI audio engine — REAL audio in, REAL audio out. (Master prompt §5)
 *
 * Web Audio plumbing for the signature experience:
 *  - Microphone capture -> AnalyserNode (listening state, orb + visualizers)
 *  - TTS/voice playback  -> AnalyserNode (speaking state, sync to the voice)
 *
 * No random waveforms anywhere: every visual reads actual analyser data.
 * The AudioContext is created lazily on a user gesture (browser autoplay
 * policy); mic permission failures surface as a 'denied' state, never a crash.
 */

import { useSyncExternalStore } from 'react';

export type AudioEngineState =
  | 'inactive' // mic off, nothing playing
  | 'requesting' // waiting for mic permission
  | 'listening' // mic live
  | 'denied' // mic permission refused
  | 'error' // capture/playback failed
  | 'playing'; // assistant voice is playing

type Listener = () => void;

class AudioEngine {
  private ctx: AudioContext | null = null;
  private micStream: MediaStream | null = null;
  private micSource: MediaStreamAudioSourceNode | null = null;
  private micAnalyser: AnalyserNode | null = null;
  private outAnalyser: AnalyserNode | null = null;
  private outGain: GainNode | null = null;
  private micTime: Uint8Array<ArrayBuffer> | null = null;
  private outTime: Uint8Array<ArrayBuffer> | null = null;
  private listeners = new Set<Listener>();
  private state: AudioEngineState = 'inactive';
  private lastError = '';
  private levelLoopId = 0;

  /** Smoothed 0..1 levels — read inside rAF loops (no React re-render per frame). */
  readonly level = { mic: 0, out: 0 };

  // ---------------------------------------------------------------- context

  /** Create/resume the AudioContext. Call from a user gesture. */
  ensureContext(): AudioContext | null {
    try {
      if (!this.ctx) {
        const Ctor =
          window.AudioContext ??
          (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
        if (!Ctor) return null;
        this.ctx = new Ctor();
        // Output analyser chain: source -> outAnalyser -> gain -> speakers
        this.outAnalyser = this.ctx.createAnalyser();
        this.outAnalyser.fftSize = 512;
        this.outAnalyser.smoothingTimeConstant = 0.75;
        this.outTime = new Uint8Array(this.outAnalyser.fftSize);
        this.outGain = this.ctx.createGain();
        this.outGain.gain.value = 1;
        this.outAnalyser.connect(this.outGain);
        this.outGain.connect(this.ctx.destination);
      }
      if (this.ctx.state === 'suspended') void this.ctx.resume();
      return this.ctx;
    } catch {
      return null;
    }
  }

  get contextState(): string {
    return this.ctx?.state ?? 'none';
  }

  // -------------------------------------------------------------------- mic

  async startMic(): Promise<boolean> {
    if (this.state === 'listening') return true;
    const ctx = this.ensureContext();
    if (!ctx) {
      this.setState('error', 'Web Audio unavailable');
      return false;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      this.setState('denied', 'Microphone not available in this browser');
      return false;
    }
    this.setState('requesting');
    try {
      this.micStream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch (err) {
      const name = (err as DOMException)?.name ?? '';
      this.setState(
        name === 'NotAllowedError' || name === 'SecurityError' ? 'denied' : 'error',
        name || String(err),
      );
      return false;
    }
    try {
      this.micSource = ctx.createMediaStreamSource(this.micStream);
      this.micAnalyser = ctx.createAnalyser();
      this.micAnalyser.fftSize = 1024;
      this.micAnalyser.smoothingTimeConstant = 0.7;
      this.micTime = new Uint8Array(this.micAnalyser.fftSize);
      this.micSource.connect(this.micAnalyser);
      // Analyser-only: never connect the mic to the speakers (feedback).
      this.setState('listening');
      return true;
    } catch (err) {
      this.stopMic();
      this.setState('error', String(err));
      return false;
    }
  }

  stopMic(): void {
    try {
      this.micSource?.disconnect();
    } catch {
      /* already gone */
    }
    this.micStream?.getTracks().forEach((t) => t.stop());
    this.micStream = null;
    this.micSource = null;
    this.micAnalyser = null;
    this.micTime = null;
    this.level.mic = 0;
    if (this.state === 'listening' || this.state === 'requesting') this.setState('inactive');
  }

  /**
   * Attach an EXTERNALLY captured mic stream (e.g. MediaRecorder in
   * useSpeech) to the analysers — the orb/visualizers react to real mic audio
   * without a second getUserMedia. Does not own the stream: call
   * `detachExternalStream` when the owner stops it.
   */
  attachExternalStream(stream: MediaStream): void {
    const ctx = this.ensureContext();
    if (!ctx) return;
    this.detachExternalStream();
    try {
      this.micSource = ctx.createMediaStreamSource(stream);
      this.micAnalyser = ctx.createAnalyser();
      this.micAnalyser.fftSize = 1024;
      this.micAnalyser.smoothingTimeConstant = 0.7;
      this.micTime = new Uint8Array(this.micAnalyser.fftSize);
      this.micSource.connect(this.micAnalyser);
      this.setState('listening');
    } catch {
      this.micSource = null;
      this.micAnalyser = null;
      this.micTime = null;
    }
  }

  /** Detach an external stream WITHOUT stopping its tracks (owner keeps them). */
  detachExternalStream(): void {
    if (!this.micSource) return;
    try {
      this.micSource.disconnect();
    } catch {
      /* already gone */
    }
    this.micSource = null;
    this.micAnalyser = null;
    this.micTime = null;
    this.level.mic = 0;
    if (this.state === 'listening') this.setState('inactive');
  }

  // ---------------------------------------------------------------- playback

  /**
   * Play compressed/PCM audio (TTS WAV/MP3) through the output analyser so
   * visuals sync to the ACTUAL assistant voice. Resolves with the duration.
   */
  async playAudio(data: ArrayBuffer): Promise<number> {
    const ctx = this.ensureContext();
    if (!ctx || !this.outAnalyser) {
      this.setState('error', 'Web Audio unavailable');
      return 0;
    }
    try {
      const buffer = await ctx.decodeAudioData(data.slice(0));
      this.stopPlayback();
      const src = ctx.createBufferSource();
      src.buffer = buffer;
      src.connect(this.outAnalyser!);
      src.onended = () => {
        if (this.playingSource === src) {
          this.playingSource = null;
          this.level.out = 0;
          if (this.state === 'playing') this.setState('inactive');
        }
      };
      this.playingSource = src;
      src.start();
      this.setState('playing');
      return buffer.duration;
    } catch (err) {
      this.setState('error', `Playback failed: ${err}`);
      return 0;
    }
  }

  private playingSource: AudioBufferSourceNode | null = null;

  stopPlayback(): void {
    try {
      this.playingSource?.stop();
    } catch {
      /* already stopped */
    }
    this.playingSource = null;
    this.level.out = 0;
  }

  /** Play a Blob (e.g. a fetched WAV response). */
  async playBlob(blob: Blob): Promise<number> {
    return this.playAudio(await blob.arrayBuffer());
  }

  // ------------------------------------------------------------------ levels

  /** Current mic RMS level 0..1 (real data; 0 when the mic is off). */
  getMicLevel(): number {
    return this.level.mic;
  }

  /** Current output RMS level 0..1 (real data; 0 when nothing plays). */
  getOutLevel(): number {
    return this.level.out;
  }

  /** Copy the mic frequency spectrum (0..255 bins) — real FFT data. */
  getMicFrequency(out: Uint8Array<ArrayBuffer>): boolean {
    if (!this.micAnalyser || out.length !== this.micAnalyser.frequencyBinCount) return false;
    this.micAnalyser.getByteFrequencyData(out as Uint8Array<ArrayBuffer>);
    return true;
  }

  /** Copy the output frequency spectrum — real FFT data. */
  getOutFrequency(out: Uint8Array<ArrayBuffer>): boolean {
    if (!this.outAnalyser || out.length !== this.outAnalyser.frequencyBinCount) return false;
    this.outAnalyser.getByteFrequencyData(out as Uint8Array<ArrayBuffer>);
    return true;
  }

  /** Smoothed RMS from an analyser's time-domain data. */
  private rms(analyser: AnalyserNode | null, time: Uint8Array<ArrayBuffer> | null, prev: number): number {
    if (!analyser || !time) return 0;
    analyser.getByteTimeDomainData(time);
    let sum = 0;
    for (let i = 0; i < time.length; i++) {
      const v = (time[i] - 128) / 128;
      sum += v * v;
    }
    const rms = Math.sqrt(sum / time.length);
    // Fast attack, slower release — feels alive without jitter.
    const k = rms > prev ? 0.5 : 0.12;
    return prev + (Math.min(1, rms * 3.2) - prev) * k;
  }

  /** Call from a single rAF loop (the orb/visualizer driver) to update levels. */
  tick(): void {
    this.level.mic = this.rms(this.micAnalyser, this.micTime, this.level.mic);
    this.level.out = this.rms(this.outAnalyser, this.outTime, this.level.out);
  }

  // ------------------------------------------------------------------- state

  getState(): AudioEngineState {
    return this.state;
  }

  getLastError(): string {
    return this.lastError;
  }

  private setState(state: AudioEngineState, error = ''): void {
    if (this.state === state && this.lastError === error) return;
    this.state = state;
    this.lastError = error;
    this.ensureLevelLoop();
    this.listeners.forEach((fn) => {
      try {
        fn();
      } catch {
        /* listener errors never break audio */
      }
    });
  }

  /**
   * Single shared rAF loop that keeps `level.mic` / `level.out` fresh while
   * audio is actually live — zero cost when idle (battery-friendly on mobile).
   */
  private ensureLevelLoop(): void {
    const active = this.state === 'listening' || this.state === 'playing';
    if (active && !this.levelLoopId) {
      const loop = () => {
        this.tick();
        if (this.state === 'listening' || this.state === 'playing') {
          this.levelLoopId = requestAnimationFrame(loop);
        } else {
          this.levelLoopId = 0;
        }
      };
      this.levelLoopId = requestAnimationFrame(loop);
    } else if (!active && this.levelLoopId) {
      cancelAnimationFrame(this.levelLoopId);
      this.levelLoopId = 0;
      this.level.mic = 0;
      this.level.out = 0;
    }
  }

  subscribe(fn: Listener): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }
}

export const audioEngine = new AudioEngine();

/** Reactive audio-engine state ('inactive' | 'listening' | 'playing' | ...). */
export function useAudioEngineState(): AudioEngineState {
  return useSyncExternalStore(
    (cb) => audioEngine.subscribe(cb),
    () => audioEngine.getState(),
    () => audioEngine.getState(),
  );
}