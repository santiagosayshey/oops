/**
 * Pure TypeScript 20 Hz -> 60-144 fps Hermite pose interpolation, Ground <-> Orbital <-> Transfer
 * live auto-classifier (with hysteresis), and coordinate helpers for LiveViewport3D V6.
 */

import * as THREE from "three";
import { geodeticToBodyMeters, keplerToBodyMeters } from "$lib/studio/orbital";
import type { BodyCatalogEntry } from "$lib/studio/types";
import type { Effective3DViewMode, TrajectoryPoint, VesselTelemetry } from "$lib/types/mc";

const DEG2RAD = Math.PI / 180;
const TWO_PI = Math.PI * 2;
const M_TO_KM = 0.001;
const G0_MS2 = 9.80665;

const FALLBACK_ATMO_M: Record<string, number> = {
  kerbin: 70_000,
  duna: 50_000,
  eve: 90_000,
  laythe: 50_000,
  jool: 200_000,
  sun: 600_000,
};

const FALLBACK_MU: Record<string, number> = {
  sun: 1.1723328e18,
  kerbin: 3.5316e12,
  mun: 6.5138398e10,
  minmus: 1.7658e9,
  duna: 3.0136321e11,
  ike: 1.8568369e10,
  eve: 8.1717302e12,
  gilly: 8_289_449.8,
  jool: 2.82528e14,
  laythe: 1.962e12,
  vall: 2.074815e11,
  tylo: 2.82528e12,
  moho: 1.6860938e11,
  dres: 2.1484489e10,
};

export function getBodyAtmoM(bodyName: string, bodyInfo?: BodyCatalogEntry | null): number {
  if (bodyInfo && Number.isFinite(bodyInfo.atmo_m)) return bodyInfo.atmo_m;
  return FALLBACK_ATMO_M[(bodyName || "").toLowerCase()] ?? 0;
}

export function getBodyMu(bodyName: string, bodyInfo?: BodyCatalogEntry | null): number {
  if (bodyInfo && Number.isFinite(bodyInfo.mu) && bodyInfo.mu > 0) return bodyInfo.mu;
  return FALLBACK_MU[(bodyName || "").toLowerCase()] ?? 3.5316e12;
}

/**
 * Convert KSP non_rotating_reference_frame (Unity LH: +X vernal, +Y North, +Z +90E)
 * to Three.js RH body-centered meters (+X vernal, +Y North, -Z +90E).
 */
export function kspInertialToThreeMeters(v: readonly number[] | undefined): [number, number, number] {
  if (!v || v.length < 3) return [0, 0, 0];
  const x = Number.isFinite(v[0]) ? v[0] : 0;
  const y = Number.isFinite(v[1]) ? v[1] : 0;
  const z = Number.isFinite(v[2]) ? v[2] : 0;
  return [x, y, -z];
}

export function hasNonZeroVec3(v: readonly number[] | undefined): boolean {
  if (!v || v.length < 3) return false;
  return v[0] * v[0] + v[1] * v[1] + v[2] * v[2] > 100.0;
}

/**
 * Resolve a vessel's body-centered inertial Three.js RH position in meters,
 * preferring live 20 Hz `pos_inertial`, falling back to Keplerian elements or geodetic+rotation.
 */
export function resolveVesselInertialMeters(v: VesselTelemetry): [number, number, number] {
  if (hasNonZeroVec3(v.pos_inertial)) {
    return kspInertialToThreeMeters(v.pos_inertial);
  }
  if (Number.isFinite(v.sma_m) && Math.abs(v.sma_m) > 1000 && Number.isFinite(v.ecc)) {
    return keplerToBodyMeters(v.sma_m, v.ecc, v.inc_deg, v.lan_deg, v.argp_deg, v.ta_rad);
  }
  return geodeticToBodyMeters(
    v.lat_deg,
    v.lon_deg,
    v.alt_asl_m,
    v.body_radius_m || 600_000,
    v.body_rotation_angle || 0,
  );
}

export function resolveTrailPointInertialMeters(
  p: TrajectoryPoint,
  radiusM: number,
  bodyRotRad = 0,
): [number, number, number] {
  if (hasNonZeroVec3(p.pos_inertial)) {
    return kspInertialToThreeMeters(p.pos_inertial);
  }
  return geodeticToBodyMeters(p.lat, p.lon, p.alt_asl, radiusM, bodyRotRad);
}

