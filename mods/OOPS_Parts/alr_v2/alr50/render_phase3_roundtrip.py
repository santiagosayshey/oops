"""ALR-50 Phase 3 proof: re-import the exported .mu with its baked PNGs and clip, next to live ReStock parts.

blender -t 3 --background --python-exit-code 1 --python render_phase3_roundtrip.py -- [--draft] [--sheet-only]
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import bake_phase3 as BK  # noqa: E402
import builder  # noqa: E402
import export_mu as X  # noqa: E402
import kinematics as K  # noqa: E402
import materials_pbr as M  # noqa: E402
import render_phase1 as P1  # noqa: E402
import render_phase2 as P2  # noqa: E402

LOG = logging.getLogger("alr50")
OUT, RAW, polar = P1.OUT, P1.RAW, P1.polar
SHOTS = {
    "r1": (X.FRAME_0, *P2.LINE_UP, "1  EXPORTED .MU  DEPLOYED (u 0.00)  beside live ReStock"),
    "r2": (X.FRAME_1, *P2.LINE_UP, "2  EXPORTED .MU  STOWED (u 1.00, played from its own clip)"),
    "r3": (X.FRAME_0, (2.35, -3.30, -4.55), (4.42, 0.10, -4.36), 38.0, "3  SOLE AND TPS BELLY  orange = sole box collider"),
    "r4": (X.FRAME_0, polar(9.4, -36.0, 1.3), (1.55, -0.70, 0.22), 32.0, "4  BAYS, BAKED SEAMS, SINGLE DESIGNATION"),
}


def png_material(diffuse: str, normal: str) -> bpy.types.Material:
    """KSP/Bumped Specular stand-in, identical to the one the live ReStock parts use."""
    mat = bpy.data.materials.new("ALR50_FromPNG")
    g = M.Net(mat)
    dif = bpy.data.images.load(str(BK.STAGE / f"{diffuse}.png"))
    dif.alpha_mode = "CHANNEL_PACKED"
    nrm = bpy.data.images.load(str(BK.STAGE / f"{normal}.png"))
    nrm.colorspace_settings.name = "Non-Color"
    tex, bump = g.node("ShaderNodeTexImage", image=dif), g.node("ShaderNodeTexImage", image=nrm)
    bsdf = g.node("ShaderNodeBsdfPrincipled", {
        "Base Color": tex.outputs["Color"], "Roughness": g.math("SUBTRACT", 1.0, tex.outputs["Alpha"], clamp=True),
        "Specular IOR Level": 0.5, "Normal": g.node("ShaderNodeNormalMap", {"Color": bump.outputs[0]}).outputs[0]})
    g.put(g.node("ShaderNodeOutputMaterial").inputs["Surface"], bsdf.outputs[0])
    return mat


def freeze(holder: bpy.types.Object) -> None:
    """Keep a live part's current pose and drop its clip, so scene frames only drive ALR-50."""
    for o in holder.children_recursive:
        m = o.matrix_basis.copy()
        o.animation_data_clear()
        o.matrix_basis = m


def import_export() -> tuple[bpy.types.Object, dict[str, bpy.types.Object]]:
    from io_object_mu.import_mu import import_mu  # type: ignore[import-not-found]

    scene = bpy.context.scene
    scene.frame_start, scene.frame_end, scene.render.fps = X.FRAME_0, X.FRAME_1, X.FPS
    coll = bpy.data.collections.new("RoundTrip")
    scene.collection.children.link(coll)
    root, _ = import_mu(coll, str(X.MU), True, False)  # True: bring the colliders in too
    root.location = (0.0, 0.0, 0.0)
    found: dict[str, bpy.types.Object] = {}
    for o in (root, *root.children_recursive):  # parents first, so transforms win over their component children
        found.setdefault(o.name.split("∧")[0].split(".")[0], o)
    active = {"TankShell_4x", "EngineBulkhead", "MountPlate_7x"}
    legs = {f"{a:03d}" for a in K.LEG_SETS[4]}
    for o in root.children_recursive:
        o.hide_render = o.muproperties.collider != "MU_COL_NONE"
    mat = png_material(X.DIFF_DEFAULT, X.NRM)
    for name, o in found.items():
        if o.type == "MESH" and not name.startswith("COL_"):
            o.hide_render = not (name in active or name.rsplit("_", 1)[-1] in legs and not name.startswith("Mount"))
            o.data.materials.clear()
            o.data.materials.append(mat)
    return root, found


