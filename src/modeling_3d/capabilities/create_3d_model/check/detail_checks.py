"""Surface detail checks: grayscale texture validation, UV1 density/overlap, shaded color range, and renders."""

from collections import defaultdict
import statistics
from typing import Any

from modeling_3d.capabilities.create_3d_model.check.common import (
    CHECKS,
    POSE_SIZE,
    Measured,
    ModelData,
    count,
    listed,
    no_size,
    point,
    share,
    skipped,
)
from modeling_3d.capabilities.create_3d_model.check.detail import Detail, Painted, overlapping
from modeling_3d.capabilities.create_3d_model.check.palette import Palette, hex_color
from modeling_3d.capabilities.create_3d_model.check.png import Rgba
from modeling_3d.capabilities.create_3d_model.record import DETAIL, GLB
from modeling_3d.schemas import CheckResult

NO_DETAIL = "No material declares a detail texture."
COLOR_TYPES = {0: "grayscale", 2: "RGB", 3: "indexed color", 4: "grayscale with alpha", 6: "RGBA"}
GRAYSCALE, INDEXED = 0, 3
# The chunks that tell a loader how to turn a PNG's values into colors, which would change the amounts a detail holds.
COLOR_SPACE_CHUNKS = ("sRGB", "gAMA", "iCCP", "cHRM", "cICP")
# How much sooner than model.glb a texture can be written by the same build.
STALE_SECONDS = 600
# The two 8 bit values either side of mid gray, which a texture stores neutral as.
MID_GRAY = (127, 128)
# How far past full brightness a channel must be pushed to clip, beyond what mid gray stored in 8 bits brightens it.
CLIP_MARGIN = 1.5 / 255


def no_detail(model: ModelData) -> str:
    if (model.target / DETAIL).is_file():
        return f"{NO_DETAIL} {DETAIL} beside {GLB} is not read without one."
    return NO_DETAIL


def unread_detail(detail: Detail) -> str:
    return f"Its detail texture could not be read: {detail.unreadable}."


def detail_texture(model: ModelData, detail: Detail | None) -> CheckResult:
    if detail is None:
        return skipped("detail-texture", no_detail(model))
    names = [model.scene.material_name(index) for index in detail.materials]
    lines = list(detail.problems)
    figures: dict[str, Any] = {"file": detail.file, "materials": names}
    header = detail.header
    if header is None:
        return CheckResult(
            name="detail-texture",
            summary=f"The detail texture declared on {listed(names)} could not be read: {detail.unreadable}.",
            lines=lines,
            figures=figures,
        )
    kind = COLOR_TYPES.get(header.color_type, f"color type {header.color_type}")
    power_of_two = all(size & (size - 1) == 0 for size in (header.width, header.height))
    chunks = [chunk for chunk in COLOR_SPACE_CHUNKS if chunk in header.chunks]
    figures.update(
        width=header.width,
        height=header.height,
        bit_depth=header.bit_depth,
        color_type=kind,
        power_of_two=power_of_two,
        color_space_chunks=chunks,
    )
    if header.color_type != GRAYSCALE:
        lines.append(f"It is stored as {kind} rather than grayscale, and a renderer reads the detail from one channel.")
    if header.bit_depth > 8:
        lines.append(f"Its {header.bit_depth} bits a channel are more than most engines keep, which load 8.")
    elif header.bit_depth < 8 and header.color_type != INDEXED:
        lines.append(f"Its {header.bit_depth} bits a channel hold only {2**header.bit_depth} shades of gray.")
    if chunks:
        lines.append(
            f"It has {listed(chunks)} {'chunks' if len(chunks) > 1 else 'chunk'}, which can make a loader treat it "
            "as color and change its values, though it holds amounts."
        )
    if not power_of_two:
        lines.append("Its size is not a power of two, which some engines resize or make no mipmaps for.")
    if detail.older > STALE_SECONDS:
        lines.append(
            f"It was written {round(detail.older / 60)} minutes before {GLB}, so it may be left from an earlier build."
        )
    if detail.file != DETAIL:
        lines.append(f"It is named {detail.file} rather than {DETAIL}, the name the app shows.")
    return CheckResult(
        name="detail-texture",
        summary=f"{detail.file}, declared on {listed(names)}, is a {header.width} by {header.height} pixel "
        f"{header.bit_depth} bit {kind} PNG.",
        lines=lines,
        figures=figures,
    )


