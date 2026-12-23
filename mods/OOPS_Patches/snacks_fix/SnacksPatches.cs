using System;
using System.Collections.Generic;
using HarmonyLib;
using Snacks;
using UnityEngine;

namespace OOPS.SnacksFix
{
    /// <summary>
    /// Cached reflection accessors for private/protected SnacksUtils and BaseConverter members.
    /// Zero per-frame reflection allocations.
    /// </summary>
    internal static class SnacksAccess
    {
        // SnacksScenario private fields & protected methods
        public static readonly AccessTools.FieldRef<SnacksScenario, bool> SnackCycleStarted =
            AccessTools.FieldRefAccess<SnacksScenario, bool>("snackCycleStarted");
        public static readonly AccessTools.FieldRef<SnacksScenario, double> QueuedCycleElapsedTime =
            AccessTools.FieldRefAccess<SnacksScenario, double>("queuedCycleElapsedTime");
        public static readonly AccessTools.FieldRef<SnacksScenario, Dictionary<string, SnacksEvent>> PostProcessEvents =
            AccessTools.FieldRefAccess<SnacksScenario, Dictionary<string, SnacksEvent>>("postProcessEvents");

        public static readonly Func<SnacksScenario, Vessel[]> GetProcessingVessels =
            AccessTools.MethodDelegate<Func<SnacksScenario, Vessel[]>>(
                AccessTools.Method(typeof(SnacksScenario), "GetProcessingVessels"));
        public static readonly Action<SnacksScenario> RefreshBackgroundConverters =
            AccessTools.MethodDelegate<Action<SnacksScenario>>(
                AccessTools.Method(typeof(SnacksScenario), "RefreshBackgroundConverters"));
        public static readonly Action<SnacksScenario, Exception> LogProcessingException =
            AccessTools.MethodDelegate<Action<SnacksScenario, Exception>>(
                AccessTools.Method(typeof(SnacksScenario), "LogProcessingException", new[] { typeof(Exception) }));
        public static readonly Action<SnacksScenario> OnGameSettingsApplied =
            AccessTools.MethodDelegate<Action<SnacksScenario>>(
                AccessTools.Method(typeof(SnacksScenario), "onGameSettingsApplied"));

        // BaseResourceProcessor protected members
        public static readonly AccessTools.FieldRef<BaseResourceProcessor, Dictionary<Guid, double>> VesselRemainingTimes =
            AccessTools.FieldRefAccess<BaseResourceProcessor, Dictionary<Guid, double>>("vesselRemainingTimes");
        public static readonly AccessTools.FieldRef<BaseResourceProcessor, double> DefaultRemainingTime =
            AccessTools.FieldRefAccess<BaseResourceProcessor, double>("remainingTime");
        public static readonly Action<BaseResourceProcessor, Vessel, SnacksProcessorResult> ApplyFailureOutcomes =
            AccessTools.MethodDelegate<Action<BaseResourceProcessor, Vessel, SnacksProcessorResult>>(
                AccessTools.Method(typeof(BaseResourceProcessor), "applyFailureOutcomes",
                    new[] { typeof(Vessel), typeof(SnacksProcessorResult) }));

        // SnacksBackgroundConverter private fields
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, ProtoPartSnapshot> BgProtoPart =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, ProtoPartSnapshot>("protoPart");
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, ProtoPartModuleSnapshot> BgModuleSnapshot =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, ProtoPartModuleSnapshot>("moduleSnapshot");
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, List<ResourceRatio>> BgInputList =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, List<ResourceRatio>>("inputList");
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, List<ResourceRatio>> BgOutputList =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, List<ResourceRatio>>("outputList");
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, bool> BgIsGenerator =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, bool>("isGenerator");
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, int> BgMinimumCrew =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, int>("minimumCrew");
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, bool> BgRequiresHomeConnection =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, bool>("requiresHomeConnection");
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, bool> BgRequiresOxygen =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, bool>("requiresOxygen");
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, bool> BgRequiresSplashed =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, bool>("requiresSplashed");
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, double> BgMinimumVesselPercentEc =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, double>("minimumVesselPercentEC");
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, bool> BgUseSpecialistBonus =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, bool>("UseSpecialistBonus");
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, float> BgSpecialistBonusBase =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, float>("SpecialistBonusBase");
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, float> BgSpecialistEfficiencyFactor =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, float>("SpecialistEfficiencyFactor");
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, string> BgExperienceEffect =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, string>("ExperienceEffect");
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, double> BgLastUpdateTime =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, double>("lastUpdateTime");
        public static readonly AccessTools.FieldRef<SnacksBackgroundConverter, bool> BgHasLastUpdateTime =
            AccessTools.FieldRefAccess<SnacksBackgroundConverter, bool>("hasLastUpdateTime");

