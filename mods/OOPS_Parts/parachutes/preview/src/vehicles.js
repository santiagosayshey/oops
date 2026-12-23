import * as THREE from 'three';

/**
 * Exact spec.md Table 3.3 4-state housing status LED emissive colors:
 *   STOWED:       Off
 *   ACTIVE:       Orange (armed)
 *   SEMIDEPLOYED: Blue   (reefed)
 *   DEPLOYED:     Green  (full)
 *   CUT:          Off
 */
const LED_COLORS = {
  STOWED: { color: '#1b1f24', emissive: '#000000', intensity: 0.0 },
  ACTIVE: { color: '#ff8a1f', emissive: '#ff7a0c', intensity: 2.2 },
  SEMIDEPLOYED: { color: '#2998ff', emissive: '#1d82ff', intensity: 2.4 },
  DEPLOYED: { color: '#28e858', emissive: '#1cd949', intensity: 2.3 },
  CUT: { color: '#181c20', emissive: '#000000', intensity: 0.0 },
};

/**
 * Build a ReStock-alike PRS radial clamshell parachute housing with:
 *   - Contoured warm-white composite shell + gunmetal CNC flange
 *   - Recessed dark interior riser bay + forged D-ring
 *   - Quilted PackedCanopyBag (hidden when deployed/cut)
 *   - Twin hinged clamshell hatches opening smoothly 0° -> ±105°
 *   - Isolated 4-state emissive StatusLED
 */
