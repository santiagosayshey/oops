using System;
using System.Collections.Generic;
using System.Globalization;
using UnityEngine;

namespace OOPS.Parts
{
    /// <summary>
    /// Precision articulated landing-ring controller for OOPS Aerospace ALR parts.
    /// Drives legacy Unity Animation clips deterministically across Editor (VAB/SPH)
    /// and Flight with live splay-angle tuning, Gear action-group binding, persisted
    /// exact normalizedTime across scene loads/unpacks, and clean kRPC 0.8.0 exposure.
    /// </summary>
    public class ModuleOOPSArticulatedLeg : PartModule
    {
        private const string LogPrefix = "[OOPS_Parts:ModuleOOPSArticulatedLeg] ";
        private const float NormEpsilon = 0.0005f;
        private const float LengthEpsilon = 0.0005f;
        private const float MinLegLength = 0.70f;
        private const float MaxLegLength = 1.35f;

        // Verified from oops-alr-250.mu (Unity Y-up after io_object_mu Z-up -> Y-up conversion):
        // Under UpperTube, MidSleeve sits at (0.045, 0.62, 0.0) and InnerPiston at (0.045, 1.10, 0.0),
        // so the telescoping axis along the leg barrel toward the footpad is +Y (Vector3.up).
        private static readonly Vector3 LegLocalAxis = Vector3.up;

        private struct LegRig
        {
            public Transform UpperTube;
            public Transform InnerPiston;
            public Transform AnkleGimbal;
        }

        // ------------------------------------------------------------------
        // Part .cfg configuration fields
        // ------------------------------------------------------------------

        [KSPField]
        public string animationName = "ALR_Deploy";

        [KSPField]
        public float minSplayDeg = 30f;

        [KSPField]
        public float maxSplayDeg = 60f;

        [KSPField]
        public float splayMinNorm = 0.40f;

        [KSPField]
        public float splayMaxNorm = 1.00f;

        [KSPField]
        public float baseDurationSec = 4.0f;

        [KSPField]
        public float maxStrokeMeters = 0.75f;

        // ------------------------------------------------------------------
        // Interactive PAW & kRPC 0.8.0 fields
        // ------------------------------------------------------------------

        [KSPField(
            isPersistant = true,
            guiActive = true,
            guiActiveEditor = true,
            guiName = "Target Splay",
            guiUnits = "°",
            guiFormat = "F0")]
        [UI_FloatRange(
            minValue = 30f,
            maxValue = 60f,
            stepIncrement = 1f,
            scene = UI_Scene.All,
            affectSymCounterparts = UI_Scene.All)]
        public float targetSplayDeg = 45f;

        [KSPField(
            isPersistant = true,
            guiActive = true,
            guiActiveEditor = true,
            guiName = "Leg Length",
            guiUnits = "x",
            guiFormat = "F2")]
        [UI_FloatRange(
            minValue = MinLegLength,
            maxValue = MaxLegLength,
            stepIncrement = 0.05f,
            scene = UI_Scene.All,
            affectSymCounterparts = UI_Scene.All)]
        public float targetLegLength = 1.00f;

        [KSPField(isPersistant = true)]
        public float currentLegLength = 1.00f;

        [KSPField(
            isPersistant = true,
            guiActive = true,
            guiActiveEditor = true,
            guiName = "Deploy Speed",
            guiUnits = "x",
            guiFormat = "F1")]
        [UI_FloatRange(
            minValue = 0.2f,
            maxValue = 2.5f,
            stepIncrement = 0.1f,
            scene = UI_Scene.All,
            affectSymCounterparts = UI_Scene.All)]
        public float deploySpeed = 1.0f;

        [KSPField(
            isPersistant = false,
            guiActive = true,
            guiActiveEditor = true,
            guiName = "Current Splay",
            guiUnits = "°",
            guiFormat = "F1")]
        public float currentSplayDeg = 0f;

        [KSPField(
            isPersistant = false,
            guiActive = true,
            guiActiveEditor = true,
            guiName = "Leg State")]
        public string legStatus = "Stowed";

        [KSPField(isPersistant = true)]
        public bool isDeployed = false;

        [KSPField(isPersistant = true)]
        public float normalizedTime = 0f;

        // ------------------------------------------------------------------
        // Runtime state
        // ------------------------------------------------------------------

