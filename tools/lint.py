#!/usr/bin/env python3
"""Static AST + kRPC/MechJeb schema linter for OOPS (fsw/, active missions/, tools/, mc.py)."""

from __future__ import annotations

import ast
from dataclasses import dataclass
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent
KRPC_SCHEMA_DIR = Path(
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/kRPC"
)
MAX_MISSION_HELPERS = 3

# Functions whose `at=` / `time_ref=` string argument must match MechJeb TimeReference.
_TIME_REF_FUNCS: dict[str, int | None] = {
    "circularize": 0,  # Craft.circularize(at=...) / maneuver.circularize(ctx, time_ref=...)
    "change_apoapsis": 1,
    "change_periapsis": 1,
    "change_inclination": 1,
    "match_planes": 1,
    "resonant_orbit": 2,
    "kill_relative_velocity": 0,
}

# kRPC/MechJeb enum classes checked on attribute access (e.g., mj.TimeReference.rel_highest_ad).
_CHECKED_ENUMS = {
    "AscentType",
    "DockingPortState",
    "ParachuteState",
    "SASMode",
    "SmartASSAutopilotMode",
    "SmartASSInterfaceMode",
    "TimeReference",
    "VesselType",
}

_KRPC_WORD_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+")


def _krpc_snake_case(name: str) -> str:
    """Match krpc.utils.snake_case() without requiring the krpc package."""
    return "__".join("_".join(_KRPC_WORD_RE.findall(part)).lower() for part in name.split("_"))


@dataclass(frozen=True)
class FuncSig:
    pos_names: tuple[str, ...]
    kwonly_names: frozenset[str]
    required_pos: int
    required_kwonly: frozenset[str]
    has_vararg: bool
    has_kwarg: bool

    @property
    def all_named(self) -> frozenset[str]:
        return frozenset(self.pos_names) | self.kwonly_names


def _sig_from_funcdef(node: ast.FunctionDef, drop_self: bool = False) -> FuncSig:
    args = node.args
    pos = [a.arg for a in (*args.posonlyargs, *args.args)]
    if drop_self and pos and pos[0] == "self":
        pos = pos[1:]
    n_defaults = len(args.defaults)
    required_pos = max(0, len(pos) - n_defaults)
    kwonly = [a.arg for a in args.kwonlyargs]
    req_kw = {
        a.arg for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is None
    }
    return FuncSig(
        pos_names=tuple(pos),
        kwonly_names=frozenset(kwonly),
        required_pos=required_pos,
        required_kwonly=frozenset(req_kw),
        has_vararg=args.vararg is not None,
        has_kwarg=args.kwarg is not None,
    )


def _load_fsw_signatures() -> tuple[dict[str, FuncSig], dict[str, FuncSig], dict[str, FuncSig]]:
    """Extract (craft_methods, mission_methods, fsw_top_level_funcs) from fsw/*.py via AST."""
    craft_methods: dict[str, FuncSig] = {}
    mission_methods: dict[str, FuncSig] = {}
    fsw_funcs: dict[str, FuncSig] = {}
    fsw_dir = ROOT / "fsw"
    if not fsw_dir.is_dir():
        return craft_methods, mission_methods, fsw_funcs

    for py in sorted(fsw_dir.glob("*.py")):
        if py.name == "__init__.py":
            continue
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        except (OSError, SyntaxError):
            continue
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                fsw_funcs[node.name] = _sig_from_funcdef(node, drop_self=False)
            elif isinstance(node, ast.ClassDef) and node.name in ("Craft", "Mission"):
                target_map = craft_methods if node.name == "Craft" else mission_methods
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                        is_prop = any(
                            isinstance(dec, ast.Name) and dec.id == "property"
                            for dec in item.decorator_list
                        )
                        if not is_prop:
                            target_map[item.name] = _sig_from_funcdef(item, drop_self=True)
    return craft_methods, mission_methods, fsw_funcs


