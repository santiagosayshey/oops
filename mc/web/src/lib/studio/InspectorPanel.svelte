<script lang="ts">
  import { AlertOctagon, AlertTriangle, Info } from 'lucide-svelte';
  import WindTunnelPanel from './WindTunnelPanel.svelte';
  import { formatFunds } from './theme';
  import type {
    ActiveDocument,
    AeroBodiesResponse,
    AeroResult,
    LiveStickInput,
    StudioWarning,
    ViewportStats,
    WindTunnelState,
  } from './types';

  export type InspectorTab = 'metrics' | 'aero';

  interface Props {
    doc: ActiveDocument | null;
    activeTab: InspectorTab;
    activeWarningKey: string | null;
    viewportStats: ViewportStats | null;
    aeroBodies: AeroBodiesResponse | null;
    windTunnel: WindTunnelState;
    aeroResult: AeroResult | null;
    liveStick: LiveStickInput;
    onTabChange: (tab: InspectorTab) => void;
    onWarningClick: (warning: StudioWarning, key: string) => void;
    onUpdateWindTunnel: (patch: Partial<WindTunnelState>) => void;
  }

  let {
    doc,
    activeTab,
    activeWarningKey,
    viewportStats,
    aeroBodies,
    windTunnel,
    aeroResult,
    liveStick,
    onTabChange,
    onWarningClick,
    onUpdateWindTunnel,
  }: Props = $props();

  const INSPECTOR_TABS: ReadonlyArray<{ id: InspectorTab; label: string }> = [
    { id: 'metrics', label: 'Metrics' },
    { id: 'aero', label: 'Wind Tunnel' },
  ];

  const visibleWarnings = $derived.by((): StudioWarning[] => {
    if (!doc) return [];
    if (doc.metrics.static_margin_m != null) return doc.warnings;
    return doc.warnings.filter(
      (w) =>
        !/static[_-]?margin|col[_-]?ahead/i.test(w.code) &&
        !/static margin/i.test(w.message),
    );
  });

  function formatMetricLabel(key: string): string {
    return key
      .replace(/_(m|ms|km|deg)$/i, '')
      .replace(/_/g, ' ')
      .replace(/\b\w/g, (ch) => ch.toUpperCase());
  }

  function formatMetricValue(key: string, val: number): string {
    if (key.endsWith('_deg')) return `${val.toFixed(1)}°`;
    if (key.endsWith('_km')) return `${val.toLocaleString()} km`;
    if (key.endsWith('_ms')) return `${val} m/s`;
    if (key.endsWith('_m')) return `${val.toFixed(2)} m`;
    return String(val);
  }
</script>

<aside
  class="w-[360px] shrink-0 h-full bg-card border-l border-border flex flex-col min-h-0"
  aria-label="Vehicle Inspector"
