"""ALR-06 Phase 3: UV pack, Cycles bakes, textures, .mu/.cfg export, binary gate, QA sheets.

Blender steps: blender -t 3 --background --python-exit-code 1 --python phase3.py -- STEP
  STEP = pack | masks | normal | finish:<slate|white|thermal|titanium> | textures | export | uvsheet
Plain Python:  .venv/bin/python phase3.py gate
Writes only to alr06/ and the seven ALR-06 files in alr_v2/export.
"""

from __future__ import annotations

import importlib.util
import json
import math
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[3]))

import kinematics as K  # noqa: E402

OUT, WORK = HERE / "out", HERE / "out" / "_work"
EXPORT = HERE.parent / "export" / "GameData" / "OOPS_Parts" / "Parts" / "ALR"
MU, CFG = EXPORT / "oops-alr-0625.mu", EXPORT / "oops-alr-0625.cfg"
STATS = HERE / "textures" / "phase3_stats.json"
KEYS = {"slate": "slate_gunmetal", "white": "restock_white", "thermal": "matte_thermal", "titanium": "satin_titanium"}
CLIP, SECONDS, NKEY, FPS, STEP = "ALR_Deploy", 2.8, 21, 50, 7  # 20 intervals x 7 frames at 50 fps
COVERAGE = 0.78


def say(msg):
    sys.stdout.write(str(msg) + "\n")
    sys.stdout.flush()


def diff_png(finish):
    return EXPORT / f"alr06_{KEYS[finish]}_DIFF.png"


NRM_PNG = EXPORT / "alr06_NRM.png"


def write_png(path, arr):
    """8-bit RGB/RGBA PNG from a top-down uint8 array, with per-row up-filtering."""
    import numpy as np

    h, w, ch = arr.shape
    up = arr.astype(np.int16)
    up[1:] -= arr[:-1]
    rows = np.concatenate([np.full((h, 1), 2, np.uint8), (up & 255).astype(np.uint8).reshape(h, -1)], axis=1)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    head = struct.pack(">IIBBBBB", w, h, 8, 6 if ch == 4 else 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows.tobytes(), 7)) + chunk(b"IEND", b""))


# --- bakes -----------------------------------------------------------------------------------
def bake_scene(shader):
    import bpy

    import builder as B
    import uv_atlas as U

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.render.threads_mode, sc.render.threads = "FIXED", 3
    sc.cycles.device, sc.cycles.use_denoising, sc.cycles.max_bounces = "CPU", False, 0
    sc.render.bake.margin = 0
    sc.render.bake.use_clear = False
    obs = {g: B.add_object(g, me) for g, me in U.meshes(U.load(), shader).items()}
    for ob in obs.values():
        ob.modifiers.clear()
    # neutral hull behind the lugs so their pads bake a grounded contact shade
    r, top = K.R_TANK, 0.30
    hull = B.lathe([(0, 0), (r, 0), (r, top), (0, top)], 128)
    obs["_hull"] = B.add_object("_hull", B.mesh_from("_hull", [("tank", *hull)]))
    return obs


def float_image(name, data=None):
    import bpy

    import uv_atlas as U

    img = bpy.data.images.new(name, U.SIZE, U.SIZE, alpha=True, float_buffer=True, is_data=True)
    img.generated_color = (0, 0, 0, 0)
    if data is not None:
        img.pixels.foreach_set(data.astype("float32").ravel())
        img.update()
    return img


def run_bake(obs, kind, samples, name):
    """Bake every group into one float image; returns (H, W, 4), row 0 = bottom."""
    import bpy
    import numpy as np

    img = float_image(name)
    bpy.context.scene.cycles.samples = samples
    for mat in {m for ob in obs.values() for m in ob.data.materials}:
        node = mat.node_tree.nodes.new("ShaderNodeTexImage")
        node.image = img
        mat.node_tree.nodes.active = node
    for g, ob in obs.items():
        if g == "_hull":
            continue
        for other_name, other in obs.items():
            other.hide_render = not (other is ob or (other_name == "_hull" and g == "Lugs"))
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        extra = {"normal_space": "TANGENT"} if kind == "NORMAL" else {}
        bpy.ops.object.bake(type=kind, margin=0, use_clear=False, **extra)
    buf = np.empty(img.size[0] * img.size[1] * 4, np.float32)
    img.pixels.foreach_get(buf)
    return buf.reshape(img.size[1], img.size[0], 4)  # alpha 0 = never baked


