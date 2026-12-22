# OOPS Aerospace — `Mk3 Lander Can` (`3.75 m`, 3 Crew)
## Locked Phase 0 Specification (Queued Behind `RHF` Rollout)

**Part ID:** `oops_mk3_lander_can` | **VAB Title:** `Mk3 Lander Can`  
**Target Mod Folder:** `GameData/OOPS_Parts/Parts/mk3_lander/` (`[Mod: OOPS Aerospace]`, `VABOrganizer`: `Pods -> Landers`, CTT: `heavyLanders`)  
**Visual Lineage:** Nertea's `ReStock` (`Mk2 Lander Can`), `Near Future Spacecraft` (`Elara` / `Amalthea`), and `SSPXr` — maximum exterior and IVA micro-detail focused on a single cohesive **ReStock White** finish.

---

## 1. Locked Design Decisions (Post-Brainstorm Review)

| Area | Locked Decision |
|---|---|
| **Chassis Variants (`B9PartSwitch`)** | **`2` variants only:** `Lander` (`2.75 t` dry) and `Rover` (`2.65 t` dry). `Stripped Ascent` cut. |
| **`Lander` Top Geometry** | **Flat-topped `3.75 m` octagonal/cylindrical lander can** — NOT a conical `3.75 m -> 2.5 m` adapter. Full flat `3.75 m` upper utility roof deck with a centered flush docking hatch (`2.5 m` / `3.75 m` stack-compatible top node) and ample flat roof deck space for radial equipment. |
| **`Rover` Variant** | NASA-SEV-style sloped panoramic expedition cab (per `concept_01` Panel 2 & `concept_05`), twin longitudinal C-channel chassis rails, armored wheel-arch mounting flats, bumper LED headlights, flat `2.5 m` rear bulkhead with `FreeIva` pass-through hatch, and flat `2.5 m` roof coaxial scout-drone dock/charging pad. |
| **Exterior Finish** | **Single finish: `ReStock White`** (`#E5E6E3` matte-satin composite, `#353940` gunmetal structural frames, satin `7075` collars, yellow/black caution stencils). No `Dark Thermal` / `Gold MLI` swaps — maximizes baked `2048×2048` exterior texel density and detail. |
| **Exterior Micro-Hardware (`concept_02`)** | Keep all 5 hero assemblies in full 3D Blender detail: **(1)** flush corner quad RCS blocks (`16` jets, `1.5 kN`, `240/170 s`, dark pyrolytic-graphite blast shields + optional `RCS / Clean` B9 toggle), **(2)** twin hinged side `ModuleCargoBay` instrument lockers (`Lander` mode), **(3)** recessed EVA hatch + fold-out grated landing porch, yellow grab-bars & Duna boot-scraper, **(4)** recessed dual-beam LED landing/rover floodlights & color-coded umbilical service panel, **(5)** roof coaxial drone-dock & charging pad. |
| **Unified 3-Seat IVA (`concept_03` & `concept_04`)** | **One shared pressurized cabin shell and window layout matching BOTH `Lander` and `Rover` modes 1:1:** center-forward low-slung `Pilot` seat peering through the downward-canted 3-pane brow + twin lower chin touchdown windows, stepped `+22 cm` port `Scientist` and starboard `Engineer` stations, `MAS`/`RPM` dual MFDs, `SSPXr`-style backlit switch banks & overhead breakers, `FreeIva` top + aft hatches, EVA suit locker, bolted `Snacks` (`300/300`) dispenser + `Soil` gauge, magnetic tool board, sealed sample drawer, and all 8 OOPS career inside jokes (`NO REVERTS — CHECK STAGING`, `CHECK KER dV BEFORE BURN`, `IF IN DOUBT: hand_over()`, guarded `DO NOT TOUCH MECHJEB` switch, `DUNA SOIL — NOT SNACKS (Ares 3)` jar, `Hestia 1` / Minmus / Duna Polaroids, `CapCom Approved` mug, `WAIT FOR COMMS` duct-taped checklist). |
| **KSP Capability Balance** | `3` crew, `120` MP, `300` EC, `24 kNm` RW, `2`-crew multi-hop `ModuleProbeControlPoint` (local rover-to-drone flight during Kerbin blackout), `ModuleScienceContainer` (`Collect All`), `3` EVA inventory slots (`240 L`), `Snacks` (`300` / `0` Soil), `Up` / `Forward (Rover)` / `Reversed` control points, `$6,400`. |

---

## 2. Reference Brainstorm Sheets

- Full visual gallery: [brainstorm.md](brainstorm.md)
- Detailed mechanical & IVA coordinates: [brainstorm_brief.md](brainstorm_brief.md)
- Next step (after `RHF` Phase 3–4 completes): **Phase 1 Blender 3D blockout** (`Lander` flat-top `3.75 m` + `Rover` shared-core geometry, side locker & EVA porch kinematics, flush corner quad RCS blocks, and unified 3-seat IVA shell alignment check).
