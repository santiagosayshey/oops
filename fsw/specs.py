"""Pure-stdlib stage capability specs, mission contracts, and verified fleet ground truth."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LaunchCapable:
    """Atmospheric launch capability and payload rating limits for a first-stage or SSTO actor."""

    max_payload_t: float
    min_payload_t: float = 0.0
    max_s1_vac_dv_ms: float = 3250.0
    min_lko_dv_ms: float = 3650.0
    s2_disposal_dv_ms: float = 120.0
    fairing_alt_km: float | None = 55.0
    hold_down_s: int = 2
    turn_start_vel: float | None = None


@dataclass(frozen=True)
class TransferCapable:
    """Orbital transfer capability for lunar, return, or interplanetary departure burns."""

    min_disposal_reserve_dv_ms: float = 100.0


@dataclass(frozen=True)
class DisposableCapable:
    """Controlled zero-debris disposal targets for an expendable upper stage."""

    default_pe_km: float = 15.0
    impact_pe_km: float = -15.0


@dataclass(frozen=True)
class RecoverableCapable:
    """Atmospheric recovery parameters for a reusable booster stage."""

    deorbit_burnoff_dv_ms: float = 400.0
    propulsive_trim_max_dv_ms: float = 50.0
    pe_km: float = 35.0
    target_lon_deg: float = -74.6
    deorbit_east_bias_deg: float = 0.8
    warp_alt_km: float = 75.0
    arm_chutes_alt_km: float = 5.0
    chute_parts: tuple[str, ...] = ()
    airbrake_part: str | None = None
    airbrake_max_temp_k: float = 1200.0
    leg_part: str | None = None
    deploy_legs: bool = False


@dataclass(frozen=True)
class DockingCapable:
    """Docking hardware and RCS posture for a rendezvous/docking actor."""

    port_part: str
    shielded: bool = False
    has_rcs: bool = True
    allow_crossfeed: bool = False


@dataclass(frozen=True)
class LanderCapable:
    """Airless landing, surface hopping, and KER-fallback Tsiolkovsky parameters."""

    max_surface_g: float
    touchdown_speed_ms: float = 0.5
    hop_touchdown_speed_ms: float = 0.6
    dry_mass_t: float = 0.0
    vac_isp_s: float = 0.0
    prop_density_t_per_unit: float = 0.005
    prop_resources: tuple[str, ...] = ("LiquidFuel", "Oxidizer")
    tank_parts: tuple[str, ...] = ()
    chute_part: str | None = None


@dataclass(frozen=True)
class ReentryCapable:
    """Calibrated atmospheric deorbit, SM-separation bias, and landing configuration."""

    profile: str = "capsule"
    pe_km: float = 24.0
    target_lon_deg: float | None = -66.0
    dry_bias_deg: float = 0.0
    wet_bias_deg: float = 0.0
    full_sm_prop_mass_t: float = 0.0
    sm_prop_resources: tuple[str, ...] = ()
    heat_shield_part: str | None = None
    chute_parts: tuple[str, ...] = ()
    arm_chutes_alt_km: float = 5.0
    warp_alt_km: float = 95.0
    science_box_count: int = 0
    retract_antennas: bool = True


@dataclass(frozen=True)
class ScienceCapable:
    """Declarative science instruments, shielded bays, vacuum-only booms, and ScienceBox capacity."""

    experiments: tuple[str, ...] = ()
    bay_experiments: tuple[str, ...] = ()
    bay_parts: tuple[str, ...] = ()
    vacuum_experiments: tuple[str, ...] = ()
    science_boxes: int = 0
    box_parts: tuple[str, ...] = ("ScienceBox", "restock-sciencebox-stack-1")


@dataclass(frozen=True)
class SpaceplaneCapable:
    """Fleet class binding and heavy-gross threshold for an SSTO spaceplane."""

    fleet_class_name: str
    heavy_mass_t: float = 160.0


@dataclass(frozen=True)
class StageSpec:
    """Declarative hardware and capability specification for one physical stage (`1 actor = 1 stage`)."""

    name: str
    control_part: str | None = None
    fallback_probe_part: str | None = None
    engine_part: str | None = None
    engine_parent: str | None = None
    interstage_decoupler: str | None = None
    decoupler_neighbor: str | None = None
    marker_parts: tuple[str, ...] = ()
    deploy_parent_parts: tuple[str, ...] = ()
    fairing_part: str | None = None
    les_part: str | None = None
    les_alt_km: float | None = None
    wet_mass_t: float = 0.0
    dry_mass_t: float = 0.0
    launch: LaunchCapable | None = None
    transfer: TransferCapable | None = None
    disposable: DisposableCapable | None = None
    recoverable: RecoverableCapable | None = None
    docking: DockingCapable | None = None
    lander: LanderCapable | None = None
    reentry: ReentryCapable | None = None
    science: ScienceCapable | None = None
    spaceplane: SpaceplaneCapable | None = None
    is_ssto: bool = False

    def __post_init__(self) -> None:
        if self.spaceplane is not None and not self.is_ssto:
            object.__setattr__(self, "is_ssto", True)

    def identity_parts(self) -> tuple[str, ...]:
        """Return unambiguous KSP part names identifying this stage's presence on a vessel."""
        if self.marker_parts:
            return tuple(dict.fromkeys(self.marker_parts))
        return tuple(
            dict.fromkeys(p for p in (self.control_part, self.fallback_probe_part, self.engine_part) if p)
        )

    def all_part_names(self) -> frozenset[str]:
        """Return every KSP part name literal referenced by this stage and its capabilities."""
        parts: set[str] = set()
        for single in (
            self.control_part,
            self.fallback_probe_part,
            self.engine_part,
            self.engine_parent,
            self.interstage_decoupler,
            self.decoupler_neighbor,
            self.fairing_part,
            self.les_part,
        ):
            if single:
                parts.add(single)
        parts.update(p for p in self.marker_parts if p)
        parts.update(p for p in self.deploy_parent_parts if p)
        if self.recoverable is not None:
            parts.update(p for p in self.recoverable.chute_parts if p)
            if self.recoverable.airbrake_part:
                parts.add(self.recoverable.airbrake_part)
            if self.recoverable.leg_part:
                parts.add(self.recoverable.leg_part)
        if self.docking is not None and self.docking.port_part:
            parts.add(self.docking.port_part)
        if self.lander is not None:
            parts.update(p for p in self.lander.tank_parts if p)
            if self.lander.chute_part:
                parts.add(self.lander.chute_part)
        if self.reentry is not None:
            if self.reentry.heat_shield_part:
                parts.add(self.reentry.heat_shield_part)
            parts.update(p for p in self.reentry.chute_parts if p)
        if self.science is not None:
            parts.update(p for p in self.science.bay_parts if p)
        return frozenset(parts)


