"""Bare 34 mm telescoping upper tube, 19 mm titanium piston and compact ankle yoke."""

from __future__ import annotations

import kinematics as K
from meshkit import Part, arc, bands, lathe, plate


def upper_tube():
    """Local frame: origin at hinge A, +Z strictly along the leg toward the ankle."""
    g = "UpperTube"
    head = [*arc(0, 0, 0.0140, 180, 360, 6), (0.0125, 0.0265), (-0.0125, 0.0265)]
    e, r = K.TUBE_END, K.TUBE_R
    prof = [
        (0.0130, K.TUBE_START),
        (r, 0.0275),
        (r + 0.0009, 0.0289),  # weld bead: tongue socket to tube
        (r, 0.0303),
        (r, 0.0620),
        (K.TUBE_STEP_R, 0.0636),
        (K.TUBE_STEP_R, 0.0740),
        (r, 0.0756),
        (r, e - 0.0085),
        (0.0145, e),
        (0.0106, e),
    ]
    # Light machined accent only on the step chamfers and the wiper lip.
    roles = ["clevis_head", "gland", "gland", "tube", "accent", "gland", "accent", "tube", "accent", "accent"]
    n0, n1 = K.NUT_SPAN
    nut = [(0.0165, n0), (K.NUT_R, n0 + 0.0025), (K.NUT_R, n1 - 0.0025), (0.0165, n1)]
    return [
        Part("ClevisHead", g, "clevis_head", *plate(head, -0.0125, 0.0125, c0=0.0015, c1=0.0015)),
        Part("Barrel", g, "tube", *lathe(prof, 14, uv_seam=4), face_mats=bands(roles, 14)),
        Part("GlandNut", g, "gland", *lathe(nut, 6, smooth=False)),
    ]


def inner_piston():
    """Local frame: origin at ankle P, +Z continues along the leg (rod runs toward -Z)."""
    g = "InnerPiston"
    rod = [(0, -K.PISTON_LEN), (K.PISTON_R, -K.PISTON_LEN), (K.PISTON_R, -0.0470)]
    # Fork seen face-on (Y, Z): centre block, two outboard slots for the brace eyes, ears.
    floor = -K.S_Q + 0.0125
    half = [
        (0.0120, -0.0500),
        (0.0155, -0.0460),
        (0.0155, floor),
        (0.0342, floor),
        (0.0342, -0.0350),
        (0.0382, -0.0350),
        (0.0382, -0.0150),  # keeps a 3.9 mm neck beside the slot corner
        (0.0350, -0.0118),
    ]
    fork = half + [(-y, z) for y, z in half[::-1]]
    out = [
        Part("PistonRod", g, "rod", *lathe(rod, 14)),
        Part("AnkleFork", g, "fork", *plate(fork, -0.0100, 0.0100, plane="yz", c1=0.0013)),
    ]
    cheek = [(-0.0082, -0.0155), *arc(0, 0, 0.0105, 180, 0, 5), (0.0082, -0.0155)]
    out.append(Part("Cheek_L", g, "fork", *plate(cheek, 0.0112, 0.0150, c1=0.0012)))
    out.append(Part("Cheek_R", g, "fork", *plate(cheek, -0.0150, -0.0112, c0=0.0012)))
    for s in (1, -1):
        ax = (0, s, 0)
        trunnion = [(0.0038, 0.0050), (0.0060, 0.0148), (0.0060, 0.0174), (0, 0.0174)]
        out.append(Part(f"Trunnion_{s}", g, "pin", *lathe(trunnion, 6, ax, smooth=False), joint=True))
        c, y = (0, 0, -K.S_Q), K.Y_Q
        stub = [(0.0036, 0.0150), (0.0055, y - 0.0020), (0.0055, y + 0.0020), (0.0036, 0.0347)]
        out.append(Part(f"EarBall_{s}", g, "seat", *lathe(stub, 8, ax, c), joint=True))
        cap = [(0.0066, 0.0378), (0.0066, 0.0408), (0, 0.0408)]
        out.append(Part(f"EarPinHead_{s}", g, "pin", *lathe(cap, 6, ax, c, smooth=False), joint=True))
    return out


def parts():
    return upper_tube() + inner_piston()
