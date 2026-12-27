"""Rig checks: draw calls, static parts, declared motions, skeletons, markers, sweeps, and poses."""

from collections import defaultdict
import contextlib
import json
import re
from typing import Any

from modeling_3d.capabilities.create_3d_model.check.common import CHECKS, ModelData, against, count, point, skipped
from modeling_3d.capabilities.create_3d_model.check.glb import (
    IDENTITY,
    Node,
    Scene,
    length,
    normalized,
    rotate,
    translation,
)
from modeling_3d.schemas import CheckResult

MOTION_KINDS = ("slide", "hinge", "spin", "swap", "hide")
# The motions a sweep moves through, and those with a range.
SWEPT = ("slide", "hinge", "spin")
RANGED = ("slide", "hinge")
MOST_INFLUENCES = 4
DEFAULT_BONE = re.compile(r"^Bone(\.\d+)?$")
DEFAULT_EMPTY = re.compile(r"^Empty(\.\d+)?$")


def draw_calls(model: ModelData) -> CheckResult:
    """The draw calls of the model as it is drawn at once: one for each primitive of each mesh object, and for each swap
    group only those of its costliest part, since one of its parts shows at a time."""
    scene = model.scene
    swaps = {
        node.index: motion["group"]
        for node, motion in declared(scene)
        if not problems(motion) and motion["kind"] == "swap"
    }
    lines: list[str] = []
    total = 0
    materials: set[int | None] = set()
    # By swap group, the draw calls of each of its parts.
    groups: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for node in scene.meshes:
        part_calls = len(node.primitives)
        materials.update(primitive.material for primitive in node.primitives)
        names = ", ".join(scene.material_name(primitive.material) for primitive in node.primitives)
        lines.append(f"{node.name}: {part_calls} ({names})")
        member = _swap_member(scene, node, swaps)
        if member is None:
            total += part_calls
        else:
            groups[swaps[member]][member] += part_calls
    for group, members in groups.items():
        costliest = max(members.values())
        total += costliest
        lines.append(f"Swap group {group}: counted as {costliest}, its costliest part, since one part shows at a time.")
    summary = f"{count(total, 'draw call')}, one for each primitive of each mesh object"
    summary += " and only the costliest part of each swap group" if groups else ""
    summary += f", from {count(len(materials), 'material')}; {against(total, model.max_draw_calls, 'draw call')}."
    return CheckResult(
        name="draw-calls",
        summary=summary,
        lines=lines,
        figures={
            "draw_calls": total,
            "materials": len(materials),
            "swap_groups": len(groups),
            "budget": model.max_draw_calls,
        },
    )


def static_parts(model: ModelData) -> CheckResult:
    scene = model.scene
    static = [node for node in scene.meshes if node.skin is None and not _moves(scene, node)]
    moving = sum(1 for node in scene.meshes if _moves(scene, node))
    skinned = sum(1 for node in scene.meshes if node.skin is not None)
    summary = f"{count(len(static), 'mesh object')} with neither a motion nor a skin"
    summary += f": {', '.join(node.name for node in static)}." if static else "."
    return CheckResult(
        name="static-parts",
        summary=summary,
        lines=[f"{node.name}: {sum(len(p.triangles) for p in node.primitives)} triangles" for node in static],
        figures={"static": len(static), "moving": moving, "skinned": skinned},
    )


def moving_parts(model: ModelData, motions: list[tuple[Node, Any]]) -> CheckResult:
    if not motions:
        return skipped("moving-parts", "Nothing declares a motion.")
    lines: list[str] = []
    wrong = 0
    for node, motion in motions:
        issues = problems(motion)
        if issues:
            wrong += 1
            lines.append(f"{node.name}: {'; '.join(issues)}.")
        else:
            lines.append(_motion_line(model.scene, node, motion))
    groups: dict[str, list[str]] = defaultdict(list)
    for node, motion in motions:
        if not problems(motion) and motion["kind"] == "swap":
            groups[motion["group"]].append(node.name)
    lines += [f"Swap group {group}: {', '.join(members)}." for group, members in groups.items()]
    summary = f"{count(len(motions), 'declared motion')}"
    summary += f", {wrong} of them not well formed." if wrong else ", each well formed."
    return CheckResult(
        name="moving-parts", summary=summary, lines=lines, figures={"motions": len(motions), "not_well_formed": wrong}
    )


