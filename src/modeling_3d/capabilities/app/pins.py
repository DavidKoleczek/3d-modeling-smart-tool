"""What the person pins and uses in the app in a models directory, kept beside its models so each directory has its
own."""

from collections.abc import Iterator
from pathlib import Path
import re
import shutil
from typing import Any
import uuid

from pydantic import ValidationError

from modeling_3d.capabilities.app.settings import write_atomically
from modeling_3d.schemas import (
    APP_STATE_FOLDER,
    AppPins,
    AppState,
    FolderReference,
    Modeling3dError,
    ModelSummary,
    ReferenceEntry,
    ReferenceFolderPage,
)

# What the person pinned, picked, and used in the app in a models directory, in its `APP_STATE_FOLDER`.
APP_STATE = "app.json"
# Where versions before 0.4.0 kept `APP_STATE`, beside the models. It is read until the state is next written, which
# moves it.
EARLIER_APP_STATE = ".app.json"
# Where, in `APP_STATE_FOLDER`, a file or folder the person dropped or pasted is kept once they pin it, since it has no
# path of its own.
KEPT = "pins"
# What the app offers as used before, at most.
USED = 50
# The files a pinned folder lists at a time, so a folder of thousands still shows at once and the rest on asking.
FOLDER_ENTRIES = 500
# The folders a pinned folder's listing goes into at a time, so one as large as a whole drive still answers soon.
FOLDER_VISITS = 1000
# The folders a pinned folder's listing leaves out beside hidden ones, as a folder reference does once copied in.
SKIPPED_FOLDERS = ("node_modules", "__pycache__")


def app_state_path(directory: Path) -> Path:
    """Where what the person pinned, picked, and used in the app in the models `directory` is kept."""
    return directory / APP_STATE_FOLDER / APP_STATE


