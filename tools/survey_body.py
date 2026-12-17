#!/usr/bin/env python3
"""Planetary cartography & landing-site survey tool for 100%-SCANsat-mapped bodies.

Combines live kRPC terrain/biome/slope sampling with SCANsat Rectangular PNG exports
to rank equatorial rover/crewed hubs (H1-H5) and adjacent separate-biome proving sites
(P1-P5), then renders static PNG atlases and an interactive layered HTML viewer offline.

Examples:
  .venv/bin/python tools/survey_body.py --fetch --body Duna
  .venv/bin/python tools/survey_body.py --render --body Duna
  .venv/bin/python tools/survey_body.py --fetch --render --body Ike --step 2.5
  .venv/bin/python tools/survey_body.py --self-test
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import html
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

KSP_ROOT = Path("/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program")
SCANSAT_DIR = KSP_ROOT / "GameData/SCANsat/PluginData"
DEFAULT_MAPS_DIR = ROOT / "docs/maps"
SCANSAT_LAYERS = ("visual", "elevation", "biome", "slope")
_EXCLUDED_PROJECTIONS = ("kavrayskiy", "polar", "winkel", "mercator")

# ---------------------------------------------------------------------------
# 5x7 Pixel Bitmap Font (pure Python, zero external dependencies)
# Each glyph is 7 rows of 5-bit integers (bit 4 = leftmost pixel).
# ---------------------------------------------------------------------------
_FONT_5X7: dict[str, tuple[int, ...]] = {
    " ": (0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00),
    "!": (0x04, 0x04, 0x04, 0x04, 0x04, 0x00, 0x04),
    '"': (0x0A, 0x0A, 0x00, 0x00, 0x00, 0x00, 0x00),
    "#": (0x0A, 0x1F, 0x0A, 0x0A, 0x1F, 0x0A, 0x00),
    "$": (0x04, 0x0F, 0x14, 0x0E, 0x05, 0x1E, 0x04),
    "%": (0x19, 0x1A, 0x04, 0x04, 0x0B, 0x13, 0x00),
    "&": (0x0C, 0x12, 0x14, 0x08, 0x15, 0x12, 0x0D),
    "'": (0x04, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00),
    "(": (0x02, 0x04, 0x08, 0x08, 0x08, 0x04, 0x02),
    ")": (0x08, 0x04, 0x02, 0x02, 0x02, 0x04, 0x08),
    "*": (0x00, 0x0A, 0x04, 0x1F, 0x04, 0x0A, 0x00),
    "+": (0x00, 0x04, 0x04, 0x1F, 0x04, 0x04, 0x00),
    ",": (0x00, 0x00, 0x00, 0x00, 0x00, 0x04, 0x08),
    "-": (0x00, 0x00, 0x00, 0x1F, 0x00, 0x00, 0x00),
    ".": (0x00, 0x00, 0x00, 0x00, 0x00, 0x0C, 0x0C),
    "/": (0x01, 0x02, 0x02, 0x04, 0x08, 0x08, 0x10),
    "0": (0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E),
    "1": (0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "2": (0x0E, 0x11, 0x01, 0x06, 0x08, 0x10, 0x1F),
    "3": (0x0E, 0x11, 0x01, 0x06, 0x01, 0x11, 0x0E),
    "4": (0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02),
    "5": (0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E),
    "6": (0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E),
    "7": (0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08),
    "8": (0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E),
    "9": (0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C),
    ":": (0x00, 0x0C, 0x0C, 0x00, 0x0C, 0x0C, 0x00),
    ";": (0x00, 0x0C, 0x0C, 0x00, 0x0C, 0x04, 0x08),
    "<": (0x02, 0x04, 0x08, 0x10, 0x08, 0x04, 0x02),
    "=": (0x00, 0x00, 0x1F, 0x00, 0x1F, 0x00, 0x00),
    ">": (0x08, 0x04, 0x02, 0x01, 0x02, 0x04, 0x08),
    "?": (0x0E, 0x11, 0x01, 0x02, 0x04, 0x00, 0x04),
    "@": (0x0E, 0x11, 0x17, 0x15, 0x17, 0x10, 0x0E),
    "A": (0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11),
    "B": (0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E),
    "C": (0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E),
    "D": (0x1C, 0x12, 0x11, 0x11, 0x11, 0x12, 0x1C),
    "E": (0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F),
    "F": (0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10),
    "G": (0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0F),
    "H": (0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11),
    "I": (0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "J": (0x07, 0x02, 0x02, 0x02, 0x12, 0x12, 0x0C),
    "K": (0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11),
    "L": (0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F),
    "M": (0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11),
    "N": (0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x11),
    "O": (0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E),
    "P": (0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10),
    "Q": (0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D),
    "R": (0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11),
    "S": (0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E),
    "T": (0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04),
    "U": (0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E),
    "V": (0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04),
    "W": (0x11, 0x11, 0x11, 0x15, 0x15, 0x1B, 0x11),
    "X": (0x11, 0x11, 0x0A, 0x04, 0x0A, 0x11, 0x11),
    "Y": (0x11, 0x11, 0x0A, 0x04, 0x04, 0x04, 0x04),
    "Z": (0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F),
    "[": (0x0E, 0x08, 0x08, 0x08, 0x08, 0x08, 0x0E),
    "]": (0x0E, 0x02, 0x02, 0x02, 0x02, 0x02, 0x0E),
    "^": (0x04, 0x0A, 0x11, 0x00, 0x00, 0x00, 0x00),
    "_": (0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x1F),
    "a": (0x00, 0x00, 0x0E, 0x01, 0x0F, 0x11, 0x0F),
    "b": (0x10, 0x10, 0x1E, 0x11, 0x11, 0x11, 0x1E),
    "c": (0x00, 0x00, 0x0E, 0x11, 0x10, 0x11, 0x0E),
    "d": (0x01, 0x01, 0x0F, 0x11, 0x11, 0x11, 0x0F),
    "e": (0x00, 0x00, 0x0E, 0x11, 0x1F, 0x10, 0x0E),
    "f": (0x06, 0x08, 0x1E, 0x08, 0x08, 0x08, 0x08),
    "g": (0x00, 0x0F, 0x11, 0x11, 0x0F, 0x01, 0x0E),
    "h": (0x10, 0x10, 0x1E, 0x11, 0x11, 0x11, 0x11),
    "i": (0x04, 0x00, 0x0C, 0x04, 0x04, 0x04, 0x0E),
    "j": (0x02, 0x00, 0x06, 0x02, 0x02, 0x12, 0x0C),
    "k": (0x10, 0x10, 0x12, 0x14, 0x18, 0x14, 0x12),
    "l": (0x0C, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E),
    "m": (0x00, 0x00, 0x1A, 0x15, 0x15, 0x15, 0x15),
    "n": (0x00, 0x00, 0x1E, 0x11, 0x11, 0x11, 0x11),
    "o": (0x00, 0x00, 0x0E, 0x11, 0x11, 0x11, 0x0E),
    "p": (0x00, 0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10),
    "q": (0x00, 0x0F, 0x11, 0x11, 0x0F, 0x01, 0x01),
    "r": (0x00, 0x00, 0x16, 0x19, 0x10, 0x10, 0x10),
    "s": (0x00, 0x00, 0x0F, 0x10, 0x0E, 0x01, 0x1E),
    "t": (0x08, 0x08, 0x1E, 0x08, 0x08, 0x09, 0x06),
    "u": (0x00, 0x00, 0x11, 0x11, 0x11, 0x13, 0x0D),
    "v": (0x00, 0x00, 0x11, 0x11, 0x11, 0x0A, 0x04),
    "w": (0x00, 0x00, 0x11, 0x11, 0x15, 0x15, 0x0A),
    "x": (0x00, 0x00, 0x11, 0x0A, 0x04, 0x0A, 0x11),
    "y": (0x00, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C),
    "z": (0x00, 0x00, 0x1F, 0x02, 0x04, 0x08, 0x1F),
    "|": (0x04, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04),
    "~": (0x00, 0x08, 0x15, 0x02, 0x00, 0x00, 0x00),
    "°": (0x06, 0x09, 0x06, 0x00, 0x00, 0x00, 0x00),
    "±": (0x04, 0x04, 0x1F, 0x04, 0x04, 0x00, 0x1F),
}


# ---------------------------------------------------------------------------
# Spherical Geometry & Atmospheric Helpers
# ---------------------------------------------------------------------------
def clamp(val: float, lo: float, hi: float) -> float:
    return lo if val < lo else (hi if val > hi else val)


def wrap_lon(lon: float) -> float:
    w = ((lon + 180.0) % 360.0) - 180.0
    return 180.0 if w == -180.0 and lon > 0 else w


def angular_sep_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp * 0.5) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl * 0.5) ** 2
    return math.degrees(2.0 * math.asin(math.sqrt(clamp(a, 0.0, 1.0))))


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float, radius_m: float) -> float:
    return math.radians(angular_sep_deg(lat1, lon1, lat2, lon2)) * (radius_m / 1000.0)


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def destination_point(
    lat_deg: float, lon_deg: float, azimuth_deg: float, dist_km: float, radius_m: float
) -> tuple[float, float]:
    ang = (dist_km * 1000.0) / max(radius_m, 1.0)
    brng = math.radians(azimuth_deg)
    p1 = math.radians(lat_deg)
    l1 = math.radians(lon_deg)
    sin_p2 = math.sin(p1) * math.cos(ang) + math.cos(p1) * math.sin(ang) * math.cos(brng)
    p2 = math.asin(clamp(sin_p2, -1.0, 1.0))
    l2 = l1 + math.atan2(
        math.sin(brng) * math.sin(ang) * math.cos(p1),
        math.cos(ang) - math.sin(p1) * math.sin(p2),
    )
    return clamp(math.degrees(p2), -89.9, 89.9), wrap_lon(math.degrees(l2))


def lon_lat_to_xy(lon: float, lat: float, width: int, height: int) -> tuple[float, float]:
    x = (lon + 180.0) / 360.0 * width - 0.5
    y = (90.0 - lat) / 180.0 * height - 0.5
    return x, y


def xy_to_lon_lat(x: float, y: float, width: int, height: int) -> tuple[float, float]:
    lon = (x + 0.5) / width * 360.0 - 180.0
    lat = 90.0 - (y + 0.5) / height * 180.0
    return lon, lat


def air_density_pct_at(elev_m: float, meta: dict[str, Any]) -> float:
    if not meta.get("has_atmosphere"):
        return 0.0
    rho0 = float(meta.get("sea_level_density") or 0.0)
    if rho0 <= 0.0:
        return 0.0
    profile: list[list[float]] = meta.get("density_profile") or []
    if not profile:
        return 100.0
    if elev_m <= profile[0][0]:
        return round(profile[0][1] / rho0 * 100.0, 1)
    if elev_m >= profile[-1][0]:
        return round(profile[-1][1] / rho0 * 100.0, 1)
    for i in range(len(profile) - 1):
        h0, d0 = profile[i]
        h1, d1 = profile[i + 1]
        if h0 <= elev_m <= h1:
            t = (elev_m - h0) / max(h1 - h0, 1e-6)
            if d0 > 0.0 and d1 > 0.0:
                d = math.exp(math.log(d0) * (1.0 - t) + math.log(d1) * t)
            else:
                d = d0 * (1.0 - t) + d1 * t
            return round(d / rho0 * 100.0, 1)
    return 0.0


def fmt_lat(lat: float) -> str:
    return f"{abs(lat):.2f}°{'N' if lat >= 0 else 'S'}"


def fmt_lon(lon: float) -> str:
    return f"{abs(lon):.2f}°{'E' if lon >= 0 else 'W'}"


def compass_dir(az: float) -> str:
    dirs = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    return dirs[int((az + 22.5) // 45) % 8]


# ---------------------------------------------------------------------------
# PNG I/O via ffmpeg + SCANsat Discovery
# ---------------------------------------------------------------------------
def read_png_dimensions(path: Path) -> tuple[int, int]:
    with path.open("rb") as f:
        hdr = f.read(24)
    if len(hdr) < 24 or hdr[:8] != b"\x89PNG\r\n\x1a\n" or hdr[12:16] != b"IHDR":
        raise ValueError(f"Not a valid PNG file: {path}")
    w, h = struct.unpack(">II", hdr[16:24])
    return int(w), int(h)


def decode_png_rgba(path: Path) -> tuple[int, int, bytearray]:
    w, h = read_png_dimensions(path)
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgba", "-"]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg decode failed for {path}: {proc.stderr.decode('utf-8', 'replace')}")
    expected = w * h * 4
    if len(proc.stdout) != expected:
        raise RuntimeError(f"Unexpected RGBA byte count for {path}: got {len(proc.stdout)}, expected {expected}")
    return w, h, bytearray(proc.stdout)


def encode_png_rgba(path: Path, width: int, height: int, rgba: bytearray | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgba",
        "-s",
        f"{width}x{height}",
        "-i",
        "-",
        "-y",
        str(path),
    ]
    proc = subprocess.run(cmd, input=bytes(rgba), capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg encode failed for {path}: {proc.stderr.decode('utf-8', 'replace')}")


def discover_scansat_exports(body_name: str, scansat_dir: Path) -> dict[str, Path]:
    """Find highest-resolution Rectangular SCANsat PNG per layer for body_name."""
    found: dict[str, Path] = {}
    if not scansat_dir.is_dir():
        return found

    body_re = re.escape(body_name)
    for layer in SCANSAT_LAYERS:
        # Matches e.g. Ike_visual_1232x616.png, Ike_elevation-Karbonite_1232x616.png,
        # or fallback Ike_visual.png — excludes KavrayskiyVII / Polar / etc.
        pat_sized = re.compile(
            rf"^{body_re}_{layer}(-[^_]+)?_(\d+)x(\d+)\.png$",
            re.IGNORECASE,
        )
        pat_plain = re.compile(rf"^{body_re}_{layer}(-[^_]+)?\.png$", re.IGNORECASE)
        candidates: list[tuple[int, int, float, Path]] = []
        for p in scansat_dir.iterdir():
            if not p.is_file() or p.suffix.lower() != ".png":
                continue
            low = p.name.lower()
            if any(bad in low for bad in _EXCLUDED_PROJECTIONS):
                continue
            m = pat_sized.match(p.name)
            if m:
                has_res = m.group(1) is not None
                w, h = int(m.group(2)), int(m.group(3))
                candidates.append((w * h, 0 if has_res else 1, p.stat().st_mtime, p))
                continue
            m2 = pat_plain.match(p.name)
            if m2:
                try:
                    w, h = read_png_dimensions(p)
                except ValueError:
                    continue
                has_res = m2.group(1) is not None
                candidates.append((w * h, 0 if has_res else 1, p.stat().st_mtime, p))
        if candidates:
            candidates.sort(key=lambda t: (t[0], t[1], t[2]), reverse=True)
            found[layer] = candidates[0][3]
    return found


def sync_scansat_assets(body_name: str, scansat_dir: Path, assets_dir: Path) -> dict[str, Path]:
    """Copy discovered SCANsat PNGs into repo assets dir; preserve existing cached copies."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    body_lower = body_name.lower()
    discovered = discover_scansat_exports(body_name, scansat_dir)
    result: dict[str, Path] = {}
    for layer in SCANSAT_LAYERS:
        dst = assets_dir / f"{body_lower}_{layer}.png"
        src = discovered.get(layer)
        if src is not None:
            if not dst.exists() or dst.stat().st_size != src.stat().st_size or int(dst.stat().st_mtime) != int(src.stat().st_mtime):
                shutil.copy2(src, dst)
            result[layer] = dst
        elif dst.exists():
            result[layer] = dst
    return result


