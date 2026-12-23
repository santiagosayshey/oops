using UnityEngine;

namespace OOPS.Parts
{
    /// <summary>
    /// Stock ModuleParachute whose role (Main / Drogue / Drag) is driven by the `parachuteRole` B9PartSwitch.
    /// B9 loads the immutable role fields below, then raises ModuleDataChanged; this module rewrites the
    /// SEMIDEPLOYED / DEPLOYED drag cubes in place and applies the player-tweakable defaults only on a real
    /// role change, so saved or tweaked opening pressure and altitude always survive a reload.
    /// </summary>
    public class ModuleOOPSParachute : ModuleParachute
    {
        private const float SemiCubeDepth = 3.5f;
        private const float FullCubeDepth = 5.5f;

        // Persistent so a saved craft already carries its own role before B9PartSwitch re-activates it
        [KSPField(isPersistant = true)] public string roleId = "Main";
        [KSPField(isPersistant = true)] public string appliedRoleId = "";

        [KSPField] public bool groundOnly = false;
        [KSPField] public float defaultMinAirPressure = 0.04f;
        [KSPField] public float defaultDeployAltitude = 1000f;
        [KSPField] public float semiDragArea = 20f;
        [KSPField] public float semiDragCd = 10.5f;
        [KSPField] public float fullDragArea = 56f;
        [KSPField] public float fullDragCd = 25f;
        [KSPField] public float roleRiserLength = 12.5f;
        [KSPField] public float roleCanopyRadius = 4.2f;

        private bool _tweakablesPending;

        protected override bool PassedAdditionalDeploymentChecks()
        {
            return !groundOnly || (vessel != null && vessel.LandedOrSplashed);
        }

        public override void OnStart(StartState state)
        {
            base.OnStart(state);
            ApplyRole();
        }

        [KSPEvent(guiActive = false, guiActiveEditor = false)]
        public void ModuleDataChanged(BaseEventDetails data)
        {
            ApplyRole();
        }

        public override string GetInfo()
        {
            string info = base.GetInfo();
            return groundOnly
                ? info + "\n<b>Ground-Only Drag Chute:</b> Deploys on touchdown"
                : info;
        }

        private void ApplyRole()
        {
            if (part == null || (part.partInfo != null && part.partInfo.partPrefab == part))
                return;

            ApplyDragCubes();

            ModuleOOPSParachuteHousing housing = part.FindModuleImplementing<ModuleOOPSParachuteHousing>();
            if (housing != null)
                housing.SyncFromParachuteRole(groundOnly, roleRiserLength, roleCanopyRadius);

            // B9PartSwitch briefly restores the prefab (Main) fields while it copies a part or swaps subtypes.
            // Settling the tweakables in LateUpdate means only the final role of the frame is ever applied.
            _tweakablesPending = true;
        }

        private void LateUpdate()
        {
            if (_tweakablesPending)
            {
                _tweakablesPending = false;
                ApplyTweakables();
            }
        }

        private void ApplyDragCubes()
        {
            if (part.DragCubes == null || part.DragCubes.Cubes == null)
                return;

            for (int i = 0; i < part.DragCubes.Cubes.Count; i++)
            {
                DragCube cube = part.DragCubes.Cubes[i];
                if (cube.Name == "SEMIDEPLOYED")
                    SetIsotropicCube(cube, semiDragArea, semiDragCd, SemiCubeDepth);
                else if (cube.Name == "DEPLOYED")
                    SetIsotropicCube(cube, fullDragArea, fullDragCd, FullCubeDepth);
            }

            // B9's PartModule.Load re-runs stock OnLoad, which resets the cube weights to PACKED
            if (HighLogic.LoadedSceneIsFlight)
            {
                bool full = deploymentState == deploymentStates.DEPLOYED;
                if (full || deploymentState == deploymentStates.SEMIDEPLOYED)
                {
                    part.DragCubes.SetCubeWeight("PACKED", 0f);
                    part.DragCubes.SetCubeWeight("SEMIDEPLOYED", full ? 0f : 1f);
                    part.DragCubes.SetCubeWeight("DEPLOYED", full ? 1f : 0f);
                    part.DragCubes.SetOcclusionMultiplier(0f);
                }
            }

            part.DragCubes.ForceUpdate(true, true, false);
            CalcBaseStats();
        }

        private static void SetIsotropicCube(DragCube cube, float area, float cd, float depth)
        {
            for (int f = 0; f < 6; f++)
            {
                cube.Area[f] = area;
                cube.Drag[f] = cd;
                cube.Depth[f] = depth;
            }
        }

        private void ApplyTweakables()
        {
            BaseField pressure = Fields["minAirPressureToOpen"];
            SetSliderMinimum(pressure.uiControlEditor, clampMinAirPressure);
            SetSliderMinimum(pressure.uiControlFlight, clampMinAirPressure);

            if (appliedRoleId != roleId)
            {
                minAirPressureToOpen = defaultMinAirPressure;
                deployAltitude = defaultDeployAltitude;
                appliedRoleId = roleId;
            }
            minAirPressureToOpen = Mathf.Max(minAirPressureToOpen, clampMinAirPressure);
        }

        private static void SetSliderMinimum(UI_Control control, float minimum)
        {
            UI_FloatRange slider = control as UI_FloatRange;
            if (slider != null)
                slider.minValue = minimum;
        }
    }
}