def skeleton(model: ModelData) -> CheckResult:
    scene = model.scene
    skins = scene.document.get("skins", [])
    if not skins:
        return skipped("skeleton", "No skeleton.")
    nodes = scene.document.get("nodes", [])
    lines: list[str] = []
    bones = 0
    for index, skin in enumerate(skins):
        joints = skin.get("joints", [])
        bones += len(joints)
        names = [nodes[joint].get("name") or f"node {joint}" for joint in joints]
        users = [node for node in scene.meshes if node.skin == index]
        over = unweighted = 0
        for node in users:
            for primitive in node.primitives:
                if primitive.weights is None:
                    unweighted += len(primitive.positions)
                    continue
                over += sum(1 for weights in primitive.weights if sum(1 for w in weights if w > 0) > MOST_INFLUENCES)
                unweighted += sum(1 for weights in primitive.weights if sum(weights) <= 0)
        line = (
            f"{skin.get('name') or f'Skin {index}'}: {count(len(joints), 'bone')} over "
            f"{', '.join(node.name for node in users) or 'no mesh'}; {count(over, 'vertex', 'vertices')} with more "
            f"than {MOST_INFLUENCES} influences; {count(unweighted, 'vertex', 'vertices')} unweighted"
        )
        defaults = [name for name in names if DEFAULT_BONE.match(name)]
        if defaults:
            line += f"; default bone names: {', '.join(defaults)}"
        lines.append(line + ".")
    return CheckResult(
        name="skeleton",
        summary=f"{count(len(skins), 'skeleton')}, with {count(bones, 'bone')}.",
        lines=lines,
        figures={"skeletons": len(skins), "bones": bones},
    )


def markers(model: ModelData) -> CheckResult:
    scene = model.scene
    joints = scene.joints
    found = [
        node
        for node in scene.nodes
        if node.mesh is None and not node.children and not node.other and node.skin is None and node.index not in joints
    ]
    lines = []
    for node in found:
        facing = normalized(rotate(node.world, (0.0, 0.0, 1.0)))
        line = f"{node.name} at {point(translation(node.world))} m"
        line += f", its +Z toward {point(facing)}" if facing is not None else ""
        lines.append(line + (", a default name." if DEFAULT_EMPTY.match(node.name) else "."))
    summary = f"{count(len(found), 'marker')}: {', '.join(node.name for node in found)}." if found else "No markers."
    return CheckResult(name="markers", summary=summary, lines=lines, figures={"markers": len(found)})


def declared(scene: Scene) -> list[tuple[Node, Any]]:
    """Each node that declares a motion, with it as declared: an object, or JSON text of one."""
    found: list[tuple[Node, Any]] = []
    for node in scene.nodes:
        motion = node.extras.get("motion")
        if isinstance(motion, str):
            # Left as the text it is when it is not JSON, so the report can say so.
            with contextlib.suppress(ValueError):
                motion = json.loads(motion)
        if motion is not None:
            found.append((node, motion))
    return found


def problems(motion: Any) -> list[str]:
    """What is wrong with how a motion is declared, if anything."""
    if isinstance(motion, str):
        return [f'its motion is the text {motion!r} rather than an object with a kind, such as {{"kind": "slide"}}']
    if not isinstance(motion, dict):
        return ['its motion is not an object with a kind, such as {"kind": "slide"}']
    kind = motion.get("kind")
    if kind not in MOTION_KINDS:
        return [f"its motion's kind is {kind!r}, not one of {', '.join(MOTION_KINDS)}"]
    issues: list[str] = []
    if kind in SWEPT:
        axis = motion.get("axis")
        if not _numbers(axis, 3) or not any(axis):
            issues.append(f"a {kind} needs an axis of three numbers, not all 0")
    if kind in RANGED:
        span = motion.get("range")
        if not _numbers(span, 2):
            issues.append(f"a {kind} needs a range of two numbers")
        elif span[0] > span[1]:
            issues.append("its range starts higher than it ends")
    if kind == "swap" and not (isinstance(motion.get("group"), str) and motion["group"]):
        issues.append("a swap needs the group it swaps within")
    return issues


