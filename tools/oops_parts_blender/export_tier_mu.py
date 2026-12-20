#!/usr/bin/env python3
"""Generalized Phase 4 multi-tier KSP `.mu` + Cycles PBR UV-bake + `.cfg` export pipeline.

Supports all four new ALR diameter tiers (`alr06`, `alr12`, `alr18`, `alr37`) while leaving
`export_alr_mu.py` and the qualified `ALR-25 'InSight'` (`oops-alr-250`) bundle completely untouched.

Staged KSP outputs (colocated in ``tools/oops_parts_blender/out/OOPS_Parts/Parts/ALR/``):
    - ``oops-alr-0625.mu``, ``oops-alr-0625.cfg``, ``alr06_{flight_metal,dark_thermal}_DIFF.png``, ``alr06_NRM.png``
    - ``oops-alr-125.mu``,  ``oops-alr-125.cfg``,  ``alr12_{flight_metal,dark_thermal}_DIFF.png``, ``alr12_NRM.png``
    - ``oops-alr-1875.mu``, ``oops-alr-1875.cfg``, ``alr18_{flight_metal,dark_thermal}_DIFF.png``, ``alr18_NRM.png``
    - ``oops-alr-375.mu``,  ``oops-alr-375.cfg``,  ``alr37_{flight_metal,dark_thermal}_DIFF.png``, ``alr37_NRM.png``

Debug inspection artifacts (per tier in ``tools/oops_parts_blender/out/tier_<key>/``):
    - ``<key>_export.blend``
    - ``<key>_baked_preview.png`` (1024x1024 2x2: Flight Metal | Dark Thermal / Smoothness | Normal)

Usage:
  Offline `.cfg` and tier table validation (pure Python, zero `bpy` dependency):
      .venv/bin/python tools/oops_parts_blender/export_tier_mu.py --dry-run-cfg --tier all

  Headless Blender 4.2 LTS export for one tier (safe to run all 4 tiers in parallel):
      /home/schau/.local/bin/blender --background --python-exit-code 1 \\
          --python tools/oops_parts_blender/export_tier_mu.py -- --tier alr06 --threads 4
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass, replace
import math
from pathlib import Path
import sys
import time
from typing import Any, Iterator, Sequence

_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tools.oops_parts_blender.kinematics import (  # noqa: E402
    ALR25_PARAMS,
    ALRParams,
    aim_basis_z,
    basis_to_quaternion,
    local_to_world,
    solve_leg,
    with_leg_count,
)
from tools.oops_parts_blender.tiers import alr06, alr12, alr18, alr37  # noqa: E402
from tools.oops_parts_blender.tiers.common import (  # noqa: E402
    HAS_BLENDER,
    TierGeometryHooks,
    TierSpec,
)

if HAS_BLENDER:
    import addon_utils  # type: ignore[import-not-found]
    import bmesh  # type: ignore[import-not-found]
    import bpy  # type: ignore[import-not-found]
    from mathutils import Matrix, Quaternion, Vector  # type: ignore[import-not-found]
    from mathutils.kdtree import KDTree  # type: ignore[import-not-found]
    import numpy as np
else:  # pragma: no cover - pure-Python offline --dry-run-cfg mode
    addon_utils = None  # type: ignore[assignment]
    bmesh = None  # type: ignore[assignment]
    bpy = None  # type: ignore[assignment]
    Matrix = None  # type: ignore[assignment]
    Quaternion = None  # type: ignore[assignment]
    Vector = None  # type: ignore[assignment]
    KDTree = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]


OUT_DIR = _ROOT / "tools" / "oops_parts_blender" / "out"
STAGE_ROOT = OUT_DIR / "OOPS_Parts"
PARTS_DIR = STAGE_ROOT / "Parts" / "ALR"

TEX_SIZE = 2048
BAKE_MARGIN = 16
ANIM_CLIP_NAME = "ALR_Deploy"
ANIM_FPS = 25
ANIM_FRAME_END = 100
ANIM_FRAME_STEP = 2  # Samples 0, 2, ..., 100 (hits 0, 40, 70, 100 exactly)


# ---------------------------------------------------------------------------
# Tier Export Configuration Table (Pure Python)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TierExportConfig:
    """Export, collider, and `.cfg` metadata for one ALR tier."""

    key: str
    module: Any
    spec: TierSpec
    node_size: int
    breaking_force: int
    breaking_torque: int
    base_duration_sec: float
    leg_collider_radius: float
    tags: str
    slim_flange_summary: str
    slim_flange_detail: str
    flight_metal_detail: str
    dark_thermal_detail: str

    @property
    def prefix(self) -> str:
        return self.key.upper()

    @property
    def root_name(self) -> str:
        return f"{self.prefix}_Root"

    @property
    def model_name(self) -> str:
        return f"{self.prefix}_Model"

    @property
    def mat_name(self) -> str:
        return f"{self.prefix}_Mat"

    @property
    def mu_path(self) -> Path:
        return PARTS_DIR / f"{self.spec.part_id}.mu"

    @property
    def cfg_path(self) -> Path:
        return PARTS_DIR / f"{self.spec.part_id}.cfg"

    @property
    def diff_flight_stem(self) -> str:
        return f"{self.key}_flight_metal_DIFF"

    @property
    def diff_dark_stem(self) -> str:
        return f"{self.key}_dark_thermal_DIFF"

    @property
    def nrm_stem(self) -> str:
        return f"{self.key}_NRM"

    @property
    def diff_flight_path(self) -> Path:
        return PARTS_DIR / f"{self.diff_flight_stem}.png"

    @property
    def diff_dark_path(self) -> Path:
        return PARTS_DIR / f"{self.diff_dark_stem}.png"

    @property
    def nrm_path(self) -> Path:
        return PARTS_DIR / f"{self.nrm_stem}.png"

    @property
    def debug_dir(self) -> Path:
        return OUT_DIR / f"tier_{self.key}"

    @property
    def blend_path(self) -> Path:
        return self.debug_dir / f"{self.key}_export.blend"

    @property
    def preview_path(self) -> Path:
        return self.debug_dir / f"{self.key}_baked_preview.png"


TIER_ORDER: tuple[str, ...] = ("alr06", "alr12", "alr18", "alr37")

TIER_CONFIGS: dict[str, TierExportConfig] = {
    "alr06": TierExportConfig(
        key="alr06",
        module=alr06,
        spec=alr06.ALR06_SPEC,
        node_size=0,
        breaking_force=100,
        breaking_torque=100,
        base_duration_sec=3.0,
        leg_collider_radius=0.018,
        tags="oops alr surveyor 0625 micro probe landing leg ring gear tripod quad hex lander mun minmus duna",
        slim_flange_summary="Wafer-thin CNC precision rim",
        slim_flange_detail=(
            "A 42 mm milled precision collar with underside lightening pockets and micro-fasteners, "
            "built so probe engineers can finally retire spring-loaded toothpicks."
        ),
        flight_metal_detail=(
            "Bare machined titanium and 7075 aluminum metalwork. Reflects sunlight cleanly and "
            "hides minor scorch marks from optimistic staging."
        ),
        dark_thermal_detail=(
            "Hard-anodized charcoal-graphite probe hardware for thermal control, crisp orbital "
            "silhouettes, and probes that want to look serious next to their relay dishes."
        ),
    ),
    "alr12": TierExportConfig(
        key="alr12",
        module=alr12,
        spec=alr12.ALR12_SPEC,
        node_size=1,
        breaking_force=150,
        breaking_torque=150,
        base_duration_sec=3.5,
        leg_collider_radius=0.038,
        tags="oops alr viking 125 probe landing leg ring gear tripod quad hex lander mun minmus duna",
        slim_flange_summary="CNC-ribbed low-profile structural ring",
        slim_flange_detail=(
            "A 72 mm CNC-ribbed 7075 collar with perimeter lightening cutouts and hollow engine bore, "
            "mostly so the machinists could show off."
        ),
        flight_metal_detail=(
            "Brushed satin titanium and 7075 aluminum with crinkled gold Kapton bands. Reflects "
            "sunlight cleanly and hides minor scorch marks from optimistic staging."
        ),
        dark_thermal_detail=(
            "Glossy stealth-anodized dark hardware with gold Kapton wraps for thermal control, "
            "dramatic Munar silhouettes, and crews who insist everything match the heatshield."
        ),
    ),
    "alr18": TierExportConfig(
        key="alr18",
        module=alr18,
        spec=alr18.ALR18_SPEC,
        node_size=1,
        breaking_force=180,
        breaking_torque=180,
        base_duration_sec=3.8,
        leg_collider_radius=0.052,
        tags="oops alr phoenix 1875 medium landing leg ring gear tripod quad hex lander mun minmus duna",
        slim_flange_summary="Heavy-walled bolted structural collar",
        slim_flange_detail=(
            "A stepped 95 mm bolted collar with perimeter clevis boss plates and underside weight-relief "
            "bays, giving the 1.875 m class the bespoke hardware it always deserved."
        ),
        flight_metal_detail=(
            "Bare aerospace metalwork with stainless dust bellows and gold Kapton accents. Reflects "
            "sunlight cleanly and hides minor scorch marks from optimistic staging."
        ),
        dark_thermal_detail=(
            "Glossy stealth-anodized dark hardware with black-chrome bellows for thermal control, "
            "dramatic Duna silhouettes, and crews who insist everything match the heatshield."
        ),
    ),
    "alr37": TierExportConfig(
        key="alr37",
        module=alr37,
        spec=alr37.ALR37_SPEC,
        node_size=3,
        breaking_force=300,
        breaking_torque=300,
        base_duration_sec=4.8,
        leg_collider_radius=0.115,
        tags="oops alr intrepid 375 heavy twin base landing leg ring gear tripod quad hex lander duna eve tylo",
        slim_flange_summary="Double-flanged 24-bay isogrid space-frame ring",
        slim_flange_detail=(
            "A double-flanged 24-bay hollow isogrid space-frame collar milled to survive a 60-ton "
            "touchdown while leaving the central engine bore wide open for vacuum giants."
        ),
        flight_metal_detail=(
            "Brushed satin titanium and 7075 aluminum with twin corrugated stainless bellows and "
            "amber-gold Kapton bands. Built to look unbothered under an entire outpost."
        ),
        dark_thermal_detail=(
            "Glossy stealth-anodized charcoal isogrid hardware with twin black-chrome pistons for "
            "thermal control, dramatic expedition silhouettes, and intimidating neighboring boulders."
        ),
    ),
}


# ---------------------------------------------------------------------------
# Pure-Python `.cfg` Generator
# ---------------------------------------------------------------------------


def _fmt_mass(val: float) -> str:
    """Format a KSP `.cfg` mass value cleanly (no trailing zeros, no '-0.0')."""
    if abs(val) < 1e-6:
        return "0.0"
    s = f"{val:.3f}".rstrip("0").rstrip(".")
    return s if "." in s else f"{s}.0"


def _fmt_mass_delta(val: float) -> str:
    """Format a signed mass delta for B9PartSwitch summary text."""
    sign = "+" if val > 0 else "-"
    mag = abs(val)
    s = f"{mag:.3f}".rstrip("0").rstrip(".")
    return f"{sign}{s} t"


def _fmt_node_z(val: float) -> str:
    s = f"{val:.4f}".rstrip("0").rstrip(".")
    return s if "." in s else f"{s}.0"


def _round_cost(val: float) -> int:
    return int(round(val / 10.0) * 10)


def _clean_cfg_text(text: str) -> str:
    return " ".join(text.replace("—", " - ").split())


def render_part_cfg(cfg: TierExportConfig) -> str:
    """Generate the complete KSP `PART { ... }` `.cfg` string for one ALR tier."""
    spec = cfg.spec
    p = spec.params
    seam_half = abs(p.flange_z_min)
    seam_mm = int(round(2.0 * seam_half * 1000.0))

    m_3leg = round(-0.19 * spec.mass, 3)
    c_3leg = _round_cost(-0.19 * spec.cost)
    m_6leg = round(0.40 * spec.mass, 3)
    c_6leg = _round_cost(0.40 * spec.cost)
    m_compact = round(-0.14 * spec.mass, 3)
    c_compact = _round_cost(-0.10 * spec.cost)

    default_fp = spec.canonical_footpad()
    is_sq_default = default_fp == "Footpad_6_Square"
    m_heavy_sq = 0.0 if is_sq_default else round(0.10 * spec.mass, 3)
    c_heavy_sq = 0 if is_sq_default else _round_cost(0.08 * spec.cost)

    saucer_prio = "\n            defaultSubtypePriority = 10" if default_fp == "Footpad_1_Saucer" else ""
    oct_prio = "\n            defaultSubtypePriority = 10" if default_fp == "Footpad_3_Octagonal" else ""
    tri_prio = "\n            defaultSubtypePriority = 10" if default_fp == "Footpad_4_TriLobe" else ""
    sq_prio = "\n            defaultSubtypePriority = 10" if is_sq_default else ""

    if is_sq_default:
        sq_summary = "Twin-webbed expedition outrigger (standard)"
        sq_mass_lines = ""
    else:
        sq_summary = f"Twin-webbed expedition outrigger ({_fmt_mass_delta(m_heavy_sq)})"
        sq_mass_lines = (
            f"\n            addedMass = {_fmt_mass(m_heavy_sq)}"
            f"\n            addedCost = {c_heavy_sq}"
        )

    crash_tol = int(round(spec.crash_tolerance))
    desc = _clean_cfg_text(spec.description)

    return f"""// OOPS Aerospace - {spec.vab_title} ({p.diameter:.4g} m)