def detail_uvs(model: ModelData, measured: Measured) -> CheckResult:
    """Where each triangle drawn with a material that declares the detail lands on its texture, and at how many texels
    a meter."""
    detail, palette = measured.detail, measured.palette
    if detail is None:
        return skipped("detail-uvs", no_detail(model))
    if detail.header is None:
        return skipped("detail-uvs", unread_detail(detail))
    width, height = detail.header.width, detail.header.height
    lines: list[str] = []
    problems: list[str] = []
    painted: list[tuple[str, Painted]] = []
    role_area: dict[int | None, float] = defaultdict(float)
    role_painted: dict[int | None, float] = defaultdict(float)
    for node, found in measured.unwraps:
        painted += [(node.name, triangle) for triangle in found.painted]
        for role, area in found.role_area.items():
            role_area[role] += area
            role_painted[role] += found.role_painted[role]
        if found.area:
            line = f"{node.name}: detail on {share(found.painted_area, found.area)} of its surface"
            if found.densities:
                low, high = f"{min(found.densities):.0f}", f"{max(found.densities):.0f}"
                line += f", at {low} texels a meter" if low == high else f", at {low} to {high} texels a meter"
            if found.points:
                line += f"; {count(len(found.points), 'triangle')} at one point, with none"
            lines.append(line + ".")
        if found.undeclared:
            lines.append(
                f"{node.name}: {count(found.undeclared, 'triangle')} drawn with a material that declares no detail."
            )
        for points, what in (
            (found.outside, "land outside the texture"),
            (found.stretched, "are stretched, with more texels a meter one way across them than another"),
        ):
            if points:
                problems.append(f"{node.name}: {count(len(points), 'triangle')} {what}, such as at {point(points[0])}.")
        if found.without_uvs:
            problems.append(
                f"{node.name}: {count(found.without_uvs, 'triangle')} drawn with the detail have no TEXCOORD_1 to "
                "land on it with."
            )
    shared = overlapping(painted, width, height)
    problems += [
        f"{name}: {count(len(points), 'triangle')} share texels with others, so those places show the same marks, "
        f"such as at {point(points[0])}."
        for name, points in shared.items()
    ]
    if palette is not None and palette.columns and len(role_area) > 1:
        lines.append(
            "By role, the share with detail: "
            + ", ".join(
                f"{palette.roles[role] if role is not None else 'no role'} "
                f"{share(role_painted[role], area) if role_painted[role] else 'none'}"
                for role, area in sorted(role_area.items(), key=lambda item: -1 if item[0] is None else item[0])
                if area
            )
            + "."
        )
    densities = [density for _, found in measured.unwraps for density in found.densities]
    points = sum(len(found.points) for _, found in measured.unwraps)
    texels = sum(found.texels for _, found in measured.unwraps)
    middle = statistics.median(densities) if densities else None
    per_pixel = None
    summary = f"{count(len(painted), 'triangle')} land on the {width} by {height} pixel texture"
    if middle is not None:
        summary += f" at {middle:.0f} texels a meter"
        if no_size(model, "largest") is None:
            assert model.screen_size is not None
            smallest, largest = model.screen_size
            per_pixel = middle * model.longest / largest
            summary += f", {per_pixel:.1f} texels a pixel at {largest} pixels on screen"
            lines.append(
                f"At {smallest} pixels on screen, each pixel spans about {middle * model.longest / smallest:.0f} "
                "texels, so marks narrower than that blend into their color there."
            )
    summary += f", covering {share(texels, width * height)} of it."
    if points:
        summary += f" {count(points, 'triangle')} sit at one point and take no detail."
    return CheckResult(
        name="detail-uvs",
        summary=summary,
        lines=lines + problems,
        figures={
            "triangles": len(painted),
            "at_one_point": points,
            "texels_per_meter": round(middle, 1) if middle is not None else None,
            "texels_per_meter_range": [round(min(densities), 1), round(max(densities), 1)] if densities else None,
            "texels_per_pixel": round(per_pixel, 2) if per_pixel is not None else None,
            "coverage": round(texels / (width * height), 3),
            "stretched": sum(len(found.stretched) for _, found in measured.unwraps),
            "overlapping": sum(len(points) for points in shared.values()),
            "outside": sum(len(found.outside) for _, found in measured.unwraps),
            "without_uvs": sum(found.without_uvs for _, found in measured.unwraps),
        },
    )


