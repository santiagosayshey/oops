#!/usr/bin/env python3
"""Assemble Phase 2 Cycles PBR look-dev contact sheets for OOPS `PRS` via `/usr/bin/ffmpeg`.

Usage:
    .venv/bin/python mods/OOPS_Parts/parachutes/assemble_phase2.py
"""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import tempfile

_ROOT = Path(__file__).resolve().parents[3]
FRAMES_DIR = _ROOT / "mods" / "OOPS_Parts" / "parachutes" / "out" / "p2_frames"
RENDERS_DIR = _ROOT / "mods" / "OOPS_Parts" / "parachutes" / "renders"

OUT_SHEET_1 = RENDERS_DIR / "p2_01_hero_cleanups_and_finishes.png"
OUT_SHEET_2 = RENDERS_DIR / "p2_02_mi12_finishes_and_leds.png"
OUT_SHEET_3 = RENDERS_DIR / "p2_03_canopies_and_patterns.png"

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
    raise FileNotFoundError(candidates)


def _run_ffmpeg(args: list[str]) -> None:
    ffmpeg = shutil.which("ffmpeg") or "/usr/bin/ffmpeg"
    res = subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *args], capture_output=True, text=True)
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
    tmp: Path,
    tag: str,
    title_size: int = 15,
    sub_size: int = 11,
) -> Path:
    if not img_path.is_file():
        raise FileNotFoundError(img_path)
    total_h = tile_h + header_h
    tf = tmp / f"{tag}_t.txt"
    tf.write_text(title, encoding="utf-8")
    filters = [
        f"scale={tile_w}:{tile_h}:flags=lanczos",
        f"pad={tile_w}:{total_h}:0:{header_h}:color=0x15181F",
        f"drawbox=x=0:y={header_h - 1}:w={tile_w}:h=1:color=0x2F3643:t=fill",
        f"drawtext=fontfile='{_esc(Path(font_bold))}':textfile='{_esc(tf)}':expansion=none:fontcolor=0xEEF2F7:fontsize={title_size}:x=12:y=10",
    ]
    if subtext:
        sf = tmp / f"{tag}_s.txt"
        sf.write_text(subtext, encoding="utf-8")
        filters.append(
            f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(sf)}':expansion=none:fontcolor=0x94A6BA:fontsize={sub_size}:x=w-tw-12:y=12"
        )
    _run_ffmpeg(["-i", str(img_path), "-vf", ",".join(filters), "-frames:v", "1", str(out_path)])
    return out_path


def _compose_two_row_sheet(
    top_tiles: list[tuple[Path, str, str]],
    bot_tiles: list[tuple[Path, str, str]],
    out_path: Path,
    *,
    banner_title: str,
    banner_sub: str,
    total_w: int,
    top_h: int,
    bot_h: int,
    font_bold: str,
    font_mono: str,
) -> None:
    banner_h = 64
    header_h = 36
    gap = 12
    pad = 14
    n_top = len(top_tiles)
    n_bot = len(bot_tiles)
    top_w = (total_w - 2 * pad - gap * (n_top - 1)) // n_top
    bot_w = (total_w - 2 * pad - gap * (n_bot - 1)) // n_bot
    total_h = banner_h + (top_h + header_h) + (bot_h + header_h) + gap + 2 * pad

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        inputs: list[Path] = []
        placements: list[tuple[int, int]] = []
        y_top = banner_h + pad
        for i, (img, ttl, sub) in enumerate(top_tiles):
            inputs.append(_stamp_tile(img, ttl, sub, tmp / f"top_{i}.png", tile_w=top_w, tile_h=top_h, header_h=header_h, font_bold=font_bold, font_mono=font_mono, tmp=tmp, tag=f"top{i}"))
            placements.append((pad + i * (top_w + gap), y_top))
        y_bot = y_top + top_h + header_h + gap
        for i, (img, ttl, sub) in enumerate(bot_tiles):
            inputs.append(_stamp_tile(img, ttl, sub, tmp / f"bot_{i}.png", tile_w=bot_w, tile_h=bot_h, header_h=header_h, font_bold=font_bold, font_mono=font_mono, tmp=tmp, tag=f"bot{i}", title_size=14, sub_size=10))
            placements.append((pad + i * (bot_w + gap), y_bot))

        bt = tmp / "bt.txt"
        bs = tmp / "bs.txt"
        bt.write_text(banner_title, encoding="utf-8")
        bs.write_text(banner_sub, encoding="utf-8")

        fc_parts = [
            (
                f"[0:v]drawbox=x=0:y=0:w={total_w}:h={banner_h}:color=0x151A22:t=fill,"
                f"drawbox=x=0:y={banner_h - 2}:w={total_w}:h=2:color=0x384354:t=fill,"
                f"drawtext=fontfile='{_esc(Path(font_bold))}':textfile='{_esc(bt)}':expansion=none:fontcolor=0xF3F6FA:fontsize=21:x={pad}:y=11,"
                f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(bs)}':expansion=none:fontcolor=0x90A4BC:fontsize=13:x={pad}:y=40[s0]"
            )
        ]
        for idx, (x, y) in enumerate(placements):
            nxt = "out" if idx == len(placements) - 1 else f"s{idx + 1}"
            fc_parts.append(f"[s{idx}][{idx + 1}:v]overlay={x}:{y}[{nxt}]")

        cmd = ["-f", "lavfi", "-i", f"color=c=0x0E1117:s={total_w}x{total_h}:d=1"]
        for p in inputs:
            cmd.extend(["-i", str(p)])
        cmd.extend(["-filter_complex", ";".join(fc_parts), "-map", "[out]", "-frames:v", "1", str(out_path)])
        _run_ffmpeg(cmd)


