#!/usr/bin/env python3
"""Real per-part Cycles bake, `.mu` / `.cfg` export and binary verification for the 4-part OOPS `PRS` family.

Everything is staged under `export/GameData/OOPS_Parts/` (never live GameData):

    .venv/bin/python export_prs_mu.py --all            # bake parts in parallel, export, verify (spawns Blender)
    .venv/bin/python export_prs_mu.py --cfg-only       # rewrite and validate the .cfg files
    .venv/bin/python export_prs_mu.py --verify         # re-audit the staged .mu binaries
    blender -b -P export_prs_mu.py -- --bake PRS-R1    # one part's texture bake (cached by source hash)
    blender -b -P export_prs_mu.py -- --export         # atlases + .mu files from cached bakes

B9PartSwitch swaps textures through `renderer.sharedMaterial` (first material only), so role trim is exported
as its own single-material renderers (`HousingTrim`, `HatchTrim_L/R`) carrying the welded surface normals.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time
from typing import Any
import zlib

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from mods.OOPS_Parts.parachutes import kinematics as K  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE / "out"
BAKE_CACHE = OUT_DIR / "bake_cache"
EXPORT_ROOT = HERE / "export" / "GameData" / "OOPS_Parts"
EXPORT_PARTS_DIR = EXPORT_ROOT / "Parts" / "parachutes"
PLUGIN_DLL = HERE.parent / "plugin" / "bin" / "Release" / "net472" / "OOPS_Parts.dll"
BLENDER = Path("/home/schau/.local/bin/blender")
PARTS_SUBDIR = "OOPS_Parts/Parts/parachutes"

TEX = 2048
CANOPY_TEX_SIZE = 2048
LED_TEX_SIZE = 64
BAKE_MARGIN = 12
ANIM_FPS = 30
ANIM_FRAME_START = 1  # io_object_mu frames are 1-indexed: (1 - 1) / 30 = 0.000 s
ANIM_FRAME_END = 26   # (26 - 1) / 30 = 0.833 s, matching stock ModuleParachute clips

FINISHES = {"white": "ReStockWhite", "dark": "DarkThermal", "metal": "BareMetal"}
ROLE_DIFF = {"main": "oops_prs_role_main_blue_DIFF", "drogue": "oops_prs_role_drogue_orange_DIFF", "drag": "oops_prs_role_drag_yellow_DIFF"}
ROLE_NRM = "oops_prs_role_NRM"
DIFF_CANOPY_ORANGE = "oops_prs_canopy_orange_DIFF"
DIFF_CANOPY_APOLLO = "oops_prs_canopy_apollo_DIFF"
DIFF_CANOPY_DUNA = "oops_prs_canopy_duna_DIFF"
DIFF_CANOPY_CHECKER = "oops_prs_canopy_checker_DIFF"
NRM_CANOPY = "oops_prs_canopy_NRM"
DIFF_LED = "oops_prs_led_DIFF"
EMISS_LED = "oops_prs_led_EMISSIVE"
MAT_HOUSING, MAT_TRIM, MAT_CANOPY, MAT_LED = "PRS_HousingMat", "PRS_RoleTrimMat", "PRS_CanopyMat", "PRS_StatusLEDMat"

CANOPY_BONES = ("B_RiserBase", "B_RiserMid", "B_Swivel", "B_CanopySkirt", "B_CanopyRing_2", "B_CanopyRing_1", "B_CanopyApex",
                "B_Lobe_N", "B_Lobe_E", "B_Lobe_S", "B_Lobe_W")
SOFT_FULL_TO_SEMI = 0.28  # Reefed skirt radius shared by every role canopy (one armature, one clip)


# ---------------------------------------------------------------------------
# Part and role tables (ref/ground_truth.md section 3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RoleCfg:
    """Role performance; `semi`/`full` are `(DragCube area, K = area * Cd)`."""

    mass_t: float
    cost: int
    semi: tuple[float, float]
    full: tuple[float, float]


@dataclass(frozen=True)
class PartCfg:
    spec: Any
    stem: str
    title: str
    tech: str
    entry_cost: int
    packed_volume_l: int
    bulkhead: str
    tags: str
    description: str
    roles: dict[str, RoleCfg]

    @property
    def radial(self) -> bool:
        return isinstance(self.spec, K.RadialPodSpec)

    @property
    def part_id(self) -> str:
        return self.spec.part_id

    def diff(self, finish: str) -> str:
        return f"oops_prs_{self.stem}_{finish}_DIFF"

    @property
    def nrm(self) -> str:
        return f"oops_prs_{self.stem}_NRM"


# Flight limits common to every part for a given role
ROLE_COMMON: dict[str, dict[str, Any]] = {
    "main": dict(roleId="Main", groundOnly="false", clampMinAirPressure=0.01, defaultMinAirPressure=0.04, defaultDeployAltitude=1000,
                 autoCutSpeed=0.5, semiDeploymentSpeed=0.5, deploymentSpeed=0.12, chuteMaxTemp=650, machHeatMultBase=1.0),
    "drogue": dict(roleId="Drogue", groundOnly="false", clampMinAirPressure=0.005, defaultMinAirPressure=0.02, defaultDeployAltitude=2500,
                   autoCutSpeed=0.5, semiDeploymentSpeed=0.5, deploymentSpeed=0.12, chuteMaxTemp=1600, machHeatMultBase=0.25),
    "drag": dict(roleId="Drag", groundOnly="true", clampMinAirPressure=0.04, defaultMinAirPressure=0.04, defaultDeployAltitude=50,
                 autoCutSpeed=5.0, semiDeploymentSpeed=1.5, deploymentSpeed=0.6, chuteMaxTemp=800, machHeatMultBase=0.8),
}
ROLE_TEXT = {
    "main": ("Main", "#4f768d", "#c4c4c1", "Vented Disk-Gap-Band canopy for final descent",
             "Full-size landing canopy. Opens fully at 1,000 m by default and survives to 650 K."),
    "drogue": ("Drogue", "#c16f38", "#c4c4c1", "Conical ribbon canopy for hot, fast braking",
               "Small Kevlar ribbon drogue rated to 1,600 K. Stabilises and slows before the mains; it will not land a craft on its own."),
    "drag": ("Drag", "#dcad2a", "#262a2e", "Cruciform runway braking canopy, ground deploy only",
             "Arm it on final approach: it deploys only once the wheels are down and cuts itself at 5 m/s."),
}

PARTS: tuple[PartCfg, ...] = (
    PartCfg(K.PRS_I06, "inline_0625", "PRS-I06 'Zephyr' Inline Parachute (0.625m)", "survivability", 2400, 110, "size0",
            "oops prs zephyr i06 inline stack wafer 0625 probe main drogue parachute chute landing recovery",
            "A 0.14 m machined stack wafer for probes and small return capsules. Twin flush doors open onto a crescent mortar bay, and the riser leaves over a stainless roller clear of whatever is stacked above.",
            {"main": RoleCfg(0.11, 480, (12, 82.5), (25, 550)), "drogue": RoleCfg(0.08, 340, (6, 18), (12, 60))}),
    PartCfg(K.PRS_I12, "inline_125", "PRS-I12 'Alize' Inline Parachute (1.25m)", "landing", 5800, 320, "size1",
            "oops prs alize i12 inline stack wafer 125 main drogue parachute chute capsule freeiva docking recovery",
            "A 0.20 m machined 1.25 m stack wafer that tucks under a docking port and keeps a 0.66 m crew tunnel through its core. The riser leaves over a stainless fairlead roller, clear of the docking collar.",
            {"main": RoleCfg(0.34, 980, (30, 420), (100, 2800)), "drogue": RoleCfg(0.16, 520, (12, 42), (20, 140))}),
    PartCfg(K.PRS_R1, "radial_1", "PRS-R1 'Levante' Compact Radial Parachute", "survivability", 3200, 140, "srf",
            "oops prs levante r1 radial main drogue drag brake runway cruciform parachute chute landing duna kerbin recovery",
            "A slim conformal pod, 80 mm proud of the hull, with flush curved clamshell doors and a sapphire status light. Pick a main, a drogue or a runway drag canopy in the editor.",
            {"main": RoleCfg(0.16, 520, (20, 210), (56, 1400)), "drogue": RoleCfg(0.10, 340, (10, 28.5), (18, 95)), "drag": RoleCfg(0.08, 320, (4.2, 8.4), (8, 28))}),
    PartCfg(K.PRS_R2, "radial_2", "PRS-R2 'Monsoon' Heavy Radial Parachute", "heavyLanding", 6800, 340, "srf",
            "oops prs monsoon r2 heavy radial main drogue drag brake runway cruciform parachute chute landing spaceplane recovery",
            "The heavy conformal pod for landers and spaceplanes. As a drag chute, its 7.2 m cruciform streams 16 m behind the bay, well aft of the tail fins.",
            {"main": RoleCfg(0.42, 1150, (35, 501), (120, 3340)), "drogue": RoleCfg(0.22, 680, (16, 72), (32, 240)), "drag": RoleCfg(0.24, 760, (10, 28.5), (20, 95))}),
)
BY_CODE = {p.spec.code: p for p in PARTS}


# ---------------------------------------------------------------------------
# Config generation
# ---------------------------------------------------------------------------


def _g(v: Any) -> str:
    return v if isinstance(v, str) else f"{v:.6g}"


def role_fields(cfg: PartCfg, role: str) -> dict[str, Any]:
    r = cfg.roles[role]
    shape = next(c for c in cfg.spec.roles if c.role == role)
    return {
        **ROLE_COMMON[role],
        "semiDragArea": r.semi[0], "semiDragCd": r.semi[1] / r.semi[0],
        "fullDragArea": r.full[0], "fullDragCd": r.full[1] / r.full[0],
        "roleRiserLength": cfg.spec.riser_len_m + cfg.spec.skirt_len_m, "roleCanopyRadius": shape.radius_m,
    }


def _node(name: str, body: list[str], depth: int) -> str:
    pad = "    " * depth
    inner = "\n".join(line if line.startswith(" ") else f"{pad}    {line}" for line in body)
    return f"{pad}{name}\n{pad}{{\n{inner}\n{pad}}}"


def _texture(new: str, current: str, base: str, depth: int) -> str:
    return _node("TEXTURE", [f"texture = {PARTS_SUBDIR}/{new}", f"currentTexture = {current}", f"baseTransform = {base}", "shaderProperty = _MainTex"], depth)


def _subtype(name: str, title: str, lines: list[str], default: bool) -> str:
    return _node("SUBTYPE", [f"name = {name}", f"title = {title}", *(["defaultSubtypePriority = 10"] if default else []), *lines], 2)


def _switcher(module_id: str, label: str, subtypes: list[str]) -> str:
    return _node("MODULE", ["name = ModuleB9PartSwitch", f"moduleID = {module_id}", f"switcherDescription = {label}", "affectDragCubes = false", *subtypes], 1)


def _role_subtype(cfg: PartCfg, role: str) -> str:
    title, c1, c2, summary, detail = ROLE_TEXT[role]
    base, r = cfg.roles["main"], cfg.roles[role]
    lines = [f"descriptionSummary = {summary}", f"descriptionDetail = {detail}", f"primaryColor = {c1}", f"secondaryColor = {c2}"]
    if role != "main":
        lines += [f"addedMass = {_g(round(r.mass_t - base.mass_t, 4))}", f"addedCost = {r.cost - base.cost}"]
    lines += [f"transform = Canopy_{title}", f"transform = RiserLines_{title}"]
    lines.append(_texture(ROLE_DIFF[role], ROLE_DIFF["main"], "HousingRoot", 3))
    data = _node("DATA", [f"{k} = {_g(v)}" for k, v in role_fields(cfg, role).items()], 4)
    lines.append(_node("MODULE", [_node("IDENTIFIER", ["name = ModuleOOPSParachute"], 4), data], 3))
    return _subtype(title, title, lines, role == "main")


def _packed_cube(cfg: PartCfg) -> str:
    s = cfg.spec
    if cfg.radial:
        w, length, d = s.width_m, s.length_m, s.depth_m
        side, end, face = 0.88 * length * d, 0.80 * w * d, 0.90 * w * length
        f = [f"{side:.4f},0.55,{0.5 * w:.3f}"] * 2 + [f"{end:.4f},0.38,{0.5 * length:.3f}"] * 2 + [f"{face:.4f},0.70,{d:.3f}"] * 2
        return f"PACKED, {', '.join(f)}, 0.0,0.0,{-0.5 * d:.3f}, {w:.3f},{length:.3f},{d:.3f}"
    dia, h = s.diameter_m, s.height_m
    disk = math.pi * 0.25 * dia * dia
    side = f"{dia * h:.4f},0.80,{0.5 * dia:.4f}"
    cap = f"{disk:.4f},0.92,{h:.3f}"
    return f"PACKED, {side}, {side}, {cap}, {cap}, {side}, {side}, 0.0,0.0,0.0, {dia:.3f},{h:.3f},{dia:.3f}"


def _open_cube(cfg: PartCfg, name: str) -> str:
    """Isotropic cube for the default (Main) role; `ModuleOOPSParachute` rewrites it for the others."""
    area, k = cfg.roles["main"].semi if name == "SEMIDEPLOYED" else cfg.roles["main"].full
    depth = 3.5 if name == "SEMIDEPLOYED" else 5.5
    radius = cfg.spec.roles[0].radius_m
    tall = cfg.spec.riser_len_m + cfg.spec.skirt_len_m + 0.66 * radius
    wide = 2 * radius * (SOFT_FULL_TO_SEMI if name == "SEMIDEPLOYED" else 1.0)
    face = f"{area:.4g},{k / area:.6g},{depth:.4g}"
    return f"{name}, {', '.join([face] * 6)}, 0.0,{0.5 * tall:.2f},0.0, {wide:.2f},{tall:.2f},{wide:.2f}"


def render_part_cfg(cfg: PartCfg) -> str:
    s = cfg.spec
    main = cfg.roles["main"]
    rf = role_fields(cfg, "main")
    if cfg.radial:
        nodes = ["node_attach = " + ", ".join(f"{v:.1f}" for v in K.RADIAL_NODE_ATTACH)]
        rules = "0,1,0,0,0"
    else:
        size = 1 if s.diameter_m > 1.0 else 0
        nodes = [f"node_stack_top = 0.0, {s.half_h_m:.3f}, 0.0, 0.0, 1.0, 0.0, {size}",
                 f"node_stack_bottom = 0.0, {-s.half_h_m:.3f}, 0.0, 0.0, -1.0, 0.0, {size}"]
        rules = "1,0,1,1,0"
    left, right = K.unity_hatch_signs(s)

    finishes = [
        ("ReStockWhite", "ReStock White", "white", "#c2c2bf", "#6f7173", "Matte ceramic off-white with gunmetal flanges"),
        ("DarkThermal", "Dark Thermal", "dark", "#33373d", "#5a5f66", "Sintered charcoal thermal coating with blackened titanium hardware"),
        ("BareMetal", "Bare Metal", "metal", "#969aa0", "#6f7173", "Brushed 7075-T6 aluminum, unpainted"),
    ]
    patterns = [
        ("ReStockOrange", "Classic Orange / White", DIFF_CANOPY_ORANGE, "#d95a2b", "#e6e4df", "Alternating international-orange and warm-white gores"),
        ("ApolloRingsail", "Apollo Ringsail", DIFF_CANOPY_APOLLO, "#c83e28", "#eceae4", "Warm white with a vermilion outer ring and tracking gores"),
        ("DunaBinary", "Duna Binary", DIFF_CANOPY_DUNA, "#c43a24", "#f0eee9", "Red and white rings carrying a binary message"),
        ("FlightTestChecker", "Flight Test Checker", DIFF_CANOPY_CHECKER, "#e06c1f", "#282c33", "Orange, white and charcoal flight-test checkerboard"),
    ]
    modules = [
        _node("MODULE", [
            "name = ModuleOOPSParachute", "invertCanopy = true", "capName = PackedCanopyBag", "canopyName = CanopyRoot",
            "semiDeployedAnimation = semiDeploy", "fullyDeployedAnimation = fullyDeploy",
            "stowedDrag = 0.22", "semiDeployedDrag = 1", "fullyDeployedDrag = 500", "automateSafeDeploy = 0",
            f"minAirPressureToOpen = {_g(rf['defaultMinAirPressure'])}", f"deployAltitude = {_g(rf['defaultDeployAltitude'])}",
            "// Role fields: defaults for Main, replaced by the parachuteRole switcher",
            *[f"{k} = {_g(v)}" for k, v in rf.items()],
        ], 1),
        _node("MODULE", [
            "name = ModuleOOPSParachuteHousing", "leftPivotName = HatchPivot_L", "rightPivotName = HatchPivot_R", "ledTransformName = StatusLED",
            "canopyRootName = CanopyRoot", "riserRigName = RiserRig", "riserStropName = RiserStrop",
            "openAngleDeg = 105", "openSpeedDegPerSec = 420", "closeSpeedDegPerSec = 120", f"leftSign = {left}", f"rightSign = {right}",
            "ledLightRange = 0.24", "ledLightIntensity = 0.58", "ledLightOffsetZ = 0.012",
            f"nominalRiserLength = {_g(rf['roleRiserLength'])}", f"nominalCanopyRadius = {_g(rf['roleCanopyRadius'])}", "isDragChute = false",
            "collapseRestSeconds = 3.5",
        ], 1),
        _switcher("parachuteRole", "Role", [_role_subtype(cfg, r) for r in cfg.roles]),
        _switcher("housingFinish", "Housing Finish", [
            _subtype(n, t, [f"descriptionSummary = {d}", f"primaryColor = {c1}", f"secondaryColor = {c2}",
                            _texture(cfg.diff(f), cfg.diff("white"), "HousingRoot", 3)], f == "white")
            for n, t, f, c1, c2, d in finishes]),
        _switcher("canopyPattern", "Canopy Pattern", [
            _subtype(n, t, [f"descriptionSummary = {d}", f"primaryColor = {c1}", f"secondaryColor = {c2}",
                            _texture(tex, DIFF_CANOPY_ORANGE, "CanopyRoot", 3)], tex == DIFF_CANOPY_ORANGE)
            for n, t, tex, c1, c2, d in patterns]),
        _node("MODULE", ["name = ModuleCargoPart", f"packedVolume = {cfg.packed_volume_l}"], 1),
    ]
    body = "\n\n".join(modules)
    node_lines = "\n    ".join(nodes)
    return f"""// OOPS Aerospace - {cfg.title}