        // SoilRecycler / SnackProcessor / SnacksConverter / BaseConverter protected members
        public static readonly AccessTools.FieldRef<SoilRecycler, double> BaseInputEfficiency =
            AccessTools.FieldRefAccess<SoilRecycler, double>("baseInputEfficiency");
        public static readonly AccessTools.FieldRef<SnackProcessor, double> ProductionEfficiency =
            AccessTools.FieldRefAccess<SnackProcessor, double>("productionEfficiency");
        public static readonly AccessTools.FieldRef<SnacksConverter, float> CrewEfficiencyBonus =
            AccessTools.FieldRefAccess<SnacksConverter, float>("crewEfficiencyBonus");
        public static readonly AccessTools.FieldRef<BaseConverter, double> LastUpdateTime =
            AccessTools.FieldRefAccess<BaseConverter, double>("lastUpdateTime");
        public static readonly Func<BaseConverter, double> GetDeltaTime =
            AccessTools.MethodDelegate<Func<BaseConverter, double>>(
                AccessTools.Method(typeof(BaseConverter), "GetDeltaTime"));
        public static readonly Action<BaseConverter> UpdateConverterStatus =
            AccessTools.MethodDelegate<Action<BaseConverter>>(
                AccessTools.Method(typeof(BaseConverter), "UpdateConverterStatus"));
        public static readonly Action<BaseConverter> PreProcessing =
            AccessTools.MethodDelegate<Action<BaseConverter>>(
                AccessTools.Method(typeof(BaseConverter), "PreProcessing"));
        public static readonly Action<BaseConverter> CheckForShutdown =
            AccessTools.MethodDelegate<Action<BaseConverter>>(
                AccessTools.Method(typeof(BaseConverter), "CheckForShutdown"));
        public static readonly Action<BaseConverter> PostUpdateCleanup =
            AccessTools.MethodDelegate<Action<BaseConverter>>(
                AccessTools.Method(typeof(BaseConverter), "PostUpdateCleanup"));
        public static readonly Func<BaseConverter, string, int> HasSpecialist =
            AccessTools.MethodDelegate<Func<BaseConverter, string, int>>(
                AccessTools.Method(typeof(BaseConverter), "HasSpecialist", new[] { typeof(string) }));
    }

    // -------------------------------------------------------------------------
    // Patch 1: Filter out uncrewed vessels, EVA Kerbals, and non-vessel objects
    // -------------------------------------------------------------------------
    [HarmonyPatch(typeof(SnacksScenario), "IsProcessableVessel")]
    internal static class Patch_IsProcessableVessel
    {
        private static bool Prefix(SnacksScenario __instance, Vessel vessel, ref bool __result)
        {
            if (vessel == null)
            {
                __result = false;
                return false;
            }

            int crewCount;
            if (vessel.loaded)
            {
                crewCount = vessel.GetCrewCount();
            }
            else if (vessel.protoVessel != null)
            {
                crewCount = vessel.protoVessel.GetVesselCrew().Count;
            }
            else
            {
                crewCount = 0;
            }

            __result = BatchWarpEngine.ShouldProcessVessel(
                (int)vessel.vesselType,
                vessel.isEVA,
                __instance.isExemptFromProcessors(vessel.id),
                crewCount,
                SnacksFixConfig.ExemptEva);
            return false;
        }
    }

    // -------------------------------------------------------------------------
    // Patch 2: Instant synchronous coupled batch warp processor
    // -------------------------------------------------------------------------
    [HarmonyPatch(typeof(SnacksScenario), "RunSnackCyleImmediately", new[] { typeof(double) })]
    internal static class Patch_RunSnackCycleImmediately
    {
        private static bool _inBatch;

        private static bool Prefix(SnacksScenario __instance, double secondsElapsed)
        {
            if (secondsElapsed <= 0.0 || double.IsNaN(secondsElapsed) || double.IsInfinity(secondsElapsed))
                return false;

            if (_inBatch)
            {
                SnacksAccess.QueuedCycleElapsedTime(__instance) += secondsElapsed;
                return false;
            }

            _inBatch = true;
            SnacksAccess.SnackCycleStarted(__instance) = true;
            try
            {
                double totalElapsed = secondsElapsed;
                double queued = SnacksAccess.QueuedCycleElapsedTime(__instance);
                if (queued > 0.0 && !double.IsNaN(queued) && !double.IsInfinity(queued))
                {
                    totalElapsed += queued;
                    SnacksAccess.QueuedCycleElapsedTime(__instance) = 0.0;
                }

                double endTime = Planetarium.GetUniversalTime();
                double startTime = endTime - totalElapsed;

                // Refresh unloaded background converter inventory ONCE per batch.
                SnacksAccess.RefreshBackgroundConverters(__instance);

                Vessel[] vessels = SnacksAccess.GetProcessingVessels(__instance);
                if (vessels != null && vessels.Length > 0)
                {
                    for (int i = 0; i < vessels.Length; i++)
                    {
                        Vessel vessel = vessels[i];
                        if (vessel == null)
                            continue;
                        if (SnacksFixConfig.ExemptEva && vessel.isEVA)
                            continue;

                        try
                        {
                            ProcessVesselBatch(__instance, vessel, totalElapsed, startTime, endTime);
                        }
                        catch (Exception ex)
                        {
                            SnacksAccess.LogProcessingException(__instance, ex);
                        }
                    }
                }

                // Run post-process events synchronously without WaitForFixedUpdate yields.
                Dictionary<string, SnacksEvent> postEvents = SnacksAccess.PostProcessEvents(__instance);
                if (postEvents != null && postEvents.Count > 0)
                {
                    string[] keys = new string[postEvents.Count];
                    postEvents.Keys.CopyTo(keys, 0);
                    for (int i = 0; i < keys.Length; i++)
                    {
                        try
                        {
                            SnacksEvent ev = postEvents[keys[i]];
                            if (ev != null)
                                ev.ProcessEvent(totalElapsed);
                        }
                        catch (Exception ex)
                        {
                            SnacksAccess.LogProcessingException(__instance, ex);
                        }
                    }
                }

                SnacksScenario.onSnackTime.Fire();

                if (SnacksFixConfig.EnableDebugLog)
                {
                    Debug.Log(
                        SnacksFixConfig.LogPrefix + "Instant batch completed: dt=" +
                        totalElapsed.ToString("F1") + "s across " +
                        (vessels != null ? vessels.Length : 0) + " crewed vessel(s).");
                }
            }
            catch (Exception ex)
            {
                SnacksAccess.LogProcessingException(__instance, ex);
            }
            finally
            {
                SnacksAccess.SnackCycleStarted(__instance) = false;
                _inBatch = false;
            }

            return false;
        }

