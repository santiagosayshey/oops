<script lang="ts">
  import { onMount } from 'svelte';
  import * as THREE from 'three';
  import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
  import { fetchMeshesBatch } from '../lib/api';
  import {
    AXIS_COLORS,
    formatMass,
    resolveControlAxisColor,
    roleColor,
  } from '../lib/theme';
  import type {
    ActiveDocument,
    AeroEngineOutput,
    AeroResult,
    AnimCategory,
    AnimControlState,
    CameraPreset,
    CameraRequest,
    CtrlHinge,
    GimbalHinge,
    LiveStickInput,
    MeshAnimation,
    MeshData,
    MeshSubmesh,
    PartAnimationInfo,
    PartAnimationsMap,
    StudioPart,
    ViewportOptions,
    ViewportStats,
    WindTunnelState,
  } from '../lib/types';

  interface Props {
    doc: ActiveDocument | null;
    visible?: boolean;
    selectedUid: string | null;
    hoveredUid: string | null;
    highlightedUids: string[];
    options: ViewportOptions;
    animState: AnimControlState;
    cameraRequest: CameraRequest | null;
    windTunnel?: WindTunnelState;
    aeroResult?: AeroResult | null;
    liveStick?: LiveStickInput;
    onSelect: (uid: string | null) => void;
    onHover: (uid: string | null) => void;
    onStatsChange?: (stats: ViewportStats) => void;
    onAnimationsReady?: (partAnimations: PartAnimationsMap) => void;
  }

  let {
    doc,
    visible = true,
    selectedUid,
    hoveredUid,
    highlightedUids,
    options,
    animState,
    cameraRequest,
    windTunnel,
    aeroResult = null,
    liveStick = { pitch: 0, roll: 0, yaw: 0 },
    onSelect,
    onHover,
    onStatsChange,
    onAnimationsReady,
  }: Props = $props();

  interface SubmeshRenderEntry {
    mesh: THREE.Mesh;
    edges: THREE.LineSegments;
    mat: THREE.MeshStandardMaterial;
    edgeMat: THREE.LineBasicMaterial;
    isCover: boolean;
    isShroud: boolean;
    isTruss: boolean;
    isProceduralFairing: boolean;
    baseColor: THREE.Color;
  }

  interface CtrlHingeRuntime {
    group: THREE.Group;
    axis: THREE.Vector3;
    chordFwdSign: number;
    currentRad: number;
  }

  interface GimbalHingeRuntime {
    group: THREE.Group;
    currentPitchRad: number;
    currentYawRad: number;
  }

  interface PartRenderEntry {
    part: StudioPart;
    group: THREE.Group;
    submeshes: SubmeshRenderEntry[];
    ctrlHinges: CtrlHingeRuntime[];
    gimbalHinges: GimbalHingeRuntime[];
    partQuat: THREE.Quaternion;
    partQuatInv: THREE.Quaternion;
  }

  interface HudMarkerCache {
    visible: boolean;
    sx10: number;
    sy10: number;
  }

  interface ArrowPoolItem {
    root: THREE.Group;
    shaft: THREE.Mesh;
    head: THREE.Mesh;
  }

  interface StreamlineSeed {
    uSpan: number;
    uLayer: number;
    phaseOffset: number;
  }

  interface AnimTrackRuntime {
    key: string;
    partUid: string;
    animId: string;
    category: AnimCategory;
    defaultT: number;
    currentU: number;
    targetU: number;
    meshes: Array<{ mesh: THREE.Mesh; samples: number[][] }>;
  }

  interface CameraAnimation {
    startMs: number;
    durationMs: number;
    fromPos: THREE.Vector3;
    toPos: THREE.Vector3;
    fromTarget: THREE.Vector3;
    toTarget: THREE.Vector3;
    fromHalfH: number;
    toHalfH: number;
  }

  let hostEl: HTMLDivElement | undefined = $state();
  let comLabelEl: HTMLDivElement | undefined = $state();
  let dryLabelEl: HTMLDivElement | undefined = $state();
  let colLabelEl: HTMLDivElement | undefined = $state();

  let loadingProgress = $state<{ loaded: number; total: number } | null>(null);
  let pointerTooltip = $state<{
    x: number;
    y: number;
    part: StudioPart;
  } | null>(null);

  // Imperative Three.js handles (not reactive)
  let renderer: THREE.WebGLRenderer | null = null;
  let scene: THREE.Scene | null = null;
  let perspCam: THREE.PerspectiveCamera | null = null;
  let orthoCam: THREE.OrthographicCamera | null = null;
  let activeCam: THREE.PerspectiveCamera | THREE.OrthographicCamera | null = null;
  let controls: OrbitControls | null = null;
  let attitudePivot: THREE.Group | null = null;
  let vehicleGroup: THREE.Group | null = null;
  let overlayGroup: THREE.Group | null = null;
  let vectorsGroup: THREE.Group | null = null;
  let streamlinesGroup: THREE.Group | null = null;
  let gridGroup: THREE.Group | null = null;

  let partEntries = new Map<string, PartRenderEntry>();
  let hingedCtrlEntries: PartRenderEntry[] = [];
  let hingedGimbalEntries: PartRenderEntry[] = [];
  let pickableMeshes: THREE.Mesh[] = [];
  let animTracks: AnimTrackRuntime[] = [];
  let vehicleGeometries: THREE.BufferGeometry[] = [];
  let vehicleMaterials: THREE.Material[] = [];
  let overlayDisposables: Array<THREE.BufferGeometry | THREE.Material> = [];
  let gridDisposables: Array<THREE.BufferGeometry | THREE.Material> = [];
  let wtDisposables: Array<THREE.BufferGeometry | THREE.Material> = [];

  // Wind tunnel pre-allocated 3D visuals (zero per-frame allocations)
  const STREAM_LAYERS = 3;
  const STREAM_SPANS = 10;
  const STREAM_COUNT = STREAM_LAYERS * STREAM_SPANS;
  const STREAM_SEGS = 28;
  let streamSeeds: StreamlineSeed[] = [];
  let streamGeo: THREE.BufferGeometry | null = null;
  let streamPosArr: Float32Array | null = null;
  let streamColArr: Float32Array | null = null;
  let streamPhase = 0;

  let surfaceLiftArrows = new Map<string, ArrowPoolItem>();
  let surfaceLiftArrowList: ArrowPoolItem[] = [];
  let engineThrustArrows = new Map<string, ArrowPoolItem>();
  let engineThrustArrowList: ArrowPoolItem[] = [];
  let dragArrow: ArrowPoolItem | null = null;

  // Smooth wind-tunnel attitude state
  let curPitchRad = 0;
  let curRollRad = 0;
  let curYawRad = 0;
  let attitudeOffsetActive = false;

  // Reusable math scratch objects for RAF loop
  const UP_Y = new THREE.Vector3(0, 1, 0);
  const wtFwd = new THREE.Vector3(0, 0, -1);
  const wtUp = new THREE.Vector3(0, 1, 0);
  const wtRight = new THREE.Vector3(1, 0, 0);
  const wtFlowDir = new THREE.Vector3(0, 0, 1);
  const wtFlowUp = new THREE.Vector3(0, 1, 0);
  const wtPivotPos = new THREE.Vector3();
  const wtPt = new THREE.Vector3();
  const wtPrevPt = new THREE.Vector3();
  const wtDir = new THREE.Vector3();
  const wtOrigin = new THREE.Vector3();
  const wtQPitch = new THREE.Quaternion();
  const wtQRoll = new THREE.Quaternion();
  const wtQYaw = new THREE.Quaternion();
  const wtQWorld = new THREE.Quaternion();
  const wtQLocal = new THREE.Quaternion();
  const wtColorA = new THREE.Color();
  const wtColorB = new THREE.Color();
  const wtHudWorld = new THREE.Vector3();
  const surfDeflMap = new Map<string, number>();
  const engGimbalMap = new Map<string, AeroEngineOutput>();
  let lastMappedAeroResult: AeroResult | null = null;
  const comHudCache: HudMarkerCache = { visible: false, sx10: NaN, sy10: NaN };
  const dryHudCache: HudMarkerCache = { visible: false, sx10: NaN, sy10: NaN };
  const colHudCache: HudMarkerCache = { visible: false, sx10: NaN, sy10: NaN };

  let craftBox = new THREE.Box3(
    new THREE.Vector3(-2, 0, -2),
    new THREE.Vector3(2, 3, 2),
  );
  let craftCenter = new THREE.Vector3(0, 1.5, 0);
  let craftRadius = 4.0;
  let comWetVec: THREE.Vector3 | null = null;
  let comDryVec: THREE.Vector3 | null = null;
  let colEstVec: THREE.Vector3 | null = null;
  let showDryMarker = false;

  let cameraAnim: CameraAnimation | null = null;
  let loadGeneration = 0;
  let currentOrtho = false;
  let rafId = 0;
  let lastFrameMs = 0;
  let viewportW = $state(1);
  let viewportH = $state(1);
  let mounted = $state(false);

  const ANIM_SPEED_PER_SEC = 1.8;

  const raycaster = new THREE.Raycaster();
  const pointerNdc = new THREE.Vector2();
  const projVec = new THREE.Vector3();
  const tmpBox = new THREE.Box3();
  const tmpVec = new THREE.Vector3();
  const tmpSize = new THREE.Vector3();
  const animP0 = new THREE.Vector3();
  const animP1 = new THREE.Vector3();
  const animQ0 = new THREE.Quaternion();
  const animQ1 = new THREE.Quaternion();
  const animS0 = new THREE.Vector3();
  const animS1 = new THREE.Vector3();

  let pointerDownX = 0;
  let pointerDownY = 0;
  let isPointerDown = false;
  let hasInternalParts = false;

  function disposeList(list: Array<THREE.BufferGeometry | THREE.Material>): void {
    for (const item of list) {
      item.dispose();
    }
    list.length = 0;
  }

  function clearGroup(
    group: THREE.Group | null,
    disposables: Array<THREE.BufferGeometry | THREE.Material>,
  ): void {
    if (group) {
      while (group.children.length > 0) {
        group.remove(group.children[0]);
      }
    }
    disposeList(disposables);
  }

  function resetAttitudeImmediate(): void {
    curPitchRad = 0;
    curRollRad = 0;
    curYawRad = 0;
    attitudeOffsetActive = false;
    if (attitudePivot) {
      attitudePivot.position.set(0, 0, 0);
      attitudePivot.quaternion.identity();
    }
    if (vehicleGroup) vehicleGroup.position.set(0, 0, 0);
    if (overlayGroup) overlayGroup.position.set(0, 0, 0);
    if (vectorsGroup) vectorsGroup.position.set(0, 0, 0);
  }

  function clearWindTunnelVisuals(): void {
    clearGroup(streamlinesGroup, []);
    clearGroup(vectorsGroup, []);
    disposeList(wtDisposables);
    streamGeo = null;
    streamPosArr = null;
    streamColArr = null;
    streamSeeds = [];
    surfaceLiftArrows.clear();
    surfaceLiftArrowList = [];
    engineThrustArrows.clear();
    engineThrustArrowList = [];
    surfDeflMap.clear();
    engGimbalMap.clear();
    lastMappedAeroResult = null;
    dragArrow = null;
    resetAttitudeImmediate();
  }

  function clearVehicle(): void {
    if (vehicleGroup) {
      while (vehicleGroup.children.length > 0) {
        vehicleGroup.remove(vehicleGroup.children[0]);
      }
    }
    disposeList(vehicleGeometries);
    disposeList(vehicleMaterials);
    partEntries.clear();
    hingedCtrlEntries = [];
    hingedGimbalEntries = [];
    pickableMeshes = [];
    animTracks = [];
    hasInternalParts = false;
    pointerTooltip = null;
  }

  function buildWindTunnelVisuals(activeDoc: ActiveDocument): void {
    clearWindTunnelVisuals();
    if (!streamlinesGroup || !vectorsGroup) return;

    // 1. Pre-allocated single-draw-call 3D streamlines buffer
    const seeds: StreamlineSeed[] = [];
    for (let li = 0; li < STREAM_LAYERS; li++) {
      const uLayer = (li / (STREAM_LAYERS - 1)) * 2 - 1;
      for (let si = 0; si < STREAM_SPANS; si++) {
        // Non-uniform span distribution: slightly denser near wingtips for crisp vortex helices
        const t = (si / (STREAM_SPANS - 1)) * 2 - 1;
        const uSpan = Math.sign(t) * Math.pow(Math.abs(t), 0.85);
        seeds.push({
          uSpan,
          uLayer,
          phaseOffset: (si * 0.61 + li * 1.17) * Math.PI,
        });
      }
    }
    streamSeeds = seeds;

    const vertCount = STREAM_COUNT * STREAM_SEGS * 2;
    const posArr = new Float32Array(vertCount * 3);
    const colArr = new Float32Array(vertCount * 3);
    const geo = new THREE.BufferGeometry();
    const posAttr = new THREE.BufferAttribute(posArr, 3);
    const colAttr = new THREE.BufferAttribute(colArr, 3);
    posAttr.setUsage(THREE.DynamicDrawUsage);
    colAttr.setUsage(THREE.DynamicDrawUsage);
    geo.setAttribute('position', posAttr);
    geo.setAttribute('color', colAttr);

    const mat = new THREE.LineBasicMaterial({
      vertexColors: true,
      transparent: true,
      opacity: 0.85,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    const lines = new THREE.LineSegments(geo, mat);
    lines.frustumCulled = false;
    lines.renderOrder = 910;
    streamlinesGroup.add(lines);
    wtDisposables.push(geo, mat);
    streamGeo = geo;
    streamPosArr = posArr;
    streamColArr = colArr;
    streamlinesGroup.visible = false;

    // 2. Pre-allocated 3D Aero Force Vector Arrows (shared geometries & materials)
    const shaftGeo = new THREE.CylinderGeometry(0.032, 0.032, 1, 8);
    shaftGeo.translate(0, 0.5, 0);
    const headGeo = new THREE.ConeGeometry(0.095, 0.28, 10);
    headGeo.translate(0, 0.14, 0);

    const liftMat = new THREE.MeshBasicMaterial({
      color: 0x9ece6a,
      transparent: true,
      opacity: 0.92,
      depthTest: false,
      depthWrite: false,
    });
    const dragMat = new THREE.MeshBasicMaterial({
      color: 0xf7768e,
      transparent: true,
      opacity: 0.95,
      depthTest: false,
      depthWrite: false,
    });
    const thrustMat = new THREE.MeshBasicMaterial({
      color: 0x7dcfff,
      transparent: true,
      opacity: 0.95,
      depthTest: false,
      depthWrite: false,
    });
    wtDisposables.push(shaftGeo, headGeo, liftMat, dragMat, thrustMat);

    const createArrow = (material: THREE.MeshBasicMaterial): ArrowPoolItem => {
      const root = new THREE.Group();
      root.visible = false;
      const shaft = new THREE.Mesh(shaftGeo, material);
      shaft.renderOrder = 950;
      const head = new THREE.Mesh(headGeo, material);
      head.renderOrder = 951;
      root.add(shaft, head);
      vectorsGroup!.add(root);
      return { root, shaft, head };
    };

    const am = activeDoc.aero_model;
    if (am) {
      for (const s of am.surfaces) {
        const arrow = createArrow(liftMat);
        surfaceLiftArrows.set(s.uid, arrow);
        surfaceLiftArrowList.push(arrow);
      }
      for (const e of am.engines) {
        const arrow = createArrow(thrustMat);
        engineThrustArrows.set(e.uid, arrow);
        engineThrustArrowList.push(arrow);
      }
    }
    dragArrow = createArrow(dragMat);
    vectorsGroup.visible = false;
  }

  function placeVectorArrow(
    item: ArrowPoolItem,
    ox: number,
    oy: number,
    oz: number,
    vx: number,
    vy: number,
    vz: number,
    knRef: number,
    maxLen: number,
    thicknessScale: number,
  ): void {
    const mag = Math.hypot(vx, vy, vz);
    if (mag < 0.05) {
      item.root.visible = false;
      return;
    }
    const normMag = Math.log1p((mag / Math.max(1, knRef)) * 3.5);
    const len = Math.max(craftRadius * 0.14, Math.min(maxLen, normMag * craftRadius * 0.45));
    const headLen = Math.min(len * 0.45, 0.28 * thicknessScale);
    const shaftLen = Math.max(0.02, len - headLen);

    wtDir.set(vx / mag, vy / mag, vz / mag);
    item.root.position.set(ox, oy, oz);
    item.root.quaternion.setFromUnitVectors(UP_Y, wtDir);
    item.shaft.scale.set(thicknessScale, shaftLen, thicknessScale);
    item.head.position.set(0, shaftLen, 0);
    item.head.scale.set(thicknessScale, headLen / 0.28, thicknessScale);
    item.root.visible = true;
  }

  function updateWindTunnelFrame(dt: number): void {
    const wt = windTunnel;
    const active = Boolean(wt?.enabled && doc?.aero_model);
    const res = active ? aeroResult : null;
    const am = doc?.aero_model;

    if (am) {
      wtFwd.set(am.forward_axis[0], am.forward_axis[1], am.forward_axis[2]);
      wtUp.set(am.up_axis[0], am.up_axis[1], am.up_axis[2]);
      wtRight.set(am.right_axis[0], am.right_axis[1], am.right_axis[2]);
    } else if (doc?.mode === 'vab') {
      wtFwd.set(0, 1, 0);
      wtUp.set(0, 0, 1);
      wtRight.set(1, 0, 0);
    } else {
      wtFwd.set(0, 0, -1);
      wtUp.set(0, 1, 0);
      wtRight.set(1, 0, 0);
    }

    // 1. Grid visibility (hide static runway/pad grid when airborne > 50 m in Wind Tunnel)
    if (gridGroup) {
      gridGroup.visible = options.grid && (!active || (wt?.altitudeM ?? 0) <= 50);
    }

    // 2. Smoothly actuate control-surface hinges & engine gimbal nozzles
    const hingeAlpha = dt > 0 ? 1 - Math.exp(-16 * dt) : 1;

    if (res !== lastMappedAeroResult) {
      lastMappedAeroResult = res;
      surfDeflMap.clear();
      engGimbalMap.clear();
      if (res) {
        for (let i = 0; i < res.surfaceOutputs.length; i++) {
          const so = res.surfaceOutputs[i];
          surfDeflMap.set(so.uid, so.deflectionDeg);
        }
        for (let i = 0; i < res.engineOutputs.length; i++) {
          const eo = res.engineOutputs[i];
          engGimbalMap.set(eo.uid, eo);
        }
      }
    }

    if (hingedCtrlEntries.length > 0) {
      for (let i = 0; i < hingedCtrlEntries.length; i++) {
        const entry = hingedCtrlEntries[i];
        const targetDeg = active ? (surfDeflMap.get(entry.part.uid) ?? 0) : 0;
        const targetRadBase = THREE.MathUtils.degToRad(targetDeg);
        for (let j = 0; j < entry.ctrlHinges.length; j++) {
          const h = entry.ctrlHinges[j];
          const targetRad = targetRadBase * h.chordFwdSign;
          const diff = targetRad - h.currentRad;
          if (Math.abs(diff) > 1e-4) {
            h.currentRad += diff * hingeAlpha;
            h.group.quaternion.setFromAxisAngle(h.axis, h.currentRad);
          } else if (targetRad === 0 && h.currentRad !== 0) {
            h.currentRad = 0;
            h.group.quaternion.identity();
          }
        }
      }
    }

    if (hingedGimbalEntries.length > 0) {
      for (let i = 0; i < hingedGimbalEntries.length; i++) {
        const entry = hingedGimbalEntries[i];
        const g = active ? engGimbalMap.get(entry.part.uid) : undefined;
        const tPitch = g ? THREE.MathUtils.degToRad(g.gimbalPitchDeg) : 0;
        const tYaw = g ? THREE.MathUtils.degToRad(g.gimbalYawDeg) : 0;
        for (let j = 0; j < entry.gimbalHinges.length; j++) {
          const h = entry.gimbalHinges[j];
          const dp = tPitch - h.currentPitchRad;
          const dy = tYaw - h.currentYawRad;
          if (Math.abs(dp) > 1e-4 || Math.abs(dy) > 1e-4) {
            h.currentPitchRad += dp * hingeAlpha;
            h.currentYawRad += dy * hingeAlpha;
            // World-space gimbal rotation conjugated into part-local space
            // (live armSign is already baked into gimbalPitchDeg/gimbalYawDeg in aero.ts)
            wtQPitch.setFromAxisAngle(wtRight, -h.currentPitchRad);
            wtQYaw.setFromAxisAngle(wtUp, h.currentYawRad);
            wtQWorld.copy(wtQYaw).multiply(wtQPitch);
            wtQLocal.copy(entry.partQuatInv).multiply(wtQWorld).multiply(entry.partQuat);
            h.group.quaternion.copy(wtQLocal);
          } else if (tPitch === 0 && tYaw === 0 && (h.currentPitchRad !== 0 || h.currentYawRad !== 0)) {
            h.currentPitchRad = 0;
            h.currentYawRad = 0;
            h.group.quaternion.identity();
          }
        }
      }
    }

    // 3. Dynamic craft attitude response (pivoting smoothly around live CoM)
    const wantDynamic = Boolean(active && wt?.dynamicAttitude && attitudePivot);
    const pitchNorm = res ? Math.max(0.25, Math.min(1.45, res.pitchAccelDegS2 / 90)) : 0.7;
    const rollNorm = res ? Math.max(0.25, Math.min(1.45, res.rollAccelDegS2 / 140)) : 0.7;
    const yawNorm = res ? Math.max(0.25, Math.min(1.45, res.yawAccelDegS2 / 60)) : 0.7;

    const targetPitch = wantDynamic
      ? THREE.MathUtils.degToRad((wt?.aoaDeg ?? 0) + liveStick.pitch * 12 * pitchNorm)
      : 0;
    const targetRoll = wantDynamic
      ? THREE.MathUtils.degToRad(liveStick.roll * 26 * rollNorm)
      : 0;
    const targetYaw = wantDynamic
      ? THREE.MathUtils.degToRad(liveStick.yaw * 14 * yawNorm)
      : 0;

    const pRate = wantDynamic ? 5.5 + 6.5 * pitchNorm : 9.0;
    const rRate = wantDynamic ? 5.5 + 7.5 * rollNorm : 9.0;
    const yRate = wantDynamic ? 5.5 + 6.0 * yawNorm : 9.0;

    if (dt > 0) {
      curPitchRad += (targetPitch - curPitchRad) * (1 - Math.exp(-pRate * dt));
      curRollRad += (targetRoll - curRollRad) * (1 - Math.exp(-rRate * dt));
      curYawRad += (targetYaw - curYawRad) * (1 - Math.exp(-yRate * dt));
    }

    const hasAttitude =
      wantDynamic ||
      Math.abs(curPitchRad) > 1e-4 ||
      Math.abs(curRollRad) > 1e-4 ||
      Math.abs(curYawRad) > 1e-4;

    if (attitudePivot && vehicleGroup && overlayGroup && vectorsGroup) {
      if (hasAttitude) {
        if (res) {
          wtPivotPos.set(res.com[0], res.com[1], res.com[2]);
        } else if (!attitudeOffsetActive) {
          if (comWetVec) {
            wtPivotPos.copy(comWetVec);
          } else {
            wtPivotPos.copy(craftCenter);
          }
        }
        attitudePivot.position.copy(wtPivotPos);
        vehicleGroup.position.set(-wtPivotPos.x, -wtPivotPos.y, -wtPivotPos.z);
        overlayGroup.position.set(-wtPivotPos.x, -wtPivotPos.y, -wtPivotPos.z);
        vectorsGroup.position.set(-wtPivotPos.x, -wtPivotPos.y, -wtPivotPos.z);
        attitudeOffsetActive = true;

        wtQYaw.setFromAxisAngle(wtUp, -curYawRad);
        wtQPitch.setFromAxisAngle(wtRight, curPitchRad);
        wtQRoll.setFromAxisAngle(wtFwd, curRollRad);
        attitudePivot.quaternion.copy(wtQYaw).multiply(wtQPitch).multiply(wtQRoll);
      } else if (attitudeOffsetActive) {
        resetAttitudeImmediate();
      }
    }

    // 4. 3D Aero Force Vectors (aircraft-frame children of vectorsGroup)
    if (vectorsGroup) {
      const showVecs = Boolean(active && wt?.showVectors && res);
      vectorsGroup.visible = showVecs;
      if (showVecs && res) {
        const thick = Math.max(0.6, Math.min(2.2, craftRadius * 0.2));
        const maxLen = Math.max(2.2, craftRadius * 1.15);
        const surfRefKn = Math.max(10, res.weightKn * 0.25);

        for (let i = 0; i < surfaceLiftArrowList.length; i++) {
          surfaceLiftArrowList[i].root.visible = false;
        }
        for (let i = 0; i < res.surfaceOutputs.length; i++) {
          const so = res.surfaceOutputs[i];
          const arrow = surfaceLiftArrows.get(so.uid);
          if (!arrow) continue;
          placeVectorArrow(
            arrow,
            so.pos[0],
            so.pos[1],
            so.pos[2],
            so.liftVec[0],
            so.liftVec[1],
            so.liftVec[2],
            surfRefKn,
            maxLen,
            thick,
          );
        }

        for (let i = 0; i < engineThrustArrowList.length; i++) {
          engineThrustArrowList[i].root.visible = false;
        }
        for (let i = 0; i < res.engineOutputs.length; i++) {
          const eo = res.engineOutputs[i];
          const arrow = engineThrustArrows.get(eo.uid);
          if (!arrow) continue;
          placeVectorArrow(
            arrow,
            eo.pos[0],
            eo.pos[1],
            eo.pos[2],
            eo.thrustVec[0],
            eo.thrustVec[1],
            eo.thrustVec[2],
            Math.max(15, res.weightKn * 0.4),
            maxLen * 1.1,
            thick * 1.15,
          );
        }

        if (dragArrow) {
          const aoaRad = THREE.MathUtils.degToRad(wt!.aoaDeg);
          const ca = Math.cos(aoaRad);
          const sa = Math.sin(aoaRad);
          // Drag direction = -v_craft = -cos(aoa)*fwd + sin(aoa)*up
          const dx = (-wtFwd.x * ca + wtUp.x * sa) * res.totalDragKn;
          const dy = (-wtFwd.y * ca + wtUp.y * sa) * res.totalDragKn;
          const dz = (-wtFwd.z * ca + wtUp.z * sa) * res.totalDragKn;
          placeVectorArrow(
            dragArrow,
            res.com[0],
            res.com[1],
            res.com[2],
            dx,
            dy,
            dz,
            Math.max(15, res.weightKn * 0.4),
            maxLen * 1.1,
            thick * 1.25,
          );
        }
      }
    }

    // 5. Animated 3D Streamlines (wing downwash + wingtip vortices + luminous pulse)
    if (streamlinesGroup && streamGeo && streamPosArr && streamColArr) {
      const showFlow = Boolean(active && wt?.showStreamlines && res && res.atmo.inAtmosphere);
      streamlinesGroup.visible = showFlow;
      if (showFlow && res && wt) {
        const spd = Math.max(10, wt.speedMs);
        streamPhase = (streamPhase + dt * (2.6 + (spd / 160) * 6.5)) % (Math.PI * 200);

        // Determine craft span, height, and length along craft axes
        craftBox.getSize(tmpSize);
        const spanHalf = Math.max(
          1.4,
          0.52 *
            (Math.abs(wtRight.x) * tmpSize.x +
              Math.abs(wtRight.y) * tmpSize.y +
              Math.abs(wtRight.z) * tmpSize.z),
        );
        const heightHalf = Math.max(
          0.8,
          0.45 *
            (Math.abs(wtUp.x) * tmpSize.x +
              Math.abs(wtUp.y) * tmpSize.y +
              Math.abs(wtUp.z) * tmpSize.z),
        );
        const lenHalf = Math.max(
          2.2,
          0.55 *
            (Math.abs(wtFwd.x) * tmpSize.x +
              Math.abs(wtFwd.y) * tmpSize.y +
              Math.abs(wtFwd.z) * tmpSize.z),
        );

        // Flow basis: when dynamicAttitude is ON, aircraft already pitches by aoaDeg so freestream is horizontal (-fwd).
        // When dynamicAttitude is OFF, freestream tilts upward by +aoaDeg to match relative wind (-v_craft).
        if (wt.dynamicAttitude) {
          wtFlowDir.copy(wtFwd).negate();
          wtFlowUp.copy(wtUp);
        } else {
          const aoaRad = THREE.MathUtils.degToRad(wt.aoaDeg);
          const ca = Math.cos(aoaRad);
          const sa = Math.sin(aoaRad);
          wtFlowDir
            .set(
              -wtFwd.x * ca + wtUp.x * sa,
              -wtFwd.y * ca + wtUp.y * sa,
              -wtFwd.z * ca + wtUp.z * sa,
            )
            .normalize();
          wtFlowUp
            .set(
              wtFwd.x * sa + wtUp.x * ca,
              wtFwd.y * sa + wtUp.y * ca,
              wtFwd.z * sa + wtUp.z * ca,
            )
            .normalize();
        }

        const liftRatio = Math.max(
          -1.4,
          Math.min(2.2, res.totalLiftKn / Math.max(1, res.weightKn)),
        );
        const isStalled =
          wt.aoaDeg > 20 || (res.stallSpeedMs != null && wt.speedMs < res.stallSpeedMs);
        const liftIntensity = Math.min(1, Math.max(0, Math.abs(liftRatio) * 0.65));

        wtOrigin.set(res.com[0], res.com[1], res.com[2]);
        const startS = -lenHalf * 1.45;
        const endS = lenHalf * 2.25;
        const totalS = endS - startS;

        let pIdx = 0;
        let cIdx = 0;
        for (let li = 0; li < streamSeeds.length; li++) {
          const seed = streamSeeds[li];
          const baseRight = seed.uSpan * spanHalf * 1.06;
          const baseUp = seed.uLayer * heightHalf * 0.85;
          const absSpan = Math.abs(seed.uSpan);
          const spanSign = seed.uSpan >= 0 ? 1 : -1;
          const tipFactor = Math.max(0, (absSpan - 0.6) / 0.4);
          const downwashSpanWeight = Math.max(0.2, 1.0 - 0.65 * absSpan * absSpan);

          for (let si = 0; si <= STREAM_SEGS; si++) {
            const u = si / STREAM_SEGS;
            const s = startS + u * totalS;
            const sNorm = s / lenHalf; // roughly -1.45 upstream -> 0 at craft -> +2.25 downstream

            // Smooth vertical arch over the craft fuselage/wing
            const overWing = Math.exp(-sNorm * sNorm * 2.2);
            const archUp =
              overWing *
              (seed.uLayer >= 0 ? 0.36 : -0.14) *
              heightHalf *
              (1 - 0.45 * absSpan);

            // Trailing-edge downwash proportional to lift
            const aftMask = sNorm > -0.1 ? 1 - Math.exp(-Math.max(0, sNorm + 0.1) * 1.65) : 0;
            const downwash =
              -aftMask *
              Math.max(0, sNorm + 0.1) *
              0.24 *
              lenHalf *
              liftRatio *
              downwashSpanWeight;

            // Wingtip vortex helix on outer streamlines downstream when generating lift
            let vortexRight = 0;
            let vortexUp = 0;
            if (tipFactor > 0.01 && sNorm > 0.12 && Math.abs(liftRatio) > 0.08) {
              const aftDist = sNorm - 0.12;
              const vRadius =
                Math.min(0.85, aftDist * 0.36) *
                tipFactor *
                Math.min(1.4, Math.abs(liftRatio)) *
                Math.max(0.45, spanHalf * 0.18);
              const theta = aftDist * 4.4 * (liftRatio >= 0 ? 1 : -1) - streamPhase * 0.35;
              // Right wingtip curls counter-clockwise looking from behind; left curls clockwise
              vortexRight = -spanSign * Math.sin(theta) * vRadius;
              vortexUp = (Math.cos(theta) - 1) * vRadius * 0.72;
            }

            const offR = baseRight + vortexRight;
            const offU = baseUp + archUp + downwash + vortexUp;

            wtPt.set(
              wtOrigin.x + wtFlowDir.x * s + wtRight.x * offR + wtFlowUp.x * offU,
              wtOrigin.y + wtFlowDir.y * s + wtRight.y * offR + wtFlowUp.y * offU,
              wtOrigin.z + wtFlowDir.z * s + wtRight.z * offR + wtFlowUp.z * offU,
            );

            // Vertex color: cool cyan freestream -> vibrant green high lift -> amber/red stall
            const edgeFade = Math.sin(u * Math.PI);
            const wave = 0.5 + 0.5 * Math.sin(u * 14.0 - streamPhase + seed.phaseOffset);
            const pulse = (0.22 + 0.78 * wave * wave * wave) * Math.pow(edgeFade, 0.45);

            // Freestream cyan (#7dcfff)
            let cr = 0.49;
            let cg = 0.81;
            let cb = 1.0;

            if (isStalled && sNorm > -0.35 && sNorm < 1.2) {
              const stMix = Math.exp(-Math.pow((sNorm - 0.25) / 0.75, 2)) * 0.85;
              wtColorA.setRGB(cr, cg, cb);
              wtColorB.setHex(wt.aoaDeg > 22 ? 0xf7768e : 0xe0af68);
              wtColorA.lerp(wtColorB, stMix);
              cr = wtColorA.r;
              cg = wtColorA.g;
              cb = wtColorA.b;
            } else if (liftIntensity > 0.08 && sNorm > -0.35 && sNorm < 1.05) {
              const lMix = Math.exp(-Math.pow((sNorm - 0.15) / 0.65, 2)) * liftIntensity * 0.82;
              wtColorA.setRGB(cr, cg, cb);
              wtColorB.setHex(0x9ece6a);
              wtColorA.lerp(wtColorB, lMix);
              cr = wtColorA.r;
              cg = wtColorA.g;
              cb = wtColorA.b;
            }

            if (si > 0) {
              streamPosArr[pIdx++] = wtPrevPt.x;
              streamPosArr[pIdx++] = wtPrevPt.y;
              streamPosArr[pIdx++] = wtPrevPt.z;
              streamPosArr[pIdx++] = wtPt.x;
              streamPosArr[pIdx++] = wtPt.y;
              streamPosArr[pIdx++] = wtPt.z;

              const prevPulse = Math.max(0.08, pulse * 0.86);
              streamColArr[cIdx++] = cr * prevPulse;
              streamColArr[cIdx++] = cg * prevPulse;
              streamColArr[cIdx++] = cb * prevPulse;
              streamColArr[cIdx++] = cr * pulse;
              streamColArr[cIdx++] = cg * pulse;
              streamColArr[cIdx++] = cb * pulse;
            }
            wtPrevPt.copy(wtPt);
          }
        }

        const posAttr = streamGeo.getAttribute('position') as THREE.BufferAttribute;
        const colAttr = streamGeo.getAttribute('color') as THREE.BufferAttribute;
        posAttr.needsUpdate = true;
        colAttr.needsUpdate = true;
      }
    }
  }

  function clamp01(v: number): number {
    return !Number.isFinite(v) || v <= 0 ? 0 : v >= 1 ? 1 : v;
  }

  function getSubmeshTokensLower(name: string, path?: string): string[] {
    const tokens = new Set<string>();
    const n = name.trim().toLowerCase();
    if (n) tokens.add(n);
    if (path) {
      for (const seg of path.split('/')) {
        const s = seg.trim().toLowerCase();
        if (s) tokens.add(s);
      }
    }
    return Array.from(tokens);
  }

  function isSubmeshVisibleForPart(
    tokensLower: string[],
    isShroud: boolean,
    isTruss: boolean,
    defaultVisible: boolean,
    part: StudioPart,
    hiddenSet: Set<string>,
    visibleSet: Set<string>,
  ): boolean {
    if (hiddenSet.size > 0 && tokensLower.some((t) => hiddenSet.has(t))) {
      return false;
    }
    if (isShroud) {
      return Boolean(part.show_shroud);
    }
    if (isTruss) {
      return Boolean(part.show_truss);
    }
    if (visibleSet.size > 0 && tokensLower.some((t) => visibleSet.has(t))) {
      return true;
    }
    return defaultVisible;
  }

  function applyTrsTuple(mesh: THREE.Mesh, trs: number[]): void {
    if (trs.length < 10) return;
    mesh.position.set(trs[0], trs[1], trs[2]);
    mesh.quaternion.set(trs[3], trs[4], trs[5], trs[6]);
    mesh.scale.set(trs[7], trs[8], trs[9]);
  }

  function applySampleTransform(mesh: THREE.Mesh, samples: number[][], uRaw: number): void {
    const n = samples.length;
    if (n === 0) return;
    const u = clamp01(uRaw);
    if (n === 1 || u <= 0) {
      applyTrsTuple(mesh, samples[0]);
      return;
    }
    if (u >= 1) {
      applyTrsTuple(mesh, samples[n - 1]);
      return;
    }
    const f = u * (n - 1);
    const i0 = Math.floor(f);
    const i1 = Math.min(n - 1, i0 + 1);
    const alpha = f - i0;
    const s0 = samples[i0];
    const s1 = samples[i1];
    if (!s0 || !s1 || s0.length < 10 || s1.length < 10) return;

    animP0.set(s0[0], s0[1], s0[2]);
    animP1.set(s1[0], s1[1], s1[2]);
    mesh.position.lerpVectors(animP0, animP1, alpha);

    animQ0.set(s0[3], s0[4], s0[5], s0[6]);
    animQ1.set(s1[3], s1[4], s1[5], s1[6]);
    mesh.quaternion.copy(animQ0).slerp(animQ1, alpha);

    animS0.set(s0[7], s0[8], s0[9]);
    animS1.set(s1[7], s1[8], s1[9]);
    mesh.scale.lerpVectors(animS0, animS1, alpha);
  }

  function syncAnimationTargets(state: AnimControlState): void {
    for (const track of animTracks) {
      const override = state.partOverrides[track.key];
      if (override !== undefined) {
        track.targetU = clamp01(override.target);
        if (override.instant) {
          track.currentU = track.targetU;
          for (const item of track.meshes) {
            applySampleTransform(item.mesh, item.samples, track.currentU);
          }
        }
      } else {
        const catTarget = state.categoryTargets[track.category];
        track.targetU = catTarget !== undefined ? clamp01(catTarget) : track.defaultT;
      }
    }
  }

  function updateOrthoFrustum(halfH: number): void {
    if (!orthoCam) return;
    const aspect = Math.max(0.1, viewportW / Math.max(1, viewportH));
    orthoCam.left = -halfH * aspect;
    orthoCam.right = halfH * aspect;
    orthoCam.top = halfH;
    orthoCam.bottom = -halfH;
    orthoCam.updateProjectionMatrix();
  }

  function getCurrentHalfHeight(): number {
    if (!activeCam || !controls) return 5;
    if (activeCam instanceof THREE.OrthographicCamera) {
      return Math.max(0.2, (activeCam.top - activeCam.bottom) / (2 * activeCam.zoom));
    }
    const dist = Math.max(0.3, activeCam.position.distanceTo(controls.target));
    return dist * Math.tan(THREE.MathUtils.degToRad(activeCam.fov * 0.5));
  }

  function syncViewportSize(): void {
    if (!hostEl || !renderer || !perspCam || !orthoCam) return;
    const w = hostEl.clientWidth;
    const h = hostEl.clientHeight;
    if (w <= 0 || h <= 0) return;
    if (w === viewportW && h === viewportH) return;
    viewportW = w;
    viewportH = h;
    renderer.setSize(viewportW, viewportH, false);
    perspCam.aspect = viewportW / viewportH;
    perspCam.updateProjectionMatrix();
    const halfH = (orthoCam.top - orthoCam.bottom) * 0.5;
    updateOrthoFrustum(halfH > 0.01 ? halfH : 6);
  }

  function syncCameraMode(wantOrtho: boolean): void {
    cameraAnim = null;
    if (!perspCam || !orthoCam || !controls || !activeCam) return;
    if (wantOrtho === currentOrtho) return;

    const target = controls.target.clone();
    const dir = activeCam.position.clone().sub(target);
    const dist = Math.max(0.5, dir.length());
    dir.normalize();

    if (wantOrtho) {
      const halfH = dist * Math.tan(THREE.MathUtils.degToRad(perspCam.fov * 0.5));
      orthoCam.zoom = 1;
      updateOrthoFrustum(halfH);
      orthoCam.position.copy(target).addScaledVector(dir, Math.max(dist, craftRadius * 3.5));
      orthoCam.up.set(0, 1, 0);
      orthoCam.lookAt(target);
      activeCam = orthoCam;
    } else {
      const halfH = Math.max(0.2, (orthoCam.top - orthoCam.bottom) / (2 * orthoCam.zoom));
      const newDist = Math.max(0.5, halfH / Math.tan(THREE.MathUtils.degToRad(perspCam.fov * 0.5)));
      perspCam.position.copy(target).addScaledVector(dir, newDist);
      perspCam.up.set(0, 1, 0);
      perspCam.lookAt(target);
      perspCam.updateProjectionMatrix();
      activeCam = perspCam;
    }

    controls.object = activeCam;
    controls.target.copy(target);
    controls.update();
    currentOrtho = wantOrtho;
  }

  function animateCameraTo(
    toTarget: THREE.Vector3,
    direction: THREE.Vector3,
    fitRadius: number,
    instant = false,
  ): void {
    if (!activeCam || !perspCam || !orthoCam || !controls) return;
    const dir = direction.clone().normalize();
    const fovRad = THREE.MathUtils.degToRad(perspCam.fov);
    const aspect = Math.max(0.4, viewportW / Math.max(1, viewportH));
    const effFov = aspect < 1 ? 2 * Math.atan(Math.tan(fovRad * 0.5) * aspect) : fovRad;
    const dist = Math.max(1.4, (fitRadius / Math.sin(effFov * 0.5)) * 1.18);
    const toHalfH = Math.max(0.8, (aspect < 1 ? fitRadius / aspect : fitRadius) * 1.25);

    const posDist = currentOrtho ? Math.max(dist, craftRadius * 3.5) : dist;
    const toPos = toTarget.clone().addScaledVector(dir, posDist);

    if (instant) {
      cameraAnim = null;
      controls.target.copy(toTarget);
      activeCam.position.copy(toPos);
      if (activeCam instanceof THREE.OrthographicCamera) {
        activeCam.zoom = 1;
        updateOrthoFrustum(toHalfH);
      }
      activeCam.lookAt(toTarget);
      controls.update();
      return;
    }

    cameraAnim = {
      startMs: performance.now(),
      durationMs: 300,
      fromPos: activeCam.position.clone(),
      toPos,
      fromTarget: controls.target.clone(),
      toTarget: toTarget.clone(),
      fromHalfH: getCurrentHalfHeight(),
      toHalfH,
    };
  }

  function applyPreset(preset: CameraPreset, uid?: string | null, instant = false): void {
    const mode = doc?.mode ?? 'sph';

    if (preset === 'part') {
      const targetUid = uid ?? selectedUid;
      if (targetUid && partEntries.has(targetUid)) {
        const entry = partEntries.get(targetUid)!;
        tmpBox.setFromObject(entry.group);
        if (!tmpBox.isEmpty()) {
          const center = tmpBox.getCenter(new THREE.Vector3());
          const sphere = tmpBox.getBoundingSphere(new THREE.Sphere());
          const radius = Math.max(0.6, sphere.radius * 1.6);
          const dir =
            activeCam && controls
              ? activeCam.position.clone().sub(controls.target).normalize()
              : new THREE.Vector3(0.7, 0.45, -0.7).normalize();
          if (dir.lengthSq() < 0.001) dir.set(0.7, 0.45, -0.7).normalize();
          animateCameraTo(center, dir, radius, instant);
          return;
        }
      }
      // Fallback to CoM if no part is selected
      preset = 'com';
    }

    if (preset === 'com') {
      const center = comWetVec ? comWetVec.clone() : craftCenter.clone();
      const dir =
        activeCam && controls
          ? activeCam.position.clone().sub(controls.target).normalize()
          : new THREE.Vector3(0.75, 0.4, -0.75).normalize();
      if (dir.lengthSq() < 0.001) dir.set(0.75, 0.4, -0.75).normalize();
      animateCameraTo(center, dir, Math.max(1.8, craftRadius * 0.65), instant);
      return;
    }

    let dir: THREE.Vector3;
    if (mode === 'sph') {
      switch (preset) {
        case 'iso':
          dir = new THREE.Vector3(0.74, 0.42, -0.78);
          break;
        case 'top':
          dir = new THREE.Vector3(0.0, 1.0, 0.001);
          break;
        case 'bottom':
          dir = new THREE.Vector3(0.0, -1.0, 0.001);
          break;
        case 'side':
          dir = new THREE.Vector3(1.0, 0.03, 0.0);
          break;
        case 'front':
          dir = new THREE.Vector3(0.0, 0.05, -1.0);
          break;
        case 'rear':
          dir = new THREE.Vector3(0.0, 0.05, 1.0);
          break;
      }
    } else {
      switch (preset) {
        case 'iso':
          dir = new THREE.Vector3(0.78, 0.34, 0.78);
          break;
        case 'top':
          dir = new THREE.Vector3(0.0, 1.0, 0.001);
          break;
        case 'bottom':
          dir = new THREE.Vector3(0.0, -1.0, 0.001);
          break;
        case 'side':
          dir = new THREE.Vector3(1.0, 0.0, 0.0);
          break;
        case 'front':
          dir = new THREE.Vector3(0.0, 0.0, 1.0);
          break;
        case 'rear':
          dir = new THREE.Vector3(0.0, 0.0, -1.0);
          break;
      }
    }

    animateCameraTo(craftCenter, dir, craftRadius, instant);
  }

  function buildGrid(mode: 'sph' | 'vab'): void {
    clearGroup(gridGroup, gridDisposables);
    if (!gridGroup) return;

    craftBox.getSize(tmpSize);
    const span = Math.max(tmpSize.x, tmpSize.z, 6);
    const gridSize = Math.min(120, Math.max(16, Math.ceil((span * 2.2) / 4) * 4));
    const divisions = Math.max(16, Math.round(gridSize));
    const datumY = Number.isFinite(craftBox.min.y) ? craftBox.min.y - 0.01 : 0;

    const grid = new THREE.GridHelper(gridSize, divisions, 0x3b4261, 0x202436);
    grid.position.set(craftCenter.x, datumY, craftCenter.z);
    if (Array.isArray(grid.material)) {
      for (const m of grid.material) {
        m.transparent = true;
        m.opacity = 0.65;
        gridDisposables.push(m);
      }
    } else {
      grid.material.transparent = true;
      grid.material.opacity = 0.65;
      gridDisposables.push(grid.material);
    }
    gridDisposables.push(grid.geometry);
    gridGroup.add(grid);

    // Subtle nose-forward datum axis line in SPH (-Z direction)
    if (mode === 'sph') {
      const noseGeo = new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(craftCenter.x, datumY + 0.005, craftCenter.z),
        new THREE.Vector3(craftCenter.x, datumY + 0.005, craftBox.min.z - 2.2),
      ]);
      const noseMat = new THREE.LineBasicMaterial({
        color: 0x7aa2f7,
        transparent: true,
        opacity: 0.5,
      });
      const noseLine = new THREE.Line(noseGeo, noseMat);
      gridDisposables.push(noseGeo, noseMat);
      gridGroup.add(noseLine);
    }

    gridGroup.visible = options.grid;
  }

  function buildComColOverlays(activeDoc: ActiveDocument): void {
    clearGroup(overlayGroup, overlayDisposables);
    comWetVec = null;
    comDryVec = null;
    colEstVec = null;
    showDryMarker = false;

    if (!overlayGroup) return;

    const m = activeDoc.metrics;
    const markerScale = Math.max(0.14, Math.min(0.45, craftRadius * 0.048));

    // Wet CoM marker: yellow core + black equatorial/meridian rings + 3-axis crosshair
    if (m.com_wet) {
      comWetVec = new THREE.Vector3(m.com_wet[0], m.com_wet[1], m.com_wet[2]);
      const comGroup = new THREE.Group();
      comGroup.position.copy(comWetVec);

      const coreGeo = new THREE.SphereGeometry(markerScale, 20, 16);
      const coreMat = new THREE.MeshBasicMaterial({
        color: 0xe0af68,
        depthTest: false,
        depthWrite: false,
      });
      const core = new THREE.Mesh(coreGeo, coreMat);
      core.renderOrder = 999;
      comGroup.add(core);
      overlayDisposables.push(coreGeo, coreMat);

      const ringGeo = new THREE.TorusGeometry(markerScale * 1.04, markerScale * 0.14, 8, 28);
      const ringMat = new THREE.MeshBasicMaterial({
        color: 0x15161e,
        depthTest: false,
        depthWrite: false,
      });
      const ringXY = new THREE.Mesh(ringGeo, ringMat);
      ringXY.renderOrder = 1000;
      const ringXZ = new THREE.Mesh(ringGeo, ringMat);
      ringXZ.rotation.x = Math.PI * 0.5;
      ringXZ.renderOrder = 1000;
      const ringYZ = new THREE.Mesh(ringGeo, ringMat);
      ringYZ.rotation.y = Math.PI * 0.5;
      ringYZ.renderOrder = 1000;
      comGroup.add(ringXY, ringXZ, ringYZ);
      overlayDisposables.push(ringGeo, ringMat);

      const arm = markerScale * 2.5;
      const crossGeo = new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(-arm, 0, 0),
        new THREE.Vector3(arm, 0, 0),
        new THREE.Vector3(0, -arm, 0),
        new THREE.Vector3(0, arm, 0),
        new THREE.Vector3(0, 0, -arm),
        new THREE.Vector3(0, 0, arm),
      ]);
      const crossMat = new THREE.LineBasicMaterial({
        color: 0xe0af68,
        depthTest: false,
        depthWrite: false,
      });
      const cross = new THREE.LineSegments(crossGeo, crossMat);
      cross.renderOrder = 998;
      comGroup.add(cross);
      overlayDisposables.push(crossGeo, crossMat);

      overlayGroup.add(comGroup);
    }

    // Dry CoM ghost marker + shift dashed line when com_shift_cm > 0.5
    if (m.com_dry && m.com_shift_cm > 0.5 && comWetVec) {
      comDryVec = new THREE.Vector3(m.com_dry[0], m.com_dry[1], m.com_dry[2]);
      showDryMarker = true;

      const dryGeo = new THREE.SphereGeometry(markerScale * 0.72, 16, 12);
      const dryMat = new THREE.MeshBasicMaterial({
        color: 0x7dcfff,
        transparent: true,
        opacity: 0.45,
        depthTest: false,
        depthWrite: false,
      });
      const dryMesh = new THREE.Mesh(dryGeo, dryMat);
      dryMesh.position.copy(comDryVec);
      dryMesh.renderOrder = 997;
      overlayDisposables.push(dryGeo, dryMat);
      overlayGroup.add(dryMesh);

      const dryRingGeo = new THREE.TorusGeometry(markerScale * 0.9, markerScale * 0.08, 8, 24);
      const dryRingMat = new THREE.MeshBasicMaterial({
        color: 0x7dcfff,
        depthTest: false,
        depthWrite: false,
      });
      const dryRing = new THREE.Mesh(dryRingGeo, dryRingMat);
      dryRing.position.copy(comDryVec);
      dryRing.rotation.x = Math.PI * 0.5;
      dryRing.renderOrder = 998;
      overlayDisposables.push(dryRingGeo, dryRingMat);
      overlayGroup.add(dryRing);

      const shiftGeo = new THREE.BufferGeometry().setFromPoints([comWetVec, comDryVec]);
      const shiftMat = new THREE.LineDashedMaterial({
        color: 0x7dcfff,
        dashSize: Math.max(0.05, markerScale * 0.5),
        gapSize: Math.max(0.03, markerScale * 0.35),
        depthTest: false,
        depthWrite: false,
      });
      const shiftLine = new THREE.Line(shiftGeo, shiftMat);
      shiftLine.computeLineDistances();
      shiftLine.renderOrder = 997;
      overlayDisposables.push(shiftGeo, shiftMat);
      overlayGroup.add(shiftLine);
    }

    // Est. CoL marker: blue sphere + upward lift arrow
    if (m.col_est) {
      colEstVec = new THREE.Vector3(m.col_est[0], m.col_est[1], m.col_est[2]);
      const colGroup = new THREE.Group();
      colGroup.position.copy(colEstVec);

      const colGeo = new THREE.SphereGeometry(markerScale * 0.88, 18, 14);
      const colMat = new THREE.MeshBasicMaterial({
        color: 0x7aa2f7,
        depthTest: false,
        depthWrite: false,
      });
      const colSphere = new THREE.Mesh(colGeo, colMat);
      colSphere.renderOrder = 996;
      colGroup.add(colSphere);
      overlayDisposables.push(colGeo, colMat);

      const shaftLen = markerScale * 4.2;
      const shaftGeo = new THREE.CylinderGeometry(
        markerScale * 0.14,
        markerScale * 0.14,
        shaftLen,
        10,
      );
      const shaftMat = new THREE.MeshBasicMaterial({
        color: 0x7aa2f7,
        depthTest: false,
        depthWrite: false,
      });
      const shaft = new THREE.Mesh(shaftGeo, shaftMat);
      shaft.position.y = shaftLen * 0.5;
      shaft.renderOrder = 995;
      colGroup.add(shaft);
      overlayDisposables.push(shaftGeo, shaftMat);

      const headGeo = new THREE.ConeGeometry(markerScale * 0.42, markerScale * 1.15, 12);
      const head = new THREE.Mesh(headGeo, shaftMat);
      head.position.y = shaftLen + markerScale * 0.5;
      head.renderOrder = 996;
      colGroup.add(head);
      overlayDisposables.push(headGeo);

      overlayGroup.add(colGroup);
    }

    overlayGroup.visible = options.comCol;
  }

  function applyVisualStyles(): void {
    const warnSet = new Set(highlightedUids);

    for (const [uid, entry] of partEntries) {
      const part = entry.part;
      const isSelected = uid === selectedUid;
      const isHovered = uid === hoveredUid;
      const isWarning = warnSet.has(uid);
      const axisHex = options.axes ? resolveControlAxisColor(part.control_axes) : null;

      for (const sm of entry.submeshes) {
        sm.mesh.visible = true;
        sm.edges.visible = options.edges;

        // X-Ray translucency for fairing shells, covers, cargo bays, shrouds, and outer hulls
        const isOuterShell =
          sm.isCover ||
          sm.isProceduralFairing ||
          sm.isShroud ||
          part.is_cargo_door ||
          part.role === 'cargo_bay' ||
          (!part.is_internal &&
            (part.role === 'fuselage' ||
              part.role === 'staging' ||
              (hasInternalParts && part.role === 'structure')));

        const xrayTranslucent = options.xray && isOuterShell && !isSelected && !isWarning;
        sm.mesh.userData.isXrayShell = xrayTranslucent;

        if (axisHex) {
          sm.mat.color.set(axisHex);
        } else {
          sm.mat.color.copy(sm.baseColor);
        }

        if (isSelected) {
          sm.mat.emissive.setHex(0x284d96);
          sm.mat.emissiveIntensity = 0.72;
          sm.edgeMat.color.setHex(0x7aa2f7);
          sm.edgeMat.opacity = 1.0;
        } else if (isWarning) {
          sm.mat.emissive.setHex(0x8c2f3f);
          sm.mat.emissiveIntensity = 0.75;
          sm.edgeMat.color.setHex(0xf7768e);
          sm.edgeMat.opacity = 0.95;
        } else if (isHovered) {
          sm.mat.emissive.setHex(0x1f5f78);
          sm.mat.emissiveIntensity = 0.65;
          sm.edgeMat.color.setHex(0x7dcfff);
          sm.edgeMat.opacity = 0.95;
        } else if (axisHex) {
          sm.mat.emissive.set(axisHex);
          sm.mat.emissiveIntensity = 0.24;
          sm.edgeMat.color.setHex(0x15161e);
          sm.edgeMat.opacity = 0.62;
        } else if (options.xray && part.is_internal) {
          sm.mat.emissive.setHex(0x3a2f16);
          sm.mat.emissiveIntensity = 0.32;
          sm.edgeMat.color.setHex(0xe0af68);
          sm.edgeMat.opacity = 0.72;
        } else {
          sm.mat.emissive.setHex(0x000000);
          sm.mat.emissiveIntensity = 0.0;
          if (xrayTranslucent) {
            sm.edgeMat.color.setHex(0x565f89);
            sm.edgeMat.opacity = 0.35;
          } else if (sm.isProceduralFairing) {
            sm.edgeMat.color.setHex(0x475569);
            sm.edgeMat.opacity = 0.38;
          } else {
            sm.edgeMat.color.setHex(0x1b1e2e);
            sm.edgeMat.opacity = 0.45;
          }
        }

        const wantTransparent = xrayTranslucent;
        if (sm.mat.transparent !== wantTransparent) {
          sm.mat.transparent = wantTransparent;
          sm.mat.needsUpdate = true;
        }
        sm.mat.opacity = xrayTranslucent
          ? sm.isCover || sm.isProceduralFairing || part.is_cargo_door || part.role === 'cargo_bay'
            ? 0.16
            : 0.22
          : 1.0;
        sm.mat.depthWrite = !xrayTranslucent;
      }
    }

    if (overlayGroup) overlayGroup.visible = options.comCol;
  }

  async function loadDocumentScene(activeDoc: ActiveDocument | null): Promise<void> {
    const gen = ++loadGeneration;
    clearVehicle();
    clearWindTunnelVisuals();
    clearGroup(overlayGroup, overlayDisposables);
    clearGroup(gridGroup, gridDisposables);

    if (!activeDoc || !vehicleGroup) {
      loadingProgress = null;
      onAnimationsReady?.({});
      return;
    }

    const partNames = activeDoc.parts.map((p) => p.part_name);
    const uniqueCount = new Set(partNames).size;
    loadingProgress = { loaded: 0, total: uniqueCount };

    const meshMap: Map<string, MeshData> = await fetchMeshesBatch(
      partNames,
      (loaded, total) => {
        if (gen === loadGeneration) {
          loadingProgress = { loaded, total };
        }
      },
      6,
      () => gen !== loadGeneration,
    );

    if (gen !== loadGeneration || !vehicleGroup) return;

    interface BuiltSubmeshGeo {
      geom: THREE.BufferGeometry;
      edgesGeo: THREE.EdgesGeometry;
      isCover: boolean;
      isShroud: boolean;
      isTruss: boolean;
      isProceduralFairing: boolean;
      animId?: string;
      baseTransform?: number[];
      animSamples?: number[][];
      ctrlHinge?: CtrlHinge | null;
      gimbalHinge?: GimbalHinge | null;
      triangles: number;
    }

    function buildSubmeshGeo(sm: MeshSubmesh): BuiltSubmeshGeo | null {
      if (sm.positions.length < 9 || sm.indices.length < 3) return null;
      const geom = new THREE.BufferGeometry();
      geom.setAttribute(
        'position',
        new THREE.Float32BufferAttribute(sm.positions, 3),
      );
      geom.setIndex(sm.indices);
      if (sm.normals.length === sm.positions.length) {
        geom.setAttribute(
          'normal',
          new THREE.Float32BufferAttribute(sm.normals, 3),
        );
      } else {
        geom.computeVertexNormals();
      }
      geom.computeBoundingBox();
      geom.computeBoundingSphere();

      const edgesGeo = new THREE.EdgesGeometry(geom, 24);
      vehicleGeometries.push(geom, edgesGeo);
      return {
        geom,
        edgesGeo,
        isCover: Boolean(sm.is_cover),
        isShroud: Boolean(sm.is_shroud),
        isTruss: Boolean(sm.is_truss),
        isProceduralFairing: Boolean(sm.is_procedural_fairing),
        animId: sm.anim_id,
        baseTransform: sm.base_transform,
        animSamples: sm.anim_samples,
        ctrlHinge: sm.ctrl_hinge ?? null,
        gimbalHinge: sm.gimbal_hinge ?? null,
        triangles: Math.floor(sm.indices.length / 3),
      };
    }

    // Precompute lowercase path/name tokens once per submesh and build BufferGeometry lazily on first visible use
    const tokensCache = new Map<string, string[][]>();
    const sharedGeoCache = new Map<string, BuiltSubmeshGeo | null>();
    let fallbackCount = 0;

    for (const [pn, meshData] of meshMap) {
      if (meshData.fallback) fallbackCount++;
      tokensCache.set(
        pn,
        meshData.submeshes.map((sm) => getSubmeshTokensLower(sm.name, sm.path)),
      );
    }

    hasInternalParts = activeDoc.parts.some((p) => p.is_internal);
    let totalTriangles = 0;

    const bounds = new THREE.Box3();
    const partAnimations: PartAnimationsMap = {};
    const docFwd = activeDoc.aero_model
      ? new THREE.Vector3(
          activeDoc.aero_model.forward_axis[0],
          activeDoc.aero_model.forward_axis[1],
          activeDoc.aero_model.forward_axis[2],
        )
      : activeDoc.mode === 'vab'
        ? new THREE.Vector3(0, 1, 0)
        : new THREE.Vector3(0, 0, -1);

    for (const part of activeDoc.parts) {
      const group = new THREE.Group();
      group.position.set(part.pos[0], part.pos[1], part.pos[2]);
      group.quaternion.set(part.rot[0], part.rot[1], part.rot[2], part.rot[3]);
      group.scale.set(part.scale[0], part.scale[1], part.scale[2]);
      group.userData.uid = part.uid;

      const partQuat = group.quaternion.clone();
      const partQuatInv = partQuat.clone().invert();
      const worldY = new THREE.Vector3(0, 1, 0).applyQuaternion(partQuat);
      const chordFwdSign = worldY.dot(docFwd) < -0.25 ? -1 : 1;

      const baseHex = roleColor(part.role);
      const isMetallic =
        part.role === 'engine' || part.role === 'intake' || part.role === 'gear';
      const subEntries: SubmeshRenderEntry[] = [];
      const ctrlHinges: CtrlHingeRuntime[] = [];
      const gimbalHinges: GimbalHingeRuntime[] = [];
      const meshesByAnimId = new Map<
        string,
        Array<{ mesh: THREE.Mesh; samples: number[][] }>
      >();

      const hiddenSet = new Set(
        (part.hidden_submeshes ?? []).map((s) => s.trim().toLowerCase()),
      );
      const visibleSet = new Set(
        (part.visible_submeshes ?? []).map((s) => s.trim().toLowerCase()),
      );

      const visibleBuilt: BuiltSubmeshGeo[] = [];

      // 1. Standard part .mu submeshes filtered by per-instance variant / shroud / truss rules
      const meshData = meshMap.get(part.part_name);
      if (meshData) {
        const pnTokens = tokensCache.get(part.part_name) ?? [];
        for (let i = 0; i < meshData.submeshes.length; i++) {
          const sm = meshData.submeshes[i];
          const tokens = pnTokens[i] ?? getSubmeshTokensLower(sm.name, sm.path);
          const show = isSubmeshVisibleForPart(
            tokens,
            Boolean(sm.is_shroud),
            Boolean(sm.is_truss),
            sm.default_visible !== false,
            part,
            hiddenSet,
            visibleSet,
          );
          if (!show) continue;

          const cacheKey = `${part.part_name}::${i}`;
          let built = sharedGeoCache.get(cacheKey);
          if (built === undefined) {
            built = buildSubmeshGeo(sm);
            sharedGeoCache.set(cacheKey, built);
          }
          if (built) visibleBuilt.push(built);
        }
      }

      // 2. Per-instance procedural meshes (e.g. fairing clamshell petals)
      if (part.procedural_meshes && part.procedural_meshes.length > 0) {
        for (const psm of part.procedural_meshes) {
          if (psm.default_visible === false) continue;
          const built = buildSubmeshGeo(psm);
          if (built) visibleBuilt.push(built);
        }
      }

      for (const bs of visibleBuilt) {
        const baseColor = bs.isProceduralFairing
          ? new THREE.Color('#e2e8f0')
          : bs.isTruss
            ? new THREE.Color('#8c98ad')
            : new THREE.Color(baseHex);
        const mat = new THREE.MeshStandardMaterial({
          color: baseColor.clone(),
          roughness: bs.isProceduralFairing
            ? 0.72
            : bs.isTruss
              ? 0.52
              : isMetallic
                ? 0.45
                : 0.64,
          metalness: bs.isProceduralFairing
            ? 0.06
            : bs.isTruss
              ? 0.38
              : isMetallic
                ? 0.42
                : 0.14,
          polygonOffset: true,
          polygonOffsetFactor: 1,
          polygonOffsetUnits: 1,
          side: THREE.DoubleSide,
        });
        const edgeMat = new THREE.LineBasicMaterial({
          color: bs.isProceduralFairing ? 0x475569 : 0x1b1e2e,
          transparent: true,
          opacity: bs.isProceduralFairing ? 0.38 : 0.45,
        });
        vehicleMaterials.push(mat, edgeMat);

        const mesh = new THREE.Mesh(bs.geom, mat);
        mesh.userData.uid = part.uid;
        mesh.userData.isCover = bs.isCover;
        mesh.userData.isShroud = bs.isShroud;
        mesh.userData.isProceduralFairing = bs.isProceduralFairing;
        mesh.userData.isInternal = part.is_internal;

        // Parent CAD edges to mesh so animated submeshes carry edges automatically
        const edges = new THREE.LineSegments(bs.edgesGeo, edgeMat);
        edges.visible = options.edges;
        edges.raycast = () => {
          // Never raycast line segments
        };
        mesh.add(edges);

        const isKeyframeAnimated = Boolean(
          bs.animId && bs.animSamples && bs.animSamples.length > 0,
        );
        if (isKeyframeAnimated && bs.animId && bs.animSamples) {
          let list = meshesByAnimId.get(bs.animId);
          if (!list) {
            list = [];
            meshesByAnimId.set(bs.animId, list);
          }
          list.push({ mesh, samples: bs.animSamples });
          if (bs.baseTransform && bs.baseTransform.length >= 10) {
            applyTrsTuple(mesh, bs.baseTransform);
          }
          group.add(mesh);
        } else {
          if (bs.baseTransform && bs.baseTransform.length >= 10) {
            applyTrsTuple(mesh, bs.baseTransform);
          }
          if (bs.ctrlHinge) {
            const [px, py, pz] = bs.ctrlHinge.pivot;
            const hingeGroup = new THREE.Group();
            hingeGroup.position.set(px, py, pz);
            mesh.position.set(mesh.position.x - px, mesh.position.y - py, mesh.position.z - pz);
            hingeGroup.add(mesh);
            group.add(hingeGroup);
            const axisVec = new THREE.Vector3(
              bs.ctrlHinge.axis[0],
              bs.ctrlHinge.axis[1],
              bs.ctrlHinge.axis[2],
            );
            if (axisVec.lengthSq() < 1e-6) axisVec.set(1, 0, 0);
            else axisVec.normalize();
            ctrlHinges.push({
              group: hingeGroup,
              axis: axisVec,
              chordFwdSign,
              currentRad: 0,
            });
          } else if (bs.gimbalHinge) {
            const [px, py, pz] = bs.gimbalHinge.pivot;
            const hingeGroup = new THREE.Group();
            hingeGroup.position.set(px, py, pz);
            mesh.position.set(mesh.position.x - px, mesh.position.y - py, mesh.position.z - pz);
            hingeGroup.add(mesh);
            group.add(hingeGroup);
            gimbalHinges.push({
              group: hingeGroup,
              currentPitchRad: 0,
              currentYawRad: 0,
            });
          } else {
            group.add(mesh);
          }
        }

        pickableMeshes.push(mesh);
        totalTriangles += bs.triangles;

        subEntries.push({
          mesh,
          edges,
          mat,
          edgeMat,
          isCover: bs.isCover,
          isShroud: bs.isShroud,
          isTruss: bs.isTruss,
          isProceduralFairing: bs.isProceduralFairing,
          baseColor,
        });
      }

      // Bind merged animations (standard .mu animations + procedural fairing animations) by anim_id
      const candidateAnims: MeshAnimation[] = [
        ...(meshData?.animations ?? []),
        ...(part.procedural_animations ?? []),
      ];
      const seenAnimIds = new Set<string>();
      const activePartAnims: PartAnimationInfo[] = [];

      for (const anim of candidateAnims) {
        if (seenAnimIds.has(anim.id)) continue;
        const boundMeshes = meshesByAnimId.get(anim.id);
        if (!boundMeshes || boundMeshes.length === 0) continue;
        seenAnimIds.add(anim.id);

        const overrideDef = part.anim_defaults?.[anim.category];
        const initialU = clamp01(overrideDef !== undefined ? overrideDef : anim.default_t);

        for (const bm of boundMeshes) {
          applySampleTransform(bm.mesh, bm.samples, initialU);
        }

        animTracks.push({
          key: `${part.uid}::${anim.id}`,
          partUid: part.uid,
          animId: anim.id,
          category: anim.category,
          defaultT: initialU,
          currentU: initialU,
          targetU: initialU,
          meshes: boundMeshes,
        });

        activePartAnims.push({
          id: anim.id,
          category: anim.category,
          label: anim.label,
          default_t: initialU,
        });
      }

      if (activePartAnims.length > 0) {
        partAnimations[part.uid] = activePartAnims;
      }

      vehicleGroup.add(group);
      const entry: PartRenderEntry = {
        part,
        group,
        submeshes: subEntries,
        ctrlHinges,
        gimbalHinges,
        partQuat,
        partQuatInv,
      };
      partEntries.set(part.uid, entry);
      if (ctrlHinges.length > 0) hingedCtrlEntries.push(entry);
      if (gimbalHinges.length > 0) hingedGimbalEntries.push(entry);

      // Include non-shroud geometry in vehicle bounding box (at initial rest animation pose)
      group.updateWorldMatrix(true, true);
      for (const se of subEntries) {
        if (!se.isShroud) {
          tmpBox.setFromObject(se.mesh);
          if (!tmpBox.isEmpty()) bounds.union(tmpBox);
        }
      }
    }

    if (!bounds.isEmpty()) {
      craftBox.copy(bounds);
      craftBox.getCenter(craftCenter);
      const sphere = craftBox.getBoundingSphere(new THREE.Sphere());
      craftRadius = Math.max(1.2, sphere.radius);
    } else {
      craftBox.set(new THREE.Vector3(-2, 0, -2), new THREE.Vector3(2, 3, 2));
      craftCenter.set(0, 1.5, 0);
      craftRadius = 3.5;
    }

    buildGrid(activeDoc.mode);
    buildComColOverlays(activeDoc);
    buildWindTunnelVisuals(activeDoc);
    syncAnimationTargets(animState);
    applyVisualStyles();
    applyPreset('iso', null, true);

    loadingProgress = null;
    onAnimationsReady?.(partAnimations);
    onStatsChange?.({
      loadedMeshes: meshMap.size,
      totalUniqueMeshes: uniqueCount,
      triangles: totalTriangles,
      fallbacks: fallbackCount,
    });
  }

  function pickPartAtEvent(e: PointerEvent | MouseEvent): string | null {
    if (!hostEl || !activeCam || pickableMeshes.length === 0) return null;
    const rect = hostEl.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return null;
    pointerNdc.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    pointerNdc.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;

    raycaster.setFromCamera(pointerNdc, activeCam);
    const hits = raycaster.intersectObjects(pickableMeshes, false);
    const visibleHits = hits.filter((h) => h.object.visible);
    if (visibleHits.length === 0) return null;

    // In X-Ray mode, prefer internal parts, then non-shell parts, then non-enclosure parts behind translucent fairings/covers/shrouds
    if (options.xray) {
      const internalHit = visibleHits.find((h) => Boolean(h.object.userData.isInternal));
      if (internalHit) return String(internalHit.object.userData.uid);
      const nonShellHit = visibleHits.find((h) => !h.object.userData.isXrayShell);
      if (nonShellHit) return String(nonShellHit.object.userData.uid);
      const nonEnclosureHit = visibleHits.find(
        (h) =>
          !h.object.userData.isProceduralFairing &&
          !h.object.userData.isCover &&
          !h.object.userData.isShroud,
      );
      if (nonEnclosureHit) return String(nonEnclosureHit.object.userData.uid);
    }
    return String(visibleHits[0].object.userData.uid);
  }

  function updateHudMarker(
    el: HTMLDivElement | undefined,
    worldPos: THREE.Vector3 | null,
    show: boolean,
    cache: HudMarkerCache,
  ): void {
    if (!el) return;
    if (!show || !worldPos || !activeCam) {
      if (cache.visible) {
        cache.visible = false;
        el.style.opacity = '0';
      }
      return;
    }
    wtHudWorld.copy(worldPos);
    if (overlayGroup && attitudeOffsetActive) {
      wtHudWorld.applyMatrix4(overlayGroup.matrixWorld);
    }
    projVec.copy(wtHudWorld).project(activeCam);
    if (projVec.z < -1 || projVec.z > 1) {
      if (cache.visible) {
        cache.visible = false;
        el.style.opacity = '0';
      }
      return;
    }
    const sx10 = Math.round(((projVec.x * 0.5 + 0.5) * viewportW) * 10);
    const sy10 = Math.round(((-projVec.y * 0.5 + 0.5) * viewportH - 18) * 10);
    if (!cache.visible) {
      cache.visible = true;
      el.style.opacity = '1';
    }
    if (sx10 !== cache.sx10 || sy10 !== cache.sy10) {
      cache.sx10 = sx10;
      cache.sy10 = sy10;
      el.style.transform = `translate3d(${(sx10 * 0.1).toFixed(1)}px, ${(sy10 * 0.1).toFixed(1)}px, 0) translate(-50%, -100%)`;
    }
  }

  onMount(() => {
    const container = hostEl;
    if (!container) return;

    const r = new THREE.WebGLRenderer({
      antialias: true,
      alpha: true,
      powerPreference: 'high-performance',
    });
    r.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    r.toneMapping = THREE.ACESFilmicToneMapping;
    r.toneMappingExposure = 1.08;
    r.domElement.style.width = '100%';
    r.domElement.style.height = '100%';
    r.domElement.style.display = 'block';
    container.appendChild(r.domElement);
    renderer = r;

    const sc = new THREE.Scene();
    scene = sc;

    // Studio CAD 3-point + hemisphere lighting
    const hemi = new THREE.HemisphereLight(0xdce6ff, 0x1e2235, 0.92);
    const key = new THREE.DirectionalLight(0xfffaf0, 1.55);
    key.position.set(14, 22, -16);
    const fill = new THREE.DirectionalLight(0x88b4ff, 0.72);
    fill.position.set(-18, 10, 14);
    const rim = new THREE.DirectionalLight(0xbb9af7, 0.48);
    rim.position.set(0, -14, 18);
    sc.add(hemi, key, fill, rim);

    attitudePivot = new THREE.Group();
    vehicleGroup = new THREE.Group();
    overlayGroup = new THREE.Group();
    vectorsGroup = new THREE.Group();
    streamlinesGroup = new THREE.Group();
    gridGroup = new THREE.Group();
    attitudePivot.add(vehicleGroup, overlayGroup, vectorsGroup);
    sc.add(gridGroup, attitudePivot, streamlinesGroup);

    viewportW = Math.max(1, container.clientWidth);
    viewportH = Math.max(1, container.clientHeight);
    r.setSize(viewportW, viewportH, false);

    const pCam = new THREE.PerspectiveCamera(42, viewportW / viewportH, 0.05, 500);
    pCam.position.set(8, 5, -8);
    const oCam = new THREE.OrthographicCamera(-6, 6, 6, -6, -200, 500);
    oCam.position.set(8, 5, -8);
    perspCam = pCam;
    orthoCam = oCam;
    activeCam = options.ortho ? oCam : pCam;
    currentOrtho = options.ortho;

    const ctrl = new OrbitControls(activeCam, r.domElement);
    ctrl.enableDamping = true;
    ctrl.dampingFactor = 0.09;
    ctrl.screenSpacePanning = true;
    ctrl.minDistance = 0.4;
    ctrl.maxDistance = 240;
    ctrl.minZoom = 0.1;
    ctrl.maxZoom = 30;
    ctrl.addEventListener('start', () => {
      cameraAnim = null;
    });
    controls = ctrl;

    const onPointerDown = (e: PointerEvent): void => {
      isPointerDown = true;
      pointerDownX = e.clientX;
      pointerDownY = e.clientY;
    };

    const onPointerMove = (e: PointerEvent): void => {
      if (isPointerDown) {
        const dx = e.clientX - pointerDownX;
        const dy = e.clientY - pointerDownY;
        if (dx * dx + dy * dy > 16) {
          pointerTooltip = null;
          return;
        }
      }
      const uid = pickPartAtEvent(e);
      if (uid !== hoveredUid) {
        onHover(uid);
      }
      if (uid && hostEl) {
        const entry = partEntries.get(uid);
        if (entry) {
          const rect = hostEl.getBoundingClientRect();
          pointerTooltip = {
            x: e.clientX - rect.left,
            y: e.clientY - rect.top,
            part: entry.part,
          };
          r.domElement.style.cursor = 'pointer';
          return;
        }
      }
      pointerTooltip = null;
      r.domElement.style.cursor = 'grab';
    };

    const onPointerUp = (e: PointerEvent): void => {
      const wasDown = isPointerDown;
      isPointerDown = false;
      if (!wasDown || e.button !== 0) return;
      const dx = e.clientX - pointerDownX;
      const dy = e.clientY - pointerDownY;
      if (dx * dx + dy * dy > 25) return;
      const uid = pickPartAtEvent(e);
      onSelect(uid);
    };

    const onPointerLeave = (): void => {
      isPointerDown = false;
      pointerTooltip = null;
      if (hoveredUid !== null) onHover(null);
    };

    const onDblClick = (e: MouseEvent): void => {
      const uid = pickPartAtEvent(e);
      if (uid) {
        onSelect(uid);
        applyPreset('part', uid, false);
      }
    };

    r.domElement.addEventListener('pointerdown', onPointerDown);
    r.domElement.addEventListener('pointermove', onPointerMove);
    r.domElement.addEventListener('pointerup', onPointerUp);
    r.domElement.addEventListener('pointerleave', onPointerLeave);
    r.domElement.addEventListener('dblclick', onDblClick);

    const ro = new ResizeObserver(() => {
      syncViewportSize();
    });
    ro.observe(container);

    comHudCache.visible = false;
    comHudCache.sx10 = NaN;
    comHudCache.sy10 = NaN;
    dryHudCache.visible = false;
    dryHudCache.sx10 = NaN;
    dryHudCache.sy10 = NaN;
    colHudCache.visible = false;
    colHudCache.sx10 = NaN;
    colHudCache.sy10 = NaN;

    const animate = (now: number): void => {
      rafId = requestAnimationFrame(animate);
      if (!visible) {
        lastFrameMs = 0;
        return;
      }
      const dt = lastFrameMs > 0 ? Math.min(0.1, Math.max(0, (now - lastFrameMs) / 1000)) : 0;
      lastFrameMs = now;

      if (dt > 0 && animTracks.length > 0) {
        const maxStep = ANIM_SPEED_PER_SEC * dt;
        for (let i = 0; i < animTracks.length; i++) {
          const track = animTracks[i];
          const diff = track.targetU - track.currentU;
          if (Math.abs(diff) > 1e-4) {
            if (Math.abs(diff) <= maxStep) {
              track.currentU = track.targetU;
            } else {
              track.currentU += diff > 0 ? maxStep : -maxStep;
            }
            const meshes = track.meshes;
            for (let j = 0; j < meshes.length; j++) {
              applySampleTransform(meshes[j].mesh, meshes[j].samples, track.currentU);
            }
          }
        }
      }

      updateWindTunnelFrame(dt);

      if (cameraAnim && activeCam && controls) {
        const rawT = Math.min(1, (now - cameraAnim.startMs) / cameraAnim.durationMs);
        // Smooth cubic ease-out
        const t = 1 - Math.pow(1 - rawT, 3);
        tmpVec.lerpVectors(cameraAnim.fromPos, cameraAnim.toPos, t);
        activeCam.position.copy(tmpVec);
        controls.target.lerpVectors(cameraAnim.fromTarget, cameraAnim.toTarget, t);
        if (activeCam instanceof THREE.OrthographicCamera) {
          activeCam.zoom = 1;
          const curHalfH =
            cameraAnim.fromHalfH + (cameraAnim.toHalfH - cameraAnim.fromHalfH) * t;
          updateOrthoFrustum(curHalfH);
        }
        if (rawT >= 1) {
          cameraAnim = null;
        }
      }

      if (controls) {
        if (dt > 0) controls.dampingFactor = 1 - Math.exp(-5.66 * dt);
        controls.update(dt);
      }

      if (renderer && scene && activeCam) {
        renderer.render(scene, activeCam);
        const showLabels = options.comCol && partEntries.size > 0;
        updateHudMarker(comLabelEl, comWetVec, showLabels, comHudCache);
        updateHudMarker(dryLabelEl, comDryVec, showLabels && showDryMarker, dryHudCache);
        updateHudMarker(colLabelEl, colEstVec, showLabels && colEstVec !== null, colHudCache);
      }
    };
    rafId = requestAnimationFrame(animate);

    mounted = true;

    return () => {
      mounted = false;
      loadGeneration++;
      cancelAnimationFrame(rafId);
      ro.disconnect();
      r.domElement.removeEventListener('pointerdown', onPointerDown);
      r.domElement.removeEventListener('pointermove', onPointerMove);
      r.domElement.removeEventListener('pointerup', onPointerUp);
      r.domElement.removeEventListener('pointerleave', onPointerLeave);
      r.domElement.removeEventListener('dblclick', onDblClick);
      clearVehicle();
      clearWindTunnelVisuals();
      clearGroup(overlayGroup, overlayDisposables);
      clearGroup(gridGroup, gridDisposables);
      ctrl.dispose();
      r.dispose();
      if (r.domElement.parentNode === container) {
        container.removeChild(r.domElement);
      }
      renderer = null;
      scene = null;
      perspCam = null;
      orthoCam = null;
      activeCam = null;
      controls = null;
      attitudePivot = null;
      vehicleGroup = null;
      overlayGroup = null;
      vectorsGroup = null;
      streamlinesGroup = null;
      gridGroup = null;
    };
  });

  // Reload 3D scene whenever active document changes or mounts
  let lastDocRef: ActiveDocument | null = null;
  $effect(() => {
    const current = doc;
    if (mounted && renderer && current !== lastDocRef) {
      lastDocRef = current;
      void loadDocumentScene(current);
    }
  });

  // React to visual option / selection / hover / warning changes without rebuilding geometry
  $effect(() => {
    // Explicit dependency tracking
    void options.edges;
    void options.xray;
    void options.comCol;
    void options.axes;
    void options.grid;
    void selectedUid;
    void hoveredUid;
    void highlightedUids;
    applyVisualStyles();
  });

  // React to animation category / per-part target updates smoothly without rebuilding geometry
  $effect(() => {
    // Read deeply so Svelte tracks nested record updates cleanly
    const ct = animState.categoryTargets;
    const po = animState.partOverrides;
    for (const k in ct) void ct[k as AnimCategory];
    for (const k in po) {
      void po[k]?.target;
      void po[k]?.instant;
    }
    syncAnimationTargets(animState);
  });

  // React to Perspective / Orthographic switch
  $effect(() => {
    syncCameraMode(options.ortho);
  });

  // Sync canvas dimensions whenever returning to visible 3D view
  $effect(() => {
    if (visible && mounted) {
      syncViewportSize();
      requestAnimationFrame(() => {
        syncViewportSize();
      });
    }
  });

  // React to camera preset requests from toolbar / inspector / hotkeys
  let lastCamReqId = -1;
  $effect(() => {
    if (cameraRequest && cameraRequest.id !== lastCamReqId) {
      lastCamReqId = cameraRequest.id;
      applyPreset(cameraRequest.preset, cameraRequest.uid, false);
    }
  });
