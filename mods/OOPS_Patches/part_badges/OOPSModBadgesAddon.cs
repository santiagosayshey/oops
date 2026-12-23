using System;
using System.Collections.Generic;
using UnityEngine;

namespace OOPS.PartBadges
{
    [KSPAddon(KSPAddon.Startup.MainMenu, true)]
    public sealed class OOPSModBadgesAddon : MonoBehaviour
    {
        private const string LogPrefix = "[OOPS_PartBadges] ";

        private static bool _descriptionsTagged;

        private void Awake()
        {
            DontDestroyOnLoad(gameObject);
        }

        private void Start()
        {
            try
            {
                if (!_descriptionsTagged)
                {
                    TagModdedPartDescriptions();
                    _descriptionsTagged = true;
                }
            }
            catch (Exception ex)
            {
                Debug.LogError(LogPrefix + "Start failed: " + ex);
            }
        }

        private static void TagModdedPartDescriptions()
        {
            List<AvailablePart> parts = PartLoader.LoadedPartsList;
            if (parts == null)
                return;

            int tagged = 0;
            for (int i = 0; i < parts.Count; i++)
            {
                AvailablePart part = parts[i];
                if (part == null)
                    continue;

                ModInfo mod;
                if (!ModRegistry.TryGetMod(part, out mod))
                    continue;

                string desc = part.description ?? string.Empty;
                if (desc.IndexOf("[Mod:", StringComparison.Ordinal) >= 0)
                    continue;

                part.description = desc + "\n\n<color=#8ecae6><b>[Mod: " + mod.DisplayName + "]</b></color>";
                tagged++;
            }

            Debug.Log(LogPrefix + "Appended RMB mod footer to " + tagged + " modded parts.");
        }
    }
}
