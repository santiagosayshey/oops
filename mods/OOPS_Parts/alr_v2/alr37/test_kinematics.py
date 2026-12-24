"""Offline kinematic / clearance checks for ALR-37. Run: .venv/bin/python <this file>"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kinematics as K  # noqa: E402
import mu_audit  # noqa: E402

FAILS = []
COUNT = [0]


def check(ok, msg):
    COUNT[0] += 1
    if not ok:
        FAILS.append(msg)


# required minimum gap (m) for each analytic pair over the whole sweep
LIMITS = {
    "beam_tank": 0.010, "beam_collar": 0.010, "pusher_beam": 0.010, "pusher_tank": 0.010, "pusher_sill": 0.030,
    "pad_tank": 0.010, "pad_collar": 0.015, "shoe_beam": 0.012, "ears_beam": 0.010, "tongue_shoe": 0.010,
    "pad_pusher": 0.010, "pad_engine": 0.050, "beam_engine": 0.050,
}


def main():
    sweep = [i / 100.0 for i in range(101)]
    worst = {k: (1e9, 0.0) for k in LIMITS}
    prev = None
    worst3 = (1e9, 0.0)
    z_dip = 1e9
    max_step = 0.0
    for t in sweep:
        for k, v in K.clearances(t).items():
            if v < worst[k][0]:
                worst[k] = (v, t)
            check(v >= LIMITS[k], f"{k} = {v * 1000:.1f} mm at {t:.0%}")
        g3 = K.pad_hull_gap_3d(t)
        if g3 < worst3[0]:
            worst3 = (g3, t)
        check(g3 >= 0.010, f"3D pad width vs hull = {g3 * 1000:.1f} mm at {t:.0%}")
        m = K.stage_margins(t)
        check(min(m["mid_overlap"], m["rod_overlap"]) >= 0.120, f"stage overlap {m} at {t:.0%}")
        check(min(m["mid_bottom"], m["rod_bottom"]) >= 0.010, f"bottom-out {m} at {t:.0%}")
        check(min(m["mid_gland_to_barrel"], m["eye_to_mid"]) >= 0.002, f"gland {m} at {t:.0%}")
        p = K.solve_pose(t)
        # no inversion: the lower pin stays below the trunnion and outboard of it
        check(p["lower_pin"][1] < K.P_UPPER[1] - 1.0, f"pusher inverted at {t:.0%}")
        check(p["lower_pin"][0] > K.P_UPPER[0] + 0.1, f"pusher over centre at {t:.0%}")
        check(51.9 <= p["bend"] <= 90.0 + 1e-9, f"ankle bend {p['bend']:.1f} at {t:.0%}")
        check(p["Footpad"][:2] == p["ankle"], "shoe origin off the ankle pin")
        z_dip = min(z_dip, min(K.xf(p["Footpad"], q)[1] for q in K.SHOE_SECTION))
        check(abs(K.xf(p["Pusher_Rod"], (0.0, K.ROD_LEN))[0] - p["lower_pin"][0]) < 1e-9, "rod eye off pin")
        if prev:
            check(p["Footpad"][2] >= prev["Footpad"][2] - 1e-9, f"pad rotation reverses at {t:.0%}")
        if t >= K.T_LEVEL:
            check(abs(p["Footpad"][2]) < 1e-9, f"pad not level at {t:.0%}")
        if prev:
            check(p["pusher_len"] > prev["pusher_len"], f"pusher stroke not monotonic at {t:.0%}")
            check(p["theta"] > prev["theta"], f"leg angle not monotonic at {t:.0%}")
            max_step = max(max_step, abs(p["Footpad"][2] - prev["Footpad"][2]))
        prev = p
    check(max_step < 1.5, f"pad angle jumps {max_step:.1f} deg per 1%")

    for k, v in K.lateral_gaps().items():
        check(v >= 0.002, f"lateral {k} = {v * 1000:.1f} mm")
    for fam, vals in K.stack_planes().items():
        s = sorted(vals)
        gap = min(b - a for a, b in zip(s, s[1:]))
        check(gap >= 0.002, f"near-coplanar planes in {fam}: {gap * 1000:.2f} mm")

    # stowed envelope
    st, dp = K.solve_pose(0.0), K.solve_pose(1.0)
    sole = K.xf(st["Footpad"], (0.0, -K.H_ANKLE))[0]
    toe = K.xf(st["Footpad"], (K.PAD_LEN / 2, -K.H_ANKLE))
    spine = K.HINGE[0] + K.X_OUT
    a0 = math.radians(st["Footpad"][2])
    check(abs(st["theta"]) < 1e-9, "stowed leg not vertical")
    check(-math.sin(a0) > 0.999999, "stowed sole does not face +r")
    check(abs(toe[0] - sole) < 1e-9 and toe[1] > st["ankle"][1] + 0.53, "stowed shoe is not vertical, toe up")
    check(sole <= 2.52, f"stowed sole radius {sole:.3f}")
    check(16.0 <= K.lip_angle() <= 20.0, f"ski-lip angle {K.lip_angle():.1f}")
    check(K.z_min_hardware(0.0) >= 0.0, f"stow overhang {K.z_min_hardware(0.0):.3f}")
    check(K.R_POCKET_FLOOR < K.P_UPPER[0] - K.LUG_R and K.P_UPPER[0] + K.LUG_R < K.R, "trunnion not recessed")
    check(K.HINGE[1] + K.S_ATTACH < K.P_UPPER[1], "stow inversion rule")

    # deployed
    ratio = K.L_DEPLOYED / K.L_STOWED
    check(2.30 <= ratio <= 2.55, f"stroke ratio {ratio:.3f}")
    check(-1.95 <= K.z_ground() <= -1.85, f"ground {K.z_ground():.3f}")
    check(0.280 <= K.nozzle_ground_clearance() <= 0.340, "nozzle clearance")
    sill = K.clearances(1.0)["pusher_sill"]
    check(sill >= 0.030, f"deployed barrel to lower pocket sill {sill * 1000:.1f} mm")
    check(1.05 <= K.PAD_LEN <= 1.12 and 0.56 <= K.PAD_WID <= 0.62, "shoe size")
    sole_n = (-math.sin(math.radians(dp["Footpad"][2])), -math.cos(math.radians(dp["Footpad"][2])))
    check(abs(sole_n[0]) < 1e-9 and sole_n[1] < -0.999999, "deployed sole normal is not -Z")

    # shared legs
    check(len(K.AZIMUTHS) == 8 and len(set(K.AZIMUTHS)) == 8, "need exactly 8 roots")
    for n, az in K.LEG_LAYOUTS.items():
        check(len(az) == n and set(az) <= set(K.AZIMUTHS), f"{n}x layout not in the 8 roots")
    check(set().union(*K.LEG_LAYOUTS.values()) == set(K.AZIMUTHS), "unused leg root")
    # neighbouring deployed pads in 6x
    pitch = 2.0 * dp["ankle"][0] * math.sin(math.radians(30.0))
    check(pitch - math.hypot(K.PAD_LEN, K.PAD_WID) > 0.05, "6x pads collide")

    # engines
    for name, m in K.ENGINE_MOUNTS.items():
        check(len(m["nodes"]) == int(name[0]), f"{name} node count")
        for bell in m["bells"]:
            gap, edge = K.mount_metrics(name, bell)
            check(gap >= 0.020, f"{name} {bell} gap {gap:.3f}")
            check(edge <= K.R + 1e-9, f"{name} {bell} edge {edge:.3f}")      # bells hang below the rim
        rho = {"1x": 0.0, "3x": 0.960, "4x": 1.060, "5x": 1.240, "7x": 1.240}[name]
        check(all(min(abs(math.hypot(*n) - rho), math.hypot(*n)) < 1e-9 for n in m["nodes"]), f"{name} cluster radius")
        for k, v in K.bay_clearances(name).items():
            check(v >= 0.002, f"{name} {k} = {v * 1000:.1f} mm")
    for name in ("5x", "7x"):
        check(K.mount_metrics(name, 1.214)[0] >= 0.025, f"{name} Vector bells touch")
    for name, cup in K.CUP.items():
        lip = min(z for _, z in cup)
        check(0.050 <= cup[0][1] - lip <= 0.070 and lip == K.Z_ENGINE, f"{name} cup relief {cup[0][1] - lip:.3f}")
    for name in ("WEB", "BOX_WEB"):
        check(0.050 <= K.Z_BULKHEAD - min(z for _, z in getattr(K, name)) <= 0.075, f"{name} depth")
    check(K.Z_SLAB_TOP - K.Z_BULKHEAD >= 0.040, "bulkhead slab too thin")

    # Blender -> Unity
    check(K.blender_to_unity((0, 0, 1)) == (0, 1, 0), "+Z -> +Y")
    check(K.blender_to_unity((1, 0, 0)) == (1, 0, 0), "+X -> +X")
    check(K.blender_to_unity((0, 1, 0)) == (0, 0, 1), "+Y -> +Z")
    for az in K.AZIMUTHS:
        up = K.blender_to_unity(K.leg_to_world(az, st["ankle"][0], 0.0, st["ankle"][1]))
        dn = K.blender_to_unity(K.leg_to_world(az, dp["ankle"][0], 0.0, dp["ankle"][1]))
        check(up[1] > 0.0 > dn[1], f"deploy sign wrong at {az}")
        check(math.hypot(dn[0], dn[2]) > math.hypot(up[0], up[2]), f"deploy not outward at {az}")

    audit = mu_audit.run(check)
    ms, md = K.stage_margins(0.0), K.stage_margins(1.0)
    rows = [
        ("Tank D x H", f"{K.D:.3f} x {K.H_TANK:.3f} m"),
        ("Hinge (r, z)", f"({K.HINGE[0]:.3f}, {K.HINGE[1]:.3f}) m"),
        ("White beam length / stance from -Z", f"{K.L_LEG:.3f} m / {180 - K.THETA_DEPLOYED:.1f} deg"),
        ("Upper trunnion (r, z)", f"({K.P_UPPER[0]:.3f}, {K.P_UPPER[1]:.3f}) m, floor r {K.R_POCKET_FLOOR:.3f}"),
        ("Pusher stowed -> deployed", f"{K.L_STOWED:.3f} -> {K.L_DEPLOYED:.3f} m ({ratio:.3f}x)"),
        ("Stage overlap @100% mid / rod", f"{md['mid_overlap'] * 1e3:.0f} / {md['rod_overlap'] * 1e3:.0f} mm"),
        ("Bottom-out @0% mid / rod", f"{ms['mid_bottom'] * 1e3:.0f} / {ms['rod_bottom'] * 1e3:.0f} mm"),
        ("Skid-shoe", f"{K.PAD_LEN:.2f} x {K.PAD_WID:.2f} m, cheeks {K.RAIL_T[0] * 1e3:.0f} mm, lips {K.lip_angle():.1f} deg"),
        ("Footprint diameter", f"{K.footprint_diameter():.3f} m"),
        ("Ground plane z", f"{K.z_ground():.3f} m"),
        ("5x Vector nozzle clearance", f"{K.nozzle_ground_clearance() * 1e3:.0f} mm"),
        ("Stowed lowest hardware z", f"{K.z_min_hardware(0.0) * 1e3:+.0f} mm"),
        ("Stowed beam spine radius", f"{spine:.3f} m"),
        ("Stowed sole (outermost) radius", f"{sole:.3f} m"),
        ("Hinge -> ankle pin along leg", f"{K.S_ANKLE:.3f} m"),
        ("Ankle bend deployed -> stowed", f"{dp['bend']:.0f} -> {st['bend']:.0f} deg"),
        ("Lowest shoe point in transit", f"{z_dip:.3f} m"),
        ("Ankle pin height over ground", f"{K.H_ANKLE * 1e3:.0f} mm"),
        ("Stowed full-width pad -> hull 3D", f"{K.pad_hull_gap_3d(0.0) * 1e3:.1f} mm (sweep min {worst3[0] * 1e3:.1f} @ {worst3[1]:.0%})"),
        ("Deployed pusher -> pocket sill", f"{sill * 1e3:.0f} mm"),
        ("Peak pad rotation rate", f"{max_step:.2f} deg per 1% deploy"),
        ("Beam root / tip (w x d)", f"{K.W_ROOT * 1e3:.0f} x {K.ROOT_DEPTH * 1e3:.0f} / {K.W_TIP * 1e3:.0f} x {K.TIP_DEPTH * 1e3:.0f} mm"),
        ("Pusher dia barrel/gland/mid/rod", " / ".join(f"{2e3 * r:.0f}" for r in (K.BARREL_R, K.BARREL_GLAND_R, K.MID_R, K.ROD_R)) + " mm"),
    ]
    print("ALR-37 'Intrepid' kinematics, clearances and exported aft bay")
    for k, v in rows:
        print(f"  {k:<32} {v}")
    print("  minimum gap over 0..100% sweep:")
    for k, (v, t) in worst.items():
        print(f"    {k:<14} {v * 1e3:8.1f} mm @ {t:4.0%}   (limit {LIMITS[k] * 1e3:.0f})")
    print("  lateral: " + ", ".join(f"{k} {v * 1e3:.0f}" for k, v in K.lateral_gaps().items()) + " mm")
    for name, m in K.ENGINE_MOUNTS.items():
        for bell in m["bells"]:
            gap, edge = K.mount_metrics(name, bell)
            print(f"    mount {name} bell {bell:.2f} m: gap {gap * 1e3:.0f} mm, edge r {edge:.3f} m")
    for name in K.ENGINE_MOUNTS:
        print(f"    bay {name}: " + ", ".join(f"{k} {v * 1e3:.0f}" for k, v in K.bay_clearances(name).items()) + " mm")
    print("  exported .mu / .cfg:")
    for row in audit:
        print("    " + row)
    for f in FAILS[:40]:
        print("  FAIL", f)
    print(f"{COUNT[0]} checks, {len(FAILS)} errors")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
