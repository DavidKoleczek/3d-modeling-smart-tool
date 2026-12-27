"""Subprocess bridge for the Blender-backed checks (buried faces, sweeps, renders, and detail sampling)."""

import asyncio
import json
from pathlib import Path
import subprocess
from typing import Any

from modeling_3d.capabilities.create_3d_model.check.common import CHECKS, POSE_SIZE, RAY_DIRECTIONS, Measured
from modeling_3d.capabilities.create_3d_model.check.palette import Palette
from modeling_3d.capabilities.create_3d_model.record import GLB, write_atomically
from modeling_3d.schemas import BPY_REQUIREMENT

HERE = Path(__file__).parent
BLENDER_SCRIPT = HERE / "blender.py"
# What runs the checks that need Blender, given the path of their request. Tests swap it for one that fakes Blender.
BLENDER_COMMAND = ["uv", "run", "--quiet", "--with", BPY_REQUIREMENT, "--script", str(BLENDER_SCRIPT)]
# The first run downloads bpy, which can take minutes.
BLENDER_TIMEOUT_SECONDS = 1800
BLENDER_REQUEST = CHECKS / "blender-request.json"
BLENDER_RESULT = CHECKS / "blender-result.json"
# How much of what Blender printed a failure keeps.
BLENDER_OUTPUT_LINES = 15

SWEEP_STEPS = 9
# The height the renders and references of an on-screen sheet are shown at, and how many references a sheet holds.
SHEET_HEIGHT = 480
SHEET_REFERENCES = 3
RENDER_SAMPLES = 32
# The image types Blender loads, for the references a sheet shows.
SHEET_IMAGES = (".png", ".jpg", ".jpeg", ".webp")


def run_blender(measured: Measured) -> dict[str, Any]:
    command = _blender_request(measured)
    try:
        finished = subprocess.run(command, capture_output=True, timeout=BLENDER_TIMEOUT_SECONDS, check=False)
    except FileNotFoundError:
        return {"error": "uv is not on PATH, and the checks that need Blender run through it."}
    except subprocess.TimeoutExpired:
        return {"error": f"Blender did not finish within {BLENDER_TIMEOUT_SECONDS} seconds."}
    return _blender_result(measured, finished.returncode, finished.stdout + finished.stderr)


async def run_blender_async(measured: Measured) -> dict[str, Any]:
    command = await asyncio.to_thread(_blender_request, measured)
    try:
        process = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
    except FileNotFoundError:
        return {"error": "uv is not on PATH, and the checks that need Blender run through it."}
    try:
        async with asyncio.timeout(BLENDER_TIMEOUT_SECONDS):
            output, _ = await process.communicate()
    except BaseException as error:
        process.kill()
        await process.wait()
        if isinstance(error, TimeoutError):
            return {"error": f"Blender did not finish within {BLENDER_TIMEOUT_SECONDS} seconds."}
        raise
    return await asyncio.to_thread(_blender_result, measured, process.returncode or 0, output)


def _blender_request(measured: Measured) -> list[str]:
    """Write what Blender is asked to check, clearing the renders of the last check, and return the command."""
    model = measured.model
    checks = model.target / CHECKS
    checks.mkdir(exist_ok=True)
    for render in checks.glob("*.png"):
        render.unlink()
    (model.target / BLENDER_RESULT).unlink(missing_ok=True)
    request = {
        "glb": str(model.target / GLB),
        "out": str(checks),
        "result": str(model.target / BLENDER_RESULT),
        "checks": measured.blender,
        "screen_size": model.screen_size,
        "longest": model.longest,
        "references": [str(path) for path in model.references],
        "motions": measured.motions,
        "palette": _palette_request(measured.palette),
        "detail": _detail_request(measured),
        "ray_directions": RAY_DIRECTIONS,
        "sweep_steps": SWEEP_STEPS,
        "sheet_height": SHEET_HEIGHT,
        "pose_size": POSE_SIZE,
        "samples": RENDER_SAMPLES,
    }
    write_atomically(model.target / BLENDER_REQUEST, json.dumps(request, indent=2))
    return [*BLENDER_COMMAND, str(model.target / BLENDER_REQUEST)]


def _palette_request(palette: Palette | None) -> dict[str, Any] | None:
    """What Blender needs to render each scheme: the palette's size, which finds it among the images, and its rows."""
    if palette is None or not palette.columns:
        return None
    return {"size": [palette.width, palette.height], "rows": palette.rows, "schemes": palette.schemes}


def _detail_request(measured: Measured) -> dict[str, Any] | None:
    """What Blender needs to read the detail under each role and render with it: the texture, the materials that
    declare it, and where each triangle lands on it, in pixels from its top left."""
    detail = measured.detail
    if detail is None or detail.header is None:
        return None
    painted = [triangle for _, found in measured.unwraps for triangle in found.painted]
    points = dict.fromkeys((round(x, 2), round(y, 2)) for _, found in measured.unwraps for x, y in found.points)
    return {
        "path": str(measured.model.target / detail.file),
        "size": [detail.header.width, detail.header.height],
        "materials": [measured.model.scene.material_name(index) for index in detail.materials],
        "triangles": [[value for corner in triangle.corners for value in corner] for triangle in painted],
        "roles": [-1 if triangle.role is None else triangle.role for triangle in painted],
        "points": [list(coords) for coords in points],
    }


def _blender_result(measured: Measured, code: int, output: bytes) -> dict[str, Any]:
    path = measured.model.target / BLENDER_RESULT
    if code == 0 and path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    tail = "\n".join(output.decode("utf-8", errors="replace").strip().splitlines()[-BLENDER_OUTPUT_LINES:])
    return {"error": f"Blender failed with exit code {code}: {tail}"}
