#!/usr/bin/env python3
"""Reusable interactive multi-polygon SVG Craft Blueprint Visualizer for OOPS.

Reads a declarative JSON craft specification (supporting ``"mode": "sph"`` for
aircraft/spaceplanes and ``"mode": "vab"`` for vertical rockets), computes
exact mass, TWR, and Wet/Dry CoM shift metrics directly from the part list,
and renders a self-contained offline aerospace CAD HTML blueprint with
synchronized multi-view hover/click inspection, interactive layer toggles,
an SPH/VAB build checklist, and standalone composite SVG export.

Usage:
    .venv/bin/python tools/blueprint.py docs/blueprints/daedalus_1.json
    .venv/bin/python tools/blueprint.py docs/blueprints/daedalus_1.json --out out.html
"""

from __future__ import annotations

import argparse
from html import escape as html_escape
import json
import math
from pathlib import Path
import re
import sys
from typing import Any
import xml.etree.ElementTree as ET

# ---------------------------------------------------------------------------
# Engineering Calculator
# ---------------------------------------------------------------------------


def compute_metrics(spec: dict[str, Any]) -> dict[str, Any]:
    """Compute mass, TWR, Wet/Dry CoM, shift, static margin, and cost from spec."""
    parts = spec.get("parts", [])
    g0 = float(spec.get("gravity_ms2", 9.80665))
    mode = spec.get("mode", "sph").lower()

    dry_mass = 0.0
    fuel_mass = 0.0
    total_thrust_kn = 0.0
    total_cost = 0.0
    part_count = 0

    dry_moment = 0.0
    wet_moment = 0.0
    wet_z_moment = 0.0

    for item in parts:
        cnt = int(item.get("count", 1))
        d_m = float(item.get("dry_mass_t", 0.0)) * cnt
        f_m = float(item.get("fuel_mass_t", 0.0)) * cnt
        w_m = d_m + f_m
        thrust = float(item.get("thrust_kn", 0.0)) * cnt
        cost = float(item.get("cost", 0.0)) * cnt

        axis_coord = float(item.get("x_com_m" if mode == "sph" else "z_com_m", 0.0))
        vert_coord = float(item.get("z_com_m", 0.0))

        dry_mass += d_m
        fuel_mass += f_m
        total_thrust_kn += thrust
        total_cost += cost
        part_count += cnt

        dry_moment += d_m * axis_coord
        wet_moment += w_m * axis_coord
        wet_z_moment += w_m * vert_coord

    wet_mass = dry_mass + fuel_mass
    wet_com = wet_moment / wet_mass if wet_mass > 0 else 0.0
    dry_com = dry_moment / dry_mass if dry_mass > 0 else 0.0
    wet_com_z = wet_z_moment / wet_mass if wet_mass > 0 else 0.0
    com_shift_m = dry_com - wet_com
    com_shift_cm = com_shift_m * 100.0
    twr_sl = total_thrust_kn / (wet_mass * g0) if wet_mass > 0 else 0.0
    twr_dry = total_thrust_kn / (dry_mass * g0) if dry_mass > 0 else 0.0

    aero = spec.get("aerodynamics", {})
    col_x = aero.get("col_x_m")
    col_z = aero.get("col_z_m", wet_com_z)
    static_margin_wet = (float(col_x) - wet_com) if col_x is not None else None
    static_margin_dry = (float(col_x) - dry_com) if col_x is not None else None

    lf_units = sum(
        float(p.get("resources", {}).get("LiquidFuel", 0.0)) * int(p.get("count", 1))
        for p in parts
    )
    ox_units = sum(
        float(p.get("resources", {}).get("Oxidizer", 0.0)) * int(p.get("count", 1))
        for p in parts
    )

    return {
        "wet_mass_t": round(wet_mass, 4),
        "dry_mass_t": round(dry_mass, 4),
        "fuel_mass_t": round(fuel_mass, 4),
        "lf_units": round(lf_units, 1),
        "ox_units": round(ox_units, 1),
        "thrust_kn": round(total_thrust_kn, 1),
        "twr_sl": round(twr_sl, 2),
        "twr_dry": round(twr_dry, 2),
        "wet_com_m": round(wet_com, 4),
        "dry_com_m": round(dry_com, 4),
        "wet_com_z_m": round(wet_com_z, 4),
        "com_shift_m": round(com_shift_m, 4),
        "com_shift_cm": round(com_shift_cm, 1),
        "col_x_m": float(col_x) if col_x is not None else None,
        "col_z_m": float(col_z) if col_z is not None else None,
        "static_margin_wet_m": round(static_margin_wet, 3) if static_margin_wet is not None else None,
        "static_margin_dry_m": round(static_margin_dry, 3) if static_margin_dry is not None else None,
        "part_count": part_count,
        "distinct_entries": len(parts),
        "total_cost": int(round(total_cost)),
    }


# ---------------------------------------------------------------------------
# SVG Primitive Helpers
# ---------------------------------------------------------------------------


def _f(val: float) -> str:
    """Format a float cleanly for SVG attributes."""
    if abs(val) < 1e-6:
        val = 0.0
    return f"{val:.2f}".rstrip("0").rstrip(".")


def _attrs(extra: dict[str, Any] | None = None) -> str:
    if not extra:
        return ""
    parts = []
    for key, val in extra.items():
        if val is None:
            continue
        k = key.replace("_", "-")
        parts.append(f'{k}="{html_escape(str(val), quote=True)}"')
    return (" " + " ".join(parts)) if parts else ""


def _poly(pts: list[tuple[float, float]], **kw: Any) -> str:
    coord_str = " ".join(f"{_f(x)},{_f(y)}" for x, y in pts)
    return f'<polygon points="{coord_str}"{_attrs(kw)}/>'


def _path(d: str, **kw: Any) -> str:
    return f'<path d="{d}"{_attrs(kw)}/>'


def _rect(x: float, y: float, w: float, h: float, **kw: Any) -> str:
    return f'<rect x="{_f(x)}" y="{_f(y)}" width="{_f(w)}" height="{_f(h)}"{_attrs(kw)}/>'


def _line(x1: float, y1: float, x2: float, y2: float, **kw: Any) -> str:
    return f'<line x1="{_f(x1)}" y1="{_f(y1)}" x2="{_f(x2)}" y2="{_f(y2)}"{_attrs(kw)}/>'


def _circle(cx: float, cy: float, r: float, **kw: Any) -> str:
    return f'<circle cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(r)}"{_attrs(kw)}/>'


def _ellipse(cx: float, cy: float, rx: float, ry: float, **kw: Any) -> str:
    return f'<ellipse cx="{_f(cx)}" cy="{_f(cy)}" rx="{_f(rx)}" ry="{_f(ry)}"{_attrs(kw)}/>'


def _text(x: float, y: float, content: str, **kw: Any) -> str:
    return f'<text x="{_f(x)}" y="{_f(y)}"{_attrs(kw)}>{html_escape(content)}</text>'


def _wrap_part(
    part: dict[str, Any],
    inner_elements: list[str],
    extra_cls: str = "",
) -> str:
    """Wrap part SVG primitives in an interactive data-part-id group."""
    if not inner_elements:
        return ""
    pid = part["id"]
    cls = "part-group"
    if extra_cls:
        cls += f" {extra_cls}"
    if part.get("is_cargo_door"):
        cls += " cargo-shell"
    if part.get("is_internal"):
        cls += " cargo-internal"
    axis = part.get("control_axis")
    axis_attr = f' data-axis="{html_escape(str(axis), quote=True)}"' if axis else ""
    body = "\n      ".join(inner_elements)
    return (
        f'    <g class="{cls}" data-part-id="{html_escape(pid, quote=True)}"{axis_attr} '
        f'tabindex="0" role="button" aria-label="{html_escape(part["title"], quote=True)}">\n'
        f"      {body}\n"
        f"    </g>"
    )


def _svg_defs(prefix: str) -> str:
    """Return shared aerospace CAD gradients, patterns, and highlight filters."""
    return f"""  <defs>
    <linearGradient id="{prefix}-mk2-top" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#8ea4be"/>
      <stop offset="22%" stop-color="#c9d8e8"/>
      <stop offset="50%" stop-color="#eef5fc"/>
      <stop offset="78%" stop-color="#c4d3e3"/>
      <stop offset="100%" stop-color="#7c92ad"/>
    </linearGradient>
    <linearGradient id="{prefix}-mk2-side" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#e5eef8"/>
      <stop offset="35%" stop-color="#c5d4e5"/>
      <stop offset="68%" stop-color="#8a9fb8"/>
      <stop offset="74%" stop-color="#2a3444"/>
      <stop offset="100%" stop-color="#171f2c"/>
    </linearGradient>
    <linearGradient id="{prefix}-tank-top" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#879db6"/>
      <stop offset="25%" stop-color="#c3d3e4"/>
      <stop offset="50%" stop-color="#e6eff9"/>
      <stop offset="75%" stop-color="#bccde0"/>
      <stop offset="100%" stop-color="#758ca6"/>
    </linearGradient>
    <linearGradient id="{prefix}-titanium" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#b8c7d9"/>
      <stop offset="40%" stop-color="#64748b"/>
      <stop offset="75%" stop-color="#334155"/>
      <stop offset="100%" stop-color="#1e293b"/>
    </linearGradient>
    <linearGradient id="{prefix}-titanium-h" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#94a3b8"/>
      <stop offset="45%" stop-color="#475569"/>
      <stop offset="100%" stop-color="#1e293b"/>
    </linearGradient>
    <linearGradient id="{prefix}-wing" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#dbe6f3"/>
      <stop offset="45%" stop-color="#a6b9cf"/>
      <stop offset="100%" stop-color="#687e99"/>
    </linearGradient>
    <linearGradient id="{prefix}-control" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#b8c9dd"/>
      <stop offset="100%" stop-color="#788ea8"/>
    </linearGradient>
    <linearGradient id="{prefix}-bay-deck" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#0f1b2e"/>
      <stop offset="50%" stop-color="#182944"/>
      <stop offset="100%" stop-color="#0f1b2e"/>
    </linearGradient>
    <linearGradient id="{prefix}-solar" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#2563eb"/>
      <stop offset="50%" stop-color="#1d4ed8"/>
      <stop offset="100%" stop-color="#1e3a8a"/>
    </linearGradient>
    <linearGradient id="{prefix}-gold" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#fde68a"/>
      <stop offset="50%" stop-color="#d97706"/>
      <stop offset="100%" stop-color="#92400e"/>
    </linearGradient>
    <radialGradient id="{prefix}-intake-dark" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#020617"/>
      <stop offset="70%" stop-color="#0f172a"/>
      <stop offset="100%" stop-color="#334155"/>
    </radialGradient>
    <radialGradient id="{prefix}-tire" cx="45%" cy="45%" r="55%">
      <stop offset="0%" stop-color="#334155"/>
      <stop offset="65%" stop-color="#1e293b"/>
      <stop offset="100%" stop-color="#090d16"/>
    </radialGradient>
    <radialGradient id="{prefix}-quantum" cx="40%" cy="40%" r="60%">
      <stop offset="0%" stop-color="#a5f3fc"/>
      <stop offset="55%" stop-color="#06b6d4"/>
      <stop offset="100%" stop-color="#164e63"/>
    </radialGradient>
    <linearGradient id="{prefix}-ground" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#1e293b" stop-opacity="0.7"/>
      <stop offset="100%" stop-color="#0b1220" stop-opacity="0"/>
    </linearGradient>
    <filter id="{prefix}-glow-cyan" x="-15%" y="-15%" width="130%" height="130%">
      <feDropShadow dx="0" dy="0" stdDeviation="2.5" flood-color="#38bdf8" flood-opacity="0.9"/>
    </filter>
    <filter id="{prefix}-glow-amber" x="-15%" y="-15%" width="130%" height="130%">
      <feDropShadow dx="0" dy="0" stdDeviation="3.0" flood-color="#fbbf24" flood-opacity="0.95"/>
    </filter>
  </defs>"""


def _render_grid(
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    scale: float,
    minor_m: float = 0.5,
    major_m: float = 1.0,
    invert_y: bool = False,
    axis_x_label: str = "X (m)",
    axis_y_label: str = "Y (m)",
) -> str:
    """Render fine blueprint meter grid and numbered ruler ticks."""
    els: list[str] = []
    vx0, vx1 = x_min * scale, x_max * scale
    if invert_y:
        vy0, vy1 = -y_max * scale, -y_min * scale
    else:
        vy0, vy1 = y_min * scale, y_max * scale

    # Background fill
    els.append(_rect(vx0, vy0, vx1 - vx0, vy1 - vy0, fill="#0b1324"))

    # Vertical grid lines
    start_x = math.ceil(x_min / minor_m) * minor_m
    cur = start_x
    while cur <= x_max + 1e-6:
        sx = cur * scale
        is_major = abs((cur / major_m) - round(cur / major_m)) < 1e-4
        stroke = "#1d3252" if is_major else "#122038"
        sw = 0.9 if is_major else 0.45
        els.append(_line(sx, vy0, sx, vy1, stroke=stroke, stroke_width=sw))
        if is_major and cur >= x_min + 0.05 and cur <= x_max - 0.05:
            els.append(
                _text(
                    sx + 2.5,
                    vy1 - 5,
                    f"{cur:g}m",
                    fill="#4c6a92",
                    font_size=8.5,
                    font_family="ui-monospace, monospace",
                )
            )
        cur += minor_m

    # Horizontal grid lines
    start_y = math.ceil(y_min / minor_m) * minor_m
    cur = start_y
    while cur <= y_max + 1e-6:
        sy = (-cur if invert_y else cur) * scale
        is_major = abs((cur / major_m) - round(cur / major_m)) < 1e-4
        is_zero = abs(cur) < 1e-4
        if is_zero:
            stroke = "#2d4c77"
            sw = 1.0
            dash = "6,4"
        elif is_major:
            stroke = "#1d3252"
            sw = 0.9
            dash = None
        else:
            stroke = "#122038"
            sw = 0.45
            dash = None
        els.append(_line(vx0, sy, vx1, sy, stroke=stroke, stroke_width=sw, stroke_dasharray=dash))
        if is_major and cur >= y_min + 0.05 and cur <= y_max - 0.05:
            els.append(
                _text(
                    vx0 + 5,
                    sy - 3,
                    f"{cur:g}m",
                    fill="#4c6a92",
                    font_size=8.5,
                    font_family="ui-monospace, monospace",
                )
            )
        cur += minor_m

    # Subtle axis labels in corners
    els.append(
        _text(
            vx1 - 8,
            vy0 + 14,
            f"{axis_x_label} / {axis_y_label}",
            fill="#3b577d",
            font_size=8.5,
            text_anchor="end",
            font_family="ui-monospace, monospace",
        )
    )
    return '  <g class="layer-grid">\n    ' + "\n    ".join(els) + "\n  </g>"


def _com_marker(cx: float, cy: float, r: float, label: str, sublabel: str = "") -> list[str]:
    """Standard aerospace yellow/black checkered Center of Mass CAD symbol."""
    els = [
        _circle(cx, cy, r, fill="#facc15", stroke="#0b1220", stroke_width=1.4),
        _path(
            f"M {_f(cx)},{_f(cy)} L {_f(cx)},{_f(cy - r)} A {_f(r)},{_f(r)} 0 0,1 {_f(cx + r)},{_f(cy)} Z",
            fill="#0b1220",
        ),
        _path(
            f"M {_f(cx)},{_f(cy)} L {_f(cx)},{_f(cy + r)} A {_f(r)},{_f(r)} 0 0,1 {_f(cx - r)},{_f(cy)} Z",
            fill="#0b1220",
        ),
        _circle(cx, cy, r, fill="none", stroke="#fef08a", stroke_width=1.2),
        _line(cx - r * 1.6, cy, cx + r * 1.6, cy, stroke="#fde047", stroke_width=0.9),
        _line(cx, cy - r * 1.6, cx, cy + r * 1.6, stroke="#fde047", stroke_width=0.9),
    ]
    if label:
        els.append(
            _text(
                cx,
                cy - r * 2.0,
                label,
                fill="#fde047",
                font_size=9.5,
                font_weight="700",
                text_anchor="middle",
                font_family="ui-monospace, monospace",
            )
        )
    if sublabel:
        els.append(
            _text(
                cx,
                cy - r * 2.0 - 11,
                sublabel,
                fill="#fef08a",
                font_size=8.0,
                text_anchor="middle",
                font_family="ui-monospace, monospace",
            )
        )
    return els


def _dry_com_marker(cx: float, cy: float, r: float, label: str = "") -> list[str]:
    """Ghost dashed ring marker for Dry Center of Mass."""
    els = [
        _circle(
            cx,
            cy,
            r * 1.05,
            fill="rgba(251, 146, 60, 0.16)",
            stroke="#fb923c",
            stroke_width=1.6,
            stroke_dasharray="3,2",
        ),
        _circle(cx, cy, r * 0.35, fill="#fb923c"),
    ]
    if label:
        els.append(
            _text(
                cx,
                cy + r * 2.6,
                label,
                fill="#fdba74",
                font_size=8.5,
                font_weight="600",
                text_anchor="middle",
                font_family="ui-monospace, monospace",
            )
        )
    return els


def _col_marker(cx: float, cy: float, r: float, label: str = "CoL") -> list[str]:
    """Standard KSP/aerospace blue/black Center of Lift CAD symbol."""
    els = [
        _circle(cx, cy, r, fill="#38bdf8", stroke="#0b1220", stroke_width=1.4),
        _path(
            f"M {_f(cx)},{_f(cy)} L {_f(cx + r)},{_f(cy)} A {_f(r)},{_f(r)} 0 0,1 {_f(cx)},{_f(cy + r)} Z",
            fill="#0b1220",
        ),
        _path(
            f"M {_f(cx)},{_f(cy)} L {_f(cx - r)},{_f(cy)} A {_f(r)},{_f(r)} 0 0,1 {_f(cx)},{_f(cy - r)} Z",
            fill="#0b1220",
        ),
        _circle(cx, cy, r, fill="none", stroke="#7dd3fc", stroke_width=1.2),
        # Upward lift arrow indicator
        _line(cx, cy - r, cx, cy - r * 2.3, stroke="#38bdf8", stroke_width=1.5),
        _poly(
            [(cx, cy - r * 2.7), (cx - 3.5, cy - r * 1.9), (cx + 3.5, cy - r * 1.9)],
            fill="#38bdf8",
        ),
        _text(
            cx + r * 1.7,
            cy + 3.5,
            label,
            fill="#7dd3fc",
            font_size=9.5,
            font_weight="700",
            font_family="ui-monospace, monospace",
        ),
    ]
    return els


