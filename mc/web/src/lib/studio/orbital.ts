/**
 * Pure TypeScript astrodynamics, Keplerian orbit propagation, SCANsat 3D terrain mesh
 * generation, and Phase-compressed playback helpers for Flight Replay V5.1.
 *
 * Coordinate convention (Three.js right-handed, body-centered):
 *   +Y = North Pole (lat = +90 deg)
 *   +X = Prime Meridian at Equator (lat = 0, lon = 0)
 *   -Z = East 90 deg at Equator (lat = 0, lon = +90 deg)
 *   Prograde rotation is counter-clockwise when viewed from +Y (North Pole).
 */

import * as THREE from 'three';
import type { BodyCatalogEntry, FlightSample, TerrainPayload } from './types';

const DEG2RAD = Math.PI / 180;
const TWO_PI = Math.PI * 2;

export const DEFAULT_DISPLAY_OPTIONS = {
  planetRender: 'xray' as const,
  terrainMode: 'scansat' as const,
  reliefScale: 1 as const,
  showAtmosphere: true,
  showTerminator: true,
  showEquatorialGrid: true,
  transferScale: 'symbolic' as const,
  showBurnSegments: true,
  showApPePins: true,
  showEventMarkers: true,
  labelMode: 'milestones' as const,
  revealMode: 'progressive' as const,
  showTargetOrbit: true,
  showVectors: true,
  multiCraftUtSync: true,
};

export const OVERLAY_PALETTE = [
  '#67e8f9', // cyan
  '#fde68a', // amber
  '#c4b5fd', // violet
  '#86efac', // green
  '#fda4af', // rose
  '#fdba74', // orange
];

// ---------------------------------------------------------------------------
// SCANsat Base64 Heightmap Decoding & Bilinear Sampling
// ---------------------------------------------------------------------------

const decodedHeightCache = new WeakMap<TerrainPayload, Uint8Array | null>();

export function decodeTerrainHeights(terrain: TerrainPayload | null): Uint8Array | null {
  if (!terrain || terrain.source !== 'scansat' || !terrain.heights_b64) return null;
  if (decodedHeightCache.has(terrain)) return decodedHeightCache.get(terrain) ?? null;
  try {
    const bin = atob(terrain.heights_b64);
    const arr = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) {
      arr[i] = bin.charCodeAt(i);
    }
    const expected = terrain.width * terrain.height;
    const result = arr.length >= expected && expected > 0 ? arr : null;
    decodedHeightCache.set(terrain, result);
    return result;
  } catch {
    decodedHeightCache.set(terrain, null);
    return null;
  }
}

/**
 * Sample normalized elevation [0..1] from an equirectangular SCANsat grid.
 * Standard geographic layout: lon in [-180, +180] left->right, lat in [+90, -90] top->bottom.
 */
export function sampleTerrainNorm(
  terrain: TerrainPayload | null,
  latDeg: number,
  lonDeg: number,
): number {
  const grid = decodeTerrainHeights(terrain);
  if (!terrain || !grid) return 0;
  const w = terrain.width;
  const h = terrain.height;
  const lonWrapped = ((((lonDeg + 180) % 360) + 360) % 360) / 360; // [0, 1)
  const latClamped = Math.max(-90, Math.min(90, latDeg));
  const vNorm = (90 - latClamped) / 180; // 0 = North, 1 = South

  const fx = lonWrapped * w - 0.5;
  const fy = vNorm * h - 0.5;
  const x0 = ((Math.floor(fx) % w) + w) % w;
  const x1 = (x0 + 1) % w;
  const y0 = Math.max(0, Math.min(h - 1, Math.floor(fy)));
  const y1 = Math.max(0, Math.min(h - 1, y0 + 1));
  const tx = fx - Math.floor(fx);
  const ty = Math.max(0, Math.min(1, fy - Math.floor(fy)));

  const c00 = grid[y0 * w + x0] / 255;
  const c10 = grid[y0 * w + x1] / 255;
  const c01 = grid[y1 * w + x0] / 255;
  const c11 = grid[y1 * w + x1] / 255;
  const top = c00 + (c10 - c00) * tx;
  const bot = c01 + (c11 - c01) * tx;
  return top + (bot - top) * ty;
}

