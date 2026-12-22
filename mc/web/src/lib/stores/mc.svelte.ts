import type {
  ActionResponse,
  LogEntry,
  MissionReportResponse,
  MissionScriptInfo,
  RunInfo,
  RunsWsEvent,
  StartRunRequest,
  TelemetryMessage,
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

const MAX_LOGS_PER_RUN = 5000;
const INITIAL_BACKOFF_MS = 800;
const MAX_BACKOFF_MS = 10_000;
const DISPLAY_TELEMETRY_INTERVAL_MS = 300;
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
    connected: false,
    scene: "offline",
    warp_factor: 1,
    physics_warp: false,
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
  telemetry = $state<TelemetryMessage>(emptyTelemetry());
  displayTelemetry = $state<TelemetryMessage>(emptyTelemetry());
  missions = $state<MissionScriptInfo[]>([]);
  missionsLoading = $state<boolean>(false);

  activeMissions = $derived(this.missions.filter((m) => !m.archived));
  archivedMissions = $derived(this.missions.filter((m) => m.archived));

  runs = $state<RunInfo[]>([]);
  logsByRun = $state<Record<string, LogEntry[]>>({});
  activeRunId = $state<string | null>(null);

  wsTelemetryConnected = $state<boolean>(false);
  wsRunsConnected = $state<boolean>(false);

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

      const detail = extractDetail(payload, `Started ${req.script}`);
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
          if (msg && msg.type === "telemetry") {
            const prev = this.telemetry;
            if (msg.trail_unchanged) {
              msg.trail = prev.trail;
            }
            this.telemetry = msg;

            const now = typeof performance !== "undefined" ? performance.now() : Date.now();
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

            if (immediate || now - this.lastDisplayTelemetryMs >= DISPLAY_TELEMETRY_INTERVAL_MS) {
              this.displayTelemetry = msg;
              this.lastDisplayTelemetryMs = now;
            }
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
          this.upsertRun(event.run);
          this.ensureValidActiveRun();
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
