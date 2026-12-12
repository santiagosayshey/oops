# OOPS Local KSP Mod Fixes

Tracked log of local ModuleManager patches and mod workarounds applied outside this git repo (in KSP's `GameData/OOPS_Patches/`). All fixes are non-destructive so original mod files remain untouched and CKAN updates stay clean.

| Date | Mod & Symptom | Patch / Location | Change Applied | How to Revert |
|---|---|---|---|---|
| 2026-12-13 | **Minor Planets Expansion (`MPE`)** — Kopernicus startup popup (`Could not find built-in texture MinmusSnowBoulder / MinmusIceBoulder / MinmusBoulder` in `Flake.cfg`, `Havous.cfg`, `Kal.cfg`) | [MPE_MinmusBoulderFix.cfg](file:///mnt/c/Program%20Files%20(x86)/Steam/steamapps/common/Kerbal%20Space%20Program/GameData/OOPS_Patches/MPE_MinmusBoulderFix.cfg) | `@Kopernicus:NEEDS[MPE]:AFTER[MPE]` appends the missing ` [Diffuse]` suffix to `IceBoulder` and `SnowBoulder` `mainTex` / `bumpMap` on `Flake`, `Havous`, and `Kal`. | Delete `GameData/OOPS_Patches/MPE_MinmusBoulderFix.cfg` and restart KSP (ModuleManager auto-rebuilds its cache). |
