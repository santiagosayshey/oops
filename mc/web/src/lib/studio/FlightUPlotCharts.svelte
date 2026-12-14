<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import uPlot from 'uplot';
  import { formatAltCompact, formatMissionTime, interpolateSample } from './flight';
  import type { FlightDocument, FlightSample, FlightViewMode } from './types';

  interface Props {
    flight: FlightDocument | null;
    currentTime: number;
    viewMode?: FlightViewMode;
    phaseWindow?: { tStart: number; tEnd: number } | null;
    layout?: 'sidebar' | 'grid';
    onScrub: (t: number, pauseIfPlaying: boolean) => void;
  }

  let {
    flight,
    currentTime,
    viewMode = 'tactical',
    phaseWindow = null,
    layout = 'sidebar',
    onScrub,
  }: Props = $props();

  let el0: HTMLDivElement | undefined;
  let el1: HTMLDivElement | undefined;
  let el2: HTMLDivElement | undefined;
  let el3: HTMLDivElement | undefined;

  const samples = $derived(flight?.samples ?? []);
  const liveSample = $derived.by((): FlightSample | null => {
    if (samples.length === 0) return null;
    return interpolateSample(samples, currentTime);
  });

  const isRocket = $derived(flight?.meta.kind === 'rocket' || flight?.meta.kind === 'mission');
  const hasKepler = $derived(samples.some((s) => s.inc != null || s.ecc != null));
  const hasDv = $derived(samples.some((s) => s.dv != null));
  const hasG = $derived(samples.some((s) => s.g != null));
  const hasThrust = $derived(samples.some((s) => s.thrust_kn != null));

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
            ctx.beginPath();
            ctx.strokeStyle = 'rgba(250, 250, 250, 0.85)';
            ctx.lineWidth = Math.max(1, Math.round(uPlot.pxRatio));
            ctx.moveTo(cx + 0.5, top);
            ctx.lineTo(cx + 0.5, top + height);
            ctx.stroke();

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

  function sliceWindowSamples(all: FlightSample[]): FlightSample[] {
    if (!phaseWindow) return all;
    const sliced = all.filter((s) => s.t >= phaseWindow.tStart - 0.5 && s.t <= phaseWindow.tEnd + 0.5);
    return sliced.length >= 2 ? sliced : all;
  }

  function buildCharts(doc: FlightDocument | null): void {
    destroyCharts();
    if (!doc || doc.samples.length < 2) return;
    if (!el0 || !el1 || !el2 || !el3) return;

    const pts = sliceWindowSamples(doc.samples);
    const n = pts.length;
    if (n < 2) return;

    const ts = new Float64Array(n);
    const s0a = new Float64Array(n);
    const s0b = new Float64Array(n);
    const s1a = new Float64Array(n);
    const s1b = new Float64Array(n);
    const s2a = new Float64Array(n);
    const s2b = new Float64Array(n);
    const s3a = new Float64Array(n);

    for (let i = 0; i < n; i++) {
      const s = pts[i];
      ts[i] = s.t;
      if (viewMode === 'orbital') {
        s0a[i] = s.ap_km;
        s0b[i] = s.pe_km;
        s1a[i] = s.ospd ?? s.spd;
        s2a[i] = hasKepler ? (s.inc ?? 0) : s.alt / 1000;
        s2b[i] = hasKepler ? (s.ecc ?? 0) * 100 : 0;
        s3a[i] = hasDv ? (s.dv ?? 0) : (s.fuel_pct ?? s.fuel);
      } else if (viewMode === 'transfer') {
        s0a[i] = s.alt / 1000;
        s1a[i] = s.ospd ?? s.spd;
        s2a[i] = hasDv ? (s.dv ?? 0) : (s.fuel_pct ?? s.fuel);
        s3a[i] = hasThrust ? (s.thrust_kn ?? 0) : s.thr * 100;
      } else if (viewMode === 'landing') {
        s0a[i] = s.agl;
        s1a[i] = s.vs;
        s1b[i] = s.hspd;
        s2a[i] = s.thr * 100;
        s3a[i] = s.pitch;
      } else {
        // Tactical Surface (preserves V5 layout cleanly)
        s0a[i] = s.alt;
        s1a[i] = s.spd;
        s1b[i] = s.q_pa / 1000;
        s2a[i] = s.pitch;
        s2b[i] = s.aoa;
        s3a[i] = hasG ? (s.g ?? 0) : s.vs;
      }
    }

    const sync = uPlot.sync(SYNC_KEY);

    const makeBaseOpts = (
      el: HTMLDivElement,
      series: uPlot.Series[],
      yFormatter: (v: number) => string,
      seriesColors: string[],
    ): uPlot.Options => {
      const w = Math.max(120, Math.floor(el.clientWidth));
      const h = Math.max(60, Math.floor(el.clientHeight));
      const compact = layout === 'sidebar';

      return {
        width: w,
        height: h,
        padding: compact ? [4, 8, 0, 2] : [6, 10, 0, 4],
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
            font: compact ? '9.5px "JetBrains Mono", monospace' : '10px "JetBrains Mono", monospace',
            size: compact ? 17 : 20,
            gap: 3,
            grid: { stroke: '#27272a', width: 1 },
            ticks: { stroke: '#27272a', width: 1, size: 3 },
            values: (_u, splits) => splits.map((v) => formatAxisTime(v)),
          },
          {
            stroke: '#71717a',
            font: compact ? '9.5px "JetBrains Mono", monospace' : '10px "JetBrains Mono", monospace',
            size: compact ? 40 : 46,
            gap: 3,
            grid: { stroke: '#27272a', width: 1 },
            ticks: { show: false },
            values: (_u, splits) => splits.map((v) => yFormatter(v)),
          },
        ],
        series,
        plugins: [makePlayheadPlugin(seriesColors)],
      };
    };

    type ChartDef = {
      el: HTMLDivElement;
      data: uPlot.AlignedData;
      series: uPlot.Series[];
      yFmt: (v: number) => string;
      colors: string[];
    };

    const kmFmt = (v: number) => (Math.abs(v) >= 1000 ? `${(v / 1000).toFixed(1)}M` : `${v.toFixed(0)}`);
    const altFmt = (v: number) => (Math.abs(v) >= 10000 ? `${(v / 1000).toFixed(0)}k` : `${Math.round(v)}`);
    const degFmt = (v: number) => `${Math.round(v)}°`;
    const intFmt = (v: number) => `${Math.round(v)}`;
    const pctFmt = (v: number) => `${Math.round(v)}%`;

    let configs: ChartDef[];

    if (viewMode === 'orbital') {
      configs = [
        {
          el: el0,
          data: [ts, s0a, s0b],
          series: [
            {},
            { label: 'Ap', stroke: '#fde68a', width: 1.5, points: { show: false } },
            { label: 'Pe', stroke: '#86efac', width: 1.4, dash: [4, 3], points: { show: false } },
          ],
          yFmt: kmFmt,
          colors: ['#fde68a', '#86efac'],
        },
        {
          el: el1,
          data: [ts, s1a],
          series: [
            {},
            { label: 'Vel', stroke: '#fafafa', width: 1.5, fill: 'rgba(250,250,250,0.05)', points: { show: false } },
          ],
          yFmt: intFmt,
          colors: ['#fafafa'],
        },
        {
          el: el2,
          data: hasKepler ? [ts, s2a, s2b] : [ts, s2a],
          series: hasKepler
            ? [
                {},
                { label: 'Inc', stroke: '#fafafa', width: 1.5, points: { show: false } },
                { label: 'Ecc%', stroke: '#a1a1aa', width: 1.35, dash: [4, 3], points: { show: false } },
              ]
            : [{}, { label: 'Alt', stroke: '#fafafa', width: 1.5, points: { show: false } }],
          yFmt: hasKepler ? (v) => `${v.toFixed(1)}` : kmFmt,
          colors: hasKepler ? ['#fafafa', '#a1a1aa'] : ['#fafafa'],
        },
        {
          el: el3,
          data: [ts, s3a],
          series: [
            {},
            { label: hasDv ? 'dV' : 'Fuel', stroke: '#fafafa', width: 1.5, fill: 'rgba(250,250,250,0.04)', points: { show: false } },
          ],
          yFmt: intFmt,
          colors: ['#fafafa'],
        },
      ];
    } else if (viewMode === 'transfer') {
      configs = [
        {
          el: el0,
          data: [ts, s0a],
          series: [
            {},
            { label: 'Dist', stroke: '#fafafa', width: 1.5, fill: 'rgba(250,250,250,0.05)', points: { show: false } },
          ],
          yFmt: kmFmt,
          colors: ['#fafafa'],
        },
        {
          el: el1,
          data: [ts, s1a],
          series: [
            {},
            { label: 'Vel', stroke: '#fafafa', width: 1.5, fill: 'rgba(250,250,250,0.05)', points: { show: false } },
          ],
          yFmt: intFmt,
          colors: ['#fafafa'],
        },
        {
          el: el2,
          data: [ts, s2a],
          series: [
            {},
            { label: hasDv ? 'dV' : 'Fuel', stroke: '#86efac', width: 1.5, points: { show: false } },
          ],
          yFmt: intFmt,
          colors: ['#86efac'],
        },
        {
          el: el3,
          data: [ts, s3a],
          series: [
            {},
            { label: hasThrust ? 'Thrust' : 'Throttle', stroke: '#fde68a', width: 1.5, fill: 'rgba(253,230,138,0.08)', points: { show: false } },
          ],
          yFmt: hasThrust ? intFmt : pctFmt,
          colors: ['#fde68a'],
        },
      ];
    } else if (viewMode === 'landing') {
      configs = [
        {
          el: el0,
          data: [ts, s0a],
          series: [
            {},
            { label: 'AGL', stroke: '#fafafa', width: 1.5, fill: 'rgba(250,250,250,0.05)', points: { show: false } },
          ],
          yFmt: altFmt,
          colors: ['#fafafa'],
        },
        {
          el: el1,
          data: [ts, s1a, s1b],
          series: [
            {},
            { label: 'VS', stroke: '#fafafa', width: 1.5, points: { show: false } },
            { label: 'Hspd', stroke: '#a1a1aa', width: 1.35, dash: [4, 3], points: { show: false } },
          ],
          yFmt: intFmt,
          colors: ['#fafafa', '#a1a1aa'],
        },
        {
          el: el2,
          data: [ts, s2a],
          series: [
            {},
            { label: 'Throttle', stroke: '#fde68a', width: 1.5, fill: 'rgba(253,230,138,0.08)', points: { show: false } },
          ],
          yFmt: pctFmt,
          colors: ['#fde68a'],
        },
        {
          el: el3,
          data: [ts, s3a],
          series: [
            {},
            { label: 'Pitch', stroke: '#fafafa', width: 1.5, points: { show: false } },
          ],
          yFmt: degFmt,
          colors: ['#fafafa'],
        },
      ];
    } else {
      // Tactical Surface
      configs = [
        {
          el: el0,
          data: [ts, s0a],
          series: [
            {},
            { label: 'Alt', stroke: '#fafafa', width: 1.5, fill: 'rgba(250,250,250,0.05)', points: { show: false } },
          ],
          yFmt: altFmt,
          colors: ['#fafafa'],
        },
        {
          el: el1,
          data: [ts, s1a],
          series: [
            {},
            { label: 'Speed', stroke: '#fafafa', width: 1.5, fill: 'rgba(250,250,250,0.05)', points: { show: false } },
          ],
          yFmt: intFmt,
          colors: ['#fafafa'],
        },
        {
          el: el2,
          data: [ts, s2a, s2b],
          series: [
            {},
            { label: 'Pitch', stroke: '#fafafa', width: 1.5, points: { show: false } },
            { label: 'AoA', stroke: '#a1a1aa', width: 1.35, dash: [4, 3], points: { show: false } },
          ],
          yFmt: degFmt,
          colors: ['#fafafa', '#a1a1aa'],
        },
        {
          el: el3,
          data: [ts, s3a],
          series: [
            {},
            { label: hasG ? 'G' : 'VS', stroke: '#fafafa', width: 1.5, fill: 'rgba(250,250,250,0.04)', points: { show: false } },
          ],
          yFmt: hasG ? (v) => `${v.toFixed(1)}G` : (v) => `${v > 0 ? '+' : ''}${Math.round(v)}`,
          colors: ['#fafafa'],
        },
      ];
    }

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
  let lastBuildKey = '';

  onMount(() => {
    mounted = true;
    return () => {
      mounted = false;
      destroyCharts();
    };
  });

  // Rebuild uPlot instances whenever flight, viewMode, or phaseWindow changes
  $effect(() => {
    const doc = flight;
    if (!mounted) return;
    const key = `${doc?.id ?? 'none'}:${viewMode}:${phaseWindow?.tStart ?? 'all'}:${phaseWindow?.tEnd ?? 'all'}`;
    if (key !== lastBuildKey) {
      lastBuildKey = key;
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
  class={layout === 'sidebar'
    ? 'w-full h-full min-h-0 flex flex-col divide-y divide-border overflow-y-auto select-none bg-background'
    : 'w-full h-full min-h-0 grid grid-cols-2 grid-rows-2 gap-px bg-border overflow-hidden select-none'}
  aria-label="Synchronized telemetry charts"
>
  <!-- Panel 1 -->
  <div
    class="bg-background flex flex-col min-w-0 {layout === 'sidebar'
      ? 'flex-1 min-h-[112px] px-2.5 pt-1.5 pb-1'
      : 'min-h-0 px-3.5 pt-2 pb-1'}"
  >
    <div class="flex items-baseline justify-between gap-2 mb-0.5 shrink-0">
      <span class="text-[11px] font-medium text-muted-foreground truncate">
        {#if viewMode === 'orbital'}
          Ap / Pe (km)
        {:else if viewMode === 'transfer'}
          Altitude (km)
        {:else if viewMode === 'landing'}
          Radar AGL (m)
        {:else}
          Altitude (m)
        {/if}
      </span>
      <span class="text-[11px] tabular-mono font-medium text-foreground shrink-0">
        {#if liveSample}
          {#if viewMode === 'orbital'}
            <span class="text-amber-200">{liveSample.ap_km.toFixed(1)}</span>
            <span class="text-muted-foreground"> / </span>
            <span class="text-green-300">{liveSample.pe_km.toFixed(1)} km</span>
          {:else if viewMode === 'transfer'}
            {formatAltCompact(liveSample.alt)}
          {:else if viewMode === 'landing'}
            {formatAltCompact(liveSample.agl)}
          {:else}
            {formatAltCompact(liveSample.alt)}
          {/if}
        {:else}
          —
        {/if}
      </span>
    </div>
    <div bind:this={el0} class="flex-1 min-h-0 w-full relative cursor-crosshair"></div>
  </div>

  <!-- Panel 2 -->
  <div
    class="bg-background flex flex-col min-w-0 {layout === 'sidebar'
      ? 'flex-1 min-h-[112px] px-2.5 pt-1.5 pb-1'
      : 'min-h-0 px-3.5 pt-2 pb-1'}"
  >
    <div class="flex items-baseline justify-between gap-2 mb-0.5 shrink-0">
      <span class="text-[11px] font-medium text-muted-foreground truncate">
        {#if viewMode === 'orbital'}
          Orbital Speed
        {:else if viewMode === 'transfer'}
          Velocity
        {:else if viewMode === 'landing'}
          Vspd / Hspd
        {:else}
          {isRocket ? 'Surface Speed' : 'Airspeed'}
        {/if}
      </span>
      <span class="text-[11px] tabular-mono font-medium text-foreground shrink-0">
        {#if liveSample}
          {#if viewMode === 'orbital' || viewMode === 'transfer'}
            {(liveSample.ospd ?? liveSample.spd).toFixed(0)} m/s
          {:else if viewMode === 'landing'}
            {formatSigned(liveSample.vs, 1)}
            <span class="text-muted-foreground font-normal ml-1">
              H {liveSample.hspd.toFixed(0)}
            </span>
          {:else}
            {liveSample.spd.toFixed(0)} m/s
            <span class="text-muted-foreground font-normal ml-1">
              M{liveSample.mach.toFixed(2)}
            </span>
          {/if}
        {:else}
          —
        {/if}
      </span>
    </div>
    <div bind:this={el1} class="flex-1 min-h-0 w-full relative cursor-crosshair"></div>
  </div>

  <!-- Panel 3 -->
  <div
    class="bg-background flex flex-col min-w-0 {layout === 'sidebar'
      ? 'flex-1 min-h-[112px] px-2.5 pt-1.5 pb-1'
      : 'min-h-0 px-3.5 pt-2 pb-1'}"
  >
    <div class="flex items-baseline justify-between gap-2 mb-0.5 shrink-0">
      <div class="flex items-center gap-2 min-w-0">
        <span class="text-[11px] font-medium text-muted-foreground truncate">
          {#if viewMode === 'orbital'}
            {hasKepler ? 'Inc / Ecc (%)' : 'Altitude (km)'}
          {:else if viewMode === 'transfer'}
            {hasDv ? 'Remaining dV' : 'Fuel'}
          {:else if viewMode === 'landing'}
            Throttle (%)
          {:else}
            Pitch &amp; AoA (°)
          {/if}
        </span>
      </div>
      <span class="text-[11px] tabular-mono font-medium text-foreground shrink-0">
        {#if liveSample}
          {#if viewMode === 'orbital'}
            {#if hasKepler}
              {(liveSample.inc ?? 0).toFixed(1)}°
              <span class="text-muted-foreground font-normal ml-1">
                e={(liveSample.ecc ?? 0).toFixed(3)}
              </span>
            {:else}
              {(liveSample.alt / 1000).toFixed(1)} km
            {/if}
          {:else if viewMode === 'transfer'}
            {hasDv && liveSample.dv != null
              ? `${Math.round(liveSample.dv).toLocaleString()} m/s`
              : liveSample.fuel_pct != null
                ? `${Math.round(liveSample.fuel_pct)}%`
                : `${Math.round(liveSample.fuel).toLocaleString()} u`}
          {:else if viewMode === 'landing'}
            {Math.round(liveSample.thr * 100)}%
          {:else}
            {formatSigned(liveSample.pitch, 1)}°
            <span class="text-muted-foreground font-normal ml-1">
              AoA {formatSigned(liveSample.aoa, 1)}°
            </span>
          {/if}
        {:else}
          —
        {/if}
      </span>
    </div>
    <div bind:this={el2} class="flex-1 min-h-0 w-full relative cursor-crosshair"></div>
  </div>

  <!-- Panel 4 -->
  <div
    class="bg-background flex flex-col min-w-0 {layout === 'sidebar'
      ? 'flex-1 min-h-[112px] px-2.5 pt-1.5 pb-1'
      : 'min-h-0 px-3.5 pt-2 pb-1'}"
  >
    <div class="flex items-baseline justify-between gap-2 mb-0.5 shrink-0">
      <span class="text-[11px] font-medium text-muted-foreground truncate">
        {#if viewMode === 'orbital'}
          {hasDv ? 'Stage dV' : 'Fuel'}
        {:else if viewMode === 'transfer'}
          {hasThrust ? 'Thrust (kN)' : 'Throttle (%)'}
        {:else if viewMode === 'landing'}
          Pitch (°)
        {:else}
          {hasG ? 'G-Force' : 'Vertical Speed'}
        {/if}
      </span>
      <span class="text-[11px] tabular-mono font-medium text-foreground shrink-0">
        {#if liveSample}
          {#if viewMode === 'orbital'}
            {hasDv && liveSample.dv != null
              ? `${Math.round(liveSample.dv).toLocaleString()} m/s`
              : liveSample.fuel_pct != null
                ? `${Math.round(liveSample.fuel_pct)}%`
                : `${Math.round(liveSample.fuel).toLocaleString()} u`}
          {:else if viewMode === 'transfer'}
            {hasThrust && liveSample.thrust_kn != null
              ? `${liveSample.thrust_kn.toFixed(1)} kN`
              : `${Math.round(liveSample.thr * 100)}%`}
          {:else if viewMode === 'landing'}
            {formatSigned(liveSample.pitch, 1)}°
          {:else if hasG && liveSample.g != null}
            {liveSample.g.toFixed(2)} G
            <span class="text-muted-foreground font-normal ml-1">
              THR {Math.round(liveSample.thr * 100)}%
            </span>
          {:else}
            {formatSigned(liveSample.vs, 1)} m/s
          {/if}
        {:else}
          —
        {/if}
      </span>
    </div>
    <div bind:this={el3} class="flex-1 min-h-0 w-full relative cursor-crosshair"></div>
  </div>
</section>
