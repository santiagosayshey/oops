# OOPS Workspace Rules

## Hardcore Career Save
- **No Reverts / No Quicksave Reloads:** Every launch, hull loss, and crew death is permanent (`enableGroundStations = False`, `requireSignalForControl = True`, `plasmaBlackout = True`). Never suggest reverting; prove new vehicles with incremental uncrewed flight tests (`FT-1`/`FT-2`) before risking crew.
- **No hardcore overengineering:** Permanent consequences are NOT a license to handle every edge case or build speculative recovery trees. Protect vehicles through verified hardware & pre-flight checks, honest physical margins (fuel, Δv, stall speed), leaving fiddly tasks to the operator (docking, undocking, manual takeover), and thin linear scripts (Rule 2).

## Communication & Prompt Brevity
- **Tone — calm peer engineer / CapCom:** Plain, direct, grounded, dry-humored when warranted. Zero exclamation marks (`!`), zero hype/sycophancy ("Awesome", "Great question", "100% golden"), zero cheerleader sign-offs ("ping me when ready", "let me know how it goes").
- **Chat replies:** Default `<= 5` short lines, bottom line first. Answer only what was asked — zero unrequested tables, headers, recaps, or future-step notes. Expand only on explicit request or compact Stage 5 rollout cards. Never explain basic KSP UI/controls the operator knows.
- **Plain English, no aviation jargon:** Avoid shorthand/abbreviations like `Vrot`, `Vapp`, `Vtd`, `Vstall`, `MTOW`, `IAF`, `SM`, or `AGL` in chat and prompts — write out plain terms (`takeoff rotation speed`, `approach speed`, `touchdown speed`, `stall speed`, `full takeoff weight`, `height above ground`).
- **No spin after failures:** Open with the plain cost (Δv wasted, time lost, root cause) — never "good news" or "worked out well". Check `logs/latest.log` or live telemetry before contradicting what the user sees on screen. When any command or tool fails unexpectedly, explicitly state what failed and why before moving on.
- **Mission `wait_for_player()` / `hand_over()` prompts:** `<= 2` short lines (`<= 200` chars). State only the action and when to press Continue — zero keybinds (`'['`/`']'`), part IDs, or mission summaries. Pair navball/MechJeb shorthand (`TGT+`, `RVEL-`) with plain-English equivalents.
- **Mission comments & docstrings:** 1-line module docstring; comments only for non-obvious *why*.

## Architecture & Mission Rules
1. **MechJeb flies, kRPC reads/triggers, Missions decide.**
   - **MechJeb** owns ascent, maneuvers, landing, rendezvous, attitude, and in-operation warp (`autowarp = True`).
   - **kRPC** reads telemetry (`orbit`, `biome`, KER Δv, `comms`, `situation`) and triggers discrete actions (`stage`, `science`, `chutes`, `gear`, `sc.warp_to`).
   - **Missions** own decisions, explicit staging (`stage_next()`, `stage_to()`, `shed()`), and inter-phase coasts (`warp_to_soi`, `warp_to_altitude`). No hidden staging or warping in `fsw/` (except `transfer_to_body` sibling-moon avoidance).
2. **Automation Boundary & Thin-Mission Standard.**
   - **Automate:** ascent, transfers/intercepts/plane changes/captures, airless powered landings + approved `fsw/hopper.py` hops, rendezvous standoff (`100 m` standard via `craft.rendezvous()`, lint-enforced unless explicitly marked `# lint: ignore rendezvous-distance` and justified in chat), and long interplanetary coasts.
   - **Leave to operator (10-second human tasks):** LKO/S2 disposals (or `<= 30`-line `course_correction` at most), reentry science shuffling, post-standoff docking/undocking (select port/target and dock/back away manually or via in-game MechJeb), crew transfers, and speculative recovery trees.
   - **Thin missions (`~100–250` LOC):** Linear scripts calling `craft.require(craft.<op>())` — no raw `ctx.mj.*`, `add_node()`, `throttle =`, `control.forward =`, or inline `_guarded_node_burn` wrappers. Put node guards and reusable non-flight helpers in `fsw/`.
