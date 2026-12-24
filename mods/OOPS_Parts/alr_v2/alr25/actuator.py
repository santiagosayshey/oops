"""Single quick-release shock strut per leg: 2-stage telescope, pleated bellows, articulated rigid hose."""
from __future__ import annotations

import math

import bmesh
import kinematics as K
from meshkit import IDX, Part, circle

PLEATS = 6


def strut():
    rod, mid, hsg = Part("strut_rod"), Part("strut_mid"), Part("strut_housing")
    bore = [(circle(0, 0, 0.0185, 6), -0.1, 0.1)]
    for p in (rod, hsg):
        p.plate(circle(0, 0, K.EYE_R, 10), 0.0, K.EYE_HY, "gunmetal", 0.004, bore)
    r = K.R_ROD
    rod.lathe([(0.0345, 0.024, "gunmetal"), (0.0345, 0.052, "gunmetal"), (r, 0.056, "chrome"), (r, K.ROD_X[1], "chrome")], 10)

    z0, z1 = K.MID_X_RET
    rm = K.R_MID
    mid.lathe([(rm - 0.009, z0, "gunmetal"), (0.066, z0 + 0.002, "gunmetal"), (0.074, z0 + 0.008, "rail"), (0.074, z0 + 0.030, "gunmetal"),
               (rm, z0 + K.MID_RING_END, "band"), (rm, z1, "band"), (rm - 0.009, z1, "dark")], 10, close=True)

    b, e = -K.HOUSING_BACK[0], -K.HOUSING_BACK[1]
    rh, rc = K.R_HOUSING, K.R_COLLAR
    # neck between the quick-release eye and the upper mount collar
    hsg.plate(K.rect(-0.026, 0.026, -0.066, -0.020), 0.0, K.EYE_HY - 0.004, "gunmetal")
    hsg.lathe([(rh - 0.009, b, "gunmetal"), (rh, b, "gunmetal"), (rh, -0.122, "gunmetal"), (rc, -0.120, "gunmetal"),
               (rc, -0.102, "dark"), (rc, -0.082, "gunmetal"), (rc, -0.066, "gunmetal"), (rc - 0.006, -0.060, "gunmetal"), (0.034, e, "gunmetal"),
               (0.004, e, "dark"), (0.004, e - 0.006, "dark"), (rh - 0.009, e - 0.006, "dark")], 10, close=True)
    # braided-hose port + crimp (+Y flank)
    zc = -K.HOSE_PORT_BACK
    hsg.plate(circle(0, zc, 0.009, 6), 0.060, 0.096, "pin", 0.0, sides=(1,))
    return rod, mid, hsg


def bellows():
    """Unit-length pleated boot along +Z (scaled between its two clamp rings)."""
    p = Part("bellows")
    prof = [(0.067, 0.0, "rubber")]
    for i in range(PLEATS):
        prof += [(K.R_BELLOWS, (i + 0.5) / PLEATS, "rubber"), (0.067, (i + 1.0) / PLEATS, "rubber")]
    p.lathe(prof + [(0.064, 1.0, "rubber"), (0.064, 0.0, "rubber")], 10, close=True)
    return p


def hose_segments():
    """Two rigid braided arcs with crimps; swivel eyes at the ends, shared union carried by segment A."""
    out = []
    for name, sign in (("hose_a", -1.0), ("hose_b", 1.0)):
        p = Part(name)
        L, r = K.HOSE_LINK, K.HOSE_R
        st = [(0.004, 0.0115, "pin"), (0.034, 0.0115, "pin"), (0.036, r, "hose"), (0.115, r, "hose"),
              (0.223, r, "hose"), (L - 0.036, r, "hose"), (L - 0.034, 0.0115, "pin"), (L - 0.004, 0.0115, "pin")]
        bm = bmesh.new()
        rows = []
        for z, q, _ in st:
            k = z / L
            cx = sign * K.HOSE_SAG * 4 * k * (1 - k)
            rows.append([bm.verts.new((cx + q * math.cos(2 * math.pi * i / 5), K.HOSE_Y + q * math.sin(2 * math.pi * i / 5), z)) for i in range(5)])
        for a, b, (_, _, m) in zip(rows, rows[1:], st):
            for i in range(5):
                bm.faces.new((a[i], a[(i + 1) % 5], b[(i + 1) % 5], b[i])).material_index = IDX[m]
        p.add(bm)
        for z in ((0.0, L) if name == "hose_a" else (0.0,)):
            p.plate(circle(0, z, K.SWIVEL_R, 6), K.HOSE_Y - 0.010, K.HOSE_Y + 0.010, "pin", sides=(1,))
        out.append(p)
    return out
