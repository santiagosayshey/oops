<script lang="ts">
  import {
    Activity,
    Clock,
    Flag,
    Navigation,
    Plane,
    RefreshCw,
    Rocket,
    Search,
    X,
  } from 'lucide-svelte';
  import {
    formatAltCompact,
    formatDuration,
    formatMissionTime,
    formatTimestampShort,
    phaseColor,
  } from '../lib/flight';
  import type { FlightDocument, FlightKind, FlightSummary } from '../lib/types';

  interface Props {
    flights: FlightSummary[];
    activeFlightId: string | null;
    activeFlight: FlightDocument | null;
    currentTime: number;
    showBiomeEvents: boolean;
    reloading: boolean;
    onSelectFlight: (id: string) => void;
    onReload: () => void;
    onSeek: (t: number) => void;
    onToggleBiomeEvents: () => void;
  }

  let {
    flights,
    activeFlightId,
    activeFlight,
    currentTime,
    showBiomeEvents,
    reloading,
    onSelectFlight,
    onReload,
    onSeek,
    onToggleBiomeEvents,
  }: Props = $props();

  type Tab = 'flights' | 'events';
  let activeTab = $state<Tab>('flights');
  let kindFilter = $state<'ALL' | FlightKind>('ALL');
  let query = $state('');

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
  const events = $derived(
    showBiomeEvents ? allEvents : allEvents.filter((ev) => ev.category !== 'biome'),
  );
</script>

<aside
  class="w-72 shrink-0 h-full bg-base-200 border-r border-base-content/10 flex flex-col min-h-0"
