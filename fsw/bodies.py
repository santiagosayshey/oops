"""Single source of truth for KSP celestial body physical and operational constants."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BodySpec:
    """Operational orbital and atmospheric reference constants for a KSP celestial body."""

    name: str
    atmo_depth_km: float
    safe_warp_km: float
    default_orbit_km: float
    chute_arm_km: float | None = None
    chute_deploy_m: float | None = None
    reentry_pe_km: float | None = None

    @property
    def has_atmosphere(self) -> bool:
        """Return True if this body has a sensible atmosphere."""
        return self.atmo_depth_km > 0.0


BODIES: dict[str, BodySpec] = {
    "kerbin": BodySpec(
        name="Kerbin",
        atmo_depth_km=70.0,
        safe_warp_km=122.0,
        default_orbit_km=100.0,
        chute_arm_km=15.0,
        chute_deploy_m=2600.0,
        reentry_pe_km=36.0,
    ),
    "mun": BodySpec(
        name="Mun",
        atmo_depth_km=0.0,
        safe_warp_km=62.0,
        default_orbit_km=30.0,
    ),
    "minmus": BodySpec(
        name="Minmus",
        atmo_depth_km=0.0,
        safe_warp_km=31.0,
        default_orbit_km=25.0,
    ),
    "duna": BodySpec(
        name="Duna",
        atmo_depth_km=50.0,
        safe_warp_km=102.0,
        default_orbit_km=70.0,
        chute_arm_km=15.0,
        chute_deploy_m=1500.0,
        reentry_pe_km=18.0,
    ),
    "ike": BodySpec(
        name="Ike",
        atmo_depth_km=0.0,
        safe_warp_km=52.0,
        default_orbit_km=25.0,
    ),
    "eve": BodySpec(
        name="Eve",
        atmo_depth_km=90.0,
        safe_warp_km=182.0,
        default_orbit_km=110.0,
        chute_arm_km=30.0,
        chute_deploy_m=3000.0,
        reentry_pe_km=65.0,
    ),
    "gilly": BodySpec(
        name="Gilly",
        atmo_depth_km=0.0,
        safe_warp_km=12.0,
        default_orbit_km=12.0,
    ),
    "moho": BodySpec(
        name="Moho",
        atmo_depth_km=0.0,
        safe_warp_km=102.0,
        default_orbit_km=40.0,
    ),
    "dres": BodySpec(
        name="Dres",
        atmo_depth_km=0.0,
        safe_warp_km=52.0,
        default_orbit_km=30.0,
    ),
    "jool": BodySpec(
        name="Jool",
        atmo_depth_km=200.0,
        safe_warp_km=402.0,
        default_orbit_km=250.0,
    ),
    "laythe": BodySpec(
        name="Laythe",
        atmo_depth_km=50.0,
        safe_warp_km=102.0,
        default_orbit_km=70.0,
        chute_arm_km=15.0,
        chute_deploy_m=2000.0,
        reentry_pe_km=30.0,
    ),
    "vall": BodySpec(
        name="Vall",
        atmo_depth_km=0.0,
        safe_warp_km=92.0,
        default_orbit_km=40.0,
    ),
    "tylo": BodySpec(
        name="Tylo",
        atmo_depth_km=0.0,
        safe_warp_km=122.0,
        default_orbit_km=50.0,
    ),
    "bop": BodySpec(
        name="Bop",
        atmo_depth_km=0.0,
        safe_warp_km=27.0,
        default_orbit_km=25.0,
    ),
    "pol": BodySpec(
        name="Pol",
        atmo_depth_km=0.0,
        safe_warp_km=24.0,
        default_orbit_km=20.0,
    ),
    "eeloo": BodySpec(
        name="Eeloo",
        atmo_depth_km=0.0,
        safe_warp_km=62.0,
        default_orbit_km=30.0,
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
