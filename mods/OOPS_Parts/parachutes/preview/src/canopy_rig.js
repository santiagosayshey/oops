import * as THREE from 'three';

const _vA = new THREE.Vector3();
const _vB = new THREE.Vector3();
const _vC = new THREE.Vector3();
const _vD = new THREE.Vector3();
const _upRef = new THREE.Vector3(0, 1, 0);
const _altRef = new THREE.Vector3(1, 0, 0);

/**
 * Compute deterministic orthonormal basis (right, up, axis) around unit `axis`.
 * Uses a continuous reference vector `hintUp` to prevent roll flips.
 */
function buildFrame(axis, hintUp, outRight, outUp) {
  outRight.crossVectors(hintUp, axis);
  if (outRight.lengthSq() < 1e-5) {
    const fallback = Math.abs(axis.y) < 0.9 ? _upRef : _altRef;
    outRight.crossVectors(fallback, axis);
  }
  outRight.normalize();
  outUp.crossVectors(axis, outRight).normalize();
}

/**
 * Evaluate quadratic Bezier point P(t) = (1-t)^2 P0 + 2(1-t)t P1 + t^2 P2.
 */
function quadBezier(p0, p1, p2, t, out) {
  const it = 1 - t;
  const a = it * it;
  const b = 2 * it * t;
  const c = t * t;
  out.set(
    a * p0.x + b * p1.x + c * p2.x,
    a * p0.y + b * p1.y + c * p2.y,
    a * p0.z + b * p1.z + c * p2.z
  );
  return out;
}

/**
 * Optional vector & clearance visualizer matching OOPS_Parts.dll debug geometry:
 *   - Translucent clearance ring (radius * (1 + cushion)) at canopy crown
 *   - Aero drag arrow (cyan), gravity droop arrow (amber), repulsion push arrow (magenta)
 */
function createDebugOverlay(radius, parent) {
  const group = new THREE.Group();
  group.visible = false;
  parent.add(group);

  const ringGeo = new THREE.RingGeometry(0.96, 1.0, 36);
  const ringMat = new THREE.MeshBasicMaterial({
    color: '#38bdf8',
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.48,
    depthWrite: false,
  });
  const ring = new THREE.Mesh(ringGeo, ringMat);
  group.add(ring);

  const aeroArrow = new THREE.ArrowHelper(new THREE.Vector3(0, 1, 0), new THREE.Vector3(), 4, 0x38bdf8, 0.8, 0.45);
  const repArrow = new THREE.ArrowHelper(new THREE.Vector3(1, 0, 0), new THREE.Vector3(), 3, 0xf472b6, 0.75, 0.45);
  const gravArrow = new THREE.ArrowHelper(new THREE.Vector3(0, -1, 0), new THREE.Vector3(), 3, 0xfbbf24, 0.75, 0.45);
  group.add(aeroArrow, repArrow, gravArrow);

  return {
    group,
    update({ visible, center, axis, clearanceRadius, clipping, aeroVec, repVec, gravVec }) {
      group.visible = visible;
      if (!visible) return;
      ring.position.copy(center);
      ring.scale.setScalar(Math.max(0.2, clearanceRadius));
      ring.lookAt(center.x + axis.x, center.y + axis.y, center.z + axis.z);
      ringMat.color.set(clipping ? '#ef4444' : '#34d399');

      aeroArrow.position.copy(center);
      const aLen = aeroVec.length();
      if (aLen > 0.05) {
        aeroArrow.visible = true;
        aeroArrow.setDirection(_vA.copy(aeroVec).normalize());
        aeroArrow.setLength(Math.min(7, aLen * 2.2), 0.75, 0.4);
      } else {
        aeroArrow.visible = false;
      }

      repArrow.position.copy(center);
      const rLen = repVec.length();
      if (rLen > 0.05) {
        repArrow.visible = true;
        repArrow.setDirection(_vA.copy(repVec).normalize());
        repArrow.setLength(Math.min(6, rLen * 4.5), 0.7, 0.4);
      } else {
        repArrow.visible = false;
      }

      gravArrow.position.copy(center);
      const gLen = gravVec.length();
      if (gLen > 0.05) {
        gravArrow.visible = true;
        gravArrow.setDirection(_vA.copy(gravVec).normalize());
        gravArrow.setLength(Math.min(6, gLen * 2.2), 0.7, 0.4);
      } else {
        gravArrow.visible = false;
      }
    },
  };
}

/**
 * Vented Disk-Gap-Band Main Canopy (PRS-RM1 / PRS-MI12 style).
 *
 * Bone architecture (1:1 with Unity .mu SkinnedMeshRenderer + LateUpdate terrain clamp):
 *   - 1 Apex center + 16 radial rib chains (P0 apex vent, P1 mid-crown, P2 skirt hem)
 *   - Physical open air gap between upper disk (s=0.14..0.77) and lower band (s=0.84..1.0)
 *     bridged by 16 Kevlar load tapes
 *   - 16 suspension lines -> confluence ring -> 6-segment catenary main riser strap
 */
