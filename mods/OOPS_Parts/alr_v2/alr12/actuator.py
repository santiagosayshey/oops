"""ALR-12 actuator CAD: telescoping wishbone sleeve / rod with Heim ends, and the braided hose links."""

from __future__ import annotations

import math

import bpy
from mathutils import Matrix, Vector

import cad
import kinematics as K


def _heim(p: cad.Part) -> None:
    """Rod-end housing (axis Y)."""
    r, h = K.EYE_R, K.EYE_HALF_T
    p.lathe([(0.0, -h), (r, -h), (r, h), (0.0, h)], 8, "steel", cad.AXIS_Y)


def sleeve() -> bpy.types.Mesh:
    """Outer sleeve. Origin on the clamp-side eye, +Z toward the collar lug."""
    p = cad.Part("WishboneSleeve")
    _heim(p)
    r, n, w = K.SLEEVE_R, K.SLEEVE_LEN, K.WIPER_LEN
    p.lathe([(K.NECK_R, 0.016), (K.NECK_R, 0.037), (r, K.NECK_LEN + 0.007), (r, n - w - 0.003, "steel"), (K.WIPER_R, n - w, "steel"),
             (K.WIPER_R, n, "recess"), (K.ROD_R + 0.0021, n)], 8, "mech")
    return p.mesh()


def rod() -> bpy.types.Mesh:
    """Inner titanium rod with hex locknut. Origin on the collar-lug eye, +Z toward the clamp."""
    p = cad.Part("WishboneRod")
    _heim(p)
    r, seen = K.ROD_R, 0.44           # beyond this the rod stays inside the sleeve at full extension
    p.lathe([(K.NECK_R, 0.016), (r, K.NECK_LEN), (r, seen), (r, K.ROD_LEN)], 8, "titanium", cuts={2: 0.1})
    p.lathe([(K.JAM_NUT_R, K.JAM_NUT_W0), (K.JAM_NUT_R, K.ROD_FITTING), (K.ROD_R - 0.001, K.ROD_FITTING)], 6, "steel")
    return p.mesh()


def hose_link(i: int) -> bpy.types.Mesh:
    """Rigid braided link i: origin on its collar-side joint, chord along +Z, moulded bow toward +X.

    Every joint is covered by the rounded shoulder of the next link, so bends stay closed without
    skinning. The end links also carry the swivel banjo eye, hex crimp and ferrule.
    """
    p = cad.Part(f"HoseSeg_{i}")
    n, r, c = K.HOSE_LINK, K.HOSE_R, K.HOSE_CUFF_R
    curve = [Vector(q) for q in K.hose_link_curve(i, 2)]
    first, last = i == 0, i == K.HOSE_LINKS - 1
    if first:
        p.sweep(curve, [r] * 3, 6, "hose")
    else:           # rounded shoulder and tube are one continuous braided skin
        t = (curve[1] - curve[0]).normalized()
        p.sweep([curve[0] - t * 0.008, curve[0] + t * 0.001, curve[1], curve[2]], [0.0045, c, r, r], 6, "hose")
    if first or last:
        t = (curve[1] - curve[0]) if first else (curve[-2] - curve[-1])
        m = Matrix.Translation(curve[0] if first else curve[-1]) @ Matrix.Rotation(math.atan2(t.x, t.z), 4, "Y")
        h, b = K.BANJO_HALF, K.BANJO_R
        p.lathe([(0.0, -h), (b, -h), (b, h), (0.0, h)], 8, "steel", m @ cad.AXIS_Y)
        p.lathe([(0.0088, 0.012), (K.CRIMP_R, 0.021), (K.CRIMP_R, 0.038), (r * 0.98, K.CRIMP_LEN)], 6, "steel", m)
    return p.mesh()
