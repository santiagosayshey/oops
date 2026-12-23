#!/usr/bin/env python3
"""Pure-Python KSP .mu binary mesh parser and ModuleManager.ConfigCache part indexer.

Parses Unity/KSP .mu model files (magic 76543, versions 0-4) using stdlib only,
composes hierarchical node transforms + MODEL{} transforms + rescaleFactor,
and converts Unity Left-Handed coordinates into Three.js Right-Handed coordinates.

Coordinate convention (Unity LH -> Three.js RH):
    Reflection matrix S = diag(1, 1, -1):
      - Position:   (x, y, z)      -> (x, y, -z)
      - Normal:     (nx, ny, nz)   -> (nx, ny, -nz)
      - Quaternion: (qx, qy, qz, w) -> (-qx, -qy, qz, w)
      - Triangles:  (i0, i1, i2)   -> (i0, i2, i1)  (reversed once more if node scale det < 0)
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import math
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.parts import KSP_ROOT, MM_CACHE, RESOURCE_DENSITY, _extract_subblocks, _parse_curve_value, norm_name

GAMEDATA_DIR = KSP_ROOT / "GameData"
PART_DATABASE = KSP_ROOT / "PartDatabase.cfg"
STUDIO_INDEX_CACHE = ROOT / "logs/studio_part_index.json"
STUDIO_INDEX_SCHEMA = 13

MU_MAGIC = 76543

# Taniwha io_object_mu EntryType constants
ET_CHILD_TRANSFORM_START = 0
ET_CHILD_TRANSFORM_END = 1
ET_ANIMATION = 2
ET_MESH_COLLIDER = 3
ET_SPHERE_COLLIDER = 4
ET_CAPSULE_COLLIDER = 5
ET_BOX_COLLIDER = 6
ET_MESH_FILTER = 7
ET_MESH_RENDERER = 8
ET_SKINNED_MESH_RENDERER = 9
ET_MATERIALS = 10
ET_MATERIAL = 11
ET_TEXTURES = 12
ET_MESH_START = 13
ET_MESH_VERTS = 14
ET_MESH_UV = 15
ET_MESH_UV2 = 16
ET_MESH_NORMALS = 17
ET_MESH_TANGENTS = 18
ET_MESH_TRIANGLES = 19
ET_MESH_BONEWEIGHTS = 20
ET_MESH_BINDPOSES = 21
ET_MESH_END = 22
ET_LIGHT = 23
ET_TAG_AND_LAYER = 24
ET_MESH_COLLIDER2 = 25
ET_SPHERE_COLLIDER2 = 26
ET_CAPSULE_COLLIDER2 = 27
ET_BOX_COLLIDER2 = 28
ET_WHEEL_COLLIDER = 29
ET_CAMERA = 30
ET_PARTICLES = 31
ET_MESH_VERTEX_COLORS = 32

# Pre-v4 material property layouts (Taniwha io_object_mu MuMaterial.read)
# Property kinds: 'c' = 4 floats (Color), 'f' = 1 float, 't' = tex (int32 + 4 floats)
_MAT_V3_LAYOUTS: dict[int, tuple[str, ...]] = {
    1: ("t",),                                  # KSP/Diffuse
    2: ("t", "c", "f"),                         # KSP/Specular
    3: ("t", "t"),                              # KSP/Bumped
    4: ("t", "t", "c", "f"),                    # KSP/Bumped Specular
    5: ("t", "t", "c"),                         # KSP/Emissive/Diffuse
    6: ("t", "c", "f", "t", "c"),               # KSP/Emissive/Specular
    7: ("t", "t", "c", "f", "t", "c"),          # KSP/Emissive/Bumped Specular
    8: ("t", "f"),                              # KSP/Alpha/Cutoff
    9: ("t", "t", "f"),                         # KSP/Alpha/Cutoff Bumped
    10: ("t",),                                 # KSP/Alpha/Translucent
    11: ("t", "c", "f"),                        # KSP/Alpha/Translucent Specular
    12: ("t", "c"),                             # KSP/Alpha/Unlit Transparent
    13: ("t", "c"),                             # KSP/Unlit
    14: ("t", "c", "f"),                        # KSP/Particles/Alpha Blended
    15: ("t", "c", "f"),                        # KSP/Particles/Additive
    16: ("t", "t", "c", "f", "c", "f"),         # KSP/Bumped Specular (Mapped)
}

_SKIP_NAME_RE = re.compile(
    r"(?:^|_)(?:col|coll|collider|collision|trigger|depthmask|mask|flag|flags|flagtransform|"
    r"flagquad|flagdecal|flagmesh|decal|fx|exhaust|smoke|flame|thrusttransform|"
    r"wheelcollider|bounds|dragcube|busted|wheelbusted|icondummy|fairingicondummy|"
    r"flare|halo|lightcone|lightbeam|spotlightcone|glare)(?:$|_|\d)|"
    r"collider|depthmask|flagtransform|flagquad|wheelbusted|icondummy",
    re.I,
)
_SHROUD_NAME_RE = re.compile(
    r"(?:enginefairing|heatshield\w*fairing|^shroud(?:\d|white|orange|metal|spark|compact|tall|short)?)",
    re.I,
)
_TRUSS_NAME_RE = re.compile(
    r"(?:^(?:truss|cap)\d+$|^autotruss$|^hider$)",
    re.I,
)
_COVER_NAME_RE = re.compile(
    r"(?:door|hatch|lid|baydoor|shell|petal)",
    re.I,
)


class MuParseError(Exception):
    """Raised when a .mu binary file cannot be parsed cleanly."""


# ---------------------------------------------------------------------------
# 3D Vector, Quaternion, and Matrix Math (pure Python stdlib)
# ---------------------------------------------------------------------------

Vec3 = tuple[float, float, float]
Quat = tuple[float, float, float, float]  # (x, y, z, w)
Mat4 = tuple[
    tuple[float, float, float, float],
    tuple[float, float, float, float],
    tuple[float, float, float, float],
    tuple[float, float, float, float],
]

MAT4_IDENTITY: Mat4 = (
    (1.0, 0.0, 0.0, 0.0),
    (0.0, 1.0, 0.0, 0.0),
    (0.0, 0.0, 1.0, 0.0),
    (0.0, 0.0, 0.0, 1.0),
)


def quat_normalize(q: Quat) -> Quat:
    n = math.sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3])
    if n < 1e-12:
        return (0.0, 0.0, 0.0, 1.0)
    inv = 1.0 / n
    return (q[0] * inv, q[1] * inv, q[2] * inv, q[3] * inv)


def quat_mul(a: Quat, b: Quat) -> Quat:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def quat_from_axis_angle(axis: Vec3, deg: float) -> Quat:
    ax, ay, az = axis
    ln = math.sqrt(ax * ax + ay * ay + az * az)
    if ln < 1e-12:
        return (0.0, 0.0, 0.0, 1.0)
    half = math.radians(deg) * 0.5
    s = math.sin(half) / ln
    return (ax * s, ay * s, az * s, math.cos(half))


def unity_euler_to_quat(rx_deg: float, ry_deg: float, rz_deg: float) -> Quat:
    """Unity Quaternion.Euler(x, y, z) applies Z, then X, then Y: q = qy * qx * qz."""
    qx = quat_from_axis_angle((1.0, 0.0, 0.0), rx_deg)
    qy = quat_from_axis_angle((0.0, 1.0, 0.0), ry_deg)
    qz = quat_from_axis_angle((0.0, 0.0, 1.0), rz_deg)
    return quat_normalize(quat_mul(qy, quat_mul(qx, qz)))


def quat_rotate_vec(q: Quat, v: Vec3) -> Vec3:
    qx, qy, qz, qw = q
    vx, vy, vz = v
    # t = 2 * cross(q.xyz, v)
    tx = 2.0 * (qy * vz - qz * vy)
    ty = 2.0 * (qz * vx - qx * vz)
    tz = 2.0 * (qx * vy - qy * vx)
    # v' = v + qw * t + cross(q.xyz, t)
    return (
        vx + qw * tx + (qy * tz - qz * ty),
        vy + qw * ty + (qz * tx - qx * tz),
        vz + qw * tz + (qx * ty - qy * tx),
    )


def unity_pos_to_three(pos: Vec3 | list[float]) -> list[float]:
    """Convert Unity LH position (x, y, z) to Three.js RH (x, y, -z)."""
    return [round(float(pos[0]), 5), round(float(pos[1]), 5), round(-float(pos[2]), 5)]


def unity_rot_to_three(rot: Quat | list[float]) -> list[float]:
    """Convert Unity LH quaternion (x, y, z, w) to Three.js RH (-x, -y, z, w)."""
    q = quat_normalize((float(rot[0]), float(rot[1]), float(rot[2]), float(rot[3])))
    return [round(-q[0], 6), round(-q[1], 6), round(q[2], 6), round(q[3], 6)]


def unity_euler_to_three_quat(rx_deg: float, ry_deg: float, rz_deg: float) -> list[float]:
    """Convert Unity LH Euler angles (deg) directly to Three.js RH quaternion [x, y, z, w]."""
    return unity_rot_to_three(unity_euler_to_quat(rx_deg, ry_deg, rz_deg))


def mat4_from_trs(pos: Vec3, rot: Quat, scale: Vec3) -> Mat4:
    """Build 4x4 row-major TRS matrix M = T(pos) * R(rot) * S(scale)."""
    qx, qy, qz, qw = quat_normalize(rot)
    sx, sy, sz = scale
    xx, yy, zz = qx * qx, qy * qy, qz * qz
    xy, xz, yz = qx * qy, qx * qz, qy * qz
    wx, wy, wz = qw * qx, qw * qy, qw * qz

    r00 = (1.0 - 2.0 * (yy + zz)) * sx
    r01 = (2.0 * (xy - wz)) * sy
    r02 = (2.0 * (xz + wy)) * sz
    r10 = (2.0 * (xy + wz)) * sx
    r11 = (1.0 - 2.0 * (xx + zz)) * sy
    r12 = (2.0 * (yz - wx)) * sz
    r20 = (2.0 * (xz - wy)) * sx
    r21 = (2.0 * (yz + wx)) * sy
    r22 = (1.0 - 2.0 * (xx + yy)) * sz

    return (
        (r00, r01, r02, pos[0]),
        (r10, r11, r12, pos[1]),
        (r20, r21, r22, pos[2]),
        (0.0, 0.0, 0.0, 1.0),
    )


def mat4_mul(a: Mat4, b: Mat4) -> Mat4:
    return tuple(
        tuple(
            a[r][0] * b[0][c]
            + a[r][1] * b[1][c]
            + a[r][2] * b[2][c]
            + a[r][3] * b[3][c]
            for c in range(4)
        )
        for r in range(4)
    )  # type: ignore[return-value]


def mat4_det3(m: Mat4) -> float:
    return (
        m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
        - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
        + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])
    )


def mat4_normal_mat3(m: Mat4) -> tuple[Vec3, Vec3, Vec3]:
    """Return inverse-transpose of the upper-left 3x3 of M for transforming normals."""
    a, b, c = m[0][0], m[0][1], m[0][2]
    d, e, f = m[1][0], m[1][1], m[1][2]
    g, h, i = m[2][0], m[2][1], m[2][2]

    c00 = e * i - f * h
    c01 = -(d * i - f * g)
    c02 = d * h - e * g
    c10 = -(b * i - c * h)
    c11 = a * i - c * g
    c12 = -(a * h - b * g)
    c20 = b * f - c * e
    c21 = -(a * f - c * d)
    c22 = a * e - b * d

    det = a * c00 + b * c01 + c * c02
    if abs(det) < 1e-12:
        return ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    inv = 1.0 / det
    # Cofactor matrix divided by det IS the inverse-transpose!
    return (
        (c00 * inv, c01 * inv, c02 * inv),
        (c10 * inv, c11 * inv, c12 * inv),
        (c20 * inv, c21 * inv, c22 * inv),
    )


def mat4_to_rh(m: Mat4) -> Mat4:
    """Convert a Unity LH 4x4 matrix M_lh into Three.js RH: M_rh = S * M_lh * S, S = diag(1, 1, -1)."""
    return (
        (m[0][0], m[0][1], -m[0][2], m[0][3]),
        (m[1][0], m[1][1], -m[1][2], m[1][3]),
        (-m[2][0], -m[2][1], m[2][2], -m[2][3]),
        (0.0, 0.0, 0.0, 1.0),
    )


def quat_from_rot_mat3(
    r00: float, r01: float, r02: float,
    r10: float, r11: float, r12: float,
    r20: float, r21: float, r22: float,
) -> Quat:
    """Convert a proper 3x3 rotation matrix to a unit quaternion (x, y, z, w)."""
    tr = r00 + r11 + r22
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        w = 0.25 * s
        x = (r21 - r12) / s
        y = (r02 - r20) / s
        z = (r10 - r01) / s
    elif r00 > r11 and r00 > r22:
        s = math.sqrt(max(1e-12, 1.0 + r00 - r11 - r22)) * 2.0
        w = (r21 - r12) / s
        x = 0.25 * s
        y = (r01 + r10) / s
        z = (r02 + r20) / s
    elif r11 > r22:
        s = math.sqrt(max(1e-12, 1.0 + r11 - r00 - r22)) * 2.0
        w = (r02 - r20) / s
        x = (r01 + r10) / s
        y = 0.25 * s
        z = (r12 + r21) / s
    else:
        s = math.sqrt(max(1e-12, 1.0 + r22 - r00 - r11)) * 2.0
        w = (r10 - r01) / s
        x = (r02 + r20) / s
        y = (r12 + r21) / s
        z = 0.25 * s
    return quat_normalize((x, y, z, w))


def mat4_decompose_trs(m: Mat4) -> tuple[Vec3, Quat, Vec3]:
    """Decompose a 4x4 TRS matrix matching Three.js Matrix4.decompose()."""
    px, py, pz = m[0][3], m[1][3], m[2][3]
    sx = math.sqrt(m[0][0] * m[0][0] + m[1][0] * m[1][0] + m[2][0] * m[2][0])
    sy = math.sqrt(m[0][1] * m[0][1] + m[1][1] * m[1][1] + m[2][1] * m[2][1])
    sz = math.sqrt(m[0][2] * m[0][2] + m[1][2] * m[1][2] + m[2][2] * m[2][2])
    if mat4_det3(m) < 0.0:
        sx = -sx
    inv_sx = (1.0 / sx) if abs(sx) > 1e-10 else 0.0
    inv_sy = (1.0 / sy) if abs(sy) > 1e-10 else 0.0
    inv_sz = (1.0 / sz) if abs(sz) > 1e-10 else 0.0
    q = quat_from_rot_mat3(
        m[0][0] * inv_sx, m[0][1] * inv_sy, m[0][2] * inv_sz,
        m[1][0] * inv_sx, m[1][1] * inv_sy, m[1][2] * inv_sz,
        m[2][0] * inv_sx, m[2][1] * inv_sy, m[2][2] * inv_sz,
    )
    return ((px, py, pz), q, (sx, sy, sz))


def quat_to_unity_euler(q: Quat) -> Vec3:
    """Convert Unity LH quaternion to Euler degrees (rx, ry, rz) matching q = qy * qx * qz."""
    m = mat4_from_trs((0.0, 0.0, 0.0), q, (1.0, 1.0, 1.0))
    sin_x = max(-1.0, min(1.0, -m[1][2]))
    rx = math.asin(sin_x)
    if abs(math.cos(rx)) > 1e-6:
        ry = math.atan2(m[0][2], m[2][2])
        rz = math.atan2(m[1][0], m[1][1])
    else:
        ry = math.atan2(-m[2][0], m[0][0])
        rz = 0.0
    return (math.degrees(rx), math.degrees(ry), math.degrees(rz))


def mat4_to_trs_list(m_rh: Mat4) -> list[float]:
    """Decompose a Three.js RH Mat4 into compact 10-float [px,py,pz, qx,qy,qz,qw, sx,sy,sz]."""
    pos, rot, scl = mat4_decompose_trs(m_rh)
    return [
        round(pos[0], 5), round(pos[1], 5), round(pos[2], 5),
        round(rot[0], 6), round(rot[1], 6), round(rot[2], 6), round(rot[3], 6),
        round(scl[0], 5), round(scl[1], 5), round(scl[2], 5),
    ]


# ---------------------------------------------------------------------------
# Binary .mu Parser
# ---------------------------------------------------------------------------


@dataclass
class MuKeyframe:
    time: float
    value: float
    in_tangent: float
    out_tangent: float
    tangent_mode: int


@dataclass
class MuAnimCurve:
    path: str
    prop: str
    curve_type: int
    keys: list[MuKeyframe] = field(default_factory=list)


@dataclass
class MuAnimClip:
    name: str
    wrap_mode: int
    curves: list[MuAnimCurve] = field(default_factory=list)


@dataclass
class MuAnimation:
    default_clip: str
    auto_play: bool
    clips: list[MuAnimClip] = field(default_factory=list)


@dataclass
class MuMesh:
    verts: list[float] = field(default_factory=list)       # flat [x,y,z, ...]
    normals: list[float] = field(default_factory=list)     # flat [nx,ny,nz, ...]
    submeshes: list[list[int]] = field(default_factory=list)
    bone_weights: list[tuple[int, float]] = field(default_factory=list)  # dominant (bone_idx, weight) per vert
    bindposes: list[Mat4] = field(default_factory=list)


@dataclass
class MuMaterial:
    name: str = ""
    shader: str = ""


@dataclass
class MuNode:
    name: str = ""
    local_pos: Vec3 = (0.0, 0.0, 0.0)
    local_rot: Quat = (0.0, 0.0, 0.0, 1.0)
    local_scale: Vec3 = (1.0, 1.0, 1.0)
    tag: str = ""
    layer: int = 0
    mesh: MuMesh | None = None
    has_renderer: bool = False
    is_skinned: bool = False
    bones: list[str] = field(default_factory=list)
    material_indices: list[int] = field(default_factory=list)
    animations: list[MuAnimation] = field(default_factory=list)
    children: list[MuNode] = field(default_factory=list)


@dataclass
class MuModel:
    version: int
    name: str
    root: MuNode
    materials: list[MuMaterial] = field(default_factory=list)
    textures: list[str] = field(default_factory=list)


class _BinStream:
    """Fast little-endian binary reader matching Unity/.NET BinaryReader."""

    __slots__ = ("data", "pos", "length")

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0
        self.length = len(data)

    def eof(self) -> bool:
        return self.pos >= self.length

    def read_bytes(self, n: int) -> bytes:
        end = self.pos + n
        if end > self.length:
            raise MuParseError(f"Unexpected EOF reading {n} bytes at offset {self.pos}/{self.length}")
        out = self.data[self.pos : end]
        self.pos = end
        return out

    def skip(self, n: int) -> None:
        end = self.pos + n
        if end > self.length:
            raise MuParseError(f"Unexpected EOF skipping {n} bytes at offset {self.pos}/{self.length}")
        self.pos = end

    def read_byte(self) -> int:
        if self.pos >= self.length:
            raise MuParseError(f"Unexpected EOF reading byte at {self.pos}")
        b = self.data[self.pos]
        self.pos += 1
        return b

    def read_int(self) -> int:
        if self.pos + 4 > self.length:
            raise MuParseError(f"Unexpected EOF reading int32 at {self.pos}")
        val = struct.unpack_from("<i", self.data, self.pos)[0]
        self.pos += 4
        return val

    def read_uint(self) -> int:
        if self.pos + 4 > self.length:
            raise MuParseError(f"Unexpected EOF reading uint32 at {self.pos}")
        val = struct.unpack_from("<I", self.data, self.pos)[0]
        self.pos += 4
        return val

    def read_float(self) -> float:
        if self.pos + 4 > self.length:
            raise MuParseError(f"Unexpected EOF reading float at {self.pos}")
        val = struct.unpack_from("<f", self.data, self.pos)[0]
        self.pos += 4
        return val

    def read_floats(self, count: int) -> tuple[float, ...]:
        nbytes = count * 4
        if self.pos + nbytes > self.length:
            raise MuParseError(f"Unexpected EOF reading {count} floats at {self.pos}")
        vals = struct.unpack_from(f"<{count}f", self.data, self.pos)
        self.pos += nbytes
        return vals

    def read_ints(self, count: int) -> tuple[int, ...]:
        nbytes = count * 4
        if self.pos + nbytes > self.length:
            raise MuParseError(f"Unexpected EOF reading {count} ints at {self.pos}")
        vals = struct.unpack_from(f"<{count}i", self.data, self.pos)
        self.pos += nbytes
        return vals

    def read_string(self) -> str:
        str_len = 0
        shift = 0
        while True:
            b = self.read_byte()
            str_len |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7
            if shift > 35:
                raise MuParseError(f"Invalid 7-bit string length at offset {self.pos}")
        raw = self.read_bytes(str_len)
        return raw.decode("utf-8", errors="replace")


def _read_mesh(s: _BinStream) -> MuMesh:
    et = s.read_int()
    if et != ET_MESH_START:
        raise MuParseError(f"Expected ET_MESH_START (13), got {et} at offset {s.pos - 4}")
    num_verts = s.read_int()
    _submesh_count = s.read_int()
    mesh = MuMesh()

    while True:
        met = s.read_int()
        if met == ET_MESH_END:
            break
        if met == ET_MESH_VERTS:
            mesh.verts = list(s.read_floats(num_verts * 3))
        elif met == ET_MESH_UV:
            s.skip(num_verts * 8)
        elif met == ET_MESH_UV2:
            s.skip(num_verts * 8)
        elif met == ET_MESH_NORMALS:
            mesh.normals = list(s.read_floats(num_verts * 3))
        elif met == ET_MESH_TANGENTS:
            s.skip(num_verts * 16)
        elif met == ET_MESH_TRIANGLES:
            n_idx = s.read_int()
            mesh.submeshes.append(list(s.read_ints(n_idx)))
        elif met == ET_MESH_BONEWEIGHTS:
            # Unity/.mu stores 4 interleaved (int32 index, float32 weight) pairs per vertex = 32 bytes
            raw_bw = s.read_bytes(num_verts * 32)
            bws: list[tuple[int, float]] = []
            for vi in range(num_verts):
                i0, w0, i1, w1, i2, w2, i3, w3 = struct.unpack_from("<ifififif", raw_bw, vi * 32)
                best_i, best_w = i0, w0
                if w1 > best_w:
                    best_i, best_w = i1, w1
                if w2 > best_w:
                    best_i, best_w = i2, w2
                if w3 > best_w:
                    best_i, best_w = i3, w3
                bws.append((best_i, best_w))
            mesh.bone_weights = bws
        elif met == ET_MESH_BINDPOSES:
            n_poses = s.read_int()
            poses: list[Mat4] = []
            for _ in range(n_poses):
                f = s.read_floats(16)
                poses.append(
                    (
                        (f[0], f[1], f[2], f[3]),
                        (f[4], f[5], f[6], f[7]),
                        (f[8], f[9], f[10], f[11]),
                        (f[12], f[13], f[14], f[15]),
                    )
                )
            mesh.bindposes = poses
        elif met == ET_MESH_VERTEX_COLORS:
            # Unity Color32 RGBA (4 bytes per vertex)
            s.skip(num_verts * 4)
        else:
            raise MuParseError(f"Unknown mesh entry type {met} at offset {s.pos - 4}")
    return mesh


def _read_animation(s: _BinStream) -> MuAnimation:
    num_clips = s.read_int()
    clips: list[MuAnimClip] = []
    for _ in range(num_clips):
        cname = s.read_string()
        s.skip(24)  # bounds: center (3f) + size (3f)
        wrap = s.read_int()
        num_curves = s.read_int()
        curves: list[MuAnimCurve] = []
        for _ in range(num_curves):
            cpath = s.read_string()
            cprop = s.read_string()
            ctype = s.read_int()
            s.skip(8)  # preWrapMode(i), postWrapMode(i)
            num_keys = s.read_int()
            raw_k = s.read_bytes(num_keys * 20)
            keys: list[MuKeyframe] = []
            for ki in range(num_keys):
                kt, kv, tin, tout, tmode = struct.unpack_from("<ffffi", raw_k, ki * 20)
                keys.append(MuKeyframe(kt, kv, tin, tout, tmode))
            curves.append(MuAnimCurve(path=cpath, prop=cprop, curve_type=ctype, keys=keys))
        clips.append(MuAnimClip(name=cname, wrap_mode=wrap, curves=curves))
    def_clip = s.read_string()
    auto_play = bool(s.read_byte())
    return MuAnimation(default_clip=def_clip, auto_play=auto_play, clips=clips)


def _read_materials(s: _BinStream, version: int) -> list[MuMaterial]:
    num_mats = s.read_int()
    mats: list[MuMaterial] = []
    for _ in range(num_mats):
        if version >= 4:
            name = s.read_string()
            shader = s.read_string()
            num_props = s.read_int()
            for _ in range(num_props):
                _pname = s.read_string()
                ptype = s.read_int()
                if ptype in (0, 1):  # Color / Vector (4 floats)
                    s.skip(16)
                elif ptype in (2, 3):  # Float / Range (1 float)
                    s.skip(4)
                elif ptype == 4:  # TexEnv: index(i) + scale(2f) + offset(2f)
                    s.skip(20)
                else:
                    raise MuParseError(f"Unknown material v4 property type {ptype} at {s.pos - 4}")
            mats.append(MuMaterial(name=name, shader=shader))
        else:
            name = s.read_string()
            mtype = s.read_int()
            layout = _MAT_V3_LAYOUTS.get(mtype)
            if layout is None:
                raise MuParseError(f"Unknown legacy material type {mtype} at {s.pos - 4}")
            for kind in layout:
                if kind == "t":
                    s.skip(20)  # index(i) + scale(2f) + offset(2f)
                elif kind == "c":
                    s.skip(16)  # rgba(4f)
                elif kind == "f":
                    s.skip(4)
            mats.append(MuMaterial(name=name, shader=f"legacy_{mtype}"))
    return mats


def _read_textures(s: _BinStream) -> list[str]:
    num_tex = s.read_int()
    out: list[str] = []
    for _ in range(num_tex):
        out.append(s.read_string())
        _ttype = s.read_int()
    return out


def _skip_particles(s: _BinStream) -> None:
    # Taniwha MuParticles layout (KSPParticleEmitter)
    s.skip(1)   # emit (byte)
    s.skip(4)   # shape (int)
    s.skip(12)  # shape3D (3f)
    s.skip(8)   # shape2D (2f)
    s.skip(4)   # shape1D (f)
    s.skip(1)   # color (byte)
    s.skip(1)   # useWorldSpace (byte)
    s.skip(8)   # size (2f)
    s.skip(8)   # energy (2f)
    s.skip(8)   # emission (2i)
    s.skip(12)  # worldVelocity (3f)
    s.skip(12)  # localVelocity (3f)
    s.skip(12)  # rndVelocity (3f)
    s.skip(4)   # emitterVelocityScale (f)
    s.skip(4)   # angularVelocity (f)
    s.skip(4)   # rndAngularVelocity (f)
    s.skip(1)   # rndRotation (byte)
    s.skip(1)   # doesAnimateColor (byte)
    s.skip(80)  # colorAnimation (5 * 4f)
    s.skip(12)  # worldRotationAxis (3f)
    s.skip(12)  # localRotationAxis (3f)
    s.skip(4)   # sizeGrow (f)
    s.skip(12)  # rndForce (3f)
    s.skip(12)  # force (3f)
    s.skip(4)   # damping (f)
    s.skip(1)   # castShadows (byte)
    s.skip(1)   # recieveShadows (byte)
    s.skip(4)   # lengthScale (f)
    s.skip(4)   # velocityScale (f)
    s.skip(4)   # maxParticleSize (f)
    s.skip(4)   # particleRenderMode (int)
    s.skip(8)   # uvAnimation (2i)
    s.skip(4)   # uvAnimationCycles (f)
    s.skip(4)   # count (int)
    s.skip(4)   # material (int)


def _read_node(s: _BinStream, version: int, materials: list[MuMaterial], textures: list[str]) -> MuNode:
    node = MuNode()
    node.name = s.read_string()
    node.local_pos = s.read_floats(3)  # type: ignore[assignment]
    node.local_rot = s.read_floats(4)  # type: ignore[assignment]
    node.local_scale = s.read_floats(3)  # type: ignore[assignment]

    while not s.eof():
        et = s.read_int()
        if et == ET_CHILD_TRANSFORM_START:
            node.children.append(_read_node(s, version, materials, textures))
        elif et == ET_CHILD_TRANSFORM_END:
            break
        elif et == ET_ANIMATION:
            node.animations.append(_read_animation(s))
        elif et == ET_MESH_COLLIDER:
            _convex = s.read_byte()
            _read_mesh(s)
        elif et == ET_MESH_COLLIDER2:
            _is_trigger = s.read_byte()
            _convex = s.read_byte()
            _read_mesh(s)
        elif et == ET_SPHERE_COLLIDER:
            s.skip(16)  # radius(f) + center(3f)
        elif et == ET_SPHERE_COLLIDER2:
            s.skip(17)  # isTrigger(b) + radius(f) + center(3f)
        elif et == ET_CAPSULE_COLLIDER:
            s.skip(24)  # radius(f) + height(f) + direction(i) + center(3f)
        elif et == ET_CAPSULE_COLLIDER2:
            s.skip(25)  # isTrigger(b) + ...
        elif et == ET_BOX_COLLIDER:
            s.skip(24)  # size(3f) + center(3f)
        elif et == ET_BOX_COLLIDER2:
            s.skip(25)  # isTrigger(b) + size(3f) + center(3f)
        elif et == ET_WHEEL_COLLIDER:
            # mass(f), radius(f), suspensionDistance(f), center(3f),
            # suspensionSpring(3f), forwardFriction(5f), sidewaysFriction(5f) = 19 floats
            s.skip(76)
        elif et == ET_MESH_FILTER:
            node.mesh = _read_mesh(s)
        elif et == ET_MESH_RENDERER:
            node.has_renderer = True
            if version >= 1:
                s.skip(2)  # castShadows(b), receiveShadows(b)
            n_mats = s.read_int()
            node.material_indices = list(s.read_ints(n_mats))
        elif et == ET_SKINNED_MESH_RENDERER:
            node.has_renderer = True
            node.is_skinned = True
            n_mats = s.read_int()
            node.material_indices = list(s.read_ints(n_mats))
            s.skip(24)  # center(3f) + size(3f)
            _quality = s.read_int()
            _update_offscreen = s.read_byte()
            n_bones = s.read_int()
            node.bones = [s.read_string() for _ in range(n_bones)]
            node.mesh = _read_mesh(s)
        elif et == ET_MATERIALS:
            materials.extend(_read_materials(s, version))
        elif et == ET_TEXTURES:
            textures.extend(_read_textures(s))
        elif et == ET_LIGHT:
            # type(i), intensity(f), range(f), color(4f), cullingMask(i) = 32 bytes
            s.skip(32)
            if version > 1:
                s.skip(4)  # spotAngle(f)
        elif et == ET_TAG_AND_LAYER:
            node.tag = s.read_string()
            node.layer = s.read_int()
        elif et == ET_CAMERA:
            # clearFlags(i), bg(4f), cullingMask(i), ortho(b), fov(f), near(f), far(f), depth(f)
            s.skip(41)
        elif et == ET_PARTICLES:
            _skip_particles(s)
        else:
            raise MuParseError(f"Unknown .mu entry type {et} at offset {s.pos - 4} (version={version})")

    return node


def parse_mu_file(path: Path) -> MuModel:
    """Parse a binary KSP .mu model file into a MuModel hierarchy."""
    data = path.read_bytes()
    s = _BinStream(data)
    magic = s.read_uint()
    if magic != MU_MAGIC:
        raise MuParseError(f"Invalid .mu magic {magic} in {path} (expected {MU_MAGIC})")
    version = s.read_uint()
    name = s.read_string()

    materials: list[MuMaterial] = []
    textures: list[str] = []
    root = _read_node(s, version, materials, textures)

    # Top-level materials/textures blocks may follow root CHILD_TRANSFORM_END
    while not s.eof():
        et = s.read_int()
        if et == ET_MATERIALS:
            materials.extend(_read_materials(s, version))
        elif et == ET_TEXTURES:
            textures.extend(_read_textures(s))
        elif et == ET_CHILD_TRANSFORM_END:
            break
        else:
            # Trailing unknown top-level section after geometry is safe to stop on
            break

    return MuModel(version=version, name=name, root=root, materials=materials, textures=textures)


# ---------------------------------------------------------------------------
# ModuleManager.ConfigCache Part Indexer
# ---------------------------------------------------------------------------


def _parse_float_tuple(text: str, expected: int, default: tuple[float, ...]) -> tuple[float, ...]:
    toks = [t for t in re.split(r"[,\s]+", text.strip()) if t]
    vals: list[float] = []
    for t in toks[:expected]:
        try:
            vals.append(float(t))
        except ValueError:
            break
    while len(vals) < expected:
        vals.append(default[len(vals)])
    return tuple(vals)


def _strip_subblocks(text: str) -> str:
    """Remove nested `{ ... }` subblocks from a PART block to read top-level keys safely."""
    out: list[str] = []
    depth = 0
    for ch in text:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth = max(0, depth - 1)
        elif depth == 0:
            out.append(ch)
    return "".join(out)


def _select_flag_mesh_name(
    flag_meshes: dict[str, Any],
    *,
    flag_size: int | None = None,
    flag_portrait: bool | None = None,
    variant_name: str | None = None,
) -> str | None:
    """Resolve the single active FlagDecalBackground meshName for a part instance."""
    meshes: list[dict[str, Any]] = flag_meshes.get("meshes") or []
    if not meshes:
        return None
    sizes: list[str] = flag_meshes.get("sizes") or []
    if sizes:
        idx = flag_size if flag_size is not None else 0
        idx = max(0, min(len(sizes) - 1, idx))
        want_size = sizes[idx].lower()
    else:
        want_size = ""

    want_orient = "PORTRAIT" if flag_portrait else "LANDSCAPE"
    want_var = (variant_name or "").strip().lower()
    want_panel = "panel" in want_var

    def _matches_var(m: dict[str, Any]) -> bool:
        vlist = m.get("variants") or []
        if not want_var:
            return int(m.get("index_offset", 0)) == 0
        if vlist:
            return want_var in (v.lower() for v in vlist)
        return (int(m.get("index_offset", 0)) >= 1000) == want_panel

    # Priority: exact (size + orient + variant) -> (size + variant) -> (size + orient) -> (size) -> first
    for predicate in (
        lambda m: (not want_size or m["size"] == want_size) and m["orientation"] == want_orient and _matches_var(m),
        lambda m: (not want_size or m["size"] == want_size) and _matches_var(m),
        lambda m: (not want_size or m["size"] == want_size) and m["orientation"] == want_orient and ((int(m.get("index_offset", 0)) >= 1000) == want_panel),
        lambda m: (not want_size or m["size"] == want_size) and m["orientation"] == want_orient,
        lambda m: (not want_size or m["size"] == want_size),
    ):
        for m in meshes:
            if predicate(m):
                return str(m["mesh_name"])
    return str(meshes[0]["mesh_name"])


def _parse_variant_and_switch_defs(
    part_block: str,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], list[str], list[str], dict[str, Any] | None, set[str]]:
    """Parse ModulePartVariants, ModuleB9PartSwitch, ModuleB9DisableTransform, ModuleDynamicNodes, and FlagDecalBackground.

    Returns (part_variants_dict, b9_switches_list, b9_disabled_list, dynamic_node_transforms, flag_meshes_dict, default_hidden_set).
    """
    part_variants: dict[str, Any] | None = None
    b9_switches: list[dict[str, Any]] = []
    b9_disabled_set: set[str] = set()
    dynamic_nodes: list[str] = []
    flag_meshes: dict[str, Any] | None = None
    default_hidden: set[str] = set()

    for mod in _extract_subblocks(part_block, "MODULE"):
        top_mod = _strip_subblocks(mod)
        m_name = re.search(r"^\s*name\s*=\s*(\S+)", top_mod, re.M)
        if not m_name:
            continue
        mname = m_name.group(1).strip()

        if mname == "ModulePartVariants":
            m_base = re.search(r"^\s*baseVariant\s*=\s*(.+)", top_mod, re.M)
            base_var = m_base.group(1).strip() if m_base else ""
            raw_variants = _extract_subblocks(mod, "VARIANT")
            if not raw_variants:
                continue

            all_go: set[str] = set()
            var_map: dict[str, dict[str, Any]] = {}
            ordered_names: list[str] = []
            for vb in raw_variants:
                top_vb = _strip_subblocks(vb)
                mv = re.search(r"^\s*name\s*=\s*(.+)", top_vb, re.M)
                if not mv:
                    continue
                vname = mv.group(1).strip()
                md = re.search(r"^\s*displayName\s*=\s*(.+)", top_vb, re.M)
                dname = md.group(1).strip() if md else vname
                show_list: list[str] = []
                hide_list: list[str] = []
                for gob in _extract_subblocks(vb, "GAMEOBJECTS"):
                    for line in gob.splitlines():
                        if "=" not in line:
                            continue
                        k, v = line.split("=", 1)
                        k = k.strip()
                        v_low = v.strip().lower()
                        if not k:
                            continue
                        all_go.add(k)
                        if v_low == "true":
                            show_list.append(k)
                        elif v_low == "false":
                            hide_list.append(k)
                var_map[vname] = {
                    "display_name": dname,
                    "show": show_list,
                    "hide": hide_list,
                }
                ordered_names.append(vname)

            if not ordered_names:
                continue

            resolved_base = ordered_names[0]
            if base_var:
                for vn in ordered_names:
                    if vn.lower() == base_var.lower():
                        resolved_base = vn
                        break

            part_variants = {
                "base_variant": resolved_base,
                "variants": var_map,
                "all_controlled": sorted(all_go),
            }
            base_info = var_map[resolved_base]
            default_hidden.update(base_info["hide"])
            if base_info["show"]:
                show_set = set(base_info["show"])
                for k in all_go:
                    if k not in show_set:
                        default_hidden.add(k)

        elif mname == "ModuleB9DisableTransform":
            for mt in re.finditer(r"^\s*transform\s*=\s*(.+)", top_mod, re.M):
                val = mt.group(1).strip()
                if val:
                    b9_disabled_set.add(val)

        elif mname == "ModuleB9PartSwitch":
            m_id = re.search(r"^\s*moduleID\s*=\s*(\S+)", top_mod, re.M)
            mod_id = m_id.group(1).strip() if m_id else "meshSwitch"
            subtypes = _extract_subblocks(mod, "SUBTYPE")
            if not subtypes:
                continue
            all_ts: set[str] = set()
            st_map: dict[str, dict[str, list[str]]] = {}
            ordered_st: list[tuple[float, int, str]] = []
            for st_idx, sb in enumerate(subtypes):
                # Strip nested TEXTURE/MATERIAL/TRANSFORM/MODULE/NODE subblocks so texture/material
                # target `transform = ...` keys are never mistaken for visibility-toggled submeshes.
                top_sb = _strip_subblocks(sb)
                ms = re.search(r"^\s*name\s*=\s*(.+)", top_sb, re.M)
                if not ms:
                    continue
                sname = ms.group(1).strip()
                mprio = re.search(r"^\s*defaultSubtypePriority\s*=\s*([0-9.eE+-]+)", top_sb, re.M)
                prio = float(mprio.group(1)) if mprio else 0.0
                show_ts: list[str] = []
                hide_ts: list[str] = []
                for mt in re.finditer(r"^\s*transform\s*=\s*(.+)", top_sb, re.M):
                    val = mt.group(1).strip()
                    if val:
                        if val not in show_ts:
                            show_ts.append(val)
                        all_ts.add(val)
                for mt in re.finditer(r"^\s*transformDisabled\s*=\s*(.+)", top_sb, re.M):
                    val = mt.group(1).strip()
                    if val:
                        if val not in hide_ts:
                            hide_ts.append(val)
                        all_ts.add(val)
                st_map[sname] = {"show": show_ts, "hide": hide_ts}
                ordered_st.append((prio, st_idx, sname))

            if all_ts and ordered_st:
                # Honor B9PartSwitch defaultSubtypePriority (highest wins; first declared on ties)
                def_st = max(ordered_st, key=lambda x: (x[0], -x[1]))[2]
                b9_switches.append(
                    {
                        "module_id": mod_id,
                        "default_subtype": def_st,
                        "all_transforms": sorted(all_ts),
                        "subtypes": st_map,
                    }
                )

        elif mname == "ModuleDynamicNodes":
            for nsb in _extract_subblocks(mod, "NODE_SET"):
                mt = re.search(r"^\s*MeshTransform\s*=\s*(.+)", nsb, re.M)
                val = mt.group(1).strip() if mt else ""
                dynamic_nodes.append(val)
            if len(dynamic_nodes) > 1:
                default_hidden.update(dn for dn in dynamic_nodes[1:] if dn)

        elif mname == "FlagDecalBackground":
            f_sizes: list[str] = []
            f_sizes_seen: set[str] = set()
            f_entries: list[dict[str, Any]] = []
            f_all_meshes: set[str] = set()
            for mb in _extract_subblocks(mod, "MESH"):
                mn = re.search(r"^\s*name\s*=\s*(.+)", mb, re.M)
                mmesh = re.search(r"^\s*meshName\s*=\s*(.+)", mb, re.M)
                if not mmesh:
                    continue
                mesh_name = mmesh.group(1).strip()
                if not mesh_name:
                    continue
                sname = mn.group(1).strip().lower() if mn else "small"
                if sname not in f_sizes_seen:
                    f_sizes_seen.add(sname)
                    f_sizes.append(sname)
                mori = re.search(r"^\s*orientation\s*=\s*(\S+)", mb, re.M)
                orient = mori.group(1).strip().upper() if mori else "LANDSCAPE"
                mvars = re.search(r"^\s*variantNames\s*=\s*(.+)", mb, re.M)
                vlist = [v.strip() for v in mvars.group(1).split(",") if v.strip()] if mvars else []
                midx = re.search(r"^\s*indexOffset\s*=\s*([0-9+-]+)", mb, re.M)
                idx_off = int(midx.group(1)) if midx else 0
                f_all_meshes.add(mesh_name)
                f_entries.append(
                    {
                        "size": sname,
                        "mesh_name": mesh_name,
                        "orientation": orient,
                        "variants": vlist,
                        "index_offset": idx_off,
                    }
                )
            if f_entries:
                flag_meshes = {
                    "sizes": f_sizes,
                    "meshes": f_entries,
                    "all_meshes": sorted(f_all_meshes),
                }

    # Apply B9 default visibility in runtime order: ModuleB9DisableTransform first, then each switch.
    b9_disabled = sorted(b9_disabled_set)
    b9_default_hidden: set[str] = set(b9_disabled)
    for sw in b9_switches:
        def_info = sw["subtypes"][sw["default_subtype"]]
        def_show = set(def_info["show"])
        def_hide = set(def_info["hide"])
        all_ts = set(sw["all_transforms"])
        def_show_low = {s.lower() for s in def_show}
        b9_default_hidden = {h for h in b9_default_hidden if h.lower() not in def_show_low}
        b9_default_hidden.update((all_ts - def_show) | def_hide)
    default_hidden.update(b9_default_hidden)

    if flag_meshes is not None:
        base_var_name = part_variants.get("base_variant") if part_variants else None
        active_flag_mesh = _select_flag_mesh_name(
            flag_meshes,
            flag_size=0,
            flag_portrait=False,
            variant_name=base_var_name,
        )
        for mname_f in flag_meshes["all_meshes"]:
            if not active_flag_mesh or mname_f.lower() != active_flag_mesh.lower():
                default_hidden.add(mname_f)

    return part_variants, b9_switches, b9_disabled, dynamic_nodes, flag_meshes, default_hidden


def _classify_anim_specs(
    raw_anims: list[dict[str, Any]],
    *,
    raw_name: str,
    title: str,
    is_cargo_bay: bool,
    has_science: bool,
    has_scansat: bool,
) -> list[dict[str, Any]]:
    """Classify extracted ConfigCache animation module specs into normalized UI categories."""
    low_meta = f"{raw_name} {title}".lower()
    out: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    for entry in raw_anims:
        mod = entry["module"]
        clip = entry.get("clip_name", "")
        transform_name = entry.get("transform_name", "")
        dedup_key = (clip.lower(), transform_name.lower())
        if dedup_key in seen_keys and (clip or transform_name):
            continue
        seen_keys.add(dedup_key)

        category = "other"
        label = "Deploy"
        default_t = 0.0
        reverse = bool(entry.get("reverse", False))

        if mod == "ModuleDeployableSolarPanel":
            category = "solar"
            label = "Extend Solar Array"
        elif mod == "ModuleDeployableAntenna":
            category = "comms"
            label = "Deploy Antenna"
        elif mod == "ModuleDeployableRadiator":
            category = "thermal"
            label = "Extend Radiator"
        elif mod == "ModuleDeployableCentrifuge":
            category = "centrifuge"
            label = "Deploy Centrifuge"
            default_t = 0.0
            reverse = True
        elif mod == "ModuleDeployableHabitat":
            category = "habitat"
            label = "Inflate Habitat"
            default_t = 0.0
            reverse = True
        elif mod == "ModuleWheelDeployment":
            category = "gear"
            is_leg = "leg" in low_meta and "gear" not in low_meta and "wheel" not in low_meta
            label = "Deploy Landing Legs" if is_leg else "Extend Landing Gear"
            default_t = 0.0 if is_leg else 1.0
        elif mod == "ModuleAeroSurface":
            category = "brake"
            label = "Deploy Airbrakes"
        elif mod in ("SCANsat", "ModuleSCANresourceScanner"):
            category = "science"
            label = "Deploy Scanner"
        elif mod == "RetractableLadder":
            category = "other"
            label = "Extend Ladder"
            default_t = 0.0
            reverse = True
        elif mod == "ModuleDeployablePart":
            category = "science" if (has_science or "magnet" in low_meta or "science" in low_meta) else "other"
            label = "Deploy Boom" if "magnet" in low_meta else "Deploy"
        elif mod in ("ModuleAnimateGeneric", "ModuleAnimationGroup"):
            start_gui = entry.get("start_gui", "")
            end_gui = entry.get("end_gui", "")
            gui_low = f"{start_gui} {end_gui}".lower()
            if start_gui.lower().startswith(("close", "retract")) and end_gui.lower().startswith(("open", "extend", "deploy")):
                reverse = True
            if is_cargo_bay or any(k in low_meta for k in ("cargobay", "cargo_bay", "servicebay", "service_bay", "service-tank")) or "bay" in gui_low:
                category = "bay"
                label = "Open Bay Doors"
            elif has_scansat:
                category = "science"
                label = "Deploy Scanner"
            elif has_science or any(k in low_meta for k in ("science", "goo", "material", "magnet")):
                category = "science"
                label = "Open Science Bay" if "door" in gui_low else "Deploy Experiment"
            elif "antenna" in low_meta or "dish" in low_meta:
                category = "comms"
                label = "Deploy Antenna"
            elif "solar" in low_meta:
                category = "solar"
                label = "Extend Solar Array"
            elif "brake" in low_meta or "brake" in gui_low:
                category = "brake"
                label = "Deploy Airbrakes"
            else:
                category = "other"
                label = start_gui or "Toggle Mechanism"

        spec_entry: dict[str, Any] = {
            "clip_name": clip,
            "module": mod,
            "category": category,
            "label": label,
            "default_t": default_t,
            "reverse": reverse,
        }
        if transform_name:
            spec_entry["transform_name"] = transform_name
        if "ctrl_range" in entry:
            spec_entry["ctrl_range"] = entry["ctrl_range"]
        out.append(spec_entry)
    return out


_GIMBAL_MESH_RE = re.compile(r"(?:gimbal|nozzle|bell|petal)", re.I)
_GIMBAL_STATIC_RE = re.compile(r"(?:^|_)(?:body|static|base|mount|shroud|fairing|truss|ring|collar|frame)(?:$|_|\d)", re.I)
_CTRL_FALLBACK_RE = re.compile(r"(?:ctrlsrf|controlsurface|elevon|rudder|aileron|elevator|flap)", re.I)


def _parse_float_curve_points(block: str) -> list[list[float]]:
    """Parse KSP FloatCurve `key = x y [inT outT]` lines into sorted [[x, y], ...] points."""
    pts: list[list[float]] = []
    for m in re.finditer(r"^\s*key\s*=\s*([0-9.eE+-]+)\s+([0-9.eE+-]+)", block, re.M):
        try:
            pts.append([round(float(m.group(1)), 5), round(float(m.group(2)), 5)])
        except ValueError:
            continue
    pts.sort(key=lambda p: p[0])
    return pts


def _parse_drag_cube_block(dcb: str) -> tuple[dict[str, float] | None, list[float] | None]:
    """Parse a KSP DRAG_CUBE block into (compact_drag_cube, bounds_size)."""
    cubes: list[tuple[str, list[float]]] = []
    for m in re.finditer(r"^\s*cube\s*=\s*([^,\n]+),(.+)", dcb, re.M):
        cname = m.group(1).strip().lower()
        toks = [t.strip() for t in m.group(2).split(",") if t.strip()]
        if len(toks) < 18:
            continue
        vals: list[float] = []
        try:
            vals = [float(t) for t in toks[:24]]
        except ValueError:
            continue
        cubes.append((cname, vals))

    if not cubes:
        return None, None

    # Prefer Clean (no fairing) > Retracted (stowed gear/chutes) > neutral (undeflected control surface) > Default > A > 0 > first
    prio = {"clean": 0, "retracted": 1, "neutral": 2, "default": 3, "a": 4, "0": 5}
    cubes.sort(key=lambda item: prio.get(item[0], 10))
    cvals = cubes[0][1]

    ax = (cvals[0] + cvals[3]) * 0.5
    cdx = (cvals[1] + cvals[4]) * 0.5
    ay = (cvals[6] + cvals[9]) * 0.5
    cdy_pos = cvals[7]
    cdy_neg = cvals[10]
    cdy = (cdy_pos + cdy_neg) * 0.5
    az = (cvals[12] + cvals[15]) * 0.5
    cdz = (cvals[13] + cvals[16]) * 0.5

    drag_cube = {
        "ax": round(ax, 4),
        "cdx": round(cdx, 4),
        "ay": round(ay, 4),
        "cdy": round(cdy, 4),
        "az": round(az, 4),
        "cdz": round(cdz, 4),
        "cdy_pos": round(cdy_pos, 4),
        "cdy_neg": round(cdy_neg, 4),
    }
    size = [round(cvals[21], 4), round(cvals[22], 4), round(cvals[23], 4)] if len(cvals) >= 24 else None
    return drag_cube, size


def _parse_part_database_drag_cubes() -> dict[str, tuple[dict[str, float], list[float] | None]]:
    """Parse exact stock & modded DRAG_CUBE entries from <KSP>/PartDatabase.cfg."""
    out: dict[str, tuple[dict[str, float], list[float] | None]] = {}
    if not PART_DATABASE.is_file():
        return out
    try:
        raw = PART_DATABASE.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    except OSError:
        return out

    for pblk in _extract_subblocks(raw, "PART"):
        m_url = re.search(r"^\s*url\s*=\s*(.+)", pblk, re.M)
        if not m_url:
            continue
        url = m_url.group(1).strip().replace("\\", "/")
        pname = url.rsplit("/", 1)[-1].strip()
        if not pname:
            continue
        key = norm_name(pname)
        for dcb in _extract_subblocks(pblk, "DRAG_CUBE"):
            dc, sz = _parse_drag_cube_block(dcb)
            if dc is not None:
                out[key] = (dc, sz)
                break
    return out


def _parse_config_cache_parts(
    raw: str,
    db_drag_cubes: dict[str, tuple[dict[str, float], list[float] | None]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Parse all PART entries from ModuleManager.ConfigCache with model & node metadata."""
    parts: dict[str, dict[str, Any]] = {}

    for entry in raw.split("\nUrlConfig\n{")[1:]:
        if "\n\tPART\n" not in entry[:500]:
            continue
        m_url = re.search(r"^\s*parentUrl\s*=\s*(.+)", entry[:500], re.M)
        parent_url = m_url.group(1).strip().replace("\\", "/") if m_url else ""
        parent_dir = str(Path(parent_url).parent).replace("\\", "/") if parent_url else ""

        pblocks = _extract_subblocks(entry, "PART")
        if not pblocks:
            continue
        pb = pblocks[0]
        top_pb = _strip_subblocks(pb)

        m_name = re.search(r"^\s*name\s*=\s*(\S+)", top_pb, re.M)
        if not m_name:
            continue
        raw_name = m_name.group(1).strip()
        key = norm_name(raw_name)

        def _top_str(field_name: str, default: str = "") -> str:
            m = re.search(rf"^\s*{re.escape(field_name)}\s*=\s*(.+)", top_pb, re.M)
            return m.group(1).strip() if m else default

        def _top_float(field_name: str, default: float) -> float:
            m = re.search(rf"^\s*{re.escape(field_name)}\s*=\s*([0-9.eE+-]+)", top_pb, re.M)
            return float(m.group(1)) if m else default

        title = _top_str("title", raw_name)
        category = _top_str("category", "none")
        tech_required = _top_str("TechRequired", "")
        tech_hidden = _top_str("TechHidden", "false").lower() == "true"
        mass = _top_float("mass", 0.0)
        cost = _top_float("cost", 0.0)
        crew_cap = int(round(_top_float("CrewCapacity", 0.0)))
        part_scale = _top_float("scale", 1.0)
        m_rf = re.search(r"^\s*rescaleFactor\s*=\s*([0-9.eE+-]+)", top_pb, re.M)
        rescale_factor = float(m_rf.group(1)) if m_rf else 1.25
        mesh_file = _top_str("mesh", "")

        # CoMOffset / CoLOffset: in KSP Part.cs these are already in part-local meters
        # (unscaled by `scale` or `rescaleFactor`); convert Unity LH -> Three.js RH (x, y, -z).
        com_offset_rh: list[float] = [0.0, 0.0, 0.0]
        m_com = re.search(r"^\s*CoMOffset\s*=\s*(.+)", top_pb, re.M)
        if m_com:
            cv = _parse_float_tuple(m_com.group(1), 3, (0.0, 0.0, 0.0))
            com_offset_rh = [round(cv[0], 5), round(cv[1], 5), round(-cv[2], 5)]

        col_offset_rh: list[float] = [0.0, 0.0, 0.0]
        m_col = re.search(r"^\s*CoLOffset\s*=\s*(.+)", top_pb, re.M)
        if m_col:
            cv = _parse_float_tuple(m_col.group(1), 3, (0.0, 0.0, 0.0))
            col_offset_rh = [round(cv[0], 5), round(cv[1], 5), round(-cv[2], 5)]

        # MODEL {} blocks
        models: list[dict[str, Any]] = []
        for mblk in _extract_subblocks(pb, "MODEL"):
            m_mod = re.search(r"^\s*model\s*=\s*(.+)", mblk, re.M)
            if not m_mod:
                continue
            mod_path = m_mod.group(1).strip().replace("\\", "/")
            # Skip ReStock DepthMasks (invisible occlusion shaders)
            if "depthmask" in mod_path.lower():
                continue
            m_pos = re.search(r"^\s*position\s*=\s*(.+)", mblk, re.M)
            m_rot = re.search(r"^\s*rotation\s*=\s*(.+)", mblk, re.M)
            m_scl = re.search(r"^\s*scale\s*=\s*(.+)", mblk, re.M)
            models.append(
                {
                    "model": mod_path,
                    "position": list(_parse_float_tuple(m_pos.group(1), 3, (0.0, 0.0, 0.0))) if m_pos else [0.0, 0.0, 0.0],
                    "rotation": list(_parse_float_tuple(m_rot.group(1), 3, (0.0, 0.0, 0.0))) if m_rot else [0.0, 0.0, 0.0],
                    "scale": list(_parse_float_tuple(m_scl.group(1), 3, (1.0, 1.0, 1.0))) if m_scl else [1.0, 1.0, 1.0],
                }
            )

        # Attachment nodes (node_stack_*, node_attach)
        node_mult = part_scale * rescale_factor
        nodes: dict[str, dict[str, Any]] = {}
        for nm in re.finditer(r"^\s*(node_(?:stack_\w+|attach))\s*=\s*(.+)", top_pb, re.M):
            nname = nm.group(1).strip()
            vals = _parse_float_tuple(nm.group(2), 7, (0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 1.0))
            nodes[nname] = {
                "pos": [round(vals[0] * node_mult, 5), round(vals[1] * node_mult, 5), round(vals[2] * node_mult, 5)],
                "dir": [round(vals[3], 4), round(vals[4], 4), round(vals[5], 4)],
                "size": int(round(vals[6])),
            }

        # DRAG_CUBE (PartDatabase.cfg preferred, with inline ConfigCache DRAG_CUBE fallback)
        drag_cube: dict[str, float] | None = None
        drag_cube_size: list[float] | None = None
        if db_drag_cubes and key in db_drag_cubes:
            drag_cube, drag_cube_size = db_drag_cubes[key]
        for dcb in _extract_subblocks(pb, "DRAG_CUBE"):
            dc_inline, sz_inline = _parse_drag_cube_block(dcb)
            if drag_cube is None and dc_inline is not None:
                drag_cube = dc_inline
            if drag_cube_size is None and sz_inline is not None:
                drag_cube_size = sz_inline
            if drag_cube is not None and drag_cube_size is not None:
                break

        # Resources
        resources: dict[str, float] = {}
        for rblk in _extract_subblocks(pb, "RESOURCE"):
            rn = re.search(r"^\s*name\s*=\s*(\S+)", rblk, re.M)
            ra = re.search(r"^\s*maxAmount\s*=\s*([0-9.eE+-]+)", rblk, re.M)
            if not ra:
                ra = re.search(r"^\s*amount\s*=\s*([0-9.eE+-]+)", rblk, re.M)
            if rn and ra:
                amt = float(ra.group(1))
                if amt > 0:
                    resources[rn.group(1)] = resources.get(rn.group(1), 0.0) + amt
        wet_mass = mass + sum(amt * RESOURCE_DENSITY.get(rn, 0.0) for rn, amt in resources.items())

        # Module hints & physics specs
        depth_masks: set[str] = set()
        shrouds: set[str] = set()
        jettison_modules: list[dict[str, Any]] = []
        truss_nodes: list[dict[str, Any]] = []
        linked_mesh: dict[str, str] | None = None
        fairing_cfg: dict[str, Any] | None = None
        light_mount: dict[str, Any] | None = None
        raw_anims: list[dict[str, Any]] = []
        is_cargo_bay = False
        is_fairing = False
        is_wheel = False
        is_control_surface = False
        is_lifting_surface = False
        lift_rating = 0.0
        aero_spec: dict[str, Any] | None = None
        gimbal_spec: dict[str, Any] | None = None
        constrain_links: list[list[str]] = []
        rw_pitch = 0.0
        rw_yaw = 0.0
        rw_roll = 0.0
        has_antenna = False
        antenna_power = 0.0
        antenna_is_external = False
        has_command = False
        has_science = False
        has_scansat = False
        is_parachute = False
        engine_modes: list[dict[str, Any]] = []

        for mod in _extract_subblocks(pb, "MODULE"):
            mm = re.search(r"^\s*name\s*=\s*(\S+)", mod, re.M)
            if not mm:
                continue
            mname = mm.group(1).strip()
            if mname == "ModuleRestockDepthMask":
                for mt in re.finditer(r"^\s*maskTransform\s*=\s*(.+)", mod, re.M):
                    depth_masks.add(mt.group(1).strip())
            elif mname == "ModuleWheelDamage":
                for mt in re.finditer(r"^\s*damagedTransformName\s*=\s*(.+)", mod, re.M):
                    depth_masks.add(mt.group(1).strip())
            elif mname in ("ModuleParachute", "ModuleOOPSParachute"):
                is_parachute = True
                for mt in re.finditer(r"^\s*canopyName\s*=\s*(.+)", mod, re.M):
                    depth_masks.add(mt.group(1).strip())
            elif mname == "ModuleOOPSParachuteHousing":
                is_parachute = True
                for k in ("canopyRootName", "riserStropName"):
                    for mt in re.finditer(rf"^\s*{k}\s*=\s*(.+)", mod, re.M):
                        depth_masks.add(mt.group(1).strip())
            elif mname in ("CModuleLinkedMesh", "ModuleRestockLinkedMesh"):
                lm: dict[str, str] = {}
                for cfg_k, out_k in (
                    ("lineObjName", "line"),
                    ("mainAnchorName", "main_anchor"),
                    ("targetAnchorName", "target_anchor"),
                    ("anchorCapName", "anchor_cap"),
                    ("targetCapName", "target_cap"),
                    ("targetColliderName", "target_collider"),
                ):
                    m_lm = re.search(rf"^\s*{cfg_k}\s*=\s*(.+)", mod, re.M)
                    if m_lm:
                        lm[out_k] = m_lm.group(1).strip()
                if lm:
                    linked_mesh = lm
            elif mname == "ModuleJettison":
                j_names: list[str] = []
                for mj in re.finditer(r"^\s*jettisonName\s*=\s*(.+)", mod, re.M):
                    for tok in mj.group(1).split(","):
                        t = tok.strip()
                        if t:
                            shrouds.add(t)
                            j_names.append(t)
                mbn = re.search(r"^\s*bottomNodeName\s*=\s*(\S+)", mod, re.M)
                mif = re.search(r"^\s*isFairing\s*=\s*(\S+)", mod, re.M)
                if j_names:
                    jettison_modules.append(
                        {
                            "transforms": j_names,
                            "bottom_node": mbn.group(1).strip() if mbn else "bottom",
                            "is_fairing": (mif.group(1).strip().lower() == "true") if mif else True,
                        }
                    )
            elif mname == "ModuleStructuralNode":
                mr = re.search(r"^\s*rootObject\s*=\s*(.+)", mod, re.M)
                ma = re.search(r"^\s*attachNodeNames\s*=\s*(.+)", mod, re.M)
                if mr:
                    anodes = [t.strip() for t in ma.group(1).split(",") if t.strip()] if ma else []
                    truss_nodes.append({"root_object": mr.group(1).strip(), "attach_nodes": anodes})
            elif mname == "ModuleCargoBay":
                is_cargo_bay = True
            elif mname == "ModuleProceduralFairing":
                is_fairing = True
                mpiv = re.search(r"^\s*pivot\s*=\s*(.+)", mod, re.M)
                maxis = re.search(r"^\s*axis\s*=\s*(.+)", mod, re.M)
                mbr = re.search(r"^\s*baseRadius\s*=\s*([0-9.eE+-]+)", mod, re.M)
                mcr = re.search(r"^\s*capRadius\s*=\s*([0-9.eE+-]+)", mod, re.M)
                mnt = re.search(r"^\s*noseTip\s*=\s*([0-9.eE+-]+)", mod, re.M)
                mna = re.search(r"^\s*nArcs\s*=\s*(\d+)", mod, re.M)
                fairing_cfg = {
                    "pivot": list(_parse_float_tuple(mpiv.group(1), 3, (0.0, 0.15, 0.0))) if mpiv else [0.0, 0.15, 0.0],
                    "axis": list(_parse_float_tuple(maxis.group(1), 3, (0.0, 1.0, 0.0))) if maxis else [0.0, 1.0, 0.0],
                    "base_radius": float(mbr.group(1)) if mbr else 0.625,
                    "cap_radius": float(mcr.group(1)) if mcr else 0.2,
                    "nose_tip": float(mnt.group(1)) if mnt else 0.5,
                    "n_arcs": int(mna.group(1)) if mna else 2,
                }
            elif mname == "ModuleWheelBase":
                is_wheel = True
            elif mname == "ModuleWheelDeployment":
                man = re.search(r"^\s*animationStateName\s*=\s*(.+)", mod, re.M)
                mdp = re.search(r"^\s*deployedPosition\s*=\s*([0-9.eE+-]+)", mod, re.M)
                dep_pos = float(mdp.group(1)) if mdp else 1.0
                if man:
                    raw_anims.append(
                        {
                            "module": mname,
                            "clip_name": man.group(1).strip(),
                            "reverse": dep_pos < 0.5,
                        }
                    )
            elif mname in ("ModuleControlSurface", "ModuleAeroSurface"):
                is_control_surface = True
                ml = re.search(r"^\s*deflectionLiftCoeff\s*=\s*([0-9.eE+-]+)", mod, re.M)
                lc = float(ml.group(1)) if ml else 0.0
                if lc > 0:
                    lift_rating = max(lift_rating, lc)
                mt = re.search(r"^\s*transformName\s*=\s*(.+)", mod, re.M)
                mr = re.search(r"^\s*ctrlSurfaceRange\s*=\s*([0-9.eE+-]+)", mod, re.M)
                ma = re.search(r"^\s*ctrlSurfaceArea\s*=\s*([0-9.eE+-]+)", mod, re.M)
                muid = re.search(r"^\s*useInternalDragModel\s*=\s*(\S+)", mod, re.M)
                mdmax = re.search(r"^\s*dragAtMaxAoA\s*=\s*([0-9.eE+-]+)", mod, re.M)
                mdmin = re.search(r"^\s*dragAtMinAoA\s*=\s*([0-9.eE+-]+)", mod, re.M)
                mdc = re.search(r"^\s*dragCoeff\s*=\s*([0-9.eE+-]+)", mod, re.M)
                is_ab = mname == "ModuleAeroSurface"
                tname = mt.group(1).strip() if mt else ("Flap" if is_ab else "obj_ctrlSrf")
                crange = float(mr.group(1)) if mr else (70.0 if is_ab else 20.0)
                carea = float(ma.group(1)) if ma else 1.0
                uidrag = (muid.group(1).strip().lower() == "true") if muid else True
                dmax = float(mdmax.group(1)) if mdmax else (float(mdc.group(1)) if mdc else 0.5)
                dmin = float(mdmin.group(1)) if mdmin else 0.0
                aero_spec = {
                    "type": "airbrake" if is_ab else "control",
                    "lift_coeff": round(lc, 4),
                    "ctrl_area": round(carea, 4),
                    "ctrl_range_deg": round(crange, 2),
                    "transform_name": tname,
                    "use_internal_drag": uidrag,
                    "drag_max": round(dmax, 4),
                    "drag_min": round(dmin, 4),
                }
                if is_ab:
                    raw_anims.append(
                        {
                            "module": mname,
                            "clip_name": "",
                            "transform_name": tname,
                            "ctrl_range": crange,
                        }
                    )
            elif mname == "ModuleLiftingSurface":
                mlsc = re.search(r"^\s*liftingSurfaceCurve\s*=\s*(\S+)", mod, re.M)
                mperp = re.search(r"^\s*perpendicularOnly\s*=\s*(\S+)", mod, re.M)
                lsc_low = mlsc.group(1).strip().lower() if mlsc else ""
                perp_only = bool(mperp and mperp.group(1).strip().lower() == "true")
                is_blunt_body = (
                    "capsule" in lsc_low
                    or perp_only
                    or category.lower() == "thermal"
                    or "Ablator" in resources
                    or "heatshield" in raw_name.lower()
                )
                if not is_blunt_body:
                    is_lifting_surface = True
                    ml = re.search(r"^\s*deflectionLiftCoeff\s*=\s*([0-9.eE+-]+)", mod, re.M)
                    lc = float(ml.group(1)) if ml else 0.0
                    if lc > 0:
                        lift_rating = max(lift_rating, lc)
                    muid = re.search(r"^\s*useInternalDragModel\s*=\s*(\S+)", mod, re.M)
                    mdmax = re.search(r"^\s*dragAtMaxAoA\s*=\s*([0-9.eE+-]+)", mod, re.M)
                    mdmin = re.search(r"^\s*dragAtMinAoA\s*=\s*([0-9.eE+-]+)", mod, re.M)
                    uidrag = (muid.group(1).strip().lower() == "true") if muid else True
                    dmax = float(mdmax.group(1)) if mdmax else 0.5
                    dmin = float(mdmin.group(1)) if mdmin else 0.0
                    if aero_spec is None or aero_spec["type"] == "lifting":
                        aero_spec = {
                            "type": "lifting",
                            "lift_coeff": round(lc, 4),
                            "ctrl_area": 0.0,
                            "ctrl_range_deg": 0.0,
                            "transform_name": "",
                            "use_internal_drag": uidrag,
                            "drag_max": round(dmax, 4),
                            "drag_min": round(dmin, 4),
                        }
            elif mname == "ModuleGimbal":
                mgr = re.search(r"^\s*gimbalRange\s*=\s*([0-9.eE+-]+)", mod, re.M)
                mgt = re.search(r"^\s*gimbalTransformName\s*=\s*(.+)", mod, re.M)
                mgs = re.search(r"^\s*gimbalResponseSpeed\s*=\s*([0-9.eE+-]+)", mod, re.M)
                grange = float(mgr.group(1)) if mgr else 0.0
                if grange > 0.0 and (gimbal_spec is None or grange > gimbal_spec["range_deg"]):
                    gimbal_spec = {
                        "range_deg": round(grange, 3),
                        "transform_name": mgt.group(1).strip() if mgt else "Gimbal",
                        "response_speed": round(float(mgs.group(1)), 3) if mgs else 10.0,
                    }
            elif mname == "FXModuleConstrainPosition":
                for cblk in _extract_subblocks(mod, "CONSTRAINFX"):
                    mtgt = re.search(r"^\s*targetName\s*=\s*(.+)", cblk, re.M)
                    mmov = re.search(r"^\s*moversName\s*=\s*(.+)", cblk, re.M)
                    if mtgt and mmov:
                        constrain_links.append([mtgt.group(1).strip(), mmov.group(1).strip()])
            elif mname == "ModuleReactionWheel":
                mpt = re.search(r"^\s*PitchTorque\s*=\s*([0-9.eE+-]+)", mod, re.M)
                myt = re.search(r"^\s*YawTorque\s*=\s*([0-9.eE+-]+)", mod, re.M)
                mrt = re.search(r"^\s*RollTorque\s*=\s*([0-9.eE+-]+)", mod, re.M)
                rw_pitch += float(mpt.group(1)) if mpt else 0.0
                rw_yaw += float(myt.group(1)) if myt else 0.0
                rw_roll += float(mrt.group(1)) if mrt else 0.0
            elif mname == "ModuleDataTransmitter":
                has_antenna = True
                mp = re.search(r"^\s*antennaPower\s*=\s*([0-9.eE+-]+)", mod, re.M)
                mt_ant = re.search(r"^\s*antennaType\s*=\s*(\S+)", mod, re.M)
                apow = float(mp.group(1)) if mp else 0.0
                atype = mt_ant.group(1).strip().upper() if mt_ant else ""
                antenna_power = max(antenna_power, apow)
                if atype != "INTERNAL" and apow > 5000.0:
                    antenna_is_external = True
            elif mname == "ModuleCommand":
                has_command = True
            elif mname == "ModuleScienceExperiment":
                has_science = True
                man = re.search(r"^\s*animationName\s*=\s*(.+)", mod, re.M)
                if man:
                    raw_anims.append({"module": "ModuleAnimateGeneric", "clip_name": man.group(1).strip()})
            elif mname == "RetractableLadder":
                man = re.search(r"^\s*ladderRetractAnimationName\s*=\s*(.+)", mod, re.M)
                if man:
                    raw_anims.append(
                        {
                            "module": mname,
                            "clip_name": man.group(1).strip(),
                            "reverse": True,
                        }
                    )
            elif mname == "ModuleLight":
                m_mv_all = re.findall(r"^\s*movementTransformName\s*=\s*(.+)", mod, re.M)
                m_cp_all = re.findall(r"^\s*canPitch\s*=\s*(\S+)", mod, re.M)
                m_cr_all = re.findall(r"^\s*canRotate\s*=\s*(\S+)", mod, re.M)
                mv_name = m_mv_all[-1].strip() if m_mv_all else ""
                can_pitch = bool(m_cp_all and m_cp_all[-1].strip().lower() == "true")
                can_rotate = bool(m_cr_all and m_cr_all[-1].strip().lower() == "true")
                if mv_name and (can_pitch or can_rotate):
                    m_pa_all = re.findall(r"^\s*pitchAxisName\s*=\s*(\S+)", mod, re.M)
                    m_ra_all = re.findall(r"^\s*rotateAxisName\s*=\s*(\S+)", mod, re.M)
                    m_pd_all = re.findall(r"^\s*pitchAngle\s*=\s*([0-9.eE+-]+)", mod, re.M)
                    m_rd_all = re.findall(r"^\s*rotationAngle\s*=\s*([0-9.eE+-]+)", mod, re.M)
                    light_mount = {
                        "transform_name": mv_name,
                        "can_pitch": can_pitch,
                        "can_rotate": can_rotate,
                        "pitch_axis": m_pa_all[-1].strip() if m_pa_all else "X",
                        "rotate_axis": m_ra_all[-1].strip() if m_ra_all else "Y",
                        "pitch_default": float(m_pd_all[-1]) if m_pd_all else 0.0,
                        "rotate_default": float(m_rd_all[-1]) if m_rd_all else 0.0,
                    }
            elif mname in (
                "ModuleDeployableSolarPanel",
                "ModuleDeployableAntenna",
                "ModuleDeployableRadiator",
                "ModuleDeployablePart",
            ):
                man = re.search(r"^\s*animationName\s*=\s*(.+)", _strip_subblocks(mod), re.M)
                if man:
                    raw_anims.append({"module": mname, "clip_name": man.group(1).strip()})
            elif mname in ("ModuleDeployableCentrifuge", "ModuleDeployableHabitat"):
                # Extract deploy/retract clip only (never endless spin transforms); SSPXr clips run deployed->stowed.
                man = re.search(r"^\s*(?:DeployAnimationName|animationName)\s*=\s*(.+)", _strip_subblocks(mod), re.M | re.I)
                if man:
                    raw_anims.append(
                        {
                            "module": mname,
                            "clip_name": man.group(1).strip(),
                            "reverse": True,
                        }
                    )
            elif mname in ("ModuleAnimateGeneric", "ModuleAnimationGroup"):
                man = re.search(r"^\s*(?:animationName|deployAnimationName)\s*=\s*(.+)", mod, re.M)
                ms = re.search(r"^\s*startEventGUIName\s*=\s*(.+)", mod, re.M)
                me = re.search(r"^\s*endEventGUIName\s*=\s*(.+)", mod, re.M)
                if man:
                    raw_anims.append(
                        {
                            "module": mname,
                            "clip_name": man.group(1).strip(),
                            "start_gui": ms.group(1).strip() if ms else "",
                            "end_gui": me.group(1).strip() if me else "",
                        }
                    )
            elif mname in ("SCANsat", "ModuleSCANresourceScanner"):
                has_scansat = True
                man = re.search(r"^\s*animationName\s*=\s*(.+)", mod, re.M)
                if man:
                    raw_anims.append({"module": mname, "clip_name": man.group(1).strip()})
            elif mname in ("ModuleEngines", "ModuleEnginesFX"):
                m_th = re.search(r"^\s*maxThrust\s*=\s*([0-9.eE+-]+)", mod, re.M)
                m_eid = re.search(r"^\s*engineID\s*=\s*(\S+)", mod, re.M)
                m_fmc = re.search(r"^\s*flowMultCap\s*=\s*([0-9.eE+-]+)", mod, re.M)
                m_mlim = re.search(r"^\s*machLimit\s*=\s*([0-9.eE+-]+)", mod, re.M)
                curves = _extract_subblocks(mod, "atmosphereCurve")
                isp_vac = _parse_curve_value(curves[0], 0) if curves else None
                isp_sl = _parse_curve_value(curves[0], 1) if curves else None
                vel_blks = _extract_subblocks(mod, "velCurve")
                atm_blks = _extract_subblocks(mod, "atmCurve")
                vel_curve = _parse_float_curve_points(vel_blks[0]) if vel_blks else []
                atm_curve = _parse_float_curve_points(atm_blks[0]) if atm_blks else []
                props: dict[str, float] = {}
                for prop in _extract_subblocks(mod, "PROPELLANT"):
                    mpn = re.search(r"^\s*name\s*=\s*(\S+)", prop, re.M)
                    mpr = re.search(r"^\s*ratio\s*=\s*([0-9.eE+-]+)", prop, re.M)
                    if mpn:
                        props[mpn.group(1)] = float(mpr.group(1)) if mpr else 1.0
                if m_th:
                    mode_is_jet = "IntakeAir" in props
                    mode_is_srb = "SolidFuel" in props
                    mode_isp_vac = float(isp_vac) if isp_vac is not None else 0.0
                    mode_isp_sl = float(isp_sl) if isp_sl is not None else mode_isp_vac
                    max_th = float(m_th.group(1))
                    engine_modes.append(
                        {
                            "engine_id": m_eid.group(1).strip() if m_eid else "",
                            "max_thrust_kn": max_th,
                            "thrust_vac": max_th,
                            "isp_vac": mode_isp_vac,
                            "isp_sl": mode_isp_sl,
                            "requires_oxygen": mode_is_jet,
                            "vel_curve": vel_curve,
                            "atm_curve": atm_curve,
                            "flow_mult_cap": float(m_fmc.group(1)) if m_fmc else None,
                            "mach_limit": float(m_mlim.group(1)) if m_mlim else None,
                            "propellants": props,
                            "is_jet": mode_is_jet,
                            "is_rocket": not mode_is_jet,
                            "is_srb": mode_is_srb,
                        }
                    )

        engine: dict[str, Any] | None = None
        if engine_modes:
            all_props: dict[str, float] = {}
            for em in engine_modes:
                for pk, pv in em["propellants"].items():
                    all_props[pk] = max(all_props.get(pk, 0.0), pv)
            has_jet_mode = any(em["is_jet"] for em in engine_modes)
            has_rocket_mode = any(em["is_rocket"] for em in engine_modes)
            has_srb_mode = any(em["is_srb"] for em in engine_modes)
            engine = {
                "thrust_vac": max(em["thrust_vac"] for em in engine_modes),
                "isp_vac": max(em["isp_vac"] for em in engine_modes),
                "isp_sl": max(em["isp_sl"] for em in engine_modes),
                "propellants": all_props,
                "is_jet": has_jet_mode,
                "is_srb": has_srb_mode,
                "has_jet": has_jet_mode,
                "has_rocket": has_rocket_mode,
                "modes": engine_modes,
            }

        part_variants, b9_switches, b9_disabled, dynamic_nodes, flag_meshes, variant_hidden = _parse_variant_and_switch_defs(pb)
        anim_specs = _classify_anim_specs(
            raw_anims,
            raw_name=raw_name,
            title=title,
            is_cargo_bay=is_cargo_bay,
            has_science=has_science,
            has_scansat=has_scansat,
        )

        parts[key] = {
            "name": raw_name,
            "title": title,
            "category": category,
            "tech_required": tech_required,
            "tech_hidden": tech_hidden,
            "mass": round(mass, 5),
            "wet_mass": round(wet_mass, 5),
            "cost": cost,
            "crew_capacity": crew_cap,
            "scale": part_scale,
            "rescale_factor": rescale_factor,
            "com_offset_rh": com_offset_rh,
            "col_offset_rh": col_offset_rh,
            "parent_dir": parent_dir,
            "mesh": mesh_file,
            "models": models,
            "nodes": nodes,
            "resources": resources,
            "engine": engine,
            "aero": aero_spec,
            "gimbal": gimbal_spec,
            "rw_torque": [round(rw_pitch, 3), round(rw_yaw, 3), round(rw_roll, 3)],
            "drag_cube": drag_cube,
            "drag_cube_size": drag_cube_size,
            "module_hints": {
                "depth_masks": sorted(depth_masks),
                "shrouds": sorted(shrouds),
                "variant_hidden": sorted(variant_hidden),
                "part_variants": part_variants,
                "b9_switches": b9_switches,
                "b9_disabled": b9_disabled,
                "dynamic_nodes": dynamic_nodes,
                "flag_meshes": flag_meshes,
                "light_mount": light_mount,
                "jettison_modules": jettison_modules,
                "truss_nodes": truss_nodes,
                "linked_mesh": linked_mesh,
                "fairing_cfg": fairing_cfg,
                "anim_specs": anim_specs,
                "constrain_links": constrain_links,
                "is_cargo_bay": is_cargo_bay,
                "is_fairing": is_fairing,
                "is_parachute": is_parachute,
                "is_wheel": is_wheel,
                "is_control_surface": is_control_surface,
                "is_lifting_surface": is_lifting_surface,
                "lift_rating": round(lift_rating, 4),
                "has_antenna": has_antenna,
                "antenna_power": antenna_power,
                "antenna_is_external": antenna_is_external,
                "has_command": has_command,
            },
        }
    return parts