def _dim_h(
    x1: float,
    x2: float,
    y_dim: float,
    y_ref: float,
    label: str,
    color: str = "#60a5fa",
) -> list[str]:
    """Horizontal CAD dimension line with extension lines and arrowheads."""
    mid = (x1 + x2) * 0.5
    s = 4.5
    els = [
        _line(x1, y_ref, x1, y_dim, stroke=color, stroke_width=0.75, stroke_dasharray="3,2", opacity=0.7),
        _line(x2, y_ref, x2, y_dim, stroke=color, stroke_width=0.75, stroke_dasharray="3,2", opacity=0.7),
        _line(x1, y_dim, x2, y_dim, stroke=color, stroke_width=1.1),
        _poly([(x1, y_dim), (x1 + s * 1.4, y_dim - s * 0.55), (x1 + s * 1.4, y_dim + s * 0.55)], fill=color),
        _poly([(x2, y_dim), (x2 - s * 1.4, y_dim - s * 0.55), (x2 - s * 1.4, y_dim + s * 0.55)], fill=color),
        _rect(mid - len(label) * 3.4 - 4, y_dim - 8, len(label) * 6.8 + 8, 15, rx=3, fill="#0b1324", stroke=color, stroke_width=0.7),
        _text(mid, y_dim + 3.2, label, fill="#bfdbfe", font_size=9.2, font_weight="600", text_anchor="middle", font_family="ui-monospace, monospace"),
    ]
    return els


def _dim_v(
    x_dim: float,
    x_ref: float,
    y1: float,
    y2: float,
    label: str,
    color: str = "#60a5fa",
) -> list[str]:
    """Vertical CAD dimension line with extension lines and arrowheads."""
    top_y, bot_y = min(y1, y2), max(y1, y2)
    mid = (top_y + bot_y) * 0.5
    s = 4.5
    els = [
        _line(x_ref, top_y, x_dim, top_y, stroke=color, stroke_width=0.75, stroke_dasharray="3,2", opacity=0.7),
        _line(x_ref, bot_y, x_dim, bot_y, stroke=color, stroke_width=0.75, stroke_dasharray="3,2", opacity=0.7),
        _line(x_dim, top_y, x_dim, bot_y, stroke=color, stroke_width=1.1),
        _poly([(x_dim, top_y), (x_dim - s * 0.55, top_y + s * 1.4), (x_dim + s * 0.55, top_y + s * 1.4)], fill=color),
        _poly([(x_dim, bot_y), (x_dim - s * 0.55, bot_y - s * 1.4), (x_dim + s * 0.55, bot_y - s * 1.4)], fill=color),
        _rect(x_dim - len(label) * 3.3 - 4, mid - 8, len(label) * 6.6 + 8, 15, rx=3, fill="#0b1324", stroke=color, stroke_width=0.7),
        _text(x_dim, mid + 3.2, label, fill="#bfdbfe", font_size=9.0, font_weight="600", text_anchor="middle", font_family="ui-monospace, monospace"),
    ]
    return els


# ---------------------------------------------------------------------------
# Fuselage Stance Helper (SPH +1 deg nose-up stance)
# ---------------------------------------------------------------------------


def _stance_z(x: float, spec: dict[str, Any]) -> float:
    """Return fuselage centerline height z(x) incorporating slight nose-up runway stance."""
    dims = spec.get("dimensions", {})
    stance_deg = float(dims.get("stance_deg", 0.0))
    z_ref = float(dims.get("fuselage_z_ref_m", 1.38))
    x_ref = float(dims.get("fuselage_x_ref_m", 7.65))
    return z_ref + (x_ref - x) * math.tan(math.radians(stance_deg))


# ---------------------------------------------------------------------------
# SPH Multi-Polygon Shape Renderers
# ---------------------------------------------------------------------------


def _render_custom_svg(part: dict[str, Any], view: str, scale: float, invert_y: bool) -> list[str]:
    """Allow arbitrary polygon/path definitions directly in JSON specs."""
    geom = part.get("geom", {})
    items = geom.get(f"{view}_shapes", [])
    els: list[str] = []
    for shp in items:
        kind = shp.get("type", "polygon")
        style = {k: v for k, v in shp.items() if k not in ("type", "points", "d", "x", "y", "w", "h", "cx", "cy", "r")}
        if kind == "polygon":
            pts = [(p[0] * scale, (-p[1] if invert_y else p[1]) * scale) for p in shp["points"]]
            els.append(_poly(pts, **style))
        elif kind == "rect":
            rx = shp["x"] * scale
            ry = (-shp["y"] - shp["h"]) * scale if invert_y else shp["y"] * scale
            els.append(_rect(rx, ry, shp["w"] * scale, shp["h"] * scale, **style))
        elif kind == "circle":
            cx = shp["cx"] * scale
            cy = (-shp["cy"] if invert_y else shp["cy"]) * scale
            els.append(_circle(cx, cy, shp["r"] * scale, **style))
    return els


def _render_instrument_detail(
    shape: str,
    cx: float,
    cy: float,
    s: float,
    prefix: str,
    show_label: str = "",
) -> list[str]:
    """Render high-detail multi-polygon science/comms instrument centered at (cx, cy)."""
    els: list[str] = []
    if shape == "comm_16s":
        w, h = 0.34 * s, 0.22 * s
        els.append(_rect(cx - w / 2, cy - h / 2, w, h, rx=3, fill=f"url(#{prefix}-titanium)", stroke="#cbd5e1", stroke_width=1.1))
        els.append(_rect(cx - w * 0.40, cy - h * 0.34, w * 0.80, h * 0.68, rx=2, fill="#1e293b", stroke="#64748b", stroke_width=0.8))
        # Whip/blade dipole strip & coax connector
        els.append(_line(cx - w * 0.34, cy, cx + w * 0.36, cy, stroke="#e2e8f0", stroke_width=2.0))
        els.append(_circle(cx - w * 0.24, cy, 0.032 * s, fill="#f59e0b", stroke="#fef3c7", stroke_width=0.8))
        els.append(_rect(cx + w * 0.14, cy - h * 0.18, w * 0.20, h * 0.36, fill="#38bdf8", opacity=0.75))
        # Mounting bolts
        for dx in (-0.42, 0.42):
            for dy in (-0.38, 0.38):
                els.append(_circle(cx + dx * w, cy + dy * h, 1.4, fill="#94a3b8"))

    elif shape == "spectro_vario":
        # Forward-facing atmospheric ram scoop + optical barrel + twin manifold tubes
        els.append(
            _poly(
                [
                    (cx - 0.24 * s, cy - 0.05 * s),
                    (cx - 0.10 * s, cy - 0.11 * s),
                    (cx + 0.22 * s, cy - 0.11 * s),
                    (cx + 0.24 * s, cy - 0.06 * s),
                    (cx + 0.24 * s, cy + 0.06 * s),
                    (cx + 0.22 * s, cy + 0.11 * s),
                    (cx - 0.10 * s, cy + 0.11 * s),
                    (cx - 0.24 * s, cy + 0.05 * s),
                ],
                fill=f"url(#{prefix}-mk2-top)",
                stroke="#e2e8f0",
                stroke_width=1.1,
            )
        )
        # Ram intake mouth (dark oval)
        els.append(_ellipse(cx - 0.22 * s, cy, 0.025 * s, 0.052 * s, fill="#020617", stroke="#38bdf8", stroke_width=1.0))
        # Optical sensor chamber & amber bands
        els.append(_rect(cx - 0.06 * s, cy - 0.08 * s, 0.22 * s, 0.16 * s, rx=2, fill="#1e293b", stroke="#64748b", stroke_width=0.9))
        els.append(_line(cx - 0.02 * s, cy - 0.08 * s, cx - 0.02 * s, cy + 0.08 * s, stroke="#f59e0b", stroke_width=2.0))
        els.append(_line(cx + 0.10 * s, cy - 0.08 * s, cx + 0.10 * s, cy + 0.08 * s, stroke="#38bdf8", stroke_width=1.5))
        els.append(_circle(cx + 0.04 * s, cy, 0.036 * s, fill="#0ea5e9", stroke="#bae6fd", stroke_width=0.8))

    elif shape == "science_jr":
        # SC-9001R Radial Science Jr. — armored materials bay
        w, h = 0.56 * s, 0.44 * s
        els.append(_rect(cx - w / 2, cy - h / 2, w, h, rx=4, fill=f"url(#{prefix}-mk2-top)", stroke="#e2e8f0", stroke_width=1.3))
        # Twin bay doors & recessed specimen window
        els.append(_rect(cx - w * 0.42, cy - h * 0.38, w * 0.84, h * 0.76, rx=2, fill="#1e293b", stroke="#94a3b8", stroke_width=0.9))
        els.append(_rect(cx - w * 0.34, cy - h * 0.28, w * 0.68, h * 0.24, rx=1.5, fill="#334155", stroke="#64748b", stroke_width=0.8))
        els.append(_rect(cx - w * 0.34, cy + h * 0.04, w * 0.68, h * 0.24, rx=1.5, fill="#334155", stroke="#64748b", stroke_width=0.8))
        # Specimen vials & hazard stripe
        for idx, vx in enumerate((-0.22, -0.08, 0.06, 0.20)):
            col = ("#38bdf8", "#a78bfa", "#34d399", "#fbbf24")[idx]
            els.append(_rect(cx + vx * w - 0.03 * w, cy - h * 0.23, 0.08 * w, h * 0.14, rx=1, fill=col, opacity=0.85))
        els.append(_rect(cx - w * 0.42, cy - 2.2, w * 0.84, 4.4, fill="#f59e0b", opacity=0.85))
        els.append(_line(cx - w * 0.42, cy, cx + w * 0.42, cy, stroke="#0f172a", stroke_width=1.4, stroke_dasharray="5,4"))
        # Corner mounting flanges
        for dx in (-0.46, 0.46):
            for dy in (-0.43, 0.43):
                els.append(_circle(cx + dx * w, cy + dy * h, 2.0, fill="#cbd5e1", stroke="#334155", stroke_width=0.7))

    elif shape == "exp_storage":
        # Experiment Storage Unit — octagonal armored hard-drive vault
        r = 0.21 * s
        oct_pts = [
            (cx + r * math.cos(math.radians(a + 22.5)), cy + r * math.sin(math.radians(a + 22.5)))
            for a in range(0, 360, 45)
        ]
        els.append(_poly(oct_pts, fill=f"url(#{prefix}-titanium)", stroke="#e2e8f0", stroke_width=1.3))
        r2 = r * 0.72
        oct_in = [
            (cx + r2 * math.cos(math.radians(a + 22.5)), cy + r2 * math.sin(math.radians(a + 22.5)))
            for a in range(0, 360, 45)
        ]
        els.append(_poly(oct_in, fill="#0f172a", stroke="#fbbf24", stroke_width=1.2))
        els.append(_circle(cx, cy, r * 0.42, fill="#1e293b", stroke="#38bdf8", stroke_width=1.1))
        els.append(_circle(cx, cy, r * 0.16, fill="#22d3ee"))
        # Radial locking lugs
        for a in (0, 90, 180, 270):
            rad = math.radians(a)
            els.append(
                _line(
                    cx + r * 0.45 * math.cos(rad),
                    cy + r * 0.45 * math.sin(rad),
                    cx + r * 0.88 * math.cos(rad),
                    cy + r * 0.88 * math.sin(rad),
                    stroke="#94a3b8",
                    stroke_width=1.6,
                )
            )

    elif shape == "thermometer":
        # 2HOT Thermometer — rectangular chassis + crimson capillary tube
        w, h = 0.28 * s, 0.15 * s
        els.append(_rect(cx - w / 2, cy - h / 2, w, h, rx=3, fill=f"url(#{prefix}-mk2-top)", stroke="#e2e8f0", stroke_width=1.1))
        els.append(_rect(cx - w * 0.40, cy - h * 0.28, w * 0.80, h * 0.56, rx=2, fill="#0f172a", stroke="#475569", stroke_width=0.8))
        # Red mercury bulb + column
        els.append(_circle(cx - w * 0.26, cy, h * 0.22, fill="#ef4444", stroke="#fca5a5", stroke_width=0.7))
        els.append(_line(cx - w * 0.22, cy, cx + w * 0.28, cy, stroke="#f87171", stroke_width=2.4))
        for tx in (-0.10, 0.02, 0.14, 0.26):
            els.append(_line(cx + tx * w, cy - h * 0.24, cx + tx * w, cy - h * 0.08, stroke="#cbd5e1", stroke_width=0.8))

    elif shape == "barometer":
        # PresMat Barometer — precision circular dial gauge
        r = 0.125 * s
        els.append(_circle(cx, cy, r, fill=f"url(#{prefix}-titanium)", stroke="#e2e8f0", stroke_width=1.2))
        els.append(_circle(cx, cy, r * 0.78, fill="#e2e8f0", stroke="#334155", stroke_width=1.0))
        # Tick marks around dial
        for deg in range(-135, 136, 45):
            rad = math.radians(deg - 90)
            els.append(
                _line(
                    cx + r * 0.52 * math.cos(rad),
                    cy + r * 0.52 * math.sin(rad),
                    cx + r * 0.74 * math.cos(rad),
                    cy + r * 0.74 * math.sin(rad),
                    stroke="#0f172a",
                    stroke_width=1.0,
                )
            )
        # Needle & center pin
        els.append(_line(cx, cy, cx + r * 0.52, cy - r * 0.34, stroke="#dc2626", stroke_width=1.8))
        els.append(_circle(cx, cy, r * 0.16, fill="#0f172a"))

    elif shape == "seismic":
        # Double-C Seismic Accelerometer — dual copper-coil cylinders on baseplate
        w, h = 0.28 * s, 0.20 * s
        els.append(_rect(cx - w / 2, cy - h / 2, w, h, rx=2, fill="#1e293b", stroke="#94a3b8", stroke_width=1.1))
        for dy in (-0.23, 0.23):
            els.append(_rect(cx - w * 0.38, cy + dy * h - h * 0.15, w * 0.76, h * 0.30, rx=3, fill=f"url(#{prefix}-gold)", stroke="#fef3c7", stroke_width=0.8))
            els.append(_line(cx - w * 0.12, cy + dy * h - h * 0.15, cx - w * 0.12, cy + dy * h + h * 0.15, stroke="#78350f", stroke_width=1.1))
            els.append(_line(cx + w * 0.12, cy + dy * h - h * 0.15, cx + w * 0.12, cy + dy * h + h * 0.15, stroke="#78350f", stroke_width=1.1))
        els.append(_circle(cx, cy, 2.2, fill="#38bdf8"))

    elif shape == "gravmax":
        # GRAVMAX Negative Gravioli Detector — collector rings + glowing cyan core
        w, h = 0.26 * s, 0.22 * s
        els.append(_rect(cx - w / 2, cy - h / 2, w, h, rx=3, fill=f"url(#{prefix}-titanium)", stroke="#cbd5e1", stroke_width=1.1))
        els.append(_circle(cx, cy, 0.085 * s, fill="none", stroke="#38bdf8", stroke_width=1.6))
        els.append(_ellipse(cx, cy, 0.105 * s, 0.045 * s, fill="none", stroke="#7dd3fc", stroke_width=1.0))
        els.append(_ellipse(cx, cy, 0.045 * s, 0.105 * s, fill="none", stroke="#7dd3fc", stroke_width=1.0))
        els.append(_circle(cx, cy, 0.042 * s, fill=f"url(#{prefix}-quantum)", stroke="#e0f2fe", stroke_width=0.8))

    if show_label:
        els.append(
            _text(
                cx,
                cy + 0.19 * s + (0.08 * s if shape in ("science_jr", "exp_storage") else 0.0),
                show_label,
                fill="#cbd5e1",
                font_size=8.6,
                font_weight="600",
                text_anchor="middle",
                font_family="ui-monospace, monospace",
            )
        )
    return els


