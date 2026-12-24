"""ALR-37 Phase 2 look-dev: live ReStock parity, finishes, macros and the shaded GIF.

blender -b -t 3 --python-exit-code 1 --python render_phase2.py -- <keys...>
  p0..p3 parity | n0..n3 finishes | s0..s3 stowed insets | m0..m3 macros | f0..f24 GIF frames
  draft          = quarter samples (put it with the keys)
  compose        = sheets + GIF from the rendered keys
"""
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import builder as B  # noqa: E402
import bpy  # noqa: E402
import kinematics as K  # noqa: E402
import materials_pbr as P  # noqa: E402
import restock_live as L  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

B.TMP = TMP = HERE / "out" / "_tmp2"
OUT = B.OUT
CELL, INSET = (960, 720), (250, 300)
B.CELLS.update({"p": CELL, "n": CELL, "m": CELL})
PROP_XY = (5.55, 4.40)          # X200-32 + LT-2 stand, to the right of the hero camera
LT2_TILT = 35.0                 # its legacy 35 deg node_attach: housing back and sole both come out true


def scene(finish, live):
    w = B.build(lambda: P.make(finish))
    cam = B.setup_render(w)
    sc = bpy.context.scene
    sc.view_settings.look = "AgX - Medium High Contrast"
    for o in sc.objects:        # neutral studio: soft key, weak fill, even sky
        if o.type == "LIGHT":
            o.data.energy = 4.5 if o.name == "Key" else 1.1
            o.data.angle = math.radians(9 if o.name == "Key" else 30)
    bg = sc.world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.90, 0.91, 0.93, 1.0)
    bg.inputs[1].default_value = 0.95
    w["cam"] = cam
    w["block_tank"] = bpy.data.objects["RefUpperTank"]
    w["block_tank"].hide_render = True
    w["engines"] = [o for o in bpy.data.objects if o.name.startswith("RefEngine")]
    w["s3"], w["prop"], w["loose"] = [], [], []
    if live:
        ft = "FuelTank/restock-fueltank-"
        white = L.material("live_375_white", ft + "375-1", 0.0)
        r, o = L.part(ft + "375-3.mu", "TankSmall", white)
        L.stand(r, o, (0, 0), K.H_TANK, 0.0)
        w["s3"] = o
        lo, hi = L.bounds(o)
        print(f"LIVE S3-3600 dia {hi.x - lo.x:.3f} m, z {lo.z:.3f}..{hi.z:.3f}")
    return w


def add_props(w):
    """X200-32 standing on four live LT-2 legs, plus one loose LT-2 beside an ALR shoe."""
    white = L.material("live_25_white", "FuelTank/restock-fuel-tank-25-2", 0.0)
    metal = L.material("live_legs", "Ground/restock-legs-1", 0.45)
    zg = K.z_ground()

    def leg(az, xy, radius):
        r, o = L.part("Ground/restock-leg-3.mu", None, metal, 1.25)
        r.matrix_world = Matrix.Rotation(math.radians(LT2_TILT), 4, "X") @ r.matrix_world
        bpy.context.view_layer.update()
        base = [m for m in o if m.name.startswith("base")]
        wall = min((m.matrix_world @ v.co).y for m in base for v in m.data.vertices)
        # the housing back is -Y; point +Y (the splay) outward at azimuth az
        r.matrix_world = (Matrix.Translation((*xy, 0)) @ Matrix.Rotation(math.radians(az - 90), 4, "Z")
                          @ Matrix.Translation((0, radius - wall - 0.004, 0)) @ r.matrix_world)
        lo, _ = L.bounds(o)
        r.matrix_world = Matrix.Translation((0, 0, zg - lo.z)) @ r.matrix_world
        bpy.context.view_layer.update()
        top = max((m.matrix_world @ v.co).z for m in base for v in m.data.vertices)
        return o, top
    for az in (20, 110, 200, 290):
        o, top = leg(az, PROP_XY, 1.25)
        w["prop"] += o
    r, o = L.part("FuelTank/restock-fueltank-25-2.mu", "25TankMedWhite", white)
    h = L.stand(r, o, PROP_XY, top - 0.95, 65.0)
    w["prop"] += o
    print(f"LIVE X200-32 h {h:.3f}, LT-2 mount top {top:.3f}, ground {zg:.3f}")
    o, _ = leg(-52, (0, 0), 0.0)
    lo, hi = L.bounds([m for m in o if m.name.startswith("foot")])
    top_root = o[0]
    while top_root.parent:
        top_root = top_root.parent
    top_root.matrix_world = Matrix.Translation((5.75 - (lo.x + hi.x) / 2, 0.78 - (lo.y + hi.y) / 2, 0)) @ top_root.matrix_world
    w["loose"] = o


def show(w, **on):
    for g in ("s3", "prop", "loose", "engines"):
        for o in w[g]:
            o.hide_render = not on.get(g, False)
    w["ground"].hide_render = not on.get("ground", True)