class PartConfigIndex:
    """In-memory index of ModuleManager.ConfigCache parts with title & name lookup."""

    def __init__(self, parts: dict[str, dict[str, Any]]) -> None:
        self.parts = parts
        self.by_title: dict[str, list[str]] = {}
        for key, spec in parts.items():
            tkey = self._norm_title(spec.get("title", ""))
            if tkey:
                self.by_title.setdefault(tkey, []).append(key)

    @staticmethod
    def _norm_title(title: str) -> str:
        # Normalize quotes, whitespace, and casing for reliable VAB/SPH title lookup
        t = title.replace("\u201c", '"').replace("\u201d", '"').replace("\u2019", "'")
        return re.sub(r"\s+", " ", t).strip().lower()

    @classmethod
    def load(cls, force_rebuild: bool = False) -> PartConfigIndex:
        mm_exists = MM_CACHE.exists()
        mm_mtime = MM_CACHE.stat().st_mtime if mm_exists else None
        pdb_exists = PART_DATABASE.exists()
        pdb_mtime = PART_DATABASE.stat().st_mtime if pdb_exists else None

        if not force_rebuild and STUDIO_INDEX_CACHE.exists():
            try:
                cached = json.loads(STUDIO_INDEX_CACHE.read_text(encoding="utf-8"))
                if cached.get("schema") == STUDIO_INDEX_SCHEMA and cached.get("parts"):
                    mm_ok = mm_mtime is None or abs(float(cached.get("mtime", 0.0)) - mm_mtime) < 0.01
                    cached_pdb = cached.get("pdb_mtime")
                    pdb_ok = pdb_mtime is None or (
                        cached_pdb is not None and abs(float(cached_pdb) - pdb_mtime) < 0.01
                    )
                    if mm_ok and pdb_ok:
                        return cls(cached["parts"])
            except Exception:
                pass

        if not mm_exists:
            raise FileNotFoundError(f"ModuleManager.ConfigCache not found at {MM_CACHE}")

        raw = MM_CACHE.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
        db_drag_cubes = _parse_part_database_drag_cubes()
        parts = _parse_config_cache_parts(raw, db_drag_cubes=db_drag_cubes)
        tmp_path: Path | None = None
        try:
            STUDIO_INDEX_CACHE.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=STUDIO_INDEX_CACHE.parent,
                prefix=".studio_index_",
                suffix=".tmp",
                delete=False,
            ) as tf:
                tmp_path = Path(tf.name)
                json.dump(
                    {
                        "schema": STUDIO_INDEX_SCHEMA,
                        "mtime": mm_mtime,
                        "pdb_mtime": pdb_mtime,
                        "parts": parts,
                    },
                    tf,
                )
            os.replace(tmp_path, STUDIO_INDEX_CACHE)
        except OSError:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
        return cls(parts)

    def resolve(self, name_or_title: str) -> dict[str, Any] | None:
        """Resolve a part by internal name (exact or normalized) or VAB/SPH title."""
        if not name_or_title:
            return None
        key = norm_name(name_or_title)
        if key in self.parts:
            return self.parts[key]

        tkey = self._norm_title(name_or_title)
        cands = self.by_title.get(tkey)
        if not cands:
            # Fuzzy fallback: match ignoring punctuation/quotes
            clean_q = re.sub(r'[^a-z0-9 ]+', '', tkey)
            for tk, keys in self.by_title.items():
                if re.sub(r'[^a-z0-9 ]+', '', tk) == clean_q:
                    cands = keys
                    break
        if not cands:
            return None

        # Prefer visible (non-hidden, category != none) parts
        def _rank(k: str) -> tuple[int, int, str]:
            sp = self.parts[k]
            hidden = 1 if (sp.get("tech_hidden") or sp.get("category", "").lower() == "none") else 0
            has_models = 0 if (sp.get("models") or sp.get("mesh")) else 1
            return (hidden, has_models, k)

        cands_sorted = sorted(cands, key=_rank)
        return self.parts[cands_sorted[0]]