export function sampleTerrainAltM(
  terrain: TerrainPayload | null,
  latDeg: number,
  lonDeg: number,
): number {
  if (!terrain) return 0;
  const u = sampleTerrainNorm(terrain, latDeg, lonDeg);
  return terrain.min_alt_m + u * (terrain.max_alt_m - terrain.min_alt_m);
}

// ---------------------------------------------------------------------------
// 3D Coordinate Transforms (float64 before Three.js Float32 upload)
// ---------------------------------------------------------------------------

/**
 * Convert body-fixed (lat, lon, alt_m) to body-centered Three.js RH meters.
 * +Y North, +X lon=0, -Z lon=+90E.
 */
export function geodeticToBodyMeters(
  latDeg: number,
  lonDeg: number,
  altM: number,
  radiusM: number,
  rotOffsetRad = 0,
): [number, number, number] {
  const lat = latDeg * DEG2RAD;
  const lon = lonDeg * DEG2RAD + rotOffsetRad;
  const r = radiusM + altM;
  const cosLat = Math.cos(lat);
  return [r * cosLat * Math.cos(lon), r * Math.sin(lat), -r * cosLat * Math.sin(lon)];
}

/**
 * Solve Kepler's equation for true anomaly (rad) given mean anomaly M (rad) and eccentricity e.
 * Supports both elliptic (0 <= e < 1) and hyperbolic (e > 1) orbits.
 */
export function meanAnomalyToTrueAnomaly(M: number, ecc: number): number {
  if (!Number.isFinite(M) || !Number.isFinite(ecc)) return 0;
  if (ecc < 1e-6) return M;

  if (ecc < 1.0) {
    // Wrap M to [-pi, pi]
    let m = ((M + Math.PI) % TWO_PI + TWO_PI) % TWO_PI - Math.PI;
    let E = ecc < 0.8 ? m : Math.sign(m || 1) * Math.PI;
    for (let i = 0; i < 12; i++) {
      const f = E - ecc * Math.sin(E) - m;
      const fp = 1 - ecc * Math.cos(E);
      const dE = f / Math.max(1e-9, fp);
      E -= dE;
      if (Math.abs(dE) < 1e-10) break;
    }
    const halfE = E * 0.5;
    return 2 * Math.atan2(Math.sqrt(1 + ecc) * Math.sin(halfE), Math.sqrt(1 - ecc) * Math.cos(halfE));
  }

  // Hyperbolic: M = e sinh(H) - H
  let H = Math.asinh(M / ecc);
  for (let i = 0; i < 15; i++) {
    const f = ecc * Math.sinh(H) - H - M;
    const fp = ecc * Math.cosh(H) - 1;
    const dH = f / Math.max(1e-9, fp);
    H -= dH;
    if (Math.abs(dH) < 1e-10) break;
  }
  const halfH = H * 0.5;
  return 2 * Math.atan2(Math.sqrt(ecc + 1) * Math.sinh(halfH), Math.sqrt(ecc - 1) * Math.cosh(halfH));
}

/**
 * Compute body-centered inertial Three.js RH meters from Keplerian elements + true anomaly.
 */
