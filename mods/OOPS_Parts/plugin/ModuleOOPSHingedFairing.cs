using System;
using System.Collections.Generic;
using System.Globalization;
using System.Reflection;
using UnityEngine;

namespace OOPS.Parts
{
    /// <summary>
    /// Reusable hinged clamshell / multi-petal fairing controller for OOPS Aerospace RHF parts.
    /// Implements IScalarModule for native stock ModuleCargoBay shielding, drives a deterministic
    /// 0-90 deg legacy Unity Animation clip across VAB/Flight/reloads with live Open Angle control,
    /// provides a VAB-only cutaway view toggle, auto-sizes internal payload decks from the part
    /// attached to the inner stack node, and dynamically updates stacked ModuleCargoBay occlusion
    /// spheres and DragCubes whenever B9PartSwitch changes FairingHeight.
    /// </summary>
    public class ModuleOOPSHingedFairing : PartModule, IScalarModule
    {
        private const string LogPrefix = "[OOPS_Parts:ModuleOOPSHingedFairing] ";
        private const float MaxClipAngleDeg = 90f;
        private const float MinOpenAngleDeg = 10f;
        private const float MaxOpenAngleDeg = 90f;
        private const float NormEpsilon = 0.0005f;

        private const string ViewSolid = "Solid";
        private const string ViewHalfCutaway = "Half Cutaway";
        private const string ViewHidden = "Hidden";
        private const string AdapterAuto = "Auto";

        private struct PetalShellEntry
        {
            public int PetalIndex;
            public string HeightTag;
            public Transform Root;
            public Renderer[] Renderers;
        }

        private struct DeckSizeEntry
        {
            public string SizeTag;
            public Transform Transform;
        }

        private struct AdapterOption
        {
            public string Tag;
            public string DisplayLabel;
            public float DiameterMeters;
        }

        private struct CargoSphereSpec
        {
            public float CenterY;
            public float Radius;
        }

        private static readonly MethodInfo CargoScheduleColliderResetMethod =
            typeof(ModuleCargoBay).GetMethod(
                "scheduleColliderReset",
                BindingFlags.Instance | BindingFlags.NonPublic);

        private static readonly MethodInfo CargoColliderResetMethod =
            typeof(ModuleCargoBay).GetMethod(
                "ColliderReset",
                BindingFlags.Instance | BindingFlags.NonPublic,
                null,
                new[] { typeof(bool) },
                null);

        private static readonly MethodInfo CargoEnableShieldedVolumeMethod =
            typeof(ModuleCargoBay).GetMethod(
                "EnableShieldedVolume",
                BindingFlags.Instance | BindingFlags.NonPublic);

        // ------------------------------------------------------------------
        // Part .cfg configuration fields
        // ------------------------------------------------------------------

        [KSPField]
        public string moduleID = "OOPSHingedFairing";

        [KSPField]
        public string animationName = "RHF_Deploy";

        [KSPField]
        public float deploySpeed = 18f;

        [KSPField]
        public int petalCount = 2;

        [KSPField]
        public string innerNodeId = "bottom2";

        [KSPField]
        public string supportedAdapterSizes = "0625,125,1875,250";

        [KSPField]
        public string defaultAdapterSize = "1875";

        [KSPField]
        public string heightCargoSpecs = "";

        // ------------------------------------------------------------------
        // Interactive PAW & kRPC 0.8.0 fields
        // ------------------------------------------------------------------

        [KSPField(
            isPersistant = true,
            guiActive = true,
            guiActiveEditor = true,
            guiName = "Open Angle",
            guiUnits = "°",
            guiFormat = "F0")]
        [UI_FloatRange(
            minValue = MinOpenAngleDeg,
            maxValue = MaxOpenAngleDeg,
            stepIncrement = 5f,
            scene = UI_Scene.All,
            affectSymCounterparts = UI_Scene.All)]
        public float openAngleDeg = 90f;

        [KSPField(
            isPersistant = false,
            guiActive = true,
            guiActiveEditor = true,
            guiName = "Fairing")]
        public string fairingStatus = "Closed";

        [KSPField(
            isPersistant = true,
            guiActive = false,
            guiActiveEditor = true,
            guiName = "Editor View")]
        [UI_ChooseOption(
            options = new[] { ViewSolid, ViewHalfCutaway, ViewHidden },
            scene = UI_Scene.Editor,
            affectSymCounterparts = UI_Scene.Editor)]
        public string editorViewMode = ViewSolid;

        [KSPField(
            isPersistant = true,
            guiActive = false,
            guiActiveEditor = true,
            guiName = "Adapter Size")]
        [UI_ChooseOption(
            options = new[] { AdapterAuto, "0.625m", "1.25m", "1.875m", "2.5m" },
            scene = UI_Scene.Editor,
            affectSymCounterparts = UI_Scene.Editor)]
        public string adapterSizeMode = AdapterAuto;

        // ------------------------------------------------------------------
        // Persisted internal state
        // ------------------------------------------------------------------

        [KSPField(isPersistant = true)]
        public bool isOpen = false;

        [KSPField(isPersistant = true)]
        public float normalizedTime = 0f;

        [KSPField(isPersistant = true)]
        public string resolvedAdapterSize = "";

        // ------------------------------------------------------------------
        // IScalarModule events & properties
        // ------------------------------------------------------------------

        private readonly EventData<float, float> _onMoving = new EventData<float, float>("OnMoving");
        private readonly EventData<float> _onStop = new EventData<float>("OnStop");

        public string ScalarModuleID
        {
            get { return string.IsNullOrEmpty(moduleID) ? "OOPSHingedFairing" : moduleID; }
        }

        public float GetScalar
        {
            get { return Mathf.Clamp01(normalizedTime); }
        }

        public bool CanMove
        {
            get { return true; }
        }

        public EventData<float, float> OnMoving
        {
            get { return _onMoving; }
        }

        public EventData<float> OnStop
        {
            get { return _onStop; }
        }

        public bool IsMoving()
        {
            return _isMoving;
        }

