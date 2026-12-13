import type {
  AeroBodiesResponse,
  CraftDocument,
  CraftSummary,
  DraftDocument,
  DraftSummary,
  EditorKind,
  FlightDocument,
  FlightSummary,
  HealthResponse,
  MeshData,
  RouteTarget,
} from './types';

async function fetchJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, {
    signal,
    headers: { Accept: 'application/json' },
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = (await res.json()) as { error?: string };
      if (body.error) detail = body.error;
    } catch {
      // ignore non-JSON error bodies
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return fetchJson<HealthResponse>('/api/health', signal);
}

let aeroBodiesCache: Promise<AeroBodiesResponse> | null = null;

export function fetchAeroBodies(): Promise<AeroBodiesResponse> {
  if (aeroBodiesCache) return aeroBodiesCache;
  aeroBodiesCache = fetchJson<AeroBodiesResponse>('/api/aero/bodies').catch((err: unknown) => {
    aeroBodiesCache = null;
    throw err;
  });
  return aeroBodiesCache;
}

export async function fetchDrafts(signal?: AbortSignal): Promise<DraftSummary[]> {
  const res = await fetchJson<{ drafts: DraftSummary[] }>('/api/drafts', signal);
  return res.drafts;
}

export async function fetchDraft(id: string, signal?: AbortSignal): Promise<DraftDocument> {
  const raw = await fetchJson<Omit<DraftDocument, 'kind'>>(
    `/api/draft/${encodeURIComponent(id)}`,
    signal,
  );
  return { ...raw, kind: 'draft' };
}

export async function fetchCrafts(signal?: AbortSignal): Promise<CraftSummary[]> {
  const res = await fetchJson<{ crafts: CraftSummary[] }>('/api/crafts', signal);
  return res.crafts;
}

export async function fetchCraft(
  editor: EditorKind,
  name: string,
  signal?: AbortSignal,
): Promise<CraftDocument> {
  const raw = await fetchJson<Omit<CraftDocument, 'kind'>>(
    `/api/craft/${encodeURIComponent(editor)}/${encodeURIComponent(name)}`,
    signal,
  );
  return { ...raw, kind: 'craft' };
}

export async function fetchFlights(signal?: AbortSignal): Promise<FlightSummary[]> {
  const res = await fetchJson<{ flights: FlightSummary[] }>('/api/flights', signal);
  return res.flights;
}

export async function fetchFlight(id: string, signal?: AbortSignal): Promise<FlightDocument> {
  return fetchJson<FlightDocument>(`/api/flight/${encodeURIComponent(id)}`, signal);
}

// Client-side in-memory mesh cache so repeated parts or craft switches never re-fetch
const meshCache = new Map<string, Promise<MeshData>>();

export function fetchMesh(partName: string): Promise<MeshData> {
  const existing = meshCache.get(partName);
  if (existing) return existing;

  const promise = fetchJson<MeshData>(`/api/mesh/${encodeURIComponent(partName)}`).catch(
    (err: unknown) => {
      meshCache.delete(partName);
      throw err;
    },
  );
  meshCache.set(partName, promise);
  return promise;
}

export async function fetchMeshesBatch(
  partNames: string[],
  onProgress?: (loaded: number, total: number) => void,
  concurrency = 6,
  isCancelled?: () => boolean,
): Promise<Map<string, MeshData>> {
  const unique = Array.from(new Set(partNames));
  const results = new Map<string, MeshData>();
  const total = unique.length;
  let loaded = 0;
  let cursor = 0;

  async function worker(): Promise<void> {
    while (cursor < unique.length) {
      if (isCancelled?.()) break;
      const idx = cursor++;
      const name = unique[idx];
      try {
        const mesh = await fetchMesh(name);
        if (isCancelled?.()) break;
        results.set(name, mesh);
      } catch {
        // Keep moving if a single part mesh request fails
      } finally {
        loaded++;
        if (!isCancelled?.()) {
          onProgress?.(loaded, total);
        }
      }
    }
  }

  const workers = Array.from({ length: Math.min(concurrency, Math.max(1, total)) }, () =>
    worker(),
  );
  await Promise.all(workers);
  return results;
}

export function parseRouteHash(hash: string): RouteTarget | null {
  const cleaned = hash.replace(/^#\/?/, '').trim();
  if (!cleaned) return null;
  const parts = cleaned.split('/');
  try {
    if (parts[0] === 'draft' && parts[1]) {
      return { kind: 'draft', id: decodeURIComponent(parts[1]) };
    }
    if (parts[0] === 'craft' && parts[1] && parts[2]) {
      const ed = parts[1].toUpperCase();
      if (ed === 'SPH' || ed === 'VAB') {
        return {
          kind: 'craft',
          editor: ed,
          name: decodeURIComponent(parts.slice(2).join('/')),
        };
      }
    }
  } catch (err: unknown) {
    if (err instanceof URIError) {
      return null;
    }
    throw err;
  }
  return null;
}

export function formatRouteHash(target: RouteTarget): string {
  if (target.kind === 'draft') {
    return `#/draft/${encodeURIComponent(target.id)}`;
  }
  return `#/craft/${target.editor}/${encodeURIComponent(target.name)}`;
}

export interface FlightLocationIntent {
  id: string | null;
}

export function parseFlightLocation(search: string, hash: string): FlightLocationIntent | null {
  try {
    const params = new URLSearchParams(search);
    const flightParam = params.get('flight');
    if (flightParam && flightParam.trim()) {
      return { id: flightParam.trim() };
    }
    const viewParam = params.get('view');
    if (viewParam && viewParam.trim().toLowerCase() === 'flights') {
      return { id: null };
    }
  } catch {
    // ignore malformed query string
  }

  const cleaned = hash.replace(/^#\/?/, '').trim();
  if (!cleaned) return null;
  const parts = cleaned.split('/');
  if (parts[0] === 'flights') {
    return { id: null };
  }
  if (parts[0] === 'flight' && parts[1]) {
    try {
      return { id: decodeURIComponent(parts.slice(1).join('/')) };
    } catch {
      return { id: null };
    }
  }
  return null;
}
