"""High-craft procedural Cycles PBR shader library for OOPS `AF` Skydiver Aero Flaps.

Matched 1:1 to OOPS `RHF` Reusable Hinged Fairings (`mods/OOPS_Parts/fairings/materials_pbr.py`)
for Blender 4.2.9 LTS Cycles CPU + AgX and calibrated for KSP Deferred PBR:

  All 5 B9PartSwitch Finishes (``FINISH_ORDER``):
    1. ``StarshipTPS``   — windward 24 cm beveled hex ceramic TPS + discrete staggered honeycomb
                           border & ~22 mm dark-graphite retainer onto brushed 304L satin stainless
                           dorsal blade/shroud + dark-graphite sintered RCC edge cap & cheek lip
    2. ``ReStockWhite``  — identical windward 24 cm hex TPS + staggered border + dark RCC rim;
                           dorsal ReStock satin warm off-white segmented panels + charcoal
                           asymmetric double pinstripe + dark satin-metallic service hatches
    3. ``ReStockClean``  — full windward & dorsal ReStock warm off-white segmented panels +
                           charcoal asymmetric double pinstripe + dark-graphite RCC leading edge
                           & cheek lip (zero hex tiles, zero grout ghosting)
    4. ``DarkThermal``   — 100% windward & dorsal 24 cm beveled hex ceramic TPS + dark-graphite
                           RCC rim + hard-anodized satin-blackened Ti-6Al-4V knuckles with crisp
                           silver chamfer edge-burnishing
    5. ``BareStainless`` — 100% brushed 304L satin stainless panels across windward, dorsal, and
                           machined stainless edge cap (zero hex tiles, zero dark RCC rim) + raw
                           brushed satin Ti-6Al-4V knuckles

  Hardware & Detail Craft:
    - Recessed interlocking CNC Ti-6Al-4V rotary piano-hinge knuckles with tight ``ShaderNodeBevel``
      silver chamfer burnishing (``bevel_radius ~ 0.0036``, ``from_min = 0.065``, ``pointy = 0.545``)
    - Continuous dark MoS2 dry-film lubricated hardened steel hinge shaft & thrust washers
    - Prominent chevron-braided graphite / Inconel wire-mesh labyrinth rope seal seated in the
      windward thermal cheek mouth (high-relief helical braid in ``PhysUV``)
    - Animation-locked via physical-meter ``PhysUV`` (1.0 UV = 1.0 m) & ``PanelUV`` so hex tiles,
      brushed metal grain, pinstripes, and chevron braid never swim during 0..85 deg flap rotation.
"""

from __future__ import annotations

import math
from typing import Literal

import bpy  # type: ignore[import-not-found]

FinishName = Literal["StarshipTPS", "ReStockWhite", "ReStockClean", "DarkThermal", "BareStainless"]
FINISH_ORDER: tuple[FinishName, ...] = (
    "StarshipTPS",
    "ReStockWhite",
    "ReStockClean",
    "DarkThermal",
    "BareStainless",
)

# Exact physical hexagonal ceramic TPS tile pitch (flat-to-flat meters), locked 1:1 to RHF
HEX_TILE_PITCH_M: float = 0.24


# ---------------------------------------------------------------------------
# Low-level Blender 4.2 Node-Graph Primitives (1:1 Parity with RHF)
# ---------------------------------------------------------------------------


def _reset_material(
    mat: bpy.types.Material,
) -> tuple[bpy.types.Nodes, bpy.types.NodeLinks, bpy.types.Node]:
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


def _set_input(node: bpy.types.Node, name: str, value: object) -> None:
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


def _vec_math(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    op: str,
    a: tuple[float, float, float] | bpy.types.NodeSocket,
    b: tuple[float, float, float] | float | bpy.types.NodeSocket | None = None,
) -> bpy.types.NodeSocket:
    n = nodes.new("ShaderNodeVectorMath")
    n.operation = op
    if isinstance(a, tuple):
        n.inputs[0].default_value = a
    else:
        links.new(a, n.inputs[0])
    if b is not None:
        if op == "SCALE":
            if isinstance(b, (int, float)):
                n.inputs["Scale"].default_value = float(b)
            else:
                links.new(b, n.inputs["Scale"])
        else:
            if isinstance(b, tuple):
                n.inputs[1].default_value = b
            else:
                links.new(b, n.inputs[1])
    return n.outputs["Value"] if op in ("DOT_PRODUCT", "LENGTH", "DISTANCE") else n.outputs["Vector"]


def _mix_rgba(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    blend_type: str = "MIX",
    *,
    factor: float | bpy.types.NodeSocket = 0.5,
    a: tuple[float, float, float, float] | bpy.types.NodeSocket = (0.5, 0.5, 0.5, 1.0),
    b: tuple[float, float, float, float] | bpy.types.NodeSocket = (0.5, 0.5, 0.5, 1.0),
) -> bpy.types.NodeSocket:
    m = nodes.new("ShaderNodeMix")
    m.data_type = "RGBA"
    m.blend_type = blend_type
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


def _mix_vector(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    *,
    factor: float | bpy.types.NodeSocket = 0.5,
    a: bpy.types.NodeSocket,
    b: bpy.types.NodeSocket,
) -> bpy.types.NodeSocket:
    """Blend two 3D vectors explicitly via Blender 4.2 A_Vector/B_Vector (never hidden Factor_Vector!)."""
    m = nodes.new("ShaderNodeMix")
    m.data_type = "VECTOR"
    m.factor_mode = "UNIFORM"
    m.clamp_factor = True
    fac_in = next((s for s in m.inputs if s.identifier == "Factor_Float"), m.inputs[0])
    a_in = next((s for s in m.inputs if s.identifier == "A_Vector"), m.inputs[4])
    b_in = next((s for s in m.inputs if s.identifier == "B_Vector"), m.inputs[5])
    vec_out = next((s for s in m.outputs if s.identifier == "Result_Vector"), m.outputs[1])
    if isinstance(factor, (int, float)):
        fac_in.default_value = float(factor)
    else:
        links.new(factor, fac_in)
    links.new(a, a_in)
    links.new(b, b_in)
    return vec_out


def _map_range(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    val_socket: bpy.types.NodeSocket,
    from_min: float,
    from_max: float,
    to_min: float,
    to_max: float,
    *,
    interpolation: str = "LINEAR",
) -> bpy.types.NodeSocket:
    mr = nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    mr.interpolation_type = interpolation
    mr.inputs["From Min"].default_value = from_min
    mr.inputs["From Max"].default_value = from_max
    mr.inputs["To Min"].default_value = to_min
    mr.inputs["To Max"].default_value = to_max
    links.new(val_socket, mr.inputs["Value"])
    return mr.outputs["Result"]


def _tex_noise(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    vec_socket: bpy.types.NodeSocket,
    *,
    scale: float = 20.0,
    detail: float = 6.0,
    roughness: float = 0.55,
    distortion: float = 0.0,
) -> bpy.types.NodeSocket:
    tn = nodes.new("ShaderNodeTexNoise")
    tn.inputs["Scale"].default_value = scale
    tn.inputs["Detail"].default_value = detail
    tn.inputs["Roughness"].default_value = roughness
    tn.inputs["Distortion"].default_value = distortion
    links.new(vec_socket, tn.inputs["Vector"])
    return tn.outputs["Fac"]


def _scaled_vector(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    vec_socket: bpy.types.NodeSocket,
    scale_xyz: tuple[float, float, float],
) -> bpy.types.NodeSocket:
    mp = nodes.new("ShaderNodeMapping")
    mp.vector_type = "POINT"
    mp.inputs["Scale"].default_value = scale_xyz
    links.new(vec_socket, mp.inputs["Vector"])
    return mp.outputs["Vector"]


def _uv_socket(nodes: bpy.types.Nodes, uv_name: str) -> bpy.types.NodeSocket:
    uvm = nodes.new("ShaderNodeUVMap")
    uvm.uv_map = uv_name
    return uvm.outputs["UV"]


def _bump(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    height_socket: bpy.types.NodeSocket,
    *,
    strength: float = 0.08,
    distance: float = 0.002,
    normal_in: bpy.types.NodeSocket | None = None,
) -> bpy.types.NodeSocket:
    b = nodes.new("ShaderNodeBump")
    b.inputs["Strength"].default_value = strength
    b.inputs["Distance"].default_value = distance
    links.new(height_socket, b.inputs["Height"])
    if normal_in is not None:
        links.new(normal_in, b.inputs["Normal"])
    return b.outputs["Normal"]


def _edge_wear_mask(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    obj_vec: bpy.types.NodeSocket,
    *,
    bevel_radius: float = 0.0036,
    wear_gain: float = 0.78,
    noise_scale: float = 42.0,
) -> bpy.types.NodeSocket:
    """Tight ShaderNodeBevel + Pointiness chamfer edge-wear mask (strictly on sharp CNC chamfers)."""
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
    pointy_mask = _map_range(nodes, links, geom.outputs["Pointiness"], 0.545, 0.63, 0.0, 0.34)
    raw_edge = _math(nodes, links, "MAXIMUM", bevel_mask, pointy_mask, clamp=True)

    breakup = _tex_noise(nodes, links, obj_vec, scale=noise_scale, detail=6.0, roughness=0.65)
    breakup_mod = _map_range(nodes, links, breakup, 0.25, 0.78, 0.35, 1.0)
    masked = _math(nodes, links, "MULTIPLY", raw_edge, breakup_mod, clamp=True)
    return _math(nodes, links, "MULTIPLY", masked, wear_gain, clamp=True)


def _ao_crevice_mask(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    obj_vec: bpy.types.NodeSocket,
    *,
    distance: float = 0.065,
    from_min: float = 0.16,
    from_max: float = 0.86,
    noise_scale: float = 28.0,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket]:
    ao = nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 16
    ao.inside = False
    ao.only_local = True
    ao.inputs["Distance"].default_value = distance

    inv_ao = _math(nodes, links, "SUBTRACT", 1.0, ao.outputs["AO"], clamp=True)
    crevice = _map_range(nodes, links, inv_ao, from_min, from_max, 0.0, 1.0)
    dust_n = _tex_noise(nodes, links, obj_vec, scale=noise_scale, detail=6.0, roughness=0.65)
    dust_mod = _map_range(nodes, links, dust_n, 0.24, 0.80, 0.38, 1.0)
    dust_mask = _math(nodes, links, "MULTIPLY", crevice, dust_mod, clamp=True)
    return ao.outputs["AO"], dust_mask


# ---------------------------------------------------------------------------
# Exact 24 cm Pointy-Topped Regular Hex Ceramic TPS Lattice (1:1 RHF Match)
# ---------------------------------------------------------------------------


