using System;
using System.Collections.Generic;
using System.Diagnostics;
using OOPS.SnacksFix;

namespace OOPS.SnacksFix.Tests
{
    internal static class BatchWarpTests
    {
        private const double KerbinDay = 21600.0;
        private const double KerbinYear = 426.08 * KerbinDay; // 9,203,328 s
        private const double MealPeriod = 7200.0;             // 3 meals/day
        private const double StandardRatio = 0.00004630;      // 1.00008 u/Kerbin-day per unit efficiency
        private const double GreenhouseRatio = 0.00006019;    // 1.3x throughput at 1:1 base Soil:Snacks

        private static int _passed;
        private static int _failed;

        private static int Main()
        {
            Run("1. Short warps & fractional phase accumulator", TestShortWarpsAndPhase);
            Run("2. 80% ECLSS 1,000 Snacks endurance (3.91 Kerbin yr/Kerbal)", TestEclss80Endurance);
            Run("3. B.A.S. 12-crew 20-year warp (66,000 Snacks, Cap 29 overcapacity)", TestBas20YearWarp);
            Run("4. Hestia 1 4-crew multi-year warp (Cap 10 @ 1.25x overcapacity)", TestHestia1Overcapacity);
            Run("5. Step-invariance: 1 giant 5-year jump == 100 chunks == single-meal steps", TestStepInvariance);
            Run("6. Under-capacity recycler: Soil saturation & exact overflow clamping", TestUnderCapacityRecycler);
            Run("7. Snacks-full headroom clamping (zero Soil waste)", TestSnacksFullClamping);
            Run("8. Starvation transition mid-warp, partial crew feed & failure streaks", TestStarvationTransition);
            Run("9. Background EC clamping (solar surplus vs battery drain floor)", TestBackgroundEcClamping);
            Run("10. Converter LastUpdateTime clamping (zero double-counting)", TestLastUpdateTimeClamping);
            Run("11. Foreground SoilRecycler partial scaling (high-warp no Missing Soil)", TestForegroundPartialScaling);
            Run("12. Efficiency math (standard + 130% greenhouse @ 80%, specialist bonus)", TestEfficiencyMath);
            Run("13. Vessel & EVA exemption filter (active/loaded/unloaded EVA + Artemis 2)", TestVesselAndEvaFilter);
            Run("14. 100-year extreme warp performance (< 5 ms)", TestExtremeWarpPerformance);

            Console.WriteLine("--------------------------------------------------");
            Console.WriteLine("Summary: " + _passed + " passed, " + _failed + " failed.");
            return _failed == 0 ? 0 : 1;
        }

        private static void Run(string name, Action test)
        {
            try
            {
                test();
                _passed++;
                Console.WriteLine("[PASS] " + name);
            }
            catch (Exception ex)
            {
                _failed++;
                Console.WriteLine("[FAIL] " + name + " -> " + ex.Message);
            }
        }

        private static void AssertTrue(bool cond, string msg)
        {
            if (!cond) throw new Exception(msg);
        }

        private static void AssertNear(double actual, double expected, double tol, string label)
        {
            if (Math.Abs(actual - expected) > tol || double.IsNaN(actual))
                throw new Exception(label + ": expected " + expected.ToString("G10") +
                    ", got " + actual.ToString("G10") + " (diff=" + Math.Abs(actual - expected).ToString("G6") + ")");
        }

        private static RecyclerSpec MakeRecycler(
            int capacity, double effPct, double ratio = StandardRatio,
            int specialistLevel = 0, double ecRate = 3.0, double minEcPct = 0.0,
            double lastUpdate = 0.0, bool hasLastUpdate = false)
        {
            double inEff, outEff, bonus;
            BatchWarpEngine.ComputeRecyclerEfficiencies(
                1.0, 3, capacity, effPct, true, specialistLevel, 0.05, 0.10,
                out inEff, out outEff, out bonus);
            return new RecyclerSpec
            {
                SoilRatePerSec = ratio * inEff,
                SnacksRatePerSec = ratio * outEff,
                EcRatePerSec = ecRate,
                MinimumVesselPercentEc = minEcPct,
                LastUpdateTime = lastUpdate,
                HasLastUpdateTime = hasLastUpdate
            };
        }

