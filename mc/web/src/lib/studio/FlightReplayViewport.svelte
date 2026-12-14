<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import * as THREE from 'three';
  import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
  import {
    Activity,
    ChevronDown,
    Loader2,
    Maximize2,
    PanelLeftOpen,
  } from 'lucide-svelte';
  import {
    filterEventsForLabels,
    formatAltCompact,
    formatMissionTime,
    interpolateSample,
    phaseColor,
    sampleColorRgb,
    warpColor,
  } from './flight';
  import type {
    FlightBounds,
    FlightCameraMode,
    FlightColorMode,
    FlightDocument,
    FlightEvent,
    FlightLabelMode,
    FlightPhase,
    FlightRevealMode,
    FlightSample,
    RunwayLandmark,
  } from './types';

  interface Props {
    flight: FlightDocument | null;
    activePhase?: FlightPhase | null;
    currentTime: number;
    showBiomeEvents: boolean;
    labelMode?: FlightLabelMode;
    revealMode?: FlightRevealMode;
    sidebarCollapsed: boolean;
    loading?: boolean;
    resetCamTrigger?: number;
    onSeek: (t: number) => void;
    onToggleBiomeEvents: () => void;
    onExpandSidebar: () => void;
  }

  let {
    flight,
    activePhase = null,
    currentTime,
    showBiomeEvents,
    labelMode = 'milestones',
    revealMode = 'progressive',
    sidebarCollapsed,
    loading = false,
    resetCamTrigger = 0,
    onSeek,
    onToggleBiomeEvents,
    onExpandSidebar,
  }: Props = $props();

  // 1 Three.js world unit = 1 km (1000 m) for depth precision across 100 m .. 1,000 km
  const M_TO_KM = 0.001;
  const CLUSTER_WINDOW_S = 25;
  const CLUSTER_DIST_M = 250;
  const CLUSTER_MAX_SPAN_S = 90;

  let colorMode = $state<FlightColorMode>('phase');
  let cameraMode = $state<FlightCameraMode>('free');
  let showCurtain = $state(true);
  let showPins = $state(true);
  let showGlideslope = $state(true);
  let showLandmarksMaster = $state(true);
  let vScale = $state<1 | 2 | 5>(1);
  let labelSpread = $state(1.0);
  let visibleLandmarks = $state<Record<string, boolean>>({});
  let overlaysOpen = $state(false);
  let hoveredCalloutId = $state<string | null>(null);

  let containerEl: HTMLDivElement | undefined;
  let canvasEl: HTMLCanvasElement | undefined;
  let leaderSvgEl: SVGSVGElement | undefined;
  let overlaysWrapEl = $state<HTMLDivElement | undefined>();

  const samples = $derived(flight?.samples ?? []);
  const scopedSamples = $derived.by((): FlightSample[] => {
    if (samples.length === 0) return [];
    if (!activePhase) return samples;
    const i0 = Math.max(0, activePhase.sample_start);
    const i1 = Math.min(samples.length - 1, activePhase.sample_end);
    if (i1 - i0 + 1 >= 2) {
      return samples.slice(i0, i1 + 1);
    }
    return samples;
  });

  const scopedBounds = $derived.by((): FlightBounds => {
    if (scopedSamples.length > 0) {
      let minX = Infinity;
      let minY = Infinity;
      let minZ = Infinity;
      let maxX = -Infinity;
      let maxY = -Infinity;
      let maxZ = -Infinity;
      for (let i = 0; i < scopedSamples.length; i++) {
        const s = scopedSamples[i];
        if (s.x < minX) minX = s.x;
        if (s.x > maxX) maxX = s.x;
        if (s.y < minY) minY = s.y;
        if (s.y > maxY) maxY = s.y;
        if (s.z < minZ) minZ = s.z;
        if (s.z > maxZ) maxZ = s.z;
      }
      const sx = maxX - minX;
      const sy = maxY - minY;
      const sz = maxZ - minZ;
      return {
        min: [minX, minY, minZ],
        max: [maxX, maxY, maxZ],
        center: [(minX + maxX) * 0.5, (minY + maxY) * 0.5, (minZ + maxZ) * 0.5],
        span_m: Math.max(sx, sy, sz, 100),
        horiz_span_m: Math.max(Math.hypot(sx, sz), 100),
      };
    }
    return (
      flight?.bounds ?? {
        min: [0, 0, 0],
        max: [100, 100, 100],
        center: [50, 50, 50],
        span_m: 100,
        horiz_span_m: 100,
      }
    );
  });

  const allEvents = $derived(flight?.events ?? []);
  const biomeEventCount = $derived(allEvents.filter((ev) => ev.category === 'biome').length);
  const flightLandmarks = $derived(flight?.landmarks ?? []);
  const hasRunwayLandmark = $derived(flightLandmarks.some((lm) => lm.type === 'runway'));
  const maxSpd = $derived(Math.max(10, flight?.summary.max_spd_ms ?? 100));

  const liveSample = $derived.by((): FlightSample | null => {
    if (samples.length === 0) return null;
    return interpolateSample(samples, currentTime);
  });

  // Reactive mount flag so Svelte 5 $effect always runs after onMount initializes Three.js
  let sceneReady = $state(false);

  // Three.js runtime state (imperative)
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
  let landmarkEntries = new Map<string, LandmarkRenderEntry>();

  let trackLineGeom: THREE.BufferGeometry | null = null;
  let groundGeom: THREE.BufferGeometry | null = null;
  let ribbonGeom: THREE.BufferGeometry | null = null;
  let curtainGeom: THREE.BufferGeometry | null = null;
  let curtainRibsGeom: THREE.BufferGeometry | null = null;
  let curtainRibStep = 1;
  let tipLine: THREE.Line | null = null;
  let renderedSamples: FlightSample[] = [];

  let prevCraftPos: THREE.Vector3 | null = null;
  let lastBuiltFlightId: string | null = null;
  let lastBuiltScopeKey: string | null = null;

  interface FlightEventCluster {
    id: string;
    events: FlightEvent[];
    headline: FlightEvent;
    isBiomeOnly: boolean;
  }

  interface ClusterEventRow {
    key: string;
    t: number;
    timeLabel: string;
    label: string;
    detail: string;
    color: string;
    isBiome: boolean;
    isHeadline: boolean;
  }

  interface ReplayCalloutItem {
    id: string;
    order: number;
    kind: 'landmark' | 'event';
    title: string;
    badge: string;
    color: string;
    worldPos: THREE.Vector3;
    landmarkId?: string;
    category?: string;
    subtitle: string;
    detailRows: Array<{ label: string; value: string }>;
    eventTime?: number;
    eventTimeLabel?: string;
    clusterEvents?: ClusterEventRow[];
  }

  interface CalloutDomEntry {
    wrap: HTMLElement;
    pill: HTMLElement | null;
    w: number;
    h: number;
    alignX: 'left' | 'right';
    alignY: 'top' | 'bottom';
  }

  interface LeaderPoolItem {
    line: SVGPolylineElement;
    tick: SVGLineElement;
    ring: SVGCircleElement;
    dot: SVGCircleElement;
  }

  const calloutDomMap = new Map<string, CalloutDomEntry>();
  let leaderPool: LeaderPoolItem[] = [];
  const projVec = new THREE.Vector3();
  const trackCenterVec = new THREE.Vector3();

  function registerCallout(node: HTMLElement, id: string): { destroy: () => void } {
    const pill = node.querySelector<HTMLElement>('[data-callout-pill]');
    calloutDomMap.set(id, {
      wrap: node,
      pill,
      w: pill?.offsetWidth || 96,
      h: pill?.offsetHeight || 22,
      alignX: 'left',
      alignY: 'top',
    });
    return {
      destroy() {
        calloutDomMap.delete(id);
      },
    };
  }

  function finalizeEventCluster(events: FlightEvent[], clusterIdx: number): FlightEventCluster {
    const headline =
      events.find((ev) => ev.category === 'behavior') ??
      events.find((ev) => ev.category !== 'biome') ??
      events[0];
    const isBiomeOnly = headline.category === 'biome';
    return {
      id: `evc:${clusterIdx}:${headline.t.toFixed(2)}:${events.length}`,
      events,
      headline,
      isBiomeOnly,
    };
  }

  const eventClusters = $derived.by((): FlightEventCluster[] => {
    const doc = flight;
    if (!doc || doc.events.length === 0 || labelMode === 'off') return [];
    const tMin = activePhase ? activePhase.t_start - 2.0 : -Infinity;
    const tMax = activePhase ? activePhase.t_end + 2.5 : Infinity;
    const inPhase = doc.events.filter((ev) => ev.t >= tMin && ev.t <= tMax);
    const visible = filterEventsForLabels(inPhase, labelMode, showBiomeEvents);
    if (visible.length === 0) return [];

    const sorted = [...visible].sort((a, b) => a.t - b.t);
    const clusters: FlightEventCluster[] = [];
    let current: FlightEvent[] = [];

    for (const ev of sorted) {
      if (current.length === 0) {
        current = [ev];
        continue;
      }
      const first = current[0];
      const prev = current[current.length - 1];
      const dtPrev = ev.t - prev.t;
      const totalSpan = ev.t - first.t;
      const distM = Math.hypot(ev.x - prev.x, ev.y - prev.y, ev.z - prev.z);

      if (
        totalSpan <= CLUSTER_MAX_SPAN_S &&
        (dtPrev <= CLUSTER_WINDOW_S || distM <= CLUSTER_DIST_M)
      ) {
        current.push(ev);
      } else {
        clusters.push(finalizeEventCluster(current, clusters.length));
        current = [ev];
      }
    }
    if (current.length > 0) {
      clusters.push(finalizeEventCluster(current, clusters.length));
    }

    return clusters;
  });

  const calloutItems = $derived.by((): ReplayCalloutItem[] => {
    const doc = flight;
    if (!doc) return [];
    const vs = vScale;
    const clusters = eventClusters;
    const items: ReplayCalloutItem[] = [];
    let order = 0;

    for (const lm of doc.landmarks) {
      if (lm.type === 'runway') {
        const s = toSceneVec(lm.start[0], lm.start[1], lm.start[2], vs);
        const e = toSceneVec(lm.end[0], lm.end[1], lm.end[2], vs);
        const mid = s.clone().add(e).multiplyScalar(0.5);
        const distKm = Math.hypot(lm.pos[0], lm.pos[2]) * M_TO_KM;
        const badge = lm.approaching ? 'APPROACH' : lm.visited ? 'VISITED' : 'RUNWAY';
        items.push({
          id: `lm:${lm.id}`,
          order: order++,
          kind: 'landmark',
          title: lm.name,
          badge,
          color: '#d4d4d8',
          worldPos: new THREE.Vector3(mid.x, mid.y + 0.05, mid.z),
          landmarkId: lm.id,
          subtitle: `RWY ${lm.ends[0]}/${lm.ends[1]} · HDG ${Math.round(lm.heading_deg).toString().padStart(3, '0')}° · ${lm.glideslope_deg.toFixed(1)}° glideslope`,
          detailRows: [
            {
              label: 'Dimensions',
              value: `${Math.round(lm.length_m).toLocaleString()} × ${Math.round(lm.width_m)} m`,
            },
            { label: 'Elevation', value: formatAltCompact(lm.pos[1]) },
            { label: 'Range', value: `${distKm.toFixed(1)} km` },
            { label: 'Ends', value: `${lm.ends[0]} / ${lm.ends[1]}` },
          ],
        });
      } else if (lm.type === 'pad') {
        const p = toSceneVec(lm.pos[0], lm.pos[1], lm.pos[2], vs);
        const distKm = Math.hypot(lm.pos[0], lm.pos[2]) * M_TO_KM;
        items.push({
          id: `lm:${lm.id}`,
          order: order++,
          kind: 'landmark',
          title: lm.name,
          badge: lm.visited ? 'PAD · VISITED' : 'LAUNCHPAD',
          color: '#f59e0b',
          worldPos: new THREE.Vector3(p.x, p.y + 0.06, p.z),
          landmarkId: lm.id,
          subtitle: 'Surface launch & recovery reference pad.',
          detailRows: [
            { label: 'Elevation', value: formatAltCompact(lm.pos[1]) },
            { label: 'Pad Radius', value: `${Math.round(lm.radius_m)} m` },
            { label: 'Range', value: `${distKm.toFixed(1)} km` },
            { label: 'Status', value: lm.visited ? 'Visited' : 'Reference' },
          ],
        });
      }
    }

    for (const cluster of clusters) {
      const ev = cluster.headline;
      const isBiome = cluster.isBiomeOnly;
      const colHex = isBiome ? '#a1a1aa' : phaseColor(ev.phase);
      const tLabel = formatMissionTime(ev.t, false);

      if (cluster.events.length === 1) {
        items.push({
          id: cluster.id,
          order: order++,
          kind: 'event',
          title: ev.label,
          badge: isBiome ? 'BIOME' : (ev.phase || 'EVENT').toUpperCase(),
          color: colHex,
          worldPos: toSceneVec(ev.x, ev.y, ev.z, vs),
          category: ev.category,
          subtitle: isBiome
            ? 'Biome boundary crossing along trajectory. Click to seek.'
            : 'Flight telemetry event marker. Click to jump timeline.',
          detailRows: [
            { label: 'Timestamp', value: tLabel },
            { label: 'Altitude', value: formatAltCompact(ev.alt) },
            { label: 'Ground Dist', value: `${ev.dist_km.toFixed(1)} km` },
            { label: 'Phase', value: ev.phase || '—' },
          ],
          eventTime: ev.t,
          eventTimeLabel: tLabel,
        });
      } else {
        const firstEv = cluster.events[0];
        const lastEv = cluster.events[cluster.events.length - 1];
        const firstT = formatMissionTime(firstEv.t, false);
        const lastT = formatMissionTime(lastEv.t, false);
        const spanS = Math.max(0, Math.round(lastEv.t - firstEv.t));
        const spanSubtitle =
          firstT === lastT
            ? `${firstT} · Click an event to seek`
            : `${firstT} – ${lastT} (${spanS}s) · Click an event to seek`;

        const clusterEvents: ClusterEventRow[] = cluster.events.map((sub, subIdx) => {
          const subIsBiome = sub.category === 'biome';
          const altStr = formatAltCompact(sub.alt);
          const detail = subIsBiome
            ? sub.label.toLowerCase().includes('biome')
              ? altStr
              : 'BIOME'
            : altStr;
          return {
            key: `${cluster.id}:${subIdx}:${sub.t.toFixed(2)}`,
            t: sub.t,
            timeLabel: formatMissionTime(sub.t, false),
            label: sub.label,
            detail,
            color: subIsBiome ? '#a1a1aa' : phaseColor(sub.phase),
            isBiome: subIsBiome,
            isHeadline: sub === ev,
          };
        });

        items.push({
          id: cluster.id,
          order: order++,
          kind: 'event',
          title: ev.label,
          badge: `${cluster.events.length} EVENTS`,
          color: colHex,
          worldPos: toSceneVec(ev.x, ev.y, ev.z, vs),
          category: ev.category,
          subtitle: spanSubtitle,
          detailRows: [],
          eventTime: ev.t,
          eventTimeLabel: tLabel,
          clusterEvents,
        });
      }
    }

    return items;
  });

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
      color: 0xf4f4f5,
      roughness: 0.35,
      metalness: 0.3,
      emissive: 0x27272a,
      emissiveIntensity: 0.45,
    });
    const wingMat = new THREE.MeshStandardMaterial({
      color: 0xd4d4d8,
      roughness: 0.4,
      metalness: 0.25,
      emissive: 0x18181b,
      emissiveIntensity: 0.35,
    });
    const accentMat = new THREE.MeshStandardMaterial({
      color: 0xa1a1aa,
      roughness: 0.3,
      metalness: 0.3,
      emissive: 0x27272a,
      emissiveIntensity: 0.5,
    });

    if (kind === 'aircraft') {
      const fuse = new THREE.Mesh(new THREE.ConeGeometry(0.16, 1.3, 10), bodyMat);
      fuse.rotation.x = -Math.PI / 2;
      fuse.position.z = -0.15;
      root.add(fuse);

      const aft = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.11, 0.75, 10), bodyMat);
      aft.rotation.x = Math.PI / 2;
      aft.position.z = 0.65;
      root.add(aft);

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

      const hstab = new THREE.Mesh(new THREE.BoxGeometry(0.82, 0.035, 0.24), accentMat);
      hstab.position.set(0, 0.02, 0.86);
      root.add(hstab);

      const vfin = new THREE.Mesh(new THREE.BoxGeometry(0.04, 0.42, 0.34), accentMat);
      vfin.position.set(0, 0.22, 0.82);
      root.add(vfin);

      const glow = new THREE.Mesh(
        new THREE.SphereGeometry(0.11, 8, 8),
        new THREE.MeshBasicMaterial({ color: 0xf59e0b }),
      );
      glow.position.set(0, 0, 1.04);
      root.add(glow);
    } else {
      const nose = new THREE.Mesh(new THREE.ConeGeometry(0.22, 0.75, 12), accentMat);
      nose.rotation.x = -Math.PI / 2;
      nose.position.z = -0.85;
      root.add(nose);

      const core = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.24, 1.5, 12), bodyMat);
      core.rotation.x = Math.PI / 2;
      core.position.z = 0.25;
      root.add(core);

      for (let i = 0; i < 4; i++) {
        const fin = new THREE.Mesh(new THREE.BoxGeometry(0.04, 0.44, 0.42), wingMat);
        const ang = (i * Math.PI) / 2;
        fin.position.set(Math.sin(ang) * 0.28, Math.cos(ang) * 0.28, 0.82);
        fin.rotation.z = -ang;
        root.add(fin);
      }

      const plumeGeom = new THREE.ConeGeometry(0.18, 1.1, 10);
      plumeGeom.translate(0, -0.55, 0);
      plumeGeom.rotateX(-Math.PI / 2);
      const plumeMat = new THREE.MeshBasicMaterial({
        color: 0xf59e0b,
        transparent: true,
        opacity: 0.85,
      });
      rocketPlumeMesh = new THREE.Mesh(plumeGeom, plumeMat);
      rocketPlumeMesh.position.z = 1.02;
      root.add(rocketPlumeMesh);
    }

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
          0.94, 0.27, 0.27, 0.94, 0.27, 0.27,
          0.13, 0.77, 0.37, 0.13, 0.77, 0.37,
          0.98, 0.98, 0.98, 0.98, 0.98, 0.98,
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

  function rebuildGridAndCompass(bounds: FlightBounds): void {
    if (!envGroup) return;
    disposeGroup(envGroup);

    const b = bounds;
    const spanKm = Math.max(12, b.horiz_span_m * M_TO_KM * 1.8 + 14);
    const stepKm =
      spanKm > 600 ? 50 : spanKm > 300 ? 25 : spanKm > 140 ? 10 : spanKm > 55 ? 5 : spanKm > 20 ? 2 : 1;
    const gridSize = Math.ceil(spanKm / stepKm) * stepKm;
    const divisions = Math.max(8, Math.round(gridSize / stepKm));

    const cx = Math.round((b.center[0] * M_TO_KM) / stepKm) * stepKm;
    const cz = Math.round((b.center[2] * M_TO_KM) / stepKm) * stepKm;

    const planeGeom = new THREE.PlaneGeometry(gridSize * 1.25, gridSize * 1.25);
    planeGeom.rotateX(-Math.PI / 2);
    const planeMat = new THREE.MeshBasicMaterial({
      color: 0x0c0c0f,
      transparent: true,
      opacity: 0.78,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const seaPlane = new THREE.Mesh(planeGeom, planeMat);
    seaPlane.position.set(cx, -0.005, cz);
    envGroup.add(seaPlane);

    const grid = new THREE.GridHelper(gridSize, divisions, 0x3f3f46, 0x1c1c20);
    grid.position.set(cx, 0.0, cz);
    const mats = Array.isArray(grid.material) ? grid.material : [grid.material];
    mats.forEach((m) => {
      m.transparent = true;
      m.opacity = 0.7;
    });
    envGroup.add(grid);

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
        new THREE.LineBasicMaterial({ color: 0xa1a1aa, transparent: true, opacity: 0.4 }),
      ),
    );
  }

  function rebuildLandmarks(doc: FlightDocument): void {
    if (!landmarkGroup) return;
    disposeGroup(landmarkGroup);
    landmarkEntries.clear();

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

        const deck = new THREE.Mesh(
          new THREE.BoxGeometry(widthKm, 0.012, lenKm),
          new THREE.MeshStandardMaterial({
            color: 0x27272a,
            roughness: 0.85,
            metalness: 0.1,
            emissive: 0x111114,
          }),
        );
        rwyGrp.add(deck);

        const borderEdges = new THREE.EdgesGeometry(new THREE.BoxGeometry(widthKm, 0.014, lenKm));
        rwyGrp.add(
          new THREE.LineSegments(
            borderEdges,
            new THREE.LineBasicMaterial({ color: 0xe4e4e7, transparent: true, opacity: 0.8 }),
          ),
        );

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
            new THREE.LineBasicMaterial({ color: 0xfafafa, transparent: true, opacity: 0.9 }),
          ),
        );

        lmRoot.add(rwyGrp);

        if (doc.meta.kind === 'aircraft') {
          gsChild = new THREE.Group();
          addRunwayGlideslopes(lm, s, e, gsChild);
          gsChild.visible = showGlideslope;
          lmRoot.add(gsChild);
        }
      } else if (lm.type === 'pad') {
        const p = toSceneVec(lm.pos[0], lm.pos[1], lm.pos[2]);
        const rKm = Math.max(lm.radius_m * M_TO_KM, 0.07);
        const padMesh = new THREE.Mesh(
          new THREE.CylinderGeometry(rKm, rKm * 1.15, 0.025, 8),
          new THREE.MeshStandardMaterial({
            color: 0x3f3f46,
            roughness: 0.7,
            metalness: 0.2,
          }),
        );
        padMesh.position.set(p.x, p.y + 0.012, p.z);
        lmRoot.add(padMesh);

        const ring = new THREE.Mesh(
          new THREE.RingGeometry(rKm * 0.85, rKm * 1.05, 16),
          new THREE.MeshBasicMaterial({
            color: 0xf59e0b,
            side: THREE.DoubleSide,
            transparent: true,
            opacity: 0.8,
          }),
        );
        ring.rotation.x = -Math.PI / 2;
        ring.position.set(p.x, p.y + 0.028, p.z);
        lmRoot.add(ring);
      }

      const isVis =
        showLandmarksMaster &&
        (visibleLandmarks[lm.id] !== undefined ? Boolean(visibleLandmarks[lm.id]) : lm.default_visible);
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

    const ends: Array<{ anchor: THREE.Vector3; outDir: THREE.Vector3 }> = [
      { anchor: startPt, outDir: axis.clone().negate() },
      { anchor: endPt, outDir: axis.clone() },
    ];

    for (const { anchor, outDir } of ends) {
      const tip = anchor
        .clone()
        .addScaledVector(outDir, reachKm)
        .add(new THREE.Vector3(0, reachKm * slope, 0));

      const centerGeom = new THREE.BufferGeometry().setFromPoints([anchor, tip]);
      targetGroup.add(
        new THREE.Line(
          centerGeom,
          new THREE.LineBasicMaterial({
            color: 0x22c55e,
            transparent: true,
            opacity: 0.6,
          }),
        ),
      );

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
            color: 0x22c55e,
            transparent: true,
            opacity: 0.22,
          }),
        ),
      );
    }
  }

  function rebuildTrackAndCurtain(doc: FlightDocument, phaseSamples: FlightSample[], bounds: FlightBounds): void {
    if (!trackGroup || !curtainGroup) return;
    disposeGroup(trackGroup);
    disposeGroup(curtainGroup);
    trackLineGeom = null;
    groundGeom = null;
    ribbonGeom = null;
    curtainGeom = null;
    curtainRibsGeom = null;
    tipLine = null;

    const pts = decimateSamples(phaseSamples);
    renderedSamples = pts;
    const n = pts.length;
    if (n < 2) return;

    const linePos = new Float32Array(n * 3);
    const lineCol = new Float32Array(n * 3);
    const groundPos = new Float32Array(n * 3);

    const ribbonHalfW = Math.max(0.018, Math.min(0.65, bounds.span_m * M_TO_KM * 0.0022));
    const ribPos = new Float32Array(n * 2 * 3);
    const ribCol = new Float32Array(n * 2 * 3);
    const ribIdx: number[] = [];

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

      curtPos[vi] = x;
      curtPos[vi + 1] = y;
      curtPos[vi + 2] = z;
      curtPos[vi + 3] = x;
      curtPos[vi + 4] = gy;
      curtPos[vi + 5] = z;

      curtCol[vi] = r;
      curtCol[vi + 1] = g;
      curtCol[vi + 2] = b;
      curtCol[vi + 3] = r * 0.3;
      curtCol[vi + 4] = g * 0.3;
      curtCol[vi + 5] = b * 0.3;

      if (i < n - 1) {
        const a = i * 2;
        const bIdx = a + 1;
        const c = a + 2;
        const d = a + 3;
        ribIdx.push(a, bIdx, c, bIdx, d, c);
        curtIdx.push(a, bIdx, c, bIdx, d, c);
      }
    }

    trackLineGeom = new THREE.BufferGeometry();
    trackLineGeom.setAttribute('position', new THREE.BufferAttribute(linePos, 3));
    trackLineGeom.setAttribute('color', new THREE.BufferAttribute(lineCol, 3));
    trackGroup.add(
      new THREE.Line(trackLineGeom, new THREE.LineBasicMaterial({ vertexColors: true })),
    );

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
          opacity: 0.72,
        }),
      ),
    );

    groundGeom = new THREE.BufferGeometry();
    groundGeom.setAttribute('position', new THREE.BufferAttribute(groundPos, 3));
    trackGroup.add(
      new THREE.Line(
        groundGeom,
        new THREE.LineBasicMaterial({
          color: 0x52525b,
          transparent: true,
          opacity: 0.55,
        }),
      ),
    );

    const tipGeom = new THREE.BufferGeometry();
    tipGeom.setAttribute('position', new THREE.Float32BufferAttribute(new Float32Array(6), 3));
    tipLine = new THREE.Line(
      tipGeom,
      new THREE.LineBasicMaterial({ color: 0xfafafa, transparent: true, opacity: 0.9 }),
    );
    tipLine.visible = false;
    trackGroup.add(tipLine);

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
          opacity: 0.16,
          depthWrite: false,
        }),
      ),
    );

    const ribStep = Math.max(1, Math.floor(n / 90));
    curtainRibStep = ribStep;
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
      ribDropCol.push(r, g, b, r * 0.25, g * 0.25, b * 0.25);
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
          opacity: 0.38,
          depthWrite: false,
        }),
      ),
    );
  }

  function rebuildEventPins(
    bounds: FlightBounds,
    clusters: FlightEventCluster[],
    vs = vScale,
  ): void {
    if (!pinGroup) return;
    disposeGroup(pinGroup);
    if (clusters.length === 0) return;

    const pinRadius = Math.max(0.055, Math.min(0.9, bounds.span_m * M_TO_KM * 0.005));
    const behaviorGeom = new THREE.OctahedronGeometry(pinRadius, 0);
    const biomeGeom = new THREE.OctahedronGeometry(pinRadius * 0.62, 0);
    for (const cluster of clusters) {
      const ev = cluster.headline;
      const ep = toSceneVec(ev.x, ev.y, ev.z, vs);
      const isBiome = cluster.isBiomeOnly;
      const colHex = isBiome ? '#a1a1aa' : phaseColor(ev.phase);
      const evGrp = new THREE.Group();
      evGrp.userData.eventTime = cluster.events[0]?.t ?? ev.t;
      const pinMesh = new THREE.Mesh(
        (isBiome ? biomeGeom : behaviorGeom).clone(),
        new THREE.MeshBasicMaterial({
          color: colHex,
          transparent: isBiome,
          opacity: isBiome ? 0.68 : 1.0,
        }),
      );
      pinMesh.position.copy(ep);
      evGrp.add(pinMesh);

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
            opacity: isBiome ? 0.2 : 0.38,
          }),
        ),
      );

      pinGroup.add(evGrp);
    }
    behaviorGeom.dispose();
    biomeGeom.dispose();
    pinGroup.visible = showPins && labelMode !== 'off';
    updateProgressiveReveal(currentTime);
  }

  function updateProgressiveReveal(t: number): void {
    const n = renderedSamples.length;
    if (revealMode === 'full') {
      trackLineGeom?.setDrawRange(0, Infinity);
      groundGeom?.setDrawRange(0, Infinity);
      ribbonGeom?.setDrawRange(0, Infinity);
      curtainGeom?.setDrawRange(0, Infinity);
      curtainRibsGeom?.setDrawRange(0, Infinity);
      if (tipLine) tipLine.visible = false;
      if (pinGroup) {
        for (const child of pinGroup.children) child.visible = true;
      }
      return;
    }

    if (n >= 2) {
      let idx = -1;
      if (t >= renderedSamples[0].t - 0.05) {
        let lo = 0;
        let hi = n - 1;
        while (lo <= hi) {
          const mid = (lo + hi) >> 1;
          if (renderedSamples[mid].t <= t + 0.05) {
            idx = mid;
            lo = mid + 1;
          } else {
            hi = mid - 1;
          }
        }
      }
      const visCount = Math.max(0, Math.min(n, idx + 1));
      trackLineGeom?.setDrawRange(0, visCount);
      groundGeom?.setDrawRange(0, visCount);
      ribbonGeom?.setDrawRange(0, Math.max(0, visCount - 1) * 6);
      curtainGeom?.setDrawRange(0, Math.max(0, visCount - 1) * 6);
      if (curtainRibsGeom) {
        const ribCount = visCount > 0 ? Math.floor((visCount - 1) / Math.max(1, curtainRibStep)) + 1 : 0;
        curtainRibsGeom.setDrawRange(0, ribCount * 2);
      }

      if (tipLine) {
        const cur = liveSample;
        if (idx >= 0 && cur && cur.t > renderedSamples[idx].t + 0.01) {
          const prev = renderedSamples[idx];
          const posAttr = tipLine.geometry.getAttribute('position') as THREE.BufferAttribute;
          posAttr.setXYZ(0, prev.x * M_TO_KM, prev.y * M_TO_KM * vScale, prev.z * M_TO_KM);
          posAttr.setXYZ(1, cur.x * M_TO_KM, cur.y * M_TO_KM * vScale, cur.z * M_TO_KM);
          posAttr.needsUpdate = true;
          tipLine.visible = true;
        } else {
          tipLine.visible = false;
        }
      }
    }

    if (pinGroup) {
      for (const child of pinGroup.children) {
        const evT = typeof child.userData.eventTime === 'number' ? child.userData.eventTime : -Infinity;
        child.visible = evT <= t + 0.5;
      }
    }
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
        cc[vi + 3] = r * 0.3;
        cc[vi + 4] = g * 0.3;
        cc[vi + 5] = b * 0.3;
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
        dc[idx + 3] = r * 0.25;
        dc[idx + 4] = g * 0.25;
        dc[idx + 5] = b * 0.25;
        idx += 6;
      }
      dropColAttr.needsUpdate = true;
    }
  }

  function fitTrackCamera(): void {
    if (!camera || !controls || !flight) return;
    const b = scopedBounds;
    const minV = toSceneVec(b.min[0], b.min[1], b.min[2]);
    const maxV = toSceneVec(b.max[0], b.max[1], b.max[2]);
    const center = minV.clone().add(maxV).multiplyScalar(0.5);
    const size = maxV.clone().sub(minV);
    const radius = Math.max(1.2, size.length() * 0.55);

    camera.near = Math.max(0.02, Math.min(0.5, radius * 0.0005));
    camera.far = Math.max(8000, radius * 16);
    camera.updateProjectionMatrix();
    controls.maxDistance = Math.max(4000, radius * 8);
    if (scene) {
      const fogDensity = Math.min(0.00035, 0.16 / Math.max(40, radius * 2.5));
      scene.fog = new THREE.FogExp2(0x09090b, fogDensity);
    }

    cameraMode = 'free';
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
    const dist = Math.max(1.2, Math.min(28, scopedBounds.span_m * M_TO_KM * 0.08));
    const backX = -Math.sin(hdgRad) * dist;
    const backZ = Math.cos(hdgRad) * dist;
    controls.target.copy(pos);
    camera.position.set(pos.x + backX, pos.y + dist * 0.42, pos.z + backZ);
    controls.update();
    prevCraftPos = pos.clone();
  }

  function snapRunwayCamera(): void {
    if (!camera || !controls || !flight) return;
    const rwy =
      (flight.landmarks.find((lm) => lm.type === 'runway' && lm.approaching) as
        | RunwayLandmark
        | undefined) ??
      (flight.landmarks.find((lm) => lm.type === 'runway' && lm.visited) as
        | RunwayLandmark
        | undefined) ??
      (flight.landmarks.find((lm) => lm.type === 'runway') as RunwayLandmark | undefined);

    if (!rwy) {
      fitTrackCamera();
      return;
    }

    const s = toSceneVec(rwy.start[0], rwy.start[1], rwy.start[2]);
    const e = toSceneVec(rwy.end[0], rwy.end[1], rwy.end[2]);
    const axis = e.clone().sub(s);
    axis.y = 0;
    if (axis.lengthSq() < 1e-6) axis.set(1, 0, 0);
    else axis.normalize();
    const right = new THREE.Vector3(-axis.z, 0, axis.x);

    // Position slightly past threshold looking along the runway and out the approach corridor
    const camPos = e
      .clone()
      .addScaledVector(axis, 2.8)
      .addScaledVector(right, 1.8)
      .add(new THREE.Vector3(0, 1.35 * vScale, 0));
    const lookTarget = s
      .clone()
      .addScaledVector(axis, -3.5)
      .add(new THREE.Vector3(0, 0.35 * vScale, 0));

    camera.position.copy(camPos);
    controls.target.copy(lookTarget);
    controls.update();
  }

  function setCameraMode(mode: FlightCameraMode): void {
    cameraMode = mode;
    if (mode === 'chase') {
      snapChaseCamera();
    } else if (mode === 'runway') {
      snapRunwayCamera();
    } else {
      fitTrackCamera();
    }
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
      const line = document.createElementNS(SVG_NS, 'polyline');
      line.setAttribute('fill', 'none');
      line.setAttribute('stroke-width', '1');
      line.style.display = 'none';

      const tick = document.createElementNS(SVG_NS, 'line');
      tick.setAttribute('stroke-width', '1');
      tick.style.display = 'none';

      const ring = document.createElementNS(SVG_NS, 'circle');
      ring.setAttribute('r', '4.8');
      ring.setAttribute('fill', 'none');
      ring.setAttribute('stroke-width', '1');
      ring.style.display = 'none';

      const dot = document.createElementNS(SVG_NS, 'circle');
      dot.setAttribute('r', '2.8');
      dot.setAttribute('stroke', '#09090b');
      dot.setAttribute('stroke-width', '1');
      dot.style.display = 'none';

      leaderSvgEl.appendChild(line);
      leaderSvgEl.appendChild(tick);
      leaderSvgEl.appendChild(ring);
      leaderSvgEl.appendChild(dot);
      leaderPool.push({ line, tick, ring, dot });
    }
  }

  function updateProjectedLabels(width: number, height: number): void {
    const cam = camera;
    if (!cam) return;

    // Project track center for radial/upward fan-out
    let trackCx = width * 0.5;
    let trackCy = height * 0.55;
    if (flight) {
      const c = scopedBounds.center;
      trackCenterVec.set(c[0] * M_TO_KM, c[1] * M_TO_KM * vScale, c[2] * M_TO_KM);
      projVec.copy(trackCenterVec).project(cam);
      if (projVec.z >= -1 && projVec.z <= 1) {
        trackCx = (projVec.x * 0.5 + 0.5) * width;
        trackCy = (-projVec.y * 0.5 + 0.5) * height;
      }
    }

    interface ActiveNode {
      item: ReplayCalloutItem;
      dom: CalloutDomEntry;
      ax: number;
      ay: number;
      tx0: number;
      ty0: number;
      cx: number;
      cy: number;
      w: number;
      h: number;
    }

    const spread = Math.max(0, Math.min(2, labelSpread));
    const active: ActiveNode[] = [];

    for (const item of calloutItems) {
      const dom = calloutDomMap.get(item.id);
      if (!dom) continue;

      const revealed =
        item.kind === 'landmark' ||
        revealMode === 'full' ||
        item.eventTime === undefined ||
        item.eventTime <= currentTime + 0.5;
      const enabled =
        item.kind === 'landmark'
          ? showLandmarksMaster && Boolean(item.landmarkId && visibleLandmarks[item.landmarkId])
          : showPins && labelMode !== 'off' && revealed;
      if (!enabled) {
        dom.wrap.style.display = 'none';
        continue;
      }

      projVec.copy(item.worldPos).project(cam);
      if (projVec.z < -1 || projVec.z > 1) {
        dom.wrap.style.display = 'none';
        continue;
      }

      const ax = (projVec.x * 0.5 + 0.5) * width;
      const ay = (-projVec.y * 0.5 + 0.5) * height;
      if (ax < -48 || ax > width + 48 || ay < -36 || ay > height + 36) {
        dom.wrap.style.display = 'none';
        continue;
      }

      dom.wrap.style.display = 'block';
      if (hoveredCalloutId !== item.id && dom.pill) {
        const pw = dom.pill.offsetWidth;
        const ph = dom.pill.offsetHeight;
        if (pw > 0 && ph > 0) {
          dom.w = pw;
          dom.h = ph;
        }
      }

      const w = dom.w;
      const h = dom.h;

      // Deterministic upward-biased radial fan-out away from track center
      const sectorOffset = ((item.order % 9) - 4) * 0.22;
      const seedAng = -Math.PI * 0.5 + sectorOffset;
      const sdx = Math.cos(seedAng);
      const sdy = Math.sin(seedAng);

      const rdx = ax - trackCx;
      const rdy = ay - trackCy;
      const rLen = Math.hypot(rdx, rdy);

      let dirX = sdx;
      let dirY = sdy;
      if (rLen > 20) {
        const t = Math.min(1, (rLen - 20) / 80);
        const blend = t * 0.48;
        const ux = (rdx / rLen) * blend + sdx * (1 - blend);
        const uy = (rdy / rLen) * blend + sdy * (1 - blend) - 0.16;
        const uLen = Math.hypot(ux, uy);
        if (uLen > 0.15) {
          dirX = ux / uLen;
          dirY = uy / uLen;
        }
      }

      const minClear = Math.hypot(dirX * (w * 0.5 + 7), dirY * (h * 0.5 + 7));
      const baseDist = item.kind === 'landmark' ? 44 : 54;
      const dist = minClear + baseDist * spread;
      const tx0 = ax + dirX * dist;
      const ty0 = ay + dirY * dist;

      active.push({
        item,
        dom,
        ax,
        ay,
        tx0,
        ty0,
        cx: tx0,
        cy: ty0,
        w,
        h,
      });
    }

    const count = active.length;
    const padX = 6 + 4 * spread;
    const padY = 5 + 4 * spread;
    const marginX = 14;
    const minYBound = 14;
    const maxYBound = Math.max(minYBound + 24, height - 56);

    if (count > 1) {
      for (let iter = 0; iter < 10; iter++) {
        for (let i = 0; i < count; i++) {
          const a = active[i];
          for (let j = i + 1; j < count; j++) {
            const b = active[j];
            const dx = b.cx - a.cx;
            const dy = b.cy - a.cy;
            const ovX = (a.w + b.w) * 0.5 + padX - Math.abs(dx);
            const ovY = (a.h + b.h) * 0.5 + padY - Math.abs(dy);
            if (ovX > 0 && ovY > 0) {
              if (ovY <= ovX * 0.95) {
                const push = ovY * 0.54;
                const dirY = Math.abs(dy) > 0.5 ? (dy > 0 ? 1 : -1) : a.item.order < b.item.order ? 1 : -1;
                a.cy -= dirY * push;
                b.cy += dirY * push;
              } else {
                const push = ovX * 0.54;
                const tie = b.ax - a.ax;
                const dirX =
                  Math.abs(dx) > 0.5
                    ? dx > 0
                      ? 1
                      : -1
                    : Math.abs(tie) > 0.5
                      ? tie > 0
                        ? 1
                        : -1
                      : a.item.order < b.item.order
                        ? 1
                        : -1;
                a.cx -= dirX * push;
                b.cx += dirX * push;
              }
            }
          }
        }

        const pull = iter < 5 ? 0.06 : 0.0;
        for (let i = 0; i < count; i++) {
          const n = active[i];
          if (pull > 0) {
            n.cx += (n.tx0 - n.cx) * pull;
            n.cy += (n.ty0 - n.cy) * pull;
          }
          const halfW = n.w * 0.5 + marginX;
          const halfH = n.h * 0.5;
          n.cx = Math.max(halfW, Math.min(width - halfW, n.cx));
          n.cy = Math.max(minYBound + halfH, Math.min(maxYBound - halfH, n.cy));
        }
      }
    } else if (count === 1) {
      const n = active[0];
      const halfW = n.w * 0.5 + marginX;
      const halfH = n.h * 0.5;
      n.cx = Math.max(halfW, Math.min(width - halfW, n.cx));
      n.cy = Math.max(minYBound + halfH, Math.min(maxYBound - halfH, n.cy));
    }

    ensureLeaderPool(count);

    // Draw non-hovered leaders first and hovered leader last so highlight sits on top
    let poolIdx = 0;
    let hoveredNode: ActiveNode | null = null;

    const renderLeader = (n: ActiveNode, isHovered: boolean, slot: number): void => {
      const poolItem = leaderPool[slot];
      if (!poolItem) return;

      const toRight = n.cx >= n.ax;
      const attachX = toRight ? n.cx - n.w * 0.5 : n.cx + n.w * 0.5;
      const attachY = n.cy;
      const dxEdge = Math.abs(attachX - n.ax);
      const dist = Math.hypot(attachX - n.ax, attachY - n.ay);
      const shelf = Math.min(10, Math.max(0, dxEdge * 0.35));
      const hasElbow = shelf >= 3.5 && dist > 10;

      const axStr = n.ax.toFixed(1);
      const ayStr = n.ay.toFixed(1);
      const txStr = attachX.toFixed(1);
      const tyStr = attachY.toFixed(1);

      const lineColor = isHovered ? '#fafafa' : 'rgba(250, 250, 250, 0.42)';
      const tickColor = isHovered ? '#fafafa' : 'rgba(250, 250, 250, 0.55)';
      const lineW = isHovered ? '1.5' : '1';

      if (dist > 3) {
        poolItem.line.style.display = 'block';
        if (hasElbow) {
          const ex = toRight ? attachX - shelf : attachX + shelf;
          poolItem.line.setAttribute('points', `${axStr},${ayStr} ${ex.toFixed(1)},${tyStr} ${txStr},${tyStr}`);
        } else {
          poolItem.line.setAttribute('points', `${axStr},${ayStr} ${txStr},${tyStr}`);
        }
        poolItem.line.setAttribute('stroke', lineColor);
        poolItem.line.setAttribute('stroke-width', lineW);

        poolItem.tick.style.display = 'block';
        poolItem.tick.setAttribute('x1', txStr);
        poolItem.tick.setAttribute('y1', (attachY - 2.8).toFixed(1));
        poolItem.tick.setAttribute('x2', txStr);
        poolItem.tick.setAttribute('y2', (attachY + 2.8).toFixed(1));
        poolItem.tick.setAttribute('stroke', tickColor);
        poolItem.tick.setAttribute('stroke-width', lineW);
      } else {
        poolItem.line.style.display = 'none';
        poolItem.tick.style.display = 'none';
      }

      poolItem.ring.style.display = 'block';
      poolItem.ring.setAttribute('cx', axStr);
      poolItem.ring.setAttribute('cy', ayStr);
      poolItem.ring.setAttribute('stroke', isHovered ? '#fafafa' : n.item.color);
      poolItem.ring.setAttribute('stroke-opacity', isHovered ? '0.95' : '0.45');

      poolItem.dot.style.display = 'block';
      poolItem.dot.setAttribute('cx', axStr);
      poolItem.dot.setAttribute('cy', ayStr);
      poolItem.dot.setAttribute('fill', n.item.color);
    };

    for (let i = 0; i < count; i++) {
      const n = active[i];
      n.dom.wrap.style.transform = `translate3d(${n.cx.toFixed(1)}px, ${n.cy.toFixed(1)}px, 0) translate(-50%, -50%)`;

      const isCluster = (n.item.clusterEvents?.length ?? 0) > 1;
      const cardW = isCluster ? 290 : 260;
      const cardH = isCluster ? 260 : 185;
      const alignX: 'left' | 'right' = n.cx > width - cardW ? 'right' : 'left';
      const alignY: 'top' | 'bottom' = n.cy > height - cardH ? 'bottom' : 'top';
      if (alignX !== n.dom.alignX) {
        n.dom.alignX = alignX;
        n.dom.wrap.style.setProperty('--card-left', alignX === 'right' ? 'auto' : '0');
        n.dom.wrap.style.setProperty('--card-right', alignX === 'right' ? '0' : 'auto');
      }
      if (alignY !== n.dom.alignY) {
        n.dom.alignY = alignY;
        n.dom.wrap.style.setProperty('--card-top', alignY === 'bottom' ? 'auto' : '0');
        n.dom.wrap.style.setProperty('--card-bottom', alignY === 'bottom' ? '0' : 'auto');
        n.dom.wrap.style.setProperty(
          '--cluster-top',
          alignY === 'bottom' ? 'auto' : 'calc(100% - 1px)',
        );
        n.dom.wrap.style.setProperty(
          '--cluster-bottom',
          alignY === 'bottom' ? 'calc(100% - 1px)' : 'auto',
        );
        n.dom.wrap.style.setProperty('--cluster-pt', alignY === 'bottom' ? '0px' : '3px');
        n.dom.wrap.style.setProperty('--cluster-pb', alignY === 'bottom' ? '3px' : '0px');
      }

      if (hoveredCalloutId === n.item.id) {
        hoveredNode = n;
      } else {
        renderLeader(n, false, poolIdx++);
      }
    }

    if (hoveredNode) {
      renderLeader(hoveredNode, true, poolIdx++);
    }

    for (let i = poolIdx; i < leaderPool.length; i++) {
      leaderPool[i].line.style.display = 'none';
      leaderPool[i].tick.style.display = 'none';
      leaderPool[i].ring.style.display = 'none';
      leaderPool[i].dot.style.display = 'none';
    }
  }

  $effect(() => {
    const _trig = resetCamTrigger;
    if (_trig > 0 && sceneReady) {
      untrack(() => fitTrackCamera());
    }
  });

  $effect(() => {
    const ready = sceneReady;
    const doc = flight;
    const phase = activePhase;
    const phaseSamples = scopedSamples;
    const bounds = scopedBounds;
    const _vs = vScale;
    void _vs;
    if (!ready) return;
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
        visibleLandmarks = {};
        overlaysOpen = false;
        hoveredCalloutId = null;
        for (const lp of leaderPool) {
          lp.line.style.display = 'none';
          lp.tick.style.display = 'none';
          lp.ring.style.display = 'none';
          lp.dot.style.display = 'none';
        }
        lastBuiltFlightId = null;
        lastBuiltScopeKey = null;
        prevCraftPos = null;
        return;
      }

      const isNewFlight = lastBuiltFlightId !== doc.id;
      const scopeKey = `${doc.id}:${phase?.id ?? 'all'}`;
      const isNewScope = lastBuiltScopeKey !== scopeKey;
      if (isNewFlight) {
        const nextVis: Record<string, boolean> = {};
        for (const lm of doc.landmarks) {
          nextVis[lm.id] = Boolean(lm.default_visible);
        }
        visibleLandmarks = nextVis;
        overlaysOpen = false;
        hoveredCalloutId = null;
      }

      rebuildGridAndCompass(bounds);
      rebuildLandmarks(doc);
      rebuildTrackAndCurtain(doc, phaseSamples, bounds);
      rebuildEventPins(bounds, eventClusters, _vs);

      disposeGroup(craftGroup);
      craftGroup.add(buildCraftMarker(doc.meta.kind === 'aircraft' ? 'aircraft' : 'rocket'));
      prevCraftPos = null;

      if (isNewFlight || isNewScope) {
        lastBuiltFlightId = doc.id;
        lastBuiltScopeKey = scopeKey;
        fitTrackCamera();
      }
      syncCraftPose(interpolateSample(doc.samples, currentTime));
      updateProgressiveReveal(currentTime);
    });
  });

  $effect(() => {
    const _mode = colorMode;
    void _mode;
    if (sceneReady) recolorTrackOnly();
  });

  $effect(() => {
    const ready = sceneReady;
    const doc = flight;
    const bounds = scopedBounds;
    const clusters = eventClusters;
    const vs = vScale;
    if (!ready) return;
    untrack(() => {
      if (!scene || !pinGroup) return;
      if (!doc) {
        disposeGroup(pinGroup);
        return;
      }
      rebuildEventPins(bounds, clusters, vs);
    });
  });

  $effect(() => {
    if (!sceneReady) return;
    if (curtainGroup) curtainGroup.visible = showCurtain;
    if (pinGroup) pinGroup.visible = showPins && labelMode !== 'off';
    for (const [id, entry] of landmarkEntries) {
      entry.root.visible = showLandmarksMaster && Boolean(visibleLandmarks[id]);
      if (entry.glideslope) entry.glideslope.visible = showGlideslope;
    }
  });

  $effect(() => {
    const t = currentTime;
    const _rm = revealMode;
    void _rm;
    if (!sceneReady) return;
    syncCraftPose(liveSample);
    updateProgressiveReveal(t);
  });

  onMount(() => {
    if (!canvasEl || !containerEl) return;

    scene = new THREE.Scene();
    scene.background = new THREE.Color(0x09090b);
    scene.fog = new THREE.FogExp2(0x09090b, 0.00035);

    const w = Math.max(120, containerEl.clientWidth);
    const h = Math.max(120, containerEl.clientHeight);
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

    scene.add(new THREE.HemisphereLight(0xf4f4f5, 0x18181b, 0.95));
    const dirLight = new THREE.DirectionalLight(0xffffff, 1.05);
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

    // Signal reactive scene readiness so build $effects run immediately even on remount
    lastBuiltFlightId = null;
    lastBuiltScopeKey = null;
    sceneReady = true;

    const ro = new ResizeObserver(() => {
      if (!containerEl || !renderer || !camera || !scene) return;
      const rw = Math.max(120, Math.floor(containerEl.clientWidth));
      const rh = Math.max(120, Math.floor(containerEl.clientHeight));
      camera.aspect = rw / rh;
      camera.updateProjectionMatrix();
      renderer.setSize(rw, rh, false);
      renderer.render(scene, camera);
    });
    ro.observe(containerEl);

    const onDocClick = (e: MouseEvent): void => {
      if (overlaysOpen && overlaysWrapEl && !overlaysWrapEl.contains(e.target as Node)) {
        overlaysOpen = false;
      }
    };
    window.addEventListener('pointerdown', onDocClick);

    const animate = (): void => {
      rafId = requestAnimationFrame(animate);
      if (!renderer || !scene || !camera || !controls || !containerEl) return;
      controls.update();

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
      sceneReady = false;
      window.removeEventListener('pointerdown', onDocClick);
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
      leaderPool = [];
      lastBuiltFlightId = null;
      lastBuiltScopeKey = null;
      renderer?.dispose();
      renderer = null;
      scene = null;
      camera = null;
      controls = null;
    };
  });

  function toggleLandmark(id: string): void {
    visibleLandmarks = { ...visibleLandmarks, [id]: !visibleLandmarks[id] };
  }
