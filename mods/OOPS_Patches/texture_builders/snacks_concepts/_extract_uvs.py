#!/usr/bin/env python3
"""Ground-truth audit: PNG vs DDS V-flip, normal map encoding, and exact UV layouts for Snacks & ReStock meshes."""

from pathlib import Path
import struct
import sys
from PIL import Image, ImageDraw

sys.path.insert(0, "/home/schau/code/ksp")
from tools import mu_parser as mp

GD = Path("/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData")
OUT = Path("/home/schau/code/ksp/scratch/snacks_concepts")
OUT.mkdir(parents=True, exist_ok=True)


def check_vflip():
    p_dds = GD / "ReStock/Assets/Science/restock-science-1.dds"
    p_png = GD / "OOPS_Patches/Textures/restock-materialbay-125-dark.png"
    a = Image.open(p_dds).convert("L").resize((128, 128))
    b = Image.open(p_png).convert("L").resize((128, 128))
    b_flip = b.transpose(Image.Transpose.FLIP_TOP_BOTTOM)

    def sad(im1, im2):
        d1, d2 = list(im1.getdata()), list(im2.getdata())
        return sum(abs(x - y) for x, y in zip(d1, d2)) / len(d1)

    print("=== PNG vs DDS V-FLIP CHECK (ScienceJr) ===")
    print(f"  SAD(dds, png_as_is)   = {sad(a, b):.2f}")
    print(f"  SAD(dds, png_flipped) = {sad(a, b_flip):.2f}")
    # Also compare alpha channels (which are identical except V-flip!)
    aa = Image.open(p_dds).convert("RGBA").split()[3].resize((128, 128))
    ba = Image.open(p_png).convert("RGBA").split()[3].resize((128, 128))
    ba_flip = ba.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    print(f"  Alpha SAD(dds, png_as_is)   = {sad(aa, ba):.2f}")
    print(f"  Alpha SAD(dds, png_flipped) = {sad(aa, ba_flip):.2f}")


def check_normal_maps():
    print("\n=== NORMAL MAP CHANNEL ENCODING CHECK ===")
    paths = [
        "Squad/Parts/Command/probeCoreCube/QBE_New_NRM.png",
        "SquadExpansion/MakingHistory/Parts/Payload/Assets/SM18_NRM.png",
        "Squad/Parts/Aero/cones/Assets/rocketNoseCones_O_Normal.png",
        "ReStock/Assets/FuelTank/restock-fueltank-125-1-n.dds",
        "ReStock/Assets/FuelTank/restock-rcs-tank-1-n.dds",
        "WildBlueIndustries/Snacks/Parts/Payload/Size1Tanks_normal.dds",
    ]
    for rel in paths:
        p = GD / rel
        if not p.exists():
            print(f"  {rel}: MISSING")
            continue
        im = Image.open(p).convert("RGBA")
        bands = im.split()
        stats = []
        for name, b in zip("RGBA", bands):
            h = b.histogram()
            n = im.width * im.height
            mean = sum(i * c for i, c in enumerate(h)) / n
            mn = next(i for i, c in enumerate(h) if c > 0)
            mx = next(255 - i for i, c in enumerate(reversed(h)) if c > 0)
            stats.append(f"{name}=[{mn},{mean:.0f},{mx}]")
        print(f"  {rel} ({im.size}, orig={Image.open(p).mode}): {' '.join(stats)}")


