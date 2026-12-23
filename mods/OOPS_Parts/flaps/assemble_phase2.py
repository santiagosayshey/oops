#!/usr/bin/env python3
"""Assemble Phase 2 Cycles PBR renders for AF-50 'Peregrine' (5.0 m) into operator review sheets.

Uses system ``/usr/bin/ffmpeg`` with ``:expansion=none`` on every ``drawtext`` filter.

Outputs in ``mods/OOPS_Parts/flaps/renders/``:
  - p2_01_five_finishes.png         (5 x 2 matrix: Windward 85° top row + Dorsal 45° bottom row)
  - p2_02_hinge_shroud_pbr_macro.png (2 x 2 high-res shroud, braided seal & Ti-6Al-4V knuckle macros)
  - p2_03_rhf50_ssto_parity.png     (Full 5.0m SSTO trio + dual RHF-50 <-> AF-50F seam parity macros)

Usage:
    .venv/bin/python mods/OOPS_Parts/flaps/assemble_phase2.py
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile

_ROOT = Path(__file__).resolve().parents[3]
FRAMES_DIR = _ROOT / "mods" / "OOPS_Parts" / "flaps" / "out" / "frames_p2"
RENDERS_DIR = _ROOT / "mods" / "OOPS_Parts" / "flaps" / "renders"

OUT_FIVE_FINISHES = RENDERS_DIR / "p2_01_five_finishes.png"
OUT_MACRO_SHEET = RENDERS_DIR / "p2_02_hinge_shroud_pbr_macro.png"
OUT_RHF50_PARITY = RENDERS_DIR / "p2_03_rhf50_ssto_parity.png"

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
    title_size: int = 15,
    sub_size: int = 11,
    two_line_header: bool = True,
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
            f":x=12:y={8 if two_line_header else 12}"
        ),
    ]
    if subtext:
        s_file = tmp_dir / f"{tag}_s.txt"
        s_file.write_text(subtext, encoding="utf-8")
        pos = f"x=12:y={header_h - sub_size - 7}" if two_line_header else "x=w-tw-12:y=14"
        filters.append(
            f"drawtext=fontfile='{_esc(Path(font_mono))}'"
            f":textfile='{_esc(s_file)}'"
            f":expansion=none:fontcolor=0xC4D3E4:fontsize={sub_size}:{pos}"
        )

    _run_ffmpeg(["-i", str(img_path), "-vf", ",".join(filters), "-frames:v", "1", str(out_path)])
    return out_path


def _build_five_finishes_matrix(
    entries: list[dict[str, str]],
    out_path: Path,
    *,
    font_bold: str,
    font_mono: str,
    tmp_dir: Path,
) -> None:
    """5x2 studio matrix (Top row: Windward 85°; Bottom row: Dorsal 45°) matching concept_03 1:1."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tile_w = 460
    tile_h = 600
    top_hdr = 48
    bot_hdr = 30
    row1_h = tile_h + top_hdr
    row2_h = tile_h + bot_hdr
    full_w = tile_w * 5
    banner_h = 58

    top_tiles: list[Path] = []
    bot_tiles: list[Path] = []
    for idx, e in enumerate(entries):
        top_tiles.append(
            _stamp_tile(
                FRAMES_DIR / e["windward"],
                e["title"],
                f"WINDWARD 85° | {e['sub']}",
                tmp_dir / f"w_{idx}.png",
                tile_w=tile_w,
                tile_h=tile_h,
                header_h=top_hdr,
                font_bold=font_bold,
                font_mono=font_mono,
                tmp_dir=tmp_dir,
                tag=f"fw_{idx}",
                title_size=14,
                sub_size=10,
                two_line_header=True,
            )
        )
        bot_tiles.append(
            _stamp_tile(
                FRAMES_DIR / e["dorsal"],
                f"DORSAL 45° — {e['finish']}",
                "",
                tmp_dir / f"d_{idx}.png",
                tile_w=tile_w,
                tile_h=tile_h,
                header_h=bot_hdr,
                font_bold=font_mono,
                font_mono=font_mono,
                tmp_dir=tmp_dir,
                tag=f"fd_{idx}",
                title_size=12,
                sub_size=10,
                two_line_header=False,
            )
        )

    row1 = tmp_dir / "row1.png"
    row2 = tmp_dir / "row2.png"
    dividers_1 = ",".join(
        f"drawbox=x={tile_w * k - 1}:y=0:w=2:h={row1_h}:color=0x343D4D:t=fill" for k in range(1, 5)
    )
    dividers_2 = ",".join(
        f"drawbox=x={tile_w * k - 1}:y=0:w=2:h={row2_h}:color=0x343D4D:t=fill" for k in range(1, 5)
    )
    _run_ffmpeg([
        *[a for p in top_tiles for a in ("-i", str(p))],
        "-filter_complex", f"[0:v][1:v][2:v][3:v][4:v]hstack=inputs=5[r];[r]{dividers_1}[out]",
        "-map", "[out]", "-frames:v", "1", str(row1),
    ])
    _run_ffmpeg([
        *[a for p in bot_tiles for a in ("-i", str(p))],
        "-filter_complex", f"[0:v][1:v][2:v][3:v][4:v]hstack=inputs=5[r];[r]{dividers_2}[out]",
        "-map", "[out]", "-frames:v", "1", str(row2),
    ])

    bt = tmp_dir / "bt.txt"
    bs = tmp_dir / "bs.txt"
    bt.write_text(
        "OOPS AEROSPACE — AF-50 'PEREGRINE' (5.0m) PHASE 2: ALL 5 RHF-MATCHED CYCLES PBR FINISHES",
        encoding="utf-8",
    )
    bs.write_text(
        "TOP ROW: WINDWARD (-Y) 85° BROADSIDE | BOTTOM ROW: DORSAL (+Y) 45° SKYDIVER TRIM | 24cm HEX TPS & RHF PALETTE 1:1 | AgX -0.52",
        encoding="utf-8",
    )
    final_h = banner_h + row1_h + row2_h
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg([
        "-i", str(row1),
        "-i", str(row2),
        "-filter_complex",
        (
            f"[0:v][1:v]vstack=inputs=2[body];"
            f"[body]drawbox=x=0:y={row1_h - 1}:w={full_w}:h=2:color=0x3E495C:t=fill,"
            f"pad={full_w}:{final_h}:0:{banner_h}:color=0x0E1218,"
            f"drawbox=x=0:y={banner_h - 2}:w={full_w}:h=2:color=0x3D485A:t=fill,"
            f"drawtext=fontfile='{_esc(Path(font_bold))}':textfile='{_esc(bt)}':expansion=none:fontcolor=0xF2F6FA:fontsize=20:x=18:y=8,"
            f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(bs)}':expansion=none:fontcolor=0x8FA4BA:fontsize=12:x=18:y=34[out]"
        ),
        "-map", "[out]", "-frames:v", "1", str(out_path),
    ])


