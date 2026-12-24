"""ReStock-calibrated Principled BSDF v2 materials for the four Concept E finishes.

make("Restock White") -> {slot: material} for builder.build(). Numbers are sRGB 0-255 albedo and
KSP smoothness alpha 0-255 from ref/ground_truth.md 2.2-2.3; roughness = 1 - smoothness / 255.
"""
import math
import subprocess
from pathlib import Path

import bpy
import kinematics as K

TEX = Path(__file__).resolve().parent / "tex"
FONT = "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Black.ttf"
FINISHES = ("Restock White", "Slate Gunmetal", "Matte Thermal", "Satin Titanium")

# slot: (albedo, smoothness, metallic)
SLATE = ((106, 107, 110), 114, 0.45)
DARK = ((54, 56, 59), 50, 0.0)
FOOT = ((94, 96, 100), 108, 0.45)               # unpainted in every finish
COMMON = {
    "foot": FOOT, "foot_recess": ((56, 58, 62), 58, 0.10), "foot_boss": ((128, 131, 135), 128, 0.65),
    "sole": ((42, 43, 46), 22, 0.0), "wiper": ((39, 40, 43), 20, 0.0),
    "midstage": ((143, 145, 148), 124, 0.70), "rod": ((177, 179, 183), 188, 0.95),
    "pin": ((134, 137, 141), 138, 0.75), "bolt": ((126, 129, 133), 140, 0.70), "hose": ((52, 54, 57), 62, 0.10),
    "bulkhead": ((52, 54, 57), 46, 0.0), "engine": ((58, 58, 61), 118, 0.55), "tongue": ((86, 88, 92), 106, 0.45),
}
SPEC = {
    "Restock White": {
        "skin": ((193, 194, 192), 50, 0.0), "beam": ((193, 194, 192), 50, 0.0), "beam_web": ((176, 177, 175), 48, 0.0),
        "bezel": ((145, 147, 147), 70, 0.10), "collar": SLATE, "yoke": SLATE, "barrel": SLATE,
        "spine": DARK, "recess": DARK},
    "Slate Gunmetal": {
        "skin": ((107, 109, 112), 110, 0.35), "beam": ((107, 109, 112), 112, 0.40), "beam_web": ((88, 90, 94), 96, 0.35),
        "bezel": ((144, 146, 147), 70, 0.20), "collar": ((101, 103, 107), 114, 0.45), "yoke": ((94, 96, 100), 112, 0.45),
        "barrel": ((82, 84, 88), 92, 0.40), "spine": DARK, "recess": DARK},
    "Matte Thermal": {
        "skin": ((51, 53, 56), 34, 0.0), "beam": ((51, 53, 56), 34, 0.0), "beam_web": ((45, 47, 50), 32, 0.0),
        "bezel": ((112, 114, 118), 96, 0.45), "collar": ((54, 56, 59), 40, 0.0), "yoke": ((112, 114, 118), 102, 0.55),
        "barrel": ((108, 110, 114), 102, 0.55), "spine": ((43, 45, 48), 30, 0.0), "recess": ((42, 44, 47), 34, 0.0)},
    "Satin Titanium": {
        "skin": ((156, 156, 157), 118, 0.62), "beam": ((156, 156, 157), 122, 0.66), "beam_web": ((132, 133, 135), 108, 0.60),
        "bezel": ((132, 134, 137), 104, 0.40), "collar": ((75, 77, 81), 88, 0.35), "yoke": ((75, 77, 81), 90, 0.35),
        "barrel": ((142, 143, 145), 120, 0.65), "spine": DARK, "recess": DARK},
}
STENCIL = {"Restock White": (92, 94, 97), "Slate Gunmetal": (152, 154, 156), "Matte Thermal": (98, 100, 103),
           "Satin Titanium": (88, 90, 94)}