def parse_mu_full_uvs(path: Path):
    """Parse .mu returning list of rendered meshes with world verts, UVs, normals, and triangle indices."""
    data = path.read_bytes()
    s = mp._BinStream(data)
    assert s.read_uint() == mp.MU_MAGIC
    version = s.read_uint()
    s.read_string()
    meshes = []

    def read_mesh_with_uv():
        assert s.read_int() == mp.ET_MESH_START
        nv = s.read_int()
        _sc = s.read_int()
        verts, uvs, norms, tris = [], [], [], []
        while True:
            met = s.read_int()
            if met == mp.ET_MESH_END:
                break
            if met == mp.ET_MESH_VERTS:
                verts = list(s.read_floats(nv * 3))
            elif met == mp.ET_MESH_UV:
                uvs = list(s.read_floats(nv * 2))
            elif met == mp.ET_MESH_UV2:
                s.skip(nv * 8)
            elif met == mp.ET_MESH_NORMALS:
                norms = list(s.read_floats(nv * 3))
            elif met == mp.ET_MESH_TANGENTS:
                s.skip(nv * 16)
            elif met == mp.ET_MESH_TRIANGLES:
                ni = s.read_int()
                tris.extend(s.read_ints(ni))
            elif met == mp.ET_MESH_BONEWEIGHTS:
                s.skip(nv * 32)
            elif met == mp.ET_MESH_BINDPOSES:
                s.skip(s.read_int() * 64)
            elif met == mp.ET_MESH_VERTEX_COLORS:
                s.skip(nv * 4)
            else:
                raise RuntimeError(met)
        return verts, uvs, norms, tris

    def walk(pm):
        nname = s.read_string()
        pos = s.read_floats(3)
        rot = s.read_floats(4)
        scl = s.read_floats(3)
        m = mp.mat4_mul(pm, mp.mat4_from_trs(pos, rot, scl))
        mdata = None
        has_r = False
        while not s.eof():
            et = s.read_int()
            if et == mp.ET_CHILD_TRANSFORM_START:
                walk(m)
            elif et == mp.ET_CHILD_TRANSFORM_END:
                break
            elif et == mp.ET_ANIMATION:
                mp._read_animation(s)
            elif et == mp.ET_MESH_COLLIDER:
                s.read_byte()
                mp._read_mesh(s)
            elif et == mp.ET_MESH_COLLIDER2:
                s.read_byte()
                s.read_byte()
                mp._read_mesh(s)
            elif et == mp.ET_SPHERE_COLLIDER:
                s.skip(16)
            elif et == mp.ET_SPHERE_COLLIDER2:
                s.skip(17)
            elif et == mp.ET_CAPSULE_COLLIDER:
                s.skip(24)
            elif et == mp.ET_CAPSULE_COLLIDER2:
                s.skip(25)
            elif et == mp.ET_BOX_COLLIDER:
                s.skip(24)
            elif et == mp.ET_BOX_COLLIDER2:
                s.skip(25)
            elif et == mp.ET_WHEEL_COLLIDER:
                s.skip(76)
            elif et == mp.ET_MESH_FILTER:
                mdata = read_mesh_with_uv()
            elif et == mp.ET_MESH_RENDERER:
                has_r = True
                if version >= 1:
                    s.skip(2)
                s.read_ints(s.read_int())
            elif et == mp.ET_SKINNED_MESH_RENDERER:
                has_r = True
                s.read_ints(s.read_int())
                s.skip(24)
                s.read_int()
                s.read_byte()
                for _ in range(s.read_int()):
                    s.read_string()
                mdata = read_mesh_with_uv()
            elif et == mp.ET_MATERIALS:
                mp._read_materials(s, version)
            elif et == mp.ET_TEXTURES:
                mp._read_textures(s)
            elif et == mp.ET_LIGHT:
                s.skip(32)
                if version > 1:
                    s.skip(4)
            elif et == mp.ET_TAG_AND_LAYER:
                s.read_string()
                s.read_int()
            elif et == mp.ET_CAMERA:
                s.skip(41)
            elif et == mp.ET_PARTICLES:
                mp._skip_particles(s)
            else:
                raise RuntimeError(et)
        if mdata and has_r:
            verts, uvs, norms, tris = mdata
            wverts = []
            for i in range(0, len(verts), 3):
                vx, vy, vz = verts[i], verts[i + 1], verts[i + 2]
                wx = m[0][0] * vx + m[0][1] * vy + m[0][2] * vz + m[0][3]
                wy = m[1][0] * vx + m[1][1] * vy + m[1][2] * vz + m[1][3]
                wz = m[2][0] * vx + m[2][1] * vy + m[2][2] * vz + m[2][3]
                wverts.append((wx, wy, wz))
            meshes.append((nname, wverts, uvs, norms, tris))

    ident = ((1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0), (0.0, 0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1.0))
    walk(ident)
    return meshes


