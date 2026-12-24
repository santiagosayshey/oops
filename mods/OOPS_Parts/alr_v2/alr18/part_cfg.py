"""oops-alr-1875.cfg text (family conventions shared with the ALR-12 / ALR-25 configs)."""

import kinematics as k
import materials_pbr as pbr

BASE = "OOPS_Parts/Parts/ALR"
STEM = "alr18_{}_DIFF"


def _node(name, lines, depth):
    pad = "    " * depth
    body = "\n".join(line if line.startswith(" ") else f"{pad}    {line}" for line in lines)
    return f"{pad}{name}\n{pad}{{\n{body}\n{pad}}}"


def _subtype(name, title, summary, detail, extra, colours, default=False):
    lines = [f"name = {name}", f"title = {title}"]
    lines += ["defaultSubtypePriority = 10"] if default else []
    lines += [f"descriptionSummary = {summary}", f"descriptionDetail = {detail}", *extra]
    lines += [f"primaryColor = {colours[0]}", f"secondaryColor = {colours[1]}"]
    return _node("SUBTYPE", lines, 2)


def _switch(module_id, label, subtypes):
    head = ["name = ModuleB9PartSwitch", f"moduleID = {module_id}",
            f"switcherDescription = {label}", "affectDragCubes = false", ""]
    return _node("MODULE", [*head, "\n\n".join(subtypes)], 1)


def _legs(count):
    return [f"transform = Leg_{a:03d}" for a in k.LEG_SETS[count]]


def _finish(name, title, slug, summary, detail, colours, default=False):
    texture = _node("TEXTURE", [
        f"texture = {BASE}/{STEM.format(slug)}", f"currentTexture = {STEM.format('slate_gunmetal')}",
        "baseTransform = ALR18_Model", "shaderProperty = _MainTex"], 3)
    return _subtype(name, title, summary, detail, [texture], colours, default)


def render():
    legs = _switch("legCount", "Leg Count", [
        _subtype("4Leg", "4-Leg Standard", "90-degree quad stance",
                 "Four heavy cantilevers. The one the crew asked for.", _legs(4),
                 ("#9aa4b0", "#555f6b"), True),
        _subtype("3Leg", "3-Leg Tripod", "120-degree tripod stance (-0.065 t)",
                 "Never rocks on uneven ground. Offers fewer second opinions on a slope.",
                 [*_legs(3), "addedMass = -0.065", "addedCost = -410"], ("#7a838e", "#48505a")),
        _subtype("6Leg", "6-Leg Heavy", "60-degree hex stance (+0.136 t)",
                 "Six pads for heavy descent stages and crater walls with opinions.",
                 [*_legs(6), "addedMass = 0.136", "addedCost = 860"], ("#c2cbd6", "#5c6673")),
    ])
    brackets = [f"transform = CompactRimless_Bracket_{a:03d}" for a in k.LEG_AZIMUTHS]
    frame = _switch("frameStyle", "Frame Style", [
        _subtype("SlimFlange", "Slim Flange", "Ribbed circular wrap-collar",
                 "A continuous machined collar with milled pockets and a bolted pad at every bay.",
                 ["transform = Frame_SlimFlange"], ("#8b9097", "#3c4046"), True),
        _subtype("CompactRimless", "Compact Rimless", "Curved bracket at each leg (-0.048 t)",
                 "Skips the ring and bolts one curved bracket per leg straight to the tank.",
                 ["transform = CompactRimless_Spacer", *brackets, "addedMass = -0.048",
                  "addedCost = -220"], ("#6c7580", "#383e46")),
    ])
    finish = _switch("finish", "Finish", [
        _finish("SlateGunmetal", "Slate Gunmetal", "slate_gunmetal",
                "Satin gunmetal with a light grey band", "Matches the LT-series landing struts.",
                ("#6b6d70", "#90939a"), True),
        _finish("RestockWhite", "ReStock White", "restock_white", "Tank-matched ceramic white",
                "Matte white collar, plates and arms over gunmetal joints. Feet stay unpainted.",
                ("#c1c2c1", "#5a5e64")),
        _finish("MatteThermal", "Matte Thermal", "matte_thermal", "Matte charcoal thermal coating",
                "Sintered charcoal shell over satin dark titanium joints.",
                ("#33363c", "#727375")),
        _finish("SatinTitanium", "Satin Titanium", "satin_titanium", "Low-gloss brushed alloy",
                "Brushed bare arms, collar and shanks with dark slate brackets.",
                ("#a0a1a2", "#4c4f54")),
    ])
    assert len(pbr.FINISHES) == 4
    return f"""// OOPS Aerospace - ALR-18 'Phoenix' Articulated Landing Ring (1.875 m)
// Eight shared legs give 3 / 4 / 6 layouts; rigid box and capsule colliders only.

PART
{{
    name = oops-alr-1875
    module = Part
    author = OOPS Aerospace

    MODEL
    {{
        model = {BASE}/oops-alr-1875
    }}
    scale = 1.0
    rescaleFactor = 1.0

    // Stack seam: 36 mm of height, hardware wraps the tank above and leaves the engine bore open
    node_stack_top = 0.0, {k.Z_NODE:.3f}, 0.0, 0.0, 1.0, 0.0, 1
    node_stack_bottom = 0.0, {-k.Z_NODE:.3f}, 0.0, 0.0, -1.0, 0.0, 1
    // attachment rules: stack, srfAttach, allowStack, allowSrfAttach, allowCollision
    attachRules = 1,0,1,1,0

    TechRequired = advLanding
    entryCost = 8200
    cost = 2150
    category = Ground
    subcategory = 0
    title = ALR-18 'Phoenix' Articulated Landing Ring
    manufacturer = OOPS Aerospace
    description = A bolt-on collar of milled cantilever legs for 1.875 m landers, each braced by one oversized bellows shock strut. To retract, the strut unlatches from the collar, tucks into the arm, and the whole leg flips straight up the tank wall with nothing left hanging below the seam. Spawns deployed.

    mass = 0.34
    dragModelType = default
    maximum_drag = 0.2
    minimum_drag = 0.2
    angularDrag = 2
    crashTolerance = 14
    maxTemp = 2000
    breakingForce = 250
    breakingTorque = 250
    bulkheadProfiles = size1p5
    tags = oops alr landing leg ring 1.875 phoenix cantilever lander

    VABORGANIZER
    {{
        organizerSubcategory = legs
    }}

    // Clip time 0 = deployed (rest pose), 0.40 = strut unlatched and tucked, 1 = stowed
    MODULE
    {{
        name = ModuleAnimateGeneric
        animationName = ALR_Deploy
        startEventGUIName = Retract Legs
        endEventGUIName = Deploy Legs
        actionGUIName = Toggle Landing Legs
        defaultActionGroup = Gear
        allowDeployLimit = true
        revClampDirection = false
        revClampSpeed = true
        revClampPercent = true
    }}

{legs}

{frame}

{finish}
}}
"""
