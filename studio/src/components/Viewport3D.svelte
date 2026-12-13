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
    AnimCategory,
    AnimControlState,
    CameraPreset,
    CameraRequest,
    MeshAnimation,
    MeshData,
    MeshSubmesh,
    PartAnimationInfo,
    PartAnimationsMap,
    StudioPart,
    ViewportOptions,
    ViewportStats,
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

  interface PartRenderEntry {
    part: StudioPart;
    group: THREE.Group;
    submeshes: SubmeshRenderEntry[];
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
  let vehicleGroup: THREE.Group | null = null;
  let overlayGroup: THREE.Group | null = null;
  let gridGroup: THREE.Group | null = null;

  let partEntries = new Map<string, PartRenderEntry>();
  let pickableMeshes: THREE.Mesh[] = [];
  let animTracks: AnimTrackRuntime[] = [];
  let vehicleGeometries: THREE.BufferGeometry[] = [];
  let vehicleMaterials: THREE.Material[] = [];
  let overlayDisposables: Array<THREE.BufferGeometry | THREE.Material> = [];
  let gridDisposables: Array<THREE.BufferGeometry | THREE.Material> = [];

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

  function clearVehicle(): void {
    if (vehicleGroup) {
      while (vehicleGroup.children.length > 0) {
        vehicleGroup.remove(vehicleGroup.children[0]);
      }
    }
    disposeList(vehicleGeometries);
    disposeList(vehicleMaterials);
    partEntries.clear();
    pickableMeshes = [];
    animTracks = [];
    hasInternalParts = false;
    pointerTooltip = null;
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
    if (gridGroup) gridGroup.visible = options.grid;
  }

  async function loadDocumentScene(activeDoc: ActiveDocument | null): Promise<void> {
    const gen = ++loadGeneration;
    clearVehicle();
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

    for (const part of activeDoc.parts) {
      const group = new THREE.Group();
      group.position.set(part.pos[0], part.pos[1], part.pos[2]);
      group.quaternion.set(part.rot[0], part.rot[1], part.rot[2], part.rot[3]);
      group.scale.set(part.scale[0], part.scale[1], part.scale[2]);
      group.userData.uid = part.uid;

      const baseHex = roleColor(part.role);
      const isMetallic =
        part.role === 'engine' || part.role === 'intake' || part.role === 'gear';
      const subEntries: SubmeshRenderEntry[] = [];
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

        if (bs.animId && bs.animSamples && bs.animSamples.length > 0) {
          let list = meshesByAnimId.get(bs.animId);
          if (!list) {
            list = [];
            meshesByAnimId.set(bs.animId, list);
          }
          list.push({ mesh, samples: bs.animSamples });
          if (bs.baseTransform && bs.baseTransform.length >= 10) {
            applyTrsTuple(mesh, bs.baseTransform);
          }
        } else if (bs.baseTransform && bs.baseTransform.length >= 10) {
          applyTrsTuple(mesh, bs.baseTransform);
        }

        group.add(mesh);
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
      partEntries.set(part.uid, { part, group, submeshes: subEntries });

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
  ): void {
    if (!el) return;
    if (!show || !worldPos || !activeCam) {
      el.style.opacity = '0';
      return;
    }
    projVec.copy(worldPos).project(activeCam);
    if (projVec.z < -1 || projVec.z > 1) {
      el.style.opacity = '0';
      return;
    }
    const sx = (projVec.x * 0.5 + 0.5) * viewportW;
    const sy = (-projVec.y * 0.5 + 0.5) * viewportH;
    el.style.opacity = '1';
    el.style.transform = `translate3d(${sx.toFixed(1)}px, ${(sy - 18).toFixed(1)}px, 0) translate(-50%, -100%)`;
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

    vehicleGroup = new THREE.Group();
    overlayGroup = new THREE.Group();
    gridGroup = new THREE.Group();
    sc.add(gridGroup, vehicleGroup, overlayGroup);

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

    const animate = (now: number): void => {
      rafId = requestAnimationFrame(animate);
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

      controls?.update();

      if (renderer && scene && activeCam) {
        renderer.render(scene, activeCam);
        const showLabels = options.comCol && partEntries.size > 0;
        updateHudMarker(comLabelEl, comWetVec, showLabels);
        updateHudMarker(dryLabelEl, comDryVec, showLabels && showDryMarker);
        updateHudMarker(colLabelEl, colEstVec, showLabels && colEstVec !== null);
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
      vehicleGroup = null;
      overlayGroup = null;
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

  <!-- Control Axes Legend (bottom-left when Axes overlay enabled) -->
  {#if options.axes}
    <div
      class="pointer-events-none absolute bottom-3 left-3 z-10 flex flex-wrap items-center gap-2 px-2.5 py-1.5 rounded-lg bg-base-100/85 border border-base-content/12 backdrop-blur-sm text-[11px] font-mono"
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

  <!-- Subtle CAD projection & navigation hint chip (bottom-right) -->
  <div
    class="pointer-events-none absolute bottom-3 right-3 z-10 flex items-center gap-2 px-2 py-1 rounded bg-base-100/75 border border-base-content/10 text-[10px] font-mono text-base-content/55"
  >
    <span class="text-primary">{options.ortho ? 'ORTHO' : 'PERSP'}</span>
    <span>·</span>
    <span>LMB Orbit · RMB Pan · DblClick Focus</span>
  </div>
</div>
