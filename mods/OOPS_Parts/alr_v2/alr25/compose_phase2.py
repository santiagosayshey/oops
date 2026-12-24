"""Compose the Phase 2 sheets and GIF.  Usage: compose_phase2.py [sheets] [gif]"""
from __future__ import annotations

import sys

import compose as C
import kinematics as K
from panel_maps import FINISHES

C.RAW = C.OUT / "raw2"
W, H = C.W, C.H
TAG = ":box=1:boxcolor=0x14171b@0.8:boxborderw=5"


def split(a, b, dst, la, lb):
    C.ff("-i", C.RAW / f"{a}.png", "-i", C.RAW / f"{b}.png", "-filter_complex",
         f"[0]{C.txt(la, 14, H - 36, 17, 'white', C.BOLD, TAG)}[a];[1]{C.txt(lb, 14, H - 36, 17, 'white', C.BOLD, TAG)},"
         "pad=iw+8:ih:8:0:0x1d2126[b];[a][b]hstack", "-frames:v", 1, "-update", 1, C.RAW / f"{dst}.png")


def sheets():
    s1 = K.pose(1.0)
    drop, dia = K.Z_BOT - (s1["ankle"][1] - K.ANKLE_H), 2 * s1["ankle"][0]
    m = K.MOUNTS
    rows = (("Engine-mount patterns", "white"), ("1x  centre node (built)", "white"), (f"2x  r {m[2][0]:.3f}  bell <= {m[2][2]:.2f} m", "0x5fd0ff"),
            (f"3x  r {m[3][0]:.3f}  bell <= {m[3][2]:.2f} m", "0xffa040"), (f"4x  r {m[4][0]:.3f}  bell <= {m[4][2]:.2f} m", "0x7be87f"))
    legend = ",".join(C.txt(s, 18, 84 + 28 * i, 16, c, C.BOLD, TAG) for i, (s, c) in enumerate(rows))
    C.grid(("q1", "q2", "q3", "q4", "q5", "q6"), (
        ("1  Deployed 100% beside live ReStock LT-2 and Near Future pod leg", "Live X200-16 (white) stacked on top, Poodle-class engine below, all to scale"),
        ("2  Stowed 0% - flush white cylinder", "Live X200-16 stacked and standing alongside"),
        ("3  Seam to the live X200-16", f"Door skin at R {K.R_TANK:.3f} m, {K.DOOR_GAP * 1000:.1f} mm shadow gap"),
        ("4  Deployed - side ortho", f"Drop {drop:.3f} m below rim, stance dia {dia:.2f} m (near leg hidden)"),
        ("5  Stowed - side ortho", "Nothing outside the 2.50 m cylinder, nothing below the rim"),
        ("6  Aft engine mount, legs deployed", "Markers show 2x / 3x / 4x node and bell positions over the built 1x plate"),
    ), 3, C.OUT / "phase2_parity.png", "ALR-25  2.50 m  |  Phase 2 ReStock parity", {"q6": legend})

    split("m3a", "m3b", "m3", "Hinge, pin and rails", "Knee, strut and chrome rod")
    C.grid(("m1", "m2", "m3", "m4"), (
        ("1  Skid-shoe and gusseted ankle - 100%", "Brushed slate gunmetal, burnished chamfers, rubber waffle sole"),
        ("2  Flush door, skirt and stencils - 0%", "Panel seams, rivets and latch pockets; skirt covers the shoe and strut socket"),
        ("3  Bay carriage  |  lower strut - 100%", "Hinge exposed above the door; bellows on the socket half, chrome on the knee half"),
        ("4  Strut folded into the arm - 60%", "Bottom-ring receiver socket empty"),
    ), 2, C.OUT / "phase2_closeups.png", "ALR-25  |  Phase 2 closeups")

    names = [f"f{i}d" for i in range(4)] + [f"f{i}s" for i in range(4)]
    C.grid(names, [(f, "Deployed 100%") for f in FINISHES] + [(f, "Stowed 0%") for f in FINISHES], 4,
           C.OUT / "phase2_finishes.png", "ALR-25  |  Four finishes, unpainted skid-shoes on all")


if __name__ == "__main__":
    todo = sys.argv[1:] or ["sheets", "gif"]
    if "sheets" in todo:
        sheets()
    if "gif" in todo:
        C.gif("phase2_anim.gif")
