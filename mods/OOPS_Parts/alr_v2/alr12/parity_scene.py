"""Read-only import of live ReStock .mu parts with their genuine albedo, smoothness and normals."""

from __future__ import annotations

import contextlib
import io
from pathlib import Path

import addon_utils
import bpy
from mathutils import Euler, Matrix, Vector

import kinematics as K

ASSETS = Path("/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets")
REF = Path(__file__).resolve().parents[1] / "ref"


def _image(path: Path, data: bool) -> bpy.types.Image:
    img = bpy.data.images.load(str(path), check_existing=True)
    img.colorspace_settings.name = "Non-Color" if data else "sRGB"
    img.alpha_mode = "CHANNEL_PACKED"
    return img


def restock_material(name: str, diff: Path, normal: Path, metal: float, smooth: Path | None = None) -> bpy.types.Material:
    """Principled stand-in for KSP/Bumped Specular. Smoothness = separate PNG, or the diffuse alpha."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Metallic"].default_value = metal
    b.inputs["Specular IOR Level"].default_value = 0.5 if metal else 0.35
    def flipped(tex: bpy.types.Node, path: Path) -> None:
        """KSP .dds files are stored bottom-up; mirror V (the ref PNG decodes are already upright)."""
        if path.suffix == ".dds":
            uv, mp = nt.nodes.new("ShaderNodeUVMap"), nt.nodes.new("ShaderNodeMapping")
            mp.inputs["Scale"].default_value, mp.inputs["Location"].default_value = (1.0, -1.0, 1.0), (0.0, 1.0, 0.0)
            nt.links.new(uv.outputs[0], mp.inputs[0])
            nt.links.new(mp.outputs[0], tex.inputs["Vector"])

    d = nt.nodes.new("ShaderNodeTexImage")
    flipped(d, diff)
    d.image = _image(diff, False)
    nt.links.new(d.outputs["Color"], b.inputs["Base Color"])
    inv = nt.nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.inputs[0].default_value = 1.0
    nt.links.new(inv.outputs[0], b.inputs["Roughness"])
    if smooth:
        s = nt.nodes.new("ShaderNodeTexImage")
        s.image = _image(smooth, True)
        nt.links.new(s.outputs["Color"], inv.inputs[1])
    else:
        nt.links.new(d.outputs["Alpha"], inv.inputs[1])
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = _image(normal, True)
    flipped(n, normal)
    nm = nt.nodes.new("ShaderNodeNormalMap")
    if normal.suffix == ".dds":       # DXT5nm: X in alpha, Y in green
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


def import_part(rel: str) -> tuple[bpy.types.Object, list[bpy.types.Object]]:
    """Import one live .mu, zero its stored root offset, and return (root, render meshes)."""
    if not addon_utils.check("io_object_mu")[1]:
        addon_utils.enable("io_object_mu")
    from io_object_mu.import_mu import import_mu
    before = set(bpy.data.objects)
    with contextlib.redirect_stdout(io.StringIO()):
        root = import_mu(bpy.context.scene.collection, str(ASSETS / rel), False, False)[0]
    root.location = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    return root, [o for o in bpy.data.objects if o not in before and o.type == "MESH"]


def bounds(objs: list[bpy.types.Object]) -> tuple[Vector, Vector]:
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    pts = [o.evaluated_get(dg).matrix_world @ v.co for o in objs for v in o.data.vertices]
    return Vector(map(min, zip(*pts))), Vector(map(max, zip(*pts)))


def _assign(objs: list[bpy.types.Object], mat: bpy.types.Material) -> None:
    for o in objs:
        o.data.materials.clear()
        o.data.materials.append(mat)


def tank() -> list[bpy.types.Object]:
    """Live FL-T400 (white), seated on the collar seam."""
    root, meshes = import_part("FuelTank/restock-fueltank-125-2.mu")
    _assign(meshes, restock_material("live_fl_t400", ASSETS / "FuelTank/restock-fueltank-125-1-white.dds",
                                     REF / "restock-fueltank-125-1-n-rgb.png" if (REF / "restock-fueltank-125-1-n-rgb.png").exists()
                                     else ASSETS / "FuelTank/restock-fueltank-125-1-n.dds", 0.0))
    lo, _ = bounds(meshes)
    root.location.z += K.TANK_Z0 - lo.z
    meshes[0].name = "RefTank"
    return meshes


def terrier() -> list[bpy.types.Object]:
    """Live LV-909 Basic variant on the bottom node; other variants removed."""
    root, meshes = import_part("Engine/restock-engine-terrier-1.mu")
    keep = ("Engine\u2227", "EngineCore909\u2227", "Frame 2\u2227", "Frame_MLI\u2227")
    out = []
    for o in meshes:
        if o.name in keep:
            out.append(o)
        else:
            bpy.data.objects.remove(o)
    e = ASSETS / "Engine"
    mat = restock_material("live_terrier", e / "restock-engine-125-revised-1.dds", e / "restock-engine-125-revised-1-n.dds", 0.35)
    mli = restock_material("live_terrier_mli", e / "restock-engine-125-additional-3.dds", e / "restock-engine-125-additional-3-n.dds", 0.35)
    for o in out:
        _assign([o], mli if "MLI" in o.name else mat)
    root.location.z = K.NODE_BOTTOM_Z
    return out


class LiveLeg:
    """Live LT-1 / LT-2 at in-game scale, posed by its own Deploy clip and stood on the deck."""

    def __init__(self, rel: str, scale: float, tilt: tuple[float, float, float], frames: tuple[float, float]) -> None:
        self.root, self.meshes = import_part(rel)
        _assign(self.meshes, _legs_material())
        self.scale, self.tilt, self.frames = scale, tilt, frames
        for o in [self.root, *self.root.children_recursive]:
            if o.animation_data:
                for tr in o.animation_data.nla_tracks:
                    tr.mute = False
                    for st in tr.strips:
                        st.extrapolation = "HOLD"

    def place(self, xy: tuple[float, float], turn: float, deck_z: float, deployed: bool) -> None:
        bpy.context.scene.frame_set(round(self.frames[1 if deployed else 0]))
        rot = Matrix.Rotation(turn, 4, "Z") @ Euler(self.tilt).to_matrix().to_4x4()
        self.root.rotation_mode = "QUATERNION"
        self.root.matrix_world = rot @ Matrix.Scale(self.scale, 4)
        lo, hi = bounds(self.meshes)
        self.root.location = (xy[0] - (lo.x + hi.x) / 2, xy[1] - (lo.y + hi.y) / 2, deck_z - lo.z)
        bpy.context.view_layer.update()

    def show(self, on: bool) -> None:
        for o in self.meshes:
            o.hide_render = not on


def _legs_material() -> bpy.types.Material:
    return bpy.data.materials.get("live_restock_legs") or restock_material(
        "live_restock_legs", REF / "restock-legs-1-rgb.png", REF / "restock-legs-1-n-rgb.png", 0.35, REF / "restock-legs-1-smoothness.png")
