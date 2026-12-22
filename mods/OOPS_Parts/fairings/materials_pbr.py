"""High-craft procedural Cycles PBR shader library for OOPS RHF Reusable Hinged Fairings.

Built for Blender 4.2.9 LTS Cycles CPU + AgX and calibrated for KSP Deferred PBR:
  - All 4 B9PartSwitch finishes:
      1. ``StarshipTPS``   — segmented stacked-ring 304L stainless dorsal + ~202 deg windward
                             24 cm beveled hex ceramic TPS wrapping ~11 deg past both clamshell
                             split seams with discrete stepped honeycomb graphite edge retainer
                             & organic nose rise into a stepped full-360 deg dark RCC nose cap
      2. ``ReStockWhite``  — segmented ReStock satin off-white composite dorsal + charcoal trim
                             bands + metallic access hatches + identical stepped hex TPS wrap & RCC
      3. ``DarkThermal``   — full 360 deg 24 cm beveled hex ceramic TPS + stepped RCC nose cap
                             + dark anodized Ti collar/hinges
      4. ``BareStainless`` — full 360 deg segmented stacked-ring 304L stainless with TIG welds,
                             brick-staggered lap seams, rivets & inspection hatches, zero hex tiles
  - Tight ``ShaderNodeBevel`` silver chamfer edge-burnishing strictly on sharp CNC chamfers
    (``bevel_radius ~ 0.004``, ``bevel_mask from_min = 0.065``, ``pointy_mask from_min = 0.545``).
  - Zero junkyard orange rust anywhere — authentic aerospace 304L stainless, Ti-6Al-4V, 7075-T6,
    MoS2 dry-lube steel, woven braided stainless hose, EPDM rubber, braided graphite rope, and ceramic TPS.
  - Animation-locked via physical-meter UV layer ``PhysUV`` (1.0 UV unit = 1.0 m, V=0 at ogive
    shoulder) and ``ShellCoords`` (``U = phi_norm``, ``V = z_world_m``) so hex tiles, retainers,
    hatches, and weld bands never swim when petals open 0..90 deg.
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

# Constant physical hex ceramic TPS tile size (flat-to-flat meters) across all 4 fairing diameters
HEX_TILE_PITCH_M: float = 0.24


def tier_ring_pitch_m(radius_m: float) -> float:
    """Circumferential sheet-ring pitch (0.78 m on RHF-37, scaled mildly with diameter for crisp 2048px welds)."""
    s_d = radius_m / 1.875
    return 0.78 * (0.45 + 0.55 * s_d)


def tier_rivet_pitch_m(radius_m: float, base_pitch: float = 0.095) -> float:
    """Fastener row spacing along ring joints (exact base_pitch on RHF-37)."""
    s_d = radius_m / 1.875
    return base_pitch * (0.45 + 0.55 * s_d)


# ---------------------------------------------------------------------------
# Low-level Blender 4.2 node-graph helpers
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
    loc: tuple[float, float] = (0, 0),
) -> bpy.types.NodeSocket:
    n = nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    n.location = loc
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
    *,
    loc: tuple[float, float] = (0, 0),
) -> bpy.types.NodeSocket:
    n = nodes.new("ShaderNodeVectorMath")
    n.operation = op
    n.location = loc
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
    loc: tuple[float, float] = (0, 0),
) -> bpy.types.NodeSocket:
    m = nodes.new("ShaderNodeMix")
    m.data_type = "RGBA"
    m.blend_type = blend_type
    m.clamp_factor = True
    m.clamp_result = True
    m.location = loc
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
    loc: tuple[float, float] = (0, 0),
) -> bpy.types.NodeSocket:
    m = nodes.new("ShaderNodeMix")
    m.data_type = "FLOAT"
    m.clamp_factor = True
    m.clamp_result = True
    m.location = loc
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
    loc: tuple[float, float] = (0, 0),
) -> bpy.types.NodeSocket:
    """Blend two 3D vectors (e.g. bump normals) safely across Blender 4.2 ShaderNodeMix."""
    m = nodes.new("ShaderNodeMix")
    m.data_type = "VECTOR"
    m.factor_mode = "UNIFORM"
    m.clamp_factor = True
    m.location = loc
    vec_ins = [s for s in m.inputs if s.type == "VECTOR"]
    vec_out = [s for s in m.outputs if s.type == "VECTOR"][0]
    if isinstance(factor, (int, float)):
        m.inputs[0].default_value = float(factor)
    else:
        links.new(factor, m.inputs[0])
    links.new(a, vec_ins[0])
    links.new(b, vec_ins[1])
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
    loc: tuple[float, float] = (0, 0),
) -> bpy.types.NodeSocket:
    mr = nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    mr.interpolation_type = interpolation
    mr.location = loc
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
    loc: tuple[float, float] = (0, 0),
) -> bpy.types.NodeSocket:
    tn = nodes.new("ShaderNodeTexNoise")
    tn.location = loc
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
    *,
    loc: tuple[float, float] = (0, 0),
) -> bpy.types.NodeSocket:
    mp = nodes.new("ShaderNodeMapping")
    mp.vector_type = "POINT"
    mp.location = loc
    mp.inputs["Scale"].default_value = scale_xyz
    links.new(vec_socket, mp.inputs["Vector"])
    return mp.outputs["Vector"]


def _uv_socket(
    nodes: bpy.types.Nodes,
    uv_name: str,
    *,
    loc: tuple[float, float] = (-1400, 0),
) -> bpy.types.NodeSocket:
    uvm = nodes.new("ShaderNodeUVMap")
    uvm.uv_map = uv_name
    uvm.location = loc
    return uvm.outputs["UV"]


def _bump(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    height_socket: bpy.types.NodeSocket,
    *,
    strength: float = 0.08,
    distance: float = 0.002,
    normal_in: bpy.types.NodeSocket | None = None,
    loc: tuple[float, float] = (0, -240),
) -> bpy.types.NodeSocket:
    b = nodes.new("ShaderNodeBump")
    b.location = loc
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
    bevel_radius: float = 0.0040,
    wear_gain: float = 0.80,
    noise_scale: float = 36.0,
    loc_x: float = -600,
) -> bpy.types.NodeSocket:
    """Tight ShaderNodeBevel + Pointiness chamfer edge-wear mask (never bleeds onto smooth barrels)."""
    geom = nodes.new("ShaderNodeNewGeometry")
    geom.location = (loc_x - 280, 260)

    bevel = nodes.new("ShaderNodeBevel")
    bevel.samples = 8
    bevel.location = (loc_x - 280, 120)
    bevel.inputs["Radius"].default_value = bevel_radius

    dot = nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.location = (loc_x - 100, 180)
    links.new(geom.outputs["Normal"], dot.inputs[0])
    links.new(bevel.outputs["Normal"], dot.inputs[1])

    # Strictly calibrated thresholds from ksp-part-modding SKILL.md
    bevel_edge = _math(nodes, links, "SUBTRACT", 1.0, dot.outputs["Value"], clamp=True, loc=(loc_x + 60, 180))
    bevel_mask = _map_range(nodes, links, bevel_edge, 0.065, 0.28, 0.0, 1.0, loc=(loc_x + 200, 180))
    pointy_mask = _map_range(
        nodes, links, geom.outputs["Pointiness"], 0.545, 0.63, 0.0, 0.34, loc=(loc_x + 200, 320)
    )
    raw_edge = _math(nodes, links, "MAXIMUM", bevel_mask, pointy_mask, clamp=True, loc=(loc_x + 360, 240))

    breakup = _tex_noise(
        nodes, links, obj_vec, scale=noise_scale, detail=6.0, roughness=0.65, loc=(loc_x + 180, 40)
    )
    breakup_mod = _map_range(nodes, links, breakup, 0.25, 0.78, 0.35, 1.0, loc=(loc_x + 340, 40))
    masked = _math(nodes, links, "MULTIPLY", raw_edge, breakup_mod, clamp=True, loc=(loc_x + 500, 180))
    return _math(nodes, links, "MULTIPLY", masked, wear_gain, clamp=True, loc=(loc_x + 640, 180))


def _ao_crevice_mask(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    obj_vec: bpy.types.NodeSocket,
    *,
    distance: float = 0.060,
    from_min: float = 0.18,
    from_max: float = 0.86,
    noise_scale: float = 28.0,
    loc_x: float = -520,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket]:
    ao = nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 16
    ao.inside = False
    ao.only_local = True
    ao.location = (loc_x, -260)
    ao.inputs["Distance"].default_value = distance

    inv_ao = _math(nodes, links, "SUBTRACT", 1.0, ao.outputs["AO"], clamp=True, loc=(loc_x + 180, -260))
    crevice = _map_range(nodes, links, inv_ao, from_min, from_max, 0.0, 1.0, loc=(loc_x + 340, -260))
    dust_n = _tex_noise(nodes, links, obj_vec, scale=noise_scale, detail=6.0, roughness=0.65, loc=(loc_x + 180, -400))
    dust_mod = _map_range(nodes, links, dust_n, 0.24, 0.80, 0.38, 1.0, loc=(loc_x + 340, -400))
    dust_mask = _math(nodes, links, "MULTIPLY", crevice, dust_mod, clamp=True, loc=(loc_x + 500, -320))
    return ao.outputs["AO"], dust_mask


# ---------------------------------------------------------------------------
# Exact Procedural Regular Hexagonal Ceramic TPS Lattice (Constant 24 cm Gauge)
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
    """Build exact pointy-topped regular hex grid in meters from ``PhysUV``.

    Returns ``(edge_norm, tile_rand_r, tile_rand_g, tile_rand_b, cid, gv)`` where:
      - ``edge_norm`` is 0.0 at tile center and 1.0 at exact hex edge (flat-to-flat = ``tile_pitch_m``).
      - ``tile_rand_r/g/b`` are 3 independent per-tile hashes in ``[0, 1]``.
      - ``cid`` is the exact discrete 2D hex cell center ``(cx, cy, 0)`` in meters.
      - ``gv`` is the pixel offset ``p - cid = (gx, gy, 0)`` from the hex cell center in meters.
    """
    rx = tile_pitch_m
    ry = tile_pitch_m * math.sqrt(3.0)
    r_vec = (rx, ry, 1.0)
    half_r = (0.5 * rx, 0.5 * ry, 0.0)

    # Zero Z cleanly on UV vector
    p = _vec_math(nodes, links, "MULTIPLY", phys_uv, (1.0, 1.0, 0.0), loc=(-1220, 200))

    # Grid A: centered at (floor(p/r) + 0.5) * r
    pa = _vec_math(nodes, links, "DIVIDE", p, r_vec, loc=(-1060, 320))
    fa = _vec_math(nodes, links, "FLOOR", pa, loc=(-920, 320))
    fa_c = _vec_math(nodes, links, "ADD", fa, (0.5, 0.5, 0.0), loc=(-780, 320))
    ga = _vec_math(nodes, links, "MULTIPLY", fa_c, r_vec, loc=(-640, 320))
    da = _vec_math(nodes, links, "SUBTRACT", p, ga, loc=(-500, 320))
    da2 = _vec_math(nodes, links, "MULTIPLY", da, (1.0, 1.0, 0.0), loc=(-360, 320))

    # Grid B: shifted by half_r
    p_sh = _vec_math(nodes, links, "SUBTRACT", p, half_r, loc=(-1060, 80))
    pb = _vec_math(nodes, links, "DIVIDE", p_sh, r_vec, loc=(-920, 80))
    fb = _vec_math(nodes, links, "FLOOR", pb, loc=(-780, 80))
    fb_c = _vec_math(nodes, links, "ADD", fb, (0.5, 0.5, 0.0), loc=(-640, 80))
    gb0 = _vec_math(nodes, links, "MULTIPLY", fb_c, r_vec, loc=(-500, 80))
    gb = _vec_math(nodes, links, "ADD", gb0, half_r, loc=(-360, 80))
    db = _vec_math(nodes, links, "SUBTRACT", p, gb, loc=(-220, 80))
    db2 = _vec_math(nodes, links, "MULTIPLY", db, (1.0, 1.0, 0.0), loc=(-80, 80))

    # Nearest hex cell selection
    len2_a = _vec_math(nodes, links, "DOT_PRODUCT", da2, da2, loc=(-220, 320))
    len2_b = _vec_math(nodes, links, "DOT_PRODUCT", db2, db2, loc=(60, 80))
    use_b = _math(nodes, links, "LESS_THAN", len2_b, len2_a, clamp=True, loc=(180, 220))
    use_a = _math(nodes, links, "SUBTRACT", 1.0, use_b, clamp=True, loc=(180, 340))

    gv_a = _vec_math(nodes, links, "SCALE", da2, use_a, loc=(320, 300))
    gv_b = _vec_math(nodes, links, "SCALE", db2, use_b, loc=(320, 120))
    gv = _vec_math(nodes, links, "ADD", gv_a, gv_b, loc=(460, 210))

    # Direct exact quantized hex-cell center ID (ga*use_a + gb*use_b avoids p-(p-g) float cancellation!)
    cid = _vec_math(
        nodes,
        links,
        "ADD",
        _vec_math(nodes, links, "SCALE", ga, use_a, loc=(460, 400)),
        _vec_math(nodes, links, "SCALE", gb, use_b, loc=(460, 320)),
        loc=(600, 360),
    )
    # Multiply by 7.31 before rounding-stable WhiteNoise to guarantee clean distinct per-tile hashes
    cid_s = _vec_math(nodes, links, "MULTIPLY", cid, (7.31, 7.31, 0.0), loc=(740, 340))
    wn = nodes.new("ShaderNodeTexWhiteNoise")
    wn.noise_dimensions = "2D"
    wn.location = (880, 340)
    links.new(cid_s, wn.inputs["Vector"])
    sep_col = nodes.new("ShaderNodeSeparateColor")
    sep_col.location = (1040, 340)
    links.new(wn.outputs["Color"], sep_col.inputs["Color"])

    # Exact pointy-topped hex edge distance: max(|x|, 0.5*|x| + sqrt(3)/2 * |y|) / (W/2)
    gv_abs = _vec_math(nodes, links, "ABSOLUTE", gv, loc=(600, 120))
    sep = nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (740, 120)
    links.new(gv_abs, sep.inputs["Vector"])

    ax = sep.outputs["X"]
    ay = sep.outputs["Y"]
    half_ax = _math(nodes, links, "MULTIPLY", ax, 0.5, loc=(880, 80))
    s3_ay = _math(nodes, links, "MULTIPLY", ay, 0.8660254037844386, loc=(880, -40))
    diag = _math(nodes, links, "ADD", half_ax, s3_ay, loc=(1020, 20))
    edge_m = _math(nodes, links, "MAXIMUM", ax, diag, loc=(1160, 100))
    edge_norm = _math(nodes, links, "DIVIDE", edge_m, 0.5 * tile_pitch_m, clamp=True, loc=(1300, 100))

    return edge_norm, sep_col.outputs["Red"], sep_col.outputs["Green"], sep_col.outputs["Blue"], cid, gv


# ---------------------------------------------------------------------------
# Discrete Hex-Cell TPS Blanket Bleed, Graphite Edge Retainer & Stepped RCC Cap
# ---------------------------------------------------------------------------

TPSMaskMode = Literal["dorsal_bleed", "windward_full", "dark_full"]


def _eval_tile_class_at(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    cx: bpy.types.NodeSocket,
    cy: bpy.types.NodeSocket,
    *,
    radius_m: float,
    s_og_total: float,
    mode: TPSMaskMode,
    barrel_master_m: float | None = None,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """Classify a single discrete hex cell center ``(cx, cy)`` -> ``(is_covered, is_rcc)`` in ``{0, 1}``.

    Because every pixel inside a hex cell shares the exact same ``(cx, cy)``, both the flank
    TPS-to-skin transition AND the upper hex-to-RCC nosecap transition are strictly intact whole
    hexagonal honeycomb steps — zero smooth alpha fades and zero clipped tile corners.
    """
    abs_cx = _math(nodes, links, "ABSOLUTE", cx)
    s_d = radius_m / 1.875

    # Stepped RCC blunt thermal nose cap boundary (slightly deeper on hotter windward side,
    # matching cleanly across the split seam!)
    if mode == "dorsal_bleed":
        cy_rcc = _math(nodes, links, "SUBTRACT", 0.805 * s_og_total, _math(nodes, links, "MULTIPLY", abs_cx, 0.095))
    elif mode == "windward_full":
        cy_rcc = _math(nodes, links, "ADD", 0.768 * s_og_total, _math(nodes, links, "MULTIPLY", abs_cx, 0.045))
    else:
        cy_rcc = _math(nodes, links, "SUBTRACT", 0.790 * s_og_total, _math(nodes, links, "MULTIPLY", abs_cx, 0.035))
    is_rcc = _math(nodes, links, "GREATER_THAN", cy, cy_rcc, clamp=True)

    if mode != "dorsal_bleed":
        return _math(nodes, links, "MAXIMUM", 1.0, is_rcc, clamp=True), is_rcc

    # Normalized ogive progress u_og in [0, 1] (0 everywhere on barrel cy <= 0, 1 at apex cy = s_og_total)
    u_og = _map_range(nodes, links, cy, 0.0, s_og_total, 0.0, 1.0)
    u_og2 = _math(nodes, links, "MULTIPLY", u_og, u_og)
    x_seam = _math(
        nodes,
        links,
        "MULTIPLY",
        radius_m * (0.5 * math.pi),
        _math(nodes, links, "SUBTRACT", 1.0, u_og2, clamp=True),
    )

    # Windward TPS wraps ~11.25 deg (wrap_base = 0.125 -> 202.5 deg total TPS span!) past BOTH
    # clamshell split seams onto the dorsal petal edges, then organically sweeps inward along the
    # upper ogive shoulder (u_og in [0.05..0.68]) into a full 360-deg stepped hex collar below RCC.
    t_rise = _map_range(nodes, links, u_og, 0.05, 0.68, 0.0, 1.0)
    rise_pow = _math(nodes, links, "POWER", t_rise, 1.60)
    # Ramp wrap_frac up to 1.06 so x_thresh < 0 at top collar -> guarantees cx == 0 center column is covered!
    wrap_frac = _mix_float(nodes, links, factor=rise_pow, a=0.125, b=1.06)
    x_base = _math(nodes, links, "MULTIPLY", x_seam, _math(nodes, links, "SUBTRACT", 1.0, wrap_frac))

    # Subtle structured aerospace tile stagger along barrel & lower ogive (+-1 tile step-out)
    stag_env = _map_range(nodes, links, u_og, 0.54, 0.70, 1.0, 0.0)
    w1 = _math(nodes, links, "MULTIPLY", _math(nodes, links, "SINE", _math(nodes, links, "ADD", _math(nodes, links, "MULTIPLY", cy, 1.38), 0.55)), 0.095)
    w2 = _math(nodes, links, "MULTIPLY", _math(nodes, links, "COSINE", _math(nodes, links, "MULTIPLY", cy, 2.85)), 0.050)
    stagger = _math(nodes, links, "MULTIPLY", stag_env, _math(nodes, links, "ADD", w1, w2))

    # Slight lower base-skirt thermal wrap flare right above collar parting seam of master barrel
    flare_lo = (-barrel_master_m + 0.10 * s_d) if barrel_master_m is not None else (-2.90 * s_d)
    flare_hi = (-barrel_master_m + 0.90 * s_d) if barrel_master_m is not None else (-2.10 * s_d)
    base_flare = _map_range(nodes, links, cy, flare_lo, flare_hi, 0.095, 0.0)

    x_thresh = _math(nodes, links, "SUBTRACT", _math(nodes, links, "SUBTRACT", x_base, stagger), base_flare)
    is_flank_tps = _math(nodes, links, "GREATER_THAN", abs_cx, x_thresh, clamp=True)
    is_covered = _math(nodes, links, "MAXIMUM", is_flank_tps, is_rcc, clamp=True)
    return is_covered, is_rcc


def _eval_stepped_tps_masks(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    cid: bpy.types.NodeSocket,
    gv: bpy.types.NodeSocket,
    *,
    radius_m: float,
    s_og_total: float,
    mode: TPSMaskMode,
    tile_pitch_m: float = HEX_TILE_PITCH_M,
    barrel_master_m: float | None = None,
) -> tuple[
    bpy.types.NodeSocket,
    bpy.types.NodeSocket,
    bpy.types.NodeSocket,
    bpy.types.NodeSocket,
    bpy.types.NodeSocket,
    bpy.types.NodeSocket,
]:
    """Compute discrete stepped hex TPS/RCC masks plus exact 6-neighbor graphite edge retainer.

    Returns ``(is_tps, is_rcc, retainer_mask, retainer_groove, retainer_height, rcc_joint_groove)``.
    """
    sep_c = nodes.new("ShaderNodeSeparateXYZ")
    links.new(cid, sep_c.inputs["Vector"])
    cx, cy = sep_c.outputs["X"], sep_c.outputs["Y"]

    sep_g = nodes.new("ShaderNodeSeparateXYZ")
    links.new(gv, sep_g.inputs["Vector"])
    gx, gy = sep_g.outputs["X"], sep_g.outputs["Y"]

    is_covered, is_rcc = _eval_tile_class_at(
        nodes,
        links,
        cx,
        cy,
        radius_m=radius_m,
        s_og_total=s_og_total,
        mode=mode,
        barrel_master_m=barrel_master_m,
    )
    not_rcc = _math(nodes, links, "SUBTRACT", 1.0, is_rcc, clamp=True)
    is_tps = _math(nodes, links, "MULTIPLY", is_covered, not_rcc, clamp=True)

    w = tile_pitch_m
    half_w = 0.5 * w
    h_row = w * 0.8660254037844386
    s3_half = 0.8660254037844386

    # All 6 pointy-topped hex neighbor center offsets (dx, dy) & outward unit edge normals (nx, ny)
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
    rcc_jnt_acc: bpy.types.NodeSocket | None = None

    for dx, dy, nx, ny in neighbors:
        ncx = _math(nodes, links, "ADD", cx, dx) if abs(dx) > 1e-6 else cx
        ncy = _math(nodes, links, "ADD", cy, dy) if abs(dy) > 1e-6 else cy
        nbr_cov, nbr_rcc = _eval_tile_class_at(
            nodes,
            links,
            ncx,
            ncy,
            radius_m=radius_m,
            s_og_total=s_og_total,
            mode=mode,
            barrel_master_m=barrel_master_m,
        )

        # Signed projection of local offset gv onto this hex face normal (1.0 right on the shared hex edge)
        px = _math(nodes, links, "MULTIPLY", gx, nx) if abs(nx) > 1e-6 else None
        py = _math(nodes, links, "MULTIPLY", gy, ny) if abs(ny) > 1e-6 else None
        if px is not None and py is not None:
            proj = _math(nodes, links, "ADD", px, py)
        else:
            proj = px if px is not None else py  # type: ignore[assignment]
        d_face = _math(nodes, links, "DIVIDE", proj, half_w)

        if mode == "dorsal_bleed":
            # Crisp ~22 mm dark graphite edge-retainer strip hugging ONLY hex edges touching TPS tiles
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
            r_m = _math(nodes, links, "MULTIPLY", nbr_cov, band, clamp=True)
            r_g = _math(nodes, links, "MULTIPLY", nbr_cov, groove, clamp=True)
            r_h = _math(nodes, links, "MULTIPLY", nbr_cov, lip_h, clamp=True)
            ret_mask_acc = r_m if ret_mask_acc is None else _math(nodes, links, "MAXIMUM", ret_mask_acc, r_m, clamp=True)
            ret_grv_acc = r_g if ret_grv_acc is None else _math(nodes, links, "MAXIMUM", ret_grv_acc, r_g, clamp=True)
            ret_h_acc = r_h if ret_h_acc is None else _math(nodes, links, "MAXIMUM", ret_h_acc, r_h, clamp=True)

        # Crisp dark stepped thermal expansion groove on RCC side where hex tiles interlock into RCC cap
        nbr_not_rcc = _math(nodes, links, "SUBTRACT", 1.0, nbr_rcc, clamp=True)
        rcc_band = _map_range(nodes, links, d_face, 0.86, 0.93, 0.0, 1.0, interpolation="SMOOTHSTEP")
        j_rcc = _math(nodes, links, "MULTIPLY", nbr_not_rcc, rcc_band, clamp=True)
        rcc_jnt_acc = j_rcc if rcc_jnt_acc is None else _math(nodes, links, "MAXIMUM", rcc_jnt_acc, j_rcc, clamp=True)

    not_covered = _math(nodes, links, "SUBTRACT", 1.0, is_covered, clamp=True)
    if mode == "dorsal_bleed":
        retainer_mask = _math(nodes, links, "MULTIPLY", not_covered, ret_mask_acc, clamp=True)
        retainer_groove = _math(nodes, links, "MULTIPLY", not_covered, ret_grv_acc, clamp=True)
        retainer_height = _math(nodes, links, "MULTIPLY", not_covered, ret_h_acc, clamp=True)
    else:
        zero = _math(nodes, links, "MULTIPLY", not_covered, 0.0, clamp=True)
        retainer_mask = zero
        retainer_groove = zero
        retainer_height = zero

    rcc_joint_groove = _math(nodes, links, "MULTIPLY", is_rcc, rcc_jnt_acc, clamp=True)
    return is_tps, is_rcc, retainer_mask, retainer_groove, retainer_height, rcc_joint_groove


# ---------------------------------------------------------------------------
# Exterior Shell Layer Subgraphs (Hex TPS, RCC Nose, Segmented Stainless & White)
# ---------------------------------------------------------------------------


def _eval_access_hatches(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    u_phi: bpy.types.NodeSocket,
    z_world: bpy.types.NodeSocket,
    *,
    radius_m: float = 1.875,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """Procedural aerospace metallic inspection / umbilical access hatches placed cleanly inside bays.

    Returns ``(hatch_plate, hatch_groove, hatch_latch_detail)``.
    """
    s_d = radius_m / 1.875
    # (u_center, z_center_m, half_width_u, half_height_z_m) — scaled cleanly with diameter across all 4 tiers!
    hatch_specs = (
        (0.30, 1.92 * s_d, 0.052, 0.145 * s_d),  # Lower front-dorsal umbilical/actuator inspection door
        (0.43, 2.66 * s_d, 0.036, 0.105 * s_d),  # Mid-barrel conditioning vent/service access panel
        (0.68, 2.66 * s_d, 0.048, 0.130 * s_d),  # Rear-dorsal instrumentation access hatch
        (0.34, 4.22 * s_d, 0.046, 0.115 * s_d),  # Lower-ogive avionics/latch inspection panel
    )
    plate_acc: bpy.types.NodeSocket | None = None
    groove_acc: bpy.types.NodeSocket | None = None
    latch_acc: bpy.types.NodeSocket | None = None

    for uc, zc, hwu, hwz in hatch_specs:
        du = _math(nodes, links, "DIVIDE", _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", u_phi, uc)), hwu)
        dz = _math(nodes, links, "DIVIDE", _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", z_world, zc)), hwz)
        d_box = _math(nodes, links, "MAXIMUM", du, dz)

        plate = _map_range(nodes, links, d_box, 0.89, 0.94, 1.0, 0.0, interpolation="SMOOTHSTEP")
        groove = _math(
            nodes,
            links,
            "MULTIPLY",
            _map_range(nodes, links, d_box, 0.89, 0.95, 0.0, 1.0),
            _map_range(nodes, links, d_box, 0.98, 1.05, 1.0, 0.0),
            clamp=True,
        )
        # Subtle recessed flush cam-latch handle slot near hatch center-top
        l_u = _map_range(nodes, links, du, 0.28, 0.34, 1.0, 0.0)
        l_z = _map_range(
            nodes,
            links,
            _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", dz, 0.38)),
            0.09,
            0.14,
            1.0,
            0.0,
        )
        latch = _math(nodes, links, "MULTIPLY", l_u, l_z, clamp=True)

        plate_acc = plate if plate_acc is None else _math(nodes, links, "MAXIMUM", plate_acc, plate, clamp=True)
        groove_acc = groove if groove_acc is None else _math(nodes, links, "MAXIMUM", groove_acc, groove, clamp=True)
        latch_acc = latch if latch_acc is None else _math(nodes, links, "MAXIMUM", latch_acc, latch, clamp=True)

    return plate_acc, groove_acc, latch_acc  # type: ignore[return-value]


def _eval_hex_tps_layer(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    phys_uv: bpy.types.NodeSocket,
    obj_vec: bpy.types.NodeSocket,
    edge_norm: bpy.types.NodeSocket,
    r_tone: bpy.types.NodeSocket,
    r_rough: bpy.types.NodeSocket,
    r_height: bpy.types.NodeSocket,
    *,
    base_dark: tuple[float, float, float, float] = (0.012, 0.013, 0.016, 1.0),
    base_light: tuple[float, float, float, float] = (0.028, 0.031, 0.036, 1.0),
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """Evaluate beveled 24 cm hexagonal ceramic TPS layer -> ``(albedo, roughness, normal)``."""
    tile_height = _map_range(
        nodes, links, edge_norm, 0.885, 0.955, 1.0, 0.0, interpolation="SMOOTHSTEP", loc=(20, 120)
    )
    grout_mask = _map_range(nodes, links, edge_norm, 0.945, 0.968, 0.0, 1.0, loc=(20, -20))
    bevel_rim = _math(
        nodes,
        links,
        "MULTIPLY",
        _map_range(nodes, links, edge_norm, 0.870, 0.925, 0.0, 1.0, loc=(-140, 240)),
        _map_range(nodes, links, edge_norm, 0.925, 0.960, 1.0, 0.0, loc=(-140, 100)),
        clamp=True,
        loc=(20, 240),
    )

    micro_grain = _tex_noise(nodes, links, phys_uv, scale=95.0, detail=8.0, roughness=0.68, loc=(-240, -180))
    macro_soot = _tex_noise(nodes, links, phys_uv, scale=1.4, detail=4.0, roughness=0.58, loc=(-240, -340))

    tile_col = _mix_rgba(nodes, links, "MIX", factor=r_tone, a=base_dark, b=base_light, loc=(180, 240))
    soot_fac = _map_range(nodes, links, macro_soot, 0.25, 0.78, 0.0, 0.30, loc=(20, -340))
    tile_col = _mix_rgba(
        nodes, links, "MIX", factor=soot_fac, a=tile_col, b=(0.017, 0.018, 0.021, 1.0), loc=(220, 120)
    )
    grain_fac = _map_range(nodes, links, micro_grain, 0.20, 0.80, 0.0, 0.14, loc=(20, -180))
    tile_col = _mix_rgba(
        nodes, links, "MIX", factor=grain_fac, a=tile_col, b=(0.036, 0.039, 0.044, 1.0), loc=(260, 10)
    )
    tile_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", bevel_rim, 0.36, clamp=True, loc=(180, 320)),
        a=tile_col,
        b=(0.052, 0.056, 0.064, 1.0),
        loc=(320, 160),
    )
    albedo = _mix_rgba(
        nodes, links, "MIX", factor=grout_mask, a=tile_col, b=(0.004, 0.004, 0.005, 1.0), loc=(340, 60)
    )

    ao_raw, _ = _ao_crevice_mask(nodes, links, obj_vec, distance=0.085, from_min=0.15, from_max=0.85, loc_x=-460)
    ao_dark = _map_range(nodes, links, ao_raw, 0.10, 0.88, 0.42, 0.0, loc=(160, -240))
    albedo = _mix_rgba(
        nodes, links, "MIX", factor=ao_dark, a=albedo, b=(0.006, 0.006, 0.008, 1.0), loc=(360, 180)
    )

    rough_tile = _map_range(nodes, links, r_rough, 0.0, 1.0, 0.54, 0.72, loc=(140, -100))
    rough_tile = _mix_float(
        nodes,
        links,
        factor=_math(nodes, links, "MULTIPLY", bevel_rim, 0.45, clamp=True, loc=(180, -180)),
        a=rough_tile,
        b=0.42,
        loc=(260, -120),
    )
    rough = _mix_float(nodes, links, factor=grout_mask, a=rough_tile, b=0.94, loc=(340, -120))

    jitter_h = _map_range(nodes, links, r_height, 0.0, 1.0, 0.90, 1.00, loc=(60, -440))
    tile_h_jit = _math(nodes, links, "MULTIPLY", tile_height, jitter_h, clamp=True, loc=(180, -440))
    b_hex = _bump(nodes, links, tile_h_jit, strength=0.84, distance=0.0055, loc=(240, -320))
    b_final = _bump(nodes, links, micro_grain, strength=0.075, distance=0.0012, normal_in=b_hex, loc=(350, -320))
    return albedo, rough, b_final


def _eval_rcc_nose_layer(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    phys_uv: bpy.types.NodeSocket,
    z_world: bpy.types.NodeSocket,
    rcc_joint_groove: bpy.types.NodeSocket | None = None,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """Evaluate sintered Reinforced Carbon-Carbon (RCC) blunt nose cap -> ``(albedo, roughness, normal)``."""
    mottle = _tex_noise(nodes, links, phys_uv, scale=4.5, detail=5.0, roughness=0.60)
    weave = _tex_noise(nodes, links, phys_uv, scale=110.0, detail=7.0, roughness=0.68)

    zf = _math(nodes, links, "FRACT", _math(nodes, links, "DIVIDE", z_world, 0.52))
    dz = _math(nodes, links, "MINIMUM", zf, _math(nodes, links, "SUBTRACT", 1.0, zf))
    joint = _map_range(nodes, links, dz, 0.0, 0.014, 1.0, 0.0, interpolation="SMOOTHSTEP")
    if rcc_joint_groove is not None:
        joint = _math(nodes, links, "MAXIMUM", joint, rcc_joint_groove, clamp=True)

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

    rough = _map_range(nodes, links, mottle, 0.20, 0.80, 0.42, 0.54)
    rough = _mix_float(nodes, links, factor=joint, a=rough, b=0.84)

    b1 = _bump(nodes, links, _math(nodes, links, "SUBTRACT", 1.0, joint, clamp=True), strength=0.38, distance=0.0026)
    b2 = _bump(nodes, links, weave, strength=0.07, distance=0.0010, normal_in=b1)
    return col, rough, b2


def _eval_segmented_stainless_layer(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    phys_uv: bpy.types.NodeSocket,
    shell_uv: bpy.types.NodeSocket,
    obj_vec: bpy.types.NodeSocket,
    *,
    radius_m: float = 1.875,
    barrel_master_m: float | None = None,
    show_rivets: bool = True,
    show_hatches: bool = True,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """Segmented stacked-ring 304L brushed stainless steel calibrated for ReStock brushed-metal glare.

    Features stacked circumferential rings with authentic coil-to-coil albedo and roughness spread,
    brick-staggered vertical lap seams (5 bays per 180 deg), TIG weld beads + HAZ, paired flush
    rivet rows along ring welds, darker metallic inspection hatches, and tamed ogive roughness
    (0.30..0.43) so curved highlights never clip near-white.

    Returns ``(albedo, metallic, roughness, normal)``.
    """
    s_d = radius_m / 1.875
    z_base_ref = 0.371 * radius_m
    z_og0_med = z_base_ref + 1.6 * radius_m  # Medium ogive shoulder (= z_leaf_base + 0.8D)
    z_master_bot = (z_og0_med - barrel_master_m) if barrel_master_m is not None else (0.68 * s_d)

    sep_shell = nodes.new("ShaderNodeSeparateXYZ")
    links.new(shell_uv, sep_shell.inputs["Vector"])
    u_phi = sep_shell.outputs["X"]  # 0..1 around 180 deg (continuous across N=2/3/4 seams!)
    z_world = sep_shell.outputs["Y"]  # True world Z height (Medium-aligned meters)

    sep_phys = nodes.new("ShaderNodeSeparateXYZ")
    links.new(phys_uv, sep_phys.inputs["Vector"])

    # 1. Stacked circumferential ring bands (0.78 m on RHF-37, scaled mildly by tier for crisp welds)
    ring_pitch = tier_ring_pitch_m(radius_m)
    z_rel = _math(nodes, links, "SUBTRACT", z_world, z_base_ref)
    z_scaled = _math(nodes, links, "DIVIDE", z_rel, ring_pitch)
    ring_id = _math(nodes, links, "FLOOR", z_scaled)
    z_frac = _math(nodes, links, "FRACT", z_scaled)
    d_weld = _math(nodes, links, "MINIMUM", z_frac, _math(nodes, links, "SUBTRACT", 1.0, z_frac))

    # 3 independent per-ring hashes (albedo, roughness, brush phase offset)
    wn_ring = nodes.new("ShaderNodeTexWhiteNoise")
    wn_ring.noise_dimensions = "1D"
    links.new(_math(nodes, links, "ADD", _math(nodes, links, "MULTIPLY", ring_id, 3.17), 1.4), wn_ring.inputs["W"])
    sep_ring = nodes.new("ShaderNodeSeparateColor")
    links.new(wn_ring.outputs["Color"], sep_ring.inputs["Color"])
    ring_alb = sep_ring.outputs["Red"]
    ring_rgh = sep_ring.outputs["Green"]
    ring_phase = sep_ring.outputs["Blue"]

    # 2. Brick-staggered vertical panel seams / lap joints (5 bays per 180 deg, alternating half-bay offset!)
    ring_parity = _math(nodes, links, "MODULO", _math(nodes, links, "ABSOLUTE", ring_id), 2.0)
    u_stag = _math(nodes, links, "ADD", _math(nodes, links, "MULTIPLY", u_phi, 5.0), _math(nodes, links, "MULTIPLY", ring_parity, 0.5))
    u_panel_id = _math(nodes, links, "FLOOR", u_stag)
    u_frac_p = _math(nodes, links, "FRACT", u_stag)
    d_vseam = _math(nodes, links, "MINIMUM", u_frac_p, _math(nodes, links, "SUBTRACT", 1.0, u_frac_p))

    comb_pid = nodes.new("ShaderNodeCombineXYZ")
    links.new(_math(nodes, links, "MULTIPLY", u_panel_id, 5.13), comb_pid.inputs["X"])
    links.new(_math(nodes, links, "MULTIPLY", ring_id, 7.29), comb_pid.inputs["Y"])
    wn_panel = nodes.new("ShaderNodeTexWhiteNoise")
    wn_panel.noise_dimensions = "2D"
    links.new(comb_pid.outputs["Vector"], wn_panel.inputs["Vector"])
    sep_pan = nodes.new("ShaderNodeSeparateColor")
    links.new(wn_panel.outputs["Color"], sep_pan.inputs["Color"])
    panel_alb = sep_pan.outputs["Red"]
    panel_rgh = sep_pan.outputs["Green"]

    # Circumferential brushed 304L grain (shifted per ring so adjacent rolled rings catch light distinctly!)
    phase_v = nodes.new("ShaderNodeCombineXYZ")
    links.new(_math(nodes, links, "MULTIPLY", ring_phase, 4.5), phase_v.inputs["X"])
    links.new(_math(nodes, links, "MULTIPLY", panel_alb, 3.2), phase_v.inputs["Y"])
    brush_uv = _vec_math(nodes, links, "ADD", phys_uv, phase_v.outputs["Vector"])
    brush_vec = _scaled_vector(nodes, links, brush_uv, (2.0, 56.0, 1.0))
    brush_n = _tex_noise(nodes, links, brush_vec, scale=14.0, detail=8.0, roughness=0.64)
    oilcan_n = _tex_noise(nodes, links, brush_uv, scale=1.6, detail=3.0, roughness=0.48)

    # Crisp horizontal TIG ring weld bead + subtle cool steel-blue/grey HAZ + staggered vertical lap joint
    weld_bead = _map_range(nodes, links, d_weld, 0.0, 0.013, 1.0, 0.0, interpolation="SMOOTHSTEP")
    weld_haz = _map_range(nodes, links, d_weld, 0.0, 0.062, 1.0, 0.0, interpolation="SMOOTHSTEP")
    vert_seam = _map_range(nodes, links, d_vseam, 0.0, 0.015, 0.92, 0.0, interpolation="SMOOTHSTEP")
    # Asymmetric sheet-metal lap-joint step shadow on one side of each vertical panel seam
    lap_step = _map_range(nodes, links, u_frac_p, 0.0, 0.032, 1.0, 0.0, interpolation="SMOOTHSTEP")
    all_seams = _math(nodes, links, "MAXIMUM", weld_bead, vert_seam, clamp=True)

    # 3. Stacked-ring & per-panel 304L stainless albedo (rich silver-gunmetal, zero AgX white-clip!)
    base_grain = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=brush_n,
        a=(0.24, 0.265, 0.30, 1.0),
        b=(0.36, 0.39, 0.43, 1.0),
    )
    # Visible ring-to-ring 304L rolled coil variation (some rings cooler gunmetal, some brighter satin silver)
    ring_mod = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=ring_alb,
        a=(0.20, 0.225, 0.26, 1.0),
        b=(0.43, 0.46, 0.50, 1.0),
    )
    steel_col = _mix_rgba(nodes, links, "MIX", factor=0.46, a=base_grain, b=ring_mod)
    # Subtle panel-to-panel tonal variation within each ring
    panel_mod = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=panel_alb,
        a=(0.23, 0.255, 0.29, 1.0),
        b=(0.40, 0.43, 0.47, 1.0),
    )
    steel_col = _mix_rgba(nodes, links, "MIX", factor=0.26, a=steel_col, b=panel_mod)

    # HAZ band, TIG ring welds, and staggered vertical lap-joint darkening
    steel_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", weld_haz, 0.34, clamp=True),
        a=steel_col,
        b=(0.16, 0.18, 0.22, 1.0),
    )
    steel_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", lap_step, 0.22, clamp=True),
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

    # 4. Subtle lower heat-temper tint near base collar skirt (straw-gold -> temper-blue)
    z_heat = _map_range(nodes, links, z_world, z_master_bot, z_master_bot + 0.85 * s_d, 1.0, 0.0, interpolation="SMOOTHSTEP")
    heat_n = _tex_noise(nodes, links, phys_uv, scale=2.6, detail=4.0, roughness=0.52)
    heat_band = _math(nodes, links, "MULTIPLY", z_heat, heat_n, clamp=True)
    cr_heat = nodes.new("ShaderNodeValToRGB")
    cr_heat.color_ramp.elements[0].position = 0.12
    cr_heat.color_ramp.elements[0].color = (0.34, 0.37, 0.41, 1.0)
    e_straw = cr_heat.color_ramp.elements.new(0.48)
    e_straw.color = (0.35, 0.28, 0.18, 1.0)
    cr_heat.color_ramp.elements[1].position = 0.84
    cr_heat.color_ramp.elements[1].color = (0.18, 0.22, 0.31, 1.0)
    links.new(heat_band, cr_heat.inputs["Fac"])
    steel_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", z_heat, 0.34, clamp=True),
        a=steel_col,
        b=cr_heat.outputs["Color"],
    )

    # 5. Subtle paired aerospace fastener / rivet rows flanking horizontal ring welds
    rivet_bump_h: bpy.types.NodeSocket | None = None
    if show_rivets:
        riv_pitch = tier_rivet_pitch_m(radius_m, 0.095)
        r_scale2 = (riv_pitch / 0.095) ** 2
        d_riv_z = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", d_weld, 0.052))
        u_riv = _math(nodes, links, "FRACT", _math(nodes, links, "DIVIDE", sep_phys.outputs["X"], riv_pitch))
        d_riv_u = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", u_riv, 0.5))
        du_m = _math(nodes, links, "MULTIPLY", d_riv_u, riv_pitch)
        dz_m = _math(nodes, links, "MULTIPLY", d_riv_z, ring_pitch)
        r2 = _math(
            nodes,
            links,
            "ADD",
            _math(nodes, links, "MULTIPLY", du_m, du_m),
            _math(nodes, links, "MULTIPLY", dz_m, dz_m),
        )
        riv_mask = _map_range(nodes, links, r2, 0.000020 * r_scale2, 0.000072 * r_scale2, 1.0, 0.0)
        steel_col = _mix_rgba(
            nodes,
            links,
            "MIX",
            factor=_math(nodes, links, "MULTIPLY", riv_mask, 0.52, clamp=True),
            a=steel_col,
            b=(0.13, 0.15, 0.18, 1.0),
        )
        rivet_bump_h = riv_mask

    # 6. Darker metallic aerospace access / inspection hatches
    hatch_groove: bpy.types.NodeSocket | None = None
    hatch_plate: bpy.types.NodeSocket | None = None
    if show_hatches:
        hatch_plate, hatch_groove, hatch_latch = _eval_access_hatches(nodes, links, u_phi, z_world, radius_m=radius_m)
        steel_col = _mix_rgba(
            nodes,
            links,
            "MIX",
            factor=_math(nodes, links, "MULTIPLY", hatch_plate, 0.82, clamp=True),
            a=steel_col,
            b=(0.115, 0.13, 0.155, 1.0),
        )
        hatch_incise = _math(nodes, links, "MAXIMUM", hatch_groove, hatch_latch, clamp=True)
        steel_col = _mix_rgba(
            nodes,
            links,
            "MIX",
            factor=_math(nodes, links, "MULTIPLY", hatch_incise, 0.85, clamp=True),
            a=steel_col,
            b=(0.025, 0.028, 0.034, 1.0),
        )
        hatch_groove = hatch_incise

    # AO darkening in recessed seams
    ao_raw, _ = _ao_crevice_mask(nodes, links, obj_vec, distance=0.070, from_min=0.14, from_max=0.86)
    ao_dark = _map_range(nodes, links, ao_raw, 0.10, 0.90, 0.38, 0.0)
    albedo = _mix_rgba(nodes, links, "MIX", factor=ao_dark, a=steel_col, b=(0.06, 0.07, 0.085, 1.0))

    # Tamed ReStock-matched brushed 304L roughness (0.30..0.42 base + ring & panel spread -> zero blown-out white glare!)
    rough = _map_range(nodes, links, brush_n, 0.22, 0.78, 0.30, 0.41)
    rough = _math(
        nodes,
        links,
        "ADD",
        rough,
        _map_range(nodes, links, ring_rgh, 0.0, 1.0, -0.028, +0.038),
        clamp=True,
    )
    rough = _math(
        nodes,
        links,
        "ADD",
        rough,
        _map_range(nodes, links, panel_rgh, 0.0, 1.0, -0.018, +0.022),
        clamp=True,
    )
    rough = _math(
        nodes,
        links,
        "ADD",
        rough,
        _map_range(nodes, links, oilcan_n, 0.20, 0.80, -0.015, +0.020),
        clamp=True,
    )
    rough = _mix_float(nodes, links, factor=all_seams, a=rough, b=0.54)
    if hatch_plate is not None and hatch_groove is not None:
        rough = _mix_float(nodes, links, factor=hatch_plate, a=rough, b=0.44)
        rough = _mix_float(nodes, links, factor=hatch_groove, a=rough, b=0.78)

    metallic = _math(nodes, links, "ADD", 0.86, _map_range(nodes, links, ring_alb, 0.0, 1.0, -0.03, +0.02), clamp=True)
    if hatch_groove is not None:
        metallic = _mix_float(nodes, links, factor=hatch_groove, a=metallic, b=0.35)

    # Multi-scale bump: gentle oil-canning + circumferential brush grain + TIG welds/staggered lap seams + rivets + hatches
    b1 = _bump(nodes, links, oilcan_n, strength=0.032, distance=0.0024)
    b2 = _bump(nodes, links, brush_n, strength=0.052, distance=0.0009, normal_in=b1)
    b3 = _bump(nodes, links, weld_bead, strength=0.25, distance=0.0022, normal_in=b2)
    b4 = _bump(nodes, links, _math(nodes, links, "SUBTRACT", 1.0, vert_seam, clamp=True), strength=0.28, distance=0.0020, normal_in=b3)
    b_out = b4
    if rivet_bump_h is not None:
        b_out = _bump(nodes, links, rivet_bump_h, strength=0.20, distance=0.0012, normal_in=b_out)
    if hatch_groove is not None:
        b_out = _bump(nodes, links, _math(nodes, links, "SUBTRACT", 1.0, hatch_groove, clamp=True), strength=0.42, distance=0.0026, normal_in=b_out)

    return albedo, metallic, rough, b_out


def _eval_segmented_restock_white_layer(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    phys_uv: bpy.types.NodeSocket,
    shell_uv: bpy.types.NodeSocket,
    obj_vec: bpy.types.NodeSocket,
    *,
    radius_m: float = 1.875,
    barrel_master_m: float | None = None,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """Segmented ReStock satin off-white composite dorsal shell with stacked rings, staggered panel
    seams, subtle fasteners, dark metallic inspection hatches, and charcoal structural accent stripes.

    Returns ``(albedo, metallic, roughness, normal)``.
    """
    s_d = radius_m / 1.875
    z_base_ref = 0.371 * radius_m
    z_og0_med = z_base_ref + 1.6 * radius_m
    z_master_bot = (z_og0_med - barrel_master_m) if barrel_master_m is not None else z_base_ref

    sep_shell = nodes.new("ShaderNodeSeparateXYZ")
    links.new(shell_uv, sep_shell.inputs["Vector"])
    u_phi = sep_shell.outputs["X"]
    z_world = sep_shell.outputs["Y"]

    sep_phys = nodes.new("ShaderNodeSeparateXYZ")
    links.new(phys_uv, sep_phys.inputs["Vector"])

    mottle = _tex_noise(nodes, links, phys_uv, scale=3.2, detail=5.0, roughness=0.58)
    micro = _tex_noise(nodes, links, phys_uv, scale=65.0, detail=6.0, roughness=0.62)

    # Stacked structural panel rings + 5 brick-staggered circumferential composite bays
    ring_pitch = tier_ring_pitch_m(radius_m)
    z_rel = _math(nodes, links, "SUBTRACT", z_world, z_base_ref)
    z_scaled = _math(nodes, links, "DIVIDE", z_rel, ring_pitch)
    ring_id = _math(nodes, links, "FLOOR", z_scaled)
    z_frac = _math(nodes, links, "FRACT", z_scaled)
    d_hseam = _math(nodes, links, "MINIMUM", z_frac, _math(nodes, links, "SUBTRACT", 1.0, z_frac))
    h_seam = _map_range(nodes, links, d_hseam, 0.0, 0.011, 1.0, 0.0, interpolation="SMOOTHSTEP")

    ring_parity = _math(nodes, links, "MODULO", _math(nodes, links, "ABSOLUTE", ring_id), 2.0)
    u_stag = _math(nodes, links, "ADD", _math(nodes, links, "MULTIPLY", u_phi, 5.0), _math(nodes, links, "MULTIPLY", ring_parity, 0.5))
    u_panel_id = _math(nodes, links, "FLOOR", u_stag)
    u_frac_p = _math(nodes, links, "FRACT", u_stag)
    d_vseam = _math(nodes, links, "MINIMUM", u_frac_p, _math(nodes, links, "SUBTRACT", 1.0, u_frac_p))
    v_seam = _map_range(nodes, links, d_vseam, 0.0, 0.015, 0.94, 0.0, interpolation="SMOOTHSTEP")
    panel_seam = _math(nodes, links, "MAXIMUM", h_seam, v_seam, clamp=True)

    # Per-ring & per-panel subtle ReStock composite tonal/roughness variation (breaks up flat white!)
    wn_ring = nodes.new("ShaderNodeTexWhiteNoise")
    wn_ring.noise_dimensions = "1D"
    links.new(_math(nodes, links, "ADD", _math(nodes, links, "MULTIPLY", ring_id, 2.71), 0.9), wn_ring.inputs["W"])
    sep_r = nodes.new("ShaderNodeSeparateColor")
    links.new(wn_ring.outputs["Color"], sep_r.inputs["Color"])

    comb_pid = nodes.new("ShaderNodeCombineXYZ")
    links.new(_math(nodes, links, "MULTIPLY", u_panel_id, 4.37), comb_pid.inputs["X"])
    links.new(_math(nodes, links, "MULTIPLY", ring_id, 6.19), comb_pid.inputs["Y"])
    wn_p = nodes.new("ShaderNodeTexWhiteNoise")
    wn_p.noise_dimensions = "2D"
    links.new(comb_pid.outputs["Vector"], wn_p.inputs["Vector"])
    sep_p = nodes.new("ShaderNodeSeparateColor")
    links.new(wn_p.outputs["Color"], sep_p.inputs["Color"])

    # ReStock charcoal structural accent stripes + refined thin companion pinstripes (diameter-scaled!)
    # Includes lower structural rings for Long / ExtraLong (3.5D) / ComicallyLong (4.0D) barrels.
    d_b1 = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", z_world, 1.48 * s_d))
    band1 = _map_range(nodes, links, d_b1, 0.076 * s_d, 0.084 * s_d, 1.0, 0.0)
    d_p1 = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", z_world, 1.63 * s_d))
    pin1 = _map_range(nodes, links, d_p1, 0.018 * s_d, 0.023 * s_d, 1.0, 0.0)

    d_b2 = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", z_world, 3.65 * s_d))
    band2 = _map_range(nodes, links, d_b2, 0.088 * s_d, 0.096 * s_d, 1.0, 0.0)
    d_p2 = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", z_world, 3.48 * s_d))
    pin2 = _map_range(nodes, links, d_p2, 0.018 * s_d, 0.023 * s_d, 1.0, 0.0)

    # Extra-tall barrel companion structural bands (visible on Long / ExtraLong / ComicallyLong only)
    d_b0 = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", z_world, -2.30 * s_d))
    band0 = _map_range(nodes, links, d_b0, 0.080 * s_d, 0.088 * s_d, 1.0, 0.0)
    d_p0 = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", z_world, -2.14 * s_d))
    pin0 = _map_range(nodes, links, d_p0, 0.018 * s_d, 0.023 * s_d, 1.0, 0.0)

    d_b00 = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", z_world, -5.45 * s_d))
    band00 = _map_range(nodes, links, d_b00, 0.080 * s_d, 0.088 * s_d, 1.0, 0.0)
    d_p00 = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", z_world, -5.29 * s_d))
    pin00 = _map_range(nodes, links, d_p00, 0.018 * s_d, 0.023 * s_d, 1.0, 0.0)

    # Subtle cool medium-grey ReStock structural service ring band right at master base skirt
    base_grey_band = _map_range(nodes, links, z_world, z_master_bot + 0.26 * s_d, z_master_bot + 0.32 * s_d, 1.0, 0.0)

    trim_hi = _math(
        nodes,
        links,
        "MAXIMUM",
        _math(nodes, links, "MAXIMUM", band1, pin1, clamp=True),
        _math(nodes, links, "MAXIMUM", band2, pin2, clamp=True),
        clamp=True,
    )
    trim_lo = _math(
        nodes,
        links,
        "MAXIMUM",
        _math(nodes, links, "MAXIMUM", band0, pin0, clamp=True),
        _math(nodes, links, "MAXIMUM", band00, pin00, clamp=True),
        clamp=True,
    )
    trim_band = _math(nodes, links, "MAXIMUM", trim_hi, trim_lo, clamp=True)

    # Base ReStock warm satin off-white + distinct subtle ring & panel tonal breakup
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
        a=(0.45, 0.46, 0.465, 1.0),
        b=(0.63, 0.635, 0.620, 1.0),
    )
    white_col = _mix_rgba(nodes, links, "MIX", factor=0.28, a=white_col, b=ring_tint)
    white_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_map_range(nodes, links, sep_p.outputs["Red"], 0.0, 1.0, 0.0, 0.20),
        a=white_col,
        b=(0.46, 0.47, 0.475, 1.0),
    )
    # Cool ReStock grey lower flange band
    white_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", base_grey_band, 0.55, clamp=True),
        a=white_col,
        b=(0.28, 0.295, 0.315, 1.0),
    )
    # Apply charcoal ReStock accent bands + pinstripes
    base_col = _mix_rgba(nodes, links, "MIX", factor=trim_band, a=white_col, b=(0.048, 0.052, 0.058, 1.0))

    # Subtle painted fastener rows flanking horizontal ring joints
    riv_pitch = tier_rivet_pitch_m(radius_m, 0.105)
    r_scale2 = (riv_pitch / 0.105) ** 2
    d_riv_z = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", d_hseam, 0.052))
    u_riv = _math(nodes, links, "FRACT", _math(nodes, links, "DIVIDE", sep_phys.outputs["X"], riv_pitch))
    d_riv_u = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", u_riv, 0.5))
    du_m = _math(nodes, links, "MULTIPLY", d_riv_u, riv_pitch)
    dz_m = _math(nodes, links, "MULTIPLY", d_riv_z, ring_pitch)
    r2 = _math(nodes, links, "ADD", _math(nodes, links, "MULTIPLY", du_m, du_m), _math(nodes, links, "MULTIPLY", dz_m, dz_m))
    riv_mask = _map_range(nodes, links, r2, 0.000018 * r_scale2, 0.000065 * r_scale2, 1.0, 0.0)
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

    # Darker satin-metallic aerospace inspection hatches
    hatch_plate, hatch_groove, hatch_latch = _eval_access_hatches(nodes, links, u_phi, z_world, radius_m=radius_m)
    hatch_incise = _math(nodes, links, "MAXIMUM", hatch_groove, hatch_latch, clamp=True)
    base_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=hatch_plate,
        a=base_col,
        b=(0.11, 0.12, 0.135, 1.0),
    )
    base_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", hatch_incise, 0.88, clamp=True),
        a=base_col,
        b=(0.020, 0.022, 0.026, 1.0),
    )

    # Subtle AO crevice darkening
    ao_raw, _ = _ao_crevice_mask(nodes, links, obj_vec, distance=0.075, from_min=0.14, from_max=0.86)
    ao_dark = _map_range(nodes, links, ao_raw, 0.10, 0.88, 0.36, 0.0)
    albedo = _mix_rgba(nodes, links, "MIX", factor=ao_dark, a=base_col, b=(0.12, 0.125, 0.13, 1.0))

    # Satin matte composite paint roughness (0.46..0.58 + subtle per-panel variation) + satin metallic hatches
    rough = _map_range(nodes, links, mottle, 0.20, 0.80, 0.46, 0.56)
    rough = _math(nodes, links, "ADD", rough, _map_range(nodes, links, sep_p.outputs["Green"], 0.0, 1.0, -0.025, +0.032), clamp=True)
    rough = _mix_float(nodes, links, factor=trim_band, a=rough, b=0.58)
    rough = _mix_float(nodes, links, factor=hatch_plate, a=rough, b=0.40)
    rough = _mix_float(nodes, links, factor=_math(nodes, links, "MAXIMUM", panel_seam, hatch_incise, clamp=True), a=rough, b=0.80)

    metallic = _mix_float(nodes, links, factor=hatch_plate, a=0.02, b=0.72)
    metallic = _mix_float(nodes, links, factor=hatch_incise, a=metallic, b=0.15)

    # Crisp incised panel seams, hatch frames, fasteners & fine painted composite micro-texture
    seam_all = _math(nodes, links, "MAXIMUM", panel_seam, hatch_incise, clamp=True)
    seam_inv = _math(nodes, links, "SUBTRACT", 1.0, seam_all, clamp=True)
    b1 = _bump(nodes, links, seam_inv, strength=0.38, distance=0.0024)
    b2 = _bump(nodes, links, riv_mask, strength=0.14, distance=0.0010, normal_in=b1)
    b3 = _bump(nodes, links, micro, strength=0.032, distance=0.0008, normal_in=b2)
    return albedo, metallic, rough, b3


# ---------------------------------------------------------------------------
# Exterior Shell Unified Material Builders (Blending Stepped TPS + Skin + RCC)
# ---------------------------------------------------------------------------


def _populate_unified_tps_shell(
    mat: bpy.types.Material,
    *,
    skin_kind: Literal["stainless", "restock_white", "none"],
    tps_mode: TPSMaskMode,
    radius_m: float = 1.875,
    s_og_total: float = 4.25,
    tile_pitch_m: float = HEX_TILE_PITCH_M,
    barrel_master_m: float | None = None,
) -> bpy.types.Material:
    """Populate an exterior fairing leaf material with discrete stepped hex TPS, graphite retainer & RCC nose."""
    nodes, links, bsdf = _reset_material(mat)
    phys_uv = _uv_socket(nodes, "PhysUV", loc=(-1460, 200))
    shell_uv = _uv_socket(nodes, "ShellCoords", loc=(-1460, -80))
    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-1460, -280)
    obj_vec = tc.outputs["Object"]

    sep_s = nodes.new("ShaderNodeSeparateXYZ")
    links.new(shell_uv, sep_s.inputs["Vector"])
    z_world = sep_s.outputs["Y"]

    edge_norm, r_tone, r_rough, r_height, cid, gv = _build_hex_grid_nodes(
        nodes, links, phys_uv, tile_pitch_m=tile_pitch_m
    )
    is_tps, is_rcc, ret_mask, ret_groove, ret_height, rcc_joint = _eval_stepped_tps_masks(
        nodes,
        links,
        cid,
        gv,
        radius_m=radius_m,
        s_og_total=s_og_total,
        mode=tps_mode,
        tile_pitch_m=tile_pitch_m,
        barrel_master_m=barrel_master_m,
    )

    tps_col, tps_rough, tps_nrm = _eval_hex_tps_layer(
        nodes, links, phys_uv, obj_vec, edge_norm, r_tone, r_rough, r_height
    )
    rcc_col, rcc_rough, rcc_nrm = _eval_rcc_nose_layer(
        nodes, links, phys_uv, z_world, rcc_joint_groove=rcc_joint
    )

    if skin_kind == "none":
        # Full-TPS petal (windward belly or DarkThermal): blend discrete hex TPS -> stepped RCC nose cap
        col = _mix_rgba(nodes, links, "MIX", factor=is_rcc, a=tps_col, b=rcc_col)
        met = _mix_float(nodes, links, factor=is_rcc, a=0.04, b=0.16)
        rough = _mix_float(nodes, links, factor=is_rcc, a=tps_rough, b=rcc_rough)
        spec = _mix_float(nodes, links, factor=is_rcc, a=0.24, b=0.44)
        nrm = _vec_math(nodes, links, "NORMALIZE", _mix_vector(nodes, links, factor=is_rcc, a=tps_nrm, b=rcc_nrm))
        links.new(col, bsdf.inputs["Base Color"])
        links.new(met, bsdf.inputs["Metallic"])
        links.new(rough, bsdf.inputs["Roughness"])
        links.new(nrm, bsdf.inputs["Normal"])
        links.new(spec, bsdf.inputs["Specular IOR Level"])
        return mat

    # Dorsal petal with stepped hex TPS bleed + dark graphite edge retainer + stepped RCC nose cap!
    if skin_kind == "stainless":
        skin_col, skin_met, skin_rough, skin_nrm = _eval_segmented_stainless_layer(
            nodes,
            links,
            phys_uv,
            shell_uv,
            obj_vec,
            radius_m=radius_m,
            barrel_master_m=barrel_master_m,
            show_rivets=True,
            show_hatches=True,
        )
        skin_spec = 0.38
        skin_aniso = 0.32
    else:
        skin_col, skin_met, skin_rough, skin_nrm = _eval_segmented_restock_white_layer(
            nodes,
            links,
            phys_uv,
            shell_uv,
            obj_vec,
            radius_m=radius_m,
            barrel_master_m=barrel_master_m,
        )
        skin_spec = 0.42
        skin_aniso = 0.0

    # Apply crisp dark graphite edge-retainer gasket strictly on skin side hugging the stepped hex TPS edge
    ret_grain = _tex_noise(nodes, links, phys_uv, scale=125.0, detail=6.0, roughness=0.68)
    ret_col = _mix_rgba(
        nodes, links, "MIX", factor=ret_grain,
        a=(0.015, 0.016, 0.020, 1.0),
        b=(0.040, 0.043, 0.050, 1.0),
    )
    skin_col = _mix_rgba(nodes, links, "MIX", factor=_math(nodes, links, "MULTIPLY", ret_groove, 0.85, clamp=True), a=skin_col, b=(0.008, 0.009, 0.011, 1.0))
    skin_col = _mix_rgba(nodes, links, "MIX", factor=ret_mask, a=skin_col, b=ret_col)
    skin_met = _mix_float(nodes, links, factor=ret_mask, a=skin_met, b=0.22)
    skin_rough = _mix_float(nodes, links, factor=ret_mask, a=skin_rough, b=0.56)
    skin_rough = _mix_float(nodes, links, factor=ret_groove, a=skin_rough, b=0.86)
    skin_nrm = _bump(nodes, links, ret_height, strength=0.45, distance=0.0028, normal_in=skin_nrm)
    skin_nrm = _bump(
        nodes, links, _math(nodes, links, "SUBTRACT", 1.0, ret_groove, clamp=True),
        strength=0.35, distance=0.0020, normal_in=skin_nrm,
    )

    # Blend 1: Skin (+ graphite retainer) -> Discrete stepped hex TPS tiles
    col = _mix_rgba(nodes, links, "MIX", factor=is_tps, a=skin_col, b=tps_col)
    met = _mix_float(nodes, links, factor=is_tps, a=skin_met, b=0.04)
    rough = _mix_float(nodes, links, factor=is_tps, a=skin_rough, b=tps_rough)
    spec = _mix_float(nodes, links, factor=is_tps, a=skin_spec, b=0.24)
    aniso = _mix_float(nodes, links, factor=is_tps, a=skin_aniso, b=0.0)
    nrm = _mix_vector(nodes, links, factor=is_tps, a=skin_nrm, b=tps_nrm)

    # Blend 2: -> Discrete stepped RCC blunt thermal nose cap
    col = _mix_rgba(nodes, links, "MIX", factor=is_rcc, a=col, b=rcc_col)
    met = _mix_float(nodes, links, factor=is_rcc, a=met, b=0.16)
    rough = _mix_float(nodes, links, factor=is_rcc, a=rough, b=rcc_rough)
    spec = _mix_float(nodes, links, factor=is_rcc, a=spec, b=0.44)
    aniso = _mix_float(nodes, links, factor=is_rcc, a=aniso, b=0.0)
    nrm = _vec_math(nodes, links, "NORMALIZE", _mix_vector(nodes, links, factor=is_rcc, a=nrm, b=rcc_nrm))

    links.new(col, bsdf.inputs["Base Color"])
    links.new(met, bsdf.inputs["Metallic"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(nrm, bsdf.inputs["Normal"])
    links.new(spec, bsdf.inputs["Specular IOR Level"])
    if "Anisotropic" in bsdf.inputs:
        links.new(aniso, bsdf.inputs["Anisotropic"])
    _set_input(bsdf, "Coat Weight", 0.0)
    return mat


def _populate_brushed_stainless_shell(
    mat: bpy.types.Material,
    *,
    radius_m: float = 1.875,
    barrel_master_m: float | None = None,
    show_rivets: bool = True,
    show_hatches: bool = True,
) -> bpy.types.Material:
    """Full 360-deg segmented stacked-ring 304L brushed stainless shell (BareStainless finish)."""
    nodes, links, bsdf = _reset_material(mat)
    phys_uv = _uv_socket(nodes, "PhysUV", loc=(-1360, 220))
    shell_uv = _uv_socket(nodes, "ShellCoords", loc=(-1360, -120))
    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-1360, -340)
    obj_vec = tc.outputs["Object"]

    albedo, metallic, rough, nrm = _eval_segmented_stainless_layer(
        nodes,
        links,
        phys_uv,
        shell_uv,
        obj_vec,
        radius_m=radius_m,
        barrel_master_m=barrel_master_m,
        show_rivets=show_rivets,
        show_hatches=show_hatches,
    )
    links.new(albedo, bsdf.inputs["Base Color"])
    links.new(metallic, bsdf.inputs["Metallic"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(nrm, bsdf.inputs["Normal"])
    _set_input(bsdf, "Specular IOR Level", 0.38)
    _set_input(bsdf, "Anisotropic", 0.32)
    _set_input(bsdf, "Coat Weight", 0.0)
    return mat


def _populate_restock_clean_shell(
    mat: bpy.types.Material,
    *,
    radius_m: float = 1.875,
    s_og_total: float = 4.25,
    barrel_master_m: float | None = None,
) -> bpy.types.Material:
    """Full 360-deg ReStock satin off-white composite panels + dark-charcoal/gunmetal nose cap (zero hex TPS)."""
    nodes, links, bsdf = _reset_material(mat)
    phys_uv = _uv_socket(nodes, "PhysUV", loc=(-1360, 220))
    shell_uv = _uv_socket(nodes, "ShellCoords", loc=(-1360, -120))
    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-1360, -340)
    obj_vec = tc.outputs["Object"]

    skin_col, skin_met, skin_rough, skin_nrm = _eval_segmented_restock_white_layer(
        nodes,
        links,
        phys_uv,
        shell_uv,
        obj_vec,
        radius_m=radius_m,
        barrel_master_m=barrel_master_m,
    )

    # Smooth horizontal ReStock gunmetal/dark-charcoal nose cap at upper 20% of ogive (zero hex tiles!)
    sep_p = nodes.new("ShaderNodeSeparateXYZ")
    links.new(phys_uv, sep_p.inputs["Vector"])
    s_og = sep_p.outputs["Y"]
    cap_edge = 0.805 * s_og_total
    cap_w = max(0.014, 0.004 * s_og_total)
    is_cap = _map_range(nodes, links, s_og, cap_edge - cap_w, cap_edge + cap_w, 0.0, 1.0, interpolation="SMOOTHSTEP")
    d_seam = _math(nodes, links, "ABSOLUTE", _math(nodes, links, "SUBTRACT", s_og, cap_edge))
    cap_seam = _map_range(nodes, links, d_seam, 0.0, cap_w * 1.4, 1.0, 0.0, interpolation="SMOOTHSTEP")

    cap_mottle = _tex_noise(nodes, links, phys_uv, scale=5.5, detail=5.0, roughness=0.58)
    cap_col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=cap_mottle,
        a=(0.055, 0.060, 0.068, 1.0),
        b=(0.092, 0.098, 0.110, 1.0),
    )
    cap_rough = _map_range(nodes, links, cap_mottle, 0.20, 0.80, 0.38, 0.48)

    col = _mix_rgba(nodes, links, "MIX", factor=is_cap, a=skin_col, b=cap_col)
    col = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", cap_seam, 0.85, clamp=True),
        a=col,
        b=(0.015, 0.017, 0.020, 1.0),
    )
    met = _mix_float(nodes, links, factor=is_cap, a=skin_met, b=0.34)
    rough = _mix_float(nodes, links, factor=is_cap, a=skin_rough, b=cap_rough)
    rough = _mix_float(nodes, links, factor=cap_seam, a=rough, b=0.82)
    nrm = _bump(nodes, links, _math(nodes, links, "SUBTRACT", 1.0, cap_seam, clamp=True), strength=0.35, distance=0.0022, normal_in=skin_nrm)

    links.new(col, bsdf.inputs["Base Color"])
    links.new(met, bsdf.inputs["Metallic"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(nrm, bsdf.inputs["Normal"])
    _set_input(bsdf, "Specular IOR Level", 0.44)
    _set_input(bsdf, "Coat Weight", 0.0)
    return mat


def _populate_rcc_nose_cap(mat: bpy.types.Material) -> bpy.types.Material:
    """Pure sintered Reinforced Carbon-Carbon (RCC) nose apex rim cap."""
    nodes, links, bsdf = _reset_material(mat)
    phys_uv = _uv_socket(nodes, "PhysUV", loc=(-1160, 160))
    shell_uv = _uv_socket(nodes, "ShellCoords", loc=(-1160, -120))
    sep_s = nodes.new("ShaderNodeSeparateXYZ")
    links.new(shell_uv, sep_s.inputs["Vector"])
    col, rough, nrm = _eval_rcc_nose_layer(nodes, links, phys_uv, sep_s.outputs["Y"])
    links.new(col, bsdf.inputs["Base Color"])
    _set_input(bsdf, "Metallic", 0.16)
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(nrm, bsdf.inputs["Normal"])
    _set_input(bsdf, "Specular IOR Level", 0.44)
    return mat


# ---------------------------------------------------------------------------
# Structural & Mechanical Hardware PBR Shaders (Collar, Hinges, Actuators, Seam)
# ---------------------------------------------------------------------------


def _populate_cnc_metal(
    mat: bpy.types.Material,
    *,
    base_dark: tuple[float, float, float, float],
    base_light: tuple[float, float, float, float],
    edge_silver: tuple[float, float, float, float] = (0.74, 0.78, 0.82, 1.0),
    rough_lo: float = 0.24,
    rough_hi: float = 0.36,
    edge_rough: float = 0.18,
    metallic_base: float = 0.88,
    wear_gain: float = 0.62,
    ao_dark: tuple[float, float, float, float] = (0.04, 0.045, 0.052, 1.0),
    ao_strength: float = 0.46,
    anisotropic: float = 0.40,
    bevel_radius: float = 0.0040,
    brushed: bool = True,
) -> bpy.types.Material:
    """Machined CNC aluminum / hard-anodized titanium with tight chamfer edge-burnishing."""
    nodes, links, bsdf = _reset_material(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-1200, 0)
    obj_vec = tc.outputs["Object"]

    if brushed:
        brush_vec = _scaled_vector(nodes, links, obj_vec, (3.0, 3.0, 34.0), loc=(-980, 120))
        grain = _tex_noise(nodes, links, brush_vec, scale=28.0, detail=8.0, roughness=0.62, loc=(-760, 120))
    else:
        grain = _tex_noise(nodes, links, obj_vec, scale=24.0, detail=6.0, roughness=0.60, loc=(-760, 120))
    micro = _tex_noise(nodes, links, obj_vec, scale=145.0, detail=6.0, roughness=0.60, loc=(-760, -80))

    albedo = _mix_rgba(nodes, links, "MIX", factor=grain, a=base_dark, b=base_light, loc=(-460, 120))

    edge_mask = _edge_wear_mask(
        nodes, links, obj_vec, bevel_radius=bevel_radius, wear_gain=wear_gain, noise_scale=52.0
    )
    albedo = _mix_rgba(nodes, links, "MIX", factor=edge_mask, a=albedo, b=edge_silver, loc=(-140, 140))

    ao_raw, dust_mask = _ao_crevice_mask(nodes, links, obj_vec, distance=0.060, from_min=0.16, from_max=0.84)
    ao_fac = _map_range(nodes, links, ao_raw, 0.12, 0.90, ao_strength, 0.0, loc=(-220, -200))
    albedo = _mix_rgba(nodes, links, "MIX", factor=ao_fac, a=albedo, b=ao_dark, loc=(40, 140))
    # Subtle dry soot/dust strictly in deep crevices (never orange rust)
    albedo = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", dust_mask, 0.18, clamp=True),
        a=albedo,
        b=(0.085, 0.084, 0.082, 1.0),
        loc=(180, 140),
    )

    rough_body = _map_range(nodes, links, grain, 0.22, 0.78, rough_lo, rough_hi, loc=(-240, -60))
    rough = _mix_float(nodes, links, factor=edge_mask, a=rough_body, b=edge_rough, loc=(20, -60))
    rough = _mix_float(
        nodes,
        links,
        factor=_math(nodes, links, "MULTIPLY", dust_mask, 0.25, clamp=True),
        a=rough,
        b=0.78,
        loc=(180, -60),
    )
    metallic = _mix_float(nodes, links, factor=edge_mask, a=metallic_base, b=0.95, loc=(80, -160))

    b1 = _bump(nodes, links, grain, strength=0.055 if brushed else 0.035, distance=0.0012, loc=(20, -300))
    b2 = _bump(nodes, links, micro, strength=0.025, distance=0.0007, normal_in=b1, loc=(180, -300))

    links.new(albedo, bsdf.inputs["Base Color"])
    links.new(metallic, bsdf.inputs["Metallic"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(b2, bsdf.inputs["Normal"])
    _set_input(bsdf, "Specular IOR Level", 0.55)
    if anisotropic > 0.0:
        _set_input(bsdf, "Anisotropic", anisotropic)
    return mat


def _populate_mos2_pin(mat: bpy.types.Material) -> bpy.types.Material:
    """Dark MoS2 dry-film lubricated hardened steel hinge pins & axles."""
    nodes, links, bsdf = _reset_material(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-960, 0)
    obj_vec = tc.outputs["Object"]

    turn_vec = _scaled_vector(nodes, links, obj_vec, (4.0, 62.0, 4.0), loc=(-740, 80))
    turn_n = _tex_noise(nodes, links, turn_vec, scale=26.0, detail=7.0, roughness=0.58, loc=(-520, 80))
    lube_n = _tex_noise(nodes, links, obj_vec, scale=20.0, detail=5.0, roughness=0.55, loc=(-520, -80))

    albedo = _mix_rgba(
        nodes, links, "MIX", factor=lube_n,
        a=(0.040, 0.045, 0.054, 1.0),
        b=(0.088, 0.095, 0.108, 1.0),
        loc=(-180, 80),
    )
    rough = _map_range(nodes, links, lube_n, 0.20, 0.80, 0.17, 0.26, loc=(-180, -60))
    normal = _bump(nodes, links, turn_n, strength=0.042, distance=0.0008, loc=(-120, -220))

    links.new(albedo, bsdf.inputs["Base Color"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(normal, bsdf.inputs["Normal"])
    _set_input(bsdf, "Metallic", 0.94)
    _set_input(bsdf, "Specular IOR Level", 0.58)
    _set_input(bsdf, "Anisotropic", 0.38)
    return mat


def _populate_chrome_piston(
    mat: bpy.types.Material,
    *,
    dark_dlc: bool = False,
) -> bpy.types.Material:
    """Mirror-chrome (or sleek DLC black-chrome for DarkThermal) telescoping actuator piston rod."""
    nodes, links, bsdf = _reset_material(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-880, 0)
    obj_vec = tc.outputs["Object"]

    streak_vec = _scaled_vector(nodes, links, obj_vec, (44.0, 44.0, 3.0), loc=(-660, 0))
    streaks = _tex_noise(nodes, links, streak_vec, scale=32.0, detail=5.0, roughness=0.50, loc=(-440, 0))

    base_col = (0.14, 0.16, 0.19, 1.0) if dark_dlc else (0.78, 0.81, 0.85, 1.0)
    rough = _map_range(nodes, links, streaks, 0.25, 0.75, 0.055 if not dark_dlc else 0.11, 0.095 if not dark_dlc else 0.17, loc=(-160, 0))
    normal = _bump(nodes, links, streaks, strength=0.015, distance=0.0004, loc=(-160, -160))

    _set_input(bsdf, "Base Color", base_col)
    _set_input(bsdf, "Metallic", 0.98)
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(normal, bsdf.inputs["Normal"])
    _set_input(bsdf, "Specular IOR Level", 0.62)
    _set_input(bsdf, "Coat Weight", 0.22)
    _set_input(bsdf, "Coat Roughness", 0.05)
    return mat


def _populate_braided_stainless_hose(mat: bpy.types.Material) -> bpy.types.Material:
    """Woven 316L braided stainless-steel hydraulic flex hose with crisp crisscross wire weave."""
    nodes, links, bsdf = _reset_material(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-1040, 0)
    obj_vec = tc.outputs["Object"]

    # Two orthogonal 45-degree wave textures creating authentic braided stainless overbraid mesh
    w1 = nodes.new("ShaderNodeTexWave")
    w1.wave_type = "BANDS"
    w1.bands_direction = "DIAGONAL"
    w1.wave_profile = "SIN"
    w1.location = (-740, 140)
    w1.inputs["Scale"].default_value = 92.0
    w1.inputs["Distortion"].default_value = 1.2
    w1.inputs["Detail"].default_value = 2.0
    links.new(obj_vec, w1.inputs["Vector"])

    # Mirror X for opposite diagonal strand family
    neg_vec = _scaled_vector(nodes, links, obj_vec, (-1.0, 1.0, 1.0), loc=(-900, -140))
    w2 = nodes.new("ShaderNodeTexWave")
    w2.wave_type = "BANDS"
    w2.bands_direction = "DIAGONAL"
    w2.wave_profile = "SIN"
    w2.location = (-740, -140)
    w2.inputs["Scale"].default_value = 92.0
    w2.inputs["Distortion"].default_value = 1.2
    w2.inputs["Detail"].default_value = 2.0
    links.new(neg_vec, w2.inputs["Vector"])

    weave = _math(nodes, links, "MAXIMUM", w1.outputs["Fac"], w2.outputs["Fac"], clamp=True, loc=(-460, 20))
    albedo = _mix_rgba(
        nodes, links, "MIX", factor=weave,
        a=(0.14, 0.16, 0.19, 1.0),
        b=(0.64, 0.68, 0.72, 1.0),
        loc=(-140, 100),
    )
    rough = _map_range(nodes, links, weave, 0.0, 1.0, 0.42, 0.19, loc=(-140, -60))
    normal = _bump(nodes, links, weave, strength=0.45, distance=0.0018, loc=(-80, -220))

    links.new(albedo, bsdf.inputs["Base Color"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(normal, bsdf.inputs["Normal"])
    _set_input(bsdf, "Metallic", 0.94)
    _set_input(bsdf, "Specular IOR Level", 0.58)
    return mat


def _populate_elastomer_wiper(mat: bpy.types.Material) -> bpy.types.Material:
    """Molded matte dark EPDM elastomer rod wiper boot (zero edge-split, fine rubber stipple)."""
    nodes, links, bsdf = _reset_material(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-900, 0)
    obj_vec = tc.outputs["Object"]

    stipple = _tex_noise(nodes, links, obj_vec, scale=180.0, detail=7.0, roughness=0.72, loc=(-620, 40))
    mottle = _tex_noise(nodes, links, obj_vec, scale=18.0, detail=4.0, roughness=0.55, loc=(-620, -120))
    ao_raw, _ = _ao_crevice_mask(nodes, links, obj_vec, distance=0.025, from_min=0.15, from_max=0.85)

    col = _mix_rgba(
        nodes, links, "MIX", factor=mottle,
        a=(0.018, 0.020, 0.023, 1.0),
        b=(0.038, 0.041, 0.046, 1.0),
        loc=(-240, 80),
    )
    col = _mix_rgba(
        nodes, links, "MIX",
        factor=_map_range(nodes, links, ao_raw, 0.10, 0.85, 0.55, 0.0),
        a=col, b=(0.008, 0.009, 0.010, 1.0), loc=(-20, 80),
    )
    rough = _map_range(nodes, links, stipple, 0.20, 0.80, 0.68, 0.84, loc=(-120, -60))
    normal = _bump(nodes, links, stipple, strength=0.08, distance=0.0008, loc=(-80, -220))

    links.new(col, bsdf.inputs["Base Color"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(normal, bsdf.inputs["Normal"])
    _set_input(bsdf, "Metallic", 0.0)
    _set_input(bsdf, "Specular IOR Level", 0.28)
    return mat


def _populate_graphite_rope(mat: bpy.types.Material) -> bpy.types.Material:
    """Dark braided graphite / Inconel thermal rope seal seated in the labyrinth seam groove."""
    nodes, links, bsdf = _reset_material(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-1040, 0)
    obj_vec = tc.outputs["Object"]

    w1 = nodes.new("ShaderNodeTexWave")
    w1.wave_type = "BANDS"
    w1.bands_direction = "DIAGONAL"
    w1.location = (-740, 120)
    w1.inputs["Scale"].default_value = 68.0
    w1.inputs["Distortion"].default_value = 2.0
    w1.inputs["Detail"].default_value = 4.0
    links.new(obj_vec, w1.inputs["Vector"])

    neg_vec = _scaled_vector(nodes, links, obj_vec, (1.0, -1.0, 1.0), loc=(-900, -120))
    w2 = nodes.new("ShaderNodeTexWave")
    w2.wave_type = "BANDS"
    w2.bands_direction = "DIAGONAL"
    w2.location = (-740, -120)
    w2.inputs["Scale"].default_value = 68.0
    w2.inputs["Distortion"].default_value = 2.0
    w2.inputs["Detail"].default_value = 4.0
    links.new(neg_vec, w2.inputs["Vector"])

    braid = _math(nodes, links, "MAXIMUM", w1.outputs["Fac"], w2.outputs["Fac"], clamp=True, loc=(-460, 0))
    fiber = _tex_noise(nodes, links, obj_vec, scale=140.0, detail=6.0, roughness=0.70, loc=(-460, -180))

    albedo = _mix_rgba(
        nodes, links, "MIX", factor=braid,
        a=(0.012, 0.013, 0.016, 1.0),
        b=(0.056, 0.060, 0.068, 1.0),
        loc=(-140, 80),
    )
    rough = _map_range(nodes, links, braid, 0.0, 1.0, 0.78, 0.48, loc=(-140, -60))
    b1 = _bump(nodes, links, braid, strength=0.62, distance=0.0022, loc=(-120, -240))
    b2 = _bump(nodes, links, fiber, strength=0.14, distance=0.0008, normal_in=b1, loc=(60, -240))

    links.new(albedo, bsdf.inputs["Base Color"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(b2, bsdf.inputs["Normal"])
    _set_input(bsdf, "Metallic", 0.30)
    _set_input(bsdf, "Specular IOR Level", 0.38)
    return mat


def _populate_interior_liner(mat: bpy.types.Material) -> bpy.types.Material:
    """Dark acoustic/thermal woven interior fairing bay liner with crisp rib-pocket AO."""
    nodes, links, bsdf = _reset_material(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-1040, 0)
    obj_vec = tc.outputs["Object"]

    tex = _tex_noise(nodes, links, obj_vec, scale=26.0, detail=7.0, roughness=0.65, loc=(-720, 80))
    weave = _tex_noise(nodes, links, obj_vec, scale=140.0, detail=6.0, roughness=0.62, loc=(-720, -80))
    ao_raw, _ = _ao_crevice_mask(nodes, links, obj_vec, distance=0.11, from_min=0.15, from_max=0.88)

    col = _mix_rgba(
        nodes, links, "MIX", factor=tex,
        a=(0.042, 0.048, 0.058, 1.0),
        b=(0.068, 0.076, 0.090, 1.0),
        loc=(-320, 80),
    )
    col = _mix_rgba(
        nodes, links, "MIX",
        factor=_map_range(nodes, links, ao_raw, 0.12, 0.90, 0.58, 0.0),
        a=col, b=(0.015, 0.018, 0.022, 1.0), loc=(-60, 80),
    )
    rough = _map_range(nodes, links, tex, 0.20, 0.80, 0.58, 0.74, loc=(-120, -60))
    normal = _bump(nodes, links, weave, strength=0.07, distance=0.0010, loc=(-80, -220))

    links.new(col, bsdf.inputs["Base Color"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(normal, bsdf.inputs["Normal"])
    _set_input(bsdf, "Metallic", 0.18)
    _set_input(bsdf, "Specular IOR Level", 0.36)
    return mat


def _populate_gold_anodize(mat: bpy.types.Material) -> bpy.types.Material:
    """Anodized aerospace gold for hydraulic fittings, alignment rollers & umbilical sockets."""
    nodes, links, bsdf = _reset_material(mat)
    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-860, 0)
    obj_vec = tc.outputs["Object"]
    grain = _tex_noise(nodes, links, obj_vec, scale=45.0, detail=6.0, roughness=0.55, loc=(-560, 40))

    albedo = _mix_rgba(
        nodes, links, "MIX", factor=grain,
        a=(0.64, 0.38, 0.08, 1.0),
        b=(0.86, 0.56, 0.14, 1.0),
        loc=(-180, 60),
    )
    rough = _map_range(nodes, links, grain, 0.20, 0.80, 0.17, 0.26, loc=(-180, -80))
    normal = _bump(nodes, links, grain, strength=0.03, distance=0.0006, loc=(-120, -220))

    links.new(albedo, bsdf.inputs["Base Color"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(normal, bsdf.inputs["Normal"])
    _set_input(bsdf, "Metallic", 0.95)
    _set_input(bsdf, "Specular IOR Level", 0.58)
    return mat


def _populate_work_light(mat: bpy.types.Material) -> bpy.types.Material:
    nodes, links, bsdf = _reset_material(mat)
    _set_input(bsdf, "Base Color", (1.0, 0.95, 0.84, 1.0))
    _set_input(bsdf, "Roughness", 0.18)
    _set_input(bsdf, "Emission Color", (1.0, 0.92, 0.74, 1.0))
    _set_input(bsdf, "Emission Strength", 4.2)
    return mat


def _populate_ref_tank(mat: bpy.types.Material) -> bpy.types.Material:
    nodes, links, bsdf = _reset_material(mat)
    _set_input(bsdf, "Base Color", (0.065, 0.072, 0.084, 1.0))
    _set_input(bsdf, "Metallic", 0.25)
    _set_input(bsdf, "Roughness", 0.62)
    return mat


# ---------------------------------------------------------------------------
# Public Material Library & Live B9PartSwitch Finish Switcher
# ---------------------------------------------------------------------------


def create_phase2_materials(
    finish: FinishName = "StarshipTPS",
    *,
    name_prefix: str = "",
    radius_m: float = 1.875,
    s_og_total: float = 4.25,
    barrel_master_m: float | None = None,
) -> dict[str, bpy.types.Material]:
    """Create the complete Phase 2 Cycles PBR material dictionary for an RHF assembly."""
    keys = (
        "shell_dorsal",
        "shell_windward",
        "shell_nose_rcc",
        "collar_alu",
        "orthogrid_alu",
        "liner_dark",
        "ti_forged",
        "pin_mos2",
        "chrome",
        "braided_hose",
        "elastomer_wiper",
        "graphite",
        "gold",
        "steel",
        "work_light",
        "ref_tank",
    )
    mats = {k: bpy.data.materials.new(f"{name_prefix}RHF_PBR_{k}") for k in keys}
    # Persist physical fairing dimensions on the dorsal shell datablock so live finish swaps scale parametrically
    mats["shell_dorsal"]["rhf_radius_m"] = float(radius_m)
    mats["shell_dorsal"]["rhf_s_og_total"] = float(s_og_total)
    if barrel_master_m is not None:
        mats["shell_dorsal"]["rhf_barrel_master_m"] = float(barrel_master_m)
    bev_scale = max(0.75, min(1.85, radius_m / 1.875))

    # Static interior / functional shaders shared across finishes
    _populate_cnc_metal(
        mats["orthogrid_alu"],
        base_dark=(0.36, 0.39, 0.43, 1.0),
        base_light=(0.54, 0.57, 0.62, 1.0),
        rough_lo=0.28,
        rough_hi=0.40,
        wear_gain=0.45,
        bevel_radius=0.0035 * bev_scale,
    )
    _populate_interior_liner(mats["liner_dark"])
    _populate_mos2_pin(mats["pin_mos2"])
    _populate_braided_stainless_hose(mats["braided_hose"])
    _populate_elastomer_wiper(mats["elastomer_wiper"])
    _populate_graphite_rope(mats["graphite"])
    _populate_gold_anodize(mats["gold"])
    _populate_cnc_metal(
        mats["steel"],
        base_dark=(0.52, 0.55, 0.59, 1.0),
        base_light=(0.72, 0.75, 0.79, 1.0),
        edge_silver=(0.84, 0.87, 0.90, 1.0),
        rough_lo=0.16,
        rough_hi=0.25,
        edge_rough=0.13,
        metallic_base=0.95,
        wear_gain=0.38,
        bevel_radius=0.0030 * bev_scale,
    )
    _populate_work_light(mats["work_light"])
    _populate_ref_tank(mats["ref_tank"])

    # Populate finish-dependent exterior & hardware shaders
    apply_finish_variant(
        finish, mats, radius_m=radius_m, s_og_total=s_og_total, barrel_master_m=barrel_master_m
    )
    return mats


def apply_finish_variant(
    finish: FinishName,
    mats: dict[str, bpy.types.Material],
    *,
    radius_m: float | None = None,
    s_og_total: float | None = None,
    barrel_master_m: float | None = None,
) -> None:
    """Switch all exterior shell & hardware shaders in-place to one of the 5 B9PartSwitch finishes."""
    r_m = float(radius_m if radius_m is not None else mats["shell_dorsal"].get("rhf_radius_m", 1.875))
    s_og = float(s_og_total if s_og_total is not None else mats["shell_dorsal"].get("rhf_s_og_total", 4.25))
    bm_raw = barrel_master_m if barrel_master_m is not None else mats["shell_dorsal"].get("rhf_barrel_master_m", None)
    b_m = float(bm_raw) if bm_raw is not None else None
    bev_scale = max(0.75, min(1.85, r_m / 1.875))

    if finish == "StarshipTPS":
        _populate_unified_tps_shell(
            mats["shell_dorsal"],
            skin_kind="stainless",
            tps_mode="dorsal_bleed",
            radius_m=r_m,
            s_og_total=s_og,
            barrel_master_m=b_m,
        )
        _populate_unified_tps_shell(
            mats["shell_windward"],
            skin_kind="none",
            tps_mode="windward_full",
            radius_m=r_m,
            s_og_total=s_og,
            barrel_master_m=b_m,
        )
        _populate_rcc_nose_cap(mats["shell_nose_rcc"])
        _populate_cnc_metal(
            mats["collar_alu"],
            base_dark=(0.28, 0.31, 0.35, 1.0),
            base_light=(0.43, 0.46, 0.51, 1.0),
            rough_lo=0.29,
            rough_hi=0.40,
            metallic_base=0.86,
            wear_gain=0.52,
            bevel_radius=0.0040 * bev_scale,
        )
        _populate_cnc_metal(
            mats["ti_forged"],
            base_dark=(0.075, 0.085, 0.100, 1.0),
            base_light=(0.125, 0.138, 0.156, 1.0),
            edge_silver=(0.74, 0.78, 0.83, 1.0),
            rough_lo=0.34,
            rough_hi=0.45,
            edge_rough=0.18,
            metallic_base=0.86,
            wear_gain=0.84,
            bevel_radius=0.0040 * bev_scale,
            brushed=False,
        )
        _populate_chrome_piston(mats["chrome"], dark_dlc=False)

    elif finish == "ReStockWhite":
        _populate_unified_tps_shell(
            mats["shell_dorsal"],
            skin_kind="restock_white",
            tps_mode="dorsal_bleed",
            radius_m=r_m,
            s_og_total=s_og,
            barrel_master_m=b_m,
        )
        _populate_unified_tps_shell(
            mats["shell_windward"],
            skin_kind="none",
            tps_mode="windward_full",
            radius_m=r_m,
            s_og_total=s_og,
            barrel_master_m=b_m,
        )
        _populate_rcc_nose_cap(mats["shell_nose_rcc"])
        # ReStock satin light-grey composite/aluminum flange collar matching restock-fueltank-375-2.dds
        _populate_cnc_metal(
            mats["collar_alu"],
            base_dark=(0.38, 0.40, 0.42, 1.0),
            base_light=(0.52, 0.54, 0.56, 1.0),
            rough_lo=0.35,
            rough_hi=0.45,
            metallic_base=0.72,
            wear_gain=0.45,
            bevel_radius=0.0040 * bev_scale,
        )
        _populate_cnc_metal(
            mats["ti_forged"],
            base_dark=(0.085, 0.095, 0.110, 1.0),
            base_light=(0.140, 0.152, 0.170, 1.0),
            edge_silver=(0.72, 0.76, 0.80, 1.0),
            rough_lo=0.36,
            rough_hi=0.46,
            edge_rough=0.20,
            metallic_base=0.84,
            wear_gain=0.78,
            bevel_radius=0.0040 * bev_scale,
            brushed=False,
        )
        _populate_chrome_piston(mats["chrome"], dark_dlc=False)

    elif finish == "ReStockClean":
        _populate_restock_clean_shell(
            mats["shell_dorsal"], radius_m=r_m, s_og_total=s_og, barrel_master_m=b_m
        )
        _populate_restock_clean_shell(
            mats["shell_windward"], radius_m=r_m, s_og_total=s_og, barrel_master_m=b_m
        )
        _populate_restock_clean_shell(
            mats["shell_nose_rcc"], radius_m=r_m, s_og_total=s_og, barrel_master_m=b_m
        )
        _populate_cnc_metal(
            mats["collar_alu"],
            base_dark=(0.38, 0.40, 0.42, 1.0),
            base_light=(0.52, 0.54, 0.56, 1.0),
            rough_lo=0.35,
            rough_hi=0.45,
            metallic_base=0.72,
            wear_gain=0.45,
            bevel_radius=0.0040 * bev_scale,
        )
        _populate_cnc_metal(
            mats["ti_forged"],
            base_dark=(0.085, 0.095, 0.110, 1.0),
            base_light=(0.140, 0.152, 0.170, 1.0),
            edge_silver=(0.72, 0.76, 0.80, 1.0),
            rough_lo=0.36,
            rough_hi=0.46,
            edge_rough=0.20,
            metallic_base=0.84,
            wear_gain=0.78,
            bevel_radius=0.0040 * bev_scale,
            brushed=False,
        )
        _populate_chrome_piston(mats["chrome"], dark_dlc=False)

    elif finish == "DarkThermal":
        _populate_unified_tps_shell(
            mats["shell_dorsal"],
            skin_kind="none",
            tps_mode="dark_full",
            radius_m=r_m,
            s_og_total=s_og,
            barrel_master_m=b_m,
        )
        _populate_unified_tps_shell(
            mats["shell_windward"],
            skin_kind="none",
            tps_mode="dark_full",
            radius_m=r_m,
            s_og_total=s_og,
            barrel_master_m=b_m,
        )
        _populate_rcc_nose_cap(mats["shell_nose_rcc"])
        # Hard-anodized dark charcoal titanium collar & hinges matching Dark Thermal ALR-37 / Big-S!
        _populate_cnc_metal(
            mats["collar_alu"],
            base_dark=(0.042, 0.046, 0.054, 1.0),
            base_light=(0.072, 0.078, 0.088, 1.0),
            edge_silver=(0.66, 0.70, 0.75, 1.0),
            rough_lo=0.32,
            rough_hi=0.42,
            metallic_base=0.84,
            wear_gain=0.80,
            ao_dark=(0.010, 0.012, 0.015, 1.0),
            bevel_radius=0.0040 * bev_scale,
        )
        _populate_cnc_metal(
            mats["ti_forged"],
            base_dark=(0.028, 0.032, 0.038, 1.0),
            base_light=(0.052, 0.058, 0.068, 1.0),
            edge_silver=(0.68, 0.72, 0.78, 1.0),
            rough_lo=0.30,
            rough_hi=0.40,
            edge_rough=0.18,
            metallic_base=0.86,
            wear_gain=0.88,
            ao_dark=(0.008, 0.010, 0.012, 1.0),
            bevel_radius=0.0040 * bev_scale,
            brushed=False,
        )
        _populate_chrome_piston(mats["chrome"], dark_dlc=True)

    elif finish == "BareStainless":
        _populate_brushed_stainless_shell(
            mats["shell_dorsal"],
            radius_m=r_m,
            barrel_master_m=b_m,
            show_rivets=True,
            show_hatches=True,
        )
        _populate_brushed_stainless_shell(
            mats["shell_windward"],
            radius_m=r_m,
            barrel_master_m=b_m,
            show_rivets=True,
            show_hatches=True,
        )
        _populate_brushed_stainless_shell(
            mats["shell_nose_rcc"],
            radius_m=r_m,
            barrel_master_m=b_m,
            show_rivets=False,
            show_hatches=False,
        )
        # Satin machined 7075-T6 aluminum collar + raw brushed Ti-6Al-4V knuckles (Flight Metal ALR match!)
        _populate_cnc_metal(
            mats["collar_alu"],
            base_dark=(0.34, 0.37, 0.41, 1.0),
            base_light=(0.50, 0.53, 0.57, 1.0),
            rough_lo=0.28,
            rough_hi=0.38,
            metallic_base=0.88,
            wear_gain=0.45,
            bevel_radius=0.0040 * bev_scale,
        )
        _populate_cnc_metal(
            mats["ti_forged"],
            base_dark=(0.24, 0.26, 0.29, 1.0),
            base_light=(0.36, 0.39, 0.43, 1.0),
            edge_silver=(0.78, 0.82, 0.86, 1.0),
            rough_lo=0.28,
            rough_hi=0.38,
            edge_rough=0.18,
            metallic_base=0.88,
            wear_gain=0.68,
            bevel_radius=0.0040 * bev_scale,
            brushed=True,
        )
        _populate_chrome_piston(mats["chrome"], dark_dlc=False)
    else:
        raise ValueError(f"Unknown finish variant: {finish!r}")
