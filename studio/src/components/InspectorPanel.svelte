<script lang="ts">
  import {
    AlertOctagon,
    AlertTriangle,
    Check,
    CheckSquare,
    ClipboardCheck,
    Copy,
    Crosshair,
    Gauge,
    Info,
    Layers,
    Play,
    RotateCcw,
    SlidersHorizontal,
    Square,
    Wind,
    Wrench,
  } from 'lucide-svelte';
  import WindTunnelPanel from './WindTunnelPanel.svelte';
  import {
    ANIM_CATEGORY_META,
    formatFunds,
    formatMass,
    roleColor,
    roleLabel,
  } from '../lib/theme';
  import type {
    ActiveDocument,
    AeroBodiesResponse,
    AeroResult,
    AnimControlState,
    CraftResourceEntry,
    LiveStickInput,
    PartAnimationInfo,
    PartAnimationsMap,
    StudioPart,
    StudioWarning,
    ViewportStats,
    WindTunnelState,
  } from '../lib/types';

  export type InspectorTab = 'part' | 'metrics' | 'aero' | 'checklist';

  interface Props {
    doc: ActiveDocument | null;
    activeTab: InspectorTab;
    selectedUid: string | null;
    hoveredUid: string | null;
    activeWarningKey: string | null;
    viewportStats: ViewportStats | null;
    partAnimations: PartAnimationsMap;
    animState: AnimControlState;
    aeroBodies: AeroBodiesResponse | null;
    windTunnel: WindTunnelState;
    aeroResult: AeroResult | null;
    liveStick: LiveStickInput;
    onTabChange: (tab: InspectorTab) => void;
    onFocusPart: (uid: string) => void;
    onWarningClick: (warning: StudioWarning, key: string) => void;
    onTogglePartAnim: (partUid: string, animId: string, nextVal: number) => void;
    onScrubPartAnim: (partUid: string, animId: string, val: number) => void;
    onToggleWindTunnel: () => void;
    onUpdateWindTunnel: (patch: Partial<WindTunnelState>) => void;
  }

  let {
    doc,
    activeTab,
    selectedUid,
    hoveredUid,
    activeWarningKey,
    viewportStats,
    partAnimations,
    animState,
    aeroBodies,
    windTunnel,
    aeroResult,
    liveStick,
    onTabChange,
    onFocusPart,
    onWarningClick,
    onTogglePartAnim,
    onScrubPartAnim,
    onToggleWindTunnel,
    onUpdateWindTunnel,
  }: Props = $props();

  let copiedUid = $state<string | null>(null);
  let checkedIds = $state<string[]>([]);

  const hasChecklist = $derived(
    doc?.kind === 'draft' && doc.checklist.length > 0,
  );

  const inspectedPart = $derived.by((): { part: StudioPart; isHoverPreview: boolean } | null => {
    if (!doc) return null;
    if (selectedUid) {
      const found = doc.parts.find((p) => p.uid === selectedUid);
      if (found) return { part: found, isHoverPreview: false };
    }
    if (hoveredUid) {
      const found = doc.parts.find((p) => p.uid === hoveredUid);
      if (found) return { part: found, isHoverPreview: true };
    }
    return null;
  });

  // Switch off checklist tab automatically if loading a craft without one
  $effect(() => {
    if (activeTab === 'checklist' && !hasChecklist) {
      onTabChange('part');
    }
  });

  // Load checklist state from localStorage whenever active draft changes
  $effect(() => {
    if (doc?.kind === 'draft') {
      const key = `oops-studio-checklist:${doc.id}`;
      try {
        const raw = localStorage.getItem(key);
        if (raw) {
          const parsed: unknown = JSON.parse(raw);
          if (Array.isArray(parsed)) {
            checkedIds = parsed.filter((x): x is string => typeof x === 'string');
            return;
          }
        }
      } catch {
        // ignore storage errors
      }
      checkedIds = [];
    } else {
      checkedIds = [];
    }
  });

  function persistChecklist(nextIds: string[]): void {
    checkedIds = nextIds;
    if (doc?.kind === 'draft') {
      try {
        localStorage.setItem(
          `oops-studio-checklist:${doc.id}`,
          JSON.stringify(nextIds),
        );
      } catch {
        // ignore storage errors
      }
    }
  }

  function toggleChecklistItem(id: string): void {
    if (checkedIds.includes(id)) {
      persistChecklist(checkedIds.filter((x) => x !== id));
    } else {
      persistChecklist([...checkedIds, id]);
    }
  }

  function resetChecklist(): void {
    persistChecklist([]);
  }

  async function copyTitle(part: StudioPart): Promise<void> {
    try {
      await navigator.clipboard.writeText(part.title);
      copiedUid = part.uid;
      setTimeout(() => {
        if (copiedUid === part.uid) copiedUid = null;
      }, 1400);
    } catch {
      // Clipboard API unavailable
    }
  }

  interface NormalizedResource {
    name: string;
    amount: number;
    max: number | null;
    pct: number | null;
  }

  function normalizeResources(part: StudioPart): NormalizedResource[] {
    const out: NormalizedResource[] = [];
    for (const [name, val] of Object.entries(part.resources ?? {})) {
      if (typeof val === 'number') {
        out.push({ name, amount: val, max: null, pct: null });
      } else {
        const entry = val as CraftResourceEntry;
        const pct = entry.max > 0 ? Math.min(100, Math.max(0, (entry.amount / entry.max) * 100)) : 0;
        out.push({ name, amount: entry.amount, max: entry.max, pct });
      }
    }
    return out;
  }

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

  function getAnimTarget(partUid: string, anim: PartAnimationInfo): number {
    const key = `${partUid}::${anim.id}`;
    const override = animState.partOverrides[key];
    if (override !== undefined) return override.target;
    const catVal = animState.categoryTargets[anim.category];
    if (catVal !== undefined) return catVal;
    return anim.default_t;
  }