@dataclass(frozen=True)
class MissionContract:
    """Declarative mission-to-craft contract verified offline by linters and logged at launch."""

    craft: str
    stages: tuple[StageSpec, ...]
    crew: tuple[int, int] = (0, 0)
    body: str = "Kerbin"
    extra_lv_dv_ms: float = 0.0
    allow_orbital_s1: bool = False
    require_suborbital_s1: bool = True

    @property
    def min_crew(self) -> int:
        """Return minimum required crew count."""
        return int(self.crew[0])

    @property
    def max_crew(self) -> int:
        """Return maximum allowed crew count."""
        return int(self.crew[1])

    @property
    def launch_stage(self) -> StageSpec | None:
        """Return the primary LaunchCapable stage, or None for orbital/child-only contracts."""
        for st in self.stages:
            if st.launch is not None:
                return st
        return None

    @property
    def lv_stages(self) -> tuple[StageSpec, ...]:
        """Return the launch-vehicle stages (S1 + booster upper stage(s), or solo SSTO)."""
        launch_idx: int | None = None
        for idx, st in enumerate(self.stages):
            if st.launch is not None:
                launch_idx = idx
                break
        if launch_idx is None:
            return ()
        first = self.stages[launch_idx]
        if first.is_ssto:
            return (first,)
        lv: list[StageSpec] = [first]
        for st in self.stages[launch_idx + 1 :]:
            is_upper_booster = (
                (st.disposable is not None or st.recoverable is not None)
                and st.reentry is None
                and st.lander is None
                and st.docking is None
            )
            if is_upper_booster:
                lv.append(st)
            else:
                break
        return tuple(lv)

    @property
    def payload_stages(self) -> tuple[StageSpec, ...]:
        """Return all non-LV payload stages in the contract."""
        lv_ids = {id(st) for st in self.lv_stages}
        return tuple(st for st in self.stages if id(st) not in lv_ids)

    @property
    def expected_payload_wet_mass_t(self) -> float:
        """Return nominal wet mass (t) summed across payload stages."""
        return round(sum(st.wet_mass_t for st in self.payload_stages), 3)

    @property
    def total_wet_mass_t(self) -> float:
        """Return nominal wet mass (t) summed across all contract stages."""
        return round(sum(st.wet_mass_t for st in self.stages), 3)

    def stage_by_name(self, name: str) -> StageSpec | None:
        """Look up a stage in this contract by case-insensitive name."""
        needle = name.strip().lower()
        for st in self.stages:
            if st.name.strip().lower() == needle:
                return st
        return None

    def summary(self) -> str:
        """Return a concise single-line contract summary for mission launch logs."""
        names = ", ".join(st.name for st in self.stages) or "(none)"
        return (
            f"{self.craft} | {self.body} | crew {self.min_crew}..{self.max_crew} | "
            f"stages=[{names}]"
        )