def grow(arr, held, steps):
    """Dilate ``arr`` outward from the ``held`` pixels by averaging filled neighbours."""
    import numpy as np

    arr, held = arr.copy(), held.copy()
    for _ in range(steps):
        total, count = np.zeros_like(arr), np.zeros(held.shape, np.float32)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            h = np.roll(held, (dy, dx), (0, 1))
            total += np.roll(arr, (dy, dx), (0, 1)) * h[..., None]
            count += h
        new = ~held & (count > 0)
        if not new.any():
            break
        arr[new] = total[new] / count[new][:, None]
        held |= new
    return arr, held


def bake_masks():
    import numpy as np

    import materials_pbr as M

    mat = []
    obs = bake_scene(lambda role: mat[0] if mat else mat.append(M.mask_material()) or mat[0])
    raw = run_bake(obs, "EMIT", 40, "masks")
    raw, _ = grow(raw[..., :3], raw[..., 3] > 0.5, 4)
    soft = raw.copy()  # 3x3 average takes the last ray noise off without crossing the 10 px gutters
    for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
        soft += np.roll(raw, (dy, dx), (0, 1))
    np.save(WORK / "masks.npy", (soft / 9).astype(np.float16))


def baked_materials(finish):
    import numpy as np

    import materials_pbr as M

    held = []

    def shader(role):
        if not held:
            path = WORK / "masks.npy"
            rgb = np.load(path).astype(np.float32) if path.exists() else np.ones((2048, 2048, 3), np.float32)
            held.append(float_image("mask_input", np.dstack([rgb, np.ones(rgb.shape[:2], np.float32)])))
        return M.build(finish, role, held[0])

    return shader


def bake_normal():
    import numpy as np

    obs = bake_scene(baked_materials("slate"))
    np.save(WORK / "normal.npy", run_bake(obs, "NORMAL", 36, "normal").astype(np.float16))


def bake_finish(finish):
    import numpy as np

    obs = bake_scene(baked_materials(finish))
    for label in ("RGB", "SMOOTH"):
        for mat in {m for g, ob in obs.items() if g != "_hull" for m in ob.data.materials}:
            nt = mat.node_tree
            nt.links.new(nt.nodes[label].outputs[0], nt.nodes["Material Output"].inputs["Surface"])
        np.save(WORK / f"{finish}_{label}.npy", run_bake(obs, "EMIT", 10, label)[..., :3].astype(np.float16))


# --- textures ----------------------------------------------------------------------------------
REGIONS = {
    "tubes+sleeves": ("tube", "sleeve"),
    "lug pads": ("pad",),
    "lug clevises": ("clevis_lug", "clevis_head"),
    "rods": ("rod",),
    "accents": ("accent",),
    "ankle fork": ("fork",),
    "dish": ("dish",),
    "sole": ("sole",),
}


