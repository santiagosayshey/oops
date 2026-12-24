<script lang="ts">
  import { untrack } from "svelte";
  import * as THREE from "three";
  import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
  import { Maximize2, RotateCcw } from "lucide-svelte";
  import { mcStore, type TelemetryFramePacket } from "$lib/stores/mc.svelte";
  import { fetchTerrain, fetchTerrainCatalog } from "$lib/studio/api";
  import {
    bodyPositionAtUT,
    buildPlanetTerrainGeometry,
    computeApPeMeters,
    sampleKeplerConicMeters,
  } from "$lib/studio/orbital";
  import type { BodyCatalogEntry, TerrainPayload } from "$lib/studio/types";
  import type {
    Effective3DViewMode,
    Live3DViewMode,
    RunStatus,
    TrajectoryPoint,
    VesselTelemetry,
  } from "$lib/types/mc";
  import {
    classifyLiveViewMode,
    getBodyAtmoM,
    LivePoseInterpolator,
    resolveTrailPointInertialMeters,
  } from "./live3d";

  interface Props {
    runStatus?: RunStatus | null;
    broadcastMode?: boolean;
    resetTrigger?: number;
  }

  let { runStatus = null, broadcastMode = false, resetTrigger = 0 }: Props = $props();

  type GroundCamMode = "follow" | "free" | "surface";
  type OrbitalCamMode = "planet" | "follow";

  let groundCamMode = $state<GroundCamMode>("follow");
  let orbitalCamMode = $state<OrbitalCamMode>("planet");

  let containerEl: HTMLDivElement | undefined = $state();
  let canvasEl: HTMLCanvasElement | undefined = $state();

  // Terrain & bodies catalog cache (loaded lazily via Flight Replay's /api/terrain)
  let bodiesCatalog = $state.raw<Record<string, BodyCatalogEntry>>({});
  let currentTerrain = $state.raw<TerrainPayload | null>(null);
  let loadedTerrainBody = "";

  // Projected 2D pins for Orbital / Transfer modes (throttled ~10 Hz)
  interface ProjectedPin {
    id: string;
    label: string;
    sublabel?: string;
    color: string;
    x: number;
    y: number;
  }
  let projectedPins = $state.raw<ProjectedPin[]>([]);

  // Scene constants
  const M_TO_KM = 0.001;
  const WORLD_PLANET_R = 10.0;
  const BG_HEX = 0x09090b;
  const GRID_MINOR_HEX = 0x1c1c20;
  const GRID_MAJOR_HEX = 0x27272a;
  const GRID_AXIS_HEX = 0x3f3f46;
  const TRAIL_IDLE_HEX = 0xfafafa;
  const TRAIL_RUN_HEX = 0x22c55e;
  const SHADOW_HEX = 0x3f3f46;
  const STEM_HEX = 0x71717a;

  // Imperative Three.js runtime (completely outside Svelte reactivity)
  let renderer: THREE.WebGLRenderer | null = null;
  let scene: THREE.Scene | null = null;
  let camera: THREE.PerspectiveCamera | null = null;
  let controls: OrbitControls | null = null;
  let rafId = 0;

  // Sub-scene roots toggled cleanly inside the single WebGL context
  let groundRoot: THREE.Group | null = null;
  let orbitalRoot: THREE.Group | null = null;
  let transferRoot: THREE.Group | null = null;

  // Ground scene objects
  let gridGroup: THREE.Group | null = null;
  let groundVesselGroup: THREE.Group | null = null;
  let groundPlumeMesh: THREE.Mesh | null = null;
  let groundPlumeMat: THREE.MeshBasicMaterial | null = null;
  let groundVelLine: THREE.Line | null = null;
  let groundVelGeom: THREE.BufferGeometry | null = null;
  let dropStemLine: THREE.Line | null = null;
  let dropStemGeom: THREE.BufferGeometry | null = null;
  let groundRingGroup: THREE.Group | null = null;
  let originMarkerMesh: THREE.Mesh | null = null;
  let groundTrailLine: THREE.Line | null = null;
  let groundTrailGeom: THREE.BufferGeometry | null = null;
  let groundTrailMat: THREE.LineBasicMaterial | null = null;
  let shadowLine: THREE.Line | null = null;
  let shadowGeom: THREE.BufferGeometry | null = null;
  let groundTrailCapacity = 0;

  // Orbital scene objects
  let orbitalStaticGroup: THREE.Group | null = null;
  let orbitalPlanetGroup: THREE.Group | null = null;
  let orbitalVesselGroup: THREE.Group | null = null;
  let orbitalPlumeMesh: THREE.Mesh | null = null;
  let orbitalPlumeMat: THREE.MeshBasicMaterial | null = null;
  let orbitalVelLine: THREE.Line | null = null;
  let orbitalVelGeom: THREE.BufferGeometry | null = null;
  let osculatingLine: THREE.Line | null = null;
  let apMarkerMesh: THREE.Mesh | null = null;
  let peMarkerMesh: THREE.Mesh | null = null;
  let orbitalTrailLine: THREE.Line | null = null;
  let orbitalTrailGeom: THREE.BufferGeometry | null = null;
  let orbitalTrailMat: THREE.LineBasicMaterial | null = null;
  let orbitalTrailCapacity = 0;
  let orbitalBuiltBody = "";
  let orbitalBuiltTerrainSource = "";
  let orbitalScale = WORLD_PLANET_R / 600_000;
  let orbitalBodyRadiusM = 600_000;
  let lastOscUpdateMs = 0;
  let apWorldPos: THREE.Vector3 | null = null;
  let peWorldPos: THREE.Vector3 | null = null;
  let apLabelText = "";
  let peLabelText = "";

  // Transfer scene objects
  let transferStaticGroup: THREE.Group | null = null;
  let transferDynamicGroup: THREE.Group | null = null;
  let transferBodyNodes = new Map<string, { group: THREE.Group; entry: BodyCatalogEntry }>();
  let transferVesselGlyph: THREE.Group | null = null;
  let transferOscLine: THREE.Line | null = null;
  let transferTrailLine: THREE.Line | null = null;
  let transferTrailGeom: THREE.BufferGeometry | null = null;
  let transferTrailMat: THREE.LineBasicMaterial | null = null;
  let transferTrailCapacity = 0;
  let transferParentBody = "Kerbin";
  let transferBuiltKey = "";
  let transferScale = 24.0 / 47_000_000;
  let lastTransferOscUpdateMs = 0;

  // Grid & trail incremental caches
  let currentGridStepKm = -1;
  let currentGridSizeKm = 10;
  let currentGridCenterX = Number.NaN;
  let currentGridCenterZ = Number.NaN;
  let currentSpanKm = 2.0;

  let syncedTrailResetSeq = -1;
  let syncedGroundCount = 0;
  let syncedOrbitalCount = 0;
  let syncedTransferCount = 0;
  let syncedTrailBody = "";

  // Smooth 20 Hz interpolator & active tracking state
  const interpolator = new LivePoseInterpolator();
  let latestVessel: VesselTelemetry | null = null;
  let latestTrailRef: readonly TrajectoryPoint[] = [];
  let latestTrailResetSeq = 0;
  let latestRunStatus: RunStatus | null = null;
  let autoClassifiedMode: Effective3DViewMode = "ground";
  let activeRenderedMode: Effective3DViewMode = "ground";
  let activeBodyName = "";

  let hasFramedGround = false;
  let hasFramedOrbital = false;
  let hasFramedTransfer = false;
  let lastCamTrackGroundPos: THREE.Vector3 | null = null;
  let lastCamTrackOrbitalPos: THREE.Vector3 | null = null;

  // FPS & pin projection throttling
  let lastStatsPushMs = 0;
  let lastPinPushMs = 0;
  let fpsFrameCount = 0;
  let fpsWindowStartMs = 0;

  // Reusable scratch objects (zero per-frame allocations)
  const _velDirScratch = new THREE.Vector3();
  const _projScratch = new THREE.Vector3();
  const _orbPosScratch = new THREE.Vector3();
  const _transferPosScratch = new THREE.Vector3();

  // Reactive HUD summary (derived from throttled store)
  const vessel = $derived(mcStore.displayTelemetry.vessel);
  const trailCount = $derived(mcStore.trailLength);
  const viewMode = $derived(mcStore.live3dViewMode);
  const effectiveMode = $derived(mcStore.effective3dViewMode);

  // Formatters
  function formatAlt(m: number): string {
    const abs = Math.abs(m);
    if (abs >= 1_000_000) return `${(m / 1_000_000).toFixed(2)} Mm`;
    if (abs >= 10_000) return `${(m / 1_000).toFixed(1)} km`;
    if (abs >= 1_000) return `${(m / 1_000).toFixed(2)} km`;
    return `${Math.round(m)} m`;
  }

  function formatSpeed(ms: number): string {
    if (!Number.isFinite(ms)) return "—";
    return Math.abs(ms) >= 1000 ? `${Math.round(ms).toLocaleString()} m/s` : `${ms.toFixed(1)} m/s`;
  }

  function formatHeading(deg: number): string {
    const norm = ((deg % 360) + 360) % 360;
    return `${Math.round(norm).toString().padStart(3, "0")}°`;
  }

  function formatPitch(deg: number): string {
    const sign = deg >= 0 ? "+" : "";
    return `${sign}${deg.toFixed(1)}°`;
  }

  function pointYMeters(p: TrajectoryPoint): number {
    if (Number.isFinite(p.alt_agl) && p.alt_agl > 0) return p.alt_agl;
    if (Number.isFinite(p.y) && p.y !== 0) return Math.max(0, p.y);
    return Math.max(0, p.alt_agl || 0);
  }

  function disposeObjectTree(root: THREE.Object3D | null): void {
    if (!root) return;
    root.traverse((obj) => {
      if (
        obj instanceof THREE.Mesh ||
        obj instanceof THREE.Line ||
        obj instanceof THREE.LineSegments ||
        obj instanceof THREE.LineLoop ||
        obj instanceof THREE.Points
      ) {
        obj.geometry?.dispose();
        const mat = obj.material;
        if (Array.isArray(mat)) {
          for (const m of mat) m.dispose();
        } else {
          mat?.dispose();
        }
      }
    });
  }

  function clearGroup(grp: THREE.Group | null): void {
    if (!grp) return;
    while (grp.children.length > 0) {
      const child = grp.children[0];
      grp.remove(child);
      disposeObjectTree(child);
    }
  }

  function makeCircleGeometry(
    radius: number,
    segments = 128,
    plane: "xz" | "xy" = "xz",
  ): THREE.BufferGeometry {
    const pts: number[] = [];
    for (let i = 0; i <= segments; i++) {
      const a = (i / segments) * Math.PI * 2;
      if (plane === "xz") {
        pts.push(radius * Math.cos(a), 0, -radius * Math.sin(a));
      } else {
        pts.push(radius * Math.cos(a), radius * Math.sin(a), 0);
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    return g;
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

    for (const latDeg of [-60, -30, 0, 30, 60]) {
      const lat = (latDeg * Math.PI) / 180;
      const r = radius * Math.cos(lat);
      const y = radius * Math.sin(lat);
      const line = new THREE.Line(makeCircleGeometry(r, 96, "xz"), latDeg === 0 ? eqMat : lineMat);
      line.position.y = y;
      g.add(line);
    }

    for (let lonDeg = 0; lonDeg < 180; lonDeg += 30) {
      const pts: number[] = [];
      const lon = (lonDeg * Math.PI) / 180;
      for (let i = 0; i <= 72; i++) {
        const theta = (i / 72) * Math.PI * 2;
        pts.push(
          radius * Math.cos(theta) * Math.cos(lon),
          radius * Math.sin(theta),
          -radius * Math.cos(theta) * Math.sin(lon),
        );
      }
      const geom = new THREE.BufferGeometry();
      geom.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
      g.add(new THREE.Line(geom, lineMat));
    }
    return g;
  }

  function buildEquatorialGrid(innerR: number, outerR: number): THREE.Group {
    const g = new THREE.Group();
    const mat = new THREE.LineBasicMaterial({
      color: 0x3f3f46,
      transparent: true,
      opacity: 0.34,
    });
    const steps = 4;
    for (let i = 1; i <= steps; i++) {
      const r = innerR + ((outerR - innerR) * i) / steps;
      g.add(new THREE.Line(makeCircleGeometry(r, 96, "xz"), mat));
    }
    const radialPts: number[] = [];
    for (let i = 0; i < 8; i++) {
      const a = (i / 8) * Math.PI * 2;
      radialPts.push(innerR * Math.cos(a), 0, -innerR * Math.sin(a));
      radialPts.push(outerR * Math.cos(a), 0, -outerR * Math.sin(a));
    }
    const rg = new THREE.BufferGeometry();
    rg.setAttribute("position", new THREE.Float32BufferAttribute(radialPts, 3));
    g.add(new THREE.LineSegments(rg, mat));
    return g;
  }

  function buildVesselMarker(): {
    root: THREE.Group;
    plume: THREE.Mesh;
    plumeMat: THREE.MeshBasicMaterial;
  } {
    const root = new THREE.Group();

    const hullMat = new THREE.MeshStandardMaterial({
      color: 0xfafafa,
      roughness: 0.32,
      metalness: 0.25,
      emissive: 0x27272a,
      emissiveIntensity: 0.55,
    });
    const finMat = new THREE.MeshStandardMaterial({
      color: 0xa1a1aa,
      roughness: 0.45,
      metalness: 0.3,
      emissive: 0x18181b,
      emissiveIntensity: 0.4,
    });
    const edgeMat = new THREE.LineBasicMaterial({
      color: 0x09090b,
      transparent: true,
      opacity: 0.65,
    });

    const noseGeom = new THREE.ConeGeometry(0.24, 0.92, 4);
    noseGeom.rotateY(Math.PI / 4);
    noseGeom.rotateX(-Math.PI / 2);
    const nose = new THREE.Mesh(noseGeom, hullMat);
    nose.position.z = -0.34;
    root.add(nose);

    const noseEdges = new THREE.LineSegments(new THREE.EdgesGeometry(noseGeom), edgeMat);
    noseEdges.position.copy(nose.position);
    root.add(noseEdges);

    const coreGeom = new THREE.CylinderGeometry(0.24, 0.19, 0.56, 4);
    coreGeom.rotateY(Math.PI / 4);
    coreGeom.rotateX(Math.PI / 2);
    const core = new THREE.Mesh(coreGeom, finMat);
    core.position.z = 0.4;
    root.add(core);

    const wingShape = new THREE.Shape();
    wingShape.moveTo(0, 0.2);
    wingShape.lineTo(0.62, -0.34);
    wingShape.lineTo(0.62, -0.46);
    wingShape.lineTo(0, -0.18);
    wingShape.lineTo(-0.62, -0.46);
    wingShape.lineTo(-0.62, -0.34);
    wingShape.closePath();
    const wingGeom = new THREE.ExtrudeGeometry(wingShape, {
      depth: 0.035,
      bevelEnabled: false,
    });
    wingGeom.rotateX(-Math.PI / 2);
    const wings = new THREE.Mesh(wingGeom, finMat);
    wings.position.set(0, -0.017, 0.22);
    root.add(wings);

    const dorsalGeom = new THREE.BoxGeometry(0.035, 0.28, 0.34);
    const dorsal = new THREE.Mesh(dorsalGeom, hullMat);
    dorsal.position.set(0, 0.16, 0.42);
    root.add(dorsal);

    const plumeGeom = new THREE.ConeGeometry(0.14, 1.05, 8);
    plumeGeom.translate(0, -0.525, 0);
    plumeGeom.rotateX(-Math.PI / 2);
    const plumeMat = new THREE.MeshBasicMaterial({
      color: TRAIL_IDLE_HEX,
      transparent: true,
      opacity: 0.8,
      depthWrite: false,
    });
    const plume = new THREE.Mesh(plumeGeom, plumeMat);
    plume.position.z = 0.7;
    plume.visible = false;
    root.add(plume);

    return { root, plume, plumeMat };
  }

  function buildGroundRing(): THREE.Group {
    const grp = new THREE.Group();
    const ringGeom = new THREE.RingGeometry(0.32, 0.4, 32);
    ringGeom.rotateX(-Math.PI / 2);
    const ringMat = new THREE.MeshBasicMaterial({
      color: 0xa1a1aa,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.55,
      depthWrite: false,
    });
    grp.add(new THREE.Mesh(ringGeom, ringMat));

    const crossPts = new Float32Array([
      -0.55, 0, 0, -0.22, 0, 0,
      0.22, 0, 0, 0.55, 0, 0,
      0, 0, -0.55, 0, 0, -0.22,
      0, 0, 0.22, 0, 0, 0.55,
    ]);
    const crossGeom = new THREE.BufferGeometry();
    crossGeom.setAttribute("position", new THREE.BufferAttribute(crossPts, 3));
    const crossMat = new THREE.LineBasicMaterial({
      color: 0x71717a,
      transparent: true,
      opacity: 0.65,
      depthWrite: false,
    });
    grp.add(new THREE.LineSegments(crossGeom, crossMat));
    return grp;
  }

  function pickMajorStepKm(spanKm: number): number {
    const targetStep = Math.max(0.05, spanKm / 12);
    const steps = [0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500];
    for (const s of steps) {
      if (s >= targetStep) return s;
    }
    return 500;
  }

  function rebuildGridIfNeeded(centerX: number, centerZ: number, spanKm: number): void {
    if (!gridGroup || !scene) return;
    const majorStep = pickMajorStepKm(spanKm);
    const snapUnit = majorStep * 4;
    const snappedX = Math.round(centerX / snapUnit) * snapUnit;
    const snappedZ = Math.round(centerZ / snapUnit) * snapUnit;

    // Hysteresis: skip rebuild if vessel is still comfortably inside the active grid
    if (
      currentGridStepKm > 0 &&
      majorStep === currentGridStepKm &&
      Number.isFinite(currentGridCenterX) &&
      Math.abs(centerX - currentGridCenterX) < majorStep * 3.5 &&
      Math.abs(centerZ - currentGridCenterZ) < majorStep * 3.5
    ) {
      return;
    }

    disposeObjectTree(gridGroup);
    gridGroup.clear();

    currentGridStepKm = majorStep;
    currentGridCenterX = snappedX;
    currentGridCenterZ = snappedZ;

    const majorHalfCount = 12;
    const subDivs = 4;
    const minorStep = majorStep / subDivs;
    const halfSize = majorHalfCount * majorStep;
    currentGridSizeKm = halfSize * 2;

    const minorPts: number[] = [];
    const majorPts: number[] = [];
    const totalHalfMinor = majorHalfCount * subDivs;

    for (let i = -totalHalfMinor; i <= totalHalfMinor; i++) {
      const offset = i * minorStep;
      const isMajor = i % subDivs === 0;
      const bucket = isMajor ? majorPts : minorPts;
      bucket.push(offset, 0, -halfSize, offset, 0, halfSize);
      bucket.push(-halfSize, 0, offset, halfSize, 0, offset);
    }

    const minorGeom = new THREE.BufferGeometry();
    minorGeom.setAttribute("position", new THREE.Float32BufferAttribute(minorPts, 3));
    gridGroup.add(
      new THREE.LineSegments(
        minorGeom,
        new THREE.LineBasicMaterial({
          color: GRID_MINOR_HEX,
          transparent: true,
          opacity: 0.72,
          depthWrite: false,
        }),
      ),
    );

    const majorGeom = new THREE.BufferGeometry();
    majorGeom.setAttribute("position", new THREE.Float32BufferAttribute(majorPts, 3));
    gridGroup.add(
      new THREE.LineSegments(
        majorGeom,
        new THREE.LineBasicMaterial({
          color: GRID_MAJOR_HEX,
          transparent: true,
          opacity: 0.92,
          depthWrite: false,
        }),
      ),
    );

    const axisLen = majorStep * 2;
    const axisGeom = new THREE.BufferGeometry();
    axisGeom.setAttribute(
      "position",
      new THREE.Float32BufferAttribute(
        [-axisLen, 0.0005, 0, axisLen, 0.0005, 0, 0, 0.0005, -axisLen, 0, 0.0005, axisLen],
        3,
      ),
    );
    gridGroup.add(
      new THREE.LineSegments(
        axisGeom,
        new THREE.LineBasicMaterial({
          color: GRID_AXIS_HEX,
          transparent: true,
          opacity: 0.85,
          depthWrite: false,
        }),
      ),
    );

    gridGroup.position.set(snappedX, 0, snappedZ);

    if (activeRenderedMode === "ground") {
      const fogDensity = Math.min(0.18, Math.max(0.00008, 0.52 / Math.max(2, currentGridSizeKm)));
      scene.fog = new THREE.FogExp2(BG_HEX, fogDensity);
    }
  }

  function ensureGroundTrailBuffers(minCount: number): void {
    if (!groundTrailGeom || !shadowGeom || minCount <= groundTrailCapacity) return;
    const nextCap = Math.max(1024, Math.pow(2, Math.ceil(Math.log2(minCount + 64))));
    groundTrailCapacity = nextCap;

    const trailAttr = new THREE.BufferAttribute(new Float32Array(nextCap * 3), 3);
    trailAttr.setUsage(THREE.DynamicDrawUsage);
    groundTrailGeom.setAttribute("position", trailAttr);

    const shadowAttr = new THREE.BufferAttribute(new Float32Array(nextCap * 3), 3);
    shadowAttr.setUsage(THREE.DynamicDrawUsage);
    shadowGeom.setAttribute("position", shadowAttr);
  }

  function ensureLineBuffer(
    geom: THREE.BufferGeometry | null,
    currentCap: number,
    minCount: number,
  ): number {
    if (!geom || minCount <= currentCap) return currentCap;
    const nextCap = Math.max(1024, Math.pow(2, Math.ceil(Math.log2(minCount + 64))));
    const attr = new THREE.BufferAttribute(new Float32Array(nextCap * 3), 3);
    attr.setUsage(THREE.DynamicDrawUsage);
    geom.setAttribute("position", attr);
    return nextCap;
  }

  function requestTerrainForBody(bodyName: string): void {
    const clean = (bodyName || "Kerbin").trim();
    if (!clean || clean.toLowerCase() === loadedTerrainBody.toLowerCase()) return;
    loadedTerrainBody = clean;
    fetchTerrain(clean)
      .then((payload) => {
        if (payload.body.toLowerCase() === loadedTerrainBody.toLowerCase()) {
          currentTerrain = payload;
          rebuildOrbitalBodyIfNeeded(clean, payload);
        }
      })
      .catch(() => {
        // Fallback smooth sphere already rendered
      });
  }

  function rebuildOrbitalBodyIfNeeded(bodyName: string, terrainData: TerrainPayload | null): void {
    if (!orbitalStaticGroup || !orbitalPlanetGroup) return;
    const clean = bodyName || "Kerbin";
    const matchTerrain =
      terrainData && terrainData.body.toLowerCase() === clean.toLowerCase() ? terrainData : null;
    const srcTag = matchTerrain ? matchTerrain.source : "smooth";
    if (orbitalBuiltBody === clean && orbitalBuiltTerrainSource === srcTag) return;

    orbitalBuiltBody = clean;
    orbitalBuiltTerrainSource = srcTag;

    clearGroup(orbitalStaticGroup);
    clearGroup(orbitalPlanetGroup);

    const cat = bodiesCatalog[clean];
    const radiusM = matchTerrain?.radius_m ?? cat?.radius_m ?? latestVessel?.body_radius_m ?? 600_000;
    const atmoM = matchTerrain?.atmo_m ?? getBodyAtmoM(clean, cat);
    const scale = WORLD_PLANET_R / Math.max(1000, radiusM);
    orbitalScale = scale;
    orbitalBodyRadiusM = radiusM;

    const tPayload: TerrainPayload = matchTerrain ?? {
      body: clean,
      radius_m: radiusM,
      mu: cat?.mu ?? 3.5316e12,
      atmo_m: atmoM,
      parent: cat?.parent ?? "Sun",
      sma_m: cat?.sma_m ?? 0,
      ecc: cat?.ecc ?? 0,
      inc_deg: cat?.inc_deg ?? 0,
      lan_deg: cat?.lan_deg ?? 0,
      argp_deg: cat?.argp_deg ?? 0,
      ma0_rad: cat?.ma0_rad ?? 0,
      rot_period_s: cat?.rot_period_s ?? 21_549,
      min_alt_m: cat?.min_alt_m ?? 0,
      max_alt_m: cat?.max_alt_m ?? 6000,
      color: cat?.color ?? "#d4d4d8",
      source: "smooth",
      width: 0,
      height: 0,
      heights_b64: "",
      raw_min: 0,
      raw_max: 0,
      decoded_min_alt_m: 0,
      decoded_max_alt_m: 0,
      filename: null,
    };

    const useScansat = tPayload.source === "scansat";
    const planetGeom = buildPlanetTerrainGeometry(tPayload, scale, useScansat, 1);

    // Monochrome X-ray translucent contour terrain + crisp ridge wireframe + graticule (matches Flight Replay)
    orbitalPlanetGroup.add(
      new THREE.Mesh(
        planetGeom,
        new THREE.MeshStandardMaterial({
          vertexColors: true,
          roughness: 0.9,
          metalness: 0.05,
          transparent: true,
          opacity: 0.22,
          depthWrite: false,
        }),
      ),
    );
    orbitalPlanetGroup.add(
      new THREE.Mesh(
        planetGeom.clone(),
        new THREE.MeshBasicMaterial({
          vertexColors: true,
          wireframe: true,
          transparent: true,
          opacity: useScansat ? 0.36 : 0.22,
          depthWrite: false,
        }),
      ),
    );
    orbitalPlanetGroup.add(buildGraticuleGroup(WORLD_PLANET_R * 1.003));

    // Atmosphere shell + ceiling ring
    if (atmoM > 0) {
      const atmoR = (radiusM + atmoM) * scale;
      const atmoColor =
        clean.toLowerCase() === "duna"
          ? 0xfca5a5
          : clean.toLowerCase() === "eve"
            ? 0xc084fc
            : 0x93c5fd;
      orbitalStaticGroup.add(
        new THREE.Mesh(
          new THREE.SphereGeometry(atmoR, 64, 32),
          new THREE.MeshBasicMaterial({
            color: atmoColor,
            transparent: true,
            opacity: 0.08,
            side: THREE.BackSide,
            depthWrite: false,
          }),
        ),
      );
      orbitalStaticGroup.add(
        new THREE.Line(
          makeCircleGeometry(atmoR, 128, "xz"),
          new THREE.LineBasicMaterial({
            color: atmoColor,
            transparent: true,
            opacity: 0.28,
          }),
        ),
      );
    }

    // Terminator ring + equatorial reference grid
    const termLine = new THREE.Line(
      makeCircleGeometry(WORLD_PLANET_R * 1.015, 128, "xy"),
      new THREE.LineBasicMaterial({
        color: 0xfde68a,
        transparent: true,
        opacity: 0.26,
      }),
    );
    termLine.rotation.y = Math.PI * 0.25;
    orbitalStaticGroup.add(termLine);
    orbitalStaticGroup.add(buildEquatorialGrid(WORLD_PLANET_R * 1.15, WORLD_PLANET_R * 2.8));

    // Force orbital trail re-project onto the new body scale
    syncedOrbitalCount = 0;
  }

  function isInterplanetaryBody(bodyName: string, nextBody?: string | null): boolean {
    const low = (bodyName || "Kerbin").toLowerCase();
    const nxt = (nextBody || "").toLowerCase();
    const ip = new Set(["sun", "duna", "ike", "eve", "gilly", "jool", "moho", "dres", "laythe", "vall", "tylo", "eeloo"]);
    return ip.has(low) || ip.has(nxt);
  }

  function rebuildTransferSceneIfNeeded(bodyName: string, nextBody?: string | null): void {
    if (!transferStaticGroup || !transferDynamicGroup) return;
    const interplanetary = isInterplanetaryBody(bodyName, nextBody);
    const parentName = interplanetary ? "Sun" : "Kerbin";
    const hasCat = Object.keys(bodiesCatalog).length > 0 ? "cat" : "min";
    const key = `${parentName}:${hasCat}`;
    if (transferBuiltKey === key) return;

    transferBuiltKey = key;
    transferParentBody = parentName;
    clearGroup(transferStaticGroup);
    for (const { group } of transferBodyNodes.values()) {
      transferDynamicGroup.remove(group);
      disposeObjectTree(group);
    }
    transferBodyNodes.clear();

    const parentInfo: BodyCatalogEntry = bodiesCatalog[parentName] ?? {
      body: parentName,
      radius_m: interplanetary ? 261_600_000 : 600_000,
      mu: interplanetary ? 1.1723328e18 : 3.5316e12,
      atmo_m: interplanetary ? 600_000 : 70_000,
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
      color: interplanetary ? "#fde68a" : "#93c5fd",
    };

    const childNames = interplanetary
      ? ["Moho", "Eve", "Kerbin", "Duna", "Jool"]
      : ["Mun", "Minmus"];
    const fallbackChildren: Record<string, BodyCatalogEntry> = {
      Mun: {
        body: "Mun",
        radius_m: 200_000,
        mu: 6.5138398e10,
        atmo_m: 0,
        parent: "Kerbin",
        sma_m: 12_000_000,
        ecc: 0,
        inc_deg: 0,
        lan_deg: 0,
        argp_deg: 0,
        ma0_rad: 1.7,
        rot_period_s: 138_984,
        min_alt_m: -248,
        max_alt_m: 7061,
        color: "#d4d4d8",
      },
      Minmus: {
        body: "Minmus",
        radius_m: 60_000,
        mu: 1.7658e9,
        atmo_m: 0,
        parent: "Kerbin",
        sma_m: 47_000_000,
        ecc: 0,
        inc_deg: 6.0,
        lan_deg: 78.0,
        argp_deg: 38.0,
        ma0_rad: 0.9,
        rot_period_s: 40_400,
        min_alt_m: 0,
        max_alt_m: 5725,
        color: "#99f6e4",
      },
    };
    const children = childNames
      .map((n) => bodiesCatalog[n] ?? fallbackChildren[n])
      .filter((e): e is BodyCatalogEntry => Boolean(e));

    const maxOrbitM = Math.max(12_000_000, ...children.map((c) => c.sma_m * (1 + c.ecc)));
    transferScale = 24.0 / maxOrbitM;

    transferStaticGroup.add(buildEquatorialGrid(3.0, 28.0));

    const parentR = Math.max(1.3, Math.min(2.4, parentInfo.radius_m * transferScale * 4));
    transferStaticGroup.add(
      new THREE.Mesh(
        new THREE.SphereGeometry(parentR, 32, 18),
        new THREE.MeshBasicMaterial({
          color: parentInfo.color,
          wireframe: true,
          transparent: true,
          opacity: 0.5,
        }),
      ),
    );
    transferStaticGroup.add(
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
        posArr[i * 3] = conicPts[i][0] * transferScale;
        posArr[i * 3 + 1] = conicPts[i][1] * transferScale;
        posArr[i * 3 + 2] = conicPts[i][2] * transferScale;
      }
      const og = new THREE.BufferGeometry();
      og.setAttribute("position", new THREE.BufferAttribute(posArr, 3));
      transferStaticGroup.add(
        new THREE.Line(
          og,
          new THREE.LineBasicMaterial({
            color: child.color,
            transparent: true,
            opacity: 0.36,
          }),
        ),
      );

      const childR = Math.max(0.55, Math.min(1.2, (child.radius_m / 200_000) * 0.75 + 0.45));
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
      cGrp.add(
        new THREE.Line(
          makeCircleGeometry(childR * 1.55, 48, "xz"),
          new THREE.LineBasicMaterial({
            color: child.color,
            transparent: true,
            opacity: 0.45,
          }),
        ),
      );
      transferDynamicGroup.add(cGrp);
      transferBodyNodes.set(child.body, { group: cGrp, entry: child });
    }

    syncedTransferCount = 0;
  }

  function bodyOffsetInTransferMeters(bodyName: string, ut: number): [number, number, number] {
    const parentInfo = bodiesCatalog[transferParentBody];
    const parentMu = parentInfo?.mu ?? (transferParentBody === "Sun" ? 1.1723328e18 : 3.5316e12);
    if (bodyName.toLowerCase() === transferParentBody.toLowerCase()) {
      return [0, 0, 0];
    }
    const bInfo = bodiesCatalog[bodyName];
    if (bInfo && bInfo.parent && bInfo.parent.toLowerCase() === transferParentBody.toLowerCase()) {
      return bodyPositionAtUT(bInfo, parentMu, ut);
    }
    if (bInfo && bInfo.parent) {
      const mid = bodiesCatalog[bInfo.parent];
      if (mid && mid.parent && mid.parent.toLowerCase() === transferParentBody.toLowerCase()) {
        const midPos = bodyPositionAtUT(mid, parentMu, ut);
        const subPos = bodyPositionAtUT(bInfo, mid.mu, ut);
        return [midPos[0] + subPos[0], midPos[1] + subPos[1], midPos[2] + subPos[2]];
      }
    }
    return [0, 0, 0];
  }

  function updateSubSceneVisibility(mode: Effective3DViewMode, reframe = false): void {
    const prevMode = activeRenderedMode;
    activeRenderedMode = mode;

    if (groundRoot) groundRoot.visible = mode === "ground";
    if (orbitalRoot) orbitalRoot.visible = mode === "orbital";
    if (transferRoot) transferRoot.visible = mode === "transfer";

    if (scene) {
      if (mode === "ground") {
        const fogDensity = Math.min(0.18, Math.max(0.00008, 0.52 / Math.max(2, currentGridSizeKm)));
        scene.fog = new THREE.FogExp2(BG_HEX, fogDensity);
      } else {
        scene.fog = null;
      }
    }

    if (mode === "orbital") {
      const bName = latestVessel?.body || "Kerbin";
      requestTerrainForBody(bName);
      rebuildOrbitalBodyIfNeeded(bName, currentTerrain);
      if (reframe || prevMode !== "orbital" || !hasFramedOrbital) {
        frameCameraForCurrentMode();
        hasFramedOrbital = true;
      }
    } else if (mode === "transfer") {
      const bName = latestVessel?.body || "Kerbin";
      rebuildTransferSceneIfNeeded(bName, latestVessel?.next_orbit?.body ?? null);
      if (reframe || prevMode !== "transfer" || !hasFramedTransfer) {
        frameCameraForCurrentMode();
        hasFramedTransfer = true;
      }
    } else {
      if (reframe || prevMode !== "ground" || (!hasFramedGround && interpolator.out.valid)) {
        frameCameraForCurrentMode();
        if (interpolator.out.valid) hasFramedGround = true;
      }
    }

    if (mode === "ground" && projectedPins.length > 0) {
      projectedPins = [];
    }
  }

  function frameCameraForCurrentMode(): void {
    if (!camera || !controls) return;

    if (activeRenderedMode === "orbital") {
      controls.minDistance = WORLD_PLANET_R * 1.12;
      controls.maxDistance = 280;
      if (orbitalCamMode === "follow" && interpolator.out.valid) {
        const p = _orbPosScratch.copy(interpolator.out.inertPos).multiplyScalar(orbitalScale);
        controls.target.copy(p);
        const dir = p.lengthSq() > 1e-4 ? p.clone().normalize() : new THREE.Vector3(1, 0.5, 1).normalize();
        camera.position.copy(p).addScaledVector(dir, 5.5).add(new THREE.Vector3(2.2, 2.6, 2.2));
        lastCamTrackOrbitalPos = p.clone();
      } else {
        const apR =
          latestVessel && Number.isFinite(latestVessel.apoapsis_m) && latestVessel.apoapsis_m > 0
            ? (orbitalBodyRadiusM + latestVessel.apoapsis_m) * orbitalScale
            : WORLD_PLANET_R * 1.3;
        const dist = Math.max(24, Math.min(95, apR * 2.15));
        controls.target.set(0, 0, 0);
        camera.position.set(dist * 0.76, dist * 0.48, dist * 0.82);
        lastCamTrackOrbitalPos = null;
      }
      controls.update();
      return;
    }

    if (activeRenderedMode === "transfer") {
      controls.minDistance = 2.0;
      controls.maxDistance = 320;
      controls.target.set(0, 0, 0);
      camera.position.set(22, 26, 30);
      controls.update();
      return;
    }

    // Ground ENU mode
    controls.minDistance = 0.03;
    controls.maxDistance = 6000;
    const target = interpolator.out.valid ? interpolator.out.groundPos.clone() : new THREE.Vector3(0, 0, 0);
    const altKm = Math.max(0, target.y);
    const dist = Math.max(0.45, Math.min(350, Math.max(currentSpanKm * 0.85, altKm * 1.15, 0.8)));

    if (groundCamMode === "surface") {
      const hdgRad = ((latestVessel?.heading_deg ?? 90) * Math.PI) / 180;
      const surfDist = Math.max(0.35, Math.min(80, Math.max(altKm * 1.6, currentSpanKm * 0.45, 0.75)));
      const az = hdgRad + Math.PI * 0.78;
      controls.target.set(target.x, Math.max(0, altKm * 0.42), target.z);
      camera.position.set(
        target.x + Math.sin(az) * surfDist,
        Math.max(0.06, Math.min(altKm * 0.45 + surfDist * 0.16, altKm + surfDist * 0.22)),
        target.z - Math.cos(az) * surfDist,
      );
    } else {
      controls.target.copy(target);
      camera.position.set(
        target.x - dist * 0.78,
        target.y + Math.max(dist * 0.56, 0.32),
        target.z + dist * 0.92,
      );
    }
    controls.update();
    if (interpolator.out.valid) {
      lastCamTrackGroundPos = target.clone();
    }
  }

  function updateOsculatingConic(v: VesselTelemetry, nowMs: number): void {
    const hasKepler =
      Number.isFinite(v.sma_m) &&
      Math.abs(v.sma_m) > 1000 &&
      Number.isFinite(v.ecc) &&
      v.ecc >= 0;

    // Update Orbital osculating conic + Ap/Pe markers
    if (activeRenderedMode === "orbital" && osculatingLine && apMarkerMesh && peMarkerMesh) {
      if (nowMs - lastOscUpdateMs >= 160) {
        lastOscUpdateMs = nowMs;
        if (hasKepler && v.alt_asl_m > 1000) {
          const maxR = Math.max(orbitalBodyRadiusM * 8, Math.abs(v.sma_m) * 2.5);
          const conic = sampleKeplerConicMeters(v.sma_m, v.ecc, v.inc_deg, v.lan_deg, v.argp_deg, 128, maxR);
          if (conic.length >= 2) {
            const arr = new Float32Array(conic.length * 3);
            for (let i = 0; i < conic.length; i++) {
              arr[i * 3] = conic[i][0] * orbitalScale;
              arr[i * 3 + 1] = conic[i][1] * orbitalScale;
              arr[i * 3 + 2] = conic[i][2] * orbitalScale;
            }
            osculatingLine.geometry.dispose();
            const g = new THREE.BufferGeometry();
            g.setAttribute("position", new THREE.BufferAttribute(arr, 3));
            osculatingLine.geometry = g;
            osculatingLine.computeLineDistances();
            osculatingLine.visible = true;

            const { ap, pe } = computeApPeMeters(v.sma_m, v.ecc, v.inc_deg, v.lan_deg, v.argp_deg);
            peWorldPos = new THREE.Vector3(pe[0] * orbitalScale, pe[1] * orbitalScale, pe[2] * orbitalScale);
            peMarkerMesh.position.copy(peWorldPos);
            peMarkerMesh.visible = v.periapsis_m > -orbitalBodyRadiusM * 0.4;
            peLabelText = `Pe ${formatAlt(v.periapsis_m)}`;

            if (ap && v.ecc < 0.995) {
              apWorldPos = new THREE.Vector3(ap[0] * orbitalScale, ap[1] * orbitalScale, ap[2] * orbitalScale);
              apMarkerMesh.position.copy(apWorldPos);
              apMarkerMesh.visible = true;
              apLabelText = `Ap ${formatAlt(v.apoapsis_m)}`;
            } else {
              apWorldPos = null;
              apMarkerMesh.visible = false;
              apLabelText = "";
            }
          } else {
            osculatingLine.visible = false;
            apMarkerMesh.visible = false;
            peMarkerMesh.visible = false;
            apWorldPos = null;
            peWorldPos = null;
          }
        } else {
          osculatingLine.visible = false;
          apMarkerMesh.visible = false;
          peMarkerMesh.visible = false;
          apWorldPos = null;
          peWorldPos = null;
        }
      }
    }

    // Update Transfer osculating conic (when orbiting the transfer parent body directly)
    if (activeRenderedMode === "transfer" && transferOscLine && nowMs - lastTransferOscUpdateMs >= 200) {
      lastTransferOscUpdateMs = nowMs;
      if (hasKepler && v.body.toLowerCase() === transferParentBody.toLowerCase()) {
        const maxR = Math.max(50_000_000, Math.abs(v.sma_m) * 2.5);
        const conic = sampleKeplerConicMeters(v.sma_m, v.ecc, v.inc_deg, v.lan_deg, v.argp_deg, 144, maxR);
        if (conic.length >= 2) {
          const arr = new Float32Array(conic.length * 3);
          for (let i = 0; i < conic.length; i++) {
            arr[i * 3] = conic[i][0] * transferScale;
            arr[i * 3 + 1] = conic[i][1] * transferScale;
            arr[i * 3 + 2] = conic[i][2] * transferScale;
          }
          transferOscLine.geometry.dispose();
          const g = new THREE.BufferGeometry();
          g.setAttribute("position", new THREE.BufferAttribute(arr, 3));
          transferOscLine.geometry = g;
          transferOscLine.computeLineDistances();
          transferOscLine.visible = true;
        } else {
          transferOscLine.visible = false;
        }
      } else {
        transferOscLine.visible = false;
      }
    }
  }

  /** Incrementally sync trail GPU buffers (O(delta) append; full copy only on reset or body switch). */
  function syncTrailBuffers(
    pts: readonly TrajectoryPoint[],
    resetSeq: number,
    v: VesselTelemetry | null,
  ): void {
    const bodyName = v?.body ?? "";
    const n = pts.length;
    const needsFullReset = resetSeq !== syncedTrailResetSeq || bodyName !== syncedTrailBody;
    if (needsFullReset) {
      syncedTrailResetSeq = resetSeq;
      syncedTrailBody = bodyName;
      syncedGroundCount = 0;
      syncedOrbitalCount = 0;
      syncedTransferCount = 0;
    }

    // 1. Ground ENU trail buffer
    if (groundTrailGeom && shadowGeom && groundTrailLine && shadowLine) {
      if (n === 0) {
        syncedGroundCount = 0;
        groundTrailLine.visible = false;
        shadowLine.visible = false;
        if (originMarkerMesh) originMarkerMesh.visible = false;
      } else if (syncedGroundCount < n) {
        ensureGroundTrailBuffers(n + 1);
        const tAttr = groundTrailGeom.getAttribute("position") as THREE.BufferAttribute;
        const sAttr = shadowGeom.getAttribute("position") as THREE.BufferAttribute;
        const tArr = tAttr.array as Float32Array;
        const sArr = sAttr.array as Float32Array;

        const startIdx = syncedGroundCount;
        for (let i = startIdx; i < n; i++) {
          const p = pts[i];
          const x = (Number.isFinite(p.x) ? p.x : 0) * M_TO_KM;
          const y = pointYMeters(p) * M_TO_KM;
          const z = (Number.isFinite(p.z) ? p.z : 0) * M_TO_KM;
          const idx = i * 3;
          tArr[idx] = x;
          tArr[idx + 1] = y;
          tArr[idx + 2] = z;
          sArr[idx] = x;
          sArr[idx + 1] = 0.001;
          sArr[idx + 2] = z;
        }
        syncedGroundCount = n;
        tAttr.needsUpdate = true;
        sAttr.needsUpdate = true;
        if (originMarkerMesh) {
          originMarkerMesh.visible = true;
          originMarkerMesh.position.set(tArr[0], 0.002, tArr[2]);
        }
        if (activeRenderedMode === "ground" && v) {
          const span = Math.max(0.8, Math.hypot(v.pos_x * M_TO_KM, v.pos_z * M_TO_KM) * 1.1, v.alt_agl_m * M_TO_KM * 1.5);
          currentSpanKm = span;
          rebuildGridIfNeeded(v.pos_x * M_TO_KM, v.pos_z * M_TO_KM, Math.max(span * 1.5, 1.0));
        }
      }
    }

    // 2. Orbital inertial trail buffer
    if (orbitalTrailGeom && orbitalTrailLine) {
      if (n === 0) {
        syncedOrbitalCount = 0;
        orbitalTrailLine.visible = false;
      } else if (syncedOrbitalCount < n) {
        orbitalTrailCapacity = ensureLineBuffer(orbitalTrailGeom, orbitalTrailCapacity, n + 1);
        const attr = orbitalTrailGeom.getAttribute("position") as THREE.BufferAttribute;
        const arr = attr.array as Float32Array;
        const radiusM = v?.body_radius_m || orbitalBodyRadiusM;
        const bodyRot = v?.body_rotation_angle || 0;
        for (let i = syncedOrbitalCount; i < n; i++) {
          const [mx, my, mz] = resolveTrailPointInertialMeters(pts[i], radiusM, bodyRot);
          const idx = i * 3;
          arr[idx] = mx * orbitalScale;
          arr[idx + 1] = my * orbitalScale;
          arr[idx + 2] = mz * orbitalScale;
        }
        syncedOrbitalCount = n;
        attr.needsUpdate = true;
      }
    }

    // 3. Transfer system trail buffer
    if (transferTrailGeom && transferTrailLine) {
      if (n === 0) {
        syncedTransferCount = 0;
        transferTrailLine.visible = false;
      } else if (activeRenderedMode === "transfer" && syncedTransferCount < n && v) {
        transferTrailCapacity = ensureLineBuffer(transferTrailGeom, transferTrailCapacity, n + 1);
        const attr = transferTrailGeom.getAttribute("position") as THREE.BufferAttribute;
        const arr = attr.array as Float32Array;
        const radiusM = v.body_radius_m || 600_000;
        const bodyRot = v.body_rotation_angle || 0;
        for (let i = syncedTransferCount; i < n; i++) {
          const pt = pts[i];
          const [lx, ly, lz] = resolveTrailPointInertialMeters(pt, radiusM, bodyRot);
          const [bx, by, bz] = bodyOffsetInTransferMeters(v.body, pt.ut ?? 0);
          const idx = i * 3;
          arr[idx] = (bx + lx) * transferScale;
          arr[idx + 1] = (by + ly) * transferScale;
          arr[idx + 2] = (bz + lz) * transferScale;
        }
        syncedTransferCount = n;
        attr.needsUpdate = true;
      }
    }
  }

  /** Imperative 20 Hz telemetry frame handler (zero Svelte reactive proxy work). */
  function ingestTelemetryFrame(packet: TelemetryFramePacket): void {
    const { msg, trail, trailResetSeq, recvNowMs } = packet;
    const v = msg.vessel;
    latestVessel = v;
    latestTrailRef = trail;
    latestTrailResetSeq = trailResetSeq;

    if (!v) {
      interpolator.reset();
      hasFramedGround = false;
      lastCamTrackGroundPos = null;
      lastCamTrackOrbitalPos = null;
      if (groundVesselGroup) groundVesselGroup.visible = false;
      if (dropStemLine) dropStemLine.visible = false;
      if (groundRingGroup) groundRingGroup.visible = false;
      if (groundVelLine) groundVelLine.visible = false;
      if (orbitalVesselGroup) orbitalVesselGroup.visible = false;
      if (orbitalVelLine) orbitalVelLine.visible = false;
      if (osculatingLine) osculatingLine.visible = false;
      if (apMarkerMesh) apMarkerMesh.visible = false;
      if (peMarkerMesh) peMarkerMesh.visible = false;
      if (transferVesselGlyph) transferVesselGlyph.visible = false;
      if (transferOscLine) transferOscLine.visible = false;
      syncTrailBuffers(trail, trailResetSeq, null);
      return;
    }

    const bodyInfo = bodiesCatalog[v.body] ?? null;
    if (v.body !== activeBodyName) {
      activeBodyName = v.body;
      requestTerrainForBody(v.body);
      if (activeRenderedMode === "orbital") {
        rebuildOrbitalBodyIfNeeded(v.body, currentTerrain);
      } else if (activeRenderedMode === "transfer") {
        rebuildTransferSceneIfNeeded(v.body, v.next_orbit?.body ?? null);
      }
    }

    // Auto-classify Ground <-> Orbital <-> Transfer with hysteresis
    const nextAuto = classifyLiveViewMode(v, autoClassifiedMode, bodyInfo);
    if (nextAuto !== autoClassifiedMode) {
      autoClassifiedMode = nextAuto;
    }
    const desiredMode: Effective3DViewMode =
      mcStore.live3dViewMode === "auto" ? autoClassifiedMode : mcStore.live3dViewMode;
    if (desiredMode !== mcStore.effective3dViewMode) {
      mcStore.effective3dViewMode = desiredMode;
    }
    if (desiredMode !== activeRenderedMode) {
      updateSubSceneVisibility(desiredMode, true);
    }

    const lastPt = trail.length > 0 ? trail[trail.length - 1] : null;
    const { vesselSwitched } = interpolator.push(v, msg.ut || 0, msg.warp_factor || 1, recvNowMs, bodyInfo, lastPt);

    syncTrailBuffers(trail, trailResetSeq, v);
    updateOsculatingConic(v, recvNowMs);

    if (vesselSwitched) {
      hasFramedGround = false;
      hasFramedOrbital = false;
      hasFramedTransfer = false;
      interpolator.sampleAt(recvNowMs);
      frameCameraForCurrentMode();
      hasFramedGround = activeRenderedMode === "ground";
      hasFramedOrbital = activeRenderedMode === "orbital";
      hasFramedTransfer = activeRenderedMode === "transfer";
    } else if (!hasFramedGround && activeRenderedMode === "ground") {
      interpolator.sampleAt(recvNowMs);
      frameCameraForCurrentMode();
      hasFramedGround = true;
    }
  }

  function applyTrailColors(status: RunStatus | null): void {
    const activeHex = status === "RUNNING" ? TRAIL_RUN_HEX : TRAIL_IDLE_HEX;
    if (groundTrailMat) groundTrailMat.color.setHex(activeHex);
    if (groundPlumeMat) groundPlumeMat.color.setHex(activeHex);
    if (orbitalTrailMat) orbitalTrailMat.color.setHex(activeHex);
    if (orbitalPlumeMat) orbitalPlumeMat.color.setHex(activeHex);
    if (transferTrailMat) transferTrailMat.color.setHex(activeHex);
  }

  function renderInterpolatedGround(pose: typeof interpolator.out): void {
    if (!groundVesselGroup || !dropStemLine || !dropStemGeom || !groundRingGroup || !groundVelLine || !groundVelGeom) {
      return;
    }
    const { groundPos, groundQuat, throttle } = pose;
    const vx = groundPos.x;
    const vy = groundPos.y;
    const vz = groundPos.z;

    // Smooth continuous delta-tracking (never snaps camera orientation/distance!)
    if ((groundCamMode === "follow" || groundCamMode === "surface") && lastCamTrackGroundPos && camera && controls) {
      const dx = vx - lastCamTrackGroundPos.x;
      const dy = vy - lastCamTrackGroundPos.y;
      const dz = vz - lastCamTrackGroundPos.z;
      if (dx !== 0 || dy !== 0 || dz !== 0) {
        camera.position.x += dx;
        camera.position.y += dy;
        camera.position.z += dz;
        controls.target.x += dx;
        controls.target.y += dy;
        controls.target.z += dz;
      }
    }
    if (!lastCamTrackGroundPos) {
      lastCamTrackGroundPos = groundPos.clone();
    } else {
      lastCamTrackGroundPos.copy(groundPos);
    }

    groundVesselGroup.visible = true;
    groundVesselGroup.position.copy(groundPos);
    groundVesselGroup.quaternion.copy(groundQuat);

    if (groundPlumeMesh) {
      groundPlumeMesh.visible = throttle > 0.01;
      if (throttle > 0.01) {
        const w = 0.72 + throttle * 0.42;
        const len = 0.4 + throttle * 1.45;
        groundPlumeMesh.scale.set(w, w, len);
      }
    }

    if (camera) {
      const d = camera.position.distanceTo(groundVesselGroup.position);
      groundVesselGroup.scale.setScalar(Math.max(0.015, Math.min(24, d * 0.028)));
    }

    // Velocity vector when burning
    if (throttle > 0.01) {
      const spd = Math.max(pose.surfSpeedMs, pose.orbSpeedMs);
      if (spd > 2.0) {
        const horiz = Math.sqrt(Math.max(0, spd * spd - pose.vertSpeedMs * pose.vertSpeedMs));
        _velDirScratch
          .set(Math.sin(pose.headingRad) * horiz, pose.vertSpeedMs, -Math.cos(pose.headingRad) * horiz)
          .normalize();
      } else {
        _velDirScratch.set(0, 0, -1).applyQuaternion(groundQuat).normalize();
      }
      const vecLen = Math.max(0.08, (groundVesselGroup.scale.x || 0.2) * 2.2);
      const vAttr = groundVelGeom.getAttribute("position") as THREE.BufferAttribute;
      const vArr = vAttr.array as Float32Array;
      vArr[0] = vx;
      vArr[1] = vy;
      vArr[2] = vz;
      vArr[3] = vx + _velDirScratch.x * vecLen;
      vArr[4] = vy + _velDirScratch.y * vecLen;
      vArr[5] = vz + _velDirScratch.z * vecLen;
      vAttr.needsUpdate = true;
      groundVelLine.visible = true;
    } else {
      groundVelLine.visible = false;
    }

    // Vertical drop stem
    const stemAttr = dropStemGeom.getAttribute("position") as THREE.BufferAttribute;
    const stemArr = stemAttr.array as Float32Array;
    stemArr[0] = vx;
    stemArr[1] = vy;
    stemArr[2] = vz;
    stemArr[3] = vx;
    stemArr[4] = 0;
    stemArr[5] = vz;
    stemAttr.needsUpdate = true;
    dropStemLine.visible = vy > 0.001;

    groundRingGroup.visible = true;
    groundRingGroup.position.set(vx, 0.002, vz);

    // Seamless live trail tip vertex
    if (syncedGroundCount > 0 && groundTrailGeom && shadowGeom && groundTrailLine && shadowLine) {
      ensureGroundTrailBuffers(syncedGroundCount + 1);
      const tipIdx = syncedGroundCount * 3;
      const tAttr = groundTrailGeom.getAttribute("position") as THREE.BufferAttribute;
      const sAttr = shadowGeom.getAttribute("position") as THREE.BufferAttribute;
      const tArr = tAttr.array as Float32Array;
      const sArr = sAttr.array as Float32Array;
      tArr[tipIdx] = vx;
      tArr[tipIdx + 1] = vy;
      tArr[tipIdx + 2] = vz;
      sArr[tipIdx] = vx;
      sArr[tipIdx + 1] = 0.001;
      sArr[tipIdx + 2] = vz;
      tAttr.needsUpdate = true;
      sAttr.needsUpdate = true;
      const total = syncedGroundCount + 1;
      groundTrailGeom.setDrawRange(0, total);
      shadowGeom.setDrawRange(0, total);
      groundTrailLine.visible = total >= 2;
      shadowLine.visible = total >= 2;
    }
  }

  function renderInterpolatedOrbital(pose: typeof interpolator.out): void {
    if (!orbitalVesselGroup || !orbitalVelLine || !orbitalVelGeom) return;
    if (orbitalPlanetGroup) {
      orbitalPlanetGroup.rotation.y = pose.bodyRot;
    }

    _orbPosScratch.copy(pose.inertPos).multiplyScalar(orbitalScale);
    if (orbitalCamMode === "follow" && lastCamTrackOrbitalPos && camera && controls) {
      const dx = _orbPosScratch.x - lastCamTrackOrbitalPos.x;
      const dy = _orbPosScratch.y - lastCamTrackOrbitalPos.y;
      const dz = _orbPosScratch.z - lastCamTrackOrbitalPos.z;
      camera.position.x += dx;
      camera.position.y += dy;
      camera.position.z += dz;
      controls.target.x += dx;
      controls.target.y += dy;
      controls.target.z += dz;
    }
    if (!lastCamTrackOrbitalPos) {
      lastCamTrackOrbitalPos = _orbPosScratch.clone();
    } else {
      lastCamTrackOrbitalPos.copy(_orbPosScratch);
    }

    orbitalVesselGroup.visible = true;
    orbitalVesselGroup.position.copy(_orbPosScratch);
    orbitalVesselGroup.quaternion.copy(pose.inertQuat);

    if (orbitalPlumeMesh) {
      orbitalPlumeMesh.visible = pose.throttle > 0.01;
      if (pose.throttle > 0.01) {
        const w = 0.72 + pose.throttle * 0.45;
        const len = 0.45 + pose.throttle * 1.5;
        orbitalPlumeMesh.scale.set(w, w, len);
      }
    }

    if (camera) {
      const d = camera.position.distanceTo(_orbPosScratch);
      orbitalVesselGroup.scale.setScalar(Math.max(0.08, Math.min(2.2, d * 0.024)));
    }

    // Inertial prograde velocity vector
    if (pose.inertVel.lengthSq() > 1.0) {
      _velDirScratch.copy(pose.inertVel).normalize();
      const vecLen = Math.max(0.7, (orbitalVesselGroup.scale.x || 0.4) * 3.0);
      const attr = orbitalVelGeom.getAttribute("position") as THREE.BufferAttribute;
      const arr = attr.array as Float32Array;
      arr[0] = _orbPosScratch.x;
      arr[1] = _orbPosScratch.y;
      arr[2] = _orbPosScratch.z;
      arr[3] = _orbPosScratch.x + _velDirScratch.x * vecLen;
      arr[4] = _orbPosScratch.y + _velDirScratch.y * vecLen;
      arr[5] = _orbPosScratch.z + _velDirScratch.z * vecLen;
      attr.needsUpdate = true;
      orbitalVelLine.visible = true;
    } else {
      orbitalVelLine.visible = false;
    }

    // Live orbital trail tip
    if (syncedOrbitalCount > 0 && orbitalTrailGeom && orbitalTrailLine) {
      orbitalTrailCapacity = ensureLineBuffer(orbitalTrailGeom, orbitalTrailCapacity, syncedOrbitalCount + 1);
      const attr = orbitalTrailGeom.getAttribute("position") as THREE.BufferAttribute;
      const arr = attr.array as Float32Array;
      const tipIdx = syncedOrbitalCount * 3;
      arr[tipIdx] = _orbPosScratch.x;
      arr[tipIdx + 1] = _orbPosScratch.y;
      arr[tipIdx + 2] = _orbPosScratch.z;
      attr.needsUpdate = true;
      const total = syncedOrbitalCount + 1;
      orbitalTrailGeom.setDrawRange(0, total);
      orbitalTrailLine.visible = total >= 2;
    }
  }

  function renderInterpolatedTransfer(pose: typeof interpolator.out): void {
    const parentInfo = bodiesCatalog[transferParentBody];
    const parentMu = parentInfo?.mu ?? (transferParentBody === "Sun" ? 1.1723328e18 : 3.5316e12);

    // Propagate child celestial bodies smoothly at live UT
    for (const { group, entry } of transferBodyNodes.values()) {
      const [bx, by, bz] = bodyPositionAtUT(entry, parentMu, pose.ut);
      group.position.set(bx * transferScale, by * transferScale, bz * transferScale);
    }

    if (latestVessel && transferVesselGlyph) {
      const [ox, oy, oz] = bodyOffsetInTransferMeters(latestVessel.body, pose.ut);
      _transferPosScratch.set(
        (ox + pose.inertPos.x) * transferScale,
        (oy + pose.inertPos.y) * transferScale,
        (oz + pose.inertPos.z) * transferScale,
      );
      transferVesselGlyph.position.copy(_transferPosScratch);
      transferVesselGlyph.visible = true;

      if (syncedTransferCount > 0 && transferTrailGeom && transferTrailLine) {
        transferTrailCapacity = ensureLineBuffer(
          transferTrailGeom,
          transferTrailCapacity,
          syncedTransferCount + 1,
        );
        const attr = transferTrailGeom.getAttribute("position") as THREE.BufferAttribute;
        const arr = attr.array as Float32Array;
        const tipIdx = syncedTransferCount * 3;
        arr[tipIdx] = _transferPosScratch.x;
        arr[tipIdx + 1] = _transferPosScratch.y;
        arr[tipIdx + 2] = _transferPosScratch.z;
        attr.needsUpdate = true;
        const total = syncedTransferCount + 1;
        transferTrailGeom.setDrawRange(0, total);
        transferTrailLine.visible = total >= 2;
      }
    }
  }

  function updateProjectedPins(w: number, h: number): void {
    if (!camera || activeRenderedMode === "ground") {
      if (projectedPins.length > 0) projectedPins = [];
      return;
    }
    const next: ProjectedPin[] = [];
    const projectPoint = (
      id: string,
      label: string,
      color: string,
      worldPos: THREE.Vector3,
      sublabel?: string,
    ) => {
      _projScratch.copy(worldPos).project(camera!);
      if (_projScratch.z < -1 || _projScratch.z > 1) return;
      const sx = (_projScratch.x * 0.5 + 0.5) * w;
      const sy = (-_projScratch.y * 0.5 + 0.5) * h;
      if (sx < 24 || sx > w - 24 || sy < 24 || sy > h - 24) return;
      next.push({ id, label, sublabel, color, x: sx, y: sy });
    };

    if (activeRenderedMode === "orbital") {
      if (apWorldPos && apLabelText) {
        projectPoint("ap", apLabelText, "#fde68a", apWorldPos);
      }
      if (peWorldPos && peLabelText && peMarkerMesh?.visible) {
        projectPoint("pe", peLabelText, "#86efac", peWorldPos);
      }
    } else if (activeRenderedMode === "transfer") {
      projectPoint(
        `sys-${transferParentBody}`,
        transferParentBody.toUpperCase(),
        transferParentBody === "Sun" ? "#fde68a" : "#93c5fd",
        new THREE.Vector3(0, 2.2, 0),
      );
      for (const [name, { group, entry }] of transferBodyNodes.entries()) {
        projectPoint(
          `body-${name}`,
          name.toUpperCase(),
          entry.color,
          new THREE.Vector3(group.position.x, group.position.y + 1.1, group.position.z),
        );
      }
    }
    projectedPins = next;
  }

  function setGroundCamMode(next: GroundCamMode): void {
    if (groundCamMode === next) return;
    groundCamMode = next;
    if (next === "surface") {
      frameCameraForCurrentMode();
    } else if (next === "follow" && interpolator.out.valid) {
      if (!hasFramedGround) {
        frameCameraForCurrentMode();
        hasFramedGround = true;
      } else {
        lastCamTrackGroundPos = interpolator.out.groundPos.clone();
      }
    }
  }

  function setOrbitalCamMode(next: OrbitalCamMode): void {
    if (orbitalCamMode === next) return;
    orbitalCamMode = next;
    frameCameraForCurrentMode();
  }

  function handleViewModeSelect(mode: Live3DViewMode): void {
    mcStore.setLive3dViewMode(mode);
    const eff: Effective3DViewMode = mode === "auto" ? autoClassifiedMode : mode;
    mcStore.effective3dViewMode = eff;
    updateSubSceneVisibility(eff, true);
  }

  function handleReset(): void {
    frameCameraForCurrentMode();
  }

  // Load terrain body catalog once
  $effect(() => {
    let cancelled = false;
    fetchTerrainCatalog()
      .then((res) => {
        if (cancelled) return;
        bodiesCatalog = res.bodies ?? {};
        if (activeRenderedMode === "transfer" && latestVessel) {
          rebuildTransferSceneIfNeeded(latestVessel.body, latestVessel.next_orbit?.body ?? null);
        } else if (activeRenderedMode === "orbital" && latestVessel) {
          rebuildOrbitalBodyIfNeeded(latestVessel.body, currentTerrain);
        }
      })
      .catch(() => {
        // Fallback constants handle offline/error cleanly
      });
    return () => {
      cancelled = true;
    };
  });

  // React to external reset triggers (e.g. Broadcast Mode 'Reset Cam' / 'R' key)
  let lastResetTrigger = 0;
  $effect(() => {
    const trig = resetTrigger;
    if (trig !== lastResetTrigger) {
      lastResetTrigger = trig;
      untrack(() => handleReset());
    }
  });

  // React to external viewMode selection changes (e.g. from Broadcast HUD switcher)
  $effect(() => {
    const mode = mcStore.live3dViewMode;
    untrack(() => {
      const eff: Effective3DViewMode = mode === "auto" ? autoClassifiedMode : mode;
      if (eff !== mcStore.effective3dViewMode) {
        mcStore.effective3dViewMode = eff;
      }
      if (scene && eff !== activeRenderedMode) {
        updateSubSceneVisibility(eff, true);
      }
    });
  });

  // React to runStatus color updates without touching WebGL context
  $effect(() => {
    const st = runStatus;
    untrack(() => {
      latestRunStatus = st;
      applyTrailColors(st);
    });
  });

  // Mount single persistent WebGL context, sub-scenes, ResizeObserver, 20 Hz subscriber & RAF loop
  $effect(() => {
    const container = containerEl;
    const canvas = canvasEl;
    if (!container || !canvas) return;

    const sc = new THREE.Scene();
    sc.background = new THREE.Color(BG_HEX);
    sc.fog = new THREE.FogExp2(BG_HEX, 0.04);
    scene = sc;

    const w = Math.max(1, container.clientWidth);
    const h = Math.max(1, container.clientHeight);
    const cam = new THREE.PerspectiveCamera(46, w / h, 0.01, 4000);
    cam.position.set(-4.5, 3.2, 5.4);
    camera = cam;

    const rend = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      powerPreference: "high-performance",
    });
    rend.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    rend.setSize(w, h, false);
    renderer = rend;

    const ctrl = new OrbitControls(cam, rend.domElement);
    ctrl.enableRotate = true;
    ctrl.enablePan = true;
    ctrl.enableZoom = true;
    ctrl.screenSpacePanning = true;
    ctrl.enableDamping = true;
    ctrl.dampingFactor = 0.08;
    ctrl.minDistance = 0.03;
    ctrl.maxDistance = 6000;
    ctrl.target.set(0, 0, 0);
    ctrl.update();
    controls = ctrl;

    // Studio monochrome lighting
    sc.add(new THREE.HemisphereLight(0xfafafa, 0x18181b, 0.92));
    const keyLight = new THREE.DirectionalLight(0xffffff, 0.98);
    keyLight.position.set(80, 180, 90);
    sc.add(keyLight);
    const rimLight = new THREE.DirectionalLight(0xa1a1aa, 0.36);
    rimLight.position.set(-90, 40, -80);
    sc.add(rimLight);

    // ---- 1. Ground Sub-Scene ----
    groundRoot = new THREE.Group();
    sc.add(groundRoot);

    gridGroup = new THREE.Group();
    groundRoot.add(gridGroup);

    groundTrailGeom = new THREE.BufferGeometry();
    groundTrailMat = new THREE.LineBasicMaterial({
      color: TRAIL_IDLE_HEX,
      transparent: true,
      opacity: 0.95,
    });
    groundTrailLine = new THREE.Line(groundTrailGeom, groundTrailMat);
    groundTrailLine.frustumCulled = false;
    groundTrailLine.visible = false;
    groundRoot.add(groundTrailLine);

    shadowGeom = new THREE.BufferGeometry();
    shadowLine = new THREE.Line(
      shadowGeom,
      new THREE.LineBasicMaterial({
        color: SHADOW_HEX,
        transparent: true,
        opacity: 0.48,
        depthWrite: false,
      }),
    );
    shadowLine.frustumCulled = false;
    shadowLine.visible = false;
    groundRoot.add(shadowLine);

    const originGeom = new THREE.RingGeometry(0.14, 0.22, 20);
    originGeom.rotateX(-Math.PI / 2);
    originMarkerMesh = new THREE.Mesh(
      originGeom,
      new THREE.MeshBasicMaterial({
        color: 0x52525b,
        side: THREE.DoubleSide,
        transparent: true,
        opacity: 0.7,
        depthWrite: false,
      }),
    );
    originMarkerMesh.visible = false;
    groundRoot.add(originMarkerMesh);

    dropStemGeom = new THREE.BufferGeometry();
    dropStemGeom.setAttribute("position", new THREE.BufferAttribute(new Float32Array(6), 3));
    dropStemLine = new THREE.Line(
      dropStemGeom,
      new THREE.LineBasicMaterial({
        color: STEM_HEX,
        transparent: true,
        opacity: 0.55,
        depthWrite: false,
      }),
    );
    dropStemLine.frustumCulled = false;
    dropStemLine.visible = false;
    groundRoot.add(dropStemLine);

    groundVelGeom = new THREE.BufferGeometry();
    groundVelGeom.setAttribute("position", new THREE.BufferAttribute(new Float32Array(6), 3));
    groundVelLine = new THREE.Line(
      groundVelGeom,
      new THREE.LineBasicMaterial({
        color: 0xd4d4d8,
        transparent: true,
        opacity: 0.82,
        depthWrite: false,
      }),
    );
    groundVelLine.frustumCulled = false;
    groundVelLine.visible = false;
    groundRoot.add(groundVelLine);

    groundRingGroup = buildGroundRing();
    groundRingGroup.visible = false;
    groundRoot.add(groundRingGroup);

    const gMarker = buildVesselMarker();
    groundVesselGroup = gMarker.root;
    groundPlumeMesh = gMarker.plume;
    groundPlumeMat = gMarker.plumeMat;
    groundVesselGroup.visible = false;
    groundRoot.add(groundVesselGroup);

    // ---- 2. Orbital Sub-Scene ----
    orbitalRoot = new THREE.Group();
    orbitalRoot.visible = false;
    sc.add(orbitalRoot);

    orbitalStaticGroup = new THREE.Group();
    orbitalRoot.add(orbitalStaticGroup);
    orbitalPlanetGroup = new THREE.Group();
    orbitalRoot.add(orbitalPlanetGroup);

    orbitalTrailGeom = new THREE.BufferGeometry();
    orbitalTrailMat = new THREE.LineBasicMaterial({
      color: TRAIL_IDLE_HEX,
      transparent: true,
      opacity: 0.92,
    });
    orbitalTrailLine = new THREE.Line(orbitalTrailGeom, orbitalTrailMat);
    orbitalTrailLine.frustumCulled = false;
    orbitalTrailLine.visible = false;
    orbitalRoot.add(orbitalTrailLine);

    osculatingLine = new THREE.Line(
      new THREE.BufferGeometry(),
      new THREE.LineDashedMaterial({
        color: 0x67e8f9,
        dashSize: 0.45,
        gapSize: 0.28,
        transparent: true,
        opacity: 0.65,
      }),
    );
    osculatingLine.frustumCulled = false;
    osculatingLine.visible = false;
    orbitalRoot.add(osculatingLine);

    apMarkerMesh = new THREE.Mesh(
      new THREE.SphereGeometry(0.18, 12, 12),
      new THREE.MeshBasicMaterial({ color: 0xfde68a }),
    );
    apMarkerMesh.visible = false;
    orbitalRoot.add(apMarkerMesh);

    peMarkerMesh = new THREE.Mesh(
      new THREE.SphereGeometry(0.18, 12, 12),
      new THREE.MeshBasicMaterial({ color: 0x86efac }),
    );
    peMarkerMesh.visible = false;
    orbitalRoot.add(peMarkerMesh);

    orbitalVelGeom = new THREE.BufferGeometry();
    orbitalVelGeom.setAttribute("position", new THREE.BufferAttribute(new Float32Array(6), 3));
    orbitalVelLine = new THREE.Line(
      orbitalVelGeom,
      new THREE.LineBasicMaterial({
        color: 0x86efac,
        transparent: true,
        opacity: 0.85,
        depthWrite: false,
      }),
    );
    orbitalVelLine.frustumCulled = false;
    orbitalVelLine.visible = false;
    orbitalRoot.add(orbitalVelLine);

    const oMarker = buildVesselMarker();
    orbitalVesselGroup = oMarker.root;
    orbitalPlumeMesh = oMarker.plume;
    orbitalPlumeMat = oMarker.plumeMat;
    orbitalVesselGroup.visible = false;
    orbitalRoot.add(orbitalVesselGroup);

    // ---- 3. Transfer Sub-Scene ----
    transferRoot = new THREE.Group();
    transferRoot.visible = false;
    sc.add(transferRoot);

    transferStaticGroup = new THREE.Group();
    transferRoot.add(transferStaticGroup);
    transferDynamicGroup = new THREE.Group();
    transferRoot.add(transferDynamicGroup);

    transferTrailGeom = new THREE.BufferGeometry();
    transferTrailMat = new THREE.LineBasicMaterial({
      color: TRAIL_IDLE_HEX,
      transparent: true,
      opacity: 0.92,
    });
    transferTrailLine = new THREE.Line(transferTrailGeom, transferTrailMat);
    transferTrailLine.frustumCulled = false;
    transferTrailLine.visible = false;
    transferRoot.add(transferTrailLine);

    transferOscLine = new THREE.Line(
      new THREE.BufferGeometry(),
      new THREE.LineDashedMaterial({
        color: 0x67e8f9,
        dashSize: 0.55,
        gapSize: 0.35,
        transparent: true,
        opacity: 0.68,
      }),
    );
    transferOscLine.frustumCulled = false;
    transferOscLine.visible = false;
    transferRoot.add(transferOscLine);

    transferVesselGlyph = new THREE.Group();
    transferVesselGlyph.add(
      new THREE.Mesh(
        new THREE.OctahedronGeometry(0.42, 0),
        new THREE.MeshBasicMaterial({ color: 0xfafafa }),
      ),
    );
    transferVesselGlyph.add(
      new THREE.LineLoop(
        makeCircleGeometry(0.82, 32, "xz"),
        new THREE.LineBasicMaterial({ color: 0x67e8f9, transparent: true, opacity: 0.78 }),
      ),
    );
    transferVesselGlyph.visible = false;
    transferRoot.add(transferVesselGlyph);

    // Reset caches & seed from latest store snapshot
    currentGridStepKm = -1;
    currentGridCenterX = Number.NaN;
    currentGridCenterZ = Number.NaN;
    groundTrailCapacity = 0;
    orbitalTrailCapacity = 0;
    transferTrailCapacity = 0;
    syncedTrailResetSeq = -1;
    syncedGroundCount = 0;
    syncedOrbitalCount = 0;
    syncedTransferCount = 0;
    orbitalBuiltBody = "";
    orbitalBuiltTerrainSource = "";
    transferBuiltKey = "";
    hasFramedGround = false;
    hasFramedOrbital = false;
    hasFramedTransfer = false;
    lastCamTrackGroundPos = null;
    lastCamTrackOrbitalPos = null;
    interpolator.reset();

    rebuildGridIfNeeded(0, 0, 6.0);
    untrack(() => {
      applyTrailColors(runStatus);
      ingestTelemetryFrame(mcStore.getLatestFramePacket());
    });

    const unsubTelemetry = mcStore.onTelemetryFrame((pkt) => {
      ingestTelemetryFrame(pkt);
    });

    const ro = new ResizeObserver(() => {
      if (!container || !renderer || !camera) return;
      const rw = container.clientWidth;
      const rh = container.clientHeight;
      if (rw <= 0 || rh <= 0) return;
      camera.aspect = rw / rh;
      camera.updateProjectionMatrix();
      renderer.setSize(rw, rh, false);
    });
    ro.observe(container);

    fpsWindowStartMs = performance.now();
    fpsFrameCount = 0;

    const animate = (): void => {
      rafId = requestAnimationFrame(animate);
      if (!renderer || !scene || !camera || !controls || !container) return;

      const cw = container.clientWidth;
      const ch = container.clientHeight;
      if (cw <= 0 || ch <= 0) return; // Pause rendering while collapsed/hidden (preserves WebGL context)

      const nowMs = performance.now();
      fpsFrameCount += 1;

      const pose = interpolator.sampleAt(nowMs);
      if (pose.valid) {
        if (activeRenderedMode === "ground") {
          renderInterpolatedGround(pose);
        } else if (activeRenderedMode === "orbital") {
          renderInterpolatedOrbital(pose);
        } else {
          renderInterpolatedTransfer(pose);
        }
      }

      controls.update();

      // Dynamic near/far planes scaled per mode
      const camDist = Math.max(0.02, camera.position.distanceTo(controls.target));
      const nextNear =
        activeRenderedMode === "ground"
          ? Math.max(0.002, Math.min(2.5, camDist * 0.004))
          : Math.max(0.05, Math.min(1.5, camDist * 0.004));
      const nextFar =
        activeRenderedMode === "ground"
          ? Math.max(800, camDist * 45, currentGridSizeKm * 8)
          : Math.max(1200, camDist * 40);
      if (
        Math.abs(camera.near - nextNear) / camera.near > 0.18 ||
        Math.abs(camera.far - nextFar) / camera.far > 0.25
      ) {
        camera.near = nextNear;
        camera.far = nextFar;
        camera.updateProjectionMatrix();
      }

      if (activeRenderedMode === "ground") {
        if (groundRingGroup && groundRingGroup.visible) {
          const dg = camera.position.distanceTo(groundRingGroup.position);
          groundRingGroup.scale.setScalar(Math.max(0.018, Math.min(22, dg * 0.024)));
        }
        if (originMarkerMesh && originMarkerMesh.visible) {
          const d0 = camera.position.distanceTo(originMarkerMesh.position);
          originMarkerMesh.scale.setScalar(Math.max(0.015, Math.min(18, d0 * 0.018)));
        }
      }

      renderer.render(scene, camera);

      if (nowMs - lastPinPushMs >= 100) {
        lastPinPushMs = nowMs;
        updateProjectedPins(cw, ch);
      }

      // Push lightweight stats (G-load, Hz, FPS) at ~4 Hz for Broadcast HUD
      if (nowMs - lastStatsPushMs >= 250) {
        const dtWin = Math.max(1, nowMs - fpsWindowStartMs);
        mcStore.liveFps = Math.round((fpsFrameCount * 1000) / dtWin);
        mcStore.liveCadenceHz = Math.round(interpolator.cadenceHz);
        mcStore.liveGLoad = Number(interpolator.gLoad.toFixed(2));
        fpsFrameCount = 0;
        fpsWindowStartMs = nowMs;
        lastStatsPushMs = nowMs;
      }
    };
    rafId = requestAnimationFrame(animate);

    return () => {
      unsubTelemetry();
      cancelAnimationFrame(rafId);
      ro.disconnect();
      ctrl.dispose();
      disposeObjectTree(sc);
      sc.clear();
      rend.dispose();

      renderer = null;
      scene = null;
      camera = null;
      controls = null;
      groundRoot = null;
      orbitalRoot = null;
      transferRoot = null;
      gridGroup = null;
      groundVesselGroup = null;
      groundPlumeMesh = null;
      groundPlumeMat = null;
      groundVelLine = null;
      groundVelGeom = null;
      dropStemLine = null;
      dropStemGeom = null;
      groundRingGroup = null;
      originMarkerMesh = null;
      groundTrailLine = null;
      groundTrailGeom = null;
      groundTrailMat = null;
      shadowLine = null;
      shadowGeom = null;
      orbitalStaticGroup = null;
      orbitalPlanetGroup = null;
      orbitalVesselGroup = null;
      orbitalPlumeMesh = null;
      orbitalPlumeMat = null;
      orbitalVelLine = null;
      orbitalVelGeom = null;
      osculatingLine = null;
      apMarkerMesh = null;
      peMarkerMesh = null;
      orbitalTrailLine = null;
      orbitalTrailGeom = null;
      orbitalTrailMat = null;
      transferStaticGroup = null;
      transferDynamicGroup = null;
      transferBodyNodes.clear();
      transferVesselGlyph = null;
      transferOscLine = null;
      transferTrailLine = null;
      transferTrailGeom = null;
      transferTrailMat = null;
    };
  });

  const statusDotClass = $derived.by(() => {
    if (runStatus === "RUNNING") return "bg-[var(--status-go)]";
    if (runStatus === "HANDOVER" || runStatus === "MANUAL") return "bg-[var(--status-warn)]";
    if (runStatus === "ABORTED" || runStatus === "ERROR") return "bg-[var(--status-danger)]";
    return vessel ? "bg-foreground/70" : "bg-muted-foreground/40";
  });

  const effectiveModeLabel = $derived(
    effectiveMode === "ground" ? "Ground" : effectiveMode === "orbital" ? "Orbital" : "Transfer",
  );