</script>

<div
  bind:this={hostEl}
  class="relative w-full h-full overflow-hidden"
  style="background: radial-gradient(circle at 50% 42%, #1d2030 0%, #13141c 66%, #0c0d14 100%);"
>
  <!-- Projected 3D CoM / Dry / CoL HUD pills -->
  <div
    bind:this={comLabelEl}
    class="pointer-events-none absolute top-0 left-0 z-10 px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold bg-base-300/90 border border-warning/70 text-warning shadow transition-opacity duration-100"
    style="opacity: 0;"
  >
    CoM
  </div>
  <div
    bind:this={dryLabelEl}
    class="pointer-events-none absolute top-0 left-0 z-10 px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold bg-base-300/90 border border-info/70 text-info shadow transition-opacity duration-100"
    style="opacity: 0;"
  >
    Dry
  </div>
  <div
    bind:this={colLabelEl}
    class="pointer-events-none absolute top-0 left-0 z-10 px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold bg-base-300/90 border border-primary/70 text-primary shadow transition-opacity duration-100"
    style="opacity: 0;"
  >
    CoL
  </div>

  <!-- Loading indicator -->
  {#if loadingProgress}
    <div
      class="pointer-events-none absolute top-3 left-1/2 -translate-x-1/2 z-20 flex items-center gap-2.5 px-3 py-1.5 rounded-lg bg-base-100/90 border border-base-content/15 backdrop-blur text-xs font-mono shadow-lg"
    >
      <span class="loading loading-spinner loading-xs text-primary"></span>
      <span>Loading meshes</span>
      <span class="text-primary">{loadingProgress.loaded}/{loadingProgress.total}</span>
    </div>
  {/if}

  <!-- Hover tooltip pill -->
  {#if pointerTooltip}
    <div
      class="pointer-events-none absolute z-20 max-w-xs px-2.5 py-1.5 rounded-md bg-base-100/95 border border-secondary/45 shadow-xl backdrop-blur-sm"
      style="left: {Math.min(Math.max(12, pointerTooltip.x + 14), Math.max(12, viewportW - 240))}px; top: {Math.min(Math.max(12, pointerTooltip.y + 14), Math.max(12, viewportH - 64))}px;"
    >
      <div class="flex items-center gap-1.5 text-xs font-medium text-base-content leading-tight">
        {#if pointerTooltip.part.callout != null}
          <span class="badge badge-xs badge-primary font-mono">#{pointerTooltip.part.callout}</span>
        {/if}
        <span class="truncate">{pointerTooltip.part.title}</span>
      </div>
      <div class="mt-0.5 flex items-center gap-2 text-[11px] font-mono text-base-content/65">
        <span>{formatMass(pointerTooltip.part.mass_wet)}</span>
        <span>·</span>
        <span>{pointerTooltip.part.symmetry}</span>
        {#if pointerTooltip.part.is_internal}
          <span class="text-warning">Internal</span>
        {/if}
      </div>
    </div>
  {/if}

  <!-- Bottom-left stack: Wind Tunnel HUD Pill & Control Axes Legend -->
  {#if windTunnel?.enabled || options.axes}
    <div class="pointer-events-none absolute bottom-3 left-3 z-10 flex flex-col items-start gap-1.5">
      {#if windTunnel?.enabled}
        <div
          class="flex flex-wrap items-center gap-2.5 px-2.5 py-1.5 rounded-lg bg-base-100/88 border border-info/45 backdrop-blur-sm text-[10px] font-mono shadow-lg"
        >
          <span class="inline-flex items-center gap-1.5 text-info font-semibold">
            <span class="w-1.5 h-1.5 rounded-full bg-info animate-pulse"></span>
            <span>WIND TUNNEL</span>
          </span>
          <span class="text-base-content/55 hidden sm:inline">
            WASD Pitch/Yaw · QE Roll · Space AB · T Exit
          </span>
          <div class="flex items-center gap-2 pl-1 border-l border-base-content/15">
            {#each [
              { label: 'P', val: liveStick.pitch, color: '#e0af68' },
              { label: 'R', val: liveStick.roll, color: '#7dcfff' },
              { label: 'Y', val: liveStick.yaw, color: '#9ece6a' },
            ] as bar (bar.label)}
              <div class="flex items-center gap-1">
                <span class="text-[9px] text-base-content/60">{bar.label}</span>
                <div class="relative w-10 h-1.5 rounded-full bg-base-300 overflow-hidden">
                  <div class="absolute left-1/2 top-0 bottom-0 w-px bg-base-content/30"></div>
                  {#if Math.abs(bar.val) > 0.01}
                    <div
                      class="absolute top-0 bottom-0 rounded-full"
                      style="left: {bar.val >= 0 ? '50%' : `${(50 + bar.val * 50).toFixed(1)}%`}; width: {(Math.abs(bar.val) * 50).toFixed(1)}%; background: {bar.color};"
                    ></div>
                  {/if}
                </div>
              </div>
            {/each}
          </div>
        </div>
      {/if}

      {#if options.axes}
        <div
          class="flex flex-wrap items-center gap-2 px-2.5 py-1.5 rounded-lg bg-base-100/85 border border-base-content/12 backdrop-blur-sm text-[11px] font-mono"
        >
          <span class="text-base-content/55 uppercase tracking-wider text-[10px]">Axes</span>
          <span class="inline-flex items-center gap-1">
            <span class="w-2 h-2 rounded-full" style="background: {AXIS_COLORS.roll};"></span>
            <span>Roll</span>
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="w-2 h-2 rounded-full" style="background: {AXIS_COLORS.pitch};"></span>
            <span>Pitch</span>
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="w-2 h-2 rounded-full" style="background: {AXIS_COLORS.yaw};"></span>
            <span>Yaw</span>
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="w-2 h-2 rounded-full" style="background: {AXIS_COLORS.brakes};"></span>
            <span>Brakes</span>
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="w-2 h-2 rounded-full" style="background: {AXIS_COLORS.multi};"></span>
            <span>Multi</span>
          </span>
        </div>
      {/if}
    </div>
  {/if}

  <!-- Subtle CAD projection & navigation hint chip (bottom-right) -->
  <div
    class="pointer-events-none absolute bottom-3 right-3 z-10 flex items-center gap-2 px-2 py-1 rounded bg-base-100/75 border border-base-content/10 text-[10px] font-mono text-base-content/55"
  >
    <span class="text-primary">{options.ortho ? 'ORTHO' : 'PERSP'}</span>
    <span>·</span>
    <span>LMB Orbit · RMB Pan · DblClick Focus</span>
  </div>
</div>