def box_of(found: dict[str, bpy.types.Object], name: str) -> bpy.types.Object:
    """The importer may hang a collider on a child of its transform; return whichever object holds the box."""
    top = found[name]
    for o in (top, *top.children_recursive):
        if o.muproperties.collider == "MU_COL_BOX" and min(o.muproperties.size) > 0.0:
            return o
    raise RuntimeError(f"{name} has no box; saw {[(o.name, o.muproperties.collider) for o in (top, *top.children_recursive)]}")


def collider_wire(col: bpy.types.Object) -> bpy.types.Object:
    """Draw the box collider exactly as stored in the file."""
    mp = col.muproperties
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(mp.center) @ Matrix.Diagonal((*mp.size, 1.0)))
    mesh = bpy.data.meshes.new("wire")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("ColliderWire", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.matrix_world = col.matrix_world
    mod = obj.modifiers.new("Wire", "WIREFRAME")
    mod.thickness, mod.offset = 0.012, 1.0  # drawn just outside the box faces
    mat = bpy.data.materials.new("Wire")
    g = M.Net(mat)
    emit = g.node("ShaderNodeEmission", {"Color": (1.0, 0.18, 0.02, 1.0), "Strength": 1.6})
    g.put(g.node("ShaderNodeOutputMaterial").inputs["Surface"], emit.outputs[0])
    mesh.materials.append(mat)
    return obj


def check_import(found: dict[str, bpy.types.Object]) -> None:
    """Blender-side axis check on the re-imported file: sole height, hull axis and stow result."""
    scene = bpy.context.scene

    def low(names: list[str]) -> float:
        bpy.context.view_layer.update()
        return min((found[n].matrix_world @ v.co).z for n in names for v in found[n].data.vertices)

    blades = [f"BladeBeam_{a:03d}" for a in K.LEG_AZIMUTHS]
    scene.frame_set(X.FRAME_0)
    down = low(blades)
    col = box_of(found, "COL_Sole_000")
    size = Vector(col.muproperties.size)
    face = min((col.matrix_world @ Vector((sx * size.x / 2, sy * size.y / 2, sz * size.z / 2))).z
               for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1))
    scene.frame_set(X.FRAME_1)
    up = low(blades + [f"PusherRod_{a:03d}" for a in K.LEG_AZIMUTHS])
    LOG.info("re-import: sole %.4f (want %.4f), collider face %.4f, stowed low %.4f (rim %.4f)", down, K.Z_SOLE_DEPLOYED,
             face, up, K.Z_AFT)
    if abs(down - K.Z_SOLE_DEPLOYED) > 1e-3 or abs(face - K.Z_SOLE_DEPLOYED) > 1e-3 or up < K.Z_AFT:
        raise RuntimeError("re-imported pose does not match the kinematics")


