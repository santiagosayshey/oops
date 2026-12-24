"""ALR-50 Phase 3 bake: one 2048 layout, Cycles AO + detail, four finishes with smoothness alpha, one normal map.

blender -t 3 --background --python-exit-code 1 --python bake_phase3.py -- layout
blender ... -- bake normal ao "Restock White" ...
blender ... -- bake --bay normal ...      refresh hull and engine bay only; legs keep the texels of the last full bake
blender ... -- atlas                      repaint tex/alr50_detail.png without touching the UV layout
blender ... -- compose
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import struct
import sys
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bpy  # noqa: E402
from mathutils import Matrix  # noqa: E402
import numpy as np  # noqa: E402

import builder  # noqa: E402
import detail_maps  # noqa: E402
import kinematics as K  # noqa: E402
import materials_pbr as M  # noqa: E402
from mesh_utils import MATERIAL_NAMES  # noqa: E402
import uv_layout as U  # noqa: E402

LOG = logging.getLogger("alr50")
WORK = HERE / "out" / "p3"
LAYOUT = WORK / "layout.blend"
STATS = WORK / "stats.json"
STAGE = HERE.parent / "export" / "GameData" / "OOPS_Parts" / "Parts" / "ALR"
SLUGS = {"Restock White": "restock_white", "Slate Gunmetal": "slate_gunmetal", "Matte Thermal": "matte_thermal",
         "Satin Titanium": "satin_titanium"}
NRM_STEM = "alr50_NRM"
TEX, DILATE = U.TEX, 16
AO_REACH, AO_DEPTH = 0.45, 0.40  # broad bay shading KSP's lights cannot supply; tight grime AO is in the albedo
SLIDING = ("ALR50_SatinSteel", "ALR50_PolishedChrome")
SPP = {"normal": 32, "ao": 48}
BANDS: dict[str, dict[str, tuple[int, int]]] = {  # material -> allowed smoothness alpha band
    "armor": {"Restock White": (44, 54), "Slate Gunmetal": (95, 130), "Matte Thermal": (28, 42),
              "Satin Titanium": (105, 135)},
    "metal": {"Restock White": (95, 130), "Slate Gunmetal": (95, 130), "Matte Thermal": (90, 120),
              "Satin Titanium": (95, 130)},
}
FIXED_BANDS = {"ALR50_CharcoalTPS": (28, 42), "ALR50_ThermalSole": (28, 42), "ALR50_ThermalBulkhead": (32, 44), "ALR50_CupLiner": (32, 44),
               "ALR50_BrushedTitanium": (115, 155), "ALR50_SkirtFrame": (85, 115),
               "ALR50_SatinSteel": (115, 145), "ALR50_PolishedChrome": (175, 205), "ALR50_DarkRecess": (62, 92),
               "ALR50_DryFilmPin": (90, 118)}


def diff_stem(finish: str) -> str:
    return f"alr50_{SLUGS[finish]}_DIFF"


def write_png(path: Path, u8: np.ndarray) -> None:
    """(H, W, 3|4) uint8 with row 0 = V 0 (bottom)."""
    h, w, n = u8.shape
    raw = np.concatenate([np.zeros((h, 1), np.uint8), u8[::-1].reshape(h, w * n)], 1).tobytes()

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6 if n == 4 else 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 7)) + chunk(b"IEND", b""))


def stage_layout() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    WORK.mkdir(parents=True, exist_ok=True)
    detail_maps.paint_atlas()
    builder.make_materials()
    pieces = U.make_pieces()
    layout = U.unwrap(pieces)
    ids, audit = U.raster(layout)
    np.save(WORK / "ids.npy", ids)
    STATS.write_text(json.dumps({"layout": audit}, indent=1))
    LOG.info("layout %s", audit)
    for name, mesh in pieces.mesh.items():
        mesh.name = f"piece:{name}"
        mesh.use_fake_user = True
    bpy.ops.wm.save_as_mainfile(filepath=str(LAYOUT))


def load_pieces() -> U.Pieces:
    bpy.ops.wm.open_mainfile(filepath=str(LAYOUT))
    return U.Pieces({m.name.removeprefix("piece:"): m for m in bpy.data.meshes if m.name.startswith("piece:")})


# --- Bake -----------------------------------------------------------------------------------------
def _groups(p: U.Pieces) -> dict[str, list[bpy.types.Object]]:
    """Objects that may shade each other. Groups never see one another, so nothing ghosts across variants."""
    scene = bpy.context.scene
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)

    def add(name: str, mesh: bpy.types.Mesh, matrix: Matrix = Matrix.Identity(4)) -> bpy.types.Object:
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        obj.matrix_world = matrix
        return obj

    hull, loose = U.shell_parts(p, 4)
    st = K.evaluate_state(1.0)
    blade = Matrix.Translation((K.R_HINGE, 0, K.Z_HINGE)) @ Matrix.Rotation(st.phi, 4, "Y")
    frame = Matrix.Translation((K.R_FRAME_HINGE, 0, K.Z_FRAME_HINGE)) @ Matrix.Rotation(-st.alpha, 4, "Y")
    one = {n: U.single(p.mesh[n], n) for n in ("blade", "frame", "sleeve", "rod", "pins", "conduit", "latch")}
    return {
        "shell": [add("hull", U.assemble("hull", hull, True, True)), add("hardware", U.assemble("hw", loose, False, True))],
        "leg": [add("blade", one["blade"], blade), add("frame", one["frame"], frame),
                add("sleeve", one["sleeve"], frame @ Matrix.Translation((0, 0, -st.sleeve_ext))),
                add("rod", one["rod"], frame @ Matrix.Translation((0, 0, -st.rod_ext))), add("pins", one["pins"])],
        "conduit": [add("conduit", one["conduit"])], "latch": [add("latch", one["latch"])],
        "bulkhead": [add("bulkhead", U.bulkhead(p, True))],
        **{f"mount_{n}": [add(f"mount_{n}", U.mount(p, n, True))] for n in K.ENGINE_MOUNTS},
        **{f"mount_{n}": [add(f"mount_{n}", U.hub(p, n))] for n in K.HUBS},
    }


def _retarget(img: bpy.types.Image, mode: str) -> None:
    """Point every material at the bake image and route the wanted channel to the output."""
    for name in MATERIAL_NAMES:
        nt = bpy.data.materials[name].node_tree
        for n in nt.nodes:
            n.select = False
        target = nt.nodes.new("ShaderNodeTexImage")
        target.image = img
        target.select = True
        nt.nodes.active = target
        if mode == "normal":
            continue
        emit = nt.nodes.new("ShaderNodeEmission")
        if mode == "ao":
            ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
            ao.samples = 2
            ao.inputs["Distance"].default_value = AO_REACH
            nt.links.new(ao.outputs["AO"], emit.inputs["Color"])
        elif mode == "albedo":
            nt.links.new(nt.nodes["BAKE_ALBEDO"].outputs[2], emit.inputs["Color"])
        else:
            nt.links.new(nt.nodes["BAKE_SMOOTHNESS"].outputs[0], emit.inputs["Color"])
        out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
        nt.links.new(emit.outputs[0], out.inputs["Surface"])


def stage_bake(jobs: list[str]) -> None:
    bay = "--bay" in jobs
    jobs = [j for j in jobs if j != "--bay"]
    groups = _groups(load_pieces())
    if bay:
        groups = {n: g for n, g in groups.items() if n not in ("leg", "conduit", "latch")}
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.render.threads_mode, scene.render.threads = "FIXED", int(os.environ.get("ALR_THREADS", 3))
    scene.cycles.use_denoising = False
    scene.cycles.use_adaptive_sampling = False
    scene.render.bake.normal_space = "TANGENT"
    img = bpy.data.images.new("bake_target", TEX, TEX, alpha=False, float_buffer=True, is_data=True)
    objs = [o for g in groups.values() for o in g]
    for o in bpy.data.objects:
        o.hide_render = True
    for o in objs:
        o.data.uv_layers.active = o.data.uv_layers[U.UV]
        o.data.uv_layers[U.UV].active_render = True
    passes = [(j, M.DEFAULT_FINISH, j) if j in ("normal", "ao") else (m, j, f"{m}_{SLUGS[j]}")
              for j in jobs for m in (("",) if j in ("normal", "ao") else ("albedo", "smooth"))]
    for mode, finish, stem in passes:
        M.build_materials(finish)
        _retarget(img, mode)
        scene.cycles.samples = SPP.get(mode, 24)
        start = np.full((TEX, TEX, 4), -1.0, np.float32)
        if bay:
            start[..., :3] = np.load(WORK / f"{stem}.npy")
        img.pixels.foreach_set(start.ravel())
        for members in groups.values():
            for o in objs:
                o.hide_render = o not in members and not (o in groups["bulkhead"] and members[0].name.startswith("mount_"))
                o.select_set(o in members)
            bpy.context.view_layer.objects.active = members[0]
            bpy.ops.object.bake(type="NORMAL" if mode == "normal" else "EMIT", margin=0, use_clear=False)
        px = np.empty(TEX * TEX * 4, np.float32)
        img.pixels.foreach_get(px)
        np.save(WORK / f"{stem}.npy", px.reshape(TEX, TEX, 4)[..., :3])
        LOG.info("baked %s", stem)


# --- Compose --------------------------------------------------------------------------------------
def _grow(img: np.ndarray, mask: np.ndarray, steps: int) -> tuple[np.ndarray, np.ndarray]:
    """Dilate island values into the gutter."""
    out, have = img.copy(), mask.copy()
    for _ in range(steps):
        acc, cnt = np.zeros_like(out), np.zeros(have.shape, np.float32)
        for ax, st in ((0, 1), (0, -1), (1, 1), (1, -1)):
            m = np.roll(have, st, ax)
            acc += np.roll(out, st, ax) * m[..., None]
            cnt += m
        new = ~have & (cnt > 0)
        out[new] = acc[new] / cnt[new][:, None]
        have |= new
    return out, have


def _surface_table(finish: str) -> dict[str, tuple[M.RGB, float, tuple[int, int]]]:
    fin = M.FINISHES[finish]
    table = {n: (s.rgb, s.smooth, FIXED_BANDS[n]) for n, s in M.COMMON.items()}
    table["ALR50_CeramicWhite"] = (fin.armor.rgb, fin.armor.smooth, BANDS["armor"][finish])
    table["ALR50_SlateGunmetal"] = (fin.metal.rgb, fin.metal.smooth, BANDS["metal"][finish])
    table["ALR50_DarkRecess"] = (fin.recess.rgb, fin.recess.smooth, FIXED_BANDS["ALR50_DarkRecess"])
    return table


def _compose_normal(ids: np.ndarray) -> dict[str, object]:
    raw = np.load(WORK / "normal.npy")
    mask = (ids != 255) & (raw[..., 0] >= 0.0)
    v = raw * 2.0 - 1.0
    v[~mask] = 0.0
    v, have = _grow(v, mask, DILATE)
    v[~have] = (0.0, 0.0, 1.0)
    v[..., 2] = np.maximum(v[..., 2], 0.12)
    v /= np.maximum(np.linalg.norm(v, axis=2, keepdims=True), 1e-6)
    u8 = np.clip(np.rint(v * 127.0 + 128.0), 0, 255).astype(np.uint8)
    u8[~have] = (128, 128, 255)
    write_png(STAGE / f"{NRM_STEM}.png", u8)
    rg = u8[mask][:, :2].astype(int)
    return {"non_neutral_pct": round(float((np.abs(rg - 128).max(1) > 3).mean() * 100), 2),
            "r_range": [int(rg[:, 0].min()), int(rg[:, 0].max())], "g_range": [int(rg[:, 1].min()), int(rg[:, 1].max())],
            "r_p0.5_p99.5": np.percentile(rg[:, 0], [0.5, 99.5]).astype(int).tolist(),
            "g_p0.5_p99.5": np.percentile(rg[:, 1], [0.5, 99.5]).astype(int).tolist(),
            "median": np.median(u8[mask], 0).astype(int).tolist(), "missing_texels": int(((ids != 255) & ~mask).sum())}


def stage_compose() -> None:
    ids = np.load(WORK / "ids.npy")
    stats = json.loads(STATS.read_text())
    stats["normal"] = _compose_normal(ids)
    ao = np.clip(np.load(WORK / "ao.npy")[..., :1], 0.0, 1.0)
    for name in SLIDING:  # contact shade from parts these slide past would travel with them
        ao[ids == MATERIAL_NAMES.index(name)] = 1.0
    stats["finishes"] = {}
    for finish in SLUGS:
        lin = np.load(WORK / f"albedo_{SLUGS[finish]}.npy")
        smooth = np.load(WORK / f"smooth_{SLUGS[finish]}.npy")[..., :1] * 255.0
        ok = (ids != 255) & (lin[..., 0] >= 0.0)
        lin = np.clip(lin, 0.0, 1.0) * (1.0 - AO_DEPTH * (1.0 - ao))
        code = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(np.maximum(lin, 1e-9), 1 / 2.4) - 0.055) * 255.0
        masks = {}
        for k, name in enumerate(MATERIAL_NAMES):
            m = (ids == k) & ok
            rgb, alpha, (lo, hi) = _surface_table(finish)[name]
            lit = m & (ao[..., 0] > 0.90)  # calibrate on open skin, keep the baked shading in the recesses
            ref = lit if lit.sum() > 0.05 * m.sum() else m
            gain = np.clip(np.array(rgb) / np.maximum(np.median(code[ref], 0), 1.0), 0.85, 1.18)
            code[m] *= gain
            dev = smooth[m] - np.median(smooth[m])
            p10, p90 = np.percentile(dev, [10, 90])
            room = min((alpha - lo) / max(-p10, 1e-3), (hi - alpha) / max(p90, 1e-3), 1.0)
            smooth[m] = np.clip(alpha + dev * 0.95 * room, lo - 6, hi + 6)
            masks[name] = (m, ref)
        rgba, have = _grow(np.concatenate([code, smooth], -1), ok, DILATE)
        rgba[~have] = np.concatenate([code, smooth], -1)[ok].mean(0)
        u8 = np.clip(np.rint(rgba), 0, 255).astype(np.uint8)
        write_png(STAGE / f"{diff_stem(finish)}.png", u8)
        stats["finishes"][finish] = {
            n: {"rgb": np.median(u8[ref][:, :3], 0).astype(int).tolist(), "a": int(np.median(u8[m][:, 3])),
                "a_p10_p90": np.percentile(u8[m][:, 3], [10, 90]).astype(int).tolist(),
                "uv_pct": round(float(m.sum() / ok.sum() * 100), 2)} for n, (m, ref) in masks.items()}
        stats["finishes"][finish]["missing_texels"] = int(((ids != 255) & ~ok).sum())
    STATS.write_text(json.dumps(stats, indent=1))
    LOG.info("normal %s", stats["normal"])
    for finish, table in stats["finishes"].items():
        LOG.info("%s: %s", finish, {n.removeprefix("ALR50_"): (v["rgb"], v["a"], v["a_p10_p90"]) if isinstance(v, dict)
                                    else v for n, v in table.items()})


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="ALR50 %(message)s", stream=sys.stdout)
    stage, *rest = sys.argv[sys.argv.index("--") + 1:]
    {"layout": stage_layout, "bake": lambda: stage_bake(rest), "compose": stage_compose, "atlas": detail_maps.paint_atlas}[stage]()


if __name__ == "__main__":
    main()
