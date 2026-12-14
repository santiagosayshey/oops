<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import * as THREE from 'three';
  import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
  import { Loader2, Maximize2, PanelLeftOpen } from 'lucide-svelte';
  import { fetchTerrain } from './api';
  import {
    formatAltCompact,
    formatMissionTime,
    interpolateSample,
    interpolateSampleByUT,
  } from './flight';
  import {
    bodyPositionAtUT,
    buildLandingPatchGeometry,
    buildPlanetTerrainGeometry,
    computeApPeMeters,
    geodeticToBodyMeters,
    hasValidKepler,
    keplerToBodyMeters,
    latLonAltToLocalKm,
    meanAnomalyToTrueAnomaly,
    sampleKeplerArcBetween,
    sampleKeplerConicMeters,
    sampleTerrainAltM,
    sampleToBodyMeters,
  } from './orbital';
  import type {
    BodyCatalogEntry,
    FlightDisplayOptions,
    FlightDocument,
    FlightOverlayEntry,
    FlightPhase,
    FlightSample,
    FlightViewMode,
    TerrainPayload,
  } from './types';

  interface Props {
    flight: FlightDocument | null;
    viewMode: Exclude<FlightViewMode, 'tactical'>;
    focusBody: string;
    activePhase: FlightPhase | null;
    currentTime: number;
    display: FlightDisplayOptions;
    overlays: FlightOverlayEntry[];
    bodiesCatalog: Record<string, BodyCatalogEntry>;
    scannedBodies: string[];
    sidebarCollapsed: boolean;
    loading?: boolean;
    resetCamTrigger?: number;
    onSelectBody: (body: string) => void;
    onToggleOverlay: (id: string) => void;
    onSeek: (t: number) => void;
    onExpandSidebar: () => void;
  }

  let {
    flight,
    viewMode,
    focusBody,
    activePhase,
    currentTime,
    display,
    overlays,
    bodiesCatalog,
    scannedBodies,
    sidebarCollapsed,
    loading = false,
    resetCamTrigger = 0,
    onSelectBody,
    onToggleOverlay,
    onSeek,
    onExpandSidebar,
  }: Props = $props();

  const WORLD_PLANET_R = 10.0;

  let containerEl: HTMLDivElement | undefined;
  let canvasEl: HTMLCanvasElement | undefined;

  let terrain = $state<TerrainPayload | null>(null);
  let loadingTerrain = $state(false);
  let terrainError = $state<string | null>(null);

  interface ProjectedPin {
    id: string;
    label: string;
    sublabel?: string;
    color: string;
    x: number;
    y: number;
    visible: boolean;
    seekTime?: number;
  }

  let projectedPins = $state<ProjectedPin[]>([]);

  const samples = $derived(flight?.samples ?? []);
  const liveSample = $derived.by((): FlightSample | null => {
    if (samples.length === 0) return null;
    return interpolateSample(samples, currentTime);
  });

  const liveUT = $derived(liveSample?.ut ?? flight?.meta.ut_start ?? 0);

  // Determine the bodies relevant to preview in the quick pill selector
  const quickBodies = $derived.by((): string[] => {
    const set = new Set<string>();
    if (focusBody) set.add(focusBody);
    for (const b of flight?.bodies ?? []) set.add(b);
    for (const b of scannedBodies) set.add(b);
    const ordered = ['Kerbin', 'Mun', 'Minmus', 'Duna', 'Ike', 'Eve', 'Jool'];
    const out: string[] = [];
    for (const b of ordered) {
      if (set.has(b)) {
        out.push(b);
        set.delete(b);
      }
    }
    for (const b of set) {
      if (b !== 'Sun') out.push(b);
    }
    return out;
  });

  // Load SCANsat terrain whenever focusBody changes
  $effect(() => {
    const body = focusBody || 'Kerbin';
    let cancelled = false;
    loadingTerrain = true;
    terrainError = null;
    fetchTerrain(body)
      .then((payload) => {
        if (cancelled) return;
        terrain = payload;
        loadingTerrain = false;
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        terrainError = err instanceof Error ? err.message : 'Failed to load terrain';
        loadingTerrain = false;
      });
    return () => {
      cancelled = true;
    };
  });

  // Three.js runtime (imperative)
  let renderer: THREE.WebGLRenderer | null = null;
  let scene: THREE.Scene | null = null;
  let camera: THREE.PerspectiveCamera | null = null;
  let controls: OrbitControls | null = null;
  let rafId = 0;

  let rootGroup: THREE.Group | null = null;
  let dynamicGroup: THREE.Group | null = null;

  // Dynamic references updated at 60fps when scrubbing
  interface PinAnchor {
    id: string;
    label: string;
    sublabel?: string;
    color: string;
    worldPos: THREE.Vector3;
    seekTime?: number;
  }

  let staticAnchors: PinAnchor[] = [];
  let dynamicAnchors: PinAnchor[] = [];

  let craftMarker: THREE.Group | null = null;
  let velArrow: THREE.ArrowHelper | null = null;
  let burnArrow: THREE.ArrowHelper | null = null;
  let targetMarker: THREE.Mesh | null = null;
  let targetRingLine: THREE.Line | null = null;
  let osculatingRingLine: THREE.Line | null = null;
  let overlayMarkers = new Map<string, THREE.Mesh>();
  let systemBodyGroups = new Map<string, { group: THREE.Group; entry: BodyCatalogEntry }>();

  // Scene scale metadata cached during scene rebuild
  let sceneScaleFactor = 1; // meters -> world units (for orbital & transfer)
  let transferParentBody = $state('Kerbin');
  let landingCenterLat = 0;
  let landingCenterLon = -42.0; // Minmus Flats default for terrain preview
  let landingRadiusM = 60_000;
  let lastCameraKey = '';

  function disposeObject3D(obj: THREE.Object3D): void {
    obj.traverse((child) => {
      const mesh = child as THREE.Mesh;
      if (mesh.geometry) {
        mesh.geometry.dispose();
      }
      const mat = mesh.material;
      if (Array.isArray(mat)) {
        for (const m of mat) m.dispose();
      } else if (mat) {
        mat.dispose();
      }
    });
  }

  function clearGroup(grp: THREE.Group | null): void {
    if (!grp) return;
    while (grp.children.length > 0) {
      const child = grp.children[0];
      grp.remove(child);
      disposeObject3D(child);
    }
  }

  function makeCircleGeometry(radius: number, segments = 128, plane: 'xz' | 'xy' = 'xz'): THREE.BufferGeometry {
    const pts: number[] = [];
    for (let i = 0; i <= segments; i++) {
      const a = (i / segments) * Math.PI * 2;
      if (plane === 'xz') {
        pts.push(radius * Math.cos(a), 0, -radius * Math.sin(a));
      } else {
        pts.push(radius * Math.cos(a), radius * Math.sin(a), 0);
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
    return g;
  }

  function makeCraftGlyph(colorHex: string, scale = 0.35): THREE.Group {
    const g = new THREE.Group();
    const mat = new THREE.MeshBasicMaterial({ color: colorHex });
    const core = new THREE.Mesh(new THREE.OctahedronGeometry(scale, 0), mat);
    g.add(core);
    const ring = new THREE.LineLoop(
      makeCircleGeometry(scale * 1.9, 32, 'xz'),
      new THREE.LineBasicMaterial({ color: colorHex, transparent: true, opacity: 0.7 }),
    );
    g.add(ring);
    return g;
  }

  function filterPhaseSamples(doc: FlightDocument): FlightSample[] {
    if (!activePhase || doc.id !== flight?.id) return doc.samples;
    const i0 = Math.max(0, activePhase.sample_start);
    const i1 = Math.min(doc.samples.length - 1, activePhase.sample_end);
    if (i1 < i0) return doc.samples;
    return doc.samples.slice(i0, i1 + 1);
  }

  function getBodySamples(doc: FlightDocument, bodyName: string): FlightSample[] {
    const pool = filterPhaseSamples(doc);
    const low = bodyName.toLowerCase();
    const matched = pool.filter((s) => (s.body || doc.meta.body || 'Kerbin').toLowerCase() === low);
    return matched;
  }

  function buildGraticuleGroup(radius: number): THREE.Group {
    const g = new THREE.Group();
    const lineMat = new THREE.LineBasicMaterial({
      color: 0x71717a,
      transparent: true,
      opacity: 0.22,
    });
    const eqMat = new THREE.LineBasicMaterial({
      color: 0xa1a1aa,
      transparent: true,
      opacity: 0.45,
    });

    // Latitude parallels every 30 deg
    for (const latDeg of [-60, -30, 0, 30, 60]) {
      const lat = (latDeg * Math.PI) / 180;
      const r = radius * Math.cos(lat);
      const y = radius * Math.sin(lat);
      const line = new THREE.Line(makeCircleGeometry(r, 96, 'xz'), latDeg === 0 ? eqMat : lineMat);
      line.position.y = y;
      g.add(line);
    }

    // Longitude meridians every 30 deg
    for (let lonDeg = 0; lonDeg < 180; lonDeg += 30) {
      const pts: number[] = [];
      const lon = (lonDeg * Math.PI) / 180;
      for (let i = 0; i <= 72; i++) {
        const theta = (i / 72) * Math.PI * 2;
        const x = radius * Math.cos(theta) * Math.cos(lon);
        const y = radius * Math.sin(theta);
        const z = -radius * Math.cos(theta) * Math.sin(lon);
        pts.push(x, y, z);
      }
      const geom = new THREE.BufferGeometry();
      geom.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
      g.add(new THREE.Line(geom, lineMat));
    }
    return g;
  }

  function buildEquatorialGrid(innerR: number, outerR: number): THREE.Group {
    const g = new THREE.Group();
    const mat = new THREE.LineBasicMaterial({
      color: 0x3f3f46,
      transparent: true,
      opacity: 0.35,
    });
    const steps = 4;
    for (let i = 1; i <= steps; i++) {
      const r = innerR + ((outerR - innerR) * i) / steps;
      g.add(new THREE.Line(makeCircleGeometry(r, 96, 'xz'), mat));
    }
    // 8 radial ticks
    const radialPts: number[] = [];
    for (let i = 0; i < 8; i++) {
      const a = (i / 8) * Math.PI * 2;
      radialPts.push(innerR * Math.cos(a), 0, -innerR * Math.sin(a));
      radialPts.push(outerR * Math.cos(a), 0, -outerR * Math.sin(a));
    }
    const rg = new THREE.BufferGeometry();
    rg.setAttribute('position', new THREE.Float32BufferAttribute(radialPts, 3));
    g.add(new THREE.LineSegments(rg, mat));
    return g;
  }

  function buildTrackLinesForBody(
    bodySamples: FlightSample[],
    radiusM: number,
    scale: number,
    baseColor: string,
    isOverlay: boolean,
  ): THREE.Group {
    const grp = new THREE.Group();
    if (bodySamples.length < 2) return grp;

    const normalPts: number[] = [];
    const burnPts: number[] = [];

    for (let i = 0; i < bodySamples.length - 1; i++) {
      const a = bodySamples[i];
      const b = bodySamples[i + 1];
      const isBurn =
        display.showBurnSegments &&
        !isOverlay &&
        (a.thr > 0.02 || (a.thrust_kn ?? 0) > 0.1);

      let segPts: Array<[number, number, number]>;
      if (hasValidKepler(a) && !isBurn && Math.abs(b.t - a.t) > 3) {
        segPts = sampleKeplerArcBetween(a, b, 24);
      } else {
        segPts = [sampleToBodyMeters(a, radiusM), sampleToBodyMeters(b, radiusM)];
      }

      const target = isBurn ? burnPts : normalPts;
      for (let k = 0; k < segPts.length - 1; k++) {
        const p0 = segPts[k];
        const p1 = segPts[k + 1];
        target.push(
          p0[0] * scale,
          p0[1] * scale,
          p0[2] * scale,
          p1[0] * scale,
          p1[1] * scale,
          p1[2] * scale,
        );
      }
    }

    if (normalPts.length > 0) {
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.Float32BufferAttribute(normalPts, 3));
      const mat = new THREE.LineBasicMaterial({
        color: baseColor,
        transparent: isOverlay,
        opacity: isOverlay ? 0.85 : 0.92,
      });
      grp.add(new THREE.LineSegments(g, mat));
    }

    if (burnPts.length > 0) {
      const bg = new THREE.BufferGeometry();
      bg.setAttribute('position', new THREE.Float32BufferAttribute(burnPts, 3));
      const bmat = new THREE.LineBasicMaterial({
        color: 0xfde68a,
      });
      grp.add(new THREE.LineSegments(bg, bmat));
    }

    return grp;
  }

  function resetCameraForMode(): void {
    if (!camera || !controls) return;
    if (viewMode === 'orbital') {
      camera.position.set(22, 14, 24);
      controls.target.set(0, 0, 0);
      controls.minDistance = WORLD_PLANET_R * 1.15;
      controls.maxDistance = 260;
    } else if (viewMode === 'transfer') {
      camera.position.set(22, 26, 30);
      controls.target.set(0, 0, 0);
      controls.minDistance = 2;
      controls.maxDistance = 300;
    } else {
      camera.position.set(18, 14, 22);
      controls.target.set(0, 1.5, 0);
      controls.minDistance = 0.5;
      controls.maxDistance = 160;
    }
    controls.update();
  }

  function rebuildScene(): void {
    if (!scene || !rootGroup || !dynamicGroup) return;
    clearGroup(rootGroup);
    clearGroup(dynamicGroup);
    staticAnchors = [];
    dynamicAnchors = [];
    craftMarker = null;
    velArrow = null;
    burnArrow = null;
    targetMarker = null;
    targetRingLine = null;
    osculatingRingLine = null;
    overlayMarkers.clear();
    systemBodyGroups.clear();

    if (viewMode === 'orbital') {
      buildOrbitalScene();
    } else if (viewMode === 'transfer') {
      buildTransferScene();
    } else {
      buildLandingScene();
    }

    const camKey = `${viewMode}:${focusBody}:${flight?.id ?? 'none'}:${activePhase?.id ?? 'all'}`;
    if (camKey !== lastCameraKey) {
      lastCameraKey = camKey;
      resetCameraForMode();
    }

    updateDynamicFrame();
  }

  function buildOrbitalScene(): void {
    if (!rootGroup || !dynamicGroup) return;
    const tData: TerrainPayload = terrain ?? {
      body: focusBody || 'Kerbin',
      radius_m: bodiesCatalog[focusBody]?.radius_m ?? 600_000,
      mu: bodiesCatalog[focusBody]?.mu ?? 3.5316e12,
      atmo_m: bodiesCatalog[focusBody]?.atmo_m ?? 70_000,
      parent: bodiesCatalog[focusBody]?.parent ?? 'Sun',
      sma_m: bodiesCatalog[focusBody]?.sma_m ?? 0,
      ecc: bodiesCatalog[focusBody]?.ecc ?? 0,
      inc_deg: bodiesCatalog[focusBody]?.inc_deg ?? 0,
      lan_deg: bodiesCatalog[focusBody]?.lan_deg ?? 0,
      argp_deg: bodiesCatalog[focusBody]?.argp_deg ?? 0,
      ma0_rad: bodiesCatalog[focusBody]?.ma0_rad ?? 0,
      rot_period_s: bodiesCatalog[focusBody]?.rot_period_s ?? 21_549,
      min_alt_m: bodiesCatalog[focusBody]?.min_alt_m ?? 0,
      max_alt_m: bodiesCatalog[focusBody]?.max_alt_m ?? 6000,
      color: bodiesCatalog[focusBody]?.color ?? '#d4d4d8',
      source: 'smooth',
      width: 0,
      height: 0,
      heights_b64: '',
      raw_min: 0,
      raw_max: 0,
      decoded_min_alt_m: 0,
      decoded_max_alt_m: 0,
      filename: null,
    };

    const scale = WORLD_PLANET_R / Math.max(1000, tData.radius_m);
    sceneScaleFactor = scale;
    const useScansat = display.terrainMode === 'scansat' && tData.source === 'scansat';

    // 1. Displaced 3D planet sphere (180x90 SCANsat or smooth)
    const planetGeom = buildPlanetTerrainGeometry(tData, scale, useScansat, display.reliefScale);

    if (display.planetRender === 'xray') {
      // Translucent ghost surface + crisp ridge wireframe so far-side orbits shine through
      const ghostMat = new THREE.MeshStandardMaterial({
        vertexColors: true,
        roughness: 0.9,
        metalness: 0.05,
        transparent: true,
        opacity: 0.18,
        depthWrite: false,
      });
      const ghostMesh = new THREE.Mesh(planetGeom, ghostMat);
      rootGroup.add(ghostMesh);

      const wireMat = new THREE.MeshBasicMaterial({
        vertexColors: true,
        wireframe: true,
        transparent: true,
        opacity: useScansat ? 0.38 : 0.24,
        depthWrite: false,
      });
      const wireMesh = new THREE.Mesh(planetGeom.clone(), wireMat);
      rootGroup.add(wireMesh);

      rootGroup.add(buildGraticuleGroup(WORLD_PLANET_R * 1.003));
    } else {
      // Crisp monochrome contour-shaded solid planet
      const solidMat = new THREE.MeshStandardMaterial({
        vertexColors: true,
        roughness: 0.88,
        metalness: 0.06,
        flatShading: false,
      });
      const solidMesh = new THREE.Mesh(planetGeom, solidMat);
      rootGroup.add(solidMesh);
    }

    // 2. Optional Atmosphere Shell
    if (display.showAtmosphere && tData.atmo_m > 0) {
      const atmoR = (tData.radius_m + tData.atmo_m) * scale;
      const atmoGeom = new THREE.SphereGeometry(atmoR, 64, 32);
      const atmoMat = new THREE.MeshBasicMaterial({
        color: tData.body === 'Duna' ? 0xfca5a5 : 0x93c5fd,
        transparent: true,
        opacity: 0.08,
        side: THREE.BackSide,
        depthWrite: false,
      });
      rootGroup.add(new THREE.Mesh(atmoGeom, atmoMat));

      // Subtle atmospheric ceiling equator ring
      const ring = new THREE.Line(
        makeCircleGeometry(atmoR, 128, 'xz'),
        new THREE.LineBasicMaterial({
          color: tData.body === 'Duna' ? 0xfca5a5 : 0x93c5fd,
          transparent: true,
          opacity: 0.25,
        }),
      );
      rootGroup.add(ring);
    }

    // 3. Day/Night Terminator Ring
    if (display.showTerminator) {
      const termLine = new THREE.Line(
        makeCircleGeometry(WORLD_PLANET_R * 1.015, 128, 'xy'),
        new THREE.LineBasicMaterial({
          color: 0xfde68a,
          transparent: true,
          opacity: 0.28,
        }),
      );
      termLine.rotation.y = Math.PI * 0.25;
      rootGroup.add(termLine);
    }

    // 4. Equatorial Grid
    if (display.showEquatorialGrid) {
      rootGroup.add(buildEquatorialGrid(WORLD_PLANET_R * 1.15, WORLD_PLANET_R * 2.8));
    }

    // 5. Primary spacecraft track on focusBody
    if (flight) {
      const bodySamples = getBodySamples(flight, tData.body);
      if (bodySamples.length >= 2) {
        rootGroup.add(buildTrackLinesForBody(bodySamples, tData.radius_m, scale, '#fafafa', false));
      }

      // Event pins on this body
      if (display.showEventMarkers) {
        const phaseStart = activePhase ? activePhase.t_start : -Infinity;
        const phaseEnd = activePhase ? activePhase.t_end : Infinity;
        let shown = 0;
        for (const ev of flight.events) {
          if (ev.category === 'biome') continue;
          if (ev.t < phaseStart || ev.t > phaseEnd) continue;
          const evBody = (ev.body || flight.meta.body || 'Kerbin').toLowerCase();
          if (evBody !== tData.body.toLowerCase()) continue;
          if (shown >= 18) break;
          shown++;
          const [mx, my, mz] = geodeticToBodyMeters(ev.lat, ev.lon, ev.alt, tData.radius_m);
          const pos = new THREE.Vector3(mx * scale, my * scale, mz * scale);
          const dot = new THREE.Mesh(
            new THREE.SphereGeometry(0.14, 10, 10),
            new THREE.MeshBasicMaterial({ color: 0xfafafa }),
          );
          dot.position.copy(pos);
          rootGroup.add(dot);
          staticAnchors.push({
            id: `ev-${ev.t}-${shown}`,
            label: ev.label,
            sublabel: formatAltCompact(ev.alt),
            color: '#fafafa',
            worldPos: pos,
            seekTime: ev.t,
          });
        }
      }
    }

    // 6. Multi-craft UT-synced overlay tracks on focusBody
    if (display.multiCraftUtSync) {
      for (const ov of overlays) {
        if (!ov.visible) continue;
        const ovSamples = getBodySamples(ov.doc, tData.body);
        if (ovSamples.length >= 2) {
          rootGroup.add(buildTrackLinesForBody(ovSamples, tData.radius_m, scale, ov.color, true));
        }
        const marker = new THREE.Mesh(
          new THREE.OctahedronGeometry(0.28, 0),
          new THREE.MeshBasicMaterial({ color: ov.color }),
        );
        marker.visible = false;
        dynamicGroup.add(marker);
        overlayMarkers.set(ov.id, marker);
      }
    }

    // 7. Dynamic primary craft marker, osculating orbit ring, target vessel ring/dot, vectors
    craftMarker = makeCraftGlyph('#fafafa', 0.34);
    craftMarker.visible = false;
    dynamicGroup.add(craftMarker);

    velArrow = new THREE.ArrowHelper(
      new THREE.Vector3(1, 0, 0),
      new THREE.Vector3(0, 0, 0),
      2.2,
      0x86efac,
      0.55,
      0.28,
    );
    velArrow.visible = false;
    dynamicGroup.add(velArrow);

    burnArrow = new THREE.ArrowHelper(
      new THREE.Vector3(1, 0, 0),
      new THREE.Vector3(0, 0, 0),
      2.8,
      0xfde68a,
      0.65,
      0.34,
    );
    burnArrow.visible = false;
    dynamicGroup.add(burnArrow);

    osculatingRingLine = new THREE.Line(
      new THREE.BufferGeometry(),
      new THREE.LineDashedMaterial({
        color: 0xa1a1aa,
        dashSize: 0.45,
        gapSize: 0.3,
        transparent: true,
        opacity: 0.55,
      }),
    );
    osculatingRingLine.visible = false;
    dynamicGroup.add(osculatingRingLine);

    targetRingLine = new THREE.Line(
      new THREE.BufferGeometry(),
      new THREE.LineDashedMaterial({
        color: 0x67e8f9,
        dashSize: 0.5,
        gapSize: 0.35,
        transparent: true,
        opacity: 0.72,
      }),
    );
    targetRingLine.visible = false;
    dynamicGroup.add(targetRingLine);

    targetMarker = new THREE.Mesh(
      new THREE.OctahedronGeometry(0.3, 0),
      new THREE.MeshBasicMaterial({ color: 0x67e8f9 }),
    );
    targetMarker.visible = false;
    dynamicGroup.add(targetMarker);
  }

  function buildTransferScene(): void {
    if (!rootGroup || !dynamicGroup) return;

    // Choose shared parent body: Sun for interplanetary, else Kerbin for Kerbin-Mun-Minmus
    const flightBodies = new Set((flight?.bodies ?? [focusBody || 'Kerbin']).map((b) => b.toLowerCase()));
    const interplanetary =
      flightBodies.has('sun') ||
      flightBodies.has('duna') ||
      flightBodies.has('ike') ||
      flightBodies.has('eve') ||
      flightBodies.has('jool') ||
      flightBodies.has('moho') ||
      flightBodies.has('dres');

    transferParentBody = interplanetary ? 'Sun' : 'Kerbin';
    const parentInfo = bodiesCatalog[transferParentBody] ?? {
      body: transferParentBody,
      radius_m: interplanetary ? 261_600_000 : 600_000,
      mu: interplanetary ? 1.1723328e18 : 3.5316e12,
      atmo_m: 70_000,
      parent: null,
      sma_m: 0,
      ecc: 0,
      inc_deg: 0,
      lan_deg: 0,
      argp_deg: 0,
      ma0_rad: 0,
      rot_period_s: 21_549,
      min_alt_m: 0,
      max_alt_m: 0,
      color: interplanetary ? '#fde68a' : '#93c5fd',
    };

    const childNames = interplanetary
      ? ['Moho', 'Eve', 'Kerbin', 'Duna', 'Jool']
      : ['Mun', 'Minmus'];
    const children = childNames
      .map((name) => bodiesCatalog[name])
      .filter((e): e is BodyCatalogEntry => Boolean(e));

    const maxOrbitM = Math.max(
      12_000_000,
      ...children.map((c) => c.sma_m * (1 + c.ecc)),
    );
    const scale = 24.0 / maxOrbitM;
    sceneScaleFactor = scale;

    // Equatorial reference grid
    if (display.showEquatorialGrid) {
      rootGroup.add(buildEquatorialGrid(3.0, 28.0));
    }

    // Parent body sphere at (0,0,0)
    const symbolic = display.transferScale === 'symbolic';
    const parentR = symbolic
      ? Math.max(1.3, Math.min(2.6, parentInfo.radius_m * scale * 4))
      : Math.max(0.08, parentInfo.radius_m * scale);

    const parentGroup = new THREE.Group();
    const pGeom = new THREE.SphereGeometry(parentR, 32, 18);
    parentGroup.add(
      new THREE.Mesh(
        pGeom,
        new THREE.MeshBasicMaterial({
          color: parentInfo.color,
          wireframe: true,
          transparent: true,
          opacity: 0.5,
        }),
      ),
    );
    parentGroup.add(
      new THREE.Mesh(
        new THREE.SphereGeometry(parentR * 0.96, 24, 14),
        new THREE.MeshBasicMaterial({
          color: parentInfo.color,
          transparent: true,
          opacity: 0.14,
          depthWrite: false,
        }),
      ),
    );
    rootGroup.add(parentGroup);

    staticAnchors.push({
      id: `sys-${parentInfo.body}`,
      label: parentInfo.body.toUpperCase(),
      sublabel: symbolic ? 'Symbolic' : '1:1',
      color: parentInfo.color,
      worldPos: new THREE.Vector3(0, parentR + 0.5, 0),
    });

    // Child body orbit rings + dynamic UT-positioned body nodes
    for (const child of children) {
      const conicPts = sampleKeplerConicMeters(
        child.sma_m,
        child.ecc,
        child.inc_deg,
        child.lan_deg,
        child.argp_deg,
        160,
      );
      const posArr = new Float32Array(conicPts.length * 3);
      for (let i = 0; i < conicPts.length; i++) {
        posArr[i * 3] = conicPts[i][0] * scale;
        posArr[i * 3 + 1] = conicPts[i][1] * scale;
        posArr[i * 3 + 2] = conicPts[i][2] * scale;
      }
      const og = new THREE.BufferGeometry();
      og.setAttribute('position', new THREE.BufferAttribute(posArr, 3));
      rootGroup.add(
        new THREE.Line(
          og,
          new THREE.LineBasicMaterial({
            color: child.color,
            transparent: true,
            opacity: 0.36,
          }),
        ),
      );

      const childR = symbolic
        ? Math.max(0.55, Math.min(1.25, (child.radius_m / 200_000) * 0.8 + 0.45))
        : Math.max(0.04, child.radius_m * scale);

      const cGrp = new THREE.Group();
      cGrp.add(
        new THREE.Mesh(
          new THREE.SphereGeometry(childR, 20, 12),
          new THREE.MeshBasicMaterial({
            color: child.color,
            wireframe: true,
            transparent: true,
            opacity: 0.72,
          }),
        ),
      );
      if (symbolic) {
        cGrp.add(
          new THREE.Line(
            makeCircleGeometry(childR * 1.55, 48, 'xz'),
            new THREE.LineBasicMaterial({
              color: child.color,
              transparent: true,
              opacity: 0.45,
            }),
          ),
        );
      }
      dynamicGroup.add(cGrp);
      systemBodyGroups.set(child.body, { group: cGrp, entry: child });
    }

    // Plot primary spacecraft trajectory transformed into parent system frame
    if (flight) {
      const pool = filterPhaseSamples(flight);
      addSystemTrack(pool, parentInfo, scale, '#fafafa', false);
    }

    // Overlay craft tracks in system frame
    if (display.multiCraftUtSync) {
      for (const ov of overlays) {
        if (!ov.visible) continue;
        addSystemTrack(ov.doc.samples, parentInfo, scale, ov.color, true);
        const marker = new THREE.Mesh(
          new THREE.OctahedronGeometry(0.32, 0),
          new THREE.MeshBasicMaterial({ color: ov.color }),
        );
        marker.visible = false;
        dynamicGroup.add(marker);
        overlayMarkers.set(ov.id, marker);
      }
    }

    craftMarker = makeCraftGlyph('#fafafa', 0.4);
    craftMarker.visible = false;
    dynamicGroup.add(craftMarker);
  }

  function sampleInSystemMeters(
    s: FlightSample,
    parentInfo: BodyCatalogEntry,
  ): [number, number, number] {
    const bodyName = s.body || flight?.meta.body || 'Kerbin';
    const bInfo = bodiesCatalog[bodyName];
    const radiusM = bInfo?.radius_m ?? 600_000;
    const local = sampleToBodyMeters(s, radiusM);

    if (bodyName.toLowerCase() === parentInfo.body.toLowerCase()) {
      return local;
    }
    if (bInfo && bInfo.parent && bInfo.parent.toLowerCase() === parentInfo.body.toLowerCase()) {
      const bPos = bodyPositionAtUT(bInfo, parentInfo.mu, s.ut);
      return [bPos[0] + local[0], bPos[1] + local[1], bPos[2] + local[2]];
    }
    // Moon of a planet in Sun frame (e.g. Minmus -> Kerbin -> Sun)
    if (bInfo && bInfo.parent) {
      const mid = bodiesCatalog[bInfo.parent];
      if (mid && mid.parent && mid.parent.toLowerCase() === parentInfo.body.toLowerCase()) {
        const midPos = bodyPositionAtUT(mid, parentInfo.mu, s.ut);
        const subPos = bodyPositionAtUT(bInfo, mid.mu, s.ut);
        return [
          midPos[0] + subPos[0] + local[0],
          midPos[1] + subPos[1] + local[1],
          midPos[2] + subPos[2] + local[2],
        ];
      }
    }
    return local;
  }

  function addSystemTrack(
    pool: FlightSample[],
    parentInfo: BodyCatalogEntry,
    scale: number,
    colorHex: string,
    isOverlay: boolean,
  ): void {
    if (!rootGroup || pool.length < 2) return;
    const normalPts: number[] = [];
    const burnPts: number[] = [];

    for (let i = 0; i < pool.length - 1; i++) {
      const a = pool[i];
      const b = pool[i + 1];
      const isBurn =
        display.showBurnSegments && !isOverlay && (a.thr > 0.02 || (a.thrust_kn ?? 0) > 0.1);
      const p0 = sampleInSystemMeters(a, parentInfo);
      const p1 = sampleInSystemMeters(b, parentInfo);
      const target = isBurn ? burnPts : normalPts;
      target.push(
        p0[0] * scale,
        p0[1] * scale,
        p0[2] * scale,
        p1[0] * scale,
        p1[1] * scale,
        p1[2] * scale,
      );
    }

    if (normalPts.length > 0) {
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.Float32BufferAttribute(normalPts, 3));
      rootGroup.add(
        new THREE.LineSegments(
          g,
          new THREE.LineBasicMaterial({
            color: colorHex,
            transparent: isOverlay,
            opacity: isOverlay ? 0.85 : 0.95,
          }),
        ),
      );
    }
    if (burnPts.length > 0) {
      const bg = new THREE.BufferGeometry();
      bg.setAttribute('position', new THREE.Float32BufferAttribute(burnPts, 3));
      rootGroup.add(new THREE.LineSegments(bg, new THREE.LineBasicMaterial({ color: 0xfde68a })));
    }
  }

  function buildLandingScene(): void {
    if (!rootGroup || !dynamicGroup) return;
    const tData = terrain;
    const bodyName = tData?.body ?? focusBody ?? 'Minmus';
    const radiusM = tData?.radius_m ?? bodiesCatalog[bodyName]?.radius_m ?? 60_000;
    landingRadiusM = radiusM;

    // Pick landing/hop samples on this body to compute centroid and patch span
    const bodySamples = flight ? getBodySamples(flight, bodyName) : [];
    const lowSamples = bodySamples.filter((s) => s.alt < 35_000);
    const activePool = lowSamples.length >= 2 ? lowSamples : bodySamples;

    if (activePool.length > 0) {
      let sumLat = 0;
      let sumLon = 0;
      for (const s of activePool) {
        sumLat += s.lat;
        sumLon += s.lon;
      }
      landingCenterLat = sumLat / activePool.length;
      landingCenterLon = sumLon / activePool.length;
    } else if (bodyName.toLowerCase() === 'minmus') {
      landingCenterLat = 0.0;
      landingCenterLon = -42.0; // Orion 2 Flats basin
    } else if (bodyName.toLowerCase() === 'mun') {
      landingCenterLat = -7.0;
      landingCenterLon = 25.0; // Artemis 2 Mun Lowlands/East Crater rim
    } else {
      landingCenterLat = -0.0972;
      landingCenterLon = -74.5577; // KSC
    }

    // Compute horizontal half-span in km (default 14 km -> 28 km box)
    let maxDistKm = 12;
    for (const s of activePool) {
      const [x, , z] = latLonAltToLocalKm(
        s.lat,
        s.lon,
        s.alt,
        landingCenterLat,
        landingCenterLon,
        radiusM,
      );
      maxDistKm = Math.max(maxDistKm, Math.abs(x) + 4, Math.abs(z) + 4);
    }
    const halfSpanKm = Math.max(10, Math.min(45, maxDistKm));

    // Build 48x48 SCANsat local terrain patch
    const useScansat = display.terrainMode === 'scansat' && tData?.source === 'scansat';
    const { geometry, minAltKm } = buildLandingPatchGeometry(
      tData,
      landingCenterLat,
      landingCenterLon,
      halfSpanKm,
      useScansat,
      display.reliefScale,
      48,
    );

    if (display.planetRender === 'xray') {
      rootGroup.add(
        new THREE.Mesh(
          geometry,
          new THREE.MeshStandardMaterial({
            vertexColors: true,
            roughness: 0.9,
            transparent: true,
            opacity: 0.28,
            depthWrite: false,
            side: THREE.DoubleSide,
          }),
        ),
      );
      rootGroup.add(
        new THREE.Mesh(
          geometry.clone(),
          new THREE.MeshBasicMaterial({
            vertexColors: true,
            wireframe: true,
            transparent: true,
            opacity: 0.45,
          }),
        ),
      );
    } else {
      rootGroup.add(
        new THREE.Mesh(
          geometry,
          new THREE.MeshStandardMaterial({
            vertexColors: true,
            roughness: 0.92,
            metalness: 0.04,
            side: THREE.DoubleSide,
          }),
        ),
      );
      // Crisp faint topographic wireframe overlay
      rootGroup.add(
        new THREE.Mesh(
          geometry.clone(),
          new THREE.MeshBasicMaterial({
            color: 0xffffff,
            wireframe: true,
            transparent: true,
            opacity: 0.08,
          }),
        ),
      );
    }

    // Subtle reference grid at patch base
    if (display.showEquatorialGrid) {
      const grid = new THREE.GridHelper(halfSpanKm * 2, 12, 0x3f3f46, 0x27272a);
      grid.position.y = minAltKm - 0.05;
      rootGroup.add(grid);
    }

    // Plot landing / hop trajectory + altitude drop curtain
    if (activePool.length >= 2) {
      const normalPts: number[] = [];
      const burnPts: number[] = [];
      const curtainPts: number[] = [];

      for (let i = 0; i < activePool.length - 1; i++) {
        const a = activePool[i];
        const b = activePool[i + 1];
        const p0 = latLonAltToLocalKm(a.lat, a.lon, a.alt, landingCenterLat, landingCenterLon, radiusM);
        const p1 = latLonAltToLocalKm(b.lat, b.lon, b.alt, landingCenterLat, landingCenterLon, radiusM);
        const isBurn = display.showBurnSegments && (a.thr > 0.02 || (a.thrust_kn ?? 0) > 0.1);
        const dst = isBurn ? burnPts : normalPts;
        dst.push(p0[0], p0[1], p0[2], p1[0], p1[1], p1[2]);

        if (i % 2 === 0) {
          const groundY = useScansat
            ? (sampleTerrainAltM(tData, a.lat, a.lon) * display.reliefScale) / 1000
            : Math.max(0, (a.alt - a.agl) / 1000);
          curtainPts.push(p0[0], p0[1], p0[2], p0[0], groundY, p0[2]);
        }
      }

      if (normalPts.length > 0) {
        const g = new THREE.BufferGeometry();
        g.setAttribute('position', new THREE.Float32BufferAttribute(normalPts, 3));
        rootGroup.add(new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: 0xfafafa })));
      }
      if (burnPts.length > 0) {
        const bg = new THREE.BufferGeometry();
        bg.setAttribute('position', new THREE.Float32BufferAttribute(burnPts, 3));
        rootGroup.add(new THREE.LineSegments(bg, new THREE.LineBasicMaterial({ color: 0xfde68a })));
      }
      if (curtainPts.length > 0) {
        const cg = new THREE.BufferGeometry();
        cg.setAttribute('position', new THREE.Float32BufferAttribute(curtainPts, 3));
        rootGroup.add(
          new THREE.LineSegments(
            cg,
            new THREE.LineBasicMaterial({ color: 0x71717a, transparent: true, opacity: 0.35 }),
          ),
        );
      }

      // Touchdown / event pins
      if (display.showEventMarkers && flight) {
        let count = 0;
        for (const ev of flight.events) {
          if (ev.category === 'biome') continue;
          if ((ev.body || flight.meta.body || 'Kerbin').toLowerCase() !== bodyName.toLowerCase()) continue;
          if (count >= 16) break;
          count++;
          const [ex, ey, ez] = latLonAltToLocalKm(
            ev.lat,
            ev.lon,
            ev.alt,
            landingCenterLat,
            landingCenterLon,
            radiusM,
          );
          const pos = new THREE.Vector3(ex, ey, ez);
          const pin = new THREE.Mesh(
            new THREE.SphereGeometry(0.18, 10, 10),
            new THREE.MeshBasicMaterial({ color: 0x86efac }),
          );
          pin.position.copy(pos);
          rootGroup.add(pin);
          staticAnchors.push({
            id: `lz-ev-${ev.t}-${count}`,
            label: ev.label,
            sublabel: formatAltCompact(ev.alt),
            color: '#86efac',
            worldPos: pos,
            seekTime: ev.t,
          });
        }
      }
    }

    // Overlays on this landing zone
    if (display.multiCraftUtSync) {
      for (const ov of overlays) {
        if (!ov.visible) continue;
        const ovPts = getBodySamples(ov.doc, bodyName);
        if (ovPts.length >= 2) {
          const verts: number[] = [];
          for (let i = 0; i < ovPts.length - 1; i++) {
            const p0 = latLonAltToLocalKm(
              ovPts[i].lat,
              ovPts[i].lon,
              ovPts[i].alt,
              landingCenterLat,
              landingCenterLon,
              radiusM,
            );
            const p1 = latLonAltToLocalKm(
              ovPts[i + 1].lat,
              ovPts[i + 1].lon,
              ovPts[i + 1].alt,
              landingCenterLat,
              landingCenterLon,
              radiusM,
            );
            verts.push(p0[0], p0[1], p0[2], p1[0], p1[1], p1[2]);
          }
          const g = new THREE.BufferGeometry();
          g.setAttribute('position', new THREE.Float32BufferAttribute(verts, 3));
          rootGroup.add(
            new THREE.LineSegments(
              g,
              new THREE.LineBasicMaterial({ color: ov.color, transparent: true, opacity: 0.85 }),
            ),
          );
        }
        const m = new THREE.Mesh(
          new THREE.OctahedronGeometry(0.32, 0),
          new THREE.MeshBasicMaterial({ color: ov.color }),
        );
        m.visible = false;
        dynamicGroup.add(m);
        overlayMarkers.set(ov.id, m);
      }
    }

    craftMarker = makeCraftGlyph('#fafafa', 0.36);
    craftMarker.visible = false;
    dynamicGroup.add(craftMarker);

    velArrow = new THREE.ArrowHelper(
      new THREE.Vector3(0, -1, 0),
      new THREE.Vector3(0, 0, 0),
      2.0,
      0x86efac,
      0.5,
      0.25,
    );
    velArrow.visible = false;
    dynamicGroup.add(velArrow);
  }

  function updateDynamicFrame(): void {
    dynamicAnchors = [];
    const s = liveSample;
    const ut = liveUT;

    if (viewMode === 'orbital') {
      const targetBody = (terrain?.body ?? focusBody ?? 'Kerbin').toLowerCase();
      const radiusM = terrain?.radius_m ?? bodiesCatalog[focusBody]?.radius_m ?? 600_000;
      const scale = sceneScaleFactor;

      const onThisBody = s && (s.body || flight?.meta.body || 'Kerbin').toLowerCase() === targetBody;
      if (craftMarker) {
        if (s && onThisBody) {
          const [mx, my, mz] = sampleToBodyMeters(s, radiusM);
          craftMarker.position.set(mx * scale, my * scale, mz * scale);
          craftMarker.visible = true;

          // Velocity / burn vectors
          if (velArrow && burnArrow) {
            if (display.showVectors && samples.length >= 2) {
              const sNext = interpolateSample(samples, s.t + 1.0);
              if (sNext) {
                const [nx, ny, nz] = sampleToBodyMeters(sNext, radiusM);
                const dir = new THREE.Vector3(nx - mx, ny - my, nz - mz);
                if (dir.lengthSq() > 1e-6) {
                  dir.normalize();
                  velArrow.position.copy(craftMarker.position);
                  velArrow.setDirection(dir);
                  velArrow.visible = true;

                  if (s.thr > 0.02 || (s.thrust_kn ?? 0) > 0.1) {
                    burnArrow.position.copy(craftMarker.position);
                    burnArrow.setDirection(dir);
                    burnArrow.visible = true;
                  } else {
                    burnArrow.visible = false;
                  }
                } else {
                  velArrow.visible = false;
                  burnArrow.visible = false;
                }
              }
            } else {
              velArrow.visible = false;
              burnArrow.visible = false;
            }
          }

          // Osculating Keplerian orbit ring + Ap/Pe pins
          if (osculatingRingLine) {
            if (hasValidKepler(s)) {
              const maxR = Math.max(radiusM * 6, Math.abs(s.sma!) * 2.5);
              const conic = sampleKeplerConicMeters(s.sma!, s.ecc!, s.inc!, s.lan!, s.argp!, 128, maxR);
              const arr = new Float32Array(conic.length * 3);
              for (let i = 0; i < conic.length; i++) {
                arr[i * 3] = conic[i][0] * scale;
                arr[i * 3 + 1] = conic[i][1] * scale;
                arr[i * 3 + 2] = conic[i][2] * scale;
              }
              osculatingRingLine.geometry.dispose();
              const g = new THREE.BufferGeometry();
              g.setAttribute('position', new THREE.BufferAttribute(arr, 3));
              osculatingRingLine.geometry = g;
              osculatingRingLine.computeLineDistances();
              osculatingRingLine.visible = true;

              if (display.showApPePins) {
                const { ap, pe } = computeApPeMeters(s.sma!, s.ecc!, s.inc!, s.lan!, s.argp!);
                dynamicAnchors.push({
                  id: 'dyn-pe',
                  label: `Pe ${s.pe_km.toFixed(1)} km`,
                  color: '#86efac',
                  worldPos: new THREE.Vector3(pe[0] * scale, pe[1] * scale, pe[2] * scale),
                });
                if (ap) {
                  dynamicAnchors.push({
                    id: 'dyn-ap',
                    label: `Ap ${s.ap_km.toFixed(1)} km`,
                    color: '#fde68a',
                    worldPos: new THREE.Vector3(ap[0] * scale, ap[1] * scale, ap[2] * scale),
                  });
                }
              }
            } else {
              osculatingRingLine.visible = false;
            }
          }

          // Target Vessel orbit + live dot
          const tgt = s.tgt;
          if (targetRingLine && targetMarker) {
            if (
              display.showTargetOrbit &&
              tgt &&
              tgt.sma != null &&
              tgt.ecc != null &&
              tgt.inc != null &&
              tgt.lan != null &&
              tgt.argp != null &&
              (!tgt.body || tgt.body.toLowerCase() === targetBody)
            ) {
              const conic = sampleKeplerConicMeters(tgt.sma, tgt.ecc, tgt.inc, tgt.lan, tgt.argp, 128);
              const arr = new Float32Array(conic.length * 3);
              for (let i = 0; i < conic.length; i++) {
                arr[i * 3] = conic[i][0] * scale;
                arr[i * 3 + 1] = conic[i][1] * scale;
                arr[i * 3 + 2] = conic[i][2] * scale;
              }
              targetRingLine.geometry.dispose();
              const tg = new THREE.BufferGeometry();
              tg.setAttribute('position', new THREE.BufferAttribute(arr, 3));
              targetRingLine.geometry = tg;
              targetRingLine.computeLineDistances();
              targetRingLine.visible = true;

              const ta = meanAnomalyToTrueAnomaly(tgt.ma ?? 0, tgt.ecc);
              const [tx, ty, tz] = keplerToBodyMeters(tgt.sma, tgt.ecc, tgt.inc, tgt.lan, tgt.argp, ta);
              targetMarker.position.set(tx * scale, ty * scale, tz * scale);
              targetMarker.visible = true;
              dynamicAnchors.push({
                id: 'dyn-tgt',
                label: `TGT ${tgt.name}`,
                sublabel: tgt.dist_m != null ? `${(tgt.dist_m / 1000).toFixed(1)} km` : undefined,
                color: '#67e8f9',
                worldPos: targetMarker.position.clone(),
              });
            } else {
              targetRingLine.visible = false;
              targetMarker.visible = false;
            }
          }
        } else {
          craftMarker.visible = false;
          if (velArrow) velArrow.visible = false;
          if (burnArrow) burnArrow.visible = false;
          if (osculatingRingLine) osculatingRingLine.visible = false;
          if (targetRingLine) targetRingLine.visible = false;
          if (targetMarker) targetMarker.visible = false;
        }
      }

      // UT-synced multi-craft overlay markers
      for (const ov of overlays) {
        const marker = overlayMarkers.get(ov.id);
        if (!marker) continue;
        if (!ov.visible || !display.multiCraftUtSync) {
          marker.visible = false;
          continue;
        }
        const ovS = interpolateSampleByUT(ov.doc.samples, ut);
        if (ovS && (ovS.body || ov.doc.meta.body || 'Kerbin').toLowerCase() === targetBody) {
          const [ox, oy, oz] = sampleToBodyMeters(ovS, radiusM);
          marker.position.set(ox * scale, oy * scale, oz * scale);
          marker.visible = true;
          dynamicAnchors.push({
            id: `ov-${ov.id}`,
            label: ov.vessel,
            sublabel: formatAltCompact(ovS.alt),
            color: ov.color,
            worldPos: marker.position.clone(),
          });
        } else {
          marker.visible = false;
        }
      }
    } else if (viewMode === 'transfer') {
      const parentInfo = bodiesCatalog[transferParentBody];
      const scale = sceneScaleFactor;
      if (parentInfo) {
        for (const [bName, rec] of systemBodyGroups.entries()) {
          const [bx, by, bz] = bodyPositionAtUT(rec.entry, parentInfo.mu, ut);
          rec.group.position.set(bx * scale, by * scale, bz * scale);
          dynamicAnchors.push({
            id: `sys-child-${bName}`,
            label: bName.toUpperCase(),
            color: rec.entry.color,
            worldPos: new THREE.Vector3(bx * scale, by * scale + 0.9, bz * scale),
          });
        }
        if (craftMarker) {
          if (s) {
            const [cx, cy, cz] = sampleInSystemMeters(s, parentInfo);
            craftMarker.position.set(cx * scale, cy * scale, cz * scale);
            craftMarker.visible = true;
          } else {
            craftMarker.visible = false;
          }
        }
        for (const ov of overlays) {
          const marker = overlayMarkers.get(ov.id);
          if (!marker) continue;
          const ovS = ov.visible && display.multiCraftUtSync ? interpolateSampleByUT(ov.doc.samples, ut) : null;
          if (ovS) {
            const [ox, oy, oz] = sampleInSystemMeters(ovS, parentInfo);
            marker.position.set(ox * scale, oy * scale, oz * scale);
            marker.visible = true;
            dynamicAnchors.push({
              id: `ov-sys-${ov.id}`,
              label: ov.vessel,
              color: ov.color,
              worldPos: marker.position.clone(),
            });
          } else {
            marker.visible = false;
          }
        }
      }
    } else if (viewMode === 'landing') {
      const targetBody = (terrain?.body ?? focusBody ?? 'Minmus').toLowerCase();
      const onThisBody = s && (s.body || flight?.meta.body || 'Kerbin').toLowerCase() === targetBody;
      if (craftMarker) {
        if (s && onThisBody) {
          const [lx, ly, lz] = latLonAltToLocalKm(
            s.lat,
            s.lon,
            s.alt,
            landingCenterLat,
            landingCenterLon,
            landingRadiusM,
          );
          craftMarker.position.set(lx, ly, lz);
          craftMarker.visible = true;
          if (velArrow) {
            if (display.showVectors && samples.length >= 2) {
              const sNext = interpolateSample(samples, s.t + 1.0);
              if (sNext) {
                const [nx, ny, nz] = latLonAltToLocalKm(
                  sNext.lat,
                  sNext.lon,
                  sNext.alt,
                  landingCenterLat,
                  landingCenterLon,
                  landingRadiusM,
                );
                const dir = new THREE.Vector3(nx - lx, ny - ly, nz - lz);
                if (dir.lengthSq() > 1e-6) {
                  dir.normalize();
                  velArrow.position.copy(craftMarker.position);
                  velArrow.setDirection(dir);
                  velArrow.visible = true;
                } else {
                  velArrow.visible = false;
                }
              }
            } else {
              velArrow.visible = false;
            }
          }
        } else {
          craftMarker.visible = false;
          if (velArrow) velArrow.visible = false;
        }
      }

      for (const ov of overlays) {
        const marker = overlayMarkers.get(ov.id);
        if (!marker) continue;
        const ovS = ov.visible && display.multiCraftUtSync ? interpolateSampleByUT(ov.doc.samples, ut) : null;
        if (ovS && (ovS.body || ov.doc.meta.body || 'Kerbin').toLowerCase() === targetBody) {
          const [ox, oy, oz] = latLonAltToLocalKm(
            ovS.lat,
            ovS.lon,
            ovS.alt,
            landingCenterLat,
            landingCenterLon,
            landingRadiusM,
          );
          marker.position.set(ox, oy, oz);
          marker.visible = true;
          dynamicAnchors.push({
            id: `ov-lz-${ov.id}`,
            label: ov.vessel,
            sublabel: formatAltCompact(ovS.agl),
            color: ov.color,
            worldPos: marker.position.clone(),
          });
        } else {
          marker.visible = false;
        }
      }
    }
  }

  function updateProjectedPins(): void {
    if (!camera || !containerEl) return;
    const w = containerEl.clientWidth;
    const h = containerEl.clientHeight;
    if (w <= 0 || h <= 0) return;

    const all = [...staticAnchors, ...dynamicAnchors];
    const tmp = new THREE.Vector3();
    const out: ProjectedPin[] = [];

    for (const a of all) {
      tmp.copy(a.worldPos).project(camera);
      const visible = tmp.z > -1 && tmp.z < 1 && Math.abs(tmp.x) <= 1.05 && Math.abs(tmp.y) <= 1.05;
      out.push({
        id: a.id,
        label: a.label,
        sublabel: a.sublabel,
        color: a.color,
        x: (tmp.x * 0.5 + 0.5) * w,
        y: (-tmp.y * 0.5 + 0.5) * h,
        visible,
        seekTime: a.seekTime,
      });
    }
    projectedPins = out;
  }

  // Trigger camera reset when parent increments resetCamTrigger
  $effect(() => {
    const _trig = resetCamTrigger;
    if (_trig > 0) {
      untrack(() => resetCameraForMode());
    }
  });

  // Rebuild static scene whenever mode, terrain, flight, phase, overlays, or display options change
  $effect(() => {
    void viewMode;
    void focusBody;
    void terrain;
    void flight?.id;
    void activePhase?.id;
    void display.planetRender;
    void display.terrainMode;
    void display.reliefScale;
    void display.showAtmosphere;
    void display.showTerminator;
    void display.showEquatorialGrid;
    void display.transferScale;
    void display.showBurnSegments;
    void display.showApPePins;
    void display.showEventMarkers;
    void display.showTargetOrbit;
    void display.showVectors;
    void display.multiCraftUtSync;
    // Track overlay visibility + ids
    void overlays.map((o) => `${o.id}:${o.visible}`).join(',');

    untrack(() => rebuildScene());
  });

  // Fast 60fps dynamic marker updates when scrubbing currentTime
  $effect(() => {
    void currentTime;
    untrack(() => updateDynamicFrame());
  });

  onMount(() => {
    if (!canvasEl || !containerEl) return;

    scene = new THREE.Scene();
    scene.background = new THREE.Color(0x09090b);

    const w = Math.max(200, containerEl.clientWidth);
    const h = Math.max(160, containerEl.clientHeight);

    camera = new THREE.PerspectiveCamera(42, w / h, 0.05, 2000);
    camera.position.set(22, 14, 24);

    renderer = new THREE.WebGLRenderer({
      canvas: canvasEl,
      antialias: true,
      powerPreference: 'high-performance',
    });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h, false);

    controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;

    // Subtle monochrome aerospace lighting
    const hemi = new THREE.HemisphereLight(0xf4f4f5, 0x18181b, 0.72);
    scene.add(hemi);
    const sun = new THREE.DirectionalLight(0xffffff, 1.35);
    sun.position.set(45, 18, 45);
    scene.add(sun);

    rootGroup = new THREE.Group();
    dynamicGroup = new THREE.Group();
    scene.add(rootGroup);
    scene.add(dynamicGroup);

    rebuildScene();

    let pinFrame = 0;
    const animate = (): void => {
      rafId = requestAnimationFrame(animate);
      controls?.update();
      if (renderer && scene && camera) {
        renderer.render(scene, camera);
        pinFrame++;
        if (pinFrame % 2 === 0) {
          updateProjectedPins();
        }
      }
    };
    rafId = requestAnimationFrame(animate);

    const ro = new ResizeObserver(() => {
      if (!containerEl || !renderer || !camera) return;
      const rw = Math.max(120, Math.floor(containerEl.clientWidth));
      const rh = Math.max(120, Math.floor(containerEl.clientHeight));
      camera.aspect = rw / rh;
      camera.updateProjectionMatrix();
      renderer.setSize(rw, rh, false);
    });
    ro.observe(containerEl);

    return () => {
      cancelAnimationFrame(rafId);
      ro.disconnect();
      controls?.dispose();
      clearGroup(rootGroup);
      clearGroup(dynamicGroup);
      renderer?.dispose();
      renderer = null;
      scene = null;
      camera = null;
      controls = null;
    };
  });

  const bodyRadiusKm = $derived(
    Math.round((terrain?.radius_m ?? bodiesCatalog[focusBody]?.radius_m ?? 600_000) / 1000),
  );
  const activeTargetName = $derived(liveSample?.tgt?.name ?? null);
