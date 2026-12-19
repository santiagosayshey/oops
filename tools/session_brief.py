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

# Cross-module runtime invariants not owned by a single method docstring.
_CROSS_CUTTING_INVARIANTS = (
    "Mission Pipeline (every mission): Recon -> Craft Blueprint -> Mission Author -> Pre-Flight Auditor (frozen .craft GO) -> Rollout Briefing -> Post-Flight Debrief & Commit Gate (load oops-delegation).",
    "Mission CLI & teardown: supports --from STEP, --dry-run, --no-warp, -v; Ctrl+C/MissionAbort/exception auto-disarms all MechJeb modules, stops warp, cuts throttle, and archives screenshots to lossless WebP.",
    "Comms (connection.py): wait_for_comms() bypasses CommNet wait when vessel.crew_count > 0 and ControlState == full (local Pilot control).",
    "Safety & Separation: call craft.require_vessel(...) at step starts; switch vessel.parts.controlling to retained craft BEFORE decoupling; keep post-sep control-point + craft.activate_engines() outside carrier-presence guards.",
)

# Current Gen-2 canonical reference missions (do NOT mimic older pre-refactor archive scripts).
_CANONICAL_MISSIONS = (
    ("missions/archive/hestia_exp_4.py", "Crewed Athena 2 on Atlas 2, hold-down ramp, LES drop, rendezvous/dock Hestia 1, RealChute reentry, photo ops"),
    ("missions/archive/hermes_3.py", "Autonomous uncrewed tanker on Hyperion 1, rendezvous/dock, refuel handover, self-deorbit"),
    ("missions/archive/cadmus_minmus.py", "Multi-payload Atlas 1 carrier + manual PAW separation + child scripts (iris_minmus_sat.py, argus_minmus.py)"),
    ("missions/archive/vigilance_1.py", "Atlas 1 Minmus transfer, zero-debris tug impact sep, pinpoint landing, skycrane release, surface science"),
    ("missions/archive/ares_1.py", "Interplanetary Duna probe on Atlas 2, OperationInterplanetaryTransfer, Sun-SOI tug disposal, RealChute arming, off-Kerbin ascent"),
    ("missions/archive/daedalus_1.py", "Autonomous Mk2 jet round-trip (KSC -> Island Airfield -> KSC), deterministic Approach Gates, T/SAS instant takeover, cargo-bay science"),
    ("missions/archive/orion_2.py", "Crewed Minmus 2-biome LOR on Kronos 1 S-IVB + Athena 2 + Phoebe 2 (SEQ-24 BG seismic deploy, 20->45 km upward LOR, zero-plane-change ascent, 122 km LKO capture, Hestia 1 lab max-out)"),
    ("missions/archive/helios_ft_1.py", "Orbital Mk2/Big-S/SCIMITAR SSTO ascent (Mach 5.2 -> ClosedCycle), dorsal Hestia 1 hard dock, KRPC.Trajectories lifting reentry & KSC Runway 09 autoland"),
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

    for py in sorted(FSW_DIR.glob("*.py")):
        if py.name == "__init__.py":
            continue
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        mod_doc = _doc_summary(tree)
        modules.append(f"  - `fsw/{py.name}` — {mod_doc}" if mod_doc else f"  - `fsw/{py.name}`")
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name in _KEY_FSW_EXPORTS:
                exports[node.name] = _format_entry(f"{py.stem}.", node, drop_self=False)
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

    lines = [
        "### FSW API & Contract Codemap (AST-derived from fsw/*.py — single source of truth, lint-enforced)",
        "- **Modules:**",
        *modules,
        f"- **Outcomes:** {', '.join(outcomes)}",
        "- **Science constants:** ALL, KEEP, TRANSMIT, COLLECT, ATMOSPHERE, THERMOMETER, BAROMETER, SEISMOMETER, GRAVIOLI, GOO, MATERIALS, TELEMETRY, CREW_REPORT",
        f"- **AscentConfig defaults:** {', '.join(ascent_fields)}",
        "- **Mission:**",
        *mission_methods,
        f"- **Craft properties:** {', '.join(craft_props)}",
        "- **Craft methods:**",
        *craft_methods,
        "- **Key direct fsw exports:**",
        *[exports[name] for name in _KEY_FSW_EXPORTS if name in exports],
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


def _career_state_summary() -> str:
    try:
        from tools.career_state import format_brief_block, get_career_state

        state = get_career_state(allow_sfs_refresh=True)
        return format_brief_block(state)
    except Exception:
        return "### Career State (Auto-Derived) [STALE]\n- Career state unavailable."


def build_brief(*, include_handoff: bool = True, full_handoff: bool = False) -> str:
    sections = [
        "# OOPS Deterministic Session Brief",
        _git_summary(),
        _career_state_summary(),
        _parse_fsw_codemap(),
        "### Cross-Cutting FSW Invariants\n" + "\n".join(f"- {item}" for item in _CROSS_CUTTING_INVARIANTS),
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
