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
STUDIO_INDEX_CACHE = ROOT / "logs/studio_part_index.json"
STUDIO_INDEX_SCHEMA = 3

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
    r"(?:^|_)(?:col|coll|collider|collision|trigger|depthmask|mask|flag|flagtransform|"
    r"flagquad|flagdecal|flagmesh|decal|fx|exhaust|smoke|flame|thrusttransform|"
    r"wheelcollider|bounds|dragcube|busted|wheelbusted)(?:$|_|\d)|collider|depthmask|flagtransform|flagquad|wheelbusted",
    re.I,
)
_SHROUD_NAME_RE = re.compile(
    r"(?:fairing|shroud|interstage|boattail|trussmount|enginefairing)",
    re.I,
)
_COVER_NAME_RE = re.compile(
    r"(?:door|hatch|lid|baydoor|shell|fairing|petal)",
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


# ---------------------------------------------------------------------------
# Binary .mu Parser
# ---------------------------------------------------------------------------


@dataclass
class MuMesh:
    verts: list[float] = field(default_factory=list)       # flat [x,y,z, ...]
    normals: list[float] = field(default_factory=list)     # flat [nx,ny,nz, ...]
    submeshes: list[list[int]] = field(default_factory=list)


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
    material_indices: list[int] = field(default_factory=list)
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
            # Each bone weight: 4 int32 indices + 4 float weights = 32 bytes
            s.skip(num_verts * 32)
        elif met == ET_MESH_BINDPOSES:
            n_poses = s.read_int()
            s.skip(n_poses * 64)
        elif met == ET_MESH_VERTEX_COLORS:
            # Unity Color32 RGBA (4 bytes per vertex)
            s.skip(num_verts * 4)
        else:
            raise MuParseError(f"Unknown mesh entry type {met} at offset {s.pos - 4}")
    return mesh


def _skip_animation(s: _BinStream) -> None:
    num_clips = s.read_int()
    for _ in range(num_clips):
        _name = s.read_string()
        s.skip(24)  # bounds: center (3f) + size (3f)
        _wrap = s.read_int()
        num_curves = s.read_int()
        for _ in range(num_curves):
            _path = s.read_string()
            _prop = s.read_string()
            _ctype = s.read_int()
            s.skip(8)  # wrapMode: preWrapMode(i), postWrapMode(i)
            num_keys = s.read_int()
            # Each key: time(f), value(f), tangent(2f), tangentMode(i) = 20 bytes
            s.skip(num_keys * 20)
    _clip = s.read_string()
    _auto_play = s.read_byte()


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
            _skip_animation(s)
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
            n_mats = s.read_int()
            node.material_indices = list(s.read_ints(n_mats))
            s.skip(24)  # center(3f) + size(3f)
            _quality = s.read_int()
            _update_offscreen = s.read_byte()
            n_bones = s.read_int()
            for _ in range(n_bones):
                s.read_string()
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


def _parse_part_variants_hidden(part_block: str) -> set[str]:
    """Identify transform names that are hidden in the default ModulePartVariants / ModuleB9PartSwitch."""
    hidden: set[str] = set()

    for mod in _extract_subblocks(part_block, "MODULE"):
        m_name = re.search(r"^\s*name\s*=\s*(\S+)", mod, re.M)
        if not m_name:
            continue
        mname = m_name.group(1).strip()

        if mname == "ModulePartVariants":
            m_base = re.search(r"^\s*baseVariant\s*=\s*(.+)", mod, re.M)
            base_var = m_base.group(1).strip() if m_base else ""
            variants = _extract_subblocks(mod, "VARIANT")
            if not variants:
                continue
            chosen_idx = 0
            if base_var:
                for idx, vb in enumerate(variants):
                    mv = re.search(r"^\s*name\s*=\s*(.+)", vb, re.M)
                    if mv and mv.group(1).strip().lower() == base_var.lower():
                        chosen_idx = idx
                        break

            # Track all transforms controlled by variants; default variant's GAMEOBJECTS wins
            all_go: set[str] = set()
            chosen_true: set[str] = set()
            chosen_false: set[str] = set()
            for idx, vb in enumerate(variants):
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
                        if idx == chosen_idx:
                            if v_low == "true":
                                chosen_true.add(k)
                            elif v_low == "false":
                                chosen_false.add(k)
            hidden.update(chosen_false)
            # If chosen variant explicitly enabled some transforms, hide others only mentioned in other variants
            if chosen_true:
                for k in all_go:
                    if k not in chosen_true:
                        hidden.add(k)

        elif mname == "ModuleB9PartSwitch":
            subtypes = _extract_subblocks(mod, "SUBTYPE")
            if len(subtypes) <= 1:
                continue
            # Default subtype is index 0
            def _extract_transforms(sb: str) -> set[str]:
                ts: set[str] = set()
                for mt in re.finditer(r"^\s*transform\s*=\s*(.+)", sb, re.M):
                    val = mt.group(1).strip()
                    if val:
                        ts.add(val)
                return ts

            default_ts = _extract_transforms(subtypes[0])
            other_ts: set[str] = set()
            for sb in subtypes[1:]:
                other_ts.update(_extract_transforms(sb))
            # Hide transforms that belong ONLY to non-default subtypes
            hidden.update(other_ts - default_ts)

    return hidden


def _parse_config_cache_parts(raw: str) -> dict[str, dict[str, Any]]:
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
        # In KSP, node coordinates are multiplied by (part_scale * rescale_factor)
        # Wait: when `scale` is omitted it is 1.0; when `scale = 0.1` it scales node coords.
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

        # DRAG_CUBE bounding box fallback (last 3 floats of cube = Default, ...)
        drag_cube_size: list[float] | None = None
        for dcb in _extract_subblocks(pb, "DRAG_CUBE"):
            m_cube = re.search(r"^\s*cube\s*=\s*[^,]+,(.+)", dcb, re.M)
            if m_cube:
                cvals = [t.strip() for t in m_cube.group(1).split(",") if t.strip()]
                if len(cvals) >= 24:
                    try:
                        drag_cube_size = [round(float(cvals[21]), 4), round(float(cvals[22]), 4), round(float(cvals[23]), 4)]
                    except ValueError:
                        pass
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

        # Module hints
        depth_masks: set[str] = set()
        shrouds: set[str] = set()
        is_cargo_bay = False
        is_fairing = False
        is_wheel = False
        is_control_surface = False
        is_lifting_surface = False
        lift_rating = 0.0
        has_antenna = False
        antenna_power = 0.0
        antenna_is_external = False
        has_command = False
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
            elif mname == "ModuleJettison":
                for mj in re.finditer(r"^\s*jettisonName\s*=\s*(.+)", mod, re.M):
                    for tok in mj.group(1).split(","):
                        if tok.strip():
                            shrouds.add(tok.strip())
            elif mname == "ModuleCargoBay":
                is_cargo_bay = True
            elif mname == "ModuleProceduralFairing":
                is_fairing = True
            elif mname == "ModuleWheelBase":
                is_wheel = True
            elif mname in ("ModuleControlSurface", "ModuleAeroSurface"):
                is_control_surface = True
                ml = re.search(r"^\s*deflectionLiftCoeff\s*=\s*([0-9.eE+-]+)", mod, re.M)
                if ml:
                    lift_rating = max(lift_rating, float(ml.group(1)))
            elif mname == "ModuleLiftingSurface":
                is_lifting_surface = True
                ml = re.search(r"^\s*deflectionLiftCoeff\s*=\s*([0-9.eE+-]+)", mod, re.M)
                if ml:
                    lift_rating = max(lift_rating, float(ml.group(1)))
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
            elif mname in ("ModuleEngines", "ModuleEnginesFX"):
                m_th = re.search(r"^\s*maxThrust\s*=\s*([0-9.eE+-]+)", mod, re.M)
                m_eid = re.search(r"^\s*engineID\s*=\s*(\S+)", mod, re.M)
                curves = _extract_subblocks(mod, "atmosphereCurve")
                isp_vac = _parse_curve_value(curves[0], 0) if curves else None
                isp_sl = _parse_curve_value(curves[0], 1) if curves else None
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
                    engine_modes.append(
                        {
                            "engine_id": m_eid.group(1).strip() if m_eid else "",
                            "thrust_vac": float(m_th.group(1)),
                            "isp_vac": mode_isp_vac,
                            "isp_sl": mode_isp_sl,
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

        variant_hidden = _parse_part_variants_hidden(pb)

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
            "drag_cube_size": drag_cube_size,
            "module_hints": {
                "depth_masks": sorted(depth_masks),
                "shrouds": sorted(shrouds),
                "variant_hidden": sorted(variant_hidden),
                "is_cargo_bay": is_cargo_bay,
                "is_fairing": is_fairing,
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

        if not force_rebuild and STUDIO_INDEX_CACHE.exists():
            try:
                cached = json.loads(STUDIO_INDEX_CACHE.read_text(encoding="utf-8"))
                if cached.get("schema") == STUDIO_INDEX_SCHEMA and cached.get("parts"):
                    if mm_mtime is None or abs(cached.get("mtime", 0.0) - mm_mtime) < 1.0:
                        return cls(cached["parts"])
            except Exception:
                pass

        if not mm_exists:
            raise FileNotFoundError(f"ModuleManager.ConfigCache not found at {MM_CACHE}")

        raw = MM_CACHE.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
        parts = _parse_config_cache_parts(raw)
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
                json.dump({"schema": STUDIO_INDEX_SCHEMA, "mtime": mm_mtime, "parts": parts}, tf)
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
                "positions": positions,
                "normals": normals,
                "indices": indices,
                "is_cover": False,
                "is_shroud": False,
            }
        ],
        "vertex_count": 24,
        "triangle_count": 12,
        "fallback": True,
    }


def _should_skip_node(node: MuNode, hidden_names: set[str], materials: list[MuMaterial]) -> bool:
    name_low = node.name.lower()
    if node.name in hidden_names or name_low in hidden_names:
        return True
    if _SKIP_NAME_RE.search(node.name):
        return True
    # Unity layer 21 = Part Triggers (airlocks/ladders), layer 26 = WheelCollidersIgnore
    if node.layer in (21, 26):
        return True
    if node.tag and node.tag.lower() in ("airlock", "ladder", "icon_hidden"):
        return True
    # Check material shaders if available
    if node.material_indices and materials:
        shaders = [
            materials[idx].shader.lower()
            for idx in node.material_indices
            if 0 <= idx < len(materials)
        ]
        if shaders and all(("depthmask" in sh or "particle" in sh) for sh in shaders):
            return True
    return False


def build_part_mesh(part_name_or_title: str, index: PartConfigIndex) -> dict[str, Any]:
    """Resolve a part, parse its .mu model(s), and return Three.js RH mesh JSON."""
    spec = index.resolve(part_name_or_title)
    if spec is None:
        return _make_fallback_box_mesh(None, part_name_or_title)

    model_entries = _resolve_part_models(spec)
    if not model_entries:
        return _make_fallback_box_mesh(spec, part_name_or_title)

    hints = spec.get("module_hints", {})
    hidden_names = {n for n in hints.get("depth_masks", [])} | {n.lower() for n in hints.get("depth_masks", [])}
    hidden_names |= {n for n in hints.get("variant_hidden", [])} | {n.lower() for n in hints.get("variant_hidden", [])}
    shroud_names = {n.lower() for n in hints.get("shrouds", [])}
    is_cargo_bay = bool(hints.get("is_cargo_bay", False))
    is_fairing = bool(hints.get("is_fairing", False))

    submeshes: list[dict[str, Any]] = []
    total_verts = 0
    total_tris = 0

    for mu_path, m_pos, m_rot_euler, m_scale in model_entries:
        try:
            mu = parse_mu_file(mu_path)
        except Exception:
            continue

        model_mat = mat4_from_trs(m_pos, unity_euler_to_quat(*m_rot_euler), m_scale)

        def _walk(
            node: MuNode,
            parent_mat: Mat4,
            ancestor_hidden: bool,
            ancestor_shroud: bool,
            is_root: bool = False,
        ) -> None:
            nonlocal total_verts, total_tris
            # KSP's PartLoader resets the .mu root prefab's Unity scene transform
            # (artists place multiple prefabs side-by-side in a Unity scene before PartTools export;
            # MODEL { position, rotation, scale } + rescaleFactor already live in parent_mat).
            if is_root:
                local_mat = MAT4_IDENTITY
            else:
                local_mat = mat4_from_trs(node.local_pos, node.local_rot, node.local_scale)
            world_mat = mat4_mul(parent_mat, local_mat)

            name_low = node.name.lower()
            is_hidden = ancestor_hidden or (node.name in hidden_names) or (name_low in hidden_names)
            is_shroud = ancestor_shroud or (name_low in shroud_names) or bool(_SHROUD_NAME_RE.search(node.name))

            if not is_hidden and node.has_renderer and node.mesh is not None and not _should_skip_node(node, hidden_names, mu.materials):
                mesh = node.mesh
                n_verts = len(mesh.verts) // 3
                all_indices: list[int] = []
                for tri_list in mesh.submeshes:
                    all_indices.extend(tri_list)

                if n_verts > 0 and len(all_indices) >= 3:
                    det = mat4_det3(world_mat)
                    nmat = mat4_normal_mat3(world_mat)

                    # Transform vertices in Unity LH -> convert to Three.js RH (x, y, -z)
                    m00, m01, m02, m03 = world_mat[0]
                    m10, m11, m12, m13 = world_mat[1]
                    m20, m21, m22, m23 = world_mat[2]
                    mv = mesh.verts
                    positions: list[float] = [0.0] * (n_verts * 3)
                    for i in range(n_verts):
                        vx, vy, vz = mv[3 * i], mv[3 * i + 1], mv[3 * i + 2]
                        wx = m00 * vx + m01 * vy + m02 * vz + m03
                        wy = m10 * vx + m11 * vy + m12 * vz + m13
                        wz = m20 * vx + m21 * vy + m22 * vz + m23
                        positions[3 * i] = round(wx, 4)
                        positions[3 * i + 1] = round(wy, 4)
                        positions[3 * i + 2] = round(-wz, 4)

                    # Reverse triangle winding for LH -> RH reflection; flip back if scale det < 0
                    flip_winding = det >= 0.0
                    indices: list[int] = []
                    for k in range(0, len(all_indices) - 2, 3):
                        i0, i1, i2 = all_indices[k], all_indices[k + 1], all_indices[k + 2]
                        if 0 <= i0 < n_verts and 0 <= i1 < n_verts and 0 <= i2 < n_verts:
                            if flip_winding:
                                indices.extend((i0, i2, i1))
                            else:
                                indices.extend((i0, i1, i2))

                    # Transform normals if present, else compute smooth normals
                    if len(mesh.normals) == n_verts * 3:
                        n00, n01, n02 = nmat[0]
                        n10, n11, n12 = nmat[1]
                        n20, n21, n22 = nmat[2]
                        mn = mesh.normals
                        normals: list[float] = [0.0] * (n_verts * 3)
                        for i in range(n_verts):
                            nx, ny, nz = mn[3 * i], mn[3 * i + 1], mn[3 * i + 2]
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

                    is_cover = bool(
                        (is_cargo_bay and _COVER_NAME_RE.search(node.name))
                        or (is_fairing and _COVER_NAME_RE.search(node.name))
                    )
                    if indices:
                        submeshes.append(
                            {
                                "name": node.name or "mesh",
                                "positions": positions,
                                "normals": normals,
                                "indices": indices,
                                "is_cover": is_cover,
                                "is_shroud": is_shroud,
                            }
                        )
                        total_verts += n_verts
                        total_tris += len(indices) // 3

            for child in node.children:
                _walk(child, world_mat, is_hidden, is_shroud)

        _walk(mu.root, model_mat, False, False, is_root=True)

    if not submeshes:
        return _make_fallback_box_mesh(spec, part_name_or_title)

    # Compute tight bounding box (preferring non-shroud geometry if present)
    bbox_subs = [sm for sm in submeshes if not sm["is_shroud"]] or submeshes
    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")
    for sm in bbox_subs:
        pts = sm["positions"]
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
        "vertex_count": total_verts,
        "triangle_count": total_tris,
        "fallback": False,
    }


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
            print(
                f"{'  ' * depth}- {n.name!r} rend={n.has_renderer} v={verts} t={tris} "
                f"pos={tuple(round(v, 3) for v in n.local_pos)} scl={tuple(round(v, 3) for v in n.local_scale)}"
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
        print(json.dumps({"spec": spec, "mesh_summary": {k: v for k, v in mesh.items() if k != "submeshes"}, "submesh_names": [(s["name"], len(s["indices"]) // 3, s["is_cover"], s["is_shroud"]) for s in mesh["submeshes"]]}, indent=2))
        return 0 if not mesh["fallback"] else 1

    if args.test_draft:
        return _cli_test_draft(Path(args.test_draft), index)

    if args.test_craft:
        return _cli_test_craft(Path(args.test_craft), index)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
