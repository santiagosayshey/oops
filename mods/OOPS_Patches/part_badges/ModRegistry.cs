using System;
using System.Collections.Generic;
using System.Text;
using UnityEngine;

namespace OOPS.PartBadges
{
    internal sealed class ModInfo
    {
        public readonly string Key;
        public readonly string DisplayName;
        public readonly string Monogram;
        public readonly Color AccentColor;

        public ModInfo(string key, string displayName, string monogram, string hexColor)
        {
            Key = key;
            DisplayName = displayName;
            Monogram = monogram;
            AccentColor = ParseHex(hexColor);
        }

        private static Color ParseHex(string hex)
        {
            Color c;
            if (ColorUtility.TryParseHtmlString(hex, out c))
                return c;
            return new Color(0.56f, 0.79f, 0.90f, 1f);
        }
    }

    internal static class ModRegistry
    {
        private static readonly HashSet<string> StockFolders = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        {
            "Squad",
            "SquadExpansion",
        };

        private static readonly Dictionary<string, ModInfo> KnownMods =
            new Dictionary<string, ModInfo>(StringComparer.OrdinalIgnoreCase)
            {
                { "NearFuturePropulsion",       new ModInfo("nfp",     "Near Future Propulsion",            "NFP",  "#38BDF8") },
                { "NearFutureElectrical",       new ModInfo("nfe",     "Near Future Electrical",            "NFE",  "#A3E635") },
                { "NearFutureSolar",            new ModInfo("nfs",     "Near Future Solar",                 "NFS",  "#FACC15") },
                { "NearFutureSpacecraft",       new ModInfo("nfsc",    "Near Future Spacecraft",            "NFSC", "#60A5FA") },
                { "NearFutureConstruction",     new ModInfo("nfc",     "Near Future Construction",          "NFC",  "#F59E0B") },
                { "NearFutureExploration",      new ModInfo("nfx",     "Near Future Exploration",           "NFX",  "#2DD4BF") },
                { "NearFutureLaunchVehicles",   new ModInfo("nflv",    "Near Future Launch Vehicles",       "NFLV", "#FB923C") },
                { "NearFutureAeronautics",      new ModInfo("nfa",     "Near Future Aeronautics",           "NFA",  "#818CF8") },
                { "FarFutureTechnologies",      new ModInfo("fft",     "Far Future Technologies",           "FFT",  "#E879F9") },
                { "CryoEngines",                new ModInfo("cryo",    "Cryogenic Engines",                 "CRYO", "#22D3EE") },
                { "CryoTanks",                  new ModInfo("cryo",    "Cryo Tanks",                        "CRYO", "#22D3EE") },
                { "KerbalAtomics",              new ModInfo("ka",      "Kerbal Atomics",                    "KA",   "#34D399") },
                { "HeatControl",                new ModInfo("hc",      "Heat Control",                      "HC",   "#F87171") },
                { "SystemHeat",                 new ModInfo("sh",      "System Heat",                       "SH",   "#FB7185") },
                { "SpaceDust",                  new ModInfo("sd",      "Space Dust",                        "SD",   "#C084FC") },
                { "StationPartsExpansionRedux", new ModInfo("sspx",    "Station Parts Expansion Redux",     "SSPX", "#4ADE80") },
                { "MarkIVSystem",               new ModInfo("mk4",     "Mark IV Spaceplane System",         "MK4",  "#93C5FD") },
                { "MarkIVSpaceplaneSystem",     new ModInfo("mk4",     "Mark IV Spaceplane System",         "MK4",  "#93C5FD") },
                { "PlanetaryBaseInc",           new ModInfo("kpbs",    "Kerbal Planetary Base Systems",     "KPBS", "#F97316") },
                { "KerbetrotterLtd",            new ModInfo("fur",     "Feline Utility Rovers",             "FUR",  "#FBBF24") },
                { "Benjee10_MMSEV",             new ModInfo("pet",     "Planetside Exploration Technologies","PET", "#FB923C") },
                { "Benjee10_sharedAssets",      new ModInfo("b10",     "Benjee10 Shared Assets",            "B10",  "#94A3B8") },
                { "ReStockPlus",                new ModInfo("rs_plus", "ReStock+",                          "RS+",  "#E2E8F0") },
                { "RestockRigidLegs",           new ModInfo("rs_plus", "ReStock Rigid Legs",                "RS+",  "#E2E8F0") },
                { "SCANsat",                    new ModInfo("scan",    "SCANsat",                           "SCAN", "#22C55E") },
                { "KAS",                        new ModInfo("kas",     "Kerbal Attachment System",          "KAS",  "#EAB308") },
                { "RealChute",                  new ModInfo("rc",      "RealChute",                         "RC",   "#EF4444") },
                { "SDHI",                       new ModInfo("sdhi",    "SDHI Service Module System",        "SDHI", "#3B82F6") },
                { "KerbalReusabilityExpansion", new ModInfo("kre",     "Kerbal Reusability Expansion",      "KRE",  "#F43F5E") },
                { "WildBlueIndustries",         new ModInfo("snk",     "Snacks / Wild Blue",                "SNK",  "#10B981") },
                { "MechJeb2",                   new ModInfo("mj",      "MechJeb 2",                         "MJ",   "#84CC16") },
                { "KerbalEngineer",             new ModInfo("ker",     "Kerbal Engineer Redux",             "KER",  "#F59E0B") },
                { "ConformalDecals",            new ModInfo("cd",      "Conformal Decals",                  "CD",   "#D946EF") },
                { "JSI",                        new ModInfo("rpm",     "RasterPropMonitor",                 "RPM",  "#4ADE80") },
                { "OOPS_Parts",                 new ModInfo("oops",    "OOPS Aerospace",                    "OOPS", "#38BDF8") },
            };