def _build_hex_grid_nodes(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    phys_uv: bpy.types.NodeSocket,
    *,
    tile_pitch_m: float = HEX_TILE_PITCH_M,
) -> tuple[
    bpy.types.NodeSocket,
    bpy.types.NodeSocket,
    bpy.types.NodeSocket,
    bpy.types.NodeSocket,
    bpy.types.NodeSocket,
    bpy.types.NodeSocket,
]:
    """Exact pointy-topped regular hex lattice in physical meters (0.24 m flat-to-flat)."""
    rx = tile_pitch_m
    ry = tile_pitch_m * math.sqrt(3.0)
    r_vec = (rx, ry, 1.0)
    half_r = (0.5 * rx, 0.5 * ry, 0.0)

    p = _vec_math(nodes, links, "MULTIPLY", phys_uv, (1.0, 1.0, 0.0))

    pa = _vec_math(nodes, links, "DIVIDE", p, r_vec)
    fa = _vec_math(nodes, links, "FLOOR", pa)
    fa_c = _vec_math(nodes, links, "ADD", fa, (0.5, 0.5, 0.0))
    ga = _vec_math(nodes, links, "MULTIPLY", fa_c, r_vec)
    da = _vec_math(nodes, links, "SUBTRACT", p, ga)
    da2 = _vec_math(nodes, links, "MULTIPLY", da, (1.0, 1.0, 0.0))

    p_sh = _vec_math(nodes, links, "SUBTRACT", p, half_r)
    pb = _vec_math(nodes, links, "DIVIDE", p_sh, r_vec)
    fb = _vec_math(nodes, links, "FLOOR", pb)
    fb_c = _vec_math(nodes, links, "ADD", fb, (0.5, 0.5, 0.0))
    gb0 = _vec_math(nodes, links, "MULTIPLY", fb_c, r_vec)
    gb = _vec_math(nodes, links, "ADD", gb0, half_r)
    db = _vec_math(nodes, links, "SUBTRACT", p, gb)
    db2 = _vec_math(nodes, links, "MULTIPLY", db, (1.0, 1.0, 0.0))

    len2_a = _vec_math(nodes, links, "DOT_PRODUCT", da2, da2)
    len2_b = _vec_math(nodes, links, "DOT_PRODUCT", db2, db2)
    use_b = _math(nodes, links, "LESS_THAN", len2_b, len2_a, clamp=True)
    use_a = _math(nodes, links, "SUBTRACT", 1.0, use_b, clamp=True)

    gv = _vec_math(
        nodes,
        links,
        "ADD",
        _vec_math(nodes, links, "SCALE", da2, use_a),
        _vec_math(nodes, links, "SCALE", db2, use_b),
    )
    cid = _vec_math(
        nodes,
        links,
        "ADD",
        _vec_math(nodes, links, "SCALE", ga, use_a),
        _vec_math(nodes, links, "SCALE", gb, use_b),
    )
    cid_s = _vec_math(nodes, links, "MULTIPLY", cid, (7.31, 7.31, 0.0))
    wn = nodes.new("ShaderNodeTexWhiteNoise")
    wn.noise_dimensions = "2D"
    links.new(cid_s, wn.inputs["Vector"])
    sep_col = nodes.new("ShaderNodeSeparateColor")
    links.new(wn.outputs["Color"], sep_col.inputs["Color"])

    gv_abs = _vec_math(nodes, links, "ABSOLUTE", gv)
    sep = nodes.new("ShaderNodeSeparateXYZ")
    links.new(gv_abs, sep.inputs["Vector"])
    ax, ay = sep.outputs["X"], sep.outputs["Y"]
    diag = _math(
        nodes,
        links,
        "ADD",
        _math(nodes, links, "MULTIPLY", ax, 0.5),
        _math(nodes, links, "MULTIPLY", ay, 0.8660254037844386),
    )
    edge_m = _math(nodes, links, "MAXIMUM", ax, diag)
    edge_norm = _math(nodes, links, "DIVIDE", edge_m, 0.5 * tile_pitch_m, clamp=True)
    return edge_norm, sep_col.outputs["Red"], sep_col.outputs["Green"], sep_col.outputs["Blue"], cid, gv


def _eval_hex_tps_layer(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    phys_uv: bpy.types.NodeSocket,
    obj_vec: bpy.types.NodeSocket,
    edge_norm: bpy.types.NodeSocket,
    r_tone: bpy.types.NodeSocket,
    r_rough: bpy.types.NodeSocket,
    r_height: bpy.types.NodeSocket,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """Exact RHF 24 cm beveled matte-charcoal hexagonal ceramic TPS layer -> (albedo, roughness, normal)."""
    tile_height = _map_range(nodes, links, edge_norm, 0.885, 0.955, 1.0, 0.0, interpolation="SMOOTHSTEP")
    grout_mask = _map_range(nodes, links, edge_norm, 0.945, 0.968, 0.0, 1.0)
    bevel_rim = _math(
        nodes,
        links,
        "MULTIPLY",
        _map_range(nodes, links, edge_norm, 0.870, 0.925, 0.0, 1.0),
        _map_range(nodes, links, edge_norm, 0.925, 0.960, 1.0, 0.0),
        clamp=True,
    )

    micro_grain = _tex_noise(nodes, links, phys_uv, scale=95.0, detail=8.0, roughness=0.68)
    macro_soot = _tex_noise(nodes, links, phys_uv, scale=1.4, detail=4.0, roughness=0.58)

    # Identical RHF dark-charcoal per-tile value jitter
    tile_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=r_tone,
        a=(0.012, 0.013, 0.016, 1.0),
        b=(0.028, 0.031, 0.036, 1.0),
    )
    soot_fac = _map_range(nodes, links, macro_soot, 0.25, 0.78, 0.0, 0.30)
    tile_col = _mix_rgba(nodes, links, "MIX", factor=soot_fac, a=tile_col, b=(0.017, 0.018, 0.021, 1.0))
    grain_fac = _map_range(nodes, links, micro_grain, 0.20, 0.80, 0.0, 0.14)
    tile_col = _mix_rgba(nodes, links, "MIX", factor=grain_fac, a=tile_col, b=(0.036, 0.039, 0.044, 1.0))
    tile_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", bevel_rim, 0.36, clamp=True),
        a=tile_col,
        b=(0.052, 0.056, 0.064, 1.0),
    )
    albedo = _mix_rgba(nodes, links, "MIX", factor=grout_mask, a=tile_col, b=(0.004, 0.004, 0.005, 1.0))

    ao_raw, _ = _ao_crevice_mask(nodes, links, obj_vec, distance=0.085, from_min=0.15, from_max=0.85)
    ao_dark = _map_range(nodes, links, ao_raw, 0.10, 0.88, 0.42, 0.0)
    albedo = _mix_rgba(nodes, links, "MIX", factor=ao_dark, a=albedo, b=(0.006, 0.006, 0.008, 1.0))

    rough_tile = _map_range(nodes, links, r_rough, 0.0, 1.0, 0.54, 0.72)
    rough_tile = _mix_float(
        nodes,
        links,
        factor=_math(nodes, links, "MULTIPLY", bevel_rim, 0.45, clamp=True),
        a=rough_tile,
        b=0.42,
    )
    rough = _mix_float(nodes, links, factor=grout_mask, a=rough_tile, b=0.94)

    jitter_h = _map_range(nodes, links, r_height, 0.0, 1.0, 0.90, 1.00)
    tile_h_jit = _math(nodes, links, "MULTIPLY", tile_height, jitter_h, clamp=True)
    b_hex = _bump(nodes, links, tile_h_jit, strength=0.84, distance=0.0055)
    b_final = _bump(nodes, links, micro_grain, strength=0.075, distance=0.0012, normal_in=b_hex)
    return albedo, rough, b_final


