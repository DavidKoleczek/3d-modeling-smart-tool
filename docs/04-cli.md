# CLI overview

The `modeling-3d` CLI wraps [modeling_3d.lib](03-library.md) with one command per capability and dashed flags matching the Python parameter names.

## Help and version

```text
modeling-3d --version          print distribution name and version (-V)
modeling-3d -h                 short command summary
modeling-3d --help             tool skill (same as lib.skill())
modeling-3d <command> -h       short command usage
modeling-3d <command> --help   command skill (same as lib.skill("<command>"))
```

## Conventions

- `--workspace <dir>`: Project root directory. Defaults to the current directory (except `app`, which reopens the last workspace).
- `--name <name>`: Model or folder path inside `.modeling-3d/` using forward slashes (for example `bear` or `animals/bear`).
- Budgets: `--max-triangles`, `--max-draw-calls`, and `--screen-size <smallest>-<largest>` accept `none` to clear a budget. Omitting a flag leaves it unset.
- Origin: When `CLAUDE_CODE_SESSION_ID` is set, model-backed commands and `steer-3d-model` tag activity with `claude-code:<session-id>`.
- Output: Results go to stdout and diagnostics to stderr. Query commands print JSON; model-backed commands stream one `ModelEvent` JSON line per event.
- Exit codes: `0` on success, `1` on `Modeling3dError` or a run that ends without status `done`, `2` on invalid syntax.

## Commands

Full flags and behavior are on each feature page:

- [Modeling workflow](features/modeling.md#cli): `create-3d-model`, `rig-3d-model`, `color-3d-model`, `detail-3d-model`, `steer-3d-model`, `cancel-3d-model`, `read-3d-model-activity`, `read-3d-model-tool-call`
- [Checks](features/checks.md#cli): `check-3d-model`
- [App](features/app.md#cli): `app`, `mcp`
- [Model management](features/model-management.md#cli): `list-3d-models`, `view-3d-model`, `rename-3d-model`, `delete-3d-model`, `create-folder`, `move-folder`, `delete-folder`
- [Workspaces](features/workspaces.md#cli): `add-blender-to-path`
- [Providers](features/providers.md#cli): `list-agent-providers`, `list-intelligence-models`

### `manifest`

Prints the tool's `SMART_TOOL.md` manifest as JSON:

```bash
modeling-3d manifest
```
