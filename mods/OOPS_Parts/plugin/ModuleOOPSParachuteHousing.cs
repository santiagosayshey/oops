using System;
using System.Collections.Generic;
using UnityEngine;

namespace OOPS.Parts
{
    /// <summary>
    /// Procedural housing, status LED, and visual canopy motion controller for OOPS Aerospace PRS parachutes.
    ///
    /// Owns five cleanly isolated visual behaviors (ZERO override of stock ModuleParachute aero/drag/gates):
    ///   1. Hinged twin clamshell/curved bay doors (`HatchPivot_L`/`HatchPivot_R`, 0 -> 105 deg) with
    ///      reload snap-open, EVA Repack auto-close, and symmetry-synced VAB/SPH `Preview Hatch` toggle.
    ///   2. Deferred-safe HDR `part.mpb` `_EmissiveColor` (> 2.0 for TUFX bloom) + nearby `UnityEngine.Light`
    ///      point-light spill on `StatusLED` (Red unsafe · Orange armed · Blue semi · Green full · Off cut/stowed).
    ///   3. 1:1 port of approved `preview/src/{physics,canopy_rig}.js` procedural canopy motion:
    ///      pairwise multi-canopy ballooning repulsion, dynamic-pressure breathing & lobe flutter,
    ///      and low-speed horizontal gravity droop + catenary riser sag.
    ///   4. Static `RiserStrop` bridle shown only while a canopy is actually out.
    ///   5. Detached visual-only `OOPSCanopyCollapseGhost` ground-drape collapse on DEPLOYED/SEMIDEPLOYED -> CUT.
    /// </summary>
    public class ModuleOOPSParachuteHousing : PartModule
    {
        private const string LogPrefix = "[OOPS_Parts:ModuleOOPSParachuteHousing] ";
        private const float UnpackGraceSeconds = 1.2f;
        private const float RhoSeaLevel = 1.225f;
        private const float LedLightMaxCamDistSq = 40f * 40f;

        private static readonly int EmissiveColorId = Shader.PropertyToID("_EmissiveColor");

        // Deferred-calibrated pure-chroma HDR emissive colors (> 2.0 peaks for crisp TUFX bloom,
        // zero white cross-channels so ruby-red / deep amber / cobalt-blue / emerald-green never wash out!)
        private static readonly Color HdrStandby = new Color(0.04f, 0.06f, 0.08f, 1.0f);
        private static readonly Color HdrOff     = new Color(0.00f, 0.00f, 0.00f, 1.0f);
        private static readonly Color HdrRed     = new Color(2.25f, 0.00f, 0.00f, 1.0f);
        private static readonly Color HdrOrange  = new Color(2.25f, 0.38f, 0.00f, 1.0f);
        private static readonly Color HdrBlue    = new Color(0.00f, 0.24f, 2.45f, 1.0f);
        private static readonly Color HdrGreen   = new Color(0.00f, 2.15f, 0.06f, 1.0f);

        // Pure saturated point-light spill colors casting subtle colored glow on surrounding chamfer
        private static readonly Color LightRed    = new Color(1.00f, 0.03f, 0.01f, 1.0f);
        private static readonly Color LightOrange = new Color(1.00f, 0.30f, 0.01f, 1.0f);
        private static readonly Color LightBlue   = new Color(0.04f, 0.32f, 1.00f, 1.0f);
        private static readonly Color LightGreen  = new Color(0.04f, 1.00f, 0.12f, 1.0f);

        // Per-vessel active registry so clustered chutes solve pairwise repulsion with zero GC allocs
        private static readonly Dictionary<uint, List<ModuleOOPSParachuteHousing>> ActiveByVessel =
            new Dictionary<uint, List<ModuleOOPSParachuteHousing>>(8);

        // ------------------------------------------------------------------
        // Part .cfg configuration fields
        // ------------------------------------------------------------------

        [KSPField] public string leftPivotName = "HatchPivot_L";
        [KSPField] public string rightPivotName = "HatchPivot_R";
        [KSPField] public string ledTransformName = "StatusLED";
        [KSPField] public string canopyRootName = "CanopyRoot";
        [KSPField] public string riserRigName = "RiserRig";
        [KSPField] public string riserStropName = "RiserStrop";

        [KSPField] public float openAngleDeg = 105f;
        [KSPField] public float openSpeedDegPerSec = 420f;
        [KSPField] public float closeSpeedDegPerSec = 120f;
        // Unity Y-rotation signs that swing each door outward: inline (+Z outward) = -1/+1, radial (-Z outward) = +1/-1
        [KSPField] public float leftSign = -1f;
        [KSPField] public float rightSign = 1f;

        [KSPField] public float ledLightRange = 0.24f;
        [KSPField] public float ledLightIntensity = 0.58f;
        [KSPField] public float ledLightOffsetZ = 0.012f;

        [KSPField] public float nominalRiserLength = 13.8f;
        [KSPField] public float nominalCanopyRadius = 4.55f;
        [KSPField] public bool isDragChute = false;
        [KSPField] public float collapseRestSeconds = 3.5f;

        // ------------------------------------------------------------------
        // VAB / SPH interactive toggle (symmetry-synced)
        // ------------------------------------------------------------------