</script>

<div class="flex-1 min-h-0 flex flex-col bg-background relative overflow-hidden">
  <!-- Viewport Canvas Container -->
  <div bind:this={containerEl} class="flex-1 relative min-h-0 overflow-hidden">
    <canvas bind:this={canvasEl} class="block w-full h-full outline-none"></canvas>

    <!-- Top-Left Orbital / Terrain HUD Bar -->
    <div
      class="absolute top-3 left-3 z-20 flex flex-wrap items-center gap-1.5 max-w-[calc(100%-260px)]"
    >
      {#if sidebarCollapsed}
        <button
          type="button"
          class="h-7 px-2 rounded-sm border border-border bg-card/92 hover:bg-secondary text-muted-foreground hover:text-foreground inline-flex items-center gap-1.5 text-[11px] cursor-pointer transition-colors"
          title="Expand sidebar (B)"
          onclick={onExpandSidebar}
        >
          <PanelLeftOpen class="w-3.5 h-3.5" />
        </button>
      {/if}

      <div
        class="h-7 px-2.5 rounded-sm border border-border bg-card/92 backdrop-blur-sm inline-flex items-center gap-2 text-[11px] tabular-mono text-foreground"
      >
        <span class="text-muted-foreground uppercase">
          {viewMode === 'transfer' ? 'SYSTEM' : 'BODY'}
        </span>
        <span class="font-semibold uppercase">
          {viewMode === 'transfer' ? `${transferParentBody} SYSTEM` : focusBody}
        </span>
        {#if viewMode !== 'transfer'}
          <span class="text-zinc-600">·</span>
          <span class="text-muted-foreground">R={bodyRadiusKm} km</span>
          {#if terrain?.source === 'scansat' && display.terrainMode === 'scansat'}
            <span
              class="px-1 py-0.5 rounded-xs bg-secondary border border-border text-[9.5px] text-zinc-300"
              title="Real SCANsat elevation map ({terrain.decoded_min_alt_m.toFixed(0)}..{terrain.decoded_max_alt_m.toFixed(0)} m)"
            >
              SCANSAT {display.reliefScale}×
            </span>
          {:else}
            <span
              class="px-1 py-0.5 rounded-xs bg-secondary border border-border text-[9.5px] text-zinc-500"
            >
              SMOOTH
            </span>
          {/if}
        {/if}
      </div>

      {#if viewMode === 'orbital' || viewMode === 'landing'}
        <!-- Quick Body Switcher (lets operator inspect SCANsat Kerbin/Mun/Minmus immediately) -->
        <div
          class="inline-flex items-center p-0.5 rounded-sm border border-border bg-card/92 backdrop-blur-sm"
          role="group"
          aria-label="Inspect celestial body"
        >
          {#each quickBodies as b (b)}
            {@const isSel = b.toLowerCase() === focusBody.toLowerCase()}
            {@const isScanned = scannedBodies.includes(b)}
            <button
              type="button"
              class="h-6 px-2 rounded-xs text-[10.5px] tabular-mono cursor-pointer transition-colors {isSel
                ? 'bg-primary text-primary-foreground font-medium'
                : 'text-muted-foreground hover:text-foreground'}"
              title={isScanned ? `${b} (SCANsat 3D terrain available)` : `${b} (smooth sphere)`}
              onclick={() => onSelectBody(b)}
            >
              {b}
            </button>
          {/each}
        </div>
      {/if}

      <div
        class="h-7 px-2 rounded-sm border border-border bg-card/92 backdrop-blur-sm inline-flex items-center gap-1.5 text-[10.5px] tabular-mono text-muted-foreground"
      >
        <span>{display.planetRender === 'xray' ? 'X-RAY ON' : 'SOLID'}</span>
        {#if activeTargetName}
          <span class="text-zinc-600">·</span>
          <span class="text-cyan-300">TGT: {activeTargetName}</span>
        {/if}
      </div>

      <button
        type="button"
        class="h-7 px-2 rounded-sm border border-border bg-card/92 hover:bg-secondary text-muted-foreground hover:text-foreground inline-flex items-center gap-1 text-[10.5px] tabular-mono cursor-pointer transition-colors"
        title="Reset camera (R)"
        onclick={resetCameraForMode}
      >
        <Maximize2 class="w-3 h-3" />
        <span>Reset</span>
      </button>
    </div>

    <!-- Projected 3D Callout Pins (Ap/Pe, Events, Bodies, Overlays) -->
    <div class="pointer-events-none absolute inset-0 overflow-hidden z-10">
      {#each projectedPins as pin (pin.id)}
        {#if pin.visible}
          <div
            class="absolute -translate-x-1/2 -translate-y-full pb-1"
            style="left: {pin.x.toFixed(1)}px; top: {pin.y.toFixed(1)}px;"
          >
            {#if pin.seekTime !== undefined}
              <button
                type="button"
                class="pointer-events-auto inline-flex items-center gap-1.5 px-1.5 py-0.5 rounded-xs border border-border bg-card/92 hover:border-zinc-400 text-[10px] tabular-mono text-foreground whitespace-nowrap shadow-md cursor-pointer transition-colors"
                onclick={() => {
                  if (pin.seekTime !== undefined) onSeek(pin.seekTime);
                }}
              >
                <span class="w-1.5 h-1.5 rounded-full shrink-0" style="background: {pin.color};"></span>
                <span>{pin.label}</span>
                {#if pin.sublabel}
                  <span class="text-muted-foreground">{pin.sublabel}</span>
                {/if}
              </button>
            {:else}
              <div
                class="inline-flex items-center gap-1.5 px-1.5 py-0.5 rounded-xs border border-border/90 bg-card/88 text-[10px] tabular-mono text-foreground whitespace-nowrap shadow-sm"
              >
                <span class="w-1.5 h-1.5 rounded-full shrink-0" style="background: {pin.color};"></span>
                <span>{pin.label}</span>
                {#if pin.sublabel}
                  <span class="text-muted-foreground">{pin.sublabel}</span>
                {/if}
              </div>
            {/if}
          </div>
        {/if}
      {/each}
    </div>

    <!-- Right-Side Translucent Phase Metrics & Overlays Card (Wireframe Match) -->
    <aside
      class="absolute top-3 right-3 z-20 w-[216px] rounded-sm border border-border bg-card/90 backdrop-blur-sm text-[11px] shadow-xl overflow-hidden"
      aria-label="Phase metrics and overlays"
    >
      <div class="px-2.5 py-1.5 border-b border-border flex items-center justify-between">
        <span class="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
          Phase Metrics
        </span>
        {#if liveSample}
          <span class="tabular-mono text-[10px] text-zinc-400">
            {formatMissionTime(liveSample.t, false)}
          </span>
        {/if}
      </div>

      <div class="px-2.5 py-2 space-y-1 tabular-mono">
        <div class="flex justify-between gap-2">
          <span class="text-muted-foreground">Body</span>
          <span class="text-foreground font-medium truncate">
            {liveSample?.body || flight?.meta.body || focusBody}
          </span>
        </div>
        <div class="flex justify-between gap-2">
          <span class="text-muted-foreground">Phase</span>
          <span class="text-foreground truncate">
            {activePhase?.short_label || liveSample?.phase || '—'}
          </span>
        </div>
        <div class="flex justify-between gap-2">
          <span class="text-muted-foreground">Alt</span>
          <span class="text-foreground">
            {liveSample ? formatAltCompact(liveSample.alt) : '—'}
          </span>
        </div>
        <div class="flex justify-between gap-2">
          <span class="text-muted-foreground">Ap / Pe</span>
          <span class="text-foreground">
            {liveSample
              ? `${liveSample.ap_km.toFixed(1)} / ${liveSample.pe_km.toFixed(1)} km`
              : '—'}
          </span>
        </div>
        <div class="flex justify-between gap-2">
          <span class="text-muted-foreground">Inc</span>
          <span class="text-foreground">
            {liveSample?.inc != null ? `${liveSample.inc.toFixed(1)}°` : '—'}
          </span>
        </div>
        <div class="flex justify-between gap-2">
          <span class="text-muted-foreground">Vel</span>
          <span class="text-foreground">
            {liveSample ? `${(liveSample.ospd ?? liveSample.spd).toFixed(1)} m/s` : '—'}
          </span>
        </div>
        <div class="flex justify-between gap-2">
          <span class="text-muted-foreground">Stage dV</span>
          <span class="text-foreground">
            {liveSample?.dv != null ? `${Math.round(liveSample.dv).toLocaleString()} m/s` : '—'}
          </span>
        </div>
        <div class="flex justify-between gap-2">
          <span class="text-muted-foreground">Fuel</span>
          <span class="text-foreground">
            {#if liveSample?.fuel_pct != null}
              {Math.round(liveSample.fuel_pct)}%
            {:else if liveSample}
              {Math.round(liveSample.fuel).toLocaleString()} u
            {:else}
              —
            {/if}
          </span>
        </div>
      </div>

      {#if overlays.length > 0}
        <div class="px-2.5 py-1.5 border-t border-border">
          <div class="text-[9.5px] font-semibold uppercase tracking-wider text-muted-foreground mb-1">
            Overlays (UT Sync)
          </div>
          <div class="space-y-1 max-h-28 overflow-y-auto">
            {#if flight}
              <div class="flex items-center justify-between gap-1.5 text-[10.5px] text-foreground">
                <span class="inline-flex items-center gap-1.5 truncate">
                  <span class="w-2 h-2 rounded-full bg-foreground shrink-0"></span>
                  <span class="truncate">{flight.meta.vessel}</span>
                </span>
                <span class="text-[9.5px] text-zinc-500">primary</span>
              </div>
            {/if}
            {#each overlays as ov (ov.id)}
              <label
                class="flex items-center justify-between gap-1.5 text-[10.5px] cursor-pointer hover:text-foreground {ov.visible
                  ? 'text-foreground'
                  : 'text-muted-foreground'}"
              >
                <span class="inline-flex items-center gap-1.5 min-w-0">
                  <input
                    type="checkbox"
                    checked={ov.visible}
                    onchange={() => onToggleOverlay(ov.id)}
                    class="accent-zinc-200 cursor-pointer"
                  />
                  <span class="w-2 h-2 rounded-full shrink-0" style="background: {ov.color};"></span>
                  <span class="truncate">{ov.vessel}</span>
                </span>
              </label>
            {/each}
          </div>
        </div>
      {/if}
    </aside>

    <!-- Bottom-Left Orbit Controls Hint -->
    <div
      class="pointer-events-none absolute left-3 bottom-2.5 z-20 px-2 py-1 rounded-xs bg-background/80 border border-border/70 text-[10px] tabular-mono text-muted-foreground"
    >
      drag=orbit · scroll=zoom · 1–4=view · R=reset
      {#if terrain?.source === 'scansat' && viewMode !== 'transfer'}
        <span class="text-zinc-600 ml-1.5">|</span>
        <span class="ml-1.5 text-zinc-400">
          {terrain.body} SCANsat {terrain.decoded_min_alt_m.toFixed(0)}–{terrain.decoded_max_alt_m.toFixed(0)} m
        </span>
      {/if}
    </div>

    {#if loading || loadingTerrain}
      <div
        class="pointer-events-none absolute inset-0 z-30 flex items-center justify-center bg-background/40 backdrop-blur-[1px]"
      >
        <div
          class="flex items-center gap-2 px-3.5 py-2 rounded-sm bg-popover border border-border text-xs tabular-mono text-foreground shadow-xl"
        >
          <Loader2 class="w-3.5 h-3.5 animate-spin text-muted-foreground" />
          <span>{loading ? 'Loading flight...' : `Loading ${focusBody} SCANsat terrain...`}</span>
        </div>
      </div>
    {/if}

    {#if terrainError}
      <div
        class="absolute bottom-3 right-3 z-30 px-2.5 py-1.5 rounded-sm border border-[color:var(--status-warn-border)] bg-[color:var(--status-warn-bg)] text-[11px] text-amber-200"
      >
        Terrain fallback: {terrainError}
      </div>
    {/if}
  </div>
</div>
