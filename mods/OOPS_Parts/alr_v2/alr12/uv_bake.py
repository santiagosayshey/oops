"""ALR-12 Phase 3: UV packing and Cycles bakes (run through export_alr12_mu.py inside Blender)."""

from __future__ import annotations

from pathlib import Path
import struct
import time
import zlib

import bpy
import numpy as np

import cad
import kinematics as K
import materials_pbr

SIZE = 2048
PAD_PX = 5                                      # clear pixels kept around every island (>= 10 px island to island)
OUT = Path(__file__).resolve().parent / "out"
EXPORT = Path(__file__).resolve().parents[1] / "export" / "GameData" / "OOPS_Parts" / "Parts" / "ALR"
SLUG = {"SlateGunmetal": "slate_gunmetal", "RestockWhite": "restock_white", "MatteThermal": "matte_thermal", "SatinTitanium": "satin_titanium"}


def diff_stem(finish: str) -> str:
    return f"alr12_{SLUG[finish]}_DIFF"


def write_png(path: Path, u8: np.ndarray) -> None:
    """Bit-exact, unpremultiplied 8-bit PNG from an (H, W, 3|4) array whose row 0 is V = 0."""
    img = u8[::-1]
    h, w, c = img.shape
    raw = np.concatenate([np.zeros((h, 1), np.uint8), img.reshape(h, w * c)], axis=1).tobytes()

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6 if c == 4 else 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def unique_meshes(asm) -> list[bpy.types.Mesh]:
    """Canonical meshes in a fixed order: the ring plus one leg (left and right wishbones share one mesh)."""
    out = [asm.slim.data]
    for ob in asm.legs[0].values():
        if ob.type == "MESH" and ob.data not in out:
            out.append(ob.data)
    return out


def pack(asm) -> float:
    """Pack every island of the canonical set into one 0-1 atlas; returns exact UV area coverage."""
    meshes = unique_meshes(asm)
    # Hard edges are split in the final meshes; weld them here (same point, same UV) so an unrolled
    # strip stays one island instead of paying a gutter at every chamfer.
    verts, faces, uvs, weld = [], [], [], {}
    for m, me in enumerate(meshes):
        layer = me.uv_layers["UVMap"].data
        for p in me.polygons:
            face = []
            for v, i in zip(p.vertices, p.loop_indices):
                co, uv = me.vertices[v].co, layer[i].uv
                key = (m, *(round(c, 5) for c in co), round(uv.x, 4), round(uv.y, 4))
                if key not in weld:
                    weld[key] = len(verts)
                    verts.append(tuple(co))
                face.append(weld[key])
                uvs.append(tuple(uv))
            faces.append(tuple(face))
    src = np.asarray(uvs, np.float32)
    cache = OUT / "raw" / "uv_pack.npz"             # every bake process and the exporter must share one layout
    if cache.is_file():
        z = np.load(cache)
        if z["src"].shape == src.shape and np.array_equal(z["src"], src):
            _apply(meshes, z["uv"])
            return float(z["area"])
    tmp = bpy.data.meshes.new("pack")
    tmp.from_pydata(verts, [], faces)
    lay = tmp.uv_layers.new(name="UVMap")
    lay.data.foreach_set("uv", src.ravel())
    ob = bpy.data.objects.new("pack", tmp)
    bpy.context.scene.collection.objects.link(ob)
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.context.scene.tool_settings.use_uv_select_sync = True
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.pack_islands(rotate=True, rotate_method="CARDINAL", scale=True, margin_method="FRACTION", margin=PAD_PX / SIZE, shape_method="CONCAVE")
    bpy.ops.object.mode_set(mode="OBJECT")
    flat = np.empty(len(tmp.loops) * 2, np.float32)
    tmp.uv_layers["UVMap"].data.foreach_get("uv", flat)
    uv = flat.reshape(-1, 2)
    tri = uv.reshape(-1, 3, 2)
    e1, e2 = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    area = float(np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]).sum() / 2)
    _apply(meshes, uv)
    bpy.data.objects.remove(ob)
    bpy.data.meshes.remove(tmp)
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(cache, src=src, uv=uv, area=area)
    return area


