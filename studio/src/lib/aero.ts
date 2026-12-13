import type {
  AeroAtmoSample,
  AeroAxisTorque,
  AeroBodiesResponse,
  AeroEngine,
  AeroEngineMode,
  AeroEngineOutput,
  AeroEnvelopePoint,
  AeroModel,
  AeroResult,
  AeroSurfaceOutput,
  LiveStickInput,
  PlanetBody,
  StabilityGrade,
  Vec3,
  WindTunnelState,
} from './types';

const DEFAULT_R_GAS = 8.314462618;
const DEFAULT_KERBIN_RHO0 = 1.225;
const DEFAULT_LIFT_SCALE = 15.0;
const DEFAULT_WING_DRAG_SCALE = 6.25;
const DEFAULT_BODY_DRAG_SCALE = 0.8;
const DEG2RAD = Math.PI / 180;
const RAD2DEG = 180 / Math.PI;

function clamp(v: number, lo: number, hi: number): number {
  return v < lo ? lo : v > hi ? hi : v;
}

function dot3(a: Vec3, b: Vec3): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function cross3(a: Vec3, b: Vec3): Vec3 {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}

function norm3(v: Vec3): Vec3 {
  const ln = Math.hypot(v[0], v[1], v[2]);
  if (ln < 1e-12) return [0, 0, 0];
  const inv = 1 / ln;
  return [v[0] * inv, v[1] * inv, v[2] * inv];
}

function rotateAroundAxis(v: Vec3, axis: Vec3, angleRad: number): Vec3 {
  if (Math.abs(angleRad) < 1e-9) return [v[0], v[1], v[2]];
  const k = norm3(axis);
  const c = Math.cos(angleRad);
  const s = Math.sin(angleRad);
  const kv = dot3(k, v);
  const kxv = cross3(k, v);
  const oneMinusC = 1 - c;
  return [
    v[0] * c + kxv[0] * s + k[0] * kv * oneMinusC,
    v[1] * c + kxv[1] * s + k[1] * kv * oneMinusC,
    v[2] * c + kxv[2] * s + k[2] * kv * oneMinusC,
  ];
}

export function evalCurve(pts: Array<[number, number]> | undefined, x: number): number {
  if (!pts || pts.length === 0) return 1.0;
  if (x <= pts[0][0]) return pts[0][1];
  const last = pts.length - 1;
  if (x >= pts[last][0]) return pts[last][1];
  let lo = 0;
  let hi = last;
  while (lo + 1 < hi) {
    const mid = (lo + hi) >> 1;
    if (pts[mid][0] <= x) lo = mid;
    else hi = mid;
  }
  const [x0, y0] = pts[lo];
  const [x1, y1] = pts[hi];
  const dx = x1 - x0;
  if (dx <= 1e-12) return y0;
  return y0 + ((x - x0) / dx) * (y1 - y0);
}

export function sampleAtmosphere(
  bodiesResp: AeroBodiesResponse,
  bodyId: string,
  altM: number,
  speedMs = 0,
): AeroAtmoSample {
  const key = (bodyId || 'kerbin').trim().toLowerCase();
  const body: PlanetBody =
    bodiesResp.bodies[key] ??
    bodiesResp.bodies.kerbin ??
    Object.values(bodiesResp.bodies)[0];

  const rGas = bodiesResp.constants?.r_gas ?? DEFAULT_R_GAS;
  const alt = Math.max(0, Number.isFinite(altM) ? altM : 0);
  const top = body.atmo_top_m;
  const table = body.altitude_table;
  const g = body.gravity_ms2;
  const gamma = body.gamma;
  const molar = body.molar_mass;
  const oxygen = Boolean(body.oxygen);
  const spd = Math.max(0, Number.isFinite(speedMs) ? speedMs : 0);

  if (alt >= top) {
    const tempK = table[table.length - 1][2];
    const soundSpeedMs = Math.sqrt((gamma * rGas * tempK) / molar);
    return {
      bodyId: body.id,
      altM: alt,
      pressureKpa: 0,
      pressureAtm: 0,
      densityKgM3: 0,
      tempK,
      soundSpeedMs,
      mach: spd / Math.max(1, soundSpeedMs),
      qKpa: 0,
      gravityMs2: g,
      oxygen,
      inAtmosphere: false,
    };
  }

  let idx = 0;
  for (let i = 0; i < table.length - 1; i++) {
    if (table[i][0] <= alt && alt <= table[i + 1][0]) {
      idx = i;
      break;
    }
  }

  const [a0, p0, t0] = table[idx];
  const [a1, p1, t1] = table[idx + 1];
  const frac = (alt - a0) / Math.max(1e-9, a1 - a0);
  const tempK = t0 + frac * (t1 - t0);
  const pressureKpa =
    p0 > 0 && p1 > 0
      ? Math.exp(Math.log(p0) + frac * (Math.log(p1) - Math.log(p0)))
      : Math.max(0, p0 + frac * (p1 - p0));

  const densityKgM3 = (pressureKpa * 1000 * molar) / (rGas * Math.max(1, tempK));
  const soundSpeedMs = Math.sqrt((gamma * rGas * Math.max(1, tempK)) / molar);
  const mach = spd / Math.max(1, soundSpeedMs);
  const qKpa = 0.0005 * densityKgM3 * spd * spd;

  return {
    bodyId: body.id,
    altM: alt,
    pressureKpa,
    pressureAtm: pressureKpa / 101.325,
    densityKgM3,
    tempK,
    soundSpeedMs,
    mach,
    qKpa,
    gravityMs2: g,
    oxygen,
    inAtmosphere: pressureKpa > 1e-6,
  };
}

