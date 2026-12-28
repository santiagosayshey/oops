#!/usr/bin/env python3
"""Static AST + kRPC/MechJeb schema linter for OOPS (fsw/, active missions/, tools/, mc/server/, tests/)."""

from __future__ import annotations

import ast
from dataclasses import dataclass
import importlib.util
import json
from pathlib import Path
import re
import sys
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from fsw import bodies as _fsw_bodies
except ImportError:
    _bodies_s = importlib.util.spec_from_file_location("_fsw_bodies_standalone", ROOT / "fsw" / "bodies.py")
    assert _bodies_s is not None and _bodies_s.loader is not None
    _fsw_bodies = importlib.util.module_from_spec(_bodies_s)
    sys.modules["_fsw_bodies_standalone"] = _fsw_bodies
    _bodies_s.loader.exec_module(_fsw_bodies)

try:
    from fsw import specs as _fsw_specs
except ImportError:
    _specs_s = importlib.util.spec_from_file_location("_fsw_specs_standalone", ROOT / "fsw" / "specs.py")
    assert _specs_s is not None and _specs_s.loader is not None
    _fsw_specs = importlib.util.module_from_spec(_specs_s)
    sys.modules["_fsw_specs_standalone"] = _fsw_specs
    _specs_s.loader.exec_module(_fsw_specs)

from tools import inspect_craft as _inspect_craft
from tools.missions import discover_missions as _discover_missions, is_active_mission_path as _is_active_mission_path
from tools.parts import norm_name as _norm_part_name

KRPC_SCHEMA_DIR = Path(
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/kRPC"
)
MAX_MISSION_HELPERS = 3
MAX_MISSION_LINES = 350
MAX_PROMPT_LINES = 2
MAX_PROMPT_CHARS = 220
STANDARD_RENDEZVOUS_DISTANCE_M = 100.0
_RENDEZVOUS_IGNORE_MARKER = "lint: ignore rendezvous-distance"
_PHASES_BYPASS_IGNORE_MARKER = "lint: ignore phases-bypass"
_STEP_JARGON_IGNORE_MARKER = "lint: ignore step-jargon"
_FLEET_PART_IGNORE_MARKER = "lint: ignore fleet-part"
_REENTRY_OVERRIDE_IGNORE_MARKER = "lint: ignore reentry-override"
_CROSSFEED_IGNORE_MARKER = "lint: ignore docking-crossfeed"
_PHASING_ORBIT_IGNORE_MARKER = "lint: ignore phasing-orbit"
_PRIVATE_HELPER_IGNORE_MARKER = "lint: ignore private-helper"
_PHASING_ORBIT_IGNORE_RE = re.compile(
    r"#[^\n]*" + re.escape(_PHASING_ORBIT_IGNORE_MARKER),
    re.IGNORECASE,
)

_STEP_JARGON_TOKENS = frozenset({
    "tmi",
    "tli",
    "tei",
    "loi",
    "tand",
    "fith",
    "lor",
    "iaf",
    "agl",
    "vrot",
    "vapp",
    "vtd",
    "mtow",
    "sm",
    "cm",
    "csm",
    "les",
    "ssto",
    "lko",
    "s1",
    "s2",
})

_MAGIC_REENTRY_ARGS = frozenset({
    "pe_km",
    "target_lon",
    "sm_sep_bias_deg",
    "descent_angles",
})

_FLEET_PART_LITERALS: frozenset[str] = _fsw_specs.fleet_part_literals()

_SPECS_NAMESPACE: dict[str, object] = {
    name: getattr(_fsw_specs, name)
    for name in dir(_fsw_specs)
    if not name.startswith("_")
    and (
        isinstance(getattr(_fsw_specs, name), _fsw_specs.StageSpec)
        or (
            isinstance(getattr(_fsw_specs, name), tuple)
            and getattr(_fsw_specs, name)
            and all(isinstance(x, _fsw_specs.StageSpec) for x in getattr(_fsw_specs, name))
        )
    )
}

_STAGE_SPEC_NAME_BY_ID: dict[int, str] = {
    id(getattr(_fsw_specs, name)): name
    for name in dir(_fsw_specs)
    if not name.startswith("_") and isinstance(getattr(_fsw_specs, name), _fsw_specs.StageSpec)
}

_MULTI_STAGE_BUNDLES: dict[str, tuple[str, ...]] = {
    name: tuple(_STAGE_SPEC_NAME_BY_ID.get(id(st), st.name) for st in getattr(_fsw_specs, name))
    for name in dir(_fsw_specs)
    if not name.startswith("_")
    and name != "CANONICAL_STAGES"
    and isinstance(getattr(_fsw_specs, name), tuple)
    and len(getattr(_fsw_specs, name)) >= 2
    and all(isinstance(x, _fsw_specs.StageSpec) for x in getattr(_fsw_specs, name))
}

# Functions whose `at=` / `time_ref=` string argument must match MechJeb TimeReference.
_TIME_REF_FUNCS = frozenset({
    "circularize",
    "change_apoapsis",
    "change_periapsis",
    "change_inclination",
    "match_planes",
    "resonant_orbit",
})

# kRPC/MechJeb enum classes checked on attribute access (e.g., mj.TimeReference.rel_highest_ad).
_CHECKED_ENUMS = {
    "AscentType",
    "ControlState",
    "DockingPortState",
    "ParachuteState",
    "SASMode",
    "SmartASSAutopilotMode",
    "SmartASSInterfaceMode",
    "TimeReference",
    "VesselSituation",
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
    returns_outcome: bool = False

    @property
    def all_named(self) -> frozenset[str]:
        return frozenset(self.pos_names) | self.kwonly_names


def _returns_outcome(node: ast.FunctionDef) -> bool:
    if node.returns is None:
        return False
    ret = ast.unparse(node.returns)
    return "Outcome" in ret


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
        returns_outcome=_returns_outcome(node),
    )


def _load_fsw_signatures() -> tuple[
    dict[str, FuncSig],
    dict[str, FuncSig],
    dict[str, FuncSig],
    dict[str, dict[str, FuncSig]],
]:
    """Extract (craft_methods, mission_methods, fsw_public_funcs, fsw_mod_funcs) recursively from fsw/**/*.py via AST."""
    craft_methods: dict[str, FuncSig] = {}
    mission_methods: dict[str, FuncSig] = {}
    fsw_funcs: dict[str, FuncSig] = {}
    fsw_mod_funcs: dict[str, dict[str, FuncSig]] = {}
    fsw_dir = ROOT / "fsw"
    if not fsw_dir.is_dir():
        return craft_methods, mission_methods, fsw_funcs, fsw_mod_funcs

    py_files = sorted(
        (
            p
            for p in fsw_dir.rglob("*.py")
            if p.is_file() and "__pycache__" not in p.parts and p.name != "__init__.py"
        ),
        key=lambda p: (len(p.relative_to(fsw_dir).parts), p.relative_to(fsw_dir).as_posix()),
    )
    for py in py_files:
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        except (OSError, SyntaxError):
            continue
        rel_mod = ".".join(py.relative_to(fsw_dir).with_suffix("").parts)
        mod_map: dict[str, FuncSig] = {}
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                if node.name.startswith("_"):
                    continue
                sig = _sig_from_funcdef(node, drop_self=False)
                fsw_funcs.setdefault(node.name, sig)
                mod_map[node.name] = sig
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
        fsw_mod_funcs[rel_mod] = mod_map
        if "." in rel_mod:
            fsw_mod_funcs.setdefault(py.stem, mod_map)
    return craft_methods, mission_methods, fsw_funcs, fsw_mod_funcs


def _load_fleet_signatures() -> dict[str, dict[str, FuncSig]]:
    """Index public classes and their public methods in fsw/fleet/*.py via AST."""
    fleet_classes: dict[str, dict[str, FuncSig]] = {}
    fleet_dir = ROOT / "fsw" / "fleet"
    if not fleet_dir.is_dir():
        return fleet_classes
    for py in sorted(fleet_dir.rglob("*.py")):
        if not py.is_file() or "__pycache__" in py.parts or py.name == "__init__.py":
            continue
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        except (OSError, SyntaxError):
            continue
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                methods: dict[str, FuncSig] = {}
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                        dec_names = {
                            dec.id for dec in item.decorator_list if isinstance(dec, ast.Name)
                        }
                        if "property" in dec_names:
                            continue
                        methods[item.name] = _sig_from_funcdef(
                            item, drop_self=("staticmethod" not in dec_names)
                        )
                fleet_classes[node.name] = methods
    return fleet_classes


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
        services = data if isinstance(data, list) else list(data.values())
        for svc_data in services:
            if not isinstance(svc_data, dict):
                continue
            raw_enums = svc_data.get("enumerations") or {}
            enum_items = (
                [(e["name"], e) for e in raw_enums if isinstance(e, dict) and "name" in e]
                if isinstance(raw_enums, list)
                else list(raw_enums.items())
            )
            for ename, edata in enum_items:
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


def _extract_arg_node(call: ast.Call, sig: FuncSig, param_name: str) -> ast.expr | None:
    for kw in call.keywords:
        if kw.arg == param_name:
            return kw.value
    if param_name in sig.pos_names:
        idx = sig.pos_names.index(param_name)
        if len(call.args) > idx:
            return call.args[idx]
    return None


