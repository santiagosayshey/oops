<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import * as THREE from 'three';
  import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
  import {
    Activity,
    ChevronDown,
    Compass,
    Flag,
    Layers,
    MapPin,
    Maximize2,
    Navigation,
    Pause,
    Play,
    RotateCcw,
    SkipBack,
    SkipForward,
    Video,
  } from 'lucide-svelte';
  import {
    formatAltCompact,
    formatMissionTime,
    interpolateSample,
    phaseColor,
    sampleColorRgb,
    warpColor,
  } from '../lib/flight';
  import type {
    FlightCameraMode,
    FlightColorMode,
    FlightDocument,
    FlightEvent,
    FlightSample,
    RunwayLandmark,
  } from '../lib/types';

  interface Props {
    flight: FlightDocument | null;
    currentTime: number;
    playing: boolean;
    playbackSpeed: number;
    showBiomeEvents: boolean;
    loading?: boolean;
    onSeek: (t: number) => void;
    onTogglePlay: () => void;
    onSpeedChange: (spd: number) => void;
    onToggleBiomeEvents: () => void;
  }

  let {
    flight,
    currentTime,
    playing,
    playbackSpeed,
    showBiomeEvents,
    loading = false,
    onSeek,
    onTogglePlay,
    onSpeedChange,
    onToggleBiomeEvents,
  }: Props = $props();

  // 1 Three.js world unit = 1 km (1000 m) for rock-solid depth precision across 100 m .. 1,000 km
  const M_TO_KM = 0.001;

  let colorMode = $state<FlightColorMode>('phase');
  let cameraMode = $state<FlightCameraMode>('orbit');
  let showCurtain = $state(true);
  let showPins = $state(true);
  let showGlideslope = $state(true);
  let vScale = $state<1 | 2 | 5>(1);
  let visibleLandmarks = $state<Record<string, boolean>>({});
  let showLandmarkMenu = $state(false);

  let containerEl: HTMLDivElement | undefined;
  let canvasEl: HTMLCanvasElement | undefined;
  let leaderSvgEl: SVGSVGElement | undefined;
  let landmarkOverlayEl: HTMLDivElement | undefined;
  let eventOverlayEl: HTMLDivElement | undefined;

  // Derived flight bounds / live interpolated sample
  const samples = $derived(flight?.samples ?? []);
  const allEvents = $derived(flight?.events ?? []);
  const biomeEventCount = $derived(allEvents.filter((ev) => ev.category === 'biome').length);
  const visibleEvents = $derived(
    showBiomeEvents ? allEvents : allEvents.filter((ev) => ev.category !== 'biome'),
  );
  const flightLandmarks = $derived(flight?.landmarks ?? []);
  const visibleLandmarkCount = $derived(
    flightLandmarks.filter((lm) => Boolean(visibleLandmarks[lm.id])).length,
  );
  const tStart = $derived(samples.length > 0 ? samples[0].t : 0);
  const tEnd = $derived(samples.length > 0 ? samples[samples.length - 1].t : 0);
  const durationS = $derived(Math.max(0.001, tEnd - tStart));
  const maxSpd = $derived(Math.max(10, flight?.summary.max_spd_ms ?? 100));

  const liveSample = $derived.by((): FlightSample | null => {
    if (samples.length === 0) return null;
    return interpolateSample(samples, currentTime);
  });

  const uniquePhases = $derived.by((): string[] => {
    if (!flight) return [];
    if (flight.summary.phases.length > 0) return flight.summary.phases;
    const set = new Set<string>();
    for (const s of samples) {
      if (s.phase) set.add(s.phase);
    }
    return Array.from(set);
  });

  // Three.js runtime state (imperative, outside Svelte reactivity)
  let renderer: THREE.WebGLRenderer | null = null;
  let scene: THREE.Scene | null = null;
  let camera: THREE.PerspectiveCamera | null = null;
  let controls: OrbitControls | null = null;
  let rafId = 0;

  let envGroup: THREE.Group | null = null;
  let trackGroup: THREE.Group | null = null;
  let curtainGroup: THREE.Group | null = null;
  let landmarkGroup: THREE.Group | null = null;
  let pinGroup: THREE.Group | null = null;
  let craftGroup: THREE.Group | null = null;
  let rocketPlumeMesh: THREE.Mesh | null = null;

  interface LandmarkRenderEntry {
    root: THREE.Group;
    glideslope: THREE.Group | null;
  }
  interface PinRenderEntry {
    group: THREE.Group;
    category: string;
  }
  let landmarkEntries = new Map<string, LandmarkRenderEntry>();
  let pinEntries: PinRenderEntry[] = [];

  let trackLineGeom: THREE.BufferGeometry | null = null;
  let ribbonGeom: THREE.BufferGeometry | null = null;
  let curtainGeom: THREE.BufferGeometry | null = null;
  let curtainRibsGeom: THREE.BufferGeometry | null = null;
  let renderedSamples: FlightSample[] = [];

  let prevCraftPos: THREE.Vector3 | null = null;
  let lastBuiltFlightId: string | null = null;

  // Projected label registries + pooled SVG leader lines for zero-churn 60fps de-overlapping
  interface LabelAnchor {
    el: HTMLElement;
    worldPos: THREE.Vector3;
    color: string;
    width: number;
    height: number;
    kind: 'landmark' | 'event';
    landmarkId?: string;
    category?: string;
  }
  interface LeaderPoolItem {
    line: SVGLineElement;
    dot: SVGCircleElement;
  }
  let landmarkLabels: LabelAnchor[] = [];
  let eventLabels: LabelAnchor[] = [];
  let leaderPool: LeaderPoolItem[] = [];
  const projVec = new THREE.Vector3();

  function disposeGroup(group: THREE.Group | null): void {
    if (!group) return;
    group.traverse((obj) => {
      if (
        obj instanceof THREE.Mesh ||
        obj instanceof THREE.Line ||
        obj instanceof THREE.LineSegments
      ) {
        obj.geometry?.dispose();
        const mat = obj.material;
        if (Array.isArray(mat)) {
          mat.forEach((m) => m.dispose());
        } else {
          mat?.dispose();
        }
      }
    });
    group.clear();
  }

  function toSceneVec(xM: number, yM: number, zM: number, vs = vScale): THREE.Vector3 {
    return new THREE.Vector3(xM * M_TO_KM, yM * M_TO_KM * vs, zM * M_TO_KM);
  }

  function decimateSamples(all: FlightSample[], maxPoints = 6000): FlightSample[] {
    if (all.length <= maxPoints) return all;
    const out: FlightSample[] = [];
    const stride = (all.length - 1) / (maxPoints - 1);
    for (let i = 0; i < maxPoints; i++) {
      out.push(all[Math.round(i * stride)]);
    }
    return out;
  }

  function buildCraftMarker(kind: 'aircraft' | 'rocket'): THREE.Group {
    const root = new THREE.Group();
    rocketPlumeMesh = null;

    const bodyMat = new THREE.MeshStandardMaterial({
      color: 0xe6edf8,
      roughness: 0.35,
      metalness: 0.35,
      emissive: 0x1b2438,
      emissiveIntensity: 0.45,
    });
    const wingMat = new THREE.MeshStandardMaterial({
      color: 0x7dcfff,
      roughness: 0.4,
      metalness: 0.25,
      emissive: 0x244a66,
      emissiveIntensity: 0.4,
    });
    const accentMat = new THREE.MeshStandardMaterial({
      color: kind === 'rocket' ? 0xbb9af7 : 0x7aa2f7,
      roughness: 0.3,
      metalness: 0.3,
      emissive: kind === 'rocket' ? 0x3b2a66 : 0x1f3666,
      emissiveIntensity: 0.6,
    });

    if (kind === 'aircraft') {
      // Aircraft silhouette: nose along -Z, right wing +X, dorsal +Y
      const fuse = new THREE.Mesh(new THREE.ConeGeometry(0.16, 1.3, 10), bodyMat);
      fuse.rotation.x = -Math.PI / 2;
      fuse.position.z = -0.15;
      root.add(fuse);

      const aft = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.11, 0.75, 10), bodyMat);
      aft.rotation.x = Math.PI / 2;
      aft.position.z = 0.65;
      root.add(aft);

      // Swept main wings
      const wingShape = new THREE.Shape();
      wingShape.moveTo(0, 0.35);
      wingShape.lineTo(1.15, -0.35);
      wingShape.lineTo(1.15, -0.58);
      wingShape.lineTo(0, -0.25);
      wingShape.lineTo(-1.15, -0.58);
      wingShape.lineTo(-1.15, -0.35);
      wingShape.closePath();
      const wingGeom = new THREE.ExtrudeGeometry(wingShape, { depth: 0.04, bevelEnabled: false });
      wingGeom.rotateX(-Math.PI / 2);
      const wings = new THREE.Mesh(wingGeom, wingMat);
      wings.position.set(0, -0.02, 0.12);
      root.add(wings);

      // Horizontal stabilizers
      const hstab = new THREE.Mesh(new THREE.BoxGeometry(0.82, 0.035, 0.24), accentMat);
      hstab.position.set(0, 0.02, 0.86);
      root.add(hstab);

      // Vertical tail fin
      const vfin = new THREE.Mesh(new THREE.BoxGeometry(0.04, 0.42, 0.34), accentMat);
      vfin.position.set(0, 0.22, 0.82);
      root.add(vfin);

      // Exhaust glow
      const glow = new THREE.Mesh(
        new THREE.SphereGeometry(0.11, 8, 8),
        new THREE.MeshBasicMaterial({ color: 0xe0af68 }),
      );
      glow.position.set(0, 0, 1.04);
      root.add(glow);
    } else {
      // Rocket silhouette: nosecone along -Z so Euler(pitch, -hdg, -roll, 'YXZ') points straight up at pitch=90
      const nose = new THREE.Mesh(new THREE.ConeGeometry(0.22, 0.75, 12), accentMat);
      nose.rotation.x = -Math.PI / 2;
      nose.position.z = -0.85;
      root.add(nose);

      const core = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.24, 1.5, 12), bodyMat);
      core.rotation.x = Math.PI / 2;
      core.position.z = 0.25;
      root.add(core);

      // 4 tail fins
      for (let i = 0; i < 4; i++) {
        const fin = new THREE.Mesh(new THREE.BoxGeometry(0.04, 0.44, 0.42), wingMat);
        const ang = (i * Math.PI) / 2;
        fin.position.set(Math.sin(ang) * 0.28, Math.cos(ang) * 0.28, 0.82);
        fin.rotation.z = -ang;
        root.add(fin);
      }

      // Dynamic engine plume cone
      const plumeGeom = new THREE.ConeGeometry(0.18, 1.1, 10);
      plumeGeom.translate(0, -0.55, 0);
      plumeGeom.rotateX(-Math.PI / 2);
      const plumeMat = new THREE.MeshBasicMaterial({
        color: 0xff9e64,
        transparent: true,
        opacity: 0.85,
      });
      rocketPlumeMesh = new THREE.Mesh(plumeGeom, plumeMat);
      rocketPlumeMesh.position.z = 1.02;
      root.add(rocketPlumeMesh);
    }

    // Crisp local axes triad (X right red, Y up green, -Z nose cyan)
    const axisLen = 1.35;
    const axesGeom = new THREE.BufferGeometry();
    axesGeom.setAttribute(
      'position',
      new THREE.Float32BufferAttribute(
        [0, 0, 0, axisLen, 0, 0, 0, 0, 0, 0, axisLen, 0, 0, 0, 0, 0, 0, -axisLen * 1.2],
        3,
      ),
    );
    axesGeom.setAttribute(
      'color',
      new THREE.Float32BufferAttribute(
        [
          0.97, 0.46, 0.56, 0.97, 0.46, 0.56,
          0.62, 0.81, 0.42, 0.62, 0.81, 0.42,
          0.49, 0.81, 1.0, 0.49, 0.81, 1.0,
        ],
        3,
      ),
    );
    const axesLines = new THREE.LineSegments(
      axesGeom,
      new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.9 }),
    );
    root.add(axesLines);

    return root;
  }

  function rebuildGridAndCompass(doc: FlightDocument): void {
    if (!envGroup) return;
    disposeGroup(envGroup);

    const b = doc.bounds;
    const spanKm = Math.max(12, (b.horiz_span_m * M_TO_KM) * 1.8 + 14);
    // Choose crisp grid spacing
    const stepKm =
      spanKm > 300 ? 25 : spanKm > 140 ? 10 : spanKm > 55 ? 5 : spanKm > 20 ? 2 : 1;
    const gridSize = Math.ceil(spanKm / stepKm) * stepKm;
    const divisions = Math.max(8, Math.round(gridSize / stepKm));

    const cx = Math.round((b.center[0] * M_TO_KM) / stepKm) * stepKm;
    const cz = Math.round((b.center[2] * M_TO_KM) / stepKm) * stepKm;

    // Subtle sea-level plane
    const planeGeom = new THREE.PlaneGeometry(gridSize * 1.25, gridSize * 1.25);
    planeGeom.rotateX(-Math.PI / 2);
    const planeMat = new THREE.MeshBasicMaterial({
      color: doc.meta.body.toLowerCase() === 'kerbin' ? 0x101829 : 0x161822,
      transparent: true,
      opacity: 0.72,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const seaPlane = new THREE.Mesh(planeGeom, planeMat);
    seaPlane.position.set(cx, -0.005, cz);
    envGroup.add(seaPlane);

    // Aerospace coordinate grid
    const grid = new THREE.GridHelper(gridSize, divisions, 0x3b486b, 0x22283d);
    grid.position.set(cx, 0.0, cz);
    const mats = Array.isArray(grid.material) ? grid.material : [grid.material];
    mats.forEach((m) => {
      m.transparent = true;
      m.opacity = 0.65;
    });
    envGroup.add(grid);

    // Subtle North/East origin crosshair at (0, 0, 0)
    const crossLen = Math.min(gridSize * 0.15, 6);
    const crossGeom = new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(-crossLen, 0.006, 0),
      new THREE.Vector3(crossLen, 0.006, 0),
      new THREE.Vector3(0, 0.006, -crossLen),
      new THREE.Vector3(0, 0.006, crossLen),
    ]);
    envGroup.add(
      new THREE.LineSegments(
        crossGeom,
        new THREE.LineBasicMaterial({ color: 0x7aa2f7, transparent: true, opacity: 0.45 }),
      ),
    );
  }

  function rebuildLandmarks(doc: FlightDocument): void {
    if (!landmarkGroup) return;
    disposeGroup(landmarkGroup);
    landmarkEntries.clear();
    landmarkLabels = [];
    if (landmarkOverlayEl) landmarkOverlayEl.innerHTML = '';

    for (const lm of doc.landmarks) {
      const lmRoot = new THREE.Group();
      let gsChild: THREE.Group | null = null;

      if (lm.type === 'runway') {
        const s = toSceneVec(lm.start[0], lm.start[1], lm.start[2]);
        const e = toSceneVec(lm.end[0], lm.end[1], lm.end[2]);
        const mid = s.clone().add(e).multiplyScalar(0.5);
        const dir = e.clone().sub(s);
        const lenKm = Math.max(0.2, Math.hypot(dir.x, dir.z));
        const widthKm = Math.max(lm.width_m * M_TO_KM, 0.09);
        const yaw = Math.atan2(dir.x, dir.z);

        const rwyGrp = new THREE.Group();
        rwyGrp.position.set(mid.x, mid.y + 0.004, mid.z);
        rwyGrp.rotation.y = yaw;

        // Runway deck
        const deck = new THREE.Mesh(
          new THREE.BoxGeometry(widthKm, 0.012, lenKm),
          new THREE.MeshStandardMaterial({
            color: 0x2c3247,
            roughness: 0.85,
            metalness: 0.1,
            emissive: 0x141926,
          }),
        );
        rwyGrp.add(deck);

        // Crisp border outline
        const borderEdges = new THREE.EdgesGeometry(new THREE.BoxGeometry(widthKm, 0.014, lenKm));
        rwyGrp.add(
          new THREE.LineSegments(
            borderEdges,
            new THREE.LineBasicMaterial({ color: 0x7dcfff, transparent: true, opacity: 0.75 }),
          ),
        );

        // Centerline dashes
        const dashPts: THREE.Vector3[] = [];
        const dashCount = Math.max(6, Math.min(20, Math.round(lenKm * 8)));
        for (let i = 0; i < dashCount; i++) {
          const z0 = -lenKm * 0.44 + (i / dashCount) * lenKm * 0.88;
          const z1 = z0 + (lenKm * 0.88) / (dashCount * 1.9);
          dashPts.push(new THREE.Vector3(0, 0.01, z0), new THREE.Vector3(0, 0.01, z1));
        }
        rwyGrp.add(
          new THREE.LineSegments(
            new THREE.BufferGeometry().setFromPoints(dashPts),
            new THREE.LineBasicMaterial({ color: 0xe2e8f0, transparent: true, opacity: 0.9 }),
          ),
        );

        lmRoot.add(rwyGrp);

        // 3-degree glideslope reference cones (child of this runway so toggling the runway toggles its cone)
        if (doc.meta.kind === 'aircraft') {
          gsChild = new THREE.Group();
          addRunwayGlideslopes(lm, s, e, gsChild);
          gsChild.visible = showGlideslope;
          lmRoot.add(gsChild);
        }

        // Floating HUD label
        if (landmarkOverlayEl) {
          const badge = document.createElement('div');
          badge.className =
            'pointer-events-none absolute top-0 left-0 px-1.5 py-0.5 rounded bg-base-200/90 border border-secondary/50 text-[10px] font-mono text-secondary whitespace-nowrap shadow';
          badge.textContent = lm.name;
          landmarkOverlayEl.appendChild(badge);
          landmarkLabels.push({
            el: badge,
            worldPos: new THREE.Vector3(mid.x, mid.y + 0.05, mid.z),
            color: '#7dcfff',
            width: badge.offsetWidth || 104,
            height: badge.offsetHeight || 20,
            kind: 'landmark',
            landmarkId: lm.id,
          });
        }
      } else if (lm.type === 'pad') {
        const p = toSceneVec(lm.pos[0], lm.pos[1], lm.pos[2]);
        const rKm = Math.max(lm.radius_m * M_TO_KM, 0.07);
        const padMesh = new THREE.Mesh(
          new THREE.CylinderGeometry(rKm, rKm * 1.15, 0.025, 8),
          new THREE.MeshStandardMaterial({
            color: 0x3b4252,
            roughness: 0.7,
            metalness: 0.2,
          }),
        );
        padMesh.position.set(p.x, p.y + 0.012, p.z);
        lmRoot.add(padMesh);

        const ring = new THREE.Mesh(
          new THREE.RingGeometry(rKm * 0.85, rKm * 1.05, 16),
          new THREE.MeshBasicMaterial({
            color: 0xe0af68,
            side: THREE.DoubleSide,
            transparent: true,
            opacity: 0.8,
          }),
        );
        ring.rotation.x = -Math.PI / 2;
        ring.position.set(p.x, p.y + 0.028, p.z);
        lmRoot.add(ring);

        if (landmarkOverlayEl) {
          const badge = document.createElement('div');
          badge.className =
            'pointer-events-none absolute top-0 left-0 px-1.5 py-0.5 rounded bg-base-200/90 border border-warning/50 text-[10px] font-mono text-warning whitespace-nowrap shadow';
          badge.textContent = lm.name;
          landmarkOverlayEl.appendChild(badge);
          landmarkLabels.push({
            el: badge,
            worldPos: new THREE.Vector3(p.x, p.y + 0.06, p.z),
            color: '#e0af68',
            width: badge.offsetWidth || 96,
            height: badge.offsetHeight || 20,
            kind: 'landmark',
            landmarkId: lm.id,
          });
        }
      }

      const isVis =
        visibleLandmarks[lm.id] !== undefined ? Boolean(visibleLandmarks[lm.id]) : lm.default_visible;
      lmRoot.visible = isVis;
      landmarkGroup.add(lmRoot);
      landmarkEntries.set(lm.id, { root: lmRoot, glideslope: gsChild });
    }
  }

  function addRunwayGlideslopes(
    lm: RunwayLandmark,
    startPt: THREE.Vector3,
    endPt: THREE.Vector3,
    targetGroup: THREE.Group,
  ): void {
    const axis = endPt.clone().sub(startPt);
    axis.y = 0;
    if (axis.lengthSq() < 1e-8) return;
    axis.normalize();
    const right = new THREE.Vector3(-axis.z, 0, axis.x);
    const slope = Math.tan(((lm.glideslope_deg || 3.0) * Math.PI) / 180) * vScale;
    const reachKm = 12.0;

    // Render 3 deg approach cone extending outward from both runway thresholds
    const ends: Array<{ anchor: THREE.Vector3; outDir: THREE.Vector3 }> = [
      { anchor: startPt, outDir: axis.clone().negate() },
      { anchor: endPt, outDir: axis.clone() },
    ];

    for (const { anchor, outDir } of ends) {
      const tip = anchor
        .clone()
        .addScaledVector(outDir, reachKm)
        .add(new THREE.Vector3(0, reachKm * slope, 0));

      // Centerline glideslope beam
      const centerGeom = new THREE.BufferGeometry().setFromPoints([anchor, tip]);
      targetGroup.add(
        new THREE.Line(
          centerGeom,
          new THREE.LineBasicMaterial({
            color: 0x9ece6a,
            transparent: true,
            opacity: 0.65,
          }),
        ),
      );

      // Subtle flared approach gate edges (±2.5 deg lateral) + 3/6/9/12 km distance gates
      const spreadAtEnd = reachKm * Math.tan((2.5 * Math.PI) / 180);
      const vSpread = reachKm * Math.tan((0.45 * Math.PI) / 180) * vScale;
      const tipL = tip.clone().addScaledVector(right, -spreadAtEnd);
      const tipR = tip.clone().addScaledVector(right, spreadAtEnd);
      const tipTop = tip.clone().add(new THREE.Vector3(0, vSpread, 0));
      const tipBot = tip.clone().add(new THREE.Vector3(0, -vSpread, 0));

      const wirePts: THREE.Vector3[] = [
        anchor, tipL,
        anchor, tipR,
        anchor, tipTop,
        anchor, tipBot,
      ];

      for (const distKm of [3, 6, 9, 12]) {
        const f = distKm / reachKm;
        const c = anchor
          .clone()
          .addScaledVector(outDir, distKm)
          .add(new THREE.Vector3(0, distKm * slope, 0));
        const sw = spreadAtEnd * f;
        const sh = Math.max(0.015, vSpread * f);
        const tl = c.clone().addScaledVector(right, -sw).add(new THREE.Vector3(0, sh, 0));
        const tr = c.clone().addScaledVector(right, sw).add(new THREE.Vector3(0, sh, 0));
        const br = c.clone().addScaledVector(right, sw).add(new THREE.Vector3(0, -sh, 0));
        const bl = c.clone().addScaledVector(right, -sw).add(new THREE.Vector3(0, -sh, 0));
        wirePts.push(tl, tr, tr, br, br, bl, bl, tl);
      }

      targetGroup.add(
        new THREE.LineSegments(
          new THREE.BufferGeometry().setFromPoints(wirePts),
          new THREE.LineBasicMaterial({
            color: 0x9ece6a,
            transparent: true,
            opacity: 0.24,
          }),
        ),
      );
    }
  }

  function rebuildTrackAndCurtain(doc: FlightDocument): void {
    if (!trackGroup || !curtainGroup || !pinGroup) return;
    disposeGroup(trackGroup);
    disposeGroup(curtainGroup);
    disposeGroup(pinGroup);
    trackLineGeom = null;
    ribbonGeom = null;
    curtainGeom = null;
    curtainRibsGeom = null;
    pinEntries = [];
    eventLabels = [];
    if (eventOverlayEl) eventOverlayEl.innerHTML = '';

    const pts = decimateSamples(doc.samples);
    renderedSamples = pts;
    const n = pts.length;
    if (n < 2) return;

    const linePos = new Float32Array(n * 3);
    const lineCol = new Float32Array(n * 3);
    const groundPos = new Float32Array(n * 3);

    // Ribbon strip (width proportional to flight scale so it looks crisp at any range)
    const ribbonHalfW = Math.max(0.018, Math.min(0.65, (doc.bounds.span_m * M_TO_KM) * 0.0022));
    const ribPos = new Float32Array(n * 2 * 3);
    const ribCol = new Float32Array(n * 2 * 3);
    const ribIdx: number[] = [];

    // Vertical Tacview curtain quad strip (top = flight path, bottom = terrain_y)
    const curtPos = new Float32Array(n * 2 * 3);
    const curtCol = new Float32Array(n * 2 * 3);
    const curtIdx: number[] = [];

    const maxV = Math.max(10, doc.summary.max_spd_ms);

    for (let i = 0; i < n; i++) {
      const s = pts[i];
      const x = s.x * M_TO_KM;
      const y = s.y * M_TO_KM * vScale;
      const z = s.z * M_TO_KM;
      const gy = Math.max(0, s.terrain_y) * M_TO_KM * vScale;

      linePos[i * 3] = x;
      linePos[i * 3 + 1] = y;
      linePos[i * 3 + 2] = z;

      groundPos[i * 3] = x;
      groundPos[i * 3 + 1] = gy + 0.005;
      groundPos[i * 3 + 2] = z;

      const [r, g, b] = sampleColorRgb(s, colorMode, maxV);
      lineCol[i * 3] = r;
      lineCol[i * 3 + 1] = g;
      lineCol[i * 3 + 2] = b;

      // Tangent for horizontal ribbon lateral vector
      const prev = pts[Math.max(0, i - 1)];
      const next = pts[Math.min(n - 1, i + 1)];
      let tx = (next.x - prev.x) * M_TO_KM;
      let tz = (next.z - prev.z) * M_TO_KM;
      const tLen = Math.hypot(tx, tz);
      let rx = 1;
      let rz = 0;
      if (tLen > 1e-6) {
        tx /= tLen;
        tz /= tLen;
        rx = -tz;
        rz = tx;
      }

      const vi = i * 6;
      ribPos[vi] = x - rx * ribbonHalfW;
      ribPos[vi + 1] = y;
      ribPos[vi + 2] = z - rz * ribbonHalfW;
      ribPos[vi + 3] = x + rx * ribbonHalfW;
      ribPos[vi + 4] = y;
      ribPos[vi + 5] = z + rz * ribbonHalfW;

      ribCol[vi] = r;
      ribCol[vi + 1] = g;
      ribCol[vi + 2] = b;
      ribCol[vi + 3] = r;
      ribCol[vi + 4] = g;
      ribCol[vi + 5] = b;

      // Curtain top & bottom vertices
      curtPos[vi] = x;
      curtPos[vi + 1] = y;
      curtPos[vi + 2] = z;
      curtPos[vi + 3] = x;
      curtPos[vi + 4] = gy;
      curtPos[vi + 5] = z;

      curtCol[vi] = r;
      curtCol[vi + 1] = g;
      curtCol[vi + 2] = b;
      curtCol[vi + 3] = r * 0.35;
      curtCol[vi + 4] = g * 0.35;
      curtCol[vi + 5] = b * 0.35;

      if (i < n - 1) {
        const a = i * 2;
        const bIdx = a + 1;
        const c = a + 2;
        const d = a + 3;
        ribIdx.push(a, bIdx, c, bIdx, d, c);
        curtIdx.push(a, bIdx, c, bIdx, d, c);
      }
    }

    // Core path line
    trackLineGeom = new THREE.BufferGeometry();
    trackLineGeom.setAttribute('position', new THREE.BufferAttribute(linePos, 3));
    trackLineGeom.setAttribute('color', new THREE.BufferAttribute(lineCol, 3));
    trackGroup.add(
      new THREE.Line(
        trackLineGeom,
        new THREE.LineBasicMaterial({ vertexColors: true }),
      ),
    );

    // 3D Path Ribbon
    ribbonGeom = new THREE.BufferGeometry();
    ribbonGeom.setAttribute('position', new THREE.BufferAttribute(ribPos, 3));
    ribbonGeom.setAttribute('color', new THREE.BufferAttribute(ribCol, 3));
    ribbonGeom.setIndex(ribIdx);
    trackGroup.add(
      new THREE.Mesh(
        ribbonGeom,
        new THREE.MeshBasicMaterial({
          vertexColors: true,
          side: THREE.DoubleSide,
          transparent: true,
          opacity: 0.78,
        }),
      ),
    );

    // Ground track projection
    const groundGeom = new THREE.BufferGeometry();
    groundGeom.setAttribute('position', new THREE.BufferAttribute(groundPos, 3));
    trackGroup.add(
      new THREE.Line(
        groundGeom,
        new THREE.LineBasicMaterial({
          color: 0x565f89,
          transparent: true,
          opacity: 0.55,
        }),
      ),
    );

    // Vertical Tacview curtain mesh
    curtainGeom = new THREE.BufferGeometry();
    curtainGeom.setAttribute('position', new THREE.BufferAttribute(curtPos, 3));
    curtainGeom.setAttribute('color', new THREE.BufferAttribute(curtCol, 3));
    curtainGeom.setIndex(curtIdx);
    curtainGroup.add(
      new THREE.Mesh(
        curtainGeom,
        new THREE.MeshBasicMaterial({
          vertexColors: true,
          side: THREE.DoubleSide,
          transparent: true,
          opacity: 0.2,
          depthWrite: false,
        }),
      ),
    );

    // Vertical drop ribs along curtain (iconic Tacview altitude posts)
    const ribStep = Math.max(1, Math.floor(n / 90));
    const ribDropPos: number[] = [];
    const ribDropCol: number[] = [];
    for (let i = 0; i < n; i += ribStep) {
      const s = pts[i];
      const x = s.x * M_TO_KM;
      const y = s.y * M_TO_KM * vScale;
      const z = s.z * M_TO_KM;
      const gy = Math.max(0, s.terrain_y) * M_TO_KM * vScale;
      const [r, g, b] = sampleColorRgb(s, colorMode, maxV);
      ribDropPos.push(x, y, z, x, gy, z);
      ribDropCol.push(r, g, b, r * 0.3, g * 0.3, b * 0.3);
    }
    curtainRibsGeom = new THREE.BufferGeometry();
    curtainRibsGeom.setAttribute('position', new THREE.Float32BufferAttribute(ribDropPos, 3));
    curtainRibsGeom.setAttribute('color', new THREE.Float32BufferAttribute(ribDropCol, 3));
    curtainGroup.add(
      new THREE.LineSegments(
        curtainRibsGeom,
        new THREE.LineBasicMaterial({
          vertexColors: true,
          transparent: true,
          opacity: 0.42,
          depthWrite: false,
        }),
      ),
    );

    // Event pins (grouped per event so category filtering toggles without rebuilding geometry)
    const pinRadius = Math.max(0.055, Math.min(0.9, (doc.bounds.span_m * M_TO_KM) * 0.005));
    const behaviorGeom = new THREE.OctahedronGeometry(pinRadius, 0);
    const biomeGeom = new THREE.OctahedronGeometry(pinRadius * 0.62, 0);
    for (const ev of doc.events) {
      const ep = toSceneVec(ev.x, ev.y, ev.z);
      const isBiome = ev.category === 'biome';
      const colHex = isBiome ? '#73daca' : phaseColor(ev.phase);
      const evGrp = new THREE.Group();
      const pinMesh = new THREE.Mesh(
        (isBiome ? biomeGeom : behaviorGeom).clone(),
        new THREE.MeshBasicMaterial({
          color: colHex,
          transparent: isBiome,
          opacity: isBiome ? 0.72 : 1.0,
        }),
      );
      pinMesh.position.copy(ep);
      evGrp.add(pinMesh);

      // Vertical drop stem to sea level
      const stemGeom = new THREE.BufferGeometry().setFromPoints([
        ep,
        new THREE.Vector3(ep.x, 0, ep.z),
      ]);
      evGrp.add(
        new THREE.Line(
          stemGeom,
          new THREE.LineBasicMaterial({
            color: colHex,
            transparent: true,
            opacity: isBiome ? 0.22 : 0.42,
          }),
        ),
      );

      evGrp.visible = showPins && (showBiomeEvents || !isBiome);
      pinGroup.add(evGrp);
      pinEntries.push({ group: evGrp, category: ev.category });

      if (eventOverlayEl) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = isBiome
          ? 'pointer-events-auto cursor-pointer absolute top-0 left-0 px-1.5 py-0.5 rounded bg-base-200/80 hover:bg-accent/25 border text-[9px] font-mono text-base-content/80 whitespace-nowrap shadow transition-colors'
          : 'pointer-events-auto cursor-pointer absolute top-0 left-0 px-1.5 py-0.5 rounded bg-base-100/92 hover:bg-primary/25 border text-[10px] font-mono text-base-content whitespace-nowrap shadow transition-colors';
        btn.style.borderColor = colHex;
        btn.title = `${ev.label} (${formatMissionTime(ev.t, false)} · ${formatAltCompact(ev.alt)}) — Click to jump`;
        btn.innerHTML = `<span style="color:${colHex}">●</span> ${ev.label.replace(/</g, '&lt;')}`;
        btn.addEventListener('click', () => onSeek(ev.t));
        eventOverlayEl.appendChild(btn);
        eventLabels.push({
          el: btn,
          worldPos: ep.clone(),
          color: colHex,
          width: btn.offsetWidth || 86,
          height: btn.offsetHeight || 20,
          kind: 'event',
          category: ev.category,
        });
      }
    }
    behaviorGeom.dispose();
    biomeGeom.dispose();
  }

  function recolorTrackOnly(): void {
    if (!flight || renderedSamples.length < 2) return;
    const n = renderedSamples.length;
    const maxV = Math.max(10, flight.summary.max_spd_ms);

    const lineColAttr = trackLineGeom?.getAttribute('color') as THREE.BufferAttribute | undefined;
    const ribColAttr = ribbonGeom?.getAttribute('color') as THREE.BufferAttribute | undefined;
    const curtColAttr = curtainGeom?.getAttribute('color') as THREE.BufferAttribute | undefined;

    if (lineColAttr && ribColAttr && curtColAttr) {
      const lc = lineColAttr.array as Float32Array;
      const rc = ribColAttr.array as Float32Array;
      const cc = curtColAttr.array as Float32Array;
      for (let i = 0; i < n; i++) {
        const [r, g, b] = sampleColorRgb(renderedSamples[i], colorMode, maxV);
        lc[i * 3] = r;
        lc[i * 3 + 1] = g;
        lc[i * 3 + 2] = b;

        const vi = i * 6;
        rc[vi] = r;
        rc[vi + 1] = g;
        rc[vi + 2] = b;
        rc[vi + 3] = r;
        rc[vi + 4] = g;
        rc[vi + 5] = b;

        cc[vi] = r;
        cc[vi + 1] = g;
        cc[vi + 2] = b;
        cc[vi + 3] = r * 0.35;
        cc[vi + 4] = g * 0.35;
        cc[vi + 5] = b * 0.35;
      }
      lineColAttr.needsUpdate = true;
      ribColAttr.needsUpdate = true;
      curtColAttr.needsUpdate = true;
    }

    const dropColAttr = curtainRibsGeom?.getAttribute('color') as THREE.BufferAttribute | undefined;
    if (dropColAttr) {
      const dc = dropColAttr.array as Float32Array;
      const ribStep = Math.max(1, Math.floor(n / 90));
      let idx = 0;
      for (let i = 0; i < n && idx + 5 < dc.length; i += ribStep) {
        const [r, g, b] = sampleColorRgb(renderedSamples[i], colorMode, maxV);
        dc[idx] = r;
        dc[idx + 1] = g;
        dc[idx + 2] = b;
        dc[idx + 3] = r * 0.3;
        dc[idx + 4] = g * 0.3;
        dc[idx + 5] = b * 0.3;
        idx += 6;
      }
      dropColAttr.needsUpdate = true;
    }
  }

  function fitTrackCamera(): void {
    if (!camera || !controls || !flight) return;
    const b = flight.bounds;
    const minV = toSceneVec(b.min[0], b.min[1], b.min[2]);
    const maxV = toSceneVec(b.max[0], b.max[1], b.max[2]);
    const center = minV.clone().add(maxV).multiplyScalar(0.5);
    const size = maxV.clone().sub(minV);
    const radius = Math.max(1.2, size.length() * 0.55);

    cameraMode = 'orbit';
    controls.target.copy(center);
    camera.position.set(
      center.x - radius * 0.85,
      center.y + Math.max(radius * 0.65, 0.8),
      center.z + radius * 1.15,
    );
    controls.update();
  }

  function snapChaseCamera(): void {
    if (!camera || !controls || !liveSample) return;
    const pos = toSceneVec(liveSample.x, liveSample.y, liveSample.z);
    const hdgRad = (liveSample.hdg * Math.PI) / 180;
    // Behind the craft along its heading
    const dist = Math.max(1.2, Math.min(28, (flight?.bounds.span_m ?? 20000) * M_TO_KM * 0.08));
    const backX = -Math.sin(hdgRad) * dist;
    const backZ = Math.cos(hdgRad) * dist;
    controls.target.copy(pos);
    camera.position.set(pos.x + backX, pos.y + dist * 0.42, pos.z + backZ);
    controls.update();
    prevCraftPos = pos.clone();
  }

  function syncCraftPose(s: FlightSample | null): void {
    if (!craftGroup) return;
    if (!s) {
      craftGroup.visible = false;
      return;
    }
    craftGroup.visible = true;
    const nextPos = toSceneVec(s.x, s.y, s.z);
    craftGroup.position.copy(nextPos);

    // Exact aviation Euler: Y (-heading), X (+pitch), Z (-roll) with local -Z nose, +X right, +Y up
    const pitchRad = (s.pitch * Math.PI) / 180;
    const hdgRad = (s.hdg * Math.PI) / 180;
    const rollRad = (s.roll * Math.PI) / 180;
    craftGroup.rotation.set(pitchRad, -hdgRad, -rollRad, 'YXZ');

    if (rocketPlumeMesh) {
      const thr = Math.max(0, Math.min(1, s.thr));
      rocketPlumeMesh.visible = thr > 0.02;
      rocketPlumeMesh.scale.set(0.75 + thr * 0.4, 0.75 + thr * 0.4, 0.35 + thr * 1.35);
    }

    if (cameraMode === 'chase' && camera && controls) {
      if (prevCraftPos) {
        const dx = nextPos.x - prevCraftPos.x;
        const dy = nextPos.y - prevCraftPos.y;
        const dz = nextPos.z - prevCraftPos.z;
        camera.position.x += dx;
        camera.position.y += dy;
        camera.position.z += dz;
        controls.target.x += dx;
        controls.target.y += dy;
        controls.target.z += dz;
      } else {
        snapChaseCamera();
      }
    }
    prevCraftPos = nextPos.clone();
  }

  function ensureLeaderPool(count: number): void {
    if (!leaderSvgEl) return;
    const SVG_NS = 'http://www.w3.org/2000/svg';
    while (leaderPool.length < count) {
      const line = document.createElementNS(SVG_NS, 'line');
      line.setAttribute('stroke-width', '1');
      line.setAttribute('stroke-opacity', '0.65');
      line.style.display = 'none';

      const dot = document.createElementNS(SVG_NS, 'circle');
      dot.setAttribute('r', '2.5');
      dot.setAttribute('fill-opacity', '0.92');
      dot.style.display = 'none';

      leaderSvgEl.appendChild(line);
      leaderSvgEl.appendChild(dot);
      leaderPool.push({ line, dot });
    }
  }

  function updateProjectedLabels(width: number, height: number): void {
    const cam = camera;
    if (!cam) return;

    interface ActiveNode {
      item: LabelAnchor;
      ax: number;
      ay: number;
      cx: number;
      cy: number;
      w: number;
      h: number;
    }

    const active: ActiveNode[] = [];
    const collect = (items: LabelAnchor[]): void => {
      for (const item of items) {
        const enabled =
          item.kind === 'landmark'
            ? Boolean(item.landmarkId && visibleLandmarks[item.landmarkId])
            : showPins && (showBiomeEvents || item.category !== 'biome');
        if (!enabled) {
          item.el.style.display = 'none';
          continue;
        }
        projVec.copy(item.worldPos).project(cam);
        if (projVec.z < -1 || projVec.z > 1) {
          item.el.style.display = 'none';
          continue;
        }
        const ax = (projVec.x * 0.5 + 0.5) * width;
        const ay = (-projVec.y * 0.5 + 0.5) * height;
        if (ax < -40 || ax > width + 40 || ay < -30 || ay > height + 30) {
          item.el.style.display = 'none';
          continue;
        }
        item.el.style.display = 'block';
        // Cache real pill size once it becomes visible
        if (item.el.offsetWidth > 0 && item.el.offsetHeight > 0) {
          item.width = item.el.offsetWidth;
          item.height = item.el.offsetHeight;
        }
        const w = item.width;
        const h = item.height;
        const initOffsetY = item.kind === 'landmark' ? 14 : 18;
        active.push({
          item,
          ax,
          ay,
          cx: ax,
          cy: ay - initOffsetY - h * 0.5,
          w,
          h,
        });
      }
    };

    collect(landmarkLabels);
    collect(eventLabels);

    // Lightweight iterative 2D AABB repulsion so clustered labels gently fan apart without overlap
    const count = active.length;
    const padX = 6;
    const padY = 4;
    const minYBound = 46;
    const maxYBound = Math.max(minYBound + 20, height - 10);

    if (count > 1) {
      for (let iter = 0; iter < 8; iter++) {
        for (let i = 0; i < count; i++) {
          const a = active[i];
          for (let j = i + 1; j < count; j++) {
            const b = active[j];
            const dx = b.cx - a.cx;
            const dy = b.cy - a.cy;
            const ovX = (a.w + b.w) * 0.5 + padX - Math.abs(dx);
            const ovY = (a.h + b.h) * 0.5 + padY - Math.abs(dy);
            if (ovX > 0 && ovY > 0) {
              // Prefer vertical fanning for tightly stacked runway events, horizontal when wide apart
              if (ovY <= ovX * 0.9) {
                const push = ovY * 0.52;
                const dirY = dy === 0 ? (i % 2 === 0 ? -1 : 1) : dy > 0 ? 1 : -1;
                a.cy -= dirY * push;
                b.cy += dirY * push;
              } else {
                const push = ovX * 0.52;
                const tie = b.ax - a.ax;
                const dirX = dx === 0 ? (tie >= 0 ? 1 : -1) : dx > 0 ? 1 : -1;
                a.cx -= dirX * push;
                b.cx += dirX * push;
              }
            }
          }
        }
        // Gentle anchor tether on early passes + viewport clamping
        const pull = iter < 5 ? 0.05 : 0.0;
        for (let i = 0; i < count; i++) {
          const n = active[i];
          if (pull > 0) {
            const targetCy = n.ay - (n.item.kind === 'landmark' ? 14 : 18) - n.h * 0.5;
            n.cx += (n.ax - n.cx) * pull;
            n.cy += (targetCy - n.cy) * pull;
          }
          const halfW = n.w * 0.5 + 6;
          const halfH = n.h * 0.5;
          n.cx = Math.max(halfW, Math.min(width - halfW, n.cx));
          n.cy = Math.max(minYBound + halfH, Math.min(maxYBound - halfH, n.cy));
        }
      }
    } else if (count === 1) {
      const n = active[0];
      const halfW = n.w * 0.5 + 6;
      const halfH = n.h * 0.5;
      n.cx = Math.max(halfW, Math.min(width - halfW, n.cx));
      n.cy = Math.max(minYBound + halfH, Math.min(maxYBound - halfH, n.cy));
    }

    ensureLeaderPool(count);

    for (let i = 0; i < count; i++) {
      const n = active[i];
      n.item.el.style.transform = `translate3d(${n.cx.toFixed(1)}px, ${n.cy.toFixed(1)}px, 0) translate(-50%, -50%)`;

      const poolItem = leaderPool[i];
      if (!poolItem) continue;
      // Attach leader line to closest vertical edge of pill
      const edgeY = n.cy <= n.ay ? n.cy + n.h * 0.5 : n.cy - n.h * 0.5;
      const dist = Math.hypot(n.cx - n.ax, edgeY - n.ay);
      if (dist > 4) {
        poolItem.line.style.display = 'block';
        poolItem.line.setAttribute('x1', n.ax.toFixed(1));
        poolItem.line.setAttribute('y1', n.ay.toFixed(1));
        poolItem.line.setAttribute('x2', n.cx.toFixed(1));
        poolItem.line.setAttribute('y2', edgeY.toFixed(1));
        poolItem.line.setAttribute('stroke', n.item.color);

        poolItem.dot.style.display = 'block';
        poolItem.dot.setAttribute('cx', n.ax.toFixed(1));
        poolItem.dot.setAttribute('cy', n.ay.toFixed(1));
        poolItem.dot.setAttribute('fill', n.item.color);
      } else {
        poolItem.line.style.display = 'none';
        poolItem.dot.style.display = 'none';
      }
    }

    for (let i = count; i < leaderPool.length; i++) {
      leaderPool[i].line.style.display = 'none';
      leaderPool[i].dot.style.display = 'none';
    }
  }

  // Rebuild scene ONLY when flight or vScale changes (visibility & color toggles update in-place)
  $effect(() => {
    const doc = flight;
    const _vs = vScale;
    void _vs;
    untrack(() => {
      if (!scene || !craftGroup) return;

      if (!doc) {
        disposeGroup(envGroup);
        disposeGroup(trackGroup);
        disposeGroup(curtainGroup);
        disposeGroup(landmarkGroup);
        disposeGroup(pinGroup);
        disposeGroup(craftGroup);
        landmarkEntries.clear();
        pinEntries = [];
        landmarkLabels = [];
        eventLabels = [];
        visibleLandmarks = {};
        showLandmarkMenu = false;
        if (landmarkOverlayEl) landmarkOverlayEl.innerHTML = '';
        if (eventOverlayEl) eventOverlayEl.innerHTML = '';
        for (const lp of leaderPool) {
          lp.line.style.display = 'none';
          lp.dot.style.display = 'none';
        }
        lastBuiltFlightId = null;
        prevCraftPos = null;
        return;
      }

      const isNewFlight = lastBuiltFlightId !== doc.id;
      if (isNewFlight) {
        const nextVis: Record<string, boolean> = {};
        for (const lm of doc.landmarks) {
          nextVis[lm.id] = Boolean(lm.default_visible);
        }
        visibleLandmarks = nextVis;
        showLandmarkMenu = false;
      }

      rebuildGridAndCompass(doc);
      rebuildLandmarks(doc);
      rebuildTrackAndCurtain(doc);

      // Rebuild craft silhouette matching aircraft vs rocket
      disposeGroup(craftGroup);
      craftGroup.add(buildCraftMarker(doc.meta.kind));
      prevCraftPos = null;

      if (isNewFlight) {
        lastBuiltFlightId = doc.id;
        fitTrackCamera();
      }
      syncCraftPose(interpolateSample(doc.samples, currentTime));
    });
  });

  // Recolor path in-place on colorMode change
  $effect(() => {
    const _mode = colorMode;
    void _mode;
    recolorTrackOnly();
  });

  // Visibility toggles (curtain, pins + biome filter, per-landmark + glideslope)
  $effect(() => {
    if (curtainGroup) curtainGroup.visible = showCurtain;
    if (pinGroup) pinGroup.visible = showPins;
    for (const p of pinEntries) {
      p.group.visible = showPins && (showBiomeEvents || p.category !== 'biome');
    }
    for (const [id, entry] of landmarkEntries) {
      entry.root.visible = Boolean(visibleLandmarks[id]);
      if (entry.glideslope) entry.glideslope.visible = showGlideslope;
    }
  });

  // Update craft pose whenever currentTime changes
  $effect(() => {
    syncCraftPose(liveSample);
  });

  onMount(() => {
    if (!canvasEl || !containerEl) return;

    scene = new THREE.Scene();
    scene.background = new THREE.Color(0x0f111a);
    scene.fog = new THREE.FogExp2(0x0f111a, 0.00045);

    const w = Math.max(1, containerEl.clientWidth);
    const h = Math.max(1, containerEl.clientHeight);
    camera = new THREE.PerspectiveCamera(48, w / h, 0.02, 8000);
    camera.position.set(-20, 14, 24);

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
    controls.maxDistance = 4000;
    controls.minDistance = 0.15;

    // Studio aerospace lighting
    scene.add(new THREE.HemisphereLight(0xc8d8ff, 0x1a2033, 0.95));
    const dirLight = new THREE.DirectionalLight(0xffffff, 1.0);
    dirLight.position.set(120, 240, 100);
    scene.add(dirLight);

    envGroup = new THREE.Group();
    landmarkGroup = new THREE.Group();
    trackGroup = new THREE.Group();
    curtainGroup = new THREE.Group();
    pinGroup = new THREE.Group();
    craftGroup = new THREE.Group();

    scene.add(envGroup);
    scene.add(landmarkGroup);
    scene.add(curtainGroup);
    scene.add(trackGroup);
    scene.add(pinGroup);
    scene.add(craftGroup);

    const ro = new ResizeObserver(() => {
      if (!containerEl || !renderer || !camera) return;
      const rw = Math.max(1, containerEl.clientWidth);
      const rh = Math.max(1, containerEl.clientHeight);
      camera.aspect = rw / rh;
      camera.updateProjectionMatrix();
      renderer.setSize(rw, rh, false);
    });
    ro.observe(containerEl);

    const animate = (): void => {
      rafId = requestAnimationFrame(animate);
      if (!renderer || !scene || !camera || !controls || !containerEl) return;
      controls.update();

      // Adaptive craft marker scale so it stays crisp at every zoom distance
      if (craftGroup && craftGroup.visible) {
        const dist = camera.position.distanceTo(craftGroup.position);
        const scl = Math.max(0.055, Math.min(14, dist * 0.032));
        craftGroup.scale.setScalar(scl);
      }

      renderer.render(scene, camera);
      updateProjectedLabels(containerEl.clientWidth, containerEl.clientHeight);
    };
    rafId = requestAnimationFrame(animate);

    return () => {
      cancelAnimationFrame(rafId);
      ro.disconnect();
      controls?.dispose();
      disposeGroup(envGroup);
      disposeGroup(landmarkGroup);
      disposeGroup(trackGroup);
      disposeGroup(curtainGroup);
      disposeGroup(pinGroup);
      disposeGroup(craftGroup);
      landmarkEntries.clear();
      pinEntries = [];
      leaderPool = [];
      renderer?.dispose();
      renderer = null;
      scene = null;
      camera = null;
      controls = null;
    };
  });

  const SPEED_CHOICES = [1, 5, 20, 60] as const;

  function stepBy(deltaS: number): void {
    onSeek(Math.max(tStart, Math.min(tEnd, currentTime + deltaS)));
  }

  function handleScrubInput(e: Event): void {
    const val = Number((e.currentTarget as HTMLInputElement).value);
    if (Number.isFinite(val)) onSeek(val);
  }

  function eventPct(ev: FlightEvent): number {
    return Math.max(0, Math.min(100, ((ev.t - tStart) / durationS) * 100));
  }

  function toggleLandmark(id: string): void {
    visibleLandmarks = { ...visibleLandmarks, [id]: !visibleLandmarks[id] };
  }
