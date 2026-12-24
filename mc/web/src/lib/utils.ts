import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

const MISSION_ACRONYMS = new Set([
  "LKO",
  "KSC",
  "MECO",
  "SECO",
  "SOI",
  "RCS",
  "SAS",
  "SSTO",
  "EVA",
  "LES",
  "FITH",
  "ALR",
  "PRS",
  "TWR",
  "DV",
  "VAB",
  "SPH",
  "IAF",
  "OM",
  "SM",
  "CM",
  "AP",
  "PE",
  "OOPS",
  "FT",
  "FT1",
  "FT2",
  "FT3",
  "FT1B",
  "FT2B",
  "S1",
  "S2",
  "S3",
]);
const MINOR_WORDS = new Set(["to", "of", "at", "in", "on", "for", "and", "or", "by", "from", "with", "via"]);

export function deduplicateMissionSlug(raw: string): string {
  const cleaned = raw.trim().replace(/^missions\//i, "").replace(/\.py$/i, "");
  if (!cleaned.includes("/")) return cleaned;
  const slashIdx = cleaned.indexOf("/");
  const folder = cleaned.slice(0, slashIdx);
  const stem = cleaned.slice(slashIdx + 1);
  const fl = folder.toLowerCase();
  const sl = stem.toLowerCase();
  if (fl === "archive" || fl === sl || sl.startsWith(`${fl}_`) || sl.startsWith(`${fl}-`)) {
    return stem;
  }
  return `${folder} ${stem}`;
}

export function formatMissionLabel(raw: string): string {
  const cleaned = deduplicateMissionSlug(raw);
  if (!cleaned) return "";
  const parts = cleaned.split(/[_\s]+/).filter(Boolean);
  return parts
    .map((word, idx) => {
      const upper = word.toUpperCase();
      const lower = word.toLowerCase();
      if (MISSION_ACRONYMS.has(upper) || /^(FT|M|F|S)\d+[A-Z]?$/i.test(word)) {
        return upper;
      }
      if (word.includes("-")) {
        return word
          .split("-")
          .map((seg) => {
            const segUp = seg.toUpperCase();
            if (MISSION_ACRONYMS.has(segUp) || /^(FT|M|F|S)\d+[A-Z]?$/i.test(seg)) return segUp;
            return seg ? seg[0].toUpperCase() + seg.slice(1).toLowerCase() : "";
          })
          .join("-");
      }
      if (idx > 0 && MINOR_WORDS.has(lower)) return lower;
      return lower[0].toUpperCase() + lower.slice(1);
    })
    .join(" ");
}

export function runDisplayName(run: { mission_name?: string | null; script: string }): string {
  const explicit = (run.mission_name ?? "").trim();
  if (explicit && !explicit.includes("/") && !explicit.includes("_")) {
    return explicit;
  }
  return formatMissionLabel(explicit || run.script);
}
