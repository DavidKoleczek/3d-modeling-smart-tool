"""The workspaces opened in the app: kept once for the person, beside the app's settings, so any app offers them."""

from pathlib import Path

from modeling_3d.capabilities.app.settings import read_atomically, settings_path, write_atomically
from modeling_3d.schemas import AppWorkspaces, Modeling3dError, OpenedWorkspaces, RecentWorkspace

WORKSPACES = "app-workspaces.json"
# What the app offers to switch to, at most.
RECENT = 20


def workspaces_path() -> Path:
    """Where the workspaces opened in the app are kept: beside its settings."""
    return settings_path().with_name(WORKSPACES)


def last_workspace(path: Path) -> Path | None:
    """The workspace opened last, kept at `path`, that is still a folder; None when there is none."""
    return next((workspace for workspace in _opened_or_none(path) if workspace.is_dir()), None)


def read_app_workspaces(current: Path | None, path: Path) -> AppWorkspaces:
    """The workspace `current` while it is still a folder, and those kept at `path`, each with whether it is."""
    opened = _opened_or_none(path)
    recent = [RecentWorkspace(path=workspace, missing=not workspace.is_dir()) for workspace in opened]
    return AppWorkspaces(current=current if current is not None and current.is_dir() else None, recent=recent)


def default_folder(current: Path | None, path: Path) -> Path:
    """Where the folder dialog opens: beside the workspace shown, else the one opened last, where another project of
    the person's is likeliest to be, while that folder is there; else the home folder."""
    nearby = [workspace.parent for workspace in [*([current] if current else []), *_opened_or_none(path)]]
    return next((folder for folder in nearby if folder.is_dir()), Path.home())


def make_workspace(folder: Path) -> None:
    """Make `folder` for a new workspace, unless it is there: the person may have named one in the folder dialog."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise Modeling3dError(f"Could not make {folder}: {error}. Choose another folder.") from None


def record_workspace(workspace: Path, path: Path) -> None:
    """Keep `workspace` at `path` as the one opened last.

    Read again just before the write, so what other apps kept is kept too, but for one writing in the same instant.
    """
    opened = _opened(path)
    # Paths compare as the platform does, so on Windows one folder under two spellings of case is kept once.
    _write([workspace, *(other for other in opened if other != workspace)][:RECENT], path)


def forget_workspace(workspace: Path, path: Path) -> None:
    """Drop `workspace` from those kept at `path`, leaving its folder as it is."""
    opened = _opened(path)
    if workspace in opened:
        _write([other for other in opened if other != workspace], path)


def _opened_or_none(path: Path) -> list[Path]:
    try:
        return _opened(path)
    except OSError:
        return []


def _opened(path: Path) -> list[Path]:
    """Those kept at `path`, newest first; none when nothing was kept, or it was not written as this tool writes it.

    A file that is there but cannot be read raises, so a change never writes over what it could not read.
    """
    try:
        text = read_atomically(path)
    except FileNotFoundError:
        return []
    try:
        return OpenedWorkspaces.model_validate_json(text).workspaces
    except ValueError:
        return []


def _write(workspaces: list[Path], path: Path) -> None:
    write_atomically(path, OpenedWorkspaces(workspaces=workspaces).model_dump_json(indent=2))
