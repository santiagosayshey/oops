"""ALR-50 top-hinged flush actuator frame and the twin-stage telescoping pusher.

Frame-local Blender axes: x = outward o, y = tangential, z = -d (origin on the top hinge).
"""

from __future__ import annotations

import math

import bmesh
from mathutils import Matrix, Vector

import kinematics as K
from mesh_utils import CHARCOAL, CHROME, DARK, GUNMETAL, PIN, STEEL, WHITE, box, finish, lathe, loft, plate, rod_y

AXIS = Matrix.Translation((K.AXIS_O, 0, 0)) @ Matrix.Rotation(math.pi, 4, "X")  # lathe +Z runs down the frame


SEGS = 18


def _door_loop(d: float, half_w: float) -> list[Vector]:
    """Section of the curved door: true tank curvature outside, chamfered rim, flat inner skin."""
    def at(y: float, r: float) -> Vector:
        return Vector((math.sqrt(r * r - y * y) - K.R_FRAME_HINGE, y, -d))

    rim, lip = half_w, half_w - 0.008
    outer = [at(y, K.COVER_R) for y in (-lip, -lip / 3, lip / 3, lip)]
    inner_o = math.sqrt((K.COVER_R - K.COVER_T) ** 2 - rim * rim) - K.R_FRAME_HINGE
    return [at(-rim, K.COVER_R - 0.008), *outer, at(rim, K.COVER_R - 0.008), Vector((inner_o, rim, -d)),
            Vector((inner_o, -rim, -d))]


def build_frame():
    """Flush capsule door, curved side cheeks, shrouded guide housing and the fixed outer barrel."""
    bm = bmesh.new()
    rows = K.door_rows()
    lip_row = len(rows) - (K.ARCH_SEGS + 1) // 2  # everything below the lower spring line is a charcoal thermal lip
    loft(bm, [_door_loop(d, w) for d, w in rows],
         lambda i, j: GUNMETAL if j >= 5 else CHARCOAL if i >= lip_row else WHITE, WHITE, CHARCOAL)
    for s in (-1, 1):
        plate(bm, list(K.CHEEK_PROFILE), K.CHEEK_Y[0], K.CHEEK_Y[1], 0.006,
              lambda a, b, t, s=s: Vector((a, s * t, -b)), GUNMETAL)
        for d in (0.75, 1.70):  # struts tie the guide rings to the cheeks, outside the barrel bore
            y0, y1 = sorted((s * 0.172, s * 0.202))
            box(bm, (K.AXIS_O - 0.055, y0, -d - 0.055), (K.AXIS_O + 0.055, y1, -d + 0.055), 0.0, GUNMETAL)
    box(bm, (-0.300, -0.200, 0.018), (-0.030, 0.200, 0.050), 0.0, GUNMETAL)
    b0, b1 = K.BARREL_D
    r, bore, gland, ring = K.BARREL_R, K.BARREL_BORE, K.GLAND_R, K.SHROUD_R
    lathe(bm, [(0, b0), (r, b0), (r, 0.67), (ring, 0.69), (ring, 0.81), (r, 0.83), (r, 1.62), (ring, 1.64),
               (ring, 1.76), (r, 1.78), (r, 1.93), (gland, 1.95), (gland, b1), (bore, b1), (bore, K.BARREL_BORE_D0)],
          SEGS, AXIS, lambda i: DARK if i >= 13 else GUNMETAL)
    return finish(bm, "ActuatorFrame")


def build_sleeve():
    bm = bmesh.new()
    s0, s1 = K.SLEEVE_D
    r, collar, bore = K.SLEEVE_R, K.SLEEVE_COLLAR_R, K.SLEEVE_BORE
    lathe(bm, [(r, s0), (r, K.SLEEVE_COLLAR_D0), (collar, K.SLEEVE_COLLAR_D0), (collar, s1),
               (bore, s1), (bore, K.SLEEVE_BORE_D0)],
          SEGS, AXIS, lambda i: GUNMETAL if 1 <= i <= 3 else DARK if i > 3 else STEEL)
    return finish(bm, "PusherSleeve")


def build_rod():
    """Polished Stage-2 rod, clevis eye and captive cross-pin that drops into the blade cradle."""
    bm = bmesh.new()
    d0, d1 = K.ROD_D
    pin = K.PIN_D_RETRACTED
    lathe(bm, [(K.ROD_R, d0), (K.ROD_R, d1 - 0.016), (0.066, d1), (0, d1)], SEGS, AXIS, CHROME)
    r, hw = K.EYE_R, K.EYE_HALF_W
    arc = [(K.AXIS_O + r * math.cos(a), pin + r * math.sin(a)) for a in (math.radians(d) for d in range(0, 181, 30))]
    eye = [*arc, (K.AXIS_O - 0.062, d1 - 0.012), (K.AXIS_O + 0.062, d1 - 0.012)]
    plate(bm, eye, -hw, hw, 0.006, lambda a, b, t: Vector((a, t, -b)), GUNMETAL)
    rod_y(bm, K.AXIS_O, -pin, K.TRUNNION_R, -K.TRUNNION_HALF_L, K.TRUNNION_HALF_L, 0.0, 12, PIN)
    return finish(bm, "PusherRod")
