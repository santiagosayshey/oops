"""ALR-18 single bellows shock strut and rigid braided hose."""

import math

import cad
import kinematics as k


def build_housing():
    """Eye, shank and end rings (origin E, strut runs along local -Z toward C)."""
    solid = cad.Solid()
    ax = cad.along_y()
    eye = k.convex_hull(
        k.circle_points(0.0, 0.0, k.EYE_R, 10) + [(-0.026, -0.074), (0.026, -0.074)]
    )
    solid.ring_plate(eye, (0.0, 0.0), k.EYE_HOLE_R, -k.EYE_HALF, k.EYE_HALF, ax, cad.MECH, 0.0)
    a0, a1 = k.S_RING_A
    b0, b1 = k.S_RING_B
    down = cad.along_z(sign=-1.0)
    rad = k.RING_R
    solid.lathe(
        [(rad - 0.006, a0), (rad, a1)], 14, down, cad.RING
    )
    solid.lathe(
        [(rad, b0), (rad, b0 + 0.030), (0.048, b0 + 0.044), (0.048, b1)],
        14, down, cad.RING,
    )
    return solid.finish("Housing")


def build_bellows():
    return cad.pleated_sleeve(
        lambda _s: k.BELLOWS_R, k.BELLOWS_AMP, *k.S_BELLOWS, k.BELLOWS_PLEATS, 6,
        cad.along_z(sign=-1.0), "Bellows",
    )


def build_rod():
    """Bright piston rod (origin C, local +Z toward E)."""
    solid = cad.Solid()
    eye = k.convex_hull(
        k.circle_points(0.0, 0.0, k.ROD_EYE_R, 10) + [(-0.026, 0.056), (0.026, 0.056)]
    )
    half = k.ROD_EYE_HALF
    solid.prism(eye, -half, half, cad.along_y(), cad.MECH)
    solid.lathe(
        [(k.ROD_R, 0.050), (k.ROD_R, k.ROD_LEN)], 14, cad.along_z(), cad.ROD,
        caps=(True, False),
    )
    return solid.finish("Rod")


def _tube_frame(direction):
    """Two unit vectors spanning the plane normal to direction (first one stays near Y)."""
    dx, dy, dz = direction
    n = math.sqrt(dx * dx + dy * dy + dz * dz)
    t = (dx / n, dy / n, dz / n)
    side = (-t[0] * t[1], 1.0 - t[1] * t[1], -t[2] * t[1])
    m = math.sqrt(sum(c * c for c in side))
    u = tuple(c / m for c in side)
    v = (t[1] * u[2] - t[2] * u[1], t[2] * u[0] - t[0] * u[2], t[0] * u[1] - t[1] * u[0])
    return t, u, v


def build_hose():
    """Hose + crimp fittings in the arm frame; both ports ride on the arm."""
    solid = cad.Solid()
    line = k.hose_centerline(8)
    loops = []
    for i, p in enumerate(line):
        a, b = line[max(0, i - 1)], line[min(len(line) - 1, i + 1)]
        _, u, v = _tube_frame([q - o for o, q in zip(a, b)])
        loops.append(
            [
                tuple(p[c] + u[c] * m + v[c] * n for c in range(3))
                for m, n in k.circle_points(0.0, 0.0, k.HOSE_R, 6)
            ]
        )
    solid.loft(loops, cad.HOSE, caps=(False, False), uv=True)
    for port, direction in (k.HOSE_A, k.HOSE_B):
        t, u, v = _tube_frame(direction)

        def ferrule(m, n, w, o=port, t=t, u=u, v=v):
            return tuple(o[c] + u[c] * m + v[c] * n + t[c] * w for c in range(3))

        r, length = k.FITTING_R, k.FITTING_LEN
        solid.lathe([(r, -0.006), (r, length)], 6, ferrule, cad.FITTING, caps=(False, True))
    return solid.finish("Hose")
