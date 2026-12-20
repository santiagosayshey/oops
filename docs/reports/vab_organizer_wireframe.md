# Proposal 2 — Balanced OOPS VAB/SPH Visual Wireframe

**Target Config:** Proposal 2 (`Balanced OOPS Taxonomy`) with dedicated **`SCANsat Scanners`** inside `Science`, **`0` parts in `Misc`**, and **`1,413 / 1,413`** active parts visible across stock tabs (all `73` previously hidden Feline/RealChute/KPBS parts restored).
**Status:** Design wireframe & feasibility audit only. Zero `GameData/` files modified.

---

## 1. Left Sidebar (`Filter by Function` — `22` Tabs Total, Down from `24`)

```text
+----------------------------------+
|  FILTER BY FUNCTION (22 tabs)    |
+----------------------------------+
|  [ 1] Pods                 ( 73) |  <- +Rover Cabs & +Base Command buckets
|  [ 2] Fuel Tanks           (214) |  <- +Plumbing; Size4_EngineAdapter moved out
|  [ 3] Engines              (142) |  <- Split LH2 vs LCH4, NTR vs FFT
|  [ 4] Control              ( 49) |  <- AR202 out of Misc
|  [ 5] Structural           (182) |  <- 19 -> 9 crisp buckets; 26 Misc fixed
|  [ 6] Robotics             ( 25) |  <- +P-G40M Wheel Mount & KAL-1000
|  [ 7] Coupling             ( 74) |  <- 10 Misc fixed (Feline/MMSEV/KPBS/SDHI)
|  [ 8] Payload              (125) |  <- +2 KPBS Snacks; 30 Misc fixed
|  [ 9] Aerodynamics         ( 99) |  <- 4 Misc fixed (Squad tails, SDHI shrouds)
|  [10] Ground               ( 48) |  <- +P-G40L in Rover Wheels, +3 RigidLegs
|  [11] Thermal              ( 38) |  <- SystemHeat heatLoops bug fixed
|  [12] Electrical           (100) |  <- +Wind Turbines (8 MMSEV)
|  [13] Communication        ( 36) |  <- Already 0 Misc
|  [14] Science              ( 59) |  <- +SCANsat Scanners (15), 0 Misc
|  [15] Utility              (123) |  <- +4 RealChute & +1 KPBS Greenhouse; 34 Misc fixed
|  [16] Cargo                ( 26) |  <- +6 KPBS/Feline inventory containers
|  --------------------------------|
|  [17] Parachutes (RC DLL)  ( 10) |  <- Built-in RealChute C# tab (unchanged)
|  ==== UNIFIED CCK SUITES (5) ====|
|  [18] Rovers               ( 85) |  <- FIXED: Feline + MMSEV + Stock/BG (was 66)
|  [19] Space Stations       (121) |  <- NEW: SSPXR + Benjee10 docks + Stock cores
|  [20] Planetary Bases      (119) |  <- NEW: KPBS + MMSEV Base + SSPXR base frames
|  [21] Life Support         ( 46) |  <- FIXED: +PT-M100G, Lynx CrewCabin, Domus
|  [22] EVA & KAS            ( 44) |  <- UPGRADED: KAS + Cargo + WBI arms + airlocks
+----------------------------------+
  REMOVED NOISY / BROKEN TABS (4):
  x Containers (dead 2-part SSPXR airlock tab)
  x NFLV (76-part single-mod duplicate)
  x SCANsat (18-part dup -> now Science / SCANsat Scanners)
  x FreeIva (350-part clutter — optional 1-line re-enable)
```

---

## 2. Major Stock Tab Drawer Wireframes (Real Exact Part Titles)