def textures():
    import bpy
    import numpy as np

    import builder as B
    import uv_atlas as U

    bpy.ops.wm.read_factory_settings(use_empty=True)
    meshes = list(U.meshes(U.load(), B.material).values())
    layout = U.report(meshes)
    role, _, over, names = U.raster(meshes)
    n = np.load(WORK / "normal.npy").astype(np.float32)
    held = (n[..., 3] > 0.5) & n[..., :3].any(2)  # pixels Cycles really wrote
    masks = np.load(WORK / "masks.npy").astype(np.float32)
    stats = {"layout": layout, "finishes": {}}
    # keep region stats off the anti-aliased island rims
    # ... and off buried or crevice pixels: these are the open, visible faces
    core = held & (masks[..., 0] > 0.93) & (masks[..., 1] < 0.05)
    for ax, d in ((0, 1), (0, -1), (1, 1), (1, -1)):
        core &= np.roll(role, d, ax) == role

    def pct(v):
        return [int(round(x)) for x in np.percentile(v, (50, 10, 90))]

    for finish in KEYS:
        rgb = np.load(WORK / f"{finish}_RGB.npy").astype(np.float32)
        smooth = np.load(WORK / f"{finish}_SMOOTH.npy").astype(np.float32)[..., :1]
        rgb = np.where(rgb <= 0.0031308, rgb * 12.92, 1.055 * np.maximum(rgb, 1e-8) ** (1 / 2.4) - 0.055)
        img, filled = grow(np.dstack([rgb, smooth]), held, 40)
        img[~filled] = np.median(img[held], axis=0)
        u8 = np.clip(np.round(img * 255), 0, 255).astype(np.uint8)
        write_png(diff_png(finish), u8[::-1])
        table = {}
        for region, roles in REGIONS.items():
            sel = core & np.isin(role, [names.index(r) + 1 for r in roles])
            px = u8[sel]
            table[region] = {"rgb": [pct(px[:, c]) for c in range(3)], "smooth": pct(px[:, 3])}
        stats["finishes"][finish] = table
    n = n[..., :3] * 2 - 1
    n, filled = grow(n, held, 40)
    n[~filled] = (0, 0, 1)
    n[..., 2] = np.maximum(n[..., 2], 0.05)
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    u8 = np.clip(np.round((n * 0.5 + 0.5) * 255), 0, 255).astype(np.uint8)
    write_png(NRM_PNG, u8[::-1])
    px = u8[held].astype(int)
    off = np.abs(px[:, :2] - 128).max(1)
    stats["normal"] = {
        "r_range": [int(px[:, 0].min()), int(px[:, 0].max())],
        "g_range": [int(px[:, 1].min()), int(px[:, 1].max())],
        "r_p1_p99": [int(v) for v in np.percentile(px[:, 0], (1, 99))],
        "g_p1_p99": [int(v) for v in np.percentile(px[:, 1], (1, 99))],
        "non_neutral_pct": round(100 * float((off > 3).mean()), 2),
        "gutter": [int(v) for v in u8[~filled][0]] if (~filled).any() else [],
    }
    STATS.write_text(json.dumps(stats, indent=1))
    say(json.dumps(stats))


