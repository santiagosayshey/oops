"""bpy-free mesh primitives shared by the four CAD modules and test_kinematics.py."""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass
class Part:
    """One rigid shell in its group's local frame. ``joint`` marks pins/balls that
    intentionally pass through a mating part and are exempt from clearance checks."""

    name: str
    group: str
    mat: str
    verts: list
    faces: list
    soft: set = field(default_factory=set)  # edges kept smooth at any dihedral angle
    uvs: list = field(default_factory=list)  # per face: (island key, [(u, v) per corner]) in metres
    joint: bool = False
    face_mats: list | None = None  # per-face role; None = ``mat`` everywhere

    @property
    def roles(self):
        return self.face_mats or [self.mat] * len(self.faces)

    @property
    def tris(self):
        return sum(len(f) - 2 for f in self.faces)


def basis(axis):
    """(e1, e2, e3) with e3 = axis and e1 x e2 = e3."""
    n = math.sqrt(sum(c * c for c in axis))
    w = tuple(c / n for c in axis)
    ref = (0.0, 0.0, 1.0) if abs(w[2]) < 0.9 else (1.0, 0.0, 0.0)
    u = (
        ref[1] * w[2] - ref[2] * w[1],
        ref[2] * w[0] - ref[0] * w[2],
        ref[0] * w[1] - ref[1] * w[0],
    )
    n = math.sqrt(sum(c * c for c in u))
    u = tuple(c / n for c in u)
    v = (w[1] * u[2] - w[2] * u[1], w[2] * u[0] - w[0] * u[2], w[0] * u[1] - w[1] * u[0])
    return u, v, w


def _lathe_runs(profile, cuts):
    """Group profile segments into UV islands: 'C' = unrolled strip, 'D' = flattened disc."""
    segs = list(zip(profile, profile[1:], strict=False))
    slant = [math.dist(a, b) for a, b in segs]
    big = [max(a[0], b[0]) for a, b in segs]
    kind = []
    for a, b in segs:
        pole = min(a[0], b[0]) == 0
        kind.append("P" if pole else "D" if abs(a[0] - b[0]) >= abs(a[1] - b[1]) else "C")

    def near(k):
        return [kind[j] for j in (k - 1, k + 1) if 0 <= j < len(kind)]

    raw = list(kind)
    for k in range(len(kind)):  # small steps stay in the strip, thin rims stay in the disc
        around = [raw[j] for j in (k - 1, k + 1) if 0 <= j < len(raw)]
        if raw[k] == "D" and around and set(around) == {"C"} and slant[k] < 0.45 * big[k]:
            kind[k] = "C"
    for k in range(len(kind)):
        if kind[k] == "C" and slant[k] < 0.32 * big[k] and {"D", "P"} & set(near(k)):
            kind[k] = "D"
    kind = ["D" if k == "P" else k for k in kind]
    runs = []
    for k, t in enumerate(kind):
        if runs and runs[-1][0] == t and k not in cuts:
            runs[-1][1].append(k)
        else:
            runs.append((t, [k]))
    return runs, slant


def _lathe_uvs(profile, seg, phase, cuts, seam):
    """``seam`` = facet index where strips are slit (keeps the slit off stencils)."""
    runs, slant = _lathe_runs(profile, cuts)
    out = []
    for key, (kind, ks) in enumerate(runs):
        rs = [profile[k][0] for k in (*ks, ks[-1] + 1)]
        run = [0.0]
        for k in ks:
            run.append(run[-1] + slant[k])
        if kind == "C":
            wide = [max(rs) if min(rs) > 0.75 * max(rs) else r for r in rs]

            def at(n, i, wide=wide, run=run):
                return ((i / seg - 0.5) * 2 * math.pi * wide[n], run[n])
        else:
            rad = [rs[0] + d for d in run] if rs[0] <= rs[-1] else [rs[-1] + run[-1] - d for d in run]

            def at(n, i, rad=rad):
                a = phase + 2 * math.pi * i / seg
                return (rad[n] * math.cos(a), rad[n] * math.sin(a))

        for n, k in enumerate(ks):
            for facet in range(seg):
                i = (facet - seam) % seg if kind == "C" else facet
                if profile[k][0] == 0:
                    out.append((key, [at(n, i), at(n + 1, i + 1), at(n + 1, i)]))
                elif profile[k + 1][0] == 0:
                    out.append((key, [at(n, i), at(n, i + 1), at(n + 1, i)]))
                else:
                    out.append((key, [at(n, i), at(n, i + 1), at(n + 1, i + 1), at(n + 1, i)]))
    return out