interface MassInertia {
  massT: number;
  com: Vec3;
  inertia: { pitch: number; yaw: number; roll: number };
}

function computeMassAndInertia(model: AeroModel, fuelFrac: number): MassInertia {
  const ff = clamp(fuelFrac, 0, 1);
  const fwd = model.forward_axis;
  const up = model.up_axis;
  const right = model.right_axis;
  const mps = model.mass_points;

  let totalM = 0;
  let cx = 0;
  let cy = 0;
  let cz = 0;
  for (let i = 0; i < mps.length; i++) {
    const mp = mps[i];
    const m = mp[3] + ff * mp[4];
    totalM += m;
    cx += m * mp[0];
    cy += m * mp[1];
    cz += m * mp[2];
  }

  if (totalM <= 1e-6) {
    return { massT: 0.001, com: [0, 0, 0], inertia: { pitch: 1, yaw: 1, roll: 1 } };
  }

  const com: Vec3 = [cx / totalM, cy / totalM, cz / totalM];
  let iPitch = 0;
  let iYaw = 0;
  let iRoll = 0;
  for (let i = 0; i < mps.length; i++) {
    const mp = mps[i];
    const m = mp[3] + ff * mp[4];
    if (m <= 1e-8) continue;
    const dp: Vec3 = [mp[0] - com[0], mp[1] - com[1], mp[2] - com[2]];
    const rRight = dot3(dp, right);
    const rUp = dot3(dp, up);
    const rFwd = dot3(dp, fwd);
    const rSelf = 0.4 * mp[5] * mp[5];
    iPitch += m * (rUp * rUp + rFwd * rFwd + rSelf);
    iYaw += m * (rRight * rRight + rFwd * rFwd + rSelf);
    iRoll += m * (rRight * rRight + rUp * rUp + rSelf);
  }

  return {
    massT: totalM,
    com,
    inertia: {
      pitch: Math.max(0.05, iPitch),
      yaw: Math.max(0.05, iYaw),
      roll: Math.max(0.05, iRoll),
    },
  };
}

function selectEngineMode(modes: AeroEngineMode[], afterburner: boolean): AeroEngineMode {
  if (modes.length <= 1) return modes[0];
  if (afterburner) {
    for (const m of modes) {
      const id = m.id.toLowerCase();
      if (id === 'wet' || id === 'afterburner' || id === 'closedcycle') return m;
    }
    let best = modes[0];
    for (const m of modes) {
      if (m.max_thrust_kn > best.max_thrust_kn) best = m;
    }
    return best;
  }
  for (const m of modes) {
    const id = m.id.toLowerCase();
    if (id === 'dry' || id === 'airbreathing' || id === 'cruise') return m;
  }
  return modes[0];
}

function evalEngineThrust(
  eng: AeroEngine,
  atmo: AeroAtmoSample,
  mach: number,
  afterburner: boolean,
  kerbinRho0: number,
): number {
  const mode = selectEngineMode(eng.modes, afterburner);
  if (!mode) return 0;
  if (mode.requires_oxygen) {
    if (!atmo.oxygen || !atmo.inAtmosphere) return 0;
    const rhoRatio = atmo.densityKgM3 / kerbinRho0;
    const vMult = mode.vel_curve.length > 0 ? evalCurve(mode.vel_curve, mach) : 1.0;
    const aMult = mode.atm_curve.length > 0 ? evalCurve(mode.atm_curve, rhoRatio) : rhoRatio;
    if (aMult < 0.005) return 0;
    let flowMult = Math.max(0, vMult * aMult);
    const fcap = mode.flow_mult_cap;
    if (fcap != null && fcap > 0 && flowMult > fcap) {
      const excess = flowMult - fcap;
      flowMult = fcap + excess / (2.0 + excess / fcap);
    }
    return mode.max_thrust_kn * flowMult;
  }

  const ispVac = mode.isp_vac;
  const ispSl = mode.isp_sl || ispVac;
  if (ispVac > 1e-3) {
    const pAtm = atmo.pressureAtm;
    const isp =
      pAtm <= 1.0
        ? ispVac + (ispSl - ispVac) * pAtm
        : Math.max(0.05 * ispVac, ispSl - (ispVac - ispSl) * (pAtm - 1.0) * 0.5);
    return mode.max_thrust_kn * Math.max(0, isp / ispVac);
  }
  return mode.max_thrust_kn;
}

interface ForceEvalResult {
  liftKn: number;
  dragKn: number;
  torque: Vec3;
  surfaceOutputs: AeroSurfaceOutput[];
  rollDampingKnmPerRadS: number;
}