def compute_sm_sep_bias_deg(reentry: ReentryCapable, live_prop_mass_t: float) -> float:
    """Interpolate SM-separation longitude bias (deg) from dry to wet propellant mass, clamped to [dry, wet]."""
    if reentry.full_sm_prop_mass_t <= 0.0:
        return float(reentry.dry_bias_deg)
    frac = max(0.0, min(1.0, float(live_prop_mass_t) / float(reentry.full_sm_prop_mass_t)))
    return float(reentry.dry_bias_deg) + (float(reentry.wet_bias_deg) - float(reentry.dry_bias_deg)) * frac


# --- Verified Gen-2 Launch Vehicle Stage Specs (dot-normalized KSP part names) ---

HYPERION_1_S1 = StageSpec(
    name="Hyperion 1 S1",
    engine_part="cryoengine-compsognathus-1",
    engine_parent="EnginePlate1p5",
    marker_parts=("cryoengine-compsognathus-1", "Size1p5.Tank.04", "R8winglet"),
    wet_mass_t=18.548,
    dry_mass_t=4.425,
    launch=LaunchCapable(max_payload_t=4.0, min_payload_t=0.0, max_s1_vac_dv_ms=3250.0),
)
HYPERION_1_S2 = StageSpec(
    name="Hyperion 1 S2",
    control_part="probeCoreOcto2.v2",
    engine_part="cryoengine-buzzard-1",
    engine_parent="EnginePlate1p5",
    interstage_decoupler="EnginePlate1p5",
    decoupler_neighbor="Size1p5.Tank.03",
    marker_parts=("cryoengine-buzzard-1", "restock-service-bay-1875-1", "Size1p5.Tank.03"),
    deploy_parent_parts=("restock-service-bay-1875-1",),
    fairing_part="fairingSize1p5",
    wet_mass_t=5.854,
    dry_mass_t=2.323,
    disposable=DisposableCapable(),
)
HYPERION_1: tuple[StageSpec, StageSpec] = (HYPERION_1_S1, HYPERION_1_S2)

ATLAS_1_S1 = StageSpec(
    name="Atlas 1 S1",
    engine_part="cryoengine-allosaur-1",
    engine_parent="Rockomax64.BW",
    marker_parts=("cryoengine-allosaur-1", "winglet3"),
    wet_mass_t=64.228,
    dry_mass_t=14.014,
    launch=LaunchCapable(max_payload_t=6.0, min_payload_t=0.0, max_s1_vac_dv_ms=3250.0),
)
ATLAS_1_S2 = StageSpec(
    name="Atlas 1 S2",
    control_part="probeCoreOcto2.v2",
    engine_part="cryoengine-harrier-1",
    engine_parent="EnginePlate2",
    interstage_decoupler="EnginePlate2",
    decoupler_neighbor="Rockomax16.BW",
    marker_parts=("cryoengine-harrier-1", "Rockomax32.BW", "service-tank-25"),
    deploy_parent_parts=("service-tank-25",),
    fairing_part="fairingSize2",
    wet_mass_t=29.447,
    dry_mass_t=7.478,
    transfer=TransferCapable(),
    disposable=DisposableCapable(),
)
ATLAS_1: tuple[StageSpec, StageSpec] = (ATLAS_1_S1, ATLAS_1_S2)

ATLAS_2_S1 = StageSpec(
    name="Atlas 2 S1",
    engine_part="cryoengine-allosaur-1",
    engine_parent="Rockomax64.BW",
    marker_parts=("cryoengine-allosaur-1", "winglet3"),
    wet_mass_t=64.228,
    dry_mass_t=14.014,
    launch=LaunchCapable(max_payload_t=27.0, min_payload_t=0.0, max_s1_vac_dv_ms=3250.0),
)
ATLAS_2_S2 = StageSpec(
    name="Atlas 2 S2",
    control_part="probeStackLarge",
    fallback_probe_part="probeCoreOcto2.v2",
    engine_part="cryoengine-iguanodon-1",
    engine_parent="EnginePlate2",
    interstage_decoupler="EnginePlate2",
    decoupler_neighbor="Rockomax16.BW",
    marker_parts=("cryoengine-iguanodon-1", "service-tank-25"),
    deploy_parent_parts=("service-tank-25",),
    fairing_part="fairingSize2",
    wet_mass_t=45.176,
    dry_mass_t=10.654,
    transfer=TransferCapable(),
    disposable=DisposableCapable(),
)
ATLAS_2: tuple[StageSpec, StageSpec] = (ATLAS_2_S1, ATLAS_2_S2)

KRONOS_1_S1 = StageSpec(
    name="Kronos 1 S1",
    engine_part="nflv-engine-ar1c-1",
    engine_parent="Size3LargeTank",
    marker_parts=("nflv-engine-ar1c-1", "Size3LargeTank"),
    wet_mass_t=175.900,
    dry_mass_t=31.900,
    launch=LaunchCapable(max_payload_t=57.0, min_payload_t=0.0, max_s1_vac_dv_ms=3250.0),
)
KRONOS_1_S2 = StageSpec(
    name="Kronos 1 S2",
    control_part="restock-drone-core-375-1",
    fallback_probe_part="probeCoreOcto2.v2",
    engine_part="cryoengine-vulture-1",
    engine_parent="EnginePlate3",
    interstage_decoupler="EnginePlate3",
    decoupler_neighbor="Size3SmallTank",
    marker_parts=("cryoengine-vulture-1", "service-tank-375", "Size3MediumTank", "Size3SmallTank"),
    deploy_parent_parts=("service-tank-375",),
    fairing_part="fairingSize3",
    wet_mass_t=61.651,
    dry_mass_t=16.144,
    transfer=TransferCapable(),
    disposable=DisposableCapable(),
)
KRONOS_1: tuple[StageSpec, StageSpec] = (KRONOS_1_S1, KRONOS_1_S2)

