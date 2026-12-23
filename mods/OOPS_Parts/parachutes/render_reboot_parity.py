"""Phase 1 look-dev: OOPS `PRS` family next to the REAL imported ReStock parachute and 1.25 m tank.

    /home/schau/.local/bin/blender --background --python-exit-code 1 \
        --python mods/OOPS_Parts/parachutes/render_reboot_parity.py -- [--shots a,b] [--draft] [--threads N] [--compose]

Shots are independent, so groups can render in parallel processes; `--compose` only (re)builds the two sheets.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import subprocess
import sys
import time

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import bpy  # type: ignore[import-not-found]  # noqa: E402
from mathutils import Matrix, Vector  # type: ignore[import-not-found]  # noqa: E402
import numpy as np  # type: ignore[import-not-found]  # noqa: E402

from mods.OOPS_Parts.mk3_lander.zones._common import ensure_io_object_mu  # noqa: E402
from mods.OOPS_Parts.parachutes import kinematics as K  # noqa: E402
from mods.OOPS_Parts.parachutes.builder import (  # noqa: E402
    PartRig,
    assign_zone_materials,
    build_part,
    ensure_collection,
    pose_part,
)
from mods.OOPS_Parts.parachutes.materials_pbr import (  # noqa: E402
    LED_STATES,
    PartMaterials,
    ksp_surface_group,
    set_led_state,
)

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
FRAMES = OUT / "reboot_frames"
RESTOCK = Path("/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets")
TANK_R = 0.625

# shot -> (width, height, title, subtitle)
PARITY_ROWS = [
    [("hero", 1500, 1000, "PRS-R1 vs REAL ReStock Mk2-R", "3/4 hero, both on the imported restock-fueltank-125-2.mu"),
     ("profile", 1000, 1000, "SIDE PROFILE", "PRS-R1 80 mm crown (top) vs ReStock 122 mm (bottom)"),
     ("bay", 1300, 1000, "PRS-R1 OPEN BAY, 105 deg", "Curved clamshells, rabbet, packed bag, LED")],
    [("underside", 1000, 1000, "ATTACH FACE (from hull side)", "Skirt tucks +Y into the hull on both parts"),
     ("i12_closed", 1400, 1000, "PRS-I12 ON ReStock 1.25 m TANK", "Closed: flush doors, bolted flanges, fairlead roller"),
     ("i12_open", 1400, 1000, "PRS-I12 OPEN + RISER", "Bridle leaves the open bay mouth and wraps the roller")],
]
VARIANT_ROWS = [
    [("roles_r1", 1300, 900, "PRS-R1 ROLES", "Main / Drogue / Drag role trim"),
     ("roles_r2", 1300, 900, "PRS-R2 ROLES", "Main / Drogue / Drag role trim"),
     ("finishes", 1300, 900, "HOUSING FINISHES", "ReStock White / Dark Thermal / Bare Metal")],
    [("led_green", 600, 600, "GREEN", "Full deploy"), ("led_blue", 600, 600, "BLUE", "Semi-deployed"),
     ("led_orange", 600, 600, "ORANGE", "Armed"), ("led_red", 600, 600, "RED", "Unsafe"),
     ("lineup", 1460, 600, "4-PART FAMILY", "PRS-I06, PRS-I12, PRS-R1, PRS-R2 at common scale")],
]


# ---------------------------------------------------------------------------
# Real ReStock parts
# ---------------------------------------------------------------------------


def _dds(path: Path, normal: bool) -> bpy.types.Image:
    """Load a ReStock DDS bottom-up (Unity V origin), decoding DXT5nm normals to RGB."""
    raw = bpy.data.images.load(str(path))
    raw.alpha_mode = "CHANNEL_PACKED"
    raw.colorspace_settings.name = "Non-Color"  # Keep stored sRGB codes untouched while flipping
    w, h = raw.size
    a = np.empty(w * h * 4, dtype=np.float32)
    raw.pixels.foreach_get(a)
    a = a.reshape(h, w, 4)[::-1].copy()
    bpy.data.images.remove(raw)
    if normal:
        nx, ny = a[:, :, 3] * 2 - 1, a[:, :, 1] * 2 - 1
        a[:, :, 0], a[:, :, 2], a[:, :, 3] = a[:, :, 3].copy(), 0.5 + 0.5 * np.sqrt(np.clip(1 - nx * nx - ny * ny, 0, 1)), 1.0
    img = bpy.data.images.new(f"{path.stem}_flipped", w, h, alpha=True)
    img.alpha_mode = "CHANNEL_PACKED"
    img.colorspace_settings.name = "Non-Color" if normal else "sRGB"
    img.pixels.foreach_set(a.ravel())
    img.update()
    img.pack()
    return img


def _restock_material(folder: str, stem: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(f"ReStock_{stem}")
    mat.use_nodes = True
    n, l = mat.node_tree.nodes, mat.node_tree.links
    n.clear()
    grp, out = n.new("ShaderNodeGroup"), n.new("ShaderNodeOutputMaterial")
    grp.node_tree = ksp_surface_group()
    d, b, nm = n.new("ShaderNodeTexImage"), n.new("ShaderNodeTexImage"), n.new("ShaderNodeNormalMap")
    d.image = _dds(RESTOCK / folder / f"{stem}.dds", False)
    b.image = _dds(RESTOCK / folder / f"{stem}-n.dds", True)
    nm.uv_map = "UVMap"
    l.new(d.outputs["Color"], grp.inputs["Albedo"])
    l.new(d.outputs["Alpha"], grp.inputs["Smoothness"])
    l.new(b.outputs["Color"], nm.inputs["Color"])
    l.new(nm.outputs["Normal"], grp.inputs["Normal"])
    l.new(grp.outputs[0], out.inputs["Surface"])
    return mat


def import_restock(rel: str, mat: bpy.types.Material, keep: tuple[str, ...]) -> bpy.types.Object:
    """Import a live ReStock `.mu`, keep only the named meshes, and return a holder empty at its origin."""
    ensure_io_object_mu()
    from io_object_mu.import_mu import import_mu  # type: ignore[import-not-found]

    coll = ensure_collection(f"ReStock_{Path(rel).stem}")
    root, _ = import_mu(coll, str(RESTOCK / rel), False, False)
    holder = bpy.data.objects.new(f"Holder_{Path(rel).stem}", None)
    coll.objects.link(holder)
    root.parent = holder
    root.location = (0.0, 0.0, 0.0)  # The importer drops new roots at an arbitrary offset
    for o in [root, *root.children_recursive]:
        ok = o.type == "MESH" and any(o.name.startswith(k) for k in keep)
        o["prs_keep"] = ok
        o.hide_render = not ok
        if ok:
            uv = o.data.uv_layers[0]
            uv.name = "UVMap"
            o.data.materials.clear()
            o.data.materials.append(mat)
    return holder


def show(holder: bpy.types.Object, on: bool) -> None:
    for o in holder.children_recursive:
        if o.type == "MESH" and o.get("prs_keep", True):
            o.hide_render = not on


# ---------------------------------------------------------------------------
# Studio
# ---------------------------------------------------------------------------


class Studio:
    def __init__(self, threads: int, draft: bool) -> None:
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        self.scene = sc = bpy.context.scene
        self.draft = draft
        sc.render.engine = "CYCLES"
        sc.cycles.device = "CPU"
        sc.cycles.use_denoising = True
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
        sc.cycles.use_adaptive_sampling = True
        sc.cycles.adaptive_threshold = 0.05 if draft else 0.02
        sc.cycles.samples = 20 if draft else 48
        sc.cycles.max_bounces = 5
        sc.render.use_persistent_data = True
        if threads:
            sc.render.threads_mode, sc.render.threads = "FIXED", threads
        sc.render.image_settings.file_format = "PNG"
        sc.render.image_settings.color_mode = "RGB"
        sc.view_settings.view_transform = "AgX"
        sc.view_settings.look = "AgX - Medium High Contrast"
        sc.view_settings.exposure = 0.35
        w = bpy.data.worlds.new("PRS_World")
        sc.world = w
        w.use_nodes = True
        n, l = w.node_tree.nodes, w.node_tree.links
        tc, sep, ramp = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeSeparateXYZ"), n.new("ShaderNodeValToRGB")
        l.new(tc.outputs["Generated"], sep.inputs[0])
        l.new(sep.outputs["Z"], ramp.inputs[0])
        ramp.color_ramp.elements[0].color = (0.048, 0.050, 0.054, 1)
        ramp.color_ramp.elements[1].color = (0.31, 0.325, 0.345, 1)
        l.new(ramp.outputs[0], n["Background"].inputs[0])
        self.coll = ensure_collection("Studio")
        cd = bpy.data.cameras.new("Cam")
        cd.clip_start = 0.005
        self.cam = bpy.data.objects.new("Cam", cd)
        self.coll.objects.link(self.cam)
        sc.camera = self.cam
        self.lights: list[bpy.types.Object] = []

    def light(self, target: Vector, right: Vector, back: Vector, dist: float, gain: float = 1.0) -> None:
        """Key/fill/rim built around the view (`back` points from the subject to the camera)."""
        for o in self.lights:
            bpy.data.objects.remove(o, do_unlink=True)
        self.lights = []
        up = Vector((0, 0, 1))
        for name, off, watts, size, col in (
            ("Key", -0.75 * right + 0.75 * back + 0.95 * up, 15.0, 0.75, (1.0, 0.985, 0.955)),
            ("Fill", 1.15 * right + 0.65 * back + 0.10 * up, 4.2, 1.3, (0.94, 0.97, 1.0)),
            ("Rim", 0.55 * right - 0.60 * back + 1.05 * up, 8.5, 0.7, (0.95, 0.98, 1.0)),
        ):
            ld = bpy.data.lights.new(name, "AREA")
            ld.energy, ld.size, ld.color = watts * dist * dist * gain, size * dist, col
            o = bpy.data.objects.new(name, ld)
            self.coll.objects.link(o)
            o.location = target + off * dist
            o.rotation_euler = (-off).to_track_quat("-Z", "Y").to_euler()
            self.lights.append(o)

    def shoot(self, name: str, w: int, h: int, cam: tuple, tgt: tuple, lens: float, *, light_d: float | None = None,
              gain: float = 1.0, ortho: float | None = None) -> None:
        c, t = Vector(cam), Vector(tgt)
        back = (c - t).normalized()
        flat = Vector((back.x, back.y, 0.0)).normalized()
        right = Vector((0, 0, 1)).cross(flat).normalized()
        self.cam.location = c
        self.cam.rotation_euler = (t - c).to_track_quat("-Z", "Y").to_euler()
        self.cam.data.lens = lens
        self.cam.data.type = "ORTHO" if ortho else "PERSP"
        if ortho:
            self.cam.data.ortho_scale = ortho
        self.light(t, right, flat, light_d or (c - t).length * 0.8, gain)
        k = 0.5 if self.draft else 1.0
        self.scene.render.resolution_x, self.scene.render.resolution_y = int(w * k), int(h * k)
        self.scene.render.filepath = str(FRAMES / f"{name}.png")
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        print(f"[PRS] {name} {time.time() - t0:.1f}s", flush=True)


# ---------------------------------------------------------------------------
# Parts
# ---------------------------------------------------------------------------


class Family:
    """Builds each part once and clones it for side-by-side variants."""

    def __init__(self, studio: Studio) -> None:
        self.studio = studio
        self.parts: dict[str, tuple[PartRig, PartMaterials]] = {}
        self.live: list[PartRig] = []
        self.spills: list[bpy.types.Object] = []
        self.reports: dict[str, dict] = {}

    def base(self, code: str) -> tuple[PartRig, PartMaterials]:
        if code not in self.parts:
            t0 = time.time()
            spec = next(s for s in K.ALL_SPECS if s.code == code)
            pm = PartMaterials(spec)
            rig = build_part(spec, pm.zones(), ensure_collection(f"PRS_{code}"))
            self.parts[code] = (rig, pm)
            self.reports[code] = rig.uv_report
            self._visible(rig, False)
            print(f"[PRS] built {code} {time.time() - t0:.1f}s uv={rig.uv_report}", flush=True)
        return self.parts[code]

    @staticmethod
    def _visible(rig: PartRig, on: bool) -> None:
        for o in rig.all_objects():
            if o.type == "MESH":
                o.hide_render = not on or o.name.startswith(("COLLIDER", "BakeTiles"))

    def clear(self) -> None:
        for rig in self.live:
            for o in rig.all_objects():
                bpy.data.objects.remove(o, do_unlink=True)
        for o in self.spills:
            bpy.data.objects.remove(o, do_unlink=True)
        self.live, self.spills = [], []

    def put(self, code: str, at: Matrix, *, finish="ReStockWhite", role="main", led="blue", open_deg=0.0, bag=True,
            canopy: str | None = None) -> PartRig:
        src, pm = self.base(code)
        twin: dict[bpy.types.Object, bpy.types.Object] = {}
        coll = ensure_collection("PRS_Live")
        for o in src.all_objects():
            c = o.copy()
            if o.type == "MESH" and "prs_zones" in o:
                c.data = o.data.copy()
            coll.objects.link(c)
            twin[o] = c
        for o, c in twin.items():
            if o.parent in twin:
                c.parent = twin[o.parent]
                c.matrix_parent_inverse = o.matrix_parent_inverse.copy()
            for md in c.modifiers:
                if md.type == "ARMATURE":
                    md.object = twin[md.object]
        rig = PartRig(src.spec, twin[src.root], twin[src.housing_root], {k: twin[o] for k, o in src.objects.items()},
                      {s: twin[p] for s, p in src.pivots.items()}, twin[src.canopy_root],
                      twin.get(src.armature), {r: (twin[a], twin[b]) for r, (a, b) in src.canopies.items()})
        rig.root.matrix_world = at
        self._visible(rig, True)
        zones = pm.zones(finish, role)
        zones["led"] = pm.led.copy()
        set_led_state(zones["led"], led)
        assign_zone_materials(rig, zones)
        pose_part(rig, open_deg=open_deg, bag=bag, canopy=canopy)
        bpy.context.view_layer.update()
        rgb, _, watts = LED_STATES[led]
        ld = bpy.data.lights.new("LED_Spill", "POINT")
        ld.color, ld.energy, ld.shadow_soft_size = rgb, watts, 0.003
        lo = bpy.data.objects.new("LED_Spill", ld)
        coll.objects.link(lo)
        lo.matrix_world = rig.objects["StatusLED"].matrix_world @ Matrix.Translation((0.0, 0.012, 0.0))
        self.spills.append(lo)
        self.live.append(rig)
        return rig


def on_hull(az_deg: float, z: float, r: float = TANK_R) -> Matrix:
    """Radial attach frame: part `-Y` (outward) mapped to the hull normal at azimuth `az` from `-Y` toward `+X`."""
    a = math.radians(az_deg)
    return Matrix.Translation((r * math.sin(a), -r * math.cos(a), z)) @ Matrix.Rotation(a, 4, "Z")


# ---------------------------------------------------------------------------
# Shots
# ---------------------------------------------------------------------------


class Shots:
    def __init__(self, studio: Studio) -> None:
        self.s, self.f = studio, Family(studio)
        self._ref: dict[str, bpy.types.Object] = {}

    def ref(self, which: str, on: bool, at: Matrix | None = None) -> None:
        if which not in self._ref:
            if not on:
                return
            if which == "tank":
                self._ref[which] = import_restock("FuelTank/restock-fueltank-125-2.mu", _restock_material("FuelTank", "restock-fueltank-125-1"), ("Tank400_A",))
            else:
                self._ref[which] = import_restock("Utility/restock-parachute-radial-1.mu", _restock_material("Utility", "restock-parachutes-1"), ("RadialChuteBase", "RadialChuteCap"))
        if at is not None:
            self._ref[which].matrix_world = at
        show(self._ref[which], on)

    def begin(self, tank: bool = False, chute: Matrix | None = None) -> None:
        self.f.clear()
        self.ref("tank", tank, Matrix.Identity(4))
        self.ref("chute", chute is not None, chute)

    def wall(self) -> None:
        if "wall" not in self._ref:
            me = bpy.data.meshes.new("Wall")
            me.from_pydata([(-9, 0, -9), (9, 0, -9), (9, 0, 9), (-9, 0, 9)], [], [(0, 1, 2, 3)])
            ob = bpy.data.objects.new("Wall", me)
            mt = bpy.data.materials.new("Wall")
            mt.use_nodes = True
            mt.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.055, 0.062, 0.072, 1)
            mt.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.75
            me.materials.append(mt)
            self.s.coll.objects.link(ob)
            self._ref["wall"] = ob
        self._ref["wall"].hide_render = False

    def no_wall(self) -> None:
        if "wall" in self._ref:
            self._ref["wall"].hide_render = True

    def run(self, name: str, w: int, h: int) -> None:
        self.no_wall()
        getattr(self, "led" if name.startswith("led_") else name)(name, w, h)

    def hero(self, n, w, h) -> None:
        self.begin(True, on_hull(24, 0.12))
        self.f.put("PRS-R1", on_hull(-24, 0.12), led="green")
        self.s.shoot(n, w, h, (-0.34, -3.05, 0.62), (0.035, -0.55, 0.115), 76, light_d=1.25)

    def profile(self, n, w, h) -> None:
        self.begin(True, on_hull(0, -0.24))
        self.f.put("PRS-R1", on_hull(0, 0.42), led="green")
        self.s.shoot(n, w, h, (3.0, -0.72, 0.02), (0.0, -0.66, 0.02), 50, light_d=1.3, ortho=1.42)

    def bay(self, n, w, h) -> None:
        self.begin(True)
        self.f.put("PRS-R1", on_hull(0, 0.10), led="blue", open_deg=105)
        self.s.shoot(n, w, h, (-0.30, -1.32, 0.42), (0.0, -0.66, 0.105), 62, light_d=0.75)

    def underside(self, n, w, h) -> None:
        self.begin(False, Matrix.Translation((0.22, 0, 0)))
        self.f.put("PRS-R1", Matrix.Translation((-0.20, 0, 0)))
        self.s.shoot(n, w, h, (0.30, 1.70, 0.50), (0.06, 0.0, 0.0), 64, light_d=1.0, gain=1.5)

    def i12_closed(self, n, w, h) -> None:
        self.begin(True)
        self.f.put("PRS-I12", Matrix.Translation((0, 0, 1.012 + 0.100)), led="green")
        self.s.shoot(n, w, h, (0.85, 2.35, 1.62), (0.02, 0.10, 1.06), 62, light_d=1.35)

    def i12_open(self, n, w, h) -> None:
        self.begin(True)
        self.f.put("PRS-I12", Matrix.Translation((0, 0, 1.012 + 0.100)), led="blue", open_deg=105, bag=False, canopy="main")
        self.s.shoot(n, w, h, (0.62, 1.95, 1.52), (0.0, 0.50, 1.14), 62, light_d=1.0, gain=1.35)

    def _row(self, code: str, pitch: float, variants: list[dict]) -> None:
        self.wall()
        for i, kw in enumerate(variants):
            self.f.put(code, Matrix.Translation(((i - (len(variants) - 1) / 2) * pitch, 0, 0)), **kw)

    ROLES = [dict(role="main", led="green"), dict(role="drogue", led="orange"), dict(role="drag", led="blue")]

    def roles_r1(self, n, w, h) -> None:
        self.begin()
        self._row("PRS-R1", 0.32, self.ROLES)
        self.s.shoot(n, w, h, (-0.30, -1.62, 0.34), (0.0, -0.04, 0.0), 58, light_d=1.0)

    def roles_r2(self, n, w, h) -> None:
        self.begin()
        self._row("PRS-R2", 0.45, self.ROLES)
        self.s.shoot(n, w, h, (-0.42, -2.28, 0.48), (0.0, -0.05, 0.0), 58, light_d=1.4)

    def finishes(self, n, w, h) -> None:
        self.begin()
        self._row("PRS-R1", 0.32, [dict(finish=f, led=c) for f, c in (("ReStockWhite", "blue"), ("DarkThermal", "green"), ("BareMetal", "orange"))])
        self.s.shoot(n, w, h, (0.30, -1.62, 0.34), (0.0, -0.04, 0.0), 58, light_d=1.0)

    def led(self, n, w, h) -> None:
        self.begin()
        self.wall()
        rig = self.f.put("PRS-R1", Matrix.Identity(4), led=n.split("_", 1)[1])
        c = rig.objects["StatusLED"].matrix_world.translation
        self.s.shoot(n, w, h, (c.x - 0.045, c.y - 0.165, c.z + 0.105), tuple(c), 85, light_d=0.45, gain=0.42)

    def lineup(self, n, w, h) -> None:
        self.begin()
        face = Matrix.Rotation(math.pi, 4, "Z")  # Inline bays face +Y; turn them toward this camera
        self.f.put("PRS-I06", Matrix.Translation((-1.20, 0.10, 0.0)) @ face, led="green")
        self.f.put("PRS-I12", Matrix.Translation((-0.17, 0.30, 0.0)) @ face, led="blue", role="drogue")
        self.f.put("PRS-R1", Matrix.Translation((0.70, -0.05, 0.0)) @ Matrix.Rotation(math.radians(14), 4, "Z"), role="main", led="orange")
        self.f.put("PRS-R2", Matrix.Translation((1.07, -0.05, 0.0)) @ Matrix.Rotation(math.radians(14), 4, "Z"), role="drag", led="green")
        self.s.shoot(n, w, h, (-0.15, -5.2, 1.45), (-0.15, 0.0, 0.0), 65, light_d=1.8)


# ---------------------------------------------------------------------------
# Contact sheets (ffmpeg)
# ---------------------------------------------------------------------------

BOLD = "/usr/share/fonts/fonts-go/Go-Bold.ttf"
REG = "/usr/share/fonts/fonts-go/Go-Regular.ttf"


def _esc(t: str) -> str:
    return t.replace("\\", "\\\\").replace(":", "\\:").replace("'", "").replace(",", "\\,")


def compose(rows: list, title: str, out: Path) -> None:
    pad, head, cap = 20, 84, 74
    width = max(sum(p[1] for p in r) + pad * (len(r) + 1) for r in rows)
    height = head + sum(r[0][2] + cap + pad for r in rows)
    cmd = ["/usr/bin/ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x14181e:s={width}x{height}:d=1"]
    chain, last, i, y = [], "0:v", 0, head
    texts = [(BOLD, 38, "white", pad, 24, title)]
    for r in rows:
        gap = (width - sum(p[1] for p in r)) // (len(r) + 1)
        x = gap
        for name, w, h, t, sub in r:
            cmd += ["-i", str(FRAMES / f"{name}.png")]
            i += 1
            chain.append(f"[{i}:v]scale={w}:{h}:flags=lanczos[p{i}]")
            chain.append(f"[{last}][p{i}]overlay={x}:{y + cap}[o{i}]")
            last = f"o{i}"
            texts += [(BOLD, 26, "white", x, y + 8, t), (REG, 20, "0x9fb0c2", x, y + 42, sub)]
            x += w + gap
        y += r[0][2] + cap + pad
    draw = ",".join(f"drawtext=fontfile={f}:text='{_esc(t)}':expansion=none:fontsize={s}:fontcolor={c}:x={x}:y={y}" for f, s, c, x, y, t in texts)
    chain.append(f"[{last}]{draw}[v]")
    subprocess.run([*cmd, "-filter_complex", ";".join(chain), "-map", "[v]", "-frames:v", "1", str(out)], check=True)
    print(f"[PRS] sheet {out}", flush=True)


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="all")
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--threads", type=int, default=0)
    ap.add_argument("--compose", action="store_true", help="only build the sheets from existing frames")
    a = ap.parse_args(argv)
    FRAMES.mkdir(parents=True, exist_ok=True)
    table = {p[0]: p for r in (*PARITY_ROWS, *VARIANT_ROWS) for p in r}
    if not a.compose:
        shots = Shots(Studio(a.threads, a.draft))
        for name in (table if a.shots == "all" else a.shots.split(",")):
            shots.run(name, *table[name][1:3])
        for code, rep in shots.f.reports.items():
            (OUT / f"reboot_uv_{code}.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    if a.compose or a.shots == "all":
        compose(PARITY_ROWS, "OOPS PRS reboot: side-by-side with live ReStock (Cycles, shared surface response)", OUT / "reboot_parity_sheet.png")
        compose(VARIANT_ROWS, "OOPS PRS reboot: roles, housing finishes, status LEDs, family", OUT / "reboot_variants_sheet.png")


if __name__ == "__main__":
    main()