        public void SetScalar(float t)
        {
            try
            {
                float clamped = Mathf.Clamp01(t);
                if (clamped <= NormEpsilon)
                {
                    SetOpen(false, syncSymmetry: false);
                }
                else
                {
                    openAngleDeg = Mathf.Clamp(clamped * MaxClipAngleDeg, MinOpenAngleDeg, MaxOpenAngleDeg);
                    SetOpen(true, syncSymmetry: false);
                }
            }
            catch (Exception ex)
            {
                LogErrorOnce("SetScalar", ex);
            }
        }

        public void SetUIRead(bool state)
        {
            _uiReadEnabled = state;
            UpdateTelemetryAndEvents(GetTargetNorm());
        }

        public void SetUIWrite(bool state)
        {
            _uiWriteEnabled = state;
            UpdateTelemetryAndEvents(GetTargetNorm());
        }

        // ------------------------------------------------------------------
        // Runtime caches
        // ------------------------------------------------------------------

        private readonly List<Animation> _animators = new List<Animation>(2);
        private readonly List<PetalShellEntry> _petalShells = new List<PetalShellEntry>(20);
        private readonly List<DeckSizeEntry> _trussDecks = new List<DeckSizeEntry>(6);
        private readonly List<DeckSizeEntry> _railDecks = new List<DeckSizeEntry>(6);
        private readonly List<AdapterOption> _adapterOptions = new List<AdapterOption>(6);
        private readonly Dictionary<string, List<CargoSphereSpec>> _heightCargoMap =
            new Dictionary<string, List<CargoSphereSpec>>(StringComparer.OrdinalIgnoreCase);

        private bool _isMoving = false;
        private bool _needsInitialSample = true;
        private bool _uiReadEnabled = true;
        private bool _uiWriteEnabled = true;
        private bool _subscribedEditorEvents = false;
        private bool _errorLogged = false;

        private string _lastEditorViewMode = null;
        private string _lastAdapterSizeMode = null;
        private string _lastAppliedAdapterTag = null;
        private string _lastActiveHeightTag = null;
        private int _lastStatusAngleInt = -1;
        private int _lastStatusStateCode = -1;

        // ------------------------------------------------------------------
        // KSP Lifecycle
        // ------------------------------------------------------------------

        public override void OnStart(StartState state)
        {
            base.OnStart(state);

            try
            {
                SanitizeConfigAndFields();
                ParseSupportedAdapterSizes();
                ParseHeightCargoSpecs();
                ConfigureAdapterSizeUI();
                HookFieldCallbacks();

                CacheAnimators();
                CachePetalShells();
                CacheDeckTransforms();

                normalizedTime = Mathf.Clamp01(normalizedTime);
                _isMoving = false;
                SampleAnimation(normalizedTime);
                UpdateTelemetryAndEvents(GetTargetNorm());

                if (HighLogic.LoadedSceneIsFlight)
                {
                    ForceAllPetalRenderersEnabled();
                    ApplyPersistedFlightAdapterSize();
                }
                else if (HighLogic.LoadedSceneIsEditor)
                {
                    ApplyEditorView(force: true);
                    UpdateAdapterSizeInEditor(force: true);
                    SubscribeEditorEvents();
                }

                CheckAndApplyActiveHeight(force: true, refreshDragCubes: false);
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
                if (_petalShells.Count == 0)
                    CachePetalShells();
                if (_trussDecks.Count == 0 && _railDecks.Count == 0)
                    CacheDeckTransforms();

                SampleAnimation(normalizedTime);
                UpdateTelemetryAndEvents(GetTargetNorm());

                if (HighLogic.LoadedSceneIsFlight)
                {
                    ForceAllPetalRenderersEnabled();
                    ApplyPersistedFlightAdapterSize();
                    CheckAndApplyActiveHeight(force: true, refreshDragCubes: true);
                }
                else if (HighLogic.LoadedSceneIsEditor)
                {
                    CheckAndApplyActiveHeight(force: true, refreshDragCubes: false);
                    ApplyEditorView(force: true);
                    UpdateAdapterSizeInEditor(force: true);
                }
            }
            catch (Exception ex)
            {
                LogErrorOnce("OnStartFinished", ex);
            }
        }

        private void OnDestroy()
        {
            UnsubscribeEditorEvents();
        }

        public override string GetModuleDisplayName()
        {
            return "Reusable Hinged Fairing";
        }

        public override string GetInfo()
        {
            ParseSupportedAdapterSizes();
            string sizesText = BuildSupportedSizesSummary();
            return string.Format(
                CultureInfo.InvariantCulture,
                "Articulated {0}-Petal Reusable Fairing\nOpen Angle: {1:F0}° – {2:F0}° (PAW & kRPC)\nDeploy Speed: {3:F0}°/s\nAuto-Sizing Deck: {4}\nShields enclosed payload when closed",
                Mathf.Max(2, petalCount),
                MinOpenAngleDeg,
                MaxOpenAngleDeg,
                Mathf.Max(1f, deploySpeed),
                sizesText);
        }

        private void Update()
        {
            if (!HighLogic.LoadedSceneIsEditor)
                return;

            try
            {
                StepAnimation(Time.deltaTime);

                if (!string.Equals(editorViewMode, _lastEditorViewMode, StringComparison.Ordinal))
                    ApplyEditorView(force: false);

                if (!string.Equals(adapterSizeMode, _lastAdapterSizeMode, StringComparison.Ordinal))
                    UpdateAdapterSizeInEditor(force: false);

                CheckAndApplyActiveHeight(force: false, refreshDragCubes: true);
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
                    if (_petalShells.Count == 0)
                        CachePetalShells();

                    ForceAllPetalRenderersEnabled();
                    SampleAnimation(normalizedTime);
                    CheckAndApplyActiveHeight(force: false, refreshDragCubes: true);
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
            guiName = "Open Fairing")]
        public void OpenFairing()
        {
            try
            {
                SetOpen(true, syncSymmetry: HighLogic.LoadedSceneIsEditor);
            }
            catch (Exception ex)
            {
                LogErrorOnce("OpenFairing", ex);
            }
        }

