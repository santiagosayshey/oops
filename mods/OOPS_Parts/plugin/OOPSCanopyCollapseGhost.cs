using System;
using System.Collections.Generic;
using UnityEngine;

namespace OOPS.Parts
{
    /// <summary>
    /// Visual-only detached canopy that collapses onto the ground after SEMIDEPLOYED/DEPLOYED -> CUT.
    /// No colliders, rigidbodies or aerodynamics. It always lies the canopy down along the local horizontal,
    /// deflates it radially inward, squashes it onto the terrain, fades, and is destroyed within MaxLifetime.
    ///
    /// Hierarchy: this wrapper (local +Y = up, squashed vertically) -> cloned RiserRig (rotated from cut pose to flat).
    /// </summary>
    public class OOPSCanopyCollapseGhost : MonoBehaviour
    {
        private const int GroundLayerMask = (1 << 15) | (1 << 28) | (1 << 19); // Local scenery | terrain | KSC pads
        private const float MaxLifetime = 9.0f;
        private const float DefaultRestDuration = 3.5f;
        private const float FadeDuration = 1.5f;
        private const float FloorClearance = 0.12f;
        private const float DeflatedRadius = 0.33f;  // Final cloth-heap radius as a fraction of full inflation
        private const float GroundSquash = 0.24f;    // Final heap height as a fraction of its width

        private static readonly int ColorId = Shader.PropertyToID("_Color");
        private static readonly int OpacityId = Shader.PropertyToID("_Opacity");

        private readonly List<Material> _clonedMaterials = new List<Material>(4);
        private readonly List<Bone> _bones = new List<Bone>(11);
        private readonly Transform[] _lobes = new Transform[4];
        private readonly Quaternion[] _baseLobeRot = new Quaternion[4];

        private Transform _rig;
        private Transform _skirt;
        private CelestialBody _body;
        private Vector3 _upAxis = Vector3.up;
        private Vector3 _velocity;
        private Quaternion _startRot;
        private Quaternion _flatRot;
        private Vector3 _tiltAxis;
        private float _tiltDeg;
        private float _gravity = 9.81f;
        private float _horizontalDamping = 1.2f;
        private float _restDuration = DefaultRestDuration;
        private float _flopDuration = 1.6f;
        private float _seed;

        private float _age;
        private float _contactAge = -1f;
        private bool _fadeStarted;

        /// <summary>One chain bone and the pose it folds to: slack position, radial (X/Y) and axial (Z) scale.</summary>
        private sealed class Bone
        {
            public Transform T;
            public Vector3 Pos0, Pos1, Scale0, Scale1;
        }

        public static OOPSCanopyCollapseGhost Spawn(
            Transform sourceRiserRig,
            Vessel vessel,
            Vector3 cutAxisWorld,
            Vector3 outwardWorld,
            bool isHorizontalDrag,
            float restDurationSec,
            float seed)
        {
            if (sourceRiserRig == null || vessel == null)
                return null;

            GameObject wrapper = new GameObject("OOPS_CanopyCollapseGhost");
            wrapper.transform.position = sourceRiserRig.position;

            GameObject clone = Instantiate(sourceRiserRig.gameObject);
            clone.name = "RiserRig";
            clone.transform.SetParent(null, worldPositionStays: false);
            clone.transform.position = sourceRiserRig.position;
            clone.transform.rotation = sourceRiserRig.rotation;
            clone.transform.localScale = sourceRiserRig.lossyScale;
            clone.SetActive(true);

            StripComponents<Collider>(clone);
            StripComponents<Animation>(clone);
            StripComponents<Light>(clone);
            Transform[] all = clone.GetComponentsInChildren<Transform>(true);
            for (int i = 0; i < all.Length; i++)
            {
                if (all[i].CompareTag("Icon_Hidden"))
                    all[i].tag = "Untagged";
            }

            OOPSCanopyCollapseGhost ghost = wrapper.AddComponent<OOPSCanopyCollapseGhost>();
            ghost.Initialize(clone.transform, vessel, cutAxisWorld, outwardWorld, isHorizontalDrag, restDurationSec, seed);
            return ghost;
        }

        private static void StripComponents<T>(GameObject root) where T : Component
        {
            T[] found = root.GetComponentsInChildren<T>(true);
            for (int i = 0; i < found.Length; i++)
                Destroy(found[i]);
        }

