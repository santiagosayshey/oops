using System;
using System.Collections.Generic;

namespace OOPS.SnacksFix
{
    /// <summary>
    /// Configuration for a single active SoilRecycler participating in batch warp simulation.
    /// </summary>
    public sealed class RecyclerSpec
    {
        public double SoilRatePerSec;
        public double SnacksRatePerSec;
        public double EcRatePerSec;
        public double MinimumVesselPercentEc;
        public double LastUpdateTime;
        public bool HasLastUpdateTime;
    }

    /// <summary>
    /// Mutable snapshot of a vessel's Snacks/Soil/EC state entering batch warp simulation.
    /// </summary>
    public sealed class VesselBatchState
    {
        public double SnacksAmount;
        public double SnacksMax;
        public double SoilAmount;
        public double SoilMax;

        public bool ConsumeEc;
        public double EcAmount;
        public double EcMax;
        public double EcGenerationPerSec;

        public bool RecyclersEnabled;
        public double MealPeriodSeconds;
        public double VesselRemainingTime;
        public double[] CrewMealDemands;
        public List<RecyclerSpec> Recyclers;

        public double StartTime;
        public double EndTime;
    }

    /// <summary>
    /// Exact aggregate outcome of simulating a vessel across [StartTime, EndTime].
    /// </summary>
    public sealed class VesselBatchResult
    {
        public double FinalSnacks;
        public double FinalSoil;
        public double FinalEc;
        public double FinalRemainingTime;

        public long MealsProcessed;
        public double TotalSnacksConsumed;
        public double TotalSoilProduced;
        public double TotalSoilRecycled;
        public double TotalSnacksRecycled;

        /// <summary>
        /// Per-kerbal final streak counters relative to this batch.
        /// If ConsecutiveFailures[i] > 0, the kerbal ended the batch in a starvation streak
        /// (after any earlier successes in the batch were cleared).
        /// If ConsecutiveFailures[i] == 0 and ConsecutiveSuccesses[i] > 0, the kerbal ate
        /// every meal cleanly (or ended on a success streak).
        /// </summary>
        public long[] ConsecutiveSuccesses;
        public long[] ConsecutiveFailures;
        public bool[] HadAnySuccess;
        public bool[] LastMealSucceeded;
        public bool AnyMealFailed;
        public bool NotApplicable;
    }

    /// <summary>
    /// Result of a single partial-scaling foreground SoilRecycler physics tick.
    /// </summary>
    public struct ForegroundStepResult
    {
        public double SoilConsumed;
        public double SnacksProduced;
        public double EcConsumed;
        public double ScaleFactor;
        public string Status;
        public bool ShouldAutoShutdown;
    }

    /// <summary>
    /// Pure C# coupled meal-consumption + SoilRecycler batch warp math engine.
    /// Zero Unity/KSP dependencies so it compiles into both net472 (KSP) and net8.0 (unit tests).
    /// </summary>
    public static class BatchWarpEngine
    {
        public const double MealTolerance = 0.999999999;
        private const double Epsilon = 1e-12;
        private const double SafetyMargin = 1e-6;

        /// <summary>
        /// Vessel-level eligibility filter used by SnacksScenario.IsProcessableVessel.
        /// VesselType values match stock KSP VesselType enum:
        /// Debris=0, SpaceObject=1, Unknown=2, EVA=11, Flag=12,
        /// DeployedScienceController=13, DeployedSciencePart=14, DroppedPart=15, DeployedGroundPart=16.
        /// </summary>
        public static bool ShouldProcessVessel(
            int vesselType,
            bool isEva,
            bool isExemptVessel,
            int crewCount,
            bool exemptEva)
        {
            if (isExemptVessel)
                return false;
            if (exemptEva && (isEva || vesselType == 11))
                return false;
            if (vesselType == 0 || vesselType == 1 || vesselType == 2 || vesselType == 12 ||
                vesselType == 13 || vesselType == 14 || vesselType == 15 || vesselType == 16)
                return false;
            return crewCount > 0;
        }

