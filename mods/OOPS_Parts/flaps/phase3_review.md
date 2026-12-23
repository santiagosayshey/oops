# OOPS Aerospace — `AF-50 'Peregrine'` (`5.0 m`) Aero Flaps
## Phase 3 Texture Bake, `.mu` Export & Live KSP Verification Gate

All 4 chiral `AF-50 'Peregrine'` parts (`oops-af-500-fwd-l/r`, `oops-af-500-aft-l/r`) sharing **1 colocated texture atlas** (`11` baked PNGs) + `OOPS_Flaps_VABOrganizer.cfg` are staged in `mods/OOPS_Parts/flaps/out/flaps_pkg/` and installed into `GameData/OOPS_Parts/Parts/flaps/` (`20` files total).

---

## 1. Real-`.mu` WYSIWYG Roundtrip Verification (Zero Procedural Shaders)

![AF-50 Peregrine Phase 3 Real-.mu Roundtrip Verification](renders/p3_01_af50_mu_roundtrip.png)

---

## 2. Offline Binary `.mu`, Baked Texture & `.cfg` Audit Summary

| Part ID | VAB Title | `.mu` Size | Tris | Colliders | `obj_ctrlSrf` Unity `+X` | `0°` / `85°` Min Hull Clear | `node_attach` Dir |
|---|---|---|---|---|---|---|---|
| `oops-af-500-fwd-l` | `AF-50F 'Peregrine' Forward Flap — Port (5.0m)` | `5.3 MB` | `52,076` | `5` box | `(0, -1, 0)` | `122.7 mm` / `122.7 mm` | `(+1, 0, 0)` |
| `oops-af-500-fwd-r` | `AF-50F 'Peregrine' Forward Flap — Starboard (5.0m)` | `5.3 MB` | `52,076` | `5` box | `(0, +1, 0)` | `122.7 mm` / `122.7 mm` | `(-1, 0, 0)` |
| `oops-af-500-aft-l` | `AF-50A 'Peregrine' Aft Flap — Port (5.0m)` | `5.7 MB` | `55,286` | `5` box | `(0, -1, 0)` | `143.8 mm` / `143.8 mm` | `(+1, 0, 0)` |
| `oops-af-500-aft-r` | `AF-50A 'Peregrine' Aft Flap — Starboard (5.0m)` | `5.7 MB` | `55,286` | `5` box | `(0, +1, 0)` | `143.8 mm` / `143.8 mm` | `(-1, 0, 0)` |

- **`tools/mu_parser.py`:** `0` errors across all `4` `.mu` binaries (`2` `KSP/Bumped Specular` materials, bare colocated texture stems, `rend=False` on all `5` rigid `BoxCollider`s).
- **Baked Texture Calibration (`Deferred` Smoothness in Alpha, OpenGL `+Y` Normals):**
  - `af50_starship_tps_DIFF.png` & `af50_bare_stainless_DIFF.png`: Dorsal 304L RGB `[147, 153, 161]`, Smoothness `129` (1:1 match to shipped `RHF-50`).
  - `af50_restock_white_DIFF.png` & `af50_restock_clean_DIFF.png`: Dorsal off-white RGB `[187, 188, 187]`, Smoothness `47`.
  - `af50_dark_thermal_DIFF.png`: Full 24 cm hex TPS RGB `[38, 39, 43]`, Smoothness `34`.
  - `af50_hw_flight_DIFF.png` / `af50_hw_dark_DIFF.png`: Flight Ti `[119, 123, 129]`, Dark Ti `[84, 88, 93]`, burnished bevel alpha up to `195`.

---

## 3. Live KSP Operator Verification Checklist (Before Phase 4 Rollout)

1. **VAB Catalog & RMB Badge:** Restart KSP; verify all 4 `AF-50` parts appear under `Aero -> Deployable Control Surfaces` (`0` `Misc`), tech node `Aerospace Composites`, with `[Mod: OOPS Aerospace]` RMB footer.
2. **Saddle Fit & Chiral Polarity:** Attach `AF-50F` & `AF-50A` Port (`L`) + Starboard (`R`) (`1×` placement, zero manual rotation) onto a `5.0 m` tank directly below `RHF-50 'Deinosuchus'`; verify flush `R = 2.50 m` saddle conformity and `0.67 m` collar clearance below `RHF-50` lotus petals.
3. **5-Finish `B9PartSwitch` Parity:** Cycle `Finish` (`Starship TPS`, `ReStock White + TPS`, `ReStock White`, `Dark Thermal`, `Bare Stainless`) beside `RHF-50` in the same finish; confirm 1:1 304L sheen, 24 cm hex tile pitch, crisp pinstripes, and zero ghost grout on clean/bare finishes.
4. **Deploy Polarity (`0° -> 85°`):** Toggle **Extend / Deploy** in the VAB PAW (and `Brakes` (`B`) on the pad); verify BOTH Port and Starboard start folded tightly dorsal at `0°` and swing outward/windward to flat broadside at `85°` with zero hull/shroud clipping.
5. **Belly-Flop Aero & Pitch/Yaw/Roll Check:** Run a brief atmospheric drop/hop test with `Brakes ON` (`45°`–`85°`) and confirm `ModuleAeroSurface` pitch/yaw/roll deflection behavior (`SpeedBrake` drag curve, zero ascent nose-lift flip, `2900 K` thermal survival, and whether stock `ModuleAeroSurface` gives roll authority or needs an optional thin plugin helper).
