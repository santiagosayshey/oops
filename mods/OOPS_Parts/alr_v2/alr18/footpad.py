"""ALR-18 rigid octagonal footpad + pleated ankle boot (pad frame: origin A, +Z = deck)."""

import math

import cad
import kinematics as k

NOTCHES = 2


def _octagon(apothem, h):
    circ = apothem / math.cos(math.pi / 8)
    return [
        (x, y, h - k.H_ANKLE) for x, y in k.circle_points(0.0, 0.0, circ, 8, math.pi / 8)
    ]


def _sole(solid):
    corners = _octagon(k.SOLE_HALF, 0.0)
    outline = []
    for a, b in zip(corners, corners[1:] + corners[:1]):
        ex, ey = b[0] - a[0], b[1] - a[1]
        side = math.hypot(ex, ey)
        ux, uy = ex / side, ey / side
        outline.append((a[0], a[1]))
        for i in range(NOTCHES):
            mid = side * (i + 0.5) / NOTCHES
            for off, sink in ((-0.012, 0.0), (0.0, 0.014), (0.012, 0.0)):
                t = mid + off
                outline.append((a[0] + ux * t - uy * sink, a[1] + uy * t + ux * sink))
    h0, h1 = (h - k.H_ANKLE for h in k.SOLE_H)
    solid.prism(outline, h0, h1, cad.along_z(), cad.TREAD, caps=(True, False))
    pitch, half = 0.106, 0.044
    t0, t1 = (h - k.H_ANKLE for h in k.TREAD_H)
    for i in (-1.5, -0.5, 0.5, 1.5):
        for j in (-1.5, -0.5, 0.5, 1.5):
            if abs(i) + abs(j) < 3:
                x, y = i * pitch, j * pitch
                top = [(x - half, y - half), (x + half, y - half), (x + half, y + half),
                       (x - half, y + half)]
                loops = [[(u, v, w) for u, v in top] for w in (t0, t1)]
                solid.loft(loops, cad.TREAD, caps=(True, False))


def build_pad():
    solid = cad.Solid()
    _sole(solid)
    ap, ph = k.PAD_APOTHEM, k.PLATE_H
    loops = [
        _octagon(ap[0], ph[0]), _octagon(ap[1], ph[1]),
        _octagon(ap[2], ph[2]), _octagon(ap[3], ph[3]),
    ]
    pocket = {"margin": 0.016, "depth": 0.016, "corner": 0.0, "floor": cad.FOOT_POCKET}
    solid.loft(loops, cad.FOOT, caps=(True, False), pockets={(2, j): pocket for j in range(8)})
    up = cad.along_z()
    a = k.H_ANKLE
    for x, y in k.circle_points(0.0, 0.0, 0.219, 8, math.pi / 8):
        solid.hex_bolt(0.014, 0.050 - a, k.PAD_BOLT_TOP - a, cad.along_z(x, y))
    rr, rh = k.BOOT_RING
    solid.lathe([(rr, 0.060 - a), (rr - 0.002, rh - a)], 16, up,
                cad.RING, caps=(False, True))
    nr, n0, n1 = k.NECK_RING
    solid.lathe([(nr, n0 - a), (nr, n1 - a)], 14, up, cad.RING, caps=(False, True))
    # ankle barrel sits down into the neck ring
    half = k.ANKLE_LUG_HALF
    solid.lathe([(k.ANKLE_LUG_R, -half), (k.ANKLE_LUG_R, half)], 12, cad.along_y(), cad.FOOT)
    return solid.finish("Footpad")


def build_boot():
    h0, h1 = (h - k.H_ANKLE for h in k.BOOT_H)
    return cad.pleated_sleeve(
        lambda z: k.boot_peak_radius(z + k.H_ANKLE), k.BOOT_AMP, h0, h1, k.BOOT_PLEATS, 6,
        cad.along_z(), "AnkleBoot", cad.BOOT,
    )
