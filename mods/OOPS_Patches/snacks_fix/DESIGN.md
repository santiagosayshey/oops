# OOPS_SnacksFix — Forensic Audit & Design Specification

## 1. Environment & Dependency Ground Truth

- **KSP Root:** `/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program` (`KSP Retooled 1.13.0.11134`, `net472`)
- **Harmony (`0Harmony.dll`):** **Already installed** at `GameData/000_Harmony/0Harmony.dll` (`HarmonyKSP`, `AssemblyVersion = 2.2.1.0`, `FileVersion = 2.2.1.0`, `.NETFramework,Version=v4.7.2`). No additional Harmony install required.
- **Target Mod:** `Snacks` `v1.29.0` (`GameData/WildBlueIndustries/Snacks/Plugin/SnacksUtils.dll`, `AssemblyVersion = 1.0.0.0`, `.NETFramework,Version=v4.7.2`).
- **Active Career Save Settings (`saves/OOPS/persistent.sfs` -> `PARAMETERS/SnacksProperties`):**
  - `snacksPerMeal = 1`, `mealsPerDay = 3` (`secondsPerCycle = 21600 / 3 = 7200 s` = 2 h per meal)
  - `enableRandomSnacking = True`, `enableRecyclers = True`, `recyclerEfficiency2 = 40` (legacy `40%`, to be upgraded to `80%`)
  - `processorEfficiency = 100`, `backroundECUsage = False`, `enableSimulator = True`, `canStarveToDeath = False`, `faintWhenHungry = True`, `mealsBeforeFainting = 3`

---

## 2. Forensic Decompilation Findings (`SnacksUtils.dll` v1.29.0)

### 2.1 Root Cause of the `577 s` Warp Catch-Up Coroutine Bug

Decompiling `Snacks.SnacksScenario` (`<runProcessingBatch>d__45::MoveNext`, `<runSnackCycle>d__124::MoveNext`, `IsProcessableVessel`, `runBackgroundConverterSteps`) and inspecting `saves/OOPS/persistent.sfs` (`SnacksScenario/SNACKS_RESOURCE_PROCESSOR/VESSEL_TIMER`) revealed **four compounding defects**:

1. **Permanent `577.457 s` Step Clamp from Uncrewed Stale `VESSEL_TIMER`:**
   - `SnacksScenario.IsProcessableVessel(Vessel)` only excludes `Debris (0)`, `SpaceObject (1)`, `Unknown (2)`, and `Flag (12)`. It includes **all `103` other vessels** in OOPS (probes, relays, deployed science, EVA, and uncrewed ships).
   - `runProcessingBatch(double duration, double endTime)` computes its loop step as:
     ```csharp
     double step = Math.Min(secondsPerCycle /* 3600 s */, endTime - time);
     foreach (Vessel v in vessels)
         foreach (BaseResourceProcessor proc in resourceProcessors) {
             double tNext = proc.GetTimeUntilNextCycle(v); // Max(0, 7200 - vesselRemainingTimes[v.id])
             if (tNext > 0) step = Math.Min(step, tNext);
         }
     ```
   - In `saves/OOPS/persistent.sfs` (line 29678), the abandoned uncrewed Mun lander **`Artemis 2`** (`pid = 5a16b6e7-06e3-4bb4-8991-48a388be995d`, `type = Ship`, `crew = 0`) retains a stale `VESSEL_TIMER`:
     `remainingTime = 6622.5429659411311` -> `GetTimeUntilNextCycle = 7200 - 6622.5429659411311 = 577.4570340588689 s`.
   - Because `Artemis 2` has `crewCount == 0`, `runSnackCycle` never calls `ProcessResources()` on it, so its `vesselRemainingTimes` entry **never advances**. Every single loop step in `runProcessingBatch` is permanently clamped to **`577.457 s`** forever.