        private static readonly ModInfo SnacksMod = new ModInfo("snk", "Snacks!", "SNK", "#10B981");
        private static readonly ModInfo KerbalActuatorsMod = new ModInfo("wbi", "Kerbal Actuators", "WBI", "#0EA5E9");

        private static readonly Dictionary<string, ModInfo> DynamicCache =
            new Dictionary<string, ModInfo>(StringComparer.OrdinalIgnoreCase);

        private static readonly string[] FallbackPalette =
        {
            "#38BDF8", "#A3E635", "#FACC15", "#FB923C",
            "#E879F9", "#2DD4BF", "#F87171", "#818CF8",
        };

        /// <summary>
        /// Resolve mod metadata for a part from its GameData URL.
        /// Returns false for vanilla stock/DLC parts (Squad, SquadExpansion).
        /// </summary>
        public static bool TryGetMod(AvailablePart part, out ModInfo info)
        {
            info = null;
            if (part == null)
                return false;

            string rawUrl = part.partUrl;
            if (string.IsNullOrEmpty(rawUrl) && part.partUrlConfig != null)
                rawUrl = part.partUrlConfig.url;
            if (string.IsNullOrEmpty(rawUrl))
                rawUrl = part.partPath;
            if (string.IsNullOrEmpty(rawUrl))
                return false;

            string norm = rawUrl.Replace('\\', '/').TrimStart('/');
            if (norm.StartsWith("GameData/", StringComparison.OrdinalIgnoreCase))
                norm = norm.Substring("GameData/".Length);

            int slash = norm.IndexOf('/');
            string folder = slash > 0 ? norm.Substring(0, slash) : norm;
            if (string.IsNullOrEmpty(folder) || StockFolders.Contains(folder))
                return false;

            // Distinguish WildBlueIndustries sub-mods (Snacks vs 001KerbalActuators)
            if (string.Equals(folder, "WildBlueIndustries", StringComparison.OrdinalIgnoreCase) && slash > 0)
            {
                string rest = norm.Substring(slash + 1);
                if (rest.StartsWith("Snacks/", StringComparison.OrdinalIgnoreCase))
                {
                    info = SnacksMod;
                    return true;
                }
                if (rest.StartsWith("001KerbalActuators/", StringComparison.OrdinalIgnoreCase) ||
                    rest.StartsWith("KerbalActuators/", StringComparison.OrdinalIgnoreCase))
                {
                    info = KerbalActuatorsMod;
                    return true;
                }
            }

            if (KnownMods.TryGetValue(folder, out info))
                return true;

            if (DynamicCache.TryGetValue(folder, out info))
                return true;

            info = BuildFallbackMod(folder);
            DynamicCache[folder] = info;
            return true;
        }

        private static ModInfo BuildFallbackMod(string folder)
        {
            string displayName = HumanizeFolderName(folder);
            string monogram = BuildMonogram(displayName, folder);
            int hash = Math.Abs(StringComparer.OrdinalIgnoreCase.GetHashCode(folder));
            string hex = FallbackPalette[hash % FallbackPalette.Length];
            string key = "dyn_" + folder.ToLowerInvariant();
            return new ModInfo(key, displayName, monogram, hex);
        }

        private static string HumanizeFolderName(string folder)
        {
            string cleaned = folder.Replace('_', ' ').Replace('-', ' ').Trim();
            if (cleaned.Length == 0)
                return folder;

            var sb = new StringBuilder(cleaned.Length + 8);
            for (int i = 0; i < cleaned.Length; i++)
            {
                char c = cleaned[i];
                if (i > 0 && char.IsUpper(c) && cleaned[i - 1] != ' ')
                {
                    bool prevLower = char.IsLower(cleaned[i - 1]);
                    bool nextLower = (i + 1 < cleaned.Length) && char.IsLower(cleaned[i + 1]);
                    if (prevLower || nextLower)
                        sb.Append(' ');
                }
                sb.Append(c);
            }
            return sb.ToString();
        }

        private static string BuildMonogram(string displayName, string folder)
        {
            string[] words = displayName.Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
            if (words.Length >= 2)
            {
                char a = FirstAlnum(words[0]);
                char b = FirstAlnum(words[1]);
                if (a != '\0' && b != '\0')
                    return ("" + a + b).ToUpperInvariant();
            }

            var letters = new StringBuilder(2);
            for (int i = 0; i < folder.Length && letters.Length < 2; i++)
            {
                if (char.IsLetterOrDigit(folder[i]))
                    letters.Append(char.ToUpperInvariant(folder[i]));
            }
            return letters.Length > 0 ? letters.ToString() : "MD";
        }

        private static char FirstAlnum(string s)
        {
            for (int i = 0; i < s.Length; i++)
            {
                if (char.IsLetterOrDigit(s[i]))
                    return s[i];
            }
            return '\0';
        }
    }
}
