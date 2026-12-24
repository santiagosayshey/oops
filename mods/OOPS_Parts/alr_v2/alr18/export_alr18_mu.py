"""ALR-18 Phase 3 pipeline: bake -> textures -> export -> gate -> round trip -> sheets.

Blender steps (blender -t 3 -b --python-exit-code 1 --python export_alr18_mu.py -- STEP [ARG]):
    bake geo | bake "<finish>" | textures | export | roundtrip [names] | sheets
Plain Python:
    .venv/bin/python export_alr18_mu.py gate
Writes only to alr18/out, /tmp and alr18_* / oops-alr-1875.* in the staged alr_v2/export tree.
"""

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[3])]
sys.dont_write_bytecode = True

import kinematics as k  # noqa: E402

RAW = Path("/tmp/alr18_phase3")
EXPORT = HERE.parent / "export" / "GameData" / "OOPS_Parts" / "Parts" / "ALR"
MU = EXPORT / "oops-alr-1875.mu"
CLIP, SECONDS, FPS = "ALR_Deploy", 4.0, 25
# clip time (0 deployed .. 1 stowed); 0.06 ends the straight pull-out of the eye, 0.40 = tucked
KEYS = (0.0, 0.03, 0.06, 0.10, 0.15, 0.20, 0.24, 0.28, 0.32, 0.36, 0.40, 0.43, 0.46, 0.52,
        0.58, 0.64, 0.70, 0.76, 0.82, 0.88, 0.94, 0.97, 1.0)
CHANNELS = {"UpperArm": "r", "LowerShank": "r", "Footpad": "r", "StrutRod": "r", "StrutHousing": "l"}
PARENT = {"UpperArm": None, "LowerShank": "UpperArm", "Footpad": "LowerShank",
          "StrutRod": "UpperArm", "StrutHousing": "StrutRod"}
MESHES = {  # exported node -> canonical parts that share its frame
    "UpperArm": ("Arm", "Pins", "Hose"), "LowerShank": ("Shank", "AnklePin"),
    "Footpad": ("Footpad", "AnkleBoot"), "StrutRod": ("Rod",),
    "StrutHousing": ("Housing", "Bellows"), "Trunnion": ("Trunnion",), "Socket": ("Socket",),
    "Bracket": ("Bracket",), "Frame": ("Frame",), "Spacer": ("Spacer",),
}


def say(msg):
    sys.stdout.write(msg + "\n")
    sys.stdout.flush()


# ------------------------------------------------------------------ export (Blender)
def leg_locals(t):
    """Parent-relative matrices of the five animated nodes at clip time t."""
    from mathutils import Matrix

    p = k.solve_leg_pose(1.0 - t)

    def frame(origin, deg):
        return Matrix.Translation(origin) @ Matrix.Rotation(math.radians(deg), 4, "Y")

    world = {
        "UpperArm": frame(p.H, p.arm_rot), "LowerShank": frame(p.K, p.shank_rot),
        "Footpad": frame(p.A, p.pad_rot), "StrutRod": frame(p.C, p.strut_rot),
        "StrutHousing": frame(p.E, p.strut_rot),
    }
    return {n: (world[PARENT[n]].inverted() @ m if PARENT[n] else m) for n, m in world.items()}


def sample_tracks():
    """{node: [{"l": (value, slope), "r": (value, slope)}]} with continuous quaternions."""
    eps = 2e-4
    tracks, last = {n: [] for n in CHANNELS}, {}
    for t in KEYS:
        a, b = max(0.0, t - eps), min(1.0, t + eps)
        now, lo, hi = leg_locals(t), leg_locals(a), leg_locals(b)
        for n in CHANNELS:
            q = now[n].to_quaternion()
            if n in last and q.dot(last[n]) < 0.0:
                q.negate()
            last[n] = q.copy()
            ends = [m[n].to_quaternion() for m in (lo, hi)]
            for e in ends:
                if e.dot(q) < 0.0:
                    e.negate()
            dt = (b - a) * SECONDS
            la, lb = lo[n].to_translation(), hi[n].to_translation()
            tracks[n].append({
                "l": (tuple(now[n].to_translation()), tuple((lb - la) / dt)),
                "r": (tuple(q), tuple((y - x) / dt for x, y in zip(*ends))),
            })
    return tracks


