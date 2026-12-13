<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import {
    Activity,
    Box,
    ChevronDown,
    Compass,
    Crosshair,
    Eye,
    FileText,
    Grid3x3,
    HelpCircle,
    Layers,
    PanelLeft,
    PanelRight,
    Play,
    RefreshCw,
    Sliders,
    Wind,
    X,
  } from 'lucide-svelte';
  import FlightReplayViewport from './components/FlightReplayViewport.svelte';
  import FlightSidebar from './components/FlightSidebar.svelte';
  import FlightTelemetryCharts from './components/FlightTelemetryCharts.svelte';
  import InspectorPanel, { type InspectorTab } from './components/InspectorPanel.svelte';
  import SidebarBrowser from './components/SidebarBrowser.svelte';
  import Viewport3D from './components/Viewport3D.svelte';
  import { evaluateAero } from './lib/aero';
  import {
    fetchAeroBodies,
    fetchCraft,
    fetchCrafts,
    fetchDraft,
    fetchDrafts,
    fetchFlight,
    fetchFlights,
    formatRouteHash,
    parseFlightLocation,
    parseRouteHash,
  } from './lib/api';
  import { ANIM_CATEGORY_META, ANIM_CATEGORY_ORDER } from './lib/theme';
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
    FlightDocument,
    FlightSummary,
    LiveStickInput,
    PartAnimOverride,
    PartAnimationsMap,
    RouteTarget,
    StudioWarning,
    ViewportOptions,
    ViewportStats,
    WindTunnelState,
  } from './lib/types';

  let studioMode = $state<'cad' | 'flights'>('cad');

  let drafts = $state<DraftSummary[]>([]);
  let crafts = $state<CraftSummary[]>([]);
  let flights = $state<FlightSummary[]>([]);
  let activeRoute = $state<RouteTarget | null>(null);
  let activeDoc = $state<ActiveDocument | null>(null);

  let activeFlightId = $state<string | null>(null);
  let activeFlight = $state<FlightDocument | null>(null);
  let loadingFlight = $state(false);
  let flightTime = $state(0);
  let flightPlaying = $state(false);
  let flightSpeed = $state(5);
  let showBiomeEvents = $state(false);

  let loadingDoc = $state(false);
  let reloading = $state(false);
  let errorMsg = $state<string | null>(null);

  let viewMode = $state<'3d' | '2d'>('3d');
  let inspectorTab = $state<InspectorTab>('part');
  let showSidebar = $state(true);
  let showInspector = $state(true);
  let showShortcuts = $state(false);
  let showDeployMenu = $state(false);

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
  let svg2dReloadSeq = $state(0);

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

  let camSeq = 0;
  let cameraRequest = $state<CameraRequest | null>(null);

  let docAbort: AbortController | null = null;
  let flightAbort: AbortController | null = null;

  const hasSvg2d = $derived(
    activeDoc?.kind === 'draft' && Boolean(activeDoc.svg2d_url),
  );
  const show2d = $derived(viewMode === '2d' && hasSvg2d);

  const aeroResult = $derived.by((): AeroResult | null => {
    const model = activeDoc?.aero_model;
    if (!model || !aeroBodies) return null;
    if (!windTunnel.enabled && inspectorTab !== 'aero') return null;
    return evaluateAero(model, aeroBodies, windTunnel, liveStick);
  });

  function toggleWindTunnel(next?: boolean): void {
    const want = next !== undefined ? next : !windTunnel.enabled;
    if (want && studioMode === 'flights') {
      toggleFlightMode(false);
    }
    if (want && !activeDoc) return;
    if (want) {
      if (document.activeElement instanceof HTMLElement) {
        document.activeElement.blur();
      }
      windTunnel.enabled = true;
      if (viewMode === '2d') viewMode = '3d';
      showInspector = true;
      inspectorTab = 'aero';
      showDeployMenu = false;
      liveStick = {
        pitch: windTunnel.trimPitch,
        roll: windTunnel.trimRoll,
        yaw: windTunnel.trimYaw,
      };
    } else {
      windTunnel.enabled = false;
      heldFlightKeys.clear();
      liveStick = {
        pitch: windTunnel.trimPitch,
        roll: windTunnel.trimRoll,
        yaw: windTunnel.trimYaw,
      };
    }
  }

  function toggleFlightMode(next?: boolean): void {
    const want = next !== undefined ? next : studioMode !== 'flights';
    if (want) {
      toggleWindTunnel(false);
      showDeployMenu = false;
      studioMode = 'flights';
      if (activeFlight) {
        window.history.replaceState(null, '', `/?flight=${encodeURIComponent(activeFlight.id)}`);
        document.title = `${activeFlight.meta.mission} · Flight Replay · OOPS Craft Studio`;
      } else {
        window.history.replaceState(null, '', '/?view=flights');
        document.title = 'Flight Replay · OOPS Craft Studio';
        if (flights.length > 0) {
          void loadFlight(flights[0].id);
        }
      }
    } else {
      flightPlaying = false;
      studioMode = 'cad';
      if (activeRoute) {
        window.history.replaceState(null, '', `/${formatRouteHash(activeRoute)}`);
        if (activeDoc) {
          document.title = `${activeDoc.name} · OOPS Craft Studio`;
        }
      } else if (drafts.length > 0) {
        navigateTo({ kind: 'draft', id: drafts[0].id }, true);
      } else if (crafts.length > 0) {
        navigateTo({ kind: 'craft', editor: crafts[0].editor, name: crafts[0].name }, true);
      } else {
        window.history.replaceState(null, '', '/');
        document.title = 'OOPS Craft Studio';
      }
    }
  }

  async function loadFlight(id: string): Promise<void> {
    flightAbort?.abort();
    const controller = new AbortController();
    flightAbort = controller;

    activeFlightId = id;
    flightPlaying = false;
    loadingFlight = true;
    errorMsg = null;

    try {
      const loaded = await fetchFlight(id, controller.signal);
      if (controller.signal.aborted) return;
      activeFlight = loaded;
      flightTime = loaded.samples.length > 0 ? loaded.samples[0].t : 0;
      window.history.replaceState(null, '', `/?flight=${encodeURIComponent(loaded.id)}`);
      document.title = `${loaded.meta.mission} · Flight Replay · OOPS Craft Studio`;
    } catch (err: unknown) {
      if (controller.signal.aborted) return;
      errorMsg = err instanceof Error ? err.message : 'Failed to load recorded flight.';
    } finally {
      if (!controller.signal.aborted) {
        loadingFlight = false;
      }
    }
  }

  function handleFlightTogglePlay(): void {
    if (!activeFlight || activeFlight.samples.length < 2) return;
    const t0 = activeFlight.samples[0].t;
    const t1 = activeFlight.samples[activeFlight.samples.length - 1].t;
    if (!flightPlaying && flightTime >= t1 - 0.05) {
      flightTime = t0;
    }
    flightPlaying = !flightPlaying;
  }

  function handleFlightSeek(t: number): void {
    if (!activeFlight || activeFlight.samples.length === 0) return;
    const t0 = activeFlight.samples[0].t;
    const t1 = activeFlight.samples[activeFlight.samples.length - 1].t;
    flightTime = Math.max(t0, Math.min(t1, t));
  }

  function handleChartScrub(t: number, pauseIfPlaying: boolean): void {
    if (pauseIfPlaying && flightPlaying) {
      flightPlaying = false;
    }
    handleFlightSeek(t);
  }

  // Smooth real-time playback loop when Flight Replay is playing
  $effect(() => {
    if (studioMode !== 'flights' || !flightPlaying || !activeFlight || activeFlight.samples.length < 2) {
      return;
    }
    const tEnd = activeFlight.samples[activeFlight.samples.length - 1].t;
    let raf = 0;
    let prevMs = performance.now();

    const tick = (now: number): void => {
      raf = requestAnimationFrame(tick);
      const dt = Math.min(0.1, Math.max(0, (now - prevMs) / 1000));
      prevMs = now;
      if (dt <= 0) return;
      const nextT = untrack(() => flightTime) + dt * flightSpeed;
      if (nextT >= tEnd) {
        flightTime = tEnd;
        flightPlaying = false;
      } else {
        flightTime = nextT;
      }
    };

    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  });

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
    if (!windTunnel.enabled || show2d) {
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

  interface CategorySummary {
    category: AnimCategory;
    shortLabel: string;
    openAction: string;
    closeAction: string;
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
        hotkey: meta.hotkey,
        count: list.length,
        active: activeCount > 0,
      });
    }
    return out;
  });

  const activeCategoryCount = $derived(
    availableCategories.filter((c) => c.active).length,
  );

  function toggleAnimCategory(category: AnimCategory): void {
    const summary = availableCategories.find((c) => c.category === category);
    if (!summary) return;
    const nextVal = summary.active ? 0 : 1;
    const nextOverrides: Record<string, PartAnimOverride> = {
      ...animState.partOverrides,
    };
    for (const [uid, anims] of Object.entries(partAnimations)) {
      for (const a of anims) {
        if (a.category === category) {
          delete nextOverrides[`${uid}::${a.id}`];
        }
      }
    }
    animState = {
      categoryTargets: { ...animState.categoryTargets, [category]: nextVal },
      partOverrides: nextOverrides,
    };
  }

  function setAllAnimations(val: number): void {
    const nextTargets: Partial<Record<AnimCategory, number>> = {};
    for (const c of availableCategories) {
      nextTargets[c.category] = val;
    }
    animState = {
      categoryTargets: nextTargets,
      partOverrides: {},
    };
  }

  function handleTogglePartAnim(partUid: string, animId: string, nextVal: number): void {
    animState = {
      categoryTargets: { ...animState.categoryTargets },
      partOverrides: {
        ...animState.partOverrides,
        [`${partUid}::${animId}`]: { target: nextVal, instant: false },
      },
    };
  }

  function handleScrubPartAnim(partUid: string, animId: string, val: number): void {
    animState = {
      categoryTargets: { ...animState.categoryTargets },
      partOverrides: {
        ...animState.partOverrides,
        [`${partUid}::${animId}`]: { target: val, instant: true },
      },
    };
  }

  function requestCamera(preset: CameraPreset, uid?: string | null): void {
    cameraRequest = { id: ++camSeq, preset, uid: uid ?? null };
  }

  async function loadLists(): Promise<void> {
    const [dList, cList, fList] = await Promise.all([
      fetchDrafts(),
      fetchCrafts(),
      fetchFlights().catch(() => [] as FlightSummary[]),
    ]);
    drafts = dList;
    crafts = cList;
    flights = fList;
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
      showDeployMenu = false;
      if (loaded.kind === 'craft' || !loaded.svg2d_url) {
        viewMode = '3d';
      }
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
    studioMode = 'cad';
    flightPlaying = false;
    const nextHash = formatRouteHash(target);
    if (replace) {
      window.history.replaceState(null, '', `/${nextHash}`);
      void loadTarget(target);
      return;
    }
    if (window.location.search) {
      window.history.replaceState(null, '', `/${nextHash}`);
      void loadTarget(target);
    } else if (window.location.hash !== nextHash) {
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
      if (studioMode === 'flights') {
        if (activeFlightId && flights.some((f) => f.id === activeFlightId)) {
          await loadFlight(activeFlightId);
        } else if (flights.length > 0) {
          await loadFlight(flights[0].id);
        } else {
          activeFlightId = null;
          activeFlight = null;
        }
      } else if (activeRoute) {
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
          return;
        }
      }
    }
    if (e.metaKey || e.ctrlKey || e.altKey) return;

    const key = e.key;
    if (key === '?') {
      e.preventDefault();
      showShortcuts = !showShortcuts;
      return;
    }
    if (key === 'Escape') {
      if (showShortcuts || showDeployMenu) {
        showShortcuts = false;
        showDeployMenu = false;
      } else if (studioMode === 'flights') {
        toggleFlightMode(false);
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
    if (low === 'f' && !e.shiftKey) {
      e.preventDefault();
      toggleFlightMode();
      return;
    }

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

    if (studioMode === 'flights') {
      if (e.code === 'Space') {
        e.preventDefault();
        if (document.activeElement instanceof HTMLElement) {
          document.activeElement.blur();
        }
        handleFlightTogglePlay();
        return;
      }
      if (key === 'ArrowLeft' || key === 'ArrowRight') {
        e.preventDefault();
        const step = e.shiftKey ? 1 : 10;
        handleFlightSeek(flightTime + (key === 'ArrowRight' ? step : -step));
        return;
      }
      return;
    }

    if (windTunnel.enabled && Boolean(activeDoc?.aero_model) && !show2d) {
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

    if (show2d) return;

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
    if (e.code === 'Space' && windTunnel.enabled && !show2d) {
      e.preventDefault();
    }
  }

  function handleWindowBlur(): void {
    heldFlightKeys.clear();
  }

  onMount(() => {
    const onHashChange = (): void => {
      const flightIntent = parseFlightLocation('', window.location.hash);
      if (flightIntent) {
        studioMode = 'flights';
        if (flightIntent.id) {
          void loadFlight(flightIntent.id);
        } else if (flights.length > 0 && !activeFlight) {
          void loadFlight(flights[0].id);
        }
        return;
      }
      const parsed = parseRouteHash(window.location.hash);
      if (parsed) {
        studioMode = 'cad';
        flightPlaying = false;
        void loadTarget(parsed);
      }
    };

    window.addEventListener('hashchange', onHashChange);
    window.addEventListener('keydown', handleKeydown);
    window.addEventListener('keyup', handleKeyup);
    window.addEventListener('blur', handleWindowBlur);

    void fetchAeroBodies()
      .then((res) => {
        aeroBodies = res;
      })
      .catch(() => {
        // Non-fatal: Wind Tunnel panel will indicate missing bodies if unreachable
      });

    void (async () => {
      try {
        await loadLists();
        const flightIntent = parseFlightLocation(window.location.search, window.location.hash);
        if (flightIntent) {
          studioMode = 'flights';
          document.title = 'Flight Replay · OOPS Craft Studio';
          if (flightIntent.id) {
            await loadFlight(flightIntent.id);
          } else if (flights.length > 0) {
            await loadFlight(flights[0].id);
          }
          return;
        }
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
      flightAbort?.abort();
      heldFlightKeys.clear();
      window.removeEventListener('hashchange', onHashChange);
      window.removeEventListener('keydown', handleKeydown);
      window.removeEventListener('keyup', handleKeyup);
      window.removeEventListener('blur', handleWindowBlur);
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
    { key: 'F', desc: 'Enter / Exit 3D Flight Replay mode' },
    { key: 'T', desc: 'Enter / Exit 3D Wind Tunnel & Aero Lab' },
    { key: 'Space', desc: 'Flight Replay: Play/Pause | Wind Tunnel: Afterburner' },
    { key: '← / →', desc: 'Flight Replay: Step -10s / +10s (Shift: ±1s)' },
    { key: 'W / S', desc: 'Wind Tunnel: Pitch Down / Pitch Up' },
    { key: 'A / D', desc: 'Wind Tunnel: Yaw Left / Yaw Right (CAD: A = Axes)' },
    { key: 'Q / E', desc: 'Wind Tunnel: Roll Left / Roll Right (CAD: E = Edges)' },
    { key: '1 – 6', desc: 'Iso / Top / Side / Front / Rear / Bottom view' },
    { key: '0', desc: 'Focus camera on Wet CoM' },
    { key: 'Shift+F', desc: 'Focus camera on selected part (or double-click)' },
    { key: 'O', desc: 'Toggle Perspective / Orthographic camera' },
    { key: 'E', desc: 'Toggle CAD technical edges (normal mode)' },
    { key: 'X', desc: 'Toggle X-Ray fairing, bay & outer hull translucency' },
    { key: 'C', desc: 'Toggle 3D Wet/Dry CoM & CoL markers' },
    { key: 'A', desc: 'Toggle Control Surface Axes color overlay (normal mode)' },
    { key: 'G', desc: 'Toggle runway / pad datum grid' },
    { key: 'B', desc: 'Open / close Cargo & Service Bays' },
    { key: 'P', desc: 'Deploy / retract Solar Panels' },
    { key: 'L', desc: 'Extend / retract Landing Gear & Legs' },
    { key: 'J', desc: 'Jettison / restore Procedural Fairings' },
    { key: 'R', desc: 'Reload flights, crafts, drafts & active view from disk' },
    { key: 'Esc', desc: 'Exit Flight Replay / Wind Tunnel / clear selection' },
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

      {#if studioMode === 'flights'}
        {#if activeFlight}
          <div class="h-4 w-px bg-base-content/15 hidden sm:block"></div>
          <div class="flex items-center gap-1.5 min-w-0">
            <span
              class="badge badge-xs font-mono uppercase shrink-0 {activeFlight.meta.kind === 'rocket'
                ? 'badge-accent'
                : 'badge-secondary'}"
            >
              {activeFlight.meta.kind}
            </span>
            <span class="text-xs font-medium truncate max-w-[180px] lg:max-w-[260px]">
              {activeFlight.meta.mission}
            </span>
            <span class="text-[11px] font-mono text-base-content/50 hidden xl:inline">
              {activeFlight.meta.vessel} · {activeFlight.meta.body}
            </span>
          </div>
        {/if}
      {:else if activeDoc}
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

      {#if studioMode === 'cad' && hasSvg2d}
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
            onclick={() => {
              toggleWindTunnel(false);
              viewMode = '2d';
            }}
          >
            <FileText class="w-3.5 h-3.5" />
            <span>2D Blueprint</span>
          </button>
        </div>
      {/if}
    </div>

    <!-- Center: Camera Presets & Visual Toggles (CAD 3D View only) -->
    {#if studioMode === 'cad' && !show2d}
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
            title="Toggle X-Ray fairing, bay & outer hull (X)"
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

        <!-- Deploy / Open Animation Controls (only categories present on active craft) -->
        {#if availableCategories.length > 0}
          {#if availableCategories.length <= 4}
            <div class="join bg-base-300/70 p-0.5 rounded-md border border-base-content/10">
              {#each availableCategories as cat (cat.category)}
                <button
                  type="button"
                  class="btn btn-xs join-item gap-1 px-2 font-mono text-[11px] {cat.active
                    ? cat.category === 'fairing'
                      ? 'btn-warning'
                      : 'btn-success'
                    : 'btn-ghost text-base-content/70'}"
                  title="{cat.active ? cat.closeAction : cat.openAction} {cat.shortLabel}{cat.hotkey
                    ? ` (${cat.hotkey})`
                    : ''}"
                  onclick={() => toggleAnimCategory(cat.category)}
                >
                  <span>{cat.shortLabel}</span>
                  {#if cat.count > 1}
                    <span class="text-[9px] opacity-75">{cat.count}</span>
                  {/if}
                </button>
              {/each}
              {#if availableCategories.length >= 2}
                <button
                  type="button"
                  class="btn btn-xs join-item px-1.5 {showDeployMenu
                    ? 'btn-primary'
                    : 'btn-ghost text-base-content/60'}"
                  title="Deploy / Stow all mechanisms"
                  aria-label="Open deploy menu"
                  onclick={() => {
                    showDeployMenu = !showDeployMenu;
                    if (showDeployMenu) showShortcuts = false;
                  }}
                >
                  <ChevronDown class="w-3 h-3" />
                </button>
              {/if}
            </div>
          {:else}
            <button
              type="button"
              class="btn btn-xs gap-1.5 px-2.5 border border-base-content/10 {showDeployMenu ||
              activeCategoryCount > 0
                ? 'btn-primary'
                : 'bg-base-300/70 btn-ghost text-base-content/80'}"
              title="Open Deploy & Actuation menu"
              onclick={() => {
                showDeployMenu = !showDeployMenu;
                if (showDeployMenu) showShortcuts = false;
              }}
            >
              <Play class="w-3 h-3" />
              <span>Deploy</span>
              <span class="font-mono text-[10px] opacity-80">
                {activeCategoryCount}/{availableCategories.length}
              </span>
              <ChevronDown class="w-3 h-3 opacity-75" />
            </button>
          {/if}
        {/if}
      </div>
    {/if}

    <!-- Right: Flight Replay, Wind Tunnel, Reload, Shortcuts, Inspector Toggle -->
    <div class="flex items-center gap-1.5 shrink-0">
      <button
        type="button"
        class="btn btn-xs gap-1.5 px-2.5 font-medium transition-all {studioMode === 'flights'
          ? 'btn-secondary shadow-[0_0_12px_rgba(125,207,255,0.4)]'
          : 'btn-secondary btn-outline'}"
        title="Enter / Exit 3D Flight Replay (F)"
        onclick={() => toggleFlightMode()}
      >
        <Activity class="w-3.5 h-3.5" />
        <span class="hidden sm:inline">Flights</span>
        {#if flights.length > 0}
          <span class="font-mono text-[10px] opacity-80">{flights.length}</span>
        {/if}
        <kbd class="kbd kbd-xs font-mono opacity-75 hidden md:inline">F</kbd>
      </button>

      {#if activeDoc || studioMode === 'flights'}
        <button
          type="button"
          class="btn btn-xs gap-1.5 px-2.5 font-medium transition-all {studioMode === 'cad' &&
          windTunnel.enabled
            ? 'btn-info shadow-[0_0_12px_rgba(125,207,255,0.45)]'
            : 'btn-primary btn-outline'}"
          title="Enter / Exit 3D Wind Tunnel & Aero Lab (T)"
          onclick={() => toggleWindTunnel()}
        >
          <Wind class="w-3.5 h-3.5" />
          <span class="hidden sm:inline">Wind Tunnel</span>
          <kbd class="kbd kbd-xs font-mono opacity-75 hidden md:inline">T</kbd>
        </button>
      {/if}

      <button
        type="button"
        class="btn btn-ghost btn-xs gap-1 text-base-content/75 hover:text-primary"
        title="Reload flights, drafts, crafts & active view (R)"
        onclick={() => void handleReload()}
        disabled={reloading || loadingDoc || loadingFlight}
      >
        <RefreshCw
          class="w-3.5 h-3.5 {reloading || loadingDoc || loadingFlight ? 'animate-spin' : ''}"
        />
        <span class="hidden sm:inline">Reload</span>
      </button>

      <button
        type="button"
        class="btn btn-ghost btn-xs btn-square {showShortcuts
          ? 'text-primary'
          : 'text-base-content/65'}"
        title="Keyboard shortcuts (?)"
        onclick={() => {
          showShortcuts = !showShortcuts;
          if (showShortcuts) showDeployMenu = false;
        }}
      >
        <HelpCircle class="w-4 h-4" />
      </button>

      {#if studioMode === 'cad'}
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
      {/if}
    </div>
  </header>

  <!-- Compact Secondary Toolbar on narrower screens (CAD 3D view) -->
  {#if studioMode === 'cad' && !show2d}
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
        {#if availableCategories.length > 0}
          <button
            type="button"
            class="btn btn-xs join-item text-[10px] gap-1 {showDeployMenu || activeCategoryCount > 0
              ? 'btn-success'
              : 'btn-ghost'}"
            onclick={() => {
              showDeployMenu = !showDeployMenu;
              if (showDeployMenu) showShortcuts = false;
            }}
          >
            <span>Deploy</span>
            <span class="font-mono opacity-80">
              {activeCategoryCount}/{availableCategories.length}
            </span>
          </button>
        {/if}
      </div>
    </div>
  {/if}

  <!-- Main Workspace -->
  <div class="flex-1 flex min-h-0 overflow-hidden relative">
    {#if studioMode === 'flights'}
      {#if showSidebar}
        <FlightSidebar
          {flights}
          {activeFlightId}
          {activeFlight}
          currentTime={flightTime}
          {showBiomeEvents}
          {reloading}
          onSelectFlight={(id) => void loadFlight(id)}
          onReload={() => void handleReload()}
          onSeek={handleFlightSeek}
          onToggleBiomeEvents={() => (showBiomeEvents = !showBiomeEvents)}
        />
      {/if}

      <main class="flex-1 flex flex-col relative min-w-0 min-h-0 bg-base-300 overflow-hidden">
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

        <div class="flex-1 min-h-0">
          <FlightReplayViewport
            flight={activeFlight}
            currentTime={flightTime}
            playing={flightPlaying}
            playbackSpeed={flightSpeed}
            {showBiomeEvents}
            loading={loadingFlight}
            onSeek={handleFlightSeek}
            onTogglePlay={handleFlightTogglePlay}
            onSpeedChange={(s) => (flightSpeed = s)}
            onToggleBiomeEvents={() => (showBiomeEvents = !showBiomeEvents)}
          />
        </div>

        <FlightTelemetryCharts
          flight={activeFlight}
          currentTime={flightTime}
          playing={flightPlaying}
          {showBiomeEvents}
          onScrub={handleChartScrub}
        />
      </main>
    {:else}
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
            {animState}
            {cameraRequest}
            {windTunnel}
            {aeroResult}
            {liveStick}
            onSelect={handleSelectPart}
            onHover={(uid) => (hoveredUid = uid)}
            onStatsChange={(s) => (viewportStats = s)}
            onAnimationsReady={(anims) => (partAnimations = anims)}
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
          activeTab={inspectorTab}
          {selectedUid}
          {hoveredUid}
          {activeWarningKey}
          {viewportStats}
          {partAnimations}
          {animState}
          {aeroBodies}
          {windTunnel}
          {aeroResult}
          {liveStick}
          onTabChange={(t) => (inspectorTab = t)}
          onFocusPart={handleFocusPart}
          onWarningClick={handleWarningClick}
          onTogglePartAnim={handleTogglePartAnim}
          onScrubPartAnim={handleScrubPartAnim}
          onToggleWindTunnel={() => toggleWindTunnel()}
          onUpdateWindTunnel={updateWindTunnel}
        />
      {/if}
    {/if}

    <!-- Deploy / Actuation Popover -->
    {#if showDeployMenu && studioMode === 'cad' && !show2d && availableCategories.length > 0}
      <div
        class="absolute top-3 left-1/2 -translate-x-1/2 z-40 w-72 rounded-lg bg-base-100/95 border border-base-content/15 shadow-2xl backdrop-blur-md p-3 space-y-2.5"
      >
        <div class="flex items-center justify-between border-b border-base-content/10 pb-1.5">
          <div class="flex items-center gap-1.5">
            <Play class="w-3.5 h-3.5 text-primary" />
            <span class="text-xs font-semibold">Deploy & Actuation</span>
          </div>
          <button
            type="button"
            class="btn btn-ghost btn-xs btn-square"
            onclick={() => (showDeployMenu = false)}
            aria-label="Close deploy menu"
          >
            <X class="w-3.5 h-3.5" />
          </button>
        </div>

        <div class="space-y-1.5">
          {#each availableCategories as cat (cat.category)}
            <div class="flex items-center justify-between gap-2 text-xs">
              <div class="flex items-center gap-1.5 min-w-0">
                <span class="font-medium truncate">{cat.shortLabel}</span>
                <span class="badge badge-xs badge-ghost font-mono text-[10px] opacity-75">
                  {cat.count}
                </span>
                {#if cat.hotkey}
                  <kbd class="kbd kbd-xs font-mono opacity-65">{cat.hotkey}</kbd>
                {/if}
              </div>
              <button
                type="button"
                class="btn btn-xs font-mono min-w-[74px] {cat.active
                  ? cat.category === 'fairing'
                    ? 'btn-warning'
                    : 'btn-success'
                  : 'btn-outline border-base-content/20 text-base-content/80'}"
                onclick={() => toggleAnimCategory(cat.category)}
              >
                {cat.active ? cat.closeAction : cat.openAction}
              </button>
            </div>
          {/each}
        </div>

        <div class="pt-1.5 border-t border-base-content/10 flex items-center gap-2">
          <button
            type="button"
            class="btn btn-xs btn-primary flex-1"
            onclick={() => setAllAnimations(1)}
          >
            Deploy All
          </button>
          <button
            type="button"
            class="btn btn-xs btn-ghost border border-base-content/15 flex-1"
            onclick={() => setAllAnimations(0)}
          >
            Stow All
          </button>
        </div>
      </div>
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