KRONOS_2_S1 = StageSpec(
    name="Kronos 2 S1",
    engine_part="nflv-engine-ar1c-1",
    engine_parent="Size3LargeTank",
    marker_parts=("nflv-engine-ar1c-1", "Size3LargeTank"),
    wet_mass_t=175.900,
    dry_mass_t=31.900,
    launch=LaunchCapable(max_payload_t=42.0, min_payload_t=0.0, max_s1_vac_dv_ms=3250.0),
)
KRONOS_2_S2 = StageSpec(
    name="Kronos 2 S2",
    control_part="restock-drone-core-375-1",
    engine_part="liquidEngine2-2.v2",
    engine_parent="EnginePlate3",
    interstage_decoupler="EnginePlate3",
    decoupler_neighbor="oops-alr-375",
    marker_parts=("liquidEngine2-2.v2", "Size3SmallTank"),
    deploy_parent_parts=("Tube3", "Size3SmallTank", "RCSTank1-2", "restock-drone-core-375-1"),
    fairing_part="fairingSize3",
    wet_mass_t=60.360,
    dry_mass_t=22.360,
    recoverable=RecoverableCapable(
        deorbit_burnoff_dv_ms=400.0,
        propulsive_trim_max_dv_ms=50.0,
        pe_km=35.0,
        target_lon_deg=-74.6,
        warp_alt_km=75.0,
        arm_chutes_alt_km=5.0,
        chute_parts=("oops-prs-radial-2",),
        airbrake_part="airbrake1",
        airbrake_max_temp_k=1200.0,
        leg_part="oops-alr-375",
        deploy_legs=True,
    ),
)
KRONOS_2: tuple[StageSpec, StageSpec] = (KRONOS_2_S1, KRONOS_2_S2)

TITAN_2_S1 = StageSpec(
    name="Titan 2 S1",
    engine_part="cryoengine-vesuvius-1",
    engine_parent="nflv-cluster-mount-lower-5-4",
    marker_parts=("nflv-cluster-mount-lower-5-4", "nflv-fueltank-5-1", "nflv-fueltank-5-4", "Clydesdale"),
    wet_mass_t=509.091,
    dry_mass_t=94.399,
    launch=LaunchCapable(max_payload_t=150.0, min_payload_t=55.0, max_s1_vac_dv_ms=3250.0),
)
TITAN_2_S2 = StageSpec(
    name="Titan 2 S2",
    control_part="nflv-drone-core-5-1",
    engine_part="cryoengine-vesuvius-1",
    engine_parent="nflv-cluster-mount-upper-5-3",
    interstage_decoupler="nflv-decoupler-5-1",
    decoupler_neighbor="nflv-cluster-mount-upper-5-3",
    marker_parts=("nflv-drone-core-5-1", "nflv-cluster-mount-upper-5-3"),
    deploy_parent_parts=("nflv-cargo-tube-5-1", "RCSTank1-2", "nflv-drone-core-5-1", "nflv-fueltank-5-2"),
    fairing_part="nflv-fairing-5-1",
    wet_mass_t=113.05,
    dry_mass_t=37.79,
    recoverable=RecoverableCapable(
        deorbit_burnoff_dv_ms=400.0,
        propulsive_trim_max_dv_ms=200.0,
        pe_km=35.0,
        target_lon_deg=-74.6,
        warp_alt_km=75.0,
        arm_chutes_alt_km=5.0,
        chute_parts=("oops-prs-radial-2",),
        airbrake_part="airbrake1",
        airbrake_max_temp_k=1200.0,
        leg_part="oops-alr-500",
        deploy_legs=True,
    ),
)
TITAN_2: tuple[StageSpec, StageSpec] = (TITAN_2_S1, TITAN_2_S2)

# --- Verified Active Spacecraft & Spaceplane Stage Specs ---