def dump_uv_wireframe_and_islands():
    print("\n=== UV LAYOUT ANALYSIS ===")
    # 1. Inline FL-T100_A, FL-T200_A, FL-T400_A overlaid on ReStock restock-fueltank-125-1.dds (flipped to PNG space!)
    # Note: Let's render in Unity UV space (u=0..1 left-to-right, v=1 at top -> v=0 at bottom, i.e., standard PNG image coords!)
    W = 1024
    base_dds = Image.open(GD / "ReStock/Assets/FuelTank/restock-fueltank-125-1.dds").convert("RGB")
    # Flip DDS vertically to standard PNG top-down orientation (we will verify this from check_vflip output!)
    base_png_orient = base_dds.transpose(Image.Transpose.FLIP_TOP_BOTTOM).resize((W, W))
    overlay = base_png_orient.copy()
    draw = ImageDraw.Draw(overlay)

    colors = {
        "FL-T100_A": (255, 60, 60),    # Red = snackTin500
        "FL-T200_A": (60, 255, 60),    # Green = snackTin1500
        "FL-T400_A": (60, 180, 255),   # Cyan = snackTin4500
    }
    for name, col in colors.items():
        meshes = parse_mu_full_uvs(GD / f"WildBlueIndustries/Snacks/Parts/Payload/{name}.mu")
        for mname, wverts, uvs, norms, tris in meshes:
            # Classify side-wall vs endcap triangles by normal_y
            side_us, side_vs, cap_us, cap_vs = [], [], [], []
            # Also check correlation of world_y vs UV_v on side wall!
            y_v_pairs = []
            for ti in range(0, len(tris), 3):
                i0, i1, i2 = tris[ti], tris[ti + 1], tris[ti + 2]
                pts = []
                for idx in (i0, i1, i2):
                    u, v = uvs[2 * idx], uvs[2 * idx + 1]
                    px = u * W
                    py = (1.0 - v) * W  # standard PNG top-down: v=1 at y=0, v=0 at y=W
                    pts.append((px, py))
                draw.line([pts[0], pts[1], pts[2], pts[0]], fill=col, width=1)
                # Face normal from world verts
                p0, p1, p2 = wverts[i0], wverts[i1], wverts[i2]
                e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
                e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
                ny = abs(e1[2] * e2[0] - e1[0] * e2[2])
                nx = abs(e1[1] * e2[2] - e1[2] * e2[1])
                nz = abs(e1[0] * e2[1] - e1[1] * e2[0])
                is_cap = ny > (nx * nx + nz * nz) ** 0.5
                for idx in (i0, i1, i2):
                    u, v = uvs[2 * idx], uvs[2 * idx + 1]
                    if is_cap:
                        cap_us.append(u); cap_vs.append(v)
                    else:
                        side_us.append(u); side_vs.append(v)
                        y_v_pairs.append((wverts[idx][1], v, u))
            # Check top vs bottom world_y -> UV v
            y_min = min(p[0] for p in y_v_pairs)
            y_max = max(p[0] for p in y_v_pairs)
            top_vs = [p[1] for p in y_v_pairs if p[0] > y_max - 0.05]
            bot_vs = [p[1] for p in y_v_pairs if p[0] < y_min + 0.05]
            print(
                f"  {name} ({mname}): "
                f"SIDE u=[{min(side_us):.4f},{max(side_us):.4f}] v=[{min(side_vs):.4f},{max(side_vs):.4f}] | "
                f"CAP u=[{min(cap_us):.4f},{max(cap_us):.4f}] v=[{min(cap_vs):.4f},{max(cap_vs):.4f}] | "
                f"top_y->v={sum(top_vs)/len(top_vs):.4f}, bot_y->v={sum(bot_vs)/len(bot_vs):.4f}"
            )
    overlay.save(OUT / "_uv_ref_inline.png")

    # 2. Radial restock-fueltank-rcs-radial-2.mu overlaid on restock-rcs-tank-1.dds
    rbase = Image.open(GD / "ReStock/Assets/FuelTank/restock-rcs-tank-1.dds").convert("RGB")
    rbase_png = rbase.transpose(Image.Transpose.FLIP_TOP_BOTTOM).resize((W, W))
    rover = rbase_png.copy()
    rdraw = ImageDraw.Draw(rover)
    rmeshes = parse_mu_full_uvs(GD / "ReStock/Assets/FuelTank/restock-fueltank-rcs-radial-2.mu")
    for mname, wverts, uvs, norms, tris in rmeshes:
        all_u, all_v = uvs[0::2], uvs[1::2]
        print(f"  radial-2 ({mname}): verts={len(wverts)} tris={len(tris)//3} u=[{min(all_u):.4f},{max(all_u):.4f}] v=[{min(all_v):.4f},{max(all_v):.4f}]")
        # Color triangles by 3D y height (red=top, green=mid, blue=bottom) and check bracket (z < center)
        ys = [w[1] for w in wverts]
        ymn, ymx = min(ys), max(ys)
        zs = [w[2] for w in wverts]
        zmn, zmx = min(zs), max(zs)
        print(f"    3D y=[{ymn:.3f},{ymx:.3f}] z=[{zmn:.3f},{zmx:.3f}]")
        for ti in range(0, len(tris), 3):
            i0, i1, i2 = tris[ti], tris[ti + 1], tris[ti + 2]
            cy = (wverts[i0][1] + wverts[i1][1] + wverts[i2][1]) / 3.0
            t = (cy - ymn) / max(1e-6, ymx - ymn)
            col = (int(255 * t), 220, int(255 * (1 - t)))
            pts = [(uvs[2 * i] * W, (1.0 - uvs[2 * i + 1]) * W) for i in (i0, i1, i2)]
            rdraw.line([pts[0], pts[1], pts[2], pts[0]], fill=col, width=1)
    rover.save(OUT / "_uv_ref_radial.png")

    # Also save Snacks current Size1Tanks.dds (flipped to PNG space) so we see Angel-125's exact UV layout too!
    stex = Image.open(GD / "WildBlueIndustries/Snacks/Parts/Payload/Size1Tanks.dds").convert("RGB")
    stex.transpose(Image.Transpose.FLIP_TOP_BOTTOM).save(OUT / "_uv_ref_snacks_orig.png")


if __name__ == "__main__":
    check_vflip()
    check_normal_maps()
    dump_uv_wireframe_and_islands()