        [KSPField(
            isPersistant = true,
            guiActive = false,
            guiActiveEditor = true,
            guiName = "Preview Hatch")]
        [UI_Toggle(
            disabledText = "Closed",
            enabledText = "Open",
            scene = UI_Scene.Editor,
            affectSymCounterparts = UI_Scene.Editor)]
        public bool previewHatchOpen = false;

        // ------------------------------------------------------------------
        // Runtime state & cached transforms
        // ------------------------------------------------------------------

        private ModuleParachute _chute;
        private Transform _leftPivot;
        private Transform _rightPivot;
        private Quaternion _leftBaseRot = Quaternion.identity;
        private Quaternion _rightBaseRot = Quaternion.identity;

        private Transform _ledTransform;
        private Renderer _ledRenderer;
        private Light _ledLight;
        private Transform _ledLightTransform;
        private MaterialPropertyBlock _fallbackMpb;

        private Transform _canopyRoot;
        private Transform _riserRig;
        private Quaternion _riserRigBaseRot = Quaternion.identity;

        private Transform _riserStrop;
        private Transform _bRiserBase;
        private Transform _bRiserMid;
        private Transform _bSwivel;
        private Transform _bSkirt;
        private Transform _bRing2;
        private Transform _bRing1;
        private Transform _bApex;
        private readonly Transform[] _lobeBones = new Transform[4];

        private Vector3 _baseRiserMidPos;
        private Vector3 _baseSwivelPos;
        private Vector3 _baseRing2Scale = Vector3.one;
        private Vector3 _baseRing1Scale = Vector3.one;
        private Vector3 _baseApexScale = Vector3.one;
        private readonly Quaternion[] _baseLobeRot = new Quaternion[4];

        private float _currentHatchDeg = 0f;
        private float _flightStartTime = 0f;
        private float _semiDeployStartTime = 0f;
        private float _phaseOffset = 0f;
        private float _seed = 0f;

        private ModuleParachute.deploymentStates _prevState = ModuleParachute.deploymentStates.STOWED;
        private bool _hasPrevState = false;
        private bool _wasPreviewOpen = false;

        // Procedural motion integrator states (exact 1:1 with preview/src/physics.js)
        private float _inflation = 0f;
        private Vector3 _thetaVec = Vector3.zero;
        private Vector3 _thetaVel = Vector3.zero;
        private float _droopAngleRad = 0f;
        private float _droopVelRad = 0f;
        private Vector3 _currentTrailDir = Vector3.up;
        private uint _registeredVesselPid = 0u;
        private bool _errorLogged = false;

        // ------------------------------------------------------------------
        // KSP Lifecycle
        // ------------------------------------------------------------------

        public override void OnStart(StartState state)
        {
            base.OnStart(state);
            try
            {
                _chute = part != null ? part.FindModuleImplementing<ModuleParachute>() : null;
                CacheHierarchy();
                EnsureLedPointLight();

                uint pid = (part != null && part.flightID != 0u)
                    ? part.flightID
                    : unchecked((uint)System.Runtime.CompilerServices.RuntimeHelpers.GetHashCode(this));
                _seed = ((pid % 997u) * 0.0137f) + 0.3f;
                _phaseOffset = ((pid % 360u) * Mathf.Deg2Rad);
                _flightStartTime = Time.time;

                if (HighLogic.LoadedSceneIsEditor)
                {
                    _wasPreviewOpen = previewHatchOpen;
                    _currentHatchDeg = previewHatchOpen ? openAngleDeg : 0f;
                    ApplyHatchAngles(_currentHatchDeg);
                    ApplyLedVisuals(HdrStandby, Color.black, 0f, forceOffLight: true);
                    SetStropVisible(false);
                }
                else if (HighLogic.LoadedSceneIsFlight)
                {
                    ModuleParachute.deploymentStates st = GetDeploymentState();
                    _prevState = st;
                    _hasPrevState = true;
                    _semiDeployStartTime = Time.time;
                    SetStropVisible(IsCanopyOutState(st));

                    bool shouldBeOpen = IsDoorOpenState(st);
                    _currentHatchDeg = shouldBeOpen ? openAngleDeg : 0f;
                    ApplyHatchAngles(_currentHatchDeg);

                    _inflation = (st == ModuleParachute.deploymentStates.DEPLOYED) ? 1f
                               : (st == ModuleParachute.deploymentStates.SEMIDEPLOYED) ? 0.32f : 0f;
                    RegisterWithVessel();
                    UpdateLedState();
                }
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
                if (_chute == null && part != null)
                    _chute = part.FindModuleImplementing<ModuleParachute>();
                if (_leftPivot == null && _rightPivot == null)
                    CacheHierarchy();
                if (_ledLight == null)
                    EnsureLedPointLight();

                if (HighLogic.LoadedSceneIsFlight)
                {
                    ModuleParachute.deploymentStates st = GetDeploymentState();
                    if (IsDoorOpenState(st))
                    {
                        _currentHatchDeg = openAngleDeg;
                        ApplyHatchAngles(_currentHatchDeg);
                    }
                    RegisterWithVessel();
                    UpdateLedState();
                }
            }
            catch (Exception ex)
            {
                LogErrorOnce("OnStartFinished", ex);
            }
        }