def lathe(profile, seg, axis=(0, 0, 1), origin=(0, 0, 0), smooth=True, phase=0.0, uv_cuts=(), uv_seam=0):
    """Revolve (r, h) points. r == 0 collapses to a pole; uv_cuts forces island breaks, uv_seam moves the slit."""
    e1, e2, e3 = basis(axis)
    verts, faces, soft, rings = [], [], set(), []
    for r, h in profile:
        ring = []
        for i in range(1 if r == 0 else seg):
            a = phase + 2 * math.pi * i / seg
            c, s = r * math.cos(a), r * math.sin(a)
            ring.append(len(verts))
            verts.append(tuple(origin[k] + c * e1[k] + s * e2[k] + h * e3[k] for k in range(3)))
        rings.append(ring)
    pairs = list(zip(rings, rings[1:], strict=False))
    for a, b in pairs:
        for i in range(seg):
            j = (i + 1) % seg
            if len(a) == 1:
                faces.append((a[0], b[j], b[i]))
            elif len(b) == 1:
                faces.append((a[i], a[j], b[0]))
            else:
                faces.append((a[i], a[j], b[j], b[i]))
            if smooth:
                soft.add(frozenset((a[i % len(a)], b[i % len(b)])))
    return verts, faces, soft, _lathe_uvs(profile, seg, phase, uv_cuts, uv_seam)


def bands(roles, seg):
    """Per-face roles for a lathe: one entry per profile segment."""
    return [r for r in roles for _ in range(seg)]


def arc(cx, cy, r, a0, a1, n):
    """n+1 points, degrees, counter-clockwise when a1 > a0."""
    return [
        (
            cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
            cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n)),
        )
        for i in range(n + 1)
    ]


def _inset(poly, c):
    n, out = len(poly), []
    for i in range(n):
        p0, p, p1 = poly[i - 1], poly[i], poly[(i + 1) % n]
        e0, e1 = (p[0] - p0[0], p[1] - p0[1]), (p1[0] - p[0], p1[1] - p[1])
        l0, l1 = math.hypot(*e0), math.hypot(*e1)
        n0, n1 = (-e0[1] / l0, e0[0] / l0), (-e1[1] / l1, e1[0] / l1)
        k = c / (1 + n0[0] * n1[0] + n0[1] * n1[1])
        out.append((p[0] + k * (n0[0] + n1[0]), p[1] + k * (n0[1] + n1[1])))
    return out


def _turn(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def cap_faces(poly):
    """Index faces filling a counter-clockwise outline: one n-gon if convex, else ear-clipped.

    Raises if a chamfer inset has crossed itself, which would otherwise render as black facets."""
    n = len(poly)
    if all(_turn(poly[i - 1], poly[i], poly[(i + 1) % n]) > 0 for i in range(n)):
        return [tuple(range(n))]
    left, out = list(range(n)), []
    while len(left) > 3:
        best = None
        for k in range(len(left)):
            i, j, m = left[k - 1], left[k], left[(k + 1) % len(left)]
            a, b, c = poly[i], poly[j], poly[m]
            if _turn(a, b, c) <= 1e-12:
                continue
            rest = (poly[q] for q in left if q not in (i, j, m))
            if any(min(_turn(a, b, p), _turn(b, c, p), _turn(c, a, p)) >= 0 for p in rest):
                continue
            side = max(math.dist(a, b), math.dist(b, c), math.dist(c, a))
            quality = _turn(a, b, c) / side**2
            if best is None or quality > best[0]:
                best = (quality, k, (i, j, m))
        if best is None:
            raise ValueError("outline self-intersects (chamfer wider than the section?)")
        out.append(best[2])
        del left[best[1]]
    return [*out, tuple(left)]


def plate(poly, h0, h1, plane="xz", c0=0.0, c1=0.0):
    """Extrude a 2D outline along the remaining axis, chamfering either end by c0/c1."""
    area = sum(
        a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1], strict=True)
    )
    if area < 0:
        poly = poly[::-1]
    layers = [(_inset(poly, c0), h0), (poly, h0 + c0)] if c0 else [(poly, h0)]
    layers += [(poly, h1 - c1), (_inset(poly, c1), h1)] if c1 else [(poly, h1)]
    put = {
        "xz": lambda a, b, h: (a, h, b),
        "yz": lambda a, b, h: (h, a, b),
        "xy": lambda a, b, h: (a, b, h),
    }[plane]
    n = len(poly)
    verts = [put(a, b, h) for pts, h in layers for a, b in pts]
    faces = [
        (k * n + i, k * n + (i + 1) % n, (k + 1) * n + (i + 1) % n, (k + 1) * n + i)
        for k in range(len(layers) - 1)
        for i in range(n)
    ]
    # UV: each cap keeps its chamfer attached (folded flat); the wall unrolls to one strip.
    run = [0.0]
    for a, b in zip(poly, poly[1:] + poly[:1], strict=True):
        run.append(run[-1] + math.dist(a, b))
    uvs = []
    for k in range(len(layers) - 1):
        c = c0 if c0 and k == 0 else c1 if c1 and k == len(layers) - 2 else 0.0
        if c:
            rim, top = _inset(poly, -0.4142 * c), _inset(poly, c)
            a, b, key = (top, rim, "cap0") if k == 0 and c0 else (rim, top, "cap1")
            uvs += [(key, [a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]]) for i in range(n)]
        else:
            d = layers[k + 1][1] - layers[k][1]
            uvs += [("wall", [(run[i], 0), (run[i + 1], 0), (run[i + 1], d), (run[i], d)]) for i in range(n)]
    last = (len(layers) - 1) * n
    for key, pts, shift, step in (("cap0", layers[0][0], 0, -1), ("cap1", layers[-1][0], last, 1)):
        for f in cap_faces(pts):
            faces.append(tuple(i + shift for i in f[::step]))
            uvs.append((key, [pts[i] for i in f[::step]]))
    return verts, faces, set(), uvs