# ---------------------------------------------------------------------------
# Pure-Python RGBA Canvas + Primitives
# ---------------------------------------------------------------------------
class Canvas:
    def __init__(self, width: int, height: int, data: bytearray | None = None, fill: tuple[int, int, int, int] = (15, 23, 42, 255)) -> None:
        self.w = width
        self.h = height
        if data is not None:
            if len(data) != width * height * 4:
                raise ValueError("Canvas data length mismatch")
            self.buf = data
        else:
            r, g, b, a = fill
            self.buf = bytearray(bytes((r, g, b, a)) * (width * height))

    def blend_px(self, x: int, y: int, rgba: tuple[int, int, int, int]) -> None:
        if x < 0 or x >= self.w or y < 0 or y >= self.h:
            return
        sr, sg, sb, sa = rgba
        if sa <= 0:
            return
        idx = (y * self.w + x) * 4
        if sa >= 255:
            self.buf[idx] = sr
            self.buf[idx + 1] = sg
            self.buf[idx + 2] = sb
            self.buf[idx + 3] = 255
            return
        inv = 255 - sa
        self.buf[idx] = (sr * sa + self.buf[idx] * inv) // 255
        self.buf[idx + 1] = (sg * sa + self.buf[idx + 1] * inv) // 255
        self.buf[idx + 2] = (sb * sa + self.buf[idx + 2] * inv) // 255
        self.buf[idx + 3] = 255

    def fill_rect(self, x0: int, y0: int, w: int, h: int, rgba: tuple[int, int, int, int]) -> None:
        x_start = max(0, x0)
        y_start = max(0, y0)
        x_end = min(self.w, x0 + w)
        y_end = min(self.h, y0 + h)
        if x_start >= x_end or y_start >= y_end:
            return
        sr, sg, sb, sa = rgba
        if sa >= 255:
            row = bytes((sr, sg, sb, 255)) * (x_end - x_start)
            for y in range(y_start, y_end):
                idx = (y * self.w + x_start) * 4
                self.buf[idx : idx + len(row)] = row
            return
        inv = 255 - sa
        buf = self.buf
        stride = self.w * 4
        for y in range(y_start, y_end):
            base = y * stride + x_start * 4
            for i in range(x_end - x_start):
                idx = base + i * 4
                buf[idx] = (sr * sa + buf[idx] * inv) // 255
                buf[idx + 1] = (sg * sa + buf[idx + 1] * inv) // 255
                buf[idx + 2] = (sb * sa + buf[idx + 2] * inv) // 255
                buf[idx + 3] = 255

    def draw_rect(self, x0: int, y0: int, w: int, h: int, rgba: tuple[int, int, int, int], thickness: int = 1) -> None:
        self.fill_rect(x0, y0, w, thickness, rgba)
        self.fill_rect(x0, y0 + h - thickness, w, thickness, rgba)
        self.fill_rect(x0, y0, thickness, h, rgba)
        self.fill_rect(x0 + w - thickness, y0, thickness, h, rgba)

    def draw_line(
        self,
        x0: int,
        y0: int,
        x1: int,
        y1: int,
        rgba: tuple[int, int, int, int],
        thickness: int = 1,
        dash_on: int = 0,
        dash_off: int = 0,
    ) -> None:
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        step = 0
        period = dash_on + dash_off
        r_lo = -(thickness // 2)
        r_hi = thickness + r_lo
        while True:
            if period <= 0 or (step % period) < dash_on:
                if thickness <= 1:
                    self.blend_px(x0, y0, rgba)
                else:
                    for oy in range(r_lo, r_hi):
                        for ox in range(r_lo, r_hi):
                            self.blend_px(x0 + ox, y0 + oy, rgba)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy
            step += 1

    def fill_circle(self, cx: int, cy: int, radius: int, rgba: tuple[int, int, int, int]) -> None:
        r2 = radius * radius
        for dy in range(-radius, radius + 1):
            y = cy + dy
            if y < 0 or y >= self.h:
                continue
            rem = r2 - dy * dy
            if rem < 0:
                continue
            dx_max = int(math.sqrt(rem))
            for dx in range(-dx_max, dx_max + 1):
                self.blend_px(cx + dx, y, rgba)

    def draw_circle(self, cx: int, cy: int, radius: int, rgba: tuple[int, int, int, int], thickness: int = 1) -> None:
        steps = max(24, int(2 * math.pi * radius))
        prev = None
        for i in range(steps + 1):
            a = 2.0 * math.pi * i / steps
            px = int(round(cx + math.cos(a) * radius))
            py = int(round(cy + math.sin(a) * radius))
            if prev is not None:
                self.draw_line(prev[0], prev[1], px, py, rgba, thickness=thickness)
            prev = (px, py)

    def draw_crosshair(self, cx: int, cy: int, size: int, rgba: tuple[int, int, int, int], gap: int = 3) -> None:
        self.draw_line(cx - size, cy, cx - gap, cy, rgba, thickness=1)
        self.draw_line(cx + gap, cy, cx + size, cy, rgba, thickness=1)
        self.draw_line(cx, cy - size, cx, cy - gap, rgba, thickness=1)
        self.draw_line(cx, cy + gap, cx, cy + size, rgba, thickness=1)

    def text_size(self, text: str, scale: int = 1) -> tuple[int, int]:
        if not text:
            return 0, 7 * scale
        return (len(text) * 6 - 1) * scale, 7 * scale

    def draw_text(
        self,
        x: int,
        y: int,
        text: str,
        rgba: tuple[int, int, int, int],
        scale: int = 1,
        bg_rgba: tuple[int, int, int, int] | None = None,
        pad: int = 2,
    ) -> tuple[int, int]:
        tw, th = self.text_size(text, scale)
        if bg_rgba is not None:
            self.fill_rect(x - pad, y - pad, tw + pad * 2, th + pad * 2, bg_rgba)
        cx = x
        for ch in text:
            glyph = _FONT_5X7.get(ch) or _FONT_5X7.get(ch.upper()) or _FONT_5X7["?"]
            for row_i, bits in enumerate(glyph):
                for col_i in range(5):
                    if bits & (1 << (4 - col_i)):
                        if scale == 1:
                            self.blend_px(cx + col_i, y + row_i, rgba)
                        else:
                            self.fill_rect(cx + col_i * scale, y + row_i * scale, scale, scale, rgba)
            cx += 6 * scale
        return tw, th

    def draw_badge(
        self,
        cx: int,
        cy: int,
        label: str,
        fill_rgba: tuple[int, int, int, int],
        text_rgba: tuple[int, int, int, int] = (255, 255, 255, 255),
        border_rgba: tuple[int, int, int, int] = (15, 23, 42, 255),
        scale: int = 1,
    ) -> None:
        tw, th = self.text_size(label, scale)
        pad_x = 4
        pad_y = 3
        bw = tw + pad_x * 2
        bh = th + pad_y * 2
        x0 = clamp_int(cx - bw // 2, 1, self.w - bw - 1)
        y0 = clamp_int(cy - bh // 2, 1, self.h - bh - 1)
        self.fill_rect(x0 - 1, y0 - 1, bw + 2, bh + 2, border_rgba)
        self.fill_rect(x0, y0, bw, bh, fill_rgba)
        self.draw_text(x0 + pad_x, y0 + pad_y, label, text_rgba, scale=scale)

    def blit(self, src: Canvas, dx: int, dy: int) -> None:
        for sy in range(src.h):
            ty = dy + sy
            if ty < 0 or ty >= self.h:
                continue
            sx0 = max(0, -dx)
            sx1 = min(src.w, self.w - dx)
            if sx0 >= sx1:
                continue
            s_idx = (sy * src.w + sx0) * 4
            d_idx = (ty * self.w + dx + sx0) * 4
            nbytes = (sx1 - sx0) * 4
            self.buf[d_idx : d_idx + nbytes] = src.buf[s_idx : s_idx + nbytes]


def clamp_int(val: int, lo: int, hi: int) -> int:
    return lo if val < lo else (hi if val > hi else val)


def draw_geodesic_ring(
    canvas: Canvas,
    center_lat: float,
    center_lon: float,
    radius_km: float,
    body_radius_m: float,
    project_fn: Any,
    rgba: tuple[int, int, int, int],
    thickness: int = 1,
    dash_on: int = 0,
    dash_off: int = 0,
    segments: int = 64,
) -> None:
    pts: list[tuple[float, float]] = []
    for i in range(segments + 1):
        az = 360.0 * i / segments
        lat2, lon2 = destination_point(center_lat, center_lon, az, radius_km, body_radius_m)
        pts.append(project_fn(lon2, lat2))
    for i in range(segments):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        # Skip wrap-around jump across antimeridian
        if abs(x1 - x0) > canvas.w * 0.45:
            continue
        canvas.draw_line(
            int(round(x0)),
            int(round(y0)),
            int(round(x1)),
            int(round(y1)),
            rgba,
            thickness=thickness,
            dash_on=dash_on,
            dash_off=dash_off,
        )


def crop_and_scale_rgba(
    src_buf: bytearray,
    src_w: int,
    src_h: int,
    lon_center: float,
    lat_center: float,
    lon_span: float,
    lat_span: float,
    out_w: int,
    out_h: int,
) -> Canvas:
    """Crop an equirectangular RGBA buffer (wrapping horizontally across ±180°) and bilinear-scale."""
    out = bytearray(out_w * out_h * 4)
    lon_min = lon_center - lon_span * 0.5
    lat_max = lat_center + lat_span * 0.5
    for oy in range(out_h):
        lat = lat_max - (oy + 0.5) / out_h * lat_span
        sy_f = (90.0 - clamp(lat, -89.99, 89.99)) / 180.0 * src_h - 0.5
        y0 = clamp_int(int(math.floor(sy_f)), 0, src_h - 1)
        y1 = min(src_h - 1, y0 + 1)
        fy = clamp(sy_f - y0, 0.0, 1.0)
        wy0 = 1.0 - fy
        row0 = y0 * src_w * 4
        row1 = y1 * src_w * 4
        out_row = oy * out_w * 4
        for ox in range(out_w):
            lon = wrap_lon(lon_min + (ox + 0.5) / out_w * lon_span)
            sx_f = ((lon + 180.0) / 360.0 * src_w - 0.5) % src_w
            x0 = int(math.floor(sx_f)) % src_w
            x1 = (x0 + 1) % src_w
            fx = sx_f - math.floor(sx_f)
            wx0 = 1.0 - fx
            i00 = row0 + x0 * 4
            i10 = row0 + x1 * 4
            i01 = row1 + x0 * 4
            i11 = row1 + x1 * 4
            oi = out_row + ox * 4
            w00 = wx0 * wy0
            w10 = fx * wy0
            w01 = wx0 * fy
            w11 = fx * fy
            out[oi] = int(src_buf[i00] * w00 + src_buf[i10] * w10 + src_buf[i01] * w01 + src_buf[i11] * w11)
            out[oi + 1] = int(
                src_buf[i00 + 1] * w00 + src_buf[i10 + 1] * w10 + src_buf[i01 + 1] * w01 + src_buf[i11 + 1] * w11
            )
            out[oi + 2] = int(
                src_buf[i00 + 2] * w00 + src_buf[i10 + 2] * w10 + src_buf[i01 + 2] * w01 + src_buf[i11 + 2] * w11
            )
            out[oi + 3] = 255
    return Canvas(out_w, out_h, out)


# ---------------------------------------------------------------------------
# Grid Computation & Candidate Selection
# ---------------------------------------------------------------------------
def compute_grid_slopes(
    lats: list[float], lons: list[float], elev_m: list[list[float]], radius_m: float
) -> list[list[float]]:
    """Spherical max-one-sided finite-difference slope (deg) per grid cell."""
    n_lat = len(lats)
    n_lon = len(lons)
    dlon_rad = math.radians(abs(lons[1] - lons[0])) if n_lon > 1 else math.radians(2.5)
    dlat_rad = math.radians(abs(lats[0] - lats[1])) if n_lat > 1 else math.radians(2.5)
    dy_step = max(radius_m * dlat_rad, 1.0)
    slopes: list[list[float]] = []
    for r in range(n_lat):
        cos_lat = max(math.cos(math.radians(lats[r])), 1e-4)
        dx_step = max(radius_m * cos_lat * dlon_rad, 1.0)
        row_h = elev_m[r]
        row_n = elev_m[r - 1] if r > 0 else row_h
        row_s = elev_m[r + 1] if r + 1 < n_lat else row_h
        s_row: list[float] = []
        for c in range(n_lon):
            h0 = row_h[c]
            he = row_h[(c + 1) % n_lon]
            hw = row_h[(c - 1) % n_lon]
            gx = max(abs(he - h0), abs(h0 - hw)) / dx_step
            gy = max(abs(row_n[c] - h0), abs(h0 - row_s[c])) / dy_step
            deg = math.degrees(math.atan(math.hypot(gx, gy)))
            s_row.append(round(deg, 2))
        slopes.append(s_row)
    return slopes


def compute_grid_biome_density(
    lats: list[float],
    lons: list[float],
    biome_idx: list[list[int]],
    radius_m: float,
) -> tuple[list[list[int]], list[list[int]], list[list[int]]]:
    """Count distinct biomes within 10 km, 25 km, and 50 km great-circle distance."""
    n_lat = len(lats)
    n_lon = len(lons)
    r_km = radius_m / 1000.0
    step_lat = abs(lats[0] - lats[1]) if n_lat > 1 else 2.5
    step_lon = abs(lons[1] - lons[0]) if n_lon > 1 else 2.5

    max_ang_rad = 50.0 / max(r_km, 1.0)
    cos_10 = math.cos(10.0 / max(r_km, 1.0))
    cos_25 = math.cos(25.0 / max(r_km, 1.0))
    cos_50 = math.cos(max_ang_rad)
    dr_max = min(n_lat - 1, int(math.ceil(math.degrees(max_ang_rad) / max(step_lat, 0.1))) + 1)

    sin_lats = [math.sin(math.radians(la)) for la in lats]
    cos_lats = [math.cos(math.radians(la)) for la in lats]
    cos_dlons = [math.cos(math.radians(k * step_lon)) for k in range(n_lon)]

    b10_grid: list[list[int]] = []
    b25_grid: list[list[int]] = []
    b50_grid: list[list[int]] = []

    for r in range(n_lat):
        s1 = sin_lats[r]
        c1 = cos_lats[r]
        dc_max = min(
            n_lon // 2,
            int(math.ceil(math.degrees(max_ang_rad) / max(c1, 0.08) / max(step_lon, 0.1))) + 1,
        )
        r_lo = max(0, r - dr_max)
        r_hi = min(n_lat - 1, r + dr_max)

        # Precompute relative (r2, dc, tier) offsets for row r — identical across all columns!
        offsets_10: list[tuple[int, int]] = []
        offsets_25: list[tuple[int, int]] = []
        offsets_50: list[tuple[int, int]] = []
        for r2 in range(r_lo, r_hi + 1):
            ss = s1 * sin_lats[r2]
            cc = c1 * cos_lats[r2]
            for dc in range(-dc_max, dc_max + 1):
                cd = ss + cc * cos_dlons[abs(dc)]
                if cd >= cos_50:
                    offsets_50.append((r2, dc))
                    if cd >= cos_25:
                        offsets_25.append((r2, dc))
                        if cd >= cos_10:
                            offsets_10.append((r2, dc))

        row10: list[int] = []
        row25: list[int] = []
        row50: list[int] = []
        for c in range(n_lon):
            s10: set[int] = set()
            for r2, dc in offsets_10:
                s10.add(biome_idx[r2][(c + dc) % n_lon])
            s25 = set(s10)
            for r2, dc in offsets_25:
                s25.add(biome_idx[r2][(c + dc) % n_lon])
            s50 = set(s25)
            for r2, dc in offsets_50:
                s50.add(biome_idx[r2][(c + dc) % n_lon])
            row10.append(len(s10))
            row25.append(len(s25))
            row50.append(len(s50))
        b10_grid.append(row10)
        b25_grid.append(row25)
        b50_grid.append(row50)

    return b10_grid, b25_grid, b50_grid


def _elev_percentiles(lats: list[float], elev_m: list[list[float]]) -> tuple[float, float, float, float]:
    eq_vals = [h for r, lat in enumerate(lats) if abs(lat) <= 22.0 for h in elev_m[r]]
    if not eq_vals:
        eq_vals = [h for row in elev_m for h in row]
    eq_vals.sort()
    n = len(eq_vals)
    return (
        eq_vals[0],
        eq_vals[int(0.10 * (n - 1))],
        eq_vals[int(0.90 * (n - 1))],
        eq_vals[-1],
    )


def _score_hub_metrics(
    lat: float,
    elev_m: float,
    slope_mean_deg: float,
    slope_max_deg: float,
    b10: int,
    b25: int,
    b50: int,
    elev_p10: float,
    elev_p90: float,
    has_atmosphere: bool,
) -> float:
    alat = abs(lat)
    if alat <= 15.0:
        eq_score = 30.0 - 0.15 * alat
    elif alat <= 25.0:
        eq_score = 27.75 - 2.4 * (alat - 15.0)
    else:
        eq_score = 3.75 - 3.5 * (alat - 25.0)

    biome_score = 14.0 * min(b25, 5) + 7.0 * min(b10, 4) + 3.0 * min(b50, 6)

    # Strict flatness: reward dead-flat pads (<3 deg mean / <4 deg max);
    # penalize heavily above 5 deg mean or 8 deg max so steep ridges cannot win.
    if slope_mean_deg <= 3.0:
        mean_score = 32.0 - 4.0 * slope_mean_deg
    elif slope_mean_deg <= 5.0:
        mean_score = 20.0 - 7.5 * (slope_mean_deg - 3.0)
    else:
        mean_score = 5.0 - 16.0 * (slope_mean_deg - 5.0)

    if slope_max_deg <= 4.0:
        max_score = 18.0 - 2.0 * slope_max_deg
    elif slope_max_deg <= 8.0:
        max_score = 10.0 - 4.5 * (slope_max_deg - 4.0)
    else:
        max_score = -8.0 - 11.0 * (slope_max_deg - 8.0)

    flat_score = mean_score + max_score

    elev_norm = clamp((elev_m - elev_p10) / max(elev_p90 - elev_p10, 100.0), -0.2, 1.5)
    if has_atmosphere:
        elev_score = 32.0 * (1.0 - elev_norm)
        # Strong high-elevation penalty above 1,800 m (thin air degrades chute braking on Duna)
        if elev_m > 1800.0:
            elev_score -= 18.0 * ((elev_m - 1800.0) / 1000.0)
            if elev_m > 2500.0:
                elev_score -= 10.0 * ((elev_m - 2500.0) / 1000.0)
        elif elev_m < 1200.0:
            elev_score += 6.0 * clamp((1200.0 - elev_m) / 1000.0, 0.0, 1.2)
    else:
        elev_score = 22.0 * (1.0 - elev_norm)

    return round(eq_score + biome_score + flat_score + elev_score, 2)


def select_hub_pre_candidates(
    grid: dict[str, Any],
    meta: dict[str, Any],
    top_n: int = 24,
    min_sep_deg: float = 12.0,
) -> list[dict[str, Any]]:
    lats: list[float] = grid["lats"]
    lons: list[float] = grid["lons"]
    elev_m: list[list[float]] = grid["elev_m"]
    slope_deg: list[list[float]] = grid["slope_deg"]
    b10: list[list[int]] = grid["biomes_10km"]
    b25: list[list[int]] = grid["biomes_25km"]
    b50: list[list[int]] = grid["biomes_50km"]
    biome_idx: list[list[int]] = grid["biome_idx"]
    biome_names: list[str] = grid["biome_names"]

    _, p10, p90, _ = _elev_percentiles(lats, elev_m)
    has_atmo = bool(meta.get("has_atmosphere"))

    scored: list[tuple[float, int, int]] = []
    for r, lat in enumerate(lats):
        for c in range(len(lons)):
            sc = _score_hub_metrics(
                lat=lat,
                elev_m=elev_m[r][c],
                slope_mean_deg=slope_deg[r][c],
                slope_max_deg=slope_deg[r][c],
                b10=b10[r][c],
                b25=b25[r][c],
                b50=b50[r][c],
                elev_p10=p10,
                elev_p90=p90,
                has_atmosphere=has_atmo,
            )
            scored.append((sc, r, c))

    scored.sort(key=lambda t: t[0], reverse=True)
    picked: list[dict[str, Any]] = []

    def _make_cand(sc: float, r: int, c: int) -> dict[str, Any]:
        return {
            "lat": lats[r],
            "lon": lons[c],
            "grid_score": sc,
            "biome": biome_names[biome_idx[r][c]],
            "grid_elev_m": elev_m[r][c],
            "grid_slope_deg": slope_deg[r][c],
            "grid_biomes_10km": b10[r][c],
            "grid_biomes_25km": b25[r][c],
            "grid_biomes_50km": b50[r][c],
        }

    # Stage A: ensure global longitude coverage (up to 2 best equatorial candidates per 60-deg sector)
    sector_counts = [0] * 6
    for sc, r, c in scored:
        lat, lon = lats[r], lons[c]
        if abs(lat) > 22.0:
            continue
        sec = clamp_int(int((lon + 180.0) // 60.0), 0, 5)
        if sector_counts[sec] >= 2:
            continue
        if any(angular_sep_deg(lat, lon, p["lat"], p["lon"]) < min_sep_deg for p in picked):
            continue
        picked.append(_make_cand(sc, r, c))
        sector_counts[sec] += 1
        if len(picked) >= min(12, top_n):
            break

    # Stage B: fill remaining slots with best overall candidates globally
    for sc, r, c in scored:
        if len(picked) >= top_n:
            break
        lat, lon = lats[r], lons[c]
        if any(angular_sep_deg(lat, lon, p["lat"], p["lon"]) < min_sep_deg for p in picked):
            continue
        picked.append(_make_cand(sc, r, c))

    return picked


def refine_micro_pad(
    sampler: Any,
    lat0: float,
    lon0: float,
    meta: dict[str, Any],
    *,
    required_biome: str | None = None,
    forbid_biome: str | None = None,
    half_span_deg: float = 0.9,
    step_deg: float = 0.3,
) -> tuple[float, float]:
    """Run a 7x7 local micro-search (±0.9 deg in 0.3 deg steps) to snap onto the flattest basin floor."""
    has_atmo = bool(meta.get("has_atmosphere"))
    n_steps = int(round((2.0 * half_span_deg) / max(step_deg, 1e-6))) + 1
    offsets = [round(-half_span_deg + i * step_deg, 4) for i in range(n_steps)]

    grid_lat: list[list[float]] = []
    grid_lon: list[list[float]] = []
    grid_h: list[list[float]] = []
    grid_sl: list[list[float]] = []
    grid_bm: list[list[str]] = []

    h_min = 1e12
    for dy in offsets:
        la = clamp(lat0 + dy, -89.5, 89.5)
        row_la: list[float] = []
        row_lo: list[float] = []
        row_h: list[float] = []
        row_sl: list[float] = []
        row_bm: list[str] = []
        for dx in offsets:
            lo = wrap_lon(lon0 + dx)
            h = float(sampler.surface_height(la, lo))
            sl = _vec_slope_deg(sampler.surface_normal(la, lo), sampler.msl_normal(la, lo))
            bm = str(sampler.biome_at(la, lo))
            if h < h_min:
                h_min = h
            row_la.append(la)
            row_lo.append(lo)
            row_h.append(h)
            row_sl.append(sl)
            row_bm.append(bm)
        grid_lat.append(row_la)
        grid_lon.append(row_lo)
        grid_h.append(row_h)
        grid_sl.append(row_sl)
        grid_bm.append(row_bm)

    best_lat, best_lon = lat0, lon0
    best_cost = 1e12

    # First pass enforces required_biome (if set); fallback relaxes to forbid_biome only
    for enforce_req in ((True, False) if required_biome else (False,)):
        found_any = False
        for r in range(n_steps):
            for c in range(n_steps):
                bm = grid_bm[r][c]
                if forbid_biome and bm == forbid_biome:
                    continue
                if enforce_req and required_biome and bm != required_biome:
                    continue
                found_any = True
                sl_c = grid_sl[r][c]
                nb_slopes: list[float] = []
                for rr in range(max(0, r - 1), min(n_steps, r + 2)):
                    for cc in range(max(0, c - 1), min(n_steps, c + 2)):
                        nb_slopes.append(grid_sl[rr][cc])
                nb_mean = sum(nb_slopes) / len(nb_slopes)
                nb_max = max(nb_slopes)
                elev_scale = 250.0 if has_atmo else 700.0
                elev_pen = (grid_h[r][c] - h_min) / elev_scale
                if has_atmo and grid_h[r][c] > 1800.0:
                    elev_pen += (grid_h[r][c] - 1800.0) / 300.0
                # Tiny tie-breaker to stay near center when equally flat
                center_tie = 0.08 * math.hypot(offsets[r], offsets[c])
                # Slight edge penalty so 3x3 smoothness is fully enclosed
                edge_pen = 0.35 if (r in (0, n_steps - 1) or c in (0, n_steps - 1)) else 0.0
                cost = 2.2 * sl_c + 3.0 * nb_mean + 2.0 * nb_max + elev_pen + center_tie + edge_pen
                if cost < best_cost:
                    best_cost = cost
                    best_lat = grid_lat[r][c]
                    best_lon = grid_lon[r][c]
        if found_any:
            break

    return round(best_lat, 4), round(best_lon, 4)


def _vec_slope_deg(n_srf: tuple[float, float, float], n_msl: tuple[float, float, float]) -> float:
    m1 = math.sqrt(n_srf[0] ** 2 + n_srf[1] ** 2 + n_srf[2] ** 2)
    m2 = math.sqrt(n_msl[0] ** 2 + n_msl[1] ** 2 + n_msl[2] ** 2)
    if m1 <= 1e-12 or m2 <= 1e-12:
        return 0.0
    dot = (n_srf[0] * n_msl[0] + n_srf[1] * n_msl[1] + n_srf[2] * n_msl[2]) / (m1 * m2)
    return math.degrees(math.acos(clamp(dot, -1.0, 1.0)))


def verify_footprint(
    sampler: Any,
    lat: float,
    lon: float,
    meta: dict[str, Any],
    half_span_km: float,
) -> dict[str, Any]:
    """Pass 2 high-res 5x5 footprint verification using exact surface_normal vs msl_normal."""
    radius_m = float(meta["equatorial_radius_m"])
    has_atmo = bool(meta.get("has_atmosphere"))
    rho0 = float(meta.get("sea_level_density") or 0.0)

    offsets = (-1.0, -0.5, 0.0, 0.5, 1.0)
    deg_per_km_lat = math.degrees(1000.0 / max(radius_m, 1.0))
    cos_lat = max(math.cos(math.radians(lat)), 0.05)
    deg_per_km_lon = deg_per_km_lat / cos_lat

    elevs: list[float] = []
    slopes: list[float] = []
    biomes: set[str] = set()
    center_elev = 0.0
    center_slope = 0.0
    center_biome = ""

    for oy in offsets:
        la = clamp(lat + oy * half_span_km * deg_per_km_lat, -89.9, 89.9)
        for ox in offsets:
            lo = wrap_lon(lon + ox * half_span_km * deg_per_km_lon)
            h = float(sampler.surface_height(la, lo))
            n_srf = sampler.surface_normal(la, lo)
            n_msl = sampler.msl_normal(la, lo)
            sl = _vec_slope_deg(n_srf, n_msl)
            bm = str(sampler.biome_at(la, lo))
            elevs.append(h)
            slopes.append(sl)
            biomes.add(bm)
            if ox == 0.0 and oy == 0.0:
                center_elev = h
                center_slope = sl
                center_biome = bm

    air_pct = 0.0
    if has_atmo and rho0 > 0.0:
        air_pct = round(float(sampler.density_at(center_elev)) / rho0 * 100.0, 1)

    return {
        "center_elev_m": round(center_elev, 1),
        "center_slope_deg": round(center_slope, 2),
        "footprint_mean_slope_deg": round(sum(slopes) / len(slopes), 2),
        "footprint_max_slope_deg": round(max(slopes), 2),
        "footprint_elev_min_m": round(min(elevs), 1),
        "footprint_elev_max_m": round(max(elevs), 1),
        "footprint_half_span_km": round(half_span_km, 2),
        "footprint_biomes": sorted(biomes),
        "biome": center_biome,
        "air_density_pct": air_pct,
    }


def radial_biome_scan(
    sampler: Any,
    lat: float,
    lon: float,
    radius_m: float,
    center_biome: str,
) -> dict[str, Any]:
    """Probe concentric rings (5..50 km) to measure exact neighboring biome distances & bearings."""
    nearest: dict[str, tuple[float, float]] = {center_biome: (0.0, 0.0)}
    radii_km = (5.0, 10.0, 15.0, 20.0, 25.0, 35.0, 50.0)
    bearings = [i * 22.5 for i in range(16)]
    for dist in radii_km:
        for az in bearings:
            la, lo = destination_point(lat, lon, az, dist, radius_m)
            bm = str(sampler.biome_at(la, lo))
            if bm not in nearest:
                nearest[bm] = (dist, az)

    nearby = [
        {"biome": bm, "min_dist_km": round(d, 1), "bearing_deg": round(az, 1)}
        for bm, (d, az) in sorted(nearest.items(), key=lambda kv: (kv[1][0], kv[0]))
    ]
    b10 = sum(1 for item in nearby if item["min_dist_km"] <= 10.0)
    b25 = sum(1 for item in nearby if item["min_dist_km"] <= 25.0)
    b50 = sum(1 for item in nearby if item["min_dist_km"] <= 50.0)
    return {
        "biomes_10km": b10,
        "biomes_25km": b25,
        "biomes_50km": b50,
        "nearby_biomes": nearby,
    }


def finalize_hub_sites(
    verified_finalists: list[dict[str, Any]],
    grid: dict[str, Any],
    meta: dict[str, Any],
    count: int = 5,
    min_sep_deg: float = 28.0,
) -> list[dict[str, Any]]:
    _, p10, p90, _ = _elev_percentiles(grid["lats"], grid["elev_m"])
    has_atmo = bool(meta.get("has_atmosphere"))

    for cand in verified_finalists:
        cand["score"] = _score_hub_metrics(
            lat=cand["lat"],
            elev_m=cand["center_elev_m"],
            slope_mean_deg=cand["footprint_mean_slope_deg"],
            slope_max_deg=cand["footprint_max_slope_deg"],
            b10=cand["biomes_10km"],
            b25=cand["biomes_25km"],
            b50=cand["biomes_50km"],
            elev_p10=p10,
            elev_p90=p90,
            has_atmosphere=has_atmo,
        )

    ranked = sorted(verified_finalists, key=lambda d: d["score"], reverse=True)
    selected: list[dict[str, Any]] = []
    quad_counts = [0, 0, 0, 0]

    def _lon_quad(lon: float) -> int:
        return clamp_int(int((wrap_lon(lon) + 180.0) // 90.0), 0, 3)

    # Pass A: prefer well-spaced global coverage (<=2 hubs per 90-deg longitude quadrant,
    # genuinely landable pads <=5.5 deg mean / <=9.0 deg max slope).
    # Pass B/C: gracefully relax quadrant cap & spacing only if fewer than `count` exist.
    passes = (
        (min_sep_deg, 2, 5.5, 9.0),
        (min_sep_deg, 2, 99.0, 99.0),
        (max(18.0, min_sep_deg * 0.65), 3, 99.0, 99.0),
        (0.0, 99, 99.0, 99.0),
    )
    for sep, max_per_quad, max_mean_sl, max_max_sl in passes:
        for cand in ranked:
            if cand in selected:
                continue
            if cand["footprint_mean_slope_deg"] > max_mean_sl or cand["footprint_max_slope_deg"] > max_max_sl:
                continue
            q = _lon_quad(cand["lon"])
            if quad_counts[q] >= max_per_quad:
                continue
            if sep > 0 and any(angular_sep_deg(cand["lat"], cand["lon"], s["lat"], s["lon"]) < sep for s in selected):
                continue
            selected.append(cand)
            quad_counts[q] += 1
            if len(selected) >= count:
                break
        if len(selected) >= count:
            break

    # Final display order: highest verified score first
    selected.sort(key=lambda d: d["score"], reverse=True)

    out: list[dict[str, Any]] = []
    for idx, cand in enumerate(selected[:count], start=1):
        entry = dict(cand)
        entry["id"] = f"H{idx}"
        entry["role"] = "hub"
        out.append(entry)
    return out


def _score_proving_metrics(
    lat: float,
    elev_m: float,
    slope_mean_deg: float,
    slope_max_deg: float,
    elev_p10: float,
    elev_p90: float,
    has_atmosphere: bool,
    avoids_top2: bool,
) -> float:
    alat = abs(lat)
    eq_s = (28.0 - 0.2 * alat) if alat <= 15.0 else (25.0 - 2.8 * (alat - 15.0))
    if slope_mean_deg <= 3.0:
        mean_s = 34.0 - 4.5 * slope_mean_deg
    elif slope_mean_deg <= 5.0:
        mean_s = 20.5 - 8.5 * (slope_mean_deg - 3.0)
    else:
        mean_s = 3.5 - 16.0 * (slope_mean_deg - 5.0)
    if slope_max_deg <= 4.0:
        max_s = 20.0 - 2.5 * slope_max_deg
    elif slope_max_deg <= 8.0:
        max_s = 10.0 - 5.0 * (slope_max_deg - 4.0)
    else:
        max_s = -10.0 - 11.0 * (slope_max_deg - 8.0)
    en = clamp((elev_m - elev_p10) / max(elev_p90 - elev_p10, 100.0), -0.2, 1.5)
    elev_s = (34.0 if has_atmosphere else 20.0) * (1.0 - en)
    if has_atmosphere and elev_m > 1800.0:
        elev_s -= 18.0 * ((elev_m - 1800.0) / 1000.0)
    fresh_s = 14.0 if avoids_top2 else 0.0
    return round(eq_s + mean_s + max_s + elev_s + fresh_s, 2)


def select_and_verify_proving_sites(
    hub_sites: list[dict[str, Any]],
    grid: dict[str, Any],
    meta: dict[str, Any],
    sampler: Any,
    half_span_km: float,
) -> list[dict[str, Any]]:
    """For each Hub H_i, find, micro-refine & Pass-2 verify the best flat low-alt separate-biome Proving Site P_i."""
    lats: list[float] = grid["lats"]
    lons: list[float] = grid["lons"]
    elev_m: list[list[float]] = grid["elev_m"]
    slope_deg: list[list[float]] = grid["slope_deg"]
    biome_idx: list[list[int]] = grid["biome_idx"]
    biome_names: list[str] = grid["biome_names"]

    radius_m = float(meta["equatorial_radius_m"])
    has_atmo = bool(meta.get("has_atmosphere"))
    _, p10, p90, _ = _elev_percentiles(lats, elev_m)

    proving_sites: list[dict[str, Any]] = []
    for idx, hub in enumerate(hub_sites, start=1):
        hub_biome = hub["biome"]
        # Top 2 closest neighboring rover biomes within 25 km (excluding hub's own biome)
        hub_rover_biomes = [
            item["biome"]
            for item in hub.get("nearby_biomes", [])
            if item["min_dist_km"] <= 25.0 and item["biome"] != hub_biome
        ]
        top2_rover = set(hub_rover_biomes[:2])

        scored: list[tuple[float, float, int, int]] = []
        for dist_min, dist_max in ((15.0, 140.0), (10.0, 260.0)):
            scored.clear()
            for r, lat in enumerate(lats):
                for c, lon in enumerate(lons):
                    bm = biome_names[biome_idx[r][c]]
                    if bm == hub_biome:
                        continue
                    d_km = haversine_km(hub["lat"], hub["lon"], lat, lon, radius_m)
                    if d_km < dist_min or d_km > dist_max:
                        continue
                    base_s = _score_proving_metrics(
                        lat=lat,
                        elev_m=elev_m[r][c],
                        slope_mean_deg=slope_deg[r][c],
                        slope_max_deg=slope_deg[r][c],
                        elev_p10=p10,
                        elev_p90=p90,
                        has_atmosphere=has_atmo,
                        avoids_top2=(bm not in top2_rover),
                    )
                    # Gentle preference for 25..95 km adjacency
                    dist_s = 6.0 if 25.0 <= d_km <= 95.0 else 0.0
                    # Penalty if colliding with an already chosen proving site
                    crowd_pen = (
                        -25.0
                        if any(angular_sep_deg(lat, lon, p["lat"], p["lon"]) < 8.0 for p in proving_sites)
                        else 0.0
                    )
                    scored.append((base_s + dist_s + crowd_pen, d_km, r, c))
            if scored:
                break

        scored.sort(key=lambda t: t[0], reverse=True)
        # Pick top 3 well-spaced grid candidates for Pass 2 micro-refinement + footprint verification
        pre_top: list[tuple[float, float, int, int]] = []
        for item in scored:
            _, _, r, c = item
            if any(angular_sep_deg(lats[r], lons[c], lats[pr], lons[pc]) < 4.0 for _, _, pr, pc in pre_top):
                continue
            pre_top.append(item)
            if len(pre_top) >= 3:
                break

        best_entry: dict[str, Any] | None = None
        best_final_score = -1e9
        for _, _, r, c in pre_top:
            raw_lat, raw_lon = lats[r], lons[c]
            target_biome = biome_names[biome_idx[r][c]]
            lat, lon = refine_micro_pad(
                sampler,
                raw_lat,
                raw_lon,
                meta,
                required_biome=target_biome,
                forbid_biome=hub_biome,
            )
            fp = verify_footprint(sampler, lat, lon, meta, half_span_km)
            # Reject if high-res center biome actually turned out to match hub_biome
            if fp["biome"] == hub_biome and len(pre_top) > 1:
                continue
            avoids_top2 = fp["biome"] not in top2_rover
            total = _score_proving_metrics(
                lat=lat,
                elev_m=fp["center_elev_m"],
                slope_mean_deg=fp["footprint_mean_slope_deg"],
                slope_max_deg=fp["footprint_max_slope_deg"],
                elev_p10=p10,
                elev_p90=p90,
                has_atmosphere=has_atmo,
                avoids_top2=avoids_top2,
            )
            if total > best_final_score:
                best_final_score = total
                d_km_ref = haversine_km(hub["lat"], hub["lon"], lat, lon, radius_m)
                brng = round(bearing_deg(hub["lat"], hub["lon"], lat, lon), 1)
                untouched = [
                    item["biome"]
                    for item in hub.get("nearby_biomes", [])
                    if item["min_dist_km"] <= 25.0 and item["biome"] != fp["biome"]
                ]
                best_entry = {
                    "id": f"P{idx}",
                    "role": "proving",
                    "paired_hub_id": hub["id"],
                    "hub_biome": hub_biome,
                    "lat": lat,
                    "lon": lon,
                    "dist_to_hub_km": round(d_km_ref, 1),
                    "bearing_from_hub_deg": brng,
                    "avoids_top2_hub_biomes": avoids_top2,
                    "untouched_hub_biomes": untouched,
                    "score": total,
                    **fp,
                }

        if best_entry is not None:
            proving_sites.append(best_entry)

    return proving_sites


# ---------------------------------------------------------------------------
# Live kRPC Sampler & Pass 1 / Pass 2 Fetch
# ---------------------------------------------------------------------------
class _KRPCSampler:
    def __init__(self, body: Any) -> None:
        self.body = body
        self.rf = body.reference_frame

    def surface_height(self, lat: float, lon: float) -> float:
        return float(self.body.surface_height(lat, lon))

    def biome_at(self, lat: float, lon: float) -> str:
        return str(self.body.biome_at(lat, lon))

    def surface_normal(self, lat: float, lon: float) -> tuple[float, float, float]:
        n = self.body.surface_normal(lat, lon, self.rf)
        return (float(n[0]), float(n[1]), float(n[2]))

    def msl_normal(self, lat: float, lon: float) -> tuple[float, float, float]:
        n = self.body.msl_normal(lat, lon, self.rf)
        return (float(n[0]), float(n[1]), float(n[2]))

    def density_at(self, alt_m: float) -> float:
        return float(self.body.density_at(alt_m))


def fetch_body_survey(
    body_name: str,
    step_deg: float,
    maps_dir: Path,
    host: str | None = None,
    port: int = 50000,
) -> Path:
    from fsw.connection import connect

    conn = connect(name=f"OOPS Survey {body_name}", host=host, port=port)
    try:
        sc = conn.space_center
        bodies = sc.bodies
        body = None
        for bname, bobj in bodies.items():
            if bname.lower() == body_name.lower():
                body = bobj
                break
        if body is None:
            avail = ", ".join(sorted(bodies.keys()))
            raise SystemExit(f"Unknown body '{body_name}'. Available: {avail}")

        canonical_name = str(body.name)
        radius_m = float(body.equatorial_radius)
        has_atmo = bool(body.has_atmosphere)
        atmo_depth = float(body.atmosphere_depth) if has_atmo else 0.0
        rho0 = float(body.density_at(0.0)) if has_atmo else 0.0

        density_profile: list[list[float]] = []
        if has_atmo and rho0 > 0.0:
            max_h = min(atmo_depth, 20000.0)
            h = -2000.0
            while h <= max_h + 1e-6:
                density_profile.append([round(h, 1), float(body.density_at(h))])
                h += 500.0

        meta: dict[str, Any] = {
            "name": canonical_name,
            "equatorial_radius_m": round(radius_m, 1),
            "surface_gravity_ms2": round(float(body.surface_gravity), 3),
            "has_atmosphere": has_atmo,
            "atmosphere_depth_m": round(atmo_depth, 1),
            "sea_level_density": rho0,
            "density_profile": density_profile,
            "biomes_declared": sorted(str(b) for b in body.biomes),
            "step_deg": step_deg,
            "fetched_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

        # Build north-to-south lat grid [-85, +85] and west-to-east lon grid [-180, 180)
        n_lat_steps = int(round(170.0 / step_deg))
        lats = [round(85.0 - i * step_deg, 4) for i in range(n_lat_steps + 1)]
        n_lon_steps = int(round(360.0 / step_deg))
        lons = [round(-180.0 + i * step_deg, 4) for i in range(n_lon_steps)]

        print(
            f"[fetch] {canonical_name}: R={radius_m / 1000:.1f} km, g={meta['surface_gravity_ms2']:.2f} m/s^2, "
            f"atmo={'yes' if has_atmo else 'no'} | Pass 1 grid {len(lons)}x{len(lats)} ({len(lons) * len(lats)} cells)...",
            flush=True,
        )

        t0 = time.monotonic()
        elev_m: list[list[float]] = []
        biome_map: dict[str, int] = {}
        biome_names: list[str] = []
        biome_idx: list[list[int]] = []

        next_report = 10
        for r, lat in enumerate(lats):
            row_e: list[float] = []
            row_b: list[int] = []
            for lon in lons:
                h = float(body.surface_height(lat, lon))
                bm = str(body.biome_at(lat, lon))
                bi = biome_map.get(bm)
                if bi is None:
                    bi = len(biome_names)
                    biome_map[bm] = bi
                    biome_names.append(bm)
                row_e.append(round(h, 1))
                row_b.append(bi)
            elev_m.append(row_e)
            biome_idx.append(row_b)

            pct = int((r + 1) * 100 / len(lats))
            if pct >= next_report or r == len(lats) - 1:
                dt = time.monotonic() - t0
                print(f"[fetch] Pass 1: {pct:3d}% ({r + 1}/{len(lats)} rows, {dt:.1f}s)", flush=True)
                while next_report <= pct:
                    next_report += 10

        print("[fetch] Computing spherical slopes & biome-density grids...", flush=True)
        slope_deg = compute_grid_slopes(lats, lons, elev_m, radius_m)
        b10, b25, b50 = compute_grid_biome_density(lats, lons, biome_idx, radius_m)

        grid = {
            "lats": lats,
            "lons": lons,
            "biome_names": biome_names,
            "elev_m": elev_m,
            "biome_idx": biome_idx,
            "slope_deg": slope_deg,
            "biomes_10km": b10,
            "biomes_25km": b25,
            "biomes_50km": b50,
        }

        # Pass 2: 7x7 micro-pad flat-spot refinement + 5x5 exact touchdown footprint verification
        sampler = _KRPCSampler(body)
        half_span_km = 1.5 if radius_m >= 200_000.0 else 0.8
        pre_hubs = select_hub_pre_candidates(grid, meta, top_n=24, min_sep_deg=12.0)
        print(
            f"[fetch] Pass 2: micro-refining & verifying {len(pre_hubs)} hub finalists "
            f"(7x7 ±0.9 deg -> 5x5 ±{half_span_km:.2f} km + radial biome scan)...",
            flush=True,
        )
        verified_hubs: list[dict[str, Any]] = []
        for cand in pre_hubs:
            ref_lat, ref_lon = refine_micro_pad(sampler, cand["lat"], cand["lon"], meta)
            fp = verify_footprint(sampler, ref_lat, ref_lon, meta, half_span_km)
            rad = radial_biome_scan(sampler, ref_lat, ref_lon, radius_m, fp["biome"])
            verified_hubs.append({**cand, "lat": ref_lat, "lon": ref_lon, **fp, **rad})

        hub_sites = finalize_hub_sites(verified_hubs, grid, meta, count=5, min_sep_deg=28.0)

        print(
            f"[fetch] Pass 2: micro-refining & verifying paired separate-biome proving sites for {len(hub_sites)} hubs...",
            flush=True,
        )
        proving_sites = select_and_verify_proving_sites(hub_sites, grid, meta, sampler, half_span_km)

        survey = {
            "schema_version": 1,
            "body": meta,
            "grid": grid,
            "hub_sites": hub_sites,
            "proving_sites": proving_sites,
        }

        maps_dir.mkdir(parents=True, exist_ok=True)
        out_path = maps_dir / f"{canonical_name.lower()}_survey.json"
        out_path.write_text(json.dumps(survey, separators=(",", ":")), encoding="utf-8")
        dt_total = time.monotonic() - t0
        print(f"[fetch] Saved {out_path} ({len(hub_sites)} hubs, {len(proving_sites)} proving sites, {dt_total:.1f}s)", flush=True)
        return out_path
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Offline Rendering: Synthetic Base, Overlays, Static PNGs, Interactive HTML
# ---------------------------------------------------------------------------
def _elev_color(t: float) -> tuple[int, int, int]:
    """Subtle hypsometric tint from deep basin slate-blue to highland ochre-tan."""
    stops = (
        (0.00, (36, 52, 74)),
        (0.25, (74, 72, 68)),
        (0.50, (124, 92, 72)),
        (0.75, (164, 118, 86)),
        (1.00, (206, 174, 146)),
    )
    t = clamp(t, 0.0, 1.0)
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        if t0 <= t <= t1:
            u = (t - t0) / max(t1 - t0, 1e-6)
            return (
                int(c0[0] + (c1[0] - c0[0]) * u),
                int(c0[1] + (c1[1] - c0[1]) * u),
                int(c0[2] + (c1[2] - c0[2]) * u),
            )
    return stops[-1][1]


def build_synthetic_relief(grid: dict[str, Any], width: int = 1232, height: int = 616) -> Canvas:
    lats: list[float] = grid["lats"]
    lons: list[float] = grid["lons"]
    elev_m: list[list[float]] = grid["elev_m"]
    n_lat = len(lats)
    n_lon = len(lons)
    h_min = min(min(row) for row in elev_m)
    h_max = max(max(row) for row in elev_m)
    span = max(h_max - h_min, 1.0)
    step_lat = abs(lats[0] - lats[1]) if n_lat > 1 else 2.5
    step_lon = abs(lons[1] - lons[0]) if n_lon > 1 else 2.5
    lat_top = lats[0]
    lon_left = lons[0]

    buf = bytearray(width * height * 4)
    for y in range(height):
        lat = 90.0 - (y + 0.5) / height * 180.0
        rf = clamp((lat_top - lat) / max(step_lat, 1e-6), 0.0, n_lat - 1.001)
        r0 = int(rf)
        r1 = min(n_lat - 1, r0 + 1)
        fy = rf - r0
        row0 = elev_m[r0]
        row1 = elev_m[r1]
        row_off = y * width * 4
        for x in range(width):
            lon = (x + 0.5) / width * 360.0 - 180.0
            cf = ((lon - lon_left) / max(step_lon, 1e-6)) % n_lon
            c0 = int(cf) % n_lon
            c1 = (c0 + 1) % n_lon
            fx = cf - math.floor(cf)
            h = (
                row0[c0] * (1 - fx) * (1 - fy)
                + row0[c1] * fx * (1 - fy)
                + row1[c0] * (1 - fx) * fy
                + row1[c1] * fx * fy
            )
            # Simple NW directional hillshade
            dhx = row0[c1] - row0[c0]
            dhy = row1[c0] - row0[c0]
            shade = clamp(0.88 + (-dhx * 0.5 - dhy * 0.5) / (span * 0.18), 0.55, 1.25)
            cr, cg, cb = _elev_color((h - h_min) / span)
            oi = row_off + x * 4
            buf[oi] = clamp_int(int(cr * shade), 0, 255)
            buf[oi + 1] = clamp_int(int(cg * shade), 0, 255)
            buf[oi + 2] = clamp_int(int(cb * shade), 0, 255)
            buf[oi + 3] = 255
    return Canvas(width, height, buf)


def _grid_cell_at(grid: dict[str, Any], lat: float, lon: float) -> tuple[int, int]:
    lats = grid["lats"]
    lons = grid["lons"]
    n_lat = len(lats)
    n_lon = len(lons)
    step_lat = abs(lats[0] - lats[1]) if n_lat > 1 else 2.5
    step_lon = abs(lons[1] - lons[0]) if n_lon > 1 else 2.5
    r = clamp_int(int(round((lats[0] - lat) / max(step_lat, 1e-6))), 0, n_lat - 1)
    c = int(round((wrap_lon(lon) - lons[0]) / max(step_lon, 1e-6))) % n_lon
    return r, c


def _detect_biome_edges_from_png(biome_buf: bytearray, w: int, h: int) -> bytearray:
    mask = bytearray(w * h)
    for y in range(h - 1):
        row = y * w
        row_n = (y + 1) * w
        for x in range(w):
            x_n = (x + 1) % w
            i0 = (row + x) * 4
            ir = (row + x_n) * 4
            ib = (row_n + x) * 4
            if (
                abs(biome_buf[i0] - biome_buf[ir])
                + abs(biome_buf[i0 + 1] - biome_buf[ir + 1])
                + abs(biome_buf[i0 + 2] - biome_buf[ir + 2])
                > 18
                or abs(biome_buf[i0] - biome_buf[ib])
                + abs(biome_buf[i0 + 1] - biome_buf[ib + 1])
                + abs(biome_buf[i0 + 2] - biome_buf[ib + 2])
                > 18
            ):
                mask[row + x] = 1
    return mask


def _detect_biome_edges_from_grid(grid: dict[str, Any], w: int, h: int) -> bytearray:
    biome_idx = grid["biome_idx"]
    mask = bytearray(w * h)
    prev_row = [0] * w
    for y in range(h):
        lat = 90.0 - (y + 0.5) / h * 180.0
        cur_row = [0] * w
        for x in range(w):
            lon = (x + 0.5) / w * 360.0 - 180.0
            r, c = _grid_cell_at(grid, lat, lon)
            cur_row[x] = biome_idx[r][c]
        if y > 0:
            row_off = y * w
            for x in range(w):
                if cur_row[x] != prev_row[x] or cur_row[x] != cur_row[(x + 1) % w]:
                    mask[row_off + x] = 1
        prev_row = cur_row
    return mask


def _load_base_and_edges(
    survey: dict[str, Any], assets: dict[str, Path]
) -> tuple[Canvas, bytearray, int, int]:
    """Load SCANsat base image (visual + subtle elevation) and high-res biome edge mask."""
    grid = survey["grid"]
    base_canvas: Canvas
    if "visual" in assets:
        w, h, vbuf = decode_png_rgba(assets["visual"])
        if "elevation" in assets:
            ew, eh, ebuf = decode_png_rgba(assets["elevation"])
            if ew == w and eh == h:
                for i in range(0, w * h * 4, 4):
                    vbuf[i] = int(vbuf[i] * 0.78 + ebuf[i] * 0.14)
                    vbuf[i + 1] = int(vbuf[i + 1] * 0.78 + ebuf[i + 1] * 0.14)
                    vbuf[i + 2] = int(vbuf[i + 2] * 0.78 + ebuf[i + 2] * 0.14)
            else:
                for i in range(0, w * h * 4, 4):
                    vbuf[i] = int(vbuf[i] * 0.88)
                    vbuf[i + 1] = int(vbuf[i + 1] * 0.88)
                    vbuf[i + 2] = int(vbuf[i + 2] * 0.88)
        else:
            for i in range(0, w * h * 4, 4):
                vbuf[i] = int(vbuf[i] * 0.88)
                vbuf[i + 1] = int(vbuf[i + 1] * 0.88)
                vbuf[i + 2] = int(vbuf[i + 2] * 0.88)
        base_canvas = Canvas(w, h, vbuf)
    elif "elevation" in assets:
        w, h, ebuf = decode_png_rgba(assets["elevation"])
        for i in range(0, w * h * 4, 4):
            ebuf[i] = int(ebuf[i] * 0.88)
            ebuf[i + 1] = int(ebuf[i + 1] * 0.88)
            ebuf[i + 2] = int(ebuf[i + 2] * 0.88)
        base_canvas = Canvas(w, h, ebuf)
    else:
        w, h = 1232, 616
        base_canvas = build_synthetic_relief(grid, w, h)

    if "biome" in assets:
        bw, bh, bbuf = decode_png_rgba(assets["biome"])
        if bw == w and bh == h:
            edges = _detect_biome_edges_from_png(bbuf, w, h)
        else:
            edges = _detect_biome_edges_from_grid(grid, w, h)
    else:
        edges = _detect_biome_edges_from_grid(grid, w, h)

    return base_canvas, edges, w, h


def _apply_grid_overlays(
    canvas: Canvas,
    edges: bytearray,
    grid: dict[str, Any],
    w: int,
    h: int,
) -> None:
    slope_deg = grid["slope_deg"]
    b25 = grid["biomes_25km"]
    lats = grid["lats"]
    lons = grid["lons"]
    n_lat = len(lats)
    n_lon = len(lons)
    step_lat = abs(lats[0] - lats[1]) if n_lat > 1 else 2.5
    step_lon = abs(lons[1] - lons[0]) if n_lon > 1 else 2.5
    lat0 = lats[0]
    lon0 = lons[0]

    # Precompute row/col lookup tables for speed
    row_lut = [
        clamp_int(int(round((lat0 - (90.0 - (y + 0.5) / h * 180.0)) / max(step_lat, 1e-6))), 0, n_lat - 1)
        for y in range(h)
    ]
    col_lut = [
        int(round((((x + 0.5) / w * 360.0 - 180.0) - lon0) / max(step_lon, 1e-6))) % n_lon
        for x in range(w)
    ]

    buf = canvas.buf
    for y in range(h):
        r = row_lut[y]
        s_row = slope_deg[r]
        b_row = b25[r]
        row_px = y * w
        for x in range(w):
            c = col_lut[x]
            sl = s_row[c]
            bc = b_row[c]
            idx = (row_px + x) * 4

            # Slope hazard tint (>4 deg amber, >8 deg red)
            if sl > 8.0:
                a = 100
                inv = 255 - a
                buf[idx] = (239 * a + buf[idx] * inv) // 255
                buf[idx + 1] = (68 * a + buf[idx + 1] * inv) // 255
                buf[idx + 2] = (68 * a + buf[idx + 2] * inv) // 255
            elif sl > 4.0:
                a = 62
                inv = 255 - a
                buf[idx] = (245 * a + buf[idx] * inv) // 255
                buf[idx + 1] = (158 * a + buf[idx + 1] * inv) // 255
                buf[idx + 2] = (11 * a + buf[idx + 2] * inv) // 255

            # Biome-junction highlight (>=3 biomes within 25 km)
            if bc >= 3:
                a = 95 if bc >= 4 else 58
                inv = 255 - a
                buf[idx] = (34 * a + buf[idx] * inv) // 255
                buf[idx + 1] = (211 * a + buf[idx + 1] * inv) // 255
                buf[idx + 2] = (238 * a + buf[idx + 2] * inv) // 255

            # Biome boundary lines
            if edges[row_px + x]:
                a = 125
                inv = 255 - a
                buf[idx] = (248 * a + buf[idx] * inv) // 255
                buf[idx + 1] = (250 * a + buf[idx + 1] * inv) // 255
                buf[idx + 2] = (252 * a + buf[idx + 2] * inv) // 255


def render_layered_atlas(survey: dict[str, Any], assets: dict[str, Path], out_path: Path) -> Path:
    meta = survey["body"]
    grid = survey["grid"]
    hubs: list[dict[str, Any]] = survey["hub_sites"]
    provings: list[dict[str, Any]] = survey["proving_sites"]
    radius_m = float(meta["equatorial_radius_m"])

    map_canvas, edges, w, h = _load_base_and_edges(survey, assets)
    _apply_grid_overlays(map_canvas, edges, grid, w, h)

    # 30 deg graticule + axis labels
    grat_rgba = (203, 213, 225, 58)
    for lon in range(-150, 180, 30):
        x, _ = lon_lat_to_xy(lon, 0.0, w, h)
        xi = int(round(x))
        map_canvas.draw_line(xi, 0, xi, h - 1, grat_rgba, thickness=1)
        lbl = f"{lon:+d}" if lon != 0 else "0"
        map_canvas.draw_text(xi + 3, h - 13, lbl, (226, 232, 240, 210), bg_rgba=(15, 23, 42, 165), pad=1)
    for lat in range(-60, 90, 30):
        _, y = lon_lat_to_xy(0.0, lat, w, h)
        yi = int(round(y))
        col = (226, 232, 240, 110) if lat == 0 else grat_rgba
        map_canvas.draw_line(0, yi, w - 1, yi, col, thickness=1)
        lbl = f"{lat:+d}" if lat != 0 else "EQ"
        map_canvas.draw_text(4, yi - 10, lbl, (226, 232, 240, 210), bg_rgba=(15, 23, 42, 165), pad=1)

    # Equatorial belt +/-15 deg dashed markers
    for belt_lat in (-15.0, 15.0):
        _, yb = lon_lat_to_xy(0.0, belt_lat, w, h)
        map_canvas.draw_line(0, int(round(yb)), w - 1, int(round(yb)), (148, 163, 184, 115), dash_on=6, dash_off=6)

    proj = lambda lo, la: lon_lat_to_xy(lo, la, w, h)

    # Hub-Proving dashed links + 25 km rover rings
    hub_by_id = {h_s["id"]: h_s for h_s in hubs}
    for p_s in provings:
        h_s = hub_by_id.get(p_s["paired_hub_id"])
        if h_s is None:
            continue
        hx, hy = proj(h_s["lon"], h_s["lat"])
        px, py = proj(p_s["lon"], p_s["lat"])
        if abs(px - hx) < w * 0.45:
            map_canvas.draw_line(
                int(round(hx)), int(round(hy)), int(round(px)), int(round(py)),
                (251, 191, 36, 195), thickness=1, dash_on=4, dash_off=3
            )

    for h_s in hubs:
        draw_geodesic_ring(
            map_canvas, h_s["lat"], h_s["lon"], 25.0, radius_m, proj, (16, 185, 129, 210), thickness=1
        )

    # Draw Proving pins first, then Hub pins on top with smart opposite label offsets
    prov_by_hub = {p["paired_hub_id"]: p for p in provings}
    for p_s in provings:
        px, py = proj(p_s["lon"], p_s["lat"])
        pxi, pyi = int(round(px)), int(round(py))
        h_s = hub_by_id.get(p_s["paired_hub_id"])
        ox, oy = 15, 11
        if h_s is not None:
            hx, hy = proj(h_s["lon"], h_s["lat"])
            dx, dy = px - hx, py - hy
            ox = 15 if dx >= 0 else -15
            oy = 11 if dy >= 0 else -11
        map_canvas.draw_crosshair(pxi, pyi, 7, (251, 191, 36, 245), gap=2)
        map_canvas.draw_badge(pxi + ox, pyi + oy, p_s["id"], (217, 119, 6, 245), (255, 255, 255, 255))

    for h_s in hubs:
        hx, hy = proj(h_s["lon"], h_s["lat"])
        hxi, hyi = int(round(hx)), int(round(hy))
        p_s = prov_by_hub.get(h_s["id"])
        ox, oy = -15, -12
        if p_s is not None:
            px, py = proj(p_s["lon"], p_s["lat"])
            dx, dy = hx - px, hy - py
            ox = 15 if dx >= 0 else -15
            oy = 12 if dy >= 0 else -12
        map_canvas.draw_crosshair(hxi, hyi, 9, (16, 185, 129, 255), gap=2)
        map_canvas.draw_badge(hxi + ox, hyi + oy, h_s["id"], (5, 150, 105, 250), (255, 255, 255, 255))

    # Append dark bottom legend & ranked summary bar (auto-stacks cleanly if map width < 1100)
    wide_legend = w >= 1100
    legend_h = 198 if wide_legend else 352
    full = Canvas(w, h + legend_h, fill=(15, 23, 42, 255))
    full.blit(map_canvas, 0, 0)
    full.draw_line(0, h, w - 1, h, (51, 65, 85, 255), thickness=2)

    atmo_str = f"Atmo {meta['atmosphere_depth_m']/1000:.0f} km (SL {meta['sea_level_density']:.3f} kg/m3)" if meta["has_atmosphere"] else "Airless"
    title = (
        f"OOPS PLANETARY ATLAS: {meta['name'].upper()}  |  R={radius_m/1000:.1f} km  "
        f"g={meta['surface_gravity_ms2']:.2f} m/s2  {atmo_str}  |  Grid {meta['step_deg']} deg"
    )
    full.draw_text(14, h + 10, title[: max(40, (w - 28) // 6)], (248, 250, 252, 255), scale=1)

    # Color swatches row
    swatches = [
        ((5, 150, 105, 255), "H1-H5 Hub/Rover (+25km ring)"),
        ((217, 119, 6, 255), "P1-P5 Proving (Sep. Biome)"),
        ((34, 211, 238, 220), ">=3 Biomes/25km"),
        ((245, 158, 11, 220), "Slope >4 deg"),
        ((239, 68, 68, 235), "Slope >8 deg"),
        ((248, 250, 252, 200), "Biome Border"),
    ]
    sx = 14
    sy = h + 26
    for col, lbl in swatches:
        tw_est = len(lbl) * 6 + 26
        if sx + tw_est > w - 10 and sx > 14:
            sx = 14
            sy += 13
        full.fill_rect(sx, sy, 10, 8, col)
        full.draw_rect(sx, sy, 10, 8, (148, 163, 184, 180))
        tw, _ = full.draw_text(sx + 14, sy + 1, lbl, (203, 213, 225, 255))
        sx += tw + 22

    # Summary table (2-column on >=1100 px maps, stacked on narrower maps)
    table_y = sy + 16
    col2_x = int(w * 0.46) if wide_legend else 14
    col2_y = table_y if wide_legend else (table_y + 146)
    max_hub_chars = (col2_x - 24) // 6 if wide_legend else (w - 28) // 6
    max_prov_chars = (w - col2_x - 14) // 6 if wide_legend else (w - 28) // 6
    if wide_legend:
        full.draw_line(col2_x - 10, table_y - 2, col2_x - 10, h + legend_h - 8, (51, 65, 85, 255))

    full.draw_text(14, table_y, "HUB / ROVER SITES (H1-H5)"[:max_hub_chars], (16, 185, 129, 255))
    hub_hdr = f"{'ID':<3} {'LAT':>7} {'LON':>8}  {'BIOME':<15} {'ELEV':>7}  {'MEAN/MAX':>9}  {'B25':>3}"
    full.draw_text(14, table_y + 11, hub_hdr[:max_hub_chars], (148, 163, 184, 255))

    full.draw_text(col2_x, col2_y, "PROVING SITES (P1-P5)"[:max_prov_chars], (251, 191, 36, 255))
    prov_hdr = f"{'ID':<3} {'PAIR':<4} {'DIST':>5}  {'LAT':>7} {'LON':>8}  {'BIOME':<15} {'ELEV':>7}  {'MEAN/MAX':>9} {'AIR%':>5}"
    full.draw_text(col2_x, col2_y + 11, prov_hdr[:max_prov_chars], (148, 163, 184, 255))

    for i, h_s in enumerate(hubs[:5]):
        ry = table_y + 24 + i * 23
        bm = (h_s["biome"][:14] + ".") if len(h_s["biome"]) > 15 else h_s["biome"]
        sl_s = f"{h_s['footprint_mean_slope_deg']:.1f}/{h_s['footprint_max_slope_deg']:.1f}d"
        line = (
            f"{h_s['id']:<3} {fmt_lat(h_s['lat']):>7} {fmt_lon(h_s['lon']):>8}  "
            f"{bm:<15} {h_s['center_elev_m']:>6.0f}m  {sl_s:>9}  {h_s['biomes_25km']:>3}"
        )
        full.draw_text(14, ry, line[:max_hub_chars], (226, 232, 240, 255))
        nb_str = ", ".join(f"{n['biome'][:10]}({n['min_dist_km']:.0f}k)" for n in h_s.get("nearby_biomes", [])[:4])
        full.draw_text(38, ry + 10, nb_str[: max(10, max_hub_chars - 4)], (148, 163, 184, 255))

    for i, p_s in enumerate(provings[:5]):
        ry = col2_y + 24 + i * 23
        bm = (p_s["biome"][:14] + ".") if len(p_s["biome"]) > 15 else p_s["biome"]
        sl_s = f"{p_s['footprint_mean_slope_deg']:.1f}/{p_s['footprint_max_slope_deg']:.1f}d"
        air_s = f"{p_s['air_density_pct']:.0f}%" if meta["has_atmosphere"] else "n/a"
        dist_s = f"{p_s['dist_to_hub_km']:.0f}k"
        line = (
            f"{p_s['id']:<3} {p_s['paired_hub_id']:<4} {dist_s:>5}  "
            f"{fmt_lat(p_s['lat']):>7} {fmt_lon(p_s['lon']):>8}  "
            f"{bm:<15} {p_s['center_elev_m']:>6.0f}m  {sl_s:>9} {air_s:>5}"
        )
        full.draw_text(col2_x, ry, line[:max_prov_chars], (226, 232, 240, 255))
        untouched = ", ".join(b[:11] for b in p_s.get("untouched_hub_biomes", [])[:4])
        full.draw_text(col2_x + 24, ry + 10, f"Untouched hub biomes: {untouched}"[: max(10, max_prov_chars - 4)], (148, 163, 184, 255))

    encode_png_rgba(out_path, full.w, full.h, full.buf)
    return out_path


def render_candidates_zoom(survey: dict[str, Any], assets: dict[str, Path], out_path: Path) -> Path:
    """Render a 2x3 contact sheet zooming in on H1-H5 + paired P1-P5 plus summary tile."""
    meta = survey["body"]
    grid = survey["grid"]
    hubs: list[dict[str, Any]] = survey["hub_sites"]
    provings: list[dict[str, Any]] = survey["proving_sites"]
    radius_m = float(meta["equatorial_radius_m"])
    prov_by_hub = {p["paired_hub_id"]: p for p in provings}

    base_map, edges, src_w, src_h = _load_base_and_edges(survey, assets)
    _apply_grid_overlays(base_map, edges, grid, src_w, src_h)

    tile_w = 480
    map_h = 316
    cap_h = 56
    tile_h = map_h + cap_h
    pad = 14
    header_h = 46
    sheet_w = pad * 4 + tile_w * 3
    sheet_h = header_h + pad * 3 + tile_h * 2

    sheet = Canvas(sheet_w, sheet_h, fill=(10, 15, 28, 255))
    sheet.draw_text(
        pad,
        14,
        f"OOPS CANDIDATE LANDING ZONES - {meta['name'].upper()}  (5/10/25 km Rover Rings + Paired Proving Sites)",
        (248, 250, 252, 255),
        scale=1,
    )
    sheet.draw_text(
        pad,
        28,
        "Emerald = Hub/Rover (H1-H5)   |   Gold = Adjacent Separate-Biome Proving Pad (P1-P5)   |   White = Biome Border   |   Amber/Red = Slope >4/>8 deg",
        (148, 163, 184, 255),
        scale=1,
    )

    deg_per_km = math.degrees(1000.0 / max(radius_m, 1.0))

    for idx, h_s in enumerate(hubs[:5]):
        row = idx // 3
        col = idx % 3
        tx = pad + col * (tile_w + pad)
        ty = header_h + pad + row * (tile_h + pad)

        p_s = prov_by_hub.get(h_s["id"])
        # Center tile between H_i and P_i (weighted toward H_i) so both + 25 km ring fit cleanly
        if p_s is not None:
            dlon = ((p_s["lon"] - h_s["lon"] + 540.0) % 360.0) - 180.0
            c_lat = h_s["lat"] + (p_s["lat"] - h_s["lat"]) * 0.35
            c_lon = wrap_lon(h_s["lon"] + dlon * 0.35)
            span_km = max(72.0, p_s["dist_to_hub_km"] * 1.45 + 32.0)
        else:
            c_lat, c_lon = h_s["lat"], h_s["lon"]
            span_km = 76.0

        lat_span = clamp(span_km * deg_per_km, 8.0, 70.0)
        cos_c = max(math.cos(math.radians(c_lat)), 0.25)
        lon_span = clamp(lat_span * (tile_w / map_h) / cos_c, 10.0, 120.0)

        tile_map = crop_and_scale_rgba(base_map.buf, src_w, src_h, c_lon, c_lat, lon_span, lat_span, tile_w, map_h)

        def _tile_proj(lo: float, la: float) -> tuple[float, float]:
            dlo = ((lo - c_lon + 540.0) % 360.0) - 180.0
            px = (dlo / lon_span + 0.5) * tile_w
            py = (0.5 - (la - c_lat) / lat_span) * map_h
            return px, py

        # Rover rings: 5 km (dashed), 10 km, 25 km around H_i
        draw_geodesic_ring(tile_map, h_s["lat"], h_s["lon"], 5.0, radius_m, _tile_proj, (110, 231, 183, 185), dash_on=3, dash_off=3)
        draw_geodesic_ring(tile_map, h_s["lat"], h_s["lon"], 10.0, radius_m, _tile_proj, (52, 211, 153, 215))
        draw_geodesic_ring(tile_map, h_s["lat"], h_s["lon"], 25.0, radius_m, _tile_proj, (16, 185, 129, 240), thickness=2)

        # Ring labels on east side
        for r_km, r_lbl in ((10.0, "10k"), (25.0, "25k")):
            la_r, lo_r = destination_point(h_s["lat"], h_s["lon"], 90.0, r_km, radius_m)
            rx, ry = _tile_proj(lo_r, la_r)
            tile_map.draw_text(int(rx) + 2, int(ry) - 4, r_lbl, (167, 243, 208, 240), bg_rgba=(15, 23, 42, 175), pad=1)

        hx, hy = _tile_proj(h_s["lon"], h_s["lat"])
        hxi, hyi = int(round(hx)), int(round(hy))

        if p_s is not None:
            px, py = _tile_proj(p_s["lon"], p_s["lat"])
            pxi, pyi = int(round(px)), int(round(py))
            tile_map.draw_line(hxi, hyi, pxi, pyi, (251, 191, 36, 225), thickness=1, dash_on=5, dash_off=4)
            mx, my = (hxi + pxi) // 2, (hyi + pyi) // 2
            tile_map.draw_text(
                mx + 4, my - 5, f"{p_s['dist_to_hub_km']:.0f}km {compass_dir(p_s['bearing_from_hub_deg'])}",
                (253, 224, 71, 255), bg_rgba=(15, 23, 42, 190), pad=1
            )
            tile_map.draw_crosshair(pxi, pyi, 10, (251, 191, 36, 255), gap=3)
            tile_map.draw_badge(pxi + 16, pyi + 12, p_s["id"], (217, 119, 6, 250))

        tile_map.draw_crosshair(hxi, hyi, 11, (16, 185, 129, 255), gap=3)
        tile_map.draw_badge(hxi - 16, hyi - 14, h_s["id"], (5, 150, 105, 255))

        # Top-left coordinate header pill
        tile_map.draw_text(
            8, 8,
            f"ZONE {idx + 1}: {h_s['id']} + {p_s['id'] if p_s else '---'}  (span ~{span_km:.0f} km)",
            (248, 250, 252, 255), bg_rgba=(15, 23, 42, 200), pad=3
        )

        # Assemble tile frame + caption strip
        sheet.blit(tile_map, tx, ty)
        sheet.fill_rect(tx, ty + map_h, tile_w, cap_h, (15, 23, 42, 255))
        sheet.draw_rect(tx, ty, tile_w, tile_h, (51, 65, 85, 255))

        h_line = (
            f"{h_s['id']} {fmt_lat(h_s['lat'])} {fmt_lon(h_s['lon'])} | {h_s['biome'][:14]} | "
            f"{h_s['center_elev_m']:.0f}m | {h_s['footprint_mean_slope_deg']:.1f}/{h_s['footprint_max_slope_deg']:.1f}d | {h_s['biomes_25km']}b"
        )
        sheet.draw_text(tx + 8, ty + map_h + 7, h_line[:77], (167, 243, 208, 255))

        if p_s is not None:
            air_txt = f" | air {p_s['air_density_pct']:.0f}%" if meta["has_atmosphere"] else ""
            p_line = (
                f"{p_s['id']} {fmt_lat(p_s['lat'])} {fmt_lon(p_s['lon'])} | {p_s['biome'][:14]} | "
                f"{p_s['center_elev_m']:.0f}m | {p_s['footprint_mean_slope_deg']:.1f}/{p_s['footprint_max_slope_deg']:.1f}d{air_txt}"
            )
            sheet.draw_text(tx + 8, ty + map_h + 22, p_line[:77], (253, 224, 71, 255))
            nb_txt = "Rover <=25k: " + ", ".join(
                f"{n['biome'][:10]}({n['min_dist_km']:.0f}k)" for n in h_s.get("nearby_biomes", []) if n["min_dist_km"] <= 25.0
            )
            sheet.draw_text(tx + 8, ty + map_h + 38, nb_txt[:77], (148, 163, 184, 255))

    # Tile 6: Scoreboard & Mission-Planning Legend
    t6x = pad + 2 * (tile_w + pad)
    t6y = header_h + pad + 1 * (tile_h + pad)
    sheet.fill_rect(t6x, t6y, tile_w, tile_h, (15, 23, 42, 255))
    sheet.draw_rect(t6x, t6y, tile_w, tile_h, (51, 65, 85, 255))
    sheet.draw_text(t6x + 12, t6y + 12, "SURVEY SCOREBOARD & LEGEND", (248, 250, 252, 255))
    sheet.draw_line(t6x + 12, t6y + 24, t6x + tile_w - 12, t6y + 24, (51, 65, 85, 255))

    legend_lines = [
        ((16, 185, 129, 255), "H1-H5  Equatorial Hub/Rover corridors (high biome density)"),
        ((251, 191, 36, 255), "P1-P5  Paired separate-biome proving sites (flat/low-alt)"),
        ((110, 231, 183, 255), "Rings  True geodesic 5 km (dashed), 10 km, 25 km"),
        ((34, 211, 238, 255), "Cyan   Biome-junction hotspot (>=3 biomes within 25 km)"),
        ((245, 158, 11, 255), "Amber  Grid slope > 4 deg   |   Red: > 8 deg"),
    ]
    ly = t6y + 34
    for col, txt in legend_lines:
        sheet.fill_rect(t6x + 12, ly, 8, 7, col)
        sheet.draw_text(t6x + 26, ly, txt, (203, 213, 225, 255))
        ly += 15

    sheet.draw_line(t6x + 12, ly + 4, t6x + tile_w - 12, ly + 4, (51, 65, 85, 255))
    ly += 14
    sb_hdr = f"{'PAIR':<5} {'HUB BIOME':<13} {'B25':>3} {'MEAN/MAX':>9} | {'PROVING BIOME':<13} {'AIR%':>5}"
    sheet.draw_text(t6x + 12, ly, sb_hdr, (148, 163, 184, 255))
    ly += 15
    for h_s in hubs[:5]:
        p_s = prov_by_hub.get(h_s["id"])
        p_bm = p_s["biome"][:13] if p_s else "---"
        air_s = f"{p_s['air_density_pct']:.0f}%" if (p_s and meta["has_atmosphere"]) else "n/a"
        sl_s = f"{h_s['footprint_mean_slope_deg']:.1f}/{h_s['footprint_max_slope_deg']:.1f}d"
        pair_s = f"{h_s['id']}/{p_s['id'] if p_s else '--'}"
        row_s = f"{pair_s:<5} {h_s['biome'][:13]:<13} {h_s['biomes_25km']:>3} {sl_s:>9} | {p_bm:<13} {air_s:>5}"
        sheet.draw_text(t6x + 12, ly, row_s, (226, 232, 240, 255))
        ly += 18

    ly += 10
    sheet.draw_text(t6x + 12, ly, f"Body: {meta['name']}  R={radius_m/1000:.1f} km  g={meta['surface_gravity_ms2']:.2f} m/s2", (148, 163, 184, 255))
    sheet.draw_text(t6x + 12, ly + 14, f"Declared biomes: {len(meta.get('biomes_declared', []))}  |  Fetched: {meta.get('fetched_utc', '')}", (148, 163, 184, 255))
    sheet.draw_text(t6x + 12, ly + 28, "Footprint verification: exact 5x5 kRPC surface_normal vs msl_normal", (148, 163, 184, 255))

    encode_png_rgba(out_path, sheet.w, sheet.h, sheet.buf)
    return out_path


def render_html_atlas(survey: dict[str, Any], assets: dict[str, Path], out_path: Path) -> Path:
    meta = survey["body"]
    body_name = str(meta["name"])
    body_lower = body_name.lower()

    available_layers = {layer: f"assets/{body_lower}_{layer}.png" for layer in SCANSAT_LAYERS if layer in assets}
    payload = {
        "body": meta,
        "grid": survey["grid"],
        "hub_sites": survey["hub_sites"],
        "proving_sites": survey["proving_sites"],
        "available_layers": available_layers,
    }
    # Escape closing script tag safely inside embedded JSON
    payload_json = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")

    title_esc = html.escape(f"OOPS Planetary Atlas — {body_name}")
    atmo_badge = (
        f"Atmo {meta['atmosphere_depth_m']/1000:.0f} km (SL {meta['sea_level_density']:.3f} kg/m³)"
        if meta["has_atmosphere"]
        else "Airless"
    )

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{title_esc}</title>
<style>
  :root {{
    --bg: #0b1120;
    --panel: #111827;
    --card: #1e293b;
    --border: #334155;
    --text: #e2e8f0;
    --muted: #94a3b8;
    --hub: #10b981;
    --prov: #f59e0b;
    --cyan: #22d3ee;
    --danger: #ef4444;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; background: var(--bg); color: var(--text);
    font: 13px/1.45 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    display: flex; flex-direction: column; height: 100vh; overflow: hidden;
  }}
  header {{
    display: flex; align-items: center; justify-content: space-between;
    padding: 10px 16px; background: var(--panel); border-bottom: 1px solid var(--border);
    gap: 12px; flex-wrap: wrap;
  }}
  header h1 {{ margin: 0; font-size: 15px; letter-spacing: 0.04em; }}
  .stats {{ display: flex; gap: 12px; color: var(--muted); font-size: 12px; flex-wrap: wrap; }}
  .stats span strong {{ color: var(--text); }}
  .layout {{ display: flex; flex: 1; min-height: 0; }}
  aside {{
    width: 310px; min-width: 270px; background: var(--panel); border-right: 1px solid var(--border);
    overflow-y: auto; padding: 12px; display: flex; flex-direction: column; gap: 14px;
  }}
  .section {{
    background: var(--card); border: 1px solid var(--border); border-radius: 6px; padding: 10px;
  }}
  .section h2 {{
    margin: 0 0 8px 0; font-size: 11px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted);
  }}
  .layer-row {{
    display: grid; grid-template-columns: 18px 82px 1fr 34px; align-items: center; gap: 6px; margin-bottom: 6px;
  }}
  .layer-row input[type=range] {{ width: 100%; accent-color: var(--cyan); }}
  .check-row {{ display: flex; align-items: center; gap: 8px; margin-bottom: 5px; cursor: pointer; }}
  .telemetry-grid {{
    display: grid; grid-template-columns: 1fr 1fr; gap: 4px 10px; font-size: 12px;
  }}
  .telemetry-grid .k {{ color: var(--muted); }}
  .telemetry-grid .v {{ color: var(--text); text-align: right; }}
  main {{
    flex: 1; display: flex; flex-direction: column; min-width: 0; min-height: 0;
  }}
  .viewport-wrap {{
    position: relative; flex: 1; background: #050814; overflow: hidden; cursor: crosshair;
  }}
  .stage {{
    position: absolute; top: 0; left: 0; transform-origin: 0 0; width: 1232px; height: 616px;
  }}
  .stage img.base-layer, .stage canvas {{
    position: absolute; top: 0; left: 0; width: 1232px; height: 616px; image-rendering: auto;
    pointer-events: none; user-select: none;
  }}
  .map-controls {{
    position: absolute; top: 10px; right: 10px; display: flex; gap: 6px; z-index: 10;
  }}
  .map-controls button, .copy-btn {{
    background: rgba(15,23,42,0.88); color: var(--text); border: 1px solid var(--border);
    border-radius: 4px; padding: 4px 9px; font: inherit; font-size: 11px; cursor: pointer;
  }}
  .map-controls button:hover, .copy-btn:hover {{ border-color: var(--cyan); color: #fff; }}
  .hud-pill {{
    position: absolute; left: 10px; bottom: 10px; z-index: 10;
    background: rgba(15,23,42,0.88); border: 1px solid var(--border); border-radius: 4px;
    padding: 5px 10px; font-size: 12px; color: var(--text); pointer-events: none;
  }}
  .cards-tray {{
    height: 255px; background: var(--panel); border-top: 1px solid var(--border);
    display: flex; flex-direction: column; min-height: 180px;
  }}
  .tabs {{ display: flex; gap: 4px; padding: 6px 12px; border-bottom: 1px solid var(--border); }}
  .tab {{
    background: transparent; color: var(--muted); border: 1px solid transparent; border-radius: 4px;
    padding: 4px 10px; cursor: pointer; font: inherit; font-size: 12px;
  }}
  .tab.active {{ background: var(--card); color: var(--text); border-color: var(--border); }}
  .cards-list {{
    display: flex; gap: 10px; padding: 10px 12px; overflow-x: auto; flex: 1; align-items: stretch;
  }}
  .site-card {{
    min-width: 280px; max-width: 310px; background: var(--card); border: 1px solid var(--border);
    border-radius: 6px; padding: 9px 11px; cursor: pointer; display: flex; flex-direction: column; gap: 5px;
    transition: border-color 0.12s;
  }}
  .site-card:hover, .site-card.selected {{ border-color: var(--cyan); }}
  .site-card.hub .badge {{ background: #059669; }}
  .site-card.proving .badge {{ background: #d97706; }}
  .card-head {{ display: flex; align-items: center; justify-content: space-between; gap: 6px; }}
  .badge {{
    display: inline-block; padding: 1px 7px; border-radius: 3px; font-weight: 700; color: #fff; font-size: 12px;
  }}
  .card-meta {{ font-size: 11px; color: var(--muted); }}
  .card-meta strong {{ color: var(--text); }}
  .biomes-list {{ font-size: 11px; color: #cbd5e1; white-space: normal; overflow-y: auto; max-height: 76px; }}
</style>
</head>
<body>
<header>
  <h1>OOPS PLANETARY ATLAS — {html.escape(body_name.upper())}</h1>
  <div class="stats">
    <span>Radius <strong>{meta['equatorial_radius_m']/1000:.1f} km</strong></span>
    <span>Gravity <strong>{meta['surface_gravity_ms2']:.2f} m/s²</strong></span>
    <span>Env <strong>{html.escape(atmo_badge)}</strong></span>
    <span>Grid <strong>{meta['step_deg']}°</strong></span>
    <span>Biomes <strong>{len(meta.get('biomes_declared', []))}</strong></span>
  </div>
</header>

<div class="layout">
  <aside>
    <div class="section">
      <h2>SCANsat Base Layers</h2>
      <div id="layer-controls"></div>
    </div>

    <div class="section">
      <h2>kRPC Overlays</h2>
      <label class="check-row"><input type="checkbox" id="ov-biome-borders" checked /> Biome Boundaries</label>
      <label class="check-row"><input type="checkbox" id="ov-slope" checked /> Slope Hazard (&gt;3° / &gt;6°)</label>
      <label class="check-row"><input type="checkbox" id="ov-junctions" checked /> Biome-Junction Heatmap (&ge;3 / 25 km)</label>
      <label class="check-row"><input type="checkbox" id="ov-eq" checked /> Equatorial Belt (&plusmn;12° / &plusmn;15°)</label>
      <label class="check-row"><input type="checkbox" id="ov-grat" checked /> 30° Lat/Lon Graticule</label>
      <label class="check-row"><input type="checkbox" id="ov-pins" checked /> Candidate Pins &amp; Rover Rings</label>
    </div>

    <div class="section">
      <h2>Live Cursor Telemetry</h2>
      <div class="telemetry-grid" id="cursor-telemetry">
        <div class="k">Latitude</div><div class="v" id="t-lat">—</div>
        <div class="k">Longitude</div><div class="v" id="t-lon">—</div>
        <div class="k">Biome</div><div class="v" id="t-biome">—</div>
        <div class="k">Elevation</div><div class="v" id="t-elev">—</div>
        <div class="k">Grid Slope</div><div class="v" id="t-slope">—</div>
        <div class="k">Air Density</div><div class="v" id="t-air">—</div>
        <div class="k">Biomes 10/25/50k</div><div class="v" id="t-bcounts">—</div>
      </div>
    </div>
  </aside>

  <main>
    <div class="viewport-wrap" id="viewport">
      <div class="stage" id="stage">
        <canvas id="synthetic-base" width="1232" height="616"></canvas>
        <img id="img-visual" class="base-layer" alt="visual" />
        <img id="img-elevation" class="base-layer" alt="elevation" />
        <img id="img-biome" class="base-layer" alt="biome" />
        <img id="img-slope" class="base-layer" alt="slope" />
        <canvas id="overlay-grid" width="1232" height="616"></canvas>
        <canvas id="overlay-vec" width="1232" height="616"></canvas>
      </div>
      <div class="map-controls">
        <button id="btn-zoom-in">+</button>
        <button id="btn-zoom-out">-</button>
        <button id="btn-reset">Reset</button>
      </div>
      <div class="hud-pill" id="hud-pill">Move cursor over map for telemetry &bull; Wheel to zoom &bull; Drag to pan</div>
    </div>

    <div class="cards-tray">
      <div class="tabs">
        <button class="tab active" data-tab="all">All Sites (H1–H5 &amp; P1–P5)</button>
        <button class="tab" data-tab="hub">Hub / Rover Sites (H1–H5)</button>
        <button class="tab" data-tab="proving">Paired Proving Sites (P1–P5)</button>
      </div>
      <div class="cards-list" id="cards-list"></div>
    </div>
  </main>
</div>

<script id="survey-data" type="application/json">{payload_json}</script>
<script>
(() => {{
  const DATA = JSON.parse(document.getElementById("survey-data").textContent);
  const W = 1232, H = 616;
  const BODY = DATA.body;
  const GRID = DATA.grid;
  const R_KM = BODY.equatorial_radius_m / 1000.0;
  const LAYERS = ["visual", "elevation", "biome", "slope"];

  const stage = document.getElementById("stage");
  const viewport = document.getElementById("viewport");
  const synCanvas = document.getElementById("synthetic-base");
  const gridCanvas = document.getElementById("overlay-grid");
  const vecCanvas = document.getElementById("overlay-vec");

  let view = {{ scale: 1, tx: 0, ty: 0 }};
  let selectedId = null;
  let activeTab = "all";

  function clamp(v, lo, hi) {{ return v < lo ? lo : (v > hi ? hi : v); }}
  function wrapLon(lon) {{ let w = ((lon + 180) % 360 + 360) % 360 - 180; return w; }}
  function lonLatToXY(lon, lat) {{ return [(lon + 180) / 360 * W - 0.5, (90 - lat) / 180 * H - 0.5]; }}
  function xyToLonLat(x, y) {{ return [(x + 0.5) / W * 360 - 180, 90 - (y + 0.5) / H * 180]; }}
  function destPoint(lat, lon, azDeg, distKm) {{
    const ang = distKm / Math.max(R_KM, 1);
    const br = azDeg * Math.PI / 180, p1 = lat * Math.PI / 180, l1 = lon * Math.PI / 180;
    const sp2 = Math.sin(p1)*Math.cos(ang) + Math.cos(p1)*Math.sin(ang)*Math.cos(br);
    const p2 = Math.asin(clamp(sp2, -1, 1));
    const l2 = l1 + Math.atan2(Math.sin(br)*Math.sin(ang)*Math.cos(p1), Math.cos(ang) - Math.sin(p1)*Math.sin(p2));
    return [clamp(p2*180/Math.PI, -89.9, 89.9), wrapLon(l2*180/Math.PI)];
  }}
  function airDensityPct(elev) {{
    if (!BODY.has_atmosphere || !BODY.sea_level_density) return 0;
    const prof = BODY.density_profile || [];
    if (!prof.length) return 100;
    if (elev <= prof[0][0]) return prof[0][1] / BODY.sea_level_density * 100;
    if (elev >= prof[prof.length-1][0]) return prof[prof.length-1][1] / BODY.sea_level_density * 100;
    for (let i = 0; i < prof.length - 1; i++) {{
      const [h0, d0] = prof[i], [h1, d1] = prof[i+1];
      if (elev >= h0 && elev <= h1) {{
        const t = (elev - h0) / Math.max(h1 - h0, 1e-6);
        const d = (d0 > 0 && d1 > 0) ? Math.exp(Math.log(d0)*(1-t) + Math.log(d1)*t) : d0*(1-t)+d1*t;
        return d / BODY.sea_level_density * 100;
      }}
    }}
    return 0;
  }}
  function cellAt(lat, lon) {{
    const lats = GRID.lats, lons = GRID.lons;
    const sLat = Math.abs(lats[0] - lats[1]) || 2.5;
    const sLon = Math.abs(lons[1] - lons[0]) || 2.5;
    const r = clamp(Math.round((lats[0] - lat) / sLat), 0, lats.length - 1);
    const c = ((Math.round((wrapLon(lon) - lons[0]) / sLon) % lons.length) + lons.length) % lons.length;
    return [r, c];
  }}

  // Draw synthetic shaded relief base so atlas always renders even without SCANsat PNGs
  function renderSyntheticBase() {{
    const ctx = synCanvas.getContext("2d");
    const img = ctx.createImageData(W, H);
    const d = img.data;
    let hMin = Infinity, hMax = -Infinity;
    for (const row of GRID.elev_m) for (const v of row) {{ if (v < hMin) hMin = v; if (v > hMax) hMax = v; }}
    const span = Math.max(hMax - hMin, 1);
    for (let y = 0; y < H; y++) {{
      const lat = 90 - (y + 0.5) / H * 180;
      for (let x = 0; x < W; x++) {{
        const lon = (x + 0.5) / W * 360 - 180;
        const [r, c] = cellAt(lat, lon);
        const t = clamp((GRID.elev_m[r][c] - hMin) / span, 0, 1);
        const i = (y * W + x) * 4;
        d[i] = Math.round(40 + t * 155);
        d[i+1] = Math.round(52 + t * 105);
        d[i+2] = Math.round(70 + t * 65);
        d[i+3] = 255;
      }}
    }}
    ctx.putImageData(img, 0, 0);
  }}

  // Setup SCANsat layer toggles + opacity sliders
  const layerCtrls = document.getElementById("layer-controls");
  const defaultOpacity = {{ visual: 100, elevation: 25, biome: 0, slope: 0 }};
  for (const name of LAYERS) {{
    const imgEl = document.getElementById("img-" + name);
    const src = DATA.available_layers[name];
    const hasSrc = Boolean(src);
    if (hasSrc) {{ imgEl.src = src; }} else {{ imgEl.style.display = "none"; }}
    const initOp = hasSrc ? defaultOpacity[name] : 0;
    const initOn = hasSrc && initOp > 0;
    imgEl.style.opacity = initOn ? (initOp / 100) : 0;

    const row = document.createElement("div");
    row.className = "layer-row";
    row.innerHTML = `
      <input type="checkbox" id="chk-${{name}}" ${{initOn ? "checked" : ""}} ${{hasSrc ? "" : "disabled"}} />
      <label for="chk-${{name}}" style="color:${{hasSrc ? 'var(--text)' : 'var(--muted)'}}">${{name}}${{hasSrc ? '' : ' (n/a)'}}</label>
      <input type="range" id="op-${{name}}" min="0" max="100" value="${{initOp}}" ${{hasSrc ? "" : "disabled"}} />
      <span id="val-${{name}}" style="text-align:right;color:var(--muted)">${{initOp}}%</span>
    `;
    layerCtrls.appendChild(row);
    const chk = row.querySelector("#chk-" + name);
    const rng = row.querySelector("#op-" + name);
    const val = row.querySelector("#val-" + name);
    const sync = () => {{
      const v = Number(rng.value);
      val.textContent = v + "%";
      imgEl.style.opacity = chk.checked ? (v / 100) : 0;
    }};
    chk.addEventListener("change", () => {{ if (chk.checked && Number(rng.value) === 0) rng.value = 60; sync(); }});
    rng.addEventListener("input", () => {{ if (Number(rng.value) > 0) chk.checked = true; sync(); }});
  }}

  // Raster kRPC grid overlays (biome boundaries, slope hazard, biome-junction heatmap)
  function renderGridOverlays() {{
    const ctx = gridCanvas.getContext("2d");
    ctx.clearRect(0, 0, W, H);
    const showBorders = document.getElementById("ov-biome-borders").checked;
    const showSlope = document.getElementById("ov-slope").checked;
    const showJunc = document.getElementById("ov-junctions").checked;
    if (!showBorders && !showSlope && !showJunc) return;

    const img = ctx.createImageData(W, H);
    const d = img.data;
    const lats = GRID.lats, lons = GRID.lons;
    const sLat = Math.abs(lats[0] - lats[1]) || 2.5;
    const sLon = Math.abs(lons[1] - lons[0]) || 2.5;
    const rowLut = new Int32Array(H);
    const colLut = new Int32Array(W);
    for (let y = 0; y < H; y++) rowLut[y] = clamp(Math.round((lats[0] - (90 - (y + 0.5)/H*180)) / sLat), 0, lats.length - 1);
    for (let x = 0; x < W; x++) colLut[x] = ((Math.round((((x + 0.5)/W*360 - 180) - lons[0]) / sLon) % lons.length) + lons.length) % lons.length;

    for (let y = 0; y < H; y++) {{
      const r = rowLut[y];
      const rN = y + 1 < H ? rowLut[y + 1] : r;
      const bRow = GRID.biome_idx[r], bRowN = GRID.biome_idx[rN];
      const sRow = GRID.slope_deg[r], jRow = GRID.biomes_25km[r];
      for (let x = 0; x < W; x++) {{
        const c = colLut[x];
        const cE = colLut[(x + 1) % W];
        let rr = 0, gg = 0, bb = 0, aa = 0;
        if (showSlope) {{
          const sl = sRow[c];
          if (sl > 6.0) {{ rr = 239; gg = 68; bb = 68; aa = 110; }}
          else if (sl > 3.0) {{ rr = 245; gg = 158; bb = 11; aa = 72; }}
        }}
        if (showJunc) {{
          const jc = jRow[c];
          if (jc >= 3) {{
            const ja = jc >= 4 ? 115 : 70;
            rr = Math.round((rr * aa + 34 * ja) / Math.max(aa + ja, 1));
            gg = Math.round((gg * aa + 211 * ja) / Math.max(aa + ja, 1));
            bb = Math.round((bb * aa + 238 * ja) / Math.max(aa + ja, 1));
            aa = Math.min(200, aa + ja);
          }}
        }}
        if (showBorders && (bRow[c] !== bRow[cE] || bRow[c] !== bRowN[c])) {{
          rr = 248; gg = 250; bb = 252; aa = 155;
        }}
        if (aa > 0) {{
          const i = (y * W + x) * 4;
          d[i] = rr; d[i+1] = gg; d[i+2] = bb; d[i+3] = aa;
        }}
      }}
    }}
    ctx.putImageData(img, 0, 0);
  }}

  function drawRing(ctx, lat, lon, radiusKm, color, dashed) {{
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.25;
    if (dashed) ctx.setLineDash([4, 3]);
    ctx.beginPath();
    let prevX = null;
    for (let i = 0; i <= 64; i++) {{
      const [la2, lo2] = destPoint(lat, lon, i * 360 / 64, radiusKm);
      const [x, y] = lonLatToXY(lo2, la2);
      if (i === 0 || (prevX !== null && Math.abs(x - prevX) > W * 0.45)) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
      prevX = x;
    }}
    ctx.stroke();
    ctx.restore();
  }}

  function renderVectors() {{
    const ctx = vecCanvas.getContext("2d");
    ctx.clearRect(0, 0, W, H);

    if (document.getElementById("ov-grat").checked) {{
      ctx.save();
      ctx.strokeStyle = "rgba(203,213,225,0.22)";
      ctx.lineWidth = 1;
      ctx.fillStyle = "rgba(226,232,240,0.75)";
      ctx.font = "10px monospace";
      for (let lon = -150; lon <= 150; lon += 30) {{
        const [x] = lonLatToXY(lon, 0);
        ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke();
        ctx.fillText((lon > 0 ? "+" : "") + lon + "°", x + 3, H - 5);
      }}
      for (let lat = -60; lat <= 60; lat += 30) {{
        const [, y] = lonLatToXY(0, lat);
        ctx.strokeStyle = lat === 0 ? "rgba(226,232,240,0.42)" : "rgba(203,213,225,0.22)";
        ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke();
        ctx.fillText(lat === 0 ? "EQ" : ((lat > 0 ? "+" : "") + lat + "°"), 4, y - 3);
      }}
      ctx.restore();
    }}

    if (document.getElementById("ov-eq").checked) {{
      ctx.save();
      for (const [deg, col] of [[12, "rgba(34,211,238,0.45)"], [15, "rgba(148,163,184,0.35)"]]) {{
        ctx.strokeStyle = col;
        ctx.setLineDash([6, 5]);
        for (const sgn of [-1, 1]) {{
          const [, y] = lonLatToXY(0, sgn * deg);
          ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke();
        }}
      }}
      ctx.restore();
    }}

    if (!document.getElementById("ov-pins").checked) return;

    const hubMap = Object.fromEntries(DATA.hub_sites.map(h => [h.id, h]));
    // Connectors
    ctx.save();
    ctx.strokeStyle = "rgba(251,191,36,0.75)";
    ctx.setLineDash([4, 3]);
    ctx.lineWidth = 1.2;
    for (const p of DATA.proving_sites) {{
      const h = hubMap[p.paired_hub_id];
      if (!h) continue;
      const [hx, hy] = lonLatToXY(h.lon, h.lat);
      const [px, py] = lonLatToXY(p.lon, p.lat);
      if (Math.abs(px - hx) < W * 0.45) {{
        ctx.beginPath(); ctx.moveTo(hx, hy); ctx.lineTo(px, py); ctx.stroke();
      }}
    }}
    ctx.restore();

    for (const h of DATA.hub_sites) {{
      const isSel = selectedId === h.id;
      drawRing(ctx, h.lat, h.lon, 10, "rgba(52,211,153,0.65)", true);
      drawRing(ctx, h.lat, h.lon, 25, isSel ? "#34d399" : "rgba(16,185,129,0.85)", false);
    }}

    function drawPin(site, color, offsetX, offsetY) {{
      const [x, y] = lonLatToXY(site.lon, site.lat);
      const isSel = selectedId === site.id;
      ctx.save();
      ctx.strokeStyle = isSel ? "#ffffff" : color;
      ctx.lineWidth = isSel ? 2.2 : 1.5;
      ctx.beginPath();
      ctx.moveTo(x - 8, y); ctx.lineTo(x + 8, y);
      ctx.moveTo(x, y - 8); ctx.lineTo(x, y + 8);
      ctx.stroke();
      ctx.fillStyle = color;
      ctx.strokeStyle = isSel ? "#ffffff" : "#0f172a";
      ctx.lineWidth = isSel ? 2 : 1.2;
      const bx = x + offsetX, by = y + offsetY;
      ctx.fillRect(bx - 12, by - 8, 24, 15);
      ctx.strokeRect(bx - 12, by - 8, 24, 15);
      ctx.fillStyle = "#ffffff";
      ctx.font = "bold 10px monospace";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(site.id, bx, by);
      ctx.restore();
    }}

    for (const p of DATA.proving_sites) drawPin(p, "#d97706", 15, 11);
    for (const h of DATA.hub_sites) drawPin(h, "#059669", -15, -11);
  }}

  for (const id of ["ov-biome-borders", "ov-slope", "ov-junctions"]) {{
    document.getElementById(id).addEventListener("change", renderGridOverlays);
  }}
  for (const id of ["ov-eq", "ov-grat", "ov-pins"]) {{
    document.getElementById(id).addEventListener("change", renderVectors);
  }}

  // Pan & Zoom
  function applyView() {{
    stage.style.transform = `translate(${{view.tx}}px, ${{view.ty}}px) scale(${{view.scale}})`;
  }}
  function fitView() {{
    const rect = viewport.getBoundingClientRect();
    const s = Math.min(rect.width / W, rect.height / H);
    view.scale = Math.max(0.25, s);
    view.tx = (rect.width - W * view.scale) / 2;
    view.ty = (rect.height - H * view.scale) / 2;
    applyView();
  }}
  function zoomToSite(site) {{
    selectedId = site.id;
    const rect = viewport.getBoundingClientRect();
    const [x, y] = lonLatToXY(site.lon, site.lat);
    view.scale = 3.2;
    view.tx = rect.width / 2 - x * view.scale;
    view.ty = rect.height / 2 - y * view.scale;
    applyView();
    renderVectors();
    renderCards();
  }}

  document.getElementById("btn-zoom-in").onclick = () => {{
    const r = viewport.getBoundingClientRect();
    zoomAt(r.width / 2, r.height / 2, 1.35);
  }};
  document.getElementById("btn-zoom-out").onclick = () => {{
    const r = viewport.getBoundingClientRect();
    zoomAt(r.width / 2, r.height / 2, 1 / 1.35);
  }};
  document.getElementById("btn-reset").onclick = fitView;

  function zoomAt(mx, my, factor) {{
    const ns = clamp(view.scale * factor, 0.35, 12.0);
    const k = ns / view.scale;
    view.tx = mx - (mx - view.tx) * k;
    view.ty = my - (my - view.ty) * k;
    view.scale = ns;
    applyView();
  }}

  viewport.addEventListener("wheel", (e) => {{
    e.preventDefault();
    const rect = viewport.getBoundingClientRect();
    zoomAt(e.clientX - rect.left, e.clientY - rect.top, e.deltaY < 0 ? 1.2 : 1 / 1.2);
  }}, {{ passive: false }});

  let dragging = false, lastX = 0, lastY = 0;
  viewport.addEventListener("mousedown", (e) => {{ dragging = true; lastX = e.clientX; lastY = e.clientY; }});
  window.addEventListener("mouseup", () => {{ dragging = false; }});
  window.addEventListener("mousemove", (e) => {{
    const rect = viewport.getBoundingClientRect();
    if (dragging) {{
      view.tx += e.clientX - lastX;
      view.ty += e.clientY - lastY;
      lastX = e.clientX; lastY = e.clientY;
      applyView();
    }}
    const sx = (e.clientX - rect.left - view.tx) / view.scale;
    const sy = (e.clientY - rect.top - view.ty) / view.scale;
    if (sx < 0 || sx >= W || sy < 0 || sy >= H) return;
    const [lon, lat] = xyToLonLat(sx, sy);
    const [r, c] = cellAt(lat, lon);
    const elev = GRID.elev_m[r][c];
    const slope = GRID.slope_deg[r][c];
    const biome = GRID.biome_names[GRID.biome_idx[r][c]];
    const b10 = GRID.biomes_10km[r][c], b25 = GRID.biomes_25km[r][c], b50 = GRID.biomes_50km[r][c];
    const air = airDensityPct(elev);
    document.getElementById("t-lat").textContent = lat.toFixed(2) + "°";
    document.getElementById("t-lon").textContent = lon.toFixed(2) + "°";
    document.getElementById("t-biome").textContent = biome;
    document.getElementById("t-elev").textContent = elev.toFixed(0) + " m";
    document.getElementById("t-slope").textContent = slope.toFixed(1) + "°";
    document.getElementById("t-air").textContent = BODY.has_atmosphere ? air.toFixed(1) + "%" : "n/a";
    document.getElementById("t-bcounts").textContent = `${{b10}} / ${{b25}} / ${{b50}}`;
    document.getElementById("hud-pill").textContent =
      `Lat ${{lat.toFixed(2)}}°  Lon ${{lon.toFixed(2)}}°  |  ${{biome}}  |  ${{elev.toFixed(0)}} m  |  Slope ${{slope.toFixed(1)}}°` +
      (BODY.has_atmosphere ? `  |  Air ${{air.toFixed(0)}}%` : "");
  }});

  // Candidate Cards
  const cardsEl = document.getElementById("cards-list");
  document.querySelectorAll(".tab").forEach(btn => {{
    btn.onclick = () => {{
      document.querySelectorAll(".tab").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      activeTab = btn.dataset.tab;
      renderCards();
    }};
  }});

  function renderCards() {{
    cardsEl.innerHTML = "";
    const items = [];
    if (activeTab === "all" || activeTab === "hub") items.push(...DATA.hub_sites);
    if (activeTab === "all" || activeTab === "proving") items.push(...DATA.proving_sites);
    for (const s of items) {{
      const isHub = s.role === "hub";
      const card = document.createElement("div");
      card.className = `site-card ${{isHub ? "hub" : "proving"}} ${{selectedId === s.id ? "selected" : ""}}`;
      const coordText = `${{s.lat.toFixed(3)}}, ${{s.lon.toFixed(3)}}`;
      const airText = BODY.has_atmosphere ? ` &bull; Air <strong>${{s.air_density_pct.toFixed(0)}}%</strong>` : "";
      let extra = "";
      if (isHub) {{
        const nbs = (s.nearby_biomes || []).slice(0, 6).map(n => `${{n.biome}} (${{n.min_dist_km}} km)`).join(", ");
        extra = `
          <div class="card-meta">Biomes 10/25/50 km: <strong>${{s.biomes_10km}} / ${{s.biomes_25km}} / ${{s.biomes_50km}}</strong></div>
          <div class="biomes-list">${{nbs}}</div>
        `;
      }} else {{
        const unt = (s.untouched_hub_biomes || []).join(", ") || "none";
        extra = `
          <div class="card-meta">Paired <strong>${{s.paired_hub_id}}</strong> (${{s.dist_to_hub_km}} km @ ${{s.bearing_from_hub_deg}}°) &bull; Hub: ${{s.hub_biome}}</div>
          <div class="biomes-list">Untouched hub rover biomes: ${{unt}}</div>
        `;
      }}
      card.innerHTML = `
        <div class="card-head">
          <div><span class="badge">${{s.id}}</span> <strong>${{s.biome}}</strong></div>
          <button class="copy-btn" type="button">Copy lat,lon</button>
        </div>
        <div class="card-meta"><strong>${{coordText}}</strong> &bull; Elev <strong>${{s.center_elev_m.toFixed(0)}} m</strong>${{airText}}</div>
        <div class="card-meta">5x5 Slope: mean <strong>${{s.footprint_mean_slope_deg.toFixed(2)}}°</strong> / max <strong>${{s.footprint_max_slope_deg.toFixed(2)}}°</strong></div>
        ${{extra}}
      `;
      card.addEventListener("click", (e) => {{
        if (e.target.classList.contains("copy-btn")) return;
        zoomToSite(s);
      }});
      const btn = card.querySelector(".copy-btn");
      btn.addEventListener("click", (e) => {{
        e.stopPropagation();
        navigator.clipboard?.writeText(coordText);
        btn.textContent = "Copied";
        setTimeout(() => {{ btn.textContent = "Copy lat,lon"; }}, 1200);
      }});
      cardsEl.appendChild(card);
    }}
  }}

  renderSyntheticBase();
  renderGridOverlays();
  renderVectors();
  renderCards();
  fitView();
  window.addEventListener("resize", fitView);
}})();
</script>
</body>
</html>
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(doc, encoding="utf-8")
    return out_path


def print_markdown_summary(
    survey: dict[str, Any],
    atlas_png: Path,
    zoom_png: Path,
    atlas_html: Path,
    assets: dict[str, Path],
) -> None:
    meta = survey["body"]
    hubs: list[dict[str, Any]] = survey["hub_sites"]
    provings: list[dict[str, Any]] = survey["proving_sites"]
    has_atmo = bool(meta["has_atmosphere"])

    print(f"\n## {meta['name']} Planetary Survey Summary")
    print(
        f"- **Radius:** `{meta['equatorial_radius_m'] / 1000:.1f} km` | "
        f"**Gravity:** `{meta['surface_gravity_ms2']:.2f} m/s²` | "
        f"**Atmosphere:** `{'Yes (' + str(int(meta['atmosphere_depth_m']/1000)) + ' km)' if has_atmo else 'Airless'}` | "
        f"**SCANsat Layers:** `{', '.join(sorted(assets.keys())) or 'synthetic fallback'}`"
    )

    print("\n### Hub / Rover Sites (`H1`–`H5`)")
    if has_atmo:
        print("| ID | Lat | Lon | Biome | Elev (m) | Air % | 5x5 Mean / Max Slope | Biomes 10/25/50 km | Nearest Rover Biomes |")
        print("|---|---:|---:|---|---:|---:|---:|---:|---|")
    else:
        print("| ID | Lat | Lon | Biome | Elev (m) | 5x5 Mean / Max Slope | Biomes 10/25/50 km | Nearest Rover Biomes |")
        print("|---|---:|---:|---|---:|---:|---:|---|")

    for h in hubs:
        nbs = ", ".join(f"{n['biome']} ({n['min_dist_km']:.0f} km)" for n in h.get("nearby_biomes", [])[:4])
        if has_atmo:
            print(
                f"| `{h['id']}` | `{h['lat']:+.2f}°` | `{h['lon']:+.2f}°` | {h['biome']} | "
                f"`{h['center_elev_m']:.0f}` | `{h['air_density_pct']:.0f}%` | "
                f"`{h['footprint_mean_slope_deg']:.2f}° / {h['footprint_max_slope_deg']:.2f}°` | "
                f"`{h['biomes_10km']} / {h['biomes_25km']} / {h['biomes_50km']}` | {nbs} |"
            )
        else:
            print(
                f"| `{h['id']}` | `{h['lat']:+.2f}°` | `{h['lon']:+.2f}°` | {h['biome']} | "
                f"`{h['center_elev_m']:.0f}` | "
                f"`{h['footprint_mean_slope_deg']:.2f}° / {h['footprint_max_slope_deg']:.2f}°` | "
                f"`{h['biomes_10km']} / {h['biomes_25km']} / {h['biomes_50km']}` | {nbs} |"
            )

    print("\n### Paired Separate-Biome Proving Sites (`P1`–`P5`)")
    if has_atmo:
        print("| ID | Pair | Dist / Bearing | Lat | Lon | Biome | Elev (m) | Air % | 5x5 Mean / Max Slope | Untouched Hub Biomes (<=25 km) |")
        print("|---|---|---|---:|---:|---|---:|---:|---:|---|")
    else:
        print("| ID | Pair | Dist / Bearing | Lat | Lon | Biome | Elev (m) | 5x5 Mean / Max Slope | Untouched Hub Biomes (<=25 km) |")
        print("|---|---|---|---:|---:|---|---:|---:|---|")

    for p in provings:
        unt = ", ".join(p.get("untouched_hub_biomes", [])) or "none"
        dist_s = f"`{p['dist_to_hub_km']:.0f} km` ({compass_dir(p['bearing_from_hub_deg'])})"
        if has_atmo:
            print(
                f"| `{p['id']}` | `{p['paired_hub_id']}` | {dist_s} | `{p['lat']:+.2f}°` | `{p['lon']:+.2f}°` | "
                f"{p['biome']} | `{p['center_elev_m']:.0f}` | `{p['air_density_pct']:.0f}%` | "
                f"`{p['footprint_mean_slope_deg']:.2f}° / {p['footprint_max_slope_deg']:.2f}°` | {unt} |"
            )
        else:
            print(
                f"| `{p['id']}` | `{p['paired_hub_id']}` | {dist_s} | `{p['lat']:+.2f}°` | `{p['lon']:+.2f}°` | "
                f"{p['biome']} | `{p['center_elev_m']:.0f}` | "
                f"`{p['footprint_mean_slope_deg']:.2f}° / {p['footprint_max_slope_deg']:.2f}°` | {unt} |"
            )

    print(f"\n- **Layered Atlas PNG:** `{atlas_png}`")
    print(f"- **Candidates Zoom PNG:** `{zoom_png}`")
    print(f"- **Interactive Atlas HTML:** `{atlas_html}`")


def render_body_survey(body_name: str, maps_dir: Path, scansat_dir: Path) -> tuple[Path, Path, Path]:
    body_lower = body_name.lower()
    survey_path = maps_dir / f"{body_lower}_survey.json"
    if not survey_path.exists():
        raise SystemExit(f"Survey JSON not found: {survey_path} (run with --fetch --body {body_name} first)")

    survey = json.loads(survey_path.read_text(encoding="utf-8"))
    canonical_name = str(survey["body"]["name"])
    assets = sync_scansat_assets(canonical_name, scansat_dir, maps_dir / "assets")

    atlas_png = render_layered_atlas(survey, assets, maps_dir / f"{canonical_name.lower()}_layered_atlas.png")
    zoom_png = render_candidates_zoom(survey, assets, maps_dir / f"{canonical_name.lower()}_candidates_zoom.png")
    atlas_html = render_html_atlas(survey, assets, maps_dir / f"{canonical_name.lower()}_atlas.html")
    print_markdown_summary(survey, atlas_png, zoom_png, atlas_html, assets)
    return atlas_png, zoom_png, atlas_html


# ---------------------------------------------------------------------------
# Offline Self-Test (synthetic grid + PNG roundtrip + HTML verification)
# ---------------------------------------------------------------------------
class _SyntheticSampler:
    def __init__(self, radius_m: float = 320_000.0) -> None:
        self.radius_m = radius_m
        self.biomes = ("Lowlands", "Midlands", "MidlandSea", "Highlands", "Craters", "WesternCanyon")

    def surface_height(self, lat: float, lon: float) -> float:
        la = math.radians(lat)
        lo = math.radians(lon)
        return (
            1800.0
            + 1400.0 * math.sin(2 * la) * math.cos(lo)
            + 900.0 * math.cos(3 * lo) * math.cos(la)
            + 650.0 * math.sin(4 * la + lo)
        )

    def biome_at(self, lat: float, lon: float) -> str:
        if abs(lat) > 65.0:
            return "Poles"
        h = self.surface_height(lat, lon)
        # Create rich multi-biome junctions along equatorial bands
        sector = int(((lon + 180.0) / 30.0) + (lat + 90.0) / 22.0) % 4
        if h < 1100.0:
            return "MidlandSea" if sector % 2 == 0 else "WesternCanyon"
        if h < 2000.0:
            return "Lowlands" if sector < 2 else "Craters"
        if h < 2800.0:
            return "Midlands"
        return "Highlands"

    def surface_normal(self, lat: float, lon: float) -> tuple[float, float, float]:
        # Perturb radial vector slightly based on analytical gradient
        eps = 0.05
        h0 = self.surface_height(lat, lon)
        hx = (self.surface_height(lat, lon + eps) - h0) / (self.radius_m * math.radians(eps) * max(math.cos(math.radians(lat)), 0.1))
        hy = (self.surface_height(lat + eps, lon) - h0) / (self.radius_m * math.radians(eps))
        return (-hx, -hy, 1.0)

    def msl_normal(self, lat: float, lon: float) -> tuple[float, float, float]:
        return (0.0, 0.0, 1.0)

    def density_at(self, alt_m: float) -> float:
        return 0.15 * math.exp(-max(alt_m, -1000.0) / 5700.0)


def run_self_test() -> int:
    print("[self-test] Running offline synthetic survey + PNG/HTML pipeline check...", flush=True)
    with tempfile.TemporaryDirectory(prefix="oops_survey_test_") as tmp:
        tmp_dir = Path(tmp)
        maps_dir = tmp_dir / "maps"
        fake_scansat = tmp_dir / "PluginData"
        fake_scansat.mkdir(parents=True, exist_ok=True)

        sampler = _SyntheticSampler(radius_m=320_000.0)
        step = 10.0
        lats = [round(80.0 - i * step, 4) for i in range(17)]
        lons = [round(-180.0 + i * step, 4) for i in range(36)]
        biome_map: dict[str, int] = {}
        biome_names: list[str] = []
        elev_m: list[list[float]] = []
        biome_idx: list[list[int]] = []
        for lat in lats:
            re_row: list[float] = []
            rb_row: list[int] = []
            for lon in lons:
                re_row.append(round(sampler.surface_height(lat, lon), 1))
                bm = sampler.biome_at(lat, lon)
                bi = biome_map.get(bm)
                if bi is None:
                    bi = len(biome_names)
                    biome_map[bm] = bi
                    biome_names.append(bm)
                rb_row.append(bi)
            elev_m.append(re_row)
            biome_idx.append(rb_row)

        slope_deg = compute_grid_slopes(lats, lons, elev_m, sampler.radius_m)
        b10, b25, b50 = compute_grid_biome_density(lats, lons, biome_idx, sampler.radius_m)

        density_profile = [[float(h), sampler.density_at(float(h))] for h in range(-1000, 15001, 1000)]
        meta = {
            "name": "SynthDuna",
            "equatorial_radius_m": sampler.radius_m,
            "surface_gravity_ms2": 2.94,
            "has_atmosphere": True,
            "atmosphere_depth_m": 50000.0,
            "sea_level_density": sampler.density_at(0.0),
            "density_profile": density_profile,
            "biomes_declared": sorted(biome_names),
            "step_deg": step,
            "fetched_utc": "2026-12-17T00:00:00Z",
        }
        grid = {
            "lats": lats,
            "lons": lons,
            "biome_names": biome_names,
            "elev_m": elev_m,
            "biome_idx": biome_idx,
            "slope_deg": slope_deg,
            "biomes_10km": b10,
            "biomes_25km": b25,
            "biomes_50km": b50,
        }

        pre_hubs = select_hub_pre_candidates(grid, meta, top_n=14, min_sep_deg=12.0)
        assert len(pre_hubs) >= 5, f"Expected >=5 pre-hubs, got {len(pre_hubs)}"
        verified = []
        for c in pre_hubs:
            rlat, rlon = refine_micro_pad(sampler, c["lat"], c["lon"], meta)
            fp = verify_footprint(sampler, rlat, rlon, meta, 1.5)
            rad = radial_biome_scan(sampler, rlat, rlon, sampler.radius_m, fp["biome"])
            verified.append({**c, "lat": rlat, "lon": rlon, **fp, **rad})
        hubs = finalize_hub_sites(verified, grid, meta, count=5, min_sep_deg=28.0)
        assert len(hubs) == 5, f"Expected 5 hubs, got {len(hubs)}"
        provings = select_and_verify_proving_sites(hubs, grid, meta, sampler, 1.5)
        assert len(provings) == 5, f"Expected 5 proving sites, got {len(provings)}"
        for h_s, p_s in zip(hubs, provings):
            assert p_s["paired_hub_id"] == h_s["id"]
            assert p_s["biome"] != h_s["biome"], f"Proving biome matched hub biome for {h_s['id']}"

        # Synthesize fake SCANsat rectangular PNGs + KavrayskiyVII decoy to verify discovery filter
        syn = build_synthetic_relief(grid, 360, 180)
        encode_png_rgba(fake_scansat / "SynthDuna_visual_360x180.png", 360, 180, syn.buf)
        encode_png_rgba(fake_scansat / "SynthDuna_elevation-Ore_360x180.png", 360, 180, syn.buf)
        encode_png_rgba(fake_scansat / "SynthDuna_biome_360x180_KavrayskiyVII.png", 360, 180, syn.buf)

        discovered = discover_scansat_exports("SynthDuna", fake_scansat)
        assert "visual" in discovered and "elevation" in discovered
        assert "biome" not in discovered, "KavrayskiyVII projection should have been excluded"

        maps_dir.mkdir(parents=True, exist_ok=True)
        survey = {
            "schema_version": 1,
            "body": meta,
            "grid": grid,
            "hub_sites": hubs,
            "proving_sites": provings,
        }
        (maps_dir / "synthduna_survey.json").write_text(json.dumps(survey), encoding="utf-8")

        atlas_png, zoom_png, atlas_html = render_body_survey("SynthDuna", maps_dir, fake_scansat)

        # Validate outputs
        aw, ah = read_png_dimensions(atlas_png)
        zw, zh = read_png_dimensions(zoom_png)
        assert aw == 360 and ah == 180 + 352, f"Unexpected atlas dims: {aw}x{ah}"
        assert zw > 1000 and zh > 600, f"Unexpected zoom dims: {zw}x{zh}"
        html_txt = atlas_html.read_text(encoding="utf-8")
        assert "OOPS PLANETARY ATLAS" in html_txt and "SynthDuna" in html_txt and "survey-data" in html_txt
        assert (maps_dir / "assets/synthduna_visual.png").exists()

    print("[self-test] PASS (synthetic Pass 1/2, SCANsat filter, ffmpeg PNG roundtrip, layered/zoom PNGs, HTML verified; temp cleaned).")
    return 0


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OOPS planetary cartography & landing-site survey tool.")
    parser.add_argument("--body", help="Target celestial body name (e.g., Duna, Ike).")
    parser.add_argument("--fetch", action="store_true", help="Fetch Pass 1 global grid & Pass 2 footprint verification via live kRPC.")
    parser.add_argument("--render", action="store_true", help="Render static layered PNG, zoom contact sheet, and interactive HTML offline.")
    parser.add_argument("--step", type=float, default=2.5, help="Global sampling step in degrees for --fetch (default: 2.5).")
    parser.add_argument("--host", default=None, help="Optional kRPC host address override.")
    parser.add_argument("--port", type=int, default=50000, help="kRPC RPC port (default: 50000).")
    parser.add_argument("--maps-dir", type=Path, default=DEFAULT_MAPS_DIR, help="Output directory for maps/JSON/HTML.")
    parser.add_argument("--scansat-dir", type=Path, default=SCANSAT_DIR, help="SCANsat PluginData exports directory.")
    parser.add_argument("--self-test", action="store_true", help="Run offline synthetic pipeline self-test.")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    if not args.body:
        parser.error("--body <Name> is required unless --self-test is set.")
    if not args.fetch and not args.render:
        parser.error("Specify at least one of --fetch or --render.")

    if args.fetch:
        fetch_body_survey(args.body, args.step, args.maps_dir, host=args.host, port=args.port)
    if args.render:
        render_body_survey(args.body, args.maps_dir, args.scansat_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