ATHENA_3_SM = StageSpec(
    name="Athena 3 SM",
    control_part="command-25-1",
    fallback_probe_part="probeStackSmall",
    engine_part="cryoengine-pavonis-1",
    engine_parent=None,
    interstage_decoupler="Decoupler.2",
    decoupler_neighbor="HeatShield2",
    marker_parts=("cryoengine-pavonis-1", "hydrogen-25-2"),
    deploy_parent_parts=("hydrogen-25-2",),
    wet_mass_t=9.703,
    dry_mass_t=3.243,
    transfer=TransferCapable(min_disposal_reserve_dv_ms=0.0),
    docking=DockingCapable(port_part="dockingPort2", shielded=False, has_rcs=True),
)
ATHENA_3_CM = StageSpec(
    name="Athena 3 CM",
    control_part="command-25-1",
    fallback_probe_part="probeStackSmall",
    marker_parts=("command-25-1", "HeatShield2"),
    deploy_parent_parts=("command-25-1",),
    les_part="LaunchEscapeSystem",
    les_alt_km=60.0,
    wet_mass_t=5.876,
    dry_mass_t=4.186,
    docking=DockingCapable(port_part="dockingPort2", shielded=False, has_rcs=True),
    reentry=ReentryCapable(
        profile="capsule",
        pe_km=24.0,
        target_lon_deg=-66.0,
        dry_bias_deg=2.0,
        wet_bias_deg=8.0,
        full_sm_prop_mass_t=6.4605,
        sm_prop_resources=("LqdHydrogen", "Oxidizer"),
        heat_shield_part="HeatShield2",
        chute_parts=("oops-prs-inline-125",),
        arm_chutes_alt_km=5.0,
        warp_alt_km=95.0,
        science_box_count=2,
        retract_antennas=True,
    ),
)
ATHENA_3: tuple[StageSpec, StageSpec] = (ATHENA_3_SM, ATHENA_3_CM)

PHOEBE_3_DESCENT = StageSpec(
    name="Phoebe 3 Descent",
    control_part="mk1-3pod",
    fallback_probe_part="probeCoreOcto2.v2",
    engine_part="liquidEngine3.v2",
    engine_parent="EnginePlate2",
    interstage_decoupler="EnginePlate2",
    decoupler_neighbor="Rockomax8BW",
    marker_parts=("Rockomax8BW", "CargoStorageUnit", "restock-leg-2-rigid"),
    wet_mass_t=14.288,
    dry_mass_t=4.288,
    lander=LanderCapable(
        max_surface_g=2.0,
        touchdown_speed_ms=0.5,
        hop_touchdown_speed_ms=0.6,
        dry_mass_t=4.288,
        vac_isp_s=345.0,
        prop_density_t_per_unit=0.005,
        tank_parts=("Rockomax8BW", "fuelTankSmall", "restock-fueltank-sphere-125-1"),
    ),
)
PHOEBE_3_ASCENT = StageSpec(
    name="Phoebe 3 Ascent",
    control_part="mk1-3pod",
    fallback_probe_part="probeCoreOcto2.v2",
    engine_part="liquidEngine3.v2",
    engine_parent="EnginePlate1p5",
    interstage_decoupler="EnginePlate1p5",
    decoupler_neighbor="Size1p5.Tank.01",
    marker_parts=("mk1-3pod", "Size1p5.Tank.02", "Size1p5.Tank.01"),
    deploy_parent_parts=("Size1p5.Tank.02",),
    wet_mass_t=7.763,
    dry_mass_t=4.463,
    docking=DockingCapable(port_part="dockingPort2", shielded=False, has_rcs=True),
    lander=LanderCapable(
        max_surface_g=2.0,
        dry_mass_t=4.463,
        vac_isp_s=345.0,
        prop_density_t_per_unit=0.005,
        tank_parts=("Size1p5.Tank.02", "Size1p5.Tank.01"),
    ),
)
PHOEBE_3: tuple[StageSpec, StageSpec] = (PHOEBE_3_DESCENT, PHOEBE_3_ASCENT)

PHOEBE_4 = StageSpec(
    name="Phoebe 4",
    control_part="oops-mk3-lander",
    fallback_probe_part="probeStackSmall",
    engine_part="liquidEngine3.v2",
    marker_parts=("oops-mk3-lander",),
    wet_mass_t=44.220,
    dry_mass_t=21.820,
    docking=DockingCapable(port_part="dockingPort2", shielded=False, has_rcs=True),
    lander=LanderCapable(
        max_surface_g=0.45,
        touchdown_speed_ms=0.5,
        hop_touchdown_speed_ms=0.6,
        dry_mass_t=21.820,
        vac_isp_s=345.0,
        prop_density_t_per_unit=0.005,
        tank_parts=("oops-alr-375", "externalTankToroid"),
    ),
    science=ScienceCapable(
        experiments=(
            "crewReport",
            "telemetryReport",
            "mobileMaterialsLab",
            "mysteryGoo",
            "temperatureScan",
            "barometerScan",
            "gravityScan",
            "seismicScan",
            "atmosphereAnalysis",
        ),
        science_boxes=2,
    ),
)

