export type Vec3 = [number, number, number];
export type Quat4 = [number, number, number, number];

export type EditorKind = 'SPH' | 'VAB';
export type VehicleMode = 'sph' | 'vab';

export type PartRole =
  | 'fuselage'
  | 'wing'
  | 'control_surface'
  | 'engine'
  | 'intake'
  | 'cargo_bay'
  | 'gear'
  | 'command'
  | 'science'
  | 'comms'
  | 'power'
  | 'staging'
  | 'structure'
  | string;

export interface ControlAxes {
  pitch: boolean;
  roll: boolean;
  yaw: boolean;
  brakes: boolean;
  active: boolean;
  primary?: string | null;
  authority_limiter?: number;
}

export interface GearInfo {
  steering_enabled: boolean;
  brakes_pct: number;
  friction: number | null;
  gear_tilt_deg: number;
  gear_yaw_deg?: number;
}

export interface CraftResourceEntry {
  amount: number;
  max: number;
}

export type PartResourceValue = number | CraftResourceEntry;
export type PartResourceMap = Record<string, PartResourceValue>;

export type AnimCategory =
  | 'bay'
  | 'solar'
  | 'comms'
  | 'science'
  | 'gear'
  | 'brake'
  | 'fairing'
  | 'other';

export interface MeshAnimation {
  id: string;
  category: AnimCategory;
  label: string;
  default_t: number;
  submesh_indices: number[];
}

export interface PartAnimationInfo {
  id: string;
  category: AnimCategory;
  label: string;
  default_t: number;
}

export type PartAnimationsMap = Record<string, PartAnimationInfo[]>;

export interface PartAnimOverride {
  target: number;
  instant: boolean;
}

export interface AnimControlState {
  categoryTargets: Partial<Record<AnimCategory, number>>;
  partOverrides: Record<string, PartAnimOverride>;
}

export interface StudioPart {
  uid: string;
  id: string;
  spec_id?: string;
  callout?: number | null;
  part_name: string;
  title: string;
  category: string;
  role: PartRole;
  pos: Vec3;
  rot: Quat4;
  scale: Vec3;
  mass_wet: number;
  mass_dry: number;
  resources: PartResourceMap;
  symmetry: string;
  stage?: number;
  fuel_config?: string;
  tweaks?: string[];
  rationale?: string;
  tech_node?: string;
  control_axes?: ControlAxes | null;
  gear_info?: GearInfo | null;
  is_internal: boolean;
  is_cargo_door: boolean;
  variant_name?: string | null;
  hidden_submeshes?: string[];
  visible_submeshes?: string[];
  show_shroud?: boolean;
  show_truss?: boolean;
  anim_defaults?: Record<string, number>;
  strut_target?: Vec3 | null;
  strut_target_rot?: Quat4 | null;
  strut_target_kind?: 'strut' | 'fuel_line';
  procedural_meshes?: MeshSubmesh[];
  procedural_animations?: MeshAnimation[];
}

export interface StageRow {
  stage: number;
  wet_mass_t: number;
  dry_mass_t: number;
  twr_sl: number;
  twr_vac: number;
  twr_mun: number;
  dv_sl: number;
  dv_vac: number;
  burn_s: number;
  torque_knm: number;
  engines: string;
}

export type WarningSeverity = 'critical' | 'warning' | 'info';

export interface StudioWarning {
  severity: WarningSeverity;
  code: string;
  message: string;
  part_uids: string[];
}

export interface ChecklistItem {
  id: string;
  title: string;
  detail: string;
}

export interface VehicleMetrics {
  part_count: number;
  distinct_parts?: number;
  wet_mass_t: number;
  dry_mass_t: number;
  fuel_mass_t: number;
  lf_units: number;
  ox_units: number;
  mp_units?: number;
  ec_units?: number;
  thrust_kn: number;
  twr_sl: number;
  twr_dry: number;
  total_dv_vac?: number;
  total_cost: number;
  crew_capacity?: number;
  torque_knm?: number;
  com_wet: Vec3;
  com_dry: Vec3;
  com_shift: Vec3;
  com_shift_cm: number;
  col_est: Vec3 | null;
  static_margin_m: number | null;
}

export interface HealthResponse {
  status: string;
  parts_indexed: number;
  crafts: number;
  drafts: number;
  flights?: number;
  cached_meshes: number;
}

export interface DraftSummary {
  id: string;
  name: string;
  designation: string;
  subtitle: string;
  mode: VehicleMode;
  part_count: number;
  distinct_parts: number;
  wet_mass_t: number;
  has_svg2d: boolean;
  mtime: number;
}

export interface CraftSummary {
  editor: EditorKind;
  name: string;
  filename: string;
  mtime: number;
  size_bytes: number;
  is_autosave: boolean;
}

export interface DraftDocument {
  kind: 'draft';
  id: string;
  name: string;
  designation: string;
  subtitle: string;
  program: string;
  mode: VehicleMode;
  facility: string;
  dimensions: Record<string, number>;
  aerodynamics: Record<string, number>;
  svg2d_url: string;
  parts: StudioPart[];
  metrics: VehicleMetrics;
  checklist: ChecklistItem[];
  warnings: StudioWarning[];
  aero_model?: AeroModel;
}

