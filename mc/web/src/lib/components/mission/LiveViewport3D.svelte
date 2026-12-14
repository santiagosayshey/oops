<script lang="ts">
  import { untrack } from "svelte";
  import * as THREE from "three";
  import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
  import { RotateCcw } from "lucide-svelte";
  import type { RunStatus, TrajectoryPoint, VesselTelemetry } from "$lib/types/mc";

  interface Props {
    vessel: VesselTelemetry | null;
    trail: TrajectoryPoint[];
    runStatus?: RunStatus | null;
  }

  let { vessel, trail, runStatus = null }: Props = $props();

  type CameraMode = "follow" | "free" | "surface";
  let cameraMode = $state<CameraMode>("follow");

  let containerEl: HTMLDivElement | undefined = $state();
  let canvasEl: HTMLCanvasElement | undefined = $state();

  // 1 Three.js scene unit = 1 km (1000 m) for crisp precision from 50 m hovers to 200+ km orbits
  const M_TO_KM = 0.001;

  // Color tokens matching sharp monochrome shadcn Zinc dark theme (app.css)
  const BG_HEX = 0x09090b;
  const GRID_MINOR_HEX = 0x1c1c20;
  const GRID_MAJOR_HEX = 0x27272a;
  const GRID_AXIS_HEX = 0x3f3f46;
  const TRAIL_IDLE_HEX = 0xfafafa;
  const TRAIL_RUN_HEX = 0x22c55e;
  const SHADOW_HEX = 0x3f3f46;
  const STEM_HEX = 0x71717a;

  // Imperative Three.js runtime state (outside Svelte reactivity)
  let renderer: THREE.WebGLRenderer | null = null;
  let scene: THREE.Scene | null = null;
  let camera: THREE.PerspectiveCamera | null = null;
  let controls: OrbitControls | null = null;
  let rafId = 0;

  let gridGroup: THREE.Group | null = null;
  let vesselGroup: THREE.Group | null = null;
  let thrustConeMesh: THREE.Mesh | null = null;
  let thrustConeMat: THREE.MeshBasicMaterial | null = null;
  let velocityLine: THREE.Line | null = null;
  let velocityGeom: THREE.BufferGeometry | null = null;
  let dropStemLine: THREE.Line | null = null;
  let dropStemGeom: THREE.BufferGeometry | null = null;
  let groundRingGroup: THREE.Group | null = null;
  let originMarkerMesh: THREE.Mesh | null = null;

  let trailLine: THREE.Line | null = null;
  let trailGeom: THREE.BufferGeometry | null = null;
  let trailMat: THREE.LineBasicMaterial | null = null;
  let shadowLine: THREE.Line | null = null;
  let shadowGeom: THREE.BufferGeometry | null = null;
  let trailCapacity = 0;

  // Grid quantization cache to avoid geometry churn on telemetry ticks
  let currentGridStepKm = -1;
  let currentGridSizeKm = 10;
  let currentGridCenterX = Number.NaN;
  let currentGridCenterZ = Number.NaN;

  // Tracking & 60–144 FPS interpolation state (positions in km scene units)
  const INTERP_WINDOW_DEFAULT_MS = 110;
  const INTERP_WINDOW_MIN_MS = 95;
  const INTERP_WINDOW_MAX_MS = 220;
  const SNAP_JUMP_KM = 0.5; // 500 m snap threshold

  let hasPose = false;
  const prevPos = new THREE.Vector3();
  const targetPos = new THREE.Vector3();
  const interpPos = new THREE.Vector3();
  const prevQuat = new THREE.Quaternion();
  const targetQuat = new THREE.Quaternion();
  const interpQuat = new THREE.Quaternion();
  let prevThrottle = 0;
  let targetThrottle = 0;
  let interpThrottle = 0;
  let lastSampleMs = 0;
  let sampleIntervalMs = INTERP_WINDOW_DEFAULT_MS;

  let lastRenderedPos: THREE.Vector3 | null = null;
  let currentVesselPos: THREE.Vector3 | null = null;
  let hasFramedVessel = false;
  let lastVesselKey: string | null = null;
  let lastVesselRef: VesselTelemetry | null = null;
  let currentSpanKm = 2.0;

  // Trail buffer cache so RAF can seamlessly drive the live trail tip vertex
  let committedTrailCount = 0;
  let lastTrailRef: TrajectoryPoint[] | null = null;
  let lastTrailLen = -1;

  // Latest velocity metadata for burn vector alignment
  let latestSurfSpeedMs = 0;
  let latestOrbSpeedMs = 0;
  let latestVertSpeedMs = 0;
  let latestHeadingRad = 0;

  // Reusable scratch objects (zero per-frame GC allocation in RAF)
  const _eulerScratch = new THREE.Euler(0, 0, 0, "YXZ");
  const _quatScratch = new THREE.Quaternion();
  const _posScratch = new THREE.Vector3();
  const _velDirScratch = new THREE.Vector3();

  // Formatting helpers for bottom-left quiet mono readout
  function formatAlt(m: number): string {
    const abs = Math.abs(m);
    if (abs >= 1_000_000) return `${(m / 1_000_000).toFixed(2)} Mm`;
    if (abs >= 10_000) return `${(m / 1_000).toFixed(1)} km`;
    if (abs >= 1_000) return `${(m / 1_000).toFixed(2)} km`;
    return `${Math.round(m)} m`;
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
    // Keep y = 0 aligned with ground reference plane (alt_agl) when available;
    // fall back to ENU y if alt_agl is zero/absent while y is populated.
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
    const snapUnit = majorStep * 2;
    const snappedX = Math.round(centerX / snapUnit) * snapUnit;
    const snappedZ = Math.round(centerZ / snapUnit) * snapUnit;

    if (
      majorStep === currentGridStepKm &&
      snappedX === currentGridCenterX &&
      snappedZ === currentGridCenterZ
    ) {
      return;
    }

    disposeObjectTree(gridGroup);
    gridGroup.clear();

    currentGridStepKm = majorStep;
    currentGridCenterX = snappedX;
    currentGridCenterZ = snappedZ;

    const majorHalfCount = 12; // 24 major cells across
    const subDivs = 4; // 4 minor cells per major cell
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
      // Line parallel to Z
      bucket.push(offset, 0, -halfSize, offset, 0, halfSize);
      // Line parallel to X
      bucket.push(-halfSize, 0, offset, halfSize, 0, offset);
    }

    const minorGeom = new THREE.BufferGeometry();
    minorGeom.setAttribute("position", new THREE.Float32BufferAttribute(minorPts, 3));
    const minorMat = new THREE.LineBasicMaterial({
      color: GRID_MINOR_HEX,
      transparent: true,
      opacity: 0.72,
      depthWrite: false,
    });
    gridGroup.add(new THREE.LineSegments(minorGeom, minorMat));

    const majorGeom = new THREE.BufferGeometry();
    majorGeom.setAttribute("position", new THREE.Float32BufferAttribute(majorPts, 3));
    const majorMat = new THREE.LineBasicMaterial({
      color: GRID_MAJOR_HEX,
      transparent: true,
      opacity: 0.92,
      depthWrite: false,
    });
    gridGroup.add(new THREE.LineSegments(majorGeom, majorMat));

    // Crisp monochrome center axis crosshair
    const axisLen = majorStep * 2;
    const axisGeom = new THREE.BufferGeometry();
    axisGeom.setAttribute(
      "position",
      new THREE.Float32BufferAttribute(
        [-axisLen, 0.0005, 0, axisLen, 0.0005, 0, 0, 0.0005, -axisLen, 0, 0.0005, axisLen],
        3,
      ),
    );
    const axisMat = new THREE.LineBasicMaterial({
      color: GRID_AXIS_HEX,
      transparent: true,
      opacity: 0.85,
      depthWrite: false,
    });
    gridGroup.add(new THREE.LineSegments(axisGeom, axisMat));

    gridGroup.position.set(snappedX, 0, snappedZ);

    // Subtle distance fog scaled to grid span so horizon fades smoothly into #09090b
    const fogDensity = Math.min(0.18, Math.max(0.00008, 0.55 / Math.max(2, currentGridSizeKm)));
    scene.fog = new THREE.FogExp2(BG_HEX, fogDensity);
  }

  function buildVesselMarker(): THREE.Group {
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

    // Geometric faceted spacecraft chevron/cone oriented along -Z nose, +Y dorsal, +X starboard
    const noseGeom = new THREE.ConeGeometry(0.24, 0.92, 4);
    noseGeom.rotateY(Math.PI / 4);
    noseGeom.rotateX(-Math.PI / 2);
    const nose = new THREE.Mesh(noseGeom, hullMat);
    nose.position.z = -0.34;
    root.add(nose);

    const noseEdges = new THREE.LineSegments(new THREE.EdgesGeometry(noseGeom), edgeMat);
    noseEdges.position.copy(nose.position);
    root.add(noseEdges);

    // Compact aft core prism
    const coreGeom = new THREE.CylinderGeometry(0.24, 0.19, 0.56, 4);
    coreGeom.rotateY(Math.PI / 4);
    coreGeom.rotateX(Math.PI / 2);
    const core = new THREE.Mesh(coreGeom, finMat);
    core.position.z = 0.4;
    root.add(core);

    // Swept monochrome delta chevron wings (starboard/port) for clear roll/bank visibility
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

    // Dorsal spine fin to distinguish upright vs inverted roll cleanly
    const dorsalGeom = new THREE.BoxGeometry(0.035, 0.28, 0.34);
    const dorsal = new THREE.Mesh(dorsalGeom, hullMat);
    dorsal.position.set(0, 0.16, 0.42);
    root.add(dorsal);

    // Subtle thrust plume cone along +Z (visible only when throttle > 0.01)
    const plumeGeom = new THREE.ConeGeometry(0.14, 1.05, 8);
    plumeGeom.translate(0, -0.525, 0);
    plumeGeom.rotateX(-Math.PI / 2);
    thrustConeMat = new THREE.MeshBasicMaterial({
      color: TRAIL_IDLE_HEX,
      transparent: true,
      opacity: 0.78,
      depthWrite: false,
    });
    thrustConeMesh = new THREE.Mesh(plumeGeom, thrustConeMat);
    thrustConeMesh.position.z = 0.7;
    thrustConeMesh.visible = false;
    root.add(thrustConeMesh);

    return root;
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

  function ensureTrailBuffers(minCount: number): void {
    if (!trailGeom || !shadowGeom) return;
    if (minCount <= trailCapacity) return;

    const nextCap = Math.max(1024, Math.pow(2, Math.ceil(Math.log2(minCount + 64))));
    trailCapacity = nextCap;

    const trailAttr = new THREE.BufferAttribute(new Float32Array(nextCap * 3), 3);
    trailAttr.setUsage(THREE.DynamicDrawUsage);
    trailGeom.setAttribute("position", trailAttr);

    const shadowAttr = new THREE.BufferAttribute(new Float32Array(nextCap * 3), 3);
    shadowAttr.setUsage(THREE.DynamicDrawUsage);
    shadowGeom.setAttribute("position", shadowAttr);
  }

  function frameCameraForMode(mode: CameraMode): void {
    if (!camera || !controls) return;

    const target = currentVesselPos ? currentVesselPos.clone() : new THREE.Vector3(0, 0, 0);
    const altKm = currentVesselPos ? Math.max(0, currentVesselPos.y) : 0;
    const dist = Math.max(0.45, Math.min(350, Math.max(currentSpanKm * 0.85, altKm * 1.15, 0.8)));

    if (mode === "surface") {
      // Low oblique horizon view over landing / suborbital zone
      const hdgRad = ((vessel?.heading_deg ?? 90) * Math.PI) / 180;
      const surfDist = Math.max(0.35, Math.min(80, Math.max(altKm * 1.6, currentSpanKm * 0.45, 0.75)));
      // Quartering rear-side oblique angle
      const az = hdgRad + Math.PI * 0.78;
      const camX = target.x + Math.sin(az) * surfDist;
      const camZ = target.z - Math.cos(az) * surfDist;
      const camY = Math.max(0.06, Math.min(altKm * 0.45 + surfDist * 0.16, altKm + surfDist * 0.22));
      const lookY = Math.max(0, altKm * 0.42);
      controls.target.set(target.x, lookY, target.z);
      camera.position.set(camX, camY, camZ);
    } else {
      // Clean 3/4 monochrome telemetry framing for Follow or Reset in Free
      controls.target.copy(target);
      camera.position.set(
        target.x - dist * 0.78,
        target.y + Math.max(dist * 0.56, 0.32),
        target.z + dist * 0.92,
      );
    }

    controls.update();
    if (currentVesselPos) {
      lastRenderedPos = currentVesselPos.clone();
    }
  }

  function setMode(nextMode: CameraMode): void {
    const changed = cameraMode !== nextMode;
    cameraMode = nextMode;
    if (!changed) return;
    if (nextMode === "surface") {
      frameCameraForMode("surface");
    } else if (nextMode === "follow" && currentVesselPos) {
      // Sync baseline without jarring snap if already near; frame cleanly if vessel was never framed
      if (!hasFramedVessel) {
        frameCameraForMode("follow");
        hasFramedVessel = true;
      } else {
        lastRenderedPos = currentVesselPos.clone();
      }
    }
  }

  function handleReset(): void {
    frameCameraForMode(cameraMode);
    if (currentVesselPos) {
      hasFramedVessel = true;
    }
  }

  function applyInterpolatedPose(trackCamera: boolean): void {
    if (
      !hasPose ||
      !vesselGroup ||
      !dropStemLine ||
      !dropStemGeom ||
      !groundRingGroup ||
      !velocityLine ||
      !velocityGeom
    ) {
      return;
    }

    const vx = interpPos.x;
    const vy = interpPos.y;
    const vz = interpPos.z;

    // 1. Follow / Surface camera delta-tracking at native RAF refresh rate
    if (trackCamera && (cameraMode === "follow" || cameraMode === "surface") && lastRenderedPos && camera && controls) {
      const dx = vx - lastRenderedPos.x;
      const dy = vy - lastRenderedPos.y;
      const dz = vz - lastRenderedPos.z;
      if (dx !== 0 || dy !== 0 || dz !== 0) {
        camera.position.x += dx;
        camera.position.y += dy;
        camera.position.z += dz;
        controls.target.x += dx;
        controls.target.y += dy;
        controls.target.z += dz;
      }
    }
    if (!lastRenderedPos) {
      lastRenderedPos = interpPos.clone();
    } else {
      lastRenderedPos.copy(interpPos);
    }

    // 2. Drive 3D spacecraft mesh pose & thrust plume
    vesselGroup.visible = true;
    vesselGroup.position.copy(interpPos);
    vesselGroup.quaternion.copy(interpQuat);

    if (thrustConeMesh) {
      thrustConeMesh.visible = interpThrottle > 0.01;
      if (interpThrottle > 0.01) {
        const w = 0.72 + interpThrottle * 0.42;
        const len = 0.4 + interpThrottle * 1.45;
        thrustConeMesh.scale.set(w, w, len);
      }
    }

    // 3. Adaptive screen-space scale so velocity vector uses current frame scale
    if (camera) {
      const d = camera.position.distanceTo(vesselGroup.position);
      const scl = Math.max(0.015, Math.min(24, d * 0.028));
      vesselGroup.scale.setScalar(scl);
    }

    // 4. Velocity / burn direction indicator when throttle > 0.01
    if (interpThrottle > 0.01) {
      const speed = Math.max(latestSurfSpeedMs, latestOrbSpeedMs);
      if (speed > 2.0) {
        const horizSpd = Math.sqrt(Math.max(0, speed * speed - latestVertSpeedMs * latestVertSpeedMs));
        _velDirScratch
          .set(Math.sin(latestHeadingRad) * horizSpd, latestVertSpeedMs, -Math.cos(latestHeadingRad) * horizSpd)
          .normalize();
      } else {
        _velDirScratch.set(0, 0, -1).applyQuaternion(interpQuat).normalize();
      }
      const vecLen = Math.max(0.08, (vesselGroup.scale.x || 0.2) * 2.2);
      const vAttr = velocityGeom.getAttribute("position") as THREE.BufferAttribute;
      const vArr = vAttr.array as Float32Array;
      vArr[0] = vx;
      vArr[1] = vy;
      vArr[2] = vz;
      vArr[3] = vx + _velDirScratch.x * vecLen;
      vArr[4] = vy + _velDirScratch.y * vecLen;
      vArr[5] = vz + _velDirScratch.z * vecLen;
      vAttr.needsUpdate = true;
      velocityLine.visible = true;
    } else {
      velocityLine.visible = false;
    }

    // 5. Vertical altitude drop stem from vessel to ground reference plane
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

    // 6. Ground target ring directly beneath vessel
    groundRingGroup.visible = true;
    groundRingGroup.position.set(vx, 0.002, vz);

    // 7. Seamless live trail tip vertex (connects trail directly to smoothly gliding craft)
    if (committedTrailCount > 0 && trailGeom && shadowGeom && trailLine && shadowLine) {
      ensureTrailBuffers(committedTrailCount + 1);
      const tipIdx = committedTrailCount * 3;
      const tAttr = trailGeom.getAttribute("position") as THREE.BufferAttribute;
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
      const totalVerts = committedTrailCount + 1;
      trailGeom.setDrawRange(0, totalVerts);
      shadowGeom.setDrawRange(0, totalVerts);
      trailLine.visible = totalVerts >= 2;
      shadowLine.visible = totalVerts >= 2;
    }
  }

  function syncTelemetry(
    v: VesselTelemetry | null,
    pts: TrajectoryPoint[],
    status: RunStatus | null,
  ): void {
    if (!scene || !vesselGroup || !dropStemLine || !dropStemGeom || !groundRingGroup || !velocityLine || !velocityGeom) {
      return;
    }

    const isRunning = status === "RUNNING";
    const activeColor = isRunning ? TRAIL_RUN_HEX : TRAIL_IDLE_HEX;
    if (trailMat) trailMat.color.setHex(activeColor);
    if (thrustConeMat) thrustConeMat.color.setHex(activeColor);

    const n = pts.length;
    const trailChanged = pts !== lastTrailRef || n !== lastTrailLen;
    if (trailChanged) {
      lastTrailRef = pts;
      lastTrailLen = n;
      committedTrailCount = n;

      if (n > 0 && trailGeom && shadowGeom && trailLine && shadowLine) {
        // Reserve +1 slot for the live interpolated trail tip vertex
        ensureTrailBuffers(n + 1);
        const tAttr = trailGeom.getAttribute("position") as THREE.BufferAttribute;
        const sAttr = shadowGeom.getAttribute("position") as THREE.BufferAttribute;
        const tArr = tAttr.array as Float32Array;
        const sArr = sAttr.array as Float32Array;

        let minX = Infinity;
        let maxX = -Infinity;
        let minZ = Infinity;
        let maxZ = -Infinity;
        let maxY = 0;

        for (let i = 0; i < n; i++) {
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

          if (x < minX) minX = x;
          if (x > maxX) maxX = x;
          if (z < minZ) minZ = z;
          if (z > maxZ) maxZ = z;
          if (y > maxY) maxY = y;
        }

        // Seed live tip vertex with current interpolated pose (or last point) so it's never zeroed
        const tipIdx = n * 3;
        if (hasPose && v) {
          tArr[tipIdx] = interpPos.x;
          tArr[tipIdx + 1] = interpPos.y;
          tArr[tipIdx + 2] = interpPos.z;
          sArr[tipIdx] = interpPos.x;
          sArr[tipIdx + 1] = 0.001;
          sArr[tipIdx + 2] = interpPos.z;
        } else {
          tArr[tipIdx] = tArr[(n - 1) * 3];
          tArr[tipIdx + 1] = tArr[(n - 1) * 3 + 1];
          tArr[tipIdx + 2] = tArr[(n - 1) * 3 + 2];
          sArr[tipIdx] = sArr[(n - 1) * 3];
          sArr[tipIdx + 1] = 0.001;
          sArr[tipIdx + 2] = sArr[(n - 1) * 3 + 2];
        }

        tAttr.needsUpdate = true;
        sAttr.needsUpdate = true;
        const drawCount = v ? n + 1 : n;
        trailGeom.setDrawRange(0, drawCount);
        shadowGeom.setDrawRange(0, drawCount);
        trailGeom.computeBoundingSphere();
        shadowGeom.computeBoundingSphere();

        trailLine.visible = drawCount >= 2;
        shadowLine.visible = drawCount >= 2;

        if (originMarkerMesh) {
          originMarkerMesh.visible = true;
          originMarkerMesh.position.set(tArr[0], 0.002, tArr[2]);
        }

        const horizSpan = Math.hypot(maxX - minX, maxZ - minZ);
        currentSpanKm = Math.max(0.6, horizSpan, maxY * 1.4);

        const cx = (minX + maxX) * 0.5;
        const cz = (minZ + maxZ) * 0.5;
        rebuildGridIfNeeded(cx, cz, Math.max(currentSpanKm * 1.6, 1.0));
      } else {
        if (trailLine) trailLine.visible = false;
        if (shadowLine) shadowLine.visible = false;
        if (originMarkerMesh) originMarkerMesh.visible = false;
      }
    }

    if (!v) {
      vesselGroup.visible = false;
      dropStemLine.visible = false;
      groundRingGroup.visible = false;
      velocityLine.visible = false;
      hasPose = false;
      currentVesselPos = null;
      lastRenderedPos = null;
      lastVesselKey = null;
      lastVesselRef = null;
      lastSampleMs = 0;
      sampleIntervalMs = INTERP_WINDOW_DEFAULT_MS;
      if (trailGeom && shadowGeom && trailLine && shadowLine) {
        trailGeom.setDrawRange(0, committedTrailCount);
        shadowGeom.setDrawRange(0, committedTrailCount);
        trailLine.visible = committedTrailCount >= 2;
        shadowLine.visible = committedTrailCount >= 2;
      }
      hasFramedVessel = false;
      if (n === 0) {
        currentSpanKm = 2.0;
        rebuildGridIfNeeded(0, 0, 6.0);
      }
      return;
    }

    // Avoid resetting interpolation window if only runStatus/trail triggered this effect
    if (v === lastVesselRef && hasPose) {
      return;
    }
    lastVesselRef = v;

    // Resolve live 10 Hz ENU pose (meters -> km scene units)
    const hasPosX = Number.isFinite(v.pos_x);
    const hasPosZ = Number.isFinite(v.pos_z);
    let vx = hasPosX ? v.pos_x * M_TO_KM : 0;
    let vz = hasPosZ ? v.pos_z * M_TO_KM : 0;
    let vy: number;
    if (Number.isFinite(v.alt_agl_m) && v.alt_agl_m > 0) {
      vy = v.alt_agl_m * M_TO_KM;
    } else if (Number.isFinite(v.pos_y) && v.pos_y !== 0) {
      vy = Math.max(0, v.pos_y) * M_TO_KM;
    } else if (n > 0) {
      vy = pointYMeters(pts[n - 1]) * M_TO_KM;
    } else {
      vy = Math.max(0, v.alt_agl_m || 0) * M_TO_KM;
    }

    if (!hasPosX && !hasPosZ && n > 0) {
      const last = pts[n - 1];
      vx = (Number.isFinite(last.x) ? last.x : 0) * M_TO_KM;
      vz = (Number.isFinite(last.z) ? last.z : 0) * M_TO_KM;
    }
    if (n === 0) {
      currentSpanKm = Math.max(0.8, vy * 1.6);
      rebuildGridIfNeeded(vx, vz, Math.max(currentSpanKm * 1.6, 1.0));
    }

    // Exact aviation/KSP Euler: Y (-heading), X (+pitch), Z (-roll) with local -Z nose, +Y up, +X right
    const pitchRad = ((v.pitch_deg || 0) * Math.PI) / 180;
    const hdgRad = ((v.heading_deg || 0) * Math.PI) / 180;
    const rollRad = ((v.roll_deg || 0) * Math.PI) / 180;
    _eulerScratch.set(pitchRad, -hdgRad, -rollRad, "YXZ");
    _quatScratch.setFromEuler(_eulerScratch);
    _posScratch.set(vx, vy, vz);

    latestSurfSpeedMs = v.surf_speed_ms || 0;
    latestOrbSpeedMs = v.orb_speed_ms || 0;
    latestVertSpeedMs = v.vert_speed_ms || 0;
    latestHeadingRad = hdgRad;

    const nextThrottle = Math.max(0, Math.min(1, v.throttle || 0));
    const vesselKey = `${v.body}::${v.name}`;
    const switchedVessel = lastVesselKey !== null && lastVesselKey !== vesselKey;
    lastVesselKey = vesselKey;

    const nowMs = performance.now();
    const jumpKm = hasPose ? interpPos.distanceTo(_posScratch) : Infinity;
    const shouldSnap = !hasPose || switchedVessel || jumpKm > SNAP_JUMP_KM;

    if (shouldSnap) {
      prevPos.copy(_posScratch);
      targetPos.copy(_posScratch);
      interpPos.copy(_posScratch);
      prevQuat.copy(_quatScratch);
      targetQuat.copy(_quatScratch);
      interpQuat.copy(_quatScratch);
      prevThrottle = nextThrottle;
      targetThrottle = nextThrottle;
      interpThrottle = nextThrottle;
      lastSampleMs = nowMs;
      sampleIntervalMs = INTERP_WINDOW_DEFAULT_MS;
      hasPose = true;
      currentVesselPos = interpPos;

      applyInterpolatedPose(false);

      if (!hasFramedVessel || (cameraMode !== "free" && (switchedVessel || jumpKm > SNAP_JUMP_KM))) {
        hasFramedVessel = true;
        frameCameraForMode(cameraMode);
      } else {
        lastRenderedPos = interpPos.clone();
      }
    } else {
      // Smoothly adapt interpolation window (~110 ms at 10 Hz) to absorb minor network jitter
      if (lastSampleMs > 0) {
        const measuredDt = nowMs - lastSampleMs;
        if (measuredDt >= 40 && measuredDt <= 500) {
          const padded = Math.max(
            INTERP_WINDOW_MIN_MS,
            Math.min(INTERP_WINDOW_MAX_MS, measuredDt * 1.1),
          );
          sampleIntervalMs = sampleIntervalMs * 0.75 + padded * 0.25;
        }
      }
      // Start next segment from current rendered pose for seamless C0 continuity
      prevPos.copy(interpPos);
      prevQuat.copy(interpQuat);
      prevThrottle = interpThrottle;
      targetPos.copy(_posScratch);
      targetQuat.copy(_quatScratch);
      targetThrottle = nextThrottle;
      lastSampleMs = nowMs;
    }
  }

  // Mount Three.js scene, OrbitControls, ResizeObserver, animation loop, and full disposal in $effect cleanup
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

    // Calm monochrome studio lighting
    sc.add(new THREE.HemisphereLight(0xfafafa, 0x18181b, 0.9));
    const keyLight = new THREE.DirectionalLight(0xffffff, 0.95);
    keyLight.position.set(80, 180, 90);
    sc.add(keyLight);
    const rimLight = new THREE.DirectionalLight(0xa1a1aa, 0.35);
    rimLight.position.set(-90, 40, -80);
    sc.add(rimLight);

    // Reference ground grid
    gridGroup = new THREE.Group();
    sc.add(gridGroup);

    // Trajectory trail & ground-shadow projection
    trailGeom = new THREE.BufferGeometry();
    trailMat = new THREE.LineBasicMaterial({
      color: TRAIL_IDLE_HEX,
      transparent: true,
      opacity: 0.95,
    });
    trailLine = new THREE.Line(trailGeom, trailMat);
    trailLine.frustumCulled = false;
    trailLine.visible = false;
    sc.add(trailLine);

    shadowGeom = new THREE.BufferGeometry();
    const shadowMat = new THREE.LineBasicMaterial({
      color: SHADOW_HEX,
      transparent: true,
      opacity: 0.48,
      depthWrite: false,
    });
    shadowLine = new THREE.Line(shadowGeom, shadowMat);
    shadowLine.frustumCulled = false;
    shadowLine.visible = false;
    sc.add(shadowLine);

    // Track origin marker dot on ground plane
    const originGeom = new THREE.RingGeometry(0.14, 0.22, 20);
    originGeom.rotateX(-Math.PI / 2);
    const originMat = new THREE.MeshBasicMaterial({
      color: 0x52525b,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.7,
      depthWrite: false,
    });
    originMarkerMesh = new THREE.Mesh(originGeom, originMat);
    originMarkerMesh.visible = false;
    sc.add(originMarkerMesh);

    // Vertical altitude drop stem
    dropStemGeom = new THREE.BufferGeometry();
    dropStemGeom.setAttribute("position", new THREE.BufferAttribute(new Float32Array(6), 3));
    const dropStemMat = new THREE.LineBasicMaterial({
      color: STEM_HEX,
      transparent: true,
      opacity: 0.55,
      depthWrite: false,
    });
    dropStemLine = new THREE.Line(dropStemGeom, dropStemMat);
    dropStemLine.frustumCulled = false;
    dropStemLine.visible = false;
    sc.add(dropStemLine);

    // Velocity / burn vector line
    velocityGeom = new THREE.BufferGeometry();
    velocityGeom.setAttribute("position", new THREE.BufferAttribute(new Float32Array(6), 3));
    const velocityMat = new THREE.LineBasicMaterial({
      color: 0xd4d4d8,
      transparent: true,
      opacity: 0.8,
      depthWrite: false,
    });
    velocityLine = new THREE.Line(velocityGeom, velocityMat);
    velocityLine.frustumCulled = false;
    velocityLine.visible = false;
    sc.add(velocityLine);

    // Ground target ring beneath vessel
    groundRingGroup = buildGroundRing();
    groundRingGroup.visible = false;
    sc.add(groundRingGroup);

    // Geometric monochrome spacecraft chevron
    vesselGroup = buildVesselMarker();
    vesselGroup.visible = false;
    sc.add(vesselGroup);

    // Reset grid & interpolation caches, build initial grid, and sync current props
    currentGridStepKm = -1;
    currentGridCenterX = Number.NaN;
    currentGridCenterZ = Number.NaN;
    trailCapacity = 0;
    committedTrailCount = 0;
    lastTrailRef = null;
    lastTrailLen = -1;
    hasPose = false;
    hasFramedVessel = false;
    lastRenderedPos = null;
    currentVesselPos = null;
    lastVesselKey = null;
    lastVesselRef = null;
    lastSampleMs = 0;
    sampleIntervalMs = INTERP_WINDOW_DEFAULT_MS;

    rebuildGridIfNeeded(0, 0, 6.0);
    untrack(() => syncTelemetry(vessel, trail, runStatus));

    const ro = new ResizeObserver(() => {
      if (!container || !renderer || !camera) return;
      const rw = Math.max(1, container.clientWidth);
      const rh = Math.max(1, container.clientHeight);
      camera.aspect = rw / rh;
      camera.updateProjectionMatrix();
      renderer.setSize(rw, rh, false);
    });
    ro.observe(container);

    const animate = (): void => {
      rafId = requestAnimationFrame(animate);
      if (!renderer || !scene || !camera || !controls) return;

      // Advance 60–144 FPS vessel pose interpolation between 10 Hz telemetry ticks
      if (hasPose) {
        const nowMs = performance.now();
        const spanMs = Math.max(INTERP_WINDOW_MIN_MS, sampleIntervalMs);
        const t = Math.max(0, Math.min(1, (nowMs - lastSampleMs) / spanMs));
        interpPos.lerpVectors(prevPos, targetPos, t);
        interpQuat.slerpQuaternions(prevQuat, targetQuat, t);
        interpThrottle = prevThrottle + (targetThrottle - prevThrottle) * t;
        currentVesselPos = interpPos;
        applyInterpolatedPose(true);
      }

      controls.update();

      // Dynamic near/far clipping planes so 50 m hovers and 200 km orbits never z-fight or clip
      const camDist = Math.max(0.02, camera.position.distanceTo(controls.target));
      const nextNear = Math.max(0.002, Math.min(2.5, camDist * 0.004));
      const nextFar = Math.max(800, camDist * 45, currentGridSizeKm * 8);
      if (
        Math.abs(camera.near - nextNear) / camera.near > 0.18 ||
        Math.abs(camera.far - nextFar) / camera.far > 0.25
      ) {
        camera.near = nextNear;
        camera.far = nextFar;
        camera.updateProjectionMatrix();
      }

      // Adaptive screen-space scaling for vessel marker, ground ring, and origin marker
      if (vesselGroup && vesselGroup.visible) {
        const d = camera.position.distanceTo(vesselGroup.position);
        const scl = Math.max(0.015, Math.min(24, d * 0.028));
        vesselGroup.scale.setScalar(scl);
      }
      if (groundRingGroup && groundRingGroup.visible) {
        const dg = camera.position.distanceTo(groundRingGroup.position);
        const gscl = Math.max(0.018, Math.min(22, dg * 0.024));
        groundRingGroup.scale.setScalar(gscl);
      }
      if (originMarkerMesh && originMarkerMesh.visible) {
        const doDist = camera.position.distanceTo(originMarkerMesh.position);
        const oscl = Math.max(0.015, Math.min(18, doDist * 0.018));
        originMarkerMesh.scale.setScalar(oscl);
      }

      renderer.render(scene, camera);
    };
    rafId = requestAnimationFrame(animate);

    return () => {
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
      gridGroup = null;
      vesselGroup = null;
      thrustConeMesh = null;
      thrustConeMat = null;
      velocityLine = null;
      velocityGeom = null;
      dropStemLine = null;
      dropStemGeom = null;
      groundRingGroup = null;
      originMarkerMesh = null;
      trailLine = null;
      trailGeom = null;
      trailMat = null;
      shadowLine = null;
      shadowGeom = null;
      trailCapacity = 0;
      committedTrailCount = 0;
      lastTrailRef = null;
      lastTrailLen = -1;
      hasPose = false;
      lastRenderedPos = null;
      currentVesselPos = null;
      hasFramedVessel = false;
      lastVesselKey = null;
      lastVesselRef = null;
      lastSampleMs = 0;
      sampleIntervalMs = INTERP_WINDOW_DEFAULT_MS;
    };
  });

  // React to live telemetry & status updates without recreating the WebGL context
  $effect(() => {
    const v = vessel;
    const pts = trail;
    const st = runStatus;
    untrack(() => {
      syncTelemetry(v, pts, st);
    });
  });

  const statusDotClass = $derived.by(() => {
    if (runStatus === "RUNNING") return "bg-[var(--status-go)]";
    if (runStatus === "HANDOVER" || runStatus === "MANUAL") return "bg-[var(--status-warn)]";
    if (runStatus === "ABORTED" || runStatus === "ERROR") return "bg-[var(--status-danger)]";
    return vessel ? "bg-foreground/70" : "bg-muted-foreground/40";
  });
