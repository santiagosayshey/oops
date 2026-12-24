"""ALR-50 integrated oblique-cut thermal sole: part of the same rigid blade mesh, no ankle, no shoe."""

from __future__ import annotations

import bmesh
from mathutils import Vector

import kinematics as K
from mesh_utils import SOLE, loft, plate

GROOVE = 0.009
RIB_H = 0.012


def add_sole(bm: bmesh.types.BMesh) -> None:
    t = K.SOLE_PAD_T
    loops = [
        K.sole_loop(t + 0.008, GROOVE),  # embedded in the blade tip, leaves a crisp shadow seam
        K.sole_loop(t - 0.010, GROOVE),
        K.sole_loop(t - 0.010, 0.0),
        K.sole_loop(K.SOLE_BEVEL, 0.0),
        K.sole_loop(0.0, K.SOLE_BEVEL),  # contact lip on the exact ground plane
        K.sole_loop(0.0, 0.046),
        K.sole_loop(RIB_H, 0.056),
    ]
    loft(bm, loops, SOLE, SOLE, SOLE)

    st, ct = K.SOLE_NORMAL_LOCAL[1], K.SOLE_NORMAL_LOCAL[0]
    qs = [(n - K.SOLE_C * st) / ct for _, n in K.sole_outline()]
    q0, q1 = min(qs) + 0.090, max(qs) - 0.100

    def place(y: float, q: float, depth: float) -> Vector:
        c = K.SOLE_C - depth
        return Vector((q * ct + c * st, y, c * ct - q * st))

    count = 6
    for i in range(count):
        q = q0 + (q1 - q0) * i / (count - 1)
        half = 0.165 - 0.065 * i / (count - 1)
        plate(bm, [(-half, q - 0.015), (half, q - 0.015), (half, q + 0.015), (-half, q + 0.015)],
              0.0, RIB_H + 0.012, 0.0, place, SOLE)