def detail_colors(palette: Palette | None, found: dict[str, Any]) -> CheckResult:
    """The detail under the faces that take it, as Blender counts each 8 bit value of it, and the colors it shades each
    role to in each scheme."""
    under: list[int] = found["all"]
    total = sum(under)
    if not total:
        return CheckResult(name="detail-colors", summary="No texel lies under a triangle with detail.")
    low, high = _range(under)
    away = total - sum(under[value] for value in MID_GRAY)
    lines: list[str] = []
    figures: dict[str, Any] = {"low": round(low / 255, 3), "high": round(high / 255, 3), "away": round(away / total, 3)}
    roles: dict[str, Any] = {}
    clipping: list[str] = []
    colored = palette is not None and palette.png is not None and palette.columns > 0
    for column, counts in sorted(found["roles"].items(), key=lambda item: int(item[0])):
        texels = sum(counts)
        if not texels:
            continue
        role_low, role_high = _range(counts)
        role = int(column)
        name = palette.roles[role] if palette is not None and 0 <= role < len(palette.roles) else "no role"
        line = (
            f"{name}: from {role_low / 255:.2f} to {role_high / 255:.2f}, "
            f"{share(texels - sum(counts[value] for value in MID_GRAY), texels)} away from mid gray"
        )
        entry: dict[str, Any] = {"low": round(role_low / 255, 3), "high": round(role_high / 255, 3)}
        if colored and palette is not None and 0 <= role < palette.columns:
            schemes: dict[str, Any] = {}
            shades = []
            for row, scheme in enumerate(palette.schemes):
                color = palette.swatch(role, row)
                brightest = max(_linear(channel) for channel in color[:3])
                clipped = sum(
                    val_count for value, val_count in enumerate(counts) if brightest * 2 * value / 255 > 1 + CLIP_MARGIN
                )
                darkest, lightest = hex_color(_shaded(color, role_low)), hex_color(_shaded(color, role_high))
                schemes[scheme] = {"darkest": darkest, "lightest": lightest, "clipped": round(clipped / texels, 3)}
                shade = f"{scheme} {hex_color(color)} from {darkest} to {lightest}"
                if clipped:
                    shade += f", {share(clipped, texels)} of it clipped at full brightness"
                    if name not in clipping:
                        clipping.append(name)
                shades.append(shade)
            entry["schemes"] = schemes
            line += "; " + "; ".join(shades)
        roles[name] = entry
        lines.append(line + ".")
    figures["roles"] = roles
    neutral = [value for value, val_count in enumerate(found["neutral"]) if val_count and value not in MID_GRAY]
    if neutral:
        lines.append(
            "Triangles at one point sit on texels of "
            + ", ".join(f"{value / 255:.2f}" for value in neutral)
            + " rather than mid gray, so they are shaded too."
        )
    summary = (
        f"Under the faces with detail it runs from {low / 255:.2f} to {high / 255:.2f}, with {share(away, total)} of "
        "its texels away from mid gray."
    )
    if clipping:
        summary += f" It clips {listed(clipping)} at full brightness in places."
    if not colored:
        summary += " With no palette to read, it gives no colors."
    return CheckResult(name="detail-colors", summary=summary, lines=lines, figures=figures)


def detail_renders(model: ModelData, files: list[str]) -> CheckResult:
    if model.screen_size is not None:
        sizes = (
            f"at {' and '.join(str(size) for size in sorted(set(model.screen_size)))} pixels on screen, each scaled up "
            f"with its pixels kept, then the detail alone on mid gray at {model.screen_size[1]}"
        )
    else:
        sizes = f"at {POSE_SIZE} pixels, with no screen size budget to render at, then the detail alone on mid gray"
    return CheckResult(
        name="detail-renders",
        summary="Rendered lit flat without its detail and with it, shading the base color as a renderer does, "
        f"{sizes}, and the texture with the edges of its islands drawn on it.",
        files=[(CHECKS / name).as_posix() for name in files],
    )


def _range(counts: list[int]) -> tuple[int, int]:
    """The lowest and highest 8 bit values with a count."""
    values = [value for value, val_count in enumerate(counts) if val_count]
    return values[0], values[-1]


def _linear(channel: int) -> float:
    """An sRGB channel's light, from 0 to 1."""
    value = channel / 255
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _shaded(color: Rgba, detail: int) -> Rgba:
    """The color a renderer draws a fully lit face of, shaded by the detail's 8 bit value, as an sRGB color."""
    shaded = []
    for channel in color[:3]:
        light = min(1.0, _linear(channel) * 2 * detail / 255)
        value = light * 12.92 if light <= 0.0031308 else 1.055 * light ** (1 / 2.4) - 0.055
        shaded.append(round(value * 255))
    return shaded[0], shaded[1], shaded[2], color[3]