export interface CraftDocument {
  kind: 'craft';
  editor: EditorKind;
  mode: VehicleMode;
  name: string;
  filename: string;
  ksp_version: string;
  mtime: number;
  parts: StudioPart[];
  stages: StageRow[];
  metrics: VehicleMetrics;
  warnings: StudioWarning[];
  aero_model?: AeroModel;
}

export type ActiveDocument = DraftDocument | CraftDocument;

export interface CtrlHinge {
  pivot: Vec3;
  axis: Vec3;
  max_deg: number;
  kind?: string;
}

export interface GimbalHinge {
  pivot: Vec3;
  max_deg: number;
}

export interface MeshSubmesh {
  name: string;
  path?: string;
  positions: number[];
  normals: number[];
  indices: number[];
  is_cover: boolean;
  is_shroud: boolean;
  is_truss?: boolean;
  is_procedural_fairing?: boolean;
  default_visible?: boolean;
  anim_id?: string;
  base_transform?: number[];
  anim_samples?: number[][];
  ctrl_hinge?: CtrlHinge | null;
  gimbal_hinge?: GimbalHinge | null;
}

export interface MeshBounds {
  min: Vec3;
  max: Vec3;
}

export interface MeshData {
  part_name: string;
  title: string;
  bounds: MeshBounds;
  submeshes: MeshSubmesh[];
  animations?: MeshAnimation[];
  vertex_count: number;
  triangle_count: number;
  fallback: boolean;
}

export type CameraPreset =
  | 'iso'
  | 'top'
  | 'side'
  | 'left'
  | 'front'
  | 'rear'
  | 'bottom'
  | 'com'
  | 'part';

export interface CameraRequest {
  id: number;
  preset: CameraPreset;
  uid?: string | null;
}

export interface ViewportOptions {
  edges: boolean;
  xray: boolean;
  comCol: boolean;
  axes: boolean;
  grid: boolean;
  ortho: boolean;
}

export interface ViewportStats {
  loadedMeshes: number;
  totalUniqueMeshes: number;
  triangles: number;
  fallbacks: number;
}

export type RouteTarget =
  | { kind: 'draft'; id: string }
  | { kind: 'craft'; editor: EditorKind; name: string };

export interface PlanetBody {
  id: string;
  name: string;
  tagline: string;
  color: string;
  gravity_ms2: number;
  p0_kpa: number;
  rho0: number;
  temp0_k: number;
  atmo_top_m: number;
  oxygen: boolean;
  gamma: number;
  molar_mass: number;
  altitude_table: Array<[number, number, number]>;
}

export interface AeroBodiesResponse {
  bodies: Record<string, PlanetBody>;
  curves: Record<string, Array<[number, number]>>;
  constants: {
    r_gas: number;
    kerbin_rho0: number;
    lift_scale_kn_per_kpa: number;
    wing_drag_scale_kn_per_kpa: number;
    body_drag_scale: number;
  };
}

export interface AeroSurface {
  uid: string;
  part_name: string;
  title: string;
  type: 'lifting' | 'control' | 'airbrake' | string;
  pos: Vec3;
  normal: Vec3;
  span_axis: Vec3;
  lift_coeff: number;
  ctrl_area: number;
  ctrl_range_deg: number;
  use_internal_drag: boolean;
  drag_max: number;
  drag_min: number;
  authority_pct: number;
  axes: {
    pitch: boolean;
    roll: boolean;
    yaw: boolean;
    brakes: boolean;
  };
}

export interface AeroEngineMode {
  id: string;
  max_thrust_kn: number;
  isp_vac: number;
  isp_sl: number;
  requires_oxygen: boolean;
  vel_curve: Array<[number, number]>;
  atm_curve: Array<[number, number]>;
  flow_mult_cap: number | null;
}

export interface AeroEngine {
  uid: string;
  part_name: string;
  title: string;
  pos: Vec3;
  thrust_dir: Vec3;
  gimbal_range_deg: number;
  gimbal_pct: number;
  modes: AeroEngineMode[];
}

export interface AeroModel {
  mode: VehicleMode;
  forward_axis: Vec3;
  up_axis: Vec3;
  right_axis: Vec3;
  mass_points: Array<[number, number, number, number, number, number]>;
  surfaces: AeroSurface[];
  drag_bodies: Array<[number, number, number, number, number, number, number, number]>;
  engines: AeroEngine[];
  rw_torque: Vec3;
}

export interface WindTunnelState {
  enabled: boolean;
  bodyId: string;
  altitudeM: number;
  speedMs: number;
  aoaDeg: number;
  fuelFrac: number;
  afterburnerWet: boolean;
  authScalePct: number;
  gimbalScalePct: number;
  trimPitch: number;
  trimRoll: number;
  trimYaw: number;
  showStreamlines: boolean;
  showVectors: boolean;
  dynamicAttitude: boolean;
}

