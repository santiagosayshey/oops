"""ALR-18 Phase 2 look-dev: ReStock-calibrated PBR for the four Concept E finishes.

Albedo is sRGB 0-255 and smoothness 0-255, exactly as they will land in the KSP _MainTex
RGB / A channels (KSP/Bumped Specular, _SpecColor 0.50, _Shininess 0.05-0.12). The Cycles
stand-in is roughness = 1 - smoothness / 255, the same law restock_refs.py applies to the
live ReStock maps, so both sides of a parity render share one calibration.

apply(finish) rewrites the materials named in cad.SLOTS in place, so finishes can be
switched without rebuilding geometry.
"""

import math
import subprocess
from dataclasses import dataclass
from pathlib import Path

import bpy

import cad
import kinematics as k

TEX = Path(__file__).resolve().parent / "textures"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf"
FINISHES = ("Slate Gunmetal", "Restock White", "Matte Thermal", "Satin Titanium")
SPEC_COLOR, SHININESS = (0.50, 0.50, 0.50, 1.0), 0.08
WEAR_RADIUS = 0.0032
ROUND_RADIUS = 0.0026  # shader-rounded machined edges, baked into the normal map

# brushed-grain stretch per axis: high frequency across the brushing direction
GRAIN = {"Z": (330.0, 330.0, 7.0), "TURN": (7.0, 7.0, 330.0), "ISO": (150.0, 150.0, 150.0)}


@dataclass(frozen=True)
class Surf:
    rgb: tuple  # sRGB 0-255
    smooth: float  # KSP smoothness alpha 0-255
    metal: float = 0.0
    grain: float = 0.05  # albedo / roughness modulation
    axis: str = "Z"
    wear: float = 0.0  # burnished sharp edges
    wear_rgb: tuple = (150, 153, 157)
    ao: float = 0.60  # crevice darkening
    dust: float = 0.0


SLATE = Surf((106, 107, 108), 112, 0.35, 0.110, wear=0.85)
SLATE_MECH = Surf((101, 102, 104), 118, 0.35, 0.100, wear=0.85)
RECESS = Surf((55, 56, 58), 55, 0.10, 0.06)
WHITE = Surf((194, 195, 194), 50, 0.0, 0.022, wear=0.45, wear_rgb=(128, 129, 131), ao=0.50)
THERMAL = Surf((52, 53, 56), 35, 0.0, 0.080, wear=0.35, wear_rgb=(94, 95, 98))
DARK_TI = Surf((116, 117, 119), 105, 0.50, 0.060, wear=0.40, wear_rgb=(146, 148, 150))
TITANIUM = Surf((153, 153, 154), 112, 0.80, 0.150, wear=0.35, wear_rgb=(172, 173, 175))
BRACKET = Surf((77, 79, 82), 78, 0.25, 0.080, wear=0.70, wear_rgb=(126, 129, 133))
LIGHT_BAND = Surf((144, 147, 151), 70, 0.10, 0.030, wear=0.20)

# Shared by every finish. The footpad is unpainted in all four (Unpainted Footpad Law).
COMMON = {
    cad.FOOT: Surf((93, 95, 99), 86, 0.30, 0.090, "ISO", wear=0.90, dust=0.06),
    cad.FOOT_POCKET: Surf((58, 60, 63), 52, 0.12, 0.070, "ISO", dust=0.05),
    cad.TREAD: Surf((48, 50, 53), 30, 0.0, 0.090, "ISO", dust=0.12),
    cad.RUBBER: Surf((41, 42, 44), 23, 0.0, 0.060, "ISO", ao=0.75, dust=0.05),
    cad.BOOT: Surf((41, 42, 44), 23, 0.0, 0.060, "ISO", ao=0.75, dust=0.05),
    cad.HOSE: Surf((58, 60, 64), 78, 0.20, 0.0),
    cad.PIN: Surf((144, 146, 149), 142, 0.60, 0.040, "ISO"),
    cad.FITTING: Surf((140, 142, 145), 138, 0.60, 0.040, "ISO", wear=0.2),
    cad.BOLT: Surf((116, 118, 121), 136, 0.45, 0.050, "ISO", wear=0.5),
    cad.ROD: Surf((169, 171, 174), 176, 0.75, 0.035, "TURN", ao=0.45),
    cad.RING: Surf((132, 135, 139), 124, 0.45, 0.050, "TURN", wear=0.4),
    cad.POCKET: RECESS,
    cad.JAW: Surf((60, 62, 66), 60, 0.20, 0.060, wear=0.50, wear_rgb=(118, 121, 125)),
}

