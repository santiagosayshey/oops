"""ALR-50 Phase 3 export: oops-alr-500.mu + .cfg into the staged folder (never into the game).

blender -t 3 --background --python-exit-code 1 --python export_mu.py -- mu      write the model, then audit the binary
.venv/bin/python export_mu.py cfg                                              write the part config
.venv/bin/python export_mu.py verify                                           offline 1:1 check of both files
"""

from __future__ import annotations

import logging
import math
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[3])]

import kinematics as K  # noqa: E402

LOG = logging.getLogger("alr50")
STAGE = HERE.parent / "export" / "GameData" / "OOPS_Parts" / "Parts" / "ALR"
PART, URL = "oops-alr-500", "OOPS_Parts/Parts/ALR"
MU, CFG = STAGE / f"{PART}.mu", STAGE / f"{PART}.cfg"
CLIP, FPS, FRAME_0, FRAME_1 = "ALR_Deploy", 30, 1, 121  # io_object_mu time = (frame - frame_start) / fps
KEYS = (*range(1, 37, 4), *range(37, 67, 5), *range(67, 122, 6))  # stage ends land exactly on u = 0.30 and 0.55
NRM = "alr50_NRM"
FINISHES = (("RestockWhite", "ReStock White", "restock_white", "#bfc0bf", "#67686b"),
            ("SlateGunmetal", "Slate Gunmetal", "slate_gunmetal", "#6a6b6e", "#919394"),
            ("MatteThermal", "Matte Thermal", "matte_thermal", "#333539", "#747579"),
            ("SatinTitanium", "Satin Titanium", "satin_titanium", "#92918e", "#4c4e52"))
DIFF_DEFAULT = "alr50_restock_white_DIFF"
TANK_SLABS = 12
SLAB_T = 0.160
BLADE_BOX = ((0.300, 0.0, 2.900), (0.340, 0.620, 4.000))  # blade-local (n, y, s) centre and size
ACT_BOX = ((-0.185, 0.0, -1.225), (0.350, 0.460, 2.450))  # frame-local (o, y, -d): bay door and barrel
SOLE_BOX_H = 0.080


def u_state(frame: float) -> K.LegState:
    """Clip time runs Deployed (u = 0) to Stowed (u = 1)."""
    u = min(1.0, max(0.0, (frame - FRAME_0) / (FRAME_1 - FRAME_0)))
    return K.evaluate_state(round(1.0 - u, 9))


