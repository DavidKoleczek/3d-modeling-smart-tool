"""MCP resource readers for model files and reference library images, enforcing strict allowlists."""

import base64
from pathlib import Path, PurePosixPath
import re
from urllib.parse import unquote

from mcp.types import BlobResourceContents, ReadResourceResult

from modeling_3d.capabilities.app.tools.common import MODEL_FILE_PREFIX, REFERENCE_FILE_PREFIX
from modeling_3d.capabilities.app.uploads import PREVIEW_BYTES, PREVIEW_TYPES
from modeling_3d.schemas import MODELS_FOLDER, AppState, Modeling3dError, ModelSummary

# What the view reads of a model: its GLB, its renders, and its reference images. The rest, such as model.py and its
# sessions, stays put.
MODEL_FILE_TYPES = {
    ".glb": "model/gltf-binary",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
# And its latest check: the report, and the renders beside it.
CHECK_FILE = re.compile(r"checks/(report\.json|[A-Za-z0-9._-]+\.png)")


def is_image(path: str) -> bool:
    return MODEL_FILE_TYPES.get(PurePosixPath(path).suffix.lower(), "").startswith("image/")


def read_model_file(uri: str, summary: ModelSummary) -> ReadResourceResult:
    _, _, path = (unquote(part) for part in uri.removeprefix(MODEL_FILE_PREFIX).partition("/"))
    # Only what the model's summary lists, and what is in the folders it was given, so no other path in the
    # directory can be read through this.
    listed = [*summary.files, *summary.references]
    readable = [file for file in listed if PurePosixPath(file).suffix.lower() in MODEL_FILE_TYPES]
    checked = CHECK_FILE.fullmatch(path) is not None and (summary.directory / path).is_file()
    if path not in readable and not _in_reference_folder(summary, path) and not checked:
        raise Modeling3dError(
            f"{path!r} is not a file the app reads from model {summary.name}. It has: "
            f"{', '.join(readable) or 'none yet'}."
        )
    data = base64.b64encode((summary.directory / path).read_bytes()).decode("ascii")
    mime_type = MODEL_FILE_TYPES.get(PurePosixPath(path).suffix.lower(), "application/json")
    return ReadResourceResult(contents=[BlobResourceContents(uri=uri, mime_type=mime_type, blob=data)])


def read_reference_file(uri: str, workspace: Path, state: AppState) -> ReadResourceResult:
    path = Path(unquote(uri.removeprefix(REFERENCE_FILE_PREFIX)))
    kind = PREVIEW_TYPES.get(path.suffix.lower())
    if kind is None or not _in_library(path, workspace / MODELS_FOLDER, state):
        raise Modeling3dError(
            f"{path} is not an image the app offers to work from. Pin it, pin the folder it is in, or choose it."
        )
    try:
        if path.stat().st_size > PREVIEW_BYTES:
            raise Modeling3dError(f"{path} is too large to preview; it can still be worked from.")
        data = base64.b64encode(path.read_bytes()).decode("ascii")
    except OSError as error:
        raise Modeling3dError(
            f"Could not read {path}: {error}. If it moved, add it again from where it is now.", "missing-reference"
        ) from None
    return ReadResourceResult(contents=[BlobResourceContents(uri=uri, mime_type=kind, blob=data)])


def _in_library(path: Path, models: Path, state: AppState) -> bool:
    """Whether the app's library in `models` offers `path`: pinned, in a pinned folder showing files, used, or in a
    model's references/."""
    # The rest compares paths as they are written, so one that climbs out of a folder would pass for one in it.
    if ".." in path.parts:
        return False
    if any(reference.path == path for reference in state.pins.references):
        return True
    if any(folder.shows == "files" and path.is_relative_to(folder.path) for folder in state.pins.folders):
        return True
    if path in state.used:
        return True
    # A model may be in folders there, so its references/ is at any depth.
    return path.is_relative_to(models) and "references" in path.relative_to(models).parts[1:-1]


def _in_reference_folder(summary: ModelSummary, path: str) -> bool:
    """Whether `path` is a file the view reads inside one of the folders the model was given, which it lists alone."""
    if PurePosixPath(path).suffix.lower() not in MODEL_FILE_TYPES:
        return False
    target = (summary.directory / path).resolve()
    return target.is_file() and any(
        target.is_relative_to((summary.directory / folder).resolve())
        for folder in summary.references
        if folder.endswith("/")
    )
