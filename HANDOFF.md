# OOPS Session Handoff

## Career State
- **Save rules:** Hardcore — `No Reverts`, `enableGroundStations = False` (KSC L2 50G + Iris relay constellation), `requireSignalForControl = True`, `plasmaBlackout = True`.
- **Resources (pre-Boreas 3 recovery):** `~1.78M` funds | `25.9` science (`24/145` nodes unlocked: incl. `Electronics`/GRAVMAX, `Command Modules`, `Specialized Construction`, `Advanced Flight Control`).
- **Active contracts:** `Explore Minmus (Probe)`, `Automated Sample Return from Minmus (uncrewed)`, `Science data from space around Minmus`.
- **In flight:**
  - `Boreas 3` #2 executing Minmus sample-return hops (`hop_1` Great Flats, `hop_2` Greater Flats, `hop_3` Highlands done; `hop_4` in progress with `1,298 m/s` remaining, then Kerbin return). Do not edit `fsw/` until recovered.
  - `Boreas 3` #1 parked dry in `47.7 × 18.4 km` Minmus orbit (`35` experiments).

## Next Tasks (in order, after `Boreas 3` #2 lands on Kerbin)
1. **Slim down `fsw/` (`~3,577` -> `~1,500` lines) per approved plan:**
   - Remove bespoke loops/overrides: `autostage_stop` in `maneuver.py`/`rendezvous.py`, custom node warper in `warp.py`, coast-warp hack + `_cap_local_twr` + ridge heuristic in `landing.py`, micro-burn breakout in `rendezvous.py`, retro-brake + decoupler guessing in `reentry.py`, `deorbit_active_stage` in `payload.py`, fallback chain + propellant-ratio fallback in `craft.py`.
   - Re-enable MechJeb `autowarp = True` in `ascent.py`, `maneuver.py`, `landing.py`, `rendezvous.py`.
   - Move staging to explicit mission-owned steps (`with mission.step(..., craft=craft, top_stage=...)` shedding `top_stage` deterministically on exit) and make inter-phase warps (`warp_to_soi`, `warp_to_altitude`) explicit in missions.
   - Move `ScienceManager` out of `fsw/science.py` to `tools/auto_science.py`.
2. **Post-flight & next program:**
   - Archive `missions/boreas_3.py`, spend returned science in R&D, start **Program Artemis** (crewed `Mk1` LKO first).
