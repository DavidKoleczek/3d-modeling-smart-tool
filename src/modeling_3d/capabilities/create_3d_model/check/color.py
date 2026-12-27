"""Color checks: palette swatches, face role UVs, emission palettes, and flat scheme renders."""

from collections import defaultdict
from pathlib import Path
from typing import Any

from modeling_3d.capabilities.create_3d_model.check.common import (
    CHECKS,
    POSE_SIZE,
    ModelData,
    count,
    listed,
    point,
    share,
    skipped,
)
from modeling_3d.capabilities.create_3d_model.check.glb import Scene
from modeling_3d.capabilities.create_3d_model.check.palette import (
    CENTER_TEXELS,
    Palette,
    centered,
    hex_color,
    landed,
    read_emission,
)
from modeling_3d.capabilities.create_3d_model.record import REPORT, read_atomically
from modeling_3d.schemas import CheckResult, ModelCheck

NO_PALETTE = "No triangle is drawn with a base color texture, so there is no palette."
# How a sampler's filters and wrapping read in the report, by their glTF codes.
FILTERS = {
    9728: "taking the nearest pixel",
    9729: "blending the nearest pixels",
    9984: "taking the nearest pixel of the nearest mipmap",
    9985: "blending pixels of the nearest mipmap",
    9986: "taking the nearest pixel of two mipmaps, blended",
    9987: "blending pixels of two mipmaps",
}
UNMIPMAPPED = (9728, 9729)
REPEAT = 10497
WRAPS = {33071: "clamped", 33648: "mirrored", REPEAT: "repeated"}


def unread(found: Palette) -> str:
    return f"Its base color image could not be read as a palette: {found.unreadable}."


def palette(model: ModelData, found: Palette | None) -> CheckResult:
    if found is None:
        return skipped("palette", NO_PALETTE)
    scene = model.scene
    material = scene.material_name(found.materials[0])
    lines = list(found.problems)
    off_palette = _off_palette(scene, found)
    figures: dict[str, Any] = {
        "width": found.width,
        "height": found.height,
        "roles": found.columns,
        "schemes": found.rows,
        "declared": found.declared,
        "other_materials": len(off_palette),
    }
    others = [
        f"Drawn with {scene.material_name(index)} rather than the palette: {', '.join(parts)}."
        for index, parts in off_palette.items()
    ]
    if found.png is None:
        return CheckResult(
            name="palette",
            summary=f"{unread(found)} It is drawn with {material}.",
            lines=lines + others,
            figures=figures,
        )
    swatches = {
        scheme: {role: hex_color(found.swatch(column, row)) for column, role in enumerate(found.roles)}
        for row, scheme in enumerate(found.schemes)
    }
    figures["swatches"] = swatches
    for row, (scheme, colors) in enumerate(swatches.items()):
        lines.append(f"{scheme}: " + ", ".join(f"{role} {color}" for role, color in colors.items()) + ".")
        lines += [
            f"{role} in {scheme} is not one color across its swatch."
            for column, role in enumerate(found.roles)
            if not found.uniform(column, row)
        ]
        alike: dict[str, list[str]] = defaultdict(list)
        for role, color in colors.items():
            alike[color].append(role)
        lines += [
            f"In {scheme}, {listed(roles)} are the same color, {color}."
            for color, roles in alike.items()
            if len(roles) > 1
        ]
    lines += _sampler(scene, found)
    lines += others
    lines += _changed(_last_swatches(model.target), swatches)
    summary = (
        f"{count(found.columns, 'role')} by {count(found.rows, 'scheme')} in a {found.width} by "
        f"{found.height} pixel palette, drawn with {material}."
    )
    if not found.declared:
        summary += " No material declares its roles and schemes, so each is named by its place."
    return CheckResult(name="palette", summary=summary, lines=lines, figures=figures)


