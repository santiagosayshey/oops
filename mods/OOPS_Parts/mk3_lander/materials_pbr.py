"""Phase 2 Cycles PBR Shader Library for the OOPS Aerospace Mk3 Lander Can (3.75 m, 3 Crew).

Built for Blender 4.2.9 LTS Cycles CPU + AgX and calibrated for Phase 3 KSP Deferred /
``KSP/Bumped Specular`` texture baking:
  - Preserves the operator-approved bright neutral genuinely matte ``ReStock White``
    (linear ``(0.83, 0.84, 0.85)``, ``roughness = 0.74..0.82``, ``specular = 0.19``,
    ``metallic = 0.0``) with realistic micro-roughness variation and soft AO in real structural
    seams (zero busy random cuts, zero plasticky sheen, zero putty-grey cast).
  - Hard-anodized gunmetal window bezels, collars & hatch surrounds with tight
    ``ShaderNodeBevel`` silver chamfer edge-burnishing (``bevel_radius = 0.0032``,
    ``bevel_mask from_min = 0.065``, ``pointy_mask from_min = 0.545``).
  - Brushed ``7075-T6`` CNC orthogrid lockers, satin ``Ti-6Al-4V`` De Laval RCS bells with
    subtle vacuum heat-blued exit lips, matte pyrolytic-graphite blast pockets, mirror-chrome
    stay rods, woven ``316L`` braided steel hoses, stippled EPDM gaskets, dry Duna regolith dust
    on aft boot-scraper troughs, woven Nomex diamond-quilted IVA liner with stitch-trough AO,
    physically transmissive glass/acrylic for Easter eggs, and crisp ``DecalUV`` label shaders.
"""

from __future__ import annotations

from pathlib import Path

import bpy  # type: ignore[import-not-found]


# ---------------------------------------------------------------------------
# Blender 4.2 Principled BSDF v2 Node Graph Primitives
# ---------------------------------------------------------------------------


