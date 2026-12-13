<script lang="ts">
  import {
    Box,
    Compass,
    FileCode2,
    RefreshCw,
    Rocket,
    Search,
    X,
  } from 'lucide-svelte';
  import { formatMass, formatRelativeTime, roleColor } from '../lib/theme';
  import type {
    ActiveDocument,
    CraftSummary,
    DraftSummary,
    EditorKind,
    RouteTarget,
  } from '../lib/types';

  interface Props {
    drafts: DraftSummary[];
    crafts: CraftSummary[];
    activeDoc: ActiveDocument | null;
    activeRoute: RouteTarget | null;
    selectedUid: string | null;
    hoveredUid: string | null;
    reloading: boolean;
    onNavigate: (target: RouteTarget) => void;
    onReload: () => void;
    onSelectPart: (uid: string) => void;
    onFocusPart: (uid: string) => void;
    onHoverPart: (uid: string | null) => void;
  }

  let {
    drafts,
    crafts,
    activeDoc,
    activeRoute,
    selectedUid,
    hoveredUid,
    reloading,
    onNavigate,
    onReload,
    onSelectPart,
    onFocusPart,
    onHoverPart,
  }: Props = $props();

  type SidebarTab = 'drafts' | 'crafts' | 'parts';
  let activeTab = $state<SidebarTab>('drafts');
  let craftFilter = $state<'ALL' | EditorKind>('ALL');
  let craftQuery = $state('');
  let partQuery = $state('');

  const filteredCrafts = $derived.by(() => {
    const q = craftQuery.trim().toLowerCase();
    return crafts.filter((c) => {
      if (craftFilter !== 'ALL' && c.editor !== craftFilter) return false;
      if (!q) return true;
      return (
        c.name.toLowerCase().includes(q) ||
        c.editor.toLowerCase().includes(q)
      );
    });
  });

  const filteredParts = $derived.by(() => {
    const parts = activeDoc?.parts ?? [];
    const q = partQuery.trim().toLowerCase();
    if (!q) return parts;
    return parts.filter(
      (p) =>
        p.title.toLowerCase().includes(q) ||
        p.part_name.toLowerCase().includes(q) ||
        p.role.toLowerCase().includes(q) ||
        p.category.toLowerCase().includes(q) ||
        (p.callout != null && `#${p.callout}`.includes(q)),
    );
  });

  function isDraftActive(id: string): boolean {
    return activeRoute?.kind === 'draft' && activeRoute.id === id;
  }

  function isCraftActive(editor: EditorKind, name: string): boolean {
    return (
      activeRoute?.kind === 'craft' &&
      activeRoute.editor === editor &&
      activeRoute.name === name
    );
  }
</script>

<aside
  class="w-72 shrink-0 h-full bg-base-200 border-r border-base-content/10 flex flex-col min-h-0"