function evalAeroForcesAndMoments(
  model: AeroModel,
  bodiesResp: AeroBodiesResponse,
  com: Vec3,
  qKpa: number,
  mach: number,
  speedMs: number,
  aoaDeg: number,
  pitchCmd: number,
  rollCmd: number,
  yawCmd: number,
  authScale: number,
  collectOutputs: boolean,
): ForceEvalResult {
  const curves = bodiesResp.curves;
  const consts = bodiesResp.constants;
  const liftScale = consts?.lift_scale_kn_per_kpa ?? DEFAULT_LIFT_SCALE;
  const wingDragScale = consts?.wing_drag_scale_kn_per_kpa ?? DEFAULT_WING_DRAG_SCALE;
  const bodyDragScale = consts?.body_drag_scale ?? DEFAULT_BODY_DRAG_SCALE;

  const fwd = model.forward_axis;
  const up = model.up_axis;
  const right = model.right_axis;

  const aoaRad = aoaDeg * DEG2RAD;
  const ca = Math.cos(aoaRad);
  const sa = Math.sin(aoaRad);

  const vCraft: Vec3 = [
    fwd[0] * ca - up[0] * sa,
    fwd[1] * ca - up[1] * sa,
    fwd[2] * ca - up[2] * sa,
  ];
  const liftAxisGlob: Vec3 = [
    fwd[0] * sa + up[0] * ca,
    fwd[1] * sa + up[1] * ca,
    fwd[2] * sa + up[2] * ca,
  ];
  const dragDirGlob: Vec3 = [-vCraft[0], -vCraft[1], -vCraft[2]];

  const liftMachWing = evalCurve(curves.lift_mach, mach);
  const liftMachBody = evalCurve(curves.body_lift_mach, mach);
  const wingDragMach = evalCurve(curves.wing_drag_mach, mach);

  let fxTot = 0;
  let fyTot = 0;
  let fzTot = 0;
  let txTot = 0;
  let tyTot = 0;
  let tzTot = 0;
  let rollDamping = 0;
  const surfaceOutputs: AeroSurfaceOutput[] = [];
  const invV = speedMs > 1 ? 1 / speedMs : 0;

  const surfaces = model.surfaces;
  for (let i = 0; i < surfaces.length; i++) {
    const s = surfaces[i];
    const lc = s.lift_coeff;
    if (lc <= 1e-6) continue;
    const pos = s.pos;
    const n = s.normal;
    const r: Vec3 = [pos[0] - com[0], pos[1] - com[1], pos[2] - com[2]];
    const stype = s.type;
    const useInt = s.use_internal_drag;

    const sinLoc = clamp(-dot3(vCraft, n), -1, 1);
    const aoaLocRad = Math.asin(sinLoc);

    let deflectionDeg = 0;
    if (stype === 'control') {
      const maxDef = s.ctrl_range_deg * (s.authority_pct / 100) * authScale;
      const axes = s.axes;
      const tauUnit = cross3(r, n);
      let cmd = 0;
      if (axes.pitch && Math.abs(pitchCmd) > 1e-6) {
        const proj = dot3(tauUnit, right);
        if (Math.abs(proj) > 1e-4) {
          cmd += pitchCmd * (proj > 0 ? 1 : -1);
        }
      }
      if (axes.roll && Math.abs(rollCmd) > 1e-6) {
        const proj = dot3(tauUnit, fwd);
        if (Math.abs(proj) > 1e-4) {
          cmd += rollCmd * (proj > 0 ? 1 : -1);
        }
      }
      if (axes.yaw && Math.abs(yawCmd) > 1e-6) {
        const proj = dot3(tauUnit, up);
        if (Math.abs(proj) > 1e-4) {
          cmd += yawCmd * (proj > 0 ? -1 : 1);
        }
      }
      cmd = clamp(cmd, -1, 1);
      deflectionDeg = cmd * maxDef;
    } else if (stype === 'airbrake') {
      if (collectOutputs) {
        surfaceOutputs.push({
          uid: s.uid,
          pos,
          liftVec: [0, 0, 0],
          dragVec: [0, 0, 0],
          deflectionDeg: 0,
        });
      }
      continue;
    }

    const ctrlFrac = stype === 'control' ? clamp(s.ctrl_area, 0, 1) : 0;
    const fixedFrac = 1 - ctrlFrac;
    const lm = useInt ? liftMachWing : liftMachBody;

    const absSFix = Math.abs(sinLoc);
    const sgnFix = sinLoc >= 0 ? 1 : -1;
    const clFix = sgnFix * evalCurve(curves.lift, absSFix);
    const cdFix = useInt ? evalCurve(curves.wing_drag, absSFix) : 0;

    let clCtrl = 0;
    let cdCtrl = 0;
    if (ctrlFrac > 1e-4) {
      const aoaCtrl = clamp(aoaLocRad + deflectionDeg * DEG2RAD, -Math.PI * 0.49, Math.PI * 0.49);
      const sinCtrl = Math.sin(aoaCtrl);
      const absSCtrl = Math.abs(sinCtrl);
      const sgnCtrl = sinCtrl >= 0 ? 1 : -1;
      clCtrl = sgnCtrl * evalCurve(curves.lift, absSCtrl);
      cdCtrl = useInt ? evalCurve(curves.wing_drag, absSCtrl) : 0;
    }

    const clEff = fixedFrac * clFix + ctrlFrac * clCtrl;
    const cdEff = fixedFrac * cdFix + ctrlFrac * cdCtrl;

    const nv = dot3(n, vCraft);
    const nPerp = norm3([n[0] - nv * vCraft[0], n[1] - nv * vCraft[1], n[2] - nv * vCraft[2]]);

    const fLift = liftScale * qKpa * lc * clEff * lm;
    const fDrag = useInt ? wingDragScale * qKpa * lc * cdEff * wingDragMach : 0;

    const lx = nPerp[0] * fLift;
    const ly = nPerp[1] * fLift;
    const lz = nPerp[2] * fLift;
    const dx = dragDirGlob[0] * fDrag;
    const dy = dragDirGlob[1] * fDrag;
    const dz = dragDirGlob[2] * fDrag;

    const fx = lx + dx;
    const fy = ly + dy;
    const fz = lz + dz;

    fxTot += fx;
    fyTot += fy;
    fzTot += fz;
    const tau = cross3(r, [fx, fy, fz]);
    txTot += tau[0];
    tyTot += tau[1];
    tzTot += tau[2];

    if (collectOutputs) {
      const rLat = Math.abs(dot3(r, right));
      const upAlign = Math.abs(dot3(n, up));
      rollDamping += liftScale * qKpa * lc * 1.96 * lm * rLat * rLat * upAlign * invV;
      surfaceOutputs.push({
        uid: s.uid,
        pos,
        liftVec: [lx, ly, lz],
        dragVec: [dx, dy, dz],
        deflectionDeg,
      });
    }
  }

  // Body drag-cube drag (Physics.cfg Mach curves + transonic Sears-Haack wave bump)
  const dMult = evalCurve(curves.drag_mult, mach);
  const dTip = evalCurve(curves.drag_tip, mach);
  const dSurf = evalCurve(curves.drag_surface, mach);
  const dCdPow = evalCurve(curves.drag_cd_power, mach);
  const dm = (mach - 1.05) / 0.22;
  const waveBump = Math.exp(-(dm * dm));
  const sa2 = sa * sa;
  const ca2 = ca * ca;

  const bodies = model.drag_bodies;
  for (let i = 0; i < bodies.length; i++) {
    const db = bodies[i];
    const aFront = db[3];
    const aPlan = db[4];
    const aSide = db[5];
    const cdF = db[6];
    const cdS = db[7];
    const cdFBase = Math.pow(evalCurve(curves.drag_cd, cdF), dCdPow);
    const cdFEff = Math.max(cdFBase, 0.09 + 0.22 * waveBump);
    const cdSEff = Math.max(Math.pow(evalCurve(curves.drag_cd, cdS), dCdPow), 0.18);
    const cdaFront = aFront * cdFEff * dTip * ca2;
    const cdaCross = aPlan * cdSEff * dTip * sa2;
    const cdaSkin = aSide * Math.max(dSurf, 0.008);
    const dPart = bodyDragScale * qKpa * dMult * (cdaFront + cdaCross + cdaSkin);

    const r: Vec3 = [db[0] - com[0], db[1] - com[1], db[2] - com[2]];
    const fdx = dragDirGlob[0] * dPart;
    const fdy = dragDirGlob[1] * dPart;
    const fdz = dragDirGlob[2] * dPart;
    fxTot += fdx;
    fyTot += fdy;
    fzTot += fdz;
    const tau = cross3(r, [fdx, fdy, fdz]);
    txTot += tau[0];
    tyTot += tau[1];
    tzTot += tau[2];
  }

  const totalLiftKn = dot3([fxTot, fyTot, fzTot], liftAxisGlob);
  const totalDragKn = Math.max(0, dot3([fxTot, fyTot, fzTot], dragDirGlob));

  return {
    liftKn: totalLiftKn,
    dragKn: totalDragKn,
    torque: [txTot, tyTot, tzTot],
    surfaceOutputs,
    rollDampingKnmPerRadS: rollDamping,
  };
}