# "trim" = seam lines beside the band, "ink" = stencil
FINISH = {
    "Slate Gunmetal": {
        cad.ARM: SLATE, cad.SHELL: SLATE, cad.MECH: SLATE_MECH, cad.SHANK: SLATE_MECH,
        cad.BAND: LIGHT_BAND, "trim": (66, 69, 73), "ink": (38, 40, 44),
    },
    "Restock White": {
        cad.ARM: WHITE, cad.SHELL: WHITE, cad.MECH: SLATE_MECH, cad.SHANK: SLATE_MECH,
        cad.BAND: LIGHT_BAND, "trim": (54, 56, 60), "ink": (38, 40, 44),
    },
    "Matte Thermal": {
        cad.ARM: THERMAL, cad.SHELL: THERMAL, cad.MECH: DARK_TI, cad.SHANK: DARK_TI,
        cad.BAND: Surf((82, 83, 86), 40, 0.0, 0.050), "trim": (32, 34, 37), "ink": (166, 168, 170),
        cad.POCKET: Surf((38, 40, 43), 30, 0.0, 0.050), cad.JAW: DARK_TI,
        cad.RING: Surf((116, 117, 119), 112, 0.50, 0.050, "TURN", wear=0.3),
    },
    "Satin Titanium": {
        cad.ARM: TITANIUM, cad.SHELL: TITANIUM, cad.MECH: BRACKET, cad.SHANK: TITANIUM,
        cad.BAND: Surf((78, 81, 86), 80, 0.15, 0.030), "trim": (50, 52, 56), "ink": (174, 176, 179),
        cad.POCKET: Surf((74, 77, 81), 70, 0.20, 0.060), cad.JAW: BRACKET,
    },
}


def lin(c):
    s = c / 255.0
    return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4


def rgba(c):
    return (lin(c[0]), lin(c[1]), lin(c[2]), 1.0)


def stencil_mask():
    """White-on-black ALR-18 marking for the 212 x 140 mm band face."""
    TEX.mkdir(exist_ok=True)
    path = TEX / "alr18_stencil_mask.png"

    def text(s, y, size):
        return (f"drawtext=fontfile={FONT}:expansion=none:text='{s}':x=(w-tw)/2:y={y}:"
                f"fontsize={size}:fontcolor=white")

    def box(x, y, w, h):
        return f"drawbox=x={x}:y={y}:w={w}:h={h}:color=white:t=fill"

    chain = ",".join([
        text("ALR-18", 270, 330), box(240, 610, 1032, 10),
        text("PHOENIX  1.875 M  LANDING GEAR", 660, 62),
        box(120, 110, 90, 10), box(120, 110, 10, 90), box(1302, 110, 90, 10), box(1382, 110, 10, 90),
        box(120, 880, 90, 10), box(120, 800, 10, 90), box(1302, 880, 90, 10), box(1382, 800, 10, 90),
    ])
    subprocess.run(
        ["/usr/bin/ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
         "color=black:s=1512x1000", "-vf", chain, "-frames:v", "1", str(path)],
        check=True, timeout=60,
    )
    img = bpy.data.images.load(str(path), check_existing=True)
    img.colorspace_settings.name = "Non-Color"
    return img


