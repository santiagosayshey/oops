"""ALR-18 Phase 3 Cycles bakes and texture compositing (driven by export_alr18_mu.py)."""

import struct
import sys
import time
import zlib
from pathlib import Path

import bpy
import numpy as np

import builder
import cad
import materials_pbr as pbr
import uv_atlas

SIZE = uv_atlas.SIZE
RAW = uv_atlas.CACHE
EXPORT = (Path(__file__).resolve().parents[1] / "export" / "GameData" / "OOPS_Parts" / "Parts" / "ALR")
SLUG = {f: f.lower().replace(" ", "_") for f in pbr.FINISHES}
AO_REACH = 0.10


def diff_stem(finish):
    return f"alr18_{SLUG[finish]}_DIFF"


def say(msg):
    sys.stdout.write(msg + "\n")
    sys.stdout.flush()


def canonical_scene():
    """One posed deployed leg, ring, spacer and bracket with the packed atlas."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    builder.Leg._cache = {}
    leg = builder.Leg(0, bracket=True)
    objs = uv_atlas.canonical(leg)
    coverage = uv_atlas.build(objs)
    leg.pose(1.0)
    bpy.context.view_layer.update()
    return leg, objs, coverage


# ------------------------------------------------------------------ baking
def _route(graph, kind, index, img):
    """Send one channel of a material to its surface output and make img the bake target."""
    nt = graph.nt
    tex = nt.nodes.get("BAKE") or nt.nodes.new("ShaderNodeTexImage")
    tex.name, tex.image = "BAKE", img
    nt.nodes.active = tex
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    if kind == "NORMAL":
        nt.links.new(graph.bsdf.outputs[0], out.inputs["Surface"])
        return
    if kind == "AO":  # purely geometric: bypass bevel and noise nodes
        plain = nt.nodes.get("PLAIN") or nt.nodes.new("ShaderNodeBsdfDiffuse")
        plain.name = "PLAIN"
        nt.links.new(plain.outputs[0], out.inputs["Surface"])
        return
    emit = nt.nodes.get("EMIT") or nt.nodes.new("ShaderNodeEmission")
    emit.name = "EMIT"
    socket = emit.inputs["Color"]
    for link in list(socket.links):
        nt.links.remove(link)
    if kind == "ID":
        socket.default_value = (index, index, index, 1.0)
    elif kind == "WEAR":
        if graph.wear is None:
            socket.default_value = (0.0, 0.0, 0.0, 1.0)
        else:
            nt.links.new(graph.wear, socket)
    else:
        nt.links.new(graph.bsdf.inputs[kind].links[0].from_socket, socket)
    nt.links.new(emit.outputs[0], out.inputs["Surface"])


def bake(what):
    """what = 'geo' (id, AO, wear, normal) or a finish name (base colour, roughness)."""
    leg, objs, coverage = canonical_scene()
    sc = bpy.context.scene
    sc.render.engine, sc.cycles.device = "CYCLES", "CPU"
    sc.cycles.use_denoising = sc.cycles.use_adaptive_sampling = False
    sc.render.threads_mode, sc.render.threads = "FIXED", 3
    sc.world = bpy.data.worlds.new("bake")
    sc.world.light_settings.distance = AO_REACH
    bk = sc.render.bake
    bk.use_selected_to_active, bk.use_clear, bk.margin = False, False, 0
    bk.normal_space, bk.normal_r, bk.normal_g, bk.normal_b = "TANGENT", "POS_X", "POS_Y", "POS_Z"
    img = bpy.data.images.new("bake", SIZE, SIZE, alpha=True, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    tank, engine = builder.build_reference()
    bpy.data.objects.remove(engine)
    graphs = pbr.apply("Slate Gunmetal" if what == "geo" else what, shader_ao=what == "geo")

    # Bake each rigid neighbourhood on its own: the ring and brackets are alternatives, legs
    # must not leave ghost shadows on the ring, and the rod slides out of its housing.
    alone = {"Frame", "Spacer", "Bracket", "Rod"}
    everyday = [n for n in objs if n not in alone]
    groups = (
        (["Frame"], {"Frame"}),
        (["Spacer"], {"Spacer"}),
        (["Bracket"], {"Bracket", "Spacer"}),
        (["Rod"], {"Rod", "Arm", "Pins"}),
        (everyday, {*everyday, "Frame"}),
    )

    def run(kind, samples):
        t0 = time.time()
        img.pixels.foreach_set(np.full(SIZE * SIZE * 4, -9.0, np.float32))
        img.update()
        for i, slot in enumerate(cad.SLOTS):
            _route(graphs[slot], kind, float(i), img)
        sc.cycles.samples = samples
        for targets, visible in groups:
            for name, o in objs.items():
                o.hide_render = o.hide_viewport = name not in visible
            bpy.context.view_layer.update()
            bpy.ops.object.select_all(action="DESELECT")
            for name in targets:
                objs[name].select_set(True)
            bpy.context.view_layer.objects.active = objs[targets[0]]
            bpy.ops.object.bake(type=kind if kind in ("NORMAL", "AO") else "EMIT")
        px = np.empty(SIZE * SIZE * 4, np.float32)
        img.pixels.foreach_get(px)
        say(f"bake {what} {kind} {samples} spp {time.time() - t0:.0f} s")
        return px.reshape(SIZE, SIZE, 4)[:, :, :3]

    if what == "geo":
        ident = run("ID", 1)[:, :, 0]
        mask = ident > -1.0
        data = {
            "id": np.rint(ident).astype(np.int8), "mask": mask, "coverage": coverage,
            "wear": run("WEAR", 24)[:, :, 0], "nrm": run("NORMAL", 32),
            "ao": _soften(run("AO", 96)[:, :, 0], mask),
        }
    else:
        data = {"rgb": run("Base Color", 12), "rough": run("Roughness", 12)[:, :, 0]}
    slug = "geo" if what == "geo" else SLUG[what]
    np.savez_compressed(RAW / f"bake_{slug}.npz", **data)


def _soften(a, mask):
    """Masked 3x3 box filter: removes sampling grain without crossing charts."""
    total, count = np.zeros_like(a), np.zeros_like(a)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            m = np.roll(mask, (dy, dx), (0, 1))
            total += np.where(m, np.roll(a, (dy, dx), (0, 1)), 0.0)
            count += m
    return np.where(mask, total / np.maximum(count, 1), a)


# ------------------------------------------------------------------ compositing
def write_png(path, u8):
    """Bit-exact 8-bit PNG from an array whose row 0 is V = 0 (never premultiplied)."""
    img = u8[::-1]
    h, w, c = img.shape
    raw = np.concatenate([np.zeros((h, 1), np.uint8), img.reshape(h, w * c)], axis=1).tobytes()

    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    head = struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6, 1: 0}[c], 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head)
                     + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def dilate(img, mask, px=16):
    """Grow charts into the gutters, then flood the rest with the mean, so mips never bleed."""
    out, have = img.astype(np.float32), mask.copy()
    for _ in range(px):
        total, count = np.zeros_like(out), np.zeros(have.shape, np.float32)
        for axis, step in ((0, 1), (0, -1), (1, 1), (1, -1)):
            m = np.roll(have, step, axis=axis)
            total += np.roll(out, step, axis=axis) * m[:, :, None]
            count += m
        new = ~have & (count > 0)
        out[new] = total[new] / count[new][:, None]
        have |= new
    out[~have] = out[mask].mean(axis=0)
    return out


def _linear(c):
    c = np.asarray(c, np.float32) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _srgb(c):
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.maximum(c, 1e-7) ** (1 / 2.4) - 0.055)


def _spread(values):
    return [int(v) for v in np.percentile(values, (10, 90))]


def textures():
    """Combine the passes into the five shipped PNGs; returns measured statistics."""
    geo = np.load(RAW / "bake_geo.npz")
    mask, ident = geo["mask"], geo["id"]
    stats = {"uv_area_coverage_pct": round(100 * float(geo["coverage"]), 2),
             "texel_coverage_pct": round(100 * float(mask.mean()), 2)}
    EXPORT.mkdir(parents=True, exist_ok=True)
    for finish in pbr.FINISHES:
        z = np.load(RAW / f"bake_{SLUG[finish]}.npz")
        rgb, rough = z["rgb"].copy(), z["rough"].copy()
        table = {**pbr.COMMON, **pbr.FINISH[finish]}
        for i, slot in enumerate(cad.SLOTS):
            m = ident == i
            if not m.any():
                continue
            s = table[slot]
            # the median open face of each surface keeps its calibrated albedo
            ao = np.clip(geo["ao"][m] / max(0.55, float(np.median(geo["ao"][m]))), 0.0, 1.0)
            shade = np.clip((1.0 - ao) * s.ao * 1.15, 0.0, 0.85)
            wear = np.clip(geo["wear"][m], 0.0, 1.0) * s.wear
            c = rgb[m] * (1 - shade[:, None]) + _linear((23, 24, 26)) * shade[:, None]
            rgb[m] = c * (1 - wear[:, None]) + _linear(s.wear_rgb) * wear[:, None]
            rough[m] += 0.10 * shade - 0.12 * wear
        rgba = dilate(np.dstack([_srgb(rgb), np.clip(1.0 - rough, 12 / 255, 1.0)]), mask)
        u8 = np.rint(np.clip(rgba, 0, 1) * 255).astype(np.uint8)
        write_png(EXPORT / f"{diff_stem(finish)}.png", u8)
        rows = {}
        for i, slot in enumerate(cad.SLOTS):
            # exposed faces only: pin shafts, plate undersides and lug roots are never seen
            m = (ident == i) & (geo["ao"] > 0.60)
            px = u8[m] if m.sum() > 200 else u8[ident == i]
            if len(px):
                rows[slot] = {"rgb": [int(v) for v in np.median(px[:, :3], axis=0)],
                              "a": int(np.median(px[:, 3])), "a_p10_p90": _spread(px[:, 3]),
                              "target": [*table[slot].rgb, table[slot].smooth],
                              "pct": round(100 * float((ident == i).mean()), 2)}
        fg = u8[mask]
        rows["_all"] = {"rgb": [int(v) for v in np.median(fg[:, :3], axis=0)],
                        "rgb_p10_p90": _spread(fg[:, :3].mean(axis=1)),
                        "a": int(np.median(fg[:, 3])), "a_p10_p90": _spread(fg[:, 3])}
        stats[finish] = rows
    v = geo["nrm"] * 2.0 - 1.0
    v[~mask] = (0.0, 0.0, 1.0)
    v = dilate(v, mask)
    v /= np.maximum(np.linalg.norm(v, axis=2, keepdims=True), 1e-6)
    u8 = np.rint(np.clip(v * 0.5 + 0.5, 0, 1) * 255).astype(np.uint8)
    write_png(EXPORT / "alr18_NRM.png", u8)
    fg = u8[mask].astype(int)
    stats["nrm"] = {
        "r_p1_p99": [int(x) for x in np.percentile(fg[:, 0], (1, 99))],
        "g_p1_p99": [int(x) for x in np.percentile(fg[:, 1], (1, 99))],
        "r_minmax": [int(fg[:, 0].min()), int(fg[:, 0].max())],
        "g_minmax": [int(fg[:, 1].min()), int(fg[:, 1].max())],
        "b_min": int(fg[:, 2].min()),
        "non_neutral_pct": round(100 * float((np.abs(fg[:, :2] - 128) > 3).any(axis=1).mean()), 1),
    }
    return stats
