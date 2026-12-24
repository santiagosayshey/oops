"""Phase 3 stages after the bake: texture compose, .mu assembly and the part config (see export_mu.py)."""
import json
import math
import struct
import zlib

import export_mu as X
import kinematics as K

RGB_TRIM = 0.12          # calibration may move a region's median albedo by at most this fraction
SLOPE_CAP = 1.0          # 45 deg: R / G stay inside ~38..218 so mips do not sparkle
HULL_RELIEF = 1.7        # tank seams are 6 mm wide at 3.6 mm per texel; keep them legible


# ================================================================== compose
def write_png(path, u8):
    """(H, W, 3|4) uint8 with row 0 at V = 0."""
    import numpy as np
    h, w, n = u8.shape
    raw = np.concatenate([np.zeros((h, 1), np.uint8), u8[::-1].reshape(h, w * n)], 1).tobytes()

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6 if n == 4 else 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def _open():
    import bpy
    bpy.ops.wm.open_mainfile(filepath=str(X.WORK / "pieces.blend"))
    return {o.name[3:]: o for o in bpy.data.objects if o.name.startswith("lo_")}


def _regions(objs):
    """Per-texel material slot index, slot names, exact UV coverage and overlap / mirror counts."""
    import atlas as A
    import numpy as np
    names, ids = [], np.full((X.TEX, X.TEX), 255, np.uint8)
    hits, mirrored = np.zeros((X.TEX, X.TEX), np.uint8), 0
    for n, ob in objs.items():
        if n.startswith(("shell_", "collar_")):
            continue
        uv = ob.data.uv_layers["atlas"].data
        slots = [m.name.split(".")[0] for m in ob.data.materials]
        for p in ob.data.polygons:
            t = np.array([uv[i].uv for i in p.loop_indices], float) * X.TEX
            mirrored += np.cross(t[1] - t[0], t[2] - t[0]) < 0
            s = slots[p.material_index]
            if s not in names:
                names.append(s)
            lo = np.maximum(np.floor(t.min(0)).astype(int) - 1, 0)
            hi = np.minimum(np.ceil(t.max(0)).astype(int) + 2, X.TEX)
            m = np.zeros((hi[1] - lo[1], hi[0] - lo[0]), bool)
            A.fill(m, t - lo)
            box = np.s_[lo[1]:hi[1], lo[0]:hi[0]]
            ids[box][m] = names.index(s)
            x, y = np.meshgrid(np.arange(lo[0], hi[0]) + 0.5, np.arange(lo[1], hi[1]) + 0.5)
            ok = np.ones(x.shape, bool)
            for k in range(3):
                a, b = t[k], t[(k + 1) % 3]
                ok &= (b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]) > 0
            hits[box] += ok
    return ids, names, float((hits > 0).mean()), int((hits > 1).sum()), int(mirrored)


def _grow(img, have, n):
    """Dilate island texels into gutters and over the odd missed bake ray."""
    import numpy as np
    out, have = img.copy(), have.copy()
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


def alpha_band(slot, fin, target):
    """Smoothness limits per surface class (brief section 2 / ground_truth 2.3)."""
    if slot.startswith("bay_"):
        return {"bay_tps": (30, 48), "bay_cup_s": (28, 48), "bay_cup_l": (28, 48), "bay_cap": (30, 48), "bay_dome": (38, 48), "bay_gun": (95, 135), "bay_line": (75, 115)}.get(slot, (115, 155))
    if slot in ("skin", "beam", "beam_web"):
        return {"Restock White": (44, 54), "Slate Gunmetal": (95, 130), "Matte Thermal": (28, 42), "Satin Titanium": (105, 135)}[fin]
    if slot in ("sole", "wiper"):
        return 16, 28
    if slot == "rod":
        return 175, 205
    if target < 64:
        return (28, 42) if target < 40 else (40, 62)
    return max(60, target - 18), 155 if target >= 95 else target + 25


