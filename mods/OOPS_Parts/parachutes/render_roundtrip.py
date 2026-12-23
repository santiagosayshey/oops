"""Round-trip check: the staged `.mu` binaries and baked PNGs, re-imported next to real ReStock parts.

    /home/schau/.local/bin/blender --background --python-exit-code 1 \
        --python mods/OOPS_Parts/parachutes/render_roundtrip.py -- [--shots a,b] [--draft] [--threads N] [--compose]

Nothing here touches the builder: geometry, UVs, materials and texture names all come out of the exported files.
Hatches turn by the `leftSign` / `rightSign` in the staged `.cfg`, as `ModuleOOPSParachuteHousing` turns them.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import bpy  # type: ignore[import-not-found]  # noqa: E402
from mathutils import Matrix, Quaternion, Vector  # type: ignore[import-not-found]  # noqa: E402

from mods.OOPS_Parts.mk3_lander.zones._common import ensure_io_object_mu  # noqa: E402
from mods.OOPS_Parts.parachutes.builder import ensure_collection  # noqa: E402
from mods.OOPS_Parts.parachutes.export_prs_mu import DIFF_CANOPY_CHECKER, EXPORT_PARTS_DIR, FINISHES, PARTS, ROLE_DIFF  # noqa: E402
from mods.OOPS_Parts.parachutes.materials_pbr import LED_STATES, ksp_surface_group  # noqa: E402
import mods.OOPS_Parts.parachutes.render_reboot_parity as rp  # noqa: E402

FRAMES = rp.OUT / "roundtrip_frames"
SHEET = rp.OUT / "reboot_roundtrip_sheet.png"
CFG = {p.part_id: p for p in PARTS}
R1, R2, I06, I12 = "oops-prs-radial-1", "oops-prs-radial-2", "oops-prs-inline-0625", "oops-prs-inline-125"

ROWS = [
    [("closed", 1350, 950, "EXPORTED PRS-R1 vs REAL ReStock Mk2-R", "oops-prs-radial-1.mu + baked PNGs on restock-fueltank-125-2.mu"),
     ("open", 1050, 950, "BOTH HATCHES AT 105 deg", "Driven by leftSign / rightSign from the staged .cfg"),
     ("drag", 1500, 950, "PRS-R2 DRAG SCALE CHECK", "16.0 m to the skirt, 7.2 m cruciform (bars are measured lengths)")],
    [("roles", 1300, 850, "ROLE SWITCH", "Main / Drogue / Drag PNGs on PRS_RoleTrimMat"),
     ("finishes", 1300, 850, "FINISH SWITCH", "White / Dark Thermal / Bare Metal: backplate follows the finish"),
     ("family", 1300, 850, "FAMILY", "All four exported .mu files at common scale")],
    [("i12_closed", 1950, 950, "EXPORTED PRS-I12 ON ReStock 1.25 m TANK", "Closed, Main role"),
     ("i12_open", 1950, 950, "PRS-I12 OPEN + RISER", "Flat RiserStrop over the roller, CanopyRoot at the bay mouth")],
]


def _base(name: str) -> str:
    head = name.split(".")[0]
    return head.rstrip("∧")


class Images:
    cache: dict[str, bpy.types.Image] = {}

    @classmethod
    def get(cls, stem: str, data: bool) -> bpy.types.Image:
        if stem not in cls.cache:
            img = bpy.data.images.load(str(EXPORT_PARTS_DIR / f"{stem}.png"))
            img.alpha_mode = "CHANNEL_PACKED"
            img.colorspace_settings.name = "Non-Color" if data else "sRGB"
            cls.cache[stem] = img
        return cls.cache[stem]


def _bumped(name: str, diff: str, nrm: str) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    n.clear()
    d, b, nm = n.new("ShaderNodeTexImage"), n.new("ShaderNodeTexImage"), n.new("ShaderNodeNormalMap")
    g, out = n.new("ShaderNodeGroup"), n.new("ShaderNodeOutputMaterial")
    g.node_tree = ksp_surface_group()
    d.image, b.image = Images.get(diff, False), Images.get(nrm, True)
    l.new(d.outputs["Color"], g.inputs["Albedo"])
    l.new(d.outputs["Alpha"], g.inputs["Smoothness"])
    l.new(b.outputs["Color"], nm.inputs["Color"])
    l.new(nm.outputs[0], g.inputs["Normal"])
    l.new(g.outputs[0], out.inputs["Surface"])
    return m


def _emissive(diff: str, emis: str, state: str) -> bpy.types.Material:
    rgb, strength, _ = LED_STATES[state]
    m = bpy.data.materials.new("LED")
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    b = n["Principled BSDF"]
    d, e, mix = n.new("ShaderNodeTexImage"), n.new("ShaderNodeTexImage"), n.new("ShaderNodeVectorMath")
    d.image, e.image = Images.get(diff, False), Images.get(emis, True)
    mix.operation = "MULTIPLY"
    mix.inputs[1].default_value = rgb
    l.new(d.outputs["Color"], b.inputs["Base Color"])
    l.new(e.outputs["Color"], mix.inputs[0])
    l.new(mix.outputs[0], b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = strength * 1.4
    b.inputs["Roughness"].default_value = 0.08
    return m


class Exported:
    """One imported `.mu` with B9PartSwitch-style texture and transform switching applied by name."""

    def __init__(self, part_id: str, at: Matrix, *, finish: str = "white", role: str = "main", led: str = "blue", open_deg: float = 0.0,
                 bag: bool = True, canopy: bool = False, pattern: str | None = None, stream: Vector | None = None) -> None:
        from io_object_mu.import_mu import import_mu  # type: ignore[import-not-found]

        cfg = CFG[part_id]
        coll = ensure_collection("Exported")
        root, _ = import_mu(coll, str(EXPORT_PARTS_DIR / f"{part_id}.mu"), False, False)
        self.root = root
        root.animation_data_clear()
        self.nodes = {}
        for o in [root, *root.children_recursive]:
            self.nodes.setdefault(o.name.split(".0")[0].rstrip("∧"), o)
            o.animation_data_clear()
            if o.type == "ARMATURE":
                for pb in o.pose.bones:
                    pb.scale = (1.0, 1.0, 1.0)
        root.location = (0, 0, 0)
        root.rotation_mode = "QUATERNION"
        root.matrix_world = at

        swaps = {cfg.diff("white"): cfg.diff(finish), ROLE_DIFF["main"]: ROLE_DIFF[role]}
        if pattern:
            swaps[next(t for t in ("oops_prs_canopy_orange_DIFF",))] = pattern
        made: dict[str, bpy.types.Material] = {}
        text = (EXPORT_PARTS_DIR / f"{part_id}.cfg").read_text(encoding="utf-8")
        show_canopy = role.capitalize() if canopy else None
        for o in root.children_recursive:
            if o.type != "MESH":
                continue
            name = _base(o.name)
            on = not name.startswith("COLLIDER")
            if name.startswith(("Canopy_", "RiserLines_")):
                on = show_canopy is not None and name.endswith(show_canopy)
            elif name == "RiserStrop":
                on = show_canopy is not None
            elif name == "PackedCanopyBag":
                on = bag
            o.hide_render = not on
            if not on or not o.data.materials:
                continue
            src = o.data.materials[0]
            if src.name not in made:
                tex = {p.name: p.tex.removesuffix(".png") for p in src.mumatprop.texture.properties}
                diff = swaps.get(tex["_MainTex"], tex["_MainTex"])
                made[src.name] = _emissive(diff, tex["_Emissive"], led) if "_Emissive" in tex else _bumped(src.name, diff, tex["_BumpMap"])
            o.data.materials.clear()
            o.data.materials.append(made[src.name])
        for tag, key in (("L", "leftSign"), ("R", "rightSign")):
            sign = float(next(ln.split("=")[1] for ln in text.splitlines() if ln.strip().startswith(key)))
            piv = self.nodes[f"HatchPivot_{tag}"]
            piv.rotation_mode = "QUATERNION"
            piv.rotation_quaternion = piv.rotation_quaternion @ Quaternion((0, 0, 1), math.radians(-sign * open_deg))  # Unity yaw -> Blender
        bpy.context.view_layer.update()
        if stream is not None:  # Stock ModuleParachute aims CanopyRoot.forward along the airstream
            cr = self.nodes["CanopyRoot"]
            pos = cr.matrix_world.translation.copy()
            fwd = (cr.matrix_world.to_3x3() @ Vector((0, 1, 0))).normalized()
            cr.matrix_world = Matrix.Translation(pos) @ fwd.rotation_difference(stream.normalized()).to_matrix().to_4x4() @ cr.matrix_world.to_3x3().to_4x4()
        bpy.context.view_layer.update()
        rgb, _, watts = LED_STATES[led]
        ld = bpy.data.lights.new("Spill", "POINT")
        ld.color, ld.energy, ld.shadow_soft_size = rgb, watts, 0.003
        self.spill = bpy.data.objects.new("Spill", ld)
        coll.objects.link(self.spill)
        self.spill.matrix_world = self.nodes["StatusLED"].matrix_world @ Matrix.Translation((0, 0.012, 0))

    def world_verts(self, name: str) -> list[Vector]:
        ob = next(o for o in self.root.children_recursive if o.type == "MESH" and _base(o.name) == name)
        ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
        return [ev.matrix_world @ v.co for v in ev.data.vertices]

    def remove(self) -> None:
        for o in [*self.root.children_recursive, self.root, self.spill]:
            bpy.data.objects.remove(o, do_unlink=True)


class RoundTrip(rp.Shots):
    def __init__(self, studio: rp.Studio) -> None:
        super().__init__(studio)
        self.live: list[Exported] = []

    def begin(self, tank: bool = False, chute: Matrix | None = None) -> None:
        for e in self.live:
            e.remove()
        self.live = []
        super().begin(tank, chute)

    def put(self, part_id: str, at: Matrix, **kw) -> Exported:
        self.live.append(Exported(part_id, at, **kw))
        return self.live[-1]

    def run(self, name: str, w: int, h: int) -> None:
        self.no_wall()
        getattr(self, name)(name, w, h)

    def closed(self, n, w, h) -> None:
        self.begin(True, rp.on_hull(24, 0.12))
        self.put(R1, rp.on_hull(-24, 0.12), led="green")
        self.s.shoot(n, w, h, (-0.34, -3.05, 0.62), (0.035, -0.55, 0.115), 78, light_d=1.25)

    def open(self, n, w, h) -> None:
        self.begin(True)
        self.put(R1, rp.on_hull(0, 0.10), open_deg=105)
        self.s.shoot(n, w, h, (0.0, -1.42, 0.50), (0.0, -0.67, 0.095), 62, light_d=0.80, gain=1.15)

    def drag(self, n, w, h) -> None:
        self.begin(True)
        self.ref("tank", True, Matrix.Rotation(math.radians(90), 4, "Y"))
        stream = Vector((1.0, 0.0, 0.0))
        at = Matrix.Translation((0.55, 0.0, TANK_TOP)) @ Matrix.Rotation(math.radians(-90), 4, "X") @ Matrix.Rotation(math.radians(90), 4, "Y")
        e = self.put(R2, at, role="drag", canopy=True, open_deg=105, bag=False, led="green", pattern=DIFF_CANOPY_CHECKER, stream=stream)
        anchor = e.nodes["CanopyRoot"].matrix_world.translation
        cloth = e.world_verts("Canopy_Drag")
        skirt = min(v.x for v in cloth) - anchor.x
        span = max(v.y for v in cloth) - min(v.y for v in cloth)
        tall = max(v.z for v in cloth) - min(v.z for v in cloth)
        print(f"[PRS] drag measured: skirt {skirt:.2f} m, span {span:.2f} x {tall:.2f} m", flush=True)
        self._bar(anchor + Vector((0.5 * skirt, 0, -4.35)), (skirt, 0.05, 0.05))
        self._bar(anchor + Vector((skirt + 3.6, 0, 0)), (0.05, 0.05, span))
        self.s.shoot(n, w, h, (8.6, -44.0, 7.0), (8.6, 0.0, 0.2), 66, light_d=11.0, gain=0.75)
        for b in self._bars:
            bpy.data.objects.remove(b, do_unlink=True)

    _bars: list = []

    def _bar(self, at: Vector, size: tuple[float, float, float]) -> None:
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=at)
        ob = bpy.context.active_object
        ob.scale = size
        m = bpy.data.materials.new("Bar")
        m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Emission Color"].default_value, b.inputs["Emission Strength"].default_value = (0.9, 0.95, 1.0, 1), 1.2
        ob.data.materials.append(m)
        self._bars = [*self._bars, ob]

    def _wall_row(self, pitch: float, items: list[tuple[str, dict]]) -> None:
        self.begin()
        self.wall()
        for i, (pid, kw) in enumerate(items):
            self.put(pid, Matrix.Translation(((i - (len(items) - 1) / 2) * pitch, 0, 0)), **kw)

    def roles(self, n, w, h) -> None:
        self._wall_row(0.32, [(R1, dict(role="main", led="green")), (R1, dict(role="drogue", led="orange")), (R1, dict(role="drag", led="blue"))])
        self.s.shoot(n, w, h, (-0.25, -1.62, 0.30), (0.0, -0.04, 0.0), 57, light_d=1.0)

    def finishes(self, n, w, h) -> None:
        self._wall_row(0.32, [(R1, dict(finish=f, led=c)) for f, c in zip(FINISHES, ("blue", "green", "orange"))])
        self.s.shoot(n, w, h, (0.25, -1.62, 0.30), (0.0, -0.04, 0.0), 57, light_d=1.0, gain=1.15)

    def family(self, n, w, h) -> None:
        self.begin()
        face = Matrix.Rotation(math.pi, 4, "Z")
        turn = Matrix.Rotation(math.radians(14), 4, "Z")
        self.put(I06, Matrix.Translation((-0.62, -0.55, -0.40)) @ face, led="green", role="drogue")
        self.put(I12, Matrix.Translation((-0.28, 0.45, 0.0)) @ face, led="blue", finish="metal")
        self.put(R1, Matrix.Translation((0.34, -0.60, -0.26)) @ turn, led="orange", finish="dark", role="drogue")
        self.put(R2, Matrix.Translation((0.72, -0.35, -0.12)) @ turn, led="green", role="drag")
        self.s.shoot(n, w, h, (0.0, -4.6, 1.35), (0.0, 0.0, -0.13), 72, light_d=1.7)

    def i12_closed(self, n, w, h) -> None:
        self.begin(True)
        self.put(I12, Matrix.Translation((0, 0, 1.112)), led="green")
        self.s.shoot(n, w, h, (0.85, 2.35, 1.52), (0.02, 0.10, 0.98), 56, light_d=1.35)

    def i12_open(self, n, w, h) -> None:
        self.begin(True)
        self.put(I12, Matrix.Translation((0, 0, 1.112)), open_deg=105, bag=False, canopy=True, stream=Vector((0.0, -0.05, 1.0)))
        self.s.shoot(n, w, h, (0.0, 2.35, 1.42), (0.0, 0.50, 1.09), 66, light_d=0.95, gain=1.35)


TANK_TOP = 0.625


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="all")
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--threads", type=int, default=0)
    ap.add_argument("--compose", action="store_true")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    rp.FRAMES = FRAMES
    FRAMES.mkdir(parents=True, exist_ok=True)
    table = {p[0]: p for r in ROWS for p in r}
    if not a.compose:
        ensure_io_object_mu()
        shots = RoundTrip(rp.Studio(a.threads, a.draft))
        for name in (table if a.shots == "all" else a.shots.split(",")):
            shots.run(name, *table[name][1:3])
    if a.compose or a.shots == "all":
        rp.compose(ROWS, "OOPS PRS round trip: exported .mu files with their baked PNGs, beside live ReStock", SHEET)


if __name__ == "__main__":
    main()
