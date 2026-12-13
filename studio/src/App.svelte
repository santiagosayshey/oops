<script lang="ts">
  import { onMount } from 'svelte';
  import {
    Box,
    Compass,
    Crosshair,
    Eye,
    FileText,
    Grid3x3,
    HelpCircle,
    Layers,
    PanelLeft,
    PanelRight,
    RefreshCw,
    Sliders,
    X,
  } from 'lucide-svelte';
  import InspectorPanel from './components/InspectorPanel.svelte';
  import SidebarBrowser from './components/SidebarBrowser.svelte';
  import Viewport3D from './components/Viewport3D.svelte';
  import {
    fetchCraft,
    fetchCrafts,
    fetchDraft,
    fetchDrafts,
    formatRouteHash,
    parseRouteHash,
  } from './lib/api';
  import type {
    ActiveDocument,
    CameraPreset,
    CameraRequest,
    CraftSummary,
    DraftSummary,
    RouteTarget,
    StudioWarning,
    ViewportOptions,
    ViewportStats,
  } from './lib/types';

  let drafts = $state<DraftSummary[]>([]);
  let crafts = $state<CraftSummary[]>([]);
  let activeRoute = $state<RouteTarget | null>(null);
  let activeDoc = $state<ActiveDocument | null>(null);

  let loadingDoc = $state(false);
  let reloading = $state(false);
  let errorMsg = $state<string | null>(null);

  let viewMode = $state<'3d' | '2d'>('3d');
  let showSidebar = $state(true);
  let showInspector = $state(true);
  let showShortcuts = $state(false);

  let selectedUid = $state<string | null>(null);
  let hoveredUid = $state<string | null>(null);
  let activeWarningKey = $state<string | null>(null);
  let highlightedUids = $state<string[]>([]);
  let viewportStats = $state<ViewportStats | null>(null);
  let svg2dReloadSeq = $state(0);

  let options = $state<ViewportOptions>({
    edges: true,
    xray: false,
    comCol: true,
    axes: false,
    grid: true,
    ortho: false,
    shrouds: false,
  });

  let camSeq = 0;
  let cameraRequest = $state<CameraRequest | null>(null);

  let docAbort: AbortController | null = null;

  const hasSvg2d = $derived(
    activeDoc?.kind === 'draft' && Boolean(activeDoc.svg2d_url),
  );
  const show2d = $derived(viewMode === '2d' && hasSvg2d);

  function requestCamera(preset: CameraPreset, uid?: string | null): void {
    cameraRequest = { id: ++camSeq, preset, uid: uid ?? null };
  }

  async function loadLists(): Promise<void> {
    const [dList, cList] = await Promise.all([fetchDrafts(), fetchCrafts()]);
    drafts = dList;
    crafts = cList;
  }

  async function loadTarget(target: RouteTarget): Promise<void> {
    docAbort?.abort();
    const controller = new AbortController();
    docAbort = controller;

    activeRoute = target;
    loadingDoc = true;
    errorMsg = null;
    selectedUid = null;
    hoveredUid = null;
    activeWarningKey = null;
    highlightedUids = [];
    viewportStats = null;

    if (target.kind === 'craft') {
      viewMode = '3d';
    }

    try {
      const loaded: ActiveDocument =
        target.kind === 'draft'
          ? await fetchDraft(target.id, controller.signal)
          : await fetchCraft(target.editor, target.name, controller.signal);

      if (controller.signal.aborted) return;
      activeDoc = loaded;
      document.title = `${loaded.name} · OOPS Craft Studio`;
    } catch (err: unknown) {
      if (controller.signal.aborted) return;
      errorMsg = err instanceof Error ? err.message : 'Failed to load vehicle.';
    } finally {
      if (!controller.signal.aborted) {
        loadingDoc = false;
      }
    }
  }

  function navigateTo(target: RouteTarget, replace = false): void {
    const nextHash = formatRouteHash(target);
    if (replace) {
      window.history.replaceState(null, '', nextHash);
      void loadTarget(target);
      return;
    }
    if (window.location.hash !== nextHash) {
      window.location.hash = nextHash;
    } else {
      void loadTarget(target);
    }
  }

  async function handleReload(): Promise<void> {
    reloading = true;
    errorMsg = null;
    svg2dReloadSeq += 1;
    try {
      await loadLists();
      if (activeRoute) {
        await loadTarget(activeRoute);
      } else if (drafts.length > 0) {
        navigateTo({ kind: 'draft', id: drafts[0].id }, true);
      } else if (crafts.length > 0) {
        navigateTo(
          { kind: 'craft', editor: crafts[0].editor, name: crafts[0].name },
          true,
        );
      }
    } catch (err: unknown) {
      errorMsg = err instanceof Error ? err.message : 'Reload failed.';
    } finally {
      reloading = false;
    }
  }

  function handleSelectPart(uid: string | null): void {
    selectedUid = uid;
    if (uid === null) {
      activeWarningKey = null;
      highlightedUids = [];
    }
  }

  function handleFocusPart(uid: string): void {
    selectedUid = uid;
    if (viewMode === '2d') viewMode = '3d';
    requestCamera('part', uid);
  }

  function handleWarningClick(warning: StudioWarning, key: string): void {
    if (warning.part_uids.length === 0) return;
    if (activeWarningKey === key) {
      activeWarningKey = null;
      highlightedUids = [];
      return;
    }
    activeWarningKey = key;
    highlightedUids = [...warning.part_uids];
    selectedUid = warning.part_uids[0];
    if (viewMode === '2d') viewMode = '3d';
    requestCamera('part', warning.part_uids[0]);
  }

  function handleKeydown(e: KeyboardEvent): void {
    const target = e.target as HTMLElement | null;
    if (
      target &&
      (target.tagName === 'INPUT' ||
        target.tagName === 'TEXTAREA' ||
        target.tagName === 'SELECT' ||
        target.isContentEditable)
    ) {
      return;
    }
    if (e.metaKey || e.ctrlKey || e.altKey) return;

    const key = e.key;
    if (key === '?') {
      e.preventDefault();
      showShortcuts = !showShortcuts;
      return;
    }
    if (key === 'Escape') {
      if (showShortcuts) {
        showShortcuts = false;
      } else {
        selectedUid = null;
        activeWarningKey = null;
        highlightedUids = [];
      }
      return;
    }

    const low = key.toLowerCase();
    if (low === 'r') {
      e.preventDefault();
      void handleReload();
      return;
    }

    if (viewMode !== '3d') return;

    switch (low) {
      case '1':
        requestCamera('iso');
        break;
      case '2':
        requestCamera('top');
        break;
      case '3':
        requestCamera('side');
        break;
      case '4':
        requestCamera('front');
        break;
      case '5':
        requestCamera('rear');
        break;
      case '6':
        requestCamera('bottom');
        break;
      case '0':
        requestCamera('com');
        break;
      case 'f':
        requestCamera('part', selectedUid);
        break;
      case 'o':
        options.ortho = !options.ortho;
        break;
      case 'e':
        options.edges = !options.edges;
        break;
      case 'x':
        options.xray = !options.xray;
        break;
      case 'c':
        options.comCol = !options.comCol;
        break;
      case 'a':
        options.axes = !options.axes;
        break;
      case 'g':
        options.grid = !options.grid;
        break;
    }
  }

  onMount(() => {
    const onHashChange = (): void => {
      const parsed = parseRouteHash(window.location.hash);
      if (parsed) {
        void loadTarget(parsed);
      }
    };

    window.addEventListener('hashchange', onHashChange);
    window.addEventListener('keydown', handleKeydown);

    void (async () => {
      try {
        await loadLists();
        const initial = parseRouteHash(window.location.hash);
        if (initial) {
          await loadTarget(initial);
        } else if (drafts.length > 0) {
          navigateTo({ kind: 'draft', id: drafts[0].id }, true);
        } else if (crafts.length > 0) {
          navigateTo(
            { kind: 'craft', editor: crafts[0].editor, name: crafts[0].name },
            true,
          );
        }
      } catch (err: unknown) {
        errorMsg = err instanceof Error ? err.message : 'Unable to reach Craft Studio API.';
      }
    })();

    return () => {
      docAbort?.abort();
      window.removeEventListener('hashchange', onHashChange);
      window.removeEventListener('keydown', handleKeydown);
    };
  });

  const CAMERA_PRESETS: Array<{ id: CameraPreset; label: string; key: string }> = [
    { id: 'iso', label: 'Iso', key: '1' },
    { id: 'top', label: 'Top', key: '2' },
    { id: 'side', label: 'Side', key: '3' },
    { id: 'front', label: 'Front', key: '4' },
    { id: 'rear', label: 'Rear', key: '5' },
    { id: 'bottom', label: 'Bottom', key: '6' },
    { id: 'com', label: 'CoM', key: '0' },
  ];

  const SHORTCUTS: Array<{ key: string; desc: string }> = [
    { key: '1 – 6', desc: 'Iso / Top / Side / Front / Rear / Bottom view' },
    { key: '0', desc: 'Focus camera on Wet CoM' },
    { key: 'F', desc: 'Focus camera on selected part (or double-click)' },
    { key: 'O', desc: 'Toggle Perspective / Orthographic camera' },
    { key: 'E', desc: 'Toggle CAD technical edges' },
    { key: 'X', desc: 'Toggle X-Ray cargo bay & outer hull translucency' },
    { key: 'C', desc: 'Toggle 3D Wet/Dry CoM & CoL markers' },
    { key: 'A', desc: 'Toggle Control Surface Axes color overlay' },
    { key: 'G', desc: 'Toggle runway / pad datum grid' },
    { key: 'R', desc: 'Reload crafts, drafts & active vehicle from disk' },
    { key: 'Esc', desc: 'Clear part selection / close dialogs' },
  ];