export function keplerToBodyMeters(
  smaM: number,
  ecc: number,
  incDeg: number,
  lanDeg: number,
  argpDeg: number,
  taRad: number,
): [number, number, number] {
  const e = Math.max(0, ecc);
  const a = Math.abs(smaM);
  const p = e < 1.0 ? a * (1 - e * e) : a * (e * e - 1);
  const denom = 1 + e * Math.cos(taRad);
  if (denom <= 1e-4) return [0, 0, 0];
  const r = p / denom;

  const xOrb = r * Math.cos(taRad);
  const yOrb = r * Math.sin(taRad);

  const inc = incDeg * DEG2RAD;
  const lan = lanDeg * DEG2RAD;
  const argp = argpDeg * DEG2RAD;

  const cO = Math.cos(lan);
  const sO = Math.sin(lan);
  const ci = Math.cos(inc);
  const si = Math.sin(inc);
  const cw = Math.cos(argp);
  const sw = Math.sin(argp);

  const px = cO * cw - sO * sw * ci;
  const py = sO * cw + cO * sw * ci;
  const pz = sw * si;

  const qx = -cO * sw - sO * cw * ci;
  const qy = -sO * sw + cO * cw * ci;
  const qz = cw * si;

  const xEci = px * xOrb + qx * yOrb;
  const yEci = py * xOrb + qy * yOrb;
  const zEci = pz * xOrb + qz * yOrb;

  // Map ECI (Z north, X vernal, Y +90E) -> Three.js RH (Y north, X vernal, -Z +90E)
  return [xEci, zEci, -yEci];
}

export function hasValidKepler(s: FlightSample): boolean {
  return (
    s.sma != null &&
    Number.isFinite(s.sma) &&
    Math.abs(s.sma) > 1000 &&
    s.ecc != null &&
    Number.isFinite(s.ecc) &&
    s.inc != null &&
    s.lan != null &&
    s.argp != null &&
    (s.ta != null || s.ma != null)
  );
}

export function sampleToBodyMeters(
  s: FlightSample,
  radiusM: number,
  useInertialKepler = true,
): [number, number, number] {
  if (useInertialKepler && hasValidKepler(s)) {
    const ta =
      s.ta != null && Number.isFinite(s.ta)
        ? s.ta
        : meanAnomalyToTrueAnomaly(s.ma ?? 0, s.ecc ?? 0);
    return keplerToBodyMeters(s.sma!, s.ecc!, s.inc!, s.lan!, s.argp!, ta);
  }
  return geodeticToBodyMeters(s.lat, s.lon, s.alt, radiusM);
}

/**
 * Sample an analytical Keplerian orbit conic (full ellipse or bounded hyperbolic branch).
 */
export function sampleKeplerConicMeters(
  smaM: number,
  ecc: number,
  incDeg: number,
  lanDeg: number,
  argpDeg: number,
  segments = 128,
  maxRadiusM?: number,
): Array<[number, number, number]> {
  const pts: Array<[number, number, number]> = [];
  if (!Number.isFinite(smaM) || Math.abs(smaM) < 1000 || !Number.isFinite(ecc)) return pts;

  if (ecc < 0.995) {
    for (let i = 0; i <= segments; i++) {
      const ta = (i / segments) * TWO_PI;
      pts.push(keplerToBodyMeters(smaM, ecc, incDeg, lanDeg, argpDeg, ta));
    }
    return pts;
  }

  // Hyperbolic / near-parabolic branch clamped to maxRadiusM
  const e = Math.max(1.001, ecc);
  const a = Math.abs(smaM);
  const p = a * (e * e - 1);
  const asym = Math.acos(-1 / e) - 0.06;
  let taLimit = asym;
  if (maxRadiusM && maxRadiusM > p / (1 + e)) {
    const cosLim = Math.max(-1 / e + 0.01, (p / maxRadiusM - 1) / e);
    if (cosLim <= 1 && cosLim >= -1) {
      taLimit = Math.min(asym, Math.acos(cosLim));
    }
  }
  for (let i = 0; i <= segments; i++) {
    const ta = -taLimit + (i / segments) * (2 * taLimit);
    pts.push(keplerToBodyMeters(smaM, e, incDeg, lanDeg, argpDeg, ta));
  }
  return pts;
}