ODYSSEUS_1 = StageSpec(
    name="Odysseus 1",
    control_part="nflv-drone-core-5-1",
    engine_part="ntr-gc-25-2",
    marker_parts=("ntr-gc-25-2", "sspx-lab-5-1", "sspx-habitation-5-1"),
    deploy_parent_parts=("sspx-habitation-5-1", "Tube4"),
    wet_mass_t=97.970,
    dry_mass_t=67.360,
    transfer=TransferCapable(min_disposal_reserve_dv_ms=0.0),
    docking=DockingCapable(
        port_part="sspx-docking-125-1",
        shielded=True,
        has_rcs=True,
        allow_crossfeed=False,
    ),
    science=ScienceCapable(
        experiments=(
            "crewReport",
            "telemetryReport",
            "sspxTelescopeObservation",
            "fftParticleDetector",
            "magnetometer",
            "mobileMaterialsLab",
            "mysteryGoo",
            "temperatureScan",
            "barometerScan",
            "gravityScan",
            "seismicScan",
            "atmosphereAnalysis",
        ),
        bay_experiments=(
            "mobileMaterialsLab",
            "mysteryGoo",
            "temperatureScan",
            "barometerScan",
            "gravityScan",
            "seismicScan",
            "atmosphereAnalysis",
        ),
        bay_parts=("ServiceBay.250.v2",),
        vacuum_experiments=("magnetometer",),
        science_boxes=2,
    ),
)

ARES_3_DESCENT = StageSpec(
    name="Ares 3 Descent",
    control_part="probeStackSmall",
    engine_part="liquidEngine3.v2",
    engine_parent="EnginePlate2",
    interstage_decoupler="EnginePlate2",
    decoupler_neighbor="oops-alr-250",
    marker_parts=("oops-alr-250", "Rockomax8BW", "liquidEngine3.v2"),
    wet_mass_t=5.795,
    dry_mass_t=1.795,
    lander=LanderCapable(
        max_surface_g=0.6,
        touchdown_speed_ms=1.0,
        dry_mass_t=5.137,
        vac_isp_s=345.0,
        prop_density_t_per_unit=0.005,
        tank_parts=("Rockomax8BW",),
        chute_part="oops-prs-radial-1",
    ),
)
ARES_3_ASCENT = StageSpec(
    name="Ares 3 Ascent",
    control_part="probeStackSmall",
    engine_part="liquidEngineMini.v2",
    engine_parent="EnginePlate1p5",
    interstage_decoupler="EnginePlate1p5",
    decoupler_neighbor="Size1p5.Tank.01",
    marker_parts=("liquidEngineMini.v2", "Size1p5.Tank.01", "commDish"),
    deploy_parent_parts=("Size1p5.Tank.01",),
    wet_mass_t=2.702,
    dry_mass_t=0.802,
    launch=LaunchCapable(
        max_payload_t=1.0,
        min_payload_t=0.0,
        max_s1_vac_dv_ms=3250.0,
        min_lko_dv_ms=1300.0,
        fairing_alt_km=None,
        hold_down_s=0,
    ),
    transfer=TransferCapable(min_disposal_reserve_dv_ms=0.0),
    lander=LanderCapable(
        max_surface_g=0.6,
        dry_mass_t=1.442,
        vac_isp_s=320.0,
        prop_density_t_per_unit=0.005,
        tank_parts=("Size1p5.Tank.01", "Size1p5.Size1.Adapter.02"),
    ),
)
ARES_3_CAPSULE = StageSpec(
    name="Ares 3 Capsule",
    control_part="probeStackSmall",
    interstage_decoupler="Decoupler.1",
    decoupler_neighbor="HeatShield1",
    marker_parts=("HeatShield1", "restock-sciencebox-stack-1"),
    wet_mass_t=0.640,
    dry_mass_t=0.440,
    reentry=ReentryCapable(
        profile="capsule",
        pe_km=32.0,
        target_lon_deg=None,
        heat_shield_part="HeatShield1",
        chute_parts=("parachuteSingle",),
        arm_chutes_alt_km=5.0,
        warp_alt_km=120.0,
        science_box_count=1,
        retract_antennas=True,
    ),
)
ARES_3: tuple[StageSpec, StageSpec, StageSpec] = (
    ARES_3_DESCENT,
    ARES_3_ASCENT,
    ARES_3_CAPSULE,
)

M1_PAYLOAD_1 = StageSpec(
    name="Helios 2 M1 Payload 1",
    control_part="HECS2.ProbeCore",
    engine_part="liquidEngineMini.v2",
    marker_parts=("HECS2.ProbeCore", "science.module", "liquidEngineMini.v2"),
    deploy_parent_parts=("HECS2.ProbeCore", "science.module"),
    wet_mass_t=2.113,
    dry_mass_t=1.153,
    transfer=TransferCapable(min_disposal_reserve_dv_ms=0.0),
    docking=DockingCapable(port_part="dockingPort2", shielded=False, has_rcs=True),
)