        private void Initialize(
            Transform rig,
            Vessel vessel,
            Vector3 cutAxisWorld,
            Vector3 outwardWorld,
            bool isHorizontalDrag,
            float restDurationSec,
            float seed)
        {
            _rig = rig;
            _body = vessel.mainBody;
            _seed = seed;
            _restDuration = restDurationSec > 0f ? restDurationSec : DefaultRestDuration;
            _horizontalDamping = isHorizontalDrag ? 2.45f : 0.72f;

            _upAxis = FlightGlobals.getUpAxis(transform.position);
            _upAxis = _upAxis.sqrMagnitude < 1e-4f ? Vector3.up : _upAxis.normalized;
            _gravity = Mathf.Clamp((float)FlightGlobals.getGeeForceAtPosition(transform.position).magnitude, 0.5f, 25f);

            _startRot = rig.rotation;
            transform.rotation = Quaternion.FromToRotation(Vector3.up, _upAxis);
            rig.SetParent(transform, worldPositionStays: true);

            Vector3 axisNorm = cutAxisWorld.sqrMagnitude > 1e-4f ? cutAxisWorld.normalized : _upAxis;
            Vector3 horizDir = Vector3.ProjectOnPlane(cutAxisWorld, _upAxis);
            if (horizDir.magnitude < 0.20f)
                horizDir = Vector3.ProjectOnPlane(outwardWorld, _upAxis);
            if (horizDir.sqrMagnitude < 1e-4f)
                horizDir = Vector3.Cross(_upAxis, Vector3.right);
            if (horizDir.sqrMagnitude < 1e-4f)
                horizDir = Vector3.Cross(_upAxis, Vector3.forward);
            horizDir.Normalize();
            float twistDeg = Mathf.Sin(seed * 2.9f) * 18f;
            _flatRot = Quaternion.AngleAxis(twistDeg, _upAxis) * Quaternion.FromToRotation(axisNorm, horizDir) * _startRot;
            _tiltAxis = Vector3.Cross(_upAxis, Quaternion.AngleAxis(twistDeg, _upAxis) * horizDir);

            Vector3 vSrf = vessel.srf_velocity;
            float vUp = Vector3.Dot(vSrf, _upAxis);
            Vector3 horizVel = vSrf - _upAxis * vUp;
            if (isHorizontalDrag)
            {
                float side = Mathf.Sin(seed * 3.7f) >= 0f ? 1.15f : -1.15f;
                _velocity = horizVel * 0.42f + Vector3.Cross(_upAxis, axisNorm) * side - _upAxis * 1.4f;
            }
            else
            {
                _velocity = horizVel * 0.30f + horizDir * 1.2f + _upAxis * Mathf.Min(-0.6f, vUp * 0.55f);
            }

            CacheBones();
            CacheRenderers();

            // A canopy hanging overhead topples in roughly its own free-fall time
            float drop = _skirt != null ? Mathf.Max(0f, Vector3.Dot(_skirt.position - transform.position, _upAxis)) : 0f;
            _flopDuration = Mathf.Clamp(1.25f * Mathf.Sqrt(2f * drop / _gravity), 0.8f, 2.4f);

            GameEvents.onFloatingOriginShift.Add(OnFloatingOriginShift);
            GameEvents.onGameSceneLoadRequested.Add(OnSceneLoadRequested);
        }

        private void CacheBones()
        {
            Transform[] all = _rig.GetComponentsInChildren<Transform>(true);
            for (int i = 0; i < all.Length; i++)
            {
                Transform t = all[i];
                switch (t.name)
                {
                    // Bone local +Z is the streaming axis, X/Y are radial. Scales multiply down the chain,
                    // so the skirt carries the deflation and the crown rings only add a little extra gather.
                    case "B_RiserMid": AddBone(t, 0.55f, 0.10f, -1f, 1f); break;
                    case "B_Swivel": AddBone(t, 0.50f, -0.14f, -1f, 1f); break;
                    case "B_CanopySkirt": _skirt = t; AddBone(t, 0.45f, 0.08f, DeflatedRadius, 0.55f); break;
                    case "B_CanopyRing_2": AddBone(t, 0.80f, 0.06f, 0.95f, 0.80f); break;
                    case "B_CanopyRing_1": AddBone(t, 0.75f, -0.08f, 0.92f, 0.80f); break;
                    case "B_CanopyApex": AddBone(t, 0.70f, 0.05f, 0.90f, 0.80f); break;
                    case "B_Lobe_N": CacheLobe(0, t); break;
                    case "B_Lobe_E": CacheLobe(1, t); break;
                    case "B_Lobe_S": CacheLobe(2, t); break;
                    case "B_Lobe_W": CacheLobe(3, t); break;
                }
            }
        }

