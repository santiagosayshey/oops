# KSP 2 Redux Feasibility Evaluation for OOPS

**Evaluation Date:** 2026-12-24  
**Scope:** Feasibility of migrating or extending the OOPS hardcore career, Python FSW (`fsw/`), Mission Control V5/V6 (`mc/`), Craft Studio, and custom part pipeline (`OOPS_Parts` / `OOPS_Patches`) to **KSP 2 Redux**.

---

## 1. Verdict

**OOPS Career & Automation Migration:** **Skip**  
**Casual Manual Parallel Play (Non-OOPS):** **Wait** (optional side sandbox only if stock KSP 2 is already owned; do not buy at full retail solely for Redux today)

**Bottom Line:** KSP 2 Redux is a legitimate, actively developed community overhaul that has rescued stock KSP 2 (`v0.2.2.0`) through a Unity 6.4 / URP Deferred+ migration and 1,100+ bug fixes. However, it is a hard non-starter for OOPS today for three concrete reasons:

1. **No two-way external RPC / Python control API exists.** `krpc/krpc2` is officially discontinued/archived, `Kontrol System 2` has no confirmed SpaceWarp 2 / Redux port, and the only active Redux external bridge (`KerbalistTelemetryBridge`) is a read-only telemetry server.
2. **Still in Stage 0 (Foundation) with no career/economy or Colonies.** Colonies (Stage 1), Interstellar (Stage 2), Multiplayer (Stage 3), and the planned resource-driven Frontier Mode have not shipped. Weekly snapshot churn (`26w39a`–`26w51`) and KSP 2's historical save-serialization fragility make it unsuitable for a permanent no-revert hardcore save.
3. **OOPS KSP 1 already closed the engine gap.** Our current install runs **KSP Retooled (`1.13.0.11134`, Unity 6.7) + DX12 + FSR 4.1.2** on an RX 9070 XT (`49.6 s` boot, `40–50 FPS` at `Hestia 1`), paired with Blackrack True Volumetric Clouds Release 5, SPVE, Deferred, Parallax Continued, Firefly, Waterfall, 66 CKAN mods, and a mature kRPC + MechJeb + Mission Control V5 stack. Migrating would discard our entire automation and modding infrastructure without gaining a finished gameplay pillar in return.

---

## 2. Project Status

KSP 2 Redux is an open-source, volunteer-run community continuation mod for *Kerbal Space Program 2*, started after Take-Two / Private Division closed Intercept Games and halted official Early Access updates at `v0.2.2.0`. It is distinct from separate ground-up remake efforts (such as `kspredux.com`) and from KSP 1's `KSP Retooled`.

