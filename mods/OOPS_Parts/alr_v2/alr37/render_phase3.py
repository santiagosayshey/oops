"""ALR-37 Phase 3 QA: re-import the staged .mu, play its own clip, and render it beside live ReStock parts.

blender -b -t 3 --python-exit-code 1 --python render_phase3.py -- check | r1 r2 r3 r4 [draft] | sheets
"""
import contextlib
import io
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import builder as B  # noqa: E402
import bpy  # noqa: E402
import export_mu as X  # noqa: E402
import kinematics as K  # noqa: E402
import materials_pbr as P  # noqa: E402
import render_phase2 as R2  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

B.TMP = TMP = X.WORK
MU = X.STAGE / "oops-alr-375.mu"
B.CELLS["r"] = R2.CELL
SHOWN = {"AftBulkhead", "TankShell_4x", "MountPlate_1x", "Leg_000", "Leg_090", "Leg_180", "Leg_270"}
MOVING = ("PrimaryLeg", "Pusher_Outer", "Pusher_Mid", "Pusher_Rod", "Footpad")


def base(o):
    return o.name.split(".")[0].rstrip("\u2227")


def staged_material(finish=0):
    """KSP/Bumped Specular stand-in on the staged PNGs: RGB albedo, A = smoothness, OpenGL +Y normals.
    Back faces are transparent, as in Unity, so an inverted surface disappears."""
    mat = bpy.data.materials.new("staged")
    mat.use_nodes = True
    g = P.Net(mat)
    out, b = g.n("ShaderNodeOutputMaterial"), g.n("ShaderNodeBsdfPrincipled", {"Specular IOR Level": 0.4})
    cull = g.n("ShaderNodeMixShader", {0: g.n("ShaderNodeNewGeometry").outputs["Backfacing"], 1: b.outputs[0], 2: g.n("ShaderNodeBsdfTransparent").outputs[0]})
    g.t.links.new(cull.outputs[0], out.inputs[0])
    d = bpy.data.images.load(str(X.STAGE / f"{X.STEMS[finish]}.png"))
    d.alpha_mode = "CHANNEL_PACKED"
    n = bpy.data.images.load(str(X.STAGE / f"{X.NRM}.png"))
    n.colorspace_settings.name = "Non-Color"
    dt, nt = g.n("ShaderNodeTexImage", image=d), g.n("ShaderNodeTexImage", image=n)
    g.set(b.inputs["Base Color"], dt.outputs[0])
    g.set(b.inputs["Roughness"], g.m("SUBTRACT", 1.0, dt.outputs[1], clamp=True))
    g.set(b.inputs["Metallic"], g.mul(g.ramp(dt.outputs[1], 0.30, 0.42), 0.45))     # same metal treatment as the live LT-2
    g.set(b.inputs["Normal"], g.n("ShaderNodeNormalMap", {"Color": nt.outputs[0]}).outputs[0])
    return mat


def load(coll_parent, lift=K.H_TANK / 2, finish=0):
    """Import the staged .mu untouched, bind its staged textures, show only the default subtypes."""
    import addon_utils
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    from io_object_mu.import_mu import import_mu
    sc = bpy.context.scene
    sc.render.fps, sc.frame_start = X.FPS, 0
    coll = bpy.data.collections.new("roundtrip")
    coll_parent.children.link(coll)
    before = set(bpy.data.objects)
    with contextlib.redirect_stdout(io.StringIO()):
        root = import_mu(coll, str(MU), False, False)[0]
    root.location = (0, 0, lift)
    mine = [o for o in bpy.data.objects if o not in before]
    model = next(o for o in root.children if base(o) == "ALR37_Model")
    mat, nodes = staged_material(finish), {}
    for top in model.children:
        for o in [top, *top.children_recursive]:
            if o.type == "MESH" and not base(o).startswith("COL_"):
                o.hide_render = base(top) not in SHOWN
                o.data.materials.clear()
                o.data.materials.append(mat)
                nodes[base(top), base(o)] = o
            else:
                o.hide_render = True
    lo, hi = 1e9, -1e9
    for o in mine:                  # evaluate the imported curves themselves
        ad = o.animation_data
        if ad and ad.nla_tracks:
            act = ad.nla_tracks[0].strips[0].action
            for tr in list(ad.nla_tracks):
                ad.nla_tracks.remove(tr)
            ad.action = act
        if ad and ad.action:
            lo, hi = min(lo, ad.action.frame_range[0]), max(hi, ad.action.frame_range[1])
    return nodes, (lo, hi)