Q = (11.5, -14.5)
A1, A0 = K.solve_pose(1.0)["ankle"], K.solve_pose(0.0)["ankle"]
PARITY = [
    ("Deployed 100% | S3-3600 + ALR-37 + 5x Vector  vs  X200-32 + LT-2", 1.0,
     dict(eye=(16.6, -16.6, 4.6), target=(2.35, 1.85, 1.62), lens=52), dict(s3=1, prop=1, engines=1)),
    ("Stowed 0% | S3-3600 + ALR-37  vs  X200-32 + LT-2", 0.0,
     dict(eye=(16.6, -16.6, 4.6), target=(2.75, 2.15, 1.62), lens=56), dict(s3=1, prop=1, engines=1)),
    ("Seam Match | Live S3-3600 (top)  on  ALR-37 (bottom)", 0.0,
     dict(eye=(5.6, -6.6, 3.9), target=(0.95, -0.75, 3.28), lens=56), dict(s3=1)),
    ("Metal & Rubber | ALR-37 Skid-Shoe  vs  Live LT-2", 1.0,
     dict(eye=(8.1, -4.0, -0.35), target=(4.95, 0.22, -1.12), lens=50), dict(prop=0, loose=1)),
]
MACRO = [
    ("Skid-Shoe & Single-Pin Forged Ankle — Deployed 100%", 1.0,
     dict(eye=(A1[0] + 1.85, -2.75, A1[1] + 1.00), target=(A1[0] - 0.05, 0, A1[1] - 0.10), lens=74), {}),
    ("Skid-Shoe & Single-Pin Forged Ankle — Stowed 0%", 0.0,
     dict(eye=(A0[0] + 1.75, -3.10, A0[1] + 0.75), target=(A0[0] + 0.08, 0, A0[1] - 0.06), lens=66), dict(s3=1)),
    ("Yoke, Collar, Beam, Pusher & Flush Pocket — Deployed 100%", 1.0,
     dict(eye=(7.9, -8.4, 3.3), target=(1.75, -0.45, 1.70), lens=64), dict(s3=1, engines=1)),
    ("Flush Pocket, Retracted Pusher & Aft Bulkhead — Stowed 0%", 0.0,
     dict(eye=(5.0, -4.6, -1.9), target=(0.98, -0.80, 1.48), lens=41), dict(s3=1, ground=0)),
]
FIN = dict(eye=(10.6, -12.6, 2.7), target=(0.0, 0.1, 0.55), lens=52)
FIN_STOW = dict(eye=(10.6, -12.6, 2.7), target=(0.0, 0.0, 1.05), lens=64)
FRAME = dict(eye=(*Q, 4.6), target=(0, 0, 1.15), lens=40)


def main():
    args = set(sys.argv[sys.argv.index("--") + 1:])
    draft = "draft" in args
    n = (lambda full: max(8, full // 4)) if draft else (lambda full: full)
    TMP.mkdir(parents=True, exist_ok=True)

    def shoot(w, key, t, kw, on, res, spp):
        B.set_pose(w, t)
        show(w, **on)
        B.shoot(w["cam"], TMP / f"{key}_raw.png", res=res, samples=n(spp), **kw)
    white = sorted(k for k in args if k[0] in "pmf" and k[1:].isdigit())
    if white:
        w = scene("Restock White", True)
        if any(k[0] == "p" for k in white):
            add_props(w)
        for k in white:
            i = int(k[1:])
            if k[0] == "f":
                shoot(w, k, 1.0 - i / (B.N_FRAMES - 1), FRAME, dict(s3=1, engines=1), (640, 480), 20)
            else:
                title, t, kw, on = (PARITY if k[0] == "p" else MACRO)[i]
                shoot(w, k, t, kw, on, CELL, 48)
                B.label(TMP / f"{k}_raw.png", TMP / f"{k}.png", title, k)
    for i, finish in enumerate(P.FINISHES):
        if f"n{i}" in args or f"s{i}" in args:
            w = scene(finish, False)
            if f"n{i}" in args:
                shoot(w, f"n{i}", 1.0, FIN, dict(engines=1), CELL, 48)
            if f"s{i}" in args:
                shoot(w, f"s{i}", 0.0, FIN_STOW, dict(engines=1), INSET, 48)
    if "compose" in args:
        compose()


def compose():
    for i, f in enumerate(P.FINISHES):
        t = B.text(f"n{i}", f + (" [Default]" if i == 0 else ""), 14, 13, 27, box="0xf4f5f6")
        c = B.text(f"s{i}", "Stowed 0%", CELL[0] - INSET[0] - 5, 22, 17, box="0xf4f5f6")
        B.ff("-i", TMP / f"n{i}_raw.png", "-i", TMP / f"s{i}_raw.png", "-filter_complex",
             f"[1]pad=iw+6:ih+6:3:3:0x30343a[s];[0][s]overlay=W-w-10:10,format=rgb24,{t},{c}", "-frames:v", 1, TMP / f"n{i}.png")
    for tag, name, title in (("p", "parity", "Live ReStock Parity | Restock White"), ("n", "finishes", "Concept E Finishes"),
                             ("m", "closeups", "PBR Macros | Restock White")):
        B.sheet([TMP / f"{tag}{i}.png" for i in range(4)], 2, OUT / f"phase2_{name}.png", f"{B.NAME} | Phase 2 | {title}", CELL)
    for i in range(B.N_FRAMES):
        (TMP / f"a{i:02d}_raw.png").write_bytes((TMP / f"f{i}_raw.png").read_bytes())
    B.gif(OUT / "phase2_anim.gif")


if __name__ == "__main__":
    main()
