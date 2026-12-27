# MCP App reference

The app's MCP server (`app_server().server` and `modeling-3d mcp`) exposes one tool for AI agents, a suite of view-only tools for the embedded view, and resources for the view HTML, model files, and reference images.

## Agent tool

- `open_app(workspace=None)`: Starts or reuses the browser host page and returns its URL. If `workspace` is provided and can be listed, switches the app to it. For hosts that support URL elicitation and do not embed MCP Apps inline, offers the URL once via URL elicitation. The text response states which workspace is shown (or that none is selected), notes that user actions in the app are not pushed to the session, and includes `--workspace` when the shown workspace differs from the server's working directory.

## View-only tools

View tools, the `ui://modeling-3d/app` view resource, and resource templates are listed only to hosts that advertise MCP Apps support, and are marked for app-only invocation (`visibility: ["app"]`).

### Workspace scoping and errors

Every workspace-scoped view tool accepts an optional `workspace` parameter (the workspace the view currently displays) and runs against that workspace until completion, so a concurrent switch from another view or from `open_app` does not redirect it.

Named failures return `isError=true` with `structuredContent` carrying `reason` and `model` (`null` when not tied to a model). Common error reasons:

- `workspace-changed`: The call named a workspace the app no longer shows.
- `no-workspace`: No workspace has been selected yet.
- `no-such-workspace`: The workspace folder no longer exists (it is not recreated).
- `model-busy`: A run or an in-app check is currently working on the model or on a model inside the folder.

Global tools (`upload_reference`, `stage_reference_files`, `read_app_settings`, `save_app_settings`, `list_agent_providers`, workspace management tools, and Windows app tools) do not require an active workspace. `read_app_folders` and `open_app_folder(folder="settings")` check `workspace` against the active workspace if passed, but succeed even when no workspace is selected.

### Workspace management

- `read_app_workspaces()`: Returns the active workspace (`null` before one is picked or once its folder is gone) and up to 20 recently opened workspaces (newest first), each with `missing`.
- `open_app_workspace(path)`: Switches the app to `path` (passing `.modeling-3d` resolves to its parent workspace), records it as most recently opened, and returns `read_app_workspaces`. Writes nothing inside the workspace.
- `choose_app_workspace(new=False)`: Opens the platform folder dialog beside the current or last workspace (requires Tk). With `new=True`, creates the chosen folder if absent. Returns `path` (`null` if cancelled).
- `forget_app_workspace(path)`: Removes a workspace from the recent list without modifying files on disk, and returns `read_app_workspaces`.

### Models and folders

- `list_3d_models()`: Calls library `list_3d_models`.
- `view_3d_model(name)`: Calls library `view_3d_model`.
- `rename_3d_model(name, new_name)`: Calls library `rename_3d_model`. Fails with `model-busy` if an in-app check is running on the model.
- `delete_3d_model(name)`: Calls library `delete_3d_model`. Fails with `model-busy` if an in-app check is running on the model.
- `create_folder(name)`: Calls library `create_folder`.
- `move_folder(name, new_name)`: Calls library `move_folder`. Fails with `model-busy` if an in-app check is running on any model inside the folder.
- `delete_folder(name)`: Calls library `delete_folder` and returns `left`. Fails with `model-busy` if an in-app check is running on any model inside the folder.
- `save_closed_folders(folders)`: Stores the collapsed folder names in `.modeling-3d/.app-state/app.json`.
- `read_app_folders()`: Returns paths for `settings`, `workspace`, and `models` (the last two `null` before a workspace is picked).
- `open_app_folder(folder, name=None)`: Opens `settings`, `workspace`, `models`, `model` (requires `name`), or `model-folder` (requires `name`) in the OS file manager.

### Modeling runs, checks, and activity

Run tools (`create_3d_model`, `rig_3d_model`, `color_3d_model`, `detail_3d_model`) always pass `origin="app"` and `detach=True` so runs outlive the server. Each accepts `name`, `resume_session`, `agent_provider`, `model`, `reasoning_effort`, `reference_models` (workspace models whose `model.py`, `model.glb`, and first render are attached), and `uploads` (upload IDs staged via `upload_reference`, `choose_reference_files`, or `stage_reference_files`), and returns the model's `ModelSummary` once started. Uploads are cleared once the run starts and kept if the request is refused.

- `create_3d_model(prompt, name, ..., max_triangles, max_draw_calls, screen_size)`: Calls library `create_3d_model`. Records `last_prompt` in `.app-state/app.json` when creating a new model.
- `rig_3d_model(name, prompt=None, ...)`: Calls library `rig_3d_model`.
- `color_3d_model(name, prompt=None, ...)`: Calls library `color_3d_model`.
- `detail_3d_model(name, prompt=None, ...)`: Calls library `detail_3d_model`.
- `check_3d_model(name)`: Runs library `check_3d_model` against the model's own budgets on a worker thread. Returns `{"report": ...}` once done, or `{"checking": true}` if still running after 20 seconds so calls never outlast host timeouts; calling again attaches to the same check.
- `steer_3d_model(name, message, uploads=[])`: Calls library `steer_3d_model` with `origin="app"` and staged uploads.
- `cancel_3d_model(name)`: Calls library `cancel_3d_model`.
- `read_3d_model_activity(name, after=None)`: Calls library `read_3d_model_activity`.
- `read_3d_model_tool_call(name, run_id, call_id)`: Calls library `read_3d_model_tool_call`.