        private static void ProcessVesselBatch(
            SnacksScenario scenario,
            Vessel vessel,
            double totalElapsed,
            double startTime,
            double endTime)
        {
            List<ProtoCrewMember> rawCrew = vessel.loaded
                ? vessel.GetVesselCrew()
                : (vessel.protoVessel != null ? vessel.protoVessel.GetVesselCrew() : null);
            if (rawCrew == null || rawCrew.Count == 0)
                return;

            int nonTouristCount = 0;
            for (int i = 0; i < rawCrew.Count; i++)
            {
                if (rawCrew[i] != null && rawCrew[i].type != ProtoCrewMember.KerbalType.Tourist)
                    nonTouristCount++;
            }
            if (nonTouristCount <= 0)
                return;

            int crewCapacity = scenario.GetCrewCapacity(vessel);
            List<BaseResourceProcessor> processors = scenario.resourceProcessors;
            if (processors == null)
                return;

            for (int p = 0; p < processors.Count; p++)
            {
                BaseResourceProcessor processor = processors[p];
                if (processor == null || !processor.isActivated)
                    continue;

                SnacksResourceProcessor snacksProc = processor as SnacksResourceProcessor;
                if (snacksProc != null)
                {
                    ProcessSnacksBatch(scenario, snacksProc, vessel, totalElapsed, startTime, endTime, crewCapacity);
                }
                else
                {
                    processor.ProcessResources(vessel, totalElapsed, nonTouristCount, crewCapacity);
                }
            }
        }

        private static void ProcessSnacksBatch(
            SnacksScenario scenario,
            SnacksResourceProcessor processor,
            Vessel vessel,
            double totalElapsed,
            double startTime,
            double endTime,
            int crewCapacity)
        {
            Dictionary<Guid, double> timers = SnacksAccess.VesselRemainingTimes(processor);
            double prevRemaining;
            if (!timers.TryGetValue(vessel.id, out prevRemaining))
                prevRemaining = SnacksAccess.DefaultRemainingTime(processor);

            double mealPeriod = processor.secondsPerCycle;
            long expectedMeals = mealPeriod > 0.0 ? (long)Math.Floor((prevRemaining + totalElapsed) / mealPeriod) : 0;

            // Resolve eligible crew (non-exempt, non-tourist, passing processor preconditions).
            ProtoCrewMember[] nonExempt = scenario.GetNonExemptCrew(vessel);
            List<ProtoCrewMember> eligibleCrew = new List<ProtoCrewMember>();
            List<double> mealDemands = new List<double>();
            double baseMeal = processor.inputList != null && processor.inputList.Count > 0
                ? processor.inputList[0].amount
                : SnacksProperties.SnacksPerMeal;

            if (nonExempt != null)
            {
                for (int i = 0; i < nonExempt.Length; i++)
                {
                    ProtoCrewMember pcm = nonExempt[i];
                    if (pcm == null || pcm.type == ProtoCrewMember.KerbalType.Tourist)
                        continue;

                    bool valid = true;
                    if (processor.preconditions != null)
                    {
                        for (int k = 0; k < processor.preconditions.Count; k++)
                        {
                            if (!processor.preconditions[k].IsValid(pcm, vessel))
                            {
                                valid = false;
                                break;
                            }
                        }
                    }

                    if (!valid)
                        continue;

                    AstronautData data = scenario.GetAstronautData(pcm);
                    if (data != null && data.isExempt)
                        continue;

                    double mult = data != null ? data.SnacksMultiplier : 1.0;
                    eligibleCrew.Add(pcm);
                    mealDemands.Add(baseMeal * mult);
                }
            }

            // Read vessel resource totals (Snacks, Soil, optional EC).
            List<ProtoPartResourceSnapshot> snacksSnaps = new List<ProtoPartResourceSnapshot>();
            List<ProtoPartResourceSnapshot> soilSnaps = new List<ProtoPartResourceSnapshot>();
            List<ProtoPartResourceSnapshot> ecSnaps = new List<ProtoPartResourceSnapshot>();

            double snacksAmount = 0.0, snacksMax = 0.0;
            double soilAmount = 0.0, soilMax = 0.0;
            double ecAmount = 0.0, ecMax = 0.0;

            ProcessedResource.GetResourceTotals(vessel, SnacksProperties.SnacksResourceName, out snacksAmount, out snacksMax, snacksSnaps);
            ProcessedResource.GetResourceTotals(vessel, SnacksProperties.SoilResourceName, out soilAmount, out soilMax, soilSnaps);

            bool consumeEc = !vessel.loaded && !CheatOptions.InfiniteElectricity && !CheatOptions.InfinitePropellant && SnacksProperties.ConsumeECInBackground;
            if (consumeEc)
                ProcessedResource.GetResourceTotals(vessel, "ElectricCharge", out ecAmount, out ecMax, ecSnaps);

            // Gather active recyclers (unloaded background converters; or loaded recyclers on multi-meal jumps).
            List<RecyclerSpec> recyclerSpecs = new List<RecyclerSpec>();
            List<SnacksBackgroundConverter> soilBgConverters = new List<SnacksBackgroundConverter>();
            List<SnacksBackgroundConverter> otherBgConverters = new List<SnacksBackgroundConverter>();
            List<SnacksBackgroundConverter> generatorBgConverters = new List<SnacksBackgroundConverter>();
            List<SoilRecycler> loadedRecyclers = new List<SoilRecycler>();
            double ecGenPerSec = 0.0;

            if (!vessel.loaded)
            {
                List<SnacksBackgroundConverter> bgList;
                if (scenario.backgroundConverters != null &&
                    scenario.backgroundConverters.TryGetValue(vessel, out bgList) &&
                    bgList != null)
                {
                    CollectUnloadedConverters(
                        vessel, bgList, recyclerSpecs, soilBgConverters,
                        otherBgConverters, generatorBgConverters, ref ecGenPerSec);
                }
            }
            else if (expectedMeals > 1)
            {
                // Multi-meal single-frame jump while vessel is loaded: couple loaded SoilRecyclers too
                // and sync their lastUpdateTime to endTime so foreground FixedUpdate does not double-count.
                CollectLoadedRecyclers(vessel, recyclerSpecs, loadedRecyclers);
            }

            VesselBatchState batchState = new VesselBatchState
            {
                SnacksAmount = snacksAmount,
                SnacksMax = snacksMax,
                SoilAmount = soilAmount,
                SoilMax = soilMax,
                ConsumeEc = consumeEc,
                EcAmount = ecAmount,
                EcMax = ecMax,
                EcGenerationPerSec = ecGenPerSec,
                RecyclersEnabled = SnacksProperties.RecyclersEnabled,
                MealPeriodSeconds = mealPeriod,
                VesselRemainingTime = prevRemaining,
                CrewMealDemands = mealDemands.ToArray(),
                Recyclers = recyclerSpecs,
                StartTime = startTime,
                EndTime = endTime
            };

            VesselBatchResult batchResult = BatchWarpEngine.Simulate(batchState);

            // Update per-vessel meal phase accumulator.
            timers[vessel.id] = batchResult.FinalRemainingTime;

            // Apply net Snacks, Soil, and EC deltas atomically back to the vessel.
            ApplyResourceDelta(vessel, SnacksProperties.SnacksResourceName, batchResult.FinalSnacks - snacksAmount, snacksSnaps);
            if (soilMax > 0.0)
                ApplyResourceDelta(vessel, SnacksProperties.SoilResourceName, batchResult.FinalSoil - soilAmount, soilSnaps);
            if (consumeEc && ecMax > 0.0)
                ApplyResourceDelta(vessel, "ElectricCharge", batchResult.FinalEc - ecAmount, ecSnaps);

            // Sync converter timestamps so neither background nor foreground double-processes this interval.
            if (!vessel.loaded && vessel.protoVessel != null)
            {
                for (int i = 0; i < soilBgConverters.Count; i++)
                    soilBgConverters[i].PostProcess(vessel.protoVessel, endTime);

                for (int i = 0; i < generatorBgConverters.Count; i++)
                    generatorBgConverters[i].PostProcess(vessel.protoVessel, endTime);

                for (int i = 0; i < otherBgConverters.Count; i++)
                    RunOtherBackgroundConverter(scenario, otherBgConverters[i], vessel.protoVessel, totalElapsed, endTime);
            }
            else if (loadedRecyclers.Count > 0)
            {
                for (int i = 0; i < loadedRecyclers.Count; i++)
                    SnacksAccess.LastUpdateTime(loadedRecyclers[i]) = endTime;
            }

            // Update AstronautData success/failure streaks and trigger failure outcomes if any meal failed.
            if (!batchResult.NotApplicable && batchResult.MealsProcessed > 0 && eligibleCrew.Count > 0)
            {
                UpdateAstronautBatchData(
                    scenario, processor, vessel, eligibleCrew, crewCapacity,
                    batchResult, snacksMax, soilMax);
            }
        }

