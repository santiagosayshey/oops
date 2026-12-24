"""ALR-50 integrated 5.00 m aft tank shells, curved recessed bays and the engine bulkhead."""

from __future__ import annotations

import math

import bmesh
from mathutils import Matrix, Vector
from mathutils.geometry import delaunay_2d_cdt

import kinematics as K
from mesh_utils import BULKHEAD, CHARCOAL, DARK, GUNMETAL, PIN, WHITE, finish, lathe, plate, rod_y

BASE_SEGS = 48
STEP = 360.0 / BASE_SEGS
PATCH_HALF_DEG = 15.0  # hull sector around each leg that is re-triangulated around the curved bays
R = K.R_TANK
CONDUIT_AZ = 30.0
LATCH_AZ = (45.0, 135.0, 150.0, 210.0, 225.0, 315.0, 330.0)
SEAM_Z = 1.950
RING_SEGS = 18

# (r, z, material of the strip above this row)
PROFILE: tuple[tuple[float, float, int], ...] = (
    (K.R_SKIRT_INNER, K.Z_SHELL_CAP, CHARCOAL),
    (K.R_SKIRT_INNER, K.Z_AFT, CHARCOAL),
    (R - 0.018, K.Z_AFT, CHARCOAL),
    (R, K.Z_AFT + 0.018, CHARCOAL),
    (R, K.Z_AFT + 0.050, DARK),
    (R - 0.010, K.Z_AFT + 0.058, DARK),
    (R, K.Z_AFT + 0.066, CHARCOAL),  # skirt strip: holds the hinge bays
    (R, K.Z_SKIRT_TOP - 0.012, DARK),
    (R - 0.010, K.Z_SKIRT_TOP, DARK),
    (R, K.Z_SKIRT_TOP + 0.012, WHITE),  # hull strip: holds the actuator bays
    (R, SEAM_Z - 0.012, DARK),
    (R - 0.009, SEAM_Z, DARK),
    (R, SEAM_Z + 0.012, WHITE),
    (R, K.Z_TOP - 0.020, WHITE),
    (R - 0.018, K.Z_TOP, GUNMETAL),
)
BAY_ROW, POCKET_ROW = 6, 9


def _on_hull(y: float, z: float, r: float = R) -> Vector:
    return Vector((math.sqrt(r * r - y * y), y, z))


def _windowed_patch(bm: bmesh.types.BMesh, low: list[bmesh.types.BMVert], high: list[bmesh.types.BMVert],
                    turn: Matrix, outline: list[K.Vec2], back_x: float, mat: int) -> None:
    """Fill one hull sector around a curved opening, then add its bezel, straight walls and back plate."""
    inv = turn.inverted()

    def flat(v: Vector) -> Vector:
        p = inv @ v
        return Vector((R * math.atan2(p.y, p.x), p.z))

    lip = [bm.verts.new(turn @ _on_hull(y, z)) for y, z in K.offset_polygon(outline, -K.BEZEL)]
    verts = [*low, *high[::-1], *lip]
    n_rim, n_lip = len(low) + len(high), len(lip)
    rim = [(i, (i + 1) % n_rim) for i in range(n_rim)]
    hole = [(n_rim + i, n_rim + (i + 1) % n_lip) for i in range(n_lip)]
    pts = [flat(v.co) for v in verts]
    _, _, tris, orig, _, _ = delaunay_2d_cdt(pts, rim + hole, [], 1, 1e-6)
    planes = K._half_planes([(p.x, p.y) for p in pts[n_rim:]])
    for tri in tris:
        c = sum((pts[orig[k][0]] for k in tri), Vector((0.0, 0.0))) / 3
        if K._inside(planes, c.x, c.y) < 0.0:
            bm.faces.new([verts[orig[k][0]] for k in tri]).material_index = mat

    throat = [bm.verts.new(turn @ _on_hull(y, z, R - K.BEZEL)) for y, z in outline]
    back = [bm.verts.new(turn @ Vector((back_x, y, z))) for y, z in outline]
    for a, b, m in ((lip, throat, GUNMETAL), (throat, back, GUNMETAL)):
        for i in range(n_lip):
            k = (i + 1) % n_lip
            bm.faces.new((a[i], a[k], b[k], b[i])).material_index = m
    bm.faces.new(back).material_index = DARK


