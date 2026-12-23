using System;
using System.Reflection;
using HarmonyLib;
using UnityEngine;

namespace OOPS.SnacksFix
{
    [KSPAddon(KSPAddon.Startup.MainMenu, true)]
    public sealed class SnacksFixAddon : MonoBehaviour
    {
        private const string HarmonyId = "oops.snacksfix";
        private static bool _patched;

        private void Awake()
        {
            DontDestroyOnLoad(gameObject);
        }

        private void Start()
        {
            if (_patched)
                return;

            try
            {
                SnacksFixConfig.Load();
                Harmony harmony = new Harmony(HarmonyId);
                harmony.PatchAll(Assembly.GetExecutingAssembly());
                _patched = true;

                int count = 0;
                foreach (MethodBase m in harmony.GetPatchedMethods())
                    count++;

                Debug.Log(SnacksFixConfig.LogPrefix + "Applied " + count + " Harmony patches to SnacksUtils.dll.");
            }
            catch (Exception ex)
            {
                Debug.LogError(SnacksFixConfig.LogPrefix + "Failed to initialize Harmony patches: " + ex);
            }
        }
    }
}
