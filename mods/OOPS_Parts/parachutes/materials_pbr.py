"""ReStock-calibrated Cycles materials for the 4-part OOPS `PRS` family.

Every shader computes the two KSP `Bumped Specular` inputs, sRGB albedo and smoothness (diffuse alpha), and
feeds them through one shared `KSP_Surface` group. The real ReStock textures go through the same group, so
parity renders compare textures rather than shading models, and Phase 2 can bake the group inputs directly.
"""

from __future__ import annotations

from typing import Literal

import bpy  # type: ignore[import-not-found]
import numpy as np  # type: ignore[import-not-found]

from mods.OOPS_Parts.parachutes.detail_maps import DetailImages, build_detail_maps
from mods.OOPS_Parts.parachutes.kinematics import InlineWaferSpec, RadialPodSpec, RoleKind

HousingFinish = Literal["ReStockWhite", "DarkThermal", "BareMetal"]
CanopyPattern = Literal["ClassicOrangeWhite", "ApolloRingsail", "DunaBinary", "HiVisKevlarChecker"]
HOUSING_FINISHES: tuple[HousingFinish, ...] = ("ReStockWhite", "DarkThermal", "BareMetal")
CANOPY_PATTERNS: tuple[CanopyPattern, ...] = ("ClassicOrangeWhite", "ApolloRingsail", "DunaBinary", "HiVisKevlarChecker")

RGB = tuple[float, float, float]

# sRGB 0-255 albedo and 0-255 smoothness targets from ref/ground_truth.md. Role blue/orange follow the pixels
# sampled from ref/restock-parachutes-1-rgb.png (~87,118,132 and ~187,111,56), which are duller than its text.
#   base, variation (+/-), smoothness lo/hi, painted edge highlight, ink, secondary tone, brushed streaks
SURFACES: dict[str, dict] = {
    "ceramic":  dict(base=(193, 193, 190), var=7.5, smooth=(46, 56), edge=(205, 205, 203), ink=(66, 69, 72), tone=(170, 171, 170), brush=0.0),
    "thermal":  dict(base=(51, 55, 61), var=4.0, smooth=(28, 42), edge=(86, 91, 98), ink=(228, 229, 226), tone=(63, 67, 73), brush=0.0),
    "aluminum": dict(base=(150, 154, 160), var=12.0, smooth=(145, 175), edge=(204, 208, 212), ink=(38, 41, 45), tone=(128, 133, 139), brush=1.0),
    "gunmetal": dict(base=(111, 113, 115), var=9.0, smooth=(130, 165), edge=(166, 170, 174), ink=(196, 197, 196), tone=(82, 86, 91), brush=0.8),
    "blackti":  dict(base=(64, 68, 74), var=7.0, smooth=(70, 95), edge=(118, 123, 130), ink=(176, 178, 178), tone=(54, 58, 63), brush=0.6),
    "bay":      dict(base=(99, 101, 104), var=6.0, smooth=(92, 118), edge=(166, 169, 173), ink=(206, 207, 205), tone=(82, 85, 90), brush=0.5, ao_floor=0.78),
    "machined": dict(base=(150, 154, 159), var=9.0, smooth=(150, 185), edge=(205, 207, 209), ink=(60, 60, 60), tone=(130, 134, 139), brush=0.6),
    "stainless": dict(base=(176, 179, 182), var=6.0, smooth=(190, 215), edge=(208, 210, 212), ink=(60, 60, 60), tone=(150, 150, 150), brush=0.4),
    "shadow":   dict(base=(68, 70, 73), var=4.0, smooth=(60, 90), edge=(112, 115, 119), ink=(180, 180, 180), tone=(48, 50, 53), brush=0.0),
    "bag":      dict(base=(151, 140, 117), var=9.0, smooth=(22, 32), edge=(196, 188, 168), ink=(50, 46, 40), tone=(92, 82, 62), brush=0.0),
}
ROLE_SURFACES: dict[RoleKind, dict] = {
    "main":   dict(base=(79, 118, 141), var=5.0, smooth=(48, 58), edge=(136, 163, 178), ink=(204, 205, 202), tone=(79, 118, 141), brush=0.0, wear=0.60),
    "drogue": dict(base=(193, 111, 56), var=6.0, smooth=(48, 58), edge=(222, 152, 104), ink=(204, 205, 202), tone=(193, 111, 56), brush=0.0, wear=0.60),
    "drag":   dict(base=(220, 173, 42), var=5.0, smooth=(48, 58), edge=(228, 196, 104), ink=(38, 42, 46), tone=(38, 42, 46), brush=0.0, wear=0.60),
}
FINISH_ZONES: dict[HousingFinish, dict[str, str]] = {
    "ReStockWhite": {"shell": "ceramic", "door_edge": "ceramic", "flange": "gunmetal", "backplate": "ceramic", "underside": "ceramic"},
    "DarkThermal": {"shell": "thermal", "door_edge": "thermal", "flange": "blackti", "backplate": "thermal", "underside": "thermal"},
    "BareMetal": {"shell": "aluminum", "door_edge": "aluminum", "flange": "gunmetal", "backplate": "aluminum", "underside": "aluminum"},
}
# zone -> (surface, detail canvas) for everything the finish switch leaves alone
FIXED_ZONES: dict[str, tuple[str, str]] = {
    "groove": ("shadow", "outer"), "rabbet": ("shadow", "outer"), "pocket": ("shadow", "outer"),
    "socket": ("shadow", "outer"), "bezel": ("machined", "none"),
    "led_cup": ("shadow", "none"), "lid": ("gunmetal", "lid"), "bay": ("bay", "outer_none"), "bay_floor": ("bay", "bay"),
    "alu": ("machined", "none"), "steel": ("stainless", "none"), "bag": ("bag", "bag"),
    "cap": ("gunmetal", "cap"), "bore": ("gunmetal", "none"),
}