// Rigid-collider articulated landing ring with 3/4/6-leg symmetry, Slim Flange / Compact Rimless
// wrap-collar frames, four selectable footpads, and continuous 30-60 deg stance control.

PART
{{
    name = {spec.part_id}
    module = Part
    author = OOPS Aerospace

    MODEL
    {{
        model = OOPS_Parts/Parts/ALR/{spec.part_id}
    }}
    scale = 1.0
    rescaleFactor = 1.0

    // Stack-node wrap-collar seam (adds only {seam_mm} mm stack height; upper wrap-lugs hug tank above)
    node_stack_top = 0.0, {_fmt_node_z(seam_half)}, 0.0, 0.0, 1.0, 0.0, {cfg.node_size}
    node_stack_bottom = 0.0, {_fmt_node_z(-seam_half)}, 0.0, 0.0, -1.0, 0.0, {cfg.node_size}

    // attachment rules: stack, srfAttach, allowStack, allowSrfAttach, allowCollision
    attachRules = 1,0,1,1,0

    TechRequired = {spec.tech_required}
    entryCost = {spec.entry_cost}
    cost = {spec.cost}
    category = Ground
    subcategory = 0
    title = {spec.vab_title}
    manufacturer = OOPS Aerospace
    description = {desc}

    mass = {_fmt_mass(spec.mass)}
    dragModelType = default
    maximum_drag = 0.2
    minimum_drag = 0.2
    angularDrag = 2
    crashTolerance = {crash_tol}
    maxTemp = 2000
    breakingForce = {cfg.breaking_force}
    breakingTorque = {cfg.breaking_torque}
    bulkheadProfiles = {spec.bulkhead_profile}
    tags = {cfg.tags}

    VABORGANIZER
    {{
        organizerSubcategory = legs
    }}

    MODULE
    {{
        name = ModuleOOPSArticulatedLeg
        animationName = {ANIM_CLIP_NAME}
        targetSplayDeg = 45
        minSplayDeg = 30
        maxSplayDeg = 60
        splayMinNorm = 0.40
        splayMaxNorm = 1.00
        baseDurationSec = {cfg.base_duration_sec:.1f}
        maxStrokeMeters = {p.max_stroke_m:.2f}
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = legCount
        switcherDescription = Leg Count
        affectDragCubes = false

        SUBTYPE
        {{
            name = 3Leg
            title = 3-Leg Tripod
            descriptionSummary = 120-deg tripod stance ({_fmt_mass_delta(m_3leg)})
            descriptionDetail = Three legs mathematically cannot wobble on uneven ground. Flight Directors still squint nervously until the engine shuts down.
            transform = Legs_3x
            addedMass = {_fmt_mass(m_3leg)}
            addedCost = {c_3leg}
            primaryColor = #7a838e
            secondaryColor = #48505a
        }}
        SUBTYPE
        {{
            name = 4Leg
            title = 4-Leg Standard
            defaultSubtypePriority = 10
            descriptionSummary = 90-deg standard quad stance
            descriptionDetail = The sensible default for crews who enjoy waking up with the hatch still pointing at the sky.
            transform = Legs_4x
            addedMass = 0.0
            addedCost = 0
            primaryColor = #9aa4b0
            secondaryColor = #555f6b
        }}
        SUBTYPE
        {{
            name = 6Leg
            title = 6-Leg Heavy
            descriptionSummary = 60-deg heavy hex stance ({_fmt_mass_delta(m_6leg)})
            descriptionDetail = Six points of contact for heavy descent stages, steep crater walls, and pilots whose idea of a gentle touchdown is {crash_tol - 0.1:.1f} m/s.
            transform = Legs_6x
            addedMass = {_fmt_mass(m_6leg)}
            addedCost = {c_6leg}
            primaryColor = #c2cbd6
            secondaryColor = #5c6673
        }}
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = frameStyle
        switcherDescription = Frame Style
        affectDragCubes = false

        SUBTYPE
        {{
            name = SlimFlange
            title = Slim Flange
            defaultSubtypePriority = 10
            descriptionSummary = {cfg.slim_flange_summary}
            descriptionDetail = {cfg.slim_flange_detail}
            transform = Frame_SlimFlange
            transform = SlimFlange_Clevises
            addedMass = 0.0
            addedCost = 0
            primaryColor = #b8c0c8
            secondaryColor = #555d66
        }}
        SUBTYPE
        {{
            name = CompactRimless
            title = Compact Rimless
            descriptionSummary = Flush curved tank brackets ({_fmt_mass_delta(m_compact)})
            descriptionDetail = Leaves the entire ring back at the VAB and bolts curved CNC pads straight onto the tank seam. Mass engineers wept with joy.
            transform = CompactRimless_Pads
            addedMass = {_fmt_mass(m_compact)}
            addedCost = {c_compact}
            primaryColor = #6c7580
            secondaryColor = #383e46
        }}
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = footpadStyle
        switcherDescription = Footpad
        affectDragCubes = false

        SUBTYPE
        {{
            name = RibbedSaucer
            title = Ribbed Saucer{saucer_prio}
            descriptionSummary = Classic spun aluminum dish
            descriptionDetail = Ten radial ribs and an upturned ski lip. Doubles as an emergency sled if horizontal velocity was not quite zero.
            transform = Footpad_1_Saucer
            primaryColor = #c4ccd4
            secondaryColor = #6d7680
        }}
        SUBTYPE
        {{
            name = OctagonalBoot
            title = Octagonal Dust-Boot{oct_prio}
            descriptionSummary = Octagon pad with EPDM dust gaiter
            descriptionDetail = Keeps abrasive Duna regolith out of the ankle bearings and looks suspiciously tactical in press photos.
            transform = Footpad_3_Octagonal
            primaryColor = #9aa3ad
            secondaryColor = #25282e
        }}
        SUBTYPE
        {{
            name = TriLobeRocker
            title = Tri-Lobe Rocker{tri_prio}
            descriptionSummary = Articulated 3-toe titanium claw
            descriptionDetail = Grips jagged basalt and suspiciously lumpy crater floors without pitching the whole lander onto its solar panels.
            transform = Footpad_4_TriLobe
            primaryColor = #8a94a0
            secondaryColor = #4e5660
        }}
        SUBTYPE
        {{
            name = HeavySquare
            title = Heavy Square Outrigger{sq_prio}
            descriptionSummary = {sq_summary}
            descriptionDetail = Overbuilt chamfered square pads with twin I-beam gussets, rated for parking an entire outpost where no road was ever planned.
            transform = Footpad_6_Square{sq_mass_lines}
            primaryColor = #78828e
            secondaryColor = #3a4048
        }}
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = finish
        switcherDescription = Finish
        affectDragCubes = false

        SUBTYPE
        {{
            name = FlightMetal
            title = Flight Metal
            defaultSubtypePriority = 10
            descriptionSummary = Brushed satin titanium and 7075 aluminum
            descriptionDetail = {cfg.flight_metal_detail}
            primaryColor = #c0c8d2
            secondaryColor = #c89428
            TEXTURE
            {{
                texture = OOPS_Parts/Parts/ALR/{cfg.diff_flight_stem}
                currentTexture = {cfg.diff_flight_stem}
                baseTransform = {cfg.model_name}
                shaderProperty = _MainTex
            }}
        }}
        SUBTYPE
        {{
            name = DarkThermal
            title = Dark Thermal
            descriptionSummary = Hard-anodized charcoal-graphite finish
            descriptionDetail = {cfg.dark_thermal_detail}
            primaryColor = #2b3038
            secondaryColor = #b88422
            TEXTURE
            {{
                texture = OOPS_Parts/Parts/ALR/{cfg.diff_dark_stem}
                currentTexture = {cfg.diff_flight_stem}
                baseTransform = {cfg.model_name}
                shaderProperty = _MainTex
            }}
        }}
    }}
}}
"""


def _validate_cfg_string(cfg: TierExportConfig, text: str) -> None:
    """Assert structural & naming invariants on a rendered KSP `.cfg`."""
    assert text.count("{") == text.count("}"), f"{cfg.key}: unbalanced braces in .cfg"
    for needle in (
        f"name = {cfg.spec.part_id}",
        f"model = OOPS_Parts/Parts/ALR/{cfg.spec.part_id}",
        f"title = {cfg.spec.vab_title}",
        f"TechRequired = {cfg.spec.tech_required}",
        f"bulkheadProfiles = {cfg.spec.bulkhead_profile}",
        "organizerSubcategory = legs",
        "name = ModuleOOPSArticulatedLeg",
        f"animationName = {ANIM_CLIP_NAME}",
        f"maxStrokeMeters = {cfg.spec.params.max_stroke_m:.2f}",
        f"baseTransform = {cfg.model_name}",
        f"currentTexture = {cfg.diff_flight_stem}",
        f"texture = OOPS_Parts/Parts/ALR/{cfg.diff_flight_stem}",
        f"texture = OOPS_Parts/Parts/ALR/{cfg.diff_dark_stem}",
        "transform = Legs_3x",
        "transform = Legs_4x",
        "transform = Legs_6x",
        "transform = Frame_SlimFlange",
        "transform = SlimFlange_Clevises",
        "transform = CompactRimless_Pads",
        "transform = Footpad_1_Saucer",
        "transform = Footpad_3_Octagonal",
        "transform = Footpad_4_TriLobe",
        "transform = Footpad_6_Square",
    ):
        assert needle in text, f"{cfg.key}: missing expected .cfg line {needle!r}"


# ---------------------------------------------------------------------------
# Blender-Only Scoped Game-LOD Builder Wrapper & Prototype Extraction
# ---------------------------------------------------------------------------


def _require_blender() -> None:
    if not HAS_BLENDER:
        raise RuntimeError(
            "This operation requires Blender 4.2 LTS (use --dry-run-cfg under .venv/bin/python)."
        )


@contextmanager
def _game_lod_builders(tier_module: Any) -> Iterator[None]:
    """Temporarily wrap `alr_builder` primitives to clean game-LOD segment budgets during export.

    Preserves 100% of every tier's exact silhouette, dimensions, material assignments, bellows
    crest/trough radii, and hex-nut shapes while keeping exported `.mu` sizes lean (~10-22 MB)
    across all 3x/4x/6x leg instances. Leaves tier source files untouched for high-res macro renders.
    """
    from tools.oops_parts_blender import alr_builder

    orig_revolve = alr_builder._add_revolved_profile
    orig_chamfer = alr_builder._add_chamfered_cylinder
    orig_cyl = alr_builder._add_cylinder
    orig_sphere = alr_builder._add_sphere
    orig_box = alr_builder._add_box
    orig_extrude = alr_builder._add_extruded_xz_polygon
    orig_curved = alr_builder._add_curved_plate
    orig_sbolt = alr_builder._add_socket_bolt
    orig_rbolt = alr_builder._add_radial_socket_bolt
    orig_bscrews = alr_builder._add_barrel_socket_screws
    orig_clevis = alr_builder._add_clevis_lug_at

    def lod_revolve(bm: Any, profile_rz: Sequence[tuple[float, float]], segments: int = 48, **kw: Any) -> None:
        prof = profile_rz
        if len(prof) >= 50 and (len(prof) - 3) % 3 == 0:
            # 6-sample/rib corrugated bellows -> exact 2-sample/rib (hits every trough & crest cleanly)
            inner = prof[1:-1]
            prof = [prof[0], *inner[::3], prof[-1]]
            segs = min(segments, 16)
        elif segments >= 72:
            # Full 360-deg structural ring profile
            segs = 48
        else:
            segs = min(segments, 20)
        return orig_revolve(bm, prof, segments=segs, **kw)

    def lod_chamfer(bm: Any, radius: float, z0: float, z1: float, chamfer: float = 0.004, **kw: Any) -> None:
        segs = kw.get("segments", 32)
        if segs != 6:  # Preserve 6-sided hex jam nuts!
            kw["segments"] = min(segs, 18)
        return orig_chamfer(bm, radius, z0, z1, chamfer=chamfer, **kw)

    def lod_cyl(bm: Any, r1: float, r2: float, z0: float, z1: float, **kw: Any) -> None:
        segs = kw.get("segments", 24)
        if segs != 6:
            kw["segments"] = min(segs, 16)
        return orig_cyl(bm, r1, r2, z0, z1, **kw)

    def lod_sphere(bm: Any, radius: float, center: tuple[float, float, float] = (0.0, 0.0, 0.0), **kw: Any) -> None:
        kw["u_segments"] = min(kw.get("u_segments", 28), 14)
        kw["v_segments"] = min(kw.get("v_segments", 18), 10)
        return orig_sphere(bm, radius, center, **kw)

    def lod_box(bm: Any, *args: Any, **kw: Any) -> None:
        if "bevel_segments" in kw:
            kw["bevel_segments"] = min(kw["bevel_segments"], 1)
        return orig_box(bm, *args, **kw)

    def lod_extrude(bm: Any, *args: Any, **kw: Any) -> None:
        if "bevel_segments" in kw:
            kw["bevel_segments"] = min(kw["bevel_segments"], 1)
        return orig_extrude(bm, *args, **kw)

    def lod_curved(bm: Any, *args: Any, **kw: Any) -> None:
        if "arc_segments" in kw:
            kw["arc_segments"] = min(kw["arc_segments"], 8)
        else:
            kw["arc_segments"] = 8
        return orig_curved(bm, *args, **kw)

    def lod_sbolt(*args: Any, **kw: Any) -> None:
        kw.setdefault("game_lod", True)
        return orig_sbolt(*args, **kw)

    def lod_rbolt(*args: Any, **kw: Any) -> None:
        kw.setdefault("game_lod", True)
        return orig_rbolt(*args, **kw)

    def lod_bscrews(*args: Any, **kw: Any) -> None:
        kw.setdefault("game_lod", True)
        return orig_bscrews(*args, **kw)

    def lod_clevis(*args: Any, **kw: Any) -> None:
        kw.setdefault("game_lod", True)
        return orig_clevis(*args, **kw)

    patches = {
        "_add_revolved_profile": lod_revolve,
        "_add_chamfered_cylinder": lod_chamfer,
        "_add_cylinder": lod_cyl,
        "_add_sphere": lod_sphere,
        "_add_box": lod_box,
        "_add_extruded_xz_polygon": lod_extrude,
        "_add_curved_plate": lod_curved,
        "_add_socket_bolt": lod_sbolt,
        "_add_radial_socket_bolt": lod_rbolt,
        "_add_barrel_socket_screws": lod_bscrews,
        "_add_clevis_lug_at": lod_clevis,
    }
    saved_ab: dict[str, Any] = {}
    saved_tier: dict[str, Any] = {}
    try:
        for attr, fn in patches.items():
            saved_ab[attr] = getattr(alr_builder, attr)
            setattr(alr_builder, attr, fn)
            if hasattr(tier_module, attr):
                saved_tier[attr] = getattr(tier_module, attr)
                setattr(tier_module, attr, fn)
        yield
    finally:
        for attr, orig in saved_ab.items():
            setattr(alr_builder, attr, orig)
        for attr, orig in saved_tier.items():
            setattr(tier_module, attr, orig)


def _iter_objs(val: Any) -> list[Any]:
    if val is None:
        return []
    if isinstance(val, (list, tuple)):
        return [o for o in val if o is not None]
    return [val]


def _remove_obj_and_mesh(obj: Any) -> None:
    if obj is None:
        return
    mesh = obj.data if getattr(obj, "type", None) == "MESH" else None
    if obj.name in bpy.data.objects:
        bpy.data.objects.remove(obj, do_unlink=True)
    if mesh is not None and mesh.users == 0 and mesh.name in bpy.data.meshes:
        bpy.data.meshes.remove(mesh)


def _triangulate_ngons(bm: Any) -> None:
    ngons = [f for f in bm.faces if len(f.verts) > 4]
    if ngons:
        bmesh.ops.triangulate(bm, faces=ngons, quad_method="BEAUTY", ngon_method="BEAUTY")


def _bake_modifiers_and_triangulate(obj: Any) -> Any:
    """Evaluate all modifiers onto `obj.data` and guarantee zero N-gons for `calc_tangents()`."""
    if obj.modifiers:
        depsgraph = bpy.context.evaluated_depsgraph_get()
        eval_obj = obj.evaluated_get(depsgraph)
        new_mesh = bpy.data.meshes.new_from_object(
            eval_obj, preserve_all_data_layers=True, depsgraph=depsgraph
        )
        old_mesh = obj.data
        old_name = old_mesh.name
        obj.modifiers.clear()
        obj.data = new_mesh
        if old_mesh.users == 0:
            bpy.data.meshes.remove(old_mesh)
        new_mesh.name = old_name

    bm = bmesh.new()
    bm.from_mesh(obj.data)
    _triangulate_ngons(bm)
    bm.to_mesh(obj.data)
    bm.free()
    if len(obj.data.polygons) > 0:
        obj.data.polygons.foreach_set("use_smooth", [True] * len(obj.data.polygons))
    obj.data.update()
    return obj


def _join_evaluated_objects(name: str, objs: Sequence[Any], coll: Any) -> Any:
    """Bake modifiers on all `objs` and join into one clean mesh in `coll`, deleting sources."""
    eval_objs = [_bake_modifiers_and_triangulate(o) for o in objs if o is not None]
    if not eval_objs:
        raise RuntimeError(f"Cannot join empty object list for {name}")
    if len(eval_objs) == 1:
        obj = eval_objs[0]
        obj.name = name
        obj.data.name = name
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        coll.objects.link(obj)
        return obj

    mat_list: list[Any] = []
    mat_to_idx: dict[str, int] = {}
    bm_out = bmesh.new()

    for src in eval_objs:
        src_mesh = src.data
        idx_map: list[int] = []
        for m in src_mesh.materials:
            if m.name not in mat_to_idx:
                mat_to_idx[m.name] = len(mat_list)
                mat_list.append(m)
            idx_map.append(mat_to_idx[m.name])

        bm_src = bmesh.new()
        bm_src.from_mesh(src_mesh)
        bm_src.verts.ensure_lookup_table()
        vert_map = [bm_out.verts.new(v.co) for v in bm_src.verts]
        for f in bm_src.faces:
            try:
                nf = bm_out.faces.new([vert_map[v.index] for v in f.verts])
                nf.smooth = f.smooth
                nf.material_index = idx_map[f.material_index] if f.material_index < len(idx_map) else 0
            except ValueError:
                pass
        bm_src.free()

    _triangulate_ngons(bm_out)
    mesh = bpy.data.meshes.new(name)
    bm_out.to_mesh(mesh)
    bm_out.free()
    for m in mat_list:
        mesh.materials.append(m)
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()

    for src in eval_objs:
        _remove_obj_and_mesh(src)

    out_obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(out_obj)
    return out_obj


def _extract_faces_subset(
    name: str,
    src_obj: Any,
    coll: Any,
    predicate: Any,
    *,
    rot_z_deg: float = 0.0,
) -> Any | None:
    """Copy faces from evaluated `src_obj` satisfying `predicate(face)` into a new mesh object."""
    bm_src = bmesh.new()
    bm_src.from_mesh(src_obj.data)
    bm_src.verts.ensure_lookup_table()
    bm_src.faces.ensure_lookup_table()

    kept_faces = [f for f in bm_src.faces if predicate(f)]
    if not kept_faces:
        bm_src.free()
        return None

    rot_m = Matrix.Rotation(math.radians(rot_z_deg), 4, "Z") if abs(rot_z_deg) > 1e-9 else Matrix.Identity(4)
    bm_out = bmesh.new()
    vert_map: dict[int, Any] = {}
    for f in kept_faces:
        verts_out = []
        for v in f.verts:
            nv = vert_map.get(v.index)
            if nv is None:
                nv = bm_out.verts.new(rot_m @ v.co)
                vert_map[v.index] = nv
            verts_out.append(nv)
        try:
            nf = bm_out.faces.new(verts_out)
            nf.smooth = f.smooth
            nf.material_index = f.material_index
        except ValueError:
            pass
    bm_src.free()

    _triangulate_ngons(bm_out)
    mesh = bpy.data.meshes.new(name)
    bm_out.to_mesh(mesh)
    bm_out.free()
    for m in src_obj.data.materials:
        mesh.materials.append(m)
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()

    out_obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(out_obj)
    return out_obj


def _face_az_deg(face: Any) -> float:
    c = face.calc_center_median()
    return math.degrees(math.atan2(c.y, c.x))


def _build_tier_prototypes(
    cfg: TierExportConfig,
    hooks: TierGeometryHooks,
    coll_proto: Any,
    mats: dict[str, Any],
) -> dict[str, Any]:
    """Extract canonical single-copy game-LOD prototypes from the tier's own geometry hooks."""
    from tools.oops_parts_blender.export_alr_mu import (
        _build_proto_footpad_1_saucer,
        _build_proto_footpad_3_octagonal,
        _build_proto_footpad_4_trilobe,
        _build_proto_footpad_6_square,
    )
    from tools.oops_parts_blender.tiers.common import _scale_footpad_objects

    p = cfg.spec.params
    p_zero = replace(p, num_legs=0, leg_azimuths_deg=())
    p_one = replace(p, num_legs=1, leg_azimuths_deg=(0.0,), brace_az_deg=24.0)
    st70 = solve_leg(70, p)

    protos: dict[str, Any] = {}

    with _game_lod_builders(cfg.module):
        # 1. SlimFlange 360-deg ring (zero clevises) + diff-extracted single lower clevis (+ optional leg boss)
        ring_zero = _join_evaluated_objects(
            f"Proto_{cfg.prefix}_SlimFlange_Ring",
            _iter_objs(hooks.build_slim_flange(p_zero, mats)),
            coll_proto,
        )
        ring_one = _join_evaluated_objects(
            f"__tmp_{cfg.prefix}_SlimFlange_One",
            _iter_objs(hooks.build_slim_flange(p_one, mats)),
            coll_proto,
        )

        # Build vertex KDTree on ring_zero so every face added by leg 0 is isolated with 100% precision
        zero_verts = ring_zero.data.vertices
        kd = KDTree(len(zero_verts))
        for idx, v in enumerate(zero_verts):
            kd.insert(v.co, idx)
        kd.balance()

        def _is_added_face(face: Any) -> bool:
            return any(kd.find(v.co)[2] > 2.5e-4 for v in face.verts)

        clevis_proto = _extract_faces_subset(
            f"Proto_{cfg.prefix}_SlimFlange_Clevis",
            ring_one,
            coll_proto,
            lambda f: _is_added_face(f) and (10.0 <= _face_az_deg(f) <= 38.0),
            rot_z_deg=-24.0,
        )
        if clevis_proto is None:
            raise RuntimeError(f"{cfg.key}: failed to extract SlimFlange_Clevis from build_slim_flange")

        leg_boss_proto = _extract_faces_subset(
            f"Proto_{cfg.prefix}_SlimFlange_LegBoss",
            ring_one,
            coll_proto,
            lambda f: _is_added_face(f) and (-10.0 < _face_az_deg(f) < 10.0),
            rot_z_deg=0.0,
        )
        _remove_obj_and_mesh(ring_one)

        protos["SlimFlange_Ring"] = ring_zero
        protos["SlimFlange_Clevis"] = clevis_proto
        if leg_boss_proto is not None:
            protos["SlimFlange_LegBoss"] = leg_boss_proto

        # 2. CompactRimless single brace pad (from +24 deg -> 0 deg) & single lug continuation pad (0 deg)
        compact_one = _join_evaluated_objects(
            f"__tmp_{cfg.prefix}_Compact_One",
            _iter_objs(hooks.build_compact_pads(p_one, mats)),
            coll_proto,
        )
        compact_brace = _extract_faces_subset(
            f"Proto_{cfg.prefix}_Compact_BracePad",
            compact_one,
            coll_proto,
            lambda f: 10.0 <= _face_az_deg(f) <= 38.0,
            rot_z_deg=-24.0,
        )
        compact_lug = _extract_faces_subset(
            f"Proto_{cfg.prefix}_Compact_LugPad",
            compact_one,
            coll_proto,
            lambda f: -10.0 < _face_az_deg(f) < 10.0,
            rot_z_deg=0.0,
        )
        _remove_obj_and_mesh(compact_one)
        if compact_brace is None or compact_lug is None:
            raise RuntimeError(f"{cfg.key}: failed to split CompactRimless pads into BracePad + LugPad")
        protos["Compact_BracePad"] = compact_brace
        protos["Compact_LugPad"] = compact_lug

        # 3. Single UpperWrapLug at az = 0 deg
        protos["UpperWrapLug"] = _join_evaluated_objects(
            f"Proto_{cfg.prefix}_UpperWrapLug",
            _iter_objs(hooks.build_upper_wrap_lugs(p_one, mats)),
            coll_proto,
        )

        # 4. Canonical leg prototypes from build_leg_parts(p, 0, st70, mats)
        leg_parts = hooks.build_leg_parts(p, 0, st70, mats)
        protos["UpperTube"] = _join_evaluated_objects(
            f"Proto_{cfg.prefix}_UpperTube",
            _iter_objs(leg_parts.get("upper_tube")),
            coll_proto,
        )
        protos["MidSleeve"] = _join_evaluated_objects(
            f"Proto_{cfg.prefix}_MidSleeve",
            _iter_objs(leg_parts.get("mid_sleeve")),
            coll_proto,
        )
        # Merge optional ankle_yoke into InnerPiston BEFORE UV unwrapping (matches ModuleOOPSArticulatedLeg.cs)
        piston_sources = _iter_objs(leg_parts.get("inner_piston")) + _iter_objs(leg_parts.get("ankle_yoke"))
        protos["InnerPiston"] = _join_evaluated_objects(
            f"Proto_{cfg.prefix}_InnerPiston",
            piston_sources,
            coll_proto,
        )
        protos["BraceOuter"] = _join_evaluated_objects(
            f"Proto_{cfg.prefix}_BraceOuter",
            _iter_objs(leg_parts.get("brace1_outer")),
            coll_proto,
        )
        protos["BraceInner"] = _join_evaluated_objects(
            f"Proto_{cfg.prefix}_BraceInner",
            _iter_objs(leg_parts.get("brace1_inner")),
            coll_proto,
        )

        # Discard symmetric brace2 copies cleanly so zero stray geometry lingers during Cycles baking
        for unused_key in ("brace2_outer", "brace2_inner"):
            for u_obj in _iter_objs(leg_parts.get(unused_key)):
                _remove_obj_and_mesh(u_obj)

    # 5. All 4 approved game-LOD footpads scaled cleanly in vertex space (origin="ankle", sole=-footpad_ankle_h)
    fp_builders = (
        ("Footpad_1_Saucer", _build_proto_footpad_1_saucer),
        ("Footpad_3_Octagonal", _build_proto_footpad_3_octagonal),
        ("Footpad_4_TriLobe", _build_proto_footpad_4_trilobe),
        ("Footpad_6_Square", _build_proto_footpad_6_square),
    )
    for fp_key, fp_fn in fp_builders:
        fp_obj = fp_fn(ALR25_PARAMS, coll_proto, mats)
        fp_obj.name = f"Proto_{cfg.prefix}_{fp_key}"
        fp_obj.data.name = fp_obj.name
        _scale_footpad_objects([fp_obj], p, origin="ankle")
        protos[fp_key] = fp_obj

    # Verify zero stray mesh objects remain in the scene before UV baking
    proto_set = set(protos.values())
    stray = [o for o in bpy.context.scene.objects if o.type == "MESH" and o not in proto_set]
    for s_obj in stray:
        _remove_obj_and_mesh(s_obj)

    return protos