>
  <!-- Tab Strip -->
  <div class="px-2 pt-2 pb-1.5 border-b border-base-content/10 flex items-center gap-1">
    <div class="join flex-1">
      <button
        type="button"
        class="btn btn-xs join-item flex-1 font-medium {activeTab === 'drafts'
          ? 'btn-primary'
          : 'btn-ghost text-base-content/70'}"
        onclick={() => (activeTab = 'drafts')}
      >
        <FileCode2 class="w-3.5 h-3.5" />
        <span>Drafts</span>
        <span class="opacity-70 font-mono text-[10px]">{drafts.length}</span>
      </button>
      <button
        type="button"
        class="btn btn-xs join-item flex-1 font-medium {activeTab === 'crafts'
          ? 'btn-primary'
          : 'btn-ghost text-base-content/70'}"
        onclick={() => (activeTab = 'crafts')}
      >
        <Rocket class="w-3.5 h-3.5" />
        <span>Crafts</span>
        <span class="opacity-70 font-mono text-[10px]">{crafts.length}</span>
      </button>
      <button
        type="button"
        class="btn btn-xs join-item flex-1 font-medium {activeTab === 'parts'
          ? 'btn-primary'
          : 'btn-ghost text-base-content/70'}"
        onclick={() => (activeTab = 'parts')}
      >
        <Box class="w-3.5 h-3.5" />
        <span>Parts</span>
        <span class="opacity-70 font-mono text-[10px]">{activeDoc?.parts.length ?? 0}</span>
      </button>
    </div>
  </div>

  <!-- Tab: Drafts -->
  {#if activeTab === 'drafts'}
    <div class="flex-1 overflow-y-auto p-2 space-y-1.5">
      <div class="flex items-center justify-between px-1 pb-1">
        <span class="text-[11px] font-mono uppercase tracking-wider text-base-content/50">
          Design Blueprints
        </span>
        <button
          type="button"
          class="btn btn-ghost btn-xs btn-square text-base-content/60 hover:text-primary"
          title="Reload drafts & crafts (R)"
          onclick={onReload}
          disabled={reloading}
        >
          <RefreshCw class="w-3.5 h-3.5 {reloading ? 'animate-spin' : ''}" />
        </button>
      </div>

      {#if drafts.length === 0}
        <div class="p-4 text-center text-xs text-base-content/50">
          No blueprint JSONs found in <code class="font-mono">docs/blueprints/</code>.
        </div>
      {:else}
        {#each drafts as d (d.id)}
          {@const active = isDraftActive(d.id)}
          <button
            type="button"
            class="w-full text-left p-2.5 rounded-lg border transition-colors cursor-pointer {active
              ? 'bg-primary/14 border-primary/55 text-base-content'
              : 'bg-base-100/60 border-base-content/8 hover:border-base-content/20 hover:bg-base-100'}"
            onclick={() => onNavigate({ kind: 'draft', id: d.id })}
          >
            <div class="flex items-center justify-between gap-2">
              <span class="font-semibold text-sm truncate">{d.name}</span>
              <div class="flex items-center gap-1 shrink-0">
                {#if d.has_svg2d}
                  <span class="badge badge-xs badge-info badge-outline font-mono">2D</span>
                {/if}
                <span
                  class="badge badge-xs font-mono uppercase {d.mode === 'sph'
                    ? 'badge-secondary badge-outline'
                    : 'badge-accent badge-outline'}"
                >
                  {d.mode}
                </span>
              </div>
            </div>
            {#if d.designation}
              <div class="mt-0.5 text-[11px] font-mono text-primary/85 truncate">
                {d.designation}
              </div>
            {/if}
            {#if d.subtitle}
              <div class="mt-0.5 text-[11px] text-base-content/60 line-clamp-2 leading-snug">
                {d.subtitle}
              </div>
            {/if}
            <div class="mt-1.5 flex items-center gap-2 text-[11px] font-mono text-base-content/55">
              <span>{d.part_count} parts</span>
              <span>·</span>
              <span>{d.wet_mass_t.toFixed(2)} t</span>
            </div>
          </button>
        {/each}
      {/if}
    </div>

  <!-- Tab: Crafts -->
  {:else if activeTab === 'crafts'}
    <div class="p-2 border-b border-base-content/10 space-y-2">
      <div class="flex items-center gap-1">
        <div class="join flex-1">
          {#each (['ALL', 'SPH', 'VAB'] as const) as f}
            <button
              type="button"
              class="btn btn-xs join-item flex-1 font-mono {craftFilter === f
                ? 'btn-secondary'
                : 'btn-ghost text-base-content/65'}"
              onclick={() => (craftFilter = f)}
            >
              {f}
            </button>
          {/each}
        </div>
        <button
          type="button"
          class="btn btn-ghost btn-xs btn-square text-base-content/70 hover:text-primary"
          title="Rescan KSP Ships/SPH & VAB (R)"
          onclick={onReload}
          disabled={reloading}
        >
          <RefreshCw class="w-3.5 h-3.5 {reloading ? 'animate-spin' : ''}" />
        </button>
      </div>

      <label class="input input-xs input-bordered w-full flex items-center gap-1.5 bg-base-300/80">
        <Search class="w-3.5 h-3.5 text-base-content/45 shrink-0" />
        <input
          type="text"
          bind:value={craftQuery}
          placeholder="Search saved crafts..."
          class="grow bg-transparent outline-none text-xs"
        />
        {#if craftQuery}
          <button
            type="button"
            class="text-base-content/45 hover:text-base-content cursor-pointer"
            onclick={() => (craftQuery = '')}
            aria-label="Clear search"
          >
            <X class="w-3 h-3" />
          </button>
        {/if}
      </label>
    </div>

    <div class="flex-1 overflow-y-auto p-2 space-y-1">
      {#if filteredCrafts.length === 0}
        <div class="p-4 text-center text-xs text-base-content/50">
          No matching saved crafts.
        </div>
      {:else}
        {#each filteredCrafts as c (`${c.editor}/${c.name}`)}
          {@const active = isCraftActive(c.editor, c.name)}
          <button
            type="button"
            class="w-full text-left px-2.5 py-2 rounded-lg border transition-colors cursor-pointer {active
              ? 'bg-primary/14 border-primary/55 text-base-content'
              : 'bg-base-100/45 border-transparent hover:border-base-content/15 hover:bg-base-100'}"
            onclick={() => onNavigate({ kind: 'craft', editor: c.editor, name: c.name })}
          >
            <div class="flex items-center justify-between gap-1.5">
              <span class="text-xs font-medium truncate">{c.name}</span>
              <span
                class="badge badge-xs font-mono shrink-0 {c.editor === 'SPH'
                  ? 'badge-secondary badge-outline'
                  : 'badge-accent badge-outline'}"
              >
                {c.editor}
              </span>
            </div>
            <div class="mt-0.5 flex items-center justify-between text-[10px] font-mono text-base-content/50">
              <span>{formatRelativeTime(c.mtime)}</span>
              {#if c.is_autosave}
                <span class="text-warning">autosave</span>
              {:else}
                <span>{(c.size_bytes / 1024).toFixed(0)} KB</span>
              {/if}
            </div>
          </button>
        {/each}
      {/if}
    </div>

  <!-- Tab: Active Vehicle Parts -->
  {:else}
    <div class="p-2 border-b border-base-content/10 space-y-1.5">
      <label class="input input-xs input-bordered w-full flex items-center gap-1.5 bg-base-300/80">
        <Search class="w-3.5 h-3.5 text-base-content/45 shrink-0" />
        <input
          type="text"
          bind:value={partQuery}
          placeholder="Filter parts by title or role..."
          class="grow bg-transparent outline-none text-xs"
        />
        {#if partQuery}
          <button
            type="button"
            class="text-base-content/45 hover:text-base-content cursor-pointer"
            onclick={() => (partQuery = '')}
            aria-label="Clear filter"
          >
            <X class="w-3 h-3" />
          </button>
        {/if}
      </label>
      <div class="flex items-center justify-between px-0.5 text-[10px] font-mono text-base-content/50">
        <span>{filteredParts.length} of {activeDoc?.parts.length ?? 0} instances</span>
        <span>Dbl-click to focus</span>
      </div>
    </div>

    <div class="flex-1 overflow-y-auto p-1.5 space-y-0.5">
      {#if !activeDoc}
        <div class="p-4 text-center text-xs text-base-content/50">
          Load a craft or draft to browse parts.
        </div>
      {:else if filteredParts.length === 0}
        <div class="p-4 text-center text-xs text-base-content/50">
          No parts match "{partQuery}".
        </div>
      {:else}
        {#each filteredParts as p (p.uid)}
          {@const isSelected = p.uid === selectedUid}
          {@const isHovered = p.uid === hoveredUid}
          <button
            type="button"
            class="w-full text-left px-2 py-1.5 rounded-md border transition-colors cursor-pointer flex items-center gap-2 {isSelected
              ? 'bg-primary/18 border-primary/55 text-base-content'
              : isHovered
                ? 'bg-secondary/12 border-secondary/35 text-base-content'
                : 'border-transparent hover:bg-base-100/80 text-base-content/85'}"
            onclick={() => onSelectPart(p.uid)}
            ondblclick={() => onFocusPart(p.uid)}
            onmouseenter={() => onHoverPart(p.uid)}
            onmouseleave={() => onHoverPart(null)}
          >
            <span
              class="w-2 h-2 rounded-full shrink-0"
              style="background: {roleColor(p.role)};"
            ></span>
            <div class="min-w-0 flex-1">
              <div class="flex items-center gap-1 text-xs leading-tight">
                {#if p.callout != null}
                  <span class="font-mono text-[10px] text-primary shrink-0">#{p.callout}</span>
                {/if}
                <span class="truncate font-medium">{p.title}</span>
              </div>
              <div class="flex items-center gap-1.5 text-[10px] font-mono text-base-content/50">
                <span>{formatMass(p.mass_wet)}</span>
                {#if p.stage != null && p.stage >= 0}
                  <span>· S{p.stage}</span>
                {/if}
                {#if p.is_internal}
                  <span class="text-warning">· internal</span>
                {/if}
              </div>
            </div>
            {#if isSelected}
              <Compass class="w-3 h-3 text-primary shrink-0" />
            {/if}
          </button>
        {/each}
      {/if}
    </div>
  {/if}
</aside>