function solveTrimAoa(
  model: AeroModel,
  bodiesResp: AeroBodiesResponse,
  com: Vec3,
  rho: number,
  soundSpeedMs: number,
  speedMs: number,
  weightKn: number,
): { trimAoaDeg: number | null; maxLiftKn: number } {
  if (rho <= 1e-7 || speedMs <= 0.5) {
    return { trimAoaDeg: null, maxLiftKn: 0 };
  }
  const qKpa = 0.0005 * rho * speedMs * speedMs;
  const mach = speedMs / Math.max(1, soundSpeedMs);

  let bestLift = -1e9;
  let prevAoa = 0;
  let prevLift = 0;
  let bracket: [number, number] | null = null;

  for (let step = 0; step <= 30; step += 3) {
    const res = evalAeroForcesAndMoments(
      model,
      bodiesResp,
      com,
      qKpa,
      mach,
      speedMs,
      step,
      0,
      0,
      0,
      1,
      false,
    );
    const lKn = res.liftKn;
    if (lKn > bestLift) bestLift = lKn;
    if (bracket === null && step > 0 && prevLift <= weightKn && weightKn <= lKn) {
      bracket = [prevAoa, step];
    }
    prevAoa = step;
    prevLift = lKn;
  }

  if (bestLift < weightKn) {
    return { trimAoaDeg: null, maxLiftKn: Math.max(0, bestLift) };
  }
  if (bracket === null) {
    return { trimAoaDeg: 0, maxLiftKn: Math.max(0, bestLift) };
  }

  let [lo, hi] = bracket;
  for (let i = 0; i < 12; i++) {
    const mid = 0.5 * (lo + hi);
    const res = evalAeroForcesAndMoments(
      model,
      bodiesResp,
      com,
      qKpa,
      mach,
      speedMs,
      mid,
      0,
      0,
      0,
      1,
      false,
    );
    if (res.liftKn >= weightKn) hi = mid;
    else lo = mid;
  }
  return {
    trimAoaDeg: Math.round(0.5 * (lo + hi) * 100) / 100,
    maxLiftKn: Math.max(0, bestLift),
  };
}

function solveStallSpeed(
  model: AeroModel,
  bodiesResp: AeroBodiesResponse,
  com: Vec3,
  rho: number,
  soundSpeedMs: number,
  weightKn: number,
): number | null {
  if (rho <= 1e-7 || weightKn <= 1e-6) return null;
  const qProbe = 0.0005 * rho * 300 * 300;
  const probe = evalAeroForcesAndMoments(
    model,
    bodiesResp,
    com,
    qProbe,
    300 / Math.max(1, soundSpeedMs),
    300,
    26,
    0,
    0,
    0,
    1,
    false,
  );
  if (probe.liftKn <= 1e-3) return null;

  let lo = 5.0;
  let hi = 600.0;
  const qHi = 0.0005 * rho * hi * hi;
  const hiRes = evalAeroForcesAndMoments(
    model,
    bodiesResp,
    com,
    qHi,
    hi / Math.max(1, soundSpeedMs),
    hi,
    27,
    0,
    0,
    0,
    1,
    false,
  );
  if (hiRes.liftKn < weightKn) return null;

  for (let i = 0; i < 18; i++) {
    const mid = 0.5 * (lo + hi);
    const qMid = 0.0005 * rho * mid * mid;
    const midRes = evalAeroForcesAndMoments(
      model,
      bodiesResp,
      com,
      qMid,
      mid / Math.max(1, soundSpeedMs),
      mid,
      27,
      0,
      0,
      0,
      1,
      false,
    );
    if (midRes.liftKn >= weightKn) hi = mid;
    else lo = mid;
  }
  return Math.round(0.5 * (lo + hi) * 10) / 10;
}