        private readonly List<Animation> _animators = new List<Animation>(2);
        private readonly List<LegRig> _legRigs = new List<LegRig>(16);
        private bool _needsInitialSample = true;
        private bool _isInitialDeploy = false;
        private bool _errorLogged = false;

        // ------------------------------------------------------------------
        // KSP Lifecycle
        // ------------------------------------------------------------------

        public override void OnStart(StartState state)
        {
            base.OnStart(state);

            try
            {
                SanitizeConfigAndFields();
                ApplyFloatRangeBounds();
                CacheAnimators();
                CacheLegRigs();

                normalizedTime = Mathf.Clamp01(normalizedTime);
                _isInitialDeploy = isDeployed && normalizedTime < (splayMinNorm - NormEpsilon);

                ApplyPose();
                UpdateTelemetryAndEvents(GetTargetNorm());
                _needsInitialSample = true;
            }
            catch (Exception ex)
            {
                LogErrorOnce("OnStart", ex);
            }
        }

        public override void OnStartFinished(StartState state)
        {
            base.OnStartFinished(state);

            try
            {
                if (_animators.Count == 0)
                    CacheAnimators();
                if (_legRigs.Count == 0)
                    CacheLegRigs();

                ApplyPose();
                UpdateTelemetryAndEvents(GetTargetNorm());
            }
            catch (Exception ex)
            {
                LogErrorOnce("OnStartFinished", ex);
            }
        }

        public override string GetModuleDisplayName()
        {
            return "Articulated Landing Ring";
        }

        public override string GetInfo()
        {
            return string.Format(
                CultureInfo.InvariantCulture,
                "Articulated Rigid Landing Ring\nSplay Range: {0:F0}° – {1:F0}° (PAW & kRPC)\nLeg Length: {2:F2}x – {3:F2}x (PAW & kRPC)\nAction Group: Gear",
                minSplayDeg,
                maxSplayDeg,
                MinLegLength,
                MaxLegLength);
        }

        private void Update()
        {
            if (!HighLogic.LoadedSceneIsEditor)
                return;

            try
            {
                StepAnimation(Time.deltaTime);
            }
            catch (Exception ex)
            {
                LogErrorOnce("Update", ex);
            }
        }

        private void FixedUpdate()
        {
            if (!HighLogic.LoadedSceneIsFlight)
                return;

            try
            {
                if (_needsInitialSample)
                {
                    if (_animators.Count == 0)
                        CacheAnimators();
                    if (_legRigs.Count == 0)
                        CacheLegRigs();

                    ApplyPose();
                    UpdateTelemetryAndEvents(GetTargetNorm());
                    _needsInitialSample = false;
                }

                // Never articulate colliders while the vessel is on rails warp.
                if (TimeWarp.WarpMode == TimeWarp.Modes.HIGH && TimeWarp.CurrentRate > 1f)
                    return;

                StepAnimation(TimeWarp.fixedDeltaTime);
            }
            catch (Exception ex)
            {
                LogErrorOnce("FixedUpdate", ex);
            }
        }

        // ------------------------------------------------------------------
        // PAW Events & Action Groups
        // ------------------------------------------------------------------

        [KSPEvent(
            guiActive = true,
            guiActiveEditor = true,
            guiActiveUnfocused = true,
            unfocusedRange = 8f,
            guiName = "Deploy Legs")]
        public void DeployLegs()
        {
            try
            {
                SetDeployed(true, syncSymmetry: HighLogic.LoadedSceneIsEditor);
            }
            catch (Exception ex)
            {
                LogErrorOnce("DeployLegs", ex);
            }
        }

        [KSPEvent(
            guiActive = true,
            guiActiveEditor = true,
            guiActiveUnfocused = true,
            unfocusedRange = 8f,
            guiName = "Retract Legs")]
        public void RetractLegs()
        {
            try
            {
                SetDeployed(false, syncSymmetry: HighLogic.LoadedSceneIsEditor);
            }
            catch (Exception ex)
            {
                LogErrorOnce("RetractLegs", ex);
            }
        }

        [KSPAction("Toggle Landing Legs", KSPActionGroup.Gear)]
        public void ToggleAction(KSPActionParam param)
        {
            try
            {
                if (param != null)
                {
                    if (param.type == KSPActionType.Activate)
                    {
                        SetDeployed(true, syncSymmetry: false);
                        return;
                    }
                    if (param.type == KSPActionType.Deactivate)
                    {
                        SetDeployed(false, syncSymmetry: false);
                        return;
                    }
                }

                SetDeployed(!isDeployed, syncSymmetry: false);
            }
            catch (Exception ex)
            {
                LogErrorOnce("ToggleAction", ex);
            }
        }

