# MCP App reference

The MCP server (`modeling-3d mcp` and `app_server().server`) exposes one agent-facing tool, app-only tools for the embedded UI view, and resources for the view HTML, model files, and reference images. Run `modeling-3d mcp --help` for host configuration snippets.

## Agent tool

- `open_app(workspace=None)`: Starts or reuses the browser host and returns its URL. If `workspace` is given and readable, switches the app to it. For hosts without inline MCP App rendering that support URL elicitation, offers the URL once via elicitation. The response names the active workspace and notes that user actions in the app are not pushed back to the agent session.

## View-only tools

View tools and resources are advertised only to hosts that support [MCP Apps](https://github.com/modelcontextprotocol/ext-apps) and are marked app-only (`visibility: ["app"]`).

Workspace-scoped view tools accept an optional `workspace` parameter and validate it against the active workspace before running, so a switch from another view or `open_app` cannot redirect an in-flight call.

### Workspaces

- `read_app_workspaces`, `open_app_workspace(path)`, `choose_app_workspace(new=False)`, `forget_app_workspace(path)`: List recent workspaces (up to 20), switch workspaces without writing into them, open the OS folder picker, or forget a recent entry.
- `read_app_folders`, `open_app_folder(folder, name=None)`: Read paths or open `settings`, `workspace`, `models`, `model`, or `model-folder` in the OS file manager.

### Models, runs, and checks

- `list_3d_models`, `view_3d_model`, `rename_3d_model`, `delete_3d_model`, `create_folder`, `move_folder`, `delete_folder`, `save_closed_folders`: Manage models and folders in the active workspace.
- `create_3d_model`, `rig_3d_model`, `color_3d_model`, `detail_3d_model`: Start detached runs (`origin="app"`, `detach=True`) with optional staged `uploads` and `reference_models`.
- `check_3d_model(name)`: Runs `check_3d_model` on a worker thread, returning `{"report": ...}` when done or `{"checking": true}` after 20 seconds so calls stay under host timeouts (calling again attaches to the in-progress check).
- `steer_3d_model`, `cancel_3d_model`, `read_3d_model_activity`, `read_3d_model_tool_call`: Steer, cancel, and inspect model runs.

### Settings, providers, and references

- `list_agent_providers`, `list_intelligence_models`, `choose_intelligence_model`: Inspect providers and persist the chosen model and reasoning effort per stage.
- `read_app_settings`, `save_app_settings`, `read_activity_steps`, `save_activity_step`: Persist global app preferences and per-workspace activity group state.
- `upload_reference`, `choose_reference_files`, `stage_reference_files`, `choose_reference_folder`, `keep_upload`: Stage browser uploads or local paths for runs and pins.
- `read_app_library`, `save_app_pins`, `list_reference_folder`: Read and update pinned references, folders, prompts, and recently used items.

### Windows app

Available only when started by the [Windows app](07-windows-app.md):

- `read_windows_app`, `change_windows_app`, `check_for_update`, `install_update`, `install_agent_provider`: Read and update tray app settings, check for or install updates, and install a missing agent provider.
- `list_skill_agents`, `install_skill`, `remove_skill`: Manage Agent Skill installation for detected coding agents.

## Resources

- `ui://modeling-3d/app`: Compiled single-file HTML view (`app_view()`), requesting `clipboardWrite` permission.
- `modeling-3d://models/{name}/{+path}`: Base64 blob for allowlisted model assets (`model.glb`, listed renders and reference images, `checks/report.json`, and `checks/*.png`). Scripts (`model.py`) and session transcripts are never exposed.
- `modeling-3d://references/{+path}`: Base64 blob for images up to 8 MiB (`.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`) offered by the workspace reference library.
