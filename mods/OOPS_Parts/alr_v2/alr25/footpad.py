"""Curved-lip elongated skid-shoe with twin-gusset saddle and waffle tread (ankle-pin origin, toe = +X)."""
from __future__ import annotations

import bmesh
import kinematics as K
from meshkit import Part, _extrude, circle


def _half_width(x):
    mid, half = 0.5 * (K.FOOT_X[0] + K.FOOT_X[1]), 0.5 * (K.FOOT_X[1] - K.FOOT_X[0])
    k = max(0.0, (abs(x - mid) - K.FOOT_FLAT) / (half - K.FOOT_FLAT))
    return K.lerp(K.FOOT_HW, 0.132, k ** 1.5)


def build():
    p = Part("foot")
    loops = []
    for x in K.foot_stations():
        b, d, r = K.foot_profile(x)
        w = _half_width(x)
        loops.append([(x, -w + 0.010, b + 0.018), (x, -w, b + 0.028), (x, -w, r), (x, -w + 0.020, r), (x, -w + 0.027, d),
                      (x, w - 0.027, d), (x, w - 0.020, r), (x, w, r), (x, w, b + 0.028), (x, w - 0.010, b + 0.018)])
    p.loft(loops, lambda j, i: "foot", 0.0, ngon_caps=True)

    # waffle sole: continuous pad + lofted tread bars that follow the ski-lip curve
    st = K.foot_stations()
    pad = []
    for x in st:
        b, w = K.foot_profile(x)[0], _half_width(x) - 0.006
        x = min(max(x, st[0] + 0.004), st[-1] - 0.004)
        pad.append([(x, -w, b + 0.011), (x, w, b + 0.011), (x, w, b + 0.024), (x, -w, b + 0.024)])
    p.loft(pad, lambda j, i: "sole")
    nx, ny, g = 9, 1, 0.014
    x0, x1 = K.FOOT_X[0] + 0.008, K.FOOT_X[1] - 0.008
    for i in range(nx):
        xa, xb = x0 + (x1 - x0) * i / nx + g / 2, x0 + (x1 - x0) * (i + 1) / nx - g / 2
        w = min(_half_width(xa), _half_width(xb)) - 0.008
        ba, bb = K.foot_profile(xa)[0], K.foot_profile(xb)[0]
        for j in range(ny):
            ya, yb = -w + 2 * w * j / ny + g / 2, -w + 2 * w * (j + 1) / ny - g / 2
            lug = _extrude([(xa, ya, ba), (xb, ya, bb), (xb, yb, bb), (xa, yb, ba)],
                           [(xa, ya, ba + 0.014), (xb, ya, bb + 0.014), (xb, yb, bb + 0.014), (xa, yb, ba + 0.014)], "sole")
            lug.faces.ensure_lookup_table()
            lug.normal_update()
            bmesh.ops.recalc_face_normals(lug, faces=lug.faces)
            bmesh.ops.delete(lug, geom=[lug.faces[1]], context="FACES_ONLY")   # buried in the tread pad
            p.add(lug)

    # twin triangular saddle gussets straddling the forked ankle clevis
    zb = -K.ANKLE_H + 0.050
    windows = [([(s * 0.034, zb + 0.022), (s * 0.108, zb + 0.022), (s * 0.034, zb + 0.082)], K.SADDLE_Y[1] - 0.007, 0.2) for s in (1, -1)]
    p.plate(K.saddle_poly(), *K.SADDLE_Y, "foot", 0.005, windows, cut_mat="foot_pocket")
    p.plate(circle(0, 0, 0.033, 10), 0.130, 0.1420, "pin", 0.003, pin=True)
    # lateral gussets to the side rails, cross web under the pin and the deck pedestal
    deck = -K.ANKLE_H + 0.050
    for s in (1, -1):
        for x in (-0.110, 0.0, 0.110):
            h = 0.075 if x == 0.0 else 0.034
            tri_a = [(x - 0.007, s * 0.133, deck - 0.002), (x - 0.007, s * 0.160, deck - 0.002), (x - 0.007, s * 0.157, deck + 0.026), (x - 0.007, s * 0.133, deck + h)]
            p.add(_extrude(tri_a, [(x + 0.007, y, z) for _, y, z in tri_a], "foot"))
        for x in (-0.225, 0.225):
            p.bolt((x, s * 0.095, K.foot_profile(x)[1]), (0, 0, 1), 0.013, 0.007)
    p.plate([(-0.030, deck - 0.005), (0.030, deck - 0.005), (0.018, deck + 0.040), (-0.018, deck + 0.040)], 0.0, 0.1105, "foot")
    return p
