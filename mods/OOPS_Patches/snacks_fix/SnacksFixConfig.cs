using UnityEngine;

namespace OOPS.SnacksFix
{
    internal static class SnacksFixConfig
    {
        public const string LogPrefix = "[OOPS_SnacksFix] ";
        private const string ConfigNodeName = "OOPS_SNACKS_CONFIG";

        public static int RecyclerEfficiency { get; private set; } = 80;
        public static bool EnforceRecyclerEfficiency { get; private set; } = true;
        public static bool ExemptEva { get; private set; } = true;
        public static bool EnableDebugLog { get; private set; } = false;

        public static void Load()
        {
            RecyclerEfficiency = 80;
            EnforceRecyclerEfficiency = true;
            ExemptEva = true;
            EnableDebugLog = false;

            if (GameDatabase.Instance == null)
                return;

            ConfigNode node = GameDatabase.Instance.GetConfigNode(ConfigNodeName);
            if (node == null)
            {
                Debug.Log(LogPrefix + "No OOPS_SNACKS_CONFIG node found; using defaults (80% recycler, EVA exempt).");
                return;
            }

            int eff;
            if (node.HasValue("recyclerEfficiency") && int.TryParse(node.GetValue("recyclerEfficiency"), out eff))
            {
                if (eff >= 10 && eff <= 100)
                    RecyclerEfficiency = eff;
            }

            bool bVal;
            if (node.HasValue("enforceRecyclerEfficiency") && bool.TryParse(node.GetValue("enforceRecyclerEfficiency"), out bVal))
                EnforceRecyclerEfficiency = bVal;

            if (node.HasValue("exemptEVA") && bool.TryParse(node.GetValue("exemptEVA"), out bVal))
                ExemptEva = bVal;

            if (node.HasValue("enableDebugLog") && bool.TryParse(node.GetValue("enableDebugLog"), out bVal))
                EnableDebugLog = bVal;

            Debug.Log(
                LogPrefix + "Loaded config: recyclerEfficiency=" + RecyclerEfficiency +
                "%, enforce=" + EnforceRecyclerEfficiency +
                ", exemptEVA=" + ExemptEva +
                ", debugLog=" + EnableDebugLog);
        }
    }
}
