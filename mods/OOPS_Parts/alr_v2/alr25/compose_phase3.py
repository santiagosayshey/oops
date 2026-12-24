"""Phase 3 contact sheets.  Usage: compose_phase3.py [roundtrip] [uv]"""
from __future__ import annotations

import json
import sys

import compose as C
import export_mu as X
import kinematics as K

C.RAW = C.OUT / "raw3"


def roundtrip():
    from compose_phase2 import split
    C.RAW = C.OUT / "raw3"
    split("r4a", "r4b", "r4", "Hinge, rails and door seam", "Bellows, chrome rod and rigid hose")
    drop = K.Z_BOT - (K.pose(1.0)["ankle"][1] - K.ANKLE_H)
    C.grid(("r1", "r2", "r3", "r4"), (
        ("1  Deployed - clip time 0.0, 4 legs", f"Under a live X200-16, beside a live LT-2; reach {drop:.3f} m below the rim"),
        ("2  Stowed - clip time 1.0", "Posed by the ALR_Deploy clip stored in the .mu; live X200-16 on top and alongside"),
        ("3  Skid-shoe closeup", "Baked occlusion, brushed gunmetal, edge wear and waffle tread"),
        ("4  Upper bay  |  lower strut", "Baked seams, rivets and stencils on the exported UVs"),
    ), 2, C.OUT / "phase3_roundtrip.png", "ALR-25  |  Exported oops-alr-250.mu re-imported, baked textures only")


def uv():
    st = json.loads((X.WORK / "stats.json").read_text())
    n = st["nrm"]
    args = []
    for s in (*X.STEMS, X.NRM):
        args += ["-i", X.STAGE / f"{s}.png"]
    big, small = 900, 675
    names = ("Restock White", "Slate Gunmetal", "Matte Thermal", "Satin Titanium")
    f = [f"[0]split[a][b];[a]format=rgb24,scale={big}:{big}[p0];[b]alphaextract,format=rgb24,scale={big}:{big}[p1];[4]format=rgb24,scale={big}:{big}[p2]"]
    f += [f"[{i}]format=rgb24,scale={small}:{small},{C.txt(names[i], 14, 14, 22, 'white', C.BOLD, ':box=1:boxcolor=0x14171b@0.85:boxborderw=6')}[f{i}]" for i in range(4)]
    for i, t in enumerate(("Restock White - colour", "Restock White - smoothness (alpha 0-255)", "Normal map (OpenGL +Y)")):
        f.append(f"[p{i}]{C.txt(t, 14, 14, 22, 'white', C.BOLD, ':box=1:boxcolor=0x14171b@0.85:boxborderw=6')}[q{i}]")
    lines = [(f"UV fill {st['uv_pack_pct']}%   overlapping texels {st['overlap_texels']}   mirrored triangles {st['mirrored_tris']}   "
              f"normal map R {n['r'][0]}-{n['r'][1]}, G {n['g'][0]}-{n['g'][1]}, non-neutral {n['non_neutral_pct']}%", "white"),
             ("Measured medians: R G B / smoothness (10th-90th percentile)", "0x9aa3ad")]
    cols = (("skin", "Shell"), ("gunmetal", "Mechanism"), ("band", "Accent"), ("foot", "Skid-shoe"), ("dark", "Bay liner"), ("rubber", "Bellows"), ("sole", "Sole"), ("chrome", "Chrome rod"))
    text = [C.txt(s, 24, 24 + 34 * i, 22, c) for i, (s, c) in enumerate(lines)]
    x0, dx = 250, 304
    text += [C.txt(t, x0 + dx * i, 100, 19, "0xffc46b") for i, (_, t) in enumerate(cols)]
    for r, fin in enumerate(names):
        y = 134 + 34 * r
        text.append(C.txt(fin, 24, y, 19))
        for i, (k, _) in enumerate(cols):
            v = st["finishes"][fin][k]
            text.append(C.txt(f"{v['rgb'][0]} {v['rgb'][1]} {v['rgb'][2]} / {v['a']} ({v['a10_90'][0]}-{v['a10_90'][1]})", x0 + dx * i, y, 17, "0xdfe3e8", C.FONT))
    f += ["[q0][q1][q2]hstack=3[r0]", "[f0][f1][f2][f3]hstack=4[r1]", f"color=0x14171b:s={3 * big}x284:d=1,{','.join(text)}[t]", "[r0][r1][t]vstack=3[g]",
          f"[g]pad=iw:ih+54:0:54:0x14171b,{C.txt('ALR-25  |  Baked 2048 x 2048 atlas shared by all 8 legs, 3 shells and 4 mount plates', 18, 14, 24)}[o]"]
    C.ff(*args, "-filter_complex", ";".join(f), "-map", "[o]", "-frames:v", 1, "-update", 1, C.OUT / "phase3_uv_maps.png")
    print("chrome UV share %", st["finishes"]["Restock White"]["chrome"]["uv_pct"])


if __name__ == "__main__":
    todo = sys.argv[1:] or ["roundtrip", "uv"]
    if "roundtrip" in todo:
        roundtrip()
    if "uv" in todo:
        uv()