function buildPRSRadialPod({ width = 0.46, height = 0.84, depth = 0.22, stripeColor = '#d95a2b' }) {
  const root = new THREE.Group();

  const whiteMat = new THREE.MeshStandardMaterial({
    color: '#dcdedf',
    roughness: 0.48,
    metalness: 0.08,
  });
  const gunmetalMat = new THREE.MeshStandardMaterial({
    color: '#343a42',
    roughness: 0.36,
    metalness: 0.72,
  });
  const bayDarkMat = new THREE.MeshStandardMaterial({
    color: '#1e2228',
    roughness: 0.65,
    metalness: 0.4,
  });
  const stripeMat = new THREE.MeshStandardMaterial({
    color: stripeColor,
    roughness: 0.5,
    metalness: 0.05,
  });
  const bagMat = new THREE.MeshStandardMaterial({
    color: '#c9b58e',
    roughness: 0.88,
    metalness: 0.0,
  });

  // Base flange + recessed tray (mounted on -Z face, facing outward along +Z)
  const flange = new THREE.Mesh(
    new THREE.BoxGeometry(width * 1.06, height * 1.04, depth * 0.24),
    gunmetalMat
  );
  flange.position.z = depth * 0.12;
  flange.castShadow = true;
  root.add(flange);

  // Recessed interior cavity
  const bayBox = new THREE.Mesh(
    new THREE.BoxGeometry(width * 0.82, height * 0.78, depth * 0.48),
    bayDarkMat
  );
  bayBox.position.z = depth * 0.42;
  root.add(bayBox);

  // Top/bottom contoured cowls
  const cowlGeo = new THREE.BoxGeometry(width * 0.96, height * 0.15, depth * 0.76);
  const topCowl = new THREE.Mesh(cowlGeo, whiteMat);
  topCowl.position.set(0, height * 0.43, depth * 0.46);
  topCowl.castShadow = true;
  root.add(topCowl);

  const botCowl = new THREE.Mesh(cowlGeo, whiteMat);
  botCowl.position.set(0, -height * 0.43, depth * 0.46);
  botCowl.castShadow = true;
  root.add(botCowl);

  // Forged steel bridle D-ring inside bay
  const dRing = new THREE.Mesh(
    new THREE.TorusGeometry(width * 0.14, width * 0.032, 8, 16),
    gunmetalMat
  );
  dRing.position.set(0, 0, depth * 0.56);
  root.add(dRing);

  // Packed canopy d-bag (capName = PackedCanopyBag, hides on deploy)
  const packedBag = new THREE.Mesh(
    new THREE.CapsuleGeometry(width * 0.24, height * 0.26, 6, 10),
    bagMat
  );
  packedBag.position.set(0, 0, depth * 0.62);
  root.add(packedBag);

  // Twin hinged clamshell doors pivoting cleanly along ±width/2 piano hinges
  const doorW = width * 0.48;
  const doorH = height * 0.72;
  const doorThick = depth * 0.22;

  const hatchPivotL = new THREE.Group();
  hatchPivotL.position.set(-width * 0.48, 0, depth * 0.76);
  root.add(hatchPivotL);
  const doorL = new THREE.Mesh(new THREE.BoxGeometry(doorW, doorH, doorThick), whiteMat);
  doorL.position.set(doorW * 0.5, 0, doorThick * 0.5);
  doorL.castShadow = true;
  hatchPivotL.add(doorL);
  const stripeL = new THREE.Mesh(new THREE.BoxGeometry(doorW * 0.98, doorH * 0.16, doorThick + 0.008), stripeMat);
  stripeL.position.set(doorW * 0.5, doorH * 0.25, doorThick * 0.5);
  hatchPivotL.add(stripeL);

  const hatchPivotR = new THREE.Group();
  hatchPivotR.position.set(width * 0.48, 0, depth * 0.76);
  root.add(hatchPivotR);
  const doorR = new THREE.Mesh(new THREE.BoxGeometry(doorW, doorH, doorThick), whiteMat);
  doorR.position.set(-doorW * 0.5, 0, doorThick * 0.5);
  doorR.castShadow = true;
  hatchPivotR.add(doorR);
  const stripeR = new THREE.Mesh(new THREE.BoxGeometry(doorW * 0.98, doorH * 0.16, doorThick + 0.008), stripeMat);
  stripeR.position.set(-doorW * 0.5, doorH * 0.25, doorThick * 0.5);
  hatchPivotR.add(stripeR);

  // Isolated 4-state status LED bezel on top cowl
  const ledBezel = new THREE.Mesh(
    new THREE.CylinderGeometry(width * 0.11, width * 0.13, depth * 0.12, 12),
    gunmetalMat
  );
  ledBezel.rotation.x = Math.PI / 2;
  ledBezel.position.set(0, height * 0.43, depth * 0.85);
  root.add(ledBezel);

  const ledMat = new THREE.MeshStandardMaterial({
    color: '#ff8a1f',
    emissive: '#ff7a0c',
    emissiveIntensity: 2.0,
    roughness: 0.2,
    metalness: 0.1,
  });
  const ledLens = new THREE.Mesh(new THREE.SphereGeometry(width * 0.085, 10, 10), ledMat);
  ledLens.position.set(0, height * 0.43, depth * 0.91);
  root.add(ledLens);

  // Riser anchor point inside recessed bay
  const anchorNode = new THREE.Object3D();
  anchorNode.position.set(0, 0, depth * 0.6);
  root.add(anchorNode);

  let currentHatchDeg = 0;

  return {
    root,
    anchorNode,
    setState(deployState, dt, instant = false) {
      const targetOpen =
        deployState === 'SEMIDEPLOYED' || deployState === 'DEPLOYED' || deployState === 'CUT';
      const targetDeg = targetOpen ? 105 : 0;
      if (instant) {
        currentHatchDeg = targetDeg;
      } else {
        const rate = targetOpen ? 420 : 120; // spec.md Section 3.2 exact rates (deg/s)
        const diff = targetDeg - currentHatchDeg;
        const maxStep = rate * dt;
        currentHatchDeg += Math.sign(diff) * Math.min(Math.abs(diff), maxStep);
      }
      const rad = THREE.MathUtils.degToRad(currentHatchDeg);
      hatchPivotL.rotation.y = -rad;
      hatchPivotR.rotation.y = rad;
      packedBag.visible = !targetOpen;

      const led = LED_COLORS[deployState] || LED_COLORS.STOWED;
      ledMat.color.set(led.color);
      ledMat.emissive.set(led.emissive);
      ledMat.emissiveIntensity = led.intensity;
    },
  };
}

/**
 * Athena-3-inspired 2.5m crew command capsule with configurable 2x/3x/4x PRS-RM1 radial pods.
 */
