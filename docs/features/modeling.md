# Modeling workflow

Models are built and refined in four explicit stages: `shape`, `rig`, `color`, and `detail`. Each stage runs an AI agent against `.modeling-3d/<name>/model.py`, renders and inspects the result, and stops without advancing to the next stage automatically.

## Stages

- `shape` (`create-3d-model`): Creates a model or edits its geometry. The agent writes `model.py`, exports `model.glb` via `uv run --script`, renders previews, and iterates until the geometry matches the request. Parts are named with face roles, without materials unless asked. Reshaping preserves any existing rig, colors, and surface detail.
- `rig` (`rig-3d-model`): Readies a built model to move without changing its shape unless asked. Moving, swappable, and hideable parts become named objects with origins at their pivots and `motion` custom properties (see [Checks](checks.md#motion-contract)). Bending parts get a skeleton, static parts join into one mesh, and empties mark attachment points; moving parts stay in one skinned mesh when separate objects would exceed the draw call budget.
- `color` (`color-3d-model`): Colors a built model by role without changing its shape or rig unless asked. Meshes share one material backed by a nearest-sampled palette image (columns are roles, rows are schemes) with UVs centered on each role's swatch so applications switch schemes by shifting UVs by one row. Glowing roles use an emission palette of the same layout, and the material declares `roles` and `schemes` in its `palette` custom property.
- `detail` (`detail-3d-model`): Paints a grayscale surface detail texture (`model-detail.png`) from the geometry (seams, fasteners, edge highlights, wear) using seeded noise for deterministic rebuilds. Detailed faces unwrap onto UV2 at a density set by the largest on-screen size; other faces map to a neutral patch. Renderers multiply base color by twice the detail value so mid gray leaves colors unchanged across schemes.

For `rig`, `color`, and `detail`, omitting the prompt lets the agent infer what to build from the model, its references, and `.modeling-3d/AGENTS.md`.

## Agent runs and automatic checks

The agent runs from the workspace root so it can read project files, while writing only inside `.modeling-3d/<name>/`. Fresh sessions read `.modeling-3d/AGENTS.md` when present; the request prompt takes precedence.

Agents have access to `check-3d-model` and are expected to check `model.glb` before finishing. If an agent finishes with an unchecked `model.glb`, the run checks it automatically and feeds the report back once; if still unchecked at the end, a final check is saved for the next reader. Runs that end without both `model.py` and `model.glb` fail.

## Budgets

`create-3d-model` accepts three budgets:

- `max_triangles`: Maximum triangle count (default `10000` for new models).
- `max_draw_calls`: Maximum draw calls, one per material on each mesh object (default `8`).
- `screen_size`: `(smallest, largest)` pixel size along the longest side at 1080p, governing minimum feature size, curve tessellation, and detail texel density (default `(100, 1080)`).

Omitting a budget (`NOT_GIVEN`) uses the defaults for new models and inherits the model's existing budgets for edits and later stages. Passing `None` (`none` on the CLI) removes that budget.

## Sessions and references

- Sessions: By default (`resume_session=False`), each run starts a fresh session that reads `model.py` with a clean context. Pass `resume_session=True` to continue the model's last session, or pass a specific session ID. Resumed sessions keep their original agent provider and can continue across stages.
- References: Pass files or folders (images, 3D models, or another model's files) via `references`. References are copied into `.modeling-3d/<name>/references/`, and direct image files are attached to the prompt or steering message.

## Steering, cancelling, and detached runs

- `steer-3d-model` and `cancel-3d-model` control an active run from any process.
- `detach=True` (`--detach`) starts the run in a background process that outlives the caller and returns once the agent is running.
- `stopped_by_signals(run)` cancels a foreground run cleanly on `Ctrl+C` or console close so its session remains resumable.
- `timeout_seconds` stops a run with status `timed-out` after the given duration (no limit when omitted); timed-out sessions remain resumable.

## Activity and tool calls

`read-3d-model-activity` returns a provider-independent timeline across all runs on a model (`request`, `said`, `reasoning`, `thought`, `composing`, `tool`, `tool-result`, `usage`, `steered`, `checked`, `ended`) and a `cursor` for incremental polling. Native provider events remain in `runs/<run_id>/events.jsonl`.

`read-3d-model-tool-call` returns the full arguments and text output for a specific `tool` entry by `run_id` and `call_id`.

See [Storage](../06-storage.md#model-directory-modeling-3dname) for where runs, activity, and session copies are stored.

## Python API

In `modeling_3d.lib` (see [Library overview](../03-library.md) for `workspace`, `NOT_GIVEN`, and `Modeling3dError`):

```python
async def create_3d_model(
    prompt: str,
    name: str,
    workspace: Path | None = None,
    references: list[Path] | None = None,
    max_triangles: int | NotGiven | None = NOT_GIVEN,
    max_draw_calls: int | NotGiven | None = NOT_GIVEN,
    screen_size: tuple[int, int] | NotGiven | None = NOT_GIVEN,
    resume_session: bool | str = False,
    agent_provider: AgentProvider | None = None,
    model: str | None = None,
    reasoning_effort: ReasoningEffort = DEFAULT_REASONING_EFFORT,
    timeout_seconds: int | None = None,
    origin: str | None = None,
    detach: bool = False,
    intelligence: Intelligence | None = None,
) -> ModelRun: ...
```

`rig_3d_model`, `color_3d_model`, and `detail_3d_model` take `(name: str, prompt: str | None = None, ...)` with the same options except budgets, working to the model's existing budgets.

Supporting functions:

```python
def steer_3d_model(
    name: str,
    message: str,
    workspace: Path | None = None,
    origin: str | None = None,
    references: list[Path] | None = None,
) -> None: ...


def cancel_3d_model(name: str, workspace: Path | None = None) -> None: ...
def stopped_by_signals(run: ModelRun) -> AbstractContextManager[None]: ...
def read_3d_model_activity(name: str, workspace: Path | None = None, after: str | None = None) -> ModelActivity: ...
def read_3d_model_tool_call(name: str, run_id: str, call_id: str, workspace: Path | None = None) -> ToolCall: ...
```

`ModelRun` exposes `name`, `directory`, `run_id`, `session_id`, `events()` (async iterator of `ModelEvent`), `steer(message, references=None)`, `cancel()`, and `result()` (returning `ModelResult` with `status` in `done`, `failed`, `cancelled`, `timed-out`, plus `text`, `error`, `files`, and a follow-up `next` command).

`read_3d_model_activity` and `read_3d_model_tool_call` require the model's exact directory name casing.

## CLI

See [CLI overview](../04-cli.md) for `--workspace`, budget syntax, and exit codes.

### `create-3d-model`, `rig-3d-model`, `color-3d-model`, `detail-3d-model`

Stream one `ModelEvent` JSON line per event to stdout and exit `0` when status is `done` (`1` otherwise). With `--detach`, print the `started` event and exit `0`.

```bash
modeling-3d create-3d-model <prompt> --name <name> [options]
modeling-3d rig-3d-model [prompt] --name <name> [options]
modeling-3d color-3d-model [prompt] --name <name> [options]
modeling-3d detail-3d-model [prompt] --name <name> [options]
```

Options:

- `--name <name>`: Model path in `.modeling-3d/` (case-insensitive for existing models; creates parent folders if needed).
- `--reference <path>`: Repeatable reference file or folder.
- `--max-triangles <n|none>`, `--max-draw-calls <n|none>`, `--screen-size <smallest-largest|none>`: Budgets (`create-3d-model` only).
- `--resume-session true|false|<session-id>`: Session continuation (default `false`).
- `--agent-provider codex|claude`, `--model <id>`, `--reasoning-effort <level>`: Provider and model selection (see [Providers](providers.md)).
- `--timeout-seconds <n>`: Run time limit in whole seconds.
- `--detach`: Run in a background process that survives caller exit.

### `steer-3d-model` and `cancel-3d-model`

```bash
modeling-3d create-3d-model "A low poly bear" --name bear --detach
modeling-3d steer-3d-model --name bear --message "Make the ears rounder"
modeling-3d cancel-3d-model --name bear
```

`steer-3d-model` also accepts repeatable `--reference <path>` and `--workspace <dir>`. Both commands print nothing and exit `1` if no run is active.

### `read-3d-model-activity` and `read-3d-model-tool-call`

```bash
modeling-3d read-3d-model-activity --name <name> [--after <cursor>] [--workspace <dir>]
modeling-3d read-3d-model-tool-call --name <name> --run <run-id> --id <call-id> [--workspace <dir>]
```

Print `ModelActivity` or `ToolCall` as JSON.
