"""Integrated 2.50 m aft tank: flush skin sectors, thin rim flanges, recessed bays, rails, strut sockets, bulkhead."""
from __future__ import annotations

import math

import bmesh
import bpy
import kinematics as K
from meshkit import IDX, Part, _extrude, circle, prism_z

STEP = 3.75


def _arc(r, a0, a1, step=STEP):
    n = max(1, round((a1 - a0) / step))
    return [(r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), r * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)]


def _rot(p, deg):
    a = math.radians(deg)
    return (p[0] * math.cos(a) - p[1] * math.sin(a), p[0] * math.sin(a) + p[1] * math.cos(a))


def _deg(y, r):
    return math.degrees(math.asin(y / r))


def _strip(part, outline, mats, z0, z1):
    """Open extruded strip (outward normals for a counter-clockwise outline)."""
    bm = bmesh.new()
    lo, hi = [bm.verts.new((*p, z0)) for p in outline], [bm.verts.new((*p, z1)) for p in outline]
    for i in range(len(outline) - 1):
        bm.faces.new((lo[i], lo[i + 1], hi[i + 1], hi[i])).material_index = IDX[mats[i]]
    bm.normal_update()
    me = bpy.data.meshes.new("strip")
    bm.to_mesh(me)
    bm.free()
    part.bm.from_mesh(me)
    bpy.data.meshes.remove(me)


SKIN_LO, SKIN_HI = K.SKIN_Z[0] - 0.004, K.SKIN_Z[1] + 0.004
BASE_HALF_U = math.radians(45.0 - _deg(K.BAY_HW, K.R_TANK)) * K.R_TANK   # half width of the baked (4x) skin sector


def wall(gap):
    """Flush skin sector from bay edge to bay edge, starting at the azimuth-0 bay."""
    p = Part(f"wall_{round(360 / gap)}")
    half, mid = _deg(K.BAY_HW, K.R_TANK), gap / 2
    base = math.degrees(BASE_HALF_U / K.R_TANK)
    stops = [half, mid - base, mid + base, gap - half] if gap / 2 - half > base + 1 else [half, gap - half]
    arc = [p_ for i, (a0, a1) in enumerate(zip(stops, stops[1:])) for p_ in _arc(K.R_TANK, a0, a1)[1 if i else 0:]]
    lip = (K.oml(K.BAY_HW) - K.SKIN_T, K.BAY_HW)
    _strip(p, [lip, *arc, _rot((lip[0], -lip[1]), gap)], ["skin"] * (len(arc) + 1), SKIN_LO, SKIN_HI)
    return p


def wall_uv(gap):
    """(metres from the sector centre folded into the baked 4x sector, z)."""
    def uv(co, mid):
        def u(v):
            return math.radians(math.degrees(math.atan2(v.y, v.x)) - gap / 2) * K.R_TANK
        c = u(mid)
        shift = 0.0
        if c > BASE_HALF_U:
            shift = -2 * BASE_HALF_U
        elif c < -BASE_HALF_U:
            shift = u(_rot3(gap)) * -1 - BASE_HALF_U
        return (u(co) + shift, co.z)
    return uv


def _rot3(gap):
    from mathutils import Vector
    x, y = _rot((K.oml(K.BAY_HW), K.BAY_HW), 0.0)
    del gap
    return Vector((x, y, 0.0))


def rim(gap):
    """Bottom rim-bevel flange between two strut notches."""
    p = Part(f"rim_{round(360 / gap)}")
    r, c, r_in, z0, z1 = K.R_TANK, 0.005, 1.120, K.Z_BOT, K.SKIN_Z[0]
    ho, hi = _deg(K.NOTCH_HW, r), _deg(K.NOTCH_HW, r_in)
    n, loops = max(1, round((gap - 2 * ho) / 5.6)), []
    for i in range(n + 1):
        k = i / n
        oc, os = (f(math.radians(K.lerp(ho, gap - ho, k))) for f in (math.cos, math.sin))
        ic, is_ = (f(math.radians(K.lerp(hi, gap - hi, k))) for f in (math.cos, math.sin))
        loops.append([(r_in * ic, r_in * is_, z0), ((r - c) * oc, (r - c) * os, z0), (r * oc, r * os, z0 + c),
                      (r * oc, r * os, z1 - c), ((r - c) * oc, (r - c) * os, z1), (r_in * ic, r_in * is_, z1)])
    p.loft(loops, lambda j, i: "rim", ngon_caps=True)
    return p


def top_common():
    """Top rim-bevel flange with the closed interstage deck (also the bay ceiling)."""
    p = Part("top")
    r, c, z0, z1 = K.R_TANK, 0.005, K.SKIN_Z[1], K.Z_TOP
    p.lathe([(r - c, z0, "dark"), (r, z0 + c, "rim"), (r, z1 - c, "rim"), (r - c, z1, "rim"), (1.10, z1, "dark")], 56)
    p.bm.faces.ensure_lookup_table()
    for f in p.bm.faces:                                   # caps: bay ceiling and recess-toned deck
        if len(f.verts) > 8:
            f.material_index = IDX["dark"]
        elif f.calc_center_median().z < z0 + 0.6 * c and f.calc_center_median().z > z0:
            f.material_index = IDX["rim"]
    return p


