"""Shared Phase 4 foundation for OOPS ALR multi-tier geometry, verification & Cycles macro renders.

Safe to import BOTH under ``.venv/bin/python`` (pure-Python verification & ffmpeg contact-sheet
assembly, zero ``bpy`` dependency) AND inside Blender 4.2 LTS (scaled footpads, reference vessel,
exact kinematics posing, studio lighting, and 2x2 Cycles PBR macro rendering).

Canonical local coordinate conventions for :class:`TierGeometryHooks`:
  - Stack-node seam at ``Z = 0``; tank extends along ``+Z`` (radius ``p.r_tank == p.radius``),
    vacuum nozzle along ``-Z``.
  - ``build_slim_flange(p, mats)`` -> list of objects in world Z-up space (ring + lower clevises).
  - ``build_compact_pads(p, mats)`` -> list of objects in world Z-up space (flush curved tank pads).
  - ``build_upper_wrap_lugs(p, mats)`` -> list of objects in world Z-up space (upper wrap-lugs).
  - ``build_leg_parts(p, leg_idx, state, mats)`` -> dict with keys:
      ``"upper_tube"``, ``"mid_sleeve"``, ``"inner_piston"``,
      ``"brace1_outer"``, ``"brace1_inner"``, ``"brace2_outer"``, ``"brace2_inner"``,
      and optional ``"ankle_yoke"`` (may be ``None`` or omitted if integrated into ``inner_piston``).
    When ``hooks.leg_parts_in_local_space`` is ``True`` (default, recommended):
      * ``upper_tube``: hinge pin at local ``(0, 0, 0)``, leg axis at ``x = p.clevis_axis_offset``
        running along ``+Z`` (``[p.upper_tube_start, p.upper_tube_end]``).
      * ``mid_sleeve``: Collar C at local ``(0, 0, 0)``, barrel along ``[-p.mid_sleeve_up, +p.mid_sleeve_down]``,
        lateral Heim clevis ears at ``(p.collar_ear_n, +/-p.collar_ear_y, 0)``.
      * ``inner_piston`` (and optional ``ankle_yoke``): Ankle ball-joint Tip at local ``(0, 0, 0)``,
        chrome piston rod running upward along ``[-p.inner_rod_length, 0]``.
      * ``brace1_outer`` / ``brace2_outer``: Anchor B1/B2 Heim eye at local ``(0, 0, 0)``, outer tube along ``+Z``.
      * ``brace1_inner`` / ``brace2_inner``: Collar C1/C2 Heim eye at local ``(0, 0, 0)``, inner rod along ``+Z``.
    :func:`pose_tier_rig` automatically parents and poses every part (plus the scaled footpad gimbal)
    to exact closed-form kinematics at any frame ``0..100``.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Any, Callable, Sequence

from tools.oops_parts_blender.kinematics import (
    ALR25_PARAMS,
    ALRParams,
    LegKinematics,
    aim_basis_z,
    basis_to_quaternion,
    local_to_world,
    solve_leg,
    verify_all_frames,
    with_leg_count,
)

try:
    import bmesh  # type: ignore[import-not-found]
    import bpy  # type: ignore[import-not-found]
    from mathutils import Matrix, Quaternion, Vector  # type: ignore[import-not-found]

    HAS_BLENDER = True
except ImportError:  # pragma: no cover - pure-Python offline mode
    bmesh = None  # type: ignore[assignment]
    bpy = None  # type: ignore[assignment]
    Matrix = None  # type: ignore[assignment]
    Quaternion = None  # type: ignore[assignment]
    Vector = None  # type: ignore[assignment]
    HAS_BLENDER = False


FONT_BOLD_CANDIDATES = (
    "/usr/share/fonts/fonts-go/Go-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)
FONT_MONO_CANDIDATES = (
    "/usr/share/fonts/fonts-go/Go-Mono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
)

FOOTPAD_STYLE_ALIASES: dict[str, str] = {
    "footpad_1_saucer": "Footpad_1_Saucer",
    "ribbedsaucer": "Footpad_1_Saucer",
    "saucer": "Footpad_1_Saucer",
    "1": "Footpad_1_Saucer",
    "footpad_3_octagonal": "Footpad_3_Octagonal",
    "octagonalboot": "Footpad_3_Octagonal",
    "octagonal": "Footpad_3_Octagonal",
    "3": "Footpad_3_Octagonal",
    "footpad_4_trilobe": "Footpad_4_TriLobe",
    "triloberocker": "Footpad_4_TriLobe",
    "trilobe": "Footpad_4_TriLobe",
    "4": "Footpad_4_TriLobe",
    "footpad_6_square": "Footpad_6_Square",
    "footpad_6_twinweb": "Footpad_6_Square",
    "heavysquare": "Footpad_6_Square",
    "twinweb": "Footpad_6_Square",
    "square": "Footpad_6_Square",
    "6": "Footpad_6_Square",
}

FOOTPAD_SHORT_LABELS: dict[str, str] = {
    "Footpad_1_Saucer": "#1 RIBBED SAUCER",
    "Footpad_3_Octagonal": "#3 OCTAGONAL BOOT",
    "Footpad_4_TriLobe": "#4 TRI-LOBE ROCKER",
    "Footpad_6_Square": "#6 HEAVY SQUARE",
}

LEG_PART_KEYS = (
    "upper_tube",
    "mid_sleeve",
    "inner_piston",
    "brace1_outer",
    "brace1_inner",
    "brace2_outer",
    "brace2_inner",
    "ankle_yoke",
)


def _require_blender() -> None:
    if not HAS_BLENDER:
        raise RuntimeError("This helper requires Blender 4.2 LTS (bpy/bmesh/mathutils not available).")


# ---------------------------------------------------------------------------
# Tier Metadata & Hook Contracts (Pure Python)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TierSpec:
    """Complete engineering & VAB metadata specification for one ALR diameter tier."""

    key: str
    part_id: str
    vab_title: str
    short_name: str
    subtitle: str
    params: ALRParams
    detail_scale: float
    default_footpad: str
    mass: float
    cost: int
    entry_cost: int
    crash_tolerance: float
    tech_required: str
    bulkhead_profile: str
    description: str
    heat_z_range: tuple[float, float] | None = None

    def effective_heat_z_range(self) -> tuple[float, float]:
        """Return world-Z ``(z_hot, z_cool)`` heat-tint gradient bounds scaled to this tier."""
        if self.heat_z_range is not None:
            return self.heat_z_range
        sc = self.params.diameter / 2.50
        return (
            self.params.flange_z_min - 0.04 * sc,
            self.params.flange_z_max + 0.04 * sc,
        )

    def canonical_footpad(self) -> str:
        """Normalize ``default_footpad`` to canonical collection/style key."""
        return normalize_footpad_style(self.default_footpad)


@dataclass(frozen=True)
class TierGeometryHooks:
    """Geometry builder callables implemented by each tier module (``tiers/alrXX.py``)."""

    build_slim_flange: Callable[[ALRParams, dict[str, Any]], list[Any]]
    build_compact_pads: Callable[[ALRParams, dict[str, Any]], list[Any]]
    build_upper_wrap_lugs: Callable[[ALRParams, dict[str, Any]], list[Any]]
    build_leg_parts: Callable[[ALRParams, int, LegKinematics, dict[str, Any]], dict[str, Any]]
    leg_parts_in_local_space: bool = True


def normalize_footpad_style(style: str) -> str:
    """Resolve footpad style aliases (e.g. ``'saucer'``, ``'Footpad_6_TwinWeb'``) to canonical key."""
    key = style.strip().lower().replace("-", "_").replace(" ", "_")
    # Also try stripped underscores for B9 subtype names like RibbedSaucer
    resolved = FOOTPAD_STYLE_ALIASES.get(key) or FOOTPAD_STYLE_ALIASES.get(key.replace("_", ""))
    if resolved is None:
        raise ValueError(
            f"Unknown footpad style {style!r}; expected one of "
            "('Footpad_1_Saucer', 'Footpad_3_Octagonal', 'Footpad_4_TriLobe', 'Footpad_6_Square')"
        )
    return resolved


# ---------------------------------------------------------------------------
# Multi-Leg-Count Kinematic Verification (Pure Python)
# ---------------------------------------------------------------------------


def verify_tier_kinematics(
    base_params: ALRParams,
    *,
    min_wall_clear_m: float = 0.005,
    min_clevis_gap_m: float = 0.04,
    min_rod_overlap_m: float = 0.04,
    min_nozzle_clear_m: float = 0.02,
    target_span_range: tuple[float, float] | None = None,
    leg_counts: Sequence[int] = (3, 4, 6),
) -> dict[str, Any]:
    """Verify closed-form kinematics across 3, 4, and 6 legs (101 frames each) + 0.70x..1.35x stroke.

    Asserts zero wall collisions, zero adjacent clevis crowding, strictly positive rod/sleeve
    engagement across all frames and 0.70x..1.35x independent stroke range, zero bottoming-out,
    level deployed footpads, and positive nozzle clearance.

    Note: ``target_span_range`` validates ``wide_span_m`` (frame 100, 60 deg wide stance).
    """
    per_leg: dict[int, dict[str, float]] = {}

    for n_legs in leg_counts:
        p = with_leg_count(base_params, n_legs)
        assert len(p.leg_azimuths_deg) == n_legs, f"{p.name}: expected {n_legs} azimuths"

        m = verify_all_frames(p, range(0, 101))
        per_leg[n_legs] = m

        tag = f"[{p.name} {n_legs}-leg]"

        # Wall clearance & adjacent clevis spacing
        assert m["min_wall_clearance_m"] >= min_wall_clear_m, (
            f"{tag} wall clearance {m['min_wall_clearance_m']*1000:.2f} mm "
            f"< {min_wall_clear_m*1000:.2f} mm"
        )
        assert m["adjacent_clevis_gap_deg"] >= 10.0, (
            f"{tag} adjacent clevis gap {m['adjacent_clevis_gap_deg']:.2f} deg < 10.0 deg"
        )
        assert m["adjacent_clevis_gap_m"] >= min_clevis_gap_m, (
            f"{tag} adjacent clevis gap {m['adjacent_clevis_gap_m']*1000:.1f} mm "
            f"< {min_clevis_gap_m*1000:.1f} mm"
        )

        # Telescoping rod/sleeve overlap & bottoming clearances across all 101 frames
        assert m["min_mid_sleeve_overlap_m"] >= min_rod_overlap_m, (
            f"{tag} mid-sleeve overlap {m['min_mid_sleeve_overlap_m']*1000:.1f} mm "
            f"< {min_rod_overlap_m*1000:.1f} mm"
        )
        assert m["min_inner_rod_overlap_m"] >= min_rod_overlap_m, (
            f"{tag} inner-rod overlap {m['min_inner_rod_overlap_m']*1000:.1f} mm "
            f"< {min_rod_overlap_m*1000:.1f} mm"
        )
        assert m["min_brace_overlap_m"] >= min_rod_overlap_m, (
            f"{tag} brace overlap {m['min_brace_overlap_m']*1000:.1f} mm "
            f"< {min_rod_overlap_m*1000:.1f} mm"
        )
        assert m["min_mid_top_clear_m"] >= 0.002, (
            f"{tag} mid-sleeve bottomed out ({m['min_mid_top_clear_m']*1000:.2f} mm)"
        )
        assert m["min_rod_tail_clear_m"] >= 0.002, (
            f"{tag} inner rod bottomed out ({m['min_rod_tail_clear_m']*1000:.2f} mm)"
        )
        assert m["min_brace_tail_clear_m"] >= 0.002, (
            f"{tag} brace inner rod bottomed out ({m['min_brace_tail_clear_m']*1000:.2f} mm)"
        )
        assert m["min_brace_mouth_clear_m"] >= 0.002, (
            f"{tag} brace outer sleeve hit collar ({m['min_brace_mouth_clear_m']*1000:.2f} mm)"
        )

        # Independent leg-length stroke verification (0.70x..1.35x)
        min_135_overlap = max(0.015, min_rod_overlap_m * 0.75)
        assert m["ext_135_rod_overlap_m"] >= min_135_overlap, (
            f"{tag} 1.35x stroke piston engagement {m['ext_135_rod_overlap_m']*1000:.1f} mm "
            f"< {min_135_overlap*1000:.1f} mm (rod pull-out risk)"
        )
        assert m["ret_070_upper_clear_m"] >= 0.005, (
            f"{tag} 0.70x stroke upper-tube clearance {m['ret_070_upper_clear_m']*1000:.1f} mm < 5.0 mm"
        )
        assert m["stowed_upper_clear_m"] >= 0.003, (
            f"{tag} stowed upper-tube clearance {m['stowed_upper_clear_m']*1000:.1f} mm < 3.0 mm"
        )

        # Stowed & deployed stance geometry checks
        assert abs(m["stowed_alpha_deg"]) < 1e-6, f"{tag} stowed alpha {m['stowed_alpha_deg']}"
        assert abs(m["stowed_footpad_tilt_deg"] - 90.0) < 1e-6, (
            f"{tag} stowed footpad tilt {m['stowed_footpad_tilt_deg']}"
        )
        assert m["max_deployed_footpad_tilt_deg"] < 0.01, (
            f"{tag} deployed footpad tilt {m['max_deployed_footpad_tilt_deg']:.4f} deg >= 0.01 deg"
        )
        assert m["stowed_top_z_m"] < p.ref_tank_h, (
            f"{tag} stowed top Z {m['stowed_top_z_m']:.3f} m >= ref_tank_h {p.ref_tank_h:.3f} m"
        )
        assert m["wide_l_brace_m"] > m["nominal_l_brace_m"] > m["steep_l_brace_m"], (
            f"{tag} non-monotonic brace length across Steep/Nominal/Wide"
        )
        assert m["wide_nozzle_clearance_m"] >= min_nozzle_clear_m, (
            f"{tag} wide nozzle clearance {m['wide_nozzle_clearance_m']*1000:.1f} mm "
            f"< {min_nozzle_clear_m*1000:.1f} mm"
        )
        assert m["steep_nozzle_clearance_m"] >= min_nozzle_clear_m, (
            f"{tag} steep nozzle clearance {m['steep_nozzle_clearance_m']*1000:.1f} mm "
            f"< {min_nozzle_clear_m*1000:.1f} mm"
        )

        if target_span_range is not None:
            lo_span, hi_span = target_span_range
            assert lo_span <= m["wide_span_m"] <= hi_span, (
                f"{tag} wide span {m['wide_span_m']:.3f} m outside target [{lo_span:.2f}, {hi_span:.2f}] m"
            )

    ref_n = 4 if 4 in per_leg else leg_counts[0]
    ref_m = per_leg[ref_n]
    return {
        "name": base_params.name,
        "part_id": base_params.part_id,
        "diameter_m": base_params.diameter,
        "leg_counts_verified": list(leg_counts),
        "per_leg_count": per_leg,
        "summary": {
            "stowed_outer_diameter_m": ref_m["stowed_outer_diameter_m"],
            "stowed_top_z_m": ref_m["stowed_top_z_m"],
            "steep_span_m": ref_m["steep_span_m"],
            "nominal_span_m": ref_m["nominal_span_m"],
            "wide_span_m": ref_m["wide_span_m"],
            "steep_belly_clearance_m": ref_m["steep_belly_clearance_m"],
            "nominal_belly_clearance_m": ref_m["nominal_belly_clearance_m"],
            "wide_belly_clearance_m": ref_m["wide_belly_clearance_m"],
            "wide_nozzle_clearance_m": ref_m["wide_nozzle_clearance_m"],
            "min_wall_clearance_m": min(m["min_wall_clearance_m"] for m in per_leg.values()),
            "min_adjacent_clevis_gap_m": min(m["adjacent_clevis_gap_m"] for m in per_leg.values()),
            "min_overall_rod_engagement_m": min(m["min_overall_rod_engagement_m"] for m in per_leg.values()),
            "min_ext_135_rod_overlap_m": min(m["ext_135_rod_overlap_m"] for m in per_leg.values()),
        },
    }


# ---------------------------------------------------------------------------
# FFmpeg 2x2 Macro Sheet Assembler (Pure Python)
# ---------------------------------------------------------------------------


def _find_font(candidates: tuple[str, ...]) -> str:
    for path in candidates:
        if Path(path).is_file():
            return path
    raise FileNotFoundError(f"No TrueType font found among: {candidates}")


def _escape_ff_path(p: Path) -> str:
    return str(p).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _run_ffmpeg(args: list[str]) -> None:
    ffmpeg = "/usr/bin/ffmpeg" if Path("/usr/bin/ffmpeg").is_file() else shutil.which("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("ffmpeg binary not found in /usr/bin/ffmpeg or PATH")
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *args]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({res.returncode}): {res.stderr.strip()}")


def assemble_2x2_macro_sheet(
    tiles: Sequence[tuple[Path, str, str]],
    out_path: str | Path,
    *,
    tile_w: int = 1200,
    tile_h: int = 800,
    header_h: int = 44,
) -> Path:
    """Overlay crisp dark title/telemetry header bars onto 4 panels and stitch a 2x2 PNG sheet.

    Each input panel (``tile_w x tile_h``, default ``1200x800``) receives a ``header_h`` top dark bar
    (keeping exact ``tile_w x tile_h`` per tile so the stitched 2x2 output is exact ``2400x1600``).
    Uses ``/usr/bin/ffmpeg`` with ``:expansion=none`` on all ``drawtext`` filters.
    """
    if len(tiles) != 4:
        raise ValueError(f"Expected 4 tiles for 2x2 macro sheet, got {len(tiles)}")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    font_bold = _find_font(FONT_BOLD_CANDIDATES)
    font_mono = _find_font(FONT_MONO_CANDIDATES)

    with tempfile.TemporaryDirectory(prefix="alr_tier_sheet_") as td:
        tmp_dir = Path(td)
        labeled: list[Path] = []
        for idx, (img_path, title, subtext) in enumerate(tiles):
            img_p = Path(img_path)
            if not img_p.is_file():
                raise FileNotFoundError(f"Missing rendered panel: {img_p}")
            title_txt = tmp_dir / f"t{idx}_title.txt"
            title_txt.write_text(title, encoding="utf-8")

            filters = [
                f"scale={tile_w}:{tile_h}:flags=lanczos",
                f"drawbox=x=0:y=0:w={tile_w}:h={header_h}:color=0x14171E:t=fill",
                f"drawbox=x=0:y={header_h}:w={tile_w}:h=1:color=0x303846:t=fill",
                (
                    f"drawtext=fontfile='{_escape_ff_path(Path(font_bold))}'"
                    f":textfile='{_escape_ff_path(title_txt)}'"
                    ":expansion=none:fontcolor=0xEEF2F7:fontsize=19:x=16:y=12"
                ),
            ]
            if subtext:
                sub_txt = tmp_dir / f"t{idx}_sub.txt"
                sub_txt.write_text(subtext, encoding="utf-8")
                filters.append(
                    f"drawtext=fontfile='{_escape_ff_path(Path(font_mono))}'"
                    f":textfile='{_escape_ff_path(sub_txt)}'"
                    ":expansion=none:fontcolor=0x94A6BA:fontsize=14:x=w-tw-16:y=15"
                )

            tile_out = tmp_dir / f"tile_{idx}_labeled.png"
            _run_ffmpeg(
                ["-i", str(img_p), "-vf", ",".join(filters), "-frames:v", "1", str(tile_out)]
            )
            labeled.append(tile_out)

        full_w = tile_w * 2
        full_h = tile_h * 2
        filter_complex = (
            "[0:v][1:v][2:v][3:v]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0[grid];"
            f"[grid]drawbox=x={tile_w - 1}:y=0:w=2:h={full_h}:color=0x303846:t=fill,"
            f"drawbox=x=0:y={tile_h - 1}:w={full_w}:h=2:color=0x303846:t=fill[out]"
        )
        _run_ffmpeg(
            [
                "-i", str(labeled[0]),
                "-i", str(labeled[1]),
                "-i", str(labeled[2]),
                "-i", str(labeled[3]),
                "-filter_complex", filter_complex,
                "-map", "[out]",
                "-frames:v", "1",
                str(out_path),
            ]
        )

    return out_path


# ---------------------------------------------------------------------------
# Blender 4.2 Collection, Finalization & Transform Helpers
# ---------------------------------------------------------------------------


def ensure_collection(name: str, parent: Any = None) -> Any:
    """Create and link a Blender collection under ``parent`` (or the active scene root)."""
    _require_blender()
    coll = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(coll)
    else:
        parent.children.link(coll)
    return coll


def move_to_collection(obj: Any, target_coll: Any) -> None:
    """Link ``obj`` exclusively to ``target_coll`` (unlinking from any previous collections)."""
    _require_blender()
    if obj is None:
        return
    for old_coll in list(obj.users_collection):
        old_coll.objects.unlink(obj)
    target_coll.objects.link(obj)


def finalize_mesh(
    name: str,
    bm: Any,
    materials: Sequence[Any],
    *,
    coll: Any = None,
    split_angle_deg: float = 34.0,
    use_edge_split: bool = True,
    subsurf_levels: int = 0,
) -> Any:
    """Finalize a BMesh into a smooth-shaded Blender 4.2 mesh object with optional EdgeSplit/Subsurf."""
    _require_blender()
    from tools.oops_parts_blender.alr_builder import _finalize_mesh

    target_coll = coll if coll is not None else bpy.context.scene.collection
    return _finalize_mesh(
        name,
        bm,
        target_coll,
        materials,
        split_angle_deg=split_angle_deg,
        use_edge_split=use_edge_split,
        subsurf_levels=subsurf_levels,
    )


def _aim_object(
    obj: Any,
    location: tuple[float, float, float],
    target: tuple[float, float, float],
) -> None:
    loc = Vector(location)
    direction = Vector(target) - loc
    obj.location = loc
    obj.rotation_mode = "XYZ"
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _iter_objs(val: Any) -> list[Any]:
    if val is None:
        return []
    if isinstance(val, (list, tuple)):
        return [o for o in val if o is not None]
    return [val]


# ---------------------------------------------------------------------------
# Scaled High-Detail Footpad Builders (All 4 Approved Variants)
# ---------------------------------------------------------------------------


def _scale_footpad_objects(
    objs: list[Any],
    p: ALRParams,
    *,
    scale_override: float | None = None,
    origin: str = "ankle",
) -> list[Any]:
    """Scale canonical ALR-25 footpad meshes cleanly in vertex space (keeping object scale 1,1,1).

    In ``origin="ankle"`` (default, matching ``AnkleGimbal`` at ``state.tip``):
      - Local ``z = 0.0`` stays pinned at the ankle ball-joint center (preserving 45-deg boot neck
        and pillow-block bearing geometry cleanly above ``z = 0``).
      - Vertices below ``z = 0`` scale in Z so the nominal flat sole lands at exact ``-p.footpad_ankle_h``.
    In ``origin="sole"``:
      - Shifts all vertices by ``+p.footpad_ankle_h`` so the flat sole sits at ``z = 0`` and the
        ankle ball-joint center sits at ``z = +p.footpad_ankle_h``.
    """
    if origin not in ("ankle", "sole"):
        raise ValueError(f"origin must be 'ankle' or 'sole', got {origin!r}")

    s = float(scale_override) if scale_override is not None else (p.footpad_radius / 0.23)
    z_ratio = p.footpad_ankle_h / (0.072 * s) if s > 1e-6 else 1.0
    adjust_z = abs(z_ratio - 1.0) > 1e-4

    for obj in objs:
        mesh = obj.data
        for v in mesh.vertices:
            vx = v.co.x * s
            vy = v.co.y * s
            vz = v.co.z * s
            if adjust_z and vz < 0.0:
                vz *= z_ratio
            if origin == "sole":
                vz += p.footpad_ankle_h
            v.co = Vector((vx, vy, vz))
        mesh.update()
    return objs


def build_scaled_footpad_1_saucer(
    p: ALRParams,
    mats: dict[str, Any],
    *,
    name: str = "Footpad_1_Saucer",
    coll: Any = None,
    scale_override: float | None = None,
    origin: str = "ankle",
) -> list[Any]:
    """Build scaled Phase 2 #1 Ribbed Saucer (64-seg spun dish, 10 tapered ribs, 6 SHCS bolts)."""
    _require_blender()
    from tools.oops_parts_blender.alr_builder import _build_footpad_1_saucer

    target_coll = coll if coll is not None else bpy.context.scene.collection
    objs = _build_footpad_1_saucer(name, ALR25_PARAMS, target_coll, mats)
    return _scale_footpad_objects(objs, p, scale_override=scale_override, origin=origin)