        /// <summary>
        /// Computes foreground/background SoilRecycler input &amp; output efficiencies consistently
        /// from game parameters, recycler capacity, and specialist level.
        /// </summary>
        public static void ComputeRecyclerEfficiencies(
            double snacksPerMeal,
            int mealsPerDay,
            int recyclerCapacity,
            double recyclerEfficiencyPercent,
            bool useSpecialistBonus,
            int maxSpecialistLevel,
            double specialistBonusBase,
            double specialistEfficiencyFactor,
            out double inputEfficiency,
            out double outputEfficiency,
            out double crewBonus)
        {
            if (recyclerCapacity < 0)
                recyclerCapacity = 0;
            if (snacksPerMeal < 0.0)
                snacksPerMeal = 0.0;
            if (mealsPerDay < 0)
                mealsPerDay = 0;
            if (recyclerEfficiencyPercent < 0.0)
                recyclerEfficiencyPercent = 0.0;

            double baseInput = snacksPerMeal * mealsPerDay * recyclerCapacity;
            crewBonus = (useSpecialistBonus && maxSpecialistLevel > 0)
                ? (1.0 + specialistBonusBase + (1.0 + maxSpecialistLevel) * specialistEfficiencyFactor)
                : 1.0;

            inputEfficiency = baseInput * crewBonus;
            outputEfficiency = inputEfficiency * (recyclerEfficiencyPercent / 100.0);
        }

        /// <summary>
        /// Computes a single foreground SoilRecycler physics tick with partial-input and
        /// Snacks-headroom scaling so high timewarp never stalls on "Missing Soil" or wastes Soil.
        /// </summary>
        public static ForegroundStepResult ComputeForegroundStep(
            double deltaTime,
            double soilRatePerSec,
            double snacksRatePerSec,
            double ecRatePerSec,
            double availSoil,
            double availSnacks,
            double maxSnacks,
            double availEc,
            double maxEc,
            double minimumVesselPercentEc,
            bool infinitePropellant,
            bool infiniteElectricity)
        {
            ForegroundStepResult res = new ForegroundStepResult
            {
                Status = "A-OK"
            };

            if (deltaTime <= 0.0 || double.IsNaN(deltaTime) || double.IsInfinity(deltaTime))
            {
                res.Status = "Idle";
                return res;
            }

            double snacksHeadroom = Math.Max(0.0, maxSnacks - availSnacks);
            if (maxSnacks <= 0.0 || snacksHeadroom <= 1e-9)
            {
                res.Status = "Snacks is full";
                res.ShouldAutoShutdown = true;
                return res;
            }

            if (!infinitePropellant && availSoil <= 1e-9)
            {
                res.Status = "Idle (no Soil)";
                return res;
            }

            if (!infiniteElectricity && !infinitePropellant && ecRatePerSec > 0.0)
            {
                if (minimumVesselPercentEc > 0.0)
                {
                    if (maxEc <= 0.0 || (availEc / maxEc) <= (minimumVesselPercentEc / 100.0))
                    {
                        res.Status = "Needs more ElectricCharge";
                        return res;
                    }
                }
                if (availEc <= 1e-9)
                {
                    res.Status = "Missing ElectricCharge";
                    return res;
                }
            }

            double soilDemand = Math.Max(0.0, soilRatePerSec) * deltaTime;
            double snacksPotential = Math.Max(0.0, snacksRatePerSec) * deltaTime;
            double ecDemand = Math.Max(0.0, ecRatePerSec) * Math.Min(deltaTime, 0.2);

            if (soilDemand <= Epsilon || snacksPotential <= Epsilon)
            {
                res.Status = "Idle";
                return res;
            }

            double scale = 1.0;
            if (!infinitePropellant)
                scale = Math.Min(scale, availSoil / soilDemand);
            scale = Math.Min(scale, snacksHeadroom / snacksPotential);
            if (!infiniteElectricity && !infinitePropellant && ecDemand > Epsilon)
                scale = Math.Min(scale, availEc / ecDemand);

            if (scale <= Epsilon || double.IsNaN(scale))
            {
                res.Status = "Idle";
                return res;
            }
            if (scale > 1.0)
                scale = 1.0;

            res.ScaleFactor = scale;
            res.SoilConsumed = infinitePropellant ? 0.0 : (soilDemand * scale);
            res.SnacksProduced = snacksPotential * scale;
            res.EcConsumed = (infiniteElectricity || infinitePropellant) ? 0.0 : (ecDemand * scale);
            res.Status = "A-OK";
            return res;
        }

