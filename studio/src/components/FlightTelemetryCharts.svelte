<script lang="ts">
  import {
    formatAltCompact,
    formatMissionTime,
    interpolateSample,
    phaseColor,
    warpColor,
  } from '../lib/flight';
  import type { FlightDocument, FlightSample } from '../lib/types';

  interface Props {
    flight: FlightDocument | null;
    currentTime: number;
    playing: boolean;
    showBiomeEvents: boolean;
    onScrub: (t: number, pauseIfPlaying: boolean) => void;
  }

  let { flight, currentTime, playing, showBiomeEvents, onScrub }: Props = $props();

  // SVG internal coordinate system (responsive via viewBox)
  const VW = 360;
  const VH = 148;
  const PAD_L = 40;
  const PAD_R = 36;
  const PAD_T = 10;
  const PAD_B = 22;
  const PLOT_W = VW - PAD_L - PAD_R;
  const PLOT_H = VH - PAD_T - PAD_B;

  let dragging = $state(false);

  const samples = $derived(flight?.samples ?? []);
  const events = $derived.by(() => {
    const raw = flight?.events ?? [];
    return showBiomeEvents ? raw : raw.filter((ev) => ev.category !== 'biome');
  });
  const kind = $derived(flight?.meta.kind ?? 'aircraft');

  const tStart = $derived(samples.length > 0 ? samples[0].t : 0);
  const tEnd = $derived(samples.length > 0 ? samples[samples.length - 1].t : 1);
  const tSpan = $derived(Math.max(0.001, tEnd - tStart));

  const liveSample = $derived.by((): FlightSample | null => {
    if (samples.length === 0) return null;
    return interpolateSample(samples, currentTime);
  });

  // Downsample for SVG path rendering so huge flights stay ultra crisp & fast
  const chartSamples = $derived.by((): FlightSample[] => {
    if (samples.length <= 500) return samples;
    const out: FlightSample[] = [];
    const step = (samples.length - 1) / 499;
    for (let i = 0; i < 500; i++) {
      out.push(samples[Math.round(i * step)]);
    }
    return out;
  });

  function tx(t: number): number {
    return PAD_L + ((t - tStart) / tSpan) * PLOT_W;
  }

  function ty(val: number, minV: number, maxV: number): number {
    const span = Math.max(1e-6, maxV - minV);
    const u = Math.max(0, Math.min(1, (val - minV) / span));
    return PAD_T + (1 - u) * PLOT_H;
  }

  function buildPolyline(
    pts: FlightSample[],
    getY: (s: FlightSample) => number,
    minV: number,
    maxV: number,
  ): string {
    if (pts.length === 0) return '';
    return pts
      .map((s) => `${tx(s.t).toFixed(1)},${ty(getY(s), minV, maxV).toFixed(1)}`)
      .join(' ');
  }

  function buildAreaPath(
    pts: FlightSample[],
    getY: (s: FlightSample) => number,
    minV: number,
    maxV: number,
  ): string {
    if (pts.length < 2) return '';
    const baseY = ty(minV, minV, maxV).toFixed(1);
    const firstX = tx(pts[0].t).toFixed(1);
    const lastX = tx(pts[pts.length - 1].t).toFixed(1);
    const body = pts
      .map((s) => `L${tx(s.t).toFixed(1)},${ty(getY(s), minV, maxV).toFixed(1)}`)
      .join(' ');
    return `M${firstX},${baseY} ${body} L${lastX},${baseY} Z`;
  }

  // Contiguous phase bands for subtle background shading
  const phaseBands = $derived.by(() => {
    const bands: Array<{ x0: number; x1: number; phase: string; color: string }> = [];
    if (chartSamples.length < 2) return bands;
    let startIdx = 0;
    for (let i = 1; i <= chartSamples.length; i++) {
      const ended =
        i === chartSamples.length || chartSamples[i].phase !== chartSamples[startIdx].phase;
      if (ended) {
        const s0 = chartSamples[startIdx];
        const s1 = chartSamples[Math.min(i, chartSamples.length - 1)];
        const x0 = tx(s0.t);
        const x1 = tx(s1.t);
        if (x1 - x0 > 0.5) {
          bands.push({
            x0,
            x1,
            phase: s0.phase,
            color: phaseColor(s0.phase),
          });
        }
        startIdx = i;
      }
    }
    return bands;
  });

  // Contiguous warp > 1 bands
  const warpBands = $derived.by(() => {
    const bands: Array<{ x0: number; x1: number; warp: number; color: string }> = [];
    if (chartSamples.length < 2) return bands;
    let i = 0;
    while (i < chartSamples.length) {
      if (chartSamples[i].warp <= 1) {
        i++;
        continue;
      }
      const w = chartSamples[i].warp;
      const t0 = chartSamples[i].t;
      let j = i + 1;
      while (j < chartSamples.length && chartSamples[j].warp === w) j++;
      const t1 = chartSamples[Math.min(j, chartSamples.length - 1)].t;
      bands.push({
        x0: tx(t0),
        x1: Math.max(tx(t0) + 1.5, tx(t1)),
        warp: w,
        color: warpColor(w),
      });
      i = j;
    }
    return bands;
  });

  // Stage transition timestamps for rocket Chart 3
  const stageChanges = $derived.by(() => {
    const out: Array<{ t: number; x: number; stage: number }> = [];
    for (let i = 1; i < samples.length; i++) {
      if (samples[i].stage !== samples[i - 1].stage) {
        out.push({ t: samples[i].t, x: tx(samples[i].t), stage: samples[i].stage });
      }
    }
    return out;
  });

  // --- Derived Ranges & Series ---
  // Aircraft Chart 1: Alt & AGL (m)
  const acAltMax = $derived.by(() => {
    let m = 200;
    for (const s of chartSamples) {
      if (s.alt > m) m = s.alt;
      if (s.agl > m) m = s.agl;
    }
    return Math.ceil((m * 1.12) / 100) * 100;
  });

  // Aircraft Chart 2: Speed (m/s) & VS (m/s)
  const spdMax = $derived.by(() => {
    let m = 50;
    for (const s of chartSamples) {
      if (s.spd > m) m = s.spd;
    }
    return Math.ceil((m * 1.12) / 25) * 25;
  });

  const vsAbsMax = $derived.by(() => {
    let m = 15;
    for (const s of chartSamples) {
      const a = Math.abs(s.vs);
      if (a > m) m = a;
    }
    return Math.ceil((m * 1.15) / 5) * 5;
  });

  // Aircraft Chart 3: Pitch & Roll (deg)
  const attAbsMax = $derived.by(() => {
    let m = 25;
    for (const s of chartSamples) {
      const a = Math.max(Math.abs(s.pitch), Math.abs(s.roll));
      if (a > m) m = a;
    }
    return Math.min(90, Math.ceil((m * 1.1) / 15) * 15);
  });

  // Rocket Chart 1: Alt, Ap, Pe (km)
  const rktAltRange = $derived.by(() => {
    let maxKm = 20;
    let minKm = 0;
    for (const s of chartSamples) {
      const altKm = s.alt / 1000;
      if (altKm > maxKm) maxKm = altKm;
      if (s.ap_km > maxKm && s.ap_km < 5000) maxKm = s.ap_km;
      const peClamped = Math.max(-50, s.pe_km);
      if (peClamped < minKm) minKm = peClamped;
    }
    return {
      min: minKm < 0 ? -50 : 0,
      max: Math.ceil((maxKm * 1.12) / 10) * 10,
    };
  });

  // Rocket Chart 2: Dynamic Pressure Q (kPa)
  const maxQKpa = $derived.by(() => {
    let m = 5;
    for (const s of chartSamples) {
      const qk = s.q_pa / 1000;
      if (qk > m) m = qk;
    }
    return Math.ceil((m * 1.15) / 5) * 5;
  });

  const peakQKpa = $derived.by(() => {
    let m = 0;
    for (const s of samples) {
      const qk = s.q_pa / 1000;
      if (qk > m) m = qk;
    }
    return m;
  });

  const playheadX = $derived(tx(Math.max(tStart, Math.min(tEnd, currentTime))));

  function timeFromPointer(e: PointerEvent, svgEl: SVGSVGElement): number {
    const rect = svgEl.getBoundingClientRect();
    if (rect.width <= 0) return tStart;
    const svgX = ((e.clientX - rect.left) / rect.width) * VW;
    const u = Math.max(0, Math.min(1, (svgX - PAD_L) / PLOT_W));
    return tStart + u * tSpan;
  }

  function handlePointerDown(e: PointerEvent): void {
    const svgEl = e.currentTarget as SVGSVGElement;
    dragging = true;
    svgEl.setPointerCapture(e.pointerId);
    onScrub(timeFromPointer(e, svgEl), true);
  }

  function handlePointerMove(e: PointerEvent): void {
    const svgEl = e.currentTarget as SVGSVGElement;
    if (dragging) {
      onScrub(timeFromPointer(e, svgEl), true);
    } else if (!playing && e.buttons === 0) {
      onScrub(timeFromPointer(e, svgEl), false);
    }
  }

  function handlePointerUp(e: PointerEvent): void {
    if (!dragging) return;
    dragging = false;
    const svgEl = e.currentTarget as SVGSVGElement;
    if (svgEl.hasPointerCapture(e.pointerId)) {
      svgEl.releasePointerCapture(e.pointerId);
    }
  }

  const xTicks = $derived.by(() => {
    return [0, 0.25, 0.5, 0.75, 1].map((f) => {
      const t = tStart + f * tSpan;
      return { x: tx(t), label: formatMissionTime(t, false).replace('T+', '') };
    });
  });
