#!/usr/bin/env python3
"""Assemble Phase 1 Blender renders into final contact sheets and animated GIF.

Uses system ``ffmpeg`` (libfreetype + 2-pass palettegen/paletteuse) so it runs cleanly
in ``.venv/bin/python`` with zero extra Python imaging dependencies.

Usage:
    .venv/bin/python mods/OOPS_Parts/blender/assemble_phase1.py
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile

_ROOT = Path(__file__).resolve().parents[3]
FRAMES_DIR = _ROOT / "mods" / "OOPS_Parts" / "blender" / "out" / "frames"
CONCEPTS_DIR = _ROOT / "mods" / "OOPS_Parts" / "renders"

OUT_GRID = CONCEPTS_DIR / "blender_p1_blockout_grid.png"
OUT_FOOTPADS = CONCEPTS_DIR / "blender_p1_footpads.png"
OUT_GIF = CONCEPTS_DIR / "blender_p1_kinematics.gif"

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
    """Pad each rendered tile with a crisp dark title/telemetry header and stitch 2x2."""
    if len(tiles) != 4:
        raise ValueError(f"Expected 4 tiles for 2x2 sheet, got {len(tiles)}")

    tmp_dir.mkdir(parents=True, exist_ok=True)
    total_tile_h = tile_h + header_h
    labeled_paths: list[Path] = []

    for idx, (img_path, title, subtext) in enumerate(tiles):
        if not img_path.is_file():
            raise FileNotFoundError(f"Missing rendered frame: {img_path}")
        title_txt = tmp_dir / f"tile_{idx}_title.txt"
        title_txt.write_text(title, encoding="utf-8")
        labeled = tmp_dir / f"tile_{idx}_labeled.png"

        filters = [
            f"scale={tile_w}:{tile_h}:flags=lanczos",
            f"pad={tile_w}:{total_tile_h}:0:{header_h}:color=0x15181F",
            f"drawbox=x=0:y={header_h - 1}:w={tile_w}:h=1:color=0x2F3643:t=fill",
            (
                f"drawtext=fontfile='{_escape_ff_path(Path(font_bold))}'"
                f":textfile='{_escape_ff_path(title_txt)}'"
                f":expansion=none:fontcolor=0xEEF2F7:fontsize=16:x=14:y=11"
            ),
        ]
        if subtext:
            sub_txt = tmp_dir / f"tile_{idx}_sub.txt"
            sub_txt.write_text(subtext, encoding="utf-8")
            filters.append(
                f"drawtext=fontfile='{_escape_ff_path(Path(font_mono))}'"
                f":textfile='{_escape_ff_path(sub_txt)}'"
                f":expansion=none:fontcolor=0x94A6BA:fontsize=12:x=w-tw-14:y=13"
            )

        _run_ffmpeg(["-i", str(img_path), "-vf", ",".join(filters), "-frames:v", "1", str(labeled)])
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


def _build_kinematics_gif(
    gif_entries: list[dict[str, object]],
    frames_dir: Path,
    out_path: Path,
    *,
    font_bold: str,
    font_mono: str,
    tmp_dir: Path,
    fps: int = 10,
) -> None:
    """Stamp HUD bar on 28 forward frames, build 56-frame ping-pong loop, encode via 2-pass palette."""
    if not gif_entries:
        raise ValueError("No gif_frames listed in manifest.json")

    tmp_dir.mkdir(parents=True, exist_ok=True)
    stamped_forward: list[Path] = []
    for idx, entry in enumerate(gif_entries):
        src = frames_dir / str(entry["file"])
        if not src.is_file():
            raise FileNotFoundError(f"Missing GIF frame: {src}")

        f_num = int(entry["frame"])
        state = str(entry["state_label"])
        splay = float(entry["splay_deg"])
        span = float(entry["span_m"])
        l_main = float(entry["l_main_m"])
        l_brace = float(entry["l_brace_m"])

        line1 = f"ALR-25 'InSight'  |  {state}"
        if f_num == 0:
            line2 = (
                f"F={f_num:03d}/100   STOWED 0.0°   "
                f"L_MAIN {l_main:.2f}m   L_BRACE {l_brace:.2f}m"
            )
        else:
            line2 = (
                f"F={f_num:03d}/100   SPLAY {splay:4.1f}°   "
                f"SPAN {span:.2f}m   MAIN {l_main:.2f}m   BRACE {l_brace:.2f}m"
            )

        t1 = tmp_dir / f"gif_{idx:02d}_l1.txt"
        t2 = tmp_dir / f"gif_{idx:02d}_l2.txt"
        t1.write_text(line1, encoding="utf-8")
        t2.write_text(line2, encoding="utf-8")

        dst = tmp_dir / f"stamped_{idx:02d}.png"
        vf = ",".join(
            [
                "scale=640:432:flags=lanczos",
                "pad=640:480:0:0:color=0x14171D",
                "drawbox=x=0:y=432:w=640:h=1:color=0x303846:t=fill",
                (
                    f"drawtext=fontfile='{_escape_ff_path(Path(font_bold))}'"
                    f":textfile='{_escape_ff_path(t1)}'"
                    ":expansion=none:fontcolor=0xEEF2F7:fontsize=15:x=14:y=438"
                ),
                (
                    f"drawtext=fontfile='{_escape_ff_path(Path(font_mono))}'"
                    f":textfile='{_escape_ff_path(t2)}'"
                    ":expansion=none:fontcolor=0x9AB0C6:fontsize=12:x=14:y=459"
                ),
            ]
        )
        _run_ffmpeg(["-i", str(src), "-vf", vf, "-frames:v", "1", str(dst)])
        stamped_forward.append(dst)

    # Ping-pong sequence: forward (N) + reverse (N) = 2N frames
    seq_dir = tmp_dir / "seq"
    seq_dir.mkdir(parents=True, exist_ok=True)
    full_seq = stamped_forward + list(reversed(stamped_forward))
    for seq_idx, frame_path in enumerate(full_seq):
        shutil.copy2(frame_path, seq_dir / f"frame_{seq_idx:03d}.png")

    palette_path = tmp_dir / "palette.png"
    pattern = str(seq_dir / "frame_%03d.png")
    _run_ffmpeg(
        [
            "-framerate", str(fps),
            "-i", pattern,
            "-vf", "palettegen=max_colors=256:stats_mode=diff",
            str(palette_path),
        ]
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg(
        [
            "-framerate", str(fps),
            "-i", pattern,
            "-i", str(palette_path),
            "-lavfi", "paletteuse=dither=bayer:bayer_scale=3:diff_mode=rectangle",
            "-loop", "0",
            str(out_path),
        ]
    )


def assemble_from_dir(frames_dir: Path = FRAMES_DIR, out_dir: Path = CONCEPTS_DIR) -> tuple[Path, Path, Path]:
    """Assemble blockout grid, footpad sheet, and kinematics GIF from ``frames_dir``."""
    manifest_path = frames_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(
            f"Missing {manifest_path} — run Blender render_phase1.py first."
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    font_bold = _find_font(FONT_BOLD_CANDIDATES)
    font_mono = _find_font(FONT_MONO_CANDIDATES)

    out_grid = out_dir / OUT_GRID.name
    out_fp = out_dir / OUT_FOOTPADS.name
    out_gif = out_dir / OUT_GIF.name

    with tempfile.TemporaryDirectory(prefix="alr_phase1_") as td:
        tmp_dir = Path(td)

        # 1. 4-panel blockout grid (1600x1000)
        panel_tiles: list[tuple[Path, str, str]] = []
        for entry in manifest["panels"]:
            f_num = int(entry["frame"])
            if f_num == 0:
                sub = f"L_MAIN {entry['l_main_m']:.2f}m | L_BRACE {entry['l_brace_m']:.2f}m"
            else:
                sub = f"SPAN {entry['span_m']:.2f}m | NOZ CLR {entry['nozzle_clearance_m']:.2f}m"
            panel_tiles.append((frames_dir / str(entry["file"]), str(entry["title"]), sub))

        _build_2x2_sheet(
            panel_tiles,
            out_grid,
            tile_w=800,
            tile_h=460,
            header_h=40,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp_dir / "grid",
        )

        # 2. 4-panel footpad macro sheet (1400x900)
        fp_tiles: list[tuple[Path, str, str]] = [
            (frames_dir / str(e["file"]), str(e["title"]), "ALR-25 B9PartSwitch")
            for e in manifest["footpads"]
        ]
        _build_2x2_sheet(
            fp_tiles,
            out_fp,
            tile_w=700,
            tile_h=410,
            header_h=40,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp_dir / "fp",
        )

        # 3. 56-frame ping-pong kinematics GIF (640x480)
        _build_kinematics_gif(
            list(manifest["gif_frames"]),
            frames_dir,
            out_gif,
            font_bold=font_bold,
            font_mono=font_mono,
            tmp_dir=tmp_dir / "gif",
            fps=10,
        )

    return out_grid, out_fp, out_gif


def main() -> int:
    out_grid, out_fp, out_gif = assemble_from_dir()
    print(f"[Phase 1 Assemble] Wrote {out_grid}")
    print(f"[Phase 1 Assemble] Wrote {out_fp}")
    print(f"[Phase 1 Assemble] Wrote {out_gif}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