        /// <summary>
        /// Simulates coupled crew meal consumption, Soil generation, and SoilRecycler conversion
        /// over [state.StartTime, state.EndTime] in O(1) time across steady-state streaks with
        /// exact transition handling at tank-full, tank-empty, and starvation boundaries.
        /// </summary>
        public static VesselBatchResult Simulate(VesselBatchState state)
        {
            if (state == null)
                throw new ArgumentNullException("state");

            int crewLen = state.CrewMealDemands != null ? state.CrewMealDemands.Length : 0;
            VesselBatchResult result = new VesselBatchResult
            {
                FinalSnacks = Clamp(state.SnacksAmount, 0.0, Math.Max(0.0, state.SnacksMax)),
                FinalSoil = Clamp(state.SoilAmount, 0.0, Math.Max(0.0, state.SoilMax)),
                FinalEc = Clamp(state.EcAmount, 0.0, Math.Max(0.0, state.EcMax)),
                FinalRemainingTime = Math.Max(0.0, state.VesselRemainingTime),
                ConsecutiveSuccesses = new long[crewLen],
                ConsecutiveFailures = new long[crewLen],
                HadAnySuccess = new bool[crewLen],
                LastMealSucceeded = new bool[crewLen]
            };

            double duration = state.EndTime - state.StartTime;
            if (duration <= 0.0 || double.IsNaN(duration) || double.IsInfinity(duration))
                return result;

            double snacks = result.FinalSnacks;
            double snacksMax = Math.Max(0.0, state.SnacksMax);
            double soil = result.FinalSoil;
            double soilMax = Math.Max(0.0, state.SoilMax);
            double ec = result.FinalEc;
            double ecMax = Math.Max(0.0, state.EcMax);

            List<RecyclerSpec> recyclers = state.Recyclers;
            double mealPeriod = state.MealPeriodSeconds;

            if (snacksMax <= 0.0)
            {
                result.NotApplicable = true;
                RunRecyclersInterval(recyclers, state.StartTime, state.EndTime,
                    ref snacks, snacksMax, ref soil, state.ConsumeEc, ref ec, ecMax,
                    state.EcGenerationPerSec, result);
                result.FinalSnacks = snacks;
                result.FinalSoil = soil;
                result.FinalEc = ec;
                return result;
            }

            if (mealPeriod <= 0.0 || double.IsNaN(mealPeriod) || double.IsInfinity(mealPeriod) || crewLen == 0)
            {
                RunRecyclersInterval(recyclers, state.StartTime, state.EndTime,
                    ref snacks, snacksMax, ref soil, state.ConsumeEc, ref ec, ecMax,
                    state.EcGenerationPerSec, result);
                result.FinalSnacks = snacks;
                result.FinalSoil = soil;
                result.FinalEc = ec;
                return result;
            }

            double r = Math.Max(0.0, state.VesselRemainingTime);
            double totalAccum = r + duration;
            long totalMeals = (long)Math.Floor(totalAccum / mealPeriod);
            double finalRemaining = totalAccum - totalMeals * mealPeriod;
            if (finalRemaining < 0.0 || finalRemaining >= mealPeriod)
                finalRemaining = Clamp(finalRemaining, 0.0, Math.Max(0.0, mealPeriod - Epsilon));

            if (totalMeals <= 0)
            {
                RunRecyclersInterval(recyclers, state.StartTime, state.EndTime,
                    ref snacks, snacksMax, ref soil, state.ConsumeEc, ref ec, ecMax,
                    state.EcGenerationPerSec, result);
                result.FinalSnacks = snacks;
                result.FinalSoil = soil;
                result.FinalEc = ec;
                result.FinalRemainingTime = finalRemaining;
                return result;
            }

            // Precompute crew demand totals and uniform-recycler fast-forward eligibility.
            double totalMealDemand = 0.0;
            double minPositiveDemand = double.PositiveInfinity;
            for (int i = 0; i < crewLen; i++)
            {
                double d = state.CrewMealDemands[i];
                if (d > 0.0 && !double.IsNaN(d) && !double.IsInfinity(d))
                {
                    totalMealDemand += d;
                    if (d < minPositiveDemand)
                        minPositiveDemand = d;
                }
            }

            double totalSoilRate = 0.0;
            double uniformEff = 0.0;
            bool hasUniformEff = true;
            double maxRecyclerLastUpdate = double.NegativeInfinity;
            double totalEcRate = 0.0;
            double maxMinEcPct = 0.0;

            if (recyclers != null)
            {
                for (int i = 0; i < recyclers.Count; i++)
                {
                    RecyclerSpec rec = recyclers[i];
                    if (rec == null || rec.SoilRatePerSec <= Epsilon || rec.SnacksRatePerSec <= Epsilon)
                        continue;

                    double eff = rec.SnacksRatePerSec / rec.SoilRatePerSec;
                    if (totalSoilRate <= Epsilon)
                        uniformEff = eff;
                    else if (Math.Abs(eff - uniformEff) > 1e-7)
                        hasUniformEff = false;

                    totalSoilRate += rec.SoilRatePerSec;
                    totalEcRate += Math.Max(0.0, rec.EcRatePerSec);
                    if (rec.MinimumVesselPercentEc > maxMinEcPct)
                        maxMinEcPct = rec.MinimumVesselPercentEc;
                    if (rec.HasLastUpdateTime && rec.LastUpdateTime > maxRecyclerLastUpdate)
                        maxRecyclerLastUpdate = rec.LastUpdateTime;
                }
            }

            bool ecAllowsFastForward = !state.ConsumeEc ||
                totalEcRate <= Epsilon ||
                (state.EcGenerationPerSec >= totalEcRate &&
                 (maxMinEcPct <= 0.0 || (ecMax > 0.0 && (ec / ecMax) > (maxMinEcPct / 100.0))));

            // Advance from StartTime to the timestamp of meal #0.
            double currentTime = state.StartTime;
            double firstMealTime = state.StartTime + (mealPeriod - r);
            if (firstMealTime > currentTime)
            {
                double clampedFirst = Math.Min(firstMealTime, state.EndTime);
                RunRecyclersInterval(recyclers, currentTime, clampedFirst,
                    ref snacks, snacksMax, ref soil, state.ConsumeEc, ref ec, ecMax,
                    state.EcGenerationPerSec, result);
                currentTime = clampedFirst;
            }

            long mealIndex = 0;
            while (mealIndex < totalMeals)
            {
                long remainingMeals = totalMeals - mealIndex;

                // Exact timestamp of the next meal after this one (if mealIndex + 1 < totalMeals).
                double nominalMealTime = state.StartTime + ((mealIndex + 1) * mealPeriod - r);
                bool inRegularSpacing = nominalMealTime >= state.StartTime - Epsilon;

                // Attempt O(1) fast-forward across homogeneous full-meal + full-interval cycles
                // (always keeping at least the final meal on the exact path so partial tail dtPost is exact).
                if (inRegularSpacing && remainingMeals >= 2 && hasUniformEff && ecAllowsFastForward &&
                    currentTime >= maxRecyclerLastUpdate - Epsilon && totalMealDemand > Epsilon)
                {
                    long jumped = TryFastForward(
                        remainingMeals,
                        mealPeriod,
                        totalMealDemand,
                        minPositiveDemand,
                        totalSoilRate,
                        uniformEff,
                        state.RecyclersEnabled,
                        snacksMax,
                        soilMax,
                        ref snacks,
                        ref soil,
                        result);

                    if (jumped > 0)
                    {
                        mealIndex += jumped;
                        currentTime = Math.Min(state.EndTime, state.StartTime + ((mealIndex + 1) * mealPeriod - r));
                        if (state.ConsumeEc && state.EcGenerationPerSec > totalEcRate)
                            ec = ecMax;
                        continue;
                    }
                }

                // Exact single-meal execution matching ProcessedResource.ConsumeMeals.
                ExecuteSingleMeal(
                    state.CrewMealDemands,
                    state.RecyclersEnabled,
                    ref snacks,
                    ref soil,
                    soilMax,
                    result);
                mealIndex++;

                // Run recyclers until the next meal (or stop here if this was the final meal; tail runs below).
                if (mealIndex < totalMeals)
                {
                    double nextMealTime = state.StartTime + ((mealIndex + 1) * mealPeriod - r);
                    if (nextMealTime > currentTime)
                    {
                        double clampedNext = Math.Min(nextMealTime, state.EndTime);
                        RunRecyclersInterval(recyclers, currentTime, clampedNext,
                            ref snacks, snacksMax, ref soil, state.ConsumeEc, ref ec, ecMax,
                            state.EcGenerationPerSec, result);
                        currentTime = clampedNext;
                    }
                }
            }

            // Tail interval after the last meal up to EndTime.
            if (state.EndTime > currentTime)
            {
                RunRecyclersInterval(recyclers, currentTime, state.EndTime,
                    ref snacks, snacksMax, ref soil, state.ConsumeEc, ref ec, ecMax,
                    state.EcGenerationPerSec, result);
            }

            result.FinalSnacks = Clamp(snacks, 0.0, snacksMax);
            result.FinalSoil = Clamp(soil, 0.0, soilMax);
            result.FinalEc = Clamp(ec, 0.0, ecMax);
            result.FinalRemainingTime = finalRemaining;
            return result;
        }

