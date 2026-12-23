# OOPS Aerospace — `Mk3 Lander Can` (`3.75 m`, 3 Crew)
## Locked Specification (Pure `3.75 m` Flat-Top Lander Can — Post Phase 1 Review)

**Part ID:** `oops_mk3_lander_can` | **VAB Title:** `Mk3 Lander Can`  
**Target Mod Folder:** `GameData/OOPS_Parts/Parts/mk3_lander/` (`[Mod: OOPS Aerospace]`, `VABOrganizer`: `Pods -> Landers`, CTT: `heavyLanders`)  
**Visual Lineage:** Nertea's `ReStock` (`Mk2 Lander Can`), `Near Future Spacecraft` (`Elara` / `Amalthea`), and `SSPXr` — broad, restrained ReStock White panels with deliberate structural color-blocking and real installed `NearFutureProps`/`HabTechProps`/`FreeIva` IVA props.

---

## 1. Locked Design Decisions

| Area | Locked Decision |
|---|---|
| **Vehicle Scope** | **Pure `3.75 m` Flat-Top Lander Can only** (`2.75 t` dry). NASA-SEV `Rover` variant, wheel arches, belly C-rails, bull-bar, roof drone-docking pad, and `2.50 m` rear Rover pass-through collar are **cut** so silhouette, windows, and proportions are 100% purpose-built for a squat heavy lander. |
| **Envelope & Proportions** | **`3.750 m` OD × `1.960 m` H (`H/D = 0.523`)** — squat, low-CG octagonal/cylindrical flat-top lander (`Z in [-0.980, +0.980 m]`, `node_stack_bottom` `3.75 m`, `node_stack_top` flush centered `2.50 m` / `3.75 m`-compatible docking hatch with broad `0.54 m`-wide flat annular roof deck for radial equipment). |
| **Lander Cockpit Windows** | **Clean ReStock / Nertea hull-conforming 3+2 Lander observation suite (zero indented pocket / zero rover greenhouse):** 3 upper trapezoidal cockpit windows (`center_brow` + upswept `port_brow`/`stbd_brow`) + 2 compact lower touchdown foot-view ports (`port_chin`/`stbd_chin`) following the smooth `3.75 m` cylinder naturally with slim `+14 mm` raised beveled dark-gunmetal cast bezels, shallow `22 mm` curved glass inset, and 1:1 IVA alignment. |
| **Exterior Finish & Segmentation** | **Single finish: genuinely matte `ReStock White`** (clean neutral off-white linear `(0.84, 0.85, 0.86)`, roughness `0.78`, low specular `0.19`, zero plasticky gloss or beige cast; cool light-grey `#C6C9C7` matte accent band, `#353940` gunmetal frames/collars, satin `7075` flanges, safety-yellow `#D9A726` grab rails & caution stripes). Broad uninterrupted hull panels with restrained structural seams. |
| **Exterior Hardware & B9 Toggle** | **(1)** Flush corner quad RCS pods (`16` jets, `1.5 kN`, `240/170 s`, crisp ReStock-density recessed pyrolytic-graphite pockets & smooth converging-diverging titanium De Laval bells + `RCS / Clean` `B9PartSwitch` toggle), **(2)** twin hinged side `ModuleCargoBay` CNC-orthogrid lockers (`1.20×1.12×0.47 m`, `1.26 m³`, `0°..108°` bi-fold doors + 8 stays), **(3)** aft recessed oblong EVA/`FreeIva` hatch + level `0°..90°` fold-out grated landing patio, yellow grab rails, serrated Duna boot-scraper & lower ladder, **(4)** compact flush dual-beam LED chin touchdown floodlights + 4-port color-coded ground umbilical bay. |
| **3-Seat IVA (`concept_03` & `concept_04`)** | Ribbed, `45°` diamond-quilted pressurized cabin matching the Lander windows & top/aft `FreeIva` hatches 1:1: low-slung center-forward `Pilot` seat peering through the downward-canted 3+2 landing suite, `+18 cm` stepped port `Scientist` & starboard `Engineer` stations, **real installed `NearFutureProps`/`HabTechProps`/`FreeIva`/`JSI`/`Squad` `.mu` props** (seats, live RPM MFDs, flight/RCS sticks, breaker panels, hatches, rails, lights), Port 2-bay EVA suit/helmet/boot locker, Starboard `Snacks` (`300/300`) dispenser + analog `Soil` gauge + magnetic tool shadow-board + sealed sample drawer, and all **8 crafted 3D OOPS career Easter eggs**. |
| **KSP Capability Balance** | `3` crew, `120` MP, `300` EC, `24 kNm` RW, `2`-crew multi-hop `ModuleProbeControlPoint`, `ModuleScienceContainer` (`Collect All`), `3` EVA inventory slots (`240 L`), `Snacks` (`300` / `0` Soil), `Up` / `Reversed` control points, `$6,400`. |

---

## 2. Reference Sheets

- Phase 1 Modular 5-Zone Review Gallery: [phase1_review.md](phase1_review.md)
- Original Phase 0 Concept Archive: [brainstorm.md](brainstorm.md) | [brainstorm_brief.md](brainstorm_brief.md)