export class DiskGapBandCanopy {
  constructor(scene, patternTex, { fullRadius = 4.65, fullHeight = 2.55, seed = 0 } = {}) {
    this.scene = scene;
    this.fullRadius = fullRadius;
    this.fullHeight = fullHeight;
    this.seed = seed;

    this.nGores = 16;
    this.subGore = 3;
    this.cols = this.nGores * this.subGore; // 48 circumferential segments

    // Radial profile stations: upper disk (6 rings) + lower band (3 rings) separated by physical gap
    this.diskS = [0.14, 0.27, 0.41, 0.55, 0.67, 0.77];
    this.bandS = [0.84, 0.92, 1.0];

    this.root = new THREE.Group();
    scene.add(this.root);

    this.canopyMat = new THREE.MeshStandardMaterial({
      map: patternTex,
      side: THREE.DoubleSide,
      roughness: 0.76,
      metalness: 0.02,
      transparent: false,
      opacity: 1.0,
    });

    this.tapeMat = new THREE.MeshStandardMaterial({
      color: '#252930',
      side: THREE.DoubleSide,
      roughness: 0.85,
      transparent: false,
      opacity: 1.0,
    });

    this.diskGeo = this._createBandGeometry(this.diskS);
    this.bandGeo = this._createBandGeometry(this.bandS);
    this.bridgeGeo = this._createBridgeGeometry();

    this.diskMesh = new THREE.Mesh(this.diskGeo, this.canopyMat);
    this.diskMesh.castShadow = true;
    this.diskMesh.receiveShadow = true;
    this.diskMesh.frustumCulled = false;

    this.bandMesh = new THREE.Mesh(this.bandGeo, this.canopyMat);
    this.bandMesh.castShadow = true;
    this.bandMesh.receiveShadow = true;
    this.bandMesh.frustumCulled = false;

    this.bridgeMesh = new THREE.Mesh(this.bridgeGeo, this.tapeMat);
    this.bridgeMesh.castShadow = true;
    this.bridgeMesh.frustumCulled = false;

    this.root.add(this.diskMesh, this.bandMesh, this.bridgeMesh);

    // 16 suspension lines + 6-segment main riser
    this.lineMat = new THREE.LineBasicMaterial({
      color: '#d8d3c8',
      transparent: true,
      opacity: 0.88,
    });
    const lineVerts = new Float32Array((this.nGores + 6) * 2 * 3);
    this.lineGeo = new THREE.BufferGeometry();
    this.lineGeo.setAttribute('position', new THREE.BufferAttribute(lineVerts, 3));
    this.lines = new THREE.LineSegments(this.lineGeo, this.lineMat);
    this.lines.frustumCulled = false;
    this.root.add(this.lines);

    // Confluence hardware swivel ring
    this.ringMat = new THREE.MeshStandardMaterial({ color: '#4c5460', metalness: 0.8, roughness: 0.35 });
    this.confluenceMesh = new THREE.Mesh(new THREE.SphereGeometry(0.11, 8, 8), this.ringMat);
    this.root.add(this.confluenceMesh);

    // Pre-allocated 16 radial rib bone arrays (P0 vent, P1 mid-crown, P2 skirt)
    this.bonesP0 = Array.from({ length: this.nGores }, () => new THREE.Vector3());
    this.bonesP1 = Array.from({ length: this.nGores }, () => new THREE.Vector3());
    this.bonesP2 = Array.from({ length: this.nGores }, () => new THREE.Vector3());
    this.frameRight = new THREE.Vector3(1, 0, 0);
    this.frameUp = new THREE.Vector3(0, 0, 1);

    // Deterministic per-gore collapse wrinkle traits (matching authored .mu collapse clip)
    this.goreWrinkles = Array.from({ length: this.nGores }, (_, i) => ({
      phase: i * 1.43 + seed * 2.1,
      foldBias: Math.sin(i * 2.1 + seed) * 0.5 + Math.cos(i * 3.7 + seed * 1.3) * 0.5,
      splayMult: 0.84 + 0.32 * (0.5 + 0.5 * Math.sin(i * 1.9 + seed * 0.7)),
      heightOffset: 0.04 + 0.22 * (0.5 + 0.5 * Math.cos(i * 2.6 + seed * 1.7)),
    }));

    this.debug = createDebugOverlay(fullRadius, this.root);
    this.visible = false;
    this.root.visible = false;
  }

