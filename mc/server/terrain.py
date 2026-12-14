"""SCANsat 3D terrain heightmap decoder & KSP body catalog for OOPS MC V5.1."""

from __future__ import annotations

import base64
from pathlib import Path
import re
import struct
import threading
from typing import Any
import zlib

from tools.parts import KSP_ROOT

SCANSAT_DIR = KSP_ROOT / "GameData" / "SCANsat" / "PluginData"
TARGET_WIDTH = 180
TARGET_HEIGHT = 90

# Stock KSP celestial body constants (meters, m^3/s^2, degrees, radians, seconds).
# Elevation min/max values match KSP PQS & SCANsat grayscale export bounds.
BODY_CATALOG: dict[str, dict[str, Any]] = {
    "Sun": {
        "body": "Sun",
        "radius_m": 261_600_000.0,
        "mu": 1.1723328e18,
        "atmo_m": 600_000.0,
        "parent": None,
        "sma_m": 0.0,
        "ecc": 0.0,
        "inc_deg": 0.0,
        "lan_deg": 0.0,
        "argp_deg": 0.0,
        "ma0_rad": 0.0,
        "rot_period_s": 432_000.0,
        "min_alt_m": 0.0,
        "max_alt_m": 0.0,
        "color": "#fde68a",
    },
    "Moho": {
        "body": "Moho",
        "radius_m": 250_000.0,
        "mu": 1.6860938e11,
        "atmo_m": 0.0,
        "parent": "Sun",
        "sma_m": 5_263_138_304.0,
        "ecc": 0.2,
        "inc_deg": 7.0,
        "lan_deg": 70.0,
        "argp_deg": 15.0,
        "ma0_rad": 3.14,
        "rot_period_s": 1_210_000.0,
        "min_alt_m": 0.0,
        "max_alt_m": 6817.0,
        "color": "#a8a29e",
    },
    "Eve": {
        "body": "Eve",
        "radius_m": 700_000.0,
        "mu": 8.1717302e12,
        "atmo_m": 90_000.0,
        "parent": "Sun",
        "sma_m": 9_832_684_544.0,
        "ecc": 0.01,
        "inc_deg": 2.1,
        "lan_deg": 15.0,
        "argp_deg": 0.0,
        "ma0_rad": 3.14,
        "rot_period_s": 80_500.0,
        "min_alt_m": 0.0,
        "max_alt_m": 7540.0,
        "color": "#c084fc",
    },
    "Gilly": {
        "body": "Gilly",
        "radius_m": 13_000.0,
        "mu": 8_289_449.8,
        "atmo_m": 0.0,
        "parent": "Eve",
        "sma_m": 31_500_000.0,
        "ecc": 0.55,
        "inc_deg": 12.0,
        "lan_deg": 80.0,
        "argp_deg": 10.0,
        "ma0_rad": 0.9,
        "rot_period_s": 28_255.0,
        "min_alt_m": 1500.0,
        "max_alt_m": 6400.0,
        "color": "#d4d4d8",
    },
    "Kerbin": {
        "body": "Kerbin",
        "radius_m": 600_000.0,
        "mu": 3.5316e12,
        "atmo_m": 70_000.0,
        "parent": "Sun",
        "sma_m": 13_599_840_256.0,
        "ecc": 0.0,
        "inc_deg": 0.0,
        "lan_deg": 0.0,
        "argp_deg": 0.0,
        "ma0_rad": 3.14,
        "rot_period_s": 21_549.425,
        "min_alt_m": 0.0,
        "max_alt_m": 6764.0,
        "color": "#93c5fd",
    },
    "Mun": {
        "body": "Mun",
        "radius_m": 200_000.0,
        "mu": 6.5138398e10,
        "atmo_m": 0.0,
        "parent": "Kerbin",
        "sma_m": 12_000_000.0,
        "ecc": 0.0,
        "inc_deg": 0.0,
        "lan_deg": 0.0,
        "argp_deg": 0.0,
        "ma0_rad": 1.7,
        "rot_period_s": 138_984.38,
        "min_alt_m": -248.0,
        "max_alt_m": 7061.0,
        "color": "#d4d4d8",
    },
    "Minmus": {
        "body": "Minmus",
        "radius_m": 60_000.0,
        "mu": 1.7658e9,
        "atmo_m": 0.0,
        "parent": "Kerbin",
        "sma_m": 47_000_000.0,
        "ecc": 0.0,
        "inc_deg": 6.0,
        "lan_deg": 78.0,
        "argp_deg": 38.0,
        "ma0_rad": 0.9,
        "rot_period_s": 40_400.0,
        "min_alt_m": 0.0,
        "max_alt_m": 5725.0,
        "color": "#99f6e4",
    },
    "Duna": {
        "body": "Duna",
        "radius_m": 320_000.0,
        "mu": 3.0136321e11,
        "atmo_m": 50_000.0,
        "parent": "Sun",
        "sma_m": 20_726_155_264.0,
        "ecc": 0.051,
        "inc_deg": 0.06,
        "lan_deg": 135.5,
        "argp_deg": 0.0,
        "ma0_rad": 3.14,
        "rot_period_s": 65_517.859,
        "min_alt_m": 124.0,
        "max_alt_m": 8264.0,
        "color": "#fca5a5",
    },
    "Ike": {
        "body": "Ike",
        "radius_m": 130_000.0,
        "mu": 1.8568369e10,
        "atmo_m": 0.0,
        "parent": "Duna",
        "sma_m": 3_200_000.0,
        "ecc": 0.03,
        "inc_deg": 0.2,
        "lan_deg": 0.0,
        "argp_deg": 0.0,
        "ma0_rad": 1.7,
        "rot_period_s": 65_517.862,
        "min_alt_m": -200.0,
        "max_alt_m": 12750.0,
        "color": "#a1a1aa",
    },
    "Dres": {
        "body": "Dres",
        "radius_m": 138_000.0,
        "mu": 2.1484489e10,
        "atmo_m": 0.0,
        "parent": "Sun",
        "sma_m": 40_839_348_203.0,
        "ecc": 0.145,
        "inc_deg": 5.0,
        "lan_deg": 280.0,
        "argp_deg": 90.0,
        "ma0_rad": 3.14,
        "rot_period_s": 34_800.0,
        "min_alt_m": 0.0,
        "max_alt_m": 5670.0,
        "color": "#a1a1aa",
    },
    "Jool": {
        "body": "Jool",
        "radius_m": 6_000_000.0,
        "mu": 2.82528e14,
        "atmo_m": 200_000.0,
        "parent": "Sun",
        "sma_m": 68_773_560_320.0,
        "ecc": 0.05,
        "inc_deg": 1.304,
        "lan_deg": 52.0,
        "argp_deg": 0.0,
        "ma0_rad": 0.1,
        "rot_period_s": 36_000.0,
        "min_alt_m": 0.0,
        "max_alt_m": 0.0,
        "color": "#86efac",
    },
    "Laythe": {
        "body": "Laythe",
        "radius_m": 500_000.0,
        "mu": 1.962e12,
        "atmo_m": 50_000.0,
        "parent": "Jool",
        "sma_m": 27_184_000.0,
        "ecc": 0.0,
        "inc_deg": 0.0,
        "lan_deg": 0.0,
        "argp_deg": 0.0,
        "ma0_rad": 3.14,
        "rot_period_s": 52_980.879,
        "min_alt_m": 0.0,
        "max_alt_m": 6079.0,
        "color": "#7dd3fc",
    },
    "Vall": {
        "body": "Vall",
        "radius_m": 300_000.0,
        "mu": 2.074815e11,
        "atmo_m": 0.0,
        "parent": "Jool",
        "sma_m": 43_152_000.0,
        "ecc": 0.0,
        "inc_deg": 0.0,
        "lan_deg": 0.0,
        "argp_deg": 0.0,
        "ma0_rad": 0.9,
        "rot_period_s": 105_962.09,
        "min_alt_m": 0.0,
        "max_alt_m": 7985.0,
        "color": "#bae6fd",
    },
    "Tylo": {
        "body": "Tylo",
        "radius_m": 600_000.0,
        "mu": 2.82528e12,
        "atmo_m": 0.0,
        "parent": "Jool",
        "sma_m": 68_500_000.0,
        "ecc": 0.0,
        "inc_deg": 0.025,
        "lan_deg": 0.0,
        "argp_deg": 0.0,
        "ma0_rad": 3.14,
        "rot_period_s": 211_926.36,
        "min_alt_m": 0.0,
        "max_alt_m": 12904.0,
        "color": "#d6d3d1",
    },
    "Bop": {
        "body": "Bop",
        "radius_m": 65_000.0,
        "mu": 2.4868349e9,
        "atmo_m": 0.0,
        "parent": "Jool",
        "sma_m": 128_500_000.0,
        "ecc": 0.235,
        "inc_deg": 15.0,
        "lan_deg": 10.0,
        "argp_deg": 25.0,
        "ma0_rad": 0.9,
        "rot_period_s": 544_507.43,
        "min_alt_m": 0.0,
        "max_alt_m": 21757.0,
        "color": "#a8a29e",
    },
    "Pol": {
        "body": "Pol",
        "radius_m": 44_000.0,
        "mu": 7.2170208e8,
        "atmo_m": 0.0,
        "parent": "Jool",
        "sma_m": 179_890_000.0,
        "ecc": 0.171,
        "inc_deg": 4.25,
        "lan_deg": 2.0,
        "argp_deg": 15.0,
        "ma0_rad": 0.9,
        "rot_period_s": 901_902.62,
        "min_alt_m": 0.0,
        "max_alt_m": 5591.0,
        "color": "#fde68a",
    },
    "Eeloo": {
        "body": "Eeloo",
        "radius_m": 210_000.0,
        "mu": 7.4410815e10,
        "atmo_m": 0.0,
        "parent": "Sun",
        "sma_m": 90_118_820_000.0,
        "ecc": 0.26,
        "inc_deg": 6.15,
        "lan_deg": 50.0,
        "argp_deg": 260.0,
        "ma0_rad": 3.14,
        "rot_period_s": 19_460.0,
        "min_alt_m": 0.0,
        "max_alt_m": 3874.0,
        "color": "#e4e4e7",
    },
}