        private static long TryFastForward(
            long remainingMeals,
            double mealPeriod,
            double totalMealDemand,
            double minPositiveDemand,
            double totalSoilRate,
            double eff,
            bool recyclersEnabled,
            double snacksMax,
            double soilMax,
            ref double snacks,
            ref double soil,
            VesselBatchResult result)
        {
            double soilCapPerCycle = totalSoilRate * mealPeriod;

            // Case 4: Pure starvation streak (no Snacks for any crew member, and no Soil to recycle).
            if (snacks < minPositiveDemand * MealTolerance &&
                (soil <= Epsilon || soilCapPerCycle <= Epsilon))
            {
                long k = remainingMeals;
                RecordBulkFailure(result, k);
                return k;
            }

            // Below cases require all crew to eat full meals cleanly.
            if (snacks < totalMealDemand + SafetyMargin)
                return 0;

            long maxInterior = remainingMeals - 1;
            if (maxInterior <= 0)
                return 0;

            // Case 3: Zero active recycling (no recyclers or recyclers disabled with empty Soil).
            if (soilCapPerCycle <= Epsilon)
            {
                long kSnacks = (long)Math.Floor((snacks - totalMealDemand - SafetyMargin) / totalMealDemand);
                long k = Math.Min(maxInterior, kSnacks);
                if (k <= 0)
                    return 0;

                double consumed = k * totalMealDemand;
                snacks -= consumed;

                double produced = 0.0;
                if (recyclersEnabled && soilMax > 0.0)
                {
                    produced = Math.Min(consumed, Math.Max(0.0, soilMax - soil));
                    soil += produced;
                }

                result.TotalSnacksConsumed += consumed;
                result.TotalSoilProduced += produced;
                RecordBulkSuccess(result, k);
                return k;
            }

            // Only fast-forward conservative recyclers (eff <= 1.0 + tiny fp slack) so Snacks never hit SnacksMax mid-streak.
            if (eff > 1.0 + 1e-9)
                return 0;

            // Case 1: Over-capacity or matched recycler (soilCapPerCycle >= totalMealDemand),
            // starting from empty Soil buffer with sufficient Soil tank capacity for one meal.
            if (recyclersEnabled && soilCapPerCycle >= totalMealDemand - Epsilon &&
                soil <= Epsilon && soilMax >= totalMealDemand - Epsilon)
            {
                double netDrop = (1.0 - eff) * totalMealDemand;
                long k;
                if (netDrop > Epsilon)
                {
                    long kSnacks = (long)Math.Floor((snacks - totalMealDemand - SafetyMargin) / netDrop);
                    k = Math.Min(maxInterior, kSnacks);
                }
                else
                {
                    k = maxInterior;
                }

                if (k <= 0)
                    return 0;

                double consumed = k * totalMealDemand;
                double recycledSnacks = consumed * eff;
                snacks = Clamp(snacks - consumed + recycledSnacks, 0.0, snacksMax);
                soil = 0.0;

                result.TotalSnacksConsumed += consumed;
                result.TotalSoilProduced += consumed;
                result.TotalSoilRecycled += consumed;
                result.TotalSnacksRecycled += recycledSnacks;
                RecordBulkSuccess(result, k);
                return k;
            }

            // Case 2: Under-capacity recycler (0 < soilCapPerCycle < totalMealDemand).
            if (recyclersEnabled && soilCapPerCycle < totalMealDemand - Epsilon && soilMax >= soilCapPerCycle - Epsilon)
            {
                double snacksDrop = totalMealDemand - eff * soilCapPerCycle;
                if (snacksDrop <= Epsilon)
                    return 0;

                double soilRise = totalMealDemand - soilCapPerCycle;
                long kSnacks = (long)Math.Floor((snacks - totalMealDemand - SafetyMargin) / snacksDrop);
                if (kSnacks <= 0)
                    return 0;

                // Subcase 2a: Soil tank has room for both the meal dump and accumulation.
                double soilHeadroomAfterMeal = soilMax - (soil + totalMealDemand);
                if (soilHeadroomAfterMeal > SafetyMargin)
                {
                    long kSoil = (long)Math.Floor((soilHeadroomAfterMeal - SafetyMargin) / soilRise);
                    long k = Math.Min(maxInterior, Math.Min(kSnacks, kSoil));
                    if (k <= 0)
                        return 0;

                    double consumed = k * totalMealDemand;
                    double recycledSoil = k * soilCapPerCycle;
                    double recycledSnacks = recycledSoil * eff;
                    snacks = Clamp(snacks - consumed + recycledSnacks, 0.0, snacksMax);
                    soil = Clamp(soil + k * soilRise, 0.0, soilMax);

                    result.TotalSnacksConsumed += consumed;
                    result.TotalSoilProduced += consumed;
                    result.TotalSoilRecycled += recycledSoil;
                    result.TotalSnacksRecycled += recycledSnacks;
                    RecordBulkSuccess(result, k);
                    return k;
                }

                // Subcase 2b: Steady-state saturated Soil tank (pre-meal Soil == soilMax - soilCapPerCycle).
                double saturatedPreMealSoil = Math.Max(0.0, soilMax - soilCapPerCycle);
                if (Math.Abs(soil - saturatedPreMealSoil) <= 1e-7)
                {
                    long k = Math.Min(maxInterior, kSnacks);
                    if (k <= 0)
                        return 0;

                    double consumed = k * totalMealDemand;
                    double recycledSoil = k * soilCapPerCycle;
                    double recycledSnacks = recycledSoil * eff;
                    snacks = Clamp(snacks - consumed + recycledSnacks, 0.0, snacksMax);
                    soil = saturatedPreMealSoil;

                    result.TotalSnacksConsumed += consumed;
                    result.TotalSoilProduced += recycledSoil; // excess above soilMax is discarded
                    result.TotalSoilRecycled += recycledSoil;
                    result.TotalSnacksRecycled += recycledSnacks;
                    RecordBulkSuccess(result, k);
                    return k;
                }
            }

            return 0;
        }

