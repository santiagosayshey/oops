"""Re-import the staged oops-alr-1875.mu, shade it only with its baked PNGs, render parity."""

import contextlib
import io
import json
import subprocess
from pathlib import Path

import addon_utils
import bpy
import numpy as np

import builder as b
import kinematics as k
import materials_pbr as pbr
import restock_refs as refs
import uv_bake
from export_alr18_mu import EXPORT, FPS, MU, RAW, SECONDS, say

b.WORK = WORK = RAW / "render"
PANEL = b.PANEL
DECK = k.summary()["z_sole"]
# name: clip time, az, elev, target, distance, {live leg: (xy, turn)}
SHOTS = {
    "rt_dep": (0.0, -58, 11, (1.22, 0.76, -0.16), 11.2,
               {"LT-1": ((2.55, 0.90), 122), "LT-2": ((3.40, 1.40), 122)}),
    "rt_stow": (1.0, -58, 9, (0.62, 0.39, 0.66), 10.6,
                {"LT-1": ((1.70, 0.20), 122), "LT-2": ((2.35, 0.62), 122)}),
    "rt_foot": (0.0, -40, 13, (0, -1.93, -1.06), 1.65, {}),
    "rt_knee": (0.0, -30, 5, (0.0, -1.50, -0.12), 3.15, {}),
}


def _cull_backfaces(mat):
    """KSP draws front faces only, so a flipped or missing face must show as a hole here too."""
    nt = mat.node_tree
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    surface = out.inputs["Surface"].links[0].from_socket
    mix, clear, geo = (nt.nodes.new(t) for t in (
        "ShaderNodeMixShader", "ShaderNodeBsdfTransparent", "ShaderNodeNewGeometry"))
    nt.links.new(geo.outputs["Backfacing"], mix.inputs[0])
    nt.links.new(surface, mix.inputs[1])
    nt.links.new(clear.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])


class Imported:
    """The exported binary: its own meshes, UVs, hierarchy and ALR_Deploy curves."""

    def __init__(self):
        if not addon_utils.check("io_object_mu")[1]:
            addon_utils.enable("io_object_mu")
        from io_object_mu.import_mu import import_mu

        with contextlib.redirect_stdout(io.StringIO()):
            self.root = import_mu(bpy.context.scene.collection, str(MU), False, False)[0]
        self.root.location = (0.0, 0.0, 0.0)
        # same stand-in shader as the live LT-1 / LT-2, fed by the staged PNGs only
        mat = refs.restock_material("rt_alr18", EXPORT / "alr18_slate_gunmetal_DIFF.png",
                                    EXPORT / "alr18_NRM.png", 0.35)
        _cull_backfaces(mat)
        keep = {f"Leg_{a:03d}" for a in k.LEG_SETS[4]}
        self.shown = 0
        for o in [self.root, *self.root.children_recursive]:
            if o.type == "MESH":
                o.data.materials.clear()
                o.data.materials.append(mat)
            if o.animation_data:
                for track in o.animation_data.nla_tracks:
                    track.mute = False
                    for strip in track.strips:
                        strip.extrapolation = "HOLD"
            chain, q = [], o
            while q:
                chain.append(q.name.split("\u2227")[0].split(".")[0])
                q = q.parent
            leg = next((c for c in chain if c.startswith("Leg_")), None)
            hide = (leg is not None and leg not in keep) or chain[0].startswith("COL_") or any(
                c.startswith("CompactRimless") for c in chain)
            o.hide_render = hide
            self.shown += o.type == "MESH" and not hide

    def pose(self, t):
        sc = bpy.context.scene
        f = sc.frame_start + t * SECONDS * sc.render.fps
        sc.frame_set(int(f), subframe=f - int(f))
        bpy.context.view_layer.update()

    def foot(self, name="Leg_000"):
        """World matrix of one imported footpad."""
        leg = next(o for o in self.root.children_recursive if o.name.startswith(name))
        return next(o for o in leg.children_recursive if o.name.startswith("Footpad")).matrix_world


def _freeze(leg):
    """Hold a placed live leg while the scene frame drives our own clip."""
    held = [(o, o.matrix_basis.copy()) for o in [leg.root, *leg.root.children_recursive]]
    for o, basis in held:
        o.animation_data_clear()
        o.matrix_basis = basis


