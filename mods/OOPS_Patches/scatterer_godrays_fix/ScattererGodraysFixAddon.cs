using System;
using System.Linq.Expressions;
using System.Reflection;
using HarmonyLib;
using UnityEngine;

namespace OOPS.ScattererGodraysFix
{
    /// <summary>
    /// Fixes per-frame Unity error spam when Scatterer raymarched godrays are disabled:
    ///   "Material 'Scatterer-EVE/RaymarchCloud' with Shader 'Scatterer-EVE/RaymarchCloud'
    ///    doesn't have a float or range property 'godraysStepCount'"
    ///
    /// When both useRaymarchedCloudGodrays and useRaymarchedTerrainGodrays are False,
    /// Scatterer.SkyNode.raymarchedGodraysRenderer is null, so SkyNode.InitGodraysUniforms(mat)
    /// enables RAYMARCHED_GODRAYS_OFF without setting godraysStepCount. EVE's
    /// CloudsRaymarchedVolume.UpdateShaderParams() then calls GetFloat(godraysStepCount)
    /// every frame on every raymarched cloud material.
    /// </summary>
    [KSPAddon(KSPAddon.Startup.Instantly, true)]
    public sealed class ScattererGodraysFixAddon : MonoBehaviour
    {
        private const string HarmonyId = "oops.scatterer.godraysfix";
        private const string LogPrefix = "[OOPS_ScattererGodraysFix] ";

        private static bool _initialized;
        private static int _godraysStepCountPropId;

        private static Func<object, UnityEngine.Object> _getRaymarchedGodraysRenderer;
        private static Func<object, Material> _getRaymarchedCloudMat;
        private static Func<object, Material> _getReflectionProbeCloudMat;

        private void Awake()
        {
            DontDestroyOnLoad(gameObject);
        }

        private void Start()
        {
            if (_initialized)
                return;
            _initialized = true;

            try
            {
                _godraysStepCountPropId = Shader.PropertyToID("godraysStepCount");
                Harmony harmony = new Harmony(HarmonyId);

                int applied = 0;
                if (TryPatchScatterer(harmony))
                    applied++;
                if (TryPatchEveVolume(harmony))
                    applied++;

                Debug.Log(LogPrefix + "Applied " + applied + " Harmony patch(es) for godraysStepCount.");
            }
            catch (Exception ex)
            {
                Debug.LogError(LogPrefix + "Failed to initialize Harmony patches: " + ex);
            }
        }

        private static bool TryPatchScatterer(Harmony harmony)
        {
            Type skyNodeType = AccessTools.TypeByName("Scatterer.SkyNode");
            if (skyNodeType == null)
            {
                Debug.Log(LogPrefix + "Scatterer.SkyNode not found; skipping Scatterer patch.");
                return false;
            }

            MethodInfo initGodrays = AccessTools.Method(
                skyNodeType,
                "InitGodraysUniforms",
                new[] { typeof(Material) });
            FieldInfo rendererField = AccessTools.Field(skyNodeType, "raymarchedGodraysRenderer");

            if (initGodrays == null || rendererField == null)
            {
                Debug.LogWarning(LogPrefix + "Scatterer.SkyNode.InitGodraysUniforms or raymarchedGodraysRenderer not found; skipping Scatterer patch.");
                return false;
            }

            _getRaymarchedGodraysRenderer = BuildFieldGetter<UnityEngine.Object>(skyNodeType, rendererField);

            MethodInfo postfix = AccessTools.Method(
                typeof(ScattererGodraysFixAddon),
                nameof(InitGodraysUniformsPostfix));
            harmony.Patch(initGodrays, postfix: new HarmonyMethod(postfix));
            Debug.Log(LogPrefix + "Patched Scatterer.SkyNode.InitGodraysUniforms(Material).");
            return true;
        }

        private static bool TryPatchEveVolume(Harmony harmony)
        {
            Type volumeType = AccessTools.TypeByName("Atmosphere.CloudsRaymarchedVolume");
            if (volumeType == null)
            {
                Debug.Log(LogPrefix + "Atmosphere.CloudsRaymarchedVolume not found; skipping EVE volume seed patch.");
                return false;
            }

            MethodInfo applyMethod = AccessTools.Method(volumeType, "Apply");
            FieldInfo mainMatField = AccessTools.Field(volumeType, "raymarchedCloudMaterial");
            FieldInfo probeMatField = AccessTools.Field(volumeType, "reflectionProbeRaymarchedCloudMaterial");

            if (applyMethod == null || mainMatField == null)
            {
                Debug.LogWarning(LogPrefix + "Atmosphere.CloudsRaymarchedVolume.Apply or raymarchedCloudMaterial not found; skipping EVE volume seed patch.");
                return false;
            }

            _getRaymarchedCloudMat = BuildFieldGetter<Material>(volumeType, mainMatField);
            _getReflectionProbeCloudMat = probeMatField != null
                ? BuildFieldGetter<Material>(volumeType, probeMatField)
                : null;

            MethodInfo postfix = AccessTools.Method(
                typeof(ScattererGodraysFixAddon),
                nameof(CloudsVolumeApplyPostfix));
            harmony.Patch(applyMethod, postfix: new HarmonyMethod(postfix));
            Debug.Log(LogPrefix + "Patched Atmosphere.CloudsRaymarchedVolume.Apply.");
            return true;
        }

        private static void InitGodraysUniformsPostfix(object __instance, Material __0)
        {
            if (__0 == null || __instance == null || _getRaymarchedGodraysRenderer == null)
                return;

            if (_getRaymarchedGodraysRenderer(__instance) == null)
            {
                __0.SetFloat(_godraysStepCountPropId, 0f);
            }
        }

        private static void CloudsVolumeApplyPostfix(object __instance)
        {
            if (__instance == null)
                return;

            Material mainMat = _getRaymarchedCloudMat != null ? _getRaymarchedCloudMat(__instance) : null;
            if (mainMat != null)
                mainMat.SetFloat(_godraysStepCountPropId, 0f);

            Material probeMat = _getReflectionProbeCloudMat != null ? _getReflectionProbeCloudMat(__instance) : null;
            if (probeMat != null)
                probeMat.SetFloat(_godraysStepCountPropId, 0f);
        }

        private static Func<object, TField> BuildFieldGetter<TField>(Type ownerType, FieldInfo field)
            where TField : class
        {
            try
            {
                ParameterExpression param = Expression.Parameter(typeof(object), "instance");
                UnaryExpression typed = Expression.Convert(param, ownerType);
                MemberExpression access = Expression.Field(typed, field);
                UnaryExpression cast = Expression.Convert(access, typeof(TField));
                return Expression.Lambda<Func<object, TField>>(cast, param).Compile();
            }
            catch
            {
                return instance => field.GetValue(instance) as TField;
            }
        }
    }
}