/**
 * Classify live vessel into Ground | Orbital | Transfer with hysteresis so Auto mode
 * cuts Ground -> Orbital post-70 km on Kerbin (atmo_m on atmospheric bodies, 12-18 km on airless)
 * and Transfer on high-eccentricity / heliocentric trajectories without boundary flicker.
 */
export function classifyLiveViewMode(
  vessel: VesselTelemetry | null,
  currentAuto: Effective3DViewMode,
  bodyInfo?: BodyCatalogEntry | null,
): Effective3DViewMode {
  if (!vessel) return "ground";

  const bodyLow = (vessel.body || "Kerbin").toLowerCase();
  const atmoM = getBodyAtmoM(vessel.body, bodyInfo);
  const alt = Number.isFinite(vessel.alt_asl_m) ? vessel.alt_asl_m : 0;
  const sit = (vessel.situation || "").toLowerCase();
  const ecc = Number.isFinite(vessel.ecc) && vessel.ecc > 0 ? vessel.ecc : vessel.eccentricity || 0;
  const apM = Number.isFinite(vessel.apoapsis_m) ? vessel.apoapsis_m : 0;

  if (bodyLow === "sun") return "transfer";

  // Surface situations always stay in Ground mode
  if (sit === "landed" || sit === "splashed" || sit === "pre_launch") {
    return "ground";
  }

  const transferAltFloor = Math.max(atmoM, 70_000);
  const isTransferEnter =
    (ecc >= 0.85 && alt > transferAltFloor) ||
    (bodyLow === "kerbin" && apM > 4_000_000 && alt > 75_000) ||
    (vessel.next_orbit !== null && ecc >= 0.72 && alt > transferAltFloor);

  const isTransferStay =
    (ecc >= 0.78 && alt > Math.max(atmoM * 0.96, 65_000)) ||
    (bodyLow === "kerbin" && apM > 3_500_000 && alt > 70_000) ||
    (vessel.next_orbit !== null && ecc >= 0.65 && alt > Math.max(atmoM * 0.96, 65_000));

  if (currentAuto === "transfer") {
    if (isTransferStay) return "transfer";
    // Fell out of transfer: decide Orbital vs Ground below
  } else if (isTransferEnter) {
    return "transfer";
  }

  if (atmoM > 0) {
    // Atmospheric body (Kerbin 70 km, Duna 50 km, Eve 90 km, Laythe 50 km, Jool 200 km)
    if (currentAuto === "ground") {
      if (alt > atmoM) return "orbital";
      return "ground";
    }
    // Returning from orbital/transfer -> ground with 6% hysteresis (65.8 km on Kerbin)
    if (alt < atmoM * 0.94) return "ground";
    return "orbital";
  }

  // Airless body (Mun, Minmus, Ike, etc.): 18 km up / 12 km down hysteresis
  if (currentAuto === "ground") {
    if (alt > 18_000 || (sit === "orbiting" && alt > 15_000)) return "orbital";
    return "ground";
  }
  if (alt < 12_000) return "ground";
  return "orbital";
}

/**
 * Compute craft orientation quaternion in body-centered Three.js RH space from
 * local tangent ENU frame at `posThree` and navball `(pitchDeg, headingDeg, rollDeg)`.
 * Craft local axes match Ground mode: -Z nose, +Y dorsal, +X starboard.
 */
const _upScratch = new THREE.Vector3();
const _eastScratch = new THREE.Vector3();
const _northScratch = new THREE.Vector3();
const _basisMatScratch = new THREE.Matrix4();
const _enuQuatScratch = new THREE.Quaternion();
const _localEulerScratch = new THREE.Euler(0, 0, 0, "YXZ");
const _localQuatScratch = new THREE.Quaternion();
const _northPole = new THREE.Vector3(0, 1, 0);