def _animate(ob, name, track):
    """Bezier keys whose handles carry the solver's true slopes, on the ALR_Deploy track."""
    import bpy

    data = ob.animation_data_create()
    action = bpy.data.actions.new(f"{CLIP}_{ob.name}")
    path, count = {"l": ("location", 3), "r": ("rotation_quaternion", 4)}[CHANNELS[name]]
    frames = [1 + round(t * SECONDS * FPS) for t in KEYS]
    for i in range(count):
        curve = action.fcurves.new(path, index=i)
        curve.keyframe_points.add(len(KEYS))
        for j, kp in enumerate(curve.keyframe_points):
            value, slope = (track[j][CHANNELS[name]][s][i] for s in (0, 1))
            before = (frames[j] - frames[j - 1]) / 3 if j else 1.0
            after = (frames[j + 1] - frames[j]) / 3 if j + 1 < len(KEYS) else 1.0
            kp.handle_left_type = kp.handle_right_type = "FREE"
            kp.co = (frames[j], value)
            kp.handle_left = (frames[j] - before, value - slope * before / FPS)
            kp.handle_right = (frames[j] + after, value + slope * after / FPS)
    nla = data.nla_tracks.new()
    nla.name = CLIP
    nla.strips.new(CLIP, 1, action).name = CLIP
    data.action = None


def _ksp_material():
    import bpy

    m = bpy.data.materials.new("ALR18_Mat")
    m.use_nodes = False
    mp = m.mumatprop
    mp.name, mp.shaderName = "ALR18_Mat", "KSP/Bumped Specular"
    for name, value in (("_Color", (1.0, 1.0, 1.0, 1.0)), ("_SpecColor", (0.5, 0.5, 0.5, 1.0))):
        c = mp.color.properties.add()
        c.name, c.value = name, value
    for name, value in (("_Shininess", 0.10), ("_Opacity", 1.0)):
        f = mp.float3.properties.add()
        f.name, f.value = name, value
    for name, tex, normal in (("_MainTex", "alr18_slate_gunmetal_DIFF", False),
                              ("_BumpMap", "alr18_NRM", True)):
        t_bump = mp.texture.properties.add()
        t_bump.name, t_bump.tex, t_bump.type = name, tex, normal
        t_bump.scale, t_bump.offset = (1.0, 1.0), (0.0, 0.0)
    return m


def _merge(parts, material, name):
    """Join canonical parts (already in one frame) into a single export mesh."""
    import bmesh
    import bpy

    dg = bpy.context.evaluated_depsgraph_get()
    bm = bmesh.new()
    for o in parts:
        bm.from_mesh(bpy.data.meshes.new_from_object(o.evaluated_get(dg)))
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.uv_layers.remove(mesh.uv_layers["Detail"])
    mesh.materials.append(material)
    mesh.polygons.foreach_set("material_index", [0] * len(mesh.polygons))
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()
    return mesh


