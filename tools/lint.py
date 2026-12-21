#!/usr/bin/env python3
"""Static AST + kRPC/MechJeb schema linter for OOPS (fsw/, active missions/, tools/, mc/server/, tests/)."""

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
MAX_MISSION_LINES = 350
MAX_PROMPT_LINES = 2
MAX_PROMPT_CHARS = 220
STANDARD_RENDEZVOUS_DISTANCE_M = 100.0
_RENDEZVOUS_IGNORE_MARKER = "lint: ignore rendezvous-distance"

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
    """Extract (craft_methods, mission_methods, fsw_public_funcs, fsw_mod_funcs) from fsw/*.py via AST."""
    craft_methods: dict[str, FuncSig] = {}
    mission_methods: dict[str, FuncSig] = {}
    fsw_funcs: dict[str, FuncSig] = {}
    fsw_mod_funcs: dict[str, dict[str, FuncSig]] = {}
    fsw_dir = ROOT / "fsw"
    if not fsw_dir.is_dir():
        return craft_methods, mission_methods, fsw_funcs, fsw_mod_funcs

    for py in sorted(fsw_dir.glob("*.py")):
        if py.name == "__init__.py":
            continue
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        except (OSError, SyntaxError):
            continue
        mod_map: dict[str, FuncSig] = {}
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                if node.name.startswith("_"):
                    continue
                sig = _sig_from_funcdef(node, drop_self=False)
                fsw_funcs[node.name] = sig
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
        fsw_mod_funcs[py.stem] = mod_map
    return craft_methods, mission_methods, fsw_funcs, fsw_mod_funcs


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
) -> tuple[dict[str, str], dict[str, str]]:
    """Return (func_map, mod_map) for names imported from `fsw`."""
    func_map: dict[str, str] = {}
    mod_map: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            is_fsw_abs = mod == "fsw" or mod.startswith("fsw.")
            is_fsw_rel = is_fsw and node.level >= 1
            if not (is_fsw_abs or is_fsw_rel):
                continue
            for alias in node.names:
                if alias.name == "*":
                    continue
                bound = alias.asname or alias.name
                if (mod == "fsw" or (is_fsw_rel and mod == "")) and alias.name in fsw_mod_funcs:
                    mod_map[bound] = alias.name
                else:
                    func_map[bound] = alias.name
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


def lint_file(
    path: Path,
    craft_methods: dict[str, FuncSig] | None = None,
    mission_methods: dict[str, FuncSig] | None = None,
    fsw_funcs: dict[str, FuncSig] | None = None,
    krpc_enums: dict[str, frozenset[str]] | None = None,
    *,
    fsw_mod_funcs: dict[str, dict[str, FuncSig]] | None = None,
    rel_path: Path | None = None,
) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for a single Python file."""
    errors: list[str] = []
    warnings: list[str] = []
    if rel_path is not None:
        rel = rel_path
    else:
        try:
            rel = path.relative_to(ROOT)
        except ValueError:
            rel = Path(path.name)
    is_fsw = rel.parts[0] == "fsw"
    is_mission = rel.parts[0] == "missions" and len(rel.parts) == 2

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
    imported_fsw, imported_fsw_mods = _fsw_import_maps(tree, fsw_mod_funcs, is_fsw=is_fsw)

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

    # 2. Thin-Mission, vessel-safety, and prompt-brevity rules (active missions/*.py only)
    if is_mission:
        src_lines = src.splitlines()
        line_count = len(src_lines)
        if line_count > MAX_MISSION_LINES:
            warnings.append(
                f"{rel}: {line_count} lines exceeds thin-mission limit ({MAX_MISSION_LINES}) — move reusable logic to fsw/"
            )

        outcome_craft_methods = {name for name, sig in craft_methods.items() if sig.returns_outcome}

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

            # 2b. Raw ctx.mj.* and .auto_pilot access
            if isinstance(node, ast.Attribute):
                if node.attr == "mj":
                    errors.append(
                        f"{rel}:{node.lineno}: raw ctx.mj access in mission (use Craft/fsw wrappers)"
                    )
                elif node.attr == "auto_pilot":
                    errors.append(
                        f"{rel}:{node.lineno}: raw .auto_pilot access in mission (use Craft/fsw wrappers)"
                    )

            # 2c. Raw .add_node(...) calls
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_node":
                errors.append(
                    f"{rel}:{node.lineno}: raw .add_node() call in mission (use Craft/fsw maneuver wrappers)"
                )

            # 2d. Unchecked Outcome-returning craft.<method>(...) bare expression statements
            if (
                isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute)
                and isinstance(node.value.func.value, ast.Name)
                and node.value.func.value.id == "craft"
                and node.value.func.attr in outcome_craft_methods
            ):
                mname = node.value.func.attr
                errors.append(
                    f"{rel}:{node.lineno}: unchecked Outcome from craft.{mname}() — wrap in craft.require(...) or assign/handle result"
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

            # 2f. Standard 100 m rendezvous standoff distance unless explicitly ignored & justified
            if isinstance(node, ast.Call):
                rdv_param: str | None = None
                rdv_sig: FuncSig | None = None
                rdv_label: str | None = None
                if (
                    isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "craft"
                    and node.func.attr == "rendezvous"
                    and "rendezvous" in craft_methods
                ):
                    rdv_param, rdv_sig, rdv_label = "distance_m", craft_methods["rendezvous"], "craft.rendezvous"
                elif (
                    isinstance(node.func, ast.Name)
                    and imported_fsw.get(node.func.id) == "rendezvous_with_target"
                    and "rendezvous_with_target" in fsw_funcs
                ):
                    rdv_param, rdv_sig, rdv_label = (
                        "desired_distance",
                        fsw_funcs["rendezvous_with_target"],
                        "rendezvous_with_target",
                    )
                if rdv_param is not None and rdv_sig is not None and rdv_label is not None:
                    dist_node = _extract_arg_node(node, rdv_sig, rdv_param)
                    if dist_node is not None:
                        is_standard = (
                            isinstance(dist_node, ast.Constant)
                            and isinstance(dist_node.value, (int, float))
                            and not isinstance(dist_node.value, bool)
                            and abs(float(dist_node.value) - STANDARD_RENDEZVOUS_DISTANCE_M) < 1e-6
                        )
                        end_line = getattr(node, "end_lineno", node.lineno) or node.lineno
                        call_text = "\n".join(src_lines[node.lineno - 1 : end_line])
                        has_ignore = _RENDEZVOUS_IGNORE_MARKER in call_text.lower()
                        if not is_standard and not has_ignore:
                            errors.append(
                                f"{rel}:{node.lineno}: {rdv_label}() standoff must be {STANDARD_RENDEZVOUS_DISTANCE_M:.0f} m "
                                f"(omit {rdv_param} or pass 100, or add '# {_RENDEZVOUS_IGNORE_MARKER}' justified in chat)"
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

        # 3c. Direct imported fsw function calls
        elif isinstance(node.func, ast.Name) and node.func.id in imported_fsw:
            orig = imported_fsw[node.func.id]
            if orig in fsw_funcs:
                sig = fsw_funcs[orig]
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


def main() -> int:
    craft_methods, mission_methods, fsw_funcs, fsw_mod_funcs = _load_fsw_signatures()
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
            fsw_mod_funcs=fsw_mod_funcs,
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