export function computeOrbitalCraftQuaternion(
  posThree: THREE.Vector3,
  pitchDeg: number,
  headingDeg: number,
  rollDeg: number,
  out: THREE.Quaternion,
): THREE.Quaternion {
  if (posThree.lengthSq() < 1e-6) {
    _localEulerScratch.set(pitchDeg * DEG2RAD, -headingDeg * DEG2RAD, -rollDeg * DEG2RAD, "YXZ");
    return out.setFromEuler(_localEulerScratch);
  }
  _upScratch.copy(posThree).normalize();
  // East = normalize(NorthPole x Up) in Three.js RH (+Y North, +X lon=0, -Z +90E -> at +X: (0,1,0)x(1,0,0) = (0,0,-1) = +90E!)
  _eastScratch.crossVectors(_northPole, _upScratch);
  if (_eastScratch.lengthSq() < 1e-6) {
    _eastScratch.set(0, 0, -1);
  } else {
    _eastScratch.normalize();
  }
  // Local South (+Z in ground ENU where -Z is North) = cross(East, Up)
  // Wait: in Ground ENU, +X = East, +Y = Up, -Z = North => +Z = South = East x Up!
  // Verify RH: East x Up -> at (1,0,0): East=(0,0,-1), Up=(1,0,0) => East x Up = (0,-1,0) = South!
  _northScratch.crossVectors(_eastScratch, _upScratch).normalize(); // actually +Z (South)
  _basisMatScratch.makeBasis(_eastScratch, _upScratch, _northScratch);
  _enuQuatScratch.setFromRotationMatrix(_basisMatScratch);

  _localEulerScratch.set(pitchDeg * DEG2RAD, -headingDeg * DEG2RAD, -rollDeg * DEG2RAD, "YXZ");
  _localQuatScratch.setFromEuler(_localEulerScratch);
  return out.copy(_enuQuatScratch).multiply(_localQuatScratch);
}

/** Shortest-angle interpolation for body rotation angle in [0, 2pi). */
export function lerpAngleRad(a: number, b: number, t: number): number {
  let diff = ((b - a + Math.PI) % TWO_PI + TWO_PI) % TWO_PI - Math.PI;
  if (diff < -Math.PI) diff += TWO_PI;
  return a + diff * t;
}

export interface PoseSample {
  recvMs: number;
  ut: number;
  warp: number;
  // Ground ENU in km
  groundPos: THREE.Vector3;
  groundVel: THREE.Vector3;
  groundQuat: THREE.Quaternion;
  // Inertial Three.js RH in meters
  inertPos: THREE.Vector3;
  inertVel: THREE.Vector3;
  inertQuat: THREE.Quaternion;
  bodyRot: number;
  throttle: number;
  surfSpeedMs: number;
  orbSpeedMs: number;
  vertSpeedMs: number;
  headingRad: number;
}

export interface InterpolatedPose {
  valid: boolean;
  groundPos: THREE.Vector3;
  groundQuat: THREE.Quaternion;
  inertPos: THREE.Vector3;
  inertVel: THREE.Vector3;
  inertQuat: THREE.Quaternion;
  bodyRot: number;
  throttle: number;
  ut: number;
  surfSpeedMs: number;
  orbSpeedMs: number;
  vertSpeedMs: number;
  headingRad: number;
}

/**
 * Render-delay ring buffer + cubic Hermite / velocity-damped interpolator for 20 Hz telemetry.
 * Eliminates the legacy 10 Hz 95ms clamp, C0 arrival-jitter freezes, and 500m camera-snap cliffs.
 */
export class LivePoseInterpolator {
  private readonly buffer: PoseSample[] = [];
  private readonly maxSamples = 16;

  private lastVesselKey: string | null = null;
  private ewmaDtMs = 50;
  private ewmaJitterMs = 6;
  private currentDelayMs = 82;
  private lastRecvMs = 0;

  // Smoothed G-load estimator state (proper acceleration |a_inert - g| / g0)
  private prevGVel: THREE.Vector3 | null = null;
  private prevGPos: THREE.Vector3 | null = null;
  private prevGUt = 0;
  private smoothedGLoad = 0;

  // Reusable output container (zero GC per RAF frame)
  readonly out: InterpolatedPose = {
    valid: false,
    groundPos: new THREE.Vector3(),
    groundQuat: new THREE.Quaternion(),
    inertPos: new THREE.Vector3(),
    inertVel: new THREE.Vector3(),
    inertQuat: new THREE.Quaternion(),
    bodyRot: 0,
    throttle: 0,
    ut: 0,
    surfSpeedMs: 0,
    orbSpeedMs: 0,
    vertSpeedMs: 0,
    headingRad: 0,
  };

