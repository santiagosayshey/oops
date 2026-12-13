import type { FlightColorMode, FlightSample } from './types';

const PHASE_PALETTE: Record<string, string> = {
  takeoff: '#9ece6a',
  launch: '#9ece6a',
  ascent: '#7aa2f7',
  climb: '#7dcfff',
  gravity_turn: '#7aa2f7',
  cruise: '#7dcfff',
  transit: '#7dcfff',
  coast: '#a9b1d6',
  circularize: '#bb9af7',
  orbit: '#bb9af7',
  approach: '#e0af68',
  align: '#e0af68',
  final: '#ff9e64',
  landing: '#f7768e',
  autoland: '#f7768e',
  rollout: '#f7768e',
  reentry: '#f7768e',
  science: '#73daca',
};

const FALLBACK_PHASE_COLORS = [
  '#7aa2f7',
  '#7dcfff',
  '#9ece6a',
  '#e0af68',
  '#bb9af7',
  '#f7768e',
  '#73daca',
  '#ff9e64',
];

export function phaseColor(phase: string): string {
  const low = (phase || 'flight').toLowerCase().trim();
  if (PHASE_PALETTE[low]) return PHASE_PALETTE[low];
  for (const [key, col] of Object.entries(PHASE_PALETTE)) {
    if (low.includes(key)) return col;
  }
  let hash = 0;
  for (let i = 0; i < low.length; i++) {
    hash = ((hash << 5) - hash + low.charCodeAt(i)) | 0;
  }
  return FALLBACK_PHASE_COLORS[Math.abs(hash) % FALLBACK_PHASE_COLORS.length];
}

export function warpColor(warp: number): string {
  if (warp <= 1) return '#7dcfff';
  if (warp === 2) return '#e0af68';
  if (warp === 3) return '#ff9e64';
  return '#f7768e';
}

const SPEED_STOPS: Array<[number, [number, number, number]]> = [
  [0.0, [59, 130, 246]], // blue
  [0.25, [125, 207, 255]], // cyan
  [0.5, [158, 206, 106]], // emerald
  [0.75, [224, 175, 104]], // amber
  [1.0, [247, 118, 142]], // coral/magenta
];

export function speedColorRgb(spd: number, maxSpd: number): [number, number, number] {
  const u = Math.max(0, Math.min(1, maxSpd > 1e-3 ? spd / maxSpd : 0));
  for (let i = 0; i < SPEED_STOPS.length - 1; i++) {
    const [u0, c0] = SPEED_STOPS[i];
    const [u1, c1] = SPEED_STOPS[i + 1];
    if (u <= u1 || i === SPEED_STOPS.length - 2) {
      const f = Math.max(0, Math.min(1, (u - u0) / Math.max(1e-6, u1 - u0)));
      return [
        (c0[0] + (c1[0] - c0[0]) * f) / 255,
        (c0[1] + (c1[1] - c0[1]) * f) / 255,
        (c0[2] + (c1[2] - c0[2]) * f) / 255,
      ];
    }
  }
  return [125 / 255, 207 / 255, 255 / 255];
}

export function hexToRgb01(hex: string): [number, number, number] {
  const clean = hex.replace('#', '');
  const n = parseInt(clean, 16);
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
}

export function sampleColorRgb(
  sample: FlightSample,
  mode: FlightColorMode,
  maxSpd: number,
): [number, number, number] {
  if (mode === 'speed') return speedColorRgb(sample.spd, maxSpd);
  if (mode === 'warp') return hexToRgb01(warpColor(sample.warp));
  return hexToRgb01(phaseColor(sample.phase));
}

function lerpAngleDeg(a: number, b: number, u: number, wrap360: boolean): number {
  const delta = ((((b - a) % 360) + 540) % 360) - 180;
  const val = a + delta * u;
  return wrap360 ? ((val % 360) + 360) % 360 : val;
}

export function interpolateSample(samples: FlightSample[], t: number): FlightSample | null {
  const n = samples.length;
  if (n === 0) return null;
  if (n === 1 || t <= samples[0].t) return samples[0];
  if (t >= samples[n - 1].t) return samples[n - 1];

  let lo = 0;
  let hi = n - 1;
  while (lo + 1 < hi) {
    const mid = (lo + hi) >> 1;
    if (samples[mid].t <= t) lo = mid;
    else hi = mid;
  }

  const a = samples[lo];
  const b = samples[hi];
  const dt = b.t - a.t;
  if (dt <= 1e-6) return a;
  const u = Math.max(0, Math.min(1, (t - a.t) / dt));
  const lerp = (x0: number, x1: number): number => x0 + (x1 - x0) * u;
  const near = u < 0.5 ? a : b;

  return {
    t,
    ut: lerp(a.ut, b.ut),
    phase: near.phase,
    sit: near.sit,
    lat: lerp(a.lat, b.lat),
    lon: lerp(a.lon, b.lon),
    alt: lerp(a.alt, b.alt),
    agl: lerp(a.agl, b.agl),
    terrain_y: lerp(a.terrain_y, b.terrain_y),
    x: lerp(a.x, b.x),
    y: lerp(a.y, b.y),
    z: lerp(a.z, b.z),
    dist_km: lerp(a.dist_km, b.dist_km),
    spd: lerp(a.spd, b.spd),
    hspd: lerp(a.hspd, b.hspd),
    vs: lerp(a.vs, b.vs),
    mach: lerp(a.mach, b.mach),
    hdg: lerpAngleDeg(a.hdg, b.hdg, u, true),
    pitch: lerp(a.pitch, b.pitch),
    roll: lerpAngleDeg(a.roll, b.roll, u, false),
    aoa: lerp(a.aoa, b.aoa),
    q_pa: lerp(a.q_pa, b.q_pa),
    thr: lerp(a.thr, b.thr),
    fuel: lerp(a.fuel, b.fuel),
    warp: near.warp,
    biome: near.biome,
    gear: near.gear,
    ap_km: lerp(a.ap_km, b.ap_km),
    pe_km: lerp(a.pe_km, b.pe_km),
    stage: near.stage,
  };
}

export function formatMissionTime(seconds: number, showTenths = true): string {
  const s = Math.max(0, seconds);
  const hrs = Math.floor(s / 3600);
  const mins = Math.floor((s % 3600) / 60);
  const secs = s % 60;
  const secStr = showTenths
    ? secs.toFixed(1).padStart(4, '0')
    : Math.floor(secs).toString().padStart(2, '0');
  if (hrs > 0) {
    return `T+${hrs}:${mins.toString().padStart(2, '0')}:${secStr}`;
  }
  return `T+${mins.toString().padStart(2, '0')}:${secStr}`;
}

export function formatDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const hrs = Math.floor(s / 3600);
  const mins = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  if (hrs > 0) return `${hrs}h ${mins}m`;
  if (mins > 0) return `${mins}m ${rem}s`;
  return `${rem}s`;
}

export function formatAltCompact(altM: number): string {
  if (Math.abs(altM) >= 10000) return `${(altM / 1000).toFixed(1)} km`;
  if (Math.abs(altM) >= 1000) return `${(altM / 1000).toFixed(2)} km`;
  return `${Math.round(altM).toLocaleString()} m`;
}

export function formatTimestampShort(iso: string, fallbackMtime: number): string {
  const d = iso ? new Date(iso) : new Date(fallbackMtime * 1000);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}
