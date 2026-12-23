#!/usr/bin/env python3
"""Procedural crisp aerospace decal & Easter-egg label generator for Mk3 Lander Can Phase 2.

Pure stdlib Python (``bytearray`` + ``zlib`` PNG encoder) + system ``/usr/bin/ffmpeg`` TrueType
``drawtext`` (``:expansion=none``) — zero Pillow or numpy dependency, runs cleanly inside the
sandbox under ``.venv/bin/python`` and inside Blender 4.2.9 LTS.

Outputs high-DPI PNG textures into ``mods/OOPS_Parts/mk3_lander/out/decals/``.
"""

from __future__ import annotations

import math
from pathlib import Path
import random
import shutil
import struct
import subprocess
import tempfile
import zlib

_ROOT = Path(__file__).resolve().parents[3]
MOD_DIR = _ROOT / "mods" / "OOPS_Parts" / "mk3_lander"
DECAL_DIR = MOD_DIR / "out" / "decals"

FONT_BOLD_CANDIDATES = (
    "/usr/share/fonts/fonts-go/Go-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)
FONT_MONO_CANDIDATES = (
    "/usr/share/fonts/fonts-go/Go-Mono-Bold.ttf",
    "/usr/share/fonts/fonts-go/Go-Mono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
)


def _find_font(candidates: tuple[str, ...]) -> str:
    for p in candidates:
        if Path(p).is_file():
            return p
    raise FileNotFoundError(f"No TrueType font found among: {candidates}")


class Canvas:
    """Fast pure-stdlib RGB uint8 pixel buffer with anti-aliased vector primitives."""

    def __init__(self, w: int, h: int, bg: tuple[int, int, int]) -> None:
        self.w = w
        self.h = h
        row = bytes(bg) * w
        self.buf = bytearray(row * h)

    def rect(self, x0: int, y0: int, x1: int, y1: int, col: tuple[int, int, int]) -> None:
        xa, xb = max(0, x0), min(self.w, x1)
        ya, yb = max(0, y0), min(self.h, y1)
        if xb <= xa or yb <= ya:
            return
        span = bytes(col) * (xb - xa)
        stride = self.w * 3
        off = xa * 3
        for y in range(ya, yb):
            i = y * stride + off
            self.buf[i : i + len(span)] = span

    def set_px(self, x: int, y: int, col: tuple[int, int, int]) -> None:
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.buf[i] = col[0]
            self.buf[i + 1] = col[1]
            self.buf[i + 2] = col[2]

    def circle(self, cx: float, cy: float, r: float, col: tuple[int, int, int], *, r_inner: float = 0.0) -> None:
        xa = max(0, int(cx - r - 1))
        xb = min(self.w, int(cx + r + 2))
        ya = max(0, int(cy - r - 1))
        yb = min(self.h, int(cy + r + 2))
        r2 = r * r
        ri2 = r_inner * r_inner
        c0, c1, c2 = col
        buf = self.buf
        w = self.w
        for y in range(ya, yb):
            dy2 = (y - cy) * (y - cy)
            row_i = y * w * 3
            for x in range(xa, xb):
                d2 = (x - cx) * (x - cx) + dy2
                if ri2 <= d2 <= r2:
                    i = row_i + x * 3
                    buf[i] = c0
                    buf[i + 1] = c1
                    buf[i + 2] = c2

    def line(self, x0: float, y0: float, x1: float, y1: float, thickness: float, col: tuple[int, int, int]) -> None:
        half_t = 0.5 * thickness
        ht2 = half_t * half_t
        xa = max(0, int(min(x0, x1) - half_t - 2))
        xb = min(self.w, int(max(x0, x1) + half_t + 3))
        ya = max(0, int(min(y0, y1) - half_t - 2))
        yb = min(self.h, int(max(y0, y1) + half_t + 3))
        dx, dy = x1 - x0, y1 - y0
        l2 = max(1e-6, dx * dx + dy * dy)
        c0, c1, c2 = col
        buf = self.buf
        w = self.w
        for y in range(ya, yb):
            row_i = y * w * 3
            for x in range(xa, xb):
                t = ((x - x0) * dx + (y - y0) * dy) / l2
                if t < 0.0:
                    t = 0.0
                elif t > 1.0:
                    t = 1.0
                px = x0 + t * dx
                py = y0 + t * dy
                if (x - px) ** 2 + (y - py) ** 2 <= ht2:
                    i = row_i + x * 3
                    buf[i] = c0
                    buf[i + 1] = c1
                    buf[i + 2] = c2

    def add_grain(self, seed: int, amp: int = 5) -> None:
        if amp <= 0:
            return
        rng = random.Random(seed)
        # Fast periodic tileable 64x64 noise patch stamped across canvas for crisp paper/metal micro-grain
        tw, th = 64, 64
        tile = [rng.randint(-amp, amp) for _ in range(tw * th)]
        buf = self.buf
        w, h = self.w, self.h
        for y in range(h):
            ty = (y & 63) * tw
            row_i = y * w * 3
            for x in range(w):
                d = tile[ty + (x & 63)]
                i = row_i + x * 3
                for c in range(3):
                    v = buf[i + c] + d
                    buf[i + c] = 0 if v < 0 else (255 if v > 255 else v)

    def write_png(self, path: Path) -> None:
        def _chunk(tag: bytes, data: bytes) -> bytes:
            crc = zlib.crc32(tag + data) & 0xFFFFFFFF
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

        stride = self.w * 3
        raw = b"".join(b"\x00" + bytes(self.buf[y * stride : (y + 1) * stride]) for y in range(self.h))
        ihdr = struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        png = (
            b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(raw, level=6))
            + _chunk(b"IEND", b"")
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(png)


def _esc(p: Path | str) -> str:
    return str(p).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _stamp_text_ffmpeg(
    canvas: Canvas,
    out_path: Path,
    text_items: list[tuple[str, str, int, str, str, str]],
) -> None:
    """Stamp anti-aliased TrueType text items onto ``canvas`` using system ``ffmpeg`` (``:expansion=none``)."""
    ffmpeg = shutil.which("ffmpeg") or "/usr/bin/ffmpeg"
    if not Path(ffmpeg).is_file():
        raise RuntimeError("ffmpeg binary not found")
    with tempfile.TemporaryDirectory(prefix="mk3_dec_") as td:
        tmp = Path(td)
        raw_png = tmp / "base.png"
        canvas.write_png(raw_png)
        if not text_items:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(raw_png, out_path)
            return
        filters: list[str] = []
        for idx, (txt, font_p, fsize, col, x_expr, y_expr) in enumerate(text_items):
            tf = tmp / f"t_{idx:02d}.txt"
            tf.write_text(txt, encoding="utf-8")
            filters.append(
                f"drawtext=fontfile='{_esc(font_p)}'"
                f":textfile='{_esc(tf)}'"
                f":expansion=none:fontcolor={col}:fontsize={fsize}:x={x_expr}:y={y_expr}"
            )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(raw_png),
            "-vf", ",".join(filters),
            "-frames:v", "1",
            str(out_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg drawtext failed for {out_path.name}: {res.stderr.strip()}")


# ---------------------------------------------------------------------------
# Individual Bespoke Decal Generators
# ---------------------------------------------------------------------------


def _gen_snacks_header(out_dir: Path, font_bold: str, font_mono: str) -> None:
    w, h = 1024, 256
    c = Canvas(w, h, (38, 42, 49))
    c.rect(8, 8, w - 8, h - 8, (54, 60, 70))
    c.rect(16, 16, w - 16, h - 16, (30, 34, 41))
    c.rect(28, 30, 500, h - 30, (226, 168, 34))
    c.rect(34, 36, 494, h - 36, (214, 156, 26))
    c.rect(34, 182, 494, 220, (28, 32, 38))
    c.rect(526, 30, w - 28, h - 30, (16, 20, 24))
    c.rect(536, 40, w - 38, h - 40, (10, 28, 16))
    c.circle(566, 72, 11, (48, 245, 110))
    c.add_grain(101, amp=3)

    _stamp_text_ffmpeg(
        c,
        out_dir / "decal_snacks_header.png",
        [
            ("SNACKS", font_bold, 92, "0x16191F", "86", "56"),
            ("RATION DISPENSER // MK3", font_mono, 24, "0xE8B430", "82", "188"),
            ("300/300", font_mono, 84, "0x42FA82", "588", "78"),
            ("NOMINAL  FULL", font_mono, 22, "0x2ED168", "660", "178"),
        ],
    )

    em = Canvas(w, h, (0, 0, 0))
    em.rect(536, 40, w - 38, h - 40, (6, 24, 12))
    em.circle(566, 72, 11, (54, 255, 120))
    _stamp_text_ffmpeg(
        em,
        out_dir / "decal_snacks_header_emiss.png",
        [
            ("300/300", font_mono, 84, "0x52FF8E", "588", "78"),
            ("NOMINAL  FULL", font_mono, 22, "0x34DE70", "660", "178"),
        ],
    )


def _gen_soil_gauge(out_dir: Path, font_bold: str, font_mono: str) -> None:
    s = 512
    cx, cy = 256.0, 256.0
    c = Canvas(s, s, (26, 29, 34))
    c.circle(cx, cy, 244, (236, 234, 226))
    c.circle(cx, cy, 244, (44, 48, 56), r_inner=232)

    # Radial color arcs (135..405 deg clockwise = 270 deg sweep)
    for y in range(24, s - 24):
        dy = y - cy
        for x in range(24, s - 24):
            dx = x - cx
            rr = math.hypot(dx, dy)
            if 186.0 <= rr <= 214.0:
                ang = (math.degrees(math.atan2(dy, dx)) + 360.0) % 360.0
                rel = (ang - 135.0) % 360.0
                if rel <= 162.0:
                    c.set_px(x, y, (44, 166, 78))
                elif rel <= 229.5:
                    c.set_px(x, y, (224, 152, 24))
                elif rel <= 270.0:
                    c.set_px(x, y, (206, 44, 36))

    for k in range(21):
        frac = k / 20.0
        a = math.radians(135.0 + frac * 270.0)
        r0 = 160.0 if (k % 2 == 0) else 174.0
        r1 = 216.0
        thk = 5.5 if (k % 4 == 0) else 3.0
        c.line(cx + r0 * math.cos(a), cy + r0 * math.sin(a), cx + r1 * math.cos(a), cy + r1 * math.sin(a), thk, (28, 32, 38))

    c.circle(cx, cy, 26, (44, 48, 56))
    c.add_grain(102, amp=2)

    _stamp_text_ffmpeg(
        c,
        out_dir / "decal_soil_gauge.png",
        [
            ("SOIL", font_bold, 54, "0x181C22", "(w-tw)/2", "158"),
            ("STORAGE %", font_mono, 24, "0x424852", "(w-tw)/2", "316"),
            ("0.0 kg", font_mono, 30, "0x1D7A3C", "(w-tw)/2", "352"),
            ("0", font_mono, 28, "0x181C22", "118", "346"),
            ("50", font_mono, 28, "0x181C22", "(w-tw)/2", "104"),
            ("100", font_mono, 28, "0xB8241C", "348", "346"),
        ],
    )


def _gen_sticky_note(
    out_path: Path,
    bg_rgb: tuple[int, int, int],
    lines: list[tuple[str, int, str]],
    font_bold: str,
    seed: int,
) -> None:
    s = 512
    c = Canvas(s, s, bg_rgb)
    top_rgb = (max(0, bg_rgb[0] - 18), max(0, bg_rgb[1] - 18), max(0, bg_rgb[2] - 18))
    c.rect(0, 0, s, 54, top_rgb)
    for y in range(s - 64, s):
        f = (y - (s - 64)) / 64.0
        sc = 1.0 - 0.08 * f
        c.rect(0, y, s, y + 1, (int(bg_rgb[0] * sc), int(bg_rgb[1] * sc), int(bg_rgb[2] * sc)))
    c.add_grain(seed, amp=5)

    items = []
    y_cur = 96
    for txt, fsize, col in lines:
        items.append((txt, font_bold, fsize, col, "(w-tw)/2", str(y_cur)))
        y_cur += int(fsize * 1.38)
    _stamp_text_ffmpeg(c, out_path, items)


def _gen_mechjeb_decals(out_dir: Path, font_bold: str, font_mono: str) -> None:
    w, h = 512, 640
    c = Canvas(w, h, (156, 162, 170))
    rng = random.Random(104)
    for y in range(h):
        d = rng.randint(-6, 6)
        c.rect(0, y, w, y + 1, (156 + d, 162 + d, 170 + d))
    c.rect(0, 0, w, 10, (44, 48, 56))
    c.rect(0, h - 10, w, h, (44, 48, 56))
    c.rect(0, 0, 10, h, (44, 48, 56))
    c.rect(w - 10, 0, w, h, (44, 48, 56))
    c.rect(34, 44, w - 34, 246, (192, 22, 18))
    c.rect(42, 52, w - 42, 238, (176, 18, 16))
    c.rect(46, 56, w - 46, 62, (242, 242, 240))
    c.rect(46, 228, w - 46, 234, (242, 242, 240))
    for kx in range(-2, 18):
        x0 = 36 + kx * 34
        c.line(x0, 585, x0 + 20, 612, 14, (220, 162, 24) if (kx % 2 == 0) else (26, 30, 36))
    c.rect(0, 570, 34, 620, (156, 162, 170))
    c.rect(w - 34, 570, w, 620, (156, 162, 170))
    c.add_grain(105, amp=2)

    _stamp_text_ffmpeg(
        c,
        out_dir / "decal_mechjeb_plate.png",
        [
            ("DO NOT TOUCH", font_bold, 50, "0xF8F9FA", "(w-tw)/2", "78"),
            ("MECHJEB", font_bold, 66, "0xFFE650", "(w-tw)/2", "146"),
            ("AUTO", font_mono, 24, "0x1D2128", "18", "346"),
            ("MAN", font_mono, 24, "0x1D2128", "436", "346"),
            ("OVERRIDE LOCK", font_mono, 26, "0x242830", "(w-tw)/2", "530"),
        ],
    )

    tape = Canvas(640, 140, (222, 198, 142))
    tape.add_grain(106, amp=8)
    _stamp_text_ffmpeg(
        tape,
        out_dir / "decal_mechjeb_tape.png",
        [("\"IT FLIES BETTER THAN JEB\"", font_bold, 38, "0x22201C", "(w-tw)/2", "48")],
    )

    sw = Canvas(256, 320, (24, 196, 86))
    sw.rect(14, 14, 242, 306, (44, 238, 112))
    sw.rect(26, 26, 230, 294, (28, 214, 94))
    _stamp_text_ffmpeg(
        sw,
        out_dir / "decal_mechjeb_switch.png",
        [
            ("MJ", font_bold, 72, "0x0A2A14", "(w-tw)/2", "68"),
            ("ON", font_bold, 72, "0x0A2A14", "(w-tw)/2", "164"),
        ],
    )


def _gen_duna_jar_label(out_dir: Path, font_bold: str, font_mono: str) -> None:
    w, h = 640, 260
    c = Canvas(w, h, (224, 199, 142))
    c.rect(0, 0, w, 10, (198, 174, 120))
    c.rect(0, h - 10, w, h, (198, 174, 120))
    c.add_grain(107, amp=8)
    _stamp_text_ffmpeg(
        c,
        out_dir / "decal_duna_jar_label.png",
        [
            ("DUNA SOIL", font_bold, 66, "0x261E16", "(w-tw)/2", "28"),
            ("NOT SNACKS!", font_bold, 52, "0xA81C14", "(w-tw)/2", "108"),
            ("(ARES 3 SAMPLE)", font_mono, 32, "0x362C22", "(w-tw)/2", "182"),
        ],
    )


def _gen_polaroids(out_dir: Path, font_bold: str) -> None:
    w, h = 512, 620
    ix0, iy0, ix1, iy1 = 36, 36, w - 36, 480
    ih = iy1 - iy0

    # --- Polaroid 1: Hestia 1 over Kerbin horizon ---
    p1 = Canvas(w, h, (236, 235, 230))
    p1.rect(ix0, iy0, ix1, iy1, (10, 14, 24))
    rng = random.Random(201)
    for _ in range(55):
        p1.circle(rng.randint(ix0 + 4, ix1 - 4), rng.randint(iy0 + 4, iy0 + 250), 1.5, (230, 238, 250))
    for y in range(iy0, iy1):
        dy = y - 835.0
        for x in range(ix0, ix1):
            d = math.hypot(x - 256.0, dy)
            if d < 522.0:
                if math.sin(x * 0.045 + y * 0.02) > 0.62:
                    p1.set_px(x, y, (224, 234, 244))
                elif 265 < x < 430 and 345 < y < 450:
                    p1.set_px(x, y, (58, 134, 68))
                else:
                    p1.set_px(x, y, (24, 92, 178))
            elif d <= 562.0:
                p1.set_px(x, y, (72, 168, 236))
    p1.rect(212, 172, 300, 190, (226, 230, 236))
    p1.rect(246, 138, 266, 224, (200, 206, 214))
    for wy in (122, 204):
        p1.rect(126, wy, 204, wy + 28, (32, 74, 152))
        p1.rect(308, wy, 386, wy + 28, (32, 74, 152))
    p1.add_grain(202, amp=3)
    _stamp_text_ffmpeg(p1, out_dir / "decal_polaroid_1.png", [("HESTIA 1 - LKO", font_bold, 42, "0x242830", "(w-tw)/2", "524")])

    # --- Polaroid 2: Phoebe 3 on Minmus mint flats ---
    p2 = Canvas(w, h, (236, 235, 230))
    p2.rect(ix0, iy0, ix1, iy1, (10, 12, 18))
    rng = random.Random(203)
    for _ in range(65):
        p2.circle(rng.randint(ix0 + 4, ix1 - 4), rng.randint(iy0 + 4, iy0 + 240), 1.5, (232, 240, 244))
    p2.circle(132, 128, 22, (52, 138, 212))
    for x in range(ix0, ix1):
        hy = int(308.0 + 26.0 * math.sin((x - 80.0) * 0.016) + 12.0 * math.cos(x * 0.032))
        p2.rect(x, hy, x + 1, 362, (112, 168, 148))
        p2.rect(x, 362, x + 1, iy1, (144, 198, 178))
    p2.rect(230, 294, 282, 344, (232, 234, 230))
    p2.rect(234, 344, 278, 368, (214, 166, 56))
    p2.line(234, 356, 208, 392, 6, (80, 86, 94))
    p2.line(278, 356, 304, 392, 6, (80, 86, 94))
    p2.add_grain(204, amp=3)
    _stamp_text_ffmpeg(p2, out_dir / "decal_polaroid_2.png", [("PHOEBE 3 - MINMUS", font_bold, 38, "0x242830", "(w-tw)/2", "526")])

    # --- Polaroid 3: Ares 3 on Duna ochre horizon ---
    p3 = Canvas(w, h, (236, 235, 230))
    for y in range(iy0, iy1):
        f = (y - iy0) / float(ih)
        p3.rect(ix0, y, ix1, y + 1, (int(128 + 82 * f), int(68 + 64 * f), int(52 + 38 * f)))
    p3.circle(378, 120, 26, (158, 152, 148))
    p3.circle(370, 114, 7, (124, 118, 114))
    for x in range(ix0, ix1):
        dy = int(296.0 + 22.0 * math.sin(x * 0.014) - 10.0 * math.cos(x * 0.03))
        p3.rect(x, dy, x + 1, 354, (176, 82, 42))
        p3.rect(x, 354, x + 1, iy1, (196, 98, 52))
    p3.rect(226, 290, 274, 344, (226, 224, 218))
    p3.rect(234, 344, 266, 366, (196, 150, 44))
    p3.line(232, 354, 206, 390, 6, (66, 70, 76))
    p3.line(268, 354, 294, 390, 6, (66, 70, 76))
    p3.line(332, 336, 332, 394, 4, (228, 232, 236))
    p3.rect(334, 336, 368, 358, (220, 160, 28))
    p3.add_grain(205, amp=3)
    _stamp_text_ffmpeg(p3, out_dir / "decal_polaroid_3.png", [("ARES 3 - DUNA", font_bold, 42, "0x242830", "(w-tw)/2", "524")])


def _gen_capcom_mug(out_dir: Path, font_bold: str, font_mono: str) -> None:
    w, h = 640, 256
    c = Canvas(w, h, (222, 162, 24))
    c.rect(0, 0, w, 20, (30, 34, 42))
    c.rect(0, h - 20, w, h, (30, 34, 42))
    c.rect(18, 28, w - 18, h - 28, (232, 174, 32))
    c.add_grain(108, amp=3)
    _stamp_text_ffmpeg(
        c,
        out_dir / "decal_capcom_mug.png",
        [
            ("CAPCOM", font_bold, 76, "0x16191F", "(w-tw)/2", "36"),
            ("APPROVED", font_bold, 58, "0x16191F", "(w-tw)/2", "118"),
            ("OOPS FLIGHT OPS", font_mono, 26, "0x2E343E", "(w-tw)/2", "190"),
        ],
    )


def _gen_comms_checklist(out_dir: Path, font_bold: str, font_mono: str) -> None:
    w, h = 512, 640
    c = Canvas(w, h, (238, 238, 234))
    c.rect(14, 14, w - 14, h - 14, (246, 246, 242))
    c.rect(26, 28, w - 26, 118, (32, 36, 44))
    c.rect(26, 118, w - 26, 130, (224, 164, 24))

    rows = [
        (168, "WAIT FOR COMMS"),
        (268, "LOCK CROSSFEED"),
        (368, "CHECK KER dV"),
        (468, "STOW PANELS"),
    ]
    items: list[tuple[str, str, int, str, str, str]] = [
        ("PRE-BURN CHECKLIST", font_bold, 38, "0xF4F6F8", "(w-tw)/2", "54"),
    ]
    for ry, label in rows:
        c.rect(42, ry, 98, ry + 56, (36, 42, 50))
        c.rect(48, ry + 6, 92, ry + 50, (242, 244, 240))
        c.line(54, ry + 28, 68, ry + 42, 8, (28, 164, 72))
        c.line(66, ry + 42, 88, ry + 14, 8, (28, 164, 72))
        c.rect(40, ry + 76, w - 40, ry + 79, (206, 210, 214))
        items.append((label, font_bold, 36, "0x1A1E24", "118", str(ry + 11)))

    c.rect(26, 566, w - 26, 612, (42, 46, 54))
    items.append(("OOPS AEROSPACE // NO REVERTS", font_mono, 22, "0xE8B430", "(w-tw)/2", "579"))

    c.add_grain(109, amp=2)
    _stamp_text_ffmpeg(c, out_dir / "decal_comms_checklist.png", items)


def _gen_exterior_stencils(out_dir: Path, font_bold: str) -> None:
    w, h = 1024, 224
    c = Canvas(w, h, (34, 38, 46))
    c.rect(0, 0, w, 64, (224, 166, 26))
    c.rect(0, 64, w, 70, (20, 24, 30))
    ports = [
        (128, "PWR", (212, 36, 30)),
        (384, "MP", (34, 108, 218)),
        (640, "DATA", (228, 134, 22)),
        (896, "ECS", (38, 178, 72)),
    ]
    items: list[tuple[str, str, int, str, str, str]] = [
        ("GROUND SERVICE UMBILICAL", font_bold, 42, "0x14171C", "(w-tw)/2", "13"),
    ]
    for cx, lbl, col in ports:
        c.rect(cx - 110, 82, cx + 110, h - 16, (22, 26, 32))
        c.rect(cx - 110, 82, cx + 110, 100, col)
        items.append((lbl, font_bold, 62, "0xF0F4F8", f"{cx}-tw/2", "118"))
    c.add_grain(110, amp=2)
    _stamp_text_ffmpeg(c, out_dir / "decal_umbilical_labels.png", items)

    we, he = 768, 192
    eva = Canvas(we, he, (32, 36, 42))
    eva.rect(8, 8, we - 8, he - 8, (224, 166, 26))
    eva.rect(18, 18, we - 18, he - 18, (26, 30, 36))
    eva.add_grain(111, amp=2)
    _stamp_text_ffmpeg(
        eva,
        out_dir / "decal_eva_placard.png",
        [
            ("EVA HATCH", font_bold, 62, "0xF6BE32", "(w-tw)/2", "34"),
            ("DEPRESSURIZE BEFORE OPENING", font_bold, 34, "0xECEFF4", "(w-tw)/2", "118"),
        ],
    )


def generate_all_decals(out_dir: Path = DECAL_DIR) -> dict[str, Path]:
    """Generate all crisp Phase 2 decal & Easter-egg PNG textures and return key -> Path map."""
    out_dir.mkdir(parents=True, exist_ok=True)
    font_bold = _find_font(FONT_BOLD_CANDIDATES)
    font_mono = _find_font(FONT_MONO_CANDIDATES)

    _gen_snacks_header(out_dir, font_bold, font_mono)
    _gen_soil_gauge(out_dir, font_bold, font_mono)

    _gen_sticky_note(
        out_dir / "decal_sticky_1.png",
        (246, 214, 58),
        [("NO REVERTS", 56, "0x1E1B14"), ("— CHECK", 54, "0x1E1B14"), ("STAGING!", 60, "0x9C1A14")],
        font_bold,
        seed=111,
    )
    _gen_sticky_note(
        out_dir / "decal_sticky_2.png",
        (124, 202, 246),
        [("IF IN DOUBT:", 50, "0x122230"), ("hand_over()", 56, "0x0B2B5C"), ("NO HEROICS", 44, "0x182C3E")],
        font_bold,
        seed=112,
    )
    _gen_sticky_note(
        out_dir / "decal_sticky_3.png",
        (248, 152, 186),
        [("CHECK KER", 58, "0x2E121E"), ("dV BEFORE", 56, "0x2E121E"), ("EVERY BURN", 52, "0x7A0C2A")],
        font_bold,
        seed=113,
    )

    _gen_mechjeb_decals(out_dir, font_bold, font_mono)
    _gen_duna_jar_label(out_dir, font_bold, font_mono)
    _gen_polaroids(out_dir, font_bold)
    _gen_capcom_mug(out_dir, font_bold, font_mono)
    _gen_comms_checklist(out_dir, font_bold, font_mono)
    _gen_exterior_stencils(out_dir, font_bold)

    paths = {
        "snacks_header": out_dir / "decal_snacks_header.png",
        "snacks_header_emiss": out_dir / "decal_snacks_header_emiss.png",
        "soil_gauge": out_dir / "decal_soil_gauge.png",
        "sticky_1": out_dir / "decal_sticky_1.png",
        "sticky_2": out_dir / "decal_sticky_2.png",
        "sticky_3": out_dir / "decal_sticky_3.png",
        "mechjeb_plate": out_dir / "decal_mechjeb_plate.png",
        "mechjeb_tape": out_dir / "decal_mechjeb_tape.png",
        "mechjeb_switch": out_dir / "decal_mechjeb_switch.png",
        "duna_jar_label": out_dir / "decal_duna_jar_label.png",
        "polaroid_1": out_dir / "decal_polaroid_1.png",
        "polaroid_2": out_dir / "decal_polaroid_2.png",
        "polaroid_3": out_dir / "decal_polaroid_3.png",
        "capcom_mug": out_dir / "decal_capcom_mug.png",
        "comms_checklist": out_dir / "decal_comms_checklist.png",
        "umbilical_labels": out_dir / "decal_umbilical_labels.png",
        "eva_placard": out_dir / "decal_eva_placard.png",
    }
    missing = [k for k, p in paths.items() if not p.is_file() or p.stat().st_size == 0]
    if missing:
        raise RuntimeError(f"Missing generated decal PNGs: {missing}")
    return paths


if __name__ == "__main__":
    res = generate_all_decals()
    print(f"[Mk3 Decals] Generated {len(res)} crisp PNG textures in {DECAL_DIR}")