        [KSPEvent(
            guiActive = true,
            guiActiveEditor = true,
            guiActiveUnfocused = true,
            unfocusedRange = 8f,
            guiName = "Close Fairing")]
        public void CloseFairing()
        {
            try
            {
                SetOpen(false, syncSymmetry: HighLogic.LoadedSceneIsEditor);
            }
            catch (Exception ex)
            {
                LogErrorOnce("CloseFairing", ex);
            }
        }

        [KSPAction("Toggle Fairing", KSPActionGroup.None)]
        public void ToggleFairingAction(KSPActionParam param)
        {
            try
            {
                if (param != null)
                {
                    if (param.type == KSPActionType.Activate)
                    {
                        SetOpen(true, syncSymmetry: false);
                        return;
                    }
                    if (param.type == KSPActionType.Deactivate)
                    {
                        SetOpen(false, syncSymmetry: false);
                        return;
                    }
                }

                SetOpen(!isOpen, syncSymmetry: false);
            }
            catch (Exception ex)
            {
                LogErrorOnce("ToggleFairingAction", ex);
            }
        }

        [KSPAction("Open Fairing", KSPActionGroup.None)]
        public void OpenFairingAction(KSPActionParam param)
        {
            try
            {
                SetOpen(true, syncSymmetry: false);
            }
            catch (Exception ex)
            {
                LogErrorOnce("OpenFairingAction", ex);
            }
        }

        [KSPAction("Close Fairing", KSPActionGroup.None)]
        public void CloseFairingAction(KSPActionParam param)
        {
            try
            {
                SetOpen(false, syncSymmetry: false);
            }
            catch (Exception ex)
            {
                LogErrorOnce("CloseFairingAction", ex);
            }
        }

        // ------------------------------------------------------------------
        // Core Fairing Motion & IScalarModule State Machine
        // ------------------------------------------------------------------

        private void SetOpen(bool open, bool syncSymmetry)
        {
            isOpen = open;
            float targetNorm = GetTargetNorm();

            if (!_isMoving && Mathf.Abs(normalizedTime - targetNorm) > NormEpsilon)
            {
                _isMoving = true;
                _onMoving.Fire(normalizedTime, targetNorm);
            }

            UpdateTelemetryAndEvents(targetNorm);

            if (syncSymmetry && part != null && part.symmetryCounterparts != null)
            {
                for (int i = 0; i < part.symmetryCounterparts.Count; i++)
                {
                    Part symPart = part.symmetryCounterparts[i];
                    if (symPart == null)
                        continue;

                    ModuleOOPSHingedFairing symMod = symPart.FindModuleImplementing<ModuleOOPSHingedFairing>();
                    if (symMod != null && symMod != this)
                        symMod.SetOpen(open, syncSymmetry: false);
                }
            }
        }

        private void StepAnimation(float dt)
        {
            SanitizeConfigAndFields();

            float targetNorm = GetTargetNorm();
            float diff = Mathf.Abs(normalizedTime - targetNorm);

            if (diff > NormEpsilon)
            {
                if (!_isMoving)
                {
                    _isMoving = true;
                    _onMoving.Fire(normalizedTime, targetNorm);
                }

                float clampedDt = Mathf.Max(0f, dt);
                float maxStep = clampedDt * (Mathf.Max(1f, deploySpeed) / MaxClipAngleDeg);
                normalizedTime = Mathf.MoveTowards(normalizedTime, targetNorm, maxStep);

                if (_animators.Count == 0)
                    CacheAnimators();

                SampleAnimation(normalizedTime);
                _needsInitialSample = false;

                if (Mathf.Abs(normalizedTime - targetNorm) <= NormEpsilon)
                {
                    normalizedTime = targetNorm;
                    SampleAnimation(normalizedTime);
                    FinishMovement();
                }
            }
            else
            {
                if (diff > 1e-6f || _needsInitialSample)
                {
                    normalizedTime = targetNorm;
                    if (_animators.Count == 0)
                        CacheAnimators();
                    SampleAnimation(normalizedTime);
                    _needsInitialSample = false;
                }

                if (_isMoving)
                    FinishMovement();
            }

            UpdateTelemetryAndEvents(targetNorm);
        }

        private void FinishMovement()
        {
            _isMoving = false;
            _onStop.Fire(normalizedTime);

            if (HighLogic.LoadedSceneIsFlight && part != null)
            {
                part.ScheduleSetCollisionIgnores();
                RefreshDragCubes();
            }
        }

        private float GetTargetNorm()
        {
            return isOpen ? Mathf.Clamp01(openAngleDeg / MaxClipAngleDeg) : 0f;
        }

        private void UpdateTelemetryAndEvents(float targetNorm)
        {
            bool atTarget = Mathf.Abs(normalizedTime - targetNorm) <= NormEpsilon;
            int stateCode;
            int angleInt = Mathf.RoundToInt(normalizedTime * MaxClipAngleDeg);

            if (!isOpen)
            {
                if (atTarget)
                {
                    normalizedTime = 0f;
                    stateCode = 0; // Closed
                }
                else
                {
                    stateCode = 3; // Closing
                }
            }
            else
            {
                if (atTarget)
                {
                    normalizedTime = targetNorm;
                    angleInt = Mathf.RoundToInt(targetNorm * MaxClipAngleDeg);
                    stateCode = 2; // Open (X°)
                }
                else if (normalizedTime < targetNorm)
                {
                    stateCode = 1; // Opening
                }
                else
                {
                    stateCode = 3; // Closing toward smaller openAngleDeg
                }
            }

            if (stateCode != _lastStatusStateCode || (stateCode == 2 && angleInt != _lastStatusAngleInt))
            {
                _lastStatusStateCode = stateCode;
                _lastStatusAngleInt = angleInt;

                switch (stateCode)
                {
                    case 0:
                        fairingStatus = "Closed";
                        break;
                    case 1:
                        fairingStatus = "Opening";
                        break;
                    case 2:
                        fairingStatus = string.Format(CultureInfo.InvariantCulture, "Open ({0}°)", angleInt);
                        break;
                    default:
                        fairingStatus = "Closing";
                        break;
                }
            }

            BaseEvent openEvt = Events["OpenFairing"];
            if (openEvt != null)
                openEvt.active = _uiWriteEnabled && !isOpen;

            BaseEvent closeEvt = Events["CloseFairing"];
            if (closeEvt != null)
                closeEvt.active = _uiWriteEnabled && isOpen;

            BaseField statusField = Fields["fairingStatus"];
            if (statusField != null)
            {
                statusField.guiActive = _uiReadEnabled;
                statusField.guiActiveEditor = _uiReadEnabled;
            }

            BaseField angleField = Fields["openAngleDeg"];
            if (angleField != null)
            {
                angleField.guiActive = _uiWriteEnabled;
                angleField.guiActiveEditor = _uiWriteEnabled;
            }
        }