### Primary Sources & Repositories
- Official portal, dev blog, roadmap, FAQ: [ksp2redux.org](https://ksp2redux.org/), [ksp2redux.org/blog](https://ksp2redux.org/blog), [ksp2redux.org/roadmap](https://ksp2redux.org/roadmap), [ksp2redux.org/faq](https://ksp2redux.org/faq)
- Core repository & releases: [github.com/KSP2Redux/Redux](https://github.com/KSP2Redux/Redux), [github.com/KSP2Redux/Redux/releases](https://github.com/KSP2Redux/Redux/releases)
- Modding SDK Manager: [github.com/KSP2Redux/Redux-SDK-Manager](https://github.com/KSP2Redux/Redux-SDK-Manager)
- Dedicated SpaceDock category: [spacedock.info/kerbal-space-program-2-redux](https://spacedock.info/kerbal-space-program-2-redux)

### Verified Release History (through December 2026)

| Milestone / Channel | Approximate Date | Key Scope |
|---|---|---|
| Stock KSP 2 baseline (`v0.2.2.0`) | 2024 (final official patch) | Required clean base installation (Steam or Epic) |
| `v0.2.3` initial beta rollout | Dec 2025 | Early framework after Summer 2025 target slipped due to Unity bugs and contributor burnout; shifted project to incremental snapshots |
| **Beta 6 (`v0.2.8` stable series)** | May 17, 2026 (hotfixes `v0.2.8.1`–`v0.2.8.5` through late Jun 2026) | Stage 0 stable baseline: **Unity 6.4** engine migration, **URP with Deferred+ lighting & DX12**, 1,100+ stock bug fixes, integrated SpaceWarp 2, Lua-rewritten PatchManager, UITK, `Redux.ModApi` |
| `v0.2.9` Snapshot `26w39a` / `26w42c` | Sep–Oct 2026 | Current SpaceDock compatibility baselines for `K2-D2 [Redux]` and `Flight Plan Redux` |
| `v0.2.9` Snapshot `26w44a` | Early Nov 2026 | SM+ structural parts, VAB QoL, in-flight Vessel Info window, benchmark mode, major VRAM leak fixes, planetary atmosphere updates |
| `v0.2.9` Snapshot `26w46a` | Mid Nov 2026 | Free Flight camera (`Alt+F12`), VAB shortcuts, R&D navigation, cloud memory optimizations, terrain/impact prediction fixes |
| `v0.2.9` Snapshot `26w47a` | Late Nov / Early Dec 2026 | Time-warp burn reliability (including ion/Dawn engine burns under warp), maneuver/docking/save error handling fixes, landing-leg CPU stutter reduction, SRB/reentry VFX polish |
| `v0.2.9` Snapshots `26w48`–`26w51` & Updater `v0.6.5.4` | Dec 2026 | Renderer DLSS/FSR upscaling tests, early resource scanning, vessel ISRU mining (e.g., uranium), two new moons of Dres (`Drast`, `Beyl`), docking port rotation, stage recovery, cleaner launcher process lifecycle |

**Verification limits:** Web search summaries confirmed the milestones and snapshot IDs above, but exact commit counts, exact SpaceDock Redux total mod count, exact December release timestamps for `26w48`–`26w51`, and individual lead-maintainer roster details were not directly scraped from raw repository pages.

### Install, OS & Legal Posture
- **Prerequisites:** Legally owned clean install of stock KSP 2 `v0.2.2.0` (`$49.99` on Steam if not already owned). Installed via the standalone **KSP2 Redux Updater** (GUI/CLI builds for Windows, Linux, and macOS). Linux play runs via Steam Proton; Windows runs natively.
- **Hardware:** Inherits KSP 2's higher GPU/VRAM floor compared to unmodded KSP 1, though Unity 6.4 + URP + FSR/DLSS substantially lowers effective overhead. The operator's RX 9070 XT at `2560×1440` has ample headroom.
- **Maintenance friction:** Major updates or beta-channel snapshot jumps frequently require resetting to a clean stock `v0.2.2.0` directory before re-applying Redux, so keeping a spare clean stock backup folder is advised.
- **Legal/IP risk:** Distributed strictly as a free community mod without stock copyrighted assets, requiring a purchased base copy. However, deep decompilation/assembly patching operates in a EULA gray zone; Take-Two IP policy enforcement remains an unverified long-term risk, though no takedowns have occurred to date.

---

## 3. Feature & Stability Assessment

### Roadmap Status (`ksp2redux.org/roadmap`)

| Stage | Scope | Status (Dec 2026) |
|---|---|---|
| **Stage 0: Foundation** | Unity 6.4, URP Deferred+, performance/VRAM/bug fixes, modding SDK, heat/reentry, early vessel ISRU & QoL | **Active** (`v0.2.8.5` stable; `v0.2.9` snapshots weekly) |
| **Stage 1.1** | Orbital Colonies | Not shipped |
| **Stage 1.2** | Planetary Colonies | Not shipped |
| **Stage 1.3** | Supply Routes & Environment | Not shipped |
| **Stage 2** | Interstellar Travel | Not shipped |
| **Stage 3** | Multiplayer | Not shipped (third-party `Srmilla Multiplayer Redux` exists on SpaceDock; stability unverified) |

### What Works Well
- **Performance & rendering:** Community reports consistently verify dramatic FPS and frame-pacing gains over stock `v0.2.2.0`, along with URP volumetric plumes/smoke, planet-specific reentry heating and plasma lighting, cleaner cloud edges, and early FSR/DLSS upscaling.
- **Core flight fixes:** Time-warp burns (including low-thrust ion burns), KSP 1-style orbital camera, paused maneuver editing, EVA parachutes, docking port rotation, stage recovery, and a built-in bug reporter (`Ctrl+B`) make the base flight loop genuinely playable.
- **Native KSP 2 strengths preserved:** Built-in PBR material/paint system, procedural wings, adaptive audio/soundtrack, and modern UI/VAB workflow.

### Gaps & Stability Risks for a Hardcore Save
- **No stock Career economy:** Base KSP 2 only provides Sandbox and Exploration Mode (Science + scripted missions), with no funds or procedural contract system. Redux's planned **Frontier Mode** (a resource-and-logistics economy replacing cash/contracts) is not shipped yet. Community mods on SpaceDock add a Science archive (`K.E.R.N.E.L.`) and life support (`Kerbal Life-Support System / Snacks`), but not a full OOPS-style career loop.
- **Hardcore CommNet & blackout parity unverified:** Stock KSP 2 lacked strict CommNet occlusion and plasma control-blackout enforcement comparable to KSP 1. Public Redux docs highlight thermal/reentry plasma VFX, while strict CommNet occlusion and `requireSignalForControl` / `plasmaBlackout` parity remain unverified.
- **Save integrity & snapshot churn:** KSP 2's inherited architecture has a history of save bloat (`TravelLogData` / `ObjectEvents`), memory pressure in long VAB sessions, and high-part-count slowdowns. Active `v0.2.9` snapshots regularly change internals and break SpaceWarp 2 mods across weekly builds (visible directly in SpaceDock version pins like `26w39a` vs `26w42c`). That is acceptable for experimental testing, not for a multi-year permanent-consequence save.

---

## 4. OOPS Automation, Tooling & Modding Compatibility Gap

OOPS follows one core rule: **MechJeb flies, kRPC reads/triggers, Missions decide.** Every mission script, Mission Control V5/V6 panel, and offline Craft Studio audit depends on that stack.

| Capability | Current OOPS (KSP 1 Retooled) | KSP 2 Redux (Dec 2026) | Gap Severity |
|---|---|---|---|
| **External Python RPC (Read + Write Control)** | `kRPC v0.9.0` (full telemetry, flight/staging/warp, `kRPC.MechJeb`, `kRPC.Trajectories`, `kRPC.KER`, Science, Camera) | **None.** `krpc/krpc2` ([github.com/krpc/krpc2](https://github.com/krpc/krpc2)) was officially discontinued/archived after KSP 2's shutdown as an early SpaceWarp 1.x telemetry POC | **Blocker** |
| **External Telemetry Stream (`mc/`)** | Mission Control V5/V6 (`127.0.0.1:8765`, 20 Hz telemetry, mission runner, `/api/photo`, `/flights` replay) | `BlocDigital/KerbalistTelemetryBridge` ([github.com/BlocDigital/KerbalistTelemetryBridge](https://github.com/BlocDigital/KerbalistTelemetryBridge)): local HTTP/WebSocket on `127.0.0.1:8765`, **read-only** telemetry (no command/control endpoints; loopback-only binding also complicates WSL2-to-Windows access) | **High** (read-only) |
| **In-Game Scripting** | Not used (git-tracked Python + `unittest` + `lint.py` preferred) | `untoldwind/KontrolSystem2` ([github.com/untoldwind/KontrolSystem2](https://github.com/untoldwind/KontrolSystem2), TO2 language): last updated mid-2024 (`v0.5.9.5` for KSP 2 `0.2.1.0`); no confirmed Redux / SpaceWarp 2 port | **High** |
| **Autopilot Suite (MechJeb equivalent)** | `MechJeb 2.15.4.1` (unified API for Classic Ascent, Maneuver Planner, Landing Guidance, Rendezvous/Docking, Aircraft Autopilot, Runway Autoland, Smart A.S.S.) | Split across three manual-UI SpaceDock ports: **Flight Plan Redux** (`26w42c`, MechJeb-derived node planner), **K2-D2 [Redux]** (`26w39a+`, ascent/nodes/precision landing/docking), **Atmosphere Autopilot Redux** (aircraft fly-by-wire). No external RPC control interface; no verified automated runway ILS/autoland parity | **Blocker** for automated FSW; workable for manual play |
| **Deorbit Targeting, Mapping & Delta-V** | `Trajectories v2.4.5.6` (with kRPC API), `SCANsat v22.3`, `KER 1.1.9.5` | `Micro Engineer`, `Orbital Survey`, `Alarmy`, improved native impact predictions. No external Python API for closed-loop atmospheric reentry targeting or automated biome/SCANsat sweeps | **High** |
| **Offline Auditors & Craft Studio** | `inspect_craft.py`, `studio_server.py` (3D `.mu` wind-tunnel/CoM/CoL/gear audit), `parts.py`, `status.py`, `lint.py` | KSP 2 uses JSON workspace/save schemas and Unity AssetBundles/Addressables instead of `.mu` + KSP 1 ConfigNodes. Entire offline tooling suite would require a ground-up rewrite | **High** |
| **Custom Part Modding (`OOPS_Parts`)** | Headless Blender `4.2.9 LTS` + `io_object_mu` + `net472` C# plugins (`ALR`, `RHF`, `PRS`, `Big-S` wings/elevons, `AF-50`) | **Native path:** Blender -> FBX -> Unity Editor (ThunderKit) + `Redux-SDK-Manager` + SpaceWarp 2 C#. **Project Shakespeare:** on-the-fly KSP 1 part-config transpiler (tech demo); **parts-only — zero C# `.dll` support**, with fuel/resource and plume mismatches. Custom OOPS modules (`ModuleOOPSHingedFairing`, `ModuleOOPSParachute*`, `OOPS_SnacksFix`, `OOPS_PartBadges`) cannot port via Shakespeare | **High** |
| **Engine, Visuals & Content Catalog** | **KSP Retooled (`1.13.0.11134`, Unity 6.7) + DX12 + FSR 4.1.2**, Blackrack Volumetric Clouds R5 + SPVE, Deferred, Parallax Continued, Firefly, Waterfall, OPM + MPE, full Nertea suite (`ReStock+`, `NF*`, `FFT`, `Cryo`, `Atomics`, `SSPX`, `MkIV`), `Snacks`, `FreeIva` | Unity 6.4 + URP Deferred+ + DX12 + experimental FSR/DLSS, stock KSP 2 part lineup + SM+/radiators/procedural wings + Dres moons (`Drast`, `Beyl`), early SpaceDock Redux catalog. Legacy SpaceWarp 1.x KSP 2 mods are incompatible without ports | **Medium-High** (content deficit vs OOPS KSP 1) |

---

## 5. Migration & Parallel-Play Tradeoffs

### Option A: Migrate OOPS Career to KSP 2 Redux (Not Recommended)
- **What is lost:** Active Y33 career (`94/145` tech nodes, `Hestia 1`, `Olympus` subassemblies, `Ares 5` Duna rover campaign), all Python FSW (`fsw/`), Mission Control V5/V6 runner/replay, Craft Studio wind-tunnel auditing, `OOPS_Parts`/`OOPS_Patches`, OPM + MPE outer system, and the full Nertea/ReStock hardware fleet.
- **What is gained:** Native procedural wings, paintable PBR parts, KSP 2 audio/UI, and early Stage 0 ISRU testing — none of which outweigh losing automated flight software or outclass KSP 1 Retooled + Blackrack V5 visuals.

### Option B: Build a Custom OOPS C# RPC Bridge for KSP 2 Redux (Poor ROI Today)
- Writing a SpaceWarp 2 C# plugin (similar to `KerbalistTelemetryBridge` plus write/control endpoints wrapping KSP 2 vessel control, maneuver nodes, and `K2-D2`/`Flight Plan` internals) is technically feasible for an experienced C# modder.
- **Why not now:** Snapshot internals in `0.2.9` are moving rapidly, meaning every few weeks of Redux updates would risk breaking our private RPC bridge. Even after building the bridge, we would still lack a unified MechJeb-grade autopilot API, Trajectories atmospheric entry solver, funds/contracts career, and Colonies.

### Option C: Keep OOPS on KSP 1 Retooled; Optional Manual Side-Look Only
- Keep 100% of OOPS career, automation, MC V6, and custom parts on KSP 1 Retooled (`1.13.0.11134`).
- If stock KSP 2 (`v0.2.2.0`) is **already owned**, installing Redux `v0.2.8.5` (stable) or a `0.2.9` snapshot in a completely isolated directory is a zero-cost way to inspect Redux's UI, sound, and procedural wings manually — with zero expectation of OOPS workflow integration.
- If stock KSP 2 is **not owned**, skip purchasing it at `$49.99` until Stage 1 Colonies ships stably and ecosystem gaps narrow.

---

## 6. Revisit Triggers

Re-open this evaluation only when **at least the first three** of these concrete milestones are publicly verified:

1. **Maintained two-way external RPC server on SpaceWarp 2:** A community kRPC successor (or read+write HTTP/WebSocket/gRPC bridge with a Python client) supporting telemetry, flight control, staging, warp, maneuver node CRUD, and programmatic autopilot execution (`K2-D2` / `Flight Plan` or equivalent).
2. **Stage 1 Colonies (`1.1` Orbital + `1.2` Planetary) and Frontier Mode ship on the stable channel:** Delivers a genuine gameplay and progression leap beyond heavily modded KSP 1 rather than parity-catching Stage 0 fixes.
3. **API and save stability across minor releases:** Redux moves past weekly breaking snapshot churn so saves survive long multi-month campaigns and third-party SpaceWarp 2 plugins stay compatible without per-snapshot rebuilds.
4. **Hardcore simulation parity verified:** Confirmed working CommNet signal occlusion, probe control requirements, reentry plasma blackout/heating balance, and freedom from save-bloat corruption.
5. **Acquirability & legal continuity (if base game not owned):** Meaningful discount on KSP 2 (or existing ownership) with continued uninterrupted public distribution of Redux.