function solveMaxLevelSpeed(
  model: AeroModel,
  bodiesResp: AeroBodiesResponse,
  com: Vec3,
  atmo: AeroAtmoSample,
  weightKn: number,
  afterburner: boolean,
  stallSpeedMs: number | null,
): number {
  if (model.engines.length === 0 || !atmo.inAtmosphere) return 0;
  const rho = atmo.densityKgM3;
  const aMs = atmo.soundSpeedMs;
  const fwd = model.forward_axis;
  const hasSurfaces = model.surfaces.length > 0;
  const kerbinRho0 = bodiesResp.constants?.kerbin_rho0 ?? DEFAULT_KERBIN_RHO0;

  const netThrust = (vMs: number): number => {
    const mach = vMs / Math.max(1, aMs);
    let tTot = 0;
    for (const eng of model.engines) {
      const tEng = evalEngineThrust(eng, atmo, mach, afterburner, kerbinRho0);
      tTot += tEng * Math.max(0, dot3(eng.thrust_dir, fwd));
    }
    if (tTot <= 1e-6) return -1e6;
    const { trimAoaDeg } = solveTrimAoa(model, bodiesResp, com, rho, aMs, vMs, weightKn);
    if (hasSurfaces && trimAoaDeg === null) return -1e6;
    const aoa = trimAoaDeg ?? 6.0;
    const qKpa = 0.0005 * rho * vMs * vMs;
    const res = evalAeroForcesAndMoments(
      model,
      bodiesResp,
      com,
      qKpa,
      mach,
      vMs,
      aoa,
      0,
      0,
      0,
      1,
      false,
    );
    return tTot - res.dragKn;
  };

  const vMaxScan = Math.min(1800, 4.5 * aMs);
  const vStart = Math.max(15, stallSpeedMs ?? 20);
  const step = 15;
  let foundPos = false;
  let lastPosV = 0;
  for (let v = vStart; v <= vMaxScan; v += step) {
    if (netThrust(v) >= 0) {
      foundPos = true;
      lastPosV = v;
    } else if (foundPos) {
      break;
    }
  }

  if (!foundPos || lastPosV <= 0) return 0;

  let lo = lastPosV;
  let hi = Math.min(vMaxScan, lastPosV + step);
  if (netThrust(hi) >= 0) return Math.round(hi * 10) / 10;
  for (let i = 0; i < 12; i++) {
    const mid = 0.5 * (lo + hi);
    if (netThrust(mid) >= 0) lo = mid;
    else hi = mid;
  }
  return Math.round(0.5 * (lo + hi) * 10) / 10;
}

function computeStaticMargin(
  model: AeroModel,
  bodiesResp: AeroBodiesResponse,
  com: Vec3,
  qKpa: number,
  mach: number,
  speedMs: number,
  aoaDeg: number,
): number | null {
  const qStab = Math.max(qKpa, 1.0);
  const da = 1.0;
  const pRes = evalAeroForcesAndMoments(
    model,
    bodiesResp,
    com,
    qStab,
    mach,
    speedMs,
    aoaDeg + da,
    0,
    0,
    0,
    1,
    false,
  );
  const mRes = evalAeroForcesAndMoments(
    model,
    bodiesResp,
    com,
    qStab,
    mach,
    speedMs,
    aoaDeg - da,
    0,
    0,
    0,
    1,
    false,
  );
  const dlDa = (pRes.liftKn - mRes.liftKn) / (2 * da);
  if (Math.abs(dlDa) <= 1e-4) return null;
  const right = model.right_axis;
  const dtauDa = (dot3(pRes.torque, right) - dot3(mRes.torque, right)) / (2 * da);
  const xAcFwd = dtauDa / dlDa;
  return Math.round(-xAcFwd * 1000) / 1000;
}

function gradeStaticMargin(margin: number | null): StabilityGrade {
  if (margin === null) return 'N/A';
  if (margin < 0.0) return 'UNSTABLE';
  if (margin < 0.45) return 'NIMBLE';
  if (margin < 1.6) return 'STABLE';
  return 'SLUGGISH';
}

interface EnvelopeCacheEntry {
  key: string;
  stallSpeedMs: number | null;
  topSpeedMs: number;
  topMach: number;
  dryStaticMarginM: number | null;
  dryStabilityGrade: StabilityGrade;
  wetStaticMarginM: number | null;
  wetStabilityGrade: StabilityGrade;
  envelopePoints: AeroEnvelopePoint[];
}

const envelopeCache = new WeakMap<AeroModel, EnvelopeCacheEntry>();

