"""Check a model's model.glb: what it measures against its budgets and the workflow, for whoever reads it to judge."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
import hashlib
from pathlib import Path
from typing import Any

from modeling_3d.capabilities.create_3d_model.budgets import require_budgets, resolved
from modeling_3d.capabilities.create_3d_model.check import blender_runner, color, detail_checks, rig, shape
from modeling_3d.capabilities.create_3d_model.check.common import (
    CHECKS,
    Measured,
    ModelData,
    count,
    listed,
    no_size,
    point,
    skipped,
)
from modeling_3d.capabilities.create_3d_model.check.detail import read_detail, unwrapped
from modeling_3d.capabilities.create_3d_model.check.glb import read_scene
from modeling_3d.capabilities.create_3d_model.check.palette import read_palette
from modeling_3d.capabilities.create_3d_model.record import (
    GLB,
    REPORT,
    load_record,
    missing_model,
    model_names,
    models_directory,
    name_of,
    read_atomically,
    write_atomically,
)
from modeling_3d.schemas import (
    CHECK_GROUPS,
    CHECK_NAMES,
    NOT_GIVEN,
    CheckName,
    CheckResult,
    ModelCheck,
    Modeling3dError,
    NotGiven,
)


def check_3d_model(
    name: str,
    workspace: Path | None = None,
    checks: list[str] | None = None,
    max_triangles: int | NotGiven | None = NOT_GIVEN,
    max_draw_calls: int | NotGiven | None = NOT_GIVEN,
    screen_size: tuple[int, int] | NotGiven | None = NOT_GIVEN,
) -> ModelCheck:
    """Measure the model's model.glb, write the report into its checks/, and return it."""
    root = models_directory(workspace)
    measured = _measure(name, root, checks, max_triangles, max_draw_calls, screen_size)
    found = blender_runner.run_blender(measured) if measured.blender else {}
    return _report(measured, found)


async def check_model(
    name: str,
    root: Path,
    max_triangles: int | None,
    max_draw_calls: int | None,
    screen_size: tuple[int, int] | None,
) -> ModelCheck:
    """Every check of the model in the models directory `root`, for a run, which can stop it partway and Blender with
    it."""
    measured = await asyncio.to_thread(_measure, name, root, None, max_triangles, max_draw_calls, screen_size)
    found = await blender_runner.run_blender_async(measured) if measured.blender else {}
    return await asyncio.to_thread(_report, measured, found)


def covers(target: Path) -> bool:
    """Whether the model's latest report is of its model.glb as it is now."""
    try:
        report = ModelCheck.model_validate_json(read_atomically(target / REPORT))
        return report.glb_sha256 == hashlib.sha256((target / GLB).read_bytes()).hexdigest()
    except (OSError, ValueError):
        return False


def describe(report: ModelCheck) -> str:
    """The report as text for an agent to read."""
    x, y, z = report.dimensions
    lines = [
        f"The check of {GLB} is kept in {report.directory / REPORT}.",
        (
            f"It is {x:.3f} by {y:.3f} by {z:.3f} m along glTF's x, y, and z, from {point(report.bounds[0])} to "
            f"{point(report.bounds[1])}, with {count(report.triangles, 'triangle')} in "
            f"{count(report.mesh_objects, 'mesh object')} and {count(report.materials, 'material')}."
        ),
        "",
    ]
    for result in report.checks:
        lines.append(f"- {result.name}: {result.summary}")
        lines += [f"  - {line}" for line in result.lines]
        lines += [f"  - {report.directory / path}" for path in result.files]
    return "\n".join(lines)


