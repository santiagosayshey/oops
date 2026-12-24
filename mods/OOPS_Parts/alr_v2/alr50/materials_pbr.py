"""ReStock-calibrated Principled BSDF v2 look-dev for ALR-50 and its four Concept E finishes.

KSP smoothness alpha s (0-255) maps to Cycles roughness = 1 - s / 255. RGB targets are sRGB codes from
ref/ground_truth.md. Every material exposes two labelled nodes for the Phase 3 bake:
  BAKE_ALBEDO (Mix, colour output) and BAKE_SMOOTHNESS (Math, 0-1); normals bake straight from the BSDF input.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import bpy
import numpy as np

import detail_maps
from mesh_utils import MATERIAL_NAMES

RGB = tuple[float, float, float]
DEFAULT_FINISH = "Restock White"
DUST: RGB = (122, 116, 106)  # dry regolith
BURNISH: RGB = (158, 161, 165)


@dataclass(frozen=True)
class Surface:
    rgb: RGB
    smooth: float  # KSP smoothness alpha, 0-255
    metal: float = 0.0
    brushed: float = 0.0
    wear: float = 0.0  # chamfer burnish strength
    grime: float = 0.55  # crevice darkening
    dust: float = 0.0
    atlas: bool = False
    ao: float = 0.08  # crevice search distance, metres
    burnish: RGB = BURNISH
    plates: float = 1.0  # panel-to-panel tone contrast
    turned: bool = False  # grain follows the Detail UV (lathe and mill direction) instead of the vertical


@dataclass(frozen=True)
class Finish:
    armor: Surface
    metal: Surface
    recess: Surface
    mark: RGB
    extra: dict[str, Surface] = field(default_factory=dict)


SLATE = Surface((103, 104, 107), 112, 0.45, brushed=0.6, wear=0.75, grime=0.75, dust=0.10)
RECESS = Surface((62, 64, 68), 78, 0.25, wear=0.3, grime=0.75, dust=0.12, ao=0.14)
TPS = Surface((52, 53, 56), 35, wear=0.40, grime=0.5, dust=0.14, atlas=True, ao=0.12, burnish=(92, 94, 98))
COMMON = {
    "ALR50_CharcoalTPS": TPS,
    "ALR50_SatinSteel": Surface((147, 149, 152), 130, 0.80, brushed=0.7, wear=0.25, grime=0.6),
    "ALR50_PolishedChrome": Surface((175, 177, 180), 190, 0.95, brushed=0.12, grime=0.35),
    "ALR50_DryFilmPin": Surface((66, 67, 70), 104, 0.55, brushed=0.3, wear=0.65, grime=0.8),
    "ALR50_ThermalSole": Surface((51, 52, 55), 34, wear=0.60, grime=0.35, dust=0.50, ao=0.05, burnish=(112, 113, 116)),
    # engine bay palette = ALR-37 bay_tps / bay_web / bay_gun / bay_cup, the same on every finish
    "ALR50_ThermalBulkhead": Surface((47, 49, 52), 40, wear=0.15, grime=0.50, atlas=True, ao=0.10, burnish=(72, 74, 77)),
    "ALR50_BrushedTitanium": Surface((149, 151, 155), 130, 0.70, brushed=0.8, wear=0.35, grime=0.80, atlas=True, ao=0.09,
                                     burnish=(172, 175, 179), plates=0.5, turned=True),
    "ALR50_SkirtFrame": Surface((74, 76, 80), 100, 0.45, brushed=0.4, wear=0.30, grime=0.75, atlas=True, ao=0.10,
                                burnish=(104, 106, 110), plates=0.8),
    "ALR50_CupLiner": Surface((43, 44, 47), 38, grime=0.40, atlas=True, ao=0.06, plates=2.6),
}
FINISHES: dict[str, Finish] = {
    "Restock White": Finish(
        Surface((193, 194, 193), 50, wear=0.10, grime=0.42, atlas=True, ao=0.16), SLATE, RECESS, (50, 52, 57)),
    "Slate Gunmetal": Finish(
        Surface((106, 107, 110), 111, 0.32, brushed=0.45, wear=0.35, grime=0.55, atlas=True, ao=0.16),
        Surface((92, 94, 98), 112, 0.45, brushed=0.6, wear=0.75, grime=0.75, dust=0.10), RECESS, (145, 147, 148)),
    "Matte Thermal": Finish(
        Surface((51, 53, 57), 35, wear=0.40, grime=0.5, atlas=True, ao=0.16, burnish=(92, 94, 98)),
        Surface((116, 117, 121), 105, 0.50, brushed=0.6, wear=0.45, grime=0.7), RECESS, (116, 117, 121)),
    "Satin Titanium": Finish(
        Surface((146, 145, 142), 118, 0.45, brushed=1.0, wear=0.18, grime=0.6, atlas=True, ao=0.16, plates=1.9),
        Surface((76, 78, 82), 105, 0.40, brushed=0.6, wear=0.6, grime=0.75, dust=0.08), RECESS, (52, 54, 59)),
}


def linear(rgb: RGB) -> tuple[float, float, float, float]:
    r, g, b = ((c / 255 / 12.92 if c <= 10.3 else ((c / 255 + 0.055) / 1.055) ** 2.4) for c in rgb)
    return (r, g, b, 1.0)


class Net:
    """Terse node-graph builder: sockets link, plain values set defaults."""

    def __init__(self, mat: bpy.types.Material) -> None:
        mat.use_nodes = True
        self.tree = mat.node_tree
        self.tree.nodes.clear()

    def node(self, kind: str, inputs: dict[Any, Any] | None = None, **props: Any) -> bpy.types.Node:
        n = self.tree.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        for k, v in (inputs or {}).items():
            self.put(n.inputs[k], v)
        return n

    def put(self, sock: bpy.types.NodeSocket, v: Any) -> None:
        if isinstance(v, bpy.types.NodeSocket):
            self.tree.links.new(v, sock)
        else:
            sock.default_value = v

    def math(self, op: str, *args: Any, clamp: bool = False) -> bpy.types.NodeSocket:
        return self.node("ShaderNodeMath", dict(enumerate(args)), operation=op, use_clamp=clamp).outputs[0]

    def ramp(self, v: Any, a: float, b: float) -> bpy.types.NodeSocket:
        """0 at a, 1 at b, clamped."""
        return self.math("MULTIPLY_ADD", v, 1.0 / (b - a), -a / (b - a), clamp=True)

    def mix(self, fac: Any, a: Any, b: Any, blend: str = "MIX") -> bpy.types.NodeSocket:
        n = self.node("ShaderNodeMix", data_type="RGBA", blend_type=blend, clamp_factor=True)
        for i, v in ((0, fac), (6, a), (7, b)):
            self.put(n.inputs[i], v)
        return n.outputs[2]

    def gray(self, v: Any) -> bpy.types.NodeSocket:
        return self.node("ShaderNodeCombineColor", {0: v, 1: v, 2: v}).outputs[0]

    def noise(self, co: Any, scale: float, detail: float = 2.0) -> bpy.types.NodeSocket:
        return self.node("ShaderNodeTexNoise", {"Vector": co, "Scale": scale, "Detail": detail}).outputs["Fac"]


def _atlas_image() -> bpy.types.Image:
    img = bpy.data.images.load(str(detail_maps.ATLAS), check_existing=True)
    img.colorspace_settings.name = "Non-Color"
    return img


def _build(name: str, sf: Surface, mark: RGB) -> None:
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    g = Net(mat)
    co = g.node("ShaderNodeTexCoord").outputs["Object"]

    # tone: metre-scale paint drift, hand-width mottling, and the grain direction of machined metal
    drift = g.noise(g.node("ShaderNodeMapping", {"Vector": co, "Scale": (0.55, 0.55, 1.9)}).outputs[0], 1.0, 3.0)
    mottle = g.noise(co, 7.0, 3.0)
    tone = g.math("MULTIPLY_ADD", drift, 0.10, 0.95)
    tone = g.math("MULTIPLY", tone, g.math("MULTIPLY_ADD", mottle, 0.06, 0.97))
    rough = g.math("MULTIPLY_ADD", g.math("SUBTRACT", mottle, 0.5), 0.10, 1.0 - sf.smooth / 255.0)
    grain = g.noise(co, 230.0, 1.0)
    height, relief = grain, 0.00010
    if sf.brushed:
        along = co
        if sf.turned:  # metres in the 500 px/m regions: u across the cut, v along it
            k = detail_maps.SIZE / 500.0
            flat = g.node("ShaderNodeUVMap", uv_map=detail_maps.UV_NAME).outputs[0]
            along = g.node("ShaderNodeMapping", {"Vector": g.node("ShaderNodeMapping", {
                "Vector": flat, "Scale": (k, k, 1.0)}).outputs[0], "Rotation": (np.pi / 2, 0.0, 0.0)}).outputs[0]
        lay = g.node("ShaderNodeMapping", {"Vector": along, "Scale": (150.0, 150.0, 3.5)}).outputs[0]
        fine = g.math("SUBTRACT", g.noise(lay, 1.0, 2.0), 0.5)
        lay = g.node("ShaderNodeMapping", {"Vector": along, "Scale": (22.0, 22.0, 0.45)}).outputs[0]
        broad = g.math("SUBTRACT", g.noise(lay, 1.0, 2.0), 0.5)  # rolling-mill bands, readable at VAB distance
        streak = g.math("MULTIPLY_ADD", broad, 0.75, fine)
        tone = g.math("MULTIPLY", tone, g.math("MULTIPLY_ADD", streak, 0.30 * sf.brushed, 1.0))
        rough = g.math("MULTIPLY_ADD", streak, 0.26 * sf.brushed, rough)
        height, relief = streak, 0.00008

    albedo = linear(sf.rgb)
    if sf.atlas:
        uv = g.node("ShaderNodeUVMap", uv_map=detail_maps.UV_NAME).outputs[0]
        tex = g.node("ShaderNodeTexImage", {"Vector": uv}, image=_atlas_image(), interpolation="Cubic")
        paint, relief_map, panel = g.node("ShaderNodeSeparateColor", {0: tex.outputs[0]}).outputs[:3]
        tone = g.math("MULTIPLY", tone, g.math("MULTIPLY_ADD", panel, 0.62 * sf.plates, 1.0 - 0.31 * sf.plates))
        height = g.math("MULTIPLY_ADD", g.math("SUBTRACT", grain, 0.5), 0.010, relief_map)
        relief = detail_maps.HEIGHT_M
        cover = g.math("MULTIPLY", g.ramp(paint, 0.35, 0.65), 0.97)  # even coat; tone drift still runs through it
        if name == MATERIAL_NAMES[0]:
            albedo = g.mix(cover, albedo, linear(mark))
        groove = g.ramp(relief_map, 0.46, 0.16)
        rough = g.math("MULTIPLY_ADD", groove, 0.06, rough)
    color = g.mix(1.0, albedo, g.gray(tone), "MULTIPLY")
    if sf.atlas:
        color = g.mix(g.math("MULTIPLY", groove, 0.60 if name == "ALR50_CharcoalTPS" else 0.85), color, linear(tuple(c * 0.42 for c in sf.rgb)))

    # crevices: grime first, then dry dust that settles only where the occlusion is deep
    ao = g.node("ShaderNodeAmbientOcclusion", {"Distance": sf.ao}, samples=4).outputs["AO"]
    occl = g.math("SUBTRACT", 1.0, ao, clamp=True)
    color = g.mix(g.math("MULTIPLY", occl, sf.grime), color, linear(tuple(c * 0.40 for c in sf.rgb)))
    if sf.dust:
        patch = g.ramp(g.noise(co, 11.0, 4.0), 0.36, 0.62)
        settle = g.math("MULTIPLY", g.ramp(occl, 0.05, 0.38), g.math("MULTIPLY", patch, sf.dust))
        color = g.mix(settle, color, linear(DUST))
        rough = g.math("MULTIPLY_ADD", settle, 0.10, rough)

    # chamfer burnish: only where the rounded normal leaves the face normal, broken up along the edge
    round_n = g.node("ShaderNodeBevel", {"Radius": 0.0032}, samples=4).outputs[0]
    geo = g.node("ShaderNodeNewGeometry")
    delta = g.node("ShaderNodeVectorMath", {0: round_n, 1: geo.outputs["Normal"]}, operation="DISTANCE").outputs["Value"]
    if sf.wear:
        bevel_mask = g.ramp(delta, 0.065, 0.30)
        pointy_mask = g.ramp(geo.outputs["Pointiness"], 0.545, 0.62)
        edge = g.math("MULTIPLY", bevel_mask, g.math("MULTIPLY_ADD", pointy_mask, 0.25, 0.75))
        edge = g.math("MULTIPLY", edge, g.ramp(g.noise(co, 26.0, 3.0), 0.34, 0.60))
        wear = g.math("MULTIPLY", edge, sf.wear)
        color = g.mix(wear, color, linear(sf.burnish))
        rough = g.math("MULTIPLY_ADD", wear, -0.18, rough)

    albedo_node = g.node("ShaderNodeMix", data_type="RGBA", name="BAKE_ALBEDO", label="BAKE_ALBEDO")
    g.put(albedo_node.inputs[0], 0.0)
    g.put(albedo_node.inputs[6], color)
    smooth = g.node("ShaderNodeMath", {0: 1.0, 1: rough}, operation="SUBTRACT", use_clamp=True, name="BAKE_SMOOTHNESS",
                    label="BAKE_SMOOTHNESS").outputs[0]
    bump = g.node("ShaderNodeBump", {"Height": height, "Distance": relief, "Strength": 1.0, "Normal": round_n})
    bsdf = g.node("ShaderNodeBsdfPrincipled", {
        "Base Color": albedo_node.outputs[2], "Roughness": g.math("SUBTRACT", 1.0, smooth), "Metallic": sf.metal,
        "Specular IOR Level": 0.5 if sf.metal > 0.35 else 0.35, "Anisotropic": 0.45 * sf.brushed, "Coat Weight": 0.0,
        "Normal": bump.outputs[0]})
    out = g.node("ShaderNodeOutputMaterial")
    g.put(out.inputs["Surface"], bsdf.outputs[0])


def build_materials(finish_name: str = DEFAULT_FINISH) -> None:
    """Rebuild all shared ALR-50 materials in place, so every mesh switches together."""
    if finish_name not in FINISHES:
        raise KeyError(f"unknown finish {finish_name!r}; expected one of {list(FINISHES)}")
    if not detail_maps.ATLAS.exists():
        detail_maps.paint_atlas()
    fin = FINISHES[finish_name]
    table = {**COMMON, "ALR50_CeramicWhite": fin.armor, "ALR50_SlateGunmetal": fin.metal, "ALR50_DarkRecess": fin.recess,
             **fin.extra}
    for name in MATERIAL_NAMES:
        _build(name, table[name], fin.mark)


def apply_finish(asm: Any, finish_name: str = DEFAULT_FINISH) -> None:
    build_materials(finish_name)
    asm.root["finish"] = finish_name


# --- Live ReStock reference materials -------------------------------------------------------------
def _load_dds(path: Path, normal: bool) -> bpy.types.Image:
    """Load a live DDS in Unity V orientation; DXT5nm normals (X in A, Y in G) decode to OpenGL RGB."""
    raw = bpy.data.images.load(str(path))
    raw.alpha_mode = "CHANNEL_PACKED"
    raw.colorspace_settings.name = "Non-Color"  # keep the stored codes untouched while flipping
    w, h = raw.size
    if not w:
        raise RuntimeError(f"could not read {path}")
    px = np.empty(w * h * 4, np.float32)
    raw.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)[::-1].copy()
    bpy.data.images.remove(raw)
    if normal:
        x, y = px[..., 3] * 2 - 1, px[..., 1] * 2 - 1
        px[..., 0], px[..., 2] = px[..., 3], 0.5 + 0.5 * np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
        px[..., 3] = 1.0
    img = bpy.data.images.new(f"live_{path.stem}", w, h, alpha=True)
    img.alpha_mode = "CHANNEL_PACKED"
    img.colorspace_settings.name = "Non-Color" if normal else "sRGB"
    img.pixels.foreach_set(px.ravel())
    img.pack()
    return img


def restock_material(diffuse: Path, normal: Path, spec: float = 0.35) -> bpy.types.Material:
    """Cycles stand-in for KSP/Bumped Specular: RGB albedo, alpha = smoothness, tangent normal."""
    name = f"ReStock_{diffuse.stem}"
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name)
    g = Net(mat)
    tex = g.node("ShaderNodeTexImage", image=_load_dds(diffuse, False))
    nrm = g.node("ShaderNodeTexImage", image=_load_dds(normal, True))
    bsdf = g.node("ShaderNodeBsdfPrincipled", {
        "Base Color": tex.outputs["Color"], "Roughness": g.math("SUBTRACT", 1.0, tex.outputs["Alpha"], clamp=True),
        "Specular IOR Level": spec, "Normal": g.node("ShaderNodeNormalMap", {"Color": nrm.outputs[0]}).outputs[0]})
    g.put(g.node("ShaderNodeOutputMaterial").inputs["Surface"], bsdf.outputs[0])
    return mat