2. **`WaitForFixedUpdate` Coroutine Frame Storm Across All Vessels:**
   - For every `577.457 s` step, `runProcessingBatch` calls `RefreshBackgroundConverters()` (re-parsing every unloaded vessel/part/module), then yields `WaitForFixedUpdate` **`3` times per uncrewed unloaded vessel** (`102 × 3 = 306` frames) and **`5` times per crewed vessel** (`1 × 5 = 5` frames) plus `processEvents` yields (`>= 1` frame) = **`~312` physics frames (`6.24` real seconds) per `577.457 s` of game time**.
   - Catching up **1 Kerbin year** (`9,203,545 s` = `15,938` steps) requires **`~4.97 million` physics frames (`~27.6` hours real time)**.
   - While running, `snackCycleStarted = true` blocks `FixedUpdate()`, and `cycleStartTime` was already overwritten with `UT_end` prior to starting the coroutine. Any scene switch destroys the coroutine via `OnDestroy()`, silently dropping all remaining catch-up. This explains why `Hestia 1`'s `SoilRecycler` `lastUpdateTime` (`299,823,357.76`) sits `42.4` Kerbin days behind `cycleStartTime` (`300,739,388.55`) in `persistent.sfs`.

3. **`60 s` Sub-Step Storm in `runBackgroundConverterSteps`:**
   - Even without coroutine yields, `SnacksScenario.runBackgroundConverterSteps()` slices every unloaded converter step into `60 s` increments (or smaller when EC draw is enabled), scanning all `protoPartSnapshots` and calling `PrepareToProcess` (rebuilding `protoResources` dictionary across all parts) + `PostProcess` (rewriting `ConfigNode` values) `60×` per hour (`153,392×` per Kerbin year per converter).

4. **All-or-Nothing `"Missing Soil"` Abort in Foreground & Background Converters:**
   - Both `SnacksConverter.FixedUpdate()` (`IL_026A`) and `SnacksBackgroundConverter.ConsumeInputResources()` (`IL_00BD`) check `if (avail < demand) return;` without partial scaling.
   - Any station with over-capacity recyclers (`Hestia 1`: `4` crew vs Cap `10 @ 1.25× = 37.5 Soil/day`; `B.A.S.`: `12` crew vs Cap `29 = 87.0 Soil/day`) produces less Soil per step than its recyclers' maximum demand. Passing a large `dt` directly into `SnacksBackgroundConverter` — or running `SnacksConverter.FixedUpdate` at `100,000×` warp — triggers `"Missing Soil"` and recycles **`0.0` Soil**, causing false starvation.
   - Similarly, when `Snacks` approaches full capacity (`headroom < output`), foreground `SnacksConverter.FixedUpdate()` consumes full `Soil` while discarding excess `Snacks`.

### 2.2 EVA Kerbal Processing Audit

- KSP's `Vessel.isEVA` is strictly `this.vesselType == VesselType.EVA` (`11`), valid identically for **active**, **loaded**, and **unloaded** EVA Kerbals (distinct from External Command Seats, whose vessel type is `Rover`/`Ship`/etc.).
- Vanilla `SnacksUtils.dll` processes EVA Kerbals in five places:
  1. `SnacksScenario.IsProcessableVessel` does not exclude `VesselType.EVA (11)`.
  2. `SnacksScenario.onCrewOnEva` / `onVesselLoaded` invoke `SnacksEVAResource.onCrewEVA`, deducting `1.0` Snack from the exited vessel into `AstronautData` (and `onCrewBoardedVessel` is an empty no-op that never returns it).
  3. `ProcessedResource.ConsumeMeals` / `ConsumeResource` branch on `vessel.isEVA` into `ConsumeEVAResource`, consuming EVA rations, logging failure streaks, and posting low-Snacks screen warnings.
  4. `SnacksScenario.createVesselSnackshot` includes EVA vessels in the Snacks HUD window.
  5. `SnacksEvent` (`processAllAssignedEvent`, `processRandomAssignedEvent`, `processRandomCrewPerVesselEvent`) does not skip EVA vessels before checking `PreconditionsValid`.

### 2.3 Foreground & Background Soil Recycler Efficiency Audit (`80%` ECLSS)

- `SoilRecycler.updateProductionEfficiency()`:
  - `baseInputEfficiency = SnacksPerMeal * MealsPerDay * RecyclerCapacity`
  - `productionEfficiency = baseInputEfficiency * (SnacksProperties.RecyclerEfficiency / 100f)`