def export():
    import addon_utils
    import bpy
    from mathutils import Matrix, Quaternion

    import part_cfg
    import uv_bake

    leg, objs, coverage = uv_bake.canonical_scene()
    for o in objs.values():  # evaluate in local space, visible, edge split applied
        o.hide_viewport = False
    bpy.context.view_layer.update()
    addon_utils.enable("io_object_mu")
    from io_object_mu.export_mu import export_object

    sc = bpy.context.scene
    sc.render.fps, sc.frame_start, sc.frame_end = FPS, 1, 1 + round(SECONDS * FPS)
    sc.frame_set(1)
    mat = _ksp_material()
    mesh = {n: _merge([objs[p] for p in parts], mat, n) for n, parts in MESHES.items()}
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)

    def node(name, parent=None, data=None, matrix=None):
        ob = bpy.data.objects.new(name, data)
        sc.collection.objects.link(ob)
        ob.parent, ob.rotation_mode = parent, "QUATERNION"
        if matrix is not None:
            ob.location, ob.rotation_quaternion = matrix.to_translation(), matrix.to_quaternion()
        return ob

    def collider(name, parent, kind, at, quat=None):
        m = Matrix.Translation(at) @ (quat or Quaternion()).to_matrix().to_4x4()
        c = node(name, parent, matrix=m)
        mu = c.muproperties
        mu.collider, mu.isTrigger, mu.separate = kind, False, True
        return mu

    def box(name, parent, size, at, quat=None):
        mu = collider(name, parent, "MU_COL_BOX", at, quat)
        mu.size, mu.center = size, (0.0, 0.0, 0.0)

    def capsule(name, parent, radius, z0, z1, x=0.0):
        mu = collider(name, parent, "MU_COL_CAPSULE", (x, 0.0, (z0 + z1) / 2))
        mu.radius, mu.height, mu.direction = radius, z1 - z0, "MU_Z"

    root = node("ALR18_Root")
    root.muproperties.modelType = sc.musceneprops.modelType = "PART"
    model = node("ALR18_Model", root)
    node("Frame_SlimFlange", model, mesh["Frame"])
    node("CompactRimless_Spacer", model, mesh["Spacer"])
    r0, r1 = k.COLLAR_R_IN, k.COLLAR_RIB_R
    chord = 2 * r1 * math.tan(math.pi / 8) * 0.97
    for i in range(8):  # inner faces sit on the bore radius, so the engine bay stays open
        a, rm = 2 * math.pi * (i + 0.5) / 8, (r0 + r1) / 2
        box(f"COL_Ring_{i}", model, (r1 - r0, chord, k.COLLAR_Z[1] - k.COLLAR_Z[0]),
            (rm * math.cos(a), rm * math.sin(a), sum(k.COLLAR_Z) / 2), Quaternion((0, 0, 1), a))
    tracks, rest = sample_tracks(), leg_locals(0.0)
    for az in k.LEG_AZIMUTHS:
        spin = Matrix.Rotation(math.radians(az), 4, "Z")
        holder = node(f"Leg_{az:03d}", model, matrix=spin)
        node(f"Trunnion_{az:03d}", holder, mesh["Trunnion"])
        node(f"Socket_{az:03d}", holder, mesh["Socket"])
        node(f"CompactRimless_Bracket_{az:03d}", holder, mesh["Bracket"])
        made = {}
        for name in CHANNELS:
            made[name] = node(name, made.get(PARENT[name], holder), mesh[name], rest[name])
            _animate(made[name], name, tracks[name])
        capsule("COL_Arm", made["UpperArm"], 0.095, -0.02, k.L_UPPER + 0.02, 0.01)
        capsule("COL_Shank", made["LowerShank"], 0.070, -0.02, k.L_SHANK)
        thick = k.PLATE_H[2]
        box("COL_Sole", made["Footpad"], (0.40, 0.40, thick), (0.0, 0.0, thick / 2 - k.H_ANKLE))
    bpy.context.view_layer.update()
    bpy.context.view_layer.objects.active = root
    mu = export_object(root, str(MU))
    notes = [m for _, m in getattr(mu, "messages", ()) if "suggest buffer empty" not in m]
    mu.write(str(MU))
    (EXPORT / "oops-alr-1875.cfg").write_text(part_cfg.render(), encoding="utf-8")
    say(f"exported {MU.name}: {MU.stat().st_size / 1e6:.2f} MB, UV coverage "
        f"{100 * coverage:.2f} %, exporter messages {notes}")


# ------------------------------------------------------------------ binary gate (plain Python)
def _raw_mu():
    """The add-on's own reader: materials and colliders, which mu_parser skips."""
    import importlib.util

    src = Path.home() / ".config/blender/4.2/scripts/addons/io_object_mu/mu.py"
    spec = importlib.util.spec_from_file_location("raw_mu", src)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["raw_mu"] = mod
    spec.loader.exec_module(mod)
    return mod.Mu().read(str(MU))