        private void OnDisable()
        {
            UnregisterFromVessel();
            if (_ledLight != null)
                _ledLight.enabled = false;
        }

        private void OnDestroy()
        {
            UnregisterFromVessel();
        }

        public override string GetModuleDisplayName()
        {
            return "Parachute Mortar Housing";
        }

        private void CacheHierarchy()
        {
            if (part == null)
                return;

            _leftPivot = part.FindModelTransform(leftPivotName);
            _rightPivot = part.FindModelTransform(rightPivotName);
            if (_leftPivot != null)
                _leftBaseRot = _leftPivot.localRotation;
            if (_rightPivot != null)
                _rightBaseRot = _rightPivot.localRotation;

            _ledTransform = part.FindModelTransform(ledTransformName);
            if (_ledTransform != null)
                _ledRenderer = _ledTransform.GetComponent<Renderer>();

            _canopyRoot = part.FindModelTransform(canopyRootName);
            _riserRig = part.FindModelTransform(riserRigName);
            _riserStrop = part.FindModelTransform(riserStropName);
            if (_riserRig != null)
                _riserRigBaseRot = _riserRig.localRotation;

            if (_riserRig != null)
            {
                Transform[] bones = _riserRig.GetComponentsInChildren<Transform>(true);
                for (int i = 0; i < bones.Length; i++)
                {
                    Transform b = bones[i];
                    switch (b.name)
                    {
                        case "B_RiserBase": _bRiserBase = b; break;
                        case "B_RiserMid": _bRiserMid = b; _baseRiserMidPos = b.localPosition; break;
                        case "B_Swivel": _bSwivel = b; _baseSwivelPos = b.localPosition; break;
                        case "B_CanopySkirt": _bSkirt = b; break;
                        case "B_CanopyRing_2": _bRing2 = b; _baseRing2Scale = b.localScale; break;
                        case "B_CanopyRing_1": _bRing1 = b; _baseRing1Scale = b.localScale; break;
                        case "B_CanopyApex": _bApex = b; _baseApexScale = b.localScale; break;
                        case "B_Lobe_N": _lobeBones[0] = b; _baseLobeRot[0] = b.localRotation; break;
                        case "B_Lobe_E": _lobeBones[1] = b; _baseLobeRot[1] = b.localRotation; break;
                        case "B_Lobe_S": _lobeBones[2] = b; _baseLobeRot[2] = b.localRotation; break;
                        case "B_Lobe_W": _lobeBones[3] = b; _baseLobeRot[3] = b.localRotation; break;
                    }
                }
            }
        }

        private void EnsureLedPointLight()
        {
            if (_ledTransform == null || _ledLight != null)
                return;

            Transform existing = _ledTransform.Find("StatusLED_PointLight");
            GameObject lightObj = existing != null ? existing.gameObject : new GameObject("StatusLED_PointLight");
            lightObj.transform.SetParent(_ledTransform, worldPositionStays: false);
            // Blender StatusLED +Y outward normal maps to Unity local +Z (Vector3.forward)
            lightObj.transform.localPosition = new Vector3(0f, 0f, ledLightOffsetZ);
            lightObj.transform.localRotation = Quaternion.identity;

            Light lt = lightObj.GetComponent<Light>();
            if (lt == null)
                lt = lightObj.AddComponent<Light>();
            lt.type = LightType.Point;
            lt.range = Mathf.Max(0.08f, ledLightRange);
            lt.intensity = 0f;
            lt.shadows = LightShadows.None;
            lt.cullingMask = (1 << 0) | (1 << 15);
            lt.enabled = false;

            _ledLight = lt;
            _ledLightTransform = lightObj.transform;
        }

        private void RegisterWithVessel()
        {
            if (vessel == null)
                return;
            uint pid = vessel.persistentId;
            if (pid == 0u)
                pid = unchecked((uint)vessel.id.GetHashCode());
            if (_registeredVesselPid == pid)
                return;
            UnregisterFromVessel();

            List<ModuleOOPSParachuteHousing> list;
            if (!ActiveByVessel.TryGetValue(pid, out list))
            {
                list = new List<ModuleOOPSParachuteHousing>(8);
                ActiveByVessel[pid] = list;
            }
            if (!list.Contains(this))
                list.Add(this);
            _registeredVesselPid = pid;
        }

        private void UnregisterFromVessel()
        {
            if (_registeredVesselPid == 0u)
                return;
            List<ModuleOOPSParachuteHousing> list;
            if (ActiveByVessel.TryGetValue(_registeredVesselPid, out list))
            {
                list.Remove(this);
                if (list.Count == 0)
                    ActiveByVessel.Remove(_registeredVesselPid);
            }
            _registeredVesselPid = 0u;
        }

        // ------------------------------------------------------------------
        // Per-Frame Update / LateUpdate (Runs AFTER ModuleParachute.FixedUpdate)
        // ------------------------------------------------------------------

