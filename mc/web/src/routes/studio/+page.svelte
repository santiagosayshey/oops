<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import {
    AlertCircle,
    Check,
    ChevronDown,
    Loader2,
    PanelRight,
    RefreshCw,
    Search,
    X,
  } from 'lucide-svelte';
  import InspectorPanel, { type InspectorTab } from '$lib/studio/InspectorPanel.svelte';
  import Viewport3D from '$lib/studio/Viewport3D.svelte';
  import { evaluateAero } from '$lib/studio/aero';
  import {
    clearMeshCache,
    fetchAeroBodies,
    fetchCraft,
    fetchCrafts,
    fetchDraft,
    fetchDrafts,
    formatStudioQuery,
    parseStudioLocation,
  } from '$lib/studio/api';
  import {
    ANIM_CATEGORY_META,
    ANIM_CATEGORY_ORDER,
    formatRelativeTime,
  } from '$lib/studio/theme';
  import type {
    ActiveDocument,
    AeroBodiesResponse,
    AeroResult,
    AnimCategory,
    AnimControlState,
    CameraPreset,
    CameraRequest,
    CraftSummary,
    DraftSummary,
    LiveStickInput,
    PartAnimationsMap,
    RouteTarget,
    StudioWarning,
    ViewportOptions,
    ViewportStats,
    WindTunnelState,
  } from '$lib/studio/types';

  let drafts = $state<DraftSummary[]>([]);
  let crafts = $state<CraftSummary[]>([]);
  let activeRoute = $state<RouteTarget | null>(null);
  let activeDoc = $state<ActiveDocument | null>(null);

  let loadingDoc = $state(false);
  let reloading = $state(false);
  let errorMsg = $state<string | null>(null);

  let inspectorTab = $state<InspectorTab>('metrics');
  let showInspector = $state(true);

  type VehicleFilter = 'all' | 'drafts' | 'vab' | 'sph';

  let vehicleMenuOpen = $state(false);
  let displayMenuOpen = $state(false);
  let vehicleSearch = $state('');
  let vehicleFilter = $state<VehicleFilter>('all');
  let activeCamPreset = $state<CameraPreset>('iso');

  let vehiclePopoverEl: HTMLDivElement | undefined;
  let displayPopoverEl: HTMLDivElement | undefined;
  let vehicleSearchInputEl = $state<HTMLInputElement | undefined>();

  let aeroBodies = $state<AeroBodiesResponse | null>(null);
  let windTunnel = $state<WindTunnelState>({
    enabled: false,
    bodyId: 'kerbin',
    altitudeM: 1000,
    speedMs: 120,
    aoaDeg: 4,
    fuelFrac: 1.0,
    afterburnerWet: false,
    authScalePct: 100,
    gimbalScalePct: 100,
    trimPitch: 0,
    trimRoll: 0,
    trimYaw: 0,
    showStreamlines: true,
    showVectors: true,
    dynamicAttitude: true,
  });
  let liveStick = $state<LiveStickInput>({ pitch: 0, roll: 0, yaw: 0 });
  const heldFlightKeys = new Set<string>();
  const FLIGHT_KEY_CODES = new Set(['KeyW', 'KeyS', 'KeyA', 'KeyD', 'KeyQ', 'KeyE']);

  let selectedUid = $state<string | null>(null);
  let hoveredUid = $state<string | null>(null);
  let activeWarningKey = $state<string | null>(null);
  let highlightedUids = $state<string[]>([]);
  let viewportStats = $state<ViewportStats | null>(null);

  let partAnimations = $state<PartAnimationsMap>({});
  let animState = $state<AnimControlState>({
    categoryTargets: {},
    partOverrides: {},
  });

  let options = $state<ViewportOptions>({
    edges: true,
    xray: false,
    comCol: true,
    axes: false,
    grid: true,
    ortho: false,
  });
  let labelSpread = $state(1.0);

  let camSeq = 0;
  let cameraRequest = $state<CameraRequest | null>(null);
  let docAbort: AbortController | null = null;

  const aeroResult = $derived.by((): AeroResult | null => {
    const model = activeDoc?.aero_model;
    if (!model || !aeroBodies) return null;
    if (!windTunnel.enabled && inspectorTab !== 'aero') return null;
    return evaluateAero(model, aeroBodies, windTunnel, liveStick);
  });

  const searchedDrafts = $derived.by(() => {
    const q = vehicleSearch.trim().toLowerCase();
    if (!q) return drafts;
    return drafts.filter(
      (d) =>
        d.name.toLowerCase().includes(q) ||
        d.designation.toLowerCase().includes(q) ||
        d.subtitle.toLowerCase().includes(q) ||
        d.id.toLowerCase().includes(q),
    );
  });

  const searchedCrafts = $derived.by(() => {
    const q = vehicleSearch.trim().toLowerCase();
    if (!q) return crafts;
    return crafts.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        c.editor.toLowerCase().includes(q) ||
        c.filename.toLowerCase().includes(q),
    );
  });

  const searchedVabCrafts = $derived(searchedCrafts.filter((c) => c.editor === 'VAB'));
  const searchedSphCrafts = $derived(searchedCrafts.filter((c) => c.editor === 'SPH'));

  const vehicleFilterTabs = $derived<Array<{ id: VehicleFilter; label: string; count: number }>>([
    { id: 'all', label: 'All', count: searchedDrafts.length + searchedCrafts.length },
    { id: 'drafts', label: 'Drafts', count: searchedDrafts.length },
    { id: 'vab', label: 'VAB', count: searchedVabCrafts.length },
    { id: 'sph', label: 'SPH', count: searchedSphCrafts.length },
  ]);

  const filteredDrafts = $derived(
    vehicleFilter === 'all' || vehicleFilter === 'drafts' ? searchedDrafts : [],
  );

  const filteredCrafts = $derived.by(() => {
    if (vehicleFilter === 'drafts') return [];
    if (vehicleFilter === 'vab') return searchedVabCrafts;
    if (vehicleFilter === 'sph') return searchedSphCrafts;
    return searchedCrafts;
  });

  interface CategorySummary {
    category: AnimCategory;
    shortLabel: string;
    openAction: string;
    closeAction: string;
    openShort: string;
    closeShort: string;
    hotkey: string | null;
    count: number;
    active: boolean;
  }

  const availableCategories = $derived.by((): CategorySummary[] => {
    const tracksByCat = new Map<
      AnimCategory,
      Array<{ uid: string; animId: string; defaultT: number }>
    >();
    for (const [uid, anims] of Object.entries(partAnimations)) {
      for (const a of anims) {
        let list = tracksByCat.get(a.category);
        if (!list) {
          list = [];
          tracksByCat.set(a.category, list);
        }
        list.push({ uid, animId: a.id, defaultT: a.default_t });
      }
    }

    const out: CategorySummary[] = [];
    for (const cat of ANIM_CATEGORY_ORDER) {
      const list = tracksByCat.get(cat);
      if (!list || list.length === 0) continue;
      const meta = ANIM_CATEGORY_META[cat];
      let activeCount = 0;
      for (const item of list) {
        const key = `${item.uid}::${item.animId}`;
        const ov = animState.partOverrides[key];
        const eff =
          ov !== undefined
            ? ov.target
            : animState.categoryTargets[cat] !== undefined
              ? animState.categoryTargets[cat]!
              : item.defaultT;
        if (eff >= 0.5) activeCount++;
      }
      out.push({
        category: cat,
        shortLabel: meta.shortLabel,
        openAction: meta.openAction,
        closeAction: meta.closeAction,
        openShort: meta.openShort,
        closeShort: meta.closeShort,
        hotkey: meta.hotkey,
        count: list.length,
        active: activeCount > 0,
      });
    }
    return out;
  });

  function toggleWindTunnel(next?: boolean): void {
    const want = next !== undefined ? next : !windTunnel.enabled;
    if (want && !activeDoc) return;
    if (want) {
      if (document.activeElement instanceof HTMLElement) {
        document.activeElement.blur();
      }
      windTunnel.enabled = true;
      showInspector = true;
      inspectorTab = 'aero';
      displayMenuOpen = false;
      liveStick = {
        pitch: windTunnel.trimPitch,
        roll: windTunnel.trimRoll,
        yaw: windTunnel.trimYaw,
      };
    } else {
      windTunnel.enabled = false;
      inspectorTab = 'metrics';
      heldFlightKeys.clear();
      liveStick = {
        pitch: windTunnel.trimPitch,
        roll: windTunnel.trimRoll,
        yaw: windTunnel.trimYaw,
      };
    }
  }

  function handleInspectorTabChange(tab: InspectorTab): void {
    toggleWindTunnel(tab === 'aero');
  }

  function updateWindTunnel(patch: Partial<WindTunnelState>): void {
    Object.assign(windTunnel, patch);
    if (
      !windTunnel.enabled &&
      (patch.trimPitch !== undefined ||
        patch.trimRoll !== undefined ||
        patch.trimYaw !== undefined)
    ) {
      liveStick = {
        pitch: windTunnel.trimPitch,
        roll: windTunnel.trimRoll,
        yaw: windTunnel.trimYaw,
      };
    }
  }

  // Smooth real-time WASD+QE slew loop while Wind Tunnel mode is active
  $effect(() => {
    if (!windTunnel.enabled) {
      heldFlightKeys.clear();
      return;
    }
    let raf = 0;
    let prevMs = performance.now();
    const initStick = untrack(() => ({
      p: liveStick.pitch,
      r: liveStick.roll,
      y: liveStick.yaw,
    }));
    let curP = initStick.p;
    let curR = initStick.r;
    let curY = initStick.y;

    const slewAxis = (cur: number, target: number, keyHeld: boolean, dt: number): number => {
      const diff = target - cur;
      if (Math.abs(diff) <= 1e-4) return target;
      const step = (keyHeld ? 5.5 : 4.5) * dt;
      if (Math.abs(diff) <= step) return target;
      return cur + (diff > 0 ? step : -step);
    };

    const tick = (now: number): void => {
      raf = requestAnimationFrame(tick);
      const dt = Math.min(0.1, Math.max(0, (now - prevMs) / 1000));
      prevMs = now;
      if (dt <= 0) return;

      const keyP = (heldFlightKeys.has('KeyS') ? 1 : 0) - (heldFlightKeys.has('KeyW') ? 1 : 0);
      const keyR = (heldFlightKeys.has('KeyE') ? 1 : 0) - (heldFlightKeys.has('KeyQ') ? 1 : 0);
      const keyY = (heldFlightKeys.has('KeyD') ? 1 : 0) - (heldFlightKeys.has('KeyA') ? 1 : 0);

      const tgtP = Math.max(-1, Math.min(1, windTunnel.trimPitch + keyP));
      const tgtR = Math.max(-1, Math.min(1, windTunnel.trimRoll + keyR));
      const tgtY = Math.max(-1, Math.min(1, windTunnel.trimYaw + keyY));

      const nextP = slewAxis(curP, tgtP, keyP !== 0, dt);
      const nextR = slewAxis(curR, tgtR, keyR !== 0, dt);
      const nextY = slewAxis(curY, tgtY, keyY !== 0, dt);

      if (
        Math.abs(nextP - curP) > 1e-4 ||
        Math.abs(nextR - curR) > 1e-4 ||
        Math.abs(nextY - curY) > 1e-4
      ) {
        curP = nextP;
        curR = nextR;
        curY = nextY;
        liveStick = { pitch: curP, roll: curR, yaw: curY };
      }
    };

    raf = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(raf);
      heldFlightKeys.clear();
    };
  });

  function toggleAnimCategory(category: AnimCategory): void {
    const summary = availableCategories.find((c) => c.category === category);
    if (!summary) return;
    const nextVal = summary.active ? 0 : 1;
    animState = {
      categoryTargets: { ...animState.categoryTargets, [category]: nextVal },
      partOverrides: {},
    };
  }

  function requestCamera(preset: CameraPreset, uid?: string | null): void {
    if (preset !== 'part' && preset !== 'com') {
      activeCamPreset = preset;
    }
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
    heldFlightKeys.clear();
    loadingDoc = true;
    errorMsg = null;

    try {
      const loaded: ActiveDocument =
        target.kind === 'draft'
          ? await fetchDraft(target.id, controller.signal)
          : await fetchCraft(target.editor, target.name, controller.signal);

      if (controller.signal.aborted) return;
      selectedUid = null;
      hoveredUid = null;
      highlightedUids = [];
      activeWarningKey = null;
      viewportStats = null;
      partAnimations = {};
      animState = { categoryTargets: {}, partOverrides: {} };
      activeCamPreset = 'iso';
      activeDoc = loaded;
      const query = formatStudioQuery(target);
      window.history.replaceState(null, '', `/studio${query}`);
      document.title = `${loaded.name} · Craft Studio · OOPS Mission Control`;
    } catch (err: unknown) {
      if (controller.signal.aborted) return;
      errorMsg = err instanceof Error ? err.message : 'Failed to load vehicle.';
    } finally {
      if (!controller.signal.aborted) {
        loadingDoc = false;
      }
    }
  }

  function selectVehicle(target: RouteTarget): void {
    vehicleMenuOpen = false;
    vehicleSearch = '';
    void loadTarget(target);
  }

  async function handleReload(): Promise<void> {
    reloading = true;
    errorMsg = null;
    clearMeshCache();
    try {
      await loadLists();
      if (activeRoute) {
        await loadTarget(activeRoute);
      } else if (drafts.length > 0) {
        await loadTarget({ kind: 'draft', id: drafts[0].id });
      } else if (crafts.length > 0) {
        await loadTarget({
          kind: 'craft',
          editor: crafts[0].editor,
          name: crafts[0].name,
        });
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
    requestCamera('part', warning.part_uids[0]);
  }

  function isTargetSelected(target: RouteTarget): boolean {
    if (!activeRoute || activeRoute.kind !== target.kind) return false;
    if (target.kind === 'draft' && activeRoute.kind === 'draft') {
      return activeRoute.id === target.id;
    }
    if (target.kind === 'craft' && activeRoute.kind === 'craft') {
      return activeRoute.editor === target.editor && activeRoute.name === target.name;
    }
    return false;
  }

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
        if (
          inputType !== 'range' &&
          inputType !== 'checkbox' &&
          inputType !== 'radio' &&
          inputType !== 'button'
        ) {
          if (e.key === 'Escape') {
            vehicleMenuOpen = false;
            displayMenuOpen = false;
            target.blur();
          }
          return;
        }
      }
    }
    if (e.metaKey || e.ctrlKey || e.altKey) return;

    const key = e.key;
    if (key === 'Escape') {
      if (vehicleMenuOpen || displayMenuOpen) {
        vehicleMenuOpen = false;
        displayMenuOpen = false;
      } else if (windTunnel.enabled) {
        toggleWindTunnel(false);
      } else {
        selectedUid = null;
        activeWarningKey = null;
        highlightedUids = [];
      }
      return;
    }

    const low = key.toLowerCase();
    if (low === 't') {
      e.preventDefault();
      toggleWindTunnel();
      return;
    }

    if (low === 'r') {
      e.preventDefault();
      void handleReload();
      return;
    }

    if (windTunnel.enabled && Boolean(activeDoc?.aero_model)) {
      if (FLIGHT_KEY_CODES.has(e.code)) {
        e.preventDefault();
        heldFlightKeys.add(e.code);
        return;
      }
      if (e.code === 'Space') {
        e.preventDefault();
        if (document.activeElement instanceof HTMLElement) {
          document.activeElement.blur();
        }
        if (!e.repeat && aeroResult?.hasDualModeEngine) {
          windTunnel.afterburnerWet = !windTunnel.afterburnerWet;
        }
        return;
      }
    }

    switch (low) {
      case '1':
        requestCamera('iso');
        break;
      case '2':
        requestCamera('front');
        break;
      case '3':
        requestCamera('side');
        break;
      case '4':
        requestCamera('top');
        break;
      case '5':
        requestCamera('rear');
        break;
      case '6':
        requestCamera('left');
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
      case 'b':
        toggleAnimCategory('bay');
        break;
      case 'p':
        toggleAnimCategory('solar');
        break;
      case 'l':
        toggleAnimCategory('gear');
        break;
      case 'j':
        toggleAnimCategory('fairing');
        break;
    }
  }

  function handleKeyup(e: KeyboardEvent): void {
    if (FLIGHT_KEY_CODES.has(e.code)) {
      heldFlightKeys.delete(e.code);
    }
    if (e.code === 'Space' && windTunnel.enabled) {
      e.preventDefault();
    }
  }

  function handleWindowBlur(): void {
    heldFlightKeys.clear();
  }

  onMount(() => {
    const onPointerDownDoc = (e: PointerEvent): void => {
      const node = e.target as Node;
      if (vehicleMenuOpen && vehiclePopoverEl && !vehiclePopoverEl.contains(node)) {
        vehicleMenuOpen = false;
      }
      if (displayMenuOpen && displayPopoverEl && !displayPopoverEl.contains(node)) {
        displayMenuOpen = false;
      }
    };

    window.addEventListener('pointerdown', onPointerDownDoc);
    window.addEventListener('keydown', handleKeydown);
    window.addEventListener('keyup', handleKeyup);
    window.addEventListener('blur', handleWindowBlur);

    void fetchAeroBodies()
      .then((resp) => {
        aeroBodies = resp;
      })
      .catch(() => {
        // Wind Tunnel remains disabled if atmosphere tables are unavailable
      });

    void (async () => {
      try {
        await loadLists();
        const parsed = parseStudioLocation(window.location.search, window.location.hash);
        if (parsed) {
          await loadTarget(parsed);
        } else if (drafts.length > 0) {
          await loadTarget({ kind: 'draft', id: drafts[0].id });
        } else if (crafts.length > 0) {
          await loadTarget({
            kind: 'craft',
            editor: crafts[0].editor,
            name: crafts[0].name,
          });
        }
      } catch (err: unknown) {
        errorMsg = err instanceof Error ? err.message : 'Failed to connect to Mission Control API.';
      }
    })();

    return () => {
      docAbort?.abort();
      window.removeEventListener('pointerdown', onPointerDownDoc);
      window.removeEventListener('keydown', handleKeydown);
      window.removeEventListener('keyup', handleKeyup);
      window.removeEventListener('blur', handleWindowBlur);
    };
  });

  function openVehicleMenu(): void {
    vehicleMenuOpen = !vehicleMenuOpen;
    displayMenuOpen = false;
    if (vehicleMenuOpen) {
      requestAnimationFrame(() => vehicleSearchInputEl?.focus());
    }
  }

  const CAMERA_PRESETS: Array<{ id: CameraPreset; label: string }> = [
    { id: 'iso', label: 'Iso' },
    { id: 'front', label: 'Front' },
    { id: 'side', label: 'Side' },
    { id: 'top', label: 'Top' },
    { id: 'rear', label: 'Back' },
    { id: 'left', label: 'Left' },
  ];
