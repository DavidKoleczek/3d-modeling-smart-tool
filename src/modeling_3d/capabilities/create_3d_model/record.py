"""A models directory on disk: each model's records and files, and whether the process running it is alive."""

import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
from typing import NamedTuple

from pydantic import ValidationError

from modeling_3d.capabilities.create_3d_model.references import SKIPPED_FOLDERS
from modeling_3d.schemas import (
    APP_STATE_FOLDER,
    MODELS_FOLDER,
    ModelEvent,
    Modeling3dError,
    ModelRecord,
    ModelRunRecord,
    ModelRuns,
)

# region: A models directory
# What the tool names a model or a folder of models. The name of one in a folder is its path in the models directory,
# with forward slashes, so each part of it is one of these.
NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
# Written into a models directory the tool makes. Its patterns start with / so they reach only that directory, and
# being the deepest .gitignore, it decides over the project's own for the files in it.
GITIGNORE = Path(__file__).parent / "models.gitignore"
IGNORES = ".gitignore"
# The lines of a models directory's .gitignore that are for whatever is at its top, rather than for something by name.
TOP_LINE = re.compile(r"!?/\*")
# The project's guidance for every model in a directory, beside them. Neither agent provider loads it by itself, since
# each looks for its instructions only from the project's root to its working directory, the project's root.
GUIDANCE = "AGENTS.md"
# Which model was viewed last, kept beside the models. A model's name starts with a letter or digit, so this can never
# be a model's directory.
STATE = ".state.json"
# endregion

# region: A model's directory
RECORD = "model.json"
RUNS = "runs.json"
GLB = "model.glb"
REQUIRED_FILES = ("model.py", GLB)
# The model's surface detail, which its material declares, since glTF has no place for it.
DETAIL = "model-detail.png"
# The model's latest check, with its renders beside it.
REPORT = Path("checks") / "report.json"
# Each run's events, and where a detached run's process writes once its agent runs, in the run's directory.
EVENTS = "events.jsonl"
PROCESS_LOG = "process.log"
# endregion

# Windows refuses to replace a file another process has open, such as a UX reading runs.json, and to open one being
# replaced; both are brief.
REPLACE_ATTEMPTS = 20
REPLACE_WAIT_SECONDS = 0.05


def resolve_workspace(workspace: Path | None) -> Path:
    """The workspace as an absolute path, the working directory when None, refusing one that is not a folder.

    A models directory given in its place stands for its workspace, the folder that holds it.
    """
    resolved = (workspace or Path.cwd()).resolve()
    if resolved.name == MODELS_FOLDER:
        resolved = resolved.parent
    if not resolved.is_dir():
        raise Modeling3dError(
            f"{resolved} is not a folder, so it cannot be the workspace. Pass the project's top-level "
            "directory as --workspace.",
            "no-such-workspace",
        )
    return resolved


def models_directory(workspace: Path | None) -> Path:
    """Where the models of `workspace`, the working directory when None, are kept: its `.modeling-3d`."""
    return resolve_workspace(workspace) / MODELS_FOLDER


def load_record(target: Path) -> ModelRecord:
    path = target / RECORD
    if not path.is_file():
        raise Modeling3dError(
            f"{target} is not a model made by modeling-3d: it has no {RECORD}. Choose another name, or another "
            "--workspace."
        )
    try:
        record = ModelRecord.model_validate_json(read_atomically(path))
    except ValidationError as error:
        raise Modeling3dError(
            f"{path} is not a modeling-3d model record: {error.errors()[0]['msg']}. Fix or remove it."
        ) from None
    runs = target / RUNS
    if not runs.is_file():
        # A model whose runs were never kept here, as one cloned from where it was made, has none.
        record.runs = []
        return record
    try:
        record.runs = ModelRuns.model_validate_json(read_atomically(runs)).runs
    except ValidationError as error:
        raise Modeling3dError(
            f"{runs} is not a modeling-3d run record: {error.errors()[0]['msg']}. Fix it, or remove it to forget the "
            "model's runs and sessions."
        ) from None
    return record


def write_record(target: Path, record: ModelRecord) -> None:
    # The runs first, so a model found by its model.json has them.
    write_runs(target, record.runs)
    write_atomically(target / RECORD, record.model_dump_json(indent=2))


def write_runs(target: Path, runs: list[ModelRunRecord]) -> None:
    write_atomically(target / RUNS, ModelRuns(runs=runs).model_dump_json(indent=2))


