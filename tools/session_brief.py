#!/usr/bin/env python3
"""Generate a deterministic, AST-derived FSW API + docstring codemap & repo/career brief."""

from __future__ import annotations

import argparse
import ast
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.missions import discover_missions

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
    "hold",
    "stop",
    "run_science",
    "collect_all_science",
    "transfer_to_body",
)

# Cross-module runtime invariants not duplicated in AGENTS.md or a single method docstring.
_CROSS_CUTTING_INVARIANTS = (
    "Mission CLI & teardown: supports --from STEP, --dry-run, --no-warp, -v; Ctrl+C/MissionAbort/exception auto-disarms all MechJeb modules, stops warp, cuts throttle, and archives screenshots to lossless WebP.",
    "Comms (connection.py): wait_for_comms() bypasses CommNet wait when vessel.crew_count > 0 and ControlState == full (local Pilot control).",
)

# Current thin Gen-2 canonical reference missions (do NOT mimic older pre-refactor archive scripts).
_CANONICAL_MISSIONS = (
    ("missions/ares_3/ares_3.py", "Phase-first uncrewed Atlas 2 Duna direct-return probe: phases.approach, chute-assisted Duna landing, atmospheric FITH liftoff, 32 km direct Kerbin reentry (162 LOC)"),
    ("missions/orion_3_ft1/orion_3_ft1.py", "Phase-first uncrewed Kronos 1 / Athena 3 / Phoebe 3 Minmus flight test via MissionContract, fsw/specs.py, and fsw/phases.py (140 LOC, 0 aborts)"),
    ("missions/orion_3_ft1/orion_3_ft1_phoebe.py", "Phase-first uncrewed Phoebe 3 Minmus landing, 16.6 km hop, FITH ascent, and 100 m rendezvous standoff (76 LOC)"),
    ("missions/archive/helios_2_ft2b.py", "Uncrewed Helios 2 Mk4 SSTO via fsw/fleet/Helios2, 100 km orbit, solar bay test, KSC lifting reentry & autoland"),
    ("missions/archive/athena_3_ft1.py", "Uncrewed Athena 3 on Titan 2, 5 m interstage stop_stage, LKO capsule reentry calibration, RealChute splashdown"),
    ("missions/archive/hermes_3.py", "Autonomous uncrewed tanker on Hyperion 1, rendezvous/dock, refuel handover, self-deorbit"),
    ("missions/archive/cadmus_minmus.py", "Multi-payload Atlas 1 carrier + manual PAW separation + child scripts (iris_minmus_sat.py, argus_minmus.py)"),
    ("missions/archive/daedalus_1.py", "Autonomous Mk2 jet round-trip (KSC -> Island Airfield -> KSC), deterministic Approach Gates, T/SAS instant takeover, cargo-bay science"),
)


def _doc_summary(node: ast.AST) -> str:
    doc = (ast.get_docstring(node) or "").strip()
    if not doc:
        return ""
    first_line = doc.splitlines()[0].strip()
    return " ".join(first_line.split())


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


def _format_entry(prefix: str, node: ast.FunctionDef, drop_self: bool = False) -> str:
    sig = _format_sig(node, drop_self=drop_self)
    doc = _doc_summary(node)
    return f"  - `{prefix}{sig}` — {doc}" if doc else f"  - `{prefix}{sig}`"


