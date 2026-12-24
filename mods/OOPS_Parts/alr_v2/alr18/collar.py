"""ALR-18 wrap collar, quick-release receiver sockets and straddling wall trunnions."""

import math

import cad
import kinematics as k

R = k.R_TANK
CELL_DEG = 8.8
BAY_DEG = math.degrees(math.asin(k.BAY_HALF / k.COLLAR_RIB_R))


def _sector_stations():
    """Azimuth breaks of one 30 deg sector: half bay, pad, pockets, pad, half bay."""
    a0, a1 = BAY_DEG + k.PAD_DEG, k.SECTOR_DEG - BAY_DEG - k.PAD_DEG
    n = k.SECTOR_POCKETS
    return [BAY_DEG, *(a0 + (a1 - a0) * i / n for i in range(n + 1)), k.SECTOR_DEG - BAY_DEG]


def build_frame():
    """SlimFlange: continuous ribbed wrap ring with twelve identical 30 deg sectors."""
    solid = cad.Solid()
    zl, zh = k.COLLAR_Z
    ri, wall, rim = R - k.EMBED, k.SOCKET_BAY_R, k.COLLAR_RIM_R
    top = k.Z_NODE - 0.002
    up = cad.along_z()
    # rows run so the only openings are buried in the tank skin or behind the ribbed panels
    solid.lathe([(ri, top), (k.COLLAR_R_IN, top), (k.COLLAR_R_IN, zl), (rim, zl),
                 (rim, k.RIM_LOW[1]), (wall, k.RIM_LOW[1])], 48, up, cad.SHELL,
                caps=(False, False))
    solid.lathe([(wall, k.RIM_HIGH[0]), (rim, k.RIM_HIGH[0]), (rim, zh), (ri, zh)], 48, up,
                cad.SHELL, caps=(False, False))
    z0, z1 = k.PANEL_Z
    face = k.COLLAR_RIB_R
    pocket = {"margin": 0.012, "depth": k.COLLAR_POCKET_DEPTH, "corner": 0.0}
    stations = _sector_stations()

    def at(r, deg, z):
        return cad.cylindrical(r, math.radians(deg), z)

    for sector in range(round(360 / k.SECTOR_DEG)):
        base = sector * k.SECTOR_DEG
        angles = [base + a for a in stations]
        core = at(R - 0.05, base + k.SECTOR_DEG / 2, 0.1)
        for i, (a, b) in enumerate(zip(angles, angles[1:])):
            quad = (at(face, a, z0), at(face, b, z0), at(face, b, z1), at(face, a, z1))
            if 0 < i < len(angles) - 2:
                solid.pocket(*quad, cad.SHELL, core=core, **pocket)
            else:
                solid.hint(solid.face(quad, cad.SHELL), core)
        for a, sign in ((angles[0], 1), (angles[-1], -1)):  # pad flanks facing the bay
            flank = (at(wall - 0.002, a, z0), at(face, a, z0), at(face, a, z1), at(wall - 0.002, a, z1))
            solid.hint(solid.face(flank, cad.SHELL), at(face, a + 3 * sign, 0.1))
        bay = [base - BAY_DEG, base, base + BAY_DEG]
        for a, b in zip(bay, bay[1:]):
            quad = (at(wall, a, z0), at(wall, b, z0), at(wall, b, z1), at(wall, a, z1))
            solid.hint(solid.face(quad, cad.POCKET), at(R - 0.05, base, 0.1))
    return solid.finish("Collar_SlimFlange")


def build_spacer():
    """CompactRimless: flush seam ring filling the 36 mm between the stack nodes."""
    solid = cad.Solid()
    r0, r1 = k.COLLAR_R_IN, k.SPACER_R
    z0, z1 = k.COLLAR_Z[0] + 0.001, k.Z_NODE - 0.002
    solid.lathe([(r0, z0), (r1, z0), (r1, z1), (r0, z1)], 48, cad.along_z(), cad.SHELL, closed=True)
    return solid.finish("Collar_CompactRimless")


def _panel(solid, a0, a1):
    """Bracket cheek panel: one milled pocket between two bolted cells."""
    r0, r1 = R + 0.007, k.BRACKET_RIB_R
    z0, z1 = k.PANEL_Z
    section = [(r0, z0), (r1, z0), (r1, z1), (r0, z1)]
    n = 3
    angles = [math.radians(a0 + (a1 - a0) * i / n) for i in range(n + 1)]
    loops = [[cad.cylindrical(r, a, z) for r, z in section] for a in angles]
    pocket = {"margin": 0.013, "depth": 0.015, "corner": 0.0}
    solid.loft(loops, cad.SHELL, pockets={(1, 1): pocket}, skip=(0, 2, 3))
    for i in (0, n - 1):
        mid = (angles[i] + angles[i + 1]) / 2
        for z in (0.058, 0.162):
            solid.hex_bolt(0.013, r1 - 0.003, r1 + 0.008, cad.radial(mid * R, z))