# Saturated sapphire indicator colours: linear RGB, emission strength, spill watts
LED_STATES: dict[str, tuple[RGB, float, float]] = {
    "off": ((0.010, 0.014, 0.022), 0.0, 0.0),
    "red": ((1.0, 0.004, 0.006), 1.9, 0.012),
    "orange": ((1.0, 0.150, 0.000), 1.7, 0.012),
    "blue": ((0.004, 0.090, 1.0), 2.6, 0.016),
    "green": ((0.000, 1.0, 0.060), 1.3, 0.010),
}


def srgb(c: tuple[float, float, float], scale: float = 1.0) -> tuple[float, float, float, float]:
    out = []
    for v in c:
        x = max(0.0, min(1.0, v * scale / 255.0))
        out.append(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4)
    return (out[0], out[1], out[2], 1.0)


# ---------------------------------------------------------------------------
# Shared KSP surface response
# ---------------------------------------------------------------------------


def ksp_surface_group() -> bpy.types.NodeTree:
    """Albedo + smoothness + normal -> Principled, mimicking `KSP/Bumped Specular` under Deferred."""
    g = bpy.data.node_groups.get("KSP_Surface")
    if g is not None:
        return g
    g = bpy.data.node_groups.new("KSP_Surface", "ShaderNodeTree")
    g.interface.new_socket("Albedo", in_out="INPUT", socket_type="NodeSocketColor")
    g.interface.new_socket("Smoothness", in_out="INPUT", socket_type="NodeSocketFloat")
    nrm = g.interface.new_socket("Normal", in_out="INPUT", socket_type="NodeSocketVector")
    nrm.hide_value = True
    g.interface.new_socket("BSDF", in_out="OUTPUT", socket_type="NodeSocketShader")
    n, l = g.nodes, g.links
    gi, go, b = n.new("NodeGroupInput"), n.new("NodeGroupOutput"), n.new("ShaderNodeBsdfPrincipled")
    l.new(gi.outputs["Albedo"], b.inputs["Base Color"])
    l.new(gi.outputs["Normal"], b.inputs["Normal"])
    for lo, hi, a, z, sock in ((0.0, 1.0, 0.90, 0.10, "Roughness"), (0.30, 0.62, 0.0, 0.80, "Metallic")):
        mr = n.new("ShaderNodeMapRange")
        for key, val in (("From Min", lo), ("From Max", hi), ("To Min", a), ("To Max", z)):
            mr.inputs[key].default_value = val
        l.new(gi.outputs["Smoothness"], mr.inputs["Value"])
        l.new(mr.outputs["Result"], b.inputs[sock])
    b.inputs["Specular IOR Level"].default_value = 0.38
    l.new(b.outputs["BSDF"], go.inputs["BSDF"])
    return g