def _check_fsw_enum_args(
    call: ast.Call,
    fn_name: str,
    label: str,
    sig: FuncSig,
    *,
    time_ref_param: str,
    smart_ass_vals: frozenset[str] | None,
    time_ref_vals: frozenset[str] | None,
    rel: Path,
) -> list[str]:
    errs: list[str] = []
    if smart_ass_vals and fn_name == "set_smart_ass":
        mode_node = _extract_arg_node(call, sig, "mode")
        if isinstance(mode_node, ast.Constant) and isinstance(mode_node.value, str):
            if mode_node.value not in smart_ass_vals:
                errs.append(
                    f"{rel}:{call.lineno}: invalid SmartASSAutopilotMode '{mode_node.value}' in {label}()"
                )
    if time_ref_vals and fn_name in _TIME_REF_FUNCS:
        ref_node = _extract_arg_node(call, sig, time_ref_param)
        if isinstance(ref_node, ast.Constant) and isinstance(ref_node.value, str):
            if ref_node.value not in time_ref_vals:
                errs.append(
                    f"{rel}:{call.lineno}: invalid TimeReference '{ref_node.value}' in {label}()"
                )
    return errs


def _collect_files() -> list[Path]:
    files: list[Path] = []
    for folder in ("fsw", "missions", "tools", "mc/server", "tests"):
        d = ROOT / folder
        if not d.exists():
            continue
        if folder == "fsw":
            files.extend(
                sorted(
                    p for p in d.rglob("*.py")
                    if p.is_file() and "__pycache__" not in p.parts
                )
            )
        elif folder == "missions":
            files.extend(
                entry.path
                for entry in _discover_missions(d, root=ROOT)
                if not entry.archived
            )
        else:
            files.extend(sorted(p for p in d.glob("*.py") if p.is_file()))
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


def _fsw_import_maps(
    tree: ast.Module,
    fsw_mod_funcs: dict[str, dict[str, FuncSig]],
    *,
    is_fsw: bool = False,
) -> tuple[dict[str, tuple[str | None, str]], dict[str, str]]:
    """Return (func_map, mod_map) for names imported from `fsw`."""
    func_map: dict[str, tuple[str | None, str]] = {}
    mod_map: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            is_fsw_abs = mod == "fsw" or mod.startswith("fsw.")
            is_fsw_rel = is_fsw and node.level >= 1
            if not (is_fsw_abs or is_fsw_rel):
                continue
            submod: str | None = None
            if mod.startswith("fsw."):
                submod = mod.split(".", 1)[1]
            elif is_fsw_rel and mod:
                submod = mod
            for alias in node.names:
                if alias.name == "*":
                    continue
                bound = alias.asname or alias.name
                candidate_submod = f"{submod}.{alias.name}" if submod else alias.name
                if (mod == "fsw" or (is_fsw_rel and mod == "")) and alias.name in fsw_mod_funcs:
                    mod_map[bound] = alias.name
                elif candidate_submod in fsw_mod_funcs:
                    mod_map[bound] = candidate_submod
                else:
                    func_map[bound] = (submod, alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("fsw."):
                    sub = alias.name.split(".", 1)[1]
                    if sub in fsw_mod_funcs and alias.asname:
                        mod_map[alias.asname] = sub
    return func_map, mod_map


def _measure_prompt_expr(expr: ast.expr) -> tuple[int, int] | None:
    """Return conservative static (newline_count, char_length) for a string-like AST expr, or None."""
    if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
        return expr.value.count("\n"), len(expr.value)
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        left = _measure_prompt_expr(expr.left)
        right = _measure_prompt_expr(expr.right)
        if left is None and right is None:
            return None
        ln, lc = left or (0, 0)
        rn, rc = right or (0, 0)
        return ln + rn, lc + rc
    if isinstance(expr, ast.JoinedStr):
        nl = 0
        ch = 0
        any_str = False
        for v in expr.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                nl += v.value.count("\n")
                ch += len(v.value)
                any_str = True
        return (nl, ch) if any_str else None
    if (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Attribute)
        and expr.func.attr == "join"
        and isinstance(expr.func.value, ast.Constant)
        and isinstance(expr.func.value.value, str)
        and len(expr.args) == 1
        and isinstance(expr.args[0], (ast.List, ast.Tuple))
    ):
        sep = expr.func.value.value
        valid = [m for elt in expr.args[0].elts if (m := _measure_prompt_expr(elt)) is not None]
        if not valid:
            return None
        n_sep = max(0, len(expr.args[0].elts) - 1)
        nl = sum(it[0] for it in valid) + n_sep * sep.count("\n")
        ch = sum(it[1] for it in valid) + n_sep * len(sep)
        return nl, ch
    return None


def _iter_assign_targets(node: ast.AST):
    if isinstance(node, ast.Assign):
        yield from node.targets
    elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
        yield node.target


def _docstring_node_ids(tree: ast.AST) -> set[int]:
    """Return AST node ids of module, class, and function docstring literals."""
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                ids.add(id(node.body[0].value))
    return ids


def _is_explicit_literal(expr: ast.expr) -> bool:
    """Return True if `expr` is a concrete non-None scalar or tuple/list of scalar literals."""
    if isinstance(expr, ast.Constant):
        return expr.value is not None
    if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, (ast.UAdd, ast.USub)):
        return _is_explicit_literal(expr.operand)
    if isinstance(expr, (ast.Tuple, ast.List)):
        return bool(expr.elts) and all(_is_explicit_literal(elt) for elt in expr.elts)
    return False


def _literal_value(expr: ast.expr) -> tuple[bool, object]:
    """Safely evaluate a static constant/tuple/number literal AST expression."""
    try:
        return True, ast.literal_eval(expr)
    except Exception:
        return False, None


def _ann_class_name(ann: ast.expr | None) -> str | None:
    if isinstance(ann, ast.Name):
        return ann.id
    if isinstance(ann, ast.Attribute):
        return ann.attr
    if isinstance(ann, ast.Constant) and isinstance(ann.value, str):
        return ann.value.split(".")[-1].strip()
    return None


def _collect_fleet_vars(
    tree: ast.AST,
    fleet_class_methods: dict[str, dict[str, FuncSig]],
) -> dict[str, str]:
    """Map local variable / parameter names bound to `fsw/fleet/` class instances."""
    fleet_vars: dict[str, str] = {}
    if not fleet_class_methods:
        return fleet_vars
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            callee = (
                node.value.func.id
                if isinstance(node.value.func, ast.Name)
                else (node.value.func.attr if isinstance(node.value.func, ast.Attribute) else None)
            )
            if callee in fleet_class_methods:
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        fleet_vars[tgt.id] = callee
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            cls_name = _ann_class_name(node.annotation)
            if cls_name in fleet_class_methods:
                fleet_vars[node.target.id] = cls_name
            elif isinstance(node.value, ast.Call):
                callee = (
                    node.value.func.id
                    if isinstance(node.value.func, ast.Name)
                    else (node.value.func.attr if isinstance(node.value.func, ast.Attribute) else None)
                )
                if callee in fleet_class_methods:
                    fleet_vars[node.target.id] = callee
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
                cls_name = _ann_class_name(arg.annotation)
                if cls_name in fleet_class_methods:
                    fleet_vars[arg.arg] = cls_name
    return fleet_vars


def _resolve_stage_expr(
    expr: ast.expr,
    spec_env: dict[str, object],
) -> list[_fsw_specs.StageSpec]:
    """Resolve an AST expression referencing fsw.specs StageSpec(s) or tuples (including `*TUPLE`)."""
    if isinstance(expr, ast.Name):
        val = spec_env.get(expr.id)
        if isinstance(val, _fsw_specs.StageSpec):
            return [val]
        if isinstance(val, tuple):
            return [x for x in val if isinstance(x, _fsw_specs.StageSpec)]
        return []
    if isinstance(expr, ast.Attribute):
        val = _SPECS_NAMESPACE.get(expr.attr)
        if isinstance(val, _fsw_specs.StageSpec):
            return [val]
        if isinstance(val, tuple):
            return [x for x in val if isinstance(x, _fsw_specs.StageSpec)]
        return []
    if isinstance(expr, ast.Starred):
        return _resolve_stage_expr(expr.value, spec_env)
    if isinstance(expr, (ast.Tuple, ast.List)):
        out: list[_fsw_specs.StageSpec] = []
        for elt in expr.elts:
            out.extend(_resolve_stage_expr(elt, spec_env))
        return out
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        return _resolve_stage_expr(expr.left, spec_env) + _resolve_stage_expr(expr.right, spec_env)
    return []


def _build_mission_spec_env(tree: ast.Module) -> tuple[dict[str, object], dict[str, str]]:
    """Build local spec & string constant lookup tables from imports and top-level assignments."""
    spec_env: dict[str, object] = dict(_SPECS_NAMESPACE)
    str_consts: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module in ("fsw", "fsw.specs"):
            for alias in node.names:
                if alias.name in _SPECS_NAMESPACE:
                    spec_env[alias.asname or alias.name] = _SPECS_NAMESPACE[alias.name]
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            var = node.targets[0].id
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                str_consts[var] = node.value.value
            else:
                resolved = _resolve_stage_expr(node.value, spec_env)
                if resolved:
                    spec_env[var] = tuple(resolved)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            var = node.target.id
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                str_consts[var] = node.value.value
            else:
                resolved = _resolve_stage_expr(node.value, spec_env)
                if resolved:
                    spec_env[var] = tuple(resolved)
    return spec_env, str_consts


