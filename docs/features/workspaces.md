# Workspaces

Every capability that creates, inspects, or organizes 3D models operates in a workspace: the top-level directory of a user's project.

## Directory layout

3D Modeling stores all project models and workspace tool state in `.modeling-3d/` at the workspace root:

```text
<workspace>/
  .modeling-3d/
    .gitignore
    AGENTS.md
    .state.json
    .app-state/
      app.json
      steps.json
      pins/
    bear/
      model.json
      runs.json
      model.py
      model.glb
      model-detail.png
      renders/
      references/
      checks/
      sessions/
      runs/
    animals/
      fox/
```

- Passing a path to `.modeling-3d` itself resolves to its parent workspace.
- When `workspace` is omitted, CLI commands and library functions default to the current working directory. The browser app defaults to the last opened workspace that still exists.
- A workspace path that is not a directory fails with reason `no-such-workspace`.
- A workspace without `.modeling-3d/` lists as empty. Listing or opening a workspace writes nothing in it.

See [Storage](../06-storage.md) for every file stored inside `.modeling-3d/` and in user config, state, and temp directories.

## Git and `.gitignore`

When the tool creates `.modeling-3d/` (or finds only hidden files in it), it writes a `.modeling-3d/.gitignore` that ignores everything except:

- `.gitignore` and `AGENTS.md`
- `model.json`, `model.py`, `validate.py`, and `README.md` for opted-in models

Opt a model into git by adding a negation line such as `!/bear/` (or `!/animals/bear/` for a model in a folder; creating a folder adds the parent lines it needs). Generated binaries (`model.glb`), renders, references, checks, `runs.json`, and `sessions/` stay ignored so projects commit only reproducible model sources. A cloned model without `runs.json` loads normally with an empty run history.

## Project guidance (`AGENTS.md`)

Place project-wide modeling conventions (style, scale, palette roles, color schemes, rig conventions, detail density) in `.modeling-3d/AGENTS.md`. Because agent providers do not auto-load `AGENTS.md` from subdirectories, fresh sessions are explicitly told to read it before starting. The request prompt takes precedence over project guidance, and tool workflow instructions still apply.

## Model and folder naming

- Models and folders are addressed by their path inside `.modeling-3d/` with forward slashes, such as `bear` or `animals/bear`.
- Each path segment must match `^[A-Za-z0-9][A-Za-z0-9._-]*$` (letters, digits, `.`, `_`, `-`, starting with a letter or digit). Invalid names raise `invalid-name`.
- Hidden directories (starting with `.`), `node_modules`, and `__pycache__` are ignored.
- Name collisions are checked case-insensitively (`name-in-use`). Deterministic read, check, rename, and delete operations require exact casing on disk; model-backed stages (`create`, `rig`, `color`, `detail`) match existing model names case-insensitively.

## Building models and Blender on PATH

Generated `model.py` scripts declare `bpy` (`BPY_REQUIREMENT` in `modeling_3d.schemas`) as a PEP 723 inline script dependency and execute with `uv run --script`, so no local Blender installation is required to build or check models. Building supports Windows, Linux x64, and macOS on Apple silicon.

To open and inspect models in a locally installed Blender from the command line, `add-blender-to-path` makes `blender` available in newly opened terminals:

- If `blender` is already on `PATH` and no path is given, nothing changes.
- On Windows, adds Blender's folder to the user `PATH` in the registry.
- On macOS and Linux, symlinks `~/.local/bin/blender`.
- When `blender_path` is omitted, searches standard installation locations for the newest installed Blender.

## Python API

In `modeling_3d.lib`:

```python
def add_blender_to_path(blender_path: Path | None = None) -> BlenderOnPath: ...
```

- `blender_path`: Path to the Blender executable or its containing directory; auto-detected when omitted.
- Returns `BlenderOnPath` (`executable`, `changed`, `message`). Raises `Modeling3dError` if no installed Blender is found.

## CLI

See [CLI overview](../04-cli.md) for exit codes.

### `add-blender-to-path`

Prints `BlenderOnPath` as JSON. Exits `1` if no Blender installation is found.

```bash
modeling-3d add-blender-to-path [--blender-path <path>]
```

- `--blender-path`: Path to the Blender executable or folder; auto-detected when omitted.
