#!/usr/bin/env python3
"""Generate crisp 32x32 ZTheme-matched mod badge PNGs for OOPS_PartBadges.

Pure Python (stdlib only: struct + zlib). Outputs 32x32 RGBA PNG icons into
GameData/OOPS_Patches/Icons/<key>.png and optionally writes a scaled preview
contact sheet for visual verification.
"""

from __future__ import annotations

import argparse
import math
import struct
import zlib
from pathlib import Path

DEFAULT_ICONS_DIR = Path(
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program"
    "/GameData/OOPS_Patches/Icons"
)

# (icon_key, line1, line2_or_none, accent_hex)
# Synced 1:1 with ModRegistry.cs
BADGES: list[tuple[str, str, str | None, str]] = [
    ("nfp", "NFP", None, "#38BDF8"),
    ("nfe", "NFE", None, "#A3E635"),
    ("nfs", "NFS", None, "#FACC15"),
    ("nfsc", "NF", "SC", "#60A5FA"),
    ("nfc", "NFC", None, "#F59E0B"),
    ("nfx", "NFX", None, "#2DD4BF"),
    ("nflv", "NF", "LV", "#FB923C"),
    ("nfa", "NFA", None, "#818CF8"),
    ("fft", "FFT", None, "#E879F9"),
    ("cryo", "CR", "YO", "#22D3EE"),
    ("ka", "KA", None, "#34D399"),
    ("hc", "HC", None, "#F87171"),
    ("sh", "SH", None, "#FB7185"),
    ("sd", "SD", None, "#C084FC"),
    ("sspx", "SS", "PX", "#4ADE80"),
    ("mk4", "MK4", None, "#93C5FD"),
    ("kpbs", "KP", "BS", "#F97316"),
    ("fur", "FUR", None, "#FBBF24"),
    ("pet", "PET", None, "#FB923C"),
    ("b10", "B10", None, "#94A3B8"),
    ("rs_plus", "RS+", None, "#E2E8F0"),
    ("scan", "SC", "AN", "#22C55E"),
    ("kas", "KAS", None, "#EAB308"),
    ("rc", "RC", None, "#EF4444"),
    ("sdhi", "SD", "HI", "#3B82F6"),
    ("kre", "KRE", None, "#F43F5E"),
    ("snk", "SNK", None, "#10B981"),
    ("wbi", "WBI", None, "#0EA5E9"),
    ("mj", "MJ", None, "#84CC16"),
    ("ker", "KER", None, "#F59E0B"),
    ("cd", "CD", None, "#D946EF"),
    ("rpm", "RPM", None, "#4ADE80"),
]

# Crisp 5x7 uppercase/symbol pixel font (each row is 5 bits).
FONT_5X7: dict[str, list[str]] = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01111", "10000", "10000", "10000", "10000", "10000", "01111"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "G": ["01111", "10000", "10000", "10111", "10001", "10001", "01110"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "J": ["00111", "00010", "00010", "00010", "10010", "10010", "01100"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "Q": ["01110", "10001", "10001", "10001", "10101", "10010", "01101"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    "W": ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    "X": ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
    "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    "0": ["01110", "10011", "10101", "10101", "10101", "11001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00110", "01000", "10000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["01110", "10000", "11110", "10001", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00001", "01110"],
    "+": ["00000", "00100", "00100", "11111", "00100", "00100", "00000"],
}


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def blend(dst: tuple[int, int, int, int], src: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    sa = src[3] / 255.0
    da = dst[3] / 255.0
    oa = sa + da * (1.0 - sa)
    if oa <= 0.0:
        return (0, 0, 0, 0)
    r = int(round((src[0] * sa + dst[0] * da * (1.0 - sa)) / oa))
    g = int(round((src[1] * sa + dst[1] * da * (1.0 - sa)) / oa))
    b = int(round((src[2] * sa + dst[2] * da * (1.0 - sa)) / oa))
    return (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)), int(round(oa * 255)))