</script>

<div class="flex flex-col w-full h-full min-h-0 bg-base-300 relative select-none">
  <!-- 3D Canvas Stage -->
  <div bind:this={containerEl} class="flex-1 relative min-h-0 overflow-hidden">
    <canvas bind:this={canvasEl} class="block w-full h-full outline-none"></canvas>

    <!-- Crisp Leader Lines + Projected Landmark & Event HTML Labels -->
    <svg
      bind:this={leaderSvgEl}
      class="pointer-events-none absolute inset-0 w-full h-full z-10 overflow-visible"
    ></svg>
    <div bind:this={landmarkOverlayEl} class="pointer-events-none absolute inset-0 overflow-hidden z-10"></div>
    <div bind:this={eventOverlayEl} class="pointer-events-none absolute inset-0 overflow-hidden z-10"></div>

    <!-- Top-Left Controls: Color Mode & Visual Overlays -->
    {#if flight}
      <div class="absolute top-2.5 left-2.5 z-20 flex flex-wrap items-center gap-1.5">
        <div class="join bg-base-200/90 backdrop-blur-sm p-0.5 rounded-md border border-base-content/15 shadow">
          {#each (['phase', 'speed', 'warp'] as const) as cm}
            <button
              type="button"
              class="btn btn-xs join-item font-mono capitalize px-2 {colorMode === cm
                ? 'btn-primary'
                : 'btn-ghost text-base-content/70'}"
              onclick={() => (colorMode = cm)}
            >
              {cm}
            </button>
          {/each}
        </div>

        <div class="join bg-base-200/90 backdrop-blur-sm p-0.5 rounded-md border border-base-content/15 shadow">
          <button
            type="button"
            class="btn btn-xs join-item gap-1 px-2 {showCurtain
              ? 'btn-secondary'
              : 'btn-ghost text-base-content/65'}"
            title="Toggle vertical Tacview altitude curtain"
            onclick={() => (showCurtain = !showCurtain)}
          >
            <Layers class="w-3 h-3" />
            <span class="hidden sm:inline">Curtain</span>
          </button>
          <button
            type="button"
            class="btn btn-xs join-item gap-1 px-2 {showPins
              ? 'btn-warning'
              : 'btn-ghost text-base-content/65'}"
            title="Toggle event pin labels"
            onclick={() => (showPins = !showPins)}
          >
            <Flag class="w-3 h-3" />
            <span class="hidden sm:inline">Pins</span>
          </button>
          {#if biomeEventCount > 0}
            <button
              type="button"
              class="btn btn-xs join-item gap-1 px-2 font-mono {showBiomeEvents
                ? 'btn-accent'
                : 'btn-ghost text-base-content/60'}"
              title="Show / hide biome transition debug pins ({biomeEventCount})"
              onclick={onToggleBiomeEvents}
            >
              <span>Biomes (debug)</span>
              <span class="text-[9px] opacity-75">{biomeEventCount}</span>
            </button>
          {/if}
          {#if flight.meta.kind === 'aircraft'}
            <button
              type="button"
              class="btn btn-xs join-item gap-1 px-2 {showGlideslope
                ? 'btn-success'
                : 'btn-ghost text-base-content/65'}"
              title="Toggle 3° runway approach glideslope reference"
              onclick={() => (showGlideslope = !showGlideslope)}
            >
              <Navigation class="w-3 h-3" />
              <span class="hidden sm:inline">3° Glide</span>
            </button>
          {/if}
        </div>

        <!-- Per-Landmark / Pad Toggles Popover -->
        {#if flightLandmarks.length > 0}
          <div class="relative">
            <button
              type="button"
              class="btn btn-xs gap-1 px-2 border border-base-content/15 shadow backdrop-blur-sm {showLandmarkMenu ||
              visibleLandmarkCount > 0
                ? 'bg-base-200/95 text-secondary hover:bg-base-100'
                : 'bg-base-200/90 text-base-content/65 hover:text-base-content'}"
              title="Toggle individual Kerbin runways & pads"
              onclick={() => (showLandmarkMenu = !showLandmarkMenu)}
            >
              <MapPin class="w-3 h-3" />
              <span class="hidden sm:inline">Landmarks</span>
              <span class="font-mono text-[10px] opacity-80">
                {visibleLandmarkCount}/{flightLandmarks.length}
              </span>
              <ChevronDown class="w-3 h-3 opacity-70" />
            </button>

            {#if showLandmarkMenu}
              <div
                class="absolute left-0 top-full mt-1.5 z-30 w-60 rounded-lg bg-base-100/95 border border-base-content/15 shadow-2xl backdrop-blur-md p-2 space-y-1"
              >
                <div class="flex items-center justify-between px-1 pb-1 border-b border-base-content/10 text-[10px] font-mono text-base-content/55">
                  <span>GROUND LANDMARKS</span>
                  <button
                    type="button"
                    class="hover:text-primary cursor-pointer"
                    onclick={() => (showLandmarkMenu = false)}
                  >
                    close
                  </button>
                </div>
                {#each flightLandmarks as lm (lm.id)}
                  <label
                    class="flex items-center justify-between gap-2 px-1.5 py-1 rounded hover:bg-base-200/80 cursor-pointer text-xs"
                  >
                    <div class="flex items-center gap-2 min-w-0">
                      <input
                        type="checkbox"
                        class="checkbox checkbox-xs checkbox-secondary"
                        checked={Boolean(visibleLandmarks[lm.id])}
                        onchange={() => toggleLandmark(lm.id)}
                      />
                      <span class="truncate text-base-content/85">{lm.name}</span>
                    </div>
                    <div class="flex items-center gap-1 shrink-0">
                      {#if lm.visited}
                        <span class="w-1.5 h-1.5 rounded-full bg-success" title="Visited / nearby"></span>
                      {/if}
                      <span
                        class="badge badge-xs font-mono uppercase {lm.type === 'runway'
                          ? 'badge-secondary badge-outline'
                          : 'badge-warning badge-outline'}"
                      >
                        {lm.type === 'runway' ? 'RWY' : 'PAD'}
                      </span>
                    </div>
                  </label>
                {/each}
              </div>
            {/if}
          </div>
        {/if}

        <div
          class="join bg-base-200/90 backdrop-blur-sm p-0.5 rounded-md border border-base-content/15 shadow"
          title="Vertical altitude exaggeration"
        >
          {#each ([1, 2, 5] as const) as vs}
            <button
              type="button"
              class="btn btn-xs join-item font-mono px-1.5 {vScale === vs
                ? 'btn-accent'
                : 'btn-ghost text-base-content/65'}"
              onclick={() => (vScale = vs)}
            >
              {vs}×Y
            </button>
          {/each}
        </div>
      </div>

      <!-- Top-Right Controls: Camera Mode & Legend -->
      <div class="absolute top-2.5 right-2.5 z-20 flex flex-col items-end gap-1.5">
        <div class="join bg-base-200/90 backdrop-blur-sm p-0.5 rounded-md border border-base-content/15 shadow">
          <button
            type="button"
            class="btn btn-xs join-item gap-1 px-2 {cameraMode === 'orbit'
              ? 'btn-primary'
              : 'btn-ghost text-base-content/70'}"
            onclick={() => (cameraMode = 'orbit')}
          >
            <Compass class="w-3 h-3" />
            <span>Orbit</span>
          </button>
          <button
            type="button"
            class="btn btn-xs join-item gap-1 px-2 {cameraMode === 'chase'
              ? 'btn-info'
              : 'btn-ghost text-base-content/70'}"
            onclick={() => {
              cameraMode = 'chase';
              snapChaseCamera();
            }}
          >
            <Video class="w-3 h-3" />
            <span>Chase</span>
          </button>
          <button
            type="button"
            class="btn btn-xs join-item btn-ghost text-base-content/75 hover:text-primary gap-1 px-2"
            title="Frame entire 3D flight track"
            onclick={fitTrackCamera}
          >
            <Maximize2 class="w-3 h-3" />
            <span>Fit</span>
          </button>
        </div>

        <!-- Compact Color Legend -->
        <div
          class="px-2 py-1 rounded-md bg-base-200/85 backdrop-blur-sm border border-base-content/12 text-[10px] font-mono shadow max-w-[260px]"
        >
          {#if colorMode === 'phase'}
            <div class="flex flex-wrap gap-x-2 gap-y-0.5 justify-end">
              {#each uniquePhases as ph (ph)}
                <span class="inline-flex items-center gap-1 text-base-content/80">
                  <span class="w-2 h-2 rounded-full" style="background:{phaseColor(ph)};"></span>
                  {ph}
                </span>
              {/each}
            </div>
          {:else if colorMode === 'speed'}
            <div class="flex items-center gap-1.5 text-base-content/75">
              <span>0</span>
              <div
                class="w-24 h-2 rounded-sm"
                style="background: linear-gradient(90deg, #3b82f6, #7dcfff, #9ece6a, #e0af68, #f7768e);"
              ></div>
              <span>{Math.round(maxSpd)} m/s</span>
            </div>
          {:else}
            <div class="flex items-center gap-2 text-base-content/80">
              {#each [1, 2, 3, 4] as w (w)}
                <span class="inline-flex items-center gap-1">
                  <span class="w-2 h-2 rounded-full" style="background:{warpColor(w)};"></span>
                  {w === 4 ? '4×+' : `${w}×`}
                </span>
              {/each}
            </div>
          {/if}
        </div>
      </div>
    {:else if !loading}
      <div class="absolute inset-0 flex items-center justify-center pointer-events-none">
        <div class="text-center space-y-2 max-w-sm px-6">
          <Activity class="w-10 h-10 text-primary/40 mx-auto" />
          <div class="text-sm font-semibold text-base-content/80">3D Flight Replay Ready</div>
          <p class="text-xs text-base-content/55 leading-relaxed">
            Select a recorded flight on the left to inspect its 3D Tacview flight path, runway
            glideslopes, attitude, and synchronized telemetry charts.
          </p>
        </div>
      </div>
    {/if}

    {#if loading}
      <div
        class="pointer-events-none absolute inset-0 z-30 flex items-center justify-center bg-base-300/40 backdrop-blur-[1px]"
      >
        <div
          class="flex items-center gap-2.5 px-4 py-2 rounded-lg bg-base-100/95 border border-base-content/15 text-xs font-mono shadow-xl"
        >
          <span class="loading loading-spinner loading-sm text-primary"></span>
          <span>Loading flight track...</span>
        </div>
      </div>
    {/if}
  </div>

  <!-- Live Telemetry HUD Strip -->
  {#if flight && liveSample}
    <div
      class="shrink-0 px-3 py-1.5 bg-base-200/95 border-t border-base-content/10 flex flex-wrap items-center gap-x-3.5 gap-y-1 text-[11px] font-mono"
    >
      <span class="font-bold text-primary">{formatMissionTime(liveSample.t)}</span>
      <span
        class="px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase"
        style="background:{phaseColor(liveSample.phase)}24; color:{phaseColor(liveSample.phase)}; border: 1px solid {phaseColor(liveSample.phase)}66;"
      >
        {liveSample.phase || 'flight'}
      </span>

      <span class="text-base-content/85">
        <span class="text-base-content/45">ALT</span> {formatAltCompact(liveSample.alt)}
      </span>
      <span class="text-base-content/85">
        <span class="text-base-content/45">AGL</span> {formatAltCompact(liveSample.agl)}
      </span>
      <span class="text-base-content/85">
        <span class="text-base-content/45">SPD</span> {liveSample.spd.toFixed(1)} m/s
        <span class="text-secondary/85">(M{liveSample.mach.toFixed(2)})</span>
      </span>
      <span class={liveSample.vs >= 0 ? 'text-success' : 'text-warning'}>
        <span class="text-base-content/45">VS</span> {liveSample.vs >= 0 ? '+' : ''}{liveSample.vs.toFixed(1)}
      </span>
      <span class="text-base-content/85">
        <span class="text-base-content/45">HDG</span> {liveSample.hdg.toFixed(0).padStart(3, '0')}°
      </span>
      <span class="text-base-content/85">
        <span class="text-base-content/45">P/R</span>
        <span class="text-accent">{liveSample.pitch >= 0 ? '+' : ''}{liveSample.pitch.toFixed(1)}°</span>
        /
        <span class="text-error/90">{liveSample.roll >= 0 ? '+' : ''}{liveSample.roll.toFixed(1)}°</span>
      </span>
      {#if flight.meta.kind === 'rocket'}
        <span class="text-success/90">
          <span class="text-base-content/45">AP/PE</span>
          {liveSample.ap_km.toFixed(1)}/{liveSample.pe_km.toFixed(1)} km
        </span>
        <span class="text-error/85">
          <span class="text-base-content/45">Q</span> {(liveSample.q_pa / 1000).toFixed(1)} kPa
        </span>
        <span class="text-base-content/80">
          <span class="text-base-content/45">STG</span> {liveSample.stage}
        </span>
      {:else}
        <span class="text-base-content/85">
          <span class="text-base-content/45">FUEL</span> {liveSample.fuel.toFixed(0)}
        </span>
        {#if liveSample.gear}
          <span class="badge badge-xs badge-success badge-outline font-mono">GEAR</span>
        {/if}
      {/if}
      <span
        class="px-1.5 py-0.5 rounded text-[10px]"
        style="background:{warpColor(liveSample.warp)}22; color:{warpColor(liveSample.warp)};"
      >
        {liveSample.warp}×
      </span>
      {#if liveSample.biome}
        <span class="text-base-content/60 truncate max-w-[140px]" title={liveSample.biome}>
          {liveSample.biome}
        </span>
      {/if}
    </div>

    <!-- Playback Controls & Scrubber -->
    <div
      class="shrink-0 px-3 py-1.5 bg-base-100 border-t border-base-content/10 flex items-center gap-2.5"
    >
      <div class="flex items-center gap-1 shrink-0">
        <button
          type="button"
          class="btn btn-xs btn-ghost btn-square text-base-content/75 hover:text-primary"
          title="Reset to start"
          onclick={() => onSeek(tStart)}
        >
          <RotateCcw class="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          class="btn btn-xs btn-ghost btn-square text-base-content/75 hover:text-primary"
          title="Step back 10s (Left Arrow)"
          onclick={() => stepBy(-10)}
        >
          <SkipBack class="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          class="btn btn-xs btn-primary gap-1 px-2.5"
          title="Play / Pause (Space)"
          onclick={onTogglePlay}
        >
          {#if playing}
            <Pause class="w-3.5 h-3.5" />
          {:else}
            <Play class="w-3.5 h-3.5" />
          {/if}
          <span class="hidden sm:inline">{playing ? 'Pause' : 'Play'}</span>
        </button>
        <button
          type="button"
          class="btn btn-xs btn-ghost btn-square text-base-content/75 hover:text-primary"
          title="Step forward 10s (Right Arrow)"
          onclick={() => stepBy(10)}
        >
          <SkipForward class="w-3.5 h-3.5" />
        </button>
      </div>

      <!-- Speed Selector -->
      <div class="join shrink-0">
        {#each SPEED_CHOICES as spd (spd)}
          <button
            type="button"
            class="btn btn-xs join-item font-mono px-1.5 {playbackSpeed === spd
              ? 'btn-secondary'
              : 'btn-ghost text-base-content/65'}"
            onclick={() => onSpeedChange(spd)}
          >
            {spd}×
          </button>
        {/each}
      </div>

      <!-- Timeline Scrubber with Event Ticks -->
      <div class="flex-1 relative flex items-center min-w-[120px] py-1">
        <!-- Event ticks behind range track -->
        <div class="pointer-events-none absolute inset-x-1.5 top-0 bottom-0">
          {#each visibleEvents as ev, idx (`tick-${ev.t}-${idx}`)}
            <div
              class="absolute top-0.5 bottom-0.5 w-[2px] rounded-full opacity-75"
              style="left:{eventPct(ev).toFixed(2)}%; background:{ev.category === 'biome' ? '#73daca' : phaseColor(ev.phase)};"
              title={ev.label}
            ></div>
          {/each}
        </div>
        <input
          type="range"
          min={tStart}
          max={tEnd}
          step={0.1}
          value={currentTime}
          oninput={handleScrubInput}
          class="range range-xs range-primary w-full relative z-10"
          aria-label="Flight timeline scrubber"
        />
      </div>

      <div class="text-[11px] font-mono text-base-content/60 shrink-0 hidden md:block">
        {formatMissionTime(currentTime, false)} / {formatMissionTime(tEnd, false)}
      </div>
    </div>
  {/if}
</div>