def leg_hardware(bm: bmesh.types.BMesh, turn: Matrix) -> None:
    """Twin hinge lugs, curved bulkhead ribs and the fixed frame-pivot bosses for one azimuth."""
    xh, zh = K.R_HINGE, K.Z_HINGE
    arc = [(xh + K.LUG_R * math.cos(a), zh + K.LUG_R * math.sin(a))
           for a in (math.radians(d) for d in range(-90, 91, 45))]
    lug = [(K.BAY_BACK_X - 0.012, zh - 0.165), *arc, (K.BAY_BACK_X - 0.012, zh + 0.165)]
    moon = [(K.R_FRAME_HINGE + K.PIVOT_BOSS_O + K.PIVOT_R * math.cos(a), K.Z_FRAME_HINGE + K.PIVOT_R * math.sin(a))
            for a in (math.radians(d) for d in range(90, 271, 45))]
    for s in (-1, 1):
        plate(bm, lug, K.LUG_Y[0], K.LUG_Y[1], 0.010, lambda a, b, t, s=s: turn @ Vector((a, s * t, b)), GUNMETAL)
        boss = sorted((s * K.PIVOT_BOSS_Y0, s * (K.POCKET_HALF_HI + 0.012)))
        plate(bm, moon, *boss, 0.0, lambda a, b, t: turn @ Vector((a, t, b)), GUNMETAL)
    for z in K.RIB_Z:
        half = min(K.pocket_half(z - K.RIB_T / 2), K.pocket_half(z + K.RIB_T / 2)) + 0.004
        ys = [half * k / 4 for k in range(-4, 5)]
        rib = [(K.rib_x(y), y) for y in ys] + [(K.POCKET_BACK_X - 0.010, half), (K.POCKET_BACK_X - 0.010, -half)]
        plate(bm, rib, z - K.RIB_T / 2, z + K.RIB_T / 2, 0.0, lambda a, b, t: turn @ Vector((a, b, t)), GUNMETAL)


def _conformal_strip(bm: bmesh.types.BMesh, az: float, half_w: float, r0: float, r1: float, z0: float, z1: float,
                     mat: int, chamfer: float = 0.0) -> None:
    turn = Matrix.Rotation(math.radians(az), 4, "Z")
    ramp = (r1 - R) * 1.2
    poly = [(r0, z0), (r1, z0 + ramp), (r1, z1 - ramp), (r0, z1)]
    plate(bm, poly, -half_w, half_w, chamfer, lambda a, b, t: turn @ Vector((a, t, b)), mat)


def _fan(bm: bmesh.types.BMesh, ring: list[bmesh.types.BMVert], z: float, mat: int) -> None:
    """Close a ring with a centre fan, so end caps split cleanly into 30 deg wedges."""
    hub = bm.verts.new((0.0, 0.0, z))
    for a, b in zip(ring, ring[1:] + ring[:1]):
        bm.faces.new((a, b, hub)).material_index = mat


def add_hull(bm: bmesh.types.BMesh, azimuths: tuple[int, ...]) -> None:
    """Watertight skin with curved bays at the given azimuths."""
    grid = [[bm.verts.new((r * math.cos(math.radians(j * STEP)), r * math.sin(math.radians(j * STEP)), z))
             for j in range(BASE_SEGS)] for r, z, _ in PROFILE]
    span = round(PATCH_HALF_DEG / STEP)

    def in_patch(j: int) -> bool:
        mid = (j + 0.5) * STEP
        return any(abs((mid - z + 180.0) % 360.0 - 180.0) < PATCH_HALF_DEG for z in azimuths)

    for i in range(len(PROFILE) - 1):
        for j in range(BASE_SEGS):
            if i in (BAY_ROW, POCKET_ROW) and in_patch(j):
                continue
            k = (j + 1) % BASE_SEGS
            bm.faces.new((grid[i][j], grid[i][k], grid[i + 1][k], grid[i + 1][j])).material_index = PROFILE[i][2]
    _fan(bm, grid[0], PROFILE[0][1], DARK)
    _fan(bm, grid[-1], PROFILE[-1][1], GUNMETAL)
    for az in azimuths:
        turn = Matrix.Rotation(math.radians(az), 4, "Z")
        cols = [(round(az / STEP) + d) % BASE_SEGS for d in range(-span, span + 1)]
        for row, outline, back_x in ((BAY_ROW, K.bay_outline(), K.BAY_BACK_X),
                                     (POCKET_ROW, K.pocket_outline(), K.POCKET_BACK_X)):
            _windowed_patch(bm, [grid[row][c] for c in cols], [grid[row + 1][c] for c in cols], turn, outline,
                            back_x, PROFILE[row][2])
    if any(not e.is_manifold for e in bm.edges):
        raise RuntimeError("tank skin is not watertight")