- `SoilRecycler.PreProcessing()` multiplies both by `crewEfficiencyBonus` (`1 + SpecialistBonusBase + (1 + level) * SpecialistEfficiencyFactor` for `level > 0`, **bug:** fails to reset `crewEfficiencyBonus = 1f` when no specialist is aboard).
- `SnacksBackgroundConverter` constructor reads **stale** saved `inputEfficiency` and `outputEfficiency` from `protoModule.moduleValues` (`persistent.sfs`), never recomputing them from `SnacksProperties.RecyclerEfficiency` or live vessel crew until the vessel is loaded.
- **Target `80%` ECLSS math (`1` Snack/meal × `3` meals/day = `3.0` Snacks/Kerbal-day):**
  - `3.0` Soil/day × `80%` = `2.40` Snacks/day recovered -> **`0.60` net Snacks/Kerbal-day**.
  - `1,000` Snacks / `0.60` = `1,666.67` Kerbin days = **`3.91` Kerbin years/Kerbal** (`426.08` d/yr).
- **ConfigCache Audit (all `32` converter/recycler parts in live game):**
  - `31` `SoilRecycler` parts (`3` Stock `MM_Stock.cfg`, `27` SSPXr `SSPXR-Snacks.cfg`, `1` NF Spacecraft `NFSpacecraftSnacks.cfg`).
  - **Over-unity bug (`104%` perpetual Snacks at `80%`):** `SSPXR-Snacks.cfg` scales `OUTPUT_RESOURCE[Snacks]/Ratio` by `1.3×` (`4.63E-5 -> 6.019E-5`) on `sspx-greenhouse-375-1` (B.A.S.) and `sspx-dome-greenhouse-5-1` without scaling `INPUT_RESOURCE[Soil]/Ratio` (`4.63E-5`), giving `1.3 × 80% = 104%` yield. Fixed in `Snacks_ECLSS80.cfg` by scaling `INPUT_RESOURCE[Soil]/Ratio` to `0.00006019` too (preserving `+30%` throughput at true `80%` mass efficiency).
  - **Broken stock lab processor:** `MM_Stock.cfg` writes `name = SnacksProcessor` (plural) on `Large_Crewed_Lab`, logging `[ERR] Cannot find a PartModule of typename 'SnacksProcessor'` in `KSP.log` (the C# class is `SnackProcessor`, singular). Fixed in `Snacks_ECLSS80.cfg` along with `SNACKS_SIMULATOR/converterWatchlist` and duplicate `SpecialistEfficiencyFactor` keys on SSPXr `SnackProcessor`s.

---

## 3. Harmony Patch & ModuleManager Architecture

### 3.1 `OOPS_SnacksFix.dll` (`net472`, `HarmonyLib` 2.2.1.0)

| # | Target Method (`SnacksUtils.dll`) | Patch Type | Purpose |
|---|---|---|---|
| 1 | `SnacksScenario.IsProcessableVessel(Vessel)` | Prefix | Excludes `null`, non-vessel types (`Debris`, `SpaceObject`, `Unknown`, `Flag`, `DeployedScience*`, `DroppedPart`, `DeployedGroundPart`), `vessel.isEVA`, exempted vessels, and **all uncrewed vessels (`crew == 0`)**. |
| 2 | `SnacksScenario.RunSnackCyleImmediately(double)` | Prefix | Replaces the `runProcessingBatch` coroutine with instant synchronous `BatchWarpEngine.Simulate()` execution (O(1) steady-state fast-forward across multi-year warps, coupled meal + `SoilRecycler` + EC math, dynamic live `SoilRecycler` efficiency sync for unloaded vessels, single atomic write-back, synchronous `postProcessEvents`, single `onSnackTime.Fire()`). |
| 3 | `SnacksScenario.createVesselSnackshot(Vessel)` | Prefix | Skips `vessel.isEVA` so EVA Kerbals do not appear in the Snacks HUD. |
| 4 | `SnacksEVAResource.onCrewEVA(Part, Part)` | Prefix | Skips deducting `Snacks` from the exited vessel on EVA when `exemptEVA = true`. |
| 5 | `ProcessedResource.ConsumeEVAResource(Vessel, SnacksProcessorResult, double)` | Prefix | Defense-in-depth: returns `notApplicable` + `completedSuccessfully = true` with zero consumption/warnings when `exemptEVA = true`. |
| 6 | `SnacksEvent.PreconditionsValid(ProtoCrewMember, Vessel)` | Prefix | Returns `false` when `vessel.isEVA` so random events (`8badf00d`, `hangry`) never hit EVA Kerbals. |
| 7 | `SnacksProperties.get_RecyclerEfficiency()` & `SnacksScenario.OnLoad(ConfigNode)` | Prefix / Postfix | Syncs `SnacksProperties.recyclerEfficiency2` to `80` from `OOPS_SNACKS_CONFIG` (`Snacks_ECLSS80.cfg`) so KSP UI, `SimSnacks`, foreground `SoilRecycler`, and background `SnacksBackgroundConverter` all report and run exact `80%`. |
| 8 | `SoilRecycler.PreProcessing()` | Prefix | Resets `crewEfficiencyBonus = 1f` before specialist check and always refreshes `updateProductionEfficiency()`. |
| 9 | `SnacksConverter.FixedUpdate()` | Prefix (`SoilRecycler` only) | Partial-input and output-headroom scaling (`scale = Min(1, availSoil/soilDemand, snacksHeadroom/snacksPotential, ecScale)`) so loaded `SoilRecycler`s never stall on `"Missing Soil"` at high warp or waste Soil when Snacks are nearly full. |

### 3.2 Coupled Batch Algorithm (`BatchWarpEngine.cs`)

Pure C# (zero Unity/KSP dependencies, shared between `OOPS_SnacksFix.dll` and standalone unit tests):
- Models per-vessel `Snacks`, `Soil`, optional `EC`, per-kerbal meal demands (`SnacksMultiplier`), meal period `T_meal`, vessel phase `VesselRemainingTime`, and active `SoilRecycler` list with per-converter `LastUpdateTime` clamping.
- Runs pre-meal recycling (`[startTime, firstMeal]`), then advances across `N_meals`:
  - **O(1) fast-forward** across homogeneous steady-state streaks (over-capacity recycler, under-capacity recycler before/after Soil-full, or post-starvation empty streaks) while staying strictly clear of boundary transitions.
  - **Exact meal-by-meal stepping** at tank/starvation/mixed-efficiency boundaries, matching `ProcessedResource.ConsumeMeals` `0.999999999` tolerance and per-kerbal success/failure tracking.
- Runs post-meal tail recycling (`[lastMeal, endTime]`) and updates `FinalRemainingTime` in `[0, T_meal)`.
- Guarantees exact conservation (`ΔSnacks = -Consumed + Recycled`, `ΔSoil = +Produced - Recycled` up to tank bounds) and **step-invariance** (a single 20-year jump produces identical resource totals to 25,560 individual meal steps in `< 1 ms`).

### 3.3 `Snacks_ECLSS80.cfg` (ModuleManager Patch)

- Declares `OOPS_SNACKS_CONFIG` (`recyclerEfficiency = 80`, `enforceRecyclerEfficiency = true`, `exemptEVA = true`, `enableDebugLog = false`).
- Normalizes `sspx-greenhouse-375-1` and `sspx-dome-greenhouse-5-1` `SoilRecycler` `INPUT_RESOURCE[Soil]/Ratio` to `0.00006019` (`1:1` with `OUTPUT_RESOURCE[Snacks]`, eliminating `104%` perpetual motion).
- Standardizes `FlowMode = ALL_VESSEL`, `DumpExcess = false`, `AutoShutdown = false` across all `31` `SoilRecycler` parts.
- Repairs `Large_Crewed_Lab` (`SnacksProcessor` -> `SnackProcessor`), cleans duplicate `SpecialistEfficiencyFactor` on SSPXr `SnackProcessor` parts, and ensures `SNACKS_SIMULATOR/converterWatchlist` includes `SnackProcessor`.