        /// <param name="slack">Fraction of the bone's distance from its parent kept once folded.</param>
        /// <param name="kink">Sideways fold as a fraction of that distance.</param>
        /// <param name="radial">Final X/Y scale, never larger than the scale at cut; negative = leave scale alone.</param>
        /// <param name="axial">Final Z scale.</param>
        private void AddBone(Transform t, float slack, float kink, float radial, float axial)
        {
            Bone b = new Bone();
            b.T = t;
            b.Pos0 = t.localPosition;
            b.Pos1 = b.Pos0 * slack + Vector3.right * (b.Pos0.magnitude * kink * (Mathf.Sin(_seed * 5.1f) >= 0f ? 1f : -1f));
            b.Scale0 = t.localScale;
            b.Scale1 = radial < 0f
                ? b.Scale0
                : new Vector3(Mathf.Min(b.Scale0.x, radial), Mathf.Min(b.Scale0.y, radial), Mathf.Min(b.Scale0.z, axial));
            _bones.Add(b);
        }

        private void CacheLobe(int idx, Transform t)
        {
            _lobes[idx] = t;
            _baseLobeRot[idx] = t.localRotation;
        }

        private void CacheRenderers()
        {
            // Active only: the canopies of unselected B9 roles are inactive and must stay invisible
            Renderer[] rends = GetComponentsInChildren<Renderer>(includeInactive: false);
            for (int i = 0; i < rends.Length; i++)
            {
                rends[i].enabled = true;
                SkinnedMeshRenderer smr = rends[i] as SkinnedMeshRenderer;
                if (smr != null)
                    smr.updateWhenOffscreen = true;
                Material[] mats = rends[i].materials; // Instances, so fading never touches the part's materials
                for (int m = 0; m < mats.Length; m++)
                {
                    if (mats[m] != null)
                        _clonedMaterials.Add(mats[m]);
                }
            }
        }

        private void OnFloatingOriginShift(Vector3d offset, Vector3d nonFrameOffset)
        {
            // Stock moves bodies by -(offset + nonFrameOffset); the ghost is fixed to the ground
            transform.position -= (Vector3)(offset + nonFrameOffset);
        }

        private void OnSceneLoadRequested(GameScenes scene)
        {
            Destroy(gameObject);
        }

        private void OnDestroy()
        {
            GameEvents.onFloatingOriginShift.Remove(OnFloatingOriginShift);
            GameEvents.onGameSceneLoadRequested.Remove(OnSceneLoadRequested);
            for (int i = 0; i < _clonedMaterials.Count; i++)
            {
                if (_clonedMaterials[i] != null)
                    Destroy(_clonedMaterials[i]);
            }
            _clonedMaterials.Clear();
        }

        /// <summary>Height of a world point above scenery, launch pads or terrain.</summary>
        private float HeightAboveGround(Vector3 worldPos)
        {
            RaycastHit hit;
            if (Physics.Raycast(worldPos + _upAxis * 6f, -_upAxis, out hit, 400f, GroundLayerMask, QueryTriggerInteraction.Ignore))
                return Vector3.Dot(worldPos - hit.point, _upAxis);
            if (_body == null)
                return 0f;

            double lat, lon, alt;
            _body.GetLatLonAlt(worldPos, out lat, out lon, out alt);
            double terrain = _body.TerrainAltitude(lat, lon, !_body.ocean);
            return (float)(alt - terrain);
        }

        private void Update()
        {
            // Checked before anything else: nothing can keep a ghost alive past the cap
            _age += Time.deltaTime;
            if (_age >= MaxLifetime || _rig == null
                || (TimeWarp.WarpMode == TimeWarp.Modes.HIGH && TimeWarp.CurrentRate > 1f))
            {
                Destroy(gameObject);
                return;
            }

            float dt = Mathf.Min(Time.deltaTime, 0.05f);
            float baseHeight = HeightAboveGround(transform.position);
            FallToGround(baseHeight, dt);

            float flop = Mathf.Clamp01(_age / _flopDuration);
            flop *= flop; // Topples slowly, then drops
            FollowTerrainSlope(baseHeight, flop, dt);
            Quaternion flat = Quaternion.AngleAxis(-_tiltDeg, _tiltAxis) * _flatRot;
            _rig.rotation = Quaternion.Slerp(_startRot, flat, flop);

            if (_contactAge < 0f && flop >= 1f && baseHeight <= FloorClearance + 0.05f)
                _contactAge = _age;

            float deflate = Mathf.SmoothStep(0f, 1f, _age / (_flopDuration * 1.15f));
            float settle = _contactAge < 0f ? 0f : Mathf.SmoothStep(0f, 1f, (_age - _contactAge) / 0.7f);
            FoldBones(deflate, settle);

            float fadeStart = MaxLifetime - FadeDuration - 0.1f;
            if (_contactAge >= 0f)
                fadeStart = Mathf.Min(fadeStart, _contactAge + _restDuration);
            float opacity = 1f - Mathf.Clamp01((_age - fadeStart) / FadeDuration);
            if (opacity <= 0.01f)
            {
                Destroy(gameObject);
                return;
            }

            float squash = Mathf.Lerp(1f, GroundSquash, Mathf.Max(settle, 0.65f * flop));
            float shrink = Mathf.Lerp(0.05f, 1f, opacity); // Vanishes even if the alpha shader does not blend
            transform.localScale = new Vector3(shrink, squash * shrink, shrink);
            ApplyOpacity(opacity);
        }

