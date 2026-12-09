# OOPS Workspace Rules

## Architecture & Code Boundaries
1. **MechJeb flies, kRPC reads/triggers, Missions decide.**
   - **MechJeb** owns ascent, maneuvers, landing, rendezvous, attitude, and in-operation warp (`autowarp = True`).
   - **kRPC** reads telemetry (`orbit`, `biome`, KER Δv, `comms`, `situation`) and triggers discrete actions (`stage`, `science`, `chutes`, `gear`, `sc.warp_to`).
   - **Missions** own all decisions, staging, and inter-phase coasts (`warp_to_soi`, `warp_to_altitude`).
2. **Zero bespoke flight code in `fsw/`.** Do not write custom throttle loops, pitch loops, abort loops, TWR limiters, burn-time warpers, or heuristic recovery loops. If MechJeb misbehaves, fix the mission parameters or MechJeb configuration. Never add custom flight code to `fsw/` without explicit user approval.
3. **Subtract before adding.** Do not patch `fsw/` for hypothetical edge cases or make unrequested edits to `fsw/` before a launch.
4. **No hidden staging or warping in `fsw/`.** Stage drops belong explicitly in mission steps; inter-phase warps belong explicitly in missions.
5. **Verify against ground truth.** Check `GameData/kRPC/*.json` for kRPC/MechJeb APIs and `.venv/bin/python tools/parts.py` for unlocked VAB part titles. Never guess API names or part titles.
6. **Δv budgeting.** Always use KER (`craft.stage_dv_ms`) or `tools/inspect_craft.py`. Never compute Δv from `vessel.dry_mass` (it excludes Ablator and other non-fuel resources).
7. **Logging.** Zero `print()` in `fsw/` and `missions/`. Use `fsw.log` (`INFO` to console, `DEBUG` to `logs/latest.log`).
8. **Git history.** Commit after each completed mission or `fsw/` change so diffs stay auditable.

## Communication & Session Hygiene
- Keep responses short, factual, and direct.
- No exclamation marks, no celebratory filler, and no upbeat framing when something goes wrong.
- Lead with numbers and facts. Never contradict what the user reports seeing on screen without checking `logs/latest.log` or live telemetry first.
- **Compaction alert:** If `<CONTEXT_SUMMARY>` appears in context, start your first reply with `[COMPACTED]` and offer to update `HANDOFF.md` so the user can start a fresh conversation.

## Workspace Paths & Tools
- **Python venv:** `.venv/bin/python`
- **KSP install:** `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program`
  - Save & crafts: `saves/OOPS/`
  - kRPC API schemas: `GameData/kRPC/`
- **Steam screenshots:** `/mnt/c/Program Files (x86)/Steam/userdata/1097649422/760/remote/220200/screenshots/`
- **Core commands:** `mc.py`, `tools/parts.py`, `tools/inspect_craft.py`, `tools/status.py`, `logs/latest.log`
- **Session state:** Read `HANDOFF.md` at the start of a session. Use the `ksp-reference` skill when designing rockets or working with KSP/kRPC/MechJeb quirks.
