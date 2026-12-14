import type { FlightColorMode, FlightEvent, FlightLabelMode, FlightSample } from './types';

const NOISY_EVENT_PREFIXES = [
  'step:',
  'biome:',
  'burn start',
  'burn complete',
  'rendezvous start',
  'docking start',
  'chutes armed',
  'warp ',
];

/**
 * Return true if an event is a high-signal flight milestone (Liftoff, Fairing/LES Drop,
 * MECO, Circularization/Orbit, Rendezvous Complete, Hard Dock, Undocked, Deorbit Complete,
 * Chutes Deployed, Touchdown, SOI transitions, Staging, Takeoff/Landing).
 */
export function isMilestoneEvent(ev: FlightEvent): boolean {
  const cat = (ev.category || '').toLowerCase().trim();
  if (cat === 'biome' || cat === 'step') return false;
  const low = (ev.label || '').toLowerCase().trim();
  if (!low) return false;
  for (const prefix of NOISY_EVENT_PREFIXES) {
    if (low.startsWith(prefix)) return false;
  }
  return true;
}

/**
 * Filter flight events according to `labelMode` ('off' | 'milestones' | 'all') and
 * optionally deduplicate repeated identical labels within 120s in 'milestones' mode.
 */
export function filterEventsForLabels(
  events: FlightEvent[],
  labelMode: FlightLabelMode,
  showBiomeEvents = false,
): FlightEvent[] {
  if (labelMode === 'off' || events.length === 0) return [];
  if (labelMode === 'all') {
    return showBiomeEvents ? events : events.filter((ev) => ev.category !== 'biome');
  }
  const out: FlightEvent[] = [];
  const lastSeenByLabel = new Map<string, number>();
  for (const ev of events) {
    if (!isMilestoneEvent(ev)) continue;
    const key = ev.label.toLowerCase().trim();
    const prevT = lastSeenByLabel.get(key);
    if (prevT !== undefined && Math.abs(ev.t - prevT) < 120) continue;
    lastSeenByLabel.set(key, ev.t);
    out.push(ev);
  }
  return out;
}

const PHASE_PALETTE: Record<string, string> = {
  takeoff: '#86efac',
  launch: '#86efac',
  ascent: '#d4d4d8',
  climb: '#e4e4e7',
  gravity_turn: '#d4d4d8',
  cruise: '#fafafa',
  transit: '#e4e4e7',
  coast: '#a1a1aa',
  circularize: '#c4b5fd',
  orbit: '#c4b5fd',
  approach: '#fde68a',
  align: '#fde68a',
  final: '#fdba74',
  landing: '#fca5a5',
  autoland: '#fca5a5',
  rollout: '#fca5a5',
  reentry: '#fca5a5',
  science: '#99f6e4',
};

const FALLBACK_PHASE_COLORS = [
  '#fafafa',
  '#d4d4d8',
  '#86efac',
  '#fde68a',
  '#c4b5fd',
  '#fca5a5',
  '#99f6e4',
  '#fdba74',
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
  if (warp <= 1) return '#d4d4d8';
  if (warp === 2) return '#fde68a';
  if (warp === 3) return '#fdba74';
  return '#fca5a5';
}

