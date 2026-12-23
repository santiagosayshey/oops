#!/usr/bin/env python3
"""Assemble Phase 1 Blender renders for the Pure 3.75 m Flat-Top Mk3 Lander Can.

Uses system ``/usr/bin/ffmpeg`` with ``:expansion=none`` on every ``drawtext`` filter
and 2-pass ``palettegen``/``paletteuse`` for the animated deploy/stow GIF.
All outputs stay strictly inside ``mods/OOPS_Parts/mk3_lander/renders/``.

Usage:
    .venv/bin/python mods/OOPS_Parts/mk3_lander/assemble_phase1.py
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile

_ROOT = Path(__file__).resolve().parents[3]
MOD_DIR = _ROOT / "mods" / "OOPS_Parts" / "mk3_lander"
FRAMES_DIR = MOD_DIR / "out" / "frames"
RENDERS_DIR = MOD_DIR / "renders"

OUT_OVERVIEW = RENDERS_DIR / "p1_01_lander_overview.png"
OUT_MACRO = RENDERS_DIR / "p1_02_microhardware_macro.png"
OUT_IVA_EGGS = RENDERS_DIR / "p1_03_iva_and_eggs.png"
OUT_GIF = RENDERS_DIR / "p1_04_deploy_anim.gif"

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
            ":expansion=none:fontcolor=0xEEF2F7:fontsize=14:x=12:y=11"
        ),
    ]
    if subtext:
        s_file = tmp_dir / f"{tag}_s.txt"
        s_file.write_text(subtext, encoding="utf-8")
        filters.append(
            f"drawtext=fontfile='{_esc(Path(font_mono))}'"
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
    tmp_dir.mkdir(parents=True, exist_ok=True)
    stamped: list[Path] = []
    for idx, e in enumerate(gif_entries):
        src = frames_dir / str(e["file"])
        pct = int(e["pct"])
        la = float(e["locker_deg"])
        pa = float(e["porch_deg"])
        le = float(e["locker_eng_pct"])
        pe = float(e["porch_eng_pct"])

        if pct == 0:
            phase = "STOWED / FLUSH 3.75m x 1.96m OML"
        elif pct == 100:
            phase = "DEPLOYED — LOCKERS & PATIO OPEN"
        else:
            phase = "ARTICULATING"

        line1 = f"Mk3 Lander Can (3.75m x 1.96m)  |  {pct:3d}%  {phase}"
        line2 = f"LOCKER {la:5.1f}° (ENG {le:4.1f}%)   EVA PATIO {pa:4.1f}° (ENG {pe:4.1f}%)   DRIFT 0.000mm"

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

    # Remove stale multi-variant filenames from previous iteration
    for stale in ("p1_01_variants_ortho.png", "p1_04_details_and_fit.png", "p1_05_deploy_anim.gif"):
        sp = RENDERS_DIR / stale
        if sp.is_file():
            sp.unlink()

    with tempfile.TemporaryDirectory(prefix="mk3_p1_") as td:
        tmp = Path(td)

        ov_tiles = [
            (FRAMES_DIR / str(e["file"]), str(e["title"]), str(e["sub"]))
            for e in manifest["overview_panels"]
        ]
        _build_2x2_sheet(ov_tiles, OUT_OVERVIEW, tile_w=800, tile_h=480, header_h=40, font_bold=font_bold, font_mono=font_mono, tmp_dir=tmp / "ov")

        macro_tiles = [
            (FRAMES_DIR / str(e["file"]), str(e["title"]), str(e["sub"]))
            for e in manifest["macro_panels"]
        ]
        _build_2x2_sheet(macro_tiles, OUT_MACRO, tile_w=760, tile_h=480, header_h=40, font_bold=font_bold, font_mono=font_mono, tmp_dir=tmp / "macro")

        iva_tiles = [
            (FRAMES_DIR / str(e["file"]), str(e["title"]), str(e["sub"]))
            for e in manifest["iva_panels"]
        ]
        _build_2x2_sheet(iva_tiles, OUT_IVA_EGGS, tile_w=800, tile_h=480, header_h=40, font_bold=font_bold, font_mono=font_mono, tmp_dir=tmp / "iva")

        _build_deploy_gif(list(manifest["gif_frames"]), FRAMES_DIR, OUT_GIF, font_bold=font_bold, font_mono=font_mono, tmp_dir=tmp / "gif", fps=10)

    for outp in (OUT_OVERVIEW, OUT_MACRO, OUT_IVA_EGGS, OUT_GIF):
        print(f"[Mk3 Pure Lander Phase 1 Assemble] Wrote {outp}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