_BODY_BY_LOWER: dict[str, str] = {k.lower(): k for k in BODY_CATALOG}
_ELEV_NAME_RE = re.compile(r"^([a-z0-9]+)_elevation_(\d+)x(\d+)\.png$", re.I)

_TERRAIN_LOCK = threading.Lock()
_TERRAIN_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def canonical_body_name(name: str | None) -> str:
    """Resolve case-insensitive body name to canonical KSP spelling."""
    if not name:
        return "Kerbin"
    low = name.strip().lower()
    if low == "kerbol":
        return "Sun"
    if low in _BODY_BY_LOWER:
        return _BODY_BY_LOWER[low]
    return name.strip() or "Kerbin"


def get_body_info(name: str | None) -> dict[str, Any]:
    """Return copy of KSP body constants, falling back cleanly for unknown bodies."""
    canon = canonical_body_name(name)
    entry = BODY_CATALOG.get(canon)
    if entry is not None:
        return dict(entry)
    return {
        "body": canon,
        "radius_m": 600_000.0,
        "mu": 3.5316e12,
        "atmo_m": 0.0,
        "parent": "Sun",
        "sma_m": 13_599_840_256.0,
        "ecc": 0.0,
        "inc_deg": 0.0,
        "lan_deg": 0.0,
        "argp_deg": 0.0,
        "ma0_rad": 0.0,
        "rot_period_s": 21_600.0,
        "min_alt_m": 0.0,
        "max_alt_m": 5000.0,
        "color": "#d4d4d8",
    }


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _decode_png_grayscale_stdlib(png_path: Path) -> tuple[int, int, bytearray]:
    """Decode an 8-bit non-interlaced PNG (Gray/GA/RGB/RGBA) to 8-bit grayscale using stdlib."""
    data = png_path.read_bytes()
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Not a valid PNG: {png_path}")

    pos = 8
    width = height = bit_depth = color_type = interlace = 0
    idat_chunks: list[bytes] = []

    while pos + 8 <= len(data):
        chunk_len = struct.unpack(">I", data[pos : pos + 4])[0]
        chunk_type = data[pos + 4 : pos + 8]
        chunk_data = data[pos + 8 : pos + 8 + chunk_len]
        pos += 12 + chunk_len
        if chunk_type == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(
                ">IIBBBBB", chunk_data[:13]
            )
        elif chunk_type == b"IDAT":
            idat_chunks.append(chunk_data)
        elif chunk_type == b"IEND":
            break

    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid PNG dimensions in {png_path}")
    if bit_depth != 8 or interlace != 0:
        raise ValueError(f"Unsupported PNG format (depth={bit_depth}, interlace={interlace})")

    channels_map = {0: 1, 2: 3, 4: 2, 6: 4}
    bpp = channels_map.get(color_type)
    if bpp is None:
        raise ValueError(f"Unsupported PNG color_type={color_type}")

    raw = zlib.decompress(b"".join(idat_chunks))
    stride = width * bpp
    expected = height * (1 + stride)
    if len(raw) < expected:
        raise ValueError(f"Truncated PNG IDAT stream in {png_path}")

    gray = bytearray(width * height)
    prev_row = bytearray(stride)
    cur_row = bytearray(stride)

    offset = 0
    for y in range(height):
        flt = raw[offset]
        offset += 1
        row_slice = raw[offset : offset + stride]
        offset += stride

        if flt == 0:
            cur_row[:] = row_slice
        elif flt == 1:
            for i in range(stride):
                a = cur_row[i - bpp] if i >= bpp else 0
                cur_row[i] = (row_slice[i] + a) & 0xFF
        elif flt == 2:
            for i in range(stride):
                cur_row[i] = (row_slice[i] + prev_row[i]) & 0xFF
        elif flt == 3:
            for i in range(stride):
                a = cur_row[i - bpp] if i >= bpp else 0
                b = prev_row[i]
                cur_row[i] = (row_slice[i] + ((a + b) >> 1)) & 0xFF
        elif flt == 4:
            for i in range(stride):
                a = cur_row[i - bpp] if i >= bpp else 0
                b = prev_row[i]
                c = prev_row[i - bpp] if i >= bpp else 0
                cur_row[i] = (row_slice[i] + _paeth(a, b, c)) & 0xFF
        else:
            raise ValueError(f"Unknown PNG filter {flt}")

        row_out = y * width
        if bpp == 1:
            gray[row_out : row_out + width] = cur_row
        elif bpp == 2:
            for x in range(width):
                gray[row_out + x] = cur_row[x * 2]
        elif bpp == 3:
            for x in range(width):
                i3 = x * 3
                gray[row_out + x] = (cur_row[i3] + cur_row[i3 + 1] + cur_row[i3 + 2]) // 3
        else:
            # 8-bit RGBA (SCANsat exports linear grayscale in R=G=B with A=255)
            for x in range(width):
                i4 = x * 4
                gray[row_out + x] = (cur_row[i4] + cur_row[i4 + 1] + cur_row[i4 + 2]) // 3

        prev_row, cur_row = cur_row, prev_row

    return width, height, gray


