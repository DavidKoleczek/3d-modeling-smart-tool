# Model management

Deterministic commands for listing, viewing, renaming, moving, deleting, and organizing models in folders. None of these call an AI model.

## Models

- `list-3d-models`: Reads `.modeling-3d/` without modifying files, returning models newest-updated first along with folders, `last_viewed`, and any unreadable model entries. A workspace without `.modeling-3d/` lists as empty.
- `view-3d-model`: Records `last_viewed` in `.modeling-3d/.state.json` and returns the model's `ModelSummary`.
- `rename-3d-model`: Moves or renames a model in one step (`animals/bear` creates `animals/` if needed; a bare name moves it to the top level). Case-only renames are supported. Active runs block renames.
- `delete-3d-model`: Cancels any active run (waiting up to 15 seconds for exit) and permanently deletes the model directory.

`view-3d-model`, `rename-3d-model`, and `delete-3d-model` require exact directory name casing.

## Metadata updated on rename and delete

When a model is renamed or moved:

- Updated: `model.json` (`name`), `checks/report.json` (`name` and `directory`), `.state.json` (`last_viewed`), `.modeling-3d/.gitignore` opt-in lines, and app state in `.app-state/app.json`.
- Unchanged: Stable model `id`, run history (`runs.json`, `events.jsonl`, `sessions/`), and `model.py`. The next resumed session is informed once of the new path.

When a model is deleted, its `last_viewed` entry, `.gitignore` opt-in lines, and app pins are removed. Reference copies taken by other models and provider-side session stores are left intact.

## Folders

Any directory in `.modeling-3d/` that is not a model (and not hidden, `node_modules`, or `__pycache__`) is a folder.

- `create-folder`: Creates the folder and any missing parents, refusing existing names ignoring case.
- `move-folder`: Moves a folder and updates every model inside it as `rename-3d-model` does. Blocked if any model inside has an active run.
- `delete-folder`: Deletes every model inside and removes the folder. Non-model files are never deleted; their relative paths are returned and their enclosing folders remain.

`move-folder` and `delete-folder` require exact folder name casing.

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
- `view_3d_model` and `rename_3d_model` return `ModelSummary` (`name`, `id`, `directory`, `created`, `updated`, `built`, `checked`, `status`, `last_run`, `last_session`, `resumable`, `files`, `references`).
- `create_folder` and `move_folder` return the normalized folder path.
- `delete_folder` returns relative paths of any non-model files left behind.

## CLI

See [CLI overview](../04-cli.md) for `--workspace` and exit codes. All commands accept `--workspace <dir>`.

- `modeling-3d list-3d-models`: Prints `ModelListing` as JSON.
- `modeling-3d view-3d-model --name <name>`: Records `last_viewed` and prints `ModelSummary` as JSON.
- `modeling-3d rename-3d-model --name <name> --new-name <new-name>`: Renames or moves a model and prints `ModelSummary` as JSON.
- `modeling-3d delete-3d-model --name <name>`: Stops any active run and deletes the model. Prints nothing.
- `modeling-3d create-folder --name <name>`: Creates a folder and prints its name.
- `modeling-3d move-folder --name <name> --new-name <new-name>`: Moves a folder and its models and prints the new name.
- `modeling-3d delete-folder --name <name>`: Deletes a folder and its models, printing any remaining non-model file paths one per line.