def read_app_state(directory: Path) -> AppState | None:
    """What the person pinned, picked, and used in the app in the models `directory`; None when nothing was kept
    there, or it cannot be read."""
    for path in (app_state_path(directory), directory / EARLIER_APP_STATE):
        if path.is_file():
            try:
                return AppState.model_validate_json(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
    return None


def write_app_state(directory: Path, state: AppState) -> None:
    """Keep `state` for the models `directory`, replacing what was there, and remove where an earlier version kept
    it."""
    write_atomically(app_state_path(directory), state.model_dump_json(indent=2))
    (directory / EARLIER_APP_STATE).unlink(missing_ok=True)


def check_pins(pins: dict[str, Any]) -> AppPins:
    """`pins` as the app keeps them, or the first reason they cannot be."""
    try:
        return AppPins.model_validate(pins)
    except ValidationError as error:
        problem = error.errors()[0]
        field = ".".join(str(part) for part in problem["loc"]) or "pins"
        raise Modeling3dError(
            f"The app pin {field} is not valid: {problem['msg']}. Send what `read_app_library` returns, changed only "
            "where the person pinned or unpinned something.",
            "bad-pins",
        ) from None


def keep(source: Path, directory: Path) -> Path:
    """Copy a file or folder the person sent into a folder of its own in the models `directory`, to pin; return
    where."""
    target = directory / APP_STATE_FOLDER / KEPT / uuid.uuid4().hex / source.name
    try:
        target.parent.mkdir(parents=True)
        if source.is_dir():
            shutil.copytree(source, target)
        else:
            shutil.copy2(source, target)
    except OSError as error:
        raise Modeling3dError(
            f"Could not keep {source.name} to pin it: {error}. Check that {target.parents[1]} can be written."
        ) from None
    return target


def entry(path: Path) -> ReferenceEntry | None:
    """`path` as the app offers it to work from, or None when it is no longer a file or a folder."""
    if path.is_dir():
        return ReferenceEntry(name=path.name, path=path, kind="folder")
    if path.is_file():
        return ReferenceEntry(name=path.name, path=path, kind="file")
    return None


def used_here(chosen: list[Path], models: list[ModelSummary]) -> list[ReferenceEntry]:
    """What was chosen to work from in a directory, then what its models were given, newest first, each once, at most
    `USED`, of what is still there."""
    given = [
        model.directory / reference.rstrip("/") for model in models for reference in reversed(model.references)
    ]
    entries: list[ReferenceEntry] = []
    copies: set[tuple[str, int]] = set()
    for path in dict.fromkeys([*chosen, *given]):
        found = entry(path)
        if found is None:
            continue
        # A file given to several models is copied into each, so it is offered once, by its name and size.
        if found.kind == "file":
            copy = (found.name.lower(), path.stat().st_size)
            if copy in copies:
                continue
            copies.add(copy)
        entries.append(found)
        if len(entries) == USED:
            break
    return entries


def remember(used: list[Path], chosen: list[Path]) -> list[Path]:
    """What was used, with `chosen` first, each once, at most `USED`."""
    return list(dict.fromkeys([*chosen, *used]))[:USED]


def list_folder(folder: Path, after: str | None = None) -> ReferenceFolderPage:
    """A page of the files in a pinned folder and in the folders in it: those in a folder by name, then each folder in
    it the same way. What is hidden and tool caches are left out, and so are links to folders, which could lead back up.

    A page ends at `FOLDER_ENTRIES` files or once it has gone into `FOLDER_VISITS` folders. Pass the `after` it returns
    for the next.
    """
    entries: list[FolderReference] = []
    visits = 0
    reached = after
    try:
        for at, path in _walk(folder, (), _place(after)):
            if len(entries) >= FOLDER_ENTRIES or visits >= FOLDER_VISITS:
                return ReferenceFolderPage(entries=entries, after=reached)
            reached = at
            if path is None:
                visits += 1
            else:
                inside = at.rpartition("/")[0]
                entries.append(FolderReference(name=path.name, path=path, kind="file", folder=inside))
    except OSError as error:
        raise Modeling3dError(
            f"Could not read the pinned folder {folder}: {error}. If it moved, unpin it and pin it from where it is now.",
            "missing-reference",
        ) from None
    return ReferenceFolderPage(entries=entries, after=None)


def clear_unpinned(directory: Path, pins: AppPins) -> None:
    """Clear what was kept in the models `directory` for pins no longer among `pins`."""
    kept = directory / APP_STATE_FOLDER / KEPT
    if not kept.is_dir():
        return
    pinned = [reference.path for reference in pins.references]
    for folder in kept.iterdir():
        if not any(path.is_relative_to(folder) for path in pinned):
            shutil.rmtree(folder, ignore_errors=True)


def moved(old: Path, new: Path | None, directory: Path) -> None:
    """Point what the person pinned, used, and closed in the models `directory` at the same place under `new` wherever
    it was at or under `old`, or forget it when `new` is None.

    For a model or a folder of them moved or deleted, whose directory is `old`. A file that cannot be read is left as it
    is, since the app reads it as empty.
    """
    before = read_app_state(directory)
    if before is None:
        return
    references = [
        reference.model_copy(update={"path": path})
        for reference in before.pins.references
        if (path := _relocated(reference.path, old, new)) is not None
    ]
    folders = [
        folder.model_copy(update={"path": path})
        for folder in before.pins.folders
        if (path := _relocated(folder.path, old, new)) is not None
    ]
    used = [path for path in (_relocated(path, old, new) for path in before.used) if path is not None]
    last_folder = None if before.last_folder is None else _relocated(before.last_folder, old, new)
    closed = [_relocated(directory / name, old, new) for name in before.closed_folders]
    after = before.model_copy(
        update={
            "pins": before.pins.model_copy(update={"references": references, "folders": folders}),
            "used": list(dict.fromkeys(used)),
            "last_folder": last_folder,
            "closed_folders": [path.relative_to(directory).as_posix() for path in closed if path is not None],
        }
    )
    if after == before:
        return
    try:
        write_app_state(directory, after)
    except OSError as error:
        raise Modeling3dError(
            f"Could not update {app_state_path(directory)} for the model that was in {old}: {error}. Check that the "
            "folder can be written."
        ) from None


def _relocated(path: Path, old: Path, new: Path | None) -> Path | None:
    """Where `path` is once `old` has moved to `new`: itself when it is not under `old`, and None when `new` is None."""
    if not path.is_relative_to(old):
        return path
    return None if new is None else new / path.relative_to(old)


# A name in the order a file manager lists it, whatever its case and with `2` before `10`: its runs of digits as numbers
# between the text around them, so the same place in two names holds the same kind of piece.
type _Order = tuple[tuple[int, str], ...]
# Where something is in a pinned folder's listing: for each folder down to it and then itself, whether it is a folder,
# which comes after the files beside it, its name's order, and its name, to tell apart names that order the same.
type _Place = tuple[tuple[bool, _Order, str], ...]


def _order(name: str) -> _Order:
    pieces = re.split(r"(\d+)", name.casefold())
    return tuple((int(piece), "") if index % 2 else (0, piece) for index, piece in enumerate(pieces))


def _place(at: str | None) -> _Place:
    """Where `at`, as `_walk` gives it, is in the listing; before everything for None."""
    if not at:
        return ()
    names = at.removesuffix("/").split("/")
    return tuple((index < len(names) - 1 or at.endswith("/"), _order(name), name) for index, name in enumerate(names))


def _walk(directory: Path, place: _Place, start: _Place) -> Iterator[tuple[str, Path | None]]:
    """What is in `directory` past `start`, in listing order: each file with its path, and each folder, with none,
    before what is in it. Each comes with where the listing is once it is listed: its path from the pinned folder with
    forward slashes, which ends in one for a folder."""
    try:
        files, folders = _scan(directory)
    except OSError:
        # A folder inside the pinned one that cannot be read is left out, as a file manager does.
        if not place:
            raise
        return
    inside = [name for _, _, name in place]
    for name in files:
        if (*place, (False, _order(name), name)) > start:
            yield "/".join([*inside, name]), directory / name
    for name in folders:
        here = (*place, (True, _order(name), name))
        if here > start:
            yield "/".join([*inside, name, ""]), None
        # A page that ended inside this folder goes on from there.
        if here > start or start[: len(here)] == here:
            yield from _walk(directory / name, here, start)


def _scan(directory: Path) -> tuple[list[str], list[str]]:
    """The names of the files and of the folders in `directory`, each in order."""
    files: list[str] = []
    folders: list[str] = []
    for child in directory.iterdir():
        if child.name.startswith("."):
            continue
        if child.is_file():
            files.append(child.name)
        elif child.is_dir() and child.name not in SKIPPED_FOLDERS and not (child.is_symlink() or child.is_junction()):
            folders.append(child.name)
    return sorted(files, key=_ordered), sorted(folders, key=_ordered)


def _ordered(name: str) -> tuple[_Order, str]:
    return _order(name), name
