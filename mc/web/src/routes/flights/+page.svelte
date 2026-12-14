<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import {
    Activity,
    AlertCircle,
    PanelLeftClose,
    Pause,
    Plane,
    Play,
    RefreshCw,
    Rocket,
    RotateCcw,
    Search,
    SkipBack,
    SkipForward,
    X,
  } from 'lucide-svelte';
  import FlightReplayViewport from '$lib/studio/FlightReplayViewport.svelte';
  import FlightUPlotCharts from '$lib/studio/FlightUPlotCharts.svelte';
  import { fetchFlight, fetchFlights, parseFlightQuery } from '$lib/studio/api';
  import {
    formatAltCompact,
    formatDuration,
    formatMissionTime,
    formatTimestampShort,
  } from '$lib/studio/flight';
  import type {
    FlightDocument,
    FlightEvent,
    FlightKind,
    FlightSummary,
  } from '$lib/studio/types';

  let flights = $state<FlightSummary[]>([]);
  let activeFlightId = $state<string | null>(null);
  let activeFlight = $state<FlightDocument | null>(null);

  let loadingFlight = $state(false);
  let reloading = $state(false);
  let errorMsg = $state<string | null>(null);

  let sidebarTab = $state<'flights' | 'events'>('flights');
  let sidebarCollapsed = $state(false);
  let kindFilter = $state<'ALL' | FlightKind>('ALL');
  let query = $state('');

  let flightTime = $state(0);
  let playing = $state(false);
  let playbackSpeed = $state<1 | 2 | 4 | 8>(1);
  let showBiomeEvents = $state(false);

  let flightAbort: AbortController | null = null;

  const SPEED_CHOICES = [1, 2, 4, 8] as const;

  const samples = $derived(activeFlight?.samples ?? []);
  const tStart = $derived(samples.length > 0 ? samples[0].t : 0);
  const tEnd = $derived(samples.length > 0 ? samples[samples.length - 1].t : 0);
  const durationS = $derived(Math.max(0.001, tEnd - tStart));
  const progressPct = $derived(
    Math.max(0, Math.min(100, ((flightTime - tStart) / durationS) * 100)),
  );

  const filteredFlights = $derived.by(() => {
    const q = query.trim().toLowerCase();
    return flights.filter((f) => {
      if (kindFilter !== 'ALL' && f.kind !== kindFilter) return false;
      if (!q) return true;
      return (
        f.mission.toLowerCase().includes(q) ||
        f.vessel.toLowerCase().includes(q) ||
        f.body.toLowerCase().includes(q) ||
        f.id.toLowerCase().includes(q)
      );
    });
  });

  const allEvents = $derived(activeFlight?.events ?? []);
  const biomeEventCount = $derived(allEvents.filter((ev) => ev.category === 'biome').length);
  const visibleEvents = $derived(
    showBiomeEvents ? allEvents : allEvents.filter((ev) => ev.category !== 'biome'),
  );

  const currentEventIndex = $derived.by((): number => {
    let idx = -1;
    for (let i = 0; i < visibleEvents.length; i++) {
      if (visibleEvents[i].t <= flightTime + 0.5) idx = i;
    }
    return idx;
  });

  function eventPct(ev: FlightEvent): number {
    return Math.max(0, Math.min(100, ((ev.t - tStart) / durationS) * 100));
  }

  async function loadFlight(id: string): Promise<void> {
    flightAbort?.abort();
    const controller = new AbortController();
    flightAbort = controller;

    activeFlightId = id;
    playing = false;
    loadingFlight = true;
    errorMsg = null;

    try {
      const loaded = await fetchFlight(id, controller.signal);
      if (controller.signal.aborted) return;
      activeFlight = loaded;
      flightTime = loaded.samples.length > 0 ? loaded.samples[0].t : 0;
      window.history.replaceState(null, '', `/flights?flight=${encodeURIComponent(loaded.id)}`);
      document.title = `${loaded.meta.mission} · Flight Replay · OOPS Mission Control`;
    } catch (err: unknown) {
      if (controller.signal.aborted) return;
      errorMsg = err instanceof Error ? err.message : 'Failed to load recorded flight.';
    } finally {
      if (!controller.signal.aborted) {
        loadingFlight = false;
      }
    }
  }

  async function handleReload(): Promise<void> {
    reloading = true;
    errorMsg = null;
    try {
      const list = await fetchFlights();
      flights = list;
      if (activeFlightId && list.some((f) => f.id === activeFlightId)) {
        await loadFlight(activeFlightId);
      } else if (list.length > 0) {
        await loadFlight(list[0].id);
      } else {
        activeFlightId = null;
        activeFlight = null;
      }
    } catch (err: unknown) {
      errorMsg = err instanceof Error ? err.message : 'Failed to load flights list.';
    } finally {
      reloading = false;
    }
  }

  function handleTogglePlay(): void {
    if (!activeFlight || samples.length < 2) return;
    if (!playing && flightTime >= tEnd - 0.05) {
      flightTime = tStart;
    }
    playing = !playing;
  }

  function handleSeek(t: number): void {
    if (!activeFlight || samples.length === 0) return;
    flightTime = Math.max(tStart, Math.min(tEnd, t));
  }

  function handleChartScrub(t: number, pauseIfPlaying: boolean): void {
    if (pauseIfPlaying && playing) {
      playing = false;
    }
    handleSeek(t);
  }

  function stepBy(deltaS: number): void {
    handleSeek(flightTime + deltaS);
  }

  function handleScrubInput(e: Event): void {
    const val = Number((e.currentTarget as HTMLInputElement).value);
    if (Number.isFinite(val)) handleSeek(val);
  }

  // Smooth real-time playback loop
  $effect(() => {
    if (!playing || !activeFlight || samples.length < 2) return;
    const endTime = samples[samples.length - 1].t;
    let raf = 0;
    let prevMs = performance.now();

    const tick = (now: number): void => {
      raf = requestAnimationFrame(tick);
      const dt = Math.min(0.1, Math.max(0, (now - prevMs) / 1000));
      prevMs = now;
      if (dt <= 0) return;
      const nextT = untrack(() => flightTime) + dt * playbackSpeed;
      if (nextT >= endTime) {
        flightTime = endTime;
        playing = false;
      } else {
        flightTime = nextT;
      }
    };

    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  });

  function handleKeydown(e: KeyboardEvent): void {
    const target = e.target as HTMLElement | null;
    if (target) {
      if (
        target.tagName === 'TEXTAREA' ||
        target.tagName === 'SELECT' ||
        target.isContentEditable
      ) {
        return;
      }
      if (target.tagName === 'INPUT') {
        const inputType = ((target as HTMLInputElement).type || 'text').toLowerCase();
        if (inputType !== 'range' && inputType !== 'checkbox') {
          return;
        }
      }
    }
    if (e.metaKey || e.ctrlKey || e.altKey) return;

    if (e.code === 'Space') {
      e.preventDefault();
      if (document.activeElement instanceof HTMLElement) {
        document.activeElement.blur();
      }
      handleTogglePlay();
      return;
    }

    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault();
      const step = e.shiftKey ? 1 : 5;
      stepBy(e.key === 'ArrowRight' ? step : -step);
      return;
    }

    const low = e.key.toLowerCase();
    if (low === 'b') {
      e.preventDefault();
      sidebarCollapsed = !sidebarCollapsed;
      return;
    }
    if (low === 'r') {
      e.preventDefault();
      void handleReload();
      return;
    }
  }

  onMount(() => {
    window.addEventListener('keydown', handleKeydown);

    void (async () => {
      try {
        const list = await fetchFlights();
        flights = list;
        const requested = parseFlightQuery(window.location.search);
        if (requested && list.some((f) => f.id === requested)) {
          await loadFlight(requested);
        } else if (requested) {
          await loadFlight(requested);
        } else if (list.length > 0) {
          await loadFlight(list[0].id);
        }
      } catch (err: unknown) {
        errorMsg = err instanceof Error ? err.message : 'Failed to load flights list.';
      }
    })();

    return () => {
      flightAbort?.abort();
      window.removeEventListener('keydown', handleKeydown);
    };
  });
