<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import {
    Activity,
    AlertCircle,
    ChevronDown,
    Eye,
    Layers,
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
    SlidersHorizontal,
    X,
  } from 'lucide-svelte';
  import FlightReplayViewport from '$lib/studio/FlightReplayViewport.svelte';
  import FlightUPlotCharts from '$lib/studio/FlightUPlotCharts.svelte';
  import OrbitalReplayViewport from '$lib/studio/OrbitalReplayViewport.svelte';
  import {
    fetchFlight,
    fetchFlights,
    fetchRelatedFlights,
    fetchTerrainCatalog,
    parseFlightQuery,
  } from '$lib/studio/api';
  import {
    formatAltCompact,
    formatDuration,
    formatMissionTime,
    formatTimestampShort,
    formatUTCompact,
    interpolateSample,
  } from '$lib/studio/flight';
  import {
    computePhasePlaybackRate,
    DEFAULT_DISPLAY_OPTIONS,
    OVERLAY_PALETTE,
  } from '$lib/studio/orbital';
  import type {
    BodyCatalogEntry,
    FlightDisplayOptions,
    FlightDocument,
    FlightEvent,
    FlightOverlayEntry,
    FlightPhase,
    FlightSummary,
    FlightViewMode,
    RelatedFlightInfo,
  } from '$lib/studio/types';

  const DISPLAY_STORAGE_KEY = 'oops.flights.display.v1';

  let flights = $state<FlightSummary[]>([]);
  let activeFlightId = $state<string | null>(null);
  let activeFlight = $state<FlightDocument | null>(null);
  let relatedFlights = $state<RelatedFlightInfo[]>([]);
  let overlays = $state<FlightOverlayEntry[]>([]);
  let loadingOverlayId = $state<string | null>(null);

  let bodiesCatalog = $state<Record<string, BodyCatalogEntry>>({});
  let scannedBodies = $state<string[]>(['Kerbin', 'Mun', 'Minmus']);

  let loadingFlight = $state(false);
  let reloading = $state(false);
  let errorMsg = $state<string | null>(null);

  let sidebarTab = $state<'flights' | 'events'>('flights');
  let sidebarCollapsed = $state(false);
  let kindFilter = $state<'ALL' | 'aircraft' | 'rocket'>('ALL');
  let query = $state('');

  // V5.1 Phase, View Mode & Display state
  let activePhaseId = $state<string | null>(null); // null = [ALL]
  let viewMode = $state<FlightViewMode>('tactical');
  let focusBody = $state<string>('Kerbin');
  let autoCut = $state(true);
  let resetCamTrigger = $state(0);

  let display = $state<FlightDisplayOptions>({ ...DEFAULT_DISPLAY_OPTIONS });
  let displayMenuOpen = $state(false);
  let overlayMenuOpen = $state(false);
  let displayWrapEl = $state<HTMLDivElement | undefined>();
  let overlayWrapEl = $state<HTMLDivElement | undefined>();

  // Playback state
  type PlaybackSpeedChoice = 1 | 4 | 10 | 100 | 'phase';
  const SPEED_CHOICES: readonly PlaybackSpeedChoice[] = [1, 4, 10, 100, 'phase'];

  let flightTime = $state(0);
  let playing = $state(false);
  let playbackSpeed = $state<PlaybackSpeedChoice>(1);
  let showBiomeEvents = $state(false);

  let flightAbort: AbortController | null = null;

  const samples = $derived(activeFlight?.samples ?? []);
  const phases = $derived<FlightPhase[]>(activeFlight?.phases ?? []);
  const activePhase = $derived(
    activePhaseId ? (phases.find((p) => p.id === activePhaseId) ?? null) : null,
  );

  // Scrubber & chart time window: active phase window or full flight
  const fullTStart = $derived(samples.length > 0 ? samples[0].t : 0);
  const fullTEnd = $derived(samples.length > 0 ? samples[samples.length - 1].t : 0);
  const viewTStart = $derived(activePhase ? activePhase.t_start : fullTStart);
  const viewTEnd = $derived(activePhase ? activePhase.t_end : fullTEnd);
  const viewDurationS = $derived(Math.max(0.001, viewTEnd - viewTStart));
  const progressPct = $derived(
    Math.max(0, Math.min(100, ((flightTime - viewTStart) / viewDurationS) * 100)),
  );

  const phaseWindow = $derived(
    activePhase ? { tStart: activePhase.t_start, tEnd: activePhase.t_end } : null,
  );

  const liveSample = $derived.by(() => {
    if (samples.length === 0) return null;
    return interpolateSample(samples, flightTime);
  });

  // Current phase at playhead (for Auto-Cut and highlight)
  const playheadPhase = $derived.by((): FlightPhase | null => {
    if (phases.length === 0) return null;
    for (const p of phases) {
      if (flightTime >= p.t_start - 0.5 && flightTime <= p.t_end + 0.5) return p;
    }
    return phases[0];
  });

  const filteredFlights = $derived.by(() => {
    const q = query.trim().toLowerCase();
    return flights.filter((f) => {
      if (kindFilter === 'aircraft' && f.kind !== 'aircraft') return false;
      if (kindFilter === 'rocket' && f.kind !== 'rocket' && f.kind !== 'mission') return false;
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
  const windowEvents = $derived(
    visibleEvents.filter((ev) => ev.t >= viewTStart - 0.5 && ev.t <= viewTEnd + 0.5),
  );

  const currentEventIndex = $derived.by((): number => {
    let idx = -1;
    for (let i = 0; i < visibleEvents.length; i++) {
      if (visibleEvents[i].t <= flightTime + 0.5) idx = i;
    }
    return idx;
  });

  const activeOverlayCount = $derived(overlays.filter((o) => o.visible).length);

  function eventPct(ev: FlightEvent): number {
    return Math.max(0, Math.min(100, ((ev.t - viewTStart) / viewDurationS) * 100));
  }

  function persistDisplay(): void {
    try {
      window.localStorage.setItem(DISPLAY_STORAGE_KEY, JSON.stringify(display));
    } catch {
      // ignore storage quota errors
    }
  }

  function loadPersistedDisplay(): void {
    try {
      const raw = window.localStorage.getItem(DISPLAY_STORAGE_KEY);
      if (!raw) return;
      const parsed = JSON.parse(raw) as Partial<FlightDisplayOptions>;
      display = { ...DEFAULT_DISPLAY_OPTIONS, ...parsed };
    } catch {
      // ignore corrupted storage
    }
  }

  function updateDisplay<K extends keyof FlightDisplayOptions>(
    key: K,
    val: FlightDisplayOptions[K],
  ): void {
    display = { ...display, [key]: val };
    persistDisplay();
  }

  function selectPhase(phase: FlightPhase | null): void {
    if (!phase) {
      activePhaseId = null;
      return;
    }
    activePhaseId = phase.id;
    flightTime = phase.t_start;
    viewMode = phase.view_mode;
    focusBody = phase.body;
  }

  function selectViewMode(mode: FlightViewMode): void {
    viewMode = mode;
    if (mode === 'landing') {
      // If current focusBody has atmosphere and Minmus/Mun is scanned, stay on focusBody if flight has samples there,
      // otherwise default smoothly to Minmus if the user hasn't picked an airless body yet
      const bInfo = bodiesCatalog[focusBody];
      const hasAirlessInFlight = (activeFlight?.bodies ?? []).find(
        (b) => (bodiesCatalog[b]?.atmo_m ?? 1) === 0,
      );
      if (bInfo && bInfo.atmo_m > 0) {
        if (hasAirlessInFlight) {
          focusBody = hasAirlessInFlight;
        } else if (scannedBodies.includes('Minmus')) {
          focusBody = 'Minmus';
        }
      }
    }
  }

  async function toggleOverlayCraft(id: string): Promise<void> {
    const existing = overlays.find((o) => o.id === id);
    if (existing) {
      overlays = overlays.map((o) => (o.id === id ? { ...o, visible: !o.visible } : o));
      return;
    }
    loadingOverlayId = id;
    try {
      const doc = await fetchFlight(id);
      const color = OVERLAY_PALETTE[overlays.length % OVERLAY_PALETTE.length];
      overlays = [
        ...overlays,
        {
          id: doc.id,
          label: doc.meta.mission,
          vessel: doc.meta.vessel,
          color,
          visible: true,
          doc,
        },
      ];
    } catch (err: unknown) {
      errorMsg = err instanceof Error ? err.message : 'Failed to load overlay flight.';
    } finally {
      loadingOverlayId = null;
    }
  }

  function removeOverlay(id: string): void {
    overlays = overlays.filter((o) => o.id !== id);
  }

  async function loadFlight(id: string): Promise<void> {
    flightAbort?.abort();
    const controller = new AbortController();
    flightAbort = controller;

    activeFlightId = id;
    playing = false;
    loadingFlight = true;
    errorMsg = null;
    overlays = [];
    relatedFlights = [];

    try {
      const loaded = await fetchFlight(id, controller.signal);
      if (controller.signal.aborted) return;
      activeFlight = loaded;
      activePhaseId = null;
      flightTime = loaded.samples.length > 0 ? loaded.samples[0].t : 0;

      const firstPhase = loaded.phases?.[0];
      viewMode = firstPhase?.view_mode ?? 'tactical';
      focusBody = firstPhase?.body ?? loaded.meta.body ?? 'Kerbin';

      window.history.replaceState(null, '', `/flights?flight=${encodeURIComponent(loaded.id)}`);
      document.title = `${loaded.meta.mission} · Flight Replay · OOPS Mission Control`;

      // Fetch related sibling craft in background
      fetchRelatedFlights(loaded.id, controller.signal)
        .then((rel) => {
          if (!controller.signal.aborted) {
            relatedFlights = rel.related;
          }
        })
        .catch(() => {
          // non-fatal
        });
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
    if (!playing && flightTime >= viewTEnd - 0.05) {
      flightTime = viewTStart;
    }
    playing = !playing;
  }

  function handleSeek(t: number): void {
    if (!activeFlight || samples.length === 0) return;
    const clamped = Math.max(fullTStart, Math.min(fullTEnd, t));
    flightTime = clamped;
    // If user seeks outside an active phase window, clear phase lock
    if (activePhase && (clamped < activePhase.t_start - 1 || clamped > activePhase.t_end + 1)) {
      activePhaseId = null;
    }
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

  // Auto-Cut: when playing in [ALL] mode, smoothly switch viewMode & focusBody across phase boundaries
  let lastAutoCutPhaseId: string | null = null;
  $effect(() => {
    if (!autoCut || activePhaseId !== null || !playing) return;
    const p = playheadPhase;
    if (!p || p.id === lastAutoCutPhaseId) return;
    lastAutoCutPhaseId = p.id;
    viewMode = p.view_mode;
    focusBody = p.body;
  });

  // Smooth playback loop (fixed multipliers OR Phase-compressed adaptive speed)
  $effect(() => {
    if (!playing || !activeFlight || samples.length < 2) return;
    let raf = 0;
    let prevMs = performance.now();

    const tick = (now: number): void => {
      raf = requestAnimationFrame(tick);
      const dt = Math.min(0.1, Math.max(0, (now - prevMs) / 1000));
      prevMs = now;
      if (dt <= 0) return;

      const curT = untrack(() => flightTime);
      const endT = untrack(() => viewTEnd);
      const winDur = untrack(() => viewDurationS);
      const rate =
        playbackSpeed === 'phase'
          ? computePhasePlaybackRate(samples, curT, winDur)
          : playbackSpeed;
      const nextT = curT + dt * rate;
      if (nextT >= endT) {
        flightTime = endT;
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

    if (e.key === '1') {
      e.preventDefault();
      selectViewMode('tactical');
      return;
    }
    if (e.key === '2') {
      e.preventDefault();
      selectViewMode('orbital');
      return;
    }
    if (e.key === '3') {
      e.preventDefault();
      selectViewMode('transfer');
      return;
    }
    if (e.key === '4') {
      e.preventDefault();
      selectViewMode('landing');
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
      if (viewMode === 'tactical') {
        void handleReload();
      } else {
        resetCamTrigger += 1;
      }
      return;
    }
    if (e.key === 'Escape') {
      displayMenuOpen = false;
      overlayMenuOpen = false;
    }
  }

  function handleWindowPointerDown(e: PointerEvent): void {
    const target = e.target as Node | null;
    if (displayMenuOpen && displayWrapEl && target && !displayWrapEl.contains(target)) {
      displayMenuOpen = false;
    }
    if (overlayMenuOpen && overlayWrapEl && target && !overlayWrapEl.contains(target)) {
      overlayMenuOpen = false;
    }
  }

  onMount(() => {
    loadPersistedDisplay();
    window.addEventListener('keydown', handleKeydown);
    window.addEventListener('pointerdown', handleWindowPointerDown);

    void fetchTerrainCatalog()
      .then((cat) => {
        bodiesCatalog = cat.bodies;
        if (cat.scanned.length > 0) scannedBodies = cat.scanned;
      })
      .catch(() => {
        // non-fatal
      });

    void (async () => {
      try {
        const list = await fetchFlights();
        flights = list;
        const requested = parseFlightQuery(window.location.search);
        if (requested) {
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
      window.removeEventListener('pointerdown', handleWindowPointerDown);
    };
  });

  const nonRelatedOtherFlights = $derived.by(() => {
    const relSet = new Set(relatedFlights.map((r) => r.id));
    return flights.filter((f) => f.id !== activeFlightId && !relSet.has(f.id));
  });
</script>

<div class="flex flex-1 min-h-0 h-full overflow-hidden bg-background">
  <!-- Sharp Rectilinear Collapsible Left Sidebar (272px) -->
  <aside
    class="shrink-0 h-full bg-card border-border flex flex-col min-h-0 overflow-hidden transition-[width] duration-150 {sidebarCollapsed
      ? 'w-0 border-r-0'
      : 'w-[272px] border-r'}"
    aria-label="Flights and Events"
  >
    <div class="w-[272px] h-full flex flex-col min-h-0">
      <!-- Sidebar Header -->
      <div class="px-3 py-2 border-b border-border flex items-center gap-1.5 shrink-0">
        <div
          class="flex-1 grid grid-cols-2 p-0.5 rounded-sm bg-secondary border border-border"
          role="tablist"
          aria-label="Sidebar mode"
        >
          <button
            type="button"
            role="tab"
            aria-selected={sidebarTab === 'flights'}
            class="h-6 rounded-xs text-xs font-medium cursor-pointer transition-colors {sidebarTab === 'flights'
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
            class="h-6 rounded-xs text-xs font-medium cursor-pointer transition-colors {sidebarTab === 'events'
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
          title="Refresh recorded flights"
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
        <div class="px-3 py-2 border-b border-border space-y-2 shrink-0">
          <div class="grid grid-cols-3 p-0.5 rounded-sm bg-secondary border border-border">
            {#each (['ALL', 'aircraft', 'rocket'] as const) as f}
              <button
                type="button"
                class="h-6 rounded-xs text-[11px] tabular-mono uppercase cursor-pointer transition-colors {kindFilter === f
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

        <div class="flex-1 min-h-0 overflow-y-auto p-2 space-y-1.5">
          {#if flights.length === 0}
            <div class="p-4 rounded-sm bg-background border border-border text-center space-y-2">
              <Activity class="w-6 h-6 text-zinc-600 mx-auto" />
              <div class="text-xs font-medium text-foreground">No Recorded Flights</div>
              <p class="text-[11.5px] text-muted-foreground leading-relaxed">
                Flights record automatically into
                <code class="tabular-mono text-[10.5px] text-foreground">logs/flights/</code>.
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
                class="w-full text-left px-2.5 py-2 rounded-sm border transition-colors cursor-pointer space-y-1 {isActive
                  ? 'bg-secondary border-zinc-500 text-foreground'
                  : 'bg-background/40 border-border/70 hover:bg-secondary/60 hover:border-zinc-700 text-foreground'}"
                onclick={() => void loadFlight(fl.id)}
              >
                <div class="flex items-start justify-between gap-2">
                  <div class="flex items-center gap-1.5 min-w-0">
                    {#if fl.kind === 'aircraft'}
                      <Plane class="w-3.5 h-3.5 text-muted-foreground shrink-0" />
                    {:else}
                      <Rocket class="w-3.5 h-3.5 text-muted-foreground shrink-0" />
                    {/if}
                    <span class="text-[12.5px] font-medium truncate">{fl.mission}</span>
                  </div>
                  <span
                    class="px-1.5 py-0.5 rounded-xs border border-border bg-card text-[9.5px] tabular-mono uppercase text-muted-foreground shrink-0"
                  >
                    {fl.bodies && fl.bodies.length > 1 ? `${fl.bodies.length} bodies` : fl.body}
                  </span>
                </div>

                <div class="flex items-center justify-between gap-2 text-[11px] text-muted-foreground">
                  <span class="truncate">{fl.vessel}</span>
                  <span class="tabular-mono shrink-0">{formatDuration(fl.duration_s)}</span>
                </div>

                <div class="flex items-center justify-between gap-2 text-[10.5px] tabular-mono text-zinc-500">
                  <span>↑ {formatAltCompact(fl.max_alt_m)} · {fl.distance_km.toFixed(1)} km</span>
                  <span>{formatTimestampShort(fl.started_at, fl.mtime)}</span>
                </div>
              </button>
            {/each}
          {/if}
        </div>
      {:else}
        <div class="flex-1 min-h-0 overflow-y-auto p-2 space-y-1">
          {#if !activeFlight}
            <div class="p-4 text-center text-xs text-muted-foreground">
              Select a flight to inspect timeline events.
            </div>
          {:else if visibleEvents.length === 0 && biomeEventCount === 0}
            <div class="p-4 text-center text-xs text-muted-foreground">
              No discrete events recorded for this flight.
            </div>
          {:else}
            <div class="px-1 pb-1.5 flex items-center justify-between gap-2 text-[11px] text-muted-foreground">
              <span class="tabular-mono">{visibleEvents.length} events</span>
              {#if biomeEventCount > 0}
                <button
                  type="button"
                  class="h-5 px-1.5 rounded-xs border tabular-mono text-[10px] cursor-pointer transition-colors {showBiomeEvents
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
                class="w-full text-left px-2 py-1.5 rounded-sm border transition-colors cursor-pointer grid grid-cols-[10px_52px_1fr] items-baseline gap-2 {isCurrent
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
                  class="tabular-mono text-[10.5px] {isCurrent
                    ? 'text-foreground font-medium'
                    : 'text-muted-foreground'}"
                >
                  {formatMissionTime(ev.t, false)}
                </span>
                <span class="min-w-0">
                  <span class="block text-xs font-medium truncate">{ev.label}</span>
                  <span class="block text-[10.5px] tabular-mono text-muted-foreground truncate">
                    {ev.body || activeFlight.meta.body} · {ev.phase || 'flight'} · {formatAltCompact(ev.alt)}
                  </span>
                </span>
              </button>
            {/each}
          {/if}
        </div>
      {/if}

      <div
        class="px-3 py-2 border-t border-border flex items-center justify-between text-[11px] text-muted-foreground shrink-0"
      >
        <span class="tabular-mono">
          {sidebarTab === 'flights'
            ? `${flights.length} recording${flights.length === 1 ? '' : 's'}`
            : `${visibleEvents.length} event${visibleEvents.length === 1 ? '' : 's'}`}
        </span>
        <span class="inline-flex items-center gap-1">
          <kbd class="px-1 py-0.5 rounded-xs border border-border bg-background text-[10px] tabular-mono text-foreground">
            1–4
          </kbd>
          <span>views</span>
        </span>
      </div>
    </div>
  </aside>

  <!-- Main Right Workspace -->
  <main class="flex-1 min-w-0 min-h-0 flex flex-col bg-background overflow-hidden">
    <!-- V5.1 Top Control Header: Flight Summary + Overlay Craft + Display Popover + Auto-Cut -->
    <div
      class="shrink-0 border-b border-border bg-card px-3 py-1.5 flex items-center justify-between gap-2 flex-wrap"
    >
      <div class="flex items-center gap-2 min-w-0">
        <span class="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground shrink-0">
          Flight Replay
        </span>
        {#if activeFlight}
          <span class="text-zinc-700">/</span>
          <span class="text-xs font-medium text-foreground truncate">
            {activeFlight.meta.mission}
          </span>
          <span
            class="px-1.5 py-0.5 rounded-xs border border-border bg-background text-[10px] tabular-mono text-muted-foreground shrink-0"
          >
            v{activeFlight.meta.schema ?? activeFlight.meta.version}
          </span>
        {/if}

        <!-- + Overlay Craft Dropdown -->
        <div bind:this={overlayWrapEl} class="relative ml-1">
          <button
            type="button"
            class="h-7 px-2.5 rounded-sm border text-[11.5px] inline-flex items-center gap-1.5 cursor-pointer transition-colors {overlayMenuOpen || activeOverlayCount > 0
              ? 'bg-secondary border-zinc-500 text-foreground'
              : 'bg-background border-border text-muted-foreground hover:text-foreground hover:bg-secondary'}"
            onclick={() => {
              overlayMenuOpen = !overlayMenuOpen;
              displayMenuOpen = false;
            }}
          >
            <Layers class="w-3.5 h-3.5" />
            <span>
              + Overlay Craft{activeOverlayCount > 0 ? ` (${activeOverlayCount})` : relatedFlights.length > 0 ? ` (${relatedFlights.length})` : ''}
            </span>
            <ChevronDown class="w-3 h-3 opacity-70" />
          </button>

          {#if overlayMenuOpen}
            <div
              class="absolute left-0 top-full mt-1 z-40 w-[300px] rounded-sm border border-border bg-popover shadow-2xl p-2 space-y-2 text-xs"
            >
              <div class="flex items-center justify-between px-1">
                <span class="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Sibling Craft (UT Synced)
                </span>
                {#if overlays.length > 0}
                  <button
                    type="button"
                    class="text-[10.5px] text-muted-foreground hover:text-foreground cursor-pointer"
                    onclick={() => (overlays = [])}
                  >
                    Clear all
                  </button>
                {/if}
              </div>

              {#if relatedFlights.length === 0}
                <div class="px-2 py-1.5 text-[11px] text-muted-foreground">
                  No sibling craft sharing mission group or UT window.
                </div>
              {:else}
                <div class="space-y-1 max-h-40 overflow-y-auto">
                  {#each relatedFlights as rel (rel.id)}
                    {@const activeOv = overlays.find((o) => o.id === rel.id)}
                    <button
                      type="button"
                      class="w-full px-2 py-1.5 rounded-xs border text-left flex items-center justify-between gap-2 cursor-pointer transition-colors {activeOv?.visible
                        ? 'bg-secondary border-zinc-500 text-foreground'
                        : 'bg-background/60 border-border hover:bg-secondary text-foreground'}"
                      disabled={loadingOverlayId === rel.id}
                      onclick={() => void toggleOverlayCraft(rel.id)}
                    >
                      <div class="min-w-0">
                        <div class="flex items-center gap-1.5">
                          <span
                            class="w-2 h-2 rounded-full shrink-0"
                            style="background: {activeOv?.color ?? '#52525b'};"
                          ></span>
                          <span class="truncate font-medium text-[11.5px]">{rel.vessel}</span>
                        </div>
                        <div class="text-[10px] tabular-mono text-muted-foreground truncate">
                          {rel.mission} · {rel.body} · {rel.match_reason}
                        </div>
                      </div>
                      <span class="text-[10px] tabular-mono text-zinc-400 shrink-0">
                        {loadingOverlayId === rel.id ? '...' : activeOv?.visible ? 'ON' : '+ Add'}
                      </span>
                    </button>
                  {/each}
                </div>
              {/if}

              {#if nonRelatedOtherFlights.length > 0}
                <div class="pt-1.5 border-t border-border">
                  <div class="px-1 mb-1 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
                    Other Recordings
                  </div>
                  <div class="space-y-1 max-h-32 overflow-y-auto">
                    {#each nonRelatedOtherFlights.slice(0, 8) as fl (fl.id)}
                      {@const activeOv = overlays.find((o) => o.id === fl.id)}
                      <button
                        type="button"
                        class="w-full px-2 py-1 rounded-xs border text-left flex items-center justify-between gap-2 cursor-pointer transition-colors {activeOv?.visible
                          ? 'bg-secondary border-zinc-500 text-foreground'
                          : 'border-transparent hover:bg-secondary/70 text-muted-foreground hover:text-foreground'}"
                        onclick={() => void toggleOverlayCraft(fl.id)}
                      >
                        <span class="truncate text-[11px]">{fl.mission} ({fl.vessel})</span>
                        <span class="text-[10px] tabular-mono shrink-0">
                          {activeOv?.visible ? 'ON' : '+'}
                        </span>
                      </button>
                    {/each}
                  </div>
                </div>
              {/if}
            </div>
          {/if}
        </div>

        {#if overlays.length > 0}
          <div class="hidden xl:flex items-center gap-1">
            {#each overlays as ov (ov.id)}
              <span
                class="inline-flex items-center gap-1 h-6 px-1.5 rounded-xs border border-border bg-background text-[10.5px] tabular-mono {ov.visible
                  ? 'text-foreground'
                  : 'text-muted-foreground opacity-60'}"
              >
                <span class="w-1.5 h-1.5 rounded-full" style="background: {ov.color};"></span>
                <span>{ov.vessel}</span>
                <button
                  type="button"
                  class="text-zinc-500 hover:text-foreground cursor-pointer"
                  aria-label="Remove overlay {ov.vessel}"
                  onclick={() => removeOverlay(ov.id)}
                >
                  <X class="w-2.5 h-2.5" />
                </button>
              </span>
            {/each}
          </div>
        {/if}
      </div>

      <!-- Right Controls: Display Popover + Auto-Cut -->
      <div class="flex items-center gap-1.5 shrink-0">
        <!-- Display Popover -->
        <div bind:this={displayWrapEl} class="relative">
          <button
            type="button"
            class="h-7 px-2.5 rounded-sm border text-[11.5px] inline-flex items-center gap-1.5 cursor-pointer transition-colors {displayMenuOpen
              ? 'bg-secondary border-zinc-500 text-foreground'
              : 'bg-background border-border text-muted-foreground hover:text-foreground hover:bg-secondary'}"
            onclick={() => {
              displayMenuOpen = !displayMenuOpen;
              overlayMenuOpen = false;
            }}
          >
            <SlidersHorizontal class="w-3.5 h-3.5" />
            <span>Display</span>
            <ChevronDown class="w-3 h-3 opacity-70" />
          </button>

          {#if displayMenuOpen}
            <div
              class="absolute right-0 top-full mt-1 z-40 w-[284px] rounded-sm border border-border bg-popover shadow-2xl p-3 space-y-2.5 text-xs"
            >
              <!-- PLANET RENDERING -->
              <div class="space-y-2">
                <div class="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Planet Rendering
                </div>

                <div class="grid grid-cols-2 p-0.5 rounded-xs bg-secondary border border-border">
                  <button
                    type="button"
                    class="h-6 rounded-xs text-[11px] cursor-pointer transition-colors {display.planetRender === 'solid'
                      ? 'bg-primary text-primary-foreground font-medium'
                      : 'text-muted-foreground hover:text-foreground'}"
                    onclick={() => updateDisplay('planetRender', 'solid')}
                  >
                    Solid
                  </button>
                  <button
                    type="button"
                    class="h-6 rounded-xs text-[11px] cursor-pointer transition-colors {display.planetRender === 'xray'
                      ? 'bg-primary text-primary-foreground font-medium'
                      : 'text-muted-foreground hover:text-foreground'}"
                    onclick={() => updateDisplay('planetRender', 'xray')}
                  >
                    X-Ray Wireframe
                  </button>
                </div>

                <div class="flex items-center justify-between gap-2">
                  <span class="text-[11px] text-muted-foreground">Terrain</span>
                  <div class="inline-flex p-0.5 rounded-xs bg-secondary border border-border">
                    <button
                      type="button"
                      class="h-5 px-2 rounded-xs text-[10.5px] cursor-pointer {display.terrainMode === 'smooth'
                        ? 'bg-background text-foreground font-medium'
                        : 'text-muted-foreground hover:text-foreground'}"
                      onclick={() => updateDisplay('terrainMode', 'smooth')}
                    >
                      Smooth
                    </button>
                    <button
                      type="button"
                      class="h-5 px-2 rounded-xs text-[10.5px] cursor-pointer {display.terrainMode === 'scansat'
                        ? 'bg-background text-foreground font-medium'
                        : 'text-muted-foreground hover:text-foreground'}"
                      onclick={() => updateDisplay('terrainMode', 'scansat')}
                    >
                      SCANsat
                    </button>
                  </div>
                </div>

                <div class="flex items-center justify-between gap-2">
                  <span class="text-[11px] text-muted-foreground">Relief</span>
                  <div class="inline-flex p-0.5 rounded-xs bg-secondary border border-border">
                    {#each ([1, 2] as const) as rScale}
                      <button
                        type="button"
                        class="h-5 px-2.5 rounded-xs text-[10.5px] tabular-mono cursor-pointer {display.reliefScale === rScale
                          ? 'bg-background text-foreground font-medium'
                          : 'text-muted-foreground hover:text-foreground'}"
                        onclick={() => updateDisplay('reliefScale', rScale)}
                      >
                        {rScale}×
                      </button>
                    {/each}
                  </div>
                </div>

                <div class="space-y-1.5 pt-0.5">
                  <label class="flex items-center gap-2 text-[11.5px] text-foreground cursor-pointer">
                    <input
                      type="checkbox"
                      checked={display.showAtmosphere}
                      onchange={(e) =>
                        updateDisplay('showAtmosphere', (e.currentTarget as HTMLInputElement).checked)}
                      class="accent-zinc-200 cursor-pointer"
                    />
                    <span>Atmosphere Shell</span>
                  </label>
                  <label class="flex items-center gap-2 text-[11.5px] text-foreground cursor-pointer">
                    <input
                      type="checkbox"
                      checked={display.showTerminator}
                      onchange={(e) =>
                        updateDisplay('showTerminator', (e.currentTarget as HTMLInputElement).checked)}
                      class="accent-zinc-200 cursor-pointer"
                    />
                    <span>Day/Night Terminator</span>
                  </label>
                  <label class="flex items-center gap-2 text-[11.5px] text-foreground cursor-pointer">
                    <input
                      type="checkbox"
                      checked={display.showEquatorialGrid}
                      onchange={(e) =>
                        updateDisplay(
                          'showEquatorialGrid',
                          (e.currentTarget as HTMLInputElement).checked,
                        )}
                      class="accent-zinc-200 cursor-pointer"
                    />
                    <span>Equatorial Grid</span>
                  </label>
                </div>

                <div class="flex items-center justify-between gap-2 pt-0.5">
                  <span class="text-[11px] text-muted-foreground">Transfer Scale</span>
                  <div class="inline-flex p-0.5 rounded-xs bg-secondary border border-border">
                    <button
                      type="button"
                      class="h-5 px-2 rounded-xs text-[10.5px] tabular-mono cursor-pointer {display.transferScale === '1:1'
                        ? 'bg-background text-foreground font-medium'
                        : 'text-muted-foreground hover:text-foreground'}"
                      onclick={() => updateDisplay('transferScale', '1:1')}
                    >
                      1:1
                    </button>
                    <button
                      type="button"
                      class="h-5 px-2 rounded-xs text-[10.5px] cursor-pointer {display.transferScale === 'symbolic'
                        ? 'bg-background text-foreground font-medium'
                        : 'text-muted-foreground hover:text-foreground'}"
                      onclick={() => updateDisplay('transferScale', 'symbolic')}
                    >
                      Symbolic
                    </button>
                  </div>
                </div>
              </div>

              <!-- TRAJECTORY & OVERLAYS -->
              <div class="pt-2.5 border-t border-border space-y-1.5">
                <div class="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground mb-1">
                  Trajectory &amp; Overlays
                </div>

                <label class="flex items-center gap-2 text-[11.5px] text-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={display.showBurnSegments}
                    onchange={(e) =>
                      updateDisplay('showBurnSegments', (e.currentTarget as HTMLInputElement).checked)}
                    class="accent-zinc-200 cursor-pointer"
                  />
                  <span>Burn Segments (accent)</span>
                </label>
                <label class="flex items-center gap-2 text-[11.5px] text-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={display.showApPePins}
                    onchange={(e) =>
                      updateDisplay('showApPePins', (e.currentTarget as HTMLInputElement).checked)}
                    class="accent-zinc-200 cursor-pointer"
                  />
                  <span>Ap / Pe &amp; SOI Pins</span>
                </label>
                <label class="flex items-center gap-2 text-[11.5px] text-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={display.showEventMarkers}
                    onchange={(e) =>
                      updateDisplay('showEventMarkers', (e.currentTarget as HTMLInputElement).checked)}
                    class="accent-zinc-200 cursor-pointer"
                  />
                  <span>Event Markers</span>
                </label>
                <label class="flex items-center gap-2 text-[11.5px] text-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={display.showTargetOrbit}
                    onchange={(e) =>
                      updateDisplay('showTargetOrbit', (e.currentTarget as HTMLInputElement).checked)}
                    class="accent-zinc-200 cursor-pointer"
                  />
                  <span>Target Vessel Orbit + Dot</span>
                </label>
                <label class="flex items-center gap-2 text-[11.5px] text-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={display.showVectors}
                    onchange={(e) =>
                      updateDisplay('showVectors', (e.currentTarget as HTMLInputElement).checked)}
                    class="accent-zinc-200 cursor-pointer"
                  />
                  <span>Velocity / Burn Vectors</span>
                </label>
                <label class="flex items-center gap-2 text-[11.5px] text-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={display.multiCraftUtSync}
                    onchange={(e) =>
                      updateDisplay('multiCraftUtSync', (e.currentTarget as HTMLInputElement).checked)}
                    class="accent-zinc-200 cursor-pointer"
                  />
                  <span>Multi-Craft UT Sync</span>
                </label>
              </div>
            </div>
          {/if}
        </div>

        <!-- Auto-Cut Toggle -->
        <button
          type="button"
          class="h-7 px-2.5 rounded-sm border text-[11.5px] inline-flex items-center gap-1.5 cursor-pointer transition-colors {autoCut
            ? 'bg-primary text-primary-foreground border-primary font-medium'
            : 'bg-background border-border text-muted-foreground hover:text-foreground hover:bg-secondary'}"
          title="Automatically switch 3D view mode as playback crosses phase boundaries"
          onclick={() => (autoCut = !autoCut)}
        >
          <Eye class="w-3.5 h-3.5" />
          <span>Auto-Cut</span>
        </button>
      </div>
    </div>

    <!-- Phase Pills + 4 View Mode Buttons Strip -->
    <div
      class="shrink-0 border-b border-border bg-background/95 px-3 py-1.5 flex items-center justify-between gap-3 flex-wrap"
    >
      <!-- Phase Pills -->
      <div class="flex items-center gap-1 flex-wrap min-w-0" role="group" aria-label="Mission phases">
        <span class="text-[10px] font-semibold uppercase tracking-wider text-zinc-500 mr-1">
          Phases
        </span>
        <button
          type="button"
          class="h-6 px-2 rounded-xs border text-[11px] tabular-mono cursor-pointer transition-colors {activePhaseId === null
            ? 'bg-primary text-primary-foreground border-primary font-medium'
            : 'bg-card border-border text-muted-foreground hover:text-foreground hover:bg-secondary'}"
          onclick={() => selectPhase(null)}
        >
          ALL
        </button>
        {#each phases as ph (ph.id)}
          {@const selected = activePhaseId === ph.id}
          {@const isPlayhead = activePhaseId === null && playheadPhase?.id === ph.id}
          <button
            type="button"
            class="h-6 px-2 rounded-xs border text-[11px] tabular-mono cursor-pointer transition-colors {selected
              ? 'bg-primary text-primary-foreground border-primary font-medium'
              : isPlayhead
                ? 'bg-secondary border-zinc-500 text-foreground'
                : 'bg-card border-border text-muted-foreground hover:text-foreground hover:bg-secondary'}"
            title="{ph.label} · {ph.body} ({ph.view_mode})"
            onclick={() => selectPhase(ph)}
          >
            {ph.label}
          </button>
        {/each}
      </div>

      <!-- 4 View Mode Buttons (hotkeys 1-4) -->
      <div
        class="inline-flex items-center p-0.5 rounded-sm bg-secondary border border-border shrink-0"
        role="group"
        aria-label="3D view mode"
      >
        <button
          type="button"
          class="h-6 px-2.5 rounded-xs text-[11px] cursor-pointer transition-colors {viewMode === 'tactical'
            ? 'bg-primary text-primary-foreground font-medium'
            : 'text-muted-foreground hover:text-foreground'}"
          title="Tactical Surface ENU view (1)"
          onclick={() => selectViewMode('tactical')}
        >
          <span class="tabular-mono opacity-60 mr-1">1</span>Tactical Surface
        </button>
        <button
          type="button"
          class="h-6 px-2.5 rounded-xs text-[11px] cursor-pointer transition-colors {viewMode === 'orbital'
            ? 'bg-primary text-primary-foreground font-medium'
            : 'text-muted-foreground hover:text-foreground'}"
          title="Single-Body 3D Orbital & SCANsat Terrain view (2)"
          onclick={() => selectViewMode('orbital')}
        >
          <span class="tabular-mono opacity-60 mr-1">2</span>Orbital: {focusBody}
        </button>
        <button
          type="button"
          class="h-6 px-2.5 rounded-xs text-[11px] cursor-pointer transition-colors {viewMode === 'transfer'
            ? 'bg-primary text-primary-foreground font-medium'
            : 'text-muted-foreground hover:text-foreground'}"
          title="System Transfer view (3)"
          onclick={() => selectViewMode('transfer')}
        >
          <span class="tabular-mono opacity-60 mr-1">3</span>System Transfer
        </button>
        <button
          type="button"
          class="h-6 px-2.5 rounded-xs text-[11px] cursor-pointer transition-colors {viewMode === 'landing'
            ? 'bg-primary text-primary-foreground font-medium'
            : 'text-muted-foreground hover:text-foreground'}"
          title="Airless Landing & SCANsat Terrain Patch view (4)"
          onclick={() => selectViewMode('landing')}
        >
          <span class="tabular-mono opacity-60 mr-1">4</span>Airless Landing
        </button>
      </div>
    </div>

    {#if errorMsg}
      <div
        class="shrink-0 px-4 py-1.5 border-b border-[color:var(--status-danger-border)] bg-[color:var(--status-danger-bg)] text-red-300 text-xs flex items-center justify-between gap-3"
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

    <!-- 4-Mode 3D Viewport (~58%) -->
    <section class="flex-[58_1_0] min-h-[220px] flex flex-col min-w-0 overflow-hidden">
      {#if viewMode === 'tactical'}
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
      {:else}
        <OrbitalReplayViewport
          flight={activeFlight}
          {viewMode}
          {focusBody}
          {activePhase}
          currentTime={flightTime}
          {display}
          {overlays}
          {bodiesCatalog}
          {scannedBodies}
          {sidebarCollapsed}
          loading={loadingFlight}
          {resetCamTrigger}
          onSelectBody={(b) => (focusBody = b)}
          onToggleOverlay={(id) => void toggleOverlayCraft(id)}
          onSeek={handleSeek}
          onExpandSidebar={() => (sidebarCollapsed = false)}
        />
      {/if}
    </section>

    <!-- Transport Bar (46px) -->
    <section
      class="h-[46px] shrink-0 border-y border-border bg-card px-3.5 flex items-center gap-3"
      aria-label="Playback transport"
    >
      <div class="flex items-center gap-1 shrink-0">
        <button
          type="button"
          class="w-7 h-7 rounded-sm border border-transparent hover:border-border hover:bg-secondary text-muted-foreground hover:text-foreground inline-flex items-center justify-center cursor-pointer transition-colors disabled:opacity-40"
          title="Reset to window start"
          aria-label="Reset to window start"
          disabled={!activeFlight}
          onclick={() => handleSeek(viewTStart)}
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
          class="w-8 h-8 rounded-sm bg-primary text-primary-foreground hover:bg-zinc-200 inline-flex items-center justify-center cursor-pointer transition-colors disabled:opacity-40"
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

      <!-- Speed Selector: 1x / 4x / 10x / 100x / Phase -->
      <div
        class="inline-flex items-center p-0.5 rounded-sm bg-secondary border border-border shrink-0"
        role="group"
        aria-label="Playback speed"
      >
        {#each SPEED_CHOICES as spd (String(spd))}
          <button
            type="button"
            class="h-6 px-2 rounded-xs tabular-mono text-[11px] cursor-pointer transition-colors {playbackSpeed === spd
              ? 'bg-background text-foreground border border-border font-medium'
              : 'text-muted-foreground hover:text-foreground border border-transparent'}"
            title={spd === 'phase'
              ? 'Phase-compressed playback (accelerates long warp coasts, smooth burns/landings)'
              : `${spd}× real-time`}
            onclick={() => (playbackSpeed = spd)}
          >
            {spd === 'phase' ? 'Phase' : `${spd}×`}
          </button>
        {/each}
      </div>

      <!-- Scrubber zoomed to active Phase window -->
      <div class="flex-1 min-w-[120px] h-8 relative flex items-center">
        <div class="absolute inset-x-0 h-1 rounded-full bg-accent overflow-hidden pointer-events-none">
          <div class="h-full bg-primary" style="width: {progressPct.toFixed(2)}%;"></div>
        </div>

        <div class="absolute inset-x-0 top-0 bottom-0 pointer-events-none z-10">
          {#each windowEvents as ev, idx (`tick-${ev.t}-${idx}`)}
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
          min={viewTStart}
          max={Math.max(viewTStart + 0.1, viewTEnd)}
          step={Math.max(0.1, Math.min(1, viewDurationS / 1000))}
          value={flightTime}
          disabled={!activeFlight || samples.length < 2}
          oninput={handleScrubInput}
          class="transport-scrubber w-full h-8 relative z-20 cursor-pointer disabled:cursor-not-allowed"
          aria-label="Flight timeline scrubber"
        />
      </div>

      <!-- Tabular MET & KSP UT Readout -->
      <div class="tabular-mono text-[11.5px] text-foreground whitespace-nowrap shrink-0 flex items-center gap-2.5">
        <span>
          {formatMissionTime(flightTime, false)}
          <span class="text-muted-foreground">
            / {formatMissionTime(viewTEnd, false).replace(/^T\+/, '')}
          </span>
        </span>
        {#if liveSample && liveSample.ut > 0}
          <span class="hidden lg:inline text-zinc-700">|</span>
          <span class="hidden lg:inline text-muted-foreground text-[11px]">
            UT {formatUTCompact(liveSample.ut)}
          </span>
        {/if}
      </div>
    </section>

    <!-- Synchronized Phase-Adaptive 2x2 uPlot Telemetry Charts (~42%) -->
    <div class="flex-[42_1_0] min-h-[180px] flex flex-col min-w-0 overflow-hidden">
      {#if activeFlight && samples.length > 1}
        <FlightUPlotCharts
          flight={activeFlight}
          currentTime={flightTime}
          {viewMode}
          {phaseWindow}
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
    width: 12px;
    height: 12px;
    border-radius: 50%;
    background: #fafafa;
    border: 2px solid #09090b;
    box-shadow: 0 0 0 1px #fafafa;
    cursor: pointer;
  }

  input[type='range'].transport-scrubber::-moz-range-thumb {
    width: 12px;
    height: 12px;
    border-radius: 50%;
    background: #fafafa;
    border: 2px solid #09090b;
    box-shadow: 0 0 0 1px #fafafa;
    cursor: pointer;
  }
</style>