# ---------------------------------------------------------------------------
# Path Resolution & Geometry Extraction
# ---------------------------------------------------------------------------


def _resolve_mu_path(rel_model: str, parent_dir: str = "") -> Path | None:
    """Resolve a MODEL{model=...} or legacy mesh path under GameData/."""
    clean = rel_model.strip().replace("\\", "/").lstrip("/")
    if not clean:
        return None
    candidates: list[Path] = []
    if clean.lower().endswith(".mu"):
        candidates.append(GAMEDATA_DIR / clean)
        if parent_dir:
            candidates.append(GAMEDATA_DIR / parent_dir / clean)
    else:
        candidates.append(GAMEDATA_DIR / f"{clean}.mu")
        if parent_dir:
            candidates.append(GAMEDATA_DIR / parent_dir / f"{clean}.mu")

    for cand in candidates:
        if cand.is_file():
            return cand

    # Case-insensitive directory scan fallback (useful on case-sensitive filesystems)
    for cand in candidates:
        parent = cand.parent
        if parent.is_dir():
            target_low = cand.name.lower()
            for child in parent.iterdir():
                if child.name.lower() == target_low and child.is_file():
                    return child
    return None


def _resolve_part_models(spec: dict[str, Any]) -> list[tuple[Path, Vec3, Vec3, Vec3]]:
    """Return list of (mu_path, pos, rot_euler_deg, scale) for a PartSpec."""
    rf = float(spec.get("rescale_factor", 1.25))
    models = spec.get("models") or []
    resolved: list[tuple[Path, Vec3, Vec3, Vec3]] = []

    if models:
        for m in models:
            p = _resolve_mu_path(m["model"], spec.get("parent_dir", ""))
            if p is None:
                continue
            pos = tuple(float(v) * rf for v in m.get("position", [0.0, 0.0, 0.0]))  # type: ignore[assignment]
            rot = tuple(float(v) for v in m.get("rotation", [0.0, 0.0, 0.0]))  # type: ignore[assignment]
            scl = tuple(float(v) * rf for v in m.get("scale", [1.0, 1.0, 1.0]))  # type: ignore[assignment]
            resolved.append((p, pos, rot, scl))
        return resolved

    # Legacy `mesh = model.mu` or single .mu in parent_dir
    pdir = spec.get("parent_dir", "")
    mesh_name = spec.get("mesh") or "model.mu"
    p = _resolve_mu_path(mesh_name, pdir)
    if p is None and pdir:
        folder = GAMEDATA_DIR / pdir
        if folder.is_dir():
            mus = sorted(f for f in folder.glob("*.mu") if "mask" not in f.name.lower())
            if mus:
                p = mus[0]
    if p is not None:
        resolved.append((p, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (rf, rf, rf)))
    return resolved