def _downsample_grayscale(
    src_w: int,
    src_h: int,
    gray: bytearray,
    dst_w: int = TARGET_WIDTH,
    dst_h: int = TARGET_HEIGHT,
) -> bytearray:
    """Area-average downsample a grayscale grid to (dst_w, dst_h) uint8."""
    out = bytearray(dst_w * dst_h)
    scale_x = src_w / dst_w
    scale_y = src_h / dst_h

    for dy in range(dst_h):
        y0 = int(dy * scale_y)
        y1 = max(y0 + 1, min(src_h, int((dy + 1) * scale_y)))
        out_row = dy * dst_w
        for dx in range(dst_w):
            x0 = int(dx * scale_x)
            x1 = max(x0 + 1, min(src_w, int((dx + 1) * scale_x)))
            acc = 0
            count = 0
            for sy in range(y0, y1):
                base = sy * src_w
                for sx in range(x0, x1):
                    acc += gray[base + sx]
                    count += 1
            out[out_row + dx] = (acc + (count >> 1)) // count if count else 0
    return out


def _load_downsampled_heightmap(
    png_path: Path,
    dst_w: int = TARGET_WIDTH,
    dst_h: int = TARGET_HEIGHT,
) -> bytearray:
    """Decode and downsample SCANsat elevation PNG (uses PIL if available, else stdlib)."""
    try:
        from PIL import Image  # type: ignore

        with Image.open(png_path) as img:
            gray = img.convert("L")
            resized = gray.resize((dst_w, dst_h), Image.Resampling.BOX)
            return bytearray(resized.tobytes())
    except ImportError:
        pass

    src_w, src_h, gray = _decode_png_grayscale_stdlib(png_path)
    return _downsample_grayscale(src_w, src_h, gray, dst_w, dst_h)


