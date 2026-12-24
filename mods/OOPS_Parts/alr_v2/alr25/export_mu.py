"""Phase 3: real Cycles atlas bake, `.mu` / `.cfg` export for `oops-alr-250` (staged only, never deployed).

Blender stages (blender -t 3 -b --python-exit-code 1 --python export_mu.py -- <stage>):
    pieces | bake <finish index[a|s] | normal> | compose | export
Offline:  .venv/bin/python export_mu.py cfg
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import struct
import sys
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kinematics as K  # noqa: E402

WORK = HERE / "out" / "p3"
STAGE = HERE.parent / "export" / "GameData" / "OOPS_Parts" / "Parts" / "ALR"
URL = "OOPS_Parts/Parts/ALR"
TEX = 2048
STEMS = ("alr25_restock_white_DIFF", "alr25_slate_gunmetal_DIFF", "alr25_matte_thermal_DIFF", "alr25_satin_titanium_DIFF")
NRM = "alr25_NRM"
FPS, CLIP_S, KEY_STEP = 25, 4.0, 4
FRAMES = round(FPS * CLIP_S)
NODE_NAMES = {"carriage": "Carriage", "clam": "ClamshellArm", "truss": "CantileverTruss", "shin_a": "ShinA", "shin_b": "ShinB", "shin_c": "ShinC",
              "foot": "SkidFoot", "strut_rod": "StrutRod", "strut_mid": "StrutMid", "strut_housing": "StrutHousing", "bellows": "StrutBellows",
              "hose_a": "HoseSegA", "hose_b": "HoseSegB"}


# ---------------------------------------------------------------- PNG
def write_png(path, u8):
    """(H, W, 3|4) uint8, row 0 = V 0."""
    import numpy as np
    h, w, n = u8.shape
    raw = np.concatenate([np.zeros((h, 1), np.uint8), u8[::-1].reshape(h, w * n)], 1).tobytes()

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6 if n == 4 else 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- stages
def stage_pieces():
    import bpy
    import pieces as P
    bpy.ops.wm.read_factory_settings(use_empty=True)
    me, _ = P.make()
    t, leg, active = P.tri_report(me)
    print("TRIS leg", leg, "active 4-leg", active, t)
    for m in me.values():
        m.use_fake_user = True
    WORK.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(WORK / "pieces.blend"))


def _open():
    import bpy
    bpy.ops.wm.open_mainfile(filepath=str(WORK / "pieces.blend"))
    return {o.name: o for o in bpy.data.objects if o.type == "MESH"}


def stage_bake(what):
    import bpy
    import materials_pbr as M
    import numpy as np
    objs = _open()
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.render.threads_mode, sc.render.threads = "FIXED", 3
    sc.cycles.use_denoising = False
    sc.cycles.use_adaptive_sampling = False
    sc.cycles.samples = 24
    img = bpy.data.images.new("target", TEX, TEX, alpha=False, float_buffer=True, is_data=True)
    M.BAKE["image"] = img
    import mounts as A
    A.stage_scene(objs, sc.collection.objects.link)
    for ob in objs.values():
        ob.select_set(True)
        ob.data.uv_layers.active = ob.data.uv_layers["atlas"]
        ob.data.uv_layers["atlas"].active_render = True
    bpy.context.view_layer.objects.active = next(iter(objs.values()))
    jobs = [("normal", 0)] if what == "normal" else [(m, int(what[0])) for m in ("albedo", "smooth") if what[1:] in ("", m[0])]   # "2", "2a", "2s"
    for mode, fin in jobs:
        img.pixels.foreach_set(np.full(TEX * TEX * 4, -1.0, np.float32))
        M.BAKE["mode"] = mode
        M.apply(M.FINISHES[fin])
        bk = sc.render.bake
        bk.margin, bk.use_clear, bk.target = 0, False, "IMAGE_TEXTURES"
        bk.normal_space = "TANGENT"
        bpy.ops.object.bake(type="NORMAL" if mode == "normal" else "EMIT", margin=0, use_clear=False)
        px = np.empty(TEX * TEX * 4, np.float32)
        img.pixels.foreach_get(px)
        np.save(WORK / f"{mode}_{fin}.npy", px.reshape(TEX, TEX, 4)[..., :3])
        print("BAKED", mode, fin)


def _raster(objs):
    """Material index per texel (255 = gutter), plus mirrored-triangle and overlap checks."""
    import numpy as np
    ids = np.full((TEX, TEX), 255, np.uint8)
    hits = np.zeros((TEX, TEX), np.uint8)
    mirrored = 0
    for ob in objs.values():
        me = ob.data
        uv = np.empty(len(me.loops) * 2)
        me.uv_layers["atlas"].data.foreach_get("uv", uv)
        uv = uv.reshape(-1, 3, 2) * TEX
        for p, t in zip(me.polygons, uv):
            ar = (t[1][0] - t[0][0]) * (t[2][1] - t[0][1]) - (t[1][1] - t[0][1]) * (t[2][0] - t[0][0])
            mirrored += ar < -0.5
            lo, hi = np.floor(t.min(0)).astype(int), np.ceil(t.max(0)).astype(int)
            x, y = np.meshgrid(np.arange(lo[0], hi[0] + 1) + 0.5, np.arange(lo[1], hi[1] + 1) + 0.5)
            ok = np.ones(x.shape, bool)
            for k in range(3):
                a, b = t[k], t[(k + 1) % 3]
                ok &= ((b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0])) * (1 if ar > 0 else -1) > 0
            sl = np.s_[lo[1]:hi[1] + 1, lo[0]:hi[0] + 1]
            ids[sl][ok] = p.material_index
            hits[sl] += ok.astype(np.uint8)
    return ids, mirrored, int((hits > 1).sum()), float((hits > 0).mean())


def _grow(img, mask, n):
    """Dilate island colours into the gutter."""
    import numpy as np
    out, have = img.copy(), mask.copy()
    for _ in range(n):
        acc, cnt = np.zeros_like(out), np.zeros(have.shape, np.float32)
        for ax, st in ((0, 1), (0, -1), (1, 1), (1, -1)):
            m = np.roll(have, st, ax)
            acc += np.roll(out, st, ax) * m[..., None]
            cnt += m
        new = ~have & (cnt > 0)
        out[new] = acc[new] / cnt[new][:, None]
        have |= new
    return out, have


def _bolt_texels(objs):
    """Atlas position and pixel radius for every recorded fastener head."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    from mathutils.geometry import barycentric_transform
    out = []
    for ob in objs.values():
        bolts = json.loads(ob.data.get("bolts", "[]"))
        me = ob.data
        if not bolts or ob.name.startswith("index"):
            continue
        tree = BVHTree.FromPolygons([v.co for v in me.vertices], [tuple(p.vertices) for p in me.polygons])
        uv = me.uv_layers["atlas"].data
        for *pn, r in bolts:
            p, n = Vector(pn[:3]), Vector(pn[3:]).normalized()
            loc, nrm, idx, dist = tree.find_nearest(p)
            if idx is None or dist > 0.01 or nrm.dot(n) < 0.7:
                print("bolt skipped", ob.name, tuple(round(c, 3) for c in p), dist)
                continue
            f = me.polygons[idx]
            tri = [me.vertices[i].co for i in f.vertices]
            tuv = [uv[i].uv.to_3d() for i in f.loop_indices]
            q = barycentric_transform(loc, *tri, *tuv)
            k = math.sqrt(abs((tuv[1] - tuv[0]).cross(tuv[2] - tuv[0]).z) / (2 * f.area)) * TEX
            out.append((q.x * TEX, q.y * TEX, r * k))
    return out


