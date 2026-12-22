#!/usr/bin/env python3
"""Parametric Phase 3/4 headless Blender 4.2.9 LTS dual-atlas 2048x2048 UV bake,
rigid-collider, `io_object_mu` `.mu` export, and `.cfg` generator for the OOPS RHF
Reusable Hinged Fairing family (`250`, `375`, `500`, `750`).

Outputs colocated directly into KSP GameData (bare colocated texture stems, no remap):
    GameData/OOPS_Parts/Parts/rhf/
    ├── oops-rhf-375.mu
    ├── oops-rhf-375.cfg
    ├── rhf37_starship_tps_DIFF.png    (2048x2048 sRGB albedo + Deferred Smoothness Alpha)
    ├── rhf37_restock_white_DIFF.png
    ├── rhf37_dark_thermal_DIFF.png
    ├── rhf37_bare_stainless_DIFF.png
    ├── rhf37_half_tps_NRM.png         (2048x2048 OpenGL +Y tangent-space normal map)
    ├── rhf37_full_tps_NRM.png
    ├── rhf37_bare_metal_NRM.png
    ├── rhf37_hw_flight_DIFF.png       (2048x2048 dedicated high-density hardware atlas)
    ├── rhf37_hw_dark_DIFF.png
    └── rhf37_hw_NRM.png

Debug inspection outputs in `mods/OOPS_Parts/fairings/out/rhf<code_short>/`:
    - `rhf<code>_p3_export.blend`
    - `rhf<code>_shell_atlas_preview.png`
    - `rhf<code>_hw_atlas_preview.png`

Usage:
  Offline `.cfg` & tier verification (pure Python, zero `bpy` dependency):
      .venv/bin/python mods/OOPS_Parts/fairings/export_rhf_mu.py --dry-run-cfg --tier 375

  Headless Blender 4.2.9 LTS full bake & `.mu` export:
      /home/schau/.local/bin/blender --background --python-exit-code 1 \\
          --python mods/OOPS_Parts/fairings/export_rhf_mu.py -- --tier 375 --threads 8
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import math
from pathlib import Path
import shutil
import sys
import time
from typing import Any, Sequence

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from mods.OOPS_Parts.fairings.kinematics import (  # noqa: E402
    DECK_SUBTYPES,
    HEIGHT_ORDER,
    HEIGHT_SUBTYPES,
    RHF25_PARAMS,
    RHF37_PARAMS,
    RHF50_PARAMS,
    RHF75_PARAMS,
    RHFParams,
    latch_station_heights,
    ogive_constants,
    oml_radius_and_slope,
    petal_azimuth_rad,
    petal_hinge_pivot_world,
    piano_knuckle_spans,
    solve_actuator,
    verify_fairing,
)

try:
    import addon_utils  # type: ignore[import-not-found]
    import bmesh  # type: ignore[import-not-found]
    import bpy  # type: ignore[import-not-found]
    from mathutils import Matrix, Quaternion, Vector  # type: ignore[import-not-found]
    import numpy as np

    HAS_BLENDER = True
except ImportError:  # pragma: no cover - pure-Python offline --dry-run-cfg mode
    addon_utils = None
    bmesh = None
    bpy = None
    Matrix = None
    Quaternion = None
    Vector = None
    np = None
    HAS_BLENDER = False


KSP_GAMEDATA = Path(
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData"
)
RHF_INSTALL_DIR = KSP_GAMEDATA / "OOPS_Parts" / "Parts" / "rhf"
DEBUG_OUT_ROOT = _ROOT / "mods" / "OOPS_Parts" / "fairings" / "out"
RHF_PARTS_DIR = DEBUG_OUT_ROOT / "rhf_pkg"

TEX_SIZE = 2048
BAKE_MARGIN = 14
MASTER_HEIGHT_KEY = "ComicallyLong"
ANIM_CLIP_NAME = "RHF_Deploy"
ANIM_FPS = 30
ANIM_FRAME_END = 90
ANIM_FRAME_STEP = 3  # 0, 3, 6, ..., 90 deg (31 exact keyframes; hits every 15 deg exactly)

ADAPTER_CODES: dict[float, str] = {
    0.625: "0625",
    1.25: "125",
    1.875: "1875",
    2.5: "250",
    3.75: "375",
    5.0: "500",
    7.5: "750",
}


def adapter_code(diameter_m: float) -> str:
    """Return canonical KSP/OOPS diameter token (`0625`, `125`, `1875`, `250`, `375`, `500`)."""
    for d_key, code in ADAPTER_CODES.items():
        if abs(diameter_m - d_key) < 1e-3:
            return code
    raise ValueError(f"Unsupported adapter diameter: {diameter_m}")


# ---------------------------------------------------------------------------
# Pure-Python Parametric 4-Tier Spec & Config Table (Matches spec.md 1:1)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RHFTierConfig:
    """Export, balance, and `.cfg` metadata for one RHF diameter tier."""

    tier_key: str  # "250", "375", "500", "750"
    code: str  # "25", "37", "50", "75"
    params: RHFParams
    vab_title: str
    description: str
    tech_required: str
    entry_cost: int
    base_cost: int  # Short (1.2D) cost
    long_cost: int  # Long (3.0D) cost
    base_mass: float  # Short (1.2D) mass (t)
    long_mass: float  # Long (3.0D) mass (t)
    bulkhead_profile: str
    bottom_node_size: int
    inner_node_size: int
    breaking_force: int
    breaking_torque: int
    deploy_speed_deg_s: float
    tags: str

    @property
    def prefix(self) -> str:
        return f"rhf{self.code}"

    @property
    def root_name(self) -> str:
        return f"RHF{self.code}_Root"

    @property
    def model_name(self) -> str:
        return f"RHF{self.code}_Model"

    @property
    def shell_mat_name(self) -> str:
        return "RHF_ShellMat"

    @property
    def hw_mat_name(self) -> str:
        return "RHF_HardwareMat"

    @property
    def mu_path(self) -> Path:
        return RHF_PARTS_DIR / f"{self.params.part_id}.mu"

    @property
    def cfg_path(self) -> Path:
        return RHF_PARTS_DIR / f"{self.params.part_id}.cfg"

    @property
    def debug_dir(self) -> Path:
        return DEBUG_OUT_ROOT / f"tier_{self.prefix}"

    @property
    def blend_path(self) -> Path:
        return self.debug_dir / f"{self.prefix}_p3_export.blend"

    @property
    def shell_preview_path(self) -> Path:
        return self.debug_dir / f"{self.prefix}_shell_atlas_preview.png"

    @property
    def hw_preview_path(self) -> Path:
        return self.debug_dir / f"{self.prefix}_hw_atlas_preview.png"

    # Colocated bare texture stems (11 textures total: 8 shell + 3 hardware)
    @property
    def diff_starship_stem(self) -> str:
        return f"{self.prefix}_starship_tps_DIFF"

    @property
    def diff_restock_stem(self) -> str:
        return f"{self.prefix}_restock_white_DIFF"

    @property
    def diff_restock_clean_stem(self) -> str:
        return f"{self.prefix}_restock_clean_DIFF"

    @property
    def diff_dark_stem(self) -> str:
        return f"{self.prefix}_dark_thermal_DIFF"

    @property
    def diff_bare_stem(self) -> str:
        return f"{self.prefix}_bare_stainless_DIFF"

    @property
    def nrm_half_tps_stem(self) -> str:
        return f"{self.prefix}_half_tps_NRM"

    @property
    def nrm_full_tps_stem(self) -> str:
        return f"{self.prefix}_full_tps_NRM"

    @property
    def nrm_bare_metal_stem(self) -> str:
        return f"{self.prefix}_bare_metal_NRM"

    @property
    def hw_flight_stem(self) -> str:
        return f"{self.prefix}_hw_flight_DIFF"

    @property
    def hw_dark_stem(self) -> str:
        return f"{self.prefix}_hw_dark_DIFF"

    @property
    def hw_nrm_stem(self) -> str:
        return f"{self.prefix}_hw_NRM"


RHF_TIER_ORDER: tuple[str, ...] = ("250", "375", "500", "750")

RHF_TIERS: dict[str, RHFTierConfig] = {
    "250": RHFTierConfig(
        tier_key="250",
        code="25",
        params=RHF25_PARAMS,
        vab_title="RHF-25 'Hippo' Reusable Hinged Fairing (2.5m)",
        description=(
            "After Accounting noticed we were throwing away perfectly good aerodynamic shells on every "
            "launch - and Range Safety noticed where they were landing - OOPS Aerospace bolted a pair "
            "of over-engineered titanium hinges to a nosecone and called it reusability. Named after "
            "Earth's grumpiest mammal, whose jaws similarly refuse to let go once latched."
        ),
        tech_required="composites",
        entry_cost=8800,
        base_cost=2200,
        long_cost=4400,
        base_mass=0.65,
        long_mass=1.35,
        bulkhead_profile="size2",
        bottom_node_size=2,
        inner_node_size=1,
        breaking_force=220,
        breaking_torque=220,
        deploy_speed_deg_s=20.0,
        tags="oops rhf hippo 250 reusable hinged clamshell fairing cargo bay payload starship tps ssto",
    ),
    "375": RHFTierConfig(
        tier_key="375",
        code="37",
        params=RHF37_PARAMS,
        vab_title="RHF-37 'Saltie' Reusable Hinged Fairing (3.75m)",
        description=(
            "Named for the strongest measured bite still swimming, this 3.75 m clamshell is built for "
            "reusable SSTOs that intend to bring their nosecone back to the same continent they launched "
            "from. Features forged offset hinges, recessed hydraulic actuators, a labyrinth thermal seam "
            "rated for plasma that would politely evaporate lesser latches, and an internal adapter that "
            "figures out what size rocket you bolted to it."
        ),
        tech_required="exoticAlloys",
        entry_cost=16800,
        base_cost=4200,
        long_cost=8400,
        base_mass=1.55,
        long_mass=3.20,
        bulkhead_profile="size3",
        bottom_node_size=3,
        inner_node_size=2,
        breaking_force=320,
        breaking_torque=320,
        deploy_speed_deg_s=18.0,
        tags="oops rhf saltie 375 reusable hinged clamshell fairing cargo bay payload starship neutron tps duna ssto",
    ),
    "500": RHFTierConfig(
        tier_key="500",
        code="50",
        params=RHF50_PARAMS,
        vab_title="RHF-50 'Deinosuchus' Reusable Hinged Fairing (5.0m)",
        description=(
            "When your payload bay is larger than the original VAB breakroom, jettisoning fairing halves "
            "stops being 'staging' and starts being 'weather'. Named after the Cretaceous super-croc that "
            "ate dinosaurs for lunch, its three reinforced lotus jaws swing a full 90 degrees clear so "
            "heavy interplanetary stacks can leave without taking the hinges with them."
        ),
        tech_required="aerospaceComposites",
        entry_cost=27200,
        base_cost=6800,
        long_cost=13600,
        base_mass=2.90,
        long_mass=6.10,
        bulkhead_profile="size4",
        bottom_node_size=4,
        inner_node_size=2,
        breaking_force=420,
        breaking_torque=420,
        deploy_speed_deg_s=15.0,
        tags="oops rhf deinosuchus 500 reusable hinged lotus fairing cargo bay payload starship neutron tps duna",
    ),
    "750": RHFTierConfig(
        tier_key="750",
        code="75",
        params=RHF75_PARAMS,
        vab_title="RHF-75 'Megalodon' Reusable Hinged Fairing (7.5m)",
        description=(
            "At seven and a half meters across, this is less a payload fairing and more a mobile aircraft "
            "hangar with a heat shield glued to the front. Four Neutron-style quad petals backed by eight "
            "triple-trunnion forged hinge stations clamp shut with enough mechanical over-center authority "
            "to stay sealed even when Jeb forgets to close the doors before atmospheric interface."
        ),
        tech_required="advAerospaceEngineering",
        entry_cost=50000,
        base_cost=12500,
        long_cost=25000,
        base_mass=6.20,
        long_mass=13.20,
        bulkhead_profile="size6",
        bottom_node_size=5,
        inner_node_size=3,
        breaking_force=560,
        breaking_torque=560,
        deploy_speed_deg_s=13.0,
        tags="oops rhf megalodon 750 reusable hinged quad neutron fairing cargo bay payload starship tps heavy",
    ),
}


# ---------------------------------------------------------------------------
# Pure-Python `.cfg` Generator & Validator
# ---------------------------------------------------------------------------


def _fmt_f(val: float, decimals: int = 4) -> str:
    if abs(val) < 1e-7:
        return "0.0"
    s = f"{val:.{decimals}f}".rstrip("0").rstrip(".")
    return s if "." in s else f"{s}.0"


def _round_cost(val: float) -> int:
    return int(round(val / 10.0) * 10)


def render_rhf_cfg(cfg: RHFTierConfig) -> str:
    """Render the complete KSP `.cfg` for one RHF diameter tier."""
    p = cfg.params
    d = p.diameter
    z_truss = p.deck_node_z("TrussPedestal")
    z_flat = p.deck_node_z("FlatBulkhead")
    z_rail = p.deck_node_z("DeployRail")

    adapter_csv = ",".join(adapter_code(ad) for ad in p.adapter_diameters)
    default_ad_str = adapter_code(p.default_adapter_d)

    # 4 stacked ModuleCargoBay occlusion spheres per height (y_center/D, radius/D)
    # Default Medium (2.0D) spheres populate the 4 ModuleCargoBay modules directly;
    # heightCargoSpecs drives live dynamic rescaling in ModuleOOPSHingedFairing.cs across all 7 heights.
    height_sphere_ratios: dict[str, tuple[tuple[float, float], ...]] = {
        "Short": ((0.28, 0.48), (0.56, 0.43), (0.82, 0.32), (1.02, 0.18)),
        "MedShort": ((0.34, 0.49), (0.74, 0.48), (1.12, 0.38), (1.40, 0.21)),
        "Medium": ((0.42, 0.51), (0.92, 0.51), (1.38, 0.43), (1.76, 0.25)),
        "MedLong": ((0.48, 0.54), (1.10, 0.54), (1.72, 0.48), (2.22, 0.29)),
        "Long": ((0.55, 0.58), (1.30, 0.58), (2.04, 0.53), (2.66, 0.35)),
        "ExtraLong": ((0.62, 0.63), (1.52, 0.63), (2.38, 0.58), (3.10, 0.41)),
        "ComicallyLong": ((0.70, 0.69), (1.74, 0.69), (2.76, 0.64), (3.56, 0.45)),
    }
    cargo_spec_entries = []
    for h_key in HEIGHT_ORDER:
        nums = []
        for yr, rr in height_sphere_ratios[h_key]:
            nums.append(_fmt_f(yr * d, 3))
            nums.append(_fmt_f(rr * d, 3))
        cargo_spec_entries.append(f"{h_key}:{','.join(nums)}")
    height_cargo_specs_str = ";".join(cargo_spec_entries)

    bay_spheres = tuple((yr * d, rr * d) for yr, rr in height_sphere_ratios["Medium"])
    cargo_bay_blocks = []
    for cy, rad in bay_spheres:
        cargo_bay_blocks.append(
            f"""    MODULE
    {{
        name = ModuleCargoBay
        DeployModuleIndex = 0
        closedPosition = 0
        lookupRadius = {_fmt_f(rad, 3)}
        lookupCenter = 0, {_fmt_f(cy, 3)}, 0
        nodeOuterAftID = bottom
        nodeInnerAftID = bottom2
    }}"""
        )
    cargo_bay_str = "\n\n".join(cargo_bay_blocks)

    # FairingHeight B9PartSwitch subtypes (Short 1.2D .. ComicallyLong 4.0D)
    height_colors = {
        "Short": ("#7f8a96", "#3d444d"),
        "MedShort": ("#909ba8", "#444c57"),
        "Medium": ("#a6b1be", "#4d5663"),
        "MedLong": ("#bcc7d4", "#56606e"),
        "Long": ("#d2dde8", "#616c7a"),
        "ExtraLong": ("#dfe9f2", "#6d7888"),
        "ComicallyLong": ("#edf4fa", "#7a8799"),
    }
    height_descs = {
        "Short": "Compact blunt tangent-ogive nosecone with zero barrel extension.",
        "MedShort": "Short 0.4D cylindrical payload bay below the tangent-ogive nose.",
        "Medium": "Balanced 0.8D cylindrical bay and 1.2D ogive for standard reusable SSTO payloads.",
        "MedLong": "Extended 1.3D cylindrical payload bay for tall transfer stages and rovers.",
        "Long": "Full 1.8D heavy cargo bay for interplanetary landers and deep-space stacks.",
        "ExtraLong": "Tall 2.3D deep-space cargo bay for multi-stage landers, relay constellations, and station modules.",
        "ComicallyLong": "Absurdly tall 2.8D monolithic payload silo for entire orbital stations, skyscrapers, and questionable structural decisions.",
    }
    height_blocks = []
    for h_key in HEIGHT_ORDER:
        h_spec = HEIGHT_SUBTYPES[h_key]
        frac = h_spec.barrel_ratio_d / 1.8
        add_m = round((cfg.long_mass - cfg.base_mass) * frac, 2)
        add_c = _round_cost((cfg.long_cost - cfg.base_cost) * frac)
        tot_h = p.total_height(h_key)
        prio = "\n            defaultSubtypePriority = 10" if h_key == "Medium" else ""
        t_lines = "\n".join(
            f"            transform = PetalShell_P{k}_{h_key}" for k in range(p.petal_count)
        )
        c1, c2 = height_colors[h_key]
        m_tag = "base" if abs(add_m) < 1e-6 else f"+{_fmt_f(add_m, 2)} t"
        height_blocks.append(
            f"""        SUBTYPE
        {{
            name = {h_key}
            title = {h_spec.label}{prio}
            descriptionSummary = {tot_h:.2f} m total height ({m_tag})
            descriptionDetail = {height_descs[h_key]}
{t_lines}
            addedMass = {_fmt_f(add_m, 2)}
            addedCost = {add_c}
            primaryColor = {c1}
            secondaryColor = {c2}
        }}"""
        )
    height_subtypes_str = "\n".join(height_blocks)

    model_node = cfg.model_name
    tex_base = "OOPS_Parts/Parts/rhf"

    return f"""// OOPS Aerospace - {cfg.vab_title}
// Parametric {p.petal_count}-petal reusable hinged clamshell fairing with flush recessed {p.hinge_knuckle_count}-knuckle
// Ti-6Al-4V piano hinges, twin recessed telescoping actuators, labyrinth thermal seam,
// 7 discrete heights (1.2D-4.0D), 5 Deferred-calibrated finishes, and 3 auto-sizing payload decks.