        /// <summary>Tip the flat pose so the canopy centre, not just the riser end, meets the local terrain.</summary>
        private void FollowTerrainSlope(float baseHeight, float flop, float dt)
        {
            if (_skirt == null || flop < 0.3f)
                return;
            Vector3 toCanopy = _skirt.position - transform.position;
            float rise = Vector3.Dot(toCanopy, _upAxis);
            float reach = (toCanopy - _upAxis * rise).magnitude;
            if (reach < 1f)
                return;
            float terrainStep = rise - HeightAboveGround(_skirt.position) + baseHeight;
            float squash = Mathf.Max(0.1f, transform.localScale.y / Mathf.Max(1e-3f, transform.localScale.x));
            float target = Mathf.Clamp(Mathf.Atan2(terrainStep / squash, reach) * Mathf.Rad2Deg, -45f, 45f);
            _tiltDeg = Mathf.Lerp(_tiltDeg, target, 1f - Mathf.Exp(-6f * dt));
        }

        private void FallToGround(float height, float dt)
        {
            float vUp = Vector3.Dot(_velocity, _upAxis);
            Vector3 horiz = _velocity - _upAxis * vUp;
            if (height > FloorClearance)
            {
                horiz *= Mathf.Exp(-_horizontalDamping * dt);
                float vDown = Mathf.Max(0f, -vUp);
                vUp += (0.12f * vDown * vDown - _gravity) * dt; // Collapsed cloth: ~9 m/s terminal on Kerbin
                float step = Mathf.Max(vUp * dt, FloorClearance - height);
                transform.position += horiz * dt + _upAxis * step;
            }
            else
            {
                vUp = 0f;
                horiz *= Mathf.Exp(-6f * dt);
                transform.position += horiz * dt + _upAxis * (FloorClearance - height);
            }
            _velocity = horiz + _upAxis * vUp;
        }

        private void FoldBones(float deflate, float settle)
        {
            float fold = Mathf.Max(settle, 0.55f * deflate);
            for (int i = 0; i < _bones.Count; i++)
            {
                Bone b = _bones[i];
                b.T.localPosition = Vector3.Lerp(b.Pos0, b.Pos1, fold);
                b.T.localScale = Vector3.Lerp(b.Scale0, b.Scale1, deflate);
            }

            float flutter = (1f - settle) * 9f;
            for (int i = 0; i < 4; i++)
            {
                if (_lobes[i] == null)
                    continue;
                float ph = i * 1.570796f + _seed * 2.1f;
                float droop = settle * (12f * Mathf.Sin(ph * 1.7f) + 8f);
                float f = flutter * Mathf.Sin(_age * 7.5f + ph);
                _lobes[i].localRotation = _baseLobeRot[i] * Quaternion.Euler(droop + f, 0f, f * 0.6f);
            }
        }

        private void ApplyOpacity(float opacity)
        {
            if (opacity >= 0.995f)
                return;

            if (!_fadeStarted)
            {
                _fadeStarted = true;
                Shader translucent = Shader.Find("KSP/Alpha/Translucent Specular") ?? Shader.Find("KSP/Alpha/Translucent");
                for (int i = 0; translucent != null && i < _clonedMaterials.Count; i++)
                {
                    _clonedMaterials[i].shader = translucent;
                    _clonedMaterials[i].renderQueue = 3000;
                }
            }

            for (int i = 0; i < _clonedMaterials.Count; i++)
            {
                Material m = _clonedMaterials[i];
                if (m.HasProperty(ColorId))
                {
                    Color c = m.GetColor(ColorId);
                    c.a = opacity;
                    m.SetColor(ColorId, c);
                }
                if (m.HasProperty(OpacityId))
                    m.SetFloat(OpacityId, opacity);
            }
        }
    }
}
