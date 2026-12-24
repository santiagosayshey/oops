"""Compose the Phase 1 contact sheets and the ping-pong GIF with ffmpeg (stdlib only).  Usage: compose.py [sheets] [gif]"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import math
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kinematics as K  # noqa: E402

RAW, OUT = HERE / "out" / "raw", HERE / "out"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
W, H = 960, 660
GIF_T = [1.0 - 0.4 * i / 10 for i in range(11)] + [0.6 - 0.6 * i / 17 for i in range(1, 18)]


def esc(s):
    return s.replace("\\", "\\\\").replace("'", "\u2019").replace(":", "\\:").replace(",", "\\,").replace("%", "\\%")


def txt(s, x, y, size, color="white", font=BOLD, box=""):
    return f"drawtext=fontfile={font}:expansion=none:text='{esc(s)}':x={x}:y={y}:fontsize={size}:fontcolor={color}{box}"


def ff(*args):
    subprocess.run(["/usr/bin/ffmpeg", "-loglevel", "error", "-y", *map(str, args)], check=True)


def panel(title, sub):
    return (f"drawbox=x=0:y=0:w=iw:h=62:color=0x1d2126@0.88:t=fill,{txt(title, 16, 10, 21)},"
            f"{txt(sub, 16, 38, 15, '0xc9ced6', FONT)},drawbox=x=0:y=0:w=iw:h=ih:color=0x1d2126:t=2")


def grid(names, labels, cols, dst, header, extra=None):
    """Label raw panels, tile them and add a header bar."""
    args, chains = [], []
    for i, n in enumerate(names):
        args += ["-i", RAW / f"{n}.png"]
        chains.append(f"[{i}]{panel(*labels[i])}{(',' + extra[n]) if extra and n in extra else ''}[p{i}]")
    rows = len(names) // cols
    for r in range(rows):
        chains.append("".join(f"[p{r * cols + c}]" for c in range(cols)) + f"hstack={cols}[r{r}]")
    chains.append("".join(f"[r{r}]" for r in range(rows)) + f"vstack={rows}[g]")
    chains.append(f"[g]pad=iw:ih+54:0:54:0x14171b,{txt(header, 18, 15, 24)}[o]")
    ff(*args, "-filter_complex", ";".join(chains), "-map", "[o]", "-frames:v", 1, "-update", 1, dst)


def sheets():
    s1 = K.pose(1.0)
    drop = K.Z_BOT - (s1["ankle"][1] - K.ANKLE_H)
    stow = K.FOOT_TOE_Z_STOW - K.Z_BOT
    m = K.MOUNTS
    legend = ",".join(txt(s, 18, H - 104 + 24 * i, 16, c, BOLD, ":box=1:boxcolor=0x14171b@0.8:boxborderw=4") for i, (s, c) in enumerate((
        ("1x  centre  (installed)", "white"),
        (f"2x  r {m[2][0]:.3f}  bell <= {m[2][2]:.2f} m", "0x5fd0ff"),
        (f"3x  r {m[3][0]:.3f}  bell <= {m[3][2]:.2f} m", "0xffa040"),
        (f"4x  r {m[4][0]:.3f}  bell <= {m[4][2]:.2f} m", "0x7be87f"))))
    grid(("p1", "p2", "p3", "p4", "p5", "p6"), (
        ("1  Deployed 100%", "Reference 2.50 m tank, Poodle-class twin bell, red ring = Skipper Bare exit plane"),
        ("2  Deployed 100% - side ortho", f"Drop {drop:.3f} m below rim, stance dia {2 * s1['ankle'][0]:.2f} m, soles level (near leg hidden)"),
        ("3  Phase 1 done 60%", "Strut unlatched, short, folded inside the clamshell cavity; rim socket empty (near leg hidden)"),
        ("4  Stowed 0%", "Clamshells closed over the bays, skid-shoes nested at the bay mouths"),
        ("5  Stowed 0% - side ortho", f"Lowest leg hardware {stow * 1000:.0f} mm above the rim line, 0 protrusion"),
        ("6  Aft mount plate, legs deployed", "1x plate built; 2x / 3x / 4x node patterns overlaid; open rim notches = strut sockets"),
    ), 3, OUT / "phase1_overview.png", "ALR-25 'Insight'  2.50 m  oops-alr-250  |  Phase 1 blockout + kinematics", {"p6": legend})
    # closeup panel 4 = 60% tuck beside 0% flush seam
    ff("-i", RAW / "c4a.png", "-i", RAW / "c4b.png", "-filter_complex",
       f"[0]{txt('60%', 14, H - 40, 22, 'white', BOLD, ':box=1:boxcolor=0x14171b@0.8:boxborderw=6')}[a];"
       f"[1]{txt('0%', 14, H - 40, 22, 'white', BOLD, ':box=1:boxcolor=0x14171b@0.8:boxborderw=6')},pad=iw+8:ih:8:0:0x1d2126[b];[a][b]hstack",
       "-frames:v", 1, "-update", 1, RAW / "c4.png")
    grid(("c1", "c2", "c3", "c4"), (
        ("1  Skid-shoe and gusseted ankle - 100%", "Curved lips both ends, twin saddle gussets, forked clevis, waffle sole"),
        ("2  Skid-shoe nested at bay mouth - 0%", "Toe down, deck outward, above the bottom ring and strut socket"),
        ("3  Clamshell, CNC arm, bellows strut, hose - 100%", "Strut eye latched in the recessed bottom-ring receiver"),
        ("4  Strut tucked 60%  |  flush bay seam 0%", "Clevis eye clear of the socket; shell edge rides over the bay trim"),
    ), 2, OUT / "phase1_closeups.png", "ALR-25 'Insight'  |  Phase 1 mechanism closeups")


def caption(t, retract):
    if t > 0.999:
        return "DEPLOYED - LATCHED"
    if t < 0.001:
        return "STOWED - BAYS CLOSED"
    if abs(t - 0.6) < 1e-6:
        return "STRUT TUCKED - SOCKET EMPTY"
    if t > 0.6:
        return "PHASE 1 - STRUT UNLATCH + TUCK" if retract else "PHASE 1 - STRUT EXTEND + LATCH"
    return "PHASE 2 - RETRACT + CLOSE BAY" if retract else "PHASE 2 - OPEN BAY + EXTEND"


def gif(name="phase1_anim.gif"):
    n = len(GIF_T)
    seq = [(i, True) for i in range(n)] + [(i, False) for i in range(n - 2, 0, -1)]
    tmp = RAW / "cap"
    tmp.mkdir(exist_ok=True)
    for old in tmp.glob("f_*.png"):   # our own numbered caption frames
        old.unlink()

    def one(job):
        k, (i, ret) = job
        t = GIF_T[i]
        bar = max(1, math.floor(608 * t))
        vf = (f"drawbox=x=0:y=432:w=640:h=48:color=0x14171b@0.92:t=fill,{txt(f'{t * 100:.0f}%', 16, 443, 20)},"
              f"{txt(caption(t, ret), 84, 445, 17, '0xffc46b' if t >= 0.6 else '0x8fd3ff')},"
              f"{txt('ALR-25', 566, 445, 16, '0x9aa3ad', FONT)},drawbox=x=16:y=471:w={bar}:h=4:color=white:t=fill,"
              f"drawbox=x={16 + int(608 * 0.6)}:y=468:w=2:h=10:color=0xffc46b:t=fill")
        ff("-i", RAW / f"gif_{i:02d}.png", "-vf", vf, tmp / f"c_{k:03d}.png")

    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one, enumerate(seq)))
    f = 0
    for k, (i, _) in enumerate(seq):
        hold = 12 if i in (0, n - 1) else 8 if abs(GIF_T[i] - 0.6) < 1e-6 else 1
        for _ in range(hold):
            link = tmp / f"f_{f:03d}.png"
            link.symlink_to(f"c_{k:03d}.png")
            f += 1
    src = ("-framerate", 14, "-i", tmp / "f_%03d.png")
    ff(*src, "-vf", "palettegen=max_colors=192:stats_mode=full", "-frames:v", 1, "-update", 1, RAW / "palette.png")
    ff(*src, "-i", RAW / "palette.png", "-lavfi", "paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle", "-loop", 0, OUT / name)


if __name__ == "__main__":
    todo = sys.argv[1:] or ["sheets", "gif"]
    if "sheets" in todo:
        sheets()
    if "gif" in todo:
        gif()
