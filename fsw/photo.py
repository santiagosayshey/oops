"""Native kRPC HUD-free photo ops & post-mission lossless WebP archiving."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import threading
import time

from .connection import FlightContext
from .log import ROOT_DIR, detect_mission_dir, get_logger

log = get_logger("photo")

PHOTO_RUN_ID_ENV = "OOPS_PHOTO_RUN_ID"
SCREENSHOT_DIR_ENV = "OOPS_SCREENSHOT_DIR"
KSP_SCREENSHOTS_WSL = Path(
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/Screenshots"
)
KSP_SCREENSHOTS_WIN = (
    "C:/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/Screenshots"
)
SCRATCH_PHOTOS_DIR = ROOT_DIR / "scratch" / "photos"
_PNG_IEND = b"\x00\x00\x00\x00IEND\xaeB`\x82"


def _is_png_complete(path: Path) -> bool:
    """Return True when `path` exists and ends with a complete PNG IEND chunk."""
    try:
        if path.stat().st_size < 64:
            return False
        with path.open("rb") as fh:
            fh.seek(-len(_PNG_IEND), 2)
            return fh.read(len(_PNG_IEND)) == _PNG_IEND
    except OSError:
        return False


def _wait_for_pngs_ready(
    raw_pngs: list[Path],
    *,
    timeout_s: float = 2.5,
    settle_s: float = 0.35,
) -> list[Path]:
    """Wait briefly for KSP/WSL to finish flushing end-of-mission PNGs before archiving."""
    if not raw_pngs:
        return []

    deadline = time.monotonic() + max(0.0, timeout_s)
    last_sizes: dict[Path, tuple[int, float]] = {}

    while True:
        now = time.monotonic()
        all_ready = True
        for p in raw_pngs:
            if _is_png_complete(p):
                continue
            try:
                size = p.stat().st_size if p.is_file() else 0
            except OSError:
                size = 0
            if size > 0:
                prev = last_sizes.get(p)
                if prev is not None and prev[0] == size and (now - prev[1]) >= settle_s:
                    continue
                if prev is None or prev[0] != size:
                    last_sizes[p] = (size, now)
            all_ready = False

        if all_ready or now >= deadline:
            break
        time.sleep(0.10)

    ready: list[Path] = []
    for p in raw_pngs:
        if p.is_file():
            ready.append(p)
        else:
            log.warning("Screenshot not found on disk after %.1fs flush wait: %s", timeout_s, p.name)
    return ready


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in text.strip().lower()).strip("_") or "shot"


def _sanitize_run_id(raw: str) -> str:
    """Normalize a relative screenshot folder ID (supports 1-2 safe POSIX path segments)."""
    parts: list[str] = []
    for seg in str(raw or "").replace("\\", "/").strip("/").split("/"):
        cleaned = seg.strip()
        if not cleaned or cleaned in (".", ".."):
            continue
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in cleaned).lstrip("._")
        if safe:
            parts.append(safe)
    return "/".join(parts)


def _sanitize_filename(filename: str) -> str:
    """Return a safe `.png` basename for KSP screenshot capture."""
    leaf = Path(str(filename or "")).name
    stem = Path(leaf).stem if leaf.lower().endswith(".png") else leaf
    return f"{_slug(stem)}.png"


def resolve_photo_run_id(run_id: str, *, use_env: bool = True) -> str:
    """Resolve effective screenshot subfolder, honoring `OOPS_PHOTO_RUN_ID` when enabled."""
    if use_env:
        env_id = _sanitize_run_id(os.environ.get(PHOTO_RUN_ID_ENV, ""))
        if env_id:
            return env_id
    return _sanitize_run_id(run_id) or "mission"


def resolve_screenshot_dir(
    *,
    base_dir: Path | None = None,
    mission_dir: Path | None = None,
    root: Path | None = None,
    use_env: bool = True,
) -> Path:
    """Resolve base screenshot directory (`OOPS_SCREENSHOT_DIR` -> `<mission_dir>/screenshots/` -> `scratch/photos/`)."""
    base_root = (root or ROOT_DIR).resolve()
    if base_dir is not None:
        p = Path(base_dir).expanduser()
        return p.resolve() if p.is_absolute() else (base_root / p).resolve()
    if mission_dir is not None:
        mp = Path(mission_dir).expanduser()
        mp = mp.resolve() if mp.is_absolute() else (base_root / mp).resolve()
        return mp / "screenshots"
    if use_env:
        env_dir = os.environ.get(SCREENSHOT_DIR_ENV, "").strip()
        if env_dir:
            p = Path(env_dir).expanduser()
            return p.resolve() if p.is_absolute() else (base_root / p).resolve()
    detected = detect_mission_dir(root=root, use_env=use_env)
    if detected is not None:
        return detected / "screenshots"
    if root is not None:
        return base_root / "scratch" / "photos"
    return SCRATCH_PHOTOS_DIR


def take_screenshot(
    ctx: FlightContext,
    run_id: str,
    index: int,
    label: str,
    *,
    hide_ui: bool = True,
    scale: int = 1,
    filename: str | None = None,
    use_env_run_id: bool = True,
) -> Path | None:
    """Temporarily hide HUD (F2 equivalent), capture a native KSP screenshot, and restore HUD."""
    eff_run_id = resolve_photo_run_id(run_id, use_env=use_env_run_id)
    eff_scale = max(1, min(4, int(scale)))
    fname = _sanitize_filename(filename) if filename else f"{index:02d}_{_slug(label)}.png"
    tmp_dir_wsl = KSP_SCREENSHOTS_WSL / "oops_tmp" / eff_run_id
    try:
        tmp_dir_wsl.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.warning("Could not create screenshot staging dir %s: %s", tmp_dir_wsl, exc)
        return None

    win_path = f"{KSP_SCREENSHOTS_WIN}/oops_tmp/{eff_run_id}/{fname}"
    wsl_path = tmp_dir_wsl / fname
    sc = ctx.sc
    was_visible = True
    try:
        was_visible = bool(sc.ui_visible)
        if hide_ui and was_visible:
            sc.ui_visible = False
            time.sleep(0.14)
        sc.screenshot(win_path, eff_scale)
        time.sleep(0.10)
    except Exception as exc:
        log.warning("Screenshot '%s' failed: %s", label, exc)
        return None
    finally:
        if hide_ui and was_visible:
            try:
                sc.ui_visible = True
            except Exception:
                pass

    log.info("Photo op captured: %s", fname)
    return wsl_path


def convert_mission_screenshots(
    raw_pngs: list[Path],
    run_id: str,
    *,
    use_env_run_id: bool = True,
    base_dir: Path | None = None,
    mission_dir: Path | None = None,
) -> Path | None:
    """Convert raw mission PNGs to lossless WebP after mission exit and clean up temp PNGs."""
    existing = _wait_for_pngs_ready(raw_pngs)
    if not existing:
        return None

    eff_run_id = resolve_photo_run_id(run_id, use_env=use_env_run_id)
    dest_base = resolve_screenshot_dir(
        base_dir=base_dir,
        mission_dir=mission_dir,
        use_env=use_env_run_id,
    )
    dest_dir = dest_base / eff_run_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    converted = 0

    for png in existing:
        if ffmpeg:
            out_webp = dest_dir / f"{png.stem}.webp"
            res = subprocess.run(
                [ffmpeg, "-y", "-loglevel", "error", "-i", str(png), "-c:v", "libwebp", "-lossless", "1", str(out_webp)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            if res.returncode == 0 and out_webp.is_file():
                converted += 1
                try:
                    png.unlink()
                except OSError:
                    pass
                continue
            log.warning("ffmpeg WebP conversion failed for %s: %s", png.name, res.stderr.strip())
        # Fallback: copy raw PNG if ffmpeg unavailable or failed.
        try:
            shutil.move(str(png), str(dest_dir / png.name))
            converted += 1
        except OSError as exc:
            log.warning("Could not archive raw screenshot %s: %s", png.name, exc)

    # Remove empty staging dir if all files moved/converted.
    tmp_dir = existing[0].parent
    try:
        if tmp_dir.is_dir() and not any(tmp_dir.iterdir()):
            tmp_dir.rmdir()
    except OSError:
        pass

    if converted:
        log.info("Archived %d mission photo(s) (lossless WebP) -> %s", converted, dest_dir)
        return dest_dir
    return None


def convert_mission_screenshots_async(
    raw_pngs: list[Path],
    run_id: str,
    *,
    use_env_run_id: bool = False,
    base_dir: Path | None = None,
    mission_dir: Path | None = None,
) -> threading.Thread:
    """Convert captured PNGs to lossless WebP on a background daemon thread."""
    pngs = list(raw_pngs)

    def _worker() -> None:
        try:
            convert_mission_screenshots(
                pngs,
                run_id,
                use_env_run_id=use_env_run_id,
                base_dir=base_dir,
                mission_dir=mission_dir,
            )
        except Exception as exc:
            log.warning("Background screenshot conversion failed for %s: %s", run_id, exc)

    thread = threading.Thread(
        target=_worker,
        daemon=True,
        name=f"photo-webp-{_slug(run_id)[:24]}",
    )
    thread.start()
    return thread
