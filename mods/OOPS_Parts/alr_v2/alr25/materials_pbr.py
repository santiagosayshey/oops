"""ReStock-calibrated Principled BSDF v2 look-dev for the four Concept E finishes.

KSP smoothness alpha s (0-255) maps to roughness = 1 - s / 255.  RGB targets are sRGB 0-255 from ref/ground_truth.md.
"""
from __future__ import annotations

from pathlib import Path

import bpy
import kinematics as K
import panel_maps as PM

TEX = Path(__file__).resolve().parent / "tex"

FINISHES = PM.FINISHES
SLATE = ((100, 102, 106), 110, 0.45)
FOOT = {"foot": ((90, 94, 100), 104, 0.45), "foot_pocket": ((60, 63, 68), 80, 0.30)}
COMMON = {
    "rubber": ((41, 42, 45), 22, 0.0), "sole": ((41, 42, 45), 22, 0.0), "chrome": ((177, 179, 183), 190, 0.95), "rail": ((150, 153, 157), 138, 0.80),
    "pin": ((138, 141, 145), 150, 0.75), "hose": ((62, 64, 68), 95, 0.60), **FOOT,
    # aft engine bay, identical in every finish; medians set so open faces bake to the ALR-37 levels (titanium ~151, liner ~91)
    "titan": ((142, 144, 148), 132, 0.70), "stringer": ((81, 83, 87), 114, 0.45), "carbon": ((47, 49, 52), 40, 0.0), "cup": ((43, 44, 47), 38, 0.0),
}
TILE_R, TILE_PITCH = (0.28, 0.533, 0.773, 0.960), (90, 30, 15, 15, 10)      # pitches divide every mount sector
MOUNT = ("titan", "stringer", "carbon", "cup")
# finish -> material: (sRGB, smoothness alpha, metallic)
SPEC = {
    "Restock White": {"skin": ((193, 194, 192), 50, 0.0), "rim": ((56, 58, 62), 55, 0.0), "gunmetal": SLATE,
                      "pocket": ((68, 71, 76), 90, 0.35), "dark": ((52, 54, 58), 52, 0.0), "band": ((144, 146, 144), 70, 0.30)},
    "Slate Gunmetal": {"skin": ((106, 108, 111), 112, 0.40), "rim": ((52, 54, 58), 55, 0.0), "gunmetal": SLATE,
                       "pocket": ((66, 69, 74), 90, 0.35), "dark": ((50, 52, 56), 52, 0.0), "band": ((144, 147, 148), 69, 0.25)},
    "Matte Thermal": {"skin": ((51, 53, 57), 35, 0.0), "rim": ((40, 42, 45), 34, 0.0), "gunmetal": ((116, 117, 121), 105, 0.55),
                      "pocket": ((70, 72, 76), 84, 0.40), "dark": ((42, 44, 48), 34, 0.0), "band": ((116, 117, 121), 100, 0.50)},
    "Satin Titanium": {"skin": ((152, 153, 156), 105, 0.12), "rim": ((62, 64, 68), 60, 0.10), "gunmetal": ((76, 78, 82), 105, 0.40),
                       "pocket": ((50, 52, 56), 80, 0.30), "dark": ((50, 52, 56), 52, 0.0), "band": ((138, 139, 142), 110, 0.55)},
}
STENCIL = {"Restock White": (52, 55, 60), "Slate Gunmetal": (176, 179, 180), "Matte Thermal": (128, 131, 134), "Satin Titanium": (46, 48, 53)}
BRUSHED = {"gunmetal": 0.60, "foot": 0.60, "rail": 0.6, "band": 0.3, "chrome": 0.15, "titan": 0.85, "stringer": 0.40}
WEAR = {"gunmetal": 0.90, "foot": 0.95, "rail": 0.25, "band": 0.35, "pocket": 0.0, "skin": 0.10, "door": 0.14, "rim": 0.22, "titan": 0.55, "stringer": 0.25}


BAKE = {"mode": None, "image": None}


def lin(rgb):
    return (*[(c / 255 / 12.92 if c / 255 <= 0.04045 else ((c / 255 + 0.055) / 1.055) ** 2.4) for c in rgb], 1.0)