export interface LiveStickInput {
  pitch: number;
  roll: number;
  yaw: number;
}

export type StabilityGrade = 'STABLE' | 'NIMBLE' | 'SLUGGISH' | 'UNSTABLE' | 'N/A';

export interface AeroAtmoSample {
  bodyId: string;
  altM: number;
  pressureKpa: number;
  pressureAtm: number;
  densityKgM3: number;
  tempK: number;
  soundSpeedMs: number;
  mach: number;
  qKpa: number;
  gravityMs2: number;
  oxygen: boolean;
  inAtmosphere: boolean;
}

export interface AeroAxisTorque {
  aero: number;
  gimbal: number;
  rw: number;
  total: number;
}

export interface AeroSurfaceOutput {
  uid: string;
  pos: Vec3;
  liftVec: Vec3;
  dragVec: Vec3;
  deflectionDeg: number;
}

export interface AeroEngineOutput {
  uid: string;
  pos: Vec3;
  thrustVec: Vec3;
  thrustKn: number;
  gimbalPitchDeg: number;
  gimbalYawDeg: number;
}

export interface AeroEnvelopePoint {
  speedMs: number;
  thrustKn: number;
  dragKn: number;
  liftKn: number;
  weightKn: number;
}

export interface AeroResult {
  atmo: AeroAtmoSample;
  massT: number;
  weightKn: number;
  com: Vec3;
  inertia: { pitch: number; yaw: number; roll: number };
  totalLiftKn: number;
  totalDragKn: number;
  totalThrustKn: number;
  excessThrustKn: number;
  ldRatio: number;
  oxygenFlameout: boolean;
  hasDualModeEngine: boolean;
  stallSpeedMs: number | null;
  trimAoaDeg: number | null;
  topSpeedMs: number;
  topMach: number;
  maxPullG: number;
  staticMarginM: number | null;
  stabilityGrade: StabilityGrade;
  dryStabilityGrade: StabilityGrade;
  wetDryFlipRisk: boolean;
  pitchAccelDegS2: number;
  rollAccelDegS2: number;
  yawAccelDegS2: number;
  estRollRateDegS: number;
  torqueBreakdown: {
    pitch: AeroAxisTorque;
    roll: AeroAxisTorque;
    yaw: AeroAxisTorque;
  };
  surfaceOutputs: AeroSurfaceOutput[];
  engineOutputs: AeroEngineOutput[];
  envelopePoints: AeroEnvelopePoint[];
}

export type FlightKind = 'aircraft' | 'rocket';
export type FlightColorMode = 'phase' | 'speed' | 'warp';
export type FlightCameraMode = 'chase' | 'free' | 'runway';

export interface FlightSummary {
  id: string;
  mission: string;
  vessel: string;
  kind: FlightKind;
  body: string;
  started_at: string;
  mtime: number;
  duration_s: number;
  sample_count: number;
  event_count: number;
  max_alt_m: number;
  max_spd_ms: number;
  distance_km: number;
  phases: string[];
}

export interface FlightMeta {
  version: number;
  mission: string;
  vessel: string;
  kind: FlightKind;
  body: string;
  body_radius_m: number;
  started_at: string;
  origin_lat: number;
  origin_lon: number;
  origin_alt: number;
}

export interface FlightSample {
  t: number;
  ut: number;
  phase: string;
  sit: string;
  lat: number;
  lon: number;
  alt: number;
  agl: number;
  terrain_y: number;
  x: number;
  y: number;
  z: number;
  dist_km: number;
  spd: number;
  hspd: number;
  vs: number;
  mach: number;
  hdg: number;
  pitch: number;
  roll: number;
  aoa: number;
  q_pa: number;
  thr: number;
  fuel: number;
  warp: number;
  biome: string;
  gear: boolean;
  ap_km: number;
  pe_km: number;
  stage: number;
}

export interface FlightEvent {
  t: number;
  ut: number;
  phase: string;
  label: string;
  category: 'behavior' | 'biome' | string;
  lat: number;
  lon: number;
  alt: number;
  x: number;
  y: number;
  z: number;
  dist_km: number;
}

export interface FlightBounds {
  min: Vec3;
  max: Vec3;
  center: Vec3;
  span_m: number;
  horiz_span_m: number;
}

export interface RunwayLandmark {
  id: string;
  type: 'runway';
  name: string;
  start: Vec3;
  end: Vec3;
  pos: Vec3;
  width_m: number;
  length_m: number;
  heading_deg: number;
  ends: [string, string];
  glideslope_deg: number;
  approaching: boolean;
  visited: boolean;
  default_visible: boolean;
}

export interface PadLandmark {
  id: string;
  type: 'pad';
  name: string;
  pos: Vec3;
  radius_m: number;
  visited: boolean;
  default_visible: boolean;
}

export type FlightLandmark = RunwayLandmark | PadLandmark;

export interface FlightDocument {
  id: string;
  meta: FlightMeta;
  summary: FlightSummary;
  bounds: FlightBounds;
  landmarks: FlightLandmark[];
  samples: FlightSample[];
  events: FlightEvent[];
}