def build_scaled_footpad_3_octagonal(
    p: ALRParams,
    mats: dict[str, Any],
    *,
    name: str = "Footpad_3_Octagonal",
    coll: Any = None,
    scale_override: float | None = None,
    origin: str = "ankle",
) -> list[Any]:
    """Build scaled Phase 2 #3 Octagonal Dust-Boot (CNC pocketed octagon + bent Subsurf EPDM boot)."""
    _require_blender()
    from tools.oops_parts_blender.alr_builder import _build_footpad_3_octagonal

    target_coll = coll if coll is not None else bpy.context.scene.collection
    objs = _build_footpad_3_octagonal(name, ALR25_PARAMS, target_coll, mats)
    return _scale_footpad_objects(objs, p, scale_override=scale_override, origin=origin)


def build_scaled_footpad_4_trilobe(
    p: ALRParams,
    mats: dict[str, Any],
    *,
    name: str = "Footpad_4_TriLobe",
    coll: Any = None,
    scale_override: float | None = None,
    origin: str = "ankle",
) -> list[Any]:
    """Build scaled Phase 2 #4 Tri-Lobe Rocker Claw (3 articulated titanium rocker sled toes)."""
    _require_blender()
    from tools.oops_parts_blender.alr_builder import _build_footpad_4_trilobe

    target_coll = coll if coll is not None else bpy.context.scene.collection
    objs = _build_footpad_4_trilobe(name, ALR25_PARAMS, target_coll, mats)
    return _scale_footpad_objects(objs, p, scale_override=scale_override, origin=origin)