def _extract_mission_contracts(
    tree: ast.Module,
) -> list[tuple[ast.Call, _fsw_specs.MissionContract]]:
    """Extract statically declared `MissionContract(...)` instances from a mission AST."""
    spec_env, str_consts = _build_mission_spec_env(tree)
    contracts: list[tuple[ast.Call, _fsw_specs.MissionContract]] = []
    field_order = (
        "craft",
        "stages",
        "crew",
        "body",
        "extra_lv_dv_ms",
        "allow_orbital_s1",
        "require_suborbital_s1",
    )
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        is_mc = (
            (isinstance(node.func, ast.Name) and node.func.id == "MissionContract")
            or (isinstance(node.func, ast.Attribute) and node.func.attr == "MissionContract")
        )
        if not is_mc:
            continue

        bound: dict[str, ast.expr] = {}
        for idx, arg in enumerate(node.args):
            if idx < len(field_order):
                bound[field_order[idx]] = arg
        for kw in node.keywords:
            if kw.arg is not None:
                bound[kw.arg] = kw.value

        craft_expr = bound.get("craft")
        craft_ref: str | None = None
        if isinstance(craft_expr, ast.Constant) and isinstance(craft_expr.value, str):
            craft_ref = craft_expr.value
        elif isinstance(craft_expr, ast.Name) and craft_expr.id in str_consts:
            craft_ref = str_consts[craft_expr.id]
        if not craft_ref:
            continue

        stages_expr = bound.get("stages")
        stages = tuple(_resolve_stage_expr(stages_expr, spec_env)) if stages_expr is not None else ()

        crew = (0, 0)
        if "crew" in bound:
            ok_c, val_c = _literal_value(bound["crew"])
            if ok_c and isinstance(val_c, (tuple, list)) and len(val_c) == 2:
                crew = (int(val_c[0]), int(val_c[1]))

        body = "Kerbin"
        if "body" in bound:
            body_expr = bound["body"]
            ok_b, val_b = _literal_value(body_expr)
            if ok_b and isinstance(val_b, str):
                body = val_b
            elif isinstance(body_expr, ast.Name) and body_expr.id in str_consts:
                body = str_consts[body_expr.id]

        extra_lv_dv_ms = 0.0
        if "extra_lv_dv_ms" in bound:
            ok_dv, val_dv = _literal_value(bound["extra_lv_dv_ms"])
            if ok_dv and isinstance(val_dv, (int, float)) and not isinstance(val_dv, bool):
                extra_lv_dv_ms = float(val_dv)

        allow_orbital_s1 = False
        if "allow_orbital_s1" in bound:
            ok_ao, val_ao = _literal_value(bound["allow_orbital_s1"])
            if ok_ao and isinstance(val_ao, bool):
                allow_orbital_s1 = val_ao

        require_suborbital_s1 = True
        if "require_suborbital_s1" in bound:
            ok_rs, val_rs = _literal_value(bound["require_suborbital_s1"])
            if ok_rs and isinstance(val_rs, bool):
                require_suborbital_s1 = val_rs

        contracts.append(
            (
                node,
                _fsw_specs.MissionContract(
                    craft=craft_ref,
                    stages=stages,
                    crew=crew,
                    body=body,
                    extra_lv_dv_ms=extra_lv_dv_ms,
                    allow_orbital_s1=allow_orbital_s1,
                    require_suborbital_s1=require_suborbital_s1,
                ),
            )
        )
    return contracts


def _extract_module_numeric_consts(tree: ast.Module) -> dict[str, tuple[float, int]]:
    """Extract top-level numeric literal assignments as `{name: (value, lineno)}`."""
    consts: dict[str, tuple[float, int]] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            ok, val = _literal_value(node.value)
            if ok and isinstance(val, (int, float)) and not isinstance(val, bool):
                consts[node.targets[0].id] = (float(val), node.lineno)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            ok, val = _literal_value(node.value)
            if ok and isinstance(val, (int, float)) and not isinstance(val, bool):
                consts[node.target.id] = (float(val), node.lineno)
    return consts


def _is_phases_liftoff_call(
    node: ast.Call,
    imported_fsw: dict[str, tuple[str | None, str]],
    imported_fsw_mods: dict[str, str],
) -> bool:
    """Return True if `node` invokes `phases.liftoff(...)`."""
    fn = node.func
    if isinstance(fn, ast.Attribute) and fn.attr == "liftoff":
        if isinstance(fn.value, ast.Name) and (
            fn.value.id == "phases" or imported_fsw_mods.get(fn.value.id) == "phases"
        ):
            return True
        if (
            isinstance(fn.value, ast.Attribute)
            and isinstance(fn.value.value, ast.Name)
            and fn.value.value.id == "fsw"
            and fn.value.attr == "phases"
        ):
            return True
    elif isinstance(fn, ast.Name) and fn.id in imported_fsw:
        return imported_fsw[fn.id][1] == "liftoff"
    return False


def _is_launch_call(
    node: ast.Call,
    imported_fsw: dict[str, tuple[str | None, str]],
    imported_fsw_mods: dict[str, str],
) -> bool:
    """Return True if `node` invokes a launch/liftoff orbit-insertion call."""
    if _is_phases_liftoff_call(node, imported_fsw, imported_fsw_mods):
        return True
    fn = node.func
    if isinstance(fn, ast.Attribute):
        return fn.attr in (
            "to_orbit",
            "launch_to_orbit",
            "ssto_to_orbit",
            "liftoff_to_orbit",
            "airless_liftoff_to_orbit",
        )
    if isinstance(fn, ast.Name) and fn.id in imported_fsw:
        return imported_fsw[fn.id][1] in (
            "launch_to_orbit",
            "ssto_to_orbit",
            "liftoff_to_orbit",
            "airless_liftoff_to_orbit",
        )
    return False


def _launch_call_alt_expr(node: ast.Call) -> ast.expr | None:
    """Extract the target-altitude AST expression passed to a launch/liftoff call, if any."""
    for kw in node.keywords:
        if kw.arg in ("alt_km", "target_alt_km"):
            return kw.value
    fn = node.func
    callee = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
    if callee in ("launch_to_orbit", "liftoff_to_orbit"):
        if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id == "craft":
            if node.args:
                return node.args[0]
        elif len(node.args) >= 2 and isinstance(node.args[1], ast.Call):
            for kw in node.args[1].keywords:
                if kw.arg == "alt_km":
                    return kw.value
    elif callee == "airless_liftoff_to_orbit" and len(node.args) >= 2:
        return node.args[1]
    return None


def _liftoff_body_literal(node: ast.Call) -> str | None:
    """Extract a string-literal launch body from a `phases.liftoff(craft, '<Body>', ...)` call."""
    body_expr: ast.expr | None = None
    for kw in node.keywords:
        if kw.arg == "body":
            body_expr = kw.value
            break
    if body_expr is None and len(node.args) >= 2:
        body_expr = node.args[1]
    if body_expr is None:
        return None
    ok, val = _literal_value(body_expr)
    if ok and isinstance(val, str) and val.strip():
        return val
    return None


def _is_rendezvous_call(
    node: ast.Call,
    imported_fsw: dict[str, tuple[str | None, str]],
) -> bool:
    """Return True if `node` invokes a rendezvous call."""
    fn = node.func
    if isinstance(fn, ast.Attribute):
        return fn.attr in ("rendezvous", "rendezvous_with_target")
    if isinstance(fn, ast.Name):
        if fn.id == "rendezvous_with_target":
            return True
        if fn.id in imported_fsw:
            return imported_fsw[fn.id][1] in ("rendezvous", "rendezvous_with_target")
    return False


def _check_phasing_orbit(
    tree: ast.Module,
    *,
    src: str,
    rel: Path,
    contracts: list[tuple[ast.Call, _fsw_specs.MissionContract]],
    imported_fsw: dict[str, tuple[str | None, str]],
    imported_fsw_mods: dict[str, str],
) -> list[str]:
    """Enforce MechJeb's SMA/25 phasing-orbit margin on launch+rendezvous missions."""
    launch_calls: list[ast.Call] = []
    rdv_lineno: int | None = None
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if _is_launch_call(node, imported_fsw, imported_fsw_mods):
            launch_calls.append(node)
        if rdv_lineno is None and _is_rendezvous_call(node, imported_fsw):
            rdv_lineno = node.lineno

    if not (launch_calls and rdv_lineno is not None):
        return []
    if _PHASING_ORBIT_IGNORE_RE.search(src):
        return []

    num_consts = _extract_module_numeric_consts(tree)
    missing = [name for name in ("TARGET_ALT_KM", "PHASING_ALT_KM") if name not in num_consts]
    if missing:
        names_s = ", ".join(missing)
        return [
            f"{rel}:{rdv_lineno}: launch+rendezvous mission missing module-level numeric constant(s) "
            f"{names_s} — declare both to verify MechJeb SMA/25 phasing-orbit margin "
            f"(or add '# {_PHASING_ORBIT_IGNORE_MARKER}')"
        ]

    target_alt_km, _ = num_consts["TARGET_ALT_KM"]
    phasing_alt_km, phasing_lineno = num_consts["PHASING_ALT_KM"]
    errs: list[str] = []

    for lcall in launch_calls:
        alt_expr = _launch_call_alt_expr(lcall)
        if alt_expr is None:
            errs.append(
                f"{rel}:{lcall.lineno}: launch call omits alt_km — pass alt_km=PHASING_ALT_KM "
                f"({phasing_alt_km:g}) so phasing altitude matches the checked constant "
                f"(or add '# {_PHASING_ORBIT_IGNORE_MARKER}')"
            )
            continue
        if isinstance(alt_expr, ast.Name) and alt_expr.id == "PHASING_ALT_KM":
            continue
        ok_alt, val_alt = _literal_value(alt_expr)
        if ok_alt and isinstance(val_alt, (int, float)) and not isinstance(val_alt, bool):
            if abs(float(val_alt) - phasing_alt_km) <= 1e-9:
                continue
            errs.append(
                f"{rel}:{lcall.lineno}: launch call passes alt_km={float(val_alt):g}, which does not "
                f"match PHASING_ALT_KM={phasing_alt_km:g} (or add '# {_PHASING_ORBIT_IGNORE_MARKER}')"
            )
        else:
            errs.append(
                f"{rel}:{lcall.lineno}: launch call alt_km ({ast.unparse(alt_expr)}) must pass "
                f"PHASING_ALT_KM ({phasing_alt_km:g}) or an equal numeric literal "
                f"(or add '# {_PHASING_ORBIT_IGNORE_MARKER}')"
            )

    liftoff_body: str | None = None
    for lcall in launch_calls:
        if _is_phases_liftoff_call(lcall, imported_fsw, imported_fsw_mods):
            liftoff_body = _liftoff_body_literal(lcall)
            if liftoff_body is not None:
                break

    launch_body = liftoff_body or (contracts[0][1].body if contracts else "Kerbin")
    spec = _fsw_bodies.body_spec(launch_body)
    if spec is None or spec.radius_m <= 0.0:
        errs.append(
            f"{rel}:{phasing_lineno}: unknown launch body '{launch_body}' for phasing-orbit check"
        )
        return errs

    body_radius_km = spec.radius_m / 1000.0
    threshold_km = (body_radius_km + target_alt_km) / 25.0
    gap_km = abs(target_alt_km - phasing_alt_km)
    if gap_km <= threshold_km + 1e-9:
        errs.append(
            f"{rel}:{phasing_lineno}: phasing-orbit gap |{target_alt_km:g} - {phasing_alt_km:g}| = "
            f"{gap_km:.1f} km <= MechJeb SMA/25 false-intercept threshold ({threshold_km:.1f} km at "
            f"{spec.name} {target_alt_km:g} km orbit) — widen gap beyond {threshold_km:.1f} km "
            f"(or add '# {_PHASING_ORBIT_IGNORE_MARKER}')"
        )
    return errs


