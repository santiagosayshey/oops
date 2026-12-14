<script lang="ts">
  import { onMount } from 'svelte';
  import * as THREE from 'three';
  import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
  import { Loader2 } from 'lucide-svelte';
  import { fetchMeshesBatch } from './api';
  import {
    AXIS_COLORS,
    formatMass,
    resolveControlAxisColor,
    roleColor,
  } from './theme';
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
  } from './types';

  interface Props {
    doc: ActiveDocument | null;
    visible?: boolean;
    selectedUid: string | null;
    hoveredUid: string | null;
    highlightedUids: string[];
    options: ViewportOptions;
    labelSpread?: number;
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
    labelSpread = 1.0,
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

  type CalloutId = 'com' | 'dry' | 'col';

  interface CalloutRenderCache {
    visible: boolean;
    ax10: number;
    ay10: number;
    lx10: number;
    ly10: number;
    tx10: number;
    ty10: number;
    ex10: number;
    ey10: number;
    hasElbow: boolean;
    alignX: 'left' | 'right';
    alignY: 'top' | 'bottom';
    w: number;
    h: number;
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
  let comLabelEl: HTMLDivElement | undefined;
  let dryLabelEl: HTMLDivElement | undefined;
  let colLabelEl: HTMLDivElement | undefined;
  let comPillEl: HTMLDivElement | undefined;
  let dryPillEl: HTMLDivElement | undefined;
  let colPillEl: HTMLDivElement | undefined;

  let shiftSvgLine: SVGLineElement | undefined;

  let comSvgG: SVGGElement | undefined;
  let comSvgLine: SVGPolylineElement | undefined;
  let comSvgTick: SVGLineElement | undefined;
  let comSvgGlyph: SVGGElement | undefined;

  let drySvgG: SVGGElement | undefined;
  let drySvgLine: SVGPolylineElement | undefined;
  let drySvgTick: SVGLineElement | undefined;
  let drySvgGlyph: SVGGElement | undefined;

  let colSvgG: SVGGElement | undefined;
  let colSvgLine: SVGPolylineElement | undefined;
  let colSvgTick: SVGLineElement | undefined;
  let colSvgGlyph: SVGGElement | undefined;

  let hoveredCallout = $state<CalloutId | null>(null);

  const activeStaticMarginM = $derived(
    aeroResult?.staticMarginM ?? doc?.metrics.static_margin_m ?? null,
  );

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
  function createCalloutCache(): CalloutRenderCache {
    return {
      visible: false,
      ax10: NaN,
      ay10: NaN,
      lx10: NaN,
      ly10: NaN,
      tx10: NaN,
      ty10: NaN,
      ex10: NaN,
      ey10: NaN,
      hasElbow: false,
      alignX: 'left',
      alignY: 'top',
      w: 56,
      h: 22,
    };
  }

  const comHudCache = createCalloutCache();
  const dryHudCache = createCalloutCache();
  const colHudCache = createCalloutCache();
  const shiftHudCache = { visible: false, x1: NaN, y1: NaN, x2: NaN, y2: NaN };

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

    const seeds: StreamlineSeed[] = [];
    for (let li = 0; li < STREAM_LAYERS; li++) {
      const uLayer = (li / (STREAM_LAYERS - 1)) * 2 - 1;
      for (let si = 0; si < STREAM_SPANS; si++) {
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

    const shaftGeo = new THREE.CylinderGeometry(0.032, 0.032, 1, 8);
    shaftGeo.translate(0, 0.5, 0);
    const headGeo = new THREE.ConeGeometry(0.095, 0.28, 10);
    headGeo.translate(0, 0.14, 0);

    const liftMat = new THREE.MeshBasicMaterial({
      color: 0x22c55e,
      transparent: true,
      opacity: 0.92,
      depthTest: false,
      depthWrite: false,
    });
    const dragMat = new THREE.MeshBasicMaterial({
      color: 0xef4444,
      transparent: true,
      opacity: 0.95,
      depthTest: false,
      depthWrite: false,
    });
    const thrustMat = new THREE.MeshBasicMaterial({
      color: 0xe4e4e7,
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

    if (gridGroup) {
      gridGroup.visible = options.grid && (!active || (wt?.altitudeM ?? 0) <= 50);
    }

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

    if (streamlinesGroup && streamGeo && streamPosArr && streamColArr) {
      const showFlow = Boolean(active && wt?.showStreamlines && res && res.atmo.inAtmosphere);
      streamlinesGroup.visible = showFlow;
      if (showFlow && res && wt) {
        const spd = Math.max(10, wt.speedMs);
        streamPhase = (streamPhase + dt * (2.6 + (spd / 160) * 6.5)) % (Math.PI * 200);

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
            const sNorm = s / lenHalf;

            const overWing = Math.exp(-sNorm * sNorm * 2.2);
            const archUp =
              overWing *
              (seed.uLayer >= 0 ? 0.36 : -0.14) *
              heightHalf *
              (1 - 0.45 * absSpan);

            const aftMask = sNorm > -0.1 ? 1 - Math.exp(-Math.max(0, sNorm + 0.1) * 1.65) : 0;
            const downwash =
              -aftMask *
              Math.max(0, sNorm + 0.1) *
              0.24 *
              lenHalf *
              liftRatio *
              downwashSpanWeight;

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

            const edgeFade = Math.sin(u * Math.PI);
            const wave = 0.5 + 0.5 * Math.sin(u * 14.0 - streamPhase + seed.phaseOffset);
            const pulse = (0.22 + 0.78 * wave * wave * wave) * Math.pow(edgeFade, 0.45);

            // Crisp monochrome silver freestream -> green lift -> amber/red stall
            let cr = 0.82;
            let cg = 0.84;
            let cb = 0.88;

            if (isStalled && sNorm > -0.35 && sNorm < 1.2) {
              const stMix = Math.exp(-Math.pow((sNorm - 0.25) / 0.75, 2)) * 0.85;
              wtColorA.setRGB(cr, cg, cb);
              wtColorB.setHex(wt.aoaDeg > 22 ? 0xef4444 : 0xf59e0b);
              wtColorA.lerp(wtColorB, stMix);
              cr = wtColorA.r;
              cg = wtColorA.g;
              cb = wtColorA.b;
            } else if (liftIntensity > 0.08 && sNorm > -0.35 && sNorm < 1.05) {
              const lMix = Math.exp(-Math.pow((sNorm - 0.15) / 0.65, 2)) * liftIntensity * 0.72;
              wtColorA.setRGB(cr, cg, cb);
              wtColorB.setHex(0x22c55e);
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
        case 'left':
          dir = new THREE.Vector3(-1.0, 0.03, 0.0);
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
        case 'left':
          dir = new THREE.Vector3(-1.0, 0.0, 0.0);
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

    // Sharp monochrome zinc grid
    const grid = new THREE.GridHelper(gridSize, divisions, 0x3f3f46, 0x1e1e24);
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

    if (mode === 'sph') {
      const noseGeo = new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(craftCenter.x, datumY + 0.005, craftCenter.z),
        new THREE.Vector3(craftCenter.x, datumY + 0.005, craftBox.min.z - 2.2),
      ]);
      const noseMat = new THREE.LineBasicMaterial({
        color: 0xa1a1aa,
        transparent: true,
        opacity: 0.55,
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
    if (m.com_wet) {
      comWetVec = new THREE.Vector3(m.com_wet[0], m.com_wet[1], m.com_wet[2]);
    }
    if (m.com_dry && m.com_shift_cm > 0.5 && comWetVec) {
      comDryVec = new THREE.Vector3(m.com_dry[0], m.com_dry[1], m.com_dry[2]);
      showDryMarker = true;
    }
    if (m.col_est) {
      colEstVec = new THREE.Vector3(m.col_est[0], m.col_est[1], m.col_est[2]);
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
          sm.mat.emissive.setHex(0x52525b);
          sm.mat.emissiveIntensity = 0.72;
          sm.edgeMat.color.setHex(0xfafafa);
          sm.edgeMat.opacity = 1.0;
        } else if (isWarning) {
          sm.mat.emissive.setHex(0x991b1b);
          sm.mat.emissiveIntensity = 0.78;
          sm.edgeMat.color.setHex(0xef4444);
          sm.edgeMat.opacity = 0.95;
        } else if (isHovered) {
          sm.mat.emissive.setHex(0x3f3f46);
          sm.mat.emissiveIntensity = 0.58;
          sm.edgeMat.color.setHex(0xe4e4e7);
          sm.edgeMat.opacity = 0.95;
        } else if (axisHex) {
          sm.mat.emissive.set(axisHex);
          sm.mat.emissiveIntensity = 0.24;
          sm.edgeMat.color.setHex(0x18181b);
          sm.edgeMat.opacity = 0.62;
        } else if (options.xray && part.is_internal) {
          sm.mat.emissive.setHex(0x451a03);
          sm.mat.emissiveIntensity = 0.36;
          sm.edgeMat.color.setHex(0xf59e0b);
          sm.edgeMat.opacity = 0.78;
        } else {
          sm.mat.emissive.setHex(0x000000);
          sm.mat.emissiveIntensity = 0.0;
          if (xrayTranslucent) {
            sm.edgeMat.color.setHex(0x52525b);
            sm.edgeMat.opacity = 0.35;
          } else if (sm.isProceduralFairing) {
            sm.edgeMat.color.setHex(0x52525b);
            sm.edgeMat.opacity = 0.38;
          } else {
            sm.edgeMat.color.setHex(0x18181b);
            sm.edgeMat.opacity = 0.46;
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

      if (part.procedural_meshes && part.procedural_meshes.length > 0) {
        for (const psm of part.procedural_meshes) {
          if (psm.default_visible === false) continue;
          const built = buildSubmeshGeo(psm);
          if (built) visibleBuilt.push(built);
        }
      }

      for (const bs of visibleBuilt) {
        const baseColor = bs.isProceduralFairing
          ? new THREE.Color('#e4e4e7')
          : bs.isTruss
            ? new THREE.Color('#8e96a3')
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
          color: bs.isProceduralFairing ? 0x52525b : 0x18181b,
          transparent: true,
          opacity: bs.isProceduralFairing ? 0.38 : 0.46,
        });
        vehicleMaterials.push(mat, edgeMat);

        const mesh = new THREE.Mesh(bs.geom, mat);
        mesh.userData.uid = part.uid;
        mesh.userData.isCover = bs.isCover;
        mesh.userData.isShroud = bs.isShroud;
        mesh.userData.isProceduralFairing = bs.isProceduralFairing;
        mesh.userData.isInternal = part.is_internal;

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

      if (part.strut_target && part.strut_target.length >= 3) {
        const worldDelta = new THREE.Vector3(
          part.strut_target[0] - part.pos[0],
          part.strut_target[1] - part.pos[1],
          part.strut_target[2] - part.pos[2],
        );
        const localTarget = worldDelta.applyQuaternion(partQuatInv);
        const sx = Math.abs(part.scale[0]) > 1e-5 ? part.scale[0] : 1;
        const sy = Math.abs(part.scale[1]) > 1e-5 ? part.scale[1] : 1;
        const sz = Math.abs(part.scale[2]) > 1e-5 ? part.scale[2] : 1;
        localTarget.set(localTarget.x / sx, localTarget.y / sy, localTarget.z / sz);

        const totalDist = localTarget.length();
        if (totalDist > 0.02) {
          const isFuelLine =
            part.strut_target_kind === 'fuel_line' ||
            part.part_name.toLowerCase().includes('fuelline');
          const standoff = isFuelLine ? 0.11 : 0.10;

          const barStart =
            totalDist > 0.24 ? new THREE.Vector3(-standoff, 0, 0) : new THREE.Vector3(0, 0, 0);

          let localTgtQuat: THREE.Quaternion | null = null;
          let barEnd = localTarget.clone();
          let capCenter = localTarget.clone();
          if (part.strut_target_rot && part.strut_target_rot.length >= 4) {
            const worldTgtQuat = new THREE.Quaternion(
              part.strut_target_rot[0],
              part.strut_target_rot[1],
              part.strut_target_rot[2],
              part.strut_target_rot[3],
            ).normalize();
            localTgtQuat = partQuatInv.clone().multiply(worldTgtQuat);
            if (totalDist > 0.24) {
              const capOffset = new THREE.Vector3(standoff, 0, 0).applyQuaternion(localTgtQuat);
              barEnd = localTarget.clone().add(capOffset);
              capCenter = localTarget.clone().addScaledVector(capOffset, 0.5);
            }
          }

          const barVec = barEnd.clone().sub(barStart);
          const barLen = barVec.length();
          const strutColorHex = isFuelLine ? '#b4b4bc' : '#a1a1aa';

          const addProceduralPartMesh = (
            geom: THREE.BufferGeometry,
            pos: THREE.Vector3,
            quat: THREE.Quaternion,
            colorHex: string,
          ): void => {
            const edgesGeo = new THREE.EdgesGeometry(geom, 24);
            vehicleGeometries.push(geom, edgesGeo);

            const matColor = new THREE.Color(colorHex);
            const mat = new THREE.MeshStandardMaterial({
              color: matColor.clone(),
              roughness: 0.42,
              metalness: 0.48,
              polygonOffset: true,
              polygonOffsetFactor: 1,
              polygonOffsetUnits: 1,
              side: THREE.DoubleSide,
            });
            const edgeMat = new THREE.LineBasicMaterial({
              color: 0x18181b,
              transparent: true,
              opacity: 0.46,
            });
            vehicleMaterials.push(mat, edgeMat);

            const mesh = new THREE.Mesh(geom, mat);
            mesh.position.copy(pos);
            mesh.quaternion.copy(quat);
            mesh.userData.uid = part.uid;
            mesh.userData.isCover = false;
            mesh.userData.isShroud = false;
            mesh.userData.isProceduralFairing = false;
            mesh.userData.isInternal = part.is_internal;

            const edges = new THREE.LineSegments(edgesGeo, edgeMat);
            edges.visible = options.edges;
            edges.raycast = () => {
              // Never raycast line segments
            };
            mesh.add(edges);
            group.add(mesh);
            pickableMeshes.push(mesh);

            const triCount = geom.index
              ? Math.floor(geom.index.count / 3)
              : Math.floor((geom.getAttribute('position')?.count ?? 0) / 3);
            totalTriangles += triCount;

            subEntries.push({
              mesh,
              edges,
              mat,
              edgeMat,
              isCover: false,
              isShroud: false,
              isTruss: false,
              isProceduralFairing: false,
              baseColor: matColor,
            });
          };

          if (barLen > 0.01) {
            const barDir = barVec.clone().normalize();
            const barQuat = new THREE.Quaternion().setFromUnitVectors(UP_Y, barDir);
            const barMid = barStart.clone().add(barEnd).multiplyScalar(0.5);
            const barRadius = isFuelLine ? 0.042 : 0.019;
            const barGeom = new THREE.CylinderGeometry(barRadius, barRadius, barLen, isFuelLine ? 12 : 8);
            addProceduralPartMesh(barGeom, barMid, barQuat, strutColorHex);

            // End-cap mounting bracket seated at target surface
            if (isFuelLine) {
              const capGeom = new THREE.CylinderGeometry(0.068, 0.088, 0.11, 12);
              capGeom.rotateZ(-Math.PI * 0.5);
              const capQuat =
                localTgtQuat ??
                new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(-1, 0, 0), barDir);
              addProceduralPartMesh(capGeom, capCenter, capQuat, '#8e96a3');
            } else {
              const capGeom = new THREE.BoxGeometry(0.10, 0.14, 0.075);
              const capQuat =
                localTgtQuat ??
                new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(-1, 0, 0), barDir);
              addProceduralPartMesh(capGeom, capCenter, capQuat, '#8e96a3');
            }
          }
        }
      }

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

  function hideCalloutVisual(
    el: HTMLDivElement | undefined,
    svgG: SVGGElement | undefined,
    cache: CalloutRenderCache,
  ): void {
    if (cache.visible) {
      cache.visible = false;
      if (el) {
        el.style.opacity = '0';
        el.style.pointerEvents = 'none';
      }
      if (svgG) {
        svgG.style.display = 'none';
      }
    }
  }

  function hideShiftLineVisual(): void {
    if (shiftHudCache.visible) {
      shiftHudCache.visible = false;
      if (shiftSvgLine) {
        shiftSvgLine.style.display = 'none';
      }
    }
  }

  function updateCalloutMarkers(): void {
    const showLabels = options.comCol && partEntries.size > 0 && Boolean(activeCam);
    const cam = activeCam;
    if (!showLabels || !cam) {
      hideCalloutVisual(comLabelEl, comSvgG, comHudCache);
      hideCalloutVisual(dryLabelEl, drySvgG, dryHudCache);
      hideCalloutVisual(colLabelEl, colSvgG, colHudCache);
      hideShiftLineVisual();
      return;
    }

    const applyAttitude = Boolean(overlayGroup && attitudeOffsetActive);

    // Project craft 3D centroid for outward radial fan-out
    wtHudWorld.copy(craftCenter);
    if (applyAttitude && overlayGroup) {
      wtHudWorld.applyMatrix4(overlayGroup.matrixWorld);
    }
    projVec.copy(wtHudWorld).project(cam);
    const centX =
      projVec.z >= -1 && projVec.z <= 1
        ? (projVec.x * 0.5 + 0.5) * viewportW
        : viewportW * 0.5;
    const centY =
      projVec.z >= -1 && projVec.z <= 1
        ? (-projVec.y * 0.5 + 0.5) * viewportH
        : viewportH * 0.5;

    // Project craft 3D Box3 (8 corners) into 2D viewport silhouette bounds
    let craftMinX = Infinity;
    let craftMaxX = -Infinity;
    let craftMinY = Infinity;
    let craftMaxY = -Infinity;
    let hasCraftScreenBox = false;
    const bx0 = craftBox.min.x;
    const bx1 = craftBox.max.x;
    const by0 = craftBox.min.y;
    const by1 = craftBox.max.y;
    const bz0 = craftBox.min.z;
    const bz1 = craftBox.max.z;
    for (let ci = 0; ci < 8; ci++) {
      wtHudWorld.set(
        (ci & 1) !== 0 ? bx1 : bx0,
        (ci & 2) !== 0 ? by1 : by0,
        (ci & 4) !== 0 ? bz1 : bz0,
      );
      if (applyAttitude && overlayGroup) {
        wtHudWorld.applyMatrix4(overlayGroup.matrixWorld);
      }
      projVec.copy(wtHudWorld).project(cam);
      if (projVec.z >= -1 && projVec.z <= 1) {
        const sx = (projVec.x * 0.5 + 0.5) * viewportW;
        const sy = (-projVec.y * 0.5 + 0.5) * viewportH;
        if (sx < craftMinX) craftMinX = sx;
        if (sx > craftMaxX) craftMaxX = sx;
        if (sy < craftMinY) craftMinY = sy;
        if (sy > craftMaxY) craftMaxY = sy;
        hasCraftScreenBox = true;
      }
    }
    const boxPad = 14;
    const bMinX = craftMinX - boxPad;
    const bMaxX = craftMaxX + boxPad;
    const bMinY = craftMinY - boxPad;
    const bMaxY = craftMaxY + boxPad;

    interface MarkerNode {
      id: CalloutId;
      order: number;
      el: HTMLDivElement;
      pillEl: HTMLDivElement | undefined;
      svgG: SVGGElement | undefined;
      svgLine: SVGPolylineElement | undefined;
      svgTick: SVGLineElement | undefined;
      svgGlyph: SVGGElement | undefined;
      cache: CalloutRenderCache;
      seedAngle: number;
      ax: number;
      ay: number;
      lx: number;
      ly: number;
      w: number;
      h: number;
    }

    const defs: Array<{
      id: CalloutId;
      order: number;
      worldPos: THREE.Vector3 | null;
      enabled: boolean;
      seedAngle: number;
      el: HTMLDivElement | undefined;
      pillEl: HTMLDivElement | undefined;
      svgG: SVGGElement | undefined;
      svgLine: SVGPolylineElement | undefined;
      svgTick: SVGLineElement | undefined;
      svgGlyph: SVGGElement | undefined;
      cache: CalloutRenderCache;
    }> = [
      {
        id: 'com',
        order: 0,
        worldPos: comWetVec,
        enabled: comWetVec !== null,
        seedAngle: (-145 * Math.PI) / 180,
        el: comLabelEl,
        pillEl: comPillEl,
        svgG: comSvgG,
        svgLine: comSvgLine,
        svgTick: comSvgTick,
        svgGlyph: comSvgGlyph,
        cache: comHudCache,
      },
      {
        id: 'dry',
        order: 1,
        worldPos: comDryVec,
        enabled: showDryMarker && comDryVec !== null,
        seedAngle: (145 * Math.PI) / 180,
        el: dryLabelEl,
        pillEl: dryPillEl,
        svgG: drySvgG,
        svgLine: drySvgLine,
        svgTick: drySvgTick,
        svgGlyph: drySvgGlyph,
        cache: dryHudCache,
      },
      {
        id: 'col',
        order: 2,
        worldPos: colEstVec,
        enabled: colEstVec !== null,
        seedAngle: (-35 * Math.PI) / 180,
        el: colLabelEl,
        pillEl: colPillEl,
        svgG: colSvgG,
        svgLine: colSvgLine,
        svgTick: colSvgTick,
        svgGlyph: colSvgGlyph,
        cache: colHudCache,
      },
    ];

    const nodes: MarkerNode[] = [];
    for (const d of defs) {
      if (!d.enabled || !d.worldPos || !d.el) {
        hideCalloutVisual(d.el, d.svgG, d.cache);
        continue;
      }
      wtHudWorld.copy(d.worldPos);
      if (applyAttitude && overlayGroup) {
        wtHudWorld.applyMatrix4(overlayGroup.matrixWorld);
      }
      projVec.copy(wtHudWorld).project(cam);
      if (projVec.z < -1 || projVec.z > 1) {
        hideCalloutVisual(d.el, d.svgG, d.cache);
        continue;
      }
      const ax = (projVec.x * 0.5 + 0.5) * viewportW;
      const ay = (-projVec.y * 0.5 + 0.5) * viewportH;
      if (ax < -60 || ax > viewportW + 60 || ay < -60 || ay > viewportH + 60) {
        hideCalloutVisual(d.el, d.svgG, d.cache);
        continue;
      }

      if (hoveredCallout !== d.id && d.pillEl) {
        const pw = d.pillEl.offsetWidth;
        const ph = d.pillEl.offsetHeight;
        if (pw > 0 && ph > 0) {
          d.cache.w = pw;
          d.cache.h = ph;
        }
      }

      nodes.push({
        id: d.id,
        order: d.order,
        el: d.el,
        pillEl: d.pillEl,
        svgG: d.svgG,
        svgLine: d.svgLine,
        svgTick: d.svgTick,
        svgGlyph: d.svgGlyph,
        cache: d.cache,
        seedAngle: d.seedAngle,
        ax,
        ay,
        lx: ax,
        ly: ay,
        w: d.cache.w,
        h: d.cache.h,
      });
    }

    if (nodes.length === 0) {
      hideShiftLineVisual();
      return;
    }

    const spread = Math.max(0, Math.min(2, labelSpread));
    const baseRadius = 84;

    // Check if CoM & Dry anchors are virtually coincident on screen
    const comNode = nodes.find((n) => n.id === 'com');
    const dryNode = nodes.find((n) => n.id === 'dry');
    const comDryDist =
      comNode && dryNode ? Math.hypot(dryNode.ax - comNode.ax, dryNode.ay - comNode.ay) : Infinity;
    const comDryCoincident = Boolean(comNode && dryNode) && comDryDist < 24;

    // Dashed Wet-to-Dry CoM shift vector line in SVG
    if (comNode && dryNode && comDryDist >= 2 && shiftSvgLine) {
      const x1 = Math.round(comNode.ax * 10);
      const y1 = Math.round(comNode.ay * 10);
      const x2 = Math.round(dryNode.ax * 10);
      const y2 = Math.round(dryNode.ay * 10);
      if (!shiftHudCache.visible) {
        shiftHudCache.visible = true;
        shiftSvgLine.style.display = 'inline';
      }
      if (
        x1 !== shiftHudCache.x1 ||
        y1 !== shiftHudCache.y1 ||
        x2 !== shiftHudCache.x2 ||
        y2 !== shiftHudCache.y2
      ) {
        shiftHudCache.x1 = x1;
        shiftHudCache.y1 = y1;
        shiftHudCache.x2 = x2;
        shiftHudCache.y2 = y2;
        shiftSvgLine.setAttribute('x1', (x1 * 0.1).toFixed(1));
        shiftSvgLine.setAttribute('y1', (y1 * 0.1).toFixed(1));
        shiftSvgLine.setAttribute('x2', (x2 * 0.1).toFixed(1));
        shiftSvgLine.setAttribute('y2', (y2 * 0.1).toFixed(1));
      }
    } else {
      hideShiftLineVisual();
    }

    for (const n of nodes) {
      const sdx = Math.cos(n.seedAngle);
      const sdy = Math.sin(n.seedAngle);
      const rdx = n.ax - centX;
      const rdy = n.ay - centY;
      const rLen = Math.hypot(rdx, rdy);

      let dirX = sdx;
      let dirY = sdy;

      // Blend outward radial vector with deterministic angular sector when far from centroid
      const suppressRadial = comDryCoincident && (n.id === 'com' || n.id === 'dry');
      if (!suppressRadial && rLen > 10) {
        const t = Math.min(1, (rLen - 10) / 48);
        const blend = t * t * (3 - 2 * t) * 0.72;
        const ux = (rdx / rLen) * blend + sdx * (1 - blend);
        const uy = (rdy / rLen) * blend + sdy * (1 - blend);
        const uLen = Math.hypot(ux, uy);
        if (uLen > 0.15) {
          dirX = ux / uLen;
          dirY = uy / uLen;
        }
      }

      const minClear = Math.hypot(dirX * (n.w * 0.5 + 8), dirY * (n.h * 0.5 + 8));
      let radius = minClear;
      if (spread > 0) {
        let tExit = 0;
        if (hasCraftScreenBox) {
          const tx =
            dirX > 1e-5
              ? (bMaxX - n.ax) / dirX
              : dirX < -1e-5
                ? (bMinX - n.ax) / dirX
                : Infinity;
          const ty =
            dirY > 1e-5
              ? (bMaxY - n.ay) / dirY
              : dirY < -1e-5
                ? (bMinY - n.ay) / dirY
                : Infinity;
          const rawExit = Math.min(tx, ty);
          if (Number.isFinite(rawExit) && rawExit > 0) {
            tExit = rawExit;
          }
        }
        const silWeight = Math.min(1, spread / 0.5);
        const silTarget = tExit + Math.max(0, 24 + 48 * (spread - 0.5));
        const blendedSil = minClear + Math.max(0, silTarget - minClear) * silWeight;
        radius = Math.max(minClear + baseRadius * spread, blendedSil);
      }
      n.lx = n.ax + dirX * radius;
      n.ly = n.ay + dirY * radius;
    }

    // Fast deterministic pairwise collision-resolution + viewport clamping
    const padX = 10;
    const padY = 8;
    const margin = 16;
    const minY = margin;
    const maxY = Math.max(minY + 32, viewportH - 48);

    for (let iter = 0; iter < 10; iter++) {
      for (let i = 0; i < nodes.length; i++) {
        const a = nodes[i];
        for (let j = i + 1; j < nodes.length; j++) {
          const b = nodes[j];
          const dx = b.lx - a.lx;
          const dy = b.ly - a.ly;
          const ovX = (a.w + b.w) * 0.5 + padX - Math.abs(dx);
          const ovY = (a.h + b.h) * 0.5 + padY - Math.abs(dy);
          if (ovX > 0 && ovY > 0) {
            if (ovY <= ovX * 1.2) {
              const dirY = Math.abs(dy) > 0.5 ? (dy > 0 ? 1 : -1) : a.order < b.order ? 1 : -1;
              const push = ovY * 0.54;
              a.ly -= dirY * push;
              b.ly += dirY * push;
            } else {
              const dirX = Math.abs(dx) > 0.5 ? (dx > 0 ? 1 : -1) : a.order < b.order ? 1 : -1;
              const push = ovX * 0.54;
              a.lx -= dirX * push;
              b.lx += dirX * push;
            }
          }
        }
      }

      // Avoid sitting directly on top of another marker's anchor glyph when spread > 0
      if (spread > 0.12) {
        for (let i = 0; i < nodes.length; i++) {
          const a = nodes[i];
          for (let j = 0; j < nodes.length; j++) {
            const dot = nodes[j];
            const dx = a.lx - dot.ax;
            const dy = a.ly - dot.ay;
            const ovX = a.w * 0.5 + 12 - Math.abs(dx);
            const ovY = a.h * 0.5 + 12 - Math.abs(dy);
            if (ovX > 0 && ovY > 0) {
              const dirY = Math.abs(dy) > 0.5 ? (dy > 0 ? 1 : -1) : a.order % 2 === 0 ? -1 : 1;
              a.ly += dirY * ovY * 0.45;
            }
          }
        }
      }

      for (let i = 0; i < nodes.length; i++) {
        const n = nodes[i];
        const halfW = n.w * 0.5;
        const halfH = n.h * 0.5;
        n.lx = Math.max(margin + halfW, Math.min(viewportW - margin - halfW, n.lx));
        n.ly = Math.max(minY + halfH, Math.min(maxY - halfH, n.ly));
      }
    }

    // Apply DOM + SVG updates with dirty-checking
    for (const n of nodes) {
      const c = n.cache;
      const toRight = n.lx >= n.ax;
      const tx = toRight ? n.lx - n.w * 0.5 : n.lx + n.w * 0.5;
      const ty = n.ly;
      const dxEdge = Math.abs(tx - n.ax);
      const dist = Math.hypot(tx - n.ax, ty - n.ay);
      const shelf = Math.min(12, Math.max(0, dxEdge * 0.35));
      const hasElbow = shelf >= 4 && dist > 12;
      const ex = toRight ? tx - shelf : tx + shelf;
      const ey = ty;

      const ax10 = Math.round(n.ax * 10);
      const ay10 = Math.round(n.ay * 10);
      const lx10 = Math.round(n.lx * 10);
      const ly10 = Math.round(n.ly * 10);
      const tx10 = Math.round(tx * 10);
      const ty10 = Math.round(ty * 10);
      const ex10 = Math.round(ex * 10);
      const ey10 = Math.round(ey * 10);
      const alignX: 'left' | 'right' = n.lx > viewportW - 268 ? 'right' : 'left';
      const alignY: 'top' | 'bottom' = n.ly > viewportH - 168 ? 'bottom' : 'top';

      if (!c.visible) {
        c.visible = true;
        n.el.style.opacity = '1';
        n.el.style.pointerEvents = 'auto';
        if (n.svgG) n.svgG.style.display = 'inline';
      }

      if (lx10 !== c.lx10 || ly10 !== c.ly10) {
        c.lx10 = lx10;
        c.ly10 = ly10;
        n.el.style.transform = `translate3d(${(lx10 * 0.1).toFixed(1)}px, ${(ly10 * 0.1).toFixed(1)}px, 0) translate(-50%, -50%)`;
      }

      if (alignX !== c.alignX) {
        c.alignX = alignX;
        n.el.style.setProperty('--card-left', alignX === 'right' ? 'auto' : '0');
        n.el.style.setProperty('--card-right', alignX === 'right' ? '0' : 'auto');
      }
      if (alignY !== c.alignY) {
        c.alignY = alignY;
        n.el.style.setProperty('--card-top', alignY === 'bottom' ? 'auto' : '0');
        n.el.style.setProperty('--card-bottom', alignY === 'bottom' ? '0' : 'auto');
      }

      const anchorChanged = ax10 !== c.ax10 || ay10 !== c.ay10;
      const geomChanged =
        anchorChanged ||
        tx10 !== c.tx10 ||
        ty10 !== c.ty10 ||
        ex10 !== c.ex10 ||
        ey10 !== c.ey10 ||
        hasElbow !== c.hasElbow;

      if (geomChanged) {
        c.ax10 = ax10;
        c.ay10 = ay10;
        c.tx10 = tx10;
        c.ty10 = ty10;
        c.ex10 = ex10;
        c.ey10 = ey10;
        c.hasElbow = hasElbow;

        const axStr = (ax10 * 0.1).toFixed(1);
        const ayStr = (ay10 * 0.1).toFixed(1);
        const txStr = (tx10 * 0.1).toFixed(1);
        const tyStr = (ty10 * 0.1).toFixed(1);

        if (n.svgLine) {
          if (hasElbow) {
            const exStr = (ex10 * 0.1).toFixed(1);
            const eyStr = (ey10 * 0.1).toFixed(1);
            n.svgLine.setAttribute('points', `${axStr},${ayStr} ${exStr},${eyStr} ${txStr},${tyStr}`);
          } else {
            n.svgLine.setAttribute('points', `${axStr},${ayStr} ${txStr},${tyStr}`);
          }
        }
        if (n.svgTick) {
          n.svgTick.setAttribute('x1', txStr);
          n.svgTick.setAttribute('y1', (ty - 3).toFixed(1));
          n.svgTick.setAttribute('x2', txStr);
          n.svgTick.setAttribute('y2', (ty + 3).toFixed(1));
        }
        if (anchorChanged && n.svgGlyph) {
          n.svgGlyph.setAttribute('transform', `translate(${axStr},${ayStr})`);
        }
      }
    }
  }

  onMount(() => {
    const container = hostEl;
    if (!container) return;

    const r = new THREE.WebGLRenderer({
      antialias: true,
      alpha: false,
      powerPreference: 'high-performance',
    });
    r.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    r.toneMapping = THREE.ACESFilmicToneMapping;
    r.toneMappingExposure = 1.06;
    r.domElement.style.width = '100%';
    r.domElement.style.height = '100%';
    r.domElement.style.display = 'block';
    container.appendChild(r.domElement);
    renderer = r;

    const sc = new THREE.Scene();
    sc.background = new THREE.Color(0x09090b);
    scene = sc;

    // Neutral studio 3-point + hemisphere lighting
    const hemi = new THREE.HemisphereLight(0xf4f4f5, 0x18181b, 0.95);
    const key = new THREE.DirectionalLight(0xffffff, 1.55);
    key.position.set(14, 22, -16);
    const fill = new THREE.DirectionalLight(0xd4d4d8, 0.65);
    fill.position.set(-18, 10, 14);
    const rim = new THREE.DirectionalLight(0xa1a1aa, 0.45);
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

    for (const c of [comHudCache, dryHudCache, colHudCache]) {
      c.visible = false;
      c.ax10 = NaN;
      c.ay10 = NaN;
      c.lx10 = NaN;
      c.ly10 = NaN;
      c.tx10 = NaN;
      c.ty10 = NaN;
      c.ex10 = NaN;
      c.ey10 = NaN;
    }
    shiftHudCache.visible = false;
    shiftHudCache.x1 = NaN;
    shiftHudCache.y1 = NaN;
    shiftHudCache.x2 = NaN;
    shiftHudCache.y2 = NaN;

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
        updateCalloutMarkers();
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

  let lastDocRef: ActiveDocument | null = null;
  $effect(() => {
    const current = doc;
    if (mounted && renderer && current !== lastDocRef) {
      lastDocRef = current;
      hoveredCallout = null;
      void loadDocumentScene(current);
    }
  });

  $effect(() => {
    if (!options.comCol) {
      hoveredCallout = null;
    }
  });

  $effect(() => {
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

  $effect(() => {
    const ct = animState.categoryTargets;
    const po = animState.partOverrides;
    for (const k in ct) void ct[k as AnimCategory];
    for (const k in po) {
      void po[k]?.target;
      void po[k]?.instant;
    }
    syncAnimationTargets(animState);
  });

  $effect(() => {
    syncCameraMode(options.ortho);
  });

  $effect(() => {
    if (visible && mounted) {
      syncViewportSize();
      requestAnimationFrame(() => {
        syncViewportSize();
      });
    }
  });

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
  class="relative w-full h-full overflow-hidden bg-background select-none"
>
  <!-- SVG Hairline Leader Lines & Option 01 Aviation Schematic Anchor Glyphs -->
  <svg
    class="pointer-events-none absolute inset-0 w-full h-full z-10 overflow-visible"
    aria-hidden="true"
  >
    <!-- Wet-to-Dry CoM Shift Connector -->
    <line
      bind:this={shiftSvgLine}
      style="display: none;"
      stroke="rgba(212, 212, 216, 0.55)"
      stroke-width="1"
      stroke-dasharray="3 2.5"
    />

    <!-- CoM Leader & 14px Aerospace Quartered CG Disc -->
    <g bind:this={comSvgG} style="display: none;">
      <polyline
        bind:this={comSvgLine}
        fill="none"
        stroke={hoveredCallout === 'com' ? '#fafafa' : 'rgba(250, 250, 250, 0.42)'}
        stroke-width={hoveredCallout === 'com' ? '1.5' : '1'}
      />
      <line
        bind:this={comSvgTick}
        stroke={hoveredCallout === 'com' ? '#fafafa' : 'rgba(250, 250, 250, 0.55)'}
        stroke-width={hoveredCallout === 'com' ? '1.5' : '1'}
      />
      <g bind:this={comSvgGlyph}>
        <circle r="6.5" fill="#09090b" />
        <path
          d="M0,0 L0,-6.5 A6.5,6.5 0 0,1 6.5,0 Z M0,0 L0,6.5 A6.5,6.5 0 0,1 -6.5,0 Z"
          fill="#f59e0b"
        />
        <circle
          r="6.5"
          fill="none"
          stroke={hoveredCallout === 'com' ? '#fafafa' : '#f59e0b'}
          stroke-width="1.4"
        />
      </g>
    </g>

    <!-- Dry CoM Leader & 12px Hollow Dashed Ring -->
    <g bind:this={drySvgG} style="display: none;">
      <polyline
        bind:this={drySvgLine}
        fill="none"
        stroke={hoveredCallout === 'dry' ? '#fafafa' : 'rgba(250, 250, 250, 0.42)'}
        stroke-width={hoveredCallout === 'dry' ? '1.5' : '1'}
      />
      <line
        bind:this={drySvgTick}
        stroke={hoveredCallout === 'dry' ? '#fafafa' : 'rgba(250, 250, 250, 0.55)'}
        stroke-width={hoveredCallout === 'dry' ? '1.5' : '1'}
      />
      <g bind:this={drySvgGlyph}>
        <circle
          r="5.5"
          fill="#09090b"
          stroke={hoveredCallout === 'dry' ? '#fafafa' : '#d4d4d8'}
          stroke-width="1.2"
          stroke-dasharray="2.5 1.8"
        />
        <circle r="1.6" fill="#d4d4d8" />
      </g>
    </g>

    <!-- CoL Leader & 13px Ring + Lift Chevron -->
    <g bind:this={colSvgG} style="display: none;">
      <polyline
        bind:this={colSvgLine}
        fill="none"
        stroke={hoveredCallout === 'col' ? '#fafafa' : 'rgba(250, 250, 250, 0.42)'}
        stroke-width={hoveredCallout === 'col' ? '1.5' : '1'}
      />
      <line
        bind:this={colSvgTick}
        stroke={hoveredCallout === 'col' ? '#fafafa' : 'rgba(250, 250, 250, 0.55)'}
        stroke-width={hoveredCallout === 'col' ? '1.5' : '1'}
      />
      <g bind:this={colSvgGlyph}>
        <path
          d="M0,-6 V-16 M-2.5,-13 L0,-16 L2.5,-13"
          fill="none"
          stroke={hoveredCallout === 'col' ? '#fafafa' : '#38bdf8'}
          stroke-width="1.3"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
        <circle
          r="6"
          fill="#09090b"
          stroke={hoveredCallout === 'col' ? '#fafafa' : '#38bdf8'}
          stroke-width="1.4"
        />
        <circle r="2" fill="#38bdf8" />
      </g>
    </g>
  </svg>

  <!-- Exploded Callout Tags with Hover Expansion -->
  <div class="pointer-events-none absolute inset-0 overflow-hidden z-20">
    <!-- CoM Callout -->
    <div
      bind:this={comLabelEl}
      role="group"
      aria-label="Center of Mass (Wet)"
      data-align-x="left"
      data-align-y="top"
      class="callout-wrap absolute top-0 left-0 transition-opacity duration-100 {hoveredCallout === 'com'
        ? 'z-30'
        : 'z-10'}"
      style="opacity: 0; pointer-events: none;"
      onmouseenter={() => {
        hoveredCallout = 'com';
        pointerTooltip = null;
      }}
      onmouseleave={() => {
        if (hoveredCallout === 'com') hoveredCallout = null;
      }}
    >
      <div
        bind:this={comPillEl}
        class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-sm text-[10.5px] tabular-mono font-semibold bg-card/94 border text-foreground shadow-md whitespace-nowrap cursor-default transition-colors {hoveredCallout === 'com'
          ? 'border-zinc-400 bg-popover'
          : 'border-border'}"
      >
        <span class="w-1.5 h-1.5 rounded-full shrink-0" style="background: #f59e0b;"></span>
        <span>CoM</span>
      </div>

      {#if hoveredCallout === 'com' && doc}
        <div
          class="callout-card w-[238px] rounded-md bg-popover/96 border border-zinc-500/80 shadow-2xl backdrop-blur-sm p-2.5 text-left"
        >
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-1.5 min-w-0">
              <span class="w-2 h-2 rounded-full shrink-0" style="background: #f59e0b;"></span>
              <span class="text-[11.5px] font-semibold text-foreground truncate">
                Center of Mass (Wet)
              </span>
            </div>
            <span class="tabular-mono text-[9.5px] px-1 py-0.5 rounded-sm bg-secondary border border-border text-muted-foreground shrink-0">
              CoM
            </span>
          </div>
          <p class="mt-1 text-[11px] leading-snug text-muted-foreground">
            Balance point at full propellant load.
          </p>
          <div class="mt-2 pt-2 border-t border-border/80 grid grid-cols-2 gap-2 text-[10.5px]">
            <div>
              <div class="text-[9.5px] uppercase tracking-wider text-zinc-500">Wet Mass</div>
              <div class="tabular-mono font-semibold text-foreground">
                {doc.metrics.wet_mass_t.toFixed(2)} t
              </div>
            </div>
            <div>
              <div class="text-[9.5px] uppercase tracking-wider text-zinc-500">Coords (m)</div>
              <div class="tabular-mono font-medium text-foreground">
                [{doc.metrics.com_wet[0].toFixed(2)}, {doc.metrics.com_wet[1].toFixed(2)}, {doc.metrics.com_wet[2].toFixed(2)}]
              </div>
            </div>
          </div>
        </div>
      {/if}
    </div>

    <!-- Dry CoM Callout -->
    <div
      bind:this={dryLabelEl}
      role="group"
      aria-label="Dry Center of Mass (0% Fuel)"
      data-align-x="left"
      data-align-y="top"
      class="callout-wrap absolute top-0 left-0 transition-opacity duration-100 {hoveredCallout === 'dry'
        ? 'z-30'
        : 'z-10'}"
      style="opacity: 0; pointer-events: none;"
      onmouseenter={() => {
        hoveredCallout = 'dry';
        pointerTooltip = null;
      }}
      onmouseleave={() => {
        if (hoveredCallout === 'dry') hoveredCallout = null;
      }}
    >
      <div
        bind:this={dryPillEl}
        class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-sm text-[10.5px] tabular-mono font-semibold bg-card/94 border text-foreground shadow-md whitespace-nowrap cursor-default transition-colors {hoveredCallout === 'dry'
          ? 'border-zinc-400 bg-popover'
          : 'border-border'}"
      >
        <span class="w-1.5 h-1.5 rounded-full shrink-0" style="background: #a1a1aa;"></span>
        <span>Dry</span>
      </div>

      {#if hoveredCallout === 'dry' && doc}
        <div
          class="callout-card w-[244px] rounded-md bg-popover/96 border border-zinc-500/80 shadow-2xl backdrop-blur-sm p-2.5 text-left"
        >
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-1.5 min-w-0">
              <span class="w-2 h-2 rounded-full shrink-0" style="background: #a1a1aa;"></span>
              <span class="text-[11.5px] font-semibold text-foreground truncate">
                Dry Center of Mass (0% Fuel)
              </span>
            </div>
            <span class="tabular-mono text-[9.5px] px-1 py-0.5 rounded-sm bg-secondary border border-border text-muted-foreground shrink-0">
              Dry
            </span>
          </div>
          <p class="mt-1 text-[11px] leading-snug text-muted-foreground">
            Balance point after propellant burn; check shift vs wet CoM.
          </p>
          <div class="mt-2 pt-2 border-t border-border/80 grid grid-cols-2 gap-2 text-[10.5px]">
            <div>
              <div class="text-[9.5px] uppercase tracking-wider text-zinc-500">Dry Mass</div>
              <div class="tabular-mono font-semibold text-foreground">
                {doc.metrics.dry_mass_t.toFixed(2)} t
              </div>
            </div>
            <div>
              <div class="text-[9.5px] uppercase tracking-wider text-zinc-500">CoM Shift</div>
              <div class="tabular-mono font-semibold text-foreground">
                {doc.metrics.com_shift_cm.toFixed(1)} cm
              </div>
            </div>
          </div>
        </div>
      {/if}
    </div>

    <!-- CoL Callout -->
    <div
      bind:this={colLabelEl}
      role="group"
      aria-label="Center of Lift"
      data-align-x="left"
      data-align-y="top"
      class="callout-wrap absolute top-0 left-0 transition-opacity duration-100 {hoveredCallout === 'col'
        ? 'z-30'
        : 'z-10'}"
      style="opacity: 0; pointer-events: none;"
      onmouseenter={() => {
        hoveredCallout = 'col';
        pointerTooltip = null;
      }}
      onmouseleave={() => {
        if (hoveredCallout === 'col') hoveredCallout = null;
      }}
    >
      <div
        bind:this={colPillEl}
        class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-sm text-[10.5px] tabular-mono font-semibold bg-card/94 border text-foreground shadow-md whitespace-nowrap cursor-default transition-colors {hoveredCallout === 'col'
          ? 'border-zinc-400 bg-popover'
          : 'border-border'}"
      >
        <span class="w-1.5 h-1.5 rounded-full shrink-0" style="background: #38bdf8;"></span>
        <span>CoL</span>
      </div>

      {#if hoveredCallout === 'col' && doc}
        <div
          class="callout-card w-[244px] rounded-md bg-popover/96 border border-zinc-500/80 shadow-2xl backdrop-blur-sm p-2.5 text-left"
        >
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-1.5 min-w-0">
              <span class="w-2 h-2 rounded-full shrink-0" style="background: #38bdf8;"></span>
              <span class="text-[11.5px] font-semibold text-foreground truncate">
                Center of Lift
              </span>
            </div>
            <span class="tabular-mono text-[9.5px] px-1 py-0.5 rounded-sm bg-secondary border border-border text-muted-foreground shrink-0">
              CoL
            </span>
          </div>
          <p class="mt-1 text-[11px] leading-snug text-muted-foreground">
            Aerodynamic lift center; should sit aft of CoM for passive stability.
          </p>
          <div class="mt-2 pt-2 border-t border-border/80 grid grid-cols-2 gap-2 text-[10.5px]">
            <div>
              <div class="text-[9.5px] uppercase tracking-wider text-zinc-500">Static Margin</div>
              {#if activeStaticMarginM !== null}
                <div
                  class="tabular-mono font-semibold {activeStaticMarginM > 0
                    ? 'text-green-300'
                    : 'text-red-300'}"
                >
                  {activeStaticMarginM >= 0 ? '+' : ''}{activeStaticMarginM.toFixed(2)} m
                </div>
              {:else}
                <div class="tabular-mono font-medium text-muted-foreground">N/A</div>
              {/if}
            </div>
            {#if doc.metrics.col_est}
              <div>
                <div class="text-[9.5px] uppercase tracking-wider text-zinc-500">Coords (m)</div>
                <div class="tabular-mono font-medium text-foreground">
                  [{doc.metrics.col_est[0].toFixed(2)}, {doc.metrics.col_est[1].toFixed(2)}, {doc.metrics.col_est[2].toFixed(2)}]
                </div>
              </div>
            {/if}
          </div>
        </div>
      {/if}
    </div>
  </div>

  <!-- Loading indicator -->
  {#if loadingProgress}
    <div
      class="pointer-events-none absolute top-4 left-1/2 -translate-x-1/2 z-20 flex items-center gap-2 px-3 py-1.5 rounded-md bg-popover/95 border border-border backdrop-blur-sm text-xs tabular-mono text-foreground shadow-xl"
    >
      <Loader2 class="w-3.5 h-3.5 animate-spin text-muted-foreground" />
      <span class="text-muted-foreground">Loading meshes</span>
      <span class="text-foreground font-medium">
        {loadingProgress.loaded}/{loadingProgress.total}
      </span>
    </div>
  {/if}

  <!-- Hover tooltip pill -->
  {#if pointerTooltip}
    <div
      class="pointer-events-none absolute z-20 max-w-xs px-2.5 py-1.5 rounded-md bg-popover/95 border border-border shadow-2xl backdrop-blur-sm"
      style="left: {Math.min(Math.max(12, pointerTooltip.x + 14), Math.max(12, viewportW - 240))}px; top: {Math.min(Math.max(12, pointerTooltip.y + 14), Math.max(12, viewportH - 64))}px;"
    >
      <div class="flex items-center gap-1.5 text-xs font-medium text-foreground leading-tight">
        {#if pointerTooltip.part.callout != null}
          <span
            class="px-1.5 py-0.5 rounded-sm bg-secondary border border-border text-[10px] tabular-mono text-foreground shrink-0"
          >
            #{pointerTooltip.part.callout}
          </span>
        {/if}
        <span class="truncate">{pointerTooltip.part.title}</span>
      </div>
      <div class="mt-0.5 flex items-center gap-2 text-[11px] tabular-mono text-muted-foreground">
        <span>{formatMass(pointerTooltip.part.mass_wet)}</span>
        <span class="text-zinc-700">·</span>
        <span>{pointerTooltip.part.symmetry}</span>
        {#if pointerTooltip.part.is_internal}
          <span class="text-amber-300">Internal</span>
        {/if}
      </div>
    </div>
  {/if}

  <!-- Bottom-left stack: Wind Tunnel HUD & Control Axes Legend -->
  {#if windTunnel?.enabled || options.axes}
    <div class="pointer-events-none absolute bottom-4 left-5 z-10 flex flex-col items-start gap-2">
      {#if windTunnel?.enabled}
        <div
          class="flex flex-wrap items-center gap-2.5 px-3 py-1.5 rounded-md bg-popover/92 border border-border backdrop-blur-sm text-[11px] tabular-mono shadow-lg"
        >
          <span class="inline-flex items-center gap-1.5 text-foreground font-semibold">
            <span class="w-1.5 h-1.5 rounded-full bg-foreground animate-pulse"></span>
            <span>WIND TUNNEL</span>
          </span>
          {#if aeroResult}
            <span class="text-zinc-700">|</span>
            <span
              class="font-semibold {aeroResult.stabilityGrade === 'STABLE'
                ? 'text-green-300'
                : aeroResult.stabilityGrade === 'UNSTABLE'
                  ? 'text-red-300'
                  : aeroResult.stabilityGrade === 'SLUGGISH'
                    ? 'text-amber-200'
                    : 'text-foreground'}"
            >
              {aeroResult.stabilityGrade}
            </span>
            <span class="text-muted-foreground">
              M{aeroResult.atmo.mach.toFixed(2)} · AoA {windTunnel.aoaDeg >= 0 ? '+' : ''}{windTunnel.aoaDeg.toFixed(1)}°
            </span>
          {/if}
          <span class="text-muted-foreground hidden md:inline">
            · WASD Pitch/Yaw · QE Roll · Space AB
          </span>
          <div class="flex items-center gap-2 pl-2 border-l border-border">
            {#each [
              { label: 'P', val: liveStick.pitch, color: '#f59e0b' },
              { label: 'R', val: liveStick.roll, color: '#fafafa' },
              { label: 'Y', val: liveStick.yaw, color: '#22c55e' },
            ] as bar (bar.label)}
              <div class="flex items-center gap-1">
                <span class="text-[10px] text-muted-foreground">{bar.label}</span>
                <div class="relative w-10 h-1.5 rounded-full bg-secondary overflow-hidden border border-border">
                  <div class="absolute left-1/2 top-0 bottom-0 w-px bg-zinc-600"></div>
                  {#if Math.abs(bar.val) > 0.01}
                    <div
                      class="absolute top-0 bottom-0"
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
          class="flex flex-wrap items-center gap-2.5 px-3 py-1.5 rounded-md bg-popover/90 border border-border backdrop-blur-sm text-[11px] tabular-mono text-foreground"
        >
          <span class="text-muted-foreground uppercase tracking-wider text-[10px]">Axes</span>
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
    class="pointer-events-none absolute bottom-4 right-5 z-10 flex items-center gap-2 px-2.5 py-1 rounded-md bg-card/85 border border-border backdrop-blur-sm text-[11px] tabular-mono text-muted-foreground"
  >
    <span class="text-foreground font-medium">{options.ortho ? 'ORTHO' : 'PERSP'}</span>
    <span class="text-zinc-700">·</span>
    <span>LMB Orbit · RMB Pan · DblClick Focus</span>
  </div>
</div>

<style>
  .callout-card {
    position: absolute;
    top: var(--card-top, 0);
    bottom: var(--card-bottom, auto);
    left: var(--card-left, 0);
    right: var(--card-right, auto);
    z-index: 2;
    animation: callout-pop 110ms cubic-bezier(0.16, 1, 0.3, 1);
  }
  @keyframes callout-pop {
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