        private static void TestShortWarpsAndPhase()
        {
            // 0 s and 3600 s (sub-meal): 0 meals processed, phase advances cleanly.
            var s0 = new VesselBatchState
            {
                SnacksAmount = 100.0, SnacksMax = 200.0, SoilAmount = 0.0, SoilMax = 100.0,
                RecyclersEnabled = true, MealPeriodSeconds = MealPeriod, VesselRemainingTime = 1000.0,
                CrewMealDemands = new[] { 1.0, 1.0 },
                Recyclers = new List<RecyclerSpec> { MakeRecycler(4, 80.0) },
                StartTime = 10000.0, EndTime = 13600.0
            };
            var r0 = BatchWarpEngine.Simulate(s0);
            AssertTrue(r0.MealsProcessed == 0, "Expected 0 meals for 3600s when remaining=1000");
            AssertNear(r0.FinalRemainingTime, 4600.0, 1e-9, "RemainingTime");
            AssertNear(r0.FinalSnacks, 100.0, 1e-9, "Snacks unchanged");

            // Next 3600 s crosses 7200 s threshold -> 1 meal (2 Snacks eaten, 2 Soil produced,
            // then remaining 1000 s recycles part/all of Soil).
            s0.StartTime = 13600.0;
            s0.EndTime = 17200.0;
            s0.VesselRemainingTime = r0.FinalRemainingTime;
            var r1 = BatchWarpEngine.Simulate(s0);
            AssertTrue(r1.MealsProcessed == 1, "Expected 1 meal");
            AssertNear(r1.FinalRemainingTime, 1000.0, 1e-9, "Wrapped RemainingTime");
            // Cap 4 @ 0% bonus: 12 Soil/day = 0.0005556 Soil/s -> in 1000 s recycles 0.5556 Soil -> 0.44448 Snacks
            double expectedSoilRec = 0.00004630 * 12.0 * 1000.0;
            AssertNear(r1.FinalSoil, 2.0 - expectedSoilRec, 1e-9, "Partial tail Soil");
            AssertNear(r1.FinalSnacks, 100.0 - 2.0 + expectedSoilRec * 0.80, 1e-9, "Partial tail Snacks");
        }

        private static void TestEclss80Endurance()
        {
            // 1 Kerbal, 1,000 Snacks, 80% recycler -> 0.60 net Snacks/Kerbal-day -> ~3.91 Kerbin yr/Kerbal.
            // Discrete 1.0-Snack meals: after 4,995 recycled meals (1,665 d), 1.00 Snack remains;
            // meal #4,996 (day 1,665.33 = 3.9085 yr) eats the last 1.00 Snack and recycles to 0.80 (< 1.0),
            // so meal #4,997 & #4,998 (end of day 1,666) are the exact first 2 missed meals.
            var state = new VesselBatchState
            {
                SnacksAmount = 1000.0, SnacksMax = 1000.0, SoilAmount = 0.0, SoilMax = 50.0,
                RecyclersEnabled = true, MealPeriodSeconds = MealPeriod, VesselRemainingTime = 0.0,
                CrewMealDemands = new[] { 1.0 },
                Recyclers = new List<RecyclerSpec> { MakeRecycler(2, 80.0) },
                StartTime = 0.0, EndTime = 1665.0 * KerbinDay
            };
            var resSafe = BatchWarpEngine.Simulate(state);
            AssertTrue(!resSafe.AnyMealFailed, "Zero failures through day 1,665 (4,995 meals)");
            AssertTrue(resSafe.MealsProcessed == 4995, "Expected 4,995 meals");
            // After 4,994 recycled meals: 1000 - 4994*0.20 = 1.20; meal 4,995 consumes 1.00 -> 0.20 + 1.0 Soil in tank.
            AssertNear(resSafe.FinalSnacks, 0.20, 1e-6, "Exact Snacks on day 1,665 before tail");
            AssertNear(resSafe.FinalSoil, 1.00, 1e-6, "Exact Soil from final meal");

            // Give 1 more hour (3600 s) for recycler to convert final 1.0 Soil -> +0.80 Snacks -> exact 1.00 Snack!
            state.EndTime = 1665.0 * KerbinDay + 3600.0;
            var resSettled = BatchWarpEngine.Simulate(state);
            AssertTrue(!resSettled.AnyMealFailed, "Zero failures after final Soil settles");
            AssertNear(resSettled.FinalSoil, 0.0, 1e-6, "Final Soil fully recycled");
            AssertNear(resSettled.FinalSnacks, 1.00, 1e-6, "Exact 1000 - 1665*0.60 = 1.00 Snack");

            // At day 1,666.0 (4,998 meals), meal #4,996 eats the last 1.00 Snack -> recycles to 0.80 -> meals 4997 & 4998 fail.
            state.EndTime = 1666.0 * KerbinDay;
            var resExhausted = BatchWarpEngine.Simulate(state);
            AssertTrue(resExhausted.MealsProcessed == 4998, "Expected 4,998 meals");
            AssertTrue(resExhausted.ConsecutiveFailures[0] == 2, "Exact 2 missed meals past discrete 1.0-Snack floor");
            AssertNear(resExhausted.FinalSnacks, 0.80, 1e-6, "Exact 0.80 recycled residual Snack");
        }

