#!/usr/bin/env python3
"""Assemble Phase 2 Cycles PBR Blender renders into final contact sheets.

Uses system ``ffmpeg`` (libfreetype with ``:expansion=none`` on all ``drawtext`` filters)
so it runs cleanly in ``.venv/bin/python`` with zero extra Python imaging dependencies.

Usage:
    .venv/bin/python mods/OOPS_Parts/blender/assemble_phase2.py
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile

_ROOT = Path(__file__).resolve().parents[3]
FRAMES_DIR = _ROOT / "mods" / "OOPS_Parts" / "blender" / "out" / "frames_p2"
CONCEPTS_DIR = _ROOT / "mods" / "OOPS_Parts" / "renders"

OUT_LEG_MACRO = CONCEPTS_DIR / "blender_p2_leg_macro.png"
OUT_FOOTPADS_PBR = CONCEPTS_DIR / "blender_p2_footpads_pbr.png"
OUT_LEG_COUNTS = CONCEPTS_DIR / "blender_p2_leg_counts_and_compact.png"

FONT_BOLD_CANDIDATES = (
    "/usr/share/fonts/fonts-go/Go-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)
FONT_MONO_CANDIDATES = (
    "/usr/share/fonts/fonts-go/Go-Mono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
)


def _find_font(candidates: tuple[str, ...]) -> str:
    for path in candidates:
        if Path(path).is_file():
            return path
    raise FileNotFoundError(f"No TrueType font found among: {candidates}")


def _run_ffmpeg(args: list[str]) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("ffmpeg binary not found in PATH")
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *args]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({res.returncode}): {res.stderr.strip()}")


def _escape_ff_path(p: Path) -> str:
    """Escape a path for ffmpeg filter option values."""
    return str(p).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _stamp_single_panel(
    img_path: Path,
    out_path: Path,
    *,
    title: str,
    subtext: str,
    width: int,
    height: int,
    header_h: int,
    font_bold: str,
    font_mono: str,
    tmp_dir: Path,
    tag: str,
) -> Path:
    """Pad one rendered image with a crisp dark title/telemetry header bar."""
    if not img_path.is_file():
        raise FileNotFoundError(f"Missing rendered frame: {img_path}")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    total_h = height + header_h

    title_txt = tmp_dir / f"{tag}_title.txt"
    title_txt.write_text(title, encoding="utf-8")

    filters = [
        f"scale={width}:{height}:flags=lanczos",
        f"pad={width}:{total_h}:0:{header_h}:color=0x14171E",
        f"drawbox=x=0:y={header_h - 1}:w={width}:h=1:color=0x303846:t=fill",
        (
            f"drawtext=fontfile='{_escape_ff_path(Path(font_bold))}'"
            f":textfile='{_escape_ff_path(title_txt)}'"
            f":expansion=none:fontcolor=0xEEF2F7:fontsize=16:x=14:y=11"
        ),
    ]
    if subtext:
        sub_txt = tmp_dir / f"{tag}_sub.txt"
        sub_txt.write_text(subtext, encoding="utf-8")
        filters.append(
            f"drawtext=fontfile='{_escape_ff_path(Path(font_mono))}'"
            f":textfile='{_escape_ff_path(sub_txt)}'"
            f":expansion=none:fontcolor=0x94A6BA:fontsize=12:x=w-tw-14:y=13"
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg(["-i", str(img_path), "-vf", ",".join(filters), "-frames:v", "1", str(out_path)])
    return out_path


def _build_1x2_sheet(
    tiles: list[tuple[Path, str, str]],
    out_path: Path,
    *,
    tile_w: int,
    tile_h: int,
    header_h: int,
    font_bold: str,
    font_mono: str,
    tmp_dir: Path,
) -> None:
    """Stamp 2 side-by-side comparison panels with dark headers and stitch into a 1x2 sheet."""
    if len(tiles) != 2:
        raise ValueError(f"Expected 2 tiles for 1x2 sheet, got {len(tiles)}")

    tmp_dir.mkdir(parents=True, exist_ok=True)
    total_tile_h = tile_h + header_h
    labeled_paths: list[Path] = []
    for idx, (img_path, title, subtext) in enumerate(tiles):
        labeled = _stamp_single_panel(
            img_path,
            tmp_dir / f"pair_{idx}_labeled.png",
            title=title,
            subtext=subtext,
            width=tile_w,
            height=tile_h,
            header_h=header_h,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp_dir,
            tag=f"pair_{idx}",
        )
        labeled_paths.append(labeled)

    filter_complex = (
        "[0:v][1:v]hstack=inputs=2[pair];"
        f"[pair]drawbox=x={tile_w - 1}:y=0:w=2:h={total_tile_h}:color=0x303846:t=fill[out]"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg(
        [
            "-i", str(labeled_paths[0]),
            "-i", str(labeled_paths[1]),
            "-filter_complex", filter_complex,
            "-map", "[out]",
            "-frames:v", "1",
            str(out_path),
        ]
    )


def _build_2x2_sheet(
    tiles: list[tuple[Path, str, str]],
    out_path: Path,
    *,
    tile_w: int,
    tile_h: int,
    header_h: int,
    font_bold: str,
    font_mono: str,
    tmp_dir: Path,
) -> None:
    """Stamp each tile with a crisp dark title/telemetry header and stitch into a 2x2 grid."""
    if len(tiles) != 4:
        raise ValueError(f"Expected 4 tiles for 2x2 sheet, got {len(tiles)}")

    tmp_dir.mkdir(parents=True, exist_ok=True)
    total_tile_h = tile_h + header_h
    labeled_paths: list[Path] = []
    for idx, (img_path, title, subtext) in enumerate(tiles):
        labeled = _stamp_single_panel(
            img_path,
            tmp_dir / f"tile_{idx}_labeled.png",
            title=title,
            subtext=subtext,
            width=tile_w,
            height=tile_h,
            header_h=header_h,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp_dir,
            tag=f"tile_{idx}",
        )
        labeled_paths.append(labeled)

    full_w = tile_w * 2
    full_h = total_tile_h * 2
    filter_complex = (
        "[0:v][1:v][2:v][3:v]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0[grid];"
        f"[grid]drawbox=x={tile_w - 1}:y=0:w=2:h={full_h}:color=0x303846:t=fill,"
        f"drawbox=x=0:y={total_tile_h - 1}:w={full_w}:h=2:color=0x303846:t=fill[out]"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg(
        [
            "-i", str(labeled_paths[0]),
            "-i", str(labeled_paths[1]),
            "-i", str(labeled_paths[2]),
            "-i", str(labeled_paths[3]),
            "-filter_complex", filter_complex,
            "-map", "[out]",
            "-frames:v", "1",
            str(out_path),
        ]
    )


def assemble_phase2_from_dir(
    frames_dir: Path = FRAMES_DIR,
    out_dir: Path = CONCEPTS_DIR,
) -> tuple[Path, Path, Path]:
    """Assemble Phase 2 leg finish comparison (1600x640), PBR footpads (1600x1000), and leg-counts/compact (1600x1000)."""
    manifest_path = frames_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing {manifest_path} — run Blender render_phase2.py first.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    font_bold = _find_font(FONT_BOLD_CANDIDATES)
    font_mono = _find_font(FONT_MONO_CANDIDATES)

    out_macro = out_dir / OUT_LEG_MACRO.name
    out_fp = out_dir / OUT_FOOTPADS_PBR.name
    out_counts = out_dir / OUT_LEG_COUNTS.name

    with tempfile.TemporaryDirectory(prefix="alr_phase2_") as td:
        tmp_dir = Path(td)

        # 1. Side-by-Side Leg Macro Finish Comparison (1600x640 = 2x 800x600 + 40px header)
        if "leg_macro_panels" in manifest and len(manifest["leg_macro_panels"]) == 2:
            macro_tiles: list[tuple[Path, str, str]] = [
                (
                    frames_dir / str(e["file"]),
                    str(e["title"]),
                    str(e.get("subtext", "")),
                )
                for e in manifest["leg_macro_panels"]
            ]
            _build_1x2_sheet(
                macro_tiles,
                out_macro,
                tile_w=800,
                tile_h=600,
                header_h=40,
                font_bold=font_bold,
                font_mono=font_mono,
                tmp_dir=tmp_dir / "macro",
            )
        else:
            lm = manifest["leg_macro"]
            _stamp_single_panel(
                frames_dir / str(lm["file"]),
                out_macro,
                title=str(lm["title"]),
                subtext=str(lm.get("subtext", "")),
                width=1200,
                height=800,
                header_h=40,
                font_bold=font_bold,
                font_mono=font_mono,
                tmp_dir=tmp_dir / "macro",
                tag="leg_macro",
            )

        # 2. 4-Panel PBR Footpad Macro Sheet (1600x1000 = 2x2 of 800x460 + 40px header)
        fp_tiles: list[tuple[Path, str, str]] = [
            (
                frames_dir / str(e["file"]),
                str(e["title"]),
                str(e.get("subtext", "ALR-25 Cycles PBR")),
            )
            for e in manifest["footpads"]
        ]
        _build_2x2_sheet(
            fp_tiles,
            out_fp,
            tile_w=800,
            tile_h=460,
            header_h=40,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp_dir / "fp",
        )

        # 3. 4-Panel 3/4/6-Leg & Compact Rimless Close-Up Sheet (1600x1000)
        sc_tiles: list[tuple[Path, str, str]] = [
            (
                frames_dir / str(e["file"]),
                str(e["title"]).replace("COMPACT RIMLESS CLOSE-UP", "COMPACT RIMLESS"),
                str(e.get("subtext", "")),
            )
            for e in manifest["showcase"]
        ]
        _build_2x2_sheet(
            sc_tiles,
            out_counts,
            tile_w=800,
            tile_h=460,
            header_h=40,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp_dir / "showcase",
        )

    return out_macro, out_fp, out_counts


def main() -> int:
    out_macro, out_fp, out_counts = assemble_phase2_from_dir()
    print(f"[Phase 2 Assemble] Wrote {out_macro}")
    print(f"[Phase 2 Assemble] Wrote {out_fp}")
    print(f"[Phase 2 Assemble] Wrote {out_counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
