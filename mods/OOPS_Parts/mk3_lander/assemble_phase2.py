#!/usr/bin/env python3
"""Assemble Phase 2 Cycles PBR look-dev contact sheets for the Mk3 Lander Can.

Uses system ``/usr/bin/ffmpeg`` with ``:expansion=none`` on every ``drawtext`` filter.
All outputs stay strictly inside ``mods/OOPS_Parts/mk3_lander/renders/``.

Usage:
    .venv/bin/python mods/OOPS_Parts/mk3_lander/assemble_phase2.py
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile

_ROOT = Path(__file__).resolve().parents[3]
MOD_DIR = _ROOT / "mods" / "OOPS_Parts" / "mk3_lander"
FRAMES_DIR = MOD_DIR / "out" / "frames_p2"
RENDERS_DIR = MOD_DIR / "renders"

OUT_SHEET1 = RENDERS_DIR / "p2_01_exterior_pbr_and_restock_parity.png"
OUT_SHEET2 = RENDERS_DIR / "p2_02_microhardware_pbr_macro.png"
OUT_SHEET3 = RENDERS_DIR / "p2_03_iva_pbr_and_gauges.png"
OUT_SHEET4 = RENDERS_DIR / "p2_04_easter_eggs_closeup.png"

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
    for p in candidates:
        if Path(p).is_file():
            return p
    raise FileNotFoundError(f"No TrueType font found among: {candidates}")


def _run_ffmpeg(args: list[str]) -> None:
    ffmpeg = shutil.which("ffmpeg") or "/usr/bin/ffmpeg"
    if not Path(ffmpeg).is_file():
        raise RuntimeError("ffmpeg binary not found")
    res = subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *args], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({res.returncode}): {res.stderr.strip()}")


def _esc(p: Path | str) -> str:
    return str(p).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _stamp_tile(
    img_path: Path,
    title: str,
    subtext: str,
    out_path: Path,
    *,
    tile_w: int,
    tile_h: int,
    header_h: int,
    font_bold: str,
    font_mono: str,
    tmp_dir: Path,
    tag: str,
) -> Path:
    if not img_path.is_file():
        raise FileNotFoundError(f"Missing rendered frame: {img_path}")
    total_h = tile_h + header_h
    t_file = tmp_dir / f"{tag}_t.txt"
    t_file.write_text(title, encoding="utf-8")

    filters = [
        f"scale={tile_w}:{tile_h}:flags=lanczos",
        f"pad={tile_w}:{total_h}:0:{header_h}:color=0x15181F",
        f"drawbox=x=0:y={header_h - 1}:w={tile_w}:h=1:color=0x2F3643:t=fill",
        (
            f"drawtext=fontfile='{_esc(font_bold)}'"
            f":textfile='{_esc(t_file)}'"
            ":expansion=none:fontcolor=0xEEF2F7:fontsize=14:x=12:y=11"
        ),
    ]
    if subtext:
        s_file = tmp_dir / f"{tag}_s.txt"
        s_file.write_text(subtext, encoding="utf-8")
        filters.append(
            f"drawtext=fontfile='{_esc(font_mono)}'"
            f":textfile='{_esc(s_file)}'"
            ":expansion=none:fontcolor=0x94A6BA:fontsize=11:x=w-tw-12:y=14"
        )

    _run_ffmpeg(["-i", str(img_path), "-vf", ",".join(filters), "-frames:v", "1", str(out_path)])
    return out_path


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
    if len(tiles) != 4:
        raise ValueError(f"Expected 4 tiles, got {len(tiles)}")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    total_h = tile_h + header_h
    labeled = [
        _stamp_tile(
            p, title, sub, tmp_dir / f"tile_{i}.png",
            tile_w=tile_w, tile_h=tile_h, header_h=header_h,
            font_bold=font_bold, font_mono=font_mono, tmp_dir=tmp_dir, tag=f"t{i}",
        )
        for i, (p, title, sub) in enumerate(tiles)
    ]
    full_w = tile_w * 2
    full_h = total_h * 2
    fc = (
        "[0:v][1:v][2:v][3:v]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0[grid];"
        f"[grid]drawbox=x={tile_w - 1}:y=0:w=2:h={full_h}:color=0x303846:t=fill,"
        f"drawbox=x=0:y={total_h - 1}:w={full_w}:h=2:color=0x303846:t=fill[out]"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg(
        [
            "-i", str(labeled[0]),
            "-i", str(labeled[1]),
            "-i", str(labeled[2]),
            "-i", str(labeled[3]),
            "-filter_complex", fc,
            "-map", "[out]",
            "-frames:v", "1",
            str(out_path),
        ]
    )


def main() -> int:
    manifest_path = FRAMES_DIR / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing {manifest_path} — run render_phase2.py first.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    font_bold = _find_font(FONT_BOLD_CANDIDATES)
    font_mono = _find_font(FONT_MONO_CANDIDATES)

    specs = (
        ("sheet1_panels", OUT_SHEET1, 840, 500, "s1"),
        ("sheet2_panels", OUT_SHEET2, 800, 500, "s2"),
        ("sheet3_panels", OUT_SHEET3, 840, 500, "s3"),
        ("sheet4_panels", OUT_SHEET4, 840, 500, "s4"),
    )
    with tempfile.TemporaryDirectory(prefix="mk3_p2_") as td:
        tmp = Path(td)
        for key, out_p, tw, th, tag in specs:
            tiles = [
                (FRAMES_DIR / str(e["file"]), str(e["title"]), str(e["sub"]))
                for e in manifest[key]
            ]
            _build_2x2_sheet(tiles, out_p, tile_w=tw, tile_h=th, header_h=40, font_bold=font_bold, font_mono=font_mono, tmp_dir=tmp / tag)
            print(f"[Mk3 Phase 2 Assemble] Wrote {out_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