SEAM_RING = {f: SPEC[f]["bezel"][0] for f in FINISHES}
# brushed strength, grain axis = the long axis of the part
BRUSH = {"collar": 0.8, "yoke": 0.8, "barrel": 0.8, "tongue": 0.8, "foot": 0.8, "foot_boss": 0.6, "midstage": 0.7, "rod": 0.12,
         "pin": 0.4, "bolt": 0.3, "bezel": 0.3, "engine": 0.4}
WEAR = {"collar": 0.75, "yoke": 0.85, "barrel": 0.75, "tongue": 0.90, "foot": 0.95, "beam": 0.22, "beam_web": 0.10, "skin": 0.12,
        "bezel": 0.35, "pin": 0.30, "bolt": 0.30, "spine": 0.12}
PAINTED = ("skin", "beam", "beam_web")

# tank panel layout in cylindrical metres: stencil box, seam heights, bead slots
STENCIL_AZ, STENCIL_Z, STENCIL_W, STENCIL_H = -37.5, 2.92, 0.47, 0.1175    # centred on its own 15 deg atlas patch
Z_SEAMS = (1.285, 2.395, 3.345)
RING_Z = 3.352


def lin(rgb):
    return tuple((c / 255 / 12.92 if c / 255 <= 0.04045 else ((c / 255 + 0.055) / 1.055) ** 2.4) for c in rgb) + (1.0,)


def stencil_image():
    """White-on-black ALR-37 mask, generated once into tex/."""
    p = TEX / "alr37_stencil.png"
    if not p.exists():
        TEX.mkdir(exist_ok=True)
        subprocess.run(["/usr/bin/ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=black:s=1024x256", "-vf",
                        f"drawtext=fontfile={FONT}:text='ALR-37':expansion=none:fontsize=236:fontcolor=white"
                        ":x=(w-text_w)/2:y=(h-text_h)/2", "-frames:v", "1", str(p)], check=True)
    img = bpy.data.images.load(str(p), check_existing=True)
    img.colorspace_settings.name = "Non-Color"
    return img


# Texture bake switch: None renders normally; "albedo" / "smooth" emit those channels, "normal" keeps the BSDF.
# While baking, hull noise is folded to a 30 deg period so one 90 deg tile meets itself on 3x / 4x / 6x hulls.
BAKE = {"mode": None}


class Net:
    """Terse shader-graph builder."""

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

    def m(self, op, a, b=0.0, c=0.0, clamp=False):
        node = self.n("ShaderNodeMath", operation=op, use_clamp=clamp)
        for i, v in enumerate((a, b, c)[:len(node.inputs)]):
            self.set(node.inputs[i], v)
        return node.outputs[0]

    def add(self, a, b):
        return self.m("ADD", a, b)

    def mul(self, a, b):
        return self.m("MULTIPLY", a, b)

    def ramp(self, v, a, b):
        """0 at a -> 1 at b, clamped; a > b inverts."""
        return self.m("MULTIPLY_ADD", v, 1.0 / (b - a), -a / (b - a), clamp=True)

    def mix(self, fac, a, b, blend="MIX"):
        node = self.n("ShaderNodeMix", data_type="RGBA", blend_type=blend, clamp_factor=True)
        self.set(node.inputs[0], fac)
        self.set(node.inputs[6], a)
        self.set(node.inputs[7], b)
        return node.outputs[2]

    def grey(self, v):
        return self.n("ShaderNodeCombineColor", {0: v, 1: v, 2: v}).outputs[0]

    def noise(self, vec, scale, detail=2.0, stretch=None):
        if stretch:
            vec = self.n("ShaderNodeMapping", {"Vector": vec, "Scale": stretch}).outputs[0]
        return self.n("ShaderNodeTexNoise", {"Vector": vec, "Scale": scale, "Detail": detail}).outputs["Fac"]

    def line(self, dist, half, soft=0.0015):
        """1 inside |dist| < half, soft edge."""
        return self.ramp(self.m("ABSOLUTE", dist), half + soft, half)