</script>

<aside
  class="w-80 xl:w-96 shrink-0 h-full bg-base-200 border-l border-base-content/10 flex flex-col min-h-0"
>
  {#if !doc}
    <div class="flex-1 flex items-center justify-center p-6 text-center text-xs text-base-content/50">
      Select a design draft or saved craft to inspect telemetry and parts.
    </div>
  {:else}
    <!-- Overview Telemetry Strip -->
    <div class="p-3 border-b border-base-content/10 bg-base-200/90 space-y-2.5">
      <div class="flex items-start justify-between gap-2">
        <div class="min-w-0">
          <div class="flex items-center gap-1.5">
            <span
              class="badge badge-xs font-mono uppercase {doc.mode === 'sph'
                ? 'badge-secondary'
                : 'badge-accent'}"
            >
              {doc.mode}
            </span>
            <h2 class="text-sm font-semibold truncate">{doc.name}</h2>
          </div>
          {#if doc.kind === 'draft' && doc.subtitle}
            <p class="mt-0.5 text-[11px] text-base-content/60 truncate">{doc.subtitle}</p>
          {:else if doc.kind === 'craft'}
            <p class="mt-0.5 text-[11px] font-mono text-base-content/55 truncate">
              {doc.filename}{doc.ksp_version ? ` · KSP ${doc.ksp_version}` : ''}
            </p>
          {/if}
        </div>
        <div class="text-right shrink-0 font-mono text-[11px] text-base-content/60">
          <div>{doc.metrics.part_count} parts</div>
          <div class="text-warning/90">√{formatFunds(doc.metrics.total_cost)}</div>
        </div>
      </div>

      <!-- Compact 3x2 Engineering Metrics Grid -->
      <div class="grid grid-cols-3 gap-1.5">
        <div class="px-2 py-1.5 rounded bg-base-100/80 border border-base-content/8">
          <div class="text-[10px] font-mono uppercase text-base-content/50">Wet Mass</div>
          <div class="text-xs font-mono font-semibold text-base-content">
            {doc.metrics.wet_mass_t.toFixed(2)} t
          </div>
        </div>
        <div class="px-2 py-1.5 rounded bg-base-100/80 border border-base-content/8">
          <div class="text-[10px] font-mono uppercase text-base-content/50">Dry Mass</div>
          <div class="text-xs font-mono font-semibold text-base-content">
            {doc.metrics.dry_mass_t.toFixed(2)} t
          </div>
        </div>
        <div class="px-2 py-1.5 rounded bg-base-100/80 border border-base-content/8">
          <div class="text-[10px] font-mono uppercase text-base-content/50">SL TWR</div>
          <div
            class="text-xs font-mono font-semibold {doc.mode === 'vab' &&
            doc.metrics.twr_sl > 0 &&
            doc.metrics.twr_sl < 1.15
              ? 'text-error'
              : 'text-success'}"
          >
            {doc.metrics.twr_sl.toFixed(2)}
          </div>
        </div>

        {#if doc.kind === 'craft' && (doc.metrics.total_dv_vac ?? 0) > 0}
          <div class="px-2 py-1.5 rounded bg-base-100/80 border border-base-content/8">
            <div class="text-[10px] font-mono uppercase text-base-content/50">Total Δv</div>
            <div class="text-xs font-mono font-semibold text-primary">
              {Math.round(doc.metrics.total_dv_vac ?? 0).toLocaleString()} m/s
            </div>
          </div>
        {:else}
          <div class="px-2 py-1.5 rounded bg-base-100/80 border border-base-content/8">
            <div class="text-[10px] font-mono uppercase text-base-content/50">Thrust</div>
            <div class="text-xs font-mono font-semibold text-primary">
              {doc.metrics.thrust_kn.toFixed(0)} kN
            </div>
          </div>
        {/if}

        <div class="px-2 py-1.5 rounded bg-base-100/80 border border-base-content/8">
          <div class="text-[10px] font-mono uppercase text-base-content/50">CoM Shift</div>
          <div
            class="text-xs font-mono font-semibold {doc.mode === 'sph' &&
            doc.metrics.com_shift_cm > 35
              ? 'text-warning'
              : 'text-info'}"
          >
            {doc.metrics.com_shift_cm.toFixed(1)} cm
          </div>
        </div>

        <div class="px-2 py-1.5 rounded bg-base-100/80 border border-base-content/8">
          {#if doc.metrics.static_margin_m != null}
            <div class="text-[10px] font-mono uppercase text-base-content/50">St. Margin</div>
            <div
              class="text-xs font-mono font-semibold {doc.metrics.static_margin_m > 0
                ? 'text-success'
                : 'text-error'}"
            >
              {doc.metrics.static_margin_m >= 0 ? '+' : ''}{doc.metrics.static_margin_m.toFixed(2)} m
            </div>
          {:else}
            <div class="text-[10px] font-mono uppercase text-base-content/50">Dry TWR</div>
            <div class="text-xs font-mono font-semibold text-base-content">
              {doc.metrics.twr_dry.toFixed(2)}
            </div>
          {/if}
        </div>
      </div>

      <!-- Automated Warnings Banner -->
      {#if doc.warnings.length > 0}
        <div class="space-y-1.5 max-h-36 overflow-y-auto">
          {#each doc.warnings as w, idx (`${w.code}:${idx}`)}
            {@const warnKey = `${w.code}:${idx}`}
            {@const isActive = activeWarningKey === warnKey}
            {@const hasTargets = w.part_uids.length > 0}
            <button
              type="button"
              class="w-full text-left px-2.5 py-1.5 rounded-md border text-[11px] leading-snug flex items-start gap-2 transition-colors {hasTargets
                ? 'cursor-pointer'
                : 'cursor-default'} {w.severity === 'critical'
                ? isActive
                  ? 'bg-error/25 border-error text-base-content'
                  : 'bg-error/12 border-error/45 text-base-content hover:bg-error/18'
                : w.severity === 'warning'
                  ? isActive
                    ? 'bg-warning/25 border-warning text-base-content'
                    : 'bg-warning/12 border-warning/45 text-base-content hover:bg-warning/18'
                  : isActive
                    ? 'bg-info/25 border-info text-base-content'
                    : 'bg-info/12 border-info/45 text-base-content hover:bg-info/18'}"
              onclick={() => onWarningClick(w, warnKey)}
            >
              {#if w.severity === 'critical'}
                <AlertOctagon class="w-3.5 h-3.5 text-error shrink-0 mt-0.5" />
              {:else if w.severity === 'warning'}
                <AlertTriangle class="w-3.5 h-3.5 text-warning shrink-0 mt-0.5" />
              {:else}
                <Info class="w-3.5 h-3.5 text-info shrink-0 mt-0.5" />
              {/if}
              <div class="min-w-0 flex-1">
                <div>{w.message}</div>
                {#if hasTargets}
                  <div class="mt-0.5 text-[10px] font-mono opacity-75">
                    {isActive
                      ? `Highlighting ${w.part_uids.length} part(s) · click to clear`
                      : `Click to highlight ${w.part_uids.length} part(s) in 3D`}
                  </div>
                {/if}
              </div>
            </button>
          {/each}
        </div>
      {/if}
    </div>

    <!-- Inspector Sub-Tabs -->
    <div class="px-2 py-1.5 border-b border-base-content/10">
      <div class="join w-full">
        <button
          type="button"
          class="btn btn-xs join-item flex-1 px-1.5 {activeTab === 'part'
            ? 'btn-primary'
            : 'btn-ghost text-base-content/70'}"
          onclick={() => onTabChange('part')}
        >
          <SlidersHorizontal class="w-3.5 h-3.5" />
          <span>Part</span>
        </button>
        <button
          type="button"
          class="btn btn-xs join-item flex-1 px-1.5 {activeTab === 'metrics'
            ? 'btn-primary'
            : 'btn-ghost text-base-content/70'}"
          onclick={() => onTabChange('metrics')}
        >
          {#if doc.kind === 'craft' && doc.stages.length > 0}
            <Layers class="w-3.5 h-3.5" />
            <span>Stages</span>
          {:else}
            <Gauge class="w-3.5 h-3.5" />
            <span>Specs</span>
          {/if}
        </button>
        <button
          type="button"
          class="btn btn-xs join-item flex-1 px-1.5 gap-1 {activeTab === 'aero'
            ? windTunnel.enabled
              ? 'btn-info'
              : 'btn-primary'
            : windTunnel.enabled
              ? 'btn-ghost text-info'
              : 'btn-ghost text-base-content/70'}"
          onclick={() => onTabChange('aero')}
        >
          <Wind class="w-3.5 h-3.5" />
          <span>Aero</span>
          {#if windTunnel.enabled}
            <span class="w-1.5 h-1.5 rounded-full bg-current animate-pulse"></span>
          {/if}
        </button>
        {#if hasChecklist && doc.kind === 'draft'}
          <button
            type="button"
            class="btn btn-xs join-item flex-1 px-1.5 {activeTab === 'checklist'
              ? 'btn-primary'
              : 'btn-ghost text-base-content/70'}"
            onclick={() => onTabChange('checklist')}
          >
            <ClipboardCheck class="w-3.5 h-3.5" />
            <span>Check</span>
            <span class="font-mono text-[10px] opacity-75">
              {checkedIds.length}/{doc.checklist.length}
            </span>
          </button>
        {/if}
      </div>
    </div>

    <!-- Sub-Tab Body -->
    <div class="flex-1 overflow-y-auto p-3 space-y-3">
      <!-- PART TAB -->
      {#if activeTab === 'part'}
        {#if !inspectedPart}
          <div class="p-4 rounded-lg bg-base-100/50 border border-base-content/8 text-center space-y-1.5">
            <p class="text-xs text-base-content/70">Click or hover any part in the 3D viewport.</p>
            <p class="text-[11px] font-mono text-base-content/45">
              Double-click a part or press <kbd class="kbd kbd-xs">F</kbd> to lock orbit focus.
            </p>
          </div>
        {:else}
          {@const part = inspectedPart.part}
          {@const resources = normalizeResources(part)}
          {@const partAnims = partAnimations[part.uid] ?? []}

          <div class="space-y-3">
            <!-- Header Card -->
            <div class="p-3 rounded-lg bg-base-100 border border-base-content/10 space-y-2">
              <div class="flex items-start justify-between gap-2">
                <div class="min-w-0 flex-1">
                  <div class="flex items-center gap-1.5 mb-1">
                    {#if part.callout != null}
                      <span class="badge badge-xs badge-primary font-mono">#{part.callout}</span>
                    {/if}
                    <span
                      class="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-mono bg-base-300 text-base-content/80"
                    >
                      <span
                        class="w-1.5 h-1.5 rounded-full"
                        style="background: {roleColor(part.role)};"
                      ></span>
                      {roleLabel(part.role)}
                    </span>
                    {#if inspectedPart.isHoverPreview}
                      <span class="badge badge-xs badge-secondary badge-outline font-mono">
                        Hover
                      </span>
                    {/if}
                  </div>
                  <h3 class="text-sm font-semibold leading-snug select-text">{part.title}</h3>
                </div>
                <button
                  type="button"
                  class="btn btn-xs btn-ghost border border-base-content/12 shrink-0 gap-1"
                  title="Copy exact VAB/SPH part title"
                  onclick={() => void copyTitle(part)}
                >
                  {#if copiedUid === part.uid}
                    <Check class="w-3.5 h-3.5 text-success" />
                    <span class="text-success">Copied</span>
                  {:else}
                    <Copy class="w-3.5 h-3.5" />
                    <span>Copy</span>
                  {/if}
                </button>
              </div>

              <div class="flex flex-wrap items-center gap-1.5 text-[11px] font-mono text-base-content/60">
                <code class="px-1.5 py-0.5 rounded bg-base-300 text-secondary select-text">
                  {part.part_name}
                </code>
                <span>·</span>
                <span>{part.category}</span>
                <span>·</span>
                <span>{part.symmetry}</span>
                {#if part.stage != null && part.stage >= 0}
                  <span>·</span>
                  <span class="text-accent">Stage {part.stage}</span>
                {/if}
              </div>

              {#if part.variant_name || part.show_shroud || part.show_truss}
                <div class="flex flex-wrap items-center gap-1.5">
                  {#if part.variant_name}
                    <span class="badge badge-xs badge-info badge-outline font-mono">
                      Variant: {part.variant_name}
                    </span>
                  {/if}
                  {#if part.show_shroud}
                    <span class="badge badge-xs badge-neutral font-mono">
                      Shroud
                    </span>
                  {/if}
                  {#if part.show_truss}
                    <span class="badge badge-xs badge-warning badge-outline font-mono">
                      Interstage Truss
                    </span>
                  {/if}
                </div>
              {/if}

              {#if part.tech_node}
                <div class="text-[11px] text-base-content/55">
                  Tech Node: <span class="font-mono text-base-content/80">{part.tech_node}</span>
                </div>
              {/if}

              <div class="pt-1 flex items-center gap-2">
                <button
                  type="button"
                  class="btn btn-xs btn-primary btn-outline flex-1 gap-1.5"
                  onclick={() => onFocusPart(part.uid)}
                >
                  <Crosshair class="w-3.5 h-3.5" />
                  <span>Focus Camera</span>
                  <kbd class="kbd kbd-xs opacity-70">F</kbd>
                </button>
              </div>
            </div>

            <!-- Per-Part Actuation / Deploy Controls -->
            {#if partAnims.length > 0}
              <div class="p-3 rounded-lg bg-base-100/80 border border-primary/25 space-y-2.5">
                <div class="flex items-center gap-1.5 text-[10px] font-mono uppercase tracking-wider text-primary/85">
                  <Play class="w-3 h-3" />
                  <span>Actuation & Deploy</span>
                </div>
                <div class="space-y-2.5">
                  {#each partAnims as anim (`${part.uid}::${anim.id}`)}
                    {@const val = getAnimTarget(part.uid, anim)}
                    {@const pct = Math.round(val * 100)}
                    {@const isDeployed = val >= 0.5}
                    {@const meta = ANIM_CATEGORY_META[anim.category]}
                    <div class="space-y-1.5">
                      <div class="flex items-center justify-between gap-2">
                        <div class="min-w-0 flex items-center gap-1.5">
                          <span class="text-xs font-medium truncate">{anim.label}</span>
                          <span class="text-[10px] font-mono text-base-content/55 shrink-0">
                            {pct}%
                          </span>
                        </div>
                        <button
                          type="button"
                          class="btn btn-xs shrink-0 font-mono {isDeployed
                            ? anim.category === 'fairing'
                              ? 'btn-warning'
                              : 'btn-primary'
                            : 'btn-outline border-base-content/20 text-base-content/80'}"
                          onclick={() => onTogglePartAnim(part.uid, anim.id, isDeployed ? 0 : 1)}
                        >
                          {isDeployed ? meta.closeAction : meta.openAction}
                        </button>
                      </div>
                      <input
                        type="range"
                        min="0"
                        max="100"
                        step="1"
                        value={pct}
                        aria-label="{anim.label} position"
                        class="range range-xs range-primary w-full"
                        oninput={(e) =>
                          onScrubPartAnim(
                            part.uid,
                            anim.id,
                            Number(e.currentTarget.value) / 100,
                          )}
                      />
                    </div>
                  {/each}
                </div>
              </div>
            {/if}

            <!-- Mass & Resources -->
            <div class="p-3 rounded-lg bg-base-100/70 border border-base-content/8 space-y-2">
              <div class="grid grid-cols-2 gap-2 text-xs font-mono">
                <div>
                  <span class="text-[10px] uppercase text-base-content/50 block">Wet Mass</span>
                  <span class="font-semibold">{formatMass(part.mass_wet)}</span>
                </div>
                <div>
                  <span class="text-[10px] uppercase text-base-content/50 block">Dry Mass</span>
                  <span class="font-semibold">{formatMass(part.mass_dry)}</span>
                </div>
              </div>

              {#if part.fuel_config}
                <div class="text-[11px] font-mono text-info/90 bg-info/8 border border-info/20 rounded px-2 py-1">
                  {part.fuel_config}
                </div>
              {/if}

              {#if resources.length > 0}
                <div class="space-y-1.5 pt-1 border-t border-base-content/8">
                  <div class="text-[10px] font-mono uppercase tracking-wider text-base-content/50">
                    Resources
                  </div>
                  {#each resources as r (r.name)}
                    <div class="space-y-0.5">
                      <div class="flex items-center justify-between text-[11px] font-mono">
                        <span class="text-base-content/80">{r.name}</span>
                        <span class="text-base-content/70">
                          {r.amount.toFixed(r.amount % 1 === 0 ? 0 : 1)}
                          {#if r.max != null}
                            <span class="text-base-content/45">
                              / {r.max.toFixed(r.max % 1 === 0 ? 0 : 1)}
                            </span>
                          {/if}
                        </span>
                      </div>
                      {#if r.pct != null}
                        <progress
                          class="progress progress-primary h-1.5 w-full"
                          value={r.pct}
                          max="100"
                        ></progress>
                      {/if}
                    </div>
                  {/each}
                </div>
              {/if}
            </div>

            <!-- Control Axes Readout -->
            {#if part.control_axes}
              <div class="p-3 rounded-lg bg-base-100/70 border border-base-content/8 space-y-2">
                <div class="flex items-center justify-between">
                  <span class="text-[10px] font-mono uppercase tracking-wider text-base-content/50">
                    Control Surface Axes
                  </span>
                  {#if part.control_axes.authority_limiter != null}
                    <span class="text-[11px] font-mono text-base-content/75">
                      Auth {part.control_axes.authority_limiter}%
                    </span>
                  {/if}
                </div>
                <div class="flex flex-wrap gap-1.5">
                  <span
                    class="badge badge-xs font-mono {part.control_axes.pitch
                      ? 'badge-warning'
                      : 'badge-ghost opacity-40'}"
                  >
                    Pitch
                  </span>
                  <span
                    class="badge badge-xs font-mono {part.control_axes.roll
                      ? 'badge-info'
                      : 'badge-ghost opacity-40'}"
                  >
                    Roll
                  </span>
                  <span
                    class="badge badge-xs font-mono {part.control_axes.yaw
                      ? 'badge-accent'
                      : 'badge-ghost opacity-40'}"
                  >
                    Yaw
                  </span>
                  <span
                    class="badge badge-xs font-mono {part.control_axes.brakes
                      ? 'badge-error'
                      : 'badge-ghost opacity-40'}"
                  >
                    Brakes
                  </span>
                </div>
              </div>
            {/if}

            <!-- Landing Gear Alignment Readout -->
            {#if part.gear_info}
              {@const tilted = part.gear_info.gear_tilt_deg > 1.5}
              {@const yawed = (part.gear_info.gear_yaw_deg ?? 0) > 1.5}
              <div class="p-3 rounded-lg bg-base-100/70 border border-base-content/8 space-y-2">
                <div class="flex items-center justify-between gap-1.5">
                  <span class="text-[10px] font-mono uppercase tracking-wider text-base-content/50">
                    Landing Gear Alignment
                  </span>
                  <div class="flex items-center gap-1 shrink-0">
                    <span
                      class="badge badge-xs font-mono {tilted ? 'badge-error' : 'badge-success'}"
                    >
                      {part.gear_info.gear_tilt_deg.toFixed(2)}° tilt
                    </span>
                    {#if part.gear_info.gear_yaw_deg != null}
                      <span
                        class="badge badge-xs font-mono {yawed ? 'badge-error' : 'badge-success'}"
                      >
                        {part.gear_info.gear_yaw_deg.toFixed(2)}° yaw
                      </span>
                    {/if}
                  </div>
                </div>
                <div class="grid grid-cols-3 gap-1.5 text-[11px] font-mono">
                  <div class="px-2 py-1 rounded bg-base-300/70">
                    <span class="block text-[9px] uppercase text-base-content/45">Steer</span>
                    <span class={part.gear_info.steering_enabled ? 'text-info' : 'text-base-content/70'}>
                      {part.gear_info.steering_enabled ? 'ON' : 'OFF'}
                    </span>
                  </div>
                  <div class="px-2 py-1 rounded bg-base-300/70">
                    <span class="block text-[9px] uppercase text-base-content/45">Brakes</span>
                    <span>{part.gear_info.brakes_pct.toFixed(0)}%</span>
                  </div>
                  <div class="px-2 py-1 rounded bg-base-300/70">
                    <span class="block text-[9px] uppercase text-base-content/45">Friction</span>
                    <span>
                      {part.gear_info.friction != null ? part.gear_info.friction.toFixed(1) : 'Auto'}
                    </span>
                  </div>
                </div>
              </div>
            {/if}

            <!-- PAW Tweaks (Drafts) -->
            {#if part.tweaks && part.tweaks.length > 0}
              <div class="p-3 rounded-lg bg-base-100/70 border border-base-content/8 space-y-1.5">
                <div class="flex items-center gap-1.5 text-[10px] font-mono uppercase tracking-wider text-base-content/55">
                  <Wrench class="w-3 h-3 text-warning" />
                  <span>PAW Tweaks & Placement</span>
                </div>
                <ul class="space-y-1 text-xs text-base-content/85 list-disc pl-4 leading-snug">
                  {#each part.tweaks as tweak}
                    <li>{tweak}</li>
                  {/each}
                </ul>
              </div>
            {/if}

            <!-- Engineering Rationale (Drafts) -->
            {#if part.rationale}
              <div class="p-3 rounded-lg bg-base-100/70 border border-base-content/8 space-y-1">
                <div class="text-[10px] font-mono uppercase tracking-wider text-base-content/55">
                  Engineering Rationale
                </div>
                <p class="text-xs text-base-content/80 leading-relaxed">{part.rationale}</p>
              </div>
            {/if}
          </div>
        {/if}

      <!-- STAGES / METRICS TAB -->
      {:else if activeTab === 'metrics'}
        {#if doc.kind === 'craft' && doc.stages.length > 0}
          <div class="space-y-3">
            <div class="rounded-lg bg-base-100 border border-base-content/10 overflow-hidden">
              <div class="px-2.5 py-1.5 border-b border-base-content/10 flex items-center justify-between">
                <span class="text-[10px] font-mono uppercase tracking-wider text-base-content/60">
                  KER Stage Breakdown
                </span>
                <span class="text-[11px] font-mono text-primary font-semibold">
                  {Math.round(doc.metrics.total_dv_vac ?? 0).toLocaleString()} m/s Vac
                </span>
              </div>
              <div class="overflow-x-auto">
                <table class="table table-xs font-mono">
                  <thead>
                    <tr class="text-[10px] text-base-content/50 border-base-content/10">
                      <th>Stg</th>
                      <th>TWR SL/Vac</th>
                      <th class="text-right">Δv Vac</th>
                      <th class="text-right">Burn</th>
                    </tr>
                  </thead>
                  <tbody>
                    {#each doc.stages as st (st.stage)}
                      <tr class="border-base-content/8">
                        <td class="font-semibold text-accent">S{st.stage}</td>
                        <td>
                          <span>{st.twr_sl.toFixed(2)}</span>
                          <span class="text-base-content/45"> / </span>
                          <span class="text-info">{st.twr_vac.toFixed(2)}</span>
                          <div class="text-[10px] text-base-content/55 font-sans truncate max-w-[140px]" title={st.engines}>
                            {st.engines}
                          </div>
                        </td>
                        <td class="text-right text-primary font-semibold">
                          {Math.round(st.dv_vac).toLocaleString()}
                        </td>
                        <td class="text-right text-base-content/70">{st.burn_s.toFixed(0)}s</td>
                      </tr>
                    {/each}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        {/if}

        <!-- Draft Dimensions & Aero -->
        {#if doc.kind === 'draft'}
          {#if Object.keys(doc.dimensions).length > 0}
            <div class="p-3 rounded-lg bg-base-100/75 border border-base-content/8 space-y-2">
              <div class="text-[10px] font-mono uppercase tracking-wider text-base-content/55">
                Dimensions & Geometry
              </div>
              <div class="grid grid-cols-2 gap-1.5 text-xs font-mono">
                {#each Object.entries(doc.dimensions) as [k, v]}
                  <div class="px-2 py-1 rounded bg-base-300/65 flex flex-col">
                    <span class="text-[10px] text-base-content/50 font-sans">
                      {formatMetricLabel(k)}
                    </span>
                    <span class="font-medium">{formatMetricValue(k, v)}</span>
                  </div>
                {/each}
              </div>
            </div>
          {/if}

          {#if Object.keys(doc.aerodynamics).length > 0}
            <div class="p-3 rounded-lg bg-base-100/75 border border-base-content/8 space-y-2">
              <div class="text-[10px] font-mono uppercase tracking-wider text-base-content/55">
                Aerodynamics & Performance
              </div>
              <div class="grid grid-cols-2 gap-1.5 text-xs font-mono">
                {#each Object.entries(doc.aerodynamics) as [k, v]}
                  <div class="px-2 py-1 rounded bg-base-300/65 flex flex-col">
                    <span class="text-[10px] text-base-content/50 font-sans">
                      {formatMetricLabel(k)}
                    </span>
                    <span class="font-medium text-secondary">{formatMetricValue(k, v)}</span>
                  </div>
                {/each}
              </div>
            </div>
          {/if}
        {/if}

        <!-- Propellants & Systems Summary -->
        <div class="p-3 rounded-lg bg-base-100/75 border border-base-content/8 space-y-2">
          <div class="text-[10px] font-mono uppercase tracking-wider text-base-content/55">
            Propellants & Balance
          </div>
          <div class="grid grid-cols-2 gap-1.5 text-xs font-mono">
            <div class="px-2 py-1 rounded bg-base-300/65">
              <span class="block text-[10px] font-sans text-base-content/50">Liquid Fuel</span>
              <span>{doc.metrics.lf_units.toLocaleString()} u</span>
            </div>
            <div class="px-2 py-1 rounded bg-base-300/65">
              <span class="block text-[10px] font-sans text-base-content/50">Oxidizer</span>
              <span>{doc.metrics.ox_units.toLocaleString()} u</span>
            </div>
            {#if doc.metrics.mp_units != null}
              <div class="px-2 py-1 rounded bg-base-300/65">
                <span class="block text-[10px] font-sans text-base-content/50">MonoProp</span>
                <span>{doc.metrics.mp_units.toLocaleString()} u</span>
              </div>
            {/if}
            {#if doc.metrics.ec_units != null}
              <div class="px-2 py-1 rounded bg-base-300/65">
                <span class="block text-[10px] font-sans text-base-content/50">ElectricCharge</span>
                <span>{doc.metrics.ec_units.toLocaleString()}</span>
              </div>
            {/if}
            {#if doc.metrics.crew_capacity != null}
              <div class="px-2 py-1 rounded bg-base-300/65">
                <span class="block text-[10px] font-sans text-base-content/50">Crew Cap</span>
                <span>{doc.metrics.crew_capacity}</span>
              </div>
            {/if}
            {#if doc.metrics.torque_knm != null}
              <div class="px-2 py-1 rounded bg-base-300/65">
                <span class="block text-[10px] font-sans text-base-content/50">RW Torque</span>
                <span>{doc.metrics.torque_knm.toFixed(1)} kNm</span>
              </div>
            {/if}
          </div>
          {#if viewportStats}
            <div class="pt-1 border-t border-base-content/8 flex items-center justify-between text-[10px] font-mono text-base-content/50">
              <span>{viewportStats.loadedMeshes} unique meshes</span>
              <span>{viewportStats.triangles.toLocaleString()} tris</span>
            </div>
          {/if}
        </div>

      <!-- AERO / WIND TUNNEL TAB -->
      {:else if activeTab === 'aero'}
        <WindTunnelPanel
          aeroModel={doc.aero_model}
          bodies={aeroBodies}
          {windTunnel}
          {aeroResult}
          {liveStick}
          {onToggleWindTunnel}
          onUpdateState={onUpdateWindTunnel}
        />

      <!-- CHECKLIST TAB (Drafts) -->
      {:else if activeTab === 'checklist' && doc.kind === 'draft'}
        {@const total = doc.checklist.length}
        {@const done = checkedIds.filter((id) => doc.checklist.some((c) => c.id === id)).length}
        {@const pct = total > 0 ? Math.round((done / total) * 100) : 0}
        <div class="space-y-2.5">
          <div class="p-2.5 rounded-lg bg-base-100 border border-base-content/10 space-y-1.5">
            <div class="flex items-center justify-between text-xs">
              <span class="font-medium">Build Progress</span>
              <div class="flex items-center gap-2">
                <span class="font-mono text-primary">{done}/{total} ({pct}%)</span>
                {#if done > 0}
                  <button
                    type="button"
                    class="btn btn-ghost btn-xs btn-square text-base-content/55 hover:text-error"
                    title="Reset checklist"
                    onclick={resetChecklist}
                  >
                    <RotateCcw class="w-3 h-3" />
                  </button>
                {/if}
              </div>
            </div>
            <progress class="progress progress-success h-1.5 w-full" value={pct} max="100"></progress>
          </div>

          <div class="space-y-1.5">
            {#each doc.checklist as item, idx (item.id)}
              {@const checked = checkedIds.includes(item.id)}
              <button
                type="button"
                class="w-full text-left p-2.5 rounded-lg border transition-colors cursor-pointer flex items-start gap-2.5 {checked
                  ? 'bg-success/8 border-success/35 text-base-content/65'
                  : 'bg-base-100/75 border-base-content/10 hover:border-primary/40 text-base-content'}"
                onclick={() => toggleChecklistItem(item.id)}
              >
                {#if checked}
                  <CheckSquare class="w-4 h-4 text-success shrink-0 mt-0.5" />
                {:else}
                  <Square class="w-4 h-4 text-base-content/45 shrink-0 mt-0.5" />
                {/if}
                <div class="min-w-0 flex-1">
                  <div class="text-xs font-medium leading-snug {checked ? 'line-through' : ''}">
                    <span class="font-mono text-[10px] text-base-content/45 mr-1">
                      {idx + 1}.
                    </span>
                    {item.title}
                  </div>
                  <p class="mt-1 text-[11px] text-base-content/65 leading-relaxed">
                    {item.detail}
                  </p>
                </div>
              </button>
            {/each}
          </div>
        </div>
      {/if}
    </div>
  {/if}
</aside>