M1_PAYLOAD_2_SM = StageSpec(
    name="Helios 2 M1 Payload 2 SM",
    control_part="mk1pod.v2",
    fallback_probe_part="probeStackSmall",
    engine_part="liquidEngine3.v2",
    interstage_decoupler="Decoupler.1",
    decoupler_neighbor="HeatShield1",
    marker_parts=("liquidEngine3.v2", "fuelTank.long", "cargoContainer"),
    deploy_parent_parts=("cargoContainer",),
    wet_mass_t=7.620,
    dry_mass_t=1.800,
    transfer=TransferCapable(min_disposal_reserve_dv_ms=0.0),
    docking=DockingCapable(port_part="dockingPort3", shielded=False, has_rcs=True),
)
M1_PAYLOAD_2_CAPSULE = StageSpec(
    name="Helios 2 M1 Payload 2 Capsule",
    control_part="mk1pod.v2",
    fallback_probe_part="probeStackSmall",
    interstage_decoupler="Decoupler.1",
    decoupler_neighbor="HeatShield1",
    marker_parts=("mk1pod.v2", "HeatShield1", "oops-prs-inline-125"),
    wet_mass_t=1.528,
    dry_mass_t=1.238,
    reentry=ReentryCapable(
        profile="capsule",
        pe_km=32.0,
        target_lon_deg=None,
        heat_shield_part="HeatShield1",
        chute_parts=("oops-prs-inline-125",),
        arm_chutes_alt_km=5.0,
        warp_alt_km=120.0,
        science_box_count=0,
        retract_antennas=True,
    ),
)
M1_PAYLOAD_2: tuple[StageSpec, StageSpec] = (M1_PAYLOAD_2_SM, M1_PAYLOAD_2_CAPSULE)

OLYMPUS_M03_M02 = StageSpec(
    name="Olympus M03+M02",
    marker_parts=(
        "sspx-core-375-1",
        "sspx-hub-25-1",
        "sspx-aquaculture-375-1",
        "sspx-greenhouse-375-1",
        "sspx-habitation-375-3",
    ),
    wet_mass_t=85.870,
    dry_mass_t=62.820,
    docking=DockingCapable(
        port_part="restock-docking-375-1",
        shielded=False,
        has_rcs=True,
        allow_crossfeed=True,
    ),
)

OLYMPUS_MODULE = StageSpec(
    name="Olympus Module",
    marker_parts=("probeStackLarge", "dockingPortLarge", "restock-docking-375-1"),
)

OLYMPUS_CRV6 = StageSpec(
    name="Olympus CRV-6",
    control_part="command-mk4-1",
    fallback_probe_part="probeStackSmall",
    engine_part="engine-rocket-pack-2",
    marker_parts=("command-mk4-1", "engine-rocket-pack-2"),
    les_part="LaunchEscapeSystem",
    les_alt_km=60.0,
    wet_mass_t=14.860,
    dry_mass_t=10.540,
    transfer=TransferCapable(min_disposal_reserve_dv_ms=0.0),
    docking=DockingCapable(port_part="dockingPort2", shielded=False, has_rcs=True, allow_crossfeed=False),
    reentry=ReentryCapable(
        profile="capsule",
        pe_km=24.0,
        target_lon_deg=-66.0,
        dry_bias_deg=0.0,
        wet_bias_deg=0.0,
        full_sm_prop_mass_t=0.0,
        sm_prop_resources=(),
        heat_shield_part="HeatShield3",
        chute_parts=("oops-prs-inline-125", "oops-prs-radial-1"),
        arm_chutes_alt_km=5.0,
        warp_alt_km=95.0,
        science_box_count=0,
        retract_antennas=False,
    ),
)

APHRODITE_1_ORBITER = StageSpec(
    name="Aphrodite 1 Orbiter",
    control_part="probeStackLarge",
    engine_part="liquidEngine3.v2",
    engine_parent="EnginePlate2",
    interstage_decoupler="EnginePlate2",
    decoupler_neighbor="Rockomax32.BW",
    marker_parts=(
        "RelayAntenna100",
        "scansat-sar-paz-1",
        "scansat-resources-mise-1",
        "scansat-recon-worldview-3-1",
    ),
    deploy_parent_parts=("Rockomax32.BW",),
    wet_mass_t=21.903,
    dry_mass_t=5.903,
    transfer=TransferCapable(min_disposal_reserve_dv_ms=0.0),
    docking=DockingCapable(port_part="dockingPort2", shielded=False, has_rcs=False, allow_crossfeed=False),
)
APHRODITE_1_DEORBIT = StageSpec(
    name="Aphrodite 1 Deorbit",
    control_part="probeStackSmall",
    engine_part="microEngine.v2",
    marker_parts=("microEngine.v2", "externalTankToroid"),
    wet_mass_t=0.397,
    dry_mass_t=0.097,
    disposable=DisposableCapable(default_pe_km=65.0, impact_pe_km=65.0),
)
APHRODITE_1_LANDER = StageSpec(
    name="Aphrodite 1 Lander",
    control_part="probeStackSmall",
    interstage_decoupler="Decoupler.1",
    decoupler_neighbor="HeatShield1",
    marker_parts=("probeStackSmall", "HeatShield1", "ServiceBay.125.v2"),
    wet_mass_t=0.780,
    dry_mass_t=0.580,
    reentry=ReentryCapable(
        profile="capsule",
        pe_km=65.0,
        target_lon_deg=None,
        heat_shield_part="HeatShield1",
        chute_parts=("parachuteSingle",),
        arm_chutes_alt_km=15.0,
        warp_alt_km=115.0,
        science_box_count=0,
        retract_antennas=False,
    ),
)
APHRODITE_1: tuple[StageSpec, StageSpec, StageSpec] = (
    APHRODITE_1_ORBITER,
    APHRODITE_1_DEORBIT,
    APHRODITE_1_LANDER,
)