def _measure(
    name: str,
    root: Path,
    checks: list[str] | None,
    max_triangles: int | NotGiven | None,
    max_draw_calls: int | NotGiven | None,
    screen_size: tuple[int, int] | NotGiven | None,
) -> Measured:
    require_budgets(max_triangles, max_draw_calls, screen_size)
    names = _selected(checks)
    # Compared against the names on disk, since Windows and macOS find `Bear` when only `bear` exists.
    if name not in model_names(root):
        raise missing_model(root, name)
    target = root / name
    record = load_record(target)
    last = record.runs[-1] if record.runs else None
    path = target / GLB
    if not path.is_file():
        raise Modeling3dError(
            f"Model {name} has no {GLB} yet, so there is nothing to check. Build it with its model.py first.",
            "not-built",
            name,
        )
    sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    scene = read_scene(path)
    points = [coords for node in scene.meshes for primitive in node.primitives for coords in primitive.positions]
    low = tuple(min((coords[axis] for coords in points), default=0.0) for axis in range(3))
    high = tuple(max((coords[axis] for coords in points), default=0.0) for axis in range(3))
    references = list(
        dict.fromkeys(
            target / reference
            for run in record.runs
            for reference in run.references
            if Path(reference).suffix.lower() in blender_runner.SHEET_IMAGES and (target / reference).is_file()
        )
    )
    model = ModelData(
        target=target,
        scene=scene,
        max_triangles=resolved(max_triangles, last.max_triangles if last else None),
        max_draw_calls=resolved(max_draw_calls, last.max_draw_calls if last else None),
        screen_size=resolved(screen_size, last.screen_size if last else None),
        low=(low[0], low[1], low[2]),
        high=(high[0], high[1], high[2]),
        references=references[: blender_runner.SHEET_REFERENCES],
    )
    measured = Measured(model=model, sha256=sha256, names=names, results={})
    measures: dict[CheckName, Callable[[ModelData], CheckResult]] = {
        "triangles": shape.triangles,
        "sub-pixel": shape.sub_pixel,
        "round-parts": shape.round_parts,
        "draw-calls": rig.draw_calls,
        "static-parts": rig.static_parts,
        "skeleton": rig.skeleton,
        "markers": rig.markers,
    }
    for check in names:
        if check in measures:
            measured.results[check] = measures[check](model)
    declared = rig.declared(scene)
    if "moving-parts" in names:
        measured.results["moving-parts"] = rig.moving_parts(model, declared)
    measured.motions = [rig.swept(scene, node, motion) for node, motion in declared if not rig.problems(motion)]
    # Blender sweeps and poses the parts that are objects; one a bone moves is skinned into a mesh with others.
    objects = [motion for motion in measured.motions if not motion["bone"]]
    blender: list[CheckName] = []
    if "buried-faces" in names:
        if scene.meshes:
            blender.append("buried-faces")
        else:
            measured.results["buried-faces"] = skipped("buried-faces", "The model has no mesh.")
    if "moving-parts" in names and any(motion["kind"] in rig.SWEPT for motion in objects):
        blender.append("moving-parts")
    if "on-screen" in names:
        reason = no_size(model, "smallest and largest")
        if reason is None:
            blender.append("on-screen")
        else:
            measured.results["on-screen"] = skipped("on-screen", reason)
    if "poses" in names:
        if objects:
            blender.append("poses")
        elif measured.motions:
            measured.results["poses"] = skipped(
                "poses", "Each motion is declared on a bone, which this check does not pose."
            )
        else:
            measured.results["poses"] = skipped("poses", "Nothing declares a motion that is well formed.")
    if set(CHECK_GROUPS["color"] + CHECK_GROUPS["detail"]) & set(names):
        # The detail checks give each role's share of it, and its colors.
        measured.palette = read_palette(scene)
    if set(CHECK_GROUPS["color"]) & set(names):
        found_palette = measured.palette
        if "palette" in names:
            measured.results["palette"] = color.palette(model, found_palette)
        if "face-roles" in names:
            measured.results["face-roles"] = color.face_roles(model, found_palette)
        if "emission" in names:
            measured.results["emission"] = color.emission(model, found_palette)
        if "schemes" in names:
            if found_palette is None:
                measured.results["schemes"] = skipped("schemes", color.NO_PALETTE)
            elif not found_palette.columns:
                measured.results["schemes"] = skipped("schemes", color.unread(found_palette))
            else:
                # Last, since it changes the materials Blender renders with.
                blender.append("schemes")
    if set(CHECK_GROUPS["detail"]) & set(names):
        found_detail = measured.detail = read_detail(scene, path)
        if found_detail is not None and found_detail.header is not None:
            measured.unwraps = [(node, unwrapped(found_detail, node, measured.palette)) for node in scene.meshes]
        if "detail-texture" in names:
            measured.results["detail-texture"] = detail_checks.detail_texture(model, found_detail)
        if "detail-uvs" in names:
            measured.results["detail-uvs"] = detail_checks.detail_uvs(model, measured)
        for check in ("detail-colors", "detail-renders"):
            if check not in names:
                continue
            if found_detail is None:
                measured.results[check] = skipped(check, detail_checks.no_detail(model))
            elif found_detail.header is None:
                measured.results[check] = skipped(check, detail_checks.unread_detail(found_detail))
            else:
                # The renders after the schemes', since each changes the materials Blender renders with.
                blender.append(check)
    measured.blender = blender
    return measured