export function trueAnomalyToMeanAnomaly(taRad: number, ecc: number): number {
  if (!Number.isFinite(taRad) || !Number.isFinite(ecc)) return 0;
  if (ecc < 1e-6) return taRad;
  if (ecc < 1.0) {
    const halfTa = taRad * 0.5;
    const E = 2 * Math.atan2(Math.sqrt(1 - ecc) * Math.sin(halfTa), Math.sqrt(1 + ecc) * Math.cos(halfTa));
    return E - ecc * Math.sin(E);
  }
  const halfTa = taRad * 0.5;
  const t = Math.sqrt((ecc - 1) / (ecc + 1)) * Math.tan(halfTa);
  const clamped = Math.max(-0.999999, Math.min(0.999999, t));
  const H = 2 * Math.atanh(clamped);
  return ecc * Math.sinh(H) - H;
}

/**
 * Propagate an orbital sample strictly forward/backward in time using exact Keplerian mean motion.
 */
export function propagateSampleToUT(
  s: FlightSample,
  ut: number,
  radiusM: number,
  mu: number,
): [number, number, number] {
  if (!hasValidKepler(s) || mu <= 0 || !Number.isFinite(ut) || !Number.isFinite(s.ut)) {
    return sampleToBodyMeters(s, radiusM);
  }
  const ecc = s.ecc!;
  const sma = s.sma!;
  const dt = ut - s.ut;
  if (Math.abs(dt) < 1e-4) {
    return sampleToBodyMeters(s, radiusM);
  }
  if (ecc < 0.995 && sma > 1000) {
    const n = Math.sqrt(mu / (sma * sma * sma));
    const m0 =
      s.ta != null && Number.isFinite(s.ta)
        ? trueAnomalyToMeanAnomaly(s.ta, ecc)
        : (s.ma ?? 0);
    const m = m0 + n * dt;
    const ta = meanAnomalyToTrueAnomaly(m, ecc);
    return keplerToBodyMeters(sma, ecc, s.inc!, s.lan!, s.argp!, ta);
  }
  if (ecc > 1.005 && Math.abs(sma) > 1000) {
    const a = Math.abs(sma);
    const n = Math.sqrt(mu / (a * a * a));
    const m0 =
      s.ta != null && Number.isFinite(s.ta)
        ? trueAnomalyToMeanAnomaly(s.ta, ecc)
        : (s.ma ?? 0);
    const m = m0 + n * dt;
    const ta = meanAnomalyToTrueAnomaly(m, ecc);
    return keplerToBodyMeters(sma, ecc, s.inc!, s.lan!, s.argp!, ta);
  }
  return sampleToBodyMeters(s, radiusM);
}

/**
 * Interpolate a vessel's body-centered 3D position between two bracket samples (a, b)
 * using dual-endpoint Keplerian propagation so circular-orbit argp/lan wobble and +-pi
 * true-anomaly seams never cause backward orbital reversals.
 */
export function interpolateKeplerPosition(
  a: FlightSample,
  b: FlightSample,
  u: number,
  radiusM: number,
  mu: number,
): [number, number, number] {
  const frac = Math.max(0, Math.min(1, u));
  if (frac <= 1e-6) return sampleToBodyMeters(a, radiusM);
  if (frac >= 1 - 1e-6) return sampleToBodyMeters(b, radiusM);

  const sameBody = (a.body || 'Kerbin').toLowerCase() === (b.body || 'Kerbin').toLowerCase();
  const dtUt = b.ut - a.ut;
  if (sameBody && mu > 0 && dtUt > 0 && hasValidKepler(a) && hasValidKepler(b)) {
    const ut = a.ut + dtUt * frac;
    const pA = propagateSampleToUT(a, ut, radiusM, mu);
    const pB = propagateSampleToUT(b, ut, radiusM, mu);
    // Guard against degenerate propagation (e.g. near parabolic asymptote)
    const rA = pA[0] * pA[0] + pA[1] * pA[1] + pA[2] * pA[2];
    const rB = pB[0] * pB[0] + pB[1] * pB[1] + pB[2] * pB[2];
    if (rA > 1e6 && rB > 1e6) {
      return [
        pA[0] + (pB[0] - pA[0]) * frac,
        pA[1] + (pB[1] - pA[1]) * frac,
        pA[2] + (pB[2] - pA[2]) * frac,
      ];
    }
  }
  const p0 = sampleToBodyMeters(a, radiusM);
  const p1 = sampleToBodyMeters(b, radiusM);
  return [
    p0[0] + (p1[0] - p0[0]) * frac,
    p0[1] + (p1[1] - p0[1]) * frac,
    p0[2] + (p1[2] - p0[2]) * frac,
  ];
}