</script>

<div class="flex flex-col flex-1 min-h-0 h-full overflow-hidden bg-background">
  <!-- Clean 50px Craft Studio Sub-bar -->
  <div
    class="h-[50px] shrink-0 border-b border-border bg-card px-5 flex items-center justify-between gap-4 relative z-30"
  >
    <!-- Left: Searchable Vehicle Switcher -->
    <div class="flex items-center gap-2 min-w-0">
      <div class="relative" bind:this={vehiclePopoverEl}>
        <button
          type="button"
          class="inline-flex items-center gap-2.5 h-[34px] px-3 rounded-md border text-[13.5px] font-medium cursor-pointer transition-colors max-w-[340px] {vehicleMenuOpen
            ? 'border-zinc-500 bg-secondary text-foreground'
            : 'border-border bg-background text-foreground hover:border-zinc-600 hover:bg-secondary'}"
          aria-expanded={vehicleMenuOpen}
          aria-haspopup="listbox"
          onclick={openVehicleMenu}
        >
          {#if activeDoc}
            <span
              class="tabular-mono text-[10.5px] font-medium uppercase tracking-wider px-1.5 py-0.5 rounded-sm border border-border bg-secondary text-muted-foreground shrink-0"
            >
              {activeDoc.kind === 'draft' ? 'DRAFT' : activeDoc.editor}
            </span>
            <span class="truncate">{activeDoc.name}</span>
          {:else if loadingDoc}
            <Loader2 class="w-3.5 h-3.5 animate-spin text-muted-foreground" />
            <span class="text-muted-foreground">Loading vehicle...</span>
          {:else}
            <span class="text-muted-foreground">Select Vehicle</span>
          {/if}
          <ChevronDown
            class="w-3.5 h-3.5 text-muted-foreground shrink-0 transition-transform {vehicleMenuOpen
              ? 'rotate-180'
              : ''}"
          />
        </button>

        {#if vehicleMenuOpen}
          <div
            class="absolute left-0 top-[calc(100%+8px)] w-[356px] rounded-md bg-popover border border-border shadow-2xl overflow-hidden z-50"
            role="listbox"
          >
            <div class="px-3 py-2.5 border-b border-border flex items-center gap-2">
              <Search class="w-3.5 h-3.5 text-zinc-500 shrink-0" />
              <input
                bind:this={vehicleSearchInputEl}
                type="text"
                bind:value={vehicleSearch}
                placeholder="Switch draft or saved craft..."
                autocomplete="off"
                class="w-full bg-transparent border-0 outline-none text-[13px] text-foreground placeholder:text-zinc-500"
              />
              {#if vehicleSearch}
                <button
                  type="button"
                  class="text-muted-foreground hover:text-foreground cursor-pointer"
                  onclick={() => (vehicleSearch = '')}
                  aria-label="Clear search"
                >
                  <X class="w-3.5 h-3.5" />
                </button>
              {/if}
              <button
                type="button"
                class="w-6 h-6 rounded-sm inline-flex items-center justify-center text-muted-foreground hover:text-foreground hover:bg-secondary cursor-pointer shrink-0 transition-colors"
                title="Refresh drafts and crafts (R)"
                onclick={() => void handleReload()}
                disabled={reloading}
              >
                <RefreshCw class="w-3.5 h-3.5 {reloading ? 'animate-spin' : ''}" />
              </button>
            </div>

            <!-- Monochrome Category Filter Tabs -->
            <div
              class="px-2 py-1.5 border-b border-border bg-background/50 grid grid-cols-4 gap-1"
              role="tablist"
              aria-label="Filter vehicle category"
            >
              {#each vehicleFilterTabs as tab (tab.id)}
                {@const active = vehicleFilter === tab.id}
                <button
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onclick={() => (vehicleFilter = tab.id)}
                  class="h-6 px-1.5 rounded-sm text-[11px] font-medium inline-flex items-center justify-center gap-1 cursor-pointer transition-colors {active
                    ? 'bg-secondary text-foreground border border-border'
                    : 'border border-transparent text-muted-foreground hover:text-foreground hover:bg-secondary/50'}"
                >
                  <span>{tab.label}</span>
                  <span
                    class="tabular-mono text-[10px] {active
                      ? 'text-muted-foreground'
                      : 'text-zinc-500'}"
                  >
                    {tab.count}
                  </span>
                </button>
              {/each}
            </div>

            <div class="max-h-[360px] overflow-y-auto p-1.5 space-y-2">
              {#if filteredDrafts.length > 0}
                <div>
                  <div
                    class="px-2.5 pt-1.5 pb-1 text-[10.5px] font-semibold uppercase tracking-wider text-zinc-500"
                  >
                    Design Drafts ({filteredDrafts.length})
                  </div>
                  {#each filteredDrafts as d (d.id)}
                    {@const selected = isTargetSelected({ kind: 'draft', id: d.id })}
                    <button
                      type="button"
                      class="w-full flex items-center justify-between gap-2.5 px-2.5 py-2 rounded-md text-left cursor-pointer transition-colors {selected
                        ? 'bg-secondary border border-border'
                        : 'border border-transparent hover:bg-secondary/60'}"
                      onclick={() => selectVehicle({ kind: 'draft', id: d.id })}
                    >
                      <div class="min-w-0 flex-1">
                        <div class="text-[13px] font-medium text-foreground truncate">
                          {d.name}
                        </div>
                        <div class="text-[11px] tabular-mono text-muted-foreground mt-0.5 truncate">
                          {d.mode.toUpperCase()} · {d.part_count} parts · {d.wet_mass_t.toFixed(1)} t
                        </div>
                      </div>
                      {#if selected}
                        <Check class="w-3.5 h-3.5 text-foreground shrink-0" />
                      {/if}
                    </button>
                  {/each}
                </div>
              {/if}

              {#if filteredCrafts.length > 0}
                <div>
                  <div
                    class="px-2.5 pt-1.5 pb-1 text-[10.5px] font-semibold uppercase tracking-wider text-zinc-500"
                  >
                    {vehicleFilter === 'vab'
                      ? 'VAB Crafts'
                      : vehicleFilter === 'sph'
                        ? 'SPH Crafts'
                        : 'Saved Crafts'} ({filteredCrafts.length})
                  </div>
                  {#each filteredCrafts as c (`${c.editor}/${c.name}`)}
                    {@const selected = isTargetSelected({
                      kind: 'craft',
                      editor: c.editor,
                      name: c.name,
                    })}
                    <button
                      type="button"
                      class="w-full flex items-center justify-between gap-2.5 px-2.5 py-2 rounded-md text-left cursor-pointer transition-colors {selected
                        ? 'bg-secondary border border-border'
                        : 'border border-transparent hover:bg-secondary/60'}"
                      onclick={() =>
                        selectVehicle({ kind: 'craft', editor: c.editor, name: c.name })}
                    >
                      <div class="min-w-0 flex-1">
                        <div class="text-[13px] font-medium text-foreground truncate">
                          {c.name}
                        </div>
                        <div class="text-[11px] tabular-mono text-muted-foreground mt-0.5">
                          {c.editor} · {formatRelativeTime(c.mtime)}
                        </div>
                      </div>
                      {#if selected}
                        <Check class="w-3.5 h-3.5 text-foreground shrink-0" />
                      {/if}
                    </button>
                  {/each}
                </div>
              {/if}

              {#if filteredDrafts.length === 0 && filteredCrafts.length === 0}
                <div class="p-4 text-center text-xs text-muted-foreground">
                  No matching {vehicleFilter === 'all'
                    ? 'drafts or saved crafts'
                    : vehicleFilter === 'drafts'
                      ? 'design drafts'
                      : `${vehicleFilter.toUpperCase()} crafts`}.
                </div>
              {/if}
            </div>
          </div>
        {/if}
      </div>
    </div>

    <!-- Right: Display Popover + Inspector Collapse -->
    <div class="flex items-center gap-2 shrink-0">
      <div class="relative" bind:this={displayPopoverEl}>
        <button
          type="button"
          class="h-[34px] px-3 rounded-md border text-[13px] font-medium inline-flex items-center gap-1.5 cursor-pointer transition-colors {displayMenuOpen
            ? 'border-zinc-500 bg-secondary text-foreground'
            : 'border-border bg-transparent text-foreground hover:bg-secondary'}"
          aria-expanded={displayMenuOpen}
          onclick={() => {
            displayMenuOpen = !displayMenuOpen;
            vehicleMenuOpen = false;
          }}
        >
          <span>Display</span>
          <ChevronDown
            class="w-3.5 h-3.5 text-muted-foreground transition-transform {displayMenuOpen
              ? 'rotate-180'
              : ''}"
          />
        </button>

        {#if displayMenuOpen}
          <div
            class="absolute right-0 top-[calc(100%+8px)] w-[290px] rounded-md bg-popover border border-border shadow-2xl overflow-hidden z-50"
          >
            <!-- Camera Presets -->
            <div class="p-3.5 border-b border-border/70">
              <div class="flex items-center justify-between mb-2">
                <span class="text-[10.5px] font-semibold uppercase tracking-wider text-zinc-500">
                  Camera Preset
                </span>
                <span class="tabular-mono text-[10px] uppercase text-zinc-500">
                  {activeCamPreset}
                </span>
              </div>
              <div class="grid grid-cols-3 gap-1.5">
                {#each CAMERA_PRESETS as cam (cam.id)}
                  <button
                    type="button"
                    class="h-7 rounded-sm border text-xs font-medium cursor-pointer transition-colors {activeCamPreset === cam.id
                      ? 'bg-primary text-primary-foreground border-primary'
                      : 'border-border bg-background text-muted-foreground hover:text-foreground hover:bg-secondary'}"
                    onclick={() => requestCamera(cam.id)}
                  >
                    {cam.label}
                  </button>
                {/each}
              </div>
              <div class="mt-2 grid grid-cols-2 gap-1.5">
                <button
                  type="button"
                  class="h-7 rounded-sm border border-border bg-background hover:bg-secondary text-xs text-muted-foreground hover:text-foreground cursor-pointer transition-colors"
                  onclick={() => requestCamera('com')}
                >
                  Focus CoM (0)
                </button>
                <button
                  type="button"
                  class="h-7 rounded-sm border text-xs cursor-pointer transition-colors {options.ortho
                    ? 'bg-secondary border-zinc-500 text-foreground font-medium'
                    : 'border-border bg-background text-muted-foreground hover:text-foreground hover:bg-secondary'}"
                  onclick={() => (options.ortho = !options.ortho)}
                >
                  {options.ortho ? 'Ortho: ON' : 'Ortho: OFF'}
                </button>
              </div>
            </div>

            <!-- Visual Toggles -->
            <div class="p-3.5 border-b border-border/70">
              <div class="text-[10.5px] font-semibold uppercase tracking-wider text-zinc-500 mb-2">
                Visual Layers
              </div>
              <div class="space-y-1">
                {#each [
                  { key: 'grid', label: 'Grid' },
                  { key: 'axes', label: 'Control Axes' },
                  { key: 'edges', label: 'Edges' },
                  { key: 'xray', label: 'X-Ray' },
                  { key: 'comCol', label: 'CoM & CoL' },
                ] as row (row.key)}
                  {@const on = options[row.key as keyof ViewportOptions]}
                  <button
                    type="button"
                    class="w-full flex items-center justify-between px-2 py-1.5 rounded-sm hover:bg-secondary cursor-pointer transition-colors"
                    onclick={() => {
                      const k = row.key as keyof ViewportOptions;
                      options[k] = !options[k];
                    }}
                  >
                    <span class="text-[13px] text-foreground">{row.label}</span>
                    <span
                      class="w-8 h-[18px] rounded-full border relative transition-colors shrink-0 {on
                        ? 'bg-primary border-primary'
                        : 'bg-zinc-800 border-zinc-700'}"
                    >
                      <span
                        class="absolute top-[2px] left-[2px] w-3 h-3 rounded-full transition-transform {on
                          ? 'translate-x-[14px] bg-primary-foreground'
                          : 'translate-x-0 bg-zinc-400'}"
                      ></span>
                    </span>
                  </button>
                {/each}
              </div>

              <!-- Exploded Callout Label Spread -->
              <div
                class="mt-2.5 pt-2.5 border-t border-border/60 px-2 transition-opacity {options.comCol
                  ? 'opacity-100'
                  : 'opacity-45'}"
              >
                <div class="flex items-center justify-between mb-1.5">
                  <label for="studio-label-spread" class="text-[12px] text-muted-foreground">
                    Label Spread
                  </label>
                  <button
                    type="button"
                    class="tabular-mono text-[11px] font-medium text-foreground hover:text-zinc-300 cursor-pointer transition-colors"
                    title="Click to reset to 100%"
                    onclick={() => (labelSpread = 1.0)}
                  >
                    {Math.round(labelSpread * 100)}%
                  </button>
                </div>
                <input
                  id="studio-label-spread"
                  type="range"
                  min="0"
                  max="2"
                  step="0.05"
                  bind:value={labelSpread}
                  class="w-full h-1.5 rounded-full bg-zinc-800 accent-zinc-100 cursor-pointer"
                />
              </div>
            </div>

            <!-- Dynamic Animations -->
            <div class="p-3.5">
              <div class="text-[10.5px] font-semibold uppercase tracking-wider text-zinc-500 mb-2">
                Animations
              </div>
              {#if availableCategories.length > 0}
                <div class="grid grid-cols-2 gap-1.5">
                  {#each availableCategories as cat (cat.category)}
                    <button
                      type="button"
                      class="h-7 px-2.5 rounded-sm border text-xs font-medium flex items-center justify-between cursor-pointer transition-colors {cat.active
                        ? 'bg-secondary border-zinc-500 text-foreground'
                        : 'border-border bg-background text-muted-foreground hover:text-foreground hover:bg-secondary'}"
                      onclick={() => toggleAnimCategory(cat.category)}
                    >
                      <span>{cat.shortLabel}</span>
                      <span
                        class="tabular-mono text-[10px] {cat.active
                          ? 'text-foreground'
                          : 'text-zinc-500'}"
                      >
                        {cat.active ? cat.openShort : cat.closeShort}
                      </span>
                    </button>
                  {/each}
                </div>
              {:else}
                <p class="text-xs text-muted-foreground">
                  No deployable animations on this vehicle.
                </p>
              {/if}
            </div>
          </div>
        {/if}
      </div>

      <button
        type="button"
        class="h-[34px] px-3 rounded-md border text-[13px] font-medium inline-flex items-center gap-1.5 cursor-pointer transition-colors {showInspector
          ? 'border-border bg-secondary text-foreground hover:bg-accent'
          : 'border-border bg-transparent text-muted-foreground hover:text-foreground hover:bg-secondary'}"
        title="Toggle Right Inspector"
        onclick={() => (showInspector = !showInspector)}
      >
        <PanelRight class="w-4 h-4" />
        <span class="hidden sm:inline">Inspector</span>
      </button>
    </div>
  </div>

  <!-- Error Banner (if any) -->
  {#if errorMsg}
    <div
      class="shrink-0 px-5 py-2 border-b border-[color:var(--status-danger-border)] bg-[color:var(--status-danger-bg)] text-red-300 text-xs flex items-center justify-between gap-3"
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

  <!-- Main 2-Pane Workspace -->
  <div class="flex-1 min-h-0 flex overflow-hidden bg-background">
    <!-- Left / Center Viewport -->
    <main class="flex-1 min-w-0 min-h-0 relative bg-background overflow-hidden">
      <div class="w-full h-full">
        <Viewport3D
          doc={activeDoc}
          visible={true}
          {selectedUid}
          {hoveredUid}
          {highlightedUids}
          {options}
          {labelSpread}
          {animState}
          {cameraRequest}
          {windTunnel}
          {aeroResult}
          {liveStick}
          onSelect={handleSelectPart}
          onHover={(uid) => (hoveredUid = uid)}
          onStatsChange={(stats) => (viewportStats = stats)}
          onAnimationsReady={(anims) => (partAnimations = anims)}
        />
      </div>

      {#if loadingDoc && !activeDoc}
        <div
          class="absolute inset-0 z-20 flex items-center justify-center bg-background/80 backdrop-blur-[1px]"
        >
          <div
            class="flex items-center gap-2.5 px-4 py-2 rounded-md bg-popover border border-border text-xs tabular-mono text-foreground"
          >
            <Loader2 class="w-4 h-4 animate-spin text-muted-foreground" />
            <span>Loading vehicle...</span>
          </div>
        </div>
      {/if}
    </main>

    <!-- Right Inspector (360px collapsible) -->
    {#if showInspector}
      <InspectorPanel
        doc={activeDoc}
        activeTab={inspectorTab}
        {activeWarningKey}
        {viewportStats}
        {aeroBodies}
        {windTunnel}
        {aeroResult}
        {liveStick}
        onTabChange={handleInspectorTabChange}
        onWarningClick={handleWarningClick}
        onUpdateWindTunnel={updateWindTunnel}
      />
    {/if}
  </div>
</div>