def _fold(g, co, n=12):
    """Isometric n-fold wrap of the hull angle: theta -> n * theta on a circle n times smaller."""
    x, y, z = g.n("ShaderNodeSeparateXYZ", {0: co}).outputs
    t = g.mul(g.m("ARCTAN2", y, x), float(n))
    rad = g.m("DIVIDE", g.m("SQRT", g.add(g.mul(x, x), g.mul(y, y))), float(n))
    return g.n("ShaderNodeCombineXYZ", {0: g.mul(rad, g.m("COSINE", t)), 1: g.mul(rad, g.m("SINE", t)), 2: z}).outputs[0]


def _tank_detail(g, co):
    """Panel seams, bead slots, rivets, per-panel tone, seam ring, stencil. Returns a dict of masks."""
    xyz = g.n("ShaderNodeSeparateXYZ", {0: co}).outputs
    z = xyz[2]
    theta = g.m("DEGREES", g.m("ARCTAN2", xyz[1], xyz[0]))
    per_deg = math.radians(1.0) * K.R
    rad = g.m("SQRT", g.add(g.mul(xyz[0], xyz[0]), g.mul(xyz[1], xyz[1])))
    on_skin = g.ramp(rad, K.R - 0.022, K.R - 0.012)

    def between(a, b):
        return g.mul(g.m("GREATER_THAN", z, a), g.m("LESS_THAN", z, b))

    def spaced(pitch, offset):
        """Arc distance (m) to the nearest line of an angular pitch."""
        return g.mul(g.m("PINGPONG", g.add(theta, 720.0 - offset), pitch / 2), per_deg)
    seam = 0.0
    for zs in Z_SEAMS:
        seam = g.m("MAXIMUM", seam, g.line(g.m("SUBTRACT", z, zs), 0.0030))
    rows = ((K.Z_TANK_BOT, Z_SEAMS[0], 30.0, 15.0), (Z_SEAMS[0], Z_SEAMS[1], 45.0, 22.5), (Z_SEAMS[1], Z_SEAMS[2], 90.0, 30.0))
    panel = 0.0
    for i, (a, b, pitch, off) in enumerate(rows):
        inside = between(a, b)
        seam = g.m("MAXIMUM", seam, g.mul(inside, g.line(spaced(pitch, off), 0.0030)))
        if BAKE["mode"]:        # tone must agree at +-30 and +-45 deg, where hull sectors meet
            if i == 2:
                panel = g.add(panel, g.mul(inside, 0.5))
                continue
            cell = g.m("FLOOR", g.m("DIVIDE", g.add(g.m("PINGPONG", g.add(theta, 720.0), 45.0), 720.0 - off), pitch))
        else:
            cell = g.m("FLOOR", g.m("DIVIDE", g.add(theta, 720.0 - off), pitch))
        rnd = g.n("ShaderNodeTexWhiteNoise", {"W": g.add(cell, 17.3 * i)}, noise_dimensions="1D").outputs["Value"]
        panel = g.add(panel, g.mul(inside, rnd))
    # ReStock-style stamped vertical bead slots in the lower row
    dz = g.m("MAXIMUM", g.m("SUBTRACT", g.m("ABSOLUTE", g.m("SUBTRACT", z, 1.080)), 0.090), 0.0)
    du = spaced(3.0, 1.5)
    slot = g.m("SQRT", g.add(g.mul(du, du), g.mul(dz, dz)))
    bead = g.ramp(slot, 0.020, 0.014)
    rim = g.line(g.m("SUBTRACT", slot, 0.0185), 0.0016)
    # flush rivets either side of the two main ring seams
    rivet = 0.0
    dr = spaced(3.0, 0.0)
    for zs in (Z_SEAMS[0] + 0.030, Z_SEAMS[2] - 0.030):
        d = g.m("SUBTRACT", z, zs)
        rivet = g.m("MAXIMUM", rivet, g.ramp(g.m("SQRT", g.add(g.mul(dr, dr), g.mul(d, d))), 0.0085, 0.0060))
    u = g.add(g.m("DIVIDE", g.mul(g.m("SUBTRACT", theta, STENCIL_AZ), per_deg), STENCIL_W), 0.5)
    v = g.add(g.m("DIVIDE", g.m("SUBTRACT", z, STENCIL_Z), STENCIL_H), 0.5)
    sten = g.n("ShaderNodeTexImage", {"Vector": g.n("ShaderNodeCombineXYZ", {0: u, 1: v}).outputs[0]}, image=stencil_image(),
               extension="CLIP").outputs[0]
    ring = g.m("GREATER_THAN", z, RING_Z)
    return {"seam": g.mul(seam, on_skin), "rim": g.mul(rim, on_skin), "bead": g.mul(bead, on_skin),
            "rivet": g.mul(rivet, on_skin), "panel": panel, "ring": g.mul(ring, on_skin), "stencil": g.mul(sten, on_skin)}