def uvsheet():
    """phase3_uv_maps.png: atlases, smoothness, normal, wireframe and measured stats."""
    import bpy
    import numpy as np

    import builder as B
    import materials_pbr as M
    import uv_atlas as U

    bpy.ops.wm.read_factory_settings(use_empty=True)
    stats, px = json.loads(STATS.read_text()), 384

    def shot(path):
        img = bpy.data.images.load(str(path))
        img.alpha_mode, img.colorspace_settings.name = "CHANNEL_PACKED", "Non-Color"
        a = np.empty(U.SIZE * U.SIZE * 4, np.float32)
        img.pixels.foreach_get(a)
        return a.reshape(U.SIZE, U.SIZE, 4)[::-1]

    def thumb(a, name):
        k = np.arange(px + 1) * a.shape[0] // px
        rows = np.add.reduceat(np.add.reduceat(a, k[:-1], 0), k[:-1], 1)
        n = np.diff(k)
        out = rows / (n[:, None] * n[None])[..., None]
        write_png(WORK / f"{name}.png", np.clip(out[..., :3] * 255 + 0.5, 0, 255).astype(np.uint8))

    for f in KEYS:
        a = shot(diff_png(f))
        thumb(a, f"uv_rgb_{f}")
        thumb(np.repeat(a[..., 3:], 3, 2), f"uv_a_{f}")
    thumb(shot(NRM_PNG), "uv_nrm")
    meshes = list(U.meshes(U.load(), B.material).values())
    role = U.raster(meshes)[0][::-1]
    wire = np.zeros((U.SIZE, U.SIZE, 3), np.float32) + (0.07, 0.08, 0.10)
    wire[role > 0] = (0.16, 0.22, 0.30)
    for me in meshes:
        uv = me.uv_layers["UVMap"].data
        for p in me.polygons:
            c = [np.array(uv[li].uv) * U.SIZE for li in p.loop_indices]
            for a, b in zip(c, c[1:] + c[:1], strict=True):
                t = np.linspace(0, 1, int(max(np.abs(b - a).max(), 1)) + 1)[:, None]
                xy = np.clip((a + (b - a) * t).astype(int), 1, U.SIZE - 2)
                for d in (-1, 0, 1):
                    wire[U.SIZE - 1 - xy[:, 1] + d, xy[:, 0]] = wire[U.SIZE - 1 - xy[:, 1], xy[:, 0] + d] = (0.62, 0.86, 1.0)
    thumb(wire, "uv_wire")

    panels, y1, y2 = [], 40, 40 + px
    for i, f in enumerate(KEYS):
        panels.append((f"uv_rgb_{f}", i * px, y1, M.LABELS[f].split("  ")[0] + "  RGB"))
        panels.append((f"uv_a_{f}", i * px, y2, M.LABELS[f].split("  ")[0] + "  SMOOTHNESS"))
    panels += [("uv_nrm", 4 * px, y1, "alr06_NRM  OpenGL +Y"), ("uv_wire", 4 * px, y2, "UV LAYOUT  135 ISLANDS")]
    lay, nrm = stats["layout"], stats["normal"]
    lines = [
        f"UV coverage {lay['coverage_pct']:.1f} %   overlap {lay['overlap_px']} px   min island gap {lay['min_gap_px']} px   "
        f"density px/mm: tube {lay['px_per_mm']['tube']}  bolts {lay['px_per_mm']['bolt']}  pins {lay['px_per_mm']['pin']}  dish {lay['px_per_mm']['dish']}",
        f"Normal map R {nrm['r_range'][0]}-{nrm['r_range'][1]}  G {nrm['g_range'][0]}-{nrm['g_range'][1]}  "
        f"p1-p99 R {nrm['r_p1_p99'][0]}-{nrm['r_p1_p99'][1]}  G {nrm['g_p1_p99'][0]}-{nrm['g_p1_p99'][1]}  non-neutral {nrm['non_neutral_pct']} %",
        "",
        "Open faces: median RGB [R p10-p90]  A = smoothness median [p10-p90]",
        "",
    ]
    cols = ("tubes+sleeves", "lug pads", "lug clevises", "rods", "ankle fork", "dish", "sole")
    lines.append(" " * 11 + "".join(f"{c:<37}" for c in cols))
    for f, table in stats["finishes"].items():
        cells = []
        for c in cols:
            rgb, s = table[c]["rgb"], table[c]["smooth"]
            cells.append(f"{rgb[0][0]} {rgb[1][0]} {rgb[2][0]} [{rgb[0][1]}-{rgb[0][2]}] A{s[0]} [{s[1]}-{s[2]}]")
        lines.append(f"{f:<11}" + "".join(f"{c:<37}" for c in cells))
    B.FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
    extra = [B.text(ln, 14, y2 + px + 22 + 21 * i, 11, "0xd6dde6") for i, ln in enumerate(lines) if ln]
    title = "ALR-06  PHASE 3  2048 px ATLASES  |  baked _DIFF, smoothness alpha, normal map and UV layout"
    B.sheet(OUT / "phase3_uv_maps.png", (1920, 1080), title, panels, extra)


# --- export ------------------------------------------------------------------------------------
UNDER_TUBE = {"InnerPiston"}
CHANNELS = {
    "UpperTube": "r", "InnerPiston": "l", "AnkleGimbal": "lr",
    "BraceSleeve_L": "r", "BraceRod_L": "lr", "BraceSleeve_R": "r", "BraceRod_R": "lr",
}  # fmt: skip


def leg_locals(anim_t):
    """{node: (location, quaternion wxyz)} in each node's parent frame at clip time 0..1."""
    u = 1.0 - min(1.0, max(0.0, anim_t))
    out = {g: (o, q) for g, (o, _, q) in K.pose(u).items() if g in CHANNELS}
    out["InnerPiston"] = ((0.0, 0.0, K.leg_length(u)), (1.0, 0.0, 0.0, 0.0))
    # the pad's 90..360 deg roll ends on w = -1: flip the whole track so the rest pose is identity
    o, q = out["AnkleGimbal"]
    out["AnkleGimbal"] = (o, tuple(-c for c in q))
    return out