        private void Update()
        {
            if (!HighLogic.LoadedSceneIsEditor)
                return;

            try
            {
                if (previewHatchOpen != _wasPreviewOpen)
                {
                    _wasPreviewOpen = previewHatchOpen;
                    SyncEditorPreviewToSymmetry(previewHatchOpen);
                }

                float target = previewHatchOpen ? openAngleDeg : 0f;
                float speed = previewHatchOpen ? openSpeedDegPerSec : closeSpeedDegPerSec;
                if (Mathf.Abs(_currentHatchDeg - target) > 0.05f)
                {
                    _currentHatchDeg = Mathf.MoveTowards(_currentHatchDeg, target, speed * Time.deltaTime);
                    ApplyHatchAngles(_currentHatchDeg);
                }

                ApplyLedVisuals(HdrStandby, Color.black, 0f, forceOffLight: true);
            }
            catch (Exception ex)
            {
                LogErrorOnce("Update", ex);
            }
        }

        private void LateUpdate()
        {
            if (!HighLogic.LoadedSceneIsFlight)
                return;

            try
            {
                if (vessel == null || !vessel.loaded)
                    return;

                RegisterWithVessel();

                ModuleParachute.deploymentStates curState = GetDeploymentState();

                bool canopyOut = IsCanopyOutState(curState);
                if (canopyOut && !IsCanopyOutState(_prevState))
                    _semiDeployStartTime = Time.time;
                SetStropVisible(canopyOut);

                // Canopy out -> CUT: hand the visuals to a detached collapse ghost, but only if it ever opened
                if (_hasPrevState
                    && IsCanopyOutState(_prevState)
                    && curState == ModuleParachute.deploymentStates.CUT
                    && CanopyActuallyOpened())
                {
                    TrySpawnCollapseGhost();
                }

                // Detect EVA Repack (CUT -> STOWED): reset procedural integrators cleanly
                if (_hasPrevState
                    && _prevState == ModuleParachute.deploymentStates.CUT
                    && curState == ModuleParachute.deploymentStates.STOWED)
                {
                    ResetProceduralMotion();
                }

                _prevState = curState;
                _hasPrevState = true;

                // 1. Hinged Hatch Cover Kinematics (0 -> 105 deg @ 420 deg/s; EVA repack close @ 120 deg/s)
                float dt = Mathf.Min(Time.deltaTime, 0.05f);
                bool wantOpen = IsDoorOpenState(curState);
                float targetDeg = wantOpen ? openAngleDeg : 0f;
                float rate = wantOpen ? openSpeedDegPerSec : closeSpeedDegPerSec;
                if (Mathf.Abs(_currentHatchDeg - targetDeg) > 0.05f)
                {
                    _currentHatchDeg = Mathf.MoveTowards(_currentHatchDeg, targetDeg, rate * dt);
                    ApplyHatchAngles(_currentHatchDeg);
                }

                // 2. Deferred-safe HDR StatusLED + nearby point-light spill
                UpdateLedState();

                // 3. Procedural Canopy Motion (Multi-chute repulsion + breathing/flutter + gravity droop)
                if ((curState == ModuleParachute.deploymentStates.SEMIDEPLOYED
                     || curState == ModuleParachute.deploymentStates.DEPLOYED)
                    && !vessel.packed
                    && (TimeWarp.WarpMode == TimeWarp.Modes.LOW || TimeWarp.CurrentRate <= 1f))
                {
                    StepProceduralCanopyMotion(curState, dt);
                }
                else if (curState == ModuleParachute.deploymentStates.STOWED
                         || curState == ModuleParachute.deploymentStates.ACTIVE)
                {
                    if (_riserRig != null)
                        _riserRig.localRotation = _riserRigBaseRot;
                }
            }
            catch (Exception ex)
            {
                LogErrorOnce("LateUpdate", ex);
            }
        }

        // ------------------------------------------------------------------
        // 1. Hatch Cover Articulation
        // ------------------------------------------------------------------

        private static bool IsDoorOpenState(ModuleParachute.deploymentStates st)
        {
            return st == ModuleParachute.deploymentStates.SEMIDEPLOYED
                || st == ModuleParachute.deploymentStates.DEPLOYED
                || st == ModuleParachute.deploymentStates.CUT;
        }

        private static bool IsCanopyOutState(ModuleParachute.deploymentStates st)
        {
            return st == ModuleParachute.deploymentStates.SEMIDEPLOYED
                || st == ModuleParachute.deploymentStates.DEPLOYED;
        }

        private void SetStropVisible(bool visible)
        {
            if (_riserStrop != null && _riserStrop.gameObject.activeSelf != visible)
                _riserStrop.gameObject.SetActive(visible);
        }

        /// <summary>Role switches change canopy size and drag/main behaviour after this module has started.</summary>
        public void SyncFromParachuteRole(bool dragChute, float riserLen, float canopyRadius)
        {
            isDragChute = dragChute;
            nominalRiserLength = riserLen;
            nominalCanopyRadius = canopyRadius;
        }

        private void ApplyHatchAngles(float angleDeg)
        {
            if (_leftPivot != null)
                _leftPivot.localRotation = _leftBaseRot * Quaternion.AngleAxis(leftSign * angleDeg, Vector3.up);
            if (_rightPivot != null)
                _rightPivot.localRotation = _rightBaseRot * Quaternion.AngleAxis(rightSign * angleDeg, Vector3.up);
        }