export function buildCapsuleRig(chuteCount = 3) {
  const root = new THREE.Group();

  const hullWhite = new THREE.MeshStandardMaterial({
    color: '#e2e4e6',
    roughness: 0.46,
    metalness: 0.12,
  });
  const hullDark = new THREE.MeshStandardMaterial({
    color: '#2c3139',
    roughness: 0.62,
    metalness: 0.28,
  });
  const heatshieldMat = new THREE.MeshStandardMaterial({
    color: '#3a2c24',
    roughness: 0.85,
    metalness: 0.08,
  });
  const metalMat = new THREE.MeshStandardMaterial({
    color: '#8f98a3',
    roughness: 0.34,
    metalness: 0.78,
  });
  const glassMat = new THREE.MeshStandardMaterial({
    color: '#102030',
    roughness: 0.1,
    metalness: 0.85,
  });
  const accentMat = new THREE.MeshStandardMaterial({
    color: '#d95a2b',
    roughness: 0.5,
  });

  // Ablative heatshield base (y = 0 at lowest contact point)
  const shield = new THREE.Mesh(new THREE.CylinderGeometry(1.48, 1.32, 0.24, 32), heatshieldMat);
  shield.position.y = 0.14;
  shield.castShadow = true;
  shield.receiveShadow = true;
  root.add(shield);

  // Lower charcoal thermal band
  const lowerRing = new THREE.Mesh(new THREE.CylinderGeometry(1.36, 1.49, 0.38, 32), hullDark);
  lowerRing.position.y = 0.45;
  lowerRing.castShadow = true;
  root.add(lowerRing);

  // Main white conical pressure cabin
  const cabin = new THREE.Mesh(new THREE.CylinderGeometry(0.82, 1.36, 1.48, 32), hullWhite);
  cabin.position.y = 1.38;
  cabin.castShadow = true;
  cabin.receiveShadow = true;
  root.add(cabin);

  // Orange OOPS mission stripe around capsule waist
  const stripe = new THREE.Mesh(new THREE.CylinderGeometry(1.27, 1.32, 0.14, 32), accentMat);
  stripe.position.y = 0.74;
  root.add(stripe);

  // Upper nose avionics collar + 1.25m Clamp-O-Tron docking port
  const collar = new THREE.Mesh(new THREE.CylinderGeometry(0.66, 0.82, 0.34, 28), hullDark);
  collar.position.y = 2.28;
  collar.castShadow = true;
  root.add(collar);

  const dockBase = new THREE.Mesh(new THREE.CylinderGeometry(0.62, 0.65, 0.18, 28), hullWhite);
  dockBase.position.y = 2.52;
  dockBase.castShadow = true;
  root.add(dockBase);

  const dockRing = new THREE.Mesh(new THREE.TorusGeometry(0.46, 0.065, 10, 28), metalMat);
  dockRing.rotation.x = Math.PI / 2;
  dockRing.position.y = 2.64;
  root.add(dockRing);

  // Crew hatch + 3 trapezoidal porthole windows
  const hatch = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.68, 0.12), hullDark);
  hatch.position.set(0, 1.26, 1.13);
  hatch.rotation.x = -0.34;
  root.add(hatch);

  for (const angDeg of [-62, 0, 62]) {
    const a = THREE.MathUtils.degToRad(angDeg);
    const frame = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.22, 0.1), hullDark);
    const r = 1.07;
    frame.position.set(Math.sin(a) * r, 1.68, Math.cos(a) * r);
    frame.rotation.y = a;
    frame.rotation.x = -0.34;
    root.add(frame);
    const pane = new THREE.Mesh(new THREE.BoxGeometry(0.21, 0.15, 0.12), glassMat);
    pane.position.copy(frame.position);
    pane.rotation.copy(frame.rotation);
    root.add(pane);
  }

  // Mount N PRS-RM1 'Levante' radial pods symmetrically around the upper shoulder
  const pods = [];
  const podRadius = 0.94;
  const podY = 1.76;
  const startAngle = chuteCount === 2 ? Math.PI / 2 : Math.PI / 6;

  for (let i = 0; i < chuteCount; i++) {
    const theta = startAngle + (i * Math.PI * 2) / chuteCount;
    const pod = buildPRSRadialPod({
      width: 0.42,
      height: 0.72,
      depth: 0.2,
      stripeColor: '#d95a2b',
    });
    pod.root.position.set(Math.cos(theta) * podRadius, podY, Math.sin(theta) * podRadius);
    // Point pod outward + tilted to match capsule conical wall
    pod.root.lookAt(Math.cos(theta) * 5, podY + 1.5, Math.sin(theta) * 5);
    root.add(pod.root);
    pods.push({
      pod,
      outwardDir: new THREE.Vector3(Math.cos(theta), 0, Math.sin(theta)).normalize(),
      azimuth: theta,
    });
  }

  return {
    root,
    pods,
    chuteCount,
    getAnchorWorldPos(i, out = new THREE.Vector3()) {
      pods[i].pod.anchorNode.getWorldPosition(out);
      return out;
    },
    getOutwardWorldDir(i, out = new THREE.Vector3()) {
      out.copy(pods[i].outwardDir).applyQuaternion(root.quaternion).normalize();
      return out;
    },
    updatePods(deployState, dt, instant = false) {
      for (const p of pods) p.pod.setState(deployState, dt, instant);
    },
  };
}