def _render_sph_part_top(part: dict[str, Any], scale: float, prefix: str) -> list[str]:
    """Render a single SPH part in TOP PLANFORM view (x right, y down)."""
    shape = part.get("shape", "custom_svg")
    g = part.get("geom", {})
    s = scale
    els: list[str] = []

    if shape == "shock_cone":
        x0, x1 = g["x0"] * s, g["x1"] * s
        rb = g.get("r_base", 0.625) * s
        x_lip = (g["x0"] + 0.42) * s
        r_lip = rb * 0.72
        # Outer tapered cowl
        els.append(_poly([(x_lip, -r_lip), (x1, -rb), (x1, rb), (x_lip, r_lip)], fill=f"url(#{prefix}-mk2-top)", stroke="#cbd5e1", stroke_width=1.2))
        # Dark intake throat behind spike
        els.append(_poly([(x_lip, -r_lip * 0.85), (x_lip + 0.18 * s, -r_lip * 0.60), (x_lip + 0.18 * s, r_lip * 0.60), (x_lip, r_lip * 0.85)], fill="#090f1d", stroke="#334155", stroke_width=0.8))
        # Protruding metallic shock spike cone
        els.append(_poly([(x0, 0), (x_lip + 0.14 * s, -r_lip * 0.56), (x_lip + 0.14 * s, r_lip * 0.56)], fill=f"url(#{prefix}-titanium)", stroke="#e2e8f0", stroke_width=1.1))
        # Tip specular & cowl seam lines
        els.append(_line(x0 + 0.05 * s, 0, x_lip + 0.14 * s, 0, stroke="#f8fafc", stroke_width=0.9, opacity=0.75))
        els.append(_line(x_lip, -r_lip, x_lip, r_lip, stroke="#f8fafc", stroke_width=1.4))
        els.append(_line(x1 - 0.16 * s, -rb * 0.96, x1 - 0.16 * s, rb * 0.96, stroke="#475569", stroke_width=0.9))
        els.append(_line(x_lip + 0.35 * s, -rb * 0.50, x1, -rb * 0.55, stroke="#64748b", stroke_width=0.7, opacity=0.7))
        els.append(_line(x_lip + 0.35 * s, rb * 0.50, x1, rb * 0.55, stroke="#64748b", stroke_width=0.7, opacity=0.7))

    elif shape == "mk2_adapter":
        x0, x1 = g["x0"] * s, g["x1"] * s
        r0 = g.get("r_front", 0.625) * s
        r1 = g.get("r_rear", 1.25) * s
        c0, c1 = r0 * 0.52, r1 * 0.52
        # Main lofted Mk2 chined hull
        els.append(_poly([(x0, -r0), (x1, -r1), (x1, r1), (x0, r0)], fill=f"url(#{prefix}-mk2-top)", stroke="#cbd5e1", stroke_width=1.2))
        # Central dorsal fairing spine
        els.append(_poly([(x0, -c0), (x1, -c1), (x1, c1), (x0, c0)], fill=f"url(#{prefix}-tank-top)", stroke="#94a3b8", stroke_width=0.85, opacity=0.85))
        # Chine highlight lines & mid bulkhead seam
        xm = (x0 + x1) * 0.5
        rm = (r0 + r1) * 0.5
        els.append(_line(xm, -rm, xm, rm, stroke="#475569", stroke_width=0.8, stroke_dasharray="4,3"))
        els.append(_line(x0, -r0 * 0.85, x1, -r1 * 0.85, stroke="#e2e8f0", stroke_width=0.7, opacity=0.6))
        els.append(_line(x0, r0 * 0.85, x1, r1 * 0.85, stroke="#64748b", stroke_width=0.7, opacity=0.6))
        # Fuel stencil stripe if fueled
        if float(part.get("fuel_mass_t", 0.0)) > 0:
            els.append(_line(xm - 0.14 * s, -c1 * 0.72, xm - 0.14 * s, c1 * 0.72, stroke="#f59e0b", stroke_width=2.0, opacity=0.75))

    elif shape == "mk2_drone_core":
        x0, x1 = g["x0"] * s, g["x1"] * s
        r = g.get("half_w", 1.25) * s
        xm = (x0 + x1) * 0.5
        els.append(_rect(x0, -r, x1 - x0, 2 * r, fill=f"url(#{prefix}-titanium)", stroke="#e2e8f0", stroke_width=1.3))
        els.append(_rect(x0 + 2, -r * 0.54, (x1 - x0) - 4, r * 1.08, fill="#1e293b", stroke="#64748b", stroke_width=0.9))
        # Gold telemetry sensor band + root-part emerald LED
        els.append(_rect(xm - 0.08 * s, -0.32 * s, 0.16 * s, 0.64 * s, rx=2, fill=f"url(#{prefix}-gold)", stroke="#fef3c7", stroke_width=0.8))
        els.append(_circle(xm, 0, 0.08 * s, fill="#0f172a", stroke="#38bdf8", stroke_width=1.1))
        els.append(_circle(xm, 0, 0.035 * s, fill="#22d3ee"))
        # Avionics cooling vents
        for dy in (-0.82, 0.82):
            els.append(_rect(x0 + 0.06 * s, dy * s - 0.14 * s, (x1 - x0) - 0.12 * s, 0.28 * s, fill="#0f172a", stroke="#475569", stroke_width=0.7))

    elif shape == "mk2_cargo_bay":
        x0, x1 = g["x0"] * s, g["x1"] * s
        r = g.get("half_w", 1.25) * s
        w = x1 - x0
        # Structural outer chine frame (always opaque)
        els.append(_rect(x0, -r, w, 2 * r, fill=f"url(#{prefix}-mk2-top)", stroke="#cbd5e1", stroke_width=1.2))
        # Recessed bay deck visible underneath when cargo-doors fade in X-Ray mode
        els.append(_rect(x0 + 0.09 * s, -r * 0.72, w - 0.18 * s, r * 1.44, fill=f"url(#{prefix}-bay-deck)", stroke="#38bdf8", stroke_width=0.9, opacity=0.95))
        # Internal floor frames
        for frac in (0.25, 0.50, 0.75):
            fx = x0 + w * frac
            els.append(_line(fx, -r * 0.72, fx, r * 0.72, stroke="#253d63", stroke_width=1.0))
        # Clamshell doors group (fades in X-Ray mode)
        door_els = [
            _rect(x0 + 0.06 * s, -r * 0.72, w - 0.12 * s, r * 0.70, fill=f"url(#{prefix}-mk2-top)", stroke="#64748b", stroke_width=1.0),
            _rect(x0 + 0.06 * s, r * 0.02, w - 0.12 * s, r * 0.70, fill=f"url(#{prefix}-mk2-top)", stroke="#64748b", stroke_width=1.0),
            _line(x0 + 0.06 * s, 0, x1 - 0.06 * s, 0, stroke="#0f172a", stroke_width=1.6),
            _line(x0 + 0.06 * s, -r * 0.72, x1 - 0.06 * s, -r * 0.72, stroke="#1e293b", stroke_width=1.5),
            _line(x0 + 0.06 * s, r * 0.72, x1 - 0.06 * s, r * 0.72, stroke="#1e293b", stroke_width=1.5),
        ]
        # Piano hinge knuckles
        for frac in (0.18, 0.40, 0.62, 0.84):
            hx = x0 + w * frac
            door_els.append(_rect(hx - 2.5, -r * 0.75, 5, 4.5, fill="#475569"))
            door_els.append(_rect(hx - 2.5, r * 0.75 - 4.5, 5, 4.5, fill="#475569"))
        els.append('<g class="cargo-door-panels">' + "".join(door_els) + "</g>")

    elif shape == "mk2_fuselage":
        x0, x1 = g["x0"] * s, g["x1"] * s
        r = g.get("half_w", 1.25) * s
        w = x1 - x0
        els.append(_rect(x0, -r, w, 2 * r, fill=f"url(#{prefix}-tank-top)", stroke="#cbd5e1", stroke_width=1.2))
        els.append(_rect(x0, -r * 0.56, w, r * 1.12, fill=f"url(#{prefix}-mk2-top)", stroke="#94a3b8", stroke_width=0.85, opacity=0.88))
        # LiquidFuel yellow identification bands & stringer panel seams
        els.append(_rect(x0 + 0.16 * s, -r * 0.54, 0.10 * s, r * 1.08, fill="#f59e0b", opacity=0.8))
        els.append(_rect(x1 - 0.26 * s, -r * 0.54, 0.10 * s, r * 1.08, fill="#f59e0b", opacity=0.8))
        els.append(_line(x0 + w * 0.5, -r, x0 + w * 0.5, r, stroke="#475569", stroke_width=0.9, stroke_dasharray="4,3"))
        els.append(_circle(x0 + w * 0.5, -r * 0.25, 0.07 * s, fill="#334155", stroke="#e2e8f0", stroke_width=0.8))

    elif shape == "wheesley_engine":
        x0, x1 = g["x0"] * s, g["x1"] * s
        r = g.get("r_cowl", 0.625) * s
        r_noz = g.get("r_nozzle", 0.48) * s
        x_rev = x0 + (x1 - x0) * 0.56
        x_noz = x0 + (x1 - x0) * 0.84
        # Forward fan nacelle cowling
        els.append(_rect(x0, -r, x_rev - x0, 2 * r, fill=f"url(#{prefix}-mk2-top)", stroke="#cbd5e1", stroke_width=1.2))
        # Thrust reverser translating sleeve
        els.append(_poly([(x_rev, -r), (x_noz, -r * 0.88), (x_noz, r * 0.88), (x_rev, r)], fill=f"url(#{prefix}-titanium)", stroke="#94a3b8", stroke_width=1.1))
        # Hot-section titanium nozzle + center exhaust plug
        els.append(_poly([(x_noz, -r * 0.84), (x1 - 0.14 * s, -r_noz), (x1 - 0.14 * s, r_noz), (x_noz, r * 0.84)], fill="#334155", stroke="#94a3b8", stroke_width=1.1))
        els.append(_poly([(x1 - 0.14 * s, -r_noz * 0.55), (x1 + 0.08 * s, 0), (x1 - 0.14 * s, r_noz * 0.55)], fill=f"url(#{prefix}-titanium)", stroke="#cbd5e1", stroke_width=0.9))
        # Reverser seam & louvers
        els.append(_line(x_rev, -r, x_rev, r, stroke="#0f172a", stroke_width=1.8))
        for ly in (-0.36, -0.14, 0.14, 0.36):
            els.append(_line(x_rev + 0.08 * s, ly * s, x_noz - 0.06 * s, ly * s * 0.9, stroke="#0f172a", stroke_width=1.2))

    elif shape == "swept_wing":
        # Mirrored port (-y) and starboard (+y) swept wings with internal spars & ribs
        x_le_r, x_te_r = g["x_le_root"] * s, g["x_te_root"] * s
        x_le_t, x_te_t = g["x_le_tip"] * s, g["x_te_tip"] * s
        y_r, y_t = g["y_root"] * s, g["y_tip"] * s
        sides = (-1, 1) if g.get("mirror", True) else (1,)
        for sign in sides:
            yr, yt = sign * y_r, sign * y_t
            # Main wing skin polygon
            els.append(
                _poly(
                    [(x_le_r, yr), (x_le_t, yt), (x_te_t, yt), (x_te_r, yr)],
                    fill=f"url(#{prefix}-wing)",
                    stroke="#dbeafe",
                    stroke_width=1.25,
                )
            )
            # Leading-edge anti-ice / metallic strip
            le_off = 0.24 * s
            els.append(
                _poly(
                    [(x_le_r, yr), (x_le_t, yt), (x_le_t + le_off * 0.85, yt), (x_le_r + le_off, yr)],
                    fill="#e2e8f0",
                    opacity=0.35,
                    stroke="#f8fafc",
                    stroke_width=0.6,
                )
            )
            # Internal front & rear structural wing spars
            for frac in (0.28, 0.68):
                sx_r = x_le_r + (x_te_r - x_le_r) * frac
                sx_t = x_le_t + (x_te_t - x_le_t) * frac
                els.append(_line(sx_r, yr, sx_t, yt, stroke="#1e3a5f", stroke_width=1.0, stroke_dasharray="5,3", opacity=0.8))
            # 6 internal airfoil ribs across span
            for i in range(1, 7):
                t = i / 7.0
                ry = yr + (yt - yr) * t
                rx0 = x_le_r + (x_le_t - x_le_r) * t
                rx1 = x_te_r + (x_te_t - x_te_r) * t
                els.append(_line(rx0, ry, rx1, ry, stroke="#334155", stroke_width=0.7, opacity=0.65))
            # Wingtip fairing cap & nav strobe
            els.append(_line(x_le_t, yt, x_te_t, yt, stroke="#f8fafc", stroke_width=2.0))
            strobe = "#ef4444" if sign < 0 else "#22c55e"
            els.append(_circle(x_le_t + 0.14 * s, yt, 2.3, fill=strobe))

    elif shape == "elevon":
        x_le_r, x_te_r = g["x_le_root"] * s, g["x_te_root"] * s
        x_le_t, x_te_t = g["x_le_tip"] * s, g["x_te_tip"] * s
        y_r, y_t = g["y_root"] * s, g["y_tip"] * s
        sides = (-1, 1) if g.get("mirror", True) else (1,)
        for sign in sides:
            yr, yt = sign * y_r, sign * y_t
            els.append(
                _poly(
                    [(x_le_r, yr), (x_le_t, yt), (x_te_t, yt), (x_te_r, yr)],
                    fill=f"url(#{prefix}-control)",
                    stroke="#e2e8f0",
                    stroke_width=1.15,
                    class_="ctrl-surface",
                )
            )
            # Hinge line & 3 actuator fairings
            els.append(_line(x_le_r, yr, x_le_t, yt, stroke="#0f172a", stroke_width=1.5))
            for t in (0.20, 0.50, 0.80):
                ay = yr + (yt - yr) * t
                ax0 = x_le_r + (x_le_t - x_le_r) * t
                ax1 = x_te_r + (x_te_t - x_te_r) * t
                els.append(_line(ax0 - 0.08 * s, ay, ax0 + (ax1 - ax0) * 0.55, ay, stroke="#1e293b", stroke_width=2.2))

    elif shape == "tail_fin":
        orient = g.get("orientation", "horizontal")
        if orient == "horizontal":
            x_le_r, x_te_r = g["x_le_root"] * s, g["x_te_root"] * s
            x_le_t, x_te_t = g["x_le_tip"] * s, g["x_te_tip"] * s
            y_r, y_t = g["y_root"] * s, g["y_tip"] * s
            for sign in (-1, 1):
                yr, yt = sign * y_r, sign * y_t
                els.append(
                    _poly(
                        [(x_le_r, yr), (x_le_t, yt), (x_te_t, yt), (x_te_r, yr)],
                        fill=f"url(#{prefix}-control)",
                        stroke="#e2e8f0",
                        stroke_width=1.2,
                        class_="ctrl-surface",
                    )
                )
                # Leading edge highlight & rib lines
                els.append(_line(x_le_r, yr, x_le_t, yt, stroke="#f8fafc", stroke_width=1.6))
                for t in (0.33, 0.66):
                    ry = yr + (yt - yr) * t
                    rx0 = x_le_r + (x_le_t - x_le_r) * t
                    rx1 = x_te_r + (x_te_t - x_te_r) * t
                    els.append(_line(rx0, ry, rx1, ry, stroke="#334155", stroke_width=0.75, opacity=0.7))
        else:
            # Vertical fin seen edge-on along dorsal centerline
            x0, x1 = g["x_le_root"] * s, g["x_te_root"] * s
            t = 0.09 * s
            els.append(
                _poly(
                    [(x0, 0), (x0 + 0.30 * s, -t), (x1, -t * 0.45), (x1, t * 0.45), (x0 + 0.30 * s, t)],
                    fill=f"url(#{prefix}-control)",
                    stroke="#f8fafc",
                    stroke_width=1.2,
                    class_="ctrl-surface",
                )
            )

    elif shape == "airbrake":
        x0, x1 = g["x0"] * s, g["x1"] * s
        y_off = g.get("y_offset", 0.62) * s
        hw = g.get("half_w", 0.24) * s
        for sign in (-1, 1):
            yc = sign * y_off
            els.append(
                _poly(
                    [(x0, yc - hw * 0.72), (x1, yc - hw), (x1, yc + hw), (x0, yc + hw * 0.72)],
                    fill="#334155",
                    stroke="#fb7185",
                    stroke_width=1.2,
                    class_="ctrl-surface",
                )
            )
            # Brake panel ribs & hinge
            els.append(_line(x0, yc - hw * 0.72, x0, yc + hw * 0.72, stroke="#f8fafc", stroke_width=1.8))
            for frac in (0.30, 0.58, 0.84):
                rx = x0 + (x1 - x0) * frac
                els.append(_line(rx, yc - hw * 0.75, rx, yc + hw * 0.75, stroke="#64748b", stroke_width=0.9))

    elif shape == "landing_gear":
        # Ghosted undercarriage tire footprint in Top planform
        gx = g["x_wheel"] * s
        role = g.get("gear_role", "main")
        y_list = [0.0] if role == "nose" else [-g.get("y_track", 1.75) * s, g.get("y_track", 1.75) * s]
        tw, tl = 0.14 * s, 0.42 * s
        for gy in y_list:
            els.append(_rect(gx - tl * 0.6, gy - tw * 0.8, tl * 1.2, tw * 1.6, rx=3, fill="rgba(15,23,42,0.45)", stroke="#64748b", stroke_width=0.9, stroke_dasharray="3,2"))
            els.append(_rect(gx - tl / 2, gy - tw / 2, tl, tw, rx=3, fill="#1e293b", stroke="#94a3b8", stroke_width=1.0))

    elif shape == "solar_panel":
        x0, x1 = g["x0"] * s, g["x1"] * s
        y_off = g.get("y_offset", 0.96) * s
        hw = g.get("half_w", 0.16) * s
        for sign in (-1, 1):
            yc = sign * y_off
            els.append(_rect(x0, yc - hw, x1 - x0, 2 * hw, rx=1.5, fill=f"url(#{prefix}-solar)", stroke="#93c5fd", stroke_width=1.0))
            # Silicon cell grid lines
            for i in range(1, 5):
                cx = x0 + (x1 - x0) * i / 5.0
                els.append(_line(cx, yc - hw, cx, yc + hw, stroke="#bfdbfe", stroke_width=0.55, opacity=0.75))
            els.append(_line(x0, yc, x1, yc, stroke="#bfdbfe", stroke_width=0.6, opacity=0.75))

    elif shape in ("comm_16s", "spectro_vario", "science_jr", "exp_storage", "thermometer", "barometer", "seismic", "gravmax"):
        # Render inside the cargo bay (revealed when Cargo X-Ray is enabled!)
        cx = g["x"] * s
        cy = g["y"] * s
        els.extend(_render_instrument_detail(shape, cx, cy, s * 0.85, prefix))

    else:
        els.extend(_render_custom_svg(part, "top", scale, invert_y=False))

    return els