        private void SanitizeConfigAndFields()
        {
            if (deploySpeed <= 0.1f)
                deploySpeed = 18f;
            if (petalCount < 2)
                petalCount = 2;

            openAngleDeg = Mathf.Clamp(openAngleDeg, MinOpenAngleDeg, MaxOpenAngleDeg);
            normalizedTime = Mathf.Clamp01(normalizedTime);

            if (string.IsNullOrEmpty(editorViewMode))
                editorViewMode = ViewSolid;
            if (string.IsNullOrEmpty(adapterSizeMode))
                adapterSizeMode = AdapterAuto;
        }

        // ------------------------------------------------------------------
        // VAB-Only Editor Cutaway View (PetalShell_P{k}_*)
        // ------------------------------------------------------------------

        private void CachePetalShells()
        {
            _petalShells.Clear();

            if (part == null)
                return;

            Transform searchRoot = GetModelSearchRoot();
            Transform[] allTransforms = searchRoot.GetComponentsInChildren<Transform>(true);
            if (allTransforms == null)
                return;

            for (int i = 0; i < allTransforms.Length; i++)
            {
                Transform t = allTransforms[i];
                if (t == null || !IsOwnedByThisPart(t))
                    continue;

                int petalIndex;
                string heightTag;
                if (!TryParsePetalShellName(t.name, out petalIndex, out heightTag))
                    continue;

                Renderer[] rawRenderers = t.GetComponentsInChildren<Renderer>(true);
                List<Renderer> owned = new List<Renderer>(rawRenderers != null ? rawRenderers.Length : 0);
                if (rawRenderers != null)
                {
                    for (int r = 0; r < rawRenderers.Length; r++)
                    {
                        Renderer rend = rawRenderers[r];
                        if (rend != null && IsOwnedByThisPart(rend.transform))
                            owned.Add(rend);
                    }
                }

                _petalShells.Add(new PetalShellEntry
                {
                    PetalIndex = petalIndex,
                    HeightTag = heightTag,
                    Root = t,
                    Renderers = owned.ToArray()
                });
            }
        }

        private void ApplyEditorView(bool force)
        {
            if (!HighLogic.LoadedSceneIsEditor)
            {
                ForceAllPetalRenderersEnabled();
                return;
            }

            if (!force && string.Equals(editorViewMode, _lastEditorViewMode, StringComparison.Ordinal))
                return;

            if (_petalShells.Count == 0)
                CachePetalShells();

            string mode = editorViewMode ?? ViewSolid;
            _lastEditorViewMode = mode;

            for (int i = 0; i < _petalShells.Count; i++)
            {
                PetalShellEntry entry = _petalShells[i];
                bool show;

                if (string.Equals(mode, ViewHidden, StringComparison.Ordinal))
                {
                    show = false;
                }
                else if (string.Equals(mode, ViewHalfCutaway, StringComparison.Ordinal))
                {
                    // N=2 or 3 hides P0; N=4 hides P0 and P1.
                    show = petalCount >= 4 ? (entry.PetalIndex >= 2) : (entry.PetalIndex >= 1);
                }
                else
                {
                    show = true;
                }

                SetRenderersEnabled(entry.Renderers, show);
            }
        }

        private void ForceAllPetalRenderersEnabled()
        {
            if (_petalShells.Count == 0)
                CachePetalShells();

            for (int i = 0; i < _petalShells.Count; i++)
                SetRenderersEnabled(_petalShells[i].Renderers, true);
        }

        private static void SetRenderersEnabled(Renderer[] renderers, bool enabled)
        {
            if (renderers == null)
                return;

            for (int i = 0; i < renderers.Length; i++)
            {
                Renderer r = renderers[i];
                if (r != null && r.enabled != enabled)
                    r.enabled = enabled;
            }
        }

        private static bool TryParsePetalShellName(string name, out int petalIndex, out string heightTag)
        {
            petalIndex = -1;
            heightTag = string.Empty;

            const string prefix = "PetalShell_P";
            if (string.IsNullOrEmpty(name) || !name.StartsWith(prefix, StringComparison.Ordinal))
                return false;

            int idx = prefix.Length;
            int digitStart = idx;
            while (idx < name.Length && char.IsDigit(name[idx]))
                idx++;

            if (idx == digitStart)
                return false;

            if (!int.TryParse(name.Substring(digitStart, idx - digitStart), NumberStyles.Integer, CultureInfo.InvariantCulture, out petalIndex))
                return false;

            if (idx == name.Length)
            {
                heightTag = string.Empty;
                return true;
            }

            if (name[idx] != '_')
                return false;

            heightTag = name.Substring(idx + 1);
            return true;
        }

        // ------------------------------------------------------------------
        // Live Auto-Sizing Payload Deck (Deck_Truss_<tag> & Deck_Rail_<tag>)
        // ------------------------------------------------------------------

        private void ParseSupportedAdapterSizes()
        {
            _adapterOptions.Clear();

            string raw = string.IsNullOrEmpty(supportedAdapterSizes) ? "0625,125,1875,250" : supportedAdapterSizes;
            string[] tokens = raw.Split(new[] { ',', ';', ' ', '\t' }, StringSplitOptions.RemoveEmptyEntries);

            for (int i = 0; i < tokens.Length; i++)
            {
                string tag = tokens[i].Trim();
                if (string.IsNullOrEmpty(tag))
                    continue;

                float diameter;
                string label;
                if (!TryResolveTagInfo(tag, out diameter, out label))
                    continue;

                bool duplicate = false;
                for (int j = 0; j < _adapterOptions.Count; j++)
                {
                    if (string.Equals(_adapterOptions[j].Tag, tag, StringComparison.OrdinalIgnoreCase))
                    {
                        duplicate = true;
                        break;
                    }
                }
                if (duplicate)
                    continue;

                _adapterOptions.Add(new AdapterOption
                {
                    Tag = tag,
                    DisplayLabel = label,
                    DiameterMeters = diameter
                });
            }

            if (_adapterOptions.Count == 0)
            {
                _adapterOptions.Add(new AdapterOption
                {
                    Tag = "1875",
                    DisplayLabel = "1.875m",
                    DiameterMeters = 1.875f
                });
            }

            if (string.IsNullOrEmpty(defaultAdapterSize) || FindAdapterOptionByTagOrLabel(defaultAdapterSize) < 0)
                defaultAdapterSize = _adapterOptions[0].Tag;
        }