def render(only):
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    WORK.mkdir(parents=True, exist_ok=True)
    clay, _engine = b.build_reference()
    clay.hide_render = True
    b.apply_shaders()
    pbr._engine()
    cam, _, under = b.setup_render(48, PANEL)
    under.hide_render = True
    sc = bpy.context.scene
    sc.render.fps, sc.frame_start = FPS, 1
    sc.world.node_tree.nodes["Background"].inputs[0].default_value = (0.90, 0.905, 0.91, 1.0)
    sc.view_settings.look = "AgX - Medium High Contrast"
    refs.tank_stack(2)
    shots = {n: s for n, s in SHOTS.items() if not only or n in only}
    live = {}
    for name, (t, *_, legs) in shots.items():
        for tag, (xy, turn) in legs.items():
            leg = refs.LiveLeg(tag)
            leg.place(xy, turn, DECK, t < 0.5)
            _freeze(leg)
            live[(name, tag)] = leg
    alr = Imported()
    for t in (0.0, 1.0):  # the imported clip itself must land on the solver
        alr.pose(t)
        want, got = k.solve_leg_pose(1.0 - t), alr.foot()
        gap = (got.to_translation() - Vector(want.A)).length
        deck = (got.to_3x3() @ Vector((0, 0, 1))).normalized()
        say(f"round trip t={t:.0f}: ankle error {1000 * gap:.3f} mm, deck normal "
            f"({deck.x:.3f}, {deck.y:.3f}, {deck.z:.3f}), {alr.shown} meshes shown")
        assert gap < 5e-4 and (deck - Vector(want.top_normal)).length < 1e-3
    for name, (t, az, elev, target, dist, legs) in shots.items():
        alr.pose(t)
        for (shot, _), leg in live.items():
            leg.show(shot == name)
        b.aim(cam, (None, PANEL, az, elev, target, dist, 50, ""))
        bpy.context.view_layer.update()
        tags = {}
        for tag in legs:
            meshes = live[(name, tag)].meshes
            if t < 0.5:
                meshes = [o for o in meshes if "foot" in o.name]
            lo, hi = refs.bounds(meshes)
            at = world_to_camera_view(sc, cam, Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z)))
            tags[tag] = (at.x * PANEL[0], (1 - at.y) * PANEL[1])
        (WORK / f"{name}.json").write_text(json.dumps(tags))
        b.render_to(WORK / f"{name}.png")


# ------------------------------------------------------------------ sheets
def _read_png(path):
    """(H, W, 4) uint8, straight alpha, row 0 at the top."""
    raw = subprocess.run(
        ["/usr/bin/ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-f", "rawvideo",
         "-pix_fmt", "rgba", "-"], capture_output=True, check=True, timeout=60).stdout
    return np.frombuffer(raw, np.uint8).reshape(uv_bake.SIZE, uv_bake.SIZE, 4)


def _tile(img, px):
    """Box-filtered square thumbnail from an RGB or L array."""
    f = uv_bake.SIZE // px
    a = img.reshape(px, f, px, f, -1).mean((1, 3))
    return np.rint(np.repeat(a, 3, 2) if a.shape[2] == 1 else a).astype(np.uint8)


