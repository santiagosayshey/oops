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
    "engine": ((58, 58, 61), 118, 0.55), "tongue": ((86, 88, 92), 106, 0.45),
}
# recessed engine bay: matte carbon and brushed titanium in every finish
TITAN, CARBON = ((151, 153, 157), 134, 0.70), ((47, 49, 52), 40, 0.0)
COMMON.update({"bay_tps": CARBON, "bay_cap": CARBON, "bay_dome": ((50, 52, 56), 46, 0.0), "bay_cup_s": ((43, 44, 47), 38, 0.0), "bay_cup_l": ((43, 44, 47), 38, 0.0), "bay_gun": ((88, 90, 95), 114, 0.45),
               "bay_line": ((70, 72, 76), 94, 0.45), "bay_web": ((149, 151, 155), 130, 0.70), "bay_box": ((149, 151, 155), 130, 0.70),
               "bay_rim": ((148, 150, 154), 126, 0.65), **{f"bay_ring_{k}": TITAN for k in "sl134h"}})
# baked bolt circles (r, pitch deg, first deg, head radius); pitches divide the 60 deg atlas sector
BAY_BOLTS = {"bay_ring_s": (0.374, 30, 15, 0.013), "bay_ring_l": (0.516, 20, 10, 0.014), "bay_ring_1": (0.820, 10, 5, 0.013),
             "bay_ring_h": (0.650, 15, 7.5, 0.014), "bay_ring_3": (0.249, 30, 15, 0.014), "bay_ring_4": (0.336, 30, 15, 0.013),
             "bay_rim": (1.806, 7.5, 3.75, 0.017)}
TILE_R = (0.42, 0.80, 1.16, 1.47)               # floor tile rings and the joint pitch of each band
TILE_PITCH = (60, 30, 20, 15, 12)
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
        "bezel": 0.35, "pin": 0.30, "bolt": 0.30, "spine": 0.12, "bay_gun": 0.55, "bay_line": 0.45, "bay_rim": 0.60}
for _s in ("bay_web", "bay_box", *BAY_BOLTS):
    WEAR.setdefault(_s, 0.90)
    BRUSH[_s] = 0.95
BRUSH.update({"bay_gun": 0.40, "bay_line": 0.40, "bay_web": 0.60, "bay_box": 0.60})
WEAR.update({"bay_web": 0.35, "bay_box": 0.35})      # long thin edges: patchy burnish reads as noise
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