</script>

<div class="h-screen w-screen flex flex-col bg-base-300 text-base-content overflow-hidden">
  <!-- Top Toolbar -->
  <header
    class="h-12 shrink-0 px-2.5 bg-base-200 border-b border-base-content/10 flex items-center justify-between gap-2 z-30"
  >
    <!-- Left: Brand + Active Vehicle + 3D/2D Switch -->
    <div class="flex items-center gap-2 min-w-0">
      <button
        type="button"
        class="btn btn-ghost btn-xs btn-square {showSidebar ? 'text-primary' : 'text-base-content/55'}"
        title="Toggle sidebar"
        onclick={() => (showSidebar = !showSidebar)}
      >
        <PanelLeft class="w-4 h-4" />
      </button>

      <div class="flex items-center gap-1.5 shrink-0">
        <Compass class="w-4 h-4 text-primary" />
        <span class="font-semibold text-xs tracking-wide hidden sm:inline">
          OOPS Craft Studio
        </span>
      </div>

      {#if activeDoc}
        <div class="h-4 w-px bg-base-content/15 hidden sm:block"></div>
        <div class="flex items-center gap-1.5 min-w-0">
          <span
            class="badge badge-xs font-mono uppercase shrink-0 {activeDoc.mode === 'sph'
              ? 'badge-secondary'
              : 'badge-accent'}"
          >
            {activeDoc.mode}
          </span>
          <span class="text-xs font-medium truncate max-w-[160px] lg:max-w-[220px]">
            {activeDoc.name}
          </span>
          {#if activeDoc.kind === 'draft' && activeDoc.designation}
            <span class="text-[11px] font-mono text-base-content/50 hidden xl:inline">
              {activeDoc.designation}
            </span>
          {/if}
        </div>
      {/if}

      {#if hasSvg2d}
        <div class="join ml-1 shrink-0">
          <button
            type="button"
            class="btn btn-xs join-item gap-1 {viewMode === '3d'
              ? 'btn-primary'
              : 'btn-ghost text-base-content/70'}"
            onclick={() => (viewMode = '3d')}
          >
            <Box class="w-3.5 h-3.5" />
            <span>3D View</span>
          </button>
          <button
            type="button"
            class="btn btn-xs join-item gap-1 {viewMode === '2d'
              ? 'btn-primary'
              : 'btn-ghost text-base-content/70'}"
            onclick={() => (viewMode = '2d')}
          >
            <FileText class="w-3.5 h-3.5" />
            <span>2D Blueprint</span>
          </button>
        </div>
      {/if}
    </div>

    <!-- Center: Camera Presets & Visual Toggles (3D View only) -->
    {#if viewMode === '3d'}
      <div class="hidden lg:flex items-center gap-2 overflow-x-auto">
        <!-- Camera Presets -->
        <div class="join bg-base-300/70 p-0.5 rounded-md border border-base-content/10">
          {#each CAMERA_PRESETS as p (p.id)}
            <button
              type="button"
              class="btn btn-xs btn-ghost join-item font-mono text-[11px] px-2 hover:text-primary"
              title="{p.label} view ({p.key})"
              onclick={() => requestCamera(p.id)}
            >
              {p.label}
            </button>
          {/each}
          <button
            type="button"
            class="btn btn-xs join-item font-mono text-[11px] px-2 {options.ortho
              ? 'btn-secondary'
              : 'btn-ghost text-base-content/70'}"
            title="Toggle Perspective / Orthographic (O)"
            onclick={() => (options.ortho = !options.ortho)}
          >
            {options.ortho ? 'Ortho' : 'Persp'}
          </button>
        </div>

        <!-- Visual Toggles -->
        <div class="join bg-base-300/70 p-0.5 rounded-md border border-base-content/10">
          <button
            type="button"
            class="btn btn-xs join-item gap-1 px-2 {options.edges
              ? 'btn-primary'
              : 'btn-ghost text-base-content/65'}"
            title="Toggle CAD technical edges (E)"
            onclick={() => (options.edges = !options.edges)}
          >
            <Layers class="w-3 h-3" />
            <span class="hidden xl:inline">Edges</span>
          </button>
          <button
            type="button"
            class="btn btn-xs join-item gap-1 px-2 {options.xray
              ? 'btn-warning'
              : 'btn-ghost text-base-content/65'}"
            title="Toggle X-Ray cargo bay & outer hull (X)"
            onclick={() => (options.xray = !options.xray)}
          >
            <Eye class="w-3 h-3" />
            <span class="hidden xl:inline">X-Ray</span>
          </button>
          <button
            type="button"
            class="btn btn-xs join-item gap-1 px-2 {options.comCol
              ? 'btn-info'
              : 'btn-ghost text-base-content/65'}"
            title="Toggle 3D Wet/Dry CoM & CoL markers (C)"
            onclick={() => (options.comCol = !options.comCol)}
          >
            <Crosshair class="w-3 h-3" />
            <span class="hidden xl:inline">CoM/CoL</span>
          </button>
          <button
            type="button"
            class="btn btn-xs join-item gap-1 px-2 {options.axes
              ? 'btn-accent'
              : 'btn-ghost text-base-content/65'}"
            title="Toggle Control Surface Axes overlay (A)"
            onclick={() => (options.axes = !options.axes)}
          >
            <Sliders class="w-3 h-3" />
            <span class="hidden xl:inline">Axes</span>
          </button>
          <button
            type="button"
            class="btn btn-xs join-item gap-1 px-2 {options.grid
              ? 'btn-neutral'
              : 'btn-ghost text-base-content/65'}"
            title="Toggle runway / pad datum grid (G)"
            onclick={() => (options.grid = !options.grid)}
          >
            <Grid3x3 class="w-3 h-3" />
            <span class="hidden xl:inline">Grid</span>
          </button>
        </div>
      </div>
    {/if}

    <!-- Right: Reload, Shortcuts, Inspector Toggle -->
    <div class="flex items-center gap-1 shrink-0">
      <button
        type="button"
        class="btn btn-ghost btn-xs gap-1 text-base-content/75 hover:text-primary"
        title="Reload drafts, crafts & active vehicle (R)"
        onclick={() => void handleReload()}
        disabled={reloading || loadingDoc}
      >
        <RefreshCw class="w-3.5 h-3.5 {reloading || loadingDoc ? 'animate-spin' : ''}" />
        <span class="hidden sm:inline">Reload</span>
      </button>

      <button
        type="button"
        class="btn btn-ghost btn-xs btn-square {showShortcuts
          ? 'text-primary'
          : 'text-base-content/65'}"
        title="Keyboard shortcuts (?)"
        onclick={() => (showShortcuts = !showShortcuts)}
      >
        <HelpCircle class="w-4 h-4" />
      </button>

      <button
        type="button"
        class="btn btn-ghost btn-xs btn-square {showInspector
          ? 'text-primary'
          : 'text-base-content/55'}"
        title="Toggle inspector"
        onclick={() => (showInspector = !showInspector)}
      >
        <PanelRight class="w-4 h-4" />
      </button>
    </div>
  </header>

  <!-- Compact Secondary Toolbar on narrower screens (3D view) -->
  {#if viewMode === '3d'}
    <div
      class="flex lg:hidden items-center justify-between gap-2 px-2 py-1 bg-base-200/90 border-b border-base-content/10 overflow-x-auto shrink-0"
    >
      <div class="join">
        {#each CAMERA_PRESETS as p (p.id)}
          <button
            type="button"
            class="btn btn-xs btn-ghost join-item font-mono text-[10px] px-1.5"
            onclick={() => requestCamera(p.id)}
          >
            {p.label}
          </button>
        {/each}
        <button
          type="button"
          class="btn btn-xs join-item font-mono text-[10px] px-1.5 {options.ortho
            ? 'btn-secondary'
            : 'btn-ghost'}"
          onclick={() => (options.ortho = !options.ortho)}
        >
          {options.ortho ? 'Ortho' : 'Persp'}
        </button>
      </div>
      <div class="join">
        <button
          type="button"
          class="btn btn-xs join-item text-[10px] {options.edges ? 'btn-primary' : 'btn-ghost'}"
          onclick={() => (options.edges = !options.edges)}
        >
          Edges
        </button>
        <button
          type="button"
          class="btn btn-xs join-item text-[10px] {options.xray ? 'btn-warning' : 'btn-ghost'}"
          onclick={() => (options.xray = !options.xray)}
        >
          X-Ray
        </button>
        <button
          type="button"
          class="btn btn-xs join-item text-[10px] {options.comCol ? 'btn-info' : 'btn-ghost'}"
          onclick={() => (options.comCol = !options.comCol)}
        >
          CoM
        </button>
        <button
          type="button"
          class="btn btn-xs join-item text-[10px] {options.axes ? 'btn-accent' : 'btn-ghost'}"
          onclick={() => (options.axes = !options.axes)}
        >
          Axes
        </button>
        <button
          type="button"
          class="btn btn-xs join-item text-[10px] {options.grid ? 'btn-neutral' : 'btn-ghost'}"
          onclick={() => (options.grid = !options.grid)}
        >
          Grid
        </button>
      </div>
    </div>
  {/if}

  <!-- Main Workspace -->
  <div class="flex-1 flex min-h-0 overflow-hidden relative">
    {#if showSidebar}
      <SidebarBrowser
        {drafts}
        {crafts}
        {activeDoc}
        {activeRoute}
        {selectedUid}
        {hoveredUid}
        {reloading}
        onNavigate={(t) => navigateTo(t)}
        onReload={() => void handleReload()}
        onSelectPart={handleSelectPart}
        onFocusPart={handleFocusPart}
        onHoverPart={(uid) => (hoveredUid = uid)}
      />
    {/if}

    <!-- Center Viewport / 2D Blueprint Frame -->
    <main class="flex-1 relative min-w-0 min-h-0 bg-base-300">
      {#if errorMsg}
        <div
          class="absolute top-3 left-1/2 -translate-x-1/2 z-30 alert alert-error py-2 px-3 text-xs shadow-lg max-w-md flex items-center gap-2"
        >
          <span class="flex-1">{errorMsg}</span>
          <button
            type="button"
            class="btn btn-ghost btn-xs btn-square"
            onclick={() => (errorMsg = null)}
            aria-label="Dismiss error"
          >
            <X class="w-3.5 h-3.5" />
          </button>
        </div>
      {/if}

      <div class="w-full h-full" class:hidden={show2d}>
        <Viewport3D
          doc={activeDoc}
          visible={!show2d}
          {selectedUid}
          {hoveredUid}
          {highlightedUids}
          {options}
          {cameraRequest}
          onSelect={handleSelectPart}
          onHover={(uid) => (hoveredUid = uid)}
          onStatsChange={(s) => (viewportStats = s)}
        />
      </div>

      {#if show2d && activeDoc?.kind === 'draft' && activeDoc.svg2d_url}
        <iframe
          src={`${activeDoc.svg2d_url}${activeDoc.svg2d_url.includes('?') ? '&' : '?'}t=${svg2dReloadSeq}`}
          title="{activeDoc.name} 2D Blueprint"
          class="w-full h-full border-0 bg-base-300"
        ></iframe>
      {/if}

      {#if loadingDoc}
        <div
          class="pointer-events-none absolute inset-0 z-20 flex items-center justify-center bg-base-300/40 backdrop-blur-[1px]"
        >
          <div class="flex items-center gap-2.5 px-4 py-2 rounded-lg bg-base-100/95 border border-base-content/15 text-xs font-mono shadow-xl">
            <span class="loading loading-spinner loading-sm text-primary"></span>
            <span>Loading vehicle...</span>
          </div>
        </div>
      {/if}
    </main>

    {#if showInspector}
      <InspectorPanel
        doc={activeDoc}
        {selectedUid}
        {hoveredUid}
        {activeWarningKey}
        {viewportStats}
        onFocusPart={handleFocusPart}
        onWarningClick={handleWarningClick}
      />
    {/if}

    <!-- Keyboard Shortcuts Popover -->
    {#if showShortcuts}
      <div
        class="absolute top-3 right-3 z-40 w-80 rounded-lg bg-base-100/95 border border-base-content/15 shadow-2xl backdrop-blur-md p-3 space-y-2"
      >
        <div class="flex items-center justify-between border-b border-base-content/10 pb-1.5">
          <span class="text-xs font-semibold">Keyboard Shortcuts</span>
          <button
            type="button"
            class="btn btn-ghost btn-xs btn-square"
            onclick={() => (showShortcuts = false)}
            aria-label="Close shortcuts"
          >
            <X class="w-3.5 h-3.5" />
          </button>
        </div>
        <div class="space-y-1 text-[11px]">
          {#each SHORTCUTS as s (s.key)}
            <div class="flex items-center justify-between gap-2">
              <span class="text-base-content/75">{s.desc}</span>
              <kbd class="kbd kbd-xs font-mono shrink-0">{s.key}</kbd>
            </div>
          {/each}
        </div>
      </div>
    {/if}
  </div>
</div>