>
  <!-- Tab Strip -->
  <div class="px-2 pt-2 pb-1.5 border-b border-base-content/10 flex items-center gap-1">
    <div class="join flex-1">
      <button
        type="button"
        class="btn btn-xs join-item flex-1 font-medium {activeTab === 'flights'
          ? 'btn-primary'
          : 'btn-ghost text-base-content/70'}"
        onclick={() => (activeTab = 'flights')}
      >
        <Activity class="w-3.5 h-3.5" />
        <span>Flights</span>
        <span class="opacity-70 font-mono text-[10px]">{flights.length}</span>
      </button>
      <button
        type="button"
        class="btn btn-xs join-item flex-1 font-medium {activeTab === 'events'
          ? 'btn-primary'
          : 'btn-ghost text-base-content/70'}"
        onclick={() => (activeTab = 'events')}
      >
        <Flag class="w-3.5 h-3.5" />
        <span>Events</span>
        <span class="opacity-70 font-mono text-[10px]">{events.length}</span>
      </button>
    </div>
    <button
      type="button"
      class="btn btn-ghost btn-xs btn-square text-base-content/70 hover:text-primary shrink-0"
      title="Refresh recorded flights (R)"
      onclick={onReload}
      disabled={reloading}
    >
      <RefreshCw class="w-3.5 h-3.5 {reloading ? 'animate-spin' : ''}" />
    </button>
  </div>

  {#if activeTab === 'flights'}
    <!-- Filter & Search -->
    <div class="p-2 border-b border-base-content/10 space-y-2">
      <div class="join w-full">
        {#each (['ALL', 'aircraft', 'rocket'] as const) as f}
          <button
            type="button"
            class="btn btn-xs join-item flex-1 font-mono uppercase {kindFilter === f
              ? f === 'rocket'
                ? 'btn-accent'
                : 'btn-secondary'
              : 'btn-ghost text-base-content/65'}"
            onclick={() => (kindFilter = f)}
          >
            {f === 'ALL' ? 'All' : f}
          </button>
        {/each}
      </div>

      <label class="input input-xs input-bordered w-full flex items-center gap-1.5 bg-base-300/80">
        <Search class="w-3.5 h-3.5 text-base-content/45 shrink-0" />
        <input
          type="text"
          bind:value={query}
          placeholder="Filter mission or vessel..."
          class="grow bg-transparent outline-none text-xs"
        />
        {#if query}
          <button
            type="button"
            class="text-base-content/45 hover:text-base-content cursor-pointer"
            onclick={() => (query = '')}
            aria-label="Clear filter"
          >
            <X class="w-3 h-3" />
          </button>
        {/if}
      </label>
    </div>

    <!-- Flight List -->
    <div class="flex-1 overflow-y-auto p-2 space-y-1.5">
      {#if flights.length === 0}
        <div
          class="p-4 rounded-lg bg-base-100/55 border border-base-content/10 text-center space-y-2.5"
        >
          <div class="flex justify-center text-primary/70">
            <Activity class="w-7 h-7" />
          </div>
          <div class="text-xs font-semibold text-base-content">No Recorded Flights Yet</div>
          <p class="text-[11px] text-base-content/60 leading-relaxed">
            Flights record automatically at 1 Hz into
            <code class="font-mono text-[10px] text-secondary">logs/flights/</code>
            on the next aircraft or orbital launch mission.
          </p>
          <button
            type="button"
            class="btn btn-xs btn-primary btn-outline gap-1.5"
            onclick={onReload}
            disabled={reloading}
          >
            <RefreshCw class="w-3 h-3 {reloading ? 'animate-spin' : ''}" />
            <span>Check Again</span>
          </button>
        </div>
      {:else if filteredFlights.length === 0}
        <div class="p-4 text-center text-xs text-base-content/50">
          No flights match "{query}".
        </div>
      {:else}
        {#each filteredFlights as fl (fl.id)}
          {@const isActive = fl.id === activeFlightId}
          <button
            type="button"
            class="w-full text-left p-2.5 rounded-lg border transition-colors cursor-pointer {isActive
              ? 'bg-primary/14 border-primary/55 text-base-content'
              : 'bg-base-100/60 border-base-content/8 hover:border-base-content/20 hover:bg-base-100'}"
            onclick={() => onSelectFlight(fl.id)}
          >
            <div class="flex items-center justify-between gap-1.5">
              <div class="flex items-center gap-1.5 min-w-0">
                {#if fl.kind === 'rocket'}
                  <Rocket class="w-3.5 h-3.5 text-accent shrink-0" />
                {:else}
                  <Plane class="w-3.5 h-3.5 text-secondary shrink-0" />
                {/if}
                <span class="font-semibold text-xs truncate">{fl.mission}</span>
              </div>
              <span
                class="badge badge-xs font-mono uppercase shrink-0 {fl.kind === 'rocket'
                  ? 'badge-accent badge-outline'
                  : 'badge-secondary badge-outline'}"
              >
                {fl.kind}
              </span>
            </div>

            <div class="mt-0.5 flex items-center justify-between gap-2 text-[11px] text-base-content/60">
              <span class="truncate">{fl.vessel}</span>
              <span class="font-mono text-[10px] shrink-0 text-base-content/45">{fl.body}</span>
            </div>

            <div
              class="mt-1.5 grid grid-cols-3 gap-1 text-[10px] font-mono text-base-content/70 bg-base-300/60 rounded px-1.5 py-1"
            >
              <div class="flex items-center gap-1 truncate" title="Duration">
                <Clock class="w-2.5 h-2.5 opacity-60 shrink-0" />
                <span>{formatDuration(fl.duration_s)}</span>
              </div>
              <div class="truncate text-center" title="Max Altitude">
                ↑ {formatAltCompact(fl.max_alt_m)}
              </div>
              <div class="flex items-center justify-end gap-0.5 truncate" title="Distance">
                <Navigation class="w-2.5 h-2.5 opacity-60 shrink-0" />
                <span>{fl.distance_km.toFixed(1)}k</span>
              </div>
            </div>

            <div class="mt-1.5 flex items-center justify-between gap-2 text-[10px] font-mono text-base-content/45">
              <span>{formatTimestampShort(fl.started_at, fl.mtime)}</span>
              <span>{fl.sample_count} pts · {fl.event_count} ev</span>
            </div>

            {#if fl.phases.length > 0}
              <div class="mt-1.5 flex flex-wrap gap-1">
                {#each fl.phases.slice(0, 4) as ph (ph)}
                  <span
                    class="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-base-300/75 text-[9px] font-mono text-base-content/75"
                  >
                    <span
                      class="w-1.5 h-1.5 rounded-full shrink-0"
                      style="background:{phaseColor(ph)};"
                    ></span>
                    {ph}
                  </span>
                {/each}
                {#if fl.phases.length > 4}
                  <span class="text-[9px] font-mono text-base-content/45 px-1">
                    +{fl.phases.length - 4}
                  </span>
                {/if}
              </div>
            {/if}
          </button>
        {/each}
      {/if}
    </div>
  {:else}
    <!-- Events Tab -->
    <div class="flex-1 overflow-y-auto p-2 space-y-1">
      {#if !activeFlight}
        <div class="p-4 text-center text-xs text-base-content/50">
          Select a flight to inspect events.
        </div>
      {:else if events.length === 0 && biomeEventCount === 0}
        <div class="p-4 text-center text-xs text-base-content/50">
          No discrete events recorded for this flight.
        </div>
      {:else}
        <div class="px-1 pb-1.5 flex items-center justify-between gap-2 text-[10px] font-mono text-base-content/50">
          <span>{events.length} shown · click to jump</span>
          {#if biomeEventCount > 0}
            <button
              type="button"
              class="btn btn-xs h-5 min-h-0 px-1.5 font-mono text-[10px] {showBiomeEvents
                ? 'btn-accent'
                : 'btn-ghost border border-base-content/15 text-base-content/65'}"
              onclick={onToggleBiomeEvents}
              title="Show / hide biome transition debug pins"
            >
              Biomes (debug) {biomeEventCount}
            </button>
          {/if}
        </div>
        {#each events as ev, idx (`${ev.t}-${ev.label}-${idx}`)}
          {@const passed = currentTime >= ev.t}
          {@const isNear = Math.abs(currentTime - ev.t) < 2.0}
          {@const isBiome = ev.category === 'biome'}
          <button
            type="button"
            class="w-full text-left px-2.5 py-2 rounded-md border transition-colors cursor-pointer {isNear
              ? 'bg-warning/15 border-warning/55 text-base-content'
              : isBiome
                ? 'bg-base-100/35 border-base-content/6 hover:border-accent/40 text-base-content/70'
                : passed
                  ? 'bg-base-100/70 border-base-content/10 hover:border-primary/40 text-base-content'
                  : 'bg-base-100/45 border-transparent hover:border-base-content/15 text-base-content/80'}"
            onclick={() => onSeek(ev.t)}
          >
            <div class="flex items-center justify-between gap-2">
              <span class="text-xs font-medium truncate">{ev.label}</span>
              <span class="font-mono text-[10px] text-primary shrink-0">
                {formatMissionTime(ev.t, false)}
              </span>
            </div>
            <div class="mt-0.5 flex items-center justify-between gap-2 text-[10px] font-mono text-base-content/50">
              <span class="inline-flex items-center gap-1 truncate">
                <span
                  class="w-1.5 h-1.5 rounded-full shrink-0"
                  style="background:{phaseColor(ev.phase)};"
                ></span>
                {ev.phase || 'flight'}
              </span>
              <span>{formatAltCompact(ev.alt)}</span>
            </div>
          </button>
        {/each}
      {/if}
    </div>
  {/if}
</aside>