        private static void ExecuteSingleMeal(
            double[] crewMealDemands,
            bool recyclersEnabled,
            ref double snacks,
            ref double soil,
            double soilMax,
            VesselBatchResult result)
        {
            double consumedThisMeal = 0.0;
            int crewLen = crewMealDemands.Length;

            for (int i = 0; i < crewLen; i++)
            {
                double meal = crewMealDemands[i];
                double taken = 0.0;

                if (meal > 0.0 && !double.IsNaN(meal) && !double.IsInfinity(meal) &&
                    snacks >= meal * MealTolerance)
                {
                    taken = Math.Min(meal, snacks);
                    snacks = Math.Max(0.0, snacks - taken);
                }

                bool ok = (meal == 0.0) || (meal > 0.0 && taken >= meal * MealTolerance);
                consumedThisMeal += taken;
                result.LastMealSucceeded[i] = ok;

                if (ok)
                {
                    result.ConsecutiveSuccesses[i]++;
                    result.ConsecutiveFailures[i] = 0;
                    result.HadAnySuccess[i] = true;
                }
                else
                {
                    result.ConsecutiveFailures[i]++;
                    result.ConsecutiveSuccesses[i] = 0;
                    result.AnyMealFailed = true;
                }
            }

            result.MealsProcessed++;
            result.TotalSnacksConsumed += consumedThisMeal;

            if (recyclersEnabled && consumedThisMeal > 0.0 && soilMax > 0.0)
            {
                double addedSoil = Math.Min(consumedThisMeal, Math.Max(0.0, soilMax - soil));
                soil += addedSoil;
                result.TotalSoilProduced += addedSoil;
            }
        }

