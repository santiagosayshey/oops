"""Staged KSP config for oops-alr-125 (pure Python)."""

from __future__ import annotations

import kinematics as K

URL = "OOPS_Parts/Parts/ALR"
DEFAULT_TEX = "alr12_slate_gunmetal_DIFF"


def _block(name: str, body: list[str]) -> list[str]:
    return [name, "{", *("    " + ln if ln else ln for ln in body), "}"]


def _subtype(name: str, title: str, summary: str, detail: str, colors: tuple[str, str], extra: list[str], default: bool = False) -> list[str]:
    body = [f"name = {name}", f"title = {title}"]
    if default:
        body.append("defaultSubtypePriority = 10")
    body += [f"descriptionSummary = {summary}", f"descriptionDetail = {detail}", *extra,
             f"primaryColor = {colors[0]}", f"secondaryColor = {colors[1]}"]
    return _block("SUBTYPE", body)


def _switch(module_id: str, label: str, subtypes: list[list[str]]) -> list[str]:
    body = ["name = ModuleB9PartSwitch", f"moduleID = {module_id}", f"switcherDescription = {label}", "affectDragCubes = false"]
    for s in subtypes:
        body += ["", *s]
    return _block("MODULE", body)


def _legs(count: int) -> list[str]:
    return [f"transform = Leg_{az:03d}" for az in K.LAYOUTS[count]]


def _finish(name: str, title: str, summary: str, detail: str, colors: tuple[str, str], slug: str, default: bool = False) -> list[str]:
    tex = _block("TEXTURE", [f"texture = {URL}/alr12_{slug}_DIFF", f"currentTexture = {DEFAULT_TEX}", "baseTransform = ALR12_Model",
                             "shaderProperty = _MainTex"])
    return _subtype(name, title, summary, detail, colors, tex, default)


def render() -> str:
    part = [
        "name = oops-alr-125", "module = Part", "author = OOPS Aerospace", "",
        *_block("MODEL", [f"model = {URL}/oops-alr-125"]),
        "scale = 1.0", "rescaleFactor = 1.0", "",
        "// Stack seam: 30 mm of height, hardware wraps the tank above and leaves the engine bore open",
        "node_stack_top = 0.0, 0.015, 0.0, 0.0, 1.0, 0.0, 1", "node_stack_bottom = 0.0, -0.015, 0.0, 0.0, -1.0, 0.0, 1",
        "// attachment rules: stack, srfAttach, allowStack, allowSrfAttach, allowCollision", "attachRules = 1,0,1,1,0", "",
        "TechRequired = landing", "entryCost = 2800", "cost = 520", "category = Ground", "subcategory = 0",
        "title = ALR-12 'Viking' Articulated Landing Ring", "manufacturer = OOPS Aerospace",
        "description = A bolt-on wrap-collar carrying braced shock legs, rubber dust boots and eight-spoke dish feet for 1.25 m landers. "
        "Spawns deployed at 45 degrees; set Deploy Limit to 35 for the steep 30 degree stance when the engine bell needs more room. "
        "Folds straight up the tank wall with nothing left hanging below the seam.", "",
        "mass = 0.16", "dragModelType = default", "maximum_drag = 0.2", "minimum_drag = 0.2", "angularDrag = 2", "crashTolerance = 12",
        "maxTemp = 2000", "breakingForce = 150", "breakingTorque = 150", "bulkheadProfiles = size1",
        "tags = oops alr landing leg ring 1.25 viking tripod", "",
        *_block("VABORGANIZER", ["organizerSubcategory = legs"]), "",
        "// Clip time 0 = deployed 45 deg (rest pose), 0.35 = steep 30 deg, 1 = stowed",
        *_block("MODULE", [
            "name = ModuleAnimateGeneric", "animationName = ALR_Deploy", "startEventGUIName = Retract Legs", "endEventGUIName = Deploy Legs",
            "actionGUIName = Toggle Landing Legs", "defaultActionGroup = Gear", "allowDeployLimit = true", "revClampDirection = false",
            "revClampSpeed = true", "revClampPercent = true"]), "",
        *_switch("legCount", "Leg Count", [
            _subtype("4Leg", "4-Leg Standard", "90-degree quad stance", "The sensible default for crews who enjoy waking up with the hatch still pointing at the sky.",
                     ("#9aa4b0", "#555f6b"), _legs(4), True),
            _subtype("3Leg", "3-Leg Tripod", "120-degree tripod stance (-0.030 t)", "Three legs cannot wobble on uneven ground. Flight Directors still squint until the engine shuts down.",
                     ("#7a838e", "#48505a"), [*_legs(3), "addedMass = -0.030", "addedCost = -90"]),
            _subtype("6Leg", "6-Leg Heavy", "60-degree hex stance (+0.060 t)", "Six points of contact for heavy descent stages, steep crater walls and optimistic pilots.",
                     ("#c2cbd6", "#5c6673"), [*_legs(6), "addedMass = 0.060", "addedCost = 180"])]), "",
        *_switch("frameStyle", "Frame Style", [
            _subtype("SlimFlange", "Slim Flange", "Ribbed circular wrap-collar", "A full machined collar with recessed pockets and a bolted split seam.",
                     ("#8b9097", "#3c4046"), ["transform = Frame_SlimFlange"], True),
            _subtype("CompactRimless", "Compact Rimless", "Separate saddle pads at each leg (-0.020 t)", "Leaves the ring at the VAB and bolts curved pads straight onto the tank seam.",
                     ("#6c7580", "#383e46"), [*(f"transform = CompactRimless_Pad_{az:03d}" for az in K.AZIMUTHS), "addedMass = -0.020", "addedCost = -60"])]), "",
        *_switch("finish", "Finish", [
            _finish("SlateGunmetal", "Slate Gunmetal", "Satin gunmetal with a light grey band", "Matches the LT-series landing struts.", ("#6b6d70", "#90939a"), "slate_gunmetal", True),
            _finish("RestockWhite", "ReStock White", "Tank-matched ceramic white", "Matte white collar, plates and barrels over gunmetal mechanisms. Feet stay unpainted.",
                    ("#c1c2c1", "#5a5e64"), "restock_white"),
            _finish("MatteThermal", "Matte Thermal", "Matte charcoal thermal coating", "Sintered charcoal shell over satin dark titanium mechanisms.", ("#33363c", "#727375"), "matte_thermal"),
            _finish("SatinTitanium", "Satin Titanium", "Low-gloss brushed alloy", "Brushed bare alloy barrels and collar with dark slate brackets.", ("#a0a1a2", "#4c4f54"), "satin_titanium")]),
    ]
    head = ["// OOPS Aerospace - ALR-12 'Viking' Articulated Landing Ring (1.25 m)",
            "// Eight shared legs give 3 / 4 / 6 layouts; rigid box and capsule colliders only.", ""]
    return "\n".join(head + _block("PART", part)) + "\n"