def _selected(checks: list[str] | None) -> list[CheckName]:
    """The checks named, with each group named as its checks, in the order the report gives them."""
    if checks is None:
        return list(CHECK_NAMES)
    wanted: set[str] = set()
    for check in checks:
        if check in CHECK_GROUPS:
            wanted.update(CHECK_GROUPS[check])
        elif check in CHECK_NAMES:
            wanted.add(check)
        else:
            raise Modeling3dError(
                f"{check!r} is not a check. The checks are {', '.join(CHECK_NAMES)}, and the groups "
                f"{listed(list(CHECK_GROUPS))} run theirs. Leave them out to run every check.",
                "no-such-check",
            )
    return [check for check in CHECK_NAMES if check in wanted]


def _report(measured: Measured, found: dict[str, Any]) -> ModelCheck:
    model = measured.model
    results = measured.results
    error = found.get("error")
    errors: dict[str, str] = found.get("errors", {})
    for check in measured.blender:
        why = error or errors.get(check)
        if why is not None and check != "moving-parts":
            results[check] = skipped(check, why)
    if "buried-faces" in measured.blender and "buried-faces" not in results:
        results["buried-faces"] = shape.buried(found["buried"])
    if "moving-parts" in measured.blender:
        moving = results["moving-parts"]
        why = error or errors.get("moving-parts")
        moving.lines += [f"Not swept: {why}"] if why is not None else rig.sweep_lines(found["sweeps"])
    if "on-screen" in measured.blender and "on-screen" not in results:
        assert model.screen_size is not None
        smallest, largest = model.screen_size
        shown = f", beside {count(len(model.references), 'reference')}" if model.references else ""
        results["on-screen"] = CheckResult(
            name="on-screen",
            summary=f"Rendered at {smallest} and {largest} pixels on screen, each also scaled up with its pixels "
            f"kept{shown}.",
            files=[(CHECKS / name).as_posix() for name in found["on_screen"]],
        )
    if "poses" in measured.blender and "poses" not in results:
        results["poses"] = rig.poses(found["poses"])
    if "schemes" in measured.blender and "schemes" not in results:
        results["schemes"] = color.schemes(model, measured.palette, found["schemes"])
    if "detail-colors" in measured.blender and "detail-colors" not in results:
        results["detail-colors"] = detail_checks.detail_colors(measured.palette, found["detail_colors"])
    if "detail-renders" in measured.blender and "detail-renders" not in results:
        results["detail-renders"] = detail_checks.detail_renders(model, found["detail_renders"])
    scene = model.scene
    report = ModelCheck(
        name=name_of(model.target),
        directory=model.target,
        checked=datetime.now(UTC),
        glb_sha256=measured.sha256,
        max_triangles=model.max_triangles,
        max_draw_calls=model.max_draw_calls,
        screen_size=model.screen_size,
        dimensions=(model.high[0] - model.low[0], model.high[1] - model.low[1], model.high[2] - model.low[2]),
        bounds=(model.low, model.high),
        triangles=sum(len(primitive.triangles) for node in scene.meshes for primitive in node.primitives),
        mesh_objects=len(scene.meshes),
        materials=len({primitive.material for node in scene.meshes for primitive in node.primitives}),
        checks=[results[check] for check in measured.names],
    )
    (model.target / CHECKS).mkdir(exist_ok=True)
    write_atomically(model.target / REPORT, report.model_dump_json(indent=2))
    return report