function getOrBuildEnvelope(
  model: AeroModel,
  bodiesResp: AeroBodiesResponse,
  atmo: AeroAtmoSample,
  com: Vec3,
  weightKn: number,
  fuelFrac: number,
  afterburner: boolean,
): EnvelopeCacheEntry {
  const key = `${atmo.bodyId}|${Math.round(atmo.altM)}|${Math.round(fuelFrac * 1000)}|${afterburner ? 1 : 0}`;
  const cached = envelopeCache.get(model);
  if (cached && cached.key === key) return cached;

  const rho = atmo.densityKgM3;
  const aMs = atmo.soundSpeedMs;
  const fwd = model.forward_axis;
  const kerbinRho0 = bodiesResp.constants?.kerbin_rho0 ?? DEFAULT_KERBIN_RHO0;

  const stallSpeedMs = solveStallSpeed(model, bodiesResp, com, rho, aMs, weightKn);
  const topSpeedMs = solveMaxLevelSpeed(
    model,
    bodiesResp,
    com,
    atmo,
    weightKn,
    afterburner,
    stallSpeedMs,
  );
  const topMach = aMs > 1 ? Math.round((topSpeedMs / aMs) * 100) / 100 : 0;

  // Compute reference dry (0% fuel) and wet (100% fuel) stability margins
  const dryMass = computeMassAndInertia(model, 0.0);
  const wetMass = computeMassAndInertia(model, 1.0);
  const refSpeed = Math.max(80, stallSpeedMs ? stallSpeedMs * 1.4 : 140);
  const refMach = refSpeed / Math.max(1, aMs);
  const dryStaticMarginM = atmo.inAtmosphere
    ? computeStaticMargin(model, bodiesResp, dryMass.com, 5.0, refMach, refSpeed, 4.0)
    : null;
  const wetStaticMarginM = atmo.inAtmosphere
    ? computeStaticMargin(model, bodiesResp, wetMass.com, 5.0, refMach, refSpeed, 4.0)
    : null;

  // 20-point speed sweep for Thrust vs Drag envelope chart
  const vMin = 20;
  const vMax = Math.max(
    360,
    Math.min(1500, Math.max(topSpeedMs * 1.28, (stallSpeedMs ?? 60) * 3.5, 1.6 * aMs)),
  );
  const nPts = 20;
  const envelopePoints: AeroEnvelopePoint[] = [];
  for (let i = 0; i < nPts; i++) {
    const speedMs = vMin + ((vMax - vMin) * i) / (nPts - 1);
    const mach = speedMs / Math.max(1, aMs);
    let thrustKn = 0;
    for (const eng of model.engines) {
      const tEng = evalEngineThrust(eng, atmo, mach, afterburner, kerbinRho0);
      thrustKn += tEng * Math.max(0, dot3(eng.thrust_dir, fwd));
    }
    const { trimAoaDeg } = solveTrimAoa(model, bodiesResp, com, rho, aMs, speedMs, weightKn);
    const aoa = trimAoaDeg ?? 6.0;
    const qKpa = 0.0005 * rho * speedMs * speedMs;
    const res = evalAeroForcesAndMoments(
      model,
      bodiesResp,
      com,
      qKpa,
      mach,
      speedMs,
      aoa,
      0,
      0,
      0,
      1,
      false,
    );
    envelopePoints.push({
      speedMs: Math.round(speedMs),
      thrustKn: Math.round(thrustKn * 10) / 10,
      dragKn: Math.round(res.dragKn * 10) / 10,
      liftKn: Math.round(res.liftKn * 10) / 10,
      weightKn: Math.round(weightKn * 10) / 10,
    });
  }

  const entry: EnvelopeCacheEntry = {
    key,
    stallSpeedMs,
    topSpeedMs,
    topMach,
    dryStaticMarginM,
    dryStabilityGrade: gradeStaticMargin(dryStaticMarginM),
    wetStaticMarginM,
    wetStabilityGrade: gradeStaticMargin(wetStaticMarginM),
    envelopePoints,
  };
  envelopeCache.set(model, entry);
  return entry;
}

interface CachedEnginePrep {
  tEng: number;
  effGDeg: number;
  armSign: number;
}

interface ConditionCacheEntry {
  key: string;
  bodiesResp: AeroBodiesResponse;
  atmo: AeroAtmoSample;
  massT: number;
  weightKn: number;
  com: Vec3;
  inertia: { pitch: number; yaw: number; roll: number };
  staticMarginM: number | null;
  stabilityGrade: StabilityGrade;
  dryStabilityGrade: StabilityGrade;
  wetDryFlipRisk: boolean;
  torqueBreakdown: {
    pitch: AeroAxisTorque;
    roll: AeroAxisTorque;
    yaw: AeroAxisTorque;
  };
  pitchAccelDegS2: number;
  rollAccelDegS2: number;
  yawAccelDegS2: number;
  estRollRateDegS: number;
  trimAoaDeg: number | null;
  maxPullG: number;
  stallSpeedMs: number | null;
  topSpeedMs: number;
  topMach: number;
  envelopePoints: AeroEnvelopePoint[];
  oxygenFlameout: boolean;
  hasDualModeEngine: boolean;
  totalThrustKn: number;
  enginePrep: CachedEnginePrep[];
}

const conditionCache = new WeakMap<AeroModel, ConditionCacheEntry>();