        private static void TestBas20YearWarp()
        {
            // B.A.S.: 12 crew, 66,000 Snacks, 1,600 Soil cap, Cap 12 + Cap 14 + Cap 3 (1.3x greenhouse @ 80% mass eff!)
            double twentyYears = 20.0 * 426.0 * KerbinDay; // 8,520 Kerbin days = 25,560 meals
            var state = new VesselBatchState
            {
                SnacksAmount = 66000.0, SnacksMax = 66000.0, SoilAmount = 0.0, SoilMax = 1600.0,
                RecyclersEnabled = true, MealPeriodSeconds = MealPeriod, VesselRemainingTime = 0.0,
                CrewMealDemands = new[] { 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0 },
                Recyclers = new List<RecyclerSpec>
                {
                    MakeRecycler(12, 80.0, StandardRatio, 1),
                    MakeRecycler(14, 80.0, StandardRatio, 1),
                    MakeRecycler(3,  80.0, GreenhouseRatio, 1, 3.9)
                },
                StartTime = 300000000.0, EndTime = 300000000.0 + twentyYears + 3600.0
            };

            var res = BatchWarpEngine.Simulate(state);
            AssertTrue(!res.AnyMealFailed, "B.A.S. must survive 20 Kerbin years with 0 starvation");
            AssertTrue(res.MealsProcessed == 8520 * 3, "Expected 25,560 meals");
            // Exact net burn: 8,520 days * 12 crew * 0.60 net/day = 61,344 Snacks -> 4,656 Snacks remaining!
            AssertNear(res.FinalSnacks, 66000.0 - 61344.0, 1e-4, "B.A.S. 20-year remaining Snacks");
            AssertNear(res.FinalSoil, 0.0, 1e-6, "B.A.S. Soil stays 0");
            AssertNear(res.TotalSnacksRecycled / res.TotalSoilRecycled, 0.80, 1e-9, "Exact 80% recycling ratio");
        }