        [KSPAction("Deploy Landing Legs")]
        public void ExtendAction(KSPActionParam param)
        {
            try
            {
                SetDeployed(true, syncSymmetry: false);
            }
            catch (Exception ex)
            {
                LogErrorOnce("ExtendAction", ex);
            }
        }

        [KSPAction("Retract Landing Legs")]
        public void RetractAction(KSPActionParam param)
        {
            try
            {
                SetDeployed(false, syncSymmetry: false);
            }
            catch (Exception ex)
            {
                LogErrorOnce("RetractAction", ex);
            }
        }

        // ------------------------------------------------------------------
        // Core Articulation & Mapping Logic
        // ------------------------------------------------------------------

        private void SetDeployed(bool deployed, bool syncSymmetry)
        {
            bool wasDeployed = isDeployed;
            isDeployed = deployed;

            if (deployed)
            {
                if (!wasDeployed || normalizedTime < (splayMinNorm - NormEpsilon))
                    _isInitialDeploy = true;
            }
            else
            {
                _isInitialDeploy = false;
            }

            UpdateTelemetryAndEvents(GetTargetNorm());

            if (syncSymmetry && part != null && part.symmetryCounterparts != null)
            {
                for (int i = 0; i < part.symmetryCounterparts.Count; i++)
                {
                    Part symPart = part.symmetryCounterparts[i];
                    if (symPart == null)
                        continue;

                    ModuleOOPSArticulatedLeg symMod = symPart.FindModuleImplementing<ModuleOOPSArticulatedLeg>();
                    if (symMod != null && symMod != this)
                        symMod.SetDeployed(deployed, syncSymmetry: false);
                }
            }
        }

        private void StepAnimation(float dt)
        {
            SanitizeConfigAndFields();

            float targetNorm = GetTargetNorm();
            float speed = Mathf.Clamp(deploySpeed, 0.05f, 10f);
            float duration = baseDurationSec > 0.01f ? baseDurationSec : 4.0f;
            float clampedDt = Mathf.Max(0f, dt);
            float maxStep = clampedDt * (speed / duration);

            float prevNorm = normalizedTime;
            bool normMoved = false;

            if (Mathf.Abs(normalizedTime - targetNorm) > NormEpsilon)
            {
                normalizedTime = Mathf.MoveTowards(normalizedTime, targetNorm, maxStep);
                normMoved = Mathf.Abs(normalizedTime - prevNorm) > 1e-6f;
            }
            else if (Mathf.Abs(normalizedTime - targetNorm) > 1e-6f)
            {
                normalizedTime = targetNorm;
                normMoved = true;
            }

            float prevLength = currentLegLength;
            bool lengthMoved = false;
            float lengthStep = clampedDt * speed * 0.5f;

            if (Mathf.Abs(currentLegLength - targetLegLength) > LengthEpsilon)
            {
                currentLegLength = Mathf.MoveTowards(currentLegLength, targetLegLength, lengthStep);
                lengthMoved = Mathf.Abs(currentLegLength - prevLength) > 1e-6f;
            }
            else if (Mathf.Abs(currentLegLength - targetLegLength) > 1e-6f)
            {
                currentLegLength = targetLegLength;
                lengthMoved = true;
            }

            if (_needsInitialSample || normMoved || lengthMoved)
            {
                if (_animators.Count == 0)
                    CacheAnimators();
                if (_legRigs.Count == 0)
                    CacheLegRigs();

                ApplyPose();
                _needsInitialSample = false;
            }

            UpdateTelemetryAndEvents(targetNorm);
        }