        private void SyncEditorPreviewToSymmetry(bool open)
        {
            if (part == null || part.symmetryCounterparts == null)
                return;
            for (int i = 0; i < part.symmetryCounterparts.Count; i++)
            {
                Part sym = part.symmetryCounterparts[i];
                if (sym == null)
                    continue;
                ModuleOOPSParachuteHousing mod = sym.FindModuleImplementing<ModuleOOPSParachuteHousing>();
                if (mod != null && mod != this)
                {
                    mod.previewHatchOpen = open;
                    mod._wasPreviewOpen = open;
                }
            }
        }

        // ------------------------------------------------------------------
        // 2. Deferred-Safe HDR StatusLED (`part.mpb`) + Point-Light Spill
        // ------------------------------------------------------------------

        private ModuleParachute.deploymentStates GetDeploymentState()
        {
            return _chute != null ? _chute.deploymentState : ModuleParachute.deploymentStates.STOWED;
        }

        private void UpdateLedState()
        {
            if (_chute == null)
            {
                ApplyLedVisuals(HdrOff, Color.black, 0f, forceOffLight: true);
                return;
            }

            ModuleParachute.deploymentStates st = _chute.deploymentState;

            // Priority 2: DEPLOYED -> Green
            if (st == ModuleParachute.deploymentStates.DEPLOYED)
            {
                ApplyLedVisuals(HdrGreen, LightGreen, ledLightIntensity, forceOffLight: false);
                return;
            }

            // Priority 3: SEMIDEPLOYED -> Blue
            if (st == ModuleParachute.deploymentStates.SEMIDEPLOYED)
            {
                ApplyLedVisuals(HdrBlue, LightBlue, ledLightIntensity, forceOffLight: false);
                return;
            }

            // Priority 4: CUT -> Off
            if (st == ModuleParachute.deploymentStates.CUT)
            {
                ApplyLedVisuals(HdrOff, Color.black, 0f, forceOffLight: true);
                return;
            }

            // Priority 5: (STOWED || ACTIVE) & atmDensity > 0 & UNSAFE (after 1.2s unpack grace) -> Red (2 Hz pulse if ACTIVE)
            bool pastGrace = (Time.time - _flightStartTime) >= UnpackGraceSeconds;
            if (pastGrace
                && vessel != null
                && vessel.atmDensity > 1e-6
                && _chute.deploymentSafeState == ModuleParachute.deploymentSafeStates.UNSAFE)
            {
                float pulse = (st == ModuleParachute.deploymentStates.ACTIVE)
                    ? (0.35f + 0.65f * (0.5f + 0.5f * Mathf.Sin(Time.time * 4f * Mathf.PI)))
                    : 1.0f;
                Color hdrPulse = new Color(HdrRed.r * pulse, HdrRed.g * pulse, HdrRed.b * pulse, 1.0f);
                ApplyLedVisuals(hdrPulse, LightRed, ledLightIntensity * pulse, forceOffLight: false);
                return;
            }

            // Priority 6: ACTIVE (SAFE / RISKY / NONE) -> Orange
            if (st == ModuleParachute.deploymentStates.ACTIVE)
            {
                ApplyLedVisuals(HdrOrange, LightOrange, ledLightIntensity, forceOffLight: false);
                return;
            }

            // Priority 7: STOWED (SAFE / RISKY / NONE) -> Off
            ApplyLedVisuals(HdrOff, Color.black, 0f, forceOffLight: true);
        }

        private void ApplyLedVisuals(Color hdrColor, Color lightColor, float lightIntensity, bool forceOffLight)
        {
            if (_ledRenderer != null)
            {
                MaterialPropertyBlock mpb = (part != null && part.mpb != null) ? part.mpb : GetFallbackMpb();
                mpb.SetColor(EmissiveColorId, hdrColor);
                _ledRenderer.SetPropertyBlock(mpb);
            }

            if (_ledLight != null)
            {
                bool shouldEnable = !forceOffLight && lightIntensity > 0.01f && IsLedNearActiveCamera();
                _ledLight.enabled = shouldEnable;
                if (shouldEnable)
                {
                    _ledLight.color = lightColor;
                    _ledLight.intensity = lightIntensity;
                    _ledLight.range = Mathf.Max(0.08f, ledLightRange);
                }
            }
        }

        private MaterialPropertyBlock GetFallbackMpb()
        {
            if (_fallbackMpb == null)
                _fallbackMpb = new MaterialPropertyBlock();
            return _fallbackMpb;
        }

        private bool IsLedNearActiveCamera()
        {
            if (_ledLightTransform == null || !HighLogic.LoadedSceneIsFlight)
                return false;
            if (vessel == null || !vessel.loaded || vessel.packed)
                return false;
            FlightCamera fc = FlightCamera.fetch;
            if (fc == null || fc.mainCamera == null)
                return false;
            Vector3 d = fc.mainCamera.transform.position - _ledLightTransform.position;
            return d.sqrMagnitude <= LedLightMaxCamDistSq;
        }