### `Pods` (`73` parts | `0` Misc)
```text
+-----------------------------------------------------------------------------+
| PODS (73)                                                   [Misc: 0]       |
+-----------------------------------------------------------------------------+
| v Command Pods / Capsules (12)                                              |
|   Mk1 Command Pod | Mk1-TMA 'Proteus' | Mk3B 'Pandora' | KV-1 'Onion'       |
|                                                                             |
| v Lander Cans (4)                                                           |
|   Mk1 Lander Can | Mk2 Lander Can | M.E.M. | Mk4-1 'Amalthea'               |
|                                                                             |
| v Aircraft & Spaceplane Cockpits (7)                                        |
|   Mk1 Cockpit | Mk1 Inline Cockpit | Mk2 Cockpit | Mk4 'Thunderhawk'        |
|                                                                             |
| v Probes & Drone Cores (25)                                                 |
|   Probodobodyne CHFR | Octo-Girder Guidance Unit | R-EX Guidance | Mk4 Core |
|                                                                             |
| v Rover Cabs, Cores & Seats (8)                                       [NEW] |
|   Planetside Exploration Vehicle Command Module | Lynx Cockpit |            |
|   Probodobodyne RoveMate | Probodobodyne REKT | EAS-1 External Command Seat |
|                                                                             |
| v Station Cores & Cupolas (10)                                              |
|   PPD-12 Cupola Module | PAS-8R 'Pier' Station Core | PMA-2 'Quay' | Vista  |
|                                                                             |
| v Planetary Base Command (7)                                          [NEW] |
|   PT-3A Command Node Module | PT-M100C Command Cabin |                      |
|   K&K Planetary Command Module | K&K Planetary Automated Control "HAL"      |
+-----------------------------------------------------------------------------+
```

### `Science` (`59` parts | `0` Misc — User Tweak Applied)
```text
+-----------------------------------------------------------------------------+
| SCIENCE (59)                                                [Misc: 0]       |
+-----------------------------------------------------------------------------+
| v Science Instruments (18)                                                  |
|   2HOT Thermometer | Mystery Goo™ Inline | Lynx Science Jr. |               |
|   K&K Science Container | SPRT Medium Scanning Arm                          |
|                                                                             |
| v Laboratories (7)                                                          |
|   Mobile Processing Lab MPL-LG-2 | PT-M100L Laboratory Module |             |
|   K&K Planetary Laboratory | Lynx Mobile Laboratory | PMA-4 'Nature' Lab    |
|                                                                             |
| v Orbital Greenhouses (Science) (6)                                         |
|   PAS-G 'G4RD3N' Hydroponics Cupola | PPD-F412M Hydroponics Module |        |
|   PXL-F15H Aquaculture Module | PXL-R4NCH-3R Hydroponics Module             |
|                                                                             |
| v Science Storage & Flight Computers (5)                                    |
|   Experiment Storage Unit | Experiment Return Unit | Lynx Sample Kanister | |
|   ER-7500 Computer Flight Unit | Kerbal Engineering System                  |
|                                                                             |
| v SCANsat Scanners (15)                                               [NEW] |
|   SCAN Been There Done That® | MS-1 / MS-2A / MS-R Multispectral Scanners | |
|   R-3B Radar Altimeter | SAR-X / SAR-C / SAR-L | VS-1 / VS-3 / VS-11        |
|                                                                             |
| v Resource & SpaceDust Scanners (8)                                         |
|   M4435 Narrow-Band Scanner | M700 Survey Scanner |                         |
|   CHROMA Imaging Spectrometer | PT-EDW1N Spectral Telescope                 |
+-----------------------------------------------------------------------------+
```

### `Ground` (`48` parts | `0` Misc)
```text
+-----------------------------------------------------------------------------+
| GROUND (48)                                                 [Misc: 0]       |
+-----------------------------------------------------------------------------+
| v Landing Legs & Stabilizers (21)                                           |
|   LTR-05 / LTR-1 / LTR-2 Rigid Struts | Falcon Landing Gear Large |         |
|   K&K "Bigfoot" Low Profile Landing-Leg | Lynx Stabilizer Leg | Lynx Skid   |
|                                                                             |
| v Rover Wheels (9)                                                          |
|   P-G40L Linear Rover Wheel | Lynx "Paw" Rover Wheel | Lynx "Talon" |       |
|   RoveMax Model M1 | TR-2L Ruggedized Vehicular Wheel | Rovemax Model S2-T  |
|                                                                             |
| v Landing Gear (Aircraft) (7)                                               |
|   LY-01 Fixed | LY-05 Steerable | LY-10 Small | K&K Attachable Landing Gear |
|                                                                             |
| v Base Frames & Stairs (11)                                                 |
|   BR-1 / BR-1B / BR-2 Adjustable Base Cradles | B-ST41R Extensible Stairway |
+-----------------------------------------------------------------------------+
```

