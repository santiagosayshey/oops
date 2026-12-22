#!/usr/bin/env python3
"""Assemble Phase 2 Blender Cycles PBR renders for RHF-37 'Saltie' into final sheets & GIF.

Uses system ``/usr/bin/ffmpeg`` (always setting ``:expansion=none`` on every ``drawtext``
filter so ``%`` signs render literally) with 2-pass ``palettegen``/``paletteuse`` for GIFs.

Outputs in ``mods/OOPS_Parts/renders/fairings/``:
  - p2_01_four_finishes.png
  - p2_02_hinge_seam_pbr_macro.png
  - p2_03_ksp_stock_comparison.png
  - p2_04_flush_hinge_anim.gif

Usage:
    .venv/bin/python mods/OOPS_Parts/fairings/assemble_phase2.py
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

_ROOT = Path(__file__).resolve().parents[3]
FRAMES_DIR = _ROOT / "mods" / "OOPS_Parts" / "fairings" / "out" / "frames_p2"
RENDERS_DIR = _ROOT / "mods" / "OOPS_Parts" / "renders" / "fairings"

OUT_FOUR_FINISHES = RENDERS_DIR / "p2_01_four_finishes.png"
OUT_MACRO_SHEET = RENDERS_DIR / "p2_02_hinge_seam_pbr_macro.png"
OUT_KSP_COMP = RENDERS_DIR / "p2_03_ksp_stock_comparison.png"
OUT_FLUSH_GIF = RENDERS_DIR / "p2_04_flush_hinge_anim.gif"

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
    two_line_header: bool = False,
) -> Path:
    if not img_path.is_file():
        raise FileNotFoundError(f"Missing rendered frame: {img_path}")
    total_h = tile_h + header_h
    t_file = tmp_dir / f"{tag}_t.txt"
    t_file.write_text(title, encoding="utf-8")

    filters = [
        f"scale={tile_w}:{tile_h}:flags=lanczos",
        f"pad={tile_w}:{total_h}:0:{header_h}:color=0x141820",
        f"drawbox=x=0:y={header_h - 1}:w={tile_w}:h=1:color=0x303846:t=fill",
        (
            f"drawtext=fontfile='{_esc(Path(font_bold))}'"
            f":textfile='{_esc(t_file)}'"
            f":expansion=none:fontcolor=0xEEF2F7:fontsize={title_size}"
            f":x=14:y={9 if two_line_header else 12}"
        ),
    ]
    if subtext:
        s_file = tmp_dir / f"{tag}_s.txt"
        s_file.write_text(subtext, encoding="utf-8")
        if two_line_header:
            pos = f"x=14:y={header_h - sub_size - 8}"
        else:
            pos = "x=w-tw-14:y=14"
        filters.append(
            f"drawtext=fontfile='{_esc(Path(font_mono))}'"
            f":textfile='{_esc(s_file)}'"
            f":expansion=none:fontcolor=0x95A8BC:fontsize={sub_size}:{pos}"
        )

    _run_ffmpeg(["-i", str(img_path), "-vf", ",".join(filters), "-frames:v", "1", str(out_path)])
    return out_path


def _build_four_finishes_sheet(
    entries: list[dict[str, str]],
    out_path: Path,
    *,
    font_bold: str,
    font_mono: str,
    tmp_dir: Path,
) -> None:
    """4-across wide studio lineup (4 x 560x854 + 54px master banner = 2240x908)."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tile_w = 560
    tile_h = 800
    header_h = 54
    tile_total_h = tile_h + header_h

    stamped = [
        _stamp_tile(
            FRAMES_DIR / e["file"],
            e["title"],
            e["sub"],
            tmp_dir / f"fin_{i}.png",
            tile_w=tile_w,
            tile_h=tile_h,
            header_h=header_h,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp_dir,
            tag=f"fin_{i}",
            title_size=15,
            sub_size=11,
            two_line_header=True,
        )
        for i, e in enumerate(entries)
    ]

    full_w = tile_w * 4
    banner_h = 54
    final_h = tile_total_h + banner_h
    bt = tmp_dir / "banner_t.txt"
    bs = tmp_dir / "banner_s.txt"
    bt.write_text("RHF-37 'SALTIE' (3.75m, MEDIUM 2.0D) — ALL 4 B9PARTSWITCH CYCLES PBR FINISHES (25° CRACKED)", encoding="utf-8")
    bs.write_text("OPTION A FLUSH 7-KNUCKLE TI PIANO HINGE (0.0mm BUMP) | 24cm CONSTANT-GAUGE HEX TPS | CYCLES AgX -0.55", encoding="utf-8")

    fc = (
        "[0:v][1:v][2:v][3:v]hstack=inputs=4[row];"
        f"[row]drawbox=x={tile_w - 1}:y=0:w=2:h={tile_total_h}:color=0x343D4D:t=fill,"
        f"drawbox=x={tile_w * 2 - 1}:y=0:w=2:h={tile_total_h}:color=0x343D4D:t=fill,"
        f"drawbox=x={tile_w * 3 - 1}:y=0:w=2:h={tile_total_h}:color=0x343D4D:t=fill,"
        f"pad={full_w}:{final_h}:0:{banner_h}:color=0x0E1218,"
        f"drawbox=x=0:y={banner_h - 1}:w={full_w}:h=2:color=0x3D485A:t=fill,"
        f"drawtext=fontfile='{_esc(Path(font_bold))}':textfile='{_esc(bt)}':expansion=none:fontcolor=0xF2F6FA:fontsize=19:x=18:y=8,"
        f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(bs)}':expansion=none:fontcolor=0x8FA4BA:fontsize=12:x=18:y=32[out]"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg(
        [
            "-i", str(stamped[0]),
            "-i", str(stamped[1]),
            "-i", str(stamped[2]),
            "-i", str(stamped[3]),
            "-filter_complex", fc,
            "-map", "[out]",
            "-frames:v", "1",
            str(out_path),
        ]
    )