class _Graph:
    """Tiny helper around a material node tree."""

    def __init__(self, name: str) -> None:
        old = bpy.data.materials.get(name)
        self.mat = old or bpy.data.materials.new(name)
        self.mat.use_nodes = True
        self.n, self.l = self.mat.node_tree.nodes, self.mat.node_tree.links
        self.n.clear()

    def node(self, kind: str, **inputs):
        nd = self.n.new(kind)
        for k, v in inputs.items():
            self.put(nd, k.replace("_", " "), v)
        return nd

    def put(self, nd, sock, v) -> None:
        if isinstance(v, bpy.types.NodeSocket):
            self.l.new(v, nd.inputs[sock])
        else:
            nd.inputs[sock].default_value = v

    def mix(self, fac, a, b):
        m = self.n.new("ShaderNodeMix")
        m.data_type = "RGBA"
        self.put(m, 0, fac)
        self.put(m, 6, a)
        self.put(m, 7, b)
        return m.outputs[2]

    def math(self, op: str, a, b=None, c=None, clamp: bool = False):
        m = self.n.new("ShaderNodeMath")
        m.operation, m.use_clamp = op, clamp
        for i, v in enumerate((a, b, c)):
            if v is not None:
                self.put(m, i, v)
        return m.outputs[0]

    def remap(self, v, lo, hi, a, b):
        m = self.n.new("ShaderNodeMapRange")
        for i, x in enumerate((v, lo, hi, a, b)):
            self.put(m, i, x)
        return m.outputs[0]

    def noise(self, vec, scale: float, detail: float = 3.0, stretch: tuple[float, float, float] | None = None):
        if stretch is not None:
            mp = self.node("ShaderNodeMapping", Vector=vec)
            mp.inputs["Scale"].default_value = stretch
            vec = mp.outputs[0]
        nt = self.node("ShaderNodeTexNoise", Vector=vec, Scale=scale, Detail=detail)
        return nt.outputs["Fac"]