def resolve_part_mu_paths(spec: dict[str, Any]) -> list[Path]:
    """Return resolved .mu file paths referenced by a PartSpec."""
    return [p for p, _, _, _ in _resolve_part_models(spec)]


def _compute_smooth_normals(positions: list[float], indices: list[int]) -> list[float]:
    """Compute area-weighted vertex normals in Three.js RH coordinates."""
    n_verts = len(positions) // 3
    acc = [0.0] * (n_verts * 3)
    for k in range(0, len(indices) - 2, 3):
        i0, i1, i2 = indices[k], indices[k + 1], indices[k + 2]
        if i0 >= n_verts or i1 >= n_verts or i2 >= n_verts:
            continue
        p0x, p0y, p0z = positions[3 * i0], positions[3 * i0 + 1], positions[3 * i0 + 2]
        e1x, e1y, e1z = positions[3 * i1] - p0x, positions[3 * i1 + 1] - p0y, positions[3 * i1 + 2] - p0z
        e2x, e2y, e2z = positions[3 * i2] - p0x, positions[3 * i2 + 1] - p0y, positions[3 * i2 + 2] - p0z
        nx = e1y * e2z - e1z * e2y
        ny = e1z * e2x - e1x * e2z
        nz = e1x * e2y - e1y * e2x
        for idx in (i0, i1, i2):
            acc[3 * idx] += nx
            acc[3 * idx + 1] += ny
            acc[3 * idx + 2] += nz

    out = [0.0] * (n_verts * 3)
    for i in range(n_verts):
        nx, ny, nz = acc[3 * i], acc[3 * i + 1], acc[3 * i + 2]
        ln = math.sqrt(nx * nx + ny * ny + nz * nz)
        if ln > 1e-10:
            inv = 1.0 / ln
            out[3 * i] = round(nx * inv, 4)
            out[3 * i + 1] = round(ny * inv, 4)
            out[3 * i + 2] = round(nz * inv, 4)
        else:
            out[3 * i + 1] = 1.0
    return out


