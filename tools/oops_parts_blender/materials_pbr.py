"""Procedural Cycles PBR shader library for OOPS ALR Landing Rings (Blender 4.2.9 LTS).

Zero external image texture dependencies: every aerospace finish, CNC brushed grain,
hard-anodized titanium edge burnishing, MoS2 dry-lube pin sheen, molded EPDM rubber
micro-stipple + regolith crease dust, restrained crinkled amber-gold Kapton foil, and
subtle vacuum-plume heat temper tint is built from native Blender 4.2 Cycles shader nodes.

Blender 4.2 compatibility notes:
  - Uses Principled BSDF 4.x socket names (``Specular IOR Level``, ``Coat Weight``,
    ``Coat Roughness``, ``Anisotropic``).
  - Uses ``ShaderNodeMix`` (``data_type='RGBA'`` / ``'FLOAT'``) rather than deprecated
    ``ShaderNodeMixRGB``.
  - Uses ``ShaderNodeTexNoise`` rather than removed ``ShaderNodeTexMusgrave``.
"""

from __future__ import annotations

import bpy  # type: ignore[import-not-found]


# ---------------------------------------------------------------------------
# Low-level Blender 4.2 node-graph helpers
# ---------------------------------------------------------------------------


def _new_material(name: str) -> tuple[bpy.types.Material, bpy.types.Nodes, bpy.types.NodeLinks, bpy.types.Node]:
    """Create a fresh node-based material returning ``(mat, nodes, links, bsdf)``."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (260, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat, nodes, links, bsdf


def _set_input(node: bpy.types.Node, name: str, value: object) -> None:
    if name in node.inputs:
        node.inputs[name].default_value = value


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
    """Blender 4.2 ShaderNodeMix (RGBA) returning its Result color socket."""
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
    """Blender 4.2 ShaderNodeMix (FLOAT) returning its Result float socket."""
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


def _map_range(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    val_socket: bpy.types.NodeSocket,
    from_min: float,
    from_max: float,
    to_min: float,
    to_max: float,
    *,
    loc: tuple[float, float] = (0, 0),
) -> bpy.types.NodeSocket:
    mr = nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    mr.location = loc
    mr.inputs["From Min"].default_value = from_min
    mr.inputs["From Max"].default_value = from_max
    mr.inputs["To Min"].default_value = to_min
    mr.inputs["To Max"].default_value = to_max
    links.new(val_socket, mr.inputs["Value"])
    return mr.outputs["Result"]


def _math(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    op: str,
    a: float | bpy.types.NodeSocket,
    b: float | bpy.types.NodeSocket,
    *,
    clamp: bool = True,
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
    if isinstance(b, (int, float)):
        n.inputs[1].default_value = float(b)
    else:
        links.new(b, n.inputs[1])
    return n.outputs["Value"]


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


def _edge_wear_mask(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    obj_vec: bpy.types.NodeSocket,
    *,
    bevel_radius: float = 0.0032,
    wear_gain: float = 0.85,
    noise_scale: float = 42.0,
    loc_x: float = -600,
) -> bpy.types.NodeSocket:
    """Procedural chamfer/edge burnishing mask combining Bevel dot-normal + Pointiness + breakup noise."""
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

    # 1 - dot(N, N_bevel) peaks strictly on sharp machined edges & chamfers (ignores smooth barrels)
    bevel_edge = _math(nodes, links, "SUBTRACT", 1.0, dot.outputs["Value"], loc=(loc_x + 60, 180))
    bevel_mask = _map_range(nodes, links, bevel_edge, 0.065, 0.28, 0.0, 1.0, loc=(loc_x + 200, 180))

    # Pointiness picks up true sharp convex corners without brightening smooth cylindrical faces
    pointy_mask = _map_range(
        nodes, links, geom.outputs["Pointiness"], 0.545, 0.63, 0.0, 0.36, loc=(loc_x + 200, 320)
    )
    raw_edge = _math(nodes, links, "MAXIMUM", bevel_mask, pointy_mask, loc=(loc_x + 360, 240))

    # Break up uniform edges organically with multi-scale noise
    breakup = _tex_noise(
        nodes, links, obj_vec, scale=noise_scale, detail=6.0, roughness=0.65, loc=(loc_x + 180, 40)
    )
    breakup_mod = _map_range(nodes, links, breakup, 0.25, 0.78, 0.35, 1.0, loc=(loc_x + 340, 40))
    masked = _math(nodes, links, "MULTIPLY", raw_edge, breakup_mod, loc=(loc_x + 500, 180))
    return _math(nodes, links, "MULTIPLY", masked, wear_gain, loc=(loc_x + 640, 180))


def _ao_crevice_mask(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    obj_vec: bpy.types.NodeSocket,
    *,
    distance: float = 0.045,
    from_min: float = 0.20,
    from_max: float = 0.88,
    noise_scale: float = 34.0,
    loc_x: float = -520,
) -> tuple[bpy.types.NodeSocket, bpy.types.NodeSocket]:
    """Return ``(ao_raw, crevice_dust_mask)`` where ``crevice_dust_mask`` peaks inside concave corners."""
    ao = nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 16
    ao.inside = False
    ao.only_local = True
    ao.location = (loc_x, -260)
    ao.inputs["Distance"].default_value = distance

    inv_ao = _math(nodes, links, "SUBTRACT", 1.0, ao.outputs["AO"], loc=(loc_x + 180, -260))
    crevice = _map_range(nodes, links, inv_ao, from_min, from_max, 0.0, 1.0, loc=(loc_x + 340, -260))
    dust_noise = _tex_noise(
        nodes, links, obj_vec, scale=noise_scale, detail=7.0, roughness=0.68, loc=(loc_x + 180, -400)
    )
    dust_mod = _map_range(nodes, links, dust_noise, 0.22, 0.82, 0.35, 1.0, loc=(loc_x + 340, -400))
    dust_mask = _math(nodes, links, "MULTIPLY", crevice, dust_mod, loc=(loc_x + 500, -320))
    return ao.outputs["AO"], dust_mask


def _bump(
    nodes: bpy.types.Nodes,
    links: bpy.types.NodeLinks,
    height_socket: bpy.types.NodeSocket,
    *,
    strength: float = 0.08,
    distance: float = 0.0015,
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


# ---------------------------------------------------------------------------
# Individual aerospace PBR shader builders
# ---------------------------------------------------------------------------


def _clamp_detail_scale(detail_scale: float) -> tuple[float, float]:
    """Return ``(ds, inv_ds)`` clamped to ``[0.35, 1.5]`` (exact ``(1.0, 1.0)`` when ``1.0``)."""
    ds = max(0.35, min(1.5, float(detail_scale)))
    return ds, 1.0 / ds


def _populate_alum_cnc(
    mat: bpy.types.Material,
    *,
    base_dark: tuple[float, float, float, float],
    base_light: tuple[float, float, float, float],
    dust_color: tuple[float, float, float, float],
    dust_strength: float = 0.38,
    rough_lo: float = 0.23,
    rough_hi: float = 0.35,
    anisotropic: float = 0.45,
    edge_color: tuple[float, float, float, float] = (0.76, 0.79, 0.83, 1.0),
    wear_gain: float = 0.42,
    ao_dark_color: tuple[float, float, float, float] = (0.12, 0.13, 0.15, 1.0),
    ao_strength: float = 0.48,
    metallic_base: float = 0.90,
    detail_scale: float = 1.0,
) -> bpy.types.Material:
    """Populate a CNC Brushed 7075-T6 Aluminum (or dark-anodized gunmetal) PBR shader."""
    ds, inv_ds = _clamp_detail_scale(detail_scale)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (260, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-1100, 0)
    obj_vec = tc.outputs["Object"]

    # Stretched directional brushed grain + subtle CNC machining swirl
    brush_vec = _scaled_vector(nodes, links, obj_vec, (3.0, 3.0, 42.0), loc=(-900, 80))
    brush_fac = _tex_noise(nodes, links, brush_vec, scale=36.0 * inv_ds, detail=8.0, roughness=0.62, loc=(-700, 80))
    micro_fac = _tex_noise(nodes, links, obj_vec, scale=155.0 * inv_ds, detail=6.0, roughness=0.58, loc=(-700, -80))

    # Base color from brushed grain
    albedo = _mix_rgba(nodes, links, "MIX", factor=brush_fac, a=base_dark, b=base_light, loc=(-420, 80))

    # Brighter raw-machined chamfer edges (restrained to prevent specular washout)
    edge_mask = _edge_wear_mask(
        nodes, links, obj_vec, bevel_radius=0.0035 * ds, wear_gain=wear_gain, noise_scale=56.0 * inv_ds
    )
    albedo = _mix_rgba(
        nodes, links, "MIX", factor=edge_mask, a=albedo, b=edge_color, loc=(-180, 120)
    )

    # Deeper AO pocket shadowing + fine dry regolith dust inside rib roots & bolt counterbores
    ao_raw, dust_mask = _ao_crevice_mask(
        nodes, links, obj_vec, distance=0.065 * ds, from_min=0.16, from_max=0.82, noise_scale=38.0 * inv_ds
    )
    ao_darken = _map_range(nodes, links, ao_raw, 0.12, 0.90, ao_strength, 0.0, loc=(-240, -180))
    albedo = _mix_rgba(
        nodes, links, "MIX", factor=ao_darken, a=albedo, b=ao_dark_color, loc=(-40, 60)
    )
    albedo = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", dust_mask, dust_strength, loc=(-80, -240)),
        a=albedo,
        b=dust_color,
        loc=(80, 80),
    )

    # Roughness: brushed variation + matte dust increase in crevices
    rough_base = _map_range(nodes, links, brush_fac, 0.25, 0.78, rough_lo, rough_hi, loc=(-260, -40))
    rough_micro = _map_range(nodes, links, micro_fac, 0.0, 1.0, -0.025, 0.025, loc=(-260, -130))
    rough = _math(nodes, links, "ADD", rough_base, rough_micro, loc=(-80, -60))
    rough = _mix_float(
        nodes,
        links,
        factor=_math(nodes, links, "MULTIPLY", dust_mask, dust_strength * 0.9, loc=(-40, -140)),
        a=rough,
        b=0.82,
        loc=(80, -60),
    )

    # Metallic drops slightly in dusty crevices so dust looks dry & matte
    metallic = _mix_float(
        nodes,
        links,
        factor=_math(nodes, links, "MULTIPLY", dust_mask, dust_strength * 0.85, loc=(-40, -200)),
        a=metallic_base,
        b=0.22,
        loc=(80, -160),
    )

    # Crisp dual-layer brushed + micro-machining bump
    b1 = _bump(nodes, links, brush_fac, strength=0.078, distance=0.0014 * ds, loc=(-80, -320))
    b2 = _bump(nodes, links, micro_fac, strength=0.032, distance=0.0008 * ds, normal_in=b1, loc=(80, -320))

    links.new(albedo, bsdf.inputs["Base Color"])
    links.new(metallic, bsdf.inputs["Metallic"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(b2, bsdf.inputs["Normal"])
    _set_input(bsdf, "Specular IOR Level", 0.55)
    _set_input(bsdf, "Anisotropic", anisotropic)
    return mat


def _build_alum_cnc(
    name: str,
    *,
    base_dark: tuple[float, float, float, float],
    base_light: tuple[float, float, float, float],
    dust_color: tuple[float, float, float, float],
    dust_strength: float = 0.38,
    rough_lo: float = 0.23,
    rough_hi: float = 0.35,
    anisotropic: float = 0.45,
    edge_color: tuple[float, float, float, float] = (0.76, 0.79, 0.83, 1.0),
    wear_gain: float = 0.42,
    ao_dark_color: tuple[float, float, float, float] = (0.12, 0.13, 0.15, 1.0),
    ao_strength: float = 0.48,
    metallic_base: float = 0.90,
    detail_scale: float = 1.0,
) -> bpy.types.Material:
    """Create a CNC Brushed 7075-T6 Aluminum (or dark-anodized gunmetal) shader."""
    mat = bpy.data.materials.new(name=name)
    return _populate_alum_cnc(
        mat,
        base_dark=base_dark,
        base_light=base_light,
        dust_color=dust_color,
        dust_strength=dust_strength,
        rough_lo=rough_lo,
        rough_hi=rough_hi,
        anisotropic=anisotropic,
        edge_color=edge_color,
        wear_gain=wear_gain,
        ao_dark_color=ao_dark_color,
        ao_strength=ao_strength,
        metallic_base=metallic_base,
        detail_scale=detail_scale,
    )


def _populate_titanium_anodized(
    mat: bpy.types.Material,
    *,
    body_dark: tuple[float, float, float, float],
    body_light: tuple[float, float, float, float],
    edge_silver: tuple[float, float, float, float],
    rough_lo: float = 0.43,
    rough_hi: float = 0.52,
    edge_rough: float = 0.22,
    wear_gain: float = 0.88,
    heat_tint: bool = False,
    brushed: bool = False,
    metallic_base: float = 0.84,
    anisotropic: float = 0.0,
    ao_dark_color: tuple[float, float, float, float] = (0.018, 0.020, 0.024, 1.0),
    ao_strength: float = 0.45,
    detail_scale: float = 1.0,
    heat_z_range: tuple[float, float] = (-0.06, 0.14),
) -> bpy.types.Material:
    """Populate a titanium/dark-aluminum PBR node tree (anodized charcoal or brushed satin metal)."""
    ds, inv_ds = _clamp_detail_scale(detail_scale)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (260, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-1160, 0)
    obj_vec = tc.outputs["Object"]

    mottle = _tex_noise(nodes, links, obj_vec, scale=18.0 * inv_ds, detail=6.0, roughness=0.60, loc=(-860, 60))
    micro = _tex_noise(nodes, links, obj_vec, scale=210.0 * inv_ds, detail=7.0, roughness=0.65, loc=(-860, -120))

    if brushed:
        brush_vec = _scaled_vector(nodes, links, obj_vec, (3.5, 3.5, 44.0), loc=(-1020, 160))
        brush_fac = _tex_noise(
            nodes, links, brush_vec, scale=38.0 * inv_ds, detail=8.0, roughness=0.60, loc=(-820, 180)
        )
        surface_fac = _mix_float(nodes, links, factor=0.68, a=mottle, b=brush_fac, loc=(-660, 100))
    else:
        brush_fac = None
        surface_fac = mottle

    albedo = _mix_rgba(nodes, links, "MIX", factor=surface_fac, a=body_dark, b=body_light, loc=(-560, 60))

    # Optional subtle straw-gold / temper-blue nozzle plume heat tint on lower clevises
    if heat_tint:
        geom = nodes.new("ShaderNodeNewGeometry")
        geom.location = (-960, -340)
        sep = nodes.new("ShaderNodeSeparateXYZ")
        sep.location = (-780, -340)
        links.new(geom.outputs["Position"], sep.inputs["Vector"])

        # Heat gradient strongest near lower Z (nozzle-facing underside) fading cleanly across heat_z_range
        z_heat = _map_range(
            nodes, links, sep.outputs["Z"], heat_z_range[0], heat_z_range[1], 1.0, 0.0, loc=(-580, -340)
        )
        heat_n = _tex_noise(
            nodes, links, obj_vec, scale=14.0 * inv_ds, detail=4.0, roughness=0.5, loc=(-580, -480)
        )
        heat_band = _math(nodes, links, "MULTIPLY", z_heat, heat_n, loc=(-380, -380))

        cr = nodes.new("ShaderNodeValToRGB")
        cr.location = (-200, -420)
        cr.color_ramp.elements[0].position = 0.10
        cr.color_ramp.elements[0].color = body_light
        e_mid = cr.color_ramp.elements.new(0.45)
        e_mid.color = (0.36, 0.28, 0.17, 1.0)  # subtle straw-gold temper
        cr.color_ramp.elements[1].position = 0.82
        cr.color_ramp.elements[1].color = (0.16, 0.19, 0.27, 1.0)  # subtle temper blue
        links.new(heat_band, cr.inputs["Fac"])

        heat_mix_fac = _math(nodes, links, "MULTIPLY", z_heat, 0.42, loc=(-200, -280))
        albedo = _mix_rgba(nodes, links, "MIX", factor=heat_mix_fac, a=albedo, b=cr.outputs["Color"], loc=(-20, -20))

    # Curvature/bevel-masked bright raw-silver edge burnishing strictly along chamfers & clevis ears
    edge_mask = _edge_wear_mask(
        nodes, links, obj_vec, bevel_radius=0.0035 * ds, wear_gain=wear_gain, noise_scale=85.0 * inv_ds
    )
    albedo = _mix_rgba(nodes, links, "MIX", factor=edge_mask, a=albedo, b=edge_silver, loc=(20, 120))

    # Crevice AO darkening + subtle dry dust
    ao_raw, dust_mask = _ao_crevice_mask(
        nodes, links, obj_vec, distance=0.050 * ds, from_min=0.20, from_max=0.85, noise_scale=36.0 * inv_ds
    )
    ao_dark = _map_range(nodes, links, ao_raw, 0.12, 0.88, ao_strength, 0.0, loc=(-60, -180))
    albedo = _mix_rgba(
        nodes, links, "MIX", factor=ao_dark, a=albedo, b=ao_dark_color, loc=(90, 120)
    )
    albedo = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=_math(nodes, links, "MULTIPLY", dust_mask, 0.24, loc=(-20, -220)),
        a=albedo,
        b=(0.135, 0.125, 0.110, 1.0) if brushed else (0.095, 0.088, 0.078, 1.0),
        loc=(160, 100),
    )

    # Roughness: brushed/anodized body -> glossy raw-metal chamfer edges
    rough_body = _map_range(nodes, links, surface_fac, 0.20, 0.80, rough_lo, rough_hi, loc=(-260, -80))
    rough = _mix_float(nodes, links, factor=edge_mask, a=rough_body, b=edge_rough, loc=(80, -40))
    rough = _mix_float(
        nodes,
        links,
        factor=_math(nodes, links, "MULTIPLY", dust_mask, 0.32, loc=(-20, -140)),
        a=rough,
        b=0.82,
        loc=(180, -40),
    )

    metallic = _mix_float(nodes, links, factor=edge_mask, a=metallic_base, b=0.95, loc=(80, -160))
    if brushed and brush_fac is not None:
        b_brush = _bump(nodes, links, brush_fac, strength=0.062, distance=0.0012 * ds, loc=(-40, -280))
        normal = _bump(
            nodes, links, micro, strength=0.026, distance=0.0007 * ds, normal_in=b_brush, loc=(100, -280)
        )
    else:
        normal = _bump(nodes, links, micro, strength=0.045, distance=0.0009 * ds, loc=(80, -280))

    links.new(albedo, bsdf.inputs["Base Color"])
    links.new(metallic, bsdf.inputs["Metallic"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(normal, bsdf.inputs["Normal"])
    _set_input(bsdf, "Specular IOR Level", 0.55 if brushed else 0.52)
    if anisotropic > 0.0:
        _set_input(bsdf, "Anisotropic", anisotropic)
    return mat


def _build_titanium_anodized(
    name: str,
    *,
    body_dark: tuple[float, float, float, float],
    body_light: tuple[float, float, float, float],
    edge_silver: tuple[float, float, float, float],
    rough_lo: float = 0.43,
    rough_hi: float = 0.52,
    edge_rough: float = 0.22,
    wear_gain: float = 0.88,
    heat_tint: bool = False,
    brushed: bool = False,
    metallic_base: float = 0.84,
    anisotropic: float = 0.0,
    ao_dark_color: tuple[float, float, float, float] = (0.018, 0.020, 0.024, 1.0),
    ao_strength: float = 0.45,
    detail_scale: float = 1.0,
    heat_z_range: tuple[float, float] = (-0.06, 0.14),
) -> bpy.types.Material:
    """Create a titanium/dark-aluminum shader with chamfer burnishing & optional brushed/heat finish."""
    mat = bpy.data.materials.new(name=name)
    return _populate_titanium_anodized(
        mat,
        body_dark=body_dark,
        body_light=body_light,
        edge_silver=edge_silver,
        rough_lo=rough_lo,
        rough_hi=rough_hi,
        edge_rough=edge_rough,
        wear_gain=wear_gain,
        heat_tint=heat_tint,
        brushed=brushed,
        metallic_base=metallic_base,
        anisotropic=anisotropic,
        ao_dark_color=ao_dark_color,
        ao_strength=ao_strength,
        detail_scale=detail_scale,
        heat_z_range=heat_z_range,
    )


def _populate_mos2_pin(
    mat: bpy.types.Material,
    *,
    pin_dark: tuple[float, float, float, float] = (0.28, 0.30, 0.34, 1.0),
    pin_light: tuple[float, float, float, float] = (0.50, 0.52, 0.56, 1.0),
    rough_lo: float = 0.18,
    rough_hi: float = 0.26,
    metallic: float = 0.95,
    detail_scale: float = 1.0,
) -> bpy.types.Material:
    """Populate a machined hinge-pin PBR shader (MoS2 stainless or DLC black-chrome gunmetal)."""
    ds, inv_ds = _clamp_detail_scale(detail_scale)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (260, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-900, 0)
    obj_vec = tc.outputs["Object"]

    turn_vec = _scaled_vector(nodes, links, obj_vec, (4.0, 4.0, 65.0), loc=(-700, 60))
    turn_n = _tex_noise(nodes, links, turn_vec, scale=28.0 * inv_ds, detail=7.0, roughness=0.58, loc=(-500, 60))
    lube_n = _tex_noise(nodes, links, obj_vec, scale=22.0 * inv_ds, detail=5.0, roughness=0.55, loc=(-500, -100))

    albedo = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=lube_n,
        a=pin_dark,
        b=pin_light,
        loc=(-180, 60),
    )
    rough = _map_range(nodes, links, lube_n, 0.20, 0.80, rough_lo, rough_hi, loc=(-180, -80))
    normal = _bump(nodes, links, turn_n, strength=0.04, distance=0.0008 * ds, loc=(-120, -220))

    links.new(albedo, bsdf.inputs["Base Color"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(normal, bsdf.inputs["Normal"])
    _set_input(bsdf, "Metallic", metallic)
    _set_input(bsdf, "Specular IOR Level", 0.58)
    _set_input(bsdf, "Anisotropic", 0.38)
    return mat


def _build_mos2_pin(name: str = "Mat_MoS2_Pin", **kwargs: object) -> bpy.types.Material:
    """Machined stainless hinge pin with MoS2 dry-film lubricant or DLC black-chrome sheen."""
    mat = bpy.data.materials.new(name=name)
    return _populate_mos2_pin(mat, **kwargs)  # type: ignore[arg-type]


def _populate_steel_brushed(
    mat: bpy.types.Material,
    *,
    steel_dark: tuple[float, float, float, float] = (0.45, 0.48, 0.52, 1.0),
    steel_light: tuple[float, float, float, float] = (0.55, 0.58, 0.62, 1.0),
    ao_color: tuple[float, float, float, float] = (0.12, 0.13, 0.15, 1.0),
    rough_lo: float = 0.14,
    rough_hi: float = 0.21,
    metallic: float = 0.96,
    detail_scale: float = 1.0,
) -> bpy.types.Material:
    """Populate corrugated bellows & fastener steel PBR shader (bright stainless or DLC gunmetal)."""
    ds, inv_ds = _clamp_detail_scale(detail_scale)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (260, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-960, 0)
    obj_vec = tc.outputs["Object"]

    grain_vec = _scaled_vector(nodes, links, obj_vec, (6.0, 6.0, 50.0), loc=(-760, 80))
    grain = _tex_noise(nodes, links, grain_vec, scale=42.0 * inv_ds, detail=7.0, roughness=0.55, loc=(-560, 80))

    ao_raw, _ = _ao_crevice_mask(
        nodes, links, obj_vec, distance=0.026 * ds, from_min=0.15, from_max=0.80, noise_scale=34.0 * inv_ds
    )
    ao_fac = _map_range(nodes, links, ao_raw, 0.15, 0.92, 0.0, 1.0, loc=(-260, -140))

    steel_col = _mix_rgba(
        nodes, links, "MIX", factor=grain, a=steel_dark, b=steel_light, loc=(-260, 80)
    )
    albedo = _mix_rgba(
        nodes, links, "MIX", factor=ao_fac, a=ao_color, b=steel_col, loc=(0, 80)
    )
    rough = _map_range(nodes, links, grain, 0.20, 0.80, rough_lo, rough_hi, loc=(-80, -60))
    normal = _bump(nodes, links, grain, strength=0.045, distance=0.0009 * ds, loc=(0, -220))

    links.new(albedo, bsdf.inputs["Base Color"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(normal, bsdf.inputs["Normal"])
    _set_input(bsdf, "Metallic", metallic)
    _set_input(bsdf, "Specular IOR Level", 0.60)
    _set_input(bsdf, "Anisotropic", 0.45)
    return mat


def _build_steel_brushed(name: str = "Mat_Steel_Brushed", **kwargs: object) -> bpy.types.Material:
    """Corrugated stainless-steel bellows & socket fasteners with crisp valley AO separation."""
    mat = bpy.data.materials.new(name=name)
    return _populate_steel_brushed(mat, **kwargs)  # type: ignore[arg-type]


def _populate_chrome_piston(
    mat: bpy.types.Material,
    *,
    base_color: tuple[float, float, float, float] = (0.80, 0.83, 0.86, 1.0),
    rough_lo: float = 0.045,
    rough_hi: float = 0.075,
    metallic: float = 0.99,
    detail_scale: float = 1.0,
) -> bpy.types.Material:
    """Populate telescoping inner piston rod shader (mirror-chrome or sleek black-chrome DLC)."""
    ds, inv_ds = _clamp_detail_scale(detail_scale)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (260, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-860, 0)
    obj_vec = tc.outputs["Object"]

    streak_vec = _scaled_vector(nodes, links, obj_vec, (48.0, 48.0, 3.5), loc=(-640, 0))
    streaks = _tex_noise(nodes, links, streak_vec, scale=35.0 * inv_ds, detail=5.0, roughness=0.5, loc=(-420, 0))

    rough = _map_range(nodes, links, streaks, 0.25, 0.75, rough_lo, rough_hi, loc=(-160, 0))
    normal = _bump(nodes, links, streaks, strength=0.015, distance=0.0004 * ds, loc=(-160, -160))

    _set_input(bsdf, "Base Color", base_color)
    _set_input(bsdf, "Metallic", metallic)
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(normal, bsdf.inputs["Normal"])
    _set_input(bsdf, "Specular IOR Level", 0.62)
    _set_input(bsdf, "Coat Weight", 0.25)
    _set_input(bsdf, "Coat Roughness", 0.04)
    return mat


def _build_chrome_piston(name: str = "Mat_Chrome_Piston", **kwargs: object) -> bpy.types.Material:
    """Mirror-chrome (or black-chrome DLC) telescoping inner piston rod with subtle axial streaks."""
    mat = bpy.data.materials.new(name=name)
    return _populate_chrome_piston(mat, **kwargs)  # type: ignore[arg-type]


def _build_kapton_gold(name: str = "Mat_Kapton_Gold", *, detail_scale: float = 1.0) -> bpy.types.Material:
    """Restrained deep amber-gold crinkled Kapton MLI foil band (Voronoi + Noise crinkle bump)."""
    ds, inv_ds = _clamp_detail_scale(detail_scale)
    mat, nodes, links, bsdf = _new_material(name)
    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-1040, 0)
    obj_vec = tc.outputs["Object"]

    # Multi-scale crinkled foil facets tuned to band scale
    v1 = nodes.new("ShaderNodeTexVoronoi")
    v1.feature = "F1"
    v1.location = (-780, 140)
    v1.inputs["Scale"].default_value = 165.0 * inv_ds
    links.new(obj_vec, v1.inputs["Vector"])

    v2 = nodes.new("ShaderNodeTexVoronoi")
    v2.feature = "DISTANCE_TO_EDGE"
    v2.location = (-780, -40)
    v2.inputs["Scale"].default_value = 110.0 * inv_ds
    links.new(obj_vec, v2.inputs["Vector"])

    fine_crinkle = _tex_noise(
        nodes, links, obj_vec, scale=320.0 * inv_ds, detail=7.0, roughness=0.65, distortion=0.45, loc=(-780, -220)
    )

    crinkle_mix = _mix_float(
        nodes, links, factor=0.45, a=v1.outputs["Distance"], b=v2.outputs["Distance"], loc=(-520, 60)
    )
    crinkle_full = _mix_float(
        nodes, links, factor=0.28, a=crinkle_mix, b=fine_crinkle, loc=(-320, 0)
    )

    # Rich deeper amber-gold (restrained, never pale yellow)
    albedo = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=crinkle_full,
        a=(0.56, 0.29, 0.028, 1.0),
        b=(0.78, 0.45, 0.048, 1.0),
        loc=(-60, 100),
    )
    rough = _map_range(nodes, links, crinkle_full, 0.15, 0.85, 0.11, 0.19, loc=(-60, -60))
    normal = _bump(nodes, links, crinkle_full, strength=0.44, distance=0.0045 * ds, loc=(-60, -220))

    links.new(albedo, bsdf.inputs["Base Color"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(normal, bsdf.inputs["Normal"])
    _set_input(bsdf, "Metallic", 0.97)
    _set_input(bsdf, "Specular IOR Level", 0.60)
    _set_input(bsdf, "Coat Weight", 0.32)
    _set_input(bsdf, "Coat Roughness", 0.09)
    return mat


def _build_rubber_epdm(name: str = "Mat_Rubber_EPDM", *, detail_scale: float = 1.0) -> bpy.types.Material:
    """Deep matte charcoal molded EPDM rubber boot with pebble/mold grain & dusty AO folds."""
    ds, inv_ds = _clamp_detail_scale(detail_scale)
    mat, nodes, links, bsdf = _new_material(name)
    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-1040, 0)
    obj_vec = tc.outputs["Object"]

    # Fine molded elastomer pebble grain + secondary mold texture + subtle macro variation
    pebble = _tex_noise(nodes, links, obj_vec, scale=960.0 * inv_ds, detail=9.0, roughness=0.72, loc=(-760, -140))
    mold_grain = _tex_noise(nodes, links, obj_vec, scale=240.0 * inv_ds, detail=6.0, roughness=0.65, loc=(-760, -280))
    rubber_var = _tex_noise(nodes, links, obj_vec, scale=46.0 * inv_ds, detail=5.0, roughness=0.62, loc=(-760, 60))

    rubber_base = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=rubber_var,
        a=(0.022, 0.024, 0.027, 1.0),
        b=(0.033, 0.035, 0.039, 1.0),
        loc=(-460, 60),
    )

    # Deep concave bellows AO fold darkening + restrained dry planetary dust settled inside creases
    ao_raw, dust_mask = _ao_crevice_mask(
        nodes, links, obj_vec, distance=0.038 * ds, from_min=0.14, from_max=0.78, noise_scale=72.0 * inv_ds
    )
    ao_fold = _map_range(nodes, links, ao_raw, 0.08, 0.82, 0.55, 0.0, loc=(-320, -140))
    rubber_folded = _mix_rgba(
        nodes, links, "MIX", factor=ao_fold, a=rubber_base, b=(0.009, 0.010, 0.012, 1.0), loc=(-180, 60)
    )
    dust_amount = _math(nodes, links, "MULTIPLY", dust_mask, 0.32, loc=(-180, -240))
    albedo = _mix_rgba(
        nodes,
        links,
        "MIX",
        factor=dust_amount,
        a=rubber_folded,
        b=(0.14, 0.125, 0.105, 1.0),
        loc=(40, 80),
    )

    rough_rubber = _map_range(nodes, links, rubber_var, 0.18, 0.82, 0.86, 0.94, loc=(-240, -60))
    rough = _mix_float(nodes, links, factor=dust_amount, a=rough_rubber, b=0.96, loc=(40, -60))

    b_pebble = _bump(nodes, links, pebble, strength=0.145, distance=0.0009 * ds, loc=(-240, -360))
    b_mold = _bump(
        nodes, links, mold_grain, strength=0.075, distance=0.0012 * ds, normal_in=b_pebble, loc=(-60, -360)
    )
    b_dust = _bump(
        nodes, links, dust_amount, strength=0.055, distance=0.0010 * ds, normal_in=b_mold, loc=(110, -360)
    )

    links.new(albedo, bsdf.inputs["Base Color"])
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(b_dust, bsdf.inputs["Normal"])
    _set_input(bsdf, "Metallic", 0.0)
    _set_input(bsdf, "Specular IOR Level", 0.16)
    return mat


def _build_reference_materials(*, detail_scale: float = 1.0) -> dict[str, bpy.types.Material]:
    """Create subtly textured aerospace painted tank & dark regen-cooled nozzle reference shaders."""
    ds, inv_ds = _clamp_detail_scale(detail_scale)
    mats: dict[str, bpy.types.Material] = {}

    # Painted off-white aerospace propellant tank (subtle orange-peel paint roughness)
    mat_t, nodes, links, bsdf = _new_material("Mat_Ref_Tank")
    tc = nodes.new("ShaderNodeTexCoord")
    tc.location = (-720, 0)
    paint = _tex_noise(nodes, links, tc.outputs["Object"], scale=85.0 * inv_ds, detail=5.0, roughness=0.55, loc=(-460, 0))
    rough = _map_range(nodes, links, paint, 0.2, 0.8, 0.44, 0.54, loc=(-200, 0))
    normal = _bump(nodes, links, paint, strength=0.014, distance=0.0006 * ds, loc=(-200, -160))
    _set_input(bsdf, "Base Color", (0.62, 0.64, 0.67, 1.0))
    _set_input(bsdf, "Metallic", 0.06)
    _set_input(bsdf, "Specular IOR Level", 0.45)
    links.new(rough, bsdf.inputs["Roughness"])
    links.new(normal, bsdf.inputs["Normal"])
    mats["Mat_Ref_Tank"] = mat_t

    # Tank structural seam band
    mat_s, _, _, bsdf_s = _new_material("Mat_Ref_Tank_Seam")
    _set_input(bsdf_s, "Base Color", (0.34, 0.36, 0.39, 1.0))
    _set_input(bsdf_s, "Metallic", 0.35)
    _set_input(bsdf_s, "Roughness", 0.48)
    _set_input(bsdf_s, "Specular IOR Level", 0.50)
    mats["Mat_Ref_Tank_Seam"] = mat_s

    # Dark carbon/inconel vacuum engine bell with subtle brushed regen texture
    mat_n, nodes_n, links_n, bsdf_n = _new_material("Mat_Ref_Nozzle")
    tc_n = nodes_n.new("ShaderNodeTexCoord")
    tc_n.location = (-760, 0)
    noz_vec = _scaled_vector(nodes_n, links_n, tc_n.outputs["Object"], (14.0, 14.0, 2.5), loc=(-560, 0))
    noz_n = _tex_noise(nodes_n, links_n, noz_vec, scale=26.0 * inv_ds, detail=6.0, roughness=0.58, loc=(-360, 0))
    noz_r = _map_range(nodes_n, links_n, noz_n, 0.2, 0.8, 0.36, 0.48, loc=(-140, 0))
    noz_b = _bump(nodes_n, links_n, noz_n, strength=0.035, distance=0.001 * ds, loc=(-140, -160))
    _set_input(bsdf_n, "Base Color", (0.095, 0.10, 0.115, 1.0))
    _set_input(bsdf_n, "Metallic", 0.78)
    _set_input(bsdf_n, "Specular IOR Level", 0.52)
    links_n.new(noz_r, bsdf_n.inputs["Roughness"])
    links_n.new(noz_b, bsdf_n.inputs["Normal"])
    mats["Mat_Ref_Nozzle"] = mat_n

    return mats


# ---------------------------------------------------------------------------
# Public Phase 2 material factory
# ---------------------------------------------------------------------------


FINISH_PRESETS: dict[str, dict[str, dict[str, object]]] = {
    "flight_metal": {
        "Mat_Ti_Dark": {
            "body_dark": (0.290, 0.308, 0.335, 1.0),
            "body_light": (0.370, 0.390, 0.420, 1.0),
            "edge_silver": (0.78, 0.81, 0.85, 1.0),
            "rough_lo": 0.20,
            "rough_hi": 0.28,
            "edge_rough": 0.13,
            "wear_gain": 0.50,
            "heat_tint": False,
            "brushed": True,
            "metallic_base": 0.94,
            "anisotropic": 0.42,
            "ao_dark_color": (0.090, 0.098, 0.112, 1.0),
            "ao_strength": 0.34,
        },
        "Mat_Ti_Mid": {
            "body_dark": (0.360, 0.380, 0.410, 1.0),
            "body_light": (0.440, 0.462, 0.492, 1.0),
            "edge_silver": (0.80, 0.83, 0.87, 1.0),
            "rough_lo": 0.19,
            "rough_hi": 0.27,
            "edge_rough": 0.13,
            "wear_gain": 0.46,
            "heat_tint": False,
            "brushed": True,
            "metallic_base": 0.94,
            "anisotropic": 0.40,
            "ao_dark_color": (0.105, 0.114, 0.128, 1.0),
            "ao_strength": 0.34,
        },
        "Mat_Ti_HeatTint": {
            "body_dark": (0.300, 0.318, 0.346, 1.0),
            "body_light": (0.380, 0.400, 0.430, 1.0),
            "edge_silver": (0.76, 0.79, 0.84, 1.0),
            "rough_lo": 0.20,
            "rough_hi": 0.28,
            "edge_rough": 0.14,
            "wear_gain": 0.50,
            "heat_tint": True,
            "brushed": True,
            "metallic_base": 0.94,
            "anisotropic": 0.40,
            "ao_dark_color": (0.095, 0.104, 0.118, 1.0),
            "ao_strength": 0.34,
        },
    },
    "dark_thermal": {
        "Mat_Ti_Dark": {
            "body_dark": (0.048, 0.053, 0.062, 1.0),
            "body_light": (0.074, 0.081, 0.094, 1.0),
            "edge_silver": (0.56, 0.59, 0.64, 1.0),
            "rough_lo": 0.24,
            "rough_hi": 0.31,
            "edge_rough": 0.14,
            "wear_gain": 0.82,
            "heat_tint": False,
            "brushed": True,
            "metallic_base": 0.92,
            "anisotropic": 0.34,
            "ao_dark_color": (0.016, 0.018, 0.022, 1.0),
            "ao_strength": 0.44,
        },
        "Mat_Ti_Mid": {
            "body_dark": (0.082, 0.090, 0.104, 1.0),
            "body_light": (0.118, 0.128, 0.146, 1.0),
            "edge_silver": (0.60, 0.63, 0.68, 1.0),
            "rough_lo": 0.22,
            "rough_hi": 0.29,
            "edge_rough": 0.14,
            "wear_gain": 0.74,
            "heat_tint": False,
            "brushed": True,
            "metallic_base": 0.93,
            "anisotropic": 0.34,
            "ao_dark_color": (0.020, 0.022, 0.027, 1.0),
            "ao_strength": 0.42,
        },
        "Mat_Ti_HeatTint": {
            "body_dark": (0.052, 0.058, 0.068, 1.0),
            "body_light": (0.084, 0.094, 0.110, 1.0),
            "edge_silver": (0.55, 0.58, 0.63, 1.0),
            "rough_lo": 0.24,
            "rough_hi": 0.31,
            "edge_rough": 0.15,
            "wear_gain": 0.80,
            "heat_tint": True,
            "brushed": True,
            "metallic_base": 0.92,
            "anisotropic": 0.32,
            "ao_dark_color": (0.017, 0.019, 0.024, 1.0),
            "ao_strength": 0.42,
        },
    },
}

ALUM_FINISH_PRESETS: dict[str, dict[str, dict[str, object]]] = {
    "flight_metal": {
        "Mat_Alum_CNC": {
            "base_dark": (0.480, 0.508, 0.545, 1.0),
            "base_light": (0.585, 0.612, 0.648, 1.0),
            "dust_color": (0.24, 0.215, 0.185, 1.0),
            "dust_strength": 0.24,
            "rough_lo": 0.19,
            "rough_hi": 0.27,
            "anisotropic": 0.48,
            "edge_color": (0.80, 0.83, 0.87, 1.0),
            "wear_gain": 0.38,
            "ao_dark_color": (0.140, 0.150, 0.168, 1.0),
            "ao_strength": 0.40,
            "metallic_base": 0.94,
        },
        "Mat_Alum_Bright": {
            "base_dark": (0.520, 0.548, 0.585, 1.0),
            "base_light": (0.620, 0.648, 0.685, 1.0),
            "dust_color": (0.25, 0.225, 0.195, 1.0),
            "dust_strength": 0.28,
            "rough_lo": 0.17,
            "rough_hi": 0.25,
            "anisotropic": 0.45,
            "edge_color": (0.84, 0.87, 0.91, 1.0),
            "wear_gain": 0.34,
            "ao_dark_color": (0.155, 0.165, 0.184, 1.0),
            "ao_strength": 0.38,
            "metallic_base": 0.95,
        },
        "Mat_Alum_Pad": {
            "base_dark": (0.485, 0.512, 0.548, 1.0),
            "base_light": (0.595, 0.622, 0.658, 1.0),
            "dust_color": (0.23, 0.205, 0.175, 1.0),
            "dust_strength": 0.32,
            "rough_lo": 0.19,
            "rough_hi": 0.28,
            "anisotropic": 0.42,
            "edge_color": (0.80, 0.83, 0.87, 1.0),
            "wear_gain": 0.38,
            "ao_dark_color": (0.140, 0.150, 0.168, 1.0),
            "ao_strength": 0.40,
            "metallic_base": 0.94,
        },
    },
    "dark_thermal": {
        "Mat_Alum_CNC": {
            "base_dark": (0.095, 0.103, 0.116, 1.0),
            "base_light": (0.138, 0.148, 0.166, 1.0),
            "dust_color": (0.12, 0.110, 0.098, 1.0),
            "dust_strength": 0.20,
            "rough_lo": 0.23,
            "rough_hi": 0.30,
            "anisotropic": 0.38,
            "edge_color": (0.46, 0.49, 0.54, 1.0),
            "wear_gain": 0.60,
            "ao_dark_color": (0.022, 0.025, 0.031, 1.0),
            "ao_strength": 0.46,
            "metallic_base": 0.93,
        },
        "Mat_Alum_Bright": {
            "base_dark": (0.108, 0.116, 0.132, 1.0),
            "base_light": (0.152, 0.163, 0.182, 1.0),
            "dust_color": (0.13, 0.118, 0.104, 1.0),
            "dust_strength": 0.24,
            "rough_lo": 0.21,
            "rough_hi": 0.28,
            "anisotropic": 0.38,
            "edge_color": (0.50, 0.53, 0.58, 1.0),
            "wear_gain": 0.56,
            "ao_dark_color": (0.025, 0.028, 0.035, 1.0),
            "ao_strength": 0.44,
            "metallic_base": 0.94,
        },
        "Mat_Alum_Pad": {
            "base_dark": (0.100, 0.108, 0.122, 1.0),
            "base_light": (0.145, 0.156, 0.174, 1.0),
            "dust_color": (0.13, 0.118, 0.104, 1.0),
            "dust_strength": 0.28,
            "rough_lo": 0.23,
            "rough_hi": 0.30,
            "anisotropic": 0.36,
            "edge_color": (0.47, 0.50, 0.55, 1.0),
            "wear_gain": 0.58,
            "ao_dark_color": (0.023, 0.026, 0.032, 1.0),
            "ao_strength": 0.46,
            "metallic_base": 0.93,
        },
    },
}

HARDWARE_FINISH_PRESETS: dict[str, dict[str, dict[str, object]]] = {
    "flight_metal": {
        "Mat_Chrome_Piston": {
            "base_color": (0.80, 0.83, 0.86, 1.0),
            "rough_lo": 0.045,
            "rough_hi": 0.075,
            "metallic": 0.99,
        },
        "Mat_Steel_Brushed": {
            "steel_dark": (0.45, 0.48, 0.52, 1.0),
            "steel_light": (0.55, 0.58, 0.62, 1.0),
            "ao_color": (0.12, 0.13, 0.15, 1.0),
            "rough_lo": 0.14,
            "rough_hi": 0.21,
            "metallic": 0.96,
        },
        "Mat_MoS2_Pin": {
            "pin_dark": (0.28, 0.30, 0.34, 1.0),
            "pin_light": (0.50, 0.52, 0.56, 1.0),
            "rough_lo": 0.18,
            "rough_hi": 0.26,
            "metallic": 0.95,
        },
    },
    "dark_thermal": {
        "Mat_Chrome_Piston": {
            "base_color": (0.095, 0.102, 0.116, 1.0),
            "rough_lo": 0.085,
            "rough_hi": 0.125,
            "metallic": 1.0,
        },
        "Mat_Steel_Brushed": {
            "steel_dark": (0.075, 0.082, 0.094, 1.0),
            "steel_light": (0.115, 0.124, 0.138, 1.0),
            "ao_color": (0.022, 0.025, 0.030, 1.0),
            "rough_lo": 0.12,
            "rough_hi": 0.18,
            "metallic": 1.0,
        },
        "Mat_MoS2_Pin": {
            "pin_dark": (0.075, 0.080, 0.092, 1.0),
            "pin_light": (0.118, 0.125, 0.140, 1.0),
            "rough_lo": 0.11,
            "rough_hi": 0.17,
            "metallic": 1.0,
        },
    },
}


def apply_finish_variant(
    finish: str = "flight_metal",
    mats: dict[str, bpy.types.Material] | None = None,
    detail_scale: float = 1.0,
    heat_z_range: tuple[float, float] = (-0.06, 0.14),
) -> None:
    """Switch existing metal & telescoping-hardware datablocks in-place between finishes."""
    if finish not in FINISH_PRESETS:
        raise ValueError(f"Unknown finish {finish!r}; expected one of {sorted(FINISH_PRESETS)}")
    ti_preset = FINISH_PRESETS[finish]
    for mat_name, kwargs in ti_preset.items():
        mat = mats.get(mat_name) if mats is not None else bpy.data.materials.get(mat_name)
        if mat is not None:
            _populate_titanium_anodized(
                mat,
                detail_scale=detail_scale,
                heat_z_range=heat_z_range,
                **kwargs,  # type: ignore[arg-type]
            )

    alum_preset = ALUM_FINISH_PRESETS[finish]
    for mat_name, kwargs in alum_preset.items():
        mat = mats.get(mat_name) if mats is not None else bpy.data.materials.get(mat_name)
        if mat is not None:
            _populate_alum_cnc(
                mat,
                detail_scale=detail_scale,
                **kwargs,  # type: ignore[arg-type]
            )

    hw_preset = HARDWARE_FINISH_PRESETS[finish]
    hw_populators = {
        "Mat_Chrome_Piston": _populate_chrome_piston,
        "Mat_Steel_Brushed": _populate_steel_brushed,
        "Mat_MoS2_Pin": _populate_mos2_pin,
    }
    for mat_name, pop_fn in hw_populators.items():
        mat = mats.get(mat_name) if mats is not None else bpy.data.materials.get(mat_name)
        if mat is not None:
            pop_fn(mat, detail_scale=detail_scale, **hw_preset[mat_name])  # type: ignore[arg-type]


def create_pbr_materials(
    finish: str = "flight_metal",
    detail_scale: float = 1.0,
    heat_z_range: tuple[float, float] = (-0.06, 0.14),
) -> dict[str, bpy.types.Material]:
    """Create the complete Cycles PBR material library for any ALR tier.

    Args:
        finish: ``"flight_metal"`` (default crisp brushed satin titanium, 7075 aluminum & bright chrome) or
            ``"dark_thermal"`` (sleek anodized/DLC charcoal titanium, gunmetal & black-chrome hardware).
        detail_scale: Scale multiplier for bevel/AO/bump distances (inversely scales noise frequencies).
            Clamped to ``[0.35, 1.5]``; ``1.0`` reproduces ALR-25 identically.
        heat_z_range: World-Z ``(z_hot, z_cool)`` range for nozzle plume temper tint on ``Mat_Ti_HeatTint``.
    """
    if finish not in FINISH_PRESETS:
        raise ValueError(f"Unknown finish {finish!r}; expected one of {sorted(FINISH_PRESETS)}")
    ti_preset = FINISH_PRESETS[finish]
    alum_preset = ALUM_FINISH_PRESETS[finish]
    hw_preset = HARDWARE_FINISH_PRESETS[finish]
    mats: dict[str, bpy.types.Material] = {}

    for alum_name in ("Mat_Alum_CNC", "Mat_Alum_Bright", "Mat_Alum_Pad"):
        mats[alum_name] = _build_alum_cnc(
            alum_name,
            detail_scale=detail_scale,
            **alum_preset[alum_name],  # type: ignore[arg-type]
        )
    for ti_name in ("Mat_Ti_Dark", "Mat_Ti_Mid", "Mat_Ti_HeatTint"):
        mats[ti_name] = _build_titanium_anodized(
            ti_name,
            detail_scale=detail_scale,
            heat_z_range=heat_z_range,
            **ti_preset[ti_name],  # type: ignore[arg-type]
        )
    mats["Mat_MoS2_Pin"] = _build_mos2_pin(
        "Mat_MoS2_Pin", detail_scale=detail_scale, **hw_preset["Mat_MoS2_Pin"]
    )
    mats["Mat_Steel_Brushed"] = _build_steel_brushed(
        "Mat_Steel_Brushed", detail_scale=detail_scale, **hw_preset["Mat_Steel_Brushed"]
    )
    mats["Mat_Chrome_Piston"] = _build_chrome_piston(
        "Mat_Chrome_Piston", detail_scale=detail_scale, **hw_preset["Mat_Chrome_Piston"]
    )
    mats["Mat_Kapton_Gold"] = _build_kapton_gold("Mat_Kapton_Gold", detail_scale=detail_scale)
    mats["Mat_Rubber_EPDM"] = _build_rubber_epdm("Mat_Rubber_EPDM", detail_scale=detail_scale)
    mats.update(_build_reference_materials(detail_scale=detail_scale))
    return mats