def surface_material(name: str, surf: dict, det: DetailImages | None, *, scale: float = 1.0) -> bpy.types.Material:
    """Painted-metal shader: mottled base, crevice AO, bevel highlight, then seams/bolts/ink from `det`."""
    g = _Graph(name)
    tc = g.node("ShaderNodeTexCoord").outputs["Object"]
    if det is not None:
        uvn = g.n.new("ShaderNodeUVMap")
        uvn.uv_map = "DetailUV"
        mp = g.node("ShaderNodeMapping", Vector=uvn.outputs[0])
        mp.vector_type = "TEXTURE"
        mp.inputs["Location"].default_value = (*det.origin, 0.0)
        mp.inputs["Scale"].default_value = (*det.size, 1.0)
        tp, th = g.node("ShaderNodeTexImage", Vector=mp.outputs[0]), g.node("ShaderNodeTexImage", Vector=mp.outputs[0])
        tp.image, th.image = det.paint, det.height
        tp.extension = th.extension = "EXTEND"
        sep = g.node("ShaderNodeSeparateColor", Color=tp.outputs["Color"])
        cav, glint, ink, tone = sep.outputs[0], sep.outputs[1], sep.outputs[2], tp.outputs["Alpha"]
        relief = g.node("ShaderNodeSeparateColor", Color=th.outputs["Color"])
        height, keep = relief.outputs[0], relief.outputs[1]
    else:
        cav = glint = ink = tone = None

    # Painterly mottling: broad brushed washes plus a finer cloud, both low contrast
    wash = g.noise(tc, 5.5 / scale, 4.0, (1.0, 1.0, 3.4))
    cloud = g.noise(tc, 34.0 / scale, 3.0)
    var = surf["var"] / 255.0
    fac = g.math("ADD", g.math("MULTIPLY", wash, 0.65), g.math("MULTIPLY", cloud, 0.35))
    if surf["brush"]:
        streak = g.noise(tc, 60.0 / scale, 4.0, (1.0, 1.0, 0.06) if surf["brush"] < 0.9 else (0.035, 0.035, 2.6))
        amt = 0.45 * surf["brush"] if surf["brush"] < 0.9 else 0.85  # Bare metal reads by its cross-brushed grain
        fac = g.math("ADD", g.math("MULTIPLY", fac, 1.0 - amt), g.math("MULTIPLY", streak, amt))
    fac = g.remap(fac, 0.30, 0.70, 0.0, 1.0)
    lo = tuple(c - 255 * var for c in surf["base"])
    hi = tuple(c + 255 * var for c in surf["base"])
    col = g.mix(fac, srgb(lo), srgb(hi))
    smooth = g.remap(fac, 0.0, 1.0, surf["smooth"][0] / 255.0, surf["smooth"][1] / 255.0)
    if tone is not None:
        worn = g.remap(g.noise(tc, 95.0 / scale, 5.0), 0.34, 0.44, 0.25, 1.0)
        col = g.mix(g.math("MULTIPLY", tone, g.math("MAXIMUM", worn, 0.82)), col, srgb(surf["tone"]))

    if surf.get("wear"):  # Dry-brushed scuffs back to primer, as on ReStock's painted bands
        patch = g.remap(g.noise(tc, 26.0 / scale, 2.0), 0.50, 0.64, 0.0, 1.0)
        fleck = g.remap(g.noise(tc, 230.0 / scale, 5.0, (1.0, 1.0, 0.35)), 0.53, 0.60, 0.0, 1.0)
        col = g.mix(g.math("MULTIPLY", g.math("MULTIPLY", patch, fleck), g.math("MULTIPLY", g.math("SUBTRACT", 1.0, keep), surf["wear"])), col, srgb((184, 186, 184)))

    # Neutral crevice AO and a thin painted highlight on real mesh edges
    ao = g.node("ShaderNodeAmbientOcclusion", Distance=0.022 * scale)
    ao.samples = 6
    occ = g.remap(ao.outputs["AO"], 0.35, 0.95, surf.get("ao_floor", 0.52), 1.0)
    mul = g.n.new("ShaderNodeMix")
    mul.data_type, mul.blend_type = "RGBA", "MULTIPLY"
    g.put(mul, 0, 1.0)
    g.put(mul, 6, col)
    grey = g.node("ShaderNodeCombineColor", Red=occ, Green=occ, Blue=occ)
    g.put(mul, 7, grey.outputs[0])
    col = mul.outputs[2]
    bev = g.node("ShaderNodeBevel", Radius=0.0011 * scale)
    bev.samples = 4
    geo = g.node("ShaderNodeNewGeometry")
    dot = g.n.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    g.l.new(bev.outputs[0], dot.inputs[0])
    g.l.new(geo.outputs["Normal"], dot.inputs[1])
    edge = g.remap(dot.outputs["Value"], 0.985, 0.90, 0.0, 0.85)
    edge = g.math("MULTIPLY", edge, g.remap(ao.outputs["AO"], 0.55, 0.85, 0.0, 1.0))
    edge = g.math("MULTIPLY", edge, g.remap(g.noise(tc, 70.0 / scale, 4.0), 0.36, 0.52, 0.35, 1.0))
    col = g.mix(edge, col, srgb(surf["edge"]))
    smooth = g.math("ADD", smooth, g.math("MULTIPLY", edge, 0.10))

    normal = bev.outputs[0]
    if cav is not None:
        dark = tuple(c * 0.30 for c in surf["base"])
        col = g.mix(g.math("MULTIPLY", glint, 0.80), col, srgb(surf["edge"]))
        smooth = g.math("ADD", smooth, g.math("MULTIPLY", glint, 0.08))
        col = g.mix(g.math("MULTIPLY", ink, 0.95), col, srgb(surf["ink"]))
        col = g.mix(g.math("MULTIPLY", cav, 0.92), col, srgb(dark))
        smooth = g.math("MULTIPLY", smooth, g.remap(cav, 0.0, 1.0, 1.0, 0.55))
        bump = g.node("ShaderNodeBump", Strength=1.0, Distance=0.001, Height=height, Normal=normal)
        normal = bump.outputs[0]
    grp = g.n.new("ShaderNodeGroup")
    grp.node_tree = ksp_surface_group()
    g.put(grp, "Albedo", col)
    g.put(grp, "Smoothness", smooth)
    g.l.new(normal, grp.inputs["Normal"])
    out = g.n.new("ShaderNodeOutputMaterial")
    g.l.new(grp.outputs[0], out.inputs["Surface"])
    return g.mat


