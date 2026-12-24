"""Round-trip QA: re-import the exported oops-alr-0625.mu with its baked maps beside live ReStock.

blender -t 3 --background --python-exit-code 1 --python roundtrip.py -- [quick] [lineups|macros|finishes|compose ...]
Nothing here is built from the CAD modules: meshes, hierarchy, UVs and motion all come from the .mu.
"""

from __future__ import annotations

import contextlib
import io
import math
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))

import builder as B  # noqa: E402
import kinematics as K  # noqa: E402
import materials_pbr as M  # noqa: E402
import phase3 as P  # noqa: E402
import restock_refs as R  # noqa: E402
from render_phase2 import across  # noqa: E402

FPS = 50
LAST = 1 + round(P.SECONDS * FPS)


class Trip(B.Studio):
    def __init__(self, quick):
        self.only, self.quick, self.marks, self.legs = (), quick, {}, {}
        # KSP/Bumped Specular has no metallic term, so nothing in this scene gets one
        M.METAL = 0.0
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.cam, self.rig, self.floor = B.build_studio()
        R.tank()
        R.spark()
        self.lt05 = R.LiveLeg("Ground/restock-leg-1.mu", 1.0, 0.0, 46, -90.0)
        self.lt1 = R.LiveLeg("Ground/restock-leg-2.mu", 1.25, 22.0, 55, 90.0)
        for leg in (self.lt05, self.lt1):
            leg.place((9, 9), 0, B.GROUND, True)
            leg.show(False)

        from io_object_mu.import_mu import import_mu

        sc = bpy.context.scene
        sc.render.fps, sc.frame_start = FPS, 1
        sc.frame_set(1)
        with contextlib.redirect_stdout(io.StringIO()):
            self.root = import_mu(sc.collection, str(P.MU), False, False)[0]
        self.nodes = [self.root, *self.root.children_recursive]
        for o in self.nodes:
            for tr in o.animation_data.nla_tracks if o.animation_data else ():
                tr.mute = False
                for st in tr.strips:
                    st.extrapolation = "HOLD"
        self.meshes = [o for o in self.nodes if o.type == "MESH"]
        self.mats = {f: R.shader(f"baked_{f}", P.diff_png(f), P.NRM_PNG, 0.0) for f in P.KEYS}
        for o in self.meshes:
            o.hide_render = self.leg_of(o) not in K.LEG_SETS[3]
        self.finish("slate")

    @staticmethod
    def leg_of(o):
        while o and not o.name.startswith("Leg_"):
            o = o.parent
        return int(o.name[4:7])

    def finish(self, name):
        for o in self.meshes:
            o.data.materials.clear()
            o.data.materials.append(self.mats[name])

    def clip(self, t):
        """Pose from the re-imported ALR_Deploy curves; t = 0 deployed .. 1 stowed."""
        f = 1 + t * (LAST - 1)
        bpy.context.scene.frame_set(int(f), subframe=f - int(f))
        bpy.context.view_layer.update()

    def snap(self, name, res, *args, spp=40, **kw):
        self.shot(name, 1.0, res, *args, spp=6 if self.quick else spp, **kw)

    def verify(self):
        """Compare every moving node of every leg with the solver, straight from the curves."""
        from mathutils import Matrix

        worst_mm = worst_deg = 0.0
        groups = [g for g in K.PART_GROUPS if g != "Lugs"]
        for i in range(29):
            t = i / 28
            self.clip(t)
            pose = K.pose(1.0 - t)
            for o in self.meshes:
                g = next((g for g in groups if o.name.startswith(g)), None)
                if not g:
                    continue
                at, m, _ = pose[g]
                want = Matrix.Rotation(math.radians(self.leg_of(o)), 4, "Z") @ Matrix.Translation(at) @ Matrix(m).to_4x4()
                worst_mm = max(worst_mm, (o.matrix_world.translation - want.translation).length * 1000)
                turn = o.matrix_world.to_quaternion().rotation_difference(want.to_quaternion()).angle
                worst_deg = max(worst_deg, math.degrees(min(turn, 2 * math.pi - turn)))
        P.say(f"ROUNDTRIP: 56 moving nodes x 29 poses vs solver: max {worst_mm:.3f} mm, {worst_deg:.4f} deg")
        assert worst_mm < 0.1 and worst_deg < 0.05


