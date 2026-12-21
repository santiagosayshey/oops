"""Go-style structural fleet Protocols for reusable OOPS spacecraft classes."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from ..craft import Craft
from ..outcomes import Outcome


@runtime_checkable
class Spaceplane(Protocol):
    """Structural interface for reusable SSTO spaceplanes wrapping `Craft`."""

    craft: Craft

    def preflight(self, *, max_crew: int | None = 0) -> None:
        """Verify vessel identity, set flight control point, configure engines/fuel cells, and stow payload."""
        ...

    def deploy_payload(self, *, open_bay: bool = True, deploy_dish: bool = True) -> None:
        """Open cargo bay and/or extend deployable comms dish in orbit."""
        ...

    def stow_payload(self) -> None:
        """Retract deployable antennas and close bays/shields for atmospheric flight."""
        ...

    def prepare_for_docking(self) -> None:
        """Open docking port shield and set control point to the docking port."""
        ...

    def prepare_for_reentry(self) -> None:
        """Stow payload/shields, restore flight control point, and lock multimodal auto-switching off."""
        ...

    def takeoff(
        self,
        *,
        heading_deg: float | None = 90.0,
        climb_alt_m: float = 1800.0,
        cruise_speed_ms: float = 185.0,
    ) -> Outcome:
        """Execute a runway takeoff and climb with vehicle-calibrated PIDs and authority schedule."""
        ...

    def to_orbit(self, *, alt_km: float = 100.0, inc_deg: float = 0.0) -> Outcome:
        """Fly an SSTO ascent to circular Kerbin orbit."""
        ...

    def land_at_runway(
        self,
        runway_query: str = "KSC",
        *,
        prefer_end: str | None = "27",
        heavy: bool | None = None,
    ) -> Outcome:
        """Execute an automated runway approach and landing with mass-aware speeds and tail-strike clamps."""
        ...

    def return_to_ksc(self, *, runway_end: str = "auto") -> Outcome:
        """Fly lifting atmospheric reentry, subsonic jet recovery, and KSC runway autoland."""
        ...