// Generated by mods/OOPS_Parts/parachutes/export_prs_mu.py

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

    {node_lines}

    buoyancyUseCubeNamed = PACKED
    sound_parachute_open = activate
    sound_parachute_single = deploy

    TechRequired = {cfg.tech}
    entryCost = {cfg.entry_cost}
    cost = {main.cost}
    category = Utility
    subcategory = 0
    title = {cfg.title}
    manufacturer = OOPS Aerospace
    description = {cfg.description}

    // attachment rules: stack, srfAttach, allowStack, allowSrfAttach, allowCollision
    attachRules = {rules}

    mass = {main.mass_t:.2f}
    dragModelType = default
    angularDrag = 3.0
    crashTolerance = 12
    maxTemp = 2500
    emissiveConstant = 0.7
    breakingForce = 120
    breakingTorque = 80
    bodyLiftMultiplier = 0
    stageOffset = -1
    preferredStage = PARACHUTESTAGE
    bulkheadProfiles = {cfg.bulkhead}
    tags = {cfg.tags}

    VABORGANIZER
    {{
        organizerSubcategory = parachutes
    }}

    DRAG_CUBE
    {{
        cube = {_packed_cube(cfg)}
        cube = {_open_cube(cfg, "SEMIDEPLOYED")}
        cube = {_open_cube(cfg, "DEPLOYED")}
    }}