def _build_2x2_macro_sheet(
    entries: list[dict[str, str]],
    out_path: Path,
    *,
    font_bold: str,
    font_mono: str,
    tmp_dir: Path,
) -> None:
    """2x2 high-res PBR macro grid (2x 840x584 = 1680x1168)."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tile_w = 840
    tile_h = 540
    header_h = 44
    total_h = tile_h + header_h

    stamped = [
        _stamp_tile(
            FRAMES_DIR / e["file"],
            e["title"],
            e["sub"],
            tmp_dir / f"mac_{i}.png",
            tile_w=tile_w,
            tile_h=tile_h,
            header_h=header_h,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp_dir,
            tag=f"mac_{i}",
            title_size=15,
            sub_size=11,
            two_line_header=False,
        )
        for i, e in enumerate(entries)
    ]

    full_w = tile_w * 2
    full_h = total_h * 2
    fc = (
        "[0:v][1:v][2:v][3:v]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0[grid];"
        f"[grid]drawbox=x={tile_w - 1}:y=0:w=2:h={full_h}:color=0x343D4D:t=fill,"
        f"drawbox=x=0:y={total_h - 1}:w={full_w}:h=2:color=0x343D4D:t=fill[out]"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg(
        [
            "-i", str(stamped[0]),
            "-i", str(stamped[1]),
            "-i", str(stamped[2]),
            "-i", str(stamped[3]),
            "-filter_complex", fc,
            "-map", "[out]",
            "-frames:v", "1",
            str(out_path),
        ]
    )


def _build_ksp_comparison_sheet(
    comp: dict[str, object],
    out_path: Path,
    *,
    font_bold: str,
    font_mono: str,
    tmp_dir: Path,
) -> None:
    """Top: 4-stack full KSP fleet lineup (2080x964); Bottom: 2x flush-seam calibration close-ups (2080x564)."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    full_w = 2080
    top_img_h = 880
    top_hdr = 48
    top_ftr = 36
    top_total_h = top_hdr + top_img_h + top_ftr

    tt = tmp_dir / "comp_t.txt"
    ts = tmp_dir / "comp_s.txt"
    tt.write_text(
        "REAL KSP 3.75m FLEET COMPARISON — RHF-37 'SALTIE' ON IMPORTED RESTOCK S3-7200, CRYOTANKS H2-375-2 & ALR-37",
        encoding="utf-8",
    )
    ts.write_text(
        "IMPORTED VIA io_object_mu WITH GENUINE KSP .dds/.png TEXTURES | FLUSH 3.75m OML & ZERO HINGE BUMP",
        encoding="utf-8",
    )

    top_filters = [
        f"scale={full_w}:{top_img_h}:flags=lanczos",
        f"pad={full_w}:{top_total_h}:0:{top_hdr}:color=0x13171F",
        f"drawbox=x=0:y={top_hdr - 1}:w={full_w}:h=1:color=0x303846:t=fill",
        f"drawbox=x=0:y={top_hdr + top_img_h}:w={full_w}:h=1:color=0x303846:t=fill",
        f"drawtext=fontfile='{_esc(Path(font_bold))}':textfile='{_esc(tt)}':expansion=none:fontcolor=0xF2F6FA:fontsize=18:x=18:y=7",
        f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(ts)}':expansion=none:fontcolor=0x90A4BA:fontsize=12:x=18:y=29",
    ]

    # Stack X centers at x = -10.2, -3.4, +3.4, +10.2 m @ dist 47.5 m, lens 46 mm -> 55.87 px/m
    captions = list(comp["captions"])  # type: ignore[arg-type]
    col_centers = (470, 850, 1230, 1610)
    for idx, (cap, cx) in enumerate(zip(captions, col_centers)):
        cf = tmp_dir / f"cap_{idx}.txt"
        cf.write_text(str(cap), encoding="utf-8")
        top_filters.append(
            f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(cf)}':expansion=none"
            f":fontcolor=0xDCE5F0:fontsize=12:x={cx}-tw/2:y={top_hdr + top_img_h + 11}"
        )

    top_panel = tmp_dir / "comp_top.png"
    _run_ffmpeg(["-i", str(FRAMES_DIR / str(comp["fleet_file"])), "-vf", ",".join(top_filters), "-frames:v", "1", str(top_panel)])

    bot_w = 1040
    bot_h = 520
    bot_hdr = 54
    bot_l = _stamp_tile(
        FRAMES_DIR / str(comp["restock_seam_file"]),
        "SEAM & PAINT CHECK: STARSHIP TPS & RESTOCK WHITE ON REAL RESTOCK S3-7200",
        "restock-fueltank-375-2.mu + restock-fueltank-375-1.dds | EXACT 3.75m FLUSH FIT",
        tmp_dir / "comp_bl.png",
        tile_w=bot_w,
        tile_h=bot_h,
        header_h=bot_hdr,
        font_bold=font_bold,
        font_mono=font_mono,
        tmp_dir=tmp_dir,
        tag="cbl",
        title_size=14,
        sub_size=11,
        two_line_header=True,
    )
    bot_r = _stamp_tile(
        FRAMES_DIR / str(comp["cryo_seam_file"]),
        "SEAM & FINISH CHECK: DARK THERMAL & BARE STAINLESS ON REAL CRYOTANKS H2-375-2",
        "hydrogen-375-2.mu + hydrogen-common-truss/375-1/375-2.dds | ALR-37 DARK THERMAL & FLIGHT METAL",
        tmp_dir / "comp_br.png",
        tile_w=bot_w,
        tile_h=bot_h,
        header_h=bot_hdr,
        font_bold=font_bold,
        font_mono=font_mono,
        tmp_dir=tmp_dir,
        tag="cbr",
        title_size=14,
        sub_size=11,
        two_line_header=True,
    )

    bot_row = tmp_dir / "comp_bot.png"
    bot_tot_h = bot_h + bot_hdr
    _run_ffmpeg(
        [
            "-i", str(bot_l),
            "-i", str(bot_r),
            "-filter_complex",
            f"[0:v][1:v]hstack=inputs=2[r];[r]drawbox=x={bot_w - 1}:y=0:w=2:h={bot_tot_h}:color=0x343D4D:t=fill[out]",
            "-map", "[out]",
            "-frames:v", "1",
            str(bot_row),
        ]
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg(
        [
            "-i", str(top_panel),
            "-i", str(bot_row),
            "-filter_complex",
            f"[0:v][1:v]vstack=inputs=2[v];[v]drawbox=x=0:y={top_total_h - 1}:w={full_w}:h=2:color=0x3F4B5E:t=fill[out]",
            "-map", "[out]",
            "-frames:v", "1",
            str(out_path),
        ]
    )


def _build_flush_hinge_gif(
    gif_entries: list[dict[str, object]],
    out_path: Path,
    *,
    font_bold: str,
    font_mono: str,
    tmp_dir: Path,
    fps: int = 10,
) -> None:
    """Stamp PBR telemetry HUD onto 12 forward frames -> 24-frame ping-pong GIF (0 -> 90 -> 0 deg)."""
    if not gif_entries:
        raise ValueError("No gif_frames in manifest.json")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    stamped: list[Path] = []
    for idx, entry in enumerate(gif_entries):
        src = FRAMES_DIR / str(entry["file"])
        ang = int(entry["angle_deg"])
        act_l = float(entry["act_len_m"])
        eng = float(entry["engagement_pct"])
        z_min = float(entry["min_shell_z_m"])

        if ang == 0:
            phase = "SEALED FLUSH OML (0.0mm HINGE BUMP)"
        elif ang == 90:
            phase = "FULL OPEN — 100% CLEAR BORE"
        else:
            phase = "FLUSH 7-KNUCKLE PIANO HINGE"

        line1 = f"RHF-37 'Saltie' StarshipTPS (3.75m)  |  {ang:2d}°  {phase}"
        line2 = f"ANGLE {ang:2d}°/90°   ACTUATOR {act_l:.3f}m   ROD ENG {eng:4.1f}%   MIN SHELL Z +{z_min:.2f}m"

        t1 = tmp_dir / f"g_{idx:02d}_1.txt"
        t2 = tmp_dir / f"g_{idx:02d}_2.txt"
        t1.write_text(line1, encoding="utf-8")
        t2.write_text(line2, encoding="utf-8")

        dst = tmp_dir / f"g_{idx:02d}.png"
        vf = ",".join(
            [
                "scale=680:460:flags=lanczos",
                "pad=680:508:0:0:color=0x13171E",
                "drawbox=x=0:y=460:w=680:h=1:color=0x303846:t=fill",
                (
                    f"drawtext=fontfile='{_esc(Path(font_bold))}'"
                    f":textfile='{_esc(t1)}'"
                    ":expansion=none:fontcolor=0xEEF2F7:fontsize=14:x=12:y=466"
                ),
                (
                    f"drawtext=fontfile='{_esc(Path(font_mono))}'"
                    f":textfile='{_esc(t2)}'"
                    ":expansion=none:fontcolor=0x9AB0C6:fontsize=11:x=12:y=487"
                ),
            ]
        )
        _run_ffmpeg(["-i", str(src), "-vf", vf, "-frames:v", "1", str(dst)])
        stamped.append(dst)

    seq_dir = tmp_dir / "seq"
    seq_dir.mkdir(parents=True, exist_ok=True)
    full_seq = stamped + list(reversed(stamped))
    for i, fp in enumerate(full_seq):
        shutil.copy2(fp, seq_dir / f"frame_{i:03d}.png")

    palette = tmp_dir / "palette.png"
    pattern = str(seq_dir / "frame_%03d.png")
    _run_ffmpeg(
        [
            "-framerate", str(fps),
            "-i", pattern,
            "-vf", "palettegen=max_colors=256:stats_mode=diff",
            str(palette),
        ]
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg(
        [
            "-framerate", str(fps),
            "-i", pattern,
            "-i", str(palette),
            "-lavfi", "paletteuse=dither=bayer:bayer_scale=3:diff_mode=rectangle",
            "-loop", "0",
            str(out_path),
        ]
    )


def main() -> int:
    skip_fleet = ("--phase25" in sys.argv[1:]) or ("--skip-fleet" in sys.argv[1:])
    manifest_path = FRAMES_DIR / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing {manifest_path} — run render_phase2.py first.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    font_bold = _find_font(FONT_BOLD_CANDIDATES)
    font_mono = _find_font(FONT_MONO_CANDIDATES)

    with tempfile.TemporaryDirectory(prefix="rhf37_p2_") as td:
        tmp = Path(td)
        _build_four_finishes_sheet(
            list(manifest["finish_panels"]),
            OUT_FOUR_FINISHES,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp / "finishes",
        )
        _build_2x2_macro_sheet(
            list(manifest["macro_panels"]),
            OUT_MACRO_SHEET,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp / "macros",
        )
        if not skip_fleet and manifest.get("ksp_comparison"):
            _build_ksp_comparison_sheet(
                dict(manifest["ksp_comparison"]),
                OUT_KSP_COMP,
                font_bold=font_bold,
                font_mono=font_mono,
                tmp_dir=tmp / "ksp_comp",
            )
        _build_flush_hinge_gif(
            list(manifest["gif_frames"]),
            OUT_FLUSH_GIF,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp / "gif",
            fps=10,
        )

    print(f"[RHF Phase 2 Assemble] Wrote {OUT_FOUR_FINISHES}")
    print(f"[RHF Phase 2 Assemble] Wrote {OUT_MACRO_SHEET}")
    if not skip_fleet and manifest.get("ksp_comparison"):
        print(f"[RHF Phase 2 Assemble] Wrote {OUT_KSP_COMP}")
    print(f"[RHF Phase 2 Assemble] Wrote {OUT_FLUSH_GIF}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
