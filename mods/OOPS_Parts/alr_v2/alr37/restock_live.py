"""Read-only import of live ReStock .mu parts with their own .dds albedo, smoothness and normals."""
import contextlib
import io
import math
from pathlib import Path

import addon_utils
import bpy
from materials_pbr import Net
from mathutils import Matrix, Vector

ASSETS = Path("/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets")


def _img(path, data):
    img = bpy.data.images.load(str(path), check_existing=True)
    img.colorspace_settings.name = "Non-Color" if data else "sRGB"
    img.alpha_mode = "CHANNEL_PACKED"
    return img


def material(name, stem, metal):
    """KSP/Bumped Specular stand-in: roughness = 1 - alpha, DXT5nm normal (X in A, Y in G)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    g = Net(mat)
    out, b = g.n("ShaderNodeOutputMaterial"), g.n("ShaderNodeBsdfPrincipled", {"Metallic": metal})
    b.inputs["Specular IOR Level"].default_value = 0.5 if metal >= 0.2 else 0.35
    g.t.links.new(b.outputs[0], out.inputs[0])
    # .dds rows are stored bottom-up
    vec = g.n("ShaderNodeMapping", {"Vector": g.n("ShaderNodeUVMap").outputs[0], "Scale": (1, -1, 1), "Location": (0, 1, 0)}).outputs[0]
    d = g.n("ShaderNodeTexImage", {"Vector": vec}, image=_img(ASSETS / f"{stem}.dds", False))
    g.set(b.inputs["Base Color"], d.outputs[0])
    g.set(b.inputs["Roughness"], g.m("SUBTRACT", 1.0, d.outputs[1], clamp=True))
    n = g.n("ShaderNodeTexImage", {"Vector": vec}, image=_img(ASSETS / f"{stem}-n.dds", True))
    gy = g.n("ShaderNodeSeparateColor", {0: n.outputs[0]}).outputs[1]
    rgb = g.n("ShaderNodeCombineColor", {0: n.outputs[1], 1: gy, 2: 0.97}).outputs[0]
    g.set(b.inputs["Normal"], g.n("ShaderNodeNormalMap", {"Color": rgb}).outputs[0])
    return mat


def part(rel, keep, mat, scale=1.0):
    """Import one .mu, zero its stored root offset, keep only the named meshes. Returns (root, meshes)."""
    if not addon_utils.check("io_object_mu")[1]:
        addon_utils.enable("io_object_mu")
    from io_object_mu.import_mu import import_mu
    coll = bpy.data.collections.new(Path(rel).stem)
    bpy.context.scene.collection.children.link(coll)
    with contextlib.redirect_stdout(io.StringIO()):
        root = import_mu(coll, str(ASSETS / rel), False, False)[0]
    root.location = (0, 0, 0)
    fam = [root, *root.children_recursive]
    acts = [o for o in fam if o.animation_data]
    if acts:                    # freeze the live deploy clip at its last (deployed) key
        ends = [o.animation_data.action.frame_range[1] for o in acts if o.animation_data.action]
        ends += [st.frame_end for o in acts for tr in o.animation_data.nla_tracks for st in tr.strips]
        bpy.context.scene.frame_set(int(max(ends or [1])))
        frozen = [(o, o.matrix_basis.copy()) for o in acts]
        for o, mb in frozen:
            o.animation_data_clear()
            o.matrix_basis = mb
    root.scale = (scale,) * 3
    meshes = []
    for o in fam:
        base = o.name.split(".")[0].rstrip("\u2227")      # importer marks shared names
        ok = o.type == "MESH" and "ollider" not in base.lower() and (keep is None or base in ((keep,) if isinstance(keep, str) else keep))
        o.hide_render = not ok
        if ok:
            o.data.materials.clear()
            o.data.materials.append(mat)
            meshes.append(o)
    bpy.context.view_layer.update()
    if not meshes:
        raise RuntimeError(f"{rel}: no mesh named {keep}: {[o.name for o in fam]}")
    return root, meshes


def bounds(objs):
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ v.co for o in objs for v in o.data.vertices]
    return Vector(map(min, zip(*pts))), Vector(map(max, zip(*pts)))


def stand(root, meshes, xy, z, yaw=0.0):
    """Turn about the vertical, centre on xy, put the lowest vertex at z. Returns the height."""
    root.matrix_world = Matrix.Rotation(math.radians(yaw), 4, "Z") @ root.matrix_world
    lo, hi = bounds(meshes)
    root.matrix_world = Matrix.Translation((xy[0] - (lo.x + hi.x) / 2, xy[1] - (lo.y + hi.y) / 2, z - lo.z)) @ root.matrix_world
    bpy.context.view_layer.update()
    return hi.z - lo.z
