/**
 * AudioVisualizer — REAL audio spectrum bars (master prompt §5).
 *
 * Reads live FFT data from the Web Audio AnalyserNodes in audioEngine:
 *  - source "mic":  what the user says (listening)
 *  - source "out":  what the assistant says (playback)
 *  - source "both": mic bars over a ghosted playback layer
 *
 * No random/simulated waveforms anywhere. When the source is silent the bars
 * sit at their true value: zero (a faint baseline is drawn, not fake peaks).
 */

import { useEffect, useRef } from 'react';
import { audioEngine, useAudioEngineState } from '../../lib/audioEngine';

export interface AudioVisualizerProps {
  source?: 'mic' | 'out' | 'both';
  bars?: number;
  height?: number;
  className?: string;
  style?: React.CSSProperties;
}

/** Log-spaced bin indices covering the speech band (roughly 60 Hz – 8 kHz). */
function speechBins(binCount: number, barCount: number): number[] {
  const out: number[] = [];
  const nyquistBins = Math.min(binCount, Math.floor(binCount * 0.5)); // ignore ultra-high bins
  const lo = 1;
  const hi = Math.max(lo + 1, Math.floor(nyquistBins * 0.35));
  for (let i = 0; i < barCount; i++) {
    const t0 = i / barCount;
    out.push(Math.min(binCount - 1, Math.floor(lo * Math.pow(hi / lo, t0))));
  }
  return out;
}

export function AudioVisualizer({
  source = 'mic',
  bars = 48,
  height = 64,
  className,
  style,
}: AudioVisualizerProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const engineState = useAudioEngineState();

  const wantsMic = source === 'mic' || source === 'both';
  const wantsOut = source === 'out' || source === 'both';
  const active =
    (wantsMic && engineState === 'listening') || (wantsOut && engineState === 'playing');

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    const ctx = canvas.getContext('2d');
    if (!ctx) return undefined;

    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const cssW = canvas.parentElement?.clientWidth || 320;
    canvas.width = Math.max(1, Math.floor(cssW * dpr));
    canvas.height = Math.floor(height * dpr);
    canvas.style.width = '100%';
    canvas.style.height = `${height}px`;

    const binCount = 512; // matches audioEngine fftSize 1024
    const binIdx = speechBins(binCount, bars);
    const micData = new Uint8Array(binCount);
    const outData = new Uint8Array(binCount);

    // Smoothed bar heights (attack fast, release slow — feels alive).
    const smoothed = new Float32Array(bars);
    const smoothedOut = new Float32Array(bars);

    let raf = 0;
    const draw = () => {
      const w = canvas.width;
      const h = canvas.height;
      ctx.clearRect(0, 0, w, h);

      const hasMic = wantsMic && audioEngine.getMicFrequency(micData);
      const hasOut = wantsOut && audioEngine.getOutFrequency(outData);

      const gap = Math.max(1, Math.floor(2 * dpr));
      const barW = (w - gap * (bars - 1)) / bars;
      const baseY = h;

      const drawBars = (data: Uint8Array | null, smoothedArr: Float32Array, fill: string, ghost: string) => {
        for (let i = 0; i < bars; i++) {
          const raw = data ? data[binIdx[i]] / 255 : 0;
          const k = raw > smoothedArr[i] ? 0.55 : 0.12;
          smoothedArr[i] += (raw - smoothedArr[i]) * k;
          const v = smoothedArr[i];
          const bh = Math.max(1.5 * dpr, v * (h - 4 * dpr));
          const x = i * (barW + gap);
          const y = baseY - bh;
          ctx.fillStyle = v > 0.02 ? fill : ghost;
          ctx.beginPath();
          const r = Math.min(barW / 2, 3 * dpr);
          if (typeof ctx.roundRect === 'function') {
            ctx.roundRect(x, y, barW, bh, [r, r, 0, 0]);
          } else {
            ctx.rect(x, y, barW, bh);
          }
          ctx.fill();
        }
      };

      if (wantsOut) drawBars(hasOut ? outData : null, smoothedOut, 'rgba(0,217,160,0.85)', 'rgba(139,165,184,0.18)');
      if (wantsMic) drawBars(hasMic ? micData : null, smoothed, 'rgba(0,217,255,0.9)', 'rgba(139,165,184,0.18)');

      if (active) raf = requestAnimationFrame(draw);
    };

    // Run the loop while the wanted source is live; draw one idle frame otherwise.
    if (active) {
      raf = requestAnimationFrame(draw);
    } else {
      smoothed.fill(0);
      smoothedOut.fill(0);
      draw();
    }
    return () => cancelAnimationFrame(raf);
  }, [active, bars, height, source, wantsMic, wantsOut]);

  return (
    <div className={className} style={{ width: '100%', ...style }} data-visualizer-source={source}>
      <canvas ref={canvasRef} aria-hidden="true" style={{ display: 'block' }} />
    </div>
  );
}

export default AudioVisualizer;