def _render_sph_part_side(
    part: dict[str, Any],
    spec: dict[str, Any],
    scale: float,
    prefix: str,
) -> list[str]:
    """Render a single SPH part in SIDE PROFILE view (x right, -z up, z=0 runway)."""
    shape = part.get("shape", "custom_svg")
    g = part.get("geom", {})
    s = scale
    els: list[str] = []

    def sy(x_m: float, dz_m: float = 0.0) -> float:
        return -(_stance_z(x_m, spec) + dz_m) * s

    if shape == "shock_cone":
        x0, x1 = g["x0"] * s, g["x1"] * s
        rb = g.get("r_base", 0.625)
        x_lip_m = g["x0"] + 0.42
        x_lip = x_lip_m * s
        r_lip = rb * 0.72
        els.append(
            _poly(
                [(x_lip, sy(x_lip_m, r_lip)), (x1, sy(g["x1"], rb)), (x1, sy(g["x1"], -rb)), (x_lip, sy(x_lip_m, -r_lip))],
                fill=f"url(#{prefix}-mk2-side)",
                stroke="#cbd5e1",
                stroke_width=1.2,
            )
        )
        els.append(
            _poly(
                [(x_lip, sy(x_lip_m, r_lip * 0.82)), (x_lip + 0.16 * s, sy(x_lip_m + 0.16, r_lip * 0.55)), (x_lip + 0.16 * s, sy(x_lip_m + 0.16, -r_lip * 0.55)), (x_lip, sy(x_lip_m, -r_lip * 0.82))],
                fill="#090f1d",
            )
        )
        els.append(
            _poly(
                [(x0, sy(g["x0"], 0)), (x_lip + 0.14 * s, sy(x_lip_m + 0.14, r_lip * 0.52)), (x_lip + 0.14 * s, sy(x_lip_m + 0.14, -r_lip * 0.52))],
                fill=f"url(#{prefix}-titanium)",
                stroke="#e2e8f0",
                stroke_width=1.1,
            )
        )
        els.append(_line(x_lip, sy(x_lip_m, r_lip), x_lip, sy(x_lip_m, -r_lip), stroke="#f8fafc", stroke_width=1.4))

    elif shape == "mk2_adapter":
        x0_m, x1_m = g["x0"], g["x1"]
        x0, x1 = x0_m * s, x1_m * s
        h0 = g.get("h_front", 0.625)
        h1 = g.get("h_rear", 0.75)
        els.append(
            _poly(
                [(x0, sy(x0_m, h0)), (x1, sy(x1_m, h1)), (x1, sy(x1_m, -h1)), (x0, sy(x0_m, -h0))],
                fill=f"url(#{prefix}-mk2-side)",
                stroke="#cbd5e1",
                stroke_width=1.2,
            )
        )
        # Chine ridge horizontal highlight
        els.append(_line(x0, sy(x0_m, -0.08), x1, sy(x1_m, -0.10), stroke="#e2e8f0", stroke_width=1.0, opacity=0.75))
        xm_m = (x0_m + x1_m) * 0.5
        hm = (h0 + h1) * 0.5
        els.append(_line(xm_m * s, sy(xm_m, hm), xm_m * s, sy(xm_m, -hm), stroke="#475569", stroke_width=0.8, stroke_dasharray="4,3"))

    elif shape == "mk2_drone_core":
        x0_m, x1_m = g["x0"], g["x1"]
        x0, x1 = x0_m * s, x1_m * s
        h = g.get("half_h", 0.75)
        els.append(
            _poly(
                [(x0, sy(x0_m, h)), (x1, sy(x1_m, h)), (x1, sy(x1_m, -h)), (x0, sy(x0_m, -h))],
                fill=f"url(#{prefix}-titanium)",
                stroke="#e2e8f0",
                stroke_width=1.3,
            )
        )
        xm_m = (x0_m + x1_m) * 0.5
        els.append(_rect(xm_m * s - 0.08 * s, sy(xm_m, 0.36), 0.16 * s, 0.42 * s, rx=1.5, fill=f"url(#{prefix}-gold)", stroke="#fef3c7", stroke_width=0.8))
        els.append(_circle(xm_m * s, sy(xm_m, 0.14), 0.06 * s, fill="#22d3ee"))

    elif shape == "mk2_cargo_bay":
        x0_m, x1_m = g["x0"], g["x1"]
        x0, x1 = x0_m * s, x1_m * s
        h = g.get("half_h", 0.75)
        # Interior dark bay (visible when X-Ray fades side panel)
        els.append(
            _poly(
                [(x0, sy(x0_m, h)), (x1, sy(x1_m, h)), (x1, sy(x1_m, -h)), (x0, sy(x0_m, -h))],
                fill=f"url(#{prefix}-bay-deck)",
                stroke="#38bdf8",
                stroke_width=1.0,
            )
        )
        # Floor deck line inside bay
        els.append(_line(x0 + 4, sy(x0_m, -0.30), x1 - 4, sy(x1_m, -0.30), stroke="#475569", stroke_width=1.5))
        # Outer hull skin & upper clamshell door seam (fades in X-Ray)
        door_els = [
            _poly(
                [(x0, sy(x0_m, h)), (x1, sy(x1_m, h)), (x1, sy(x1_m, -h)), (x0, sy(x0_m, -h))],
                fill=f"url(#{prefix}-mk2-side)",
                stroke="#cbd5e1",
                stroke_width=1.2,
            ),
            _line(x0 + 3, sy(x0_m, 0.32), x1 - 3, sy(x1_m, 0.32), stroke="#0f172a", stroke_width=1.4),
            _line(x0, sy(x0_m, -0.10), x1, sy(x1_m, -0.10), stroke="#e2e8f0", stroke_width=1.0, opacity=0.75),
        ]
        els.append('<g class="cargo-door-panels">' + "".join(door_els) + "</g>")

    elif shape == "mk2_fuselage":
        x0_m, x1_m = g["x0"], g["x1"]
        x0, x1 = x0_m * s, x1_m * s
        h = g.get("half_h", 0.75)
        els.append(
            _poly(
                [(x0, sy(x0_m, h)), (x1, sy(x1_m, h)), (x1, sy(x1_m, -h)), (x0, sy(x0_m, -h))],
                fill=f"url(#{prefix}-mk2-side)",
                stroke="#cbd5e1",
                stroke_width=1.2,
            )
        )
        els.append(_line(x0, sy(x0_m, -0.10), x1, sy(x1_m, -0.10), stroke="#e2e8f0", stroke_width=1.0, opacity=0.75))
        els.append(_line((x0_m + 0.22) * s, sy(x0_m + 0.22, h * 0.85), (x0_m + 0.22) * s, sy(x0_m + 0.22, -0.10), stroke="#f59e0b", stroke_width=2.5, opacity=0.85))
        els.append(_line((x1_m - 0.22) * s, sy(x1_m - 0.22, h * 0.85), (x1_m - 0.22) * s, sy(x1_m - 0.22, -0.10), stroke="#f59e0b", stroke_width=2.5, opacity=0.85))

    elif shape == "wheesley_engine":
        x0_m, x1_m = g["x0"], g["x1"]
        x0, x1 = x0_m * s, x1_m * s
        r = g.get("r_cowl", 0.625)
        r_noz = g.get("r_nozzle", 0.48)
        xr_m = x0_m + (x1_m - x0_m) * 0.56
        xn_m = x0_m + (x1_m - x0_m) * 0.84
        els.append(_poly([(x0, sy(x0_m, r)), (xr_m * s, sy(xr_m, r)), (xr_m * s, sy(xr_m, -r)), (x0, sy(x0_m, -r))], fill=f"url(#{prefix}-mk2-side)", stroke="#cbd5e1", stroke_width=1.2))
        els.append(_poly([(xr_m * s, sy(xr_m, r)), (xn_m * s, sy(xn_m, r * 0.88)), (xn_m * s, sy(xn_m, -r * 0.88)), (xr_m * s, sy(xr_m, -r))], fill=f"url(#{prefix}-titanium)", stroke="#94a3b8", stroke_width=1.1))
        els.append(_poly([(xn_m * s, sy(xn_m, r * 0.84)), ((x1_m - 0.14) * s, sy(x1_m - 0.14, r_noz)), ((x1_m - 0.14) * s, sy(x1_m - 0.14, -r_noz)), (xn_m * s, sy(xn_m, -r * 0.84))], fill="#334155", stroke="#94a3b8", stroke_width=1.1))
        els.append(_poly([((x1_m - 0.14) * s, sy(x1_m - 0.14, r_noz * 0.55)), ((x1_m + 0.08) * s, sy(x1_m + 0.08, 0)), ((x1_m - 0.14) * s, sy(x1_m - 0.14, -r_noz * 0.55))], fill=f"url(#{prefix}-titanium)", stroke="#cbd5e1", stroke_width=0.9))
        els.append(_line(xr_m * s, sy(xr_m, r), xr_m * s, sy(xr_m, -r), stroke="#0f172a", stroke_width=1.8))

    elif shape == "swept_wing":
        x0_m, x1_m = g["x_le_root"], g["x_te_root"]
        xm_m = x0_m + (x1_m - x0_m) * 0.30
        els.append(
            _poly(
                [(x0_m * s, sy(x0_m, -0.06)), (xm_m * s, sy(xm_m, 0.09)), (x1_m * s, sy(x1_m, -0.08)), (xm_m * s, sy(xm_m, -0.15))],
                fill=f"url(#{prefix}-wing)",
                stroke="#f8fafc",
                stroke_width=1.2,
            )
        )

    elif shape == "elevon":
        x0_m, x1_m = g["x_le_root"], g["x_te_root"]
        els.append(
            _poly(
                [(x0_m * s, sy(x0_m, -0.04)), (x1_m * s, sy(x1_m, -0.09)), (x0_m * s, sy(x0_m, -0.14))],
                fill=f"url(#{prefix}-control)",
                stroke="#e2e8f0",
                stroke_width=1.0,
                class_="ctrl-surface",
            )
        )

    elif shape == "tail_fin":
        orient = g.get("orientation", "horizontal")
        if orient == "vertical":
            x_le_r, x_te_r = g["x_le_root"], g["x_te_root"]
            x_le_t, x_te_t = g["x_le_tip"], g["x_te_tip"]
            z_r = g.get("dz_root", 0.68)
            z_t = g.get("dz_tip", 2.25)
            els.append(
                _poly(
                    [(x_le_r * s, sy(x_le_r, z_r)), (x_le_t * s, sy(x_le_t, z_t)), (x_te_t * s, sy(x_te_t, z_t)), (x_te_r * s, sy(x_te_r, z_r))],
                    fill=f"url(#{prefix}-control)",
                    stroke="#e2e8f0",
                    stroke_width=1.25,
                    class_="ctrl-surface",
                )
            )
            # Leading-edge sweep highlight + rudder hinge line + internal ribs
            els.append(_line(x_le_r * s, sy(x_le_r, z_r), x_le_t * s, sy(x_le_t, z_t), stroke="#f8fafc", stroke_width=1.8))
            xh_r = x_le_r + (x_te_r - x_le_r) * 0.62
            xh_t = x_le_t + (x_te_t - x_le_t) * 0.62
            els.append(_line(xh_r * s, sy(xh_r, z_r), xh_t * s, sy(xh_t, z_t), stroke="#1e293b", stroke_width=1.2, stroke_dasharray="4,2"))
            for t in (0.25, 0.50, 0.75):
                rx0 = x_le_r + (x_le_t - x_le_r) * t
                rx1 = x_te_r + (x_te_t - x_te_r) * t
                rz = z_r + (z_t - z_r) * t
                els.append(_line(rx0 * s, sy(rx0, rz), rx1 * s, sy(rx1, rz), stroke="#334155", stroke_width=0.75, opacity=0.7))
            # Tail strobe light
            els.append(_circle(x_te_t * s - 2, sy(x_te_t, z_t) + 3, 2.5, fill="#f8fafc", stroke="#38bdf8", stroke_width=0.8))
        else:
            x0_m, x1_m = g["x_le_root"], g["x_te_root"]
            els.append(
                _poly(
                    [(x0_m * s, sy(x0_m, 0.02)), ((x0_m + 0.35) * s, sy(x0_m + 0.35, 0.09)), (x1_m * s, sy(x1_m, 0.0)), ((x0_m + 0.35) * s, sy(x0_m + 0.35, -0.08))],
                    fill=f"url(#{prefix}-control)",
                    stroke="#e2e8f0",
                    stroke_width=1.0,
                    class_="ctrl-surface",
                )
            )

    elif shape == "airbrake":
        x0_m, x1_m = g["x0"], g["x1"]
        z_m = g.get("dz", 0.66)
        # Stowed panel on dorsal shoulder
        els.append(_line(x0_m * s, sy(x0_m, z_m), x1_m * s, sy(x1_m, z_m), stroke="#fb7185", stroke_width=3.2, class_="ctrl-surface"))
        # Dashed deployed brake angle (58 deg up) + hydraulic actuator rod
        L = x1_m - x0_m
        ang = math.radians(56.0)
        x_tip = x0_m + L * math.cos(ang)
        z_tip = z_m + L * math.sin(ang)
        els.append(
            _poly(
                [(x0_m * s, sy(x0_m, z_m)), (x_tip * s, sy(x_tip, z_tip)), ((x_tip + 0.08) * s, sy(x_tip + 0.08, z_tip - 0.06)), ((x0_m + 0.08) * s, sy(x0_m + 0.08, z_m))],
                fill="rgba(251, 113, 133, 0.25)",
                stroke="#fb7185",
                stroke_width=1.2,
                stroke_dasharray="4,2",
                class_="ctrl-surface",
            )
        )
        # Hydraulic strut
        xm = x0_m + L * 0.55 * math.cos(ang)
        zm = z_m + L * 0.55 * math.sin(ang)
        els.append(_line((x0_m + L * 0.65) * s, sy(x0_m + L * 0.65, z_m), xm * s, sy(xm, zm), stroke="#94a3b8", stroke_width=1.3, stroke_dasharray="3,2"))

    elif shape == "landing_gear":
        # Full LY-10 Small Landing Gear: wheel-well pod, oleo strut, scissor links, tire on z=0
        xw = g["x_wheel"]
        r_tire = g.get("tire_r", 0.22)
        z_attach = _stance_z(xw, spec) - g.get("attach_dz", 0.66)
        cx = xw * s
        y_top = -z_attach * s
        y_axle = -r_tire * s
        # Wheel-well fairing housing
        els.append(_poly([(cx - 0.34 * s, y_top - 4), (cx + 0.32 * s, y_top - 4), (cx + 0.22 * s, y_top + 0.14 * s), (cx - 0.22 * s, y_top + 0.14 * s)], fill="#334155", stroke="#94a3b8", stroke_width=1.0))
        # Upper outer strut barrel + lower chrome oleo piston
        y_mid = y_top + (y_axle - y_top) * 0.52
        els.append(_rect(cx - 0.045 * s, y_top + 0.08 * s, 0.09 * s, y_mid - y_top - 0.08 * s, fill=f"url(#{prefix}-titanium-h)", stroke="#cbd5e1", stroke_width=0.9))
        els.append(_rect(cx - 0.028 * s, y_mid, 0.056 * s, y_axle - y_mid, fill="#e2e8f0", stroke="#64748b", stroke_width=0.8))
        # Torque scissor links (aft of strut)
        y_sc1 = y_mid - 0.06 * s
        y_sc2 = y_mid + 0.14 * s
        els.append(_line(cx + 0.04 * s, y_sc1, cx + 0.13 * s, (y_sc1 + y_sc2) * 0.5, stroke="#cbd5e1", stroke_width=1.4))
        els.append(_line(cx + 0.13 * s, (y_sc1 + y_sc2) * 0.5, cx + 0.03 * s, y_sc2, stroke="#cbd5e1", stroke_width=1.4))
        # Rubber tire & alloy rim resting on z=0
        els.append(_circle(cx, y_axle, r_tire * s, fill=f"url(#{prefix}-tire)", stroke="#64748b", stroke_width=1.2))
        els.append(_circle(cx, y_axle, r_tire * 0.54 * s, fill="#94a3b8", stroke="#1e293b", stroke_width=1.1))
        els.append(_circle(cx, y_axle, r_tire * 0.20 * s, fill="#1e293b"))

    elif shape == "solar_panel":
        x0_m, x1_m = g["x0"], g["x1"]
        els.append(_rect(x0_m * s, sy(x0_m, 0.77), (x1_m - x0_m) * s, 0.06 * s, fill=f"url(#{prefix}-solar)", stroke="#93c5fd", stroke_width=0.9))

    elif shape in ("comm_16s", "spectro_vario", "science_jr", "exp_storage", "thermometer", "barometer", "seismic", "gravmax"):
        # Inside Cargo Bay floor profile (revealed in X-Ray mode)
        cx = g["x"] * s
        dz = g.get("dz_side", -0.10)
        cy = sy(g["x"], dz)
        els.extend(_render_instrument_detail(shape, cx, cy, s * 0.72, prefix))

    else:
        els.extend(_render_custom_svg(part, "side", scale, invert_y=True))

    return els


def _render_sph_part_front(
    part: dict[str, Any],
    spec: dict[str, Any],
    scale: float,
    prefix: str,
) -> list[str]:
    """Render relevant SPH parts in FRONT ELEVATION view (y right, -z up)."""
    shape = part.get("shape", "custom_svg")
    g = part.get("geom", {})
    s = scale
    z_fus = _stance_z(5.5, spec)
    cy = -z_fus * s
    els: list[str] = []

    if shape == "mk2_fuselage":
        # Mk2 chined lifting-body cross-section (2.50m wide x 1.50m tall)
        hw, hh = 1.25 * s, 0.75 * s
        pts = [
            (-hw, cy + hh * 0.14),
            (-hw * 0.56, cy - hh),
            (hw * 0.56, cy - hh),
            (hw, cy + hh * 0.14),
            (hw * 0.62, cy + hh),
            (-hw * 0.62, cy + hh),
        ]
        els.append(_poly(pts, fill=f"url(#{prefix}-mk2-side)", stroke="#cbd5e1", stroke_width=1.4))
        # Chine edge accent & ventral thermal tiles
        els.append(_line(-hw, cy + hh * 0.14, hw, cy + hh * 0.14, stroke="#475569", stroke_width=0.9))
        els.append(
            _poly(
                [(-hw * 0.90, cy + hh * 0.36), (hw * 0.90, cy + hh * 0.36), (hw * 0.62, cy + hh), (-hw * 0.62, cy + hh)],
                fill="#111827",
                stroke="#334155",
                stroke_width=0.8,
            )
        )

    elif shape == "shock_cone":
        # Concentric 1.25m intake rings + central shock spike + 4 splitter vanes
        z_nose = _stance_z(0.5, spec)
        ny = -z_nose * s
        rb = g.get("r_base", 0.625) * s
        els.append(_circle(0, ny, rb, fill=f"url(#{prefix}-mk2-side)", stroke="#e2e8f0", stroke_width=1.4))
        els.append(_circle(0, ny, rb * 0.76, fill=f"url(#{prefix}-intake-dark)", stroke="#cbd5e1", stroke_width=1.3))
        for deg in (0, 90, 180, 270):
            rad = math.radians(deg)
            els.append(_line(rb * 0.36 * math.cos(rad), ny + rb * 0.36 * math.sin(rad), rb * 0.75 * math.cos(rad), ny + rb * 0.75 * math.sin(rad), stroke="#475569", stroke_width=1.5))
        els.append(_circle(0, ny, rb * 0.42, fill=f"url(#{prefix}-titanium)", stroke="#e2e8f0", stroke_width=1.1))
        els.append(_circle(0, ny, rb * 0.14, fill="#f8fafc"))

    elif shape == "swept_wing":
        yr, yt = g["y_root"] * s, g["y_tip"] * s
        dihedral_dz = g.get("dihedral_m", 0.12) * s
        for sign in (-1, 1):
            y0, y1 = sign * yr, sign * yt
            els.append(
                _poly(
                    [(y0, cy - 0.08 * s), (y1, cy - dihedral_dz - 0.03 * s), (y1, cy - dihedral_dz + 0.04 * s), (y0, cy + 0.12 * s)],
                    fill=f"url(#{prefix}-wing)",
                    stroke="#e2e8f0",
                    stroke_width=1.2,
                )
            )
            strobe = "#ef4444" if sign < 0 else "#22c55e"
            els.append(_circle(y1, cy - dihedral_dz, 2.5, fill=strobe))

    elif shape == "elevon":
        yr, yt = g["y_root"] * s, g["y_tip"] * s
        for sign in (-1, 1):
            els.append(_line(sign * yr, cy + 0.04 * s, sign * yt, cy - 0.06 * s, stroke="#94a3b8", stroke_width=2.5, class_="ctrl-surface"))

    elif shape == "tail_fin":
        orient = g.get("orientation", "horizontal")
        if orient == "vertical":
            z_r = g.get("dz_root", 0.68) * s
            z_t = g.get("dz_tip", 2.25) * s
            els.append(
                _poly(
                    [(-0.09 * s, cy - z_r), (-0.04 * s, cy - z_t), (0.04 * s, cy - z_t), (0.09 * s, cy - z_r)],
                    fill=f"url(#{prefix}-control)",
                    stroke="#e2e8f0",
                    stroke_width=1.2,
                    class_="ctrl-surface",
                )
            )
            els.append(_circle(0, cy - z_t, 2.3, fill="#f8fafc", stroke="#38bdf8", stroke_width=0.8))
        else:
            yr, yt = g["y_root"] * s, g["y_tip"] * s
            for sign in (-1, 1):
                els.append(
                    _poly(
                        [(sign * yr, cy - 0.05 * s), (sign * yt, cy - 0.03 * s), (sign * yt, cy + 0.04 * s), (sign * yr, cy + 0.06 * s)],
                        fill=f"url(#{prefix}-control)",
                        stroke="#e2e8f0",
                        stroke_width=1.0,
                        class_="ctrl-surface",
                    )
                )

    elif shape == "airbrake":
        y_off = g.get("y_offset", 0.62) * s
        for sign in (-1, 1):
            yc = sign * y_off
            els.append(_rect(yc - 0.20 * s, cy - 0.80 * s, 0.40 * s, 0.14 * s, rx=2, fill="#334155", stroke="#fb7185", stroke_width=1.1, class_="ctrl-surface"))
            # Dashed deployed brake panel silhouette
            els.append(_rect(yc - 0.22 * s, cy - 1.38 * s, 0.44 * s, 0.58 * s, rx=2, fill="rgba(251,113,133,0.18)", stroke="#fb7185", stroke_width=1.0, stroke_dasharray="3,2", class_="ctrl-surface"))

    elif shape == "landing_gear":
        role = g.get("gear_role", "main")
        r_tire = g.get("tire_r", 0.22) * s
        y_list = [0.0] if role == "nose" else [-g.get("y_track", 1.75) * s, g.get("y_track", 1.75) * s]
        z_top = (_stance_z(g["x_wheel"], spec) - (0.64 if role == "nose" else 0.10)) * s
        for gy in y_list:
            # Strut + wheel housing + tire tangent to z=0
            els.append(_rect(gy - 0.07 * s, -z_top, 0.14 * s, 0.16 * s, rx=2, fill="#334155", stroke="#94a3b8", stroke_width=0.9))
            els.append(_rect(gy - 0.035 * s, -z_top + 0.14 * s, 0.07 * s, z_top - 0.14 * s - r_tire, fill=f"url(#{prefix}-titanium-h)", stroke="#e2e8f0", stroke_width=0.8))
            els.append(_rect(gy - 0.10 * s, -2 * r_tire, 0.20 * s, 2 * r_tire, rx=4, fill=f"url(#{prefix}-tire)", stroke="#94a3b8", stroke_width=1.1))
            els.append(_line(gy, -2 * r_tire + 2, gy, -2, stroke="#475569", stroke_width=1.0, stroke_dasharray="2,2"))

    elif shape == "solar_panel":
        y_off = g.get("y_offset", 0.96) * s
        for sign in (-1, 1):
            els.append(_line(sign * (y_off - 0.14 * s), cy - 0.44 * s, sign * (y_off + 0.14 * s), cy - 0.20 * s, stroke="#3b82f6", stroke_width=3.0))

    return els


