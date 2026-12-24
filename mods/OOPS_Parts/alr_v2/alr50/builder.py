"""ALR-50 Phase 1 assembly: ALR50_Root -> ALR50_Model -> shells, bulkhead and 8 shared Leg_XXX rigs."""

from __future__ import annotations

from dataclasses import dataclass, field
import math

import bmesh
import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

import actuator
import collar
import detail_maps
import footpad
import kinematics as K
from mesh_utils import (CHARCOAL, DARK, GUNMETAL, MATERIAL_NAMES, STEEL, WHITE, add_object, finish, lathe,
                        tri_count)
import primary_leg

# name -> (sRGB 0-255, metallic, roughness)
BLOCKOUT = {
    "ALR50_CeramicWhite": ((193, 194, 193), 0.0, 0.62),
    "ALR50_CharcoalTPS": ((51, 55, 61), 0.0, 0.80),
    "ALR50_SlateGunmetal": ((98, 102, 107), 0.55, 0.48),
    "ALR50_DarkRecess": ((33, 35, 39), 0.1, 0.75),
    "ALR50_SatinSteel": ((150, 153, 157), 0.85, 0.38),
    "ALR50_PolishedChrome": ((186, 189, 194), 1.0, 0.16),
    "ALR50_DryFilmPin": ((92, 94, 98), 0.6, 0.45),
    "ALR50_ThermalSole": ((49, 52, 57), 0.0, 0.85),
    "ALR50_ThermalBulkhead": ((40, 42, 46), 0.0, 0.85),
}


@dataclass
class LegRig:
    root: bpy.types.Object
    blade: bpy.types.Object
    frame: bpy.types.Object
    sleeve: bpy.types.Object
    rod: bpy.types.Object
    parts: list[bpy.types.Object] = field(default_factory=list)


@dataclass
class Assembly:
    root: bpy.types.Object
    shells: dict[int, bpy.types.Object]
    bulkhead: bpy.types.Object
    rings: dict[str, bpy.types.Object]
    legs: dict[int, LegRig]
    props: dict[str, bpy.types.Object] = field(default_factory=dict)
    leg_count: int = K.DEFAULT_LEG_COUNT


def _linear(c: int) -> float:
    v = c / 255.0
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def make_materials() -> None:
    for name in MATERIAL_NAMES:
        rgb, metal, rough = BLOCKOUT[name]
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Base Color"].default_value = (*(_linear(c) for c in rgb), 1.0)
        bsdf.inputs["Metallic"].default_value = metal
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Specular IOR Level"].default_value = 0.4


def build_assembly() -> Assembly:
    make_materials()
    root = add_object("ALR50_Root", None, None)
    model = add_object("ALR50_Model", None, root)
    shells = {n: add_object(f"TankShell_{n}x", collar.build_tank_shell(n), model) for n in K.LEG_SETS}
    bulkhead = add_object("EngineBulkhead", collar.build_bulkhead(), model)
    rings = {p: add_object(f"MountPlate_{p}", collar.build_mount_rings(p), model) for p in K.ENGINE_MOUNTS}

    bm = bmesh.new()
    primary_leg.add_blade(bm)
    footpad.add_sole(bm)
    blade_mesh = finish(bm, "BladeBeam")  # one rigid mesh: beam, yoke, saddle and sole
    frame_mesh, sleeve_mesh, rod_mesh = actuator.build_frame(), actuator.build_sleeve(), actuator.build_rod()
    pin_mesh = collar.build_hinge_pins()
    for n, shell in shells.items():
        detail_maps.assign_uv(shell.data, "shell", K.LEG_SETS[n])
    detail_maps.assign_uv(blade_mesh, "blade")
    detail_maps.assign_uv(frame_mesh, "door")
    detail_maps.assign_uv(bulkhead.data, "bulkhead")
    for mesh in (sleeve_mesh, rod_mesh, pin_mesh, *(r.data for r in rings.values())):
        detail_maps.assign_uv(mesh, "neutral")

    legs = {}
    for az in K.LEG_AZIMUTHS:
        tag = f"{az:03d}"
        leg = add_object(f"Leg_{tag}", None, model)
        leg.rotation_euler = (0.0, 0.0, math.radians(az))
        blade = add_object(f"BladeBeam_{tag}", blade_mesh, leg)
        blade.location = (K.R_HINGE, 0.0, K.Z_HINGE)
        frame = add_object(f"ActuatorFrame_{tag}", frame_mesh, leg)
        frame.location = (K.R_FRAME_HINGE, 0.0, K.Z_FRAME_HINGE)
        sleeve = add_object(f"PusherSleeve_{tag}", sleeve_mesh, frame)
        rod = add_object(f"PusherRod_{tag}", rod_mesh, frame)
        pins = add_object(f"HingePins_{tag}", pin_mesh, leg)
        legs[az] = LegRig(leg, blade, frame, sleeve, rod, [blade, frame, sleeve, rod, pins])
    asm = Assembly(root, shells, bulkhead, rings, legs)
    set_leg_count(asm, K.DEFAULT_LEG_COUNT)
    set_engine_mount(asm, "7x")
    set_state(asm, 1.0)
    return asm


def _show(obj: bpy.types.Object, visible: bool) -> None:
    obj.hide_render = obj.hide_viewport = not visible


def set_leg_count(asm: Assembly, count: int) -> None:
    asm.leg_count = count
    for n, shell in asm.shells.items():
        _show(shell, n == count)
    for az, rig in asm.legs.items():
        for part in rig.parts:
            _show(part, az in K.LEG_SETS[count])


def set_engine_mount(asm: Assembly, pattern: str) -> None:
    for name, ring in asm.rings.items():
        _show(ring, name == pattern)