/**
 * Helios-2-inspired heavy Mk4 lifting-body SSTO spaceplane with twin PRS-BG2 drag chute pods.
 * Forward travel is +Z, wingspan along X, vertical +Y, tires contact y = 0.
 */
export function buildSpaceplaneRig() {
  const root = new THREE.Group();

  const ceramicWhite = new THREE.MeshStandardMaterial({
    color: '#e5e7ea',
    roughness: 0.42,
    metalness: 0.1,
  });
  const tpsBlack = new THREE.MeshStandardMaterial({
    color: '#22262c',
    roughness: 0.78,
    metalness: 0.18,
  });
  const trimGrey = new THREE.MeshStandardMaterial({
    color: '#5c6470',
    roughness: 0.48,
    metalness: 0.35,
  });
  const metalMat = new THREE.MeshStandardMaterial({
    color: '#8e97a2',
    roughness: 0.32,
    metalness: 0.82,
  });
  const glassMat = new THREE.MeshStandardMaterial({
    color: '#0e1b29',
    roughness: 0.08,
    metalness: 0.9,
  });
  const orangeMat = new THREE.MeshStandardMaterial({
    color: '#d95a2b',
    roughness: 0.48,
  });
  const tireMat = new THREE.MeshStandardMaterial({
    color: '#1b1d20',
    roughness: 0.92,
  });

  // Fuselage sits centered around y = 2.65 m (gear clearance beneath)
  const hullY = 2.65;

  // Main Mk4 wide flattened fuselage body (z from -8.8 aft to +6.5 forward)
  const body = new THREE.Mesh(new THREE.CylinderGeometry(1.75, 2.05, 14.5, 24), ceramicWhite);
  body.rotation.x = Math.PI / 2;
  body.scale.set(1.28, 1.0, 0.88);
  body.position.set(0, hullY + 0.15, -0.8);
  body.castShadow = true;
  body.receiveShadow = true;
  root.add(body);

  // Dark TPS thermal belly slab
  const belly = new THREE.Mesh(new THREE.BoxGeometry(3.7, 0.55, 14.2), tpsBlack);
  belly.position.set(0, hullY - 0.95, -0.8);
  belly.castShadow = true;
  root.add(belly);

  // Dorsal payload bay doors (CRG-240 style seam & spine)
  const spine = new THREE.Mesh(new THREE.BoxGeometry(2.1, 0.35, 9.2), trimGrey);
  spine.position.set(0, hullY + 1.58, -1.0);
  root.add(spine);

  // Forward cockpit nose cone (+Z forward) with flush dark RCC thermal nose cap
  const nose = new THREE.Mesh(new THREE.CylinderGeometry(0.48, 1.72, 5.2, 24), ceramicWhite);
  nose.rotation.x = Math.PI / 2;
  nose.scale.set(1.22, 1.0, 0.86);
  nose.position.set(0, hullY + 0.02, 8.95);
  nose.castShadow = true;
  root.add(nose);

  const noseCap = new THREE.Mesh(new THREE.ConeGeometry(0.48, 1.55, 24), tpsBlack);
  noseCap.rotation.x = Math.PI / 2;
  noseCap.scale.set(1.22, 1.0, 0.86);
  noseCap.position.set(0, hullY + 0.02, 12.32);
  noseCap.castShadow = true;
  root.add(noseCap);

  // Cockpit canopy glass
  const canopy = new THREE.Mesh(new THREE.SphereGeometry(1.28, 18, 12), glassMat);
  canopy.scale.set(1.02, 0.58, 1.85);
  canopy.position.set(0, hullY + 1.05, 7.6);
  root.add(canopy);

  // Helper: crisp solid swept trapezoidal fin geometry (exact front/back faces + 4 side walls)
  const buildSweptFinGeo = (pts, thickness) => {
    // pts = [[z0, y0], [z1, y1], [z2, y2], [z3, y3]] in (Z, Y) plane, extruded along X in [-t/2, +t/2]
    const hx = thickness * 0.5;
    const pos = [];
    const pushTri = (a, b, c) => pos.push(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]);
    const L = pts.map(([z, y]) => [-hx, y, z]);
    const R = pts.map(([z, y]) => [hx, y, z]);
    // Right face (+X) & Left face (-X)
    pushTri(R[0], R[1], R[2]);
    pushTri(R[0], R[2], R[3]);
    pushTri(L[0], L[2], L[1]);
    pushTri(L[0], L[3], L[2]);
    // 4 perimeter edges
    for (let i = 0; i < 4; i++) {
      const j = (i + 1) % 4;
      pushTri(L[i], L[j], R[j]);
      pushTri(L[i], R[j], R[i]);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    geo.computeVertexNormals();
    return geo;
  };

  // Swept cranked-delta wings using ExtrudeGeometry
  const makeWing = (side) => {
    const shape = new THREE.Shape();
    shape.moveTo(0, 6.0);
    shape.lineTo(1.7, 4.4);
    shape.lineTo(7.4, -4.4);
    shape.lineTo(7.4, -7.8);
    shape.lineTo(0, -8.2);
    shape.closePath();

    const geo = new THREE.ExtrudeGeometry(shape, {
      depth: 0.36,
      bevelEnabled: true,
      bevelThickness: 0.08,
      bevelSize: 0.08,
      bevelSegments: 2,
    });
    // Shape X -> wing span, Shape Y -> +Z forward
    geo.rotateX(Math.PI / 2);
    if (side < 0) geo.scale(-1, 1, 1);

    const wing = new THREE.Mesh(geo, ceramicWhite);
    wing.position.set(side * 1.45, hullY - 0.38, 0);
    wing.castShadow = true;
    wing.receiveShadow = true;

    // Dark carbon-carbon leading edge + black TPS lower trim
    const le = new THREE.Mesh(new THREE.BoxGeometry(0.32, 0.28, 11.4), tpsBlack);
    le.position.set(side * 4.5, hullY - 0.5, 0.2);
    le.rotation.y = side * -0.56;
    root.add(le);

    // Solid swept upturned wingtip fin
    const tipGeo = buildSweptFinGeo(
      [
        [0, 0],
        [-3.5, 0],
        [-3.3, 2.25],
        [-1.75, 2.25],
      ],
      0.18
    );
    const tip = new THREE.Mesh(tipGeo, tpsBlack);
    tip.position.set(side * 8.78, hullY - 0.5, -4.4);
    tip.rotation.z = side * -0.18;
    tip.castShadow = true;
    root.add(tip);

    return wing;
  };
  root.add(makeWing(1));
  root.add(makeWing(-1));

  // Twin canted swept vertical tail stabilizers (solid white fins + dark leading edge + orange band)
  const tailFinGeo = buildSweptFinGeo(
    [
      [0, 0],
      [-4.4, 0],
      [-4.15, 3.55],
      [-2.35, 3.55],
    ],
    0.26
  );
  for (const side of [-1, 1]) {
    const finGroup = new THREE.Group();
    finGroup.position.set(side * 2.15, hullY + 0.88, -4.0);
    finGroup.rotation.z = side * -0.22;
    root.add(finGroup);

    const fin = new THREE.Mesh(tailFinGeo, ceramicWhite);
    fin.castShadow = true;
    fin.receiveShadow = true;
    finGroup.add(fin);

    // Dark carbon-carbon leading edge trim on vertical fin
    const finLE = new THREE.Mesh(new THREE.BoxGeometry(0.28, 4.25, 0.24), tpsBlack);
    finLE.position.set(0, 1.78, -1.18);
    finLE.rotation.x = -0.59;
    finGroup.add(finLE);

    // Flush orange OOPS tail accent band inset within fin chord
    const fStripe = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.44, 1.85), orangeMat);
    fStripe.position.set(0, 2.75, -3.08);
    finGroup.add(fStripe);
  }

  // Aft engine bulkhead + 4 RAPIER/rocket exhaust bells
  const bulkhead = new THREE.Mesh(new THREE.BoxGeometry(4.4, 2.4, 0.6), tpsBlack);
  bulkhead.position.set(0, hullY, -8.25);
  root.add(bulkhead);

  const nozzleOffsets = [
    [-1.25, -0.35],
    [1.25, -0.35],
    [-0.55, 0.45],
    [0.55, 0.45],
  ];
  for (const [nx, ny] of nozzleOffsets) {
    const bell = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.54, 1.1, 16), metalMat);
    bell.rotation.x = Math.PI / 2;
    bell.position.set(nx, hullY + ny, -8.9);
    bell.castShadow = true;
    root.add(bell);
  }

  // Tricycle landing gear touching y = 0 cleanly
  const wheels = [];
  const makeGear = (x, z, wheelR, twin = false) => {
    const strutH = hullY - 0.95 - wheelR;
    const strut = new THREE.Mesh(new THREE.CylinderGeometry(0.14, 0.12, strutH, 10), metalMat);
    strut.position.set(x, wheelR + strutH * 0.5, z);
    strut.castShadow = true;
    root.add(strut);

    const offsets = twin ? [-0.34, 0.34] : [0];
    for (const ox of offsets) {
      const tire = new THREE.Mesh(new THREE.CylinderGeometry(wheelR, wheelR, 0.3, 18), tireMat);
      tire.rotation.z = Math.PI / 2;
      tire.position.set(x + ox, wheelR, z);
      tire.castShadow = true;
      root.add(tire);
      wheels.push({ mesh: tire, radius: wheelR });
    }
  };
  makeGear(0, 8.2, 0.48, false); // Nose gear
  makeGear(-2.65, -2.6, 0.64, true); // Left main bogie
  makeGear(2.65, -2.6, 0.64, true); // Right main bogie

  // Twin PRS-BG2 'Tramontane' heavy radial drag chute pods on aft dorsal tail shoulders
  const pods = [];
  for (const side of [-1, 1]) {
    const pod = buildPRSRadialPod({
      width: 0.5,
      height: 0.98,
      depth: 0.28,
      stripeColor: '#e06c1f',
    });
    // Mounted on aft dorsal shoulder facing aft (-Z)
    pod.root.position.set(side * 1.12, hullY + 1.48, -7.85);
    pod.root.rotation.y = Math.PI; // +Z of pod points aft (-Z of plane)
    pod.root.rotation.x = -0.25; // slightly canted upward on tail spine
    root.add(pod.root);
    pods.push({
      pod,
      outwardDir: new THREE.Vector3(side, 0.12, 0).normalize(),
      side,
    });
  }

  return {
    root,
    pods,
    chuteCount: 2,
    getAnchorWorldPos(i, out = new THREE.Vector3()) {
      pods[i].pod.anchorNode.getWorldPosition(out);
      return out;
    },
    getOutwardWorldDir(i, out = new THREE.Vector3()) {
      out.copy(pods[i].outwardDir).applyQuaternion(root.quaternion).normalize();
      return out;
    },
    spinWheels(forwardSpeed, dt) {
      for (const w of wheels) {
        w.mesh.rotation.x += (forwardSpeed / w.radius) * dt;
      }
    },
    updatePods(deployState, dt, instant = false) {
      for (const p of pods) p.pod.setState(deployState, dt, instant);
    },
  };
}
