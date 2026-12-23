import * as THREE from 'three';
import { DiskGapBandCanopy, CruciformCanopy } from './canopy_rig.js';
import { buildCapsuleRig, buildSpaceplaneRig } from './vehicles.js';

const RHO_SL = 1.225; // kg/m^3 Kerbin sea level
const G_KERBIN = 9.81; // m/s^2
const GRAV_DIR = new THREE.Vector3(0, -1, 0);

const _v1 = new THREE.Vector3();
const _v2 = new THREE.Vector3();
const _v3 = new THREE.Vector3();

/**
 * Core Procedural Parachute Physics Engine (1:1 portable to OOPS_Parts.dll C# LateUpdate).
 *
 * Models the three OOPS procedural effects alongside an instant A/B Stock KSP toggle:
 *   1. Pairwise 3D ballooning repulsion + dynamic-pressure-scaled aero breathing & sway
 *   2. Aero-vs-weight low-speed gravity droop + catenary riser sag + tarmac clearance
 *   3. Visual-only detached ground-drape collapse on cut (freefall slump, trapped-air billow,
 *      organic ground drape, rest behind craft, clean fade-out)
 */
export class ParachuteSimulation {
  constructor(scene, patternLib) {
    this.scene = scene;
    this.patternLib = patternLib;

    this.scenario = 'capsule'; // 'capsule' | 'spaceplane'
    this.mode = 'oops'; // 'oops' | 'stock'
    this.chuteCount = 3; // 2 | 3 | 4 (for capsule)
    this.patternId = 'orange';
    this.fadeDurationMode = 'fast'; // 'fast' (4.5s rest) | 'ksp' (14s rest)
    this.showDebug = false;

    this.vehicle = null;
    this.chutes = [];
    this.smokeParticles = [];
    this._smokeGroup = new THREE.Group();
    scene.add(this._smokeGroup);

    this.simTime = 0;
    this.deployState = 'ACTIVE'; // STOWED | ACTIVE | SEMIDEPLOYED | DEPLOYED | CUT
    this.phaseLabel = 'ARMED DESCENT';
    this.craftPos = new THREE.Vector3();
    this.craftVel = new THREE.Vector3();
    this.craftPitch = 0;
    this.craftRoll = 0;
    this.touchdownTime = null;
    this.cutTime = null;

    this.telemetry = {
      speedMs: 0,
      heightM: 0,
      qPa: 0,
      spreadDeg: 0,
      droopDeg: 0,
      clipping: false,
      deployState: 'ACTIVE',
      phaseLabel: 'ARMED DESCENT',
      simTime: 0,
      canCutNow: false,
    };

    this.reset();
  }

  _clearEntities() {
    if (this.vehicle) {
      this.scene.remove(this.vehicle.root);
      this.vehicle = null;
    }
    for (const c of this.chutes) {
      c.mesh.dispose();
    }
    this.chutes = [];
    for (const p of this.smokeParticles) {
      this._smokeGroup.remove(p.mesh);
      p.mesh.geometry.dispose();
      p.mesh.material.dispose();
    }
    this.smokeParticles = [];
  }

  setScenario(scenario) {
    this.scenario = scenario;
    // Pick a fitting default pattern on scenario switch if user hasn't forced one
    if (scenario === 'spaceplane' && this.patternId === 'orange') {
      this.patternId = 'checker';
    } else if (scenario === 'capsule' && this.patternId === 'checker') {
      this.patternId = 'orange';
    }
    this.reset();
  }

  setMode(mode) {
    this.mode = mode;
    // Live A/B switching: if switching to Stock after cut, immediately hide collapsed ghosts (Stock poof)
    if (mode === 'stock' && this.deployState === 'CUT') {
      for (const c of this.chutes) {
        c.mesh.setVisible(false);
      }
      this.phaseLabel = 'STOCK CUT (POOF)';
    }
  }

  setChuteCount(count) {
    this.chuteCount = count;
    if (this.scenario === 'capsule') {
      this.reset();
    }
  }

  setPattern(patternId) {
    this.patternId = patternId;
    const pair = this.patternLib[patternId];
    if (!pair) return;
    for (const c of this.chutes) {
      c.mesh.setTexture(this.scenario === 'capsule' ? pair.disk : pair.cruciform);
    }
  }

  setFadeDurationMode(mode) {
    this.fadeDurationMode = mode;
  }

  setShowDebug(flag) {
    this.showDebug = flag;
  }