### `Structural` (`182` parts | `9` Buckets, Down from `19` + `26` Misc)
```text
+-----------------------------------------------------------------------------+
| STRUCTURAL (182)                                            [Misc: 0]       |
+-----------------------------------------------------------------------------+
| v Adapters, Tubes & Multicouplers (36)                                      |
|   FL-A5 / Rockomax Adapters | E-Series Structural Tube |                    |
|   BZ-52 Radial Attachment Point | TVR-200 / TVR-300L Stack Adapters         |
|                                                                             |
| v Trusses, Truss Hubs & Truss Adapters (41)                                 |
|   Annular Modular Truss | Octo-Girder Segment | Modular Girder Hub |        |
|   Cubic-Family Strut | Octagonal Strut                                      |
|                                                                             |
| v Girders, Panels & Grip Pads (24)                                          |
|   M-1x1 / M-2x2 Structural Panels | SD-1x1 / SD-2x2 Panels | GP-004 GripPad |
|                                                                             |
| v Engine Mounts & Thrust Plates (17)                                        |
|   ER-L1 Lower Stage Engine Mount | Kerbodyne Engine Cluster Adapter Tank |  |
|   Glenn Leg Mount Large | Mk3 Engine Mount                                  |
|                                                                             |
| v Struts, Pylons & Launch Clamps (4)                                  [NEW] |
|   EAS-4 Strut Connector | TT18-A Launch Stability Enhancer |                |
|   Small Hardpoint | Structural Pylon                                        |
|                                                                             |
| v Station Structural (Tubes, Adapters & Hubs) (31)                          |
|   PAS-1/2/3 Pressurized Crew Tubes | PAS Flat Adapter | PPD-MULT Connector  |
|                                                                             |
| v Base Structural (Corridors, Adapters & Platforms) (21)              [NEW] |
|   K&K 4-ended / 6-ended Corridors | K&K Flatbed | PT-3S Octagonal Support | |
|   PT-S20 Hydraulic Jack Unit | PT-091A 1.25m to 0.9375m Adapter             |
|                                                                             |
| v Rover Chassis (1)                                                   [NEW] |
|   Planetside Exploration Vehicle Chassis                                    |
|                                                                             |
| v KAS Structural Hardware (7)                                               |
|   CH-1 Cable Hook | GP-20 Pylon | JS-1 Joint Socket | TB-60 Tow Bar         |
+-----------------------------------------------------------------------------+
```

### `FuelTank` (`214` parts | `0` Misc)
```text
+-----------------------------------------------------------------------------+
| FUEL TANKS (214)                                            [Misc: 0]       |
+-----------------------------------------------------------------------------+
| v Rocket Fuel (LF/Ox, Cryo-Switchable) (76)                                 |
|   FL-T800 | Kerbodyne S3-14400 | NFLV 5m/7.5m Tanks | K&K X720 | Lynx Tanks |
|                                                                             |
| v Spaceplane LF/Ox (Mk2 / Mk3) (15)                                         |
|   Mk2 Rocket Fuel Fuselage | Mk2 Bicoupler | 2.5m to Mk2 Adapter            |
|                                                                             |
| v Dedicated Cryogenic (LH2 / LCH4) (15)                                     |
|   H125-4 / H250-16 / H375-144 / H500-288 / H1000-1152 Cryogenic Fuel Tanks  |
|                                                                             |
| v Liquid Fuel (Jet / NTR) (22)                                              |
|   Mk0 / Mk2 LF Fuselage | Mk4 Extended Fuselage | Mk2A 100X | K&K LF Tank   |
|                                                                             |
| v Monopropellant (12)                                                       |
|   FL-R120 RCS Tank | FL-S1 RCS Tank | K&K RCS Container | MMSEV Sled        |
|                                                                             |
| v Ore & ISRU Storage (7)                                                    |
|   Large Holding Tank | Jumbo Holding Tank | K&K Ore / Small Ore Containers  |
|                                                                             |
| v Electric Propellants (Xe / Ar / Li) (33)                                  |
|   PB-X150 Xenon | K&K Xenon | A101/A102 Argon | LFR-01/LFR-08 Lithium       |
|                                                                             |
| v Nuclear Fuel (18)                                                         |
|   MF-0 Nuclear Fuel Drum | NTR-001 Fissionables | K&K / Lynx Nuclear Fuel   |
|                                                                             |
| v Fusion Fuel (6) & Antimatter Fuel (7)  [2 separate headers]               |
|   ST-412 / ST-824 Fusion Fuel Tanks || A-CY1-25 / A-CY1-5A Antimatter       |
|                                                                             |
| v Fuel Plumbing & Valves (3)                                          [NEW] |
|   FTX-2 External Fuel Duct | FTE-1 Drain Valve | RTS-1 Resource Transfer    |
+-----------------------------------------------------------------------------+
```

