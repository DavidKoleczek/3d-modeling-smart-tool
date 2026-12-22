# CLI Reference

The CLI is a thin wrapper over the [library](01-library.md): one command per capability, taking the same arguments under the same names, and doing nothing the library does not. 
What each argument means and what a capability returns or raises is documented there. This page covers only what the CLI adds: the invocation shape, and what reaches stdout, stderr, and the exit code.

Results go to stdout and diagnostics to stderr. A failure the library can name prints its message to stderr and exits 1; a bad invocation exits 2.

`modeling-3d --version` (or `-V`) prints the distribution name and its installed version.

## Help

```
modeling-3d -h                 terse summary for a person: the commands, a line each
modeling-3d --help             the tool's skill, written for an agent driving it
modeling-3d <command> -h       terse summary of one command: its arguments and defaults
modeling-3d <command> --help   that command's skill, written for an agent about to call it
```

`--help` on the tool prints what `lib.skill()` returns and on a command what `lib.skill("<command>")` returns; the CLI adds nothing of its own.

## modeling-3d manifest

```bash
modeling-3d manifest
```

`lib.load_manifest()`, printed as JSON.

## modeling-3d app

```bash
modeling-3d app [--port <n>] [--workspace <dir>]
```

`lib.app_server().open()`, with its URL printed. Without `--workspace` it opens on the workspace opened last, or asks for one. The command then keeps serving until Ctrl+C, which exits 0; runs started in the app go on after. Exits 1 when `--port` names a held port; without `--port` a free one is chosen.

## modeling-3d create-3d-model

```bash
modeling-3d create-3d-model PROMPT --name <name> [--workspace <dir>] [--reference <path>]...
    [--max-triangles <n|none>] [--max-draw-calls <n|none>] [--screen-size <smallest-largest|none>]
    [--resume-session true|false|<session id>] [--agent-provider codex] [--model <model>]
    [--reasoning-effort xhigh] [--timeout-seconds <n>] [--detach]
```

`lib.create_3d_model()`, run to its end. Each event is printed to stdout as one JSON line; the last is `finished` or `failed`, carrying the result in `data`. Exits 0 when the result's `status` is `done`, otherwise 1. A failure before the agent starts exits 1 with its message on stderr.
Ctrl+C, and every other signal that ends the process, stops the run at once, and its session can still be resumed.
`--resume-session` takes `true`, `false`, or a session id, the values of `resume_session`.
Runs have no time limit by default. Pass `--timeout-seconds` with a positive whole number to limit a run.
The budget options take `none` for `None`, and `--screen-size` takes `SMALLEST-LARGEST`, such as `40-240`. A budget option left out is left out of the call.
With `--detach`, it prints the `started` event and exits 0 once the agent runs, and the run goes on in a process of its own.
Run from Claude Code, the origin is `claude-code:` and the session's `CLAUDE_CODE_SESSION_ID`, so the model's activity shows which session asked.

A run takes minutes, so start it in the background with its output in a file, rather than waiting on it. Read the file to follow it, and steer or stop the run from the foreground meanwhile:

```bash
modeling-3d create-3d-model "A low poly bear" --name bear > bear.jsonl 2> bear.err &
tail -f bear.jsonl
modeling-3d steer-3d-model --name bear --message "Rounder ears"
```

An agent harness with its own way to run a command in the background can use that instead of `&`; the output still goes to the file. The model's `runs/<run id>/events.jsonl` holds the same events, so the run can be followed from there too.

## modeling-3d rig-3d-model

```bash
modeling-3d rig-3d-model [PROMPT] --name <name> [--workspace <dir>] [--reference <path>]...
    [--resume-session true|false|<session id>] [--agent-provider codex] [--model <model>]
    [--reasoning-effort xhigh] [--timeout-seconds <n>] [--detach]
```

`lib.rig_3d_model()`, run to its end, printed and exited as for `create-3d-model`, with the same signals, `--resume-session` values, `--detach`, and origin. `PROMPT` may be left out. It takes no budget options, since a rig works to the model's own. Exits 1 with its message on stderr when the model does not exist or is not built yet.

## modeling-3d color-3d-model

```bash
modeling-3d color-3d-model [PROMPT] --name <name> [--workspace <dir>] [--reference <path>]...
    [--resume-session true|false|<session id>] [--agent-provider codex] [--model <model>]
    [--reasoning-effort xhigh] [--timeout-seconds <n>] [--detach]
```

`lib.color_3d_model()`, run and exited as `rig-3d-model` is, taking the same options. `PROMPT` may be left out, and the agent works out the roles and colors.

## modeling-3d detail-3d-model

```bash
modeling-3d detail-3d-model [PROMPT] --name <name> [--workspace <dir>] [--reference <path>]...
    [--resume-session true|false|<session id>] [--agent-provider codex] [--model <model>]
    [--reasoning-effort xhigh] [--timeout-seconds <n>] [--detach]
```