HELIOS_1 = StageSpec(
    name="Helios 1",
    control_part="mk2Cockpit.Standard",
    fallback_probe_part="mk2DroneCore",
    engine_part="nfa-multimodal-125-1",
    marker_parts=("mk2DroneCore", "mk2Cockpit.Standard", "nfa-multimodal-125-1"),
    wet_mass_t=35.573,
    dry_mass_t=15.253,
    launch=LaunchCapable(max_payload_t=2.0, min_payload_t=0.0, fairing_alt_km=None, hold_down_s=0),
    docking=DockingCapable(port_part="mk2DockingPort", shielded=True, has_rcs=True),
    reentry=ReentryCapable(
        profile="spaceplane",
        pe_km=34.0,
        target_lon_deg=-79.5,
        warp_alt_km=72.0,
        retract_antennas=True,
    ),
    spaceplane=SpaceplaneCapable(fleet_class_name="Helios1", heavy_mass_t=32.0),
)

HELIOS_2 = StageSpec(
    name="Helios 2",
    control_part="mk4cockpit-1",
    fallback_probe_part="mk4drone-1",
    engine_part="nfa-multimodal-25-2",
    marker_parts=("mk4drone-1", "mk4cockpit-1", "mk4nose-docking", "nfa-multimodal-25-2"),
    deploy_parent_parts=("mk4servicebay-1",),
    wet_mass_t=215.000,
    dry_mass_t=88.160,
    launch=LaunchCapable(max_payload_t=40.0, min_payload_t=0.0, fairing_alt_km=None, hold_down_s=0),
    docking=DockingCapable(port_part="mk4nose-docking", shielded=True, has_rcs=True),
    reentry=ReentryCapable(
        profile="spaceplane",
        pe_km=34.0,
        target_lon_deg=-79.5,
        chute_parts=("oops-prs-radial-2",),
        warp_alt_km=72.0,
        retract_antennas=True,
    ),
    science=ScienceCapable(
        bay_experiments=(
            "atmosphereAnalysis",
            "temperatureScan",
            "barometerScan",
            "seismicScan",
            "gravityScan",
            "mysteryGoo",
            "mobileMaterialsLab",
            "magnetometer",
        ),
        bay_parts=("mk4cargo-2",),
        vacuum_experiments=("magnetometer",),
    ),
    spaceplane=SpaceplaneCapable(fleet_class_name="Helios2", heavy_mass_t=160.0),
)

PROMETHEUS_1 = StageSpec(
    name="Prometheus 1",
    control_part="nflv-drone-core-5-1",
    engine_part="cryoengine-fuji-1",
    engine_parent="oops-alr-500",
    marker_parts=("oops-alr-500", "cryoengine-fuji-1"),
    deploy_parent_parts=("nflv-cargo-tube-5-1",),
    wet_mass_t=403.276,
    dry_mass_t=93.170,
    is_ssto=True,
    launch=LaunchCapable(
        max_payload_t=90.0,
        min_payload_t=0.0,
        max_s1_vac_dv_ms=6500.0,
        min_lko_dv_ms=3650.0,
        fairing_alt_km=None,
        hold_down_s=2,
    ),
    recoverable=RecoverableCapable(
        deorbit_burnoff_dv_ms=150.0,
        chute_parts=(),
        airbrake_part="oops-af-500-fwd-l",
        airbrake_max_temp_k=2700.0,
        leg_part="oops-alr-500",
        deploy_legs=True,
    ),
)

CANONICAL_STAGES: tuple[StageSpec, ...] = (
    HYPERION_1_S1,
    HYPERION_1_S2,
    ATLAS_1_S1,
    ATLAS_1_S2,
    ATLAS_2_S1,
    ATLAS_2_S2,
    KRONOS_1_S1,
    KRONOS_1_S2,
    KRONOS_2_S1,
    KRONOS_2_S2,
    TITAN_2_S1,
    TITAN_2_S2,
    ATHENA_3_SM,
    ATHENA_3_CM,
    PHOEBE_3_DESCENT,
    PHOEBE_3_ASCENT,
    PHOEBE_4,
    ODYSSEUS_1,
    OLYMPUS_CRV6,
    HELIOS_1,
    HELIOS_2,
    PROMETHEUS_1,
)


def fleet_part_literals() -> frozenset[str]:
    """Return every KSP part name registered across all canonical fleet stage specs."""
    out: set[str] = set()
    for st in CANONICAL_STAGES:
        out.update(st.all_part_names())
    return frozenset(out)