const SPEED_STOPS: Array<[number, [number, number, number]]> = [
  [0.0, [113, 113, 122]],
  [0.25, [161, 161, 170]],
  [0.5, [228, 228, 231]],
  [0.75, [253, 230, 138]],
  [1.0, [252, 165, 165]],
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
  return [228 / 255, 228 / 255, 231 / 255];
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

function lerpOpt(a: number | null | undefined, b: number | null | undefined, u: number): number | null {
  if (a == null && b == null) return null;
  if (a == null) return b ?? null;
  if (b == null) return a;
  return a + (b - a) * u;
}

function interpolatePair(a: FlightSample, b: FlightSample, t: number, ut: number, u: number): FlightSample {
  const lerp = (x0: number, x1: number): number => x0 + (x1 - x0) * u;
  const near = u < 0.5 ? a : b;
  return {
    t,
    ut,
    phase: near.phase,
    body: near.body,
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
    ospd: lerp(a.ospd ?? a.spd, b.ospd ?? b.spd),
    hspd: lerp(a.hspd, b.hspd),
    vs: lerp(a.vs, b.vs),
    mach: lerp(a.mach, b.mach),
    ias: lerpOpt(a.ias, b.ias, u),
    hdg: lerpAngleDeg(a.hdg, b.hdg, u, true),
    pitch: lerp(a.pitch, b.pitch),
    roll: lerpAngleDeg(a.roll, b.roll, u, false),
    aoa: lerp(a.aoa, b.aoa),
    q_pa: lerp(a.q_pa, b.q_pa),
    g: lerpOpt(a.g, b.g, u),
    skin_k: lerpOpt(a.skin_k, b.skin_k, u),
    thr: lerp(a.thr, b.thr),
    thrust_kn: lerpOpt(a.thrust_kn, b.thrust_kn, u),
    dv: lerpOpt(a.dv, b.dv, u),
    fuel: lerp(a.fuel, b.fuel),
    fuel_pct: lerpOpt(a.fuel_pct, b.fuel_pct, u),
    ec_pct: lerpOpt(a.ec_pct, b.ec_pct, u),
    warp: near.warp,
    biome: near.biome,
    gear: near.gear,
    ap_km: lerp(a.ap_km, b.ap_km),
    pe_km: lerp(a.pe_km, b.pe_km),
    stage: near.stage,
    sma: lerpOpt(a.sma, b.sma, u),
    ecc: lerpOpt(a.ecc, b.ecc, u),
    inc: lerpOpt(a.inc, b.inc, u),
    lan: lerpOpt(a.lan, b.lan, u),
    argp: lerpOpt(a.argp, b.argp, u),
    ma: lerpOpt(a.ma, b.ma, u),
    ta: lerpOpt(a.ta, b.ta, u),
    tgt: near.tgt ?? null,
  };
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
  return interpolatePair(a, b, t, a.ut + (b.ut - a.ut) * u, u);
}

export function interpolateSampleByUT(samples: FlightSample[], ut: number): FlightSample | null {
  const n = samples.length;
  if (n === 0) return null;
  if (ut < samples[0].ut - 5 || ut > samples[n - 1].ut + 5) return null;
  if (n === 1 || ut <= samples[0].ut) return samples[0];
  if (ut >= samples[n - 1].ut) return samples[n - 1];

  let lo = 0;
  let hi = n - 1;
  while (lo + 1 < hi) {
    const mid = (lo + hi) >> 1;
    if (samples[mid].ut <= ut) lo = mid;
    else hi = mid;
  }

  const a = samples[lo];
  const b = samples[hi];
  const du = b.ut - a.ut;
  if (du <= 1e-6) return a;
  const u = Math.max(0, Math.min(1, (ut - a.ut) / du));
  return interpolatePair(a, b, a.t + (b.t - a.t) * u, ut, u);
}

export function formatMissionTime(seconds: number, showTenths = true): string {
  const s = Math.max(0, seconds);
  const days = Math.floor(s / 21600); // KSP 6-hour day
  const remDay = s % 21600;
  const hrs = Math.floor(remDay / 3600);
  const mins = Math.floor((remDay % 3600) / 60);
  const secs = remDay % 60;
  const secStr = showTenths
    ? secs.toFixed(1).padStart(4, '0')
    : Math.floor(secs).toString().padStart(2, '0');
  if (days > 0) {
    return `T+${days}d ${hrs.toString().padStart(2, '0')}:${mins.toString().padStart(2, '0')}:${secStr}`;
  }
  if (hrs > 0) {
    return `T+${hrs}:${mins.toString().padStart(2, '0')}:${secStr}`;
  }
  return `T+${mins.toString().padStart(2, '0')}:${secStr}`;
}

export function formatUTCompact(ut: number): string {
  if (!Number.isFinite(ut) || ut <= 0) return '—';
  return Math.round(ut).toLocaleString();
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
