"""Label, grid and GIF composition for the ALR-12 Phase 2 renders (pure Python + ffmpeg)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import kinematics as K  # noqa: E402

OUT, RAW = HERE / "out", HERE / "out" / "raw"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
BACKDROP = "0xB9BBBF"
# Shared with builder.py: unique animation poses and orthographic framing.
FRAMES = [0.5 * i / 18 for i in range(18)] + [0.5 + 0.5 * i / 12 for i in range(13)]
ORTHO = {"q4a": (4.20, 0.08)}   # (scale over the longer image side, centre height)
GIF_FPS = 14
LIVE_BELL_Z = -0.822            # measured exit plane of the live restock-engine-terrier-1.mu


def ffmpeg(*args: str) -> None:
    subprocess.run(["/usr/bin/ffmpeg", "-v", "error", "-y", *args], check=True)


def text(s: str, x: str, y: int, size: int = 17, color: str = "white") -> str:
    s = s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\u2019").replace(",", "\\,")
    return f"drawtext=fontfile={FONT}:expansion=none:text='{s}':x={x}:y={y}:fontsize={size}:fontcolor={color}"


def bar(y: int, h: int, w: str = "iw") -> str:
    return f"drawbox=x=0:y={y}:w={w}:h={h}:color=0x1C1F24@0.88:t=fill"


def line(y: float, color: str) -> str:
    return f"drawbox=x=0:y={round(y)}:w=iw:h=2:color={color}@0.9:t=fill"


def panel(name: str, size: tuple[int, int], filters: list[str], dst: Path) -> Path:
    """Flatten one transparent render on the backdrop and draw its overlays."""
    out = dst / f"{name}.png"
    chain = ",".join(filters)
    ffmpeg("-f", "lavfi", "-i", f"color={BACKDROP}:s={size[0]}x{size[1]}", "-i", str(RAW / f"{name}.png"),
           "-filter_complex", f"[0][1]overlay=0:0:format=auto,{chain}", "-frames:v", "1", "-pix_fmt", "rgb24", str(out))
    return out


def stack(paths: list[Path], cols: int, size: tuple[int, int], out: Path) -> None:
    layout = "|".join(f"{(i % cols) * size[0]}_{(i // cols) * size[1]}" for i in range(len(paths)))
    args = [a for p in paths for a in ("-i", str(p))]
    n = "".join(f"[{i}]" for i in range(len(paths)))
    ffmpeg(*args, "-filter_complex", f"{n}xstack=inputs={len(paths)}:layout={layout}", "-frames:v", "1", str(out))


def head(s: str, size: int = 17) -> list[str]:
    return [bar(0, 34), text(s, "12", 9, size)]


def parity(tmp: Path) -> None:
    wide, half = (960, 640), (480, 640)
    nom = K.solve_pose(K.T_NOMINAL)
    scale, mid = ORTHO["q4a"]
    ground, bell = (320 + (mid - z) * 640 / scale for z in (-nom.reach, LIVE_BELL_Z))
    a = panel("q4a", half, head("4  NOMINAL 75% - elevation") + [
        line(ground, "0xC05A2A"), line(bell, "0x2A6FC0"),
        text(f"ground {nom.reach:.3f} m below seam", "10", round(ground) + 7, 13, "0x8A3A14"),
        text(f"live Terrier gap {(nom.reach + LIVE_BELL_Z) * 1000:.0f} mm", "10", round(ground) + 25, 13, "0x1F4F90")], tmp)
    b = panel("q4b", half, head("underside - bore, hose U-loops"), tmp)
    stack([a, b], 2, half, tmp / "q4.png")
    cells = [
        panel("q1", wide, head("1  SLATE GUNMETAL 75% / 45° on live FL-T400 + Terrier") + [
            text("live LT-1", "657", 580, 15, "0x1C1F24"), text("live LT-2", "857", 566, 15, "0x1C1F24")], tmp),
        panel("q2", wide, head("2  SLATE GUNMETAL STOWED 0% beside live LT-1 and LT-2") + [
            text("live LT-1", "537", 612, 15, "0x1C1F24"), text("live LT-2", "697", 612, 15, "0x1C1F24")], tmp),
        panel("q3", wide, head("3  RESTOCK WHITE 75% on live FL-T400 - unpainted feet"), tmp), tmp / "q4.png"]
    stack(cells, 2, wide, OUT / "phase2_parity.png")


def finishes(tmp: Path) -> None:
    names = {"SlateGunmetal": "SLATE GUNMETAL (default)", "RestockWhite": "RESTOCK WHITE", "MatteThermal": "MATTE THERMAL",
             "SatinTitanium": "SATIN TITANIUM"}
    stack([panel(f"fin_{k}", (960, 640), head(v, 18), tmp) for k, v in names.items()], 2, (960, 640), OUT / "phase2_finishes.png")


def closeups(tmp: Path) -> None:
    size = (800, 600)
    gap = K.HINGE_R + K.PAD_SOLE_Z - K.TANK_R
    titles = {
        "c1": f"1  FOOTPAD & ANKLE - DEPLOYED 75% ({2000 * K.PAD_R:.0f} mm dish)", "c2": "2  FOOTPAD & ANKLE - STOWED 0%",
        "c3": "3  HINGE, COLLAR, BARREL & HOSE - DEPLOYED 75%", "c4": "4  HINGE, COLLAR, BARREL & HOSE - STOWED 0%"}
    cells = [panel(k, size, head(v), tmp) for k, v in titles.items()]
    inset = panel("c2i", (270, 270), ["drawbox=x=0:y=0:w=iw:h=ih:color=0x1C1F24:t=3", bar(0, 24),
                                      text(f"side profile - {gap * 1000:.0f} mm sole gap", "10", 6, 13)], tmp)
    fitting = panel("c3i", (270, 270), ["drawbox=x=0:y=0:w=iw:h=ih:color=0x1C1F24:t=3", bar(0, 24),
                                        text("collar swivel banjo + crimp", "10", 6, 13)], tmp)
    for i, sub in ((1, inset), (2, fitting)):
        merged = tmp / f"merged{i}.png"
        ffmpeg("-i", str(cells[i]), "-i", str(sub), "-filter_complex", "[0][1]overlay=W-w-14:H-h-14", "-frames:v", "1", str(merged))
        cells[i] = merged
    stack(cells, 2, size, OUT / "phase2_closeups.png")


def roundtrip(tmp: Path) -> None:
    """Phase 3 sheet: everything shown is the re-imported .mu with its own baked maps and clip."""
    gate = json.loads((OUT / "phase3_gate.json").read_text())
    wide = (960, 640)
    foot = [bar(612, 28), text(f"re-imported oops-alr-125.mu   {gate['tris_active_4leg']} active tris   {gate['mu_mb']} MB   {gate['curves']} curves", "12", 619, 14)]
    live = [text("live LT-1", "657", 580, 15, "0x1C1F24"), text("live LT-2", "857", 566, 15, "0x1C1F24")]
    stowed = [text("live LT-1", "535", 583, 15, "0x1C1F24"), text("live LT-2", "685", 583, 15, "0x1C1F24")]
    cells = [
        panel("r1", wide, head("1  .MU CLIP 0.00 - DEPLOYED 45\u00b0 on live FL-T400 + Terrier") + live + foot, tmp),
        panel("r2", wide, head("2  .MU CLIP 1.00 - STOWED, played from ALR_Deploy") + stowed + foot[:1] + [
            text(f"lowest point {gate['lowest_y']['1.00']:+.3f} m   quaternion min dot {gate['min_quat_dot']}", "12", 619, 14)], tmp),
        panel("r3", wide, head("3  .MU FOOTPAD & ANKLE - baked DIFF + NRM"), tmp),
        panel("r4", wide, head("4  .MU HINGE, COLLAR, BARREL & HOSE - baked DIFF + NRM"), tmp)]
    stack(cells, 2, wide, OUT / "phase3_roundtrip.png")


def uvmaps(tmp: Path) -> None:
    """Phase 3 texture sheet with measured statistics on every panel."""
    st = json.loads((OUT / "phase3_texture_stats.json").read_text())
    tex = HERE.parent / "export/GameData/OOPS_Parts/Parts/ALR"
    slugs = {"SlateGunmetal": ("slate_gunmetal", "barrel", "foot"), "RestockWhite": ("restock_white", "shell", "foot"),
             "MatteThermal": ("matte_thermal", "barrel", "mech"), "SatinTitanium": ("satin_titanium", "barrel", "mech")}
    size, body = (640, 640), "scale=640:556:flags=area,pad=640:640:0:34:color=0x1C1F24"
    cells = []
    for i, (fin, (slug, k1, k2)) in enumerate(slugs.items(), 1):
        out, s = tmp / f"u{i}.png", st[fin]
        a = s["_all"]
        lines = [text(f"{i}  {slug}_DIFF  RGB", "12", 9, 16), text(f"UV coverage {st['coverage_px_pct']}%", "w-tw-12", 10, 13),
                 text(f"atlas median {a['rgb']}  p10-p90 {a['rgb_p10_p90']}  alpha {a['a']}", "12", 598, 13),
                 text(f"{k1} {s[k1]['rgb']} a{s[k1]['a']}   {k2} {s[k2]['rgb']} a{s[k2]['a']}", "12", 618, 13)]
        ffmpeg("-i", str(tex / f"alr12_{slug}_DIFF.png"), "-vf", ",".join(["format=rgb24", body, *lines]), "-frames:v", "1", str(out))
        cells.append(out)
    quads = []
    for fin, (slug, *_) in slugs.items():
        q, a = tmp / f"q_{slug}.png", st[fin]["_all"]
        ffmpeg("-i", str(tex / f"alr12_{slug}_DIFF.png"), "-vf", ",".join([
            "alphaextract,format=rgb24,scale=320:278:flags=area,pad=320:303:0:0:color=0x1C1F24",
            text(f"{slug}  med {a['a']}  p10-p90 {a['a_p10_p90']}", "6", 284, 11)]), "-frames:v", "1", str(q))
        quads.append(q)
    stack(quads, 2, (320, 303), tmp / "q.png")
    ffmpeg("-i", str(tmp / "q.png"), "-vf", "pad=640:640:0:34:color=0x1C1F24," + text("5  SMOOTHNESS ALPHA - all four finishes", "12", 9, 16),
           "-frames:v", "1", str(tmp / "u5.png"))
    n = st["nrm"]
    ffmpeg("-i", str(tex / "alr12_NRM.png"), "-vf", ",".join(["format=rgb24", body, text("6  alr12_NRM  OpenGL +Y", "12", 9, 16),
           text(f"{n['non_neutral_pct']}% non-neutral", "w-tw-12", 10, 13),
           text(f"R min-max {n['r_minmax']}  p1-p99 {n['r_p1_p99']}", "12", 598, 13),
           text(f"G min-max {n['g_minmax']}  p1-p99 {n['g_p1_p99']}", "12", 618, 13)]), "-frames:v", "1", str(tmp / "u6.png"))
    stack([*cells, tmp / "u5.png", tmp / "u6.png"], 3, size, OUT / "phase3_uv_maps.png")


def phase_label(t: float) -> str:
    if t == 0.0:
        return "STOWED"
    if t < 0.5:
        return "MID-FOLD" if abs(t - 0.25) < 0.06 else "FOLD SWEEP"
    for v, s in ((0.5, "DEPLOYED STEEP"), (0.75, "DEPLOYED NOMINAL"), (1.0, "DEPLOYED WIDE")):
        if abs(t - v) < 1e-9:
            return s
    return "DEPLOY LIMIT SWEEP"


def gif(tmp: Path) -> None:
    def cell(i: int) -> Path:
        t, p = FRAMES[i], K.solve_pose(FRAMES[i])
        stance = f"{p.splay:.0f}° from -Z   reach {p.reach:.2f} m" if t >= 0.5 else f"barrel {p.theta:.0f}° from vertical-up"
        return panel(f"f{i:02d}", (640, 480), [
            bar(0, 32), text("ALR-12 VIKING", "12", 8, 16), text(phase_label(t), "w-tw-12", 8, 16),
            bar(448, 32), text(f"{t * 100:.0f}%", "12", 456, 16), text(stance, "w-tw-12", 456, 16),
            f"drawbox=x=70:y=461:w={max(1, round(200 * t))}:h=6:color=0xE08A3C:t=fill"], tmp)

    with ThreadPoolExecutor(3) as ex:
        cells = list(ex.map(cell, range(len(FRAMES))))
    nom, wide, steep = 24, 30, 18
    seq = [nom] * 10 + list(range(nom + 1, wide + 1)) + [wide] * 3 + list(range(wide - 1, steep - 1, -1)) + [steep] * 3
    seq += list(range(steep - 1, -1, -1)) + [0] * 11 + list(range(1, steep + 1)) + [steep] * 2 + list(range(steep + 1, nom))
    lst = tmp / "seq.txt"
    lst.write_text("".join(f"file '{cells[i]}'\nduration {1 / GIF_FPS:.5f}\n" for i in seq))
    src = ["-f", "concat", "-safe", "0", "-i", str(lst)]
    ffmpeg(*src, "-vf", f"fps={GIF_FPS},palettegen=max_colors=224:stats_mode=full", str(tmp / "pal.png"))
    ffmpeg(*src, "-i", str(tmp / "pal.png"), "-lavfi", f"fps={GIF_FPS}[v];[v][1:v]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",
           "-loop", "0", str(OUT / "phase2_anim.gif"))


def main() -> None:
    jobs = {"parity": parity, "finishes": finishes, "closeups": closeups, "gif": gif, "roundtrip": roundtrip, "uvmaps": uvmaps}
    for name in sys.argv[1:] or list(jobs):
        with tempfile.TemporaryDirectory() as d:
            jobs[name](Path(d))


if __name__ == "__main__":
    main()