def tracks():
    """Per node and key: values and exact solver slopes (per second), one quaternion hemisphere."""
    eps, out, last = 4e-4, {n: [] for n in CHANNELS}, {}

    def near(q, ref):
        return q if sum(a * b for a, b in zip(q, ref, strict=True)) >= 0 else tuple(-c for c in q)

    for k in range(NKEY):
        t = k / (NKEY - 1)
        a, b = max(0.0, t - eps), min(1.0, t + eps)
        at, lo, hi = leg_locals(t), leg_locals(a), leg_locals(b)
        for n in CHANNELS:
            q = near(at[n][1], last.get(n, at[n][1]))
            last[n] = q
            dt = (b - a) * SECONDS
            dl = tuple((y - x) / dt for x, y in zip(lo[n][0], hi[n][0], strict=True))
            dq = tuple((y - x) / dt for x, y in zip(near(lo[n][1], q), near(hi[n][1], q), strict=True))
            out[n].append({"l": (at[n][0], dl), "r": (q, dq)})
    return out


def animate(ob, name, track):
    import bpy

    ad = ob.animation_data_create()
    act = bpy.data.actions.new(f"{CLIP}_{ob.name}")
    for ch in CHANNELS[name]:
        path, n = {"l": ("location", 3), "r": ("rotation_quaternion", 4)}[ch]
        for i in range(n):
            fc = act.fcurves.new(path, index=i)
            fc.keyframe_points.add(NKEY)
            for k, kp in enumerate(fc.keyframe_points):
                v, d = track[k][ch][0][i], track[k][ch][1][i]
                x, h = 1 + k * STEP, STEP / 3
                kp.handle_left_type = kp.handle_right_type = "FREE"
                kp.co = (x, v)
                kp.handle_left, kp.handle_right = (x - h, v - d * h / FPS), (x + h, v + d * h / FPS)
    tr = ad.nla_tracks.new()
    tr.name = CLIP
    tr.strips.new(CLIP, 1, act).name = CLIP
    ad.action = None


def ksp_material():
    import bpy

    m = bpy.data.materials.new("ALR06_Mat")
    m.use_nodes = False
    mp = m.mumatprop
    mp.name, mp.shaderName = "ALR06_Mat", "KSP/Bumped Specular"
    for n, v in (("_Color", (1.0, 1.0, 1.0, 1.0)), ("_SpecColor", (0.5, 0.5, 0.5, 1.0))):
        c = mp.color.properties.add()
        c.name, c.value = n, v
    for n, v in (("_Shininess", 0.10), ("_Opacity", 1.0)):
        f = mp.float3.properties.add()
        f.name, f.value = n, v
    for n, tex, is_normal in (("_MainTex", "alr06_slate_gunmetal_DIFF", False), ("_BumpMap", "alr06_NRM", True)):
        t_ = mp.texture.properties.add()
        t_.name, t_.tex, t_.type, t_.scale, t_.offset = n, tex, is_normal, (1.0, 1.0), (0.0, 0.0)
    return m


SOLE_SIDE, SOLE_THICK = 0.092, 0.012