{body}
}}
"""


FREEIVA_CFG = """// OOPS Aerospace - FreeIva pass-through for the 1.25 m PRS wafer (0.66 m clear bore)

@PART[oops-prs-inline-125]:HAS[!MODULE[ModuleFreeIva]]:NEEDS[FreeIva]:FOR[FreeIva]
{
    MODULE
    {
        name = ModuleFreeIva
        passThroughNodeA = bottom
        passThroughNodeB = top
    }
}
"""
VABORGANIZER_CFG = """// OOPS Aerospace - VABOrganizer: PRS parachutes live in Utility -> Parachutes

@PART[oops-prs-*]:FINAL
{
    %VABORGANIZER
    {
        %organizerSubcategory = parachutes
    }
}
"""


def parse_cfg(text: str) -> dict[str, Any]:
    """Minimal ConfigNode parser: `{"values": [(k, v)], "nodes": [(name, node)]}`."""
    root: dict[str, Any] = {"values": [], "nodes": []}
    stack, pending = [root], ""
    for raw in text.splitlines():
        line = raw.split("//")[0].strip() if not raw.strip().startswith("description") else raw.strip()
        if not line:
            continue
        if line == "{":
            node: dict[str, Any] = {"values": [], "nodes": []}
            stack[-1]["nodes"].append((pending, node))
            stack.append(node)
        elif line == "}":
            stack.pop()
            assert stack, "unbalanced braces"
        elif "=" in line:
            k, v = line.split("=", 1)
            stack[-1]["values"].append((k.strip(), v.strip()))
        else:
            pending = line
    assert len(stack) == 1, "unbalanced braces"
    return root


def _val(node: dict[str, Any], key: str) -> str:
    return next(v for k, v in node["values"] if k == key)


def _kids(node: dict[str, Any], name: str) -> list[dict[str, Any]]:
    return [n for k, n in node["nodes"] if k == name]


def verify_cfg(cfg: PartCfg) -> None:
    """Parse the staged `.cfg` back and check every invariant the plugin and B9PartSwitch rely on."""
    part = _kids(parse_cfg((EXPORT_PARTS_DIR / f"{cfg.part_id}.cfg").read_text(encoding="utf-8")), "PART")[0]
    mods = _kids(part, "MODULE")
    b9 = {_val(m, "moduleID"): m for m in mods if _val(m, "name") == "ModuleB9PartSwitch"}
    assert set(b9) == {"parachuteRole", "housingFinish", "canopyPattern"}
    assert all(_val(m, "affectDragCubes") == "false" for m in b9.values())
    chute = next(m for m in mods if _val(m, "name") == "ModuleOOPSParachute")
    housing = next(m for m in mods if _val(m, "name") == "ModuleOOPSParachuteHousing")
    assert (int(_val(housing, "leftSign")), int(_val(housing, "rightSign"))) == K.unity_hatch_signs(cfg.spec)
    assert len(_kids(b9["housingFinish"], "SUBTYPE")) == 3 and len(_kids(b9["canopyPattern"], "SUBTYPE")) == 4
    roles = _kids(b9["parachuteRole"], "SUBTYPE")
    assert [_val(r, "name").lower() for r in roles] == list(cfg.roles)
    for sub, role in zip(roles, cfg.roles):
        r, tag = cfg.roles[role], role.capitalize()
        assert [v for k, v in sub["values"] if k == "transform"] == [f"Canopy_{tag}", f"RiserLines_{tag}"]
        mod = _kids(sub, "MODULE")[0]
        assert _val(_kids(mod, "IDENTIFIER")[0], "name") == "ModuleOOPSParachute"
        data = dict(_kids(mod, "DATA")[0]["values"])
        assert not {"minAirPressureToOpen", "deployAltitude"} & set(data), "tweakables must never be in B9 DATA"
        assert abs(float(data["semiDragArea"]) * float(data["semiDragCd"]) - r.semi[1]) < 1e-3 * r.semi[1]
        assert abs(float(data["fullDragArea"]) * float(data["fullDragCd"]) - r.full[1]) < 1e-3 * r.full[1]
        extra = dict(sub["values"])
        assert abs(float(_val(part, "mass")) + float(extra.get("addedMass", 0)) - r.mass_t) < 1e-6
        assert int(_val(part, "cost")) + int(extra.get("addedCost", 0)) == r.cost
        if role == "main":
            assert all(dict(chute["values"])[k] == v for k, v in data.items())
    for m in b9.values():
        for sub in _kids(m, "SUBTYPE"):
            for t in _kids(sub, "TEXTURE"):
                assert (EXPORT_PARTS_DIR / f"{_val(t, 'texture').rsplit('/', 1)[1]}.png").is_file(), _val(t, "texture")


def write_cfgs() -> None:
    EXPORT_PARTS_DIR.mkdir(parents=True, exist_ok=True)
    for cfg in PARTS:
        (EXPORT_PARTS_DIR / f"{cfg.part_id}.cfg").write_text(render_part_cfg(cfg), encoding="utf-8")
    (EXPORT_PARTS_DIR / "FreeIva_PRS.cfg").write_text(FREEIVA_CFG, encoding="utf-8")
    (EXPORT_PARTS_DIR / "OOPS_PRS_VABOrganizer.cfg").write_text(VABORGANIZER_CFG, encoding="utf-8")


# ---------------------------------------------------------------------------
# PNG and procedural canopy / LED textures
# ---------------------------------------------------------------------------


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


def _bake_canopy_and_led_atlases() -> dict[str, Any]:
    """Generate crisp 2048x2048 Canopy DIFF+Alpha (x4) + NRM + 64x64 Radial-Hotspot LED DIFF/EMISSIVE."""
    import bpy  # type: ignore[import-not-found]
    import numpy as np
    from mods.OOPS_Parts.parachutes.materials_pbr import _generate_canopy_pattern_image

    t0 = time.monotonic()
    size = CANOPY_TEX_SIZE
    lin = np.linspace(-1.0, 1.0, size, dtype=np.float32)
    xx, yy = np.meshgrid(lin, lin)
    rr = np.sqrt(xx * xx + yy * yy) / 0.96
    ang = (np.arctan2(yy, xx) + 2.0 * np.pi) % (2.0 * np.pi)

    # Analytic ripstop weave + 16 radial gore seams + concentric reinforcement tapes height field
    rip_u = np.sin(xx * (size * 0.42))
    rip_v = np.sin(yy * (size * 0.42))
    rip_grid = np.maximum(np.power(np.abs(rip_u), 6.0), np.power(np.abs(rip_v), 6.0)) * 0.14
    gore_dist = np.abs(((ang / (2.0 * np.pi / 16.0)) + 0.5) % 1.0 - 0.5) * np.maximum(0.18, rr)
    seam_mask = np.clip(1.0 - gore_dist / 0.0085, 0.0, 1.0)
    tape_mask = np.zeros_like(rr)
    for r_tape in (0.21, 0.55, 0.78, 0.95):
        tape_mask = np.maximum(tape_mask, np.clip(1.0 - np.abs(rr - r_tape) / 0.0065, 0.0, 1.0))

    # Subtle billowing pillow curvature within each gore + raised stitched seam ribs
    gore_phase = np.abs(np.sin(ang * 8.0))
    height = 0.0012 * gore_phase + 0.0005 * rip_grid + 0.0016 * seam_mask + 0.0018 * tape_mask
    hp = np.pad(height, 1, mode="edge")
    dh_dx = (3.0 * (hp[0:-2, 2:] - hp[0:-2, 0:-2]) + 10.0 * (hp[1:-1, 2:] - hp[1:-1, 0:-2]) + 3.0 * (hp[2:, 2:] - hp[2:, 0:-2])) / 32.0
    dh_dy = (3.0 * (hp[2:, 0:-2] - hp[0:-2, 0:-2]) + 10.0 * (hp[2:, 1:-1] - hp[0:-2, 1:-1]) + 3.0 * (hp[2:, 2:] - hp[0:-2, 2:])) / 32.0

    scale_n = 165.0
    nx = -dh_dx * scale_n
    ny = -dh_dy * scale_n
    nz = np.ones_like(nx)
    inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    nrm_can = np.ones((size, size, 4), dtype=np.float32)
    nrm_can[:, :, 0] = np.clip(0.5 * (nx * inv_l) + 0.5, 0.0, 1.0)
    nrm_can[:, :, 1] = np.clip(0.5 * (ny * inv_l) + 0.5, 0.0, 1.0)
    nrm_can[:, :, 2] = np.clip(0.5 * (nz * inv_l) + 0.5, 0.0, 1.0)
    _write_png_rgba(nrm_can, EXPORT_PARTS_DIR / f"{NRM_CANOPY}.png", has_alpha=False)

    # Smoothness in Alpha for ripstop nylon (55/255 fabric, 32/255 matte seam/tape)
    canopy_smooth = np.clip(0.22 - 0.09 * np.maximum(seam_mask, tape_mask) - 0.02 * rip_grid, 0.11, 0.25)

    pat_map = (
        ("ClassicOrangeWhite", DIFF_CANOPY_ORANGE),
        ("ApolloRingsail", DIFF_CANOPY_APOLLO),
        ("DunaBinary", DIFF_CANOPY_DUNA),
        ("HiVisKevlarChecker", DIFF_CANOPY_CHECKER),
    )
    stats: dict[str, Any] = {}
    for pat_key, stem in pat_map:
        existing_img = bpy.data.images.get(f"PRS_CanopyTex_{pat_key}")
        if existing_img is not None:
            bpy.data.images.remove(existing_img)
        img = _generate_canopy_pattern_image(pat_key, size=size)  # type: ignore[arg-type]
        arr = np.array(img.pixels[:], dtype=np.float32).reshape((size, size, 4))
        arr[:, :, 3] = canopy_smooth
        _write_png_rgba(arr, EXPORT_PARTS_DIR / f"{stem}.png", has_alpha=True)
        stats[stem] = {"smooth_mean": round(float(canopy_smooth.mean() * 255.0), 1)}

    # 64x64 Glowing Sapphire-Dome StatusLED Textures:
    #   _DIFF: glossy dark sapphire dome albedo + Smoothness Alpha = 242/255 (crystal glass sheen!)
    #   _EMISSIVE: crisp white-hot core (r <= 0.30 -> 1.0) fading radially into rich saturated halo!
    ls = LED_TEX_SIZE
    ll = np.linspace(-1.0, 1.0, ls, dtype=np.float32)
    lx, ly = np.meshgrid(ll, ll)
    lr = np.sqrt(lx * lx + ly * ly) / 0.96

    led_diff = np.empty((ls, ls, 4), dtype=np.float32)
    dome_shade = np.clip(1.0 - 0.55 * lr * lr, 0.35, 1.0)
    led_diff[:, :, 0] = 0.045 * dome_shade
    led_diff[:, :, 1] = 0.055 * dome_shade
    led_diff[:, :, 2] = 0.072 * dome_shade
    led_diff[:, :, 3] = np.where(lr <= 1.02, 0.95, 0.30)  # 242/255 glossy sapphire glass!
    _write_png_rgba(led_diff, EXPORT_PARTS_DIR / f"{DIFF_LED}.png", has_alpha=True)

    # Radial jewel profile: smooth luminous chromatic dome (deep saturated glow, zero blown-out white disc!)
    core = np.exp(-np.power(lr / 0.42, 2.0))
    halo = np.clip((1.0 - np.clip(lr / 0.99, 0.0, 1.0)) ** 1.15, 0.0, 1.0)
    lum = np.clip(0.38 * core + 0.62 * halo, 0.0, 0.96)
    lum = np.where(lr <= 1.0, lum, 0.0)
    led_emiss = np.ones((ls, ls, 4), dtype=np.float32)
    led_emiss[:, :, 0] = lum
    led_emiss[:, :, 1] = lum
    led_emiss[:, :, 2] = lum
    _write_png_rgba(led_emiss, EXPORT_PARTS_DIR / f"{EMISS_LED}.png", has_alpha=False)

    stats[DIFF_LED] = {"size": ls, "alpha_center": round(float(led_diff[ls // 2, ls // 2, 3] * 255.0), 1)}
    stats[EMISS_LED] = {"size": ls, "peak": round(float(lum.max()), 3), "mid_r05": round(float(lum[ls // 2, int(ls * 0.75)]), 3)}
    print(f"[Bake] 4x 2048 Canopy DIFF + NRM + 2x 64 LED textures generated in {time.monotonic() - t0:.1f}s")
    return stats


# ---------------------------------------------------------------------------
# Real per-part bake (runs inside Blender)
# ---------------------------------------------------------------------------


def _source_key(*extra: str) -> str:
    h = hashlib.sha256(repr(extra).encode())
    for f in ("kinematics.py", "housing_mesh.py", "detail_maps.py", "materials_pbr.py", "builder.py"):
        # Canopy code cannot affect a housing bake, so it does not invalidate one
        h.update((HERE / f).read_text(encoding="utf-8").split("# Role canopies on one shared armature")[0].encode())
    me = Path(__file__).read_text(encoding="utf-8")
    h.update(me[me.index("# Real per-part bake (runs"):me.index("# KSP scene assembly")].encode())
    return h.hexdigest()[:20]


def bake_cache_path(code: str) -> Path:
    return BAKE_CACHE / f"{code}_{_source_key(code, str(TEX))}.npz"


def _reset_scene() -> None:
    import bpy  # type: ignore[import-not-found]

    for store in (bpy.data.objects, bpy.data.meshes, bpy.data.armatures, bpy.data.actions, bpy.data.materials, bpy.data.images):
        for item in list(store):
            store.remove(item)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)


def _triangulate(ob: Any) -> None:
    import bmesh  # type: ignore[import-not-found]

    ob.modifiers.clear()
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.triangulate(bm, faces=bm.faces, quad_method="BEAUTY", ngon_method="BEAUTY")
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()


def _build_source_part(cfg: PartCfg) -> tuple[Any, Any]:
    from mods.OOPS_Parts.parachutes.builder import build_part, ensure_collection, family_role_uvs
    from mods.OOPS_Parts.parachutes.materials_pbr import PartMaterials

    pm = PartMaterials(cfg.spec)
    rig = build_part(cfg.spec, pm.zones(), ensure_collection(f"SRC_{cfg.spec.code}"), with_canopies=False, role_uvs=family_role_uvs())
    rep = rig.uv_report["housing"]
    assert rep["overlap_px"] == 0 and rep["collapsed_faces"] == 0, rep
    for ob in rig.objects.values():
        if ob.type == "MESH" and not ob.name.startswith("COLLIDER"):
            _triangulate(ob)
    return rig, pm


def _fill_gutters(img: Any, mask: Any) -> Any:
    """Grow islands into the gutters, then flood what is left with the mean, so mips never bleed black."""
    import numpy as np

    out, have = img.astype(np.float32), mask.copy()
    for _ in range(24):
        acc, cnt = np.zeros_like(out), np.zeros(have.shape, dtype=np.float32)
        for ax, step in ((0, 1), (0, -1), (1, 1), (1, -1)):
            m = np.roll(have, step, axis=ax)
            acc += np.roll(out, step, axis=ax) * m[:, :, None]
            cnt += m
        new = ~have & (cnt > 0)
        out[new] = acc[new] / cnt[new][:, None]
        have |= new
    out[~have] = out[mask].mean(axis=0)
    return out


def bake_part(code: str, threads: int) -> Path:
    """Bake albedo + smoothness for 3 finishes and every role, plus tangent normals, onto the real part UVs."""
    path = bake_cache_path(code)
    if path.is_file():
        print(f"[Bake] {code}: cached {path.name}", flush=True)
        return path
    import bpy  # type: ignore[import-not-found]
    import numpy as np
    from mathutils import Matrix  # type: ignore[import-not-found]
    from mods.OOPS_Parts.parachutes.builder import assign_zone_materials
    from mods.OOPS_Parts.parachutes.materials_pbr import FINISH_ZONES

    t0 = time.time()
    _reset_scene()
    cfg = BY_CODE[code]
    rig, pm = _build_source_part(cfg)
    objs = [o for n, o in rig.objects.items() if o.type == "MESH" and n not in ("COLLIDER_Housing", "StatusLED")]
    rig.objects["StatusLED"].hide_render = True
    for i, ob in enumerate(objs):  # Exploded, so ambient occlusion is each piece's own and survives opening the doors
        ob.hide_render = ob.hide_viewport = False
        ob.matrix_world = Matrix.Translation((3.0 * i, 0.0, 0.0)) @ ob.matrix_world
    bpy.context.view_layer.update()

    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.use_denoising = False
    sc.cycles.use_adaptive_sampling = False
    if threads:
        sc.render.threads_mode, sc.render.threads = "FIXED", threads
    bk = sc.render.bake
    bk.use_selected_to_active, bk.use_clear, bk.margin, bk.margin_type = False, False, 6, "EXTEND"
    bk.normal_space, bk.normal_r, bk.normal_g, bk.normal_b = "TANGENT", "POS_X", "POS_Y", "POS_Z"

    def target(name: str, size: int) -> Any:
        img = bpy.data.images.new(name, size, size, alpha=True, float_buffer=True)
        img.colorspace_settings.name = "Non-Color"
        return img

    img_h, img_t, dummy = target("bake_h", TEX), target("bake_t", TEX), target("bake_dummy", 8)

    def run(kind: str, samples: int, housing_zones: set[str] | None, trim: bool) -> tuple[Any, Any]:
        """Bake; zones outside the selection go to an 8 px dummy so they cost nothing. Returns `(housing, trim)`."""
        blank = np.full(TEX * TEX * 4, -1.0, dtype=np.float32)
        for img in (img_h, img_t):
            img.pixels.foreach_set(blank)
            img.update()
        done = set()
        for ob in objs:
            for slot, zone in zip(ob.data.materials, ob["prs_zones"]):
                if slot.name in done:
                    continue
                done.add(slot.name)
                n, l = slot.node_tree.nodes, slot.node_tree.links
                tex = n.get("BAKE_TARGET") or n.new("ShaderNodeTexImage")
                tex.name = "BAKE_TARGET"
                on = trim if zone == "trim" else (housing_zones is None or zone in housing_zones)
                tex.image = (img_t if zone == "trim" else img_h) if on else dummy
                n.active = tex
                out = next(x for x in n if x.type == "OUTPUT_MATERIAL")
                grp = next(x for x in n if x.type == "GROUP")
                if kind == "NORMAL":
                    l.new(grp.outputs[0], out.inputs["Surface"])
                else:
                    em = n.get("BAKE_EMIT") or n.new("ShaderNodeEmission")
                    em.name = "BAKE_EMIT"
                    src = grp.inputs[kind]
                    if src.is_linked:
                        l.new(src.links[0].from_socket, em.inputs["Color"])
                    else:
                        v = src.default_value
                        em.inputs["Color"].default_value = (v, v, v, 1.0)
                    l.new(em.outputs[0], out.inputs["Surface"])
        for o in bpy.context.selected_objects:
            o.select_set(False)
        for ob in objs:
            ob.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]
        sc.cycles.samples = samples
        t = time.time()
        bpy.ops.object.bake(type="NORMAL" if kind == "NORMAL" else "EMIT")
        res = []
        for img in (img_h, img_t):
            a = np.empty(TEX * TEX * 4, dtype=np.float32)
            img.pixels.foreach_get(a)
            res.append(a.reshape(TEX, TEX, 4))
        print(f"[Bake] {code} {kind:<10s} {samples:2d} spp {time.time() - t:5.1f}s", flush=True)
        return res[0], res[1]

    def combine(albedo: Any, smooth: Any) -> tuple[Any, Any]:
        mask = albedo[:, :, 0] >= 0.0
        rgba = np.concatenate([_linear_to_srgb(albedo[:, :, :3]), np.clip(smooth[:, :, :1], 0, 1)], axis=2)
        return rgba, mask

    out: dict[str, Any] = {}
    alb_h, alb_t = run("Albedo", 20, None, True)
    smo_h, smo_t = run("Smoothness", 8, None, True)
    white, mask_h = combine(alb_h, smo_h)
    main, mask_t = combine(alb_t, smo_t)
    out["white"], out["role_main"] = white, main
    for fin in ("dark", "metal"):
        assign_zone_materials(rig, pm.zones(FINISHES[fin]))
        zones = set(FINISH_ZONES[FINISHES[fin]])
        a, _ = run("Albedo", 20, zones, False)
        s, _ = run("Smoothness", 8, zones, False)
        rgba, m = combine(a, s)
        out[fin] = np.where(m[:, :, None], rgba, white)
    for role in list(cfg.roles)[1:]:
        assign_zone_materials(rig, pm.zones("ReStockWhite", role))
        _, a = run("Albedo", 20, set(), True)
        _, s = run("Smoothness", 8, set(), True)
        out[f"role_{role}"] = combine(a, s)[0]
    assign_zone_materials(rig, pm.zones())
    nh, nt = run("NORMAL", 20, None, True)
    out["nrm"], out["role_nrm"] = nh[:, :, :3], nt[:, :, :3]

    pack = {k: np.rint(np.clip(v, 0, 1) * 255).astype(np.uint8) for k, v in out.items()}
    BAKE_CACHE.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.tmp.npz")
    np.savez_compressed(tmp, mask=mask_h, role_mask=mask_t, **pack)
    tmp.replace(path)
    print(f"[Bake] {code} done in {time.time() - t0:.0f}s", flush=True)
    return path


def write_atlases() -> dict[str, Any]:
    """Compose the cached bakes into the staged PNGs; the role atlas merges all four parts."""
    import numpy as np

    stats: dict[str, Any] = {}
    role_acc = {r: np.zeros((TEX, TEX, 4), dtype=np.float32) for r in ROLE_DIFF}
    role_mask = {r: np.zeros((TEX, TEX), dtype=bool) for r in (*ROLE_DIFF, "nrm")}
    role_nrm = np.zeros((TEX, TEX, 3), dtype=np.float32)
    for cfg in PARTS:
        with np.load(bake_cache_path(cfg.spec.code)) as z:
            d = {k: z[k] for k in z.files}
        mask = d["mask"]
        for fin in FINISHES:
            arr = _fill_gutters(d[fin] / 255.0, mask)
            _write_png_rgba(arr, EXPORT_PARTS_DIR / f"{cfg.diff(fin)}.png")
            used = d[fin][mask]
            stats[cfg.diff(fin)] = {"p90_rgb": [int(v) for v in np.percentile(used[:, :3], 90, axis=0)],
                                    "smooth_p10_p90": [int(v) for v in np.percentile(used[:, 3], (10, 90))]}
        _write_png_rgba(_opaque(_unit_normals(d["nrm"], mask)), EXPORT_PARTS_DIR / f"{cfg.nrm}.png", has_alpha=False)
        n = d["nrm"][mask]
        stats[cfg.nrm] = {"rg_p0.1": [int(v) for v in np.percentile(n[:, :2], 0.1, axis=0)], "rg_p99.9": [int(v) for v in np.percentile(n[:, :2], 99.9, axis=0)]}
        for r in cfg.roles:
            m = d["role_mask"]
            assert not (role_mask[r] & m).any(), f"role atlas islands of {cfg.part_id} collide"
            role_acc[r][m] = d[f"role_{r}"][m] / 255.0
            role_mask[r] |= m
        role_nrm[d["role_mask"]] = d["role_nrm"][d["role_mask"]]
        role_mask["nrm"] |= d["role_mask"]
    for r, stem in ROLE_DIFF.items():
        _write_png_rgba(_fill_gutters(role_acc[r], role_mask[r]), EXPORT_PARTS_DIR / f"{stem}.png")
        stats[stem] = {"median_rgba": [int(v * 255) for v in np.median(role_acc[r][role_mask[r]], axis=0)]}
    _write_png_rgba(_opaque(_unit_normals(role_nrm, role_mask["nrm"])), EXPORT_PARTS_DIR / f"{ROLE_NRM}.png", has_alpha=False)
    return stats


def _opaque(rgb: Any) -> Any:
    import numpy as np

    return np.concatenate([rgb, np.ones((*rgb.shape[:2], 1), dtype=np.float32)], axis=2)


def _unit_normals(u8: Any, mask: Any) -> Any:
    """Renormalise the 8-bit bake and flood unused texels with the flat normal."""
    import numpy as np

    v = np.asarray(u8, dtype=np.float32) / 127.5 - 1.0
    v[~mask] = (0.0, 0.0, 1.0)
    v = _fill_gutters(v, mask) if mask.any() else v
    v /= np.maximum(np.linalg.norm(v, axis=2, keepdims=True), 1e-6)
    far = np.asarray(np.abs(v[:, :, 2]) < 1e-3)
    v[far] = (0.0, 0.0, 1.0)
    return 0.5 * v + 0.5


# ---------------------------------------------------------------------------
# KSP scene assembly (runs inside Blender)
# ---------------------------------------------------------------------------


def _create_ksp_bumped_spec_mat(
    mat_name: str,
    diff_stem: str,
    nrm_stem: str,
    *,
    spec_rgb: float = 0.7529,
    shininess: float = 0.30,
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


def _create_ksp_emissive_spec_mat(mat_name: str, diff_stem: str, emiss_stem: str) -> Any:
    import bpy  # type: ignore[import-not-found]

    mat = bpy.data.materials.new(name=mat_name)
    mat.use_nodes = False
    mp = mat.mumatprop
    mp.name = mat_name
    mp.shaderName = "KSP/Emissive/Specular"

    c_main = mp.color.properties.add()
    c_main.name = "_Color"
    c_main.value = (1.0, 1.0, 1.0, 1.0)

    c_spec = mp.color.properties.add()
    c_spec.name = "_SpecColor"
    c_spec.value = (0.95, 0.95, 0.95, 1.0)

    c_emiss = mp.color.properties.add()
    c_emiss.name = "_EmissiveColor"
    c_emiss.value = (0.06, 0.08, 0.10, 1.0)

    f_shin = mp.float3.properties.add()
    f_shin.name = "_Shininess"
    f_shin.value = 0.92

    f_opac = mp.float3.properties.add()
    f_opac.name = "_Opacity"
    f_opac.value = 1.0

    t_main = mp.texture.properties.add()
    t_main.name = "_MainTex"
    t_main.tex = diff_stem
    t_main.type = False
    t_main.scale = (1.0, 1.0)
    t_main.offset = (0.0, 0.0)

    t_emiss = mp.texture.properties.add()
    t_emiss.name = "_Emissive"
    t_emiss.tex = emiss_stem
    t_emiss.type = False
    t_emiss.scale = (1.0, 1.0)
    t_emiss.offset = (0.0, 0.0)
    return mat


def _make_empty(
    name: str,
    coll: Any,
    parent: Any = None,
    *,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_euler_deg: tuple[float, float, float] | None = None,
    tag: str | None = None,
) -> Any:
    import bpy  # type: ignore[import-not-found]
    from mathutils import Euler, Vector  # type: ignore[import-not-found]

    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = "PLAIN_AXES"
    obj.empty_display_size = 0.06
    obj.rotation_mode = "QUATERNION"
    obj.location = Vector(location)
    if rotation_euler_deg is not None:
        eul = Euler(tuple(math.radians(a) for a in rotation_euler_deg), "XYZ")
        obj.rotation_quaternion = eul.to_quaternion().normalized()
    coll.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    if tag:
        obj.muproperties.tag = tag
    return obj


def _make_box_collider(
    name: str,
    coll: Any,
    parent: Any,
    *,
    size: tuple[float, float, float],
    location: tuple[float, float, float],
    rotation_euler_deg: tuple[float, float, float] | None = None,
) -> Any:
    import bpy  # type: ignore[import-not-found]

    col = _make_empty(name, coll, parent, location=location, rotation_euler_deg=rotation_euler_deg)
    bpy.context.view_layer.objects.active = col
    mp = col.muproperties
    mp.collider = "MU_COL_BOX"
    mp.isTrigger = False
    mp.separate = True
    mp.size = size
    mp.center = (0.0, 0.0, 0.0)
    return col


def _push_armature_nla_clip(
    arm_obj: Any,
    clip_name: str,
    keyframes: dict[str, list[tuple[int, tuple[float, float, float]]]],
) -> None:
    """Create a deterministic linear/Hermite PoseBone scale clip and push it onto an NLA track."""
    import bpy  # type: ignore[import-not-found]

    ad = arm_obj.animation_data
    if ad is None:
        ad = arm_obj.animation_data_create()
    act = bpy.data.actions.new(name=clip_name)
    ad.action = act

    for bone_name, keys in keyframes.items():
        pb = arm_obj.pose.bones[bone_name]
        for frame, scl in keys:
            pb.scale = scl
            pb.keyframe_insert(data_path="scale", frame=frame)

    for fc in act.fcurves:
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
    strip = track.strips.new(name=clip_name, start=ANIM_FRAME_START, action=act)
    strip.frame_start = ANIM_FRAME_START
    strip.frame_end = ANIM_FRAME_END
    ad.action = None


def _push_root_anchor_nla_clip(root_obj: Any, clip_name: str) -> None:
    """Attach identity NLA clip on root_obj so io_object_mu places ET_ANIMATION on root (matching ReStock)."""
    import bpy  # type: ignore[import-not-found]

    ad = root_obj.animation_data
    if ad is None:
        ad = root_obj.animation_data_create()
    act = bpy.data.actions.new(name=f"{clip_name}_root")
    ad.action = act
    for fr in (ANIM_FRAME_START, ANIM_FRAME_END):
        root_obj.scale = (1.0, 1.0, 1.0)
        root_obj.keyframe_insert(data_path="scale", frame=fr)
    for fc in act.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        fc.update()
    track = ad.nla_tracks.new()
    track.name = clip_name
    strip = track.strips.new(name=clip_name, start=ANIM_FRAME_START, action=act)
    strip.frame_start = ANIM_FRAME_START
    strip.frame_end = ANIM_FRAME_END
    ad.action = None


def _surface_soup(ob: Any, trim: bool, frame: Any) -> dict[str, Any]:
    """One zone group of a welded source mesh, keeping shared vertices and the full surface's corner normals."""
    me = ob.data
    zones = list(ob["prs_zones"])
    rot = frame.to_3x3()
    remap: dict[int, int] = {}
    out: dict[str, Any] = {"v": [], "f": [], "uv": [], "n": []}
    uv = me.uv_layers["UVMap"].data
    for p in me.polygons:
        if (zones[p.material_index] == "trim") != trim:
            continue
        tri = []
        for li in p.loop_indices:
            vi = me.loops[li].vertex_index
            if vi not in remap:
                remap[vi] = len(out["v"])
                out["v"].append(tuple(frame @ me.vertices[vi].co))
            tri.append(remap[vi])
            out["uv"] += tuple(uv[li].uv)
            out["n"].append(tuple((rot @ me.corner_normals[li].vector).normalized()))
        out["f"].append(tuple(tri))
    return out