def _apply(meshes: list[bpy.types.Mesh], uv: np.ndarray) -> None:
    k = 0
    for me in meshes:
        layer = me.uv_layers["UVMap"].data
        for p in me.polygons:
            for i in p.loop_indices:
                layer[i].uv = uv[k]
                k += 1


def _route(mat: bpy.types.Material, kind: str, img: bpy.types.Image) -> None:
    """Point one material at the bake target and feed the requested channel to its surface output."""
    nt = mat.node_tree
    tex = nt.nodes.get("BAKE") or nt.nodes.new("ShaderNodeTexImage")
    tex.name, tex.image = "BAKE", img
    for n in nt.nodes:
        n.select = n == tex
    nt.nodes.active = tex
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    if kind == "NORMAL":
        nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
        return
    if kind == "AO":              # occlusion is geometric: skip the bevel and noise nodes
        plain = nt.nodes.get("PLAIN") or nt.nodes.new("ShaderNodeBsdfDiffuse")
        plain.name = "PLAIN"
        nt.links.new(plain.outputs[0], out.inputs["Surface"])
        return
    em = nt.nodes.get("EMIT") or nt.nodes.new("ShaderNodeEmission")
    em.name = "EMIT"
    src = em.inputs["Color"]
    for ln in list(src.links):
        nt.links.remove(ln)
    if kind.startswith("ID"):
        v = float(kind[2:])
        src.default_value = (v, v, v, 1.0)
    else:
        nt.links.new(bsdf.inputs[kind].links[0].from_socket, src)
    nt.links.new(em.outputs[0], out.inputs["Surface"])


def dilate(img: np.ndarray, mask: np.ndarray, px: int = 32) -> np.ndarray:
    """Grow islands into the gutters, then flood the rest with the mean, so mips never bleed seams."""
    out, have = img.astype(np.float32), mask.copy()
    for _ in range(px):
        acc, cnt = np.zeros_like(out), np.zeros(have.shape, np.float32)
        for ax, step in ((0, 1), (0, -1), (1, 1), (1, -1)):
            m = np.roll(have, step, axis=ax)
            acc += np.roll(out, step, axis=ax) * m[:, :, None]
            cnt += m
        new = ~have & (cnt > 0)
        out[new] = acc[new] / cnt[new][:, None]
        have |= new
    out[~have] = out[mask].mean(axis=0)
    return out