</script>

{#if flight && samples.length > 1}
  <section
    class="shrink-0 h-52 lg:h-56 bg-base-200 border-t border-base-content/12 px-2.5 py-2 grid grid-cols-1 md:grid-cols-3 gap-2.5 overflow-y-auto md:overflow-hidden"
  >
    {#if kind === 'aircraft'}
      <!-- Aircraft Chart 1: Altitude MSL & AGL -->
      <div class="flex flex-col min-h-0 rounded-lg bg-base-300/75 border border-base-content/10 p-2">
        <div class="flex items-center justify-between text-[10px] font-mono mb-1 shrink-0">
          <span class="font-semibold text-base-content/85">Altitude & AGL (m)</span>
          <div class="flex items-center gap-2">
            <span class="text-secondary">
              MSL {liveSample ? formatAltCompact(liveSample.alt) : '--'}
            </span>
            <span class="text-success">
              AGL {liveSample ? formatAltCompact(liveSample.agl) : '--'}
            </span>
          </div>
        </div>
        <svg
          viewBox="0 0 {VW} {VH}"
          preserveAspectRatio="none"
          class="w-full flex-1 min-h-0 cursor-crosshair touch-none"
          role="slider"
          tabindex="0"
          aria-label="Altitude and AGL telemetry chart"
          aria-valuemin={tStart}
          aria-valuemax={tEnd}
          aria-valuenow={currentTime}
          onpointerdown={handlePointerDown}
          onpointermove={handlePointerMove}
          onpointerup={handlePointerUp}
          onpointercancel={handlePointerUp}
        >
          <!-- Phase background shading -->
          {#each phaseBands as b, i (`p1-${i}`)}
            <rect
              x={b.x0}
              y={PAD_T}
              width={Math.max(0.5, b.x1 - b.x0)}
              height={PLOT_H}
              fill={b.color}
              fill-opacity="0.06"
            />
          {/each}

          <!-- Horizontal gridlines & Y labels -->
          {#each [0, 0.25, 0.5, 0.75, 1] as f}
            {@const yPos = PAD_T + (1 - f) * PLOT_H}
            <line x1={PAD_L} y1={yPos} x2={PAD_L + PLOT_W} y2={yPos} stroke="#2f354d" stroke-width="0.6" />
            <text x={PAD_L - 4} y={yPos + 3} text-anchor="end" fill="#737aa2" font-size="8" class="font-mono">
              {Math.round(f * acAltMax)}
            </text>
          {/each}

          <!-- Event vertical ticks -->
          {#each events as ev, i (`e1-${i}`)}
            {@const ex = tx(ev.t)}
            <line
              x1={ex}
              y1={PAD_T}
              x2={ex}
              y2={PAD_T + PLOT_H}
              stroke={phaseColor(ev.phase)}
              stroke-width="0.8"
              stroke-dasharray="2 2"
              stroke-opacity="0.55"
            />
          {/each}

          <!-- AGL filled area + line -->
          <path d={buildAreaPath(chartSamples, (s) => s.agl, 0, acAltMax)} fill="#9ece6a" fill-opacity="0.12" />
          <polyline
            points={buildPolyline(chartSamples, (s) => s.agl, 0, acAltMax)}
            fill="none"
            stroke="#9ece6a"
            stroke-width="1.3"
          />

          <!-- MSL Altitude curve -->
          <polyline
            points={buildPolyline(chartSamples, (s) => s.alt, 0, acAltMax)}
            fill="none"
            stroke="#7dcfff"
            stroke-width="1.7"
          />

          <!-- X ticks -->
          {#each xTicks as tk}
            <text x={tk.x} y={VH - 5} text-anchor="middle" fill="#565f89" font-size="8" class="font-mono">
              {tk.label}
            </text>
          {/each}

          <!-- Synchronized Playhead -->
          <line x1={playheadX} y1={PAD_T} x2={playheadX} y2={PAD_T + PLOT_H} stroke="#c0caf5" stroke-width="1.2" />
          {#if liveSample}
            <circle cx={playheadX} cy={ty(liveSample.alt, 0, acAltMax)} r="3" fill="#7dcfff" />
            <circle cx={playheadX} cy={ty(liveSample.agl, 0, acAltMax)} r="2.5" fill="#9ece6a" />
          {/if}
        </svg>
      </div>

      <!-- Aircraft Chart 2: Speed & Vertical Speed -->
      <div class="flex flex-col min-h-0 rounded-lg bg-base-300/75 border border-base-content/10 p-2">
        <div class="flex items-center justify-between text-[10px] font-mono mb-1 shrink-0">
          <span class="font-semibold text-base-content/85">Speed & VS (m/s)</span>
          <div class="flex items-center gap-2">
            <span class="text-primary">
              SPD {liveSample ? liveSample.spd.toFixed(0) : '--'}
            </span>
            <span class="text-warning">
              VS {liveSample ? `${liveSample.vs >= 0 ? '+' : ''}${liveSample.vs.toFixed(1)}` : '--'}
            </span>
          </div>
        </div>
        <svg
          viewBox="0 0 {VW} {VH}"
          preserveAspectRatio="none"
          class="w-full flex-1 min-h-0 cursor-crosshair touch-none"
          role="slider"
          tabindex="0"
          aria-label="Speed and vertical speed telemetry chart"
          aria-valuemin={tStart}
          aria-valuemax={tEnd}
          aria-valuenow={currentTime}
          onpointerdown={handlePointerDown}
          onpointermove={handlePointerMove}
          onpointerup={handlePointerUp}
          onpointercancel={handlePointerUp}
        >
          {#each [0, 0.25, 0.5, 0.75, 1] as f}
            {@const yPos = PAD_T + (1 - f) * PLOT_H}
            <line x1={PAD_L} y1={yPos} x2={PAD_L + PLOT_W} y2={yPos} stroke="#2f354d" stroke-width="0.6" />
            <text x={PAD_L - 4} y={yPos + 3} text-anchor="end" fill="#7aa2f7" font-size="8" class="font-mono">
              {Math.round(f * spdMax)}
            </text>
            <text x={PAD_L + PLOT_W + 4} y={yPos + 3} text-anchor="start" fill="#e0af68" font-size="8" class="font-mono">
              {Math.round((f * 2 - 1) * vsAbsMax)}
            </text>
          {/each}

          <!-- Zero VS dashed line -->
          <line
            x1={PAD_L}
            y1={ty(0, -vsAbsMax, vsAbsMax)}
            x2={PAD_L + PLOT_W}
            y2={ty(0, -vsAbsMax, vsAbsMax)}
            stroke="#e0af68"
            stroke-width="0.7"
            stroke-dasharray="3 3"
            stroke-opacity="0.45"
          />

          <!-- Speed curve -->
          <path d={buildAreaPath(chartSamples, (s) => s.spd, 0, spdMax)} fill="#7aa2f7" fill-opacity="0.1" />
          <polyline
            points={buildPolyline(chartSamples, (s) => s.spd, 0, spdMax)}
            fill="none"
            stroke="#7aa2f7"
            stroke-width="1.7"
          />

          <!-- VS curve -->
          <polyline
            points={buildPolyline(chartSamples, (s) => s.vs, -vsAbsMax, vsAbsMax)}
            fill="none"
            stroke="#e0af68"
            stroke-width="1.35"
          />

          {#each xTicks as tk}
            <text x={tk.x} y={VH - 5} text-anchor="middle" fill="#565f89" font-size="8" class="font-mono">
              {tk.label}
            </text>
          {/each}

          <line x1={playheadX} y1={PAD_T} x2={playheadX} y2={PAD_T + PLOT_H} stroke="#c0caf5" stroke-width="1.2" />
          {#if liveSample}
            <circle cx={playheadX} cy={ty(liveSample.spd, 0, spdMax)} r="3" fill="#7aa2f7" />
            <circle cx={playheadX} cy={ty(liveSample.vs, -vsAbsMax, vsAbsMax)} r="2.5" fill="#e0af68" />
          {/if}
        </svg>
      </div>

      <!-- Aircraft Chart 3: Pitch, Roll & Warp Bands -->
      <div class="flex flex-col min-h-0 rounded-lg bg-base-300/75 border border-base-content/10 p-2">
        <div class="flex items-center justify-between text-[10px] font-mono mb-1 shrink-0">
          <span class="font-semibold text-base-content/85">Pitch / Roll (°) & Warp</span>
          <div class="flex items-center gap-2">
            <span class="text-accent">
              P {liveSample ? `${liveSample.pitch >= 0 ? '+' : ''}${liveSample.pitch.toFixed(1)}°` : '--'}
            </span>
            <span class="text-error">
              R {liveSample ? `${liveSample.roll >= 0 ? '+' : ''}${liveSample.roll.toFixed(1)}°` : '--'}
            </span>
          </div>
        </div>
        <svg
          viewBox="0 0 {VW} {VH}"
          preserveAspectRatio="none"
          class="w-full flex-1 min-h-0 cursor-crosshair touch-none"
          role="slider"
          tabindex="0"
          aria-label="Pitch, roll, and warp telemetry chart"
          aria-valuemin={tStart}
          aria-valuemax={tEnd}
          aria-valuenow={currentTime}
          onpointerdown={handlePointerDown}
          onpointermove={handlePointerMove}
          onpointerup={handlePointerUp}
          onpointercancel={handlePointerUp}
        >
          <!-- Warp > 1x highlight bands -->
          {#each warpBands as wb, i (`wb-${i}`)}
            <rect
              x={wb.x0}
              y={PAD_T}
              width={Math.max(1.2, wb.x1 - wb.x0)}
              height={PLOT_H}
              fill={wb.color}
              fill-opacity="0.16"
            />
          {/each}

          {#each [0, 0.25, 0.5, 0.75, 1] as f}
            {@const yPos = PAD_T + (1 - f) * PLOT_H}
            <line x1={PAD_L} y1={yPos} x2={PAD_L + PLOT_W} y2={yPos} stroke="#2f354d" stroke-width="0.6" />
            <text x={PAD_L - 4} y={yPos + 3} text-anchor="end" fill="#737aa2" font-size="8" class="font-mono">
              {Math.round((f * 2 - 1) * attAbsMax)}°
            </text>
          {/each}

          <!-- Zero horizon line -->
          <line
            x1={PAD_L}
            y1={ty(0, -attAbsMax, attAbsMax)}
            x2={PAD_L + PLOT_W}
            y2={ty(0, -attAbsMax, attAbsMax)}
            stroke="#565f89"
            stroke-width="0.8"
            stroke-dasharray="3 3"
          />

          <polyline
            points={buildPolyline(chartSamples, (s) => s.roll, -attAbsMax, attAbsMax)}
            fill="none"
            stroke="#f7768e"
            stroke-width="1.35"
          />
          <polyline
            points={buildPolyline(chartSamples, (s) => s.pitch, -attAbsMax, attAbsMax)}
            fill="none"
            stroke="#bb9af7"
            stroke-width="1.65"
          />

          {#each xTicks as tk}
            <text x={tk.x} y={VH - 5} text-anchor="middle" fill="#565f89" font-size="8" class="font-mono">
              {tk.label}
            </text>
          {/each}

          <line x1={playheadX} y1={PAD_T} x2={playheadX} y2={PAD_T + PLOT_H} stroke="#c0caf5" stroke-width="1.2" />
          {#if liveSample}
            <circle cx={playheadX} cy={ty(liveSample.pitch, -attAbsMax, attAbsMax)} r="3" fill="#bb9af7" />
            <circle cx={playheadX} cy={ty(liveSample.roll, -attAbsMax, attAbsMax)} r="2.5" fill="#f7768e" />
          {/if}
        </svg>
      </div>
    {:else}
      <!-- Rocket Chart 1: Altitude, Apoapsis & Periapsis (km) -->
      <div class="flex flex-col min-h-0 rounded-lg bg-base-300/75 border border-base-content/10 p-2">
        <div class="flex items-center justify-between text-[10px] font-mono mb-1 shrink-0">
          <span class="font-semibold text-base-content/85">Alt / Ap / Pe (km)</span>
          <div class="flex items-center gap-2">
            <span class="text-secondary">
              {(liveSample ? liveSample.alt / 1000 : 0).toFixed(1)}
            </span>
            <span class="text-success">
              Ap {liveSample ? liveSample.ap_km.toFixed(1) : '--'}
            </span>
            <span class="text-warning">
              Pe {liveSample ? liveSample.pe_km.toFixed(1) : '--'}
            </span>
          </div>
        </div>
        <svg
          viewBox="0 0 {VW} {VH}"
          preserveAspectRatio="none"
          class="w-full flex-1 min-h-0 cursor-crosshair touch-none"
          role="slider"
          tabindex="0"
          aria-label="Altitude, apoapsis, and periapsis telemetry chart"
          aria-valuemin={tStart}
          aria-valuemax={tEnd}
          aria-valuenow={currentTime}
          onpointerdown={handlePointerDown}
          onpointermove={handlePointerMove}
          onpointerup={handlePointerUp}
          onpointercancel={handlePointerUp}
        >
          {#each phaseBands as b, i (`rp1-${i}`)}
            <rect
              x={b.x0}
              y={PAD_T}
              width={Math.max(0.5, b.x1 - b.x0)}
              height={PLOT_H}
              fill={b.color}
              fill-opacity="0.06"
            />
          {/each}

          {#each [0, 0.25, 0.5, 0.75, 1] as f}
            {@const yPos = PAD_T + (1 - f) * PLOT_H}
            {@const val = rktAltRange.min + f * (rktAltRange.max - rktAltRange.min)}
            <line x1={PAD_L} y1={yPos} x2={PAD_L + PLOT_W} y2={yPos} stroke="#2f354d" stroke-width="0.6" />
            <text x={PAD_L - 4} y={yPos + 3} text-anchor="end" fill="#737aa2" font-size="8" class="font-mono">
              {Math.round(val)}k
            </text>
          {/each}

          <!-- Zero altitude line -->
          <line
            x1={PAD_L}
            y1={ty(0, rktAltRange.min, rktAltRange.max)}
            x2={PAD_L + PLOT_W}
            y2={ty(0, rktAltRange.min, rktAltRange.max)}
            stroke="#565f89"
            stroke-width="0.7"
            stroke-dasharray="3 3"
          />

          <polyline
            points={buildPolyline(chartSamples, (s) => Math.max(rktAltRange.min, s.pe_km), rktAltRange.min, rktAltRange.max)}
            fill="none"
            stroke="#e0af68"
            stroke-width="1.25"
            stroke-dasharray="3 2"
          />
          <polyline
            points={buildPolyline(chartSamples, (s) => Math.min(rktAltRange.max, s.ap_km), rktAltRange.min, rktAltRange.max)}
            fill="none"
            stroke="#9ece6a"
            stroke-width="1.4"
          />
          <polyline
            points={buildPolyline(chartSamples, (s) => s.alt / 1000, rktAltRange.min, rktAltRange.max)}
            fill="none"
            stroke="#7dcfff"
            stroke-width="1.8"
          />

          {#each xTicks as tk}
            <text x={tk.x} y={VH - 5} text-anchor="middle" fill="#565f89" font-size="8" class="font-mono">
              {tk.label}
            </text>
          {/each}

          <line x1={playheadX} y1={PAD_T} x2={playheadX} y2={PAD_T + PLOT_H} stroke="#c0caf5" stroke-width="1.2" />
          {#if liveSample}
            <circle cx={playheadX} cy={ty(liveSample.alt / 1000, rktAltRange.min, rktAltRange.max)} r="3" fill="#7dcfff" />
            <circle cx={playheadX} cy={ty(Math.min(rktAltRange.max, liveSample.ap_km), rktAltRange.min, rktAltRange.max)} r="2.5" fill="#9ece6a" />
          {/if}
        </svg>
      </div>

      <!-- Rocket Chart 2: Speed (m/s) & Dynamic Pressure Q (kPa) -->
      <div class="flex flex-col min-h-0 rounded-lg bg-base-300/75 border border-base-content/10 p-2">
        <div class="flex items-center justify-between text-[10px] font-mono mb-1 shrink-0">
          <span class="font-semibold text-base-content/85">Speed & Max-Q ({peakQKpa.toFixed(1)} kPa)</span>
          <div class="flex items-center gap-2">
            <span class="text-primary">
              {liveSample ? `${liveSample.spd.toFixed(0)} m/s` : '--'}
            </span>
            <span class="text-error">
              Q {liveSample ? (liveSample.q_pa / 1000).toFixed(1) : '--'}
            </span>
          </div>
        </div>
        <svg
          viewBox="0 0 {VW} {VH}"
          preserveAspectRatio="none"
          class="w-full flex-1 min-h-0 cursor-crosshair touch-none"
          role="slider"
          tabindex="0"
          aria-label="Speed and dynamic pressure telemetry chart"
          aria-valuemin={tStart}
          aria-valuemax={tEnd}
          aria-valuenow={currentTime}
          onpointerdown={handlePointerDown}
          onpointermove={handlePointerMove}
          onpointerup={handlePointerUp}
          onpointercancel={handlePointerUp}
        >
          {#each [0, 0.25, 0.5, 0.75, 1] as f}
            {@const yPos = PAD_T + (1 - f) * PLOT_H}
            <line x1={PAD_L} y1={yPos} x2={PAD_L + PLOT_W} y2={yPos} stroke="#2f354d" stroke-width="0.6" />
            <text x={PAD_L - 4} y={yPos + 3} text-anchor="end" fill="#7aa2f7" font-size="8" class="font-mono">
              {Math.round(f * spdMax)}
            </text>
            <text x={PAD_L + PLOT_W + 4} y={yPos + 3} text-anchor="start" fill="#f7768e" font-size="8" class="font-mono">
              {Math.round(f * maxQKpa)}
            </text>
          {/each}

          <path d={buildAreaPath(chartSamples, (s) => s.q_pa / 1000, 0, maxQKpa)} fill="#f7768e" fill-opacity="0.16" />
          <polyline
            points={buildPolyline(chartSamples, (s) => s.q_pa / 1000, 0, maxQKpa)}
            fill="none"
            stroke="#f7768e"
            stroke-width="1.4"
          />
          <polyline
            points={buildPolyline(chartSamples, (s) => s.spd, 0, spdMax)}
            fill="none"
            stroke="#7aa2f7"
            stroke-width="1.75"
          />

          {#each xTicks as tk}
            <text x={tk.x} y={VH - 5} text-anchor="middle" fill="#565f89" font-size="8" class="font-mono">
              {tk.label}
            </text>
          {/each}

          <line x1={playheadX} y1={PAD_T} x2={playheadX} y2={PAD_T + PLOT_H} stroke="#c0caf5" stroke-width="1.2" />
          {#if liveSample}
            <circle cx={playheadX} cy={ty(liveSample.spd, 0, spdMax)} r="3" fill="#7aa2f7" />
            <circle cx={playheadX} cy={ty(liveSample.q_pa / 1000, 0, maxQKpa)} r="2.5" fill="#f7768e" />
          {/if}
        </svg>
      </div>

      <!-- Rocket Chart 3: Gravity-Turn Pitch & Throttle / Staging -->
      <div class="flex flex-col min-h-0 rounded-lg bg-base-300/75 border border-base-content/10 p-2">
        <div class="flex items-center justify-between text-[10px] font-mono mb-1 shrink-0">
          <span class="font-semibold text-base-content/85">Gravity Turn & Throttle</span>
          <div class="flex items-center gap-2">
            <span class="text-accent">
              P {liveSample ? `${liveSample.pitch.toFixed(1)}°` : '--'}
            </span>
            <span class="text-warning">
              THR {liveSample ? `${Math.round(liveSample.thr * 100)}%` : '--'}
            </span>
          </div>
        </div>
        <svg
          viewBox="0 0 {VW} {VH}"
          preserveAspectRatio="none"
          class="w-full flex-1 min-h-0 cursor-crosshair touch-none"
          role="slider"
          tabindex="0"
          aria-label="Gravity turn pitch and throttle telemetry chart"
          aria-valuemin={tStart}
          aria-valuemax={tEnd}
          aria-valuenow={currentTime}
          onpointerdown={handlePointerDown}
          onpointermove={handlePointerMove}
          onpointerup={handlePointerUp}
          onpointercancel={handlePointerUp}
        >
          {#each [0, 0.25, 0.5, 0.75, 1] as f}
            {@const yPos = PAD_T + (1 - f) * PLOT_H}
            <line x1={PAD_L} y1={yPos} x2={PAD_L + PLOT_W} y2={yPos} stroke="#2f354d" stroke-width="0.6" />
            <text x={PAD_L - 4} y={yPos + 3} text-anchor="end" fill="#bb9af7" font-size="8" class="font-mono">
              {Math.round(f * 90)}°
            </text>
            <text x={PAD_L + PLOT_W + 4} y={yPos + 3} text-anchor="start" fill="#e0af68" font-size="8" class="font-mono">
              {Math.round(f * 100)}%
            </text>
          {/each}

          <!-- Stage separation vertical lines -->
          {#each stageChanges as st, i (`stg-${i}`)}
            <line
              x1={st.x}
              y1={PAD_T}
              x2={st.x}
              y2={PAD_T + PLOT_H}
              stroke="#9ece6a"
              stroke-width="1"
              stroke-dasharray="2 2"
              stroke-opacity="0.7"
            />
            <text x={st.x + 2} y={PAD_T + 9} fill="#9ece6a" font-size="7.5" class="font-mono">
              S{st.stage}
            </text>
          {/each}

          <path d={buildAreaPath(chartSamples, (s) => s.thr * 100, 0, 100)} fill="#e0af68" fill-opacity="0.14" />
          <polyline
            points={buildPolyline(chartSamples, (s) => s.thr * 100, 0, 100)}
            fill="none"
            stroke="#e0af68"
            stroke-width="1.25"
          />
          <polyline
            points={buildPolyline(chartSamples, (s) => Math.max(0, Math.min(90, s.pitch)), 0, 90)}
            fill="none"
            stroke="#bb9af7"
            stroke-width="1.75"
          />

          {#each xTicks as tk}
            <text x={tk.x} y={VH - 5} text-anchor="middle" fill="#565f89" font-size="8" class="font-mono">
              {tk.label}
            </text>
          {/each}

          <line x1={playheadX} y1={PAD_T} x2={playheadX} y2={PAD_T + PLOT_H} stroke="#c0caf5" stroke-width="1.2" />
          {#if liveSample}
            <circle cx={playheadX} cy={ty(Math.max(0, Math.min(90, liveSample.pitch)), 0, 90)} r="3" fill="#bb9af7" />
            <circle cx={playheadX} cy={ty(liveSample.thr * 100, 0, 100)} r="2.5" fill="#e0af68" />
          {/if}
        </svg>
      </div>
    {/if}
  </section>
{/if}