def _find_stage_burn_num(
    snapshot: _inspect_craft.CraftSnapshot,
    stage_spec: _fsw_specs.StageSpec,
) -> int | None:
    """Resolve the KSP burn stage index of `stage_spec` in `snapshot` (parent-aware for shared engines)."""
    burn_stage_set = {int(r["stage"]) for r in snapshot.burn_rows}
    if stage_spec.engine_part is not None:
        by_uid = {p["uid"]: p for p in snapshot.parts}
        parent_of: dict[str, str] = {}
        for p in snapshot.parts:
            for ch in p["links"]:
                if ch in by_uid:
                    parent_of[ch] = p["uid"]

        eng_needle = _norm_part_name(stage_spec.engine_part)
        matching = [
            p
            for p in snapshot.parts
            if (p["base"] == stage_spec.engine_part or p["key"] == eng_needle) and int(p["istg"]) >= 0
        ]
        if stage_spec.engine_parent is not None and matching:
            par_needle = _norm_part_name(stage_spec.engine_parent)
            parent_filtered = [
                p
                for p in matching
                if p["uid"] in parent_of
                and (
                    by_uid[parent_of[p["uid"]]]["base"] == stage_spec.engine_parent
                    or by_uid[parent_of[p["uid"]]]["key"] == par_needle
                )
            ]
            if parent_filtered:
                matching = parent_filtered
        stgs = {int(p["istg"]) for p in matching}
        if burn_stage_set and (stgs & burn_stage_set):
            stgs &= burn_stage_set
        if stgs:
            return min(stgs)

    if stage_spec.interstage_decoupler is not None:
        dec_stgs = snapshot.stages_for_part(stage_spec.interstage_decoupler)
        if dec_stgs:
            return min(dec_stgs)
    return None


def _validate_mission_contract(
    call_node: ast.Call,
    contract: _fsw_specs.MissionContract,
    *,
    rel: Path,
    src_lines: list[str],
    craft_catalog: dict[str, dict] | None,
    craft_resolver: Callable[[str], Path | None] | None,
) -> list[str]:
    """Validate a mission's `MissionContract` statically against its saved `.craft` file."""
    errs: list[str] = []
    lineno = call_node.lineno
    end_line = getattr(call_node, "end_lineno", lineno) or lineno
    call_text = "\n".join(src_lines[lineno - 1 : end_line]).lower()

    if craft_resolver is not None:
        catalog = craft_catalog
        if catalog is None:
            return errs
        craft_path = craft_resolver(contract.craft)
        if craft_path is None or not craft_path.is_file():
            errs.append(f"{rel}:{lineno}: MissionContract craft '{contract.craft}' not found")
            return errs
    else:
        direct_candidate = Path(contract.craft)
        ksp_present = _inspect_craft.VAB_DIR.is_dir() or _inspect_craft.SPH_DIR.is_dir()
        catalog = (
            craft_catalog
            if craft_catalog is not None
            else _inspect_craft._load_catalog_optional()
        )
        if catalog is None:
            return errs
        if not ksp_present and not direct_candidate.is_file():
            return errs
        craft_path = _inspect_craft.resolve_craft_path(contract.craft)
        if craft_path is None:
            errs.append(f"{rel}:{lineno}: MissionContract craft '{contract.craft}' not found")
            return errs

    try:
        snapshot = _inspect_craft.analyze_craft(craft_path, body=contract.body, catalog=catalog)
    except Exception as exc:
        errs.append(f"{rel}:{lineno}: MissionContract failed analyzing '{contract.craft}': {exc}")
        return errs

    # 1. Zero craft blockers.
    for blocker in snapshot.blockers:
        errs.append(f"{rel}:{lineno}: MissionContract '{contract.craft}' craft blocker: {blocker}")

    # 2. Required stage parts presence (allowing fallback_probe_part when control_part absent).
    for st in contract.stages:
        reported: set[str] = set()
        if st.control_part is not None and not snapshot.has_part(st.control_part):
            if not (st.fallback_probe_part is not None and snapshot.has_part(st.fallback_probe_part)):
                errs.append(
                    f"{rel}:{lineno}: MissionContract '{contract.craft}' missing control part "
                    f"'{st.control_part}' for stage '{st.name}'"
                )
                reported.add(st.control_part)
        for role, part_name in (
            ("engine", st.engine_part),
            ("interstage decoupler", st.interstage_decoupler),
        ):
            if part_name is not None and part_name not in reported and not snapshot.has_part(part_name):
                errs.append(
                    f"{rel}:{lineno}: MissionContract '{contract.craft}' missing {role} part "
                    f"'{part_name}' for stage '{st.name}'"
                )
                reported.add(part_name)
        for ident in st.identity_parts():
            if ident in reported:
                continue
            if st.control_part is not None and ident in (st.control_part, st.fallback_probe_part):
                continue
            if not snapshot.has_part(ident):
                errs.append(
                    f"{rel}:{lineno}: MissionContract '{contract.craft}' missing identity part "
                    f"'{ident}' for stage '{st.name}'"
                )
                reported.add(ident)

    # 3. Launch vehicle payload cap and LV total Vac dV.
    lv = contract.launch_stage
    if lv is not None and lv.launch is not None:
        lv_stages = contract.lv_stages
        if lv.is_ssto:
            if contract.payload_stages:
                pay_t = contract.expected_payload_wet_mass_t
                if pay_t > lv.launch.max_payload_t:
                    errs.append(
                        f"{rel}:{lineno}: MissionContract '{contract.craft}' payload mass {pay_t:.2f} t "
                        f"exceeds {lv.name} max_payload_t ({lv.launch.max_payload_t:.1f} t)"
                    )
        else:
            s2_spec = lv_stages[-1] if len(lv_stages) >= 2 else None
            s2_stage_num = _find_stage_burn_num(snapshot, s2_spec) if s2_spec is not None else None

            payload_mass = (
                snapshot.payload_mass_above_stage(s2_stage_num) if s2_stage_num is not None else None
            )
            if payload_mass is None:
                payload_mass = contract.expected_payload_wet_mass_t
            if payload_mass > lv.launch.max_payload_t:
                errs.append(
                    f"{rel}:{lineno}: MissionContract '{contract.craft}' payload mass {payload_mass:.2f} t "
                    f"exceeds {lv.name} max_payload_t ({lv.launch.max_payload_t:.1f} t)"
                )

            if s2_stage_num is not None:
                lv_dv_vac = snapshot.stage_dv_sum(s2_stage_num)
            else:
                lv_dv_vac = snapshot.total_dv_vac

            min_lv_dv = lv.launch.min_lko_dv_ms + contract.extra_lv_dv_ms
            if lv_dv_vac < min_lv_dv:
                errs.append(
                    f"{rel}:{lineno}: MissionContract '{contract.craft}' LV total Vac dV ({lv_dv_vac:.0f} m/s) "
                    f"< required {min_lv_dv:.0f} m/s ({lv.launch.min_lko_dv_ms:.0f} + {contract.extra_lv_dv_ms:.0f} extra)"
                )

    # 4. Docking crossfeed guard.
    forbids_crossfeed = any(
        st.docking is not None and not st.docking.allow_crossfeed for st in contract.stages
    )
    if snapshot.crossfeed_ports and forbids_crossfeed and _CROSSFEED_IGNORE_MARKER not in call_text:
        errs.append(
            f"{rel}:{lineno}: MissionContract '{contract.craft}' has docking port crossfeed ENABLED "
            f"({', '.join(snapshot.crossfeed_ports)}) — disable crossfeed in VAB PAW "
            f"(or add '# {_CROSSFEED_IGNORE_MARKER}')"
        )

    # 5. Hardware-capability bijection.
    for st in contract.stages:
        if (st.les_part is not None or st.les_alt_km is not None) and not snapshot.has_les:
            errs.append(
                f"{rel}:{lineno}: stage '{st.name}' declares LES but '{contract.craft}' has no LaunchEscapeSystem"
            )
        if st.reentry is not None and st.reentry.heat_shield_part is not None and not snapshot.has_heatshield:
            errs.append(
                f"{rel}:{lineno}: stage '{st.name}' declares heat shield '{st.reentry.heat_shield_part}' "
                f"but '{contract.craft}' has no heat shield"
            )
        if st.docking is not None and st.docking.has_rcs and not snapshot.has_rcs:
            errs.append(
                f"{rel}:{lineno}: stage '{st.name}' declares docking RCS (has_rcs=True) "
                f"but '{contract.craft}' has no RCS thrusters"
            )
        if (
            st.reentry is not None
            and st.reentry.science_box_count >= 2
            and snapshot.science_box_count < st.reentry.science_box_count
        ):
            errs.append(
                f"{rel}:{lineno}: stage '{st.name}' requires >= {st.reentry.science_box_count} ScienceBox parts, "
                f"found {snapshot.science_box_count} in '{contract.craft}'"
            )
        if st.science is not None:
            if st.science.science_boxes > 0:
                box_norms = {_norm_part_name(bp) for bp in st.science.box_parts if bp}
                found_boxes = sum(
                    1
                    for p in snapshot.parts
                    if p["base"] in st.science.box_parts or p["key"] in box_norms
                )
                if found_boxes < st.science.science_boxes:
                    errs.append(
                        f"{rel}:{lineno}: stage '{st.name}' ScienceCapable requires >= {st.science.science_boxes} "
                        f"ScienceBox part(s), found {found_boxes} in '{contract.craft}'"
                    )
            for bay_part in st.science.bay_parts:
                if bay_part and not snapshot.has_part(bay_part):
                    errs.append(
                        f"{rel}:{lineno}: stage '{st.name}' ScienceCapable declares bay part '{bay_part}' "
                        f"missing in '{contract.craft}'"
                    )

    return errs


