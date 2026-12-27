# CLI overview

The `modeling-3d` CLI is a thin wrapper over the [Python library](03-library.md): one command per capability, taking the same arguments with dashes in place of underscores, and adding no capability of its own.

## Help and version

```text
modeling-3d --version          print distribution name and installed version (-V)
modeling-3d -h                 terse summary of commands
modeling-3d --help             the tool's skill (same output as lib.skill())
modeling-3d <command> -h       terse summary of one command
modeling-3d <command> --help   that command's skill (same output as lib.skill("<command>"))
```

## Conventions

- `--workspace <dir>`: Available on every command that operates on a workspace. Defaults to the current working directory (except `app`, which defaults to the last opened workspace).
- `--name <name>`: Model or folder path inside `.modeling-3d/` using forward slashes, such as `bear` or `animals/bear`.
- Budget flags (`--max-triangles`, `--max-draw-calls`, `--screen-size`): Accept `none` to clear a budget; `--screen-size` takes `SMALLEST-LARGEST`, such as `40-240`. Omitting a budget flag omits it from the library call.
- Caller origin: When `CLAUDE_CODE_SESSION_ID` is set in the environment, model-backed commands and `steer-3d-model` record `origin` as `claude-code:<session-id>` so the model's activity shows which session asked.
- Output streams: Results go to stdout and diagnostics to stderr. Query commands print JSON; model-backed commands stream one `ModelEvent` JSON line per event.
- Exit codes: `0` on success, `1` when the library raises `Modeling3dError` (message printed to stderr) or a model run ends without status `done`, and `2` for invalid CLI syntax.

## Commands

Full flags, output behavior, and command-specific exit codes live on each feature page:

- [Modeling workflow](features/modeling.md#cli): `create-3d-model`, `rig-3d-model`, `color-3d-model`, `detail-3d-model`, `steer-3d-model`, `cancel-3d-model`, `read-3d-model-activity`, `read-3d-model-tool-call`.
- [Checks](features/checks.md#cli): `check-3d-model`.
- [App](features/app.md#cli): `app`, `mcp`.
- [Model management](features/model-management.md#cli): `list-3d-models`, `view-3d-model`, `rename-3d-model`, `delete-3d-model`, `create-folder`, `move-folder`, `delete-folder`.
- [Workspaces](features/workspaces.md#cli): `add-blender-to-path`.
- [Providers](features/providers.md#cli): `list-agent-providers`, `list-intelligence-models`.

## Metadata

### `manifest`

Prints the tool's `SMART_TOOL.md` manifest as JSON.

```bash
modeling-3d manifest
```

## Adding a command

Document each new command on its matching page under `docs/features/` with its invocation shape, options, defaults, output, and exit codes, and add it to the command directory above.
