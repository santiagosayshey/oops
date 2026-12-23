#!/usr/bin/env python3
"""Assemble Phase 1 Rev 2 Blender renders for OOPS `PRS` Hero Pair into contact sheets & extraction GIF.

Uses system ``/usr/bin/ffmpeg`` with ``:expansion=none`` on every ``drawtext`` filter
and 2-pass ``palettegen``/``paletteuse`` (``stats_mode=full``) for crisp GIF assembly.

Usage:
    .venv/bin/python mods/OOPS_Parts/parachutes/assemble_phase1.py
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile

_ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = _ROOT / "mods" / "OOPS_Parts" / "parachutes" / "out"
FRAMES_DIR = OUT_DIR / "frames"
RENDERS_DIR = _ROOT / "mods" / "OOPS_Parts" / "parachutes" / "renders"

OUT_RM1_GRID = RENDERS_DIR / "p1_01_rm1_4state_grid.png"
OUT_MI12_GRID = RENDERS_DIR / "p1_02_mi12_4state_grid.png"
OUT_MACROS = RENDERS_DIR / "p1_03_macros_and_clearances.png"
OUT_GIF = RENDERS_DIR / "p1_04_hatch_anim.gif"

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
    ffmpeg = shutil.which("ffmpeg") or "/usr/bin/ffmpeg"
    if not Path(ffmpeg).is_file():
        raise RuntimeError("ffmpeg binary not found")
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *args]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({res.returncode}): {res.stderr.strip()}")


def _esc(p: Path) -> str:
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
            f"drawtext=fontfile='{_esc(Path(font_bold))}'"
            f":textfile='{_esc(t_file)}'"
            f":expansion=none:fontcolor=0xEEF2F7:fontsize=16:x=14:y=11"
        ),
    ]
    if subtext:
        s_file = tmp_dir / f"{tag}_s.txt"
        s_file.write_text(subtext, encoding="utf-8")
        filters.append(
            f"drawtext=fontfile='{_esc(Path(font_mono))}'"
            f":textfile='{_esc(s_file)}'"
            f":expansion=none:fontcolor=0x94A6BA:fontsize=12:x=w-tw-14:y=13"
        )

    _run_ffmpeg(["-i", str(img_path), "-vf", ",".join(filters), "-frames:v", "1", str(out_path)])
    return out_path


def _build_2x2_sheet(
    tiles: list[tuple[Path, str, str]],
    out_path: Path,
    *,
    banner_title: str,
    banner_sub: str,
    tile_w: int,
    tile_h: int,
    header_h: int,
    font_bold: str,
    font_mono: str,
) -> None:
    banner_h = 64
    gap = 12
    pad_outer = 14
    cell_h = tile_h + header_h
    total_w = 2 * tile_w + gap + 2 * pad_outer
    total_h = banner_h + 2 * cell_h + gap + 2 * pad_outer

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        stamped: list[Path] = []
        for idx, (img, ttl, sub) in enumerate(tiles):
            stamped.append(
                _stamp_tile(
                    img, ttl, sub, tmp / f"tile_{idx}.png",
                    tile_w=tile_w, tile_h=tile_h, header_h=header_h,
                    font_bold=font_bold, font_mono=font_mono, tmp_dir=tmp, tag=f"t{idx}",
                )
            )

        bt_file = tmp / "banner_t.txt"
        bs_file = tmp / "banner_s.txt"
        bt_file.write_text(banner_title, encoding="utf-8")
        bs_file.write_text(banner_sub, encoding="utf-8")

        x0 = pad_outer
        x1 = pad_outer + tile_w + gap
        y0 = banner_h + pad_outer
        y1 = y0 + cell_h + gap

        fc = (
            f"[0:v]drawbox=x=0:y=0:w={total_w}:h={banner_h}:color=0x151A22:t=fill,"
            f"drawbox=x=0:y={banner_h - 2}:w={total_w}:h=2:color=0x384354:t=fill,"
            f"drawtext=fontfile='{_esc(Path(font_bold))}':textfile='{_esc(bt_file)}'"
            f":expansion=none:fontcolor=0xF3F6FA:fontsize=21:x={pad_outer}:y=11,"
            f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(bs_file)}'"
            f":expansion=none:fontcolor=0x90A4BC:fontsize=13:x={pad_outer}:y=40[b0];"
            f"[b0][1:v]overlay={x0}:{y0}[b1];"
            f"[b1][2:v]overlay={x1}:{y0}[b2];"
            f"[b2][3:v]overlay={x0}:{y1}[b3];"
            f"[b3][4:v]overlay={x1}:{y1}[out]"
        )

        _run_ffmpeg([
            "-f", "lavfi", "-i", f"color=c=0x0E1117:s={total_w}x{total_h}:d=1",
            "-i", str(stamped[0]),
            "-i", str(stamped[1]),
            "-i", str(stamped[2]),
            "-i", str(stamped[3]),
            "-filter_complex", fc,
            "-map", "[out]",
            "-frames:v", "1",
            str(out_path),
        ])


def _build_extraction_gif(
    gif_seq: list[dict],
    out_path: Path,
    *,
    font_bold: str,
    font_mono: str,
) -> None:
    panel_w, panel_h = 520, 440
    header_h = 48
    gap = 8
    total_w = 2 * panel_w + gap
    total_h = panel_h + header_h

    # Forward extraction + hold + clean repack reverse (indices 0..N-1 + N-3..0)
    n = len(gif_seq)
    seq = list(range(n)) + list(range(n - 3, 0, -2))

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for out_i, src_i in enumerate(seq):
            item = gif_seq[src_i]
            hdr_t = tmp / f"ht_{out_i}.txt"
            hdr_s = tmp / f"hs_{out_i}.txt"
            hdr_t.write_text(
                "PRS-RM1 (0.065m Faceted Cartridge)  |  PRS-MI12 (0.20m Wafer · Honest Side Exit)",
                encoding="utf-8",
            )
            hdr_s.write_text(
                f"Stage: {item['label']}   |   LED: {item['led'].upper()}   |   Visual-Scale Canopy Extraction",
                encoding="utf-8",
            )

            f_rm1 = FRAMES_DIR / f"gif_rm1_{src_i:02d}.png"
            f_mi12 = FRAMES_DIR / f"gif_mi12_{src_i:02d}.png"
            comp = tmp / f"frame_{out_i:03d}.png"
            fc = (
                f"[0:v]drawbox=x=0:y=0:w={total_w}:h={header_h}:color=0x151A22:t=fill,"
                f"drawbox=x=0:y={header_h - 1}:w={total_w}:h=1:color=0x384354:t=fill,"
                f"drawtext=fontfile='{_esc(Path(font_bold))}':textfile='{_esc(hdr_t)}'"
                f":expansion=none:fontcolor=0xF3F6FA:fontsize=15:x=12:y=7,"
                f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(hdr_s)}'"
                f":expansion=none:fontcolor=0x90A4BC:fontsize=12:x=12:y=28[b0];"
                f"[b0][1:v]overlay=0:{header_h}[b1];"
                f"[b1][2:v]overlay={panel_w + gap}:{header_h}[out]"
            )
            _run_ffmpeg([
                "-f", "lavfi", "-i", f"color=c=0x0E1117:s={total_w}x{total_h}:d=1",
                "-i", str(f_rm1),
                "-i", str(f_mi12),
                "-filter_complex", fc,
                "-map", "[out]",
                "-frames:v", "1",
                str(comp),
            ])

        palette = tmp / "palette.png"
        pattern = str(tmp / "frame_%03d.png")
        _run_ffmpeg([
            "-framerate", "5", "-i", pattern,
            "-vf", "palettegen=max_colors=256:stats_mode=full",
            str(palette),
        ])
        _run_ffmpeg([
            "-framerate", "5", "-i", pattern,
            "-i", str(palette),
            "-lavfi", "paletteuse=dither=bayer:bayer_scale=3",
            "-loop", "0",
            str(out_path),
        ])


def main() -> None:
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    font_bold = _find_font(FONT_BOLD_CANDIDATES)
    font_mono = _find_font(FONT_MONO_CANDIDATES)

    meta_path = OUT_DIR / "phase1_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    gif_seq = meta.get("gif_sequence", [])

    _build_2x2_sheet(
        [
            (FRAMES_DIR / "rm1_s1_stowed.png", "1. STOWED (0 deg)", "0.065m Faceted Cartridge | LED: Standby"),
            (FRAMES_DIR / "rm1_s2_open_packed.png", "2. HATCH OPEN · PACKED (105 deg)", f"LED: Orange | {meta.get('rm1_fill_pct', '86.2')}% Tight Dish Fill"),
            (FRAMES_DIR / "rm1_s3_deployed.png", "3. DEPLOYED · STREAMING CANOPY", "LED: Green | Visual-Scale DGB Dome"),
            (FRAMES_DIR / "rm1_s4_cut_empty.png", "4. CUT · COMPACT MORTAR DISH", "LED: Off | Piston Plate + Shackle"),
        ],
        OUT_RM1_GRID,
        banner_title="OOPS PRS-RM1 'Levante' (Rev 2) — Compact Faceted Mortar Cartridge (0.24 x 0.44 x 0.065 m)",
        banner_sub=(
            f"40% Slimmer Faceted Profile | Min Flat Hull Clear: {meta.get('rm1_flat_clear_mm', '?')} mm "
            f"| Tight Mortar Fill: {meta.get('rm1_fill_pct', '?')}% | Cycles CPU AgX"
        ),
        tile_w=860, tile_h=650, header_h=40, font_bold=font_bold, font_mono=font_mono,
    )

    _build_2x2_sheet(
        [
            (FRAMES_DIR / "mi12_s1_stowed.png", "1. STOWED (0 deg)", "0.20m Wafer < 0.283m Port"),
            (FRAMES_DIR / "mi12_s2_open_packed.png", "2. HATCH OPEN · PACKED (105 deg)", f"LED: Orange | {meta.get('mi12_fill_pct', '84.5')}% Tight ±32 deg Pocket"),
            (FRAMES_DIR / "mi12_s3_deployed.png", "3. DEPLOYED · HONEST SIDE EXIT", "LED: Green | 5 deg Hang Cant"),
            (FRAMES_DIR / "mi12_s4_cut_empty.png", "4. CUT · COMPACT BAY + FAIRLEAD", "LED: Off | Zero Wall Clip"),
        ],
        OUT_MI12_GRID,
        banner_title="OOPS PRS-MI12 'Alize' (Rev 2) — Ultra-Slim Wafer & Single-Side Exit Riser (1.25 x 0.20 m)",
        banner_sub=(
            f"Below Live dockingPort2 (+0.2829m) | 0.66m FreeIva | Single-Side Riser Clear: "
            f"+{meta.get('mi12_riser_base_mm', '?')} mm Base / +{meta.get('mi12_riser_top_mm', '?')} mm Top Rim"
        ),
        tile_w=860, tile_h=650, header_h=40, font_bold=font_bold, font_mono=font_mono,
    )

    _build_2x2_sheet(
        [
            (FRAMES_DIR / "macro_01_rm1_hinge_clear.png", "A. RM1 FACETED PROFILE & HULL GAP", "0.065m Thin | 47.4mm Flat Clear | Flush Pin"),
            (FRAMES_DIR / "macro_02_rm1_bay_led.png", "B. RM1 COMPACT MORTAR DISH & LED", "LED: Blue (Semi) | Piston Plate + Shackle"),
            (FRAMES_DIR / "macro_03_mi12_top_freeiva.png", "C. MI12 TOP ORTHO · 0.66m FREEIVA", "Compact ±32 deg Doors | 15.7mm Rim Clear"),
            (FRAMES_DIR / "macro_04_mi12_side_stackup.png", "D. MI12 SIDE ELEV · HONEST EXIT PROOF", "Open +Y Mouth -> Stainless Fairlead -> 5 deg"),
        ],
        OUT_MACROS,
        banner_title="OOPS PRS Phase 1 Rev 2 — Faceted Cartridge Macros, Tight Dishes & Honest Single-Side Exit",
        banner_sub="Zero Bulky Hinge Blisters | ~85% Tight Bay Fill | Zero Through-Wall Risers | Zero dockingPort2 Clashes",
        tile_w=860, tile_h=650, header_h=40, font_bold=font_bold, font_mono=font_mono,
    )

    _build_extraction_gif(gif_seq, OUT_GIF, font_bold=font_bold, font_mono=font_mono)
    print(f"Assembled Phase 1 Rev 2 sheets & extraction GIF in {RENDERS_DIR}")


if __name__ == "__main__":
    main()