  private readonly _m0 = new THREE.Vector3();
  private readonly _m1 = new THREE.Vector3();
  private readonly _chord = new THREE.Vector3();
  private readonly _aInert = new THREE.Vector3();
  private readonly _gVec = new THREE.Vector3();

  reset(): void {
    this.buffer.length = 0;
    this.lastVesselKey = null;
    this.lastRecvMs = 0;
    this.ewmaDtMs = 50;
    this.ewmaJitterMs = 6;
    this.currentDelayMs = 82;
    this.prevGVel = null;
    this.prevGPos = null;
    this.prevGUt = 0;
    this.smoothedGLoad = 0;
    this.out.valid = false;
  }

  get cadenceHz(): number {
    return this.ewmaDtMs > 1 ? 1000 / this.ewmaDtMs : 0;
  }

  get gLoad(): number {
    return this.smoothedGLoad;
  }

  /**
   * Push a 20 Hz VesselTelemetry frame. Returns `{ reset: boolean }` when a genuine
   * vessel/body switch or huge teleport forced a buffer reset (NOT normal fast flight).
   */
  push(
    v: VesselTelemetry,
    ut: number,
    warpFactor: number,
    recvNowMs: number,
    bodyInfo?: BodyCatalogEntry | null,
    fallbackTrailLast?: TrajectoryPoint | null,
  ): { vesselSwitched: boolean; snapped: boolean } {
    const vesselKey = `${v.body}::${v.name}`;
    const vesselSwitched = this.lastVesselKey !== null && this.lastVesselKey !== vesselKey;
    this.lastVesselKey = vesselKey;

    // Ground ENU pose (km)
    const hasPosX = Number.isFinite(v.pos_x);
    const hasPosZ = Number.isFinite(v.pos_z);
    let gx = hasPosX ? v.pos_x * M_TO_KM : 0;
    let gz = hasPosZ ? v.pos_z * M_TO_KM : 0;
    let gy: number;
    if (Number.isFinite(v.alt_agl_m) && v.alt_agl_m > 0) {
      gy = v.alt_agl_m * M_TO_KM;
    } else if (Number.isFinite(v.pos_y) && v.pos_y !== 0) {
      gy = Math.max(0, v.pos_y) * M_TO_KM;
    } else if (fallbackTrailLast) {
      gy = Math.max(0, fallbackTrailLast.alt_agl || fallbackTrailLast.y || 0) * M_TO_KM;
    } else {
      gy = Math.max(0, v.alt_agl_m || 0) * M_TO_KM;
    }
    if (!hasPosX && !hasPosZ && fallbackTrailLast) {
      gx = (Number.isFinite(fallbackTrailLast.x) ? fallbackTrailLast.x : 0) * M_TO_KM;
      gz = (Number.isFinite(fallbackTrailLast.z) ? fallbackTrailLast.z : 0) * M_TO_KM;
    }

    const pitchRad = (v.pitch_deg || 0) * DEG2RAD;
    const hdgRad = (v.heading_deg || 0) * DEG2RAD;
    const rollRad = (v.roll_deg || 0) * DEG2RAD;
    const gQuat = new THREE.Quaternion().setFromEuler(
      new THREE.Euler(pitchRad, -hdgRad, -rollRad, "YXZ"),
    );

    // Derive ENU surface velocity (km/s) from surf_speed + vert_speed + heading
    const surfSpd = Number.isFinite(v.surf_speed_ms) ? v.surf_speed_ms : 0;
    const vertSpd = Number.isFinite(v.vert_speed_ms) ? v.vert_speed_ms : 0;
    const horizSpd = Math.sqrt(Math.max(0, surfSpd * surfSpd - vertSpd * vertSpd));
    const gVel = new THREE.Vector3(
      Math.sin(hdgRad) * horizSpd * M_TO_KM,
      vertSpd * M_TO_KM,
      -Math.cos(hdgRad) * horizSpd * M_TO_KM,
    );

    // Inertial Three.js RH pose (meters & m/s)
    const [ix, iy, iz] = resolveVesselInertialMeters(v);
    const [ivx, ivy, ivz] = kspInertialToThreeMeters(v.vel_inertial);
    const inertPos = new THREE.Vector3(ix, iy, iz);
    const inertVel = new THREE.Vector3(ivx, ivy, ivz);
    const inertQuat = computeOrbitalCraftQuaternion(
      inertPos,
      v.pitch_deg || 0,
      v.heading_deg || 0,
      v.roll_deg || 0,
      new THREE.Quaternion(),
    );

    // Update G-load estimate from inertial kinematics + local gravity
    this.updateGLoad(v, inertPos, inertVel, ut, warpFactor, bodyInfo);

    // Measure inter-arrival interval & jitter
    if (this.lastRecvMs > 0 && !vesselSwitched) {
      const dt = recvNowMs - this.lastRecvMs;
      if (dt >= 15 && dt <= 600) {
        const err = Math.abs(dt - this.ewmaDtMs);
        this.ewmaDtMs = this.ewmaDtMs * 0.85 + dt * 0.15;
        this.ewmaJitterMs = this.ewmaJitterMs * 0.85 + err * 0.15;
        const targetDelay = Math.max(55, Math.min(165, this.ewmaDtMs * 1.45 + this.ewmaJitterMs * 1.3));
        this.currentDelayMs = this.currentDelayMs * 0.9 + targetDelay * 0.1;
      }
    }
    this.lastRecvMs = recvNowMs;

    // Only snap on genuine vessel/body switch or massive teleport (> 4 seconds of travel)
    let snapped = vesselSwitched;
    if (!snapped && this.buffer.length > 0) {
      const prev = this.buffer[this.buffer.length - 1];
      const dtWallS = Math.max(0.05, (recvNowMs - prev.recvMs) / 1000);
      const effWarp = Math.max(1, warpFactor);
      const maxSpeedKmS = Math.max(surfSpd, v.orb_speed_ms || 0, 50) * M_TO_KM;
      const groundJumpKm = prev.groundPos.distanceTo(new THREE.Vector3(gx, gy, gz));
      const inertJumpM = prev.inertPos.distanceTo(inertPos);
      // Generous speed-scaled threshold: never falsely snaps at Mach 6 or under warp
      const maxExpectedGroundKm = Math.max(12.0, maxSpeedKmS * effWarp * Math.max(dtWallS * 5, 3.0));
      const maxExpectedInertM = Math.max(250_000, Math.max(v.orb_speed_ms || 0, 500) * effWarp * Math.max(dtWallS * 6, 4.0));
      if (
        (v.alt_asl_m < 80_000 && groundJumpKm > maxExpectedGroundKm) ||
        (hasNonZeroVec3(v.pos_inertial) && prev.inertPos.lengthSq() > 1e6 && inertJumpM > maxExpectedInertM)
      ) {
        snapped = true;
      }
    }

    if (snapped) {
      this.buffer.length = 0;
    }

    const sample: PoseSample = {
      recvMs: recvNowMs,
      ut: Number.isFinite(ut) ? ut : 0,
      warp: Math.max(1, warpFactor || 1),
      groundPos: new THREE.Vector3(gx, gy, gz),
      groundVel: gVel,
      groundQuat: gQuat,
      inertPos,
      inertVel,
      inertQuat,
      bodyRot: Number.isFinite(v.body_rotation_angle) ? v.body_rotation_angle : 0,
      throttle: Math.max(0, Math.min(1, v.throttle || 0)),
      surfSpeedMs: surfSpd,
      orbSpeedMs: Number.isFinite(v.orb_speed_ms) ? v.orb_speed_ms : 0,
      vertSpeedMs: vertSpd,
      headingRad: hdgRad,
    };

    // Guard non-monotonic timestamps
    if (this.buffer.length > 0 && sample.recvMs <= this.buffer[this.buffer.length - 1].recvMs) {
      sample.recvMs = this.buffer[this.buffer.length - 1].recvMs + 1;
    }

    this.buffer.push(sample);
    if (this.buffer.length > this.maxSamples) {
      this.buffer.shift();
    }

    return { vesselSwitched, snapped };
  }