def stage_compose(*only):
    """only = finish indices, for look tuning; the stats file is written by a full run."""
    import materials_pbr as P
    import numpy as np
    ids, names, pack, overlap, mirrored = _regions(_open())
    nrm = np.load(X.WORK / "normal_0.npy")
    ok = (nrm.min(-1) >= 0) & (nrm.sum(-1) > 0.1)
    v = nrm * 2 - 1
    v[~ok] = (0, 0, 1)
    hull = np.isin(ids, [names.index(s) for s in ("skin", "skin_mark")])
    slope = v[..., :2] / np.maximum(v[..., 2:], 0.05)
    slope[hull] *= HULL_RELIEF
    size = np.linalg.norm(slope, axis=2, keepdims=True)
    slope *= np.minimum(1.0, SLOPE_CAP / np.maximum(size, 1e-6))
    g, have = _grow(np.concatenate([slope, np.ones_like(size)], -1), ok, 12)
    g[~have] = (0, 0, 1)
    g /= np.linalg.norm(g, axis=2, keepdims=True)
    n8 = np.clip(np.rint(g * 127.0 + 128.0), 0, 255).astype(np.uint8)
    write_png(X.STAGE / f"{X.NRM}.png", n8)
    rg = n8[ok][:, :2].astype(int)
    stats = {"uv_pack_pct": round(pack * 100, 1), "overlap_texels": overlap, "mirrored_tris": mirrored,
             "nrm": {"r": [int(rg[:, 0].min()), int(rg[:, 0].max())], "g": [int(rg[:, 1].min()), int(rg[:, 1].max())],
                     "non_neutral_pct": round(float((np.abs(rg - 128).max(1) > 3).mean() * 100), 1)}, "finishes": {}}
    for i, stem in enumerate(X.STEMS):
        if only and str(i) not in only:
            continue
        fin = P.FINISHES[i]
        lin = np.load(X.WORK / f"albedo_{i}.npy")
        sm = np.load(X.WORK / f"smooth_{i}.npy")[..., 0] * 255.0
        good = lin[..., 0] >= 0
        lin = np.clip(lin, 0, 1)
        rgb = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(lin, 1 / 2.4) - 0.055) * 255.0
        reg = {}
        for k, s in enumerate(names):
            m = (ids == k) & good
            if m.sum() < 50:
                continue
            base = "skin" if s == "skin_mark" else s
            tgt, alpha, _ = P.SPEC[fin].get(base) or P.COMMON[base]
            ref = m | ((ids == names.index("skin")) & good) if s == "skin_mark" else m
            trim = 0.30 if base.startswith("bay_") else RGB_TRIM        # bay medians carry deep crevice AO
            gain = np.clip(np.array(tgt) / np.maximum(np.median(rgb[ref], 0), 1), 1 - trim, 1 + trim)
            med = float(np.median(sm[ref]))
            reg[base] = (m | reg[base][0], None) if base in reg else (m, None)
            rgb[m] *= gain
            sm[m] = np.clip(sm[m] - med + alpha, *alpha_band(base, fin, alpha))
        full, have = _grow(np.concatenate([rgb, sm[..., None]], -1), good, 12)
        full[~have] = full[good].mean(0)
        out = np.clip(np.rint(full), 0, 255).astype(np.uint8)
        write_png(X.STAGE / f"{stem}.png", out)
        stats["finishes"][fin] = {
            s: {"rgb": np.median(out[m][:, :3], 0).astype(int).tolist(), "a": int(np.median(out[m][:, 3])),
                "a_p10": int(np.percentile(out[m][:, 3], 10)), "a_p90": int(np.percentile(out[m][:, 3], 90)), "uv": round(float(m.mean() * 100), 1)}
            for s, (m, _) in reg.items()}
        stats["finishes"][fin]["_all"] = {"rgb": np.median(out[good][:, :3], 0).astype(int).tolist(),
                                          "a": int(np.median(out[good][:, 3])), "a_p90": int(np.percentile(out[good][:, 3], 90))}
    if not only:
        (X.HERE / "out" / "phase3_stats.json").write_text(json.dumps(stats, indent=1))
    print("STATS", json.dumps({k: v for k, v in stats.items() if k != "finishes"}))
    for fin, r in stats["finishes"].items():
        print("STATS", fin, {s: (q["rgb"], q["a"], q.get("a_p10"), q["a_p90"]) for s, q in r.items()})


# ================================================================== .mu
def _empty(name, coll, parent=None):
    import bpy
    o = bpy.data.objects.new(name, None)
    o.rotation_mode = "QUATERNION"
    coll.objects.link(o)
    o.parent = parent
    return o


def _box(name, coll, parent, center, size, yaw=0.0):
    import bpy
    from mathutils import Quaternion
    o = _empty(name, coll, parent)
    o.location, o.rotation_quaternion = center, Quaternion((0, 0, 1), math.radians(yaw))
    bpy.context.view_layer.objects.active = o
    mp = o.muproperties
    mp.collider, mp.isTrigger, mp.separate, mp.center, mp.size = "MU_COL_BOX", False, True, (0.0, 0.0, 0.0), size