def gate():
    from tools.mu_parser import _eval_curve, mat4_from_trs, mat4_mul, parse_mu_file

    model, fails = parse_mu_file(MU), []
    rep = {"mu_mb": round(MU.stat().st_size / 1e6, 3)}

    def need(ok, what):
        if not ok:
            fails.append(what)

    nodes = []

    def walk(nd, path):
        nodes.append((path, nd))
        for ch in nd.children:
            walk(ch, f"{path}/{ch.name}")

    walk(model.root, model.root.name)
    base = "ALR18_Root/ALR18_Model"
    shown = [(p, n) for p, n in nodes if n.mesh is not None and n.has_renderer]
    tris = {p: sum(len(s) for s in n.mesh.submeshes) // 3 for p, n in shown}
    legs = sorted(n.name for p, n in nodes if p.count("/") == 2 and n.name.startswith("Leg_"))
    need(legs == [f"Leg_{a:03d}" for a in k.LEG_AZIMUTHS], f"leg roots {legs}")

    def active(count, compact):
        keep = {f"Leg_{a:03d}" for a in k.LEG_SETS[count]}
        total = 0
        for p, t in tris.items():
            parts = p.split("/")
            in_leg = parts[2].startswith("Leg_")
            if in_leg and parts[2] not in keep:
                continue
            style = "CompactRimless" in p if ("CompactRimless" in p or "Frame_" in p) else compact
            total += t if style == compact else 0
        return total

    rep["tris"] = {"serialized": sum(tris.values()), "4leg_slim": active(4, False),
                   "4leg_compact": active(4, True), "3leg_slim": active(3, False),
                   "6leg_slim": active(6, False)}
    rep["verts_serialized"] = sum(len(n.mesh.verts) // 3 for _, n in shown)
    need(max(rep["tris"]["4leg_slim"], rep["tris"]["4leg_compact"]) <= 16000, "active tris")
    need(rep["mu_mb"] <= 4.5, "file size")

    raw = _raw_mu()
    mat = raw.materials[0]
    tex = {n: raw.textures[t.index] for n, t in mat.textureProperties.items()}
    shin = mat.floatProperties3["_Shininess"]
    rep["material"] = {"count": len(raw.materials), "shader": mat.shaderName,
                       "_Color": mat.colorProperties["_Color"],
                       "_SpecColor": mat.colorProperties["_SpecColor"],
                       "_Shininess": round(shin, 4), **{n: (t.name, t.type) for n, t in tex.items()}}
    need(len(raw.materials) == 1 and mat.shaderName == "KSP/Bumped Specular", "material / shader")
    need(tuple(mat.colorProperties["_SpecColor"]) == (0.5, 0.5, 0.5, 1.0), "_SpecColor")
    need(tuple(mat.colorProperties["_Color"]) == (1.0, 1.0, 1.0, 1.0), "_Color")
    need(0.08 <= shin <= 0.12, "_Shininess")
    need(tex["_MainTex"].type == 0 and tex["_BumpMap"].type == 1, "texture types (bump = 1)")
    stems = {t.name.rsplit(".", 1)[0] for t in raw.textures}
    need(stems == {"alr18_slate_gunmetal_DIFF", "alr18_NRM"}, f"texture stems {stems}")

    kinds = {}

    def colliders(o):
        c = getattr(o, "collider", None)
        if c is not None:
            kind = type(c).__name__.removeprefix("MuCollider")
            kinds[kind] = kinds.get(kind, 0) + 1
            if kind == "Capsule":
                need(c.direction == 1, "capsule axis is Unity Y")
            if o.transform.name == "COL_Sole":
                under = o.transform.localPosition[2] - c.size[2] / 2
                need(abs(under + k.H_ANKLE) < 1e-5, "sole collider flush with the tread")
        for ch in o.children:
            colliders(ch)

    colliders(raw.obj)
    rep["colliders"] = kinds
    need(kinds == {"Box": 16, "Capsule": 16}, f"primitive colliders only {kinds}")

    clips = [(p, c) for p, n in nodes for a in n.animations for c in a.clips]
    need(len(clips) == 1 and clips[0][0] == base and clips[0][1].name == CLIP, "clip host / name")
    clip = clips[0][1]
    curves = {(c.path, c.prop): c for c in clip.curves}
    rep["animation"] = {"curves": len(clip.curves), "keys": sum(len(c.keys) for c in clip.curves),
                        "keys_per_curve": len(KEYS), "seconds": clip.curves[0].keys[-1].time}
    need(len(clip.curves) == 8 * (4 * 4 + 3), "19 curves per leg")
    times = [round(t * SECONDS, 4) for t in KEYS]
    need(all([round(x.time, 4) for x in c.keys] == times for c in clip.curves), "key times")
    worst = 1.0
    for path in {c.path for c in clip.curves}:
        q = [curves.get((path, f"m_LocalRotation.{a}")) for a in "xyzw"]
        if q[0]:
            for i in range(1, len(KEYS)):
                worst = min(worst, sum(c.keys[i].value * c.keys[i - 1].value for c in q))
    rep["min_quat_dot"] = round(worst, 4)
    need(worst > 0.9, "quaternion continuity")

    # Drive the binary clip itself, at and between keys, against the solver (Unity x, z, y).
    tree = {p[len(base) + 1:]: n for p, n in nodes if p.startswith(base + "/")}
    chain = {"UpperArm": "UpperArm", "LowerShank": "UpperArm/LowerShank",
             "Footpad": "UpperArm/LowerShank/Footpad", "StrutRod": "UpperArm/StrutRod",
             "StrutHousing": "UpperArm/StrutRod/StrutHousing"}

    def world(path, t):
        n = tree[path]
        pos, rot = list(n.local_pos), list(n.local_rot)
        for vec, prop, axes in ((pos, "m_LocalPosition", "xyz"), (rot, "m_LocalRotation", "xyzw")):
            for i, a in enumerate(axes):
                c = curves.get((path, f"{prop}.{a}"))
                if c:
                    vec[i] = _eval_curve(c, t)
        size = math.sqrt(sum(v * v for v in rot))
        m = mat4_from_trs(tuple(pos), tuple(v / size for v in rot), tuple(n.local_scale))
        up = path.rpartition("/")[0]
        return mat4_mul(world(up, t), m) if up else m

    slip = {"position_mm": 0.0, "sole_tilt_deg_phase1": 0.0, "eye_off_axis_mm": 0.0}
    start = k.solve_leg_pose(1.0)
    for az in (0, 240):
        for i in range(201):
            t = i / 200
            p = k.solve_leg_pose(1.0 - t)
            for name, want in (("LowerShank", p.K), ("Footpad", p.A), ("StrutRod", p.C),
                               ("StrutHousing", p.E)):
                m = world(f"Leg_{az:03d}/{chain[name]}", t * SECONDS)
                got = (m[0][3], m[1][3], m[2][3])
                gap = math.dist(got, k.blender_to_unity(k.leg_to_world(want, az)))
                slip["position_mm"] = max(slip["position_mm"], 1000 * gap)
            foot = world(f"Leg_{az:03d}/{chain['Footpad']}", t * SECONDS)
            if t <= 0.4:
                tilt = math.degrees(math.acos(min(1.0, foot[1][1])))
                slip["sole_tilt_deg_phase1"] = max(slip["sole_tilt_deg_phase1"], tilt)
            if az == 0 and t <= 0.06:
                m = world(f"Leg_000/{chain['StrutHousing']}", t * SECONDS)
                dr, dz = m[0][3] - start.E[0], m[1][3] - start.E[2]
                off = abs(dr * start.eye_dir[2] - dz * start.eye_dir[0])
                slip["eye_off_axis_mm"] = max(slip["eye_off_axis_mm"], 1000 * off)
    rep["clip_vs_solver"] = {n: round(v, 4) for n, v in slip.items()}
    need(slip["position_mm"] < 1.0, "clip follows the solver within 1 mm between keys")
    need(slip["sole_tilt_deg_phase1"] < 0.05 and slip["eye_off_axis_mm"] < 0.2, "phase 1 motion")
    end = world(f"Leg_000/{chain['Footpad']}", SECONDS)
    rep["stowed_deck_normal_unity"] = [round(end[r][1], 4) for r in range(3)]
    need(end[0][1] > 0.9999, "stowed deck faces outward")

    def low(t):
        y = 9.0
        for p, n in tree.items():
            if n.mesh is not None and n.has_renderer:
                w, v = world(p, t), n.mesh.verts
                y = min(y, min(w[1][0] * v[i] + w[1][1] * v[i + 1] + w[1][2] * v[i + 2] + w[1][3]
                               for i in range(0, len(v), 3)))
        return y

    rep["lowest_y"] = {f"{t:.2f}": round(low(t * SECONDS), 4) for t in (0.0, 0.4, 1.0)}
    sole = k.summary()["z_sole"]
    need(abs(rep["lowest_y"]["0.00"] - sole) < 5e-4, "deployed sole height")
    need(abs(rep["lowest_y"]["0.40"] - sole) < 5e-4, "sole stays put through phase 1")
    need(rep["lowest_y"]["1.00"] >= k.Z_FLOOR_STOW - 1e-5, "stowed floor")

    # every winding must agree with its stored normals, or Unity culls the face
    flipped = 0
    for _, n in shown:
        v, nm = n.mesh.verts, getattr(n.mesh, "normals", None)
        if not nm:
            continue
        for sub in n.mesh.submeshes:
            for i in range(0, len(sub), 3):
                a, b, c = (v[3 * j:3 * j + 3] for j in sub[i:i + 3])
                e, f = [b[x] - a[x] for x in range(3)], [c[x] - a[x] for x in range(3)]
                g = (e[1] * f[2] - e[2] * f[1], e[2] * f[0] - e[0] * f[2], e[0] * f[1] - e[1] * f[0])
                mean = [sum(nm[3 * j + x] for j in sub[i:i + 3]) for x in range(3)]
                flipped += sum(p * q for p, q in zip(g, mean)) < -1e-9
    rep["faces_against_normals"] = flipped

    cfg = (EXPORT / "oops-alr-1875.cfg").read_text()
    names = {n.name for _, n in nodes}
    lines = [ln.strip() for ln in cfg.splitlines()]
    wanted = {ln.split("=")[1].strip() for ln in lines if ln.startswith("transform =")}
    need(wanted <= names and len(wanted) == 8 + 1 + 1 + 8, f"cfg transforms {wanted - names}")
    need(cfg.count("{") == cfg.count("}"), "cfg braces")
    need("node_stack_top = 0.0, 0.018" in cfg and "bulkheadProfiles = size1p5" in cfg, "cfg nodes")
    sizes = {}
    for png in sorted(EXPORT.glob("alr18_*.png")):
        head = png.read_bytes()[:26]
        sizes[png.stem] = [int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big"),
                           {2: "RGB", 6: "RGBA"}.get(head[25], head[25]),
                           f"{png.stat().st_size / 1e6:.2f} MB"]
    rep["png"] = sizes
    need(len(sizes) == 5 and all(
        v[:2] == [2048, 2048] and v[2] == ("RGB" if n.endswith("NRM") else "RGBA")
        for n, v in sizes.items()), "texture set")
    used = {ln.split("/")[-1] for ln in lines if ln.startswith("texture =")}
    need(used == {n for n in sizes if n.endswith("DIFF")}, "cfg textures")
    rep["fails"] = fails
    RAW.mkdir(exist_ok=True)
    (RAW / "gate.json").write_text(json.dumps(rep, indent=1, default=str))
    say(json.dumps(rep, indent=1, default=str))
    return 1 if fails else 0


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    step, arg = args[0], (args[1] if len(args) > 1 else "")
    if step == "gate":
        return gate()
    if step == "export":
        export()
    elif step == "bake":
        import uv_bake

        uv_bake.bake(arg)
    elif step == "textures":
        import uv_bake

        stats = uv_bake.textures()
        (RAW / "stats.json").write_text(json.dumps(stats, indent=1))
        say(json.dumps(stats))
    elif step == "roundtrip":
        import roundtrip

        roundtrip.render(set(filter(None, arg.split(","))))
    elif step == "sheets":
        import roundtrip

        roundtrip.sheets()
    return 0


if __name__ == "__main__":
    code = main()
    if code:
        raise SystemExit(code)
