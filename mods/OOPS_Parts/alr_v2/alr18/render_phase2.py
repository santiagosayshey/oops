"""ALR-18 Phase 2 renders: ReStock parity, four finishes + CompactRimless, closeups, GIF.

/home/schau/.local/bin/blender -t 3 --background --python-exit-code 1 \
    --python render_phase2.py -- --mode stills|tags|anim|sheets|gif [--only a,b] [--frames a:b] [--draft]
"""

import argparse
import json
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

import builder as b  # noqa: E402
import kinematics as k  # noqa: E402
import materials_pbr as pbr  # noqa: E402
import restock_refs as refs  # noqa: E402

b.WORK = WORK = Path("/tmp/alr18_phase2")
OUT = b.OUT
PANEL, ANIM_SIZE = b.PANEL, b.ANIM_SIZE
SLATE, WHITE, THERMAL, TITANIUM = pbr.FINISHES
DECK = k.summary()["z_sole"]

# name: finish, collar, deploy, az, elev, target, distance, lens, {ReStock leg: (xy, turn)}
LEGS_DEP = {"LT-1": ((2.55, 0.90), 122), "LT-2": ((3.40, 1.40), 122)}
LEGS_STOW = {"LT-1": ((1.70, 0.20), 122), "LT-2": ((2.35, 0.62), 122)}
SHOTS = {
    "par_dep": (SLATE, "SlimFlange", 1.0, -58, 11, (1.22, 0.76, -0.16), 11.2, 50, LEGS_DEP),
    "par_stow": (SLATE, "SlimFlange", 0.0, -58, 9, (0.62, 0.39, 0.66), 10.6, 50, LEGS_STOW),
    "par_tone": (SLATE, "SlimFlange", 1.0, -58, 8, (-0.78, -2.36, -0.36), 6.0, 50,
                 {"LT-1": ((-0.80, -2.42), 302), "LT-2": ((-1.62, -2.98), 302)}),
    "par_white": (WHITE, "SlimFlange", 1.0, -52, 8, (0.0, -1.10, 0.20), 4.2, 50, {}),
    "fin_slate": (SLATE, "SlimFlange", 1.0, -58, 11, (0, 0, -0.28), 8.0, 50, {}),
    "fin_white": (WHITE, "SlimFlange", 1.0, -58, 11, (0, 0, -0.28), 8.0, 50, {}),
    "fin_thermal": (THERMAL, "SlimFlange", 1.0, -58, 11, (0, 0, -0.28), 8.0, 50, {}),
    "fin_titanium": (TITANIUM, "SlimFlange", 1.0, -58, 11, (0, 0, -0.28), 8.0, 50, {}),
    "fin_compact": (SLATE, "CompactRimless", 1.0, -58, 11, (0, 0, -0.28), 8.0, 50, {}),
    "fin_bracket": (SLATE, "CompactRimless", 0.0, -52, 7, (0.0, -0.98, 0.38), 2.75, 50, {}),
    "foot_dep": (SLATE, "SlimFlange", 1.0, -40, 13, (0, -1.93, -1.08), 1.55, 50, {}),
    "foot_stow": (SLATE, "SlimFlange", 0.0, -50, 11, (0, -1.08, 2.26), 1.65, 50, {}),
    "knee": (SLATE, "SlimFlange", 1.0, -40, 12, (0.0, -1.58, -0.20), 2.95, 50, {}),
    "socket": (SLATE, "SlimFlange", 0.0, -40, 9, (0.0, -1.10, 0.72), 3.25, 50, {}),
}


class Stage:
    """One persistent scene; rebuilt only when the collar variant changes."""

    def __init__(self, samples, size, restock_legs, tanks):
        self.samples, self.size = samples, size
        self.want_legs, self.tanks = restock_legs, tanks
        self.variant = self.finish = None

    def load(self, variant, finish):
        if variant != self.variant:
            _, self.legs, clay = b.assemble(variant=variant)
            clay[0].hide_render = True  # the live ReStock tank replaces the clay one
            self.cam, self.floor, under = b.setup_render(self.samples, self.size)
            under.hide_render = True
            background = bpy.context.scene.world.node_tree.nodes["Background"]
            background.inputs[0].default_value = (0.90, 0.905, 0.91, 1.0)  # neutral tone reference
            bpy.context.scene.view_settings.look = "AgX - Medium High Contrast"
            refs.tank_stack(self.tanks)
            self.live = {n: refs.LiveLeg(n) for n in self.want_legs}
            self.variant, self.finish = variant, None
        if finish != self.finish:
            pbr.apply(finish)
            self.finish = finish

    def aim(self, size, az, elev, target, dist, lens):
        b.aim(self.cam, (None, size, az, elev, target, dist, lens, ""))


