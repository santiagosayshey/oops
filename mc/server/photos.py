"""Live & archived photo_ops index, safe file serving, and deferred WebP archiving for OOPS MC V6."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import sys
import threading
from typing import Any
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fsw import photo as photo_mod
from fsw.log import resolve_mission_dir

from .models import PhotoArchiveResponse, PhotoItem, PhotoListResponse

MISSIONS_DIR = ROOT / "missions"
PHOTO_META_PATH = ROOT / "logs" / "photo_ops_meta.json"

_DATE_FOLDER_RE = re.compile(r"^\d{8}$")
_MANUAL_PREFIX_RE = re.compile(r"^manual_\d{6}_\d+_(.*)$", re.I)
_SCRIPTED_PREFIX_RE = re.compile(r"^\d+_(.*)$")
_ALLOWED_EXTS = frozenset({".png", ".webp"})

_META_LOCK = threading.Lock()
_META_CACHE: dict[str, dict[str, Any]] | None = None
_ARCHIVE_LOCK = threading.Lock()
_CONVERTING_KEYS: set[str] = set()


def _meta_key(folder_id: str, stem: str) -> str:
    return f"{folder_id.strip('/')}/{stem}"


def _load_meta_locked() -> dict[str, dict[str, Any]]:
    global _META_CACHE
    if _META_CACHE is not None:
        return _META_CACHE
    loaded: dict[str, dict[str, Any]] = {}
    try:
        if PHOTO_META_PATH.is_file():
            raw = json.loads(PHOTO_META_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if isinstance(k, str) and isinstance(v, dict):
                        loaded[k] = v
    except Exception:
        loaded = {}
    _META_CACHE = loaded
    return _META_CACHE


def _persist_meta_locked(store: dict[str, dict[str, Any]]) -> None:
    if len(store) > 500:
        ordered = sorted(
            store.items(),
            key=lambda kv: float(kv[1].get("captured_at", 0.0)),
            reverse=True,
        )[:500]
        store.clear()
        store.update(ordered)
    try:
        PHOTO_META_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PHOTO_META_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(store, indent=None, separators=(",", ":")), encoding="utf-8")
        tmp.replace(PHOTO_META_PATH)
    except OSError:
        pass


def record_photo_meta(
    folder_id: str,
    stem: str,
    *,
    label: str,
    source: str = "manual",
    scope: str = "mission",
    run_id: str | None = None,
    mission: str | None = None,
    mission_dir: str | None = None,
    archive_path: str | None = None,
    hide_ui: bool = True,
    scale: int = 1,
    body: str | None = None,
    alt_m: float | None = None,
    speed_ms: float | None = None,
    met_s: float | None = None,
    phase: str | None = None,
    captured_at: float | None = None,
) -> None:
    """Persist lightweight capture metadata so staged & archived shots retain context."""
    entry: dict[str, Any] = {
        "label": label,
        "source": source,
        "scope": scope,
        "run_id": run_id,
        "mission": mission,
        "mission_dir": mission_dir,
        "archive_path": archive_path,
        "hide_ui": bool(hide_ui),
        "scale": int(scale),
        "body": body,
        "alt_m": alt_m,
        "speed_ms": speed_ms,
        "met_s": met_s,
        "phase": phase,
        "captured_at": float(captured_at if captured_at is not None else datetime.now().timestamp()),
    }
    key = _meta_key(folder_id, stem)
    with _META_LOCK:
        store = _load_meta_locked()
        store[key] = entry
        _persist_meta_locked(store)


def _get_photo_meta(folder_id: str, stem: str) -> dict[str, Any]:
    key = _meta_key(folder_id, stem)
    with _META_LOCK:
        store = _load_meta_locked()
        meta = store.get(key)
        return dict(meta) if meta is not None else {}


def _infer_label_and_source(stem: str) -> tuple[str, str]:
    m_man = _MANUAL_PREFIX_RE.match(stem)
    if m_man:
        return (m_man.group(1) or "manual").replace("_", " ").strip(), "manual"
    if stem.lower().startswith("manual"):
        return stem.replace("_", " ").strip(), "manual"
    m_scr = _SCRIPTED_PREFIX_RE.match(stem)
    if m_scr:
        return (m_scr.group(1) or stem).replace("_", " ").strip(), "scripted"
    return stem.replace("_", " ").strip() or "shot", "scripted"


def _file_url(rel_path: str) -> str:
    return f"/api/photos/file?path={quote(rel_path, safe='/')}"


def _is_scratch_folder(folder_id: str) -> bool:
    return bool(_DATE_FOLDER_RE.fullmatch(folder_id.strip("/")))


def _mission_slug_from_dir(mission_dir: Path | None) -> str | None:
    if mission_dir is None:
        return None
    try:
        rel = mission_dir.resolve().relative_to(MISSIONS_DIR.resolve())
        if rel.parts:
            return rel.parts[0]
    except ValueError:
        pass
    return mission_dir.name or None


def resolve_photo_file(rel_path: str) -> Path:
    """Validate and resolve a photo path under oops_tmp/, missions/**/screenshots/, or scratch/photos/."""
    raw = str(rel_path or "").strip()
    if not raw or "\x00" in raw or "\\" in raw:
        raise ValueError("Invalid photo path.")
    if raw.startswith("/") or raw.startswith("~"):
        raise ValueError("Photo path must be relative.")

    parts = [p for p in raw.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        raise ValueError("Path traversal is not permitted.")

    norm = "/".join(parts)
    if Path(norm).suffix.lower() not in _ALLOWED_EXTS:
        raise ValueError("Photo file must be a .png or .webp image.")

    if parts[0] == "oops_tmp":
        if len(parts) < 3:
            raise ValueError("Invalid staged photo path.")
        base = (photo_mod.KSP_SCREENSHOTS_WSL / "oops_tmp").resolve()
        candidate = (base / Path(*parts[1:])).resolve()
        if not candidate.is_relative_to(base):
            raise ValueError("Path escapes screenshot staging directory.")
    elif parts[0] == "scratch" and len(parts) >= 3 and parts[1] == "photos":
        base = photo_mod.SCRATCH_PHOTOS_DIR.resolve()
        candidate = (base / Path(*parts[2:])).resolve()
        if not candidate.is_relative_to(base):
            raise ValueError("Path escapes scratch/photos directory.")
    elif parts[0] == "missions":
        if "screenshots" not in parts[1:-1]:
            raise ValueError("Mission photo path must reside inside a screenshots/ directory.")
        base = MISSIONS_DIR.resolve()
        candidate = (base / Path(*parts[1:])).resolve()
        if not candidate.is_relative_to(base):
            raise ValueError("Path escapes missions directory.")
    else:
        raise ValueError("Photo path is outside permitted photo_ops directories.")

    if not candidate.is_file():
        raise FileNotFoundError(f"Photo not found: {norm}")
    return candidate


def _guess_mission_dir_for_staged_folder(
    folder_id: str,
    meta: dict[str, Any],
    known_targets: dict[str, Path],
) -> Path | None:
    if _is_scratch_folder(folder_id):
        return None
    if folder_id in known_targets:
        return known_targets[folder_id]
    raw_mdir = meta.get("mission_dir")
    if isinstance(raw_mdir, str) and raw_mdir.strip():
        cand = Path(raw_mdir)
        if not cand.is_absolute():
            cand = (ROOT / cand).resolve()
        try:
            if cand.is_relative_to(MISSIONS_DIR.resolve()):
                return cand
        except ValueError:
            pass
    # Match folder_id slug prefix (e.g. 20261224_142000_ares_5__rover_abcd1234 -> missions/ares_5)
    if MISSIONS_DIR.is_dir():
        for child in MISSIONS_DIR.iterdir():
            if child.is_dir() and child.name != "archive" and f"_{child.name}_" in folder_id:
                return child
    return resolve_mission_dir(root=ROOT, missions_dir=MISSIONS_DIR, use_env=False)


def list_photos(
    *,
    scope: str = "all",
    run_id: str | None = None,
    active_target: tuple[Path, str] | None = None,
    known_targets: dict[str, Path] | None = None,
    limit: int = 160,
) -> PhotoListResponse:
    """List staged PNGs (oops_tmp/) and archived WebPs (missions/**/screenshots & scratch/photos)."""
    norm_scope = scope if scope in ("active", "mission", "scratch", "all") else "all"
    active_mdir = active_target[0] if active_target is not None else None
    active_photo_id = active_target[1] if active_target is not None else None
    active_mission_slug = _mission_slug_from_dir(active_mdir)
    targets_map = dict(known_targets or {})
    if active_mdir is not None and active_photo_id is not None:
        targets_map[active_photo_id] = active_mdir

    # Dedup by (folder_id, stem); prefer archived_webp over staged_png if both briefly exist
    by_key: dict[tuple[str, str], PhotoItem] = {}
    total_staged_count = 0

    def _register(folder_id: str, stem: str, item: PhotoItem) -> None:
        key = (folder_id, stem)
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = item
            return
        rank = {"archived_webp": 3, "archived_png": 2, "converting": 1, "staged_png": 0}
        if rank.get(item.status, 0) >= rank.get(existing.status, 0):
            by_key[key] = item

    # 1. Scan staged PNGs in KSP/Screenshots/oops_tmp/
    oops_tmp = photo_mod.KSP_SCREENSHOTS_WSL / "oops_tmp"
    if oops_tmp.is_dir():
        try:
            for png in oops_tmp.rglob("*.png"):
                if not png.is_file():
                    continue
                try:
                    rel_tmp = png.relative_to(oops_tmp).as_posix()
                    st = png.stat()
                except OSError:
                    continue
                folder_id = png.parent.relative_to(oops_tmp).as_posix()
                if folder_id in ("", "."):
                    continue
                total_staged_count += 1
                is_scratch = _is_scratch_folder(folder_id)
                item_scope = "scratch" if is_scratch else "mission"
                meta = _get_photo_meta(folder_id, png.stem)
                inferred_label, inferred_src = _infer_label_and_source(png.stem)
                source = str(meta.get("source") or inferred_src)
                if source not in ("manual", "scripted"):
                    source = inferred_src
                label = str(meta.get("label") or inferred_label)

                serve_path = f"oops_tmp/{rel_tmp}"
                m_key = _meta_key(folder_id, png.stem)
                with _ARCHIVE_LOCK:
                    is_conv = m_key in _CONVERTING_KEYS

                archive_path = meta.get("archive_path")
                mission_slug = meta.get("mission")
                if not archive_path:
                    ext = ".webp" if shutil.which("ffmpeg") else ".png"
                    if is_scratch:
                        archive_path = f"scratch/photos/{folder_id}/{png.stem}{ext}"
                    else:
                        mdir = _guess_mission_dir_for_staged_folder(folder_id, meta, targets_map)
                        mission_slug = mission_slug or _mission_slug_from_dir(mdir)
                        if mdir is not None:
                            try:
                                rel_mdir = mdir.resolve().relative_to(ROOT.resolve()).as_posix()
                                archive_path = f"{rel_mdir}/screenshots/{folder_id}/{png.stem}{ext}"
                            except ValueError:
                                archive_path = f"missions/archive/screenshots/{folder_id}/{png.stem}{ext}"

                _register(
                    folder_id,
                    png.stem,
                    PhotoItem(
                        id=serve_path,
                        filename=png.name,
                        label=label,
                        source="manual" if source == "manual" else "scripted",
                        scope="scratch" if item_scope == "scratch" else "mission",
                        status="converting" if is_conv else "staged_png",
                        run_id=None if is_scratch else folder_id,
                        mission=None if is_scratch else (str(mission_slug) if mission_slug else None),
                        path=serve_path,
                        archive_path=str(archive_path or ""),
                        url=_file_url(serve_path),
                        mtime=float(st.st_mtime),
                        size_bytes=int(st.st_size),
                        hide_ui=bool(meta.get("hide_ui", True)),
                        scale=int(meta.get("scale", 1) or 1),
                        body=str(meta["body"]) if meta.get("body") else None,
                        alt_m=float(meta["alt_m"]) if meta.get("alt_m") is not None else None,
                        speed_ms=float(meta["speed_ms"]) if meta.get("speed_ms") is not None else None,
                        met_s=float(meta["met_s"]) if meta.get("met_s") is not None else None,
                        phase=str(meta["phase"]) if meta.get("phase") else None,
                    ),
                )
        except OSError:
            pass

    # 2. Scan archived mission screenshots under missions/*/screenshots/
    if MISSIONS_DIR.is_dir():
        try:
            for slug_dir in MISSIONS_DIR.iterdir():
                if not slug_dir.is_dir():
                    continue
                shots_root = slug_dir / "screenshots"
                if not shots_root.is_dir():
                    continue
                mission_slug = slug_dir.name
                for img in shots_root.rglob("*"):
                    if not img.is_file() or img.suffix.lower() not in _ALLOWED_EXTS:
                        continue
                    try:
                        rel_under_shots = img.relative_to(shots_root)
                        rel_ws = img.relative_to(ROOT).as_posix()
                        st = img.stat()
                    except (OSError, ValueError):
                        continue
                    folder_id = (
                        rel_under_shots.parent.as_posix()
                        if rel_under_shots.parent != Path(".")
                        else mission_slug
                    )
                    meta = _get_photo_meta(folder_id, img.stem)
                    inferred_label, inferred_src = _infer_label_and_source(img.stem)
                    source = str(meta.get("source") or inferred_src)
                    if source not in ("manual", "scripted"):
                        source = inferred_src
                    label = str(meta.get("label") or inferred_label)
                    status = "archived_webp" if img.suffix.lower() == ".webp" else "archived_png"

                    _register(
                        folder_id,
                        img.stem,
                        PhotoItem(
                            id=rel_ws,
                            filename=img.name,
                            label=label,
                            source="manual" if source == "manual" else "scripted",
                            scope="mission",
                            status=status,
                            run_id=folder_id,
                            mission=mission_slug,
                            path=rel_ws,
                            archive_path=rel_ws,
                            url=_file_url(rel_ws),
                            mtime=float(st.st_mtime),
                            size_bytes=int(st.st_size),
                            hide_ui=bool(meta.get("hide_ui", True)),
                            scale=int(meta.get("scale", 1) or 1),
                            body=str(meta["body"]) if meta.get("body") else None,
                            alt_m=float(meta["alt_m"]) if meta.get("alt_m") is not None else None,
                            speed_ms=float(meta["speed_ms"]) if meta.get("speed_ms") is not None else None,
                            met_s=float(meta["met_s"]) if meta.get("met_s") is not None else None,
                            phase=str(meta["phase"]) if meta.get("phase") else None,
                        ),
                    )
        except OSError:
            pass

    # 3. Scan archived scratch photos under scratch/photos/
    scratch_root = photo_mod.SCRATCH_PHOTOS_DIR
    if scratch_root.is_dir():
        try:
            for img in scratch_root.rglob("*"):
                if not img.is_file() or img.suffix.lower() not in _ALLOWED_EXTS:
                    continue
                try:
                    rel_under_scratch = img.relative_to(scratch_root)
                    st = img.stat()
                except (OSError, ValueError):
                    continue
                folder_id = (
                    rel_under_scratch.parent.as_posix()
                    if rel_under_scratch.parent != Path(".")
                    else "scratch"
                )
                serve_path = f"scratch/photos/{rel_under_scratch.as_posix()}"
                meta = _get_photo_meta(folder_id, img.stem)
                inferred_label, inferred_src = _infer_label_and_source(img.stem)
                source = str(meta.get("source") or inferred_src)
                if source not in ("manual", "scripted"):
                    source = inferred_src
                label = str(meta.get("label") or inferred_label)
                status = "archived_webp" if img.suffix.lower() == ".webp" else "archived_png"

                _register(
                    folder_id,
                    img.stem,
                    PhotoItem(
                        id=serve_path,
                        filename=img.name,
                        label=label,
                        source="manual" if source == "manual" else "scripted",
                        scope="scratch",
                        status=status,
                        run_id=None,
                        mission=None,
                        path=serve_path,
                        archive_path=serve_path,
                        url=_file_url(serve_path),
                        mtime=float(st.st_mtime),
                        size_bytes=int(st.st_size),
                        hide_ui=bool(meta.get("hide_ui", True)),
                        scale=int(meta.get("scale", 1) or 1),
                        body=str(meta["body"]) if meta.get("body") else None,
                        alt_m=float(meta["alt_m"]) if meta.get("alt_m") is not None else None,
                        speed_ms=float(meta["speed_ms"]) if meta.get("speed_ms") is not None else None,
                        met_s=float(meta["met_s"]) if meta.get("met_s") is not None else None,
                        phase=str(meta["phase"]) if meta.get("phase") else None,
                    ),
                )
        except OSError:
            pass

    all_items = list(by_key.values())
    all_items.sort(key=lambda item: (item.mtime, item.filename), reverse=True)

    target_run_id = (run_id or "").strip() or None
    filtered: list[PhotoItem] = []
    for item in all_items:
        if norm_scope == "active":
            eff_id = target_run_id or active_photo_id
            if eff_id:
                if item.run_id != eff_id:
                    continue
            else:
                if item.scope != "scratch":
                    continue
        elif norm_scope == "mission":
            if item.scope != "mission":
                continue
            if target_run_id and item.run_id != target_run_id:
                continue
        elif norm_scope == "scratch":
            if item.scope != "scratch":
                continue
        else:  # "all"
            if target_run_id and item.run_id != target_run_id:
                continue
        filtered.append(item)

    if limit > 0 and len(filtered) > limit:
        filtered = filtered[:limit]

    staged_count = sum(1 for i in filtered if i.status in ("staged_png", "converting"))
    archived_count = len(filtered) - staged_count

    return PhotoListResponse(
        scope=norm_scope,
        active_run_id=active_photo_id,
        active_mission=active_mission_slug,
        staged_count=staged_count,
        archived_count=archived_count,
        total_staged_count=total_staged_count,
        photos=filtered,
    )


def archive_staged_photos(
    *,
    scope: str = "all",
    run_id: str | None = None,
    mission_dir: Path | None = None,
    known_targets: dict[str, Path] | None = None,
    exclude_run_id: str | None = None,
) -> PhotoArchiveResponse:
    """Convert deferred staged PNGs in oops_tmp/ to lossless WebP and clean up staging."""
    oops_tmp = photo_mod.KSP_SCREENSHOTS_WSL / "oops_tmp"
    if not oops_tmp.is_dir():
        return PhotoArchiveResponse(ok=True, converted=0, detail="No staged PNGs to archive.")

    targets_map = dict(known_targets or {})
    if run_id and mission_dir is not None:
        targets_map[run_id] = mission_dir

    # Group staged PNGs by folder_id
    grouped: dict[str, list[Path]] = {}
    try:
        for png in sorted(oops_tmp.rglob("*.png")):
            if not png.is_file():
                continue
            folder_id = png.parent.relative_to(oops_tmp).as_posix()
            if folder_id in ("", "."):
                continue
            if exclude_run_id and folder_id == exclude_run_id:
                continue
            is_scratch = _is_scratch_folder(folder_id)
            if run_id:
                if folder_id != run_id:
                    continue
            elif scope == "scratch":
                if not is_scratch:
                    continue
            elif scope == "mission":
                if is_scratch:
                    continue
            grouped.setdefault(folder_id, []).append(png)
    except OSError as exc:
        return PhotoArchiveResponse(ok=False, converted=0, detail=f"Failed scanning staging dir: {exc}")

    if not grouped:
        return PhotoArchiveResponse(ok=True, converted=0, detail="No matching staged PNGs to archive.")

    total_converted = 0
    dest_dirs: list[str] = []

    for folder_id, pngs in grouped.items():
        keys = [_meta_key(folder_id, p.stem) for p in pngs]
        with _ARCHIVE_LOCK:
            for k in keys:
                _CONVERTING_KEYS.add(k)
        try:
            is_scratch = _is_scratch_folder(folder_id)
            if is_scratch:
                dest = photo_mod.convert_mission_screenshots(
                    pngs,
                    folder_id,
                    use_env_run_id=False,
                    base_dir=photo_mod.SCRATCH_PHOTOS_DIR,
                )
            else:
                sample_meta = _get_photo_meta(folder_id, pngs[0].stem)
                eff_mdir = mission_dir or _guess_mission_dir_for_staged_folder(
                    folder_id, sample_meta, targets_map
                )
                dest = photo_mod.convert_mission_screenshots(
                    pngs,
                    folder_id,
                    use_env_run_id=False,
                    mission_dir=eff_mdir,
                )
            if dest is not None:
                converted_now = sum(1 for p in pngs if not p.exists())
                total_converted += max(converted_now, 0)
                try:
                    dest_dirs.append(dest.resolve().relative_to(ROOT.resolve()).as_posix())
                except ValueError:
                    dest_dirs.append(str(dest))
        finally:
            with _ARCHIVE_LOCK:
                for k in keys:
                    _CONVERTING_KEYS.discard(k)

    detail = (
        f"Archived {total_converted} photo(s) to lossless WebP."
        if total_converted > 0
        else "No staged PNGs converted."
    )
    return PhotoArchiveResponse(
        ok=True,
        converted=total_converted,
        detail=detail,
        destinations=dest_dirs,
    )


def archive_staged_photos_async(
    *,
    scope: str = "all",
    run_id: str | None = None,
    mission_dir: Path | None = None,
    known_targets: dict[str, Path] | None = None,
    exclude_run_id: str | None = None,
) -> threading.Thread:
    """Run deferred WebP archiving on a daemon thread (used on mission exit / scene idle)."""
    label = (run_id or scope or "photos").replace("/", "_")[:24]

    def _worker() -> None:
        try:
            archive_staged_photos(
                scope=scope,
                run_id=run_id,
                mission_dir=mission_dir,
                known_targets=known_targets,
                exclude_run_id=exclude_run_id,
            )
        except Exception:
            pass

    thr = threading.Thread(target=_worker, daemon=True, name=f"mc-photo-archive-{label}")
    thr.start()
    return thr
