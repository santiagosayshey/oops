"""ALR-12 Phase 3 pipeline: pack -> bake -> textures -> export -> gate -> round-trip renders.

Blender steps:  blender -t 3 --background --python-exit-code 1 --python export_alr12_mu.py -- STEP [ARG]
  STEP = pack | bake <geo|finish> | textures | export | roundtrip [names]
Plain Python:   .venv/bin/python export_alr12_mu.py gate
Writes only to alr12/out and the staged alr_v2/export tree.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[3]))

import kinematics as K  # noqa: E402

OUT = HERE / "out"
EXPORT = HERE.parent / "export" / "GameData" / "OOPS_Parts" / "Parts" / "ALR"
MU = EXPORT / "oops-alr-125.mu"
CLIP, FPS, STEP, KEYS = "ALR_Deploy", 20, 3, 21           # 60 frame intervals at 20 fps = 3.0 s
KNOTS = ((0.0, 0.75), (0.35, 0.50), (0.65, 0.25), (1.0, 0.0))


def say(s: str) -> None:
    sys.stdout.write(s + "\n")
    sys.stdout.flush()


def clip_to_kin(u: float) -> float:
    """Clip time -> solver time: monotone C1 cubic through the four contract knots."""
    xs, ys = zip(*KNOTS)
    d = [(b - a) / (q - p) for a, b, p, q in zip(ys, ys[1:], xs, xs[1:])]
    m = [d[0], *(2 * a * b / (a + b) for a, b in zip(d, d[1:])), d[-1]]
    u = min(1.0, max(0.0, u))
    i = max(k for k in range(3) if u >= xs[k])
    h = xs[i + 1] - xs[i]
    s = (u - xs[i]) / h
    return (ys[i] * (1 + 2 * s) * (1 - s) ** 2 + h * m[i] * s * (1 - s) ** 2 + ys[i + 1] * s * s * (3 - 2 * s) + h * m[i + 1] * s * s * (s - 1))


# ============================================================================================
# Export (inside Blender)
# ============================================================================================
def leg_locals(u: float) -> dict:
    """Local (location, quaternion, scale) of every animated node of one leg at clip time u."""
    from mathutils import Matrix, Vector
    p = K.solve_pose(clip_to_kin(u))
    barrel, inv = Matrix(p.barrel.matrix()), Matrix(p.barrel.matrix()).inverted()
    one = Vector((1.0, 1.0, 1.0))

    def rigid(m: Matrix) -> tuple:
        return m.to_translation(), m.to_quaternion(), one

    ident = Matrix.Identity(4)
    out = {
        "UpperTube": rigid(barrel),
        "InnerPiston": rigid(Matrix.Translation((0, 0, p.leg_len))),
        "DustBoot": (Vector((0, 0, K.BOOT_W0)), ident.to_quaternion(), Vector((1.0, 1.0, p.boot_len))),
        "BootCuff": rigid(Matrix.Translation((0, 0, K.BOOT_W0 + p.boot_len))),
        "AnkleGimbal": rigid(inv @ Matrix(p.foot.matrix())),
    }
    for i, tag in enumerate("LR"):
        out[f"Wishbone{tag}_Sleeve"] = rigid(inv @ Matrix(p.sleeves[i].matrix()))
        out[f"Wishbone{tag}_Rod"] = rigid(Matrix(p.rods[i].matrix()))
    for i, f in enumerate(p.hose_frames):
        out[f"HoseSeg_{i}"] = rigid(Matrix(f.matrix()))
    return out


# channel sets that actually move; everything else stays at the rest pose with no curve
CHANNELS = {"UpperTube": "r", "InnerPiston": "l", "DustBoot": "s", "BootCuff": "l", "AnkleGimbal": "lr",
            "WishboneL_Sleeve": "r", "WishboneR_Sleeve": "r", "WishboneL_Rod": "r", "WishboneR_Rod": "r",
            "HoseSeg_0": "r", **{f"HoseSeg_{i}": "lr" for i in range(1, K.HOSE_LINKS)}}
UNDER_TUBE = ("InnerPiston", "DustBoot", "BootCuff", "AnkleGimbal", "WishboneL_Sleeve", "WishboneR_Sleeve")


def sample_tracks() -> dict:
    """Key values and exact time derivatives (per second) for each node, with hemisphere-continuous quaternions."""
    us = [k / (KEYS - 1) for k in range(KEYS)]
    eps, secs = 5e-4, (KEYS - 1) * STEP / FPS
    tracks: dict = {n: [] for n in CHANNELS}
    last: dict = {}
    for u in us:
        a, b = max(0.0, u - eps), min(1.0, u + eps)
        at, lo, hi = leg_locals(u), leg_locals(a), leg_locals(b)
        for n in CHANNELS:
            q = at[n][1]
            if n in last and q.dot(last[n]) < 0.0:
                q = -q
            last[n] = q
            q0, q1 = (x if x.dot(q) >= 0.0 else -x for x in (lo[n][1], hi[n][1]))
            dt = (b - a) * secs
            tracks[n].append({"l": (tuple(at[n][0]), tuple((hi[n][0] - lo[n][0]) / dt)),
                              "r": (tuple(q), tuple((y - x) / dt for x, y in zip(q0, q1))),
                              "s": (tuple(at[n][2]), tuple((hi[n][2] - lo[n][2]) / dt))})
    return tracks


def _animate(ob, name: str, track: list[dict]) -> None:
    """One action per object, bezier handles carrying the solver's true slopes, pushed to the ALR_Deploy track."""
    import bpy
    ad = ob.animation_data_create()
    act = bpy.data.actions.new(f"{CLIP}_{ob.name}")
    paths = {"l": ("location", 3), "r": ("rotation_quaternion", 4), "s": ("scale", 3)}
    for ch in CHANNELS[name]:
        path, n = paths[ch]
        for i in range(n):
            fc = act.fcurves.new(path, index=i)
            fc.keyframe_points.add(KEYS)
            for k, kp in enumerate(fc.keyframe_points):
                v, d = track[k][ch][0][i], track[k][ch][1][i]
                x, h = 1 + k * STEP, STEP / 3.0
                kp.handle_left_type = kp.handle_right_type = "FREE"
                kp.co = (x, v)
                kp.handle_left, kp.handle_right = (x - h, v - d * h / FPS), (x + h, v + d * h / FPS)
    tr = ad.nla_tracks.new()
    tr.name = CLIP
    st = tr.strips.new(CLIP, 1, act)
    st.name = CLIP
    ad.action = None


