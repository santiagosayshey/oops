#!/usr/bin/env python3
"""Full KSP .mu parser with UVs, normals, tangents, and material/texture metadata."""
from __future__ import annotations

from dataclasses import dataclass, field
import math
from pathlib import Path
import struct
from typing import Any

import numpy as np
from PIL import Image

MU_MAGIC = 76543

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

_MAT_V3_LAYOUTS: dict[int, tuple[tuple[str, str], ...]] = {
    1: (("_MainTex", "t"),),
    2: (("_MainTex", "t"), ("_SpecColor", "c"), ("_Shininess", "f")),
    3: (("_MainTex", "t"), ("_BumpMap", "t")),
    4: (("_MainTex", "t"), ("_BumpMap", "t"), ("_SpecColor", "c"), ("_Shininess", "f")),
    5: (("_MainTex", "t"), ("_Emissive", "t"), ("_EmissiveColor", "c")),
    6: (("_MainTex", "t"), ("_SpecColor", "c"), ("_Shininess", "f"), ("_Emissive", "t"), ("_EmissiveColor", "c")),
    7: (("_MainTex", "t"), ("_BumpMap", "t"), ("_SpecColor", "c"), ("_Shininess", "f"), ("_Emissive", "t"), ("_EmissiveColor", "c")),
    8: (("_MainTex", "t"), ("_Cutoff", "f")),
    9: (("_MainTex", "t"), ("_BumpMap", "t"), ("_Cutoff", "f")),
    10: (("_MainTex", "t"),),
    11: (("_MainTex", "t"), ("_SpecColor", "c"), ("_Shininess", "f")),
    12: (("_MainTex", "t"), ("_Color", "c")),
    13: (("_MainTex", "t"), ("_Color", "c")),
    14: (("_MainTex", "t"), ("_Color", "c"), ("_InvFade", "f")),
    15: (("_MainTex", "t"), ("_Color", "c"), ("_InvFade", "f")),
    16: (("_MainTex", "t"), ("_BumpMap", "t"), ("_SpecColor", "c"), ("_Shininess", "f"), ("_Color", "c"), ("_Opacity", "f")),
}


@dataclass
class MuMeshFull:
    verts: np.ndarray = field(default_factory=lambda: np.zeros((0, 3), dtype=np.float32))
    uvs: np.ndarray = field(default_factory=lambda: np.zeros((0, 2), dtype=np.float32))
    uv2s: np.ndarray = field(default_factory=lambda: np.zeros((0, 2), dtype=np.float32))
    normals: np.ndarray = field(default_factory=lambda: np.zeros((0, 3), dtype=np.float32))
    tangents: np.ndarray = field(default_factory=lambda: np.zeros((0, 4), dtype=np.float32))
    submeshes: list[np.ndarray] = field(default_factory=list)


@dataclass
class MuMaterialFull:
    name: str = ""
    shader: str = ""
    props: dict[str, Any] = field(default_factory=dict)


@dataclass
class MuNodeFull:
    name: str = ""
    local_pos: tuple[float, float, float] = (0.0, 0.0, 0.0)
    local_rot: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)
    local_scale: tuple[float, float, float] = (1.0, 1.0, 1.0)
    tag: str = ""
    layer: int = 0
    mesh: MuMeshFull | None = None
    has_renderer: bool = False
    material_indices: list[int] = field(default_factory=list)
    children: list[MuNodeFull] = field(default_factory=list)


@dataclass
class MuModelFull:
    version: int
    name: str
    root: MuNodeFull
    materials: list[MuMaterialFull] = field(default_factory=list)
    textures: list[tuple[str, int]] = field(default_factory=list)