/**
 * Binary-search samples by mission time `t` (or KSP `ut`) and return exact Kepler-propagated
 * 3D body-centered meters (eliminating linear ta/argp/lan wraparound artifacts).
 */
export function sampleBodyMetersAtTime(
  samples: FlightSample[],
  queryTime: number,
  radiusM: number,
  mu: number,
  byUT = false,
): { pos: [number, number, number]; sample: FlightSample } | null {
  if (samples.length === 0) return null;
  const key = (s: FlightSample) => (byUT ? s.ut : s.t);
  if (queryTime <= key(samples[0])) {
    return { pos: sampleToBodyMeters(samples[0], radiusM), sample: samples[0] };
  }
  const last = samples[samples.length - 1];
  if (queryTime >= key(last)) {
    return { pos: sampleToBodyMeters(last, radiusM), sample: last };
  }
  let lo = 0;
  let hi = samples.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (key(samples[mid]) <= queryTime) lo = mid;
    else hi = mid;
  }
  const a = samples[lo];
  const b = samples[hi];
  const span = key(b) - key(a);
  const u = span > 1e-6 ? Math.max(0, Math.min(1, (queryTime - key(a)) / span)) : 0;
  return {
    pos: interpolateKeplerPosition(a, b, u, radiusM, mu),
    sample: u < 0.5 ? a : b,
  };
}

/**
 * Sample an analytical Keplerian arc between two consecutive orbital samples using
 * forward/backward Keplerian mean-motion propagation (strictly prograde, immune to
 * circular-orbit argp/lan jitter and +-pi true-anomaly wraps).
 */
export function sampleKeplerArcBetween(
  a: FlightSample,
  b: FlightSample,
  steps = 24,
  mu = 0,
  radiusM = 600_000,
): Array<[number, number, number]> {
  if (!hasValidKepler(a)) return [];
  const ecc = a.ecc!;
  const dtUt = b.ut - a.ut;
  if (mu > 0 && dtUt > 0 && hasValidKepler(b) && (a.body || 'Kerbin').toLowerCase() === (b.body || 'Kerbin').toLowerCase()) {
    const sma = Math.abs(a.sma!);
    const nMotion = sma > 1000 ? Math.sqrt(mu / (sma * sma * sma)) : 0;
    const sweepRad = Math.max(0.01, nMotion * dtUt);
    // Cap multi-revolution warp draws at 96 points so long coasts render smoothly without blowing up vertices
    const nPts = Math.max(2, Math.min(Math.max(steps, 96), Math.ceil(sweepRad / 0.08)));
    const out: Array<[number, number, number]> = [];
    for (let i = 0; i <= nPts; i++) {
      out.push(interpolateKeplerPosition(a, b, i / nPts, radiusM, mu));
    }
    return out;
  }

  // Fallback when mu is unavailable: Cartesian chord between exact endpoints
  return [sampleToBodyMeters(a, radiusM), sampleToBodyMeters(b, radiusM)];
}

/**
 * Propagate a celestial body's position relative to its parent at KSP UT (seconds).
 */
export function bodyPositionAtUT(
  body: BodyCatalogEntry,
  parentMu: number,
  ut: number,
): [number, number, number] {
  if (!body.parent || body.sma_m <= 0 || parentMu <= 0) return [0, 0, 0];
  const n = Math.sqrt(parentMu / Math.pow(body.sma_m, 3));
  const ma = body.ma0_rad + n * ut;
  const ta = meanAnomalyToTrueAnomaly(ma, body.ecc);
  return keplerToBodyMeters(body.sma_m, body.ecc, body.inc_deg, body.lan_deg, body.argp_deg, ta);
}