def _eval_staggered_hex_split(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    cid: bpy.types.NodeSocket,
    gv: bpy.types.NodeSocket,
    *,
    seam_center_x: float = 0.0,
    stagger_amp_m: float = 0.11,
    tile_pitch_m: float = HEX_TILE_PITCH_M,
    use_abs_x: bool = False,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """Discrete whole-hex staggered honeycomb split + ~22 mm dark graphite edge retainer (1:1 RHF).

    When ``use_abs_x=False`` (shroud skin): ``cx < thresh(cy)`` is TPS (windward side).
    When ``use_abs_x=True`` (full 5.0m hull): ``|cx| > thresh(cy)`` is TPS (windward ~202 deg belly).
    Returns ``(is_tps, retainer_mask, retainer_groove, retainer_height)``.
    """
    sep_c = nodes.new("ShaderNodeSeparateXYZ")
    links.new(cid, sep_c.inputs["Vector"])
    cx, cy = sep_c.outputs["X"], sep_c.outputs["Y"]

    sep_g = nodes.new("ShaderNodeSeparateXYZ")
    links.new(gv, sep_g.inputs["Vector"])
    gx, gy = sep_g.outputs["X"], sep_g.outputs["Y"]

    def _classify(x_s: bpy.types.NodeSocket, y_s: bpy.types.NodeSocket) -> bpy.types.NodeSocket:
        w1 = _math(
            nodes,
            links,
            "MULTIPLY",
            _math(nodes, links, "SINE", _math(nodes, links, "ADD", _math(nodes, links, "MULTIPLY", y_s, 1.38), 0.55)),
            stagger_amp_m,
        )
        w2 = _math(
            nodes,
            links,
            "MULTIPLY",
            _math(nodes, links, "COSINE", _math(nodes, links, "MULTIPLY", y_s, 2.85)),
            0.52 * stagger_amp_m,
        )
        thresh = _math(nodes, links, "ADD", seam_center_x, _math(nodes, links, "ADD", w1, w2))
        if use_abs_x:
            return _math(nodes, links, "GREATER_THAN", _math(nodes, links, "ABSOLUTE", x_s), thresh, clamp=True)
        return _math(nodes, links, "LESS_THAN", x_s, thresh, clamp=True)

    is_tps = _classify(cx, cy)

    w = tile_pitch_m
    half_w = 0.5 * w
    h_row = w * 0.8660254037844386
    s3_half = 0.8660254037844386
    neighbors = (
        (+w, 0.0, +1.0, 0.0),
        (-w, 0.0, -1.0, 0.0),
        (+half_w, +h_row, +0.5, +s3_half),
        (-half_w, +h_row, -0.5, +s3_half),
        (+half_w, -h_row, +0.5, -s3_half),
        (-half_w, -h_row, -0.5, -s3_half),
    )

    ret_mask_acc: bpy.types.NodeSocket | None = None
    ret_grv_acc: bpy.types.NodeSocket | None = None
    ret_h_acc: bpy.types.NodeSocket | None = None

    for dx, dy, nx, ny in neighbors:
        ncx = _math(nodes, links, "ADD", cx, dx) if abs(dx) > 1e-6 else cx
        ncy = _math(nodes, links, "ADD", cy, dy) if abs(dy) > 1e-6 else cy
        nbr_tps = _classify(ncx, ncy)

        px = _math(nodes, links, "MULTIPLY", gx, nx) if abs(nx) > 1e-6 else None
        py = _math(nodes, links, "MULTIPLY", gy, ny) if abs(ny) > 1e-6 else None
        if px is not None and py is not None:
            proj = _math(nodes, links, "ADD", px, py)
        else:
            proj = px if px is not None else py  # type: ignore[assignment]
        d_face = _math(nodes, links, "DIVIDE", proj, half_w)

        band = _map_range(nodes, links, d_face, 0.78, 0.84, 0.0, 1.0, interpolation="SMOOTHSTEP")
        groove = _math(
            nodes,
            links,
            "MULTIPLY",
            _map_range(nodes, links, d_face, 0.73, 0.78, 0.0, 1.0),
            _map_range(nodes, links, d_face, 0.78, 0.83, 1.0, 0.0),
            clamp=True,
        )
        lip_h = _math(
            nodes,
            links,
            "MULTIPLY",
            band,
            _map_range(nodes, links, d_face, 0.93, 0.995, 1.0, 0.25),
            clamp=True,
        )
        r_m = _math(nodes, links, "MULTIPLY", nbr_tps, band, clamp=True)
        r_g = _math(nodes, links, "MULTIPLY", nbr_tps, groove, clamp=True)
        r_h = _math(nodes, links, "MULTIPLY", nbr_tps, lip_h, clamp=True)
        ret_mask_acc = r_m if ret_mask_acc is None else _math(nodes, links, "MAXIMUM", ret_mask_acc, r_m, clamp=True)
        ret_grv_acc = r_g if ret_grv_acc is None else _math(nodes, links, "MAXIMUM", ret_grv_acc, r_g, clamp=True)
        ret_h_acc = r_h if ret_h_acc is None else _math(nodes, links, "MAXIMUM", ret_h_acc, r_h, clamp=True)

    not_tps = _math(nodes, links, "SUBTRACT", 1.0, is_tps, clamp=True)
    ret_mask = _math(nodes, links, "MULTIPLY", not_tps, ret_mask_acc, clamp=True)
    ret_groove = _math(nodes, links, "MULTIPLY", not_tps, ret_grv_acc, clamp=True)
    ret_height = _math(nodes, links, "MULTIPLY", not_tps, ret_h_acc, clamp=True)
    return is_tps, ret_mask, ret_groove, ret_height


def _apply_graphite_retainer(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    phys_uv: bpy.types.NodeSocket,
    skin_col: bpy.types.NodeSocket,
    skin_met: bpy.types.NodeSocket | float,
    skin_rough: bpy.types.NodeSocket,
    skin_nrm: bpy.types.NodeSocket,
    ret_mask: bpy.types.NodeSocket,
    ret_groove: bpy.types.NodeSocket,
    ret_height: bpy.types.NodeSocket,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """Overlay crisp ~22 mm dark-graphite edge retainer strictly along hex edges bordering skin."""
    ret_grain = _tex_noise(nodes, links, phys_uv, scale=125.0, detail=6.0, roughness=0.68)
    ret_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=ret_grain,
        a=(0.015, 0.016, 0.020, 1.0),
        b=(0.040, 0.043, 0.050, 1.0),
    )
    col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", ret_groove, 0.85, clamp=True),
        a=skin_col,
        b=(0.008, 0.009, 0.011, 1.0),
    )
    col = _mix_rgba(nodes, links, "MIX", factor=ret_mask, a=col, b=ret_col)
    met = _mix_float(nodes, links, factor=ret_mask, a=skin_met, b=0.22)
    rough = _mix_float(nodes, links, factor=ret_mask, a=skin_rough, b=0.56)
    rough = _mix_float(nodes, links, factor=ret_groove, a=rough, b=0.86)
    nrm = _bump(nodes, links, ret_height, strength=0.45, distance=0.0028, normal_in=skin_nrm)
    nrm = _bump(
        nodes,
        links,
        _math(nodes, links, "SUBTRACT", 1.0, ret_groove, clamp=True),
        strength=0.35,
        distance=0.0020,
        normal_in=nrm,
    )
    return col, met, rough, nrm


# ---------------------------------------------------------------------------
# Brushed 304L Stainless & ReStock Satin White Layers (1:1 RHF Palette!)
# ---------------------------------------------------------------------------


