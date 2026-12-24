"""Re-import the staged oops-alr-125.mu into an empty scene and render it beside live ReStock parts."""

from __future__ import annotations

import contextlib
import io

import addon_utils
import bpy

import builder
import kinematics as K
import parity_scene
import uv_bake

MU = uv_bake.EXPORT / "oops-alr-125.mu"
CLIP_SECONDS = 3.0


def _cull_backfaces(mat: bpy.types.Material) -> None:
    """KSP draws front faces only; do the same so a flipped or missing face shows as a hole here."""
    nt = mat.node_tree
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    surf = out.inputs["Surface"].links[0].from_socket
    mix, clear, geo = (nt.nodes.new(k) for k in ("ShaderNodeMixShader", "ShaderNodeBsdfTransparent", "ShaderNodeNewGeometry"))
    nt.links.new(geo.outputs["Backfacing"], mix.inputs[0])
    nt.links.new(surf, mix.inputs[1])
    nt.links.new(clear.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])


class Imported:
    """The actual exported binary: its own meshes, UVs, normals, hierarchy and ALR_Deploy curves."""

    def __init__(self) -> None:
        if not addon_utils.check("io_object_mu")[1]:
            addon_utils.enable("io_object_mu")
        from io_object_mu.import_mu import import_mu
        with contextlib.redirect_stdout(io.StringIO()):
            self.root = import_mu(bpy.context.scene.collection, str(MU), False, False)[0]
        self.nodes = [self.root, *self.root.children_recursive]
        mat = parity_scene.restock_material("rt_alr12", uv_bake.EXPORT / "alr12_slate_gunmetal_DIFF.png", uv_bake.EXPORT / "alr12_NRM.png", 0.35)
        _cull_backfaces(mat)
        self.animated = 0
        for o in self.nodes:
            if o.type == "MESH":
                o.data.materials.clear()
                o.data.materials.append(mat)
            if o.animation_data:
                self.animated += 1
                for tr in o.animation_data.nla_tracks:
                    tr.mute = False
                    for st in tr.strips:
                        st.extrapolation = "HOLD"
        keep = {f"Leg_{az:03d}" for az in K.LAYOUTS[4]}
        for o in self.nodes:
            chain, q = [], o
            while q:
                chain.append(q.name.split("\u2227")[0].split(".")[0])
                q = q.parent
            leg = next((c for c in chain if c.startswith("Leg_")), None)
            o.hide_render = o.hide_viewport = (leg is not None and leg not in keep) or any(c.startswith("CompactRimless") for c in chain)

    def pose(self, u: float) -> None:
        sc = bpy.context.scene
        f = sc.frame_start + u * CLIP_SECONDS * sc.render.fps
        sc.frame_set(int(f), subframe=f - int(f))
        bpy.context.view_layer.update()

    def scale_z(self, name: str) -> float:
        o = next(o for o in self.nodes if o.name.startswith(name))
        return o.matrix_local.to_scale().z


def _freeze(leg: parity_scene.LiveLeg) -> None:
    """Keep a placed live leg in its pose while the scene frame drives our clip."""
    held = [(o, o.matrix_basis.copy()) for o in [leg.root, *leg.root.children_recursive]]
    for o, m in held:
        o.animation_data_clear()
        o.matrix_basis = m


def render(only: set[str]) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    parity_scene.tank()
    parity_scene.terrier()
    deck = {True: -K.solve_pose(K.T_NOMINAL).reach, False: K.TERRIER_EXIT_Z - 0.02}
    spots = {True: ((2.45, -0.75), (3.35, -0.10)), False: ((1.60, -0.45), (2.45, 0.10))}
    live: dict[bool, list] = {True: [], False: []}
    turn = -0.6109
    for dep, name in ((True, "r1"), (False, "r2")):
        if only and name not in only:
            continue
        for rel, spec, xy in zip(("Ground/restock-leg-2.mu", "Ground/restock-leg-3.mu"), (builder.LT1, builder.LT2), spots[dep]):
            leg = parity_scene.LiveLeg(rel, 1.25, *spec)
            leg.place(xy, turn, deck[dep], dep)
            _freeze(leg)
            live[dep].append(leg)
    alr = Imported()
    builder.setup_render(56)
    builder.add_light("Key", (4.5, -6.5, 6.5), 2.6, 1050)
    builder.add_light("Fill", (-6.5, -4.0, 2.5), 5.0, 260)
    builder.add_light("Rim", (-2.0, 7.0, 5.0), 3.0, 800)
    st = builder.Studio()

    def stage(dep: bool, show: bool) -> None:
        for key, legs in live.items():
            for leg in legs:
                leg.show(show and key == dep)

    def want(n: str) -> bool:
        return not only or n in only

    nom = K.solve_pose(K.T_NOMINAL)
    alr.pose(0.0)
    a = alr.scale_z("DustBoot")
    if want("r1"):
        stage(True, True)
        st.shoot("r1", builder.WIDE, (0.95, 0.0, 0.36), builder.HERO, 16.0, 88, floor_z=deck[True])
    stage(True, False)
    if want("r3"):
        st.shoot("r3", builder.WIDE, nom.barrel.pt((0, 0, 1.43)), builder.polar(-52, 26), 4.0, 138, floor_z=deck[True])
    if want("r4"):
        st.shoot("r4", builder.WIDE, (1.02, 0.10, -0.03), builder.polar(60, 7), 4.4, 142)
    alr.pose(1.0)
    b = alr.scale_z("DustBoot")
    if want("r2"):
        stage(False, True)
        st.shoot("r2", builder.WIDE, (0.85, 0.0, 0.43), builder.HERO, 16.0, 99, floor_z=deck[False])
    uv_bake.sys_msg(f"round trip: {alr.animated} animated nodes, DustBoot scale {a:.4f} -> {b:.4f}")
    assert abs(a - K.BOOT_LEN_DEPLOYED) < 1e-4 and abs(b - K.BOOT_LEN_STOWED) < 1e-4