def _soup_object(name: str, soups: list[dict[str, Any]], mat: Any, coll: Any, parent: Any) -> Any:
    import bpy  # type: ignore[import-not-found]

    v, f, uv, n = [], [], [], []
    for s in soups:
        base = len(v)
        v += s["v"]
        f += [tuple(i + base for i in t) for t in s["f"]]
        uv += s["uv"]
        n += s["n"]
    me = bpy.data.meshes.new(name)
    me.from_pydata(v, [], f)
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", uv)
    me.polygons.foreach_set("use_smooth", [True] * len(f))
    me.materials.append(mat)
    me.normals_split_custom_set(n)
    me.update()
    ob = bpy.data.objects.new(name, me)
    ob.rotation_mode = "QUATERNION"
    coll.objects.link(ob)
    ob.parent = parent
    return ob


def _add_colliders(cfg: PartCfg, coll: Any, root: Any) -> None:
    """Convex boxes on the housing only: none on hatches or canopies, and none across the FreeIva bore."""
    s = cfg.spec
    if cfg.radial:
        d = 0.94 * s.depth_m
        _make_box_collider("COLLIDER_Housing", coll, root, size=(0.90 * s.width_m, d, 0.90 * s.length_m), location=(0.0, -0.5 * d, 0.0))
        return
    if s.free_iva_bore_m > 0.0:
        r_in, r_out, n = 0.5 * s.free_iva_bore_m + 0.015, s.r_out_m, 12
        r_mid = 0.5 * (r_in + r_out)
        chord = 2.0 * r_mid * math.sin(math.pi / n) * 0.96
        for k in range(n):
            a = 2.0 * math.pi * k / n
            _make_box_collider(f"COLLIDER_Housing_{k:02d}", coll, root, size=(r_out - r_in, chord, s.height_m),
                               location=(r_mid * math.cos(a), r_mid * math.sin(a), 0.0), rotation_euler_deg=(0.0, 0.0, math.degrees(a)))
        return
    for k in range(4):  # Four crossed boxes form an octagon
        _make_box_collider(f"COLLIDER_Housing_{k:02d}", coll, root, size=(s.diameter_m, s.diameter_m * math.tan(math.pi / 8.0), s.height_m),
                           location=(0.0, 0.0, 0.0), rotation_euler_deg=(0.0, 0.0, 45.0 * k))