def _parse_fsw_codemap() -> str:
    modules: list[str] = []
    mission_methods: list[str] = []
    craft_props: list[str] = []
    craft_methods: list[str] = []
    ascent_fields: list[str] = []
    outcomes: list[str] = []
    exports: dict[str, str] = {}
    spec_contract_sig = ""
    spec_stage_methods: list[str] = []
    spec_capabilities: list[str] = []
    spec_canonical_names: list[str] = []
    spec_helpers: list[str] = []
    phase_funcs: list[str] = []
    fleet_vehicles: list[str] = []

    py_files = sorted(
        (
            p
            for p in FSW_DIR.rglob("*.py")
            if p.is_file() and "__pycache__" not in p.parts and p.name != "__init__.py"
        ),
        key=lambda p: p.relative_to(ROOT).as_posix(),
    )

    for py in py_files:
        rel_posix = py.relative_to(ROOT).as_posix()
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        mod_doc = _doc_summary(tree)
        modules.append(f"  - `{rel_posix}` — {mod_doc}" if mod_doc else f"  - `{rel_posix}`")

        is_specs = rel_posix == "fsw/specs.py"
        is_phases = rel_posix == "fsw/phases.py"
        is_fleet = rel_posix.startswith("fsw/fleet/")

        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                if node.name in _KEY_FSW_EXPORTS:
                    exports[node.name] = _format_entry(f"{py.stem}.", node, drop_self=False)
                if is_phases:
                    phase_funcs.append(_format_entry("phases.", node, drop_self=False))
                elif is_specs:
                    spec_helpers.append(f"`specs.{_format_sig(node, drop_self=False)}`")
            elif is_specs and isinstance(node, (ast.Assign, ast.AnnAssign)):
                tgt = node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else (
                    node.target if isinstance(node, ast.AnnAssign) else None
                )
                if isinstance(tgt, ast.Name) and tgt.id.isupper() and not tgt.id.startswith("_"):
                    name = tgt.id
                    is_sub_stage = any(
                        name.endswith(sfx)
                        for sfx in ("_S1", "_S2", "_SM", "_CM", "_DESCENT", "_ASCENT")
                    )
                    if not is_sub_stage and name != "CANONICAL_STAGES":
                        spec_canonical_names.append(name)
            elif isinstance(node, ast.ClassDef):
                if node.name == "Mission":
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef) and (item.name == "__init__" or not item.name.startswith("_")):
                            mission_methods.append(_format_entry("Mission.", item, drop_self=True))
                elif node.name == "Craft":
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                            is_prop = any(
                                isinstance(d, ast.Name) and d.id == "property" for d in item.decorator_list
                            )
                            if is_prop:
                                craft_props.append(item.name)
                            else:
                                craft_methods.append(_format_entry("craft.", item, drop_self=True))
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
                elif is_specs and not node.name.startswith("_"):
                    if node.name == "MissionContract":
                        flds = [
                            f"{item.target.id}={ast.unparse(item.value)}"
                            if item.value is not None
                            else item.target.id
                            for item in node.body
                            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)
                        ]
                        spec_contract_sig = f"MissionContract({', '.join(flds)})"
                    elif node.name == "StageSpec":
                        for item in node.body:
                            if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                                is_prop = any(
                                    isinstance(d, ast.Name) and d.id == "property" for d in item.decorator_list
                                )
                                spec_stage_methods.append(item.name if is_prop else f"{item.name}()")
                    else:
                        spec_capabilities.append(node.name)
                elif is_fleet and not node.name.startswith("_"):
                    meths = [
                        item.name
                        for item in node.body
                        if isinstance(item, ast.FunctionDef)
                        and not item.name.startswith("_")
                        and not any(
                            isinstance(d, ast.Name) and d.id == "property" for d in item.decorator_list
                        )
                    ]
                    meth_s = ", ".join(f"`{m}()`" for m in meths)
                    fleet_vehicles.append(f"  - `{node.name}` (`{rel_posix}`): {meth_s}")

    spec_lines: list[str] = []
    if spec_contract_sig:
        spec_lines.append(f"  - `{spec_contract_sig}`")
    if spec_capabilities:
        stage_m = f" (helpers: {', '.join(spec_stage_methods)})" if spec_stage_methods else ""
        spec_lines.append(
            f"  - `StageSpec`{stage_m} + capabilities: {', '.join(spec_capabilities)}"
        )
    if spec_canonical_names:
        spec_lines.append(
            f"  - Canonical specs/tuples: {', '.join(spec_canonical_names)} (plus individual `*_S1`/`*_S2`/`*_SM`/`*_CM`/`*_DESCENT`/`*_ASCENT` & `CANONICAL_STAGES`)"
        )
    if spec_helpers:
        spec_lines.append(f"  - Helpers: {', '.join(spec_helpers)}")

    lines = [
        "### FSW API & Contract Codemap (AST-derived from fsw/**/*.py — single source of truth, lint-enforced)",
        "- **Modules:**",
        *modules,
        f"- **Outcomes:** {', '.join(outcomes)}",
        "- **Science constants:** ALL, KEEP, TRANSMIT, COLLECT, ATMOSPHERE, THERMOMETER, BAROMETER, SEISMOMETER, GRAVIOLI, GOO, MATERIALS, TELEMETRY, CREW_REPORT",
        f"- **AscentConfig defaults:** {', '.join(ascent_fields)}",
    ]
    if spec_lines:
        lines.extend(["- **Specs (`fsw/specs.py`):**", *spec_lines])
    if phase_funcs:
        lines.extend(["- **Mission Phases (`fsw/phases.py`):**", *phase_funcs])
    if fleet_vehicles:
        lines.extend(["- **Fleet Vehicles (`fsw/fleet/`):**", *fleet_vehicles])
    lines.extend([
        "- **Mission:**",
        *mission_methods,
        f"- **Craft properties:** {', '.join(craft_props)}",
        "- **Craft methods:**",
        *craft_methods,
        "- **Key direct fsw exports:**",
        *[exports[name] for name in _KEY_FSW_EXPORTS if name in exports],
    ])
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
    active_missions = [
        entry.rel_script
        for entry in discover_missions(MISSIONS_DIR, root=ROOT)
        if not entry.archived
    ]

    lines = [
        "### Workspace Ground Truth",
        f"- **Branch:** `{branch}` | **Dirty files:** `{len(status.splitlines()) if status else 0}` | **Active `missions/`:** {', '.join(active_missions) if active_missions else '(none)'}",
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

    # Include lean Recent Sessions + Up Next + Shelved sections (legacy headings supported too).
    out: list[str] = []
    keep = True
    for line in text.splitlines():
        if line.startswith("## "):
            heading = line[3:].strip().lower()
            keep = heading.startswith(("recent sessions", "up next", "shelved", "career state", "next session"))
        if keep:
            out.append(line)
    return "\n".join(out).strip()


def _career_state_summary() -> str:
    try:
        from tools.career_state import format_brief_block, get_career_state

        state = get_career_state(allow_sfs_refresh=True)
        return format_brief_block(state)
    except Exception:
        return "### Career State (Auto-Derived) [STALE]\n- Career state unavailable."


def build_brief(
    *,
    include_handoff: bool = True,
    full_handoff: bool = False,
    include_fsw: bool = False,
) -> str:
    sections = [
        "# OOPS Deterministic Session Brief",
        _git_summary(),
        _career_state_summary(),
    ]
    if include_fsw:
        sections.extend([
            _parse_fsw_codemap(),
            "### Cross-Cutting FSW Invariants\n" + "\n".join(f"- {item}" for item in _CROSS_CUTTING_INVARIANTS),
            "### Canonical Gen-2 Reference Missions (ignore pre-refactor Gen-1 archive scripts like boreas_3.py / selene_5.py)\n"
            + "\n".join(f"- `{path}` — {desc}" for path, desc in _CANONICAL_MISSIONS),
        ])
    else:
        sections.append(
            "FSW API codemap & canonical references omitted at startup — "
            "run .venv/bin/python tools/session_brief.py --fsw when authoring missions or flight software."
        )
    if include_handoff:
        sections.append(_handoff_excerpt(full=full_handoff))
    return "\n\n".join(sections) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Emit deterministic workspace + career session brief (use --fsw for AST FSW codemap)."
    )
    parser.add_argument(
        "--fsw",
        action="store_true",
        help="Include AST-derived FSW API codemap, invariants, and canonical Gen-2 missions.",
    )
    parser.add_argument("--no-handoff", action="store_true", help="Omit HANDOFF.md sections.")
    parser.add_argument("--full-handoff", action="store_true", help="Include full HANDOFF.md verbatim.")
    args = parser.parse_args()
    sys.stdout.write(
        build_brief(
            include_handoff=not args.no_handoff,
            full_handoff=args.full_handoff,
            include_fsw=args.fsw,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