        private void UpdateTelemetryAndEvents(float targetNorm)
        {
            bool atNormTarget = Mathf.Abs(normalizedTime - targetNorm) <= NormEpsilon;
            bool atLengthTarget = Mathf.Abs(currentLegLength - targetLegLength) <= LengthEpsilon;

            if (!isDeployed)
            {
                if (atNormTarget)
                {
                    normalizedTime = 0f;
                    legStatus = "Stowed";
                }
                else
                {
                    legStatus = "Retracting";
                }
            }
            else
            {
                if (atNormTarget && atLengthTarget)
                {
                    normalizedTime = targetNorm;
                    currentLegLength = targetLegLength;
                    _isInitialDeploy = false;
                    legStatus = "Deployed";
                }
                else if (_isInitialDeploy || normalizedTime < (splayMinNorm - NormEpsilon))
                {
                    legStatus = "Deploying";
                }
                else
                {
                    legStatus = "Adjusting";
                }
            }

            currentSplayDeg = NormToSplay(normalizedTime);

            BaseEvent deployEvt = Events["DeployLegs"];
            if (deployEvt != null)
                deployEvt.active = !isDeployed;

            BaseEvent retractEvt = Events["RetractLegs"];
            if (retractEvt != null)
                retractEvt.active = isDeployed;
        }

        private float GetTargetNorm()
        {
            return isDeployed ? SplayToNorm(targetSplayDeg) : 0f;
        }

        private float SplayToNorm(float splayDeg)
        {
            float minS = minSplayDeg;
            float maxS = maxSplayDeg > minS ? maxSplayDeg : minS + 1f;
            float minN = Mathf.Clamp01(splayMinNorm);
            float maxN = Mathf.Clamp(splayMaxNorm, minN + 0.001f, 1f);
            float t = Mathf.InverseLerp(minS, maxS, Mathf.Clamp(splayDeg, minS, maxS));
            return Mathf.Lerp(minN, maxN, t);
        }

        private float NormToSplay(float norm)
        {
            float n = Mathf.Clamp01(norm);
            if (n <= 1e-5f)
                return 0f;

            float minS = minSplayDeg;
            float maxS = maxSplayDeg > minS ? maxSplayDeg : minS + 1f;
            float minN = Mathf.Clamp(splayMinNorm, 0.001f, 0.999f);
            float maxN = Mathf.Clamp(splayMaxNorm, minN + 0.001f, 1f);

            if (n < minN)
                return Mathf.Lerp(0f, minS, n / minN);

            float t = Mathf.InverseLerp(minN, maxN, Mathf.Clamp(n, minN, maxN));
            return Mathf.Lerp(minS, maxS, t);
        }

        private void SanitizeConfigAndFields()
        {
            if (maxSplayDeg <= minSplayDeg)
                maxSplayDeg = minSplayDeg + 1f;

            splayMinNorm = Mathf.Clamp(splayMinNorm, 0.01f, 0.99f);
            splayMaxNorm = Mathf.Clamp(splayMaxNorm, splayMinNorm + 0.01f, 1f);

            if (baseDurationSec <= 0.01f)
                baseDurationSec = 4.0f;

            if (maxStrokeMeters < 0f)
                maxStrokeMeters = 0f;

            targetSplayDeg = Mathf.Clamp(targetSplayDeg, minSplayDeg, maxSplayDeg);
            targetLegLength = Mathf.Clamp(targetLegLength, MinLegLength, MaxLegLength);
            currentLegLength = Mathf.Clamp(currentLegLength, MinLegLength, MaxLegLength);
            deploySpeed = Mathf.Clamp(deploySpeed, 0.2f, 2.5f);
            normalizedTime = Mathf.Clamp01(normalizedTime);
        }

        private void ApplyFloatRangeBounds()
        {
            BaseField splayField = Fields["targetSplayDeg"];
            if (splayField == null)
                return;

            UI_FloatRange editorRange = splayField.uiControlEditor as UI_FloatRange;
            if (editorRange != null)
            {
                editorRange.minValue = minSplayDeg;
                editorRange.maxValue = maxSplayDeg;
            }

            UI_FloatRange flightRange = splayField.uiControlFlight as UI_FloatRange;
            if (flightRange != null)
            {
                flightRange.minValue = minSplayDeg;
                flightRange.maxValue = maxSplayDeg;
            }
        }

        // ------------------------------------------------------------------
        // Unity Legacy Animation Sampling
        // ------------------------------------------------------------------

