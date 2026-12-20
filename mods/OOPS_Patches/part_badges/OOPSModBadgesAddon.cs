using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using KSP.UI.Screens;
using UnityEngine;

namespace OOPS.PartBadges
{
    [KSPAddon(KSPAddon.Startup.MainMenu, true)]
    public sealed class OOPSModBadgesAddon : MonoBehaviour
    {
        private const string LogPrefix = "[OOPS_PartBadges] ";

        private static bool _descriptionsTagged;
        private static bool _toolbarHooked;

        private bool _hasVabOrganizerConfig;

        private void Awake()
        {
            DontDestroyOnLoad(gameObject);
        }

        private void Start()
        {
            try
            {
                string organizerCfg = Path.Combine(
                    KSPUtil.ApplicationRootPath,
                    "GameData",
                    "OOPS_Patches",
                    "OOPS_VABOrganizer.cfg");
                _hasVabOrganizerConfig = File.Exists(organizerCfg);

                if (!_descriptionsTagged)
                {
                    TagModdedPartDescriptions();
                    _descriptionsTagged = true;
                }

                if (_hasVabOrganizerConfig)
                {
                    // Runs in Start() strictly after RealChute.RCToolbarManager.Awake(),
                    // which resets RealChute parts to PartCategories.none.
                    RestoreRealChuteUtilityCategory();

                    if (!_toolbarHooked)
                    {
                        GameEvents.onGUIEditorToolbarReady.Add(OnGUIEditorToolbarReady);
                        _toolbarHooked = true;
                        Debug.Log(LogPrefix + "Registered RealChute sidebar deduplication hook (OOPS_VABOrganizer.cfg detected).");
                    }
                }
            }
            catch (Exception ex)
            {
                Debug.LogError(LogPrefix + "Start failed: " + ex);
            }
        }

        private void OnDestroy()
        {
            try
            {
                if (_toolbarHooked)
                {
                    GameEvents.onGUIEditorToolbarReady.Remove(OnGUIEditorToolbarReady);
                    _toolbarHooked = false;
                }
            }
            catch (Exception ex)
            {
                Debug.LogWarning(LogPrefix + "OnDestroy cleanup error: " + ex.Message);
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

        private static void RestoreRealChuteUtilityCategory()
        {
            List<AvailablePart> parts = PartLoader.LoadedPartsList;
            if (parts == null)
                return;

            int restored = 0;
            for (int i = 0; i < parts.Count; i++)
            {
                AvailablePart part = parts[i];
                if (part == null || part.TechHidden || part.category != PartCategories.none)
                    continue;

                if (!HasRealChuteModule(part))
                    continue;

                part.category = PartCategories.Utility;
                restored++;
            }

            if (restored > 0)
                Debug.Log(LogPrefix + "Restored " + restored + " RealChute part(s) to Utility category.");
        }

        private static bool HasRealChuteModule(AvailablePart part)
        {
            List<AvailablePart.ModuleInfo> infos = part.moduleInfos;
            if (infos == null)
                return false;

            for (int i = 0; i < infos.Count; i++)
            {
                AvailablePart.ModuleInfo mi = infos[i];
                if (mi == null)
                    continue;
                if (mi.moduleName == "RealChute" || mi.moduleName == "ProceduralChute")
                    return true;
            }
            return false;
        }

        private void OnGUIEditorToolbarReady()
        {
            try
            {
                if (!_hasVabOrganizerConfig)
                    return;

                // Ensure RealChute parts remain in Utility and strip the redundant
                // 'Parachutes' sidebar tab after all synchronous toolbar listeners finish.
                RestoreRealChuteUtilityCategory();
                StartCoroutine(RemoveRealChuteTabDeferred());
            }
            catch (Exception ex)
            {
                Debug.LogWarning(LogPrefix + "OnGUIEditorToolbarReady failed: " + ex.Message);
            }
        }

        private IEnumerator RemoveRealChuteTabDeferred()
        {
            for (int attempt = 0; attempt < 3; attempt++)
            {
                yield return null;
                if (TryRemoveRealChuteParachutesTab())
                    yield break;
            }
        }

        private static bool TryRemoveRealChuteParachutesTab()
        {
            try
            {
                PartCategorizer categorizer = PartCategorizer.Instance;
                if (categorizer == null || categorizer.filters == null)
                    return false;

                PartCategorizer.Category functionFilter = categorizer.filters.Find(
                    c => c != null && c.button != null && c.button.categoryName == "Filter by Function");
                if (functionFilter == null || functionFilter.subcategories == null)
                    return false;

                PartCategorizer.Category rcCategory = functionFilter.subcategories.Find(
                    c => c != null && c.button != null && c.button.categoryName == "Parachutes");
                if (rcCategory == null)
                    return false;

                functionFilter.subcategories.Remove(rcCategory);

                if (rcCategory.button != null)
                {
                    if (rcCategory.button.container != null && categorizer.scrollListSub != null)
                        categorizer.scrollListSub.RemoveItem(rcCategory.button.container, true);

                    if (rcCategory.button != null && rcCategory.button.gameObject != null)
                    {
                        rcCategory.button.gameObject.SetActive(false);
                        UnityEngine.Object.Destroy(rcCategory.button.gameObject);
                    }
                }

                Debug.Log(LogPrefix + "Removed redundant RealChute 'Parachutes' sidebar tab.");
                return true;
            }
            catch (Exception ex)
            {
                Debug.LogWarning(LogPrefix + "Failed removing RealChute 'Parachutes' tab: " + ex.Message);
                return false;
            }
        }
    }
}