### `Engine` (`142` parts | `0` Misc)
```text
+-----------------------------------------------------------------------------+
| ENGINES (142)                                               [Misc: 0]       |
+-----------------------------------------------------------------------------+
| v Chemical LF/Ox Engines (43)                                               |
|   KR-1E-V 'Angora' | SuperDraco | K&K LV25 "Meerkat" | Lynx "Nudge"         |
|                                                                             |
| v Cryogenic Hydrolox (LH2/Ox) (9)                                     [NEW] |
|   CE-10 'Hecate' | CE-2X 'Ulysses' | CE-60 'Pavonis' | CE-60 'Tharsis'      |
|                                                                             |
| v Cryogenic Methalox (LCH4/Ox) (8)                                    [NEW] |
|   MR-1 'Compsognathus' | MR-4 'Iguanodon' | MR-8 'Allosaur' | 'Tyrannosaur' |
|                                                                             |
| v Solid Rocket Boosters (10)                                                |
|   F3S0 "Shrimp" | FM1 "Mite" | BACC "Thumper" | THK "Pollux"                |
|                                                                             |
| v Nuclear Thermal (NTR) (10)                                          [NEW] |
|   LV-N "Nerv" | LV-N410 'Cherenkov' | NV-10 'Eel' | NV-100 'Neptune'        |
|                                                                             |
| v Fusion, Pulse & Antimatter (FFT) (15)                               [NEW] |
|   JP-10 'Impulse' | A-134NG 'Casaba' | A-7007 'Dirac' | A-834M 'Frisbee'    |
|                                                                             |
| v Air-Breathing, Props & Hover (24)                                         |
|   CR-7 R.A.P.I.E.R. | AE-1 B.R.O.A.D.S.W.O.R.D. | Lynx "Scarab" / Boat      |
|                                                                             |
| v Monopropellant Engines (7)                                                |
|   O-10 "Puff" | 96-8S 'Hummingbird' | LV-601 OME | KJ-10b "Viking"          |
|                                                                             |
| v Electric (Ion & Plasma) (16)                                              |
|   IX-6315 "Dawn" | FI-1124 'HI-SNAP' | FI-2154 'Jewel-4' | GW0101 'Gyro-1'  |
+-----------------------------------------------------------------------------+
```

### `Utility` (`123` parts | `0` Misc)
```text
+-----------------------------------------------------------------------------+
| UTILITY (123)                                               [Misc: 0]       |
+-----------------------------------------------------------------------------+
| v Parachutes (Stock, RealChute & SDHI) (10)          [+4 RealChute inline!] |
|   RealChute Cone / Double / Radial / Stack | Mk16 / Mk25 | SDHI ParaDock    |
|                                                                             |
| v Launch Escape Systems (LES) (3)                                     [NEW] |
|   Launch Escape System | Launch Escape System Jr. | SDHI Launch Abort Sys   |
|                                                                             |
| v Crew Cabins & Transport (7)                                               |
|   MK2 Crew Cabin | Mk4 Crew Cabin | PPD-10 Hitchhiker | Lynx CrewCabin      |
|                                                                             |
| v Station Habitats, Centrifuges & Airlocks (27)                             |
|   CAF-5 'Doughnut' | CAF-10 'Bagel' | PAF-1A 'Volleyball' | SCATTER-1       |
|                                                                             |
| v Base & Rover Habitats, Nodes & Airlocks (15)                        [NEW] |
|   PT-3B Habitation | PT-M100H Hab | K&K Habitat MK1/MK2 | Lynx Rear Airlock |
|                                                                             |
| v Base Greenhouses & Logistics (5)                                    [NEW] |
|   PT-M100G Hydroponics | K&K Planetary Greenhouse | K&K Greenhouse Cont. |  |
|   PT-M025S / PT-M100S Logistics Modules                                     |
|                                                                             |
| v ISRU & Resource Harvesters (18)                                           |
|   Convert-O-Tron | PK-1 'Vulcan' Smelter | Whirlijig | K&K Drill / ISRU     |
|                                                                             |
| v Ladders, Stairs & Railings (9)  |  Lights & Bumpers (8)                   |
|   K-500 Staircase | K-100 Rails | Lynx Ladder || MU-45 Spot | Illuminator   |
|                                                                             |
| v KAS, Arms & Rover Joints (6)    |  Flags, Decals & Cameras (15)           |
|   HG-02 Hook | HP-01 Harpoon | Konstruction Krane || CDL-1 | JSI Camera     |
+-----------------------------------------------------------------------------+
```