def _reset_mat(mat: bpy.types.Material) -> tuple[bpy.types.Nodes, bpy.types.NodeLinks, bpy.types.Node]:
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (760, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (420, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return nodes, links, bsdf


def _set_in(node: bpy.types.Node, name: str, value: object) -> None:
    if name in node.inputs:
        node.inputs[name].default_value = value


def _math(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    op: str,
    a: float | bpy.types.NodeSocket,
    b: float | bpy.types.NodeSocket | None = None,
    *,
    clamp: bool = False,
) -> bpy.types.NodeSocket:
    n = nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    if isinstance(a, (int, float)):
        n.inputs[0].default_value = float(a)
    else:
        links.new(a, n.inputs[0])
    if b is not None:
        if isinstance(b, (int, float)):
            n.inputs[1].default_value = float(b)
        else:
            links.new(b, n.inputs[1])
    return n.outputs["Value"]


def _mix_rgba(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    *,
    factor: float | bpy.types.NodeSocket = 0.5,
    a: tuple[float, float, float, float] | bpy.types.NodeSocket = (0.5, 0.5, 0.5, 1.0),
    b: tuple[float, float, float, float] | bpy.types.NodeSocket = (0.5, 0.5, 0.5, 1.0),
) -> bpy.types.NodeSocket:
    m = nodes.new("ShaderNodeMix")
    m.data_type = "RGBA"
    m.blend_type = "MIX"
    m.clamp_factor = True
    m.clamp_result = True
    if isinstance(factor, (int, float)):
        m.inputs[0].default_value = float(factor)
    else:
        links.new(factor, m.inputs[0])
    if isinstance(a, tuple):
        m.inputs[6].default_value = a
    else:
        links.new(a, m.inputs[6])
    if isinstance(b, tuple):
        m.inputs[7].default_value = b
    else:
        links.new(b, m.inputs[7])
    return m.outputs[2]


def _mix_float(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    *,
    factor: float | bpy.types.NodeSocket = 0.5,
    a: float | bpy.types.NodeSocket = 0.0,
    b: float | bpy.types.NodeSocket = 1.0,
) -> bpy.types.NodeSocket:
    m = nodes.new("ShaderNodeMix")
    m.data_type = "FLOAT"
    m.clamp_factor = True
    m.clamp_result = True
    if isinstance(factor, (int, float)):
        m.inputs[0].default_value = float(factor)
    else:
        links.new(factor, m.inputs[0])
    if isinstance(a, (int, float)):
        m.inputs[2].default_value = float(a)
    else:
        links.new(a, m.inputs[2])
    if isinstance(b, (int, float)):
        m.inputs[3].default_value = float(b)
    else:
        links.new(b, m.inputs[3])
    return m.outputs[0]


def _map_range(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    val_sock: bpy.types.NodeSocket,
    f0: float,
    f1: float,
    t0: float,
    t1: float,
    *,
    interp: str = "LINEAR",
) -> bpy.types.NodeSocket:
    mr = nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    mr.interpolation_type = interp
    mr.inputs["From Min"].default_value = f0
    mr.inputs["From Max"].default_value = f1
    mr.inputs["To Min"].default_value = t0
    mr.inputs["To Max"].default_value = t1
    links.new(val_sock, mr.inputs["Value"])
    return mr.outputs["Result"]


def _noise(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    vec: bpy.types.NodeSocket,
    *,
    scale: float = 20.0,
    detail: float = 6.0,
    roughness: float = 0.58,
) -> bpy.types.NodeSocket:
    n = nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = detail
    n.inputs["Roughness"].default_value = roughness
    links.new(vec, n.inputs["Vector"])
    return n.outputs["Fac"]


def _scaled_vec(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    vec: bpy.types.NodeSocket,
    scale_xyz: tuple[float, float, float],
) -> bpy.types.NodeSocket:
    mp = nodes.new("ShaderNodeMapping")
    mp.vector_type = "POINT"
    mp.inputs["Scale"].default_value = scale_xyz
    links.new(vec, mp.inputs["Vector"])
    return mp.outputs["Vector"]


def _bump(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    height: bpy.types.NodeSocket,
    *,
    strength: float = 0.06,
    distance: float = 0.0015,
    normal_in: bpy.types.NodeSocket | None = None,
) -> bpy.types.NodeSocket:
    b = nodes.new("ShaderNodeBump")
    b.inputs["Strength"].default_value = strength
    b.inputs["Distance"].default_value = distance
    links.new(height, b.inputs["Height"])
    if normal_in is not None:
        links.new(normal_in, b.inputs["Normal"])
    return b.outputs["Normal"]


def _edge_wear_mask(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    obj_vec: bpy.types.NodeSocket,
    *,
    bevel_radius: float = 0.0032,
    wear_gain: float = 0.65,
    noise_scale: float = 48.0,
) -> bpy.types.NodeSocket:
    """Tight SKILL.md-calibrated chamfer edge-wear mask (never bleeds across smooth cylinders)."""
    geom = nodes.new("ShaderNodeNewGeometry")
    bevel = nodes.new("ShaderNodeBevel")
    bevel.samples = 8
    bevel.inputs["Radius"].default_value = bevel_radius

    dot = nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    links.new(geom.outputs["Normal"], dot.inputs[0])
    links.new(bevel.outputs["Normal"], dot.inputs[1])

    bevel_edge = _math(nodes, links, "SUBTRACT", 1.0, dot.outputs["Value"], clamp=True)
    bevel_mask = _map_range(nodes, links, bevel_edge, 0.065, 0.28, 0.0, 1.0)
    pointy_mask = _map_range(nodes, links, geom.outputs["Pointiness"], 0.545, 0.63, 0.0, 0.30)
    raw = _math(nodes, links, "MAXIMUM", bevel_mask, pointy_mask, clamp=True)
    brkup = _map_range(nodes, links, _noise(nodes, links, obj_vec, scale=noise_scale, detail=6.0, roughness=0.64), 0.26, 0.78, 0.36, 1.0)
    return _math(nodes, links, "MULTIPLY", _math(nodes, links, "MULTIPLY", raw, brkup, clamp=True), wear_gain, clamp=True)


def _ao_mask(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    *,
    distance: float = 0.075,
    only_local: bool = False,
) -> bpy.types.NodeSocket:
    ao = nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 16
    ao.inside = False
    ao.only_local = only_local
    ao.inputs["Distance"].default_value = distance
    return ao.outputs["AO"]


# ---------------------------------------------------------------------------
# Calibrated Phase 2 PBR Material Populators
# ---------------------------------------------------------------------------


def _pop_restock_matte_white(
    mat: bpy.types.Material,
    *,
    col_lo: tuple[float, float, float, float],
    col_hi: tuple[float, float, float, float],
    ao_tint: tuple[float, float, float, float],
    rough_lo: float = 0.74,
    rough_hi: float = 0.82,
    specular: float = 0.19,
    ao_strength: float = 0.28,
) -> bpy.types.Material:
    """Crisp neutral genuinely matte ReStock aerospace composite white with soft structural seam AO."""
    nodes, links, bsdf = _reset_mat(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    obj = tc.outputs["Object"]

    macro_mottle = _noise(nodes, links, obj, scale=2.6, detail=4.0, roughness=0.54)
    micro_grain = _noise(nodes, links, obj, scale=145.0, detail=6.0, roughness=0.64)
    ao = _ao_mask(nodes, links, distance=0.090, only_local=False)
    ao_dark = _map_range(nodes, links, ao, 0.14, 0.90, ao_strength, 0.0, interp="SMOOTHSTEP")

    col = _mix_rgba(nodes, links, factor=macro_mottle, a=col_lo, b=col_hi)
    col = _mix_rgba(nodes, links, factor=ao_dark, a=col, b=ao_tint)

    rough = _map_range(nodes, links, macro_mottle, 0.22, 0.78, rough_lo, rough_hi)
    rough = _mix_float(nodes, links, factor=ao_dark, a=rough, b=0.88)
    nrm = _bump(nodes, links, micro_grain, strength=0.022, distance=0.0007)

    links.new(col, bsdf.inputs["Base Color"])
    _set_in(bsdf, "Metallic", 0.0)
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(nrm, bsdf.inputs["Normal"])
    _set_in(bsdf, "Specular IOR Level", specular)
    _set_in(bsdf, "Coat Weight", 0.0)
    return mat


def _pop_cnc_metal(
    mat: bpy.types.Material,
    *,
    base_dark: tuple[float, float, float, float],
    base_light: tuple[float, float, float, float],
    edge_silver: tuple[float, float, float, float] = (0.72, 0.76, 0.81, 1.0),
    rough_lo: float = 0.26,
    rough_hi: float = 0.36,
    edge_rough: float = 0.18,
    metallic_base: float = 0.86,
    wear_gain: float = 0.58,
    ao_dark: tuple[float, float, float, float] = (0.022, 0.025, 0.030, 1.0),
    ao_strength: float = 0.48,
    anisotropic: float = 0.34,
    bevel_radius: float = 0.0032,
    brushed: bool = True,
    duna_dust_crevice: float = 0.0,
) -> bpy.types.Material:
    nodes, links, bsdf = _reset_mat(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    obj = tc.outputs["Object"]

    if brushed:
        bvec = _scaled_vec(nodes, links, obj, (3.0, 3.0, 32.0))
        grain = _noise(nodes, links, bvec, scale=26.0, detail=7.0, roughness=0.60)
    else:
        grain = _noise(nodes, links, obj, scale=28.0, detail=6.0, roughness=0.58)
    micro = _noise(nodes, links, obj, scale=155.0, detail=6.0, roughness=0.62)

    col = _mix_rgba(nodes, links, factor=grain, a=base_dark, b=base_light)
    edge = _edge_wear_mask(nodes, links, obj, bevel_radius=bevel_radius, wear_gain=wear_gain)
    col = _mix_rgba(nodes, links, factor=edge, a=col, b=edge_silver)

    ao = _ao_mask(nodes, links, distance=0.060, only_local=False)
    ao_f = _map_range(nodes, links, ao, 0.12, 0.88, ao_strength, 0.0)
    col = _mix_rgba(nodes, links, factor=ao_f, a=col, b=ao_dark)

    rough = _map_range(nodes, links, grain, 0.22, 0.78, rough_lo, rough_hi)
    rough = _mix_float(nodes, links, factor=edge, a=rough, b=edge_rough)
    met = _mix_float(nodes, links, factor=edge, a=metallic_base, b=0.95)

    if duna_dust_crevice > 0.0:
        dust_n = _map_range(nodes, links, _noise(nodes, links, obj, scale=24.0, detail=6.0, roughness=0.68), 0.25, 0.78, 0.35, 1.0)
        dust_f = _math(nodes, links, "MULTIPLY", _math(nodes, links, "MULTIPLY", ao_f, dust_n, clamp=True), duna_dust_crevice, clamp=True)
        col = _mix_rgba(nodes, links, factor=dust_f, a=col, b=(0.44, 0.15, 0.05, 1.0))
        rough = _mix_float(nodes, links, factor=dust_f, a=rough, b=0.92)
        met = _mix_float(nodes, links, factor=dust_f, a=met, b=0.05)

    b1 = _bump(nodes, links, grain, strength=0.048 if brushed else 0.030, distance=0.0011)
    b2 = _bump(nodes, links, micro, strength=0.022, distance=0.0006, normal_in=b1)

    links.new(col, bsdf.inputs["Base Color"])
    links.new(met, bsdf.inputs["Metallic"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(b2, bsdf.inputs["Normal"])
    _set_in(bsdf, "Specular IOR Level", 0.52)
    if anisotropic > 0.0:
        _set_in(bsdf, "Anisotropic", anisotropic)
    return mat


def _pop_chrome(mat: bpy.types.Material) -> bpy.types.Material:
    nodes, links, bsdf = _reset_mat(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    svec = _scaled_vec(nodes, links, tc.outputs["Object"], (42.0, 42.0, 3.0))
    streaks = _noise(nodes, links, svec, scale=30.0, detail=5.0, roughness=0.50)
    _set_in(bsdf, "Base Color", (0.82, 0.85, 0.89, 1.0))
    _set_in(bsdf, "Metallic", 0.98)
    links.new(_map_range(nodes, links, streaks, 0.25, 0.75, 0.055, 0.105), bsdf.inputs["Roughness"])
    links.new(_bump(nodes, links, streaks, strength=0.014, distance=0.0004), bsdf.inputs["Normal"])
    _set_in(bsdf, "Specular IOR Level", 0.62)
    _set_in(bsdf, "Coat Weight", 0.18)
    return mat


def _pop_braided_steel(mat: bpy.types.Material) -> bpy.types.Material:
    nodes, links, bsdf = _reset_mat(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    obj = tc.outputs["Object"]
    w1 = nodes.new("ShaderNodeTexWave")
    w1.wave_type = "BANDS"
    w1.bands_direction = "DIAGONAL"
    w1.inputs["Scale"].default_value = 96.0
    w1.inputs["Distortion"].default_value = 1.2
    w1.inputs["Detail"].default_value = 2.0
    links.new(obj, w1.inputs["Vector"])

    w2 = nodes.new("ShaderNodeTexWave")
    w2.wave_type = "BANDS"
    w2.bands_direction = "DIAGONAL"
    w2.inputs["Scale"].default_value = 96.0
    w2.inputs["Distortion"].default_value = 1.2
    w2.inputs["Detail"].default_value = 2.0
    links.new(_scaled_vec(nodes, links, obj, (-1.0, 1.0, 1.0)), w2.inputs["Vector"])

    weave = _math(nodes, links, "MAXIMUM", w1.outputs["Fac"], w2.outputs["Fac"], clamp=True)
    links.new(_mix_rgba(nodes, links, factor=weave, a=(0.14, 0.16, 0.19, 1.0), b=(0.64, 0.68, 0.72, 1.0)), bsdf.inputs["Base Color"])
    links.new(_map_range(nodes, links, weave, 0.0, 1.0, 0.42, 0.19), bsdf.inputs["Roughness"])
    links.new(_bump(nodes, links, weave, strength=0.42, distance=0.0016), bsdf.inputs["Normal"])
    _set_in(bsdf, "Metallic", 0.94)
    _set_in(bsdf, "Specular IOR Level", 0.56)
    return mat


def _pop_graphite_or_rubber(
    mat: bpy.types.Material,
    *,
    col_lo: tuple[float, float, float, float],
    col_hi: tuple[float, float, float, float],
    metallic: float,
    rough_lo: float,
    rough_hi: float,
    specular: float,
    stipple_scale: float = 165.0,
    bump_strength: float = 0.08,
) -> bpy.types.Material:
    nodes, links, bsdf = _reset_mat(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    obj = tc.outputs["Object"]
    mottle = _noise(nodes, links, obj, scale=18.0, detail=5.0, roughness=0.60)
    stipple = _noise(nodes, links, obj, scale=stipple_scale, detail=7.0, roughness=0.70)
    ao = _ao_mask(nodes, links, distance=0.045, only_local=False)
    ao_f = _map_range(nodes, links, ao, 0.10, 0.86, 0.52, 0.0)
    col = _mix_rgba(nodes, links, factor=mottle, a=col_lo, b=col_hi)
    col = _mix_rgba(nodes, links, factor=ao_f, a=col, b=(0.006, 0.007, 0.009, 1.0))

    links.new(col, bsdf.inputs["Base Color"])
    _set_in(bsdf, "Metallic", metallic)
    links.new(_map_range(nodes, links, stipple, 0.20, 0.80, rough_lo, rough_hi), bsdf.inputs["Roughness"])
    links.new(_bump(nodes, links, stipple, strength=bump_strength, distance=0.0009), bsdf.inputs["Normal"])
    _set_in(bsdf, "Specular IOR Level", specular)
    return mat


def _pop_painted_safety_yellow(mat: bpy.types.Material) -> bpy.types.Material:
    nodes, links, bsdf = _reset_mat(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    obj = tc.outputs["Object"]
    grain = _noise(nodes, links, obj, scale=85.0, detail=6.0, roughness=0.60)
    edge = _edge_wear_mask(nodes, links, obj, bevel_radius=0.0028, wear_gain=0.35)
    ao = _ao_mask(nodes, links, distance=0.045, only_local=False)
    ao_f = _map_range(nodes, links, ao, 0.12, 0.88, 0.36, 0.0)

    col = _mix_rgba(nodes, links, factor=grain, a=(0.74, 0.42, 0.025, 1.0), b=(0.86, 0.50, 0.038, 1.0))
    col = _mix_rgba(nodes, links, factor=edge, a=col, b=(0.66, 0.70, 0.75, 1.0))
    col = _mix_rgba(nodes, links, factor=ao_f, a=col, b=(0.18, 0.10, 0.012, 1.0))

    links.new(col, bsdf.inputs["Base Color"])
    links.new(_mix_float(nodes, links, factor=edge, a=0.08, b=0.88), bsdf.inputs["Metallic"])
    links.new(_mix_float(nodes, links, factor=edge, a=_map_range(nodes, links, grain, 0.20, 0.80, 0.38, 0.48), b=0.22), bsdf.inputs["Roughness"])
    links.new(_bump(nodes, links, grain, strength=0.028, distance=0.0007), bsdf.inputs["Normal"])
    _set_in(bsdf, "Specular IOR Level", 0.38)
    return mat


def _pop_iva_quilt_nomex(mat: bpy.types.Material) -> bpy.types.Material:
    """Woven Nomex/Beta-cloth diamond-quilted acoustic liner with deep stitch-trough AO."""
    nodes, links, bsdf = _reset_mat(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    obj = tc.outputs["Object"]
    mottle = _noise(nodes, links, obj, scale=6.0, detail=4.0, roughness=0.56)
    weave = _noise(nodes, links, obj, scale=260.0, detail=8.0, roughness=0.68)
    ao = _ao_mask(nodes, links, distance=0.055, only_local=True)
    ao_f = _map_range(nodes, links, ao, 0.14, 0.88, 0.46, 0.0, interp="SMOOTHSTEP")

    col = _mix_rgba(nodes, links, factor=mottle, a=(0.64, 0.63, 0.59, 1.0), b=(0.74, 0.73, 0.69, 1.0))
    col = _mix_rgba(nodes, links, factor=ao_f, a=col, b=(0.24, 0.24, 0.23, 1.0))

    links.new(col, bsdf.inputs["Base Color"])
    _set_in(bsdf, "Metallic", 0.0)
    links.new(_map_range(nodes, links, weave, 0.20, 0.80, 0.84, 0.92), bsdf.inputs["Roughness"])
    links.new(_bump(nodes, links, weave, strength=0.065, distance=0.0009), bsdf.inputs["Normal"])
    _set_in(bsdf, "Specular IOR Level", 0.14)
    return mat


def _pop_iva_floor_nonskid(mat: bpy.types.Material) -> bpy.types.Material:
    nodes, links, bsdf = _reset_mat(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    obj = tc.outputs["Object"]
    grit = _noise(nodes, links, obj, scale=195.0, detail=8.0, roughness=0.72)
    scuff = _edge_wear_mask(nodes, links, obj, bevel_radius=0.0026, wear_gain=0.45)
    ao = _ao_mask(nodes, links, distance=0.060, only_local=False)
    ao_f = _map_range(nodes, links, ao, 0.10, 0.86, 0.52, 0.0)

    col = _mix_rgba(nodes, links, factor=grit, a=(0.042, 0.046, 0.052, 1.0), b=(0.072, 0.078, 0.086, 1.0))
    col = _mix_rgba(nodes, links, factor=scuff, a=col, b=(0.36, 0.39, 0.43, 1.0))
    col = _mix_rgba(nodes, links, factor=ao_f, a=col, b=(0.015, 0.017, 0.020, 1.0))

    links.new(col, bsdf.inputs["Base Color"])
    links.new(_mix_float(nodes, links, factor=scuff, a=0.18, b=0.82), bsdf.inputs["Metallic"])
    links.new(_mix_float(nodes, links, factor=scuff, a=_map_range(nodes, links, grit, 0.20, 0.80, 0.60, 0.76), b=0.30), bsdf.inputs["Roughness"])
    links.new(_bump(nodes, links, grit, strength=0.10, distance=0.0010), bsdf.inputs["Normal"])
    _set_in(bsdf, "Specular IOR Level", 0.32)
    return mat


def _pop_duna_regolith(mat: bpy.types.Material) -> bpy.types.Material:
    """Deep dark iron-oxide Martian/Duna regolith soil with crisp granular clump bump."""
    nodes, links, bsdf = _reset_mat(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    obj = tc.outputs["Object"]
    clump = _noise(nodes, links, obj, scale=42.0, detail=8.0, roughness=0.76)
    grit = _noise(nodes, links, obj, scale=220.0, detail=8.0, roughness=0.78)
    col = _mix_rgba(nodes, links, factor=clump, a=(0.075, 0.015, 0.005, 1.0), b=(0.205, 0.044, 0.012, 1.0))
    links.new(col, bsdf.inputs["Base Color"])
    _set_in(bsdf, "Metallic", 0.0)
    links.new(_map_range(nodes, links, grit, 0.20, 0.80, 0.93, 0.98), bsdf.inputs["Roughness"])
    links.new(_bump(nodes, links, grit, strength=0.34, distance=0.0018, normal_in=_bump(nodes, links, clump, strength=0.48, distance=0.0035)), bsdf.inputs["Normal"])
    _set_in(bsdf, "Specular IOR Level", 0.06)
    return mat


def _pop_exterior_window_glass(mat: bpy.types.Material) -> bpy.types.Material:
    """Dark optical spacecraft glazing with crisp Fresnel reflection and subtle warm cabin backlight."""
    nodes, links, bsdf = _reset_mat(mat)
    lw = nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.24
    col = _mix_rgba(nodes, links, factor=lw.outputs["Facing"], a=(0.010, 0.018, 0.030, 1.0), b=(0.024, 0.042, 0.064, 1.0))
    links.new(col, bsdf.inputs["Base Color"])
    _set_in(bsdf, "Metallic", 0.10)
    _set_in(bsdf, "Roughness", 0.035)
    _set_in(bsdf, "Specular IOR Level", 0.72)
    _set_in(bsdf, "Coat Weight", 0.90)
    _set_in(bsdf, "Coat Roughness", 0.03)
    _set_in(bsdf, "Emission Color", (1.0, 0.70, 0.34, 1.0))
    _set_in(bsdf, "Emission Strength", 0.18)
    return mat


def _pop_transmissive_clear(
    mat: bpy.types.Material,
    *,
    tint: tuple[float, float, float, float],
    roughness: float = 0.04,
    alpha: float = 0.14,
    coat: float = 0.42,
    specular: float = 0.34,
) -> bpy.types.Material:
    """Clean low-haze Cycles glass/acrylic so Duna soil clumps & MechJeb switch stay crystal-legible."""
    nodes, links, bsdf = _reset_mat(mat)
    _set_in(bsdf, "Base Color", tint)
    _set_in(bsdf, "Metallic", 0.0)
    _set_in(bsdf, "Roughness", roughness)
    _set_in(bsdf, "IOR", 1.49)
    _set_in(bsdf, "Specular IOR Level", specular)
    _set_in(bsdf, "Coat Weight", coat)
    _set_in(bsdf, "Coat Roughness", 0.04)
    _set_in(bsdf, "Alpha", alpha)
    return mat


def make_decal_material(
    name: str,
    image_path: Path,
    *,
    emiss_path: Path | None = None,
    emiss_strength: float = 2.8,
    roughness: float = 0.68,
    metallic: float = 0.0,
    specular: float = 0.24,
    uv_map: str = "DecalUV",
) -> bpy.types.Material:
    """Create a crisp UV-mapped PBR decal/label material bound strictly to ``uv_map``."""
    mat = bpy.data.materials.new(name)
    nodes, links, bsdf = _reset_mat(mat)

    uvm = nodes.new("ShaderNodeUVMap")
    uvm.uv_map = uv_map
    uvm.location = (-560, 80)

    img = bpy.data.images.load(str(image_path), check_existing=True)
    img.colorspace_settings.name = "sRGB"
    img.pack()

    tex = nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.extension = "CLIP"
    tex.location = (-280, 120)
    links.new(uvm.outputs["UV"], tex.inputs["Vector"])
    links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])

    if emiss_path is not None and emiss_path.is_file():
        img_e = bpy.data.images.load(str(emiss_path), check_existing=True)
        img_e.colorspace_settings.name = "sRGB"
        img_e.pack()
        tex_e = nodes.new("ShaderNodeTexImage")
        tex_e.image = img_e
        tex_e.extension = "CLIP"
        tex_e.location = (-280, -160)
        links.new(uvm.outputs["UV"], tex_e.inputs["Vector"])
        links.new(tex_e.outputs["Color"], bsdf.inputs["Emission Color"])
        _set_in(bsdf, "Emission Strength", emiss_strength)

    _set_in(bsdf, "Metallic", metallic)
    _set_in(bsdf, "Roughness", roughness)
    _set_in(bsdf, "Specular IOR Level", specular)
    _set_in(bsdf, "Coat Weight", 0.0)
    return mat


# ---------------------------------------------------------------------------
# Master Phase 2 PBR Upgrader (In-Place Upgrade + Bespoke Decal Materials)
# ---------------------------------------------------------------------------


def upgrade_materials_to_phase2_pbr(
    mats: dict[str, bpy.types.Material],
    decal_paths: dict[str, Path],
) -> dict[str, bpy.types.Material]:
    """Upgrade every Phase 1 material datablock in-place to full Cycles PBR and add decal shaders."""
    # 1. Exterior ReStock White (Matte Parity!) & Light Structural Accent Band
    _pop_restock_matte_white(
        mats["white_hull"],
        col_lo=(0.81, 0.82, 0.83, 1.0),
        col_hi=(0.86, 0.87, 0.88, 1.0),
        ao_tint=(0.46, 0.48, 0.52, 1.0),
        rough_lo=0.74,
        rough_hi=0.82,
        specular=0.19,
        ao_strength=0.28,
    )
    _pop_restock_matte_white(
        mats["white_panel_alt"],
        col_lo=(0.65, 0.67, 0.70, 1.0),
        col_hi=(0.71, 0.73, 0.75, 1.0),
        ao_tint=(0.36, 0.38, 0.42, 1.0),
        rough_lo=0.76,
        rough_hi=0.84,
        specular=0.20,
        ao_strength=0.32,
    )

    # 2. Hard-Anodized Gunmetal Structural Bezels, Collars & Frames
    _pop_cnc_metal(
        mats["gunmetal"],
        base_dark=(0.048, 0.054, 0.066, 1.0),
        base_light=(0.078, 0.086, 0.100, 1.0),
        edge_silver=(0.64, 0.69, 0.75, 1.0),
        rough_lo=0.34,
        rough_hi=0.44,
        edge_rough=0.20,
        metallic_base=0.76,
        wear_gain=0.66,
        bevel_radius=0.0032,
        brushed=False,
    )
    _pop_cnc_metal(
        mats["gunmetal_dark"],
        base_dark=(0.026, 0.030, 0.038, 1.0),
        base_light=(0.044, 0.049, 0.058, 1.0),
        edge_silver=(0.48, 0.52, 0.58, 1.0),
        rough_lo=0.40,
        rough_hi=0.52,
        edge_rough=0.24,
        metallic_base=0.68,
        wear_gain=0.45,
        bevel_radius=0.0028,
        brushed=False,
    )

    # 3. Machined 7075-T6 Aluminum Collars, Orthogrid Ribs & Pocket Cavities
    _pop_cnc_metal(
        mats["alu_satin"],
        base_dark=(0.44, 0.47, 0.51, 1.0),
        base_light=(0.58, 0.61, 0.66, 1.0),
        edge_silver=(0.82, 0.85, 0.89, 1.0),
        rough_lo=0.26,
        rough_hi=0.35,
        edge_rough=0.16,
        metallic_base=0.88,
        wear_gain=0.46,
        bevel_radius=0.0030,
        brushed=True,
    )
    _pop_cnc_metal(
        mats["alu_bright"],
        base_dark=(0.66, 0.69, 0.74, 1.0),
        base_light=(0.80, 0.83, 0.87, 1.0),
        edge_silver=(0.90, 0.92, 0.95, 1.0),
        rough_lo=0.18,
        rough_hi=0.26,
        edge_rough=0.12,
        metallic_base=0.94,
        wear_gain=0.35,
        bevel_radius=0.0025,
        brushed=True,
    )
    _pop_cnc_metal(
        mats["orthogrid_pocket"],
        base_dark=(0.11, 0.13, 0.16, 1.0),
        base_light=(0.18, 0.21, 0.25, 1.0),
        edge_silver=(0.56, 0.60, 0.66, 1.0),
        rough_lo=0.40,
        rough_hi=0.50,
        edge_rough=0.22,
        metallic_base=0.78,
        wear_gain=0.42,
        ao_strength=0.62,
        bevel_radius=0.0026,
        brushed=True,
    )

    # 4. Satin Titanium Ti-6Al-4V (De Laval Bells, Stays, Aft Patio Grate w/ subtle Duna dust in crevices)
    _pop_cnc_metal(
        mats["titanium"],
        base_dark=(0.22, 0.24, 0.28, 1.0),
        base_light=(0.34, 0.37, 0.42, 1.0),
        edge_silver=(0.76, 0.80, 0.85, 1.0),
        rough_lo=0.26,
        rough_hi=0.36,
        edge_rough=0.17,
        metallic_base=0.89,
        wear_gain=0.60,
        bevel_radius=0.0030,
        brushed=True,
        duna_dust_crevice=0.22,
    )
    _pop_cnc_metal(
        mats["titanium_blued"],
        base_dark=(0.11, 0.14, 0.24, 1.0),
        base_light=(0.24, 0.21, 0.18, 1.0),
        edge_silver=(0.58, 0.62, 0.72, 1.0),
        rough_lo=0.22,
        rough_hi=0.30,
        edge_rough=0.16,
        metallic_base=0.92,
        wear_gain=0.42,
        bevel_radius=0.0022,
        brushed=True,
    )

    # 5. Pyrolytic Graphite, EPDM Elastomer, Chrome Rods, Braided Stainless & Safety Yellow
    _pop_graphite_or_rubber(
        mats["graphite"],
        col_lo=(0.014, 0.016, 0.020, 1.0),
        col_hi=(0.032, 0.036, 0.042, 1.0),
        metallic=0.08,
        rough_lo=0.76,
        rough_hi=0.88,
        specular=0.18,
        stipple_scale=150.0,
        bump_strength=0.10,
    )
    _pop_graphite_or_rubber(
        mats["rubber_seal"],
        col_lo=(0.014, 0.016, 0.018, 1.0),
        col_hi=(0.028, 0.030, 0.034, 1.0),
        metallic=0.0,
        rough_lo=0.80,
        rough_hi=0.90,
        specular=0.14,
        stipple_scale=195.0,
        bump_strength=0.075,
    )
    _pop_chrome(mats["chrome"])
    _pop_braided_steel(mats["braided_steel"])
    _pop_painted_safety_yellow(mats["caution_yellow"])

    # 6. Exterior Glazing, Clear Glass/Acrylic & IVA Cabin PBR
    _pop_exterior_window_glass(mats["window_glass"])
    _pop_transmissive_clear(mats["clear_glass"], tint=(0.94, 0.97, 0.99, 1.0), roughness=0.03, alpha=0.08, coat=0.32, specular=0.26)
    _pop_transmissive_clear(mats["clear_acrylic"], tint=(0.90, 0.95, 1.0, 1.0), roughness=0.045, alpha=0.18, coat=0.45, specular=0.36)
    _pop_cnc_metal(
        mats["duct_tape"],
        base_dark=(0.48, 0.51, 0.55, 1.0),
        base_light=(0.66, 0.70, 0.75, 1.0),
        edge_silver=(0.82, 0.85, 0.89, 1.0),
        rough_lo=0.28,
        rough_hi=0.38,
        metallic_base=0.68,
        wear_gain=0.25,
        bevel_radius=0.0012,
        brushed=True,
    )
    _pop_iva_quilt_nomex(mats["iva_quilt"])
    _pop_iva_floor_nonskid(mats["iva_floor"])
    _pop_cnc_metal(
        mats["iva_console"],
        base_dark=(0.038, 0.044, 0.054, 1.0),
        base_light=(0.058, 0.065, 0.076, 1.0),
        edge_silver=(0.34, 0.38, 0.44, 1.0),
        rough_lo=0.46,
        rough_hi=0.56,
        edge_rough=0.28,
        metallic_base=0.24,
        wear_gain=0.30,
        bevel_radius=0.0025,
        brushed=False,
    )
    _pop_duna_regolith(mats["duna_soil"])

    # 7. Crisp UV-Mapped Bespoke Decal & Easter-Egg Materials (bound to "DecalUV")
    decal_specs = {
        "decal_snacks_header": ("snacks_header", "snacks_header_emiss", 2.2, 0.34, 0.18, 0.32),
        "decal_soil_gauge": ("soil_gauge", None, 0.0, 0.44, 0.0, 0.22),
        "decal_sticky_1": ("sticky_1", None, 0.0, 0.82, 0.0, 0.12),
        "decal_sticky_2": ("sticky_2", None, 0.0, 0.82, 0.0, 0.12),
        "decal_sticky_3": ("sticky_3", None, 0.0, 0.82, 0.0, 0.12),
        "decal_mechjeb_plate": ("mechjeb_plate", None, 0.0, 0.40, 0.28, 0.30),
        "decal_mechjeb_tape": ("mechjeb_tape", None, 0.0, 0.80, 0.0, 0.14),
        "decal_mechjeb_switch": ("mechjeb_switch", "mechjeb_switch", 1.4, 0.24, 0.0, 0.32),
        "decal_duna_jar_label": ("duna_jar_label", None, 0.0, 0.80, 0.0, 0.16),
        "decal_polaroid_1": ("polaroid_1", None, 0.0, 0.24, 0.0, 0.48),
        "decal_polaroid_2": ("polaroid_2", None, 0.0, 0.24, 0.0, 0.48),
        "decal_polaroid_3": ("polaroid_3", None, 0.0, 0.24, 0.0, 0.48),
        "decal_capcom_mug": ("capcom_mug", None, 0.0, 0.36, 0.35, 0.40),
        "decal_comms_checklist": ("comms_checklist", None, 0.0, 0.26, 0.0, 0.45),
        "decal_umbilical_labels": ("umbilical_labels", None, 0.0, 0.42, 0.22, 0.34),
        "decal_eva_placard": ("eva_placard", None, 0.0, 0.44, 0.18, 0.34),
    }
    for mkey, (img_k, em_k, em_s, rgh, met, spc) in decal_specs.items():
        if img_k in decal_paths:
            em_p = decal_paths.get(em_k) if em_k is not None else None
            mats[mkey] = make_decal_material(
                f"PBR_{mkey}",
                decal_paths[img_k],
                emiss_path=em_p,
                emiss_strength=em_s,
                roughness=rgh,
                metallic=met,
                specular=spc,
                uv_map="DecalUV",
            )
    return mats
