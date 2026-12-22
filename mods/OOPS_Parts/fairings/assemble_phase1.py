#!/usr/bin/env python3
"""Assemble Phase 1 Blender renders for RHF-37 'Saltie' into final sheets & ping-pong GIF.

Uses system ``/usr/bin/ffmpeg`` (always setting ``:expansion=none`` on every ``drawtext``
filter so ``%`` signs render literally) with 2-pass ``palettegen``/``paletteuse`` for GIFs.

Usage:
    .venv/bin/python mods/OOPS_Parts/fairings/assemble_phase1.py
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile

_ROOT = Path(__file__).resolve().parents[3]
FRAMES_DIR = _ROOT / "mods" / "OOPS_Parts" / "fairings" / "out" / "frames"
RENDERS_DIR = _ROOT / "mods" / "OOPS_Parts" / "renders" / "fairings"

OUT_DEPLOY_GRID = RENDERS_DIR / "p1_01_deploy_grid.png"
OUT_MACRO_SHEET = RENDERS_DIR / "p1_02_hinge_seam_macro.png"
OUT_DECKS_HEIGHTS = RENDERS_DIR / "p1_03_decks_and_heights.png"
OUT_DEPLOY_GIF = RENDERS_DIR / "p1_04_deploy_anim.gif"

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
        f"pad={tile_w}:{total_h}:0:{header_h}:color=0x15181F",
        f"drawbox=x=0:y={header_h - 1}:w={tile_w}:h=1:color=0x2F3643:t=fill",
        (
            f"drawtext=fontfile='{_esc(Path(font_bold))}'"
            f":textfile='{_esc(t_file)}'"
            f":expansion=none:fontcolor=0xEEF2F7:fontsize={title_size}"
            f":x=14:y={8 if two_line_header else 11}"
        ),
    ]
    if subtext:
        s_file = tmp_dir / f"{tag}_s.txt"
        s_file.write_text(subtext, encoding="utf-8")
        if two_line_header:
            pos = f"x=14:y={header_h - sub_size - 8}"
        else:
            pos = "x=w-tw-14:y=13"
        filters.append(
            f"drawtext=fontfile='{_esc(Path(font_mono))}'"
            f":textfile='{_esc(s_file)}'"
            f":expansion=none:fontcolor=0x94A6BA:fontsize={sub_size}:{pos}"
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
            p,
            title,
            sub,
            tmp_dir / f"tile_{i}.png",
            tile_w=tile_w,
            tile_h=tile_h,
            header_h=header_h,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp_dir,
            tag=f"t{i}",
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


def _build_decks_and_heights_sheet(
    deck_entries: list[dict[str, object]],
    heights_entry: dict[str, object],
    frames_dir: Path,
    out_path: Path,
    *,
    font_bold: str,
    font_mono: str,
    tmp_dir: Path,
) -> None:
    """Top row: 4 payload-deck comparison tiles (520x470 each); Bottom row: 5 heights lineup (2080x840)."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tile_w = 520
    tile_h = 420
    header_h = 50
    top_total_h = tile_h + header_h

    deck_labeled = []
    for i, entry in enumerate(deck_entries):
        dst = _stamp_tile(
            frames_dir / str(entry["file"]),
            str(entry["title"]),
            str(entry["sub"]),
            tmp_dir / f"deck_{i}.png",
            tile_w=tile_w,
            tile_h=tile_h,
            header_h=header_h,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp_dir,
            tag=f"dk{i}",
            title_size=14,
            sub_size=11,
            two_line_header=True,
        )
        deck_labeled.append(dst)

    # Stitch top row of 4 decks (2080 x 470)
    top_row = tmp_dir / "top_row.png"
    full_w = tile_w * 4
    fc_top = (
        "[0:v][1:v][2:v][3:v]hstack=inputs=4[row];"
        f"[row]drawbox=x={tile_w - 1}:y=0:w=2:h={top_total_h}:color=0x303846:t=fill,"
        f"drawbox=x={tile_w * 2 - 1}:y=0:w=2:h={top_total_h}:color=0x303846:t=fill,"
        f"drawbox=x={tile_w * 3 - 1}:y=0:w=2:h={top_total_h}:color=0x303846:t=fill[out]"
    )
    _run_ffmpeg(
        [
            "-i", str(deck_labeled[0]),
            "-i", str(deck_labeled[1]),
            "-i", str(deck_labeled[2]),
            "-i", str(deck_labeled[3]),
            "-filter_complex", fc_top,
            "-map", "[out]",
            "-frames:v", "1",
            str(top_row),
        ]
    )

    # Stamp bottom 5-heights lineup panel (2080 x 780 + 42 header + 34 footer height captions = 2080 x 856)
    bot_src = frames_dir / str(heights_entry["file"])
    bot_title = str(heights_entry["title"])
    bot_labels = list(heights_entry["labels"])  # type: ignore[arg-type]
    bot_header_h = 42
    bot_footer_h = 34
    bot_img_h = 780
    bot_total_h = bot_header_h + bot_img_h + bot_footer_h

    bt_file = tmp_dir / "bot_title.txt"
    bt_file.write_text(bot_title, encoding="utf-8")
    bsub_file = tmp_dir / "bot_sub.txt"
    bsub_file.write_text("SHARED BASE COLLAR, HINGES & ACTUATORS | B9PartSwitch HEIGHT SUBTYPES", encoding="utf-8")

    bot_filters = [
        f"scale={full_w}:{bot_img_h}:flags=lanczos",
        f"pad={full_w}:{bot_total_h}:0:{bot_header_h}:color=0x15181F",
        f"drawbox=x=0:y={bot_header_h - 1}:w={full_w}:h=1:color=0x2F3643:t=fill",
        f"drawbox=x=0:y={bot_header_h + bot_img_h}:w={full_w}:h=1:color=0x2F3643:t=fill",
        (
            f"drawtext=fontfile='{_esc(Path(font_bold))}'"
            f":textfile='{_esc(bt_file)}'"
            ":expansion=none:fontcolor=0xEEF2F7:fontsize=16:x=16:y=12"
        ),
        (
            f"drawtext=fontfile='{_esc(Path(font_mono))}'"
            f":textfile='{_esc(bsub_file)}'"
            ":expansion=none:fontcolor=0x94A6BA:fontsize=12:x=w-tw-16:y=14"
        ),
    ]
    # Centered footer captions directly underneath each of the 5 lined-up fairings
    # (spacing_x = 5.55 m @ dist = 46.5 m, lens = 48 mm -> dx_px = 331 px from center 1040)
    col_centers = (378, 709, 1040, 1371, 1702)
    for idx, (lbl, cx) in enumerate(zip(bot_labels, col_centers)):
        lf = tmp_dir / f"hlbl_{idx}.txt"
        lf.write_text(str(lbl), encoding="utf-8")
        bot_filters.append(
            f"drawtext=fontfile='{_esc(Path(font_mono))}'"
            f":textfile='{_esc(lf)}'"
            f":expansion=none:fontcolor=0xDCE4EE:fontsize=13:x={cx}-tw/2:y={bot_header_h + bot_img_h + 10}"
        )

    bot_row = tmp_dir / "bot_row.png"
    _run_ffmpeg(["-i", str(bot_src), "-vf", ",".join(bot_filters), "-frames:v", "1", str(bot_row)])

    # Stack top row over bottom row with divider line
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fc_all = (
        "[0:v][1:v]vstack=inputs=2[v];"
        f"[v]drawbox=x=0:y={top_total_h - 1}:w={full_w}:h=2:color=0x3C4556:t=fill[out]"
    )
    _run_ffmpeg(
        [
            "-i", str(top_row),
            "-i", str(bot_row),
            "-filter_complex", fc_all,
            "-map", "[out]",
            "-frames:v", "1",
            str(out_path),
        ]
    )