def rounded_rect_sdf(x: float, y: float, size: float, radius: float) -> float:
    half = size / 2.0
    cx = abs(x - half) - (half - radius)
    cy = abs(y - half) - (half - radius)
    outside = math.hypot(max(cx, 0.0), max(cy, 0.0))
    inside = min(max(cx, cy), 0.0)
    return outside + inside - radius


def draw_glyph(
    buf: list[list[tuple[int, int, int, int]]],
    ch: str,
    x0: int,
    y0: int,
    sx: int,
    sy: int,
    color: tuple[int, int, int, int],
    bold_x: bool = False,
) -> None:
    glyph = FONT_5X7.get(ch.upper())
    if not glyph:
        return
    h = len(buf)
    w = len(buf[0])
    for r, row in enumerate(glyph):
        for c, bit in enumerate(row):
            if bit != "1":
                continue
            for dy in range(sy):
                for dx in range(sx + (1 if bold_x else 0)):
                    px = x0 + c * sx + dx
                    py = y0 + r * sy + dy
                    if 0 <= px < w and 0 <= py < h:
                        buf[py][px] = blend(buf[py][px], color)


def render_badge_64(line1: str, line2: str | None, accent_hex: str) -> list[list[tuple[int, int, int, int]]]:
    """Render at 64x64 then downsample 2x2 to 32x32 for ultra-crisp AA edges."""
    size = 64
    ar, ag, ab = hex_to_rgb(accent_hex)
    # ZTheme dark plate with a slight tint of the accent color
    bg_r = int(16 * 0.88 + ar * 0.12)
    bg_g = int(20 * 0.88 + ag * 0.12)
    bg_b = int(28 * 0.88 + ab * 0.12)

    buf: list[list[tuple[int, int, int, int]]] = [
        [(0, 0, 0, 0) for _ in range(size)] for _ in range(size)
    ]

    radius = 12.0
    border = 4.0
    for y in range(size):
        for x in range(size):
            d = rounded_rect_sdf(x + 0.5, y + 0.5, size - 2.0, radius)
            # Outer anti-aliased alpha
            outer_a = max(0.0, min(1.0, 0.5 - d))
            if outer_a <= 0.0:
                continue
            # Border vs interior mix
            inner_t = max(0.0, min(1.0, (d + border) + 0.5))
            # Subtle vertical sheen on interior
            sheen = 1.0 + (0.08 * (1.0 - y / float(size)))
            ir = min(255, int(bg_r * sheen))
            ig = min(255, int(bg_g * sheen))
            ib = min(255, int(bg_b * sheen))
            cr = int(round(ir * (1.0 - inner_t) + ar * inner_t))
            cg = int(round(ig * (1.0 - inner_t) + ag * inner_t))
            cb = int(round(ib * (1.0 - inner_t) + ab * inner_t))
            ca = int(round(outer_a * (242 + 13 * inner_t)))
            buf[y][x] = (cr, cg, cb, min(255, ca))

    fg = (248, 250, 252, 255)
    fg_top = (
        int(248 * 0.72 + ar * 0.28),
        int(250 * 0.72 + ag * 0.28),
        int(252 * 0.72 + ab * 0.28),
        255,
    )
    shadow = (6, 8, 12, 200)

    def draw_centered_row(
        text: str, y_center: int, sx: int, sy: int, gap: int, color: tuple[int, int, int, int], bold_x: bool
    ) -> None:
        glyph_w = 5 * sx + (1 if bold_x else 0)
        glyph_h = 7 * sy
        total_w = len(text) * glyph_w + max(0, len(text) - 1) * gap
        x_start = (size - total_w) // 2
        y_start = y_center - glyph_h // 2
        for i, ch in enumerate(text):
            gx = x_start + i * (glyph_w + gap)
            draw_glyph(buf, ch, gx, y_start + 2, sx, sy, shadow, bold_x=bold_x)
            draw_glyph(buf, ch, gx, y_start, sx, sy, color, bold_x=bold_x)

    if line2 is not None:
        # 2x2 stacked layout (4-char monograms like NFLV, SSPX, KPBS, CRYO)
        draw_centered_row(line1, 21, sx=3, sy=3, gap=5, color=fg_top, bold_x=True)
        draw_centered_row(line2, 44, sx=3, sy=3, gap=5, color=fg, bold_x=True)
    elif len(line1) <= 2:
        # Bold 2-char layout (KA, HC, SH, RC, MJ, CD, SD)
        draw_centered_row(line1, 32, sx=4, sy=4, gap=6, color=fg, bold_x=True)
    else:
        # Crisp 3-char layout (NFP, NFE, FUR, PET, RS+, etc.)
        draw_centered_row(line1, 32, sx=3, sy=4, gap=2, color=fg, bold_x=False)

    return buf