        private static void CollectUnloadedConverters(
            Vessel vessel,
            List<SnacksBackgroundConverter> bgList,
            List<RecyclerSpec> recyclerSpecs,
            List<SnacksBackgroundConverter> soilBgConverters,
            List<SnacksBackgroundConverter> otherBgConverters,
            List<SnacksBackgroundConverter> generatorBgConverters,
            ref double ecGenPerSec)
        {
            ProtoVessel pv = vessel.protoVessel;
            List<ProtoCrewMember> vesselCrew = pv != null ? pv.GetVesselCrew() : null;

            for (int i = 0; i < bgList.Count; i++)
            {
                SnacksBackgroundConverter conv = bgList[i];
                if (conv == null || !conv.IsActivated)
                    continue;

                if (SnacksAccess.BgIsGenerator(conv))
                {
                    generatorBgConverters.Add(conv);
                    List<ResourceRatio> genOutputs = SnacksAccess.BgOutputList(conv);
                    if (genOutputs != null)
                    {
                        for (int k = 0; k < genOutputs.Count; k++)
                        {
                            if (genOutputs[k].ResourceName == "ElectricCharge")
                                ecGenPerSec += genOutputs[k].Ratio * conv.outputEfficiency;
                        }
                    }
                    continue;
                }

                if (conv.moduleName == "SoilRecycler")
                {
                    if (!CheckUnloadedConverterConditions(conv, vessel))
                        continue;

                    RefreshUnloadedSoilRecyclerEfficiency(conv, vesselCrew);
                    soilBgConverters.Add(conv);

                    double soilRatio = FindRatio(SnacksAccess.BgInputList(conv), SnacksProperties.SoilResourceName);
                    double snacksRatio = FindRatio(SnacksAccess.BgOutputList(conv), SnacksProperties.SnacksResourceName);
                    double ecRatio = FindRatio(SnacksAccess.BgInputList(conv), "ElectricCharge");

                    if (soilRatio > 0.0 && snacksRatio > 0.0)
                    {
                        recyclerSpecs.Add(new RecyclerSpec
                        {
                            SoilRatePerSec = soilRatio * conv.inputEfficiency,
                            SnacksRatePerSec = snacksRatio * conv.outputEfficiency,
                            EcRatePerSec = ecRatio,
                            MinimumVesselPercentEc = SnacksAccess.BgMinimumVesselPercentEc(conv),
                            LastUpdateTime = SnacksAccess.BgLastUpdateTime(conv),
                            HasLastUpdateTime = SnacksAccess.BgHasLastUpdateTime(conv)
                        });
                    }
                    continue;
                }

                otherBgConverters.Add(conv);
            }
        }