def goto(span, t):
    f = span[0] + (span[1] - span[0]) * t
    bpy.context.scene.frame_set(int(math.floor(f)), subframe=f - math.floor(f))
    bpy.context.view_layer.update()


def check():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    nodes, span = load(bpy.context.scene.collection)
    bad = []
    goto(span, 0)               # settle world matrices before measuring the static parts
    print(f"CLIP frames {span[0]:.1f}..{span[1]:.1f} = {(span[1] - span[0]) / X.FPS:.2f} s, meshes {len(nodes)}")
    world = lambda o: [o.matrix_world @ v.co for v in o.data.vertices]      # noqa: E731
    polys = lambda o: [tuple(p.vertices) for p in o.data.polygons]          # noqa: E731
    still = {n: BVHTree.FromPolygons(world(o), polys(o)) for n, o in (("Hull", nodes["TankShell_4x", "TankShell_4x"]),
             ("Aft", nodes["AftBulkhead", "AftBulkhead"]), ("Yoke", nodes["Leg_000", "LowerYoke"]), ("Trunnion", nodes["Leg_000", "UpperTrunnion"]))}
    joints = {frozenset(q) for q in (("PrimaryLeg", "Yoke"), ("PrimaryLeg", "Pusher_Rod"), ("PrimaryLeg", "Footpad"), ("Pusher_Outer", "Trunnion"))}
    drift, flip, prev, hits = 0.0, 0.0, {}, {}
    for i in range(201):
        t = i / 200
        goto(span, t)
        pose = K.solve_pose(1 - t)
        for leg in ("Leg_000", "Leg_090", "Leg_240"):
            az = Matrix.Rotation(math.radians(int(leg[4:])), 4, "Z")
            for n in MOVING:
                r, z, a = pose[n]
                want = az @ Matrix.Translation((r, 0, z)) @ Matrix.Rotation(math.radians(a), 4, "Y")
                got = nodes[leg, n].matrix_world
                drift = max(drift, max(((got - want) @ Vector((x, 0, s, 1))).xyz.length for x in (0, 0.5) for s in (0, 1.0)))
                q = got.to_quaternion()
                if (leg, n) in prev:
                    flip = max(flip, math.degrees(q.rotation_difference(prev[leg, n]).angle))
                prev[leg, n] = q
        if i % 5 == 0:
            trees = dict(still, **{n: BVHTree.FromPolygons(world(nodes["Leg_000", n]), polys(nodes["Leg_000", n])) for n in MOVING})
            names = list(trees)
            for j, a in enumerate(names):
                for b in names[max(j + 1, 4):]:
                    if frozenset((a, b)) not in joints and trees[a].overlap(trees[b]):
                        hits.setdefault((a, b), []).append(t)
    goto(span, 0)
    sole = min(v.z for v in world(nodes["Leg_000", "Footpad"]))
    goto(span, 1)
    st = [v for (leg, _), o in nodes.items() if leg.startswith("Leg_") for v in world(o)]
    rmax, zmin = max(v.xy.length for v in st), min(v.z for v in st)
    print(f"CLIP worst drift from kinematics.py {drift * 1000:.2f} mm, largest step {flip:.2f} deg per 0.5 %, intersections {hits or 0}")
    print(f"CLIP deployed sole z {sole:.4f} (kinematics {K.z_ground():.4f}); stowed r_max {rmax:.3f}, lowest leg hardware {zmin:+.3f}")
    if drift > 0.002 or flip > 3 or hits or abs(sole - K.z_ground()) > 0.002 or zmin < 0:
        bad.append("clip")
    mats = {m for o in nodes.values() for m in o.data.materials}
    print(f"CLIP {'FAIL' if bad else 'PASS'}; materials {len(mats)}")
    if bad:
        raise SystemExit("round-trip check failed")


VIEWS = {
    "r1": ("Re-imported .mu, clip t = 0 Deployed  |  live S3-3600, X200-32 + LT-2", 0.0, R2.PARITY[0][2], dict(s3=1, prop=1, engines=1)),
    "r2": ("Re-imported .mu, clip t = 1 Stowed  |  live S3-3600, X200-32 + LT-2", 1.0, R2.PARITY[1][2], dict(s3=1, prop=1, engines=1)),
    "r3": ("Re-imported .mu  |  Skid-Shoe & Single-Pin Ankle, Deployed", 0.0, R2.MACRO[0][2], {}),
    "r4": ("Re-imported .mu  |  Yoke, Collar, Flush Pocket & Stencil, Deployed", 0.0, R2.MACRO[2][2], dict(s3=1, engines=1)),
}