# ---------------------------------------------------------------------------
# SPH View Builders (Top, Side, Front, Cutaway)
# ---------------------------------------------------------------------------


def _render_callouts(
    parts: list[dict[str, Any]],
    view: str,
    scale: float,
    invert_y: bool = False,
) -> str:
    """Render numbered CAD leader lines and circular callout badges."""
    els: list[str] = []
    for p in parts:
        num = p.get("callout")
        anchors = p.get("callout_anchors", {})
        if num is None or view not in anchors:
            continue
        a = anchors[view]
        ax = a["ax"] * scale
        ay = (-a["az"] if invert_y else a["ay"]) * scale
        lx = a["lx"] * scale
        ly = (-a["lz"] if invert_y else a["ly"]) * scale
        pid = html_escape(p["id"], quote=True)
        els.append(
            f'    <g class="callout-item" data-part-id="{pid}">'
            + _line(ax, ay, lx, ly, stroke="#38bdf8", stroke_width=0.95, opacity=0.85)
            + _circle(ax, ay, 2.3, fill="#38bdf8")
            + _circle(lx, ly, 9.0, fill="#0b1324", stroke="#38bdf8", stroke_width=1.3)
            + _text(lx, ly + 3.2, str(num), fill="#e0f2fe", font_size=8.8, font_weight="700", text_anchor="middle", font_family="ui-monospace, monospace")
            + "</g>"
        )
    if not els:
        return ""
    return '  <g class="layer-callouts">\n' + "\n".join(els) + "\n  </g>"


def build_sph_views(spec: dict[str, Any], metrics: dict[str, Any]) -> list[dict[str, str]]:
    """Build the 4 coordinated SVG viewports for an SPH craft."""
    parts = spec.get("parts", [])
    views_cfg = spec.get("views", {})
    dims = spec.get("dimensions", {})

    # Render order: fuselage & wings first, then control surfaces, gear, solar, internal science
    z_order = {
        "swept_wing": 2,
        "elevon": 3,
        "tail_fin": 4,
        "shock_cone": 5,
        "mk2_adapter": 5,
        "mk2_fuselage": 5,
        "wheesley_engine": 5,
        "mk2_drone_core": 6,
        "mk2_cargo_bay": 6,
        "airbrake": 7,
        "solar_panel": 8,
        "landing_gear": 8,
        "comm_16s": 9,
        "spectro_vario": 9,
        "science_jr": 9,
        "exp_storage": 9,
        "thermometer": 9,
        "barometer": 9,
        "seismic": 9,
        "gravmax": 9,
    }
    ordered_top = sorted(parts, key=lambda p: z_order.get(p.get("shape", ""), 5))
    # For side profile, put gear behind/under, wings over fuselage, vertical fin on top, internal science inside bay
    side_order = {
        "tail_fin": 2,
        "landing_gear": 3,
        "shock_cone": 4,
        "mk2_adapter": 4,
        "mk2_fuselage": 4,
        "wheesley_engine": 4,
        "mk2_drone_core": 5,
        "mk2_cargo_bay": 5,
        "comm_16s": 6,
        "spectro_vario": 6,
        "science_jr": 6,
        "exp_storage": 6,
        "thermometer": 6,
        "barometer": 6,
        "seismic": 6,
        "gravmax": 6,
        "swept_wing": 7,
        "elevon": 7,
        "airbrake": 8,
        "solar_panel": 8,
    }
    ordered_side = sorted(parts, key=lambda p: side_order.get(p.get("shape", ""), 5))

    result_views: list[dict[str, str]] = []

    # ---- 1. TOP PLANFORM ----
    cfg = views_cfg.get("top", {"x_min": -0.8, "x_max": 12.2, "y_min": -5.8, "y_max": 5.8})
    s_top = 56.0
    vb_top = (
        f"{_f(cfg['x_min'] * s_top)} {_f(cfg['y_min'] * s_top)} "
        f"{_f((cfg['x_max'] - cfg['x_min']) * s_top)} {_f((cfg['y_max'] - cfg['y_min']) * s_top)}"
    )
    top_parts_svg = [
        _wrap_part(p, _render_sph_part_top(p, s_top, "top"))
        for p in ordered_top
    ]
    # CoM / CoL overlay (Top)
    com_top_els: list[str] = []
    wx = metrics["wet_com_m"] * s_top
    dx = metrics["dry_com_m"] * s_top
    com_top_els.extend(_dry_com_marker(dx, 0, 8.5, f"Dry {metrics['dry_com_m']:.2f}m"))
    com_top_els.extend(_com_marker(wx, 0, 9.0, f"Wet CoM {metrics['wet_com_m']:.2f}m", f"Shift {metrics['com_shift_cm']:+.1f}cm"))
    if abs(dx - wx) > 1.5:
        com_top_els.append(_line(wx, 0, dx, 0, stroke="#fb923c", stroke_width=2.0, stroke_dasharray="2,2"))
    if metrics["col_x_m"] is not None:
        lx = metrics["col_x_m"] * s_top
        com_top_els.extend(_col_marker(lx, 0, 8.5, f"CoL {metrics['col_x_m']:.2f}m"))

    # Dimensions overlay (Top)
    dim_top_els: list[str] = []
    length_m = float(dims.get("length_m", 11.425))
    span_m = float(dims.get("span_m", 10.10))
    dim_top_els.extend(_dim_h(0, length_m * s_top, (cfg["y_max"] - 0.55) * s_top, 1.4 * s_top, f"LENGTH {length_m:.2f} m"))
    dim_top_els.extend(_dim_v((cfg["x_max"] - 0.65) * s_top, 8.5 * s_top, -(span_m / 2) * s_top, (span_m / 2) * s_top, f"SPAN {span_m:.2f} m"))

    top_svg = (
        f'<svg id="svg-top" class="bp-svg" viewBox="{vb_top}" xmlns="http://www.w3.org/2000/svg">\n'
        f"{_svg_defs('top')}\n"
        f"{_render_grid(cfg['x_min'], cfg['x_max'], cfg['y_min'], cfg['y_max'], s_top, axis_x_label='STA X', axis_y_label='BL Y')}\n"
        f'  <g class="layer-geometry">\n' + "\n".join(x for x in top_parts_svg if x) + "\n  </g>\n"
        f'  <g class="layer-com">\n    ' + "\n    ".join(com_top_els) + "\n  </g>\n"
        f'  <g class="layer-dimensions">\n    ' + "\n    ".join(dim_top_els) + "\n  </g>\n"
        f"{_render_callouts(parts, 'top', s_top, invert_y=False)}\n"
        f"</svg>"
    )
    result_views.append(
        {
            "id": "top",
            "title": cfg.get("title", "TOP PLANFORM"),
            "subtitle": cfg.get("subtitle", "Fuselage, Swept Wings, Spars & CoM/CoL"),
            "svg": top_svg,
        }
    )

    # ---- 2. SIDE PROFILE ----
    cfg = views_cfg.get("side", {"x_min": -0.8, "x_max": 12.2, "z_min": -0.6, "z_max": 4.4})
    s_side = 56.0
    vb_side = (
        f"{_f(cfg['x_min'] * s_side)} {_f(-cfg['z_max'] * s_side)} "
        f"{_f((cfg['x_max'] - cfg['x_min']) * s_side)} {_f((cfg['z_max'] - cfg['z_min']) * s_side)}"
    )
    side_parts_svg = [
        _wrap_part(p, _render_sph_part_side(p, spec, s_side, "side"))
        for p in ordered_side
    ]
    # Runway ground datum line + tail-strike clearance angle cone
    ground_els = [
        _rect(cfg["x_min"] * s_side, 0, (cfg["x_max"] - cfg["x_min"]) * s_side, -cfg["z_min"] * s_side, fill="url(#side-ground)"),
        _line(cfg["x_min"] * s_side, 0, cfg["x_max"] * s_side, 0, stroke="#64748b", stroke_width=1.8),
        _text((cfg["x_min"] + 0.2) * s_side, 14, "RUNWAY DATUM (Z = 0.00 m) • +1.0° NOSE-UP STANCE", fill="#64748b", font_size=8.2, font_family="ui-monospace, monospace"),
    ]
    # Tail-strike clearance ray from main gear contact to tail nozzle bottom
    main_x = next((p["geom"]["x_wheel"] for p in parts if p.get("shape") == "landing_gear" and p.get("geom", {}).get("gear_role") == "main"), 7.65)
    ts_deg = float(dims.get("tail_strike_deg", 12.7))
    ts_len = (length_m - main_x + 0.3)
    ts_z = ts_len * math.tan(math.radians(ts_deg))
    ground_els.extend(
        [
            _line(main_x * s_side, 0, (main_x + ts_len) * s_side, -ts_z * s_side, stroke="#f59e0b", stroke_width=1.1, stroke_dasharray="5,3", opacity=0.8),
            _text((main_x + ts_len * 0.56) * s_side, -ts_z * 0.30 * s_side, f"Tail-Strike {ts_deg:.1f}°", fill="#fbbf24", font_size=8.2, font_family="ui-monospace, monospace"),
        ]
    )

    # CoM / CoL overlay (Side)
    com_side_els: list[str] = []
    wz = -_stance_z(metrics["wet_com_m"], spec) * s_side
    dz = -_stance_z(metrics["dry_com_m"], spec) * s_side
    com_side_els.extend(_dry_com_marker(metrics["dry_com_m"] * s_side, dz, 8.0))
    com_side_els.extend(_com_marker(metrics["wet_com_m"] * s_side, wz, 8.5, "CoM"))
    if metrics["col_x_m"] is not None:
        lz = -_stance_z(metrics["col_x_m"], spec) * s_side
        com_side_els.extend(_col_marker(metrics["col_x_m"] * s_side, lz, 8.0, "CoL"))

    # Dimensions overlay (Side)
    dim_side_els: list[str] = []
    nose_x = next((p["geom"]["x_wheel"] for p in parts if p.get("shape") == "landing_gear" and p.get("geom", {}).get("gear_role") == "nose"), 2.55)
    wb = main_x - nose_x
    height_m = float(dims.get("height_m", 3.55))
    dim_side_els.extend(_dim_h(nose_x * s_side, main_x * s_side, 0.36 * s_side, 0, f"WHEELBASE {wb:.2f} m"))
    dim_side_els.extend(_dim_v((cfg["x_max"] - 0.65) * s_side, 9.6 * s_side, -height_m * s_side, 0, f"H {height_m:.2f} m"))

    side_svg = (
        f'<svg id="svg-side" class="bp-svg" viewBox="{vb_side}" xmlns="http://www.w3.org/2000/svg">\n'
        f"{_svg_defs('side')}\n"
        f"{_render_grid(cfg['x_min'], cfg['x_max'], cfg['z_min'], cfg['z_max'], s_side, invert_y=True, axis_x_label='STA X', axis_y_label='WL Z')}\n"
        f'  <g class="layer-ground">\n    ' + "\n    ".join(ground_els) + "\n  </g>\n"
        f'  <g class="layer-geometry">\n' + "\n".join(x for x in side_parts_svg if x) + "\n  </g>\n"
        f'  <g class="layer-com">\n    ' + "\n    ".join(com_side_els) + "\n  </g>\n"
        f'  <g class="layer-dimensions">\n    ' + "\n    ".join(dim_side_els) + "\n  </g>\n"
        f"{_render_callouts(parts, 'side', s_side, invert_y=True)}\n"
        f"</svg>"
    )
    result_views.append(
        {
            "id": "side",
            "title": cfg.get("title", "SIDE PROFILE"),
            "subtitle": cfg.get("subtitle", "+1.0° Runway Stance • Ground Datum & Clearance"),
            "svg": side_svg,
        }
    )

    # ---- 3. FRONT ELEVATION ----
    cfg = views_cfg.get("front", {"y_min": -5.8, "y_max": 5.8, "z_min": -0.6, "z_max": 4.4})
    s_front = 54.0
    vb_front = (
        f"{_f(cfg['y_min'] * s_front)} {_f(-cfg['z_max'] * s_front)} "
        f"{_f((cfg['y_max'] - cfg['y_min']) * s_front)} {_f((cfg['z_max'] - cfg['z_min']) * s_front)}"
    )
    front_order = {"tail_fin": 1, "airbrake": 2, "swept_wing": 3, "elevon": 3, "landing_gear": 4, "mk2_fuselage": 5, "solar_panel": 6, "shock_cone": 7}
    ordered_front = sorted(parts, key=lambda p: front_order.get(p.get("shape", ""), 0))
    front_parts_svg = [
        _wrap_part(p, _render_sph_part_front(p, spec, s_front, "front"))
        for p in ordered_front
        if p.get("shape") in front_order
    ]
    # Ground line & roll-tip stability triangle
    track_half = next((p["geom"].get("y_track", 1.75) for p in parts if p.get("shape") == "landing_gear" and p.get("geom", {}).get("gear_role") == "main"), 1.75)
    z_com_f = _stance_z(metrics["wet_com_m"], spec)
    tip_angle = math.degrees(math.atan2(track_half, z_com_f))
    front_ground_els = [
        _rect(cfg["y_min"] * s_front, 0, (cfg["y_max"] - cfg["y_min"]) * s_front, -cfg["z_min"] * s_front, fill="url(#front-ground)"),
        _line(cfg["y_min"] * s_front, 0, cfg["y_max"] * s_front, 0, stroke="#64748b", stroke_width=1.8),
        _poly(
            [(0, -z_com_f * s_front), (-track_half * s_front, 0), (track_half * s_front, 0)],
            fill="rgba(56, 189, 248, 0.07)",
            stroke="#38bdf8",
            stroke_width=1.0,
            stroke_dasharray="4,3",
        ),
        _text(0, -0.35 * s_front, f"Roll Stability ±{tip_angle:.0f}°", fill="#7dd3fc", font_size=8.4, text_anchor="middle", font_family="ui-monospace, monospace"),
    ]
    front_com_els = _com_marker(0, -z_com_f * s_front, 8.0, "")
    clearance_m = float(dims.get("ground_clearance_m", 0.65))
    front_dim_els = (
        _dim_h(-track_half * s_front, track_half * s_front, 0.36 * s_front, 0, f"TRACK {track_half * 2:.2f} m")
        + _dim_v(-3.3 * s_front, -1.0 * s_front, -clearance_m * s_front, 0, f"CLR {clearance_m:.2f} m")
    )

    front_svg = (
        f'<svg id="svg-front" class="bp-svg" viewBox="{vb_front}" xmlns="http://www.w3.org/2000/svg">\n'
        f"{_svg_defs('front')}\n"
        f"{_render_grid(cfg['y_min'], cfg['y_max'], cfg['z_min'], cfg['z_max'], s_front, invert_y=True, axis_x_label='BL Y', axis_y_label='WL Z')}\n"
        f'  <g class="layer-ground">\n    ' + "\n    ".join(front_ground_els) + "\n  </g>\n"
        f'  <g class="layer-geometry">\n' + "\n".join(x for x in front_parts_svg if x) + "\n  </g>\n"
        f'  <g class="layer-com">\n    ' + "\n    ".join(front_com_els) + "\n  </g>\n"
        f'  <g class="layer-dimensions">\n    ' + "\n    ".join(front_dim_els) + "\n  </g>\n"
        f"{_render_callouts(parts, 'front', s_front, invert_y=True)}\n"
        f"</svg>"
    )
    result_views.append(
        {
            "id": "front",
            "title": cfg.get("title", "FRONT ELEVATION"),
            "subtitle": cfg.get("subtitle", "Mk2 Chined Section • Main Gear Track & Stability Cone"),
            "svg": front_svg,
        }
    )

    # ---- 4. CARGO BAY CUTAWAY (DETAIL A — 3.2x ZOOM) ----
    cfg = views_cfg.get("cutaway", {"x_min": 3.70, "x_max": 6.08, "y_min": -1.55, "y_max": 1.55})
    s_cut = 220.0
    vb_cut = (
        f"{_f(cfg['x_min'] * s_cut)} {_f(cfg['y_min'] * s_cut)} "
        f"{_f((cfg['x_max'] - cfg['x_min']) * s_cut)} {_f((cfg['y_max'] - cfg['y_min']) * s_cut)}"
    )
    cut_els: list[str] = []
    # Find the cargo bay part to draw open clamshell framing + internal mounting rails
    bay_part = next((p for p in parts if p.get("shape") == "mk2_cargo_bay"), None)
    if bay_part:
        bg = bay_part["geom"]
        bx0, bx1 = bg["x0"] * s_cut, bg["x1"] * s_cut
        br = bg.get("half_w", 1.25) * s_cut
        bw = bx1 - bx0
        bay_frame = [
            # Outer Mk2 chine shoulders (open doors folded back)
            _rect(bx0, -br, bw, 2 * br, rx=4, fill=f"url(#cut-mk2-top)", stroke="#cbd5e1", stroke_width=1.8),
            # Folded-open clamshell door lips (port & starboard)
            _rect(bx0 + 0.06 * s_cut, -br * 0.94, bw - 0.12 * s_cut, br * 0.18, fill="#475569", stroke="#94a3b8", stroke_width=1.0),
            _rect(bx0 + 0.06 * s_cut, br * 0.76, bw - 0.12 * s_cut, br * 0.18, fill="#475569", stroke="#94a3b8", stroke_width=1.0),
            # Recessed internal equipment deck
            _rect(bx0 + 0.08 * s_cut, -br * 0.74, bw - 0.16 * s_cut, br * 1.48, rx=3, fill="url(#cut-bay-deck)", stroke="#38bdf8", stroke_width=1.4),
            # Longitudinal equipment mounting rails (port, center, starboard)
            _line(bx0 + 0.12 * s_cut, -0.56 * s_cut, bx1 - 0.12 * s_cut, -0.56 * s_cut, stroke="#253f66", stroke_width=4.0),
            _line(bx0 + 0.12 * s_cut, 0.0, bx1 - 0.12 * s_cut, 0.0, stroke="#253f66", stroke_width=4.0),
            _line(bx0 + 0.12 * s_cut, 0.58 * s_cut, bx1 - 0.12 * s_cut, 0.58 * s_cut, stroke="#253f66", stroke_width=4.0),
            # Transverse structural bulkhead ribs
            _line(bx0 + bw * 0.25, -br * 0.74, bx0 + bw * 0.25, br * 0.74, stroke="#1e3557", stroke_width=2.0),
            _line(bx0 + bw * 0.50, -br * 0.74, bx0 + bw * 0.50, br * 0.74, stroke="#1e3557", stroke_width=2.0),
            _line(bx0 + bw * 0.75, -br * 0.74, bx0 + bw * 0.75, br * 0.74, stroke="#1e3557", stroke_width=2.0),
            # Power/data harness bus running aft to Drone Core
            _path(
                f"M {_f(bx0 + 0.08 * s_cut)},{_f(-0.26 * s_cut)} L {_f(bx1 - 0.20 * s_cut)},{_f(-0.26 * s_cut)} L {_f(bx1 - 0.20 * s_cut)},{_f(0.32 * s_cut)}",
                fill="none",
                stroke="#f59e0b",
                stroke_width=1.4,
                stroke_dasharray="6,4",
                opacity=0.65,
            ),
            # Bulkhead labels
            _text(bx0 + 12, -br * 0.62, "FWD BULKHEAD (TO DRONE CORE)", fill="#64748b", font_size=9.5, font_family="ui-monospace, monospace"),
            _text(bx1 - 12, -br * 0.62, "AFT BULKHEAD (TO LF TANK)", fill="#64748b", font_size=9.5, text_anchor="end", font_family="ui-monospace, monospace"),
        ]
        # Note: Do NOT mark cutaway frame with cargo-shell so it stays sharp and clickable
        bay_copy = dict(bay_part)
        bay_copy["is_cargo_door"] = False
        cut_els.append(_wrap_part(bay_copy, bay_frame))

    # Dorsal OX-STAT panels on outer shoulders visible in cutaway
    for p in parts:
        if p.get("shape") == "solar_panel":
            cut_els.append(_wrap_part(p, _render_sph_part_top(p, s_cut, "cut")))

    # Internal science instruments rendered large & clearly labeled
    for p in parts:
        if p.get("is_internal"):
            pg = p["geom"]
            short_lbl = p.get("short_label", p["title"][:16])
            p_copy = dict(p)
            p_copy["is_internal"] = False  # Always 100% opaque in zoomed cutaway
            inst_els = _render_instrument_detail(
                p["shape"],
                pg["x"] * s_cut,
                pg["y"] * s_cut,
                s_cut,
                "cut",
                show_label=short_lbl,
            )
            cut_els.append(_wrap_part(p_copy, inst_els))

    cut_dim_els: list[str] = []
    if bay_part:
        bg = bay_part["geom"]
        cut_dim_els.extend(
            _dim_h(
                bg["x0"] * s_cut,
                bg["x1"] * s_cut,
                1.40 * s_cut,
                1.25 * s_cut,
                f"CRG-04 BAY {bg['x1'] - bg['x0']:.3f} m",
            )
        )

    cut_svg = (
        f'<svg id="svg-cutaway" class="bp-svg" viewBox="{vb_cut}" xmlns="http://www.w3.org/2000/svg">\n'
        f"{_svg_defs('cut')}\n"
        f"{_render_grid(cfg['x_min'], cfg['x_max'], cfg['y_min'], cfg['y_max'], s_cut, minor_m=0.25, major_m=0.5, axis_x_label='STA X', axis_y_label='BL Y')}\n"
        f'  <g class="layer-geometry">\n' + "\n".join(x for x in cut_els if x) + "\n  </g>\n"
        f'  <g class="layer-dimensions">\n    ' + "\n    ".join(cut_dim_els) + "\n  </g>\n"
        f"{_render_callouts(parts, 'cutaway', s_cut, invert_y=False)}\n"
        f"</svg>"
    )
    result_views.append(
        {
            "id": "cutaway",
            "title": cfg.get("title", "CARGO BAY CUTAWAY (DETAIL A)"),
            "subtitle": cfg.get("subtitle", "Mk2 Cargo Bay CRG-04 • Enlarged Payload Layout"),
            "svg": cut_svg,
        }
    )

    return result_views