def build_scaled_footpad_6_square(
    p: ALRParams,
    mats: dict[str, Any],
    *,
    name: str = "Footpad_6_Square",
    coll: Any = None,
    scale_override: float | None = None,
    origin: str = "ankle",
) -> list[Any]:
    """Build scaled Phase 2 #6 Heavy Square Outrigger (chamfered square deck + twin I-beam webs)."""
    _require_blender()
    from tools.oops_parts_blender.alr_builder import _build_footpad_6_twinweb

    target_coll = coll if coll is not None else bpy.context.scene.collection
    objs = _build_footpad_6_twinweb(name, ALR25_PARAMS, target_coll, mats)
    return _scale_footpad_objects(objs, p, scale_override=scale_override, origin=origin)


def build_scaled_footpad(
    style: str,
    p: ALRParams,
    mats: dict[str, Any],
    scale_override: float | None = None,
    *,
    name: str | None = None,
    coll: Any = None,
    origin: str = "ankle",
) -> list[Any]:
    """Dispatch to any of the 4 scaled high-detail footpad builders by canonical name or alias."""
    canonical = normalize_footpad_style(style)
    obj_name = name if name is not None else canonical
    if canonical == "Footpad_1_Saucer":
        return build_scaled_footpad_1_saucer(
            p, mats, name=obj_name, coll=coll, scale_override=scale_override, origin=origin
        )
    if canonical == "Footpad_3_Octagonal":
        return build_scaled_footpad_3_octagonal(
            p, mats, name=obj_name, coll=coll, scale_override=scale_override, origin=origin
        )
    if canonical == "Footpad_4_TriLobe":
        return build_scaled_footpad_4_trilobe(
            p, mats, name=obj_name, coll=coll, scale_override=scale_override, origin=origin
        )
    return build_scaled_footpad_6_square(
        p, mats, name=obj_name, coll=coll, scale_override=scale_override, origin=origin
    )