def ksp_material():
    """KSP/Bumped Specular, satin gunmetal response of the live LT-1 / LT-2."""
    import bpy
    m = bpy.data.materials.new("ALR12_Mat")
    m.use_nodes = False
    mp = m.mumatprop
    mp.name, mp.shaderName = "ALR12_Mat", "KSP/Bumped Specular"
    for n, v in (("_Color", (1.0, 1.0, 1.0, 1.0)), ("_SpecColor", (0.5, 0.5, 0.5, 1.0))):
        c = mp.color.properties.add()
        c.name, c.value = n, v
    for n, v in (("_Shininess", 0.10), ("_Opacity", 1.0)):
        f = mp.float3.properties.add()
        f.name, f.value = n, v
    for n, tex, is_normal in (("_MainTex", "alr12_slate_gunmetal_DIFF", False), ("_BumpMap", "alr12_NRM", True)):
        t = mp.texture.properties.add()
        t.name, t.tex, t.type, t.scale, t.offset = n, tex, is_normal, (1.0, 1.0), (0.0, 0.0)
    return m


def export() -> None:
    import addon_utils
    import bpy
    from mathutils import Matrix, Quaternion
    import builder
    import part_cfg
    import uv_bake
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("io_object_mu")
    from io_object_mu.export_mu import export_object
    sc = bpy.context.scene
    sc.render.fps, sc.frame_start, sc.frame_end = FPS, 1, 1 + (KEYS - 1) * STEP
    sc.frame_set(1)
    asm = builder.Assembly()
    say(f"UV area coverage {100 * uv_bake.pack(asm):.2f} %")
    src = {k: o.data for k, o in asm.legs[0].items() if o.type == "MESH"}
    src["Frame_SlimFlange"] = asm.slim.data
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    mat = ksp_material()
    for me in set(src.values()):
        me.uv_layers.remove(me.uv_layers["Detail"])
        me.materials.clear()
        me.materials.append(mat)
        me.polygons.foreach_set("material_index", [0] * len(me.polygons))
        me.update()

    def node(name: str, parent=None, me=None, loc=(0.0, 0.0, 0.0), quat=(1.0, 0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0)):
        ob = bpy.data.objects.new(name, me)
        sc.collection.objects.link(ob)
        ob.parent, ob.rotation_mode = parent, "QUATERNION"
        ob.location, ob.rotation_quaternion, ob.scale = loc, quat, scale
        return ob

    def box(name: str, parent, size, loc, quat=(1.0, 0.0, 0.0, 0.0)) -> None:
        c = node(name, parent, loc=loc, quat=quat)
        c.muproperties.collider, c.muproperties.isTrigger, c.muproperties.separate = "MU_COL_BOX", False, True
        c.muproperties.size, c.muproperties.center = size, (0.0, 0.0, 0.0)

    root = node("ALR12_Root")
    root.muproperties.modelType = sc.musceneprops.modelType = "PART"
    model = node("ALR12_Model", root)
    ring = node("Frame_SlimFlange", model, src["Frame_SlimFlange"])
    r_in, r_out, n = K.COLLAR_BORE_R, K.COLLAR_FLANGE_R, 8
    chord = 2 * r_out * math.tan(math.pi / n) * 0.97
    for k in range(n):                       # inner faces sit on the bore radius, so the engine bay stays open
        a = 2 * math.pi * (k + 0.5) / n
        rm = (r_in + r_out) / 2
        box(f"COL_Ring_{k}", ring, (r_out - r_in, chord, K.COLLAR_Z1 - K.COLLAR_Z0), (rm * math.cos(a), rm * math.sin(a), (K.COLLAR_Z0 + K.COLLAR_Z1) / 2),
            Quaternion((0, 0, 1), a))
    tracks, rest = sample_tracks(), leg_locals(0.0)
    for az in K.AZIMUTHS:
        leg = node(f"Leg_{az:03d}", model, quat=Quaternion((0, 0, 1), math.radians(az)))
        clevis = node(f"UpperClevis_{az:03d}", leg, src["UpperClevis"])
        box("COL_Clevis", clevis, (0.12, 2 * K.PLATE_HALF_W, 2 * K.PLATE_HALF_H), (K.PLATE_R0 + 0.063, 0.0, K.HINGE_Z))
        node(f"CollarLugs_{az:03d}", leg, src["CollarLugs"])
        pad = node(f"CompactRimless_Pad_{az:03d}", leg, src["CompactRimless_Pad"])
        box("COL_Pad", pad, (0.028, 0.44, K.COLLAR_Z1 - K.COLLAR_Z0 - 0.006), (0.643, 0.0, (K.COLLAR_Z0 + 0.006 + K.COLLAR_Z1) / 2))
        made = {}
        for name in CHANNELS:
            loc, quat, scl = tracks[name][0]["l"][0], tracks[name][0]["r"][0], rest[name][2]
            key = {"WishboneL_Sleeve": "WishboneSleeve0", "WishboneR_Sleeve": "WishboneSleeve0", "WishboneL_Rod": "WishboneRod0",
                   "WishboneR_Rod": "WishboneRod0"}.get(name, name)
            made[name] = node(name, made["UpperTube"] if name in UNDER_TUBE else leg, src.get(key), loc, quat, scl)
            _animate(made[name], name, tracks[name])
        cap = node("COL_Barrel", made["UpperTube"], loc=(0.0, 0.0, (K.BARREL_W0 + K.BARREL_W1) / 2))
        cap.muproperties.collider, cap.muproperties.isTrigger, cap.muproperties.separate = "MU_COL_CAPSULE", False, True
        cap.muproperties.radius, cap.muproperties.height, cap.muproperties.direction = K.BARREL_R, K.BARREL_W1 - K.BARREL_W0, "MU_Z"
        foot = node("Footpad", made["AnkleGimbal"], src["Footpad"])
        side, thick = 2 * K.PAD_R * 0.80, K.PAD_RIM_Z - K.PAD_SOLE_Z
        box("COL_Sole", foot, (side, side, thick), (0.0, 0.0, K.PAD_SOLE_Z + thick / 2))
    bpy.context.view_layer.update()
    bpy.context.view_layer.objects.active = root
    EXPORT.mkdir(parents=True, exist_ok=True)
    mu = export_object(root, str(MU))
    msgs = [m for _, m in getattr(mu, "messages", ()) if "suggest buffer empty" not in m]
    mu.write(str(MU))
    (EXPORT / "oops-alr-125.cfg").write_text(part_cfg.render(), encoding="utf-8")
    say(f"exported {MU.name}: {MU.stat().st_size / 1e6:.2f} MB, exporter messages {msgs}")
    assert Matrix.Identity(4) == root.matrix_world


