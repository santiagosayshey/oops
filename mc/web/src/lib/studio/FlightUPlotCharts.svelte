<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import uPlot from 'uplot';
  import { formatAltCompact, formatMissionTime, interpolateSample } from './flight';
  import type { FlightDocument, FlightSample } from './types';

  interface Props {
    flight: FlightDocument | null;
    currentTime: number;
    onScrub: (t: number, pauseIfPlaying: boolean) => void;
  }

  let { flight, currentTime, onScrub }: Props = $props();

  let altEl: HTMLDivElement | undefined;
  let spdEl: HTMLDivElement | undefined;
  let attEl: HTMLDivElement | undefined;
  let vsEl: HTMLDivElement | undefined;

  const samples = $derived(flight?.samples ?? []);
  const liveSample = $derived.by((): FlightSample | null => {
    if (samples.length === 0) return null;
    return interpolateSample(samples, currentTime);
  });

  const isRocket = $derived(flight?.meta.kind === 'rocket');

  // Imperative uPlot instances and current playback time ref for draw hooks
  const SYNC_KEY = 'oops-flight';
  let plots: uPlot[] = [];
  let observers: ResizeObserver[] = [];
  let pointerCleanups: Array<() => void> = [];
  let playheadTime = 0;

  function formatAxisTime(sec: number): string {
    return formatMissionTime(sec, false).replace(/^T\+/, '');
  }

  function formatSigned(val: number, digits: number): string {
    const fixed = val.toFixed(digits);
    return val > 0.0001 ? `+${fixed}` : fixed;
  }

  function makePlayheadPlugin(seriesColors: string[]): uPlot.Plugin {
    return {
      hooks: {
        draw: [
          (u: uPlot) => {
            const xMin = u.scales.x.min;
            const xMax = u.scales.x.max;
            if (xMin == null || xMax == null) return;
            const t = Math.max(xMin, Math.min(xMax, playheadTime));
            const cx = Math.round(u.valToPos(t, 'x', true));
            const top = u.bbox.top;
            const height = u.bbox.height;
            const ctx = u.ctx;

            ctx.save();
            // Vertical playhead hairline
            ctx.beginPath();
            ctx.strokeStyle = 'rgba(250, 250, 250, 0.85)';
            ctx.lineWidth = Math.max(1, Math.round(uPlot.pxRatio));
            ctx.moveTo(cx + 0.5, top);
            ctx.lineTo(cx + 0.5, top + height);
            ctx.stroke();

            // Active point markers on each plotted series
            const xs = u.data[0];
            if (xs && xs.length > 0) {
              const idx = u.valToIdx(t);
              for (let s = 1; s < u.data.length; s++) {
                const yVal = u.data[s][idx];
                if (yVal == null || !Number.isFinite(yVal)) continue;
                const cy = u.valToPos(yVal, 'y', true);
                const r = 3 * uPlot.pxRatio;
                ctx.beginPath();
                ctx.arc(cx, cy, r, 0, Math.PI * 2);
                ctx.fillStyle = seriesColors[s - 1] ?? '#fafafa';
                ctx.fill();
                ctx.strokeStyle = '#09090b';
                ctx.lineWidth = 1.5 * uPlot.pxRatio;
                ctx.stroke();
              }
            }
            ctx.restore();
          },
        ],
      },
    };
  }

  function attachScrubHandlers(u: uPlot): () => void {
    const over = u.over;
    let dragging = false;

    const seekFromEvent = (e: PointerEvent): void => {
      const rect = over.getBoundingClientRect();
      if (rect.width <= 0) return;
      const cssX = Math.max(0, Math.min(rect.width, e.clientX - rect.left));
      const t = u.posToVal(cssX, 'x');
      if (Number.isFinite(t)) {
        onScrub(t, true);
      }
    };

    const onDown = (e: PointerEvent): void => {
      if (e.button !== 0) return;
      dragging = true;
      over.setPointerCapture(e.pointerId);
      seekFromEvent(e);
    };

    const onMove = (e: PointerEvent): void => {
      if (!dragging) return;
      seekFromEvent(e);
    };

    const onUp = (e: PointerEvent): void => {
      if (!dragging) return;
      dragging = false;
      if (over.hasPointerCapture(e.pointerId)) {
        over.releasePointerCapture(e.pointerId);
      }
    };

    over.addEventListener('pointerdown', onDown);
    over.addEventListener('pointermove', onMove);
    over.addEventListener('pointerup', onUp);
    over.addEventListener('pointercancel', onUp);

    return () => {
      over.removeEventListener('pointerdown', onDown);
      over.removeEventListener('pointermove', onMove);
      over.removeEventListener('pointerup', onUp);
      over.removeEventListener('pointercancel', onUp);
    };
  }

  function destroyCharts(): void {
    for (const cleanup of pointerCleanups) cleanup();
    pointerCleanups = [];
    for (const ro of observers) ro.disconnect();
    observers = [];
    const sync = uPlot.sync(SYNC_KEY);
    for (const p of plots) {
      sync.unsub(p);
      p.destroy();
    }
    plots = [];
  }

  function buildCharts(doc: FlightDocument | null): void {
    destroyCharts();
    if (!doc || doc.samples.length < 2) return;
    if (!altEl || !spdEl || !attEl || !vsEl) return;

    const pts = doc.samples;
    const n = pts.length;
    const ts = new Float64Array(n);
    const alts = new Float64Array(n);
    const spds = new Float64Array(n);
    const pitches = new Float64Array(n);
    const aoas = new Float64Array(n);
    const vss = new Float64Array(n);

    for (let i = 0; i < n; i++) {
      const s = pts[i];
      ts[i] = s.t;
      alts[i] = s.alt;
      spds[i] = s.spd;
      pitches[i] = s.pitch;
      aoas[i] = s.aoa;
      vss[i] = s.vs;
    }

    const sync = uPlot.sync(SYNC_KEY);

    const makeBaseOpts = (
      el: HTMLDivElement,
      series: uPlot.Series[],
      yFormatter: (v: number) => string,
      seriesColors: string[],
    ): uPlot.Options => {
      const w = Math.max(120, Math.floor(el.clientWidth));
      const h = Math.max(64, Math.floor(el.clientHeight));

      return {
        width: w,
        height: h,
        padding: [6, 10, 0, 4],
        legend: { show: false },
        cursor: {
          drag: { x: false, y: false },
          focus: { prox: -1 },
          sync: {
            key: SYNC_KEY,
            setSeries: false,
            scales: ['x', null],
          },
        },
        scales: {
          x: { time: false },
          y: { auto: true },
        },
        axes: [
          {
            stroke: '#71717a',
            font: '10px "JetBrains Mono", monospace',
            size: 20,
            gap: 4,
            grid: { stroke: '#27272a', width: 1 },
            ticks: { stroke: '#27272a', width: 1, size: 4 },
            values: (_u, splits) => splits.map((v) => formatAxisTime(v)),
          },
          {
            stroke: '#71717a',
            font: '10px "JetBrains Mono", monospace',
            size: 46,
            gap: 4,
            grid: { stroke: '#27272a', width: 1 },
            ticks: { show: false },
            values: (_u, splits) => splits.map((v) => yFormatter(v)),
          },
        ],
        series,
        plugins: [makePlayheadPlugin(seriesColors)],
      };
    };

    const configs: Array<{
      el: HTMLDivElement;
      data: uPlot.AlignedData;
      series: uPlot.Series[];
      yFmt: (v: number) => string;
      colors: string[];
    }> = [
      {
        el: altEl,
        data: [ts, alts],
        series: [
          {},
          {
            label: 'Alt',
            stroke: '#fafafa',
            width: 1.5,
            fill: 'rgba(250, 250, 250, 0.05)',
            points: { show: false },
          },
        ],
        yFmt: (v) => (Math.abs(v) >= 10000 ? `${(v / 1000).toFixed(0)}k` : `${Math.round(v)}`),
        colors: ['#fafafa'],
      },
      {
        el: spdEl,
        data: [ts, spds],
        series: [
          {},
          {
            label: 'Speed',
            stroke: '#fafafa',
            width: 1.5,
            fill: 'rgba(250, 250, 250, 0.05)',
            points: { show: false },
          },
        ],
        yFmt: (v) => `${Math.round(v)}`,
        colors: ['#fafafa'],
      },
      {
        el: attEl,
        data: [ts, pitches, aoas],
        series: [
          {},
          {
            label: 'Pitch',
            stroke: '#fafafa',
            width: 1.5,
            points: { show: false },
          },
          {
            label: 'AoA',
            stroke: '#a1a1aa',
            width: 1.35,
            dash: [4, 3],
            points: { show: false },
          },
        ],
        yFmt: (v) => `${Math.round(v)}°`,
        colors: ['#fafafa', '#a1a1aa'],
      },
      {
        el: vsEl,
        data: [ts, vss],
        series: [
          {},
          {
            label: 'VS',
            stroke: '#fafafa',
            width: 1.5,
            fill: 'rgba(250, 250, 250, 0.04)',
            points: { show: false },
          },
        ],
        yFmt: (v) => `${v > 0 ? '+' : ''}${Math.round(v)}`,
        colors: ['#fafafa'],
      },
    ];

    for (const cfg of configs) {
      const opts = makeBaseOpts(cfg.el, cfg.series, cfg.yFmt, cfg.colors);
      const u = new uPlot(opts, cfg.data, cfg.el);
      sync.sub(u);
      plots.push(u);
      pointerCleanups.push(attachScrubHandlers(u));

      const ro = new ResizeObserver(() => {
        const w = Math.floor(cfg.el.clientWidth);
        const h = Math.floor(cfg.el.clientHeight);
        if (w > 40 && h > 40) {
          u.setSize({ width: w, height: h });
        }
      });
      ro.observe(cfg.el);
      observers.push(ro);
    }
  }

  let mounted = $state(false);
  let builtFlightId: string | null = null;

  onMount(() => {
    mounted = true;
    return () => {
      mounted = false;
      destroyCharts();
    };
  });

  // Rebuild uPlot instances whenever flight changes
  $effect(() => {
    const doc = flight;
    if (!mounted) return;
    const id = doc?.id ?? null;
    if (id !== builtFlightId) {
      builtFlightId = id;
      untrack(() => {
        playheadTime = currentTime;
        buildCharts(doc);
      });
    }
  });

  // Synchronize vertical playhead on all 4 charts at 60fps without rebuilding
  $effect(() => {
    playheadTime = currentTime;
    for (let i = 0; i < plots.length; i++) {
      plots[i].redraw(false);
    }
  });