def _resolve_contract_snapshot(
    contract: _fsw_specs.MissionContract,
    *,
    craft_catalog: dict[str, dict] | None,
    craft_resolver: Callable[[str], Path | None] | None,
) -> _inspect_craft.CraftSnapshot | None:
    """Resolve and analyze `contract.craft` if available locally; returns None when unavailable."""
    if craft_resolver is not None:
        if craft_catalog is None:
            return None
        craft_path = craft_resolver(contract.craft)
        if craft_path is None or not craft_path.is_file():
            return None
        catalog = craft_catalog
    else:
        direct_candidate = Path(contract.craft)
        ksp_present = _inspect_craft.VAB_DIR.is_dir() or _inspect_craft.SPH_DIR.is_dir()
        catalog = (
            craft_catalog
            if craft_catalog is not None
            else _inspect_craft._load_catalog_optional()
        )
        if catalog is None or (not ksp_present and not direct_candidate.is_file()):
            return None
        craft_path = _inspect_craft.resolve_craft_path(contract.craft)
        if craft_path is None:
            return None
    try:
        return _inspect_craft.analyze_craft(craft_path, body=contract.body, catalog=catalog)
    except Exception:
        return None


def _check_science_copies_rule(
    tree: ast.Module,
    *,
    rel: Path,
    contracts: list[tuple[ast.Call, _fsw_specs.MissionContract]],
    craft_catalog: dict[str, dict] | None,
    craft_resolver: Callable[[str], Path | None] | None,
) -> list[str]:
    """Hard-error if an active mission calls do_science/run_science/sweep_orbital_science with copies>=2 on a craft with <2 ScienceBoxes."""
    science_fns = frozenset({"do_science", "run_science", "sweep_orbital_science"})
    copies_calls: list[tuple[int, str, int]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        callee: str | None = None
        if isinstance(fn, ast.Attribute) and fn.attr in science_fns:
            callee = f"{ast.unparse(fn.value)}.{fn.attr}"
        elif isinstance(fn, ast.Name) and fn.id in science_fns:
            callee = fn.id
        if callee is None:
            continue
        for kw in node.keywords:
            if kw.arg == "copies":
                ok, val = _literal_value(kw.value)
                if ok and isinstance(val, int) and not isinstance(val, bool) and val >= 2:
                    copies_calls.append((node.lineno, callee, val))
                break

    if not copies_calls or not contracts:
        return []

    errs: list[str] = []
    for _, contract in contracts:
        snapshot = _resolve_contract_snapshot(
            contract,
            craft_catalog=craft_catalog,
            craft_resolver=craft_resolver,
        )
        if snapshot is None:
            continue
        for lineno, callee, copies_val in copies_calls:
            if snapshot.science_box_count < copies_val:
                errs.append(
                    f"{rel}:{lineno}: {callee}(copies={copies_val}) requires >= {copies_val} ScienceBox parts, "
                    f"found {snapshot.science_box_count} in '{contract.craft}'"
                )
    return errs


def _has_lint_ignore(node_text: str, marker: str) -> bool:
    """Return True if `node_text` suppresses `marker` (exact or comma-separated after `lint: ignore`)."""
    lower = node_text.lower()
    if marker in lower:
        return True
    rule = marker.removeprefix("lint: ignore").strip()
    if not rule:
        return False
    for match in re.finditer(r"lint:\s*ignore\s+([^\n#]+)", lower):
        tokens = [tok.strip() for tok in re.split(r"[,\s]+", match.group(1)) if tok.strip()]
        if rule in tokens:
            return True
    return False


def _lint_rendezvous_call(
    node: ast.Call,
    *,
    rel: Path,
    node_text: str,
    craft_methods: dict[str, FuncSig],
    fsw_funcs: dict[str, FuncSig],
    fsw_mod_funcs: dict[str, dict[str, FuncSig]],
    imported_fsw: dict[str, tuple[str | None, str]],
    imported_fsw_mods: dict[str, str],
    fleet_vars: dict[str, str],
    fleet_class_methods: dict[str, dict[str, FuncSig]],
) -> list[str]:
    """Check rule 2f (standard 100 m rendezvous distance) and phases.rendezvous bypasses."""
    errs: list[str] = []
    rdv_param: str | None = None
    rdv_sig: FuncSig | None = None
    rdv_label: str | None = None
    is_phases_bypass = False

    if isinstance(node.func, ast.Attribute):
        attr = node.func.attr
        if attr == "rendezvous":
            is_phases_mod = (
                (
                    isinstance(node.func.value, ast.Name)
                    and (
                        imported_fsw_mods.get(node.func.value.id) == "phases"
                        or node.func.value.id == "phases"
                    )
                )
                or (
                    isinstance(node.func.value, ast.Attribute)
                    and isinstance(node.func.value.value, ast.Name)
                    and node.func.value.value.id == "fsw"
                    and node.func.value.attr == "phases"
                )
            )
            if is_phases_mod:
                rdv_param = "distance_m"
                rdv_sig = fsw_mod_funcs.get("phases", {}).get("rendezvous")
                rdv_label = "phases.rendezvous"
            elif isinstance(node.func.value, ast.Name) and node.func.value.id == "craft":
                rdv_param = "distance_m"
                rdv_sig = craft_methods.get("rendezvous")
                rdv_label = "craft.rendezvous"
                is_phases_bypass = True
            else:
                obj_name = (
                    node.func.value.id
                    if isinstance(node.func.value, ast.Name)
                    else ast.unparse(node.func.value)
                )
                rdv_param = "distance_m"
                cls_name = fleet_vars.get(obj_name) if isinstance(node.func.value, ast.Name) else None
                rdv_sig = fleet_class_methods.get(cls_name, {}).get("rendezvous") if cls_name else None
                rdv_label = f"{obj_name}.rendezvous"
                is_phases_bypass = True
        elif attr == "rendezvous_with_target":
            rdv_param = "desired_distance"
            rdv_sig = fsw_mod_funcs.get("rendezvous", {}).get("rendezvous_with_target") or fsw_funcs.get(
                "rendezvous_with_target"
            )
            rdv_label = "rendezvous_with_target"
            is_phases_bypass = True
    elif isinstance(node.func, ast.Name):
        if node.func.id in imported_fsw:
            submod, orig = imported_fsw[node.func.id]
            if orig == "rendezvous" and (
                submod == "phases" or (submod is None and "rendezvous" in fsw_mod_funcs.get("phases", {}))
            ):
                rdv_param = "distance_m"
                rdv_sig = fsw_mod_funcs.get("phases", {}).get("rendezvous")
                rdv_label = "phases.rendezvous"
            elif orig == "rendezvous_with_target":
                rdv_param = "desired_distance"
                rdv_sig = fsw_mod_funcs.get("rendezvous", {}).get("rendezvous_with_target") or fsw_funcs.get(
                    "rendezvous_with_target"
                )
                rdv_label = "rendezvous_with_target"
                is_phases_bypass = True
        elif node.func.id == "rendezvous_with_target":
            rdv_param = "desired_distance"
            rdv_sig = fsw_mod_funcs.get("rendezvous", {}).get("rendezvous_with_target") or fsw_funcs.get(
                "rendezvous_with_target"
            )
            rdv_label = "rendezvous_with_target"
            is_phases_bypass = True

    if rdv_label is None:
        return errs

    dist_node: ast.expr | None = None
    if rdv_param is not None:
        if rdv_sig is not None:
            dist_node = _extract_arg_node(node, rdv_sig, rdv_param)
        if dist_node is None:
            for kw in node.keywords:
                if kw.arg in (rdv_param, "distance_m", "desired_distance"):
                    dist_node = kw.value
                    rdv_param = kw.arg
                    break
    if dist_node is not None:
        is_standard = (
            isinstance(dist_node, ast.Constant)
            and isinstance(dist_node.value, (int, float))
            and not isinstance(dist_node.value, bool)
            and abs(float(dist_node.value) - STANDARD_RENDEZVOUS_DISTANCE_M) < 1e-6
        )
        if not is_standard and not _has_lint_ignore(node_text, _RENDEZVOUS_IGNORE_MARKER):
            errs.append(
                f"{rel}:{node.lineno}: {rdv_label}() standoff must be {STANDARD_RENDEZVOUS_DISTANCE_M:.0f} m "
                f"(omit {rdv_param} or pass 100, or add '# {_RENDEZVOUS_IGNORE_MARKER}' justified in chat)"
            )

    if is_phases_bypass and not _has_lint_ignore(node_text, _PHASES_BYPASS_IGNORE_MARKER):
        errs.append(
            f"{rel}:{node.lineno}: direct {rdv_label}() bypasses phases.rendezvous() "
            f"— use phases.rendezvous() (or add '# {_PHASES_BYPASS_IGNORE_MARKER}')"
        )

    return errs


def lint_file(
    path: Path,
    craft_methods: dict[str, FuncSig] | None = None,
    mission_methods: dict[str, FuncSig] | None = None,
    fsw_funcs: dict[str, FuncSig] | None = None,
    krpc_enums: dict[str, frozenset[str]] | None = None,
    *,
    fsw_mod_funcs: dict[str, dict[str, FuncSig]] | None = None,
    fleet_class_methods: dict[str, dict[str, FuncSig]] | None = None,
    craft_catalog: dict[str, dict] | None = None,
    craft_resolver: Callable[[str], Path | None] | None = None,
    rel_path: Path | None = None,
) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for a single Python file."""
    errors: list[str] = []
    warnings: list[str] = []
    if rel_path is not None:
        rel = rel_path
        resolved_path = path.resolve()
        if (
            len(resolved_path.parts) >= len(rel.parts)
            and resolved_path.parts[-len(rel.parts) :] == rel.parts
        ):
            inferred_root = resolved_path.parents[len(rel.parts) - 1]
        else:
            inferred_root = ROOT
    else:
        try:
            rel = path.relative_to(ROOT)
            inferred_root = ROOT
        except ValueError:
            rel = Path(path.name)
            inferred_root = ROOT
    is_fsw = rel.parts[0] == "fsw"
    is_fsw_fleet = is_fsw and len(rel.parts) >= 2 and rel.parts[1] == "fleet"
    is_mission = _is_active_mission_path(rel, root=inferred_root)

    try:
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(rel))
        compile(tree, str(rel), "exec")
    except SyntaxError as exc:
        return [f"{rel}:{exc.lineno}: syntax error: {exc.msg}"], []

    craft_methods = craft_methods or {}
    mission_methods = mission_methods or {}
    fsw_funcs = fsw_funcs or {}
    fsw_mod_funcs = fsw_mod_funcs or {}
    krpc_enums = krpc_enums or {}
    if fleet_class_methods is None:
        fleet_class_methods = _load_fleet_signatures()
    imported_fsw, imported_fsw_mods = _fsw_import_maps(tree, fsw_mod_funcs, is_fsw=is_fsw)
    fleet_vars = _collect_fleet_vars(tree, fleet_class_methods)

    # 1. Zero print() in fsw/ and missions/
    if is_fsw or is_mission:
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print":
                errors.append(f"{rel}:{node.lineno}: forbidden print() (use fsw.log)")

    # 1b. Enforce contract docstrings on fsw/ modules, public functions, Mission/Craft, and fsw/fleet/ classes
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
                elif isinstance(node, ast.ClassDef) and (
                    node.name in ("Mission", "Craft")
                    or (is_fsw_fleet and not node.name.startswith("_"))
                ):
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                            is_prop = any(
                                isinstance(d, ast.Name) and d.id == "property" for d in item.decorator_list
                            )
                            if not is_prop and not (ast.get_docstring(item) or "").strip():
                                errors.append(
                                    f"{rel}:{item.lineno}: {node.name}.{item.name}() missing docstring"
                                )

    # 2. Thin-Mission, vessel-safety, contract, and prompt-brevity rules (active missions/*.py only)
    if is_mission:
        src_lines = src.splitlines()
        line_count = len(src_lines)
        if line_count > MAX_MISSION_LINES:
            warnings.append(
                f"{rel}: {line_count} lines exceeds thin-mission limit ({MAX_MISSION_LINES}) — move reusable logic to fsw/"
            )

        outcome_craft_methods = {name for name, sig in craft_methods.items() if sig.returns_outcome}
        doc_ids = _docstring_node_ids(tree)

        bundle_aliases: dict[str, str] = {name: name for name in _MULTI_STAGE_BUNDLES}
        time_mod_aliases: set[str] = set()
        sleep_aliases: set[str] = set()
        for top in tree.body:
            if isinstance(top, ast.Import):
                for alias in top.names:
                    if alias.name == "time":
                        time_mod_aliases.add(alias.asname or "time")
            elif isinstance(top, ast.ImportFrom):
                if top.module == "time":
                    for alias in top.names:
                        if alias.name == "sleep":
                            sleep_aliases.add(alias.asname or "sleep")
                elif top.module in ("fsw", "fsw.specs"):
                    for alias in top.names:
                        if alias.name in _MULTI_STAGE_BUNDLES:
                            bundle_aliases[alias.asname or alias.name] = alias.name

        def _node_text(n: ast.AST) -> str:
            ln = getattr(n, "lineno", 1)
            end_ln = getattr(n, "end_lineno", ln) or ln
            return "\n".join(src_lines[ln - 1 : end_ln])

        for node in ast.walk(tree):
            # 2a. Forbidden active_vessel / control.throttle / control.forward assignments
            for tgt in _iter_assign_targets(node):
                if isinstance(tgt, ast.Attribute) and tgt.attr == "active_vessel":
                    errors.append(
                        f"{rel}:{node.lineno}: active_vessel assignment in mission (split scripts / switch manually)"
                    )
                elif (
                    isinstance(tgt, ast.Attribute)
                    and tgt.attr in ("throttle", "forward")
                    and isinstance(tgt.value, ast.Attribute)
                    and tgt.value.attr == "control"
                ):
                    errors.append(
                        f"{rel}:{node.lineno}: raw .control.{tgt.attr} assignment in mission (use fsw/Craft ops)"
                    )

            # 2b. Raw ctx.mj.*, .auto_pilot, *.ctx.*, and .next_orbit access
            if isinstance(node, ast.Attribute):
                if node.attr == "mj":
                    errors.append(
                        f"{rel}:{node.lineno}: raw ctx.mj access in mission (use Craft/fsw wrappers)"
                    )
                elif node.attr == "auto_pilot":
                    errors.append(
                        f"{rel}:{node.lineno}: raw .auto_pilot access in mission (use Craft/fsw wrappers)"
                    )
                elif isinstance(node.value, ast.Attribute) and node.value.attr == "ctx":
                    errors.append(
                        f"{rel}:{node.lineno}: raw .ctx.{node.attr} access in mission (use fsw/phases.py wrappers)"
                    )
                elif node.attr == "next_orbit":
                    errors.append(
                        f"{rel}:{node.lineno}: raw .next_orbit access in mission (use fsw/phases.py wrappers)"
                    )

            # 2c. Raw .add_node(...) and time.sleep(...) calls
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Attribute) and node.func.attr == "add_node":
                    errors.append(
                        f"{rel}:{node.lineno}: raw .add_node() call in mission (use Craft/fsw maneuver wrappers)"
                    )
                elif (
                    isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id in time_mod_aliases
                    and node.func.attr == "sleep"
                ) or (isinstance(node.func, ast.Name) and node.func.id in sleep_aliases):
                    errors.append(
                        f"{rel}:{node.lineno}: raw time.sleep() call in mission (use fsw/phases.py wrappers)"
                    )

                # 2c-ii. Ban bare multi-stage bundle names in MissionContract(...) and phases.*(...)
                bundle_callee: str | None = None
                if (isinstance(node.func, ast.Name) and node.func.id == "MissionContract") or (
                    isinstance(node.func, ast.Attribute) and node.func.attr == "MissionContract"
                ):
                    bundle_callee = "MissionContract"
                elif isinstance(node.func, ast.Attribute):
                    if (
                        isinstance(node.func.value, ast.Name)
                        and imported_fsw_mods.get(node.func.value.id) == "phases"
                    ) or (
                        isinstance(node.func.value, ast.Attribute)
                        and isinstance(node.func.value.value, ast.Name)
                        and node.func.value.value.id == "fsw"
                        and node.func.value.attr == "phases"
                    ):
                        bundle_callee = f"phases.{node.func.attr}"
                elif isinstance(node.func, ast.Name) and node.func.id in imported_fsw:
                    submod_b, orig_b = imported_fsw[node.func.id]
                    if submod_b == "phases" or (submod_b is None and orig_b in fsw_mod_funcs.get("phases", {})):
                        bundle_callee = f"phases.{orig_b}"

                if bundle_callee is not None:
                    seen_bundles: set[tuple[int, str]] = set()
                    for expr in (*node.args, *(kw.value for kw in node.keywords)):
                        for sub in ast.walk(expr):
                            bname: str | None = None
                            if isinstance(sub, ast.Name) and sub.id in bundle_aliases:
                                bname = bundle_aliases[sub.id]
                            elif isinstance(sub, ast.Attribute) and sub.attr in _MULTI_STAGE_BUNDLES:
                                bname = sub.attr
                            if bname is not None:
                                key = (getattr(sub, "lineno", node.lineno), bname)
                                if key not in seen_bundles:
                                    seen_bundles.add(key)
                                    members = ", ".join(_MULTI_STAGE_BUNDLES[bname])
                                    errors.append(
                                        f"{rel}:{key[0]}: bare multi-stage bundle '{bname}' in {bundle_callee}() "
                                        f"— pass explicit stages ({members})"
                                    )

            # 2d. Unchecked Outcome-returning bare expression calls (craft.*, fleet.*, imported fsw, mod.fn)
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                call = node.value
                if (
                    isinstance(call.func, ast.Attribute)
                    and isinstance(call.func.value, ast.Name)
                    and call.func.value.id == "craft"
                    and call.func.attr in outcome_craft_methods
                ):
                    mname = call.func.attr
                    errors.append(
                        f"{rel}:{node.lineno}: unchecked Outcome from craft.{mname}() — wrap in craft.require(...) or assign/handle result"
                    )
                elif (
                    isinstance(call.func, ast.Attribute)
                    and isinstance(call.func.value, ast.Name)
                    and call.func.value.id in fleet_vars
                ):
                    var_name = call.func.value.id
                    cls_name = fleet_vars[var_name]
                    mname = call.func.attr
                    sig = fleet_class_methods.get(cls_name, {}).get(mname)
                    if sig is not None and sig.returns_outcome:
                        errors.append(
                            f"{rel}:{node.lineno}: unchecked Outcome from {var_name}.{mname}() ({cls_name}.{mname}) "
                            "— wrap in craft.require(...) or assign/handle result"
                        )
                elif isinstance(call.func, ast.Name) and call.func.id in imported_fsw:
                    submod, orig = imported_fsw[call.func.id]
                    sig = (
                        fsw_mod_funcs.get(submod, {}).get(orig)
                        if submod is not None
                        else None
                    ) or fsw_funcs.get(orig)
                    if sig is not None and sig.returns_outcome:
                        errors.append(
                            f"{rel}:{node.lineno}: unchecked Outcome from {orig}() — wrap in craft.require(...) or assign/handle result"
                        )
                elif isinstance(call.func, ast.Attribute):
                    mod_name: str | None = None
                    if isinstance(call.func.value, ast.Name) and call.func.value.id in imported_fsw_mods:
                        mod_name = imported_fsw_mods[call.func.value.id]
                    elif (
                        isinstance(call.func.value, ast.Attribute)
                        and isinstance(call.func.value.value, ast.Name)
                        and call.func.value.value.id == "fsw"
                        and call.func.value.attr in fsw_mod_funcs
                    ):
                        mod_name = call.func.value.attr
                    if mod_name is not None:
                        fn_name = call.func.attr
                        sig = fsw_mod_funcs.get(mod_name, {}).get(fn_name)
                        if sig is not None and sig.returns_outcome:
                            errors.append(
                                f"{rel}:{node.lineno}: unchecked Outcome from {mod_name}.{fn_name}() — wrap in craft.require(...) or assign/handle result"
                            )

            # 2e. Prompt brevity on wait_for_player(...) and hand_over(...)
            if isinstance(node, ast.Call):
                call_name: str | None = None
                kw_name = "prompt"
                if isinstance(node.func, ast.Attribute) and node.func.attr in ("wait_for_player", "hand_over"):
                    call_name = node.func.attr
                    kw_name = "prompt" if call_name == "wait_for_player" else "message"
                elif isinstance(node.func, ast.Name) and node.func.id in ("wait_for_player", "hand_over"):
                    call_name = node.func.id
                    kw_name = "prompt" if call_name == "wait_for_player" else "message"
                if call_name is not None:
                    arg_expr: ast.expr | None = node.args[0] if node.args else None
                    if arg_expr is None:
                        for kw in node.keywords:
                            if kw.arg == kw_name:
                                arg_expr = kw.value
                                break
                    if arg_expr is not None:
                        measured = _measure_prompt_expr(arg_expr)
                        if measured is not None:
                            nl_count, char_len = measured
                            if nl_count >= MAX_PROMPT_LINES or char_len > MAX_PROMPT_CHARS:
                                warnings.append(
                                    f"{rel}:{node.lineno}: {call_name}() prompt too long "
                                    f"({nl_count + 1} line(s), {char_len} chars; limit <= {MAX_PROMPT_LINES} lines, <= {MAX_PROMPT_CHARS} chars)"
                                )

            # 2f. Standard 100 m rendezvous standoff distance & phases.rendezvous bypass guard
            if isinstance(node, ast.Call):
                errors.extend(
                    _lint_rendezvous_call(
                        node,
                        rel=rel,
                        node_text=_node_text(node),
                        craft_methods=craft_methods,
                        fsw_funcs=fsw_funcs,
                        fsw_mod_funcs=fsw_mod_funcs,
                        imported_fsw=imported_fsw,
                        imported_fsw_mods=imported_fsw_mods,
                        fleet_vars=fleet_vars,
                        fleet_class_methods=fleet_class_methods,
                    )
                )

            # 2g. Plain-English mission.step("...") acronym check
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "step"
            ):
                step_arg: ast.expr | None = node.args[0] if node.args else None
                if step_arg is None:
                    for kw in node.keywords:
                        if kw.arg == "name":
                            step_arg = kw.value
                            break
                if isinstance(step_arg, ast.Constant) and isinstance(step_arg.value, str):
                    tokens = [t for t in re.split(r"[_\-\s]+", step_arg.value.lower()) if t]
                    bad_toks = sorted({t for t in tokens if t in _STEP_JARGON_TOKENS})
                    if bad_toks and _STEP_JARGON_IGNORE_MARKER not in _node_text(node).lower():
                        tok_s = ", ".join(f"'{t}'" for t in bad_toks)
                        errors.append(
                            f"{rel}:{node.lineno}: jargon/acronym token(s) {tok_s} in step('{step_arg.value}') "
                            f"— use plain English (or add '# {_STEP_JARGON_IGNORE_MARKER}')"
                        )

            # 2h. Ban hardcoded fleet part literals (excluding docstrings)
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in doc_ids
                and node.value in _FLEET_PART_LITERALS
            ):
                if _FLEET_PART_IGNORE_MARKER not in _node_text(node).lower():
                    errors.append(
                        f"{rel}:{node.lineno}: hardcoded fleet part '{node.value}' "
                        f"— use fsw.specs / fsw.phases or add '# {_FLEET_PART_IGNORE_MARKER}'"
                    )

            # 2i. Ban raw magic reentry overrides on deorbit_to_ksc() / reenter_and_land()
            if isinstance(node, ast.Call):
                reentry_fn: str | None = None
                reentry_sig: FuncSig | None = None
                if isinstance(node.func, ast.Attribute) and node.func.attr in ("deorbit_to_ksc", "reenter_and_land"):
                    reentry_fn = node.func.attr
                    if isinstance(node.func.value, ast.Name) and node.func.value.id == "craft":
                        reentry_sig = craft_methods.get(reentry_fn)
                    else:
                        reentry_sig = fsw_mod_funcs.get("reentry", {}).get(reentry_fn) or fsw_funcs.get(reentry_fn)
                elif isinstance(node.func, ast.Name) and node.func.id in ("deorbit_to_ksc", "reenter_and_land"):
                    reentry_fn = node.func.id
                    reentry_sig = fsw_mod_funcs.get("reentry", {}).get(reentry_fn) or fsw_funcs.get(reentry_fn)

                if reentry_fn is not None and _REENTRY_OVERRIDE_IGNORE_MARKER not in _node_text(node).lower():
                    flagged_args: list[str] = []
                    if reentry_sig is not None:
                        for idx, arg_val in enumerate(node.args):
                            if idx < len(reentry_sig.pos_names):
                                pname = reentry_sig.pos_names[idx]
                                if pname in _MAGIC_REENTRY_ARGS and _is_explicit_literal(arg_val):
                                    flagged_args.append(pname)
                    for kw in node.keywords:
                        if kw.arg in _MAGIC_REENTRY_ARGS and _is_explicit_literal(kw.value):
                            if kw.arg not in flagged_args:
                                flagged_args.append(kw.arg)
                    for arg_name in flagged_args:
                        errors.append(
                            f"{rel}:{node.lineno}: raw reentry override '{arg_name}' "
                            f"— use fsw.phases.deorbit/reenter with a StageSpec or add '# {_REENTRY_OVERRIDE_IGNORE_MARKER}'"
                        )

        # 2i-ii. Warn on top-level private helper definitions `def _...(` in active missions
        for top in tree.body:
            if (
                isinstance(top, (ast.FunctionDef, ast.AsyncFunctionDef))
                and top.name.startswith("_")
                and not (top.name.startswith("__") and top.name.endswith("__"))
            ):
                header_start = top.decorator_list[0].lineno if top.decorator_list else top.lineno
                if header_start > 1 and src_lines[header_start - 2].lstrip().startswith("#"):
                    header_start -= 1
                header_end = (
                    top.body[0].lineno - 1
                    if top.body
                    else (getattr(top, "end_lineno", top.lineno) or top.lineno)
                )
                header_text = "\n".join(src_lines[header_start - 1 : max(header_end, top.lineno)])
                if not _has_lint_ignore(header_text, _PRIVATE_HELPER_IGNORE_MARKER):
                    warnings.append(
                        f"{rel}:{top.lineno}: top-level private helper '{top.name}()' in mission script "
                        f"— compose fsw/phases.py directly (or add '# {_PRIVATE_HELPER_IGNORE_MARKER}' for a pure callback)"
                    )

        helper_defs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        if len(helper_defs) > MAX_MISSION_HELPERS:
            names = ", ".join(n.name for n in helper_defs)
            warnings.append(
                f"{rel}: {len(helper_defs)} helper functions ({names}) — consider promoting reusable ones to fsw/"
            )

        # 2j. Static MissionContract vs .craft validation
        contracts = _extract_mission_contracts(tree)
        for mc_node, contract in contracts:
            errors.extend(
                _validate_mission_contract(
                    mc_node,
                    contract,
                    rel=rel,
                    src_lines=src_lines,
                    craft_catalog=craft_catalog,
                    craft_resolver=craft_resolver,
                )
            )

        # 2j-ii. Static science copies>=2 vs .craft ScienceBox count check
        errors.extend(
            _check_science_copies_rule(
                tree,
                rel=rel,
                contracts=contracts,
                craft_catalog=craft_catalog,
                craft_resolver=craft_resolver,
            )
        )

        # 2k. MechJeb SMA/25 rendezvous phasing-orbit margin check
        errors.extend(
            _check_phasing_orbit(
                tree,
                src=src,
                rel=rel,
                contracts=contracts,
                imported_fsw=imported_fsw,
                imported_fsw_mods=imported_fsw_mods,
            )
        )

    # 3. Static Craft / Mission / fleet / fsw function signature & kRPC/MechJeb enum checks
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
                sig = craft_methods[mname]
                errors.extend(_check_call_against_sig(node, f"Craft.{mname}", sig, rel))
                errors.extend(
                    _check_fsw_enum_args(
                        node,
                        mname,
                        f"craft.{mname}",
                        sig,
                        time_ref_param="at",
                        smart_ass_vals=smart_ass_vals,
                        time_ref_vals=time_ref_vals,
                        rel=rel,
                    )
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

        # 3b-iii. Local fsw/fleet/ class instance calls (e.g., ship = Helios2(craft); ship.to_orbit(...))
        elif (
            isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in fleet_vars
        ):
            var_name = node.func.value.id
            cls_name = fleet_vars[var_name]
            mname = node.func.attr
            if not mname.startswith("_"):
                cls_methods = fleet_class_methods.get(cls_name, {})
                if mname not in cls_methods:
                    errors.append(
                        f"{rel}:{node.lineno}: unknown {cls_name} method '{var_name}.{mname}()'"
                    )
                else:
                    errors.extend(
                        _check_call_against_sig(node, f"{cls_name}.{mname}", cls_methods[mname], rel)
                    )

        # 3c. Direct imported fsw function calls
        elif isinstance(node.func, ast.Name) and node.func.id in imported_fsw:
            submod, orig = imported_fsw[node.func.id]
            sig = (
                fsw_mod_funcs.get(submod, {}).get(orig)
                if submod is not None
                else None
            ) or fsw_funcs.get(orig)
            if sig is not None:
                errors.extend(_check_call_against_sig(node, orig, sig, rel))
                errors.extend(
                    _check_fsw_enum_args(
                        node,
                        orig,
                        orig,
                        sig,
                        time_ref_param="time_ref",
                        smart_ass_vals=smart_ass_vals,
                        time_ref_vals=time_ref_vals,
                        rel=rel,
                    )
                )

        # 3d. Module-qualified fsw calls (e.g., maneuver.circularize(...), warp.warp_to(...), fsw.maneuver.circularize(...))
        elif isinstance(node.func, ast.Attribute):
            mod_name: str | None = None
            if isinstance(node.func.value, ast.Name) and node.func.value.id in imported_fsw_mods:
                mod_name = imported_fsw_mods[node.func.value.id]
            elif (
                isinstance(node.func.value, ast.Attribute)
                and isinstance(node.func.value.value, ast.Name)
                and node.func.value.value.id == "fsw"
                and node.func.value.attr in fsw_mod_funcs
            ):
                mod_name = node.func.value.attr
            if mod_name is not None:
                fn_name = node.func.attr
                mod_sigs = fsw_mod_funcs.get(mod_name, {})
                if fn_name in mod_sigs:
                    sig = mod_sigs[fn_name]
                    label = f"{mod_name}.{fn_name}"
                    errors.extend(_check_call_against_sig(node, label, sig, rel))
                    errors.extend(
                        _check_fsw_enum_args(
                            node,
                            fn_name,
                            label,
                            sig,
                            time_ref_param="time_ref",
                            smart_ass_vals=smart_ass_vals,
                            time_ref_vals=time_ref_vals,
                            rel=rel,
                        )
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


_HANDOFF_MAX_LINES = 35
_HANDOFF_MAX_RECENT_BULLETS = 4
_HANDOFF_MAX_BULLET_CHARS = 180
_HANDOFF_ALLOWED_HEADINGS = frozenset({"recent sessions", "up next", "shelved"})
_HANDOFF_SAVE_STAT_RE = re.compile(
    r"\$[\d,]+|\b\d+\s*/\s*145\b|\bY\d+\s+D\d+\b|\b(?:funds|rep|Snacks|vessels|debris)\b",
    re.IGNORECASE,
)
_HANDOFF_MULTI_TODO_RE = re.compile(r"\([a1]\).*\([b2]\)")


def lint_handoff(path: Path | None = None) -> tuple[list[str], list[str]]:
    """Enforce hard brevity and structure rules on HANDOFF.md."""
    target = path if path is not None else ROOT / "HANDOFF.md"
    if not target.is_file():
        return [], []
    lines = target.read_text(encoding="utf-8").splitlines()
    errors: list[str] = []
    warnings: list[str] = []
    rel = "HANDOFF.md"

    if len(lines) > _HANDOFF_MAX_LINES:
        errors.append(
            f"{rel}:1: {len(lines)} lines exceeds hard cap of {_HANDOFF_MAX_LINES} lines "
            "(keep only ~3 recent sessions and flat single-topic Up Next bullets)"
        )

    section: str | None = None
    recent_bullets = 0
    for lineno, line in enumerate(lines, start=1):
        if line.startswith("## "):
            section = line[3:].strip().lower()
            if section not in _HANDOFF_ALLOWED_HEADINGS:
                errors.append(
                    f"{rel}:{lineno}: disallowed section '## {line[3:].strip()}' "
                    "(only '## Recent Sessions', '## Up Next', and '## Shelved' are allowed)"
                )
            continue
        if re.match(r"^\s+[-*]|^\s+\d+\.", line):
            errors.append(f"{rel}:{lineno}: nested sub-bullet not allowed in HANDOFF.md")
        if line.startswith("- ") or re.match(r"^\d+\.\s+", line):
            if section == "recent sessions":
                recent_bullets += 1
            if len(line) > _HANDOFF_MAX_BULLET_CHARS:
                errors.append(
                    f"{rel}:{lineno}: bullet is {len(line)} chars (max {_HANDOFF_MAX_BULLET_CHARS}; keep concise)"
                )
            if _HANDOFF_MULTI_TODO_RE.search(line):
                errors.append(
                    f"{rel}:{lineno}: inline multi-todo packing '(a)...(b)' not allowed — use 1 singular topic per bullet"
                )
        m_stat = _HANDOFF_SAVE_STAT_RE.search(line)
        if m_stat:
            errors.append(
                f"{rel}:{lineno}: save/career stat '{m_stat.group(0)}' not allowed in HANDOFF.md "
                "(session_brief.py derives live save state)"
            )

    if recent_bullets > _HANDOFF_MAX_RECENT_BULLETS:
        errors.append(
            f"{rel}:1: '## Recent Sessions' has {recent_bullets} bullets (max {_HANDOFF_MAX_RECENT_BULLETS}; keep last ~3 sessions)"
        )
    return errors, warnings


def main() -> int:
    craft_methods, mission_methods, fsw_funcs, fsw_mod_funcs = _load_fsw_signatures()
    fleet_class_methods = _load_fleet_signatures()
    krpc_enums = _load_krpc_enums()
    craft_catalog = _inspect_craft._load_catalog_optional()

    all_errors: list[str] = []
    all_warnings: list[str] = []
    files = _collect_files()
    for p in files:
        errs, warns = lint_file(
            p,
            craft_methods=craft_methods,
            mission_methods=mission_methods,
            fsw_funcs=fsw_funcs,
            fsw_mod_funcs=fsw_mod_funcs,
            fleet_class_methods=fleet_class_methods,
            craft_catalog=craft_catalog,
            krpc_enums=krpc_enums,
        )
        all_errors.extend(errs)
        all_warnings.extend(warns)

    h_errs, h_warns = lint_handoff()
    all_errors.extend(h_errs)
    all_warnings.extend(h_warns)

    for w in all_warnings:
        print(f"WARN  {w}")
    for e in all_errors:
        print(f"ERROR {e}")

    print(
        f"Linted {len(files)} file(s) "
        f"({len(craft_methods)} Craft, {len(mission_methods)} Mission, {len(fleet_class_methods)} Fleet, "
        f"{len(fsw_funcs)} fsw funcs, {len(krpc_enums)} kRPC enums): "
        f"{len(all_errors)} error(s), {len(all_warnings)} warning(s)."
    )
    return 1 if all_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
