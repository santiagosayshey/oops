# OOPS Session Handoff

## Active In-Flight & Career Decisions
- **Career Notes (`Y33 D145`):** `Ares 3` cleared `Explore Duna (Probe)` and `Land on Duna` (`~$4.11M` funds, `~4,405` banked science after `Hestia 1` lab transmissions). `Hestia 1` Snacks warp consumption is throttled by a `SnacksUtils.dll` coroutine/scene-change backlog bug (documented in `ksp-reference`).
- **Phase-First Architecture, MC V5 & Linter Hardening:**
  - **`fsw/phases.py` + `fsw/specs.py`:** Added `phases.approach` (direct interplanetary entry trim), `phases.separate(deploy=...)`, `phases.land(targeted=..., chute_part=...)`, atmospheric `phases.liftoff(drop=...)` FITH + upright SAS guard, `phases.reenter` pre-arming capsule chutes before separation, and `interplanetary_transfer_to(..., avoid_obstruction=True)` moon-SOI photobomb dodge.
  - **`tools/lint.py` + `mc/` + `AGENTS.md`:** Linter now bans bare multi-stage bundle names (`ATLAS_2`, `ARES_3`, etc.) and raw `*.ctx.*`/`.next_orbit`/`time.sleep` in active missions; MC V5 renders a one-click **Launch `<child>` in New Tab** button at `handover(..., next_script=...)`; `AGENTS.md` defines the scannable **Session Start Card**; `Speed Unit Annex` installed & synced in `MODS.md`; `Helios 1/2` crossfeed disabled and `Atlas 2`/`Kronos 1`/`Hyperion 1` subassemblies split.
  - **Context hygiene:** Quieted `Makefile` `mc-check`/`test` and `tools/studio_server.py --self-test` 200 OK access logs, and added main-session context, brief, and subagent return caps to `AGENTS.md` and `oops-delegation`.
- **`Ares 3` Duna Sample Return Complete ([report.md](file:///home/schau/code/ksp/missions/ares_3/report.md)):**
  - Compact `9.14 t` direct-return probe on `Atlas 2` (`162` LOC): `Y29 D103` -> `Y31 D414` (`1,163.6 d`), `+$1.374M` net, `+350` mission science (`10` experiments).
  - Chute-assisted Duna Highlands landing (`+20.04°, +107.48°`, `6,742 m`, `0.8 m/s`, `410 m/s` Descent spare after switching to `targeted=False`), atmospheric FITH liftoff to `411 km` Duna orbit, `509.7 m/s` Kerbin return + `72.3 m/s` trim (`381 m/s` spare), and `31.9 km` Pe direct Kerbin entry (`3,439 m/s`, `1,033 K` peak, `5.6 m/s` Grasslands landing).
  - **Stage 6 FSW fixes landed:** Removed `4x` ascent coast warp (kept MechJeb `2x` + pitch/roll/Max-Q/stage-sep/MECO milestones), ported `avoid_obstruction` to `interplanetary_transfer_to()`, and logged Duna `targeted=False` landing guidance in `ksp-reference`.

## Next Session Plan
1. **Targeted Atmospheric & Suicide-Burn Landing (`Ares 4` proof flight):** Design a `KRPC.Trajectories`-targeted atmospheric deorbit + `hopper.py`-derived ZEM/ZEV PDG suicide-burn terminal lander in `fsw/` (replacing MechJeb's divergent Duna `land_at_target` solver and improving airless landing efficiency), and flight-test it on `Ares 4` (compact `Ares 3` rerun with minor operator craft tweaks).
2. **Spend Banked Science (`~4,405` sci) & Plan Next Duna Campaign:** Evaluate tech tree unlocks (`tools/parts.py --next`) for `Ares 4` (or `Ares 5` Duna Rover + coaxial drone) and crewed Duna (`Odysseus` + `Athena 4` direct-entry return pod + permanent Duna/Ike orbital lab).
3. **Backlog:**
   - **Thoughtful mission photography:** Plan glamour shots upfront during mission design — automate tight-window action shots (liftoff, fairing drop, staging, chute inflation) and offer optional operator photo pauses.
   - **Custom `OOPS_Parts` mods:** (a) ReStock-alike custom parachute family (radial + all inline sizes) wired to the RealChute interface; (b) Starship-style custom reusable hinged fairings.
   - **Other items:** `Odysseus 1` `3.75 m` redesign, `Helios 2` Block 2, optional Harmony fix for `SnacksUtils.dll` warp-drop bug, optional 3 MC V5 screenshots in `assets/mc/`, and look into **KSP 2 Redux** (just for fun, evaluate if worth trying one day).