        // ------------------------------------------------------------------
        // 3. Procedural Canopy Motion (1:1 preview/src/{physics,canopy_rig}.js)
        // ------------------------------------------------------------------

        private void ResetProceduralMotion()
        {
            _inflation = 0f;
            _thetaVec = Vector3.zero;
            _thetaVel = Vector3.zero;
            _droopAngleRad = 0f;
            _droopVelRad = 0f;
            if (_riserRig != null)
                _riserRig.localRotation = _riserRigBaseRot;
            if (_bRing2 != null) _bRing2.localScale = _baseRing2Scale;
            if (_bRing1 != null) _bRing1.localScale = _baseRing1Scale;
            if (_bApex != null) _bApex.localScale = _baseApexScale;
            if (_bRiserMid != null) _bRiserMid.localPosition = _baseRiserMidPos;
            if (_bSwivel != null) _bSwivel.localPosition = _baseSwivelPos;
            for (int i = 0; i < 4; i++)
            {
                if (_lobeBones[i] != null)
                    _lobeBones[i].localRotation = _baseLobeRot[i];
            }
        }

        private float GetEffectiveCanopyRadius()
        {
            float scale = isDragChute
                ? Mathf.Lerp(0.35f, 1.0f, _inflation)
                : Mathf.Lerp(0.24f, 1.0f, Mathf.Pow(Mathf.Clamp01(_inflation), 0.82f));
            return nominalCanopyRadius * scale;
        }

        private Vector3 GetAnchorWorldPos()
        {
            return _canopyRoot != null ? _canopyRoot.position : transform.position;
        }

        private Vector3 GetOutwardWorldDir()
        {
            if (vessel == null)
                return transform.forward;
            Vector3 v = GetAnchorWorldPos() - vessel.CoM;
            if (v.sqrMagnitude < 1e-4f)
                return transform.forward;
            return v.normalized;
        }

        private void StepProceduralCanopyMotion(ModuleParachute.deploymentStates state, float dt)
        {
            if (_canopyRoot == null || _riserRig == null || dt <= 1e-5f)
                return;

            // Smooth inflation tracker matching semi (~0.32) -> full (1.0)
            float targetInfl = (state == ModuleParachute.deploymentStates.DEPLOYED) ? 1.0f
                             : (isDragChute ? 0.38f : 0.28f);
            float inflRate = (state == ModuleParachute.deploymentStates.DEPLOYED) ? 1.5f : 3.2f;
            _inflation += (targetInfl - _inflation) * Mathf.Min(1f, inflRate * dt);

            float speed = (float)vessel.srfSpeed;
            float rho = Mathf.Max(0f, (float)vessel.atmDensity);
            float qPa = 0.5f * rho * speed * speed;

            // Stock ModuleParachute aims CanopyRoot.forward along the streaming aero vector
            Vector3 stockAxis = _canopyRoot.forward;
            if (stockAxis.sqrMagnitude < 1e-4f)
                stockAxis = Vector3.up;
            else
                stockAxis.Normalize();

            Vector3 upAxis = FlightGlobals.getUpAxis(GetAnchorWorldPos());
            if (upAxis.sqrMagnitude < 1e-4f)
                upAxis = Vector3.up;
            else
                upAxis.Normalize();

            // Effect 2: Low-speed gravity droop when trailing horizontally (runway drag / shallow glide)
            Vector3 horizProj = Vector3.ProjectOnPlane(stockAxis, upAxis);
            float horizFrac = Mathf.Clamp01(horizProj.magnitude);
            float targetDroopRad = 0f;
            float ramFactor = 1f;
            float catenarySag = 0f;

            if (horizFrac > 0.25f)
            {
                const float vSag = 19.5f;
                float vSafe = Mathf.Max(2.0f, speed);
                float rhoScale = Mathf.Max(0.05f, rho / RhoSeaLevel);
                float aeroWeightRatio = (vSafe / vSag) * (vSafe / vSag) * rhoScale;
                float rawEq = Mathf.Atan2(1.0f, Mathf.Max(0.08f, aeroWeightRatio));
                targetDroopRad = Mathf.Min(24f * Mathf.Deg2Rad, rawEq * 0.52f) * horizFrac;
                if (vessel.radarAltitude < 20.0)
                {
                    float safeDrop = Mathf.Max(0f, (float)vessel.radarAltitude - (nominalCanopyRadius * 0.45f + 0.35f));
                    float maxSafeRad = Mathf.Asin(Mathf.Clamp01(safeDrop / Mathf.Max(2f, nominalRiserLength)));
                    targetDroopRad = Mathf.Min(targetDroopRad, maxSafeRad);
                }
                ramFactor = Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(4.0f, 24.0f, speed));
                catenarySag = Mathf.Lerp(1.0f, 0.04f, Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(5.0f, 48.0f, speed))) * horizFrac;
            }

            // Damped droop spring (k = 14.0, c = 6.2)
            float droopAcc = 14.0f * (targetDroopRad - _droopAngleRad) - 6.2f * _droopVelRad;
            _droopVelRad += droopAcc * dt;
            _droopAngleRad = Mathf.Clamp(_droopAngleRad + _droopVelRad * dt, 0f, 26f * Mathf.Deg2Rad);