  _createBandGeometry(sList) {
    const rows = sList.length;
    const cols = this.cols;
    const vertCount = rows * (cols + 1);
    const positions = new Float32Array(vertCount * 3);
    const uvs = new Float32Array(vertCount * 2);
    const indices = [];

    for (let r = 0; r < rows; r++) {
      const v = sList[r];
      for (let c = 0; c <= cols; c++) {
        const idx = r * (cols + 1) + c;
        uvs[idx * 2] = c / cols;
        uvs[idx * 2 + 1] = v;
      }
    }
    for (let r = 0; r < rows - 1; r++) {
      for (let c = 0; c < cols; c++) {
        const a = r * (cols + 1) + c;
        const b = a + 1;
        const d = (r + 1) * (cols + 1) + c;
        const e = d + 1;
        indices.push(a, d, b, b, d, e);
      }
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geo.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
    geo.setIndex(indices);
    return geo;
  }

  _createBridgeGeometry() {
    // 16 thin strap quads spanning s = 0.77 -> 0.84 across the air gap
    const positions = new Float32Array(this.nGores * 4 * 3);
    const indices = [];
    for (let g = 0; g < this.nGores; g++) {
      const base = g * 4;
      indices.push(base, base + 2, base + 1, base + 1, base + 2, base + 3);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geo.setIndex(indices);
    return geo;
  }

  setTexture(tex) {
    this.canopyMat.map = tex;
    this.canopyMat.needsUpdate = true;
  }

  setVisible(vis) {
    this.visible = vis;
    this.root.visible = vis;
  }

  setOpacity(opacity) {
    const trans = opacity < 0.995;
    this.canopyMat.transparent = trans;
    this.canopyMat.opacity = opacity;
    this.canopyMat.depthWrite = opacity > 0.7;
    this.tapeMat.transparent = trans;
    this.tapeMat.opacity = opacity;
    this.tapeMat.depthWrite = opacity > 0.7;
    this.lineMat.opacity = 0.88 * opacity;
    this.ringMat.transparent = trans;
    this.ringMat.opacity = opacity;
    this.diskMesh.castShadow = opacity > 0.35;
    this.bandMesh.castShadow = opacity > 0.35;
  }

  /**
   * Update canopy vertices, suspension lines, and riser from pure bone-rig state.
   */
  update(state) {
    if (!state.visible) {
      this.setVisible(false);
      return;
    }
    this.setVisible(true);
    this.setOpacity(state.opacity ?? 1.0);

    const {
      anchorPos,
      axisDir,
      hintUp,
      riserLength,
      inflation,
      breathRadial = 0,
      breathAxial = 0,
      flutterAmp = 0,
      time = 0,
      groundY = 0,
      collapse = null,
    } = state;

    buildFrame(axisDir, hintUp || _altRef, this.frameRight, this.frameUp);

    // Effective inflated radii & crown height (semi-deploy is narrow & tall; full deploy is plump hemisphere)
    const infl = THREE.MathUtils.clamp(inflation, 0.02, 1.15);
    const radialScale = THREE.MathUtils.lerp(0.24, 1.0, Math.pow(infl, 0.82)) * (1 + breathRadial);
    const axialScale = THREE.MathUtils.lerp(1.32, 1.0, Math.pow(infl, 0.7)) * (1 + breathAxial);
    const R = this.fullRadius * radialScale;
    const H = this.fullHeight * axialScale;

    let skirtCenter;
    let confluencePos;

    if (!collapse) {
      // Attached flight mode: crown sits at riserLength along axisDir from anchorPos
      skirtCenter = _vA.copy(anchorPos).addScaledVector(axisDir, riserLength);

      for (let g = 0; g < this.nGores; g++) {
        const phi = (g / this.nGores) * Math.PI * 2;
        const cs = Math.cos(phi);
        const sn = Math.sin(phi);
        const flutter = flutterAmp * Math.sin(time * 9.5 + g * 1.7 + this.seed);
        const rLocal = R * (1 + flutter * 0.045);

        // Radial unit direction in canopy plane
        const rx = this.frameRight.x * cs + this.frameUp.x * sn;
        const ry = this.frameRight.y * cs + this.frameUp.y * sn;
        const rz = this.frameRight.z * cs + this.frameUp.z * sn;

        // P0: apex vent rim (r = 0.14 R, height = H)
        this.bonesP0[g].set(
          skirtCenter.x + axisDir.x * H + rx * rLocal * 0.14,
          skirtCenter.y + axisDir.y * H + ry * rLocal * 0.14,
          skirtCenter.z + axisDir.z * H + rz * rLocal * 0.14
        );
        // P1: upper dome shoulder control point (curved hemisphere profile)
        this.bonesP1[g].set(
          skirtCenter.x + axisDir.x * (H * 0.96) + rx * rLocal * 0.94,
          skirtCenter.y + axisDir.y * (H * 0.96) + ry * rLocal * 0.94,
          skirtCenter.z + axisDir.z * (H * 0.96) + rz * rLocal * 0.94
        );
        // P2: lower skirt hem (slightly tucked in at high inflation)
        const hemTuck = THREE.MathUtils.lerp(0.86, 0.985, infl);
        this.bonesP2[g].set(
          skirtCenter.x + rx * rLocal * hemTuck,
          skirtCenter.y + ry * rLocal * hemTuck,
          skirtCenter.z + rz * rLocal * hemTuck
        );
      }

      // Confluence ring at 46% of riser length
      confluencePos = _vB.copy(anchorPos).addScaledVector(axisDir, riserLength * 0.46);
    } else {
      // Detached ground-drape collapse mode (1:1 KSP bone clip + LateUpdate terrain clamp)
      const {
        crownPos,
        collapseAxis,
        deflate, // 0 -> 1 loss of internal ram inflation
        drape, // 0 -> 1 flattening onto terrain
        billow, // trapped-air ground-contact bounce ripple
        windDir,
        confluenceWorld,
      } = collapse;

      buildFrame(collapseAxis, hintUp || _altRef, this.frameRight, this.frameUp);
      const effH = H * (1 - 0.84 * drape) * (1 - 0.25 * deflate) + billow * 0.55;

      for (let g = 0; g < this.nGores; g++) {
        const w = this.goreWrinkles[g];
        const phi = (g / this.nGores) * Math.PI * 2;
        const cs = Math.cos(phi);
        const sn = Math.sin(phi);

        const rx = this.frameRight.x * cs + this.frameUp.x * sn;
        const ry = this.frameRight.y * cs + this.frameUp.y * sn;
        const rz = this.frameRight.z * cs + this.frameUp.z * sn;

        // Mid-air slump contracts skirt gently, then terrain contact splays & wrinkles cloth
        const slumpRadius = R * (1 - 0.26 * deflate * (1 - drape)) * THREE.MathUtils.lerp(1.0, w.splayMult * 1.06, drape);
        const flutterWave =
          (1 - drape * 0.85) * 0.22 * Math.sin(time * 5.2 + w.phase) +
          drape * 0.035 * Math.sin(time * 2.6 + w.phase);

        // Downwind fabric stretch as cloth settles on grass
        const windPull = drape * 0.85 * (0.5 + 0.5 * (rx * windDir.x + rz * windDir.z));

        // P0: apex vent bone
        const p0 = this.bonesP0[g];
        p0.set(
          crownPos.x + collapseAxis.x * effH + rx * slumpRadius * 0.14,
          crownPos.y + collapseAxis.y * effH + ry * slumpRadius * 0.14,
          crownPos.z + collapseAxis.z * effH + rz * slumpRadius * 0.14
        );
        const apexFloor = groundY + 0.09 + drape * (0.14 + 0.06 * w.foldBias) + billow * 0.35;
        if (p0.y < apexFloor) p0.y = apexFloor;

        // P1: mid-crown bone (shows organic billowing ridge folds on ground)
        const p1 = this.bonesP1[g];
        p1.set(
          crownPos.x + collapseAxis.x * (effH * 0.82) + rx * slumpRadius * 0.72 + windDir.x * windPull * 0.4,
          crownPos.y + collapseAxis.y * (effH * 0.82) + ry * slumpRadius * 0.72 + flutterWave,
          crownPos.z + collapseAxis.z * (effH * 0.82) + rz * slumpRadius * 0.72 + windDir.z * windPull * 0.4
        );
        const midFloor = groundY + 0.06 + drape * w.heightOffset * 1.15 + billow * 0.42;
        if (p1.y < midFloor) p1.y = midFloor;

        // P2: outer skirt bone (splays across terrain with soft wavy hem)
        const p2 = this.bonesP2[g];
        p2.set(
          crownPos.x + rx * slumpRadius + windDir.x * windPull,
          crownPos.y + ry * slumpRadius + flutterWave * 1.25,
          crownPos.z + rz * slumpRadius + windDir.z * windPull
        );
        const skirtFloor = groundY + 0.035 + drape * w.heightOffset * 0.55;
        if (p2.y < skirtFloor) p2.y = skirtFloor;
      }

      confluencePos = confluenceWorld;
    }

    // Skin upper disk & lower band meshes smoothly across the 16 radial rib bones
    const gorePuffAmp = collapse ? 0.08 * (1 - collapse.drape * 0.7) : 0.14 * infl;
    const minGround = groundY + 0.03;

    const updateBand = (geo, sList) => {
      const posAttr = geo.attributes.position;
      const rows = sList.length;
      const cols = this.cols;
      for (let r = 0; r < rows; r++) {
        // Normalize radial s in [0.14..1.0] to Bezier parameter t in [0..1]
        const s = sList[r];
        const t = (s - 0.14) / (1.0 - 0.14);
        for (let c = 0; c <= cols; c++) {
          const gFloat = (c % cols) / this.subGore;
          const g0 = Math.floor(gFloat) % this.nGores;
          const g1 = (g0 + 1) % this.nGores;
          const frac = gFloat - Math.floor(gFloat);

          quadBezier(this.bonesP0[g0], this.bonesP1[g0], this.bonesP2[g0], t, _vC);
          quadBezier(this.bonesP0[g1], this.bonesP1[g1], this.bonesP2[g1], t, _vD);

          // Linear blend between adjacent gore ribs + pillowed gore scallop puff!
          let x = THREE.MathUtils.lerp(_vC.x, _vD.x, frac);
          let y = THREE.MathUtils.lerp(_vC.y, _vD.y, frac);
          let z = THREE.MathUtils.lerp(_vC.z, _vD.z, frac);

          const scallop = Math.sin(frac * Math.PI) * gorePuffAmp * Math.sin(t * Math.PI * 0.92);
          if (scallop > 1e-4) {
            const midPhi = ((g0 + 0.5) / this.nGores) * Math.PI * 2;
            const cs = Math.cos(midPhi);
            const sn = Math.sin(midPhi);
            x += (this.frameRight.x * cs + this.frameUp.x * sn) * scallop;
            y += (this.frameRight.y * cs + this.frameUp.y * sn) * scallop;
            z += (this.frameRight.z * cs + this.frameUp.z * sn) * scallop;
          }
          if (collapse && y < minGround) y = minGround;

          const idx = r * (cols + 1) + c;
          posAttr.setXYZ(idx, x, y, z);
        }
      }
      posAttr.needsUpdate = true;
      geo.computeVertexNormals();
    };

    updateBand(this.diskGeo, this.diskS);
    updateBand(this.bandGeo, this.bandS);

    // Update 16 gap-bridge load tape quads across s = 0.77 -> 0.84
    const bridgePos = this.bridgeGeo.attributes.position;
    const tA = (0.77 - 0.14) / 0.86;
    const tB = (0.84 - 0.14) / 0.86;
    const tapeHalfW = 0.055;
    for (let g = 0; g < this.nGores; g++) {
      quadBezier(this.bonesP0[g], this.bonesP1[g], this.bonesP2[g], tA, _vC);
      quadBezier(this.bonesP0[g], this.bonesP1[g], this.bonesP2[g], tB, _vD);
      const phi = (g / this.nGores) * Math.PI * 2;
      const tx = -Math.sin(phi) * this.frameRight.x + Math.cos(phi) * this.frameUp.x;
      const ty = -Math.sin(phi) * this.frameRight.y + Math.cos(phi) * this.frameUp.y;
      const tz = -Math.sin(phi) * this.frameRight.z + Math.cos(phi) * this.frameUp.z;
      const base = g * 4;
      bridgePos.setXYZ(base, _vC.x - tx * tapeHalfW, Math.max(minGround, _vC.y - ty * tapeHalfW), _vC.z - tz * tapeHalfW);
      bridgePos.setXYZ(base + 1, _vC.x + tx * tapeHalfW, Math.max(minGround, _vC.y + ty * tapeHalfW), _vC.z + tz * tapeHalfW);
      bridgePos.setXYZ(base + 2, _vD.x - tx * tapeHalfW, Math.max(minGround, _vD.y - ty * tapeHalfW), _vD.z - tz * tapeHalfW);
      bridgePos.setXYZ(base + 3, _vD.x + tx * tapeHalfW, Math.max(minGround, _vD.y + ty * tapeHalfW), _vD.z + tz * tapeHalfW);
    }
    bridgePos.needsUpdate = true;
    this.bridgeGeo.computeVertexNormals();

    // Update 16 suspension lines + 6-segment main riser strap
    const lPos = this.lineGeo.attributes.position;
    let seg = 0;
    for (let g = 0; g < this.nGores; g++) {
      const pSkirt = this.bonesP2[g];
      lPos.setXYZ(seg * 2, confluencePos.x, Math.max(groundY + 0.02, confluencePos.y), confluencePos.z);
      lPos.setXYZ(seg * 2 + 1, pSkirt.x, pSkirt.y, pSkirt.z);
      seg++;
    }
    // 6-segment riser (taut in flight, slack catenary resting on ground on collapse)
    const riserStart = collapse ? collapse.riserRootWorld : anchorPos;
    const slackSag = collapse ? 1.8 * collapse.deflate : 0.0;
    for (let s = 0; s < 6; s++) {
      const u0 = s / 6;
      const u1 = (s + 1) / 6;
      const x0 = THREE.MathUtils.lerp(riserStart.x, confluencePos.x, u0);
      const y0 = Math.max(
        groundY + 0.02,
        THREE.MathUtils.lerp(riserStart.y, confluencePos.y, u0) - slackSag * 4 * u0 * (1 - u0)
      );
      const z0 = THREE.MathUtils.lerp(riserStart.z, confluencePos.z, u0);
      const x1 = THREE.MathUtils.lerp(riserStart.x, confluencePos.x, u1);
      const y1 = Math.max(
        groundY + 0.02,
        THREE.MathUtils.lerp(riserStart.y, confluencePos.y, u1) - slackSag * 4 * u1 * (1 - u1)
      );
      const z1 = THREE.MathUtils.lerp(riserStart.z, confluencePos.z, u1);
      lPos.setXYZ(seg * 2, x0, y0, z0);
      lPos.setXYZ(seg * 2 + 1, x1, y1, z1);
      seg++;
    }
    lPos.needsUpdate = true;

    this.confluenceMesh.position.set(
      confluencePos.x,
      Math.max(groundY + 0.04, confluencePos.y),
      confluencePos.z
    );
  }

  dispose() {
    this.scene.remove(this.root);
    this.diskGeo.dispose();
    this.bandGeo.dispose();
    this.bridgeGeo.dispose();
    this.lineGeo.dispose();
    this.canopyMat.dispose();
    this.tapeMat.dispose();
    this.lineMat.dispose();
    this.ringMat.dispose();
  }
}

/**
 * Cruciform (Cross) Runway Drag Canopy (PRS-BG2 'Tramontane' style).
 *
 * Bone architecture (1:1 with Unity .mu SkinnedMeshRenderer + LateUpdate):
 *   - 1 Apex crown center + 4 articulated rectangular cross arms (+X, -X, +Y, -Y)
 *     each driven by (Shoulder, Mid, Tip) bone points
 *   - 12 suspension lines (3 per arm tip -> confluence ring)
 *   - 6-segment catenary main riser showing realistic low-speed gravity sag!
 */
export class CruciformCanopy {
  constructor(scene, patternTex, { armSpan = 3.1, armWidth = 1.48, crownDepth = 1.85, seed = 0 } = {}) {
    this.scene = scene;
    this.armSpan = armSpan;
    this.armWidth = armWidth;
    this.crownDepth = crownDepth;
    this.seed = seed;

    this.colsW = 4; // across arm width
    this.rowsL = 7; // along arm length from crown edge to scooping tip

    this.root = new THREE.Group();
    scene.add(this.root);

    this.canopyMat = new THREE.MeshStandardMaterial({
      map: patternTex,
      side: THREE.DoubleSide,
      roughness: 0.74,
      metalness: 0.03,
      transparent: false,
      opacity: 1.0,
    });

    this.crownMat = new THREE.MeshStandardMaterial({
      color: '#292e36',
      side: THREE.DoubleSide,
      roughness: 0.82,
      transparent: false,
      opacity: 1.0,
    });

    // Central square crown panel (with subtle open vent center)
    this.crownGeo = this._createCrownGeometry();
    this.crownMesh = new THREE.Mesh(this.crownGeo, this.crownMat);
    this.crownMesh.castShadow = true;
    this.crownMesh.receiveShadow = true;
    this.crownMesh.frustumCulled = false;
    this.root.add(this.crownMesh);

    // 4 cruciform arms
    this.armGeos = [];
    this.armMeshes = [];
    for (let k = 0; k < 4; k++) {
      const geo = this._createArmGeometry();
      const mesh = new THREE.Mesh(geo, this.canopyMat);
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.frustumCulled = false;
      this.armGeos.push(geo);
      this.armMeshes.push(mesh);
      this.root.add(mesh);
    }

    // 12 suspension lines (3 per arm tip) + 6-segment catenary riser
    this.lineMat = new THREE.LineBasicMaterial({
      color: '#dfd9cc',
      transparent: true,
      opacity: 0.9,
    });
    const lineVerts = new Float32Array((12 + 6) * 2 * 3);
    this.lineGeo = new THREE.BufferGeometry();
    this.lineGeo.setAttribute('position', new THREE.BufferAttribute(lineVerts, 3));
    this.lines = new THREE.LineSegments(this.lineGeo, this.lineMat);
    this.lines.frustumCulled = false;
    this.root.add(this.lines);

    this.ringMat = new THREE.MeshStandardMaterial({ color: '#4c5460', metalness: 0.8, roughness: 0.35 });
    this.confluenceMesh = new THREE.Mesh(new THREE.SphereGeometry(0.11, 8, 8), this.ringMat);
    this.root.add(this.confluenceMesh);

    this.frameRight = new THREE.Vector3(1, 0, 0);
    this.frameUp = new THREE.Vector3(0, 1, 0);
    this.armTips = Array.from({ length: 12 }, () => new THREE.Vector3());

    // Per-arm organic collapse traits
    this.armTraits = [
      { angle: 0, splay: 1.08, foldH: 0.14, phase: 0.4 + seed },
      { angle: Math.PI / 2, splay: 0.94, foldH: 0.2, phase: 1.9 + seed },
      { angle: Math.PI, splay: 1.05, foldH: 0.12, phase: 3.3 + seed },
      { angle: (3 * Math.PI) / 2, splay: 0.98, foldH: 0.18, phase: 4.8 + seed },
    ];

    this.debug = createDebugOverlay(armSpan, this.root);
    this.root.visible = false;
  }

  _createCrownGeometry() {
    // 4 trapeze strips around a small square center vent (r_in = 0.22, r_out = 1.0)
    const positions = new Float32Array(16 * 3);
    const indices = [];
    for (let k = 0; k < 4; k++) {
      const b = k * 4;
      indices.push(b, b + 2, b + 1, b + 1, b + 2, b + 3);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geo.setIndex(indices);
    return geo;
  }

  _createArmGeometry() {
    const vertCount = (this.rowsL + 1) * (this.colsW + 1);
    const positions = new Float32Array(vertCount * 3);
    const uvs = new Float32Array(vertCount * 2);
    const indices = [];

    for (let r = 0; r <= this.rowsL; r++) {
      for (let c = 0; c <= this.colsW; c++) {
        const idx = r * (this.colsW + 1) + c;
        uvs[idx * 2] = c / this.colsW;
        uvs[idx * 2 + 1] = r / this.rowsL;
      }
    }
    for (let r = 0; r < this.rowsL; r++) {
      for (let c = 0; c < this.colsW; c++) {
        const a = r * (this.colsW + 1) + c;
        const b = a + 1;
        const d = (r + 1) * (this.colsW + 1) + c;
        const e = d + 1;
        indices.push(a, d, b, b, d, e);
      }
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geo.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
    geo.setIndex(indices);
    return geo;
  }

  setTexture(tex) {
    this.canopyMat.map = tex;
    this.canopyMat.needsUpdate = true;
  }

  setVisible(vis) {
    this.root.visible = vis;
  }

  setOpacity(opacity) {
    const trans = opacity < 0.995;
    this.canopyMat.transparent = trans;
    this.canopyMat.opacity = opacity;
    this.canopyMat.depthWrite = opacity > 0.7;
    this.crownMat.transparent = trans;
    this.crownMat.opacity = opacity;
    this.crownMat.depthWrite = opacity > 0.7;
    this.lineMat.opacity = 0.9 * opacity;
    this.ringMat.transparent = trans;
    this.ringMat.opacity = opacity;
    this.crownMesh.castShadow = opacity > 0.35;
    for (const m of this.armMeshes) m.castShadow = opacity > 0.35;
  }

  update(state) {
    if (!state.visible) {
      this.setVisible(false);
      return;
    }
    this.setVisible(true);
    this.setOpacity(state.opacity ?? 1.0);

    const {
      anchorPos,
      axisDir,
      riserLength,
      inflation,
      ramFactor = 1.0, // drops smoothly below ~18 m/s during rollout droop
      breathRadial = 0,
      flutterAmp = 0,
      catenarySag = 0,
      time = 0,
      groundY = 0.04,
      collapse = null,
    } = state;

    const infl = THREE.MathUtils.clamp(inflation, 0.04, 1.1);
    const activeOpen = infl * THREE.MathUtils.lerp(0.62, 1.0, ramFactor) * (1 + breathRadial);

    // Crown square half-width & arm geometry dimensions
    const crownHalf = this.armWidth * 0.52 * THREE.MathUtils.lerp(0.32, 1.0, Math.pow(activeOpen, 0.75));
    const armLen = (this.armSpan - this.armWidth * 0.45) * THREE.MathUtils.lerp(0.45, 1.08, activeOpen);
    const scoopDepth = this.crownDepth * THREE.MathUtils.lerp(1.35, 1.0, infl) * THREE.MathUtils.lerp(0.75, 1.0, ramFactor);

    const effAxis = collapse ? collapse.collapseAxis : axisDir;
    let bX, bY;
    if (collapse && collapse.currentQuat) {
      bX = _vA.set(1, 0, 0).applyQuaternion(collapse.currentQuat).normalize();
      bY = _vB.set(0, 1, 0).applyQuaternion(collapse.currentQuat).normalize();
    } else {
      buildFrame(effAxis, _upRef, this.frameRight, this.frameUp);
      const rollAngle = Math.sin(time * 0.7 + this.seed) * 0.08 * ramFactor;
      const cr = Math.cos(rollAngle);
      const sr = Math.sin(rollAngle);
      bX = _vA.set(
        this.frameRight.x * cr + this.frameUp.x * sr,
        this.frameRight.y * cr + this.frameUp.y * sr,
        this.frameRight.z * cr + this.frameUp.z * sr
      ).normalize();
      bY = _vB.set(
        -this.frameRight.x * sr + this.frameUp.x * cr,
        -this.frameRight.y * sr + this.frameUp.y * cr,
        -this.frameRight.z * sr + this.frameUp.z * cr
      ).normalize();
    }

    let crownCenter;
    let confluencePos;
    const minGround = groundY + 0.035;

    if (!collapse) {
      // Crown apex sits at riserLength + scoopDepth along axisDir from anchorPos
      crownCenter = new THREE.Vector3()
        .copy(anchorPos)
        .addScaledVector(axisDir, riserLength + scoopDepth);
      // Ensure crown never clips below tarmac even under extreme droop
      if (crownCenter.y < groundY + 0.45) crownCenter.y = groundY + 0.45;

      // Confluence ring along catenary riser at u = 0.56
      const uC = 0.56;
      confluencePos = new THREE.Vector3()
        .copy(anchorPos)
        .addScaledVector(axisDir, riserLength * uC);
      confluencePos.y = Math.max(groundY + 0.14, confluencePos.y - catenarySag * 4 * uC * (1 - uC));
    } else {
      crownCenter = collapse.crownPos;
      confluencePos = collapse.confluenceWorld;
    }

    const drape = collapse ? collapse.drape : 0;
    const billow = collapse ? collapse.billow : 0;

    // Update central square crown ring (around open square vent)
    const cPos = this.crownGeo.attributes.position;
    const cornerDirs = [
      [-1, -1],
      [1, -1],
      [1, 1],
      [-1, 1],
    ];
    const crownAt = (sx, sy, out) => {
      out.set(
        crownCenter.x + bX.x * sx * crownHalf + bY.x * sy * crownHalf,
        crownCenter.y + bX.y * sx * crownHalf + bY.y * sy * crownHalf + billow * 0.32,
        crownCenter.z + bX.z * sx * crownHalf + bY.z * sy * crownHalf
      );
      if (out.y < minGround + drape * 0.08) out.y = minGround + drape * 0.08;
      return out;
    };
    const pIn0 = new THREE.Vector3();
    const pIn1 = new THREE.Vector3();
    const pOut0 = new THREE.Vector3();
    const pOut1 = new THREE.Vector3();
    for (let k = 0; k < 4; k++) {
      const c0 = cornerDirs[k];
      const c1 = cornerDirs[(k + 1) % 4];
      crownAt(c0[0] * 0.28, c0[1] * 0.28, pIn0);
      crownAt(c1[0] * 0.28, c1[1] * 0.28, pIn1);
      crownAt(c0[0], c0[1], pOut0);
      crownAt(c1[0], c1[1], pOut1);
      const b = k * 4;
      cPos.setXYZ(b, pIn0.x, pIn0.y, pIn0.z);
      cPos.setXYZ(b + 1, pIn1.x, pIn1.y, pIn1.z);
      cPos.setXYZ(b + 2, pOut0.x, pOut0.y, pOut0.z);
      cPos.setXYZ(b + 3, pOut1.x, pOut1.y, pOut1.z);
    }
    cPos.needsUpdate = true;
    this.crownGeo.computeVertexNormals();

    // Update 4 articulated cruciform arms via (Shoulder -> Mid -> Tip) bone Bezier
    const pSh = new THREE.Vector3();
    const pMid = new THREE.Vector3();
    const pTip = new THREE.Vector3();
    const armDir = new THREE.Vector3();
    const tanDir = new THREE.Vector3();

    for (let k = 0; k < 4; k++) {
      const trait = this.armTraits[k];
      // During tarmac collapse, allow each cross arm to skew slightly off-90deg like loose flopped cloth
      const flopSkew = collapse ? Math.sin(trait.phase * 1.9) * 0.24 * drape : 0;
      const ca = Math.cos(trait.angle + flopSkew);
      const sa = Math.sin(trait.angle + flopSkew);

      armDir.set(
        bX.x * ca + bY.x * sa,
        bX.y * ca + bY.y * sa,
        bX.z * ca + bY.z * sa
      ).normalize();
      tanDir.set(
        -bX.x * sa + bY.x * ca,
        -bX.y * sa + bY.y * ca,
        -bX.z * sa + bY.z * ca
      ).normalize();

      const flutter = flutterAmp * Math.sin(time * 13.5 + trait.phase);
      const openOut = THREE.MathUtils.lerp(0.32, 1.0, activeOpen);

      // Shoulder bone at crown edge
      pSh.copy(crownCenter).addScaledVector(armDir, crownHalf);

      if (!collapse) {
        // Inflated scoop: curves outward along armDir and forward (-axisDir) toward the plane!
        const armOut = crownHalf + armLen * openOut * (1 + flutter * 0.05);
        pMid
          .copy(crownCenter)
          .addScaledVector(armDir, crownHalf + armLen * 0.65 * openOut)
          .addScaledVector(axisDir, -scoopDepth * 0.32);

        pTip
          .copy(crownCenter)
          .addScaledVector(armDir, armOut * 0.94)
          .addScaledVector(axisDir, -scoopDepth * (0.98 + flutter * 0.04));

        // Low-speed gravity droop soft tarmac glide: inextensible cloth bends aft along runway
        if (pMid.y < minGround + 0.08) {
          const pen = minGround + 0.08 - pMid.y;
          pMid.y = minGround + 0.08;
          pMid.x += axisDir.x * pen * 0.55;
          pMid.z += axisDir.z * pen * 0.55;
        }
        if (pTip.y < minGround + 0.04) {
          const pen = minGround + 0.04 - pTip.y;
          pTip.y = minGround + 0.04;
          pTip.x += axisDir.x * pen * 0.65;
          pTip.z += axisDir.z * pen * 0.65;
        }
      } else {
        // Flopped & organically crumpled cross arm on runway tarmac
        const splayR = (crownHalf + armLen * 0.88) * trait.splay;
        const drapeCurve = 1 - drape * 0.88;
        const wave = (1 - drape * 0.85) * 0.16 * Math.sin(time * 5.8 + trait.phase);
        const lateralFold = Math.cos(trait.phase * 2.3) * 0.48 * drape;

        pMid
          .copy(crownCenter)
          .addScaledVector(armDir, crownHalf + armLen * 0.52 * trait.splay)
          .addScaledVector(tanDir, lateralFold * 0.6)
          .addScaledVector(effAxis, -scoopDepth * 0.25 * drapeCurve);
        pMid.y = Math.max(minGround + drape * (trait.foldH + 0.16) + billow * 0.34, pMid.y + wave);

        pTip
          .copy(crownCenter)
          .addScaledVector(armDir, splayR)
          .addScaledVector(tanDir, lateralFold)
          .addScaledVector(effAxis, -scoopDepth * 0.82 * drapeCurve);
        pTip.y = Math.max(minGround + drape * trait.foldH * 0.55, pTip.y + wave * 1.3);
      }

      if (pSh.y < minGround + drape * 0.1) pSh.y = minGround + drape * 0.1;

      const geo = this.armGeos[k];
      const posAttr = geo.attributes.position;
      for (let r = 0; r <= this.rowsL; r++) {
        const t = r / this.rowsL;
        quadBezier(pSh, pMid, pTip, t, _vC);
        // Gentle billowing camber in flight; organic cloth fold bunching + wrinkles on tarmac collapse
        const foldBunch = collapse ? 1 - 0.18 * drape * (0.5 + 0.5 * Math.sin(t * 5.4 + trait.phase)) : 1;
        const halfW = crownHalf * (1 - 0.06 * t) * foldBunch;
        const camber = Math.sin(t * Math.PI) * 0.22 * activeOpen * (1 - drape * 0.7);
        for (let c = 0; c <= this.colsW; c++) {
          const u = (c / this.colsW) * 2 - 1; // -1 .. +1
          const puff = (1 - u * u) * camber;
          const wrinkleY = collapse
            ? drape * (0.04 + 0.11 * (0.5 + 0.5 * Math.sin(t * 7.5 + u * 2.3 + trait.phase)))
            : 0;
          let x = _vC.x + tanDir.x * (u * halfW) + armDir.x * puff;
          let y = _vC.y + tanDir.y * (u * halfW) + armDir.y * puff + wrinkleY;
          let z = _vC.z + tanDir.z * (u * halfW) + armDir.z * puff;
          if (y < minGround) y = minGround;

          const idx = r * (this.colsW + 1) + c;
          posAttr.setXYZ(idx, x, y, z);

          // Record 3 suspension cord attachment points at arm tip (left, center, right)
          if (r === this.rowsL && (c === 0 || c === 2 || c === 4)) {
            const tipSlot = k * 3 + (c === 0 ? 0 : c === 2 ? 1 : 2);
            this.armTips[tipSlot].set(x, y, z);
          }
        }
      }
      posAttr.needsUpdate = true;
      geo.computeVertexNormals();
    }

    // Update 12 suspension lines + 6-segment catenary main riser
    const lPos = this.lineGeo.attributes.position;
    let seg = 0;
    for (let i = 0; i < 12; i++) {
      const tip = this.armTips[i];
      lPos.setXYZ(seg * 2, confluencePos.x, Math.max(groundY + 0.03, confluencePos.y), confluencePos.z);
      lPos.setXYZ(seg * 2 + 1, tip.x, tip.y, tip.z);
      seg++;
    }

    const riserStart = collapse ? collapse.riserRootWorld : anchorPos;
    const sag = collapse ? 0.9 * collapse.deflate : catenarySag;
    for (let s = 0; s < 6; s++) {
      const u0 = s / 6;
      const u1 = (s + 1) / 6;
      const x0 = THREE.MathUtils.lerp(riserStart.x, confluencePos.x, u0);
      const y0 = Math.max(
        groundY + 0.03,
        THREE.MathUtils.lerp(riserStart.y, confluencePos.y, u0) - sag * 4 * u0 * (1 - u0)
      );
      const z0 = THREE.MathUtils.lerp(riserStart.z, confluencePos.z, u0);
      const x1 = THREE.MathUtils.lerp(riserStart.x, confluencePos.x, u1);
      const y1 = Math.max(
        groundY + 0.03,
        THREE.MathUtils.lerp(riserStart.y, confluencePos.y, u1) - sag * 4 * u1 * (1 - u1)
      );
      const z1 = THREE.MathUtils.lerp(riserStart.z, confluencePos.z, u1);
      lPos.setXYZ(seg * 2, x0, y0, z0);
      lPos.setXYZ(seg * 2 + 1, x1, y1, z1);
      seg++;
    }
    lPos.needsUpdate = true;
    this.confluenceMesh.position.set(
      confluencePos.x,
      Math.max(groundY + 0.05, confluencePos.y),
      confluencePos.z
    );
  }

  dispose() {
    this.scene.remove(this.root);
    this.crownGeo.dispose();
    for (const g of this.armGeos) g.dispose();
    this.lineGeo.dispose();
    this.canopyMat.dispose();
    this.crownMat.dispose();
    this.lineMat.dispose();
    this.ringMat.dispose();
  }
}