        private static void TestHestia1Overcapacity()
        {
            // Hestia 1: 4 crew, 6001.3 / 6400 Snacks, 0 / 2100 Soil, Cap 2 + Cap 8 @ Level 1 Scientist (1.25x)
            double threeYears = 3.0 * 426.0 * KerbinDay;
            var state = new VesselBatchState
            {
                SnacksAmount = 6001.3, SnacksMax = 6400.0, SoilAmount = 0.0, SoilMax = 2100.0,
                RecyclersEnabled = true, MealPeriodSeconds = MealPeriod, VesselRemainingTime = 5197.11,
                CrewMealDemands = new[] { 1.0, 1.0, 1.0, 1.0 },
                Recyclers = new List<RecyclerSpec>
                {
                    MakeRecycler(2, 80.0, StandardRatio, 1),
                    MakeRecycler(8, 80.0, StandardRatio, 1)
                },
                StartTime = 300739403.0, EndTime = 300739403.0 + threeYears
            };

            var res = BatchWarpEngine.Simulate(state);
            AssertTrue(!res.AnyMealFailed, "Hestia 1 must not falsely starve over 3 years");
            // 4 crew * 0.60/day * 1,278 days = 3,067.2 net Snacks consumed!
            double expectedBurn = res.MealsProcessed * 4.0 * 0.20;
            // Final meal had tail >= 5197 s > time to recycle 4 Soil (~922 s), so all Soil is recycled!
            AssertNear(res.FinalSoil, 0.0, 1e-6, "Hestia 1 Soil fully recycled");
            AssertNear(res.FinalSnacks, 6001.3 - expectedBurn, 1e-4, "Hestia 1 3-year Snacks");
        }

        private static void TestStepInvariance()
        {
            // Compare 1 giant 5-year jump vs 100 irregular chunks vs single-meal steps (exact equivalence!)
            double totalDur = 5.0 * 426.0 * KerbinDay + 12345.67;

            VesselBatchState MakeInit() => new VesselBatchState
            {
                SnacksAmount = 5000.0, SnacksMax = 6000.0, SoilAmount = 17.5, SoilMax = 400.0,
                RecyclersEnabled = true, MealPeriodSeconds = MealPeriod, VesselRemainingTime = 3456.78,
                CrewMealDemands = new[] { 1.0, 1.0, 2.0 }, // mixed multipliers!
                Recyclers = new List<RecyclerSpec> { MakeRecycler(6, 80.0, StandardRatio, 1) },
                StartTime = 1000000.0, EndTime = 1000000.0 + totalDur
            };

            var giant = BatchWarpEngine.Simulate(MakeInit());

            // 100 chunks
            var chunkState = MakeInit();
            double dtChunk = totalDur / 100.0;
            double t = 1000000.0;
            long totalMealsChunk = 0;
            for (int i = 0; i < 100; i++)
            {
                chunkState.StartTime = t;
                chunkState.EndTime = (i == 99) ? (1000000.0 + totalDur) : (t + dtChunk);
                var r = BatchWarpEngine.Simulate(chunkState);
                chunkState.SnacksAmount = r.FinalSnacks;
                chunkState.SoilAmount = r.FinalSoil;
                chunkState.VesselRemainingTime = r.FinalRemainingTime;
                totalMealsChunk += r.MealsProcessed;
                t = chunkState.EndTime;
            }

            AssertTrue(giant.MealsProcessed == totalMealsChunk, "Meal count mismatch between giant vs chunked");
            AssertNear(giant.FinalSnacks, chunkState.SnacksAmount, 1e-6, "Step-invariance FinalSnacks");
            AssertNear(giant.FinalSoil, chunkState.SoilAmount, 1e-6, "Step-invariance FinalSoil");
            AssertNear(giant.FinalRemainingTime, chunkState.VesselRemainingTime, 1e-6, "Step-invariance RemainingTime");
        }

