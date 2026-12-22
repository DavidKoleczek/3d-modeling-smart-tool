"""The folders a workspace's models are organized in: make one, move one with everything in it, and delete one with its
models."""

import contextlib
from pathlib import Path
from typing import NamedTuple

from modeling_3d.capabilities.create_3d_model.models import (
    delete_3d_model,
    follow,
    move,
    name_records,
    refuse_run_here,
    require_free,
    working_run,
)
from modeling_3d.capabilities.create_3d_model.record import (
    folders_above,
    found,
    load_record,
    make_folders,
    make_models_directory,
    models_directory,
    settle_name,
    within,
)
from modeling_3d.schemas import Modeling3dError, ModelRecord

# What file managers leave in a folder they showed, which does not keep an emptied folder from being removed.
LEFT_BY_FILE_MANAGERS = (".ds_store", "thumbs.db", "desktop.ini")


class DeletedFolder(NamedTuple):
    """What deleting a folder removed, and what it left."""

    removed: list[Path]
    left: list[str]


def create_folder(name: str, workspace: Path | None = None) -> str:
    """Make a folder in the models directory, and any above it, and return its name."""
    root = models_directory(workspace)
    new = settle_name(root, name)
    require_free(root, new)
    try:
        make_models_directory(root)
        make_folders(root, [*folders_above(new), new])
    except OSError as error:
        raise Modeling3dError(
            f"Could not make {root / new}: {error}. Check that {root} can be written, or choose another name."
        ) from None
    return new


def move_folder(name: str, new_name: str, workspace: Path | None = None) -> str:
    """Move the folder and everything in it to `new_name`, with the records that name its models, and return its name
    there."""
    root = models_directory(workspace)
    _require_folder(root, name)
    new = settle_name(root, new_name, name)
    if new == name:
        return name
    if within(new, name):
        raise Modeling3dError(
            f"{new!r} is inside {name}, and a folder cannot be moved into itself. Choose a name outside it.",
            "invalid-name",
            name,
        )
    require_free(root, new, name)
    inside = _records(root, name)
    for model, record in inside.items():
        working = working_run(record)
        if working is not None:
            raise Modeling3dError(
                f"Model {model} is being worked on by process {working.pid}, so the folder it is in cannot be moved "
                f"now. Stop it with `modeling-3d cancel-3d-model --name {model}`, or wait for it to end, then move the "
                "folder.",
                "model-busy",
                model,
            )
    move(root, root / name, root / new, f"move folder {name}")
    try:
        for model, record in inside.items():
            name_records(root / model, root / f"{new}{model[len(name) :]}", record)
        follow(root, name, new)
    except OSError as error:
        raise Modeling3dError(
            f"Folder {name} is moved to {new}, in {root / new}, but not every record of its models could be updated: "
            f"{error}. Check that {root} can be written."
        ) from None
    return new


def delete_folder(name: str, workspace: Path | None = None) -> DeletedFolder:
    """Delete every model in the folder as `delete_3d_model` does, then the folder and the folders in it, leaving any
    other file in them, and the folders that hold it."""
    root = models_directory(workspace)
    _require_folder(root, name)
    # Before any model is deleted, so the folder is not left half deleted by a run that cannot be stopped from here.
    for model, record in _records(root, name).items():
        refuse_run_here(model, working_run(record))
    removed = [delete_3d_model(model, workspace) for model in found(root).models if within(model, name)]
    left: list[str] = []
    for folder, _, files in (root / name).walk(top_down=False):
        for file in files:
            if file.lower() in LEFT_BY_FILE_MANAGERS:
                with contextlib.suppress(OSError):
                    (folder / file).unlink()
            else:
                left.append((folder / file).relative_to(root).as_posix())
        with contextlib.suppress(OSError):
            folder.rmdir()
    if not (root / name).exists():
        follow(root, name, None)
        removed.append(root / name)
    elif not left:
        # Something other than a file keeps it, such as a link, or a program that has it open.
        left.append(name)
    return DeletedFolder(removed=removed, left=sorted(left))


def _require_folder(root: Path, name: str) -> None:
    folders = found(root).folders
    # Compared against the names on disk, since Windows and macOS find `Props` when only `props` exists.
    if name not in folders:
        raise Modeling3dError(
            f"There is no folder named {name!r} in {root}. The folders there: {', '.join(folders) or 'none'}. Name one "
            "of them, or pass the --workspace it is in.",
            "no-such-folder",
            name,
        )


def _records(root: Path, folder: str) -> dict[str, ModelRecord]:
    """The record of each model in the folder, by name, but for those that cannot be read, which have no run to stop and
    go wherever the folder does."""
    records: dict[str, ModelRecord] = {}
    for name in found(root).models:
        if within(name, folder):
            with contextlib.suppress(Modeling3dError):
                records[name] = load_record(root / name)
    return records
