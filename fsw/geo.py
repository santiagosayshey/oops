"""Shared spherical geometry and angular math primitives for OOPS FSW."""

from __future__ import annotations

import math


def wrap_deg(angle_deg: float) -> float:
    """Wrap an angle in degrees into the half-open interval [-180.0, 180.0)."""
    return ((angle_deg + 180.0) % 360.0) - 180.0


def great_circle_distance_m(
    lat1_deg: float,
    lon1_deg: float,
    lat2_deg: float,
    lon2_deg: float,
    radius_m: float,
) -> float:
    """Return great-circle surface distance (m) between two lat/lon points on a sphere of `radius_m`."""
    phi1 = math.radians(lat1_deg)
    phi2 = math.radians(lat2_deg)
    dphi = math.radians(lat2_deg - lat1_deg)
    dlam = math.radians(wrap_deg(lon2_deg - lon1_deg))

    sin_dphi = math.sin(dphi * 0.5)
    sin_dlam = math.sin(dlam * 0.5)
    a = sin_dphi * sin_dphi + math.cos(phi1) * math.cos(phi2) * sin_dlam * sin_dlam
    c = 2.0 * math.atan2(math.sqrt(max(0.0, a)), math.sqrt(max(0.0, 1.0 - a)))
    return radius_m * c


def great_circle_bearing_deg(
    lat1_deg: float,
    lon1_deg: float,
    lat2_deg: float,
    lon2_deg: float,
) -> float:
    """Return initial great-circle bearing in [0.0, 360.0) degrees from point 1 to point 2."""
    phi1 = math.radians(lat1_deg)
    phi2 = math.radians(lat2_deg)
    dlam = math.radians(wrap_deg(lon2_deg - lon1_deg))
    y = math.sin(dlam) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlam)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def great_circle_nav(
    lat1_deg: float,
    lon1_deg: float,
    lat2_deg: float,
    lon2_deg: float,
    radius_m: float,
) -> tuple[float, float]:
    """Return `(distance_m, initial_bearing_deg)` along a great circle on a sphere of `radius_m`."""
    return (
        great_circle_distance_m(lat1_deg, lon1_deg, lat2_deg, lon2_deg, radius_m),
        great_circle_bearing_deg(lat1_deg, lon1_deg, lat2_deg, lon2_deg),
    )


def great_circle_destination(
    lat_deg: float,
    lon_deg: float,
    bearing_deg: float,
    distance_m: float,
    radius_m: float,
) -> tuple[float, float]:
    """Return `(lat_deg, lon_deg)` reached by traveling `distance_m` along `bearing_deg` on `radius_m`."""
    if distance_m == 0.0 or radius_m <= 0.0:
        return float(lat_deg), wrap_deg(float(lon_deg))
    phi1 = math.radians(lat_deg)
    lam1 = math.radians(lon_deg)
    theta = math.radians(bearing_deg)
    delta = float(distance_m) / float(radius_m)
    sin_phi2 = math.sin(phi1) * math.cos(delta) + math.cos(phi1) * math.sin(delta) * math.cos(theta)
    phi2 = math.asin(max(-1.0, min(1.0, sin_phi2)))
    y = math.sin(theta) * math.sin(delta) * math.cos(phi1)
    x = math.cos(delta) - math.sin(phi1) * math.sin(phi2)
    lam2 = lam1 + math.atan2(y, x)
    return math.degrees(phi2), wrap_deg(math.degrees(lam2))


def vector_great_circle_distance_m(
    r1: tuple[float, float, float],
    r2: tuple[float, float, float],
    radius_m: float,
) -> float:
    """Return great-circle surface arc distance (m) between two 3D body-centered vectors on `radius_m`."""
    n1 = math.sqrt(r1[0] * r1[0] + r1[1] * r1[1] + r1[2] * r1[2])
    n2 = math.sqrt(r2[0] * r2[0] + r2[1] * r2[1] + r2[2] * r2[2])
    if n1 <= 1e-12 or n2 <= 1e-12:
        return 0.0
    cos_a = (r1[0] * r2[0] + r1[1] * r2[1] + r1[2] * r2[2]) / (n1 * n2)
    return radius_m * math.acos(max(-1.0, min(1.0, cos_a)))