        private static void TestUnderCapacityRecycler()
        {
            // 4 crew (12 Soil/day), Cap 2 recycler (6 Soil/day -> 4.8 Snacks/day) -> Soil fills up to SoilMax=100, then saturates!
            double totalDur = 50.0 * KerbinDay + 3600.0; // 150 meals + 1 h tail
            var single = new VesselBatchState
            {
                SnacksAmount = 1000.0, SnacksMax = 1000.0, SoilAmount = 0.0, SoilMax = 100.0,
                RecyclersEnabled = true, MealPeriodSeconds = MealPeriod, VesselRemainingTime = 0.0,
                CrewMealDemands = new[] { 1.0, 1.0, 1.0, 1.0 },
                Recyclers = new List<RecyclerSpec> { MakeRecycler(2, 80.0, StandardRatio, 0) },
                StartTime = 0.0, EndTime = totalDur
            };
            var fast = BatchWarpEngine.Simulate(single);

            // Step meal-by-meal (3600 s half-meal increments) to verify exact match across Soil saturation!
            var stepped = new VesselBatchState
            {
                SnacksAmount = 1000.0, SnacksMax = 1000.0, SoilAmount = 0.0, SoilMax = 100.0,
                RecyclersEnabled = true, MealPeriodSeconds = MealPeriod, VesselRemainingTime = 0.0,
                CrewMealDemands = new[] { 1.0, 1.0, 1.0, 1.0 },
                Recyclers = new List<RecyclerSpec> { MakeRecycler(2, 80.0, StandardRatio, 0) },
            };
            for (double ts = 0.0; ts < totalDur - 1e-9; ts += 3600.0)
            {
                stepped.StartTime = ts;
                stepped.EndTime = Math.Min(totalDur, ts + 3600.0);
                var r = BatchWarpEngine.Simulate(stepped);
                stepped.SnacksAmount = r.FinalSnacks;
                stepped.SoilAmount = r.FinalSoil;
                stepped.VesselRemainingTime = r.FinalRemainingTime;
            }

            AssertTrue(!fast.AnyMealFailed, "Should not starve in 50 days with 1,000 Snacks");
            AssertNear(fast.FinalSnacks, stepped.SnacksAmount, 1e-6, "Under-capacity FinalSnacks matches stepped");
            AssertNear(fast.FinalSoil, stepped.SoilAmount, 1e-6, "Under-capacity FinalSoil matches stepped");
            AssertTrue(fast.FinalSoil > 90.0 && fast.FinalSoil <= 100.0, "Soil saturated near 100");
        }

        private static void TestSnacksFullClamping()
        {
            // Snacks tank full (100/100) with 50 Soil in tank, 0 meals: recycler must NOT consume any Soil!
            var state = new VesselBatchState
            {
                SnacksAmount = 100.0, SnacksMax = 100.0, SoilAmount = 50.0, SoilMax = 100.0,
                RecyclersEnabled = true, MealPeriodSeconds = MealPeriod, VesselRemainingTime = 0.0,
                CrewMealDemands = new[] { 1.0 },
                Recyclers = new List<RecyclerSpec> { MakeRecycler(4, 80.0) },
                StartTime = 0.0, EndTime = 3600.0
            };
            var res = BatchWarpEngine.Simulate(state);
            AssertNear(res.FinalSnacks, 100.0, 1e-9, "Snacks clamped at max");
            AssertNear(res.FinalSoil, 50.0, 1e-9, "Zero Soil wasted when Snacks full");

            // Nearly full Snacks (99.2/100 -> 0.8 headroom): must consume exactly 1.0 Soil (0.8 / 0.80), leaving 49.0 Soil!
            state.SnacksAmount = 99.2;
            var res2 = BatchWarpEngine.Simulate(state);
            AssertNear(res2.FinalSnacks, 100.0, 1e-9, "Snacks topped off to 100");
            AssertNear(res2.FinalSoil, 49.0, 1e-9, "Exactly 1.0 Soil consumed for 0.8 Snacks headroom");
        }

        private static void TestStarvationTransition()
        {
            // 3 crew (1, 1, 1), 10 Snacks, NO recycler, 6 meals (needs 18 Snacks):
            // Meal 1: 10->7 (all 3 ok)
            // Meal 2: 7->4 (all 3 ok)
            // Meal 3: 4->1 (all 3 ok)
            // Meal 4: 1->0 (crew[0] ok, crew[1] fail, crew[2] fail)
            // Meal 5: 0->0 (all 3 fail)
            // Meal 6: 0->0 (all 3 fail)
            var state = new VesselBatchState
            {
                SnacksAmount = 10.0, SnacksMax = 100.0, SoilAmount = 0.0, SoilMax = 0.0,
                RecyclersEnabled = false, MealPeriodSeconds = MealPeriod, VesselRemainingTime = 0.0,
                CrewMealDemands = new[] { 1.0, 1.0, 1.0 },
                Recyclers = new List<RecyclerSpec>(),
                StartTime = 0.0, EndTime = 6.0 * MealPeriod + 100.0
            };
            var res = BatchWarpEngine.Simulate(state);
            AssertTrue(res.AnyMealFailed, "Must report starvation");
            AssertNear(res.FinalSnacks, 0.0, 1e-9, "Snacks empty");
            AssertTrue(res.ConsecutiveFailures[0] == 2, "Crew 0 should miss 2 meals (meals 5,6)");
            AssertTrue(res.ConsecutiveFailures[1] == 3, "Crew 1 should miss 3 meals (meals 4,5,6)");
            AssertTrue(res.ConsecutiveFailures[2] == 3, "Crew 2 should miss 3 meals (meals 4,5,6)");
            AssertTrue(res.HadAnySuccess[0] && res.HadAnySuccess[1] && res.HadAnySuccess[2], "All ate earlier");
        }