def _eval_304l_panel_layer(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    phys_uv: bpy.types.NodeSocket,
    obj_vec: bpy.types.NodeSocket,
    *,
    pitch_u_m: float = 0.82,
    pitch_v_m: float = 0.92,
    rivet_pitch_m: float = 0.11,
    brush_axis: Literal["horizontal", "spanwise"] = "horizontal",
    include_blade_hatch: bool = False,
    panel_uv: bpy.types.NodeSocket | None = None,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """Brushed 304L stainless segmented aerospace panels calibrated 1:1 to RHF-50."""
    sep_p = nodes.new("ShaderNodeSeparateXYZ")
    links.new(phys_uv, sep_p.inputs["Vector"])
    px_m, py_m = sep_p.outputs["X"], sep_p.outputs["Y"]

    # Primary panel rows along V (chord / Z) with brick-staggered cross-seams along U
    v_sc = _math(nodes, links, "DIVIDE", py_m, pitch_v_m)
    row_id = _math(nodes, links, "FLOOR", v_sc)
    v_fr = _math(nodes, links, "FRACT", v_sc)
    d_h = _math(nodes, links, "MINIMUM", v_fr, _math(nodes, links, "SUBTRACT", 1.0, v_fr))

    parity = _math(nodes, links, "MODULO", _math(nodes, links, "ABSOLUTE", row_id), 2.0)
    u_sc = _math(
        nodes,
        links,
        "ADD",
        _math(nodes, links, "DIVIDE", px_m, pitch_u_m),
        _math(nodes, links, "MULTIPLY", parity, 0.5),
    )
    col_id = _math(nodes, links, "FLOOR", u_sc)
    u_fr = _math(nodes, links, "FRACT", u_sc)
    d_v = _math(nodes, links, "MINIMUM", u_fr, _math(nodes, links, "SUBTRACT", 1.0, u_fr))

    # Per-row and per-panel hashes for authentic coil-to-coil 304L tone & roughness spread
    wn_row = nodes.new("ShaderNodeTexWhiteNoise")
    wn_row.noise_dimensions = "1D"
    links.new(_math(nodes, links, "ADD", _math(nodes, links, "MULTIPLY", row_id, 3.17), 1.4), wn_row.inputs["W"])
    sep_r = nodes.new("ShaderNodeSeparateColor")
    links.new(wn_row.outputs["Color"], sep_r.inputs["Color"])

    comb_id = nodes.new("ShaderNodeCombineXYZ")
    links.new(_math(nodes, links, "MULTIPLY", col_id, 5.13), comb_id.inputs["X"])
    links.new(_math(nodes, links, "MULTIPLY", row_id, 7.29), comb_id.inputs["Y"])
    wn_pan = nodes.new("ShaderNodeTexWhiteNoise")
    wn_pan.noise_dimensions = "2D"
    links.new(comb_id.outputs["Vector"], wn_pan.inputs["Vector"])
    sep_pan = nodes.new("ShaderNodeSeparateColor")
    links.new(wn_pan.outputs["Color"], sep_pan.inputs["Color"])

    # Brushed directional stainless grain shifted per sheet
    phase_v = nodes.new("ShaderNodeCombineXYZ")
    links.new(_math(nodes, links, "MULTIPLY", sep_r.outputs["Blue"], 4.5), phase_v.inputs["X"])
    links.new(_math(nodes, links, "MULTIPLY", sep_pan.outputs["Red"], 3.2), phase_v.inputs["Y"])
    brush_uv = _vec_math(nodes, links, "ADD", phys_uv, phase_v.outputs["Vector"])
    brush_scale = (2.2, 54.0, 1.0) if brush_axis == "horizontal" else (54.0, 2.2, 1.0)
    brush_n = _tex_noise(nodes, links, _scaled_vector(nodes, links, brush_uv, brush_scale), scale=14.0, detail=8.0, roughness=0.64)
    oilcan_n = _tex_noise(nodes, links, brush_uv, scale=1.5, detail=3.0, roughness=0.48)

    h_seam = _map_range(nodes, links, d_h, 0.0, 0.012, 1.0, 0.0, interpolation="SMOOTHSTEP")
    h_haz = _map_range(nodes, links, d_h, 0.0, 0.055, 1.0, 0.0, interpolation="SMOOTHSTEP")
    v_seam = _map_range(nodes, links, d_v, 0.0, 0.013, 0.92, 0.0, interpolation="SMOOTHSTEP")
    lap_step = _map_range(nodes, links, u_fr, 0.0, 0.030, 1.0, 0.0, interpolation="SMOOTHSTEP")
    all_seams = _math(nodes, links, "MAXIMUM", h_seam, v_seam, clamp=True)

    # Exact RHF-50 304L stainless linear albedo (matches rhf50_starship_tps_DIFF.png 1:1 on KSP bake!)
    base_grain = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=brush_n,
        a=(0.24, 0.265, 0.30, 1.0),
        b=(0.36, 0.39, 0.43, 1.0),
    )
    ring_mod = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=sep_r.outputs["Red"],
        a=(0.20, 0.225, 0.26, 1.0),
        b=(0.43, 0.46, 0.50, 1.0),
    )
    steel_col = _mix_rgba(nodes, links, "MIX", factor=0.46, a=base_grain, b=ring_mod)
    panel_mod = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=sep_pan.outputs["Red"],
        a=(0.23, 0.255, 0.29, 1.0),
        b=(0.40, 0.43, 0.47, 1.0),
    )
    steel_col = _mix_rgba(nodes, links, "MIX", factor=0.30, a=steel_col, b=panel_mod)

    # HAZ band, lap shadows, and flush weld/panel seams
    steel_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", h_haz, 0.30, clamp=True),
        a=steel_col,
        b=(0.16, 0.18, 0.22, 1.0),
    )
    steel_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", lap_step, 0.20, clamp=True),
        a=steel_col,
        b=(0.12, 0.135, 0.16, 1.0),
    )
    steel_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", all_seams, 0.68, clamp=True),
        a=steel_col,
        b=(0.09, 0.10, 0.12, 1.0),
    )

    # Paired flush aerospace fastener rows flanking primary panel joints
    d_riv_v = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", d_h, 0.048))
    u_riv = _math(nodes, links, "FRACT", _math(nodes, links, "DIVIDE", px_m, rivet_pitch_m))
    d_riv_u = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", u_riv, 0.5))
    du_m = _math(nodes, links, "MULTIPLY", d_riv_u, rivet_pitch_m)
    dv_m = _math(nodes, links, "MULTIPLY", d_riv_v, pitch_v_m)
    r2 = _math(nodes, links, "ADD", _math(nodes, links, "MULTIPLY", du_m, du_m), _math(nodes, links, "MULTIPLY", dv_m, dv_m))
    riv_mask = _map_range(nodes, links, r2, 0.000022, 0.000080, 1.0, 0.0)
    steel_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", riv_mask, 0.48, clamp=True),
        a=steel_col,
        b=(0.13, 0.15, 0.18, 1.0),
    )

    # Optional recessed darker satin-metallic dorsal blade inspection panel
    hatch_plate: bpy.types.NodeSocket | None = None
    hatch_groove: bpy.types.NodeSocket | None = None
    if include_blade_hatch and panel_uv is not None:
        sep_pu = nodes.new("ShaderNodeSeparateXYZ")
        links.new(panel_uv, sep_pu.inputs["Vector"])
        du = _math(nodes, links, "DIVIDE", _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", sep_pu.outputs["X"], 0.34)), 0.15)
        dv = _math(nodes, links, "DIVIDE", _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", sep_pu.outputs["Y"], 0.48)), 0.14)
        d_box = _math(nodes, links, "MAXIMUM", du, dv)
        hatch_plate = _map_range(nodes, links, d_box, 0.90, 0.95, 1.0, 0.0, interpolation="SMOOTHSTEP")
        hatch_groove = _math(
            nodes,
            links,
            "MULTIPLY",
            _map_range(nodes, links, d_box, 0.89, 0.95, 0.0, 1.0),
            _map_range(nodes, links, d_box, 0.98, 1.06, 1.0, 0.0),
            clamp=True,
        )
        steel_col = _mix_rgba(
            nodes,
            links,
            "MIX",
            factor=_math(nodes, links, "MULTIPLY", hatch_plate, 0.60, clamp=True),
            a=steel_col,
            b=(0.16, 0.18, 0.21, 1.0),
        )
        steel_col = _mix_rgba(
            nodes,
            links,
            "MIX",
            factor=_math(nodes, links, "MULTIPLY", hatch_groove, 0.85, clamp=True),
            a=steel_col,
            b=(0.025, 0.028, 0.034, 1.0),
        )

    ao_raw, _ = _ao_crevice_mask(nodes, links, obj_vec, distance=0.070, from_min=0.14, from_max=0.86)
    ao_dark = _map_range(nodes, links, ao_raw, 0.10, 0.90, 0.38, 0.0)
    albedo = _mix_rgba(nodes, links, "MIX", factor=ao_dark, a=steel_col, b=(0.06, 0.07, 0.085, 1.0))

    # Tamed RHF-50 brushed 304L roughness (0.30..0.42 base + coil/panel spread)
    rough = _map_range(nodes, links, brush_n, 0.22, 0.78, 0.30, 0.41)
    rough = _math(nodes, links, "ADD", rough, _map_range(nodes, links, sep_r.outputs["Green"], 0.0, 1.0, -0.028, +0.038), clamp=True)
    rough = _math(nodes, links, "ADD", rough, _map_range(nodes, links, sep_pan.outputs["Green"], 0.0, 1.0, -0.018, +0.022), clamp=True)
    rough = _math(nodes, links, "ADD", rough, _map_range(nodes, links, oilcan_n, 0.20, 0.80, -0.015, +0.020), clamp=True)
    rough = _mix_float(nodes, links, factor=all_seams, a=rough, b=0.54)
    if hatch_plate is not None and hatch_groove is not None:
        rough = _mix_float(nodes, links, factor=hatch_plate, a=rough, b=0.42)
        rough = _mix_float(nodes, links, factor=hatch_groove, a=rough, b=0.78)

    metallic = _math(nodes, links, "ADD", 0.86, _map_range(nodes, links, sep_r.outputs["Red"], 0.0, 1.0, -0.03, +0.02), clamp=True)
    if hatch_groove is not None:
        metallic = _mix_float(nodes, links, factor=hatch_groove, a=metallic, b=0.35)

    b1 = _bump(nodes, links, oilcan_n, strength=0.030, distance=0.0024)
    b2 = _bump(nodes, links, brush_n, strength=0.052, distance=0.0009, normal_in=b1)
    b3 = _bump(nodes, links, h_seam, strength=0.24, distance=0.0020, normal_in=b2)
    b4 = _bump(nodes, links, _math(nodes, links, "SUBTRACT", 1.0, v_seam, clamp=True), strength=0.26, distance=0.0018, normal_in=b3)
    b_out = _bump(nodes, links, riv_mask, strength=0.18, distance=0.0012, normal_in=b4)
    if hatch_groove is not None:
        b_out = _bump(nodes, links, _math(nodes, links, "SUBTRACT", 1.0, hatch_groove, clamp=True), strength=0.40, distance=0.0024, normal_in=b_out)

    return albedo, metallic, rough, b_out


def _eval_restock_white_panel_layer(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    phys_uv: bpy.types.NodeSocket,
    panel_uv: bpy.types.NodeSocket,
    obj_vec: bpy.types.NodeSocket,
    *,
    pitch_u_m: float = 0.85,
    pitch_v_m: float = 0.95,
    rivet_pitch_m: float = 0.12,
    stripe_mode: Literal["blade", "shroud", "hull"] = "blade",
    include_blade_hatch: bool = False,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """ReStock warm off-white segmented composite + signature charcoal asymmetric double pinstripe."""
    sep_p = nodes.new("ShaderNodeSeparateXYZ")
    links.new(phys_uv, sep_p.inputs["Vector"])
    px_m, py_m = sep_p.outputs["X"], sep_p.outputs["Y"]

    sep_pu = nodes.new("ShaderNodeSeparateXYZ")
    links.new(panel_uv, sep_pu.inputs["Vector"])
    pu_x, pu_y = sep_pu.outputs["X"], sep_pu.outputs["Y"]

    mottle = _tex_noise(nodes, links, phys_uv, scale=3.2, detail=5.0, roughness=0.58)
    micro = _tex_noise(nodes, links, phys_uv, scale=65.0, detail=6.0, roughness=0.62)

    v_sc = _math(nodes, links, "DIVIDE", py_m, pitch_v_m)
    row_id = _math(nodes, links, "FLOOR", v_sc)
    v_fr = _math(nodes, links, "FRACT", v_sc)
    d_h = _math(nodes, links, "MINIMUM", v_fr, _math(nodes, links, "SUBTRACT", 1.0, v_fr))
    h_seam = _map_range(nodes, links, d_h, 0.0, 0.011, 1.0, 0.0, interpolation="SMOOTHSTEP")

    parity = _math(nodes, links, "MODULO", _math(nodes, links, "ABSOLUTE", row_id), 2.0)
    u_sc = _math(
        nodes,
        links,
        "ADD",
        _math(nodes, links, "DIVIDE", px_m, pitch_u_m),
        _math(nodes, links, "MULTIPLY", parity, 0.5),
    )
    col_id = _math(nodes, links, "FLOOR", u_sc)
    u_fr = _math(nodes, links, "FRACT", u_sc)
    d_v = _math(nodes, links, "MINIMUM", u_fr, _math(nodes, links, "SUBTRACT", 1.0, u_fr))
    v_seam = _map_range(nodes, links, d_v, 0.0, 0.013, 0.92, 0.0, interpolation="SMOOTHSTEP")
    panel_seam = _math(nodes, links, "MAXIMUM", h_seam, v_seam, clamp=True)

    wn_row = nodes.new("ShaderNodeTexWhiteNoise")
    wn_row.noise_dimensions = "1D"
    links.new(_math(nodes, links, "ADD", _math(nodes, links, "MULTIPLY", row_id, 2.71), 0.9), wn_row.inputs["W"])
    sep_r = nodes.new("ShaderNodeSeparateColor")
    links.new(wn_row.outputs["Color"], sep_r.inputs["Color"])

    comb_id = nodes.new("ShaderNodeCombineXYZ")
    links.new(_math(nodes, links, "MULTIPLY", col_id, 4.37), comb_id.inputs["X"])
    links.new(_math(nodes, links, "MULTIPLY", row_id, 6.19), comb_id.inputs["Y"])
    wn_pan = nodes.new("ShaderNodeTexWhiteNoise")
    wn_pan.noise_dimensions = "2D"
    links.new(comb_id.outputs["Vector"], wn_pan.inputs["Vector"])
    sep_pan = nodes.new("ShaderNodeSeparateColor")
    links.new(wn_pan.outputs["Color"], sep_pan.inputs["Color"])

    # Signature ReStock charcoal asymmetric double pinstripe (thin upper line + gap + ~2x thicker lower band)
    if stripe_mode == "blade":
        # Positioned at pu_y ~ 0.615..0.655 (z = +0.69..+0.93 m on AF-50A; cleanly inside AF-50F's 4.0m upper chord too!)
        d_thick = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", pu_y, 0.618))
        b_thick = _map_range(nodes, links, d_thick, 0.017, 0.020, 1.0, 0.0)
        d_thin = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", pu_y, 0.658))
        b_thin = _map_range(nodes, links, d_thin, 0.007, 0.0095, 1.0, 0.0)
        trim_band = _math(nodes, links, "MAXIMUM", b_thick, b_thin, clamp=True)
    elif stripe_mode == "shroud":
        # Matching ReStock charcoal double trim band at fore & aft teardrop shoulder transitions
        # pu_y = z / (0.5 * bay_length_m): bay runs [-1..+1]; stripe sits cleanly at +0.76 and -0.76
        abs_z = _math(nodes, links, "ABSOLUTE", pu_y)
        d_thick = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", abs_z, 0.78))
        b_thick = _map_range(nodes, links, d_thick, 0.028, 0.034, 1.0, 0.0)
        d_thin = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", abs_z, 0.85))
        b_thin = _map_range(nodes, links, d_thin, 0.010, 0.014, 1.0, 0.0)
        trim_band = _math(nodes, links, "MAXIMUM", b_thick, b_thin, clamp=True)
    else:
        # 5.0m hull structural bands matching RHF-50's ReStock spacing
        zf = _math(nodes, links, "FRACT", _math(nodes, links, "DIVIDE", _math(nodes, links, "ADD", py_m, 12.0), 4.2))
        d_thick = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", zf, 0.14))
        b_thick = _map_range(nodes, links, d_thick, 0.022, 0.026, 1.0, 0.0)
        d_thin = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", zf, 0.19))
        b_thin = _map_range(nodes, links, d_thin, 0.006, 0.0085, 1.0, 0.0)
        trim_band = _math(nodes, links, "MAXIMUM", b_thick, b_thin, clamp=True)

    # Exact RHF warm satin off-white albedo + subtle per-ring & per-panel tonal breakup
    white_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=mottle,
        a=(0.54, 0.545, 0.535, 1.0),
        b=(0.64, 0.645, 0.630, 1.0),
    )
    ring_tint = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=sep_r.outputs["Red"],
        a=(0.46, 0.47, 0.475, 1.0),
        b=(0.63, 0.635, 0.620, 1.0),
    )
    white_col = _mix_rgba(nodes, links, "MIX", factor=0.26, a=white_col, b=ring_tint)
    white_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_map_range(nodes, links, sep_pan.outputs["Red"], 0.0, 1.0, 0.0, 0.18),
        a=white_col,
        b=(0.46, 0.47, 0.475, 1.0),
    )
    base_col = _mix_rgba(nodes, links, "MIX", factor=trim_band, a=white_col, b=(0.048, 0.052, 0.058, 1.0))

    # Subtle painted fastener rows
    d_riv_v = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", d_h, 0.048))
    u_riv = _math(nodes, links, "FRACT", _math(nodes, links, "DIVIDE", px_m, rivet_pitch_m))
    d_riv_u = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", u_riv, 0.5))
    du_m = _math(nodes, links, "MULTIPLY", d_riv_u, rivet_pitch_m)
    dv_m = _math(nodes, links, "MULTIPLY", d_riv_v, pitch_v_m)
    r2 = _math(nodes, links, "ADD", _math(nodes, links, "MULTIPLY", du_m, du_m), _math(nodes, links, "MULTIPLY", dv_m, dv_m))
    riv_mask = _map_range(nodes, links, r2, 0.000018, 0.000068, 1.0, 0.0)
    base_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", riv_mask, 0.34, clamp=True),
        a=base_col,
        b=(0.22, 0.23, 0.245, 1.0),
    )

    # Dark recessed composite panel seam lines
    base_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", panel_seam, 0.72, clamp=True),
        a=base_col,
        b=(0.085, 0.09, 0.10, 1.0),
    )

    hatch_plate: bpy.types.NodeSocket | None = None
    hatch_groove: bpy.types.NodeSocket | None = None
    if include_blade_hatch:
        du = _math(nodes, links, "DIVIDE", _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", pu_x, 0.34)), 0.14)
        dv = _math(nodes, links, "DIVIDE", _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", pu_y, 0.44)), 0.12)
        d_box = _math(nodes, links, "MAXIMUM", du, dv)
        hatch_plate = _map_range(nodes, links, d_box, 0.90, 0.95, 1.0, 0.0, interpolation="SMOOTHSTEP")
        hatch_groove = _math(
            nodes,
            links,
            "MULTIPLY",
            _map_range(nodes, links, d_box, 0.89, 0.95, 0.0, 1.0),
            _map_range(nodes, links, d_box, 0.98, 1.06, 1.0, 0.0),
            clamp=True,
        )
        base_col = _mix_rgba(nodes, links, "MIX", factor=hatch_plate, a=base_col, b=(0.11, 0.12, 0.135, 1.0))
        base_col = _mix_rgba(
            nodes,
            links,
            "MIX",
            factor=_math(nodes, links, "MULTIPLY", hatch_groove, 0.88, clamp=True),
            a=base_col,
            b=(0.020, 0.022, 0.026, 1.0),
        )

    ao_raw, _ = _ao_crevice_mask(nodes, links, obj_vec, distance=0.075, from_min=0.14, from_max=0.86)
    ao_dark = _map_range(nodes, links, ao_raw, 0.10, 0.88, 0.36, 0.0)
    albedo = _mix_rgba(nodes, links, "MIX", factor=ao_dark, a=base_col, b=(0.12, 0.125, 0.13, 1.0))

    rough = _map_range(nodes, links, mottle, 0.20, 0.80, 0.46, 0.56)
    rough = _math(nodes, links, "ADD", rough, _map_range(nodes, links, sep_pan.outputs["Green"], 0.0, 1.0, -0.025, +0.032), clamp=True)
    rough = _mix_float(nodes, links, factor=trim_band, a=rough, b=0.58)
    seam_all = panel_seam
    metallic: bpy.types.NodeSocket | float = 0.02
    if hatch_plate is not None and hatch_groove is not None:
        rough = _mix_float(nodes, links, factor=hatch_plate, a=rough, b=0.40)
        seam_all = _math(nodes, links, "MAXIMUM", panel_seam, hatch_groove, clamp=True)
        metallic = _mix_float(nodes, links, factor=hatch_plate, a=0.02, b=0.72)
        metallic = _mix_float(nodes, links, factor=hatch_groove, a=metallic, b=0.15)
    rough = _mix_float(nodes, links, factor=seam_all, a=rough, b=0.80)

    b1 = _bump(nodes, links, _math(nodes, links, "SUBTRACT", 1.0, seam_all, clamp=True), strength=0.38, distance=0.0024)
    b2 = _bump(nodes, links, riv_mask, strength=0.14, distance=0.0010, normal_in=b1)
    b3 = _bump(nodes, links, micro, strength=0.032, distance=0.0008, normal_in=b2)
    if isinstance(metallic, float):
        met_sock = _math(nodes, links, "ADD", metallic, 0.0, clamp=True)
    else:
        met_sock = metallic
    return albedo, met_sock, rough, b3


def _eval_rcc_graphite_layer(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    phys_uv: bpy.types.NodeSocket,
    obj_vec: bpy.types.NodeSocket,
    *,
    joint_pitch_m: float = 0.65,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """Sintered dark-graphite Reinforced Carbon-Carbon (RCC) C-channel rim & thermal cheek lip."""
    mottle = _tex_noise(nodes, links, phys_uv, scale=4.5, detail=5.0, roughness=0.60)
    weave = _tex_noise(nodes, links, phys_uv, scale=110.0, detail=7.0, roughness=0.68)

    sep_p = nodes.new("ShaderNodeSeparateXYZ")
    links.new(phys_uv, sep_p.inputs["Vector"])
    # Mitered carbon-carbon thermal expansion segment joints along leading edge & cheek lip
    jf = _math(nodes, links, "FRACT", _math(nodes, links, "DIVIDE", sep_p.outputs["Y"], joint_pitch_m))
    dj = _math(nodes, links, "MINIMUM", jf, _math(nodes, links, "SUBTRACT", 1.0, jf))
    joint = _map_range(nodes, links, dj, 0.0, 0.012, 1.0, 0.0, interpolation="SMOOTHSTEP")

    col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=mottle,
        a=(0.040, 0.043, 0.048, 1.0),
        b=(0.072, 0.076, 0.084, 1.0),
    )
    col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", joint, 0.78, clamp=True),
        a=col,
        b=(0.010, 0.011, 0.013, 1.0),
    )
    ao_raw, _ = _ao_crevice_mask(nodes, links, obj_vec, distance=0.070, from_min=0.14, from_max=0.86)
    col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_map_range(nodes, links, ao_raw, 0.10, 0.88, 0.35, 0.0),
        a=col,
        b=(0.010, 0.011, 0.013, 1.0),
    )

    rough = _map_range(nodes, links, mottle, 0.20, 0.80, 0.42, 0.54)
    rough = _mix_float(nodes, links, factor=joint, a=rough, b=0.84)

    b1 = _bump(nodes, links, _math(nodes, links, "SUBTRACT", 1.0, joint, clamp=True), strength=0.38, distance=0.0026)
    b2 = _bump(nodes, links, weave, strength=0.075, distance=0.0010, normal_in=b1)
    return col, rough, b2