</script>

<div class="flex flex-1 min-h-0 h-full overflow-hidden bg-background">
  <!-- Sharp Rectilinear Collapsible Left Sidebar (280px) -->
  <aside
    class="shrink-0 h-full bg-card border-border flex flex-col min-h-0 overflow-hidden transition-[width] duration-150 {sidebarCollapsed
      ? 'w-0 border-r-0'
      : 'w-[280px] border-r'}"
    aria-label="Flights and Events"
  >
    <div class="w-[280px] h-full flex flex-col min-h-0">
      <!-- Sidebar Header: Flights | Events + Reload + Collapse -->
      <div class="px-3 py-2.5 border-b border-border flex items-center gap-1.5 shrink-0">
        <div
          class="flex-1 grid grid-cols-2 p-0.5 rounded-md bg-secondary border border-border"
          role="tablist"
          aria-label="Sidebar mode"
        >
          <button
            type="button"
            role="tab"
            aria-selected={sidebarTab === 'flights'}
            class="h-6 rounded-sm text-xs font-medium cursor-pointer transition-colors {sidebarTab === 'flights'
              ? 'bg-primary text-primary-foreground'
              : 'text-muted-foreground hover:text-foreground'}"
            onclick={() => (sidebarTab = 'flights')}
          >
            Flights
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={sidebarTab === 'events'}
            class="h-6 rounded-sm text-xs font-medium cursor-pointer transition-colors {sidebarTab === 'events'
              ? 'bg-primary text-primary-foreground'
              : 'text-muted-foreground hover:text-foreground'}"
            onclick={() => (sidebarTab = 'events')}
          >
            Events
          </button>
        </div>

        <button
          type="button"
          class="w-7 h-7 rounded-sm border border-transparent hover:border-border hover:bg-secondary text-muted-foreground hover:text-foreground inline-flex items-center justify-center cursor-pointer transition-colors shrink-0"
          title="Refresh recorded flights (R)"
          aria-label="Refresh recorded flights"
          onclick={() => void handleReload()}
          disabled={reloading}
        >
          <RefreshCw class="w-3.5 h-3.5 {reloading ? 'animate-spin' : ''}" />
        </button>

        <button
          type="button"
          class="w-7 h-7 rounded-sm border border-transparent hover:border-border hover:bg-secondary text-muted-foreground hover:text-foreground inline-flex items-center justify-center cursor-pointer transition-colors shrink-0"
          title="Collapse sidebar (B)"
          aria-label="Collapse sidebar"
          onclick={() => (sidebarCollapsed = true)}
        >
          <PanelLeftClose class="w-4 h-4" />
        </button>
      </div>

      {#if sidebarTab === 'flights'}
        <!-- Kind Filter & Search -->
        <div class="px-3 py-2.5 border-b border-border space-y-2 shrink-0">
          <div class="grid grid-cols-3 p-0.5 rounded-sm bg-secondary border border-border">
            {#each (['ALL', 'aircraft', 'rocket'] as const) as f}
              <button
                type="button"
                class="h-6 rounded-sm text-[11px] tabular-mono uppercase cursor-pointer transition-colors {kindFilter === f
                  ? 'bg-background text-foreground border border-border font-medium'
                  : 'text-muted-foreground hover:text-foreground border border-transparent'}"
                onclick={() => (kindFilter = f)}
              >
                {f === 'ALL' ? 'All' : f}
              </button>
            {/each}
          </div>

          <div class="relative">
            <Search
              class="w-3.5 h-3.5 text-zinc-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
            />
            <input
              type="text"
              bind:value={query}
              placeholder="Filter mission or vessel..."
              class="w-full h-7 pl-8 pr-7 rounded-sm border border-border bg-background text-xs text-foreground placeholder:text-zinc-500 focus:outline-none focus:border-zinc-500"
            />
            {#if query}
              <button
                type="button"
                class="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground cursor-pointer"
                onclick={() => (query = '')}
                aria-label="Clear filter"
              >
                <X class="w-3 h-3" />
              </button>
            {/if}
          </div>
        </div>

        <!-- Flight Cards (clean hairline borders, NO curved accent bars) -->
        <div class="flex-1 min-h-0 overflow-y-auto p-2.5 space-y-1.5">
          {#if flights.length === 0}
            <div class="p-4 rounded-md bg-background border border-border text-center space-y-2">
              <Activity class="w-6 h-6 text-zinc-600 mx-auto" />
              <div class="text-xs font-medium text-foreground">No Recorded Flights</div>
              <p class="text-[11.5px] text-muted-foreground leading-relaxed">
                Flights record automatically at 1 Hz into
                <code class="tabular-mono text-[10.5px] text-foreground">logs/flights/</code>
                during aircraft and launch missions.
              </p>
            </div>
          {:else if filteredFlights.length === 0}
            <div class="p-4 text-center text-xs text-muted-foreground">
              No flights match "{query}".
            </div>
          {:else}
            {#each filteredFlights as fl (fl.id)}
              {@const isActive = fl.id === activeFlightId}
              <button
                type="button"
                class="w-full text-left px-3 py-2.5 rounded-md border transition-colors cursor-pointer space-y-1.5 {isActive
                  ? 'bg-secondary border-zinc-500 text-foreground'
                  : 'bg-background/40 border-border/70 hover:bg-secondary/60 hover:border-zinc-700 text-foreground'}"
                onclick={() => void loadFlight(fl.id)}
              >
                <div class="flex items-start justify-between gap-2">
                  <div class="flex items-center gap-1.5 min-w-0">
                    {#if fl.kind === 'rocket'}
                      <Rocket class="w-3.5 h-3.5 text-muted-foreground shrink-0" />
                    {:else}
                      <Plane class="w-3.5 h-3.5 text-muted-foreground shrink-0" />
                    {/if}
                    <span class="text-[13px] font-medium truncate">{fl.mission}</span>
                  </div>
                  <span
                    class="px-1.5 py-0.5 rounded-sm border border-border bg-card text-[10px] tabular-mono uppercase text-muted-foreground shrink-0"
                  >
                    {fl.body}
                  </span>
                </div>

                <div class="flex items-center justify-between gap-2 text-[11.5px] text-muted-foreground">
                  <span class="truncate">{fl.vessel}</span>
                  <span class="tabular-mono shrink-0">{formatDuration(fl.duration_s)}</span>
                </div>

                <div class="flex items-center justify-between gap-2 text-[11px] tabular-mono text-zinc-500">
                  <span>↑ {formatAltCompact(fl.max_alt_m)} · {fl.distance_km.toFixed(1)} km</span>
                  <span>{formatTimestampShort(fl.started_at, fl.mtime)}</span>
                </div>
              </button>
            {/each}
          {/if}
        </div>
      {:else}
        <!-- Events Tab (clean hairline borders, NO curved accent bars) -->
        <div class="flex-1 min-h-0 overflow-y-auto p-2.5 space-y-1">
          {#if !activeFlight}
            <div class="p-4 text-center text-xs text-muted-foreground">
              Select a flight to inspect timeline events.
            </div>
          {:else if visibleEvents.length === 0 && biomeEventCount === 0}
            <div class="p-4 text-center text-xs text-muted-foreground">
              No discrete events recorded for this flight.
            </div>
          {:else}
            <div class="px-1 pb-2 flex items-center justify-between gap-2 text-[11px] text-muted-foreground">
              <span class="tabular-mono">{visibleEvents.length} events</span>
              {#if biomeEventCount > 0}
                <button
                  type="button"
                  class="h-5 px-1.5 rounded-sm border tabular-mono text-[10px] cursor-pointer transition-colors {showBiomeEvents
                    ? 'bg-primary text-primary-foreground border-primary'
                    : 'border-border bg-background text-muted-foreground hover:text-foreground'}"
                  onclick={() => (showBiomeEvents = !showBiomeEvents)}
                >
                  Biomes ({biomeEventCount})
                </button>
              {/if}
            </div>

            {#each visibleEvents as ev, idx (`${ev.t}-${ev.label}-${idx}`)}
              {@const passed = flightTime >= ev.t}
              {@const isCurrent = idx === currentEventIndex}
              <button
                type="button"
                class="w-full text-left px-2.5 py-2 rounded-md border transition-colors cursor-pointer grid grid-cols-[12px_54px_1fr] items-baseline gap-2 {isCurrent
                  ? 'bg-secondary border-zinc-500 text-foreground'
                  : 'bg-transparent border-transparent hover:bg-secondary/60 hover:border-border text-foreground'}"
                onclick={() => handleSeek(ev.t)}
              >
                <span class="flex items-center justify-center self-center">
                  <span
                    class="w-1.5 h-1.5 rounded-full border transition-colors {isCurrent
                      ? 'bg-foreground border-foreground'
                      : passed
                        ? 'bg-zinc-400 border-zinc-400'
                        : 'bg-card border-zinc-600'}"
                  ></span>
                </span>
                <span
                  class="tabular-mono text-[11px] {isCurrent
                    ? 'text-foreground font-medium'
                    : 'text-muted-foreground'}"
                >
                  {formatMissionTime(ev.t, false)}
                </span>
                <span class="min-w-0">
                  <span class="block text-xs font-medium truncate">{ev.label}</span>
                  <span class="block text-[11px] tabular-mono text-muted-foreground truncate">
                    {ev.phase || 'flight'} · {formatAltCompact(ev.alt)}
                  </span>
                </span>
              </button>
            {/each}
          {/if}
        </div>
      {/if}

      <!-- Sidebar Footer -->
      <div
        class="px-3.5 py-2.5 border-t border-border flex items-center justify-between text-[11px] text-muted-foreground shrink-0"
      >
        <span class="tabular-mono">
          {sidebarTab === 'flights'
            ? `${flights.length} recording${flights.length === 1 ? '' : 's'}`
            : `${visibleEvents.length} event${visibleEvents.length === 1 ? '' : 's'}`}
        </span>
        <span class="inline-flex items-center gap-1">
          <kbd class="px-1.5 py-0.5 rounded-sm border border-border bg-background text-[10px] tabular-mono text-foreground">
            Space
          </kbd>
          <span>play</span>
        </span>
      </div>
    </div>
  </aside>

  <!-- Main Right Workspace: 3D Viewport (~58%) + Transport Bar (48px) + uPlot 2x2 Charts (~42%) -->
  <main class="flex-1 min-w-0 min-h-0 flex flex-col bg-background overflow-hidden">
    {#if errorMsg}
      <div
        class="shrink-0 px-4 py-2 border-b border-[color:var(--status-danger-border)] bg-[color:var(--status-danger-bg)] text-red-300 text-xs flex items-center justify-between gap-3"
      >
        <div class="flex items-center gap-2 min-w-0">
          <AlertCircle class="w-4 h-4 shrink-0" />
          <span class="truncate">{errorMsg}</span>
        </div>
        <button
          type="button"
          class="text-red-200 hover:text-white cursor-pointer"
          onclick={() => (errorMsg = null)}
          aria-label="Dismiss error"
        >
          <X class="w-3.5 h-3.5" />
        </button>
      </div>
    {/if}

    <!-- 3D Tacview Viewport (~58%) -->
    <section class="flex-[58_1_0] min-h-[220px] flex flex-col min-w-0 overflow-hidden">
      <FlightReplayViewport
        flight={activeFlight}
        currentTime={flightTime}
        {showBiomeEvents}
        {sidebarCollapsed}
        loading={loadingFlight}
        onSeek={handleSeek}
        onToggleBiomeEvents={() => (showBiomeEvents = !showBiomeEvents)}
        onExpandSidebar={() => (sidebarCollapsed = false)}
      />
    </section>

    <!-- Sleek Transport Bar (48px) -->
    <section
      class="h-12 shrink-0 border-y border-border bg-card px-4 flex items-center gap-3.5"
      aria-label="Playback transport"
    >
      <div class="flex items-center gap-1 shrink-0">
        <button
          type="button"
          class="w-7 h-7 rounded-sm border border-transparent hover:border-border hover:bg-secondary text-muted-foreground hover:text-foreground inline-flex items-center justify-center cursor-pointer transition-colors disabled:opacity-40"
          title="Reset to start"
          aria-label="Reset to start"
          disabled={!activeFlight}
          onclick={() => handleSeek(tStart)}
        >
          <RotateCcw class="w-3.5 h-3.5" />
        </button>

        <button
          type="button"
          class="w-7 h-7 rounded-sm border border-transparent hover:border-border hover:bg-secondary text-muted-foreground hover:text-foreground inline-flex items-center justify-center cursor-pointer transition-colors disabled:opacity-40"
          title="Step back 5s (←)"
          aria-label="Step back 5 seconds"
          disabled={!activeFlight}
          onclick={() => stepBy(-5)}
        >
          <SkipBack class="w-3.5 h-3.5" />
        </button>

        <button
          type="button"
          class="w-8 h-8 rounded-md bg-primary text-primary-foreground hover:bg-zinc-200 inline-flex items-center justify-center cursor-pointer transition-colors disabled:opacity-40"
          title="Play / Pause (Space)"
          aria-label={playing ? 'Pause' : 'Play'}
          disabled={!activeFlight || samples.length < 2}
          onclick={handleTogglePlay}
        >
          {#if playing}
            <Pause class="w-3.5 h-3.5 fill-current" />
          {:else}
            <Play class="w-3.5 h-3.5 fill-current ml-0.5" />
          {/if}
        </button>

        <button
          type="button"
          class="w-7 h-7 rounded-sm border border-transparent hover:border-border hover:bg-secondary text-muted-foreground hover:text-foreground inline-flex items-center justify-center cursor-pointer transition-colors disabled:opacity-40"
          title="Step forward 5s (→)"
          aria-label="Step forward 5 seconds"
          disabled={!activeFlight}
          onclick={() => stepBy(5)}
        >
          <SkipForward class="w-3.5 h-3.5" />
        </button>
      </div>

      <!-- Speed Selector: 1× / 2× / 4× / 8× -->
      <div
        class="inline-flex items-center p-0.5 rounded-md bg-secondary border border-border shrink-0"
        role="group"
        aria-label="Playback speed"
      >
        {#each SPEED_CHOICES as spd (spd)}
          <button
            type="button"
            class="h-6 px-2 rounded-sm tabular-mono text-[11.5px] cursor-pointer transition-colors {playbackSpeed === spd
              ? 'bg-background text-foreground border border-border font-medium'
              : 'text-muted-foreground hover:text-foreground border border-transparent'}"
            onclick={() => (playbackSpeed = spd)}
          >
            {spd}×
          </button>
        {/each}
      </div>

      <!-- Scrubber with Event Tick Marks -->
      <div class="flex-1 min-w-[120px] h-8 relative flex items-center">
        <div class="absolute inset-x-0 h-1 rounded-full bg-accent overflow-hidden pointer-events-none">
          <div class="h-full bg-primary" style="width: {progressPct.toFixed(2)}%;"></div>
        </div>

        <div class="absolute inset-x-0 top-0 bottom-0 pointer-events-none z-10">
          {#each visibleEvents as ev, idx (`tick-${ev.t}-${idx}`)}
            {@const passed = flightTime >= ev.t}
            <button
              type="button"
              class="absolute top-0.5 w-[2px] h-2 -translate-x-1/2 rounded-xs pointer-events-auto cursor-pointer transition-all hover:h-2.5 hover:bg-foreground {passed
                ? 'bg-zinc-200/80'
                : 'bg-zinc-600'}"
              style="left: {eventPct(ev).toFixed(2)}%;"
              title="{ev.label} ({formatMissionTime(ev.t, false)})"
              aria-label="Jump to {ev.label}"
              onclick={() => handleSeek(ev.t)}
            ></button>
          {/each}
        </div>

        <input
          type="range"
          min={tStart}
          max={Math.max(tStart + 0.1, tEnd)}
          step={0.1}
          value={flightTime}
          disabled={!activeFlight || samples.length < 2}
          oninput={handleScrubInput}
          class="transport-scrubber w-full h-8 relative z-20 cursor-pointer disabled:cursor-not-allowed"
          aria-label="Flight timeline scrubber"
        />
      </div>

      <!-- Tabular Time Readout -->
      <div class="tabular-mono text-xs text-foreground whitespace-nowrap shrink-0 min-w-[124px] text-right">
        {formatMissionTime(flightTime, false)}
        <span class="text-muted-foreground">
          / {formatMissionTime(tEnd, false).replace(/^T\+/, '')}
        </span>
      </div>
    </section>

    <!-- Synchronized 2x2 uPlot Telemetry Charts (~42%) -->
    <div class="flex-[42_1_0] min-h-[190px] flex flex-col min-w-0 overflow-hidden">
      {#if activeFlight && samples.length > 1}
        <FlightUPlotCharts
          flight={activeFlight}
          currentTime={flightTime}
          onScrub={handleChartScrub}
        />
      {:else}
        <div
          class="flex-1 bg-background flex items-center justify-center text-xs text-muted-foreground"
        >
          {loadingFlight
            ? 'Loading synchronized telemetry...'
            : 'Telemetry charts appear when a flight recording is loaded.'}
        </div>
      {/if}
    </div>
  </main>
</div>

<style>
  input[type='range'].transport-scrubber {
    -webkit-appearance: none;
    appearance: none;
    background: transparent;
    outline: none;
  }

  input[type='range'].transport-scrubber::-webkit-slider-thumb {
    -webkit-appearance: none;
    appearance: none;
    width: 13px;
    height: 13px;
    border-radius: 50%;
    background: #fafafa;
    border: 2px solid #09090b;
    box-shadow: 0 0 0 1px #fafafa;
    cursor: pointer;
  }

  input[type='range'].transport-scrubber::-moz-range-thumb {
    width: 13px;
    height: 13px;
    border-radius: 50%;
    background: #fafafa;
    border: 2px solid #09090b;
    box-shadow: 0 0 0 1px #fafafa;
    cursor: pointer;
  }
</style>