PART
{{
    name = {p.part_id}
    module = Part
    author = OOPS Aerospace

    MODEL
    {{
        model = {tex_base}/{p.part_id}
    }}
    scale = 1.0
    rescaleFactor = 1.0

    // Base mounting seam flush on upper tank (Y = 0.0); inner payload node shifted by payloadDeck switch
    node_stack_bottom = 0.0, 0.0, 0.0, 0.0, -1.0, 0.0, {cfg.bottom_node_size}
    node_stack_bottom2 = 0.0, {_fmt_f(z_truss, 4)}, 0.0, 0.0, 1.0, 0.0, {cfg.inner_node_size}

    // attachment rules: stack, srfAttach, allowStack, allowSrfAttach, allowCollision
    attachRules = 1,0,1,1,1

    TechRequired = {cfg.tech_required}
    entryCost = {cfg.entry_cost}
    cost = {cfg.base_cost}
    category = Payload
    subcategory = 0
    title = {cfg.vab_title}
    manufacturer = OOPS Aerospace
    description = {cfg.description}

    mass = {_fmt_f(cfg.base_mass, 2)}
    dragModelType = default
    maximum_drag = 0.2
    minimum_drag = 0.2
    angularDrag = 1.5
    crashTolerance = 35
    maxTemp = 2700
    skinMaxTemp = 2900
    thermalMassModifier = 2.0
    skinMassPerArea = 4.0
    skinInternalConductionMult = 0.25
    emissiveConstant = 0.85
    breakingForce = {cfg.breaking_force}
    breakingTorque = {cfg.breaking_torque}
    fuelCrossFeed = True
    bulkheadProfiles = {cfg.bulkhead_profile}
    tags = {cfg.tags}

    VABORGANIZER
    {{
        organizerSubcategory = fairings
    }}

    MODULE
    {{
        name = ModuleOOPSHingedFairing
        moduleID = OOPSHingedFairing
        animationName = {ANIM_CLIP_NAME}
        deploySpeed = {cfg.deploy_speed_deg_s:g}
        petalCount = {p.petal_count}
        openAngleDeg = 90
        innerNodeId = bottom2
        supportedAdapterSizes = {adapter_csv}
        defaultAdapterSize = {default_ad_str}
        heightCargoSpecs = {height_cargo_specs_str}
    }}

{cargo_bay_str}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = fairingHeight
        switcherDescription = Fairing Height
        affectDragCubes = true

{height_subtypes_str}
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = finishSwitch
        switcherDescription = Finish
        affectDragCubes = false

        SUBTYPE
        {{
            name = StarshipTPS
            title = Starship TPS
            defaultSubtypePriority = 10
            descriptionSummary = Brushed 304L stainless dorsal + staggered hex ceramic TPS belly
            descriptionDetail = Segmented 304L stainless steel dorsal rings paired with a 202-degree windward blanket of 24 cm hexagonal ceramic TPS tiles and a dark RCC thermal nose cap.
            primaryColor = #a8b2bc
            secondaryColor = #23262b
            TEXTURE
            {{
                texture = {tex_base}/{cfg.diff_starship_stem}
                currentTexture = {cfg.diff_starship_stem}
                baseTransform = {model_node}
                shaderProperty = _MainTex
            }}
            TEXTURE
            {{
                texture = {tex_base}/{cfg.nrm_half_tps_stem}
                currentTexture = {cfg.nrm_half_tps_stem}
                baseTransform = {model_node}
                isNormalMap = true
                shaderProperty = _BumpMap
            }}
            TEXTURE
            {{
                texture = {tex_base}/{cfg.hw_flight_stem}
                currentTexture = {cfg.hw_flight_stem}
                baseTransform = {model_node}
                shaderProperty = _MainTex
            }}
        }}
        SUBTYPE
        {{
            name = ReStockWhite
            title = ReStock White + TPS
            descriptionSummary = Satin white aerospace panels + staggered hex ceramic TPS belly
            descriptionDetail = Segmented ReStock off-white composite panels with charcoal structural trim bands and a windward hexagonal ceramic TPS belly wrapping cleanly into the RCC nose.
            primaryColor = #dcdedf
            secondaryColor = #25282d
            TEXTURE
            {{
                texture = {tex_base}/{cfg.diff_restock_stem}
                currentTexture = {cfg.diff_starship_stem}
                baseTransform = {model_node}
                shaderProperty = _MainTex
            }}
            TEXTURE
            {{
                texture = {tex_base}/{cfg.nrm_half_tps_stem}
                currentTexture = {cfg.nrm_half_tps_stem}
                baseTransform = {model_node}
                isNormalMap = true
                shaderProperty = _BumpMap
            }}
            TEXTURE
            {{
                texture = {tex_base}/{cfg.hw_flight_stem}
                currentTexture = {cfg.hw_flight_stem}
                baseTransform = {model_node}
                shaderProperty = _MainTex
            }}
        }}
        SUBTYPE
        {{
            name = ReStockClean
            title = ReStock White
            descriptionSummary = Full 360-deg ReStock white panels + dark gunmetal nose cap (zero tiles)
            descriptionDetail = Clean full-360 segmented ReStock matte off-white aerospace composite panels with charcoal structural double-pinstripe bands, inspection plates, a dark gunmetal nose tip, and zero black thermal tiles.
            primaryColor = #e4e6e8
            secondaryColor = #555d66
            TEXTURE
            {{
                texture = {tex_base}/{cfg.diff_restock_clean_stem}
                currentTexture = {cfg.diff_starship_stem}
                baseTransform = {model_node}
                shaderProperty = _MainTex
            }}
            TEXTURE
            {{
                texture = {tex_base}/{cfg.nrm_bare_metal_stem}
                currentTexture = {cfg.nrm_half_tps_stem}
                baseTransform = {model_node}
                isNormalMap = true
                shaderProperty = _BumpMap
            }}
            TEXTURE
            {{
                texture = {tex_base}/{cfg.hw_flight_stem}
                currentTexture = {cfg.hw_flight_stem}
                baseTransform = {model_node}
                shaderProperty = _MainTex
            }}
        }}
        SUBTYPE
        {{
            name = DarkThermal
            title = Dark Thermal
            descriptionSummary = Full 360-deg ceramic TPS tiles + dark anodized titanium collar
            descriptionDetail = Complete 360-degree hexagonal ceramic heatshield cladding paired with hard-anodized dark titanium collar hardware and black-chrome actuator rods.
            primaryColor = #23272e
            secondaryColor = #3c434d
            TEXTURE
            {{
                texture = {tex_base}/{cfg.diff_dark_stem}
                currentTexture = {cfg.diff_starship_stem}
                baseTransform = {model_node}
                shaderProperty = _MainTex
            }}
            TEXTURE
            {{
                texture = {tex_base}/{cfg.nrm_full_tps_stem}
                currentTexture = {cfg.nrm_half_tps_stem}
                baseTransform = {model_node}
                isNormalMap = true
                shaderProperty = _BumpMap
            }}
            TEXTURE
            {{
                texture = {tex_base}/{cfg.hw_dark_stem}
                currentTexture = {cfg.hw_flight_stem}
                baseTransform = {model_node}
                shaderProperty = _MainTex
            }}
        }}
        SUBTYPE
        {{
            name = BareStainless
            title = Bare Stainless
            descriptionSummary = Full 360-deg brushed 304L stainless steel rings (zero tiles)
            descriptionDetail = Uncladded stacked 304L stainless steel shells with circumferential TIG welds, brick-staggered lap seams, flush rivets, and zero ceramic tile grout lines.
            primaryColor = #b8c2cc
            secondaryColor = #6c7682
            TEXTURE
            {{
                texture = {tex_base}/{cfg.diff_bare_stem}
                currentTexture = {cfg.diff_starship_stem}
                baseTransform = {model_node}
                shaderProperty = _MainTex
            }}
            TEXTURE
            {{
                texture = {tex_base}/{cfg.nrm_bare_metal_stem}
                currentTexture = {cfg.nrm_half_tps_stem}
                baseTransform = {model_node}
                isNormalMap = true
                shaderProperty = _BumpMap
            }}
            TEXTURE
            {{
                texture = {tex_base}/{cfg.hw_flight_stem}
                currentTexture = {cfg.hw_flight_stem}
                baseTransform = {model_node}
                shaderProperty = _MainTex
            }}
        }}
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = payloadDeck
        switcherDescription = Payload Deck
        affectDragCubes = false

        SUBTYPE
        {{
            name = TrussPedestal
            title = Truss Pedestal (PAF)
            defaultSubtypePriority = 10
            descriptionSummary = Auto-sizing open CNC spaceframe payload adapter
            descriptionDetail = Machined aluminum V-chevron truss cone with bolted mounting ring, central gold umbilical plug, and automatic diameter matching in the VAB.
            transform = Deck_Truss_Root
            primaryColor = #a8b2bc
            secondaryColor = #c89428
            NODE
            {{
                name = bottom2
                position = 0, {_fmt_f(z_truss, 4)}, 0
            }}
        }}
        SUBTYPE
        {{
            name = FlatBulkhead
            title = Flat Cargo Bulkhead
            descriptionSummary = Low-profile ribbed floor for maximum internal height
            descriptionDetail = Radial-ribbed machined cargo bulkhead with recessed tiedown tracks and work-light strips, maximizing clear vertical bay length for tall landers and rovers.
            transform = Deck_Flat_Root
            primaryColor = #7a838e
            secondaryColor = #383e46
            NODE
            {{
                name = bottom2
                position = 0, {_fmt_f(z_flat, 4)}, 0
            }}
        }}
        SUBTYPE
        {{
            name = DeployRail
            title = Deploy Rail + Pedestal
            descriptionSummary = Twin axial guide rails with gold rollers and elevated mount
            descriptionDetail = Twin machined guide rails, gold alignment rollers, aft spring-pusher yoke, and an auto-sizing top pedestal carriage built for clean orbital deployment.
            transform = Deck_Rail_Root
            primaryColor = #8a94a0
            secondaryColor = #c89428
            NODE
            {{
                name = bottom2
                position = 0, {_fmt_f(z_rail, 4)}, 0
            }}
        }}
    }}
}}
"""


def validate_rhf_cfg(cfg: RHFTierConfig, text: str) -> None:
    """Assert structural, naming, and texture invariants on a rendered RHF `.cfg`."""
    assert text.count("{") == text.count("}"), f"{cfg.tier_key}: unbalanced braces in .cfg"
    p = cfg.params
    required = [
        f"name = {p.part_id}",
        f"model = OOPS_Parts/Parts/rhf/{p.part_id}",
        f"title = {cfg.vab_title}",
        f"TechRequired = {cfg.tech_required}",
        f"bulkheadProfiles = {cfg.bulkhead_profile}",
        "organizerSubcategory = fairings",
        "name = ModuleOOPSHingedFairing",
        "moduleID = OOPSHingedFairing",
        f"animationName = {ANIM_CLIP_NAME}",
        f"deploySpeed = {cfg.deploy_speed_deg_s:g}",
        f"petalCount = {p.petal_count}",
        "openAngleDeg = 90",
        "innerNodeId = bottom2",
        f"supportedAdapterSizes = {','.join(adapter_code(ad) for ad in p.adapter_diameters)}",
        f"defaultAdapterSize = {adapter_code(p.default_adapter_d)}",
        "heightCargoSpecs = Short:",
        "name = ModuleCargoBay",
        "DeployModuleIndex = 0",
        "closedPosition = 0",
        "nodeOuterAftID = bottom",
        "nodeInnerAftID = bottom2",
        "moduleID = fairingHeight",
        "moduleID = finishSwitch",
        "moduleID = payloadDeck",
        f"baseTransform = {cfg.model_name}",
        f"currentTexture = {cfg.diff_starship_stem}",
        f"currentTexture = {cfg.nrm_half_tps_stem}",
        f"currentTexture = {cfg.hw_flight_stem}",
        f"texture = OOPS_Parts/Parts/rhf/{cfg.diff_starship_stem}",
        f"texture = OOPS_Parts/Parts/rhf/{cfg.diff_restock_stem}",
        f"texture = OOPS_Parts/Parts/rhf/{cfg.diff_restock_clean_stem}",
        f"texture = OOPS_Parts/Parts/rhf/{cfg.diff_dark_stem}",
        f"texture = OOPS_Parts/Parts/rhf/{cfg.diff_bare_stem}",
        f"texture = OOPS_Parts/Parts/rhf/{cfg.nrm_half_tps_stem}",
        f"texture = OOPS_Parts/Parts/rhf/{cfg.nrm_full_tps_stem}",
        f"texture = OOPS_Parts/Parts/rhf/{cfg.nrm_bare_metal_stem}",
        f"texture = OOPS_Parts/Parts/rhf/{cfg.hw_flight_stem}",
        f"texture = OOPS_Parts/Parts/rhf/{cfg.hw_dark_stem}",
        "name = ReStockClean",
        "title = ReStock White + TPS",
        "title = ReStock White",
        "name = ExtraLong",
        "title = Extra Long (3.5D)",
        "name = ComicallyLong",
        "title = Comically Long (4.0D)",
        "isNormalMap = true",
        "transform = Deck_Truss_Root",
        "transform = Deck_Flat_Root",
        "transform = Deck_Rail_Root",
    ]
    for h_key in HEIGHT_ORDER:
        for k in range(p.petal_count):
            required.append(f"transform = PetalShell_P{k}_{h_key}")
    for needle in required:
        assert needle in text, f"{cfg.tier_key}: missing expected .cfg line {needle!r}"
    assert text.count("name = ModuleCargoBay") == 4, f"{cfg.tier_key}: expected 4 ModuleCargoBay blocks"


# ===========================================================================
# Blender 4.2.9 LTS Geometry, Analytical Shell UV, Dual-Atlas Bake & Export
# ===========================================================================


def _require_blender() -> None:
    if not HAS_BLENDER:
        raise RuntimeError(
            "Full bake & .mu export requires Blender 4.2.9 LTS (use --dry-run-cfg under .venv/bin/python)."
        )


def _triangulate_ngons(bm: Any) -> None:
    ngons = [f for f in bm.faces if len(f.verts) > 4]
    if ngons:
        bmesh.ops.triangulate(bm, faces=ngons, quad_method="BEAUTY", ngon_method="BEAUTY")


def _bake_modifiers_to_mesh(obj: Any) -> None:
    if not obj.modifiers:
        return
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


def _finalize_proto(
    name: str,
    bm: Any,
    coll: Any,
    materials: Sequence[Any],
    *,
    split_angle_deg: float = 34.0,
    use_edge_split: bool = True,
    subsurf_levels: int = 0,
    recalc_normals: bool = True,
) -> Any:
    if recalc_normals:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    _triangulate_ngons(bm)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    for m in materials:
        mesh.materials.append(m)
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()

    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)

    if subsurf_levels > 0:
        sub = obj.modifiers.new(name="Subsurf", type="SUBSURF")
        sub.subdivision_type = "CATMULL_CLARK"
        sub.levels = subsurf_levels
        sub.render_levels = subsurf_levels
    if use_edge_split:
        es = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
        es.use_edge_angle = True
        es.split_angle = math.radians(split_angle_deg)

    _bake_modifiers_to_mesh(obj)

    bm_chk = bmesh.new()
    bm_chk.from_mesh(obj.data)
    _triangulate_ngons(bm_chk)
    bm_chk.to_mesh(obj.data)
    bm_chk.free()
    if len(obj.data.polygons) > 0:
        obj.data.polygons.foreach_set("use_smooth", [True] * len(obj.data.polygons))
    obj.data.update()
    return obj


def _join_evaluated(name: str, objs: Sequence[Any], coll: Any) -> Any:
    """Merge evaluated prototype objects preserving sharp edge-split normals, UVs, and materials."""
    mat_list: list[Any] = []
    mat_to_idx: dict[str, int] = {}
    bm_out = bmesh.new()

    has_uv = any(o.data.uv_layers for o in objs)
    uv_out = bm_out.loops.layers.uv.new("UVMap") if has_uv else None

    for src in objs:
        _bake_modifiers_to_mesh(src)
        sm = src.data
        idx_map: list[int] = []
        for m in sm.materials:
            if m.name not in mat_to_idx:
                mat_to_idx[m.name] = len(mat_list)
                mat_list.append(m)
            idx_map.append(mat_to_idx[m.name])

        bm_src = bmesh.new()
        bm_src.from_mesh(sm)
        bm_src.verts.ensure_lookup_table()
        uv_src = bm_src.loops.layers.uv.active if uv_out is not None else None
        vmap = [bm_out.verts.new(v.co) for v in bm_src.verts]
        for f in bm_src.faces:
            try:
                nf = bm_out.faces.new([vmap[v.index] for v in f.verts])
                nf.smooth = f.smooth
                nf.material_index = idx_map[f.material_index] if f.material_index < len(idx_map) else 0
                if uv_out is not None and uv_src is not None:
                    for sl, dl in zip(f.loops, nf.loops):
                        dl[uv_out].uv = sl[uv_src].uv.copy()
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

    for src in objs:
        old_m = src.data
        bpy.data.objects.remove(src, do_unlink=True)
        if old_m.users == 0:
            bpy.data.meshes.remove(old_m)

    out_obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(out_obj)
    return out_obj


# ---------------------------------------------------------------------------
# Shell Atlas Analytical Chart Layout (2048x2048 RHF_ShellMat)
# ---------------------------------------------------------------------------

# Right-strip interior/seam UV boxes (U0, V0, U1, V1) — generous 28px+ gutters
SHELL_CHARTS_N2: dict[str, tuple[float, float, float, float]] = {
    "outer_0": (0.010, 0.010, 0.432, 0.990),  # P0 Dorsal (864 x 2007 px)
    "outer_1": (0.448, 0.010, 0.844, 0.990),  # P1 Windward (811 x 2007 px)
    "liner": (0.862, 0.695, 0.988, 0.988),    # Interior acoustic/thermal liner
    "orthogrid": (0.862, 0.390, 0.988, 0.675),  # Interior machined CNC orthogrid ribs
    "seam_ti": (0.862, 0.168, 0.988, 0.370),  # Labyrinth seam Ti flange & strap pocket
    "rope": (0.862, 0.012, 0.988, 0.148),     # Braided graphite/Inconel rope seal
}


def _shell_chart_boxes(petal_count: int) -> dict[str, tuple[float, float, float, float]]:
    """Return analytical [u0, v0, u1, v1] boxes on the 2048x2048 RHF_ShellMat atlas."""
    if petal_count == 2:
        return dict(SHELL_CHARTS_N2)
    # Parametric N=3 or N=4 outer strips cleanly packed into U in [0.010, 0.844]
    out: dict[str, tuple[float, float, float, float]] = {
        "liner": SHELL_CHARTS_N2["liner"],
        "orthogrid": SHELL_CHARTS_N2["orthogrid"],
        "seam_ti": SHELL_CHARTS_N2["seam_ti"],
        "rope": SHELL_CHARTS_N2["rope"],
    }
    gap = 0.014
    u_start = 0.010
    u_total = 0.844 - u_start - gap * (petal_count - 1)
    w = u_total / petal_count
    for k in range(petal_count):
        u0 = u_start + k * (w + gap)
        out[f"outer_{k}"] = (u0, 0.010, u0 + w, 0.990)
    return out


def _s_og_total_for(p: RHFParams) -> float:
    og = ogive_constants(p, "Medium")
    ang_cap = math.atan2(og.r_tangent, og.z_tangent - og.z_sphere)
    return (
        og.rho * math.asin(min(1.0, og.z_tangent / max(og.rho, 1e-6)))
        + og.r_nose * ang_cap
    )


def _monotone_oml_profile(
    p: RHFParams,
    height_key: str,
    *,
    include_strap_breaks: bool = True,
) -> tuple[list[tuple[float, float]], list[float], float]:
    """Return strictly monotone ``(r_out, z)`` OML samples, meridional arc ``s_from_og0``, and ``s_og_total``.

    Safely handles ``Short`` (where ``z_og0 == z_leaf_base``) without any backward Z fold!
    """
    R = p.radius
    z0 = p.z_leaf_base
    z_strap_top = z0 + 0.072 * R
    z_strap_bev = z_strap_top + 0.010 * R
    z_og0 = p.ogive_start_z(height_key)
    og = ogive_constants(p, height_key)
    z_tan_abs = z_og0 + og.z_tangent

    z_set: list[float] = [z0]
    if include_strap_breaks:
        z_set.extend([z_strap_top, z_strap_bev])

    # Barrel samples (fine enough for silky cylindrical normals with zero horizontal faceting)
    if z_og0 > z0 + 1e-4:
        n_bar = max(8, int(round(16 * (HEIGHT_SUBTYPES[height_key].barrel_ratio_d / 1.8))))
        for i in range(1, n_bar + 1):
            u = i / n_bar
            z_set.append(z0 + (z_og0 - z0) * u)
        z_set.append(z_og0)

    # Ogive curve samples up to spherical nose-cap tangent join
    n_og = 24
    for i in range(1, n_og + 1):
        u = i / n_og
        s = 0.25 * u * u + 0.75 * u
        z_set.append(z_og0 + og.z_tangent * s)

    # Deduplicate and sort strictly ascending up to z_tan_abs
    z_sorted: list[float] = []
    for zv in sorted(z_set):
        if zv <= z_tan_abs + 1e-6 and (not z_sorted or zv - z_sorted[-1] > 1e-4):
            z_sorted.append(zv)

    prof: list[tuple[float, float]] = []
    for zv in z_sorted:
        r_out, _ = oml_radius_and_slope(zv, p, height_key)
        prof.append((r_out, zv))

    # Spherical blunt thermal nose cap samples up to apex (small epsilon cap avoids zero-area pole)
    n_cap = 8
    ang0_cap = math.atan2(og.r_tangent, og.z_tangent - og.z_sphere)
    for i in range(1, n_cap + 1):
        u = i / n_cap
        ang = ang0_cap * (1.0 - 0.992 * u)
        r_out = og.r_nose * math.sin(ang)
        z = z_og0 + og.z_sphere + og.r_nose * math.cos(ang)
        if z > prof[-1][1] + 1e-4:
            prof.append((r_out, z))

    # Cumulative meridional surface arc length, zeroed precisely at z = z_og0
    s_cum = [0.0]
    for i in range(1, len(prof)):
        s_cum.append(s_cum[-1] + math.hypot(prof[i][0] - prof[i - 1][0], prof[i][1] - prof[i - 1][1]))

    # Interpolate exact s_og0 at z_og0
    s_og0 = 0.0
    for i in range(len(prof) - 1):
        z_a, z_b = prof[i][1], prof[i + 1][1]
        if z_a <= z_og0 + 1e-6 <= z_b + 1e-6:
            t = 0.0 if abs(z_b - z_a) < 1e-8 else (z_og0 - z_a) / (z_b - z_a)
            s_og0 = s_cum[i] + t * (s_cum[i + 1] - s_cum[i])
            break
    s_from_og0 = [s - s_og0 for s in s_cum]
    return prof, s_from_og0, s_from_og0[-1]


def _petal_tps_is_dorsal_bleed(petal_idx: int, petal_count: int) -> bool:
    """Return True if petal ``petal_idx`` uses the dorsal_bleed stepped-TPS shader (vs pure windward_full).

    Guarantees an identical continuous ~202.5 deg windward TPS wrap centered at -X (phi = +-pi)
    with staggered honeycomb tile edge + graphite retainer offset cleanly off every petal split seam:
      - N=2: P0 ([-90, +90]) = dorsal_bleed, P1 ([+90, +270]) = windward_full.
      - N=3: P0 ([-60, +60]), P1 ([+60, +180]), P2 ([-180, -60]) = ALL dorsal_bleed in continuous
             global azimuth (stepped TPS transition lands at +-78.75 deg cleanly inside P1 & P2!).
      - N=4: P0 ([-45, +45]), P1 ([+45, +135]), P3 ([-135, -45]) = dorsal_bleed in continuous
             global azimuth (stepped TPS transition lands at +-78.75 deg cleanly inside P1 & P3!),
             P2 ([+135, +225]) = windward_full.
    """
    if petal_count == 2:
        return petal_idx == 0
    if petal_count == 3:
        return True
    if petal_count == 4:
        return petal_idx != 2
    return petal_idx == 0


def _petal_global_phi_and_uphi(
    petal_idx: int,
    petal_count: int,
    phi_rel: float,
) -> tuple[float, float]:
    """Return ``(phi_phys_rad, u_phi_shell)`` for PhysUV.x and ShellCoords.x across N=2/3/4.

    Ensures continuous physical hex-tile coordinates and brick-staggered panel seams across every
    dorsal-side petal split seam with zero branch-cut jumps inside any quad.
    """
    if petal_count == 2:
        # Preserves exact Phase 3 RHF-37 coordinates on P0 & P1
        return phi_rel, (phi_rel + 0.5 * math.pi) / math.pi
    if petal_count == 3:
        # P0: [-60, +60], P1: [+60, +180], P2: [-180, -60]
        psi_signed = 0.0 if petal_idx == 0 else ((2.0 * math.pi / 3.0) if petal_idx == 1 else (-2.0 * math.pi / 3.0))
        phi_g = psi_signed + phi_rel
        return phi_g, (phi_g + 0.5 * math.pi) / math.pi
    if petal_count == 4:
        # P0: [-45, +45], P1: [+45, +135], P2: windward [+135, +225] (symmetric local phi_rel for PhysUV), P3: [-135, -45]
        if petal_idx == 2:
            return phi_rel, (math.pi + phi_rel + 0.5 * math.pi) / math.pi
        psi_signed = 0.0 if petal_idx == 0 else ((0.5 * math.pi) if petal_idx == 1 else (-0.5 * math.pi))
        phi_g = psi_signed + phi_rel
        return phi_g, (phi_g + 0.5 * math.pi) / math.pi
    return phi_rel, (phi_rel + 0.5 * math.pi) / math.pi


def _build_shell_bake_proxies(
    cfg: RHFTierConfig,
    coll: Any,
    mats: dict[str, Any],
) -> dict[str, Any]:
    """Build clean smooth ComicallyLong-master OML & interior/seam bake proxies mapped onto RHF_ShellMat."""
    p = cfg.params
    R = p.radius
    N = p.petal_count
    charts = _shell_chart_boxes(N)
    barrel_master = p.barrel_height(MASTER_HEIGHT_KEY)
    prof, s_from_og0, s_og_total = _monotone_oml_profile(p, MASTER_HEIGHT_KEY, include_strap_breaks=False)
    s_min = -barrel_master
    s_span = max(barrel_master + s_og_total, 1e-4)
    z_og0_med = p.ogive_start_z("Medium")

    proxies: dict[str, Any] = {}
    n_phi = 52 if N == 2 else (36 if N == 3 else 28)

    # 1. Clean unbroken ComicallyLong (4.0D) OML master shells (one per petal chart)
    for k in range(N):
        psi = petal_azimuth_rad(k, p)
        half_ang = p.petal_half_angle_rad
        u0, v0, u1, v1 = charts[f"outer_{k}"]

        bm = bmesh.new()
        uv_phys = bm.loops.layers.uv.new("PhysUV")
        uv_shell = bm.loops.layers.uv.new("ShellCoords")
        uv_map = bm.loops.layers.uv.new("UVMap")

        rings: list[list[Any]] = []
        for r_out, z in prof:
            ring = []
            for j in range(n_phi + 1):
                u_frac = j / n_phi
                phi_rel = -half_ang + (2.0 * half_ang) * u_frac
                phi = psi + phi_rel
                ring.append(bm.verts.new(Vector((r_out * math.cos(phi), r_out * math.sin(phi), z))))
            rings.append(ring)

        shell_mat = mats["shell_dorsal"] if _petal_tps_is_dorsal_bleed(k, N) else mats["shell_windward"]

        for i in range(len(prof) - 1):
            r0_v, r1_v = rings[i], rings[i + 1]
            for j in range(n_phi):
                try:
                    f = bm.faces.new((r0_v[j], r0_v[j + 1], r1_v[j + 1], r1_v[j]))
                    f.smooth = True
                    f.material_index = 0
                except ValueError:
                    continue
                corners = ((i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j))
                for loop, (ir, jc) in zip(f.loops, corners):
                    r_o, _ = prof[ir]
                    sf = s_from_og0[ir]
                    u_f = jc / n_phi
                    phi_rel = -half_ang + (2.0 * half_ang) * u_f
                    phi_phys, u_phi_sh = _petal_global_phi_and_uphi(k, N, phi_rel)
                    # PhysUV: true physical meters (constant 24cm hex TPS across all 4 tiers & 7 heights!)
                    loop[uv_phys].uv = (r_o * phi_phys, sf)
                    # ShellCoords: Medium-aligned Z so stripes & hatches sit cleanly on Short..ComicallyLong
                    loop[uv_shell].uv = (u_phi_sh, z_og0_med + sf)
                    # UVMap: clean analytical rectangular chart inside [0, 1]^2
                    sn = max(0.0, min(1.0, (sf - s_min) / s_span))
                    loop[uv_map].uv = (u0 + u_f * (u1 - u0), v0 + sn * (v1 - v0))

        mesh = bpy.data.meshes.new(f"BakeProxy_Outer_P{k}")
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        _triangulate_ngons(bm)
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(shell_mat)
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
        mesh.uv_layers["UVMap"].active = True
        mesh.uv_layers["UVMap"].active_render = True
        mesh.update()
        obj = bpy.data.objects.new(f"BakeProxy_Outer_P{k}", mesh)
        coll.objects.link(obj)
        proxies[f"outer_{k}"] = obj

    # Helper to build flat textured quad proxy for Liner / Orthogrid / SeamTi
    def _make_flat_proxy(
        key: str,
        mat: Any,
        size_xz: tuple[float, float],
        *,
        bevel_rib: bool = False,
    ) -> Any:
        u0, v0, u1, v1 = charts[key]
        wx, wz = size_xz
        bm = bmesh.new()
        uv_map = bm.loops.layers.uv.new("UVMap")
        if bevel_rib:
            # Flat beveled CNC plate (with crisp edge-wear framing the chart margin)
            v00 = bm.verts.new(Vector((-0.5 * wx, 0.0, 0.0)))
            v10 = bm.verts.new(Vector((+0.5 * wx, 0.0, 0.0)))
            v11 = bm.verts.new(Vector((+0.5 * wx, 0.0, wz)))
            v01 = bm.verts.new(Vector((-0.5 * wx, 0.0, wz)))
            f = bm.faces.new((v00, v10, v11, v01))
            f.smooth = True
            f.material_index = 0
            for loop, uv in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                loop[uv_map].uv = uv
        else:
            v00 = bm.verts.new(Vector((-0.5 * wx, 0.0, 0.0)))
            v10 = bm.verts.new(Vector((+0.5 * wx, 0.0, 0.0)))
            v11 = bm.verts.new(Vector((+0.5 * wx, 0.0, wz)))
            v01 = bm.verts.new(Vector((-0.5 * wx, 0.0, wz)))
            f = bm.faces.new((v00, v10, v11, v01))
            f.smooth = True
            f.material_index = 0
            for loop, uv in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                loop[uv_map].uv = uv

        mesh = bpy.data.meshes.new(f"BakeProxy_{key}")
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(mat)
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
        mesh.uv_layers["UVMap"].active = True
        mesh.uv_layers["UVMap"].active_render = True
        mesh.update()
        obj = bpy.data.objects.new(f"BakeProxy_{key}", mesh)
        coll.objects.link(obj)
        return obj

    proxies["liner"] = _make_flat_proxy("liner", mats["liner_dark"], (1.4, 3.0))
    proxies["orthogrid"] = _make_flat_proxy("orthogrid", mats["orthogrid_alu"], (1.2, 2.6), bevel_rib=True)
    proxies["seam_ti"] = _make_flat_proxy("seam_ti", mats["ti_forged"], (0.9, 1.8), bevel_rib=True)

    # Braided graphite/Inconel rope seal cylindrical bake proxy (open cylinder unwrapped onto Chart_Rope)
    u0, v0, u1, v1 = charts["rope"]
    r_rope = p.rope_seal_radius_r * R * 1.22
    rope_len = 0.65
    bm_r = bmesh.new()
    uv_r = bm_r.loops.layers.uv.new("UVMap")
    n_sides = 16
    n_seg = 12
    r_rings = []
    for iz in range(n_seg + 1):
        zv = rope_len * (iz / n_seg)
        ring = []
        for s in range(n_sides + 1):
            ang = 2.0 * math.pi * (s / n_sides)
            ring.append(bm_r.verts.new(Vector((r_rope * math.cos(ang), r_rope * math.sin(ang), zv))))
        r_rings.append(ring)
    for iz in range(n_seg):
        for s in range(n_sides):
            f = bm_r.faces.new((r_rings[iz][s], r_rings[iz][s + 1], r_rings[iz + 1][s + 1], r_rings[iz + 1][s]))
            f.smooth = True
            f.material_index = 0
            us0 = u0 + (s / n_sides) * (u1 - u0)
            us1 = u0 + ((s + 1) / n_sides) * (u1 - u0)
            vs0 = v0 + (iz / n_seg) * (v1 - v0)
            vs1 = v0 + ((iz + 1) / n_seg) * (v1 - v0)
            for loop, uv in zip(f.loops, ((us0, vs0), (us1, vs0), (us1, vs1), (us0, vs1))):
                loop[uv_r].uv = uv
    bmesh.ops.recalc_face_normals(bm_r, faces=bm_r.faces)
    mesh_r = bpy.data.meshes.new("BakeProxy_rope")
    bm_r.to_mesh(mesh_r)
    bm_r.free()
    mesh_r.materials.append(mats["graphite"])
    mesh_r.polygons.foreach_set("use_smooth", [True] * len(mesh_r.polygons))
    mesh_r.uv_layers["UVMap"].active = True
    mesh_r.uv_layers["UVMap"].active_render = True
    mesh_r.update()
    obj_r = bpy.data.objects.new("BakeProxy_rope", mesh_r)
    coll.objects.link(obj_r)
    proxies["rope"] = obj_r

    # Space bake proxies generously so AO / ray bounces never cross-contaminate
    spacing = max(6.0, p.diameter * 2.4)
    for idx, obj in enumerate(proxies.values()):
        obj.location = Vector(((idx % 3) * spacing, (idx // 3) * spacing, 0.0))

    return proxies


# ---------------------------------------------------------------------------
# Parametric Game-LOD Hardware Prototypes (100% N-Petal General)
# ---------------------------------------------------------------------------


def _build_proto_collar_sector(
    p: RHFParams,
    coll: Any,
    mats: dict[str, Any],
) -> Any:
    """Build ONE 360/N-degree base collar sector centered at +X (cloned N times -> seamless 360 collar)."""
    from mods.OOPS_Parts.fairings.builder import (
        _add_annular_sector,
        _add_box,
        _add_cylinder_between,
        _add_cylinder_z,
        _add_extruded_xz_polygon,
        _add_flush_knuckle_barrel,
        _add_socket_bolt,
        _set_faces_mat,
    )

    mat_list = [
        mats["collar_alu"],  # 0
        mats["ti_forged"],   # 1
        mats["pin_mos2"],    # 2
        mats["graphite"],    # 3
        mats["steel"],       # 4
        mats["liner_dark"],  # 5
        mats["gold"],        # 6
    ]
    bm = bmesh.new()
    R = p.radius
    r_bore = p.r_bore
    z_top = p.z_collar_top
    z_rec_floor = p.z_hinge_recess_floor
    half_sec = p.petal_half_angle_rad
    alpha_rec = p.hinge_recess_half_ang_rad
    bay_half_ang = max(alpha_rec, math.asin(min(0.45, max(abs(y) for y in p.actuator_y_fracs) + 0.068)))
    z_strap_bot = z_rec_floor - 0.095 * R
    r_outer_wall_in = R - 0.048 * R
    r_inner_wall_out = r_bore + 0.038 * R

    # Open-ended continuous base rings across [-half_sec, +half_sec] (welded across N sectors cleanly)
    n_sec_base = max(20, int(round(64 / p.petal_count)))
    _add_annular_sector(bm, r_bore, R - 0.012 * R, 0.0, 0.044 * R, -half_sec, +half_sec, segments=n_sec_base, cap_angles=False, mat_idx=0)
    _add_annular_sector(bm, r_bore - 0.030 * R, r_bore, 0.0, 0.032 * R, -half_sec, +half_sec, segments=n_sec_base, cap_angles=False, mat_idx=1)
    _add_annular_sector(bm, R - 0.012 * R, R, 0.0, 0.024 * R, -half_sec, +half_sec, segments=n_sec_base, cap_angles=False, mat_idx=1)

    # Unified outer collar wall across [-half_sec, +half_sec] with stepped flush piano-hinge cutout
    eps_guard = 0.0045
    n_flank = max(10, int(round(36 / p.petal_count)))
    arc_specs = (
        (-half_sec, -alpha_rec - eps_guard, n_flank, False),
        (-alpha_rec - eps_guard, -alpha_rec, 1, False),
        (-alpha_rec, +alpha_rec, 10, True),
        (+alpha_rec, +alpha_rec + eps_guard, 1, False),
        (+alpha_rec + eps_guard, +half_sec, n_flank, False),
    )
    ang_ring: list[float] = []
    seg_in_rec: list[bool] = []
    for a_s, a_e, n_s, is_rec in arc_specs:
        for idx_s in range(n_s):
            ang_ring.append(a_s + (a_e - a_s) * (idx_s / n_s))
            seg_in_rec.append(is_rec)
    ang_ring.append(+half_sec)
    n_segs = len(seg_in_rec)

    z_wall_levels = (
        0.024 * R,
        z_strap_bot - 0.012 * R,
        z_strap_bot - 0.004 * R,
        z_strap_bot,
        z_top - 0.012 * R,
    )
    w_out: list[list[Any]] = []
    w_in: list[list[Any]] = []
    for iz, zv in enumerate(z_wall_levels):
        row_o: list[Any] = []
        row_i: list[Any] = []
        for k, ang in enumerate(ang_ring):
            left_rec = seg_in_rec[k - 1] if k > 0 else False
            right_rec = seg_in_rec[k] if k < n_segs else False
            if iz == 4 and left_rec and right_rec:
                row_o.append(None)
                row_i.append(None)
                continue
            ca, sa = math.cos(ang), math.sin(ang)
            row_o.append(bm.verts.new(Vector((R * ca, R * sa, zv))))
            row_i.append(bm.verts.new(Vector((r_outer_wall_in * ca, r_outer_wall_in * sa, zv))))
        w_out.append(row_o)
        w_in.append(row_i)

    wall_faces: list[Any] = []
    for iz in range(3):
        for k in range(n_segs):
            wall_faces.append(bm.faces.new((w_out[iz][k], w_out[iz][k + 1], w_out[iz + 1][k + 1], w_out[iz + 1][k])))
            wall_faces.append(bm.faces.new((w_in[iz][k + 1], w_in[iz][k], w_in[iz + 1][k], w_in[iz + 1][k + 1])))
    for k in range(n_segs):
        wall_faces.append(bm.faces.new((w_in[0][k + 1], w_out[0][k + 1], w_out[0][k], w_in[0][k])))
        if seg_in_rec[k]:
            wall_faces.append(bm.faces.new((w_in[3][k], w_out[3][k], w_out[3][k + 1], w_in[3][k + 1])))
        else:
            wall_faces.append(bm.faces.new((w_out[3][k], w_out[3][k + 1], w_out[4][k + 1], w_out[4][k])))
            wall_faces.append(bm.faces.new((w_in[3][k + 1], w_in[3][k], w_in[4][k], w_in[4][k + 1])))
            wall_faces.append(bm.faces.new((w_in[4][k], w_out[4][k], w_out[4][k + 1], w_in[4][k + 1])))
        if k > 0 and seg_in_rec[k] != seg_in_rec[k - 1]:
            if seg_in_rec[k]:
                wall_faces.append(bm.faces.new((w_out[3][k], w_in[3][k], w_in[4][k], w_out[4][k])))
            else:
                wall_faces.append(bm.faces.new((w_in[3][k], w_out[3][k], w_out[4][k], w_in[4][k])))
    bmesh.ops.recalc_face_normals(bm, faces=wall_faces)
    _set_faces_mat(wall_faces, 0)

    # Two solid collar flank arcs ([-half_sec, -bay_half_ang] and [+bay_half_ang, +half_sec])
    for a0, a1 in ((-half_sec, -bay_half_ang), (+bay_half_ang, +half_sec)):
        if a1 - a0 < 0.03:
            continue
        n_sa = max(10, int(round(28 * (a1 - a0) / (0.5 * math.pi))))
        _add_annular_sector(bm, R - 0.024 * R, R, z_top - 0.012 * R, z_top - 0.004 * R, a0, a1, segments=n_sa, cap_angles=False, mat_idx=1)
        _add_annular_sector(bm, r_bore, r_inner_wall_out, 0.044 * R, z_top - 0.018 * R, a0, a1, segments=n_sa, cap_angles=False, mat_idx=0)
        _add_annular_sector(bm, r_bore, R - 0.022 * R, z_top - 0.018 * R, z_top - 0.005 * R, a0, a1, segments=n_sa, cap_angles=False, mat_idx=0)
        _add_annular_sector(bm, R - 0.034 * R, R - 0.014 * R, z_top - 0.006 * R, z_top + 0.0015 * R, a0, a1, segments=n_sa, cap_angles=False, mat_idx=3)
        n_webs = max(2, int(round(5 * (a1 - a0) / (0.5 * math.pi))))
        for k in range(1, n_webs + 1):
            ang = a0 + (a1 - a0) * (k / (n_webs + 1))
            rmid = 0.5 * (r_inner_wall_out + r_outer_wall_in)
            w_rad = r_outer_wall_in - r_inner_wall_out + 0.01 * R
            _add_box(
                bm,
                (w_rad, 0.014 * R, z_top - 0.068 * R),
                (rmid * math.cos(ang), rmid * math.sin(ang), 0.5 * (0.044 * R + z_top - 0.018 * R)),
                rot_mat=Matrix.Rotation(ang, 4, "Z"),
                mat_idx=5,
            )
        n_bolts = max(2, int(round(6 * (a1 - a0) / (0.5 * math.pi))))
        for k in range(1, n_bolts + 1):
            ang = a0 + (a1 - a0) * (k / (n_bolts + 1))
            rb = R - 0.056 * R
            _add_socket_bolt(
                bm,
                (rb * math.cos(ang), rb * math.sin(ang), z_top - 0.005 * R),
                (0.0, 0.0, 1.0),
                0.0065 * R,
                washer_mat=1,
                head_mat=4,
                recess_mat=2,
            )

    # Flush Recessed Multi-Knuckle Titanium Piano Hinge + Actuator Bay centered at +X
    collar_spans, _ = piano_knuckle_spans(p)
    r_pocket_back = R - 0.050 * R
    r_strap_seat = R - 0.011 * R
    _add_annular_sector(bm, r_pocket_back, r_strap_seat, z_strap_bot, z_rec_floor, -alpha_rec, +alpha_rec, segments=12, mat_idx=1)
    _add_annular_sector(bm, r_strap_seat, R - 0.0015 * R, z_strap_bot, z_strap_bot + 0.0055 * R, -alpha_rec, +alpha_rec, segments=12, mat_idx=1)
    _add_annular_sector(bm, r_pocket_back - 0.014 * R, r_pocket_back, z_strap_bot, z_rec_floor + 0.018 * R, -alpha_rec, +alpha_rec, segments=12, mat_idx=5)

    for s_edge, ang_e in ((-1, -alpha_rec), (+1, +alpha_rec)):
        ang_in = ang_e - s_edge * 0.0040
        c_e, s_e = math.cos(ang_in), math.sin(ang_in)
        r_chk_out = R - 0.0018 * R
        r_mid = 0.5 * (r_pocket_back + r_chk_out)
        w_rad = r_chk_out - r_pocket_back
        _add_box(
            bm,
            (w_rad, 0.0085 * R, (z_top - 0.005 * R) - z_strap_bot),
            (r_mid * c_e, r_mid * s_e, 0.5 * (z_strap_bot + z_top - 0.005 * R)),
            rot_mat=Matrix.Rotation(ang_in, 4, "Z"),
            bevel=0.0020 * R,
            mat_idx=1,
        )

    _add_annular_sector(bm, r_bore, r_bore + 0.024 * R, 0.044 * R, 0.145 * R, -bay_half_ang, +bay_half_ang, segments=12, mat_idx=1)
    _add_annular_sector(bm, r_bore + 0.022 * R, r_pocket_back, 0.038 * R, 0.050 * R, -bay_half_ang, +bay_half_ang, segments=12, mat_idx=5)

    x_h = p.x_hinge
    z_h = p.z_hinge
    r_knuck = p.hinge_knuckle_radius
    r_pin = p.hinge_pin_radius
    for y0, y1 in collar_spans:
        y_mid = 0.5 * (y0 + y1)
        _add_flush_knuckle_barrel(bm, x_h, z_h, y0, y1, r_knuck, r_pin, knuck_mat=1, bushing_mat=4)
        x_back = math.sqrt(max(0.01, (r_pocket_back + 0.004 * R) ** 2 - y_mid ** 2))
        x_outer_strap = math.sqrt(max(0.01, (R - 0.0040 * R) ** 2 - max(abs(y0), abs(y1)) ** 2))
        poly_collar_strap = [
            (x_back, z_strap_bot + 0.006 * R),
            (x_outer_strap, z_strap_bot + 0.006 * R),
            (x_outer_strap, z_rec_floor + 0.004 * R),
            (x_h + r_knuck * 0.92, z_h - 0.002 * R),
            (x_h - r_knuck * 0.72, z_h - 0.006 * R),
            (x_back, z_rec_floor - 0.010 * R),
        ]
        _add_extruded_xz_polygon(bm, poly_collar_strap, y0 + 0.001 * R, y1 - 0.001 * R, bevel=0.0020 * R, mat_idx=1)
        for z_bolt in (z_strap_bot + 0.026 * R, z_strap_bot + 0.068 * R):
            _add_socket_bolt(
                bm,
                (x_outer_strap, y_mid, z_bolt),
                (1.0, 0.0, 0.0),
                0.0072 * R,
                washer_mat=2,
                head_mat=4,
                recess_mat=2,
                protrusion=0.0028 * R,
            )

    pin_y_max = p.hinge_bank_half_y + 0.010 * R
    _add_cylinder_between(bm, (x_h, -pin_y_max, z_h), (x_h, +pin_y_max, z_h), r_pin, segments=18, mat_idx=2)
    for sy in (-1, +1):
        _add_cylinder_between(bm, (x_h, sy * (pin_y_max - 0.002 * R), z_h), (x_h, sy * (pin_y_max + 0.006 * R), z_h), r_pin * 1.48, r_pin * 1.48, segments=14, mat_idx=1)
        _add_cylinder_between(bm, (x_h, sy * (pin_y_max + 0.005 * R), z_h), (x_h, sy * (pin_y_max + 0.016 * R), z_h), r_pin * 1.32, r_pin * 1.18, segments=6, mat_idx=4)

    for y_f in p.actuator_y_fracs:
        y_act = y_f * R
        x_b = p.act_base_x_r * R
        z_b = p.act_base_z_r * R
        ear_gap = 0.015 * R
        ear_t = 0.010 * R
        _add_box(bm, (0.068 * R, 2.0 * (ear_gap + ear_t) + 0.018 * R, 0.016 * R), (x_b, y_act, 0.044 * R), bevel=0.0022 * R, mat_idx=1)
        for sbx in (-0.022 * R, +0.022 * R):
            for sby in (-(ear_gap + ear_t + 0.003 * R), +(ear_gap + ear_t + 0.003 * R)):
                _add_socket_bolt(bm, (x_b + sbx, y_act + sby, 0.052 * R), (0.0, 0.0, 1.0), 0.0042 * R, washer_mat=1, head_mat=4, recess_mat=2)
        for dy in (-(ear_gap + 0.5 * ear_t), +(ear_gap + 0.5 * ear_t)):
            _add_box(bm, (0.046 * R, ear_t, (z_b - 0.040 * R) + 0.022 * R), (x_b, y_act + dy, 0.5 * (0.040 * R + z_b + 0.022 * R)), bevel=0.0025 * R, mat_idx=1)
        _add_cylinder_between(bm, (x_b, y_act - ear_gap - ear_t - 0.007 * R, z_b), (x_b, y_act + ear_gap + ear_t + 0.007 * R, z_b), 0.010 * R, segments=14, mat_idx=2)
        for sy_r in (-1, +1):
            _add_cylinder_between(bm, (x_b, y_act + sy_r * (ear_gap + ear_t + 0.001 * R), z_b), (x_b, y_act + sy_r * (ear_gap + ear_t + 0.005 * R), z_b), 0.013 * R, segments=12, mat_idx=4)
        _add_box(bm, (0.032 * R, 0.028 * R, 0.022 * R), (x_b + 0.042 * R, y_act + 0.026 * R, 0.056 * R), bevel=0.002 * R, mat_idx=1)
        _add_cylinder_z(bm, 0.009 * R, 0.009 * R, 0.066 * R, 0.084 * R, segments=6, center_xy=(x_b + 0.042 * R, y_act + 0.026 * R), mat_idx=6)

    return _finalize_proto("Proto_CollarSector", bm, coll, mat_list, recalc_normals=False)


def _build_proto_leaf_hinge_hw(
    p: RHFParams,
    coll: Any,
    mats: dict[str, Any],
) -> Any:
    """Build pivot-local leaf hinge hardware prototype for Petal 0 (cloned around Z for P0..P{N-1})."""
    from mods.OOPS_Parts.fairings.builder import (
        _add_cylinder_between,
        _add_extruded_xz_polygon,
        _add_flush_knuckle_barrel,
        _add_socket_bolt,
        _set_faces_mat,
    )

    mat_list = [
        mats["ti_forged"],
        mats["orthogrid_alu"],
        mats["pin_mos2"],
        mats["steel"],
    ]
    bm = bmesh.new()
    R = p.radius
    piv = Vector(petal_hinge_pivot_world(0, p))
    half_sec = p.petal_half_angle_rad

    def to_piv(pt: tuple[float, float, float]) -> tuple[float, float, float]:
        return (pt[0] - piv.x, pt[1] - piv.y, pt[2] - piv.z)

    # Curved inner base load ring across [-half_sec, +half_sec]
    z0_l = p.z_leaf_base
    z1_l = p.z_leaf_base + 0.058 * R
    n_seg = max(20, int(round(32 * (2.0 / p.petal_count))))
    r_in = R - p.wall_thickness
    r_out = R - p.skin_thickness + 0.002 * R
    rbi, rbo, rti, rto = [], [], [], []
    for i in range(n_seg + 1):
        ang = -half_sec + (2.0 * half_sec) * (i / n_seg)
        c, s = math.cos(ang), math.sin(ang)
        rbi.append(bm.verts.new(Vector(to_piv((r_in * c, r_in * s, z0_l)))))
        rbo.append(bm.verts.new(Vector(to_piv((r_out * c, r_out * s, z0_l)))))
        rti.append(bm.verts.new(Vector(to_piv((r_in * c, r_in * s, z1_l)))))
        rto.append(bm.verts.new(Vector(to_piv((r_out * c, r_out * s, z1_l)))))
    faces = []
    for i in range(n_seg):
        faces.append(bm.faces.new((rbo[i], rbo[i + 1], rto[i + 1], rto[i])))
        faces.append(bm.faces.new((rbi[i + 1], rbi[i], rti[i], rti[i + 1])))
        faces.append(bm.faces.new((rti[i], rto[i], rto[i + 1], rti[i + 1])))
        faces.append(bm.faces.new((rbi[i + 1], rbo[i + 1], rbo[i], rbi[i])))
    faces.append(bm.faces.new((rbi[0], rbo[0], rto[0], rti[0])))
    faces.append(bm.faces.new((rbo[-1], rbi[-1], rti[-1], rto[-1])))
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    _set_faces_mat(faces, 1)

    # Interlocking Leaf Piano Knuckles + flush upper straps & countersunk bolts
    _, leaf_spans = piano_knuckle_spans(p)
    r_knuck = p.hinge_knuckle_radius * 0.99
    r_pin = p.hinge_pin_radius
    z_strap_top_w = p.z_leaf_base + 0.068 * R
    for y0, y1 in leaf_spans:
        y_mid = 0.5 * (y0 + y1)
        _add_flush_knuckle_barrel(bm, 0.0, 0.0, y0, y1, r_knuck, r_pin, knuck_mat=0, bushing_mat=3)
        x_outer_w = math.sqrt(max(0.01, (R - 0.0040 * R) ** 2 - max(abs(y0), abs(y1)) ** 2))
        x_inner_w = math.sqrt(max(0.01, (R - p.wall_thickness + 0.004 * R) ** 2 - y_mid ** 2))
        x_out_p = x_outer_w - piv.x
        x_in_p = x_inner_w - piv.x
        z_base_p = p.z_leaf_base - piv.z
        z_top_p = z_strap_top_w - piv.z
        poly_leaf_strap = [
            (-r_knuck * 0.72, +0.004 * R),
            (+r_knuck * 0.92, +0.004 * R),
            (x_out_p, z_base_p + 0.002 * R),
            (x_out_p, z_top_p),
            (x_in_p, z_top_p),
            (x_in_p, z_base_p - 0.004 * R),
        ]
        _add_extruded_xz_polygon(bm, poly_leaf_strap, y0 + 0.001 * R, y1 - 0.001 * R, bevel=0.0020 * R, mat_idx=0)
        for z_bw in (p.z_leaf_base + 0.020 * R, p.z_leaf_base + 0.049 * R):
            _add_socket_bolt(bm, (x_out_p, y_mid, z_bw - piv.z), (1.0, 0.0, 0.0), 0.0068 * R, washer_mat=2, head_mat=3, recess_mat=2, protrusion=0.0026 * R)

    # Twin upper actuator gusset clevises
    for y_f in p.actuator_y_fracs:
        y_act = y_f * R
        xl, yl, zl = to_piv((p.act_leaf_x0_r * R, y_act, p.act_leaf_z0_r * R))
        x_wall = math.sqrt(max(0.01, (R - p.skin_thickness) ** 2 - y_act ** 2)) - piv.x
        z_ring_bot = p.z_leaf_base - piv.z
        ear_gap = 0.014 * R
        ear_t = 0.010 * R
        for s_ear in (-1, +1):
            ye0 = yl + s_ear * ear_gap
            ye1 = yl + s_ear * (ear_gap + ear_t)
            y_lo, y_hi = (ye0, ye1) if ye0 < ye1 else (ye1, ye0)
            poly = [
                (x_wall, z_ring_bot + 0.004 * R),
                (x_wall, z_ring_bot + 0.095 * R),
                (xl - 0.022 * R, zl + 0.026 * R),
                (xl - 0.024 * R, zl - 0.018 * R),
                (xl + 0.018 * R, zl - 0.020 * R),
                (x_wall - 0.014 * R, z_ring_bot + 0.004 * R),
            ]
            _add_extruded_xz_polygon(bm, poly, y_lo, y_hi, bevel=0.0022 * R, mat_idx=0)
        _add_cylinder_between(bm, (xl, yl - ear_gap - ear_t - 0.006 * R, zl), (xl, yl + ear_gap + ear_t + 0.006 * R, zl), 0.0095 * R, segments=14, mat_idx=2)
        for sy_r in (-1, +1):
            _add_cylinder_between(bm, (xl, yl + sy_r * (ear_gap + ear_t + 0.001 * R), zl), (xl, yl + sy_r * (ear_gap + ear_t + 0.0045 * R), zl), 0.0125 * R, segments=12, mat_idx=3)

    return _finalize_proto("Proto_LeafHingeHW", bm, coll, mat_list)


def _build_proto_actuators(
    p: RHFParams,
    coll: Any,
    mats: dict[str, Any],
) -> tuple[Any, Any, Any]:
    """Build ActuatorBarrel_A0 (+ merged SubSurf wiper), ActuatorBarrel_A1, and shared ActuatorRod."""
    from mods.OOPS_Parts.fairings.builder import (
        _add_box,
        _add_cylinder_between,
        _add_cylinder_z,
        _add_tube_along_points,
    )

    mat_list = [
        mats["ti_forged"],       # 0
        mats["chrome"],          # 1
        mats["pin_mos2"],        # 2
        mats["steel"],           # 3
        mats["elastomer_wiper"], # 4
        mats["gold"],            # 5
        mats["braided_hose"],    # 6
    ]
    R = p.radius
    c_b = p.act_clevis_base
    l_b = p.act_barrel_len
    r_b = p.act_barrel_radius

    barrels: list[Any] = []
    for idx in (0, 1):
        bm_b = bmesh.new()
        _add_cylinder_between(bm_b, (0.0, -0.012 * R, 0.0), (0.0, +0.012 * R, 0.0), 0.018 * R, segments=18, mat_idx=3)
        _add_cylinder_between(bm_b, (0.0, -0.0135 * R, 0.0), (0.0, +0.0135 * R, 0.0), 0.0135 * R, segments=16, mat_idx=5)
        _add_cylinder_between(bm_b, (0.0, -0.0145 * R, 0.0), (0.0, +0.0145 * R, 0.0), 0.011 * R, segments=14, mat_idx=2)
        _add_cylinder_z(bm_b, 0.010 * R, 0.011 * R, 0.011 * R, c_b, segments=14, mat_idx=3)
        _add_cylinder_z(bm_b, r_b * 1.15, r_b * 1.15, c_b, c_b + 0.022 * R, segments=20, mat_idx=0)
        _add_cylinder_z(bm_b, r_b, r_b, c_b + 0.022 * R, c_b + l_b - 0.022 * R, segments=22, mat_idx=0)
        _add_cylinder_z(bm_b, r_b * 1.09, r_b * 1.09, c_b + 0.44 * l_b, c_b + 0.56 * l_b, segments=20, mat_idx=0)

        z_port_lo = c_b + 0.036 * R
        z_port_hi = c_b + l_b - 0.030 * R
        y_h_off = (-0.016 * R) if idx == 0 else (+0.016 * R)
        x_in_dir = -1.0  # Inboard in petal-0 (+X) frame; rotates cleanly with psi_k for all N petals!

        for z_p in (z_port_lo, z_port_hi):
            _add_cylinder_between(bm_b, (0.0, 0.0, z_p), (x_in_dir * r_b * 1.58, y_h_off * 0.55, z_p), 0.0076 * R, segments=6, mat_idx=5)
            _add_cylinder_between(bm_b, (x_in_dir * r_b * 1.48, y_h_off * 0.55, z_p), (x_in_dir * r_b * 1.92, y_h_off * 0.85, z_p), 0.0064 * R, segments=10, mat_idx=3)

        hose_pts = [
            (x_in_dir * r_b * 1.88, y_h_off * 0.82, z_port_hi),
            (x_in_dir * r_b * 2.38, y_h_off * 1.35, z_port_hi - 0.025 * R),
            (x_in_dir * r_b * 2.52, y_h_off * 1.55, c_b + 0.52 * l_b),
            (x_in_dir * r_b * 2.36, y_h_off * 1.35, z_port_lo + 0.024 * R),
            (x_in_dir * r_b * 2.15, y_h_off * 0.95, z_port_lo - 0.016 * R),
            (x_in_dir * r_b * 1.48, y_h_off * 1.15, c_b - 0.008 * R),
        ]
        _add_tube_along_points(bm_b, hose_pts, 0.0062 * R, sides=10, mat_idx=6)

        hose2_pts = [
            (x_in_dir * r_b * 1.86, y_h_off * 0.82, z_port_lo),
            (x_in_dir * r_b * 2.34, y_h_off * 0.25, z_port_lo - 0.012 * R),
            (x_in_dir * r_b * 2.12, -y_h_off * 0.35, c_b - 0.002 * R),
            (x_in_dir * r_b * 1.50, -y_h_off * 0.75, c_b - 0.014 * R),
        ]
        _add_tube_along_points(bm_b, hose2_pts, 0.0056 * R, sides=10, mat_idx=6)

        _add_box(bm_b, (r_b * 1.65, 0.013 * R, 0.018 * R), (x_in_dir * r_b * 1.75, y_h_off * 1.12, c_b + 0.52 * l_b), bevel=0.0020 * R, mat_idx=3)
        _add_cylinder_z(bm_b, r_b * 1.14, r_b * 1.06, c_b + l_b - 0.022 * R, c_b + l_b - 0.004 * R, segments=12, mat_idx=3)
        metal_obj = _finalize_proto(f"__ActBarrelMetal_A{idx}", bm_b, coll, mat_list, split_angle_deg=34.0)

        # Molded smooth SubSurf elastomer accordion wiper (zero EDGE_SPLIT) merged cleanly into barrel
        bm_w = bmesh.new()
        z_w0 = c_b + l_b - 0.005 * R
        r_w_in = p.act_rod_radius * 1.12
        r_w_out = r_b * 0.96
        prof_w = [
            (r_w_out * 1.02, z_w0),
            (r_w_out * 0.98, z_w0 + 0.005 * R),
            (r_w_in * 1.26, z_w0 + 0.009 * R),
            (r_w_out * 0.88, z_w0 + 0.013 * R),
            (r_w_in * 1.22, z_w0 + 0.017 * R),
            (r_w_out * 0.80, z_w0 + 0.021 * R),
            (r_w_in * 1.18, z_w0 + 0.025 * R),
            (r_w_in * 1.28, z_w0 + 0.029 * R),
            (r_w_in * 1.05, z_w0 + 0.032 * R),
        ]
        n_ws = 16
        w_rings = [
            [bm_w.verts.new(Vector((rw * math.cos(2.0 * math.pi * k / n_ws), rw * math.sin(2.0 * math.pi * k / n_ws), zw))) for k in range(n_ws)]
            for rw, zw in prof_w
        ]
        for i in range(len(w_rings) - 1):
            r0_w, r1_w = w_rings[i], w_rings[i + 1]
            for k in range(n_ws):
                kn = (k + 1) % n_ws
                bm_w.faces.new((r0_w[k], r0_w[kn], r1_w[kn], r1_w[k]))
        wiper_obj = _finalize_proto(
            f"__ActWiper_A{idx}",
            bm_w,
            coll,
            [mats["elastomer_wiper"]],
            use_edge_split=False,
            subsurf_levels=1,
        )
        barrels.append(_join_evaluated(f"Proto_ActBarrel_A{idx}", [metal_obj, wiper_obj], coll))

    # Shared ActuatorRod prototype
    bm_r = bmesh.new()
    c_r = p.act_clevis_rod
    l_r = p.act_rod_len
    r_r = p.act_rod_radius
    _add_cylinder_between(bm_r, (0.0, -0.011 * R, 0.0), (0.0, +0.011 * R, 0.0), 0.0165 * R, segments=18, mat_idx=3)
    _add_cylinder_between(bm_r, (0.0, -0.0125 * R, 0.0), (0.0, +0.0125 * R, 0.0), 0.0125 * R, segments=16, mat_idx=5)
    _add_cylinder_between(bm_r, (0.0, -0.0135 * R, 0.0), (0.0, +0.0135 * R, 0.0), 0.010 * R, segments=14, mat_idx=2)
    _add_cylinder_z(bm_r, r_r * 1.42, r_r * 1.42, 0.011 * R, c_r, segments=6, mat_idx=3)
    _add_cylinder_z(bm_r, r_r, r_r, c_r, c_r + l_r, segments=20, mat_idx=1)
    rod_obj = _finalize_proto("Proto_ActRod", bm_r, coll, mat_list, split_angle_deg=34.0)

    return barrels[0], barrels[1], rod_obj


def _build_proto_seam_latches(
    p: RHFParams,
    coll: Any,
    mats: dict[str, Any],
) -> tuple[Any, Any]:
    """Build single canonical Cam-Hook Latch & Tapered Striker prototypes centered at local origin."""
    from mods.OOPS_Parts.fairings.builder import _add_box, _add_cylinder_between, _add_socket_bolt

    R = p.radius
    mat_list = [
        mats["ti_forged"],  # 0
        mats["steel"],      # 1
        mats["pin_mos2"],   # 2
    ]

    # 1. Cam-Hook Latch Assembly (local -X = inside groove leaf, +X = toward mating seam, +Y = outward radial)
    bm_l = bmesh.new()
    _add_box(bm_l, (0.044 * R, 0.026 * R, 0.106 * R), (-0.022 * R, 0.0, 0.0), bevel=0.0028 * R, mat_idx=0)
    for dz_j in (+0.022 * R, -0.022 * R):
        _add_box(bm_l, (0.026 * R, 0.020 * R, 0.018 * R), (-0.002 * R, 0.0, dz_j), bevel=0.0022 * R, mat_idx=1)
        _add_box(bm_l, (0.009 * R, 0.018 * R, 0.011 * R), (+0.008 * R, 0.0, 0.72 * dz_j), bevel=0.0014 * R, mat_idx=1)
    _add_cylinder_between(bm_l, (-0.018 * R, -0.015 * R, 0.0), (-0.018 * R, +0.015 * R, 0.0), 0.0072 * R, segments=14, mat_idx=2)
    for dz_b in (-0.038 * R, +0.038 * R):
        _add_socket_bolt(bm_l, (-0.022 * R, -0.013 * R, dz_b), (0.0, -1.0, 0.0), 0.0036 * R, washer_mat=0, head_mat=1, recess_mat=2)
    latch_obj = _finalize_proto("Proto_SeamLatch", bm_l, coll, mat_list)

    # 2. Tapered Hardened Striker Assembly (local +X = inside tongue leaf, -X = striker reach across seam)
    bm_s = bmesh.new()
    _add_box(bm_s, (0.042 * R, 0.026 * R, 0.094 * R), (+0.021 * R, 0.0, 0.0), bevel=0.0028 * R, mat_idx=0)
    for dz_tab in (-0.022 * R, +0.022 * R):
        _add_box(bm_s, (0.028 * R, 0.020 * R, 0.013 * R), (+0.004 * R, 0.0, dz_tab), bevel=0.0018 * R, mat_idx=1)
    s_reach = p.striker_protrusion_r * R
    _add_cylinder_between(bm_s, (+0.018 * R, 0.0, 0.0), (+0.004 * R, 0.0, 0.0), 0.0115 * R, segments=6, mat_idx=0)
    _add_cylinder_between(bm_s, (+0.004 * R, 0.0, 0.0), (-0.78 * s_reach, 0.0, 0.0), 0.0086 * R, 0.0080 * R, segments=14, mat_idx=1)
    _add_cylinder_between(bm_s, (-0.78 * s_reach, 0.0, 0.0), (-s_reach, 0.0, 0.0), 0.0080 * R, 0.0045 * R, segments=14, mat_idx=1)
    for dz_b in (-0.034 * R, +0.034 * R):
        _add_socket_bolt(bm_s, (+0.021 * R, -0.013 * R, dz_b), (0.0, -1.0, 0.0), 0.0036 * R, washer_mat=0, head_mat=1, recess_mat=2)
    striker_obj = _finalize_proto("Proto_SeamStriker", bm_s, coll, mat_list)

    return latch_obj, striker_obj


def _build_hw_prototypes(
    cfg: RHFTierConfig,
    coll: Any,
    mats: dict[str, Any],
) -> dict[str, Any]:
    """Build all unique RHF_HardwareMat prototypes (collar, hinge, actuators, latches, all 3 decks)."""
    from mods.OOPS_Parts.fairings.builder import (
        _build_deck_deploy_rail,
        _build_deck_flat_bulkhead,
        _build_deck_truss_pedestal,
    )

    p = cfg.params
    protos: dict[str, Any] = {}
    protos["CollarSector"] = _build_proto_collar_sector(p, coll, mats)
    protos["LeafHingeHW"] = _build_proto_leaf_hinge_hw(p, coll, mats)
    b0, b1, rod = _build_proto_actuators(p, coll, mats)
    protos["ActBarrel_A0"] = b0
    protos["ActBarrel_A1"] = b1
    protos["ActRod"] = rod
    latch, striker = _build_proto_seam_latches(p, coll, mats)
    protos["SeamLatch"] = latch
    protos["SeamStriker"] = striker

    # All 3 Payload Decks (with every discrete auto-sizing diameter from kinematics.py!)
    flat = _build_deck_flat_bulkhead(p, coll, mats)
    _bake_modifiers_to_mesh(flat)
    bm_f = bmesh.new()
    bm_f.from_mesh(flat.data)
    _triangulate_ngons(bm_f)
    bm_f.to_mesh(flat.data)
    bm_f.free()
    flat.data.polygons.foreach_set("use_smooth", [True] * len(flat.data.polygons))
    flat.data.update()
    protos["Deck_Flat"] = flat

    for ad in p.adapter_diameters:
        ac = adapter_code(ad)
        tr = _build_deck_truss_pedestal(p, ad, coll, mats)
        _bake_modifiers_to_mesh(tr)
        bm_t = bmesh.new()
        bm_t.from_mesh(tr.data)
        _triangulate_ngons(bm_t)
        bm_t.to_mesh(tr.data)
        bm_t.free()
        tr.data.polygons.foreach_set("use_smooth", [True] * len(tr.data.polygons))
        tr.data.update()
        protos[f"Deck_Truss_{ac}"] = tr

        rl = _build_deck_deploy_rail(p, ad, coll, mats)
        _bake_modifiers_to_mesh(rl)
        bm_r = bmesh.new()
        bm_r.from_mesh(rl.data)
        _triangulate_ngons(bm_r)
        bm_r.to_mesh(rl.data)
        bm_r.free()
        rl.data.polygons.foreach_set("use_smooth", [True] * len(rl.data.polygons))
        rl.data.update()
        protos[f"Deck_Rail_{ac}"] = rl

    return protos


# ---------------------------------------------------------------------------
# Priority Shelf-Packer & Cycles CPU PBR Baker (OpenGL +Y Normal, Smoothness Alpha)
# ---------------------------------------------------------------------------


def _pack_squares_into_unit_uv(
    weights: Sequence[tuple[str, float]],
    *,
    margin: float = 0.007,
) -> dict[str, tuple[float, float, float]]:
    ordered = sorted(weights, key=lambda kv: kv[1], reverse=True)
    usable = 1.0 - 2.0 * margin

    def _try_pack(scale: float) -> dict[str, tuple[float, float, float]] | None:
        placed: dict[str, tuple[float, float, float]] = {}
        x, y, row_h = margin, margin, 0.0
        for name, w in ordered:
            side = w * scale
            if side > usable:
                return None
            if x + side > 1.0 - margin + 1e-9:
                x = margin
                y += row_h + margin
                row_h = 0.0
            if y + side > 1.0 - margin + 1e-9:
                return None
            placed[name] = (x, y, side)
            x += side + margin
            row_h = max(row_h, side)
        return placed

    lo, hi = 0.01, 2.0
    best: dict[str, tuple[float, float, float]] | None = None
    for _ in range(44):
        mid = 0.5 * (lo + hi)
        res = _try_pack(mid)
        if res is not None:
            best = res
            lo = mid
        else:
            hi = mid
    if best is None:
        raise RuntimeError("Failed to pack hardware prototype UV tiles")
    return best


def _unwrap_and_pack_hw_prototypes(
    protos: dict[str, Any],
    *,
    margin: float = 0.007,
) -> dict[str, tuple[float, float, float]]:
    """Smart-project & priority-pack all RHF_HardwareMat prototypes onto [0, 1]^2."""
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")

    # Hero close-up mechanical hardware receives extra texel weight
    priority_boost = {
        "CollarSector": 1.38,
        "LeafHingeHW": 1.35,
        "ActBarrel_A0": 1.35,
        "ActBarrel_A1": 1.35,
        "ActRod": 1.25,
        "SeamLatch": 1.30,
        "SeamStriker": 1.30,
    }

    weights: list[tuple[str, float]] = []
    for key, obj in protos.items():
        mesh = obj.data
        if not mesh.uv_layers:
            mesh.uv_layers.new(name="UVMap")
        mesh.uv_layers.active_index = 0
        mesh.uv_layers[0].active = True
        mesh.uv_layers[0].active_render = True

        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(
            angle_limit=math.radians(60.0),
            island_margin=0.015,
            area_weight=0.0,
            correct_aspect=True,
            scale_to_bounds=True,
        )
        bpy.ops.object.mode_set(mode="OBJECT")

        area = sum(poly.area for poly in mesh.polygons)
        base_w = max(0.32, math.sqrt(max(area, 1e-4)))
        weights.append((key, base_w * priority_boost.get(key, 0.88)))

    tiles = _pack_squares_into_unit_uv(weights, margin=margin)
    for key, obj in protos.items():
        u0, v0, side = tiles[key]
        uv_layer = obj.data.uv_layers[0].data
        us = [d.uv.x for d in uv_layer]
        vs = [d.uv.y for d in uv_layer]
        if not us:
            continue
        umin, umax = min(us), max(us)
        vmin, vmax = min(vs), max(vs)
        span = max(umax - umin, vmax - vmin, 1e-6)
        u_pad = 0.5 * (span - (umax - umin))
        v_pad = 0.5 * (span - (vmax - vmin))
        for d in uv_layer:
            nu = (d.uv.x - umin + u_pad) / span
            nv = (d.uv.y - vmin + v_pad) / span
            d.uv.x = u0 + nu * side
            d.uv.y = v0 + nv * side
        obj.data.update()

    bpy.ops.object.select_all(action="DESELECT")
    return tiles


def _place_hw_prototypes_for_baking(protos: dict[str, Any], diameter_m: float) -> None:
    cols = 4
    spacing = max(3.6, diameter_m * 1.45)
    for idx, obj in enumerate(protos.values()):
        verts = obj.data.vertices
        if verts:
            cx = 0.5 * (min(v.co.x for v in verts) + max(v.co.x for v in verts))
            cy = 0.5 * (min(v.co.y for v in verts) + max(v.co.y for v in verts))
        else:
            cx, cy = 0.0, 0.0
        obj.location = Vector(((idx % cols) * spacing - cx, (idx // cols) * spacing - cy, 0.0))


def _new_bake_buffer(name: str, size: int, fill_rgba: tuple[float, float, float, float]) -> Any:
    img = bpy.data.images.new(name=name, width=size, height=size, alpha=True, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    arr = np.empty((size * size, 4), dtype=np.float32)
    arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3] = fill_rgba
    img.pixels.foreach_set(arr.ravel())
    return img


def _read_image_rgba(img: Any) -> Any:
    w, h = img.size
    arr = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(arr)
    return arr.reshape((h, w, 4))


def _save_png_array(arr: Any, filepath: Path, *, has_alpha: bool = True) -> None:
    h, w, _ = arr.shape
    filepath.parent.mkdir(parents=True, exist_ok=True)
    img = bpy.data.images.new(
        name=f"__save_{filepath.stem}",
        width=w,
        height=h,
        alpha=has_alpha,
        float_buffer=False,
    )
    img.colorspace_settings.name = "Non-Color"
    img.alpha_mode = "STRAIGHT"
    clamped = np.clip(arr, 0.0, 1.0).astype(np.float32)
    img.pixels.foreach_set(clamped.ravel())
    img.filepath_raw = str(filepath)
    img.file_format = "PNG"

    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA" if has_alpha else "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 15
    img.save()
    bpy.data.images.remove(img)


def _linear_to_srgb(rgb: Any) -> Any:
    c = np.clip(rgb, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1.0 / 2.4) - 0.055)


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
    bake_type: str,
    samples: int,
    fill_rgba: tuple[float, float, float, float],
    label: str,
) -> Any:
    t0 = time.monotonic()
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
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
        bake_cfg.normal_g = "POS_Y"  # OpenGL +Y (verified against export_alr_mu.py & KSP/Unity PNG normal)
        bake_cfg.normal_b = "POS_Z"

    buf = _new_bake_buffer(f"__buf_{label}", TEX_SIZE, fill_rgba=fill_rgba)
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
    print(f"[Bake] {label:<28s} ({bake_type:<6s}, {samples:2d} spp, {TEX_SIZE}x{TEX_SIZE}) in {time.monotonic() - t0:.1f}s")
    return arr


def _compute_deferred_smoothness(rough_arr: Any, metal_arr: Any) -> Any:
    """Deferred + KSP/Bumped Specular Smoothness curve matching SKILL.md & spec.md targets."""
    rough = np.clip(rough_arr[:, :, 0], 0.0, 1.0)
    metal = np.clip(metal_arr[:, :, 0], 0.0, 1.0)
    return np.clip(np.power(1.0 - rough, 1.25) * (0.45 + 0.55 * metal), 0.065, 0.95)


def _save_2x2_preview(tl: Any, tr: Any, bl: Any, br: Any, out_path: Path) -> None:
    def _down4(img_rgba: Any) -> Any:
        return img_rgba.reshape((512, 4, 512, 4, 4)).mean(axis=(1, 3))

    q_tl = _down4(tl)
    q_tr = _down4(tr)
    q_bl = _down4(bl)
    q_br = _down4(br)
    preview = np.ones((1024, 1024, 4), dtype=np.float32)
    preview[512:1024, 0:512, :3] = q_tl[:, :, :3]
    preview[512:1024, 512:1024, :3] = q_tr[:, :, :3]
    preview[0:512, 0:512, :3] = q_bl[:, :, :3]
    preview[0:512, 512:1024, :3] = q_br[:, :, :3]
    preview[511:513, :, :3] = 0.08
    preview[:, 511:513, :3] = 0.08
    _save_png_array(preview, out_path, has_alpha=False)
    print(f"[Bake] Saved atlas preview: {out_path}")


def _build_shell_height_material(
    name: str,
    *,
    mode: str,  # "half_tps_dorsal", "windward_tps", "full_tps", "bare_metal"
    radius_m: float,
    s_og_total: float,
    p: RHFParams,
) -> Any:
    """Build exact scalar height-in-meters Emission shader matching materials_pbr.py sub-pixel for sub-pixel.

    Bypasses Cycles bake's zeroed secondary-UV differentials so 24cm hex TPS bevels, graphite edge
    retainers, RCC joints, 304L TIG welds, staggered lap seams, rivets, and hatches bake into
    razor-sharp OpenGL +Y tangent-space normal maps.
    """
    from mods.OOPS_Parts.fairings.materials_pbr import (
        HEX_TILE_PITCH_M,
        _build_hex_grid_nodes,
        _eval_access_hatches,
        _eval_stepped_tps_masks,
        _map_range,
        _math,
        _mix_float,
        _scaled_vector,
        _tex_noise,
        _uv_socket,
        tier_ring_pitch_m,
        tier_rivet_pitch_m,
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
    shell_uv = _uv_socket(nodes, "ShellCoords")
    sep_shell = nodes.new("ShaderNodeSeparateXYZ")
    links.new(shell_uv, sep_shell.inputs["Vector"])
    u_phi = sep_shell.outputs["X"]
    z_world = sep_shell.outputs["Y"]
    sep_phys = nodes.new("ShaderNodeSeparateXYZ")
    links.new(phys_uv, sep_phys.inputs["Vector"])

    barrel_master = p.barrel_height(MASTER_HEIGHT_KEY)
    z_base_ref = 0.371 * radius_m
    ring_pitch = tier_ring_pitch_m(radius_m)
    riv_pitch = tier_rivet_pitch_m(radius_m, 0.095)
    r_scale2 = (riv_pitch / 0.095) ** 2

    # Helper: stainless / panel skin height in meters (tier-scaled rings, 5 staggered bays, rivets, hatches)
    def _skin_height() -> Any:
        z_rel = _math(nodes, links, "SUBTRACT", z_world, z_base_ref)
        z_scaled = _math(nodes, links, "DIVIDE", z_rel, ring_pitch)
        ring_id = _math(nodes, links, "FLOOR", z_scaled)
        z_frac = _math(nodes, links, "FRACT", z_scaled)
        d_weld = _math(nodes, links, "MINIMUM", z_frac, _math(nodes, links, "SUBTRACT", 1.0, z_frac))

        ring_parity = _math(nodes, links, "MODULO", _math(nodes, links, "ABSOLUTE", ring_id), 2.0)
        u_stag = _math(
            nodes, links, "ADD",
            _math(nodes, links, "MULTIPLY", u_phi, 5.0),
            _math(nodes, links, "MULTIPLY", ring_parity, 0.5),
        )
        u_frac_p = _math(nodes, links, "FRACT", u_stag)
        d_vseam = _math(nodes, links, "MINIMUM", u_frac_p, _math(nodes, links, "SUBTRACT", 1.0, u_frac_p))

        weld_bead = _map_range(nodes, links, d_weld, 0.0, 0.015, 1.0, 0.0, interpolation="SMOOTHSTEP")
        vert_seam = _map_range(nodes, links, d_vseam, 0.0, 0.018, 1.0, 0.0, interpolation="SMOOTHSTEP")

        # Paired rivet rows flanking horizontal ring welds
        d_riv_z = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", d_weld, 0.052))
        u_riv = _math(nodes, links, "FRACT", _math(nodes, links, "DIVIDE", sep_phys.outputs["X"], riv_pitch))
        d_riv_u = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", u_riv, 0.5))
        du_m = _math(nodes, links, "MULTIPLY", d_riv_u, riv_pitch)
        dz_m = _math(nodes, links, "MULTIPLY", d_riv_z, ring_pitch)
        r2 = _math(nodes, links, "ADD", _math(nodes, links, "MULTIPLY", du_m, du_m), _math(nodes, links, "MULTIPLY", dz_m, dz_m))
        riv_mask = _map_range(nodes, links, r2, 0.000022 * r_scale2, 0.000080 * r_scale2, 1.0, 0.0)

        # Metallic access hatches
        _, hatch_groove, hatch_latch = _eval_access_hatches(nodes, links, u_phi, z_world, radius_m=radius_m)
        hatch_incise = _math(nodes, links, "MAXIMUM", hatch_groove, hatch_latch, clamp=True)

        # Circumferential brushed grain + mild oil-canning
        brush_vec = _scaled_vector(nodes, links, phys_uv, (2.0, 56.0, 1.0))
        brush_n = _tex_noise(nodes, links, brush_vec, scale=14.0, detail=8.0, roughness=0.64)
        oilcan_n = _tex_noise(nodes, links, phys_uv, scale=1.6, detail=3.0, roughness=0.48)

        h = _math(nodes, links, "MULTIPLY", oilcan_n, 0.00045)
        h = _math(nodes, links, "ADD", h, _math(nodes, links, "MULTIPLY", brush_n, 0.00032))
        h = _math(nodes, links, "ADD", h, _math(nodes, links, "MULTIPLY", weld_bead, 0.0024))
        h = _math(nodes, links, "SUBTRACT", h, _math(nodes, links, "MULTIPLY", vert_seam, 0.0022))
        h = _math(nodes, links, "ADD", h, _math(nodes, links, "MULTIPLY", riv_mask, 0.0014))
        h = _math(nodes, links, "SUBTRACT", h, _math(nodes, links, "MULTIPLY", hatch_incise, 0.0034))
        return h

    if mode == "bare_metal":
        h_total = _skin_height()
    else:
        tps_mode = (
            "dorsal_bleed"
            if mode == "half_tps_dorsal"
            else ("windward_full" if mode == "windward_tps" else "dark_full")
        )
        edge_norm, _r_tone, _r_rough, r_height, cid, gv = _build_hex_grid_nodes(
            nodes, links, phys_uv, tile_pitch_m=HEX_TILE_PITCH_M
        )
        is_tps, is_rcc, _ret_mask, ret_groove, ret_height, rcc_joint = _eval_stepped_tps_masks(
            nodes,
            links,
            cid,
            gv,
            radius_m=radius_m,
            s_og_total=s_og_total,
            mode=tps_mode,
            tile_pitch_m=HEX_TILE_PITCH_M,
            barrel_master_m=barrel_master,
        )

        # Beveled 24cm hex ceramic TPS height (6.8 mm crisp tile bevel + per-tile jitter + ceramic grain)
        tile_height = _map_range(nodes, links, edge_norm, 0.865, 0.958, 1.0, 0.0, interpolation="SMOOTHSTEP")
        jitter_h = _map_range(nodes, links, r_height, 0.0, 1.0, 0.88, 1.00)
        micro_grain = _tex_noise(nodes, links, phys_uv, scale=95.0, detail=8.0, roughness=0.68)
        h_tps = _math(
            nodes, links, "ADD",
            _math(nodes, links, "MULTIPLY", _math(nodes, links, "MULTIPLY", tile_height, jitter_h), 0.0068),
            _math(nodes, links, "MULTIPLY", micro_grain, 0.00038),
        )

        # RCC nose cap height (expansion joint + carbon-carbon weave)
        weave = _tex_noise(nodes, links, phys_uv, scale=110.0, detail=7.0, roughness=0.68)
        zf = _math(nodes, links, "FRACT", _math(nodes, links, "DIVIDE", z_world, 0.52))
        dz = _math(nodes, links, "MINIMUM", zf, _math(nodes, links, "SUBTRACT", 1.0, zf))
        joint = _map_range(nodes, links, dz, 0.0, 0.015, 1.0, 0.0, interpolation="SMOOTHSTEP")
        joint = _math(nodes, links, "MAXIMUM", joint, rcc_joint, clamp=True)
        h_rcc = _math(
            nodes, links, "ADD",
            _math(nodes, links, "MULTIPLY", _math(nodes, links, "SUBTRACT", 1.0, joint, clamp=True), 0.0032),
            _math(nodes, links, "MULTIPLY", weave, 0.00028),
        )

        if mode == "half_tps_dorsal":
            h_skin = _skin_height()
            h_skin = _math(nodes, links, "ADD", h_skin, _math(nodes, links, "MULTIPLY", ret_height, 0.0028))
            h_skin = _math(nodes, links, "SUBTRACT", h_skin, _math(nodes, links, "MULTIPLY", ret_groove, 0.0024))
            h_blend = _mix_float(nodes, links, factor=is_tps, a=h_skin, b=h_tps)
            h_total = _mix_float(nodes, links, factor=is_rcc, a=h_blend, b=h_rcc)
        else:
            h_total = _mix_float(nodes, links, factor=is_rcc, a=h_tps, b=h_rcc)

    # Shift height by +0.05m so all values are strictly positive inside the float32 Emission buffer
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
    chart_box: tuple[float, float, float, float],
    p: RHFParams,
    *,
    strength: float = 1.0,
) -> None:
    """Convert float32 height field inside ``chart_box`` to OpenGL +Y tangent-space normal map in ``nrm_dest``."""
    H_img, W_img, _ = h_arr.shape
    u0, v0, u1, v1 = chart_box
    x0 = max(0, int(math.floor(u0 * W_img)))
    x1 = min(W_img, int(math.ceil(u1 * W_img)))
    y0 = max(0, int(math.floor(v0 * H_img)))
    y1 = min(H_img, int(math.ceil(v1 * H_img)))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return

    h_sub = h_arr[y0:y1, x0:x1, 0].astype(np.float32)
    # 3x3 Scharr gradient (symmetric, low-aliasing, exact edge clamping)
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

    # Exact physical pixel pitch (dx_m varies smoothly with ogive radius r(v), clamped at 0.28*R near nose)
    barrel_master = p.barrel_height(MASTER_HEIGHT_KEY)
    s_og_total = _s_og_total_for(p)
    s_span = barrel_master + s_og_total
    dy_m = s_span / max(1, (y1 - y0))

    # Row-by-row outer radius for physically uniform bevel angle up the ogive
    vs = np.linspace(0.0, 1.0, y1 - y0, dtype=np.float32)
    s_from_og = -barrel_master + vs * s_span
    z_og0 = p.ogive_start_z(MASTER_HEIGHT_KEY)
    r_rows = np.empty(y1 - y0, dtype=np.float32)
    for ir, sf in enumerate(s_from_og):
        if sf <= 0.0:
            r_rows[ir] = p.radius
        else:
            # Approximate z along ogive (good to <1% for pixel pitch scaling)
            z_est = min(
                p.total_height(MASTER_HEIGHT_KEY) - 1e-3,
                z_og0 + sf * (p.ogive_height(MASTER_HEIGHT_KEY) / max(s_og_total, 1e-4)),
            )
            r_o, _ = oml_radius_and_slope(float(z_est), p, MASTER_HEIGHT_KEY)
            r_rows[ir] = max(0.28 * p.radius, r_o)

    dx_m = (r_rows[:, None] * p.petal_sector_rad) / max(1, (x1 - x0))

    # OpenGL +Y tangent-space normal: nx = -dH/dx, ny = -dH/dy, nz = +1
    nx = -(dh_dx / dx_m) * strength
    ny = -(dh_dy / dy_m) * strength
    nz = np.ones_like(nx)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    nx *= inv_len
    ny *= inv_len
    nz *= inv_len

    # Write normal chart + extend bleed margin cleanly by BAKE_MARGIN pixels
    pad = BAKE_MARGIN
    px0, px1 = max(0, x0 - pad), min(W_img, x1 + pad)
    py0, py1 = max(0, y0 - pad), min(H_img, y1 + pad)

    sub_rgb = np.stack([0.5 * nx + 0.5, 0.5 * ny + 0.5, 0.5 * nz + 0.5], axis=2)
    nrm_dest[y0:y1, x0:x1, :3] = sub_rgb
    # Clean nearest-edge padding into bleed gutter (zero mipmap halo)
    if x0 > px0:
        nrm_dest[y0:y1, px0:x0, :3] = sub_rgb[:, :1, :]
    if px1 > x1:
        nrm_dest[y0:y1, x1:px1, :3] = sub_rgb[:, -1:, :]
    if y0 > py0:
        nrm_dest[py0:y0, px0:px1, :3] = nrm_dest[y0 : y0 + 1, px0:px1, :3]
    if py1 > y1:
        nrm_dest[y1:py1, px0:px1, :3] = nrm_dest[y1 - 1 : y1, px0:px1, :3]


def _bake_shell_atlas(
    cfg: RHFTierConfig,
    proxies: dict[str, Any],
    mats: dict[str, Any],
) -> None:
    """Bake all 5 DIFF + 3 crisp height-derived NRM 2048x2048 colocated PNGs for RHF_ShellMat."""
    from mods.OOPS_Parts.fairings.materials_pbr import apply_finish_variant

    p = cfg.params
    N = p.petal_count
    charts = _shell_chart_boxes(N)
    objs = list(proxies.values())
    outer_objs = [proxies[f"outer_{k}"] for k in range(N)]
    active_mats = list({m for o in objs for m in o.data.materials if m is not None})
    s_og = _s_og_total_for(p)
    barrel_master = p.barrel_height(MASTER_HEIGHT_KEY)

    # Gentle geometric AO pass (interior/rope proxies + clean outer OML)
    ao_arr = _run_bake_pass(objs, active_mats, bake_type="AO", samples=12, fill_rgba=(1.0, 1.0, 1.0, 1.0), label=f"{cfg.prefix}_shell_AO")
    ao_gain = 0.86 + 0.14 * np.clip(ao_arr[:, :, :1], 0.0, 1.0)

    # Base Cycles normal bake for right-strip Object-coord proxies (rope, orthogrid, liner, seam_ti)
    apply_finish_variant("StarshipTPS", mats, radius_m=p.radius, s_og_total=s_og, barrel_master_m=barrel_master)
    base_strip_nrm = _run_bake_pass(objs, active_mats, bake_type="NORMAL", samples=4, fill_rgba=(0.5, 0.5, 1.0, 1.0), label=f"{cfg.prefix}_strip_NRM")

    # Build height-in-meters shaders for outer OML normal derivation (sub-pixel aligned with DIFF!)
    h_mat_half_dorsal = _build_shell_height_material("__H_HalfDorsal", mode="half_tps_dorsal", radius_m=p.radius, s_og_total=s_og, p=p)
    h_mat_windward = _build_shell_height_material("__H_Windward", mode="windward_tps", radius_m=p.radius, s_og_total=s_og, p=p)
    h_mat_full_tps = _build_shell_height_material("__H_FullTPS", mode="full_tps", radius_m=p.radius, s_og_total=s_og, p=p)
    h_mat_bare = _build_shell_height_material("__H_BareMetal", mode="bare_metal", radius_m=p.radius, s_og_total=s_og, p=p)

    def _bake_height_nrm(dorsal_hmat: Any, windward_hmat: Any, out_stem: str) -> Any:
        saved_mats = [o.data.materials[0] for o in outer_objs]
        try:
            for k, o in enumerate(outer_objs):
                o.data.materials[0] = dorsal_hmat if _petal_tps_is_dorsal_bleed(k, N) else windward_hmat
            h_mats = list({o.data.materials[0] for o in outer_objs})
            h_arr = _run_bake_pass(outer_objs, h_mats, bake_type="EMIT", samples=6, fill_rgba=(0.05, 0.05, 0.05, 1.0), label=f"{out_stem}_H")
        finally:
            for o, sm in zip(outer_objs, saved_mats):
                o.data.materials[0] = sm

        nrm_out = np.ones((TEX_SIZE, TEX_SIZE, 4), dtype=np.float32)
        nrm_out[:, :, :3] = np.clip(base_strip_nrm[:, :, :3], 0.0, 1.0)
        for k in range(N):
            _height_chart_to_opengl_normal(h_arr, nrm_out, charts[f"outer_{k}"], p, strength=1.15)
        out_path = RHF_PARTS_DIR / f"{out_stem}.png"
        _save_png_array(nrm_out, out_path, has_alpha=False)

        # Verify crisp normal contrast across outer OML
        u0, v0, u1, v1 = charts["outer_0"]
        patch = nrm_out[int(v0 * TEX_SIZE) : int(v1 * TEX_SIZE), int(u0 * TEX_SIZE) : int(u1 * TEX_SIZE), :3]
        print(
            f"[Bake] {out_path.name:<32s} Outer0 NRM std=({patch[:,:,0].std():.4f},{patch[:,:,1].std():.4f}) "
            f"R=[{patch[:,:,0].min():.2f},{patch[:,:,0].max():.2f}] G=[{patch[:,:,1].min():.2f},{patch[:,:,1].max():.2f}]"
        )
        return nrm_out

    nrm_half = _bake_height_nrm(h_mat_half_dorsal, h_mat_windward, cfg.nrm_half_tps_stem)
    _bake_height_nrm(h_mat_full_tps, h_mat_full_tps, cfg.nrm_full_tps_stem)
    _bake_height_nrm(h_mat_bare, h_mat_bare, cfg.nrm_bare_metal_stem)

    for hm in (h_mat_half_dorsal, h_mat_windward, h_mat_full_tps, h_mat_bare):
        bpy.data.materials.remove(hm)

    def _bake_diff(finish_key: Any, out_stem: str) -> Any:
        apply_finish_variant(finish_key, mats, radius_m=p.radius, s_og_total=s_og, barrel_master_m=barrel_master)

        saved = _route_bsdf_socket_to_emission(active_mats, "Base Color")
        try:
            albedo_lin = _run_bake_pass(objs, active_mats, bake_type="EMIT", samples=6, fill_rgba=(0.04, 0.042, 0.048, 1.0), label=f"{out_stem}_rgb")
        finally:
            _restore_material_outputs(active_mats, saved)

        saved = _route_bsdf_socket_to_emission(active_mats, "Roughness")
        try:
            rough_arr = _run_bake_pass(objs, active_mats, bake_type="EMIT", samples=4, fill_rgba=(0.55, 0.55, 0.55, 1.0), label=f"{out_stem}_rgh")
        finally:
            _restore_material_outputs(active_mats, saved)

        saved = _route_bsdf_socket_to_emission(active_mats, "Metallic")
        try:
            metal_arr = _run_bake_pass(objs, active_mats, bake_type="EMIT", samples=4, fill_rgba=(0.15, 0.15, 0.15, 1.0), label=f"{out_stem}_met")
        finally:
            _restore_material_outputs(active_mats, saved)

        rgb_srgb = _linear_to_srgb(albedo_lin[:, :, :3] * ao_gain)
        smoothness = _compute_deferred_smoothness(rough_arr, metal_arr)

        rgba = np.empty((TEX_SIZE, TEX_SIZE, 4), dtype=np.float32)
        rgba[:, :, :3] = rgb_srgb
        rgba[:, :, 3] = smoothness
        out_path = RHF_PARTS_DIR / f"{out_stem}.png"
        _save_png_array(rgba, out_path, has_alpha=True)

        a_u8 = smoothness * 255.0
        print(
            f"[Bake] {out_path.name:<32s} RGB=({rgb_srgb[:,:,0].mean()*255:.0f},{rgb_srgb[:,:,1].mean()*255:.0f},{rgb_srgb[:,:,2].mean()*255:.0f}) "
            f"Smoothness min/mean/max={a_u8.min():.0f}/{a_u8.mean():.0f}/{a_u8.max():.0f}"
        )
        return rgba

    # 5 Diffuse + Smoothness Alpha atlases
    diff_starship = _bake_diff("StarshipTPS", cfg.diff_starship_stem)
    diff_restock = _bake_diff("ReStockWhite", cfg.diff_restock_stem)
    _bake_diff("ReStockClean", cfg.diff_restock_clean_stem)
    _bake_diff("DarkThermal", cfg.diff_dark_stem)
    _bake_diff("BareStainless", cfg.diff_bare_stem)

    alpha_vis = np.concatenate(
        [diff_starship[:, :, 3:4]] * 3 + [np.ones((TEX_SIZE, TEX_SIZE, 1), dtype=np.float32)],
        axis=2,
    )
    _save_2x2_preview(diff_starship, diff_restock, alpha_vis, nrm_half, cfg.shell_preview_path)


def _bake_hw_atlas(
    cfg: RHFTierConfig,
    protos: dict[str, Any],
    mats: dict[str, Any],
) -> None:
    """Bake Flight DIFF, Dark DIFF, and shared NRM 2048x2048 colocated PNGs for RHF_HardwareMat."""
    from mods.OOPS_Parts.fairings.materials_pbr import apply_finish_variant

    p = cfg.params
    objs = list(protos.values())
    active_mats = list({m for o in objs for m in o.data.materials if m is not None})
    s_og = _s_og_total_for(p)

    # Hide all non-hardware objects (none left in scene, clean local AO)
    ao_arr = _run_bake_pass(objs, active_mats, bake_type="AO", samples=16, fill_rgba=(1.0, 1.0, 1.0, 1.0), label=f"{cfg.prefix}_hw_AO")
    ao_gain = 0.78 + 0.22 * np.clip(ao_arr[:, :, :1], 0.0, 1.0)

    apply_finish_variant("StarshipTPS", mats, radius_m=p.radius, s_og_total=s_og)
    nrm_raw = _run_bake_pass(objs, active_mats, bake_type="NORMAL", samples=4, fill_rgba=(0.5, 0.5, 1.0, 1.0), label=cfg.hw_nrm_stem)
    # Boost hardware micro-normal contrast 1.6x around tangent neutral (0,0,1) so CNC grain & hoses pop in KSP
    nx = (nrm_raw[:, :, 0] * 2.0 - 1.0) * 1.6
    ny = (nrm_raw[:, :, 1] * 2.0 - 1.0) * 1.6
    nz = np.maximum(0.05, nrm_raw[:, :, 2] * 2.0 - 1.0)
    inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    nrm_out = np.ones((TEX_SIZE, TEX_SIZE, 4), dtype=np.float32)
    nrm_out[:, :, 0] = np.clip(0.5 * (nx * inv_l) + 0.5, 0.0, 1.0)
    nrm_out[:, :, 1] = np.clip(0.5 * (ny * inv_l) + 0.5, 0.0, 1.0)
    nrm_out[:, :, 2] = np.clip(0.5 * (nz * inv_l) + 0.5, 0.0, 1.0)
    _save_png_array(nrm_out, RHF_PARTS_DIR / f"{cfg.hw_nrm_stem}.png", has_alpha=False)

    def _bake_hw_diff(finish_key: Any, out_stem: str) -> Any:
        apply_finish_variant(finish_key, mats, radius_m=p.radius, s_og_total=s_og)

        saved = _route_bsdf_socket_to_emission(active_mats, "Base Color")
        try:
            albedo_lin = _run_bake_pass(objs, active_mats, bake_type="EMIT", samples=8, fill_rgba=(0.14, 0.15, 0.17, 1.0), label=f"{out_stem}_rgb")
        finally:
            _restore_material_outputs(active_mats, saved)

        saved = _route_bsdf_socket_to_emission(active_mats, "Roughness")
        try:
            rough_arr = _run_bake_pass(objs, active_mats, bake_type="EMIT", samples=4, fill_rgba=(0.38, 0.38, 0.38, 1.0), label=f"{out_stem}_rgh")
        finally:
            _restore_material_outputs(active_mats, saved)

        saved = _route_bsdf_socket_to_emission(active_mats, "Metallic")
        try:
            metal_arr = _run_bake_pass(objs, active_mats, bake_type="EMIT", samples=4, fill_rgba=(0.84, 0.84, 0.84, 1.0), label=f"{out_stem}_met")
        finally:
            _restore_material_outputs(active_mats, saved)

        rgb_srgb = _linear_to_srgb(albedo_lin[:, :, :3] * ao_gain)
        smoothness = _compute_deferred_smoothness(rough_arr, metal_arr)

        rgba = np.empty((TEX_SIZE, TEX_SIZE, 4), dtype=np.float32)
        rgba[:, :, :3] = rgb_srgb
        rgba[:, :, 3] = smoothness
        out_path = RHF_PARTS_DIR / f"{out_stem}.png"
        _save_png_array(rgba, out_path, has_alpha=True)

        a_u8 = smoothness * 255.0
        print(
            f"[Bake] {out_path.name:<32s} RGB=({rgb_srgb[:,:,0].mean()*255:.0f},{rgb_srgb[:,:,1].mean()*255:.0f},{rgb_srgb[:,:,2].mean()*255:.0f}) "
            f"Smoothness min/mean/max={a_u8.min():.0f}/{a_u8.mean():.0f}/{a_u8.max():.0f}"
        )
        return rgba

    hw_flight = _bake_hw_diff("StarshipTPS", cfg.hw_flight_stem)
    hw_dark = _bake_hw_diff("DarkThermal", cfg.hw_dark_stem)

    alpha_vis = np.concatenate(
        [hw_flight[:, :, 3:4]] * 3 + [np.ones((TEX_SIZE, TEX_SIZE, 1), dtype=np.float32)],
        axis=2,
    )
    _save_2x2_preview(hw_flight, hw_dark, alpha_vis, nrm_out, cfg.hw_preview_path)


# ---------------------------------------------------------------------------
# Export-Ready Petal Shell & Latch Builders (Single UVMap -> Dual Atlases)
# ---------------------------------------------------------------------------


def _build_export_petal_shell_mesh(
    cfg: RHFTierConfig,
    petal_idx: int,
    height_key: str,
    shell_mat: Any,
) -> Any:
    """Build export-ready pivot-local PetalShell_P{k}_{Height} mesh mapped cleanly onto RHF_ShellMat."""
    p = cfg.params
    R = p.radius
    N = p.petal_count
    charts = _shell_chart_boxes(N)
    u0_o, v0_o, u1_o, v1_o = charts[f"outer_{petal_idx}"]
    u0_l, v0_l, u1_l, v1_l = charts["liner"]
    u0_g, v0_g, u1_g, v1_g = charts["orthogrid"]
    u0_t, v0_t, u1_t, v1_t = charts["seam_ti"]
    u0_r, v0_r, u1_r, v1_r = charts["rope"]

    psi = petal_azimuth_rad(petal_idx, p)
    half_ang = p.petal_half_angle_rad
    piv = Vector(petal_hinge_pivot_world(petal_idx, p))

    def to_piv(x: float, y: float, z: float) -> Vector:
        return Vector((x - piv.x, y - piv.y, z - piv.z))

    barrel_master = p.barrel_height(MASTER_HEIGHT_KEY)
    prof, s_from_og0, s_og_total = _monotone_oml_profile(p, height_key, include_strap_breaks=True)
    s_min = -barrel_master
    s_span = max(barrel_master + s_og_total, 1e-4)
    z0 = p.z_leaf_base
    z_strap_top = z0 + 0.072 * R
    alpha_strap_rec = math.asin(min(0.45, p.hinge_bank_half_y_r + 0.015))

    w_lip = p.seam_lip_overlap_r * R
    c_seam = p.seam_clearance_r * R
    t_skin = p.skin_thickness
    t_wall = p.wall_thickness

    n_phi = 44 if N == 2 else (32 if N == 3 else 24)

    # Seam edge types (tongue vs groove):
    # For N=2: P0 (+X) has tongue on both edges; P1 (-X) has groove + rope on both edges.
    # For N>=3: edge 0 (-half_ang) is groove + rope, edge 1 (+half_ang) is tongue (cyclic interlocking).
    def _edge_is_tongue(edge_idx: int) -> bool:
        if N == 2:
            return petal_idx == 0
        return edge_idx == 1

    # Helper to compute stepped labyrinth seam offset perpendicular to radial edge plane at angle phi_edge
    def _seam_points_at(
        phi_edge: float,
        edge_idx: int,
        r_out: float,
        r_in: float,
        r_mid: float,
        z: float,
    ) -> tuple[Vector, Vector, Vector, Vector]:
        # Unit normal pointing INTO petal interior at phi_edge
        # At edge 0 (phi = psi - half_ang), +phi points inward -> n_in = (-sin, cos)
        # At edge 1 (phi = psi + half_ang), -phi points inward -> n_in = (+sin, -cos)
        c_e, s_e = math.cos(phi_edge), math.sin(phi_edge)
        sign_in = +1.0 if edge_idx == 0 else -1.0
        nx, ny = -sign_in * s_e, sign_in * c_e

        lip_scale = min(1.0, max(0.0, (r_out - 0.08 * R) / (0.16 * R)))
        lip = w_lip * lip_scale
        clr = c_seam * lip_scale

        if _edge_is_tongue(edge_idx):
            # Outer tongue overhangs outward (-n_in) by lip; inner face retracts inward (+n_in) by clr
            d_o = -lip
            d_i = +clr
        else:
            # Outer lip retracts inward (+n_in) by lip + clr to receive tongue; inner steps to +clr
            d_o = +(lip + clr)
            d_i = +clr

        p_o = to_piv(r_out * c_e + d_o * nx, r_out * s_e + d_o * ny, z)
        p_mo = to_piv(r_mid * c_e + d_o * nx, r_mid * s_e + d_o * ny, z)
        p_mi = to_piv(r_mid * c_e + d_i * nx, r_mid * s_e + d_i * ny, z)
        p_i = to_piv(r_in * c_e + d_i * nx, r_in * s_e + d_i * ny, z)
        return p_o, p_mo, p_mi, p_i

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    outer_rings: list[list[Any]] = []
    inner_rings: list[list[Any]] = []
    seam_mo: list[tuple[Any, Any]] = []
    seam_mi: list[tuple[Any, Any]] = []

    for r_out, z in prof:
        r_in = max(0.002 * R, r_out - t_skin)
        r_mid = 0.5 * (r_out + r_in)
        o_ring: list[Any] = []
        i_ring: list[Any] = []
        mo_pair: list[Any] = []
        mi_pair: list[Any] = []

        for j in range(n_phi + 1):
            u_frac = j / n_phi
            phi_rel = -half_ang + (2.0 * half_ang) * u_frac
            phi = psi + phi_rel

            if j == 0 or j == n_phi:
                edge_idx = 0 if j == 0 else 1
                p_o, p_mo, p_mi, p_i = _seam_points_at(phi, edge_idx, r_out, r_in, r_mid, z)
                o_ring.append(bm.verts.new(p_o))
                i_ring.append(bm.verts.new(p_i))
                mo_pair.append(bm.verts.new(p_mo))
                mi_pair.append(bm.verts.new(p_mi))
            else:
                r_eff = r_out
                if z <= z_strap_top + 1e-4 and abs(phi_rel) <= alpha_strap_rec:
                    r_eff = r_out - 0.012 * R
                c, s = math.cos(phi), math.sin(phi)
                o_ring.append(bm.verts.new(to_piv(r_eff * c, r_eff * s, z)))
                i_ring.append(bm.verts.new(to_piv(r_in * c, r_in * s, z)))

        outer_rings.append(o_ring)
        inner_rings.append(i_ring)
        seam_mo.append((mo_pair[0], mo_pair[1]))
        seam_mi.append((mi_pair[0], mi_pair[1]))

    def _ti_uv(u_f: float, v_f: float) -> tuple[float, float]:
        pad = 0.006
        return (
            u0_t + pad + max(0.0, min(1.0, u_f)) * (u1_t - u0_t - 2.0 * pad),
            v0_t + pad + max(0.0, min(1.0, v_f)) * (v1_t - v0_t - 2.0 * pad),
        )

    def _assign_quad_uv(face: Any, uvs: Sequence[tuple[float, float]]) -> None:
        for lp, uv in zip(face.loops, uvs):
            lp[uv_layer].uv = uv

    # 1. Outer OML skin, interior dark liner, and stepped labyrinth seam faces
    n_prof = len(prof)
    pocket_faces: set[Any] = set()
    outer_skin_faces: set[Any] = set()
    for i in range(n_prof - 1):
        ro0, ro1 = outer_rings[i], outer_rings[i + 1]
        ri0, ri1 = inner_rings[i], inner_rings[i + 1]
        z_mid_i = 0.5 * (prof[i][1] + prof[i + 1][1])
        sn0 = max(0.0, min(1.0, (s_from_og0[i] - s_min) / s_span))
        sn1 = max(0.0, min(1.0, (s_from_og0[i + 1] - s_min) / s_span))
        vn_l0 = i / max(1, n_prof - 1)
        vn_l1 = (i + 1) / max(1, n_prof - 1)

        for j in range(n_phi):
            u_f0 = j / n_phi
            u_f1 = (j + 1) / n_phi
            phi_rel_mid = -half_ang + (2.0 * half_ang) * (0.5 * (u_f0 + u_f1))
            in_strap_pocket = (z_mid_i <= z_strap_top + 0.012 * R) and (abs(phi_rel_mid) <= alpha_strap_rec)

            try:
                f_out = bm.faces.new((ro0[j], ro0[j + 1], ro1[j + 1], ro1[j]))
                f_out.smooth = True
                f_out.material_index = 0
                if in_strap_pocket:
                    pocket_faces.add(f_out)
                    _assign_quad_uv(f_out, (_ti_uv(0.2, 0.2), _ti_uv(0.8, 0.2), _ti_uv(0.8, 0.8), _ti_uv(0.2, 0.8)))
                else:
                    outer_skin_faces.add(f_out)
                    ua0 = u0_o + u_f0 * (u1_o - u0_o)
                    ua1 = u0_o + u_f1 * (u1_o - u0_o)
                    va0 = v0_o + sn0 * (v1_o - v0_o)
                    va1 = v0_o + sn1 * (v1_o - v0_o)
                    _assign_quad_uv(f_out, ((ua0, va0), (ua1, va0), (ua1, va1), (ua0, va1)))
            except ValueError:
                pass

            try:
                f_in = bm.faces.new((ri0[j + 1], ri0[j], ri1[j], ri1[j + 1]))
                f_in.smooth = True
                f_in.material_index = 0
                ul0 = u0_l + 0.006 + u_f0 * (u1_l - u0_l - 0.012)
                ul1 = u0_l + 0.006 + u_f1 * (u1_l - u0_l - 0.012)
                vl0 = v0_l + 0.006 + vn_l0 * (v1_l - v0_l - 0.012)
                vl1 = v0_l + 0.006 + vn_l1 * (v1_l - v0_l - 0.012)
                _assign_quad_uv(f_in, ((ul1, vl0), (ul0, vl0), (ul0, vl1), (ul1, vl1)))
            except ValueError:
                pass

        # Stepped labyrinth seam walls along both edges
        for edge_idx, edge_j, flip in ((0, 0, False), (1, n_phi, True)):
            mo0, mo1 = seam_mo[i][edge_idx], seam_mo[i + 1][edge_idx]
            mi0, mi1 = seam_mi[i][edge_idx], seam_mi[i + 1][edge_idx]
            for q in (
                (ro0[edge_j], ro1[edge_j], mo1, mo0),
                (mo0, mo1, mi1, mi0),
                (mi0, mi1, ri1[edge_j], ri0[edge_j]),
            ):
                vq = tuple(reversed(q)) if flip else q
                try:
                    fq = bm.faces.new(vq)
                    fq.smooth = True
                    fq.material_index = 0
                    _assign_quad_uv(fq, (_ti_uv(0.15, vn_l0), _ti_uv(0.15, vn_l1), _ti_uv(0.85, vn_l1), _ti_uv(0.85, vn_l0)))
                except ValueError:
                    pass

    # Cap bottom rim & apex rim
    for j in range(n_phi):
        try:
            fb = bm.faces.new((outer_rings[0][j + 1], outer_rings[0][j], inner_rings[0][j], inner_rings[0][j + 1]))
            fb.smooth = True
            _assign_quad_uv(fb, (_ti_uv(0.2, 0.2), _ti_uv(0.8, 0.2), _ti_uv(0.8, 0.8), _ti_uv(0.2, 0.8)))
        except ValueError:
            pass
        try:
            ft = bm.faces.new((outer_rings[-1][j], outer_rings[-1][j + 1], inner_rings[-1][j + 1], inner_rings[-1][j]))
            ft.smooth = True
            # Apex cap maps cleanly into RCC nose top region of outer chart
            _assign_quad_uv(ft, ((0.5 * (u0_o + u1_o), v1_o - 0.015),) * 4)
        except ValueError:
            pass

    # 2. Continuous Braided Graphite/Inconel Rope Seal on every groove edge (ping-pong UV along Chart_Rope!)
    r_rope = p.rope_seal_radius_r * R * 1.22
    rope_pitch_m = 0.65
    for edge_idx in (0, 1):
        if _edge_is_tongue(edge_idx):
            continue
        phi_edge = psi + (-half_ang if edge_idx == 0 else +half_ang)
        c_e, s_e = math.cos(phi_edge), math.sin(phi_edge)
        sign_in = +1.0 if edge_idx == 0 else -1.0
        nx, ny = -sign_in * s_e, sign_in * c_e
        d_seal = c_seam + 0.44 * w_lip

        pts: list[Vector] = []
        s_pts: list[float] = []
        for idx_p, (r_out, z) in enumerate(prof):
            if r_out < 0.14 * R:
                continue
            r_seal = r_out - 0.48 * t_skin
            pt = to_piv(r_seal * c_e + d_seal * nx, r_seal * s_e + d_seal * ny, z)
            if pts:
                s_pts.append(s_pts[-1] + (pt - pts[-1]).length)
            else:
                s_pts.append(0.0)
            pts.append(pt)

        if len(pts) >= 2:
            n_sides = 10
            r_rings = []
            u_prev = None
            for i_pt, pt in enumerate(pts):
                if i_pt == 0:
                    tang = (pts[1] - pts[0]).normalized()
                elif i_pt == len(pts) - 1:
                    tang = (pts[-1] - pts[-2]).normalized()
                else:
                    tang = (pts[i_pt + 1] - pts[i_pt - 1]).normalized()
                if u_prev is None:
                    ref = Vector((1.0, 0.0, 0.0)) if abs(tang.x) < 0.9 else Vector((0.0, 1.0, 0.0))
                    u_dir = tang.cross(ref).normalized()
                else:
                    u_proj = u_prev - tang * u_prev.dot(tang)
                    u_dir = u_proj.normalized() if u_proj.length > 1e-6 else tang.cross(Vector((0.0, 1.0, 0.0))).normalized()
                v_dir = tang.cross(u_dir).normalized()
                u_prev = u_dir
                ring = [
                    bm.verts.new(pt + r_rope * (math.cos(2.0 * math.pi * s / n_sides) * u_dir + math.sin(2.0 * math.pi * s / n_sides) * v_dir))
                    for s in range(n_sides)
                ]
                r_rings.append(ring)

            pad_r = 0.004
            ur_span = (u1_r - u0_r) - 2.0 * pad_r
            vr_span = (v1_r - v0_r) - 2.0 * pad_r

            def _rope_v(s_m: float) -> float:
                cyc = (s_m / rope_pitch_m) % 2.0
                tri = cyc if cyc <= 1.0 else (2.0 - cyc)
                return v0_r + pad_r + tri * vr_span

            rope_faces = []
            for i_pt in range(len(r_rings) - 1):
                va = _rope_v(s_pts[i_pt])
                vb = _rope_v(s_pts[i_pt + 1])
                r0_t, r1_t = r_rings[i_pt], r_rings[i_pt + 1]
                for s in range(n_sides):
                    sn = (s + 1) % n_sides
                    ua = u0_r + pad_r + (s / n_sides) * ur_span
                    ub = u0_r + pad_r + ((s + 1) / n_sides) * ur_span
                    try:
                        fr = bm.faces.new((r0_t[s], r0_t[sn], r1_t[sn], r1_t[s]))
                        fr.smooth = True
                        fr.material_index = 0
                        _assign_quad_uv(fr, ((ua, va), (ub, va), (ub, vb), (ua, vb)))
                        rope_faces.append(fr)
                    except ValueError:
                        pass
            bmesh.ops.recalc_face_normals(bm, faces=rope_faces)

    # 3. Interior Machined Orthogrid / Isogrid Stiffening Ribs mapped onto Chart_Orthogrid
    h_og = p.ogive_height(height_key)
    z_og0 = p.ogive_start_z(height_key)
    z_rib_min = p.z_leaf_base + 0.058 * R
    z_rib_max = z_og0 + 0.84 * h_og
    rib_depth = t_wall - t_skin
    rib_w = 0.013 * R
    n_rings = max(4, int(round((z_rib_max - z_rib_min) / (p.rib_ring_pitch_r * R))))
    ring_zs = [z_rib_min + (z_rib_max - z_rib_min) * (k / n_rings) for k in range(n_rings + 1)]
    n_bays = max(4, int(round(p.rib_circ_bays_per_half * (2.0 / N))))
    phi_margin = 0.055
    bay_phis = [
        (psi - half_ang + phi_margin) + ((2.0 * half_ang - 2.0 * phi_margin) * (j / n_bays))
        for j in range(n_bays + 1)
    ]

    pad_g = 0.006

    def _add_ortho_rib(
        pt0_pz: tuple[float, float],
        pt1_pz: tuple[float, float],
        width: float,
        depth: float,
        *,
        subdivs: int = 2,
        use_ti_chart: bool = False,
    ) -> None:
        p_s, z_s = pt0_pz
        p_e, z_e = pt1_pz
        secs: list[list[Any]] = []
        for k in range(subdivs + 1):
            u = k / subdivs
            phi = p_s + (p_e - p_s) * u
            z = z_s + (z_e - z_s) * u
            r_out, _ = oml_radius_and_slope(z, p, height_key)
            r_base = max(0.02 * R, r_out - t_skin + 0.002 * R)
            r_tip = max(0.008 * R, r_out - t_skin - depth)
            c, s = math.cos(phi), math.sin(phi)
            p_b = to_piv(r_base * c, r_base * s, z)
            p_t = to_piv(r_tip * c, r_tip * s, z)
            inward = (p_t - p_b).normalized()

            u_n = min(1.0, u + 0.02) if u < 0.98 else max(0.0, u - 0.02)
            phi_n = p_s + (p_e - p_s) * u_n
            z_n = z_s + (z_e - z_s) * u_n
            r_n, _ = oml_radius_and_slope(z_n, p, height_key)
            p_n = to_piv((r_n - t_skin) * math.cos(phi_n), (r_n - t_skin) * math.sin(phi_n), z_n)
            tang = (p_n - p_b) if u < 0.98 else (p_b - p_n)
            if tang.length < 1e-6:
                continue
            tang.normalize()
            side_v = tang.cross(inward)
            if side_v.length < 1e-6:
                continue
            side_v.normalize()
            hw = 0.5 * width * side_v
            secs.append([bm.verts.new(p_b - hw), bm.verts.new(p_b + hw), bm.verts.new(p_t + hw), bm.verts.new(p_t - hw)])
        if len(secs) < 2:
            return
        cu0, cv0, cu1, cv1 = (u0_t, v0_t, u1_t, v1_t) if use_ti_chart else (u0_g, v0_g, u1_g, v1_g)
        rfaces = []
        for idx_s in range(len(secs) - 1):
            s0, s1 = secs[idx_s], secs[idx_s + 1]
            va = cv0 + pad_g + (idx_s / (len(secs) - 1)) * (cv1 - cv0 - 2.0 * pad_g)
            vb = cv0 + pad_g + ((idx_s + 1) / (len(secs) - 1)) * (cv1 - cv0 - 2.0 * pad_g)
            for m in range(4):
                mn = (m + 1) % 4
                ua = cu0 + pad_g + (m / 4.0) * (cu1 - cu0 - 2.0 * pad_g)
                ub = cu0 + pad_g + ((m + 1) / 4.0) * (cu1 - cu0 - 2.0 * pad_g)
                try:
                    fr = bm.faces.new((s0[m], s0[mn], s1[mn], s1[m]))
                    fr.smooth = True
                    fr.material_index = 0
                    _assign_quad_uv(fr, ((ua, va), (ub, va), (ub, vb), (ua, vb)))
                    rfaces.append(fr)
                except ValueError:
                    pass
        for cap_vs in (list(reversed(secs[0])), secs[-1]):
            try:
                fc = bm.faces.new(cap_vs)
                fc.smooth = True
                _assign_quad_uv(fc, ((cu0 + 0.02, cv0 + 0.02), (cu1 - 0.02, cv0 + 0.02), (cu1 - 0.02, cv1 - 0.02), (cu0 + 0.02, cv1 - 0.02)))
                rfaces.append(fc)
            except ValueError:
                pass
        bmesh.ops.recalc_face_normals(bm, faces=rfaces)

    for idx_r, zr in enumerate(ring_zs):
        is_primary = (idx_r == 0) or (idx_r == len(ring_zs) - 1) or (abs(zr - z_og0) < 0.20 * R)
        rw = rib_w * (1.65 if is_primary else 1.0)
        rd = rib_depth * (1.22 if is_primary else 0.92)
        for j in range(n_bays):
            _add_ortho_rib((bay_phis[j], zr), (bay_phis[j + 1], zr), rw, rd, subdivs=2)

    for idx_r in range(len(ring_zs) - 1):
        z_a, z_b = ring_zs[idx_r], ring_zs[idx_r + 1]
        r_a, _ = oml_radius_and_slope(z_a, p, height_key)
        on_barrel = (z_b <= z_og0 + 1e-4)
        sub_v = 1 if on_barrel else 2
        step_j = 1 if r_a > 0.52 * R else 2
        for j in range(0, n_bays + 1, step_j):
            _add_ortho_rib((bay_phis[j], z_a), (bay_phis[j], z_b), rib_w, rib_depth * 0.90, subdivs=sub_v)
        if r_a > 0.52 * R:
            for j in range(n_bays):
                _add_ortho_rib((bay_phis[j], z_a), (bay_phis[j + 1], z_b), rib_w * 0.72, rib_depth * 0.65, subdivs=sub_v)
                _add_ortho_rib((bay_phis[j + 1], z_a), (bay_phis[j], z_b), rib_w * 0.72, rib_depth * 0.65, subdivs=sub_v)

    r_apex, _ = oml_radius_and_slope(z_rib_max, p, height_key)
    if r_apex > 0.12 * R:
        apex_r_in = max(0.04 * R, r_apex - t_skin - 0.10 * R)
        apex_r_out = r_apex - t_skin + 0.003 * R
        _add_ortho_rib((psi - half_ang + 0.03, z_rib_max), (psi + half_ang - 0.03, z_rib_max), rib_w * 2.2, apex_r_out - apex_r_in, subdivs=8, use_ti_chart=True)

    # Sharp edge split (>34 deg) + crisp boundary around strap pocket so outer OML normals stay dead smooth!
    bm.normal_update()
    sharp = [
        e for e in bm.edges
        if not e.is_boundary and (
            e.calc_face_angle(0.0) > math.radians(34.0)
            or (
                len(e.link_faces) == 2
                and ((e.link_faces[0] in pocket_faces) != (e.link_faces[1] in pocket_faces))
                and ((e.link_faces[0] in outer_skin_faces) or (e.link_faces[1] in outer_skin_faces))
            )
        )
    ]
    if sharp:
        bmesh.ops.split_edges(bm, edges=sharp)
    _triangulate_ngons(bm)

    mesh = bpy.data.meshes.new(f"PetalShell_P{petal_idx}_{height_key}_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(shell_mat)
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
        mesh.polygons.foreach_set("material_index", [0] * len(mesh.polygons))
    mesh.uv_layers[0].active = True
    mesh.uv_layers[0].active_render = True
    mesh.calc_loop_triangles()
    mesh.update()
    return mesh


def _build_export_seam_latches_mesh(
    cfg: RHFTierConfig,
    petal_idx: int,
    height_key: str,
    latch_proto_mesh: Any,
    striker_proto_mesh: Any,
    hw_mat: Any,
) -> Any:
    """Clone unwrapped SeamLatch / SeamStriker prototypes into one pivot-local mesh per petal/height."""
    p = cfg.params
    R = p.radius
    N = p.petal_count
    psi = petal_azimuth_rad(petal_idx, p)
    half_ang = p.petal_half_angle_rad
    piv = Vector(petal_hinge_pivot_world(petal_idx, p))
    z_latches = latch_station_heights(p, height_key)

    bm_out = bmesh.new()
    uv_out = bm_out.loops.layers.uv.new("UVMap")

    def _edge_is_tongue(edge_idx: int) -> bool:
        return (petal_idx == 0) if N == 2 else (edge_idx == 1)

    for z_l in z_latches:
        r_out, dr_dz = oml_radius_and_slope(z_l, p, height_key)
        if r_out < 0.25 * R:
            continue
        r_latch = r_out - 0.66 * p.wall_thickness
        tilt = math.atan2(dr_dz, 1.0)
        for edge_idx in (0, 1):
            is_tongue = _edge_is_tongue(edge_idx)
            src_mesh = striker_proto_mesh if is_tongue else latch_proto_mesh
            phi_e = psi + (-half_ang if edge_idx == 0 else +half_ang)
            c_e, s_e = math.cos(phi_e), math.sin(phi_e)
            # Basis at seam edge:
            #   +Y_loc = radial outward (c_e, s_e, 0)
            #   +X_loc = into tongue leaf (for striker) / out of groove leaf (for latch)
            # Notice: on N=2, P0 (+X) at edge 0 (-90 deg, y=-R): c_e=0, s_e=-1.
            # Radial outward is (0, -1, 0), tongue leaf (+X) is (+1, 0, 0).
            sign_in = +1.0 if edge_idx == 0 else -1.0
            n_in = Vector((-sign_in * s_e, sign_in * c_e, 0.0))
            u_rad = Vector((c_e, s_e, 0.0))
            # For striker (+X inside tongue leaf), X_loc = +n_in; for latch (-X inside groove leaf), X_loc = -n_in!
            x_axis = n_in if is_tongue else -n_in
            y_axis = u_rad
            # Make sure right-handed: z_axis = x_axis x y_axis (flip y_axis if needed so z points +Z)
            z_axis = x_axis.cross(y_axis)
            if z_axis.z < 0.0:
                y_axis = -y_axis
                z_axis = -z_axis
            base_rot = Matrix((x_axis, y_axis, z_axis)).transposed().to_4x4()
            # Tilt to follow ogive meridional slope along radial axis
            tilt_sign = +1.0 if y_axis.dot(u_rad) > 0.0 else -1.0
            rot_m = base_rot @ Matrix.Rotation(-tilt_sign * tilt, 4, "X")
            loc = Vector((r_latch * c_e, r_latch * s_e, z_l)) - piv
            xf = Matrix.Translation(loc) @ rot_m

            bm_src = bmesh.new()
            bm_src.from_mesh(src_mesh)
            bm_src.verts.ensure_lookup_table()
            uv_src = bm_src.loops.layers.uv.active
            vmap = [bm_out.verts.new(xf @ v.co) for v in bm_src.verts]
            for f in bm_src.faces:
                try:
                    nf = bm_out.faces.new([vmap[v.index] for v in f.verts])
                    nf.smooth = True
                    nf.material_index = 0
                    if uv_src is not None:
                        for sl, dl in zip(f.loops, nf.loops):
                            dl[uv_out].uv = sl[uv_src].uv.copy()
                except ValueError:
                    pass
            bm_src.free()

    _triangulate_ngons(bm_out)
    mesh = bpy.data.meshes.new(f"SeamLatches_P{petal_idx}_{height_key}_Mesh")
    bm_out.to_mesh(mesh)
    bm_out.free()
    mesh.materials.append(hw_mat)
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
        mesh.polygons.foreach_set("material_index", [0] * len(mesh.polygons))
    mesh.calc_loop_triangles()
    mesh.update()
    return mesh


# ---------------------------------------------------------------------------
# KSP Materials, Rigid Colliders, Animation & Export Hierarchy
# ---------------------------------------------------------------------------


def _create_ksp_bumped_spec_mat(
    mat_name: str,
    diff_stem: str,
    nrm_stem: str,
    *,
    spec_rgb: float = 0.72,
    shininess: float = 0.58,
) -> Any:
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
    t_main.type = False  # TT_TEXTURE
    t_main.scale = (1.0, 1.0)
    t_main.offset = (0.0, 0.0)

    t_bump = mp.texture.properties.add()
    t_bump.name = "_BumpMap"
    t_bump.tex = nrm_stem
    t_bump.type = True  # TT_NORMAL_MAP
    t_bump.scale = (1.0, 1.0)
    t_bump.offset = (0.0, 0.0)
    return mat


def _strip_extra_uvs_and_assign_mat(mesh: Any, mat: Any) -> None:
    """Guarantee strictly 1 UV layer named `UVMap` and 1 KSP material before `.mu` export."""
    for uv in list(mesh.uv_layers):
        if uv.name != "UVMap":
            mesh.uv_layers.remove(uv)
    if not mesh.uv_layers:
        raise RuntimeError(f"Mesh {mesh.name} missing UVMap layer!")
    mesh.uv_layers[0].active = True
    mesh.uv_layers[0].active_render = True
    mesh.materials.clear()
    mesh.materials.append(mat)
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
        mesh.polygons.foreach_set("material_index", [0] * len(mesh.polygons))
    mesh.calc_loop_triangles()
    mesh.update()


def _clone_rotated_z(
    name: str,
    src_mesh: Any,
    angles_rad: Sequence[float],
    ksp_mat: Any,
    *,
    weld_sector_seams: bool = False,
) -> Any:
    bm_out = bmesh.new()
    uv_out = bm_out.loops.layers.uv.new("UVMap")
    for ang in angles_rad:
        rot = Matrix.Rotation(ang, 4, "Z")
        bm_src = bmesh.new()
        bm_src.from_mesh(src_mesh)
        bm_src.verts.ensure_lookup_table()
        uv_src = bm_src.loops.layers.uv.active
        vmap = [bm_out.verts.new(rot @ v.co) for v in bm_src.verts]
        for f in bm_src.faces:
            try:
                nf = bm_out.faces.new([vmap[v.index] for v in f.verts])
                nf.smooth = True
                nf.material_index = 0
                if uv_src is not None:
                    for sl, dl in zip(f.loops, nf.loops):
                        dl[uv_out].uv = sl[uv_src].uv.copy()
            except ValueError:
                pass
        bm_src.free()

    if weld_sector_seams:
        bm_out.edges.ensure_lookup_table()
        seam_verts = list({v for e in bm_out.edges if e.is_boundary for v in e.verts})
        if seam_verts:
            bmesh.ops.remove_doubles(bm_out, verts=seam_verts, dist=5e-4)
            bm_out.normal_update()
            sharp = [e for e in bm_out.edges if not e.is_boundary and e.calc_face_angle(0.0) > math.radians(34.0)]
            if sharp:
                bmesh.ops.split_edges(bm_out, edges=sharp)

    _triangulate_ngons(bm_out)
    mesh = bpy.data.meshes.new(name)
    bm_out.to_mesh(mesh)
    bm_out.free()
    _strip_extra_uvs_and_assign_mat(mesh, ksp_mat)
    return mesh


def _make_empty(
    name: str,
    coll: Any,
    parent: Any = None,
    *,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_quat: Any = None,
) -> Any:
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = "PLAIN_AXES"
    obj.empty_display_size = 0.08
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
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_quat: Any = None,
) -> Any:
    col = _make_empty(name, coll, parent, location=location, rotation_quat=rotation_quat)
    bpy.context.view_layer.objects.active = col
    mp = col.muproperties
    mp.collider = "MU_COL_BOX"
    mp.isTrigger = False
    mp.separate = True
    mp.size = size
    mp.center = center
    return col


def _add_petal_shell_colliders(
    p: RHFParams,
    petal_idx: int,
    height_key: str,
    parent_obj: Any,
    coll: Any,
) -> int:
    """Attach thin tangent wall-slab MU_COL_BOX colliders under PetalShell_P{k}_{Height} (100% hollow interior)."""
    R = p.radius
    N = p.petal_count
    psi = petal_azimuth_rad(petal_idx, p)
    half_ang = p.petal_half_angle_rad
    piv = Vector(petal_hinge_pivot_world(petal_idx, p))
    t_col = max(0.04, p.wall_thickness * 1.10)

    n_ang = 4 if N == 2 else (3 if N == 3 else 2)
    d_phi = (2.0 * half_ang) / n_ang

    z0 = p.z_leaf_base
    z_og0 = p.ogive_start_z(height_key)
    z_top = p.total_height(height_key)

    # Build axial tiers: 1-3 barrel slabs (scaling cleanly up to 4.0D) + 3 sloped ogive/nose slabs
    z_spans: list[tuple[float, float, str]] = []
    if z_og0 - z0 > 0.10:
        n_b = max(1, min(3, int(math.ceil((z_og0 - z0) / (1.0 * p.diameter)))))
        for ib in range(n_b):
            za = z0 + (z_og0 - z0) * (ib / n_b)
            zb = z0 + (z_og0 - z0) * ((ib + 1) / n_b)
            z_spans.append((za, zb, f"B{ib}"))
    h_og = z_top - z_og0
    for io, (u_a, u_b) in enumerate(((0.0, 0.36), (0.36, 0.72), (0.72, 0.96))):
        z_spans.append((z_og0 + u_a * h_og, z_og0 + u_b * h_og, f"O{io}"))

    count = 0
    for za, zb, tag in z_spans:
        ra, _ = oml_radius_and_slope(za, p, height_key)
        rb, _ = oml_radius_and_slope(zb, p, height_key)
        r_mid = max(0.08 * R, 0.5 * (ra + rb) - 0.5 * p.wall_thickness)
        z_mid = 0.5 * (za + zb)
        dz = zb - za
        dr = rb - ra
        seg_len = math.hypot(dr, dz) * 0.94
        slope_tilt = math.atan2(-dr, dz)  # tilts box +Z inward along ogive slope
        tan_w = max(0.06, 2.0 * r_mid * math.sin(0.5 * d_phi) * 0.92)

        for j in range(n_ang):
            phi = psi - half_ang + (j + 0.5) * d_phi
            loc_w = Vector((r_mid * math.cos(phi), r_mid * math.sin(phi), z_mid))
            q_rot = Quaternion((0.0, 0.0, 1.0), phi) @ Quaternion((0.0, 1.0, 0.0), -slope_tilt)
            _make_box_collider(
                f"COL_P{petal_idx}_{height_key}_{tag}_{j}",
                coll,
                parent_obj,
                size=(t_col, tan_w, seg_len),
                location=tuple(loc_w - piv),
                rotation_quat=q_rot,
            )
            count += 1
    return count


def _set_quat_key(obj: Any, q_wxyz: Any, frame: int, prev_quats: dict[str, Any]) -> None:
    q = Quaternion(q_wxyz).normalized()
    prev = prev_quats.get(obj.name)
    if prev is not None and q.dot(prev) < 0.0:
        q = -q
    prev_quats[obj.name] = q.copy()
    obj.rotation_quaternion = q
    obj.keyframe_insert(data_path="rotation_quaternion", frame=frame)


def _finalize_nla_clip(obj: Any, clip_name: str = ANIM_CLIP_NAME) -> None:
    """Convert fcurves to exact linear finite-difference Hermite tangents and push to NLA clip."""
    ad = obj.animation_data
    if ad is None or ad.action is None:
        return
    action = ad.action
    for fc in action.fcurves:
        kps = fc.keyframe_points
        n = len(kps)
        for kp in kps:
            kp.interpolation = "LINEAR"
            kp.handle_left_type = "FREE"
            kp.handle_right_type = "FREE"
        for i, kp in enumerate(kps):
            x, y = float(kp.co.x), float(kp.co.y)
            slope_in = (y - float(kps[i - 1].co.y)) / max(x - float(kps[i - 1].co.x), 1e-4) if i > 0 else 0.0
            slope_out = (float(kps[i + 1].co.y) - y) / max(float(kps[i + 1].co.x) - x, 1e-4) if i + 1 < n else 0.0
            kp.handle_left = (x - 0.5, y - 0.5 * slope_in)
            kp.handle_right = (x + 0.5, y + 0.5 * slope_out)
        fc.update()

    track = ad.nla_tracks.new()
    track.name = clip_name
    strip = track.strips.new(name=clip_name, start=0, action=action)
    strip.frame_start = 0
    strip.frame_end = ANIM_FRAME_END
    ad.action = None


def _build_export_hierarchy(
    cfg: RHFTierConfig,
    hw_meshes: dict[str, Any],
    shell_mat: Any,
    hw_mat: Any,
) -> tuple[Any, dict[str, int]]:
    """Assemble locked RHF hierarchy (`RHF{code}_Root -> RHF{code}_Model`) + colliders + `RHF_Deploy`."""
    from mods.OOPS_Parts.fairings.builder import _ensure_collection

    p = cfg.params
    R = p.radius
    N = p.petal_count
    coll_exp = _ensure_collection(f"RHF{cfg.code}_Export")

    for m in hw_meshes.values():
        _strip_extra_uvs_and_assign_mat(m, hw_mat)

    root = _make_empty(cfg.root_name, coll_exp, None)
    root.muproperties.modelType = "PART"
    bpy.context.scene.musceneprops.modelType = "PART"
    model = _make_empty(cfg.model_name, coll_exp, root)

    col_count = 0

    # 1. Stationary BaseCollar (N radial welded sectors) + 8 hollow-bore perimeter ring colliders + bottom plate
    collar_angles = [petal_azimuth_rad(k, p) for k in range(N)]
    collar_mesh = _clone_rotated_z("BaseCollar_Mesh", hw_meshes["CollarSector"], collar_angles, hw_mat, weld_sector_seams=True)
    collar_obj = bpy.data.objects.new("BaseCollar", collar_mesh)
    collar_obj.rotation_mode = "QUATERNION"
    coll_exp.objects.link(collar_obj)
    collar_obj.parent = model

    r_col_mid = 0.5 * (p.r_bore + R)
    rad_t = max(0.05, (R - p.r_bore) * 0.92)
    tan_l = 2.0 * r_col_mid * math.tan(math.radians(22.5)) * 0.92
    for i in range(8):
        ang = math.radians(22.5 + 45.0 * i)
        _make_box_collider(
            f"COL_BaseCollar_{i}",
            coll_exp,
            collar_obj,
            size=(rad_t, tan_l, p.z_collar_top),
            location=(r_col_mid * math.cos(ang), r_col_mid * math.sin(ang), 0.5 * p.z_collar_top),
            rotation_quat=Quaternion((0.0, 0.0, 1.0), ang),
        )
        col_count += 1
    _make_box_collider(
        "COL_BaseCollar_Bottom",
        coll_exp,
        collar_obj,
        size=(p.r_bore * 1.40, p.r_bore * 1.40, 0.032 * R),
        location=(0.0, 0.0, 0.016 * R),
    )
    col_count += 1

    # 2. Stationary Payload Decks (Deck_Truss_Root, Deck_Flat_Root, Deck_Rail_Root + auto-size children + colliders)
    truss_root = _make_empty("Deck_Truss_Root", coll_exp, model)
    _make_box_collider(
        "COL_Deck_Truss_Floor",
        coll_exp,
        truss_root,
        size=(p.r_bore * 1.38, p.r_bore * 1.38, 0.044 * R),
        location=(0.0, 0.0, 0.054 * R),
    )
    col_count += 1
    z_truss_top = p.deck_node_z("TrussPedestal")
    for ad in p.adapter_diameters:
        ac = adapter_code(ad)
        d_obj = bpy.data.objects.new(f"Deck_Truss_{ac}", hw_meshes[f"Deck_Truss_{ac}"])
        d_obj.rotation_mode = "QUATERNION"
        coll_exp.objects.link(d_obj)
        d_obj.parent = truss_root
        _make_box_collider(
            f"COL_Deck_Truss_{ac}",
            coll_exp,
            d_obj,
            size=(ad * 0.90, ad * 0.90, 0.050 * R),
            location=(0.0, 0.0, z_truss_top - 0.025 * R),
        )
        col_count += 1

    flat_root = _make_empty("Deck_Flat_Root", coll_exp, model)
    flat_obj = bpy.data.objects.new("Deck_Flat", hw_meshes["Deck_Flat"])
    flat_obj.rotation_mode = "QUATERNION"
    coll_exp.objects.link(flat_obj)
    flat_obj.parent = flat_root
    z_flat_top = p.deck_node_z("FlatBulkhead")
    _make_box_collider(
        "COL_Deck_Flat",
        coll_exp,
        flat_root,
        size=(p.r_bore * 1.44, p.r_bore * 1.44, max(0.03, z_flat_top - 0.020 * R)),
        location=(0.0, 0.0, 0.5 * (z_flat_top + 0.020 * R)),
    )
    col_count += 1

    rail_root = _make_empty("Deck_Rail_Root", coll_exp, model)
    _make_box_collider(
        "COL_Deck_Rail_Floor",
        coll_exp,
        rail_root,
        size=(p.r_bore * 1.38, p.r_bore * 1.38, 0.056 * R),
        location=(0.0, 0.0, 0.052 * R),
    )
    col_count += 1
    z_rail_top = p.deck_node_z("DeployRail")
    for ad in p.adapter_diameters:
        ac = adapter_code(ad)
        r_obj = bpy.data.objects.new(f"Deck_Rail_{ac}", hw_meshes[f"Deck_Rail_{ac}"])
        r_obj.rotation_mode = "QUATERNION"
        coll_exp.objects.link(r_obj)
        r_obj.parent = rail_root
        _make_box_collider(
            f"COL_Deck_Rail_{ac}",
            coll_exp,
            r_obj,
            size=(ad * 0.90, ad * 0.90, 0.050 * R),
            location=(0.0, 0.0, z_rail_top - 0.025 * R),
        )
        col_count += 1

    # 3. Animated Petals (HingePivot_P{k} -> LeafHingeHardware_P{k} + PetalShell_P{k}_{Height}) & Twin Actuators
    pivots: list[Any] = []
    actuators: list[tuple[int, int, float, Any, Any]] = []
    med_shell_tris = 0

    for k in range(N):
        psi = petal_azimuth_rad(k, p)
        piv = _make_empty(f"HingePivot_P{k}", coll_exp, model, location=petal_hinge_pivot_world(k, p))
        pivots.append(piv)

        # Pivot-local leaf piano knuckles & upper actuator gussets (shared across all 5 heights)
        lhw_mesh = (
            hw_meshes["LeafHingeHW"]
            if k == 0
            else _clone_rotated_z(f"LeafHingeHW_P{k}_Mesh", hw_meshes["LeafHingeHW"], [psi], hw_mat)
        )
        lhw_obj = bpy.data.objects.new(f"LeafHingeHardware_P{k}", lhw_mesh)
        lhw_obj.rotation_mode = "QUATERNION"
        coll_exp.objects.link(lhw_obj)
        lhw_obj.parent = piv

        # All 5 discrete height shells under HingePivot_P{k} (each holding SeamLatches + COL_* colliders)
        for h_key in HEIGHT_ORDER:
            sh_mesh = _build_export_petal_shell_mesh(cfg, k, h_key, shell_mat)
            sh_obj = bpy.data.objects.new(f"PetalShell_P{k}_{h_key}", sh_mesh)
            sh_obj.rotation_mode = "QUATERNION"
            coll_exp.objects.link(sh_obj)
            sh_obj.parent = piv

            lt_mesh = _build_export_seam_latches_mesh(
                cfg, k, h_key, hw_meshes["SeamLatch"], hw_meshes["SeamStriker"], hw_mat
            )
            lt_obj = bpy.data.objects.new(f"SeamLatches_P{k}_{h_key}", lt_mesh)
            lt_obj.rotation_mode = "QUATERNION"
            coll_exp.objects.link(lt_obj)
            lt_obj.parent = sh_obj

            col_count += _add_petal_shell_colliders(p, k, h_key, sh_obj, coll_exp)
            if h_key == "Medium":
                med_shell_tris += len(sh_mesh.loop_triangles) + len(lt_mesh.loop_triangles)

        # Twin recessed 2-body telescoping actuators (ActuatorBarrel_P{k}_A{j} + ActuatorRod_P{k}_A{j})
        for j, y_f in enumerate(p.actuator_y_fracs):
            y_pos = y_f * R
            barrel_mesh = hw_meshes[f"ActBarrel_A{j % 2}"]
            b_obj = bpy.data.objects.new(f"ActuatorBarrel_P{k}_A{j}", barrel_mesh)
            b_obj.rotation_mode = "QUATERNION"
            coll_exp.objects.link(b_obj)
            b_obj.parent = model

            r_obj = bpy.data.objects.new(f"ActuatorRod_P{k}_A{j}", hw_meshes["ActRod"])
            r_obj.rotation_mode = "QUATERNION"
            coll_exp.objects.link(r_obj)
            r_obj.parent = model

            actuators.append((k, j, y_pos, b_obj, r_obj))

    # 4. Keyframe exact closed-form 0..90 deg kinematics (step = 3 deg -> 0.0000 mm pin drift!)
    frames = list(range(0, ANIM_FRAME_END + 1, ANIM_FRAME_STEP))
    prev_quats: dict[str, Any] = {}

    for frame in frames:
        theta_deg = float(frame)
        theta_rad = math.radians(theta_deg)
        for k, piv in enumerate(pivots):
            psi = petal_azimuth_rad(k, p)
            u_t = Vector((-math.sin(psi), math.cos(psi), 0.0))
            _set_quat_key(piv, Quaternion(u_t, theta_rad), frame, prev_quats)

        for k, _j, y_pos, b_obj, r_obj in actuators:
            psi = petal_azimuth_rad(k, p)
            q_psi = Quaternion((0.0, 0.0, 1.0), psi)
            rot_m = Matrix.Rotation(psi, 4, "Z")
            # Solve in canonical petal-0 (+X) frame, then rotate cleanly by psi around Z!
            st = solve_actuator(theta_deg, +1, y_pos, p)

            b_loc = rot_m @ Vector(st.p_base)
            b_quat = q_psi @ Quaternion(st.barrel_quat)
            b_obj.location = b_loc
            b_obj.keyframe_insert(data_path="location", frame=frame)
            _set_quat_key(b_obj, b_quat, frame, prev_quats)

            r_loc = rot_m @ Vector(st.p_leaf)
            r_quat = q_psi @ Quaternion(st.rod_quat)
            r_obj.location = r_loc
            r_obj.keyframe_insert(data_path="location", frame=frame)
            _set_quat_key(r_obj, r_quat, frame, prev_quats)

    for piv in pivots:
        _finalize_nla_clip(piv, ANIM_CLIP_NAME)
    for _, _, _, b_obj, r_obj in actuators:
        _finalize_nla_clip(b_obj, ANIM_CLIP_NAME)
        _finalize_nla_clip(r_obj, ANIM_CLIP_NAME)

    # Hard UV invariant check: strictly 1 UVMap layer on every exported mesh
    export_meshes = [o for o in coll_exp.objects if o.type == "MESH"]
    for obj in export_meshes:
        if len(obj.data.uv_layers) != 1 or obj.data.uv_layers[0].name != "UVMap":
            raise RuntimeError(f"Export mesh {obj.name} has invalid UV layers: {[u.name for u in obj.data.uv_layers]}")

    stats = {
        "collar_tris": len(collar_mesh.loop_triangles),
        "med_shells_tris": med_shell_tris,
        "export_mesh_objects": len(export_meshes),
        "collider_count": col_count,
    }
    return root, stats


def _verify_exported_mu(cfg: RHFTierConfig) -> None:
    """Parse exported `.mu` via `tools/mu_parser.py` and verify clip, bare textures, winding, and finite verts."""
    from tools.mu_parser import MAT4_IDENTITY, mat4_from_trs, mat4_mul, parse_mu_file

    mu = parse_mu_file(cfg.mu_path)
    expected_tex = {
        cfg.diff_starship_stem,
        cfg.nrm_half_tps_stem,
        cfg.hw_flight_stem,
        cfg.hw_nrm_stem,
    }
    actual_tex = set(mu.textures)
    if actual_tex != expected_tex:
        raise RuntimeError(f"Texture stem mismatch in {cfg.mu_path.name}: got {sorted(actual_tex)}, expected {sorted(expected_tex)}")
    for t in mu.textures:
        if "/" in t or "\\" in t or "." in t:
            raise RuntimeError(f"Non-bare texture stem in .mu: {t!r}")

    clips: list[str] = []
    node_names: set[str] = set()
    outer_ok = 0
    outer_bad = 0

    def _walk(node: Any, parent_m: Any, is_root: bool) -> None:
        nonlocal outer_ok, outer_bad
        node_names.add(node.name)
        for anim in node.animations:
            for c in anim.clips:
                clips.append(f"{c.name}({len(c.curves)} curves)")
        eff_pos = (0.0, 0.0, 0.0) if is_root else node.local_pos
        wm = mat4_mul(parent_m, mat4_from_trs(eff_pos, node.local_rot, node.local_scale))
        if node.mesh and node.has_renderer:
            v = node.mesh.verts
            pts = []
            for i in range(0, len(v), 3):
                vx, vy, vz = v[i], v[i + 1], v[i + 2]
                wx = wm[0][0] * vx + wm[0][1] * vy + wm[0][2] * vz + wm[0][3]
                wy = wm[1][0] * vx + wm[1][1] * vy + wm[1][2] * vz + wm[1][3]
                wz = wm[2][0] * vx + wm[2][1] * vy + wm[2][2] * vz + wm[2][3]
                if not (math.isfinite(wx) and math.isfinite(wy) and math.isfinite(wz)):
                    raise RuntimeError(f"Non-finite vertex in {node.name}")
                pts.append((wx, wy, wz))
            # Check outward radial winding on outer OML triangles of PetalShell_*_Medium
            if node.name.startswith("PetalShell_") and node.name.endswith("_Medium"):
                r_thresh = cfg.params.radius - 0.008
                for sm in node.mesh.submeshes:
                    for k in range(0, len(sm), 3):
                        p0, p1, p2 = pts[sm[k]], pts[sm[k + 1]], pts[sm[k + 2]]
                        mx = (p0[0] + p1[0] + p2[0]) / 3.0
                        mz = (p0[2] + p1[2] + p2[2]) / 3.0
                        if math.hypot(mx, mz) > r_thresh:
                            e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
                            e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
                            # Unity LH triangle winding: outward normal is e1 x e2? Check radial dot!
                            nx = e1[1] * e2[2] - e1[2] * e2[1]
                            nz = e1[0] * e2[1] - e1[1] * e2[0]
                            dot_r = nx * mx + nz * mz
                            if dot_r > 0.0:
                                outer_ok += 1
                            elif dot_r < 0.0:
                                outer_bad += 1
        for ch in node.children:
            _walk(ch, wm, False)

    _walk(mu.root, MAT4_IDENTITY, True)
    if not any(c.startswith(f"{ANIM_CLIP_NAME}(") for c in clips):
        raise RuntimeError(f"Missing animation clip {ANIM_CLIP_NAME!r} in {cfg.mu_path.name}: {clips}")

    p = cfg.params
    required_nodes = {
        cfg.model_name,
        "BaseCollar",
        "Deck_Truss_Root",
        "Deck_Flat_Root",
        "Deck_Rail_Root",
    }
    for k in range(p.petal_count):
        required_nodes.add(f"HingePivot_P{k}")
        for h_key in HEIGHT_ORDER:
            required_nodes.add(f"PetalShell_P{k}_{h_key}")
        for j in range(len(p.actuator_y_fracs)):
            required_nodes.add(f"ActuatorBarrel_P{k}_A{j}")
            required_nodes.add(f"ActuatorRod_P{k}_A{j}")
    for ad in p.adapter_diameters:
        ac = adapter_code(ad)
        required_nodes.add(f"Deck_Truss_{ac}")
        required_nodes.add(f"Deck_Rail_{ac}")

    missing = sorted(required_nodes - node_names)
    if missing:
        raise RuntimeError(f"Missing required transforms in {cfg.mu_path.name}: {missing}")
    print(
        f"[Verify .mu] {cfg.mu_path.name}: v{mu.version}, mats={[m.name for m in mu.materials]}, "
        f"tex={mu.textures}, clips={clips}, outer_barrel_winding={outer_ok}/{outer_ok + outer_bad}"
    )


# ---------------------------------------------------------------------------
# Main Per-Tier Export Driver
# ---------------------------------------------------------------------------


def export_rhf_tier(cfg: RHFTierConfig, *, threads: int = 8) -> None:
    _require_blender()
    from mods.OOPS_Parts.fairings.builder import _ensure_collection
    from mods.OOPS_Parts.fairings.materials_pbr import create_phase2_materials

    t0 = time.monotonic()
    RHF_PARTS_DIR.mkdir(parents=True, exist_ok=True)
    cfg.debug_dir.mkdir(parents=True, exist_ok=True)

    # 1. Verify kinematics before baking
    metrics = verify_fairing(cfg.params, "Medium")
    assert metrics["max_pin_drift_mm"] < 1e-3, f"Pin drift too high: {metrics['max_pin_drift_mm']}"
    assert metrics["hinge_protrusion_mm"] <= 0.0, f"Hinge protrudes beyond R: {metrics['hinge_protrusion_mm']}"
    print(
        f"[Kinematics] {cfg.params.name}: N={int(metrics['petal_count'])}, "
        f"knuckles={int(metrics['hinge_knuckle_count'])}, protr={metrics['hinge_protrusion_mm']:+.1f}mm, "
        f"drift={metrics['max_pin_drift_mm']:.4f}mm, eng={metrics['min_rod_engagement_pct']:.1f}%"
    )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start = 0
    scene.frame_end = ANIM_FRAME_END
    scene.render.fps = ANIM_FPS
    scene.render.threads_mode = "FIXED"
    scene.render.threads = max(1, int(threads))

    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    from io_object_mu.export_mu import export as mu_export  # type: ignore[import-not-found]

    s_og = _s_og_total_for(cfg.params)
    barrel_master = cfg.params.barrel_height(MASTER_HEIGHT_KEY)
    mats = create_phase2_materials(
        finish="StarshipTPS",
        radius_m=cfg.params.radius,
        s_og_total=s_og,
        barrel_master_m=barrel_master,
    )

    # 2. Bake RHF_ShellMat (8 colocated 2048x2048 PNGs: 5 DIFF + 3 NRM)
    coll_shell_bake = _ensure_collection("ShellBakeProxies")
    shell_proxies = _build_shell_bake_proxies(cfg, coll_shell_bake, mats)
    _bake_shell_atlas(cfg, shell_proxies, mats)
    for obj in list(shell_proxies.values()):
        m = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if m.users == 0:
            bpy.data.meshes.remove(m)
    bpy.data.collections.remove(coll_shell_bake)

    # 3. Build, UV-pack, and Bake RHF_HardwareMat (3 colocated 2048x2048 PNGs)
    coll_hw_bake = _ensure_collection("HardwareBakePrototypes")
    hw_protos = _build_hw_prototypes(cfg, coll_hw_bake, mats)
    for k, obj in hw_protos.items():
        obj.data.calc_loop_triangles()
        print(f"[HW Proto] {k:<18s} verts={len(obj.data.vertices):5d} tris={len(obj.data.loop_triangles):5d}")

    hw_tiles = _unwrap_and_pack_hw_prototypes(hw_protos, margin=0.007)
    print(f"[UV HW] Packed {len(hw_tiles)} hardware tiles onto 2048x2048:")
    for k, (u0, v0, side) in hw_tiles.items():
        print(f"        {k:<18s} u={u0:.3f} v={v0:.3f} size={side * TEX_SIZE:5.0f} px")

    _place_hw_prototypes_for_baking(hw_protos, cfg.params.diameter)
    _bake_hw_atlas(cfg, hw_protos, mats)

    # Detach unwrapped hardware meshes and clear temporary bake objects
    hw_meshes: dict[str, Any] = {}
    for k, obj in hw_protos.items():
        m = obj.data
        m.use_fake_user = True
        hw_meshes[k] = m
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.collections.remove(coll_hw_bake)

    # 4. Create KSP/Bumped Specular dual materials & assemble locked export hierarchy
    shell_mat = _create_ksp_bumped_spec_mat(
        cfg.shell_mat_name,
        cfg.diff_starship_stem,
        cfg.nrm_half_tps_stem,
        spec_rgb=0.72,
        shininess=0.58,
    )
    hw_mat = _create_ksp_bumped_spec_mat(
        cfg.hw_mat_name,
        cfg.hw_flight_stem,
        cfg.hw_nrm_stem,
        spec_rgb=0.80,
        shininess=0.65,
    )

    root_obj, stats = _build_export_hierarchy(cfg, hw_meshes, shell_mat, hw_mat)

    # Park at frame 0 (0 deg closed) so exported base pose matches closedPosition = 0
    scene.frame_set(0)
    bpy.context.view_layer.update()

    bpy.ops.wm.save_as_mainfile(filepath=str(cfg.blend_path))
    print(f"[Export] Saved export rig .blend: {cfg.blend_path}")

    # 5. Export binary KSP .mu
    t_exp = time.monotonic()
    mu = mu_export.export_object(root_obj, str(cfg.mu_path))
    mu_mb = cfg.mu_path.stat().st_size / (1024.0 * 1024.0)
    print(
        f"[Export] Exported {cfg.mu_path} ({mu_mb:.2f} MB) in {time.monotonic() - t_exp:.1f}s | "
        f"mats={len(mu.materials)}, tex={len(mu.textures)}, anim_root={mu.anim_root!r}"
    )
    for level, msg in mu.messages:
        print(f"  [io_object_mu {level}] {msg}")

    # 6. Write and validate KSP .cfg
    cfg_text = render_rhf_cfg(cfg)
    validate_rhf_cfg(cfg, cfg_text)
    cfg.cfg_path.write_text(cfg_text, encoding="utf-8")
    print(f"[CFG] Wrote {cfg.cfg_path} ({len(cfg_text.splitlines())} lines)")

    # 7. Parse exported .mu with tools/mu_parser.py invariants
    _verify_exported_mu(cfg)

    # 8. Install staged bundle from mods/OOPS_Parts/fairings/out/rhf_pkg/ -> GameData/OOPS_Parts/Parts/rhf/
    install_files = [
        cfg.mu_path,
        cfg.cfg_path,
        RHF_PARTS_DIR / f"{cfg.diff_starship_stem}.png",
        RHF_PARTS_DIR / f"{cfg.diff_restock_stem}.png",
        RHF_PARTS_DIR / f"{cfg.diff_restock_clean_stem}.png",
        RHF_PARTS_DIR / f"{cfg.diff_dark_stem}.png",
        RHF_PARTS_DIR / f"{cfg.diff_bare_stem}.png",
        RHF_PARTS_DIR / f"{cfg.nrm_half_tps_stem}.png",
        RHF_PARTS_DIR / f"{cfg.nrm_full_tps_stem}.png",
        RHF_PARTS_DIR / f"{cfg.nrm_bare_metal_stem}.png",
        RHF_PARTS_DIR / f"{cfg.hw_flight_stem}.png",
        RHF_PARTS_DIR / f"{cfg.hw_dark_stem}.png",
        RHF_PARTS_DIR / f"{cfg.hw_nrm_stem}.png",
    ]
    RHF_INSTALL_DIR.mkdir(parents=True, exist_ok=True)
    for src in install_files:
        shutil.copy2(src, RHF_INSTALL_DIR / src.name)
    print(f"[Install] Copied {len(install_files)} files -> {RHF_INSTALL_DIR}")

    print(
        f"[Done] {cfg.params.name} ({cfg.params.part_id}) complete in {time.monotonic() - t0:.1f}s | "
        f"collar={stats['collar_tris']:,}t, med_shells={stats['med_shells_tris']:,}t, "
        f"meshes={stats['export_mesh_objects']}, colliders={stats['collider_count']}"
    )


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    parser = argparse.ArgumentParser(description="Parametric OOPS RHF dual-atlas UV bake & .mu exporter.")
    parser.add_argument("--tier", default="375", choices=[*RHF_TIER_ORDER, "all"], help="Diameter tier to export")
    parser.add_argument("--threads", type=int, default=8, help="Cycles CPU bake threads")
    parser.add_argument("--dry-run-cfg", action="store_true", help="Validate .cfg generation offline (zero Blender)")
    args = parser.parse_args(argv)

    tiers = list(RHF_TIER_ORDER) if args.tier == "all" else [args.tier]
    if args.dry_run_cfg:
        for tk in tiers:
            cfg = RHF_TIERS[tk]
            text = render_rhf_cfg(cfg)
            validate_rhf_cfg(cfg, text)
            print(f"[DryRun CFG OK] {cfg.params.part_id} ({cfg.vab_title}) -> {len(text.splitlines())} lines")
        return 0

    for tk in tiers:
        export_rhf_tier(RHF_TIERS[tk], threads=args.threads)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
