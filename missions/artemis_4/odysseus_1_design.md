# Odysseus 1 — Jool-Ready DRA 5.0 Nuclear Mothership Design Sheet

Canonical blueprint: [odysseus_1.json](file:///home/schau/code/ksp/docs/blueprints/odysseus_1.json) (`99` parts, `55.17 m` tall, `5.0 m` core, `$787,908`, **100% unlocked parts**). Evolved directly from saved craft `VAB/Odysseus 1\``, launching **100% fuelled** on a single **Titan 2** (`131.37 t` wet vs `150 t` cap, `+18.63 t` margin), berthing at **Olympus Station** via its starboard `3.75 m` Grande port, and carrying **Phoebe 4** (`44.22 t`) axially nose-to-nose on the `CRV-6` lifeboat.

## Why Axial Nose Docking (Not an Internal Hinged Hangar)
- **Measured `Phoebe 4` Stowed Envelope:** `4.60 m` max diameter (`2.301 m` radius at stowed `ALR-37` legs and `4× XR-175` radiators) × `7.05 m` height (`-0.257 m` Terrier bells to `+6.796 m` nose docking port).
- **Fairing & Hinge Risk:** Adding `+0.35 m` radial clearance requires a `5.30 m` inner / `~6.8 m` outer truss cage (`~8.3 m` tall), overflowing Titan 2's `5.0 m` fairing. Because heavy `G-32W` hinges are locked (`Experimental Actuators`), putting a single `0.10 t` `G-12L` hinge in the `1,540 kN` primary thrust path under `~36 t` of crewed Hab + `CRV-6` is an unacceptable no-revert buckling/Kraken hazard.
- **Chosen Architecture:** Authentic NASA DRA 5.0 **zero-hinge pressurized saddle truss** (`Octo-Girder Pressurized Truss Mini`) with `Phoebe 4` docked axially to `CRV-6`'s `1.25 m` nose port — zero lateral center-of-mass offset, full autostrut rigidity under `1,540 kN` burns, and a straight interior crew tunnel into `Phoebe 4`.

## Architecture (Tail to Nose)
- **Aft Nuclear Bay (`y = 0.0–9.9 m`):** Preserves `NV-GX 'Emancipator'` (`1,540 kN`, `2,850 s`, `16.0 t` w/ `160 u` Enriched Uranium) -> inverted `Kerbodyne SKLE-2-3` -> inverted white `NR-AD-6400` switched to **Hollow** to house `MX-1 'Garnet'` (`200 EC/s`, `700 kW @ 750 K`) cleanly on centerline (`+64 cm` above Emancipator piping, `+88 cm` radial clearance, zero clipping).
- **Twin Gold-Foil Hydrogen Core + Mid-Ship Ring (`y = 9.9–34.4 m`):** Aft **`H500-576`** (`432k u` LH2) + white **`T-50 Structural Tube`** (`Medium-Short`, `1.875 m`) + forward **`H500-288`** (`216k u` pure LH2, **fixed** from `LH2/Ox` dead oxidizer) = **`648,000 u` (`45.91 t`) pure liquid hydrogen** (`32.4 EC/s` cryo cooling = `16%` Garnet throttle). Inside the `T-50` bore sit **ROOT `RC-XL001`** (`ModuleCommand` fixed), `Z-10K` (`18,900 EC` ship bus), and `2× Large RW` (`160 kNm` total); externally sit the `3×` curved `Cubic-Strut` booms + `G-01L` hinges + **`3× RA-100`** (`228G` combined Jool relay, **fixed** from 2-of-3 to symmetric 3-fold).
- **DRA 5.0 Pressurized Saddle Truss (`y = 34.4–38.6 m`):** `NR-AD-CAP` -> `PXL-PPD` -> `Octo-Girder Pressurized Adapter` -> hollow `Octo-Girder Pressurized Truss Mini` (carrying `2× OKEB-4R` circular backup solar wings on `±Z`, `Communotron 88-88` direct dish, and `2× 16-S` omnis) -> mirrored adapters.
- **Forward Hab, Jool Logistics & CRV-6 (`y = 38.6–55.2 m`):** `3× S-4500` (`13,500` mothership / `13,850` total Snacks -> `1,500` Kerbin days / `3.5 yr` for 6 crew or `3,000` days / `7.0 yr` for 3 crew at 50% recycling), `PXL-3 'Asylum'` Storm Cellar (`6` seats, 6-crew `SoilRecycler`, `1,000 u` MonoPropellant RCS tank), `PXL-2 'Fate'` Lab, `PXL-10 'Harbour'` Bridge, starboard `+X` `PXL-AR` + `3.75 m` `Grande` Olympus berth (`+18.3 m` above comms booms, `90°` clear of radiators), balanced forward/aft `RV-105x5` quads, and nose Duna/Jool-grade `CRV-6` (`1,800` full ablator, `4× 96-8S`, staggered `PRS` chutes, `2×` science vaults, nose `1.25 m` `Phoebe 4` port).
- **Optional `Orbital Megastructures` Swap (`1,500` sci; `292` sci short):** If unlocked before building, drop in the `5 m` `Annular Modular Truss` in place of the `Octo-Girder` saddle and swap the `3.75 m` `PXL` hab modules for the `5 m` white `SDV-2 'Atlas'` hab without changing the aft nuclear core or `CRV-6` nose.

## Dual-Loop SystemHeat Assignment (Keep Strictly Separate in VAB)
| Loop | Temperature | Heat Source | Radiators | Rejection vs Load | Placement |
|---|---:|---|---|---|---|
| **Loop 0 (Engine)** | `1,400 K` nom | `NV-GX 'Emancipator'` (`3,500 kW`) | **`8× XR-500`** (`4` `+Z`, `4` `-Z`) | **`4,000 kW`** vs `3,500 kW` (`+14.3%`) | Along `H500-576` (`2.6 m` pitch, `90°` clear of `+X` berth) |
| **Loop 1 (Power)** | `750 K` nom | `MX-1 'Garnet'` (`200 EC/s`, `700 kW`) | **`2× XR-500`** (`1` `+Z`, `1` `-Z`) | **`750 kW`** vs `700 kW` (`+7.1%`) | Flush on `NR-AD-6400` `±Z` cone beside `Garnet` |

## Mass, Delta-v & Mission Budget (`648k` vs `432k` Tank Trade)
| Configuration | Wet Mass | Propellant | Vac Delta-v | Kerbin / Duna TWR | Mission Margin |
|---|---:|---|---:|---:|---|
| **Odysseus 1 Solo** | `131.37 t` | `45.91 t` LH2 (`648k u`) | **`12,017 m/s`** | `1.20` / `4.00` | `+18.63 t` under Titan 2 `150 t` full wet; `7.2 cm` CoM shift |
| **Full Stack (+Phoebe 4)** | `175.60 t` | `45.91 t` LH2 (`833 s` burn) | **`8,471 m/s`** | `0.89` / `2.98` | Upgrades `2× H500-288` (`6,227 m/s`) by **`+2,244 m/s`** |
| **Artemis 4 (Mun Shakedown)** | `175.60 t` | Burns `11.3 t` (`25%`) | `1,850 m/s` req | `0.89` / `5.47` (Mun) | Returns to Olympus with **`6,621 m/s`** left |
| **Duna + Ike Round-Trip** | `175.60 t` | Burns `21.2 t` (`46%`) | `3,600 m/s` req | `0.89` / `2.98` | **`4,871 m/s`** reserve (`Phoebe 4` mines Ike) |
| **Jool Multi-Moon Tour** | `175.60 t` | Burns `34–40 t` (`74–87%`) | `6,000–7,200 m/s` | `0.89` / `0.36` (Tylo) | **`1,271–2,471 m/s`** reserve (propulsive or Tylo assist) |
| **CRV-6 Lifeboat (Solo)** | `14.91 t` | `1,080 MP` + `1,800` Ablator | **`667 m/s`** | `2.84` (axial) | Direct Duna/Jool-return Kerbin entry |

## VAB Build & Pre-Launch Checklist
1. **Fixes From `VAB/Odysseus 1\``:** Set **ROOT** to `RC-XL001` (inside `T-50` `Medium-Short` w/ `Z-10K` & `2× Large RW`), upgrade Tank #1 to `H500-576`, switch Tank #2 (`H500-288`) from `LH2/O` to **pure `LH2`** (`Foil`), and add the missing **3rd `RA-100` (`Compact`)** on boom #3 for `0.00 m` lateral balance.
2. **Aft Reactor Bay:** Switch inverted `NR-AD-6400` to `White` + `Hollow`, hang `MX-1 'Garnet'` (`Compact`, `0%` power at launch) from its inner top node, and autostrut (`Grandparent`) across `Emancipator -> SKLE-2-3 -> NR-AD-6400` and the `Octo-Girder` saddle truss.
3. **SystemHeat Loops:** Verify **Loop 0 = Emancipator + 8× `H500-576` XR-500** and **Loop 1 = Garnet + 2× `NR-AD-6400` XR-500** (`0` cross-loop links). Retract all `10× XR-500`, `2× OKEB-4R`, `88-88`, and fold `3× G-01L` comms booms inside the Titan 2 fairing.
4. **Supplies, Crossfeed & Staging:** Set `3× S-4500` to `Snacks` (`4,500 u` each), `PXL-3 'Asylum'` to `MonoPropellant` (`1,000 u`), `Amalthea` to `375mHoles` (`0` internal ablator), `HeatShield3` to `1,800 u` (shroud OFF). Disable crossfeed on `CRV-6` nose port, `TD-37`, and starboard `Grande` berth; keep `4× 96-8S` shut down during mothership burns.
5. **Staging & Orbit Activation:** Stage 0 = `PRS` Mains, Stage 1 = `PRS` Drogues, Stage 2 = `CRV-6` `TD-37` + `4× 96-8S` (bound to Abort AG), Stage 3 = `Emancipator`. In orbit: deploy Loop 1 radiators (`2× XR-500`), bring `Garnet` to `~25%` (`50 EC/s`), deploy Loop 0 wings (`8× XR-500`), circular solar wings, and lock the `3× G-01L` comms hinges deployed.
