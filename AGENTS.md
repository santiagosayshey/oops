# OOPS Workspace Rules

## Architecture & Code Boundaries
1. **MechJeb flies, kRPC reads/triggers, Missions decide.**
   - **MechJeb** owns ascent, maneuvers, landing, rendezvous, attitude, and in-operation warp (`autowarp = True`).
   - **kRPC** reads telemetry (`orbit`, `biome`, KER Δv, `comms`, `situation`) and triggers discrete actions (`stage`, `science`, `chutes`, `gear`, `sc.warp_to`).
   - **Missions** own all decisions, staging, and inter-phase coasts (`warp_to_soi`, `warp_to_altitude`).
2. **Zero bespoke flight code in `fsw/`.** Do not write custom throttle loops, pitch loops, abort loops, TWR limiters, burn-time warpers, or heuristic recovery loops. If MechJeb misbehaves, fix the mission parameters or MechJeb configuration. Never add custom flight code to `fsw/` without explicit user approval.
3. **Minimize new code per mission; promote reusable primitives.** Freeze proven flight-control wrappers (`ascent.py`, `maneuver.py`, `landing.py`) unless fixing a confirmed bug — never patch them for hypothetical edge cases. When a non-flight kRPC helper (`has_contract`, `set_control_from_root`, `activate_engines`, `require`) is needed by more than one mission, promote it cleanly into `fsw/` rather than duplicating it across mission scripts.
4. **One active vessel per mission script & deterministic separation.** Split multi-craft missions into separate files (e.g., carrier vs child lander/relay). The operator handles multi-craft decoupling, undocking, and vessel switching manually at `wait_for_player` checkpoints or between scripts — do not write `sc.active_vessel =` switching/hunting logic inside mission scripts.
   - **Control-before-decouple:** When a script fires a separation stage (e.g., dropping a spent carrier/tug), switch `vessel.parts.controlling` to a part on the **retained** vessel *before* decoupling so KSP keeps focus on it. If decoupling must happen under the jettisoned stage's control, follow immediately with a `wait_for_player` + `craft.require_vessel(...)` focus check.
   - **Unconditional post-sep arming:** Place child control-point selection and `craft.activate_engines()` **outside** any `if carrier_part_present:` guard so resuming after a manual focus switch always arms the child craft. Prefer `craft.activate_engines()` over `craft.stage_to()` on detached single-stage payloads so KSP's post-decouple stage renumbering cannot trip Stage 0 (`Top TD-06` / chutes).
5. **No hidden staging or warping in `fsw/`.** Stage drops belong explicitly in mission steps (`stage_next()` / `stage_to()` for a specific decoupler stage; `shed()` only when advancing past a currently burning stage); inter-phase warps belong explicitly in missions (except `transfer_to_body`'s pre-burn sibling-moon obstruction avoidance).
6. **Verify against ground truth.** Check `GameData/kRPC/*.json` for kRPC/MechJeb APIs and `.venv/bin/python tools/parts.py` for unlocked VAB part titles. Never guess API names or part titles.
7. **Δv budgeting & LV payload rating (hard rule).** Always use KER (`craft.stage_dv_ms`) or `tools/inspect_craft.py`. Never compute Δv from `vessel.dry_mass` (it excludes Ablator and other non-fuel resources). Before attaching any payload to a launch vehicle, check its wet mass against the exact verified LV payload limits in `ksp-reference` (`Hyperion 1 <= 4 t`, `Atlas 1 <= 6 t`, `Atlas 2 <= 27 t`, `Kronos 1 <= 57 t`) AND run `tools/inspect_craft.py` — never launch if `CRITICAL BLOCKERS` (`S1 SL TWR < 1.15` or `S2 Vac TWR < 0.85` when `S1 Δv < 2,400 m/s`) are present.
8. **Logging & telemetry standard.** Zero `print()` in `fsw/` and `missions/`. Use `fsw.log`:
   - `INFO` (console / `mc.py`): state transitions only (step start, burn start/end, staging, warnings, handovers, aborts). No periodic spam while unchanged.
   - `DEBUG` (`logs/latest.log`): automatic `ctx.diagnostic_line()` at connect, every step entry, burnout, handover, abort, and exception (`vessel`, `stage`, `dV`, `throttle/thrust`, `engines`, `SAS/Smart A.S.S.`, `warp`, `MP`, `EC`, `Sig`), plus changed-state burn telemetry.
9. **Lint & git hygiene.** Run `.venv/bin/python tools/lint.py` before every launch and commit (enforces `Craft`/`fsw` AST signatures, kRPC/MechJeb schema enums, zero `print()`, and single-vessel rules). Commit after each completed mission or `fsw/` change so diffs stay auditable.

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
- **Session state:** Read `HANDOFF.md` at the start of a session. Use the `ksp-reference` skill when designing rockets or working with KSP/kRPC/MechJeb quirks.
- **Tool-first rule (enforced by `.agents/hooks.json`):** Never write inline `python -c` scripts for kRPC, `persistent.sfs`, `.craft`, or `GameData/kRPC` lookups, never shell out to read `logs/latest.log` (use `read_file`), and never chain commands (`&&` / `;`) when `BypassSandbox=True` (keep elevated commands single and prefix-matchable so `Always Allow` works). If an uncovered check is needed, stop and ask the user whether to promote it into `tools/`.

### Core CLI Tools (exact flags — always prefer over ad-hoc scripts)
| Tool | Mode | Common Commands |
|---|---|---|
| `tools/status.py` | Live (kRPC) & Offline (`.sfs`) | `.venv/bin/python tools/status.py` (active vessel, KER Δv, engines, resources, contracts); `--offered`; `--dv-to <km>`; `--deorbit <pe_km>`; **offline (sandboxed):** `--save`, `--vessel "<name>"`, `--science` |
| `tools/inspect_craft.py` | Offline (sandboxed) | `.venv/bin/python tools/inspect_craft.py "<name>"` (staging, TWR, Vac Δv, hard blockers); `--payload <t>` (subassembly rating); `--parts` (per-part mass/staging/resources); `--list` |
| `tools/parts.py` | Offline (sandboxed) | `.venv/bin/python tools/parts.py "<query>"` (exact VAB titles & tech nodes); `--unlocked`; `--next --steps N`; `-c <Category>`; `-s <Size>`; `--node <id>` |
| `tools/krpc_api.py` | Offline (sandboxed) | `.venv/bin/python tools/krpc_api.py "<ClassOrEnum>"` (exact snake_case kRPC/MechJeb/KER properties, methods, enums from `GameData/kRPC/*.json`) |
| `tools/lint.py` | Offline (sandboxed) | `.venv/bin/python tools/lint.py` (AST check for `Mission`/`Craft`/`fsw` signatures, kRPC enums, zero `print()`, single-vessel rules) |
| `tools/export_mods.py` | Offline (sandboxed) | `.venv/bin/python tools/export_mods.py` (regenerates Section 3 of `MODS.md` from CKAN registry) |