        private void ConfigureAdapterSizeUI()
        {
            BaseField field = Fields["adapterSizeMode"];
            if (field == null)
                return;

            string[] choices = new string[_adapterOptions.Count + 1];
            choices[0] = AdapterAuto;
            for (int i = 0; i < _adapterOptions.Count; i++)
                choices[i + 1] = _adapterOptions[i].DisplayLabel;

            UI_ChooseOption editorChoice = field.uiControlEditor as UI_ChooseOption;
            if (editorChoice != null)
            {
                editorChoice.options = choices;
                editorChoice.display = choices;
            }

            // Normalize persisted adapterSizeMode (handles both tag "125" and display "1.25m").
            if (!string.Equals(adapterSizeMode, AdapterAuto, StringComparison.OrdinalIgnoreCase))
            {
                int idx = FindAdapterOptionByTagOrLabel(adapterSizeMode);
                adapterSizeMode = idx >= 0 ? _adapterOptions[idx].DisplayLabel : AdapterAuto;
            }
            else
            {
                adapterSizeMode = AdapterAuto;
            }
        }

        private void CacheDeckTransforms()
        {
            _trussDecks.Clear();
            _railDecks.Clear();

            if (part == null)
                return;

            Transform modelRoot = GetModelSearchRoot();
            Transform trussRoot = FindOwnedTransformByName(modelRoot, "Deck_Truss_Root") ?? modelRoot;
            Transform railRoot = FindOwnedTransformByName(modelRoot, "Deck_Rail_Root") ?? modelRoot;

            CollectDeckChildren(trussRoot, "Deck_Truss_", "Deck_Truss_Root", _trussDecks);
            CollectDeckChildren(railRoot, "Deck_Rail_", "Deck_Rail_Root", _railDecks);
        }

        private void CollectDeckChildren(Transform searchRoot, string prefix, string rootNameToSkip, List<DeckSizeEntry> dest)
        {
            if (searchRoot == null)
                return;

            Transform[] transforms = searchRoot.GetComponentsInChildren<Transform>(true);
            if (transforms == null)
                return;

            for (int i = 0; i < transforms.Length; i++)
            {
                Transform t = transforms[i];
                if (t == null || !IsOwnedByThisPart(t))
                    continue;

                if (string.Equals(t.name, rootNameToSkip, StringComparison.Ordinal))
                    continue;

                if (!t.name.StartsWith(prefix, StringComparison.Ordinal))
                    continue;

                string tag = t.name.Substring(prefix.Length);
                if (string.IsNullOrEmpty(tag))
                    continue;

                dest.Add(new DeckSizeEntry
                {
                    SizeTag = tag,
                    Transform = t
                });
            }
        }

        private void UpdateAdapterSizeInEditor(bool force)
        {
            if (!HighLogic.LoadedSceneIsEditor)
                return;

            _lastAdapterSizeMode = adapterSizeMode;

            string targetTag;
            if (string.IsNullOrEmpty(adapterSizeMode) ||
                string.Equals(adapterSizeMode, AdapterAuto, StringComparison.OrdinalIgnoreCase))
            {
                targetTag = DetectAutoAdapterTag();
            }
            else
            {
                int idx = FindAdapterOptionByTagOrLabel(adapterSizeMode);
                targetTag = idx >= 0 ? _adapterOptions[idx].Tag : defaultAdapterSize;
            }

            resolvedAdapterSize = targetTag;
            ApplyDeckSizeTag(targetTag, force);
        }

        private void ApplyPersistedFlightAdapterSize()
        {
            string targetTag = resolvedAdapterSize;

            if (string.IsNullOrEmpty(targetTag) || FindAdapterOptionByTagOrLabel(targetTag) < 0)
            {
                if (!string.IsNullOrEmpty(adapterSizeMode) &&
                    !string.Equals(adapterSizeMode, AdapterAuto, StringComparison.OrdinalIgnoreCase))
                {
                    int idx = FindAdapterOptionByTagOrLabel(adapterSizeMode);
                    targetTag = idx >= 0 ? _adapterOptions[idx].Tag : defaultAdapterSize;
                }
                else
                {
                    targetTag = DetectAutoAdapterTag();
                }

                resolvedAdapterSize = targetTag;
            }

            ApplyDeckSizeTag(targetTag, force: true);
        }

        private void ApplyDeckSizeTag(string sizeTag, bool force)
        {
            if (string.IsNullOrEmpty(sizeTag))
                return;

            if (!force && string.Equals(sizeTag, _lastAppliedAdapterTag, StringComparison.OrdinalIgnoreCase))
                return;

            if (_trussDecks.Count == 0 && _railDecks.Count == 0)
                CacheDeckTransforms();

            _lastAppliedAdapterTag = sizeTag;

            // Only toggle child Deck_Truss_<tag> / Deck_Rail_<tag> transforms;
            // B9PartSwitch remains solely in charge of Deck_Truss_Root / Deck_Flat_Root / Deck_Rail_Root.
            SetActiveDeckVariant(_trussDecks, sizeTag);
            SetActiveDeckVariant(_railDecks, sizeTag);
        }

        private static void SetActiveDeckVariant(List<DeckSizeEntry> entries, string targetTag)
        {
            for (int i = 0; i < entries.Count; i++)
            {
                DeckSizeEntry entry = entries[i];
                if (entry.Transform == null)
                    continue;

                bool shouldBeActive = string.Equals(entry.SizeTag, targetTag, StringComparison.OrdinalIgnoreCase);
                if (entry.Transform.gameObject.activeSelf != shouldBeActive)
                    entry.Transform.gameObject.SetActive(shouldBeActive);
            }
        }

