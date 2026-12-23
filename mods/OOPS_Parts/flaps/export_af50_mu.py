#!/usr/bin/env python3
"""Headless Blender 4.2.9 LTS Dual-Atlas Cycles Baker, `.mu` Exporter, `.cfg` Generator & Verifier
for OOPS Aerospace `AF-50 'Peregrine'` (5.0 m) Forward & Aft Chiral Aero Flaps (Phase 3 Hero).

Exports 4 chiral KSP parts sharing ONE colocated texture atlas inside:
    GameData/OOPS_Parts/Parts/flaps/
      ├── oops-af-500-fwd-l.mu / .cfg    (AF-50F 'Peregrine' Forward Flap — Port)
      ├── oops-af-500-fwd-r.mu / .cfg    (AF-50F 'Peregrine' Forward Flap — Starboard)
      ├── oops-af-500-aft-l.mu / .cfg    (AF-50A 'Peregrine' Aft Flap — Port)
      ├── oops-af-500-aft-r.mu / .cfg    (AF-50A 'Peregrine' Aft Flap — Starboard)
      ├── OOPS_Flaps_VABOrganizer.cfg    (Aero -> deployableControlSurfaces :FINAL patch)
      ├── af50_starship_tps_DIFF.png     (2048x2048 sRGB + Deferred Smoothness Alpha)
      ├── af50_restock_white_DIFF.png    (2048x2048 sRGB + Deferred Smoothness Alpha)
      ├── af50_restock_clean_DIFF.png    (2048x2048 sRGB + Deferred Smoothness Alpha)
      ├── af50_dark_thermal_DIFF.png     (2048x2048 sRGB + Deferred Smoothness Alpha)
      ├── af50_bare_stainless_DIFF.png   (2048x2048 sRGB + Deferred Smoothness Alpha)
      ├── af50_half_tps_NRM.png          (2048x2048 OpenGL +Y tangent-space normal)
      ├── af50_full_tps_NRM.png          (2048x2048 OpenGL +Y tangent-space normal)
      ├── af50_bare_metal_NRM.png        (2048x2048 OpenGL +Y tangent-space normal)
      ├── af50_hw_flight_DIFF.png        (1024x1024 sRGB + Deferred Smoothness Alpha)
      ├── af50_hw_dark_DIFF.png          (1024x1024 sRGB + Deferred Smoothness Alpha)
      └── af50_hw_NRM.png                (1024x1024 OpenGL +Y tangent-space normal)

Unity / KSP `ModuleAeroSurface` Transform Proof (verified against stock `Airbrake.mu`):
  - Part attach saddle `(side * R_hull, 0, 0)` shifted to Unity Part Space `(0, 0, 0)`.
  - Unity Part Space: `+Y` = Rocket Nose, `±X` = Radial Outward (`+X` Starboard, `-X` Port),
    `-Z` = Windward TPS Belly, `+Z` = Dorsal Stainless (airflow normal = `part.transform.forward`).
  - `node_attach`: Starboard (`R`) = `(0,0,0, -1,0,0, 2)`; Port (`L`) = `(0,0,0, +1,0,0, 2)` —
    zero manual VAB rotation required on either flank!
  - `obj_ctrlSrf` (`transformName = obj_ctrlSrf`) rotates around its `local +X` axis by `+deploy_deg`
    in Unity LH space (`+local_Y -> +local_Z`). Setting `q_blender_wxyz = (+sqrt(0.5), 0, -side*sqrt(0.5), 0)`
    places Unity `obj_ctrlSrf` `local +X` along `(0, +1, 0)` on Starboard and `(0, -1, 0)` on Port so
    `0 deg` = folded tucked dorsally (`+Z`) and `Deploy / Brakes +85 deg` = spread dead-flat broadside
    (`+X` Starboard, `-X` Port) on BOTH flanks!

Usage:
    # Sandboxed pure-Python CFG & UV-layout verification:
    .venv/bin/python mods/OOPS_Parts/flaps/export_af50_mu.py --dry-run-cfg

    # Full Blender 4.2.9 LTS bake, .mu export, binary verification & KSP install:
    /home/schau/.local/bin/blender --background --python-exit-code 1 \\
        --python mods/OOPS_Parts/flaps/export_af50_mu.py -- --threads 8
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import shutil
import struct
import sys
import time
from typing import Any, Sequence
import zlib

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from mods.OOPS_Parts.flaps.kinematics import (  # noqa: E402
    AF50_AFT,
    AF50_FWD,
    HEX_TILE_PITCH_M,
    FlapParams,
    SideSign,
)

# ---------------------------------------------------------------------------
# Paths, Shared Texture Atlas Constants & AF-50 Part Specifications
# ---------------------------------------------------------------------------

OUT_DIR = _ROOT / "mods" / "OOPS_Parts" / "flaps" / "out"
STAGE_PKG_DIR = OUT_DIR / "flaps_pkg"
KSP_INSTALL_DIR = Path(
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/OOPS_Parts/Parts/flaps"
)
PARTS_SUBDIR = "OOPS_Parts/Parts/flaps"

SHELL_TEX_SIZE = 2048
HW_TEX_SIZE = 1024
BAKE_MARGIN = 14
SQRT_HALF = math.sqrt(0.5)

# Colocated AF-50 shared texture stems (11 files shared across all 4 AF-50 chiral .mu parts)
DIFF_STARSHIP = "af50_starship_tps_DIFF"
DIFF_RESTOCK = "af50_restock_white_DIFF"
DIFF_RESTOCK_CLEAN = "af50_restock_clean_DIFF"
DIFF_DARK = "af50_dark_thermal_DIFF"
DIFF_BARE = "af50_bare_stainless_DIFF"

NRM_HALF_TPS = "af50_half_tps_NRM"
NRM_FULL_TPS = "af50_full_tps_NRM"
NRM_BARE_METAL = "af50_bare_metal_NRM"

HW_FLIGHT = "af50_hw_flight_DIFF"
HW_DARK = "af50_hw_dark_DIFF"
HW_NRM = "af50_hw_NRM"

SHELL_MAT_NAME = "AF50_ShellMat"
HW_MAT_NAME = "AF50_HardwareMat"
HINGE_FRAME_NAME = "HingeFrame"
CTRL_TRANSFORM_NAME = "obj_ctrlSrf"

# Non-overlapping analytical UV charts for 2048x2048 AF50_ShellMat: (u0, v0, u1, v1)
# All charts encode true physical meters (scaled to AF-50A bounds; AF-50F uses centered sub-windows
# so 24cm hex TPS tile size is mathematically 1:1 across both Forward and Aft flaps!).
SHELL_CHARTS: dict[str, tuple[float, float, float, float]] = {
    "blade_wind": (0.015, 0.015, 0.340, 0.985),  # 666 x 1986 px -> s in [0..2.55m], z in [-3.0..+3.0m]
    "blade_dors": (0.360, 0.015, 0.685, 0.985),  # 666 x 1986 px -> s in [0..2.55m], z in [-3.0..+3.0m]
    "shroud_ext": (0.705, 0.015, 0.895, 0.985),  # 389 x 1986 px -> u_arc in [-1.10..+1.05m], z in [-5.10..+4.60m]
    "rcc_rim": (0.910, 0.015, 0.988, 0.680),     # 160 x 1362 px -> cross in [-0.28..+0.58m], arc in [-3.15..+4.10m]
    "seal_braid": (0.910, 0.700, 0.988, 0.985),  # 160 x  584 px -> circ [0..0.1382m], z_bounce [0..0.75m]
}

# Physical extents corresponding to each SHELL_CHARTS box: (x_min, x_max, y_min, y_max) in meters
SHELL_PHYS_BOUNDS: dict[str, tuple[float, float, float, float]] = {
    "blade_wind": (0.00, 2.55, -3.00, +3.00),
    "blade_dors": (0.00, 2.55, -3.00, +3.00),
    "shroud_ext": (-1.10, +1.05, -5.10, +4.60),
    "rcc_rim": (-0.28, +0.58, -3.15, +4.10),
    "seal_braid": (0.00, 2.0 * math.pi * AF50_AFT.seal_radius_m, 0.00, 0.75),
}

# Non-overlapping tiles for 1024x1024 AF50_HardwareMat: (u0, v0, u1, v1)
HW_CHARTS: dict[str, tuple[float, float, float, float]] = {
    "ti_knuckle": (0.020, 0.520, 0.480, 0.980),      # 471 x 471 px — CNC Ti-6Al-4V knuckles & straps
    "hatch_plate": (0.520, 0.520, 0.980, 0.980),     # 471 x 471 px — Contoured bolted dorsal service hatch
    "mos2_pin": (0.020, 0.020, 0.250, 0.480),        # 236 x 471 px — MoS2 dry-lube steel shaft & washers
    "pocket_bulkhead": (0.280, 0.020, 0.560, 0.480), # 287 x 471 px — Satin titanium bay bulkheads
    "pocket_dark": (0.590, 0.020, 0.800, 0.480),     # 215 x 471 px — Dark rotary sleeve interior
    "bolt_steel": (0.830, 0.020, 0.980, 0.480),      # 154 x 471 px — Burnished alloy hex bolts
}


@dataclass(frozen=True)
class AFPartConfig:
    part_id: str
    model_node: str
    vab_title: str
    params: FlapParams
    side: SideSign
    entry_cost: int
    description: str

    @property
    def side_label(self) -> str:
        return "Starboard" if self.side > 0 else "Port"

    @property
    def role_label(self) -> str:
        return "Forward" if self.params.role == "fwd" else "Aft"

    @property
    def node_attach_dir_x(self) -> float:
        # Starboard (+X span) uses (-1, 0, 0); Port (-X span) uses (+1, 0, 0) — verified against tailfin.mu & basicFin.mu!
        return -1.0 if self.side > 0 else 1.0

    @property
    def com_offset_unity(self) -> tuple[float, float, float]:
        # Approximate assembly CoM in Unity part space (shifted so saddle R=2.50m sits at X=0)
        cx = self.side * (self.params.pivot_radial_offset_m + 0.34 * self.params.blade_span_m * math.cos(math.radians(55.0)))
        cy = 0.0
        cz = self.params.pivot_y_m + 0.34 * self.params.blade_span_m * math.sin(math.radians(55.0))
        return (round(cx, 4), round(cy, 4), round(cz, 4))

    @property
    def ctrl_quat_blender_wxyz(self) -> tuple[float, float, float, float]:
        # Maps Unity obj_ctrlSrf local +X -> (0, +1, 0) on Starboard, (0, -1, 0) on Port
        return (SQRT_HALF, 0.0, -self.side * SQRT_HALF, 0.0)

    @property
    def mu_stage_path(self) -> Path:
        return STAGE_PKG_DIR / f"{self.part_id}.mu"

    @property
    def cfg_stage_path(self) -> Path:
        return STAGE_PKG_DIR / f"{self.part_id}.cfg"


AF50_DESC_BASE = (
    "Inspired by the fastest stooping diver on Earth, the Peregrine flap suite lets a 5.0 m rocket SSTO "
    "plummet broadside through reentry plasma, steer down to the KSC coast on pure differential drag, and "
    "snap its aft flaps inward to whip vertical for a propulsive landing. Parachutes void the warranty."
)

AF50_PARTS: tuple[AFPartConfig, ...] = (
    AFPartConfig(
        part_id="oops-af-500-fwd-l",
        model_node="AF50_Fwd_L_Model",
        vab_title="AF-50F 'Peregrine' Forward Flap — Port (5.0m)",
        params=AF50_FWD,
        side=-1,
        entry_cost=18000,
        description=f"{AF50_DESC_BASE} Dedicated chiral Port forward aero flap sized for 5.0 m upper hulls directly below RHF-50.",
    ),
    AFPartConfig(
        part_id="oops-af-500-fwd-r",
        model_node="AF50_Fwd_R_Model",
        vab_title="AF-50F 'Peregrine' Forward Flap — Starboard (5.0m)",
        params=AF50_FWD,
        side=+1,
        entry_cost=18000,
        description=f"{AF50_DESC_BASE} Dedicated chiral Starboard forward aero flap sized for 5.0 m upper hulls directly below RHF-50.",
    ),
    AFPartConfig(
        part_id="oops-af-500-aft-l",
        model_node="AF50_Aft_L_Model",
        vab_title="AF-50A 'Peregrine' Aft Flap — Port (5.0m)",
        params=AF50_AFT,
        side=-1,
        entry_cost=26000,
        description=f"{AF50_DESC_BASE} Dedicated chiral Port aft aero flap sized for 5.0 m lower engine skirts (1.92:1 aft/forward area balance).",
    ),
    AFPartConfig(
        part_id="oops-af-500-aft-r",
        model_node="AF50_Aft_R_Model",
        vab_title="AF-50A 'Peregrine' Aft Flap — Starboard (5.0m)",
        params=AF50_AFT,
        side=+1,
        entry_cost=26000,
        description=f"{AF50_DESC_BASE} Dedicated chiral Starboard aft aero flap sized for 5.0 m lower engine skirts (1.92:1 aft/forward area balance).",
    ),
)


# ---------------------------------------------------------------------------
# Pure-Python Chart Overlap Check, `.cfg` Generator & Validator
# ---------------------------------------------------------------------------


def validate_uv_chart_layouts() -> None:
    """Assert zero overlaps and strict [0.01..0.99] bounds across both shared texture atlases."""
    for atlas_name, charts in (("AF50_ShellMat", SHELL_CHARTS), ("AF50_HardwareMat", HW_CHARTS)):
        items = list(charts.items())
        for name, (u0, v0, u1, v1) in items:
            assert 0.01 <= u0 < u1 <= 0.995 and 0.01 <= v0 < v1 <= 0.995, f"{atlas_name}:{name} out of bounds"
        for i, (na, (ua0, va0, ua1, va1)) in enumerate(items):
            for nb, (ub0, vb0, ub1, vb1) in items[i + 1 :]:
                overlaps = ua0 < ub1 and ub0 < ua1 and va0 < vb1 and vb0 < va1
                assert not overlaps, f"{atlas_name}: overlapping charts {na} and {nb}"


def _fmt_f(val: float, decimals: int = 4) -> str:
    if abs(val) < 1e-7:
        return "0.0"
    s = f"{val:.{decimals}f}".rstrip("0").rstrip(".")
    return s if "." in s else f"{s}.0"


def render_vaborganizer_patch_cfg() -> str:
    return """// OOPS Aerospace — VABOrganizer Subcategory Assignment for AF Skydiver Aero Flaps