def find_scansat_elevation_png(body_name: str, scansat_dir: Path | None = None) -> Path | None:
    """Locate the highest-resolution SCANsat `<Body>_elevation_*.png` heightmap."""
    folder = scansat_dir or SCANSAT_DIR
    if not folder.is_dir():
        return None
    target_low = canonical_body_name(body_name).lower()
    best: tuple[int, Path] | None = None
    for fp in folder.glob("*.png"):
        m = _ELEV_NAME_RE.match(fp.name)
        if not m:
            continue
        if m.group(1).lower() != target_low:
            continue
        pixels = int(m.group(2)) * int(m.group(3))
        if best is None or pixels > best[0]:
            best = (pixels, fp)
    return best[1] if best is not None else None


def list_scanned_bodies(scansat_dir: Path | None = None) -> list[str]:
    """Return sorted canonical names of bodies that have SCANsat elevation maps on disk."""
    folder = scansat_dir or SCANSAT_DIR
    if not folder.is_dir():
        return []
    found: set[str] = set()
    for fp in folder.glob("*.png"):
        m = _ELEV_NAME_RE.match(fp.name)
        if m:
            found.add(canonical_body_name(m.group(1)))
    return sorted(found)


def get_bodies_catalog(scansat_dir: Path | None = None) -> dict[str, Any]:
    """Return full KSP body catalog and list of SCANsat-scanned bodies."""
    return {
        "bodies": {k: dict(v) for k, v in BODY_CATALOG.items()},
        "scanned": list_scanned_bodies(scansat_dir),
    }