        private static void CollectLoadedRecyclers(
            Vessel vessel,
            List<RecyclerSpec> recyclerSpecs,
            List<SoilRecycler> loadedRecyclers)
        {
            List<SoilRecycler> modules = vessel.FindPartModulesImplementing<SoilRecycler>();
            if (modules == null)
                return;

            for (int i = 0; i < modules.Count; i++)
            {
                SoilRecycler sr = modules[i];
                if (sr == null || (!sr.IsActivated && !sr.AlwaysActive))
                    continue;

                if (sr.requiresSplashed && !vessel.Splashed)
                    continue;
                if (sr.requiresOxygen && (vessel.mainBody == null || !vessel.mainBody.atmosphereContainsOxygen))
                    continue;
                if (sr.requiresHomeConnection && CommNet.CommNetScenario.CommNetEnabled &&
                    (vessel.connection == null || !vessel.connection.IsConnectedHome))
                    continue;
                if (sr.minimumCrew > 0 && (sr.part == null || sr.part.protoModuleCrew.Count < sr.minimumCrew))
                    continue;

                SnacksAccess.PreProcessing(sr);
                double soilRatio = FindRatio(sr.inputList, SnacksProperties.SoilResourceName);
                double snacksRatio = FindRatio(sr.outputList, SnacksProperties.SnacksResourceName);
                if (soilRatio <= 0.0 || snacksRatio <= 0.0)
                    continue;

                loadedRecyclers.Add(sr);
                double lastUp = SnacksAccess.LastUpdateTime(sr);
                recyclerSpecs.Add(new RecyclerSpec
                {
                    SoilRatePerSec = soilRatio * sr.inputEfficiency,
                    SnacksRatePerSec = snacksRatio * sr.outputEfficiency,
                    EcRatePerSec = 0.0,
                    MinimumVesselPercentEc = sr.minimumVesselPercentEC,
                    LastUpdateTime = lastUp,
                    HasLastUpdateTime = lastUp > 0.0
                });
            }
        }

        private static bool CheckUnloadedConverterConditions(SnacksBackgroundConverter conv, Vessel vessel)
        {
            ProtoPartSnapshot pps = SnacksAccess.BgProtoPart(conv);
            int minCrew = SnacksAccess.BgMinimumCrew(conv);
            if (minCrew > 0 && (pps == null || pps.protoModuleCrew == null || pps.protoModuleCrew.Count < minCrew))
                return false;
            if (SnacksAccess.BgRequiresSplashed(conv) && !vessel.Splashed)
                return false;
            if (SnacksAccess.BgRequiresOxygen(conv) && (vessel.mainBody == null || !vessel.mainBody.atmosphereContainsOxygen))
                return false;
            if (SnacksAccess.BgRequiresHomeConnection(conv) && CommNet.CommNetScenario.CommNetEnabled &&
                (vessel.connection == null || !vessel.connection.IsConnectedHome))
                return false;
            return true;
        }

        /// <summary>
        /// Dynamically recomputes an unloaded SoilRecycler's inputEfficiency and outputEfficiency
        /// from current SnacksProperties (e.g. 80% recycling) and live vessel crew so unloaded
        /// vessels (such as Hestia 1) immediately reflect 80% ECLSS without needing to load first.
        /// </summary>
        private static void RefreshUnloadedSoilRecyclerEfficiency(
            SnacksBackgroundConverter conv,
            List<ProtoCrewMember> vesselCrew)
        {
            int capacity = ResolveUnloadedRecyclerCapacity(conv);
            if (capacity <= 0)
                return;

            bool useSpec = SnacksAccess.BgUseSpecialistBonus(conv);
            string expEffect = SnacksAccess.BgExperienceEffect(conv);
            int maxLevel = 0;

            if (useSpec && !string.IsNullOrEmpty(expEffect) && vesselCrew != null)
            {
                for (int i = 0; i < vesselCrew.Count; i++)
                {
                    ProtoCrewMember pcm = vesselCrew[i];
                    if (pcm != null && pcm.HasEffect(expEffect) && pcm.experienceLevel > maxLevel)
                        maxLevel = pcm.experienceLevel;
                }
            }

            double inEff, outEff, crewBonus;
            BatchWarpEngine.ComputeRecyclerEfficiencies(
                SnacksProperties.SnacksPerMeal,
                SnacksProperties.MealsPerDay,
                capacity,
                SnacksProperties.RecyclerEfficiency,
                useSpec,
                maxLevel,
                SnacksAccess.BgSpecialistBonusBase(conv),
                SnacksAccess.BgSpecialistEfficiencyFactor(conv),
                out inEff,
                out outEff,
                out crewBonus);

            conv.inputEfficiency = inEff;
            conv.outputEfficiency = outEff;

            ProtoPartModuleSnapshot modSnap = SnacksAccess.BgModuleSnapshot(conv);
            if (modSnap != null && modSnap.moduleValues != null)
            {
                modSnap.moduleValues.SetValue("inputEfficiency", inEff, true);
                modSnap.moduleValues.SetValue("outputEfficiency", outEff, true);
            }
        }

        private static int ResolveUnloadedRecyclerCapacity(SnacksBackgroundConverter conv)
        {
            int capacity = 0;
            ProtoPartModuleSnapshot modSnap = SnacksAccess.BgModuleSnapshot(conv);
            if (modSnap != null && modSnap.moduleValues != null && modSnap.moduleValues.HasValue("RecyclerCapacity"))
            {
                if (int.TryParse(modSnap.moduleValues.GetValue("RecyclerCapacity"), out capacity) && capacity > 0)
                    return capacity;
            }

            ProtoPartSnapshot pps = SnacksAccess.BgProtoPart(conv);
            if (pps != null && pps.partInfo != null && pps.partInfo.partConfig != null)
            {
                ConfigNode[] modules = pps.partInfo.partConfig.GetNodes("MODULE");
                if (modules != null)
                {
                    for (int i = 0; i < modules.Length; i++)
                    {
                        if (modules[i].GetValue("name") == "SoilRecycler" && modules[i].HasValue("RecyclerCapacity"))
                        {
                            if (int.TryParse(modules[i].GetValue("RecyclerCapacity"), out capacity) && capacity > 0)
                                return capacity;
                        }
                    }
                }
            }

            return capacity;
        }