        private string DetectAutoAdapterTag()
        {
            if (part == null)
                return defaultAdapterSize;

            AttachNode innerNode = FindInnerAttachNode();
            if (innerNode == null || innerNode.attachedPart == null)
                return defaultAdapterSize;

            Part payload = innerNode.attachedPart;
            float detectedDiameter = DetectPartDiameterMeters(payload, innerNode);
            if (detectedDiameter <= 0f)
                return defaultAdapterSize;

            return FindClosestSupportedTag(detectedDiameter);
        }

        private AttachNode FindInnerAttachNode()
        {
            if (part == null || string.IsNullOrEmpty(innerNodeId))
                return null;

            AttachNode node = part.FindAttachNode(innerNodeId);
            if (node != null)
                return node;

            const string stackPrefix = "node_stack_";
            if (innerNodeId.StartsWith(stackPrefix, StringComparison.OrdinalIgnoreCase))
                return part.FindAttachNode(innerNodeId.Substring(stackPrefix.Length));

            return null;
        }

        private float DetectPartDiameterMeters(Part payload, AttachNode innerNode)
        {
            float nodeFallbackDiameter = -1f;
            AttachNode opposing = innerNode != null ? innerNode.FindOpposingNode() : null;
            if (opposing != null)
                nodeFallbackDiameter = NodeSizeToDiameter(opposing.size);
            else if (innerNode != null)
                nodeFallbackDiameter = NodeSizeToDiameter(innerNode.size);

            if (payload != null && payload.partInfo != null && !string.IsNullOrEmpty(payload.partInfo.bulkheadProfiles))
            {
                string[] profiles = payload.partInfo.bulkheadProfiles.Split(
                    new[] { ',', ';', ' ', '\t' },
                    StringSplitOptions.RemoveEmptyEntries);

                float bestDiameter = -1f;
                float bestDiffToNode = float.MaxValue;
                int matchCount = 0;

                for (int i = 0; i < profiles.Length; i++)
                {
                    float d;
                    if (!TryParseBulkheadProfileDiameter(profiles[i], out d))
                        continue;

                    matchCount++;
                    if (nodeFallbackDiameter > 0f)
                    {
                        float diff = Mathf.Abs(d - nodeFallbackDiameter);
                        if (diff < bestDiffToNode)
                        {
                            bestDiffToNode = diff;
                            bestDiameter = d;
                        }
                    }
                    else if (d > bestDiameter)
                    {
                        bestDiameter = d;
                    }
                }

                if (matchCount > 0 && bestDiameter > 0f)
                    return bestDiameter;
            }

            return nodeFallbackDiameter;
        }

        private string FindClosestSupportedTag(float diameterMeters)
        {
            if (_adapterOptions.Count == 0)
                return defaultAdapterSize;

            string bestTag = _adapterOptions[0].Tag;
            float bestDiff = Mathf.Abs(_adapterOptions[0].DiameterMeters - diameterMeters);
            float bestDiameter = _adapterOptions[0].DiameterMeters;

            for (int i = 1; i < _adapterOptions.Count; i++)
            {
                AdapterOption opt = _adapterOptions[i];
                float diff = Mathf.Abs(opt.DiameterMeters - diameterMeters);
                // Break ties toward the slightly wider adapter ring so payloads never overhang.
                if (diff < bestDiff - 1e-4f || (Mathf.Abs(diff - bestDiff) <= 1e-4f && opt.DiameterMeters > bestDiameter))
                {
                    bestDiff = diff;
                    bestDiameter = opt.DiameterMeters;
                    bestTag = opt.Tag;
                }
            }

            return bestTag;
        }