// Routes all oops-af-* parts cleanly into Aero -> Deployable Control Surfaces (0 Misc).

@PART[oops-af-*]:FINAL
{
    %VABORGANIZER
    {
        %organizerSubcategory = deployableControlSurfaces
    }
}
"""


def render_af_part_cfg(cfg: AFPartConfig) -> str:
    p = cfg.params
    cx, cy, cz = cfg.com_offset_unity
    com_str = f"{_fmt_f(cx, 4)}, {_fmt_f(cy, 4)}, {_fmt_f(cz, 4)}"
    na_x = _fmt_f(cfg.node_attach_dir_x, 1)

    def _finish_subtype(
        name: str,
        title: str,
        summary: str,
        detail: str,
        c1: str,
        c2: str,
        diff_stem: str,
        nrm_stem: str,
        hw_stem: str,
        *,
        is_default: bool = False,
    ) -> str:
        prio = "\n            defaultSubtypePriority = 10" if is_default else ""
        return f"""        SUBTYPE
        {{
            name = {name}
            title = {title}{prio}
            descriptionSummary = {summary}
            descriptionDetail = {detail}
            primaryColor = {c1}
            secondaryColor = {c2}
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{diff_stem}
                currentTexture = {DIFF_STARSHIP}
                shaderProperty = _MainTex
            }}
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{nrm_stem}
                currentTexture = {NRM_HALF_TPS}
                isNormalMap = true
                shaderProperty = _BumpMap
            }}
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{hw_stem}
                currentTexture = {HW_FLIGHT}
                shaderProperty = _MainTex
            }}
        }}"""

    subtypes_block = "\n".join(
        [
            _finish_subtype(
                "StarshipTPS",
                "Starship TPS",
                "24 cm hex ceramic TPS belly + brushed 304L stainless dorsal",
                "Windward 24 cm beveled hexagonal ceramic TPS tiles with monolithic RCC leading edge and braided labyrinth seal; brushed 304L satin stainless dorsal blade and teardrop shroud with staggered honeycomb border.",
                "#a8b2bc",
                "#23262b",
                DIFF_STARSHIP,
                NRM_HALF_TPS,
                HW_FLIGHT,
                is_default=True,
            ),
            _finish_subtype(
                "ReStockWhite",
                "ReStock White + TPS",
                "24 cm hex ceramic TPS belly + ReStock off-white dorsal panels",
                "Windward 24 cm hexagonal ceramic TPS heatshield paired with semi-matte warm off-white ReStock composite dorsal panels, charcoal asymmetric double pinstripes, and dark metallic hatches.",
                "#dcdedf",
                "#25282d",
                DIFF_RESTOCK,
                NRM_HALF_TPS,
                HW_FLIGHT,
            ),
            _finish_subtype(
                "ReStockClean",
                "ReStock White",
                "Full ReStock off-white panels + dark RCC rim (zero tiles)",
                "Clean ReStock off-white segmented panels with charcoal asymmetric double pinstripes across both windward and dorsal faces, framed by a matte dark-graphite RCC leading edge.",
                "#e4e6e8",
                "#555d66",
                DIFF_RESTOCK_CLEAN,
                NRM_BARE_METAL,
                HW_FLIGHT,
            ),
            _finish_subtype(
                "DarkThermal",
                "Dark Thermal",
                "Full 360-deg 24 cm hex ceramic TPS + blackened titanium knuckles",
                "All-aspect 24 cm matte-charcoal hexagonal ceramic thermal tiles across both windward and dorsal blades and teardrop shroud, paired with hard-anodized blackened Ti-6Al-4V rotary knuckles.",
                "#23272e",
                "#3c434d",
                DIFF_DARK,
                NRM_FULL_TPS,
                HW_DARK,
            ),
            _finish_subtype(
                "BareStainless",
                "Bare Stainless",
                "Full brushed 304L stainless panels + stainless rim (zero tiles)",
                "All-metal brushed 304L satin stainless steel across blades, teardrop shroud, and formed leading edge with flush seams, fasteners, and raw brushed Ti-6Al-4V rotary knuckles.",
                "#b8c2cc",
                "#6c7682",
                DIFF_BARE,
                NRM_BARE_METAL,
                HW_FLIGHT,
            ),
        ]
    )

    return f"""// OOPS Aerospace - {cfg.vab_title}
// Starship-inspired inward-folding skydiver aero flap (0 deg tucked dorsal -> 85 deg broadside drag)
// Pure stock ModuleAeroSurface single-axis rotary hinge + 5 RHF-matched Deferred-calibrated finishes.

