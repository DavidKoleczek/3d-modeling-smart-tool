"""Shape checks: triangle budgets, sub-pixel triangles, smooth curve faceting, and buried faces."""

from collections import defaultdict
import math
from typing import Any

from modeling_3d.capabilities.create_3d_model.check.common import (
    RAY_DIRECTIONS,
    ModelData,
    against,
    count,
    no_size,
    point,
    skipped,
)
from modeling_3d.capabilities.create_3d_model.check.glb import Vector, cross, dot, length, normalized, subtract
from modeling_3d.schemas import CheckResult

# Vertices are one when their positions and normals match to this many decimals, which tells a smooth edge.
WELD_DIGITS = 5
# Faces closer to flat than this meet on a plane, not a curve.
FLAT_RADIANS = 1e-4


def triangles(model: ModelData) -> CheckResult:
    counts = [
        (node.name, sum(len(primitive.triangles) for primitive in node.primitives)) for node in model.scene.meshes
    ]
    total = sum(part_count for _, part_count in counts)
    return CheckResult(
        name="triangles",
        summary=f"{count(total, 'triangle')}, {against(total, model.max_triangles, 'triangle')}.",
        lines=[f"{name}: {part_count}" for name, part_count in counts],
        figures={"triangles": total, "budget": model.max_triangles},
    )


def sub_pixel(model: ModelData) -> CheckResult:
    reason = no_size(model, "smallest")
    if reason is not None:
        return skipped("sub-pixel", reason)
    assert model.screen_size is not None
    smallest = model.screen_size[0]
    per_meter = smallest / model.longest
    total = under = flat = 0
    lines: list[str] = []
    for node in model.scene.meshes:
        part_triangles = small = empty = 0
        for primitive in node.primitives:
            for a, b, c in primitive.triangles:
                area = (
                    length(
                        cross(
                            subtract(primitive.positions[b], primitive.positions[a]),
                            subtract(primitive.positions[c], primitive.positions[a]),
                        )
                    )
                    / 2
                )
                part_triangles += 1
                empty += area == 0
                small += area * per_meter**2 < 1
        if small:
            lines.append(
                f"{node.name}: {small} of {part_triangles}" + (f", {empty} of them with no area" if empty else "")
            )
        total, under, flat = total + part_triangles, under + small, flat + empty
    ratio = f" ({under / total:.0%})" if total else ""
    summary = (
        f"{under} of {count(total, 'triangle')}{ratio} cover less than a pixel at {smallest} pixels on screen, "
        "even face on."
    )
    if flat:
        summary += f" {flat} of them have no area at all."
    return CheckResult(
        name="sub-pixel",
        summary=summary,
        lines=lines,
        figures={"pixels_per_meter": round(per_meter, 1), "under_a_pixel": under, "no_area": flat, "triangles": total},
    )


def round_parts(model: ModelData) -> CheckResult:
    """How far smooth shaded curves stray from true ones, where their faces meet at an angle, at the largest size."""
    reason = no_size(model, "largest")
    if reason is not None:
        return skipped("round-parts", reason)
    assert model.screen_size is not None
    largest = model.screen_size[1]
    per_meter = largest / model.longest
    lines: list[str] = []
    worst = 0.0
    total = 0
    for node in model.scene.meshes:
        edges = 0
        node_worst: tuple[float, float, float, Vector] | None = None
        for primitive in node.primitives:
            for error, sides, radius, where in _curve_edges(
                primitive.positions, primitive.normals, primitive.triangles
            ):
                edges += 1
                pixels = error * per_meter
                if node_worst is None or pixels > node_worst[0]:
                    node_worst = (pixels, sides, radius, where)
        if node_worst is not None:
            pixels, sides, radius, where = node_worst
            lines.append(
                f"{node.name}: up to {pixels:.1f} px off a true curve, where one of about {radius:.3f} m radius would "
                f"have about {sides:.0f} sides, at {point(where)}; over {count(edges, 'smooth edge')}."
            )
            worst = max(worst, pixels)
            total += edges
    summary = (
        f"Smooth shaded curves stray up to {worst:.1f} px from true curves at {largest} pixels on screen."
        if total
        else "No smooth shaded curves: every edge between faces at an angle is hard."
    )
    return CheckResult(
        name="round-parts",
        summary=summary,
        lines=lines,
        figures={"pixels_per_meter": round(per_meter, 1), "worst_pixels": round(worst, 2), "smooth_edges": total},
    )


def buried(found: dict[str, dict[str, Any]]) -> CheckResult:
    hidden = sum(counts["buried"] for counts in found.values())
    total = sum(counts["triangles"] for counts in found.values())
    return CheckResult(
        name="buried-faces",
        summary=f"{hidden} of {count(total, 'triangle')} are reached by no ray from outside the model, cast from "
        f"{RAY_DIRECTIONS} directions. One seen only through a narrow opening, such as deep in a pipe, can count.",
        lines=[
            f"{name}: {counts['buried']} of {counts['triangles']}, such as at "
            + ", ".join(point(coords) for coords in counts["examples"])
            for name, counts in found.items()
            if counts["buried"]
        ],
        figures={"buried": hidden, "triangles": total},
    )


def _curve_edges(
    positions: list[Vector], normals: list[Vector] | None, faces_indices: list[tuple[int, int, int]]
) -> list[tuple[float, float, float, Vector]]:
    """Each smooth edge between faces at an angle: how far its outline strays from a true curve in meters, the sides
    a whole turn of that curve would have, its radius, and where the edge is.

    An edge is smooth when the faces on both sides share its vertices' normals. Where faces of width w meet at an angle
    a, the curve through them has radius w / (2 sin(a / 2)), and its outline strays w / 2 tan(a / 4) from a true one.
    """
    if normals is None:
        return []
    keys = [
        (*(round(value, WELD_DIGITS) for value in position), *(round(value, WELD_DIGITS) for value in normal))
        for position, normal in zip(positions, normals, strict=True)
    ]
    sides: dict[tuple[Any, Any], list[tuple[int, int, int, int]]] = defaultdict(list)
    for index, (a, b, c) in enumerate(faces_indices):
        for first, second, opposite in ((a, b, c), (b, c, a), (c, a, b)):
            ends = (keys[first], keys[second])
            sides[min(ends), max(ends)].append((index, first, second, opposite))
    faces: dict[int, Vector | None] = {}

    def facing(index: int) -> Vector | None:
        if index not in faces:
            a, b, c = faces_indices[index]
            faces[index] = normalized(cross(subtract(positions[b], positions[a]), subtract(positions[c], positions[a])))
        return faces[index]

    found: list[tuple[float, float, float, Vector]] = []
    for shared in sides.values():
        if len(shared) != 2:
            continue
        (one, first, second, opposite), (other, _, _, across) = shared
        first_facing, other_facing = facing(one), facing(other)
        if first_facing is None or other_facing is None:
            continue
        angle = math.acos(max(-1.0, min(1.0, dot(first_facing, other_facing))))
        if angle < FLAT_RADIANS:
            continue
        start, end = positions[first], positions[second]
        along = subtract(end, start)
        span = length(along)
        if span == 0:
            continue
        width = max(length(cross(along, subtract(positions[corner], start))) / span for corner in (opposite, across))
        middle = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2, (start[2] + end[2]) / 2)
        found.append((width / 2 * math.tan(angle / 4), 2 * math.pi / angle, width / (2 * math.sin(angle / 2)), middle))
    return found
