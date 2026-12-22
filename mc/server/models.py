"""Frozen Pydantic API & WebSocket contract for OOPS Mission Control V5."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

RunStatus = Literal["RUNNING", "HANDOVER", "MANUAL", "DONE", "ABORTED", "ERROR"]
LogLevel = Literal["DEBUG", "INFO", "SAFE", "PROMPT", "WARN", "ERROR", "ABORT"]


class MissionScriptInfo(BaseModel):
    name: str
    path: str
    steps: list[str] = Field(default_factory=list)
    mtime: float = 0.0
    docstring: str = ""
    archived: bool = False
    group: str | None = None
    report_path: str | None = None


class MissionReportResponse(BaseModel):
    path: str
    content: str


class ContractSummary(BaseModel):
    title: str
    state: str = "Active"
    parameters: list[dict] = Field(default_factory=list)


class CareerSnapshot(BaseModel):
    source: Literal["live", "save", "unavailable"] = "unavailable"
    funds: float = 0.0
    science: float = 0.0
    reputation: float = 0.0
    active_contracts: list[ContractSummary] = Field(default_factory=list)
    vessels_count: int = 0
    crew_available: int = 0
    crew_assigned: int = 0


class ResourceLevel(BaseModel):
    name: str
    label: str
    amount: float
    max_amount: float


class TrajectoryPoint(BaseModel):
    t: float
    lat: float
    lon: float
    alt_asl: float
    alt_agl: float
    speed: float
    pitch: float = 0.0
    heading: float = 0.0
    roll: float = 0.0
    throttle: float = 0.0
    # Local ENU offset (meters) relative to track origin for direct 3D rendering
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0


class VesselTelemetry(BaseModel):
    name: str
    body: str
    body_radius_m: float = 600000.0
    situation: str
    biome: str = ""
    met_s: float = 0.0
    crew_count: int = 0
    current_stage: int = 0
    # Altitude & speed
    alt_asl_m: float = 0.0
    alt_agl_m: float = 0.0
    surf_speed_ms: float = 0.0
    orb_speed_ms: float = 0.0
    vert_speed_ms: float = 0.0
    # Orbit (apoapsis & periapsis strictly separated)
    apoapsis_m: float = 0.0
    periapsis_m: float = 0.0
    time_to_apoapsis_s: float = 0.0
    time_to_periapsis_s: float = 0.0
    inclination_deg: float = 0.0
    eccentricity: float = 0.0
    # Performance & attitude
    stage_dv_ms: float | None = None
    total_dv_ms: float | None = None
    local_twr: float | None = None
    throttle: float = 0.0
    pitch_deg: float = 0.0
    heading_deg: float = 0.0
    roll_deg: float = 0.0
    # Comms & science
    signal_strength: float = 0.0
    comm_control_state: str = ""
    science_stored: int = 0
    # Geo
    lat_deg: float = 0.0
    lon_deg: float = 0.0
    # Local ENU offset (meters) relative to trail origin for 10 Hz 3D pose streaming
    pos_x: float = 0.0
    pos_y: float = 0.0
    pos_z: float = 0.0
    # Resources
    resources: list[ResourceLevel] = Field(default_factory=list)


class FlightGuidanceStatus(BaseModel):
    phase: str
    warp_ok: bool
    warp_reason: str = ""
    max_warp: int = 1
    ts: float = 0.0


class TelemetryMessage(BaseModel):
    type: Literal["telemetry"] = "telemetry"
    ts: float
    connected: bool
    scene: str = "offline"
    warp_factor: int = 1
    physics_warp: bool = False
    career: CareerSnapshot = Field(default_factory=CareerSnapshot)
    vessel: VesselTelemetry | None = None
    guidance: FlightGuidanceStatus | None = None
    trail: list[TrajectoryPoint] = Field(default_factory=list)
    trail_unchanged: bool = False
    error: str | None = None


class LogEntry(BaseModel):
    seq: int
    ts: str
    level: LogLevel
    source: str
    message: str


class RunInfo(BaseModel):
    run_id: str
    script: str
    script_path: str
    status: RunStatus
    pid: int | None = None
    started_at: float
    ended_at: float | None = None
    return_code: int | None = None
    log_path: str
    steps: list[str] = Field(default_factory=list)
    steps_seen: list[str] = Field(default_factory=list)
    current_step: str | None = None
    from_step: str | None = None
    flags: list[str] = Field(default_factory=list)
    handover_prompt: str | None = None
    handover_next_script: str | None = None
    closed: bool = False


class StartRunRequest(BaseModel):
    script: str
    from_step: str | None = None
    no_warp: bool = False
    verbose: bool = False
    dry_run: bool = False
    force_concurrent: bool = False


class GiveBackRequest(BaseModel):
    from_step: str | None = None


class ActionResponse(BaseModel):
    ok: bool
    detail: str = ""
    run: RunInfo | None = None