</script>

<div
  bind:this={containerEl}
  class="relative h-full w-full overflow-hidden bg-[#09090b] select-none"
>
  <canvas
    bind:this={canvasEl}
    class="block h-full w-full cursor-grab active:cursor-grabbing"
  ></canvas>

  <!-- Projected 2D Orbital/Transfer Pins (Ap, Pe, Celestial Bodies) -->
  {#if projectedPins.length > 0}
    <div class="pointer-events-none absolute inset-0 overflow-hidden z-[2]">
      {#each projectedPins as pin (pin.id)}
        <div
          class="absolute -translate-x-1/2 -translate-y-full px-1.5 py-0.5 rounded-xs border border-zinc-700/75 bg-zinc-950/85 backdrop-blur-xs tabular-mono text-[10px] font-medium whitespace-nowrap shadow-sm"
          style="left: {pin.x.toFixed(1)}px; top: {(pin.y - 6).toFixed(1)}px; color: {pin.color};"
        >
          {pin.label}
        </div>
      {/each}
    </div>
  {/if}

  <!-- Standard Cockpit Chrome (hidden when BroadcastOverlay owns full-screen framing) -->
  {#if !broadcastMode}
    <!-- Top-left: compact title & active view badge -->
    <div
      class="pointer-events-none absolute top-3 left-3 z-[4] flex flex-col gap-0.5 rounded-md border border-border/80 bg-card/85 px-2.5 py-1.5 backdrop-blur-sm"
    >
      <div class="flex items-center gap-1.5 text-[11px] font-medium tracking-wider uppercase text-foreground">
        <span class="h-1.5 w-1.5 rounded-full {statusDotClass}"></span>
        <span>LIVE 3D · {vessel ? vessel.body : "STANDBY"}</span>
        <span class="rounded-xs border border-sky-500/35 bg-sky-500/15 px-1.5 py-0 text-[9.5px] font-semibold tracking-wider text-sky-300 tabular-mono">
          {viewMode === "auto" ? `AUTO → ${effectiveModeLabel.toUpperCase()}` : effectiveModeLabel.toUpperCase()}
        </span>
      </div>
      <div class="tabular-mono truncate max-w-[260px] text-[10.5px] text-muted-foreground">
        {vessel ? vessel.name : "No active vessel"}
        {#if vessel && mcStore.liveCadenceHz > 0}
          <span class="text-zinc-600 mx-1">·</span>
          <span>{mcStore.liveCadenceHz} Hz → {mcStore.liveFps || 60} fps</span>
        {/if}
      </div>
    </div>

    <!-- Top-right: Auto | Ground | Orbital | Transfer + Camera Mode + Reset + Broadcast -->
    <div class="pointer-events-none absolute top-3 right-3 z-[4] flex flex-wrap items-center justify-end gap-1.5 max-w-[72%]">
      <div
        class="pointer-events-auto inline-flex items-center rounded-md border border-border bg-card/85 p-0.5 backdrop-blur-sm"
        role="group"
        aria-label="Live 3D view mode"
      >
        {#each [
          { id: "auto", label: "Auto" },
          { id: "ground", label: "Ground" },
          { id: "orbital", label: "Orbital" },
          { id: "transfer", label: "Transfer" },
        ] as opt (opt.id)}
          <button
            type="button"
            onclick={() => handleViewModeSelect(opt.id as Live3DViewMode)}
            class="cursor-pointer rounded-[4px] px-2 py-1 text-[11px] font-medium transition-colors {viewMode === opt.id
              ? 'bg-primary text-primary-foreground'
              : 'text-muted-foreground hover:text-foreground'}"
          >
            {opt.label}
          </button>
        {/each}
      </div>

      {#if effectiveMode === "ground"}
        <div
          class="pointer-events-auto inline-flex items-center rounded-md border border-border bg-card/85 p-0.5 backdrop-blur-sm"
          role="group"
          aria-label="Ground camera mode"
        >
          {#each [
            { id: "follow", label: "Follow" },
            { id: "free", label: "Free" },
            { id: "surface", label: "Surface" },
          ] as opt (opt.id)}
            <button
              type="button"
              onclick={() => setGroundCamMode(opt.id as GroundCamMode)}
              class="cursor-pointer rounded-[4px] px-2 py-1 text-[11px] font-medium transition-colors {groundCamMode === opt.id
                ? 'bg-secondary text-foreground'
                : 'text-muted-foreground hover:text-foreground'}"
            >
              {opt.label}
            </button>
          {/each}
        </div>
      {:else if effectiveMode === "orbital"}
        <div
          class="pointer-events-auto inline-flex items-center rounded-md border border-border bg-card/85 p-0.5 backdrop-blur-sm"
          role="group"
          aria-label="Orbital camera mode"
        >
          <button
            type="button"
            onclick={() => setOrbitalCamMode("planet")}
            class="cursor-pointer rounded-[4px] px-2 py-1 text-[11px] font-medium transition-colors {orbitalCamMode === 'planet'
              ? 'bg-secondary text-foreground'
              : 'text-muted-foreground hover:text-foreground'}"
          >
            Planet
          </button>
          <button
            type="button"
            onclick={() => setOrbitalCamMode("follow")}
            class="cursor-pointer rounded-[4px] px-2 py-1 text-[11px] font-medium transition-colors {orbitalCamMode === 'follow'
              ? 'bg-secondary text-foreground'
              : 'text-muted-foreground hover:text-foreground'}"
          >
            Follow
          </button>
        </div>
      {/if}

      <button
        type="button"
        onclick={handleReset}
        title="Recenter 3D camera"
        class="pointer-events-auto inline-flex cursor-pointer items-center gap-1 rounded-md border border-border bg-card/85 px-2 py-1.5 text-[11px] font-medium text-muted-foreground backdrop-blur-sm transition-colors hover:border-ring/60 hover:text-foreground"
      >
        <RotateCcw class="h-3 w-3" />
        <span>Reset</span>
      </button>

      <button
        type="button"
        onclick={() => mcStore.setBroadcastMode(true)}
        title="Enter full-screen Broadcast Mode (B)"
        class="pointer-events-auto inline-flex cursor-pointer items-center gap-1 rounded-md border border-sky-500/35 bg-sky-500/10 px-2.5 py-1.5 text-[11px] font-medium text-sky-200 backdrop-blur-sm transition-colors hover:bg-sky-500/20 hover:border-sky-400/60"
      >
        <Maximize2 class="h-3 w-3" />
        <span>Broadcast</span>
      </button>
    </div>

    <!-- Standby badge -->
    {#if !vessel}
      <div class="pointer-events-none absolute inset-0 flex items-center justify-center z-[3]">
        <div
          class="flex items-center gap-2 rounded-md border border-border bg-card/85 px-3.5 py-2 text-xs text-muted-foreground backdrop-blur-sm"
        >
          <span class="h-1.5 w-1.5 rounded-full bg-muted-foreground/50"></span>
          <span>Waiting for live flight telemetry</span>
        </div>
      </div>
    {/if}

    <!-- Bottom-left: quiet mono readout -->
    <div
      class="pointer-events-none absolute bottom-3 left-3 z-[4] flex flex-col gap-1 rounded-md border border-border/70 bg-card/80 px-2.5 py-1.5 backdrop-blur-sm"
    >
      <div class="tabular-mono flex flex-wrap items-center gap-x-2 text-[11px] text-foreground/90">
        {#if effectiveMode === "ground"}
          <span><span class="text-muted-foreground">ALT</span> {vessel ? formatAlt(vessel.alt_agl_m) : "—"}</span>
          <span class="text-border">·</span>
          <span><span class="text-muted-foreground">SPD</span> {vessel ? formatSpeed(vessel.surf_speed_ms) : "—"}</span>
          <span class="text-border">·</span>
          <span><span class="text-muted-foreground">HDG</span> {vessel ? formatHeading(vessel.heading_deg) : "—"}</span>
          <span class="text-border">·</span>
          <span><span class="text-muted-foreground">PIT</span> {vessel ? formatPitch(vessel.pitch_deg) : "—"}</span>
        {:else}
          <span><span class="text-muted-foreground">ALT</span> {vessel ? formatAlt(vessel.alt_asl_m) : "—"}</span>
          <span class="text-border">·</span>
          <span><span class="text-muted-foreground">ORB</span> {vessel ? formatSpeed(vessel.orb_speed_ms) : "—"}</span>
          <span class="text-border">·</span>
          <span><span class="text-muted-foreground">ECC</span> {vessel ? (vessel.ecc || vessel.eccentricity || 0).toFixed(3) : "—"}</span>
          <span class="text-border">·</span>
          <span><span class="text-muted-foreground">INC</span> {vessel ? `${(vessel.inc_deg || vessel.inclination_deg || 0).toFixed(1)}°` : "—"}</span>
          {#if vessel?.next_orbit}
            <span class="text-border">·</span>
            <span class="text-sky-300">SOI {vessel.next_orbit.body}</span>
          {/if}
        {/if}
        <span class="text-border">·</span>
        <span><span class="text-muted-foreground">TRAIL</span> {trailCount} PTS</span>
      </div>
      <div class="text-[10px] tracking-wide text-muted-foreground/80">
        LMB Orbit · RMB Pan · Scroll Zoom
      </div>
    </div>
  {/if}
</div>