def export_part(cfg: PartCfg) -> dict[str, Any]:
    import bpy  # type: ignore[import-not-found]
    from io_object_mu.export_mu import export_object  # type: ignore[import-not-found]
    from mathutils import Matrix, Vector  # type: ignore[import-not-found]
    from mods.OOPS_Parts.parachutes.builder import build_role_canopies, ensure_collection

    _reset_scene()
    rig, _pm = _build_source_part(cfg)
    bpy.context.view_layer.update()
    src = rig.objects
    ident = Matrix.Identity(4)
    m_house = _create_ksp_bumped_spec_mat(MAT_HOUSING, cfg.diff("white"), cfg.nrm)
    m_trim = _create_ksp_bumped_spec_mat(MAT_TRIM, ROLE_DIFF["main"], ROLE_NRM)
    m_canopy = _create_ksp_bumped_spec_mat(MAT_CANOPY, DIFF_CANOPY_ORANGE, NRM_CANOPY, shininess=0.315)
    m_led = _create_ksp_emissive_spec_mat(MAT_LED, DIFF_LED, EMISS_LED)

    coll = ensure_collection("KSP_Export")
    root = _make_empty(f"OOPS_{cfg.spec.code.replace('-', '_')}", coll)
    root.muproperties.modelType = "PART"
    bpy.context.scene.musceneprops.modelType = "PART"
    housing = _make_empty("HousingRoot", coll, parent=root)
    led_m = src["StatusLED"].matrix_local.copy()

    _soup_object("HousingBody", [_surface_soup(src["HousingBody"], False, ident), *([_surface_soup(src["StatusLEDBezel"], False, led_m)] if "StatusLEDBezel" in src else [])], m_house, coll, housing)
    _soup_object("HousingTrim", [_surface_soup(src["HousingBody"], True, ident)], m_trim, coll, housing)
    for name in ("RiserBayInterior", "PackedCanopyBag"):
        _soup_object(name, [_surface_soup(src[name], False, ident)], m_house, coll, housing)
    strop = _soup_object("RiserStrop", [_surface_soup(src["RiserStrop"], False, ident)], m_house, coll, housing)
    strop.muproperties.tag = "Icon_Hidden"
    for side, tag in ((-1, "L"), (1, "R")):
        piv = _make_empty(f"HatchPivot_{tag}", coll, parent=housing, location=K.hinge_pivot(cfg.spec, side))
        _soup_object(f"HatchCover_{tag}", [_surface_soup(src[f"HatchCover_{tag}"], False, ident)], m_house, coll, piv)
        _soup_object(f"HatchTrim_{tag}", [_surface_soup(src[f"HatchCover_{tag}"], True, ident)], m_trim, coll, piv)
    led = _soup_object("StatusLED", [_surface_soup(src["StatusLED"], False, ident)], m_led, coll, root)
    led.location, led.rotation_quaternion = led_m.translation, led_m.to_quaternion()
    _add_colliders(cfg, coll, root)

    croot_at = K.radial_canopy_root(cfg.spec) if cfg.radial else K.inline_canopy_root(cfg.spec)
    croot = _make_empty("CanopyRoot", coll, parent=root, location=croot_at, rotation_euler_deg=(90.0, 0.0, 0.0), tag="Icon_Hidden")
    rrig = _make_empty("RiserRig", coll, parent=croot, rotation_euler_deg=(-90.0, 0.0, 0.0), tag="Icon_Hidden")
    bpy.context.view_layer.update()
    tiles = (list(rig.root["prs_strap_tile"]), list(rig.root["prs_steel_tile"]))
    arm, canopies = build_role_canopies(cfg.spec, {"canopy": m_canopy, "strap": m_house}, coll, rrig, Vector((0.0, 0.0, 1.0)), tiles)
    for ob in (arm, *(o for pair in canopies.values() for o in pair)):
        ob.rotation_mode = "QUATERNION"
        ob.muproperties.tag = "Icon_Hidden"
        ob.hide_render = False
    for pair in canopies.values():
        for ob in pair:
            mods = [(m.name, m.object) for m in ob.modifiers]
            _triangulate(ob)
            for name, target in mods:
                ob.modifiers.new(name, "ARMATURE").object = target

    r = SOFT_FULL_TO_SEMI
    bpy.context.scene.render.fps = ANIM_FPS
    one = (1.0, 1.0, 1.0)
    _push_armature_nla_clip(arm, "semiDeploy", {
        "B_RiserBase": [(f, (s, s, s)) for f, s in ((1, 0.04), (5, 0.28), (11, 0.68), (19, 0.94), (26, 1.0))],
        "B_CanopySkirt": [(1, (0.14, 1.00, 0.14)), (5, (0.18, 1.12, 0.18)), (11, (0.23, 1.24, 0.23)), (19, (0.92 * r, 1.30, 0.92 * r)), (26, (r, 1.32, r))],
    })
    _push_armature_nla_clip(arm, "fullyDeploy", {
        "B_RiserBase": [(1, one), (26, one)],
        "B_CanopySkirt": [(1, (r, 1.32, r)), *((f, (r + t * (1 - r), y, r + t * (1 - r))) for f, t, y in ((9, 0.38, 1.18), (17, 0.84, 1.04))),
                          (23, (1.03, 0.98, 1.03)), (26, one)],
    })
    for pb in arm.pose.bones:
        pb.scale = one
    for clip in ("semiDeploy", "fullyDeploy"):
        _push_root_anchor_nla_clip(root, clip)
    for ob in list(src.values()):
        bpy.data.objects.remove(ob, do_unlink=True)
    bpy.context.view_layer.update()

    path = EXPORT_PARTS_DIR / f"{cfg.part_id}.mu"
    mu = export_object(root, str(path))
    for ob in (o for pair in canopies.values() for o in pair):
        err = max(abs(a - b) for ra, rb in zip(ob.matrix_local, ident) for a, b in zip(ra, rb))
        assert err < 1e-6, f"{ob.name} is offset from its armature by {err}"
    # io_object_mu compares that matrix exactly, so rounding always trips its warning; the root-anim hint is by design
    msgs = [m for _, m in getattr(mu, "messages", ()) if "non-identity armature-mesh" not in m and "suggest buffer empty" not in m]
    assert not msgs, f"{cfg.part_id}: exporter messages {msgs}"

    def tag_tree(mobj: Any, inside: bool = False) -> None:
        inside = inside or mobj.transform.name == "CanopyRoot"
        if inside and getattr(mobj, "tag_and_layer", None) is not None:
            mobj.tag_and_layer.tag = "Icon_Hidden"
        for ch in getattr(mobj, "children", ()):
            tag_tree(ch, inside)

    tag_tree(mu.obj)
    mu.write(str(path))
    return {"part": cfg.part_id, "kb": round(path.stat().st_size / 1024, 1)}


