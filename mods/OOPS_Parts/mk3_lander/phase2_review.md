# Phase 2 Cycles PBR Look-Dev, ReStock `3.75 m` Parity & UV Bake Readiness — `Mk3 Lander Can` (`3.75 m`, 3 Crew)

Open in VS Code Markdown preview (`Ctrl+Shift+V`) to review all 4 Cycles PBR look-dev sheets (16 views: exterior matte `ReStock White` stacked directly on the real imported `ReStock 3.75 m` `S3-3600` tank, high-res hardware macros, calibrated IVA PBR, and legible close-ups of `Snacks 300/300`, `Soil` dial, and all 8 OOPS career Easter eggs) before Phase 3 `KSP/Bumped Specular` texture baking and `.mu` export.

## Phase 2 PBR Calibration & UV Readiness Summary

| Area | Phase 2 Look-Dev Specification | Verification |
|---|---|---|
| **Matte `ReStock White` Parity** | Linear `(0.81..0.86, 0.82..0.87, 0.83..0.88)`, `roughness = 0.74..0.82`, `specular = 0.19`, `metallic = 0.0`, subtle composite micro-grain & structural seam AO — stacked directly atop real imported `ReStock` `restock-fueltank-375-3.mu` (`S3-3600` White/Black) | Zero plasticky sheen · zero putty-grey cast · `0.00 mm` base collar fit |
| **Hard-Anodized & CNC Hardware** | Tight `ShaderNodeBevel` chamfer edge-burnishing (`r = 3.2 mm`) on gunmetal window bezels & collars; anisotropic brushed `7075-T6` orthogrid lockers; mirror-chrome stay rods & woven `316L` braided steel hoses; blued `Ti-6Al-4V` De Laval RCS bells in matte pyrolytic-graphite pockets; dry Duna regolith dust settled in aft patio boot-scraper troughs | `0` Z-fighting · `0` clipping · crisp `PWR/MP/DATA/ECS` & `EVA HATCH` stencils |
| **IVA PBR & Bespoke Decals** | Woven Nomex diamond-quilted liner w/ stitch-trough AO (trimmed aft ceiling bay — `0` dark corner wedges), non-skid tread-plate deck, transmissive glass/acrylic, and **17 high-DPI bespoke PNG decals** (`Snacks 300/300` green emissive LED, analog `SOIL %` dial, and all 8 OOPS Easter eggs) | `40/40` real `.mu` props preserved live (unmerged) · all 8 Easter eggs legible |
| **UV & Bake Atlas Audit** | Clean non-overlapping Smart-Projected `"UVMap"` bake atlases for Exterior (`39` meshes, `89,391` faces) & Bespoke IVA (`5` meshes, `22,255` faces; preserving `"DecalUV"` for crisp labels) logged in `out/phase2_uv_audit.json` | `0` zero-area faces · `0` NaN UVs · `0` OOB UVs · `40/40` live `.mu` props preserved |

---

## 1. Exterior Cycles PBR & Real Imported `ReStock 3.75 m` Tank Stack Parity

![Mk3 Lander Can Exterior PBR and ReStock Parity](renders/p2_01_exterior_pbr_and_restock_parity.png)

---

## 2. Micro-Hardware PBR Macros — Windows/LEDs, `4×6` Orthogrid Locker, EVA Patio & Quad RCS / Umbilical

![Mk3 Lander Can Micro-Hardware PBR Macros](renders/p2_02_microhardware_pbr_macro.png)

---

## 3. Unified 3-Seat IVA PBR (`40` Live `.mu` Props), Clean Aft Ceiling, `Snacks 300/300` & Port Suit Locker

![Mk3 Lander Can IVA PBR and Gauges](renders/p2_03_iva_pbr_and_gauges.png)

---

## 4. Dedicated Legibility Audit — All 8 Crafted 3D OOPS Career Easter Eggs & Gauges

![Mk3 Lander Can 8 OOPS Easter Eggs Close-Ups](renders/p2_04_easter_eggs_closeup.png)