def _uv_sheet():
    stats = json.loads((RAW / "stats.json").read_text())
    big, small, bar = 1024, 512, 118
    slate = _read_png(EXPORT / "alr18_slate_gunmetal_DIFF.png")
    top = [_tile(slate[..., :3], big), _tile(slate[..., 3:], big),
           _tile(_read_png(EXPORT / "alr18_NRM.png")[..., :3], big)]
    low = []
    for finish in pbr.FINISHES[1:]:
        img = _read_png(EXPORT / f"{uv_bake.diff_stem(finish)}.png")
        low += [_tile(img[..., :3], small), _tile(img[..., 3:], small)]
    width = 3 * big + 40
    height = 70 + bar + big + bar + small + 20
    sheet = np.zeros((height, width, 3), np.uint8)
    sheet[:] = (0x23, 0x27, 0x2C)
    y0, y1 = 70 + bar, 70 + bar + big + bar
    for i, t in enumerate(top):
        x = 10 + i * (big + 10)
        sheet[y0:y0 + big, x:x + big] = t
    for i, t in enumerate(low):
        x = 10 + (i // 2) * (big + 10) + (i % 2) * small
        sheet[y1:y1 + small, x:x + small] = t
    base = WORK / "uv_base.png"
    uv_bake.write_png(base, sheet[::-1])

    s, n = stats["Slate Gunmetal"], stats["nrm"]

    def row(finish, *slots):
        r = stats[finish]
        return "   ".join(f"{slot} {r[slot]['rgb']} a{r[slot]['a']}" for slot in slots)

    lines = [("ALR-18 'PHOENIX'  -  PHASE 3 BAKED ATLAS  2048 x 2048   |   UV area coverage "
              f"{stats['uv_area_coverage_pct']} %   |   texels covered "
              f"{stats['texel_coverage_pct']} %", 16, 20, 28)]
    heads = [
        ("1  alr18_slate_gunmetal_DIFF  RGB",
         f"atlas median {s['_all']['rgb']}   p10-p90 {s['_all']['rgb_p10_p90']}",
         row("Slate Gunmetal", "Arm", "Band", "Pocket")),
        ("2  alr18_slate_gunmetal_DIFF  SMOOTHNESS ALPHA",
         f"atlas median {s['_all']['a']}   p10-p90 {s['_all']['a_p10_p90']}",
         f"Arm p10-p90 {s['Arm']['a_p10_p90']}   Rod a{s['Rod']['a']} ({s['Rod']['pct']} % of atlas)"
         f"   Rubber a{s['Rubber']['a']}"),
        ("3  alr18_NRM  OPENGL +Y",
         f"R p1-p99 {n['r_p1_p99']}   G p1-p99 {n['g_p1_p99']}",
         f"non-neutral {n['non_neutral_pct']} %   min-max R {n['r_minmax']} G {n['g_minmax']}"),
    ]
    picks = {"Restock White": ("Arm", "Mech", "Foot"), "Matte Thermal": ("Arm", "Mech", "Foot"),
             "Satin Titanium": ("Arm", "Mech", "Foot")}
    tails = [
        (f"{i + 4}  {uv_bake.diff_stem(f)}  RGB + ALPHA",
         f"atlas median {stats[f]['_all']['rgb']}   alpha median {stats[f]['_all']['a']}"
         f"   p10-p90 {stats[f]['_all']['a_p10_p90']}", row(f, *picks[f]))
        for i, f in enumerate(pbr.FINISHES[1:])
    ]
    for group, y in ((heads, 70), (tails, 70 + bar + big)):
        for i, (title, one, two) in enumerate(group):
            x = 16 + i * (big + 10)
            lines += [(title, x, y + 14, 26), (one, x, y + 52, 20), (two, x, y + 80, 20)]
    chain = ",".join(b.text(t, x, y, size, "0xF2F4F6") for t, x, y, size in lines)
    b.ffmpeg("-i", base, "-vf", chain, "-frames:v", 1, b.OUT / "phase3_uv_maps.png")


def sheets():
    import render_phase2 as p2

    b.WORK = p2.WORK = WORK
    head = "EXPORTED .MU"
    b.sheet(
        "ALR-18 'PHOENIX'  -  PHASE 3 ROUND TRIP  (staged .mu + baked PNGs + imported clip)",
        [
            (p2.cell("rt_dep"), f"{head} DEPLOYED 100% vs LIVE RESTOCK LT-1 / LT-2"),
            (p2.cell("rt_stow"), f"{head} STOWED 0% vs LIVE RESTOCK LT-1 / LT-2"),
            (p2.cell("rt_foot"), f"{head} MACRO: OCTAGONAL FOOTPAD & CONICAL BOOT (DEPLOYED)"),
            (p2.cell("rt_knee"), f"{head} MACRO: FORKED KNEE / BELLOWS / SOCKET / TRUNNION (DEPLOYED)"),
        ],
        2, b.OUT / "phase3_roundtrip.png",
    )
    _uv_sheet()
