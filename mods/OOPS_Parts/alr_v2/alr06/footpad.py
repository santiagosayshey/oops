"""104 mm spun Phoenix micro-dish. The same rigid mesh is used stowed and deployed."""

from __future__ import annotations

import math

import kinematics as K
from meshkit import Part, lathe, plate

RIBS = 8


def parts():
    """Origin at ankle ball centre, +Z = dish-top normal, contact sole at -PAD_DROP."""
    g = "AnkleGimbal"
    under, rim = -0.0280, K.PAD_RIM_Z
    dish = [
        (0.0440, under),
        (0.0495, -0.0252),
        (K.PAD_R, -0.0208),
        (0.0517, rim - 0.0008),
        (0.0504, rim),
        (0.0484, rim - 0.0007),
        (0.0405, -0.0242),
        (0.0115, -0.0262),
        (0.0105, -0.0205),
        (0.0062, -0.0178),
    ]
    sole = [(0.0455, under + 0.0003), (0.0446, -K.PAD_DROP), (0, -K.PAD_DROP)]
    ball = [(0.0060, -0.0182), (0.0054, -0.0073)]
    ball += [
        (K.BALL_R * math.cos(math.radians(a)), K.BALL_R * math.sin(math.radians(a)))
        for a in (0, 38, 66)
    ]
    out = [
        Part("Dish", g, "dish", *lathe(dish, 24, uv_cuts=(2,))),
        Part("Sole", g, "sole", *lathe(sole, 24, phase=math.radians(7.5))),
        Part("BallNeck", g, "ball", *lathe([*ball, (0, K.BALL_R)], 10)),
    ]
    prof = [(0.0095, -0.0268), (0.0095, -0.0212), (0.0480, -0.0203), (0.0410, -0.0250)]
    # One tent-shaped UV island per rib (side, crest, side); buried edges go to low-density scraps.
    (x0, z0), (x1, z1) = prof[1], prof[2]
    ln = math.hypot(x1 - x0, z1 - z0)
    ux, uz = (x1 - x0) / ln, (z1 - z0) / ln

    def tent(face, verts, old):
        pts = [verts[k] for k in face]
        along = [(x - x0) * ux + (z - z0) * uz for x, _, z in pts]
        below = [(x - x0) * uz - (z - z0) * ux for x, _, z in pts]
        flat = len({round(y, 6) for _, y, _ in pts}) == 1
        if not flat and max(below) > 1e-6:
            return ("buried", old[1])
        return ("tent", [(a, y + (b if y > 0 else -b)) for a, b, (_, y, _) in zip(along, below, pts, strict=True)])

    for i in range(RIBS):
        a = 2 * math.pi * (i + 0.5) / RIBS
        verts, faces, soft, uvs = plate(prof, -0.0012, 0.0012)
        uvs = [tent(f, verts, old) for f, old in zip(faces, uvs, strict=True)]
        c, s = math.cos(a), math.sin(a)
        verts = [(x * c - y * s, x * s + y * c, z) for x, y, z in verts]
        out.append(Part(f"Rib_{i}", g, "dish", verts, faces, soft, uvs))
    return out
