# Storage

Every file and directory 3D Modeling reads or writes on disk, grouped by location.

## Workspace models and data

Inside each workspace `<workspace>/.modeling-3d/`:

- `.gitignore`: Written when the tool creates `.modeling-3d/` (or finds only hidden entries in it). Ignores everything except `.gitignore`, `AGENTS.md`, and opted-in model source files (`model.json`, `model.py`, `validate.py`, `README.md`). Creating a folder adds negation rules so models inside it can opt in with lines like `!/animals/bear/`.
- `AGENTS.md`: Optional project-wide modeling guidance authored by the user. Fresh agent sessions are told to read it before starting; request prompts take precedence over it.
- `.state.json`: Records `last_viewed` (the name of the model last opened via `view_3d_model`).
- Model directories and organizing folders sit directly under `.modeling-3d/`. Hidden directories, `node_modules`, and `__pycache__` are ignored.

### App workspace data (`.modeling-3d/.app-state/`)

Created on first write from the app for that workspace:

- `app.json`: Per-workspace app state (`last_intelligence` per mode, up to 50 recently `used` reference paths, `last_folder` for file dialogs, `last_prompt` from the last created model, `closed_folders`, and `pins` for references, folders, and prompts). Earlier versions stored this at `.modeling-3d/.app.json`; it is read and migrated on next write.
- `steps.json`: Expanded and collapsed activity step groups keyed by model `id`. Entries for deleted models are pruned on save.
- `pins/<uuid>/`: Copies of dropped or pasted uploads kept when pinned from the app. Removed automatically when unpinned.

### Model directory (`.modeling-3d/<name>/`)

Each model lives in its own directory, either at the top level (`.modeling-3d/bear/`) or nested in folders (`.modeling-3d/animals/bear/`):

- `model.json`: Marks the directory as a 3D Modeling model (`tool`, stable `id` preserved across renames, `name`, `created`). Intended to be committed.
- `runs.json`: Index of every run on the model (`id`, `mode`, `prompt`, `references`, `resumed`, `agent_provider`, `model`, `reasoning_effort`, budgets, `session_id`, `origin`, `directory`, `status`, `pid`, timestamps). Gitignored because it changes on every event and holds machine-local PIDs and session IDs.
- `model.py`: Blender Python script (with inline `uv` script dependencies) that builds and exports `model.glb` and renders. Intended to be committed.
- `model.glb`: Exported glTF binary built by `model.py`.
- `model-detail.png`: Optional grayscale surface detail texture painted in `detail` mode and referenced by the material's `detail` glTF extra.
- `renders/`: Rendered preview images produced by the agent while building and inspecting the model.
- `references/`: Copies of external files and folders passed via `references` on requests or steering messages (excluding hidden folders, `node_modules`, and `__pycache__`).
- `checks/`: Latest `check_3d_model` output: `report.json` and check renders (on-screen comparisons, pose renders, scheme renders, detail renders, UV island outlines).
- `sessions/`: Copies of agent session transcripts for the model. On `claude`, a session can resume from this copy alone; on `codex`, this copy is for inspection and resuming requires Codex's own session store.
- `runs/<run_id>/`: Per-run directory holding `events.jsonl` (raw `ModelEvent` JSON lines), steering and cancel control files, and `process.log` for detached runs.

## User config directory

Stored in the `modeling-3d` subfolder of the platform config directory:

- Windows: `%APPDATA%\modeling-3d`
- macOS: `~/Library/Application Support/modeling-3d`
- Linux: `$XDG_CONFIG_HOME/modeling-3d` or `~/.config/modeling-3d`

Files:

- `app-settings.json`: Global app settings shared across workspaces (`theme`, `grid`, per-model `appearances` keyed by model `id`, `wireframe`, `dimensions`, `rig`, `surface`, `wide` and `medium` pane layouts, resized `dialogs`, `models_view`, `models_sort`, `references_view`).
- `app-workspaces.json`: Up to 20 most recently opened workspaces (newest first), shared across app instances.
- `windows-app.json`: The [Windows app](07-windows-app.md)'s remembered port, and the first workspace until it is opened.

## User state directory

Stored in the `modeling-3d` subfolder of the platform state directory:

- Windows: `%LOCALAPPDATA%\modeling-3d`
- macOS: `~/Library/Application Support/modeling-3d`
- Linux: `$XDG_STATE_HOME/modeling-3d` or `~/.local/state/modeling-3d`

Directories:

- `claude/`: Scratch workspace used for plain completions and local plugin staging for the `claude` agent provider.
- `codex/`: Read-only working directory used for plain completions on the `codex` agent provider.

## Temporary directories

Created inside the system temporary folder:

- `modeling-3d-uploads/`: Staged browser uploads and local reference snapshots, one subfolder per upload ID. Cleared when a run consumes them, when `AppServer.close()` runs, or after 24 hours by the next app startup.