### `Payload` (`125` parts), `Electrical` (`100` parts), `Thermal` (`38` parts)
```text
+-----------------------------------------------------------------------------+
| PAYLOAD (125)                                               [Misc: 0]       |
+-----------------------------------------------------------------------------+
| v Fairings (7)                AE-FF0 / AE-FF1 / AE-FF1.5 / AE-FF4 (5.0m)    |
| v Service Bays (18)           Trunk | Lynx Service Bay | Mk4 / E-Series Bay |
| v Cargo Bays & Garages (34)   CRG-120 Mk4 | ECR-1 | K&K Garage | Lynx Bays  |
| v Probe Buses (26)            Probodobodyne ADPT / CHFR / RKT Probe Buses   |
| v Containers & Flatbeds (31)  KRDA-O200 | K&K Modular 2X/4X/6X | Lynx Flat  |
| v Life Support / Snacks (9)   Radial / S-500/1500/4500 Tin | K&K/Lynx LS    |
+-----------------------------------------------------------------------------+

+-----------------------------------------------------------------------------+
| ELECTRICAL (100)                                            [Misc: 0]       |
+-----------------------------------------------------------------------------+
| v Batteries (16)              Z-32K | B-12K | Z-25 | Lynx EC Kanister       |
| v Solar Panels (47)           Gigantor XL | K0x7-FR 'Imager' | PT-Z100S     |
| v Wind Turbines (8)     [NEW] TRB-0H1 / TRB-0H2 / TRB-0H3-A / TRB-100       |
| v Fuel Cells (6)              Fuel Cell | NH-24 APU | K&K / Lynx Fuel Cells |
| v Capacitors (5)              CAP-101 | CAP-106 | CAR-1.6K | CAR-8K         |
| v RTGs (5)                    PB-NUK | PB-NUK-II | PB-NUK-III | PB-ACK      |
| v Nuclear/Fusion Reactors(11) MN-1 'SNAK' | MX-1 'Garnet' | FX-2 | K&K Nuc  |
| v Power Distribution (2)      BGP-400 Pylon on Steroids | Lynx Engine Hold  |
+-----------------------------------------------------------------------------+

+-----------------------------------------------------------------------------+
| THERMAL (38)                                                [Misc: 0]       |
+-----------------------------------------------------------------------------+
| v Heat Shields (9)            Heat Shield 0.625–3.75m | SDHI 2.5m | K&K     |
| v Deployable Radiators (11)   Thermal Control System | DF-3.25K / GR-1125   |
| v Static Radiators (14)       Radiator Panel | EF-1K | PT-Z100R | Lynx Rad  |
| v Cooling Loops/Exch (4)[FIX] PX-1F (heatLoops!) | PK-15 | EBR-250/1000     |
+-----------------------------------------------------------------------------+
```

*(Remaining 6 compact stock tabs — all `0` Misc: `Coupling` `74`, `Aero` `99`, `Control` `49` [AR202 -> Autopilot], `Communication` `36`, `Cargo` `26` [+6 KPBS/Feline storage], `Robotics` `25` [+`P-G40M` & `TM-10M` -> Rover & Base Actuators, +`KAL-1000` -> Robotic Controllers].)*