### Intelligence, providers, settings, and step state

- `list_intelligence_models()`: Calls library `list_intelligence_models` and adds `chosen`, the last picked model and reasoning effort per mode from `.app-state/app.json` (filtering out picks no longer offered).
- `choose_intelligence_model(mode, model, reasoning_effort)`: Saves the last pick for `mode` in `.app-state/app.json` and returns `list_intelligence_models`.
- `list_agent_providers()`: Calls library `list_agent_providers`.
- `read_app_settings()`, `save_app_settings(settings)`: Read or replace global `app-settings.json` (`theme`, `grid`, `appearances`, `wireframe`, `dimensions`, `rig`, `surface`, `wide`, `medium`, `dialogs`, `models_view`, `models_sort`, `references_view`). Invalid payloads fail with `bad-settings`.
- `read_activity_steps()`, `save_activity_step(model_id, group, open)`: Read or update expanded/collapsed step groups in `.app-state/steps.json`, dropping entries for models no longer in the workspace.

### Reference library and uploads

- `upload_reference(upload, path, offset, data)`: Writes a base64 chunk at byte `offset` into a view-generated 16 to 64 lowercase hex `upload` ID and returns `received` bytes. Re-sending at the same offset is idempotent; invalid paths or gaps fail with `bad-upload`.
- `choose_reference_files(directory=None)`: Opens the platform file dialog (at `directory`, or the workspace's `last_folder`), stages each chosen file as an upload, updates `last_folder`, and returns `StagedReference` entries (`upload`, `name`, `path`, `kind`, `size`, `files`, `preview`).
- `stage_reference_files(paths)`: Stages local files or folders by absolute path as uploads (skipping hidden entries, `node_modules`, and `__pycache__`), with inline data-URL previews for images up to 8 MiB.
- `choose_reference_folder()`: Opens the platform folder dialog at `last_folder` and returns `path` (`null` if cancelled).
- `read_app_library()`: Returns pinned `references`, `folders`, and `prompts`, up to 50 recently `used` entries (from app picks and model references, deduplicated), `last_prompt`, `closed_folders`, and `default_prompts` per mode.
- `save_app_pins(pins)`: Replaces pinned `references`, `folders`, and `prompts` in `.app-state/app.json` and removes copies in `.app-state/pins/` that are no longer pinned. Invalid payloads fail with `bad-pins`.
- `list_reference_folder(path, after=None)`: Paginates files inside a pinned folder (showing files) and its subfolders in file-manager order, up to 500 entries or 1,000 folder visits per page, skipping hidden entries, symlinked/junction folders, `node_modules`, and `__pycache__`.
- `keep_upload(upload)`: Copies a completed browser upload into `.app-state/pins/<id>/` so dropped or pasted files can be pinned by path, returning `path`.

### Windows app

These ask the [Windows app](07-windows-app.md) that started the server. All except `read_windows_app` fail with `no-windows-app` when something else started the server.

- `read_windows_app()`: Returns `windows_app` (`version`, `update`, `updating`, `start_at_sign_in`, `skill`), or `null` when something else started the server.
- `change_windows_app(start_at_sign_in=None)`, `check_for_update()`: Update settings or check GitHub for a newer release and return the updated `WindowsApp` state.
- `install_update()`, `install_agent_provider(agent_provider)`: Trigger an update or provider installation, ending the server once answered and restarting it on the same port when done.
- `list_skill_agents()`: Returns agents known to the skills CLI (`home`, `shared`, `agents`, `installed`). The first call may download Node.js.
- `install_skill(agents, mode)`, `remove_skill()`: Install the Agent Skill in the shared folder and for `agents` (`symlink` or `copy`), or remove it.

## Resources

- `ui://modeling-3d/app`: Compiled single-file HTML view (`app_view()`), declaring `clipboardWrite` permission in `_meta.ui.permissions`.
- `modeling-3d://models/{name}/{+path}`: Base64 blob for a model's readable files, enforced by allowlist: `model.glb`, image renders and reference images listed in `ModelSummary.files` or `ModelSummary.references` (including images inside listed reference folders), and `checks/report.json` or `checks/*.png`. Source scripts (`model.py`) and session files are not exposed.
- `modeling-3d://references/{+path}`: Base64 blob for an image up to 8 MiB (`.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`) offered by the workspace's reference library (pinned, inside a pinned folder showing files, in `used`, or under a model's `references/`).