        private static void RunRecyclersInterval(
            List<RecyclerSpec> recyclers,
            double tStart,
            double tEnd,
            ref double snacks,
            double snacksMax,
            ref double soil,
            bool consumeEc,
            ref double ec,
            double ecMax,
            double ecGenPerSec,
            VesselBatchResult result)
        {
            double interval = tEnd - tStart;
            if (interval <= Epsilon || recyclers == null || recyclers.Count == 0)
                return;

            // Compute total active EC draw for optional background EC clamping.
            double totalEcRate = 0.0;
            double maxMinEcPct = 0.0;
            if (consumeEc)
            {
                for (int i = 0; i < recyclers.Count; i++)
                {
                    RecyclerSpec r = recyclers[i];
                    if (r == null || r.SoilRatePerSec <= Epsilon)
                        continue;
                    totalEcRate += Math.Max(0.0, r.EcRatePerSec);
                    if (r.MinimumVesselPercentEc > maxMinEcPct)
                        maxMinEcPct = r.MinimumVesselPercentEc;
                }
            }

            double ecRuntimeLimit = interval;
            if (consumeEc && totalEcRate > Epsilon)
            {
                double netEcRate = ecGenPerSec - totalEcRate;
                if (netEcRate >= 0.0)
                {
                    double minFloor = ecMax * (maxMinEcPct / 100.0);
                    if (maxMinEcPct > 0.0 && ec <= minFloor)
                    {
                        // Recharge batteries up to ecMax; only run once above floor.
                        double timeToReachFloor = ecGenPerSec > Epsilon ? (minFloor - ec) / ecGenPerSec : interval;
                        ecRuntimeLimit = Math.Max(0.0, interval - timeToReachFloor);
                        ec = Math.Min(ecMax, ec + ecGenPerSec * Math.Min(interval, timeToReachFloor) + netEcRate * ecRuntimeLimit);
                    }
                    else
                    {
                        ec = Math.Min(ecMax, ec + netEcRate * interval);
                    }
                }
                else
                {
                    double minFloor = ecMax * (maxMinEcPct / 100.0);
                    double usableEc = Math.Max(0.0, ec - minFloor);
                    ecRuntimeLimit = Math.Min(interval, usableEc / (-netEcRate));
                }
            }

            if (soil <= Epsilon || snacks >= snacksMax - Epsilon || ecRuntimeLimit <= Epsilon)
            {
                if (consumeEc && ecGenPerSec > Epsilon)
                    ec = Math.Min(ecMax, ec + ecGenPerSec * interval);
                return;
            }

            double totalEcUsed = 0.0;
            double maxDtUsed = 0.0;

            for (int i = 0; i < recyclers.Count; i++)
            {
                if (soil <= Epsilon || snacks >= snacksMax - Epsilon)
                    break;

                RecyclerSpec rec = recyclers[i];
                if (rec == null || rec.SoilRatePerSec <= Epsilon || rec.SnacksRatePerSec <= Epsilon)
                    continue;

                double effStart = rec.HasLastUpdateTime ? Math.Max(tStart, rec.LastUpdateTime) : tStart;
                double dt = Math.Min(ecRuntimeLimit, Math.Max(0.0, tEnd - effStart));
                if (dt <= Epsilon)
                    continue;

                double eff = rec.SnacksRatePerSec / rec.SoilRatePerSec;
                double maxSoilByCap = rec.SoilRatePerSec * dt;
                double maxSoilByHeadroom = Math.Max(0.0, snacksMax - snacks) / eff;
                double soilUsed = Math.Min(soil, Math.Min(maxSoilByCap, maxSoilByHeadroom));
                if (soilUsed <= Epsilon)
                    continue;

                double snacksMade = soilUsed * eff;
                soil = Math.Max(0.0, soil - soilUsed);
                snacks = Math.Min(snacksMax, snacks + snacksMade);

                result.TotalSoilRecycled += soilUsed;
                result.TotalSnacksRecycled += snacksMade;

                double dtFraction = soilUsed / maxSoilByCap;
                double activeDt = dt * dtFraction;
                if (activeDt > maxDtUsed)
                    maxDtUsed = activeDt;
                if (consumeEc && rec.EcRatePerSec > Epsilon)
                    totalEcUsed += rec.EcRatePerSec * activeDt;
            }

            if (consumeEc && totalEcRate > Epsilon && ecGenPerSec < totalEcRate)
            {
                double ecNetDelta = ecGenPerSec * interval - totalEcUsed;
                ec = Clamp(ec + ecNetDelta, 0.0, ecMax);
            }
        }

        private static void RecordBulkSuccess(VesselBatchResult result, long meals)
        {
            result.MealsProcessed += meals;
            for (int i = 0; i < result.ConsecutiveSuccesses.Length; i++)
            {
                result.ConsecutiveSuccesses[i] += meals;
                result.ConsecutiveFailures[i] = 0;
                result.HadAnySuccess[i] = true;
                result.LastMealSucceeded[i] = true;
            }
        }

        private static void RecordBulkFailure(VesselBatchResult result, long meals)
        {
            result.MealsProcessed += meals;
            result.AnyMealFailed = true;
            for (int i = 0; i < result.ConsecutiveFailures.Length; i++)
            {
                result.ConsecutiveFailures[i] += meals;
                result.ConsecutiveSuccesses[i] = 0;
                result.LastMealSucceeded[i] = false;
            }
        }

        private static double Clamp(double value, double min, double max)
        {
            if (double.IsNaN(value) || value < min)
                return min;
            if (value > max)
                return max;
            return value;
        }
    }
}