def _material():
    import bpy
    mat = bpy.data.materials.new("alr37")
    mp = mat.mumatprop
    mp.name, mp.shaderName = "alr37", "KSP/Bumped Specular"
    for name, val in (("_Color", (1.0,) * 4), ("_SpecColor", (0.7529, 0.7529, 0.7529, 1.0))):
        c = mp.color.properties.add()
        c.name, c.value = name, val
    f = mp.float3.properties.add()
    f.name, f.value = "_Shininess", 0.30
    for name, tex, bump in (("_MainTex", X.STEMS[0], False), ("_BumpMap", X.NRM, True)):
        t = mp.texture.properties.add()
        t.name, t.tex, t.type, t.scale, t.offset = name, tex, bump, (1.0, 1.0), (0.0, 0.0)
    return mat


def _join(name, parts, mat, weld=False):
    """One export mesh from (mesh, matrix) parts: single material, atlas UV only. weld closes sector
    joints so round solids shade as one surface, then splits the hard edges again."""
    import bmesh
    import bpy
    bm = bmesh.new()
    for me, mtx in parts:
        m = me.copy()
        m.transform(mtx)
        bm.from_mesh(m)
        bpy.data.meshes.remove(m)
    if weld:
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=2e-5)
        assert all(len(e.link_faces) == 2 for e in bm.edges), f"{name} is not closed"
        bmesh.ops.split_edges(bm, edges=[e for e in bm.edges if e.calc_face_angle(0) > math.radians(34)])
    for f in bm.faces:
        f.smooth, f.material_index = True, 0
    out = bpy.data.meshes.new(name)
    bm.to_mesh(out)
    bm.free()
    out.materials.clear()
    out.materials.append(mat)
    return out


MOVING = ("PrimaryLeg", "Pusher_Outer", "Pusher_Mid", "Pusher_Rod", "Footpad")


def _state(frame):
    """Clip frame 0 = Deployed, X.FRAMES = Stowed."""
    p = K.solve_pose(1.0 - min(1.0, max(0.0, frame / X.FRAMES)))
    return {n: (p[n][0], p[n][1], math.radians(p[n][2])) for n in MOVING}


def _channels(s):
    r, z, a = s
    return {("location", 0): r, ("location", 1): 0.0, ("location", 2): z, ("rotation_quaternion", 0): math.cos(a / 2),
            ("rotation_quaternion", 1): 0.0, ("rotation_quaternion", 2): math.sin(a / 2), ("rotation_quaternion", 3): 0.0}


def _actions():
    """One shared action per moving node: exact values and slopes every 5 % of the clip."""
    import bpy
    frames = [X.FRAMES * i / X.KEYS for i in range(X.KEYS + 1)]
    eps, h = 0.02, X.FRAMES / X.KEYS / 3
    acts, worst = {}, {}
    for n in MOVING:
        rows = []
        for f in frames:
            lo, hi = max(0.0, f - eps), min(float(X.FRAMES), f + eps)
            a, b = _channels(_state(lo)[n]), _channels(_state(hi)[n])
            rows.append((f, _channels(_state(f)[n]), {k: (b[k] - a[k]) / (hi - lo) for k in a}))
        act = bpy.data.actions.new(f"ALR_{n}")
        for path, idx in rows[0][1]:
            fc = act.fcurves.new(path, index=idx)
            fc.keyframe_points.add(len(rows))
            for kp, (f, c, d) in zip(fc.keyframe_points, rows):
                v, s = c[path, idx], d[path, idx]
                kp.co = (f, v)
                kp.interpolation, kp.handle_left_type, kp.handle_right_type = "BEZIER", "FREE", "FREE"
                kp.handle_left, kp.handle_right = (f - h, v - h * s), (f + h, v + h * s)
        acts[n] = act
        err = 0.0
        for i in range(X.FRAMES * 4 + 1):
            f = i / 4
            j = min(X.KEYS - 1, int(f / (3 * h)))
            (f0, c0, d0), (_, c1, d1) = rows[j], rows[j + 1]
            u = (f - f0) / (3 * h)
            w = (2 * u ** 3 - 3 * u * u + 1, (u ** 3 - 2 * u * u + u) * 3 * h, 3 * u * u - 2 * u ** 3, (u ** 3 - u * u) * 3 * h)
            q = {k: w[0] * c0[k] + w[1] * d0[k] + w[2] * c1[k] + w[3] * d1[k] for k in c0}
            r, z, a = _state(f)[n]
            ga = 2 * math.atan2(q["rotation_quaternion", 2], q["rotation_quaternion", 0])
            err = max(err, math.hypot(q["location", 0] - r, q["location", 2] - z) + 0.5 * abs((ga - a + math.pi) % (2 * math.pi) - math.pi))
        worst[n] = round(err * 1000, 2)
    print("ANIM worst interpolation error, mm at 0.5 m arm:", worst)
    return acts