def _led_material(name: str) -> bpy.types.Material:
    """Clear-coated sapphire cabochon: deep saturated body, brighter core, glossy highlight."""
    g = _Graph(name)
    uvn = g.n.new("ShaderNodeUVMap")
    uvn.uv_map = "UVMap"
    ctr = g.n.new("ShaderNodeVectorMath")
    ctr.operation = "DISTANCE"
    g.l.new(uvn.outputs[0], ctr.inputs[0])
    ctr.inputs[1].default_value = (0.5, 0.5, 0.0)
    core = g.remap(ctr.outputs["Value"], 0.0, 0.46, 1.0, 0.30)
    b = g.node("ShaderNodeBsdfPrincipled")
    b.name = "LED_BSDF"
    b.inputs["Roughness"].default_value = 0.10
    b.inputs["Specular IOR Level"].default_value = 0.35
    b.inputs["Coat Weight"].default_value = 0.5
    b.inputs["Coat Roughness"].default_value = 0.03
    gain = g.n.new("ShaderNodeMath")
    gain.name, gain.operation = "LED_Gain", "MULTIPLY"
    g.l.new(g.math("POWER", core, 1.4), gain.inputs[0])
    g.l.new(gain.outputs[0], b.inputs["Emission Strength"])
    out = g.n.new("ShaderNodeOutputMaterial")
    g.l.new(b.outputs[0], out.inputs["Surface"])
    set_led_state(g.mat, "off")
    return g.mat


def set_led_state(mat: bpy.types.Material, state: str) -> None:
    rgb, strength, _ = LED_STATES[state]
    b, gain = mat.node_tree.nodes["LED_BSDF"], mat.node_tree.nodes["LED_Gain"]
    b.inputs["Base Color"].default_value = (*(0.06 * c + 0.004 for c in rgb), 1.0)
    b.inputs["Emission Color"].default_value = (*rgb, 1.0)
    gain.inputs[1].default_value = strength


def _strap_material() -> bpy.types.Material:
    """Flat Kevlar webbing: fine ribs running straight along the strap, faint cross picks."""
    g = _Graph("PRS_Strap")
    uvn = g.n.new("ShaderNodeUVMap")
    uvn.uv_map = "DetailUV"
    ribs = g.node("ShaderNodeTexWave", Vector=uvn.outputs[0], Scale=150.0)
    picks = g.node("ShaderNodeTexWave", Vector=uvn.outputs[0], Scale=210.0)
    ribs.bands_direction, picks.bands_direction = "X", "Y"
    weave = g.math("ADD", g.math("MULTIPLY", ribs.outputs["Fac"], 0.7), g.math("MULTIPLY", picks.outputs["Fac"], 0.3))
    grp = g.n.new("ShaderNodeGroup")
    grp.node_tree = ksp_surface_group()
    g.put(grp, "Albedo", g.mix(weave, srgb((122, 109, 80)), srgb((146, 131, 99))))
    g.put(grp, "Smoothness", 0.12)
    bump = g.node("ShaderNodeBump", Strength=0.35, Distance=0.0005, Height=weave)
    g.l.new(bump.outputs[0], grp.inputs["Normal"])
    out = g.n.new("ShaderNodeOutputMaterial")
    g.l.new(grp.outputs[0], out.inputs["Surface"])
    return g.mat