---

## 3. Five Unified CCK Suite Wireframes (Auto-Sorted by `VABOrganizer` `(CategoryPriority, Priority)`)

```text
+-----------------------------------------------------------------------------+
| [18] CCK: ROVERS (85 parts — Feline + Planetside MMSEV + Stock/DLC/NFE)     |
+-----------------------------------------------------------------------------+
| v Rover Cabs, Cores & Seats (8)     MMSEV Command | Lynx Cockpit | RoveMate |
| v Fuel Tanks (7)                    Lynx Tanks (5) | MMSEV Sled | Lynx Nuc  |
| v Engines (5)                       Lynx "Nudge"/"Whisker" | Hover/Boat (3) |
| v Rover Chassis (1)                 Planetside Exploration Vehicle Chassis  |
| v Rover & Base Actuators (1)        P-G40M Rover Wheel Actuating Mount      |
| v Coupling & Grapples (8)           Lynx Hitches/Docks (6) | MMSEV Grapple  |
| v Payload, Flatbeds & LS (18)       Lynx Bays/Flatbeds/LS Bags & Canisters  |
| v Rover Wheels (9) & Legs (2)       P-G40L | Paw/Talon | RoveMax M1/TR-2L   |
| v Electrical & Thermal (7)          Lynx Solar/EC/FuelCell/Radiator         |
| v Science (7)                       CRSY/SPRT/OP-E Arms | Lynx Lab/Sci Jr.  |
| v Utility & Cargo (12)              MU-45 Spot | Lynx Cabin/ISRU/SEQ-A/QT   |
+-----------------------------------------------------------------------------+

+-----------------------------------------------------------------------------+
| [19] CCK: SPACE STATIONS (121 parts — SSPXR + Benjee10 Docks + Stock Cores) |
+-----------------------------------------------------------------------------+
| v Station Cores & Cupolas (10)      PAS-8R 'Pier' | PMA-2 | PPD-12 Cupola   |
| v Station Structural (34)           PAS/PMA/PPD/PXL Tubes, Adapters & Hubs  |
| v Docking Ports & Crew Tubes (19)   C-100 APAS/NDS/CBM | Clamp-O-Trons | EX |
| v Service Bays & Cargo (19)         PPD-TRUSS Storage | KRDA-O200–T1600     |
| v Science, Labs & Greenhouses (11)  MPL-LG-2 | PMA-4 'Nature' | PAS-G/PXL-F |
| v Station Habs & Centrifuges (28)   CAF-5 'Doughnut' | CAF-10 'Bagel' | Hab |
+-----------------------------------------------------------------------------+

+-----------------------------------------------------------------------------+
| [20] CCK: PLANETARY BASES (119 parts — KPBS + MMSEV Base + SSPXR Frames)    |
+-----------------------------------------------------------------------------+
| v Planetary Base Command (7)        PT-3A Node | PT-M100C | K&K Command/HAL |
| v Base Fuel & Landing Engine (11)   K&K X720/Ore/RCS/Nuc | K&K "Meerkat"    |
| v Base Structural (21) & Drive (1)  K&K Corridors/Flatbed | PT-3S | PT-S20  |
| v Base Coupling (4)                 PD-0625 Port | K&K Docks & Separator    |
| v Garages, Racks & Snacks (16)      K&K Garages (7) | Modular Storage | LS  |
| v Ground Frames, Legs & Stairs (14) BR-1/2 Cradles | B-ST41R | K&K Bigfoot  |
| v Thermal & Electrical (14)         TRB Wind Turbines (8) | PT-Z100S/R | K&K|
| v Base Labs & Science (3)           PT-M100L Lab | K&K Lab & Science Cont.  |
| v Base Habs, Greenhouses & ISRU(24) PT-M100H/G | K&K Habs/Greenhouse/ISRU   |
| v Base Cargo Inventory (4)          K&K Storage & Parts Containers          |
+-----------------------------------------------------------------------------+

+-----------------------------------------------------------------------------+
| [21] CCK: LIFE SUPPORT (46 parts — All Snacks, Recyclers & Greenhouses)     |
+-----------------------------------------------------------------------------+
| v Command (1)                       Mk3 Cockpit (Snacks recycler)           |
| v Life Support & Snacks Storage (9) Radial / S-500/1500/4500 | K&K | Lynx   |
| v Labs & Orbital Greenhouses (7)    MPL-LG-2 | PAS-G | PPD-F412M | PXL-F15H |
| v Crew Cabins & Station Habs (26)   Hitchhiker | Lynx Cabin | CAF-5/10 Habs |
| v Base Greenhouses (3)              PT-M100G Hydroponics | K&K Greenhouses  |
+-----------------------------------------------------------------------------+

+-----------------------------------------------------------------------------+
| [22] CCK: EVA & KAS (44 parts — KAS + Cargo + Arms + EVA Airlocks)          |
+-----------------------------------------------------------------------------+
| v Fuel Transfer (1)                 RTS-1 Resource Transfer Station         |
| v KAS & Flex Corridors (8)          CH-1 | GP-20 | JS-1 | TB-60 | K&K Flex  |
| v KAS Winches & Power (3)           W-50 / HW-80 Winches | BGP-400 Pylon    |
| v EVA Airlocks, Hooks & Arms (6)    SCATTER-1 | HG-02/HP-01 | WBI Arm/Krane |
| v Cargo Storage & Deployables (26)  SEQ-A/QT | K&K Inv | BG Science | EVA   |
+-----------------------------------------------------------------------------+
```

