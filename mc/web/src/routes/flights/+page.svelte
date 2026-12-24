<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import {
    Activity,
    AlertCircle,
    BarChart3,
    ChevronDown,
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
    filterEventsForLabels,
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

  const DISPLAY_STORAGE_KEY = 'oops.flights.display.v2';
  const CHARTS_STORAGE_KEY = 'oops.flights.chartsOpen.v1';
  const SIDEBAR_STORAGE_KEY = 'oops.flights.sidebarCollapsed.v1';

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
  let chartsOpen = $state(true);
  let kindFilter = $state<'ALL' | 'aircraft' | 'rocket'>('ALL');
  let query = $state('');

  // Phase & view state (Auto-Cut is default via 'auto' overrides)
  let activePhaseId = $state<string | null>(null); // null = [All]
  let viewOverride = $state<FlightViewMode | 'auto'>('auto');
  let bodyOverride = $state<string | 'auto'>('auto');
  let resetCamTrigger = $state(0);

  let display = $state<FlightDisplayOptions>({ ...DEFAULT_DISPLAY_OPTIONS });
  let displayMenuOpen = $state(false);
  let overlayMenuOpen = $state(false);
  let pickerMenuOpen = $state(false);
  let displayWrapEl = $state<HTMLDivElement | undefined>();
  let overlayWrapEl = $state<HTMLDivElement | undefined>();
  let pickerWrapEl = $state<HTMLDivElement | undefined>();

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

  // Current phase at playhead (drives seamless Auto-Cut across Ascent -> Orbit -> Reentry)
  const playheadPhase = $derived.by((): FlightPhase | null => {
    if (phases.length === 0) return null;
    for (const p of phases) {
      if (flightTime >= p.t_start - 0.5 && flightTime <= p.t_end + 0.5) return p;
    }
    if (flightTime < phases[0].t_start) return phases[0];
    return phases[phases.length - 1];
  });

  // Effective 3D view mode and focus body (reactive Auto-Cut unless manually overridden in Display ▾)
  const effectiveViewMode = $derived<FlightViewMode>(
    viewOverride !== 'auto'
      ? viewOverride
      : (activePhase?.view_mode ?? playheadPhase?.view_mode ?? 'tactical'),
  );

  const effectiveFocusBody = $derived<string>(
    bodyOverride !== 'auto'
      ? bodyOverride
      : (activePhase?.body ?? playheadPhase?.body ?? activeFlight?.meta.body ?? 'Kerbin'),
  );

  // Scope tactical ENU viewport to the active tactical phase so multi-orbit flights never wrap ±180°
  const effectiveTacticalPhase = $derived<FlightPhase | null>(
    activePhase ??
      (phases.length > 1 && playheadPhase?.view_mode === 'tactical' ? playheadPhase : null),
  );

  const previewBodyChoices = $derived.by((): string[] => {
    const set = new Set<string>(['Kerbin', 'Mun', 'Minmus']);
    for (const b of activeFlight?.bodies ?? []) {
      if (b !== 'Sun') set.add(b);
    }
    for (const b of scannedBodies) {
      if (b !== 'Sun') set.add(b);
    }
    return Array.from(set);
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
  const timelineTickEvents = $derived.by((): FlightEvent[] => {
    const inWin = visibleEvents.filter((ev) => ev.t >= viewTStart - 0.5 && ev.t <= viewTEnd + 0.5);
    if (display.labelMode === 'all') return inWin;
    return filterEventsForLabels(inWin, 'milestones', false);
  });

  const currentEventIndex = $derived.by((): number => {
    let idx = -1;
    for (let i = 0; i < visibleEvents.length; i++) {
      if (visibleEvents[i].t <= flightTime + 0.5) idx = i;
    }
    return idx;
  });

  const activeOverlayCount = $derived(overlays.filter((o) => o.visible).length);
  const showOverlayControl = $derived(relatedFlights.length > 0 || overlays.length > 0);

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

  function persistLayout(): void {
    try {
      window.localStorage.setItem(CHARTS_STORAGE_KEY, chartsOpen ? '1' : '0');
      window.localStorage.setItem(SIDEBAR_STORAGE_KEY, sidebarCollapsed ? '1' : '0');
    } catch {
      // ignore storage quota errors
    }
  }

  function loadPersistedState(): void {
    try {
      const raw = window.localStorage.getItem(DISPLAY_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as Partial<FlightDisplayOptions>;
        display = { ...DEFAULT_DISPLAY_OPTIONS, ...parsed };
      }
      const ch = window.localStorage.getItem(CHARTS_STORAGE_KEY);
      if (ch === '0' || ch === '1') chartsOpen = ch === '1';
      const sb = window.localStorage.getItem(SIDEBAR_STORAGE_KEY);
      if (sb === '0' || sb === '1') sidebarCollapsed = sb === '1';
    } catch {
      // ignore corrupted storage
    }
  }

  function updateDisplay<K extends keyof FlightDisplayOptions>(
    key: K,
    val: FlightDisplayOptions[K],
  ): void {
    display = { ...display, [key]: val };
    if (key === 'labelMode') {
      display = { ...display, showEventMarkers: val !== 'off' };
    }
    persistDisplay();
  }

  function toggleChartsSidebar(): void {
    chartsOpen = !chartsOpen;
    persistLayout();
  }

  function setSidebarCollapsed(next: boolean): void {
    sidebarCollapsed = next;
    persistLayout();
  }

  function selectPhase(phase: FlightPhase | null): void {
    viewOverride = 'auto';
    bodyOverride = 'auto';
    if (!phase) {
      activePhaseId = null;
      return;
    }
    activePhaseId = phase.id;
    flightTime = phase.t_start;
  }

  function setViewOverrideMode(mode: FlightViewMode | 'auto'): void {
    viewOverride = mode;
    if (mode === 'landing' && bodyOverride === 'auto') {
      const bInfo = bodiesCatalog[effectiveFocusBody];
      const hasAirlessInFlight = (activeFlight?.bodies ?? []).find(
        (b) => (bodiesCatalog[b]?.atmo_m ?? 1) === 0,
      );
      if (bInfo && bInfo.atmo_m > 0) {
        if (hasAirlessInFlight) {
          bodyOverride = hasAirlessInFlight;
        } else if (scannedBodies.includes('Minmus')) {
          bodyOverride = 'Minmus';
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
    pickerMenuOpen = false;

    try {
      const loaded = await fetchFlight(id, controller.signal);
      if (controller.signal.aborted) return;
      activeFlight = loaded;
      activePhaseId = null;
      viewOverride = 'auto';
      bodyOverride = 'auto';
      flightTime = loaded.samples.length > 0 ? loaded.samples[0].t : 0;

      window.history.replaceState(null, '', `/flights?flight=${encodeURIComponent(loaded.id)}`);
      document.title = `${loaded.meta.mission} · Flight Replay · OOPS Mission Control`;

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

    if (e.key === '0') {
      e.preventDefault();
      setViewOverrideMode('auto');
      return;
    }
    if (e.key === '1') {
      e.preventDefault();
      setViewOverrideMode('tactical');
      return;
    }
    if (e.key === '2') {
      e.preventDefault();
      setViewOverrideMode('orbital');
      return;
    }
    if (e.key === '3') {
      e.preventDefault();
      setViewOverrideMode('transfer');
      return;
    }
    if (e.key === '4') {
      e.preventDefault();
      setViewOverrideMode('landing');
      return;
    }

    const low = e.key.toLowerCase();
    if (low === 'b') {
      e.preventDefault();
      setSidebarCollapsed(!sidebarCollapsed);
      return;
    }
    if (low === 'c') {
      e.preventDefault();
      toggleChartsSidebar();
      return;
    }
    if (low === 'r') {
      e.preventDefault();
      resetCamTrigger += 1;
      return;
    }
    if (e.key === 'Escape') {
      displayMenuOpen = false;
      overlayMenuOpen = false;
      pickerMenuOpen = false;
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
    if (pickerMenuOpen && pickerWrapEl && target && !pickerWrapEl.contains(target)) {
      pickerMenuOpen = false;
    }
  }

  onMount(() => {
    loadPersistedState();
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
</script>

<div class="flex flex-1 min-h-0 h-full overflow-hidden bg-background">
  <!-- Collapsible Left Sidebar (Flights | Events, 248px) -->
  <aside
    class="shrink-0 h-full bg-card border-border flex flex-col min-h-0 overflow-hidden transition-[width] duration-150 {sidebarCollapsed
      ? 'w-0 border-r-0'
      : 'w-[248px] border-r'}"
    aria-label="Flights and Events"
  >
    <div class="w-[248px] h-full flex flex-col min-h-0">
      <!-- Sidebar Header -->
      <div class="px-2.5 py-2 border-b border-border flex items-center gap-1.5 shrink-0">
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
          onclick={() => setSidebarCollapsed(true)}
        >
          <PanelLeftClose class="w-4 h-4" />
        </button>
      </div>

      {#if sidebarTab === 'flights'}
        <div class="px-2.5 py-2 border-b border-border space-y-2 shrink-0">
          <div class="grid grid-cols-3 p-0.5 rounded-sm bg-secondary border border-border">
            {#each (['ALL', 'aircraft', 'rocket'] as const) as f}
              <button
                type="button"
                class="h-6 rounded-xs text-[10.5px] tabular-mono uppercase cursor-pointer transition-colors {kindFilter === f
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
              placeholder="Filter flights..."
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
              <p class="text-[11px] text-muted-foreground leading-relaxed">
                Flights record automatically into
                <code class="tabular-mono text-[10.5px] text-foreground">missions/&lt;slug&gt;/logs/</code>.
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
                class="w-full text-left px-2.5 py-1.5 rounded-sm border transition-colors cursor-pointer space-y-0.5 {isActive
                  ? 'bg-secondary border-zinc-500 text-foreground'
                  : 'bg-background/40 border-border/70 hover:bg-secondary/60 hover:border-zinc-700 text-foreground'}"
                onclick={() => void loadFlight(fl.id)}
              >
                <div class="flex items-start justify-between gap-1.5">
                  <div class="flex items-center gap-1.5 min-w-0">
                    {#if fl.kind === 'aircraft'}
                      <Plane class="w-3.5 h-3.5 text-muted-foreground shrink-0" />
                    {:else}
                      <Rocket class="w-3.5 h-3.5 text-muted-foreground shrink-0" />
                    {/if}
                    <span class="text-xs font-medium truncate">{fl.mission}</span>
                  </div>
                  <span
                    class="px-1 py-px rounded-xs border border-border bg-card text-[9px] tabular-mono uppercase text-muted-foreground shrink-0"
                  >
                    {fl.bodies && fl.bodies.length > 1 ? `${fl.bodies.length}b` : fl.body}
                  </span>
                </div>

                <div class="flex items-center justify-between gap-2 text-[10.5px] text-muted-foreground">
                  <span class="truncate">{fl.vessel}</span>
                  <span class="tabular-mono shrink-0">{formatDuration(fl.duration_s)}</span>
                </div>

                <div class="flex items-center justify-between gap-2 text-[10px] tabular-mono text-zinc-500">
                  <span>↑ {formatAltCompact(fl.max_alt_m)}</span>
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
                class="w-full text-left px-2 py-1.5 rounded-sm border transition-colors cursor-pointer grid grid-cols-[8px_48px_1fr] items-baseline gap-1.5 {isCurrent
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
                  class="tabular-mono text-[10px] {isCurrent
                    ? 'text-foreground font-medium'
                    : 'text-muted-foreground'}"
                >
                  {formatMissionTime(ev.t, false)}
                </span>
                <span class="min-w-0">
                  <span class="block text-[11.5px] font-medium truncate">{ev.label}</span>
                  <span class="block text-[10px] tabular-mono text-muted-foreground truncate">
                    {ev.body || activeFlight.meta.body} · {formatAltCompact(ev.alt)}
                  </span>
                </span>
              </button>
            {/each}
          {/if}
        </div>
      {/if}

      <div
        class="px-2.5 py-1.5 border-t border-border flex items-center justify-between text-[10.5px] text-muted-foreground shrink-0"
      >
        <span class="tabular-mono">
          {sidebarTab === 'flights'
            ? `${flights.length} recording${flights.length === 1 ? '' : 's'}`
            : `${visibleEvents.length} event${visibleEvents.length === 1 ? '' : 's'}`}
        </span>
        <span class="inline-flex items-center gap-1">
          <kbd class="px-1 py-px rounded-xs border border-border bg-background text-[9.5px] tabular-mono text-foreground">
            C
          </kbd>
          <span>charts</span>
        </span>
      </div>
    </div>
  </aside>

  <!-- Main Workspace -->
  <main class="flex-1 min-w-0 min-h-0 flex flex-col bg-background overflow-hidden">
    <!-- Slim Single-Row Top Bar: Flight Picker + Relevant Phase Pills + Overlay Craft (if related) + Charts + Display -->
    <header
      class="h-10 shrink-0 border-b border-border bg-card px-3 flex items-center justify-between gap-2"
    >
      <div class="flex items-center gap-2 min-w-0">
        <!-- Compact Flight Picker Dropdown -->
        <div bind:this={pickerWrapEl} class="relative shrink-0">
          <button
            type="button"
            class="h-7 px-2.5 rounded-sm border text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer transition-colors max-w-[230px] {pickerMenuOpen
              ? 'bg-secondary border-zinc-500 text-foreground'
              : 'bg-background border-border text-foreground hover:bg-secondary'}"
            onclick={() => {
              pickerMenuOpen = !pickerMenuOpen;
              displayMenuOpen = false;
              overlayMenuOpen = false;
            }}
          >
            {#if activeFlight?.meta.kind === 'aircraft'}
              <Plane class="w-3.5 h-3.5 text-muted-foreground shrink-0" />
            {:else}
              <Rocket class="w-3.5 h-3.5 text-muted-foreground shrink-0" />
            {/if}
            <span class="truncate">
              {activeFlight ? activeFlight.meta.mission : 'Select Flight'}
            </span>
            <ChevronDown class="w-3 h-3 opacity-70 shrink-0" />
          </button>

          {#if pickerMenuOpen}
            <div
              class="absolute left-0 top-full mt-1 z-40 w-[290px] rounded-sm border border-border bg-popover shadow-2xl p-1.5 space-y-1 max-h-72 overflow-y-auto"
            >
              {#each flights as fl (fl.id)}
                {@const isSel = fl.id === activeFlightId}
                <button
                  type="button"
                  class="w-full px-2 py-1.5 rounded-xs text-left flex items-center justify-between gap-2 cursor-pointer transition-colors {isSel
                    ? 'bg-secondary text-foreground font-medium'
                    : 'hover:bg-secondary/60 text-foreground/90'}"
                  onclick={() => void loadFlight(fl.id)}
                >
                  <div class="min-w-0">
                    <div class="text-xs truncate">{fl.mission}</div>
                    <div class="text-[10px] tabular-mono text-muted-foreground truncate">
                      {fl.vessel} · {formatDuration(fl.duration_s)}
                    </div>
                  </div>
                  <span class="text-[9.5px] tabular-mono uppercase text-zinc-500 shrink-0">
                    {fl.body}
                  </span>
                </button>
              {/each}
            </div>
          {/if}
        </div>

        <!-- Relevant Phase Pills (only show All + pills when flight has > 1 phase) -->
        {#if phases.length > 1}
          <div class="h-4 w-px bg-border shrink-0"></div>
          <div class="flex items-center gap-1 min-w-0 overflow-x-auto" role="group" aria-label="Mission phases">
            <button
              type="button"
              class="h-6 px-2 rounded-xs border text-[11px] tabular-mono cursor-pointer transition-colors shrink-0 {activePhaseId === null
                ? 'bg-primary text-primary-foreground border-primary font-medium'
                : 'bg-background border-border text-muted-foreground hover:text-foreground hover:bg-secondary'}"
              title="Full mission timeline with automatic phase view transitions"
              onclick={() => selectPhase(null)}
            >
              All
            </button>
            {#each phases as ph (ph.id)}
              {@const selected = activePhaseId === ph.id}
              {@const isPlayhead = activePhaseId === null && playheadPhase?.id === ph.id}
              <button
                type="button"
                class="h-6 px-2 rounded-xs border text-[11px] tabular-mono cursor-pointer transition-colors shrink-0 {selected
                  ? 'bg-primary text-primary-foreground border-primary font-medium'
                  : isPlayhead
                    ? 'bg-secondary border-zinc-500 text-foreground'
                    : 'bg-background border-border text-muted-foreground hover:text-foreground hover:bg-secondary'}"
                title="{ph.label} · {ph.body} ({ph.view_mode})"
                onclick={() => selectPhase(ph)}
              >
                {ph.label}
              </button>
            {/each}
          </div>
        {:else if phases.length === 1}
          <span
            class="px-2 py-0.5 rounded-xs border border-border bg-background text-[10.5px] tabular-mono text-muted-foreground shrink-0"
          >
            {phases[0].short_label}
          </span>
        {/if}

        <!-- + Overlay Craft (ONLY shown when related sibling craft or active overlays exist) -->
        {#if showOverlayControl}
          <div bind:this={overlayWrapEl} class="relative shrink-0">
            <button
              type="button"
              class="h-7 px-2 rounded-sm border text-[11px] inline-flex items-center gap-1 cursor-pointer transition-colors {overlayMenuOpen || activeOverlayCount > 0
                ? 'bg-secondary border-zinc-500 text-foreground'
                : 'bg-background border-border text-muted-foreground hover:text-foreground hover:bg-secondary'}"
              onclick={() => {
                overlayMenuOpen = !overlayMenuOpen;
                displayMenuOpen = false;
                pickerMenuOpen = false;
              }}
            >
              <Layers class="w-3.5 h-3.5" />
              <span>
                Overlay{activeOverlayCount > 0 ? ` (${activeOverlayCount})` : ` (${relatedFlights.length})`}
              </span>
              <ChevronDown class="w-3 h-3 opacity-70" />
            </button>

            {#if overlayMenuOpen}
              <div
                class="absolute left-0 top-full mt-1 z-40 w-[280px] rounded-sm border border-border bg-popover shadow-2xl p-2 space-y-2 text-xs"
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
                      Clear
                    </button>
                  {/if}
                </div>
                <div class="space-y-1 max-h-44 overflow-y-auto">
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
                          {rel.mission} · {rel.body}
                        </div>
                      </div>
                      <span class="text-[10px] tabular-mono text-zinc-400 shrink-0">
                        {loadingOverlayId === rel.id ? '...' : activeOv?.visible ? 'ON' : '+ Add'}
                      </span>
                    </button>
                  {/each}
                </div>
              </div>
            {/if}
          </div>
        {/if}
      </div>

      <!-- Right Controls: Optional Override Chip + Charts Toggle + Display Popover -->
      <div class="flex items-center gap-1.5 shrink-0">
        {#if viewOverride !== 'auto' || bodyOverride !== 'auto'}
          <button
            type="button"
            class="h-7 px-2 rounded-sm border border-zinc-600 bg-secondary text-[10.5px] tabular-mono text-foreground inline-flex items-center gap-1 cursor-pointer hover:border-zinc-400 transition-colors"
            title="Click to return to Auto-Cut view"
            onclick={() => {
              viewOverride = 'auto';
              bodyOverride = 'auto';
            }}
          >
            <span class="uppercase">
              {viewOverride !== 'auto' ? viewOverride : effectiveFocusBody}
            </span>
            <X class="w-3 h-3 text-muted-foreground" />
          </button>
        {/if}

        <!-- Charts Right Sidebar Toggle -->
        <button
          type="button"
          class="h-7 px-2.5 rounded-sm border text-[11.5px] inline-flex items-center gap-1.5 cursor-pointer transition-colors {chartsOpen
            ? 'bg-primary text-primary-foreground border-primary font-medium'
            : 'bg-background border-border text-muted-foreground hover:text-foreground hover:bg-secondary'}"
          title="Toggle Telemetry Charts sidebar (C)"
          onclick={toggleChartsSidebar}
        >
          <BarChart3 class="w-3.5 h-3.5" />
          <span>Charts</span>
        </button>

        <!-- Display Popover (Labels, Reveal, View Override, Body Preview, Planet & Trajectory options) -->
        <div bind:this={displayWrapEl} class="relative">
          <button
            type="button"
            class="h-7 px-2.5 rounded-sm border text-[11.5px] inline-flex items-center gap-1.5 cursor-pointer transition-colors {displayMenuOpen
              ? 'bg-secondary border-zinc-500 text-foreground'
              : 'bg-background border-border text-muted-foreground hover:text-foreground hover:bg-secondary'}"
            onclick={() => {
              displayMenuOpen = !displayMenuOpen;
              overlayMenuOpen = false;
              pickerMenuOpen = false;
            }}
          >
            <SlidersHorizontal class="w-3.5 h-3.5" />
            <span>Display</span>
            <ChevronDown class="w-3 h-3 opacity-70" />
          </button>

          {#if displayMenuOpen}
            <div
              class="absolute right-0 top-full mt-1 z-40 w-[292px] max-h-[82vh] overflow-y-auto rounded-sm border border-border bg-popover shadow-2xl p-3 space-y-3 text-xs"
            >
              <!-- LABELS & PATH REVEAL -->
              <div class="space-y-2">
                <div class="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Labels &amp; Timeline
                </div>

                <div class="flex items-center justify-between gap-2">
                  <span class="text-[11px] text-muted-foreground">Labels</span>
                  <div class="inline-flex p-0.5 rounded-xs bg-secondary border border-border">
                    {#each (['off', 'milestones', 'all'] as const) as lm}
                      <button
                        type="button"
                        class="h-5 px-2 rounded-xs text-[10.5px] capitalize cursor-pointer {display.labelMode === lm
                          ? 'bg-primary text-primary-foreground font-medium'
                          : 'text-muted-foreground hover:text-foreground'}"
                        onclick={() => updateDisplay('labelMode', lm)}
                      >
                        {lm}
                      </button>
                    {/each}
                  </div>
                </div>

                <div class="flex items-center justify-between gap-2">
                  <span class="text-[11px] text-muted-foreground">Path Reveal</span>
                  <div class="inline-flex p-0.5 rounded-xs bg-secondary border border-border">
                    {#each (['progressive', 'full'] as const) as rm}
                      <button
                        type="button"
                        class="h-5 px-2 rounded-xs text-[10.5px] capitalize cursor-pointer {display.revealMode === rm
                          ? 'bg-primary text-primary-foreground font-medium'
                          : 'text-muted-foreground hover:text-foreground'}"
                        onclick={() => updateDisplay('revealMode', rm)}
                      >
                        {rm}
                      </button>
                    {/each}
                  </div>
                </div>
              </div>

              <!-- VIEW & BODY OVERRIDE -->
              <div class="pt-2.5 border-t border-border space-y-2">
                <div class="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                  View Override
                </div>

                <div class="grid grid-cols-5 p-0.5 rounded-xs bg-secondary border border-border gap-0.5">
                  {#each (['auto', 'tactical', 'orbital', 'transfer', 'landing'] as const) as vm}
                    <button
                      type="button"
                      class="h-5 rounded-xs text-[10px] capitalize cursor-pointer transition-colors {viewOverride === vm
                        ? 'bg-primary text-primary-foreground font-medium'
                        : 'text-muted-foreground hover:text-foreground'}"
                      onclick={() => setViewOverrideMode(vm)}
                    >
                      {vm === 'tactical' ? 'Surf' : vm === 'orbital' ? 'Orbit' : vm === 'transfer' ? 'Xfer' : vm === 'landing' ? 'Land' : 'Auto'}
                    </button>
                  {/each}
                </div>

                <div class="space-y-1">
                  <span class="text-[11px] text-muted-foreground">Body Preview</span>
                  <div class="flex flex-wrap gap-1">
                    <button
                      type="button"
                      class="h-5 px-2 rounded-xs border text-[10px] tabular-mono cursor-pointer {bodyOverride === 'auto'
                        ? 'bg-primary text-primary-foreground border-primary font-medium'
                        : 'bg-background border-border text-muted-foreground hover:text-foreground'}"
                      onclick={() => (bodyOverride = 'auto')}
                    >
                      Auto
                    </button>
                    {#each previewBodyChoices as b (b)}
                      <button
                        type="button"
                        class="h-5 px-2 rounded-xs border text-[10px] tabular-mono cursor-pointer {bodyOverride === b
                          ? 'bg-primary text-primary-foreground border-primary font-medium'
                          : 'bg-background border-border text-muted-foreground hover:text-foreground'}"
                        onclick={() => {
                          bodyOverride = b;
                          if (effectiveViewMode === 'tactical') viewOverride = 'orbital';
                        }}
                      >
                        {b}
                      </button>
                    {/each}
                  </div>
                </div>
              </div>

              <!-- PLANET RENDERING -->
              <div class="pt-2.5 border-t border-border space-y-2">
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
                  <label class="flex items-center gap-2 text-[11px] text-foreground cursor-pointer">
                    <input
                      type="checkbox"
                      checked={display.showAtmosphere}
                      onchange={(e) =>
                        updateDisplay('showAtmosphere', (e.currentTarget as HTMLInputElement).checked)}
                      class="accent-zinc-200 cursor-pointer"
                    />
                    <span>Atmosphere Shell</span>
                  </label>
                  <label class="flex items-center gap-2 text-[11px] text-foreground cursor-pointer">
                    <input
                      type="checkbox"
                      checked={display.showTerminator}
                      onchange={(e) =>
                        updateDisplay('showTerminator', (e.currentTarget as HTMLInputElement).checked)}
                      class="accent-zinc-200 cursor-pointer"
                    />
                    <span>Day/Night Terminator</span>
                  </label>
                  <label class="flex items-center gap-2 text-[11px] text-foreground cursor-pointer">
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

                <label class="flex items-center gap-2 text-[11px] text-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={display.showBurnSegments}
                    onchange={(e) =>
                      updateDisplay('showBurnSegments', (e.currentTarget as HTMLInputElement).checked)}
                    class="accent-zinc-200 cursor-pointer"
                  />
                  <span>Burn Segments</span>
                </label>
                <label class="flex items-center gap-2 text-[11px] text-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={display.showApPePins}
                    onchange={(e) =>
                      updateDisplay('showApPePins', (e.currentTarget as HTMLInputElement).checked)}
                    class="accent-zinc-200 cursor-pointer"
                  />
                  <span>Ap / Pe Pins</span>
                </label>
                <label class="flex items-center gap-2 text-[11px] text-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={display.showTargetOrbit}
                    onchange={(e) =>
                      updateDisplay('showTargetOrbit', (e.currentTarget as HTMLInputElement).checked)}
                    class="accent-zinc-200 cursor-pointer"
                  />
                  <span>Target Vessel Orbit</span>
                </label>
                <label class="flex items-center gap-2 text-[11px] text-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={display.showVectors}
                    onchange={(e) =>
                      updateDisplay('showVectors', (e.currentTarget as HTMLInputElement).checked)}
                    class="accent-zinc-200 cursor-pointer"
                  />
                  <span>Velocity / Burn Vectors</span>
                </label>
                {#if showOverlayControl}
                  <label class="flex items-center gap-2 text-[11px] text-foreground cursor-pointer">
                    <input
                      type="checkbox"
                      checked={display.multiCraftUtSync}
                      onchange={(e) =>
                        updateDisplay('multiCraftUtSync', (e.currentTarget as HTMLInputElement).checked)}
                      class="accent-zinc-200 cursor-pointer"
                    />
                    <span>Multi-Craft UT Sync</span>
                  </label>
                {/if}
              </div>
            </div>
          {/if}
        </div>
      </div>
    </header>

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

    <!-- Main Body: Full-Height 3D Viewport (left) + Toggleable Stacked Charts Sidebar (right) -->
    <div class="flex-1 min-h-0 flex overflow-hidden">
      <!-- Unobstructed 3D Viewport -->
      <section class="flex-1 min-w-0 min-h-0 flex flex-col overflow-hidden">
        {#if effectiveViewMode === 'tactical'}
          <FlightReplayViewport
            flight={activeFlight}
            activePhase={effectiveTacticalPhase}
            currentTime={flightTime}
            {showBiomeEvents}
            labelMode={display.labelMode}
            revealMode={display.revealMode}
            {sidebarCollapsed}
            loading={loadingFlight}
            {resetCamTrigger}
            onSeek={handleSeek}
            onToggleBiomeEvents={() => (showBiomeEvents = !showBiomeEvents)}
            onExpandSidebar={() => setSidebarCollapsed(false)}
          />
        {:else}
          <OrbitalReplayViewport
            flight={activeFlight}
            viewMode={effectiveViewMode}
            focusBody={effectiveFocusBody}
            {activePhase}
            currentTime={flightTime}
            {display}
            {overlays}
            {bodiesCatalog}
            {sidebarCollapsed}
            showMetricsCard={!chartsOpen}
            loading={loadingFlight}
            {resetCamTrigger}
            onToggleOverlay={(id) => void toggleOverlayCraft(id)}
            onSeek={handleSeek}
            onExpandSidebar={() => setSidebarCollapsed(false)}
          />
        {/if}
      </section>

      <!-- Collapsible Right Telemetry & Stacked Charts Sidebar (316px) -->
      {#if chartsOpen}
        <aside
          class="w-[316px] shrink-0 h-full border-l border-border bg-card flex flex-col min-h-0 overflow-hidden"
          aria-label="Telemetry and Charts"
        >
          <!-- Compact 6-Metric HUD Summary Strip -->
          <div class="px-2.5 py-2 border-b border-border shrink-0 bg-card">
            <div class="flex items-center justify-between mb-1.5">
              <span class="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                Telemetry · {effectiveFocusBody}
              </span>
              <button
                type="button"
                class="text-muted-foreground hover:text-foreground cursor-pointer"
                title="Hide Charts sidebar (C)"
                aria-label="Hide Charts sidebar"
                onclick={toggleChartsSidebar}
              >
                <X class="w-3.5 h-3.5" />
              </button>
            </div>
            <div class="grid grid-cols-3 gap-x-2 gap-y-1.5 tabular-mono">
              <div>
                <div class="text-[9px] uppercase tracking-wider text-zinc-500">Phase</div>
                <div class="text-[11px] font-medium text-foreground truncate">
                  {activePhase?.short_label || playheadPhase?.short_label || liveSample?.phase || '—'}
                </div>
              </div>
              <div>
                <div class="text-[9px] uppercase tracking-wider text-zinc-500">Alt</div>
                <div class="text-[11px] font-medium text-foreground truncate">
                  {liveSample ? formatAltCompact(liveSample.alt) : '—'}
                </div>
              </div>
              <div>
                <div class="text-[9px] uppercase tracking-wider text-zinc-500">Speed</div>
                <div class="text-[11px] font-medium text-foreground truncate">
                  {liveSample
                    ? `${(effectiveViewMode === 'tactical' ? liveSample.spd : (liveSample.ospd ?? liveSample.spd)).toFixed(0)} m/s`
                    : '—'}
                </div>
              </div>
              <div>
                <div class="text-[9px] uppercase tracking-wider text-zinc-500">Ap / Pe</div>
                <div class="text-[11px] font-medium text-foreground truncate">
                  {liveSample
                    ? `${liveSample.ap_km.toFixed(0)}/${liveSample.pe_km.toFixed(0)} km`
                    : '—'}
                </div>
              </div>
              <div>
                <div class="text-[9px] uppercase tracking-wider text-zinc-500">Stage dV</div>
                <div class="text-[11px] font-medium text-foreground truncate">
                  {liveSample?.dv != null ? `${Math.round(liveSample.dv).toLocaleString()} m/s` : '—'}
                </div>
              </div>
              <div>
                <div class="text-[9px] uppercase tracking-wider text-zinc-500">Fuel</div>
                <div class="text-[11px] font-medium text-foreground truncate">
                  {#if liveSample?.fuel_pct != null}
                    {Math.round(liveSample.fuel_pct)}%
                  {:else if liveSample}
                    {Math.round(liveSample.fuel).toLocaleString()} u
                  {:else}
                    —
                  {/if}
                </div>
              </div>
            </div>
          </div>

          <!-- 4 Phase-Adaptive Stacked uPlot Charts -->
          <div class="flex-1 min-h-0 flex flex-col overflow-hidden">
            {#if activeFlight && samples.length > 1}
              <FlightUPlotCharts
                flight={activeFlight}
                currentTime={flightTime}
                viewMode={effectiveViewMode}
                {phaseWindow}
                layout="sidebar"
                onScrub={handleChartScrub}
              />
            {:else}
              <div
                class="flex-1 bg-background flex items-center justify-center text-xs text-muted-foreground px-4 text-center"
              >
                {loadingFlight
                  ? 'Loading synchronized telemetry...'
                  : 'Select a flight to view charts.'}
              </div>
            {/if}
          </div>
        </aside>
      {/if}
    </div>

    <!-- Slim Bottom Playback Timeline Bar (44px) -->
    <section
      class="h-[44px] shrink-0 border-t border-border bg-card px-3 flex items-center gap-2.5"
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
          class="w-7 h-7 rounded-sm bg-primary text-primary-foreground hover:bg-zinc-200 inline-flex items-center justify-center cursor-pointer transition-colors disabled:opacity-40"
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
            class="h-6 px-1.5 rounded-xs tabular-mono text-[10.5px] cursor-pointer transition-colors {playbackSpeed === spd
              ? 'bg-background text-foreground border border-border font-medium'
              : 'text-muted-foreground hover:text-foreground border border-transparent'}"
            title={spd === 'phase'
              ? 'Phase-compressed playback (accelerates warp coasts, smooth burns/landings)'
              : `${spd}× real-time`}
            onclick={() => (playbackSpeed = spd)}
          >
            {spd === 'phase' ? 'Phase' : `${spd}×`}
          </button>
        {/each}
      </div>

      <!-- Progressive vs Full Quick Toggle Pill -->
      <button
        type="button"
        class="h-6 px-2 rounded-xs border text-[10.5px] tabular-mono cursor-pointer transition-colors shrink-0 {display.revealMode === 'progressive'
          ? 'bg-secondary border-zinc-500 text-foreground'
          : 'bg-background border-border text-muted-foreground hover:text-foreground'}"
        title={display.revealMode === 'progressive'
          ? 'Progressive Reveal: path and labels appear as playhead reaches them (click for Full)'
          : 'Full Path: entire trajectory and labels shown at once (click for Progressive)'}
        onclick={() =>
          updateDisplay('revealMode', display.revealMode === 'progressive' ? 'full' : 'progressive')}
      >
        {display.revealMode === 'progressive' ? 'Progressive' : 'Full Path'}
      </button>

      <!-- Scrubber with Milestone Ticks -->
      <div class="flex-1 min-w-[100px] h-8 relative flex items-center">
        <div class="absolute inset-x-0 h-1 rounded-full bg-accent overflow-hidden pointer-events-none">
          <div class="h-full bg-primary" style="width: {progressPct.toFixed(2)}%;"></div>
        </div>

        <div class="absolute inset-x-0 top-0 bottom-0 pointer-events-none z-10">
          {#each timelineTickEvents as ev, idx (`tick-${ev.t}-${idx}`)}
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
      <div class="tabular-mono text-[11px] text-foreground whitespace-nowrap shrink-0 flex items-center gap-2">
        <span>
          {formatMissionTime(flightTime, false)}
          <span class="text-muted-foreground">
            / {formatMissionTime(viewTEnd, false).replace(/^T\+/, '')}
          </span>
        </span>
        {#if liveSample && liveSample.ut > 0}
          <span class="hidden xl:inline text-zinc-700">|</span>
          <span class="hidden xl:inline text-muted-foreground text-[10.5px]">
            UT {formatUTCompact(liveSample.ut)}
          </span>
        {/if}
      </div>
    </section>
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