TARGET_BAND = 0.12   # calibration may only trim the bake by this fraction


def stage_compose():
    import materials_pbr as M
    from meshkit import MATS
    import numpy as np
    objs = _open()
    ids, mirrored, overlap, pack = _raster(objs)
    bolts = _bolt_texels(objs)
    nrm = np.load(WORK / "normal_0.npy")
    mask = (nrm[..., 0] >= 0) & (nrm.sum(-1) > 0.1)
    yy, xx = np.mgrid[0:TEX, 0:TEX]

    def disc(x, y, r):
        a, b = max(0, int(y - r) - 1), min(TEX, int(y + r) + 2)
        c, d = max(0, int(x - r) - 1), min(TEX, int(x + r) + 2)
        sl = np.s_[a:b, c:d]
        dx, dy = xx[sl] + 0.5 - x, yy[sl] + 0.5 - y
        return sl, dx, dy, np.hypot(dx, dy)

    v = nrm * 2.0 - 1.0
    for x, y, r in bolts:                                  # hex-washer heads: chamfered rim + contact groove
        sl, dx, dy, d = disc(x, y, 1.35 * r)
        slope = np.where(d < 0.72 * r, 0.0, np.where(d < r, 1.1, np.where(d < 1.3 * r, -0.55, 0.0)))
        t = np.stack([dx / np.maximum(d, 1e-3) * slope, dy / np.maximum(d, 1e-3) * slope, np.ones_like(d)], -1)
        v[sl] = np.where((slope != 0)[..., None] & mask[sl][..., None], t, v[sl])
    v[~mask] = (0, 0, 1)
    v /= np.maximum(np.linalg.norm(v, axis=2, keepdims=True), 1e-6)
    g, have = _grow(v, mask, 3)
    g[~have] = (0, 0, 1)
    tilt = np.linalg.norm(g[..., :2], axis=2, keepdims=True) / np.maximum(g[..., 2:], 1e-3)
    g[..., :2] *= np.minimum(1.0, 1.0 / np.maximum(tilt, 1e-6))        # cap relief at 45 deg so mips stay stable
    g[..., 2:] = np.maximum(g[..., 2:], 1e-3)
    g /= np.maximum(np.linalg.norm(g, axis=2, keepdims=True), 1e-6)
    n8 = np.clip(np.rint(g * 127.0 + 128.0), 0, 255).astype(np.uint8)
    n8[~have] = (128, 128, 255)
    write_png(STAGE / f"{NRM}.png", n8)
    rg = n8[mask][:, :2].astype(int)
    stats = {"uv_pack_pct": round(pack * 100, 1), "mirrored_tris": int(mirrored), "overlap_texels": overlap, "bolts": len(bolts),
             "nrm": {"r": [int(rg[:, 0].min()), int(rg[:, 0].max())], "g": [int(rg[:, 1].min()), int(rg[:, 1].max())],
                     "r_p01_p99": np.percentile(rg[:, 0], [0.1, 99.9]).round().astype(int).tolist(),
                     "g_p01_p99": np.percentile(rg[:, 1], [0.1, 99.9]).round().astype(int).tolist(),
                     "non_neutral_pct": round(float((np.abs(rg - 128).max(1) > 3).mean() * 100), 1)}, "finishes": {}}
    for i, stem in enumerate(STEMS):
        fin = M.FINISHES[i]
        lin = np.load(WORK / f"albedo_{i}.npy")
        sm = np.load(WORK / f"smooth_{i}.npy")[..., :1] * 255.0
        ok = lin[..., 0] >= 0
        lin = np.clip(lin, 0, 1)
        rgb = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(lin, 1 / 2.4) - 0.055) * 255.0
        for x, y, r in bolts:
            sl, _, _, d = disc(x, y, 1.45 * r)
            head, ring = (d < r) & ok[sl], (d >= r) & (d < 1.4 * r) & ok[sl]
            rgb[sl][head] = 0.55 * rgb[sl][head] + 0.45 * np.array((128, 131, 135))
            sm[sl][head] = 0.4 * sm[sl][head] + 0.6 * 142
            rgb[sl][ring] *= 0.72
        reg = {}
        for k, name in enumerate(MATS):
            m = (ids == k) & ok
            if m.sum() < 60:
                continue
            key = "skin" if name == "door" else name
            tgt, alpha, _ = M.SPEC[fin].get(key) or M.COMMON[key]
            gain = np.clip(np.array(tgt) / np.maximum(np.median(rgb[m], 0), 1), 1 - TARGET_BAND, 1 + TARGET_BAND)
            rgb[m] = rgb[m] * gain
            med = float(np.median(sm[m]))
            sm[m] = alpha + (sm[m] - med) * min(1.0, 0.10 * alpha / max(1.0, float(np.percentile(np.abs(sm[m] - med), 80))) if name not in ("gunmetal", "foot", "rail", "titan", "stringer") else 1.0)
            reg[name] = m
        rgba = np.concatenate([rgb, sm], -1)
        full, have = _grow(rgba, ok, 24)
        full[~have] = rgba[ok].mean(0)
        out = np.clip(np.rint(full), 0, 255).astype(np.uint8)
        write_png(STAGE / f"{stem}.png", out)
        stats["finishes"][fin] = {n: {"rgb": np.median(out[m][:, :3], 0).astype(int).tolist(), "a": int(np.median(out[m][:, 3])),
                                      "a10_90": np.percentile(out[m][:, 3], [10, 90]).astype(int).tolist(), "uv_pct": round(float(m.mean() * 100), 2)}
                                  for n, m in reg.items()}
    (WORK / "stats.json").write_text(json.dumps(stats, indent=1))
    print("STATS", json.dumps({k: v for k, v in stats.items() if k != "finishes"}))
    for fin, r in stats["finishes"].items():
        print("STATS", fin, {n: (v["rgb"], v["a"], v["a10_90"]) for n, v in r.items()})


