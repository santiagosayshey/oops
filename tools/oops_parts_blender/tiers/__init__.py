"""Parametric tier modules for the OOPS ALR 5-size Articulated Landing Ring family.

Shared infrastructure lives in :mod:`tools.oops_parts_blender.tiers.common`.
Individual tier modules (``alr06.py``, ``alr12.py``, ``alr18.py``, ``alr37.py``)
each expose their own ``TierSpec`` and ``TierGeometryHooks`` independently.
"""

from tools.oops_parts_blender.tiers.common import (
    HAS_BLENDER,
    TierGeometryHooks,
    TierSpec,
    assemble_2x2_macro_sheet,
    verify_tier_kinematics,
)

__all__ = [
    "HAS_BLENDER",
    "TierGeometryHooks",
    "TierSpec",
    "assemble_2x2_macro_sheet",
    "verify_tier_kinematics",
]