# ---------------------------------------------------------------------------
# UV Shelf-Packing & Scale-Aware Cycles PBR Baking
# ---------------------------------------------------------------------------


def _place_prototypes_for_baking(protos: dict[str, Any], diameter_m: float) -> None:
    """Space prototypes generously in XY (preserving Z=0.0 for Mat_Ti_HeatTint accuracy)."""
    cols = 4
    spacing = max(2.6, diameter_m * 1.45)
    for idx, obj in enumerate(protos.values()):
        verts = obj.data.vertices
        if verts:
            cx = 0.5 * (min(v.co.x for v in verts) + max(v.co.x for v in verts))
            cy = 0.5 * (min(v.co.y for v in verts) + max(v.co.y for v in verts))
        else:
            cx, cy = 0.0, 0.0
        gx = (idx % cols) * spacing
        gy = (idx // cols) * spacing
        obj.location = Vector((gx - cx, gy - cy, 0.0))


def _bake_tier_textures(
    cfg: TierExportConfig,
    protos: dict[str, Any],
    mats: dict[str, Any],
    *,
    threads: int = 4,
) -> None:
    """Bake Flight Metal DIFF, Dark Thermal DIFF (Smoothness alpha), shared NRM, and 2x2 preview."""
    from tools.oops_parts_blender.export_alr_mu import (
        _linear_to_srgb,
        _restore_material_outputs,
        _route_bsdf_socket_to_emission,
        _run_cycles_bake_pass,
        _save_png_array,
    )
    from tools.oops_parts_blender.materials_pbr import apply_finish_variant

    scene = bpy.context.scene
    scene.render.threads_mode = "FIXED"
    scene.render.threads = max(1, int(threads))

    spec = cfg.spec
    heat_z = spec.effective_heat_z_range()
    active_mats = list({m for obj in protos.values() for m in obj.data.materials if m is not None})

    # 1. Shared Geometric AO + Tangent-Space Normal (OpenGL +Y)
    ao_arr = _run_cycles_bake_pass(
        protos, active_mats, bake_type="AO", samples=16, fill_rgba=(1.0, 1.0, 1.0, 1.0), label=f"{cfg.key}_AO"
    )
    nrm_arr = _run_cycles_bake_pass(
        protos, active_mats, bake_type="NORMAL", samples=4, fill_rgba=(0.5, 0.5, 1.0, 1.0), label=f"{cfg.key}_NRM"
    )
    nrm_out = np.ones((TEX_SIZE, TEX_SIZE, 4), dtype=np.float32)
    nrm_out[:, :, :3] = np.clip(nrm_arr[:, :, :3], 0.0, 1.0)
    _save_png_array(nrm_out, cfg.nrm_path, has_alpha=False)

    # 2. Per-finish Albedo + AO + Deferred Smoothness Alpha
    def _bake_finish_diff(finish_key: str, out_path: Path) -> Any:
        apply_finish_variant(
            finish_key,
            mats,
            detail_scale=spec.detail_scale,
            heat_z_range=heat_z,
        )

        saved = _route_bsdf_socket_to_emission(active_mats, "Base Color")
        try:
            albedo_lin = _run_cycles_bake_pass(
                protos,
                active_mats,
                bake_type="EMIT",
                samples=4,
                fill_rgba=(0.18, 0.19, 0.21, 1.0),
                label=f"{cfg.key}_{finish_key}_albedo",
            )
        finally:
            _restore_material_outputs(active_mats, saved)

        saved = _route_bsdf_socket_to_emission(active_mats, "Roughness")
        try:
            rough_arr = _run_cycles_bake_pass(
                protos,
                active_mats,
                bake_type="EMIT",
                samples=4,
                fill_rgba=(0.40, 0.40, 0.40, 1.0),
                label=f"{cfg.key}_{finish_key}_rough",
            )
        finally:
            _restore_material_outputs(active_mats, saved)

        saved = _route_bsdf_socket_to_emission(active_mats, "Metallic")
        try:
            metal_arr = _run_cycles_bake_pass(
                protos,
                active_mats,
                bake_type="EMIT",
                samples=4,
                fill_rgba=(0.85, 0.85, 0.85, 1.0),
                label=f"{cfg.key}_{finish_key}_metal",
            )
        finally:
            _restore_material_outputs(active_mats, saved)

        ao_gain = 0.72 + 0.28 * np.clip(ao_arr[:, :, :1], 0.0, 1.0)
        rgb_srgb = _linear_to_srgb(albedo_lin[:, :, :3] * ao_gain)

        rough = np.clip(rough_arr[:, :, 0], 0.0, 1.0)
        metal = np.clip(metal_arr[:, :, 0], 0.0, 1.0)
        smoothness = np.clip(np.power(1.0 - rough, 1.15) * (0.35 + 0.65 * metal), 0.065, 0.96)

        rgba = np.empty((TEX_SIZE, TEX_SIZE, 4), dtype=np.float32)
        rgba[:, :, :3] = rgb_srgb
        rgba[:, :, 3] = smoothness
        _save_png_array(rgba, out_path, has_alpha=True)

        a_u8 = (smoothness * 255.0).astype(np.float32)
        print(
            f"[Bake] Saved {out_path.name}: RGB mean=({rgb_srgb[:,:,0].mean()*255:.0f},"
            f"{rgb_srgb[:,:,1].mean()*255:.0f},{rgb_srgb[:,:,2].mean()*255:.0f}), "
            f"Smoothness Alpha min/mean/max={a_u8.min():.0f}/{a_u8.mean():.0f}/{a_u8.max():.0f}"
        )
        return rgba

    flight_rgba = _bake_finish_diff("flight_metal", cfg.diff_flight_path)
    dark_rgba = _bake_finish_diff("dark_thermal", cfg.diff_dark_path)

    # 3. 1024x1024 2x2 Visual Inspection Preview Composite (Flight | Dark / Smoothness | Normal)
    def _down4(img_rgba: Any) -> Any:
        return img_rgba.reshape((512, 4, 512, 4, 4)).mean(axis=(1, 3))

    q_tl = _down4(flight_rgba)
    q_tr = _down4(dark_rgba)
    q_bl_alpha = _down4(flight_rgba)[:, :, 3:4]
    q_bl = np.concatenate([q_bl_alpha, q_bl_alpha, q_bl_alpha, np.ones((512, 512, 1), dtype=np.float32)], axis=2)
    q_br = _down4(nrm_out)

    preview = np.ones((1024, 1024, 4), dtype=np.float32)
    preview[512:1024, 0:512, :3] = q_tl[:, :, :3]
    preview[512:1024, 512:1024, :3] = q_tr[:, :, :3]
    preview[0:512, 0:512, :3] = q_bl[:, :, :3]
    preview[0:512, 512:1024, :3] = q_br[:, :, :3]
    preview[511:513, :, :3] = 0.08
    preview[:, 511:513, :3] = 0.08
    _save_png_array(preview, cfg.preview_path, has_alpha=False)
    print(f"[Bake] Saved 1024x1024 atlas preview: {cfg.preview_path}")


# ---------------------------------------------------------------------------
# KSP Material, Rigid Colliders & Generalized Export Hierarchy Builder
# ---------------------------------------------------------------------------


def _create_tier_ksp_material(cfg: TierExportConfig) -> Any:
    """Create the single io_object_mu KSP/Bumped Specular material shared by all meshes of this tier."""
    mat = bpy.data.materials.new(name=cfg.mat_name)
    mat.use_nodes = False
    mp = mat.mumatprop
    mp.name = cfg.mat_name
    mp.shaderName = "KSP/Bumped Specular"

    c_main = mp.color.properties.add()
    c_main.name = "_Color"
    c_main.value = (1.0, 1.0, 1.0, 1.0)

    c_spec = mp.color.properties.add()
    c_spec.name = "_SpecColor"
    c_spec.value = (0.80, 0.80, 0.80, 1.0)

    f_shin = mp.float3.properties.add()
    f_shin.name = "_Shininess"
    f_shin.value = 0.65

    f_opac = mp.float3.properties.add()
    f_opac.name = "_Opacity"
    f_opac.value = 1.0

    t_main = mp.texture.properties.add()
    t_main.name = "_MainTex"
    t_main.tex = cfg.diff_flight_stem
    t_main.type = False  # TT_TEXTURE
    t_main.scale = (1.0, 1.0)
    t_main.offset = (0.0, 0.0)

    t_bump = mp.texture.properties.add()
    t_bump.name = "_BumpMap"
    t_bump.tex = cfg.nrm_stem
    t_bump.type = True  # TT_NORMAL_MAP
    t_bump.scale = (1.0, 1.0)
    t_bump.offset = (0.0, 0.0)

    return mat


def _ring_radial_bounds(ring_mesh: Any, p: ALRParams) -> tuple[float, float]:
    """Compute `(r_in, r_out)` from the actual SlimFlange ring geometry for exact hollow-bore colliders."""
    radii = [math.hypot(v.co.x, v.co.y) for v in ring_mesh.vertices]
    if not radii:
        return (p.r_tank * 0.88, p.r_b)
    return (min(radii), max(radii))


def _lug_collider_box(lug_mesh: Any, p: ALRParams) -> tuple[tuple[float, float, float], float, float]:
    """Derive `(size_xyz, center_r, center_z)` for UpperWrapLug colliders from the az=0 prototype."""
    verts = lug_mesh.vertices
    sc = p.diameter / 2.50
    if not verts:
        return ((0.14 * sc, 0.24 * sc, 0.38 * sc), p.radius + 0.03 * sc, 0.55 * p.wrap_lug_h)
    xs = [v.co.x for v in verts]
    ys = [v.co.y for v in verts]
    zs = [v.co.z for v in verts]
    x_lo = max(p.radius - 0.015 * sc, min(xs))
    x_hi = max(xs)
    sx = max(0.030, (x_hi - x_lo) * 0.88)
    sy = max(0.040, (max(ys) - min(ys)) * 0.86)
    sz = max(0.060, (max(zs) - min(zs)) * 0.90)
    cx = 0.5 * (x_lo + x_hi)
    cz = 0.5 * (min(zs) + max(zs))
    return ((sx, sy, sz), cx, cz)


def _build_tier_export_hierarchy(
    cfg: TierExportConfig,
    proto_meshes: dict[str, Any],
    ksp_mat: Any,
) -> tuple[Any, dict[str, int]]:
    """Assemble `<PREFIX>_Root -> <PREFIX>_Model` with rigid colliders and `ALR_Deploy` NLA animation."""
    from tools.oops_parts_blender.alr_builder import (
        _basis_for_footpad,
        _basis_for_leg_frame,
        _ensure_collection,
    )
    from tools.oops_parts_blender.export_alr_mu import (
        _assign_single_material,
        _clone_merged_radial,
        _finalize_nla_clip,
        _make_box_collider,
        _make_capsule_collider,
        _make_empty,
        _set_quat_key,
    )

    p_base = cfg.spec.params
    sc = p_base.diameter / 2.50
    coll_exp = _ensure_collection(f"{cfg.prefix}_Export")

    for m in proto_meshes.values():
        _assign_single_material(m, ksp_mat)
        if len(m.polygons) > 0:
            m.polygons.foreach_set("use_smooth", [True] * len(m.polygons))
        m.calc_loop_triangles()
        m.update()

    root = _make_empty(cfg.root_name, coll_exp, None)
    root.muproperties.modelType = "PART"
    bpy.context.scene.musceneprops.modelType = "PART"

    model = _make_empty(cfg.model_name, coll_exp, root)

    # 1. Frame_SlimFlange (continuous 360-deg ring + 8 hollow-bore perimeter box colliders)
    flange_mesh = proto_meshes["SlimFlange_Ring"]
    flange_mesh.name = "Frame_SlimFlange_Mesh"
    flange_obj = bpy.data.objects.new("Frame_SlimFlange", flange_mesh)
    flange_obj.rotation_mode = "QUATERNION"
    coll_exp.objects.link(flange_obj)
    flange_obj.parent = model

    r_in, r_out = _ring_radial_bounds(flange_mesh, p_base)
    r_col_mid = 0.5 * (r_in + r_out)
    rad_thick = max(0.025, (r_out - r_in) * 0.90)
    tan_len = 2.0 * r_col_mid * math.tan(math.radians(22.5)) * 0.92
    for i in range(8):
        ang = math.radians(22.5 + 45.0 * i)
        _make_box_collider(
            f"Ring_Collider_{i}",
            coll_exp,
            flange_obj,
            size=(rad_thick, tan_len, p_base.flange_h),
            center=(0.0, 0.0, 0.0),
            location=(r_col_mid * math.cos(ang), r_col_mid * math.sin(ang), p_base.flange_z_center),
            rotation_z_rad=ang,
        )

    # Precompute scaled collider dimensions for lugs, leg barrel capsules, and footpad soles
    lug_size, lug_r_mid, lug_z_mid = _lug_collider_box(proto_meshes["UpperWrapLug"], p_base)

    cap_r = cfg.leg_collider_radius
    cap_z_lo = -p_base.mid_sleeve_up
    cap_z_hi = p_base.l_main_min - p_base.collar_s_min - 0.040 * sc
    cap_h = max(2.2 * cap_r, cap_z_hi - cap_z_lo)
    cap_cz = 0.5 * (cap_z_lo + cap_z_hi)

    fp_xy = round(p_base.footpad_radius * 1.56, 4)
    fp_h = round(min(p_base.footpad_ankle_h * 0.65, max(0.016, p_base.footpad_ankle_h * 0.61)), 4)
    fp_cz = -p_base.footpad_ankle_h + 0.5 * fp_h  # Bottom face sits flush at local z = -footpad_ankle_h

    # 2. Legs_3x, Legs_4x, Legs_6x groups
    frames = list(range(0, ANIM_FRAME_END + 1, ANIM_FRAME_STEP))
    stats: dict[str, int] = {"flange_tris": len(flange_mesh.loop_triangles)}
    leg_boss_mesh = proto_meshes.get("SlimFlange_LegBoss")

    for n_legs in (3, 4, 6):
        p = with_leg_count(p_base, n_legs)
        group = _make_empty(f"Legs_{n_legs}x", coll_exp, model)

        # Matched SlimFlange lower clevises (+ optional tier leg-station bosses like ALR-18)
        clevis_specs: list[tuple[Any, float]] = [
            (proto_meshes["SlimFlange_Clevis"], math.radians(az_deg + sign * p.brace_az_deg))
            for az_deg in p.leg_azimuths_deg
            for sign in (-1.0, 1.0)
        ]
        if leg_boss_mesh is not None:
            clevis_specs.extend(
                (leg_boss_mesh, math.radians(az_deg)) for az_deg in p.leg_azimuths_deg
            )
        clevis_mesh = _clone_merged_radial(f"SlimFlange_Clevises_{n_legs}x_Mesh", clevis_specs, ksp_mat)
        clevis_obj = bpy.data.objects.new("SlimFlange_Clevises", clevis_mesh)
        clevis_obj.rotation_mode = "QUATERNION"
        coll_exp.objects.link(clevis_obj)
        clevis_obj.parent = group

        # Matched CompactRimless flush curved pads
        compact_specs = [
            (proto_meshes["Compact_BracePad"], math.radians(az_deg + sign * p.brace_az_deg))
            for az_deg in p.leg_azimuths_deg
            for sign in (-1.0, 1.0)
        ] + [
            (proto_meshes["Compact_LugPad"], math.radians(az_deg))
            for az_deg in p.leg_azimuths_deg
        ]
        compact_mesh = _clone_merged_radial(f"CompactRimless_Pads_{n_legs}x_Mesh", compact_specs, ksp_mat)
        compact_obj = bpy.data.objects.new("CompactRimless_Pads", compact_mesh)
        compact_obj.rotation_mode = "QUATERNION"
        coll_exp.objects.link(compact_obj)
        compact_obj.parent = group

        # Matched UpperWrapLugs + grab/attachment box colliders
        lug_specs = [(proto_meshes["UpperWrapLug"], math.radians(az_deg)) for az_deg in p.leg_azimuths_deg]
        lug_mesh = _clone_merged_radial(f"UpperWrapLugs_{n_legs}x_Mesh", lug_specs, ksp_mat)
        lug_obj = bpy.data.objects.new(f"UpperWrapLugs_{n_legs}x", lug_mesh)
        lug_obj.rotation_mode = "QUATERNION"
        coll_exp.objects.link(lug_obj)
        lug_obj.parent = group

        for k, az_deg in enumerate(p.leg_azimuths_deg):
            az = math.radians(az_deg)
            _make_box_collider(
                f"Lug_Collider_{n_legs}x_{k}",
                coll_exp,
                lug_obj,
                size=lug_size,
                center=(0.0, 0.0, 0.0),
                location=(lug_r_mid * math.cos(az), lug_r_mid * math.sin(az), lug_z_mid),
                rotation_z_rad=az,
            )

        # Build animated leg assemblies Leg0..Leg{n-1}
        s0 = solve_leg(0, p)
        leg_rigs: list[dict[str, Any]] = []
        for k, az_deg in enumerate(p.leg_azimuths_deg):
            az = math.radians(az_deg)
            leg_empty = _make_empty(f"Leg{k}", coll_exp, group)

            upper = bpy.data.objects.new("UpperTube", proto_meshes["UpperTube"])
            upper.rotation_mode = "QUATERNION"
            upper.location = Vector(local_to_world(s0.anchor_a, az))
            coll_exp.objects.link(upper)
            upper.parent = leg_empty

            mid = bpy.data.objects.new("MidSleeve", proto_meshes["MidSleeve"])
            mid.rotation_mode = "QUATERNION"
            mid.location = Vector((p.clevis_axis_offset, 0.0, s0.s_collar))
            coll_exp.objects.link(mid)
            mid.parent = upper

            _make_capsule_collider(
                "Leg_Collider",
                coll_exp,
                mid,
                radius=cap_r,
                height=cap_h,
                direction="MU_Z",
                center=(0.0, 0.0, cap_cz),
            )

            rod = bpy.data.objects.new("InnerPiston", proto_meshes["InnerPiston"])
            rod.rotation_mode = "QUATERNION"
            rod.location = Vector((p.clevis_axis_offset, 0.0, s0.l_main))
            coll_exp.objects.link(rod)
            rod.parent = upper

            b1_out = bpy.data.objects.new("Brace1_Outer", proto_meshes["BraceOuter"])
            b1_out.rotation_mode = "QUATERNION"
            coll_exp.objects.link(b1_out)
            b1_out.parent = leg_empty

            b1_in = bpy.data.objects.new("Brace1_Inner", proto_meshes["BraceInner"])
            b1_in.rotation_mode = "QUATERNION"
            coll_exp.objects.link(b1_in)
            b1_in.parent = leg_empty

            b2_out = bpy.data.objects.new("Brace2_Outer", proto_meshes["BraceOuter"])
            b2_out.rotation_mode = "QUATERNION"
            coll_exp.objects.link(b2_out)
            b2_out.parent = leg_empty

            b2_in = bpy.data.objects.new("Brace2_Inner", proto_meshes["BraceInner"])
            b2_in.rotation_mode = "QUATERNION"
            coll_exp.objects.link(b2_in)
            b2_in.parent = leg_empty

            gimbal = _make_empty("AnkleGimbal", coll_exp, leg_empty)

            _make_box_collider(
                "Footpad_Collider",
                coll_exp,
                gimbal,
                size=(fp_xy, fp_xy, fp_h),
                center=(0.0, 0.0, fp_cz),
            )

            for fp_name in (
                "Footpad_1_Saucer",
                "Footpad_3_Octagonal",
                "Footpad_4_TriLobe",
                "Footpad_6_Square",
            ):
                fp_obj = bpy.data.objects.new(fp_name, proto_meshes[fp_name])
                fp_obj.rotation_mode = "QUATERNION"
                coll_exp.objects.link(fp_obj)
                fp_obj.parent = gimbal

            leg_rigs.append(
                {
                    "upper": upper,
                    "mid": mid,
                    "rod": rod,
                    "b1_out": b1_out,
                    "b1_in": b1_in,
                    "b2_out": b2_out,
                    "b2_in": b2_in,
                    "gimbal": gimbal,
                }
            )

        # Keyframe exact closed-form kinematics across frames 0..100 step 2
        prev_quats: dict[str, Any] = {}
        for frame in frames:
            st = solve_leg(frame, p)
            for k, az_deg in enumerate(p.leg_azimuths_deg):
                az = math.radians(az_deg)
                objs = leg_rigs[k]

                _set_quat_key(objs["upper"], _basis_for_leg_frame(st.leg_dir, st.leg_normal, az), frame, prev_quats)

                objs["mid"].location = Vector((p.clevis_axis_offset, 0.0, st.s_collar))
                objs["mid"].keyframe_insert(data_path="location", frame=frame)

                objs["rod"].location = Vector((p.clevis_axis_offset, 0.0, st.l_main))
                objs["rod"].keyframe_insert(data_path="location", frame=frame)

                for b_loc, c_loc, o_key, i_key in (
                    (st.anchor_b1, st.collar_c1, "b1_out", "b1_in"),
                    (st.anchor_b2, st.collar_c2, "b2_out", "b2_in"),
                ):
                    b_w = local_to_world(b_loc, az)
                    c_w = local_to_world(c_loc, az)
                    up_hint = (0.0, 0.0, 1.0)

                    objs[o_key].location = Vector(b_w)
                    objs[o_key].keyframe_insert(data_path="location", frame=frame)
                    _set_quat_key(objs[o_key], basis_to_quaternion(aim_basis_z(b_w, c_w, up_hint)), frame, prev_quats)

                    objs[i_key].location = Vector(c_w)
                    objs[i_key].keyframe_insert(data_path="location", frame=frame)
                    _set_quat_key(objs[i_key], basis_to_quaternion(aim_basis_z(c_w, b_w, up_hint)), frame, prev_quats)

                objs["gimbal"].location = Vector(local_to_world(st.tip, az))
                objs["gimbal"].keyframe_insert(data_path="location", frame=frame)
                _set_quat_key(objs["gimbal"], _basis_for_footpad(st.footpad_normal, az), frame, prev_quats)

        for objs in leg_rigs:
            for obj in objs.values():
                _finalize_nla_clip(obj, ANIM_CLIP_NAME)

        if n_legs == 4:
            leg_tris = (
                len(proto_meshes["UpperTube"].loop_triangles)
                + len(proto_meshes["MidSleeve"].loop_triangles)
                + len(proto_meshes["InnerPiston"].loop_triangles)
                + 2 * len(proto_meshes["BraceOuter"].loop_triangles)
                + 2 * len(proto_meshes["BraceInner"].loop_triangles)
            )
            stats["4leg_clevis_tris"] = len(clevis_mesh.loop_triangles)
            stats["4leg_lug_tris"] = len(lug_mesh.loop_triangles)
            stats["4leg_legs_tris"] = 4 * leg_tris
            stats["4leg_fp1_tris"] = 4 * len(proto_meshes["Footpad_1_Saucer"].loop_triangles)
            stats["4leg_fp3_tris"] = 4 * len(proto_meshes["Footpad_3_Octagonal"].loop_triangles)
            stats["4leg_fp4_tris"] = 4 * len(proto_meshes["Footpad_4_TriLobe"].loop_triangles)
            stats["4leg_fp6_tris"] = 4 * len(proto_meshes["Footpad_6_Square"].loop_triangles)

    return root, stats


# ---------------------------------------------------------------------------
# Full Per-Tier Export Driver
# ---------------------------------------------------------------------------


def export_tier(cfg: TierExportConfig, *, threads: int = 4) -> None:
    """Run full UV-unwrap, Cycles PBR bake, rigid collider rig, `.mu` export, and `.cfg` generation."""
    _require_blender()
    from tools.oops_parts_blender.alr_builder import _ensure_collection
    from tools.oops_parts_blender.export_alr_mu import _unwrap_and_pack_prototypes
    from tools.oops_parts_blender.materials_pbr import create_pbr_materials

    t0 = time.monotonic()
    PARTS_DIR.mkdir(parents=True, exist_ok=True)
    cfg.debug_dir.mkdir(parents=True, exist_ok=True)

    # Always verify tier kinematics before spending time baking
    cfg.module.verify()

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start = 0
    scene.frame_end = ANIM_FRAME_END
    scene.render.fps = ANIM_FPS
    scene.render.threads_mode = "FIXED"
    scene.render.threads = max(1, int(threads))

    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    from io_object_mu.export_mu import export as mu_export  # type: ignore[import-not-found]

    spec = cfg.spec
    heat_z = spec.effective_heat_z_range()
    mats = create_pbr_materials(
        finish="flight_metal",
        detail_scale=spec.detail_scale,
        heat_z_range=heat_z,
    )
    coll_proto = _ensure_collection(f"{cfg.prefix}_BakePrototypes")
    hooks: TierGeometryHooks = cfg.module.build_hooks()

    # 1. Extract canonical single-copy game-LOD prototypes
    protos = _build_tier_prototypes(cfg, hooks, coll_proto, mats)
    for k, obj in protos.items():
        obj.data.calc_loop_triangles()
        print(f"[{cfg.prefix} Proto] {k:<22s} verts={len(obj.data.vertices):5d} tris={len(obj.data.loop_triangles):5d}")

    # 2. Unwrap & shelf-pack all prototypes onto one shared 2048x2048 UV atlas
    tiles = _unwrap_and_pack_prototypes(protos, margin=0.008)
    print(f"[{cfg.prefix} UV] Packed {len(tiles)} prototype tiles onto [0, 1]^2 (margin=0.008):")
    for k, (u0, v0, side) in tiles.items():
        print(f"     {k:<22s} u={u0:.3f} v={v0:.3f} size={side:.3f} ({side * TEX_SIZE:.0f} px)")

    # 3. Space prototypes cleanly in XY (Z=0.0 preserved) and bake Cycles PBR textures
    _place_prototypes_for_baking(protos, spec.params.diameter)
    _bake_tier_textures(cfg, protos, mats, threads=threads)

    # Detach UV-unwrapped prototype Mesh datablocks and remove temporary bake objects
    proto_meshes: dict[str, Any] = {}
    for k, obj in protos.items():
        mesh = obj.data
        mesh.use_fake_user = True
        proto_meshes[k] = mesh
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.collections.remove(coll_proto)

    # 4. Build final KSP export hierarchy with single KSP/Bumped Specular material, rigid colliders & ALR_Deploy
    ksp_mat = _create_tier_ksp_material(cfg)
    root_obj, stats = _build_tier_export_hierarchy(cfg, proto_meshes, ksp_mat)

    # Park at frame 0 (Stowed) so exported .mu base pose matches animation t=0.0
    scene.frame_set(0)
    bpy.context.view_layer.update()

    # Save inspection .blend before export
    bpy.ops.wm.save_as_mainfile(filepath=str(cfg.blend_path))
    print(f"[{cfg.prefix} Export] Saved export rig .blend: {cfg.blend_path}")

    # 5. Export binary KSP .mu via Taniwha's io_object_mu
    t_exp = time.monotonic()
    mu = mu_export.export_object(root_obj, str(cfg.mu_path))
    mu_kb = cfg.mu_path.stat().st_size / 1024.0
    print(
        f"[{cfg.prefix} Export] Exported {cfg.mu_path.name} ({mu_kb:.1f} KB / {mu_kb / 1024.0:.2f} MB) "
        f"in {time.monotonic() - t_exp:.1f}s"
    )
    print(
        f"[{cfg.prefix} Export] Materials={len(mu.materials)}, Textures={len(mu.textures)}, "
        f"AnimRoot={mu.anim_root!r}"
    )
    for level, msg in mu.messages:
        print(f"[{cfg.prefix} io_object_mu {level}] {msg}")

    base_4leg = stats["flange_tris"] + stats["4leg_clevis_tris"] + stats["4leg_lug_tris"] + stats["4leg_legs_tris"]
    print(
        f"[{cfg.prefix} Budget] Active visible 4-Leg Standard (SlimFlange) tris: "
        f"#1 Saucer={base_4leg + stats['4leg_fp1_tris']:,} | "
        f"#3 Octagonal={base_4leg + stats['4leg_fp3_tris']:,} | "
        f"#4 Tri-Lobe={base_4leg + stats['4leg_fp4_tris']:,} | "
        f"#6 Square={base_4leg + stats['4leg_fp6_tris']:,}"
    )

    # 6. Write KSP part config
    cfg_text = render_part_cfg(cfg)
    _validate_cfg_string(cfg, cfg_text)
    cfg.cfg_path.write_text(cfg_text, encoding="utf-8")
    print(f"[{cfg.prefix} CFG] Wrote {cfg.cfg_path}")

    print(f"[{cfg.prefix} Done] Complete in {time.monotonic() - t0:.1f}s -> {PARTS_DIR}")


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------


def _parse_args(argv: list[str]) -> argparse.Namespace:
    if "--" in argv:
        cli = argv[argv.index("--") + 1 :]
    elif HAS_BLENDER:
        cli = []
    else:
        cli = argv[1:]
    parser = argparse.ArgumentParser(
        description="Multi-tier OOPS ALR `.mu` + Cycles PBR bake + `.cfg` export pipeline."
    )
    parser.add_argument(
        "--tier",
        required=True,
        choices=(*TIER_ORDER, "all"),
        help="Target tier to export or validate (alr06, alr12, alr18, alr37, or all).",
    )
    parser.add_argument(
        "--threads",
        type=int,
        default=4,
        help="Fixed Cycles CPU thread count (default: 4).",
    )
    parser.add_argument(
        "--dry-run-cfg",
        action="store_true",
        help="Offline mode (no bpy required): validate tier kinematics, tables, and rendered .cfg strings.",
    )
    parser.add_argument(
        "--print-cfg",
        action="store_true",
        help="With --dry-run-cfg, print the full generated .cfg text to stdout.",
    )
    return parser.parse_args(cli)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv if argv is None else argv)
    selected = list(TIER_ORDER) if args.tier == "all" else [args.tier]

    if args.dry_run_cfg:
        for key in selected:
            cfg = TIER_CONFIGS[key]
            report = cfg.module.verify()
            cfg_text = render_part_cfg(cfg)
            _validate_cfg_string(cfg, cfg_text)
            p = cfg.spec.params
            s = report["summary"]
            print(
                f"[CFG PASS] {cfg.spec.part_id:<14s} | {cfg.spec.vab_title:<44s} | "
                f"D={p.diameter:.4g}m | mass={cfg.spec.mass:.2f}t | cost={cfg.spec.cost} | "
                f"tech={cfg.spec.tech_required:<12s} | {cfg.spec.bulkhead_profile:<7s} | "
                f"node=+/-{abs(p.flange_z_min):.3f} (s{cfg.node_size}) | "
                f"stroke={p.max_stroke_m:.2f}m | dur={cfg.base_duration_sec:.1f}s | "
                f"default_fp={cfg.spec.canonical_footpad()} | "
                f"span={s['wide_span_m']:.2f}m | lines={len(cfg_text.splitlines())}"
            )
            if args.print_cfg:
                print(cfg_text)
        return 0

    for key in selected:
        export_tier(TIER_CONFIGS[key], threads=args.threads)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