class Net:
    def __init__(self, mat):
        self.t = mat.node_tree
        self.t.nodes.clear()

    def n(self, kind, inputs=None, **props):
        node = self.t.nodes.new(kind)
        for k, v in props.items():
            setattr(node, k, v)
        for k, v in (inputs or {}).items():
            self.set(node.inputs[k], v)
        return node

    def set(self, sock, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.t.links.new(v, sock)
        else:
            sock.default_value = v

    def math(self, op, a, b=0.0, c=None, clamp=False):
        m = self.n("ShaderNodeMath", operation=op, use_clamp=clamp)
        for i, v in enumerate((a, b) if c is None else (a, b, c)):
            self.set(m.inputs[i], v)
        return m.outputs[0]

    def mix(self, fac, a, b, blend="MIX"):
        m = self.n("ShaderNodeMix", data_type="RGBA", blend_type=blend, clamp_factor=True)
        self.set(m.inputs[0], fac)
        self.set(m.inputs[6], a)
        self.set(m.inputs[7], b)
        return m.outputs[2]

    def ramp(self, v, a, b):
        return self.math("MULTIPLY_ADD", v, 1.0 / (b - a), -a / (b - a), clamp=True)


def _image(name, colorspace="Non-Color"):
    img = bpy.data.images.get(name) or bpy.data.images.load(str(TEX / name))
    img.colorspace_settings.name = colorspace
    return img


def _build(name, finish):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    g = Net(mat)
    key = "skin" if name == "door" else name
    rgb, smooth, metal = SPEC[finish].get(key) or COMMON[key]
    base, rough = lin(rgb), 1.0 - smooth / 255
    out = g.n("ShaderNodeOutputMaterial")
    bsdf = g.n("ShaderNodeBsdfPrincipled")
    g.t.links.new(bsdf.outputs[0], out.inputs[0])
    co = g.n("ShaderNodeTexCoord").outputs["Object"]

    # broad tonal drift + fine grain keep every surface off a flat single-tone fill
    drift = g.n("ShaderNodeTexNoise", {"Vector": co, "Scale": 3.2, "Detail": 3.0, "Roughness": 0.55}).outputs["Fac"]
    grain = g.n("ShaderNodeTexNoise", {"Vector": co, "Scale": 260.0, "Detail": 1.0}).outputs["Fac"]
    tone = g.math("ADD", 0.955, g.math("MULTIPLY", drift, 0.09))
    rgh = g.math("ADD", rough - 0.05, g.math("MULTIPLY", drift, 0.10))
    height, bump_d = grain, 0.00006
    titanium = finish == "Satin Titanium" and key == "skin"
    if name in BRUSHED or titanium:
        stretch = g.n("ShaderNodeMapping", {"Vector": co, "Scale": (380.0, 380.0, 9.0)})
        along = g.n("ShaderNodeAttribute", attribute_name="brush").outputs["Vector"] if name in MOUNT else stretch.outputs[0]
        streak = g.n("ShaderNodeTexNoise", {"Vector": along, "Scale": 1.0, "Detail": 2.0}).outputs["Fac"]
        k = BRUSHED.get(name, 0.55)
        tone = g.math("MULTIPLY", tone, g.math("ADD", 1.0 - 0.16 * k, g.math("MULTIPLY", streak, 0.32 * k)))
        rgh = g.math("ADD", rgh, g.math("MULTIPLY", g.math("SUBTRACT", streak, 0.5), 0.28 * k))
        height, bump_d = streak, 0.00005
        g.set(bsdf.inputs["Anisotropic"], 0.45 * k)
    col = g.mix(1.0, base, g.n("ShaderNodeCombineColor", {0: tone, 1: tone, 2: tone}).outputs[0], "MULTIPLY")

    if name in ("skin", "door"):                       # panel seams, rivets, stencils from the generated maps
        uv = g.n("ShaderNodeUVMap", uv_map="shell").outputs[0]
        sep = g.n("ShaderNodeSeparateXYZ", {0: uv})
        if name == "door":
            bay = g.n("ShaderNodeAttribute", attribute_type="OBJECT", attribute_name="bay").outputs["Fac"]
            u = g.math("MULTIPLY", g.math("ADD", g.math("MULTIPLY_ADD", sep.outputs[0], 1 / PM.DOOR_W, 0.5), bay), 1 / PM.DOOR_COLS)
        else:
            u = g.math("MULTIPLY_ADD", sep.outputs[0], 1 / PM.SKIN_W, 0.5)
        v = g.math("MULTIPLY_ADD", sep.outputs[1], 1 / (PM.Z1 - PM.Z0), -PM.Z0 / (PM.Z1 - PM.Z0))
        vec = g.n("ShaderNodeCombineXYZ", {0: u, 1: v}).outputs[0]
        tex = g.n("ShaderNodeTexImage", {"Vector": vec}, image=_image(f"{name}_map.png"), extension="EXTEND")
        rgbm = g.n("ShaderNodeSeparateColor", {0: tex.outputs[0]})
        sten, h, pt = rgbm.outputs[0], rgbm.outputs[1], rgbm.outputs[2]
        ptone = g.math("ADD", 0.78, g.math("MULTIPLY", pt, 0.44))
        col = g.mix(1.0, col, g.n("ShaderNodeCombineColor", {0: ptone, 1: ptone, 2: ptone}).outputs[0], "MULTIPLY")
        seam = g.ramp(h, 0.42, 0.12)
        col = g.mix(g.math("MULTIPLY", seam, 0.62), col, lin([c * 0.45 for c in rgb]))
        worn = g.ramp(g.n("ShaderNodeTexNoise", {"Vector": co, "Scale": 45.0, "Detail": 4.0}).outputs["Fac"], 0.30, 0.42)
        col = g.mix(g.math("MULTIPLY", sten, g.math("ADD", 0.70, g.math("MULTIPLY", worn, 0.22))), col, lin(STENCIL[finish]))
        height, bump_d = g.math("ADD", g.math("MULTIPLY", h, 1.0), g.math("MULTIPLY", grain, 0.02)), 0.0035
    elif name == "dark":                               # honeycomb bay liner
        m = g.n("ShaderNodeMapping", {"Vector": co, "Scale": (18.0, 18.0, 18.0 * 174 / 300)})
        hx = g.n("ShaderNodeTexImage", {"Vector": m.outputs[0]}, image=_image("hex.png"), projection="BOX", projection_blend=0.1)
        height, bump_d = hx.outputs[0], 0.0025
        col = g.mix(g.math("MULTIPLY", g.ramp(hx.outputs[0], 0.5, 0.2), 0.35), col, lin([c * 1.5 for c in rgb]))
    elif name == "carbon":                             # ALR-37 floor: faint tile joints, barely-there weave
        x, y, _ = g.n("ShaderNodeSeparateXYZ", {0: co}).outputs
        r = g.math("SQRT", g.math("ADD", g.math("MULTIPLY", x, x), g.math("MULTIPLY", y, y)))
        th = g.math("MULTIPLY_ADD", g.math("ARCTAN2", y, x), 57.29578, 720.0)
        seam = tone_t = g.math("MULTIPLY", r, 0.0)
        for q in TILE_R:
            seam = g.math("MAXIMUM", seam, g.ramp(g.math("ABSOLUTE", g.math("SUBTRACT", r, q)), 0.0040, 0.0020))
        for i, p in enumerate(TILE_PITCH):
            lo, hi = (0.0, *TILE_R)[i], (*TILE_R, 9.0)[i]
            inside = g.math("MULTIPLY", g.math("GREATER_THAN", r, lo), g.math("LESS_THAN", r, hi))
            d = g.math("MULTIPLY", g.math("MULTIPLY", g.math("PINGPONG", th, p / 2), 0.01745329), r)
            seam = g.math("MAXIMUM", seam, g.math("MULTIPLY", inside, g.ramp(d, 0.0040, 0.0020)))
            cell = g.math("ADD", g.math("FLOOR", g.math("DIVIDE", th, float(p))), 13.7 * i)
            tone_t = g.math("ADD", tone_t, g.math("MULTIPLY", inside, g.n("ShaderNodeTexWhiteNoise", {"W": cell}, noise_dimensions="1D").outputs["Value"]))
        tile = g.n("ShaderNodeAttribute", attribute_name="tile").outputs["Fac"]
        seam = g.math("MULTIPLY", seam, tile)
        k = g.math("MULTIPLY_ADD", g.math("MULTIPLY", tone_t, tile), 0.16, 0.92)
        col = g.mix(1.0, col, g.n("ShaderNodeCombineColor", {0: k, 1: k, 2: k}).outputs[0], "MULTIPLY")
        col = g.mix(g.math("MULTIPLY", seam, 0.60), col, lin([c * 0.40 for c in rgb]))
        warp = g.math("SINE", g.math("MULTIPLY", g.math("ADD", x, y), 241.7))
        height, bump_d = g.math("ADD", g.math("MULTIPLY", warp, 0.03), g.math("SUBTRACT", 1.0, seam)), 0.0025
    elif name == "cup":                                # smooth dish fading to a dark throat (r = brush x / 380 runs along the profile)
        s = g.math("DIVIDE", g.n("ShaderNodeSeparateXYZ", {0: g.n("ShaderNodeAttribute", attribute_name="brush").outputs["Vector"]}).outputs[0], 380.0)
        k = g.math("MULTIPLY_ADD", g.ramp(s, 0.03, 0.27), 1.05, 0.38)
        col = g.mix(1.0, col, g.n("ShaderNodeCombineColor", {0: k, 1: k, 2: k}).outputs[0], "MULTIPLY")
    elif name == "sole":                               # waffle grooves between the modelled tread bars
        sx = g.n("ShaderNodeSeparateXYZ", {0: co})
        cells = [g.math("PINGPONG", g.math("ADD", sx.outputs[i], 1.0), p) for i, p in ((0, 0.0137), (1, 0.0200))]
        height = g.math("MULTIPLY", *(g.ramp(c, 0.0012, 0.0042) for c in cells))
        bump_d = 0.006
        col = g.mix(height, lin([c * 0.80 for c in rgb]), col)
    elif name == "hose":                               # crossed-helix braid
        w1 = g.n("ShaderNodeTexWave", {"Vector": co, "Scale": 60.0}, bands_direction="DIAGONAL")
        height, bump_d = w1.outputs["Fac"], 0.0012
        col = g.mix(w1.outputs["Fac"], lin([c * 0.55 for c in rgb]), lin([c * 1.35 for c in rgb]))

    # crevice AO: soft grime; darker MoS2 dry-film around tight joints on bare metal
    if name not in ("chrome",):
        ao = g.n("ShaderNodeAmbientOcclusion", {"Distance": 0.13 if name in MOUNT else 0.10 if name in ("skin", "door") else 0.045}, samples=3,
                 only_local=bool(BAKE["mode"]) and name not in MOUNT).outputs["AO"]
        dirt = g.math("MULTIPLY", g.math("SUBTRACT", 1.0, ao), 0.70 if key == "skin" else 0.85, clamp=True)
        col = g.mix(dirt, col, lin([c * (0.62 if key == "skin" else 0.42) for c in rgb]))
        rgh = g.math("ADD", rgh, g.math("MULTIPLY", dirt, 0.12), clamp=True)

    normal = g.n("ShaderNodeBevel", {"Radius": 0.0050 if name in MOUNT else 0.0032}, samples=3).outputs[0]
    if WEAR.get(name):                                 # burnished chamfers only where the bevel normal diverges
        geo = g.n("ShaderNodeNewGeometry").outputs["Normal"]
        dot = g.n("ShaderNodeVectorMath", {0: normal, 1: geo}, operation="DOT_PRODUCT").outputs["Value"]
        brk = g.n("ShaderNodeTexNoise", {"Vector": co, "Scale": 28.0, "Detail": 3.0}).outputs["Fac"]
        edge = g.math("MULTIPLY", g.ramp(dot, 0.995, 0.90), g.ramp(brk, 0.30, 0.55))
        wear = g.math("MULTIPLY", edge, WEAR[name])
        col = g.mix(wear, col, lin((186, 189, 193) if name == "titan" else (168, 171, 175)))
        rgh = g.math("SUBTRACT", rgh, g.math("MULTIPLY", wear, 0.22), clamp=True)
    bump = g.n("ShaderNodeBump", {"Height": height, "Distance": bump_d, "Strength": 1.0, "Normal": normal})
    for sock, val in (("Base Color", col), ("Roughness", rgh), ("Metallic", metal), ("Normal", bump.outputs[0]),
                      ("Specular IOR Level", 0.22 if titanium else 0.35 if metal == 0.0 else 0.5), ("Coat Weight", 0.0)):
        g.set(bsdf.inputs[sock], val)
    if BAKE["mode"]:                                   # albedo / smoothness as emission; target image is the active node
        smooth_col = g.n("ShaderNodeCombineColor", {i: g.math("SUBTRACT", 1.0, rgh) for i in range(3)}).outputs[0]
        em = g.n("ShaderNodeEmission", {"Color": col if BAKE["mode"] == "albedo" else smooth_col})
        if BAKE["mode"] != "normal":
            g.t.links.new(em.outputs[0], out.inputs[0])
        g.t.nodes.active = g.n("ShaderNodeTexImage", {"Vector": g.n("ShaderNodeUVMap", uv_map="atlas").outputs[0]}, image=BAKE["image"])
    return mat


def apply(finish="Restock White"):
    from meshkit import MATS
    for name in MATS:
        _build(name, finish)
    return K.R_TANK


def textured(name, diff, smooth_scale=1.0, normal=None, spec=0.35):
    """Live ReStock / Near Future atlas: RGB albedo, alpha = smoothness."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    g = Net(mat)
    out, bsdf = g.n("ShaderNodeOutputMaterial"), g.n("ShaderNodeBsdfPrincipled")
    g.t.links.new(bsdf.outputs[0], out.inputs[0])
    img = bpy.data.images.load(str(diff), check_existing=True)
    img.alpha_mode = "CHANNEL_PACKED"
    tex = g.n("ShaderNodeTexImage", image=img)
    g.set(bsdf.inputs["Base Color"], tex.outputs[0])
    g.set(bsdf.inputs["Roughness"], g.math("SUBTRACT", 1.0, g.math("MULTIPLY", tex.outputs[1], smooth_scale), clamp=True))
    g.set(bsdf.inputs["Specular IOR Level"], spec)
    if normal:
        ni = bpy.data.images.load(str(normal), check_existing=True)
        ni.colorspace_settings.name = "Non-Color"
        nt = g.n("ShaderNodeTexImage", image=ni)
        g.set(bsdf.inputs["Normal"], g.n("ShaderNodeNormalMap", {"Color": nt.outputs[0]}).outputs[0])
    return mat