class Graph:
    """Small node-graph builder; every helper returns an output socket."""

    def __init__(self, name):
        self.mat = cad.material(name)
        self.mat.use_nodes = True
        self.nt = self.mat.node_tree
        self.nt.nodes.clear()
        out = self.node("ShaderNodeOutputMaterial")
        self.bsdf = self.node("ShaderNodeBsdfPrincipled")
        self.nt.links.new(self.bsdf.outputs[0], out.inputs["Surface"])
        self.obj = self.node("ShaderNodeTexCoord").outputs["Object"]
        self.x, self.y, self.z = self.split(self.obj)

    def node(self, kind, **attrs):
        n = self.nt.nodes.new(kind)
        for key, v in attrs.items():
            setattr(n, key, v)
        return n

    def plug(self, sock, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.nt.links.new(value, sock)
        else:
            sock.default_value = value

    def split(self, vec):
        n = self.node("ShaderNodeSeparateXYZ")
        self.plug(n.inputs[0], vec)
        return n.outputs[0], n.outputs[1], n.outputs[2]

    def math(self, op, a, b=0.0, clamp=False):
        n = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        self.plug(n.inputs[0], a)
        self.plug(n.inputs[1], b)
        return n.outputs[0]

    def add(self, *vals):
        out = vals[0]
        for v in vals[1:]:
            out = self.math("ADD", out, v)
        return out

    def mul(self, *vals):
        out = vals[0]
        for v in vals[1:]:
            out = self.math("MULTIPLY", out, v)
        return out

    def sub(self, a, b):
        return self.math("SUBTRACT", a, b)

    def absolute(self, a):
        return self.math("ABSOLUTE", a)

    def top(self, *vals):
        out = vals[0]
        for v in vals[1:]:
            out = self.math("MAXIMUM", out, v)
        return out

    def hyp(self, a, b):
        return self.math("SQRT", self.add(self.mul(a, a), self.mul(b, b)))

    def step(self, x, lo, hi):
        """Smooth 0..1 ramp from lo to hi (lo > hi inverts it)."""
        n = self.node("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
        self.plug(n.inputs["Value"], x)
        flip = lo > hi
        n.inputs["From Min"].default_value, n.inputs["From Max"].default_value = sorted((lo, hi))
        if flip:
            n.inputs["To Min"].default_value, n.inputs["To Max"].default_value = 1.0, 0.0
        return n.outputs["Result"]

    def line(self, x, at, half, soft=0.0004):
        """1 on |x - at| < half."""
        return self.step(self.absolute(self.sub(x, at)), half + soft, half)

    def repeat(self, x, start, pitch):
        """Signed distance to the nearest point of a periodic row."""
        t = self.math("DIVIDE", self.sub(x, start), pitch)
        return self.mul(self.sub(t, self.math("ROUND", t)), pitch)

    def mix(self, fac, a, b, blend="MIX"):
        n = self.node("ShaderNodeMix", data_type="RGBA", blend_type=blend)
        self.plug(n.inputs["Factor"], fac)
        cols = [s for s in n.inputs if s.type == "RGBA"]
        self.plug(cols[0], a)
        self.plug(cols[1], b)
        return next(s for s in n.outputs if s.type == "RGBA")

    def noise(self, scale, detail=3.0):
        mp = self.node("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = scale
        self.plug(mp.inputs["Vector"], self.obj)
        n = self.node("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = 1.0
        n.inputs["Detail"].default_value = detail
        self.plug(n.inputs["Vector"], mp.outputs["Vector"])
        return n.outputs["Fac"]


class Layered(Graph):
    """Base recipe shared by all slots; detail functions edit col / rough / height."""

    def __init__(self, name, s):
        super().__init__(name)
        self.s = s
        self.base_normal = None  # set by moulded parts that bake their own relief
        streak = self.sub(self.noise(GRAIN[s.axis]), 0.5)
        blot = self.sub(self.noise((11.0, 11.0, 7.0), 4.0), 0.5)
        vary = self.add(self.mul(streak, s.grain * 3.0), self.mul(blot, s.grain * 2.8))
        self.col = self.tint(rgba(s.rgb), self.add(vary, 1.0))
        self.rough = self.sub(1.0 - s.smooth / 255.0, self.mul(vary, 0.9))
        self.height = self.mul(streak, 0.00010 if s.metal else 0.00005)

    def tint(self, col, gain):
        grey = self.node("ShaderNodeCombineColor")
        for i in range(3):
            self.plug(grey.inputs[i], gain)
        return self.mix(1.0, col, grey.outputs[0], "MULTIPLY")

    def paint(self, fac, rgb, smooth=None):
        self.col = self.mix(fac, self.col, rgba(rgb))
        if smooth is not None:
            self.rough = self.add(
                self.mul(self.rough, self.sub(1.0, fac)), self.mul(fac, 1.0 - smooth / 255.0)
            )

    def raise_by(self, mask, metres):
        self.height = self.add(self.height, self.mul(mask, metres))

    def groove(self, mask, rgb, depth=0.0006, strength=0.85):
        self.paint(self.mul(mask, strength), rgb)
        self.raise_by(mask, -depth)

    def fastener(self, dist, radius, mask, dark):
        """Flush rivet: dark ring groove, slightly domed head."""
        ring = self.mul(self.line(dist, radius, 0.0013), mask)
        head = self.mul(self.step(dist, radius, radius * 0.3), mask)
        self.groove(ring, dark, 0.0005, 0.80)
        self.raise_by(head, 0.0004)

    def pleats(self, z_crest, pitch, tilt, slope):
        """Analytic normal of a revolved pleated sleeve on a smooth, continuous mesh."""
        rad = self.math("MAXIMUM", self.hyp(self.x, self.y), 1e-5)
        wave = self.math("SINE", self.mul(self.sub(self.z, z_crest), 2 * math.pi / pitch))
        vec = self.node("ShaderNodeCombineXYZ")
        self.plug(vec.inputs[0], self.math("DIVIDE", self.x, rad))
        self.plug(vec.inputs[1], self.math("DIVIDE", self.y, rad))
        self.plug(vec.inputs[2], self.add(self.mul(wave, slope), tilt))
        turn = self.node("ShaderNodeVectorTransform", vector_type="NORMAL", convert_from="OBJECT",
                         convert_to="WORLD")
        self.plug(turn.inputs[0], vec.outputs[0])
        unit = self.node("ShaderNodeVectorMath", operation="NORMALIZE")
        self.plug(unit.inputs[0], turn.outputs[0])
        self.base_normal = unit.outputs[0]

    def finish(self, shader_ao=True):
        """Wire the surface. shader_ao=False leaves AO and edge wear to separate bake passes."""
        s, b = self.s, self.bsdf
        if s.dust:
            _, _, up = self.split(self.node("ShaderNodeNewGeometry").outputs["Normal"])
            speck = self.step(self.noise((48.0, 48.0, 48.0), 6.0), 0.42, 0.74)
            fac = self.mul(speck, self.add(self.mul(up, 0.5), 0.5), s.dust * 2.2)
            self.paint(fac, (132, 130, 126), 30)
        self.wear = None
        if shader_ao:
            self._occlude(s)
        bump = self.node("ShaderNodeBump")
        if self.base_normal is not None:
            self.plug(bump.inputs["Normal"], self.base_normal)
        elif s.wear:
            soft = self.node("ShaderNodeBevel", samples=4)
            soft.inputs["Radius"].default_value = ROUND_RADIUS
            self.plug(bump.inputs["Normal"], soft.outputs["Normal"])
        bump.inputs["Strength"].default_value = 1.0
        bump.inputs["Distance"].default_value = 1.0
        self.plug(bump.inputs["Height"], self.height)
        self.plug(b.inputs["Normal"], bump.outputs["Normal"])
        self.plug(b.inputs["Base Color"], self.col)
        self.plug(b.inputs["Roughness"], self.math("MAXIMUM", self.rough, 0.28))
        b.inputs["Metallic"].default_value = s.metal
        b.inputs["Specular IOR Level"].default_value = 0.5 if s.metal else 0.35
        b.inputs["Coat Weight"].default_value = 0.0
        b.inputs["Anisotropic"].default_value = 0.0
        return self.mat

    def _occlude(self, s):
        """Crevice darkening and burnished convex edges."""
        ao = self.node("ShaderNodeAmbientOcclusion", samples=4)
        ao.inputs["Distance"].default_value = 0.032
        shade = self.math("MULTIPLY", self.sub(1.0, ao.outputs["AO"]), s.ao, clamp=True)
        self.col = self.mix(shade, self.col, rgba((23, 24, 26)))
        self.rough = self.add(self.rough, self.mul(shade, 0.10))
        if s.wear:
            bev = self.node("ShaderNodeBevel", samples=4)
            bev.inputs["Radius"].default_value = WEAR_RADIUS
            dot = self.node("ShaderNodeVectorMath", operation="DOT_PRODUCT")
            self.plug(dot.inputs[0], bev.outputs["Normal"])
            self.plug(dot.inputs[1], self.node("ShaderNodeNewGeometry").outputs["Normal"])
            edge = self.step(self.sub(1.0, dot.outputs["Value"]), 0.012, 0.09)
            chip = self.step(self.noise((62.0, 62.0, 62.0), 5.0), 0.36, 0.60)
            # concave corners also bend the bevel normal: AO keeps wear off them
            self.wear = self.mul(edge, chip, self.step(ao.outputs["AO"], 0.45, 0.80))
            fac = self.mul(self.wear, s.wear)
            self.col = self.mix(fac, self.col, rgba(s.wear_rgb))
            self.rough = self.sub(self.rough, self.mul(fac, 0.12))


# ------------------------------------------------------------------ slot details
def _arm(g, trim):
    """Flush rivet rows down the milled rails, seams at the band edges."""
    p0, p1 = k.POCKET_SPAN
    pitch = (p1 - p0) / 12
    dz = g.repeat(g.z, p0 + pitch / 2, pitch)
    along = g.mul(g.step(g.z, p0, p0 + 0.004), g.step(g.z, p1, p1 - 0.004))
    face_top = g.mul(along, g.step(g.x, -k.ARM_TOP + 0.003, -k.ARM_TOP + 0.001))
    d = g.hyp(g.sub(g.absolute(g.y), 0.0925), dz)
    g.fastener(d, 0.0052, face_top, trim)
    face_side = g.mul(along, g.step(g.absolute(g.y), k.ARM_HW - 0.003, k.ARM_HW - 0.001))
    row = g.sub(g.absolute(g.add(g.x, 0.0165)), 0.0665)
    g.fastener(g.hyp(row, dz), 0.0048, face_side, trim)
    b0, b1 = k.BAND_SEGMENT
    seams = g.top(*(g.line(g.z, z, 0.0012) for z in (b0 - 0.012, b1 + 0.010, p1 - 0.006)))
    g.groove(seams, trim, 0.0005, 0.75)


def _shell(g, trim):
    """Collar rims: rivet line top and bottom, vertical splice seams between bays."""
    rad = g.hyp(g.x, g.y)
    ang = g.math("ARCTAN2", g.y, g.x)
    on_rim = g.top(*(g.line(rad, r, 0.0022) for r in (k.COLLAR_RIM_R - 0.0006,
                                                      k.BRACKET_RIM_R - 0.0004)))
    step = math.radians(3.0)
    arc = g.mul(g.repeat(ang, step / 2, step), k.COLLAR_RIM_R)
    for z in (sum(k.RIM_LOW) / 2, sum(k.RIM_HIGH) / 2):
        g.fastener(g.hyp(arc, g.sub(g.z, z)), 0.0042, on_rim, trim)
    # SlimFlange pads: two flush M16 heads per pad, carried by the maps instead of geometry
    pad = math.radians(math.degrees(math.asin(k.BAY_HALF / k.COLLAR_RIB_R)) + k.PAD_DEG / 2)
    fold = g.absolute(g.repeat(ang, 0.0, math.radians(k.SECTOR_DEG)))
    side_arc = g.mul(g.sub(fold, pad), k.COLLAR_RIB_R)
    on_pad = g.line(rad, k.COLLAR_RIB_R - 0.0002, 0.0012)
    for z in (0.058, 0.162):
        d = g.hyp(side_arc, g.sub(g.z, z))
        g.paint(g.mul(g.step(d, 0.0135, 0.0120), on_pad, 0.75), (118, 120, 123), 134)
        g.fastener(d, 0.0140, on_pad, trim)
        g.groove(g.mul(g.step(d, 0.0052, 0.0042), on_pad), trim, 0.0012, 0.8)
    # trunnion backing plate: machined border groove just inside the outline
    on_plate = g.mul(
        g.step(g.absolute(g.sub(rad, k.PLATE_R)), 0.002, 0.001),
        g.step(g.z, k.PLATE_Z[0], k.PLATE_Z[0] + 0.004),
    )
    side = g.line(g.absolute(g.mul(ang, k.PLATE_R)), k.PLATE_HALF - 0.010, 0.0010)
    g.groove(g.mul(on_plate, side), trim, 0.0005, 0.7)


# (x, z, pin radius) in whichever object frame carries the boss: Trunnion, Arm, Shank, struts
PIN_SITES = (
    (k.H[0], k.H[1], k.PIN_H_R),
    (k.K_OFF, k.L_UPPER, k.PIN_K_R),
    (k.C_OFF, k.D_CLEVIS, k.PIN_C_R),
    (0.0, k.L_SHANK, k.PIN_A_R),
    (0.0, 0.0, k.PIN_C_R),
)


def _pin_halo(g, trim):
    """MoS2 dry-film smear and a turned ring around every hinge pin."""
    halo = ring = None
    rag = g.mul(g.sub(g.noise((90.0, 90.0, 90.0), 4.0), 0.5), 0.010)
    for x, z, r in PIN_SITES:
        d = g.sub(g.hyp(g.sub(g.x, x), g.sub(g.z, z)), r)
        smear = g.step(g.add(d, rag), 0.011, 0.003)
        turned = g.line(d, 0.0145, 0.0007)
        halo = smear if halo is None else g.top(halo, smear)
        ring = turned if ring is None else g.top(ring, turned)
    g.paint(g.mul(halo, 0.80), (45, 46, 50), 100)
    g.groove(ring, trim, 0.0004, 0.45)


def _pin(g, _trim):
    """Satin end caps with a turned groove; shaft and chamfer keep the dark MoS2 film."""
    dist = None
    for x, z, _ in ((0.0, 0.0, 0), *PIN_SITES[1:4]):
        d = g.hyp(g.sub(g.x, x), g.sub(g.z, z))
        dist = d if dist is None else g.math("MINIMUM", dist, d)
    obj_n = g.node("ShaderNodeTexCoord").outputs["Normal"]
    _, ny, _ = g.split(obj_n)
    shaft = g.step(g.absolute(ny), 0.93, 0.80)
    g.groove(g.line(dist, 0.029, 0.0011), (60, 62, 66), 0.0006, 0.75)
    g.groove(g.step(dist, 0.0085, 0.0070), (40, 41, 44), 0.0012, 0.9)
    g.paint(g.mul(shaft, 0.92), (47, 48, 52), 104)


def _pocket(g, _trim):
    """Faint cutter step-over left by the ball-end mill."""
    path = g.math("SINE", g.mul(g.add(g.x, g.y, g.z), 2 * math.pi / 0.011))
    g.raise_by(path, 0.00006)
    g.col = g.tint(g.col, g.add(1.0, g.mul(path, 0.045)))


def _shank(g, trim):
    _pin_halo(g, trim)
    seams = g.line(g.z, k.SHANK_BAND[0] - 0.007, 0.0010)
    g.groove(seams, trim, 0.0005, 0.7)


def _band(g, trim, ink):
    """Stencil on the outer face, repeated on the under face for the stowed view."""
    b0, b1 = k.BAND_SEGMENT
    width = 2 * (k.ARM_HW - k.ARM_CHAMFER)
    u = g.add(g.math("DIVIDE", g.y, width), 0.5)
    v = g.math("DIVIDE", g.sub(g.z, b0), b1 - b0)
    under = g.math("GREATER_THAN", g.x, 0.0)
    # outward viewer: deployed top face reads downhill, stowed underside reads uphill
    v = g.add(g.mul(v, under), g.mul(g.sub(1.0, v), g.sub(1.0, under)))
    uv = g.node("ShaderNodeCombineXYZ")
    g.plug(uv.inputs[0], u)
    g.plug(uv.inputs[1], v)
    img = g.node("ShaderNodeTexImage", image=stencil_mask(), extension="CLIP")
    g.plug(img.inputs["Vector"], uv.outputs[0])
    flat = g.top(g.step(g.x, -k.ARM_TOP + 0.003, -k.ARM_TOP + 0.001),
                 g.step(g.x, k.ARM_UNDER - 0.003, k.ARM_UNDER - 0.001))
    worn = g.step(g.noise((80.0, 80.0, 80.0), 5.0), 0.26, 0.40)
    g.paint(g.mul(img.outputs["Color"], flat, worn, 0.90), ink)
    g.groove(g.top(g.line(g.z, b0 + 0.004, 0.0014), g.line(g.z, b1 - 0.004, 0.0014)), trim,
             0.0004, 0.85)


def _hose(g, _trim):
    """Two opposed helices along the hose UV give a woven diagonal braid."""
    uv = g.node("ShaderNodeUVMap", uv_map="Detail")
    u, v, _ = g.split(uv.outputs[0])
    ang = g.mul(v, 2 * math.pi * 5)
    run = g.mul(u, 2 * math.pi * 26)
    over = g.mul(g.math("SINE", g.add(ang, run)), g.math("SINE", g.sub(ang, run)))
    weave = g.add(g.mul(over, 0.5), 0.5)
    g.col = g.mix(weave, g.mix(0.6, g.col, rgba((22, 23, 25))), rgba((104, 107, 111)))
    g.raise_by(weave, 0.0009)


def _rubber(g, _trim):
    """Mould-flash speckle so the elastomer never reads as a flat fill."""
    speck = g.step(g.noise((260.0, 260.0, 260.0), 2.0), 0.55, 0.75)
    g.raise_by(speck, 0.00012)
    g.col = g.tint(g.col, g.add(1.0, g.mul(speck, 0.14)))


def _bellows(g, trim):
    pitch = (k.S_BELLOWS[1] - k.S_BELLOWS[0]) / k.BELLOWS_PLEATS
    g.pleats(-(k.S_BELLOWS[0] + pitch / 2), pitch, 0.0, 1.0)
    _rubber(g, trim)


def _boot(g, trim):
    height = k.BOOT_H[1] - k.BOOT_H[0]
    pitch = height / k.BOOT_PLEATS
    cone = (k.BOOT_PEAK_R[0] - k.BOOT_PEAK_R[1]) / height
    g.pleats(k.BOOT_H[0] + pitch / 2 - k.H_ANKLE, pitch, cone, 1.25)
    _rubber(g, trim)


def _foot(g, _trim):
    """Scuffed cast deck: short random scratches and a machined rim line."""
    scratch = g.step(g.noise((26.0, 420.0, 90.0), 2.0), 0.66, 0.74)
    g.paint(g.mul(scratch, 0.22), (136, 139, 143))


DETAIL = {
    cad.ARM: _arm, cad.SHELL: _shell, cad.MECH: _pin_halo, cad.SHANK: _shank, cad.PIN: _pin,
    cad.POCKET: _pocket, cad.JAW: _pin_halo, cad.HOSE: _hose, cad.RUBBER: _bellows,
    cad.BOOT: _boot,
    cad.TREAD: _rubber, cad.FOOT: _foot, cad.FOOT_POCKET: _pocket,
}


def apply(finish_name="Slate Gunmetal", shader_ao=True):
    """(Re)build every cad.SLOTS material for one finish; returns {slot: Layered graph}."""
    built = {}
    table = {**COMMON, **FINISH[finish_name]}
    for slot in cad.SLOTS:
        g = Layered(slot, table[slot])
        if slot == cad.BAND:
            _band(g, table["trim"], table["ink"])
        elif slot in DETAIL:
            DETAIL[slot](g, table["trim"])
        g.finish(shader_ao)
        built[slot] = g
    _engine()
    return built


def _engine():
    """Neutral dark lander bell used as a clearance reference."""
    for slot, s in (
        ("Engine", Surf((70, 69, 68), 96, 0.45, 0.10, "TURN", wear=0.35, wear_rgb=(112, 111, 110))),
        ("EngineThroat", Surf((36, 35, 35), 50, 0.10, 0.08, "TURN")),
    ):
        Layered(slot, s).finish()


def targets(finish_name):
    """[(slot, rgb, smoothness, roughness)] for reports."""
    table = {**COMMON, **FINISH[finish_name]}
    return [(m, table[m].rgb, table[m].smooth, round(1 - table[m].smooth / 255, 2)) for m in cad.SLOTS]