def _strip(ob, act):
    ad = ob.animation_data_create()
    tr = ad.nla_tracks.new()
    tr.name = "ALR_Deploy"
    tr.strips.new("ALR_Deploy", 0, act)
    ad.action = None


def stage_export():
    import addon_utils
    import bpy
    import collar
    import mounts
    from mathutils import Matrix, Quaternion
    src = {n: o.data for n, o in _open().items()}
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    from io_object_mu.export_mu import export_object
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    sc = bpy.context.scene
    sc.frame_start, sc.frame_end, sc.render.fps = 0, X.FRAMES, X.FPS
    sc.frame_set(0)
    coll = bpy.data.collections.new("KSP_Export")
    sc.collection.children.link(coll)
    mat, one = _material(), Matrix.Identity(4)
    down = Matrix.Translation((0, 0, -X.Z_MID))
    rot = lambda a: down @ Matrix.Rotation(math.radians(a), 4, "Z")      # noqa: E731
    root = _empty("ALR37_Root", coll)
    model = _empty("ALR37_Model", coll, root)
    root.muproperties.modelType = sc.musceneprops.modelType = "PART"

    def node(name, mesh, parent):
        o = bpy.data.objects.new(name, mesh)
        o.rotation_mode = "QUATERNION"
        coll.objects.link(o)
        o.parent = parent
        return o
    aft = node("AftBulkhead", _join("AftBulkhead", [(src[f"b_{n}"], down @ m) for n, m in mounts.assemble("aft")], mat, True), model)
    for n in K.LEG_LAYOUTS:
        parts = [(src[f"shell_{n}"], down), (src[f"collar_{n}"], down)] + [(src["h_top"], rot(90 * i)) for i in range(4)]
        parts += [(src["h_rib"], rot(a - 45)) for a in collar.rib_angles(n)]
        node(f"TankShell_{n}x", _join(f"TankShell_{n}x", parts, mat), model)
    for n in X.MOUNTS:
        node(f"MountPlate_{n}", _join(f"MountPlate_{n}", [(src[f"b_{p}"], down @ m) for p, m in mounts.assemble(n)], mat, True), model)
    for o in [aft] + [bpy.data.objects[f"MountPlate_{n}"] for n in X.MOUNTS]:
        print("DOWN", o.name, mounts.assert_down(o.data, o.name), "bottom faces, all -Z")

    ap = 1.862                                              # 12-gon just inside the skin; the engine recess stays open
    for i in range(12):
        a = 30 * i
        c = (ap - 0.06) * math.cos(math.radians(a)), (ap - 0.06) * math.sin(math.radians(a)), 0.0
        _box(f"COL_Tank_{i:02d}", coll, aft, c, (0.12, 2 * ap * math.tan(math.pi / 12), K.H_TANK - 0.01), yaw=a)
    _box("COL_Top", coll, aft, (0, 0, X.Z_MID - 0.035), (2.60, 2.60, 0.06))
    _box("COL_Aft", coll, aft, (0, 0, K.Z_BULKHEAD + 0.045 - X.Z_MID), (2.45, 2.45, 0.06))

    meshes = {n: _join(n, [(src[p], one) for p in ps], mat) for n, ps in X.NODES.items()}
    acts, st0 = _actions(), _state(0)
    for az in K.AZIMUTHS:
        leg = _empty(f"Leg_{az:03d}", coll, model)
        leg.location = (0, 0, -X.Z_MID)
        leg.rotation_quaternion = Quaternion((0, 0, 1), math.radians(az))
        for n, me in meshes.items():
            o = node(n, me, leg)
            if n not in MOVING:
                continue
            r, z, a = st0[n]
            o.location, o.rotation_quaternion = (r, 0, z), (math.cos(a / 2), 0, math.sin(a / 2), 0)
            _strip(o, acts[n])
            if n == "PrimaryLeg":                           # two boxes follow the taper
                for tag, s0, s1 in (("Root", 0.05, 1.45), ("Tip", 1.45, 2.90)):
                    m = (s0 + s1) / 2
                    xi = K.beam_inner_x(m)
                    _box(f"COL_Beam{tag}", coll, o, ((xi + K.X_OUT) / 2, 0, m), (K.X_OUT - xi, K.beam_width(m), s1 - s0))
            elif n == "Footpad":                            # bottom face is the ground plane
                _box("COL_Sole", coll, o, (0, 0, -K.H_ANKLE + 0.03), (2 * K.FOOT_FLAT + 0.20, K.PAD_WID - 0.02, 0.06))
    anchor = bpy.data.actions.new("ALR_anchor")             # keeps the clip on ALR37_Model
    for i in range(3):
        fc = anchor.fcurves.new("scale", index=i)
        fc.keyframe_points.add(2)
        for kp, f in zip(fc.keyframe_points, (0, X.FRAMES)):
            kp.co, kp.interpolation = (f, 1.0), "LINEAR"
        fc.update()
    _strip(model, anchor)
    bpy.context.view_layer.update()
    path = X.STAGE / "oops-alr-375.mu"
    mu = export_object(root, str(path))
    print("EXPORT messages:", [m for _, m in getattr(mu, "messages", ())][:6])
    mu.write(str(path))
    tris = {o.name: len(o.data.polygons) for o in coll.all_objects if o.type == "MESH"}
    leg = sum(len(m.polygons) for m in meshes.values())
    active = {n: tris["AftBulkhead"] + tris["TankShell_4x"] + tris[f"MountPlate_{n}"] + 4 * leg for n in X.MOUNTS}
    six = tris["AftBulkhead"] + tris["TankShell_6x"] + tris["MountPlate_7x"] + 6 * leg
    print("MU", path.stat().st_size, "bytes", round(path.stat().st_size / 1048576, 2), "MiB; total tris", sum(tris.values()), "leg", leg,
          "active 4-leg by mount", active, "worst case 6-leg 7x", six)
    bay = {n: tris["AftBulkhead"] + tris[f"MountPlate_{n}"] for n in X.MOUNTS}
    print("MU aft bay tris (bulkhead + mount)", bay)
    assert max(bay.values()) <= 4000 and max(active.values()) <= 18500 and path.stat().st_size <= 4.5e6