# ---------------------------------------------------------------- .mu assembly
def _empty(name, coll, parent=None):
    import bpy
    o = bpy.data.objects.new(name, None)
    o.rotation_mode = "QUATERNION"
    coll.objects.link(o)
    o.parent = parent
    return o


def _collider(name, coll, parent, kind, center, size=None, radius=0.0, height=0.0, yaw=0.0):
    import bpy
    from mathutils import Quaternion
    o = _empty(name, coll, parent)
    o.location = center
    o.rotation_quaternion = Quaternion((0, 0, 1), math.radians(yaw))
    bpy.context.view_layer.objects.active = o
    mp = o.muproperties
    mp.collider, mp.isTrigger, mp.separate = kind, False, True
    mp.center = (0.0, 0.0, 0.0)
    if kind == "MU_COL_BOX":
        mp.size = size
    else:
        mp.radius, mp.height, mp.direction = radius, height, "MU_Z"
    return o


def _material():
    import bpy
    mat = bpy.data.materials.new("alr25")
    mp = mat.mumatprop
    mp.name, mp.shaderName = "alr25", "KSP/Bumped Specular"
    for name, val in (("_Color", (1.0, 1.0, 1.0, 1.0)), ("_SpecColor", (0.7529, 0.7529, 0.7529, 1.0))):
        c = mp.color.properties.add()
        c.name, c.value = name, val
    f = mp.float3.properties.add()
    f.name, f.value = "_Shininess", 0.30
    for name, tex, bump in (("_MainTex", STEMS[0], False), ("_BumpMap", NRM, True)):
        t = mp.texture.properties.add()
        t.name, t.tex, t.type, t.scale, t.offset = name, tex, bump, (1.0, 1.0), (0.0, 0.0)
    return mat