def export():
    import addon_utils
    import bpy

    import builder as B
    import part_cfg
    import uv_atlas as U

    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("io_object_mu")
    from io_object_mu.export_mu import export_object

    sc = bpy.context.scene
    sc.render.fps, sc.frame_start, sc.frame_end = FPS, 1, 1 + (NKEY - 1) * STEP
    sc.frame_set(1)
    src, mat = U.meshes(U.load(), B.material), ksp_material()
    for me in src.values():
        me.materials.clear()
        me.materials.append(mat)
        me.polygons.foreach_set("material_index", [0] * len(me.polygons))
        me.update()

    def node(name, parent=None, me=None, loc=(0, 0, 0), quat=(1, 0, 0, 0)):
        ob = bpy.data.objects.new(name, me)
        sc.collection.objects.link(ob)
        ob.parent, ob.rotation_mode = parent, "QUATERNION"
        ob.location, ob.rotation_quaternion = loc, quat
        return ob

    def collider(name, parent, kind, loc, quat=(1, 0, 0, 0), **props):
        c = node(name, parent, loc=loc, quat=quat).muproperties
        c.collider, c.isTrigger, c.separate, c.center = kind, False, True, (0.0, 0.0, 0.0)
        for k, v in props.items():
            setattr(c, k, v)

    def yaw(deg):
        a = math.radians(deg) / 2
        return (math.cos(a), 0.0, 0.0, math.sin(a))

    root = node("ALR06_Root")
    root.muproperties.modelType = sc.musceneprops.modelType = "PART"
    model = node("ALR06_Model", root)
    keyed = tracks()
    for az in K.LEG_AZIMUTHS:
        leg = node(f"Leg_{az:03d}", model, quat=yaw(az))
        lugs = node("Lugs", leg, src["Lugs"])
        collider("COL_MainLug", lugs, "MU_COL_BOX", (K.R_TANK + 0.0275, 0, 0.0335), size=(0.053, 0.074, 0.061))
        for tag, side in (("L", 1), ("R", -1)):
            a, r = math.radians(side * K.PHI_B_DEG), K.R_TANK + 0.0205
            at = (r * math.cos(a), r * math.sin(a), 0.026)
            collider(f"COL_BraceLug_{tag}", lugs, "MU_COL_BOX", at, yaw(side * K.PHI_B_DEG), size=(0.039, 0.057, 0.046))
        made = {}
        for name in CHANNELS:
            first = keyed[name][0]
            made[name] = node(name, made["UpperTube"] if name in UNDER_TUBE else leg, src[name], first["l"][0], first["r"][0])
            animate(made[name], name, keyed[name])
        length = K.TUBE_END - K.TUBE_START
        mid = (0, 0, K.TUBE_START + length / 2)
        collider("COL_Tube", made["UpperTube"], "MU_COL_CAPSULE", mid, radius=K.TUBE_STEP_R, height=length, direction="MU_Z")
        at = (0, 0, -K.PAD_DROP + SOLE_THICK / 2)
        collider("COL_Sole", made["AnkleGimbal"], "MU_COL_BOX", at, size=(SOLE_SIDE, SOLE_SIDE, SOLE_THICK))
    bpy.context.view_layer.update()
    bpy.context.view_layer.objects.active = root
    EXPORT.mkdir(parents=True, exist_ok=True)
    mu = export_object(root, str(MU))
    msgs = [m for _, m in getattr(mu, "messages", ()) if "suggest buffer empty" not in m]
    assert not msgs, msgs
    mu.write(str(MU))
    CFG.write_text(part_cfg.render(), encoding="utf-8")
    say(f"exported {MU.name} {MU.stat().st_size / 1e6:.2f} MB")


# --- binary gate (plain Python) --------------------------------------------------------------------
def raw_mu():
    """Second reader (the add-on's own): materials, textures and colliders."""
    src = Path.home() / ".config/blender/4.2/scripts/addons/io_object_mu/mu.py"
    spec = importlib.util.spec_from_file_location("raw_mu", src)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["raw_mu"] = mod
    spec.loader.exec_module(mod)
    return mod.Mu().read(str(MU))