/**
 * Compute Ap and Pe positions in body-centered meters for an elliptical orbit.
 */
export function computeApPeMeters(
  smaM: number,
  ecc: number,
  incDeg: number,
  lanDeg: number,
  argpDeg: number,
): { pe: [number, number, number]; ap: [number, number, number] | null } {
  const pe = keplerToBodyMeters(smaM, ecc, incDeg, lanDeg, argpDeg, 0);
  const ap = ecc < 0.995 ? keplerToBodyMeters(smaM, ecc, incDeg, lanDeg, argpDeg, Math.PI) : null;
  return { pe, ap };
}

// ---------------------------------------------------------------------------
// Three.js 3D SCANsat Terrain Sphere & Airless LZ Patch Builders
// ---------------------------------------------------------------------------

/**
 * Build a 180 x 90 displaced 3D sphere BufferGeometry directly from SCANsat heightmap data.
 * Exact registration with geodeticToBodyMeters(): +Y North, +X lon=0, -Z lon=+90E.
 *
 * `scaleFactor` converts meters -> Three.js world units (e.g. 10 / radius_m so R = 10 units).
 */
export function buildPlanetTerrainGeometry(
  terrain: TerrainPayload,
  scaleFactor: number,
  useScansat: boolean,
  reliefScale: 1 | 2,
): THREE.BufferGeometry {
  const hasGrid = useScansat && terrain.source === 'scansat' && terrain.width > 0 && terrain.height > 0;
  const grid = hasGrid ? decodeTerrainHeights(terrain) : null;

  const segLon = hasGrid ? terrain.width : 72;
  const segLat = hasGrid ? terrain.height : 36;
  const cols = segLon + 1;
  const rows = segLat + 1;
  const vertCount = cols * rows;

  const positions = new Float32Array(vertCount * 3);
  const colors = new Float32Array(vertCount * 3);
  const indices: number[] = [];

  const R = terrain.radius_m;
  const minAlt = terrain.min_alt_m;
  const altSpan = terrain.max_alt_m - terrain.min_alt_m;
  const isKerbin = terrain.body.toLowerCase() === 'kerbin';
  const isMinmus = terrain.body.toLowerCase() === 'minmus';

  let pIdx = 0;
  let cIdx = 0;

  for (let j = 0; j < rows; j++) {
    const v = j / segLat; // 0 = North (+90), 1 = South (-90)
    const latDeg = 90 - v * 180;
    const latRad = latDeg * DEG2RAD;
    const cosLat = Math.cos(latRad);
    const sinLat = Math.sin(latRad);
    const gy = grid ? Math.min(terrain.height - 1, Math.floor(v * (terrain.height - 1))) : 0;

    for (let i = 0; i < cols; i++) {
      const u = i / segLon; // 0 = -180, 0.5 = 0, 1 = +180
      const lonDeg = -180 + u * 360;
      const lonRad = lonDeg * DEG2RAD;

      let norm = 0;
      if (grid) {
        const gx = i % terrain.width;
        norm = grid[gy * terrain.width + gx] / 255;
      }

      const altM = grid ? minAlt + norm * altSpan : 0;
      const dispM = grid ? altM * reliefScale : 0;
      const rWorld = (R + dispM) * scaleFactor;

      positions[pIdx++] = rWorld * cosLat * Math.cos(lonRad);
      positions[pIdx++] = rWorld * sinLat;
      positions[pIdx++] = -rWorld * cosLat * Math.sin(lonRad);

      // Monochrome aerospace contour shading with subtle ocean/flat contrast
      let lum = 0.24 + norm * 0.62;
      let rC = lum;
      let gC = lum;
      let bC = lum;

      if (!grid) {
        // Clean monochrome studio sphere
        rC = 0.28;
        gC = 0.29;
        bC = 0.31;
      } else if (isKerbin) {
        // Subtle dark slate oceans vs crisp light-silver continents & ridges
        if (norm < 0.09) {
          rC = 0.11;
          gC = 0.13;
          bC = 0.17;
        } else {
          const land = Math.min(1, (norm - 0.09) / 0.85);
          rC = 0.24 + land * 0.62;
          gC = 0.26 + land * 0.60;
          bC = 0.27 + land * 0.58;
        }
      } else if (isMinmus) {
        // Flat frozen lakebeds slightly cooler slate, high ridges bright silver-mint
        if (norm < 0.14) {
          rC = 0.14;
          gC = 0.19;
          bC = 0.19;
        } else {
          const hi = Math.min(1, (norm - 0.14) / 0.86);
          rC = 0.24 + hi * 0.62;
          gC = 0.28 + hi * 0.64;
          bC = 0.28 + hi * 0.62;
        }
      }

      colors[cIdx++] = rC;
      colors[cIdx++] = gC;
      colors[cIdx++] = bC;
    }
  }

  for (let j = 0; j < segLat; j++) {
    for (let i = 0; i < segLon; i++) {
      const a = j * cols + i;
      const b = a + 1;
      const c = (j + 1) * cols + i;
      const d = c + 1;
      // Outward CCW winding
      indices.push(a, c, b);
      indices.push(b, c, d);
    }
  }

  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geom.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  geom.setIndex(indices);
  geom.computeVertexNormals();
  return geom;
}