def _final_mesh(name, parts, mat, weld=False):
    """Join (mesh, matrix) parts into one export mesh: single material, `atlas` UV only."""
    import bmesh
    import bpy
    out = bpy.data.meshes.new(name)
    bm = bmesh.new()
    for me, mtx in parts:
        m = me.copy()
        for lay in [u.name for u in m.uv_layers if u.name != "atlas"]:
            m.uv_layers.remove(m.uv_layers[lay])
        for lay in [a.name for a in m.attributes if a.name in ("brush", "tile", "hid")]:
            m.attributes.remove(m.attributes[lay])
        m.transform(mtx)
        bm.from_mesh(m)
        bpy.data.meshes.remove(m)
    if weld:
        import mounts as A
        bm.normal_update()
        A.weld_sectors(bm)
    for f in bm.faces:
        f.smooth, f.material_index = True, 0
    bm.to_mesh(out)
    bm.free()
    for a in [a.name for a in out.attributes if a.name in ("patch",)]:
        out.attributes.remove(out.attributes[a])
    out.materials.clear()
    out.materials.append(mat)
    return out


def _wall_variant(me, n):
    """TankShell wall for n legs: same skin texels as the baked 4x sector, folded at its rivet lines."""
    import bmesh
    import bpy
    import collar as C
    from mathutils import Matrix
    gap = 360 / n
    src = me["wall_4"]
    if n == 4:
        return src
    sh, at = src.uv_layers["shell"].data, src.uv_layers["atlas"].data
    main = max(src.polygons, key=lambda p: p.area)
    front = [p for p in src.polygons if p.normal.dot(p.center.normalized()) > 0.9 and p.area > 0.2 * main.area]
    loops = [i for p in front for i in p.loop_indices]
    o = min(loops, key=lambda i: sh[i].uv.x + sh[i].uv.y)
    a = max(loops, key=lambda i: sh[i].uv.x - sh[i].uv.y)
    b = max(loops, key=lambda i: sh[i].uv.y - sh[i].uv.x)
    fit = Matrix(((sh[a].uv.x - sh[o].uv.x, sh[b].uv.x - sh[o].uv.x), (sh[a].uv.y - sh[o].uv.y, sh[b].uv.y - sh[o].uv.y))).inverted()
    ea, eb = at[a].uv - at[o].uv, at[b].uv - at[o].uv
    lips = [(src.vertices[src.loops[i].vertex_index].co.copy(), at[i].uv.copy(), p.center.y > p.center.x)
            for p in src.polygons if p not in front for i in p.loop_indices]
    w = C.wall(gap)
    m = bpy.data.meshes.new(f"wall_{n}")
    uvf = C.wall_uv(gap)
    bm = w.bm
    bmesh.ops.triangulate(bm, faces=bm.faces)
    lay = bm.loops.layers.uv.new("atlas")
    back = Matrix.Rotation(math.radians(90 - gap), 3, "Z")
    for f in bm.faces:
        mid = f.calc_center_median()
        if f.normal.dot(mid.normalized()) > 0.9:
            for lp in f.loops:
                s = fit @ (type(sh[o].uv)(uvf(lp.vert.co, mid)) - sh[o].uv)
                lp[lay].uv = at[o].uv + ea * s.x + eb * s.y
        else:
            far = math.degrees(math.atan2(mid.y, mid.x)) > gap / 2
            for lp in f.loops:
                c = back @ lp.vert.co if far else lp.vert.co
                lp[lay].uv = min((x for x in lips if x[2] == far), key=lambda x: (x[0] - c).length)[1]
    bmesh.ops.split_edges(bm, edges=[e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(34)])
    bm.to_mesh(m)
    return m


