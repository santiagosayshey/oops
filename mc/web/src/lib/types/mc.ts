/**
 * Frozen TypeScript API & WebSocket contract for OOPS Mission Control V5.
 * Mirrors mc/server/models.py exactly.
 */

export type RunStatus = "RUNNING" | "HANDOVER" | "MANUAL" | "DONE" | "ABORTED" | "ERROR";
export type LogLevel = "DEBUG" | "INFO" | "SAFE" | "PROMPT" | "WARN" | "ERROR" | "ABORT";

export interface MissionScriptInfo {
  name: string;
  path: string;
  steps: string[];
  mtime: number;
  docstring: string;
  archived: boolean;
  group: string | null;
  report_path: string | null;
}

export interface MissionReportResponse {
  path: string;
  content: string;
}

export interface ContractParameter {
  title: string;
  completed: boolean;
}

export interface ContractSummary {
  title: string;
  state: string;
  parameters: ContractParameter[];
}

export interface CareerSnapshot {
  source: "live" | "save" | "unavailable";
  funds: number;
  science: number;
  reputation: number;
  active_contracts: ContractSummary[];
  vessels_count: number;
  crew_available: number;
  crew_assigned: number;
}

export interface ResourceLevel {
  name: string;
  label: string;
  amount: number;
  max_amount: number;
}

export interface TrajectoryPoint {
  t: number;
  lat: number;
  lon: number;
  alt_asl: number;
  alt_agl: number;
  speed: number;
  pitch: number;
  heading: number;
  roll: number;
  throttle: number;
  x: number;
  y: number;
  z: number;
}

export interface VesselTelemetry {
  name: string;
  body: string;
  body_radius_m: number;
  situation: string;
  biome: string;
  met_s: number;
  crew_count: number;
  current_stage: number;
  alt_asl_m: number;
  alt_agl_m: number;
  surf_speed_ms: number;
  orb_speed_ms: number;
  vert_speed_ms: number;
  apoapsis_m: number;
  periapsis_m: number;
  time_to_apoapsis_s: number;
  time_to_periapsis_s: number;
  inclination_deg: number;
  eccentricity: number;
  stage_dv_ms: number | null;
  total_dv_ms: number | null;
  local_twr: number | null;
  throttle: number;
  pitch_deg: number;
  heading_deg: number;
  roll_deg: number;
  signal_strength: number;
  comm_control_state: string;
  science_stored: number;
  lat_deg: number;
  lon_deg: number;
  pos_x: number;
  pos_y: number;
  pos_z: number;
  resources: ResourceLevel[];
}

export interface FlightGuidanceStatus {
  phase: string;
  warp_ok: boolean;
  warp_reason: string;
  max_warp: number;
  ts: number;
}

export interface TelemetryMessage {
  type: "telemetry";
  ts: number;
  connected: boolean;
  scene: string;
  warp_factor: number;
  physics_warp: boolean;
  career: CareerSnapshot;
  vessel: VesselTelemetry | null;
  guidance?: FlightGuidanceStatus | null;
  trail: TrajectoryPoint[];
  trail_unchanged?: boolean;
  error: string | null;
}

export interface LogEntry {
  seq: number;
  ts: string;
  level: LogLevel;
  source: string;
  message: string;
}

export interface RunInfo {
  run_id: string;
  script: string;
  script_path: string;
  status: RunStatus;
  pid: number | null;
  started_at: number;
  ended_at: number | null;
  return_code: number | null;
  log_path: string;
  steps: string[];
  steps_seen: string[];
  current_step: string | null;
  from_step: string | null;
  flags: string[];
  handover_prompt: string | null;
  handover_next_script: string | null;
  closed: boolean;
}

export interface StartRunRequest {
  script: string;
  from_step?: string | null;
  no_warp?: boolean;
  verbose?: boolean;
  dry_run?: boolean;
  force_concurrent?: boolean;
}

export interface ActionResponse {
  ok: boolean;
  detail: string;
  run?: RunInfo | null;
}

export type RunsWsEvent =
  | { type: "runs_snapshot"; runs: RunInfo[] }
  | { type: "run_updated"; run: RunInfo }
  | { type: "run_removed"; run_id: string }
  | { type: "log_batch"; run_id: string; entries: LogEntry[] };