  reset() {
    this._clearEntities();
    this.simTime = 0;
    this.touchdownTime = null;
    this.cutTime = null;
    this.craftPitch = 0;
    this.craftRoll = 0;

    const pair = this.patternLib[this.patternId] || this.patternLib.orange;

    if (this.scenario === 'capsule') {
      this.vehicle = buildCapsuleRig(this.chuteCount);
      this.scene.add(this.vehicle.root);

      this.craftPos.set(0, 215, 0);
      this.craftVel.set(0, -48.0, 0);
      this.deployState = 'ACTIVE';
      this.phaseLabel = 'ARMED DESCENT';

      const count = this.chuteCount;
      for (let i = 0; i < count; i++) {
        const mesh = new DiskGapBandCanopy(this.scene, pair.disk, {
          fullRadius: 4.55,
          fullHeight: 2.55,
          seed: i * 1.7 + 0.3,
        });
        this.chutes.push({
          index: i,
          mesh,
          riserLength: 13.8,
          fullRadius: 4.55,
          inflation: 0.0,
          // Spring-damped tangential repulsion deflection vector (orthogonal to nominal trail axis)
          thetaVec: new THREE.Vector3(),
          thetaVel: new THREE.Vector3(),
          currentDir: new THREE.Vector3(0, 1, 0),
          phaseOffset: i * 2.094 + 0.5,
          collapse: null,
        });
      }
    } else {
      // Spaceplane Runway 09 Rollout
      this.vehicle = buildSpaceplaneRig();
      this.scene.add(this.vehicle.root);

      // Start on short final flare over Runway 09 threshold (traveling along +Z)
      this.craftPos.set(0, 4.2, -490);
      this.craftVel.set(0, -2.5, 73.5);
      this.craftPitch = THREE.MathUtils.degToRad(-5.8); // nose pitched UP (Three.js +Z forward -> -X is nose up!)
      this.deployState = 'ACTIVE';
      this.phaseLabel = 'FINAL FLARE';

      for (let i = 0; i < 2; i++) {
        const mesh = new CruciformCanopy(this.scene, pair.cruciform, {
          armSpan: 3.15,
          armWidth: 1.52,
          crownDepth: 1.9,
          seed: i * 2.3 + 0.7,
        });
        this.chutes.push({
          index: i,
          mesh,
          riserLength: 14.2,
          fullRadius: 3.15,
          inflation: 0.0,
          thetaVec: new THREE.Vector3(),
          thetaVel: new THREE.Vector3(),
          droopAngle: 0.0,
          droopVel: 0.0,
          currentDir: new THREE.Vector3(0, 0, -1),
          phaseOffset: i * Math.PI + 0.4,
          collapse: null,
        });
      }
    }

    this._syncVehicleTransform();
    this.vehicle.updatePods(this.deployState, 0.016, true);
    this._updateTelemetry(0, 0, false);
  }

  _syncVehicleTransform() {
    this.vehicle.root.position.copy(this.craftPos);
    this.vehicle.root.rotation.set(this.craftPitch, 0, this.craftRoll);
    this.vehicle.root.updateMatrixWorld(true);
  }

  _spawnTireSmoke(worldPos) {
    for (let i = 0; i < 6; i++) {
      const mat = new THREE.MeshBasicMaterial({
        color: '#dde2e8',
        transparent: true,
        opacity: 0.52,
        depthWrite: false,
      });
      const mesh = new THREE.Mesh(new THREE.SphereGeometry(0.45 + Math.random() * 0.4, 8, 8), mat);
      mesh.position.set(
        worldPos.x + (Math.random() - 0.5) * 1.1,
        0.4 + Math.random() * 0.35,
        worldPos.z + (Math.random() - 0.5) * 1.4
      );
      this._smokeGroup.add(mesh);
      this.smokeParticles.push({
        mesh,
        vel: new THREE.Vector3((Math.random() - 0.5) * 2.2, 0.9 + Math.random() * 0.9, 12 + Math.random() * 8),
        age: 0,
        life: 1.1 + Math.random() * 0.5,
      });
    }
  }

  _updateSmoke(dt) {
    for (let i = this.smokeParticles.length - 1; i >= 0; i--) {
      const p = this.smokeParticles[i];
      p.age += dt;
      if (p.age >= p.life) {
        this._smokeGroup.remove(p.mesh);
        p.mesh.geometry.dispose();
        p.mesh.material.dispose();
        this.smokeParticles.splice(i, 1);
        continue;
      }
      const f = p.age / p.life;
      p.vel.multiplyScalar(Math.exp(-2.8 * dt));
      p.mesh.position.addScaledVector(p.vel, dt);
      p.mesh.scale.setScalar(1 + f * 3.8);
      p.mesh.material.opacity = 0.52 * (1 - f);
    }
  }