/**
 * Build a 48 x 48 local ENU terrain patch around (centerLat, centerLon) from SCANsat data.
 * Coordinates are in km (+X East, +Y Alt km MSL, -Z North).
 */
export function buildLandingPatchGeometry(
  terrain: TerrainPayload | null,
  centerLat: number,
  centerLon: number,
  halfSpanKm: number,
  useScansat: boolean,
  reliefScale: 1 | 2,
  segments = 48,
): { geometry: THREE.BufferGeometry; minAltKm: number; maxAltKm: number } {
  const radiusKm = (terrain?.radius_m ?? 60_000) / 1000;
  const cols = segments + 1;
  const rows = segments + 1;
  const positions = new Float32Array(cols * rows * 3);
  const colors = new Float32Array(cols * rows * 3);
  const indices: number[] = [];

  const degPerKmLat = 180 / (Math.PI * radiusKm);
  const cosCenterLat = Math.max(0.15, Math.cos(centerLat * DEG2RAD));
  const degPerKmLon = degPerKmLat / cosCenterLat;

  const hasGrid = Boolean(useScansat && terrain && terrain.source === 'scansat');
  let minAltKm = Infinity;
  let maxAltKm = -Infinity;

  const altsKm = new Float32Array(cols * rows);
  for (let j = 0; j < rows; j++) {
    const v = j / segments; // 0 -> +halfSpanKm (North, -Z), 1 -> -halfSpanKm (South, +Z)
    const northKm = (0.5 - v) * 2 * halfSpanKm;
    const lat = centerLat + northKm * degPerKmLat;
    for (let i = 0; i < cols; i++) {
      const u = i / segments; // 0 -> -halfSpanKm (West), 1 -> +halfSpanKm (East)
      const eastKm = (u - 0.5) * 2 * halfSpanKm;
      const lon = centerLon + eastKm * degPerKmLon;
      const altKm = hasGrid
        ? (sampleTerrainAltM(terrain, lat, lon) * reliefScale) / 1000
        : 0;
      const idx = j * cols + i;
      altsKm[idx] = altKm;
      if (altKm < minAltKm) minAltKm = altKm;
      if (altKm > maxAltKm) maxAltKm = altKm;
    }
  }

  if (!Number.isFinite(minAltKm)) minAltKm = 0;
  if (!Number.isFinite(maxAltKm)) maxAltKm = 0;
  const altRange = Math.max(0.05, maxAltKm - minAltKm);

  let pIdx = 0;
  let cIdx = 0;
  for (let j = 0; j < rows; j++) {
    const v = j / segments;
    const zKm = (v - 0.5) * 2 * halfSpanKm; // -Z North, +Z South
    for (let i = 0; i < cols; i++) {
      const u = i / segments;
      const xKm = (u - 0.5) * 2 * halfSpanKm; // +X East
      const yKm = altsKm[j * cols + i];

      positions[pIdx++] = xKm;
      positions[pIdx++] = yKm;
      positions[pIdx++] = zKm;

      const norm = (yKm - minAltKm) / altRange;
      // Subtle contour bands every ~250m
      const contour = Math.abs(((yKm * 4) % 1) - 0.5) < 0.04 ? 0.1 : 0;
      const base = hasGrid ? 0.18 + norm * 0.58 + contour : 0.22;
      colors[cIdx++] = Math.min(1, base);
      colors[cIdx++] = Math.min(1, base + (hasGrid && norm < 0.15 ? 0.04 : 0));
      colors[cIdx++] = Math.min(1, base + (hasGrid && norm < 0.15 ? 0.04 : 0));
    }
  }

  for (let j = 0; j < segments; j++) {
    for (let i = 0; i < segments; i++) {
      const a = j * cols + i;
      const b = a + 1;
      const c = (j + 1) * cols + i;
      const d = c + 1;
      indices.push(a, c, b);
      indices.push(b, c, d);
    }
  }

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return { geometry, minAltKm, maxAltKm };
}

