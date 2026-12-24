"""Raster island packer: exact concave shapes, holes included, bottom-left placement by FFT correlation."""

from __future__ import annotations

from dataclasses import dataclass
import math

from mathutils.geometry import box_fit_2d
import numpy as np


@dataclass
class Island:
    tris: np.ndarray  # (n, 3, 2), metres (already weighted)
    area: float


def align(points: np.ndarray) -> float:
    """Rotation that gives the tightest box."""
    return box_fit_2d([tuple(p) for p in points])


def rotate(tris: np.ndarray, angle: float) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    return tris @ np.array([[c, s], [-s, c]])


def _mask(tris: np.ndarray, cell: float, grow: float) -> np.ndarray:
    """Cells whose centre lies within `grow` of the island; tris start at the origin."""
    size = np.ceil((tris.reshape(-1, 2).max(0) + 2 * grow) / cell).astype(int) + 1
    out = np.zeros((size[1], size[0]), bool)
    for t in tris:
        t = t + grow
        lo = np.maximum(np.floor((t.min(0) - grow) / cell).astype(int), 0)
        hi = np.minimum(np.ceil((t.max(0) + grow) / cell).astype(int) + 1, size)
        gx, gy = np.meshgrid((np.arange(lo[0], hi[0]) + 0.5) * cell, (np.arange(lo[1], hi[1]) + 0.5) * cell)
        area = (t[1, 0] - t[0, 0]) * (t[2, 1] - t[0, 1]) - (t[1, 1] - t[0, 1]) * (t[2, 0] - t[0, 0])
        ok = np.ones(gx.shape, bool)
        for k in range(3):
            a, b = t[k], t[(k + 1) % 3]
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            if length > 1e-9:
                ok &= ((b[0] - a[0]) * (gy - a[1]) - (b[1] - a[1]) * (gx - a[0])) * math.copysign(1, area) / length > -grow
        out[lo[1]:hi[1], lo[0]:hi[0]] |= ok
    return out


def _place(islands: list[Island], scale: float, grid: int, gap: float) -> list[tuple[int, float, float]] | None:
    """(quarter turns, x, y) per island in 0-1 space, or None when they do not fit. gap = clear space in UV units."""
    cell = 1.0 / grid
    occupied = np.zeros((grid, grid), np.float32)
    spectrum = np.fft.rfft2(occupied)
    order = sorted(range(len(islands)), key=lambda i: -islands[i].area)
    out: list[tuple[int, float, float]] = [(0, 0.0, 0.0)] * len(islands)
    for i in order:
        best = None
        for q in range(4):
            t = rotate(islands[i].tris * scale, q * math.pi / 2)
            t = t - t.reshape(-1, 2).min(0)
            m = _mask(t, cell, gap / 2)
            h, w = m.shape
            if h > grid or w > grid:
                continue
            solid = m.mean() > 0.93
            if solid and q > 1:
                break
            pad = np.zeros((grid, grid), np.float32)
            pad[:h, :w] = m
            clash = np.fft.irfft2(spectrum * np.conj(np.fft.rfft2(pad)), s=(grid, grid))[:grid - h + 1, :grid - w + 1]
            free = np.argwhere(clash < 0.5)
            if len(free):
                y, x = free[0]  # row-major: lowest, then leftmost
                key = (y + h, x)
                if best is None or key < best[0]:
                    best = (key, q, x, y, m)
        if best is None:
            return None
        _, q, x, y, m = best
        occupied[y:y + m.shape[0], x:x + m.shape[1]] += m
        spectrum = np.fft.rfft2(occupied)
        out[i] = (q, x * cell + gap / 2, y * cell + gap / 2)
    return out


def pack(islands: list[Island], gap: float) -> tuple[float, list[tuple[int, float, float]]]:
    """Largest scale that fits: coarse bisection, then a fine-grid finish."""
    total = sum(i.area for i in islands)
    lo, hi = math.sqrt(0.40 / total), math.sqrt(0.92 / total)
    for _ in range(5):
        mid = (lo + hi) / 2
        if _place(islands, mid, 512, gap) is None:
            hi = mid
        else:
            lo = mid
    scale = lo * 1.035  # the finer grid wastes less, so start slightly above the coarse optimum
    while True:
        spots = _place(islands, scale, 1024, gap)
        if spots is not None:
            return scale, spots
        scale *= 0.988
