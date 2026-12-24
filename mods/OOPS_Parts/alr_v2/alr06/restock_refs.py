"""Read-only live ReStock references: 0.625 m tank, 48-7S Spark, LT-05 and LT-1."""

from __future__ import annotations

import contextlib
import io
import math
from pathlib import Path

import addon_utils
import bpy
from mathutils import Matrix, Vector

import materials_pbr

ASSETS = Path("/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets")
REF = Path(__file__).resolve().parents[1] / "ref"
# Basic Spark variant only: its stack node is at -0.400 m but the bell itself ends at -0.324 m.
SPARK_KEEP = ("625Structure 1", "CylTop005", "CylTop006", "CylBot005", "CylBot006", "DeformSpark", "EngineSpark", "EngineCore")


def _image(path, data):
    img = bpy.data.images.load(str(path), check_existing=True)
    img.colorspace_settings.name = "Non-Color" if data else "sRGB"
    img.alpha_mode = "CHANNEL_PACKED"
    return img


def shader(name, diff, normal, metal, smooth=None):
    """KSP/Bumped Specular stand-in: roughness = 1 - smoothness, as in materials_pbr."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    g = materials_pbr._Graph(mat.node_tree)
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Metallic"].default_value = metal
    b.inputs["Specular IOR Level"].default_value = 0.5 if metal else 0.35

    def tex(path, data):
        n = g.node("TexImage", image=_image(path, data))
        if path.suffix == ".dds":  # stored bottom-up; the ref/ PNG decodes are already upright
            uv = g.node("UVMap").outputs[0]
            g.put(n.inputs[0], g.node("Mapping", {"Vector": uv, "Scale": (1, -1, 1), "Location": (0, 1, 0)}).outputs[0])
        return n

    d = tex(diff, False)
    g.put(b.inputs["Base Color"], d.outputs["Color"])
    alpha = tex(smooth, True).outputs["Color"] if smooth else d.outputs["Alpha"]
    g.put(b.inputs["Roughness"], g.math("SUBTRACT", 1.0, alpha))
    n = tex(normal, True)
    color = n.outputs["Color"]
    if normal.suffix == ".dds":  # DXT5nm: X in alpha, Y in green
        green = g.node("SeparateColor", {0: color}).outputs[1]
        color = g.node("CombineColor", {0: n.outputs["Alpha"], 1: green, 2: 0.97}).outputs[0]
    g.put(b.inputs["Normal"], g.node("NormalMap", {"Color": color}).outputs[0])
    return mat


def load(rel):
    if not addon_utils.check("io_object_mu")[1]:
        addon_utils.enable("io_object_mu")
    from io_object_mu.import_mu import import_mu

    before = set(bpy.data.objects)
    with contextlib.redirect_stdout(io.StringIO()):
        root = import_mu(bpy.context.scene.collection, str(ASSETS / rel), False, False)[0]
    root.location = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    return root, [o for o in bpy.data.objects if o not in before and o.type == "MESH"]


def bounds(meshes):
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ v.co for o in meshes for v in o.data.vertices]
    return Vector(map(min, zip(*pts, strict=True))), Vector(map(max, zip(*pts, strict=True)))


def _keep(meshes, test, mat):
    out = []
    for o in meshes:
        if test(o.name):
            o.data.materials.clear()
            o.data.materials.append(mat)
            out.append(o)
        else:
            bpy.data.objects.remove(o)
    return out


def tank():
    """Oscar-family 0.625 m tank (0.71 m tall), white variant, seated on the Z = 0 seam."""
    d = ASSETS / "FuelTank"
    mat = shader("live_tank", d / "restock-fueltank-0625-1-white.dds", d / "restock-fueltank-0625-1-n.dds", 0.0)
    root, meshes = load("FuelTank/restock-fueltank-0625-3.mu")
    meshes = _keep(meshes, lambda n: "White" in n, mat)
    root.location.z = -bounds(meshes)[0].z
    return meshes


def spark():
    d = ASSETS / "Engine"
    mat = shader("live_spark", d / "restock-engine-spark-1.dds", d / "restock-engine-spark-1-n.dds", materials_pbr.METAL)
    _, meshes = load("Engine/restock-engine-spark-1.mu")
    return _keep(meshes, lambda n: n.startswith(SPARK_KEEP), mat)


class LiveLeg:
    """Live landing leg at in-game scale, posed by its own deploy clip and stood on the ground."""

    def __init__(self, rel, scale, tilt_deg, last_frame, turn0):
        self.root, meshes = load(rel)
        mat = bpy.data.materials.get("live_legs") or shader(
            "live_legs", REF / "restock-legs-1-rgb.png", REF / "restock-legs-1-n-rgb.png", materials_pbr.METAL, REF / "restock-legs-1-smoothness.png"
        )  # fmt: skip
        self.meshes = _keep(meshes, lambda n: "gold" not in n and "silver" not in n, mat)
        self.base = Matrix.Rotation(math.radians(tilt_deg), 4, "X") @ self.root.matrix_world.to_3x3().to_4x4()
        self.scale, self.last, self.turn0 = scale, last_frame, turn0
        self.moving = [o for o in [self.root, *self.root.children_recursive] if o.animation_data]
        for o in self.moving:
            for tr in o.animation_data.nla_tracks:
                for st in tr.strips:
                    st.extrapolation = "HOLD"

    def _mute(self, on):
        for o in self.moving:
            for tr in o.animation_data.nla_tracks:
                tr.mute = on

    def place(self, xy, face_deg, ground, deployed):
        """Stand the leg's footpad on ``xy`` with its outboard side facing ``face_deg`` azimuth."""
        self._mute(False)
        bpy.context.scene.frame_set(self.last if deployed else 1)
        held = [o.matrix_basis.copy() for o in self.moving]
        self._mute(True)  # freeze the pose so the scene frame can drive another clip
        for o, m in zip(self.moving, held, strict=True):
            o.matrix_basis = m
        turn = Matrix.Rotation(math.radians(face_deg - self.turn0), 4, "Z")
        self.root.matrix_world = turn @ self.base @ Matrix.Scale(self.scale, 4)
        lo, _ = bounds(self.meshes)
        f0, f1 = bounds([o for o in self.meshes if "foot" in o.name])
        self.root.location = (xy[0] - (f0.x + f1.x) / 2, xy[1] - (f0.y + f1.y) / 2, ground - lo.z)
        bpy.context.view_layer.update()

    def show(self, on):
        for o in self.meshes:
            o.hide_render = not on