def render_sheet(draft: bool) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    builder.make_materials()
    props = SimpleNamespace(root=None, props={})
    builder.add_reference_props(props)
    refs = P2.add_live_references()
    for holder in refs.values():
        freeze(holder)
    _, found = import_export()
    check_import(found)
    P1.setup_world(scene)
    props.props["ground"].data.materials.append(P1.ground_material())
    props.props["tank"].hide_render = True
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    P1.area_light("Key", polar(17.0, -62.0, 13.0), (0, 0, -1), 6.0, 9000)
    P1.area_light("Fill", polar(18.0, 25.0, 3.0), (0, 0, -2), 12.0, 900)
    P1.area_light("Rim", polar(17.0, 165.0, 12.0), (0, 0, 0), 8.0, 5000)
    P1.area_light("Under", P2.UNDER["m1"][0], (3.6, 0.0, -3.6), 4.0, P2.UNDER["m1"][1])
    scene.frame_set(X.FRAME_0)
    bpy.context.view_layer.update()
    wire = collider_wire(box_of(found, "COL_Sole_000"))
    size = (480, 320) if draft else (960, 640)
    for key, (frame, eye, target, lens, _) in SHOTS.items():
        scene.frame_set(frame)
        wire.hide_render = bpy.data.objects["Under"].hide_render = key != "r3"
        for name in ("x200", "lt2"):
            P2.show(refs[name], key in ("r1", "r2"))
        cam.location = eye
        cam.rotation_euler = (Vector(target) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        scene.render.resolution_x, scene.render.resolution_y = size
        scene.cycles.samples = 12 if draft else 56
        scene.render.filepath = str(RAW / f"{key}.png")
        bpy.ops.render.render(write_still=True)
    name = "raw/draft3_roundtrip.png" if draft else "phase3_roundtrip.png"
    P1.contact_sheet({k: (0, 0, 0, 0, 0, v[-1]) for k, v in SHOTS.items()}, (960, 640), 2, name, 20)


def map_sheet() -> None:
    """Baked maps with the numbers measured from the written PNGs."""
    st = json.loads(BK.STATS.read_text())
    lay, nrm, fin = st["layout"], st["normal"], st["finishes"]

    def region(finish: str, name: str, label: str) -> str:
        v = fin[finish][f"ALR50_{name}"]
        return f"{label}  RGB {v['rgb'][0]} {v['rgb'][1]} {v['rgb'][2]}   smooth {v['a']} ({v['a_p10_p90'][0]}-{v['a_p10_p90'][1]})"

    white = "Restock White"
    tiles = [
        ("restock_white_DIFF", "RESTOCK WHITE  RGB", "format=rgb24", [
            f"UV packing {lay['pack_pct']}%   {lay['islands']} islands   {lay['mean_px_per_m']:.0f} px/m",
            f"overlap {lay['overlap_texels']} texels   mirrored {lay['mirrored_tris']} tris",
            region(white, "CeramicWhite", "Paint"), region(white, "CharcoalTPS", "TPS"), region(white, "SlateGunmetal", "Gunmetal")]),
        ("restock_white_DIFF", "RESTOCK WHITE  SMOOTHNESS ALPHA", "format=rgba,alphaextract,format=rgb24", [
            region(white, "ThermalSole", "Sole"), region(white, "ThermalBulkhead", "Bulkhead"),
            region(white, "SatinSteel", "Sleeve"), region(white, "PolishedChrome", "Chrome rod"),
            f"Chrome covers {fin[white]['ALR50_PolishedChrome']['uv_pct']}% of used texels"]),
        ("NRM", "NORMAL MAP  OpenGL +Y", "format=rgb24", [
            f"non-neutral texels {nrm['non_neutral_pct']}%",
            f"R {nrm['r_range'][0]}-{nrm['r_range'][1]}   (0.5-99.5 pct: {nrm['r_p0.5_p99.5'][0]}-{nrm['r_p0.5_p99.5'][1]})",
            f"G {nrm['g_range'][0]}-{nrm['g_range'][1]}   (0.5-99.5 pct: {nrm['g_p0.5_p99.5'][0]}-{nrm['g_p0.5_p99.5'][1]})",
            f"median {nrm['median'][0]} {nrm['median'][1]} {nrm['median'][2]}"]),
    ] + [(f"{BK.SLUGS[f]}_DIFF", f"{f.upper()}  RGB", "format=rgb24", [
        region(f, "CeramicWhite", "Hull"), region(f, "CharcoalTPS", "TPS"), region(f, "SlateGunmetal", "Mechanisms")])
        for f in list(BK.SLUGS)[1:]]
    w, h, bar = 640, 640, 176
    chains, inputs = [], []
    for i, (stem, title, fmt, lines) in enumerate(tiles):
        inputs += ["-i", str(BK.STAGE / f"alr50_{stem}.png")]
        text = [P1.drawtext(title, f"m{i}t", "16", str(h + 14), 20)] + [
            P1.drawtext(line, f"m{i}l{k}", "16", str(h + 46 + 25 * k), 16, "0xc9ced6") for k, line in enumerate(lines)]
        chains.append(f"[{i}:v]{fmt},scale={w}:{h}:flags=area,pad={w}:{h + bar}:0:0:color=0x1c1f24," + ",".join(text)
                      + f",drawbox=x=0:y=0:w={w}:h={h + bar}:color=0x3a3f47:t=1[v{i}]")
    layout = "|".join(f"{(i % 3) * w}_{(i // 3) * (h + bar)}" for i in range(6))
    graph = ";".join(chains) + ";" + "".join(f"[v{i}]" for i in range(6)) + f"xstack=inputs=6:layout={layout}[out]"
    P1.ffmpeg(*inputs, "-filter_complex", graph, "-map", "[out]", "-frames:v", "1", "-update", "1", str(OUT / "phase3_uv_maps.png"))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="ALR50 %(message)s", stream=sys.stdout)
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    RAW.mkdir(parents=True, exist_ok=True)
    map_sheet()
    if "--sheet-only" not in argv:
        render_sheet("--draft" in argv)
    LOG.info("done")


if __name__ == "__main__":
    main()