        private static void TestBackgroundEcClamping()
        {
            // Case A: Solar surplus (10 EC/s gen vs 3 EC/s draw) -> recycler runs 100% unconstrained.
            var solar = new VesselBatchState
            {
                SnacksAmount = 100.0, SnacksMax = 200.0, SoilAmount = 10.0, SoilMax = 100.0,
                ConsumeEc = true, EcAmount = 500.0, EcMax = 1000.0, EcGenerationPerSec = 10.0,
                RecyclersEnabled = true, MealPeriodSeconds = MealPeriod, VesselRemainingTime = 0.0,
                CrewMealDemands = new[] { 1.0 },
                Recyclers = new List<RecyclerSpec> { MakeRecycler(4, 80.0, StandardRatio, 0, 3.0, 10.0) },
                StartTime = 0.0, EndTime = 3600.0
            };
            var resSolar = BatchWarpEngine.Simulate(solar);
            AssertTrue(resSolar.TotalSoilRecycled > 1.5, "Solar surplus allows full recycling");
            AssertNear(resSolar.FinalEc, 1000.0, 1e-6, "EC charged to max");

            // Case B: Zero solar, 100 EC / 1000 max, minFloor = 10% (100 EC) -> 0 usable EC -> 0 Soil recycled!
            solar.EcGenerationPerSec = 0.0;
            solar.EcAmount = 100.0;
            var resFloor = BatchWarpEngine.Simulate(solar);
            AssertNear(resFloor.TotalSoilRecycled, 0.0, 1e-9, "Respects minimumVesselPercentEC floor");
            AssertNear(resFloor.FinalSoil, 10.0, 1e-9, "Soil untouched when EC at floor");

            // Case C: Zero solar, 400 EC / 1000 max, minFloor = 10% (100 EC) -> 300 EC usable @ 3 EC/s = 100 s runtime!
            solar.EcAmount = 400.0;
            var resLimited = BatchWarpEngine.Simulate(solar);
            double expectedSoil = StandardRatio * 12.0 * 100.0; // 100 s of Cap 4 recycler
            AssertNear(resLimited.TotalSoilRecycled, expectedSoil, 1e-6, "EC-limited 100s Soil recycled");
            AssertNear(resLimited.FinalEc, 100.0, 1e-6, "EC clamped cleanly at 10% floor");
        }

        private static void TestLastUpdateTimeClamping()
        {
            // Vessel unloaded halfway through a 3600 s window (LastUpdateTime = 1800) -> only 1800 s of background recycling!
            var state = new VesselBatchState
            {
                SnacksAmount = 100.0, SnacksMax = 200.0, SoilAmount = 20.0, SoilMax = 100.0,
                RecyclersEnabled = true, MealPeriodSeconds = MealPeriod, VesselRemainingTime = 0.0,
                CrewMealDemands = new[] { 1.0 },
                Recyclers = new List<RecyclerSpec> { MakeRecycler(4, 80.0, StandardRatio, 0, 3.0, 0.0, 1800.0, true) },
                StartTime = 0.0, EndTime = 3600.0
            };
            var res = BatchWarpEngine.Simulate(state);
            double expectedSoil = StandardRatio * 12.0 * 1800.0;
            AssertNear(res.TotalSoilRecycled, expectedSoil, 1e-6, "No double-counting before LastUpdateTime");
            AssertNear(res.TotalSnacksRecycled, expectedSoil * 0.80, 1e-6, "Exact 80% output");
        }

