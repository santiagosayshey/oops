"""Pure-Python Zone Interface & Cutout Contracts for the Pure 3.75 m Flat-Top Mk3 Lander Can.

Single source of geometric truth shared by all 5 parallel specialist zone builders:
  1. ``zones/outer_shell.py``   — Pure Lander 3.75 m x 1.96 m flat-top hull + hull-conforming 3+2 ReStock windows
  2. ``zones/side_lockers.py``  — Port/Starboard ModuleCargoBay lockers (1.20x1.12x0.47 m), doors & 8 stays
  3. ``zones/aft_patio.py``     — Aft EVA/FreeIva hatch (0.84x1.00 m), fold-out grated patio & ladder
  4. ``zones/roof_and_rcs.py``  — Flat-top 3.75 m roof deck, 2.50 m collar, chin LEDs, umbilical & ReStock-density quad RCS
  5. ``zones/iva_cabin.py``     — Unified 3-seat IVA shell (1.96 m squat height), real KSP .mu props & 8 OOPS Easter eggs

Zero ``bpy`` dependency so ``test_kinematics.py`` verifies all cross-zone clearance invariants.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path

from mods.OOPS_Parts.mk3_lander.kinematics import MK3_PARAMS, Mk3LanderParams

KSP_GAMEDATA = Path("/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData")


@dataclass(frozen=True)
class ZoneContracts:
    """Exact 3D cutout bounds, mounting frames, and clearance rules binding all 5 Lander zones."""

    # --- Vertical Stack Split Planes (Z in Blender = Y in KSP; H = 1.960 m, H/D = 0.523) ---
    z_bottom: float = MK3_PARAMS.z_bottom                # -0.980 m (node_stack_bottom)
    z_base_flange_top: float = -0.865                    # Top of 3.75 m bolted base collar (115 mm)
    z_barrel_bot: float = -0.840                         # Bottom of main ReStock White barrel
    z_section_cut: float = +0.360                        # Horizontal split: LowerBarrel / UpperCrown
    z_barrel_top: float = +0.860                         # Top of main barrel below roof crown bevel
    z_roof_deck_top: float = MK3_PARAMS.z_top            # +0.980 m (node_stack_top)

    # --- Lander Barrel Azimuthal Cutouts (0 deg = +Y Nose, +90 deg = +X Stbd, 180 deg = -Y Aft) ---
    nose_az_half_deg: float = 43.0                       # Front landing window suite: [-43, +43] deg
    locker_az_range_stbd: tuple[float, float] = (70.5, 109.5)
    locker_az_range_port: tuple[float, float] = (-109.5, -70.5)
    aft_alcove_az_range: tuple[float, float] = (152.0, 208.0)
    rcs_pocket_az_half_deg: float = 5.0                  # Tight cutout strictly behind 0.340 m RCS bezel!
    rcs_pocket_z_half: float = 0.155                     # Tight cutout [-0.155, +0.155] (zero moat!)
    rcs_pocket_floor_r: float = 1.808                    # Recessed pillar floor behind crisp concave dish
    rcs_bezel_mount_r: float = MK3_PARAMS.rcs_lander_r   # 1.855 m outer titanium bezel flush with R=1.875 OML

    # --- Zone 2: Side ModuleCargoBay Locker Cutout Box (Port & Starboard) ---
    locker_half_y: float = MK3_PARAMS.locker_half_y      # 0.600 m (1.200 m W)
    locker_half_z: float = MK3_PARAMS.locker_half_z      # 0.560 m (1.120 m H)
    locker_back_x: float = MK3_PARAMS.locker_back_x      # 1.350 m (130 mm wall to IVA inner)
    locker_outer_r: float = MK3_PARAMS.lander_radius     # 1.875 m (flush OML)
    locker_corner_r: float = 0.090

    # --- Zone 3: Aft EVA / FreeIva Hatch & Patio Cutout ---
    aft_bulkhead_y: float = MK3_PARAMS.y_aft_bulkhead    # -1.670 m
    aft_hatch_w: float = MK3_PARAMS.eva_hatch_w          # 0.840 m
    aft_hatch_h: float = MK3_PARAMS.eva_hatch_h          # 1.000 m
    aft_hatch_z_center: float = MK3_PARAMS.eva_hatch_center_z  # +0.020 m (Z in [-0.480, +0.520])
    aft_hatch_corner_r: float = 0.175
    aft_hatch_max_inward_y: float = -1.625               # Zone 3 NEVER protrudes past Y = -1.625 into IVA!
    aft_grab_bar_x: float = 0.585

    # --- Zone 4: Roof Deck, Chin Touchdown LEDs & Ground Service Umbilical ---
    lander_led_az_deg: float = 25.0                      # Twin downward chin floodlights at +/-25 deg
    lander_led_r: float = MK3_PARAMS.lander_radius       # Flush on smooth R = 1.875 m cylinder (zero ledge!)
    lander_led_z: float = -0.642                         # Centered cleanly in Z = -0.745..-0.515 white band
    lander_umbilical_az_deg: float = 138.0               # Lower aft-starboard corner pillar
    lander_umbilical_z: float = -0.660

    # --- Zone 5: 3-Seat IVA Strict Interior Containment Envelope (1.96 m Squat Lander!) ---
    iva_max_half_x_mid: float = 1.150                    # Strictly inside Core_PressureVessel & 130 mm inside lockers
    iva_max_half_x_rack: float = 1.110                   # Plenty of width inside 3.75 m Lander cylinder!
    iva_rack_y_range: tuple[float, float] = (-1.180, -0.480)
    iva_rack_z_range: tuple[float, float] = (-0.580, +0.480)
    iva_aft_wall_y: float = -1.595                       # Inner aft bulkhead face (30 mm clear of Zone 3 bezel!)
    iva_ceiling_max_z: float = +0.830                    # Strictly beneath top 2.50 m hatch collar slab
    iva_floor_min_z: float = -0.845                      # Pilot lowered footwell floor

    # --- Verified Real Installed KSP Prop .mu Paths (GameData) ---
    @property
    def real_props(self) -> dict[str, tuple[str, Path]]:
        gd = KSP_GAMEDATA
        return {
            "seat_pilot": ("NF_SEAT_Pilot", gd / "NearFutureProps/Props/Seats/NF_SEAT_Pilot.mu"),
            "seat_crew": ("NF_SEAT_Crew", gd / "NearFutureProps/Props/Seats/NF_SEAT_Crew.mu"),
            "mfd_large": ("NF_RPM_CNSL_MFD_Large", gd / "NearFutureProps/Props/RPM/NFTMFD/NF_RPM_CNSL_MFD_Large.mu"),
            "mfd_small": ("NF_RPM_CNSL_MFD_Small", gd / "NearFutureProps/Props/RPM/NFTMFD/NF_RPM_CNSL_MFD_Small.mu"),
            "mfd_power": ("NF_RPM_CNSL_MFD_Power", gd / "NearFutureProps/Props/RPM/NFTMFD/NF_RPM_CNSL_MFD_Power.mu"),
            "mfd_fuel": ("NF_RPM_CNSL_MFD_FuelStock", gd / "NearFutureProps/Props/RPM/NFTMFD/NF_RPM_CNSL_MFD_Fuel.mu"),
            "scrn_science": ("NF_SCRN_Wide_GenericScience1", gd / "NearFutureProps/Props/Screens/NF_SCRN_Wide_GenericScience1.mu"),
            "scrn_eng": ("NF_SCRN_Tall_Engineering", gd / "NearFutureProps/Props/Screens/NF_SCRN_Tall_Engineering.mu"),
            "ht_mfd_nav": ("htProps_MFD_Nav", gd / "HabTechProps/Props/MFD_Nav.mu"),
            "ht_mfd_ops": ("htProps_MFD_Ops", gd / "HabTechProps/Props/MFD_Ops.mu"),
            "stick_rot": ("SideStick", gd / "Squad/Props/PropsGeneric/SideStick.mu"),
            "stick_rcs": ("htProps_translationController", gd / "HabTechProps/Props/orion_translationController.mu"),
            "panel_grey1": ("NF_CNSL_GreyPanel1", gd / "NearFutureProps/Props/Console/NF_CNSL_GreyPanel1.mu"),
            "panel_grey2": ("NF_CNSL_GreyPanel2", gd / "NearFutureProps/Props/Console/NF_CNSL_GreyPanel2.mu"),
            "panel_grey3": ("NF_CNSL_GreyPanel3", gd / "NearFutureProps/Props/Console/NF_CNSL_GreyPanel3.mu"),
            "switch_cover": ("JSIswitch_SAS", gd / "JSI/RasterPropMonitor/Library/Props/SwitchWCover/SwitchWCover.mu"),
            "switch_rocker_g": ("NF_SWCH_Rocker_Green", gd / "NearFutureProps/Props/Switches/RockerSwitch/NF_SWCH_Rocker_Green.mu"),
            "switch_rocker_r": ("NF_SWCH_Rocker_Red", gd / "NearFutureProps/Props/Switches/RockerSwitch/NF_SWCH_Rocker_Red.mu"),
            "indicator_bar": ("IndicatorPanel", gd / "Squad/Props/IndicatorPanel/model.mu"),
            "hatch_top": ("FreeIva_Hatch_Round_Size1", gd / "FreeIva/Props/FreeIva_Hatch_Round_Size1.mu"),
            "hatch_aft": ("NF_HTCH_EVA_Basic", gd / "NearFutureProps/Props/Hatches/EVA/NF_HTCH_EVA_Basic.mu"),
            "rail_short": ("htProps_Handrail01", gd / "HabTechProps/Props/handrailShort.mu"),
            "rail_long": ("htProps_Handrail02", gd / "HabTechProps/Props/handrailLong.mu"),
            "cargo_firstaid": ("htProps_cargoBag_small_firstAid", gd / "HabTechProps/Props/cargoBag_small_A_firstAid.mu"),
            "sample_case": ("htProps_sampleCase", gd / "HabTechProps/Props/sampleCase.mu"),
            "specimen_box": ("NF_RACK_SpecimenBox", gd / "NearFutureProps/Props/Racks/NF_RACK_SpecimenBox.mu"),
            "fire_ext": ("FreeIva_FireExtinguisher", gd / "FreeIva/Props/FreeIva_FireExtinguisher.mu"),
            "light_tube": ("NF_LGHT_Tube", gd / "NearFutureProps/Props/Lights/NF_LGHT_Tube.mu"),
        }


CONTRACTS = ZoneContracts()


def check_point_inside_lander_cabin(
    x: float, y: float, z: float, p: Mk3LanderParams = MK3_PARAMS, margin_m: float = 0.040
) -> bool:
    """Return True iff point ``(x, y, z)`` lies strictly inside the 3.75 m Lander pressure cabin."""
    if math.hypot(x, y) > p.lander_radius - margin_m:
        return False
    if z < p.core_belly_z + 0.02 or z > p.iva_ceiling_z + 0.01:
        return False
    if y < p.y_aft_bulkhead + margin_m:
        return False
    if abs(y) <= p.locker_half_y + 0.04 and abs(x) > p.locker_back_x - 0.14:
        return False
    return True