class _BinStream:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0
        self.length = len(data)

    def eof(self) -> bool:
        return self.pos >= self.length

    def skip(self, n: int) -> None:
        self.pos += n

    def read_bytes(self, n: int) -> bytes:
        out = self.data[self.pos : self.pos + n]
        self.pos += n
        return out

    def read_byte(self) -> int:
        b = self.data[self.pos]
        self.pos += 1
        return b

    def read_int(self) -> int:
        v = struct.unpack_from("<i", self.data, self.pos)[0]
        self.pos += 4
        return v

    def read_uint(self) -> int:
        v = struct.unpack_from("<I", self.data, self.pos)[0]
        self.pos += 4
        return v

    def read_float(self) -> float:
        v = struct.unpack_from("<f", self.data, self.pos)[0]
        self.pos += 4
        return v

    def read_floats(self, count: int) -> tuple[float, ...]:
        vals = struct.unpack_from(f"<{count}f", self.data, self.pos)
        self.pos += count * 4
        return vals

    def read_ints(self, count: int) -> tuple[int, ...]:
        vals = struct.unpack_from(f"<{count}i", self.data, self.pos)
        self.pos += count * 4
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
        return self.read_bytes(str_len).decode("utf-8", errors="replace")


def _read_mesh(s: _BinStream) -> MuMeshFull:
    et = s.read_int()
    assert et == ET_MESH_START, f"Expected ET_MESH_START, got {et}"
    num_verts = s.read_int()
    _submesh_count = s.read_int()
    mesh = MuMeshFull()
    while True:
        met = s.read_int()
        if met == ET_MESH_END:
            break
        if met == ET_MESH_VERTS:
            mesh.verts = np.frombuffer(s.read_bytes(num_verts * 12), dtype="<f4").reshape(num_verts, 3).copy()
        elif met == ET_MESH_UV:
            mesh.uvs = np.frombuffer(s.read_bytes(num_verts * 8), dtype="<f4").reshape(num_verts, 2).copy()
        elif met == ET_MESH_UV2:
            mesh.uv2s = np.frombuffer(s.read_bytes(num_verts * 8), dtype="<f4").reshape(num_verts, 2).copy()
        elif met == ET_MESH_NORMALS:
            mesh.normals = np.frombuffer(s.read_bytes(num_verts * 12), dtype="<f4").reshape(num_verts, 3).copy()
        elif met == ET_MESH_TANGENTS:
            mesh.tangents = np.frombuffer(s.read_bytes(num_verts * 16), dtype="<f4").reshape(num_verts, 4).copy()
        elif met == ET_MESH_TRIANGLES:
            n_idx = s.read_int()
            arr = np.frombuffer(s.read_bytes(n_idx * 4), dtype="<i4").reshape(-1, 3).copy()
            mesh.submeshes.append(arr)
        elif met == ET_MESH_BONEWEIGHTS:
            s.skip(num_verts * 32)
        elif met == ET_MESH_BINDPOSES:
            n_poses = s.read_int()
            s.skip(n_poses * 64)
        elif met == ET_MESH_VERTEX_COLORS:
            s.skip(num_verts * 4)
        else:
            raise ValueError(f"Unknown mesh entry type {met}")
    return mesh


def _skip_animation(s: _BinStream) -> None:
    num_clips = s.read_int()
    for _ in range(num_clips):
        _cname = s.read_string()
        s.skip(24)
        _wrap = s.read_int()
        num_curves = s.read_int()
        for _ in range(num_curves):
            _cpath = s.read_string()
            _cprop = s.read_string()
            _ctype = s.read_int()
            s.skip(8)
            num_keys = s.read_int()
            s.skip(num_keys * 20)
    _def_clip = s.read_string()
    _auto_play = s.read_byte()


def _read_materials(s: _BinStream, version: int) -> list[MuMaterialFull]:
    num_mats = s.read_int()
    mats: list[MuMaterialFull] = []
    for _ in range(num_mats):
        name = s.read_string()
        props: dict[str, Any] = {}
        if version >= 4:
            shader = s.read_string()
            num_props = s.read_int()
            for _ in range(num_props):
                pname = s.read_string()
                ptype = s.read_int()
                if ptype in (0, 1):
                    props[pname] = s.read_floats(4)
                elif ptype in (2, 3):
                    props[pname] = s.read_float()
                elif ptype == 4:
                    idx = s.read_int()
                    scale = s.read_floats(2)
                    offset = s.read_floats(2)
                    props[pname] = {"tex_idx": idx, "scale": scale, "offset": offset}
                else:
                    raise ValueError(f"Unknown v4 mat prop type {ptype}")
            mats.append(MuMaterialFull(name=name, shader=shader, props=props))
        else:
            mtype = s.read_int()
            layout = _MAT_V3_LAYOUTS[mtype]
            for pname, kind in layout:
                if kind == "t":
                    idx = s.read_int()
                    scale = s.read_floats(2)
                    offset = s.read_floats(2)
                    props[pname] = {"tex_idx": idx, "scale": scale, "offset": offset}
                elif kind == "c":
                    props[pname] = s.read_floats(4)
                elif kind == "f":
                    props[pname] = s.read_float()
            mats.append(MuMaterialFull(name=name, shader=f"legacy_{mtype}", props=props))
    return mats