        private static void RunOtherBackgroundConverter(
            SnacksScenario scenario,
            SnacksBackgroundConverter conv,
            ProtoVessel protoVessel,
            double totalElapsed,
            double endTime)
        {
            try
            {
                double dt = conv.GetElapsedTime(totalElapsed, endTime);
                if (dt <= 0.0)
                    return;

                conv.PrepareToProcess(protoVessel);
                conv.CheckRequiredResources(protoVessel, dt);
                conv.ConsumeInputResources(protoVessel, dt);
                conv.ProduceOutputResources(protoVessel, dt);

                if (conv.isMissingResources || conv.isContainerFull)
                    conv.PauseYieldClock(dt);
                else
                    conv.ProduceyieldsList(protoVessel, endTime);

                conv.PostProcess(protoVessel, endTime);
            }
            catch (Exception ex)
            {
                SnacksAccess.LogProcessingException(scenario, ex);
            }
        }

        private static double FindRatio(List<ResourceRatio> list, string resourceName)
        {
            if (list == null)
                return 0.0;
            for (int i = 0; i < list.Count; i++)
            {
                if (list[i].ResourceName == resourceName)
                    return list[i].Ratio;
            }
            return 0.0;
        }

        private static void ApplyResourceDelta(
            Vessel vessel,
            string resourceName,
            double delta,
            List<ProtoPartResourceSnapshot> unloadedSnapshots)
        {
            if (Math.Abs(delta) <= 1e-11)
                return;

            if (delta < 0.0)
                ProcessedResource.RequestResource(vessel, resourceName, -delta, unloadedSnapshots);
            else
                ProcessedResource.AddResource(vessel, resourceName, delta, unloadedSnapshots);
        }

        private static void UpdateAstronautBatchData(
            SnacksScenario scenario,
            SnacksResourceProcessor processor,
            Vessel vessel,
            List<ProtoCrewMember> eligibleCrew,
            int crewCapacity,
            VesselBatchResult batchResult,
            double snacksMax,
            double soilMax)
        {
            List<ProtoCrewMember> failedCrew = new List<ProtoCrewMember>();
            Dictionary<string, bool> mealResults = new Dictionary<string, bool>(eligibleCrew.Count);

            for (int i = 0; i < eligibleCrew.Count; i++)
            {
                ProtoCrewMember pcm = eligibleCrew[i];
                AstronautData data = scenario.GetAstronautData(pcm);
                if (data == null || data.isExempt)
                    continue;

                long succ = batchResult.ConsecutiveSuccesses[i];
                long fail = batchResult.ConsecutiveFailures[i];
                bool hadSuccess = batchResult.HadAnySuccess[i];

                if (fail > 0)
                {
                    int priorFails = 0;
                    if (!hadSuccess)
                        data.processedResourceFailures.TryGetValue(SnacksProperties.SnacksResourceName, out priorFails);

                    long totalFails = Math.Min((long)int.MaxValue, priorFails + fail);
                    data.processedResourceFailures[SnacksProperties.SnacksResourceName] = (int)totalFails;
                    data.processedResourceSuccesses.Remove(SnacksProperties.SnacksResourceName);

                    mealResults[pcm.name] = false;
                    failedCrew.Add(pcm);
                }
                else if (succ > 0)
                {
                    int priorSucc = 0;
                    data.processedResourceSuccesses.TryGetValue(SnacksProperties.SnacksResourceName, out priorSucc);
                    long totalSucc = Math.Min((long)int.MaxValue, priorSucc + succ);
                    data.processedResourceSuccesses[SnacksProperties.SnacksResourceName] = (int)totalSucc;
                    data.processedResourceFailures.Remove(SnacksProperties.SnacksResourceName);

                    if (SnacksProperties.RecyclersEnabled && soilMax > 0.0 && batchResult.TotalSoilProduced > 0.0)
                    {
                        int priorSoilSucc = 0;
                        data.processedResourceSuccesses.TryGetValue(SnacksProperties.SoilResourceName, out priorSoilSucc);
                        long totalSoilSucc = Math.Min((long)int.MaxValue, priorSoilSucc + succ);
                        data.processedResourceSuccesses[SnacksProperties.SoilResourceName] = (int)totalSoilSucc;
                        data.processedResourceFailures.Remove(SnacksProperties.SoilResourceName);
                    }

                    mealResults[pcm.name] = true;
                }
            }

            if (failedCrew.Count > 0)
            {
                SnacksProcessorResult failResult = new SnacksProcessorResult
                {
                    resourceName = SnacksProperties.SnacksResourceName,
                    resultType = SnacksResultType.resultConsumption,
                    crewCount = eligibleCrew.Count,
                    crewCapacity = crewCapacity,
                    appliedPerCrew = true,
                    completedSuccessfully = false,
                    currentAmount = batchResult.FinalSnacks,
                    maxAmount = snacksMax,
                    consumedAmount = batchResult.TotalSnacksConsumed,
                    affectedKerbalCount = failedCrew.Count,
                    mealResults = mealResults,
                    afftectedAstronauts = failedCrew
                };

                SnacksAccess.ApplyFailureOutcomes(processor, vessel, failResult);
            }
        }
    }

