"""Generate the OML panel / stencil maps (stdlib + ffmpeg).  R = stencil mask, G = surface height, B = panel tone.

door_map.png: 6 columns (bays 01-06) of the flush door;  skin_map.png: one skin sector between two bays (4x layout).
"""
from __future__ import annotations

import math
from pathlib import Path
import random
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kinematics as K  # noqa: E402

TEX = HERE / "tex"
FINISHES = ("Restock White", "Slate Gunmetal", "Matte Thermal", "Satin Titanium")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
H = 2560
Z0, Z1 = -1.0, 1.0
PX = H / (Z1 - Z0)                      # pixels per metre
DOOR_W = 0.60                           # metres covered by one door column
DOOR_COLS = 6                           # bay numbers 01-06; only the index patch differs
SKIN_W = 1.40


class Map:
    def __init__(self, width_m, cols=1):
        self.wm, self.cols = width_m, cols
        self.cw = round(width_m * PX)
        self.w = self.cw * cols
        self.h = [bytearray(b"\x80" * self.w) for _ in range(H)]
        self.tone = [bytearray(b"\x80" * self.w) for _ in range(H)]
        self.text: list[str] = []

    def xy(self, u, z, col=0):
        return (u / self.wm + 0.5) * self.cw + col * self.cw, (Z1 - z) * PX

    def _fill(self, buf, u0, z0, u1, z1, val, col):
        x0, y1 = self.xy(u0, z0, col)
        x1, y0 = self.xy(u1, z1, col)
        x0, x1 = max(col * self.cw, round(x0)), min((col + 1) * self.cw, max(round(x1), round(x0) + 1))
        for y in range(max(0, round(y0)), min(H, max(round(y1), round(y0) + 1))):
            buf[y][x0:x1] = bytes([val]) * (x1 - x0)

    def panel(self, u0, z0, u1, z1, tone):
        for c in range(self.cols):
            self._fill(self.tone, u0, z0, u1, z1, tone, c)

    def seam(self, u0, z0, u1, z1, w=0.0032):
        for c in range(self.cols):
            for g, v in ((w, 84), (w / 2, 24)):
                self._fill(self.h, min(u0, u1) - g / 2, min(z0, z1) - g / 2, max(u0, u1) + g / 2, max(z0, z1) + g / 2, v, c)

    def frame(self, u0, z0, u1, z1, w=0.0032):
        for a in ((u0, z0, u1, z0), (u0, z1, u1, z1), (u0, z0, u0, z1), (u1, z0, u1, z1)):
            self.seam(*a, w)

    def rivet(self, u, z, r=0.0046):
        for c in range(self.cols):
            x, y = self.xy(u, z, c)
            n = math.ceil(r * PX) + 1
            for j in range(-n, n + 1):
                for i in range(-n, n + 1):
                    d = math.hypot(i, j) / (r * PX)
                    if d < 1.25 and 0 <= round(y) + j < H and 0 <= round(x) + i < self.w:
                        self.h[round(y) + j][round(x) + i] = 70 if d > 0.95 else round(150 + 60 * math.sqrt(1 - d * d))

    def rivets(self, u0, z0, u1, z1, pitch=0.060):
        n = max(1, round(math.hypot(u1 - u0, z1 - z0) / pitch))
        for i in range(n + 1):
            self.rivet(K.lerp(u0, u1, i / n), K.lerp(z0, z1, i / n))

    def label(self, s, u, z, size, col=0, grey="white"):
        x, y = self.xy(u, z, col)
        self.text.append(f"drawtext=fontfile={FONT}:expansion=none:text='{s}':x={x:.0f}-text_w/2:y={y:.0f}-text_h/2:"
                         f"fontsize={size * PX * 1.37:.0f}:fontcolor={grey}")

    def write(self, dst):
        TEX.mkdir(exist_ok=True)
        raw = subprocess.run(["/usr/bin/ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"color=black:s={self.w}x{H}:d=1:r=1", "-vf",
                              ",".join(["format=gray", *self.text, "format=gray"]), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                             check=True, capture_output=True).stdout
        buf = bytearray(3 * self.w * H)
        buf[0::3], buf[1::3], buf[2::3] = raw, b"".join(self.h), b"".join(self.tone)
        subprocess.run(["/usr/bin/ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{self.w}x{H}", "-i", "-",
                        "-frames:v", "1", "-update", "1", str(TEX / dst)], input=bytes(buf), check=True)


def door():
    m = Map(DOOR_W, DOOR_COLS)
    e, (z0, z1) = K.DOOR_HW, K.DOOR_Z
    for a, b, tone in ((-0.60, 0.50, 132), (0.50, z1, 122), (z1, 0.98, 134), (z0, -0.60, 120)):
        m.panel(-e, a, e, b, tone)
    m.frame(-e + 0.002, z0 + 0.002, e - 0.002, z1 - 0.002, 0.003)
    m.rivets(-e + 0.045, K.CAP_Z + 0.025, e - 0.045, K.CAP_Z + 0.025)
    m.rivets(-e + 0.045, K.SKIN_Z[1] - 0.025, e - 0.045, K.SKIN_Z[1] - 0.025)
    for z in (0.50, -0.60):
        m.seam(-e, z, e, z)
        for dz in (0.020, -0.020):
            m.rivets(-e + 0.045, z + dz, e - 0.045, z + dz)
    for s in (1, -1):
        m.rivets(s * (e - 0.018), z0 + 0.03, s * (e - 0.018), z1 - 0.03, 0.075)
        for z in (-0.78, 0.30):          # flush latch pockets
            u = s * 0.225
            m.frame(u - 0.026, z - 0.044, u + 0.026, z + 0.044)
            m.frame(u - 0.010, z - 0.026, u + 0.010, z + 0.026, 0.0045)
    for c in range(DOOR_COLS):
        m.label("ALR-25", 0, 0.335, 0.062, c)
        m.label("OOPS", 0, 0.262, 0.030, c)
        m.label(f"{c + 1:02d}", 0, -0.440, 0.100, c)
        m.label("LANDING BAY", 0, -0.535, 0.017, c)
        m.label("NO STEP", 0, -0.700, 0.024, c)
        for s in (1, -1):
            m.label("LATCH", s * 0.225, -0.706, 0.011, c)
            m.label("▼", s * 0.225, -0.724, 0.011, c)
    m.write("door_map.png")


def skin():
    m = Map(SKIN_W)
    e, (z0, z1) = 0.679, K.SKIN_Z
    rng = random.Random(25)
    us, zs = (-0.70, -0.235, 0.235, 0.70), (z0, -0.60, 0.50, z1)
    for i in range(3):
        for j in range(3):
            m.panel(us[i], zs[j], us[i + 1], zs[j + 1], rng.randint(118, 138))
    for z in zs[1:3]:
        m.seam(-0.70, z, 0.70, z)
        for dz in (0.020, -0.020):
            m.rivets(-e + 0.03, z + dz, e - 0.03, z + dz)
    for u in us[1:3]:
        m.seam(u, z0, u, z1)
        m.rivets(u - 0.020, z0 + 0.03, u - 0.020, z1 - 0.03, 0.090)
        m.rivets(u + 0.020, z0 + 0.03, u + 0.020, z1 - 0.03, 0.090)
    for s in (1, -1):
        m.rivets(s * (e - 0.016), z0 + 0.03, s * (e - 0.016), z1 - 0.03, 0.075)
    m.frame(0.30, -0.42, 0.44, -0.24)     # service access hatch
    for u in (0.314, 0.426):
        for z in (-0.406, -0.254):
            m.rivet(u, z)
    m.label("OOPS AEROSPACE", 0, 0.735, 0.030)
    m.label("INSIGHT  2.50 M", 0, 0.685, 0.017)
    m.label("SERVICE", 0.37, -0.330, 0.012)
    m.label("NO STEP", -0.455, -0.880, 0.020)
    m.write("skin_map.png")


def honeycomb():
    """Tileable hex height tile for the bay liner."""
    w, h = 174, 300
    rows = []
    for y in range(h):
        row = bytearray(w)
        for x in range(w):
            best = []
            for j in range(-1, 4):
                for i in range(-1, 3):
                    best.append(math.hypot(x - (i + 0.5 * (j % 2)) * w, y - j * h / 2))
            best.sort()
            row[x] = 40 if best[1] - best[0] < 16 else 150
        rows.append(bytes(row))
    TEX.mkdir(exist_ok=True)
    pgm = TEX / "_hex.pgm"
    pgm.write_bytes(b"P5\n%d %d\n255\n" % (w, h) + b"".join(rows))
    subprocess.run(["/usr/bin/ffmpeg", "-loglevel", "error", "-y", "-i", str(pgm), "-frames:v", "1", "-update", "1", str(TEX / "hex.png")], check=True)
    pgm.unlink()


if __name__ == "__main__":
    door()
    skin()
    honeycomb()
