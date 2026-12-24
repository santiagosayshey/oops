"""ALR-12 look-dev and bake source: ReStock-calibrated PBR for the four Concept E finishes (Blender 4.2).

Albedo is authored in sRGB 0-255 and smoothness in 0-255 exactly as it will land in the KSP
_MainTex RGB / A channels; roughness = 1 - smoothness / 255, the same rule used for the live ReStock maps.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
from pathlib import Path
import subprocess

import bpy

import kinematics as K

TEX = Path(__file__).resolve().parent / "textures"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf"
FINISHES = ("SlateGunmetal", "RestockWhite", "MatteThermal", "SatinTitanium")
RGB = tuple[int, int, int]


@dataclass(frozen=True)
class Surf:
    """One surface: albedo (sRGB), smoothness (0-255), metallic, and detail amounts."""

    rgb: RGB
    smooth: float
    metal: float = 0.0
    grain: float = 0.05        # brushed albedo / roughness variation
    wear: float = 0.0          # sharp-edge wear strength
    wear_rgb: RGB = (150, 153, 157)
    ao: float = 0.55
    round_mm: float = 2.4      # shader-rounded edge radius
    axis: str = "Z"            # brushing runs around this axis
    aniso: float = 0.0
    dust: float = 0.0


SLATE = Surf((107, 109, 111), 116, 0.35, grain=0.07, wear=0.60)
MECH = Surf((100, 102, 105), 122, 0.35, grain=0.07, wear=0.65)
RECESS = Surf((56, 58, 61), 55, 0.10, grain=0.04)
BASE = {
    "rubber": Surf((41, 42, 44), 24, grain=0.05, ao=0.75, round_mm=0.0),
    "tread": Surf((42, 43, 45), 22, grain=0.09, ao=0.6, dust=0.10),
    "titanium": Surf((150, 150, 148), 189, 0.70, grain=0.025, wear=0.2, wear_rgb=(165, 166, 166), aniso=0.45),
    "steel": Surf((78, 80, 84), 128, 0.45, wear=0.5),
    "pin": Surf((47, 48, 52), 120, 0.35, grain=0.03),                 # MoS2 dry-film lubricant
    "hose": Surf((47, 49, 52), 66, 0.15, grain=0.0),
    "foot": Surf((96, 98, 101), 88, 0.30, grain=0.07, wear=0.60, dust=0.10),
    "foot_rec": Surf((66, 68, 71), 62, 0.15, grain=0.07, dust=0.14),
    "recess": RECESS,
}
WHITE = Surf((193, 194, 193), 49, grain=0.022, wear=0.22, wear_rgb=(128, 130, 132), ao=0.45)
THERMAL = Surf((51, 54, 60), 36, grain=0.045, wear=0.18, wear_rgb=(92, 94, 98))
SATIN = Surf((160, 161, 162), 119, 0.75, grain=0.07, wear=0.25, wear_rgb=(172, 174, 177), aniso=0.3)
DARK_TI = Surf((114, 115, 117), 104, 0.50, wear=0.35, wear_rgb=(146, 147, 149))
SLATE_DK = Surf((76, 79, 84), 98, 0.30, wear=0.45, wear_rgb=(128, 131, 135))

# slot -> surface per finish; "trim" (band edge seams) and "ink" (stencil) are flat colours.
FINISH: dict[str, dict] = {
    "SlateGunmetal": {"shell": SLATE, "barrel": SLATE, "mech": MECH, "band": Surf((144, 147, 151), 70, 0.10, grain=0.03, wear=0.2),
                      "trim": (70, 73, 77), "ink": (36, 38, 42)},
    "RestockWhite": {"shell": WHITE, "barrel": WHITE, "mech": MECH, "band": WHITE, "trim": (52, 54, 58), "ink": (44, 46, 50)},
    "MatteThermal": {"shell": THERMAL, "barrel": THERMAL, "mech": DARK_TI, "band": Surf((78, 80, 85), 40, grain=0.04),
                     "trim": (34, 36, 39), "ink": (168, 170, 172),
                     "titanium": Surf((124, 124, 123), 118, 0.65, grain=0.05, aniso=0.4),
                     "foot": Surf((82, 84, 88), 78, 0.28, grain=0.07, wear=0.45, wear_rgb=(120, 123, 127), dust=0.10)},
    "SatinTitanium": {"shell": SATIN, "barrel": SATIN, "mech": SLATE_DK, "band": Surf((76, 79, 84), 82, 0.15, grain=0.03),
                      "trim": (50, 52, 56), "ink": (176, 178, 180),
                      "recess": Surf((70, 72, 76), 62, 0.15, grain=0.04)},
}


def lin(c: float) -> float:
    s = c / 255.0
    return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4


def rgba(c: RGB) -> tuple[float, float, float, float]:
    return (lin(c[0]), lin(c[1]), lin(c[2]), 1.0)


def stencil_mask() -> bpy.types.Image:
    """White-on-black barrel stencil (u along the barrel, v around it), drawn with ffmpeg drawtext."""
    TEX.mkdir(exist_ok=True)
    path = TEX / "alr12_stencil_mask.png"
    w, h = 1500, 1110
    def t(s: str, x: str, y: int, size: int) -> str:
        return f"drawtext=fontfile={FONT}:expansion=none:text='{s}':x={x}:y={y}:fontsize={size}:fontcolor=white"
    def box(x: int, y: int, bw: int, bh: int) -> str:
        return f"drawbox=x={x}:y={y}:w={bw}:h={bh}:color=white:t=fill"
    chain = ",".join([
        t("ALR-12", "(w-tw)/2", 330, 330), t("OOPS AEROSPACE  1.25 M GEAR", "(w-tw)/2", 690, 70),
        box(200, 645, 1100, 9), box(140, 40, 9, 130), box(1351, 40, 9, 130), box(140, 940, 9, 130), box(1351, 940, 9, 130),
        box(744, 60, 12, 90), box(700, 99, 100, 12)])
    subprocess.run(["/usr/bin/ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=black:s={w}x{h}", "-vf", chain,
                    "-frames:v", "1", str(path)], check=True)
    img = bpy.data.images.load(str(path), check_existing=True)
    img.colorspace_settings.name = "Non-Color"
    return img


class Graph:
    """Tiny node-graph builder: every helper returns an output socket."""

    def __init__(self, mat: bpy.types.Material) -> None:
        mat.use_nodes = True
        self.nt = mat.node_tree
        self.bsdf = self.nt.nodes["Principled BSDF"]
        self.obj = self.node("ShaderNodeTexCoord").outputs["Object"]

    def node(self, kind: str, **attrs) -> bpy.types.Node:
        n = self.nt.nodes.new(kind)
        for k, v in attrs.items():
            setattr(n, k, v)
        return n

    def plug(self, sock: bpy.types.NodeSocket, value) -> None:
        if isinstance(value, bpy.types.NodeSocket):
            self.nt.links.new(value, sock)
        else:
            sock.default_value = value

    def math(self, op: str, a, b=0.0, clamp: bool = False) -> bpy.types.NodeSocket:
        n = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        self.plug(n.inputs[0], a)
        self.plug(n.inputs[1], b)
        return n.outputs[0]

    def ramp(self, x, lo: float, hi: float) -> bpy.types.NodeSocket:
        n = self.node("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
        self.plug(n.inputs["Value"], x)
        n.inputs["From Min"].default_value, n.inputs["From Max"].default_value = lo, hi
        return n.outputs["Result"]

    def mix(self, fac, a, b, blend: str = "MIX") -> bpy.types.NodeSocket:
        n = self.node("ShaderNodeMix", data_type="RGBA", blend_type=blend)
        self.plug(n.inputs["Factor"], fac)
        cols = [s for s in n.inputs if s.type == "RGBA"]
        self.plug(cols[0], a)
        self.plug(cols[1], b)
        return next(s for s in n.outputs if s.type == "RGBA")

    def noise(self, scale: tuple[float, float, float], detail: float = 3.0) -> bpy.types.NodeSocket:
        mp = self.node("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = scale
        self.plug(mp.inputs["Vector"], self.obj)
        n = self.node("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = 1.0
        n.inputs["Detail"].default_value = detail
        self.plug(n.inputs["Vector"], mp.outputs["Vector"])
        return n.outputs["Fac"]


def _surface(name: str, s: Surf) -> tuple[bpy.types.Material, Graph, bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """Shared recipe: brushed grain, soft blotches, AO crevices, worn CNC edges, rounded edge normals."""
    m = bpy.data.materials.new(name)
    g = Graph(m)
    b = g.bsdf
    fine = {"Z": (9.0, 9.0, 420.0), "ISO": (160.0, 160.0, 160.0)}[s.axis]
    grain = g.math("SUBTRACT", g.noise(fine), 0.5)
    blot = g.math("SUBTRACT", g.noise((13.0, 13.0, 8.0), 4.0), 0.5)
    vary = g.math("ADD", g.math("MULTIPLY", grain, s.grain * 3.0), g.math("MULTIPLY", blot, s.grain * 2.6))
    gain = g.math("ADD", vary, 1.0)
    grey = g.node("ShaderNodeCombineColor")
    for i in range(3):
        g.plug(grey.inputs[i], gain)
    col = g.mix(1.0, rgba(s.rgb), grey.outputs[0], "MULTIPLY")
    rough = g.math("SUBTRACT", 1.0 - s.smooth / 255.0, g.math("MULTIPLY", vary, 0.8))
    if s.dust:
        up = g.node("ShaderNodeSeparateXYZ")
        g.plug(up.inputs[0], g.node("ShaderNodeNewGeometry").outputs["Normal"])
        speck = g.ramp(g.noise((55.0, 55.0, 55.0), 6.0), 0.42, 0.72)
        fac = g.math("MULTIPLY", g.math("MULTIPLY", speck, g.math("ADD", g.math("MULTIPLY", up.outputs[2], 0.5), 0.5)), s.dust * 2.2)
        col = g.mix(fac, col, rgba((134, 131, 126)))
        rough = g.math("ADD", rough, g.math("MULTIPLY", fac, 0.4))
    ao = g.node("ShaderNodeAmbientOcclusion", samples=4)
    ao.inputs["Distance"].default_value = 0.028
    dark = g.math("MULTIPLY", g.math("SUBTRACT", 1.0, ao.outputs["AO"]), s.ao, clamp=True)
    col = g.mix(dark, col, rgba((24, 25, 27)))
    if s.wear:
        bev = g.node("ShaderNodeBevel", samples=4)
        bev.inputs["Radius"].default_value = 0.0032
        d = g.node("ShaderNodeVectorMath", operation="DOT_PRODUCT")
        g.plug(d.inputs[0], bev.outputs["Normal"])
        g.plug(d.inputs[1], g.node("ShaderNodeNewGeometry").outputs["Normal"])
        edge = g.ramp(g.math("SUBTRACT", 1.0, d.outputs["Value"]), 0.065, 0.30)
        chip = g.ramp(g.noise((70.0, 70.0, 70.0), 5.0), 0.38, 0.62)
        fac = g.math("MULTIPLY", g.math("MULTIPLY", edge, chip), s.wear)
        col = g.mix(fac, col, rgba(s.wear_rgb))
        rough = g.math("SUBTRACT", rough, g.math("MULTIPLY", fac, 0.12))
    b.inputs["Metallic"].default_value = s.metal
    b.inputs["Specular IOR Level"].default_value = 0.5 if s.metal else 0.35
    b.inputs["Coat Weight"].default_value = 0.0
    b.inputs["Anisotropic"].default_value = s.aniso
    bump = g.node("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.12
    bump.inputs["Distance"].default_value = 0.0006
    g.plug(bump.inputs["Height"], grain)
    if s.round_mm:
        rnd = g.node("ShaderNodeBevel", samples=4)
        rnd.inputs["Radius"].default_value = s.round_mm / 1000.0
        g.plug(bump.inputs["Normal"], rnd.outputs["Normal"])
    g.plug(b.inputs["Normal"], bump.outputs["Normal"])
    g.plug(b.inputs["Base Color"], col)
    g.plug(b.inputs["Roughness"], rough)
    return m, g, col, rough


def _relief(g: Graph, height: bpy.types.NodeSocket) -> None:
    """Stack real relief (height in metres) on top of the surface normal."""
    b = g.node("ShaderNodeBump")
    b.inputs["Strength"].default_value, b.inputs["Distance"].default_value = 1.0, 1.0
    g.plug(b.inputs["Height"], height)
    cur = g.bsdf.inputs["Normal"]
    g.plug(b.inputs["Normal"], cur.links[0].from_socket)
    g.plug(cur, b.outputs["Normal"])


def _xyz(g: Graph) -> list[bpy.types.NodeSocket]:
    n = g.node("ShaderNodeSeparateXYZ")
    g.plug(n.inputs[0], g.obj)
    return list(n.outputs)


def _frame_line(g: Graph, u, v, hu: float, hv: float, w: float) -> bpy.types.NodeSocket:
    """1 on a rectangular scribe line of half-width w around half extents (hu, hv)."""
    q = g.math("MAXIMUM", g.math("SUBTRACT", g.math("ABSOLUTE", u), hu), g.math("SUBTRACT", g.math("ABSOLUTE", v), hv))
    return g.math("SUBTRACT", 1.0, g.ramp(g.math("ABSOLUTE", q), w * 0.4, w * 1.4))


def _detail(slot: str, g: Graph) -> None:
    """Machined relief that the low-poly mesh leaves to the normal map."""
    if slot in ("recess", "shell"):
        x, y, z = _xyz(g)
        rad = g.math("SQRT", g.math("ADD", g.math("MULTIPLY", x, x), g.math("MULTIPLY", y, y)))
        far = g.math("GREATER_THAN", rad, 0.55)            # collar and wall plate only, not barrel or sleeve mouths
        if slot == "recess":                                  # scribed access frame + corner rivets in every 12 deg pocket
            cell = g.math("SUBTRACT", g.math("FRACT", g.math("DIVIDE", g.math("ARCTAN2", y, x), math.radians(12.0))), 0.5)
            u = g.math("MULTIPLY", cell, math.radians(12.0) * K.COLLAR_WEB_R)
            v = g.math("SUBTRACT", z, (K.COLLAR_Z0 + K.COLLAR_Z1) / 2)
            du = g.math("SUBTRACT", g.math("ABSOLUTE", u), 0.041)
            dv = g.math("SUBTRACT", g.math("ABSOLUTE", v), 0.021)
            d = g.math("SQRT", g.math("ADD", g.math("MULTIPLY", du, du), g.math("MULTIPLY", dv, dv)))
            h = g.math("SUBTRACT", g.math("MULTIPLY", g.math("SUBTRACT", 1.0, g.ramp(d, 0.0025, 0.0045)), 0.0016),
                       g.math("MULTIPLY", _frame_line(g, u, v, 0.050, 0.030, 0.0022), 0.0018))
        else:                                                 # wall plate border groove, inside the bolt circle
            v = g.math("SUBTRACT", z, K.HINGE_Z)
            up = g.math("GREATER_THAN", z, K.COLLAR_Z1 + 0.01)
            far = g.math("MULTIPLY", far, up)
            h = g.math("MULTIPLY", _frame_line(g, y, v, 0.056, 0.058, 0.0018), -0.0014)
        _relief(g, g.math("MULTIPLY", h, far))
    elif slot == "steel":                                     # fine turned rings
        z = _xyz(g)[2]
        _relief(g, g.math("MULTIPLY", g.math("SINE", g.math("MULTIPLY", z, 2 * math.pi / 0.0055)), 0.00016))
    elif slot == "tread":                                     # moulded waffle grooves on the contact face
        x, y, _ = _xyz(g)
        cut = None
        for s in (x, y):
            f = g.math("ABSOLUTE", g.math("SUBTRACT", g.math("FRACT", g.math("DIVIDE", s, 0.018)), 0.5))
            hit = g.math("SUBTRACT", 1.0, g.ramp(f, 0.07, 0.17))
            cut = hit if cut is None else g.math("MAXIMUM", cut, hit)
        _relief(g, g.math("MULTIPLY", cut, -0.0022))
    elif slot == "foot_rec":                                  # lathe rings on the dish floor
        x, y, _ = _xyz(g)
        rad = g.math("SQRT", g.math("ADD", g.math("MULTIPLY", x, x), g.math("MULTIPLY", y, y)))
        _relief(g, g.math("MULTIPLY", g.math("SINE", g.math("MULTIPLY", rad, 2 * math.pi / 0.0115)), 0.00045))
    elif slot == "rubber":
        _relief(g, g.math("MULTIPLY", g.noise((120.0, 120.0, 40.0), 3.0), 0.0007))
    elif slot == "bolt":                                      # hex drive socket on every cap
        uv = g.node("ShaderNodeUVMap", uv_map="Detail")
        n = g.node("ShaderNodeSeparateXYZ")
        g.plug(n.inputs[0], uv.outputs[0])
        ax, ay = g.math("ABSOLUTE", n.outputs[0]), g.math("ABSOLUTE", n.outputs[1])
        hexd = g.math("MAXIMUM", ax, g.math("ADD", g.math("MULTIPLY", ax, 0.5), g.math("MULTIPLY", ay, 0.866)))
        body = g.ramp(hexd, 0.42, 0.56)
        _relief(g, g.math("MULTIPLY", body, 0.0022))
        cur = g.bsdf.inputs["Base Color"]
        g.plug(cur, g.mix(body, rgba((30, 31, 33)), cur.links[0].from_socket))


def _barrel(name: str, s: Surf, trim: RGB) -> bpy.types.Material:
    """Shock body: base surface plus thin machined seam lines cut around the tube."""
    m, g, col, _ = _surface(name, s)
    z = g.node("ShaderNodeSeparateXYZ")
    g.plug(z.inputs[0], g.obj)
    line = cut = None
    for w in (0.1475, 0.262, 0.560, 0.648):
        hit = g.math("LESS_THAN", g.math("ABSOLUTE", g.math("SUBTRACT", z.outputs[2], w)), 0.0011)
        line = hit if line is None else g.math("MAXIMUM", line, hit)
        soft = g.math("SUBTRACT", 1.0, g.ramp(g.math("ABSOLUTE", g.math("SUBTRACT", z.outputs[2], w)), 0.0008, 0.0028))
        cut = soft if cut is None else g.math("MAXIMUM", cut, soft)
    g.plug(g.bsdf.inputs["Base Color"], g.mix(g.math("MULTIPLY", line, 0.75), col, rgba(trim)))
    _relief(g, g.math("MULTIPLY", cut, -0.0016))
    return m


def _band(name: str, s: Surf, trim: RGB, ink: RGB) -> bpy.types.Material:
    """Mid-band: seam-trimmed edges and the ALR-12 stencil projected three times around the barrel."""
    m, g, col, _ = _surface(name, s)
    xyz = g.node("ShaderNodeSeparateXYZ")
    g.plug(xyz.inputs[0], g.obj)
    length = K.BAND_W1 - K.BAND_W0
    u = g.math("DIVIDE", g.math("SUBTRACT", xyz.outputs[2], K.BAND_W0), length)
    turn = g.math("DIVIDE", g.math("ARCTAN2", xyz.outputs[1], xyz.outputs[0]), 2.0 * math.pi / 3.0)
    v = g.math("SUBTRACT", 1.0, g.math("FRACT", g.math("ADD", turn, 2.5)))     # copies centred at 0, 120, 240 deg
    # The +Y copy is read from the opposite flank, so rotate it 180 deg to stay upright when deployed.
    flip = g.math("MULTIPLY", g.math("GREATER_THAN", turn, 0.5), g.math("LESS_THAN", turn, 1.5))
    def mirror(x):
        return g.math("ADD", g.math("MULTIPLY", x, g.math("SUBTRACT", 1.0, g.math("MULTIPLY", flip, 2.0))), flip)
    uv = g.node("ShaderNodeCombineXYZ")
    g.plug(uv.inputs[0], mirror(u))
    g.plug(uv.inputs[1], mirror(v))
    img = g.node("ShaderNodeTexImage", image=stencil_mask(), extension="CLIP")
    g.plug(img.inputs["Vector"], uv.outputs[0])
    chip = g.ramp(g.noise((95.0, 95.0, 95.0), 5.0), 0.28, 0.40)
    col = g.mix(g.math("MULTIPLY", g.math("MULTIPLY", img.outputs["Color"], chip), 0.92), col, rgba(ink))
    edge = g.math("GREATER_THAN", g.math("ABSOLUTE", g.math("SUBTRACT", u, 0.5)), 0.5 - 0.0055 / length)
    g.plug(g.bsdf.inputs["Base Color"], g.mix(edge, col, rgba(trim)))
    lip = g.math("ABSOLUTE", g.math("SUBTRACT", g.math("ABSOLUTE", g.math("SUBTRACT", u, 0.5)), 0.5 - 0.0055 / length))
    _relief(g, g.math("MULTIPLY", g.math("SUBTRACT", 1.0, g.ramp(lip, 0.004, 0.014)), -0.0012))
    return m


def _hose(name: str, s: Surf) -> bpy.types.Material:
    """Woven diagonal braid: two opposed helices around the link axis drive albedo and bump."""
    m, g, col, rough = _surface(name, s)
    xyz = g.node("ShaderNodeSeparateXYZ")
    g.plug(xyz.inputs[0], g.obj)
    ang = g.math("MULTIPLY", g.math("ARCTAN2", xyz.outputs[1], xyz.outputs[0]), 6.0)
    run = g.math("MULTIPLY", xyz.outputs[2], 2.0 * math.pi * 6 / (K.HOSE_LINK * 0.5))     # whole pitches per link
    a = g.math("SINE", g.math("ADD", ang, run))
    b = g.math("SINE", g.math("SUBTRACT", ang, run))
    weave = g.math("ADD", g.math("MULTIPLY", g.math("MULTIPLY", a, b), 0.5), 0.5)
    g.plug(g.bsdf.inputs["Base Color"], g.mix(weave, g.mix(0.5, col, rgba((20, 21, 23))), rgba((92, 95, 99))))
    bump = g.node("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 1.0
    bump.inputs["Distance"].default_value = 0.0011
    g.plug(bump.inputs["Height"], weave)
    g.plug(g.bsdf.inputs["Normal"], bump.outputs["Normal"])
    g.plug(g.bsdf.inputs["Roughness"], rough)
    return m


def build(finish: str, shader_ao: bool = True) -> dict[str, bpy.types.Material]:
    """All material slots (cad.MATS names) for one finish. Footpads never take shell paint.

    shader_ao=False drops the look-dev crevice term when a real Cycles AO pass is multiplied in afterwards.
    """
    table = {**BASE, **FINISH[finish]}
    table["bolt"] = table["steel"]
    if not shader_ao:
        table = {k: replace(v, ao=0.0) if isinstance(v, Surf) else v for k, v in table.items()}
    out = {}
    for slot in ("shell", "mech", "recess", "rubber", "tread", "titanium", "steel", "pin", "foot", "foot_rec", "bolt"):
        out[slot], g, *_ = _surface(f"{finish}_{slot}", table[slot])
        _detail(slot, g)
    out["barrel"] = _barrel(f"{finish}_barrel", table["barrel"], table["trim"])
    out["band"] = _band(f"{finish}_band", table["band"], table["trim"], table["ink"])
    out["hose"] = _hose(f"{finish}_hose", table["hose"])
    return out
