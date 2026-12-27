# Olympus Station — Nuclear Servicing Module Design

## Purpose & Role
Permanent `~17.1 t` orbital nuclear fuel depot and reprocessing module for **Olympus Station**. It stores fresh enriched uranium, recycles depleted fuel from **Odysseus 1** and **Phoebe 4** between interplanetary campaigns, and carries its own reactor and radiator loop so orbital night eclipses never starve the reprocessor or the station's cryogenic fuel cooling.

## Hardware Stack & Mass Budget (Aft Dock -> Fore Tip)

| Part (VAB Title) | Qty | Length | Wet Mass | Role / Thermal & Power Specs |
|---|---:|---:|---:|---|
| Clamp-O-Tron Docking Port Sr. | 1 | `0.29 m` | `0.20 t` | Aft `2.5 m` station & cargo-bay berth (crossfeed OFF) |
| RC-L01 Remote Guidance Unit | 1 | `0.38 m` | `0.50 t` | Autonomous docking guidance (`4,000 EC`, `1.5 kNm` RW) |
| Z-4K Rechargeable Battery Bank | 1 | `0.25 m` | `0.20 t` | `4,000 EC` buffer (`8,000 EC` total for startup & docking) |
| Advanced Reaction Wheel Module, Large | 1 | `0.50 m` | `0.20 t` | `30 kNm` slew torque for low-propellant docking alignment |
| Whirlijig Nuclear Reprocessor | 1 | `2.33 m` | `8.75 t` | `200 EC/s`, `175 kW @ 700 K`; `320 u` internal U / waste buffers (empty) |
| Rockomax Brand Adapter 02 | 1 | `0.38 m` | `0.08 t` | Compact `2.5 m -> 1.25 m` structural transition |
| MF-1 Nuclear Fuel Drum | 1 | `0.78 m` | `4.11 t` | `300 u` Enriched Uranium (`0.82 t` dry; ~2 full `160 u` Emancipator fills) |
| MX-1 'Garnet' Fission Reactor | 1 | `2.47 m` | `0.88 t` | `0.55 t` dry + `30 u` U; dedicated `200 EC/s`, `700 kW @ 750 K` |
| XR-500 High Temperature Heat Radiator | 3 | *radial* | `0.86 t` | `3 × 350 kW = 1,050 kW @ 700 K` (Loop 0 total: `875 kW`, `+20%` margin) |
| Tug Kit (`4×` Stratus-V Cylindrified, `8×` RV-105x5, `2×` Communotron 16-S, `2×` OX-STAT) | 14 | *radial* | `1.36 t` | `200 u` monopropellant (`~112 m/s` RCS), keep-alive solar & comms |
| **Total (24 parts)** | — | **`7.38 m`** | **`17.14 t`** | **Hardware ~$750k–$850k** (loaded U) + **`$10.3k` Helios 2 net flight** |

## Helios 2 Cargo Bay Fit & Olympus Station Berthing
- **Cargo Bay Envelope:** **Helios 2** carries up to `40 t` inside its continuous `14.38 m` L × `6.47 m` W × `3.80 m` H dual cargo bay (`$10.3k` net runway-to-runway flight). This module uses `43%` of payload mass and `51%` of bay length (`7.38 m`).
- **Radiator Clocking Rule (Critical):** Each stowed `XR-500` protrudes `0.655 m` off the `2.5 m` Whirlijig body. Mounting radiators on both top and bottom would span `3.81 m` and clip the `3.80 m` bay ceiling. Mount the `3× XR-500` in a horizontal T-layout (`+X`, `-X`, and dorsal `+Y`) — stowed size **`7.38 m` L × `3.81 m` W × `3.16 m` H** (`+2.66 m` width and `+0.64 m` height clearance). Mount the `4×` monopropellant tanks along the `±X` flanks and keep radiators retracted until docked.
- **Thermal Loop Setup:** Assign the `MX-1 'Garnet'` (`700 kW @ 750 K`), `Whirlijig` (`175 kW @ 700 K`), and `3× XR-500` (`1,050 kW @ 700 K`) to a single isolated SystemHeat **Loop 0**. Keep the reactor shut down inside Helios 2 and start it only after docking and extending all three radiators.
- **Free Olympus Station `2.5 m` Ports:** Olympus has **6 free `2.5 m` Clamp-O-Tron Sr. ports** — `4` aft-facing ports on the propellant depot arms (`M14` LFO, `M15` pure liquid hydrogen, `M16` methalox, `M17` hydrolox) plus `2` outboard ports on the Snack Pantries (`M09`/`M10`).
- **Recommended Berth:** Dock to the **aft-facing `2.5 m` port on the `M15` liquid hydrogen arm**. This keeps nuclear heat and radiators clear of the crew habitation spine and solar arrays while sitting directly beside **Odysseus 1**'s refueling berth.

## Level-3 Engineer Transfer Rule & Promotion Plan
- **Hard Game Rule:** Enriched Uranium and Depleted Fuel transfers between tanks, reactors, nuclear engines, and the Whirlijig require a **Level-3 (3-star) Engineer** (`16 XP` minimum) aboard the docked vessel, with the target reactor or engine shut down and cooled.
- **Current Roster Gap:** **Bill Kerman** is Level 2 at **`13.25 XP`** (`2.75 XP` short of Level 3 — he already has Kerbin, Mun, and Minmus flags, so Artemis 4 will not add Mun XP). All five engineers currently aboard Olympus Station are Level 1.
- **Promotion Flight Plan:** Fly Bill on a brief dip just outside Kerbin's `84,159 km` sphere of influence into **Solar Orbit** (`+6 XP` -> **`19.25 XP`, Level 3**) and immediately burn back to Kerbin/Olympus (a few days round-trip, `~1,000–1,200 m/s` in a lightweight capsule or `Odysseus 1` itself).
- **Exact Timing:** Uranium transfers are **not needed before Artemis 4** — Odysseus 1 launches full (`160 u` uranium) and burns only `~18 u` during the Mun shakedown. Schedule Bill's solar dip during the **post-Mun turnaround before Duna**, unlocking both Level-3 nuclear servicing at Olympus and faster Level-3 in-situ mining on Duna and Ike.