def sole_box() -> tuple[K.Vec3, K.Vec3]:
    """Deployed leg-frame centre and size of the flat ground-contact box, flush with the thermal sole."""
    pts = [K.blade_to_leg(s, n, y, K.PHI_DEP) for n, y, s in K.sole_loop(0.0, K.SOLE_BEVEL)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    size = (max(xs) - min(xs), 0.9 * (max(ys) - min(ys)), SOLE_BOX_H)
    return ((max(xs) + min(xs)) / 2, 0.0, K.Z_SOLE_DEPLOYED + SOLE_BOX_H / 2), size


# --- .mu (Blender) --------------------------------------------------------------------------------
def _channels(frame: float) -> dict[str, dict[tuple[str, int], float]]:
    st = u_state(frame)

    def about_y(angle: float) -> dict[tuple[str, int], float]:
        return {("rotation_quaternion", 0): math.cos(angle / 2), ("rotation_quaternion", 1): 0.0,
                ("rotation_quaternion", 2): math.sin(angle / 2), ("rotation_quaternion", 3): 0.0}

    def down(ext: float) -> dict[tuple[str, int], float]:
        return {("location", 0): 0.0, ("location", 1): 0.0, ("location", 2): -ext}

    return {"BladeBeam": about_y(st.phi), "ActuatorFrame": about_y(-st.alpha),
            "PusherSleeve": down(st.sleeve_ext), "PusherRod": down(st.rod_ext)}


def _moving_keys(body: str) -> list[int]:
    """Clip ends plus every key of the stage in which this body moves; holds need nothing in between."""
    lo, hi = {"BladeBeam": (67, 121), "ActuatorFrame": (37, 67)}.get(body, (1, 37))
    return sorted({FRAME_0, FRAME_1, *(k for k in KEYS if lo <= k <= hi)})


def _actions():
    """One shared action per body with exact-derivative Hermite keys."""
    import bpy

    eps, out = 0.02, {}
    for body, rest in _channels(FRAME_0).items():
        act = bpy.data.actions.new(f"ALR50_{body}")
        frames = _moving_keys(body)
        for (path, idx) in rest:
            fc = act.fcurves.new(path, index=idx)
            fc.keyframe_points.add(len(frames))
            for i, (kp, f) in enumerate(zip(fc.keyframe_points, frames)):
                a, b = max(FRAME_0, f - eps), min(FRAME_1, f + eps)
                value = _channels(f)[body][path, idx]
                slope = (_channels(b)[body][path, idx] - _channels(a)[body][path, idx]) / (b - a)
                left = (f - frames[i - 1]) / 3 if i else 1.0
                right = (frames[i + 1] - f) / 3 if i + 1 < len(frames) else 1.0
                kp.co = (f, value)
                kp.interpolation, kp.handle_left_type, kp.handle_right_type = "BEZIER", "FREE", "FREE"
                kp.handle_left, kp.handle_right = (f - left, value - left * slope), (f + right, value + right * slope)
        out[body] = act
    return out


def _strip(obj, action) -> None:
    track = obj.animation_data_create().nla_tracks.new()
    track.name = CLIP
    track.strips.new(CLIP, FRAME_0, action)
    obj.animation_data.action = None


def _material():
    import bpy

    mat = bpy.data.materials.new("ALR50_Mat")
    mp = mat.mumatprop
    mp.name, mp.shaderName = "ALR50_Mat", "KSP/Bumped Specular"
    for name, value in (("_Color", (1.0, 1.0, 1.0, 1.0)), ("_SpecColor", (0.7529, 0.7529, 0.7529, 1.0))):
        c = mp.color.properties.add()
        c.name, c.value = name, value
    f = mp.float3.properties.add()
    f.name, f.value = "_Shininess", 0.30
    for name, tex, bump in (("_MainTex", DIFF_DEFAULT, False), ("_BumpMap", NRM, True)):
        t = mp.texture.properties.add()
        t.name, t.tex, t.type, t.scale, t.offset = name, tex, bump, (1.0, 1.0), (0.0, 0.0)
    return mat


def stage_mu() -> None:
    import addon_utils
    import bpy
    from mathutils import Quaternion

    import bake_phase3
    import uv_layout as U

    pieces = bake_phase3.load_pieces()
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    from io_object_mu.export_mu import export_object  # type: ignore[import-not-found]

    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end, scene.render.fps = FRAME_0, FRAME_1, FPS
    scene.frame_set(FRAME_0)
    mat = _material()

    def node(name, parent, mesh=None, location=(0.0, 0.0, 0.0), rotation=None):
        obj = bpy.data.objects.new(name, mesh)
        obj.rotation_mode = "QUATERNION"
        scene.collection.objects.link(obj)
        obj.parent = parent
        obj.location = location
        obj.rotation_quaternion = rotation or Quaternion()
        return obj

    def clean(mesh):
        """Sole material, sole UV layer, no bake bookkeeping."""
        for layer in [u.name for u in mesh.uv_layers if u.name != U.UV]:
            mesh.uv_layers.remove(mesh.uv_layers[layer])
        for attr in [a.name for a in mesh.attributes if a.name in ("corner", "weight")]:
            mesh.attributes.remove(mesh.attributes[attr])
        mesh.materials.clear()
        mesh.materials.append(mat)
        mesh.polygons.foreach_set("material_index", [0] * len(mesh.polygons))
        return mesh

    def box(name, parent, centre, size, rotation=None):
        obj = node(name, parent, None, centre, rotation)
        bpy.context.view_layer.objects.active = obj
        mp = obj.muproperties
        mp.collider, mp.isTrigger, mp.separate = "MU_COL_BOX", False, True
        mp.size, mp.center = size, (0.0, 0.0, 0.0)

    root = node("ALR50_Root", None)
    root.muproperties.modelType = scene.musceneprops.modelType = "PART"
    model = node("ALR50_Model", root)
    for n in K.LEG_SETS:
        node(f"TankShell_{n}x", model, clean(U.tank_shell(pieces, n)))
    node("AftBulkhead", model, clean(U.bulkhead(pieces)))
    for pattern in K.ENGINE_MOUNTS:
        node(f"MountPlate_{pattern}", model, clean(U.mount(pieces, pattern)))

    up = (0.0, 0.0, 1.0)
    for i in range(TANK_SLABS):  # corners on the skin, so nothing pokes out past the hull
        a = math.radians(360.0 / TANK_SLABS * (i + 0.5))
        half = math.pi / TANK_SLABS
        r = K.R_TANK * math.cos(half) - SLAB_T / 2
        box(f"COL_Tank_{i:02d}", model, (r * math.cos(a), r * math.sin(a), 0.0),
            (SLAB_T, 2.0 * K.R_TANK * math.sin(half), K.H_TANK), Quaternion(up, a))

    mesh = {b: clean(U.single(pieces.mesh[n], b)) for b, n in (
        ("BladeBeam", "blade"), ("ActuatorFrame", "frame"), ("PusherSleeve", "sleeve"), ("PusherRod", "rod"),
        ("HingePins", "pins"))}
    actions, rest = _actions(), _channels(FRAME_0)
    turn = {b: Quaternion([rest[b]["rotation_quaternion", i] for i in range(4)]) for b in ("BladeBeam", "ActuatorFrame")}
    slide = {b: tuple(rest[b]["location", i] for i in range(3)) for b in ("PusherSleeve", "PusherRod")}
    (sx, sy, sz), sole_size = sole_box()
    s, n = K.leg_to_blade(sx, sz, K.PHI_DEP)
    for az in K.LEG_AZIMUTHS:
        leg = node(f"Leg_{az:03d}", model, rotation=Quaternion(up, math.radians(az)))
        blade = node(f"BladeBeam_{az:03d}", leg, mesh["BladeBeam"], (K.R_HINGE, 0.0, K.Z_HINGE), turn["BladeBeam"])
        frame = node(f"ActuatorFrame_{az:03d}", leg, mesh["ActuatorFrame"], (K.R_FRAME_HINGE, 0.0, K.Z_FRAME_HINGE),
                     turn["ActuatorFrame"])
        sleeve = node(f"PusherSleeve_{az:03d}", frame, mesh["PusherSleeve"], slide["PusherSleeve"])
        rod = node(f"PusherRod_{az:03d}", frame, mesh["PusherRod"], slide["PusherRod"])
        node(f"HingePins_{az:03d}", leg, mesh["HingePins"])
        for body, obj in (("BladeBeam", blade), ("ActuatorFrame", frame), ("PusherSleeve", sleeve), ("PusherRod", rod)):
            _strip(obj, actions[body])
        box(f"Col_Leg_{az:03d}", blade, *BLADE_BOX)
        box(f"Col_Foot_{az:03d}", blade, (n, sy, s), sole_size, turn["BladeBeam"].inverted())
        box(f"Col_Act_{az:03d}", frame, *ACT_BOX)
    anchor = bpy.data.actions.new("ALR50_Anchor")  # identity track, so the clip component sits on ALR50_Model
    for i in range(3):
        fc = anchor.fcurves.new("scale", index=i)
        fc.keyframe_points.add(2)
        for kp, f in zip(fc.keyframe_points, (FRAME_0, FRAME_1)):
            kp.co, kp.interpolation = (f, 1.0), "LINEAR"
        fc.update()
    _strip(model, anchor)
    bpy.context.view_layer.update()
    STAGE.mkdir(parents=True, exist_ok=True)
    mu = export_object(root, str(MU))
    LOG.info("exporter messages: %s", [m for _, m in getattr(mu, "messages", ())] or "none")
    mu.write(str(MU))
    LOG.info("wrote %s, %.2f MB", MU.name, MU.stat().st_size / 1048576)
    _audit_binary()


def _audit_binary() -> None:
    """Read shader, texture type and collider data back from the file itself."""
    from io_object_mu.mu import Mu  # type: ignore[import-not-found]

    mu = Mu()
    if not mu.read(str(MU)):
        raise RuntimeError("could not re-read the exported .mu")
    if len(mu.materials) != 1:
        raise RuntimeError(f"expected one material, found {[m.name for m in mu.materials]}")
    m = mu.materials[0]
    tex = {k: (mu.textures[t.index].name, mu.textures[t.index].type) for k, t in m.textureProperties.items()}
    LOG.info("material %s | %s | colours %s | floats %s | textures %s", m.name, m.shaderName,
             {k: tuple(round(x, 4) for x in v) for k, v in m.colorProperties.items()},
             {k: round(v, 4) for k, v in {**getattr(m, "floatProperties2", {}), **getattr(m, "floatProperties3", {})}.items()}, tex)
    if m.shaderName != "KSP/Bumped Specular" or tex["_BumpMap"][1] != 1 or tex["_MainTex"][1] != 0:
        raise RuntimeError("shader or texture flags are wrong")
    boxes, stack = [], [mu.obj]
    while stack:
        obj = stack.pop()
        stack += obj.children
        col = getattr(obj, "collider", None)
        if col is not None:
            boxes.append((obj.transform.name, type(col).__name__, tuple(round(x, 4) for x in col.size)))
    kinds = {k for _, k, _ in boxes}
    LOG.info("%d colliders, kinds %s, e.g. %s", len(boxes), kinds, sorted(boxes)[:1] + sorted(boxes)[8:10])
    if kinds != {"MuColliderBox"} or len(boxes) != TANK_SLABS + 3 * len(K.LEG_AZIMUTHS):
        raise RuntimeError("only box colliders are allowed")


# --- .cfg -----------------------------------------------------------------------------------------
def _block(name: str, lines: list[str]) -> list[str]:
    return [name, "{", *(f"\t{line}" if line else "" for line in lines), "}"]


def _switch(module_id: str, label: str, subtypes: list[list[str]], extra: tuple[str, ...] = ()) -> list[str]:
    body = ["name = ModuleB9PartSwitch", f"moduleID = {module_id}", f"switcherDescription = {label}",
            f"switcherDescriptionPlural = {'Finishes' if label == 'Finish' else label + 's'}", "affectDragCubes = false", *extra]
    for sub in subtypes:
        body += _block("SUBTYPE", sub)
    return _block("MODULE", body)


def _engine_nodes() -> dict[str, list[tuple[str, K.Vec3]]]:
    return {p: [(f"eng{p[0]}{chr(97 + i)}", K.to_unity((x, y, K.Z_BULKHEAD))) for i, (x, y) in enumerate(m.nodes)]
            for p, m in K.ENGINE_MOUNTS.items()}


def cfg_text() -> str:
    def num(v: float) -> str:
        return f"{v + 0.0:.4f}" if abs(v) > 5e-5 else "0.0"

    def attach(name: str, p: K.Vec3, y: float, size: int) -> str:
        return f"node_stack_{name} = {num(p[0])}, {num(p[1])}, {num(p[2])}, 0.0, {y:.1f}, 0.0, {size}"

    dry = K.dry_mass("Structural")
    walls = K.dry_mass("LFO") - dry - 0.000125 * K.FUEL_UNITS  # what B9's LFO tank mass leaves uncovered
    nodes = [attach("top", K.to_unity(K.NODE_TOP), 1.0, 4), attach("bottom", K.to_unity(K.NODE_BOTTOM), -1.0, 4)]
    for pattern, points in _engine_nodes().items():
        nodes += [attach(n, p, -1.0, K.ENGINE_MOUNTS[pattern].node_size) for n, p in points]
    first = "defaultSubtypePriority = 1"
    legs = [[f"name = {n}Leg", f"title = {n} Legs", *([first] if n == 4 else []),
             f"addedMass = {(n - 4) * K.MASS_PER_LEG:.2f}", f"addedCost = {(n - 4) * 1500}", f"transform = TankShell_{n}x",
             *(f"transform = Leg_{a:03d}" for a in K.LEG_SETS[n])] for n in (4, 3, 6)]
    fuel = [[f"name = {n}", f"title = {t}", f"tankType = {n}", *([first] if n == "LFO" else []), *extra]
            for n, t, extra in (("LFO", "Liquid Fuel + Oxidizer", [f"addedMass = {walls:.3f}"]),
                                ("LH2O", "LH2 + Oxidizer", []), ("LH2", "Liquid Hydrogen", []),
                                ("LiquidFuel", "Liquid Fuel", [f"addedMass = {walls:.3f}"]),
                                ("MonoPropellant", "Monopropellant", [f"addedMass = {walls:.3f}"]),
                                ("Structural", "Structural (empty)", []))]
    mounts = [[f"name = {p}", f"title = {p} Engine Mount", *([first] if p == K.DEFAULT_ENGINE_MOUNT else []),
               f"transform = MountPlate_{p}", *(f"node = {n}" for n, _ in points), f"stackSymmetry = {sum(math.hypot(*xy) > 0 for xy in K.ENGINE_MOUNTS[p].nodes) - 1 if len(points) > 1 else 0}"]
              for p, points in _engine_nodes().items()]
    finish = [[f"name = {n}", f"title = {t}", *([first] if i == 0 else []), f"primaryColor = {c0}", f"secondaryColor = {c1}",
               *_block("TEXTURE", [f"texture = {URL}/alr50_{slug}_DIFF", f"currentTexture = {DIFF_DEFAULT}",
                                   "baseTransform = ALR50_Model", "shaderProperty = _MainTex"])]
              for i, (n, t, slug, c0, c1) in enumerate(FINISHES)]
    lines = [
        f"name = {PART}", "module = Part", "author = OOPS Aerospace", "", *_block("MODEL", [f"model = {URL}/{PART}"]), "",
        "rescaleFactor = 1", "", *nodes, "", "TechRequired = heavyLanding", "entryCost = 48000", "cost = 14500",
        "category = Ground", "subcategory = 0", "title = ALR-50 'Altair' 5m Reusable Booster Aft Tank & Landing Legs",
        "manufacturer = OOPS Aerospace",
        f"description = A 5 m booster aft tank with its landing legs built in. Four wide blade legs plant "
        f"{K.GROUND_DROP:.1f} m below the engine bay, then fold flat over their own actuator doors for ascent. Leg count, "
        "propellant, engine mount and finish are all switchable. Reuse it until the paint wears off, then switch the paint.",
        "", "attachRules = 1,0,1,1,0", f"mass = {dry:.3f}", "dragModelType = default", "maximum_drag = 0.2",
        "minimum_drag = 0.2", "angularDrag = 2", "crashTolerance = 16", "breakingForce = 1200", "breakingTorque = 1200",
        "maxTemp = 2700", "skinMaxTemp = 2900", "fuelCrossFeed = True", "bulkheadProfiles = size4",
        "tags = alr altair oops land lander landing leg legs gear booster reusable tank fuel lfo mono structural engine mount "
        "cluster 5m size4", "",
        *_block("MODULE", ["name = ModuleAnimateGeneric", f"animationName = {CLIP}", "startEventGUIName = Retract Legs",
                           "endEventGUIName = Deploy Legs", "actionGUIName = Toggle Landing Legs", "defaultActionGroup = Gear",
                           "allowManualControl = true", "allowAnimationWhileShielded = false", "allowDeployLimit = true",
                           "revClampDirection = false", "revClampSpeed = true", "revClampPercent = true"]), "",
        *_switch("legCount", "Leg Count", legs), "",
        *_switch("fuelType", "Propellant", fuel, (f"baseVolume = {K.FUEL_UNITS}",)), "",
        *_block("MODULE", ["name = ModuleCryoTank", "CoolingEnabled = False", *_block("BOILOFFCONFIG", [
            "FuelName = LqdHydrogen", "BoiloffRate = 0.05", "CoolingCost = 0.09"])]), "",
        *_switch("engineMount", "Engine Mount", mounts), "",
        *_switch("finish", "Finish", finish), "", *_block("VABORGANIZER", ["organizerSubcategory = legs"]),
    ]
    return "\n".join(_block("PART", lines)) + "\n"


# --- Offline verification -------------------------------------------------------------------------
def _hermite(keys, t: float) -> float:
    if t <= keys[0].time:
        return keys[0].value
    for a, b in zip(keys, keys[1:]):
        if t <= b.time + 1e-6:
            h = b.time - a.time
            x = (t - a.time) / h
            return ((2 * x**3 - 3 * x * x + 1) * a.value + (x**3 - 2 * x * x + x) * h * a.out_tangent
                    + (3 * x * x - 2 * x**3) * b.value + (x**3 - x * x) * h * b.in_tangent)
    return keys[-1].value


def stage_verify() -> None:
    from tools.mu_parser import mat4_from_trs, mat4_mul, parse_mu_file

    def need(ok: bool, what: str) -> None:
        if not ok:
            raise RuntimeError(f"verify failed: {what}")
        LOG.info("ok  %s", what)

    model = parse_mu_file(MU)
    nodes: dict = {}
    parent: dict[str, str] = {}

    def walk(n, up: str) -> None:
        need_unique = n.name not in nodes
        if not need_unique:
            raise RuntimeError(f"duplicate transform {n.name}")
        nodes[n.name], parent[n.name] = n, up
        for c in n.children:
            walk(c, n.name)

    walk(model.root, "")
    tags = [f"{a:03d}" for a in K.LEG_AZIMUTHS]
    want = {"ALR50_Model": "ALR50_Root", "AftBulkhead": "ALR50_Model",
            **{f"TankShell_{n}x": "ALR50_Model" for n in K.LEG_SETS}, **{f"MountPlate_{p}": "ALR50_Model" for p in K.ENGINE_MOUNTS},
            **{f"Leg_{t}": "ALR50_Model" for t in tags},
            **{f"{b}_{t}": f"Leg_{t}" for b in ("BladeBeam", "ActuatorFrame", "HingePins") for t in tags},
            **{f"{b}_{t}": f"ActuatorFrame_{t}" for b in ("PusherSleeve", "PusherRod") for t in tags},
            **{f"Col_{b}_{t}": f"BladeBeam_{t}" for b in ("Leg", "Foot") for t in tags},
            **{f"Col_Act_{t}": f"ActuatorFrame_{t}" for t in tags},
            **{f"COL_Tank_{i:02d}": "ALR50_Model" for i in range(TANK_SLABS)}}
    need(model.root.name == "ALR50_Root" and {k: parent.get(k) for k in want} == want
         and len(nodes) == len(want) + 1, f"hierarchy: {len(nodes)} transforms, every parent as specified")
    tris = {n: sum(len(s) for s in o.mesh.submeshes) // 3 for n, o in nodes.items() if o.mesh}
    leg = sum(tris[f"{b}_000"] for b in ("BladeBeam", "ActuatorFrame", "PusherSleeve", "PusherRod", "HingePins"))
    base = tris["TankShell_4x"] + tris["AftBulkhead"] + 4 * leg
    active = {p: base + tris[f"MountPlate_{p}"] for p in K.ENGINE_MOUNTS}
    size = MU.stat().st_size / 1048576
    need(max(active.values()) <= 23500 and sum(tris.values()) <= 65000 and size <= 4.5,
         f"budget: 4-leg {active['1x']} (1x) to {active['9x']} (9x) tris, serialized {sum(tris.values())}, {size:.2f} MB")
    shared = sum(len(nodes[n].mesh.verts) // 3 for n in tris) / (3 * sum(tris.values()))
    need(shared < 0.70, f"welded vertices: {shared:.2f} per triangle corner (1.00 = shattered)")
    need(len(model.materials) == 1 and all(n.material_indices == [0] for n in nodes.values() if n.has_renderer),
         "one shared material on every renderer")
    need({Path(t).stem for t in model.textures} == {DIFF_DEFAULT, NRM}, f"textures {model.textures}")
    clips = [(n.name, c) for n in nodes.values() for a in n.animations for c in a.clips]
    need(len(clips) == 1 and clips[0][0] == "ALR50_Model" and clips[0][1].name == CLIP, f"clip {CLIP} on ALR50_Model")
    curves = {(c.path.rsplit("/", 1)[-1], c.prop): c.keys for c in clips[0][1].curves}
    length = max(k[-1].time for k in curves.values())
    times = {round(k.time, 4) for ks in curves.values() for k in ks}
    need(abs(length - 4.0) < 1e-4, f"clip length {length:.3f} s, {len(curves)} curves, {len(times)} distinct key times, "
         f"{sum(len(k) for k in curves.values())} keys")

    def pose(name: str, t: float):
        """World matrix from the file's own curves."""
        n = nodes[name]
        pos, rot = list(n.local_pos), list(n.local_rot)
        for i, ax in enumerate("xyz"):
            pos[i] = _hermite(k, t) if (k := curves.get((name, f"m_LocalPosition.{ax}"))) else pos[i]
        for i, ax in enumerate("xyzw"):
            rot[i] = _hermite(k, t) if (k := curves.get((name, f"m_LocalRotation.{ax}"))) else rot[i]
        length_q = math.sqrt(sum(q * q for q in rot))
        m = mat4_from_trs(tuple(pos), tuple(q / length_q for q in rot), n.local_scale)
        return mat4_mul(pose(parent[name], t), m) if parent[name] else m

    def points(name: str, t: float) -> list[K.Vec3]:
        m, v = pose(name, t), nodes[name].mesh.verts
        return [tuple(m[r][0] * v[i] + m[r][1] * v[i + 1] + m[r][2] * v[i + 2] + m[r][3] for r in range(3))
                for i in range(0, len(v), 3)]

    probes = {"BladeBeam": (K.N_SADDLE, 0.0, K.S_SADDLE), "ActuatorFrame": (K.AXIS_O, 0.0, -2.0),
              "PusherSleeve": (K.AXIS_O, 0.0, -K.SLEEVE_D[1]), "PusherRod": (K.AXIS_O, 0.0, -K.PIN_D_RETRACTED)}
    worst = 0.0
    for step in range(241):
        t = 4.0 * step / 240
        st = u_state(FRAME_0 + t * FPS)
        truth = {"BladeBeam": st.saddle, "ActuatorFrame": K.frame_to_leg(2.0, K.AXIS_O, 0.0, st.alpha),
                 "PusherSleeve": K.frame_to_leg(K.SLEEVE_D[1] + st.sleeve_ext, K.AXIS_O, 0.0, st.alpha), "PusherRod": st.pin}
        for az in (0, 120):
            for body, local in probes.items():
                m, p = pose(f"{body}_{az:03d}", t), K.to_unity(local)
                got = [sum(m[r][c] * p[c] for c in range(3)) + m[r][3] for r in range(3)]
                worst = max(worst, math.dist(got, K.to_unity(K.rotate_azimuth(truth[body], az))))
    need(worst < 0.002, f"clip follows kinematics.py within {worst * 1e3:.2f} mm over 241 samples (Unity axes, legs 000 and 120)")
    down = [p for t in tags for p in points(f"BladeBeam_{t}", 0.0)]
    need(abs(min(p[1] for p in down) - K.Z_SOLE_DEPLOYED) < 1e-3, f"rest pose is deployed: soles at Y {min(p[1] for p in down):.4f}")
    up = [p for b in ("BladeBeam", "ActuatorFrame", "PusherSleeve", "PusherRod") for t in tags for p in points(f"{b}_{t}", 4.0)]
    need(min(p[1] for p in up) >= K.Z_AFT, f"stowed: lowest leg point Y {min(p[1] for p in up):.3f}, aft rim {K.Z_AFT:.3f}")
    flush = max(math.hypot(p[0], p[2]) for t in tags for p in points(f"ActuatorFrame_{t}", 2.2))
    need(flush <= K.R_TANK, f"u = 0.55: bay doors flush at radius {flush:.4f}")
    m = pose("Col_Foot_000", 0.0)
    bottom = m[1][3] - SOLE_BOX_H / 2
    need(abs(bottom - K.Z_SOLE_DEPLOYED) < 1e-3 and abs(m[1][1] - 1.0) < 1e-6,
         f"sole collider: level, bottom {abs(bottom - K.Z_SOLE_DEPLOYED) * 1e3:.3f} mm off the thermal sole")

    text = CFG.read_text(encoding="utf-8")
    need(text.count("{") == text.count("}") and text == cfg_text(), "cfg is balanced and current")
    used = set(re.findall(r"^\s*(?:transform|baseTransform) = (\S+)", text, re.M))
    need(used <= set(nodes) and {n for n in nodes if n.startswith(("TankShell_", "MountPlate_", "Leg_"))} <= used,
         f"{len(used)} cfg transforms match the .mu one to one")
    defined = set(re.findall(r"^\s*node_stack_(\S+) =", text, re.M))
    switched = re.findall(r"^\s*node = (\S+)", text, re.M)
    need(set(switched) | {"top", "bottom"} == defined and len(switched) == len(set(switched)) == 26 and "_" not in "".join(switched), f"{len(defined)} attach nodes, each engine node switched once")
    tex = set(re.findall(r"^\s*texture = (\S+)", text, re.M))
    need(all((STAGE / f"{t.rsplit('/', 1)[1]}.png").is_file() for t in tex) and len(tex) == 4 and (STAGE / f"{NRM}.png").is_file(),
         "4 finish textures and the normal map sit beside the model")
    need("Decoupl" not in text and "WheelSuspension" not in text, "no decoupler, no wheel module")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="ALR50 %(message)s", stream=sys.stdout)
    stage = (sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])[0]
    if stage == "cfg":
        CFG.write_text(cfg_text(), encoding="utf-8")
        LOG.info("wrote %s, %d lines", CFG.name, cfg_text().count("\n"))
    else:
        {"mu": stage_mu, "verify": stage_verify}[stage]()


if __name__ == "__main__":
    main()