def face_roles(model: ModelData, found: Palette | None) -> CheckResult:
    """The role each triangle drawn with the palette takes from the swatch its UVs land in, and those that land in
    none or more than one."""
    if found is None:
        return skipped("face-roles", NO_PALETTE)
    if not found.columns:
        return skipped("face-roles", unread(found))
    triangles: dict[int, int] = defaultdict(int)
    area: dict[int, float] = defaultdict(float)
    parts: dict[int, list[str]] = defaultdict(list)
    rows: dict[int, int] = defaultdict(int)
    problems: list[str] = []
    across = off_center = outside = without = 0
    for node in model.scene.meshes:
        mapped = landed(found, node)
        for (column, row), landed_count in mapped.triangles.items():
            triangles[column] += landed_count
            area[column] += mapped.area[column, row]
            rows[row] += landed_count
            if node.name not in parts[column]:
                parts[column].append(node.name)
        for points, what in (
            (mapped.across, "land across more than one swatch"),
            (mapped.off_center, f"sit more than {CENTER_TEXELS:g} of a pixel off their swatch's center"),
            (mapped.outside, "land outside the palette"),
        ):
            if points:
                problems.append(f"{node.name}: {count(len(points), 'triangle')} {what}, such as at {point(points[0])}.")
        if mapped.without_uvs:
            problems.append(
                f"{node.name}: {count(mapped.without_uvs, 'triangle')} drawn with the palette have no "
                f"TEXCOORD_{found.uv_set} to land on it with."
            )
        across += len(mapped.across)
        off_center += len(mapped.off_center)
        outside += len(mapped.outside)
        without += mapped.without_uvs
    total = sum(triangles.values())
    surface = sum(area.values())
    lines = [
        f"{role}: {count(triangles[column], 'triangle')}, {share(area[column], surface)} of their surface, on "
        f"{', '.join(parts[column])}."
        for column, role in enumerate(found.roles)
        if triangles[column]
    ]
    unused = [role for column, role in enumerate(found.roles) if not triangles[column]]
    if unused:
        lines.append(f"No triangles: {', '.join(unused)}.")
    if len(rows) > 1:
        lines.append(
            "By the row they land in: "
            + ", ".join(f"{found.schemes[row]} {row_count}" for row, row_count in sorted(rows.items()))
            + "."
        )
    lines += problems
    used = sum(1 for role_count in triangles.values() if role_count)
    summary = f"{count(total, 'triangle')} land in a swatch, in {used} of the palette's {count(found.columns, 'role')}"
    if len(rows) == 1:
        summary += f", all in one row, {found.schemes[next(iter(rows))]}"
    summary += "."
    stray = [
        f"{stray_count} {what}"
        for stray_count, what in (
            (across, "land across swatches"),
            (outside, "land outside the palette"),
            (without, "have no UVs"),
            (off_center, "sit off their swatch's center"),
        )
        if stray_count
    ]
    if stray:
        summary += f" Of those drawn with it, {listed(stray)}."
    return CheckResult(
        name="face-roles",
        summary=summary,
        lines=lines,
        figures={
            "triangles": total,
            "roles": {role: triangles[column] for column, role in enumerate(found.roles) if triangles[column]},
            "rows": {found.schemes[row]: row_count for row, row_count in sorted(rows.items())},
            "across_swatches": across,
            "off_center": off_center,
            "outside": outside,
            "without_uvs": without,
        },
    )


def emission(model: ModelData, found: Palette | None) -> CheckResult:
    if found is None:
        return skipped("emission", NO_PALETTE)
    emissive = read_emission(model.scene, found)
    material = model.scene.material_name(found.materials[0])
    figures: dict[str, Any] = {"factor": list(emissive.factor), "strength": emissive.strength}
    if emissive.image is None:
        if any(emissive.factor):
            return CheckResult(
                name="emission",
                summary=f"{material} glows all over, with an emissive factor of {point(emissive.factor)} and no "
                "emission palette.",
                figures=figures,
            )
        return skipped("emission", "No emission palette, so nothing glows.")
    if emissive.png is None:
        return CheckResult(
            name="emission", summary=f"The emission palette could not be read: {emissive.unreadable}.", figures=figures
        )
    figures["same_layout"] = same = (emissive.png.width, emissive.png.height) == (found.width, found.height)
    if not same or not found.columns:
        return CheckResult(
            name="emission",
            summary=f"The emission palette is {emissive.png.width} by {emissive.png.height} pixels and the palette "
            f"{found.width} by {found.height}, so their swatches do not line up.",
            figures=figures,
        )
    lit: dict[str, list[str]] = {}
    for column, role in enumerate(found.roles):
        for row, scheme in enumerate(found.schemes):
            pixel = centered(emissive.png, column, row, found.columns, found.rows)
            if any(pixel[:3]):
                lit.setdefault(role, []).append(f"{hex_color(pixel)} in {scheme}")
    figures["glowing"] = list(lit)
    lines = [f"{role}: {', '.join(colors)}." for role, colors in lit.items()]
    if not lit:
        summary = "Nothing glows: the emission palette is black at every swatch."
    elif not any(emissive.factor):
        summary = f"The emission palette lights {listed(list(lit))}, but the emissive factor is 0, so nothing glows."
    else:
        summary = (
            f"{listed(list(lit))} {'glows' if len(lit) == 1 else 'glow'}, with an emissive factor of "
            f"{point(emissive.factor)} and a strength of {emissive.strength:g}."
        )
    return CheckResult(name="emission", summary=summary, lines=lines, figures=figures)