def render_stills(only, draft, tags_only=False):
    shots = {n: s for n, s in SHOTS.items() if not only or n in only}
    names = sorted({leg for s in shots.values() for leg in s[-1]})
    stage = Stage(24 if draft else 48, PANEL, names, 2)
    labels = {}
    for name, (finish, variant, deploy, az, elev, target, dist, lens, live) in sorted(
        shots.items(), key=lambda kv: (kv[1][1], kv[1][0])
    ):
        stage.load(variant, finish)
        b.pose_all(stage.legs, deploy)
        for leg_name, leg in stage.live.items():
            leg.show(leg_name in live)
            if leg_name in live:
                leg.place(*live[leg_name], DECK, deploy > 0.5)
        stage.aim(PANEL, az, elev, target, dist, lens)
        bpy.context.view_layer.update()
        labels[name] = {}
        for leg_name in live:
            meshes = stage.live[leg_name].meshes
            if deploy > 0.5:  # a stowed LT-2 carries its foot on top
                meshes = [o for o in meshes if "foot" in o.name]
            lo, hi = refs.bounds(meshes)
            foot = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
            p = world_to_camera_view(bpy.context.scene, stage.cam, foot)
            labels[name][leg_name] = (p.x * PANEL[0], (1 - p.y) * PANEL[1])
        if not tags_only:
            bpy.context.scene.render.resolution_percentage = 50 if draft else 100
            b.render_to(WORK / f"{name}.png")
        (WORK / f"{name}.json").write_text(json.dumps(labels[name]))


def render_anim(frames, draft):
    stage = Stage(8 if draft else 26, ANIM_SIZE, [], 2)
    stage.load("SlimFlange", SLATE)
    stage.aim(ANIM_SIZE, -58, 9, (0.03, 0, 0.50), 10.9, 50)
    first, last = (int(v) for v in (frames or f"0:{len(b.anim_deploys())}").split(":"))
    for i, q in list(enumerate(b.anim_deploys()))[first:last]:
        b.pose_all(stage.legs, q)
        b.render_to(WORK / f"anim_{i:02d}.png")


# ------------------------------------------------------------------ sheets
def cell(name, notes=()):
    """Flattened panel with 'live LT-x' tags under the imported legs."""
    tags = json.loads((WORK / f"{name}.json").read_text())
    layers, row = [], sorted(tags.items(), key=lambda kv: kv[1][0])
    for i, (leg, (x, y)) in enumerate(row):
        crowded = i + 1 < len(row) and row[i + 1][1][0] - x < 110
        drop = 42 if crowded else 16  # stagger neighbours that would collide
        layers.append(b.text(f"LIVE {leg}", int(x) - 44, min(int(y) + drop, PANEL[1] - 28), 18))
    layers += [b.text(t, x, y, size) for t, x, y, size in notes]
    return b.flatten(name, PANEL, ",".join(layers))


def sheets():
    b.sheet(
        "ALR-18 'PHOENIX'  -  PHASE 2 RESTOCK PARITY  (live .mu imports, same light, true scale)",
        [
            (cell("par_dep"), "DEPLOYED 100%  -  ALR-18 SLATE GUNMETAL vs LIVE LT-1 / LT-2"),
            (cell("par_stow"), "STOWED 0%  -  ALR-18 SLATE GUNMETAL vs LIVE LT-1 / LT-2"),
            (cell("par_tone"), "METAL TONE  -  ARM / SHANK / FOOT beside LIVE LT-1 / LT-2"),
            (cell("par_white"), "CERAMIC TONE  -  RESTOCK WHITE on LIVE 1.875 m TANK"),
        ],
        2, OUT / "phase2_parity.png",
    )
    b.sheet(
        "ALR-18 'PHOENIX'  -  PHASE 2 FINISHES + COLLAR OPTIONS",
        [
            (cell("fin_slate"), "SLATE GUNMETAL  [DEFAULT]"),
            (cell("fin_white"), "RESTOCK WHITE"),
            (cell("fin_thermal"), "MATTE THERMAL"),
            (cell("fin_titanium"), "SATIN TITANIUM"),
            (cell("fin_compact"), "COMPACT RIMLESS COLLAR  -  SLATE GUNMETAL"),
            (cell("fin_bracket"), "COMPACT RIMLESS  -  BRACKET DETAIL, STOWED"),
        ],
        3, OUT / "phase2_finishes.png",
    )
    b.sheet(
        "ALR-18 'PHOENIX'  -  PHASE 2 PBR CLOSEUPS  (SLATE GUNMETAL)",
        [
            (cell("foot_dep"), "OCTAGONAL FOOTPAD & CONICAL BOOT \u2014 DEPLOYED 100%"),
            (cell("foot_stow"), "OCTAGONAL FOOTPAD & ANKLE \u2014 STOWED 0% (OUTWARD ROTATION)"),
            (cell("knee"), "FORKED KNEE HINGE / BELLOWS / HOSE / ALR-18 BAND \u2014 DEPLOYED 100%"),
            (cell("socket"), "COLLAR RECEIVER SOCKET / TRUNNION / BELLOWS \u2014 STOWED 0%"),
        ],
        2, OUT / "phase2_closeups.png",
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--frames", default="")
    ap.add_argument("--draft", action="store_true")
    args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    WORK.mkdir(parents=True, exist_ok=True)
    if args.mode == "stills":
        render_stills(set(filter(None, args.only.split(","))), args.draft)
    elif args.mode == "tags":  # refresh caption anchors without rendering
        render_stills({"par_dep", "par_stow", "par_tone"}, True, tags_only=True)
    elif args.mode == "anim":
        render_anim(args.frames, args.draft)
    elif args.mode == "sheets":
        sheets()
    elif args.mode == "gif":
        b.compose_gif("phase2_anim.gif")


if __name__ == "__main__":
    main()