# ---------------------------------------------------------------------------
# Material Populators (Exterior Skins, Blade Faces, Hardware, Braided Seal)
# ---------------------------------------------------------------------------


def _populate_shroud_skin(mat: bpy.types.Material, finish: FinishName) -> None:
    """Unified organic teardrop shroud exterior with discrete whole-hex staggered TPS border."""
    nodes, links, bsdf = _reset_material(mat)
    phys_uv = _uv_socket(nodes, "PhysUV")
    panel_uv = _uv_socket(nodes, "PanelUV")
    tc = nodes.new("ShaderNodeTexCoord")
    obj_vec = tc.outputs["Object"]

    if finish == "DarkThermal":
        edge_norm, r_tone, r_rough, r_height, _, _ = _build_hex_grid_nodes(nodes, links, phys_uv)
        col, rough, nrm = _eval_hex_tps_layer(nodes, links, phys_uv, obj_vec, edge_norm, r_tone, r_rough, r_height)
        links.new(col, bsdf.inputs["Base Color"])
        _set_input(bsdf, "Metallic", 0.04)
        links.new(rough, bsdf.inputs["Roughness"])
        links.new(nrm, bsdf.inputs["Normal"])
        _set_input(bsdf, "Specular IOR Level", 0.24)
        return

    if finish == "BareStainless":
        col, met, rough, nrm = _eval_304l_panel_layer(
            nodes, links, phys_uv, obj_vec, pitch_u_m=0.68, pitch_v_m=0.92, rivet_pitch_m=0.105
        )
        links.new(col, bsdf.inputs["Base Color"])
        links.new(met, bsdf.inputs["Metallic"])
        links.new(rough, bsdf.inputs["Roughness"])
        links.new(nrm, bsdf.inputs["Normal"])
        _set_input(bsdf, "Specular IOR Level", 0.38)
        _set_input(bsdf, "Anisotropic", 0.32)
        return

    if finish == "ReStockClean":
        col, met, rough, nrm = _eval_restock_white_panel_layer(
            nodes, links, phys_uv, panel_uv, obj_vec, pitch_u_m=0.72, pitch_v_m=0.95, stripe_mode="shroud"
        )
        links.new(col, bsdf.inputs["Base Color"])
        links.new(met, bsdf.inputs["Metallic"])
        links.new(rough, bsdf.inputs["Roughness"])
        links.new(nrm, bsdf.inputs["Normal"])
        _set_input(bsdf, "Specular IOR Level", 0.42)
        return

    # StarshipTPS or ReStockWhite: discrete whole-hex staggered TPS strictly on windward flank & lower cheek shoulder!
    # seam_center_x = -0.17 m (theta ~ -8.1 deg) + tight +-0.045 m stagger keeps dorsal fore/aft teardrop domes 100% clean!
    edge_norm, r_tone, r_rough, r_height, cid, gv = _build_hex_grid_nodes(nodes, links, phys_uv)
    is_tps, ret_mask, ret_groove, ret_height = _eval_staggered_hex_split(
        nodes, links, cid, gv, seam_center_x=-0.17, stagger_amp_m=0.045, use_abs_x=False
    )
    tps_col, tps_rough, tps_nrm = _eval_hex_tps_layer(
        nodes, links, phys_uv, obj_vec, edge_norm, r_tone, r_rough, r_height
    )

    if finish == "StarshipTPS":
        skin_col, skin_met, skin_rough, skin_nrm = _eval_304l_panel_layer(
            nodes, links, phys_uv, obj_vec, pitch_u_m=0.68, pitch_v_m=0.92, rivet_pitch_m=0.105
        )
        skin_spec, skin_aniso = 0.38, 0.32
    else:
        skin_col, skin_met, skin_rough, skin_nrm = _eval_restock_white_panel_layer(
            nodes, links, phys_uv, panel_uv, obj_vec, pitch_u_m=0.72, pitch_v_m=0.95, stripe_mode="shroud"
        )
        skin_spec, skin_aniso = 0.42, 0.0

    skin_col, skin_met, skin_rough, skin_nrm = _apply_graphite_retainer(
        nodes, links, phys_uv, skin_col, skin_met, skin_rough, skin_nrm, ret_mask, ret_groove, ret_height
    )

    col = _mix_rgba(nodes, links, "MIX", factor=is_tps, a=skin_col, b=tps_col)
    met = _mix_float(nodes, links, factor=is_tps, a=skin_met, b=0.04)
    rough = _mix_float(nodes, links, factor=is_tps, a=skin_rough, b=tps_rough)
    spec = _mix_float(nodes, links, factor=is_tps, a=skin_spec, b=0.24)
    aniso = _mix_float(nodes, links, factor=is_tps, a=skin_aniso, b=0.0)
    nrm = _vec_math(nodes, links, "NORMALIZE", _mix_vector(nodes, links, factor=is_tps, a=skin_nrm, b=tps_nrm))

    links.new(col, bsdf.inputs["Base Color"])
    links.new(met, bsdf.inputs["Metallic"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(nrm, bsdf.inputs["Normal"])
    links.new(spec, bsdf.inputs["Specular IOR Level"])
    if "Anisotropic" in bsdf.inputs:
        links.new(aniso, bsdf.inputs["Anisotropic"])


def _populate_blade_face(mat: bpy.types.Material, finish: FinishName, *, is_windward: bool) -> None:
    """Populate flap blade windward or dorsal skin with exact 24 cm hex TPS / 304L / ReStock White."""
    nodes, links, bsdf = _reset_material(mat)
    phys_uv = _uv_socket(nodes, "PhysUV")
    panel_uv = _uv_socket(nodes, "PanelUV")
    tc = nodes.new("ShaderNodeTexCoord")
    obj_vec = tc.outputs["Object"]

    use_hex = (
        (finish == "DarkThermal")
        or (is_windward and finish in ("StarshipTPS", "ReStockWhite"))
    )
    use_white = (
        (finish == "ReStockClean")
        or ((not is_windward) and finish == "ReStockWhite")
    )

    if use_hex:
        edge_norm, r_tone, r_rough, r_height, _, _ = _build_hex_grid_nodes(nodes, links, phys_uv)
        col, rough, nrm = _eval_hex_tps_layer(nodes, links, phys_uv, obj_vec, edge_norm, r_tone, r_rough, r_height)
        links.new(col, bsdf.inputs["Base Color"])
        _set_input(bsdf, "Metallic", 0.04)
        links.new(rough, bsdf.inputs["Roughness"])
        links.new(nrm, bsdf.inputs["Normal"])
        _set_input(bsdf, "Specular IOR Level", 0.24)
    elif use_white:
        col, met, rough, nrm = _eval_restock_white_panel_layer(
            nodes,
            links,
            phys_uv,
            panel_uv,
            obj_vec,
            pitch_u_m=0.80,
            pitch_v_m=0.96,
            stripe_mode="blade",
            include_blade_hatch=False,
        )
        links.new(col, bsdf.inputs["Base Color"])
        links.new(met, bsdf.inputs["Metallic"])
        links.new(rough, bsdf.inputs["Roughness"])
        links.new(nrm, bsdf.inputs["Normal"])
        _set_input(bsdf, "Specular IOR Level", 0.42)
    else:
        col, met, rough, nrm = _eval_304l_panel_layer(
            nodes,
            links,
            phys_uv,
            obj_vec,
            pitch_u_m=0.76,
            pitch_v_m=0.94,
            rivet_pitch_m=0.11,
            brush_axis="spanwise",
            include_blade_hatch=False,
            panel_uv=panel_uv,
        )
        links.new(col, bsdf.inputs["Base Color"])
        links.new(met, bsdf.inputs["Metallic"])
        links.new(rough, bsdf.inputs["Roughness"])
        links.new(nrm, bsdf.inputs["Normal"])
        _set_input(bsdf, "Specular IOR Level", 0.38)
        _set_input(bsdf, "Anisotropic", 0.32)


def _populate_rcc_rim(mat: bpy.types.Material, finish: FinishName) -> None:
    """Populate leading/tip/trailing C-channel rim, RCC hinge barrel & cheek lip."""
    nodes, links, bsdf = _reset_material(mat)
    phys_uv = _uv_socket(nodes, "PhysUV")
    tc = nodes.new("ShaderNodeTexCoord")
    obj_vec = tc.outputs["Object"]

    if finish == "BareStainless":
        # Concept_03 #5: Bare Stainless uses full formed/machined 304L stainless edge fairing (zero dark RCC)
        col, met, rough, nrm = _eval_304l_panel_layer(
            nodes, links, phys_uv, obj_vec, pitch_u_m=0.65, pitch_v_m=0.75, rivet_pitch_m=0.12
        )
        links.new(col, bsdf.inputs["Base Color"])
        links.new(met, bsdf.inputs["Metallic"])
        links.new(rough, bsdf.inputs["Roughness"])
        links.new(nrm, bsdf.inputs["Normal"])
        _set_input(bsdf, "Specular IOR Level", 0.40)
        _set_input(bsdf, "Anisotropic", 0.34)
        return

    col, rough, nrm = _eval_rcc_graphite_layer(nodes, links, phys_uv, obj_vec, joint_pitch_m=0.65)
    links.new(col, bsdf.inputs["Base Color"])
    _set_input(bsdf, "Metallic", 0.16)
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(nrm, bsdf.inputs["Normal"])
    _set_input(bsdf, "Specular IOR Level", 0.44)


def _populate_cnc_metal(
    mat: bpy.types.Material,
    *,
    base_dark: tuple[float, float, float, float],
    base_light: tuple[float, float, float, float],
    edge_silver: tuple[float, float, float, float] = (0.76, 0.80, 0.84, 1.0),
    rough_lo: float = 0.24,
    rough_hi: float = 0.36,
    edge_rough: float = 0.16,
    metallic_base: float = 0.88,
    wear_gain: float = 0.78,
    ao_dark: tuple[float, float, float, float] = (0.03, 0.035, 0.042, 1.0),
    ao_strength: float = 0.44,
    anisotropic: float = 0.38,
    bevel_radius: float = 0.0036,
    brushed: bool = True,
) -> None:
    """Machined CNC Ti-6Al-4V / alloy hardware with tight silver chamfer edge-burnishing."""
    nodes, links, bsdf = _reset_material(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    obj_vec = tc.outputs["Object"]

    if brushed:
        brush_vec = _scaled_vector(nodes, links, obj_vec, (3.0, 3.0, 34.0))
        grain = _tex_noise(nodes, links, brush_vec, scale=28.0, detail=8.0, roughness=0.62)
    else:
        grain = _tex_noise(nodes, links, obj_vec, scale=24.0, detail=6.0, roughness=0.60)
    micro = _tex_noise(nodes, links, obj_vec, scale=145.0, detail=6.0, roughness=0.60)

    albedo = _mix_rgba(nodes, links, "MIX", factor=grain, a=base_dark, b=base_light)
    edge_mask = _edge_wear_mask(nodes, links, obj_vec, bevel_radius=bevel_radius, wear_gain=wear_gain, noise_scale=52.0)
    albedo = _mix_rgba(nodes, links, "MIX", factor=edge_mask, a=albedo, b=edge_silver)

    ao_raw, dust_mask = _ao_crevice_mask(nodes, links, obj_vec, distance=0.055, from_min=0.16, from_max=0.84)
    ao_fac = _map_range(nodes, links, ao_raw, 0.12, 0.90, ao_strength, 0.0)
    albedo = _mix_rgba(nodes, links, "MIX", factor=ao_fac, a=albedo, b=ao_dark)
    albedo = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", dust_mask, 0.16, clamp=True),
        a=albedo,
        b=(0.085, 0.084, 0.082, 1.0),
    )

    rough_body = _map_range(nodes, links, grain, 0.22, 0.78, rough_lo, rough_hi)
    rough = _mix_float(nodes, links, factor=edge_mask, a=rough_body, b=edge_rough)
    rough = _mix_float(
        nodes,
        links,
        factor=_math(nodes, links, "MULTIPLY", dust_mask, 0.22, clamp=True),
        a=rough,
        b=0.78,
    )
    metallic = _mix_float(nodes, links, factor=edge_mask, a=metallic_base, b=0.95)

    b1 = _bump(nodes, links, grain, strength=0.055 if brushed else 0.038, distance=0.0012)
    b2 = _bump(nodes, links, micro, strength=0.025, distance=0.0007, normal_in=b1)

    links.new(albedo, bsdf.inputs["Base Color"])
    links.new(metallic, bsdf.inputs["Metallic"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(b2, bsdf.inputs["Normal"])
    _set_input(bsdf, "Specular IOR Level", 0.56)
    if anisotropic > 0.0:
        _set_input(bsdf, "Anisotropic", anisotropic)


def _populate_mos2_pin(mat: bpy.types.Material) -> None:
    """Dark MoS2 dry-film lubricated hardened steel hinge shaft & thrust washers (1:1 RHF)."""
    nodes, links, bsdf = _reset_material(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    obj_vec = tc.outputs["Object"]

    turn_vec = _scaled_vector(nodes, links, obj_vec, (4.0, 4.0, 62.0))
    turn_n = _tex_noise(nodes, links, turn_vec, scale=26.0, detail=7.0, roughness=0.58)
    lube_n = _tex_noise(nodes, links, obj_vec, scale=20.0, detail=5.0, roughness=0.55)

    albedo = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=lube_n,
        a=(0.036, 0.042, 0.052, 1.0),
        b=(0.082, 0.090, 0.104, 1.0),
    )
    rough = _map_range(nodes, links, lube_n, 0.20, 0.80, 0.16, 0.26)
    normal = _bump(nodes, links, turn_n, strength=0.048, distance=0.0008)

    links.new(albedo, bsdf.inputs["Base Color"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(normal, bsdf.inputs["Normal"])
    _set_input(bsdf, "Metallic", 0.94)
    _set_input(bsdf, "Specular IOR Level", 0.60)
    _set_input(bsdf, "Anisotropic", 0.40)


def _populate_braided_labyrinth_seal(mat: bpy.types.Material) -> None:
    """High-contrast bold 24mm chevron-braided graphite / Inconel wire-mesh thermal rope seal (PhysUV locked)."""
    nodes, links, bsdf = _reset_material(mat)
    phys_uv = _uv_socket(nodes, "PhysUV")
    tc = nodes.new("ShaderNodeTexCoord")
    obj_vec = tc.outputs["Object"]

    # Bold ~24 mm diagonal chevron braid in physical meters (Blender Wave period = 2*pi / (10 * Scale) -> Scale 26 = 24 mm!)
    uv_pos = _scaled_vector(nodes, links, phys_uv, (1.15, 0.85, 1.0))
    w1 = nodes.new("ShaderNodeTexWave")
    w1.wave_type = "BANDS"
    w1.bands_direction = "DIAGONAL"
    w1.wave_profile = "SIN"
    w1.inputs["Scale"].default_value = 26.0
    w1.inputs["Distortion"].default_value = 0.65
    w1.inputs["Detail"].default_value = 2.0
    links.new(uv_pos, w1.inputs["Vector"])

    uv_neg = _scaled_vector(nodes, links, phys_uv, (-1.15, 0.85, 1.0))
    w2 = nodes.new("ShaderNodeTexWave")
    w2.wave_type = "BANDS"
    w2.bands_direction = "DIAGONAL"
    w2.wave_profile = "SIN"
    w2.inputs["Scale"].default_value = 26.0
    w2.inputs["Distortion"].default_value = 0.65
    w2.inputs["Detail"].default_value = 2.0
    links.new(uv_neg, w2.inputs["Vector"])

    # Crisply separated over-under diamond/chevron strand crests over deep dark troughs
    w1_sharp = _map_range(nodes, links, w1.outputs["Fac"], 0.30, 0.85, 0.0, 1.0, interpolation="SMOOTHSTEP")
    w2_sharp = _map_range(nodes, links, w2.outputs["Fac"], 0.30, 0.85, 0.0, 1.0, interpolation="SMOOTHSTEP")
    braid = _math(nodes, links, "MAXIMUM", w1_sharp, w2_sharp, clamp=True)
    # Dark diamond pits where both diagonal bundles pass underneath
    weave_cross = _math(nodes, links, "MULTIPLY", w1_sharp, w2_sharp, clamp=True)
    strand_crest = _math(
        nodes, links, "ADD", _math(nodes, links, "MULTIPLY", braid, 0.72), _math(nodes, links, "MULTIPLY", weave_cross, 0.28), clamp=True
    )
    fiber = _tex_noise(nodes, links, phys_uv, scale=140.0, detail=6.0, roughness=0.72)

    # Pewter-silver Inconel wire strands woven over deep matte-charcoal graphite core (high readability!)
    albedo = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=strand_crest,
        a=(0.012, 0.014, 0.018, 1.0),
        b=(0.28, 0.27, 0.25, 1.0),
    )
    ao_raw, _ = _ao_crevice_mask(nodes, links, obj_vec, distance=0.045, from_min=0.14, from_max=0.86)
    albedo = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_map_range(nodes, links, ao_raw, 0.08, 0.82, 0.38, 0.0),
        a=albedo,
        b=(0.006, 0.007, 0.009, 1.0),
    )

    metallic = _mix_float(nodes, links, factor=strand_crest, a=0.12, b=0.72)
    rough = _map_range(nodes, links, strand_crest, 0.0, 1.0, 0.86, 0.34)
    b1 = _bump(nodes, links, strand_crest, strength=0.95, distance=0.0045)
    b2 = _bump(nodes, links, fiber, strength=0.18, distance=0.0010, normal_in=b1)

    links.new(albedo, bsdf.inputs["Base Color"])
    links.new(metallic, bsdf.inputs["Metallic"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(b2, bsdf.inputs["Normal"])
    _set_input(bsdf, "Specular IOR Level", 0.54)


def _populate_pocket_interior(mat: bpy.types.Material) -> None:
    """Dark acoustic/thermal rotary hinge sleeve interior with crisp crevice AO."""
    nodes, links, bsdf = _reset_material(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    obj_vec = tc.outputs["Object"]

    tex = _tex_noise(nodes, links, obj_vec, scale=28.0, detail=7.0, roughness=0.65)
    ao_raw, _ = _ao_crevice_mask(nodes, links, obj_vec, distance=0.10, from_min=0.14, from_max=0.88)
    col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=tex,
        a=(0.036, 0.042, 0.052, 1.0),
        b=(0.064, 0.072, 0.086, 1.0),
    )
    col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_map_range(nodes, links, ao_raw, 0.12, 0.90, 0.62, 0.0),
        a=col,
        b=(0.010, 0.012, 0.016, 1.0),
    )
    rough = _map_range(nodes, links, tex, 0.20, 0.80, 0.54, 0.72)
    normal = _bump(nodes, links, tex, strength=0.06, distance=0.0010)

    links.new(col, bsdf.inputs["Base Color"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(normal, bsdf.inputs["Normal"])
    _set_input(bsdf, "Metallic", 0.34)
    _set_input(bsdf, "Specular IOR Level", 0.38)


def _populate_hull_skin(
    mat: bpy.types.Material,
    finish: FinishName,
    *,
    radius_m: float = 2.50,
    tps_wrap_deg: float = 11.25,
) -> None:
    """Populate 5.0m reference SSTO hull barrel matched 1:1 to RHF-50 (202.5 deg TPS wrap + 304L / White)."""
    nodes, links, bsdf = _reset_material(mat)
    phys_uv = _uv_socket(nodes, "PhysUV")
    panel_uv = _uv_socket(nodes, "PanelUV")
    tc = nodes.new("ShaderNodeTexCoord")
    obj_vec = tc.outputs["Object"]

    if finish == "DarkThermal":
        edge_norm, r_tone, r_rough, r_height, _, _ = _build_hex_grid_nodes(nodes, links, phys_uv)
        col, rough, nrm = _eval_hex_tps_layer(nodes, links, phys_uv, obj_vec, edge_norm, r_tone, r_rough, r_height)
        links.new(col, bsdf.inputs["Base Color"])
        _set_input(bsdf, "Metallic", 0.04)
        links.new(rough, bsdf.inputs["Roughness"])
        links.new(nrm, bsdf.inputs["Normal"])
        _set_input(bsdf, "Specular IOR Level", 0.24)
        return

    if finish == "BareStainless":
        # Match RHF-50 tier_ring_pitch_m(2.50) = 0.78 * (0.45 + 0.55 * 2.50 / 1.875) = 0.923 m!
        col, met, rough, nrm = _eval_304l_panel_layer(
            nodes, links, phys_uv, obj_vec, pitch_u_m=1.57, pitch_v_m=0.923, rivet_pitch_m=0.112
        )
        links.new(col, bsdf.inputs["Base Color"])
        links.new(met, bsdf.inputs["Metallic"])
        links.new(rough, bsdf.inputs["Roughness"])
        links.new(nrm, bsdf.inputs["Normal"])
        _set_input(bsdf, "Specular IOR Level", 0.38)
        _set_input(bsdf, "Anisotropic", 0.32)
        return

    if finish == "ReStockClean":
        col, met, rough, nrm = _eval_restock_white_panel_layer(
            nodes, links, phys_uv, panel_uv, obj_vec, pitch_u_m=1.57, pitch_v_m=0.923, stripe_mode="hull"
        )
        links.new(col, bsdf.inputs["Base Color"])
        links.new(met, bsdf.inputs["Metallic"])
        links.new(rough, bsdf.inputs["Roughness"])
        links.new(nrm, bsdf.inputs["Normal"])
        _set_input(bsdf, "Specular IOR Level", 0.42)
        return

    # StarshipTPS & ReStockWhite: PhysUV.x = 0 at +Y dorsal spine, +-pi*R at -Y windward spine!
    # So |PhysUV.x| > R * radians(90 - tps_wrap_deg) is the exact 202.5-deg windward TPS belly matching RHF-50!
    seam_x_m = radius_m * math.radians(90.0 - tps_wrap_deg)
    edge_norm, r_tone, r_rough, r_height, cid, gv = _build_hex_grid_nodes(nodes, links, phys_uv)
    is_tps, ret_mask, ret_groove, ret_height = _eval_staggered_hex_split(
        nodes, links, cid, gv, seam_center_x=seam_x_m, stagger_amp_m=0.10, use_abs_x=True
    )
    tps_col, tps_rough, tps_nrm = _eval_hex_tps_layer(
        nodes, links, phys_uv, obj_vec, edge_norm, r_tone, r_rough, r_height
    )

    if finish == "StarshipTPS":
        skin_col, skin_met, skin_rough, skin_nrm = _eval_304l_panel_layer(
            nodes, links, phys_uv, obj_vec, pitch_u_m=1.57, pitch_v_m=0.923, rivet_pitch_m=0.112
        )
        skin_spec, skin_aniso = 0.38, 0.32
    else:
        skin_col, skin_met, skin_rough, skin_nrm = _eval_restock_white_panel_layer(
            nodes, links, phys_uv, panel_uv, obj_vec, pitch_u_m=1.57, pitch_v_m=0.923, stripe_mode="hull"
        )
        skin_spec, skin_aniso = 0.42, 0.0

    skin_col, skin_met, skin_rough, skin_nrm = _apply_graphite_retainer(
        nodes, links, phys_uv, skin_col, skin_met, skin_rough, skin_nrm, ret_mask, ret_groove, ret_height
    )

    col = _mix_rgba(nodes, links, "MIX", factor=is_tps, a=skin_col, b=tps_col)
    met = _mix_float(nodes, links, factor=is_tps, a=skin_met, b=0.04)
    rough = _mix_float(nodes, links, factor=is_tps, a=skin_rough, b=tps_rough)
    spec = _mix_float(nodes, links, factor=is_tps, a=skin_spec, b=0.24)
    aniso = _mix_float(nodes, links, factor=is_tps, a=skin_aniso, b=0.0)
    nrm = _vec_math(nodes, links, "NORMALIZE", _mix_vector(nodes, links, factor=is_tps, a=skin_nrm, b=tps_nrm))

    links.new(col, bsdf.inputs["Base Color"])
    links.new(met, bsdf.inputs["Metallic"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(nrm, bsdf.inputs["Normal"])
    links.new(spec, bsdf.inputs["Specular IOR Level"])
    if "Anisotropic" in bsdf.inputs:
        links.new(aniso, bsdf.inputs["Anisotropic"])


# ---------------------------------------------------------------------------
# Public Phase 2 Material Library & Live B9PartSwitch Finish Switcher
# ---------------------------------------------------------------------------


def create_phase2_materials(
    finish: FinishName = "StarshipTPS",
    *,
    name_prefix: str = "",
    hull_radius_m: float = 2.50,
    hull_tps_wrap_deg: float = 11.25,
) -> dict[str, bpy.types.Material]:
    """Create the complete Phase 2 Cycles PBR material dictionary for an AF flap + 5.0m hull scene."""
    keys = (
        "shroud_skin",
        "blade_windward",
        "blade_dorsal",
        "rcc_graphite",
        "hatch_plate",
        "ti_knuckle",
        "mos2_pin",
        "seal_graphite",
        "pocket_dark",
        "pocket_bulkhead",
        "bolt_steel",
        "hull_skin",
        "hull_accent",
    )
    mats = {k: bpy.data.materials.new(f"{name_prefix}AF_PBR_{k}") for k in keys}
    mats["hull_skin"]["af_hull_radius_m"] = float(hull_radius_m)
    mats["hull_skin"]["af_hull_tps_wrap_deg"] = float(hull_tps_wrap_deg)

    # Static functional hardware shaders shared cleanly across finishes
    _populate_mos2_pin(mats["mos2_pin"])
    _populate_braided_labyrinth_seal(mats["seal_graphite"])
    _populate_pocket_interior(mats["pocket_dark"])
    _populate_cnc_metal(
        mats["bolt_steel"],
        base_dark=(0.070, 0.080, 0.095, 1.0),
        base_light=(0.135, 0.148, 0.168, 1.0),
        edge_silver=(0.74, 0.78, 0.82, 1.0),
        rough_lo=0.22,
        rough_hi=0.34,
        metallic_base=0.92,
        wear_gain=0.65,
        bevel_radius=0.0022,
        brushed=False,
    )

    apply_finish_variant(finish, mats, hull_radius_m=hull_radius_m, hull_tps_wrap_deg=hull_tps_wrap_deg)
    return mats


def apply_finish_variant(
    finish: FinishName,
    mats: dict[str, bpy.types.Material],
    *,
    hull_radius_m: float | None = None,
    hull_tps_wrap_deg: float | None = None,
) -> None:
    """Switch all exterior skin, RCC rim, hatch, titanium knuckle & hull shaders in-place."""
    r_m = float(hull_radius_m if hull_radius_m is not None else mats["hull_skin"].get("af_hull_radius_m", 2.50))
    wrap_d = float(
        hull_tps_wrap_deg if hull_tps_wrap_deg is not None else mats["hull_skin"].get("af_hull_tps_wrap_deg", 11.25)
    )
    bev_sc = max(0.80, min(1.50, r_m / 2.50))

    _populate_shroud_skin(mats["shroud_skin"], finish)
    _populate_blade_face(mats["blade_windward"], finish, is_windward=True)
    _populate_blade_face(mats["blade_dorsal"], finish, is_windward=False)
    _populate_rcc_rim(mats["rcc_graphite"], finish)
    _populate_hull_skin(mats["hull_skin"], finish, radius_m=r_m, tps_wrap_deg=wrap_d)

    if finish == "StarshipTPS":
        # Warm aerospace machined Ti-6Al-4V knuckles (readable silver-champagne contrast in dorsal hinge slot!)
        _populate_cnc_metal(
            mats["ti_knuckle"],
            base_dark=(0.24, 0.245, 0.255, 1.0),
            base_light=(0.39, 0.395, 0.405, 1.0),
            edge_silver=(0.80, 0.83, 0.86, 1.0),
            rough_lo=0.26,
            rough_hi=0.36,
            edge_rough=0.15,
            metallic_base=0.88,
            wear_gain=0.82,
            bevel_radius=0.0036 * bev_sc,
            brushed=True,
        )
        _populate_cnc_metal(
            mats["hatch_plate"],
            base_dark=(0.15, 0.17, 0.20, 1.0),
            base_light=(0.24, 0.26, 0.30, 1.0),
            rough_lo=0.34,
            rough_hi=0.44,
            metallic_base=0.84,
            wear_gain=0.58,
            bevel_radius=0.0030 * bev_sc,
        )
        _populate_cnc_metal(
            mats["pocket_bulkhead"],
            base_dark=(0.16, 0.18, 0.21, 1.0),
            base_light=(0.26, 0.28, 0.32, 1.0),
            rough_lo=0.34,
            rough_hi=0.44,
            metallic_base=0.84,
            wear_gain=0.62,
            bevel_radius=0.0034 * bev_sc,
        )
        _populate_cnc_metal(
            mats["hull_accent"],
            base_dark=(0.28, 0.31, 0.35, 1.0),
            base_light=(0.43, 0.46, 0.51, 1.0),
            rough_lo=0.29,
            rough_hi=0.40,
            metallic_base=0.86,
            wear_gain=0.50,
            bevel_radius=0.0040 * bev_sc,
        )

    elif finish in ("ReStockWhite", "ReStockClean"):
        # Cool satin machined light-grey Ti-6Al-4V knuckles + dark metallic ReStock service hatches
        _populate_cnc_metal(
            mats["ti_knuckle"],
            base_dark=(0.26, 0.28, 0.31, 1.0),
            base_light=(0.42, 0.44, 0.48, 1.0),
            edge_silver=(0.80, 0.83, 0.86, 1.0),
            rough_lo=0.28,
            rough_hi=0.38,
            edge_rough=0.16,
            metallic_base=0.86,
            wear_gain=0.78,
            bevel_radius=0.0036 * bev_sc,
            brushed=True,
        )
        _populate_cnc_metal(
            mats["hatch_plate"],
            base_dark=(0.095, 0.105, 0.120, 1.0),
            base_light=(0.155, 0.168, 0.188, 1.0),
            rough_lo=0.36,
            rough_hi=0.46,
            metallic_base=0.72,
            wear_gain=0.55,
            bevel_radius=0.0030 * bev_sc,
        )
        _populate_cnc_metal(
            mats["pocket_bulkhead"],
            base_dark=(0.24, 0.26, 0.29, 1.0),
            base_light=(0.36, 0.38, 0.42, 1.0),
            rough_lo=0.35,
            rough_hi=0.45,
            metallic_base=0.74,
            wear_gain=0.52,
            bevel_radius=0.0034 * bev_sc,
        )
        _populate_cnc_metal(
            mats["hull_accent"],
            base_dark=(0.38, 0.40, 0.42, 1.0),
            base_light=(0.52, 0.54, 0.56, 1.0),
            rough_lo=0.35,
            rough_hi=0.45,
            metallic_base=0.72,
            wear_gain=0.45,
            bevel_radius=0.0040 * bev_sc,
        )

    elif finish == "DarkThermal":
        # Hard-anodized blackened Ti-6Al-4V with crisp silver chamfer burnishing (1:1 RHF DarkThermal!)
        _populate_cnc_metal(
            mats["ti_knuckle"],
            base_dark=(0.042, 0.048, 0.058, 1.0),
            base_light=(0.088, 0.096, 0.112, 1.0),
            edge_silver=(0.74, 0.78, 0.84, 1.0),
            rough_lo=0.28,
            rough_hi=0.38,
            edge_rough=0.16,
            metallic_base=0.88,
            wear_gain=0.92,
            ao_dark=(0.008, 0.010, 0.012, 1.0),
            bevel_radius=0.0038 * bev_sc,
            brushed=False,
        )
        _populate_cnc_metal(
            mats["hatch_plate"],
            base_dark=(0.028, 0.032, 0.038, 1.0),
            base_light=(0.055, 0.060, 0.070, 1.0),
            edge_silver=(0.66, 0.70, 0.76, 1.0),
            rough_lo=0.36,
            rough_hi=0.48,
            metallic_base=0.74,
            wear_gain=0.75,
            ao_dark=(0.008, 0.010, 0.012, 1.0),
            bevel_radius=0.0032 * bev_sc,
        )
        _populate_cnc_metal(
            mats["pocket_bulkhead"],
            base_dark=(0.036, 0.040, 0.048, 1.0),
            base_light=(0.068, 0.075, 0.086, 1.0),
            edge_silver=(0.68, 0.72, 0.78, 1.0),
            rough_lo=0.32,
            rough_hi=0.42,
            metallic_base=0.84,
            wear_gain=0.80,
            ao_dark=(0.008, 0.010, 0.012, 1.0),
            bevel_radius=0.0036 * bev_sc,
        )
        _populate_cnc_metal(
            mats["hull_accent"],
            base_dark=(0.042, 0.046, 0.054, 1.0),
            base_light=(0.072, 0.078, 0.088, 1.0),
            edge_silver=(0.66, 0.70, 0.75, 1.0),
            rough_lo=0.32,
            rough_hi=0.42,
            metallic_base=0.84,
            wear_gain=0.80,
            ao_dark=(0.010, 0.012, 0.015, 1.0),
            bevel_radius=0.0040 * bev_sc,
        )

    elif finish == "BareStainless":
        # Raw brushed satin Ti-6Al-4V knuckles & silver-grey machined hatches (1:1 RHF BareStainless!)
        _populate_cnc_metal(
            mats["ti_knuckle"],
            base_dark=(0.28, 0.30, 0.34, 1.0),
            base_light=(0.44, 0.47, 0.51, 1.0),
            edge_silver=(0.82, 0.85, 0.88, 1.0),
            rough_lo=0.26,
            rough_hi=0.36,
            edge_rough=0.16,
            metallic_base=0.90,
            wear_gain=0.72,
            bevel_radius=0.0036 * bev_sc,
            brushed=True,
        )
        _populate_cnc_metal(
            mats["hatch_plate"],
            base_dark=(0.18, 0.20, 0.23, 1.0),
            base_light=(0.28, 0.31, 0.35, 1.0),
            rough_lo=0.32,
            rough_hi=0.42,
            metallic_base=0.88,
            wear_gain=0.52,
            bevel_radius=0.0030 * bev_sc,
        )
        _populate_cnc_metal(
            mats["pocket_bulkhead"],
            base_dark=(0.28, 0.31, 0.35, 1.0),
            base_light=(0.42, 0.45, 0.49, 1.0),
            rough_lo=0.28,
            rough_hi=0.38,
            metallic_base=0.88,
            wear_gain=0.50,
            bevel_radius=0.0034 * bev_sc,
        )
        _populate_cnc_metal(
            mats["hull_accent"],
            base_dark=(0.34, 0.37, 0.41, 1.0),
            base_light=(0.50, 0.53, 0.57, 1.0),
            rough_lo=0.28,
            rough_hi=0.38,
            metallic_base=0.88,
            wear_gain=0.45,
            bevel_radius=0.0040 * bev_sc,
        )
    else:
        raise ValueError(f"Unknown finish variant: {finish!r}")