  private updateGLoad(
    v: VesselTelemetry,
    inertPos: THREE.Vector3,
    inertVel: THREE.Vector3,
    ut: number,
    warpFactor: number,
    bodyInfo?: BodyCatalogEntry | null,
  ): void {
    const mu = getBodyMu(v.body, bodyInfo);
    const sit = (v.situation || "").toLowerCase();
    const r = Math.max(1000, inertPos.length() || (v.body_radius_m || 600_000) + Math.max(0, v.alt_asl_m));
    const gLocal = mu / (r * r);

    let instG: number;
    if (sit === "landed" || sit === "pre_launch" || sit === "splashed") {
      instG = gLocal / G0_MS2 + (v.local_twr ?? 0) * (v.throttle || 0) * (gLocal / G0_MS2);
    } else if (
      warpFactor <= 4 &&
      this.prevGVel &&
      this.prevGPos &&
      ut > this.prevGUt &&
      ut - this.prevGUt >= 0.02 &&
      ut - this.prevGUt <= 1.0 &&
      inertPos.lengthSq() > 1e6
    ) {
      const dt = ut - this.prevGUt;
      this._aInert.subVectors(inertVel, this.prevGVel).divideScalar(dt);
      const invR3 = mu / (r * r * r);
      this._gVec.copy(inertPos).multiplyScalar(-invR3);
      // Proper acceleration = a_inertial - g_gravity
      this._aInert.sub(this._gVec);
      instG = Math.min(25, this._aInert.length() / G0_MS2);
    } else {
      // Fallback under high rails warp: pure thrust acceleration
      instG = (v.local_twr ?? 0) * (v.throttle || 0) * (gLocal / G0_MS2);
    }

    if (Number.isFinite(instG)) {
      this.smoothedGLoad = this.prevGVel ? this.smoothedGLoad * 0.72 + instG * 0.28 : instG;
    }
    this.prevGVel = inertVel.clone();
    this.prevGPos = inertPos.clone();
    this.prevGUt = ut;
  }