def render(keys, draft):
    w = R2.scene("Restock White", True)
    if {"r1", "r2"} & set(keys):
        R2.add_props(w)
    for c in ("Hull", "Legs"):              # drop the Blender source: only the .mu may be on screen
        for o in list(bpy.data.collections[c].objects):
            bpy.data.objects.remove(o)
    _, span = load(bpy.context.scene.collection)
    for k in keys:
        title, t, kw, on = VIEWS[k]
        goto(span, t)
        R2.show(w, **on)
        B.shoot(w["cam"], TMP / f"{k}_raw.png", res=R2.CELL, samples=12 if draft else 56, **kw)
        B.label(TMP / f"{k}_raw.png", TMP / f"{k}.png", title, k)


def sheets():
    B.sheet([TMP / f"r{i}.png" for i in range(1, 5)], 2, B.OUT / "phase3_roundtrip.png",
            f"{B.NAME} | Phase 3 | Re-imported oops-alr-375.mu + staged textures", R2.CELL)
    s = json.loads((HERE / "out" / "phase3_stats.json").read_text())
    n, S = s["nrm"], 940
    cell = lambda src, vf, dst, title: B.ff("-i", src, "-vf", f"{vf},scale={S}:{S}:flags=lanczos,format=rgb24,"      # noqa: E731
                                            + B.text(dst, title, 14, 13, 22, box="0xf4f5f6"), "-frames:v", 1, TMP / f"{dst}.png")
    white = X.STAGE / f"{X.STEMS[0]}.png"
    cell(white, "format=rgba,lutrgb=a=255", "u0", "alr37_restock_white_DIFF  |  RGB albedo")
    cell(white, "alphaextract", "u1", "alr37_restock_white_DIFF  |  A smoothness")
    cell(X.STAGE / f"{X.NRM}.png", "null", "u2", "alr37_NRM  |  OpenGL +Y tangent normal")
    lines = [(24, "Measured from the staged 2048 x 2048 PNGs", "white", 26),
             (66, f"UV coverage {s['uv_pack_pct']} %   overlap {s['overlap_texels']} px   mirrored {s['mirrored_tris']}", "0xc8ccd2", 21),
             (96, f"NRM  R {n['r'][0]}-{n['r'][1]}   G {n['g'][0]}-{n['g'][1]}   non-neutral {n['non_neutral_pct']} %", "0xc8ccd2", 21)]
    rows = (("skin", "hull"), ("beam", "beam"), ("collar", "collar"), ("barrel", "barrel"), ("foot", "shoe"), ("spine", "spine"), ("rod", "rod"), ("sole", "sole"))
    for i, fin in enumerate(P.FINISHES):
        f, y = s["finishes"][fin], 146 + i * 198
        lines.append((y, f"{fin}   all: RGB {'/'.join(map(str, f['_all']['rgb']))}  A {f['_all']['a']}  p90 {f['_all']['a_p90']}", "white", 21))
        for j, (slot, name) in enumerate(rows):
            q = f[slot]
            lines.append((y + 32 + 36 * (j % 4), f"{name}  {'/'.join(map(str, q['rgb']))}  A {q['a']} p90 {q['a_p90']}", "0xc8ccd2", 18, 226 + 356 * (j // 4)))
    args = ["-f", "lavfi", "-i", f"color=0x24282d:s={S}x{S}"]
    for stem in X.STEMS:
        args += ["-i", X.STAGE / f"{stem}.png"]
    chain = "".join(f"[{i + 1}:v]format=rgba,lutrgb=a=255,crop=820:530:0:ih-530,scale=190:142,format=rgb24[t{i}];" for i in range(4)) + "[0:v]"
    chain += "".join(f"[t{i}]overlay=20:{178 + i * 198}[b{i}];[b{i}]" for i in range(4))
    chain += ",".join(B.text(f"s{i}", q[1], q[4] if len(q) > 4 else 20, q[0], q[3], q[2]) for i, q in enumerate(lines))
    B.ff(*args, "-filter_complex", chain, "-frames:v", 1, TMP / "u3.png")
    B.sheet([TMP / f"u{i}.png" for i in range(4)], 2, B.OUT / "phase3_uv_maps.png", f"{B.NAME} | Phase 3 | Texture Atlas", (S, S))


if __name__ == "__main__":
    a = sys.argv[sys.argv.index("--") + 1:]
    if "check" in a:
        check()
    if any(k in VIEWS for k in a):
        render([k for k in a if k in VIEWS], "draft" in a)
    if "sheets" in a:
        sheets()