def _read_textures(s: _BinStream) -> list[tuple[str, int]]:
    num_tex = s.read_int()
    out = []
    for _ in range(num_tex):
        tname = s.read_string()
        ttype = s.read_int()
        out.append((tname, ttype))
    return out


def _read_node(s: _BinStream, version: int, materials: list[MuMaterialFull], textures: list[tuple[str, int]]) -> MuNodeFull:
    node = MuNodeFull()
    node.name = s.read_string()
    node.local_pos = s.read_floats(3)
    node.local_rot = s.read_floats(4)
    node.local_scale = s.read_floats(3)
    while not s.eof():
        et = s.read_int()
        if et == ET_CHILD_TRANSFORM_START:
            node.children.append(_read_node(s, version, materials, textures))
        elif et == ET_CHILD_TRANSFORM_END:
            break
        elif et == ET_ANIMATION:
            _skip_animation(s)
        elif et == ET_MESH_COLLIDER:
            s.skip(1)
            _read_mesh(s)
        elif et == ET_MESH_COLLIDER2:
            s.skip(2)
            _read_mesh(s)
        elif et == ET_SPHERE_COLLIDER:
            s.skip(16)
        elif et == ET_SPHERE_COLLIDER2:
            s.skip(17)
        elif et == ET_CAPSULE_COLLIDER:
            s.skip(24)
        elif et == ET_CAPSULE_COLLIDER2:
            s.skip(25)
        elif et == ET_BOX_COLLIDER:
            s.skip(24)
        elif et == ET_BOX_COLLIDER2:
            s.skip(25)
        elif et == ET_WHEEL_COLLIDER:
            s.skip(76)
        elif et == ET_MESH_FILTER:
            node.mesh = _read_mesh(s)
        elif et == ET_MESH_RENDERER:
            node.has_renderer = True
            if version >= 1:
                s.skip(2)
            n_mats = s.read_int()
            node.material_indices = list(s.read_ints(n_mats))
        elif et == ET_SKINNED_MESH_RENDERER:
            node.has_renderer = True
            n_mats = s.read_int()
            node.material_indices = list(s.read_ints(n_mats))
            s.skip(24)
            s.read_int()
            s.read_byte()
            n_bones = s.read_int()
            for _ in range(n_bones):
                s.read_string()
            node.mesh = _read_mesh(s)
        elif et == ET_MATERIALS:
            materials.extend(_read_materials(s, version))
        elif et == ET_TEXTURES:
            textures.extend(_read_textures(s))
        elif et == ET_LIGHT:
            s.skip(32)
            if version > 1:
                s.skip(4)
        elif et == ET_TAG_AND_LAYER:
            node.tag = s.read_string()
            node.layer = s.read_int()
        elif et == ET_CAMERA:
            s.skip(41)
        elif et == ET_PARTICLES:
            s.skip(1 + 4 + 12 + 8 + 4 + 1 + 1 + 8 + 8 + 8 + 12 + 12 + 12 + 4 + 4 + 4 + 1 + 1 + 80 + 12 + 12 + 4 + 12 + 12 + 4 + 1 + 1 + 4 + 4 + 4 + 4 + 8 + 4 + 4 + 4)
        else:
            raise ValueError(f"Unknown entry type {et} at {s.pos - 4}")
    return node


