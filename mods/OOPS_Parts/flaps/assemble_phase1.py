#!/usr/bin/env python3
"""Assemble Phase 1 Blender renders for AF-50 'Peregrine' (5.0 m) into sheets & ping-pong GIF.

Uses system ``/usr/bin/ffmpeg`` with ``:expansion=none`` on every ``drawtext`` filter
and 2-pass ``palettegen``/``paletteuse`` for crisp GIF assembly.

Usage:
    .venv/bin/python mods/OOPS_Parts/flaps/assemble_phase1.py
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile

_ROOT = Path(__file__).resolve().parents[3]
FRAMES_DIR = _ROOT / "mods" / "OOPS_Parts" / "flaps" / "out" / "frames"
RENDERS_DIR = _ROOT / "mods" / "OOPS_Parts" / "flaps" / "renders"

OUT_DEPLOY_GRID = RENDERS_DIR / "p1_01_deploy_grid.png"
OUT_MACRO_SHEET = RENDERS_DIR / "p1_02_hinge_shroud_macro.png"
OUT_DEPLOY_GIF = RENDERS_DIR / "p1_03_deploy_anim.gif"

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
    title_size: int = 16,
    sub_size: int = 12,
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
            f":expansion=none:fontcolor=0xEEF2F7:fontsize={title_size}"
            f":x=14:y=11"
        ),
    ]
    if subtext:
        s_file = tmp_dir / f"{tag}_s.txt"
        s_file.write_text(subtext, encoding="utf-8")
        filters.append(
            f"drawtext=fontfile='{_esc(Path(font_mono))}'"
            f":textfile='{_esc(s_file)}'"
            f":expansion=none:fontcolor=0x94A6BA:fontsize={sub_size}:x=w-tw-14:y=13"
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
                    img,
                    ttl,
                    sub,
                    tmp / f"tile_{idx}.png",
                    tile_w=tile_w,
                    tile_h=tile_h,
                    header_h=header_h,
                    font_bold=font_bold,
                    font_mono=font_mono,
                    tmp_dir=tmp,
                    tag=f"t{idx}",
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
            f":expansion=none:fontcolor=0xF3F6FA:fontsize=22:x={pad_outer}:y=12,"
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


def _build_ping_pong_gif(
    forward_angles: list[int],
    out_gif: Path,
    *,
    font_bold: str,
    font_mono: str,
) -> None:
    seq_indices = list(range(len(forward_angles))) + list(range(len(forward_angles) - 2, 0, -1))
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        bar_h = 44
        w, h = 720, 540
        for step_idx, src_idx in enumerate(seq_indices):
            deg = forward_angles[src_idx]
            pct = round(100.0 * deg / 85.0)
            phase_txt = (
                "RETRACTED (FOLDED DORSAL)" if deg == 0
                else "DEPLOYED (FLAT BROADSIDE)" if deg >= 85
                else "SKYDIVER TRIM" if 38 <= deg <= 52
                else "ACTUATING"
            )
            t_file = tmp / f"g_{step_idx}_t.txt"
            s_file = tmp / f"g_{step_idx}_s.txt"
            t_file.write_text(f"AF-50A 'PEREGRINE' (5.0m) — {phase_txt}", encoding="utf-8")
            s_file.write_text(f"DEPLOY {deg:02d} deg ({pct:3d}%)  |  INTERNAL ROTARY HINGE", encoding="utf-8")
            src = FRAMES_DIR / f"gif_{src_idx:02d}.png"
            dst = tmp / f"frame_{step_idx:03d}.png"
            vf = ",".join([
                f"scale={w}:{h}:flags=lanczos",
                f"pad={w}:{h + bar_h}:0:{bar_h}:color=0x15181F",
                f"drawbox=x=0:y={bar_h - 1}:w={w}:h=1:color=0x333D4D:t=fill",
                (
                    f"drawtext=fontfile='{_esc(Path(font_bold))}'"
                    f":textfile='{_esc(t_file)}':expansion=none"
                    f":fontcolor=0xEEF2F7:fontsize=14:x=12:y=14"
                ),
                (
                    f"drawtext=fontfile='{_esc(Path(font_mono))}'"
                    f":textfile='{_esc(s_file)}':expansion=none"
                    f":fontcolor=0x90A8C4:fontsize=12:x=w-tw-12:y=15"
                ),
            ])
            _run_ffmpeg(["-i", str(src), "-vf", vf, "-frames:v", "1", str(dst)])

        palette = tmp / "palette.png"
        _run_ffmpeg([
            "-framerate", "12",
            "-i", str(tmp / "frame_%03d.png"),
            "-vf", "palettegen=max_colors=224:stats_mode=diff",
            str(palette),
        ])
        _run_ffmpeg([
            "-framerate", "12",
            "-i", str(tmp / "frame_%03d.png"),
            "-i", str(palette),
            "-lavfi", "paletteuse=dither=bayer:bayer_scale=3",
            "-loop", "0",
            str(out_gif),
        ])


def main() -> None:
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    font_bold = _find_font(FONT_BOLD_CANDIDATES)
    font_mono = _find_font(FONT_MONO_CANDIDATES)
    manifest = json.loads((FRAMES_DIR / "manifest.json").read_text(encoding="utf-8"))

    aft = manifest["af50_aft_audit"]
    fwd = manifest["af50_fwd_audit"]

    _build_2x2_sheet(
        [
            (FRAMES_DIR / "deploy_00.png", "1. 0 deg RETRACTED (FOLDED DORSAL)", "Ascent / Landing | Brakes OFF"),
            (FRAMES_DIR / "deploy_30.png", "2. 30 deg PARTIAL DEPLOY", "35% Travel | Transition"),
            (FRAMES_DIR / "deploy_45.png", "3. 45 deg SKYDIVER TRIM", "53% Travel | Bidirectional Control"),
            (FRAMES_DIR / "deploy_85.png", "4. 85 deg FULL BROADSIDE", "100% Brakes ON | Peak Cd = 2.4"),
        ],
        OUT_DEPLOY_GRID,
        banner_title="OOPS AEROSPACE — AF-50 'PEREGRINE' (5.0m) PHASE 1 BLOCKOUT: 4-STATE DEPLOYMENT",
        banner_sub=(
            f"5.0m SSTO Context (Fwd L/R + Aft L/R) | Aft/Fwd Area 1.92:1 | "
            f"Min Hull Clearance: {aft['min_blade_hull_clearance_m']*1000:.1f}mm (Aft) / "
            f"{fwd['min_blade_hull_clearance_m']*1000:.1f}mm (Fwd)"
        ),
        tile_w=840,
        tile_h=920,
        header_h=40,
        font_bold=font_bold,
        font_mono=font_mono,
    )

    _build_2x2_sheet(
        [
            (FRAMES_DIR / "macro_windward_cheek.png", "A. WINDWARD TEARDROP SHROUD, CHEEK & SEAL (85 deg)", "Exact R=2.50m Saddle | 12.0mm Cheek Gap"),
            (FRAMES_DIR / "macro_dorsal_hinge.png", "B. DORSAL ROUNDED TEARDROP DOME & ROTARY HINGE (45 deg)", "6+7 Ti-6Al-4V Knuckles | Sealed Rotary Drive"),
            (FRAMES_DIR / "macro_axial_kinematics.png", "C. AXIAL CROSS-SECTION SWEEP (0 / 45 / 85 deg)", "Steel=0 deg | Blue=45 deg | Gold=85 deg"),
            (FRAMES_DIR / "macro_chiral_pairs.png", "D. CHIRAL L/R PAIRS: AF-50F FWD & AF-50A AFT", "6.36 m^2 Fwd vs 12.24 m^2 Aft | 0 Collisions"),
        ],
        OUT_MACRO_SHEET,
        banner_title="OOPS AEROSPACE — AF-50 'PEREGRINE' PHASE 1 ROUNDED TEARDROP SHROUD & ROTARY KINEMATICS",
        banner_sub=(
            f"Pure Stock ModuleAeroSurface Rotation (0 External Arms) | "
            f"Min Hull Clear: {aft['min_blade_hull_clearance_m']*1000:.1f}mm | "
            f"Dorsal Dome Clear: {aft['min_dorsal_collar_clearance_m']*1000:.1f}mm | "
            f"Cheek Gap: {aft['min_cheek_radial_clearance_m']*1000:.1f}mm"
        ),
        tile_w=920,
        tile_h=690,
        header_h=40,
        font_bold=font_bold,
        font_mono=font_mono,
    )

    _build_ping_pong_gif(
        manifest["gif_forward_angles"],
        OUT_DEPLOY_GIF,
        font_bold=font_bold,
        font_mono=font_mono,
    )

    print("Assembled Phase 1 sheets & GIF:")
    for p in (OUT_DEPLOY_GRID, OUT_MACRO_SHEET, OUT_DEPLOY_GIF):
        print(f"  {p} ({p.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