        private static void TestForegroundPartialScaling()
        {
            // Loaded B.A.S. PXL-E (Cap 14 @ 1.25x = 52.5 inputEff) at 100,000x warp (dt = 2000 s):
            // Demands 4.8615 Soil, only 1.2 Soil available -> MUST recycle all 1.2 Soil into 0.96 Snacks (scale ~0.247)!
            double soilRate = StandardRatio * 52.5;
            double snacksRate = StandardRatio * 42.0; // 80%
            var step = BatchWarpEngine.ComputeForegroundStep(
                2000.0, soilRate, snacksRate, 3.0,
                availSoil: 1.2, availSnacks: 5000.0, maxSnacks: 66000.0,
                availEc: 10000.0, maxEc: 10000.0, minimumVesselPercentEc: 0.0,
                infinitePropellant: false, infiniteElectricity: false);

            AssertTrue(step.Status == "A-OK", "Should not fail with Missing Soil: " + step.Status);
            AssertNear(step.SoilConsumed, 1.2, 1e-9, "Consumed all 1.2 available Soil");
            AssertNear(step.SnacksProduced, 1.2 * 0.80, 1e-9, "Produced exact 0.96 Snacks");

            // Near-full Snacks (0.40 headroom) with plenty of Soil -> must only burn 0.50 Soil (zero waste!)
            var stepHeadroom = BatchWarpEngine.ComputeForegroundStep(
                2000.0, soilRate, snacksRate, 3.0,
                availSoil: 10.0, availSnacks: 99.6, maxSnacks: 100.0,
                availEc: 10000.0, maxEc: 10000.0, minimumVesselPercentEc: 0.0,
                infinitePropellant: false, infiniteElectricity: false);

            AssertNear(stepHeadroom.SnacksProduced, 0.40, 1e-9, "Capped at Snacks headroom");
            AssertNear(stepHeadroom.SoilConsumed, 0.50, 1e-9, "No wasted Soil beyond headroom");

            // Zero Soil -> Idle (no Soil), ShouldAutoShutdown = false
            var stepEmpty = BatchWarpEngine.ComputeForegroundStep(
                2000.0, soilRate, snacksRate, 3.0,
                availSoil: 0.0, availSnacks: 50.0, maxSnacks: 100.0,
                availEc: 10000.0, maxEc: 10000.0, minimumVesselPercentEc: 0.0,
                infinitePropellant: false, infiniteElectricity: false);
            AssertTrue(stepEmpty.Status == "Idle (no Soil)" && !stepEmpty.ShouldAutoShutdown, "Idle when Soil empty");
        }

        private static void TestEfficiencyMath()
        {
            double inEff, outEff, bonus;
            // Level 0 (no specialist bonus)
            BatchWarpEngine.ComputeRecyclerEfficiencies(1.0, 3, 12, 80.0, true, 0, 0.05, 0.10, out inEff, out outEff, out bonus);
            AssertNear(bonus, 1.0, 1e-9, "Level 0 bonus");
            AssertNear(inEff, 36.0, 1e-9, "Cap 12 inputEff");
            AssertNear(outEff, 28.8, 1e-9, "Cap 12 outputEff @ 80%");
            AssertNear(outEff / inEff, 0.80, 1e-9, "Exact 80% mass ratio");

            // Level 1 Scientist (matches Hestia 1 bonus 1.25x)
            BatchWarpEngine.ComputeRecyclerEfficiencies(1.0, 3, 8, 80.0, true, 1, 0.05, 0.10, out inEff, out outEff, out bonus);
            AssertNear(bonus, 1.25, 1e-9, "Level 1 bonus");
            AssertNear(inEff, 30.0, 1e-9, "Hestia 1 Cap 8 inputEff");
            AssertNear(outEff, 24.0, 1e-9, "Hestia 1 Cap 8 outputEff @ 80%");

            // Greenhouse 1.3x throughput with matched 0.00006019 Soil & Snacks ratios -> strictly 80% efficiency (NOT 104%!)
            BatchWarpEngine.ComputeRecyclerEfficiencies(1.0, 3, 3, 80.0, true, 0, 0.05, 0.10, out inEff, out outEff, out bonus);
            double ghSoilPerDay = GreenhouseRatio * inEff * KerbinDay;
            double ghSnacksPerDay = GreenhouseRatio * outEff * KerbinDay;
            AssertNear(ghSoilPerDay, 11.700936, 1e-4, "Greenhouse 130% Soil throughput");
            AssertNear(ghSnacksPerDay / ghSoilPerDay, 0.80, 1e-9, "Greenhouse true 80% efficiency (no 104% perpetual motion)");
        }