def parse_mu_full(path: Path) -> MuModelFull:
    s = _BinStream(path.read_bytes())
    magic = s.read_uint()
    assert magic == MU_MAGIC
    version = s.read_uint()
    name = s.read_string()
    materials: list[MuMaterialFull] = []
    textures: list[tuple[str, int]] = []
    root = _read_node(s, version, materials, textures)
    return MuModelFull(version=version, name=name, root=root, materials=materials, textures=textures)


def mat4_from_trs_np(pos, rot, scale) -> np.ndarray:
    qx, qy, qz, qw = rot
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if n > 1e-12:
        qx, qy, qz, qw = qx / n, qy / n, qz / n, qw / n
    sx, sy, sz = scale
    xx, yy, zz = qx * qx, qy * qy, qz * qz
    xy, xz, yz = qx * qy, qx * qz, qy * qz
    wx, wy, wz = qw * qx, qw * qy, qw * qz
    m = np.array([
        [(1 - 2 * (yy + zz)) * sx, (2 * (xy - wz)) * sy, (2 * (xz + wy)) * sz, pos[0]],
        [(2 * (xy + wz)) * sx, (1 - 2 * (xx + zz)) * sy, (2 * (yz - wx)) * sz, pos[1]],
        [(2 * (xz - wy)) * sx, (2 * (yz + wx)) * sy, (1 - 2 * (xx + yy)) * sz, pos[2]],
        [0.0, 0.0, 0.0, 1.0],
    ], dtype=np.float64)
    return m


def collect_meshes(model: MuModelFull) -> list[dict[str, Any]]:
    """Traverse hierarchy and return world-space (Unity LH) meshes with metadata."""
    out = []

    def walk(node: MuNodeFull, parent_m: np.ndarray, path: str) -> None:
        local_m = mat4_from_trs_np(node.local_pos, node.local_rot, node.local_scale)
        world_m = parent_m @ local_m
        cur_path = f"{path}/{node.name}" if path else node.name
        if node.has_renderer and node.mesh is not None and len(node.mesh.verts) > 0:
            v_h = np.hstack([node.mesh.verts.astype(np.float64), np.ones((len(node.mesh.verts), 1))])
            v_w = (v_h @ world_m.T)[:, :3]
            lin = world_m[:3, :3]
            det = np.linalg.det(lin)
            norm_m = np.linalg.inv(lin).T if abs(det) > 1e-10 else np.eye(3)
            if len(node.mesh.normals) == len(node.mesh.verts):
                n_w = node.mesh.normals.astype(np.float64) @ norm_m.T
                lens = np.linalg.norm(n_w, axis=1, keepdims=True)
                n_w = np.divide(n_w, np.maximum(lens, 1e-12))
            else:
                n_w = np.zeros_like(v_w)
            t_w = None
            if len(node.mesh.tangents) == len(node.mesh.verts):
                t_xyz = node.mesh.tangents[:, :3].astype(np.float64) @ lin.T
                tlens = np.linalg.norm(t_xyz, axis=1, keepdims=True)
                t_xyz = np.divide(t_xyz, np.maximum(tlens, 1e-12))
                t_w = np.hstack([t_xyz, node.mesh.tangents[:, 3:4].astype(np.float64)])
            out.append({
                "name": node.name,
                "path": cur_path,
                "verts": v_w,
                "normals": n_w,
                "tangents": t_w,
                "uvs": node.mesh.uvs.astype(np.float64) if len(node.mesh.uvs) else np.zeros((len(v_w), 2)),
                "submeshes": node.mesh.submeshes,
                "material_indices": node.material_indices,
                "flip_winding": det < 0,
            })
        for ch in node.children:
            walk(ch, world_m, cur_path)

    walk(model.root, np.eye(4), "")
    return out


def load_ksp_dds(path: Path) -> Image.Image:
    """Load a KSP .dds file into an RGBA PIL image.

    Note: KSP .dds textures are stored vertically flipped relative to standard
    top-down PNGs (because Unity/DirectX DDS row 0 is UV v=1 in KSP's flipped
    loader — wait: we will verify orientation empirically against the .mu UVs!).
    """
    im = Image.open(path)
    return im.convert("RGBA")
