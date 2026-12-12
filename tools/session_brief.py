#!/usr/bin/env python3
"""Generate a deterministic, AST-derived FSW API codemap & repo/career brief for session start and post-compaction."""

from __future__ import annotations

import argparse
import ast
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
FSW_DIR = ROOT / "fsw"
MISSIONS_DIR = ROOT / "missions"
HANDOFF_PATH = ROOT / "HANDOFF.md"

# Direct fsw top-level helpers commonly imported by mission scripts beyond Craft/Mission methods.
_KEY_FSW_EXPORTS = (
    "clear_nodes",
    "set_smart_ass",
    "execute_next_node",
    "dock_with_target",
    "find_vessel_in_soi",
    "relative_state",
    "warp_to",
    "hold_warp",
    "stop_warp",
    "run_science",
    "collect_all_science",
    "transfer_to_body",
)

# Verified runtime semantics in fsw/*.py that signatures alone do not convey.
_FSW_INVARIANTS = (
    "Mission CLI & lifecycle: supports --from STEP, --dry-run, --no-warp, -v; Ctrl+C/MissionAbort/exception auto-disarms all MechJeb modules, stops warp, cuts throttle, and converts captured screenshots to lossless WebP.",
    "Ascent (ascent.py): pad upright check (pitch >= 60 deg); T-N countdown runs smooth 20 Hz hold-down ramp (10%->100%, ~10-15 m/s) when launch clamps + liquid S1 exist; auto-jettisons fairings at fairing_alt_km (55 km) and LES at les_alt_km (60 km, suborbital); always sets skip_circularization=True and circularizes via Maneuver Planner to avoid Classic Ascent polar bug.",
    "Maneuvers (maneuver.py): execute_next_node() checks KER total_delta_v before ignition and returns BurnedOut if node.delta_v > total_dv + 5 m/s; detects mid-burn burnout after 4 s dry; transfer_to_body(avoid_obstruction=True) inspects next_orbit and warps >= 2 h to clear sibling-moon SOI photobombs.",
    "Rendezvous & Docking (rendezvous.py): max_phasing_orbits=None auto-computes Snacks-aware cap in [5, 25] (25 uncrewed; min(5% endurance, 2 Kerbin days)/T crewed); dock_with_target() requires <= 200 m physics range and auto-picks nearest facing ready port unless tgt_port is passed; undock() fires 1.5 s aft RCS backaway on non-stations.",
    "Reentry (reentry.py): lock_sas_retrograde() uses stock SAS (survives plasmaBlackout) and retracts antennas/bays; reenter_and_land() handles both stock ModuleParachute and RealChuteModule (deploy() + retry, avoids CheckStock() crash), arms <= arm_chutes_alt_km at < 450 m/s, holds 3x physics warp on drogue above 2,850 m and 4x once -vspd < 15 m/s.",
    "Comms (connection.py): wait_for_comms() bypasses CommNet wait when vessel.crew_count > 0 and ControlState == full (local Pilot control).",
    "Staging (craft.py): stages list is bottom -> top (index 0 = highest stage number, last = stage 0). Use stage_to()/stage_next() for explicit decoupler stages; shed() advances past a currently burning stage (num - 1). On detached single-stage payloads prefer activate_engines() over stage_to() to avoid tripping Stage 0.",
    "Safety & Separation: call craft.require_vessel(...) at step starts; switch vessel.parts.controlling to retained craft BEFORE decoupling; keep post-sep control-point + activate_engines() outside carrier-presence guards.",
)

# Current Gen-2 canonical reference missions (do NOT mimic older pre-refactor archive scripts).
_CANONICAL_MISSIONS = (
    ("missions/archive/hestia_exp_4.py", "Crewed Athena 2 on Atlas 2, hold-down ramp, LES drop, rendezvous/dock Hestia 1, RealChute reentry, photo ops"),
    ("missions/archive/hermes_3.py", "Autonomous uncrewed tanker on Hyperion 1, rendezvous/dock, refuel handover, self-deorbit"),
    ("missions/archive/cadmus_minmus.py", "Multi-payload Atlas 1 carrier + manual PAW separation + child scripts (iris_minmus_sat.py, argus_minmus.py)"),
    ("missions/archive/vigilance_1.py", "Atlas 1 Minmus transfer, zero-debris tug impact sep, pinpoint landing, skycrane release, surface science"),
    ("missions/archive/athena_ft_2.py", "Suborbital hop + hands-off RealChute qualification test"),
)


def _format_arg(arg: ast.arg, default: ast.expr | None) -> str:
    name = arg.arg
    if default is None:
        return name
    return f"{name}={ast.unparse(default)}"


def _format_sig(node: ast.FunctionDef, drop_self: bool = False) -> str:
    args = node.args
    pos = list(args.posonlyargs) + list(args.args)
    if drop_self and pos and pos[0].arg == "self":
        pos = pos[1:]
    n_pos = len(pos)
    n_def = len(args.defaults)
    pos_defaults: list[ast.expr | None] = [None] * (n_pos - n_def) + list(args.defaults)

    parts = [_format_arg(a, d) for a, d in zip(pos, pos_defaults)]
    if args.vararg:
        parts.append(f"*{args.vararg.arg}")
    elif args.kwonlyargs:
        parts.append("*")
    for a, d in zip(args.kwonlyargs, args.kw_defaults):
        parts.append(_format_arg(a, d))
    if args.kwarg:
        parts.append(f"**{args.kwarg.arg}")

    ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    return f"{node.name}({', '.join(parts)}){ret}"