        private int FindAdapterOptionByTagOrLabel(string value)
        {
            if (string.IsNullOrEmpty(value))
                return -1;

            string trimmed = value.Trim();
            for (int i = 0; i < _adapterOptions.Count; i++)
            {
                if (string.Equals(_adapterOptions[i].Tag, trimmed, StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(_adapterOptions[i].DisplayLabel, trimmed, StringComparison.OrdinalIgnoreCase))
                {
                    return i;
                }
            }
            return -1;
        }

        private string BuildSupportedSizesSummary()
        {
            if (_adapterOptions.Count == 0)
                return "None";

            string[] labels = new string[_adapterOptions.Count];
            for (int i = 0; i < _adapterOptions.Count; i++)
                labels[i] = _adapterOptions[i].DisplayLabel;

            return string.Join(", ", labels);
        }

        private static bool TryResolveTagInfo(string tag, out float diameterMeters, out string displayLabel)
        {
            switch (tag.ToLowerInvariant())
            {
                case "0625":
                    diameterMeters = 0.625f;
                    displayLabel = "0.625m";
                    return true;
                case "125":
                    diameterMeters = 1.25f;
                    displayLabel = "1.25m";
                    return true;
                case "1875":
                    diameterMeters = 1.875f;
                    displayLabel = "1.875m";
                    return true;
                case "250":
                case "25":
                    diameterMeters = 2.50f;
                    displayLabel = "2.5m";
                    return true;
                case "375":
                    diameterMeters = 3.75f;
                    displayLabel = "3.75m";
                    return true;
                case "500":
                case "5":
                    diameterMeters = 5.00f;
                    displayLabel = "5.0m";
                    return true;
                case "750":
                case "75":
                    diameterMeters = 7.50f;
                    displayLabel = "7.5m";
                    return true;
                default:
                    // Generic fallback for numeric millimetre tags (e.g. "3125" -> 3.125m).
                    int rawInt;
                    if (int.TryParse(tag, NumberStyles.Integer, CultureInfo.InvariantCulture, out rawInt) && rawInt > 0)
                    {
                        float d = rawInt >= 1000 ? rawInt / 1000f : rawInt / 100f;
                        diameterMeters = d;
                        displayLabel = d.ToString("0.###", CultureInfo.InvariantCulture) + "m";
                        return true;
                    }
                    diameterMeters = 0f;
                    displayLabel = string.Empty;
                    return false;
            }
        }

        private static bool TryParseBulkheadProfileDiameter(string profile, out float diameterMeters)
        {
            string key = profile.Trim().ToLowerInvariant();
            switch (key)
            {
                case "size00":
                    diameterMeters = 0.3125f;
                    return true;
                case "size0":
                    diameterMeters = 0.625f;
                    return true;
                case "size0p5":
                    diameterMeters = 0.9375f;
                    return true;
                case "size1":
                case "mk1":
                    diameterMeters = 1.25f;
                    return true;
                case "size1p2":
                    diameterMeters = 1.50f;
                    return true;
                case "size1p5":
                    diameterMeters = 1.875f;
                    return true;
                case "size1p8":
                    diameterMeters = 2.25f;
                    return true;
                case "size2":
                case "mk2":
                    diameterMeters = 2.50f;
                    return true;
                case "size2p5":
                    diameterMeters = 3.125f;
                    return true;
                case "size3":
                case "mk3":
                    diameterMeters = 3.75f;
                    return true;
                case "size3p5":
                    diameterMeters = 4.375f;
                    return true;
                case "size4":
                    diameterMeters = 5.00f;
                    return true;
                case "size4p5":
                    diameterMeters = 5.625f;
                    return true;
                case "size5":
                    diameterMeters = 6.25f;
                    return true;
                case "size6":
                    diameterMeters = 7.50f;
                    return true;
                default:
                    diameterMeters = 0f;
                    return false;
            }
        }

        private static float NodeSizeToDiameter(int nodeSize)
        {
            switch (nodeSize)
            {
                case 0: return 0.625f;
                case 1: return 1.25f;
                case 2: return 2.50f;
                case 3: return 3.75f;
                case 4: return 5.00f;
                default: return nodeSize > 4 ? nodeSize * 1.25f : 0.625f;
            }
        }

        // ------------------------------------------------------------------
        // Dynamic ModuleCargoBay Shielding & DragCube Refresh on FairingHeight
        // ------------------------------------------------------------------

        private void ParseHeightCargoSpecs()
        {
            _heightCargoMap.Clear();

            if (string.IsNullOrEmpty(heightCargoSpecs))
                return;

            string[] entries = heightCargoSpecs.Split(new[] { ';' }, StringSplitOptions.RemoveEmptyEntries);
            for (int i = 0; i < entries.Length; i++)
            {
                string entry = entries[i].Trim();
                int colon = entry.IndexOf(':');
                if (colon <= 0 || colon >= entry.Length - 1)
                    continue;

                string heightTag = entry.Substring(0, colon).Trim();
                string payload = entry.Substring(colon + 1);
                string[] nums = payload.Split(new[] { ',', '|', ' ', '\t' }, StringSplitOptions.RemoveEmptyEntries);

                if (nums.Length < 2)
                    continue;

                List<CargoSphereSpec> spheres = new List<CargoSphereSpec>(nums.Length / 2);
                for (int n = 0; n + 1 < nums.Length; n += 2)
                {
                    float cy;
                    float rad;
                    if (float.TryParse(nums[n], NumberStyles.Float, CultureInfo.InvariantCulture, out cy) &&
                        float.TryParse(nums[n + 1], NumberStyles.Float, CultureInfo.InvariantCulture, out rad))
                    {
                        spheres.Add(new CargoSphereSpec
                        {
                            CenterY = cy,
                            Radius = Mathf.Max(0f, rad)
                        });
                    }
                }

                if (spheres.Count > 0)
                    _heightCargoMap[heightTag] = spheres;
            }
        }

        private string DetectActiveHeightTag()
        {
            if (_petalShells.Count == 0)
                CachePetalShells();

            string fallback = null;
            for (int i = 0; i < _petalShells.Count; i++)
            {
                PetalShellEntry entry = _petalShells[i];
                if (entry.Root == null || string.IsNullOrEmpty(entry.HeightTag))
                    continue;

                if (!entry.Root.gameObject.activeSelf)
                    continue;

                if (entry.PetalIndex == 0)
                    return entry.HeightTag;

                if (fallback == null)
                    fallback = entry.HeightTag;
            }

            return fallback;
        }

        private void CheckAndApplyActiveHeight(bool force, bool refreshDragCubes)
        {
            string activeHeight = DetectActiveHeightTag();
            if (string.IsNullOrEmpty(activeHeight))
                return;

            bool changed = !string.Equals(activeHeight, _lastActiveHeightTag, StringComparison.OrdinalIgnoreCase);
            if (!force && !changed)
                return;

            _lastActiveHeightTag = activeHeight;

            // Ensure newly activated petal meshes immediately obey Editor View cutaway (or solid in Flight).
            if (HighLogic.LoadedSceneIsEditor)
                ApplyEditorView(force: true);
            else if (HighLogic.LoadedSceneIsFlight)
                ForceAllPetalRenderersEnabled();

            ApplyCargoBaySpecsForHeight(activeHeight);

            if (refreshDragCubes)
                RefreshDragCubes();
        }

        private void ApplyCargoBaySpecsForHeight(string heightTag)
        {
            if (part == null)
                return;

            List<CargoSphereSpec> spheres;
            if (!_heightCargoMap.TryGetValue(heightTag, out spheres) || spheres == null || spheres.Count == 0)
                return;

            List<ModuleCargoBay> bays = part.FindModulesImplementing<ModuleCargoBay>();
            if (bays == null || bays.Count == 0)
                return;

            for (int i = 0; i < bays.Count; i++)
            {
                ModuleCargoBay bay = bays[i];
                if (bay == null)
                    continue;

                CargoSphereSpec spec = i < spheres.Count ? spheres[i] : spheres[spheres.Count - 1];
                bay.SetLookupCenter(new Vector3(0f, spec.CenterY, 0f));
                bay.SetLookupRadius(spec.Radius);

                RefreshCargoBayEnclosedParts(bay);
            }
        }

        private void RefreshCargoBayEnclosedParts(ModuleCargoBay bay)
        {
            if (bay == null || !bay.gameObject.activeInHierarchy)
                return;

            if (HighLogic.LoadedScene == GameScenes.LOADING)
                return;

            try
            {
                if (HighLogic.LoadedSceneIsFlight)
                {
                    if (CargoColliderResetMethod != null)
                    {
                        bool enableShield = !isOpen && !_isMoving && normalizedTime <= NormEpsilon;
                        CargoColliderResetMethod.Invoke(bay, new object[] { enableShield });
                        return;
                    }

                    if (CargoEnableShieldedVolumeMethod != null)
                    {
                        CargoEnableShieldedVolumeMethod.Invoke(bay, null);
                        return;
                    }
                }
                else if (HighLogic.LoadedSceneIsEditor)
                {
                    if (CargoScheduleColliderResetMethod != null)
                    {
                        CargoScheduleColliderResetMethod.Invoke(bay, null);
                        return;
                    }
                }
            }
            catch (Exception ex)
            {
                LogErrorOnce("RefreshCargoBayEnclosedParts", ex);
            }

            // Fallback through public IScalarModule contract if KSP internals ever change.
            if (!isOpen && !_isMoving)
                _onStop.Fire(GetScalar);
        }

        private void RefreshDragCubes()
        {
            if (part == null || part.DragCubes == null)
                return;

            if (HighLogic.LoadedScene == GameScenes.LOADING)
                return;

            bool canRenderProcedural = DragCubeSystem.Instance != null;
            if (HighLogic.LoadedSceneIsEditor)
            {
                // Avoid rendering procedural drag cubes for unattached cursor ghost parts.
                if (part.parent == null && (EditorLogic.RootPart == null || EditorLogic.RootPart != part))
                    canRenderProcedural = false;
            }

            if (canRenderProcedural)
            {
                bool restoreEditorCutaway = HighLogic.LoadedSceneIsEditor &&
                    !string.Equals(editorViewMode, ViewSolid, StringComparison.Ordinal);

                try
                {
                    if (restoreEditorCutaway)
                        ForceAllPetalRenderersEnabled();

                    DragCube cube = DragCubeSystem.Instance.RenderProceduralDragCube(part);
                    if (cube != null)
                    {
                        part.DragCubes.ClearCubes();
                        part.DragCubes.Cubes.Add(cube);
                        part.DragCubes.ResetCubeWeights();
                    }
                }
                catch (Exception ex)
                {
                    LogErrorOnce("RefreshDragCubes", ex);
                }
                finally
                {
                    if (restoreEditorCutaway)
                        ApplyEditorView(force: true);
                }
            }

            part.DragCubes.ForceUpdate(true, true, false);
        }

        // ------------------------------------------------------------------
        // Editor Events & PAW Callbacks
        // ------------------------------------------------------------------

        private void SubscribeEditorEvents()
        {
            if (_subscribedEditorEvents)
                return;

            GameEvents.onEditorShipModified.Add(OnEditorShipModified);
            _subscribedEditorEvents = true;
        }

        private void UnsubscribeEditorEvents()
        {
            if (!_subscribedEditorEvents)
                return;

            GameEvents.onEditorShipModified.Remove(OnEditorShipModified);
            _subscribedEditorEvents = false;
        }

        private void OnEditorShipModified(ShipConstruct ship)
        {
            if (part == null || !HighLogic.LoadedSceneIsEditor)
                return;

            try
            {
                UpdateAdapterSizeInEditor(force: false);
                CheckAndApplyActiveHeight(force: false, refreshDragCubes: true);
                ApplyEditorView(force: false);
            }
            catch (Exception ex)
            {
                LogErrorOnce("OnEditorShipModified", ex);
            }
        }

        private void HookFieldCallbacks()
        {
            BaseField viewField = Fields["editorViewMode"];
            if (viewField != null && viewField.uiControlEditor != null)
            {
                viewField.uiControlEditor.onFieldChanged = OnEditorViewFieldChanged;
                viewField.uiControlEditor.onSymmetryFieldChanged = OnEditorViewFieldChanged;
            }

            BaseField adapterField = Fields["adapterSizeMode"];
            if (adapterField != null && adapterField.uiControlEditor != null)
            {
                adapterField.uiControlEditor.onFieldChanged = OnAdapterSizeFieldChanged;
                adapterField.uiControlEditor.onSymmetryFieldChanged = OnAdapterSizeFieldChanged;
            }
        }

        private void OnEditorViewFieldChanged(BaseField field, object oldValue)
        {
            try
            {
                ApplyEditorView(force: true);
            }
            catch (Exception ex)
            {
                LogErrorOnce("OnEditorViewFieldChanged", ex);
            }
        }

        private void OnAdapterSizeFieldChanged(BaseField field, object oldValue)
        {
            try
            {
                UpdateAdapterSizeInEditor(force: true);
            }
            catch (Exception ex)
            {
                LogErrorOnce("OnAdapterSizeFieldChanged", ex);
            }
        }

        // ------------------------------------------------------------------
        // Unity Legacy Animation Sampling & Transform Helpers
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

            Transform searchRoot = GetModelSearchRoot();
            Animation[] allAnims = searchRoot.GetComponentsInChildren<Animation>(true);
            if (allAnims != null)
            {
                for (int i = 0; i < allAnims.Length; i++)
                {
                    Animation anim = allAnims[i];
                    if (anim == null || !IsOwnedByThisPart(anim.transform))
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

        private Transform GetModelSearchRoot()
        {
            Transform model = part != null ? part.FindModelTransform("model") : null;
            return model != null ? model : part.transform;
        }

        private bool IsOwnedByThisPart(Transform t)
        {
            if (t == null || part == null)
                return false;

            Part owner = t.GetComponentInParent<Part>();
            return owner == null || owner == part;
        }

        private Transform FindOwnedTransformByName(Transform root, string targetName)
        {
            if (root == null || string.IsNullOrEmpty(targetName))
                return null;

            Transform[] transforms = root.GetComponentsInChildren<Transform>(true);
            if (transforms == null)
                return null;

            for (int i = 0; i < transforms.Length; i++)
            {
                Transform t = transforms[i];
                if (t != null && string.Equals(t.name, targetName, StringComparison.Ordinal) && IsOwnedByThisPart(t))
                    return t;
            }

            return null;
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
