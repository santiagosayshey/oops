"""ALR-06 Phase 2 look-dev renders beside live ReStock parts.

blender -t 3 --background --python-exit-code 1 --python render_phase2.py -- [stage ...] [shot:NAME ...]
Stages: parity finishes closeups anim (anim0 / anim1 = even / odd frames) compose.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))

import builder as B  # noqa: E402
import kinematics as K  # noqa: E402
import materials_pbr as M  # noqa: E402
import restock_refs as R  # noqa: E402

OUT, WORK, GROUND = B.OUT, B.WORK, B.GROUND
BELL_Z = -0.3241  # measured on the live Spark mesh
MARKS = WORK / "marks2.json"


class Stage(B.Studio):
    def __init__(self, only=(), quick=False, live_legs=False):
        self.only, self.quick, self.marks = only, quick, {}
        bpy.ops.wm.read_factory_settings(use_empty=True)
        M.write_stencil()
        self.legs = B.build_legs(lambda role: M.build("slate", role))
        self.meshes = {ob.data for obs in self.legs.values() for ob in obs.values()}
        self.cam, self.rig, self.floor = B.build_studio()
        R.tank()
        R.spark()
        self.live = []
        if live_legs:
            self.live = [
                R.LiveLeg("Ground/restock-leg-1.mu", 1.0, 0.0, 46, -90.0),
                R.LiveLeg("Ground/restock-leg-2.mu", 1.25, 22.0, 55, 90.0),
            ]

    def shot(self, name, t, res, *args, spp=40, **kw):
        if self.quick:
            spp = 6
        super().shot(name, t, res, *args, spp=spp, **kw)


def across(cam_az, right, depth):
    """Ground point ``right`` metres to screen right and ``depth`` metres toward the camera."""
    a = math.radians(cam_az)
    return (-math.sin(a) * right + math.cos(a) * depth, math.cos(a) * right + math.sin(a) * depth)


def render_parity(s):
    g, az = GROUND, 197
    lt05, lt1 = s.live
    lt05.place(across(az, -1.40, 0.15), az - 60, g, True)
    lt1.place(across(az, 1.40, 0.05), az + 60, g, True)
    s.shot("p2_lineup_dep", 1.0, (1000, 640), (*across(az, 0.0, 0), 0.60), az, 7, 9.0, lens=80, floor=g)
    lt05.place(across(0, -0.36, 0.74), 0, g, True)
    lt1.place(across(0, 0.42, 0.70), 0, g, True)
    s.shot("p2_macro", 1.0, (920, 640), (0.70, 0.02, -0.17), 0, 13, 2.25, lens=70, floor=g)
    lt05.place(across(az + 14, -0.95, 0.10), az - 46, g, False)
    lt1.place(across(az + 14, 1.02, 0.10), az + 64, g, False)
    s.shot("p2_lineup_sto", 0.0, (960, 400), (0, 0, 0.17), az + 14, 7, 7.6, lens=80, floor=g)
    lt05.show(False)
    lt1.show(False)
    marks = (0, BELL_Z, K.SPARK_Z, K.sole_z(1.0))
    s.shot("p2_side", 1.0, (960, 400), (0.10, 0, 0.115), -90, 0, 3.5, ortho=3.05, marks=marks)


def render_finishes(s):
    for name in M.FINISHES:
        M.apply_finish(s.meshes, name)
        s.shot(f"p2_fin_{name}", 1.0, (800, 580), (*across(197, -0.05, 0), -0.09), 197, 12, 3.45, lens=70, floor=GROUND)
    M.apply_finish(s.meshes, "slate")


def render_closeups(s):
    res, g = (800, 580), GROUND
    p, q = K.ankle(1.0), K.ankle(0.0)
    s.shot("p2_foot_dep", 1.0, res, (p[0] - 0.018, 0, p[2] + 0.014), -48, 24, 0.52, floor=g, spp=48)
    s.shot("p2_sole_in", 1.0, (280, 230), (p[0], 0, p[2] - 0.02), -60, -40, 0.26, spp=48)
    s.shot("p2_foot_sto", 0.0, res, (q[0] - 0.006, 0, q[2] - 0.022), -62, 8, 0.50, spp=48)
    s.shot("p2_lug_dep", 1.0, res, (0.365, -0.01, -0.012), -58, 14, 0.62, floor=g, spp=48)
    s.shot("p2_lug_sto", 0.0, res, (0.328, 0, 0.060), -40, 3, 0.68, spp=48)


def render_anim(s, half):
    for i, t in list(enumerate(B.anim_times()))[half::2]:
        s.shot(f"p2an_{i:02d}", t, (640, 480), (0, 0, 0.02), 203, 11, 4.3, floor=GROUND, spp=20)


def compose(marks):
    y1, y2 = 40, 680
    panels = [
        ("p2_lineup_dep", 0, y1, "DEPLOYED 100%"),
        ("p2_macro", 1000, y1, "HARDWARE MATCH, SAME LIGHT"),
        ("p2_lineup_sto", 0, y2, "STOWED 0%"),
        ("p2_side", 960, y2, "SIDE PROFILE  100%"),
    ]
    sole = K.sole_z(1.0)
    tags = (
        ("STACK SEAM Z = 0", -17),
        (f"SPARK BELL EXIT Z = -0.324  ({(BELL_Z - sole) * 1000:.1f} mm)", -17),
        (f"SPARK LOWER NODE Z = -0.400  ({(K.SPARK_Z - sole) * 1000:.1f} mm)", -17),
        (f"SOLE Z = {sole:.3f}", 7),
    )
    extra = []
    for row, (label, dy) in zip(marks["p2_side"], tags, strict=True):
        extra.append(B.rule(960, y2 + row, 960, "0xc8401c"))
        extra.append(B.text(label, 968, y2 + row + dy, 10, "0xffb59a", "0x16191d"))
    names = [("ReStock LT-05", 80, 654), ("ALR-06  SLATE GUNMETAL", 400, 654), ("ReStock LT-1", 795, 654)]
    names += [("ReStock LT-05", 1085, 654), ("ALR-06", 1420, 654), ("ReStock LT-1", 1755, 654)]
    names += [("ReStock LT-05", 155, 796), ("ALR-06", 454, 698), ("ReStock LT-1", 822, 860)]
    extra += [B.text(m, x, y, 13, "0x16191d") for m, x, y in names]
    title = "ALR-06 'SURVEYOR'  PHASE 2  |  live ReStock LT-05, LT-1, 0.625 m tank and Spark under identical lighting"
    B.sheet(OUT / "phase2_parity.png", (1920, 1080), title, panels, extra)

    grid = ((0, 40), (800, 40), (0, 620), (800, 620))
    fin = [(f"p2_fin_{n}", *at, M.LABELS[n]) for n, at in zip(M.FINISHES, grid, strict=True)]
    title = "ALR-06 'SURVEYOR'  PHASE 2 FINISHES  |  footpads stay unpainted on all four"
    B.sheet(OUT / "phase2_finishes.png", (1600, 1200), title, fin, [])
    names = (
        ("p2_foot_dep", "FOOTPAD + BALL ANKLE  DEPLOYED 100%"),
        ("p2_foot_sto", "FOOTPAD + BALL ANKLE  STOWED 0%"),
        ("p2_lug_dep", "RIMLESS LUGS, BOLTS, HINGES, STENCIL  DEPLOYED 100%"),
        ("p2_lug_sto", "RIMLESS LUGS + V-BRACE FOLD  STOWED 0%"),
    )
    cu = [(n, *at, label) for (n, label), at in zip(names, grid, strict=True)]
    cu.insert(1, ("p2_sole_in", 12, 382, "CONTACT SOLE"))
    frame = ["drawbox=x=11:y=381:w=282:h=232:color=0x16191d:t=1"]
    B.sheet(OUT / "phase2_closeups.png", (1600, 1200), "ALR-06 'SURVEYOR'  PHASE 2 CLOSE-UPS  |  SLATE GUNMETAL", cu, frame)


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    only = [a[5:] for a in argv if a.startswith("shot:")]
    stages = set(argv) & {"parity", "finishes", "closeups", "anim", "anim0", "anim1", "compose"}
    stages = stages or {"parity", "finishes", "closeups", "anim", "compose"}
    WORK.mkdir(parents=True, exist_ok=True)
    if stages - {"compose"}:
        s = Stage(only, "quick" in argv, "parity" in stages)
        if "parity" in stages:
            render_parity(s)
            old = json.loads(MARKS.read_text()) if MARKS.exists() else {}
            MARKS.write_text(json.dumps({**old, **s.marks}))
            for leg in s.live:
                leg.show(False)
        if "finishes" in stages:
            render_finishes(s)
        if "closeups" in stages:
            render_closeups(s)
        for half in (0, 1):
            if {"anim", f"anim{half}"} & stages:
                render_anim(s, half)
    if "compose" in stages:
        compose(json.loads(MARKS.read_text()))
        if all((WORK / f"p2an_{i:02d}.png").exists() for i in range(len(B.anim_times()))):
            B.compose_gif("p2an", OUT / "phase2_anim.gif", "ALR-06 'SURVEYOR'  SLATE GUNMETAL")


if __name__ == "__main__":
    main()