    // -------------------------------------------------------------------------
    // Patches 3-6: Complete EVA Exemption (HUD, onCrewEVA, ConsumeEVAResource, Events)
    // -------------------------------------------------------------------------
    [HarmonyPatch(typeof(SnacksScenario), "createVesselSnackshot")]
    internal static class Patch_CreateVesselSnackshot
    {
        private static bool Prefix(Vessel vessel, ref VesselSnackshot __result)
        {
            if (SnacksFixConfig.ExemptEva && vessel != null && vessel.isEVA)
            {
                __result = null;
                return false;
            }
            return true;
        }
    }

    [HarmonyPatch(typeof(SnacksEVAResource), "onCrewEVA")]
    internal static class Patch_SnacksEVAResource_OnCrewEVA
    {
        private static bool Prefix(SnacksEVAResource __instance)
        {
            if (SnacksFixConfig.ExemptEva && __instance != null &&
                __instance.resourceName == SnacksProperties.SnacksResourceName)
            {
                return false;
            }
            return true;
        }
    }

    [HarmonyPatch(typeof(ProcessedResource), "ConsumeEVAResource",
        new[] { typeof(Vessel), typeof(SnacksProcessorResult), typeof(double) })]
    internal static class Patch_ConsumeEVAResource
    {
        private static bool Prefix(SnacksProcessorResult result, ref SnacksProcessorResult __result)
        {
            if (!SnacksFixConfig.ExemptEva)
                return true;

            result.resultType = SnacksResultType.notApplicable;
            result.completedSuccessfully = true;
            __result = result;
            return false;
        }
    }

    [HarmonyPatch(typeof(SnacksEvent), "PreconditionsValid",
        new[] { typeof(ProtoCrewMember), typeof(Vessel) })]
    internal static class Patch_SnacksEvent_PreconditionsValid
    {
        private static bool Prefix(Vessel vessel, ref bool __result)
        {
            if (SnacksFixConfig.ExemptEva && vessel != null && vessel.isEVA)
            {
                __result = false;
                return false;
            }
            return true;
        }
    }

    // -------------------------------------------------------------------------
    // Patch 7: Consistent 80% RecyclerEfficiency across Settings, UI, SimSnacks & Flight
    // -------------------------------------------------------------------------
    [HarmonyPatch(typeof(SnacksProperties), nameof(SnacksProperties.RecyclerEfficiency), MethodType.Getter)]
    internal static class Patch_RecyclerEfficiency
    {
        private static bool Prefix(ref float __result)
        {
            if (!SnacksFixConfig.EnforceRecyclerEfficiency)
                return true;

            int target = SnacksFixConfig.RecyclerEfficiency;
            if (HighLogic.CurrentGame != null && HighLogic.CurrentGame.Parameters != null)
            {
                SnacksProperties props = HighLogic.CurrentGame.Parameters.CustomParams<SnacksProperties>();
                if (props != null && props.recyclerEfficiency2 != target)
                    props.recyclerEfficiency2 = target;
            }

            __result = (float)target;
            return false;
        }
    }

    [HarmonyPatch(typeof(SnacksScenario), "OnLoad", new[] { typeof(ConfigNode) })]
    internal static class Patch_SnacksScenario_OnLoad
    {
        private static void Postfix(SnacksScenario __instance)
        {
            if (!SnacksFixConfig.EnforceRecyclerEfficiency)
                return;

            if (HighLogic.CurrentGame != null && HighLogic.CurrentGame.Parameters != null)
            {
                SnacksProperties props = HighLogic.CurrentGame.Parameters.CustomParams<SnacksProperties>();
                if (props != null && props.recyclerEfficiency2 != SnacksFixConfig.RecyclerEfficiency)
                {
                    int oldVal = props.recyclerEfficiency2;
                    props.recyclerEfficiency2 = SnacksFixConfig.RecyclerEfficiency;
                    Debug.Log(
                        SnacksFixConfig.LogPrefix + "Updated save SnacksProperties.recyclerEfficiency2: " +
                        oldVal + "% -> " + SnacksFixConfig.RecyclerEfficiency + "%.");
                }
            }

            if (__instance != null)
                SnacksAccess.OnGameSettingsApplied(__instance);
        }
    }

    // -------------------------------------------------------------------------
    // Patch 8: SoilRecycler.PreProcessing — reset stale crewEfficiencyBonus & refresh 80%
    // -------------------------------------------------------------------------
    [HarmonyPatch(typeof(SoilRecycler), "PreProcessing")]
    internal static class Patch_SoilRecycler_PreProcessing
    {
        private static bool Prefix(SoilRecycler __instance)
        {
            int specialistLevel = 0;
            if (HighLogic.LoadedSceneIsFlight && __instance.UseSpecialistBonus &&
                !string.IsNullOrEmpty(__instance.ExperienceEffect))
            {
                specialistLevel = SnacksAccess.HasSpecialist(__instance, __instance.ExperienceEffect);
            }

            double inEff, outEff, crewBonus;
            BatchWarpEngine.ComputeRecyclerEfficiencies(
                SnacksProperties.SnacksPerMeal,
                SnacksProperties.MealsPerDay,
                __instance.RecyclerCapacity,
                SnacksProperties.RecyclerEfficiency,
                __instance.UseSpecialistBonus,
                specialistLevel,
                __instance.SpecialistBonusBase,
                __instance.SpecialistEfficiencyFactor,
                out inEff,
                out outEff,
                out crewBonus);

            SnacksAccess.CrewEfficiencyBonus(__instance) = (float)crewBonus;
            SnacksAccess.BaseInputEfficiency(__instance) =
                SnacksProperties.SnacksPerMeal * SnacksProperties.MealsPerDay * __instance.RecyclerCapacity;
            SnacksAccess.ProductionEfficiency(__instance) =
                SnacksAccess.BaseInputEfficiency(__instance) * (SnacksProperties.RecyclerEfficiency / 100.0);
            __instance.inputEfficiency = inEff;
            __instance.outputEfficiency = outEff;

            return false;
        }
    }

