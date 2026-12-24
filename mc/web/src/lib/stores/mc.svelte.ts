import type {
  ActionResponse,
  Effective3DViewMode,
  Live3DViewMode,
  LogEntry,
  MissionReportResponse,
  MissionScriptInfo,
  PhotoArchiveResponse,
  PhotoItem,
  PhotoListResponse,
  PhotoQueryScope,
  PhotoRequest,
  PhotoResponse,
  RunInfo,
  RunsWsEvent,
  StartRunRequest,
  TelemetryMessage,
  TrajectoryPoint,
} from "$lib/types/mc";

export type ToastVariant = "default" | "go" | "warn" | "danger";

export interface ToastItem {
  id: number;
  message: string;
  variant: ToastVariant;
}

export interface ApiResult {
  ok: boolean;
  status: number;
  detail: string;
  run?: RunInfo | null;
}

export interface TelemetryFramePacket {
  msg: TelemetryMessage;
  trail: readonly TrajectoryPoint[];
  trailVersion: number;
  trailResetSeq: number;
  recvNowMs: number;
}

export type TelemetryFrameListener = (packet: TelemetryFramePacket) => void;

const MAX_LOGS_PER_RUN = 5000;
const MAX_TRAIL_POINTS = 600;
const INITIAL_BACKOFF_MS = 800;
const MAX_BACKOFF_MS = 10_000;
const DISPLAY_TELEMETRY_INTERVAL_MS = 100;
// eslint-disable-next-line no-control-regex
const ANSI_ESCAPE_RE = /\x1b\[[0-9;?]*[ -/]*[@-~]/g;

function sanitizeRun(run: RunInfo): RunInfo {
  if (typeof run.handover_prompt !== "string") return run;
  const clean = run.handover_prompt.replace(ANSI_ESCAPE_RE, "").trim();
  if (clean === run.handover_prompt) return run;
  return { ...run, handover_prompt: clean || null };
}

function emptyTelemetry(): TelemetryMessage {
  return {
    type: "telemetry",
    ts: 0,
    ut: 0,
    connected: false,
    scene: "offline",
    warp_factor: 1,
    rails_warp: 0,
    physics_warp: false,
    physics_warp_factor: 0,
    career: {
      source: "unavailable",
      funds: 0,
      science: 0,
      reputation: 0,
      active_contracts: [],
      vessels_count: 0,
      crew_available: 0,
      crew_assigned: 0,
    },
    vessel: null,
    guidance: null,
    trail: [],
    trail_delta: [],
    trail_seq: 0,
    trail_reset: false,
    trail_unchanged: false,
    error: null,
  };
}

function wsUrl(path: string): string {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}${path}`;
}

async function parseJsonSafe(res: Response): Promise<unknown> {
  const text = await res.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return { detail: text };
  }
}

function extractDetail(payload: unknown, fallback: string): string {
  if (payload && typeof payload === "object") {
    const obj = payload as Record<string, unknown>;
    if (typeof obj.detail === "string" && obj.detail.trim()) return obj.detail;
    if (typeof obj.error === "string" && obj.error.trim()) return obj.error;
    if (typeof obj.message === "string" && obj.message.trim()) return obj.message;
  }
  return fallback;
}

class MissionControlStore {
  // Use $state.raw so 20 Hz telemetry payloads are NEVER deeply wrapped in Svelte Proxies.
  telemetry = $state.raw<TelemetryMessage>(emptyTelemetry());
  displayTelemetry = $state.raw<TelemetryMessage>(emptyTelemetry());
  trailLength = $state<number>(0);

  missions = $state<MissionScriptInfo[]>([]);
  missionsLoading = $state<boolean>(false);

  activeMissions = $derived(this.missions.filter((m) => !m.archived));
  archivedMissions = $derived(this.missions.filter((m) => m.archived));

  runs = $state<RunInfo[]>([]);
  logsByRun = $state<Record<string, LogEntry[]>>({});
  activeRunId = $state<string | null>(null);

  wsTelemetryConnected = $state<boolean>(false);
  wsRunsConnected = $state<boolean>(false);

  // V6 Broadcast Mode & shared Live 3D view state (preserves WebGL context in-place on '/')
  broadcastMode = $state<boolean>(false);
  live3dViewMode = $state<Live3DViewMode>("auto");
  effective3dViewMode = $state<Effective3DViewMode>("ground");
  liveGLoad = $state<number>(0);
  liveCadenceHz = $state<number>(0);
  liveFps = $state<number>(0);

  // V6 Photo Ops state
  photos = $state.raw<PhotoItem[]>([]);
  photosScope = $state<PhotoQueryScope>("all");
  photosActiveRunId = $state<string | null>(null);
  photosActiveMission = $state<string | null>(null);
  photosStagedCount = $state<number>(0);
  photosArchivedCount = $state<number>(0);
  photosTotalStagedCount = $state<number>(0);
  photosLoading = $state<boolean>(false);
  photoCapturing = $state<boolean>(false);
  photoArchiving = $state<boolean>(false);
  photoFlashSeq = $state<number>(0);
  lightboxPhotoId = $state<string | null>(null);

  toasts = $state<ToastItem[]>([]);

  openRuns = $derived(this.runs.filter((r) => !r.closed));

  activeRun = $derived.by<RunInfo | null>(() => {
    const open = this.openRuns;
    if (open.length === 0) return null;
    if (this.activeRunId) {
      const found = open.find((r) => r.run_id === this.activeRunId);
      if (found) return found;
    }
    return open[0] ?? null;
  });

  runningMissions = $derived(this.openRuns.filter((r) => r.status === "RUNNING"));

  hasRunningMission = $derived(this.runningMissions.length > 0);

  handoverRuns = $derived(this.openRuns.filter((r) => r.status === "HANDOVER"));

  toast = $derived<ToastItem | null>(this.toasts.length > 0 ? this.toasts[this.toasts.length - 1] : null);

  private refCount = 0;
  private destroyed = true;

  private telSocket: WebSocket | null = null;
  private telReconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private telBackoffMs = INITIAL_BACKOFF_MS;
  private lastDisplayTelemetryMs = 0;

  // Imperative non-proxied 20 Hz telemetry ring & listeners for Three.js viewport
  private latestFrame: TelemetryMessage = emptyTelemetry();
  private trailBuffer: TrajectoryPoint[] = [];
  private trailVersion = 0;
  private trailResetSeq = 0;
  private frameListeners = new Set<TelemetryFrameListener>();

  private runsSocket: WebSocket | null = null;
  private runsReconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private runsBackoffMs = INITIAL_BACKOFF_MS;

  private toastSeq = 0;
  private toastTimers = new Map<number, ReturnType<typeof setTimeout>>();

  connect(): void {
    if (typeof window === "undefined") return;
    this.refCount += 1;
    if (!this.destroyed) return;
    this.destroyed = false;

    void this.refreshMissions();
    void this.refreshPhotos();
    this.openTelemetryWs();
    this.openRunsWs();
  }

  disconnect(): void {
    this.refCount = Math.max(0, this.refCount - 1);
    if (this.refCount > 0) return;

    this.destroyed = true;

    if (this.telReconnectTimer) {
      clearTimeout(this.telReconnectTimer);
      this.telReconnectTimer = null;
    }
    if (this.runsReconnectTimer) {
      clearTimeout(this.runsReconnectTimer);
      this.runsReconnectTimer = null;
    }

    if (this.telSocket) {
      this.telSocket.close();
      this.telSocket = null;
    }
    if (this.runsSocket) {
      this.runsSocket.close();
      this.runsSocket = null;
    }

    this.wsTelemetryConnected = false;
    this.wsRunsConnected = false;
    this.lastDisplayTelemetryMs = 0;
  }

  /** Subscribe directly to 20 Hz raw telemetry frames without Svelte reactivity overhead. */
  onTelemetryFrame(listener: TelemetryFrameListener): () => void {
    this.frameListeners.add(listener);
    return () => {
      this.frameListeners.delete(listener);
    };
  }

  getLatestFramePacket(): TelemetryFramePacket {
    const nowMs = typeof performance !== "undefined" ? performance.now() : Date.now();
    return {
      msg: this.latestFrame,
      trail: this.trailBuffer,
      trailVersion: this.trailVersion,
      trailResetSeq: this.trailResetSeq,
      recvNowMs: nowMs,
    };
  }

  setBroadcastMode(enabled: boolean): void {
    this.broadcastMode = enabled;
  }

  toggleBroadcastMode(): void {
    this.broadcastMode = !this.broadcastMode;
  }

  setLive3dViewMode(mode: Live3DViewMode): void {
    this.live3dViewMode = mode;
  }

  selectRun(runId: string | null): void {
    this.activeRunId = runId;
  }

  pushToast(message: string, variant: ToastVariant = "default", durationMs = 4200): number {
    const id = ++this.toastSeq;
    this.toasts = [...this.toasts.slice(-3), { id, message, variant }];
    const timer = setTimeout(() => {
      this.dismissToast(id);
    }, durationMs);
    this.toastTimers.set(id, timer);
    return id;
  }

  dismissToast(id: number): void {
    const timer = this.toastTimers.get(id);
    if (timer) {
      clearTimeout(timer);
      this.toastTimers.delete(id);
    }
    this.toasts = this.toasts.filter((t) => t.id !== id);
  }

  async refreshMissions(): Promise<MissionScriptInfo[]> {
    this.missionsLoading = true;
    try {
      const res = await fetch("/api/missions", { cache: "no-store" });
      if (!res.ok) {
        return this.missions;
      }
      const data = await parseJsonSafe(res);
      const list = Array.isArray(data)
        ? (data as MissionScriptInfo[])
        : data && typeof data === "object" && Array.isArray((data as { missions?: unknown }).missions)
          ? ((data as { missions: MissionScriptInfo[] }).missions)
          : [];
      this.missions = list;
      return list;
    } catch {
      return this.missions;
    } finally {
      this.missionsLoading = false;
    }
  }

  async refreshPhotos(scope: PhotoQueryScope = this.photosScope, runId?: string | null): Promise<PhotoItem[]> {
    this.photosScope = scope;
    this.photosLoading = true;
    try {
      const params = new URLSearchParams({ scope });
      if (runId) params.set("run_id", runId);
      const res = await fetch(`/api/photos?${params.toString()}`, { cache: "no-store" });
      if (!res.ok) return this.photos;
      const payload = (await parseJsonSafe(res)) as Partial<PhotoListResponse> | null;
      if (payload && Array.isArray(payload.photos)) {
        this.photos = payload.photos;
        this.photosActiveRunId = payload.active_run_id ?? null;
        this.photosActiveMission = payload.active_mission ?? null;
        this.photosStagedCount = Number(payload.staged_count ?? 0);
        this.photosArchivedCount = Number(payload.archived_count ?? 0);
        this.photosTotalStagedCount = Number(payload.total_staged_count ?? 0);
      }
      return this.photos;
    } catch {
      return this.photos;
    } finally {
      this.photosLoading = false;
    }
  }

  async takePhoto(req: PhotoRequest = {}): Promise<{ ok: boolean; detail: string; photo?: PhotoResponse }> {
    if (this.photoCapturing) {
      return { ok: false, detail: "Photo capture already in progress." };
    }
    this.photoCapturing = true;
    try {
      const body: PhotoRequest = {
        label: req.label?.trim() || undefined,
        hide_ui: req.hide_ui ?? true,
        scale: req.scale ?? 1,
      };
      const res = await fetch("/api/photo", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const payload = await parseJsonSafe(res);
      if (!res.ok) {
        const detail = extractDetail(payload, `Photo capture unavailable (HTTP ${res.status}).`);
        this.pushToast(detail, res.status === 409 ? "warn" : "danger", 3600);
        return { ok: false, detail };
      }
      const photo = payload as PhotoResponse;
      this.photoFlashSeq += 1;
      const note =
        photo.status === "staged_png"
          ? `Photo staged: ${photo.filename} (WebP deferred)`
          : photo.detail || `Captured ${photo.filename}`;
      this.pushToast(note, "go", 3200);
      void this.refreshPhotos(this.photosScope);
      return { ok: true, detail: note, photo };
    } catch (err) {
      const detail = err instanceof Error ? err.message : "Network error capturing photo.";
      this.pushToast(detail, "danger");
      return { ok: false, detail };
    } finally {
      this.photoCapturing = false;
    }
  }

  async archivePhotos(
    scope: PhotoQueryScope = "all",
    runId?: string | null,
  ): Promise<{ ok: boolean; converted: number; detail: string }> {
    if (this.photoArchiving) {
      return { ok: false, converted: 0, detail: "Photo archive already running." };
    }
    this.photoArchiving = true;
    try {
      const res = await fetch("/api/photos/archive", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scope, run_id: runId ?? null }),
      });
      const payload = await parseJsonSafe(res);
      if (!res.ok) {
        const detail = extractDetail(payload, `Photo archive failed (HTTP ${res.status}).`);
        this.pushToast(detail, "danger");
        return { ok: false, converted: 0, detail };
      }
      const data = payload as Partial<PhotoArchiveResponse> | null;
      const converted = Number(data?.converted ?? 0);
      const detail = data?.detail || `Archived ${converted} photo(s) to lossless WebP.`;
      this.pushToast(detail, converted > 0 ? "go" : "default", 3400);
      void this.refreshPhotos(this.photosScope);
      return { ok: true, converted, detail };
    } catch (err) {
      const detail = err instanceof Error ? err.message : "Network error archiving photos.";
      this.pushToast(detail, "danger");
      return { ok: false, converted: 0, detail };
    } finally {
      this.photoArchiving = false;
    }
  }

  openPhotoLightbox(photoId: string | null): void {
    this.lightboxPhotoId = photoId;
  }

  async fetchMissionReport(
    reportPath: string,
  ): Promise<{ ok: boolean; path: string; content: string; detail: string }> {
    try {
      const qs = `?path=${encodeURIComponent(reportPath)}`;
      const res = await fetch(`/api/missions/report${qs}`, { cache: "no-store" });
      const payload = await parseJsonSafe(res);
      if (!res.ok) {
        const detail = extractDetail(payload, `Failed to load report (HTTP ${res.status}).`);
        return { ok: false, path: reportPath, content: "", detail };
      }
      const data = payload as Partial<MissionReportResponse> | null;
      return {
        ok: true,
        path: typeof data?.path === "string" ? data.path : reportPath,
        content: typeof data?.content === "string" ? data.content : "",
        detail: "",
      };
    } catch (err) {
      const detail = err instanceof Error ? err.message : "Network error loading report.";
      return { ok: false, path: reportPath, content: "", detail };
    }
  }

  async startRun(req: StartRunRequest): Promise<ApiResult> {
    try {
      const res = await fetch("/api/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
      });
      const payload = await parseJsonSafe(res);

      if (!res.ok) {
        const detail = extractDetail(
          payload,
          res.status === 409
            ? "Another mission script is currently running on the active vessel."
            : `Failed to launch mission (HTTP ${res.status}).`,
        );
        return { ok: false, status: res.status, detail };
      }

      const run = this.extractRunFromPayload(payload);
      if (run) {
        this.upsertRun(run);
        this.activeRunId = run.run_id;
      }

      const detail = extractDetail(payload, `Started ${run?.mission_name || req.script}`);
      this.pushToast(detail, "go");
      return { ok: true, status: res.status, detail, run };
    } catch (err) {
      const detail = err instanceof Error ? err.message : "Network error starting mission.";
      this.pushToast(detail, "danger");
      return { ok: false, status: 0, detail };
    }
  }

  async continueRun(id: string): Promise<ApiResult> {
    return this.postRunAction(id, "continue", undefined, "Resumed mission from handover.", "go");
  }

  async takeControl(id: string): Promise<ApiResult> {
    return this.postRunAction(
      id,
      "take-control",
      undefined,
      "Autopilot disarmed — manual control active.",
      "warn",
    );
  }

  async giveBack(id: string, fromStep?: string | null): Promise<ApiResult> {
    const body = fromStep ? { from_step: fromStep } : { from_step: null };
    return this.postRunAction(
      id,
      "give-back",
      body,
      fromStep ? `Handed control back at --from ${fromStep}.` : "Handed control back to FSW.",
      "go",
    );
  }

  async abortRun(id: string): Promise<ApiResult> {
    return this.postRunAction(id, "abort", undefined, "Mission aborted and vessel disarmed.", "danger");
  }

  async closeRun(id: string, force = false): Promise<ApiResult> {
    try {
      const qs = force ? "?force=true" : "";
      const res = await fetch(`/api/runs/${encodeURIComponent(id)}${qs}`, {
        method: "DELETE",
      });
      const payload = await parseJsonSafe(res);
      if (!res.ok) {
        const detail = extractDetail(payload, `Failed to close run (HTTP ${res.status}).`);
        this.pushToast(detail, "danger");
        return { ok: false, status: res.status, detail };
      }

      const run = this.extractRunFromPayload(payload);
      if (run) {
        this.upsertRun(run);
      } else {
        this.runs = this.runs.map((r) => (r.run_id === id ? { ...r, closed: true } : r));
      }
      this.ensureValidActiveRun();
      const detail = extractDetail(payload, "Run tab closed.");
      return { ok: true, status: res.status, detail, run };
    } catch (err) {
      const detail = err instanceof Error ? err.message : "Network error closing run.";
      this.pushToast(detail, "danger");
      return { ok: false, status: 0, detail };
    }
  }

  async disarmVessel(): Promise<ApiResult> {
    try {
      const res = await fetch("/api/vessel/disarm", {
        method: "POST",
      });
      const payload = await parseJsonSafe(res);
      if (!res.ok) {
        const detail = extractDetail(payload, `Failed to disarm vessel (HTTP ${res.status}).`);
        this.pushToast(detail, "danger");
        return { ok: false, status: res.status, detail };
      }
      const detail = extractDetail(payload, "Vessel autopilots disarmed, warp stopped, throttle cut.");
      this.pushToast(detail, "warn");
      return { ok: true, status: res.status, detail };
    } catch (err) {
      const detail = err instanceof Error ? err.message : "Network error disarming vessel.";
      this.pushToast(detail, "danger");
      return { ok: false, status: 0, detail };
    }
  }

  async syncRuns(): Promise<void> {
    try {
      const res = await fetch("/api/runs", { cache: "no-store" });
      if (!res.ok) return;
      const data = await parseJsonSafe(res);
      if (Array.isArray(data)) {
        this.runs = (data as RunInfo[]).map((r) => sanitizeRun(r));
        this.ensureValidActiveRun();
      }
    } catch {
      // Ignore transient refresh failure
    }
  }

  private async postRunAction(
    id: string,
    action: string,
    body: unknown,
    fallbackToast: string,
    toastVariant: ToastVariant,
  ): Promise<ApiResult> {
    try {
      const res = await fetch(`/api/runs/${encodeURIComponent(id)}/${action}`, {
        method: "POST",
        headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });
      const payload = await parseJsonSafe(res);
      if (!res.ok) {
        if (res.status === 409 && action === "continue") {
          void this.syncRuns();
        }
        const detail = extractDetail(payload, `Action ${action} failed (HTTP ${res.status}).`);
        this.pushToast(detail, "danger");
        return { ok: false, status: res.status, detail };
      }
      const run = this.extractRunFromPayload(payload);
      if (run) {
        this.upsertRun(run);
      }
      const detail = extractDetail(payload, fallbackToast);
      this.pushToast(detail, toastVariant);
      return { ok: true, status: res.status, detail, run };
    } catch (err) {
      const detail = err instanceof Error ? err.message : `Network error on ${action}.`;
      this.pushToast(detail, "danger");
      return { ok: false, status: 0, detail };
    }
  }

  private extractRunFromPayload(payload: unknown): RunInfo | null {
    if (!payload || typeof payload !== "object") return null;
    const obj = payload as Partial<ActionResponse> & Partial<RunInfo>;
    if (obj.run && typeof obj.run === "object" && typeof obj.run.run_id === "string") {
      return obj.run as RunInfo;
    }
    if (typeof obj.run_id === "string") {
      return obj as RunInfo;
    }
    return null;
  }

  private mergeTrailIncremental(msg: TelemetryMessage): void {
    if (msg.trail_reset) {
      const incoming = Array.isArray(msg.trail) ? msg.trail : [];
      this.trailBuffer =
        incoming.length > MAX_TRAIL_POINTS
          ? incoming.slice(incoming.length - MAX_TRAIL_POINTS)
          : incoming.slice();
      this.trailVersion += 1;
      this.trailResetSeq += 1;
    } else if (Array.isArray(msg.trail_delta) && msg.trail_delta.length > 0) {
      for (let i = 0; i < msg.trail_delta.length; i++) {
        this.trailBuffer.push(msg.trail_delta[i]);
      }
      if (this.trailBuffer.length > MAX_TRAIL_POINTS) {
        const overflow = this.trailBuffer.length - MAX_TRAIL_POINTS;
        this.trailBuffer.splice(0, overflow);
        this.trailResetSeq += 1;
      }
      this.trailVersion += 1;
    } else if (!msg.trail_unchanged && Array.isArray(msg.trail) && msg.trail.length > 0) {
      this.trailBuffer =
        msg.trail.length > MAX_TRAIL_POINTS
          ? msg.trail.slice(msg.trail.length - MAX_TRAIL_POINTS)
          : msg.trail.slice();
      this.trailVersion += 1;
      this.trailResetSeq += 1;
    }
    msg.trail = this.trailBuffer;
  }

  private openTelemetryWs(): void {
    if (this.destroyed) return;
    try {
      const ws = new WebSocket(wsUrl("/ws/telemetry"));
      this.telSocket = ws;

      ws.onopen = () => {
        this.wsTelemetryConnected = true;
        this.telBackoffMs = INITIAL_BACKOFF_MS;
        this.lastDisplayTelemetryMs = 0;
      };

      ws.onmessage = (ev: MessageEvent) => {
        try {
          const msg = JSON.parse(String(ev.data)) as TelemetryMessage;
          if (!msg || msg.type !== "telemetry") return;

          const prev = this.latestFrame;
          const recvNowMs = typeof performance !== "undefined" ? performance.now() : Date.now();

          // 1. Merge V6 incremental trail deltas without wiping or proxying the 600-pt buffer
          this.mergeTrailIncremental(msg);
          this.latestFrame = msg;

          // 2. Push raw 20 Hz frame directly to imperative Three.js render loop(s)
          if (this.frameListeners.size > 0) {
            const packet: TelemetryFramePacket = {
              msg,
              trail: this.trailBuffer,
              trailVersion: this.trailVersion,
              trailResetSeq: this.trailResetSeq,
              recvNowMs,
            };
            for (const listener of this.frameListeners) {
              listener(packet);
            }
          }

          // Refresh photo gallery if KSP just exited flight scene (deferred scratch WebP archive)
          if (prev.scene === "flight" && msg.scene !== "flight") {
            setTimeout(() => {
              if (!this.destroyed) void this.refreshPhotos(this.photosScope);
            }, 1200);
          }

          // 3. Throttle Svelte reactive HUD updates (~10 Hz) using $state.raw (zero deep Proxy)
          const prevVesselKey = prev.vessel ? `${prev.vessel.body}::${prev.vessel.name}` : null;
          const nextVesselKey = msg.vessel ? `${msg.vessel.body}::${msg.vessel.name}` : null;
          const immediate =
            this.lastDisplayTelemetryMs === 0 ||
            prev.connected !== msg.connected ||
            prev.scene !== msg.scene ||
            prevVesselKey !== nextVesselKey ||
            prev.warp_factor !== msg.warp_factor ||
            prev.physics_warp !== msg.physics_warp ||
            (prev.guidance?.phase ?? null) !== (msg.guidance?.phase ?? null) ||
            (prev.guidance?.warp_ok ?? null) !== (msg.guidance?.warp_ok ?? null) ||
            (prev.guidance?.warp_reason ?? null) !== (msg.guidance?.warp_reason ?? null) ||
            (prev.guidance?.max_warp ?? null) !== (msg.guidance?.max_warp ?? null);

          if (immediate || recvNowMs - this.lastDisplayTelemetryMs >= DISPLAY_TELEMETRY_INTERVAL_MS) {
            this.displayTelemetry = msg;
            this.telemetry = msg;
            if (this.trailLength !== this.trailBuffer.length) {
              this.trailLength = this.trailBuffer.length;
            }
            this.lastDisplayTelemetryMs = recvNowMs;
          }
        } catch {
          // Ignore malformed frame
        }
      };

      ws.onerror = () => {
        ws.close();
      };

      ws.onclose = () => {
        if (this.telSocket === ws) {
          this.telSocket = null;
        }
        this.wsTelemetryConnected = false;
        if (!this.destroyed) {
          const delay = this.telBackoffMs;
          this.telBackoffMs = Math.min(MAX_BACKOFF_MS, Math.round(this.telBackoffMs * 1.8));
          this.telReconnectTimer = setTimeout(() => this.openTelemetryWs(), delay);
        }
      };
    } catch {
      if (!this.destroyed) {
        const delay = this.telBackoffMs;
        this.telBackoffMs = Math.min(MAX_BACKOFF_MS, Math.round(this.telBackoffMs * 1.8));
        this.telReconnectTimer = setTimeout(() => this.openTelemetryWs(), delay);
      }
    }
  }

  private openRunsWs(): void {
    if (this.destroyed) return;
    try {
      const ws = new WebSocket(wsUrl("/ws/runs"));
      this.runsSocket = ws;

      ws.onopen = () => {
        this.wsRunsConnected = true;
        this.runsBackoffMs = INITIAL_BACKOFF_MS;
        void this.refreshMissions();
      };

      ws.onmessage = (ev: MessageEvent) => {
        try {
          const event = JSON.parse(String(ev.data)) as RunsWsEvent;
          this.handleRunsEvent(event);
        } catch {
          // Ignore malformed frame
        }
      };

      ws.onerror = () => {
        ws.close();
      };

      ws.onclose = () => {
        if (this.runsSocket === ws) {
          this.runsSocket = null;
        }
        this.wsRunsConnected = false;
        if (!this.destroyed) {
          const delay = this.runsBackoffMs;
          this.runsBackoffMs = Math.min(MAX_BACKOFF_MS, Math.round(this.runsBackoffMs * 1.8));
          this.runsReconnectTimer = setTimeout(() => this.openRunsWs(), delay);
        }
      };
    } catch {
      if (!this.destroyed) {
        const delay = this.runsBackoffMs;
        this.runsBackoffMs = Math.min(MAX_BACKOFF_MS, Math.round(this.runsBackoffMs * 1.8));
        this.runsReconnectTimer = setTimeout(() => this.openRunsWs(), delay);
      }
    }
  }

  private handleRunsEvent(event: RunsWsEvent): void {
    if (!event || typeof event !== "object") return;

    switch (event.type) {
      case "runs_snapshot": {
        this.runs = (event.runs ?? []).map((r) => sanitizeRun(r));
        this.ensureValidActiveRun();
        break;
      }
      case "run_updated": {
        if (event.run) {
          const prevStatus = this.runs.find((r) => r.run_id === event.run.run_id)?.status;
          this.upsertRun(event.run);
          this.ensureValidActiveRun();
          if (
            prevStatus !== event.run.status &&
            (event.run.status === "DONE" ||
              event.run.status === "ABORTED" ||
              event.run.status === "ERROR")
          ) {
            // Mission exit triggers deferred WebP archiving on backend; refresh photo_ops after brief settle
            setTimeout(() => {
              if (!this.destroyed) void this.refreshPhotos(this.photosScope);
            }, 1400);
          }
        }
        break;
      }
      case "run_removed": {
        this.runs = this.runs.filter((r) => r.run_id !== event.run_id);
        if (event.run_id in this.logsByRun) {
          const next = { ...this.logsByRun };
          delete next[event.run_id];
          this.logsByRun = next;
        }
        this.ensureValidActiveRun();
        break;
      }
      case "log_batch": {
        if (!event.run_id || !Array.isArray(event.entries) || event.entries.length === 0) return;
        const existing = this.logsByRun[event.run_id] ?? [];
        const lastSeq = existing.length > 0 ? existing[existing.length - 1].seq : -1;
        const fresh = event.entries.filter((e) => e.seq > lastSeq);
        if (fresh.length === 0) return;
        const combined = existing.concat(fresh);
        const trimmed =
          combined.length > MAX_LOGS_PER_RUN
            ? combined.slice(combined.length - MAX_LOGS_PER_RUN)
            : combined;
        this.logsByRun = {
          ...this.logsByRun,
          [event.run_id]: trimmed,
        };
        break;
      }
    }
  }

  private upsertRun(rawRun: RunInfo): void {
    const run = sanitizeRun(rawRun);
    const idx = this.runs.findIndex((r) => r.run_id === run.run_id);
    if (idx === -1) {
      this.runs = [...this.runs, run];
      if (!run.closed && !this.activeRunId) {
        this.activeRunId = run.run_id;
      }
    } else {
      const next = this.runs.slice();
      next[idx] = run;
      this.runs = next;
    }
  }

  private ensureValidActiveRun(): void {
    const open = this.runs.filter((r) => !r.closed);
    if (open.length === 0) {
      this.activeRunId = null;
      return;
    }
    if (!this.activeRunId || !open.some((r) => r.run_id === this.activeRunId)) {
      this.activeRunId = open[0].run_id;
    }
  }
}

export const mcStore = new MissionControlStore();