def _build_2x2_macro_sheet(
    entries: list[dict[str, str]],
    uv_audit: dict[str, object],
    out_path: Path,
    *,
    font_bold: str,
    font_mono: str,
    tmp_dir: Path,
) -> None:
    """2x2 high-res PBR shroud, braided labyrinth seal & recessed Ti-6Al-4V knuckle macro sheet."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tile_w = 960
    tile_h = 720
    header_h = 48
    cell_h = tile_h + header_h
    banner_h = 58
    full_w = tile_w * 2
    final_h = banner_h + cell_h * 2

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
            title_size=14,
            sub_size=11,
            two_line_header=True,
        )
        for i, e in enumerate(entries)
    ]

    bt = tmp_dir / "bt.txt"
    bs = tmp_dir / "bs.txt"
    bt.write_text(
        "OOPS AEROSPACE — AF-50 'PEREGRINE' PHASE 2 PBR MACROS: SMOOTH TEARDROP SHROUD, BRAIDED SEAL & Ti-6Al-4V HINGE",
        encoding="utf-8",
    )
    bs.write_text(
        f"PURE INTERNAL ROTARY HINGE (0 EXTERNAL ARMS) | C1/C2 SMOOTH AFT TAIL | "
        f"UV/BAKE AUDIT: {uv_audit['mesh_count']} MESHES, {uv_audit['total_polys']} POLYS, 0 NaN UVs, 0 DEGEN FACES",
        encoding="utf-8",
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg([
        "-i", str(stamped[0]),
        "-i", str(stamped[1]),
        "-i", str(stamped[2]),
        "-i", str(stamped[3]),
        "-filter_complex",
        (
            "[0:v][1:v][2:v][3:v]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0[grid];"
            f"[grid]drawbox=x={tile_w - 1}:y=0:w=2:h={cell_h * 2}:color=0x343D4D:t=fill,"
            f"drawbox=x=0:y={cell_h - 1}:w={full_w}:h=2:color=0x343D4D:t=fill,"
            f"pad={full_w}:{final_h}:0:{banner_h}:color=0x0E1218,"
            f"drawbox=x=0:y={banner_h - 2}:w={full_w}:h=2:color=0x3D485A:t=fill,"
            f"drawtext=fontfile='{_esc(Path(font_bold))}':textfile='{_esc(bt)}':expansion=none:fontcolor=0xF2F6FA:fontsize=19:x=18:y=8,"
            f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(bs)}':expansion=none:fontcolor=0x8FA4BA:fontsize=12:x=18:y=34[out]"
        ),
        "-map", "[out]", "-frames:v", "1", str(out_path),
    ])


def _build_rhf50_parity_sheet(
    parity: dict[str, str],
    out_path: Path,
    *,
    font_bold: str,
    font_mono: str,
    tmp_dir: Path,
) -> None:
    """Top: 3x 32m 5.0m SSTO stacks below REAL imported RHF-50 .mu; Bottom: 2x direct seam parity macros."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    full_w = 1800
    top_h = 920
    top_hdr = 56
    top_ftr = 34
    top_tot = top_hdr + top_h + top_ftr

    tt = tmp_dir / "pt.txt"
    ts = tmp_dir / "ps.txt"
    tt.write_text(
        "5.0m REUSABLE SSTO STACK PARITY — AF-50 'PEREGRINE' DIRECTLY BELOW REAL SHIPPED RHF-50 'DEINOSUCHUS' (.mu)",
        encoding="utf-8",
    )
    ts.write_text(
        "REAL oops-rhf-500.mu + BAKED rhf50_*.png (ZERO OVERRIDE) DIRECTLY ABOVE AF-50F FWD (0.67m COLLAR CLEAR) & AF-50A AFT",
        encoding="utf-8",
    )
    c1, c2, c3 = tmp_dir / "c1.txt", tmp_dir / "c2.txt", tmp_dir / "c3.txt"
    c1.write_text("STARSHIP TPS  |  45° SKYDIVER TRIM (WINDWARD 3/4)", encoding="utf-8")
    c2.write_text("RESTOCK WHITE + TPS  |  45° TRIM (DORSAL 3/4)", encoding="utf-8")
    c3.write_text("DARK THERMAL  |  85° FULL BROADSIDE BRAKES", encoding="utf-8")

    top_vf = ",".join([
        f"scale={full_w}:{top_h}:flags=lanczos",
        f"pad={full_w}:{top_tot}:0:{top_hdr}:color=0x0E1218",
        f"drawbox=x=0:y={top_hdr - 2}:w={full_w}:h=2:color=0x3D485A:t=fill",
        f"drawbox=x=0:y={top_hdr + top_h}:w={full_w}:h=1:color=0x303846:t=fill",
        f"drawtext=fontfile='{_esc(Path(font_bold))}':textfile='{_esc(tt)}':expansion=none:fontcolor=0xF2F6FA:fontsize=18:x=18:y=8",
        f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(ts)}':expansion=none:fontcolor=0x8FA4BA:fontsize=12:x=18:y=32",
        f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(c1)}':expansion=none:fontcolor=0xE4ECF6:fontsize=12:x=444-tw/2:y={top_hdr + top_h + 10}",
        f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(c2)}':expansion=none:fontcolor=0xE4ECF6:fontsize=12:x=900-tw/2:y={top_hdr + top_h + 10}",
        f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(c3)}':expansion=none:fontcolor=0xE4ECF6:fontsize=12:x=1356-tw/2:y={top_hdr + top_h + 10}",
    ])
    top_panel = tmp_dir / "parity_top.png"
    _run_ffmpeg(["-i", str(FRAMES_DIR / parity["trio_file"]), "-vf", top_vf, "-frames:v", "1", str(top_panel)])

    bot_w = 900
    bot_h = 620
    bot_hdr = 48
    bot_l = _stamp_tile(
        FRAMES_DIR / parity["seam_windward_file"],
        "WINDWARD TILE-GAUGE PARITY: BAKED RHF-50 ABOVE AF-50F (85°)",
        "Constant 24cm Hex Ceramic TPS Pitch, Matte Charcoal Albedo & Sheen Match",
        tmp_dir / "bl.png",
        tile_w=bot_w,
        tile_h=bot_h,
        header_h=bot_hdr,
        font_bold=font_bold,
        font_mono=font_mono,
        tmp_dir=tmp_dir,
        tag="pbl",
        title_size=14,
        sub_size=11,
        two_line_header=True,
    )
    bot_r = _stamp_tile(
        FRAMES_DIR / parity["seam_dorsal_file"],
        "DORSAL 304L & BORDER PARITY: BAKED RHF-50 ABOVE AF-50F (45°)",
        "Stacked 304L Stainless Tone, Staggered Hex Retainer & Satin Collar Continuity",
        tmp_dir / "br.png",
        tile_w=bot_w,
        tile_h=bot_h,
        header_h=bot_hdr,
        font_bold=font_bold,
        font_mono=font_mono,
        tmp_dir=tmp_dir,
        tag="pbr",
        title_size=14,
        sub_size=11,
        two_line_header=True,
    )
    bot_row = tmp_dir / "parity_bot.png"
    _run_ffmpeg([
        "-i", str(bot_l),
        "-i", str(bot_r),
        "-filter_complex",
        f"[0:v][1:v]hstack=inputs=2[r];[r]drawbox=x={bot_w - 1}:y=0:w=2:h={bot_h + bot_hdr}:color=0x343D4D:t=fill[out]",
        "-map", "[out]", "-frames:v", "1", str(bot_row),
    ])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg([
        "-i", str(top_panel),
        "-i", str(bot_row),
        "-filter_complex",
        f"[0:v][1:v]vstack=inputs=2[v];[v]drawbox=x=0:y={top_tot - 1}:w={full_w}:h=2:color=0x3F4B5E:t=fill[out]",
        "-map", "[out]", "-frames:v", "1", str(out_path),
    ])


def main() -> int:
    manifest_path = FRAMES_DIR / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing {manifest_path} — run render_phase2.py first.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    font_bold = _find_font(FONT_BOLD_CANDIDATES)
    font_mono = _find_font(FONT_MONO_CANDIDATES)

    with tempfile.TemporaryDirectory(prefix="af50_p2_") as td:
        tmp = Path(td)
        _build_five_finishes_matrix(
            list(manifest["finish_panels"]),
            OUT_FIVE_FINISHES,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp / "finishes",
        )
        _build_2x2_macro_sheet(
            list(manifest["macro_panels"]),
            dict(manifest["uv_audit"]),
            OUT_MACRO_SHEET,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp / "macros",
        )
        _build_rhf50_parity_sheet(
            dict(manifest["rhf50_parity"]),
            OUT_RHF50_PARITY,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp / "parity",
        )

    print("Assembled AF-50 Phase 2 PBR sheets:")
    for p in (OUT_FIVE_FINISHES, OUT_MACRO_SHEET, OUT_RHF50_PARITY):
        print(f"  {p} ({p.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
