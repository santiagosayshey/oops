"""Native kRPC HUD-free photo ops & post-mission lossless WebP archiving."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import time

from .connection import FlightContext
from .log import ROOT_DIR, get_logger

log = get_logger("photo")

KSP_SCREENSHOTS_WSL = Path(
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/Screenshots"
)
KSP_SCREENSHOTS_WIN = (
    "C:/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/Screenshots"
)
ARCHIVE_SCREENSHOTS_DIR = ROOT_DIR / "screenshots"


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in text.strip().lower()).strip("_") or "shot"


def take_screenshot(
    ctx: FlightContext,
    run_id: str,
    index: int,
    label: str,
    *,
    hide_ui: bool = True,
    scale: int = 1,
) -> Path | None:
    """Temporarily hide HUD (F2 equivalent), capture a native KSP screenshot, and restore HUD."""
    fname = f"{index:02d}_{_slug(label)}.png"
    tmp_dir_wsl = KSP_SCREENSHOTS_WSL / "oops_tmp" / run_id
    try:
        tmp_dir_wsl.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.warning("Could not create screenshot staging dir %s: %s", tmp_dir_wsl, exc)
        return None

    win_path = f"{KSP_SCREENSHOTS_WIN}/oops_tmp/{run_id}/{fname}"
    wsl_path = tmp_dir_wsl / fname
    sc = ctx.sc
    was_visible = True
    try:
        was_visible = bool(sc.ui_visible)
        if hide_ui and was_visible:
            sc.ui_visible = False
            time.sleep(0.14)
        sc.screenshot(win_path, scale)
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


def convert_mission_screenshots(raw_pngs: list[Path], run_id: str) -> Path | None:
    """Convert raw mission PNGs to lossless WebP after mission exit and clean up temp PNGs."""
    existing = [p for p in raw_pngs if p.is_file()]
    if not existing:
        return None

    dest_dir = ARCHIVE_SCREENSHOTS_DIR / run_id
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
