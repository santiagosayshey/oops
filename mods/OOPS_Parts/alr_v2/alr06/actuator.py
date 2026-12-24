"""Twin telescoping V-brace struts (16 mm sleeve / 10.5 mm rod) with Heim rod-end eyes."""

from __future__ import annotations

import kinematics as K
from meshkit import Part, bands, eye_ring, lathe

BORE = 0.0059
_C0, _C1 = K.SLEEVE_COLLAR_SPAN
SLEEVE_PROFILE = [
    (0.0046, 0.0070),
    (0.0046, 0.0145),
    (K.SLEEVE_R, K.SLEEVE_SHOULDER),
    (K.SLEEVE_R, _C0),
    (K.SLEEVE_COLLAR_R, _C0 + 0.0020),
    (K.SLEEVE_COLLAR_R, _C1 - 0.0020),
    (0.0086, _C1),
    (0.0060, _C1),
]

SLEEVE_ROLES = ["heim", "sleeve", "sleeve", "accent", "gland", "accent", "gland"]


def _sleeve(tag):
    """Origin at lug pin B, +Z toward the ankle ear."""
    g = "BraceSleeve_" + tag
    return [
        Part("SleeveEye", g, "heim", *eye_ring(K.EYE_R, BORE, K.EYE_HALF_W, 10)),
        Part("Sleeve", g, "sleeve", *lathe(SLEEVE_PROFILE, 12), face_mats=bands(SLEEVE_ROLES, 12)),
    ]


def _rod(tag):
    """Origin at ankle-ear pin Q, same axes as the sleeve (rod runs toward -Z)."""
    g = "BraceRod_" + tag
    ln = K.BRACE_ROD_LEN
    prof = [(0, -ln), (K.BRACE_ROD_R, -ln), (K.BRACE_ROD_R, -0.0070)]
    nut = [(0.0050, -0.0250), (0.0080, -0.0250), (0.0080, -0.0180), (0.0050, -0.0180)]
    return [
        Part("RodEye", g, "heim", *eye_ring(K.EYE_R, BORE, K.EYE_HALF_W, 10)),
        Part("Rod", g, "rod", *lathe(prof, 10)),
        Part("JamNut", g, "gland", *lathe(nut, 6, smooth=False)),
    ]


def parts():
    return [p for tag in ("L", "R") for p in _sleeve(tag) + _rod(tag)]