def make_models_directory(root: Path) -> None:
    """Make the models directory, with a .gitignore of its own while it holds no models yet.

    Holding only hidden files and what the app remembers there, it is new to the tool. One holding anything else, such
    as a hidden folder like .git, is left as it is, since its project has already set up what it commits.
    """
    root.mkdir(parents=True, exist_ok=True)
    target = root / IGNORES
    if target.exists() or any(_set_up(entry) for entry in root.iterdir()):
        return
    shutil.copyfile(GITIGNORE, target)


def _set_up(entry: Path) -> bool:
    """Whether `entry` in a models directory shows its project has already set up what it commits."""
    if entry.name == APP_STATE_FOLDER:
        return False
    return entry.is_dir() or not entry.name.startswith(".")


def make_folders(root: Path, names: list[str]) -> None:
    """Make the folders by these names in the models directory, those above others first, unless they are there.

    Git never looks in a folder that is ignored, so each takes a line in the models directory's .gitignore that lets it
    in, and after it the lines for whatever is at the top, for whatever is in the folder. A model in it is then opted in
    with a line of its own, as one at the top is.
    """
    for name in names:
        (root / name).mkdir(exist_ok=True)
    try:
        lines = read_atomically(root / IGNORES).splitlines()
    except FileNotFoundError:
        return
    top = [line for line in lines if TOP_LINE.match(line)]
    missing = [name for name in names if f"!/{name}/" not in lines]
    for name in missing:
        own = (index for index, line in enumerate(lines) if line.removeprefix("!").startswith(f"/{name}/"))
        # Ahead of the lines for what is in it, which these would undo, since the last line to match decides.
        at = next(own, len(lines))
        lines[at:at] = [f"!/{name}/", *(line.replace("/*", f"/{name}/*", 1) for line in top)]
    if missing:
        write_atomically(root / IGNORES, "\n".join(lines) + "\n")


def folders_above(name: str) -> list[str]:
    """The folders a model or a folder by this name is in, the topmost first."""
    parts = name.split("/")
    return ["/".join(parts[:end]) for end in range(1, len(parts))]


def last_session(record: ModelRecord) -> ModelRunRecord | None:
    """The latest run with a session, which a request continues when it resumes without naming a session."""
    return next((run for run in reversed(record.runs) if run.session_id is not None), None)


def read_atomically(path: Path) -> str:
    # Windows refuses to open a file in the moment another process replaces it, as write_atomically does.
    for _ in range(REPLACE_ATTEMPTS - 1):
        try:
            return path.read_text(encoding="utf-8")
        except PermissionError:
            time.sleep(REPLACE_WAIT_SECONDS)
    return path.read_text(encoding="utf-8")


def write_atomically(path: Path, text: str) -> None:
    # Written aside and renamed, because other processes read it while this one writes it. Each write has a file of its
    # own to rename, so two at once never take each other's.
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
    ) as file:
        partial = Path(file.name)
        file.write(text)
    try:
        for attempt in range(REPLACE_ATTEMPTS):
            try:
                partial.replace(path)
                return
            except PermissionError:
                if attempt == REPLACE_ATTEMPTS - 1:
                    raise
                time.sleep(REPLACE_WAIT_SECONDS)
    finally:
        partial.unlink(missing_ok=True)


def read_events(path: Path, offset: int = 0) -> tuple[list[ModelEvent], int]:
    """The events in a run's events.jsonl past `offset`, and the offset to read on from.

    Only whole lines are read, so a line its run is still writing waits for the next read.
    """
    try:
        with path.open("rb") as events:
            events.seek(offset)
            data = events.read()
    except FileNotFoundError:
        return [], offset
    end = data.rfind(b"\n") + 1
    try:
        read = [ModelEvent.model_validate_json(line) for line in data[:end].splitlines() if line.strip()]
    except ValidationError as error:
        raise Modeling3dError(
            f"{path} holds a line that is not a modeling-3d event: {error.errors()[0]['msg']}. Remove that line."
        ) from None
    return read, offset + end


def model_files(target: Path) -> list[str]:
    """The model's own files: its script and what it builds, not the run's bookkeeping."""
    names = [name for name in (*REQUIRED_FILES, DETAIL, "model.py.lock", "model.blend") if (target / name).is_file()]
    renders = sorted(path.relative_to(target).as_posix() for path in (target / "renders").glob("*") if path.is_file())
    return names + renders