def set_state(asm: Assembly, t: float) -> None:
    st = K.evaluate_state(t)
    for rig in asm.legs.values():
        rig.blade.rotation_euler = (0.0, st.phi, 0.0)
        rig.frame.rotation_euler = (0.0, -st.alpha, 0.0)
        rig.sleeve.location = (0.0, 0.0, -st.sleeve_ext)
        rig.rod.location = (0.0, 0.0, -st.rod_ext)
    bpy.context.view_layer.update()


def triangle_report(asm: Assembly) -> dict[str, int]:
    leg = sum(tri_count(p.data) for p in asm.legs[0].parts)
    active = tri_count(asm.shells[asm.leg_count].data) + tri_count(asm.bulkhead.data) + leg * asm.leg_count
    rings = {n: tri_count(r.data) for n, r in asm.rings.items()}
    return {
        "leg": leg,
        "active_4leg_1x": active + rings["1x"],
        "active_4leg_7x": active + rings["7x"],
        "active_4leg_13x": active + rings["13x"],
        "serialized": sum(tri_count(s.data) for s in asm.shells.values()) + tri_count(asm.bulkhead.data)
        + sum(rings.values()) + leg * len(asm.legs),
        **{p.name.rsplit("_", 1)[0]: tri_count(p.data) for p in asm.legs[0].parts},
        **{s.name: tri_count(s.data) for s in asm.shells.values()},
        "EngineBulkhead": tri_count(asm.bulkhead.data),
    }


def _bvh(obj: bpy.types.Object) -> BVHTree:
    verts = [obj.matrix_world @ v.co for v in obj.data.vertices]
    return BVHTree.FromPolygons(verts, [tuple(p.vertices) for p in obj.data.polygons])


def mesh_collisions(asm: Assembly, t: float) -> list[str]:
    """Intersecting face pairs between separately moving meshes, measured on the real geometry."""
    set_state(asm, t)
    shell = _bvh(asm.shells[asm.leg_count])
    rig = asm.legs[0]
    trees = {n: _bvh(o) for n, o in (("blade", rig.blade), ("frame", rig.frame), ("sleeve", rig.sleeve),
                                     ("rod", rig.rod))}
    pairs = [("blade", "frame"), ("blade", "sleeve"), ("blade", "rod"), ("frame", "sleeve"), ("frame", "rod"),
             ("sleeve", "rod")]
    hits = [f"t={t:.2f} shell/{n}: {len(h)}" for n, tree in trees.items() if (h := shell.overlap(tree))]
    return hits + [f"t={t:.2f} {a}/{b}: {len(h)}" for a, b in pairs if (h := trees[a].overlap(trees[b]))]


def cluster_collisions(asm: Assembly, t: float) -> list[str]:
    """Shell and neighbour-leg intersections for every active leg at the current leg count."""
    set_state(asm, t)
    shell = _bvh(asm.shells[asm.leg_count])
    trees = {az: [_bvh(o) for o in (asm.legs[az].blade, asm.legs[az].frame)] for az in K.LEG_SETS[asm.leg_count]}
    hits = [f"t={t:.2f} shell/{az}" for az, pair in trees.items() if any(shell.overlap(b) for b in pair)]
    azs = list(trees)
    return hits + [f"t={t:.2f} {a}/{b}" for a, b in zip(azs, azs[1:] + azs[:1])
                   if any(p.overlap(q) for p in trees[a] for q in trees[b])]


# --- Render-only reference props ------------------------------------------------------------------
def add_reference_props(asm: Assembly) -> None:
    r = K.R_TANK
    z0, z1 = K.Z_TOP + 0.012, K.Z_TOP + 2.7
    bm = bmesh.new()
    prof = [(0, z0), (r - 0.02, z0), (r, z0 + 0.02), (r, z0 + 1.5), (r - 0.01, z0 + 1.512), (r, z0 + 1.524),
            (r, z1 - 0.02), (r - 0.02, z1), (0, z1)]
    lathe(bm, prof, 96, Matrix.Identity(4), lambda i: DARK if i in (3, 4) else WHITE)
    asm.props["tank"] = add_object("Ref_UpperTank_5m", finish(bm, "Ref_UpperTank_5m"), asm.root)

    bm = bmesh.new()
    z = K.Z_AFT
    exit_z = z - K.VECTOR_BELL_DEPTH
    bell = [(0.0, z + 0.05), (0.30, z + 0.05), (0.30, z - 0.10), (0.20, z - 0.14), (0.20, z - 0.42), (0.27, z - 0.46),
            (0.27, z - 0.56), (0.155, z - 0.66), (0.25, z - 0.86), (0.36, z - 1.12), (0.385, z - 1.12),
            (0.395, z - 1.17), (0.375, z - 1.18), (0.45, z - 1.42), (0.50, z - 1.62), (0.525, exit_z),
            (0.510, exit_z), (0.44, z - 1.42), (0.24, z - 0.88), (0.0, z - 0.70)]
    for x, y in K.ENGINE_MOUNTS["7x"].nodes:
        lathe(bm, bell, 28, Matrix.Translation((x, y, 0)),
              lambda i: DARK if i >= 15 else STEEL if 9 <= i <= 11 else CHARCOAL if i > 6 else GUNMETAL)
    asm.props["engines"] = add_object("Ref_EngineCluster_7x", finish(bm, "Ref_EngineCluster_7x"), asm.root)

    mesh = bpy.data.meshes.new("Ref_GroundDeck")
    h, gz = 60.0, K.Z_SOLE_DEPLOYED
    mesh.from_pydata([Vector(p) for p in ((-h, -h, gz), (h, -h, gz), (h, h, gz), (-h, h, gz))], [], [(0, 1, 2, 3)])
    asm.props["ground"] = add_object("Ref_GroundDeck", mesh, asm.root)