`lib.detail_3d_model()`, run and exited as `rig-3d-model` is, taking the same options. `PROMPT` may be left out, and the agent works out what to paint.

## modeling-3d steer-3d-model

```bash
modeling-3d steer-3d-model --name <name> --message <text> [--workspace <dir>] [--reference <path> ...]
```

`lib.steer_3d_model()`, with the origin from `CLAUDE_CODE_SESSION_ID` as for `create-3d-model`. Prints nothing; exits 1 when nothing is working on the model.

## modeling-3d cancel-3d-model

```bash
modeling-3d cancel-3d-model --name <name> [--workspace <dir>]
```

`lib.cancel_3d_model()`. Prints nothing; exits 1 when nothing is working on the model.

## modeling-3d check-3d-model

```bash
modeling-3d check-3d-model --name <name> [--check <check>]... [--max-triangles <n|none>]
    [--max-draw-calls <n|none>] [--screen-size <smallest-largest|none>] [--workspace <dir>]
```

`lib.check_3d_model()`, the report printed as JSON. `--check` is repeatable, and the budget options take `none` as for `create-3d-model`. Exits 0 once it has checked, whatever it found, and 1 when it cannot check.

## modeling-3d list-3d-models

```bash
modeling-3d list-3d-models [--workspace <dir>]
```

`lib.list_3d_models()`, printed as JSON. Exits 1 when the workspace is not a folder, or its `.modeling-3d` is a file.

## modeling-3d read-3d-model-activity

```bash
modeling-3d read-3d-model-activity --name <name> [--after <cursor>] [--workspace <dir>]
```

`lib.read_3d_model_activity()`, printed as JSON. Exits 1 when there is no model by that name, or `--after` is not a cursor into its activity.

## modeling-3d read-3d-model-tool-call

```bash
modeling-3d read-3d-model-tool-call --name <name> --run <run_id> --id <id> [--workspace <dir>]
```

`lib.read_3d_model_tool_call()`, printed as JSON. Exits 1 when there is no model by that name, or its run has no call with that id.

## modeling-3d view-3d-model

```bash
modeling-3d view-3d-model --name <name> [--workspace <dir>]
```

`lib.view_3d_model()`, the model's summary printed as JSON. Exits 1 when there is no model by that name.

## modeling-3d rename-3d-model

```bash
modeling-3d rename-3d-model --name <name> --new-name <new-name> [--workspace <dir>]
```

`lib.rename_3d_model()`, the model's summary under its new name printed as JSON. A new name with a folder before it, such as `animals/bear`, moves the model there. Exits 1 when there is no model by that name, the new name is not one the tool gives or is held, or a run is working on the model.

## modeling-3d delete-3d-model

```bash
modeling-3d delete-3d-model --name <name> [--workspace <dir>]
```

`lib.delete_3d_model()`, which stops a run working on the model first. Prints nothing; exits 1 when there is no model by that name, or its run has not ended in time.

## modeling-3d create-folder

```bash
modeling-3d create-folder --name <name> [--workspace <dir>]
```

`lib.create_folder()`, the folder's name printed. Exits 1 when the name is not one the tool gives or is held.

## modeling-3d move-folder

```bash
modeling-3d move-folder --name <name> --new-name <new-name> [--workspace <dir>]
```

`lib.move_folder()`, the folder's new name printed. Exits 1 when there is no folder by that name, the new name is not one the tool gives or is held, or a run is working on a model in the folder.

## modeling-3d delete-folder

```bash
modeling-3d delete-folder --name <name> [--workspace <dir>]
```

`lib.delete_folder()`, which stops a run working on a model in the folder first. Prints the path of each file it left, a line each, and nothing when the folder is gone. Exits 1 when there is no folder by that name, or a run has not ended in time.

## modeling-3d list-intelligence-models

```bash
modeling-3d list-intelligence-models
```

`lib.list_intelligence_models()`, printed as JSON.

## modeling-3d list-agent-providers

```bash
modeling-3d list-agent-providers
```

`lib.list_agent_providers()`, printed as JSON. Exits 0 whether or not any is signed in.

## modeling-3d add-blender-to-path

```bash
modeling-3d add-blender-to-path [--blender-path <path>]
```

`lib.add_blender_to_path()`, its result printed as JSON. Exits 1 when no Blender is found.

## modeling-3d mcp

```bash
modeling-3d mcp [--workspace <dir>]
```

`modeling_3d.adapters.mcp.run_stdio()`, the app as an MCP App, for MCP clients that launch the server themselves. Without `--workspace` it shows the working directory, the session's own project. stdin and stdout carry only MCP messages until the client disconnects.

## Adding a command

Each command gets a section here: the invocation shape with its options and defaults, which library function it calls, and what it prints and exits with. Argument meanings belong in the library reference, not here.