def downsample_2x(buf64: list[list[tuple[int, int, int, int]]]) -> list[list[tuple[int, int, int, int]]]:
    out: list[list[tuple[int, int, int, int]]] = []
    for y in range(0, 64, 2):
        row: list[tuple[int, int, int, int]] = []
        for x in range(0, 64, 2):
            samples = [
                buf64[y][x],
                buf64[y][x + 1],
                buf64[y + 1][x],
                buf64[y + 1][x + 1],
            ]
            sum_a = sum(p[3] for p in samples)
            if sum_a == 0:
                row.append((0, 0, 0, 0))
            else:
                r = int(round(sum(p[0] * p[3] for p in samples) / sum_a))
                g = int(round(sum(p[1] * p[3] for p in samples) / sum_a))
                b = int(round(sum(p[2] * p[3] for p in samples) / sum_a))
                a = int(round(sum_a / 4.0))
                row.append((r, g, b, a))
        out.append(row)
    return out


def write_png(path: Path, pixels: list[list[tuple[int, int, int, int]]]) -> None:
    h = len(pixels)
    w = len(pixels[0])
    raw = bytearray()
    for row in pixels:
        raw.append(0)  # Filter type 0 (None)
        for r, g, b, a in row:
            raw.extend((r, g, b, a))

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)  # 8-bit RGBA
    idat = zlib.compress(bytes(raw), level=9)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def write_contact_sheet(
    sheet_path: Path, rendered: list[tuple[str, list[list[tuple[int, int, int, int]]]]]
) -> None:
    """Write a 4x-zoom + 1x-actual preview contact sheet on dark ZTheme bg."""
    cols = 8
    rows = math.ceil(len(rendered) / cols)
    cell_w = 88
    cell_h = 88
    w = cols * cell_w
    h = rows * cell_h
    canvas = [[(42, 46, 54, 255) for _ in range(w)] for _ in range(h)]
    for idx, (_key, px32) in enumerate(rendered):
        r = idx // cols
        c = idx % cols
        ox = c * cell_w
        oy = r * cell_h
        # Draw 2x preview (64x64) on left-top and 1x (18x18-ish 32x32) next to it
        for y in range(32):
            for x in range(32):
                p = px32[y][x]
                for dy in range(2):
                    for dx in range(2):
                        canvas[oy + 12 + y * 2 + dy][ox + 12 + x * 2 + dx] = blend(
                            canvas[oy + 12 + y * 2 + dy][ox + 12 + x * 2 + dx], p
                        )
    write_png(sheet_path, canvas)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate OOPS mod badge PNGs.")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_ICONS_DIR)
    parser.add_argument("--contact-sheet", type=Path, default=None)
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    rendered = []
    for key, line1, line2, accent in BADGES:
        px32 = downsample_2x(render_badge_64(line1, line2, accent))
        write_png(args.out_dir / f"{key}.png", px32)
        rendered.append((key, px32))

    if args.contact_sheet is not None:
        write_contact_sheet(args.contact_sheet, rendered)

    print(f"Generated {len(rendered)} icons in {args.out_dir}")


if __name__ == "__main__":
    main()