            Vector3 droopedAxis = stockAxis;
            if (_droopAngleRad > 1e-4f && horizProj.sqrMagnitude > 1e-4f)
            {
                Vector3 droopPitchAxis = Vector3.Cross(stockAxis, -upAxis).normalized;
                droopedAxis = (Quaternion.AngleAxis(_droopAngleRad * Mathf.Rad2Deg, droopPitchAxis) * stockAxis).normalized;
            }

            // Effect 1: Pairwise 3D multi-canopy ballooning repulsion (identical constants to physics.js)
            Vector3 repForce = ComputePairwiseRepulsion(droopedAxis, upAxis, horizFrac > 0.35f);
            float qRestoring = 1.45f + Mathf.Min(2.2f, qPa / 600f);
            const float damping = 5.4f;
            float maxTan = Mathf.Tan(36f * Mathf.Deg2Rad);

            Vector3 outDir = Vector3.ProjectOnPlane(GetOutwardWorldDir(), droopedAxis);
            if (outDir.sqrMagnitude > 1e-4f)
                outDir.Normalize();
            float swayAmp = isDragChute ? 0.028f : 0.055f;
            float tNow = Time.time;

            Vector3 acc = repForce
                        - _thetaVec * qRestoring
                        - _thetaVel * damping
                        + outDir * (swayAmp * Mathf.Sin(tNow * 1.45f + _phaseOffset));

            // Suppress vertical push on runway rollouts so twin drag chutes separate laterally, not into tarmac
            if (horizFrac > 0.35f)
            {
                Vector3 accUp = Vector3.Project(acc, upAxis);
                acc -= accUp * 0.75f;
            }

            _thetaVel += acc * dt;
            _thetaVec += _thetaVel * dt;
            _thetaVec = Vector3.ProjectOnPlane(_thetaVec, droopedAxis);
            if (_thetaVec.magnitude > maxTan)
                _thetaVec = _thetaVec.normalized * maxTan;

            _currentTrailDir = (droopedAxis + _thetaVec).normalized;

            // Apply combined deflection cleanly to RiserRig.localRotation (never fighting ModuleParachute on CanopyRoot!)
            Vector3 desiredLocalFwd = _canopyRoot.InverseTransformDirection(_currentTrailDir);
            Quaternion localDeflect = Quaternion.FromToRotation(Vector3.forward, desiredLocalFwd);
            _riserRig.localRotation = localDeflect * _riserRigBaseRot;

            // Effect 1B: Dynamic-pressure-scaled canopy breathing, lobe flutter & low-speed catenary riser sag
            float qRef = isDragChute ? 1200f : 65f;
            float qNorm = Mathf.Clamp(qPa / qRef, 0.04f, 2.2f);
            float sqrtQ = Mathf.Sqrt(qNorm);
            float breathAmp = (isDragChute ? 0.042f : 0.048f) * sqrtQ * _inflation;
            float wave = isDragChute
                ? Mathf.Sin(tNow * 4.4f + _phaseOffset)
                : (0.65f * Mathf.Sin(tNow * 2.35f + _phaseOffset) + 0.35f * Mathf.Sin(tNow * 4.1f + _phaseOffset * 1.7f));
            float breathRadial = breathAmp * wave;
            float breathAxial = -0.58f * breathRadial;

            // Idempotent area-conserving radial/axial breathing on non-keyframed canopy ring bones
            // Verified in exported .mu: Unity bone local X/Y = radial, local +Z = axial streaming axis!
            if (_bRing2 != null)
            {
                float rMul = 1f + breathRadial;
                float aMul = 1f + breathAxial;
                _bRing2.localScale = new Vector3(_baseRing2Scale.x * rMul, _baseRing2Scale.y * rMul, _baseRing2Scale.z * aMul);
            }
            if (_bRing1 != null)
            {
                float rMul = 1f + breathRadial * 0.65f;
                float aMul = 1f + breathAxial * 0.65f;
                _bRing1.localScale = new Vector3(_baseRing1Scale.x * rMul, _baseRing1Scale.y * rMul, _baseRing1Scale.z * aMul);
            }
            if (_bApex != null)
            {
                float rMul = 1f + breathRadial * 0.30f;
                float aMul = 1f + breathAxial * 0.30f;
                _bApex.localScale = new Vector3(_baseApexScale.x * rMul, _baseApexScale.y * rMul, _baseApexScale.z * aMul);
            }

            // Idempotent phase-staggered wind rustling across the 4 skirt quadrant lobe bones
            float flutterDeg = (isDragChute ? 4.8f * ramFactor : 3.6f) * sqrtQ * _inflation;
            float flutterFreq = isDragChute ? 13.5f : 9.5f;
            for (int i = 0; i < 4; i++)
            {
                Transform lobe = _lobeBones[i];
                if (lobe == null)
                    continue;
                float f = Mathf.Sin(tNow * flutterFreq + i * 1.7f + _seed) * flutterDeg;
                lobe.localRotation = _baseLobeRot[i] * Quaternion.Euler(f, 0f, f * 0.45f);
            }