# ---------------------------------------------------------------------------
# Proportional Reference Tank & Vacuum Nozzle Context Geometry
# ---------------------------------------------------------------------------


def build_ref_tank_and_nozzle(
    p: ALRParams,
    mats: dict[str, Any],
    *,
    coll: Any = None,
) -> list[Any]:
    """Build proportionally scaled reference propellant tank (R=p.r_tank) and vacuum engine bell."""
    _require_blender()
    from tools.oops_parts_blender.alr_builder import (
        _add_chamfered_cylinder,
        _add_revolved_profile,
        _finalize_mesh,
    )

    target_coll = coll if coll is not None else ensure_collection("ReferenceCraft")
    r = p.radius
    sc = p.diameter / 2.50
    h_tank = p.ref_tank_h

    # 1. Cylindrical propellant tank with flush vertical skirt down past flange_z_min
    bm_t = bmesh.new()
    m_tank = [mats["Mat_Ref_Tank"], mats["Mat_Ref_Tank_Seam"]]
    z_skirt_lo = p.flange_z_min - 0.004 * sc
    z_dome_lo = p.flange_z_min - 0.125 * sc
    dome_h = 0.22 * sc

    tank_prof: list[tuple[float, float]] = [
        (0.22 * r, z_dome_lo),
        (0.52 * r, z_dome_lo + 0.010 * sc),
        (0.82 * r, z_dome_lo + 0.045 * sc),
        (0.96 * r, p.flange_z_min - 0.036 * sc),
        (r - 0.010 * sc, p.flange_z_min - 0.012 * sc),
        (r, z_skirt_lo),
        (r, h_tank - 0.018 * sc),
        (r - 0.012 * sc, h_tank),
    ]
    for k in range(1, 9):
        u = k / 8.0
        ang = u * 0.5 * math.pi
        tank_prof.append(
            (max(0.01 * sc, (r - 0.025 * sc) * math.cos(ang)), h_tank + dome_h * math.sin(ang))
        )
    _add_revolved_profile(
        bm_t, tank_prof, segments=72, closed_loop=False, cap_bottom=True, cap_top=True, mat_idx=0
    )

    # Subtle structural panel seam bands scaled cleanly to tier
    band_half_z = max(0.0020, 0.005 * sc)
    band_out = max(0.0012, 0.003 * sc)
    for frac in (0.08, 0.48, 0.90):
        z_seam = h_tank * frac
        if z_seam <= p.flange_z_max + 0.02 * sc:
            continue
        _add_revolved_profile(
            bm_t,
            [
                (r - band_out * 0.7, z_seam - band_half_z * 1.5),
                (r + band_out, z_seam - band_half_z),
                (r + band_out, z_seam + band_half_z),
                (r - band_out * 0.7, z_seam + band_half_z * 1.5),
            ],
            segments=72,
            closed_loop=False,
            mat_idx=1,
        )

    # Lower tank-to-engine seam trim ring & upper rim lip ring
    _add_revolved_profile(
        bm_t,
        [
            (r - 0.012 * sc, z_skirt_lo - 0.004 * sc),
            (r + 0.002 * sc, z_skirt_lo),
            (r + 0.002 * sc, z_skirt_lo + 0.008 * sc),
            (r - 0.004 * sc, z_skirt_lo + 0.008 * sc),
        ],
        segments=72,
        closed_loop=True,
        mat_idx=1,
    )
    _add_revolved_profile(
        bm_t,
        [
            (r - 0.028 * sc, h_tank - 0.010 * sc),
            (r + 0.007 * sc, h_tank - 0.010 * sc),
            (r + 0.007 * sc, h_tank + 0.026 * sc),
            (r - 0.028 * sc, h_tank + 0.026 * sc),
        ],
        segments=72,
        closed_loop=True,
        mat_idx=1,
    )
    tank_obj = _finalize_mesh(f"Ref_Tank_{p.part_id}", bm_t, target_coll, m_tank)

    # 2. Proportional dark regen-cooled vacuum engine bell reaching p.ref_nozzle_z
    bm_n = bmesh.new()
    m_noz = [mats["Mat_Ref_Nozzle"], mats["Mat_Steel_Brushed"]]
    z_top = p.flange_z_min - 0.08 * sc
    z_bot = min(p.ref_nozzle_z, z_top - 0.08 * sc)
    r_throat = 0.116 * r
    r_flare = 0.168 * r
    wall_t = max(0.0035, 0.012 * sc)

    noz_prof: list[tuple[float, float]] = []
    n_s = 16
    for i in range(n_s + 1):
        u = i / float(n_s)
        z = z_top + (z_bot - z_top) * u
        r_bell = r_throat + r_flare * math.sqrt(u)
        noz_prof.append((r_bell, z))
    for i in range(n_s, -1, -1):
        u = i / float(n_s)
        z = z_top + (z_bot - z_top) * u
        r_bell = max(0.02 * r, r_throat + r_flare * math.sqrt(u) - wall_t)
        noz_prof.append((r_bell, z))
    _add_revolved_profile(bm_n, noz_prof, segments=56, closed_loop=True, mat_idx=0)

    _add_chamfered_cylinder(
        bm_n,
        0.175 * r,
        z_top - 0.06 * sc,
        z_top + 0.01 * sc,
        chamfer=max(0.0015, 0.005 * sc),
        segments=36,
        mat_idx=1,
    )
    band_r_off = max(0.0025, 0.007 * sc)
    band_z_h = max(0.0030, 0.008 * sc)
    for u_band in (0.32, 0.66, 0.94):
        zb = z_top + (z_bot - z_top) * u_band
        rb = r_throat + r_flare * math.sqrt(u_band) + band_r_off
        _add_revolved_profile(
            bm_n,
            [
                (rb - band_r_off * 1.1, zb - band_z_h * 1.2),
                (rb, zb - band_z_h),
                (rb, zb + band_z_h),
                (rb - band_r_off * 1.1, zb + band_z_h * 1.2),
            ],
            segments=56,
            closed_loop=True,
            mat_idx=1,
        )
    noz_obj = _finalize_mesh(f"Ref_Nozzle_{p.part_id}", bm_n, target_coll, m_noz)
    return [tank_obj, noz_obj]


