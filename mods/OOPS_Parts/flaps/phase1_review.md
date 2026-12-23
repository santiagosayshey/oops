# OOPS Aerospace — `AF-50 'Peregrine'` (`5.0 m`) Aero Flaps
## Phase 1 3D Blockout & Rotary Kinematics Review Gate (Rev 2)

Open in VS Code Markdown preview (`Ctrl+Shift+V`) to inspect the `5.0 m` 4-state deployment sheet, re-sculpted organically rounded teardrop shroud & axial cross-section verification, and animated `0° <-> 85°` pure-rotary ping-pong GIF.

**Phase 1 Rev 2 Refinements Applied:**
- Removed all articulating actuator arms, hydraulic push-rod pods, manifolds, Heim rod-ends, and dorsal blade clevises — pure internal rotary hinge drive (`ModuleAeroSurface` single-axis rotation around `FlapPivot`).
- Re-sculpted the teardrop hinge shroud into a continuous, organically rounded aerodynamic fairing dome with a true tapering elliptical/teardrop footprint on the `R = 2.50 m` cylinder (eliminating the boxy open dorsal actuator pocket while keeping the stepped windward ceramic cheek lip, braided graphite/Inconel labyrinth seal, and recessed rotary `Ti-6Al-4V` piano hinge knuckles).

---

## 1. Pure-Python Rotary Kinematics & Clearance Verification (`0°..95°`, `1°` steps)

Verified offline via `.venv/bin/python mods/OOPS_Parts/flaps/test_kinematics.py` (`0` hull collisions, `0` cheek clashes, `0` dorsal dome clashes across all `6` parametric specs & chiral L/R pairs):

| Spec | Hull Dia | Area (`m²`) | Min Hull Clear (`0..95°`) | Min Cheek Gap | Min Dorsal Dome Clear | Rotary Knuckles (Blade/Shroud) |
|---|---|---|---|---|---|---|
| **`AF-50F 'Peregrine'` Fwd** *(Hero)* | `5.00 m` | `6.35` | `122.7 mm` (`@54°`) | `11.4 mm` | `54.5 mm` (`@0°`) | `4` / `5` |
| **`AF-50A 'Peregrine'` Aft** *(Hero)* | `5.00 m` | `12.24` | `143.8 mm` (`@2°`) | `12.0 mm` | `63.1 mm` (`@3°`) | `6` / `7` |
| `AF-37F` / `AF-37A 'Kestrel'` | `3.75 m` | `3.57` / `6.89` | `92.0` / `107.8 mm` | `9.8` / `10.4 mm` | `40.9` / `47.3 mm` | `3/4` & `5/6` |
| `AF-75F` / `AF-75A 'Condor'` | `7.50 m` | `14.30` / `27.54` | `184.0` / `215.7 mm` | `17.1` / `18.1 mm` | `81.8` / `94.6 mm` | `5/6` & `8/9` |

---

## 2. Full `5.0 m` SSTO 4-State Deployment (`0°` Folded -> `85°` Broadside)

![AF-50 Peregrine 4-State Deployment on 5.0m SSTO](renders/p1_01_deploy_grid.png)

---

## 3. Organically Rounded Teardrop Shroud, Rotary Hinge Seam, Axial Cross-Section & Chiral L/R Pairs

![AF-50 Peregrine Teardrop Shroud and Rotary Kinematics Macros](renders/p1_02_hinge_shroud_macro.png)

---

## 4. Animated `0° <-> 85°` Pure-Rotary Ping-Pong Deploy Cycle

![AF-50A Peregrine 0-85 deg Animated Ping-Pong Deploy](renders/p1_03_deploy_anim.gif)

---

## 5. Phase 1 Gate Sign-Off

- **Working Blender scene:** `mods/OOPS_Parts/flaps/out/af50_phase1.blend`
- **Next step upon approval:** **Phase 2 — Cycles PBR Look-Dev & Geometry Polish** (`materials_pbr.py` implementing all `5` `RHF`-matched finishes with `24 cm` beveled hex ceramic TPS tiles, staggered honeycomb wrap, brushed `304L` stainless, ReStock White + charcoal pinstripes, Dark Thermal blackened titanium, Bare Stainless, plus side-by-side renders mounted on an imported `RHF-50` + `5.0 m` tank stack).