def swept(scene: Scene, node: Node, motion: dict[str, Any]) -> dict[str, Any]:
    """A well formed motion as Blender moves through it: in model space, with how far a unit along its axis goes."""
    entry: dict[str, Any] = {"node": node.name, "kind": motion["kind"], "bone": node.index in scene.joints}
    if motion["kind"] in SWEPT:
        parent = scene.node(node.parent).world if node.parent is not None else IDENTITY
        given = (float(motion["axis"][0]), float(motion["axis"][1]), float(motion["axis"][2]))
        axis = rotate(parent, given)
        entry["axis"] = normalized(axis)
        # A slide's range is in its parent's units, which a scale above it stretches.
        entry["unit"] = length(axis) / length(given)
        entry["pivot"] = translation(node.world)
        entry["range"] = [float(value) for value in motion["range"]] if motion["kind"] in RANGED else [0.0, 360.0]
    if motion["kind"] == "swap":
        entry["group"] = motion["group"]
    return entry


def sweep_lines(sweeps: dict[str, dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for name, sweep in sweeps.items():
        if sweep.get("missing"):
            lines.append(f"{name} is not an object Blender imported, so it was not swept.")
            continue
        hits = sweep["hits"]
        if not hits:
            lines.append(f"{name} touches nothing across its range that it does not touch at rest.")
            continue
        touched: dict[str, list[str]] = defaultdict(list)
        for hit in hits:
            for other in hit["touches"]:
                touched[other].append(f"{hit['value']:g}")
        for other, values in touched.items():
            lines.append(f"{name} touches {other} in places it does not at rest, at {', '.join(values)} of its range.")
    return lines


def poses(found: dict[str, dict[str, Any]]) -> CheckResult:
    lines = [f"{name}: {pose['shows']}, left to right." for name, pose in found.items()]
    return CheckResult(
        name="poses",
        summary=f"Rendered {count(len(found), 'motion')} through its poses.",
        lines=lines,
        files=[(CHECKS / pose["file"]).as_posix() for pose in found.values()],
    )


def _numbers(value: Any, expected: int) -> bool:
    return (
        isinstance(value, list)
        and len(value) == expected
        and all(isinstance(each, int | float) and not isinstance(each, bool) for each in value)
    )


def _motion_line(scene: Scene, node: Node, motion: dict[str, Any]) -> str:
    kind = motion["kind"]
    pivot = point(translation(node.world))
    bone = " It is a bone, so it is not swept or posed." if node.index in scene.joints else ""
    if kind == "slide":
        low, high = motion["range"]
        line = f"{node.name} slides from {low:g} to {high:g} m along {point(motion['axis'])} in its parent's space, from its pivot at {pivot}."
    elif kind == "hinge":
        low, high = motion["range"]
        line = f"{node.name} turns from {low:g} to {high:g} degrees about {point(motion['axis'])} in its parent's space, through its pivot at {pivot}."
    elif kind == "spin":
        line = f"{node.name} spins about {point(motion['axis'])} in its parent's space, through its pivot at {pivot}."
    elif kind == "swap":
        line = f"{node.name} swaps with the rest of group {motion['group']}."
    else:
        line = f"{node.name} can be hidden."
    return line + bone


def _swap_member(scene: Scene, node: Node, swaps: dict[int, str]) -> int | None:
    """The part of a swap group the node is, or hangs from; None when it is in none."""
    current: Node | None = node
    while current is not None:
        if current.index in swaps:
            return current.index
        current = scene.node(current.parent) if current.parent is not None else None
    return None


def _moves(scene: Scene, node: Node) -> bool:
    """Whether the node or anything it hangs from declares a motion."""
    current: Node | None = node
    while current is not None:
        if "motion" in current.extras:
            return True
        current = scene.node(current.parent) if current.parent is not None else None
    return False