</script>

<div
  bind:this={containerEl}
  class="relative h-full w-full overflow-hidden bg-[#09090b] select-none"
>
  <canvas
    bind:this={canvasEl}
    class="block h-full w-full cursor-grab active:cursor-grabbing"
  ></canvas>

  <!-- Top-left: compact title -->
  <div
    class="pointer-events-none absolute top-3 left-3 flex flex-col gap-0.5 rounded-md border border-border/80 bg-card/80 px-2.5 py-1.5 backdrop-blur-sm"
  >
    <div class="flex items-center gap-1.5 text-[11px] font-medium tracking-wider uppercase text-foreground">
      <span class="h-1.5 w-1.5 rounded-full {statusDotClass}"></span>
      <span>LIVE 3D · {vessel ? vessel.body : "STANDBY"}</span>
    </div>
    <div class="tabular-mono truncate max-w-[240px] text-[11px] text-muted-foreground">
      {vessel ? vessel.name : "No active vessel"}
    </div>
  </div>

  <!-- Top-right: segmented Follow | Free | Surface + Reset -->
  <div class="pointer-events-none absolute top-3 right-3 flex items-center gap-1.5">
    <div
      class="pointer-events-auto inline-flex items-center rounded-md border border-border bg-card/85 p-0.5 backdrop-blur-sm"
      role="group"
      aria-label="Camera mode"
    >
      {#each [
        { id: "follow", label: "Follow" },
        { id: "free", label: "Free" },
        { id: "surface", label: "Surface" },
      ] as opt (opt.id)}
        <button
          type="button"
          onclick={() => setMode(opt.id as CameraMode)}
          class="cursor-pointer rounded-[4px] px-2.5 py-1 text-[11px] font-medium transition-colors {cameraMode === opt.id
            ? 'bg-primary text-primary-foreground'
            : 'text-muted-foreground hover:text-foreground'}"
        >
          {opt.label}
        </button>
      {/each}
    </div>

    <button
      type="button"
      onclick={handleReset}
      title="Recenter camera on vessel"
      class="pointer-events-auto inline-flex cursor-pointer items-center gap-1 rounded-md border border-border bg-card/85 px-2.5 py-1.5 text-[11px] font-medium text-muted-foreground backdrop-blur-sm transition-colors hover:border-ring/60 hover:text-foreground"
    >
      <RotateCcw class="h-3 w-3" />
      <span>Reset</span>
    </button>
  </div>

  <!-- Offline / Space Center subtle centered badge (non-blocking so OrbitControls stay active) -->
  {#if !vessel}
    <div
      class="pointer-events-none absolute inset-0 flex items-center justify-center"
    >
      <div
        class="flex items-center gap-2 rounded-md border border-border bg-card/85 px-3.5 py-2 text-xs text-muted-foreground backdrop-blur-sm"
      >
        <span class="h-1.5 w-1.5 rounded-full bg-muted-foreground/50"></span>
        <span>Waiting for live flight telemetry</span>
      </div>
    </div>
  {/if}

  <!-- Bottom-left: quiet mono readout + subtle control hint -->
  <div
    class="pointer-events-none absolute bottom-3 left-3 flex flex-col gap-1 rounded-md border border-border/70 bg-card/75 px-2.5 py-1.5 backdrop-blur-sm"
  >
    <div class="tabular-mono flex flex-wrap items-center gap-x-2 text-[11px] text-foreground/90">
      <span>
        <span class="text-muted-foreground">ALT AGL</span>
        {vessel ? formatAlt(vessel.alt_agl_m) : "—"}
      </span>
      <span class="text-border">·</span>
      <span>
        <span class="text-muted-foreground">HDG</span>
        {vessel ? formatHeading(vessel.heading_deg) : "—"}
      </span>
      <span class="text-border">·</span>
      <span>
        <span class="text-muted-foreground">PIT</span>
        {vessel ? formatPitch(vessel.pitch_deg) : "—"}
      </span>
      <span class="text-border">·</span>
      <span>
        <span class="text-muted-foreground">TRAIL</span>
        {trail.length} PTS
      </span>
    </div>
    <div class="text-[10px] tracking-wide text-muted-foreground/80">
      LMB Orbit · RMB Pan · Scroll Zoom
    </div>
  </div>
</div>