def build_bracket():
    """CompactRimless: one flush curved tank bracket (leg frame)."""
    solid = cad.Solid()
    zl, zh = k.COLLAR_Z
    ro, rim = k.BRACKET_BAND_R, k.BRACKET_RIM_R
    section = [
        (R - k.EMBED, zl), (rim, zl), (rim, k.RIM_LOW[1]), (ro, k.RIM_LOW[1]),
        (ro, k.RIM_HIGH[0]), (rim, k.RIM_HIGH[0]), (rim, zh), (R - k.EMBED, zh),
    ]
    n, half = 6, k.BRACKET_HALF_DEG
    angles = [math.radians(-half + 2 * half * i / n) for i in range(n + 1)]
    solid.loft([[cad.cylindrical(r, a, z) for r, z in section] for a in angles], cad.SHELL,
               skip=(len(section) - 1,))
    bay = math.degrees(math.asin(k.BAY_HALF / k.BRACKET_RIB_R))
    _panel(solid, bay, half - 0.5)
    _panel(solid, 0.5 - half, -bay)
    return solid.finish("Bracket")


def build_socket():
    """Receiver yoke S: two holed cheeks with solenoid latch barrels (leg frame)."""
    solid = cad.Solid()
    poly = k.socket_cheek_profile(10)
    lo, hi = k.SOCKET_Y
    for w0, w1 in ((lo, hi), (-hi, -lo)):
        solid.ring_plate(poly, k.S, k.SOCKET_HOLE_R, w0, w1, cad.along_y(), cad.JAW, 0.0)
        sign = 1 if w0 > 0 else -1
        a, b = sorted((sign * k.LATCH_Y[0], sign * k.LATCH_Y[1]))
        solid.lathe(
            [(k.LATCH_R, a), (k.LATCH_R, b)], 10, cad.along_y(*k.S), cad.FITTING,
            caps=(sign < 0, sign > 0),
        )
    return solid.finish("Socket")


def _backing_plate(solid):
    z0, z1 = k.PLATE_Z
    ri, ro, c, n = R - k.EMBED, k.PLATE_R, 0.006, 4
    half = k.PLATE_HALF / R
    loops = []
    for i in range(n + 1):
        end = i in (0, n)
        a, top = -half + 2 * half * i / n, ro - (c if end else 0.0)
        inset = c if not end else 0.0
        zc = 0.024 if end else 0.0  # clipped plate corners
        loops.append(
            [
                cad.cylindrical(r, a, z)
                for r, z in (
                    (ri, z0 + zc), (top - inset, z0 + zc), (top, z0 + c + zc),
                    (top, z1 - c - zc), (top - inset, z1 - zc), (ri, z1 - zc),
                )
            ]
        )
    # full-height flat right up to the clipped edge
    edge = (k.PLATE_HALF - 0.024) / R
    for idx, a in ((1, -edge), (n - 1, edge)):
        loops[idx] = [cad.cylindrical(math.hypot(p[0], p[1]), a, p[2]) for p in loops[idx]]
    solid.loft(loops, cad.SHELL, skip=(5,))


def build_trunnion():
    """Straddling twin-gusset wall yoke carrying the hinge H (leg frame)."""
    solid = cad.Solid()
    _backing_plate(solid)
    poly = k.trunnion_cheek_profile(12)
    lo, hi = k.CHEEK_Y
    for sign in (1, -1):
        w0, w1 = sorted((sign * lo, sign * hi))
        side = 1 if sign > 0 else 0
        solid.prism(poly, w0, w1, cad.along_y(), cad.MECH, 0.007, recess=(side, 0.014, 0.010),
                    outboard=side)
        b0, b1 = sorted((sign * (hi - 0.014), sign * (hi + 0.009)))
        solid.lathe(
            [(0.066, b0), (0.066, b1)], 13, cad.along_y(*k.H), cad.MECH, caps=(sign < 0, sign > 0)
        )
        for z in k.FLANGE_BOLT_Z:
            solid.hex_bolt(
                k.FLANGE_BOLT_R, k.PLATE_R - 0.003, k.FLANGE_BOLT_TOP,
                cad.radial(sign * k.FLANGE_BOLT_Y, z),
            )
    return solid.finish("Trunnion")
