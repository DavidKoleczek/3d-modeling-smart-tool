# Model management

Model management covers listing models, tracking the last viewed model, renaming and moving models, deleting models, and organizing folders. All of these capabilities are deterministic and call no AI model.

## Listing and viewing models

- `list-3d-models` reads `.modeling-3d/` without writing, so it is safe to poll while runs write. Models are returned newest updated first, alongside all folders (including empty ones), `last_viewed`, and any `unreadable` models whose `model.json` or `runs.json` is invalid.
- A workspace with no `.modeling-3d/` lists as empty. A file in place of `.modeling-3d` raises `Modeling3dError`.
- Each `ModelSummary` reports:
  - `name`, stable `id`, `directory`, `created`, and `updated` (when the last run started or finished, so a model moves up when a run begins and ends rather than on every event).
  - `built` (last write time of `model.glb`, or `None`) and `checked` (last write time of `checks/report.json`, or `None`).
  - `status` (last run status, `crashed` if marked `running` while its process is gone, or `None` if never run; the next run on the model marks a crashed run failed).
  - `last_run`, `last_session`, `resumable` (whether this machine can continue `last_session`), `files`, and `references`.
- `view-3d-model` records `last_viewed` in `.modeling-3d/.state.json` and returns the model's summary. `last_viewed` reads as `None` if nothing has been viewed or the recorded model no longer exists.

## Renaming, moving, and deleting models

- `rename-3d-model` moves the model's directory in one step and renames or moves it into another folder (`animals/bear` creates `animals/` if absent; a bare name moves it to the top level). Case-only renames are supported.
- Target names cannot collide with any existing model or folder ignoring case (`name-in-use`), and an active run refuses the rename (`model-busy`).
- `delete-3d-model` permanently removes the model's directory and everything in it.
  - If a run is active, it cancels the run first and waits up to `STOP_WAIT_SECONDS` (`15` seconds) for the process to exit; if it does not stop in time, the model is left intact and `model-busy` is raised. A run driven in-process by the caller also raises `model-busy` (cancel its handle first).
  - Before removal, the directory is moved aside into a hidden folder so partial deletion never leaves a broken model listed.
- Both `rename-3d-model` and `delete-3d-model` require the model's exact directory name casing (`no-such-model` otherwise), preventing access outside known models. On Windows, open file handles in another program prevent moving or deleting and raise an error naming what to close.

## Metadata that follows renames and deletions

When a model is renamed or moved through `rename-3d-model` (or `move-folder`):

- Updated automatically: `name` in `model.json`, `name` and `directory` in `checks/report.json`, `last_viewed` in `.state.json`, model opt-in lines in `.modeling-3d/.gitignore`, and app pins, recently used paths, `last_folder`, and `closed_folders` in `.app-state/app.json`.
- Left unchanged: run history (`runs.json`, `events.jsonl`, `process.log`, `sessions/`) and agent sources (`model.py`). The model's `id` stays the same.
- Next resumed session: informed once before its prompt that the model moved, with its new directory and `check-3d-model` arguments.

When a model is deleted:

- Removed automatically: its `last_viewed` entry, `.gitignore` opt-in lines, and app pins referencing it.
- Kept untouched: copies of its files taken as references by other models, and agent providers' own session copies.

## Organizing folders

A folder is any directory inside `.modeling-3d/` that is not a model (excluding hidden directories, `node_modules`, and `__pycache__`). Because folders are ordinary directories, models and folders can also be arranged on disk.

- `create-folder` creates the named folder and any missing parent folders, refusing names already held ignoring case (`name-in-use`) so folders are never merged silently.
- `move-folder` moves the folder in one step and updates every model inside it as `rename-3d-model` does. Refuses if any model inside has an active run (`model-busy`), if the target is inside the folder itself, or if the target name is taken.
- `delete-folder` deletes every model inside as `delete-3d-model` does, then removes the folder. Files that do not belong to a model are never deleted; their paths relative to `.modeling-3d/` are returned and their enclosing folders remain.
- `move-folder` and `delete-folder` require exact folder name casing (`no-such-folder` otherwise).

## Python API

In `modeling_3d.lib` (see [Library overview](../03-library.md) for `workspace` and `Modeling3dError`):

```python
def list_3d_models(workspace: Path | None = None) -> ModelListing: ...
def view_3d_model(name: str, workspace: Path | None = None) -> ModelSummary: ...
def rename_3d_model(name: str, new_name: str, workspace: Path | None = None) -> ModelSummary: ...
def delete_3d_model(name: str, workspace: Path | None = None) -> None: ...
def create_folder(name: str, workspace: Path | None = None) -> str: ...
def move_folder(name: str, new_name: str, workspace: Path | None = None) -> str: ...
def delete_folder(name: str, workspace: Path | None = None) -> list[str]: ...
```

- `list_3d_models` returns `ModelListing` (`workspace`, `directory`, `models`, `folders`, `last_viewed`, `unreadable`).
- `view_3d_model` and `rename_3d_model` return `ModelSummary`.
- `create_folder` and `move_folder` return the folder's normalized path in `.modeling-3d/`.
- `delete_folder` returns paths of any non-model files left behind (empty list when the folder was removed completely).

## CLI

See [CLI overview](../04-cli.md) for `--workspace` and exit codes.

### `list-3d-models`

Prints `ModelListing` as JSON.

```bash
modeling-3d list-3d-models [--workspace <dir>]
```

### `view-3d-model`

Records the model as `last_viewed` and prints its `ModelSummary` as JSON.

```bash
modeling-3d view-3d-model --name <name> [--workspace <dir>]
```

### `rename-3d-model`

Renames or moves a model and prints its updated `ModelSummary` as JSON.

```bash
modeling-3d rename-3d-model --name <name> --new-name <new-name> [--workspace <dir>]
```

### `delete-3d-model`

Stops any active run and permanently deletes the model. Prints nothing.

```bash
modeling-3d delete-3d-model --name <name> [--workspace <dir>]
```

### `create-folder`

Creates a folder (and any missing parents) and prints its name.

```bash
modeling-3d create-folder --name <name> [--workspace <dir>]
```

### `move-folder`

Renames or moves a folder and all models inside it, printing the new folder name.

```bash
modeling-3d move-folder --name <name> --new-name <new-name> [--workspace <dir>]
```

### `delete-folder`

Deletes a folder and all models inside it, printing any left-behind non-model file paths one per line (nothing when the folder is completely removed).

```bash
modeling-3d delete-folder --name <name> [--workspace <dir>]
```
