"""Pure-Python watertight mesh generator for the `PRS` housings (consumed by `builder.py` and the tests).

Every sub-mesh is a set of closed 2-manifold shells. Fasteners and lugs are separate shells whose feet
are sunk into their parent (never coplanar with it). `duv` is a metric detail projection that places
seams, rivets and stencils; the non-overlapping bake UVs are unwrapped later in `builder.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Callable, Iterable, Sequence

from mods.OOPS_Parts.parachutes.kinematics import (
    SEAM_M,
    InlineWaferSpec,
    RadialPodSpec,
    Vec2,
    Vec3,
    inline_canopy_root,
    radial_aperture_sdf,
    radial_canopy_root,
    radial_crown_d,
    radial_crown_normal,
    radial_door_x_out,
    radial_outline_sdf,
)

GAP = 0.0025  # Body -> liner -> bag stand-offs (>= 2 mm after facet sagitta)


@dataclass
class Mesh:
    """Indexed polygon soup with a material zone, UV chart id and metric detail UV per face."""

    name: str
    verts: list[Vec3] = field(default_factory=list)
    faces: list[tuple[int, ...]] = field(default_factory=list)
    zones: list[str] = field(default_factory=list)
    charts: list[int] = field(default_factory=list)
    duv: list[tuple[Vec2, ...]] = field(default_factory=list)
    shells: list[tuple[int, int]] = field(default_factory=list)  # Face ranges, one per closed shell
    _next_chart: int = 0
    _sectors: dict[tuple[int, int], int] = field(default_factory=dict)

    def v(self, p: Vec3) -> int:
        self.verts.append(p)
        return len(self.verts) - 1

    def chart(self) -> int:
        self._next_chart += 1
        return self._next_chart

    def face(self, idx: Sequence[int], zone: str, chart: int, uv: Callable[[Vec3], Vec2]) -> None:
        out: list[int] = []
        for i in idx:
            if not out or out[-1] != i:
                out.append(i)
        if len(out) > 1 and out[0] == out[-1]:
            out.pop()
        if len(out) < 3:
            return
        self.faces.append(tuple(out))
        self.zones.append(zone)
        self.charts.append(chart)
        self.duv.append(tuple(uv(self.verts[i]) for i in out))

    def sector(self, chart: int, k: int) -> int:
        """Split a long strip chart into short islands so the bake atlas packs tightly."""
        key = (chart, k)
        if key not in self._sectors:
            self._sectors[key] = self.chart()
        return self._sectors[key]

    def close_shell(self, start: int) -> None:
        """Register faces `start:` as one closed shell and make its winding outward."""
        vol = 0.0
        for f in self.faces[start:]:
            a = self.verts[f[0]]
            for j in range(1, len(f) - 1):
                b, c = self.verts[f[j]], self.verts[f[j + 1]]
                vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) + a[1] * (b[2] * c[0] - b[0] * c[2])
                        + a[2] * (b[0] * c[1] - b[1] * c[0]))
        if vol < 0.0:
            for k in range(start, len(self.faces)):
                self.faces[k] = tuple(reversed(self.faces[k]))
                self.duv[k] = tuple(reversed(self.duv[k]))
        self.shells.append((start, len(self.faces)))

    def compact(self) -> "Mesh":
        """Drop vertices left behind by removed patches."""
        used = sorted({i for f in self.faces for i in f})
        remap = {old: new for new, old in enumerate(used)}
        self.verts = [self.verts[i] for i in used]
        self.faces = [tuple(remap[i] for i in f) for f in self.faces]
        return self

    def bridge(self, r0: Sequence[int], r1: Sequence[int], zone: str, chart: int,
               uv: Callable[[Vec3], Vec2], *, closed: bool = True, sectors: int = 1) -> None:
        n = len(r0)
        for k in range(n if closed else n - 1):
            kn = (k + 1) % n
            self.face((r0[k], r0[kn], r1[kn], r1[k]), zone, chart if sectors < 2 else self.sector(chart, k * sectors // n), uv)


def _uv_xz(p: Vec3) -> Vec2:
    return (p[0], p[2])


def _uv_lid_radial(p: Vec3) -> Vec2:
    return (-p[0], p[2])


# ---------------------------------------------------------------------------
# Small hardware shells
# ---------------------------------------------------------------------------


def add_revolve(m: Mesh, origin: Vec3, axis: Vec3, profile: Sequence[tuple[float, float, str]], segs: int,
                uv: Callable[[Vec3], Vec2], u_ref: Vec3 = (1.0, 0.0, 0.0)) -> None:
    """Closed solid of revolution. `profile` = (radius, height, zone of the band after this point)."""
    start = len(m.faces)
    ax = _norm(axis)
    if abs(_dot(ax, u_ref)) > 0.9:
        u_ref = (0.0, 0.0, 1.0)
    u = _norm(_cross(ax, u_ref))
    w = _cross(ax, u)
    rings: list[list[int]] = []
    for r, h, _ in profile:
        c = tuple(origin[i] + ax[i] * h for i in range(3))
        if r < 1e-9:
            i0 = m.v(c)  # type: ignore[arg-type]
            rings.append([i0] * segs)
        else:
            rings.append([
                m.v(tuple(c[i] + r * (u[i] * math.cos(2 * math.pi * s / segs) + w[i] * math.sin(2 * math.pi * s / segs))
                          for i in range(3)))  # type: ignore[arg-type]
                for s in range(segs)
            ])
    chart = m.chart()
    prev_dir: Vec2 | None = None
    for i in range(len(profile) - 1):
        dr, dh = profile[i + 1][0] - profile[i][0], profile[i + 1][1] - profile[i][1]
        ln = math.hypot(dr, dh) or 1.0
        cur = (dr / ln, dh / ln)
        if prev_dir is not None and prev_dir[0] * cur[0] + prev_dir[1] * cur[1] < 0.80:
            chart = m.chart()
        prev_dir = cur
        m.bridge(rings[i], rings[i + 1], profile[i][2], chart, uv)
    m.close_shell(start)


def add_box(m: Mesh, center: Vec3, half: Vec3, zone: str, uv: Callable[[Vec3], Vec2],
            axes: tuple[Vec3, Vec3, Vec3] = ((1, 0, 0), (0, 1, 0), (0, 0, 1)), chamfer: float = 0.0006) -> None:
    """Closed chamfered box oriented by `axes`."""
    start = len(m.faces)
    c = min(chamfer, 0.45 * min(half))
    ids: dict[tuple[int, int, int, int], int] = {}
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                for k in range(3):  # Vertex on the face whose normal is axis k
                    loc = [sx * (half[0] - c), sy * (half[1] - c), sz * (half[2] - c)]
                    loc[k] += (sx, sy, sz)[k] * c
                    ids[(sx, sy, sz, k)] = m.v(tuple(
                        center[i] + sum(axes[a][i] * loc[a] for a in range(3)) for i in range(3)))  # type: ignore[arg-type]

    def key(k: int, sk: int, a: int, sa: int, b: int, sb: int, face: int) -> int:
        s = [0, 0, 0]
        s[k], s[a], s[b] = sk, sa, sb
        return ids[(s[0], s[1], s[2], face)]

    polys: list[tuple[list[int], Vec3, int]] = []
    side = {(k, sk): m.chart() for k in range(3) for sk in (-1, 1)}  # Chamfers unwrap with a neighbouring side
    for k in range(3):
        a, b = (k + 1) % 3, (k + 2) % 3
        for sk in (-1, 1):
            quad = [key(k, sk, a, sa, b, sb, k) for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            nrm = tuple(axes[k][i] * sk for i in range(3))
            polys.append((quad, nrm, side[(k, sk)]))  # type: ignore[arg-type]
        for sa in (-1, 1):  # Edge chamfers between faces a and b
            for sb in (-1, 1):
                quad = [key(k, -1, a, sa, b, sb, a), key(k, 1, a, sa, b, sb, a),
                        key(k, 1, a, sa, b, sb, b), key(k, -1, a, sa, b, sb, b)]
                nrm = tuple(axes[a][i] * sa + axes[b][i] * sb for i in range(3))
                polys.append((quad, nrm, side[(a, sa)]))  # type: ignore[arg-type]
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                nrm = tuple(axes[0][i] * sx + axes[1][i] * sy + axes[2][i] * sz for i in range(3))
                polys.append(([ids[(sx, sy, sz, k)] for k in range(3)], nrm, side[(0, sx)]))  # type: ignore[arg-type]
    for poly, nrm, chart in polys:
        p0, p1, p2 = (m.verts[i] for i in poly[:3])
        if _dot(_cross(_sub(p1, p0), _sub(p2, p0)), nrm) < 0.0:
            poly.reverse()
        m.face(poly, zone, chart, uv)
    m.close_shell(start)


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Sequence[float], b: Sequence[float]) -> Vec3:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _sub(a: Sequence[float], b: Sequence[float]) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _norm(a: Sequence[float]) -> Vec3:
    ln = math.sqrt(_dot(a, a)) or 1.0
    return (a[0] / ln, a[1] / ln, a[2] / ln)


# ---------------------------------------------------------------------------
# Shared closed-surface patterns
# ---------------------------------------------------------------------------


def _ring_stack(m: Mesh, rows: list[list[Vec3]], zones: list[str], charts: list[int],
                uv: Callable[[Vec3], Vec2]) -> list[list[int]]:
    ids = [[m.v(p) for p in row] for row in rows]
    for i in range(len(rows) - 1):
        m.bridge(ids[i], ids[i + 1], zones[i], charts[i], uv, sectors=4)
    return ids


def _socket_angles(rel: list[Vec3], u: Vec3, v: Vec3, mid: int) -> list[float]:
    """Evenly spaced circle angles matched to a patch loop, phase-locked at loop index `mid`."""
    ang = [math.atan2(_dot(p, v), _dot(p, u)) for p in rel]
    turn = sum(math.remainder(b - a, 2 * math.pi) for a, b in zip(ang, ang[1:] + ang[:1]))
    step = math.copysign(2 * math.pi / len(rel), turn)
    return [ang[mid] + step * (j - mid) for j in range(len(rel))]


def _patch_to_socket(m: Mesh, loop: list[int], rim: list[Vec3], normal: Vec3, depth: float,
                     blend: Callable[[Vec3], Vec3], zone: str, chart: int, uv: Callable[[Vec3], Vec2]) -> None:
    """Fill a removed quad patch (`loop`) down to a round LED socket of `depth` along `-normal`."""
    mid = [blend(tuple(0.5 * (m.verts[i][k] + rim[j][k]) for k in range(3))) for j, i in enumerate(loop)]  # type: ignore[arg-type]
    mid_i = [m.v(p) for p in mid]
    rim_i = [m.v(p) for p in rim]
    low_i = [m.v(tuple(p[k] - normal[k] * depth for k in range(3))) for p in rim]  # type: ignore[arg-type]
    m.bridge(loop, mid_i, zone, chart, uv)
    m.bridge(mid_i, rim_i, zone, chart, uv)
    m.bridge(rim_i, low_i, "socket", m.chart(), uv)
    m.face(low_i, "socket", m.chart(), uv)


def _slab(m: Mesh, outer: list[list[Vec3]], inner: list[list[Vec3]], zone_at: Callable[[int, int], str],
          uv_out: Callable[[Vec3], Vec2], uv_in: Callable[[Vec3], Vec2], in_zone: str) -> None:
    """Closed door slab from matching outer/inner `[v][u]` grids."""
    start = len(m.faces)
    nv, nu = len(outer), len(outer[0])
    o = [[m.v(p) for p in row] for row in outer]
    n = [[m.v(p) for p in row] for row in inner]
    co, ci, ce = m.chart(), m.chart(), m.chart()
    for j in range(nv - 1):
        for i in range(nu - 1):
            m.face((o[j][i], o[j][i + 1], o[j + 1][i + 1], o[j + 1][i]), zone_at(j, i), co, uv_out)
            m.face((n[j][i], n[j + 1][i], n[j + 1][i + 1], n[j][i + 1]), in_zone, ci, uv_in)
    loop = ([(0, i) for i in range(nu)] + [(j, nu - 1) for j in range(1, nv)]
            + [(nv - 1, i) for i in range(nu - 2, -1, -1)] + [(j, 0) for j in range(nv - 2, 0, -1)])
    for k, (j, i) in enumerate(loop):
        jn, in_ = loop[(k + 1) % len(loop)]
        m.face((o[jn][in_], o[j][i], n[j][i], n[jn][in_]), "door_edge", ce, uv_out)
    m.close_shell(start)


def _pillow(m: Mesh, place: Callable[[float, float, float], Vec3], n: tuple[int, int, int], power: float,
            zone: str, uv: Callable[[Vec3], Vec2], quilt: Callable[[float, float], float]) -> None:
    """Closed superellipsoid pillow. `place(a, b, w)` maps `[-1,1]^3`; `w=+1` faces the doors."""
    start = len(m.faces)
    index: dict[tuple[int, int, int], int] = {}

    def vid(i: int, j: int, k: int) -> int:
        key = (i, j, k)
        if key not in index:
            c = [-1.0 + 2.0 * i / n[0], -1.0 + 2.0 * j / n[1], -1.0 + 2.0 * k / n[2]]
            c = [math.sin(0.5 * math.pi * t) * 0.35 + 0.65 * t for t in c]
            ln = sum(abs(t) ** power for t in c) ** (1.0 / power)
            a, b, w = (t / ln for t in c)
            if w > 0.0:
                w -= quilt(a, b) * w
            index[key] = m.v(place(a, b, w))
        return index[key]

    c_top, c_bot, c_side = m.chart(), m.chart(), m.chart()
    for i in range(n[0]):
        for j in range(n[1]):
            m.face((vid(i, j, n[2]), vid(i + 1, j, n[2]), vid(i + 1, j + 1, n[2]), vid(i, j + 1, n[2])), zone, c_top, uv)
            m.face((vid(i, j, 0), vid(i, j + 1, 0), vid(i + 1, j + 1, 0), vid(i + 1, j, 0)), zone, c_bot, uv)
    for k in range(n[2]):
        for i in range(n[0]):
            m.face((vid(i, 0, k), vid(i + 1, 0, k), vid(i + 1, 0, k + 1), vid(i, 0, k + 1)), zone, c_side, uv)
            m.face((vid(i, n[1], k), vid(i, n[1], k + 1), vid(i + 1, n[1], k + 1), vid(i + 1, n[1], k)), zone, c_side, uv)
        for j in range(n[1]):
            m.face((vid(0, j, k), vid(0, j, k + 1), vid(0, j + 1, k + 1), vid(0, j + 1, k)), zone, c_side, uv)
            m.face((vid(n[0], j, k), vid(n[0], j + 1, k), vid(n[0], j + 1, k + 1), vid(n[0], j, k + 1)), zone, c_side, uv)
    m.close_shell(start)


def _strap_tube(m: Mesh, pts: list[Vec3], half_w: float, half_t: float, width_axis: Vec3, zone: str,
                uv: Callable[[Vec3], Vec2], end_w: float | None = None, gather: int = 6,
                start_w: float | None = None) -> None:
    """Closed flat webbing strap (rounded 8-gon section) swept along `pts`."""
    start = len(m.faces)
    rings: list[list[int]] = []
    wa = _norm(width_axis)
    for i, p in enumerate(pts):
        t = _norm(_sub(pts[min(i + 1, len(pts) - 1)], pts[max(i - 1, 0)]))
        nrm = _norm(_cross(t, wa))
        k = max(0.0, 1.0 - (len(pts) - 1 - i) / gather)
        hw = half_w + ((end_w or half_w) - half_w) * k * k * (3.0 - 2.0 * k)
        if start_w is not None and i < 2:  # Fits between the clevis lugs
            hw = start_w + (half_w - start_w) * 0.75 * i
        ring = []
        for s in range(8):
            a = 2 * math.pi * (s + 0.5) / 8
            cw = max(-1.0, min(1.0, math.cos(a) * 1.35))
            ring.append(m.v(tuple(p[k] + wa[k] * hw * cw + nrm[k] * half_t * math.sin(a) for k in range(3))))  # type: ignore[arg-type]
        rings.append(ring)
    ch = m.chart()
    for r0, r1 in zip(rings, rings[1:]):
        m.bridge(r0, r1, zone, ch, uv)
    m.face(rings[0][::-1], zone, m.chart(), uv)
    m.face(rings[-1], zone, m.chart(), uv)
    m.close_shell(start)


def _flush_led_bezel(m: Mesh, loop: list[int], rim: list[Vec3], origin: Vec3, normal: Vec3, r: float,
                     blend: Callable[[Vec3], Vec3], chart: int, uv: Callable[[Vec3], Vec2]) -> float:
    """Low chamfered bezel and lamp cup formed in the shell itself, so no moat rings it. Returns the lamp radius."""
    mid = [m.v(blend(tuple(0.5 * (m.verts[i][k] + rim[j][k]) for k in range(3)))) for j, i in enumerate(loop)]  # type: ignore[arg-type]
    bore = 0.68 * r
    rings = [[m.v(blend(p)) for p in rim]]
    for rad, h in ((r - 0.0004, 0.0006), (r - 0.0012, 0.0007), (bore, -0.0008), (bore, -0.0036)):
        k = rad / r
        rings.append([m.v(tuple(origin[a] + (p[a] - origin[a]) * k + normal[a] * h for a in range(3))) for p in rim])  # type: ignore[arg-type]
    m.bridge(loop, mid, "shell", chart, uv)
    m.bridge(mid, rings[0], "shell", chart, uv)
    c_bez = m.chart()
    for i, zone in enumerate(("bezel", "bezel", "bezel", "led_cup")):
        m.bridge(rings[i], rings[i + 1], zone, c_bez if zone == "bezel" else m.chart(), uv)
    m.face(rings[-1], "led_cup", m.chart(), uv)
    return bore - 0.0022


def _led_cabochon(rl: float, origin: Vec3, normal: Vec3) -> Mesh:
    led = Mesh("StatusLED")
    prof = [(0.0, -0.0013, "led"), (rl, -0.0013, "led"), (rl, -0.0007, "led")]
    for i in range(1, 6):
        a = 0.5 * math.pi * i / 6
        prof.append((rl * math.cos(a), -0.0007 + 0.0021 * math.sin(a), "led"))
    prof.append((0.0, 0.0014, "led"))
    add_revolve(led, origin, normal, prof, 28, lambda p: (0.0, 0.0))
    return led


def _led_shells(hole_r: float, origin: Vec3, normal: Vec3) -> tuple[Mesh, Mesh]:
    """Recessed bezel cup + flush sapphire cabochon, both in the local socket frame along `normal`."""
    rb = hole_r - GAP
    bore = rb * 0.76
    bez = Mesh("StatusLEDBezel")
    uv = lambda p: (0.0, 0.0)  # noqa: E731
    add_revolve(bez, origin, normal, [
        (0.0, -0.0060, "socket"), (rb, -0.0060, "bezel"), (rb, -0.0002, "bezel"), (rb - 0.0006, 0.0004, "bezel"),
        (bore + 0.0004, 0.0004, "bezel"), (bore, -0.0000, "led_cup"), (bore, -0.0034, "led_cup"), (0.0, -0.0034, "led_cup"),
    ], 32, uv)
    return bez, _led_cabochon(bore - 0.0022, origin, normal)


# ---------------------------------------------------------------------------
# Radial conformal pod
# ---------------------------------------------------------------------------


def _bisect(fn: Callable[[float], float], lo: float, hi: float) -> float:
    for _ in range(46):
        mid = 0.5 * (lo + hi)
        if fn(mid) < 0.0:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _radial_stations(spec: RadialPodSpec) -> tuple[list[float], int]:
    """Ray angles (from +Z toward +X) around the aperture; returns `(angles, led_half_columns)`."""
    hw, hl, r = spec.ap_half_w_m, spec.ap_half_l_m, spec.ap_corner_r_m
    led_dist = spec.led_z_m - spec.ap_mid_z_m
    x_patch = (spec.led_hole_r_m + 0.0045) * hl / led_dist
    half = [x_patch * f for f in (0.25, 0.5, 0.75, 1.0)]
    n_led = len(half)
    x_flat = hw - r
    half += [x_patch + (x_flat - x_patch) * f for f in (0.15, 0.3, 0.45, 0.6, 0.73, 0.86, 1.0)]
    pts: list[Vec2] = [(x, hl) for x in half]
    for i in range(1, 9):
        a = 0.5 * math.pi * i / 8
        pts.append((x_flat + r * math.sin(a), hl - r + r * math.cos(a)))
    n_side = 12
    pts += [(hw, (hl - r) * (1.0 - 2.0 * i / n_side)) for i in range(1, n_side + 1)]
    for i in range(1, 9):
        a = 0.5 * math.pi * i / 8
        pts.append((x_flat + r * math.cos(a), -(hl - r) - r * math.sin(a)))
    pts += [(x_flat * (1.0 - i / 7), -hl) for i in range(1, 7)]
    ang = [math.atan2(x, z) for x, z in pts]
    return [0.0, *ang, math.pi, *[2 * math.pi - a for a in reversed(ang)]], n_led


def _radial_ray_rows(spec: RadialPodSpec, angles: list[float]):
    zc = spec.ap_mid_z_m

    def ring(fn: Callable[[float, float], float]) -> list[Vec2]:
        out = []
        for a in angles:
            s, c = math.sin(a), math.cos(a)
            t = _bisect(lambda t: fn(t * s, zc + t * c), 1e-4, 0.6)  # noqa: B023
            out.append((t * s, zc + t * c))
        return out

    return ring


def radial_body(spec: RadialPodSpec) -> tuple[Mesh, Mesh]:
    """`HousingBody` (one closed shell: skirt, flange, crown, collar, rabbet, pocket, LED socket) + LED."""
    m = Mesh("HousingBody")
    angles, n_led = _radial_stations(spec)
    n = len(angles)
    ring = _radial_ray_rows(spec, angles)
    crown = lambda x, z: radial_crown_d(spec, x, z)  # noqa: E731
    outline = ring(lambda x, z: radial_outline_sdf(spec, x, z))
    foot = ring(lambda x, z: radial_outline_sdf(spec, x, z) + spec.ledge_w_m)
    collar = ring(lambda x, z: radial_aperture_sdf(spec, x, z) - spec.collar_w_m)
    rim_o = ring(lambda x, z: radial_aperture_sdf(spec, x, z) - 0.0008)
    rim = ring(lambda x, z: radial_aperture_sdf(spec, x, z))
    lip = ring(lambda x, z: radial_aperture_sdf(spec, x, z) + spec.rabbet_w_m)

    def lerp(a: list[Vec2], b: list[Vec2], t: float) -> list[Vec2]:
        return [(p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t) for p, q in zip(a, b)]

    def at(plan: list[Vec2], d: float | Callable[[int, Vec2], float]) -> list[Vec3]:
        return [(x, -(d(i, (x, z)) if callable(d) else d), z) for i, (x, z) in enumerate(plan)]

    fd, w = spec.flange_d_m, spec.ledge_w_m
    base = lerp(outline, foot, 0.004 / w)  # Drafted skirt hugs 1.25 m hulls at the widest station
    rows: list[list[Vec3]] = [
        at(base, -spec.tuck_m), at(outline, 0.0), at(outline, fd - 0.0012), at(lerp(outline, foot, 0.0012 / w), fd),
        at(lerp(outline, foot, 1.0 - 0.0030 / w), fd), at(lerp(outline, foot, 1.0 - 0.0026 / w), spec.foot_d_m - 0.0005),
        at(foot, spec.foot_d_m),
    ]
    c_skirt, c_ledge, c_crown = m.chart(), m.chart(), m.chart()
    zones = ["backplate"] * 6  # Wears the active housing finish, shadow groove included
    charts = [c_skirt, c_skirt, c_ledge, c_ledge, c_ledge, c_ledge]

    # Crown rows from foot (t=0) up to collar (t=1); two of them bracket the LED socket on the nose ray.
    z_f, z_c = foot[0][1], collar[0][1]
    t_of = lambda z: (z_f - z) / (z_f - z_c)  # noqa: E731
    ph = spec.led_hole_r_m + 0.0045
    t0, t1 = t_of(spec.led_z_m + ph), t_of(spec.led_z_m - ph)
    ts = [0.006, 0.022, 0.052, 0.10, 0.16, 0.23, 0.31, 0.38]
    ts = [t for t in ts if t < t0 - 0.03]
    row_led0 = len(rows) + len(ts)
    ts += [t0 + (t1 - t0) * i / 4 for i in range(5)]
    ts += [t1 + (1.0 - t1) * f for f in (0.4, 0.75)]
    for t in ts:
        rows.append(at(lerp(foot, collar, t), lambda _i, p: crown(*p)))
        zones.append("shell")
        charts.append(c_crown)
    rows.append(at(collar, lambda _i, p: crown(*p)))
    zones.append("shell")
    charts.append(c_crown)

    c_collar = m.chart()
    rows.append(at(lerp(collar, rim_o, 0.5), lambda _i, p: crown(*p)))
    rows.append(at(rim_o, lambda _i, p: crown(*p)))
    rim_d = [crown(x, z) for x, z in rim]
    drop = spec.door_t_m + 0.0028
    rows.append(at(rim, lambda i, _p: rim_d[i] - 0.0007))
    rows.append(at(rim, lambda i, _p: rim_d[i] - drop))
    rows.append(at(lip, lambda i, _p: rim_d[i] - drop))
    rows.append(at(lip, spec.pocket_floor_d_m))
    zones += ["trim", "trim", "trim", "rabbet", "rabbet", "pocket"]
    charts += [c_collar, c_collar, c_collar, m.chart(), m.chart(), m.chart()]

    start = len(m.faces)
    ids = [[m.v(p) for p in row] for row in rows]
    cols = set(range(-n_led, n_led))
    for i in range(len(rows) - 1):
        for k in range(n):
            col = k if k < n // 2 else k - n
            if row_led0 <= i < row_led0 + 4 and col in cols:
                continue
            kn = (k + 1) % n
            ch = charts[i] if zones[i] == "shell" else m.sector(charts[i], ((k + n // 8) % n) * 4 // n)
            m.face((ids[i][k], ids[i][kn], ids[i + 1][kn], ids[i + 1][k]), zones[i], ch, _uv_xz)
    m.face(ids[0][::-1], "underside", m.chart(), _uv_xz)
    m.face(ids[-1], "pocket", m.chart(), _uv_xz)

    c = (0.0, -crown(0.0, spec.led_z_m), spec.led_z_m)
    nrm = radial_crown_normal(spec, 0.0, spec.led_z_m)
    lo, hi = row_led0, row_led0 + 4
    loop = ([ids[lo][k % n] for k in range(-n_led, n_led + 1)] + [ids[r][n_led] for r in range(lo + 1, hi + 1)]
            + [ids[hi][k % n] for k in range(n_led - 1, -n_led - 1, -1)] + [ids[r][-n_led % n] for r in range(hi - 1, lo, -1)])
    rim_pts: list[Vec3] = []
    v_ax = _norm(_cross(nrm, (1.0, 0.0, 0.0)))
    for a in _socket_angles([_sub(m.verts[i], c) for i in loop], (1.0, 0.0, 0.0), v_ax, n_led):
        rim_pts.append((c[0] + spec.led_hole_r_m * math.cos(a),
                        c[1] + spec.led_hole_r_m * math.sin(a) * v_ax[1],
                        c[2] + spec.led_hole_r_m * math.sin(a) * v_ax[2]))
    led_r = _flush_led_bezel(m, loop, rim_pts, c, nrm, spec.led_hole_r_m, lambda p: (p[0], -crown(p[0], p[2]), p[2]), c_crown, _uv_xz)
    m.close_shell(start)
    return m, _led_cabochon(led_r, c, nrm)


def radial_doors(spec: RadialPodSpec) -> tuple[Mesh, Mesh]:
    """Curved clamshell leaves in part space (the builder re-bases them onto `HatchPivot_L/R`)."""
    z0, z1 = spec.ap_z_min_m + SEAM_M, spec.ap_z_max_m - SEAM_M
    r = spec.ap_corner_r_m - SEAM_M
    ends = [0.0, 0.0007, 0.06 * r + 0.0007, 0.18 * r, 0.36 * r, 0.62 * r, r]
    zs = [z0 + e for e in ends]
    b0, b1 = spec.band_z_m
    mid = [z0 + r + (b0 - z0 - r) * i / 9 for i in range(1, 9)]
    zs += [*mid, b0, 0.5 * (b0 + b1), min(b1, z1 - r - 1e-4)]
    zs += [z1 - e for e in reversed(ends)]
    b_hi = min(b1, z1 - r - 1e-4)
    us = [0.0, 0.012, 0.16, 0.32, 0.48, 0.63, 0.77, 0.89, 0.988, 1.0]
    xc = 0.5 * SEAM_M
    out: list[Mesh] = []
    for side, tag in ((-1, "L"), (1, "R")):
        m = Mesh(f"HatchCover_{tag}")
        outer, inner = [], []
        for j, z in enumerate(zs):
            xo = radial_door_x_out(spec, z)
            ro, ri = [], []
            for i, u in enumerate(us):
                x = side * (xc + (xo - xc) * u)
                d = radial_crown_d(spec, x, z)
                edge = i in (0, len(us) - 1) or j in (0, len(zs) - 1)
                ro.append((x, -(d - (0.0006 if edge else 0.0)), z))
                ri.append((x, -(d - spec.door_t_m), z))
            outer.append(ro)
            inner.append(ri)
        band = [zs.index(b0), zs.index(b_hi)]
        _slab(m, outer, inner, lambda j, _i: "trim" if band[0] <= j < band[1] else "shell",  # noqa: B023
              _uv_xz, _uv_lid_radial, "lid")
        out.append(m)
    return out[0], out[1]


def radial_bay(spec: RadialPodSpec) -> Mesh:
    """`RiserBayInterior`: drop-in machined mortar tub, radial floor ribs, load boss, clevis and pin."""
    m = Mesh("RiserBayInterior")
    angles, _ = _radial_stations(spec)
    ring = _radial_ray_rows(spec, angles)
    o = spec.rabbet_w_m + GAP
    wall_o = ring(lambda x, z: radial_aperture_sdf(spec, x, z) + o)
    wall_i = ring(lambda x, z: radial_aperture_sdf(spec, x, z) + o + 0.0024)
    bot = spec.pocket_floor_d_m + GAP
    floor = bot + 0.0025
    clear = 0.0065 * spec.depth_m / 0.080  # The door heel swings inward over the tub rim
    top = [radial_crown_d(spec, x, z) - spec.door_t_m - clear for x, z in wall_i]
    start = len(m.faces)
    rows = [
        [(x, -bot, z) for x, z in wall_o], [(x, -top[i], z) for i, (x, z) in enumerate(wall_o)],
        [(x, -top[i], z) for i, (x, z) in enumerate(wall_i)], [(x, -floor, z) for x, z in wall_i],
    ]
    ids = _ring_stack(m, rows, ["bay"] * 3, [m.chart(), m.chart(), m.chart()], _uv_xz)
    m.face(ids[0][::-1], "bay", m.chart(), _uv_xz)
    m.face(ids[-1], "bay_floor", m.chart(), _uv_xz)
    m.close_shell(start)

    s = spec.width_m / 0.240
    zc = spec.ap_mid_z_m
    boss_r = 0.0210 * s
    add_revolve(m, (0.0, -floor, zc), (0, -1, 0), [
        (0.0, -0.0015, "bay"), (boss_r, -0.0015, "bay"), (boss_r, 0.0050, "bay"), (boss_r - 0.0010, 0.0060, "alu"),
        (boss_r * 0.62, 0.0060, "alu"), (boss_r * 0.58, 0.0052, "bay"), (0.0, 0.0052, "bay"),
    ], 32, _uv_xz)
    for k in range(8):
        a = math.pi * (k + 0.5) / 4
        s_, c_ = math.sin(a), math.cos(a)
        reach = _bisect(lambda t: radial_aperture_sdf(spec, t * s_, zc + t * c_) + o + 0.0060, 1e-3, 0.4)  # noqa: B023
        r0 = boss_r + 0.0024
        mid = 0.5 * (r0 + reach)
        add_box(m, (mid * s_, -(floor + 0.0014), zc + mid * c_), (0.5 * (reach - r0), 0.0028, 0.0017 * s), "bay", _uv_xz,
                axes=((s_, 0.0, c_), (0.0, 1.0, 0.0), (-c_, 0.0, s_)))
    pin_d = radial_anchor(spec)[1] * -1.0
    lug_top = pin_d + 0.0045
    base = floor + 0.0030
    for sx in (-1, 1):
        add_box(m, (sx * 0.0080 * s, -0.5 * (base + lug_top), zc), (0.0020 * s, 0.5 * (lug_top - base), 0.0070 * s), "alu", _uv_xz)
    add_revolve(m, (-0.0125 * s, -pin_d, zc), (1, 0, 0), [
        (0.0, 0.0, "steel"), (0.0030, 0.0, "steel"), (0.0030, 0.0250 * s, "steel"), (0.0, 0.0250 * s, "steel"),
    ], 14, _uv_xz)
    return m


def radial_anchor(spec: RadialPodSpec) -> Vec3:
    """Static load pin inside the bay."""
    floor = spec.pocket_floor_d_m + GAP + 0.0025
    return (0.0, -(floor + 0.0125), spec.ap_mid_z_m)


def radial_bag(spec: RadialPodSpec) -> Mesh:
    """Vacuum-packed quilted deployment bag that follows the underside of the curved doors."""
    m = Mesh("PackedCanopyBag")
    o = spec.rabbet_w_m + 2 * GAP + 0.0024
    hw, hl = spec.ap_half_w_m - o, spec.ap_half_l_m - o
    base = -radial_anchor(spec)[1] + 0.0045 + GAP

    def place(a: float, b: float, w: float) -> Vec3:
        x, z = a * hw, spec.ap_mid_z_m + b * hl
        top = radial_crown_d(spec, x, z) - spec.door_t_m - 0.0030
        return (x, -(base + (top - base) * 0.5 * (w + 1.0)), z)

    def quilt(a: float, b: float) -> float:
        return 0.10 * (1.0 - abs(math.sin(2.0 * math.pi * a)) ** 0.5 * abs(math.sin(3.0 * math.pi * b)) ** 0.5)

    _pillow(m, place, (12, 18, 3), 7.0, "bag", _uv_xz, quilt)
    return m


def radial_strop(spec: RadialPodSpec) -> Mesh:
    """Static bridle from the bay load pin out through the open mouth to `CanopyRoot` (deployed only)."""
    m = Mesh("RiserStrop")
    p0, p3 = radial_anchor(spec), radial_canopy_root(spec)
    p1, p2 = (0.0, p0[1] - 0.030, p0[2] + 0.004), (0.0, p3[1] + 0.012, p3[2] - 0.030)
    pts = [tuple((1 - t) ** 3 * p0[k] + 3 * (1 - t) ** 2 * t * p1[k] + 3 * (1 - t) * t * t * p2[k] + t ** 3 * p3[k]
                 for k in range(3)) for t in (i / 14 for i in range(15))]
    _strap_tube(m, pts, 0.0050, 0.0020, (1, 0, 0), "strap", _uv_strap(pts))  # type: ignore[arg-type]
    return m


# ---------------------------------------------------------------------------
# Inline wafer
# ---------------------------------------------------------------------------


def _polar(r: float, phi_deg: float, z: float) -> Vec3:
    a = math.radians(phi_deg)
    return (r * math.sin(a), r * math.cos(a), z)


def _wrap_deg(p: Vec3) -> float:
    return math.degrees(math.atan2(p[0], p[1]))


def _uv_wall(spec: InlineWaferSpec) -> Callable[[Vec3], Vec2]:
    """`u` = arc seen from outside (reads left to right); wraps behind the wafer at `phi = 180`."""
    return lambda p: (-math.radians(_wrap_deg(p)) * spec.drum_r_m, p[2])


def _uv_cap(p: Vec3) -> Vec2:
    return (p[0], p[1])


def inline_body(spec: InlineWaferSpec) -> tuple[Mesh, Mesh, Mesh]:
    """`HousingBody`: revolved flange/drum/bore section with the crescent bay pulled into the same shell."""
    m = Mesh("HousingBody")
    ro, rd, hh = spec.r_out_m, spec.drum_r_m, spec.half_h_m
    zb, zo, tb = hh - spec.flange_h_m, spec.bay_half_z_m, spec.band_half_z_m
    rb = 0.5 * spec.free_iva_bore_m
    r_led = rd - spec.door_t_m - 0.0028  # Rabbet landing under the doors
    ri, w = spec.bay_inner_r_m, spec.rabbet_w_m
    wall, cap = _uv_wall(spec), _uv_cap
    e = 0.0014

    # (r, z) outside the bay | rabbet section | full pocket section -- all index-matched.
    top = [(ro - e, hh), (ro, hh - e), (ro, zb + e), (ro - e, zb), (rd - 0.0022, zb), (rd - 0.0022, zb - 0.0026), (rd, zb - 0.0026)]
    drum = [(rd, zo)] * 4 + [(rd, tb), (rd, 0.5 * tb), (rd, 0.0), (rd, -0.5 * tb), (rd, -tb)] + [(rd, -zo)] * 4
    rab = ([(rd, zo), (r_led, zo), (r_led, zo - w), (r_led, zo - w)] + [(r_led, z) for _, z in drum[4:9]]
           + [(r_led, -zo + w), (r_led, -zo + w), (r_led, -zo), (rd, -zo)])
    poc = ([(rd, zo), (r_led, zo), (r_led, zo - w), (ri, zo - w)] + [(ri, z) for _, z in drum[4:9]]
           + [(ri, -zo + w), (r_led, -zo + w), (r_led, -zo), (rd, -zo)])
    bot = [(r, -z) for r, z in reversed(top)]
    if rb > 0.0:
        tail = [(rb + e, -hh), (rb, -hh + e), (rb, hh - e), (rb + e, hh)]
    else:
        tail = [(0.0, -hh), (0.0, hh)]
    n_top, n_drum = len(top), len(drum)
    zone_out = (["flange"] * 3 + ["groove"] * 3 + ["shell"]                       # Top flange, shadow groove, drum rim
                + ["shell"] * 4 + ["trim"] * 4 + ["shell"] * 5                    # Drum + role band
                + ["groove"] * 3 + ["flange"] * 3 + ["cap"]                       # Bottom flange, underside
                + (["bore"] * 3 + ["cap"] if rb > 0.0 else ["cap"] * 2))
    np_ = n_top + n_drum + len(bot) + len(tail)
    assert len(zone_out) == np_, (len(zone_out), np_)

    ap, sd = spec.bay_half_arc_deg, math.degrees(w / rd)
    led_c = spec.led_azimuth_deg
    ph_deg = math.degrees(tb / rd)
    led_cols = [led_c - ph_deg + 2 * ph_deg * i / 8 for i in range(9)]
    b0, b1 = spec.band_start_deg, 360.0 - ap - (spec.band_start_deg - led_c - ph_deg) - 0.4
    step = 5.0 if spec.diameter_m > 1.0 else 7.5
    n_mid = max(2, round((b1 - b0) / step))
    phis: list[tuple[float, str]] = [(ap, "out"), *[(a, "out") for a in led_cols]]
    phis += [(b0 + (b1 - b0) * i / n_mid, "out") for i in range(n_mid + 1)]
    phis += [(360.0 - ap, "out"), (360.0 - ap, "rab"), (360.0 - ap + sd, "rab"), (360.0 - ap + sd, "poc")]
    n_bay = max(8, round(2 * (ap - sd) / (step * 0.8)))
    phis += [(360.0 - ap + sd + 2 * (ap - sd) * i / n_bay, "poc") for i in range(1, n_bay + 1)]
    phis += [(360.0 + ap - sd, "rab"), (360.0 + ap, "rab")]

    sections = {"out": top + drum + bot + tail, "rab": top + rab + bot + tail, "poc": top + poc + bot + tail}
    start = len(m.faces)
    cache: dict[tuple[int, int, int], int] = {}

    def vid(phi: float, r: float, z: float) -> int:
        key = (0 if r < 1e-9 else round((phi % 360.0) * 1e4) % 3600000, round(r * 1e7), round(z * 1e7))
        if key not in cache:
            cache[key] = m.v(_polar(r, phi, z))
        return cache[key]

    ids = [[vid(a, r, z) for r, z in sections[s]] for a, s in phis]
    led_first = next(i for i, (a, _) in enumerate(phis) if abs(a - led_cols[0]) < 1e-9)
    p_led = n_top + 4  # First band profile index
    chart_of = _chart_table(m, zone_out)
    c_poc, c_back, c_jamb = m.chart(), m.chart(), m.chart()
    n_sec = len(phis)
    for i in range(n_sec):
        inext = (i + 1) % n_sec
        s0, s1 = phis[i][1], phis[inext][1]
        a0 = phis[i][0]
        jamb = abs((phis[inext][0] - a0) % 360.0) < 1e-6
        for j in range(np_):
            jn = (j + 1) % np_
            if led_first <= i < led_first + 8 and p_led <= j < p_led + 4:
                continue
            in_bay = n_top <= j < n_top + n_drum - 1 and (s0 != "out" or s1 != "out")
            if in_bay:
                zone = "rabbet" if jamb or "rab" in (s0, s1) or j in (n_top, n_top + 1, n_top + n_drum - 3, n_top + n_drum - 2) else "pocket"
                chart = c_jamb if jamb else (c_back if n_top + 3 <= j < n_top + 9 else c_poc)
                uv = wall
            else:
                zone, chart = zone_out[j], chart_of[j]
                if zone == "trim" and not (b0 - 1e-6 <= a0 <= b1 - 1e-6):
                    zone = "shell"
                uv = cap if zone == "cap" else wall
                if zone != "cap":
                    chart = m.sector(chart, int((a0 % 360.0) // 45.0))
            m.face((ids[i][j], ids[inext][j], ids[inext][jn], ids[i][jn]), zone, chart, uv)
    _fix_wrap(m, start, 2 * math.pi * rd)

    c = _polar(rd, led_c, 0.0)
    nrm = _polar(1.0, led_c, 0.0)
    lo, hi = led_first, led_first + 8
    loop = ([ids[i][p_led] for i in range(lo, hi + 1)] + [ids[hi][j] for j in range(p_led + 1, p_led + 5)]
            + [ids[i][p_led + 4] for i in range(hi - 1, lo - 1, -1)] + [ids[lo][j] for j in range(p_led + 3, p_led, -1)])
    tan = _polar(1.0, led_c + 90.0, 0.0)
    rim_pts = []
    for a in _socket_angles([_sub(m.verts[i], c) for i in loop], tan, (0.0, 0.0, 1.0), 4):
        s_arc = spec.led_hole_r_m * math.cos(a)
        rim_pts.append(_polar(rd, led_c + math.degrees(s_arc / rd), spec.led_hole_r_m * math.sin(a)))

    def snap(p: Vec3) -> Vec3:
        return _polar(rd, _wrap_deg(p), p[2])

    _patch_to_socket(m, loop, rim_pts, nrm, 0.0082, snap, "shell", m.sector(chart_of[p_led], int(led_c // 45.0)), wall)
    m.close_shell(start)

    _inline_fairlead(m, spec, wall)
    bez, led = _led_shells(spec.led_hole_r_m, c, nrm)
    return m, bez, led


def _chart_table(m: Mesh, zones: list[str]) -> list[int]:
    """One chart per run of like zones. The wafer is so large that each 45 deg flange strip, with its
    millimetre-wide bevels and shadow groove, still flattens with under 1% stretch."""
    group = {"flange": "rim", "groove": "rim", "shell": "drum", "trim": "drum"}
    out: list[int] = []
    prev = None
    for z in zones:
        g = group.get(z, z)
        if g != prev:
            chart, prev = m.chart(), g
        out.append(chart)
    return out


def _fix_wrap(m: Mesh, start: int, circ: float) -> None:
    """Keep detail UVs continuous on faces that straddle `phi = 180`."""
    for k in range(start, len(m.faces)):
        if m.zones[k] == "cap":
            continue
        us = [u for u, _ in m.duv[k]]
        if max(us) - min(us) > 0.5 * circ:
            m.duv[k] = tuple((u + circ if u < 0.0 else u, v) for u, v in m.duv[k])


def _inline_fairlead(m: Mesh, spec: InlineWaferSpec, uv: Callable[[Vec3], Vec2]) -> None:
    """Twin forged cheeks + rounded 316 roller on the upper bay lip."""
    ry, rz, rr, hl = spec.roller_y_m, spec.fairlead_z_m, spec.roller_r_m, spec.roller_half_l_m
    y_in = spec.drum_r_m - 0.0060
    y_out = ry + rr * 0.72
    z_lo, z_hi = spec.bay_half_z_m + 0.0022, spec.half_h_m - 0.0006
    for sx in (-1, 1):
        x = sx * (hl + 0.0020 + 0.0025)
        add_box(m, (x, 0.5 * (y_in + y_out), 0.5 * (z_lo + z_hi)), (0.0025, 0.5 * (y_out - y_in), 0.5 * (z_hi - z_lo)),
                "flange", uv, chamfer=0.0012)
        add_revolve(m, (x + sx * 0.0018, ry, rz), (sx, 0, 0), [
            (0.0, 0.0, "steel"), (rr * 0.46, 0.0, "steel"), (rr * 0.46, 0.0020, "steel"), (rr * 0.34, 0.0028, "steel"), (0.0, 0.0028, "steel"),
        ], 6, uv)
    add_revolve(m, (-hl, ry, rz), (1, 0, 0), [
        (0.0, 0.0, "steel"), (rr * 0.80, 0.0, "steel"), (rr, 0.0018, "steel"), (rr, 2 * hl - 0.0018, "steel"),
        (rr * 0.80, 2 * hl, "steel"), (0.0, 2 * hl, "steel"),
    ], 28, uv)
    add_revolve(m, (-(hl + 0.0035), ry, rz), (1, 0, 0), [
        (0.0, 0.0, "steel"), (rr * 0.30, 0.0, "steel"), (rr * 0.30, 2 * hl + 0.0070, "steel"), (0.0, 2 * hl + 0.0070, "steel"),
    ], 12, uv)


def inline_doors(spec: InlineWaferSpec) -> tuple[Mesh, Mesh]:
    rd, t = spec.drum_r_m, spec.door_t_m
    wall = _uv_wall(spec)
    lid = lambda p: (-wall(p)[0], p[2])  # noqa: E731
    zt, tb = spec.bay_half_z_m - SEAM_M, spec.band_half_z_m
    e = 0.0007
    zs = [-zt, -zt + e, -0.6 * zt - 0.4 * tb, -tb, 0.0, tb, 0.6 * zt + 0.4 * tb, zt - e, zt]
    a0, a1 = 0.5 * spec.seam_deg, spec.bay_half_arc_deg - spec.seam_deg
    ed = math.degrees(e / rd)
    n = 9 if spec.diameter_m > 1.0 else 7
    arcs = [a0, a0 + ed, *[a0 + (a1 - a0) * i / n for i in range(1, n)], a1 - ed, a1]
    out: list[Mesh] = []
    for side, tag in ((-1, "L"), (1, "R")):
        m = Mesh(f"HatchCover_{tag}")
        outer, inner = [], []
        for j, z in enumerate(zs):
            edge_z = j in (0, len(zs) - 1)
            outer.append([_polar(rd - (0.0006 if edge_z or i in (0, len(arcs) - 1) else 0.0), side * a, z) for i, a in enumerate(arcs)])
            inner.append([_polar(rd - t, side * a, z) for a in arcs])
        _slab(m, outer, inner, lambda j, _i: "trim" if 3 <= j < 5 else "shell", wall, lid, "lid")
        out.append(m)
    return out[0], out[1]


def inline_anchor(spec: InlineWaferSpec) -> Vec3:
    return (0.0, spec.bay_inner_r_m + GAP + 0.0025 + 0.0150, 0.0)


def inline_bay(spec: InlineWaferSpec) -> Mesh:
    """`RiserBayInterior`: open-front curved mortar tray, vertical ribs, load clevis and pin."""
    m = Mesh("RiserBayInterior")
    wall = _uv_wall(spec)
    r_front = spec.drum_r_m - spec.door_t_m - 0.0030
    rb = spec.bay_inner_r_m + GAP
    zt = spec.bay_half_z_m - spec.rabbet_w_m - GAP
    at = spec.bay_half_arc_deg - math.degrees((spec.rabbet_w_m + GAP) / spec.bay_inner_r_m)
    t = 0.0024
    at_i = at - math.degrees(t / spec.bay_inner_r_m)
    n = 14
    start = len(m.faces)

    def arc(r: float, half: float, z: float) -> list[int]:
        return [m.v(_polar(r, -half + 2 * half * i / n, z)) for i in range(n + 1)]

    ob, of = [arc(rb, at, s * zt) for s in (-1, 1)], [arc(r_front, at, s * zt) for s in (-1, 1)]
    ib, if_ = [arc(rb + t, at_i, s * (zt - t)) for s in (-1, 1)], [arc(r_front, at_i, s * (zt - t)) for s in (-1, 1)]
    q = lambda a, b, zone, ch: m.bridge(a, b, zone, ch, wall, closed=False)  # noqa: E731
    q(ob[0], ob[1], "bay", m.chart())
    q(of[0], ob[0], "bay", m.chart())
    q(ob[1], of[1], "bay", m.chart())
    c_rim = m.chart()
    q(if_[0], of[0], "bay", c_rim)
    q(of[1], if_[1], "bay", c_rim)
    q(ib[0], if_[0], "bay", m.chart())
    q(if_[1], ib[1], "bay", m.chart())
    q(ib[1], ib[0], "bay_floor", m.chart())
    for k, flip in ((0, False), (n, True)):
        for poly, zone in (((ob[0][k], ob[1][k], of[1][k], of[0][k]), "bay"),
                           ((of[0][k], of[1][k], if_[1][k], if_[0][k]), "bay"),
                           ((if_[0][k], if_[1][k], ib[1][k], ib[0][k]), "bay")):
            m.face(tuple(reversed(poly)) if flip else poly, zone, m.chart(), wall)
    m.close_shell(start)

    r_floor = rb + t
    s = 1.0 if spec.diameter_m > 1.0 else 0.72
    rib_h = 0.5 * (zt - t) * 2 - 0.0050
    for k in range(-3, 4):
        if k in (0, -2):  # Load boss at the centre, stencil panel on the -X side
            continue
        a = at_i * k / 3.6
        rad, tan = _polar(1.0, a, 0.0), _polar(1.0, a + 90.0, 0.0)
        add_box(m, _polar(r_floor + 0.0016, a, 0.0), (0.0020, 0.0036, rib_h), "bay", wall, axes=(tan, rad, (0, 0, 1)))
    add_revolve(m, (0.0, r_floor, 0.0), (0, 1, 0), [
        (0.0, -0.0010, "bay"), (0.0260 * s, -0.0010, "bay"), (0.0260 * s, 0.0050, "bay"), (0.0250 * s, 0.0060, "alu"),
        (0.0165 * s, 0.0060, "alu"), (0.0160 * s, 0.0052, "bay"), (0.0, 0.0052, "bay"),
    ], 32, wall)
    pin_y = inline_anchor(spec)[1]
    for sx in (-1, 1):
        add_box(m, (sx * 0.0100 * s, 0.5 * (r_floor + 0.0030 + pin_y + 0.0050), 0.0), (0.0025 * s, 0.5 * (pin_y + 0.0020 - r_floor), 0.0090 * s), "alu", wall)
    add_revolve(m, (-0.0150 * s, pin_y, 0.0), (1, 0, 0), [
        (0.0, 0.0, "steel"), (0.0034, 0.0, "steel"), (0.0034, 0.0300 * s, "steel"), (0.0, 0.0300 * s, "steel"),
    ], 14, wall)
    return m


def inline_bag(spec: InlineWaferSpec) -> Mesh:
    m = Mesh("PackedCanopyBag")
    r0 = inline_anchor(spec)[1] + 0.0050 + GAP
    r1 = spec.drum_r_m - spec.door_t_m - 0.0034
    hz = spec.bay_half_z_m - spec.rabbet_w_m - 2 * GAP - 0.0024
    half = spec.bay_half_arc_deg - math.degrees((spec.rabbet_w_m + 2 * GAP + 0.0024 + 0.0004) / spec.bay_inner_r_m)

    def place(a: float, b: float, w: float) -> Vec3:
        return _polar(r0 + (r1 - r0) * 0.5 * (w + 1.0), -a * half, b * hz)

    def quilt(a: float, b: float) -> float:
        return 0.085 * (1.0 - abs(math.sin(4.0 * math.pi * a)) ** 0.5 * abs(math.sin(1.5 * math.pi * (b + 1))) ** 0.5)

    _pillow(m, place, (28, 10, 3), 8.0, "bag", _uv_wall(spec), quilt)
    return m


def _uv_strap(pts: list[Vec3]) -> Callable[[Vec3], Vec2]:
    """`u` across the webbing, `v` along its length, so the weave always runs straight down the strap."""
    run = [0.0]
    for a, b in zip(pts, pts[1:]):
        run.append(run[-1] + math.dist(a, b))

    def uv(p: Vec3) -> Vec2:
        i = min(range(len(pts)), key=lambda j: math.dist((0.0, *pts[j][1:]), (0.0, *p[1:])))
        return (p[0], run[i])
    return uv


def inline_strop(spec: InlineWaferSpec) -> Mesh:
    """Static bridle: bay load pin -> open mouth -> under and around the roller -> `CanopyRoot`."""
    m = Mesh("RiserStrop")
    ht = 0.0022
    root = inline_canopy_root(spec)
    r_wrap = root[1] - spec.roller_y_m
    ay, az = inline_anchor(spec)[1:]
    dy, dz = spec.roller_y_m - ay, spec.fairlead_z_m - az
    dist = math.hypot(dy, dz)
    ang = math.atan2(dz, dy) - math.asin(r_wrap / dist)  # Lower tangent line from the pin to the roller wrap
    tan_l = math.sqrt(dist * dist - r_wrap * r_wrap)
    pts: list[Vec3] = [(0.0, ay + math.cos(ang) * tan_l * t, az + math.sin(ang) * tan_l * t) for t in (0.0, 0.12, 0.3, 0.6, 0.85)]
    a0 = ang - 0.5 * math.pi
    pts += [(0.0, spec.roller_y_m + r_wrap * math.cos(a0 * (1 - k / 9)), spec.fairlead_z_m + r_wrap * math.sin(a0 * (1 - k / 9)))
            for k in range(10)]
    _strap_tube(m, pts, 0.0115 if spec.diameter_m > 1.0 else 0.0085, ht, (1, 0, 0), "strap", _uv_strap(pts), end_w=spec.riser_half_r_m,
                start_w=0.0070 if spec.diameter_m > 1.0 else 0.0050)
    return m


# ---------------------------------------------------------------------------
# Part assembly
# ---------------------------------------------------------------------------


def build_part_meshes(spec: RadialPodSpec | InlineWaferSpec) -> dict[str, Mesh]:
    """All housing sub-meshes in part space with the doors closed (`0 deg`)."""
    if isinstance(spec, RadialPodSpec):
        body, led = radial_body(spec)
        dl, dr = radial_doors(spec)
        parts = [body, led, dl, dr, radial_bay(spec), radial_bag(spec), radial_strop(spec)]
    else:
        body, bez, led = inline_body(spec)
        dl, dr = inline_doors(spec)
        parts = [body, bez, led, dl, dr, inline_bay(spec), inline_bag(spec), inline_strop(spec)]
    return {p.name: p.compact() for p in parts}


def bake_tiles() -> Mesh:
    """Two flat swatches packed into the housing atlas for soft goods that live under `CanopyRoot`."""
    m = Mesh("BakeTiles")
    for k, zone in enumerate(("strap", "steel")):
        x = 0.10 * k
        ids = [m.v((x + u, 0.0, v)) for u, v in ((0.0, 0.0), (0.045, 0.0), (0.045, 0.045), (0.0, 0.045))]
        m.face(ids, zone, m.chart(), _uv_xz)
    return m


def triangles(m: Mesh, faces: Iterable[int] | None = None) -> list[tuple[Vec3, Vec3, Vec3]]:
    out = []
    for k in range(len(m.faces)) if faces is None else faces:
        f = m.faces[k]
        if len(f) > 6:  # Planar caps: fan from the centroid (all caps here are star-shaped)
            c = tuple(sum(m.verts[i][a] for i in f) / len(f) for a in range(3))
            out += [(c, m.verts[f[i]], m.verts[f[(i + 1) % len(f)]]) for i in range(len(f))]
        else:
            out += [(m.verts[f[0]], m.verts[f[i]], m.verts[f[i + 1]]) for i in range(1, len(f) - 1)]
    return out  # type: ignore[return-value]