def conformal_pad(r_in, r_out, phi0, half_w, z0, z1, corner, chamfer, inner_cols=2):
    """Closed curved pad hugging a Z cylinder (tanks have a rim bevel that shows its back)."""
    us = [0.0, 0.3 * corner, corner]
    dz = [corner, 0.3 * corner, 0.0]
    cols = [(-half_w + u, d) for u, d in zip(us, dz, strict=True)]
    span = half_w - corner
    cols += [(-span + 2 * span * i / inner_cols, 0.0) for i in range(1, inner_cols)]
    cols += [(half_w - u, d) for u, d in zip(us[::-1], dz[::-1], strict=True)]
    n = len(cols)

    def layer(r, c):
        k = (half_w - c) / half_w
        pts = [(u * k, z0 + d + c) for u, d in cols] + [(u * k, z1 - d - c) for u, d in cols[::-1]]
        return [
            (r * math.cos(phi0 + u / r_in), r * math.sin(phi0 + u / r_in), z) for u, z in pts
        ]

    verts = layer(r_in, 0.0) + layer(r_out - chamfer, 0.0) + layer(r_out, chamfer)
    m = 2 * n
    faces = [
        (k * m + i, k * m + (i + 1) % m, (k + 1) * m + (i + 1) % m, (k + 1) * m + i)
        for k in range(2)
        for i in range(m)
    ]
    top = 2 * m
    faces += [(top + i, top + i + 1, top + m - 2 - i, top + m - 1 - i) for i in range(n - 1)]
    faces += [(m - 1 - i, m - 2 - i, i + 1, i) for i in range(n - 1)]
    mid = [(u, z0 + d) for u, d in cols] + [(u, z1 - d) for u, d in cols[::-1]]
    k = (half_w - chamfer) / half_w
    face = [(u * k, z0 + d + chamfer) for u, d in cols] + [(u * k, z1 - d - chamfer) for u, d in cols[::-1]]
    fold = [_inset(mid, -0.4142 * chamfer - (r_out - chamfer - r_in)), _inset(mid, -0.4142 * chamfer), face]
    uvs = [
        ("front", [fold[k][i], fold[k][(i + 1) % m], fold[k + 1][(i + 1) % m], fold[k + 1][i]])
        for k in range(2)
        for i in range(m)
    ]
    uvs += [("front", [face[i], face[i + 1], face[m - 2 - i], face[m - 1 - i]]) for i in range(n - 1)]
    uvs += [("back", [mid[m - 1 - i], mid[m - 2 - i], mid[i + 1], mid[i]]) for i in range(n - 1)]
    return verts, faces, set(), uvs


def eye_ring(r_out, r_bore, half_w, seg=8):
    """Heim-joint race about local Y (bore wall omitted: the captive ball hides it)."""
    prof = [(r_bore, -half_w), (r_out, -half_w), (r_out, half_w), (r_bore, half_w)]
    return lathe(prof, seg, axis=(0, 1, 0))
