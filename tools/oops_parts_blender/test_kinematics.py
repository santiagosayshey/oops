#!/usr/bin/env python3
"""Unit verification suite for ALR-25 'Insight' closed-form 3D kinematics (3, 4, and 6 legs).

Run directly with:
    .venv/bin/python tools/oops_parts_blender/test_kinematics.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

# Support direct script invocation without PYTHONPATH
_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tools.oops_parts_blender.assemble_phase1 import assemble_from_dir  # noqa: E402
from tools.oops_parts_blender.assemble_phase2 import assemble_phase2_from_dir  # noqa: E402
from tools.oops_parts_blender.kinematics import (  # noqa: E402
    ALR25_PARAMS,
    aim_basis_z,
    basis_to_quaternion,
    local_to_world,
    make_alr25_params,
    sample_wall_clearance,
    solve_leg,
    verify_all_frames,
    with_leg_count,
)
from tools.oops_parts_blender.tiers import alr06, alr12, alr18, alr37  # noqa: E402
from tools.oops_parts_blender.tiers.common import (  # noqa: E402
    assemble_2x2_macro_sheet,
    verify_tier_kinematics,
)


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path} is not a PNG"
    w, h = struct.unpack(">II", data[16:24])
    return w, h


def _gif_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:6] in (b"GIF87a", b"GIF89a"), f"{path} is not a GIF"
    w, h = struct.unpack("<HH", data[6:10])
    return w, h


def _make_png(path: Path, w: int, h: int, color: str) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"color=c={color}:s={w}x{h}",
            "-frames:v", "1", str(path),
        ],
        check=True,
    )


def _smoke_test_phase1_assembler() -> None:
    """Verify assemble_phase1.py end-to-end on synthetic ffmpeg PNG frames."""
    with tempfile.TemporaryDirectory(prefix="alr_asm_p1_test_") as td:
        tmp = Path(td)
        frames = tmp / "frames"
        out = tmp / "out"
        frames.mkdir()
        out.mkdir()

        manifest = {
            "part_name": ALR25_PARAMS.name,
            "part_id": ALR25_PARAMS.part_id,
            "panels": [],
            "footpads": [],
            "gif_frames": [],
        }
        for fname, title, f_num in (
            ("panel_0_stowed.png", "STOWED (0%) — Slim Flange", 0),
            ("panel_1_steep.png", "STEEP / TALL (~30°) — High Nozzle Clearance", 40),
            ("panel_2_wide_slim.png", "WIDE / LOW-SLUNG (~60°) — Slim Flange", 100),
            ("panel_3_wide_rimless.png", "COMPACT RIMLESS (~60°) — Zero Ring Wall", 100),
        ):
            _make_png(frames / fname, 800, 460, "0x20242C")
            st = solve_leg(f_num, ALR25_PARAMS)
            manifest["panels"].append(
                {
                    "file": fname,
                    "title": title,
                    "frame": f_num,
                    "splay_deg": round(st.splay_from_down_deg, 1),
                    "span_m": round(st.footprint_span_m, 2),
                    "belly_clearance_m": round(st.belly_clearance_m, 2),
                    "nozzle_clearance_m": round(st.nozzle_clearance_m, 2),
                    "l_main_m": round(st.l_main, 2),
                    "l_brace_m": round(st.l_brace, 2),
                }
            )
        for fname, title in (
            ("fp_1_saucer.png", "#1 RIBBED SAUCER"),
            ("fp_3_octagonal.png", "#3 OCTAGONAL DUST-BOOT"),
            ("fp_4_trilobe.png", "#4 TRI-LOBE ROCKER"),
            ("fp_6_twinweb.png", "#6 HEAVY TWIN-WEB"),
        ):
            _make_png(frames / fname, 700, 410, "0x242830")
            manifest["footpads"].append({"file": fname, "collection": fname, "title": title})
        for idx, f_num in enumerate((0, 40, 70, 100)):
            fname = f"gif_{idx:02d}.png"
            _make_png(frames / fname, 640, 432, "0x1E222A")
            st = solve_leg(f_num, ALR25_PARAMS)
            manifest["gif_frames"].append(
                {
                    "file": fname,
                    "frame": f_num,
                    "state_label": st.state_label,
                    "splay_deg": round(st.splay_from_down_deg, 1),
                    "span_m": round(st.footprint_span_m, 2),
                    "l_main_m": round(st.l_main, 2),
                    "l_brace_m": round(st.l_brace, 2),
                }
            )
        (frames / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        g_path, fp_path, gif_path = assemble_from_dir(frames, out)
        assert _png_size(g_path) == (1600, 1000), f"Grid size {_png_size(g_path)}"
        assert _png_size(fp_path) == (1400, 900), f"Footpad sheet size {_png_size(fp_path)}"
        assert _gif_size(gif_path) == (640, 480), f"GIF size {_gif_size(gif_path)}"


def _smoke_test_phase2_assembler() -> None:
    """Verify assemble_phase2.py end-to-end on synthetic ffmpeg PNG frames (incl. % symbols)."""
    with tempfile.TemporaryDirectory(prefix="alr_asm_p2_test_") as td:
        tmp = Path(td)
        frames = tmp / "frames_p2"
        out = tmp / "out"
        frames.mkdir()
        out.mkdir()

        _make_png(frames / "leg_macro_flight_metal.png", 800, 600, "0x1A1E26")
        _make_png(frames / "leg_macro_dark_thermal.png", 800, 600, "0x14171E")
        manifest: dict[str, object] = {
            "part_name": ALR25_PARAMS.name,
            "part_id": ALR25_PARAMS.part_id,
            "leg_macro_panels": [
                {
                    "finish": "flight_metal",
                    "file": "leg_macro_flight_metal.png",
                    "title": "FLIGHT METAL (Default — Brushed Satin Titanium)",
                    "subtext": "TI SATIN | 1x KAPTON | 16-RIB",
                },
                {
                    "finish": "dark_thermal",
                    "file": "leg_macro_dark_thermal.png",
                    "title": "DARK THERMAL (Variant — Anodized Charcoal)",
                    "subtext": "B9PARTSWITCH | 45° NOMINAL",
                },
            ],
            "footpads": [],
            "showcase": [],
        }
        for fname, title, sub in (
            ("fp2_1_saucer.png", "#1 RIBBED SAUCER — Spun 7075 Dish", "64-SEG SPUN + 10 RIBS"),
            ("fp2_3_octagonal.png", "#3 MOLDED EPDM RUBBER BOOT — Smooth Gaiter", "64-SEG SUBSURF L2"),
            ("fp2_4_trilobe.png", "#4 TRI-LOBE ROCKER — Articulated Claw", "3-TOE CURVED SKIS"),
            ("fp2_6_twinweb.png", "#6 HEAVY TWIN-WEB — Filleted Gusset Plate", "16 NOTCHES + 12 SHCS"),
        ):
            _make_png(frames / fname, 800, 460, "0x20252E")
            manifest["footpads"].append({"file": fname, "title": title, "subtext": sub})

        for fname, title, sub in (
            ("showcase_0_3leg.png", "3-LEG TRIPOD (120°) — Mars Polar Lander Stance", "BRACE ±24° | 45°"),
            ("showcase_1_4leg.png", "4-LEG STANDARD (90°) — Balanced Workhorse", "BRACE ±24° | 45°"),
            ("showcase_2_6leg.png", "6-LEG HEAVY (60°) — Expedition Load Spread", "BRACE ±22.8° | 45°"),
            ("showcase_3_compact_closeup.png", "COMPACT RIMLESS CLOSE-UP — Flush Curved Tank Pads", "0.0mm GAP"),
        ):
            _make_png(frames / fname, 800, 460, "0x1E232B")
            manifest["showcase"].append({"file": fname, "title": title, "subtext": sub})

        (frames / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        macro_path, fp_path, counts_path = assemble_phase2_from_dir(frames, out)
        assert _png_size(macro_path) == (1600, 640), f"Leg macro comparison size {_png_size(macro_path)}"
        assert _png_size(fp_path) == (1600, 1000), f"PBR footpads size {_png_size(fp_path)}"
        assert _png_size(counts_path) == (1600, 1000), f"Leg counts sheet size {_png_size(counts_path)}"


def _verify_leg_count(n_legs: int) -> dict[str, float]:
    p = make_alr25_params(n_legs)
    if n_legs == 4:
        assert p == ALR25_PARAMS, "4-leg params must match locked Phase 1 ALR25_PARAMS identically"
    assert len(p.leg_azimuths_deg) == n_legs

    assert abs(p.z_brace - 0.055) < 1e-9, f"Expected z_brace=0.055 m, got {p.z_brace}"
    assert abs(p.z_hinge - 0.34) < 1e-9, f"Expected z_hinge=0.34 m, got {p.z_hinge}"
    assert abs((p.z_hinge - p.z_brace) - 0.285) < 1e-9, "Expected 285 mm vertical triangulation"

    metrics = verify_all_frames(p, range(0, 101))

    # Minimum overall rod engagement & independent leg-length (0.70x..1.35x, +/-0.225/+0.2625 m) stroke checks
    assert metrics["min_overall_rod_engagement_m"] >= 0.180, (
        f"{n_legs}-leg min overall rod engagement {metrics['min_overall_rod_engagement_m']*1000:.1f} mm < 180 mm"
    )
    assert metrics["ext_135_rod_overlap_m"] >= 0.150, (
        f"{n_legs}-leg 1.35x (+0.263 m) piston engagement {metrics['ext_135_rod_overlap_m']*1000:.1f} mm < 150 mm"
    )
    assert metrics["ret_070_upper_clear_m"] >= 0.100, (
        f"{n_legs}-leg 0.70x (-0.225 m) upper-tube clearance {metrics['ret_070_upper_clear_m']*1000:.1f} mm < 100 mm"
    )
    assert metrics["stowed_upper_clear_m"] >= 0.020, (
        f"{n_legs}-leg stowed upper-tube clearance {metrics['stowed_upper_clear_m']*1000:.1f} mm < 20 mm"
    )

    # Adjacent lower clevis separation check (no crowding on 3, 4, or 6 legs)
    assert metrics["adjacent_clevis_gap_deg"] >= 10.0, (
        f"{n_legs}-leg adjacent clevis gap {metrics['adjacent_clevis_gap_deg']:.2f} deg < 10.0 deg"
    )
    assert metrics["adjacent_clevis_gap_m"] >= 0.22, (
        f"{n_legs}-leg adjacent clevis gap {metrics['adjacent_clevis_gap_m']:.3f} m < 0.22 m"
    )

    for f in range(0, 101):
        s = solve_leg(f, p)
        wall_clear = sample_wall_clearance(s, p)
        assert wall_clear >= 0.015, (
            f"[{n_legs}-leg] Frame {f}: wall clearance {wall_clear:.4f} m < 0.015 m minimum"
        )
        assert s.mid_sleeve_overlap > 0.08, (
            f"[{n_legs}-leg] Frame {f}: mid-sleeve overlap {s.mid_sleeve_overlap:.4f} m <= 0.08 m"
        )
        assert s.inner_rod_overlap > 0.08, (
            f"[{n_legs}-leg] Frame {f}: inner-rod overlap {s.inner_rod_overlap:.4f} m <= 0.08 m"
        )
        assert s.brace_overlap > 0.08, (
            f"[{n_legs}-leg] Frame {f}: brace overlap {s.brace_overlap:.4f} m <= 0.08 m"
        )
        assert s.mid_sleeve_top_clear >= 0.01, (
            f"[{n_legs}-leg] Frame {f}: mid-sleeve bottomed out ({s.mid_sleeve_top_clear:.4f} m)"
        )
        assert s.inner_rod_tail_clear >= 0.01, (
            f"[{n_legs}-leg] Frame {f}: inner rod bottomed out ({s.inner_rod_tail_clear:.4f} m)"
        )
        assert s.brace_tail_clear >= 0.01, (
            f"[{n_legs}-leg] Frame {f}: brace inner rod bottomed out ({s.brace_tail_clear:.4f} m)"
        )
        assert s.brace_mouth_clear >= 0.01, (
            f"[{n_legs}-leg] Frame {f}: brace outer sleeve collided with collar ({s.brace_mouth_clear:.4f} m)"
        )
        if f >= 40:
            assert abs(s.footpad_tilt_deg) < 0.01, (
                f"[{n_legs}-leg] Frame {f}: deployed footpad tilt {s.footpad_tilt_deg:.4f} deg >= 0.01 deg"
            )

        basis = aim_basis_z(s.anchor_b1, s.collar_c1)
        q = basis_to_quaternion(basis)
        q_norm = math.sqrt(sum(v * v for v in q))
        assert abs(q_norm - 1.0) < 1e-6, f"[{n_legs}-leg] Frame {f}: non-unit quaternion {q_norm}"

        for az_deg in p.leg_azimuths_deg:
            w_tip = local_to_world(s.tip, math.radians(az_deg))
            assert abs(math.hypot(w_tip[0], w_tip[1]) - math.hypot(s.tip[0], s.tip[1])) < 1e-9
            assert abs(w_tip[2] - s.tip[2]) < 1e-9

    assert abs(metrics["stowed_alpha_deg"]) < 1e-6
    assert abs(metrics["stowed_footpad_tilt_deg"] - 90.0) < 1e-6
    assert metrics["stowed_top_z_m"] < p.ref_tank_h
    assert abs(metrics["steep_splay_deg"] - 30.0) < 1e-6
    assert abs(metrics["nominal_splay_deg"] - 45.0) < 1e-6
    assert abs(metrics["wide_splay_deg"] - 60.0) < 1e-6
    assert metrics["wide_l_brace_m"] > metrics["nominal_l_brace_m"] > metrics["steep_l_brace_m"]
    assert 5.4 <= metrics["wide_span_m"] <= 5.85, f"Wide span {metrics['wide_span_m']:.3f} m out of range"
    assert metrics["delta_belly_height_m"] >= 0.45
    assert metrics["delta_span_m"] >= 1.20
    assert metrics["wide_nozzle_clearance_m"] > 0.04
    return metrics


def _smoke_test_tier_common() -> None:
    """Verify tiers/common.py offline helpers (verify_tier_kinematics + 2400x1600 2x2 sheet)."""
    assert with_leg_count(ALR25_PARAMS, 4) == ALR25_PARAMS
    assert abs(ALR25_PARAMS.r_tank - ALR25_PARAMS.radius) < 1e-12
    res = verify_tier_kinematics(
        ALR25_PARAMS,
        min_wall_clear_m=0.015,
        min_clevis_gap_m=0.22,
        min_rod_overlap_m=0.18,
        min_nozzle_clear_m=0.04,
        target_span_range=(5.40, 5.85),
    )
    assert res["name"] == "ALR-25 'Insight'"
    assert 5.40 <= res["summary"]["wide_span_m"] <= 5.85

    with tempfile.TemporaryDirectory(prefix="alr_tier_common_test_") as td:
        tmp = Path(td)
        tiles: list[tuple[Path, str, str]] = []
        for idx, (title, sub) in enumerate(
            (
                ("ALR-25 'INSIGHT' — 4-LEG HERO (45° NOMINAL)", "D=2.5m | SPAN 5.29m | #1 SAUCER"),
                ("LEG MACRO — FLIGHT METAL (DEFAULT)", "TI SATIN | 1x KAPTON | 16-RIB"),
                ("LEG MACRO — DARK THERMAL (VARIANT)", "B9PARTSWITCH | ANODIZED CHARCOAL"),
                ("STOWED (0%) — RADIAL FOLD (SLIM FLANGE)", "OD 2.80m | TOP Z 1.67m | WALL +18mm"),
            )
        ):
            p_img = tmp / f"panel_{idx}.png"
            _make_png(p_img, 1200, 800, "0x1A1E26")
            tiles.append((p_img, title, sub))
        sheet = assemble_2x2_macro_sheet(tiles, tmp / "sheet.png")
        assert _png_size(sheet) == (2400, 1600), f"2x2 macro sheet size {_png_size(sheet)}"


def _verify_all_five_tiers() -> None:
    """Verify closed-form kinematics across the entire 5-size ALR family (0.625 m - 3.75 m)."""
    print("OOPS 5-Tier ALR Family Kinematics Verification (3, 4 & 6 Legs x 101 frames + 0.70x..1.35x stroke)")
    for tier_mod, spec in (
        (alr06, alr06.ALR06_SPEC),
        (alr12, alr12.ALR12_SPEC),
        (alr18, alr18.ALR18_SPEC),
        (alr37, alr37.ALR37_SPEC),
    ):
        report = tier_mod.verify()
        s = report["summary"]
        extra = ""
        if "alr37_twin_clearances" in report:
            t = report["alr37_twin_clearances"]
            extra = (
                f" | twin_gap={t['twin_bellows_gap_m']*1000:.0f}mm"
                f" brace_clr={t['min_brace_to_bellows_clear_m']*1000:.0f}mm"
            )
        print(
            f"  [{spec.short_name:<18s} PASS] D={spec.params.diameter:.4g}m | "
            f"stowed_OD={s['stowed_outer_diameter_m']:.2f}m topZ={s['stowed_top_z_m']:.2f}m | "
            f"span=[{s['steep_span_m']:.2f}, {s['nominal_span_m']:.2f}, {s['wide_span_m']:.2f}]m | "
            f"wall=+{s['min_wall_clearance_m']*1000:.1f}mm | "
            f"clevis=+{s['min_adjacent_clevis_gap_m']*1000:.0f}mm | "
            f"engage=+{s['min_overall_rod_engagement_m']*1000:.0f}mm | "
            f"1.35x=+{s['min_ext_135_rod_overlap_m']*1000:.0f}mm | "
            f"noz=+{s['wide_nozzle_clearance_m']*1000:.0f}mm{extra}"
        )


def main() -> int:
    print("ALR-25 'Insight' Phase 3.6 Kinematics Verification — 3, 4 & 6 Legs (101 frames each)")
    for n_legs in (3, 4, 6):
        m = _verify_leg_count(n_legs)
        print(
            f"  [{n_legs}-Leg PASS] z_brace=+{m['z_brace_m']*1000:.0f}mm z_hinge=+{m['z_hinge_m']*1000:.0f}mm | "
            f"brace=±{m['brace_az_deg']:.1f}° | "
            f"adj_clevis_gap={m['adjacent_clevis_gap_deg']:.1f}° ({m['adjacent_clevis_gap_m']*1000:.0f} mm) | "
            f"L_brace=[{m['stowed_l_brace_m']:.3f} stowed, {m['steep_l_brace_m']:.3f} steep, "
            f"{m['nominal_l_brace_m']:.3f} nom, {m['wide_l_brace_m']:.3f} wide] | "
            f"min_wall={m['min_wall_clearance_m']*1000:.1f} mm | "
            f"min_engage={m['min_overall_rod_engagement_m']*1000:.1f} mm | "
            f"1.35x_engage={m['ext_135_rod_overlap_m']*1000:.1f} mm | "
            f"0.70x_top_clr={m['ret_070_upper_clear_m']*1000:.1f} mm | "
            f"stowed_top_clr={m['stowed_upper_clear_m']*1000:.1f} mm | "
            f"max_pad_tilt={m['max_deployed_footpad_tilt_deg']:.4f}°"
        )

    _verify_all_five_tiers()
    _smoke_test_phase1_assembler()
    print("  Assembler Phase 1 Test: PASS (1600x1000 grid, 1400x900 footpads, 640x480 ping-pong GIF)")
    _smoke_test_phase2_assembler()
    print("  Assembler Phase 2 Test: PASS (1600x640 finish pair, 1600x1000 PBR footpads, 1600x1000 3/4/6-leg)")
    _smoke_test_tier_common()
    print("  Tier Common Test: PASS (verify_tier_kinematics + 2400x1600 2x2 macro sheet)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
