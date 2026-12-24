# ALR-50 Follow-Up Tweaks (`7x` Outer Ring `1.62 -> 1.72 m` + `LH2O`/`LH2` Fuel Subtypes)

Two targeted operator requests before live KSP deployment:

1. **Nudge `7x` outer-ring radius `+10 cm` (`1.620 m -> 1.720 m`):**
   - Purpose: `CR-9B 'Fuji'` Compact (`1.61 m` bell + side ducts `~1.69 m` max envelope, `2.90 m` tall — clearing our `3.69 m` leg drop by `+0.79 m`) fits `1.62 m` only with side ducts rotated outward; `1.72 m` gives clean `>= 30 mm` clearance in ANY orientation while staying inside the `2.43 m` inner skirt.
   - Update `7x` outer node radius in `kinematics.py` (`1.620 -> 1.720 m`) and adjust `MountPlate_7x` outer cup OD & radial blast-divider geometry so every cup rim cleanly clears the inner waffle skirt / stringers (`R_in = 2.43 m`, radial room `0.710 m` -> e.g. `1.34–1.38 m` cup OD, `>= 10–20 mm` skirt clearance, `>= 2 mm` web clearance, `0` collisions, `0` coplanar faces).
   - Keep `1x`, `4x`, `5x`, `9x`, legs (`5.55 m @ 45°`), and all other finishes/mounts untouched.
   - Update `test_kinematics.py` to assert `7x` `r = 1.720 m`, `Fuji` (`1.69 m` max width / `2.90 m` tall) clearance `>= 30 mm` in any orientation, `0` collisions, and `100%` downward `-Y` normals on the re-exported `.mu`.

2. **Add `LH2O` (and `LH2`) cryo fuel subtypes + `ModuleCryoTank` in `export_mu.py` -> `oops-alr-500.cfg`:**
   - Inside `ModuleB9PartSwitch` (`moduleID = fuelType`, `baseVolume = 11680`), add two CryoTanks-calibrated subtypes after `LFO`:
     ```cfg
     SUBTYPE
     {
         name = LH2O
         title = LH2 + Oxidizer
         tankType = LH2O
     }
     SUBTYPE
     {
         name = LH2
         title = Liquid Hydrogen
         tankType = LH2
     }
     ```
     (Verified against `GameData/CryoTanks/Patches/CryoTanksFuelTankTypes.cfg`: at `baseVolume = 11680`, `tankType = LH2O` yields `58,341.6` LqdHydrogen + `3,889.4` Oxidizer = `23.58 t` prop, `tankMass = 0.000278904` -> `+3.26 t` -> `8.94 t` dry; `tankType = LH2` yields `87,600` LqdHydrogen = `6.21 t` prop, `+1.24 t` -> `6.93 t` dry.)
   - Add standard `ModuleCryoTank` to `oops-alr-500.cfg` matching `CryoTanksFuelTankSwitcher.cfg`:
     ```cfg
     MODULE
     {
         name = ModuleCryoTank
         CoolingEnabled = False
         BOILOFFCONFIG
         {
             FuelName = LqdHydrogen
             BoiloffRate = 0.05
             CoolingCost = 0.09
         }
     }
     ```
   - Keep `LFO` (`defaultSubtypePriority = 1`), `LiquidFuel`, `MonoPropellant`, and `Structural` completely unchanged.

3. **Re-bake (only what changed / full clean atlas), re-export `.mu` + `.cfg`, and verify:**
   - Stage updated `oops-alr-500.mu`, `oops-alr-500.cfg`, and baked PNGs in `mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/`.
   - Run `test_kinematics.py` -> PASS (including downward-normal `.mu` ray-cast audit).
   - Run `.venv/bin/python tools/mu_parser.py --mu mods/OOPS_Parts/alr_v2/export/GameData/OOPS_Parts/Parts/ALR/oops-alr-500.mu` -> `0` errors.
   - Re-render `mods/OOPS_Parts/alr_v2/alr50/out/mounts_roundtrip_grid.png` from the re-imported `.mu` so the updated `7x` (`r = 1.72 m`) ring can be visually verified by Photo Analyst.

**DO NOT touch live `GameData/`, `saves/`, `.craft`, or git.** Keep edits minimal and fast.