def _build_deploy_gif(
    gif_entries: list[dict[str, object]],
    frames_dir: Path,
    out_path: Path,
    *,
    font_bold: str,
    font_mono: str,
    tmp_dir: Path,
    fps: int = 10,
) -> None:
    """Stamp angle/actuator telemetry HUD onto 12 forward frames -> 24-frame ping-pong GIF."""
    if not gif_entries:
        raise ValueError("No gif_frames in manifest.json")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    stamped: list[Path] = []
    for idx, entry in enumerate(gif_entries):
        src = frames_dir / str(entry["file"])
        ang = int(entry["angle_deg"])
        act_l = float(entry["act_len_m"])
        eng = float(entry["engagement_pct"])
        z_min = float(entry["min_shell_z_m"])

        if ang == 0:
            phase = "SEALED / LATCHED"
        elif ang == 90:
            phase = "FULL OPEN — 100% CLEAR BORE"
        else:
            phase = "CLAMSHELL ARTICULATING"

        line1 = f"RHF-37 'Saltie' (3.75m, Medium 2.0D)  |  {ang:2d}°  {phase}"
        line2 = f"ANGLE {ang:2d}°/90°   ACTUATOR {act_l:.3f}m   ROD ENG {eng:4.1f}%   MIN SHELL Z +{z_min:.2f}m"

        t1 = tmp_dir / f"g_{idx:02d}_1.txt"
        t2 = tmp_dir / f"g_{idx:02d}_2.txt"
        t1.write_text(line1, encoding="utf-8")
        t2.write_text(line2, encoding="utf-8")

        dst = tmp_dir / f"g_{idx:02d}.png"
        vf = ",".join(
            [
                "scale=640:420:flags=lanczos",
                "pad=640:468:0:0:color=0x14171D",
                "drawbox=x=0:y=420:w=640:h=1:color=0x303846:t=fill",
                (
                    f"drawtext=fontfile='{_esc(Path(font_bold))}'"
                    f":textfile='{_esc(t1)}'"
                    ":expansion=none:fontcolor=0xEEF2F7:fontsize=14:x=12:y=426"
                ),
                (
                    f"drawtext=fontfile='{_esc(Path(font_mono))}'"
                    f":textfile='{_esc(t2)}'"
                    ":expansion=none:fontcolor=0x9AB0C6:fontsize=11:x=12:y=447"
                ),
            ]
        )
        _run_ffmpeg(["-i", str(src), "-vf", vf, "-frames:v", "1", str(dst)])
        stamped.append(dst)

    # 12 forward + 12 reverse = 24 exact ping-pong frames (0 -> 90 -> 0 deg)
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
    manifest_path = FRAMES_DIR / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing {manifest_path} — run render_phase1.py first.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    font_bold = _find_font(FONT_BOLD_CANDIDATES)
    font_mono = _find_font(FONT_MONO_CANDIDATES)

    with tempfile.TemporaryDirectory(prefix="rhf37_p1_") as td:
        tmp = Path(td)

        # 1. p1_01_deploy_grid.png (1600x1040)
        deploy_tiles = []
        for e in manifest["deploy_panels"]:
            ang = int(e["angle_deg"])
            if ang == 90:
                sub = f"ACT {e['act_len_m']:.3f}m | ENG {e['engagement_pct']:.1f}% | BORE +{e['bore_clear_mm']:.0f}mm"
            else:
                sub = f"ACT {e['act_len_m']:.3f}m | ENG {e['engagement_pct']:.1f}% | Z_MIN +{e['min_shell_z_m']:.2f}m"
            deploy_tiles.append((FRAMES_DIR / str(e["file"]), str(e["title"]), sub))
        _build_2x2_sheet(
            deploy_tiles,
            OUT_DEPLOY_GRID,
            tile_w=800,
            tile_h=480,
            header_h=40,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp / "deploy",
        )

        # 2. p1_02_hinge_seam_macro.png (1520x1040)
        macro_tiles = [
            (FRAMES_DIR / str(e["file"]), str(e["title"]), str(e["sub"]))
            for e in manifest["macro_panels"]
        ]
        _build_2x2_sheet(
            macro_tiles,
            OUT_MACRO_SHEET,
            tile_w=760,
            tile_h=480,
            header_h=40,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp / "macro",
        )

        # 3. p1_03_decks_and_heights.png (2080x1326)
        _build_decks_and_heights_sheet(
            list(manifest["deck_panels"]),
            dict(manifest["heights_panel"]),
            FRAMES_DIR,
            OUT_DECKS_HEIGHTS,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp / "decks",
        )

        # 4. p1_04_deploy_anim.gif (24-frame ping-pong 640x468)
        _build_deploy_gif(
            list(manifest["gif_frames"]),
            FRAMES_DIR,
            OUT_DEPLOY_GIF,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp / "gif",
            fps=10,
        )

    print(f"[RHF Phase 1 Assemble] Wrote {OUT_DEPLOY_GRID}")
    print(f"[RHF Phase 1 Assemble] Wrote {OUT_MACRO_SHEET}")
    print(f"[RHF Phase 1 Assemble] Wrote {OUT_DECKS_HEIGHTS}")
    print(f"[RHF Phase 1 Assemble] Wrote {OUT_DEPLOY_GIF}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