# ---------------------------------------------------------------------------
# Generic Tier Rig Assembly & Kinematics Posing
# ---------------------------------------------------------------------------


def pose_leg_parts(
    parts: dict[str, Any],
    gimbal: Any,
    p: ALRParams,
    leg_idx: int,
    state: LegKinematics,
    *,
    local_space: bool = True,
) -> None:
    """Pose one leg's parts and ankle footpad gimbal to exact closed-form ``state`` coordinates."""
    _require_blender()
    from tools.oops_parts_blender.alr_builder import _basis_for_footpad, _basis_for_leg_frame

    az = math.radians(p.leg_azimuths_deg[leg_idx])

    if local_space:
        a_world = local_to_world(state.anchor_a, az)
        q_leg = Quaternion(_basis_for_leg_frame(state.leg_dir, state.leg_normal, az)).normalized()

        for upper_obj in _iter_objs(parts.get("upper_tube")):
            upper_obj.rotation_mode = "QUATERNION"
            upper_obj.location = Vector(a_world)
            upper_obj.rotation_quaternion = q_leg

        for mid_obj in _iter_objs(parts.get("mid_sleeve")):
            mid_obj.location = Vector((p.clevis_axis_offset, 0.0, state.s_collar))

        for rod_obj in _iter_objs(parts.get("inner_piston")):
            rod_obj.location = Vector((p.clevis_axis_offset, 0.0, state.l_main))

        for yoke_obj in _iter_objs(parts.get("ankle_yoke")):
            yoke_obj.location = Vector((p.clevis_axis_offset, 0.0, state.l_main))

        for b_loc, c_loc, o_key, i_key in (
            (state.anchor_b1, state.collar_c1, "brace1_outer", "brace1_inner"),
            (state.anchor_b2, state.collar_c2, "brace2_outer", "brace2_inner"),
        ):
            b_w = local_to_world(b_loc, az)
            c_w = local_to_world(c_loc, az)
            q_out = Quaternion(basis_to_quaternion(aim_basis_z(b_w, c_w))).normalized()
            q_in = Quaternion(basis_to_quaternion(aim_basis_z(c_w, b_w))).normalized()

            for b_out in _iter_objs(parts.get(o_key)):
                b_out.rotation_mode = "QUATERNION"
                b_out.location = Vector(b_w)
                b_out.rotation_quaternion = q_out

            for b_in in _iter_objs(parts.get(i_key)):
                b_in.rotation_mode = "QUATERNION"
                b_in.location = Vector(c_w)
                b_in.rotation_quaternion = q_in

    if gimbal is not None:
        tip_w = local_to_world(state.tip, az)
        q_pad = Quaternion(_basis_for_footpad(state.footpad_normal, az)).normalized()
        gimbal.rotation_mode = "QUATERNION"
        gimbal.location = Vector(tip_w)
        gimbal.rotation_quaternion = q_pad


def build_tier_scene(
    spec: TierSpec,
    hooks: TierGeometryHooks,
    mats: dict[str, Any],
    *,
    p: ALRParams | None = None,
    frame: float = 70.0,
    frame_style: str = "SlimFlange",
    footpad_style: str | None = None,
    show_reference: bool = True,
) -> dict[str, Any]:
    """Assemble one complete tier scene (frames, wrap-lugs, legs, scaled footpads, reference craft)."""
    _require_blender()
    params = p if p is not None else spec.params
    fp_style = normalize_footpad_style(footpad_style if footpad_style is not None else spec.default_footpad)
    sc = params.diameter / 2.50

    coll_slim = ensure_collection("SlimFlange")
    coll_compact = ensure_collection("CompactRimless")
    coll_lugs = ensure_collection("UpperWrapLugs")
    coll_legs = ensure_collection("LegAssembly")
    coll_fp = ensure_collection(fp_style)
    coll_ref = ensure_collection("ReferenceCraft")

    slim_objs = _iter_objs(hooks.build_slim_flange(params, mats))
    for obj in slim_objs:
        move_to_collection(obj, coll_slim)

    compact_objs = _iter_objs(hooks.build_compact_pads(params, mats))
    for obj in compact_objs:
        move_to_collection(obj, coll_compact)

    lug_objs = _iter_objs(hooks.build_upper_wrap_lugs(params, mats))
    for obj in lug_objs:
        move_to_collection(obj, coll_lugs)

    st_init = solve_leg(frame, params)
    legs_data: list[dict[str, Any]] = []
    for leg_idx in range(len(params.leg_azimuths_deg)):
        parts = hooks.build_leg_parts(params, leg_idx, st_init, mats)
        for key in LEG_PART_KEYS:
            for obj in _iter_objs(parts.get(key)):
                move_to_collection(obj, coll_legs)

        upper_list = _iter_objs(parts.get("upper_tube"))
        primary_upper = upper_list[0] if upper_list else None
        if hooks.leg_parts_in_local_space and primary_upper is not None:
            for child_key in ("mid_sleeve", "inner_piston", "ankle_yoke"):
                for child_obj in _iter_objs(parts.get(child_key)):
                    child_obj.parent = primary_upper

        gimbal = bpy.data.objects.new(f"{spec.key}_Leg{leg_idx}_AnkleGimbal", None)
        gimbal.empty_display_type = "PLAIN_AXES"
        gimbal.empty_display_size = max(0.015, 0.05 * sc)
        gimbal.rotation_mode = "QUATERNION"
        coll_legs.objects.link(gimbal)

        fp_objs = build_scaled_footpad(
            fp_style,
            params,
            mats,
            name=f"{spec.key}_Leg{leg_idx}_{fp_style}",
            coll=coll_fp,
            origin="ankle",
        )
        for fp_obj in fp_objs:
            fp_obj.parent = gimbal

        pose_leg_parts(
            parts,
            gimbal,
            params,
            leg_idx,
            st_init,
            local_space=hooks.leg_parts_in_local_space,
        )
        legs_data.append({"leg_idx": leg_idx, "parts": parts, "gimbal": gimbal, "footpads": fp_objs})

    ref_objs = build_ref_tank_and_nozzle(params, mats, coll=coll_ref)

    rig: dict[str, Any] = {
        "spec": spec,
        "params": params,
        "hooks": hooks,
        "materials": mats,
        "footpad_style": fp_style,
        "collections": {
            "SlimFlange": coll_slim,
            "CompactRimless": coll_compact,
            "UpperWrapLugs": coll_lugs,
            "LegAssembly": coll_legs,
            "Footpad": coll_fp,
            "ReferenceCraft": coll_ref,
        },
        "legs": legs_data,
        "reference": ref_objs,
    }
    set_tier_visibility(rig, frame_style=frame_style, show_reference=show_reference)
    return rig


