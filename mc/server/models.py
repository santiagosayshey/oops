"""Frozen Pydantic API & WebSocket contract for OOPS Mission Control V6."""

from __future__ import annotations

import re
from typing import Literal
from pydantic import BaseModel, Field, model_validator

_MISSION_ACRONYMS: frozenset[str] = frozenset({
    "LKO", "KSC", "SSTO", "EVA", "LES", "FITH", "ALR", "PRS", "VAB", "SPH",
    "OOPS", "FT", "FT1", "FT2", "FT3", "FT1B", "FT2B", "S1", "S2", "S3",
})
_ACRONYM_TOKEN_RE = re.compile(r"^(?:FT|M|F|S)\d+[A-Z]?$", re.IGNORECASE)


def _humanize_mission_slug(slug: str) -> str:
    tokens = [t for t in re.split(r"[_\s]+", slug.strip()) if t]
    if not tokens:
        return ""
    out: list[str] = []
    for tok in tokens:
        up = tok.upper()
        if up in _MISSION_ACRONYMS or _ACRONYM_TOKEN_RE.match(tok):
            out.append(up)
        elif "-" in tok:
            segs = []
            for seg in tok.split("-"):
                sup = seg.upper()
                if sup in _MISSION_ACRONYMS or _ACRONYM_TOKEN_RE.match(seg):
                    segs.append(sup)
                elif seg:
                    segs.append(seg[0].upper() + seg[1:].lower())
                else:
                    segs.append("")
            out.append("-".join(segs))
        else:
            out.append(tok[0].upper() + tok[1:].lower())
    return " ".join(out)


def format_mission_fallback_name(rel_script: str) -> str:
    """Resolve a deduplicated human display name from a relative script path or stem."""
    cleaned = rel_script.strip().replace("\\", "/")
    if cleaned.startswith("missions/"):
        cleaned = cleaned[len("missions/") :]
    if cleaned.endswith(".py"):
        cleaned = cleaned[:-3]
    if "/" in cleaned:
        folder, stem = cleaned.split("/", 1)
        fl = folder.lower()
        sl = stem.lower()
        if fl == "archive" or fl == sl or sl.startswith(f"{fl}_") or sl.startswith(f"{fl}-"):
            target = stem
        else:
            target = f"{folder} {stem}"
    else:
        target = cleaned
    return _humanize_mission_slug(target) or cleaned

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
    ut: float = 0.0
    lat: float
    lon: float
    alt_asl: float
    alt_agl: float
    speed: float
    pitch: float = 0.0
    heading: float = 0.0
    roll: float = 0.0
    throttle: float = 0.0
    # Local ENU offset (meters) relative to track origin for legacy/tactical 3D rendering
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    # Inertial position [x, y, z] (meters) in body.non_rotating_reference_frame
    pos_inertial: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])


class NextOrbitSnapshot(BaseModel):
    body: str
    pe_m: float = 0.0
    ap_m: float | None = None
    time_to_soi_s: float = 0.0
    inc_deg: float = 0.0


class VesselTelemetry(BaseModel):
    name: str
    body: str
    body_radius_m: float = 600000.0
    body_rotation_angle: float = 0.0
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
    # Keplerian orbital elements & next SOI patch
    sma_m: float = 0.0
    ecc: float = 0.0
    inc_deg: float = 0.0
    lan_deg: float = 0.0
    argp_deg: float = 0.0
    ta_rad: float = 0.0
    ma_rad: float = 0.0
    next_orbit: NextOrbitSnapshot | None = None
    # Inertial kinematics in body.non_rotating_reference_frame
    pos_inertial: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    vel_inertial: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    rot_inertial: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0, 1.0])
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
    # Local ENU offset (meters) relative to trail origin for legacy 3D pose streaming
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
    ut: float = 0.0
    connected: bool
    scene: str = "offline"
    warp_factor: int = 1
    rails_warp: int = 0
    physics_warp: bool = False
    physics_warp_factor: int = 0
    career: CareerSnapshot = Field(default_factory=CareerSnapshot)
    vessel: VesselTelemetry | None = None
    guidance: FlightGuidanceStatus | None = None
    trail: list[TrajectoryPoint] = Field(default_factory=list)
    trail_delta: list[TrajectoryPoint] = Field(default_factory=list)
    trail_seq: int = 0
    trail_reset: bool = False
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
    mission_name: str = ""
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

    @model_validator(mode="after")
    def _default_mission_name(self) -> RunInfo:
        if not self.mission_name.strip():
            self.mission_name = format_mission_fallback_name(self.script or self.script_path)
        return self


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


class PhotoRequest(BaseModel):
    label: str | None = None
    hide_ui: bool = True
    scale: int = Field(default=1, ge=1, le=4)


PhotoStatus = Literal["staged_png", "converting", "archived_webp", "archived_png"]
PhotoSource = Literal["manual", "scripted"]
PhotoScope = Literal["mission", "scratch"]


class PhotoResponse(BaseModel):
    ok: bool = True
    detail: str = ""
    label: str
    run_id: str | None = None
    filename: str
    path: str
    staging_path: str
    staged_rel_path: str = ""
    file_url: str = ""
    status: PhotoStatus = "staged_png"
    converting: bool = False


class PhotoItem(BaseModel):
    id: str
    filename: str
    label: str
    source: PhotoSource
    scope: PhotoScope
    status: PhotoStatus
    run_id: str | None = None
    mission: str | None = None
    path: str
    archive_path: str = ""
    url: str
    mtime: float = 0.0
    size_bytes: int = 0
    hide_ui: bool = True
    scale: int = 1
    body: str | None = None
    alt_m: float | None = None
    speed_ms: float | None = None
    met_s: float | None = None
    phase: str | None = None


class PhotoListResponse(BaseModel):
    scope: str = "all"
    active_run_id: str | None = None
    active_mission: str | None = None
    staged_count: int = 0
    archived_count: int = 0
    total_staged_count: int = 0
    photos: list[PhotoItem] = Field(default_factory=list)


class PhotoArchiveRequest(BaseModel):
    scope: Literal["active", "mission", "scratch", "all"] = "all"
    run_id: str | None = None


class PhotoArchiveResponse(BaseModel):
    ok: bool = True
    converted: int = 0
    detail: str = ""
    destinations: list[str] = Field(default_factory=list)