def _load_krpc_enums() -> dict[str, frozenset[str]]:
    """Load kRPC & MechJeb enum value sets from GameData/kRPC/*.json."""
    enums: dict[str, frozenset[str]] = {}
    if not KRPC_SCHEMA_DIR.is_dir():
        return enums
    for fname in ("KRPC.MechJeb.json", "KRPC.SpaceCenter.json"):
        fpath = KRPC_SCHEMA_DIR / fname
        if not fpath.is_file():
            continue
        try:
            data = json.loads(fpath.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for svc_data in data.values():
            if not isinstance(svc_data, dict):
                continue
            for ename, edata in svc_data.get("enumerations", {}).items():
                if ename in _CHECKED_ENUMS:
                    vals = frozenset(_krpc_snake_case(v["name"]) for v in edata.get("values", []))
                    enums[ename] = vals
    return enums


def _check_call_against_sig(call: ast.Call, label: str, sig: FuncSig, rel: Path) -> list[str]:
    errs: list[str] = []
    has_star = any(isinstance(a, ast.Starred) for a in call.args)
    has_dstar = any(kw.arg is None for kw in call.keywords)

    n_pos = len(call.args)
    if not has_star and n_pos > len(sig.pos_names) and not sig.has_vararg:
        errs.append(
            f"{rel}:{call.lineno}: {label}() takes at most {len(sig.pos_names)} positional arg(s), got {n_pos}"
        )

    pos_bound = set(sig.pos_names[: min(n_pos, len(sig.pos_names))])
    kw_seen: set[str] = set()
    for kw in call.keywords:
        if kw.arg is None:
            continue
        if kw.arg not in sig.all_named and not sig.has_kwarg:
            errs.append(
                f"{rel}:{call.lineno}: {label}() got unexpected keyword argument '{kw.arg}'"
            )
        elif kw.arg in pos_bound:
            errs.append(
                f"{rel}:{call.lineno}: {label}() got multiple values for argument '{kw.arg}'"
            )
        kw_seen.add(kw.arg)

    if not has_star and not has_dstar:
        missing_pos = [
            p for p in sig.pos_names[: sig.required_pos] if p not in pos_bound and p not in kw_seen
        ]
        missing_kw = sorted(sig.required_kwonly - kw_seen)
        for m in (*missing_pos, *missing_kw):
            errs.append(f"{rel}:{call.lineno}: {label}() missing required argument '{m}'")
    return errs


def _collect_files() -> list[Path]:
    files: list[Path] = []
    for folder in ("fsw", "missions", "tools"):
        d = ROOT / folder
        if d.exists():
            files.extend(sorted(p for p in d.glob("*.py") if p.is_file()))
    mc = ROOT / "mc.py"
    if mc.exists():
        files.append(mc)
    return files


def _used_names(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            for tok in node.value.replace("[", " ").replace("]", " ").replace("|", " ").replace(",", " ").split():
                names.add(tok.split(".")[0])
    return names


def _fsw_import_map(tree: ast.Module) -> dict[str, str]:
    """Map local bound names imported from fsw* -> original fsw function name."""
    mapping: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module and (
            node.module == "fsw" or node.module.startswith("fsw.")
        ):
            for alias in node.names:
                if alias.name == "*":
                    continue
                bound = alias.asname or alias.name
                mapping[bound] = alias.name
    return mapping


def lint_file(
    path: Path,
    craft_methods: dict[str, FuncSig] | None = None,
    mission_methods: dict[str, FuncSig] | None = None,
    fsw_funcs: dict[str, FuncSig] | None = None,
    krpc_enums: dict[str, frozenset[str]] | None = None,
) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for a single Python file."""
    errors: list[str] = []
    warnings: list[str] = []
    rel = path.relative_to(ROOT)
    is_fsw = rel.parts[0] == "fsw"
    is_mission = rel.parts[0] == "missions"

    try:
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(rel))
        compile(tree, str(rel), "exec")
    except SyntaxError as exc:
        return [f"{rel}:{exc.lineno}: syntax error: {exc.msg}"], []

    craft_methods = craft_methods or {}
    mission_methods = mission_methods or {}
    fsw_funcs = fsw_funcs or {}
    krpc_enums = krpc_enums or {}
    imported_fsw = _fsw_import_map(tree)

    # 1. Zero print() in fsw/ and missions/
    if is_fsw or is_mission:
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print":
                errors.append(f"{rel}:{node.lineno}: forbidden print() (use fsw.log)")

    # 1b. Enforce contract docstrings on fsw/ modules, public functions, and Mission/Craft methods
    #     (session_brief.py extracts these directly via AST as the single source of truth).
    if is_fsw:
        if not (ast.get_docstring(tree) or "").strip():
            errors.append(f"{rel}:1: missing module docstring (required for fsw/ session brief)")
        if path.name != "__init__.py":
            for node in tree.body:
                if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                    if not (ast.get_docstring(node) or "").strip():
                        errors.append(
                            f"{rel}:{node.lineno}: public fsw function '{node.name}()' missing docstring"
                        )
                elif isinstance(node, ast.ClassDef) and node.name in ("Mission", "Craft"):
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                            is_prop = any(
                                isinstance(d, ast.Name) and d.id == "property" for d in item.decorator_list
                            )
                            if not is_prop and not (ast.get_docstring(item) or "").strip():
                                errors.append(
                                    f"{rel}:{item.lineno}: {node.name}.{item.name}() missing docstring"
                                )

    # 2. One active vessel per mission script (no sc.active_vessel = ... in missions/)
    if is_mission:
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Attribute) and tgt.attr == "active_vessel":
                        errors.append(
                            f"{rel}:{node.lineno}: active_vessel assignment in mission (split scripts / switch manually)"
                        )

        helper_defs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
        if len(helper_defs) > MAX_MISSION_HELPERS:
            names = ", ".join(n.name for n in helper_defs)
            warnings.append(
                f"{rel}: {len(helper_defs)} top-level helper functions ({names}) — consider promoting reusable ones to fsw/"
            )

    # 3. Static Craft / fsw function signature & kRPC/MechJeb enum checks
    smart_ass_vals = krpc_enums.get("SmartASSAutopilotMode")
    time_ref_vals = krpc_enums.get("TimeReference")

    for node in ast.walk(tree):
        # 3a. Direct enum attribute access (e.g. ctx.mj.SmartASSAutopilotMode.normal_plus)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute):
            enum_cls = node.value.attr
            if enum_cls in krpc_enums and node.attr not in krpc_enums[enum_cls]:
                errors.append(
                    f"{rel}:{node.lineno}: invalid {enum_cls} member '{node.attr}' "
                    f"(not in kRPC schema)"
                )

        if not isinstance(node, ast.Call):
            continue

        # 3b. craft.<method>(...) calls
        if (
            isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "craft"
            and craft_methods
        ):
            mname = node.func.attr
            if mname not in craft_methods:
                errors.append(f"{rel}:{node.lineno}: unknown Craft method 'craft.{mname}()'")
            else:
                errors.extend(_check_call_against_sig(node, f"Craft.{mname}", craft_methods[mname], rel))
                if time_ref_vals and mname in _TIME_REF_FUNCS:
                    pos_idx = _TIME_REF_FUNCS[mname]
                    ref_node = None
                    for kw in node.keywords:
                        if kw.arg == "at":
                            ref_node = kw.value
                            break
                    if ref_node is None and pos_idx is not None and len(node.args) > pos_idx:
                        ref_node = node.args[pos_idx]
                    if isinstance(ref_node, ast.Constant) and isinstance(ref_node.value, str):
                        if ref_node.value not in time_ref_vals:
                            errors.append(
                                f"{rel}:{node.lineno}: invalid TimeReference '{ref_node.value}' in craft.{mname}()"
                            )

        # 3b-ii. mission.<method>(...) and Mission.<method>(...) calls
        elif (
            isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in ("mission", "Mission")
            and mission_methods
        ):
            mname = node.func.attr
            if mname not in mission_methods:
                errors.append(f"{rel}:{node.lineno}: unknown Mission method '{node.func.value.id}.{mname}()'")
            else:
                errors.extend(_check_call_against_sig(node, f"Mission.{mname}", mission_methods[mname], rel))

        # 3c. Direct imported fsw function calls
        elif isinstance(node.func, ast.Name) and node.func.id in imported_fsw:
            orig = imported_fsw[node.func.id]
            if orig in fsw_funcs:
                errors.extend(_check_call_against_sig(node, orig, fsw_funcs[orig], rel))

            if smart_ass_vals and orig == "set_smart_ass":
                mode_node = None
                for kw in node.keywords:
                    if kw.arg == "mode":
                        mode_node = kw.value
                        break
                if mode_node is None and len(node.args) >= 2:
                    mode_node = node.args[1]
                if isinstance(mode_node, ast.Constant) and isinstance(mode_node.value, str):
                    if mode_node.value not in smart_ass_vals:
                        errors.append(
                            f"{rel}:{node.lineno}: invalid SmartASSAutopilotMode '{mode_node.value}' in set_smart_ass()"
                        )

            if time_ref_vals and orig in _TIME_REF_FUNCS:
                ref_node = None
                for kw in node.keywords:
                    if kw.arg == "time_ref":
                        ref_node = kw.value
                        break
                if isinstance(ref_node, ast.Constant) and isinstance(ref_node.value, str):
                    if ref_node.value not in time_ref_vals:
                        errors.append(
                            f"{rel}:{node.lineno}: invalid TimeReference '{ref_node.value}' in {orig}()"
                        )

    # 4. Unused imports (skip __init__.py re-exports)
    if path.name != "__init__.py":
        used = _used_names(tree)
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    bound = alias.asname or alias.name.split(".")[0]
                    if bound not in used:
                        warnings.append(f"{rel}:{node.lineno}: unused import '{bound}'")
            elif isinstance(node, ast.ImportFrom):
                if node.module == "__future__":
                    continue
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    bound = alias.asname or alias.name
                    if bound not in used:
                        warnings.append(f"{rel}:{node.lineno}: unused import '{bound}'")

    return errors, warnings


def main() -> int:
    craft_methods, mission_methods, fsw_funcs = _load_fsw_signatures()
    krpc_enums = _load_krpc_enums()

    all_errors: list[str] = []
    all_warnings: list[str] = []
    files = _collect_files()
    for p in files:
        errs, warns = lint_file(
            p,
            craft_methods=craft_methods,
            mission_methods=mission_methods,
            fsw_funcs=fsw_funcs,
            krpc_enums=krpc_enums,
        )
        all_errors.extend(errs)
        all_warnings.extend(warns)

    for w in all_warnings:
        print(f"WARN  {w}")
    for e in all_errors:
        print(f"ERROR {e}")

    print(
        f"Linted {len(files)} file(s) "
        f"({len(craft_methods)} Craft, {len(mission_methods)} Mission, {len(fsw_funcs)} fsw funcs, {len(krpc_enums)} kRPC enums): "
        f"{len(all_errors)} error(s), {len(all_warnings)} warning(s)."
    )
    return 1 if all_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