def _build(slot, finish):
    marked = slot == "skin_mark"            # bake-only slot: the one hull patch that carries the stencil
    slot = "skin" if marked else slot
    rgb, smooth, metal = SPEC[finish].get(slot) or COMMON[slot]
    mat = bpy.data.materials.new("skin_mark" if marked else slot)
    mat.use_nodes = True
    g = Net(mat)
    out, bsdf = g.n("ShaderNodeOutputMaterial"), g.n("ShaderNodeBsdfPrincipled")
    g.t.links.new(bsdf.outputs[0], out.inputs[0])
    co = g.n("ShaderNodeTexCoord").outputs["Object"]
    oc = co
    if BAKE["mode"] and slot in ("skin", "collar"):
        co = _fold(g, co)
    rough0 = 1.0 - smooth / 255.0
    painted = slot in PAINTED and metal < 0.2
    brush = BRUSH.get(slot, (1.0 if finish == "Satin Titanium" else 0.7) if slot in PAINTED and metal >= 0.2 else 0.0)

    # tone: broad drift, spray / cast grain, brushed streaks
    drift, grain = g.noise(co, 2.6, 4.0), g.noise(co, 190.0, 1.0)
    tone = g.add(0.95, g.mul(drift, 0.10))
    rough = g.add(rough0 - 0.045, g.mul(drift, 0.09))
    height, dist = g.mul(grain, 1.0), 0.00005
    if painted:                         # faint run-down streaks and horizontal ReStock tone bands
        streak = g.noise(co, 1.0, 3.0, (16.0, 16.0, 0.55))
        band = g.noise(co, 1.0, 1.0, (0.05, 0.05, 3.2))
        tone = g.add(tone, g.add(g.mul(streak, 0.055), g.add(g.mul(band, 0.05), -0.052)))
    if brush:
        # shoe grain runs toe-heel, everything else along the part axis
        axis = (7.0, 420.0, 420.0) if slot.startswith("foot") else (420.0, 420.0, 7.0)
        coarse = tuple(c / 9.0 for c in axis)           # broad streaks still read at VAB distance
        lay = g.add(g.mul(g.noise(co, 1.0, 2.0, axis), 0.5), g.mul(g.noise(co, 1.0, 4.0, coarse), 0.5))
        tone = g.mul(tone, g.add(1.0 - 0.26 * brush, g.mul(lay, 0.52 * brush)))
        rough = g.add(rough, g.mul(g.add(lay, -0.5), 0.42 * brush))
        height, dist = lay, 0.00006
        g.set(bsdf.inputs["Anisotropic"], 0.35 * brush)
    col = g.mix(1.0, lin(rgb), g.grey(tone), "MULTIPLY")

    if slot == "skin":
        d = _tank_detail(g, oc)
        ptone = g.add(0.975, g.mul(d["panel"], 0.050))
        col = g.mix(1.0, col, g.grey(ptone), "MULTIPLY")
        col = g.mix(g.mul(d["ring"], 0.92), col, g.mix(1.0, lin(SEAM_RING[finish]), g.grey(tone), "MULTIPLY"))
        rough = g.add(rough, g.mul(d["ring"], (smooth - SPEC[finish]["bezel"][1]) / 255.0))
        col = g.mix(g.mul(d["bead"], 0.10), col, lin([c * 0.55 for c in rgb]))
        dark = g.m("MAXIMUM", g.mul(d["seam"], 0.66), g.m("MAXIMUM", g.mul(d["rim"], 0.34), g.mul(d["rivet"], 0.22)))
        col = g.mix(dark, col, lin([c * 0.40 for c in rgb]))
        chip = g.ramp(g.noise(co, 60.0, 4.0), 0.32, 0.44)
        if marked or not BAKE["mode"]:
            col = g.mix(g.mul(d["stencil"], g.add(0.58, g.mul(chip, 0.22))), col, lin(STENCIL[finish]))
        height = g.add(g.mul(grain, 0.012), g.add(g.mul(d["rivet"], 0.35), g.mul(g.add(d["seam"], g.mul(d["bead"], 0.9)), -1.0)))
        dist = 0.0035
    elif slot in ("spine", "bulkhead", "recess"):   # sintered TPS: mottled, soot toward the engine end
        mottle = g.ramp(g.noise(co, 9.0, 5.0), 0.35, 0.70)
        col = g.mix(g.mul(mottle, 0.30), col, lin([c * 0.70 for c in rgb]))
        if slot == "bulkhead":
            xyz = g.n("ShaderNodeSeparateXYZ", {0: co}).outputs
            rad = g.m("SQRT", g.add(g.mul(xyz[0], xyz[0]), g.mul(xyz[1], xyz[1])))
            ash = g.mul(g.ramp(rad, 0.9, 1.7), g.ramp(g.noise(co, 3.5, 5.0), 0.35, 0.68))
            col = g.mix(g.mul(ash, 0.40), col, lin((92, 90, 87)))
        height, dist = g.noise(co, 120.0, 3.0), 0.00035
    elif slot == "collar":                          # light soot fading up from the engine rim
        z = g.n("ShaderNodeSeparateXYZ", {0: oc}).outputs[2]
        soot = g.mul(g.ramp(z, 0.42, 0.02), g.ramp(g.noise(co, 1.0, 4.0, (7.0, 7.0, 1.4)), 0.36, 0.70))
        col = g.mix(g.mul(soot, 0.45), col, lin((46, 47, 49)))
        rough = g.add(rough, g.mul(soot, 0.14))
    elif slot == "barrel" and finish in ("Slate Gunmetal", "Matte Thermal"):   # LT-1 style trim band
        z = g.n("ShaderNodeSeparateXYZ", {0: co}).outputs[2]
        band = g.mul(g.m("GREATER_THAN", z, 0.930), g.m("LESS_THAN", z, 1.040))
        col = g.mix(band, col, g.mix(1.0, lin(SPEC["Slate Gunmetal"]["bezel"][0]), g.grey(tone), "MULTIPLY"))
        rough = g.add(rough, g.mul(band, 0.10))
    elif slot == "pin":                             # MoS2 dry film, rubbed through in patches
        film = g.ramp(g.noise(co, 34.0, 4.0), 0.62, 0.36)
        col = g.mix(g.mul(film, 0.50), col, lin((58, 60, 64)))
        rough = g.add(rough, g.mul(film, 0.16))
    elif slot in ("sole", "wiper"):
        height, dist = g.noise(co, 70.0, 3.0), 0.0003
    elif slot == "engine":
        z = g.n("ShaderNodeSeparateXYZ", {0: co}).outputs[2]
        col = g.mix(g.mul(g.ramp(z, -1.15, -1.58), 0.45), col, lin((92, 84, 78)))

    # crevice AO: grime in corners; dry regolith dust in the sole's lug gaps
    if slot != "rod":
        reach = {"skin": 0.10, "beam": 0.10, "beam_web": 0.08, "sole": 0.022}.get(slot, 0.05)
        ao = g.n("ShaderNodeAmbientOcclusion", {"Distance": reach}, samples=8 if BAKE["mode"] else 4,
                 only_local=bool(BAKE["mode"])).outputs["AO"]
        occ = g.m("SUBTRACT", 1.0, ao, clamp=True)
        if slot == "sole":
            dust = g.mul(g.ramp(occ, 0.25, 0.75), g.ramp(g.noise(co, 14.0, 4.0), 0.30, 0.62))
            col = g.mix(g.mul(dust, 0.42), col, lin((122, 116, 106)))
        else:
            col = g.mix(g.mul(occ, 0.60 if painted else 0.75), col, lin([c * (0.55 if painted else 0.40) for c in rgb]))
        rough = g.add(rough, g.mul(occ, 0.08))

    normal = g.n("ShaderNodeBevel", {"Radius": 0.0032}, samples=4).outputs[0] if slot not in ("sole", "wiper", "rod") else None
    if WEAR.get(slot):                              # burnish only where the bevelled normal leaves the face normal
        face = g.n("ShaderNodeNewGeometry").outputs["Normal"]
        split = g.n("ShaderNodeVectorMath", {0: normal, 1: face}, operation="DISTANCE").outputs["Value"]
        edge = g.mul(g.ramp(split, 0.065, 0.34), g.ramp(g.noise(co, 24.0, 4.0), 0.30, 0.54))
        wear = g.mul(edge, WEAR[slot])
        col = g.mix(wear, col, lin((206, 207, 206) if painted and rgb[0] > 150 else (166, 169, 173)))
        rough = g.m("SUBTRACT", rough, g.mul(wear, 0.05 if painted else 0.20))
    bump = g.n("ShaderNodeBump", {"Height": height, "Distance": dist, "Strength": 1.0})
    if normal:
        g.set(bump.inputs["Normal"], normal)
    for sock, val in (("Base Color", col), ("Roughness", g.m("MAXIMUM", rough, 0.12, clamp=True)), ("Metallic", metal),
                      ("Specular IOR Level", 0.35 if metal < 0.2 else 0.5), ("Coat Weight", 0.0), ("Normal", bump.outputs[0])):
        g.set(bsdf.inputs[sock], val)
    if BAKE["mode"] in ("albedo", "smooth"):
        val = col if BAKE["mode"] == "albedo" else g.grey(g.m("SUBTRACT", 1.0, g.m("MAXIMUM", rough, 0.12, clamp=True), clamp=True))
        g.t.links.new(g.n("ShaderNodeEmission", {"Color": val}).outputs[0], out.inputs[0])
    mat.diffuse_color = lin(rgb)
    return mat


def make(finish="Restock White"):
    """Every slot builder.build() asks for, in one finish."""
    mats = {s: _build(s, finish) for s in (*SPEC[finish], *COMMON, *(("skin_mark",) if BAKE["mode"] else ()))}
    gnd = bpy.data.materials.new("ground")
    gnd.use_nodes = True
    g = Net(gnd)
    out, b = g.n("ShaderNodeOutputMaterial"), g.n("ShaderNodeBsdfPrincipled", {"Roughness": 0.92, "Specular IOR Level": 0.2})
    co = g.n("ShaderNodeTexCoord").outputs["Object"]
    g.set(b.inputs["Base Color"], g.mix(1.0, lin((168, 170, 173)), g.grey(g.add(0.96, g.mul(g.noise(co, 1.4, 4.0), 0.08))), "MULTIPLY"))
    g.t.links.new(b.outputs[0], out.inputs[0])
    mats["ground"] = gnd
    return mats