class Found(NamedTuple):
    """What a models directory holds, each by its path in it with forward slashes, in the order of their names."""

    models: list[str]
    folders: list[str]


def found(root: Path) -> Found:
    """The models in the models directory, and its folders: every directory that is not a model or inside one.

    Hidden ones are left out, which are the tool's own, such as a model being deleted. A name the tool would not choose,
    such as one a person gave a folder by hand, still lists.
    """
    models: list[str] = []
    folders: list[str] = []

    def look(directory: Path, above: str) -> None:
        try:
            inside = list(directory.iterdir())
        except OSError:
            return
        for path in inside:
            if path.name.startswith(".") or path.name in SKIPPED_FOLDERS or not path.is_dir():
                continue
            name = f"{above}{path.name}"
            if (path / RECORD).is_file():
                models.append(name)
            # A link could lead back up, so only a model is found through one.
            elif not path.is_symlink() and not path.is_junction():
                folders.append(name)
                look(path, f"{name}/")

    look(root, "")
    return Found(models=sorted(models), folders=sorted(folders))


def model_names(root: Path) -> list[str]:
    return found(root).models


def models_root(target: Path) -> Path:
    """The models directory that a model's directory is in, itself or in a folder there."""
    return next((parent for parent in target.parents if parent.name == MODELS_FOLDER), target.parent)


def name_of(target: Path) -> str:
    """The name of the model or folder in the directory `target`: its path in its models directory."""
    return target.relative_to(models_root(target)).as_posix()


def within(name: str, folder: str) -> bool:
    """Whether `name` is `folder` or anything in it."""
    return name == folder or name.startswith(f"{folder}/")


def settle_name(root: Path, name: str, current: str = "") -> str:
    """`name` as a model or a folder takes it, with the folders in it that are there spelled as they are there.

    Refuses a part the tool would not name anything, apart from a folder that is there, and the last part of `current`,
    the name it goes by now, which someone gave it by hand.
    """
    models, folders = found(root)
    # Those spelled the same are found first, since only Windows and macOS take `Props` for `props`.
    spelled = {**{each.lower(): each for each in folders}, **{each: each for each in folders}}
    *above, last = name.split("/")
    settled = ""
    for part in above:
        path = f"{settled}{part}"
        if path.lower() in (each.lower() for each in models):
            raise Modeling3dError(
                f"{path!r} is a model, and a model cannot hold others, so {name!r} cannot be a name. Choose a folder "
                "that is not a model.",
                "invalid-name",
                name,
            )
        there = spelled.get(path) or spelled.get(path.lower())
        if there is None and not NAME_PATTERN.match(part):
            raise _bad_name(name)
        settled = f"{there or path}/"
    if not NAME_PATTERN.match(last) and last != current.rpartition("/")[2]:
        raise _bad_name(name)
    return f"{settled}{last}"


def held(root: Path, name: str) -> Path | None:
    """What has the name in the models directory already, ignoring case, spelled as it is there."""
    folder, _, last = name.rpartition("/")
    # Listed rather than probed, since Windows and macOS find `Bear` when only `bear` exists.
    inside = list((root / folder).iterdir()) if (root / folder).is_dir() else []
    alike = [path for path in inside if path.name.lower() == last.lower()]
    return min(alike, key=lambda path: path.name != last, default=None)


def _bad_name(name: str) -> Modeling3dError:
    return Modeling3dError(
        f"{name!r} cannot name a model or a folder of models. Use letters, digits, '.', '_', and '-', starting with a "
        "letter or digit, such as 'bear' or 'bear-2', after the folders it is in, such as 'animals/bear'.",
        "invalid-name",
        name,
    )


def move_directory(source: Path, target: Path) -> None:
    # Windows refuses to move a directory while another process has a file in it open, which a reader such as the
    # app does only briefly.
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            source.rename(target)
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(REPLACE_WAIT_SECONDS)


def missing_model(root: Path, name: str) -> Modeling3dError:
    known = ", ".join(model_names(root)) or "none"
    return Modeling3dError(
        f"There is no model named {name!r} in {root}. The models there: {known}. Name one of them, or pass the "
        "--workspace the model was created in.",
        "no-such-model",
        name,
    )


def alive(pid: int) -> bool:
    """Whether a process with this id is running."""
    if sys.platform == "win32":
        import ctypes

        # os.kill on Windows terminates the process rather than probing it, so ask the kernel instead.
        process_query_limited_information = 0x1000
        still_active = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
