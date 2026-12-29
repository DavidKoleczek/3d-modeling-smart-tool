# Storage

Files and directories read or written by 3D Modeling, grouped by location.

## Workspace (`.modeling-3d/`)

Created inside each project workspace:

- `.gitignore`: Generated when `.modeling-3d/` is initialized. Ignores everything except `.gitignore`, `AGENTS.md`, and opted-in model source files (`model.json`, `model.py`, `validate.py`, `README.md`).
- `AGENTS.md`: Optional project-wide modeling guidance read by fresh agent sessions.
- `.state.json`: Tracks `last_viewed` (the model last passed to `view-3d-model`).
- `.app-state/`: Per-workspace app state created on first write from the app:
  - `app.json`: Last chosen intelligence per stage, recent references (up to 50), last file-dialog folder, last creation prompt, collapsed folders, and pinned references, folders, and prompts.
  - `steps.json`: Expanded and collapsed activity step groups per model.
  - `pins/<uuid>/`: Copies of dropped or pasted uploads kept when pinned; removed when unpinned.

### Model directory (`.modeling-3d/<name>/`)

Models live at the top level (`.modeling-3d/bear/`) or inside folders (`.modeling-3d/animals/bear/`).

Committed when opted into `.modeling-3d/.gitignore`:

- `model.json`: Model metadata (`tool`, stable `id`, `name`, `created`).
- `model.py`: Blender script (with inline `uv` dependencies) that builds `model.glb` and renders.

Gitignored generated and runtime files:

- `model.glb`: Exported glTF binary.
- `model-detail.png`: Optional grayscale surface detail texture painted in `detail` mode.
- `runs.json`: Index of runs, budgets, statuses, PIDs, and session IDs.
- `renders/`: Preview images rendered by the agent.
- `references/`: Copies of files and folders passed via `references`.
- `checks/`: Latest `check-3d-model` output (`report.json` and check renders).
- `sessions/`: Copies of agent session transcripts.
- `runs/<run_id>/`: Per-run `events.jsonl`, steering and cancel control files, and `process.log` for detached runs.

## User config directory

Stored under `modeling-3d` in the OS config directory (`%APPDATA%\modeling-3d` on Windows, `~/Library/Application Support/modeling-3d` on macOS, `$XDG_CONFIG_HOME/modeling-3d` or `~/.config/modeling-3d` on Linux):

- `app-settings.json`: Global app preferences (theme, layout, viewport toggles, per-model appearance presets).
- `app-workspaces.json`: Up to 20 recently opened workspaces, newest first.
- `windows-app.json`: Remembered port and initial workspace for the [Windows app](07-windows-app.md).

## User state directory

Stored under `modeling-3d` in the OS state directory (`%LOCALAPPDATA%\modeling-3d` on Windows, `~/Library/Application Support/modeling-3d` on macOS, `$XDG_STATE_HOME/modeling-3d` or `~/.local/state/modeling-3d` on Linux):

- `claude/`: Scratch directory and local plugin staging for the `claude` provider.
- `codex/`: Read-only working directory for plain `codex` completions.

## Temporary directories

- `<temp>/modeling-3d-uploads/`: Staged browser uploads and reference snapshots. Cleared when consumed by a run, when `AppServer.close()` runs, or after 24 hours on next startup.