    // -------------------------------------------------------------------------
    // Patch 9: Loaded foreground SoilRecycler partial-scaling FixedUpdate
    // -------------------------------------------------------------------------
    [HarmonyPatch(typeof(SnacksConverter), "FixedUpdate")]
    internal static class Patch_SoilRecycler_FixedUpdate
    {
        private static bool Prefix(SnacksConverter __instance)
        {
            SoilRecycler recycler = __instance as SoilRecycler;
            if (recycler == null)
                return true;

            double deltaTime = SnacksAccess.GetDeltaTime(recycler);
            SnacksAccess.LastUpdateTime(recycler) = Planetarium.GetUniversalTime();
            SnacksAccess.UpdateConverterStatus(recycler);

            if (recycler.AlwaysActive)
                recycler.IsActivated = true;

            if (recycler.IsActivated && deltaTime > 0.0 && recycler.part != null && recycler.part.vessel != null)
            {
                RunLoadedSoilRecyclerTick(recycler, deltaTime);
            }

            SnacksAccess.CheckForShutdown(recycler);
            SnacksAccess.PostUpdateCleanup(recycler);
            return false;
        }

        private static void RunLoadedSoilRecyclerTick(SoilRecycler recycler, double deltaTime)
        {
            Vessel vessel = recycler.part.vessel;
            SnacksAccess.PreProcessing(recycler);

            if (recycler.requiresSplashed && !vessel.Splashed)
            {
                recycler.status = "Vessel must be in water";
                return;
            }
            if (recycler.requiresOxygen && (vessel.mainBody == null || !vessel.mainBody.atmosphereContainsOxygen))
            {
                recycler.status = "Requires oxygenated atmosphere";
                return;
            }
            if (recycler.requiresHomeConnection && CommNet.CommNetScenario.CommNetEnabled &&
                (vessel.connection == null || !vessel.connection.IsConnectedHome))
            {
                recycler.status = "Requires home connection";
                return;
            }
            if (recycler.minimumCrew > 0 && recycler.part.protoModuleCrew.Count < recycler.minimumCrew)
            {
                recycler.status = "Needs more crew (" + recycler.part.protoModuleCrew.Count + "/" + recycler.minimumCrew + ")";
                return;
            }

            PartResourceDefinitionList defs = PartResourceLibrary.Instance.resourceDefinitions;
            PartResourceDefinition soilDef = defs[SnacksProperties.SoilResourceName];
            PartResourceDefinition snacksDef = defs[SnacksProperties.SnacksResourceName];
            PartResourceDefinition ecDef = defs["ElectricCharge"];
            if (soilDef == null || snacksDef == null)
                return;

            double soilRatio = 0.0, ecRatio = 0.0, snacksRatio = 0.0;
            ResourceFlowMode soilFlow = ResourceFlowMode.ALL_VESSEL;
            ResourceFlowMode ecFlow = ResourceFlowMode.STAGE_PRIORITY_FLOW;
            ResourceFlowMode snacksFlow = ResourceFlowMode.ALL_VESSEL;

            for (int i = 0; i < recycler.inputList.Count; i++)
            {
                ResourceRatio r = recycler.inputList[i];
                if (r.ResourceName == SnacksProperties.SoilResourceName)
                {
                    soilRatio = r.Ratio;
                    soilFlow = NormalizeFlowMode(r.FlowMode);
                }
                else if (r.ResourceName == "ElectricCharge")
                {
                    ecRatio = r.Ratio;
                    ecFlow = NormalizeFlowMode(r.FlowMode);
                    recycler.ecPerSec = -r.Ratio;
                }
            }

            for (int i = 0; i < recycler.outputList.Count; i++)
            {
                ResourceRatio r = recycler.outputList[i];
                if (r.ResourceName == SnacksProperties.SnacksResourceName)
                {
                    snacksRatio = r.Ratio;
                    snacksFlow = NormalizeFlowMode(r.FlowMode);
                }
            }

            double availSoil, maxSoil, availSnacks, maxSnacks, availEc = 0.0, maxEc = 0.0;
            recycler.part.GetConnectedResourceTotals(soilDef.id, out availSoil, out maxSoil, true);
            recycler.part.GetConnectedResourceTotals(snacksDef.id, out availSnacks, out maxSnacks, true);
            if (ecDef != null && ecRatio > 0.0)
                recycler.part.GetConnectedResourceTotals(ecDef.id, out availEc, out maxEc, true);

            ForegroundStepResult step = BatchWarpEngine.ComputeForegroundStep(
                deltaTime,
                soilRatio * recycler.inputEfficiency,
                snacksRatio * recycler.outputEfficiency,
                ecRatio,
                availSoil,
                availSnacks,
                maxSnacks,
                availEc,
                maxEc,
                recycler.minimumVesselPercentEC,
                CheatOptions.InfinitePropellant,
                CheatOptions.InfiniteElectricity);

            recycler.status = step.Status;
            if (step.ShouldAutoShutdown && recycler.AutoShutdown)
            {
                recycler.StopResourceConverter();
                return;
            }

            if (step.ScaleFactor <= 0.0)
                return;

            if (step.SoilConsumed > 0.0)
                recycler.part.RequestResource(soilDef.id, step.SoilConsumed, soilFlow);
            if (step.EcConsumed > 0.0 && ecDef != null)
                recycler.part.RequestResource(ecDef.id, step.EcConsumed, ecFlow);
            if (step.SnacksProduced > 0.0)
                recycler.part.RequestResource(snacksDef.id, -step.SnacksProduced, snacksFlow);
        }

        private static ResourceFlowMode NormalizeFlowMode(ResourceFlowMode mode)
        {
            return mode == ResourceFlowMode.NULL ? ResourceFlowMode.STAGE_PRIORITY_FLOW : mode;
        }
    }
}