        private void CacheAnimators()
        {
            _animators.Clear();

            if (part == null || string.IsNullOrEmpty(animationName))
                return;

            Animation[] modelAnims = part.FindModelAnimators(animationName);
            if (modelAnims != null)
            {
                for (int i = 0; i < modelAnims.Length; i++)
                    TryAddAnimator(modelAnims[i]);
            }

            // Fallback across inactive subtrees (e.g., B9PartSwitch-toggled children), scoped to this part's model.
            Transform searchRoot = part.FindModelTransform("model");
            if (searchRoot == null)
                searchRoot = part.transform;

            Animation[] allAnims = searchRoot.GetComponentsInChildren<Animation>(true);
            if (allAnims != null)
            {
                for (int i = 0; i < allAnims.Length; i++)
                {
                    Animation anim = allAnims[i];
                    if (anim == null)
                        continue;

                    Part ownerPart = anim.GetComponentInParent<Part>();
                    if (ownerPart != null && ownerPart != part)
                        continue;

                    TryAddAnimator(anim);
                }
            }

            if (_animators.Count == 0 && HighLogic.LoadedScene != GameScenes.LOADING)
            {
                Debug.LogWarning(
                    LogPrefix + "No Animation component containing clip '" + animationName +
                    "' found on part '" + part.name + "'.");
            }
        }

        private void CacheLegRigs()
        {
            _legRigs.Clear();

            if (part == null)
                return;

            Transform searchRoot = part.FindModelTransform("model");
            if (searchRoot == null)
                searchRoot = part.transform;

            Transform[] allTransforms = searchRoot.GetComponentsInChildren<Transform>(true);
            if (allTransforms == null)
                return;

            for (int i = 0; i < allTransforms.Length; i++)
            {
                Transform t = allTransforms[i];
                if (t == null)
                    continue;

                Part ownerPart = t.GetComponentInParent<Part>();
                if (ownerPart != null && ownerPart != part)
                    continue;

                Transform upperTube = t.Find("UpperTube");
                if (upperTube == null)
                    continue;

                Transform innerPiston = upperTube.Find("InnerPiston");
                Transform ankleGimbal = t.Find("AnkleGimbal");
                if (innerPiston == null || ankleGimbal == null)
                    continue;

                _legRigs.Add(new LegRig
                {
                    UpperTube = upperTube,
                    InnerPiston = innerPiston,
                    AnkleGimbal = ankleGimbal
                });
            }
        }

        private void TryAddAnimator(Animation anim)
        {
            if (anim == null || _animators.Contains(anim))
                return;

            AnimationState state = anim[animationName];
            if (state == null)
                return;

            anim.playAutomatically = false;
            anim.cullingType = AnimationCullingType.AlwaysAnimate;
            state.layer = 0;
            state.blendMode = AnimationBlendMode.Blend;
            state.wrapMode = WrapMode.ClampForever;
            state.speed = 0f;

            _animators.Add(anim);
        }

        private void ApplyPose()
        {
            // Always sample the clip fresh first so telescoping offsets never accumulate drift.
            SampleAnimation(normalizedTime);

            float gateStart = Mathf.Min(0.15f, splayMinNorm * 0.5f);
            float lengthGate = Mathf.InverseLerp(gateStart, splayMinNorm, normalizedTime);
            float strokeMeters = (currentLegLength - 1.0f) * maxStrokeMeters * lengthGate;

            if (Mathf.Abs(strokeMeters) <= 1e-6f || _legRigs.Count == 0)
                return;

            Vector3 localOffset = LegLocalAxis * strokeMeters;
            for (int i = 0; i < _legRigs.Count; i++)
            {
                LegRig rig = _legRigs[i];
                if (rig.UpperTube == null || rig.InnerPiston == null || rig.AnkleGimbal == null)
                    continue;

                rig.InnerPiston.localPosition += localOffset;
                rig.AnkleGimbal.position += rig.UpperTube.TransformVector(localOffset);
            }
        }

        private void SampleAnimation(float norm)
        {
            float clamped = Mathf.Clamp01(norm);

            for (int i = 0; i < _animators.Count; i++)
            {
                Animation anim = _animators[i];
                if (anim == null)
                    continue;

                AnimationState state = anim[animationName];
                if (state == null)
                    continue;

                state.wrapMode = WrapMode.ClampForever;
                state.speed = 0f;
                state.weight = 1f;
                state.enabled = true;
                state.normalizedTime = clamped;
                anim.Sample();
                state.enabled = false;
            }
        }

        private void LogErrorOnce(string context, Exception ex)
        {
            if (_errorLogged)
                return;

            _errorLogged = true;
            Debug.LogError(LogPrefix + context + " failed on part '" + (part != null ? part.name : "null") + "': " + ex);
        }
    }
}
