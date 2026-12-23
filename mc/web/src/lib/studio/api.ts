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
  RelatedFlightsResponse,
  RouteTarget,
  TerrainCatalogResponse,
  TerrainPayload,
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
  return fetchJson<FlightDocument>(`/api/flights/${encodeURIComponent(id)}`, signal);
}

export async function fetchRelatedFlights(
  id: string,
  signal?: AbortSignal,
): Promise<RelatedFlightsResponse> {
  return fetchJson<RelatedFlightsResponse>(
    `/api/flights/${encodeURIComponent(id)}/related`,
    signal,
  );
}

let terrainCatalogCache: Promise<TerrainCatalogResponse> | null = null;
const terrainBodyCache = new Map<string, Promise<TerrainPayload>>();

export function fetchTerrainCatalog(): Promise<TerrainCatalogResponse> {
  if (terrainCatalogCache) return terrainCatalogCache;
  terrainCatalogCache = fetchJson<TerrainCatalogResponse>('/api/terrain').catch((err: unknown) => {
    terrainCatalogCache = null;
    throw err;
  });
  return terrainCatalogCache;
}

export function fetchTerrain(body: string): Promise<TerrainPayload> {
  const key = (body || 'Kerbin').trim().toLowerCase();
  const existing = terrainBodyCache.get(key);
  if (existing) return existing;
  const promise = fetchJson<TerrainPayload>(`/api/terrain/${encodeURIComponent(body)}`).catch(
    (err: unknown) => {
      terrainBodyCache.delete(key);
      throw err;
    },
  );
  terrainBodyCache.set(key, promise);
  return promise;
}

// Client-side in-memory mesh cache + schema version query param to bust stale HTTP caches
const MESH_SCHEMA_VERSION = 11;
const meshCache = new Map<string, Promise<MeshData>>();

export function clearMeshCache(): void {
  meshCache.clear();
}

export function fetchMesh(partName: string): Promise<MeshData> {
  const existing = meshCache.get(partName);
  if (existing) return existing;

  const promise = fetchJson<MeshData>(
    `/api/mesh/${encodeURIComponent(partName)}?v=${MESH_SCHEMA_VERSION}`,
  ).catch((err: unknown) => {
    meshCache.delete(partName);
    throw err;
  });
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
      } catch (err: unknown) {
        if (!isCancelled?.()) {
          const detail = err instanceof Error ? err.message : String(err);
          console.warn(`[studio] Failed to fetch mesh for "${name}": ${detail}`);
        }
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

/**
 * Parse ?draft=<id> or ?craft=<SPH|VAB>/<name> query params (with legacy hash fallback).
 */
export function parseStudioLocation(search: string, hash = ''): RouteTarget | null {
  try {
    const params = new URLSearchParams(search);
    const draftId = params.get('draft');
    if (draftId && draftId.trim()) {
      return { kind: 'draft', id: draftId.trim() };
    }
    const craftParam = params.get('craft');
    if (craftParam && craftParam.trim()) {
      const slashIdx = craftParam.indexOf('/');
      if (slashIdx > 0) {
        const ed = craftParam.slice(0, slashIdx).toUpperCase();
        const name = craftParam.slice(slashIdx + 1).trim();
        if ((ed === 'SPH' || ed === 'VAB') && name) {
          return { kind: 'craft', editor: ed, name };
        }
      }
    }
  } catch {
    // ignore malformed query strings
  }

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
    if (err instanceof URIError) return null;
    throw err;
  }
  return null;
}

export function formatStudioQuery(target: RouteTarget): string {
  if (target.kind === 'draft') {
    return `?draft=${encodeURIComponent(target.id)}`;
  }
  return `?craft=${encodeURIComponent(`${target.editor}/${target.name}`)}`;
}

export function parseFlightQuery(search: string): string | null {
  try {
    const params = new URLSearchParams(search);
    const id = params.get('flight');
    if (id && id.trim()) return id.trim();
  } catch {
    // ignore malformed query
  }
  return null;
}
