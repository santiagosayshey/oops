#!/usr/bin/env python3
"""Refresh the CKAN-managed mod inventory section in MODS.md from CKAN/registry.json.

Preserves hand-maintained sections (Local Patches & Manually Installed Mods) outside the
`<!-- BEGIN CKAN -->` / `<!-- END CKAN -->` markers.

Usage:
  .venv/bin/python tools/export_mods.py
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
KSP_DIR = Path("/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program")
CKAN_REGISTRY = KSP_DIR / "CKAN" / "registry.json"
MODS_MD = ROOT / "MODS.md"

BEGIN_MARKER = "<!-- BEGIN CKAN -->"
END_MARKER = "<!-- END CKAN -->"

# DLCs, pure library plugins, or sub-packs/configs bundled alongside a parent mod.
COMPANION_OR_LIBRARY_IDS = {
    "BreakingGround-DLC",
    "MakingHistory-DLC",
    "KSPBurst",
    "KSPCommunityPartModules",
    "EnvironmentalVisualEnhancements-HR",
    "ParallaxContinued-Planet-Textures",
    "ParallaxContinued-Scatter-Textures",
    "ParallaxContinued-Terrain-Textures",
    "Scatterer-config",
    "Scatterer-sunflare",
    "StationPartsExpansionRedux-IVAs",
    "HUDReplacer",
    "Toolbar",
}

CATEGORIES: tuple[tuple[str, set[str]], ...] = (
    (
        "Automation, Flight & Telemetry",
        {"kRPC", "MechJeb2", "KerbalEngineerRedux", "SCANsat", "RasterPropMonitor", "RealChute", "RealChuteForStock", "Trajectories"},
    ),
    (
        "Visuals & Audio",
        {
            "Deferred",
            "EnvironmentalVisualEnhancements",
            "Scatterer",
            "TUFX",
            "Waterfall",
            "WaterfallRestock",
            "Firefly",
            "VaporCones",
            "DistantObject",
            "Chatterer",
            "ChattererExtended",
            "RocketSoundEnhancement",
            "DockingPortSoundFX",
            "ZTheme",
        },
    ),
    (
        "Planets & Terrain",
        {
            "ParallaxContinued",
            "ParallaxContinued-Lifeless-Eve-Patch",
            "OuterPlanetsMod",
            "MinorPlanetsExpansion",
            "OuterParallax-OPM",
            "OuterParallax-MPE",
        },
    ),
    (
        "Parts & Construction",
        {
            "ReStock",
            "ReStockPlus",
            "RestockRigidLegs",
            "CryoEngines",
            "CryoTanks",
            "NearFutureAeronautics",
            "NearFutureConstruction",
            "NearFutureElectrical",
            "NearFutureExploration",
            "NearFutureLaunchVehicles",
            "NearFuturePropulsion",
            "NearFutureSolar",
            "NearFutureSpacecraft",
            "FarFutureTechnologies",
            "StationPartsExpansionRedux",
            "KerbalPlanetaryBaseSystems",
            "FelineUtilityRovers",
            "HeatControl",
            "KerbalAtomics",
            "MarkIVSpaceplaneSystem",
            "ModularLaunchPads",
            "SpaceXLegs",
            "KAS",
            "SDHI-ServiceModuleSystem",
            "ConformalDecals",
            "OPTSpacePlaneMain",
            "OPTReconfig",
            "PlanetsideExplorationTechnologies",
        },
    ),
    (
        "Career, Gameplay & Life Support",
        {
            "CommunityTechTree",
            "ProbesBeforeCrew",
            "ContractConfigurator-CareerEvolution",
            "ContractsWindowPlus",
            "Snacks",
            "FreeIva",
            "ShipManifest",
            "HideEmptyTechNodes",
        },
    ),
    (
        "QoL, Physics & Fixes",
        {
            "KSPCommunityFixes",
            "KerbalJointReinforcementContinued",
            "EasyVesselSwitch",
            "VABOrganizer",
            "VABOrganizer-Munk",
            "QuickSearch",
            "ParkingBrake",
            "SmartStage",
            "TrackingStationEvolved",
        },
    ),
)


def _short_abstract(text: str, limit: int = 92) -> str:
    clean = " ".join(text.replace("|", "/").split())
    if not clean:
        return ""
    first_sent = re.split(r"(?<=[.!?])\s+", clean, maxsplit=1)[0]
    chosen = first_sent if len(first_sent) <= limit else clean
    if len(chosen) > limit:
        chosen = chosen[: limit - 1].rstrip(" ,;:-") + "…"
    return chosen


def _render_ckan_section(reg: dict) -> str:
    installed = reg.get("installed_modules", {})
    user_mods: dict[str, tuple[str, str, str]] = {}
    auto_deps: list[str] = []
    companions: list[str] = []

    for ident, entry in sorted(installed.items()):
        src = entry.get("source_module", {})
        name = str(src.get("name") or ident).replace("|", "/")
        ver = str(src.get("version") or "?")
        abstract = _short_abstract(str(src.get("abstract") or ""))
        if entry.get("auto_installed", False):
            auto_deps.append(ident)
        elif ident in COMPANION_OR_LIBRARY_IDS:
            companions.append(ident)
        else:
            user_mods[ident] = (name, ver, abstract)

    lines: list[str] = [
        BEGIN_MARKER,
        f"## 3. CKAN-Managed Mods ({len(user_mods)} User-Selected)",
        "",
        "Generated from `CKAN/registry.json` via `.venv/bin/python tools/export_mods.py` "
        f"(excluding `{len(auto_deps)}` auto-installed dependencies and `{len(companions)}` DLC/texture/config sub-packs).",
        "",
    ]

    placed: set[str] = set()
    for cat_name, cat_ids in CATEGORIES:
        rows = [(ident, *user_mods[ident]) for ident in sorted(user_mods) if ident in cat_ids]
        if not rows:
            continue
        lines.append(f"### {cat_name}")
        lines.append("| Mod | CKAN ID | Version | Summary |")
        lines.append("|---|---|---|---|")
        for ident, name, ver, abstract in rows:
            lines.append(f"| **{name}** | `{ident}` | `{ver}` | {abstract} |")
            placed.add(ident)
        lines.append("")

    uncategorized = [(ident, *user_mods[ident]) for ident in sorted(user_mods) if ident not in placed]
    if uncategorized:
        lines.append("### Other User-Installed Mods")
        lines.append("| Mod | CKAN ID | Version | Summary |")
        lines.append("|---|---|---|---|")
        for ident, name, ver, abstract in uncategorized:
            lines.append(f"| **{name}** | `{ident}` | `{ver}` | {abstract} |")
        lines.append("")

    lines.append("<details>")
    lines.append(
        f"<summary>Auto-installed dependencies ({len(auto_deps)}) &amp; companion sub-packs ({len(companions)})</summary>"
    )
    lines.append("")
    lines.append(f"- **Dependencies:** {', '.join(f'`{d}`' for d in sorted(auto_deps))}")
    lines.append(f"- **Companion / DLC packs:** {', '.join(f'`{c}`' for c in sorted(companions))}")
    lines.append("</details>")
    lines.append(END_MARKER)
    return "\n".join(lines)


def main() -> int:
    if not CKAN_REGISTRY.is_file():
        print(f"ERROR: CKAN registry not found at {CKAN_REGISTRY}", file=sys.stderr)
        return 1
    if not MODS_MD.is_file():
        print(f"ERROR: {MODS_MD} does not exist.", file=sys.stderr)
        return 1

    reg = json.loads(CKAN_REGISTRY.read_text(encoding="utf-8", errors="replace"))
    rendered = _render_ckan_section(reg)
    doc = MODS_MD.read_text(encoding="utf-8")
    pattern = re.compile(re.escape(BEGIN_MARKER) + r".*?" + re.escape(END_MARKER), re.S)
    if not pattern.search(doc):
        print(f"ERROR: Markers {BEGIN_MARKER} / {END_MARKER} not found in {MODS_MD}", file=sys.stderr)
        return 1

    updated = pattern.sub(rendered, doc, count=1)
    MODS_MD.write_text(updated, encoding="utf-8")
    print(f"Updated {MODS_MD.name} from {CKAN_REGISTRY.name}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