def gate():
    from tools.mu_parser import _eval_curve, mat4_from_trs, mat4_mul, parse_mu_file

    fails, rep = [], {"mu_mb": round(MU.stat().st_size / 1e6, 3)}

    def need(ok, what):
        say(f"[{'PASS' if ok else 'FAIL'}] {what}")
        if not ok:
            fails.append(what)

    model, nodes = parse_mu_file(MU), []

    def walk(nd, path):
        nodes.append((path, nd))
        for ch in nd.children:
            walk(ch, f"{path}/{ch.name}")

    walk(model.root, model.root.name)
    base = "ALR06_Root/ALR06_Model"
    legs = [n.name for p, n in nodes if p.count("/") == 2]
    need(legs == [f"Leg_{a:03d}" for a in K.LEG_AZIMUTHS], f"8 leg roots under {base}")
    drawn = [(p, n) for p, n in nodes if n.mesh is not None and n.has_renderer]
    tris = {p: sum(len(s) for s in n.mesh.submeshes) // 3 for p, n in drawn}
    per = sum(t for p, t in tris.items() if "/Leg_000/" in p)
    verts = sum(len(n.mesh.verts) // 3 for _, n in drawn)
    need(per == 3388 and sum(tris.values()) == 8 * per, f"{per} tris/leg, {3 * per} / {4 * per} active in 3 / 4-leg, {verts} verts total")
    need(rep["mu_mb"] <= 4.5, f".mu size {rep['mu_mb']} MB <= 4.5")

    raw = raw_mu()
    mat = raw.materials[0]
    tex = {k: raw.textures[t.index] for k, t in mat.textureProperties.items()}
    need(len(raw.materials) == 1 and mat.shaderName == "KSP/Bumped Specular", f"one material, shader {mat.shaderName}")
    spec, col = mat.colorProperties["_SpecColor"], mat.colorProperties["_Color"]
    shin = mat.floatProperties3["_Shininess"]
    need(max(abs(a - b) for a, b in zip(spec, (0.5, 0.5, 0.5, 1), strict=True)) < 1e-6 and tuple(col) == (1, 1, 1, 1), "_Color white, _SpecColor 0.5")
    need(0.08 <= shin <= 0.12, f"_Shininess {shin:.3f}")
    stems = {k: (t.name.rsplit(".", 1)[0], t.type) for k, t in tex.items()}
    need(stems == {"_MainTex": ("alr06_slate_gunmetal_DIFF", 0), "_BumpMap": ("alr06_NRM", 1)}, f"textures {stems}")

    kinds, bore, sole = {}, 9.0, []

    def boxes(o, inside):
        nonlocal bore
        c = getattr(o, "collider", None)
        if c is not None:
            kind = type(c).__name__.removeprefix("MuCollider")
            kinds[kind] = kinds.get(kind, 0) + 1
            need(inside, "collider outside a leg root") if not inside else None
            if kind == "Capsule":
                sole.append(c.direction == 1)
            elif "Lug" in o.transform.name:
                x, y = o.transform.localPosition[:2]
                bore = min(bore, math.hypot(x, y) - c.size[0] / 2)
            else:
                sole.append(abs(o.transform.localPosition[2] - c.size[2] / 2 + K.PAD_DROP) < 1e-6)
        for ch in o.children:
            boxes(ch, inside or o.transform.name.startswith("Leg_"))

    boxes(raw.obj, False)
    need(kinds == {"Box": 32, "Capsule": 8}, f"rigid primitive colliders only {kinds}")
    need(all(sole) and len(sole) == 16, "capsules on Unity Y, sole boxes flush with the contact plane")
    need(bore >= K.R_TANK, f"engine bore clear: innermost collider face at r = {bore * 1000:.1f} mm")

    clips = [(p, c) for p, n in nodes for a in n.animations for c in a.clips]
    need(len(clips) == 1 and clips[0][0] == base and clips[0][1].name == CLIP, f"clip {CLIP} hosted on ALR06_Model")
    curves = {(c.path, c.prop): c for c in clips[0][1].curves}
    span = all(len(c.keys) == NKEY and abs(c.keys[-1].time - SECONDS) < 1e-4 for c in curves.values())
    need(span, f"{len(curves)} curves, {NKEY} keys each over {SECONDS} s")
    dots = [
        sum(c.keys[i].value * c.keys[i - 1].value for c in q)
        for path in {p for p, _ in curves}
        for q in [[curves.get((path, f"m_LocalRotation.{a}")) for a in "xyzw"]]
        if q[0]
        for i in range(1, NKEY)
    ]
    need(min(dots) > 0.9, f"quaternion hemisphere: min dot {min(dots):.4f}")

    tree = {p[len(base) + 1 :]: n for p, n in nodes if p.startswith(base + "/")}

    def world(path, t):
        n = tree[path]
        pos, rot = list(n.local_pos), list(n.local_rot)
        for vec, prop, ax in ((pos, "m_LocalPosition", "xyz"), (rot, "m_LocalRotation", "xyzw")):
            for i, a in enumerate(ax):
                c = curves.get((path, f"{prop}.{a}"))
                if c:
                    vec[i] = _eval_curve(c, t)
        ln = math.sqrt(sum(v * v for v in rot))
        m = mat4_from_trs(tuple(pos), tuple(v / ln for v in rot), tuple(n.local_scale))
        up = path.rpartition("/")[0]
        return mat4_mul(world(up, t), m) if up else m

    def low(t):
        y = 9.0
        for p, n in tree.items():
            if n.mesh is not None and n.has_renderer:
                w, v = world(p, t), n.mesh.verts
                y = min(y, min(w[1][0] * v[i] + w[1][1] * v[i + 1] + w[1][2] * v[i + 2] + w[1][3] for i in range(0, len(v), 3)))
        return y

    at = [low(0.0), low(0.3 * SECONDS), low(SECONDS)]
    need(abs(at[0] - K.sole_z(1.0)) < 2e-4, f"rest pose deployed 46 deg: lowest point y = {at[0]:.4f}")
    need(abs(at[1] - K.sole_z(0.7)) < 2e-4, f"clip 0.30 wide 60 deg: lowest point y = {at[1]:.4f}")
    need(at[2] >= 0.0, f"clip 1.00 stowed: lowest point y = {at[2]:.4f}")
    tilt = ankle = brace = drift = 0.0
    for i in range(281):
        t = SECONDS * i / 280
        tube, rod, pad = (world(f"Leg_060/{n}", t) for n in ("UpperTube", "UpperTube/InnerPiston", "AnkleGimbal"))
        if i <= 84:
            tilt = max(tilt, math.degrees(math.acos(min(1.0, pad[1][1]))))
        ankle = max(ankle, math.dist([rod[r][3] for r in range(3)], [pad[r][3] for r in range(3)]))
        p = K.to_unity(K.place(K.ankle(1 - i / 280), 60))
        drift = max(drift, math.dist([rod[r][3] for r in range(3)], p))
        for s in "LR":
            a, b = world(f"Leg_060/BraceSleeve_{s}", t), world(f"Leg_060/BraceRod_{s}", t)
            d = [b[r][3] - a[r][3] for r in range(3)]
            along = sum(d[r] * a[r][1] for r in range(3))
            brace = max(brace, math.sqrt(max(0.0, sum(v * v for v in d) - along * along)))
    need(tilt < 0.05, f"sole tilt over clip 0..0.30, between keys: {tilt:.4f} deg")
    need(ankle < 5e-4, f"piston-to-ankle joint error between keys: {ankle * 1000:.3f} mm")
    need(brace < 5e-4, f"brace rod off sleeve axis between keys: {brace * 1000:.3f} mm")
    need(drift < 1e-3, f"clip vs solver ankle path: {drift * 1000:.3f} mm")

    cfg = CFG.read_text()
    names = {n.name for _, n in nodes}
    wanted = [ln.split("=")[1].strip() for ln in cfg.splitlines() if ln.strip().startswith("transform =")]
    need(set(wanted) <= names and len(wanted) == 13, "cfg leg transforms all exist in the .mu")
    need(cfg.count("{") == cfg.count("}") and "texture =" not in cfg.split("MODULE")[0], "cfg braces balanced, plain MODEL node")
    used = {ln.split("/")[-1].strip() for ln in cfg.splitlines() if ln.strip().startswith("texture =")}
    ok = used == {p.stem for p in map(diff_png, KEYS)}
    for p, kind in [*((diff_png(f), 6) for f in KEYS), (NRM_PNG, 2)]:
        head = p.read_bytes()[:26]
        ok &= struct.unpack(">II", head[16:24]) == (2048, 2048) and head[25] == kind
    need(ok, "4 RGBA _DIFF + 1 RGB _NRM, all 2048 x 2048 and referenced")
    say(f"=== {len(fails)} errors ===")
    return 1 if fails else 0


def main():
    step = (sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:])[0]
    if step == "gate":
        return gate()
    WORK.mkdir(parents=True, exist_ok=True)
    if step.startswith("finish:"):
        bake_finish(step[7:])
    elif step == "pack":
        import bpy

        import uv_atlas as U

        bpy.ops.wm.read_factory_settings(use_empty=True)
        layout = U.pack(COVERAGE)
        assert layout, "layout does not fit"
        U.save(layout)
        say(U.report(list(U.meshes(layout).values())))
    else:
        {"masks": bake_masks, "normal": bake_normal, "textures": textures, "export": export, "uvsheet": uvsheet}[step]()
    return 0


if __name__ == "__main__":
    code = main()
    if code:
        raise SystemExit(code)