  /**
   * Evaluate cubic Hermite spline with tangent clamp so sudden warp changes never overshoot.
   */
  private evalHermite(
    p0: THREE.Vector3,
    v0: THREE.Vector3,
    p1: THREE.Vector3,
    v1: THREE.Vector3,
    dtSec: number,
    u: number,
    out: THREE.Vector3,
  ): void {
    this._chord.subVectors(p1, p0);
    const chordLen = this._chord.length();
    this._m0.copy(v0).multiplyScalar(dtSec);
    this._m1.copy(v1).multiplyScalar(dtSec);

    // Clamp tangents if velocity disagrees sharply with chord (e.g. instant warp change or low speed)
    const maxTan = Math.max(chordLen * 2.2, 1e-6);
    if (this._m0.length() > maxTan) this._m0.setLength(maxTan);
    if (this._m1.length() > maxTan) this._m1.setLength(maxTan);

    const u2 = u * u;
    const u3 = u2 * u;
    const h00 = 2 * u3 - 3 * u2 + 1;
    const h10 = u3 - 2 * u2 + u;
    const h01 = -2 * u3 + 3 * u2;
    const h11 = u3 - u2;

    out.set(
      h00 * p0.x + h10 * this._m0.x + h01 * p1.x + h11 * this._m1.x,
      h00 * p0.y + h10 * this._m0.y + h01 * p1.y + h11 * this._m1.y,
      h00 * p0.z + h10 * this._m0.z + h01 * p1.z + h11 * this._m1.z,
    );
  }