def export_all(threads: int) -> None:
    from mods.OOPS_Parts.mk3_lander.zones._common import ensure_io_object_mu

    ensure_io_object_mu()
    for cfg in PARTS:
        bake_part(cfg.spec.code, threads)
    EXPORT_PARTS_DIR.mkdir(parents=True, exist_ok=True)
    keep = {f"{c.part_id}.mu" for c in PARTS} | {f"{c.part_id}.cfg" for c in PARTS} | {"FreeIva_PRS.cfg", "OOPS_PRS_VABOrganizer.cfg"}
    keep |= {f"{c.diff(f)}.png" for c in PARTS for f in FINISHES} | {f"{c.nrm}.png" for c in PARTS}
    keep |= {f"{s}.png" for s in (*ROLE_DIFF.values(), ROLE_NRM, *CANOPY_LED_STEMS)}
    for f in EXPORT_PARTS_DIR.iterdir():  # Only generated `oops*prs*` files: the retired 8-part family and old atlases
        if f.name not in keep and f.name.startswith(("oops-prs-", "oops_prs_")):
            f.unlink()
            print(f"[Export] removed stale {f.name}")
    if not all((EXPORT_PARTS_DIR / f"{s}.png").is_file() for s in CANOPY_LED_STEMS):
        _bake_canopy_and_led_atlases()
    stats = write_atlases()
    for cfg in PARTS:
        print(f"[Export] {export_part(cfg)}", flush=True)
    write_cfgs()
    (EXPORT_ROOT / "Plugins").mkdir(parents=True, exist_ok=True)
    shutil.copy2(PLUGIN_DLL, EXPORT_ROOT / "Plugins" / PLUGIN_DLL.name)
    (OUT_DIR / "phase2_bake_stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")


