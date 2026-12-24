"""Pure-stdlib mission discovery, archive-sentinel resolution, and report lookup for OOPS."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MISSIONS_DIR = ROOT / "missions"
_NON_SCRIPT_SUBDIRS: frozenset[str] = frozenset({"logs", "screenshots", "reports"})
_IGNORED_MISSION_SUBDIRS: frozenset[str] = _NON_SCRIPT_SUBDIRS | frozenset({"archive"})


@dataclass(frozen=True)
class MissionEntry:
    """Metadata for a discovered mission script under missions/."""

    rel_script: str
    path: Path
    archived: bool
    group: str | None
    report_path: str | None


def _resolve_roots(missions_dir: Path | None, root: Path | None) -> tuple[Path, Path]:
    if root is not None and missions_dir is None:
        base_root = root.resolve()
        mdir = (base_root / "missions").resolve()
    elif missions_dir is not None and root is None:
        mdir = missions_dir.resolve()
        base_root = mdir.parent
    elif missions_dir is not None and root is not None:
        base_root = root.resolve()
        mdir = missions_dir.resolve()
    else:
        base_root = ROOT.resolve()
        mdir = MISSIONS_DIR.resolve()
    return base_root, mdir


def _is_within(path: Path, container: Path) -> bool:
    try:
        return path.resolve().is_relative_to(container)
    except OSError:
        return False


def discover_missions(
    missions_dir: Path | None = None,
    *,
    root: Path | None = None,
) -> list[MissionEntry]:
    """Discover active and archived mission scripts across flat, folder, and archive layouts.

    Returns active missions first (sorted deterministically by rel_script), followed by
    archived missions (sorted deterministically by rel_script).
    """
    base_root, mdir = _resolve_roots(missions_dir, root)
    if not mdir.is_dir():
        return []

    entries: list[MissionEntry] = []

    # 1. Active flat scripts: missions/<name>.py
    for py in sorted(mdir.glob("*.py")):
        if py.name.startswith(("_", ".")) or not py.is_file():
            continue
        if not _is_within(py, mdir) or py.resolve().suffix != ".py":
            continue
        entries.append(
            MissionEntry(
                rel_script=py.name,
                path=py,
                archived=False,
                group=None,
                report_path=None,
            )
        )

    # 2. Per-mission folders: missions/<slug>/*.py (report.md acts as archive sentinel)
    for child in sorted(mdir.iterdir()):
        if not child.is_dir():
            continue
        slug = child.name
        if slug in _IGNORED_MISSION_SUBDIRS or slug.startswith(("_", ".")):
            continue
        if not _is_within(child, mdir):
            continue
        report_file = child / "report.md"
        has_report = report_file.is_file() and _is_within(report_file, mdir)
        report_rel: str | None = None
        if has_report:
            try:
                report_rel = report_file.resolve().relative_to(base_root).as_posix()
            except ValueError:
                report_rel = f"missions/{slug}/report.md"
        for py in sorted(child.glob("*.py")):
            if py.name.startswith(("_", ".")) or not py.is_file():
                continue
            if not _is_within(py, mdir) or py.resolve().suffix != ".py":
                continue
            entries.append(
                MissionEntry(
                    rel_script=f"{slug}/{py.name}",
                    path=py,
                    archived=has_report,
                    group=slug,
                    report_path=report_rel,
                )
            )

    # 3. Legacy archived scripts: missions/archive/<name>.py
    archive_dir = mdir / "archive"
    if archive_dir.is_dir() and _is_within(archive_dir, mdir):
        archive_reports_dir = (archive_dir / "reports").resolve()
        for py in sorted(archive_dir.glob("*.py")):
            if py.name.startswith(("_", ".")) or not py.is_file():
                continue
            if not _is_within(py, mdir) or py.resolve().suffix != ".py":
                continue
            archive_report = archive_dir / "reports" / f"{py.stem}.md"
            report_rel = None
            if (
                archive_report.is_file()
                and _is_within(archive_report, archive_reports_dir)
                and _is_within(archive_report, mdir)
            ):
                try:
                    report_rel = archive_report.resolve().relative_to(base_root).as_posix()
                except ValueError:
                    report_rel = f"missions/archive/reports/{py.stem}.md"
            entries.append(
                MissionEntry(
                    rel_script=f"archive/{py.name}",
                    path=py,
                    archived=True,
                    group="archive",
                    report_path=report_rel,
                )
            )

    entries.sort(key=lambda e: (e.archived, e.rel_script.lower(), e.rel_script))
    return entries


def is_active_mission_path(path: Path, *, root: Path | None = None) -> bool:
    """Return True if `path` identifies an active (non-archived) mission script.

    Supports both flat (`missions/<file>.py`) and folder (`missions/<slug>/<file>.py`)
    layouts while excluding `missions/archive/`, `_`-prefixed scripts, and mission
    folders that contain a `report.md` archive sentinel.
    """
    base_root = (root or ROOT).resolve()
    missions_root = (base_root / "missions").resolve()

    if path.is_absolute():
        resolved = path.resolve()
        if not resolved.is_relative_to(missions_root):
            return False
        try:
            rel = resolved.relative_to(base_root)
        except ValueError:
            return False
    else:
        raw_parts = [p for p in path.parts if p not in ("", ".")]
        if not raw_parts:
            return False
        if ".." in raw_parts:
            resolved = (base_root / path).resolve()
            if not resolved.is_relative_to(missions_root):
                return False
            try:
                rel = resolved.relative_to(base_root)
            except ValueError:
                return False
        else:
            rel = Path(*raw_parts)

    parts = rel.parts
    if len(parts) not in (2, 3) or parts[0] != "missions":
        return False

    filename = parts[-1]
    if not filename.endswith(".py") or filename == ".py" or filename.startswith(("_", ".")):
        return False

    if len(parts) == 2:
        return True

    slug = parts[1]
    if slug in _IGNORED_MISSION_SUBDIRS or slug.startswith(("_", ".")):
        return False

    if (missions_root / slug / "report.md").is_file():
        return False

    return True


def resolve_mission_script(
    rel_script: str,
    *,
    missions_dir: Path | None = None,
) -> Path:
    """Safely resolve `missions/<file>.py` or `missions/<subdir>/<file>.py` inside `missions_dir`.

    Rejects traversal (`..`), absolute paths, `> 2` path segments, hidden/private names,
    symlinks escaping `missions_dir`, and non-`.py` files with ValueError; raises
    FileNotFoundError when a valid relative path does not exist.
    """
    mdir = (missions_dir or MISSIONS_DIR).resolve()
    raw = rel_script.strip()
    if not raw or "\x00" in raw or "\\" in raw or ":" in raw:
        raise ValueError(f"Invalid mission script reference: '{rel_script}'")
    if raw.startswith("/") or Path(raw).is_absolute():
        raise ValueError(f"Mission script must be relative to missions/: '{rel_script}'")

    if raw.startswith("missions/"):
        raw = raw[len("missions/") :]
    if not raw or raw.startswith("/"):
        raise ValueError(f"Invalid mission script reference: '{rel_script}'")

    parts = raw.split("/")
    if len(parts) > 2 or any(seg in ("", ".", "..") for seg in parts):
        raise ValueError(
            f"Mission script must be '<file>.py' or '<subdir>/<file>.py' inside missions/: '{rel_script}'"
        )

    filename = parts[-1]
    if not filename.endswith(".py") or filename == ".py":
        raise ValueError(f"Mission script must be a .py file: '{rel_script}'")
    if filename.startswith(("_", ".")):
        raise ValueError(f"Hidden mission script cannot be resolved: '{rel_script}'")
    if len(parts) == 2 and (parts[0].startswith(("_", ".")) or parts[0] in _NON_SCRIPT_SUBDIRS):
        raise ValueError(f"Non-mission folder cannot be resolved: '{rel_script}'")

    candidate = mdir.joinpath(*parts)
    try:
        resolved = candidate.resolve()
    except OSError as exc:
        raise ValueError(f"Failed to resolve mission script '{rel_script}': {exc}") from exc

    if not resolved.is_relative_to(mdir):
        raise ValueError(f"Mission script escapes missions/ directory: '{rel_script}'")
    if resolved.suffix != ".py":
        raise ValueError(f"Resolved mission target must be a .py file: '{rel_script}'")
    if len(resolved.relative_to(mdir).parts) > 2:
        raise ValueError(f"Resolved mission script exceeds allowed depth: '{rel_script}'")
    if not resolved.is_file():
        raise FileNotFoundError(f"Mission script '{rel_script}' not found in missions/")

    return resolved


def list_mission_reports(*, root: Path | None = None) -> list[Path]:
    """Return all mission debrief reports across `missions/*/report.md` and `missions/archive/reports/*.md`."""
    base_root = (root or ROOT).resolve()
    mdir = (base_root / "missions").resolve()
    rdir = (mdir / "archive" / "reports").resolve()
    found: list[Path] = []

    if mdir.is_dir():
        for child in sorted(mdir.iterdir()):
            if not child.is_dir():
                continue
            slug = child.name
            if slug in _IGNORED_MISSION_SUBDIRS or slug.startswith(("_", ".")):
                continue
            report_file = child / "report.md"
            if report_file.is_file() and _is_within(report_file, mdir):
                found.append(report_file)

    if rdir.is_dir() and _is_within(rdir, mdir):
        for md in sorted(rdir.glob("*.md")):
            if md.name.startswith(("_", ".")) or not md.is_file():
                continue
            if _is_within(md, rdir):
                found.append(md)

    found.sort(key=lambda p: p.relative_to(base_root).as_posix().lower())
    return found


def resolve_mission_report(report_path: str, *, root: Path | None = None) -> Path:
    """Safely resolve a mission report path strictly inside `missions/*/report.md` or `missions/archive/reports/*.md`."""
    base_root = (root or ROOT).resolve()
    mdir = (base_root / "missions").resolve()
    raw = report_path.strip()
    if not raw or "\x00" in raw or "\\" in raw or ":" in raw:
        raise ValueError(f"Invalid mission report path: '{report_path}'")
    if raw.startswith("/") or Path(raw).is_absolute():
        raise ValueError(f"Mission report path must be workspace-relative: '{report_path}'")

    parts = raw.split("/")
    if any(seg in ("", ".", "..") for seg in parts):
        raise ValueError(
            f"Mission report path must be 'missions/<slug>/report.md' or 'missions/archive/reports/<name>.md': '{report_path}'"
        )

    if len(parts) == 3 and parts[0] == "missions":
        slug, filename = parts[1], parts[2]
        if slug in _IGNORED_MISSION_SUBDIRS or slug.startswith(("_", ".")) or filename != "report.md":
            raise ValueError(f"Invalid mission folder report path: '{report_path}'")
        container = mdir
        candidate = base_root / "missions" / slug / "report.md"
        expected_name: str | None = "report.md"
    elif len(parts) == 4 and parts[0] == "missions" and parts[1] == "archive" and parts[2] == "reports":
        filename = parts[3]
        if not filename.endswith(".md") or filename == ".md" or filename.startswith(("_", ".")):
            raise ValueError(f"Invalid archive report path: '{report_path}'")
        container = (mdir / "archive" / "reports").resolve()
        candidate = base_root / "missions" / "archive" / "reports" / filename
        expected_name = None
    else:
        raise ValueError(
            f"Mission report path must be inside missions/*/report.md or missions/archive/reports/*.md: '{report_path}'"
        )

    try:
        resolved = candidate.resolve()
    except OSError as exc:
        raise ValueError(f"Failed to resolve report path '{report_path}': {exc}") from exc

    if not resolved.is_relative_to(mdir) or not resolved.is_relative_to(container):
        raise ValueError(f"Report path escapes allowed directory: '{report_path}'")
    if expected_name is not None and resolved.name != expected_name:
        raise ValueError(f"Resolved report must be named '{expected_name}': '{report_path}'")
    if resolved.suffix != ".md":
        raise ValueError(f"Resolved report must be a .md file: '{report_path}'")
    if not resolved.is_file():
        raise FileNotFoundError(f"Mission report '{report_path}' not found")

    return resolved