def schemes(model: ModelData, found: Palette | None, files: list[str]) -> CheckResult:
    assert found is not None
    if model.screen_size is not None:
        sizes = f"at {' and '.join(str(size) for size in sorted(set(model.screen_size)))} pixels on screen, each scaled up with its pixels kept"
    else:
        sizes = f"at {POSE_SIZE} pixels, with no screen size budget to render at"
    return CheckResult(
        name="schemes",
        summary=f"Rendered in each of its {count(found.rows, 'scheme')}, lit flat so each face shows its "
        f"swatch's color as the palette stores it, {sizes}; left to right, {listed(found.schemes)}.",
        files=[(CHECKS / name).as_posix() for name in files],
    )


def _off_palette(scene: Scene, found: Palette) -> dict[int | None, list[str]]:
    """By material, the parts drawn with one that is not the palette's."""
    others: dict[int | None, list[str]] = defaultdict(list)
    for node in scene.meshes:
        for primitive in node.primitives:
            if primitive.material not in found.materials and node.name not in others[primitive.material]:
                others[primitive.material].append(node.name)
    return others


def _sampler(scene: Scene, found: Palette) -> list[str]:
    """How the palette's texture is sampled, and whether its UVs are moved by a transform the check does not apply."""
    texture = scene.document["textures"][found.texture]
    samplers = scene.document.get("samplers", [])
    sampler = samplers[texture["sampler"]] if isinstance(texture.get("sampler"), int) else {}
    unset = "as the viewer chooses"
    across, down = (WRAPS.get(sampler.get(key, REPEAT), "wrapped") for key in ("wrapS", "wrapT"))
    edges = across if across == down else f"{across} across and {down} down"
    line = (
        f"Its texture is magnified {FILTERS.get(sampler.get('magFilter'), unset)} and shrunk "
        f"{FILTERS.get(sampler.get('minFilter'), unset)}, and its edges are {edges}."
    )
    if sampler.get("minFilter") not in UNMIPMAPPED:
        line += " A viewer that makes mipmaps of it averages neighboring swatches together where the model is small."
    lines = [line]
    info = scene.document["materials"][found.materials[0]]["pbrMetallicRoughness"]["baseColorTexture"]
    if "KHR_texture_transform" in info.get("extensions", {}):
        lines.append("Its texture is moved with KHR_texture_transform, which the check does not apply to the UVs.")
    return lines


def _last_swatches(target: Path) -> dict[str, dict[str, str]] | None:
    """Each swatch's color in the model's last report, by scheme and role, when it reported its palette."""
    try:
        report = ModelCheck.model_validate_json(read_atomically(target / REPORT))
    except (OSError, ValueError):
        return None
    found = next((entry for entry in report.checks if entry.name == "palette"), None)
    swatches = found.figures.get("swatches") if found is not None else None
    return swatches if isinstance(swatches, dict) else None


def _changed(last: dict[str, dict[str, str]] | None, swatches: dict[str, dict[str, str]]) -> list[str]:
    """The swatches that changed since the last report, so a change nobody asked for shows."""
    if last is None:
        return []
    lines: list[str] = []
    for scheme, colors in swatches.items():
        if scheme not in last:
            lines.append(f"{scheme} is a new scheme since the last check.")
            continue
        for role, color in colors.items():
            before = last[scheme].get(role)
            if before is None:
                lines.append(f"{role} in {scheme} is new since the last check, {color}.")
            elif before != color:
                lines.append(f"{role} in {scheme} changed from {before} to {color} since the last check.")
        lines += [
            f"{role} in {scheme}, {color}, is gone since the last check."
            for role, color in last[scheme].items()
            if role not in colors
        ]
    lines += [f"{scheme} is gone since the last check." for scheme in last if scheme not in swatches]
    return lines