def _rim_variant(me, n):
    import collar as C
    m = me["rim_4"].copy()
    gap = 360 / n
    for v in m.vertices:
        r = v.co.xy.length
        lo = C._deg(K.NOTCH_HW, r)
        k = (math.degrees(math.atan2(v.co.y, v.co.x)) - lo) / (90 - 2 * lo)
        a = math.radians(lo + k * (gap - 2 * lo))
        v.co.x, v.co.y = r * math.cos(a), r * math.sin(a)
    return m


def clip_state(frame):
    """Clip time 0 -> 1 runs Deployed (t_kin 1) -> Stowed (t_kin 0); 0.40 is the unlatched / tucked split."""
    st = K.pose(1.0 - min(1.0, max(0.0, frame / FRAMES)))
    out = {}
    for body in NODE_NAMES:
        r, z, a = st["frames"].get(body, st["frames"]["strut_rod"])
        s = 1.0
        if body == "bellows":
            b0, b1 = st["bellows"]
            r, z, s = r - b0 * math.sin(a), z + b0 * math.cos(a), b1 - b0
        out[body] = (r, z, a, s)
    return out


def _actions():
    """One shared action per leg body: exact-derivative Hermite keys every KEY_STEP frames."""
    import bpy
    frames = list(range(0, FRAMES + 1, KEY_STEP))
    eps = 0.05
    samp = {f: [clip_state(f), clip_state(max(0, f - eps)), clip_state(min(FRAMES, f + eps))] for f in frames}
    acts, err = {}, {}
    for body in NODE_NAMES:
        def channels(s, ref):
            r, z, a, sc = s[body]
            a = ref + (a - ref + math.pi) % (2 * math.pi) - math.pi
            return a, {("location", 0): r, ("location", 1): 0.0, ("location", 2): z, ("rotation_quaternion", 0): math.cos(a / 2),
                       ("rotation_quaternion", 1): 0.0, ("rotation_quaternion", 2): -math.sin(a / 2), ("rotation_quaternion", 3): 0.0,
                       **({("scale", 0): 1.0, ("scale", 1): 1.0, ("scale", 2): sc} if body == "bellows" else {})}
        rows, ref = [], samp[0][0][body][2]
        for f in frames:
            ref, c = channels(samp[f][0], ref)
            lo, hi = channels(samp[f][1], ref)[1], channels(samp[f][2], ref)[1]
            span = min(FRAMES, f + eps) - max(0, f - eps)
            rows.append((f, c, {k: (hi[k] - lo[k]) / span for k in c}))
        static_rot = all(abs(c[("rotation_quaternion", 2)] - rows[0][1][("rotation_quaternion", 2)]) < 1e-9 for _, c, _ in rows)
        act = bpy.data.actions.new(f"ALR_{body}")
        for path, idx in rows[0][1]:
            if path == "rotation_quaternion" and static_rot:
                continue
            fc = act.fcurves.new(path, index=idx)
            fc.keyframe_points.add(len(rows))
            for kp, (f, c, d) in zip(fc.keyframe_points, rows):
                kp.co = (f, c[path, idx])
                kp.interpolation, kp.handle_left_type, kp.handle_right_type = "BEZIER", "FREE", "FREE"
                h = KEY_STEP / 3
                kp.handle_left, kp.handle_right = (f - h, c[path, idx] - h * d[path, idx]), (f + h, c[path, idx] + h * d[path, idx])
        acts[body] = act
        worst = 0.0
        for i in range(FRAMES * 4 + 1):
            f = i / 4
            j = min(len(rows) - 2, int(f // KEY_STEP))
            (f0, c0, d0), (_, c1, d1) = rows[j], rows[j + 1]
            u = (f - f0) / KEY_STEP
            H = (2 * u ** 3 - 3 * u * u + 1, (u ** 3 - 2 * u * u + u) * KEY_STEP, -2 * u ** 3 + 3 * u * u, (u ** 3 - u * u) * KEY_STEP)
            got = {k: H[0] * c0[k] + H[1] * d0[k] + H[2] * c1[k] + H[3] * d1[k] for k in c0}
            r, z, a, _ = clip_state(f)[body]
            ga = 2 * math.atan2(-got["rotation_quaternion", 2], got["rotation_quaternion", 0])
            da = abs((ga - a + math.pi) % (2 * math.pi) - math.pi)
            worst = max(worst, math.hypot(got["location", 0] - r, got["location", 2] - z) + 0.3 * da)
        err[body] = round(worst * 1000, 2)
    print("ANIM worst interpolation error (mm at 0.3 m arm):", err)
    return acts


def _strip(ob, act):
    ad = ob.animation_data_create()
    tr = ad.nla_tracks.new()
    tr.name = "ALR_Deploy"
    tr.strips.new("ALR_Deploy", 0, act)
    ad.action = None


def _anchor(ob):
    import bpy
    act = bpy.data.actions.new("ALR_anchor")
    for i in range(3):
        fc = act.fcurves.new("scale", index=i)
        fc.keyframe_points.add(2)
        for kp, f in zip(fc.keyframe_points, (0, FRAMES)):
            kp.co = (f, 1.0)
            kp.interpolation = "LINEAR"
        fc.update()
    _strip(ob, act)


def stage_export():
    import addon_utils
    import bpy
    from mathutils import Matrix, Quaternion
    import mounts as A
    import pieces as P
    src = {n: o.data for n, o in _open().items()}
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    from io_object_mu.export_mu import export_object
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    sc = bpy.context.scene
    sc.frame_start, sc.frame_end, sc.render.fps = 0, FRAMES, FPS
    sc.frame_set(0)
    coll = bpy.data.collections.new("KSP_Export")
    sc.collection.children.link(coll)
    mat, ident = _material(), Matrix.Identity(4)
    root = _empty("ALR25_Root", coll)
    model = _empty("ALR25_Model", coll, root)
    root.muproperties.modelType = "PART"
    sc.musceneprops.modelType = "PART"

    def node(name, mesh, parent):
        o = bpy.data.objects.new(name, mesh)
        o.rotation_mode = "QUATERNION"
        coll.objects.link(o)
        o.parent = parent
        return o

    common = node("TankCommon", _final_mesh("TankCommon", [(src["top"], ident)], mat), model)
    for n, az in K.LEG_SETS.items():
        w, r, parts = _wall_variant(src, n), _rim_variant(src, n), []
        for a in az:
            m = Matrix.Rotation(math.radians(a), 4, "Z")
            parts += [(w, m), (r, m), (src["bay"], m)]
        node(f"TankShell_{n}x", _final_mesh(f"TankShell_{n}x", parts, mat), model)
    for n in K.MOUNTS:
        node(f"MountPlate_{n}x", _final_mesh(f"MountPlate_{n}x", [(src[p], m) for p, m in A.layout(n)], mat, True), model)
    node("AftBulkhead", _final_mesh("AftBulkhead", [(src[p], m) for p, m in A.aft_layout()], mat, True), model)

    ap = 1.170                                            # perimeter octagon: corners stay within 17 mm of the OML
    for i in range(8):
        a = 22.5 + 45 * i
        c = (ap - 0.125) * math.cos(math.radians(a)), (ap - 0.125) * math.sin(math.radians(a)), 0.0
        _collider(f"COL_Tank_{i}", coll, common, "MU_COL_BOX", c, (0.25, 2 * ap * math.tan(math.pi / 8), 1.98), yaw=a)
    _collider("COL_Top", coll, common, "MU_COL_BOX", (0, 0, 0.965), (1.70, 1.70, 0.07))
    _collider("COL_Aft", coll, common, "MU_COL_BOX", (0, 0, -0.952), (1.70, 1.70, 0.045))

    meshes = {b: _final_mesh(NODE_NAMES[b], [(src[b], ident)], mat) for b in NODE_NAMES if b != "clam"}
    acts = _actions()
    st0 = clip_state(0)
    dz = (K.DOOR_Z[0] + K.DOOR_Z[1]) / 2 - K.HINGE_Z_STOW
    for az in K.LEG_AZIMUTHS:
        leg = _empty(f"Leg_{az:03d}", coll, model)
        leg.rotation_quaternion = Quaternion((0, 0, 1), math.radians(az))
        for body, name in NODE_NAMES.items():
            me = meshes.get(body) or _final_mesh(name, [(_door_for(src, P.BAY_INDEX[az]), ident)], mat)
            o = node(name, me, leg)
            r, z, a, s = st0[body]
            o.location, o.rotation_quaternion, o.scale = (r, 0, z), (math.cos(a / 2), 0, -math.sin(a / 2), 0), (1, 1, s)
            if body == "clam":
                _collider("COL_Door", coll, o, "MU_COL_BOX", (1.222 - K.HINGE_R, 0, dz), (0.05, 2 * K.DOOR_HW - 0.02, K.DOOR_Z[1] - K.DOOR_Z[0]))
            elif body == "truss":
                _collider("COL_Truss", coll, o, "MU_COL_CAPSULE", (0, 0, 0.42), radius=0.11, height=1.05)
            elif body == "shin_c":
                _collider("COL_Shin", coll, o, "MU_COL_BOX", (0, 0, 0.5 * (0.06 + K.C_LEN)), (2 * K.C_HALF[1], 2 * K.C_HALF[0], K.C_LEN - 0.06))
            elif body == "foot":
                _collider("COL_Sole", coll, o, "MU_COL_BOX", (0, 0, -K.ANKLE_H + 0.03), (0.62, 0.34, 0.06))
            _strip(o, acts[body])
    _anchor(model)
    bpy.context.view_layer.update()
    path = STAGE / "oops-alr-250.mu"
    mu = export_object(root, str(path))
    print("EXPORT messages:", [m for _, m in getattr(mu, "messages", ())][:6])
    mu.write(str(path))
    tris = {o.name: len(o.data.polygons) for o in coll.all_objects if o.type == "MESH"}
    leg = sum(len(m.polygons) for m in meshes.values()) + len(src["clam"].polygons)
    print("MU", round(path.stat().st_size / 1048576, 2), "MB; serialized tris", sum(tris.values()), "per leg", leg,
          "active 4-leg 1x", tris["TankCommon"] + tris["AftBulkhead"] + tris["TankShell_4x"] + tris["MountPlate_1x"] + 4 * leg,
          {n: tris[n] for n in tris if n.startswith(("Tank", "Mount", "Aft"))})


def _door_for(src, index):
    """Door mesh whose number patch points at its own index cell."""
    me = src["clam"]
    if index == 0:
        return me
    out = me.copy()
    cell = src[f"index_{index}"]
    find = [(cell.vertices[cell.loops[i].vertex_index].co, cell.uv_layers["atlas"].data[i].uv.copy(), p.center) for p in cell.polygons for i in p.loop_indices]
    patch = out.attributes["patch"].data
    for p in out.polygons:
        if patch[p.index].value:
            for i in p.loop_indices:
                co = out.vertices[out.loops[i].vertex_index].co
                out.uv_layers["atlas"].data[i].uv = min(find, key=lambda x: (x[0] - co).length + 1e-3 * (x[2] - p.center).length)[1]
    return out


# ---------------------------------------------------------------- .cfg
def cfg_text():
    def block(name, lines, depth=1):
        t = "\t" * depth
        return "\n".join([f"{t}{name}", f"{t}{{", *(ln if ln.startswith("\t") else f"{t}\t{ln}" for ln in lines), f"{t}}}"])

    def nodes():
        out = ["node_stack_top = 0.0, 1.0, 0.0, 0.0, 1.0, 0.0, 2", "node_stack_bottom = 0.0, -1.0, 0.0, 0.0, -1.0, 0.0, 2"]
        for n in K.MOUNTS:
            for i, (x, y) in enumerate(K.mount_nodes(n)):
                p, d = K.blender_to_unity((x, y, K.Z_MATE)), K.blender_to_unity((0.0, 0.0, -1.0))
                out.append(f"node_stack_{K.node_id(n, i)} = " + ", ".join(f"{v + 0.0:.4f}" for v in p) + ", " + ", ".join(f"{v + 0.0:.1f}" for v in d) + f", {2 if n == 1 else 1}")
        return out

    def switch(mid, desc, subs, extra=()):
        return block("MODULE", ["name = ModuleB9PartSwitch", f"moduleID = {mid}", f"switcherDescription = {desc}", f"switcherDescriptionPlural = {desc}{'es' if desc.endswith('sh') else 's'}",
                                "affectDragCubes = false", *extra, *(block("SUBTYPE", s, 2) for s in subs)])

    legs = [[f"name = {n}Leg", f"title = {n} Legs", *(["defaultSubtypePriority = 1"] if n == 4 else []), f"addedMass = {m}", f"addedCost = {c}",
             f"transform = TankShell_{n}x", *(f"transform = Leg_{a:03d}" for a in K.LEG_SETS[n])] for n, m, c in ((4, "0.0", 0), (3, "-0.12", -400), (6, "0.24", 800))]
    fuel = [[f"name = {n}", f"title = {t}", f"tankType = {n}", *(["defaultSubtypePriority = 1"] if n == "LFO" else [])]
            for n, t in (("LFO", "Liquid Fuel + Oxidizer"), ("LiquidFuel", "Liquid Fuel"), ("MonoPropellant", "Monopropellant"), ("Structural", "Structural (empty)"))]
    mount = [[f"name = {n}x", f"title = {n}x Engine Mount", *(["defaultSubtypePriority = 1"] if n == 1 else []), f"transform = MountPlate_{n}x",
              *(f"node = {K.node_id(n, i)}" for i in range(n)), f"stackSymmetry = {n - 1}"] for n in K.MOUNTS]
    colors = (("#c0c1bf", "#5a5e64"), ("#6a6c6f", "#90938f"), ("#333539", "#747579"), ("#a0a1a3", "#4c4e52"))
    fin = [[f"name = {n}", f"title = {t}", *(["defaultSubtypePriority = 1"] if i == 0 else []), f"primaryColor = {colors[i][0]}", f"secondaryColor = {colors[i][1]}",
            block("TEXTURE", [f"texture = {URL}/{STEMS[i]}", f"currentTexture = {STEMS[0]}", "baseTransform = ALR25_Model", "shaderProperty = _MainTex"], 3)]
           for i, (n, t) in enumerate((("RestockWhite", "ReStock White"), ("SlateGunmetal", "Slate Gunmetal"), ("MatteThermal", "Matte Thermal"), ("SatinTitanium", "Satin Titanium")))]
    drop = K.Z_BOT - (K.pose(1.0)["ankle"][1] - K.ANKLE_H)
    head = ["name = oops-alr-250", "module = Part", "author = OOPS Aerospace", "", block("MODEL", [f"model = {URL}/oops-alr-250"]), "", "rescaleFactor = 1",
            "", *nodes(), "", "TechRequired = advLanding", "entryCost = 14500", "cost = 3800", "category = Ground", "subcategory = 0",
            "title = ALR-25 'Insight' Integrated Landing Tank (2.5m)", "manufacturer = OOPS Aerospace",
            f"description = A 2.5 m aft propellant tank with its landing legs hidden behind flush hull doors. Stowed, it is a smooth cylinder. Deployed, "
            f"the legs reach {drop:.2f} m below the aft rim on a {2 * K.pose(1.0)['ankle'][0]:.1f} m stance. Switchable leg count, propellant, engine mount and finish.",
            "", "attachRules = 1,0,1,1,0", "mass = 1.25", "dragModelType = default", "maximum_drag = 0.2", "minimum_drag = 0.2", "angularDrag = 2",
            "crashTolerance = 14", "breakingForce = 400", "breakingTorque = 400", "maxTemp = 2000", "fuelCrossFeed = True", "bulkheadProfiles = size2",
            "tags = alr insight oops land lander landing leg legs gear tank fuel lfo mono structural engine mount cluster 2.5m size2", ""]
    anim = block("MODULE", ["name = ModuleAnimateGeneric", "animationName = ALR_Deploy", "startEventGUIName = Retract Legs", "endEventGUIName = Deploy Legs",
                            "actionGUIName = Toggle Landing Legs", "defaultActionGroup = Gear", "allowManualControl = true", "allowAnimationWhileShielded = false",
                            "allowDeployLimit = true", "revClampDirection = false", "revClampSpeed = true", "revClampPercent = true"])
    mods = [anim, switch("legCount", "Leg Count", legs), switch("fuelType", "Propellant", fuel, ("baseVolume = 1280",)),
            switch("engineMount", "Engine Mount", mount), switch("finish", "Finish", fin), block("VABORGANIZER", ["organizerSubcategory = legs"])]
    body = [ln if ln.startswith("\t") or not ln else f"\t{ln}" for ln in head] + ["\n\n".join(mods)]
    return "PART\n{\n" + "\n".join(body) + "\n}\n"


def stage_cfg():
    STAGE.mkdir(parents=True, exist_ok=True)
    txt = cfg_text()
    assert txt.count("{") == txt.count("}")
    (STAGE / "oops-alr-250.cfg").write_text(txt, encoding="utf-8")
    print("cfg written,", txt.count("\n"), "lines")


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    stage = argv[0]
    if stage == "bake":
        for w in argv[1:]:
            stage_bake(w)
    else:
        {"pieces": stage_pieces, "compose": stage_compose, "export": stage_export, "cfg": stage_cfg}[stage]()
