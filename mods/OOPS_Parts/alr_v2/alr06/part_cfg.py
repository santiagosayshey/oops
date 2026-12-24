"""oops-alr-0625.cfg text. Pure Python."""

from __future__ import annotations

import kinematics as K

URL = "OOPS_Parts/Parts/ALR"
FINISHES = (  # subtype, texture key, title, summary, detail, primary, secondary
    ("SlateGunmetal", "slate_gunmetal", "Slate Gunmetal", "Satin gunmetal, LT-series match", "The colour of a part that has never once been photographed for the brochure.", "#696a6c", "#8f9092"),
    ("RestockWhite", "restock_white", "ReStock White", "Tank-matched matte ceramic white", "White tubes, sleeves and lug pads over bare gunmetal mechanisms. The feet stay unpainted, because feet.", "#c1c2c1", "#5a5e64"),
    ("MatteThermal", "matte_thermal", "Matte Thermal", "Sintered charcoal thermal coating", "Dead-matte charcoal over dark titanium. Absorbs heat, light and most criticism.", "#333436", "#737270"),
    ("SatinTitanium", "satin_titanium", "Satin Titanium", "Low-gloss brushed alloy", "Brushed bare alloy tubes with dark slate lugs. Fingerprints included at no charge.", "#999a9c", "#4b4c4f"),
)  # fmt: skip
LEGS = (
    (3, "3-Leg Tripod", "120-degree tripod stance", "Three legs always touch the ground. Whether the hatch still points up is a separate department.", 0.0, 0, "#7a838e", "#48505a"),
    (4, "4-Leg Quad", "90-degree quad stance (+0.013 t)", "One extra leg for crews who have met a slope before.", 0.013, 200, "#9aa4b0", "#555f6b"),
    (6, "6-Leg Hex", "60-degree hex stance (+0.040 t)", "Six feet for a very small lander with very large concerns.", 0.040, 550, "#c2cbd6", "#5c6673"),
)  # fmt: skip


def node(name, body, depth):
    pad = "    " * depth
    inner = [ln if ln.startswith("\0") else pad + "    " + ln for ln in body]
    return "\0" + "\n".join([pad + name, pad + "{", *(ln.lstrip("\0") for ln in inner), pad + "}"])


def switcher(module_id, label, subtypes):
    head = ["name = ModuleB9PartSwitch", f"moduleID = {module_id}", f"switcherDescription = {label}", "affectDragCubes = false"]
    return node("MODULE", head + subtypes, 1)


def render():
    legs, fins = [], []
    for n, title, summary, detail, mass, cost, c1, c2 in LEGS:
        body = [f"name = {n}Leg", f"title = {title}"]
        body += ["defaultSubtypePriority = 10"] if n == 3 else []
        body += [f"descriptionSummary = {summary}", f"descriptionDetail = {detail}"]
        body += [f"transform = Leg_{a:03d}" for a in K.LEG_SETS[n]]
        body += [f"addedMass = {mass:.3f}", f"addedCost = {cost}", f"primaryColor = {c1}", f"secondaryColor = {c2}"]
        legs.append(node("SUBTYPE", body, 2))
    for name, key, title, summary, detail, c1, c2 in FINISHES:
        body = [f"name = {name}", f"title = {title}"]
        body += ["defaultSubtypePriority = 10"] if name == "SlateGunmetal" else []
        body += [f"descriptionSummary = {summary}", f"descriptionDetail = {detail}"]
        tex = [f"texture = {URL}/alr06_{key}_DIFF", "currentTexture = alr06_slate_gunmetal_DIFF"]
        body.append(node("TEXTURE", [*tex, "baseTransform = ALR06_Model", "shaderProperty = _MainTex"], 3))
        fins.append(node("SUBTYPE", [*body, f"primaryColor = {c1}", f"secondaryColor = {c2}"], 2))
    h = f"{K.NODE_H:.2f}"
    lines = [
        "name = oops-alr-0625", "module = Part", "author = OOPS Aerospace", "",
        node("MODEL", [f"model = {URL}/oops-alr-0625"], 1),
        "scale = 1.0", "rescaleFactor = 1.0", "",
        "// Rimless: the lugs bolt to the tank above, so the seam is only 20 mm and the engine bore stays open",
        f"node_stack_top = 0.0, {h}, 0.0, 0.0, 1.0, 0.0, 0", f"node_stack_bottom = 0.0, -{h}, 0.0, 0.0, -1.0, 0.0, 0",
        "// attachment rules: stack, srfAttach, allowStack, allowSrfAttach, allowCollision",
        "attachRules = 1,0,1,1,0", "",
        "TechRequired = landing", "entryCost = 3200", "cost = 850", "category = Ground", "subcategory = 0",
        "title = ALR-06 'Surveyor' Articulated Landing Ring", "manufacturer = OOPS Aerospace",
        "description = Featherweight braced legs for 0.625 m probes, bolted straight to the tank edge with no ring in between. Spawns deployed at 46 degrees with room under a Spark, and folds flat up the hull with nothing left hanging below the seam.",
        "", "mass = 0.04", "dragModelType = default", "maximum_drag = 0.2", "minimum_drag = 0.2", "angularDrag = 2",
        "crashTolerance = 12", "maxTemp = 2000", "breakingForce = 100", "breakingTorque = 100", "bulkheadProfiles = size0",
        "tags = oops alr landing leg probe 0.625 surveyor tripod", "",
        node("VABORGANIZER", ["organizerSubcategory = legs"], 1), "",
        "// Clip time 0 = deployed 46 deg (rest pose), 0.30 = wide 60 deg, 1 = stowed",
        node("MODULE", [
            "name = ModuleAnimateGeneric", "animationName = ALR_Deploy", "startEventGUIName = Retract Legs",
            "endEventGUIName = Deploy Legs", "actionGUIName = Toggle Landing Legs", "defaultActionGroup = Gear",
            "allowDeployLimit = true", "revClampDirection = false", "revClampSpeed = true", "revClampPercent = true",
        ], 1), "",
        switcher("LegCount", "Leg Count", legs), "", switcher("Finish", "Finish", fins),
    ]  # fmt: skip
    body = node("PART", lines, 0).lstrip("\0")
    text = "\n".join(ln.rstrip() for ln in body.splitlines())
    return "// OOPS Aerospace - ALR-06 'Surveyor' Articulated Landing Ring (0.625 m)\n\n" + text + "\n"
