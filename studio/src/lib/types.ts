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
}

export type ActiveDocument = DraftDocument | CraftDocument;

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