def bay():
    """Everything that belongs to one bay at azimuth 0; identical for every leg count."""
    p = Part("bay")
    x = K.oml(K.BAY_HW) - K.SKIN_T
    _strip(p, [(x, -K.BAY_HW), (K.BAY_FLOOR, -K.BAY_HW), (K.BAY_FLOOR, K.BAY_HW), (x, K.BAY_HW)], ["dark"] * 3, SKIN_LO, SKIN_HI)
    hs, hb = _deg(K.NOTCH_HW, K.SILL_R), _deg(K.BAY_HW - 0.003, K.SILL_R)
    for s in (1, -1):
        poly = _arc(K.SILL_R, s * hs, s * hb) + [(1.0, s * (K.BAY_HW - 0.003)), (1.0, s * K.NOTCH_HW)]
        p.add(prism_z(poly, K.SKIN_Z[0] - 0.003, K.BAY_Z[0], "gunmetal"))
    p.box((0.84, 1.126), (-K.BAY_HW - 0.004, K.BAY_HW + 0.004), (-0.932, -0.9035), "dark")
    p.box((1.03, K.NOTCH_BACK - 0.002), (-K.NOTCH_HW + 0.003, K.NOTCH_HW - 0.003), (-0.971, -0.907), "dark")
    # fixed flush skin panel over the parked hinge (same OML and map column as the door)
    h = _deg(K.BAY_HW + 0.004, K.R_TANK)
    outer, inn = _arc(K.R_TANK, -h, h), _arc(K.R_TANK - K.SKIN_T, -h, h)[::-1]
    bm = prism_z(outer + inn, K.CAP_Z, K.SKIN_Z[1] + 0.003, "door")
    bm.normal_update()
    for f in bm.faces:
        mid = f.calc_center_median()
        if len(f.verts) == 4 and math.hypot(mid.x, mid.y) < K.R_TANK - 0.6 * K.SKIN_T:
            f.material_index = IDX["dark"]
    p.add(bm)
    _bay(p, 0.0)
    _socket(p, 0.0)
    return p


def plate(count):
    """Recessed aft bulkhead + engine bosses + stiffeners; notch-free so it fits every leg count."""
    p = Part(f"plate_{count}")
    z0, z1 = K.BULKHEAD_Z
    p.add(prism_z(circle(0, 0, 1.126, 40), z0, z1, "dark"))
    _, _, dia = K.MOUNTS[count]
    r_boss = 0.60 if count == 1 else 0.40 * dia
    for x, y in K.mount_nodes(count):
        for ro, w, zb in ((r_boss, 0.055, -0.994), (r_boss * 0.5, 0.040, -0.990)):
            p.lathe([(ro, z0 + 0.004, "gunmetal"), (ro - 0.003, zb, "gunmetal"), (ro - w + 0.003, zb, "gunmetal"),
                     (ro - w, z0 + 0.004, "gunmetal")], 24, close=True, at=(x, y, 0))
        for i in range(8):
            a = 2 * math.pi * (i + 0.5) / 8
            rr = r_boss - 0.0275
            p.bolt((x + rr * math.cos(a), y + rr * math.sin(a), -0.994), (0, 0, -1), 0.012, 0.004)
    a0 = K.MOUNTS[count][1]
    ribs = [22.5 + 45 * i for i in range(8)] if count == 1 else [a0 + 180 / count + 360 * i / count for i in range(count)]
    x0, x1 = (r_boss - 0.004 if count == 1 else 0.12), 1.105
    for az in ribs:                                        # stiffeners run clear of every boss and receiver pocket
        p.add(_extrude([(x0, -0.018, z0 + 0.007), (x1, -0.018, z0 + 0.007), (x1, 0.018, z0 + 0.007), (x0, 0.018, z0 + 0.007)],
                       [(x0, -0.012, -0.988), (x1, -0.012, -0.984), (x1, 0.012, -0.984), (x0, 0.012, -0.988)], "gunmetal"), az=az)
    return p


def build(leg_count=4, mount_count=1):
    """Complete tank for one switch combination (used by the audit and preview rigs)."""
    part = Part("tank")
    gap = 360 / leg_count
    part.merge(top_common())
    part.merge(plate(mount_count))
    w, r, b = wall(gap), rim(gap), bay()
    for a in K.LEG_SETS[leg_count]:
        part.merge(w, a)
        part.merge(r, a)
        part.merge(b, a)
    return part


def shell_uv(leg_count=4):
    gap, half = 360 / leg_count, _deg(K.BAY_HW, K.R_TANK) - 0.05

    def uv(co, mid):
        face = math.degrees(math.atan2(mid.y, mid.x))
        ang = (math.degrees(math.atan2(co.y, co.x)) - face + 180) % 360 - 180 + face % gap - gap / 2
        if abs(face % gap - gap / 2) > gap / 2 - half:         # cap panels sit on a leg azimuth: use door coordinates
            ang += gap / 2 if ang < 0 else -gap / 2
        return (math.radians(ang) * K.R_TANK, co.z)

    return uv


def _bay(part, a):
    for s in (1, -1):
        ys = sorted((s * K.RAIL_Y[0], s * K.RAIL_Y[1]))
        part.box(K.RAIL_R, ys, K.RAIL_Z, "rail", 0.004, a)
        for z in (-0.40, -0.80):  # bolted rail clamps below the carriage travel
            part.box((0.850, 0.899), sorted((s * 0.212, s * 0.294)), (z - 0.028, z + 0.028), "gunmetal", 0.004, a)
            part.bolt((0.899, s * 0.284, z), (1, 0, 0), 0.009, 0.005, az=a)


def _socket(part, a):
    r, z = K.SOCKET
    part.plate(K.socket_lug_poly(), *K.SOCKET_LUG_Y, "gunmetal", 0.003, az=a)
    part.plate(circle(r, z, 0.016, 8), 0.0, 0.080, "pin", 0.0, az=a, pin=True)