  /**
   * Trigger parachute cut immediately (from automatic touchdown/5 m/s gate or user button).
   */
  triggerCut() {
    if (this.deployState !== 'SEMIDEPLOYED' && this.deployState !== 'DEPLOYED') return;
    this.deployState = 'CUT';
    this.cutTime = this.simTime;

    if (this.mode === 'stock') {
      // Stock KSP: SetActive(false) — vanishes in 1 frame ("poof")
      for (const c of this.chutes) {
        c.collapse = null;
        c.mesh.setVisible(false);
      }
      this.phaseLabel = 'STOCK CUT (POOF)';
      return;
    }

    this.phaseLabel = 'GROUND-DRAPE COLLAPSE';

    // OOPS Procedural: spawn detached visual-only ghost collapse state at exact cut pose (zero pop!)
    const windDir =
      this.scenario === 'capsule'
        ? new THREE.Vector3(0.86, 0, 0.51).normalize()
        : new THREE.Vector3(0.14, 0, -0.99).normalize();

    for (let i = 0; i < this.chutes.length; i++) {
      const c = this.chutes[i];
      const anchor = this.vehicle.getAnchorWorldPos(i, new THREE.Vector3());
      const outward = this.vehicle.getOutwardWorldDir(i, new THREE.Vector3());

      if (this.scenario === 'capsule') {
        const crownPos = anchor.clone().addScaledVector(c.currentDir, c.riserLength);
        const confPos = anchor.clone().addScaledVector(c.currentDir, c.riserLength * 0.46);
        // Drift outward along canopy's ballooned angle + gentle surface breeze so chutes drape cleanly around capsule
        const driftDir = outward.clone().multiplyScalar(2.4).addScaledVector(windDir, 2.2);
        c.collapse = {
          age: 0,
          crownPos,
          crownVel: new THREE.Vector3(driftDir.x, Math.min(-0.6, this.craftVel.y * 0.55), driftDir.z),
          collapseAxis: c.currentDir.clone(),
          midairSlumpAxis: new THREE.Vector3(driftDir.x * 0.14, 0.86, driftDir.z * 0.14).normalize(),
          groundAxis: new THREE.Vector3(driftDir.x * 0.04, 0.99, driftDir.z * 0.04).normalize(),
          confluenceWorld: confPos,
          confluenceVel: new THREE.Vector3(driftDir.x * 0.45, -1.2, driftDir.z * 0.45),
          riserRootWorld: anchor.clone(),
          windDir: driftDir.clone().setY(0).normalize(),
          deflate: 0,
          drape: 0,
          billow: 0,
          contactTime: null,
          opacity: 1,
        };
      } else {
        const crownPos = anchor.clone().addScaledVector(c.currentDir, c.riserLength + 1.85);
        const confPos = anchor.clone().addScaledVector(c.currentDir, c.riserLength * 0.56);
        const sideSign = i === 0 ? -1 : 1;
        // Build continuous start quaternion matching attached cruciform frame, and shortest-arc flat tarmac quaternion!
        const rVec = new THREE.Vector3().crossVectors(new THREE.Vector3(0, 1, 0), c.currentDir).normalize();
        const uVec = new THREE.Vector3().crossVectors(c.currentDir, rVec).normalize();
        const startMat = new THREE.Matrix4().makeBasis(rVec, uVec, c.currentDir);
        const startQuat = new THREE.Quaternion().setFromRotationMatrix(startMat);
        const toSky = new THREE.Quaternion().setFromUnitVectors(
          c.currentDir.clone().normalize(),
          new THREE.Vector3(sideSign * 0.06, 0.996, -0.06).normalize()
        );
        const flatQuat = toSky.multiply(startQuat.clone()).normalize();
        // Slight natural twist on tarmac so the twin collapsed crosses look organic
        const twistQ = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), sideSign * 0.28);
        flatQuat.premultiply(twistQ).normalize();

        // Detached drag chute retains brief forward momentum that air-brakes rapidly while dropping to tarmac!
        c.collapse = {
          age: 0,
          crownPos,
          crownVel: new THREE.Vector3(sideSign * 1.15, -1.4, this.craftVel.z * 0.42),
          collapseAxis: c.currentDir.clone(),
          startQuat,
          flatQuat,
          currentQuat: startQuat.clone(),
          confluenceWorld: confPos,
          confluenceVel: new THREE.Vector3(sideSign * 0.6, -1.6, this.craftVel.z * 0.52),
          riserRootWorld: anchor.clone(),
          riserRootVel: new THREE.Vector3(sideSign * 0.25, -2.6, this.craftVel.z * 0.65),
          windDir,
          deflate: 0,
          drape: 0,
          billow: 0,
          contactTime: null,
          opacity: 1,
        };
      }
    }
  }

  /**
   * Advance simulation by fixed-safe timestep `dt` (seconds).
   */
  step(dt) {
    this.simTime += dt;
    this._updateSmoke(dt);

    if (this.scenario === 'capsule') {
      this._stepCapsule(dt);
    } else {
      this._stepSpaceplane(dt);
    }

    this._syncVehicleTransform();
    this.vehicle.updatePods(this.deployState, dt, false);
  }

  _stepCapsule(dt) {
    const t = this.simTime;

    // Sequence triggers:
    //   0.0 -> 0.75 s: Armed high-speed descent (Orange LED)
    //   0.75 s: Semi-deploy reefed opening (Blue LED, doors snap open 105 deg)
    //   3.50 s: Full deploy (Green LED, ballooning repulsion blossoms!)
    if (this.deployState === 'ACTIVE' && t >= 0.75) {
      this.deployState = 'SEMIDEPLOYED';
      this.phaseLabel = 'SEMI-DEPLOY (REEFED)';
    } else if (this.deployState === 'SEMIDEPLOYED' && t >= 3.5) {
      this.deployState = 'DEPLOYED';
      this.phaseLabel = this.mode === 'oops' ? 'FULL DEPLOY (REPULSION)' : 'FULL DEPLOY (STOCK)';
    }

    // Update inflation curve (semi ~ 0.28, full -> 1.0 over ~1.5 s)
    const targetInfl =
      this.deployState === 'SEMIDEPLOYED' ? 0.28 : this.deployState === 'DEPLOYED' ? 1.0 : 0.0;
    if (this.deployState === 'SEMIDEPLOYED' || this.deployState === 'DEPLOYED') {
      for (const c of this.chutes) {
        const rate = this.deployState === 'SEMIDEPLOYED' ? 1.8 : 0.68;
        c.inflation += (targetInfl - c.inflation) * Math.min(1, rate * dt * 2.2);
      }
    }

    // Capsule vertical kinematics (realistic terminal descent speeds for N chutes)
    const speed = Math.abs(this.craftVel.y);
    const meanInfl = this.chutes[0] ? this.chutes[0].inflation : 0;

    if (this.craftPos.y > 0.001) {
      let dragAcc = 0;
      if (this.deployState === 'SEMIDEPLOYED' || this.deployState === 'DEPLOYED') {
        // Scales so terminal speed is ~19 m/s semi-deployed and ~5.3-7.3 m/s full deployed (2x..4x)
        const areaFactor = 0.015 + 0.165 * Math.pow(meanInfl, 2.2) * (this.chuteCount / 3);
        dragAcc = areaFactor * speed * speed;
      } else {
        // Capsule blunt body drag (~48 m/s terminal)
        dragAcc = 0.0042 * speed * speed;
      }
      this.craftVel.y += (dragAcc - G_KERBIN) * dt;
      this.craftPos.y += this.craftVel.y * dt;

      // Gentle pendulum sway in OOPS mode during open descent
      if (this.deployState === 'DEPLOYED') {
        const swayAmp = this.mode === 'oops' ? 0.042 : 0.008;
        this.craftPitch = Math.sin(t * 0.85) * swayAmp;
        this.craftRoll = Math.cos(t * 0.72 + 0.6) * swayAmp;
      } else {
        this.craftPitch *= Math.exp(-3 * dt);
        this.craftRoll *= Math.exp(-3 * dt);
      }

      if (this.craftPos.y <= 0) {
        this.craftPos.y = 0;
        this.touchdownTime = t;
      }
    } else {
      // Touchdown cushioning & auto-cut at 0.5 m/s
      this.craftPos.y = 0;
      this.craftVel.y *= Math.exp(-9.5 * dt);
      this.craftPitch *= Math.exp(-6.5 * dt);
      this.craftRoll *= Math.exp(-6.5 * dt);

      if (
        (this.deployState === 'SEMIDEPLOYED' || this.deployState === 'DEPLOYED') &&
        Math.abs(this.craftVel.y) < 0.5
      ) {
        this.craftVel.y = 0;
        this.triggerCut();
      }
    }

    this._syncVehicleTransform();

    // Update canopies (attached multi-canopy repulsion OR detached ground-drape collapse)
    const qPa = 0.5 * RHO_SL * this.craftVel.lengthSq();
    let spreadDeg = 0;
    let clipping = false;

    if (this.deployState === 'SEMIDEPLOYED' || this.deployState === 'DEPLOYED') {
      const nominalAxis = new THREE.Vector3(0, 1, 0);
      const repStats = this._solveMultiCanopyRepulsion(dt, nominalAxis, qPa, 0.0);
      spreadDeg = repStats.spreadDeg;
      clipping = repStats.clipping;
      if (this.deployState === 'DEPLOYED') {
        this.phaseLabel = this.mode === 'oops' ? 'FULL DEPLOY (REPULSION)' : 'FULL DEPLOY (CLIPPING)';
      }

      const qNorm = THREE.MathUtils.clamp(qPa / 65.0, 0.08, 1.8);
      for (let i = 0; i < this.chutes.length; i++) {
        const c = this.chutes[i];
        const anchor = this.vehicle.getAnchorWorldPos(i, new THREE.Vector3());
        const outward = this.vehicle.getOutwardWorldDir(i, new THREE.Vector3());

        // Dynamic-pressure-scaled canopy breathing (area-conserving radial/axial pulse)
        let breathRadial = 0;
        let breathAxial = 0;
        let flutterAmp = 0;
        if (this.mode === 'oops') {
          const amp = 0.048 * Math.sqrt(qNorm) * c.inflation;
          const wave =
            0.65 * Math.sin(t * 2.35 + c.phaseOffset) +
            0.35 * Math.sin(t * 4.1 + c.phaseOffset * 1.7);
          breathRadial = amp * wave;
          breathAxial = -0.58 * breathRadial;
          flutterAmp = 0.35 * Math.sqrt(qNorm);
        }

        c.mesh.update({
          visible: true,
          anchorPos: anchor,
          axisDir: c.currentDir,
          hintUp: outward,
          riserLength: c.riserLength * THREE.MathUtils.lerp(0.65, 1.0, Math.min(1, c.inflation * 2.5)),
          inflation: c.inflation,
          breathRadial,
          breathAxial,
          flutterAmp,
          time: t,
          groundY: 0,
          opacity: 1,
        });

        // Debug vector/clearance ring overlay
        const center = anchor.clone().addScaledVector(c.currentDir, c.riserLength + 1.2);
        const effR = c.fullRadius * THREE.MathUtils.lerp(0.24, 1.0, Math.pow(c.inflation, 0.82));
        c.mesh.debug.update({
          visible: this.showDebug,
          center,
          axis: c.currentDir,
          clearanceRadius: effR * 1.12,
          clipping,
          aeroVec: nominalAxis.clone().multiplyScalar(1.8),
          repVec: c.lastRepForce || new THREE.Vector3(),
          gravVec: new THREE.Vector3(0, 0, 0),
        });
      }
    } else if (this.deployState === 'CUT') {
      this._stepCollapsedCanopies(dt, 0.0);
    } else {
      for (const c of this.chutes) c.mesh.setVisible(false);
    }

    this._updateTelemetry(spreadDeg, 0.0, clipping);
  }

  _stepSpaceplane(dt) {
    const t = this.simTime;
    const speed = this.craftVel.z;

    // 1) Final flare -> main-gear touchdown at y = 0
    if (this.craftPos.y > 0.001) {
      this.craftPos.z += this.craftVel.z * dt;
      this.craftPos.y += this.craftVel.y * dt;
      // Gentle flare slowing vertical sink right before mains contact
      this.craftVel.y = Math.min(-0.85, this.craftVel.y + 1.1 * dt);
      if (this.craftPos.y <= 0) {
        this.craftPos.y = 0;
        this.craftVel.y = 0;
        this.touchdownTime = t;
        // Spawn tire smoke at both main gear bogies
        this._spawnTireSmoke(new THREE.Vector3(-2.65, 0, this.craftPos.z - 2.6));
        this._spawnTireSmoke(new THREE.Vector3(2.65, 0, this.craftPos.z - 2.6));
      }
    } else {
      // On runway: lower nosewheel cleanly, deploy drag chutes 0.15s after mains touch!
      this.craftPitch *= Math.exp(-3.4 * dt);

      if (this.deployState === 'ACTIVE' && this.touchdownTime !== null && t >= this.touchdownTime + 0.15) {
        this.deployState = 'SEMIDEPLOYED';
        this.phaseLabel = 'DRAG CHUTE DEPLOY';
      } else if (
        this.deployState === 'SEMIDEPLOYED' &&
        this.touchdownTime !== null &&
        t >= this.touchdownTime + 0.85
      ) {
        this.deployState = 'DEPLOYED';
        this.phaseLabel = this.mode === 'oops' ? 'ROLLOUT + GRAVITY DROOP' : 'ROLLOUT (STOCK RIGID)';
      }

      // Fast ~1.9s total rollout inflation per spec.md Section 3.1
      const targetInfl =
        this.deployState === 'SEMIDEPLOYED' ? 0.38 : this.deployState === 'DEPLOYED' ? 1.0 : 0.0;
      if (this.deployState === 'SEMIDEPLOYED' || this.deployState === 'DEPLOYED') {
        for (const c of this.chutes) {
          const rate = this.deployState === 'SEMIDEPLOYED' ? 2.6 : 1.75;
          c.inflation += (targetInfl - c.inflation) * Math.min(1, rate * dt * 2.2);
        }
      }

      // Realistic rollout deceleration: chute aero drag (~v^2) + wheel brakes
      const meanInfl = this.chutes[0] ? this.chutes[0].inflation : 0;
      const chuteActive = this.deployState === 'SEMIDEPLOYED' || this.deployState === 'DEPLOYED';
      const aeroDecel = chuteActive ? 0.00142 * meanInfl * speed * speed : 0.00018 * speed * speed;
      const wheelBrake = speed > 0.15 ? (chuteActive ? 1.62 : 0.68) : 0;
      this.craftVel.z = Math.max(0, this.craftVel.z - (aeroDecel + wheelBrake) * dt);
      this.craftPos.z += this.craftVel.z * dt;
      this.vehicle.spinWheels(this.craftVel.z, dt);

      // Stock autoCutSpeed = 5.0 m/s per spec.md Section 5.2
      if (chuteActive && this.craftVel.z <= 5.0) {
        this.triggerCut();
      }
    }

    this._syncVehicleTransform();

    // Update twin cruciform drag canopies
    const qPa = 0.5 * RHO_SL * this.craftVel.z * this.craftVel.z;
    let spreadDeg = 0;
    let droopDeg = 0;
    let clipping = false;

    if (this.deployState === 'SEMIDEPLOYED' || this.deployState === 'DEPLOYED') {
      // Nominal aerodynamic trail vector straight aft (-Z)
      const nominalAft = new THREE.Vector3(0, 0, -1);

      // Effect 2: Low-speed gravity droop (aero drag vs canopy weight force-balance!)
      //   r = F_drag / F_grav = (v / v_sag)^2 * (rho / rho_0)
      //   alpha_eq = atan(1 / r)
      const vSag = 19.5; // m/s where canopy weight balances aero drag (45 deg equilibrium)
      let targetDroopRad = 0;
      let ramFactor = 1.0;
      let catenarySag = 0.0;

      if (this.mode === 'oops') {
        const vSafe = Math.max(2.0, this.craftVel.z);
        const aeroWeightRatio = (vSafe / vSag) * (vSafe / vSag);
        // Clamp physically so canopy stays above tarmac clearance (anchor y ~ 4.15m, L ~ 14.2m -> max ~ 17 deg + catenary!)
        const rawEquilibrium = Math.atan2(1.0, Math.max(0.08, aeroWeightRatio));
        targetDroopRad = Math.min(THREE.MathUtils.degToRad(24.0), rawEquilibrium * 0.52);
        ramFactor = THREE.MathUtils.smoothstep(this.craftVel.z, 4.0, 24.0);
        catenarySag = THREE.MathUtils.lerp(2.15, 0.08, THREE.MathUtils.smoothstep(this.craftVel.z, 5.0, 48.0));
      } else {
        // Stock KSP: rigidly horizontal all the way down to 5 m/s!
        targetDroopRad = 0.0;
        ramFactor = 1.0;
        catenarySag = 0.0;
      }

      // Smooth damped droop spring so canopy sags with real fabric inertia
      const droopK = 14.0;
      const droopC = 6.2;
      for (const c of this.chutes) {
        const acc = droopK * (targetDroopRad - c.droopAngle) - droopC * c.droopVel;
        c.droopVel += acc * dt;
        c.droopAngle = THREE.MathUtils.clamp(c.droopAngle + c.droopVel * dt, 0, THREE.MathUtils.degToRad(26));
      }

      const avgDroop = 0.5 * (this.chutes[0].droopAngle + this.chutes[1].droopAngle);
      droopDeg = THREE.MathUtils.radToDeg(avgDroop);

      // Base trailed axis tilted downward by gravity droop angle
      const droopedAxis = new THREE.Vector3(0, -Math.sin(avgDroop), -Math.cos(avgDroop)).normalize();

      // Effect 1: Twin ballooning repulsion pushing the two cruciform chutes cleanly apart!
      const repStats = this._solveMultiCanopyRepulsion(dt, droopedAxis, qPa, avgDroop);
      spreadDeg = repStats.spreadDeg;
      clipping = repStats.clipping;

      const qNorm = THREE.MathUtils.clamp(qPa / 1200.0, 0.02, 2.5);
      for (let i = 0; i < this.chutes.length; i++) {
        const c = this.chutes[i];
        const anchor = this.vehicle.getAnchorWorldPos(i, new THREE.Vector3());

        // Dynamic-pressure-scaled breathing + aerodynamic high-speed flutter
        let breathRadial = 0;
        let flutterAmp = 0;
        if (this.mode === 'oops') {
          breathRadial = 0.042 * Math.sqrt(qNorm) * Math.sin(t * 4.4 + c.phaseOffset);
          flutterAmp = 0.45 * Math.sqrt(qNorm) * ramFactor;
        }

        c.mesh.update({
          visible: true,
          anchorPos: anchor,
          axisDir: c.currentDir,
          riserLength: c.riserLength * THREE.MathUtils.lerp(0.55, 1.0, Math.min(1, c.inflation * 2.2)),
          inflation: c.inflation,
          ramFactor,
          breathRadial,
          flutterAmp,
          catenarySag,
          time: t,
          groundY: 0.04,
          opacity: 1,
        });

        const center = anchor.clone().addScaledVector(c.currentDir, c.riserLength + 1.2);
        const effR = c.fullRadius * THREE.MathUtils.lerp(0.35, 1.0, c.inflation);
        c.mesh.debug.update({
          visible: this.showDebug,
          center,
          axis: c.currentDir,
          clearanceRadius: effR * 1.08,
          clipping,
          aeroVec: nominalAft.clone().multiplyScalar(0.4 + 2.2 * Math.min(1, qNorm)),
          repVec: c.lastRepForce || new THREE.Vector3(),
          gravVec: this.mode === 'oops' ? GRAV_DIR.clone().multiplyScalar(1.35) : new THREE.Vector3(),
        });
      }
    } else if (this.deployState === 'CUT') {
      this._stepCollapsedCanopies(dt, 0.04);
    } else {
      for (const c of this.chutes) c.mesh.setVisible(false);
    }

    this._updateTelemetry(spreadDeg, droopDeg, clipping);
  }

  /**
   * Pairwise 3D ballooning repulsion solver (1:1 identical to OOPS_Parts.dll LateUpdate loop).
   * Computes canopy crown centers c_i = p_i + L_i * d_i, detects sphere overlap with
   * cushion margin s_min = (R_i + R_j) * (1 + m_cushion), and integrates spring-damped
   * orthogonal angular deflection theta_i.
   */
  _solveMultiCanopyRepulsion(dt, baseAxis, qPa, droopRad) {
    const n = this.chutes.length;
    const anchors = [];
    const centers = [];
    const radii = [];

    for (let i = 0; i < n; i++) {
      const c = this.chutes[i];
      const anchor = this.vehicle.getAnchorWorldPos(i, new THREE.Vector3());
      anchors.push(anchor);

      const effR =
        this.scenario === 'capsule'
          ? c.fullRadius * THREE.MathUtils.lerp(0.24, 1.0, Math.pow(c.inflation, 0.82))
          : c.fullRadius * THREE.MathUtils.lerp(0.35, 1.0, c.inflation);
      radii.push(effR);

      if (this.mode === 'stock') {
        // Stock KSP: tiny fixed spread (~2.5 deg) -> canopies heavily clip through each other!
        const out = this.vehicle.getOutwardWorldDir(i, new THREE.Vector3());
        // Project outward orthogonal to baseAxis
        out.addScaledVector(baseAxis, -out.dot(baseAxis)).normalize();
        c.currentDir.copy(baseAxis).addScaledVector(out, 0.042).normalize();
        c.lastRepForce = new THREE.Vector3();
      } else {
        // OOPS Procedural: current trial direction = normalize(baseAxis + thetaVec)
        c.currentDir.copy(baseAxis).add(c.thetaVec).normalize();
      }
      centers.push(anchor.clone().addScaledVector(c.currentDir, c.riserLength));
    }

    // Measure actual pairwise geometric overlap (used for telemetry & debug rings in BOTH modes!)
    let clipping = false;
    const cushion = 0.14;
    const repForces = Array.from({ length: n }, () => new THREE.Vector3());

    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        _v1.subVectors(centers[i], centers[j]);
        const dist = _v1.length();
        const touchDist = (radii[i] + radii[j]) * 0.96;
        if (dist < touchDist) clipping = true;

        const minClear = (radii[i] + radii[j]) * (1 + cushion);
        const wakeRange = minClear * 1.24;

        if (this.mode === 'oops' && dist < wakeRange) {
          // Separation normal (with deterministic outward tie-breaker if coincident)
          if (dist > 0.02) {
            _v2.copy(_v1).divideScalar(dist);
          } else {
            _v2.subVectors(anchors[i], anchors[j]);
            if (_v2.lengthSq() < 1e-4) _v2.set(Math.cos(i * 2.1), 0, Math.sin(i * 2.1));
            _v2.normalize();
          }
          // Project orthogonal to baseAxis (pure angular spread, never altering axial tension)
          _v2.addScaledVector(baseAxis, -_v2.dot(baseAxis));
          if (_v2.lengthSq() > 1e-5) {
            _v2.normalize();
            // Strong linear spring inside minClear + gentle smooth wake cushion up to wakeRange
            let mag = 0;
            if (dist < minClear) {
              const overlap = (minClear - dist) / Math.max(1.0, this.chutes[i].riserLength);
              mag = 19.5 * overlap + 0.55;
            } else {
              const s = 1 - (dist - minClear) / (wakeRange - minClear);
              mag = 0.55 * s * s;
            }
            repForces[i].addScaledVector(_v2, mag);
            repForces[j].addScaledVector(_v2, -mag);
          }
        }
      }
    }

    // Integrate spring-damper for OOPS mode
    if (this.mode === 'oops') {
      const qRestoring = 1.45 + Math.min(2.2, qPa / 600.0);
      const damping = 5.4;
      const maxTan = Math.tan(THREE.MathUtils.degToRad(36));

      for (let i = 0; i < n; i++) {
        const c = this.chutes[i];
        // Tiny gentle pendulum sway perturbation scaled by airflow
        const swayAmp = this.scenario === 'capsule' ? 0.055 : 0.028;
        const outDir = this.vehicle.getOutwardWorldDir(i, _v3);
        outDir.addScaledVector(baseAxis, -outDir.dot(baseAxis));
        if (outDir.lengthSq() > 1e-4) outDir.normalize();

        const acc = repForces[i]
          .clone()
          .addScaledVector(c.thetaVec, -qRestoring)
          .addScaledVector(c.thetaVel, -damping)
          .addScaledVector(outDir, swayAmp * Math.sin(this.simTime * 1.45 + c.phaseOffset));

        // On spaceplane rollout, suppress downward repulsion push so twin chutes separate laterally, not into tarmac!
        if (this.scenario === 'spaceplane') {
          acc.y *= 0.25;
        }

        c.thetaVel.addScaledVector(acc, dt);
        c.thetaVec.addScaledVector(c.thetaVel, dt);
        // Keep thetaVec strictly orthogonal to baseAxis & clamped within max cone angle
        c.thetaVec.addScaledVector(baseAxis, -c.thetaVec.dot(baseAxis));
        if (c.thetaVec.length() > maxTan) {
          c.thetaVec.setLength(maxTan);
        }
        c.currentDir.copy(baseAxis).add(c.thetaVec).normalize();
        c.lastRepForce = repForces[i];
      }
    }

    // Compute average angular separation from baseAxis (or pairwise angle for 2x)
    let spreadDeg = 0;
    if (n >= 2) {
      let sumAngle = 0;
      let pairs = 0;
      for (let i = 0; i < n; i++) {
        for (let j = i + 1; j < n; j++) {
          const dot = THREE.MathUtils.clamp(this.chutes[i].currentDir.dot(this.chutes[j].currentDir), -1, 1);
          sumAngle += THREE.MathUtils.radToDeg(Math.acos(dot));
          pairs++;
        }
      }
      spreadDeg = pairs > 0 ? sumAngle / pairs : 0;
    }

    return { spreadDeg, clipping };
  }

  /**
   * Update visual-only detached ground-drape collapse ghosts (1:1 OOPSCanopyCollapseGhost).
   */
  _stepCollapsedCanopies(dt, groundY) {
    if (this.mode === 'stock') {
      for (const c of this.chutes) c.mesh.setVisible(false);
      return;
    }

    const restDuration = this.fadeDurationMode === 'fast' ? 4.5 : 14.0;
    const fadeDuration = 2.6;
    let allDraped = true;
    let allFaded = true;

    for (let i = 0; i < this.chutes.length; i++) {
      const c = this.chutes[i];
      const col = c.collapse;
      if (!col) {
        c.mesh.setVisible(false);
        continue;
      }

      col.age += dt;
      // Rapid loss of internal ram pressure over first ~0.75s
      col.deflate = Math.min(1, col.deflate + dt * 1.45);

      // Air-damped cloth fall (reaches ~4.2 m/s terminal flutter fall, NOT rock acceleration)
      const airDragH = this.scenario === 'spaceplane' ? 2.45 : 0.72;
      col.crownVel.x *= Math.exp(-airDragH * dt);
      col.crownVel.z *= Math.exp(-airDragH * dt);

      const crownFloor = groundY + 0.16;
      if (col.crownPos.y > crownFloor + 0.02) {
        // Parachute fabric floats down gently under quadratic air drag
        const vDown = Math.max(0, -col.crownVel.y);
        const dragY = 0.42 * vDown * vDown;
        col.crownVel.y += (dragY - G_KERBIN * 0.72) * dt;
        col.crownPos.addScaledVector(col.crownVel, dt);
        if (col.crownPos.y <= crownFloor) {
          col.crownPos.y = crownFloor;
          col.crownVel.set(col.crownVel.x * 0.25, 0, col.crownVel.z * 0.25);
          if (col.contactTime === null) col.contactTime = col.age;
        }
      } else {
        col.crownPos.y = crownFloor;
        col.crownVel.multiplyScalar(Math.exp(-6.0 * dt));
        col.crownPos.addScaledVector(col.crownVel, dt);
        if (col.contactTime === null) col.contactTime = col.age;
      }

      // Smoothly orient collapse frame so cloth flattens cleanly onto surface without vertical artifacts
      if (this.scenario === 'capsule') {
        const targetAxis = col.contactTime !== null ? col.groundAxis : col.midairSlumpAxis;
        col.collapseAxis.lerp(targetAxis, Math.min(1, dt * 2.2)).normalize();
      } else if (col.currentQuat && col.startQuat && col.flatQuat) {
        const flopT = THREE.MathUtils.smoothstep(Math.max(col.deflate * 0.45, col.drape), 0, 1);
        col.currentQuat.copy(col.startQuat).slerp(col.flatQuat, flopT);
        col.collapseAxis.set(0, 0, 1).applyQuaternion(col.currentQuat).normalize();
      }

      // Ground-contact drape progression + trapped-air billow pulse (~0.85s cushion puff!)
      if (col.contactTime !== null) {
        const sinceContact = col.age - col.contactTime;
        col.drape = Math.min(1, sinceContact / 1.15);
        // Smooth decaying sine bell representing air escaping out from under the settling canopy
        col.billow =
          sinceContact < 1.35
            ? Math.sin(Math.min(Math.PI, (sinceContact / 0.85) * Math.PI)) * Math.exp(-sinceContact * 1.6)
            : 0;

        if (sinceContact < 1.15) allDraped = false;

        // Clean alpha fade-out after rest duration
        const fadeStart = 1.2 + restDuration;
        if (sinceContact > fadeStart) {
          const f = (sinceContact - fadeStart) / fadeDuration;
          col.opacity = Math.max(0, 1 - f);
        }
      } else {
        // Begin partial mid-air drape as canopy nears ground (< 4m)
        const nearGround = THREE.MathUtils.clamp(1 - (col.crownPos.y - crownFloor) / 4.5, 0, 0.35);
        col.drape = Math.max(col.drape, nearGround);
        allDraped = false;
      }

      // Confluence hardware & detached riser root settle cleanly onto ground
      const confFloor = groundY + 0.06;
      if (col.confluenceWorld.y > confFloor) {
        col.confluenceVel.y -= G_KERBIN * 0.85 * dt;
        col.confluenceVel.x *= Math.exp(-1.8 * dt);
        col.confluenceVel.z *= Math.exp(-1.8 * dt);
        col.confluenceWorld.addScaledVector(col.confluenceVel, dt);
        if (col.confluenceWorld.y < confFloor) {
          col.confluenceWorld.y = confFloor;
          col.confluenceVel.set(0, 0, 0);
        }
      }

      if (this.scenario === 'spaceplane' && col.riserRootVel) {
        const rootFloor = groundY + 0.04;
        if (col.riserRootWorld.y > rootFloor) {
          col.riserRootVel.y -= G_KERBIN * dt;
          col.riserRootVel.x *= Math.exp(-2.2 * dt);
          col.riserRootVel.z *= Math.exp(-2.2 * dt);
          col.riserRootWorld.addScaledVector(col.riserRootVel, dt);
          if (col.riserRootWorld.y < rootFloor) {
            col.riserRootWorld.y = rootFloor;
            col.riserRootVel.set(0, 0, 0);
          }
        }
      } else if (this.scenario === 'capsule') {
        // Keep capsule riser tail gently settled near the capsule's open bay / ground
        const targetAnchor = this.vehicle.getAnchorWorldPos(i, _v1);
        col.riserRootWorld.lerp(targetAnchor, Math.min(1, dt * 4));
      }

      if (col.opacity > 0.005) {
        allFaded = false;
        c.mesh.update({
          visible: true,
          anchorPos: col.riserRootWorld,
          axisDir: col.collapseAxis,
          riserLength: c.riserLength,
          inflation: c.inflation,
          time: this.simTime,
          groundY,
          opacity: col.opacity,
          collapse: col,
        });
        c.mesh.debug.update({ visible: false });
      } else {
        c.mesh.setVisible(false);
      }
    }

    if (allFaded) {
      this.phaseLabel = 'FADED CLEANLY';
    } else if (allDraped) {
      this.phaseLabel = 'DRAPED ON SURFACE';
    } else {
      this.phaseLabel = 'GROUND-DRAPE COLLAPSE';
    }
  }

  _updateTelemetry(spreadDeg, droopDeg, clipping) {
    const speedMs = this.craftVel.length();
    const qPa = 0.5 * RHO_SL * speedMs * speedMs;
    this.telemetry = {
      speedMs,
      heightM: Math.max(0, this.craftPos.y),
      qPa,
      spreadDeg,
      droopDeg,
      clipping,
      deployState: this.deployState,
      phaseLabel: this.phaseLabel,
      simTime: this.simTime,
      canCutNow: this.deployState === 'SEMIDEPLOYED' || this.deployState === 'DEPLOYED',
    };
  }

  /**
   * Focus anchor point for camera tracking (tracks mid-point between craft and canopies).
   */
  getFocusPoint(out = new THREE.Vector3()) {
    if (this.scenario === 'capsule') {
      const yLift = this.deployState === 'CUT' ? 1.8 : 7.8;
      return out.set(this.craftPos.x, this.craftPos.y + yLift, this.craftPos.z);
    }
    // On spaceplane rollout, bias focus slightly aft of the tail so plane + trailing drag chutes stay framed!
    const zOffset = this.deployState === 'CUT' ? -10.0 : -6.5;
    return out.set(this.craftPos.x, this.craftPos.y + 3.2, this.craftPos.z + zOffset);
  }
}