PART
{{
    name = {cfg.part_id}
    module = Part
    author = OOPS Aerospace

    MODEL
    {{
        model = {PARTS_SUBDIR}/{cfg.part_id}
    }}
    scale = 1.0
    rescaleFactor = 1.0

    // Exact R = {p.hull_radius_m:.2f}m cylindrical hull saddle attachment at (0, 0, 0) — zero manual VAB rotation required
    node_attach = 0.0, 0.0, 0.0, {na_x}, 0.0, 0.0, 2
    CoMOffset = {com_str}
    CoLOffset = {com_str}
    CoPOffset = {com_str}

    TechRequired = {p.ctt_tech_node}
    entryCost = {cfg.entry_cost}
    cost = {p.cost}
    category = Aero
    subcategory = 0
    title = {cfg.vab_title}
    manufacturer = OOPS Aerospace
    description = {cfg.description}

    // attachment rules: stack, srfAttach, allowStack, allowSrfAttach, allowCollision
    attachRules = 0,1,0,0,1

    mass = {p.mass_t:.2f}
    thermalMassModifier = 2.0
    skinMassPerArea = 4.0
    skinInternalConductionMult = 0.25
    emissiveConstant = 0.85
    dragModelType = none
    maximum_drag = 0.02
    minimum_drag = 0.02
    angularDrag = 2.0
    crashTolerance = 14
    maxTemp = 2700
    skinMaxTemp = 2900
    breakingForce = 420
    breakingTorque = 420
    explosionPotential = 0.1
    fuelCrossFeed = True
    bulkheadProfiles = srf
    tags = oops af peregrine 500 starship skydiver aero flap airbrake drag control surface tps reusable ssto {cfg.role_label.lower()} {cfg.side_label.lower()}

    VABORGANIZER
    {{
        organizerSubcategory = deployableControlSurfaces
    }}

    MODULE
    {{
        name = ModuleAeroSurface
        useInternalDragModel = True
        dragCoeff = 0.6
        deflectionLiftCoeff = {p.deflection_lift_coeff:.2f}
        ctrlSurfaceRange = 85
        ctrlRangeFactor = 0.50
        ctrlSurfaceArea = 1.0
        actuatorSpeed = 35
        transformName = {CTRL_TRANSFORM_NAME}
        defaultActionGroup = Brakes
        liftingSurfaceCurve = SpeedBrake
        ignorePitch = false
        ignoreYaw = false
        uncasedTemp = 2900
        casedTemp = 2900
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = finishSwitch
        switcherDescription = Finish
        affectDragCubes = false

{subtypes_block}
    }}
}}
"""


def validate_af_cfg(cfg: AFPartConfig, text: str) -> None:
    assert text.count("{") == text.count("}"), f"{cfg.part_id}: unbalanced braces"
    required = (
        f"name = {cfg.part_id}",
        f"model = {PARTS_SUBDIR}/{cfg.part_id}",
        f"title = {cfg.vab_title}",
        "manufacturer = OOPS Aerospace",
        f"TechRequired = {cfg.params.ctt_tech_node}",
        "category = Aero",
        "bulkheadProfiles = srf",
        "organizerSubcategory = deployableControlSurfaces",
        "name = ModuleAeroSurface",
        "liftingSurfaceCurve = SpeedBrake",
        "ctrlSurfaceRange = 85",
        "ctrlRangeFactor = 0.50",
        "ctrlSurfaceArea = 1.0",
        "actuatorSpeed = 35",
        f"transformName = {CTRL_TRANSFORM_NAME}",
        "defaultActionGroup = Brakes",
        "ignorePitch = false",
        "ignoreYaw = false",
        "maxTemp = 2700",
        "skinMaxTemp = 2900",
        "uncasedTemp = 2900",
        "casedTemp = 2900",
        "moduleID = finishSwitch",
        "name = StarshipTPS",
        "name = ReStockWhite",
        "name = ReStockClean",
        "name = DarkThermal",
        "name = BareStainless",
        f"texture = {PARTS_SUBDIR}/{DIFF_STARSHIP}",
        f"texture = {PARTS_SUBDIR}/{DIFF_RESTOCK}",
        f"texture = {PARTS_SUBDIR}/{DIFF_RESTOCK_CLEAN}",
        f"texture = {PARTS_SUBDIR}/{DIFF_DARK}",
        f"texture = {PARTS_SUBDIR}/{DIFF_BARE}",
        f"texture = {PARTS_SUBDIR}/{NRM_HALF_TPS}",
        f"texture = {PARTS_SUBDIR}/{NRM_FULL_TPS}",
        f"texture = {PARTS_SUBDIR}/{NRM_BARE_METAL}",
        f"texture = {PARTS_SUBDIR}/{HW_FLIGHT}",
        f"texture = {PARTS_SUBDIR}/{HW_DARK}",
        "isNormalMap = true",
    )
    for needle in required:
        assert needle in text, f"{cfg.part_id}: missing required .cfg line {needle!r}"
    # KSP MODEL{} renames the .mu root GameObject to '<model>(Clone)'; baseTransform referencing root fails in B9PartSwitch!
    assert "baseTransform" not in text, f"{cfg.part_id}: forbidden baseTransform found in TEXTURE block!"
    assert cfg.model_node not in text, f"{cfg.part_id}: forbidden root model node {cfg.model_node!r} referenced in .cfg!"


def verify_exported_mu(cfg: AFPartConfig, mu_path: Path) -> dict[str, Any]:
    """Parse binary `.mu` with tools/mu_parser.py and prove chiral ModuleAeroSurface kinematics & clearances."""
    from tools.mu_parser import (
        MAT4_IDENTITY,
        mat4_from_trs,
        mat4_mul,
        parse_mu_file,
        quat_from_axis_angle,
        quat_mul,
    )

    model = parse_mu_file(mu_path)
    assert len(model.materials) == 2, f"{cfg.part_id}: expected 2 KSP materials, got {len(model.materials)}"
    for m in model.materials:
        assert m.shader == "KSP/Bumped Specular", f"{cfg.part_id}: bad shader {m.shader!r}"
    # Verify strictly bare colocated texture names (no path prefixes!)
    expected_tex = {DIFF_STARSHIP, NRM_HALF_TPS, HW_FLIGHT, HW_NRM}
    actual_tex = {t.split("/")[-1].replace(".png", "") for t in model.textures}
    assert expected_tex.issubset(actual_tex), f"{cfg.part_id}: missing textures {expected_tex - actual_tex} in {model.textures}"
    for t in model.textures:
        assert "/" not in t and "\\" not in t, f"{cfg.part_id}: non-bare texture path {t!r}"

    def _mul_pt(mat: Any, p: tuple[float, float, float]) -> tuple[float, float, float]:
        x, y, z = p
        return (
            mat[0][0] * x + mat[0][1] * y + mat[0][2] * z + mat[0][3],
            mat[1][0] * x + mat[1][1] * y + mat[1][2] * z + mat[1][3],
            mat[2][0] * x + mat[2][1] * y + mat[2][2] * z + mat[2][3],
        )

    # Locate HingeFrame -> obj_ctrlSrf -> BladeShell, ShroudShell & colliders
    nodes_by_name: dict[str, Any] = {}
    parent_by_name: dict[str, str] = {}
    collider_names: list[str] = []

    def _walk_find(n: Any, parent_name: str = "") -> None:
        nodes_by_name[n.name] = n
        parent_by_name[n.name] = parent_name
        if n.name.startswith("COL_"):
            collider_names.append(n.name)
            assert not n.has_renderer, f"{cfg.part_id}: collider {n.name} has renderer!"
        for ch in n.children:
            _walk_find(ch, n.name)

    model.root.local_pos = (0.0, 0.0, 0.0)
    _walk_find(model.root)

    for req in (HINGE_FRAME_NAME, CTRL_TRANSFORM_NAME, "ShroudShell", "ShroudHardware", "BladeShell", "BladeHardware"):
        assert req in nodes_by_name, f"{cfg.part_id}: missing required node {req!r}"
    assert parent_by_name[CTRL_TRANSFORM_NAME] == HINGE_FRAME_NAME, (
        f"{cfg.part_id}: {CTRL_TRANSFORM_NAME} parent is {parent_by_name[CTRL_TRANSFORM_NAME]!r}, expected {HINGE_FRAME_NAME!r}"
    )
    assert len(collider_names) >= 5, f"{cfg.part_id}: expected >= 5 colliders, got {collider_names}"

    hframe = nodes_by_name[HINGE_FRAME_NAME]
    ctrl = nodes_by_name[CTRL_TRANSFORM_NAME]
    blade_node = nodes_by_name["BladeShell"]
    assert blade_node.mesh is not None and len(blade_node.mesh.verts) > 0
    assert len(blade_node.mesh.normals) == len(blade_node.mesh.verts)

    # Assert obj_ctrlSrf has exact (0,0,0) local pos and EXACT IDENTITY (0,0,0,1) local rot under HingeFrame!
    pos_err = math.sqrt(sum(v * v for v in ctrl.local_pos))
    assert pos_err < 1e-5, f"{cfg.part_id}: obj_ctrlSrf local_pos={ctrl.local_pos}, expected (0,0,0)"
    # Unity identity quaternion is (0,0,0,+1) or (0,0,0,-1)
    rot_err = min(
        math.sqrt(sum((a - b) ** 2 for a, b in zip(ctrl.local_rot, (0.0, 0.0, 0.0, 1.0)))),
        math.sqrt(sum((a - b) ** 2 for a, b in zip(ctrl.local_rot, (0.0, 0.0, 0.0, -1.0)))),
    )
    assert rot_err < 1e-5, f"{cfg.part_id}: obj_ctrlSrf local_rot={ctrl.local_rot}, expected exact identity (0,0,0,1)!"

    # Check HingeFrame local +X axis in Unity part space == (0, +side, 0) (longitudinal hinge axis!)
    m_hframe = mat4_from_trs(hframe.local_pos, hframe.local_rot, hframe.local_scale)
    o = _mul_pt(m_hframe, (0.0, 0.0, 0.0))
    ex = tuple(_mul_pt(m_hframe, (1.0, 0.0, 0.0))[i] - o[i] for i in range(3))
    expected_ex = (0.0, float(cfg.side), 0.0)
    axis_err = math.sqrt(sum((a - b) ** 2 for a, b in zip(ex, expected_ex)))
    assert axis_err < 1e-4, f"{cfg.part_id}: HingeFrame local +X = {ex}, expected {expected_ex}"

    # Simulate KSP's EXACT ModuleAeroSurface left-multiplication:
    #   ctrlSurface.localRotation = Quaternion.AngleAxis(+deg, Vector3.right) * neutral
    # under HingeFrame (rotates strictly around HingeFrame's +X = (0, +side, 0)!)
    r_hull = cfg.params.hull_radius_m
    v_flat = blade_node.mesh.verts
    blade_pts_local = [(v_flat[i], v_flat[i + 1], v_flat[i + 2]) for i in range(0, len(v_flat), 3)]
    m_blade = mat4_from_trs(blade_node.local_pos, blade_node.local_rot, blade_node.local_scale)

    sweep_stats: dict[str, Any] = {}
    for deg in (0.0, 45.0, 85.0):
        q_dep_local = quat_mul(quat_from_axis_angle((1.0, 0.0, 0.0), deg), ctrl.local_rot)
        m_ctrl_dep = mat4_from_trs(ctrl.local_pos, q_dep_local, ctrl.local_scale)
        m_dep = mat4_mul(mat4_mul(m_hframe, m_ctrl_dep), m_blade)
        pts_u = [_mul_pt(m_dep, pt) for pt in blade_pts_local]
        xs = [pt[0] for pt in pts_u]
        zs = [pt[2] for pt in pts_u]
        min_hull_clr = min(math.hypot(pt[0] + cfg.side * r_hull, pt[2]) - r_hull for pt in pts_u)
        tip_x = max(xs) if cfg.side > 0 else min(xs)
        tip_z = max(zs) if deg == 0.0 else sum(zs) / len(zs)
        assert min_hull_clr >= 0.10, f"{cfg.part_id} @{deg} deg: hull clearance {min_hull_clr*1000:.1f}mm < 100mm!"
        if deg == 0.0:
            assert max(zs) >= 0.85 * cfg.params.blade_span_m, f"{cfg.part_id} @0 deg: blade not folded dorsal (max Z={max(zs):.3f})"
        elif deg == 85.0:
            assert cfg.side * tip_x >= 0.95 * cfg.params.blade_span_m, (
                f"{cfg.part_id} @85 deg: blade swung WRONG WAY! side*tip_x={cfg.side*tip_x:.3f}"
            )
            assert abs(tip_z) <= 0.50, f"{cfg.part_id} @85 deg: blade not coplanar broadside (mean Z={tip_z:.3f})"
        sweep_stats[f"deg_{int(deg)}"] = {
            "min_hull_clr_mm": round(min_hull_clr * 1000.0, 1),
            "tip_x_m": round(tip_x, 3),
            "max_z_m": round(max(zs), 3),
        }

    total_tris = sum(
        (len(n.mesh.submeshes[0]) // 3 if n.mesh.submeshes else 0)
        for n in nodes_by_name.values()
        if n.mesh is not None and n.has_renderer
    )
    return {
        "part_id": cfg.part_id,
        "size_kb": round(mu_path.stat().st_size / 1024.0, 1),
        "materials": len(model.materials),
        "textures": sorted(model.textures),
        "colliders": len(collider_names),
        "render_tris": total_tris,
        "ctrl_axis_unity": [round(v, 5) for v in ex],
        "sweep": sweep_stats,
    }


# ===========================================================================
# Blender 4.2.9 LTS Dual-Atlas Cycles Baker & `.mu` Exporter
# ===========================================================================


def _write_png_rgba(arr: Any, path: Path, *, has_alpha: bool = True) -> None:
    """Write `(H, W, 4)` float32 RGBA (row 0 = V=0) as bit-exact unpremultiplied 8-bit PNG."""
    import numpy as np

    path.parent.mkdir(parents=True, exist_ok=True)
    flipped = np.clip(arr[::-1, :, :], 0.0, 1.0)
    if has_alpha:
        u8 = np.rint(flipped * 255.0).astype(np.uint8)
        h, w, _ = u8.shape
        ct, bpp = 6, 4
    else:
        u8 = np.rint(flipped[:, :, :3] * 255.0).astype(np.uint8)
        h, w, _ = u8.shape
        ct, bpp = 2, 3

    raw = np.concatenate([np.zeros((h, 1), dtype=np.uint8), u8.reshape(h, w * bpp)], axis=1).tobytes()

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, ct, 0, 0, 0)
    idat = zlib.compress(raw, level=6)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b""))


def _linear_to_srgb(arr: Any) -> Any:
    import numpy as np

    c = np.clip(arr, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1.0 / 2.4) - 0.055)


def _compute_deferred_smoothness(rough_arr: Any, metal_arr: Any) -> Any:
    """Exact 1:1 RHF Deferred + KSP/Bumped Specular Smoothness curve."""
    import numpy as np

    rough = np.clip(rough_arr[:, :, 0], 0.0, 1.0)
    metal = np.clip(metal_arr[:, :, 0], 0.0, 1.0)
    return np.clip(np.power(1.0 - rough, 1.25) * (0.45 + 0.55 * metal), 0.065, 0.95)


def _clear_scene_keep_addons() -> None:
    import bpy  # type: ignore[import-not-found]

    scene = bpy.context.scene
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for coll in list(scene.collection.children):
        scene.collection.children.unlink(coll)
    for coll in list(bpy.data.collections):
        if coll.users == 0:
            bpy.data.collections.remove(coll)
    for store in (
        bpy.data.meshes,
        bpy.data.materials,
        bpy.data.lights,
        bpy.data.cameras,
        bpy.data.worlds,
        bpy.data.actions,
        bpy.data.images,
    ):
        for item in list(store):
            if item.users == 0:
                store.remove(item)


def _new_bake_buffer(name: str, size: int, *, fill_rgba: tuple[float, float, float, float]) -> Any:
    import bpy  # type: ignore[import-not-found]
    import numpy as np

    img = bpy.data.images.new(name=name, width=size, height=size, alpha=True, float_buffer=True)
    img.colorspace_settings.name = "Linear Rec.709"
    buf = np.empty((size, size, 4), dtype=np.float32)
    buf[:, :, 0] = fill_rgba[0]
    buf[:, :, 1] = fill_rgba[1]
    buf[:, :, 2] = fill_rgba[2]
    buf[:, :, 3] = fill_rgba[3]
    img.pixels.foreach_set(buf.ravel())
    return img


def _read_image_rgba(img: Any) -> Any:
    import numpy as np

    w, h = img.size
    return np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))


def _bind_bake_target_nodes(mats: Sequence[Any], target_img: Any) -> None:
    for mat in mats:
        if not mat.use_nodes or mat.node_tree is None:
            continue
        nodes = mat.node_tree.nodes
        node = nodes.get("__BAKE_TARGET__")
        if node is None:
            node = nodes.new("ShaderNodeTexImage")
            node.name = "__BAKE_TARGET__"
            node.location = (700, -320)
        node.image = target_img
        for n in nodes:
            n.select = False
        node.select = True
        nodes.active = node


def _route_bsdf_socket_to_emission(mats: Sequence[Any], socket_name: str) -> dict[str, tuple[Any, Any]]:
    saved: dict[str, tuple[Any, Any]] = {}
    for mat in mats:
        if not mat.use_nodes or mat.node_tree is None:
            continue
        nt = mat.node_tree
        nodes = nt.nodes
        links = nt.links
        out_node = next((n for n in nodes if n.type == "OUTPUT_MATERIAL"), None)
        bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
        if out_node is None or bsdf is None:
            continue
        orig_links = list(out_node.inputs["Surface"].links)
        if not orig_links:
            continue
        saved[mat.name] = (out_node, orig_links[0].from_socket)

        emit = nodes.get("__BAKE_EMIT__")
        if emit is None:
            emit = nodes.new("ShaderNodeEmission")
            emit.name = "__BAKE_EMIT__"
            emit.location = (520, -180)
        emit.inputs["Strength"].default_value = 1.0
        for ln in list(emit.inputs["Color"].links):
            links.remove(ln)

        sock = bsdf.inputs.get(socket_name)
        if sock is not None and sock.is_linked:
            links.new(sock.links[0].from_socket, emit.inputs["Color"])
        elif sock is not None:
            val = sock.default_value
            if isinstance(val, (int, float)):
                emit.inputs["Color"].default_value = (float(val), float(val), float(val), 1.0)
            else:
                emit.inputs["Color"].default_value = (float(val[0]), float(val[1]), float(val[2]), 1.0)
        else:
            emit.inputs["Color"].default_value = (0.5, 0.5, 0.5, 1.0)

        for ln in orig_links:
            links.remove(ln)
        links.new(emit.outputs["Emission"], out_node.inputs["Surface"])
    return saved


def _restore_material_outputs(mats: Sequence[Any], saved: dict[str, tuple[Any, Any]]) -> None:
    for mat in mats:
        if not mat.use_nodes or mat.node_tree is None:
            continue
        nt = mat.node_tree
        nodes = nt.nodes
        links = nt.links
        if mat.name in saved:
            out_node, orig_sock = saved[mat.name]
            for ln in list(out_node.inputs["Surface"].links):
                links.remove(ln)
            links.new(orig_sock, out_node.inputs["Surface"])
        emit = nodes.get("__BAKE_EMIT__")
        if emit is not None:
            nodes.remove(emit)


def _run_bake_pass(
    objs: Sequence[Any],
    active_mats: Sequence[Any],
    *,
    tex_size: int,
    bake_type: str,
    samples: int,
    fill_rgba: tuple[float, float, float, float],
    label: str,
    threads: int,
) -> Any:
    import bpy  # type: ignore[import-not-found]

    t0 = time.monotonic()
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.render.threads_mode = "FIXED"
    scene.render.threads = max(1, int(threads))
    scene.cycles.max_bounces = 2
    scene.cycles.diffuse_bounces = 1
    scene.cycles.glossy_bounces = 1
    scene.cycles.ao_bounces = 1

    bake_cfg = scene.render.bake
    bake_cfg.use_selected_to_active = False
    bake_cfg.use_clear = False
    bake_cfg.margin = BAKE_MARGIN
    try:
        bake_cfg.margin_type = "EXTEND"
    except Exception:
        pass
    if bake_type == "NORMAL":
        bake_cfg.normal_space = "TANGENT"
        bake_cfg.normal_r = "POS_X"
        bake_cfg.normal_g = "POS_Y"
        bake_cfg.normal_b = "POS_Z"

    buf = _new_bake_buffer(f"__buf_{label}", tex_size, fill_rgba=fill_rgba)
    _bind_bake_target_nodes(active_mats, buf)

    bpy.ops.object.select_all(action="DESELECT")
    for obj in objs:
        obj.hide_viewport = False
        obj.hide_render = False
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.bake(type=bake_type)

    arr = _read_image_rgba(buf)
    bpy.data.images.remove(buf)
    print(f"[Bake] {label:<28s} ({bake_type:<6s}, {samples:2d} spp, {tex_size}x{tex_size}) in {time.monotonic() - t0:.1f}s")
    return arr


# ---------------------------------------------------------------------------
# Height-in-Meters Emission Shaders -> Crisp OpenGL +Y Normal Maps (1:1 RHF)
# ---------------------------------------------------------------------------


def _build_af50_height_material(name: str, *, kind: str) -> Any:
    """Scalar height-in-meters Emission shader matching materials_pbr.py sub-pixel for sub-pixel.

    ``kind`` in:
      - ``hex_tps``      : 24cm beveled hex ceramic TPS (6.8 mm crisp bevel + per-tile height jitter)
      - ``panel_304l``   : Brushed 304L / composite panel seams, staggered lap joints & paired rivets
      - ``shroud_half``  : Windward 24cm hex TPS + staggered graphite retainer + dorsal smooth panels
      - ``rcc_miter``    : Mitered RCC thermal expansion joints (0.65m pitch) + carbon weave
      - ``seal_braid``   : Bold 24mm diagonal chevron-braided graphite/Inconel labyrinth rope seal
    """
    import bpy  # type: ignore[import-not-found]
    from mods.OOPS_Parts.flaps.materials_pbr import (
        _build_hex_grid_nodes,
        _eval_staggered_hex_split,
        _map_range,
        _math,
        _mix_float,
        _scaled_vector,
        _tex_noise,
        _uv_socket,
    )

    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    emit = nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 1.0
    links.new(emit.outputs["Emission"], out.inputs["Surface"])

    phys_uv = _uv_socket(nodes, "PhysUV")
    sep_p = nodes.new("ShaderNodeSeparateXYZ")
    links.new(phys_uv, sep_p.inputs["Vector"])
    px_m, py_m = sep_p.outputs["X"], sep_p.outputs["Y"]

    def _panel_height(pitch_u: float, pitch_v: float, riv_pitch: float, spanwise: bool) -> Any:
        v_sc = _math(nodes, links, "DIVIDE", py_m, pitch_v)
        row_id = _math(nodes, links, "FLOOR", v_sc)
        v_fr = _math(nodes, links, "FRACT", v_sc)
        d_h = _math(nodes, links, "MINIMUM", v_fr, _math(nodes, links, "SUBTRACT", 1.0, v_fr))

        parity = _math(nodes, links, "MODULO", _math(nodes, links, "ABSOLUTE", row_id), 2.0)
        u_sc = _math(nodes, links, "ADD", _math(nodes, links, "DIVIDE", px_m, pitch_u), _math(nodes, links, "MULTIPLY", parity, 0.5))
        u_fr = _math(nodes, links, "FRACT", u_sc)
        d_v = _math(nodes, links, "MINIMUM", u_fr, _math(nodes, links, "SUBTRACT", 1.0, u_fr))

        h_seam = _map_range(nodes, links, d_h, 0.0, 0.015, 1.0, 0.0, interpolation="SMOOTHSTEP")
        v_seam = _map_range(nodes, links, d_v, 0.0, 0.016, 1.0, 0.0, interpolation="SMOOTHSTEP")

        d_riv_v = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", d_h, 0.048))
        u_riv = _math(nodes, links, "FRACT", _math(nodes, links, "DIVIDE", px_m, riv_pitch))
        d_riv_u = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", u_riv, 0.5))
        du_m = _math(nodes, links, "MULTIPLY", d_riv_u, riv_pitch)
        dv_m = _math(nodes, links, "MULTIPLY", d_riv_v, pitch_v)
        r2 = _math(nodes, links, "ADD", _math(nodes, links, "MULTIPLY", du_m, du_m), _math(nodes, links, "MULTIPLY", dv_m, dv_m))
        riv = _map_range(nodes, links, r2, 0.000024, 0.000088, 1.0, 0.0)

        b_sc = (54.0, 2.2, 1.0) if spanwise else (2.2, 54.0, 1.0)
        brush_n = _tex_noise(nodes, links, _scaled_vector(nodes, links, phys_uv, b_sc), scale=14.0, detail=8.0, roughness=0.64)
        oilcan_n = _tex_noise(nodes, links, phys_uv, scale=1.5, detail=3.0, roughness=0.48)

        h = _math(nodes, links, "MULTIPLY", oilcan_n, 0.00042)
        h = _math(nodes, links, "ADD", h, _math(nodes, links, "MULTIPLY", brush_n, 0.00030))
        h = _math(nodes, links, "ADD", h, _math(nodes, links, "MULTIPLY", h_seam, 0.0022))
        h = _math(nodes, links, "SUBTRACT", h, _math(nodes, links, "MULTIPLY", v_seam, 0.0020))
        h = _math(nodes, links, "ADD", h, _math(nodes, links, "MULTIPLY", riv, 0.0014))
        return h

    def _hex_height() -> tuple[Any, Any, Any]:
        edge_norm, _, _, r_height, cid, gv = _build_hex_grid_nodes(nodes, links, phys_uv, tile_pitch_m=HEX_TILE_PITCH_M)
        tile_h = _map_range(nodes, links, edge_norm, 0.865, 0.958, 1.0, 0.0, interpolation="SMOOTHSTEP")
        jit_h = _map_range(nodes, links, r_height, 0.0, 1.0, 0.88, 1.00)
        grain = _tex_noise(nodes, links, phys_uv, scale=95.0, detail=8.0, roughness=0.68)
        h = _math(
            nodes,
            links,
            "ADD",
            _math(nodes, links, "MULTIPLY", _math(nodes, links, "MULTIPLY", tile_h, jit_h), 0.0068),
            _math(nodes, links, "MULTIPLY", grain, 0.00038),
        )
        return h, cid, gv

    if kind == "hex_tps":
        h_total, _, _ = _hex_height()
    elif kind == "panel_304l":
        h_total = _panel_height(0.76, 0.94, 0.11, spanwise=True)
    elif kind == "shroud_bare":
        h_total = _panel_height(0.68, 0.92, 0.105, spanwise=False)
    elif kind == "shroud_half":
        h_tps, cid, gv = _hex_height()
        is_tps, _, ret_groove, ret_height = _eval_staggered_hex_split(
            nodes, links, cid, gv, seam_center_x=-0.17, stagger_amp_m=0.045, use_abs_x=False
        )
        h_skin = _panel_height(0.68, 0.92, 0.105, spanwise=False)
        h_skin = _math(nodes, links, "ADD", h_skin, _math(nodes, links, "MULTIPLY", ret_height, 0.0028))
        h_skin = _math(nodes, links, "SUBTRACT", h_skin, _math(nodes, links, "MULTIPLY", ret_groove, 0.0024))
        h_total = _mix_float(nodes, links, factor=is_tps, a=h_skin, b=h_tps)
    elif kind == "rcc_miter":
        weave = _tex_noise(nodes, links, phys_uv, scale=110.0, detail=7.0, roughness=0.68)
        jf = _math(nodes, links, "FRACT", _math(nodes, links, "DIVIDE", py_m, 0.65))
        dj = _math(nodes, links, "MINIMUM", jf, _math(nodes, links, "SUBTRACT", 1.0, jf))
        joint = _map_range(nodes, links, dj, 0.0, 0.014, 1.0, 0.0, interpolation="SMOOTHSTEP")
        h_total = _math(
            nodes,
            links,
            "ADD",
            _math(nodes, links, "MULTIPLY", _math(nodes, links, "SUBTRACT", 1.0, joint, clamp=True), 0.0032),
            _math(nodes, links, "MULTIPLY", weave, 0.00028),
        )
    elif kind == "seal_braid":
        uv_pos = _scaled_vector(nodes, links, phys_uv, (1.15, 0.85, 1.0))
        w1 = nodes.new("ShaderNodeTexWave")
        w1.wave_type = "BANDS"
        w1.bands_direction = "DIAGONAL"
        w1.wave_profile = "SIN"
        w1.inputs["Scale"].default_value = 26.0
        w1.inputs["Distortion"].default_value = 0.65
        w1.inputs["Detail"].default_value = 2.0
        links.new(uv_pos, w1.inputs["Vector"])

        uv_neg = _scaled_vector(nodes, links, phys_uv, (-1.15, 0.85, 1.0))
        w2 = nodes.new("ShaderNodeTexWave")
        w2.wave_type = "BANDS"
        w2.bands_direction = "DIAGONAL"
        w2.wave_profile = "SIN"
        w2.inputs["Scale"].default_value = 26.0
        w2.inputs["Distortion"].default_value = 0.65
        w2.inputs["Detail"].default_value = 2.0
        links.new(uv_neg, w2.inputs["Vector"])

        w1_s = _map_range(nodes, links, w1.outputs["Fac"], 0.30, 0.85, 0.0, 1.0, interpolation="SMOOTHSTEP")
        w2_s = _map_range(nodes, links, w2.outputs["Fac"], 0.30, 0.85, 0.0, 1.0, interpolation="SMOOTHSTEP")
        braid = _math(nodes, links, "MAXIMUM", w1_s, w2_s, clamp=True)
        cross = _math(nodes, links, "MULTIPLY", w1_s, w2_s, clamp=True)
        crest = _math(nodes, links, "ADD", _math(nodes, links, "MULTIPLY", braid, 0.72), _math(nodes, links, "MULTIPLY", cross, 0.28), clamp=True)
        fiber = _tex_noise(nodes, links, phys_uv, scale=140.0, detail=6.0, roughness=0.72)
        h_total = _math(
            nodes,
            links,
            "ADD",
            _math(nodes, links, "MULTIPLY", crest, 0.0042),
            _math(nodes, links, "MULTIPLY", fiber, 0.00035),
        )
    else:
        raise ValueError(f"Unknown height kind: {kind!r}")

    h_pos = _math(nodes, links, "ADD", h_total, 0.05)
    comb = nodes.new("ShaderNodeCombineXYZ")
    links.new(h_pos, comb.inputs["X"])
    links.new(h_pos, comb.inputs["Y"])
    links.new(h_pos, comb.inputs["Z"])
    links.new(comb.outputs["Vector"], emit.inputs["Color"])
    return mat


def _height_chart_to_opengl_normal(
    h_arr: Any,
    nrm_dest: Any,
    chart_key: str,
    *,
    strength: float = 1.15,
) -> None:
    """Convert float32 height field inside ``SHELL_CHARTS[chart_key]`` -> OpenGL +Y normal map."""
    import numpy as np

    h_img, w_img, _ = h_arr.shape
    u0, v0, u1, v1 = SHELL_CHARTS[chart_key]
    px0_m, px1_m, py0_m, py1_m = SHELL_PHYS_BOUNDS[chart_key]
    x0 = max(0, int(math.floor(u0 * w_img)))
    x1 = min(w_img, int(math.ceil(u1 * w_img)))
    y0 = max(0, int(math.floor(v0 * h_img)))
    y1 = min(h_img, int(math.ceil(v1 * h_img)))

    h_sub = h_arr[y0:y1, x0:x1, 0].astype(np.float32)
    hp = np.pad(h_sub, 1, mode="edge")
    dh_dx = (
        3.0 * (hp[0:-2, 2:] - hp[0:-2, 0:-2])
        + 10.0 * (hp[1:-1, 2:] - hp[1:-1, 0:-2])
        + 3.0 * (hp[2:, 2:] - hp[2:, 0:-2])
    ) / 32.0
    dh_dy = (
        3.0 * (hp[2:, 0:-2] - hp[0:-2, 0:-2])
        + 10.0 * (hp[2:, 1:-1] - hp[0:-2, 1:-1])
        + 3.0 * (hp[2:, 2:] - hp[0:-2, 2:])
    ) / 32.0

    dx_m = (px1_m - px0_m) / max(1, (x1 - x0))
    dy_m = (py1_m - py0_m) / max(1, (y1 - y0))

    nx = -(dh_dx / dx_m) * strength
    ny = -(dh_dy / dy_m) * strength
    nz = np.ones_like(nx)
    inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    sub_rgb = np.stack([0.5 * (nx * inv_l) + 0.5, 0.5 * (ny * inv_l) + 0.5, 0.5 * (nz * inv_l) + 0.5], axis=2)

    nrm_dest[y0:y1, x0:x1, :3] = sub_rgb
    pad = BAKE_MARGIN
    px0, px1 = max(0, x0 - pad), min(w_img, x1 + pad)
    py0, py1 = max(0, y0 - pad), min(h_img, y1 + pad)
    if x0 > px0:
        nrm_dest[y0:y1, px0:x0, :3] = sub_rgb[:, :1, :]
    if px1 > x1:
        nrm_dest[y0:y1, x1:px1, :3] = sub_rgb[:, -1:, :]
    if y0 > py0:
        nrm_dest[py0:y0, px0:px1, :3] = nrm_dest[y0 : y0 + 1, px0:px1, :3]
    if py1 > y1:
        nrm_dest[y1:py1, px0:px1, :3] = nrm_dest[y1 - 1 : y1, px0:px1, :3]


# ---------------------------------------------------------------------------
# Dual-Atlas Baking (2048x2048 Shell Atlas + 1024x1024 Hardware Atlas)
# ---------------------------------------------------------------------------


def _make_shell_bake_proxies(coll: Any, mats: dict[str, Any]) -> dict[str, Any]:
    """Create 5 separated flat physical-meter UV bake quads covering SHELL_CHARTS exactly."""
    import bmesh  # type: ignore[import-not-found]
    import bpy  # type: ignore[import-not-found]

    mat_map = {
        "blade_wind": mats["blade_windward"],
        "blade_dors": mats["blade_dorsal"],
        "shroud_ext": mats["shroud_skin"],
        "rcc_rim": mats["rcc_graphite"],
        "seal_braid": mats["seal_graphite"],
    }
    proxies: dict[str, Any] = {}
    for idx, (key, (u0, v0, u1, v1)) in enumerate(SHELL_CHARTS.items()):
        px0, px1, py0, py1 = SHELL_PHYS_BOUNDS[key]
        bm = bmesh.new()
        uv_bake = bm.loops.layers.uv.new("UVMap")
        uv_phys = bm.loops.layers.uv.new("PhysUV")
        uv_panel = bm.loops.layers.uv.new("PanelUV")

        # Separate quads widely in Z so AO never bleeds between charts!
        z_sep = idx * 6.0
        w_m = px1 - px0
        h_m = py1 - py0
        vs = [
            bm.verts.new((0.0, 0.0, z_sep)),
            bm.verts.new((w_m, 0.0, z_sep)),
            bm.verts.new((w_m, h_m, z_sep)),
            bm.verts.new((0.0, h_m, z_sep)),
        ]
        f = bm.faces.new(vs)
        f.material_index = 0

        # PanelUV ranges matched 1:1 to builder.py!
        if key in ("blade_wind", "blade_dors"):
            pan_quad = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        elif key == "shroud_ext":
            hb = 0.5 * AF50_AFT.bay_length_m
            pan_quad = [(0.0, py0 / hb), (1.0, py0 / hb), (1.0, py1 / hb), (0.0, py1 / hb)]
        else:
            pan_quad = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]

        bake_quad = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
        phys_quad = [(px0, py0), (px1, py0), (px1, py1), (px0, py1)]
        for loop, ub, up, un in zip(f.loops, bake_quad, phys_quad, pan_quad):
            loop[uv_bake].uv = ub
            loop[uv_phys].uv = up
            loop[uv_panel].uv = un

        mesh = bpy.data.meshes.new(f"Proxy_{key}")
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(mat_map[key])
        mesh.uv_layers["UVMap"].active = True
        mesh.uv_layers["UVMap"].active_render = True
        obj = bpy.data.objects.new(f"Proxy_{key}", mesh)
        coll.objects.link(obj)
        proxies[key] = obj
    return proxies


def _bake_all_shell_textures(threads: int) -> dict[str, Any]:
    """Bake all 5 2048x2048 DIFF+AlphaSmoothness and 3 2048x2048 OpenGL +Y NRM maps."""
    import bpy  # type: ignore[import-not-found]
    import numpy as np
    from mods.OOPS_Parts.flaps.materials_pbr import apply_finish_variant, create_phase2_materials

    _clear_scene_keep_addons()
    coll = bpy.data.collections.new("ShellBake")
    bpy.context.scene.collection.children.link(coll)
    mats = create_phase2_materials("StarshipTPS", hull_radius_m=2.50, hull_tps_wrap_deg=11.25)
    proxies = _make_shell_bake_proxies(coll, mats)
    objs = list(proxies.values())
    active_mats = list({o.data.materials[0] for o in objs})

    # Clean subtle AO gain (matched to RHF 0.86 + 0.14*AO)
    ao_gain = 1.0  # Flat physical proxies have AO=1.0; local shader AO already embedded in Base Color!

    # 1. Bake 3 Crisp Height-Derived OpenGL +Y Normal Sets (half_tps, full_tps, bare_metal)
    h_hex = _build_af50_height_material("__H_Hex", kind="hex_tps")
    h_304l = _build_af50_height_material("__H_304L", kind="panel_304l")
    h_shroud_half = _build_af50_height_material("__H_ShroudHalf", kind="shroud_half")
    h_shroud_bare = _build_af50_height_material("__H_ShroudBare", kind="shroud_bare")
    h_rcc = _build_af50_height_material("__H_RCC", kind="rcc_miter")
    h_seal = _build_af50_height_material("__H_Seal", kind="seal_braid")

    nrm_sets = (
        (
            NRM_HALF_TPS,
            {"blade_wind": h_hex, "blade_dors": h_304l, "shroud_ext": h_shroud_half, "rcc_rim": h_rcc, "seal_braid": h_seal},
        ),
        (
            NRM_FULL_TPS,
            {"blade_wind": h_hex, "blade_dors": h_hex, "shroud_ext": h_hex, "rcc_rim": h_rcc, "seal_braid": h_seal},
        ),
        (
            NRM_BARE_METAL,
            {"blade_wind": h_304l, "blade_dors": h_304l, "shroud_ext": h_shroud_bare, "rcc_rim": h_shroud_bare, "seal_braid": h_seal},
        ),
    )

    stats: dict[str, Any] = {}
    saved_proxy_mats = {k: o.data.materials[0] for k, o in proxies.items()}
    for stem, h_assign in nrm_sets:
        for k, hm in h_assign.items():
            proxies[k].data.materials[0] = hm
        h_mats = list({hm for hm in h_assign.values()})
        h_arr = _run_bake_pass(
            objs,
            h_mats,
            tex_size=SHELL_TEX_SIZE,
            bake_type="EMIT",
            samples=6,
            fill_rgba=(0.05, 0.05, 0.05, 1.0),
            label=f"{stem}_H",
            threads=threads,
        )
        nrm_out = np.ones((SHELL_TEX_SIZE, SHELL_TEX_SIZE, 4), dtype=np.float32)
        nrm_out[:, :, 0] = 0.5
        nrm_out[:, :, 1] = 0.5
        nrm_out[:, :, 2] = 1.0
        for k in SHELL_CHARTS:
            str_k = 1.35 if k == "seal_braid" else 1.15
            _height_chart_to_opengl_normal(h_arr, nrm_out, k, strength=str_k)
        out_p = STAGE_PKG_DIR / f"{stem}.png"
        _write_png_rgba(nrm_out, out_p, has_alpha=False)
        stats[stem] = {
            "r_std": round(float(nrm_out[:, :, 0].std()), 4),
            "g_std": round(float(nrm_out[:, :, 1].std()), 4),
        }

    for k, sm in saved_proxy_mats.items():
        proxies[k].data.materials[0] = sm
    for hm in (h_hex, h_304l, h_shroud_half, h_shroud_bare, h_rcc, h_seal):
        bpy.data.materials.remove(hm)

    # 2. Bake 5 Finish DIFF + Deferred Smoothness Alpha Atlases (1:1 RHF Curve!)
    diff_specs = (
        ("StarshipTPS", DIFF_STARSHIP),
        ("ReStockWhite", DIFF_RESTOCK),
        ("ReStockClean", DIFF_RESTOCK_CLEAN),
        ("DarkThermal", DIFF_DARK),
        ("BareStainless", DIFF_BARE),
    )
    for fin_key, stem in diff_specs:
        apply_finish_variant(fin_key, mats, hull_radius_m=2.50, hull_tps_wrap_deg=11.25)

        saved = _route_bsdf_socket_to_emission(active_mats, "Base Color")
        try:
            albedo_lin = _run_bake_pass(
                objs, active_mats, tex_size=SHELL_TEX_SIZE, bake_type="EMIT", samples=6,
                fill_rgba=(0.04, 0.042, 0.048, 1.0), label=f"{stem}_rgb", threads=threads,
            )
        finally:
            _restore_material_outputs(active_mats, saved)

        saved = _route_bsdf_socket_to_emission(active_mats, "Roughness")
        try:
            rough_arr = _run_bake_pass(
                objs, active_mats, tex_size=SHELL_TEX_SIZE, bake_type="EMIT", samples=4,
                fill_rgba=(0.55, 0.55, 0.55, 1.0), label=f"{stem}_rgh", threads=threads,
            )
        finally:
            _restore_material_outputs(active_mats, saved)

        saved = _route_bsdf_socket_to_emission(active_mats, "Metallic")
        try:
            metal_arr = _run_bake_pass(
                objs, active_mats, tex_size=SHELL_TEX_SIZE, bake_type="EMIT", samples=4,
                fill_rgba=(0.15, 0.15, 0.15, 1.0), label=f"{stem}_met", threads=threads,
            )
        finally:
            _restore_material_outputs(active_mats, saved)

        # Match RHF's subtle 0.96 average AO factor on flat proxy faces so sRGB levels align 1:1 with RHF-50!
        rgb_srgb = _linear_to_srgb(albedo_lin[:, :, :3] * (0.96 * ao_gain))
        smoothness = _compute_deferred_smoothness(rough_arr, metal_arr)

        rgba = np.empty((SHELL_TEX_SIZE, SHELL_TEX_SIZE, 4), dtype=np.float32)
        rgba[:, :, :3] = rgb_srgb
        rgba[:, :, 3] = smoothness
        out_p = STAGE_PKG_DIR / f"{stem}.png"
        _write_png_rgba(rgba, out_p, has_alpha=True)

        a_u8 = smoothness * 255.0
        # Measure dorsal blade chart mean RGB + Smoothness for direct parity verification vs RHF-50
        u0, v0, u1, v1 = SHELL_CHARTS["blade_dors"]
        patch = rgba[int(v0 * SHELL_TEX_SIZE) : int(v1 * SHELL_TEX_SIZE), int(u0 * SHELL_TEX_SIZE) : int(u1 * SHELL_TEX_SIZE)]
        stats[stem] = {
            "dorsal_rgb_mean": [round(float(patch[:, :, c].mean() * 255.0), 1) for c in range(3)],
            "dorsal_smooth_mean": round(float(patch[:, :, 3].mean() * 255.0), 1),
            "alpha_min_mean_max": [round(float(a_u8.min()), 1), round(float(a_u8.mean()), 1), round(float(a_u8.max()), 1)],
        }
        print(
            f"[Bake] {out_p.name:<30s} DorsalRGB={stats[stem]['dorsal_rgb_mean']} "
            f"DorsalSmooth={stats[stem]['dorsal_smooth_mean']} Alpha={stats[stem]['alpha_min_mean_max']}"
        )

    return stats


def _bake_all_hw_textures(threads: int) -> dict[str, Any]:
    """Bake 1024x1024 Flight DIFF, Dark DIFF & boosted OpenGL +Y NRM maps for AF50_HardwareMat."""
    import bmesh  # type: ignore[import-not-found]
    import bpy  # type: ignore[import-not-found]
    import numpy as np
    from mods.OOPS_Parts.flaps.materials_pbr import apply_finish_variant, create_phase2_materials

    _clear_scene_keep_addons()
    coll = bpy.data.collections.new("HardwareBake")
    bpy.context.scene.collection.children.link(coll)
    mats = create_phase2_materials("StarshipTPS", hull_radius_m=2.50, hull_tps_wrap_deg=11.25)

    # Create 6 chamfered 3D hardware swatch slabs (one per HW_CHARTS tile) so ShaderNodeBevel + AO bake authentically!
    objs: list[Any] = []
    for idx, (key, (u0, v0, u1, v1)) in enumerate(HW_CHARTS.items()):
        bm = bmesh.new()
        uv_bake = bm.loops.layers.uv.new("UVMap")
        uv_phys = bm.loops.layers.uv.new("PhysUV")

        # 3D beveled CNC block (0.45 x 0.45 x 0.08 m) with top face mapped strictly onto [u0..u1, v0..v1]
        z0 = idx * 3.0
        half = 0.22
        thick = 0.07
        pts = [
            (-half, -half, z0), (+half, -half, z0), (+half, +half, z0), (-half, +half, z0),
            (-half, -half, z0 + thick), (+half, -half, z0 + thick), (+half, +half, z0 + thick), (-half, +half, z0 + thick),
        ]
        vs = [bm.verts.new(p) for p in pts]
        top_f = bm.faces.new((vs[4], vs[5], vs[6], vs[7]))
        bm.faces.new((vs[0], vs[3], vs[2], vs[1]))
        for a, b, c, d in ((0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            bm.faces.new((vs[a], vs[b], vs[c], vs[d]))

        # Bevel top perimeter slightly so ShaderNodeBevel catches genuine silver chamfer edges inside the tile!
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.normal_update()
        res = bmesh.ops.bevel(
            bm,
            geom=list(top_f.edges),
            offset=0.012,
            offset_type="OFFSET",
            segments=2,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
        _ = res
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.normal_update()

        # Project all top-facing polygons cleanly onto [u0..u1, v0..v1] (downward faces collapse to tiny corner)
        for f in bm.faces:
            f.material_index = 0
            f.smooth = True
            is_up = f.normal.z > 0.25
            for loop in f.loops:
                co = loop.vert.co
                loop[uv_phys].uv = (co.x, co.y)
                if is_up:
                    fu = max(0.0, min(1.0, (co.x + half) / (2.0 * half)))
                    fv = max(0.0, min(1.0, (co.y + half) / (2.0 * half)))
                    loop[uv_bake].uv = (u0 + fu * (u1 - u0), v0 + fv * (v1 - v0))
                else:
                    loop[uv_bake].uv = (0.002, 0.002)

        mesh = bpy.data.meshes.new(f"HW_Swatch_{key}")
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(mats[key])
        mesh.uv_layers["UVMap"].active = True
        mesh.uv_layers["UVMap"].active_render = True
        obj = bpy.data.objects.new(f"HW_Swatch_{key}", mesh)
        coll.objects.link(obj)
        objs.append(obj)

    active_mats = [o.data.materials[0] for o in objs]

    ao_arr = _run_bake_pass(
        objs, active_mats, tex_size=HW_TEX_SIZE, bake_type="AO", samples=16,
        fill_rgba=(1.0, 1.0, 1.0, 1.0), label="af50_hw_AO", threads=threads,
    )
    ao_gain = 0.80 + 0.20 * np.clip(ao_arr[:, :, :1], 0.0, 1.0)

    apply_finish_variant("StarshipTPS", mats, hull_radius_m=2.50, hull_tps_wrap_deg=11.25)
    nrm_raw = _run_bake_pass(
        objs, active_mats, tex_size=HW_TEX_SIZE, bake_type="NORMAL", samples=4,
        fill_rgba=(0.5, 0.5, 1.0, 1.0), label=HW_NRM, threads=threads,
    )
    nx = (nrm_raw[:, :, 0] * 2.0 - 1.0) * 1.6
    ny = (nrm_raw[:, :, 1] * 2.0 - 1.0) * 1.6
    nz = np.maximum(0.05, nrm_raw[:, :, 2] * 2.0 - 1.0)
    inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    nrm_out = np.ones((HW_TEX_SIZE, HW_TEX_SIZE, 4), dtype=np.float32)
    nrm_out[:, :, 0] = np.clip(0.5 * (nx * inv_l) + 0.5, 0.0, 1.0)
    nrm_out[:, :, 1] = np.clip(0.5 * (ny * inv_l) + 0.5, 0.0, 1.0)
    nrm_out[:, :, 2] = np.clip(0.5 * (nz * inv_l) + 0.5, 0.0, 1.0)
    _write_png_rgba(nrm_out, STAGE_PKG_DIR / f"{HW_NRM}.png", has_alpha=False)

    stats: dict[str, Any] = {}
    for fin_key, stem in (("StarshipTPS", HW_FLIGHT), ("DarkThermal", HW_DARK)):
        apply_finish_variant(fin_key, mats, hull_radius_m=2.50, hull_tps_wrap_deg=11.25)

        saved = _route_bsdf_socket_to_emission(active_mats, "Base Color")
        try:
            albedo_lin = _run_bake_pass(
                objs, active_mats, tex_size=HW_TEX_SIZE, bake_type="EMIT", samples=8,
                fill_rgba=(0.14, 0.15, 0.17, 1.0), label=f"{stem}_rgb", threads=threads,
            )
        finally:
            _restore_material_outputs(active_mats, saved)

        saved = _route_bsdf_socket_to_emission(active_mats, "Roughness")
        try:
            rough_arr = _run_bake_pass(
                objs, active_mats, tex_size=HW_TEX_SIZE, bake_type="EMIT", samples=4,
                fill_rgba=(0.34, 0.34, 0.34, 1.0), label=f"{stem}_rgh", threads=threads,
            )
        finally:
            _restore_material_outputs(active_mats, saved)

        saved = _route_bsdf_socket_to_emission(active_mats, "Metallic")
        try:
            metal_arr = _run_bake_pass(
                objs, active_mats, tex_size=HW_TEX_SIZE, bake_type="EMIT", samples=4,
                fill_rgba=(0.86, 0.86, 0.86, 1.0), label=f"{stem}_met", threads=threads,
            )
        finally:
            _restore_material_outputs(active_mats, saved)

        rgb_srgb = _linear_to_srgb(albedo_lin[:, :, :3] * ao_gain)
        smoothness = _compute_deferred_smoothness(rough_arr, metal_arr)

        rgba = np.empty((HW_TEX_SIZE, HW_TEX_SIZE, 4), dtype=np.float32)
        rgba[:, :, :3] = rgb_srgb
        rgba[:, :, 3] = smoothness
        out_p = STAGE_PKG_DIR / f"{stem}.png"
        _write_png_rgba(rgba, out_p, has_alpha=True)

        a_u8 = smoothness * 255.0
        stats[stem] = {
            "rgb_mean": [round(float(rgb_srgb[:, :, c].mean() * 255.0), 1) for c in range(3)],
            "alpha_min_mean_max": [round(float(a_u8.min()), 1), round(float(a_u8.mean()), 1), round(float(a_u8.max()), 1)],
        }
        print(f"[Bake] {out_p.name:<30s} RGB={stats[stem]['rgb_mean']} Alpha={stats[stem]['alpha_min_mean_max']}")

    return stats


# ---------------------------------------------------------------------------
# Export Mesh Assembly, Exact Analytical UV Remapping, Colliders & `.mu` Write
# ---------------------------------------------------------------------------


def _create_ksp_bumped_spec_mat(
    mat_name: str,
    diff_stem: str,
    nrm_stem: str,
    *,
    spec_rgb: float = 0.72,
    shininess: float = 0.58,
) -> Any:
    import bpy  # type: ignore[import-not-found]

    mat = bpy.data.materials.new(name=mat_name)
    mat.use_nodes = False
    mp = mat.mumatprop
    mp.name = mat_name
    mp.shaderName = "KSP/Bumped Specular"

    c_main = mp.color.properties.add()
    c_main.name = "_Color"
    c_main.value = (1.0, 1.0, 1.0, 1.0)

    c_spec = mp.color.properties.add()
    c_spec.name = "_SpecColor"
    c_spec.value = (spec_rgb, spec_rgb, spec_rgb, 1.0)

    f_shin = mp.float3.properties.add()
    f_shin.name = "_Shininess"
    f_shin.value = shininess

    f_opac = mp.float3.properties.add()
    f_opac.name = "_Opacity"
    f_opac.value = 1.0

    t_main = mp.texture.properties.add()
    t_main.name = "_MainTex"
    t_main.tex = diff_stem
    t_main.type = False
    t_main.scale = (1.0, 1.0)
    t_main.offset = (0.0, 0.0)

    t_bump = mp.texture.properties.add()
    t_bump.name = "_BumpMap"
    t_bump.tex = nrm_stem
    t_bump.type = True
    t_bump.scale = (1.0, 1.0)
    t_bump.offset = (0.0, 0.0)
    return mat


def _map_phys_to_shell_uv(chart_key: str, u_phys: float, v_phys: float) -> tuple[float, float]:
    u0, v0, u1, v1 = SHELL_CHARTS[chart_key]
    px0, px1, py0, py1 = SHELL_PHYS_BOUNDS[chart_key]
    if chart_key == "seal_braid":
        # Exact triangle-wave bounce every 0.75m along the rope seal so UVs never jump backwards across a quad!
        fu = max(0.0, min(1.0, (u_phys - px0) / max(px1 - px0, 1e-6)))
        period = 2.0 * (py1 - py0)
        t = ((v_phys - AF50_AFT.bay_z_aft) % period) / period
        fv = 2.0 * t if t <= 0.5 else 2.0 * (1.0 - t)
    else:
        fu = max(0.002, min(0.998, (u_phys - px0) / max(px1 - px0, 1e-6)))
        fv = max(0.002, min(0.998, (v_phys - py0) / max(py1 - py0, 1e-6)))
    return (u0 + fu * (u1 - u0), v0 + fv * (v1 - v0))


def _map_hw_face_uvs(chart_key: str, face: Any, uv_layer: Any, *, box_span_m: float = 0.44) -> None:
    """Deterministic triplanar UV projection into the exact 1024x1024 hardware swatch tile."""
    u0, v0, u1, v1 = HW_CHARTS[chart_key]
    pad_u = 0.04 * (u1 - u0)
    pad_v = 0.04 * (v1 - v0)
    ua, ub = u0 + pad_u, u1 - pad_u
    va, vb = v0 + pad_v, v1 - pad_v

    nx, ny, nz = abs(face.normal.x), abs(face.normal.y), abs(face.normal.z)
    # Center local triplanar coords on face centroid so every face stays cleanly inside its tile!
    c = face.calc_center_median()
    inv = 1.0 / max(box_span_m, 1e-4)
    for loop in face.loops:
        d = loop.vert.co - c
        if nx >= ny and nx >= nz:
            pu, pv = d.y * inv + 0.5, d.z * inv + 0.5
        elif ny >= nx and ny >= nz:
            pu, pv = d.x * inv + 0.5, d.z * inv + 0.5
        else:
            pu, pv = d.x * inv + 0.5, d.y * inv + 0.5
        fu = max(0.0, min(1.0, pu))
        fv = max(0.0, min(1.0, pv))
        loop[uv_layer].uv = (ua + fu * (ub - ua), va + fv * (vb - va))


def _eval_and_split_to_shell_and_hw(
    objs: Sequence[Any],
    *,
    mat_to_atlas: dict[str, tuple[str, str]],
    xform_fn: Any,
    shell_name: str,
    hw_name: str,
    shell_mat: Any,
    hw_mat: Any,
    coll: Any,
    parent: Any,
) -> tuple[Any, Any]:
    """Bake modifiers (`EdgeSplit`/`Subsurf`), remap to analytical Shell/Hardware UVs, triangulate & merge."""
    import bmesh  # type: ignore[import-not-found]
    import bpy  # type: ignore[import-not-found]

    depsgraph = bpy.context.evaluated_depsgraph_get()
    bm_sh = bmesh.new()
    uv_sh = bm_sh.loops.layers.uv.new("UVMap")
    bm_hw = bmesh.new()
    uv_hw = bm_hw.loops.layers.uv.new("UVMap")

    for obj in objs:
        eval_obj = obj.evaluated_get(depsgraph)
        me_eval = eval_obj.to_mesh()
        bm_src = bmesh.new()
        bm_src.from_mesh(me_eval)
        eval_obj.to_mesh_clear()

        bm_src.faces.ensure_lookup_table()
        phys_layer = bm_src.loops.layers.uv.get("PhysUV")
        mat_names = [m.name if m is not None else "" for m in obj.data.materials]

        # Pre-transform vertices into target parent-local Blender space
        for v in bm_src.verts:
            v.co = xform_fn(v.co)
        bm_src.normal_update()

        for f in bm_src.faces:
            mname = mat_names[f.material_index] if f.material_index < len(mat_names) else ""
            atlas_kind, chart_key = mat_to_atlas.get(mname, ("hw", "pocket_dark"))
            dst_bm = bm_sh if atlas_kind == "shell" else bm_hw
            dst_uv = uv_sh if atlas_kind == "shell" else uv_hw

            new_vs = [dst_bm.verts.new(v.co.copy()) for v in f.verts]
            try:
                nf = dst_bm.faces.new(new_vs)
            except ValueError:
                continue
            nf.smooth = f.smooth
            nf.material_index = 0

            if atlas_kind == "shell":
                for sl, dl in zip(f.loops, nf.loops):
                    if phys_layer is not None:
                        up, vp = sl[phys_layer].uv
                    else:
                        up, vp = sl.vert.co.x, sl.vert.co.z
                    dl[dst_uv].uv = _map_phys_to_shell_uv(chart_key, float(up), float(vp))
            else:
                nf.normal_update()
                _map_hw_face_uvs(chart_key, nf, dst_uv)

        bm_src.free()

    def _finish(bm: Any, name: str, mat: Any) -> Any:
        # Triangulate all ngons/quads cleanly so Unity & io_object_mu export exact consistent winding!
        bmesh.ops.triangulate(bm, faces=bm.faces)
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(mat)
        mesh.uv_layers["UVMap"].active = True
        mesh.uv_layers["UVMap"].active_render = True
        if len(mesh.polygons) > 0:
            mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
            mesh.polygons.foreach_set("material_index", [0] * len(mesh.polygons))
        mesh.calc_loop_triangles()
        mesh.update()
        o = bpy.data.objects.new(name, mesh)
        o.parent = parent
        coll.objects.link(o)
        return o

    return _finish(bm_sh, shell_name, shell_mat), _finish(bm_hw, hw_name, hw_mat)


def _make_empty(
    name: str,
    coll: Any,
    parent: Any = None,
    *,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_quat: tuple[float, float, float, float] | None = None,
) -> Any:
    import bpy  # type: ignore[import-not-found]
    from mathutils import Quaternion, Vector  # type: ignore[import-not-found]

    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = "PLAIN_AXES"
    obj.empty_display_size = 0.20
    obj.rotation_mode = "QUATERNION"
    obj.location = Vector(location)
    if rotation_quat is not None:
        obj.rotation_quaternion = Quaternion(rotation_quat).normalized()
    coll.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


def _make_box_collider(
    name: str,
    coll: Any,
    parent: Any,
    *,
    size: tuple[float, float, float],
    location: tuple[float, float, float],
    rotation_quat: tuple[float, float, float, float] | None = None,
) -> Any:
    import bpy  # type: ignore[import-not-found]

    col = _make_empty(name, coll, parent, location=location, rotation_quat=rotation_quat)
    bpy.context.view_layer.objects.active = col
    mp = col.muproperties
    mp.collider = "MU_COL_BOX"
    mp.isTrigger = False
    mp.separate = True
    mp.size = size
    mp.center = (0.0, 0.0, 0.0)
    return col


def _export_single_af_part(cfg: AFPartConfig) -> dict[str, Any]:
    """Build, UV-map, assemble hierarchy + colliders, export `.mu`, write `.cfg`, and audit binary."""
    import bpy  # type: ignore[import-not-found]
    from mathutils import Quaternion, Vector  # type: ignore[import-not-found]
    from io_object_mu.export_mu import export_object  # type: ignore[import-not-found]
    from mods.OOPS_Parts.flaps.builder import build_flap_assembly
    from mods.OOPS_Parts.flaps.kinematics import blade_chord_bounds_z, blade_phi_rad
    from mods.OOPS_Parts.flaps.materials_pbr import create_phase2_materials

    t0 = time.monotonic()
    _clear_scene_keep_addons()
    p = cfg.params
    side = cfg.side

    # 1. Build Phase 2 source geometry at exact 0 deg folded-dorsal rest pose
    src_coll = bpy.data.collections.new("SourceBuild")
    bpy.context.scene.collection.children.link(src_coll)
    p2_mats = create_phase2_materials("StarshipTPS", hull_radius_m=p.hull_radius_m)
    rig = build_flap_assembly(p, side, z_offset=0.0, coll=src_coll, mats=p2_mats, deploy_deg=0.0)
    bpy.context.view_layer.update()

    # Material-name -> (atlas_kind, chart_key) routing table
    mat_to_atlas: dict[str, tuple[str, str]] = {
        p2_mats["shroud_skin"].name: ("shell", "shroud_ext"),
        p2_mats["blade_windward"].name: ("shell", "blade_wind"),
        p2_mats["blade_dorsal"].name: ("shell", "blade_dors"),
        p2_mats["rcc_graphite"].name: ("shell", "rcc_rim"),
        p2_mats["seal_graphite"].name: ("shell", "seal_braid"),
        p2_mats["ti_knuckle"].name: ("hw", "ti_knuckle"),
        p2_mats["hatch_plate"].name: ("hw", "hatch_plate"),
        p2_mats["mos2_pin"].name: ("hw", "mos2_pin"),
        p2_mats["pocket_bulkhead"].name: ("hw", "pocket_bulkhead"),
        p2_mats["pocket_dark"].name: ("hw", "pocket_dark"),
        p2_mats["bolt_steel"].name: ("hw", "bolt_steel"),
    }

    # 2. Create locked export hierarchy & KSP/Bumped Specular dual materials
    exp_coll = bpy.data.collections.new(f"Export_{cfg.part_id}")
    bpy.context.scene.collection.children.link(exp_coll)
    shell_mat = _create_ksp_bumped_spec_mat(SHELL_MAT_NAME, DIFF_STARSHIP, NRM_HALF_TPS, spec_rgb=0.72, shininess=0.58)
    hw_mat = _create_ksp_bumped_spec_mat(HW_MAT_NAME, HW_FLIGHT, HW_NRM, spec_rgb=0.80, shininess=0.65)

    root_obj = _make_empty(cfg.model_node, exp_coll)
    saddle_shift = Vector((-side * p.hull_radius_m, 0.0, 0.0))

    q_ctrl = Quaternion(cfg.ctrl_quat_blender_wxyz).normalized()
    q_ctrl_inv = q_ctrl.inverted()
    # Static HingeFrame parent carries the exact longitudinal hinge-axis rotation so KSP's
    # `ctrlSurface.localRotation = Quaternion.AngleAxis(deflection, Vector3.right) * neutral`
    # rotates strictly around HingeFrame's +X = (0, +side, 0) while obj_ctrlSrf stays exact identity!
    hinge_frame = _make_empty(
        HINGE_FRAME_NAME,
        exp_coll,
        root_obj,
        location=(side * p.pivot_radial_offset_m, p.pivot_y_m, 0.0),
        rotation_quat=cfg.ctrl_quat_blender_wxyz,
    )
    ctrl_obj = _make_empty(
        CTRL_TRANSFORM_NAME,
        exp_coll,
        hinge_frame,
        location=(0.0, 0.0, 0.0),
        rotation_quat=(1.0, 0.0, 0.0, 0.0),
    )

    # Stationary meshes: shroud + seal + hatches + hinge pin + shroud knuckles (shifted so saddle R=2.50m sits at X=0!)
    stat_objs = [rig.shroud_obj, rig.seal_obj, *rig.hatch_objs, rig.hinge_objs[0], rig.hinge_objs[1]]
    _eval_and_split_to_shell_and_hw(
        stat_objs,
        mat_to_atlas=mat_to_atlas,
        xform_fn=lambda co: co + saddle_shift,
        shell_name="ShroudShell",
        hw_name="ShroudHardware",
        shell_mat=shell_mat,
        hw_mat=hw_mat,
        coll=exp_coll,
        parent=root_obj,
    )

    # Rotating meshes: FlapBlade + BladeKnuckles (already in unrotated pivot-local coords -> apply q_ctrl_inv!)
    rot_objs = [rig.blade_obj, rig.hinge_objs[2]]
    _eval_and_split_to_shell_and_hw(
        rot_objs,
        mat_to_atlas=mat_to_atlas,
        xform_fn=lambda co: q_ctrl_inv @ co,
        shell_name="BladeShell",
        hw_name="BladeHardware",
        shell_mat=shell_mat,
        hw_mat=hw_mat,
        coll=exp_coll,
        parent=ctrl_obj,
    )

    # 3. Rigid Primitive Box Colliders (stationary shroud + rotating blade, zero hull/shroud interference!)
    # Note: io_object_mu BoxCollider `size` is in local Blender (X, Y, Z) -> exported to Unity (X, Z, Y) automatically.
    _make_box_collider(
        "COL_Shroud_Main",
        exp_coll,
        root_obj,
        size=(0.24, 0.72, p.bay_length_m),
        location=(side * 0.14, p.pivot_y_m + 0.06, 0.0),
    )
    _make_box_collider(
        "COL_Shroud_Fore",
        exp_coll,
        root_obj,
        size=(0.20, 0.52, p.shroud_fore_cone_m * 0.75),
        location=(side * 0.12, p.pivot_y_m + 0.04, p.bay_z_fore + 0.42 * p.shroud_fore_cone_m),
    )
    _make_box_collider(
        "COL_Shroud_Aft",
        exp_coll,
        root_obj,
        size=(0.18, 0.48, p.shroud_aft_cone_m * 0.72),
        location=(side * 0.11, p.pivot_y_m + 0.04, p.bay_z_aft - 0.40 * p.shroud_aft_cone_m),
    )

    # Two blade box colliders inside obj_ctrlSrf (inboard root half + outboard swept half, starting at s >= 0.16m)
    phi0 = blade_phi_rad(0.0)
    c0, s0 = math.cos(phi0), math.sin(phi0)
    for tag, s_a, s_b, thick in (
        ("COL_Blade_Inboard", 0.16, 0.55 * p.blade_span_m, 1.55 * p.hinge_barrel_r_m),
        ("COL_Blade_Outboard", 0.55 * p.blade_span_m, p.blade_span_m - 0.06, 1.15 * p.tip_thickness_m),
    ):
        s_mid = 0.5 * (s_a + s_b)
        za, zf = blade_chord_bounds_z(p, s_mid)
        z_mid = 0.5 * (za + zf)
        chord_len = max(0.3, (zf - za) * 0.90)
        span_len = max(0.2, s_b - s_a)
        # Pivot-local center before q_ctrl_inv:
        n_mid = -0.15 * p.hinge_barrel_r_m
        p_piv = Vector((side * (s_mid * c0 - n_mid * s0), s_mid * s0 + n_mid * c0, z_mid))
        loc_ctrl = q_ctrl_inv @ p_piv
        # Orientation aligning box X along span and box Y along blade normal in pivot space, then left-multiplied by q_ctrl_inv!
        q_blade_piv = Quaternion((0.0, 0.0, 1.0), side * phi0)
        q_col = (q_ctrl_inv @ q_blade_piv).normalized()
        _make_box_collider(
            tag,
            exp_coll,
            ctrl_obj,
            size=(span_len, thick, chord_len),
            location=(loc_ctrl.x, loc_ctrl.y, loc_ctrl.z),
            rotation_quat=(q_col.w, q_col.x, q_col.y, q_col.z),
        )

    # Remove source build objects cleanly before export
    for o in list(src_coll.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    bpy.data.collections.remove(src_coll)
    bpy.context.view_layer.update()

    # 4. Export `.mu` & write `.cfg`
    STAGE_PKG_DIR.mkdir(parents=True, exist_ok=True)
    mu = export_object(root_obj, str(cfg.mu_stage_path))
    for lvl, msg in mu.messages:
        print(f"  [io_object_mu {lvl}] {cfg.part_id}: {msg}")

    cfg_text = render_af_part_cfg(cfg)
    validate_af_cfg(cfg, cfg_text)
    cfg.cfg_stage_path.write_text(cfg_text, encoding="utf-8")

    # 5. Binary `.mu` verification via tools/mu_parser.py
    audit = verify_exported_mu(cfg, cfg.mu_stage_path)
    print(
        f"[Export OK] {cfg.part_id} ({audit['size_kb']} KB, {audit['render_tris']} tris, "
        f"{audit['colliders']} cols, ctrlX={audit['ctrl_axis_unity']}, "
        f"clr0={audit['sweep']['deg_0']['min_hull_clr_mm']}mm, clr85={audit['sweep']['deg_85']['min_hull_clr_mm']}mm) "
        f"in {time.monotonic() - t0:.1f}s"
    )
    return audit


def export_af50_hero_package(*, threads: int, skip_bake: bool = False, stage_only: bool = False) -> dict[str, Any]:
    import addon_utils  # type: ignore[import-not-found]

    t_all = time.monotonic()
    validate_uv_chart_layouts()
    STAGE_PKG_DIR.mkdir(parents=True, exist_ok=True)
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)

    shell_stats: dict[str, Any] = {}
    hw_stats: dict[str, Any] = {}
    if not skip_bake:
        shell_stats = _bake_all_shell_textures(threads=threads)
        hw_stats = _bake_all_hw_textures(threads=threads)

    part_audits = [_export_single_af_part(cfg) for cfg in AF50_PARTS]

    # Write colocated VABOrganizer :FINAL patch
    vab_cfg_path = STAGE_PKG_DIR / "OOPS_Flaps_VABOrganizer.cfg"
    vab_cfg_path.write_text(render_vaborganizer_patch_cfg(), encoding="utf-8")

    install_names = [
        *(f"{c.part_id}.mu" for c in AF50_PARTS),
        *(f"{c.part_id}.cfg" for c in AF50_PARTS),
        "OOPS_Flaps_VABOrganizer.cfg",
        f"{DIFF_STARSHIP}.png",
        f"{DIFF_RESTOCK}.png",
        f"{DIFF_RESTOCK_CLEAN}.png",
        f"{DIFF_DARK}.png",
        f"{DIFF_BARE}.png",
        f"{NRM_HALF_TPS}.png",
        f"{NRM_FULL_TPS}.png",
        f"{NRM_BARE_METAL}.png",
        f"{HW_FLIGHT}.png",
        f"{HW_DARK}.png",
        f"{HW_NRM}.png",
    ]
    for fname in install_names:
        src = STAGE_PKG_DIR / fname
        if not src.is_file():
            raise FileNotFoundError(f"Missing staged artifact: {src}")

    if not stage_only:
        KSP_INSTALL_DIR.mkdir(parents=True, exist_ok=True)
        for fname in install_names:
            shutil.copy2(STAGE_PKG_DIR / fname, KSP_INSTALL_DIR / fname)

    report = {
        "stage_dir": str(STAGE_PKG_DIR),
        "install_dir": str(KSP_INSTALL_DIR),
        "installed": not stage_only,
        "installed_files": install_names,
        "shell_bake": shell_stats,
        "hw_bake": hw_stats,
        "parts": part_audits,
        "elapsed_s": round(time.monotonic() - t_all, 1),
    }
    (OUT_DIR / "phase3_export_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    dest_lbl = str(STAGE_PKG_DIR) if stage_only else str(KSP_INSTALL_DIR)
    print(f"[AF-50 Phase 3] Staged {len(install_names)} files -> {dest_lbl} in {report['elapsed_s']}s")
    return report


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    parser = argparse.ArgumentParser(description="OOPS AF-50 'Peregrine' Phase 3 Texture Baker & .mu Exporter")
    parser.add_argument("--threads", type=int, default=8, help="Cycles CPU bake threads")
    parser.add_argument("--dry-run-cfg", action="store_true", help="Validate UV charts & .cfg files offline (zero Blender)")
    parser.add_argument("--write-cfgs", action="store_true", help="Regenerate, validate & install all 4 .cfg files offline (zero Blender)")
    parser.add_argument("--skip-bake", action="store_true", help="Reuse staged textures and re-export .mu/.cfg only")
    parser.add_argument("--stage-only", action="store_true", help="Stage outputs in out/flaps_pkg only (do not write to GameData)")
    args = parser.parse_args(argv)

    if args.dry_run_cfg or args.write_cfgs:
        validate_uv_chart_layouts()
        STAGE_PKG_DIR.mkdir(parents=True, exist_ok=True)
        if not args.stage_only:
            KSP_INSTALL_DIR.mkdir(parents=True, exist_ok=True)
        for cfg in AF50_PARTS:
            txt = render_af_part_cfg(cfg)
            validate_af_cfg(cfg, txt)
            if args.write_cfgs:
                cfg.cfg_stage_path.write_text(txt, encoding="utf-8")
                if not args.stage_only:
                    (KSP_INSTALL_DIR / f"{cfg.part_id}.cfg").write_text(txt, encoding="utf-8")
            print(f"[CFG OK] {cfg.part_id:<18s} ({cfg.vab_title}) -> {len(txt.splitlines())} lines")
        vab = render_vaborganizer_patch_cfg()
        assert "@PART[oops-af-*]:FINAL" in vab and "deployableControlSurfaces" in vab
        if args.write_cfgs:
            (STAGE_PKG_DIR / "OOPS_Flaps_VABOrganizer.cfg").write_text(vab, encoding="utf-8")
            if not args.stage_only:
                (KSP_INSTALL_DIR / "OOPS_Flaps_VABOrganizer.cfg").write_text(vab, encoding="utf-8")
            mu_dir = STAGE_PKG_DIR if args.stage_only else KSP_INSTALL_DIR
            for cfg in AF50_PARTS:
                verify_exported_mu(cfg, mu_dir / f"{cfg.part_id}.mu")
            print(f"[CFG & .mu Verified] Updated 4 .cfg + VABOrganizer in {mu_dir}")
        else:
            print("[DryRun UV & VABOrganizer OK] All 4 AF-50 configs & UV atlas charts validated.")
        return 0

    export_af50_hero_package(threads=args.threads, skip_bake=args.skip_bake, stage_only=args.stage_only)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