  /** Evaluate smoothly interpolated pose at native RAF `nowMs`. */
  sampleAt(nowMs: number): InterpolatedPose {
    const n = this.buffer.length;
    if (n === 0) {
      this.out.valid = false;
      return this.out;
    }
    this.out.valid = true;

    if (n === 1) {
      const s = this.buffer[0];
      this.out.groundPos.copy(s.groundPos);
      this.out.groundQuat.copy(s.groundQuat);
      this.out.inertPos.copy(s.inertPos);
      this.out.inertVel.copy(s.inertVel);
      this.out.inertQuat.copy(s.inertQuat);
      this.out.bodyRot = s.bodyRot;
      this.out.throttle = s.throttle;
      this.out.ut = s.ut;
      this.out.surfSpeedMs = s.surfSpeedMs;
      this.out.orbSpeedMs = s.orbSpeedMs;
      this.out.vertSpeedMs = s.vertSpeedMs;
      this.out.headingRad = s.headingRad;
      return this.out;
    }

    const renderTimeMs = nowMs - this.currentDelayMs;
    const first = this.buffer[0];
    const last = this.buffer[n - 1];

    if (renderTimeMs <= first.recvMs) {
      this.out.groundPos.copy(first.groundPos);
      this.out.groundQuat.copy(first.groundQuat);
      this.out.inertPos.copy(first.inertPos);
      this.out.inertVel.copy(first.inertVel);
      this.out.inertQuat.copy(first.inertQuat);
      this.out.bodyRot = first.bodyRot;
      this.out.throttle = first.throttle;
      this.out.ut = first.ut;
      this.out.surfSpeedMs = first.surfSpeedMs;
      this.out.orbSpeedMs = first.orbSpeedMs;
      this.out.vertSpeedMs = first.vertSpeedMs;
      this.out.headingRad = first.headingRad;
      return this.out;
    }

    if (renderTimeMs >= last.recvMs) {
      // Gentle exponentially-damped velocity extrapolation absorbs brief packet jitter without freezing!
      const overshootS = Math.min(0.45, (renderTimeMs - last.recvMs) / 1000);
      const tau = 0.14;
      const dampedRealS = tau * (1 - Math.exp(-overshootS / tau));
      const prev = this.buffer[n - 2];
      const dtRealPrev = Math.max(0.01, (last.recvMs - prev.recvMs) / 1000);
      const dtUtPrev = last.ut - prev.ut;
      const effTimeScale =
        dtUtPrev > 0 && dtUtPrev < dtRealPrev * Math.max(last.warp * 4, 20)
          ? dtUtPrev / dtRealPrev
          : last.warp;
      const dampedSimS = dampedRealS * effTimeScale;

      this.out.groundPos.copy(last.groundPos).addScaledVector(last.groundVel, dampedSimS);
      this.out.groundQuat.copy(last.groundQuat);
      this.out.inertPos.copy(last.inertPos).addScaledVector(last.inertVel, dampedSimS);
      this.out.inertVel.copy(last.inertVel);
      this.out.inertQuat.copy(last.inertQuat);
      this.out.bodyRot = last.bodyRot;
      this.out.throttle = last.throttle;
      this.out.ut = last.ut + dampedSimS;
      this.out.surfSpeedMs = last.surfSpeedMs;
      this.out.orbSpeedMs = last.orbSpeedMs;
      this.out.vertSpeedMs = last.vertSpeedMs;
      this.out.headingRad = last.headingRad;
      return this.out;
    }

    // Find bracketing pair [a, b] containing renderTimeMs
    let idx = n - 2;
    for (let i = n - 2; i >= 0; i--) {
      if (this.buffer[i].recvMs <= renderTimeMs) {
        idx = i;
        break;
      }
    }
    const a = this.buffer[idx];
    const b = this.buffer[idx + 1];
    const spanMs = Math.max(1, b.recvMs - a.recvMs);
    const u = Math.max(0, Math.min(1, (renderTimeMs - a.recvMs) / spanMs));

    const dtRealS = spanMs / 1000;
    const dtUtS = b.ut > a.ut ? b.ut - a.ut : dtRealS * Math.max(1, b.warp);

    // Cubic Hermite interpolation in both Ground ENU and Inertial orbital frames
    this.evalHermite(a.groundPos, a.groundVel, b.groundPos, b.groundVel, dtUtS, u, this.out.groundPos);
    this.evalHermite(a.inertPos, a.inertVel, b.inertPos, b.inertVel, dtUtS, u, this.out.inertPos);

    this.out.inertVel.lerpVectors(a.inertVel, b.inertVel, u);
    this.out.groundQuat.slerpQuaternions(a.groundQuat, b.groundQuat, u);
    this.out.inertQuat.slerpQuaternions(a.inertQuat, b.inertQuat, u);
    this.out.bodyRot = lerpAngleRad(a.bodyRot, b.bodyRot, u);
    this.out.throttle = a.throttle + (b.throttle - a.throttle) * u;
    this.out.ut = a.ut + (b.ut - a.ut) * u;
    this.out.surfSpeedMs = a.surfSpeedMs + (b.surfSpeedMs - a.surfSpeedMs) * u;
    this.out.orbSpeedMs = a.orbSpeedMs + (b.orbSpeedMs - a.orbSpeedMs) * u;
    this.out.vertSpeedMs = a.vertSpeedMs + (b.vertSpeedMs - a.vertSpeedMs) * u;
    this.out.headingRad = lerpAngleRad(a.headingRad, b.headingRad, u);

    return this.out;
  }
}