def set_tier_visibility(
    rig: dict[str, Any],
    *,
    frame_style: str = "SlimFlange",
    show_reference: bool = True,
) -> None:
    """Toggle SlimFlange vs CompactRimless and ReferenceCraft visibility on a tier rig."""
    _require_blender()
    colls = rig["collections"]
    for name in ("SlimFlange", "CompactRimless"):
        c = colls.get(name)
        if c is not None:
            vis = name == frame_style
            c.hide_viewport = not vis
            c.hide_render = not vis
    c_ref = colls.get("ReferenceCraft")
    if c_ref is not None:
        c_ref.hide_viewport = not show_reference
        c_ref.hide_render = not show_reference


def pose_tier_rig(rig: dict[str, Any], frame: float) -> LegKinematics:
    """Repose every leg and footpad gimbal on ``rig`` to ``frame`` (0..100).

    If ``hooks.leg_parts_in_local_space`` is ``False``, rebuilds leg meshes cleanly at ``frame``.
    """
    _require_blender()
    p: ALRParams = rig["params"]
    hooks: TierGeometryHooks = rig["hooks"]
    st = solve_leg(frame, p)

    if hooks.leg_parts_in_local_space:
        for leg_entry in rig["legs"]:
            pose_leg_parts(
                leg_entry["parts"],
                leg_entry["gimbal"],
                p,
                leg_entry["leg_idx"],
                st,
                local_space=True,
            )
    else:
        coll_legs = rig["collections"]["LegAssembly"]
        mats = rig["materials"]
        for leg_entry in rig["legs"]:
            for key in LEG_PART_KEYS:
                for old_obj in _iter_objs(leg_entry["parts"].get(key)):
                    old_mesh = old_obj.data
                    bpy.data.objects.remove(old_obj, do_unlink=True)
                    if old_mesh is not None and old_mesh.users == 0:
                        bpy.data.meshes.remove(old_mesh)
            new_parts = hooks.build_leg_parts(p, leg_entry["leg_idx"], st, mats)
            for key in LEG_PART_KEYS:
                for obj in _iter_objs(new_parts.get(key)):
                    move_to_collection(obj, coll_legs)
            leg_entry["parts"] = new_parts
            pose_leg_parts(new_parts, leg_entry["gimbal"], p, leg_entry["leg_idx"], st, local_space=False)

    bpy.context.view_layer.update()
    return st


# ---------------------------------------------------------------------------
# Cycles CPU Studio Setup & Auto-Scaled 4-Panel Macro Renderer
# ---------------------------------------------------------------------------


def _configure_cycles(
    scene: Any,
    *,
    samples: int,
    width: int,
    height: int,
    threads: int,
) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = int(samples)
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    try:
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    except Exception:
        pass

    scene.render.threads_mode = "FIXED"
    scene.render.threads = max(1, int(threads))

    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 2
    scene.cycles.transparent_max_bounces = 2
    scene.cycles.volume_bounces = 0

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"

    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        try:
            scene.view_settings.view_transform = "Filmic"
            scene.view_settings.look = "None"
        except Exception:
            pass
    scene.view_settings.exposure = -0.50


def _setup_scaled_studio(scene: Any, p: ALRParams) -> dict[str, Any]:
    """Create dark studio world, inverse-square-scaled 3-point + macro lights, ground disc, and camera."""
    sc = p.diameter / 2.50
    e_sc = sc * sc  # Preserves identical irradiance & specular reflection brightness across all diameters
    coll_studio = ensure_collection("StudioRig")

    world = bpy.data.worlds.new(f"StudioWorld_{p.part_id}")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = (0.020, 0.023, 0.029, 1.0)
        bg.inputs["Strength"].default_value = 0.42

    def _add_area_light(
        name: str,
        loc: tuple[float, float, float],
        tgt: tuple[float, float, float],
        energy: float,
        size_x: float,
        size_y: float,
        color: tuple[float, float, float],
    ) -> Any:
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.shape = "RECTANGLE"
        ldata.energy = energy
        ldata.size = size_x
        ldata.size_y = size_y
        ldata.color = color
        lobj = bpy.data.objects.new(name, ldata)
        coll_studio.objects.link(lobj)
        _aim_object(lobj, loc, tgt)
        return lobj

    key_light = _add_area_light(
        "Studio_KeyLight",
        loc=(5.8 * sc, -5.6 * sc, 5.4 * sc),
        tgt=(0.0, 0.0, 0.35 * sc),
        energy=880.0 * e_sc,
        size_x=3.6 * sc,
        size_y=2.4 * sc,
        color=(1.0, 0.975, 0.945),
    )
    fill_light = _add_area_light(
        "Studio_FillLight",
        loc=(-6.2 * sc, -4.4 * sc, 2.3 * sc),
        tgt=(0.0, 0.0, 0.25 * sc),
        energy=240.0 * e_sc,
        size_x=4.8 * sc,
        size_y=3.2 * sc,
        color=(0.82, 0.90, 1.0),
    )
    rim_light = _add_area_light(
        "Studio_RimLight",
        loc=(-3.0 * sc, 6.4 * sc, 5.0 * sc),
        tgt=(0.0, 0.0, 0.45 * sc),
        energy=780.0 * e_sc,
        size_x=3.2 * sc,
        size_y=2.0 * sc,
        color=(0.90, 0.95, 1.0),
    )
    under_light = _add_area_light(
        "Studio_UnderFill",
        loc=(1.6 * sc, -4.4 * sc, -2.4 * sc),
        tgt=(0.0, 0.0, -0.2 * sc),
        energy=105.0 * e_sc,
        size_x=3.6 * sc,
        size_y=2.4 * sc,
        color=(0.86, 0.90, 0.96),
    )

    macro_key = _add_area_light(
        "Studio_MacroKey",
        loc=(2.0 * sc, -2.0 * sc, 1.0 * sc),
        tgt=(0.0, 0.0, 0.0),
        energy=215.0 * e_sc,
        size_x=1.6 * sc,
        size_y=1.2 * sc,
        color=(1.0, 0.98, 0.95),
    )
    macro_rim = _add_area_light(
        "Studio_MacroRim",
        loc=(-2.0 * sc, 2.0 * sc, 1.0 * sc),
        tgt=(0.0, 0.0, 0.0),
        energy=185.0 * e_sc,
        size_x=1.5 * sc,
        size_y=1.0 * sc,
        color=(0.84, 0.92, 1.0),
    )
    macro_key.hide_render = True
    macro_key.hide_viewport = True
    macro_rim.hide_render = True
    macro_rim.hide_viewport = True

    # Matte dark-charcoal studio floor disc
    disc_thick = 0.04 * sc
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=72,
        radius1=16.0 * sc,
        radius2=16.0 * sc,
        depth=disc_thick,
    )
    mesh = bpy.data.meshes.new("Studio_Ground")
    bm.to_mesh(mesh)
    bm.free()

    gmat = bpy.data.materials.new("Mat_Studio_Ground")
    gmat.use_nodes = True
    bsdf = gmat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        if "Base Color" in bsdf.inputs:
            bsdf.inputs["Base Color"].default_value = (0.032, 0.036, 0.042, 1.0)
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = 0.76
        if "Metallic" in bsdf.inputs:
            bsdf.inputs["Metallic"].default_value = 0.04
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.40
    mesh.materials.append(gmat)

    ground_obj = bpy.data.objects.new("Studio_Ground", mesh)
    coll_studio.objects.link(ground_obj)

    cam_data = bpy.data.cameras.new("Studio_Camera")
    cam_data.lens = 45.0
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.sensor_width = 36.0
    cam_data.clip_start = max(0.005, 0.02 * sc)
    cam_data.clip_end = max(50.0, 100.0 * sc)
    cam_obj = bpy.data.objects.new("Studio_Camera", cam_data)
    coll_studio.objects.link(cam_obj)
    scene.camera = cam_obj

    return {
        "camera": cam_obj,
        "ground": ground_obj,
        "ground_half_thick": 0.5 * disc_thick,
        "key": key_light,
        "fill": fill_light,
        "rim": rim_light,
        "under": under_light,
        "macro_key": macro_key,
        "macro_rim": macro_rim,
    }