</script>

<div class="flex flex-col w-full h-full min-h-0 bg-background relative select-none">
  <!-- 3D Canvas Stage (Full-Height) -->
  <div bind:this={containerEl} class="flex-1 relative min-h-0 overflow-hidden">
    <canvas bind:this={canvasEl} class="block w-full h-full outline-none"></canvas>

    <!-- Floating Top-Left View Badge -->
    <div class="absolute top-3 left-3 z-25 flex items-center gap-1.5 pointer-events-auto">
      {#if sidebarCollapsed}
        <button
          type="button"
          class="h-7 px-2 rounded-sm border border-border bg-card/90 hover:bg-secondary text-muted-foreground hover:text-foreground inline-flex items-center justify-center cursor-pointer transition-colors"
          title="Expand sidebar (B)"
          aria-label="Expand sidebar"
          onclick={onExpandSidebar}
        >
          <PanelLeftOpen class="w-3.5 h-3.5" />
        </button>
      {/if}
      {#if flight}
        <div
          class="h-7 px-2.5 rounded-sm border border-border bg-card/88 backdrop-blur-sm inline-flex items-center gap-2 text-[10.5px] tabular-mono text-foreground"
        >
          <span class="text-muted-foreground uppercase">Surface</span>
          <span class="font-semibold uppercase">
            {activePhase?.short_label || liveSample?.phase || flight.meta.body}
          </span>
        </div>
      {/if}
    </div>

    <!-- Floating Top-Right Camera & Overlays Controls -->
    {#if flight}
      <div class="absolute top-3 right-3 z-25 flex items-center gap-1.5 pointer-events-auto">
        <div
          class="inline-flex items-center p-0.5 rounded-sm bg-card/90 backdrop-blur-sm border border-border"
          role="group"
          aria-label="Camera perspective"
        >
          <button
            type="button"
            class="h-6 px-2 rounded-xs text-[10.5px] font-medium cursor-pointer transition-colors {cameraMode === 'chase'
              ? 'bg-primary text-primary-foreground'
              : 'text-muted-foreground hover:text-foreground'}"
            onclick={() => setCameraMode('chase')}
          >
            Chase
          </button>
          <button
            type="button"
            class="h-6 px-2 rounded-xs text-[10.5px] font-medium cursor-pointer transition-colors {cameraMode === 'free'
              ? 'bg-primary text-primary-foreground'
              : 'text-muted-foreground hover:text-foreground'}"
            onclick={() => setCameraMode('free')}
          >
            Free
          </button>
          {#if hasRunwayLandmark}
            <button
              type="button"
              class="h-6 px-2 rounded-xs text-[10.5px] font-medium cursor-pointer transition-colors {cameraMode === 'runway'
                ? 'bg-primary text-primary-foreground'
                : 'text-muted-foreground hover:text-foreground'}"
              title="Frame runway ILS approach view"
              onclick={() => setCameraMode('runway')}
            >
              Runway
            </button>
          {/if}
        </div>

        <!-- Consolidated Overlays Popover -->
        <div class="relative" bind:this={overlaysWrapEl}>
          <button
            type="button"
            class="h-7 px-2 rounded-sm border text-[10.5px] font-medium inline-flex items-center gap-1 cursor-pointer transition-colors backdrop-blur-sm {overlaysOpen
              ? 'bg-secondary border-zinc-500 text-foreground'
              : 'border-border bg-card/90 text-muted-foreground hover:text-foreground hover:bg-secondary'}"
            aria-expanded={overlaysOpen}
            aria-haspopup="true"
            onclick={() => (overlaysOpen = !overlaysOpen)}
          >
            <span>Track</span>
            <ChevronDown
              class="w-3 h-3 text-muted-foreground transition-transform {overlaysOpen
                ? 'rotate-180'
                : ''}"
            />
          </button>

          {#if overlaysOpen}
            <div
              class="absolute right-0 top-[calc(100%+6px)] w-64 rounded-sm bg-popover border border-border shadow-2xl p-3 space-y-2.5 z-40"
              role="dialog"
              aria-label="Track overlays"
            >
              <div class="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                Surface Track Options
              </div>

              <div class="space-y-2">
                {#if flight.meta.kind === 'aircraft'}
                  <label class="flex items-center justify-between gap-2 text-xs text-foreground cursor-pointer">
                    <span>3° Glideslope Corridor</span>
                    <input
                      type="checkbox"
                      class="accent-zinc-100 w-3.5 h-3.5 cursor-pointer"
                      checked={showGlideslope}
                      onchange={(e) => (showGlideslope = e.currentTarget.checked)}
                    />
                  </label>
                {/if}

                {#if flightLandmarks.length > 0}
                  <label class="flex items-center justify-between gap-2 text-xs text-foreground cursor-pointer">
                    <span>Landmarks &amp; Runways</span>
                    <input
                      type="checkbox"
                      class="accent-zinc-100 w-3.5 h-3.5 cursor-pointer"
                      checked={showLandmarksMaster}
                      onchange={(e) => (showLandmarksMaster = e.currentTarget.checked)}
                    />
                  </label>
                {/if}

                <label class="flex items-center justify-between gap-2 text-xs text-foreground cursor-pointer">
                  <span>Altitude Curtain</span>
                  <input
                    type="checkbox"
                    class="accent-zinc-100 w-3.5 h-3.5 cursor-pointer"
                    checked={showCurtain}
                    onchange={(e) => (showCurtain = e.currentTarget.checked)}
                  />
                </label>

                <label class="flex items-center justify-between gap-2 text-xs text-foreground cursor-pointer">
                  <span>Event Pins</span>
                  <input
                    type="checkbox"
                    class="accent-zinc-100 w-3.5 h-3.5 cursor-pointer"
                    checked={showPins}
                    onchange={(e) => (showPins = e.currentTarget.checked)}
                  />
                </label>

                {#if biomeEventCount > 0}
                  <label class="flex items-center justify-between gap-2 text-xs text-muted-foreground cursor-pointer">
                    <span>Biome Pins ({biomeEventCount})</span>
                    <input
                      type="checkbox"
                      class="accent-zinc-100 w-3.5 h-3.5 cursor-pointer"
                      checked={showBiomeEvents}
                      onchange={onToggleBiomeEvents}
                    />
                  </label>
                {/if}
              </div>

              {#if showLandmarksMaster && flightLandmarks.length > 0}
                <div class="pt-2 border-t border-border space-y-1 max-h-32 overflow-y-auto">
                  {#each flightLandmarks as lm (lm.id)}
                    <label
                      class="flex items-center justify-between gap-2 px-1.5 py-1 rounded-sm hover:bg-secondary cursor-pointer text-[11.5px]"
                    >
                      <span class="flex items-center gap-2 min-w-0">
                        <input
                          type="checkbox"
                          class="accent-zinc-100 w-3 h-3 cursor-pointer"
                          checked={Boolean(visibleLandmarks[lm.id])}
                          onchange={() => toggleLandmark(lm.id)}
                        />
                        <span class="truncate text-foreground/90">{lm.name}</span>
                      </span>
                      <span class="text-[10px] tabular-mono uppercase text-muted-foreground shrink-0">
                        {lm.type === 'runway' ? 'RWY' : 'PAD'}
                      </span>
                    </label>
                  {/each}
                </div>
              {/if}

              <div class="pt-2 border-t border-border space-y-2.5">
                <div class="space-y-1">
                  <div class="flex items-center justify-between text-[11.5px] text-muted-foreground">
                    <span>Trail Color</span>
                    <span class="tabular-mono capitalize text-foreground">{colorMode}</span>
                  </div>
                  <div class="grid grid-cols-3 p-0.5 rounded-sm bg-secondary border border-border">
                    {#each (['phase', 'speed', 'warp'] as const) as cm}
                      <button
                        type="button"
                        class="h-6 rounded-sm text-[11px] capitalize cursor-pointer transition-colors {colorMode === cm
                          ? 'bg-primary text-primary-foreground font-medium'
                          : 'text-muted-foreground hover:text-foreground'}"
                        onclick={() => (colorMode = cm)}
                      >
                        {cm}
                      </button>
                    {/each}
                  </div>
                </div>

                <div class="space-y-1">
                  <div class="flex items-center justify-between text-[11.5px] text-muted-foreground">
                    <label for="replay-label-spread">Label Spread</label>
                    <button
                      type="button"
                      class="tabular-mono text-foreground hover:text-zinc-300 cursor-pointer transition-colors"
                      title="Click to reset to 100%"
                      onclick={() => (labelSpread = 1.0)}
                    >
                      {Math.round(labelSpread * 100)}%
                    </button>
                  </div>
                  <input
                    id="replay-label-spread"
                    type="range"
                    min="0"
                    max="2"
                    step="0.05"
                    bind:value={labelSpread}
                    class="w-full h-1.5 rounded-full bg-zinc-800 accent-zinc-100 cursor-pointer"
                  />
                </div>

                <div class="space-y-1">
                  <div class="flex items-center justify-between text-[11.5px] text-muted-foreground">
                    <span>Vertical Scale</span>
                    <span class="tabular-mono text-foreground">{vScale}×</span>
                  </div>
                  <div class="grid grid-cols-3 p-0.5 rounded-sm bg-secondary border border-border">
                    {#each ([1, 2, 5] as const) as vs}
                      <button
                        type="button"
                        class="h-6 rounded-sm text-[11px] tabular-mono cursor-pointer transition-colors {vScale === vs
                          ? 'bg-primary text-primary-foreground font-medium'
                          : 'text-muted-foreground hover:text-foreground'}"
                        onclick={() => (vScale = vs)}
                      >
                        {vs}×
                      </button>
                    {/each}
                  </div>
                </div>

                <button
                  type="button"
                  class="w-full h-7 rounded-sm border border-border bg-card hover:bg-secondary text-xs text-foreground inline-flex items-center justify-center gap-1.5 cursor-pointer transition-colors"
                  onclick={() => {
                    fitTrackCamera();
                    overlaysOpen = false;
                  }}
                >
                  <Maximize2 class="w-3 h-3" />
                  <span>Fit Track</span>
                </button>
              </div>
            </div>
          {/if}
        </div>
      </div>
    {/if}

    <!-- Leader Lines & Projected Exploded Callouts -->
    <svg
      bind:this={leaderSvgEl}
      class="pointer-events-none absolute inset-0 w-full h-full z-10 overflow-visible"
      aria-hidden="true"
    ></svg>

    <div class="pointer-events-none absolute inset-0 overflow-hidden z-20">
      {#each calloutItems as item (item.id)}
        {@const isHovered = hoveredCalloutId === item.id}
        {@const isBiome = item.category === 'biome'}
        <div
          use:registerCallout={item.id}
          role="group"
          aria-label={item.title}
          data-align-x="left"
          data-align-y="top"
          class="replay-callout-wrap pointer-events-auto absolute top-0 left-0 {isHovered
            ? 'z-30'
            : 'z-10'}"
          style="display: none;"
          onmouseenter={() => (hoveredCalloutId = item.id)}
          onmouseleave={() => {
            if (hoveredCalloutId === item.id) hoveredCalloutId = null;
          }}
        >
          {#if item.kind === 'event' && item.eventTime !== undefined}
            {@const extraCount = item.clusterEvents ? item.clusterEvents.length - 1 : 0}
            <button
              type="button"
              data-callout-pill
              class="relative z-10 inline-flex items-center gap-1 px-1.5 py-px rounded-xs border text-[9.5px] leading-tight tabular-mono whitespace-nowrap shadow-sm cursor-pointer transition-colors {isHovered
                ? 'bg-popover border-zinc-400 text-foreground'
                : isBiome
                  ? 'bg-card/78 border-border/70 text-muted-foreground'
                  : 'bg-card/84 border-border/80 text-foreground/95'}"
              onclick={() => {
                if (item.eventTime !== undefined) onSeek(item.eventTime);
              }}
            >
              <span class="w-1.5 h-1.5 rounded-full shrink-0" style="background: {item.color};"></span>
              <span>{item.title}</span>
              {#if extraCount > 0}
                <span
                  class="px-1 rounded-xs bg-secondary/90 border border-border/70 text-[8.5px] leading-[12px] font-medium text-muted-foreground"
                >
                  +{extraCount}
                </span>
              {/if}
            </button>
          {:else}
            <div
              data-callout-pill
              class="inline-flex items-center gap-1 px-1.5 py-px rounded-xs border text-[9.5px] leading-tight tabular-mono font-medium whitespace-nowrap shadow-sm cursor-default transition-colors {isHovered
                ? 'bg-popover border-zinc-400 text-foreground'
                : 'bg-card/84 border-border/80 text-foreground/95'}"
            >
              <span class="w-1.5 h-1.5 rounded-full shrink-0" style="background: {item.color};"></span>
              <span>{item.title}</span>
            </div>
          {/if}

          {#if isHovered}
            {#if item.kind === 'event' && item.clusterEvents && item.clusterEvents.length > 1}
              <div class="replay-cluster-popover pointer-events-auto">
                <div
                  class="w-[276px] rounded-md bg-popover border border-border shadow-2xl p-2.5 text-left"
                >
                  <div class="flex items-center justify-between gap-2">
                    <div class="flex items-center gap-1.5 min-w-0">
                      <span
                        class="w-2 h-2 rounded-full shrink-0"
                        style="background: {item.color};"
                      ></span>
                      <span class="text-[11.5px] font-semibold text-foreground truncate">
                        {item.title}
                      </span>
                    </div>
                    <span
                      class="tabular-mono text-[9.5px] px-1 py-0.5 rounded-sm bg-secondary border border-border text-muted-foreground shrink-0 uppercase"
                    >
                      {item.badge}
                    </span>
                  </div>
                  <p class="mt-0.5 text-[10px] tabular-mono leading-snug text-muted-foreground">
                    {item.subtitle}
                  </p>
                  <div
                    class="mt-2 pt-1.5 border-t border-border/80 space-y-0.5 max-h-52 overflow-y-auto"
                  >
                    {#each item.clusterEvents as sub (sub.key)}
                      <button
                        type="button"
                        class="w-full flex items-center gap-1.5 px-1.5 py-1 rounded-sm hover:bg-secondary text-left cursor-pointer transition-colors"
                        onclick={(e) => {
                          e.stopPropagation();
                          onSeek(sub.t);
                        }}
                      >
                        <span class="text-[10px] tabular-mono text-muted-foreground shrink-0">
                          {sub.timeLabel}
                        </span>
                        <span
                          class="w-1.5 h-1.5 rounded-full shrink-0"
                          style="background: {sub.color};"
                        ></span>
                        <span
                          class="min-w-0 flex-1 truncate text-[10.5px] {sub.isBiome
                            ? 'text-muted-foreground'
                            : sub.isHeadline
                              ? 'text-foreground font-medium'
                              : 'text-foreground/90'}"
                        >
                          {sub.label}
                        </span>
                        {#if sub.detail}
                          <span
                            class="text-[9.5px] tabular-mono text-muted-foreground/85 shrink-0"
                          >
                            {sub.detail}
                          </span>
                        {/if}
                      </button>
                    {/each}
                  </div>
                </div>
              </div>
            {:else if item.kind === 'event' && item.eventTime !== undefined}
              <button
                type="button"
                class="replay-callout-card w-[240px] rounded-md bg-popover/96 border border-zinc-500/80 shadow-2xl backdrop-blur-sm p-2.5 text-left cursor-pointer"
                onclick={() => {
                  if (item.eventTime !== undefined) onSeek(item.eventTime);
                }}
              >
                <div class="flex items-center justify-between gap-2">
                  <div class="flex items-center gap-1.5 min-w-0">
                    <span class="w-2 h-2 rounded-full shrink-0" style="background: {item.color};"></span>
                    <span class="text-[11.5px] font-semibold text-foreground truncate">
                      {item.title}
                    </span>
                  </div>
                  <span
                    class="tabular-mono text-[9.5px] px-1 py-0.5 rounded-sm bg-secondary border border-border text-muted-foreground shrink-0 uppercase"
                  >
                    {item.badge}
                  </span>
                </div>
                <p class="mt-1 text-[10.5px] leading-snug text-muted-foreground">
                  {item.subtitle}
                </p>
                <div class="mt-2 pt-2 border-t border-border/80 grid grid-cols-2 gap-x-2.5 gap-y-1.5 text-[10.5px]">
                  {#each item.detailRows as row (row.label)}
                    <div>
                      <div class="text-[9.5px] uppercase tracking-wider text-zinc-500">{row.label}</div>
                      <div class="tabular-mono font-medium text-foreground truncate">{row.value}</div>
                    </div>
                  {/each}
                </div>
              </button>
            {:else}
              <div
                class="replay-callout-card w-[248px] rounded-md bg-popover/96 border border-zinc-500/80 shadow-2xl backdrop-blur-sm p-2.5 text-left"
              >
                <div class="flex items-center justify-between gap-2">
                  <div class="flex items-center gap-1.5 min-w-0">
                    <span class="w-2 h-2 rounded-full shrink-0" style="background: {item.color};"></span>
                    <span class="text-[11.5px] font-semibold text-foreground truncate">
                      {item.title}
                    </span>
                  </div>
                  <span
                    class="tabular-mono text-[9.5px] px-1 py-0.5 rounded-sm bg-secondary border border-border text-muted-foreground shrink-0 uppercase"
                  >
                    {item.badge}
                  </span>
                </div>
                <p class="mt-1 text-[10.5px] leading-snug text-muted-foreground">
                  {item.subtitle}
                </p>
                <div class="mt-2 pt-2 border-t border-border/80 grid grid-cols-2 gap-x-2.5 gap-y-1.5 text-[10.5px]">
                  {#each item.detailRows as row (row.label)}
                    <div>
                      <div class="text-[9.5px] uppercase tracking-wider text-zinc-500">{row.label}</div>
                      <div class="tabular-mono font-medium text-foreground truncate">{row.value}</div>
                    </div>
                  {/each}
                </div>
              </div>
            {/if}
          {/if}
        </div>
      {/each}
    </div>

    <!-- Quiet Bottom-Left Live Telemetry Strip -->
    {#if flight && liveSample}
      <div
        class="pointer-events-none absolute left-4 bottom-3.5 z-20 inline-flex flex-wrap items-center gap-x-2.5 gap-y-0.5 px-3 py-1.5 rounded-md bg-background/88 border border-border backdrop-blur-sm text-[11.5px] tabular-mono text-foreground max-w-[calc(100%-32px)]"
      >
        <span>
          <span class="text-muted-foreground mr-1 text-[10.5px]">ALT</span>{formatAltCompact(liveSample.alt)}
        </span>
        <span class="text-zinc-700">|</span>
        <span>
          <span class="text-muted-foreground mr-1 text-[10.5px]">AGL</span>{formatAltCompact(liveSample.agl)}
        </span>
        <span class="text-zinc-700">|</span>
        <span>
          <span class="text-muted-foreground mr-1 text-[10.5px]">SPD</span>{liveSample.spd.toFixed(1)} m/s
          <span class="text-muted-foreground text-[10.5px]">M{liveSample.mach.toFixed(2)}</span>
        </span>
        <span class="text-zinc-700">|</span>
        <span class={liveSample.vs >= 0 ? 'text-green-300' : 'text-amber-200'}>
          <span class="text-muted-foreground mr-1 text-[10.5px]">VS</span>{liveSample.vs >= 0 ? '+' : ''}{liveSample.vs.toFixed(1)}
        </span>
        <span class="text-zinc-700 hidden md:inline">|</span>
        <span class="hidden md:inline">
          <span class="text-muted-foreground mr-1 text-[10.5px]">HDG</span>{liveSample.hdg.toFixed(0).padStart(3, '0')}°
        </span>
        <span class="text-zinc-700 hidden lg:inline">|</span>
        <span class="hidden lg:inline">
          <span class="text-muted-foreground mr-1 text-[10.5px]">P/R</span>{liveSample.pitch >= 0 ? '+' : ''}{liveSample.pitch.toFixed(1)}° / {liveSample.roll >= 0 ? '+' : ''}{liveSample.roll.toFixed(1)}°
        </span>
        {#if flight.meta.kind === 'rocket'}
          <span class="text-zinc-700 hidden xl:inline">|</span>
          <span class="hidden xl:inline">
            <span class="text-muted-foreground mr-1 text-[10.5px]">AP/PE</span>{liveSample.ap_km.toFixed(1)}/{liveSample.pe_km.toFixed(1)} km
          </span>
        {:else if liveSample.gear}
          <span class="px-1.5 py-0.5 rounded-sm bg-[color:var(--status-go-bg)] border border-[color:var(--status-go-border)] text-green-300 text-[10px]">
            GEAR
          </span>
        {/if}
        {#if liveSample.warp > 1}
          <span
            class="px-1.5 py-0.5 rounded-sm border border-border bg-secondary text-[10px]"
            style="color:{warpColor(liveSample.warp)};"
          >
            {liveSample.warp}×
          </span>
        {/if}
      </div>
    {:else if !loading}
      <div class="absolute inset-0 flex items-center justify-center pointer-events-none">
        <div class="text-center space-y-2 max-w-sm px-6">
          <Activity class="w-8 h-8 text-zinc-700 mx-auto" />
          <div class="text-sm font-medium text-foreground">3D Flight Replay Ready</div>
          <p class="text-xs text-muted-foreground leading-relaxed">
            Select a recorded flight on the left to inspect its 3D Tacview flight path, runway
            glideslopes, attitude, and synchronized telemetry charts.
          </p>
        </div>
      </div>
    {/if}

    {#if loading}
      <div
        class="pointer-events-none absolute inset-0 z-30 flex items-center justify-center bg-background/50 backdrop-blur-[1px]"
      >
        <div
          class="flex items-center gap-2.5 px-4 py-2 rounded-md bg-popover border border-border text-xs tabular-mono text-foreground shadow-xl"
        >
          <Loader2 class="w-4 h-4 animate-spin text-muted-foreground" />
          <span>Loading flight track...</span>
        </div>
      </div>
    {/if}
  </div>
</div>

<style>
  .replay-callout-card {
    position: absolute;
    top: var(--card-top, 0);
    bottom: var(--card-bottom, auto);
    left: var(--card-left, 0);
    right: var(--card-right, auto);
    z-index: 2;
    animation: replay-callout-pop 110ms cubic-bezier(0.16, 1, 0.3, 1);
  }
  .replay-cluster-popover {
    position: absolute;
    top: var(--cluster-top, calc(100% - 1px));
    bottom: var(--cluster-bottom, auto);
    left: var(--card-left, 0);
    right: var(--card-right, auto);
    padding-top: var(--cluster-pt, 3px);
    padding-bottom: var(--cluster-pb, 0px);
    z-index: 5;
    animation: replay-callout-pop 110ms cubic-bezier(0.16, 1, 0.3, 1);
  }
  @keyframes replay-callout-pop {
    from {
      opacity: 0;
      transform: scale(0.96);
    }
    to {
      opacity: 1;
      transform: scale(1);
    }
  }
</style>