def lineups(s):
    g, az = B.GROUND, 197
    s.lt05.show(True)
    s.lt1.show(True)
    s.lt05.place(across(az, -1.40, 0.15), az - 60, g, True)
    s.lt1.place(across(az, 1.40, 0.05), az + 60, g, True)
    s.clip(0.0)
    s.snap("rt_dep", (960, 520), (*across(az, 0, 0), 0.62), az, 7, 10.4, lens=80, floor=g)
    s.lt05.place(across(az + 14, -0.95, 0.10), az - 46, g, False)
    s.lt1.place(across(az + 14, 1.02, 0.10), az + 74, g, False)
    s.clip(1.0)
    s.snap("rt_sto", (960, 520), (0, 0, 0.16), az + 14, 7, 6.1, lens=80, floor=g)
    s.lt05.show(False)
    s.lt1.show(False)


def macros(s):
    s.clip(0.0)
    p = K.ankle(1.0)
    s.snap("rt_foot", (480, 520), (p[0] - 0.012, 0, p[2] + 0.012), -48, 24, 0.44, floor=B.GROUND, spp=48)
    s.snap("rt_lug", (480, 520), (0.378, 0.0, -0.018), -60, 14, 0.50, floor=B.GROUND, spp=48)


def flank(s):
    """Stencil on the opposite (+Y) side must read the right way round too."""
    s.clip(0.0)
    s.snap("rt_flank", (480, 400), (0.41, 0.0, -0.05), 75, 14, 0.42, floor=B.GROUND)


def finishes(s):
    s.clip(0.0)
    for f in P.KEYS:
        s.finish(f)
        s.snap(f"rt_fin_{f}", (480, 260), (0.585, 0, -0.205), -64, 9, 1.88, floor=B.GROUND)
    s.finish("slate")


def compose():
    y1, y2 = 40, 560
    panels = [
        ("rt_dep", 0, y1, "DEPLOYED  CLIP 0.0 (REST POSE)"),
        ("rt_sto", 960, y1, "STOWED  CLIP 1.0 (FROM .MU CURVES)"),
        ("rt_foot", 0, y2, "FOOTPAD + ANKLE  BAKED"),
        ("rt_lug", 480, y2, "LUGS, BOLTS, STENCIL  BAKED"),
    ]
    panels += [
        (f"rt_fin_{f}", 960 + 480 * (i % 2), y2 + 260 * (i // 2), M.LABELS[f].split("  ")[0]) for i, f in enumerate(P.KEYS)
    ]
    names = [("ReStock LT-05", 90, 534), ("ALR-06", 455, 534), ("ReStock LT-1", 745, 534)]
    names += [("ReStock LT-05", 1060, 536), ("ALR-06", 1415, 536), ("ReStock LT-1", 1752, 536)]
    extra = [B.text(m, x, y, 13, "0x16191d") for m, x, y in names]
    title = "ALR-06  PHASE 3 ROUND TRIP  |  re-imported oops-alr-0625.mu + baked maps beside live ReStock"
    B.sheet(B.OUT / "phase3_roundtrip.png", (1920, 1080), title, panels, extra)


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    steps = {"lineups": lineups, "macros": macros, "finishes": finishes, "flank": flank}
    picked = [a for a in argv if a in {*steps, "verify", "compose"}] or ["verify", "lineups", "macros", "finishes", "compose"]
    B.WORK.mkdir(parents=True, exist_ok=True)
    if set(picked) - {"compose"}:
        s = Trip("quick" in argv)
        if "verify" in picked:
            s.verify()
        for name, fn in steps.items():
            if name in picked:
                fn(s)
    if "compose" in picked:
        compose()


if __name__ == "__main__":
    main()