            // Idempotent catenary riser sag at low rollout speed (bends riser midpoint gently toward local gravity)
            if (_bRiserMid != null)
            {
                if (catenarySag > 0.01f && _bRiserMid.parent != null)
                {
                    Vector3 localDown = _bRiserMid.parent.InverseTransformDirection(-upAxis);
                    _bRiserMid.localPosition = _baseRiserMidPos + localDown * (catenarySag * 0.35f);
                }
                else
                {
                    _bRiserMid.localPosition = _baseRiserMidPos;
                }
            }
        }

        private Vector3 ComputePairwiseRepulsion(Vector3 baseAxis, Vector3 upAxis, bool isHorizontal)
        {
            List<ModuleOOPSParachuteHousing> peers;
            if (_registeredVesselPid == 0u || !ActiveByVessel.TryGetValue(_registeredVesselPid, out peers) || peers.Count < 2)
                return Vector3.zero;

            Vector3 myAnchor = GetAnchorWorldPos();
            Vector3 myDir = (baseAxis + _thetaVec).normalized;
            Vector3 myCenter = myAnchor + myDir * nominalRiserLength;
            float myR = GetEffectiveCanopyRadius();

            const float cushion = 0.14f;
            Vector3 totalForce = Vector3.zero;

            for (int i = 0; i < peers.Count; i++)
            {
                ModuleOOPSParachuteHousing other = peers[i];
                if (other == null || other == this || other._chute == null)
                    continue;
                ModuleParachute.deploymentStates ost = other._chute.deploymentState;
                if (ost != ModuleParachute.deploymentStates.SEMIDEPLOYED
                    && ost != ModuleParachute.deploymentStates.DEPLOYED)
                    continue;

                Vector3 oAnchor = other.GetAnchorWorldPos();
                Vector3 oDir = (baseAxis + other._thetaVec).normalized;
                Vector3 oCenter = oAnchor + oDir * other.nominalRiserLength;
                float oR = other.GetEffectiveCanopyRadius();

                Vector3 delta = myCenter - oCenter;
                float dist = delta.magnitude;
                float minClear = (myR + oR) * (1f + cushion);
                float wakeRange = minClear * 1.24f;
                if (dist >= wakeRange)
                    continue;

                Vector3 sepDir;
                if (dist > 0.02f)
                {
                    sepDir = delta / dist;
                }
                else
                {
                    sepDir = myAnchor - oAnchor;
                    if (sepDir.sqrMagnitude < 1e-4f)
                        sepDir = new Vector3(Mathf.Cos(_phaseOffset), 0f, Mathf.Sin(_phaseOffset));
                    sepDir.Normalize();
                }

                // Pure orthogonal angular spread (never altering axial tension)
                sepDir = Vector3.ProjectOnPlane(sepDir, baseAxis);
                if (sepDir.sqrMagnitude < 1e-5f)
                    continue;
                sepDir.Normalize();

                float mag;
                if (dist < minClear)
                {
                    float overlap = (minClear - dist) / Mathf.Max(1.0f, nominalRiserLength);
                    mag = 19.5f * overlap + 0.55f;
                }
                else
                {
                    float s = 1f - (dist - minClear) / Mathf.Max(0.01f, wakeRange - minClear);
                    mag = 0.55f * s * s;
                }

                totalForce += sepDir * mag;
            }

            if (isHorizontal)
            {
                Vector3 upComp = Vector3.Project(totalForce, upAxis);
                totalForce -= upComp * 0.75f;
            }

            return totalForce;
        }

        // ------------------------------------------------------------------
        // 4. Visual Ground-Drape Collapse Ghost Trigger
        // ------------------------------------------------------------------

        /// <summary>A chute staged and auto-cut at rest never leaves the bay, so it must not leave a ghost.</summary>
        private bool CanopyActuallyOpened()
        {
            return _inflation >= 0.25f
                && (Time.time - _semiDeployStartTime) >= 0.35f
                && (_bRiserBase == null || _bRiserBase.localScale.z >= 0.35f);
        }

        private void TrySpawnCollapseGhost()
        {
            if (_riserRig == null || vessel == null || !vessel.loaded || vessel.packed)
                return;
            if (TimeWarp.WarpMode == TimeWarp.Modes.HIGH && TimeWarp.CurrentRate > 1f)
                return;

            Vector3 cutAxis = _currentTrailDir.sqrMagnitude > 1e-4f
                ? _currentTrailDir
                : (_canopyRoot != null ? _canopyRoot.forward : Vector3.up);
            Vector3 upAxis = FlightGlobals.getUpAxis(GetAnchorWorldPos());
            bool horiz = isDragChute || Vector3.ProjectOnPlane(cutAxis, upAxis).magnitude > 0.55f;

            OOPSCanopyCollapseGhost.Spawn(
                _riserRig,
                vessel,
                cutAxis,
                GetOutwardWorldDir(),
                horiz,
                collapseRestSeconds,
                _seed);
        }

        private void LogErrorOnce(string context, Exception ex)
        {
            if (_errorLogged)
                return;
            _errorLogged = true;
            Debug.LogError(LogPrefix + context + " failed: " + ex);
        }
    }
}
