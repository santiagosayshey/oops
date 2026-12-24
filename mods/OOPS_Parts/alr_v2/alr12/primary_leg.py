"""ALR-12 primary leg CAD: shock barrel + clamp, sliding titanium shaft, 5-pleat dust boot."""

from __future__ import annotations

import math

import bpy
from mathutils import Matrix

import cad
import kinematics as K


def upper_tube() -> bpy.types.Mesh:
    """Barrel, hinge tongue, pin, mid-band, wishbone clamp and hose port. Origin on the hinge pin, +Z to the foot."""
    p = cad.Part("UpperTube")
    r, w0 = K.BARREL_R, K.BARREL_W0
    nose = [(K.TONGUE_R * math.cos(a), K.TONGUE_R * math.sin(a)) for a in (math.pi + math.pi * i / 6 for i in range(7))]
    p.prism([(-K.TONGUE_R, w0 + 0.006)] + nose[1:-1] + [(K.TONGUE_R, w0 + 0.006)], -K.TONGUE_HALF_Y, K.TONGUE_HALF_Y, "mech", open_root=True)
    g = K.EAR_Y1 + 0.0025
    p.lathe([(K.PIN_R, -g), (K.PIN_R, g)], 8, "pin", cad.AXIS_Y, dens=0.6)
    for s in (1.0, -1.0):
        p.head(0.022, s * g, s, 0.006, 10, cad.AXIS_Y)
    # Tubular shock body: head cap, stencilled mid-band (own dense island), gland and wiper ring.
    p.lathe([
        (0.022, w0, "mech"), (r - 0.010, w0, "mech"), (r, w0 + 0.011, "mech"), (r, 0.1475), (r, K.BAND_W0, "band"), (r, K.BAND_W1),
        (r, 0.894, "mech"), (K.BARREL_GLAND_R, 0.900, "mech"), (K.BARREL_GLAND_R, 0.927, "steel"), (0.0605, 0.930, "steel"),
        (0.0605, 0.950, "steel"), (0.049, 0.951, "steel"),      # mouth and bore are sealed inside the dust boot
    ], 16, "barrel", cuts={0: 0.7, 1: 1.15, 4: 1.9, 5: 1.15})
    # Split clamp ring with twin side clevis bosses and a pinch joint on the underside.
    c0, c1, c = K.CLAMP_W - K.CLAMP_HALF_W, K.CLAMP_W + K.CLAMP_HALF_W, K.CLAMP_R
    p.lathe([(0.050, c0), (c, c0), (c, c1), (0.050, c1)], 16, "mech")
    for s in (1.0, -1.0):
        p.box((0.056, 0.081), (s * 0.0025, s * 0.012), (K.CLAMP_W - 0.021, K.CLAMP_W + 0.021), "mech", open_root=True)
        p.bolt((0.071, s * 0.012, K.CLAMP_W), (0.0, s, 0.0), 0.0065, 0.0035)
        e = K.CLAMP_EAR_HALF
        inner, outer = K.CLAMP_EYE_Y - K.CLEVIS_GAP, K.CLAMP_EYE_Y + K.CLEVIS_GAP
        lug = [(-e, K.CLAMP_W + 0.043)] + [(e * math.cos(a), K.CLAMP_W + e * math.sin(a)) for a in (math.pi + math.pi * i / 4 for i in range(5))]
        lug += [(e, K.CLAMP_W + 0.043)]
        p.prism(lug, s * 0.052, s * inner, "mech", caps=(s < 0, s > 0))
        p.prism(lug, s * outer, s * (outer + K.CLEVIS_T), "mech")
        p.box((-e + 0.001, e - 0.001), (s * (inner - 0.004), s * (outer + 0.004)), (K.CLAMP_W + 0.031, K.CLAMP_W + 0.042), "mech", caps=(False, False))
        end, m = outer + K.CLEVIS_T, Matrix.Translation((0, 0, K.CLAMP_W)) @ cad.AXIS_Y
        p.lathe([(0.008, s * 0.080), (0.008, s * (outer + 0.002))], 6, "pin", m, dens=0.6)
        p.head(0.0135, s * (end + 0.0005), s, 0.0055, 8, m)
    # Rear-flank hose port: welded boss, banjo bolt.
    hx, hy, hw = K.HOSE_PORT
    m = Matrix.Translation((hx, 0.0, hw)) @ cad.AXIS_Y
    lo, hi = hy - K.BANJO_HALF - 0.0005, hy + K.BANJO_HALF + 0.0005
    p.lathe([(0.0150, K.BARREL_R - 0.004), (0.0130, lo), (0.0, lo)], 8, "mech", m)
    p.lathe([(0.006, lo), (0.006, hi)], 6, "pin", m, dens=0.4)
    p.head(0.0095, hi, 1.0, 0.004, 6, m)
    return p.mesh()


def inner_piston() -> bpy.types.Mesh:
    """Sliding shaft + captive ankle ball. Origin on the ball centre, +Z along the leg (shaft runs to -Z)."""
    p = cad.Part("InnerPiston")
    r, n = K.SHAFT_R, K.SHAFT_LEN
    a0, a1, ar = K.ANKLE_RING_W0, K.ANKLE_RING_W1, K.ANKLE_RING_R
    seen = K.BARREL_W1 - 0.06 - K.LEG_LEN_DEPLOYED        # everything above this never leaves the barrel
    p.lathe([(r, -n), (r, seen), (r, a0, "steel"), (ar, a0 + 0.001, "steel"), (ar, a1 - 0.001, "steel"), (r, a1), (r, -0.018)],
            12, "titanium", cuts={0: 0.08, 1: 0.9})
    ball = [(K.BALL_R * math.sin(a), -K.BALL_R * math.cos(a)) for a in map(math.radians, (50, 75, 100, 125, 152))]
    p.lathe(ball, 14, "titanium", one_strip=True)
    return p.mesh()


def dust_boot() -> bpy.types.Mesh:
    """Unit-length 5-pleat bellows; object Z scale = boot length. Soft rubber: fully smooth, no split edges."""
    p = cad.Part("DustBoot", 0.8)
    o, i, n = K.BOOT_R_OUT - 0.0005, K.BOOT_R_IN, K.BOOT_PLEATS
    prof: list[tuple] = [(0.053, 0.0)]
    for k in range(n):
        prof += [(0.94 * o, (k + 0.27) / n), (o, (k + 0.5) / n), (0.94 * o, (k + 0.73) / n), (i if k < n - 1 else 0.034, (k + 1) / n)]
    p.lathe(prof, 12, "rubber", one_strip=True)
    # Unit-length source: shrink V to the deployed length so texels stay square in the hero pose.
    uv = p.bm.loops.layers.uv["UVMap"]
    loops = [lp for f in p.bm.faces for lp in f.loops]
    base = min(lp[uv].uv.y for lp in loops)
    for lp in loops:
        lp[uv].uv.y = base + (lp[uv].uv.y - base) * (K.BOOT_LEN_DEPLOYED * 1.35)
    return p.mesh(soft=True)


def boot_cuff() -> bpy.types.Mesh:
    """Lower wiper cuff that rides the shaft with the boot end."""
    p = cad.Part("BootCuff")
    n, inner = K.CUFF_LEN, K.SHAFT_R + 0.0025
    p.lathe([(K.CUFF_R, -0.003), (K.CUFF_R, n - 0.001), (inner, n)], 14, "steel")
    return p.mesh()