def _make_fallback_box_mesh(spec: dict[str, Any] | None, part_name: str) -> dict[str, Any]:
    """Generate a clean parametric box fallback mesh so the 3D viewer never crashes."""
    sx, sy, sz = (1.0, 1.0, 1.0)
    if spec and spec.get("drag_cube_size"):
        ds = spec["drag_cube_size"]
        sx = max(0.15, float(ds[0]))
        sy = max(0.15, float(ds[1]))
        sz = max(0.15, float(ds[2]))
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5

    # 24 vertices (4 per face for crisp flat normals), CCW outward in Three.js RH
    faces = [
        # +Z
        ((-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz), (0.0, 0.0, 1.0)),
        # -Z
        ((hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz), (0.0, 0.0, -1.0)),
        # +X
        ((hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz), (1.0, 0.0, 0.0)),
        # -X
        ((-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz), (-1.0, 0.0, 0.0)),
        # +Y
        ((-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (-hx, hy, -hz), (0.0, 1.0, 0.0)),
        # -Y
        ((-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz), (0.0, -1.0, 0.0)),
    ]
    positions: list[float] = []
    normals: list[float] = []
    indices: list[int] = []
    for fidx, (v0, v1, v2, v3, n) in enumerate(faces):
        base = fidx * 4
        for v in (v0, v1, v2, v3):
            positions.extend([round(v[0], 4), round(v[1], 4), round(v[2], 4)])
            normals.extend([n[0], n[1], n[2]])
        indices.extend([base, base + 1, base + 2, base, base + 2, base + 3])

    return {
        "part_name": spec["name"] if spec else part_name,
        "title": spec["title"] if spec else part_name,
        "bounds": {
            "min": [round(-hx, 4), round(-hy, 4), round(-hz, 4)],
            "max": [round(hx, 4), round(hy, 4), round(hz, 4)],
            "size": [round(sx, 4), round(sy, 4), round(sz, 4)],
            "center": [0.0, 0.0, 0.0],
        },
        "submeshes": [
            {
                "name": "fallback_box",
                "path": "fallback_box",
                "positions": positions,
                "normals": normals,
                "indices": indices,
                "is_cover": False,
                "is_shroud": False,
                "is_truss": False,
                "default_visible": True,
            }
        ],
        "animations": [],
        "vertex_count": 24,
        "triangle_count": 12,
        "fallback": True,
    }


def _should_skip_node(
    node: MuNode,
    hard_skip_names: set[str],
    materials: list[MuMaterial],
    *,
    skip_icon_hidden: bool = False,
) -> bool:
    name_low = node.name.lower()
    if node.name in hard_skip_names or name_low in hard_skip_names:
        return True
    if _SKIP_NAME_RE.search(node.name):
        return True
    # Unity layer 21 = Part Triggers (airlocks/ladders), layer 26 = WheelCollidersIgnore
    if node.layer in (21, 26):
        return True
    # Icon_Only = VAB part-picker dummy (e.g. FairingIconDummy); note Icon_Hidden IS shown in flight
    # except on stowed parachutes (where canopies and riser strops are tagged Icon_Hidden).
    if node.tag:
        tag_low = node.tag.lower()
        if tag_low in ("airlock", "ladder", "icon_only"):
            return True
        if skip_icon_hidden and tag_low == "icon_hidden":
            return True
    # Check material shaders/names if available (skip invisible depth masks, particles, and volumetric flares/glows)
    if node.material_indices and materials:
        used_mats = [materials[idx] for idx in node.material_indices if 0 <= idx < len(materials)]
        if used_mats and all(
            (
                "depthmask" in m.shader.lower()
                or "particle" in m.shader.lower()
                or "additive" in m.shader.lower()
                or "unlit transparent" in m.shader.lower()
                or m.shader.lower() in ("legacy_12", "legacy_14", "legacy_15")
                or any(tok in m.name.lower() for tok in ("flare", "lightcone", "lightbeam", "spotlightcone", "glare"))
            )
            for m in used_mats
        ):
            return True
    return False


# ---------------------------------------------------------------------------
# .mu Animation Keyframe Evaluation & Hierarchy Pose Sampling
# ---------------------------------------------------------------------------

ANIM_SAMPLE_COUNT = 9

_TRANSFORM_PROP_PREFIXES = (
    "m_LocalPosition.",
    "m_LocalRotation.",
    "localEulerAnglesRaw.",
    "m_LocalEulerAnglesHint.",
    "localEulerAngles.",
    "m_LocalScale.",
)


def _eval_curve(curve: MuAnimCurve, t: float) -> float:
    """Evaluate a Unity AnimationCurve at time t via cubic Hermite spline interpolation."""
    keys = curve.keys
    if not keys:
        return 0.0
    if len(keys) == 1 or t <= keys[0].time:
        return keys[0].value
    if t >= keys[-1].time:
        return keys[-1].value

    # Binary search for segment [k0, k1] with k0.time <= t <= k1.time
    lo, hi = 0, len(keys) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if keys[mid].time <= t:
            lo = mid
        else:
            hi = mid

    k0, k1 = keys[lo], keys[hi]
    dt = k1.time - k0.time
    if dt <= 1e-9:
        return k0.value
    u = (t - k0.time) / dt
    if not (math.isfinite(k0.out_tangent) and math.isfinite(k1.in_tangent)):
        return k0.value
    u2 = u * u
    u3 = u2 * u
    h00 = 2.0 * u3 - 3.0 * u2 + 1.0
    h10 = u3 - 2.0 * u2 + u
    h01 = -2.0 * u3 + 3.0 * u2
    h11 = u3 - u2
    val = h00 * k0.value + h10 * dt * k0.out_tangent + h01 * k1.value + h11 * dt * k1.in_tangent
    if not math.isfinite(val):
        return k0.value + u * (k1.value - k0.value)
    return val


def _collect_mu_clips(root: MuNode) -> list[tuple[MuNode, MuAnimClip]]:
    """Collect all (host_node, clip) pairs in a MuModel hierarchy."""
    found: list[tuple[MuNode, MuAnimClip]] = []

    def _walk(n: MuNode) -> None:
        for anim in n.animations:
            for clip in anim.clips:
                found.append((n, clip))
        for ch in n.children:
            _walk(ch)

    _walk(root)
    return found


def _parse_axis_vec(axis_name: str, default: Vec3) -> Vec3:
    tok = (axis_name or "").strip().upper()
    if tok in ("X", "+X"):
        return (1.0, 0.0, 0.0)
    if tok in ("-X", "X-"):
        return (-1.0, 0.0, 0.0)
    if tok in ("Y", "+Y"):
        return (0.0, 1.0, 0.0)
    if tok in ("-Y", "Y-"):
        return (0.0, -1.0, 0.0)
    if tok in ("Z", "+Z"):
        return (0.0, 0.0, 1.0)
    if tok in ("-Z", "Z-"):
        return (0.0, 0.0, -1.0)
    return default


def _light_mount_rot_override(light_mount: dict[str, Any] | None) -> tuple[str, Quat] | None:
    """Compute KSP ModuleLight.OnStart() movementTransform.localRotation override (replaces .mu rot)."""
    if not light_mount:
        return None
    mv_name = str(light_mount.get("transform_name") or "").strip().lower()
    if not mv_name:
        return None
    q: Quat = (0.0, 0.0, 0.0, 1.0)
    if light_mount.get("can_rotate"):
        rot_deg = float(light_mount.get("rotate_default", 0.0))
        if abs(rot_deg) > 1e-6:
            q = quat_mul(q, quat_from_axis_angle(_parse_axis_vec(str(light_mount.get("rotate_axis", "Y")), (0.0, 1.0, 0.0)), rot_deg))
    if light_mount.get("can_pitch"):
        pitch_deg = float(light_mount.get("pitch_default", 0.0))
        if abs(pitch_deg) > 1e-6:
            q = quat_mul(q, quat_from_axis_angle(_parse_axis_vec(str(light_mount.get("pitch_axis", "X")), (1.0, 0.0, 0.0)), pitch_deg))
    return (mv_name, quat_normalize(q))


def _evaluate_clip_poses(
    mu_root: MuNode,
    model_mat: Mat4,
    host_node: MuNode,
    clip: MuAnimClip,
    *,
    reverse: bool = False,
    n_samples: int = ANIM_SAMPLE_COUNT,
    rot_override: tuple[str, Quat] | None = None,
) -> tuple[list[dict[int, Mat4]], list[dict[str, Mat4]]] | None:
    """Evaluate world-space Unity LH transforms across n_samples for one MuAnimClip."""
    curves_by_path: dict[str, list[MuAnimCurve]] = {}
    t_min = float("inf")
    t_max = float("-inf")
    for cv in clip.curves:
        if not cv.prop.startswith(_TRANSFORM_PROP_PREFIXES) or not cv.keys:
            continue
        curves_by_path.setdefault(cv.path, []).append(cv)
        if cv.keys[0].time < t_min:
            t_min = cv.keys[0].time
        if cv.keys[-1].time > t_max:
            t_max = cv.keys[-1].time

    if not curves_by_path or not math.isfinite(t_min) or t_max <= t_min + 1e-6:
        return None

    curves_by_path_low: dict[str, list[MuAnimCurve]] = {}
    for cp, cvs in curves_by_path.items():
        curves_by_path_low.setdefault(cp.lower(), []).extend(cvs)

    # Map node id -> relative path from host_node
    rel_paths: dict[int, str] = {}

    def _index_rel(n: MuNode, cur: str) -> None:
        rel_paths[id(n)] = cur
        for ch in n.children:
            ch_p = f"{cur}/{ch.name}" if cur else ch.name
            _index_rel(ch, ch_p)

    _index_rel(host_node, "")

    poses_by_id: list[dict[int, Mat4]] = []
    poses_by_name: list[dict[str, Mat4]] = []

    for si in range(n_samples):
        u = si / float(max(1, n_samples - 1))
        t_clip = (t_max - u * (t_max - t_min)) if reverse else (t_min + u * (t_max - t_min))

        id_map: dict[int, Mat4] = {}
        name_map: dict[str, Mat4] = {}

        def _eval_tree(n: MuNode, parent_mat: Mat4, is_root: bool = False) -> None:
            rp = rel_paths.get(id(n))
            cvs = None
            if rp is not None:
                cvs = curves_by_path.get(rp)
                if cvs is None:
                    cvs = curves_by_path_low.get(rp.lower())

            if is_root and not cvs:
                local_mat = MAT4_IDENTITY
            else:
                px, py, pz = (0.0, 0.0, 0.0) if is_root else n.local_pos
                if is_root:
                    rx, ry, rz, rw = (0.0, 0.0, 0.0, 1.0)
                elif rot_override is not None and n.name.lower() == rot_override[0]:
                    rx, ry, rz, rw = rot_override[1]
                else:
                    rx, ry, rz, rw = n.local_rot
                sx, sy, sz = (1.0, 1.0, 1.0) if is_root else n.local_scale

                if cvs:
                    has_q = False
                    has_e = False
                    ex, ey, ez = 0.0, 0.0, 0.0
                    e_set: set[str] = set()
                    for cv in cvs:
                        v = _eval_curve(cv, t_clip)
                        prop = cv.prop
                        if prop == "m_LocalPosition.x":
                            px = v
                        elif prop == "m_LocalPosition.y":
                            py = v
                        elif prop == "m_LocalPosition.z":
                            pz = v
                        elif prop == "m_LocalRotation.x":
                            rx = v
                            has_q = True
                        elif prop == "m_LocalRotation.y":
                            ry = v
                            has_q = True
                        elif prop == "m_LocalRotation.z":
                            rz = v
                            has_q = True
                        elif prop == "m_LocalRotation.w":
                            rw = v
                            has_q = True
                        elif prop.startswith(("localEulerAnglesRaw.", "m_LocalEulerAnglesHint.", "localEulerAngles.")):
                            axis = prop[-1]
                            if not has_e:
                                has_e = True
                                ex, ey, ez = quat_to_unity_euler((rx, ry, rz, rw))
                            if axis == "x":
                                ex = v
                                e_set.add("x")
                            elif axis == "y":
                                ey = v
                                e_set.add("y")
                            elif axis == "z":
                                ez = v
                                e_set.add("z")
                        elif prop == "m_LocalScale.x":
                            sx = v
                        elif prop == "m_LocalScale.y":
                            sy = v
                        elif prop == "m_LocalScale.z":
                            sz = v

                    if has_q:
                        rx, ry, rz, rw = quat_normalize((rx, ry, rz, rw))
                    elif has_e:
                        rx, ry, rz, rw = unity_euler_to_quat(ex, ey, ez)

                local_mat = mat4_from_trs((px, py, pz), (rx, ry, rz, rw), (sx, sy, sz))

            wmat = mat4_mul(parent_mat, local_mat)
            id_map[id(n)] = wmat
            if n.name and n.name not in name_map:
                name_map[n.name] = wmat
            for ch in n.children:
                _eval_tree(ch, wmat, False)

        _eval_tree(mu_root, model_mat, True)
        poses_by_id.append(id_map)
        poses_by_name.append(name_map)

    return poses_by_id, poses_by_name


def _evaluate_aerosurface_poses(
    mu_root: MuNode,
    model_mat: Mat4,
    transform_name: str,
    ctrl_range_deg: float,
    *,
    n_samples: int = ANIM_SAMPLE_COUNT,
) -> tuple[list[dict[int, Mat4]], list[dict[str, Mat4]]] | None:
    """Synthesize clean deployment pose samples for ModuleAeroSurface (e.g. A.I.R.B.R.A.K.E.S Flap)."""
    target_low = transform_name.lower()
    found_target = False

    def _has_target(n: MuNode) -> bool:
        if n.name.lower() == target_low:
            return True
        return any(_has_target(ch) for ch in n.children)

    found_target = _has_target(mu_root)
    if not found_target:
        return None

    poses_by_id: list[dict[int, Mat4]] = []
    poses_by_name: list[dict[str, Mat4]] = []
    for si in range(n_samples):
        u = si / float(max(1, n_samples - 1))
        # Negative rotation around Flap's local +X lifts the aft blade outward (+Y dorsal in SPH)
        q_delta = quat_from_axis_angle((1.0, 0.0, 0.0), -ctrl_range_deg * u)
        id_map: dict[int, Mat4] = {}
        name_map: dict[str, Mat4] = {}

        def _walk(n: MuNode, parent_mat: Mat4, is_root: bool = False) -> None:
            if is_root:
                local_mat = MAT4_IDENTITY
            else:
                rot = quat_mul(n.local_rot, q_delta) if n.name.lower() == target_low else n.local_rot
                local_mat = mat4_from_trs(n.local_pos, rot, n.local_scale)
            wmat = mat4_mul(parent_mat, local_mat)
            id_map[id(n)] = wmat
            if n.name and n.name not in name_map:
                name_map[n.name] = wmat
            for ch in n.children:
                _walk(ch, wmat, False)

        _walk(mu_root, model_mat, True)
        poses_by_id.append(id_map)
        poses_by_name.append(name_map)

    return poses_by_id, poses_by_name


def _align_anim_samples(samples: list[list[float]]) -> tuple[list[list[float]], bool]:
    """Enforce quaternion hemisphere continuity across samples and detect actual motion."""
    if not samples:
        return samples, False
    aligned: list[list[float]] = [list(samples[0])]
    s0 = aligned[0]
    moved = False
    for i in range(1, len(samples)):
        cur = list(samples[i])
        prev = aligned[i - 1]
        dot_prev = prev[3] * cur[3] + prev[4] * cur[4] + prev[5] * cur[5] + prev[6] * cur[6]
        if dot_prev < 0.0:
            cur[3] = -cur[3]
            cur[4] = -cur[4]
            cur[5] = -cur[5]
            cur[6] = -cur[6]
        aligned.append(cur)
        if not moved:
            dp = abs(cur[0] - s0[0]) + abs(cur[1] - s0[1]) + abs(cur[2] - s0[2])
            ds = abs(cur[7] - s0[7]) + abs(cur[8] - s0[8]) + abs(cur[9] - s0[9])
            dot0 = abs(s0[3] * cur[3] + s0[4] * cur[4] + s0[5] * cur[5] + s0[6] * cur[6])
            if dp > 5e-4 or ds > 5e-4 or (1.0 - min(1.0, dot0)) > 1e-6:
                moved = True
    return aligned, moved


def _has_negative_scale(samples: list[list[float]]) -> bool:
    """Return True if the first non-degenerate animation sample has a negative scale determinant."""
    for s in samples:
        det_s = s[7] * s[8] * s[9]
        if abs(det_s) > 1e-9:
            return det_s < 0.0
    return False


def _bake_mesh_geometry_rh(
    verts_lh: list[float],
    normals_lh: list[float],
    all_indices: list[int],
    xform_lh: Mat4,
    *,
    invert_winding: bool = False,
) -> tuple[list[float], list[float], list[int]]:
    """Transform LH mesh vertices/normals by xform_lh and convert to Three.js RH (x, y, -z).

    When ``invert_winding=True`` (used for animated submeshes whose runtime Three.js scale has
    negative determinant), triangle winding is reversed so the runtime reflection restores CCW
    front-facing normals.
    """
    n_verts = len(verts_lh) // 3
    det = mat4_det3(xform_lh)
    nmat = mat4_normal_mat3(xform_lh)
    m00, m01, m02, m03 = xform_lh[0]
    m10, m11, m12, m13 = xform_lh[1]
    m20, m21, m22, m23 = xform_lh[2]

    positions: list[float] = [0.0] * (n_verts * 3)
    for i in range(n_verts):
        vx, vy, vz = verts_lh[3 * i], verts_lh[3 * i + 1], verts_lh[3 * i + 2]
        wx = m00 * vx + m01 * vy + m02 * vz + m03
        wy = m10 * vx + m11 * vy + m12 * vz + m13
        wz = m20 * vx + m21 * vy + m22 * vz + m23
        positions[3 * i] = round(wx, 4)
        positions[3 * i + 1] = round(wy, 4)
        positions[3 * i + 2] = round(-wz, 4)

    flip_winding = (det >= 0.0) ^ invert_winding
    indices: list[int] = []
    for k in range(0, len(all_indices) - 2, 3):
        i0, i1, i2 = all_indices[k], all_indices[k + 1], all_indices[k + 2]
        if 0 <= i0 < n_verts and 0 <= i1 < n_verts and 0 <= i2 < n_verts:
            if flip_winding:
                indices.extend((i0, i2, i1))
            else:
                indices.extend((i0, i1, i2))

    if len(normals_lh) == n_verts * 3:
        n00, n01, n02 = nmat[0]
        n10, n11, n12 = nmat[1]
        n20, n21, n22 = nmat[2]
        normals: list[float] = [0.0] * (n_verts * 3)
        for i in range(n_verts):
            nx, ny, nz = normals_lh[3 * i], normals_lh[3 * i + 1], normals_lh[3 * i + 2]
            wx = n00 * nx + n01 * ny + n02 * nz
            wy = n10 * nx + n11 * ny + n12 * nz
            wz = n20 * nx + n21 * ny + n22 * nz
            ln = math.sqrt(wx * wx + wy * wy + wz * wz)
            if ln > 1e-10:
                inv = 1.0 / ln
                normals[3 * i] = round(wx * inv, 4)
                normals[3 * i + 1] = round(wy * inv, 4)
                normals[3 * i + 2] = round(-wz * inv, 4)
            else:
                normals[3 * i + 1] = 1.0
    else:
        normals = _compute_smooth_normals(positions, indices)
        if invert_winding:
            normals = [round(-v, 4) for v in normals]

    return positions, normals, indices


def _hinge_from_mat4_lh(m_lh: Mat4, *, align_pos_x: bool = False) -> tuple[list[float], list[float]]:
    """Extract Three.js RH hinge (pivot, local_+X_axis) from a Unity LH world matrix."""
    pivot = [round(m_lh[0][3], 5) + 0.0, round(m_lh[1][3], 5) + 0.0, round(-m_lh[2][3], 5) + 0.0]
    ax, ay, az = m_lh[0][0], m_lh[1][0], m_lh[2][0]
    ln = math.sqrt(ax * ax + ay * ay + az * az)
    if ln > 1e-9:
        inv = 1.0 / ln
        rx, ry, rz = ax * inv, ay * inv, -az * inv
        if align_pos_x and abs(rx) > 0.5 and rx < 0.0:
            rx, ry, rz = -rx, -ry, -rz
        axis = [round(rx, 5) + 0.0, round(ry, 5) + 0.0, round(rz, 5) + 0.0]
    else:
        axis = [1.0, 0.0, 0.0]
    return pivot, axis


def build_part_mesh(part_name_or_title: str, index: PartConfigIndex) -> dict[str, Any]:
    """Resolve a part, parse its .mu model(s), evaluate animations, and return Three.js RH JSON."""
    spec = index.resolve(part_name_or_title)
    if spec is None:
        return _make_fallback_box_mesh(None, part_name_or_title)

    model_entries = _resolve_part_models(spec)
    if not model_entries:
        return _make_fallback_box_mesh(spec, part_name_or_title)

    hints = spec.get("module_hints", {})
    hard_skip_names = {n for n in hints.get("depth_masks", [])} | {n.lower() for n in hints.get("depth_masks", [])}
    linked_mesh = hints.get("linked_mesh") or {}
    for lm_key in ("line", "target_anchor", "target_cap", "target_collider"):
        lm_name = linked_mesh.get(lm_key)
        if lm_name:
            hard_skip_names.add(lm_name)
            hard_skip_names.add(lm_name.lower())
    default_hidden_names = {n.lower() for n in hints.get("variant_hidden", [])}
    shroud_names = {n.lower() for n in hints.get("shrouds", [])}
    has_jettison = bool(hints.get("jettison_modules") or shroud_names)
    truss_names = {t["root_object"].lower() for t in hints.get("truss_nodes", []) if t.get("root_object")}
    is_cargo_bay = bool(hints.get("is_cargo_bay", False))
    is_fairing = bool(hints.get("is_fairing", False))
    is_parachute = bool(hints.get("is_parachute", False))
    anim_specs: list[dict[str, Any]] = list(hints.get("anim_specs") or [])
    light_rot_override = _light_mount_rot_override(hints.get("light_mount"))
    aero_spec: dict[str, Any] | None = spec.get("aero")
    gimbal_spec: dict[str, Any] | None = spec.get("gimbal")
    constrain_links: list[list[str]] = list(hints.get("constrain_links") or [])

    submeshes: list[dict[str, Any]] = []
    animations_out: list[dict[str, Any]] = []
    total_verts = 0
    total_tris = 0
    anim_counter = 0

    for mu_path, m_pos, m_rot_euler, m_scale in model_entries:
        try:
            mu = parse_mu_file(mu_path)
        except Exception:
            continue

        model_mat = mat4_from_trs(m_pos, unity_euler_to_quat(*m_rot_euler), m_scale)
        mu_clips = _collect_mu_clips(mu.root)

        # Evaluate active animation tracks for this .mu model
        evaluated_tracks: list[dict[str, Any]] = []
        used_clip_ids: set[int] = set()

        for aspec in anim_specs:
            mod = aspec.get("module", "")
            clip_target = aspec.get("clip_name", "")
            poses_res = None
            if mod == "ModuleAeroSurface":
                poses_res = _evaluate_aerosurface_poses(
                    mu.root,
                    model_mat,
                    aspec.get("transform_name", "Flap"),
                    float(aspec.get("ctrl_range", 70.0)),
                )
            elif mu_clips:
                matched: tuple[MuNode, MuAnimClip] | None = None
                if clip_target:
                    for host, cl in mu_clips:
                        if cl.name.lower() == clip_target.lower():
                            matched = (host, cl)
                            break
                if matched is None and len(mu_clips) == 1 and id(mu_clips[0][1]) not in used_clip_ids:
                    matched = mu_clips[0]
                if matched is not None and id(matched[1]) not in used_clip_ids:
                    used_clip_ids.add(id(matched[1]))
                    poses_res = _evaluate_clip_poses(
                        mu.root,
                        model_mat,
                        matched[0],
                        matched[1],
                        reverse=bool(aspec.get("reverse", False)),
                        rot_override=light_rot_override,
                    )

            if poses_res is not None:
                anim_id = f"{aspec['category']}_{anim_counter}"
                anim_counter += 1
                evaluated_tracks.append(
                    {
                        "id": anim_id,
                        "category": aspec["category"],
                        "label": aspec["label"],
                        "default_t": float(aspec.get("default_t", 0.0)),
                        "poses_by_id": poses_res[0],
                        "poses_by_name": poses_res[1],
                        "submesh_indices": [],
                    }
                )

        # Build rest-pose bone lookup & subtree membership for hinge/gimbal tagging
        rest_by_name: dict[str, Mat4] = {}
        rest_by_name_low: dict[str, Mat4] = {}
        desc_names_by_low: dict[str, set[str]] = {}
        desc_ids_by_low: dict[str, set[int]] = {}

        def _index_rest(n: MuNode, pmat: Mat4, is_root: bool = False) -> tuple[set[str], set[int]]:
            nlow = n.name.lower() if n.name else ""
            if is_root:
                lmat = MAT4_IDENTITY
            else:
                lrot = light_rot_override[1] if (light_rot_override is not None and nlow == light_rot_override[0]) else n.local_rot
                lmat = mat4_from_trs(n.local_pos, lrot, n.local_scale)
            wmat = mat4_mul(pmat, lmat)
            if n.name and (not is_root or n.name not in rest_by_name):
                rest_by_name[n.name] = wmat
            if nlow and (not is_root or nlow not in rest_by_name_low):
                rest_by_name_low[nlow] = wmat
            names_here: set[str] = {nlow} if nlow else set()
            ids_here: set[int] = {id(n)}
            for ch in n.children:
                cn, ci = _index_rest(ch, wmat, False)
                names_here |= cn
                ids_here |= ci
            if nlow:
                desc_names_by_low.setdefault(nlow, set()).update(names_here)
                desc_ids_by_low.setdefault(nlow, set()).update(ids_here)
            return names_here, ids_here

        _index_rest(mu.root, model_mat, True)

        # Resolve control-surface hinge metadata (ModuleControlSurface)
        ctrl_hinge_info: dict[str, Any] | None = None
        ctrl_node_ids: set[int] = set()
        ctrl_bone_names: set[str] = set()
        if aero_spec and aero_spec.get("type") == "control" and float(aero_spec.get("ctrl_range_deg", 0.0)) > 0.0:
            ct_name = str(aero_spec.get("transform_name") or "obj_ctrlSrf").strip().lower()
            matched_ctrl_key: str | None = ct_name if ct_name in rest_by_name_low else None
            if matched_ctrl_key is None:
                for k in rest_by_name_low:
                    if _CTRL_FALLBACK_RE.search(k):
                        matched_ctrl_key = k
                        break
            if matched_ctrl_key is not None:
                c_piv, c_axis = _hinge_from_mat4_lh(rest_by_name_low[matched_ctrl_key], align_pos_x=True)
                ctrl_hinge_info = {
                    "pivot": c_piv,
                    "axis": c_axis,
                    "max_deg": float(aero_spec["ctrl_range_deg"]),
                    "kind": "control",
                }
                ctrl_node_ids = set(desc_ids_by_low.get(matched_ctrl_key, set()))
                ctrl_bone_names = set(desc_names_by_low.get(matched_ctrl_key, set()))

        # Resolve engine gimbal nozzle hinge metadata (ModuleGimbal + FXModuleConstrainPosition)
        gimbal_hinge_info: dict[str, Any] | None = None
        gimbal_node_ids: set[int] = set()
        gimbal_desc_names: set[str] = set()
        matched_g_key: str | None = None
        gimbal_pivot_by_bone_low: dict[str, list[float]] = {}
        if gimbal_spec and float(gimbal_spec.get("range_deg", 0.0)) > 0.0:
            gt_name = str(gimbal_spec.get("transform_name") or "Gimbal").strip().lower()
            matched_g_key = gt_name if gt_name in rest_by_name_low else None
            if matched_g_key is None:
                for k in rest_by_name_low:
                    if "gimbal" in k:
                        matched_g_key = k
                        break
            if matched_g_key is None:
                for k in rest_by_name_low:
                    if "thrusttransform" in k:
                        matched_g_key = k
                        break
            if matched_g_key is not None:
                g_piv, _ = _hinge_from_mat4_lh(rest_by_name_low[matched_g_key])
                gimbal_desc_names = set(desc_names_by_low.get(matched_g_key, set()))
                gimbal_node_ids = set(desc_ids_by_low.get(matched_g_key, set()))

                # Map each descendant bone/node under each matched_g_key instance to that instance's exact pivot
                def _map_gimbal_pivots(
                    n: MuNode,
                    pmat: Mat4,
                    cur_piv: list[float] | None,
                    is_root_n: bool = False,
                ) -> None:
                    lmat = MAT4_IDENTITY if is_root_n else mat4_from_trs(n.local_pos, n.local_rot, n.local_scale)
                    wmat = mat4_mul(pmat, lmat)
                    nlow = n.name.lower() if n.name else ""
                    piv = cur_piv
                    if nlow == matched_g_key:
                        piv, _ = _hinge_from_mat4_lh(wmat)
                    if piv is not None and nlow:
                        gimbal_pivot_by_bone_low[nlow] = piv
                    for ch in n.children:
                        _map_gimbal_pivots(ch, wmat, piv, False)

                _map_gimbal_pivots(mu.root, model_mat, None, True)

                # Propagate FXModuleConstrainPosition movers linked to targets under the gimbal node
                for tgt_n, mov_n in constrain_links:
                    tl = tgt_n.lower()
                    if tl in gimbal_desc_names:
                        ml = mov_n.lower()
                        gimbal_desc_names |= desc_names_by_low.get(ml, set())
                        gimbal_node_ids |= desc_ids_by_low.get(ml, set())
                        if tl in gimbal_pivot_by_bone_low:
                            for dn in desc_names_by_low.get(ml, set()):
                                gimbal_pivot_by_bone_low.setdefault(dn, gimbal_pivot_by_bone_low[tl])
            else:
                g_piv = [0.0, 0.0, 0.0]
            gimbal_hinge_info = {
                "pivot": g_piv,
                "max_deg": float(gimbal_spec["range_deg"]),
            }

        def _walk(
            node: MuNode,
            parent_mat: Mat4,
            path_prefix: str,
            ancestor_hard_skip: bool,
            ancestor_default_hidden: bool,
            ancestor_shroud: bool,
            ancestor_truss: bool,
            active_gimbal_pivot: list[float] | None = None,
            is_root: bool = False,
        ) -> None:
            nonlocal total_verts, total_tris
            node_name = node.name or "mesh"
            cur_path = f"{path_prefix}/{node_name}" if path_prefix else node_name
            name_low = node_name.lower()
            if is_root:
                local_mat = MAT4_IDENTITY
            else:
                lrot = (
                    light_rot_override[1]
                    if (light_rot_override is not None and name_low == light_rot_override[0])
                    else node.local_rot
                )
                local_mat = mat4_from_trs(node.local_pos, lrot, node.local_scale)
            world_mat = mat4_mul(parent_mat, local_mat)

            cur_gimbal_pivot = active_gimbal_pivot
            if matched_g_key is not None and name_low == matched_g_key:
                cur_gimbal_pivot, _ = _hinge_from_mat4_lh(world_mat)

            is_hard_skip = ancestor_hard_skip or _should_skip_node(
                node, hard_skip_names, mu.materials, skip_icon_hidden=is_parachute
            )
            is_def_hidden = ancestor_default_hidden or (name_low in default_hidden_names)
            is_shroud = ancestor_shroud or (name_low in shroud_names) or (
                has_jettison and bool(_SHROUD_NAME_RE.search(node_name))
            )
            is_truss = ancestor_truss or (name_low in truss_names) or (
                is_fairing and bool(_TRUSS_NAME_RE.search(node_name))
            )

            # AutoTruss/Hider is a 4-vert container whose children (Cap1..6, Truss1..6) ARE real truss meshes
            is_hider_dummy = name_low == "hider" and node.mesh is not None and (len(node.mesh.verts) // 3) <= 4
            if not is_hard_skip and not is_hider_dummy and node.has_renderer and node.mesh is not None:
                mesh = node.mesh
                n_verts = len(mesh.verts) // 3
                all_indices: list[int] = []
                for tri_list in mesh.submeshes:
                    all_indices.extend(tri_list)

                if n_verts > 0 and len(all_indices) >= 3:
                    # Case A: SkinnedMeshRenderer (animated OR static bones) -> split cleanly by dominant bone
                    handled_skinned = False
                    if (
                        node.is_skinned
                        and node.bones
                        and len(mesh.bone_weights) == n_verts
                        and len(mesh.bindposes) >= len(node.bones)
                    ):
                        # Find first track where any bone of this skinned mesh moves
                        skin_track: dict[str, Any] | None = None
                        bone_samples: dict[int, tuple[list[list[float]], bool]] = {}
                        for trk in evaluated_tracks:
                            any_bone_moved = False
                            cand_samples: dict[int, tuple[list[list[float]], bool]] = {}
                            for b_idx, b_name in enumerate(node.bones):
                                mats = [p.get(b_name) for p in trk["poses_by_name"]]
                                if all(m is not None for m in mats):
                                    raw_s = [mat4_to_trs_list(mat4_to_rh(m)) for m in mats]  # type: ignore[arg-type]
                                    al_s, mv = _align_anim_samples(raw_s)
                                    cand_samples[b_idx] = (al_s, mv)
                                    if mv:
                                        any_bone_moved = True
                            if any_bone_moved:
                                skin_track = trk
                                bone_samples = cand_samples
                                break

                        # Partition triangles by dominant bone (works for both animated and static skinned meshes)
                        tris_by_bone: dict[int, list[int]] = {}
                        bws = mesh.bone_weights
                        for k in range(0, len(all_indices) - 2, 3):
                            i0, i1, i2 = all_indices[k], all_indices[k + 1], all_indices[k + 2]
                            if not (0 <= i0 < n_verts and 0 <= i1 < n_verts and 0 <= i2 < n_verts):
                                continue
                            b0, b1, b2 = bws[i0][0], bws[i1][0], bws[i2][0]
                            if b1 == b2:
                                b_dom = b1
                            else:
                                b_dom = b0
                            if 0 <= b_dom < len(node.bones):
                                tris_by_bone.setdefault(b_dom, []).extend((i0, i1, i2))

                        if tris_by_bone:
                            handled_skinned = True
                            def_idx = (
                                (ANIM_SAMPLE_COUNT - 1)
                                if (skin_track is not None and skin_track["default_t"] >= 0.5)
                                else 0
                            )
                            for b_idx, b_tris in tris_by_bone.items():
                                b_name = node.bones[b_idx]
                                bp_mat = mesh.bindposes[b_idx]
                                # Compact vertex list for this bone group
                                remap: dict[int, int] = {}
                                sub_verts: list[float] = []
                                sub_norms: list[float] = []
                                has_n = len(mesh.normals) == n_verts * 3
                                sub_idx_raw: list[int] = []
                                for vi in b_tris:
                                    ni = remap.get(vi)
                                    if ni is None:
                                        ni = len(remap)
                                        remap[vi] = ni
                                        sub_verts.extend(mesh.verts[3 * vi : 3 * vi + 3])
                                        if has_n:
                                            sub_norms.extend(mesh.normals[3 * vi : 3 * vi + 3])
                                    sub_idx_raw.append(ni)

                                sample_info = bone_samples.get(b_idx) if skin_track is not None else None
                                if skin_track is not None and sample_info is not None and sample_info[1]:
                                    al_s = sample_info[0]
                                    positions, normals, indices = _bake_mesh_geometry_rh(
                                        sub_verts,
                                        sub_norms,
                                        sub_idx_raw,
                                        bp_mat,
                                        invert_winding=_has_negative_scale(al_s),
                                    )
                                    if indices:
                                        sm_idx = len(submeshes)
                                        is_cover = bool(
                                            is_cargo_bay
                                            or (is_fairing and _COVER_NAME_RE.search(b_name))
                                        )
                                        submeshes.append(
                                            {
                                                "name": f"{node_name}:{b_name}",
                                                "path": f"{cur_path}/{b_name}",
                                                "positions": positions,
                                                "normals": normals,
                                                "indices": indices,
                                                "is_cover": is_cover,
                                                "is_shroud": is_shroud,
                                                "is_truss": is_truss,
                                                "default_visible": (not is_def_hidden) and (not is_shroud) and (not is_truss),
                                                "anim_id": skin_track["id"],
                                                "base_transform": al_s[def_idx],
                                                "anim_samples": al_s,
                                            }
                                        )
                                        skin_track["submesh_indices"].append(sm_idx)
                                        total_verts += len(positions) // 3
                                        total_tris += len(indices) // 3
                                else:
                                    # Static bone group: bake into root space using rest/default bone matrix
                                    b_wmat = (
                                        (skin_track["poses_by_name"][def_idx].get(b_name) if skin_track is not None else None)
                                        or rest_by_name.get(b_name)
                                        or world_mat
                                    )
                                    comb = mat4_mul(b_wmat, bp_mat)
                                    positions, normals, indices = _bake_mesh_geometry_rh(
                                        sub_verts, sub_norms, sub_idx_raw, comb
                                    )
                                    if indices:
                                        sm_rec: dict[str, Any] = {
                                            "name": f"{node_name}:{b_name}",
                                            "path": f"{cur_path}/{b_name}",
                                            "positions": positions,
                                            "normals": normals,
                                            "indices": indices,
                                            "is_cover": bool(
                                                (is_cargo_bay and _COVER_NAME_RE.search(b_name))
                                                or (is_fairing and _COVER_NAME_RE.search(b_name))
                                            ),
                                            "is_shroud": is_shroud,
                                            "is_truss": is_truss,
                                            "default_visible": (not is_def_hidden) and (not is_shroud) and (not is_truss),
                                        }
                                        if not is_shroud and not is_truss:
                                            b_low = b_name.lower()
                                            if ctrl_hinge_info is not None and b_low in ctrl_bone_names:
                                                sm_rec["ctrl_hinge"] = ctrl_hinge_info
                                            if gimbal_hinge_info is not None and (
                                                b_low in gimbal_desc_names
                                                or (
                                                    bool(_GIMBAL_MESH_RE.search(b_name))
                                                    and not bool(_GIMBAL_STATIC_RE.search(b_name))
                                                )
                                            ):
                                                if b_low in gimbal_pivot_by_bone_low:
                                                    sm_rec["gimbal_hinge"] = {
                                                        "pivot": gimbal_pivot_by_bone_low[b_low],
                                                        "max_deg": gimbal_hinge_info["max_deg"],
                                                    }
                                                elif "gimbal" in b_low and b_low in rest_by_name_low:
                                                    bpiv, _ = _hinge_from_mat4_lh(rest_by_name_low[b_low])
                                                    sm_rec["gimbal_hinge"] = {
                                                        "pivot": bpiv,
                                                        "max_deg": gimbal_hinge_info["max_deg"],
                                                    }
                                                elif cur_gimbal_pivot is not None:
                                                    sm_rec["gimbal_hinge"] = {
                                                        "pivot": cur_gimbal_pivot,
                                                        "max_deg": gimbal_hinge_info["max_deg"],
                                                    }
                                                else:
                                                    sm_rec["gimbal_hinge"] = gimbal_hinge_info
                                        submeshes.append(sm_rec)
                                        total_verts += len(positions) // 3
                                        total_tris += len(indices) // 3

                    # Case B: Standard MeshRenderer (rigid animated or static)
                    if not handled_skinned:
                        matched_track: dict[str, Any] | None = None
                        matched_samples: list[list[float]] | None = None
                        nid = id(node)
                        for trk in evaluated_tracks:
                            mats = [p.get(nid) for p in trk["poses_by_id"]]
                            if all(m is not None for m in mats):
                                raw_s = [mat4_to_trs_list(mat4_to_rh(m)) for m in mats]  # type: ignore[arg-type]
                                al_s, mv = _align_anim_samples(raw_s)
                                if mv:
                                    matched_track = trk
                                    matched_samples = al_s
                                    break

                        if matched_track is not None and matched_samples is not None:
                            # Animated submesh: store vertices in submesh-local RH space
                            positions, normals, indices = _bake_mesh_geometry_rh(
                                mesh.verts,
                                mesh.normals,
                                all_indices,
                                MAT4_IDENTITY,
                                invert_winding=_has_negative_scale(matched_samples),
                            )
                            if indices:
                                def_idx = (ANIM_SAMPLE_COUNT - 1) if matched_track["default_t"] >= 0.5 else 0
                                is_cover = bool(
                                    is_cargo_bay
                                    or (is_fairing and _COVER_NAME_RE.search(node_name))
                                )
                                sm_idx = len(submeshes)
                                submeshes.append(
                                    {
                                        "name": node_name,
                                        "path": cur_path,
                                        "positions": positions,
                                        "normals": normals,
                                        "indices": indices,
                                        "is_cover": is_cover,
                                        "is_shroud": is_shroud,
                                        "is_truss": is_truss,
                                        "default_visible": (not is_def_hidden) and (not is_shroud) and (not is_truss),
                                        "anim_id": matched_track["id"],
                                        "base_transform": matched_samples[def_idx],
                                        "anim_samples": matched_samples,
                                    }
                                )
                                matched_track["submesh_indices"].append(sm_idx)
                                total_verts += n_verts
                                total_tris += len(indices) // 3
                        else:
                            # Static submesh: bake directly into root-space RH
                            positions, normals, indices = _bake_mesh_geometry_rh(
                                mesh.verts, mesh.normals, all_indices, world_mat
                            )
                            if indices:
                                is_cover = bool(
                                    (is_cargo_bay and _COVER_NAME_RE.search(node_name))
                                    or (is_fairing and _COVER_NAME_RE.search(node_name))
                                )
                                sm_rec = {
                                    "name": node_name,
                                    "path": cur_path,
                                    "positions": positions,
                                    "normals": normals,
                                    "indices": indices,
                                    "is_cover": is_cover,
                                    "is_shroud": is_shroud,
                                    "is_truss": is_truss,
                                    "default_visible": (not is_def_hidden) and (not is_shroud) and (not is_truss),
                                }
                                if not is_shroud and not is_truss:
                                    if ctrl_hinge_info is not None and id(node) in ctrl_node_ids:
                                        sm_rec["ctrl_hinge"] = ctrl_hinge_info
                                    if gimbal_hinge_info is not None and (
                                        id(node) in gimbal_node_ids
                                        or (
                                            bool(_GIMBAL_MESH_RE.search(node_name))
                                            and not bool(_GIMBAL_STATIC_RE.search(node_name))
                                        )
                                    ):
                                        node_gpiv = cur_gimbal_pivot or gimbal_pivot_by_bone_low.get(name_low)
                                        if node_gpiv is not None:
                                            sm_rec["gimbal_hinge"] = {
                                                "pivot": node_gpiv,
                                                "max_deg": gimbal_hinge_info["max_deg"],
                                            }
                                        else:
                                            sm_rec["gimbal_hinge"] = gimbal_hinge_info
                                submeshes.append(sm_rec)
                                total_verts += n_verts
                                total_tris += len(indices) // 3

            for child in node.children:
                _walk(
                    child,
                    world_mat,
                    cur_path,
                    is_hard_skip,
                    is_def_hidden,
                    is_shroud,
                    is_truss,
                    cur_gimbal_pivot,
                    False,
                )

        _walk(mu.root, model_mat, "", False, False, False, False, None, is_root=True)

        for trk in evaluated_tracks:
            if trk["submesh_indices"]:
                animations_out.append(
                    {
                        "id": trk["id"],
                        "category": trk["category"],
                        "label": trk["label"],
                        "default_t": trk["default_t"],
                        "submesh_indices": trk["submesh_indices"],
                    }
                )

    if not submeshes:
        return _make_fallback_box_mesh(spec, part_name_or_title)

    # All-moving control surface fallback: if ctrl_area >= 0.99 and no transform matched, pivot whole fin
    if (
        aero_spec
        and aero_spec.get("type") == "control"
        and float(aero_spec.get("ctrl_range_deg", 0.0)) > 0.0
        and float(aero_spec.get("ctrl_area", 0.0)) >= 0.99
        and not any(sm.get("ctrl_hinge") for sm in submeshes)
    ):
        na = (spec.get("nodes") or {}).get("node_attach")
        na_pos = na["pos"] if na else [0.0, 0.0, 0.0]
        fallback_hinge = {
            "pivot": [round(float(na_pos[0]), 5), round(float(na_pos[1]), 5), round(-float(na_pos[2]), 5)],
            "axis": [1.0, 0.0, 0.0],
            "max_deg": float(aero_spec["ctrl_range_deg"]),
            "kind": "control",
        }
        for sm in submeshes:
            if not sm.get("is_shroud") and not sm.get("is_truss") and not sm.get("anim_id"):
                sm["ctrl_hinge"] = fallback_hinge

    # Compute tight bounding box (preferring default_visible non-shroud/non-truss geometry)
    bbox_subs = [sm for sm in submeshes if sm.get("default_visible", True) and not sm["is_shroud"] and not sm["is_truss"]]
    if not bbox_subs:
        bbox_subs = [sm for sm in submeshes if not sm["is_shroud"] and not sm["is_truss"]] or submeshes

    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")
    for sm in bbox_subs:
        pts = sm["positions"]
        bt = sm.get("base_transform")
        if bt is not None:
            bmat = mat4_from_trs(
                (bt[0], bt[1], bt[2]),
                (bt[3], bt[4], bt[5], bt[6]),
                (bt[7], bt[8], bt[9]),
            )
            m00, m01, m02, m03 = bmat[0]
            m10, m11, m12, m13 = bmat[1]
            m20, m21, m22, m23 = bmat[2]
            for i in range(0, len(pts), 3):
                vx, vy, vz = pts[i], pts[i + 1], pts[i + 2]
                x = m00 * vx + m01 * vy + m02 * vz + m03
                y = m10 * vx + m11 * vy + m12 * vz + m13
                z = m20 * vx + m21 * vy + m22 * vz + m23
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
                if z < min_z:
                    min_z = z
                if z > max_z:
                    max_z = z
        else:
            for i in range(0, len(pts), 3):
                x, y, z = pts[i], pts[i + 1], pts[i + 2]
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
                if z < min_z:
                    min_z = z
                if z > max_z:
                    max_z = z

    return {
        "part_name": spec["name"],
        "title": spec["title"],
        "bounds": {
            "min": [round(min_x, 4), round(min_y, 4), round(min_z, 4)],
            "max": [round(max_x, 4), round(max_y, 4), round(max_z, 4)],
            "size": [round(max_x - min_x, 4), round(max_y - min_y, 4), round(max_z - min_z, 4)],
            "center": [
                round((min_x + max_x) * 0.5, 4),
                round((min_y + max_y) * 0.5, 4),
                round((min_z + max_z) * 0.5, 4),
            ],
        },
        "submeshes": submeshes,
        "animations": animations_out,
        "vertex_count": total_verts,
        "triangle_count": total_tris,
        "fallback": False,
    }


# ---------------------------------------------------------------------------
# Per-Instance Variant / Shroud / Truss Visibility & Procedural Fairing Shells
# ---------------------------------------------------------------------------


def compute_instance_visibility(
    spec: dict[str, Any] | None,
    *,
    selected_variant: str | None = None,
    b9_subtypes: dict[str, str] | None = None,
    dynamic_node_idx: int | None = None,
    show_truss: bool = False,
    active_truss_roots: set[str] | None = None,
    flag_size: int | None = None,
    flag_portrait: bool | None = None,
) -> tuple[str | None, list[str], list[str]]:
    """Compute (resolved_variant_name, hidden_submeshes, visible_submeshes) for a part instance."""
    if not spec:
        return selected_variant, [], []

    hints = spec.get("module_hints", {})
    hidden: set[str] = set()
    visible: set[str] = set()
    resolved_variant: str | None = selected_variant

    pv = hints.get("part_variants")
    if pv and pv.get("variants"):
        variants = pv["variants"]
        target_name = selected_variant or pv.get("base_variant", "")
        chosen_key: str | None = None
        if target_name:
            for vk in variants:
                if vk.lower() == target_name.lower():
                    chosen_key = vk
                    break
        if chosen_key is None:
            chosen_key = pv.get("base_variant") or next(iter(variants))
        resolved_variant = chosen_key
        vinfo = variants[chosen_key]
        v_show = set(vinfo.get("show", []))
        v_hide = set(vinfo.get("hide", []))
        all_ctrl = set(pv.get("all_controlled", []))
        hidden.update(v_hide)
        if v_show:
            hidden.update(all_ctrl - v_show)
            visible.update(v_show)

    b9_disabled = hints.get("b9_disabled", [])
    if b9_disabled:
        hidden.update(b9_disabled)

    b9_switches = hints.get("b9_switches", [])
    b9_map = b9_subtypes or {}
    fallback_b9_mod: str | None = None
    if selected_variant and not pv and b9_switches:
        sv_low = selected_variant.strip().lower()
        matched_mods = [
            sw.get("module_id", "")
            for sw in b9_switches
            if sw.get("module_id", "") not in b9_map
            and any(sk.lower() == sv_low for sk in (sw.get("subtypes") or {}))
        ]
        if len(matched_mods) == 1:
            fallback_b9_mod = matched_mods[0]

    for sw in b9_switches:
        mod_id = sw.get("module_id", "")
        subtypes = sw.get("subtypes", {})
        if not subtypes:
            continue
        req_st = b9_map.get(mod_id)
        if not req_st and fallback_b9_mod == mod_id:
            req_st = selected_variant
        if not req_st:
            req_st = sw.get("default_subtype", "")
        chosen_st: str | None = None
        if req_st:
            for sk in subtypes:
                if sk.lower() == req_st.lower():
                    chosen_st = sk
                    break
        if chosen_st is None:
            chosen_st = sw.get("default_subtype") or next(iter(subtypes))
        if chosen_st and resolved_variant is None:
            resolved_variant = chosen_st
        sinfo = subtypes[chosen_st]
        s_show = set(sinfo.get("show", []))
        s_hide = set(sinfo.get("hide", []))
        all_ts = set(sw.get("all_transforms", []))
        s_show_low = {s.lower() for s in s_show}
        s_hide_all = (all_ts - s_show) | s_hide
        s_hide_low = {h.lower() for h in s_hide_all}
        hidden = {h for h in hidden if h.lower() not in s_show_low}
        hidden.update(s_hide_all)
        visible = {v for v in visible if v.lower() not in s_hide_low}
        visible.update(s_show)

    dyn_nodes: list[str] = hints.get("dynamic_nodes", [])
    if len(dyn_nodes) > 1:
        idx = dynamic_node_idx if (dynamic_node_idx is not None and 0 <= dynamic_node_idx < len(dyn_nodes)) else 0
        active_dn = dyn_nodes[idx]
        if active_dn:
            visible.add(active_dn)
        for i, dn in enumerate(dyn_nodes):
            if i != idx and dn and dn.lower() != active_dn.lower():
                hidden.add(dn)

    if show_truss and active_truss_roots is not None:
        all_truss = {t["root_object"] for t in hints.get("truss_nodes", []) if t.get("root_object")}
        active_low = {r.lower() for r in active_truss_roots}
        for ro in all_truss:
            if ro.lower() in active_low:
                visible.add(ro)
            else:
                hidden.add(ro)

    flag_meshes = hints.get("flag_meshes")
    if flag_meshes and flag_meshes.get("all_meshes"):
        active_flag = _select_flag_mesh_name(
            flag_meshes,
            flag_size=flag_size,
            flag_portrait=flag_portrait,
            variant_name=resolved_variant or selected_variant,
        )
        for mname_f in flag_meshes["all_meshes"]:
            if active_flag and mname_f.lower() == active_flag.lower():
                visible.add(mname_f)
            else:
                hidden.add(mname_f)

    hidden_low = {h.lower() for h in hidden}
    visible_clean = sorted(v for v in visible if v.lower() not in hidden_low)
    return resolved_variant, sorted(hidden), visible_clean


def build_procedural_fairing(
    xsections: list[tuple[float, float]],
    fairing_cfg: dict[str, Any] | None = None,
    *,
    n_arcs: int | None = None,
    is_capped: bool = True,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate revolved Three.js RH clamshell fairing petal meshes + deploy animation from XSECTIONs."""
    if len(xsections) < 2:
        return [], []

    cfg = fairing_cfg or {}
    pivot = cfg.get("pivot", [0.0, 0.15, 0.0])
    py_off = float(pivot[1]) if len(pivot) >= 2 else 0.15
    nose_tip = float(cfg.get("nose_tip", 0.5))

    # Build deduplicated height/radius profile rings in part-local Y
    rings: list[tuple[float, float]] = []
    for h, r in xsections:
        y = py_off + float(h)
        rad = max(0.0, float(r))
        if rings and abs(y - rings[-1][0]) < 1e-4 and abs(rad - rings[-1][1]) < 1e-4:
            continue
        rings.append((y, rad))

    if len(rings) < 2 or (rings[-1][0] - rings[0][0]) < 0.05:
        return [], []

    # Close nosecone with a smooth aerodynamic ogive cap when is_capped and top radius > 0
    if is_capped and rings[-1][1] > 0.02:
        y_top, r_top = rings[-1]
        cap_h = max(r_top * 0.85, min(r_top * 1.4, nose_tip))
        for frac in (0.35, 0.70, 0.92, 1.0):
            # Smooth quarter-ellipse profile tapering cleanly to r = 0
            ang = frac * (math.pi * 0.5)
            rings.append((y_top + cap_h * math.sin(ang), r_top * math.cos(ang)))

    max_r = max(r for _, r in rings)
    n_shells = max(2, min(6, int(n_arcs or cfg.get("n_arcs", 2))))
    total_segs = 36
    segs_per_shell = total_segs // n_shells
    wall_t = min(0.045, max(0.015, max_r * 0.02))

    # Precompute outer meridian slope normals (nr, ny) per ring
    ring_n_out: list[tuple[float, float]] = []
    for ri, (y, r) in enumerate(rings):
        if ri == 0:
            dy = rings[1][0] - y
            dr = rings[1][1] - r
        elif ri == len(rings) - 1:
            dy = y - rings[ri - 1][0]
            dr = r - rings[ri - 1][1]
        else:
            dy = rings[ri + 1][0] - rings[ri - 1][0]
            dr = rings[ri + 1][1] - rings[ri - 1][1]
        ln = math.hypot(dy, dr)
        if ln > 1e-7:
            ring_n_out.append((dy / ln, -dr / ln))
        else:
            ring_n_out.append((1.0, 0.0))

    petal_meshes: list[dict[str, Any]] = []
    n_rings = len(rings)
    cols = segs_per_shell + 1

    for s_idx in range(n_shells):
        theta0 = (2.0 * math.pi * s_idx) / n_shells
        theta1 = (2.0 * math.pi * (s_idx + 1)) / n_shells
        theta_mid = 0.5 * (theta0 + theta1)

        positions: list[float] = []
        normals: list[float] = []
        indices: list[int] = []

        # Outer wall vertices: index = ri * cols + ci
        for ri, (y, r) in enumerate(rings):
            nr, ny = ring_n_out[ri]
            for ci in range(cols):
                th = theta0 + (theta1 - theta0) * (ci / float(segs_per_shell))
                ct, st = math.cos(th), math.sin(th)
                positions.extend((round(r * ct, 4), round(y, 4), round(r * st, 4)))
                normals.extend((round(nr * ct, 4), round(ny, 4), round(nr * st, 4)))

        # Outer wall triangles (CCW outward in Three.js RH: theta increases +X -> +Z so d/dtheta = (-sin, 0, cos),
        # d/dy = (0, 1, 0) -> (d/dy) x (d/dtheta) = (+cos, 0, +sin) outward! So (a, c, b) and (a, d, c) are CCW outward.)
        for ri in range(n_rings - 1):
            row0 = ri * cols
            row1 = (ri + 1) * cols
            for ci in range(segs_per_shell):
                a = row0 + ci
                b = row0 + ci + 1
                c = row1 + ci + 1
                d = row1 + ci
                indices.extend((a, c, b, a, d, c))

        # Inner wall vertices (inset by wall_t, reversed winding so inside renders solid when deployed/X-rayed)
        inner_base = n_rings * cols
        for ri, (y, r) in enumerate(rings):
            nr, ny = ring_n_out[ri]
            r_in = max(0.0, r - wall_t)
            for ci in range(cols):
                th = theta0 + (theta1 - theta0) * (ci / float(segs_per_shell))
                ct, st = math.cos(th), math.sin(th)
                positions.extend((round(r_in * ct, 4), round(y, 4), round(r_in * st, 4)))
                normals.extend((round(-nr * ct, 4), round(-ny, 4), round(-nr * st, 4)))

        for ri in range(n_rings - 1):
            row0 = inner_base + ri * cols
            row1 = inner_base + (ri + 1) * cols
            for ci in range(segs_per_shell):
                a = row0 + ci
                b = row0 + ci + 1
                c = row1 + ci + 1
                d = row1 + ci
                indices.extend((a, b, c, a, c, d))

        # Build 9-sample radial jettison/clamshell deploy animation
        dx_dir = math.cos(theta_mid)
        dz_dir = math.sin(theta_mid)
        # Tangent axis for outward pitch tilt: cross((0,1,0), radial) = (dz_dir, 0, -dx_dir)
        tilt_axis = (dz_dir, 0.0, -dx_dir)
        slide_dist = max(1.5, max_r * 1.05)
        anim_samples: list[list[float]] = []
        for si in range(ANIM_SAMPLE_COUNT):
            u = si / float(ANIM_SAMPLE_COUNT - 1)
            q_tilt = quat_from_axis_angle(tilt_axis, 14.0 * u)
            anim_samples.append(
                [
                    round(dx_dir * slide_dist * u, 5),
                    round(0.15 * u, 5),
                    round(dz_dir * slide_dist * u, 5),
                    round(q_tilt[0], 6),
                    round(q_tilt[1], 6),
                    round(q_tilt[2], 6),
                    round(q_tilt[3], 6),
                    1.0,
                    1.0,
                    1.0,
                ]
            )
        anim_samples, _ = _align_anim_samples(anim_samples)

        petal_meshes.append(
            {
                "name": f"fairing_shell_{s_idx}",
                "path": f"procedural_fairing/fairing_shell_{s_idx}",
                "positions": positions,
                "normals": normals,
                "indices": indices,
                "is_cover": True,
                "is_shroud": False,
                "is_truss": False,
                "is_procedural_fairing": True,
                "default_visible": True,
                "anim_id": "fairing",
                "base_transform": anim_samples[0],
                "anim_samples": anim_samples,
            }
        )

    fairing_anims = [
        {
            "id": "fairing",
            "category": "fairing",
            "label": "Deploy Fairing",
            "default_t": 0.0,
            "submesh_indices": list(range(len(petal_meshes))),
        }
    ]
    return petal_meshes, fairing_anims


# ---------------------------------------------------------------------------
# CLI Self-Test & Diagnostics
# ---------------------------------------------------------------------------


def _cli_test_draft(draft_path: Path, index: PartConfigIndex) -> int:
    data = json.loads(draft_path.read_text(encoding="utf-8"))
    parts = data.get("parts", [])
    ok = 0
    print(f"=== MU PARSE TEST (DRAFT): {draft_path.name} ({len(parts)} part entries) ===")
    for item in parts:
        title = item["title"]
        spec = index.resolve(item.get("part_name") or title)
        mesh = build_part_mesh(item.get("part_name") or title, index)
        status = "OK" if not mesh["fallback"] else "FALLBACK"
        if not mesh["fallback"]:
            ok += 1
        sz = mesh["bounds"]["size"]
        covers = sum(1 for sm in mesh["submeshes"] if sm["is_cover"])
        shrouds = sum(1 for sm in mesh["submeshes"] if sm["is_shroud"])
        pname = spec["name"] if spec else "UNRESOLVED"
        print(
            f"  [{status:8s}] #{item.get('callout', 0):2d} {title:<38s} -> {pname:<28s} "
            f"v={mesh['vertex_count']:5d} t={mesh['triangle_count']:5d} sub={len(mesh['submeshes']):2d} "
            f"cov={covers} shr={shrouds} size=({sz[0]:.2f},{sz[1]:.2f},{sz[2]:.2f})"
        )
    print(f"RESULT: {ok}/{len(parts)} real .mu meshes parsed (fallbacks: {len(parts) - ok})")
    return 0 if ok == len(parts) else 1


def _cli_test_craft(craft_path: Path, index: PartConfigIndex) -> int:
    text = craft_path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    raw_parts = text.split("\nPART\n")[1:]
    unique_names: list[str] = []
    seen: set[str] = set()
    for blk in raw_parts:
        m = re.search(r"^\s*part\s*=\s*(\S+)", blk, re.M)
        if not m:
            continue
        uid = m.group(1).strip()
        base = uid.rsplit("_", 1)[0] if "_" in uid else uid
        if base not in seen:
            seen.add(base)
            unique_names.append(base)

    ok_unique = 0
    ok_total = 0
    cache: dict[str, dict[str, Any]] = {}
    print(f"=== MU PARSE TEST (CRAFT): {craft_path.name} ({len(raw_parts)} parts, {len(unique_names)} unique) ===")
    for base in unique_names:
        mesh = build_part_mesh(base, index)
        cache[base] = mesh
        status = "OK" if not mesh["fallback"] else "FALLBACK"
        if not mesh["fallback"]:
            ok_unique += 1
        sz = mesh["bounds"]["size"]
        print(
            f"  [{status:8s}] {base:<34s} -> {mesh['title'][:32]:<32s} "
            f"v={mesh['vertex_count']:5d} t={mesh['triangle_count']:5d} size=({sz[0]:.2f},{sz[1]:.2f},{sz[2]:.2f})"
        )
    for blk in raw_parts:
        m = re.search(r"^\s*part\s*=\s*(\S+)", blk, re.M)
        if m:
            base = m.group(1).strip().rsplit("_", 1)[0]
            if base in cache and not cache[base]["fallback"]:
                ok_total += 1
    print(
        f"RESULT: {ok_total}/{len(raw_parts)} total parts ({ok_unique}/{len(unique_names)} unique) parsed cleanly"
    )
    return 0 if ok_unique == len(unique_names) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse KSP .mu binary meshes and test part resolution.")
    parser.add_argument("--part", default=None, help="Resolve and inspect one part by internal name or VAB title")
    parser.add_argument("--mu", default=None, help="Parse a single .mu file directly and print node hierarchy")
    parser.add_argument("--test-draft", default=None, help="Test all parts in a blueprint JSON file")
    parser.add_argument("--test-craft", default=None, help="Test all parts in a saved .craft file")
    parser.add_argument("--rebuild-index", action="store_true", help="Force rebuild of logs/studio_part_index.json")
    args = parser.parse_args()

    if args.mu:
        mu = parse_mu_file(Path(args.mu))
        print(f"Parsed {args.mu}: version={mu.version}, name={mu.name!r}, mats={len(mu.materials)}, tex={len(mu.textures)}")

        def _dump(n: MuNode, depth: int = 0) -> None:
            tris = sum(len(sm) // 3 for sm in n.mesh.submeshes) if n.mesh else 0
            verts = len(n.mesh.verts) // 3 if n.mesh else 0
            clips = [f"{c.name}({len(c.curves)})" for a in n.animations for c in a.clips]
            clip_s = f" anims={clips}" if clips else ""
            print(
                f"{'  ' * depth}- {n.name!r} rend={n.has_renderer} v={verts} t={tris} "
                f"pos={tuple(round(v, 3) for v in n.local_pos)} "
                f"rot={tuple(round(v, 4) for v in n.local_rot)} "
                f"scl={tuple(round(v, 3) for v in n.local_scale)}{clip_s}"
            )
            for ch in n.children:
                _dump(ch, depth + 1)

        _dump(mu.root)
        return 0

    index = PartConfigIndex.load(force_rebuild=args.rebuild_index)
    print(f"Indexed {len(index.parts)} parts from ModuleManager.ConfigCache")

    if args.part:
        spec = index.resolve(args.part)
        mesh = build_part_mesh(args.part, index)
        print(
            json.dumps(
                {
                    "spec": spec,
                    "mesh_summary": {k: v for k, v in mesh.items() if k != "submeshes"},
                    "submeshes_meta": [
                        {
                            "name": s["name"],
                            "tris": len(s["indices"]) // 3,
                            "min": [
                                round(min(s["positions"][0::3]), 4),
                                round(min(s["positions"][1::3]), 4),
                                round(min(s["positions"][2::3]), 4),
                            ] if s["positions"] else None,
                            "max": [
                                round(max(s["positions"][0::3]), 4),
                                round(max(s["positions"][1::3]), 4),
                                round(max(s["positions"][2::3]), 4),
                            ] if s["positions"] else None,
                            "is_cover": s["is_cover"],
                            "is_shroud": s["is_shroud"],
                            "ctrl_hinge": s.get("ctrl_hinge"),
                            "gimbal_hinge": s.get("gimbal_hinge"),
                        }
                        for s in mesh["submeshes"]
                    ],
                },
                indent=2,
            )
        )
        return 0 if not mesh["fallback"] else 1

    if args.test_draft:
        return _cli_test_draft(Path(args.test_draft), index)

    if args.test_craft:
        return _cli_test_craft(Path(args.test_craft), index)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