# ---------------------------------------------------------------------------
# VAB Multi-Polygon Shape Renderers & View Builder (Rockets — e.g. Orion)
# ---------------------------------------------------------------------------


def _render_vab_part_side(part: dict[str, Any], scale: float, prefix: str) -> list[str]:
    """Render vertical VAB rocket parts in side elevation (y right, -z up)."""
    shape = part.get("shape", "custom_svg")
    g = part.get("geom", {})
    s = scale
    els: list[str] = []

    if shape == "cylinder_tank":
        z0, z1 = g["z0"] * s, g["z1"] * s
        r = g.get("radius", 1.25) * s
        els.append(_rect(-r, -z1, 2 * r, z1 - z0, fill=f"url(#{prefix}-mk2-top)", stroke="#cbd5e1", stroke_width=1.2))
        els.append(_line(-r, -(z0 + z1) * 0.5, r, -(z0 + z1) * 0.5, stroke="#475569", stroke_width=0.9, stroke_dasharray="4,3"))
    elif shape == "fairing_cone":
        z0, z1 = g["z0"] * s, g["z1"] * s
        r = g.get("radius", 1.25) * s
        z_sh = g.get("z_shoulder", g["z0"] + (g["z1"] - g["z0"]) * 0.55) * s
        els.append(
            _poly(
                [(-r, -z0), (-r, -z_sh), (0, -z1), (r, -z_sh), (r, -z0)],
                fill=f"url(#{prefix}-mk2-top)",
                stroke="#e2e8f0",
                stroke_width=1.3,
            )
        )
        els.append(_line(0, -z0, 0, -z1, stroke="#64748b", stroke_width=0.9, stroke_dasharray="4,3"))
    elif shape == "adapter_frustum":
        z0, z1 = g["z0"] * s, g["z1"] * s
        r0, r1 = g["r_bot"] * s, g["r_top"] * s
        els.append(_poly([(-r0, -z0), (-r1, -z1), (r1, -z1), (r0, -z0)], fill=f"url(#{prefix}-titanium)", stroke="#cbd5e1", stroke_width=1.2))
    elif shape == "rocket_engine":
        z0, z1 = g["z0"] * s, g["z1"] * s
        rt, rb = g.get("r_throat", 0.35) * s, g.get("r_bell", 0.72) * s
        els.append(_poly([(-rt, -z1), (-rb, -z0), (rb, -z0), (rt, -z1)], fill=f"url(#{prefix}-titanium)", stroke="#e2e8f0", stroke_width=1.2))
        els.append(_line(-rb * 0.85, -(z0 + (z1 - z0) * 0.3), rb * 0.85, -(z0 + (z1 - z0) * 0.3), stroke="#94a3b8", stroke_width=1.0))
    elif shape == "command_pod":
        z0, z1 = g["z0"] * s, g["z1"] * s
        r0, r1 = g.get("r_bot", 1.25) * s, g.get("r_top", 0.625) * s
        els.append(_poly([(-r0, -z0), (-r1, -z1), (r1, -z1), (r0, -z0)], fill=f"url(#{prefix}-titanium)", stroke="#e2e8f0", stroke_width=1.3))
        els.append(_rect(-0.22 * s, -(z0 + z1) * 0.5 - 0.12 * s, 0.44 * s, 0.24 * s, rx=2, fill="#38bdf8", stroke="#e0f2fe", stroke_width=0.9))
    elif shape == "radial_booster":
        z0, z1 = g["z0"] * s, g["z1"] * s
        r = g.get("radius", 0.625) * s
        y_off = g.get("y_offset", 1.95) * s
        for sign in (-1, 1):
            yc = sign * y_off
            els.append(_rect(yc - r, -z1, 2 * r, z1 - z0, fill=f"url(#{prefix}-mk2-top)", stroke="#cbd5e1", stroke_width=1.1))
            els.append(_poly([(yc - r, -z1), (yc, -z1 - r * 1.6), (yc + r, -z1)], fill=f"url(#{prefix}-titanium)", stroke="#e2e8f0", stroke_width=1.1))
    else:
        els.extend(_render_custom_svg(part, "side", scale, invert_y=True))
    return els


def build_vab_views(spec: dict[str, Any], metrics: dict[str, Any]) -> list[dict[str, str]]:
    """Build vertical profile + stage/payload cutaway views for VAB rockets."""
    parts = spec.get("parts", [])
    views_cfg = spec.get("views", {})
    cfg = views_cfg.get("side", {"y_min": -5.5, "y_max": 5.5, "z_min": -1.0, "z_max": 28.0})
    s = 24.0
    vb = (
        f"{_f(cfg['y_min'] * s)} {_f(-cfg['z_max'] * s)} "
        f"{_f((cfg['y_max'] - cfg['y_min']) * s)} {_f((cfg['z_max'] - cfg['z_min']) * s)}"
    )
    part_svgs = [_wrap_part(p, _render_vab_part_side(p, s, "vab")) for p in parts]
    com_els = (
        _dry_com_marker(0, -metrics["dry_com_m"] * s, 7.5, f"Dry {metrics['dry_com_m']:.2f}m")
        + _com_marker(0, -metrics["wet_com_m"] * s, 8.0, f"Wet {metrics['wet_com_m']:.2f}m")
    )
    svg = (
        f'<svg id="svg-side" class="bp-svg" viewBox="{vb}" xmlns="http://www.w3.org/2000/svg">\n'
        f"{_svg_defs('vab')}\n"
        f"{_render_grid(cfg['y_min'], cfg['y_max'], cfg['z_min'], cfg['z_max'], s, minor_m=1.0, major_m=2.0, invert_y=True, axis_x_label='RAD Y', axis_y_label='ALT Z')}\n"
        f'  <g class="layer-geometry">\n' + "\n".join(x for x in part_svgs if x) + "\n  </g>\n"
        f'  <g class="layer-com">\n    ' + "\n    ".join(com_els) + "\n  </g>\n"
        f"</svg>"
    )
    return [
        {
            "id": "side",
            "title": cfg.get("title", "VERTICAL STACK ELEVATION"),
            "subtitle": cfg.get("subtitle", "VAB Multi-Stage Profile & Wet/Dry CoM"),
            "svg": svg,
        }
    ]


# ---------------------------------------------------------------------------
# Self-Contained Offline HTML Blueprint Renderer
# ---------------------------------------------------------------------------