def _fit_camera_distance(half_w: float, half_h: float, lens_mm: float, *, fill: float = 0.78) -> float:
    """Compute exact camera distance for a 3:2 (36x24 mm) sensor so subject fills ``fill`` of frame."""
    tan_h = 18.0 / lens_mm
    tan_v = 12.0 / lens_mm
    return max(half_w / (fill * tan_h), half_h / (fill * tan_v))


def _render_to(scene: Any, filepath: Path) -> None:
    filepath.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(filepath)
    bpy.ops.render.render(write_still=True)


def render_tier_macro_suite(
    spec: TierSpec,
    hooks: TierGeometryHooks,
    out_dir: str | Path,
    final_sheet_path: str | Path,
    *,
    samples: int = 64,
    threads: int = 4,
    panel3_mode: str = "stowed",
    save_blend: bool = True,
) -> Path:
    """Render 4 auto-framed 1200x800 Cycles CPU panels and stitch a 2400x1600 2x2 macro sheet.

    Panels:
      0 (Top-Left):     4-LEG HERO — 45° NOMINAL (FLIGHT METAL)
      1 (Top-Right):    LEG MACRO — FLIGHT METAL
      2 (Bottom-Left):  LEG MACRO — DARK THERMAL
      3 (Bottom-Right): STOWED (0%) — RADIAL FOLD (SLIM FLANGE)  [or COMPACT RIMLESS if ``panel3_mode='compact'``]
    """
    _require_blender()
    from tools.oops_parts_blender.materials_pbr import apply_finish_variant, create_pbr_materials

    t0 = time.monotonic()
    out_path = Path(out_dir)
    sheet_path = Path(final_sheet_path)
    out_path.mkdir(parents=True, exist_ok=True)
    sheet_path.parent.mkdir(parents=True, exist_ok=True)

    p = with_leg_count(spec.params, 4)
    sc = p.diameter / 2.50
    heat_z = spec.effective_heat_z_range()
    fp_canon = spec.canonical_footpad()
    fp_label = FOOTPAD_SHORT_LABELS.get(fp_canon, fp_canon)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start = 0
    scene.frame_end = 100
    scene.render.fps = 24

    mats = create_pbr_materials(
        finish="flight_metal",
        detail_scale=spec.detail_scale,
        heat_z_range=heat_z,
    )
    rig = build_tier_scene(
        spec,
        hooks,
        mats,
        p=p,
        frame=70,
        frame_style="SlimFlange",
        footpad_style=fp_canon,
        show_reference=True,
    )
    studio = _setup_scaled_studio(scene, p)
    cam = studio["camera"]
    ground = studio["ground"]
    g_half_t = studio["ground_half_thick"]
    macro_key = studio["macro_key"]
    macro_rim = studio["macro_rim"]

    _configure_cycles(scene, samples=samples, width=1200, height=800, threads=threads)

    st70 = solve_leg(70, p)
    st0 = solve_leg(0, p)
    metrics4 = verify_all_frames(p, range(0, 101))
    az0 = math.radians(p.leg_azimuths_deg[0])

    # ------------------------------------------------------------------
    # Panel 0 (Top-Left): 4-LEG HERO — 45° NOMINAL (FLIGHT METAL)
    # ------------------------------------------------------------------
    pose_tier_rig(rig, 70)
    set_tier_visibility(rig, frame_style="SlimFlange", show_reference=True)
    ground.hide_viewport = False
    ground.hide_render = False
    ground.location = Vector((0.0, 0.0, st70.footpad_sole_center[2] - g_half_t - 0.002 * sc))
    macro_key.hide_viewport = True
    macro_key.hide_render = True
    macro_rim.hide_viewport = True
    macro_rim.hide_render = True

    hero_z_min = st70.footpad_sole_center[2]
    hero_z_max = p.ref_tank_h + 0.22 * sc
    hero_h = hero_z_max - hero_z_min
    hero_r_max = 0.5 * st70.footprint_span_m + p.footpad_radius
    hero_lens = 45.0
    hero_dist = _fit_camera_distance(hero_r_max * 1.04, 0.5 * hero_h * 1.08, hero_lens, fill=0.78)
    hero_z_tgt = 0.5 * (hero_z_min + hero_z_max) + 0.045 * hero_h  # leave clean top headroom for 44px bar
    hero_az = math.radians(-77.7)
    hero_elev = math.radians(8.5)
    hero_cam_loc = (
        hero_dist * math.cos(hero_elev) * math.cos(hero_az),
        hero_dist * math.cos(hero_elev) * math.sin(hero_az),
        hero_z_tgt + hero_dist * math.sin(hero_elev),
    )
    cam.data.lens = hero_lens
    _aim_object(cam, hero_cam_loc, (0.0, 0.0, hero_z_tgt))

    if save_blend:
        blend_path = out_path / f"{spec.key}_macro.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
        print(f"[{spec.short_name}] Saved Blender scene: {blend_path}")

    p0_file = out_path / "panel_0_hero.png"
    _render_to(scene, p0_file)
    print(f"[{spec.short_name}] Rendered Panel 0 (Hero 45° Nominal): {p0_file.name}")

    # ------------------------------------------------------------------
    # Panels 1 & 2: LEG MACRO — FLIGHT METAL & DARK THERMAL
    # ------------------------------------------------------------------
    leg_z_min = st70.footpad_sole_center[2]
    leg_z_max = p.wrap_lug_h + 0.14 * sc
    leg_x_min = p.radius - 0.04 * sc
    leg_x_max = st70.tip[0] + p.footpad_radius
    leg_span_r = leg_x_max - leg_x_min
    leg_span_z = leg_z_max - leg_z_min
    brace_span_y = 2.0 * p.r_b * math.sin(math.radians(p.brace_az_deg))

    # Shift target slightly upward (+4% of leg height) for crisp top header clearance
    leg_tgt_local = (
        0.5 * (leg_x_min + leg_x_max),
        -0.02 * sc,
        0.5 * (leg_z_min + leg_z_max) + 0.04 * leg_span_z,
    )
    # 3/4 view direction matching ALR-25 Phase 2 leg macro (unit vector in leg-local space)
    dir_x, dir_y, dir_z = 0.378, -0.907, 0.183
    app_w = 0.91 * leg_span_r + 0.38 * brace_span_y
    macro_lens = 45.0
    macro_dist = _fit_camera_distance(0.5 * app_w * 1.04, 0.5 * leg_span_z * 1.08, macro_lens, fill=0.80)

    leg_cam_local = (
        leg_tgt_local[0] + dir_x * macro_dist,
        leg_tgt_local[1] + dir_y * macro_dist,
        leg_tgt_local[2] + dir_z * macro_dist,
    )
    leg_tgt_world = local_to_world(leg_tgt_local, az0)
    leg_cam_world = local_to_world(leg_cam_local, az0)

    cam.data.lens = macro_lens
    _aim_object(cam, leg_cam_world, leg_tgt_world)

    # Inverse-square-scaled macro softboxes matched to macro_dist (reference: ALR-25 dist=3.12 m)
    m_sc = macro_dist / 3.12
    macro_key.hide_viewport = False
    macro_key.hide_render = False
    macro_key.data.energy = 215.0 * (m_sc * m_sc)
    macro_key.data.size = 1.6 * m_sc
    macro_key.data.size_y = 1.2 * m_sc
    _aim_object(
        macro_key,
        local_to_world(
            (
                leg_tgt_local[0] + 0.54 * macro_dist,
                leg_tgt_local[1] - 0.52 * macro_dist,
                leg_tgt_local[2] + 0.60 * macro_dist,
            ),
            az0,
        ),
        leg_tgt_world,
    )
    macro_rim.hide_viewport = False
    macro_rim.hide_render = False
    macro_rim.data.energy = 185.0 * (m_sc * m_sc)
    macro_rim.data.size = 1.5 * m_sc
    macro_rim.data.size_y = 1.0 * m_sc
    _aim_object(
        macro_rim,
        local_to_world(
            (
                leg_tgt_local[0] + 0.18 * macro_dist,
                leg_tgt_local[1] + 0.78 * macro_dist,
                leg_tgt_local[2] + 0.45 * macro_dist,
            ),
            az0,
        ),
        leg_tgt_world,
    )

    p1_file = out_path / "panel_1_macro_flight.png"
    _render_to(scene, p1_file)
    print(f"[{spec.short_name}] Rendered Panel 1 (Leg Macro Flight Metal): {p1_file.name}")

    apply_finish_variant("dark_thermal", mats, detail_scale=spec.detail_scale, heat_z_range=heat_z)
    p2_file = out_path / "panel_2_macro_dark.png"
    _render_to(scene, p2_file)
    print(f"[{spec.short_name}] Rendered Panel 2 (Leg Macro Dark Thermal): {p2_file.name}")

    # Restore Flight Metal for Panel 3
    apply_finish_variant("flight_metal", mats, detail_scale=spec.detail_scale, heat_z_range=heat_z)

    # ------------------------------------------------------------------
    # Panel 3 (Bottom-Right): STOWED (0%) — RADIAL FOLD (or COMPACT RIMLESS)
    # ------------------------------------------------------------------
    if panel3_mode == "compact":
        pose_tier_rig(rig, 70)
        set_tier_visibility(rig, frame_style="CompactRimless", show_reference=True)
        ground.hide_viewport = False
        ground.hide_render = False
        ground.location = Vector((0.0, 0.0, st70.footpad_sole_center[2] - g_half_t - 0.002 * sc))

        c_tgt = local_to_world((p.radius * 0.98, 0.21 * sc, 0.06 * sc + 0.02 * sc), az0)
        c_cam = local_to_world((p.radius + 0.92 * sc, 0.76 * sc, 0.06 * sc), az0)
        cam.data.lens = 50.0
        _aim_object(cam, c_cam, c_tgt)

        macro_key.data.energy = 76.0 * (sc * sc)
        macro_key.data.size = 1.0 * sc
        macro_key.data.size_y = 0.7 * sc
        _aim_object(macro_key, local_to_world((p.radius + 1.15 * sc, 1.25 * sc, 0.90 * sc), az0), c_tgt)
        macro_rim.data.energy = 60.0 * (sc * sc)
        macro_rim.data.size = 0.9 * sc
        macro_rim.data.size_y = 0.6 * sc
        _aim_object(macro_rim, local_to_world((p.radius + 0.80 * sc, -0.75 * sc, -0.25 * sc), az0), c_tgt)

        p3_file = out_path / "panel_3_compact.png"
        p3_title = "COMPACT RIMLESS — FLUSH CURVED TANK PADS"
        p3_sub = f"R={p.radius:.3f}m FLUSH FIT | 0.0mm GAP | {spec.bulkhead_profile.upper()}"
    else:
        pose_tier_rig(rig, 0)
        set_tier_visibility(rig, frame_style="SlimFlange", show_reference=True)
        ground.hide_viewport = True
        ground.hide_render = True
        macro_key.hide_viewport = True
        macro_key.hide_render = True
        macro_rim.hide_viewport = True
        macro_rim.hide_render = True

        stow_z_min = min(p.flange_z_min - 0.10 * sc, p.ref_nozzle_z)
        stow_z_max = max(st0.tip[2] + p.footpad_radius + 0.08 * sc, p.ref_tank_h * 0.92)
        stow_h = stow_z_max - stow_z_min
        stow_r = metrics4["stowed_outer_radius_m"] * 1.08
        stow_lens = 48.0
        stow_dist = _fit_camera_distance(stow_r, 0.5 * stow_h * 1.08, stow_lens, fill=0.78)
        stow_z_tgt = 0.5 * (stow_z_min + stow_z_max) + 0.045 * stow_h
        stow_az = math.radians(-68.0)
        stow_elev = math.radians(11.0)
        stow_cam = (
            stow_dist * math.cos(stow_elev) * math.cos(stow_az),
            stow_dist * math.cos(stow_elev) * math.sin(stow_az),
            stow_z_tgt + stow_dist * math.sin(stow_elev),
        )
        cam.data.lens = stow_lens
        _aim_object(cam, stow_cam, (0.0, 0.0, stow_z_tgt))

        p3_file = out_path / "panel_3_stowed.png"
        p3_title = "STOWED (0%) — RADIAL FOLD (SLIM FLANGE)"
        p3_sub = (
            f"OD {metrics4['stowed_outer_diameter_m']:.2f}m | "
            f"TOP Z {metrics4['stowed_top_z_m']:.2f}m | "
            f"WALL +{metrics4['min_wall_clearance_m']*1000:.0f}mm"
        )

    _render_to(scene, p3_file)
    print(f"[{spec.short_name}] Rendered Panel 3 ({panel3_mode}): {p3_file.name}")

    # ------------------------------------------------------------------
    # Assemble 2400x1600 2x2 Macro Sheet & Write Manifest
    # ------------------------------------------------------------------
    tiles = [
        (
            p0_file,
            f"{spec.short_name.upper()} — 4-LEG HERO (45° NOMINAL)",
            f"D={p.diameter:.4g}m | SPAN {st70.footprint_span_m:.2f}m | {fp_label}",
        ),
        (
            p1_file,
            "LEG MACRO — FLIGHT METAL (DEFAULT)",
            f"{spec.subtitle}",
        ),
        (
            p2_file,
            "LEG MACRO — DARK THERMAL (VARIANT)",
            f"B9PARTSWITCH | ANODIZED CHARCOAL | {spec.tech_required}",
        ),
        (
            p3_file,
            p3_title,
            p3_sub,
        ),
    ]
    assemble_2x2_macro_sheet(tiles, sheet_path, tile_w=1200, tile_h=800, header_h=44)

    manifest = {
        "key": spec.key,
        "part_id": spec.part_id,
        "short_name": spec.short_name,
        "vab_title": spec.vab_title,
        "diameter_m": p.diameter,
        "detail_scale": spec.detail_scale,
        "default_footpad": fp_canon,
        "samples": samples,
        "threads": threads,
        "final_sheet": str(sheet_path),
        "metrics_4leg": metrics4,
        "panels": [
            {"file": t[0].name, "title": t[1], "subtext": t[2]} for t in tiles
        ],
    }
    (out_path / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    elapsed = time.monotonic() - t0
    print(f"[{spec.short_name}] Complete in {elapsed:.1f}s -> {sheet_path}")
    return sheet_path