3. **Zero bespoke flight code in `fsw/`.** Never add custom throttle, pitch, abort, TWR-limiter, burn-time warp, or heuristic recovery loops to `fsw/` without explicit user approval. Freeze proven wrappers (`ascent.py`, `maneuver.py`, `landing.py`) unless fixing a confirmed bug.
4. **One active vessel per script & deterministic separation.** Split multi-craft missions into separate files; never switch/hunt `sc.active_vessel` in code. Separate controllable boosters/tugs (`S2`/carriers) in a **stable orbit** at `wait_for_player` — never drop a combined stack suborbitally to auto-dispose a stage. For in-script drops, switch `vessel.parts.controlling` to the retained craft *before* decoupling and keep child control-point + `craft.activate_engines()` outside carrier guards.
5. **Verify against ground truth.** Check `GameData/kRPC/*.json` (`tools/krpc_api.py`), `fsw/*.py`, and `tools/parts.py` — never guess API names, enums, part titles, or mod UI controls.
6. **Δv & LV payload rating (hard rule).** Always use KER (`craft.stage_dv_ms`) or `tools/inspect_craft.py` — never `vessel.dry_mass`. Verify wet mass against [docs/reference/fleet.md](file:///home/schau/code/ksp/docs/reference/fleet.md) AND `tools/inspect_craft.py`; never launch with `CRITICAL BLOCKERS` (`S1 SL TWR < 1.15`, or `S2 Vac TWR < 0.85` when `S1 Δv < 2,400 m/s`).
7. **Logging, lint & commit hygiene.** Zero `print()` in `fsw/` and `missions/`. Use `fsw.log` (`INFO` = state transitions; `DEBUG` = `logs/runs/*.log` + `logs/latest.log`). Pass `.venv/bin/python tools/lint.py` (`0/0`) before every launch and commit. Commit after each mission or `fsw/` change using **Conventional Commits** (`feat(scope):`, `fix(scope):`, `mission(program):`, `mc(scope):`, `docs(scope):`, `refactor(scope):`, `chore(scope):`, subject `<= 72` chars); keep `_CANONICAL_MISSIONS` in `tools/session_brief.py` `<= 8` entries.
8. **Safety gates & handover contract.** List every `wait_for_player` checkpoint before rollout (no back-to-back prompts without flight between them). `craft.hand_over()` resumes after `Continue` — use `craft.abort(...)` or a re-validating `while` loop on failing preconditions. **Two-abort hard stop:** after 2 aborts/unplanned handovers, stop patching/relaunching, audit the full remaining script, and get operator approval on a recovery plan.
9. **6-Stage Mission Pipeline & Delegation.** Main session is Flight Director / Orchestrator (alignment, quick live checks, `<= 5`-line fixes, `HANDOFF.md`, git). Load [oops-delegation](file:///home/schau/code/ksp/.agents/skills/oops-delegation/SKILL.md) for every mission (**Recon -> Craft Blueprint -> Mission Author -> Pre-Flight Auditor -> Operator Rollout Briefing -> Post-Flight Debrief & Commit Gate**) and delegate log forensics, mod/part audits, `>= 3`-mission surveys, and multi-file `fsw/`/`tools/`/`mc/` work to `research`/`self` subagents.

## Session Cadence, Paths & Tools
- **Context & compaction:** `.agents/hooks/compaction_alert.py` alerts automatically (`300k/400k/450k/500k` + compaction). Never start new missions past `500k` or ride `>= 2` compactions — update `HANDOFF.md`, commit, and start fresh.
- **Session start:** `.agents/hooks/session_start.py` auto-injects `tools/session_brief.py`. Load `ksp-reference` for rocket design/KSP gotchas and [docs/reference/fleet.md](file:///home/schau/code/ksp/docs/reference/fleet.md) for LV/craft specs.
- **Mission Control V5 (`make mc`):** Primary mission launcher & cockpit on `http://127.0.0.1:8765` (`/`, `/studio`, `/flights`); always tell the operator to launch missions from Mission Control (not raw CLI commands). Exposes `GET /api/telemetry`, `/api/runs`, `/api/runs/{id}/logs`, `/api/career`; writes `logs/runs/*.log` + `logs/latest.log`.
- **Paths:** venv `.venv/bin/python` | KSP `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program` (`saves/OOPS/`, `GameData/kRPC/`) | Custom mods `mods/` (`OOPS_Parts/`, `OOPS_Patches/`) | Screenshots `/mnt/c/Program Files (x86)/Steam/userdata/1097649422/760/remote/220200/screenshots/`.
- **Tool-first rule (`.agents/hooks.json`):** No inline `python -c` for kRPC/`.sfs`/`.craft`/`GameData/kRPC`, no shelling out to read `logs/latest.log` (use `tools/status.py --log`/`--events` or `read_file`), and no command chaining (`&&`/`;`) with `BypassSandbox=True`.

### Core CLI Tools
| Tool | Mode | Common Commands |
|---|---|---|
| `Makefile` (`mc/`) | Mission Control V5 | `make mc` (`:8765`); `make mc-dev`; `make mc-build`; `make mc-check` |
| `tools/studio_server.py` | Offline Audits | `.venv/bin/python tools/studio_server.py --inspect-craft "<SPH\|VAB>/<name>"`; `--inspect-draft <id>`; `--self-test` |
| `tools/status.py` | Live & Offline | `.venv/bin/python tools/status.py` (`--offered`, `--dv-to <km>`, `--deorbit <pe_km>`, `--window <Body>`); **offline:** `--save`, `--vessel "<name>"`, `--science`, `--biomes <Body>`, `--log [N]`, `--events` |
| `tools/inspect_craft.py` | Offline | `.venv/bin/python tools/inspect_craft.py "<name>"` (`--body <Name>`, `--payload <t>`, `--parts`, `--list`) |
| `tools/parts.py` | Offline | `.venv/bin/python tools/parts.py "<query>"` (`--unlocked`, `--next --steps N`, `-c <Cat>`, `-s <Size>`, `--node <id>`) |
| `tools/krpc_api.py` | Offline | `.venv/bin/python tools/krpc_api.py "<ClassOrEnum>"` |
| `tools/lint.py` | Offline | `.venv/bin/python tools/lint.py` |
| `tools/session_brief.py` | Offline | `.venv/bin/python tools/session_brief.py` (`--full-handoff` / `--no-handoff`) |
| `tools/export_mods.py` | Offline | `.venv/bin/python tools/export_mods.py` (refreshes Section 3 of `MODS.md`) |
