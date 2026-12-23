"""High-craft Blender 4.2.9 LTS parametric builder for OOPS `AF` Skydiver Aero Flaps (Phase 1 & Phase 2 PBR).

Follows ``concept_02_hinge_shroud_cutaway.jpg``, ``concept_03_five_finishes.jpg``, and Phase 1 Rev 2
operator-locked refinements + Phase 2 geometry polish & UV/bake readiness:
  - Pure single-axis longitudinal rotary hinge drive (pure stock ``ModuleAeroSurface`` rotation around
    ``FlapPivot`` — zero external push-rod arms, blade clevises, manifolds, or look-at linkages)
  - C1/C2 glass-smooth organically rounded 3D aerodynamic teardrop hinge shroud conforming seamlessly
    to ``R = D/2`` with a true tapering teardrop hull footprint (zero aft shadow crease, zero cheek
    ridge, unified exterior skin with exact physical-meter ``PhysUV`` for discrete staggered hex TPS)
  - Stepped windward dark-graphite RCC thermal cheek lip + sculpted helical chevron-braided
    graphite/Inconel labyrinth rope seal (``SUBSURF`` level 1, zero ``EDGE_SPLIT``)
  - Recessed interlocking CNC ``Ti-6Al-4V`` rotary piano-hinge knuckles exposed cleanly on the dorsal
    rotary bay (while the windward RCC barrel keeps 100% continuous plasma shielding), dark ``MoS2``
    thrust collars & continuous steel shaft, chamfered bulkhead end-caps & bolted dorsal hatches
  - Sleek Block 2 asymmetric airfoil blade (dead-flat windward + sloped convex dorsal + continuous
    rounded RCC C-channel rim with mitered expansion joints)
  - Animation-locked ``PhysUV`` (1.0 UV = 1.0 m), ``PanelUV``, and clean bake-ready ``UVMap`` on
    every mesh plus automated ``verify_uv_bake_readiness()`` auditing.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import bmesh  # type: ignore[import-not-found]
import bpy  # type: ignore[import-not-found]

from mods.OOPS_Parts.flaps.kinematics import (
    AF50_AFT,
    AF50_FWD,
    FOLDED_PHI_DEG,
    NOMINAL_DEPLOY_DEG,
    FlapParams,
    SideSign,
    blade_chord_bounds_z,
    blade_cross_section_points,
    blade_phi_rad,
    blade_profile_half_thickness,
    cheek_lip_inner_arc_xy,
    dorsal_collar_inner_arc_xy,
    plan_hinge_knuckles,
    seal_center_xy,
    shroud_bay_dorsal_radius,
    shroud_bay_windward_radius,
    shroud_closed_dome_radius,
    shroud_envelope_scale,
    shroud_wrap_bounds_deg,
    smootherstep,
)


# ---------------------------------------------------------------------------
# Blender 4.2 Mesh, UV, Material Helpers & Bake-Readiness Audit
# ---------------------------------------------------------------------------


def _ensure_collection(name: str, parent: bpy.types.Collection | None = None) -> bpy.types.Collection:
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        if parent is None:
            bpy.context.scene.collection.children.link(coll)
        else:
            parent.children.link(coll)
    return coll


def _make_p1_material(
    name: str,
    base_color: tuple[float, float, float, float],
    *,
    metallic: float = 0.0,
    roughness: float = 0.45,
    specular: float = 0.5,
) -> bpy.types.Material:
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def create_phase1_materials() -> dict[str, bpy.types.Material]:
    """Calibrated Phase 1 satin studio clay/metal blockout shaders (compatible with unified Phase 2 keys)."""
    m_st = _make_p1_material("AF_P1_Stainless304L", (0.38, 0.41, 0.45, 1.0), metallic=0.44, roughness=0.52)
    m_pan = _make_p1_material("AF_P1_StainlessPanel", (0.28, 0.31, 0.35, 1.0), metallic=0.42, roughness=0.55)
    m_tps = _make_p1_material("AF_P1_TPS_Charcoal", (0.080, 0.088, 0.098, 1.0), metallic=0.04, roughness=0.66, specular=0.34)
    m_rcc = _make_p1_material("AF_P1_RCC_Graphite", (0.165, 0.178, 0.196, 1.0), metallic=0.16, roughness=0.46, specular=0.42)
    m_ti = _make_p1_material("AF_P1_Ti6Al4V", (0.40, 0.44, 0.50, 1.0), metallic=0.80, roughness=0.34)
    m_pin = _make_p1_material("AF_P1_MoS2_Steel", (0.11, 0.125, 0.145, 1.0), metallic=0.86, roughness=0.26)
    m_seal = _make_p1_material("AF_P1_LabyrinthSeal", (0.44, 0.40, 0.36, 1.0), metallic=0.46, roughness=0.44, specular=0.48)
    m_pock = _make_p1_material("AF_P1_PocketInterior", (0.12, 0.135, 0.155, 1.0), metallic=0.50, roughness=0.54)
    m_bulk = _make_p1_material("AF_P1_PocketBulkhead", (0.22, 0.24, 0.28, 1.0), metallic=0.54, roughness=0.48)
    m_bolt = _make_p1_material("AF_P1_BoltSteel", (0.11, 0.13, 0.16, 1.0), metallic=0.82, roughness=0.32)
    m_hs = _make_p1_material("AF_P1_HullSteel", (0.34, 0.37, 0.41, 1.0), metallic=0.40, roughness=0.55)
    m_ht = _make_p1_material("AF_P1_HullTPS", (0.070, 0.076, 0.086, 1.0), metallic=0.04, roughness=0.68, specular=0.30)
    m_ha = _make_p1_material("AF_P1_HullAccent", (0.19, 0.21, 0.24, 1.0), metallic=0.52, roughness=0.48)
    m_cut = _make_p1_material("AF_P1_CutCap", (0.68, 0.72, 0.77, 1.0), metallic=0.10, roughness=0.55)
    return {
        "shroud_skin": m_st,
        "blade_windward": m_tps,
        "blade_dorsal": m_st,
        "hatch_plate": m_pan,
        "stainless": m_st,
        "stainless_panel": m_pan,
        "tps_charcoal": m_tps,
        "rcc_graphite": m_rcc,
        "ti_knuckle": m_ti,
        "mos2_pin": m_pin,
        "seal_graphite": m_seal,
        "pocket_dark": m_pock,
        "pocket_bulkhead": m_bulk,
        "bolt_steel": m_bolt,
        "hull_skin": m_hs,
        "hull_steel": m_hs,
        "hull_tps": m_ht,
        "hull_accent": m_ha,
        "cut_cap": m_cut,
    }


def _mat_get(mats: dict[str, bpy.types.Material], key: str, fallback: str) -> bpy.types.Material:
    return mats[key] if key in mats else mats[fallback]


def _populate_fallback_box_uvs(bm: bmesh.types.BMesh, uv_layer: Any, *, scale_m: float = 1.0) -> None:
    """Populate clean triplanar physical-meter UVs on any face missing explicit UVs."""
    inv = 1.0 / max(scale_m, 1e-6)
    for f in bm.faces:
        if not f.is_valid:
            continue
        nx, ny, nz = abs(f.normal.x), abs(f.normal.y), abs(f.normal.z)
        for loop in f.loops:
            co = loop.vert.co
            if nx >= ny and nx >= nz:
                loop[uv_layer].uv = (co.y * inv, co.z * inv)
            elif ny >= nx and ny >= nz:
                loop[uv_layer].uv = (co.x * inv, co.z * inv)
            else:
                loop[uv_layer].uv = (co.x * inv, co.y * inv)


def _populate_normalized_bake_uv(bm: bmesh.types.BMesh, phys_layer: Any, bake_layer: Any) -> None:
    """Derive a clean non-NaN, unit-box [0.02..0.98] bake-ready ``UVMap`` preserving aspect ratios."""
    u_min, u_max = float("inf"), -float("inf")
    v_min, v_max = float("inf"), -float("inf")
    for f in bm.faces:
        for loop in f.loops:
            u, v = loop[phys_layer].uv
            if math.isfinite(u) and math.isfinite(v):
                u_min = min(u_min, u)
                u_max = max(u_max, u)
                v_min = min(v_min, v)
                v_max = max(v_max, v)
    span = max(u_max - u_min, v_max - v_min, 1e-4)
    u0 = u_min if math.isfinite(u_min) else 0.0
    v0 = v_min if math.isfinite(v_min) else 0.0
    for f in bm.faces:
        for loop in f.loops:
            u, v = loop[phys_layer].uv
            nu = 0.02 + 0.96 * ((u - u0) / span) if math.isfinite(u) else 0.5
            nv = 0.02 + 0.96 * ((v - v0) / span) if math.isfinite(v) else 0.5
            loop[bake_layer].uv = (nu, nv)


def _finalize_mesh_object(
    bm: bmesh.types.BMesh,
    name: str,
    coll: bpy.types.Collection,
    materials: list[bpy.types.Material],
    *,
    parent: bpy.types.Object | None = None,
    edge_split_deg: float | None = 36.0,
    subsurf_levels: int = 0,
    mirror_x: bool = False,
) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()

    # Guarantee animation-locked PhysUV, PanelUV, and bake-ready UVMap on every single mesh!
    uv_phys = bm.loops.layers.uv.get("PhysUV")
    if uv_phys is None:
        uv_phys = bm.loops.layers.uv.new("PhysUV")
        _populate_fallback_box_uvs(bm, uv_phys, scale_m=1.0)
    uv_panel = bm.loops.layers.uv.get("PanelUV")
    if uv_panel is None:
        uv_panel = bm.loops.layers.uv.new("PanelUV")
        _populate_normalized_bake_uv(bm, uv_phys, uv_panel)
    uv_bake = bm.loops.layers.uv.get("UVMap")
    if uv_bake is None:
        uv_bake = bm.loops.layers.uv.new("UVMap")
        _populate_normalized_bake_uv(bm, uv_phys, uv_bake)

    if mirror_x:
        for v in bm.verts:
            v.co.x = -v.co.x
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.normal_update()

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    # Set UVMap as active render/bake UV layer while keeping PhysUV & PanelUV available to Cycles shaders
    if "UVMap" in mesh.uv_layers:
        mesh.uv_layers.active = mesh.uv_layers["UVMap"]
        mesh.uv_layers["UVMap"].active_render = True

    for m in materials:
        mesh.materials.append(m)

    for poly in mesh.polygons:
        poly.use_smooth = True

    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)
    if parent is not None:
        obj.parent = parent

    if subsurf_levels > 0:
        ss = obj.modifiers.new(name="Subsurf", type="SUBSURF")
        ss.levels = subsurf_levels
        ss.render_levels = subsurf_levels

    if edge_split_deg is not None:
        mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
        mod.split_angle = math.radians(edge_split_deg)
        mod.use_edge_angle = True
        mod.use_edge_sharp = True

    return obj


def verify_uv_bake_readiness(objs: list[bpy.types.Object]) -> dict[str, Any]:
    """Verify every flap mesh has PhysUV, PanelUV, UVMap, zero NaN UVs & zero degenerate polygons."""
    mesh_objs = [o for o in objs if o.type == "MESH"]
    total_polys = 0
    missing_uv: list[str] = []
    nan_uv_count = 0
    zero_area_faces = 0
    out_of_unit_bake = 0

    for obj in mesh_objs:
        me = obj.data
        total_polys += len(me.polygons)
        uv_names = {u.name for u in me.uv_layers}
        for req in ("PhysUV", "PanelUV", "UVMap"):
            if req not in uv_names:
                missing_uv.append(f"{obj.name}:{req}")
        for poly in me.polygons:
            if poly.area < 1e-9:
                zero_area_faces += 1
        for uv_name in ("PhysUV", "UVMap"):
            if uv_name not in me.uv_layers:
                continue
            uv_data = me.uv_layers[uv_name].data
            for item in uv_data:
                u, v = item.uv
                if not (math.isfinite(u) and math.isfinite(v)):
                    nan_uv_count += 1
                if uv_name == "UVMap" and (u < -0.01 or u > 1.01 or v < -0.01 or v > 1.01):
                    out_of_unit_bake += 1

    return {
        "mesh_count": len(mesh_objs),
        "total_polys": total_polys,
        "missing_uv": missing_uv,
        "nan_uv_count": nan_uv_count,
        "zero_area_faces": zero_area_faces,
        "out_of_unit_bake": out_of_unit_bake,
        "ok": (not missing_uv) and (nan_uv_count == 0) and (zero_area_faces == 0) and (out_of_unit_bake == 0),
    }


def _add_cylinder_along_z(
    bm: bmesh.types.BMesh,
    center_xy: tuple[float, float],
    z0: float,
    z1: float,
    radius: float,
    *,
    segments: int = 28,
    mat_idx: int = 0,
    cap_ends: bool = True,
    bevel_end_m: float = 0.0,
    center_groove: tuple[float, float] | None = None,
) -> None:
    cx, cy = center_xy
    z_rings: list[tuple[float, float]] = []
    if bevel_end_m > 0.0 and (z1 - z0) > 3.0 * bevel_end_m:
        r_b = max(radius - bevel_end_m, radius * 0.65)
        z_rings.append((z0, r_b))
        z_rings.append((z0 + bevel_end_m, radius))
        if center_groove is not None and (z1 - z0) > 4.0 * center_groove[0] + 3.0 * bevel_end_m:
            gw, gd = center_groove
            zm = 0.5 * (z0 + z1)
            rg = max(radius - gd, radius * 0.72)
            z_rings.extend([
                (zm - gw, radius),
                (zm - 0.65 * gw, rg),
                (zm + 0.65 * gw, rg),
                (zm + gw, radius),
            ])
        z_rings.append((z1 - bevel_end_m, radius))
        z_rings.append((z1, r_b))
    else:
        z_rings = [(z0, radius), (z1, radius)]

    rings = [
        [
            bm.verts.new((
                cx + rr * math.cos(2.0 * math.pi * i / segments),
                cy + rr * math.sin(2.0 * math.pi * i / segments),
                zr,
            ))
            for i in range(segments)
        ]
        for zr, rr in z_rings
    ]
    for r_a, r_b in zip(rings, rings[1:]):
        for i in range(segments):
            j = (i + 1) % segments
            bm.faces.new((r_a[i], r_a[j], r_b[j], r_b[i])).material_index = mat_idx
    if cap_ends:
        bm.faces.new(list(reversed(rings[0]))).material_index = mat_idx
        bm.faces.new(rings[-1]).material_index = mat_idx


def _add_local_box(
    bm: bmesh.types.BMesh,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    *,
    mat_idx: int = 0,
    bevel_m: float = 0.0,
) -> None:
    pts = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    vs = [bm.verts.new(p) for p in pts]
    face_idxs = (
        (0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
        (2, 3, 7, 6), (1, 2, 6, 5), (3, 0, 4, 7),
    )
    created_faces: list[bmesh.types.BMFace] = []
    created_edges: set[bmesh.types.BMEdge] = set()
    for idxs in face_idxs:
        f = bm.faces.new([vs[k] for k in idxs])
        f.material_index = mat_idx
        created_faces.append(f)
        for e in f.edges:
            created_edges.add(e)
    if bevel_m > 0.0:
        bmesh.ops.recalc_face_normals(bm, faces=created_faces)
        bm.normal_update()
        res = bmesh.ops.bevel(
            bm,
            geom=list(created_edges),
            offset=bevel_m,
            offset_type="OFFSET",
            segments=2,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
        for f in res.get("faces", []):
            if f.is_valid:
                f.material_index = mat_idx


def _add_hex_bolt(
    bm: bmesh.types.BMesh,
    pos: tuple[float, float, float],
    normal_xy: tuple[float, float],
    radius: float,
    height: float,
    *,
    mat_idx: int,
) -> None:
    bx, by, bz = pos
    nx, ny = normal_xy
    nlen = max(math.hypot(nx, ny), 1e-6)
    nx, ny = nx / nlen, ny / nlen
    tx, ty = -ny, nx
    r0, r1 = [], []
    for ib in range(6):
        ang = 2.0 * math.pi * ib / 6.0
        px = bx + radius * math.cos(ang) * tx
        py = by + radius * math.cos(ang) * ty
        pz = bz + radius * math.sin(ang)
        r0.append(bm.verts.new((px, py, pz)))
        r1.append(bm.verts.new((px + height * nx, py + height * ny, pz)))
    for ib in range(6):
        inext = (ib + 1) % 6
        bm.faces.new((r0[ib], r0[inext], r1[inext], r1[ib])).material_index = mat_idx
    bm.faces.new(r1).material_index = mat_idx


# ---------------------------------------------------------------------------
# Sub-Builder 1: Glass-Smooth C1/C2 Organic Teardrop Hull Shroud + Cheek + Seal
# ---------------------------------------------------------------------------


def _bay_unified_outer_r(params: FlapParams, theta_deg: float) -> float:
    """Strictly C1-continuous outer profile at bay junction unifying windward cheek, hinge crown & dorsal collar.

    Uses ``smootherstep`` + ``sin^2`` crown bell so ``dr/dtheta = 0`` at BOTH ``-8.8 deg`` and ``+0.5 deg``,
    eliminating the aft-slot shadow crease and windward cheek-to-tail ridge completely.
    """
    r_hull = params.hull_radius_m
    t0 = params.wrap_windward_deg
    t1 = params.wrap_dorsal_deg
    t_w_top = -8.8
    t_d_lip = 0.5

    if theta_deg <= t0 or theta_deg >= t1:
        return r_hull
    if theta_deg <= t_w_top:
        return shroud_bay_windward_radius(params, theta_deg)
    if theta_deg >= t_d_lip:
        return shroud_bay_dorsal_radius(params, theta_deg)

    r_w = shroud_bay_windward_radius(params, t_w_top)
    r_d = shroud_bay_dorsal_radius(params, t_d_lip)
    u = (theta_deg - t_w_top) / (t_d_lip - t_w_top)
    px_abs = r_hull + params.pivot_radial_offset_m
    py = params.pivot_y_m
    r_barrel_cap = math.hypot(px_abs + params.hinge_barrel_r_m + 0.036 * (params.hull_diameter_m / 5.0), py)
    r_base = r_w + (r_d - r_w) * smootherstep(u)
    crown_boost = max(0.0, r_barrel_cap - 0.5 * (r_w + r_d)) * (math.sin(math.pi * u) ** 2)
    return r_base + crown_boost


def _build_shroud_assembly(
    params: FlapParams,
    side: SideSign,
    z_offset: float,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
    parent: bpy.types.Object,
    *,
    prefix: str,
) -> dict[str, Any]:
    """Build C1/C2 organic teardrop shroud (unified PhysUV skin), RCC cheek lip, braided seal & hatches."""
    mirror_x = side < 0
    r_hull = params.hull_radius_m
    px_abs = r_hull + params.pivot_radial_offset_m
    py = params.pivot_y_m
    t0 = params.wrap_windward_deg
    t1 = params.wrap_dorsal_deg
    scale_k = params.hull_diameter_m / 5.0
    seam_th_deg = -4.2
    half_bay = max(0.5 * params.bay_length_m, 1e-4)

    # Slots: 0=shroud_skin (unified TPS/304L/White), 1=rcc_graphite (cheek), 2=pocket_dark,
    #        3=ti_knuckle (collar bezel), 4=pocket_bulkhead, 5=bolt_steel
    shroud_mats = [
        _mat_get(mats, "shroud_skin", "stainless"),
        mats["rcc_graphite"],
        mats["pocket_dark"],
        mats["ti_knuckle"],
        mats["pocket_bulkhead"],
        mats["bolt_steel"],
    ]

    bm_shroud = bmesh.new()
    uv_phys = bm_shroud.loops.layers.uv.new("PhysUV")
    uv_panel = bm_shroud.loops.layers.uv.new("PanelUV")

    def _shroud_uvs(x: float, y: float, z_local: float) -> tuple[tuple[float, float], tuple[float, float]]:
        r_loc = math.hypot(x, y)
        th_deg = math.degrees(math.atan2(y, x))
        # Exact physical surface meters: U=0 along windward-to-dorsal seam, V=z_local (0.000mm seam continuity!)
        u_phys = r_loc * math.radians(th_deg - seam_th_deg)
        v_phys = z_local
        u_pan = (th_deg - t0) / max(t1 - t0, 1e-4)
        v_pan = z_local / half_bay
        return ((u_phys, v_phys), (u_pan, v_pan))

    def _set_face_uvs(
        face: bmesh.types.BMFace,
        uvs_p: list[tuple[float, float]],
        uvs_n: list[tuple[float, float]],
    ) -> None:
        for loop, up, un in zip(face.loops, uvs_p, uvs_n):
            loop[uv_phys].uv = up
            loop[uv_panel].uv = un

    # --- 1A. Pure C2 Glass-Smooth Rounded Fore Ogive Dome & Slender Aft Teardrop Tail Cone ---
    # Pure symmetrical aerodynamic teardrop dome (shroud_closed_dome_radius) meeting the recessed
    # dorsal rotary bay cleanly at the chamfered titanium bulkhead walls — ZERO pinched shadow notch
    # or specular dimple above/below the hinge slot ends!
    def _build_organic_teardrop_cone(z_list: list[float], is_fore: bool) -> None:
        n_th = 64

        rings_outer: list[list[bmesh.types.BMVert]] = []
        rings_inner: list[list[bmesh.types.BMVert]] = []
        ring_coords: list[list[tuple[float, float, float]]] = []

        for z in z_list:
            env = shroud_envelope_scale(params, z)
            tw, td = shroud_wrap_bounds_deg(params, z)
            if td - tw < 0.6:
                tc = params.pivot_theta_deg
                tw, td = tc - 0.3, tc + 0.3

            r_o: list[bmesh.types.BMVert] = []
            r_i: list[bmesh.types.BMVert] = []
            coords: list[tuple[float, float, float]] = []
            for kt in range(n_th + 1):
                u = kt / n_th
                th_deg = tw + (td - tw) * u
                th = math.radians(th_deg)
                ro = shroud_closed_dome_radius(params, u, env)
                if kt == 0 or kt == n_th or env < 1e-4:
                    ro = r_hull + 0.0005
                ri = r_hull - 0.004
                xo, yo = ro * math.cos(th), ro * math.sin(th)
                r_o.append(bm_shroud.verts.new((xo, yo, z + z_offset)))
                r_i.append(bm_shroud.verts.new((ri * math.cos(th), ri * math.sin(th), z + z_offset)))
                coords.append((xo, yo, z))
            rings_outer.append(r_o)
            rings_inner.append(r_i)
            ring_coords.append(coords)

        for kz in range(len(z_list) - 1):
            for kt in range(n_th):
                f = bm_shroud.faces.new((
                    rings_outer[kz][kt], rings_outer[kz][kt + 1],
                    rings_outer[kz + 1][kt + 1], rings_outer[kz + 1][kt],
                ))
                f.material_index = 0  # Unified shroud_skin (discrete staggered hex TPS + dorsal skin!)
                c00 = ring_coords[kz][kt]
                c01 = ring_coords[kz][kt + 1]
                c11 = ring_coords[kz + 1][kt + 1]
                c10 = ring_coords[kz + 1][kt]
                uv00, pn00 = _shroud_uvs(*c00)
                uv01, pn01 = _shroud_uvs(*c01)
                uv11, pn11 = _shroud_uvs(*c11)
                uv10, pn10 = _shroud_uvs(*c10)
                _set_face_uvs(f, [uv00, uv01, uv11, uv10], [pn00, pn01, pn11, pn10])

        for kz in range(len(z_list) - 1):
            for kt in range(n_th):
                bm_shroud.faces.new((
                    rings_inner[kz][kt + 1], rings_inner[kz][kt],
                    rings_inner[kz + 1][kt], rings_inner[kz + 1][kt + 1],
                )).material_index = 2

        for kz in range(len(z_list) - 1):
            f0 = bm_shroud.faces.new((rings_inner[kz][0], rings_outer[kz][0], rings_outer[kz + 1][0], rings_inner[kz + 1][0]))
            f0.material_index = 0
            u0, p0 = _shroud_uvs(*ring_coords[kz][0])
            u1, p1 = _shroud_uvs(*ring_coords[kz + 1][0])
            _set_face_uvs(f0, [u0, u0, u1, u1], [p0, p0, p1, p1])

            f1 = bm_shroud.faces.new((rings_outer[kz][n_th], rings_inner[kz][n_th], rings_inner[kz + 1][n_th], rings_outer[kz + 1][n_th]))
            f1.material_index = 0
            u0, p0 = _shroud_uvs(*ring_coords[kz][n_th])
            u1, p1 = _shroud_uvs(*ring_coords[kz + 1][n_th])
            _set_face_uvs(f1, [u0, u0, u1, u1], [p0, p0, p1, p1])

        b_idx = 0 if is_fore else -1
        for kt in range(n_th):
            if is_fore:
                f = bm_shroud.faces.new((
                    rings_outer[b_idx][kt + 1], rings_outer[b_idx][kt],
                    rings_inner[b_idx][kt], rings_inner[b_idx][kt + 1],
                ))
            else:
                f = bm_shroud.faces.new((
                    rings_outer[b_idx][kt], rings_outer[b_idx][kt + 1],
                    rings_inner[b_idx][kt + 1], rings_inner[b_idx][kt],
                ))
            f.material_index = 4

    n_fore = 32
    z_fore_rings = [
        params.bay_z_fore + params.shroud_fore_cone_m * math.sin(0.5 * math.pi * i / n_fore)
        for i in range(n_fore + 1)
    ]
    n_aft = 36
    z_aft_rings = [
        params.bay_z_aft - params.shroud_aft_cone_m * math.sin(0.5 * math.pi * (n_aft - i) / n_aft)
        for i in range(n_aft + 1)
    ]
    _build_organic_teardrop_cone(z_fore_rings, is_fore=True)
    _build_organic_teardrop_cone(z_aft_rings, is_fore=False)

    # --- 1B. Central Bay Windward Teardrop Flank + Concentric Ceramic RCC Thermal Cheek Lip ---
    z_bay_0 = params.bay_z_aft + z_offset
    z_bay_1 = params.bay_z_fore + z_offset
    cheek_inner_pts = cheek_lip_inner_arc_xy(params, side=1, n_pts=20)

    t_w_top = -8.8
    r_cheek_out = params.hinge_barrel_r_m + params.cheek_clearance_m + params.cheek_thickness_m
    ang_tip = math.radians(-(90.0 + (NOMINAL_DEPLOY_DEG - FOLDED_PHI_DEG)))
    cheek_outer_tip = (px_abs + r_cheek_out * math.cos(ang_tip), py + r_cheek_out * math.sin(ang_tip))

    wind_outer_pts: list[tuple[float, float]] = []
    n_wo = 24
    for i in range(n_wo + 1):
        th_deg = t0 + (t_w_top - t0) * (i / n_wo)
        th = math.radians(th_deg)
        ro = r_hull + 0.0005 if i == 0 else shroud_bay_windward_radius(params, th_deg)
        wind_outer_pts.append((ro * math.cos(th), ro * math.sin(th)))
    if math.hypot(wind_outer_pts[-1][0] - cheek_outer_tip[0], wind_outer_pts[-1][1] - cheek_outer_tip[1]) > 0.012:
        wind_outer_pts.append(cheek_outer_tip)

    th_in0 = math.degrees(math.atan2(cheek_inner_pts[0][1], cheek_inner_pts[0][0]))
    wind_inner_hull = [
        ((r_hull - 0.004) * math.cos(math.radians(th_in0 + (t0 - th_in0) * i / 12.0)),
         (r_hull - 0.004) * math.sin(math.radians(th_in0 + (t0 - th_in0) * i / 12.0)))
        for i in range(13)
    ]

    wind_loop = wind_outer_pts + list(reversed(cheek_inner_pts)) + wind_inner_hull[1:-1]
    n_wl = len(wind_loop)
    # Cumulative perimeter arc length along loop for clean RCC cheek miter joints
    w_arc: list[float] = [0.0]
    for k in range(1, n_wl):
        w_arc.append(w_arc[-1] + math.hypot(wind_loop[k][0] - wind_loop[k - 1][0], wind_loop[k][1] - wind_loop[k - 1][1]))

    n_bay_z = 14
    w_rings = [
        [bm_shroud.verts.new((pt[0], pt[1], z_bay_0 + (z_bay_1 - z_bay_0) * (iz / n_bay_z))) for pt in wind_loop]
        for iz in range(n_bay_z + 1)
    ]
    n_outer_end = len(wind_outer_pts)
    n_cheek_end = n_outer_end + len(cheek_inner_pts)
    for iz in range(n_bay_z):
        zl0 = params.bay_z_aft + (params.bay_z_fore - params.bay_z_aft) * (iz / n_bay_z)
        zl1 = params.bay_z_aft + (params.bay_z_fore - params.bay_z_aft) * ((iz + 1) / n_bay_z)
        for k in range(n_wl):
            kn = (k + 1) % n_wl
            f = bm_shroud.faces.new((w_rings[iz][k], w_rings[iz][kn], w_rings[iz + 1][kn], w_rings[iz + 1][k]))
            if k < n_outer_end - 6:
                f.material_index = 0  # Unified shroud_skin (windward 24 cm hex TPS flank)
                uv00, pn00 = _shroud_uvs(wind_loop[k][0], wind_loop[k][1], zl0)
                uv01, pn01 = _shroud_uvs(wind_loop[kn][0], wind_loop[kn][1], zl0)
                uv11, pn11 = _shroud_uvs(wind_loop[kn][0], wind_loop[kn][1], zl1)
                uv10, pn10 = _shroud_uvs(wind_loop[k][0], wind_loop[k][1], zl1)
                _set_face_uvs(f, [uv00, uv01, uv11, uv10], [pn00, pn01, pn11, pn10])
            elif k < n_cheek_end:
                f.material_index = 1  # Monolithic dark-graphite ceramic RCC cheek lip (0 cut hex tiles!)
                _set_face_uvs(
                    f,
                    [(w_arc[k], zl0), (w_arc[kn], zl0), (w_arc[kn], zl1), (w_arc[k], zl1)],
                    [(0.1, zl0 / half_bay), (0.2, zl0 / half_bay), (0.2, zl1 / half_bay), (0.1, zl1 / half_bay)],
                )
            else:
                f.material_index = 2
    bm_shroud.faces.new(list(reversed(w_rings[0]))).material_index = 4
    bm_shroud.faces.new(w_rings[-1]).material_index = 4

    # --- 1C. Compact Strictly Monotonic Rounded Dorsal Fairing Collar (Zero Inflection Banding!) ---
    t_d_lip = 2.4
    dors_collar_in = dorsal_collar_inner_arc_xy(params, side=1, n_pts=14)
    dors_outer_pts: list[tuple[float, float]] = []
    n_do = 26
    for i in range(n_do + 1):
        th_deg = t_d_lip + (t1 - t_d_lip) * (i / n_do)
        th = math.radians(th_deg)
        ro = r_hull + 0.0005 if i == n_do else shroud_bay_dorsal_radius(params, th_deg)
        dors_outer_pts.append((ro * math.cos(th), ro * math.sin(th)))

    p_lip_out = dors_outer_pts[0]
    p_lip_in = dors_collar_in[-1]
    lip_mid = (
        0.5 * (p_lip_out[0] + p_lip_in[0]) + 0.016 * scale_k,
        0.5 * (p_lip_out[1] + p_lip_in[1]) + 0.020 * scale_k,
    )

    th_d_in0 = math.degrees(math.atan2(dors_collar_in[0][1], dors_collar_in[0][0]))
    dors_inner_hull = [
        ((r_hull - 0.004) * math.cos(math.radians(t1 + (th_d_in0 - t1) * i / 12.0)),
         (r_hull - 0.004) * math.sin(math.radians(t1 + (th_d_in0 - t1) * i / 12.0)))
        for i in range(13)
    ]

    dors_loop = dors_outer_pts + dors_inner_hull[1:-1] + dors_collar_in + [lip_mid]
    n_dl = len(dors_loop)
    d_rings = [
        [bm_shroud.verts.new((pt[0], pt[1], z_bay_0 + (z_bay_1 - z_bay_0) * (iz / n_bay_z))) for pt in dors_loop]
        for iz in range(n_bay_z + 1)
    ]
    n_d_out_end = len(dors_outer_pts)
    for iz in range(n_bay_z):
        zl0 = params.bay_z_aft + (params.bay_z_fore - params.bay_z_aft) * (iz / n_bay_z)
        zl1 = params.bay_z_aft + (params.bay_z_fore - params.bay_z_aft) * ((iz + 1) / n_bay_z)
        for k in range(n_dl):
            kn = (k + 1) % n_dl
            f = bm_shroud.faces.new((d_rings[iz][k], d_rings[iz][kn], d_rings[iz + 1][kn], d_rings[iz + 1][k]))
            if k < n_d_out_end - 1:
                f.material_index = 0  # Unified shroud_skin (dorsal teardrop shoulder)
                uv00, pn00 = _shroud_uvs(dors_loop[k][0], dors_loop[k][1], zl0)
                uv01, pn01 = _shroud_uvs(dors_loop[kn][0], dors_loop[kn][1], zl0)
                uv11, pn11 = _shroud_uvs(dors_loop[kn][0], dors_loop[kn][1], zl1)
                uv10, pn10 = _shroud_uvs(dors_loop[k][0], dors_loop[k][1], zl1)
                _set_face_uvs(f, [uv00, uv01, uv11, uv10], [pn00, pn01, pn11, pn10])
            elif k >= n_dl - 2:
                f.material_index = 3  # Machined titanium rotary hinge collar bevel lip
            else:
                f.material_index = 2  # Recessed dark rotary sleeve interior
    bm_shroud.faces.new(list(reversed(d_rings[0]))).material_index = 4
    bm_shroud.faces.new(d_rings[-1]).material_index = 4

    shroud_obj = _finalize_mesh_object(
        bm_shroud,
        f"{prefix}_HingeShroud",
        coll,
        shroud_mats,
        parent=parent,
        edge_split_deg=54.0,
        mirror_x=mirror_x,
    )

    # --- 1D. Sculpted Helical Chevron-Braided Graphite/Inconel Labyrinth Rope Seal (SUBSURF, Zero EdgeSplit) ---
    bm_seal = bmesh.new()
    uv_s_phys = bm_seal.loops.layers.uv.new("PhysUV")
    sx, sy = seal_center_xy(params, side=1)
    n_s_rings = 96
    n_s_seg = 24
    r_s = params.seal_radius_m
    z_s0 = z_bay_0 + 0.018
    z_s1 = z_bay_1 - 0.018
    s_rings: list[list[bmesh.types.BMVert]] = []
    s_uvs: list[list[tuple[float, float]]] = []

    for iz in range(n_s_rings + 1):
        fz = iz / n_s_rings
        zz = z_s0 + (z_s1 - z_s0) * fz
        z_local = zz - z_offset
        ring_v: list[bmesh.types.BMVert] = []
        ring_uv: list[tuple[float, float]] = []
        for k in range(n_s_seg):
            ang = 2.0 * math.pi * k / n_s_seg
            # Bold 4-strand helical braided cord relief matching 24 mm procedural diagonal chevron weave!
            twist = 0.075 * math.sin(4.0 * ang + 18.0 * z_local) + 0.065 * math.sin(4.0 * ang - 18.0 * z_local)
            rr = r_s * (1.0 + twist)
            ring_v.append(bm_seal.verts.new((sx + rr * math.cos(ang), sy + rr * math.sin(ang), zz)))
            ring_uv.append((r_s * ang, z_local))
        s_rings.append(ring_v)
        s_uvs.append(ring_uv)

    for iz in range(n_s_rings):
        for k in range(n_s_seg):
            kn = (k + 1) % n_s_seg
            f = bm_seal.faces.new((s_rings[iz][k], s_rings[iz][kn], s_rings[iz + 1][kn], s_rings[iz + 1][k]))
            f.material_index = 0
            u_next = s_uvs[iz][k][0] + (2.0 * math.pi * r_s / n_s_seg)
            loop_uvs = [
                s_uvs[iz][k],
                (u_next, s_uvs[iz][k][1]),
                (u_next, s_uvs[iz + 1][k][1]),
                s_uvs[iz + 1][k],
            ]
            for loop, uv in zip(f.loops, loop_uvs):
                loop[uv_s_phys].uv = uv
    bm_seal.faces.new(list(reversed(s_rings[0]))).material_index = 0
    bm_seal.faces.new(s_rings[-1]).material_index = 0

    seal_obj = _finalize_mesh_object(
        bm_seal,
        f"{prefix}_LabyrinthSeal",
        coll,
        [mats["seal_graphite"]],
        parent=parent,
        edge_split_deg=None,
        subsurf_levels=1,
        mirror_x=mirror_x,
    )

    # --- 1E. Sleek Contoured Bolted Rotary-Drive Service Panels Along Rounded Dorsal Dome ---
    hatch_zs = (-0.22 * params.blade_root_m, +0.22 * params.blade_root_m)
    hatch_objs: list[bpy.types.Object] = []
    m_hatch = _mat_get(mats, "hatch_plate", "stainless_panel")

    for idx, hz in enumerate(hatch_zs):
        bm_h = bmesh.new()
        h_z_half = 0.42 * scale_k
        th_c = 9.4
        th_half = 3.8
        bezel_z = 0.026 * scale_k
        bezel_th = 0.42
        lift = 0.009 * scale_k
        n_hu, n_hv = 12, 5

        bz_top, bz_bot = [], []
        for iv in range(n_hv + 1):
            zz = (hz + z_offset) + (-(h_z_half + bezel_z) + 2.0 * (h_z_half + bezel_z) * (iv / n_hv))
            rt, rb = [], []
            for iu in range(n_hu + 1):
                th_deg = th_c + (-(th_half + bezel_th) + 2.0 * (th_half + bezel_th) * (iu / n_hu))
                th = math.radians(th_deg)
                ro = shroud_bay_dorsal_radius(params, th_deg)
                rt.append(bm_h.verts.new(((ro + 0.004 * scale_k) * math.cos(th), (ro + 0.004 * scale_k) * math.sin(th), zz)))
                rb.append(bm_h.verts.new(((ro - 0.003) * math.cos(th), (ro - 0.003) * math.sin(th), zz)))
            bz_top.append(rt)
            bz_bot.append(rb)
        for iv in range(n_hv):
            for iu in range(n_hu):
                bm_h.faces.new((bz_top[iv][iu], bz_top[iv][iu + 1], bz_top[iv + 1][iu + 1], bz_top[iv + 1][iu])).material_index = 1

        grid_top, grid_bot = [], []
        for iv in range(n_hv + 1):
            zz = (hz + z_offset) + (-h_z_half + 2.0 * h_z_half * (iv / n_hv))
            rt, rb = [], []
            for iu in range(n_hu + 1):
                th_deg = th_c + (-th_half + 2.0 * th_half * (iu / n_hu))
                th = math.radians(th_deg)
                ro = shroud_bay_dorsal_radius(params, th_deg)
                rt.append(bm_h.verts.new(((ro + lift) * math.cos(th), (ro + lift) * math.sin(th), zz)))
                rb.append(bm_h.verts.new(((ro + 0.002 * scale_k) * math.cos(th), (ro + 0.002 * scale_k) * math.sin(th), zz)))
            grid_top.append(rt)
            grid_bot.append(rb)
        for iv in range(n_hv):
            for iu in range(n_hu):
                bm_h.faces.new((grid_top[iv][iu], grid_top[iv][iu + 1], grid_top[iv + 1][iu + 1], grid_top[iv + 1][iu])).material_index = 0
        for iu in range(n_hu):
            bm_h.faces.new((grid_bot[0][iu], grid_bot[0][iu + 1], grid_top[0][iu + 1], grid_top[0][iu])).material_index = 1
            bm_h.faces.new((grid_top[n_hv][iu], grid_top[n_hv][iu + 1], grid_bot[n_hv][iu + 1], grid_bot[n_hv][iu])).material_index = 1
        for iv in range(n_hv):
            bm_h.faces.new((grid_top[iv][0], grid_top[iv + 1][0], grid_bot[iv + 1][0], grid_bot[iv][0])).material_index = 1
            bm_h.faces.new((grid_bot[iv][n_hu], grid_bot[iv + 1][n_hu], grid_top[iv + 1][n_hu], grid_top[iv][n_hu])).material_index = 1

        bolt_r = 0.016 * scale_k
        for bu, bv in (
            (-0.76, -0.76), (0.0, -0.76), (+0.76, -0.76),
            (-0.76,  0.0),                (+0.76,  0.0),
            (-0.76, +0.76), (0.0, +0.76), (+0.76, +0.76),
        ):
            th_b = math.radians(th_c + bu * th_half)
            zz_b = (hz + z_offset) + bv * h_z_half
            ro_b = shroud_bay_dorsal_radius(params, math.degrees(th_b)) + lift
            _add_hex_bolt(
                bm_h,
                (ro_b * math.cos(th_b), ro_b * math.sin(th_b), zz_b),
                (math.cos(th_b), math.sin(th_b)),
                bolt_r,
                0.009 * scale_k,
                mat_idx=2,
            )

        hatch_objs.append(
            _finalize_mesh_object(
                bm_h,
                f"{prefix}_ServiceHatch_{idx}",
                coll,
                [m_hatch, mats["pocket_dark"], mats["bolt_steel"]],
                parent=parent,
                edge_split_deg=34.0,
                mirror_x=mirror_x,
            )
        )

    return {"shroud": shroud_obj, "seal": seal_obj, "hatches": hatch_objs}


# ---------------------------------------------------------------------------
# Sub-Builder 2: Sleek Block 2 Airfoil Flap Blade + Open Dorsal Knuckle Bay
# ---------------------------------------------------------------------------


def _build_flap_blade(
    params: FlapParams,
    side: SideSign,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
    pivot_empty: bpy.types.Object,
    *,
    prefix: str,
) -> bpy.types.Object:
    """Build Block 2 asymmetric airfoil blade with exact physical-meter PhysUV & open dorsal knuckle bay."""
    mirror_x = side < 0
    r_b = params.hinge_barrel_r_m
    span = params.blade_span_m
    tip_r = 0.5 * params.tip_thickness_m
    tip_center_s = span - tip_r
    rcc_w = params.rcc_cap_width_m
    scale_k = params.hull_diameter_m / 5.0
    root_chord = max(params.blade_root_m, 1e-4)

    phi0 = blade_phi_rad(0.0)
    c0, s0 = math.cos(phi0), math.sin(phi0)

    def _sn_to_piv(s: float, n: float, z: float) -> tuple[float, float, float]:
        return (s * c0 - n * s0, s * s0 + n * c0, z)

    bm = bmesh.new()
    uv_phys = bm.loops.layers.uv.new("PhysUV")
    uv_panel = bm.loops.layers.uv.new("PanelUV")

    s_fracs = [
        0.000, 0.025, 0.070, 0.130, 0.210, 0.300, 0.400, 0.500, 0.600, 0.700,
        0.770, 0.820, 0.855, 0.882, 0.905, 0.924, 0.940, 0.954, 0.966, 0.976,
        0.984, 0.990, 0.995, 0.998, 1.000,
    ]
    n_chord_segs, n_le_segs, n_te_segs = 14, 8, 8

    section_rings: list[list[bmesh.types.BMVert]] = []
    ring_snz: list[list[tuple[float, float, float]]] = []
    ring_meta: list[tuple[float, float, float, float]] = []

    for u in s_fracs:
        s_val = tip_center_s * u if u < 1.0 else span
        if u < 0.999:
            n_w, n_d = blade_profile_half_thickness(params, s_val)
            if u > 0.94:
                t_tip = (u - 0.94) / 0.06
                n_mid = 0.5 * (n_w + n_d)
                half_h = 0.5 * (n_d - n_w) * math.sqrt(max(0.06, 1.0 - 0.92 * t_tip * t_tip))
                n_w, n_d = n_mid - half_h, n_mid + half_h
        else:
            n_w0, n_d0 = blade_profile_half_thickness(params, tip_center_s)
            n_mid = 0.5 * (n_w0 + n_d0)
            n_w, n_d = n_mid - 0.006, n_mid + 0.006

        z_aft, z_fore = blade_chord_bounds_z(params, min(s_val, span - 1e-4))
        half_t = 0.5 * (n_d - n_w)
        n_mid = 0.5 * (n_w + n_d)
        r_le = min(half_t * 0.95, 0.14 * (z_fore - z_aft))
        r_te = min(half_t * 0.80, 0.10 * (z_fore - z_aft))

        z_inner_aft = z_aft + r_te
        z_inner_fore = z_fore - r_le

        loop_verts: list[bmesh.types.BMVert] = []
        loop_snz: list[tuple[float, float, float]] = []

        for ic in range(n_chord_segs + 1):
            zz = z_inner_aft + (z_inner_fore - z_inner_aft) * (ic / n_chord_segs)
            loop_verts.append(bm.verts.new(_sn_to_piv(s_val, n_w, zz)))
            loop_snz.append((s_val, n_w, zz))
        for il in range(1, n_le_segs):
            ang = math.radians(-90.0 + 180.0 * (il / n_le_segs))
            nn = n_mid + half_t * math.sin(ang)
            zz = z_inner_fore + r_le * math.cos(ang)
            loop_verts.append(bm.verts.new(_sn_to_piv(s_val, nn, zz)))
            loop_snz.append((s_val, nn, zz))
        for ic in range(n_chord_segs + 1):
            zz = z_inner_fore - (z_inner_fore - z_inner_aft) * (ic / n_chord_segs)
            loop_verts.append(bm.verts.new(_sn_to_piv(s_val, n_d, zz)))
            loop_snz.append((s_val, n_d, zz))
        for it in range(1, n_te_segs):
            ang = math.radians(90.0 + 180.0 * (it / n_te_segs))
            nn = n_mid + half_t * math.sin(ang)
            zz = z_inner_aft + r_te * math.cos(ang)
            loop_verts.append(bm.verts.new(_sn_to_piv(s_val, nn, zz)))
            loop_snz.append((s_val, nn, zz))

        section_rings.append(loop_verts)
        ring_snz.append(loop_snz)
        ring_meta.append((s_val, z_aft, z_fore, half_t))

    n_loop = len(section_rings[0])
    idx_le_start = n_chord_segs
    idx_le_end = idx_le_start + n_le_segs
    idx_dors_end = idx_le_end + n_chord_segs

    for ir in range(len(section_rings) - 1):
        s_mid = 0.5 * (ring_meta[ir][0] + ring_meta[ir + 1][0])
        is_tip_rcc = s_mid > (span - rcc_w)
        is_root_rcc = s_mid < 0.08 * scale_k
        for k in range(n_loop):
            kn = (k + 1) % n_loop
            f = bm.faces.new((
                section_rings[ir][k], section_rings[ir][kn],
                section_rings[ir + 1][kn], section_rings[ir + 1][k],
            ))
            # Slots: 0=blade_windward, 1=blade_dorsal, 2=rcc_graphite
            if is_tip_rcc or is_root_rcc:
                f.material_index = 2
            elif k < idx_le_start:
                f.material_index = 2 if (k == 0 or k == idx_le_start - 1) else 0
            elif k < idx_le_end:
                f.material_index = 2
            elif k < idx_dors_end:
                d_idx = k - idx_le_end
                f.material_index = 2 if (d_idx == 0 or d_idx == n_chord_segs - 1) else 1
            else:
                f.material_index = 2

            # Animation-locked physical-meter PhysUV = (s_m, z_m) & normalized PanelUV!
            snz_quad = (
                ring_snz[ir][k],
                ring_snz[ir][kn],
                ring_snz[ir + 1][kn],
                ring_snz[ir + 1][k],
            )
            for loop, (sv, nv, zv) in zip(f.loops, snz_quad):
                if f.material_index == 2 and (k >= idx_le_start and k < idx_le_end or k >= idx_dors_end):
                    # Continuous perimeter coordinate along swept LE/TE for crisp mitered RCC joints
                    loop[uv_phys].uv = (nv, math.hypot(sv, zv))
                else:
                    loop[uv_phys].uv = (sv, zv)
                loop[uv_panel].uv = (sv / max(span, 1e-4), (zv - params.blade_z_aft) / root_chord)

    f_tip = bm.faces.new(section_rings[-1])
    f_tip.material_index = 2
    for loop, (sv, nv, zv) in zip(f_tip.loops, ring_snz[-1]):
        loop[uv_phys].uv = (nv, zv)
        loop[uv_panel].uv = (1.0, (zv - params.blade_z_aft) / root_chord)

    f_root = bm.faces.new(list(reversed(section_rings[0])))
    f_root.material_index = 2
    for loop, (sv, nv, zv) in zip(f_root.loops, reversed(ring_snz[0])):
        loop[uv_phys].uv = (nv, zv)
        loop[uv_panel].uv = (0.0, (zv - params.blade_z_aft) / root_chord)

    # --- Windward-Shielded RCC Hinge Barrel with Recessed Dorsal Rotary Knuckle Bay ---
    # 1) Full 100% continuous windward RCC plasma shield arc (166..270 deg) spanning full blade root!
    # 2) Full 90..270 deg closed RCC end-sleeves at fore & aft root ends flanking the recessed knuckle bay!
    # This ensures ZERO metal leaks windward while exposing interlocking Ti-6Al-4V knuckles cleanly on dorsal!
    z_ba = params.blade_z_aft + 0.004
    z_bf = params.blade_z_fore - 0.004
    z_ka = params.blade_z_aft + 0.135 * scale_k
    z_kf = params.blade_z_fore - 0.135 * scale_k

    def _add_barrel_shell(ang_deg0: float, ang_deg1: float, z0: float, z1: float, *, n_arc: int, n_z: int, mat_i: int) -> None:
        r_in = max(r_b * 0.72, params.pin_radius_m * 1.15)
        o_rings: list[list[bmesh.types.BMVert]] = []
        i_rings: list[list[bmesh.types.BMVert]] = []
        for iz in range(n_z + 1):
            zz = z0 + (z1 - z0) * (iz / n_z)
            ro_v, ri_v = [], []
            for ib in range(n_arc + 1):
                ang = math.radians(ang_deg0 + (ang_deg1 - ang_deg0) * (ib / n_arc))
                ro_v.append(bm.verts.new(_sn_to_piv(r_b * math.cos(ang), r_b * math.sin(ang), zz)))
                ri_v.append(bm.verts.new(_sn_to_piv(r_in * math.cos(ang), r_in * math.sin(ang), zz)))
            o_rings.append(ro_v)
            i_rings.append(ri_v)

        for iz in range(n_z):
            zz0 = z0 + (z1 - z0) * (iz / n_z)
            zz1 = z0 + (z1 - z0) * ((iz + 1) / n_z)
            for ib in range(n_arc):
                a0 = math.radians(ang_deg0 + (ang_deg1 - ang_deg0) * (ib / n_arc))
                a1 = math.radians(ang_deg0 + (ang_deg1 - ang_deg0) * ((ib + 1) / n_arc))
                fo = bm.faces.new((o_rings[iz][ib], o_rings[iz][ib + 1], o_rings[iz + 1][ib + 1], o_rings[iz + 1][ib]))
                fo.material_index = mat_i
                for loop, uv in zip(fo.loops, [(r_b * a0, zz0), (r_b * a1, zz0), (r_b * a1, zz1), (r_b * a0, zz1)]):
                    loop[uv_phys].uv = uv
                    loop[uv_panel].uv = (0.05, (uv[1] - params.blade_z_aft) / root_chord)
                fi = bm.faces.new((i_rings[iz][ib + 1], i_rings[iz][ib], i_rings[iz + 1][ib], i_rings[iz + 1][ib + 1]))
                fi.material_index = 3
            # Edge lips closing thin shell arc cleanly
            bm.faces.new((i_rings[iz][0], o_rings[iz][0], o_rings[iz + 1][0], i_rings[iz + 1][0])).material_index = mat_i
            bm.faces.new((o_rings[iz][n_arc], i_rings[iz][n_arc], i_rings[iz + 1][n_arc], o_rings[iz + 1][n_arc])).material_index = mat_i

        # End caps closing axial ends of arc shell cleanly
        for ib in range(n_arc):
            bm.faces.new((o_rings[0][ib + 1], o_rings[0][ib], i_rings[0][ib], i_rings[0][ib + 1])).material_index = 3
            bm.faces.new((o_rings[-1][ib], o_rings[-1][ib + 1], i_rings[-1][ib + 1], i_rings[-1][ib])).material_index = 3

    # Continuous windward plasma shield (166..270 deg) across the ENTIRE blade root!
    _add_barrel_shell(166.0, 270.0, z_ba, z_bf, n_arc=16, n_z=10, mat_i=2)
    # Closed dorsal end-sleeves framing the recessed Ti-6Al-4V knuckle bay at fore & aft root ends!
    _add_barrel_shell(90.0, 166.0, z_ba, z_ka, n_arc=12, n_z=2, mat_i=2)
    _add_barrel_shell(90.0, 166.0, z_kf, z_bf, n_arc=12, n_z=2, mat_i=2)

    return _finalize_mesh_object(
        bm,
        f"{prefix}_FlapBlade",
        coll,
        [
            _mat_get(mats, "blade_windward", "tps_charcoal"),
            _mat_get(mats, "blade_dorsal", "stainless"),
            mats["rcc_graphite"],
            mats["pocket_dark"],
        ],
        parent=pivot_empty,
        edge_split_deg=34.0,
        mirror_x=mirror_x,
    )


# ---------------------------------------------------------------------------
# Sub-Builder 3: Recessed Interlocking CNC Ti-6Al-4V Rotary Piano Hinge
# ---------------------------------------------------------------------------


def _build_rotary_piano_hinge(
    params: FlapParams,
    side: SideSign,
    z_offset: float,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
    root_empty: bpy.types.Object,
    pivot_empty: bpy.types.Object,
    *,
    prefix: str,
) -> dict[str, bpy.types.Object]:
    """Build machined interlocking CNC Ti-6Al-4V rotary knuckles, MoS2 washers & shaft (0 external arms)."""
    mirror_x = side < 0
    r_hull = params.hull_radius_m
    px_abs = r_hull + params.pivot_radial_offset_m
    py = params.pivot_y_m
    scale_k = params.hull_diameter_m / 5.0
    pin_r = params.pin_radius_m
    # Sized cleanly at 0.94 * r_b: unmistakable machined Ti-6Al-4V knuckles on dorsal bay,
    # while remaining strictly inside the proven windward RCC barrel shield (0.0 mm windward leak)!
    knuckle_r = min(pin_r + 0.056 * scale_k, params.hinge_barrel_r_m * 0.94)
    knuckles = plan_hinge_knuckles(params)

    # 1. Continuous dark MoS2 dry-lube hardened steel rotary shaft + chamfered Ti bulkhead end-caps
    bm_pin = bmesh.new()
    _add_cylinder_along_z(
        bm_pin,
        (px_abs, py),
        params.bay_z_aft + z_offset + 0.022 * scale_k,
        params.bay_z_fore + z_offset - 0.022 * scale_k,
        pin_r,
        segments=32,
        mat_idx=0,
        cap_ends=True,
        bevel_end_m=0.005 * scale_k,
    )
    cap_r = knuckle_r * 1.10
    cap_h = 0.028 * scale_k
    for z_c0, z_c1 in (
        (params.bay_z_aft + z_offset + 0.004, params.bay_z_aft + z_offset + 0.004 + cap_h),
        (params.bay_z_fore + z_offset - 0.004 - cap_h, params.bay_z_fore + z_offset - 0.004),
    ):
        _add_cylinder_along_z(
            bm_pin, (px_abs, py), z_c0, z_c1, cap_r, segments=28, mat_idx=1, cap_ends=True, bevel_end_m=0.005 * scale_k
        )
    pin_obj = _finalize_mesh_object(
        bm_pin,
        f"{prefix}_HingePin",
        coll,
        [mats["mos2_pin"], mats["ti_knuckle"]],
        parent=root_empty,
        edge_split_deg=34.0,
        mirror_x=mirror_x,
    )

    # 2. Stationary shroud CNC Ti-6Al-4V knuckles + dark MoS2 thrust washers + bolted saddle ribs
    bm_sk = bmesh.new()
    for ks in knuckles:
        if ks.owner != "shroud":
            continue
        z0, z1 = ks.z0 + z_offset, ks.z1 + z_offset
        _add_cylinder_along_z(
            bm_sk,
            (px_abs, py),
            z0,
            z1,
            knuckle_r,
            segments=32,
            mat_idx=0,
            cap_ends=True,
            bevel_end_m=0.011 * scale_k,
            center_groove=(0.022 * scale_k, 0.009 * scale_k),
        )
        # Stepped dark MoS2 steel thrust collars framing each interlocking knuckle joint!
        for zb0, zb1 in ((z0 - 0.004, z0 + 0.006), (z1 - 0.006, z1 + 0.004)):
            _add_cylinder_along_z(bm_sk, (px_abs, py), zb0, zb1, knuckle_r * 0.84, segments=28, mat_idx=2)
        # Machined titanium anchor web tying knuckle cleanly into the rounded dorsal collar
        web_h = knuckle_r * 0.88
        _add_local_box(
            bm_sk,
            r_hull + 0.006,
            px_abs - pin_r * 0.12,
            py - 0.42 * web_h,
            py + 0.56 * web_h,
            z0 + 0.012,
            z1 - 0.012,
            mat_idx=0,
            bevel_m=0.009 * scale_k,
        )
        # Exposed dorsal CNC collar flange cap with twin recessed dark steel hex bolts
        _add_local_box(
            bm_sk,
            px_abs - 0.13 * scale_k,
            px_abs - 0.02 * scale_k,
            py + 0.35 * web_h,
            py + 0.86 * web_h,
            z0 + 0.018,
            z1 - 0.018,
            mat_idx=0,
            bevel_m=0.007 * scale_k,
        )
        zm = 0.5 * (z0 + z1)
        for dz_b in (-0.26 * (z1 - z0), +0.26 * (z1 - z0)):
            _add_hex_bolt(
                bm_sk,
                (px_abs - 0.075 * scale_k, py + 0.86 * web_h, zm + dz_b),
                (0.0, 1.0),
                0.012 * scale_k,
                0.007 * scale_k,
                mat_idx=1,
            )

    sk_obj = _finalize_mesh_object(
        bm_sk,
        f"{prefix}_ShroudKnuckles",
        coll,
        [mats["ti_knuckle"], mats["bolt_steel"], mats["mos2_pin"]],
        parent=root_empty,
        edge_split_deg=34.0,
        mirror_x=mirror_x,
    )

    # 3. Rotating blade CNC Ti-6Al-4V knuckles + forged bolted dorsal root tangs (0 external clevises!)
    bm_bk = bmesh.new()
    phi0 = blade_phi_rad(0.0)
    c0, s0 = math.cos(phi0), math.sin(phi0)
    for ks in knuckles:
        if ks.owner != "blade":
            continue
        z0, z1 = ks.z0, ks.z1
        _add_cylinder_along_z(
            bm_bk,
            (0.0, 0.0),
            z0,
            z1,
            knuckle_r * 1.02,
            segments=32,
            mat_idx=0,
            cap_ends=True,
            bevel_end_m=0.011 * scale_k,
            center_groove=(0.022 * scale_k, 0.009 * scale_k),
        )
        # Beveled forged titanium rotary root strap seated proud (+5mm) onto dorsal root shoulder (0 windward leak!)
        tang_len = params.hinge_barrel_r_m * 2.15
        n_d_tang = params.hinge_barrel_r_m
        pts_2d = [
            (0.0, 0.05 * n_d_tang),
            (tang_len, 0.22 * n_d_tang),
            (tang_len, 1.01 * n_d_tang),
            (0.0, 1.06 * n_d_tang),
        ]
        vb = [bm_bk.verts.new((p[0] * c0 - p[1] * s0, p[0] * s0 + p[1] * c0, z0 + 0.012)) for p in pts_2d]
        vt = [bm_bk.verts.new((p[0] * c0 - p[1] * s0, p[0] * s0 + p[1] * c0, z1 - 0.012)) for p in pts_2d]
        tang_faces = []
        tang_edges = set()
        for k in range(4):
            kn = (k + 1) % 4
            f = bm_bk.faces.new((vb[k], vb[kn], vt[kn], vt[k]))
            f.material_index = 0
            tang_faces.append(f)
            for e in f.edges:
                tang_edges.add(e)
        f_b = bm_bk.faces.new(list(reversed(vb)))
        f_t = bm_bk.faces.new(vt)
        f_b.material_index = 0
        f_t.material_index = 0
        tang_faces.extend([f_b, f_t])
        bmesh.ops.recalc_face_normals(bm_bk, faces=tang_faces)
        bm_bk.normal_update()
        res = bmesh.ops.bevel(
            bm_bk,
            geom=list(tang_edges),
            offset=0.008 * scale_k,
            offset_type="OFFSET",
            segments=2,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
        for f in res.get("faces", []):
            if f.is_valid:
                f.material_index = 0

        # Twin countersunk hex fastener heads anchoring each blade knuckle tang into the dorsal root!
        zm = 0.5 * (z0 + z1)
        s_bolt = 0.62 * tang_len
        n_bolt = 1.028 * n_d_tang
        bx_p = s_bolt * c0 - n_bolt * s0
        by_p = s_bolt * s0 + n_bolt * c0
        nx_p, ny_p = -s0, c0
        for dz_b in (-0.24 * (z1 - z0), +0.24 * (z1 - z0)):
            _add_hex_bolt(bm_bk, (bx_p, by_p, zm + dz_b), (nx_p, ny_p), 0.013 * scale_k, 0.007 * scale_k, mat_idx=2)

    bk_obj = _finalize_mesh_object(
        bm_bk,
        f"{prefix}_BladeKnuckles",
        coll,
        [mats["ti_knuckle"], mats["mos2_pin"], mats["bolt_steel"]],
        parent=pivot_empty,
        edge_split_deg=34.0,
        mirror_x=mirror_x,
    )

    return {"pin": pin_obj, "shroud_knuckles": sk_obj, "blade_knuckles": bk_obj}


# ---------------------------------------------------------------------------
# High-Level Rotary Flap Rig (Pure Stock ModuleAeroSurface Rotation!)
# ---------------------------------------------------------------------------


@dataclass
class FlapRig:
    params: FlapParams
    side: SideSign
    z_offset: float
    root_empty: bpy.types.Object
    pivot_empty: bpy.types.Object
    shroud_obj: bpy.types.Object
    blade_obj: bpy.types.Object
    seal_obj: bpy.types.Object
    hatch_objs: list[bpy.types.Object]
    hinge_objs: list[bpy.types.Object]

    def all_meshes(self) -> list[bpy.types.Object]:
        return [self.shroud_obj, self.blade_obj, self.seal_obj, *self.hatch_objs, *self.hinge_objs]


def build_flap_assembly(
    params: FlapParams,
    side: SideSign,
    *,
    z_offset: float = 0.0,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
    deploy_deg: float = 0.0,
    prefix: str | None = None,
) -> FlapRig:
    side_tag = "R" if side > 0 else "L"
    pfx = prefix or f"{params.tier_code.upper()}_{params.role.upper()}_{side_tag}"

    root_empty = bpy.data.objects.new(f"{pfx}_Root", None)
    root_empty.empty_display_size = 0.25
    coll.objects.link(root_empty)

    px, py = params.pivot_xy(side)
    pivot_empty = bpy.data.objects.new(f"{pfx}_FlapPivot", None)
    pivot_empty.empty_display_size = 0.30
    pivot_empty.location = (px, py, z_offset)
    pivot_empty.parent = root_empty
    coll.objects.link(pivot_empty)

    shroud_parts = _build_shroud_assembly(params, side, z_offset, coll, mats, root_empty, prefix=pfx)
    blade_obj = _build_flap_blade(params, side, coll, mats, pivot_empty, prefix=pfx)
    hinge_parts = _build_rotary_piano_hinge(params, side, z_offset, coll, mats, root_empty, pivot_empty, prefix=pfx)

    rig = FlapRig(
        params=params,
        side=side,
        z_offset=z_offset,
        root_empty=root_empty,
        pivot_empty=pivot_empty,
        shroud_obj=shroud_parts["shroud"],
        blade_obj=blade_obj,
        seal_obj=shroud_parts["seal"],
        hatch_objs=shroud_parts["hatches"],
        hinge_objs=[hinge_parts["pin"], hinge_parts["shroud_knuckles"], hinge_parts["blade_knuckles"]],
    )
    set_flap_deploy(rig, deploy_deg)
    return rig


def set_flap_deploy(rig: FlapRig, deploy_deg: float) -> None:
    """Pure single-axis longitudinal rotary deflection matching stock ModuleAeroSurface 1:1."""
    rig.pivot_empty.rotation_mode = "XYZ"
    rig.pivot_empty.rotation_euler = (0.0, 0.0, -rig.side * math.radians(deploy_deg))


# ---------------------------------------------------------------------------
# Sub-Builder 4: PBR-Ready 5.0 m SSTO Reference Hull & Axial Cross-Section Wafer
# ---------------------------------------------------------------------------


def build_ssto_reference_hull(
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
    *,
    hull_diameter_m: float = 5.0,
    z_aft_skirt: float = -11.8,
    z_nose_shoulder: float = 10.2,
    include_nose_ogive: bool = True,
    include_engine_bells: bool = False,
    name: str = "SSTO_RefHull_5m",
) -> bpy.types.Object:
    """High-resolution 120-segment 5.0 m hull with exact physical-meter PhysUV matching RHF-50 1:1."""
    r = 0.5 * hull_diameter_m
    bm = bmesh.new()
    uv_phys = bm.loops.layers.uv.new("PhysUV")
    uv_panel = bm.loops.layers.uv.new("PanelUV")
    n_seg = 120
    use_unified_pbr = "hull_skin" in mats

    z_stations = [(z_aft_skirt + (z_nose_shoulder - z_aft_skirt) * (i / 24.0), r) for i in range(25)]
    if include_nose_ogive:
        og_h = 1.20 * hull_diameter_m
        r_blunt = 0.06 * hull_diameter_m
        rho = (r * r + og_h * og_h) / (2.0 * r)
        for i in range(1, 21):
            t = i / 20.0
            dz = og_h * t
            rad = math.sqrt(max(0.0, rho * rho - dz * dz)) + r - rho
            rad = max(r_blunt * math.sqrt(max(0.0, 1.0 - max(0.0, (t - 0.92) / 0.08) ** 2)), rad)
            if i == 20:
                rad = 0.02
            z_stations.append((z_nose_shoulder + dz, rad))

    # Build open seam along -Y windward spine (phi = -pi / +pi) so PhysUV.x = 0 at +Y dorsal spine & +-pi*R at -Y!
    rings: list[list[bmesh.types.BMVert]] = []
    ring_phis: list[list[float]] = []
    for z, rad in z_stations:
        r_verts: list[bmesh.types.BMVert] = []
        r_phis: list[float] = []
        for k in range(n_seg + 1):
            # phi_from_dorsal in [-pi, +pi]: 0 = +Y dorsal spine, +pi/2 = +X starboard, -pi/2 = -X port, +-pi = -Y windward!
            phi_d = -math.pi + 2.0 * math.pi * (k / n_seg)
            ang = 0.5 * math.pi - phi_d  # standard math angle: 0=+X, +pi/2=+Y, -pi/2=-Y
            r_verts.append(bm.verts.new((rad * math.cos(ang), rad * math.sin(ang), z)))
            r_phis.append(phi_d)
        rings.append(r_verts)
        ring_phis.append(r_phis)

    for iz in range(len(z_stations) - 1):
        z0, r0 = z_stations[iz]
        z1, r1 = z_stations[iz + 1]
        z_mid = 0.5 * (z0 + z1)
        is_nose_tip = include_nose_ogive and z_mid > z_nose_shoulder + 0.85 * 1.2 * hull_diameter_m
        is_collar = (z_mid < z_aft_skirt + 0.45) or (include_nose_ogive and abs(z_mid - z_nose_shoulder) < 0.30)
        for k in range(n_seg):
            f = bm.faces.new((rings[iz][k], rings[iz][k + 1], rings[iz + 1][k + 1], rings[iz + 1][k]))
            if use_unified_pbr:
                if is_nose_tip:
                    f.material_index = 1
                elif is_collar:
                    f.material_index = 2
                else:
                    f.material_index = 0
            else:
                phi_mid = 0.5 * (ring_phis[iz][k] + ring_phis[iz][k + 1])
                is_windward = abs(phi_mid) > math.radians(85.0)
                if is_nose_tip:
                    f.material_index = 2
                elif is_collar and not is_windward:
                    f.material_index = 3
                elif is_windward:
                    f.material_index = 1
                else:
                    f.material_index = 0

            p0, p1 = ring_phis[iz][k], ring_phis[iz][k + 1]
            uv_quad = [
                (r0 * p0, z0),
                (r0 * p1, z0),
                (r1 * p1, z1),
                (r1 * p0, z1),
            ]
            pan_quad = [
                (k / n_seg, z0),
                ((k + 1) / n_seg, z0),
                ((k + 1) / n_seg, z1),
                (k / n_seg, z1),
            ]
            for loop, uvp, uvn in zip(f.loops, uv_quad, pan_quad):
                loop[uv_phys].uv = uvp
                loop[uv_panel].uv = uvn

    bm.faces.new(list(reversed(rings[0][:-1]))).material_index = 2 if use_unified_pbr else 3
    bm.faces.new(rings[-1][:-1]).material_index = 1 if use_unified_pbr else 2

    if include_nose_ogive or include_engine_bells:
        bell_r_top, bell_r_bot, bell_h = 0.38, 0.68, 1.05
        bell_mat = 1 if use_unified_pbr else 2
        for ie in range(3):
            ea = math.radians(90.0 + 120.0 * ie)
            ex, ey = 0.92 * math.cos(ea), 0.92 * math.sin(ea)
            rb0 = [bm.verts.new((ex + bell_r_top * math.cos(2 * math.pi * k / 24), ey + bell_r_top * math.sin(2 * math.pi * k / 24), z_aft_skirt)) for k in range(24)]
            rb1 = [bm.verts.new((ex + bell_r_bot * math.cos(2 * math.pi * k / 24), ey + bell_r_bot * math.sin(2 * math.pi * k / 24), z_aft_skirt - bell_h)) for k in range(24)]
            for k in range(24):
                kn = (k + 1) % 24
                bm.faces.new((rb1[k], rb1[kn], rb0[kn], rb0[k])).material_index = bell_mat

    mat_slots = (
        [mats["hull_skin"], mats["rcc_graphite"], mats["hull_accent"]]
        if use_unified_pbr
        else [mats["hull_steel"], mats["hull_tps"], mats["rcc_graphite"], mats["hull_accent"]]
    )
    return _finalize_mesh_object(bm, name, coll, mat_slots, edge_split_deg=34.0)


def build_axial_cross_section_wafer(
    params: FlapParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> None:
    """True sunlit CAD axial cross-section wafer (concept_02 Panel C) showing rounded teardrop shroud & 0/45/85 sweep."""
    r_hull = params.hull_radius_m
    r_in_hull = r_hull - 0.14
    t0, t1 = params.wrap_windward_deg, params.wrap_dorsal_deg
    px_abs = r_hull + params.pivot_radial_offset_m
    py = params.pivot_y_m
    scale_k = params.hull_diameter_m / 5.0

    def _extrude_2d_loop(
        loop_xy: list[tuple[float, float]],
        z0: float,
        z1: float,
        name: str,
        mat_top: bpy.types.Material,
        mat_side: bpy.types.Material,
        mirror_x: bool = False,
    ) -> None:
        bm = bmesh.new()
        vb = [bm.verts.new((p[0], p[1], z0)) for p in loop_xy]
        vt = [bm.verts.new((p[0], p[1], z1)) for p in loop_xy]
        n = len(loop_xy)
        for k in range(n):
            kn = (k + 1) % n
            bm.faces.new((vb[k], vb[kn], vt[kn], vt[k])).material_index = 1
        bm.faces.new(list(reversed(vb))).material_index = 0
        bm.faces.new(vt).material_index = 0
        _finalize_mesh_object(bm, name, coll, [mat_top, mat_side], edge_split_deg=34.0, mirror_x=mirror_x)

    n_seg = 120
    bm_hull = bmesh.new()
    z0_h, z1_h = -0.18, +0.18
    r_out_b = [bm_hull.verts.new((r_hull * math.cos(2 * math.pi * k / n_seg), r_hull * math.sin(2 * math.pi * k / n_seg), z0_h)) for k in range(n_seg)]
    r_out_t = [bm_hull.verts.new((r_hull * math.cos(2 * math.pi * k / n_seg), r_hull * math.sin(2 * math.pi * k / n_seg), z1_h)) for k in range(n_seg)]
    r_in_b = [bm_hull.verts.new((r_in_hull * math.cos(2 * math.pi * k / n_seg), r_in_hull * math.sin(2 * math.pi * k / n_seg), z0_h)) for k in range(n_seg)]
    r_in_t = [bm_hull.verts.new((r_in_hull * math.cos(2 * math.pi * k / n_seg), r_in_hull * math.sin(2 * math.pi * k / n_seg), z1_h)) for k in range(n_seg)]
    for k in range(n_seg):
        kn = (k + 1) % n_seg
        ang_deg = (k + 0.5) * 360.0 / n_seg
        is_wind = 175.0 <= ang_deg <= 365.0
        bm_hull.faces.new((r_in_t[k], r_out_t[k], r_out_t[kn], r_in_t[kn])).material_index = 1 if is_wind else 0
        bm_hull.faces.new((r_out_b[k], r_out_b[kn], r_out_t[kn], r_out_t[k])).material_index = 1 if is_wind else 0
        bm_hull.faces.new((r_in_b[kn], r_in_b[k], r_in_t[k], r_in_t[kn])).material_index = 2
    _finalize_mesh_object(
        bm_hull,
        "Slice_HullRing",
        coll,
        [_mat_get(mats, "cut_cap", "blade_dorsal"), _mat_get(mats, "tps_charcoal", "blade_windward"), mats["pocket_dark"]],
        edge_split_deg=34.0,
    )

    cheek_in = cheek_lip_inner_arc_xy(params, side=1, n_pts=16)
    t_w_top = -8.8
    r_cheek_out = params.hinge_barrel_r_m + params.cheek_clearance_m + params.cheek_thickness_m
    ang_tip = math.radians(-(90.0 + (NOMINAL_DEPLOY_DEG - FOLDED_PHI_DEG)))
    cheek_outer_tip = (px_abs + r_cheek_out * math.cos(ang_tip), py + r_cheek_out * math.sin(ang_tip))
    wind_outer = [
        (shroud_bay_windward_radius(params, t0 + (t_w_top - t0) * i / 18.0) * math.cos(math.radians(t0 + (t_w_top - t0) * i / 18.0)),
         shroud_bay_windward_radius(params, t0 + (t_w_top - t0) * i / 18.0) * math.sin(math.radians(t0 + (t_w_top - t0) * i / 18.0)))
        for i in range(19)
    ]
    if math.hypot(wind_outer[-1][0] - cheek_outer_tip[0], wind_outer[-1][1] - cheek_outer_tip[1]) > 0.015:
        wind_outer.append(cheek_outer_tip)
    th_in0 = math.degrees(math.atan2(cheek_in[0][1], cheek_in[0][0]))
    wind_in = [
        (r_hull * math.cos(math.radians(th_in0 + (t0 - th_in0) * i / 10.0)),
         r_hull * math.sin(math.radians(th_in0 + (t0 - th_in0) * i / 10.0)))
        for i in range(11)
    ]
    wind_loop = wind_outer + list(reversed(cheek_in)) + wind_in[1:-1]

    t_d_lip = 2.4
    dors_in = dorsal_collar_inner_arc_xy(params, side=1, n_pts=12)
    dors_outer = [
        (shroud_bay_dorsal_radius(params, t_d_lip + (t1 - t_d_lip) * i / 20.0) * math.cos(math.radians(t_d_lip + (t1 - t_d_lip) * i / 20.0)),
         shroud_bay_dorsal_radius(params, t_d_lip + (t1 - t_d_lip) * i / 20.0) * math.sin(math.radians(t_d_lip + (t1 - t_d_lip) * i / 20.0)))
        for i in range(21)
    ]
    lip_mid = (
        0.5 * (dors_outer[0][0] + dors_in[-1][0]) + 0.016 * scale_k,
        0.5 * (dors_outer[0][1] + dors_in[-1][1]) + 0.020 * scale_k,
    )
    th_d_in0 = math.degrees(math.atan2(dors_in[0][1], dors_in[0][0]))
    dors_hull = [
        (r_hull * math.cos(math.radians(t1 + (th_d_in0 - t1) * i / 12.0)),
         r_hull * math.sin(math.radians(t1 + (th_d_in0 - t1) * i / 12.0)))
        for i in range(13)
    ]
    dors_loop = dors_outer + dors_hull[1:-1] + dors_in + [lip_mid]

    m_tps = _mat_get(mats, "tps_charcoal", "blade_windward")
    m_st = _mat_get(mats, "stainless", "blade_dorsal")
    for side in (-1, 1):
        mir = side < 0
        st_tag = "R" if side > 0 else "L"
        _extrude_2d_loop(wind_loop, -0.18, +0.18, f"Slice_Cheek_{st_tag}", mats["rcc_graphite"], m_tps, mirror_x=mir)
        _extrude_2d_loop(dors_loop, -0.18, +0.18, f"Slice_Collar_{st_tag}", m_st, mats["pocket_dark"], mirror_x=mir)

        bm_p = bmesh.new()
        _add_cylinder_along_z(bm_p, (px_abs, py), -0.19, +0.23, params.pin_radius_m, segments=24, mat_idx=0)
        sx, sy = seal_center_xy(params, side=1)
        _add_cylinder_along_z(bm_p, (sx, sy), -0.19, +0.23, params.seal_radius_m, segments=18, mat_idx=1)
        _finalize_mesh_object(bm_p, f"Slice_PinSeal_{st_tag}", coll, [mats["mos2_pin"], mats["seal_graphite"]], edge_split_deg=34.0, mirror_x=mir)

    m_00 = _make_p1_material("Slice_00_Steel", (0.76, 0.80, 0.85, 1.0), metallic=0.38, roughness=0.36)
    m_45 = _make_p1_material("Slice_45_Blue", (0.28, 0.56, 0.88, 1.0), metallic=0.25, roughness=0.40)
    m_85 = _make_p1_material("Slice_85_Amber", (0.86, 0.58, 0.20, 1.0), metallic=0.25, roughness=0.40)
    profile_2d = blade_cross_section_points(params, n_barrel_arc=18, n_span_pts=16, n_tip_arc=12)

    for deg, tag, mat_p, z_off in ((0.0, "00", m_00, +0.08), (45.0, "45", m_45, 0.00), (85.0, "85", m_85, -0.08)):
        phi = blade_phi_rad(deg)
        c, s = math.cos(phi), math.sin(phi)
        blade_xy = [(px_abs + pt[0] * c - pt[1] * s, py + pt[0] * s + pt[1] * c) for pt in profile_2d]
        for side in (-1, 1):
            _extrude_2d_loop(blade_xy, z_off - 0.04, z_off + 0.04, f"Slice_Blade_{tag}_{'R' if side > 0 else 'L'}", mat_p, mat_p, mirror_x=(side < 0))


def build_af50_ssto_scene(
    deploy_deg: float = 45.0,
    *,
    mats: dict[str, bpy.types.Material] | None = None,
    include_nose_ogive: bool = True,
) -> dict[str, Any]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    mat_dict = mats if mats is not None else create_phase1_materials()

    hull_coll = _ensure_collection("SSTO_Context")
    flaps_coll = _ensure_collection("AF50_Peregrine")

    z_aft = -6.6
    z_fwd = 6.9
    hull_obj = build_ssto_reference_hull(
        hull_coll,
        mat_dict,
        hull_diameter_m=5.0,
        z_aft_skirt=-11.8,
        z_nose_shoulder=10.2,
        include_nose_ogive=include_nose_ogive,
        include_engine_bells=True,
    )
    rigs = {
        "aft_r": build_flap_assembly(AF50_AFT, 1, z_offset=z_aft, coll=flaps_coll, mats=mat_dict, deploy_deg=deploy_deg),
        "aft_l": build_flap_assembly(AF50_AFT, -1, z_offset=z_aft, coll=flaps_coll, mats=mat_dict, deploy_deg=deploy_deg),
        "fwd_r": build_flap_assembly(AF50_FWD, 1, z_offset=z_fwd, coll=flaps_coll, mats=mat_dict, deploy_deg=deploy_deg),
        "fwd_l": build_flap_assembly(AF50_FWD, -1, z_offset=z_fwd, coll=flaps_coll, mats=mat_dict, deploy_deg=deploy_deg),
    }
    return {"scene": scene, "mats": mat_dict, "hull_obj": hull_obj, "rigs": rigs, "z_aft": z_aft, "z_fwd": z_fwd}