CANOPY_LED_STEMS = (DIFF_CANOPY_ORANGE, DIFF_CANOPY_APOLLO, DIFF_CANOPY_DUNA, DIFF_CANOPY_CHECKER, NRM_CANOPY, DIFF_LED, EMISS_LED)


# ---------------------------------------------------------------------------
# Binary verification (plain Python)
# ---------------------------------------------------------------------------


def verify_mu(cfg: PartCfg) -> dict[str, Any]:
    """Re-read the staged `.mu` with `tools/mu_parser.py` and check hierarchy, axes, hatches, skins, tags and clips."""
    from tools.mu_parser import mat4_from_trs, mat4_mul, parse_mu_file

    path = EXPORT_PARTS_DIR / f"{cfg.part_id}.mu"
    model = parse_mu_file(path)
    pid = cfg.part_id
    nodes: dict[str, Any] = {}
    parent: dict[str, str] = {}
    world: dict[str, Any] = {}

    def walk(n: Any, up: Any, pname: str) -> None:
        assert n.name not in nodes, f"{pid}: duplicate transform {n.name}"
        nodes[n.name], parent[n.name] = n, pname
        world[n.name] = m = mat4_mul(up, mat4_from_trs(n.local_pos, n.local_rot, n.local_scale)) if up else mat4_from_trs(n.local_pos, n.local_rot, n.local_scale)
        for ch in n.children:
            walk(ch, m, n.name)

    walk(model.root, None, "")

    def pts(name: str) -> list[K.Vec3]:
        m, v = world[name], nodes[name].mesh.verts
        return [tuple(m[r][0] * v[i] + m[r][1] * v[i + 1] + m[r][2] * v[i + 2] + m[r][3] for r in range(3)) for i in range(0, len(v), 3)]  # type: ignore[misc]

    roles = [r.capitalize() for r in cfg.roles]
    skins = [f"{k}_{r}" for r in roles for k in ("Canopy", "RiserLines")]
    expect = {"HousingRoot": model.root.name, "HousingBody": "HousingRoot", "HousingTrim": "HousingRoot", "RiserBayInterior": "HousingRoot",
              "PackedCanopyBag": "HousingRoot", "RiserStrop": "HousingRoot", "HatchPivot_L": "HousingRoot", "HatchPivot_R": "HousingRoot",
              "HatchCover_L": "HatchPivot_L", "HatchCover_R": "HatchPivot_R", "HatchTrim_L": "HatchPivot_L", "HatchTrim_R": "HatchPivot_R",
              "StatusLED": model.root.name, "CanopyRoot": model.root.name, "RiserRig": "CanopyRoot", "CanopyArmature": "RiserRig",
              **{s: "RiserRig" for s in skins}}
    for name, up in expect.items():
        assert parent.get(name) == up, f"{pid}: {name} parent is {parent.get(name)!r}, expected {up!r}"
    assert {n for n in nodes if n.startswith(("Canopy_", "RiserLines_"))} == set(skins)

    mats = {i: m for i, m in enumerate(model.materials)}
    assert sorted(m.name for m in model.materials) == sorted((MAT_HOUSING, MAT_TRIM, MAT_CANOPY, MAT_LED)), [m.name for m in model.materials]
    for name, n in nodes.items():
        if n.has_renderer:
            assert len(n.material_indices) == 1, f"{pid}: {name} needs exactly one material for B9PartSwitch"
            want = (MAT_TRIM if "Trim" in name else MAT_LED if name == "StatusLED" else MAT_CANOPY if name.startswith("Canopy_") else MAT_HOUSING)
            assert mats[n.material_indices[0]].name == want, f"{pid}: {name} uses {mats[n.material_indices[0]].name}"
    want_tex = {cfg.diff("white"), cfg.nrm, ROLE_DIFF["main"], ROLE_NRM, DIFF_CANOPY_ORANGE, NRM_CANOPY, DIFF_LED, EMISS_LED}
    assert {t.replace(".png", "") for t in model.textures} == want_tex, model.textures
    assert all((EXPORT_PARTS_DIR / f"{t}.png").is_file() for t in want_tex)

    hidden = ["CanopyRoot", "RiserRig", "CanopyArmature", "RiserStrop", *skins, *CANOPY_BONES]
    assert all(nodes[h].tag == "Icon_Hidden" for h in hidden), [h for h in hidden if nodes[h].tag != "Icon_Hidden"]
    for s in skins:
        n = nodes[s]
        assert n.is_skinned and len(n.mesh.bone_weights) == len(n.mesh.verts) // 3 and len(n.mesh.bindposes) == len(n.bones)

    # CanopyRoot forward (+Z) is part up, and it sits exactly at the open bay mouth
    cr = world["CanopyRoot"]
    assert math.dist((cr[0][2], cr[1][2], cr[2][2]), (0, 1, 0)) < 1e-4
    bx, by, bz = K.radial_canopy_root(cfg.spec) if cfg.radial else K.inline_canopy_root(cfg.spec)
    assert math.dist((cr[0][3], cr[1][3], cr[2][3]), (bx, bz, by)) < 1e-5
    out_z = -1.0 if cfg.radial else 1.0
    assert cr[2][3] * out_z > (cfg.spec.depth_m if cfg.radial else cfg.spec.r_out_m)

    # StatusLED +Z points out of the housing
    lm = world["StatusLED"]
    led_fwd, led_pos = (lm[0][2], lm[1][2], lm[2][2]), (lm[0][3], lm[1][3], lm[2][3])
    outward = (0.0, 0.0, -1.0) if cfg.radial else (led_pos[0] / math.hypot(led_pos[0], led_pos[2]), 0.0, led_pos[2] / math.hypot(led_pos[0], led_pos[2]))
    led_dot = sum(a * b for a, b in zip(led_fwd, outward))
    assert led_dot > 0.7, f"{pid}: StatusLED faces {led_fwd}"

    # Drive the exported hatches exactly as ModuleOOPSParachuteHousing does, with the signs in the .cfg
    text = (EXPORT_PARTS_DIR / f"{pid}.cfg").read_text(encoding="utf-8")
    hatch = {}
    for tag, key in (("L", "leftSign"), ("R", "rightSign")):
        sign = float(next(line.split("=")[1] for line in text.splitlines() if line.strip().startswith(key)))
        piv = tuple(world[f"HatchPivot_{tag}"][r][3] for r in range(3))
        closed = pts(f"HatchCover_{tag}") + pts(f"HatchTrim_{tag}")
        a = math.radians(105.0 * sign)
        swung = [(piv[0] + (x - piv[0]) * math.cos(a) + (z - piv[2]) * math.sin(a), y, piv[2] - (x - piv[0]) * math.sin(a) + (z - piv[2]) * math.cos(a)) for x, y, z in closed]
        reach = max(p[2] * out_z for p in swung) - max(p[2] * out_z for p in closed)
        lateral = -1.0 if tag == "L" else 1.0
        inboard = min(p[0] * lateral for p in swung)
        assert reach > 0.02, f"{pid}: hatch {tag} opens inward (reach {reach:.3f})"
        assert inboard > 0.0, f"{pid}: open hatch {tag} still crosses the bay centreline"
        hatch[tag] = round(reach * 1000)

    clips = {c.name: c for a in model.root.animations for c in a.clips}
    assert set(clips) == {"semiDeploy", "fullyDeploy"}
    for c in clips.values():
        assert {p for p in ("B_RiserBase", "B_CanopySkirt") if any(p in cv.path for cv in c.curves)} == {"B_RiserBase", "B_CanopySkirt"}
        for cv in c.curves:
            assert abs(cv.keys[0].time) < 1e-4 and abs(cv.keys[-1].time - 25 / 30) < 1e-3

    cols = [n for n in nodes if n.startswith("COLLIDER_")]
    assert len(cols) == (1 if cfg.radial else 12 if cfg.spec.free_iva_bore_m else 4)
    assert all(parent[c] == model.root.name and not nodes[c].has_renderer for c in cols)

    tris = {n: sum(len(s) for s in o.mesh.submeshes) // 3 for n, o in nodes.items() if o.mesh is not None}
    shared = {n: round(len(nodes[n].mesh.verts) / 3 / (3 * tris[n]), 2) for n in ("HousingBody", "HatchCover_L", "PackedCanopyBag")}
    assert all(v < 0.75 for v in shared.values()), f"{pid}: vertices are not welded {shared}"
    return {"part": pid, "kb": round(path.stat().st_size / 1024), "housing_tris": sum(t for n, t in tris.items() if n not in skins),
            "canopy_tris": sum(tris[s] for s in skins), "verts_per_corner": shared, "led_out": round(led_dot, 3), "hatch_reach_mm": hatch,
            "materials": len(mats), "clips": sorted(clips), "colliders": len(cols)}


def verify_materials(cfg: PartCfg) -> None:
    """Check exact shader constants and normal-map flags with io_object_mu's own reader."""
    import importlib.util

    addon = Path.home() / ".config/blender/4.2/scripts/addons/io_object_mu/mu.py"
    spec = importlib.util.spec_from_file_location("prs_mu_reader", addon)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    mu = mod.Mu()
    assert mu.read(str(EXPORT_PARTS_DIR / f"{cfg.part_id}.mu")), cfg.part_id
    for m in mu.materials:
        if m.name == MAT_LED:
            assert m.shaderName == "KSP/Emissive/Specular"
            continue
        assert m.shaderName == "KSP/Bumped Specular"
        assert all(abs(c - 0.7529) < 1e-4 for c in m.colorProperties["_SpecColor"][:3]), m.colorProperties
        shin = m.floatProperties3.get("_Shininess", m.floatProperties2.get("_Shininess"))
        assert abs(shin - (0.315 if m.name == MAT_CANOPY else 0.30)) < 1e-5, (m.name, shin)
        assert mu.textures[m.textureProperties["_BumpMap"].index].type == 1


def verify_all() -> list[dict[str, Any]]:
    rows = []
    for cfg in PARTS:
        verify_cfg(cfg)
        verify_materials(cfg)
        rows.append(verify_mu(cfg))
        print(f"[Verify] {json.dumps(rows[-1])}")
    names = sorted(p.name for p in EXPORT_PARTS_DIR.iterdir())
    assert len([n for n in names if n.endswith(".mu")]) == 4 and len([n for n in names if n.startswith("oops-prs-") and n.endswith(".cfg")]) == 4
    assert (EXPORT_ROOT / "Plugins" / PLUGIN_DLL.name).read_bytes() == PLUGIN_DLL.read_bytes(), "staged DLL is stale"
    print(f"[Verify] OK: 4 parts, {len(names)} staged files")
    (OUT_DIR / "phase2_verify.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    return rows


def run_all(jobs: int) -> None:
    """Bake parts in parallel Blender processes, then export and verify."""
    base = [str(BLENDER), "--background", "--python-exit-code", "1", "--python", str(Path(__file__).resolve()), "--"]
    pre = subprocess.run([*base, "--uv"], capture_output=True, text=True)
    assert pre.returncode == 0, pre.stdout[-3000:] + pre.stderr[-2000:]
    todo = [c.spec.code for c in PARTS]
    while todo:
        batch, todo = todo[:jobs], todo[jobs:]
        procs = [subprocess.Popen([*base, "--bake", c, "--threads", str(16 // len(batch))], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for c in batch]
        for c, p in zip(batch, procs):
            log = p.communicate()[0]
            print("\n".join(line for line in log.splitlines() if line.startswith("[Bake]")), flush=True)
            assert p.returncode == 0, f"{c} bake failed\n{log[-3000:]}"
    res = subprocess.run([*base, "--export"], capture_output=True, text=True)
    print("\n".join(line for line in res.stdout.splitlines() if line.startswith("[")), flush=True)
    assert res.returncode == 0, res.stdout[-4000:] + res.stderr[-2000:]
    verify_all()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--cfg-only", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--uv", action="store_true", help="only warm the unwrap caches (inside Blender)")
    ap.add_argument("--bake", metavar="CODE")
    ap.add_argument("--export", action="store_true")
    ap.add_argument("--threads", type=int, default=0)
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    if a.uv:
        from mods.OOPS_Parts.parachutes.builder import family_role_uvs

        family_role_uvs()
    elif a.bake:
        bake_part(a.bake, a.threads)
    elif a.cfg_only:
        write_cfgs()
        for cfg in PARTS:
            verify_cfg(cfg)
    elif a.verify:
        verify_all()
    elif a.all or "bpy" not in sys.modules:
        run_all(a.jobs)
    else:
        export_all(a.threads)


if __name__ == "__main__":
    main()