/**
 * Project (lat, lon, alt_m) into local LZ ENU kilometers relative to (centerLat, centerLon).
 */
export function latLonAltToLocalKm(
  latDeg: number,
  lonDeg: number,
  altM: number,
  centerLat: number,
  centerLon: number,
  radiusM: number,
): [number, number, number] {
  const radiusKm = radiusM / 1000;
  const dLat = (latDeg - centerLat) * DEG2RAD;
  const dLon = ((((lonDeg - centerLon + 180) % 360) + 360) % 360 - 180) * DEG2RAD;
  const cosLat = Math.cos(centerLat * DEG2RAD);
  const eastKm = dLon * cosLat * radiusKm;
  const northKm = dLat * radiusKm;
  return [eastKm, altM / 1000, -northKm];
}

// ---------------------------------------------------------------------------
// Phase-Compressed Playback Clock
// ---------------------------------------------------------------------------

/**
 * Compute adaptive simulation-seconds per real-second for `Phase` playback mode.
 * Compresses multi-hour warp coasts so a 50-hour transfer plays in ~6s, while keeping
 * active burns, ascent, landing, and docking smooth near 1x-4x.
 */
export function computePhasePlaybackRate(
  samples: FlightSample[],
  currentTime: number,
  windowDurationS: number,
): number {
  const n = samples.length;
  if (n < 2) return 1;

  // Binary search bracket around currentTime
  let lo = 0;
  let hi = n - 1;
  while (lo + 1 < hi) {
    const mid = (lo + hi) >> 1;
    if (samples[mid].t <= currentTime) lo = mid;
    else hi = mid;
  }

  const a = samples[lo];
  const b = samples[Math.min(n - 1, lo + 1)];
  const dtGap = Math.max(0, b.t - a.t);
  const burning = a.thr > 0.02 || (a.thrust_kn ?? 0) > 0.1 || b.thr > 0.02;
  const lowPhase =
    a.sit === 'flying' ||
    a.sit === 'landed' ||
    a.sit === 'pre_launch' ||
    (a.phase || '').toLowerCase().includes('land') ||
    (a.phase || '').toLowerCase().includes('dock') ||
    (a.phase || '').toLowerCase().includes('ascent');

  // Long sparse coast gap (e.g. 10 min .. 50 hr between Keplerian samples)
  if (!burning && dtGap > 20) {
    return Math.max(10, Math.min(30000, dtGap / 1.2));
  }
  if (!burning && a.warp >= 10) {
    return Math.min(2000, a.warp * 4);
  }
  if (burning) {
    return windowDurationS > 3600 ? 4 : 2;
  }
  if (lowPhase) {
    return 2;
  }
  // Orbital coast with denser samples
  return windowDurationS > 7200 ? 40 : windowDurationS > 900 ? 10 : 4;
}