def main() -> None:
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    fb = _find_font(FONT_BOLD_CANDIDATES)
    fm = _find_font(FONT_MONO_CANDIDATES)

    # Sheet 1: PRS-RM1 3 Radial Cleanups + All 3 Housing Finishes
    _compose_two_row_sheet(
        top_tiles=[
            (FRAMES_DIR / "rm1_cleanup_closed.png", "A. PRS-RM1 FLUSH CARTRIDGE (CLOSED 0 deg)", "No Backplate · No Side Ears · Flush LED"),
            (FRAMES_DIR / "rm1_cleanup_open.png", "B. PRS-RM1 OPEN 105 deg · QUILTED BAG", "86% Fill · Burnished Ti Chamfers · Green LED"),
        ],
        bot_tiles=[
            (FRAMES_DIR / "rm1_finish_ReStockWhite.png", "1. ReStock White (Default)", "Smoothness 50-70"),
            (FRAMES_DIR / "rm1_finish_DarkThermal.png", "2. Dark Thermal TPS", "Smoothness 25-42"),
            (FRAMES_DIR / "rm1_finish_BareMetal.png", "3. Bare Machined 7075", "Smoothness 110-140"),
        ],
        out_path=OUT_SHEET_1,
        banner_title="OOPS PRS Phase 2 PBR Look-Dev — Radial Cleanups & 3 Deferred-Calibrated Housing Finishes",
        banner_sub="PRS-RM1 'Levante' (0.24 x 0.44 x 0.065 m) | Cycles CPU + OPENIMAGEDENOISE + AgX | Zero Orange Rust",
        total_w=1860, top_h=580, bot_h=450, font_bold=fb, font_mono=fm,
    )

    # Sheet 2: PRS-MI12 Mounted Below Live dockingPort2 (3 Finishes) + 4 Flush LED Emissive Macros
    _compose_two_row_sheet(
        top_tiles=[
            (FRAMES_DIR / "mi12_pbr_ReStockWhite.png", "1. ReStock White · Closed", "0.20m Wafer < 0.283m Port"),
            (FRAMES_DIR / "mi12_pbr_DarkThermal.png", "2. Dark Thermal · Open 105 deg", "±32 deg Bag + 316 Fairlead"),
            (FRAMES_DIR / "mi12_pbr_BareMetal.png", "3. Bare Metal · Deployed", "Honest Side Exit -> Apollo"),
        ],
        bot_tiles=[
            (FRAMES_DIR / "led_macro_red.png", "RED · UNSAFE", "Speed / Heating"),
            (FRAMES_DIR / "led_macro_orange.png", "ORANGE · ARMED", "Waiting Gate"),
            (FRAMES_DIR / "led_macro_blue.png", "BLUE · SEMI-DEPLOY", "Reefed / Drogue"),
            (FRAMES_DIR / "led_macro_green.png", "GREEN · DEPLOYED", "Full Open"),
        ],
        out_path=OUT_SHEET_2,
        banner_title="OOPS PRS-MI12 'Alize' PBR Stack-Up & 4-State Flush Coplanar StatusLED Macros",
        banner_sub="Live dockingPort2 Stack-Up | Mirror 316 Stainless Fairlead | Coplanar Sapphire Window (Zero Protrusion)",
        total_w=1860, top_h=510, bot_h=335, font_bold=fb, font_mono=fm,
    )

    # Sheet 3: All 3 Single-Canopy Shapes + All 4 Custom B9PartSwitch Canopy Patterns
    _compose_two_row_sheet(
        top_tiles=[
            (FRAMES_DIR / "shape_01_cruciform.png", "1. CRUCIFORM DRAG CHUTE", "4 Arms · Hi-Vis Checker"),
            (FRAMES_DIR / "shape_02_ribbon.png", "2. CONICAL RIBBON DROGUE", "5 Slotted Ribbons · 12 Tapes"),
            (FRAMES_DIR / "shape_03_dgb.png", "3. VENTED DISK-GAP-BAND MAIN", "16 Gores · Open Gap · Duna Binary"),
        ],
        bot_tiles=[
            (FRAMES_DIR / "pattern_ClassicOrangeWhite.png", "1. Classic Orange / White", "Default Main"),
            (FRAMES_DIR / "pattern_ApolloRingsail.png", "2. Apollo Ringsail", "Crewed Capsules"),
            (FRAMES_DIR / "pattern_DunaBinary.png", "3. Duna Binary", "Perseverance Code"),
            (FRAMES_DIR / "pattern_HiVisKevlarChecker.png", "4. Hi-Vis Kevlar Checker", "Drag / Drogue"),
        ],
        out_path=OUT_SHEET_3,
        banner_title="OOPS PRS Phase 2 — 3 Skinned Single-Canopy Geometries & 4 B9PartSwitch Texture Patterns",
        banner_sub="1024x1024 Ripstop Weave + Stitched Gore Seams | 11-Bone CanopyArmature (Rustling / Repulsion / Droop / Collapse Ready)",
        total_w=1860, top_h=500, bot_h=430, font_bold=fb, font_mono=fm,
    )
    print(f"Assembled all 3 Phase 2 PBR sheets in {RENDERS_DIR}")


if __name__ == "__main__":
    main()