# ================================================================== .cfg
def _block(name, lines, depth):
    t = "\t" * depth
    return [f"{t}{name}", t + "{", *(f"{t}\t{q}" if not q.startswith("\t") else q for q in lines), t + "}"]


def write_cfg():
    y_eng = K.Z_ENGINE - X.Z_MID
    ids = {m: [f"eng{m[0]}{c}" for c in "abcdefg"[:int(m[0])]] for m in X.MOUNTS}      # B9PartSwitch: no underscores
    nodes = [f"node_stack_top = 0.0, {X.Z_MID:.3f}, 0.0, 0.0, 1.0, 0.0, 3", f"node_stack_bottom = 0.0, -{X.Z_MID:.3f}, 0.0, 0.0, -1.0, 0.0, 3"]
    for m in X.MOUNTS:
        for nid, (x, y) in zip(ids[m], K.ENGINE_MOUNTS[m]["nodes"]):
            ux, _, uz = K.blender_to_unity((x, y, 0.0))
            nodes.append(f"node_stack_{nid} = {round(ux, 4) + 0.0:.4f}, {y_eng:.4f}, {round(uz, 4) + 0.0:.4f}, 0.0, -1.0, 0.0, {K.NODE_SIZE[m]}")

    def switch(mid, one, many, subs, extra=()):
        body = ["name = ModuleB9PartSwitch", f"moduleID = {mid}", f"switcherDescription = {one}", f"switcherDescriptionPlural = {many}",
                "affectDragCubes = false", *extra]
        for s in subs:
            body += _block("SUBTYPE", s, 2)
        return _block("MODULE", body, 1)

    def legs(n, extra):
        return [f"name = {n}Leg", f"title = {n} Legs", *extra, f"transform = TankShell_{n}x", *(f"transform = Leg_{a:03d}" for a in K.LEG_LAYOUTS[n])]
    dflt = "defaultSubtypePriority = 1"
    leg = switch("legCount", "Leg Count", "Leg Counts", [
        legs(4, [dflt, "addedMass = 0.0", "addedCost = 0"]), legs(3, ["addedMass = -0.30", "addedCost = -900"]),
        legs(6, ["addedMass = 0.60", "addedCost = 1800"])])
    fuel = switch("fuelType", "Propellant", "Propellants", [
        ["name = LFO", "title = Liquid Fuel + Oxidizer", "tankType = LFO", dflt], ["name = LiquidFuel", "title = Liquid Fuel", "tankType = LiquidFuel"],
        ["name = MonoPropellant", "title = Monopropellant", "tankType = MonoPropellant"],
        ["name = Structural", "title = Structural (empty)", "tankType = Structural"]], ["baseVolume = 4000"])
    sym = {"1x": 0, "3x": 2, "4x": 3, "5x": 3, "7x": 5}
    mount = switch("engineMount", "Engine Mount", "Engine Mounts", [
        [f"name = {m}", f"title = {m} Engine Mount", *([dflt] if m == "1x" else []), f"transform = MountPlate_{m}",
         *(f"node = {nid}" for nid in ids[m]), f"stackSymmetry = {sym[m]}"] for m in X.MOUNTS])
    look = [("RestockWhite", "ReStock White", "#c0c1bf", "#5a5e64"), ("SlateGunmetal", "Slate Gunmetal", "#6b6d70", "#90938f"),
            ("MatteThermal", "Matte Thermal", "#333538", "#707276"), ("SatinTitanium", "Satin Titanium", "#9c9c9d", "#4b4d51")]
    fin = switch("finish", "Finish", "Finishes", [
        [f"name = {n}", f"title = {t}", *([dflt] if i == 0 else []), f"primaryColor = {a}", f"secondaryColor = {b}",
         *_block("TEXTURE", [f"texture = {X.URL}/{X.STEMS[i]}", f"currentTexture = {X.STEMS[0]}", "baseTransform = ALR37_Model",
                             "shaderProperty = _MainTex"], 3)] for i, (n, t, a, b) in enumerate(look)])
    anim = _block("MODULE", ["name = ModuleAnimateGeneric", "animationName = ALR_Deploy", "startEventGUIName = Retract Legs",
                             "endEventGUIName = Deploy Legs", "actionGUIName = Toggle Landing Legs", "defaultActionGroup = Gear",
                             "allowManualControl = true", "allowAnimationWhileShielded = false", "allowDeployLimit = true",
                             "revClampDirection = false", "revClampSpeed = true", "revClampPercent = true"], 1)
    d = K.footprint_diameter()
    head = ["name = oops-alr-375", "module = Part", "author = OOPS Aerospace", ""]
    out = ["PART", "{", *(f"\t{q}" if q else "" for q in head), *_block("MODEL", [f"model = {X.URL}/oops-alr-375"], 1), "",
           "\trescaleFactor = 1", "", *(f"\t{q}" for q in nodes), "", *(f"\t{q}" for q in (
               "TechRequired = heavyLanding", "entryCost = 28000", "cost = 7800", "category = Ground", "subcategory = 0",
               "title = ALR-37 'Intrepid' Integrated Landing Tank (3.75m)", "manufacturer = OOPS Aerospace",
               "description = A 3.75 m aft booster tank on four box-beam legs. Two-stage hydraulic pushers fold them flat against the hull, "
               f"skid-shoes and all. Deployed, it stands on a {d:.1f} m footprint and keeps {K.nozzle_ground_clearance() * 100:.0f} cm of air under a five-Vector cluster. "
               "Switchable leg count, propellant, engine mount and finish.", "", "attachRules = 1,0,1,1,0", "mass = 3.00", "dragModelType = default",
               "maximum_drag = 0.2", "minimum_drag = 0.2", "angularDrag = 2", "crashTolerance = 15", "breakingForce = 500", "breakingTorque = 500",
               "maxTemp = 2000", "fuelCrossFeed = True", "bulkheadProfiles = size3",
               "tags = alr intrepid oops land lander landing leg legs gear tank fuel lfo mono structural engine mount cluster booster 3.75m size3")),
           "", *anim, "", *leg, "", *fuel, "", *mount, "", *fin, "", *_block("VABORGANIZER", ["organizerSubcategory = legs"], 1), "}"]
    path = X.STAGE / "oops-alr-375.cfg"
    path.write_text("\n".join(q.rstrip() for q in out) + "\n")
    print("CFG", path, len(out), "lines, braces", sum(q.count("{") for q in out), sum(q.count("}") for q in out))