def render_html(spec: dict[str, Any]) -> str:
    """Render complete self-contained interactive HTML blueprint document."""
    metrics = compute_metrics(spec)
    mode = spec.get("mode", "sph").lower()
    views = build_sph_views(spec, metrics) if mode == "sph" else build_vab_views(spec, metrics)

    name = html_escape(spec.get("name", "Unnamed Craft"))
    designation = html_escape(spec.get("designation", "OOPS-BP-01"))
    subtitle = html_escape(spec.get("subtitle", ""))
    facility = html_escape(spec.get("facility", "SPH" if mode == "sph" else "VAB"))
    craft_id = spec.get("id", "craft_bp")

    # Safe embedded JSON for client JS (escape '</' to prevent script breakouts)
    parts_payload = json.dumps(spec.get("parts", []), ensure_ascii=False).replace("</", "<\\/")
    checklist_payload = json.dumps(spec.get("checklist", []), ensure_ascii=False).replace("</", "<\\/")
    meta_payload = json.dumps(
        {
            "id": craft_id,
            "name": spec.get("name", "Craft"),
            "designation": spec.get("designation", ""),
            "mode": mode,
            "metrics": metrics,
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")

    # Stability badge styling for CoM shift
    shift_abs = abs(metrics["com_shift_cm"])
    shift_cls = "metric-good" if shift_abs <= 15.0 else ("metric-warn" if shift_abs <= 35.0 else "metric-bad")
    shift_str = f"{metrics['com_shift_cm']:+.1f} cm"

    sm_str = (
        f"{metrics['static_margin_wet_m']:+.2f}m / {metrics['static_margin_dry_m']:+.2f}m"
        if metrics["static_margin_wet_m"] is not None
        else "N/A"
    )

    view_cards_html: list[str] = []
    for vw in views:
        view_cards_html.append(
            f"""      <section class="viewport-card" data-view="{html_escape(vw['id'])}">
        <header class="vp-head">
          <div>
            <span class="vp-title">{html_escape(vw['title'])}</span>
            <span class="vp-sub">{html_escape(vw['subtitle'])}</span>
          </div>
          <button type="button" class="vp-expand-btn" data-expand="{html_escape(vw['id'])}" title="Expand / Restore View">&#x26F6;</button>
        </header>
        <div class="vp-body">
          {vw['svg']}
        </div>
      </section>"""
        )

    grid_cls = "viewport-grid-sph" if mode == "sph" else "viewport-grid-vab"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>{name} — OOPS Aerospace Blueprint ({designation})</title>
  <style>
    :root {{
      --bg: #070d19;
      --panel: #0d1628;
      --panel-2: #111e36;
      --border: #1e3354;
      --border-hi: #38bdf8;
      --text: #e2e8f0;
      --muted: #8aa0bc;
      --cyan: #38bdf8;
      --amber: #fbbf24;
      --violet: #a78bfa;
      --coral: #fb7185;
      --green: #34d399;
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      --sans: Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0; padding: 0; height: 100%;
      background: var(--bg); color: var(--text);
      font-family: var(--sans); font-size: 13px;
      overflow: hidden;
    }}
    .app-shell {{
      display: grid;
      grid-template-rows: auto auto 1fr;
      height: 100vh;
    }}
    /* Header & Metrics Strip */
    .top-header {{
      display: flex; align-items: center; justify-content: space-between; gap: 16px;
      padding: 10px 16px;
      background: linear-gradient(180deg, #101d35 0%, #0b1324 100%);
      border-bottom: 1px solid var(--border);
    }}
    .title-block {{ display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; }}
    .badge-fac {{
      font-family: var(--mono); font-size: 11px; font-weight: 700;
      padding: 2px 7px; border-radius: 3px;
      background: rgba(56, 189, 248, 0.14); color: var(--cyan);
      border: 1px solid rgba(56, 189, 248, 0.45);
      letter-spacing: 0.08em;
    }}
    .craft-name {{ font-size: 18px; font-weight: 700; letter-spacing: 0.02em; color: #f8fafc; }}
    .craft-desig {{ font-family: var(--mono); font-size: 12px; color: var(--cyan); }}
    .craft-sub {{ font-size: 12px; color: var(--muted); }}
    .metrics-strip {{
      display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end;
    }}
    .metric-pill {{
      background: #091120; border: 1px solid var(--border); border-radius: 5px;
      padding: 4px 9px; display: flex; flex-direction: column; min-width: 82px;
    }}
    .metric-lbl {{ font-size: 9.5px; text-transform: uppercase; letter-spacing: 0.07em; color: var(--muted); }}
    .metric-val {{ font-family: var(--mono); font-size: 12.5px; font-weight: 700; color: #f1f5f9; }}
    .metric-good {{ color: var(--green); }}
    .metric-warn {{ color: var(--amber); }}
    .metric-bad {{ color: var(--coral); }}

    /* Toolbar */
    .toolbar {{
      display: flex; align-items: center; justify-content: space-between; gap: 12px;
      padding: 6px 16px; background: #0a1222; border-bottom: 1px solid var(--border);
      flex-wrap: wrap;
    }}
    .toggle-group {{ display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }}
    .toggle-label {{
      font-family: var(--mono); font-size: 10.5px; text-transform: uppercase;
      color: var(--muted); margin-right: 4px; letter-spacing: 0.08em;
    }}
    .layer-btn {{
      background: #101c33; color: #cbd5e1; border: 1px solid var(--border);
      border-radius: 4px; padding: 4px 10px; font-size: 11.5px; font-weight: 600;
      cursor: pointer; transition: all 0.14s ease; display: inline-flex; align-items: center; gap: 5px;
    }}
    .layer-btn:hover {{ border-color: var(--cyan); color: #f8fafc; }}
    .layer-btn.active {{
      background: rgba(56, 189, 248, 0.16); color: #e0f2fe;
      border-color: var(--cyan); box-shadow: inset 0 0 0 1px rgba(56, 189, 248, 0.25);
    }}
    .layer-btn .dot {{
      width: 7px; height: 7px; border-radius: 50%; background: #475569; display: inline-block;
    }}
    .layer-btn.active .dot {{ background: var(--cyan); box-shadow: 0 0 6px var(--cyan); }}
    .axis-legend {{
      display: none; align-items: center; gap: 10px; font-family: var(--mono); font-size: 11px;
      padding: 3px 10px; border-radius: 4px; background: #0d192f; border: 1px solid var(--border);
    }}
    .axis-legend.visible {{ display: inline-flex; }}
    .ax-chip {{ display: inline-flex; align-items: center; gap: 4px; }}
    .ax-sw {{ width: 9px; height: 9px; border-radius: 2px; display: inline-block; }}
    .export-btn {{
      background: linear-gradient(180deg, #0ea5e9 0%, #0284c7 100%);
      color: #f8fafc; border: 1px solid #38bdf8; border-radius: 4px;
      padding: 5px 12px; font-size: 11.5px; font-weight: 700; cursor: pointer;
    }}
    .export-btn:hover {{ filter: brightness(1.1); }}

    /* Workspace Main Layout */
    .workspace {{
      display: grid; grid-template-columns: 1fr 370px;
      min-height: 0; overflow: hidden;
    }}
    .viewport-grid-sph {{
      display: grid;
      grid-template-columns: 1.28fr 1fr;
      grid-template-rows: 1fr 1fr;
      gap: 8px; padding: 8px; min-height: 0; overflow: hidden;
    }}
    .viewport-grid-vab {{
      display: grid; grid-template-columns: 1fr; gap: 8px; padding: 8px; min-height: 0;
    }}
    .viewport-grid-sph.expanded-mode .viewport-card {{ display: none; }}
    .viewport-grid-sph.expanded-mode .viewport-card.is-expanded {{
      display: flex; grid-column: 1 / -1; grid-row: 1 / -1;
    }}
    .viewport-card {{
      background: var(--panel); border: 1px solid var(--border); border-radius: 6px;
      display: flex; flex-direction: column; min-height: 0; overflow: hidden;
    }}
    .vp-head {{
      display: flex; align-items: center; justify-content: space-between;
      padding: 5px 10px; background: #0f1c33; border-bottom: 1px solid var(--border);
    }}
    .vp-title {{
      font-family: var(--mono); font-size: 11px; font-weight: 700;
      color: #e0f2fe; letter-spacing: 0.08em; margin-right: 8px;
    }}
    .vp-sub {{ font-size: 11px; color: var(--muted); }}
    .vp-expand-btn {{
      background: transparent; color: var(--muted); border: 1px solid transparent;
      border-radius: 3px; cursor: pointer; font-size: 13px; padding: 1px 5px;
    }}
    .vp-expand-btn:hover {{ color: #f8fafc; border-color: var(--border); }}
    .vp-body {{
      flex: 1; min-height: 0; display: flex; align-items: center; justify-content: center;
      padding: 4px; background: #091121; overflow: hidden;
    }}
    .bp-svg {{
      width: 100%; height: 100%; max-width: 100%; max-height: 100%;
      user-select: none;
    }}

    /* Interactive SVG States */
    .part-group {{ cursor: pointer; transition: opacity 0.18s ease, filter 0.12s ease; }}
    .part-group:focus {{ outline: none; }}
    .part-group.is-hovered > * {{ stroke: #38bdf8 !important; stroke-width: 2.0 !important; }}
    .part-group.is-hovered {{ filter: drop-shadow(0 0 4px rgba(56, 189, 248, 0.95)); }}
    .part-group.is-pinned > * {{ stroke: #fbbf24 !important; stroke-width: 2.4 !important; }}
    .part-group.is-pinned {{ filter: drop-shadow(0 0 5px rgba(251, 191, 36, 0.95)); }}

    /* Layer Toggles on workspace container */
    .hide-com .layer-com {{ display: none; }}
    .hide-dims .layer-dimensions {{ display: none; }}
    .hide-callouts .layer-callouts {{ display: none; }}

    /* Cargo X-Ray Mode */
    .cargo-internal {{ opacity: 0; pointer-events: none; transition: opacity 0.22s ease; }}
    .xray-on .cargo-shell .cargo-door-panels {{ opacity: 0.14; pointer-events: none; }}
    .xray-on .cargo-internal {{ opacity: 1; pointer-events: auto; }}

    /* Control Axes Color Overlay */
    .axes-on .part-group[data-axis="roll"] .ctrl-surface {{ fill: rgba(34, 211, 238, 0.58) !important; stroke: #22d3ee !important; }}
    .axes-on .part-group[data-axis="pitch"] .ctrl-surface {{ fill: rgba(245, 158, 11, 0.58) !important; stroke: #f59e0b !important; }}
    .axes-on .part-group[data-axis="yaw"] .ctrl-surface {{ fill: rgba(167, 139, 250, 0.58) !important; stroke: #a78bfa !important; }}
    .axes-on .part-group[data-axis="brakes"] .ctrl-surface {{ fill: rgba(251, 113, 133, 0.58) !important; stroke: #fb7185 !important; }}

    .callout-item {{ cursor: pointer; }}
    .callout-item.is-hovered circle:nth-of-type(2) {{ stroke: #fbbf24; fill: #1e293b; }}

    /* Right Sidebar */
    .sidebar {{
      background: var(--panel); border-left: 1px solid var(--border);
      display: flex; flex-direction: column; min-height: 0; overflow: hidden;
    }}
    .sb-tabs {{
      display: grid; grid-template-columns: 1fr 1fr 1fr;
      background: #0a1222; border-bottom: 1px solid var(--border);
    }}
    .sb-tab {{
      background: transparent; border: none; border-bottom: 2px solid transparent;
      color: var(--muted); padding: 9px 6px; font-size: 11.5px; font-weight: 700;
      cursor: pointer; text-transform: uppercase; letter-spacing: 0.05em;
    }}
    .sb-tab:hover {{ color: #e2e8f0; }}
    .sb-tab.active {{ color: var(--cyan); border-bottom-color: var(--cyan); background: #0f1c33; }}
    .sb-pane {{ display: none; flex: 1; overflow-y: auto; padding: 12px; min-height: 0; }}
    .sb-pane.active {{ display: block; }}

    /* Inspector Card */
    .pin-banner {{
      display: none; align-items: center; justify-content: space-between;
      padding: 5px 9px; margin-bottom: 10px; border-radius: 4px;
      background: rgba(251, 191, 36, 0.14); border: 1px solid rgba(251, 191, 36, 0.55);
      color: #fde68a; font-family: var(--mono); font-size: 10.5px;
    }}
    .pin-banner.visible {{ display: flex; }}
    .unpin-btn {{
      background: transparent; color: #fde68a; border: 1px solid rgba(251, 191, 36, 0.5);
      border-radius: 3px; padding: 1px 6px; cursor: pointer; font-size: 10px;
    }}
    .insp-empty {{
      text-align: center; padding: 30px 14px; color: var(--muted);
      border: 1px dashed var(--border); border-radius: 6px; line-height: 1.6;
    }}
    .insp-head {{
      display: flex; align-items: flex-start; justify-content: space-between; gap: 8px;
      margin-bottom: 10px;
    }}
    .insp-title {{ font-size: 15px; font-weight: 700; color: #f8fafc; line-height: 1.25; }}
    .copy-btn {{
      flex-shrink: 0; background: #142542; color: var(--cyan); border: 1px solid #2b4a75;
      border-radius: 4px; padding: 4px 9px; font-size: 11px; font-weight: 600; cursor: pointer;
    }}
    .copy-btn:hover {{ background: #1c345c; color: #f8fafc; }}
    .insp-tags {{ display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 10px; }}
    .tag {{
      font-family: var(--mono); font-size: 10.5px; padding: 2px 7px; border-radius: 3px;
      background: #13223b; color: #cbd5e1; border: 1px solid var(--border);
    }}
    .tag-axis-roll {{ border-color: #22d3ee; color: #67e8f9; }}
    .tag-axis-pitch {{ border-color: #f59e0b; color: #fcd34d; }}
    .tag-axis-yaw {{ border-color: #a78bfa; color: #ddd6fe; }}
    .tag-axis-brakes {{ border-color: #fb7185; color: #fda4af; }}
    .spec-grid {{
      display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: 12px;
    }}
    .spec-box {{
      background: #091120; border: 1px solid var(--border); border-radius: 4px; padding: 6px 8px;
    }}
    .spec-k {{ font-size: 9.5px; text-transform: uppercase; color: var(--muted); letter-spacing: 0.06em; }}
    .spec-v {{ font-family: var(--mono); font-size: 12px; font-weight: 700; color: #f1f5f9; margin-top: 2px; }}
    .insp-sec-title {{
      font-family: var(--mono); font-size: 10.5px; text-transform: uppercase;
      letter-spacing: 0.08em; color: var(--cyan); margin: 12px 0 6px;
      border-bottom: 1px solid var(--border); padding-bottom: 3px;
    }}
    .paw-list {{ margin: 0; padding-left: 16px; color: #e2e8f0; line-height: 1.5; }}
    .paw-list li {{ margin-bottom: 4px; }}
    .why-box {{
      background: #0b1629; border-left: 3px solid var(--cyan);
      padding: 8px 10px; border-radius: 0 4px 4px 0; color: #cbd5e1; line-height: 1.5;
    }}

    /* Parts List Browser */
    .parts-search {{
      width: 100%; background: #091120; color: #f1f5f9; border: 1px solid var(--border);
      border-radius: 4px; padding: 6px 9px; font-size: 12px; margin-bottom: 8px;
    }}
    .parts-search:focus {{ outline: none; border-color: var(--cyan); }}
    .cat-pills {{ display: flex; gap: 4px; flex-wrap: wrap; margin-bottom: 8px; }}
    .cat-pill {{
      background: #0e1a30; color: var(--muted); border: 1px solid var(--border);
      border-radius: 3px; padding: 2px 7px; font-size: 10.5px; cursor: pointer;
    }}
    .cat-pill.active {{ background: rgba(56, 189, 248, 0.16); color: var(--cyan); border-color: var(--cyan); }}
    .part-row {{
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      padding: 6px 8px; border-radius: 4px; border: 1px solid transparent;
      cursor: pointer; margin-bottom: 3px; background: #0b1425;
    }}
    .part-row:hover {{ border-color: var(--cyan); background: #10203a; }}
    .part-row.is-pinned {{ border-color: var(--amber); background: rgba(251, 191, 36, 0.10); }}
    .pr-left {{ display: flex; align-items: center; gap: 7px; min-width: 0; }}
    .pr-num {{
      font-family: var(--mono); font-size: 10px; font-weight: 700;
      width: 20px; height: 20px; border-radius: 50%; flex-shrink: 0;
      display: inline-flex; align-items: center; justify-content: center;
      background: #132542; color: var(--cyan); border: 1px solid #2b4a75;
    }}
    .pr-title {{ font-size: 12px; font-weight: 600; color: #f1f5f9; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
    .pr-meta {{ font-family: var(--mono); font-size: 10.5px; color: var(--muted); flex-shrink: 0; }}

    /* Checklist */
    .cl-progress-wrap {{ margin-bottom: 10px; }}
    .cl-progress-head {{
      display: flex; justify-content: space-between; align-items: center;
      font-family: var(--mono); font-size: 11px; color: var(--muted); margin-bottom: 4px;
    }}
    .cl-bar {{ height: 6px; background: #091120; border-radius: 3px; overflow: hidden; border: 1px solid var(--border); }}
    .cl-bar-fill {{ height: 100%; background: linear-gradient(90deg, #0ea5e9, #34d399); width: 0%; transition: width 0.2s ease; }}
    .cl-item {{
      display: flex; gap: 8px; align-items: flex-start;
      padding: 8px; margin-bottom: 6px; border-radius: 5px;
      background: #0b1425; border: 1px solid var(--border); cursor: pointer;
    }}
    .cl-item.checked {{ opacity: 0.65; border-color: rgba(52, 211, 153, 0.45); }}
    .cl-item input {{ margin-top: 2px; accent-color: var(--green); cursor: pointer; }}
    .cl-title {{ font-weight: 700; color: #f1f5f9; font-size: 12px; margin-bottom: 2px; }}
    .cl-item.checked .cl-title {{ text-decoration: line-through; color: var(--green); }}
    .cl-detail {{ font-size: 11.2px; color: var(--muted); line-height: 1.4; }}
    .cl-reset {{
      background: transparent; color: var(--muted); border: 1px solid var(--border);
      border-radius: 3px; padding: 2px 7px; font-size: 10.5px; cursor: pointer;
    }}
    .cl-reset:hover {{ color: #f8fafc; border-color: var(--coral); }}

    @media (max-width: 1100px) {{
      html, body {{ overflow: auto; height: auto; }}
      .app-shell {{ height: auto; }}
      .workspace {{ grid-template-columns: 1fr; }}
      .viewport-grid-sph {{ grid-template-columns: 1fr; grid-template-rows: auto; }}
      .viewport-card {{ min-height: 360px; }}
      .sidebar {{ border-left: none; border-top: 1px solid var(--border); max-height: 520px; }}
    }}
  </style>
</head>
<body>
  <div class="app-shell">
    <header class="top-header">
      <div class="title-block">
        <span class="badge-fac">{facility} BLUEPRINT</span>
        <span class="craft-name">{name}</span>
        <span class="craft-desig">{designation}</span>
        <span class="craft-sub">{subtitle}</span>
      </div>
      <div class="metrics-strip">
        <div class="metric-pill">
          <span class="metric-lbl">Wet / Dry Mass</span>
          <span class="metric-val">{metrics['wet_mass_t']:.2f}t / {metrics['dry_mass_t']:.2f}t</span>
        </div>
        <div class="metric-pill">
          <span class="metric-lbl">Fuel (LF)</span>
          <span class="metric-val">{metrics['fuel_mass_t']:.2f}t ({metrics['lf_units']:g})</span>
        </div>
        <div class="metric-pill">
          <span class="metric-lbl">Static SL TWR</span>
          <span class="metric-val metric-good">{metrics['twr_sl']:.2f} ({metrics['thrust_kn']:g} kN)</span>
        </div>
        <div class="metric-pill">
          <span class="metric-lbl">Wet → Dry CoM</span>
          <span class="metric-val {shift_cls}">{metrics['wet_com_m']:.2f}m → {metrics['dry_com_m']:.2f}m ({shift_str})</span>
        </div>
        <div class="metric-pill">
          <span class="metric-lbl">Static Margin</span>
          <span class="metric-val">{sm_str}</span>
        </div>
        <div class="metric-pill">
          <span class="metric-lbl">Parts / Cost</span>
          <span class="metric-val">{metrics['part_count']} / ${metrics['total_cost']:,}</span>
        </div>
      </div>
    </header>

    <div class="toolbar">
      <div class="toggle-group">
        <span class="toggle-label">Layers</span>
        <button type="button" class="layer-btn active" id="btn-com"><span class="dot"></span>CoM / CoL</button>
        <button type="button" class="layer-btn" id="btn-axes"><span class="dot"></span>Control Axes</button>
        <button type="button" class="layer-btn" id="btn-xray"><span class="dot"></span>Cargo X-Ray</button>
        <button type="button" class="layer-btn active" id="btn-dims"><span class="dot"></span>Dimensions</button>
        <button type="button" class="layer-btn active" id="btn-callouts"><span class="dot"></span>Callouts</button>
        <div class="axis-legend" id="axis-legend">
          <span class="ax-chip"><span class="ax-sw" style="background:#22d3ee"></span>Roll</span>
          <span class="ax-chip"><span class="ax-sw" style="background:#f59e0b"></span>Pitch</span>
          <span class="ax-chip"><span class="ax-sw" style="background:#a78bfa"></span>Yaw</span>
          <span class="ax-chip"><span class="ax-sw" style="background:#fb7185"></span>Brakes</span>
        </div>
      </div>
      <div class="toggle-group">
        <button type="button" class="export-btn" id="btn-export">Export SVG</button>
      </div>
    </div>

    <main class="workspace" id="workspace">
      <div class="{grid_cls}" id="vp-grid">
{chr(10).join(view_cards_html)}
      </div>

      <aside class="sidebar">
        <div class="sb-tabs">
          <button type="button" class="sb-tab active" data-tab="inspector">Inspector</button>
          <button type="button" class="sb-tab" data-tab="parts">Parts ({metrics['distinct_entries']})</button>
          <button type="button" class="sb-tab" data-tab="checklist">Checklist</button>
        </div>

        <div class="sb-pane active" id="pane-inspector">
          <div class="pin-banner" id="pin-banner">
            <span>PINNED • Click canvas or Esc to unpin</span>
            <button type="button" class="unpin-btn" id="btn-unpin">Unpin</button>
          </div>
          <div id="inspector-body">
            <div class="insp-empty">
              Hover any part across any view to inspect exact {facility} part titles, mass, fuel fill, and PAW tweaks.<br/><br/>
              Click a part to <strong>pin</strong> it in place, or toggle <strong>Cargo X-Ray</strong> / <strong>Control Axes</strong> above.
            </div>
          </div>
        </div>

        <div class="sb-pane" id="pane-parts">
          <input type="text" class="parts-search" id="parts-search" placeholder="Filter parts by title, category, or tweak..."/>
          <div class="cat-pills" id="cat-pills"></div>
          <div id="parts-list"></div>
        </div>

        <div class="sb-pane" id="pane-checklist">
          <div class="cl-progress-wrap">
            <div class="cl-progress-head">
              <span id="cl-count">0 / 0 completed</span>
              <button type="button" class="cl-reset" id="cl-reset">Reset</button>
            </div>
            <div class="cl-bar"><div class="cl-bar-fill" id="cl-bar-fill"></div></div>
          </div>
          <div id="checklist-items"></div>
        </div>
      </aside>
    </main>
  </div>

  <script>
  (function() {{
    "use strict";
    const PARTS = {parts_payload};
    const CHECKLIST = {checklist_payload};
    const META = {meta_payload};

    const partMap = Object.create(null);
    PARTS.forEach(function(p) {{ partMap[p.id] = p; }});

    let pinnedId = null;
    let hoveredId = null;
    let activeCat = "All";

    const workspace = document.getElementById("workspace");
    const inspectorBody = document.getElementById("inspector-body");
    const pinBanner = document.getElementById("pin-banner");
    const partsListEl = document.getElementById("parts-list");
    const partsSearch = document.getElementById("parts-search");
    const catPillsEl = document.getElementById("cat-pills");

    function escHtml(s) {{
      return String(s == null ? "" : s)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }}

    function syncHighlights() {{
      document.querySelectorAll("[data-part-id]").forEach(function(el) {{
        const pid = el.getAttribute("data-part-id");
        el.classList.toggle("is-hovered", pid === hoveredId && pid !== pinnedId);
        el.classList.toggle("is-pinned", pid === pinnedId);
      }});
    }}

    function renderInspector(partId) {{
      const p = partMap[partId];
      pinBanner.classList.toggle("visible", pinnedId !== null && partId === pinnedId);
      if (!p) {{
        inspectorBody.innerHTML =
          '<div class="insp-empty">Hover any part across any view to inspect exact ' +
          'part titles, mass, fuel fill, and PAW tweaks.<br/><br/>Click a part to ' +
          '<strong>pin</strong> it in place.</div>';
        return;
      }}
      const cnt = Number(p.count || 1);
      const dryUnit = Number(p.dry_mass_t || 0);
      const fuelUnit = Number(p.fuel_mass_t || 0);
      const wetTot = (dryUnit + fuelUnit) * cnt;
      const dryTot = dryUnit * cnt;
      const costTot = Math.round(Number(p.cost || 0) * cnt);
      const axis = p.control_axis;
      const axisTag = axis
        ? '<span class="tag tag-axis-' + escHtml(axis) + '">AXIS: ' + escHtml(axis.toUpperCase()) + '</span>'
        : '';
      const tweaks = (p.paw_tweaks || []).map(function(t) {{
        return '<li>' + escHtml(t) + '</li>';
      }}).join("");

      inspectorBody.innerHTML =
        '<div class="insp-head">' +
          '<div class="insp-title">' + escHtml(p.title) + '</div>' +
          '<button type="button" class="copy-btn" id="btn-copy-title">Copy Title</button>' +
        '</div>' +
        '<div class="insp-tags">' +
          (p.callout != null ? '<span class="tag">#' + escHtml(p.callout) + '</span>' : '') +
          '<span class="tag">' + escHtml(p.category || "Part") + '</span>' +
          '<span class="tag">' + escHtml(p.symmetry || (cnt + "×")) + '</span>' +
          (p.tech_node ? '<span class="tag">' + escHtml(p.tech_node) + '</span>' : '') +
          axisTag +
        '</div>' +
        '<div class="spec-grid">' +
          '<div class="spec-box"><div class="spec-k">Total Wet / Dry</div>' +
            '<div class="spec-v">' + wetTot.toFixed(3) + 't / ' + dryTot.toFixed(3) + 't</div></div>' +
          '<div class="spec-box"><div class="spec-k">Unit Mass (×' + cnt + ')</div>' +
            '<div class="spec-v">' + (dryUnit + fuelUnit).toFixed(3) + 't ea</div></div>' +
          '<div class="spec-box"><div class="spec-k">Fuel / Resource Fill</div>' +
            '<div class="spec-v">' + escHtml(p.fuel_config || "None") + '</div></div>' +
          '<div class="spec-box"><div class="spec-k">Station / Cost</div>' +
            '<div class="spec-v">x=' + Number(p.x_com_m || 0).toFixed(2) + 'm • $' + costTot.toLocaleString() + '</div></div>' +
        '</div>' +
        '<div class="insp-sec-title">Exact PAW Tweaks &amp; Placement</div>' +
        '<ul class="paw-list">' + (tweaks || '<li>Default SPH configuration</li>') + '</ul>' +
        '<div class="insp-sec-title">Engineering Rationale</div>' +
        '<div class="why-box">' + escHtml(p.why || "") + '</div>';

      const copyBtn = document.getElementById("btn-copy-title");
      if (copyBtn) {{
        copyBtn.addEventListener("click", function() {{
          if (navigator.clipboard && navigator.clipboard.writeText) {{
            navigator.clipboard.writeText(p.title).then(function() {{
              copyBtn.textContent = "Copied";
              setTimeout(function() {{ copyBtn.textContent = "Copy Title"; }}, 1200);
            }});
          }} else {{
            const ta = document.createElement("textarea");
            ta.value = p.title;
            document.body.appendChild(ta);
            ta.select();
            document.execCommand("copy");
            document.body.removeChild(ta);
            copyBtn.textContent = "Copied";
            setTimeout(function() {{ copyBtn.textContent = "Copy Title"; }}, 1200);
          }}
        }});
      }}
    }}

    function switchTab(tabName) {{
      document.querySelectorAll(".sb-tab").forEach(function(btn) {{
        btn.classList.toggle("active", btn.getAttribute("data-tab") === tabName);
      }});
      document.querySelectorAll(".sb-pane").forEach(function(pane) {{
        pane.classList.toggle("active", pane.id === "pane-" + tabName);
      }});
    }}

    document.querySelectorAll(".sb-tab").forEach(function(btn) {{
      btn.addEventListener("click", function() {{ switchTab(btn.getAttribute("data-tab")); }});
    }});

    // Bind synchronized SVG hover & click events
    function bindPartEvents(el) {{
      const pid = el.getAttribute("data-part-id");
      if (!pid || !partMap[pid]) return;
      el.addEventListener("mouseenter", function() {{
        hoveredId = pid;
        syncHighlights();
        if (!pinnedId) renderInspector(pid);
      }});
      el.addEventListener("mouseleave", function() {{
        if (hoveredId === pid) hoveredId = null;
        syncHighlights();
        if (!pinnedId) renderInspector(null);
      }});
      el.addEventListener("click", function(ev) {{
        ev.stopPropagation();
        pinnedId = (pinnedId === pid) ? null : pid;
        syncHighlights();
        renderInspector(pinnedId || hoveredId);
        if (pinnedId) switchTab("inspector");
      }});
    }}

    document.querySelectorAll(".bp-svg [data-part-id]").forEach(bindPartEvents);

    // Unpin on background canvas click or Esc
    document.querySelectorAll(".vp-body").forEach(function(el) {{
      el.addEventListener("click", function() {{
        if (pinnedId) {{
          pinnedId = null;
          syncHighlights();
          renderInspector(hoveredId);
        }}
      }});
    }});
    document.getElementById("btn-unpin").addEventListener("click", function() {{
      pinnedId = null;
      syncHighlights();
      renderInspector(null);
    }});
    document.addEventListener("keydown", function(ev) {{
      if (ev.key === "Escape" && pinnedId) {{
        pinnedId = null;
        syncHighlights();
        renderInspector(hoveredId);
      }}
    }});

    // Layer Toggle Buttons
    function bindToggle(btnId, clsName, invert, onChange) {{
      const btn = document.getElementById(btnId);
      if (!btn) return;
      btn.addEventListener("click", function() {{
        const nowActive = btn.classList.toggle("active");
        workspace.classList.toggle(clsName, invert ? !nowActive : nowActive);
        if (onChange) onChange(nowActive);
      }});
    }}
    bindToggle("btn-com", "hide-com", true);
    bindToggle("btn-dims", "hide-dims", true);
    bindToggle("btn-callouts", "hide-callouts", true);
    bindToggle("btn-xray", "xray-on", false);
    bindToggle("btn-axes", "axes-on", false, function(active) {{
      document.getElementById("axis-legend").classList.toggle("visible", active);
    }});

    // Expand / Restore single viewport
    const vpGrid = document.getElementById("vp-grid");
    document.querySelectorAll(".vp-expand-btn").forEach(function(btn) {{
      btn.addEventListener("click", function() {{
        const card = btn.closest(".viewport-card");
        const expanding = !card.classList.contains("is-expanded");
        document.querySelectorAll(".viewport-card").forEach(function(c) {{ c.classList.remove("is-expanded"); }});
        vpGrid.classList.toggle("expanded-mode", expanding);
        if (expanding) card.classList.add("is-expanded");
      }});
    }});

    // Parts Browser & Filter
    const cats = ["All"];
    PARTS.forEach(function(p) {{
      if (p.category && cats.indexOf(p.category) === -1) cats.push(p.category);
    }});
    cats.forEach(function(cat) {{
      const pill = document.createElement("button");
      pill.type = "button";
      pill.className = "cat-pill" + (cat === "All" ? " active" : "");
      pill.textContent = cat;
      pill.addEventListener("click", function() {{
        activeCat = cat;
        catPillsEl.querySelectorAll(".cat-pill").forEach(function(b) {{
          b.classList.toggle("active", b.textContent === cat);
        }});
        renderPartsList();
      }});
      catPillsEl.appendChild(pill);
    }});

    function renderPartsList() {{
      const q = (partsSearch.value || "").trim().toLowerCase();
      partsListEl.innerHTML = "";
      PARTS.forEach(function(p) {{
        if (activeCat !== "All" && p.category !== activeCat) return;
        const hay = (p.title + " " + p.category + " " + (p.paw_tweaks || []).join(" ")).toLowerCase();
        if (q && hay.indexOf(q) === -1) return;
        const row = document.createElement("div");
        row.className = "part-row" + (p.id === pinnedId ? " is-pinned" : "");
        row.setAttribute("data-part-id", p.id);
        const wet = ((Number(p.dry_mass_t || 0) + Number(p.fuel_mass_t || 0)) * Number(p.count || 1)).toFixed(3);
        row.innerHTML =
          '<div class="pr-left">' +
            '<span class="pr-num">' + escHtml(p.callout != null ? p.callout : "•") + '</span>' +
            '<span class="pr-title">' + escHtml(p.title) + '</span>' +
          '</div>' +
          '<span class="pr-meta">' + escHtml(p.symmetry || (p.count + "×")) + ' • ' + wet + 't</span>';
        row.addEventListener("mouseenter", function() {{
          hoveredId = p.id;
          syncHighlights();
        }});
        row.addEventListener("mouseleave", function() {{
          if (hoveredId === p.id) hoveredId = null;
          syncHighlights();
        }});
        row.addEventListener("click", function() {{
          pinnedId = p.id;
          syncHighlights();
          renderInspector(p.id);
          switchTab("inspector");
        }});
        partsListEl.appendChild(row);
      }});
    }}
    partsSearch.addEventListener("input", renderPartsList);
    renderPartsList();

    // Persistent Build Checklist (localStorage)
    const storageKey = "oops_blueprint_checklist_" + META.id;
    let checkedState = {{}};
    try {{
      checkedState = JSON.parse(localStorage.getItem(storageKey) || "{{}}") || {{}};
    }} catch (e) {{
      checkedState = {{}};
    }}

    function saveChecklist() {{
      try {{ localStorage.setItem(storageKey, JSON.stringify(checkedState)); }} catch (e) {{}}
    }}

    function renderChecklist() {{
      const wrap = document.getElementById("checklist-items");
      wrap.innerHTML = "";
      let done = 0;
      CHECKLIST.forEach(function(item, idx) {{
        const key = item.id || ("step_" + idx);
        const isDone = Boolean(checkedState[key]);
        if (isDone) done += 1;
        const lbl = document.createElement("label");
        lbl.className = "cl-item" + (isDone ? " checked" : "");
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = isDone;
        cb.addEventListener("change", function() {{
          checkedState[key] = cb.checked;
          saveChecklist();
          renderChecklist();
        }});
        const body = document.createElement("div");
        body.innerHTML =
          '<div class="cl-title">' + (idx + 1) + '. ' + escHtml(item.title) + '</div>' +
          '<div class="cl-detail">' + escHtml(item.detail) + '</div>';
        lbl.appendChild(cb);
        lbl.appendChild(body);
        wrap.appendChild(lbl);
      }});
      const total = CHECKLIST.length;
      document.getElementById("cl-count").textContent = done + " / " + total + " completed";
      const pct = total > 0 ? Math.round((done / total) * 100) : 0;
      document.getElementById("cl-bar-fill").style.width = pct + "%";
    }}

    document.getElementById("cl-reset").addEventListener("click", function() {{
      checkedState = {{}};
      saveChecklist();
      renderChecklist();
    }});
    renderChecklist();

    // Standalone Composite SVG Export
    document.getElementById("btn-export").addEventListener("click", function() {{
      const svgs = Array.from(document.querySelectorAll(".bp-svg"));
      const W = 1600, H = 1040;
      const slots = [
        {{ x: 20,  y: 78,  w: 880, h: 460 }},
        {{ x: 920, y: 78,  w: 660, h: 460 }},
        {{ x: 20,  y: 558, w: 880, h: 460 }},
        {{ x: 920, y: 558, w: 660, h: 460 }}
      ];
      let inner = '<rect x="0" y="0" width="' + W + '" height="' + H + '" fill="#070d19"/>';
      inner += '<rect x="16" y="14" width="' + (W - 32) + '" height="50" rx="5" fill="#0d1628" stroke="#1e3354"/>';
      inner += '<text x="32" y="44" fill="#f8fafc" font-size="20" font-weight="700" font-family="ui-monospace, monospace">' +
        escHtml(META.name + " (" + META.designation + ")") + '</text>';
      const m = META.metrics;
      inner += '<text x="' + (W - 32) + '" y="44" fill="#7dd3fc" font-size="13" text-anchor="end" font-family="ui-monospace, monospace">' +
        escHtml("Wet " + m.wet_mass_t.toFixed(2) + "t | Dry " + m.dry_mass_t.toFixed(2) + "t | TWR " + m.twr_sl.toFixed(2) +
        " | CoM Shift " + (m.com_shift_cm >= 0 ? "+" : "") + m.com_shift_cm.toFixed(1) + "cm") + '</text>';

      svgs.forEach(function(svgEl, i) {{
        const slot = slots[i] || slots[0];
        const card = svgEl.closest(".viewport-card");
        const title = card ? card.querySelector(".vp-title").textContent : ("VIEW " + (i + 1));
        inner += '<rect x="' + slot.x + '" y="' + slot.y + '" width="' + slot.w + '" height="' + slot.h + '" rx="5" fill="#0b1324" stroke="#1e3354"/>';
        inner += '<text x="' + (slot.x + 12) + '" y="' + (slot.y + 20) + '" fill="#38bdf8" font-size="12" font-weight="700" font-family="ui-monospace, monospace">' + escHtml(title) + '</text>';
        const clone = svgEl.cloneNode(true);
        clone.setAttribute("x", String(slot.x + 6));
        clone.setAttribute("y", String(slot.y + 26));
        clone.setAttribute("width", String(slot.w - 12));
        clone.setAttribute("height", String(slot.h - 32));
        inner += clone.outerHTML;
      }});

      const styleBlock = '<style>' +
        (workspace.classList.contains("hide-com") ? '.layer-com{{display:none;}}' : '') +
        (workspace.classList.contains("hide-dims") ? '.layer-dimensions{{display:none;}}' : '') +
        (workspace.classList.contains("hide-callouts") ? '.layer-callouts{{display:none;}}' : '') +
        (workspace.classList.contains("xray-on")
          ? '.cargo-shell .cargo-door-panels{{opacity:0.14;}}.cargo-internal{{opacity:1;}}'
          : '.cargo-internal{{opacity:0;}}') +
        (workspace.classList.contains("axes-on")
          ? '.part-group[data-axis="roll"] .ctrl-surface{{fill:rgba(34,211,238,0.58);stroke:#22d3ee;}}' +
            '.part-group[data-axis="pitch"] .ctrl-surface{{fill:rgba(245,158,11,0.58);stroke:#f59e0b;}}' +
            '.part-group[data-axis="yaw"] .ctrl-surface{{fill:rgba(167,139,250,0.58);stroke:#a78bfa;}}' +
            '.part-group[data-axis="brakes"] .ctrl-surface{{fill:rgba(251,113,133,0.58);stroke:#fb7185;}}'
          : '') +
        '</style>';

      const composite = '<?xml version="1.0" encoding="UTF-8"?>\\n' +
        '<svg xmlns="http://www.w3.org/2000/svg" width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '">' +
        styleBlock + inner + '</svg>';

      const blob = new Blob([composite], {{ type: "image/svg+xml;charset=utf-8" }});
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = META.id + "_blueprint.svg";
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      setTimeout(function() {{ URL.revokeObjectURL(url); }}, 1000);
    }});
  }})();
  </script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Verification & CLI Entry Point
# ---------------------------------------------------------------------------


def _check_js_syntax(script_text: str) -> list[str]:
    """Basic lexer sanity check: balanced (), [], {} and no raw newlines in quotes."""
    errs: list[str] = []
    stack: list[tuple[str, int]] = []
    pairs = {"(": ")", "[": "]", "{": "}"}
    closers = {")", "]", "}"}
    i = 0
    n = len(script_text)
    line = 1
    in_str: str | None = None
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = script_text[i]
        nxt = script_text[i + 1] if i + 1 < n else ""
        if ch == "\n":
            if in_str in ("'", '"'):
                errs.append(f"JS line {line}: unescaped newline inside {in_str} string")
                in_str = None
            in_line_comment = False
            line += 1
            i += 1
            continue
        if in_line_comment:
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
            else:
                i += 1
            continue
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch == "/":
            # Skip JS regex literal like /"/g when preceded by operator/delimiter
            prev = script_text[:i].rstrip()
            if not prev or prev[-1] in "(,=:[!&|?;{}":
                j = i + 1
                while j < n and script_text[j] not in ("\n", "/"):
                    if script_text[j] == "\\":
                        j += 2
                        continue
                    j += 1
                if j < n and script_text[j] == "/":
                    i = j + 1
                    while i < n and script_text[i].isalpha():
                        i += 1
                    continue
        if ch in ("'", '"', "`"):
            in_str = ch
            i += 1
            continue
        if ch in pairs:
            stack.append((pairs[ch], line))
        elif ch in closers:
            if not stack or stack[-1][0] != ch:
                errs.append(f"JS line {line}: unmatched '{ch}'")
            else:
                stack.pop()
        i += 1

    if in_str:
        errs.append(f"JS EOF: unterminated string ({in_str})")
    for expected, open_line in stack:
        errs.append(f"JS line {open_line}: unclosed delimiter expecting '{expected}'")
    return errs


def verify_html(spec: dict[str, Any], html_doc: str) -> dict[str, Any]:
    """Validate all embedded SVGs (XML, viewBox, NaN, part IDs, shape counts) and JS."""
    errors: list[str] = []
    html_no_scripts = re.sub(r"<script\b[^>]*>.*?</script>", "", html_doc, flags=re.S)
    svg_blocks = re.findall(r"<svg\b[^>]*>.*?</svg>", html_no_scripts, flags=re.S)
    if not svg_blocks:
        errors.append("No <svg> elements found in generated HTML")

    shape_tags = {"polygon", "path", "rect", "circle", "ellipse", "line"}
    total_shapes = 0
    geom_shapes = 0
    rendered_part_ids: set[str] = set()
    per_view_counts: dict[str, int] = {}

    for idx, block in enumerate(svg_blocks):
        try:
            root = ET.fromstring(block)
        except ET.ParseError as exc:
            errors.append(f"SVG #{idx + 1} XML parse error: {exc}")
            continue

        svg_id = root.attrib.get("id", f"svg_{idx + 1}")
        vb = root.attrib.get("viewBox", "")
        vb_parts = vb.split()
        if len(vb_parts) != 4:
            errors.append(f"{svg_id}: invalid viewBox '{vb}'")
        else:
            try:
                vals = [float(v) for v in vb_parts]
                if any(math.isnan(v) or math.isinf(v) for v in vals) or vals[2] <= 0 or vals[3] <= 0:
                    errors.append(f"{svg_id}: non-positive or NaN viewBox '{vb}'")
            except ValueError:
                errors.append(f"{svg_id}: non-numeric viewBox '{vb}'")

        view_shapes = 0
        for el in root.iter():
            tag = el.tag.split("}")[-1]
            if tag in shape_tags:
                total_shapes += 1
                view_shapes += 1
            pid = el.attrib.get("data-part-id")
            if pid:
                rendered_part_ids.add(pid)
            for attr_k, attr_v in el.attrib.items():
                low = attr_v.lower()
                if "nan" in low or "none" == low and attr_k in ("x", "y", "cx", "cy", "r", "width", "height", "points", "d"):
                    errors.append(f"{svg_id}: suspicious attribute {attr_k}='{attr_v}' on <{tag}>")

        # Count geometry-layer shapes specifically
        for g in root.iter():
            if g.tag.split("}")[-1] == "g" and g.attrib.get("class") == "layer-geometry":
                for sub in g.iter():
                    if sub.tag.split("}")[-1] in shape_tags:
                        geom_shapes += 1

        per_view_counts[svg_id] = view_shapes

    expected_ids = {p["id"] for p in spec.get("parts", [])}
    missing_ids = sorted(expected_ids - rendered_part_ids)
    if missing_ids:
        errors.append(f"Missing data-part-id in SVGs for spec parts: {', '.join(missing_ids)}")

    scripts = re.findall(r"<script\b[^>]*>(.*?)</script>", html_doc, flags=re.S)
    if not scripts:
        errors.append("No <script> block found in generated HTML")
    for s_idx, sc in enumerate(scripts):
        for js_err in _check_js_syntax(sc):
            errors.append(f"Script #{s_idx + 1}: {js_err}")

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "svg_count": len(svg_blocks),
        "total_shapes": total_shapes,
        "geometry_shapes": geom_shapes,
        "per_view_shapes": per_view_counts,
        "parts_rendered": len(rendered_part_ids & expected_ids),
        "parts_expected": len(expected_ids),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate an interactive multi-polygon SVG aerospace blueprint HTML from a JSON craft spec."
    )
    parser.add_argument("spec", type=Path, help="Path to craft blueprint JSON specification")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output HTML path (defaults to replacing .json with .html)",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Validate generated XML/SVG well-formedness, part coverage, shape counts, and JS syntax",
    )
    args = parser.parse_args()

    spec_path: Path = args.spec
    if not spec_path.is_file():
        print(f"ERROR: Spec file not found: {spec_path}", file=sys.stderr)
        return 1

    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: Failed to parse {spec_path}: {exc}", file=sys.stderr)
        return 1

    out_path = args.out if args.out is not None else spec_path.with_suffix(".html")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    metrics = compute_metrics(spec)
    html_doc = render_html(spec)
    out_path.write_text(html_doc, encoding="utf-8")

    print(
        f"Generated {out_path} ({spec.get('name', 'Craft')} | {spec.get('mode', 'sph').upper()} | "
        f"Wet {metrics['wet_mass_t']:.3f}t, Dry {metrics['dry_mass_t']:.3f}t, "
        f"SL TWR {metrics['twr_sl']:.2f}, CoM {metrics['wet_com_m']:.3f}m -> {metrics['dry_com_m']:.3f}m "
        f"({metrics['com_shift_cm']:+.1f}cm), {metrics['part_count']} parts)"
    )

    if args.verify:
        report = verify_html(spec, html_doc)
        per_v = ", ".join(f"{k}={v}" for k, v in report["per_view_shapes"].items())
        print(
            f"Verified: {report['svg_count']} SVGs | {report['total_shapes']} total SVG primitives "
            f"({report['geometry_shapes']} craft geometry | {per_v}) | "
            f"parts {report['parts_rendered']}/{report['parts_expected']} rendered"
        )
        if not report["ok"]:
            for err in report["errors"]:
                print(f"VERIFY ERROR: {err}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
