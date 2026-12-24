"""ALR-50 monolithic Starship blade-beam (blade-local: x = outward n, y = tangential, z = along-blade s)."""

from __future__ import annotations

import math

import bmesh
from mathutils import Vector

import kinematics as K
from mesh_utils import CHARCOAL, DARK, GUNMETAL, PIN, WHITE, loft, plate, rod_y


def _strip_material(i: int, j: int) -> int:
    """Material of loft strip j (between section points j and j+1) in station interval i."""
    n = len(K.blade_half_section(1.0))
    if j >= n:
        j = 2 * n - 2 - j  # mirror half; the two centre strips map to -1 (trough) and n - 1 (spine)
    stations = K.BLADE_STATIONS
    s = (stations[i] + (stations[i + 1] if i + 1 < len(stations) else K.L_BLADE)) / 2
    if s < K.S_PAINT0:
        return CHARCOAL
    trough, spine = j <= 1 and K.interp(K.T_TROUGH, s) > 0.0, j >= n - 2 and K.interp(K.T_SPINE, s) > 0.0
    if any(abs(s - c) < K.SEAM_HALF for c in K.SEAMS) and not trough and not spine:
        return DARK
    if j <= 2 and K.interp(K.T_TROUGH, s) > 0.0:
        relief = K.interp(K.T_RELIEF, s) > 0.0
        saddle = K.interp(K.T_TROUGH, s) > 0.151
        return DARK if (j <= 0 and relief) or saddle else CHARCOAL
    if spine:
        return CHARCOAL
    return WHITE


def _cradle(bm: bmesh.types.BMesh) -> None:
    """Twin machined saddle cheeks with a pin slot opening exactly along the pusher axis."""
    h, w = K.SLOT_HALF_W, K.CRADLE_W
    arc = [(-h * math.sin(a), h * math.cos(a)) for a in (math.radians(d) for d in range(0, 181, 45))]
    poly = [(0.060, h), *arc, (0.060, -h), (0.060, -w), (-0.060, -w), (-w, 0.0), (-0.060, w), (0.060, w)]
    ca, sa = math.cos(K.SLOT_ANGLE), math.sin(K.SLOT_ANGLE)
    y1 = K.interp(K.T_W, K.S_SADDLE) - K.RAIL_W + 0.012

    def place(a: float, b: float, t: float, side: int) -> Vector:
        # a runs from the pin back up the pusher axis, b is perpendicular in the (s, n) plane
        return Vector((K.N_SADDLE - a * sa + b * ca, side * t, K.S_SADDLE - a * ca - b * sa))

    for side in (-1, 1):
        plate(bm, poly, K.CRADLE_Y0, y1, 0.0, lambda a, b, t, side=side: place(a, b, t, side), GUNMETAL)


def add_blade(bm: bmesh.types.BMesh) -> None:
    loft(bm, K.blade_loops(), _strip_material, CHARCOAL, CHARCOAL)
    arc = [(K.EAR_R * math.cos(a), K.EAR_R * math.sin(a)) for a in (math.radians(d) for d in range(0, -181, -30))]
    ear = [(0.125, 0.36), *arc, (-0.09, 0.36)]
    for side in (-1, 1):
        plate(bm, ear, K.EAR_Y[0], K.EAR_Y[1], 0.010, lambda a, b, t, side=side: Vector((a, side * t, b)), GUNMETAL)
        y0, y1 = sorted((side * (K.EAR_Y[1] - 0.004), side * (K.EAR_Y[1] + 0.012)))
        rod_y(bm, 0.0, 0.0, 0.084, y0, y1, 0.0, 12, PIN)
    _cradle(bm)