</script>

<section
  class="w-full h-full min-h-0 grid grid-cols-2 grid-rows-2 gap-px bg-border overflow-hidden select-none"
  aria-label="Synchronized telemetry charts"
>
  <!-- 1. Altitude (m) -->
  <div class="bg-background flex flex-col min-w-0 min-h-0 px-3.5 pt-2.5 pb-1.5">
    <div class="flex items-baseline justify-between gap-2 mb-1 shrink-0">
      <span class="text-xs font-medium text-muted-foreground">Altitude (m)</span>
      <span class="text-xs tabular-mono font-medium text-foreground">
        {liveSample ? formatAltCompact(liveSample.alt) : '—'}
      </span>
    </div>
    <div bind:this={altEl} class="flex-1 min-h-0 w-full relative cursor-crosshair"></div>
  </div>

  <!-- 2. Airspeed (m/s) -->
  <div class="bg-background flex flex-col min-w-0 min-h-0 px-3.5 pt-2.5 pb-1.5">
    <div class="flex items-baseline justify-between gap-2 mb-1 shrink-0">
      <span class="text-xs font-medium text-muted-foreground">
        {isRocket ? 'Surface Speed (m/s)' : 'Airspeed (m/s)'}
      </span>
      <span class="text-xs tabular-mono font-medium text-foreground">
        {#if liveSample}
          {liveSample.spd.toFixed(1)} m/s
          <span class="text-muted-foreground font-normal ml-1.5">
            M{liveSample.mach.toFixed(2)}
          </span>
        {:else}
          —
        {/if}
      </span>
    </div>
    <div bind:this={spdEl} class="flex-1 min-h-0 w-full relative cursor-crosshair"></div>
  </div>

  <!-- 3. Pitch & AoA (°) -->
  <div class="bg-background flex flex-col min-w-0 min-h-0 px-3.5 pt-2.5 pb-1.5">
    <div class="flex items-baseline justify-between gap-2 mb-1 shrink-0">
      <div class="flex items-center gap-2.5 min-w-0">
        <span class="text-xs font-medium text-muted-foreground truncate">Pitch &amp; AoA (°)</span>
        <span class="hidden sm:inline-flex items-center gap-2 text-[10.5px] text-zinc-500">
          <span class="inline-flex items-center gap-1">
            <span class="w-2.5 h-[1.5px] bg-foreground inline-block"></span>Pitch
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="w-2.5 border-t-[1.5px] border-dashed border-zinc-400 inline-block"></span>AoA
          </span>
        </span>
      </div>
      <span class="text-xs tabular-mono font-medium text-foreground shrink-0">
        {#if liveSample}
          {formatSigned(liveSample.pitch, 1)}°
          <span class="text-muted-foreground font-normal ml-1.5">
            AoA {formatSigned(liveSample.aoa, 1)}°
          </span>
        {:else}
          —
        {/if}
      </span>
    </div>
    <div bind:this={attEl} class="flex-1 min-h-0 w-full relative cursor-crosshair"></div>
  </div>

  <!-- 4. Vertical Speed (m/s) -->
  <div class="bg-background flex flex-col min-w-0 min-h-0 px-3.5 pt-2.5 pb-1.5">
    <div class="flex items-baseline justify-between gap-2 mb-1 shrink-0">
      <span class="text-xs font-medium text-muted-foreground">Vertical Speed (m/s)</span>
      <span class="text-xs tabular-mono font-medium text-foreground">
        {liveSample ? `${formatSigned(liveSample.vs, 1)} m/s` : '—'}
      </span>
    </div>
    <div bind:this={vsEl} class="flex-1 min-h-0 w-full relative cursor-crosshair"></div>
  </div>
</section>