class PartMaterials:
    """All materials of one part; `zones(finish, role)` returns the zone -> material dictionary."""

    def __init__(self, spec: RadialPodSpec | InlineWaferSpec, pattern: CanopyPattern = "ClassicOrangeWhite") -> None:
        self.spec = spec
        self.maps = build_detail_maps(spec)
        self.scale = spec.width_m / 0.240 if isinstance(spec, RadialPodSpec) else (1.35 if spec.diameter_m > 1.0 else 1.0)
        self.led = _led_material(f"PRS_StatusLEDMat_{spec.code}")
        self.canopy = canopy_pattern_material(pattern)
        self.strap = _strap_material()

    def _surface(self, surface: str, canvas: str, spec: dict | None = None) -> bpy.types.Material:
        name = f"PRS_{self.spec.code}_{surface}_{canvas}"
        return bpy.data.materials.get(name) or surface_material(name, spec or SURFACES[surface], self.maps.get(canvas), scale=self.scale)

    def zones(self, finish: HousingFinish = "ReStockWhite", role: RoleKind = "main") -> dict[str, bpy.types.Material]:
        out = {z: self._surface(s, c) for z, (s, c) in FIXED_ZONES.items()}
        out |= {z: self._surface(s, "base" if z == "underside" else "outer") for z, s in FINISH_ZONES[finish].items()}
        out["trim"] = self._surface(f"trim_{role}", f"role_{role}", ROLE_SURFACES[role])
        out |= {"led": self.led, "canopy": self.canopy, "strap": self.strap}
        return out


# ---------------------------------------------------------------------------
# Approved canopy patterns (unchanged artwork, packed 1024 px images + ripstop weave)
# ---------------------------------------------------------------------------