def _bay_detail(g, slot, co):
    """Engine bay relief: tile joints, carbon twill, bolt circles, rivet rows. Returns masks and (height, distance)."""
    x, y, z = g.n("ShaderNodeSeparateXYZ", {0: co}).outputs
    r = g.m("SQRT", g.add(g.mul(x, x), g.mul(y, y)))
    theta = g.add(g.m("DEGREES", g.m("ARCTAN2", y, x)), 720.0)
    hyp = lambda a, b: g.m("SQRT", g.add(g.mul(a, a), g.mul(b, b)))        # noqa: E731
    off = lambda a, b: g.m("SUBTRACT", a, b)                               # noqa: E731

    def spaced(pitch, first=0.0):
        """Arc distance (m) to the nearest radial line."""
        return g.mul(g.mul(g.m("PINGPONG", off(theta, first), pitch / 2), math.radians(1.0)), r)

    def heads(d, rad):
        return g.ramp(d, rad, rad * 0.70), g.line(off(d, rad * 1.22), rad * 0.16)
    zero = g.mul(z, 0.0)
    out = {"dark": zero, "tone": g.add(zero, 1.0), "height": zero, "dist": 0.004}
    if slot in ("bay_tps", "bay_cap", "bay_dome"):              # 2 x 2 twill, plies laid square to each 60 deg sector
        k = 2 * math.pi / 0.026
        warp, weft = g.m("SINE", g.mul(g.add(x, y), k)), g.m("SINE", g.mul(off(x, y), k / 2))
        twill = g.add(0.5, g.mul(g.mul(warp, g.add(0.62, g.mul(weft, 0.38))), 0.5))
        out["tone"], out["height"] = g.add(0.92, g.mul(twill, 0.16)), g.mul(twill, 0.055)
    if slot == "bay_tps":
        seam, rivet, tile = zero, zero, zero
        for q in TILE_R:
            seam = g.m("MAXIMUM", seam, g.line(off(r, q), 0.0045))
        for i, p in enumerate(TILE_PITCH):
            lo, hi = (0.0, *TILE_R)[i], (*TILE_R, 9.0)[i]
            inside = g.mul(g.m("GREATER_THAN", r, lo), g.m("LESS_THAN", r, hi))
            seam = g.m("MAXIMUM", seam, g.mul(inside, g.line(spaced(p), 0.0045)))
            cell = g.m("FLOOR", g.m("DIVIDE", g.m("MODULO", theta, 60.0), float(p)))
            rnd = g.n("ShaderNodeTexWhiteNoise", {"W": g.add(cell, 13.7 * i + 3.0)}, noise_dimensions="1D").outputs["Value"]
            tile = g.add(tile, g.mul(inside, rnd))
            if 0 < i < 4:
                for q in (lo + 0.030, hi - 0.030):
                    rivet = g.m("MAXIMUM", rivet, g.ramp(hyp(off(r, q), spaced(p / 4.0, p / 8.0)), 0.0085, 0.0055))
        out["tone"] = g.mul(out["tone"], g.add(0.84, g.mul(tile, 0.32)))
        out["dark"] = g.add(g.mul(seam, 0.72), g.mul(rivet, 0.18))
        out["height"] = g.add(out["height"], off(g.mul(rivet, 0.45), seam))
    elif slot == "bay_cap":
        out["dark"] = g.mul(g.line(off(r, 0.135), 0.0035), 0.6)
        out["height"] = off(out["height"], g.line(off(r, 0.135), 0.0035))
    elif slot == "bay_dome":                        # crowned harder in the normals than the 45 mm of real height
        ring = g.line(off(r, 0.205), 0.0035)
        out["dark"] = g.mul(ring, 0.5)
        out["height"] = off(g.mul(out["height"], 0.5), g.add(g.mul(ring, 0.6), g.mul(g.mul(r, r), 0.95 / out["dist"])))
    elif slot.startswith("bay_cup"):                # stepped bore: tapered walls, turned lands, black throat
        big = (K.CUP_L if slot.endswith("l") else K.CUP_S)[1][0]
        q = g.m("DIVIDE", r, big)
        depth, wall = zero, zero
        for lo, hi in ((0.30, 0.50), (0.56, 0.74), (0.80, 0.97)):       # 40 deg walls between flat lands
            t = g.ramp(q, hi, lo)
            depth = g.add(depth, g.mul(t, (hi - lo) * big * 0.84))
            wall = g.add(wall, g.mul(g.m("GREATER_THAN", q, lo), g.m("LESS_THAN", q, hi)))
            out["dark"] = g.m("MAXIMUM", out["dark"], g.mul(g.line(off(q, lo - 0.012), 0.012), 0.6))
        out["tone"] = g.add(g.add(0.16, g.mul(g.ramp(q, 0.20, 1.02), 1.25)), g.mul(g.m("SUBTRACT", 1.0, wall, clamp=True), g.mul(g.ramp(q, 0.3, 0.9), 0.45)))
        out["height"], out["dist"] = g.mul(depth, -100.0), 0.01
    elif slot == "bay_gun":                         # fine hoops between the stringers
        rib = g.mul(g.line(g.m("PINGPONG", off(z, 0.004), 0.0095), 0.0026), g.m("GREATER_THAN", r, 1.732))
        out["dark"], out["height"] = g.mul(rib, 0.40), g.mul(rib, -0.8)
    elif slot in ("bay_web", "bay_box"):            # rivet rows on the cap
        row = 0.028 if slot == "bay_web" else 0.082
        cap = g.m("LESS_THAN", z, 0.0520)
        head, ring = heads(hyp(off(g.m("ABSOLUTE", y), row), g.m("PINGPONG", x, 0.060)), 0.0100)
        out["dark"], out["height"] = g.mul(cap, g.mul(ring, 0.40)), g.mul(cap, g.mul(head, 0.8))
    if slot in BAY_BOLTS:
        q, pitch, first, rad = BAY_BOLTS[slot]
        head, ring = heads(hyp(off(r, q), spaced(pitch, first)), rad)
        out["dark"], out["height"], out["dist"] = g.mul(ring, 0.72), off(head, g.mul(ring, 0.3)), 0.0055
    return out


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
    bay, along_x = slot.startswith("bay_"), slot in ("bay_web", "bay_box", "bay_line")
    if BAKE["mode"] and slot in ("skin", "collar") or bay and not along_x:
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
        axis = (7.0, 420.0, 420.0) if slot.startswith("foot") or along_x else (420.0, 420.0, 7.0)
        coarse = tuple(c / 9.0 for c in axis)           # broad streaks still read at VAB distance
        grain_co = co
        if bay and not along_x:                         # lathe-turned: fine across the radius, long around it
            fx, fy, fz = g.n("ShaderNodeSeparateXYZ", {0: co}).outputs
            fr = g.m("SQRT", g.add(g.mul(fx, fx), g.mul(fy, fy)))       # folded radius = r / 12
            div = lambda v: g.m("DIVIDE", v, g.m("MAXIMUM", fr, 1e-4))      # noqa: E731
            grain_co = g.n("ShaderNodeCombineXYZ", {0: g.add(g.mul(fr, 12.0), fz), 1: g.mul(div(fx), 0.0008), 2: g.mul(div(fy), 0.05)}).outputs[0]
        lay = g.add(g.mul(g.noise(grain_co, 1.0, 2.0, axis), 0.5), g.mul(g.noise(grain_co, 1.0, 4.0, coarse), 0.5))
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
    elif bay:
        d = _bay_detail(g, slot, oc)
        col = g.mix(1.0, col, g.grey(d["tone"]), "MULTIPLY")
        col = g.mix(d["dark"], col, lin([c * 0.32 for c in rgb]))
        rough = g.add(rough, g.mul(d["dark"], 0.10))
        soot = g.ramp(g.noise(co, 5.0, 5.0), 0.42, 0.72)                # heat-stained patches
        col = g.mix(g.mul(soot, 0.38 if metal > 0.4 else 0.22), col, lin([c * 0.52 for c in rgb] if metal > 0.4 else (70, 70, 70)))
        rough = g.add(rough, g.mul(soot, 0.05 if metal > 0.4 else 0.0))
        height, dist = g.add(d["height"], g.mul(height, 0.012)), d["dist"]
    elif slot in ("spine", "recess"):               # sintered TPS: mottled
        mottle = g.ramp(g.noise(co, 9.0, 5.0), 0.35, 0.70)
        col = g.mix(g.mul(mottle, 0.30), col, lin([c * 0.70 for c in rgb]))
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
        reach = {"skin": 0.10, "beam": 0.10, "beam_web": 0.08, "sole": 0.022}.get(slot, 0.11 if bay else 0.05)
        ao = g.n("ShaderNodeAmbientOcclusion", {"Distance": reach}, samples=8 if BAKE["mode"] else 4,
                 only_local=bool(BAKE["mode"]) and not bay).outputs["AO"]        # bay parts are baked among their neighbours
        occ = g.m("SUBTRACT", 1.0, ao, clamp=True)
        if slot == "sole":
            dust = g.mul(g.ramp(occ, 0.25, 0.75), g.ramp(g.noise(co, 14.0, 4.0), 0.30, 0.62))
            col = g.mix(g.mul(dust, 0.42), col, lin((122, 116, 106)))
        else:
            col = g.mix(g.mul(occ, 0.60 if painted else 0.75), col, lin([c * (0.55 if painted else 0.40) for c in rgb]))
        rough = g.add(rough, g.mul(occ, 0.08))

    normal = g.n("ShaderNodeBevel", {"Radius": 0.0075 if bay else 0.0032}, samples=4).outputs[0] if slot not in ("sole", "wiper", "rod") else None
    if WEAR.get(slot):                              # burnish only where the bevelled normal leaves the face normal
        face = g.n("ShaderNodeNewGeometry").outputs["Normal"]
        split = g.n("ShaderNodeVectorMath", {0: normal, 1: face}, operation="DISTANCE").outputs["Value"]
        edge = g.mul(g.ramp(split, 0.065, 0.34), g.ramp(g.noise(co, 24.0, 4.0), 0.30, 0.54))
        wear = g.mul(edge, WEAR[slot])
        col = g.mix(wear, col, lin((206, 207, 206) if painted and rgb[0] > 150 else (190, 193, 197) if bay and rgb[0] > 140 else (128, 131, 135) if bay else (166, 169, 173)))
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
