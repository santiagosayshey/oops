"""Read-only import of live ReStock .mu parts with their own albedo, smoothness and normals.

Pattern follows parachutes/render_reboot_parity.py and the ALR-12 parity scene. Nothing is
ever written under GameData.
"""

import contextlib
import io
import math
from pathlib import Path

import addon_utils
import bpy
from mathutils import Euler, Matrix, Vector

import kinematics as k

ASSETS = Path(
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets"
)
REF = Path(__file__).resolve().parents[1] / "ref"
RACEWAY_AZ = 45.0  # cable raceways stand ~62 mm proud: park them between the legs


def _image(path, data):
    img = bpy.data.images.load(str(path), check_existing=True)
    img.colorspace_settings.name = "Non-Color" if data else "sRGB"
    img.alpha_mode = "CHANNEL_PACKED"
    return img


def restock_material(name, diffuse, normal, metal, smooth=None):
    """KSP/Bumped Specular stand-in: roughness = 1 - smoothness, as in materials_pbr."""
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Metallic"].default_value = metal
    b.inputs["Specular IOR Level"].default_value = 0.5 if metal else 0.35

    def texture(path, data):
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = _image(path, data)
        if path.suffix == ".dds":  # stored bottom-up; the ref PNG decodes are upright
            uv, mp = nt.nodes.new("ShaderNodeUVMap"), nt.nodes.new("ShaderNodeMapping")
            mp.inputs["Scale"].default_value = (1.0, -1.0, 1.0)
            mp.inputs["Location"].default_value = (0.0, 1.0, 0.0)
            nt.links.new(uv.outputs[0], mp.inputs[0])
            nt.links.new(mp.outputs[0], tex.inputs["Vector"])
        return tex

    d = texture(diffuse, False)
    nt.links.new(d.outputs["Color"], b.inputs["Base Color"])
    inv = nt.nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.inputs[0].default_value = 1.0
    nt.links.new(inv.outputs[0], b.inputs["Roughness"])
    alpha = texture(smooth, True).outputs["Color"] if smooth else d.outputs["Alpha"]
    nt.links.new(alpha, inv.inputs[1])
    n, nm = texture(normal, True), nt.nodes.new("ShaderNodeNormalMap")
    if normal.suffix == ".dds":  # DXT5nm: X in alpha, Y in green
        sep, comb = nt.nodes.new("ShaderNodeSeparateColor"), nt.nodes.new("ShaderNodeCombineColor")
        nt.links.new(n.outputs["Color"], sep.inputs[0])
        nt.links.new(n.outputs["Alpha"], comb.inputs[0])
        nt.links.new(sep.outputs[1], comb.inputs[1])
        comb.inputs[2].default_value = 0.97
        nt.links.new(comb.outputs[0], nm.inputs["Color"])
    else:
        nt.links.new(n.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    return m


def import_part(rel):
    """Import one .mu, zero its stored root offset, return (root, visible meshes)."""
    if not addon_utils.check("io_object_mu")[1]:
        addon_utils.enable("io_object_mu")
    from io_object_mu.import_mu import import_mu

    before = set(bpy.data.objects)
    with contextlib.redirect_stdout(io.StringIO()):
        root = import_mu(bpy.context.scene.collection, str(ASSETS / rel), False, False)[0]
    root.location = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    meshes = []
    for o in [o for o in bpy.data.objects if o not in before]:
        if o.type != "MESH":
            continue
        if "collider" in o.name.lower():
            o.hide_render = True
        else:
            meshes.append(o)
    return root, meshes


def bounds(objs):
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    pts = [o.evaluated_get(dg).matrix_world @ v.co for o in objs for v in o.data.vertices]
    return Vector(map(min, zip(*pts))), Vector(map(max, zip(*pts)))


def _assign(obj, mat):
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def tank_stack(count):
    """count white 1.875 m ReStock tanks standing on the collar's upper node."""
    folder = ASSETS / "FuelTank"
    skin = restock_material("live_tank1875", folder / "restock-fueltank-1875-1.dds",
                            folder / "restock-fueltank-1875-1-n.dds", 0.0)
    caps = restock_material("live_tank1875_cap", folder / "restock-fueltank-1875-endcaps-1.dds",
                            folder / "restock-fueltank-1875-endcaps-1-n.dds", 0.20)
    base, out = k.Z_NODE, []
    for _ in range(count):
        root, meshes = import_part("FuelTank/restock-fueltank-1875-2.mu")
        keep = []
        for o in meshes:
            if "Grey" in o.name or "Orange" in o.name:
                o.hide_render = True
            else:
                _assign(o, caps if "Cap" in o.name else skin)
                keep.append(o)
        root.rotation_mode = "QUATERNION"
        skin_mesh = next(o for o in keep if "Cap" not in o.name)
        far = max((skin_mesh.matrix_world @ v.co for v in skin_mesh.data.vertices),
                  key=lambda p: math.hypot(p.x, p.y))
        turn = math.radians(RACEWAY_AZ) - math.atan2(far.y, far.x)
        root.matrix_world = Matrix.Rotation(turn, 4, "Z") @ root.matrix_world
        lo, hi = bounds(keep)
        root.location.z += base - lo.z
        base += hi.z - lo.z
        out += keep
    bpy.context.view_layer.update()
    return out


class LiveLeg:
    """Live LT-1 / LT-2 at in-game scale, posed by its own Deploy clip and stood on the deck."""

    SPECS = {  # file, root tilt that levels the deployed foot, (stowed, deployed) frames
        "LT-1": ("Ground/restock-leg-2.mu", 22.0, (1, 55)),
        "LT-2": ("Ground/restock-leg-3.mu", 35.0, (1, 56)),
    }
    SCALE = 1.25  # live .cfg rescaleFactor

    def __init__(self, name):
        rel, tilt, self.frames = self.SPECS[name]
        self.name, self.tilt = name, (math.radians(tilt), 0.0, 0.0)
        self.root, self.meshes = import_part(rel)
        mat = restock_material("live_restock_legs", REF / "restock-legs-1-rgb.png",
                               REF / "restock-legs-1-n-rgb.png", 0.35,
                               REF / "restock-legs-1-smoothness.png")
        for o in self.meshes:
            _assign(o, mat)
        for o in [self.root, *self.root.children_recursive]:
            if o.animation_data:
                for track in o.animation_data.nla_tracks:
                    track.mute = False
                    for strip in track.strips:
                        strip.extrapolation = "HOLD"

    def place(self, xy, turn_deg, deck_z, deployed):
        bpy.context.scene.frame_set(self.frames[1 if deployed else 0])
        rot = Matrix.Rotation(math.radians(turn_deg), 4, "Z") @ Euler(self.tilt).to_matrix().to_4x4()
        self.root.rotation_mode = "QUATERNION"
        self.root.matrix_world = rot @ Matrix.Scale(self.SCALE, 4)
        lo, hi = bounds(self.meshes)
        self.root.location = (xy[0] - (lo.x + hi.x) / 2, xy[1] - (lo.y + hi.y) / 2, deck_z - lo.z)
        bpy.context.view_layer.update()

    def show(self, on):
        for o in self.meshes:
            o.hide_render = not on