def _generate_canopy_pattern_image(pattern: CanopyPattern, size: int = 1024) -> bpy.types.Image:
    """Synthesize crisp 1024x1024 linear-ready custom canopy texture via Blender's native numpy."""
    img_name = f"PRS_CanopyTex_{pattern}"
    existing = bpy.data.images.get(img_name)
    if existing is not None:
        return existing

    # Normalized polar coordinates centered at (0.5, 0.5); r in [0..1] maps apex vent -> skirt hem
    lin = np.linspace(-1.0, 1.0, size, dtype=np.float32)
    xx, yy = np.meshgrid(lin, lin)
    rr = np.sqrt(xx * xx + yy * yy) / 0.96
    ang = (np.arctan2(yy, xx) + 2.0 * np.pi) % (2.0 * np.pi)  # 0..2pi
    gore_idx = np.floor(ang / (2.0 * np.pi / 16.0)).astype(np.int32) % 16

    # Aerospace ripstop fabric palette (sRGB values, Blender image is sRGB!)
    c_white = np.array([0.92, 0.90, 0.86], dtype=np.float32)
    c_orange = np.array([0.88, 0.29, 0.09], dtype=np.float32)
    c_vermilion = np.array([0.82, 0.19, 0.09], dtype=np.float32)
    c_charcoal = np.array([0.16, 0.18, 0.21], dtype=np.float32)
    c_tape = np.array([0.22, 0.24, 0.27], dtype=np.float32)

    rgb = np.empty((size, size, 3), dtype=np.float32)
    rgb[:, :] = c_white

    if pattern == "ClassicOrangeWhite":
        # Alternating international orange & warm white 16 radial gores + charcoal vent & hem tape
        mask_o = (gore_idx % 2) == 0
        rgb[mask_o] = c_orange
        rgb[rr < 0.22] = c_charcoal
        rgb[(rr >= 0.94) & (rr <= 1.02)] = c_charcoal

    elif pattern == "ApolloRingsail":
        # Warm white field + bold vermilion-orange outer ring (r=0.72..0.95) + 3 alternating tracking gores
        mask_ring = (rr >= 0.72) & (rr <= 0.95)
        rgb[mask_ring] = c_vermilion
        # Classic 3 bold tracking gores sweeping from apex vent to outer ring
        mask_track = ((gore_idx == 0) | (gore_idx == 1) | (gore_idx == 6) | (gore_idx == 11)) & (rr >= 0.20)
        rgb[mask_track] = c_vermilion
        # Contrasting white notches inside outer ring on alternate gores
        rgb[mask_ring & ((gore_idx == 0) | (gore_idx == 6))] = c_white
        rgb[rr < 0.20] = c_charcoal

    elif pattern == "DunaBinary":
        # Mars 2020 Perseverance homage: 4 concentric radial binary-code rings encoding OOPS aerospace pattern!
        # 80 angular sectors (10-bit words around each concentric ring)
        sec80 = np.floor(ang / (2.0 * np.pi / 80.0)).astype(np.int32) % 80

        def _word_bits(word: str) -> np.ndarray:
            bits = []
            for ch in word:
                val = ord(ch) - 64 if "A" <= ch <= "Z" else 0
                for b in range(6, -1, -1):
                    bits.append((val >> b) & 1)
                bits.extend([0, 0, 0])  # 3-bit spacer
            arr = np.array(bits[:80] if len(bits) >= 80 else (bits * 4)[:80], dtype=np.int32)
            return arr

        # 3 inner rings encode "OOPS", "DUNA", "MARS" + outer ring bold asymmetric telemetry blocks
        b_ring1 = _word_bits("OOPSXXXX")
        b_ring2 = _word_bits("DUNAAERO")
        b_ring3 = _word_bits("PERSVRCX")
        # Outer band: bold asymmetric tracking blocks
        outer_pattern = np.zeros(80, dtype=np.int32)
        for start, span in ((2, 7), (14, 4), (24, 10), (39, 5), (50, 8), (64, 11)):
            outer_pattern[start : start + span] = 1

        rgb[(rr >= 0.20) & (rr < 0.42) & (b_ring1[sec80] == 1)] = c_vermilion
        rgb[(rr >= 0.42) & (rr < 0.62) & (b_ring2[sec80] == 1)] = c_vermilion
        rgb[(rr >= 0.62) & (rr < 0.80) & (b_ring3[sec80] == 1)] = c_vermilion
        rgb[(rr >= 0.82) & (rr <= 0.98) & (outer_pattern[sec80] == 1)] = c_vermilion
        # Thin white divider rings between binary bands + dark vent collar
        for r_sep in (0.42, 0.62, 0.80):
            rgb[np.abs(rr - r_sep) < 0.010] = c_white
        rgb[rr < 0.20] = c_charcoal

    else:  # HiVisKevlarChecker
        # High-contrast aerospace flight-test Kevlar checkerboard (safety orange, white & charcoal)
        ring_idx = np.floor(rr * 6.0).astype(np.int32)
        chk = (gore_idx + ring_idx) % 3
        rgb[chk == 0] = c_orange
        rgb[chk == 1] = c_white
        rgb[chk == 2] = c_charcoal
        # Bold outer charcoal Kevlar hem tape + inner vent ring
        rgb[rr < 0.21] = c_charcoal
        rgb[rr > 0.93] = c_charcoal

    # Add crisp radial gore stitching lines (16 seams) + concentric reinforcement tapes across ALL 4 patterns
    gore_dist = np.abs(((ang / (2.0 * np.pi / 16.0)) + 0.5) % 1.0 - 0.5) * np.maximum(0.18, rr)
    rgb[gore_dist < 0.008] = rgb[gore_dist < 0.008] * 0.45 + c_tape * 0.55
    for r_tape in (0.21, 0.55, 0.78, 0.95):
        rgb[np.abs(rr - r_tape) < 0.006] = rgb[np.abs(rr - r_tape) < 0.006] * 0.5 + c_tape * 0.5

    # Pack into Blender sRGB image (RGBA float flattened)
    rgba = np.ones((size, size, 4), dtype=np.float32)
    rgba[:, :, :3] = np.clip(rgb, 0.0, 1.0)
    img = bpy.data.images.new(img_name, width=size, height=size, alpha=True)
    img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(rgba.ravel())
    img.pack()
    return img


def canopy_pattern_material(pattern: CanopyPattern) -> bpy.types.Material:
    """Ripstop-weave cloth shader for one approved canopy pattern."""
    g = _Graph(f"PRS_Canopy_{pattern}")
    uv = g.node("ShaderNodeTexCoord").outputs["UV"]
    tex = g.node("ShaderNodeTexImage", Vector=uv)
    tex.image = _generate_canopy_pattern_image(pattern)
    b = g.node("ShaderNodeBsdfPrincipled", Base_Color=tex.outputs["Color"], Roughness=0.72, Specular_IOR_Level=0.25, Sheen_Weight=0.22)
    waves = []
    for axis in ("X", "Y"):
        w = g.node("ShaderNodeTexWave", Vector=uv, Scale=180.0)
        w.bands_direction = axis
        waves.append(w.outputs["Fac"])
    bump = g.node("ShaderNodeBump", Strength=0.09, Distance=0.0008, Height=g.math("ADD", *waves))
    g.l.new(bump.outputs[0], b.inputs["Normal"])
    out = g.n.new("ShaderNodeOutputMaterial")
    g.l.new(b.outputs[0], out.inputs["Surface"])
    return g.mat
