"""ReStock-calibrated Cycles PBR for ALR-06: four finishes over one set of surface roles.

Colours are 8-bit sRGB albedo and smoothness is the 0-255 KSP alpha, exactly as they will be
baked in Phase 3. Roughness = 1 - smoothness / 255, and METAL is the same constant used on the
live ReStock legs in restock_refs.py, so side-by-side renders compare like with like.
All coordinates come from each object's local frame, so patterns ride with the moving parts.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, replace
from pathlib import Path

import kinematics as K

STENCIL = Path(__file__).resolve().parent / "textures" / "alr06_stencil.png"
STENCIL_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
STENCIL_Z = 0.112  # centre, metres down the tube from hinge A
STENCIL_W = 0.052
METAL = 0.35
EDGE_RADIUS = 0.0028


@dataclass(frozen=True)
class Spec:
    lo: tuple
    hi: tuple
    smooth: tuple
    metal: float = METAL
    edge: tuple = (150, 151, 153)
    edge_smooth: int = 140
    wear: float = 0.75
    brush: float = 0.45  # share of the tone that is axial grain rather than mottle


GUNMETAL = Spec((100, 101, 103), (109, 110, 112), (95, 127))
ACCENT = Spec((138, 139, 140), (148, 149, 150), (67, 72), edge=(156, 157, 158), edge_smooth=95)
ROD = Spec((122, 122, 122), (134, 133, 132), (145, 165), edge=(146, 146, 145), edge_smooth=160)
HEIM = Spec((104, 104, 103), (118, 117, 115), (118, 140))
PIN = Spec((54, 55, 57), (62, 63, 64), (55, 65), edge=(112, 113, 115), edge_smooth=110)
BOLT = Spec((96, 97, 99), (112, 113, 115), (125, 148))
GLAND = Spec((84, 85, 88), (96, 97, 100), (95, 122))
DISH = Spec((85, 89, 95), (94, 98, 104), (62, 92), edge=(138, 140, 143), edge_smooth=125)
SOLE = Spec((48, 52, 58), (56, 60, 66), (20, 32), metal=0.0, edge=(66, 68, 72), edge_smooth=30, wear=0.3)
CERAMIC = Spec((189, 190, 189), (197, 198, 197), (46, 56), metal=0.0, edge=(166, 167, 167), edge_smooth=72, wear=0.45)
TPS = Spec((46, 47, 49), (54, 55, 56), (28, 42), metal=0.0, edge=(78, 79, 81), edge_smooth=62, wear=0.5)
DARK_TI = Spec((108, 107, 106), (122, 121, 119), (90, 120), edge=(146, 145, 142), edge_smooth=130)
RAW_TI = Spec((148, 150, 155), (159, 160, 160), (105, 135), metal=0.80, brush=0.85, edge=(170, 171, 172), edge_smooth=142)
DARK_SLATE = Spec((72, 73, 76), (78, 79, 82), (85, 110), edge=(122, 123, 126), edge_smooth=125)

SLATE = {
    "tube": GUNMETAL, "sleeve": GUNMETAL, "pad": GUNMETAL, "clevis": GUNMETAL, "fork": GUNMETAL,
    "gland": GLAND,
    "accent": ACCENT, "rod": ROD, "heim": HEIM, "pin": PIN, "seat": PIN, "bolt": BOLT,
    "ball": replace(HEIM, lo=(88, 88, 88), hi=(102, 101, 100), smooth=(95, 118)),
    "dish": DISH, "sole": SOLE,
}  # fmt: skip
FINISHES = {
    "slate": SLATE,
    "white": {**SLATE, "tube": CERAMIC, "sleeve": CERAMIC, "pad": CERAMIC},
    "thermal": {
        **SLATE, "tube": TPS, "sleeve": TPS, "pad": TPS, "clevis": DARK_TI, "gland": DARK_TI, "accent": DARK_TI,
        "rod": DARK_TI, "heim": DARK_TI, "pin": replace(DARK_TI, hi=(114, 113, 112)), "bolt": DARK_TI,
    },
    "titanium": {
        **SLATE, "tube": RAW_TI, "sleeve": RAW_TI, "pad": DARK_SLATE, "clevis": DARK_SLATE, "gland": DARK_SLATE,
        "accent": replace(RAW_TI, smooth=(95, 115)), "rod": ROD,
    },
}  # fmt: skip
LABELS = {
    "slate": "SLATE GUNMETAL  [DEFAULT]",
    "white": "RESTOCK WHITE",
    "thermal": "MATTE THERMAL",
    "titanium": "SATIN TITANIUM",
}
INK = {"slate": (178, 180, 182), "white": (58, 60, 64), "thermal": (164, 165, 166), "titanium": (50, 52, 55)}

# MoS2 dry-film rings: (x, z, bearing radius) of Y-axis joints in the owning part's local frame.
LUBE = {
    "clevis_lug": ((K.A[0], K.A[2], 0.0100), (K.B_X, K.Z_B, 0.0070)),
    "clevis_head": ((0.0, 0.0, 0.0080),),
    "fork": ((0.0, 0.0, 0.0060), (0.0, -K.S_Q, 0.0066)),
    "ball": ((0.0, 0.0, 0.0065),),
}


def role_spec(finish, role):
    return FINISHES[finish]["clevis" if role.startswith("clevis") else role]


def linear(rgb):
    return tuple((c / 255 / 12.92) if c <= 10.31 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in rgb)


def write_stencil():
    """White-on-black 'ALR-06' with stencil bridges, sampled by the tube shader."""
    STENCIL.parent.mkdir(exist_ok=True)
    size, adv, x0 = 200, 120.4, 23
    draw = [f"drawtext=fontfile={STENCIL_FONT}:text=ALR-06:expansion=none:fontsize={size}:fontcolor=white:x={x0}:y=(h-text_h)/2"]
    for i in (0, 4, 5):  # bridge the closed counters
        draw.append(f"drawbox=x={round(x0 + adv * (i + 0.5) - 5)}:y=0:w=10:h=192:color=black:t=fill")
    cmd = ["/usr/bin/ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=768x192"]
    subprocess.run([*cmd, "-vf", ",".join(draw), "-frames:v", "1", str(STENCIL)], check=True)


class _Graph:
    def __init__(self, tree):
        self.t = tree

    def node(self, kind, inputs=None, **props):
        n = self.t.nodes.new("ShaderNode" + kind)
        for k, v in props.items():
            setattr(n, k, v)
        for k, v in (inputs or {}).items():
            self.put(n.inputs[k], v)
        return n

    def put(self, socket, v):
        if hasattr(v, "links"):
            self.t.links.new(v, socket)
        elif isinstance(v, tuple) and socket.type == "RGBA" and len(v) == 3:
            socket.default_value = (*v, 1.0)
        else:
            socket.default_value = v

    def math(self, op, a, b=0.0, c=0.0, clamp=False):
        return self.node("Math", {0: a, 1: b, 2: c}, operation=op, use_clamp=clamp).outputs[0]

    def mix(self, fac, a, b):
        n = self.node("Mix", data_type="RGBA")
        for i, v in ((0, fac), (6, a), (7, b)):
            self.put(n.inputs[i], v)
        return n.outputs[2]

    def lerp(self, fac, a, b):
        n = self.node("Mix", data_type="FLOAT")
        for i, v in ((0, fac), (2, a), (3, b)):
            self.put(n.inputs[i], v)
        return n.outputs[0]

    def ramp(self, v, a0, a1, b0=0.0, b1=1.0):
        """Smoothstep remap, clamped."""
        ins = {0: v, 1: a0, 2: a1, 3: b0, 4: b1}
        return self.node("MapRange", ins, interpolation_type="SMOOTHSTEP").outputs[0]

    def noise(self, vec, scale, detail=2.0):
        """Stretched 3D noise; scale is per-axis cycles per metre."""
        v = self.node("VectorMath", {0: vec, 1: scale}, operation="MULTIPLY").outputs[0]
        return self.node("TexNoise", {"Vector": v, "Scale": 1.0, "Detail": detail}).outputs["Fac"]


def _ray_masks(g, only_local, samples=6):
    """(crevice openness, machined-edge mask, rounded shading normal) from AO and Bevel rays."""
    ao = g.node("AmbientOcclusion", {"Distance": 0.011}, samples=samples, only_local=only_local).outputs["AO"]
    # burnished edges: the bevelled normal departs from the true normal only on machined corners
    bev = g.node("Bevel", {"Radius": EDGE_RADIUS}, samples=4).outputs[0]
    nrm = g.node("NewGeometry").outputs["Normal"]
    agree = g.node("VectorMath", {0: bev, 1: nrm}, operation="DOT_PRODUCT").outputs["Value"]
    bend = g.math("SUBTRACT", 1.0, agree)
    # on plates thinner than the radius the sampled normal can flip to the far side: ignore it
    trust = g.ramp(agree, 0.35, 0.65)
    round_n = g.node("Mix", data_type="VECTOR")
    for i, v in ((0, trust), (4, nrm), (5, bev)):
        g.put(round_n.inputs[i], v)
    round_n = g.node("VectorMath", {0: round_n.outputs[1]}, operation="NORMALIZE").outputs[0]
    return g.ramp(ao, 0.30, 0.92), g.math("MULTIPLY", g.ramp(bend, 0.030, 0.115), trust), round_n


def mask_material():
    """Emission material baking R = openness, G = edges, B = wide contact AO."""
    import bpy

    mat = bpy.data.materials.new("ALR06_masks")
    mat.use_nodes = True
    g = _Graph(mat.node_tree)
    open_, edge, _ = _ray_masks(g, only_local=False, samples=4)
    wide = g.node("AmbientOcclusion", {"Distance": 0.045}, samples=4).outputs["AO"]
    em = g.node("Emission", {"Color": g.node("CombineColor", {0: open_, 1: edge, 2: wide}).outputs[0]})
    g.put(mat.node_tree.nodes["Material Output"].inputs["Surface"], em.outputs[0])
    return mat


def build(finish, role, masks=None):
    """Material for one role in one finish (cached by name).

    ``masks`` = baked image (R open, G edge, B wide AO) that replaces the ray-traced nodes, so
    the Phase 3 bake pays for them once instead of once per finish."""
    import bpy

    name = f"ALR06_{finish}_{role}" + ("_bake" if masks else "")
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    s = role_spec(finish, role)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    g = _Graph(mat.node_tree)
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    pos = g.node("TexCoord").outputs["Object"]
    sep = g.node("SeparateXYZ", {0: pos}).outputs
    x, y, z = sep[0], sep[1], sep[2]

    # brushed grain along the member axis, plus broad handling mottle
    radial = role in ("dish", "sole", "ball")
    grain = g.noise(pos, (420.0, 420.0, 420.0) if radial else (900.0, 900.0, 26.0))
    mottle = g.noise(pos, (34.0, 34.0, 21.0), 4.0)
    tone = g.ramp(g.lerp(s.brush, mottle, grain), 0.36, 0.64)
    base = g.mix(tone, linear(s.lo), linear(s.hi))
    smooth = g.lerp(g.ramp(g.lerp(0.6, mottle, grain), 0.34, 0.66), float(s.smooth[0]), float(s.smooth[1]))
    # brushed grain lives in colour and gloss; the baked normal map only carries real relief
    height = g.math("MULTIPLY", grain, 0.04 if masks else 0.25 if s.metal else 0.08)

    raw_open, raw_edge, round_n = _ray_masks(g, only_local=True)
    wide = 1.0
    if masks:  # ("Closest" keeps neighbouring islands out of the lookup)
        tex = g.node("TexImage", {"Vector": g.node("UVMap", uv_map="UVMap").outputs[0]}, image=masks, interpolation="Closest")
        raw_open, raw_edge, wide = g.node("SeparateColor", {0: tex.outputs["Color"]}).outputs
    open_ = raw_open
    # burnished edges, broken up by chips
    chips = g.ramp(g.noise(pos, (160.0, 160.0, 160.0), 3.0), 0.34, 0.60, 0.45, 1.0)
    edge = g.math("MULTIPLY", raw_edge, g.math("MULTIPLY", chips, open_))
    edge = g.math("MULTIPLY", edge, s.wear)

    if role in ("gland", "accent"):  # turned grooves, 1.5 mm pitch along the member
        wave = g.math("SINE", g.math("MULTIPLY", z, 6.28318 / 0.0015))
        groove = g.ramp(wave, -0.95, -0.10)
        height = g.math("ADD", height, g.math("MULTIPLY", groove, 0.9))
        base = g.mix(groove, g.mix(0.35, base, linear((44, 45, 47))), base)
    if role == "tube":  # sparse axial handling scratches
        lines = g.ramp(g.noise(pos, (1500.0, 1500.0, 9.0), 1.0), 0.71, 0.76)
        patch = g.ramp(g.noise(pos, (30.0, 30.0, 30.0), 1.0), 0.52, 0.62)
        base = g.mix(g.math("MULTIPLY", g.math("MULTIPLY", lines, patch), 0.30), base, linear(s.edge))
    if role == "dish":  # spin-forming rings
        rad = g.math("SQRT", g.math("ADD", g.math("MULTIPLY", x, x), g.math("MULTIPLY", y, y)))
        rings = g.math("SINE", g.math("MULTIPLY", rad, 6.28318 / 0.0021))
        height = g.math("ADD", height, g.math("MULTIPLY", rings, 0.10))
        smooth = g.math("ADD", smooth, g.math("MULTIPLY", rings, 5.0))
    if role == "sole":  # concentric tread, stipple, dry regolith in the valleys
        rad = g.math("SQRT", g.math("ADD", g.math("MULTIPLY", x, x), g.math("MULTIPLY", y, y)))
        tread = g.ramp(g.math("SINE", g.math("MULTIPLY", rad, 6.28318 / 0.0060)), -0.75, -0.25)
        cell = g.node("TexVoronoi", {"Vector": pos, "Scale": 620.0}).outputs["Distance"]
        height = g.math("ADD", g.math("MULTIPLY", tread, 2.2), g.math("MULTIPLY", cell, 0.8))
        dust = g.math("MULTIPLY", g.math("SUBTRACT", 1.0, tread), g.ramp(mottle, 0.40, 0.62, 0.15, 0.50))
        dust = g.math("MAXIMUM", dust, g.ramp(mottle, 0.52, 0.72, 0.0, 0.16))
        base = g.mix(dust, base, linear((112, 104, 94)))

    base = g.mix(edge, base, linear(s.edge))
    smooth = g.lerp(edge, smooth, float(s.edge_smooth))
    if role == "tube":
        write_stencil() if not STENCIL.exists() else None
        img = bpy.data.images.load(str(STENCIL), check_existing=True)
        img.colorspace_settings.name = "Non-Color"
        # one mark on each flank, both upright when the leg is deployed
        az = g.math("ARCTAN2", y, x)
        v = g.math("MULTIPLY", g.math("SUBTRACT", g.math("ABSOLUTE", az), 1.5708), K.TUBE_R)
        u = g.math("MULTIPLY", g.math("SUBTRACT", z, STENCIL_Z), g.math("SIGN", y))
        uv = g.node("CombineXYZ", {
            0: g.math("SUBTRACT", 0.5, g.math("DIVIDE", u, STENCIL_W)),
            1: g.math("ADD", 0.5, g.math("DIVIDE", v, STENCIL_W / 4)),
        }).outputs[0]  # fmt: skip
        mask = g.node("TexImage", {"Vector": uv}, image=img, extension="CLIP").outputs["Color"]
        worn = g.ramp(g.noise(pos, (260.0, 260.0, 260.0), 3.0), 0.30, 0.42, 0.55, 0.96)
        ink = g.math("MULTIPLY", mask, worn)
        base = g.mix(ink, base, linear(INK[finish]))
        smooth = g.lerp(ink, smooth, 58.0)
    base = g.mix(open_, g.mix(0.72, base, linear((22, 22, 24))), base)
    smooth = g.math("MULTIPLY", smooth, g.math("ADD", 0.60, g.math("MULTIPLY", open_, 0.40)))
    for cx, cz, r in LUBE.get(role, ()):
        dx, dz = g.math("SUBTRACT", x, cx), g.math("SUBTRACT", z, cz)
        d = g.math("SQRT", g.math("ADD", g.math("MULTIPLY", dx, dx), g.math("MULTIPLY", dz, dz)))
        smear = g.math("ADD", d, g.math("MULTIPLY", g.math("SUBTRACT", mottle, 0.5), 0.006))
        film = g.ramp(smear, r + 0.0006, r + 0.0034, 0.80, 0.0)
        base = g.mix(film, base, linear((38, 39, 43)))
        smooth = g.lerp(film, smooth, 74.0)

    g.put(bsdf.inputs["Base Color"], base)
    g.put(bsdf.inputs["Roughness"], g.math("SUBTRACT", 1.0, g.math("DIVIDE", smooth, 255.0), clamp=True))
    bsdf.inputs["Metallic"].default_value = s.metal
    bsdf.inputs["Specular IOR Level"].default_value = 0.5 if s.metal else 0.35
    if masks:  # soft contact shade from the hull and neighbouring faces
        base = g.mix(g.ramp(wide, 0.25, 0.85), g.mix(0.12, base, linear((30, 30, 32))), base)
        for label, value in (("RGB", base), ("SMOOTH", g.math("DIVIDE", smooth, 255.0))):
            g.node("Emission", {"Color": value}, name=label)
    bump = g.node("Bump", {"Strength": 0.90 if masks else 0.45, "Distance": 0.00022, "Height": height, "Normal": round_n})
    g.put(bsdf.inputs["Normal"], bump.outputs[0])
    return mat


def apply_finish(meshes, finish):
    """Swap every ALR-06 mesh (tagged with its slot ``roles``) to one of FINISHES."""
    for me in meshes:
        for i, role in enumerate(me["roles"]):
            me.materials[i] = build(finish, role)