def _parse_fsw_codemap() -> str:
    mission_methods: list[str] = []
    craft_props: list[str] = []
    craft_methods: list[str] = []
    ascent_fields: list[str] = []
    outcomes: list[str] = []
    exports: dict[str, str] = {}

    for py in sorted(FSW_DIR.glob("*.py")):
        if py.name == "__init__.py":
            continue
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name in _KEY_FSW_EXPORTS:
                exports[node.name] = f"{py.stem}.{_format_sig(node)}"
            elif isinstance(node, ast.ClassDef):
                if node.name == "Mission":
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef) and (item.name == "__init__" or not item.name.startswith("_")):
                            mission_methods.append(_format_sig(item, drop_self=True))
                elif node.name == "Craft":
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                            is_prop = any(
                                isinstance(d, ast.Name) and d.id == "property" for d in item.decorator_list
                            )
                            if is_prop:
                                craft_props.append(item.name)
                            else:
                                craft_methods.append(_format_sig(item, drop_self=True))
                elif node.name == "AscentConfig":
                    for item in node.body:
                        if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                            val = f"={ast.unparse(item.value)}" if item.value is not None else ""
                            ascent_fields.append(f"{item.target.id}{val}")
                elif py.stem == "outcomes":
                    flds = []
                    for item in node.body:
                        if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                            val = f"={ast.unparse(item.value)}" if item.value is not None else ""
                            flds.append(f"{item.target.id}{val}")
                    outcomes.append(f"{node.name}({', '.join(flds)})")

    lines = [
        "### FSW API Codemap (AST-derived from fsw/*.py — authoritative)",
        f"- **Outcomes:** {', '.join(outcomes)}",
        f"- **Science constants:** ALL, KEEP, TRANSMIT, COLLECT, THERMOMETER, BAROMETER, SEISMOMETER, GRAVIOLI, GOO, MATERIALS, TELEMETRY, CREW_REPORT",
        f"- **AscentConfig defaults:** {', '.join(ascent_fields)}",
        "- **Mission:**",
        *[f"  - `Mission.{m}`" for m in mission_methods],
        f"- **Craft properties:** {', '.join(craft_props)}",
        "- **Craft methods:**",
        *[f"  - `craft.{m}`" for m in craft_methods],
        "- **Key direct fsw exports:**",
        *[f"  - `{exports[name]}`" for name in _KEY_FSW_EXPORTS if name in exports],
    ]
    return "\n".join(lines)


def _git_summary() -> str:
    def _run(args: list[str], *, strip_leading: bool = True) -> str:
        try:
            res = subprocess.run(
                args,
                cwd=str(ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=3,
                check=False,
            )
            return res.stdout.strip() if strip_leading else res.stdout.rstrip("\n")
        except Exception:
            return ""

    branch = _run(["git", "branch", "--show-current"]) or "(detached)"
    status = _run(["git", "status", "--short"], strip_leading=False)
    commits = _run(["git", "log", "-n", "5", "--oneline"])
    active_missions = sorted(p.name for p in MISSIONS_DIR.glob("*.py") if p.is_file())

    lines = [
        "### Workspace Ground Truth",
        f"- **Branch:** `{branch}` | **Dirty files:** `{len(status.splitlines()) if status else 0}` | **Active `missions/*.py`:** {', '.join(active_missions) if active_missions else '(none)'}",
    ]
    if status:
        lines.append("- **Git status:**")
        lines.extend(f"  - `{ln}`" for ln in status.splitlines()[:15])
    if commits:
        lines.append("- **Recent commits:**")
        lines.extend(f"  - `{ln}`" for ln in commits.splitlines())
    return "\n".join(lines)


def _handoff_excerpt(full: bool = False) -> str:
    if not HANDOFF_PATH.is_file():
        return "### Handoff\n- `HANDOFF.md` not found."
    text = HANDOFF_PATH.read_text(encoding="utf-8").strip()
    if full:
        return text

    # Include Career State and Next Session Plan; omit historical "What Was Built" narrative to save tokens.
    out: list[str] = []
    keep = True
    for line in text.splitlines():
        if line.startswith("## "):
            heading = line[3:].strip().lower()
            keep = heading.startswith("career state") or heading.startswith("next session")
        if keep:
            out.append(line)
    return "\n".join(out).strip()


def build_brief(*, include_handoff: bool = True, full_handoff: bool = False) -> str:
    sections = [
        "# OOPS Deterministic Session Brief",
        _git_summary(),
        _parse_fsw_codemap(),
        "### FSW Behavioral Invariants\n" + "\n".join(f"- {item}" for item in _FSW_INVARIANTS),
        "### Canonical Gen-2 Reference Missions (ignore pre-refactor Gen-1 archive scripts like boreas_3.py / selene_5.py)\n"
        + "\n".join(f"- `{path}` — {desc}" for path, desc in _CANONICAL_MISSIONS),
    ]
    if include_handoff:
        sections.append(_handoff_excerpt(full=full_handoff))
    return "\n\n".join(sections) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Emit deterministic AST-derived FSW + workspace session brief.")
    parser.add_argument("--no-handoff", action="store_true", help="Omit HANDOFF.md sections.")
    parser.add_argument("--full-handoff", action="store_true", help="Include full HANDOFF.md verbatim.")
    args = parser.parse_args()
    sys.stdout.write(build_brief(include_handoff=not args.no_handoff, full_handoff=args.full_handoff))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