---

## 4. Mod Logo / Icon Badges & RMB Mod-Source Tagging Feasibility (Ground Truth)

### 4.1 Does `VABOrganizer` Support Mod Logos or Custom Badges on Part Thumbnails?
**No.** Direct inspection of `GameData/VABOrganizer/Plugins/VABOrganizer.dll` and `bulkheadProfiles.cfg` confirms:
- `VABOrganizer`'s `PatchEditorPartIcon` / `CreatePartTag` pipeline **only** reads `bulkheadProfiles` and maps them to `ORGANIZERBULKHEAD` (`Size`, `Label`, `Color`) to draw small colored diameter/profile tags (`1.25m`, `2.5m`, `srf`, `Mk2`, `hex`).
- It has **zero** mod-logo, agency-icon, or secondary text badge support on part thumbnails.
- Putting a mod logo or icon badge directly on VAB part thumbnails **requires a C# plugin** hooking `KSP.UI.Screens.EditorPartIcon` (e.g., `Janitor's Closet`, `PartInfo` / `PartInfoInPAW`, or a small custom Harmony plugin).

### 4.2 What IS Cleanly Possible via Pure ModuleManager `.cfg` (Zero New DLLs)?
1. **RMB Extended Info Tooltip (`@description` RichText footer — RECOMMENDED):**
   - KSP's VAB/SPH RMB extended tooltip renders `part.description` with Unity RichText (`<color=#...>`, `<b>`).
   - A generated `:FINAL` MM patch in `GameData/OOPS_Patches/` can append a crisp colored footer to every non-stock part's `description` — e.g.:
     `\n\n<color=#8ecae6><b>[Mod: Planetside Exploration Technologies]</b></color>`
   - **Verified pros:** Zero DLLs, zero breakage to `Filter by Manufacturer`, instantly visible on RMB hover/click in VAB/SPH and R&D, and also makes mod names directly searchable in stock/QuickSearch search bars.
   - **Limitation:** Does not render on the thumbnail itself (only in the hover/RMB info card).
2. **Do NOT mutate `manufacturer`:**
   - Although `manufacturer` appears right under the part title in the RMB card, KSP's `Filter by Manufacturer` sidebar mode groups parts by exact `manufacturer` string (and agency logos are matched by `manufacturer`). Modifying `manufacturer` breaks manufacturer filtering and hides agency icons.
3. **Optional C# Upgrade Path (if thumbnail icons are wanted later):**
   - CKAN mods like **`PartInfo`** (adds clean `[Mod: ...]` + internal part name + `.cfg` path directly into the RMB tooltip automatically for every mod without an MM list) or **`Janitor's Closet`** (adds mod-filter & hover mod-name readout) work alongside `VABOrganizer`. A custom thumbnail corner badge would require a tiny bespoke Harmony DLL.