export function evaluateAero(
  model: AeroModel,
  bodiesResp: AeroBodiesResponse,
  state: WindTunnelState,
  stick: LiveStickInput,
): AeroResult {
  const spd = Math.max(0, Number.isFinite(state.speedMs) ? state.speedMs : 0);
  const authScalePct = state.authScalePct ?? 100;
  const gimbalScalePct = state.gimbalScalePct ?? 100;
  const authScale = clamp(authScalePct / 100, 0, 2);
  const gimbalScale = clamp(gimbalScalePct / 100, 0, 2);
  const pitchCmd = clamp(stick.pitch, -1, 1);
  const rollCmd = clamp(stick.roll, -1, 1);
  const yawCmd = clamp(stick.yaw, -1, 1);

  const fwd = model.forward_axis;
  const up = model.up_axis;
  const right = model.right_axis;

  const bodyKey = (state.bodyId || 'kerbin').trim().toLowerCase();
  const condKey = `${bodyKey}|${state.altitudeM}|${spd}|${state.aoaDeg}|${state.fuelFrac}|${state.afterburnerWet ? 1 : 0}|${authScalePct}|${gimbalScalePct}`;

  let cond = conditionCache.get(model);
  let liveAero: ForceEvalResult;

  if (cond && cond.key === condKey && cond.bodiesResp === bodiesResp) {
    // 144 Hz fast path: stick-only update runs a single aero pass + gimbal rotation
    liveAero = evalAeroForcesAndMoments(
      model,
      bodiesResp,
      cond.com,
      cond.atmo.qKpa,
      cond.atmo.mach,
      spd,
      state.aoaDeg,
      pitchCmd,
      rollCmd,
      yawCmd,
      authScale,
      true,
    );
  } else {
    const atmo = sampleAtmosphere(bodiesResp, state.bodyId, state.altitudeM, spd);
    const rho = atmo.densityKgM3;
    const aMs = atmo.soundSpeedMs;
    const mach = atmo.mach;
    const qKpa = atmo.qKpa;
    const kerbinRho0 = bodiesResp.constants?.kerbin_rho0 ?? DEFAULT_KERBIN_RHO0;

    const { massT, com, inertia } = computeMassAndInertia(model, state.fuelFrac);
    const weightKn = massT * atmo.gravityMs2;

    // 1. Live aero forces & surface outputs (also yields stick-independent roll damping)
    liveAero = evalAeroForcesAndMoments(
      model,
      bodiesResp,
      com,
      qKpa,
      mach,
      spd,
      state.aoaDeg,
      pitchCmd,
      rollCmd,
      yawCmd,
      authScale,
      true,
    );

    // 2. Propulsion & max gimbal authority (stick-independent)
    let totalThrustKn = 0;
    let gimbalPitchKnm = 0;
    let gimbalYawKnm = 0;
    let gimbalRollKnm = 0;
    let oxygenFlameout = false;
    let hasDualModeEngine = false;
    const enginePrep: CachedEnginePrep[] = [];

    for (let i = 0; i < model.engines.length; i++) {
      const eng = model.engines[i];
      if (eng.modes.length > 1) hasDualModeEngine = true;
      const activeMode = selectEngineMode(eng.modes, state.afterburnerWet);
      if (activeMode?.requires_oxygen && (!atmo.oxygen || !atmo.inAtmosphere)) {
        oxygenFlameout = true;
      }

      const tEng = evalEngineThrust(eng, atmo, mach, state.afterburnerWet, kerbinRho0);
      totalThrustKn += tEng * Math.max(0, dot3(eng.thrust_dir, fwd));

      const effGDeg = eng.gimbal_range_deg * (eng.gimbal_pct / 100) * gimbalScale;
      const ep = eng.pos;
      const r: Vec3 = [ep[0] - com[0], ep[1] - com[1], ep[2] - com[2]];
      const armFwdSigned = dot3(r, fwd);
      const armFwd = Math.abs(armFwdSigned);
      const armLat = Math.abs(dot3(r, right));
      const armSign = armFwdSigned <= 0 ? 1 : -1;

      if (effGDeg > 1e-4) {
        const fLatMax = tEng * Math.sin(effGDeg * DEG2RAD);
        gimbalPitchKnm += fLatMax * armFwd;
        gimbalYawKnm += fLatMax * armFwd;
        gimbalRollKnm += fLatMax * armLat;
      }

      enginePrep.push({ tEng, effGDeg, armSign });
    }

    // 3. Static longitudinal stability at current flight condition
    const staticMarginM = atmo.inAtmosphere
      ? computeStaticMargin(model, bodiesResp, com, qKpa, mach, spd, state.aoaDeg)
      : null;
    const stabilityGrade = gradeStaticMargin(staticMarginM);

    // 4. Full-stick control authority breakdown per axis (aero + gimbal + RW)
    const tau0 = evalAeroForcesAndMoments(
      model,
      bodiesResp,
      com,
      qKpa,
      mach,
      spd,
      state.aoaDeg,
      0,
      0,
      0,
      authScale,
      false,
    ).torque;
    const tauP1 = evalAeroForcesAndMoments(
      model,
      bodiesResp,
      com,
      qKpa,
      mach,
      spd,
      state.aoaDeg,
      1,
      0,
      0,
      authScale,
      false,
    ).torque;
    const tauR1 = evalAeroForcesAndMoments(
      model,
      bodiesResp,
      com,
      qKpa,
      mach,
      spd,
      state.aoaDeg,
      0,
      1,
      0,
      authScale,
      false,
    ).torque;
    const tauY1 = evalAeroForcesAndMoments(
      model,
      bodiesResp,
      com,
      qKpa,
      mach,
      spd,
      state.aoaDeg,
      0,
      0,
      1,
      authScale,
      false,
    ).torque;

    const aeroPitchKnm = Math.abs(dot3(tauP1, right) - dot3(tau0, right));
    const aeroRollKnm = Math.abs(dot3(tauR1, fwd) - dot3(tau0, fwd));
    const aeroYawKnm = Math.abs(dot3(tauY1, up) - dot3(tau0, up));

    const rwPitch = model.rw_torque[0] ?? 0;
    const rwYaw = model.rw_torque[1] ?? 0;
    const rwRoll = model.rw_torque[2] ?? 0;

    const pitchTotal = aeroPitchKnm + gimbalPitchKnm + rwPitch;
    const rollTotal = aeroRollKnm + gimbalRollKnm + rwRoll;
    const yawTotal = aeroYawKnm + gimbalYawKnm + rwYaw;

    const pitchAccelDegS2 = (pitchTotal / Math.max(0.05, inertia.pitch)) * RAD2DEG;
    const rollAccelDegS2 = (rollTotal / Math.max(0.05, inertia.roll)) * RAD2DEG;
    const yawAccelDegS2 = (yawTotal / Math.max(0.05, inertia.yaw)) * RAD2DEG;

    // Steady-state roll rate estimate: roll control torque balanced by wing aerodynamic roll damping
    const effRollDamping = Math.max(
      liveAero.rollDampingKnmPerRadS,
      0.35 * inertia.roll + 1.2,
    );
    const estRollRateDegS = Math.min(720, (rollTotal / effRollDamping) * RAD2DEG);

    // 5. Trim AoA, max pull G, and cached speed-sweep envelope
    const { trimAoaDeg, maxLiftKn } = solveTrimAoa(
      model,
      bodiesResp,
      com,
      rho,
      aMs,
      spd,
      weightKn,
    );
    const maxPullG = maxLiftKn / Math.max(1e-3, weightKn);

    const env = getOrBuildEnvelope(
      model,
      bodiesResp,
      atmo,
      com,
      weightKn,
      state.fuelFrac,
      state.afterburnerWet,
    );

    const wetDryFlipRisk =
      (env.wetStaticMarginM !== null &&
        env.dryStaticMarginM !== null &&
        env.wetStaticMarginM >= -0.02 &&
        env.dryStaticMarginM < 0.0) ||
      (env.wetStabilityGrade !== 'UNSTABLE' && env.dryStabilityGrade === 'UNSTABLE');

    cond = {
      key: condKey,
      bodiesResp,
      atmo,
      massT,
      weightKn,
      com,
      inertia,
      staticMarginM,
      stabilityGrade,
      dryStabilityGrade: env.dryStabilityGrade,
      wetDryFlipRisk,
      torqueBreakdown: {
        pitch: { aero: aeroPitchKnm, gimbal: gimbalPitchKnm, rw: rwPitch, total: pitchTotal },
        roll: { aero: aeroRollKnm, gimbal: gimbalRollKnm, rw: rwRoll, total: rollTotal },
        yaw: { aero: aeroYawKnm, gimbal: gimbalYawKnm, rw: rwYaw, total: yawTotal },
      },
      pitchAccelDegS2,
      rollAccelDegS2,
      yawAccelDegS2,
      estRollRateDegS,
      trimAoaDeg,
      maxPullG,
      stallSpeedMs: env.stallSpeedMs,
      topSpeedMs: env.topSpeedMs,
      topMach: env.topMach,
      envelopePoints: env.envelopePoints,
      oxygenFlameout,
      hasDualModeEngine,
      totalThrustKn,
      enginePrep,
    };
    conditionCache.set(model, cond);
  }

  // Per-engine gimballed 3D thrust vectors (incorporating live armSign from current CoM)
  const engineOutputs: AeroEngineOutput[] = [];
  for (let i = 0; i < model.engines.length; i++) {
    const eng = model.engines[i];
    const prep = cond.enginePrep[i];
    let gimbalPitchDeg = 0;
    let gimbalYawDeg = 0;
    if (prep.effGDeg > 1e-4) {
      gimbalPitchDeg = pitchCmd * prep.effGDeg * prep.armSign;
      gimbalYawDeg = yawCmd * prep.effGDeg * prep.armSign;
    }

    // Rotate thrust direction cleanly in world RH space (armSign already baked into gimbalPitchDeg/gimbalYawDeg)
    let tDir: Vec3 = eng.thrust_dir;
    if (Math.abs(gimbalPitchDeg) > 1e-4) {
      tDir = rotateAroundAxis(tDir, right, -gimbalPitchDeg * DEG2RAD);
    }
    if (Math.abs(gimbalYawDeg) > 1e-4) {
      tDir = rotateAroundAxis(tDir, up, gimbalYawDeg * DEG2RAD);
    }

    engineOutputs.push({
      uid: eng.uid,
      pos: eng.pos,
      thrustVec: [tDir[0] * prep.tEng, tDir[1] * prep.tEng, tDir[2] * prep.tEng],
      thrustKn: prep.tEng,
      gimbalPitchDeg,
      gimbalYawDeg,
    });
  }

  const excessThrustKn = cond.totalThrustKn - liveAero.dragKn;
  const ldRatio =
    cond.atmo.inAtmosphere && liveAero.dragKn > 1e-4 ? liveAero.liftKn / liveAero.dragKn : 0;

  return {
    atmo: cond.atmo,
    massT: cond.massT,
    weightKn: cond.weightKn,
    com: cond.com,
    inertia: cond.inertia,
    totalLiftKn: liveAero.liftKn,
    totalDragKn: liveAero.dragKn,
    totalThrustKn: cond.totalThrustKn,
    excessThrustKn,
    ldRatio,
    oxygenFlameout: cond.oxygenFlameout,
    hasDualModeEngine: cond.hasDualModeEngine,
    stallSpeedMs: cond.stallSpeedMs,
    trimAoaDeg: cond.trimAoaDeg,
    topSpeedMs: cond.topSpeedMs,
    topMach: cond.topMach,
    maxPullG: cond.maxPullG,
    staticMarginM: cond.staticMarginM,
    stabilityGrade: cond.stabilityGrade,
    dryStabilityGrade: cond.dryStabilityGrade,
    wetDryFlipRisk: cond.wetDryFlipRisk,
    pitchAccelDegS2: cond.pitchAccelDegS2,
    rollAccelDegS2: cond.rollAccelDegS2,
    yawAccelDegS2: cond.yawAccelDegS2,
    estRollRateDegS: cond.estRollRateDegS,
    torqueBreakdown: cond.torqueBreakdown,
    surfaceOutputs: liveAero.surfaceOutputs,
    engineOutputs,
    envelopePoints: cond.envelopePoints,
  };
}
