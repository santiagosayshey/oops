"""Single source of truth for KSP celestial body physical and operational constants."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BodySpec:
    """Operational orbital, physical, and atmospheric reference constants for a KSP celestial body."""

    name: str
    atmo_depth_km: float
    safe_warp_km: float
    default_orbit_km: float
    chute_arm_km: float | None = None
    chute_deploy_m: float | None = None
    reentry_pe_km: float | None = None
    parent: str | None = None
    surface_gravity: float = 0.0
    surface_pressure_atm: float = 0.0
    landable: bool = True
    radius_m: float = 0.0
    gravitational_parameter: float = 0.0

    @property
    def has_atmosphere(self) -> bool:
        """Return True if this body has a sensible atmosphere."""
        return self.atmo_depth_km > 0.0

    @property
    def thrust_pressure_atm(self) -> float:
        """Return surface atmospheric pressure clamped to [0, 1] atm for KSP engine thrust curves."""
        return min(1.0, max(0.0, self.surface_pressure_atm))

    @property
    def entry_warp_km(self) -> float | None:
        """Return pre-entry warp altitude (`atmo_depth_km + 25 km`), or None for airless bodies."""
        return self.atmo_depth_km + 25.0 if self.has_atmosphere else None


BODIES: dict[str, BodySpec] = {
    "sun": BodySpec(
        name="Sun",
        atmo_depth_km=0.0,
        safe_warp_km=1_500_000.0,
        default_orbit_km=1_000_000.0,
        parent=None,
        surface_gravity=17.1306,
        surface_pressure_atm=0.0,
        landable=False,
        radius_m=261_600_000.0,
        gravitational_parameter=1.1723328e18,
    ),
    "kerbin": BodySpec(
        name="Kerbin",
        atmo_depth_km=70.0,
        safe_warp_km=122.0,
        default_orbit_km=100.0,
        chute_arm_km=15.0,
        chute_deploy_m=2600.0,
        reentry_pe_km=36.0,
        parent="Sun",
        surface_gravity=9.80665,
        surface_pressure_atm=1.0,
        landable=True,
        radius_m=600_000.0,
        gravitational_parameter=3.5316e12,
    ),
    "mun": BodySpec(
        name="Mun",
        atmo_depth_km=0.0,
        safe_warp_km=62.0,
        default_orbit_km=30.0,
        parent="Kerbin",
        surface_gravity=1.63,
        surface_pressure_atm=0.0,
        landable=True,
        radius_m=200_000.0,
    ),
    "minmus": BodySpec(
        name="Minmus",
        atmo_depth_km=0.0,
        safe_warp_km=31.0,
        default_orbit_km=25.0,
        parent="Kerbin",
        surface_gravity=0.491,
        surface_pressure_atm=0.0,
        landable=True,
        radius_m=60_000.0,
    ),
    "duna": BodySpec(
        name="Duna",
        atmo_depth_km=50.0,
        safe_warp_km=102.0,
        default_orbit_km=70.0,
        chute_arm_km=15.0,
        chute_deploy_m=1500.0,
        reentry_pe_km=18.0,
        parent="Sun",
        surface_gravity=2.94,
        surface_pressure_atm=0.067,
        landable=True,
        radius_m=320_000.0,
    ),
    "ike": BodySpec(
        name="Ike",
        atmo_depth_km=0.0,
        safe_warp_km=52.0,
        default_orbit_km=25.0,
        parent="Duna",
        surface_gravity=1.10,
        surface_pressure_atm=0.0,
        landable=True,
        radius_m=130_000.0,
    ),
    "eve": BodySpec(
        name="Eve",
        atmo_depth_km=90.0,
        safe_warp_km=182.0,
        default_orbit_km=110.0,
        chute_arm_km=30.0,
        chute_deploy_m=3000.0,
        reentry_pe_km=65.0,
        parent="Sun",
        surface_gravity=16.7,
        surface_pressure_atm=5.0,
        landable=True,
        radius_m=700_000.0,
    ),
    "gilly": BodySpec(
        name="Gilly",
        atmo_depth_km=0.0,
        safe_warp_km=12.0,
        default_orbit_km=12.0,
        parent="Eve",
        surface_gravity=0.049,
        surface_pressure_atm=0.0,
        landable=True,
        radius_m=13_000.0,
    ),
    "moho": BodySpec(
        name="Moho",
        atmo_depth_km=0.0,
        safe_warp_km=102.0,
        default_orbit_km=40.0,
        parent="Sun",
        surface_gravity=2.70,
        surface_pressure_atm=0.0,
        landable=True,
        radius_m=250_000.0,
    ),
    "dres": BodySpec(
        name="Dres",
        atmo_depth_km=0.0,
        safe_warp_km=52.0,
        default_orbit_km=30.0,
        parent="Sun",
        surface_gravity=1.13,
        surface_pressure_atm=0.0,
        landable=True,
        radius_m=138_000.0,
    ),
    "jool": BodySpec(
        name="Jool",
        atmo_depth_km=200.0,
        safe_warp_km=402.0,
        default_orbit_km=250.0,
        parent="Sun",
        surface_gravity=7.85,
        surface_pressure_atm=15.0,
        landable=False,
        radius_m=6_000_000.0,
    ),
    "laythe": BodySpec(
        name="Laythe",
        atmo_depth_km=50.0,
        safe_warp_km=102.0,
        default_orbit_km=70.0,
        chute_arm_km=15.0,
        chute_deploy_m=2000.0,
        reentry_pe_km=30.0,
        parent="Jool",
        surface_gravity=7.85,
        surface_pressure_atm=0.60,
        landable=True,
        radius_m=500_000.0,
    ),
    "vall": BodySpec(
        name="Vall",
        atmo_depth_km=0.0,
        safe_warp_km=92.0,
        default_orbit_km=40.0,
        parent="Jool",
        surface_gravity=2.31,
        surface_pressure_atm=0.0,
        landable=True,
        radius_m=300_000.0,
    ),
    "tylo": BodySpec(
        name="Tylo",
        atmo_depth_km=0.0,
        safe_warp_km=122.0,
        default_orbit_km=50.0,
        parent="Jool",
        surface_gravity=7.85,
        surface_pressure_atm=0.0,
        landable=True,
        radius_m=600_000.0,
    ),
    "bop": BodySpec(
        name="Bop",
        atmo_depth_km=0.0,
        safe_warp_km=27.0,
        default_orbit_km=25.0,
        parent="Jool",
        surface_gravity=0.589,
        surface_pressure_atm=0.0,
        landable=True,
        radius_m=65_000.0,
    ),
    "pol": BodySpec(
        name="Pol",
        atmo_depth_km=0.0,
        safe_warp_km=24.0,
        default_orbit_km=20.0,
        parent="Jool",
        surface_gravity=0.373,
        surface_pressure_atm=0.0,
        landable=True,
        radius_m=44_000.0,
    ),
    "eeloo": BodySpec(
        name="Eeloo",
        atmo_depth_km=0.0,
        safe_warp_km=62.0,
        default_orbit_km=30.0,
        parent="Sun",
        surface_gravity=1.69,
        surface_pressure_atm=0.0,
        landable=True,
        radius_m=210_000.0,
    ),
}


def body_spec(name: str) -> BodySpec | None:
    """Return the `BodySpec` for `name` (case-insensitive), or None if unknown."""
    if not name:
        return None
    return BODIES.get(name.strip().lower())


def safe_warp_altitude_km(name: str, default_km: float = 100.0) -> float:
    """Return a body's recommended orbital altitude (km) cleanly above KSP's fast rails-warp floor."""
    spec = body_spec(name)
    return spec.safe_warp_km if spec is not None else float(default_km)


@dataclass(frozen=True)
class LandingPad:
    """Surveyed surface landing pad coordinates and concrete deck elevation."""

    name: str
    body: str
    lat: float
    lon: float
    deck_alt_m: float
    inner_radius_m: float
    apron_radius_m: float


# Surveyed live via Vigilance 1 rover (Y33 D304); concrete decks sit ~2.62 m below body.surface_height().
KSC_LANDING_ZONES: dict[str, LandingPad] = {
    "lz_1": LandingPad("KSC LZ-1 (West)", "Kerbin", -0.006128, -74.706048, 69.12, 19.5, 36.0),
    "lz_2": LandingPad("KSC LZ-2 (Middle)", "Kerbin", -0.005667, -74.630759, 68.36, 19.5, 36.0),
    "lz_3": LandingPad("KSC LZ-3 (East)", "Kerbin", -0.007135, -74.561315, 68.18, 19.5, 36.0),
}