def _blur(a: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Masked 3x3 box filter: takes the sampling grain out of the AO pass without crossing islands."""
    acc, cnt = np.zeros_like(a), np.zeros_like(a)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            m = np.roll(mask, (dy, dx), (0, 1))
            acc += np.where(m, np.roll(a, (dy, dx), (0, 1)), 0.0)
            cnt += m
    return np.where(mask, acc / np.maximum(cnt, 1), a)


def _tank() -> bpy.types.Object:
    """Plain FL-T400 envelope as the occluder behind the wall plates and collar."""
    p = cad.Part("AOTank")
    p.lathe([(0.0, K.TANK_Z0), (K.TANK_R, K.TANK_Z0), (K.TANK_R, K.TANK_Z1), (0.0, K.TANK_Z1)], 96, "shell")
    ob = bpy.data.objects.new("AOTank", p.mesh())
    ob.data.materials.append(bpy.data.materials.new("ao_tank"))
    bpy.context.scene.collection.objects.link(ob)
    return ob


def bake(asm, only: str = "") -> None:
    """Bake one group of passes to out/raw/bake_<group>.npz: 'geo' (id, AO, normal), 'ao' alone, or one finish name."""
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.use_denoising = sc.cycles.use_adaptive_sampling = False
    sc.render.threads_mode, sc.render.threads = "FIXED", 3
    sc.world = sc.world or bpy.data.worlds.new("bake")
    sc.world.light_settings.distance = 0.16
    bk = sc.render.bake
    bk.use_selected_to_active, bk.use_clear, bk.margin = False, False, 0
    bk.normal_space, bk.normal_r, bk.normal_g, bk.normal_b = "TANGENT", "POS_X", "POS_Y", "POS_Z"
    img = bpy.data.images.new("bake", SIZE, SIZE, alpha=True, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    _tank()
    finish = "SlateGunmetal" if only in ("geo", "ao") else only
    asm.mats = {}
    asm.mats[finish] = materials_pbr.build(finish, shader_ao=False)
    asm.set_finish(finish)
    asm.configure(K.T_NOMINAL)
    leg = asm.legs[0]
    pad = leg["CompactRimless_Pad"]
    main, seen = [asm.slim], {asm.slim.data}
    for key, ob in leg.items():
        if ob.type == "MESH" and ob is not pad and ob.data not in seen:
            main.append(ob)
            seen.add(ob.data)

    def run(kind: str, samples: int) -> np.ndarray:
        t0 = time.time()
        img.pixels.foreach_set(np.full(SIZE * SIZE * 4, -9.0, np.float32))
        img.update()
        for i, key in enumerate(cad.MATS):
            _route(asm.mats[finish][key], f"ID{i}" if kind == "ID" else kind, img)
        sc.cycles.samples = samples
        # Ring and saddle share space, and rods slide out of their sleeves: bake each without the other,
        # otherwise the part of a rod that only shows when extended would carry permanent black occlusion.
        # The ring is baked with no legs at all: lug shadows at the 4-leg azimuths would be left behind as
        # ghost smudges in the 3- and 6-leg layouts. Its ribs, flanges and the tank still shade the pockets.
        rods = [leg["InnerPiston"], leg["WishboneRod0"]]
        legs = [o for az in asm.active for o in asm.legs[az].values() if o.type == "MESH" and "CompactRimless" not in o.name]
        cover = [leg[k] for k in ("UpperTube", "DustBoot", "BootCuff", "WishboneSleeve0")]
        for group, ring, hidden in (([asm.slim], True, legs), ([o for o in main if o not in rods and o is not asm.slim], True, []), (rods, True, cover), ([pad], False, [])):
            for o in legs:
                o.hide_render = o in hidden
            asm.slim.hide_render = asm.slim.hide_viewport = not ring
            for az in asm.active:
                o = asm.legs[az]["CompactRimless_Pad"]
                o.hide_render = o.hide_viewport = ring
            bpy.context.view_layer.update()
            bpy.ops.object.select_all(action="DESELECT")
            for ob in group:
                ob.select_set(True)
            bpy.context.view_layer.objects.active = group[0]
            bpy.ops.object.bake(type=kind if kind in ("NORMAL", "AO") else "EMIT")
        a = np.empty(SIZE * SIZE * 4, np.float32)
        img.pixels.foreach_get(a)
        sys_msg(f"bake {only} {kind} {samples} spp {time.time() - t0:.0f} s")
        return a.reshape(SIZE, SIZE, 4)[:, :, :3]

    (OUT / "raw").mkdir(parents=True, exist_ok=True)
    if only == "ao":
        old = dict(np.load(OUT / "raw" / "bake_geo.npz"))
        np.savez_compressed(OUT / "raw" / "bake_geo.npz", **{**old, "ao": _blur(run("AO", 80)[:, :, 0], old["mask"])})
        return
    if only == "geo":
        ident = run("ID", 1)[:, :, 0]
        mask = ident > -1.0
        ao = _blur(run("AO", 96)[:, :, 0], mask)
        data = {"id": np.rint(ident).astype(np.int8), "mask": mask, "ao": ao, "nrm": run("NORMAL", 24)}
    else:
        data = {"rgb": run("Base Color", 16), "rough": run("Roughness", 8)[:, :, 0]}
    np.savez_compressed(OUT / "raw" / f"bake_{only}.npz", **data)


def sys_msg(s: str) -> None:
    import sys
    sys.stdout.write(s + "\n")
    sys.stdout.flush()


def compose() -> dict:
    """Combine passes into the five shipped PNGs and return measured per-surface statistics."""
    raw = OUT / "raw"
    geo = np.load(raw / "bake_geo.npz")
    mask, ident = geo["mask"], geo["id"]
    # Open faces of an assembled leg see ~0.7-1.0 sky; keep those at full albedo and deepen real contacts only.
    t = np.clip((geo["ao"] - 0.05) / 0.60, 0.0, 1.0)
    shade = 0.42 + 0.58 * t * t * (3.0 - 2.0 * t)
    for i in range(len(cad.MATS)):         # median surface of each material keeps its calibrated albedo
        m = ident == i
        if m.any():
            shade[m] = np.minimum(shade[m] / min(1.0, max(0.85, float(np.median(shade[m])))), 1.0)
    stats: dict = {"coverage_px_pct": round(100.0 * float(mask.mean()), 2)}
    for finish in materials_pbr.FINISHES:
        z = np.load(raw / f"bake_{finish}.npz")
        lin = np.clip(z["rgb"], 0.0, 1.0)
        srgb = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(np.maximum(lin, 1e-6), 1 / 2.4) - 0.055)
        rgb = srgb * shade[:, :, None]
        # Crevices are dirtier as well as darker: pull smoothness down slightly with the same mask.
        alpha = np.clip(1.0 - z["rough"], 0.0, 1.0) * (0.86 + 0.14 * t)
        rgba = dilate(np.dstack([rgb, alpha]), mask)
        u8 = np.rint(np.clip(rgba, 0, 1) * 255).astype(np.uint8)
        write_png(EXPORT / f"{diff_stem(finish)}.png", u8)
        rows = {}
        for i, key in enumerate(cad.MATS):
            m = ident == i
            if m.any():
                px = u8[m]
                rows[key] = {"rgb": [int(v) for v in np.median(px[:, :3], axis=0)], "a": int(np.median(px[:, 3])),
                             "a_p10_p90": [int(v) for v in np.percentile(px[:, 3], (10, 90))],
                             "rgb_p10_p90": [int(v) for v in np.percentile(px[:, :3].mean(axis=1), (10, 90))], "pct": round(100 * float(m.mean()), 1)}
        fg = u8[mask]
        rows["_all"] = {"rgb": [int(v) for v in np.median(fg[:, :3], axis=0)], "rgb_p10_p90": [int(v) for v in np.percentile(fg[:, :3].mean(axis=1), (10, 90))],
                        "a": int(np.median(fg[:, 3])), "a_p10_p90": [int(v) for v in np.percentile(fg[:, 3], (10, 90))]}
        stats[finish] = rows
    v = geo["nrm"] * 2.0 - 1.0
    v[~mask] = (0.0, 0.0, 1.0)
    v = dilate(v, mask)
    v /= np.maximum(np.linalg.norm(v, axis=2, keepdims=True), 1e-6)
    u8 = np.rint(np.clip(v * 0.5 + 0.5, 0, 1) * 255).astype(np.uint8)
    write_png(EXPORT / "alr12_NRM.png", u8)
    fg = u8[mask].astype(int)
    stats["nrm"] = {"r_minmax": [int(fg[:, 0].min()), int(fg[:, 0].max())], "g_minmax": [int(fg[:, 1].min()), int(fg[:, 1].max())],
                    "r_p1_p99": [int(x) for x in np.percentile(fg[:, 0], (1, 99))], "g_p1_p99": [int(x) for x in np.percentile(fg[:, 1], (1, 99))],
                    "non_neutral_pct": round(100 * float((np.abs(fg[:, :2] - 128) > 3).any(axis=1).mean()), 1)}
    return stats


__all__ = ["EXPORT", "SLUG", "bake", "compose", "diff_stem", "pack"]