>
  {#if !doc}
    <div class="flex-1 flex items-center justify-center p-6 text-center text-xs text-muted-foreground">
      Select a design draft or saved craft to inspect metrics and aerodynamics.
    </div>
  {:else}
    <!-- Monochrome Tab Bar (46px) -->
    <div class="h-[46px] shrink-0 px-4 border-b border-border flex items-center gap-1">
      {#each INSPECTOR_TABS as tab (tab.id)}
        {@const isActive = activeTab === tab.id}
        <button
          type="button"
          class="relative h-full px-3 text-[13px] font-medium transition-colors cursor-pointer inline-flex items-center gap-1.5 {isActive
            ? 'text-foreground'
            : 'text-muted-foreground hover:text-foreground'}"
          onclick={() => onTabChange(tab.id)}
        >
          <span>{tab.label}</span>
          {#if tab.id === 'aero' && windTunnel.enabled}
            <span class="w-1.5 h-1.5 rounded-full bg-[var(--status-go)]"></span>
          {/if}
          {#if isActive}
            <span class="absolute left-2 right-2 bottom-0 h-[2px] bg-primary rounded-t-xs"></span>
          {/if}
        </button>
      {/each}
    </div>

    <!-- Inspector Body -->
    <div class="flex-1 min-h-0 overflow-y-auto p-5">
      <!-- METRICS TAB -->
      {#if activeTab === 'metrics'}
        <div class="space-y-5">
          <!-- Vehicle Identity Summary -->
          <div class="flex items-start justify-between gap-3">
            <div class="min-w-0">
              <div class="flex items-center gap-2">
                <span
                  class="px-1.5 py-0.5 rounded-sm border border-border bg-secondary text-[10px] tabular-mono uppercase text-muted-foreground shrink-0"
                >
                  {doc.mode}
                </span>
                <h2 class="text-sm font-semibold text-foreground truncate">{doc.name}</h2>
              </div>
              {#if doc.kind === 'draft' && doc.subtitle}
                <p class="mt-1 text-xs text-muted-foreground truncate">{doc.subtitle}</p>
              {:else if doc.kind === 'craft'}
                <p class="mt-1 text-xs tabular-mono text-muted-foreground truncate">
                  {doc.filename}{doc.ksp_version ? ` · KSP ${doc.ksp_version}` : ''}
                </p>
              {/if}
            </div>
            <div class="text-right shrink-0 tabular-mono text-[11px] text-muted-foreground">
              <div class="text-foreground">{doc.metrics.part_count} parts</div>
              <div>√{formatFunds(doc.metrics.total_cost)}</div>
            </div>
          </div>

          <!-- 2x3 KPI Grid -->
          <div>
            <div class="flex items-center justify-between mb-2.5">
              <h3 class="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                Mass &amp; Performance
              </h3>
              <span class="text-[11px] tabular-mono text-zinc-500">
                {doc.kind === 'draft' ? 'DRAFT' : 'SAVED CRAFT'}
              </span>
            </div>
            <div class="grid grid-cols-2 gap-2.5">
              <div class="p-3 rounded-md border border-border bg-background flex flex-col gap-0.5">
                <span class="text-[11px] text-muted-foreground">Wet Mass</span>
                <span class="tabular-mono text-[15px] font-semibold text-foreground">
                  {doc.metrics.wet_mass_t.toFixed(2)} t
                </span>
                <span class="tabular-mono text-[10.5px] text-zinc-500">
                  Dry {doc.metrics.dry_mass_t.toFixed(2)} t
                </span>
              </div>

              <div class="p-3 rounded-md border border-border bg-background flex flex-col gap-0.5">
                <span class="text-[11px] text-muted-foreground">Sea-Level TWR</span>
                <span
                  class="tabular-mono text-[15px] font-semibold {doc.mode === 'vab' &&
                  doc.metrics.twr_sl > 0 &&
                  doc.metrics.twr_sl < 1.15
                    ? 'text-red-300'
                    : 'text-foreground'}"
                >
                  {doc.metrics.twr_sl.toFixed(2)}
                </span>
                <span class="tabular-mono text-[10.5px] text-zinc-500">
                  Dry {doc.metrics.twr_dry.toFixed(2)}
                </span>
              </div>

              {#if doc.kind === 'craft' && (doc.metrics.total_dv_vac ?? 0) > 0}
                <div class="p-3 rounded-md border border-border bg-background flex flex-col gap-0.5">
                  <span class="text-[11px] text-muted-foreground">Total Δv (Vac)</span>
                  <span class="tabular-mono text-[15px] font-semibold text-foreground">
                    {Math.round(doc.metrics.total_dv_vac ?? 0).toLocaleString()} m/s
                  </span>
                  <span class="tabular-mono text-[10.5px] text-zinc-500">
                    {doc.stages.length} stage{doc.stages.length === 1 ? '' : 's'}
                  </span>
                </div>
              {:else}
                <div class="p-3 rounded-md border border-border bg-background flex flex-col gap-0.5">
                  <span class="text-[11px] text-muted-foreground">Thrust</span>
                  <span class="tabular-mono text-[15px] font-semibold text-foreground">
                    {doc.metrics.thrust_kn.toFixed(0)} kN
                  </span>
                  <span class="tabular-mono text-[10.5px] text-zinc-500">
                    Fuel {doc.metrics.fuel_mass_t.toFixed(2)} t
                  </span>
                </div>
              {/if}

              <div class="p-3 rounded-md border border-border bg-background flex flex-col gap-0.5">
                <span class="text-[11px] text-muted-foreground">Static Margin</span>
                {#if doc.metrics.static_margin_m != null}
                  <span
                    class="tabular-mono text-[15px] font-semibold {doc.metrics.static_margin_m > 0
                      ? 'text-green-300'
                      : 'text-red-300'}"
                  >
                    {doc.metrics.static_margin_m >= 0 ? '+' : ''}{doc.metrics.static_margin_m.toFixed(2)} m
                  </span>
                {:else}
                  <span class="tabular-mono text-[15px] font-semibold text-muted-foreground">
                    N/A
                  </span>
                {/if}
                <span class="tabular-mono text-[10.5px] text-zinc-500">
                  CoM shift {doc.metrics.com_shift_cm.toFixed(1)} cm
                </span>
              </div>
            </div>
          </div>

          <!-- Audit / Warnings -->
          {#if visibleWarnings.length > 0}
            <div class="space-y-2">
              <h3 class="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                Engineering Audit ({visibleWarnings.length})
              </h3>
              <div class="space-y-1.5">
                {#each visibleWarnings as w, idx (`${w.code}:${idx}`)}
                  {@const warnKey = `${w.code}:${idx}`}
                  {@const isActive = activeWarningKey === warnKey}
                  {@const hasTargets = w.part_uids.length > 0}
                  <button
                    type="button"
                    class="w-full text-left px-3 py-2 rounded-md border text-xs leading-snug flex items-start gap-2 transition-colors {hasTargets
                      ? 'cursor-pointer'
                      : 'cursor-default'} {w.severity === 'critical'
                      ? isActive
                        ? 'bg-[color:var(--status-danger-bg)] border-red-400 text-foreground'
                        : 'bg-[color:var(--status-danger-bg)] border-[color:var(--status-danger-border)] text-foreground hover:border-red-400/70'
                      : w.severity === 'warning'
                        ? isActive
                          ? 'bg-[color:var(--status-warn-bg)] border-amber-300 text-foreground'
                          : 'bg-[color:var(--status-warn-bg)] border-[color:var(--status-warn-border)] text-foreground hover:border-amber-300/70'
                        : isActive
                          ? 'bg-secondary border-zinc-400 text-foreground'
                          : 'bg-background border-border text-muted-foreground hover:border-zinc-600'}"
                    onclick={() => onWarningClick(w, warnKey)}
                  >
                    {#if w.severity === 'critical'}
                      <AlertOctagon class="w-3.5 h-3.5 text-red-400 shrink-0 mt-0.5" />
                    {:else if w.severity === 'warning'}
                      <AlertTriangle class="w-3.5 h-3.5 text-amber-300 shrink-0 mt-0.5" />
                    {:else}
                      <Info class="w-3.5 h-3.5 text-muted-foreground shrink-0 mt-0.5" />
                    {/if}
                    <div class="min-w-0 flex-1">
                      <div>{w.message}</div>
                      {#if hasTargets}
                        <div class="mt-0.5 text-[10.5px] tabular-mono text-muted-foreground">
                          {isActive
                            ? `Highlighting ${w.part_uids.length} part(s) · click to clear`
                            : `Highlight ${w.part_uids.length} part(s) in 3D`}
                        </div>
                      {/if}
                    </div>
                  </button>
                {/each}
              </div>
            </div>
          {/if}

          <!-- KER Stage Breakdown (Crafts) -->
          {#if doc.kind === 'craft' && doc.stages.length > 0}
            <div class="space-y-2">
              <div class="flex items-center justify-between">
                <h3 class="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Stage Breakdown
                </h3>
                <span class="text-[11px] tabular-mono text-foreground font-medium">
                  {Math.round(doc.metrics.total_dv_vac ?? 0).toLocaleString()} m/s Vac
                </span>
              </div>
              <div class="rounded-md border border-border bg-background overflow-hidden">
                <table class="w-full border-collapse text-xs">
                  <thead>
                    <tr class="border-b border-border bg-secondary/50 text-[10.5px] text-muted-foreground">
                      <th class="text-left font-medium px-2.5 py-2">Stage</th>
                      <th class="text-left font-medium px-2 py-2">SL / Vac</th>
                      <th class="text-right font-medium px-2 py-2">Δv Vac</th>
                      <th class="text-right font-medium px-2.5 py-2">Burn</th>
                    </tr>
                  </thead>
                  <tbody>
                    {#each doc.stages as st (st.stage)}
                      <tr class="border-b border-border/60 last:border-b-0">
                        <td class="px-2.5 py-2 tabular-mono font-semibold text-foreground align-top">
                          S{st.stage}
                        </td>
                        <td class="px-2 py-2 align-top">
                          <div class="tabular-mono text-foreground">
                            {st.twr_sl.toFixed(2)}
                            <span class="text-zinc-600">/</span>
                            <span class="text-muted-foreground">{st.twr_vac.toFixed(2)}</span>
                          </div>
                          {#if st.engines}
                            <div
                              class="text-[10.5px] text-muted-foreground truncate max-w-[130px]"
                              title={st.engines}
                            >
                              {st.engines}
                            </div>
                          {/if}
                        </td>
                        <td class="px-2 py-2 text-right tabular-mono font-medium text-foreground align-top">
                          {Math.round(st.dv_vac).toLocaleString()}
                        </td>
                        <td class="px-2.5 py-2 text-right tabular-mono text-muted-foreground align-top">
                          {st.burn_s.toFixed(0)}s
                        </td>
                      </tr>
                    {/each}
                  </tbody>
                </table>
              </div>
            </div>
          {/if}

          <!-- Draft Dimensions & Aero -->
          {#if doc.kind === 'draft'}
            {#if Object.keys(doc.dimensions).length > 0}
              <div class="space-y-2">
                <h3 class="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Dimensions &amp; Geometry
                </h3>
                <div class="grid grid-cols-2 gap-2">
                  {#each Object.entries(doc.dimensions) as [k, v]}
                    <div class="px-2.5 py-2 rounded-md border border-border bg-background">
                      <span class="block text-[10.5px] text-muted-foreground">
                        {formatMetricLabel(k)}
                      </span>
                      <span class="tabular-mono text-xs font-medium text-foreground">
                        {formatMetricValue(k, v)}
                      </span>
                    </div>
                  {/each}
                </div>
              </div>
            {/if}

            {#if Object.keys(doc.aerodynamics).length > 0}
              <div class="space-y-2">
                <h3 class="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Aerodynamics &amp; Targets
                </h3>
                <div class="grid grid-cols-2 gap-2">
                  {#each Object.entries(doc.aerodynamics) as [k, v]}
                    <div class="px-2.5 py-2 rounded-md border border-border bg-background">
                      <span class="block text-[10.5px] text-muted-foreground">
                        {formatMetricLabel(k)}
                      </span>
                      <span class="tabular-mono text-xs font-medium text-foreground">
                        {formatMetricValue(k, v)}
                      </span>
                    </div>
                  {/each}
                </div>
              </div>
            {/if}
          {/if}

          <!-- Propellants & Systems Summary -->
          <div class="space-y-2">
            <h3 class="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              Propellants &amp; Systems
            </h3>
            <div class="grid grid-cols-2 gap-2">
              <div class="px-2.5 py-2 rounded-md border border-border bg-background">
                <span class="block text-[10.5px] text-muted-foreground">Liquid Fuel</span>
                <span class="tabular-mono text-xs font-medium text-foreground">
                  {doc.metrics.lf_units.toLocaleString()} u
                </span>
              </div>
              <div class="px-2.5 py-2 rounded-md border border-border bg-background">
                <span class="block text-[10.5px] text-muted-foreground">Oxidizer</span>
                <span class="tabular-mono text-xs font-medium text-foreground">
                  {doc.metrics.ox_units.toLocaleString()} u
                </span>
              </div>
              {#if doc.metrics.mp_units != null}
                <div class="px-2.5 py-2 rounded-md border border-border bg-background">
                  <span class="block text-[10.5px] text-muted-foreground">MonoProp</span>
                  <span class="tabular-mono text-xs font-medium text-foreground">
                    {doc.metrics.mp_units.toLocaleString()} u
                  </span>
                </div>
              {/if}
              {#if doc.metrics.ec_units != null}
                <div class="px-2.5 py-2 rounded-md border border-border bg-background">
                  <span class="block text-[10.5px] text-muted-foreground">ElectricCharge</span>
                  <span class="tabular-mono text-xs font-medium text-foreground">
                    {doc.metrics.ec_units.toLocaleString()}
                  </span>
                </div>
              {/if}
              {#if doc.metrics.crew_capacity != null}
                <div class="px-2.5 py-2 rounded-md border border-border bg-background">
                  <span class="block text-[10.5px] text-muted-foreground">Crew Cap</span>
                  <span class="tabular-mono text-xs font-medium text-foreground">
                    {doc.metrics.crew_capacity}
                  </span>
                </div>
              {/if}
              {#if doc.metrics.torque_knm != null}
                <div class="px-2.5 py-2 rounded-md border border-border bg-background">
                  <span class="block text-[10.5px] text-muted-foreground">RW Torque</span>
                  <span class="tabular-mono text-xs font-medium text-foreground">
                    {doc.metrics.torque_knm.toFixed(1)} kNm
                  </span>
                </div>
              {/if}
            </div>
            {#if viewportStats}
              <div class="pt-1 flex items-center justify-between text-[11px] tabular-mono text-zinc-500">
                <span>{viewportStats.loadedMeshes} unique meshes</span>
                <span>{viewportStats.triangles.toLocaleString()} tris</span>
              </div>
            {/if}
          </div>
        </div>

      <!-- WIND TUNNEL TAB -->
      {:else if activeTab === 'aero'}
        <WindTunnelPanel
          aeroModel={doc.aero_model}
          bodies={aeroBodies}
          {windTunnel}
          {aeroResult}
          {liveStick}
          onUpdateState={onUpdateWindTunnel}
        />
      {/if}
    </div>
  {/if}
</aside>
