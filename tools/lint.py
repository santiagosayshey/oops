#!/usr/bin/env python3
"""Lightweight stdlib AST linter for OOPS (fsw/, active missions/, tools/, mc.py)."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_MISSION_HELPERS = 3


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
            # Keep forward-ref string annotations from falsely flagging imports.
            for tok in node.value.replace("[", " ").replace("]", " ").replace("|", " ").replace(",", " ").split():
                names.add(tok.split(".")[0])
    return names


def lint_file(path: Path) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for a single Python file."""
    errors: list[str] = []
    warnings: list[str] = []
    rel = path.relative_to(ROOT)
    is_fsw = rel.parts[0] == "fsw"
    is_mission = rel.parts[0] == "missions"

    try:
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(rel))
    except SyntaxError as exc:
        return [f"{rel}:{exc.lineno}: syntax error: {exc.msg}"], []

    # 1. Zero print() in fsw/ and missions/
    if is_fsw or is_mission:
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print":
                errors.append(f"{rel}:{node.lineno}: forbidden print() (use fsw.log)")

    # 2. One active vessel per mission script (no sc.active_vessel = ... in missions/)
    if is_mission:
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Attribute) and tgt.attr == "active_vessel":
                        errors.append(f"{rel}:{node.lineno}: active_vessel assignment in mission (split scripts / switch manually)")

        helper_defs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
        if len(helper_defs) > MAX_MISSION_HELPERS:
            names = ", ".join(n.name for n in helper_defs)
            warnings.append(
                f"{rel}: {len(helper_defs)} top-level helper functions ({names}) — consider promoting reusable ones to fsw/"
            )

    # 3. Unused imports (skip __init__.py re-exports)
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
    all_errors: list[str] = []
    all_warnings: list[str] = []
    files = _collect_files()
    for p in files:
        errs, warns = lint_file(p)
        all_errors.extend(errs)
        all_warnings.extend(warns)

    for w in all_warnings:
        print(f"WARN  {w}")
    for e in all_errors:
        print(f"ERROR {e}")

    print(f"Linted {len(files)} file(s): {len(all_errors)} error(s), {len(all_warnings)} warning(s).")
    return 1 if all_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