# ============================================================================================
# Binary gate (plain Python, tools/mu_parser.py)
# ============================================================================================
def _raw_mu():
    """Second opinion from the add-on's own byte reader (materials and colliders, which mu_parser skips)."""
    import importlib.util
    src = Path.home() / ".config/blender/4.2/scripts/addons/io_object_mu/mu.py"
    spec = importlib.util.spec_from_file_location("raw_mu", src)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["raw_mu"] = mod
    spec.loader.exec_module(mod)
    return mod.Mu().read(str(MU))


def gate() -> int:
    from tools.mu_parser import _eval_curve, mat4_from_trs, mat4_mul, parse_mu_file
    model = parse_mu_file(MU)
    rep: dict = {"mu_mb": round(MU.stat().st_size / 1e6, 2)}
    fails: list[str] = []

    def need(ok: bool, what: str) -> None:
        if not ok:
            fails.append(what)

    nodes: list = []

    def walk(nd, path: str) -> None:
        nodes.append((path, nd))
        for ch in nd.children:
            walk(ch, f"{path}/{ch.name}")

    walk(model.root, model.root.name)
    tris = {p: sum(len(s) for s in n.mesh.submeshes) // 3 for p, n in nodes if n.mesh is not None and n.has_renderer}
    base = "ALR12_Root/ALR12_Model"
    legs = [n.name for p, n in nodes if p.count("/") == 2 and n.name.startswith("Leg_")]
    need(sorted(legs) == [f"Leg_{a:03d}" for a in K.AZIMUTHS], f"leg roots {legs}")
    active = [f"/Leg_{a:03d}/" for a in K.LAYOUTS[4]]
    rep["tris_total"] = sum(tris.values())
    rep["tris_active_4leg"] = sum(t for p, t in tris.items() if "CompactRimless" not in p and (p.endswith("Frame_SlimFlange") or any(a in p for a in active)))
    rep["verts_total"] = sum(len(n.mesh.verts) // 3 for _, n in nodes if n.mesh is not None and n.has_renderer)
    need(rep["tris_active_4leg"] <= 16000, "active tris")
    need(rep["tris_total"] <= 36000, "total tris")
    need(rep["mu_mb"] <= 4.5, "file size")
    raw = _raw_mu()
    mat = raw.materials[0]
    tex = {k: raw.textures[t.index] for k, t in mat.textureProperties.items()}
    rep["material"] = {"name": mat.name, "shader": mat.shaderName, "_Color": mat.colorProperties["_Color"], "_SpecColor": mat.colorProperties["_SpecColor"],
                       "_Shininess": round(mat.floatProperties3["_Shininess"], 4), **{k: (t.name, t.type) for k, t in tex.items()}}
    need(len(raw.materials) == 1 and mat.name == "ALR12_Mat" and mat.shaderName == "KSP/Bumped Specular", "material / shader")
    need(all(abs(a - b) < 1e-6 for a, b in zip(mat.colorProperties["_SpecColor"], (0.5, 0.5, 0.5, 1.0))), "_SpecColor")
    need(0.08 <= mat.floatProperties3["_Shininess"] <= 0.12, "_Shininess")
    need(tex["_MainTex"].type == 0 and tex["_BumpMap"].type == 1, "texture types")
    need({t.name.rsplit(".", 1)[0] for t in raw.textures} == {"alr12_slate_gunmetal_DIFF", "alr12_NRM"}, "texture stems")
    kinds: dict[str, int] = {}

    def colliders(o) -> None:
        c = getattr(o, "collider", None)
        if c is not None:
            kind = type(c).__name__.removeprefix("MuCollider")
            kinds[kind] = kinds.get(kind, 0) + 1
            if kind == "Capsule":
                need(c.direction == 1, "capsule axis is Unity Y")
            if o.transform.name == "COL_Sole":           # reader returns Blender (x, y, z); sole face flush with the tread
                need(abs(o.transform.localPosition[2] - c.size[2] / 2 - K.PAD_SOLE_Z) < 1e-5 and c.size[0] == c.size[1], "sole collider flush")
        for ch in o.children:
            colliders(ch)

    colliders(raw.obj)
    rep["colliders"] = kinds
    need(kinds == {"Box": 8 + 8 * 3, "Capsule": 8}, f"primitive colliders only {kinds}")
    clips = [(p, c) for p, n in nodes for a in n.animations for c in a.clips]
    need(len(clips) == 1 and clips[0][1].name == CLIP and clips[0][0] == base, f"clip host {[(p, c.name) for p, c in clips]}")
    clip = clips[0][1]
    curves = {(c.path, c.prop): c for c in clip.curves}
    rep["curves"], rep["keyframes"] = len(clip.curves), sum(len(c.keys) for c in clip.curves)
    need(all(len(c.keys) == KEYS and abs(c.keys[0].time) < 1e-5 and abs(c.keys[-1].time - 3.0) < 1e-4 for c in clip.curves), "21 keys over 3.0 s")
    worst = 1.0
    for path in {c.path for c in clip.curves}:
        q = [curves.get((path, f"m_LocalRotation.{a}")) for a in "xyzw"]
        if q[0]:
            for i in range(1, KEYS):
                worst = min(worst, sum(c.keys[i].value * c.keys[i - 1].value for c in q))
    rep["min_quat_dot"] = round(worst, 4)
    need(worst > 0.0, "quaternion hemisphere")
    need(sum(p.endswith("DustBoot") and pr == "m_LocalScale.y" for p, pr in curves) == 8, "DustBoot scale curves")

    # Drive the binary clip itself: every mesh vertex, Unity axes, at and between keys.
    tree = {p[len(base) + 1:]: n for p, n in nodes if p.startswith(base + "/")}

    def world(path: str, t: float):
        n = tree[path]
        pos, rot, scl = list(n.local_pos), list(n.local_rot), list(n.local_scale)
        for vec, prop, ax in ((pos, "m_LocalPosition", "xyz"), (rot, "m_LocalRotation", "xyzw"), (scl, "m_LocalScale", "xyz")):
            for i, a in enumerate(ax):
                c = curves.get((path, f"{prop}.{a}"))
                if c:
                    vec[i] = _eval_curve(c, t)
        ln = math.sqrt(sum(v * v for v in rot))
        mat = mat4_from_trs(tuple(pos), tuple(v / ln for v in rot), tuple(scl))
        up = path.rpartition("/")[0]
        return mat4_mul(world(up, t), mat) if up else mat

    def low(t: float) -> float:
        y = 9.0
        for p, n in tree.items():
            if n.mesh is None or not n.has_renderer:
                continue
            w, v = world(p, t), n.mesh.verts
            y = min(y, min(w[1][0] * v[i] + w[1][1] * v[i + 1] + w[1][2] * v[i + 2] + w[1][3] for i in range(0, len(v), 3)))
        return y

    rep["lowest_y"] = {f"{u:.2f}": round(low(3.0 * u), 4) for u in (0.0, 0.35, 0.65, 1.0)}
    need(abs(rep["lowest_y"]["0.00"] + K.solve_pose(0.75).reach) < 5e-4, "deployed reach")
    need(abs(rep["lowest_y"]["0.35"] + K.solve_pose(0.50).reach) < 5e-4, "steep reach")
    need(rep["lowest_y"]["1.00"] >= K.STOW_FLOOR_Z, "stowed floor")
    tilt = shaft = hose = 0.0
    n_mid = 241
    for i in range(n_mid):
        t = 3.0 * i / (n_mid - 1)
        w = world("Leg_000/UpperTube/AnkleGimbal/Footpad", t)
        if t <= 3.0 * 0.35 + 1e-9:
            tilt = max(tilt, math.degrees(math.acos(min(1.0, w[1][1]))))
        lug, eye = world("Leg_000/WishboneL_Rod", t), world("Leg_000/UpperTube/WishboneL_Sleeve", t)
        d = [eye[r][3] - lug[r][3] for r in range(3)]
        ln = math.sqrt(sum(v * v for v in d))
        shaft = max(shaft, ln * math.sin(math.acos(min(1.0, sum(d[r] * lug[r][1] for r in range(3)) / ln))))
        tube = world("Leg_000/UpperTube", t)
        px, py, pz = K.HOSE_PORT                       # Blender (x, y, z) -> Unity (x, z, y)
        port = [tube[r][0] * px + tube[r][1] * pz + tube[r][2] * py + tube[r][3] for r in range(3)]
        ends = [[world(f"Leg_000/HoseSeg_{k}", t)[r][3] for r in range(3)] for k in range(K.HOSE_LINKS)]
        seg = world(f"Leg_000/HoseSeg_{K.HOSE_LINKS - 1}", t)
        hose = max(hose, math.dist([seg[r][1] * K.HOSE_LINK + seg[r][3] for r in range(3)], port),
                   *(abs(math.dist(a, b) - K.HOSE_LINK) for a, b in zip(ends, ends[1:])))
    rep["between_keys"] = {"sole_tilt_deg_0_to_35pct": round(tilt, 4), "wishbone_misalign_mm": round(shaft * 1000, 3), "hose_joint_error_mm": round(hose * 1000, 3)}
    need(tilt <= 0.05, "sole tilt between keys")
    need(shaft < 0.001 and hose < 0.0012, "joint closure between keys")
    # Config contract: every B9 transform exists in the binary, every texture is staged at 2048 x 2048.
    cfg = (EXPORT / "oops-alr-125.cfg").read_text()
    names = {n.name for _, n in nodes}
    wanted = {ln.split("=")[1].strip() for ln in cfg.splitlines() if ln.strip().startswith("transform =")}
    need(wanted <= names and len(wanted) == 8 + 1 + 8, f"cfg transforms missing {sorted(wanted - names)}")
    need(cfg.count("{") == cfg.count("}"), "cfg braces")
    sizes = {}
    for tex_path in sorted(EXPORT.glob("alr12_*.png")):
        head = tex_path.read_bytes()[:26]
        sizes[tex_path.stem] = [int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big"), "RGBA" if head[25] == 6 else "RGB"]
    rep["png"] = sizes
    need(len(sizes) == 5 and all(v[:2] == [2048, 2048] and v[2] == ("RGB" if k.endswith("NRM") else "RGBA") for k, v in sizes.items()), "texture set")
    used = {ln.split("/")[-1].strip() for ln in cfg.splitlines() if ln.strip().startswith("texture =")}
    need(used == {k for k in sizes if k.endswith("DIFF")}, "cfg textures")
    rep["fails"] = fails
    (OUT / "phase3_gate.json").write_text(json.dumps(rep, indent=2, default=str))
    say(json.dumps(rep, indent=2, default=str))
    return 1 if fails else 0


def main() -> int:
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    step, arg = args[0], (args[1] if len(args) > 1 else "")
    if step == "gate":
        return gate()
    if step == "export":
        export()
        return 0
    if step == "roundtrip":
        import roundtrip
        roundtrip.render(set(filter(None, arg.split(","))))
        return 0
    import uv_bake
    if step == "textures":
        stats = uv_bake.compose()
        (OUT / "phase3_texture_stats.json").write_text(json.dumps(stats, indent=1))
        say(json.dumps(stats))
        return 0
    import bpy
    import builder
    bpy.ops.wm.read_factory_settings(use_empty=True)
    asm = builder.Assembly()
    say(f"UV area coverage {100 * uv_bake.pack(asm):.2f} %")
    if step == "bake":
        uv_bake.bake(asm, arg)
    return 0


if __name__ == "__main__":
    code = main()
    if code:
        raise SystemExit(code)