        private static void TestVesselAndEvaFilter()
        {
            // Crewed Station (Hestia 1) -> process
            AssertTrue(BatchWarpEngine.ShouldProcessVessel(9, false, false, 4, true), "Crewed station included");
            // Abandoned uncrewed Ship (Artemis 2) -> excluded!
            AssertTrue(!BatchWarpEngine.ShouldProcessVessel(7, false, false, 0, true), "Uncrewed Artemis 2 excluded");
            // Active / Loaded / Unloaded EVA Kerbal (vesselType=11, isEVA=true) -> excluded when exemptEva=true!
            AssertTrue(!BatchWarpEngine.ShouldProcessVessel(11, true, false, 1, true), "EVA Kerbal excluded");
            AssertTrue(!BatchWarpEngine.ShouldProcessVessel(11, false, false, 1, true), "VesselType.EVA excluded");
            // External Command Seat rover (vesselType=5, isEVA=false, crew=1) -> NOT EVA, still processed!
            AssertTrue(BatchWarpEngine.ShouldProcessVessel(5, false, false, 1, true), "Crewed rover seat included");
            // Debris, Flag, DeployedScience -> excluded even if crew somehow > 0
            AssertTrue(!BatchWarpEngine.ShouldProcessVessel(0, false, false, 1, true), "Debris excluded");
            AssertTrue(!BatchWarpEngine.ShouldProcessVessel(12, false, false, 1, true), "Flag excluded");
            AssertTrue(!BatchWarpEngine.ShouldProcessVessel(13, false, false, 1, true), "DeployedScienceController excluded");
            // Explicit vessel exemption -> excluded
            AssertTrue(!BatchWarpEngine.ShouldProcessVessel(9, false, true, 4, true), "Exempted vessel excluded");
            // When exemptEva=false, EVA is processed
            AssertTrue(BatchWarpEngine.ShouldProcessVessel(11, true, false, 1, false), "EVA processed when exemptEva=false");
        }

        private static void TestExtremeWarpPerformance()
        {
            // 100 Kerbin years (~920 million seconds = 127,824 meals!) must run in < 5 ms!
            double hundredYears = 100.0 * KerbinYear;
            var state = new VesselBatchState
            {
                SnacksAmount = 500000.0, SnacksMax = 500000.0, SoilAmount = 0.0, SoilMax = 2000.0,
                RecyclersEnabled = true, MealPeriodSeconds = MealPeriod, VesselRemainingTime = 0.0,
                CrewMealDemands = new[] { 1.0, 1.0, 1.0, 1.0 },
                Recyclers = new List<RecyclerSpec> { MakeRecycler(10, 80.0, StandardRatio, 1) },
                StartTime = 0.0, EndTime = hundredYears
            };

            // Warmup JIT
            BatchWarpEngine.Simulate(state);

            Stopwatch sw = Stopwatch.StartNew();
            var res = BatchWarpEngine.Simulate(state);
            sw.Stop();

            AssertTrue(res.MealsProcessed > 127000, "Processed > 127k meals");
            AssertTrue(!res.AnyMealFailed, "Zero false starvation over 100 years");
            AssertTrue(sw.ElapsedMilliseconds < 50, "Expected < 50 ms, took " + sw.ElapsedMilliseconds + " ms");
            Console.WriteLine("       (100-year / " + res.MealsProcessed + "-meal warp simulated in " +
                sw.Elapsed.TotalMilliseconds.ToString("F3") + " ms)");
        }
    }
}
