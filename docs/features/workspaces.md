# Workspaces

Commands that create, inspect, or organize models operate on a workspace: the top-level directory of a project. All workspace models and tool state live under `<workspace>/.modeling-3d/`.

- Omitting `--workspace` (or `workspace` in Python) defaults to the current working directory. The browser app defaults to the last opened workspace.
- Passing `<workspace>/.modeling-3d` resolves to `<workspace>`.
- Listing or opening a workspace without `.modeling-3d/` returns empty results and writes nothing.

See [Storage](../06-storage.md) for the full directory layout and user config paths.

## Git and `.gitignore`

When `.modeling-3d/` is initialized, 3D Modeling writes a `.modeling-3d/.gitignore` that ignores everything except `.gitignore`, `AGENTS.md`, and source files (`model.json`, `model.py`, `validate.py`, `README.md`) for opted-in models.

Opt a model into git by adding a negation line such as `!/bear/` or `!/animals/bear/` (creating a folder adds the parent lines it needs). Generated binaries (`model.glb`), renders, references, checks, `runs.json`, and session logs stay ignored so repositories commit only reproducible sources.

## Project guidance (`AGENTS.md`)

Add project-wide modeling conventions (art style, scale, palette roles, color schemes, rig rules, detail density) in `.modeling-3d/AGENTS.md`. Fresh agent sessions are told to read it before starting, with request prompts taking precedence.

## Naming rules

- Models and folders are addressed by forward-slash paths inside `.modeling-3d/` (for example `bear` or `animals/bear`).
- Each path segment starts with a letter or digit and may contain letters, digits, `.`, `_`, and `-`.
- Hidden directories (starting with `.`), `node_modules`, and `__pycache__` are ignored.
- Collisions are checked case-insensitively. Deterministic read, check, rename, and delete operations require exact on-disk casing; model-backed stages match existing model names case-insensitively.

## Blender builds and `add-blender-to-path`

Generated `model.py` scripts declare `bpy` as a PEP 723 inline script dependency and run via `uv run --script`, so building and checking models need no local Blender install (supported on Windows, Linux x64, and macOS Apple silicon).

To open models in a locally installed Blender from new terminals, `add-blender-to-path` adds `blender` to your user `PATH` (registry on Windows, symlink in `~/.local/bin/blender` on macOS and Linux). When no path is given, it finds the newest standard installation and does nothing if `blender` is already on `PATH`.

## Python API

In `modeling_3d.lib`:

```python
def add_blender_to_path(blender_path: Path | None = None) -> BlenderOnPath: ...
```

Returns `BlenderOnPath` (`executable`, `changed`, `message`).

## CLI

See [CLI overview](../04-cli.md) for exit codes.

### `add-blender-to-path`

Prints `BlenderOnPath` as JSON and exits `1` if no Blender installation is found.

```bash
modeling-3d add-blender-to-path [--blender-path <path>]
```

- `--blender-path`: Path to the Blender executable or its folder (auto-detected when omitted).
