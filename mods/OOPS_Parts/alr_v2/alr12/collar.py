"""ALR-12 collar CAD: Slim Flange ring, Compact Rimless saddles, lower lugs + hose bracket, upper wall clevis."""

from __future__ import annotations

import math

import bpy
from mathutils import Matrix, Vector

import cad
import kinematics as K


def slim_flange() -> bpy.types.Mesh:
    """Full wrap-collar: U-channel band with flanges, recessed pockets, ribs and a 2-bolt split seam."""
    p = cad.Part("Frame_SlimFlange", 0.52)
    r0, rw, rf, z0, z1 = K.COLLAR_SKIN_R, K.COLLAR_WEB_R, K.COLLAR_FLANGE_R, K.COLLAR_Z0, K.COLLAR_Z1
    p.lathe([
        (r0, z1), (rf - 0.003, z1), (rf, z1 - 0.003), (rf, z1 - 0.014), (rw, z1 - 0.019, "recess"),
        (rw, z0 + 0.019), (rf, z0 + 0.014), (rf, z0), (r0, z0), (r0, -0.012, "mech"), (K.COLLAR_BORE_R, -0.012, "mech"),
        (K.COLLAR_BORE_R, 0.008),
    ], K.COLLAR_SEGS, "shell", arcs=4, cuts={8: 0.25})
    for k in range(30):
        az = 12.0 * k
        if abs((az - K.SEAM_AZ + 180) % 360 - 180) >= 7:
            p.rib((rw - 0.004, rf - 0.003), 0.0055, (z0 + 0.012, z1 - 0.012), "shell", Matrix.Rotation(math.radians(az), 4, "Z"))
    seam = Matrix.Rotation(math.radians(K.SEAM_AZ), 4, "Z")
    for s in (1.0, -1.0):
        p.box((rw - 0.004, 0.690), (s * 0.002, s * 0.019), (z0 + 0.004, z1 - 0.004), "mech", seam, open_root=True)
        for z in (-0.008, 0.055):
            p.bolt(tuple(seam @ Vector((0.676, s * 0.019, z))), tuple(seam.to_3x3() @ Vector((0.0, s, 0.0))), 0.0095, 0.008)
    return p.mesh()


def compact_saddle() -> bpy.types.Mesh:
    """Discrete bolted saddle under one leg azimuth (Compact Rimless frame)."""
    p = cad.Part("CompactRimless_Pad", 0.6)
    h, r0, z0, z1 = K.SADDLE_HALF_DEG, K.COLLAR_SKIN_R, K.COLLAR_Z0 + 0.006, K.COLLAR_Z1
    p.sector((r0, 0.641), (z0, z1), (-h, h), 6, "recess")
    for a, b in ((z1 - 0.019, z1 - 0.001), (z0 + 0.001, z0 + 0.019)):
        p.sector((r0 + 0.003, 0.657), (a, b), (-h + 0.3, h - 0.3), 6, "shell", 0.0025)
    for az in (-h + 1.1, 0.0, h - 1.1):
        p.rib((0.637, 0.654), 0.008, (z0 + 0.012, z1 - 0.012), "shell", Matrix.Rotation(math.radians(az), 4, "Z"))
    for az in (-11.5, -5.0, 3.5):
        for z in (0.004, 0.047):
            a = math.radians(az)
            p.bolt((0.641 * math.cos(a), 0.641 * math.sin(a), z), (math.cos(a), math.sin(a), 0.0), 0.0085, 0.008)
    return p.mesh()


def lower_lugs() -> bpy.types.Mesh:
    """Twin wishbone clevises plus the hose bulkhead bracket; all under the leg root, valid on either frame."""
    p = cad.Part("CollarLugs")
    x, y_l, z = K.LUG_POS
    for s in (1.0, -1.0):
        az = s * K.LUG_DEG
        p.sector((0.636, K.LUG_BLOCK_R1), (z - 0.031, z + 0.031), (az - K.LUG_BLOCK_HALF_DEG, az + K.LUG_BLOCK_HALF_DEG), 1, "mech", 0.003)
        for e in (1.0, -1.0):
            y0, y1 = s * y_l + e * K.CLEVIS_GAP, s * y_l + e * (K.CLEVIS_GAP + K.CLEVIS_T)
            r = K.LUG_EAR_R - 0.001
            p.prism(cad.rounded_lug(x, r, x - K.LUG_EAR_IN + 0.002, r, z), y0, y1, "mech", open_root=True)
        g = K.CLEVIS_GAP + K.CLEVIS_T
        p.pin(0.008, s * y_l - g, s * y_l + g, x, z)
    hx, hy, hz = K.HOSE_COLLAR
    y0, y1 = K.HOSE_BRACKET_Y
    p.prism(cad.rounded_lug(hx, 0.0145, 0.652, 0.0175, hz - 0.002), y0, y1, "mech", open_root=True)
    m = Matrix.Translation((hx, 0.0, hz)) @ cad.AXIS_Y
    seat = hy - K.BANJO_HALF - 0.0005
    p.lathe([(0.006, seat), (0.006, y0 + 0.002)], 6, "pin", m, dens=0.5)
    p.head(0.0095, seat, -1.0, 0.005, 6, m)
    return p.mesh()


def upper_clevis() -> bpy.types.Mesh:
    """Curved 2x2-bolt wall plate with tapered trapezoidal gusset ears. No hose hardware."""
    p = cad.Part("UpperClevis")
    half = math.degrees(math.asin(K.PLATE_HALF_W / K.PLATE_R1))
    p.sector((K.PLATE_R0, K.PLATE_R1), (K.HINGE_Z - K.PLATE_HALF_H, K.HINGE_Z + K.PLATE_HALF_H), (-half, half), 3, "shell", 0.0035)
    for s in (1.0, -1.0):
        p.prism(cad.rounded_lug(K.HINGE_R, K.EAR_TIP_R, 0.632, K.EAR_ROOT_HALF_H, K.HINGE_Z, 5), s * K.EAR_Y0, s * K.EAR_Y1, "mech", open_root=True)
        for v in (1.0, -1.0):
            a = math.asin(0.072 / K.PLATE_R1)
            n = (math.cos(a), s * math.sin(a), 0.0)
            r = K.PLATE_R1 - 0.001
            p.bolt((r * n[0], r * n[1], K.HINGE_Z + v * 0.074), n, 0.0125, 0.010)
    return p.mesh()
