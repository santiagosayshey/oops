"""Rimless bottom-edge lugs: one main hinge lug + two flanking V-brace lugs per leg.

There is no ring: each lug is an isolated conformal pad. All metal stays at Z > 0.
"""

from __future__ import annotations

import math

import kinematics as K
from meshkit import Part, arc, conformal_pad, lathe, plate

SEAT_GAP = 0.0005  # bond line: positive, so the pad never intersects or z-fights the hull
PAD_IN = K.R_TANK + SEAT_GAP
PAD_OUT = K.R_TANK + 0.006
PAD_Z0 = 0.003
# Stowed and deployed, the brace always leans toward the main leg, so the inboard cheek
# stands further from the eye than the outboard one.
CHEEK_IN = (0.0130, 0.0180)
CHEEK_OUT = (0.0100, 0.0150)


def _bolt(phi, z, r):
    d = (math.cos(phi), math.sin(phi), 0.0)
    top = PAD_OUT + 0.0040  # hex head with a conical driver socket
    prof = [(r, PAD_OUT - 0.0008), (r, top), (r * 0.58, top), (0, PAD_OUT + 0.0014)]
    return lathe(prof, 6, axis=d, origin=(0, 0, z), smooth=False)


def _head(side, y_face, r, origin, circlip=False):
    """Outboard pin head whose inner end is buried 0.4 mm in the ear."""
    prof = [(r, y_face - 0.0004), (r, y_face + 0.0018), (r * 0.8, y_face + 0.0028)]
    if circlip:
        prof = [(r, y_face - 0.0004), (r, y_face + 0.0008), (r * 0.86, y_face + 0.0015)]
        prof += [(r, y_face + 0.0022), (r * 0.8, y_face + 0.0038)]
    return lathe([*prof, (0, prof[-1][1])], 8, axis=(0, side, 0), origin=origin)


def parts():
    out = []

    def put(name, mat, mesh, joint=False):
        out.append(Part(name, "Lugs", mat, *mesh, joint=joint))

    ax, _, az = K.A
    # --- main hinge lug ---
    pad = conformal_pad(PAD_IN, PAD_OUT, 0.0, 0.037, PAD_Z0, 0.064, 0.009, 0.0015)
    put("MainPad", "pad", pad)
    x0 = K.R_TANK + 0.0035
    ear = [(x0, 0.0058), *arc(ax, az, 0.017, -90, 66, 5), (x0, 0.052)]
    put("MainEar_L", "clevis_lug", plate(ear, 0.016, 0.022, c1=0.0015))
    put("MainEar_R", "clevis_lug", plate(ear, -0.022, -0.016, c0=0.0015))
    xw = x0 - 0.0008  # not flush with the ear roots
    web = [(xw, 0.0085), (x0 + 0.008, 0.011), (x0 + 0.008, 0.038), (xw, 0.047)]
    put("MainWeb", "clevis_lug", plate(web, -0.0165, 0.0165))
    for s in (1, -1):
        tri = [(x0, s * 0.0215), (x0 + 0.016, s * 0.0215), (x0, s * 0.0335)]
        put(f"Gusset_{s}", "clevis_lug", plate(tri, 0.0300, 0.0360, plane="xy"))
        for z in (0.0155, 0.0515):
            put(f"MainBolt_{s}_{z}", "bolt", _bolt(s * 0.0300 / K.R_TANK, z, 0.0044))
        put(f"MainPinHead_{s}", "pin", _head(s, 0.022, 0.0100, K.A, True), True)
    pin = [(0.0062, -0.0165), (0.0062, 0.0165)]
    put("MainPin", "pin", lathe(pin, 10, (0, 1, 0), K.A), True)
    # --- flanking brace lugs (local y runs outboard, i.e. along s) ---
    for s in (1, -1):
        phi, yb = s * math.radians(K.PHI_B_DEG), K.B_Y
        b = (K.B_X, s * yb, K.Z_B)
        pad = conformal_pad(PAD_IN, PAD_OUT, phi, 0.0285, PAD_Z0, 0.049, 0.008, 0.0015)
        put(f"BracePad_{s}", "pad", pad)
        for tag, near, far in (("In", yb - CHEEK_IN[0], yb - CHEEK_IN[1]), ("Out", yb + CHEEK_OUT[0], yb + CHEEK_OUT[1])):
            xe = math.sqrt((K.R_TANK + 0.002) ** 2 - min(near, far) ** 2)
            ear = [(xe, 0.0078), *arc(b[0], b[2], 0.011, -90, 60, 4), (xe, 0.040)]
            y0, y1 = sorted((s * near, s * far))
            chamfer = {"c1": 0.0012} if s * far == y1 else {"c0": 0.0012}
            put(f"BraceEar{tag}_{s}", "clevis_lug", plate(ear, y0, y1, **chamfer))
        ys = (yb - CHEEK_IN[0] - 0.0005, yb + CHEEK_OUT[0] + 0.0005)
        inner = [(math.sqrt((K.R_TANK + 0.0035) ** 2 - y * y), s * y) for y in ys]
        web = [inner[0], (0.3055, s * ys[0]), (0.3055, s * ys[1]), inner[1]]
        put(f"BraceWeb_{s}", "clevis_lug", plate(web, 0.0105, 0.031, plane="xy"))
        for k in (1, -1):
            put(f"BraceBolt_{s}_{k}", "bolt", _bolt(phi + k * 0.0235 / K.R_TANK, 0.026, 0.0038))
        put(f"BracePinHeadIn_{s}", "pin", _head(-s, CHEEK_IN[1], 0.0070, b), True)
        put(f"BracePinHeadOut_{s}", "pin", _head(s, CHEEK_OUT[1], 0.0070, b), True)
        ball = [(0.0036, -0.0135), (0.0055, -0.0020), (0.0055, 0.0020), (0.0036, 0.0105)]
        put(f"BraceBall_{s}", "seat", lathe(ball, 8, (0, s, 0), b), True)
    return out