def add_conduit(bm: bmesh.types.BMesh) -> None:
    _conformal_strip(bm, CONDUIT_AZ, 0.075, R - 0.012, R + 0.055, K.Z_SKIRT_TOP + 0.08, K.Z_TOP - 0.05, WHITE, 0.012)
    for z in (-0.65, 0.55, 1.75):
        _conformal_strip(bm, CONDUIT_AZ, 0.102, R - 0.014, R + 0.066, z - 0.055, z + 0.055, GUNMETAL)


def add_latch(bm: bmesh.types.BMesh, az: float) -> None:
    _conformal_strip(bm, az, 0.050, R - 0.012, R + 0.034, K.Z_SKIRT_TOP - 0.17, K.Z_SKIRT_TOP + 0.10, GUNMETAL)


def build_tank_shell(leg_count: int):
    """Watertight shell with bays only at this leg count's azimuths."""
    azimuths = K.LEG_SETS[leg_count]
    bm = bmesh.new()
    add_hull(bm, azimuths)
    for az in azimuths:
        leg_hardware(bm, Matrix.Rotation(math.radians(az), 4, "Z"))
    add_conduit(bm)
    for az in LATCH_AZ:
        add_latch(bm, az)
    return finish(bm, f"TankShell_{leg_count}x")


def build_hinge_pins():
    """Aft hinge pin for one leg (leg-local); the frame pivot is carried by the half-moon bosses."""
    bm = bmesh.new()
    rod_y(bm, K.R_HINGE, K.Z_HINGE, K.HINGE_PIN_R, -0.418, 0.418, 0.0, 12, PIN)
    return finish(bm, "HingePins")


def build_bulkhead():
    """Recessed dark thermal plate with concentric ribs."""
    z = K.Z_BULKHEAD
    prof: list[K.Vec2] = [(0.0, z)]
    for r in (0.72, 1.90):
        prof += [(r - 0.035, z), (r - 0.022, z - 0.014), (r + 0.022, z - 0.014), (r + 0.035, z)]
    prof += [(K.R_SKIRT_INNER - 0.010, z), (K.R_SKIRT_INNER - 0.010, z + 0.006), (0.0, z + 0.006)]
    bm = bmesh.new()
    lathe(bm, prof, 36, Matrix.Identity(4), BULKHEAD)
    return finish(bm, "EngineBulkhead")


def build_mount_rings(pattern: str):
    """Raised gunmetal V-rings at one EngineMount pattern; the buried top side is left open."""
    z = K.Z_BULKHEAD
    mount = K.ENGINE_MOUNTS[pattern]
    r = mount.ring_od / 2
    bm = bmesh.new()
    for x, y in mount.nodes:
        lathe(bm, [(r - 0.044, z + 0.003), (r - 0.022, z - 0.022), (r, z + 0.003)], RING_SEGS,
              Matrix.Translation((x, y, 0)), GUNMETAL)
    mesh = finish(bm, f"MountPlate_{pattern}")
    if any(p.normal.z > 0.0 for p in mesh.polygons):  # open strips have no inside: face them aft explicitly
        if not all(p.normal.z > 0.0 for p in mesh.polygons):
            raise RuntimeError("mount ring winding is inconsistent")
        mesh.flip_normals()
    return mesh