def get_terrain_payload(body_name: str, scansat_dir: Path | None = None) -> dict[str, Any]:
    """Return cached SCANsat heightmap (180x90 uint8 base64) or smooth fallback for a body."""
    info = get_body_info(body_name)
    canon = info["body"]
    png_path = find_scansat_elevation_png(canon, scansat_dir=scansat_dir)

    if png_path is None:
        return {
            **info,
            "source": "smooth",
            "width": 0,
            "height": 0,
            "heights_b64": "",
            "raw_min": 0,
            "raw_max": 0,
            "decoded_min_alt_m": info["min_alt_m"],
            "decoded_max_alt_m": info["min_alt_m"],
            "filename": None,
        }

    try:
        mtime = png_path.stat().st_mtime
    except OSError:
        mtime = 0.0

    cache_key = f"{canon}:{png_path}"
    with _TERRAIN_LOCK:
        cached = _TERRAIN_CACHE.get(cache_key)
        if cached is not None and cached[0] == mtime:
            return cached[1]

    grid = _load_downsampled_heightmap(png_path, TARGET_WIDTH, TARGET_HEIGHT)
    raw_min = min(grid) if grid else 0
    raw_max = max(grid) if grid else 0
    min_alt = float(info["min_alt_m"])
    max_alt = float(info["max_alt_m"])
    span = max_alt - min_alt
    decoded_min = round(min_alt + (raw_min / 255.0) * span, 1)
    decoded_max = round(min_alt + (raw_max / 255.0) * span, 1)

    payload: dict[str, Any] = {
        **info,
        "source": "scansat",
        "width": TARGET_WIDTH,
        "height": TARGET_HEIGHT,
        "heights_b64": base64.b64encode(bytes(grid)).decode("ascii"),
        "raw_min": int(raw_min),
        "raw_max": int(raw_max),
        "decoded_min_alt_m": decoded_min,
        "decoded_max_alt_m": decoded_max,
        "filename": png_path.name,
    }

    with _TERRAIN_LOCK:
        _TERRAIN_CACHE[cache_key] = (mtime, payload)

    return payload
