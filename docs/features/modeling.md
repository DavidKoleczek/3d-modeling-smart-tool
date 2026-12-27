# Modeling workflow

3D Modeling builds and refines models in four explicit stages: `shape`, `rig`, `color`, and `detail`. Each stage runs an AI agent in the workspace against the model's `model.py`, renders and inspects the result, and never advances to the next stage automatically.

## Stages

- Shape (`create-3d-model`): Creates a new model or edits an existing model's shape. The agent writes `model.py` in `.modeling-3d/<name>/`, builds `model.glb` with Blender via `uv run --script`, renders views, inspects them, and iterates until the geometry matches the request. Parts are named in `model.py` with face roles recorded there, without materials unless requested, and small surface marks left to the `detail` stage. Reshaping a rigged, colored, or detailed model preserves its rig, colors, and surface detail.
- Rig (`rig-3d-model`): Readies a built model to move without changing its shape unless asked. Independent moving, swappable, or hideable parts become named objects with origins at their pivots and `motion` custom properties declared for [Checks](checks.md#motion-contract). Bending parts get a skeleton, static parts are joined into one mesh, and named empties mark attachment points. When separate objects would exceed the draw call budget, moving parts stay in one mesh driven by bones (swapped or hidden parts remain separate objects because a bone cannot hide what it moves).
- Color (`color-3d-model`): Colors a built model by role without changing its shape or rig unless asked (apart from cutting faces where colors meet). Every mesh gets one material whose base color texture is an embedded nearest-sampled palette (one column per role, one row per color scheme), with face UVs centered on each role's swatch in the default scheme so applications switch schemes by shifting UVs by a row. Glowing roles use an emission palette of the same layout. The material declares `roles` and `schemes` in its `palette` custom property. The agent renders with Blender's Standard view transform and finishes by listing each role's color per scheme.
- Detail (`detail-3d-model`): Paints one grayscale surface detail texture (`model-detail.png`) from the geometry, such as seams, fasteners, edge highlights, and wear, using seeded noise for deterministic rebuilds. Detailed faces are unwrapped onto the second UV set at a density set by the largest on-screen size; other faces point to a neutral patch. The material declares the texture in its `detail` custom property. Renderers multiply base color by twice the detail value so mid gray leaves colors unchanged across every scheme.

For `rig`, `color`, and `detail`, omitting the prompt lets the agent infer what to build from the model, its references, and the project's `AGENTS.md` guidance. The run records an empty prompt.

## Agent environment and automatic checks

- The agent runs in the workspace root so it can read project docs, conventions, and assets, but writes only inside the model's directory and runs commands from it unless an exception is required (which it reports).
- Agents are instructed not to stop and ask questions; when a detail is unspecified, they make a sensible choice and continue.
- If `.modeling-3d/AGENTS.md` exists, fresh sessions are told to read it before starting. The request prompt takes precedence over it.
- The agent receives `check-3d-model` as a skill run with this install's Python and is instructed to check the model before finishing. If the agent finishes without checking the current `model.glb`, the run checks it against the run's budgets and sends the report back to the agent to act on (at most once per run). If the run still ends with an unchecked `model.glb`, it runs one final check for the next reader without re-invoking the agent.
- A run that ends without both `model.py` and `model.glb` is marked `failed`.

## Budgets

`create-3d-model` accepts three budgets:

- `max_triangles`: Maximum triangle count.
- `max_draw_calls`: Maximum draw calls (one per material on each mesh object).
- `screen_size`: `(smallest, largest)` pixel size along the model's longest side at 1080p, governing minimum feature size, curve tessellation, and detail texel density.

Budget rules:

- Leaving a budget omitted (`NOT_GIVEN`) applies `DEFAULT_MAX_TRIANGLES` (`10000`), `DEFAULT_MAX_DRAW_CALLS` (`8`), and `DEFAULT_SCREEN_SIZE` (`(100, 1080)`) from `modeling_3d.schemas` for a new model, or inherits the model's previous budgets for edits and later stages.
- Passing `None` (`none` on the CLI) removes that budget. A model with no budgets receives no budget instructions.
- Each run stores the budgets it worked to in `runs.json`. A continued session receives only budgets explicitly set on the request unless it switched modes, in which case it receives all active budgets with the new stage's guidance.
- Values below `1`, or a smallest screen size above the largest, raise `Modeling3dError` with reason `bad-budget`.

## Sessions and resuming

- By default (`resume_session=False`), each run starts a fresh session that reads `model.py` with a clean context.
- Passing `resume_session=True` continues the model's last session (`ModelSummary.last_session`). Passing a specific session ID continues that session if it belongs to the model; unknown session IDs fail before the agent starts (`no-such-session`).
- A continued session keeps its original agent provider (naming another raises `provider-mismatch`), though another model of the same provider may continue it.
- A session can continue across stages (for example, from `shape` into `rig`) and receives the new stage's instructions automatically.
- If the model was renamed since the session last ran, the resumed session is informed once of the new name, directory, and `check-3d-model` arguments.

## References

- `references` accepts files and folders (images, 3D models, or another model's `model.py`, `model.glb`, and renders).
- Each reference is copied into the model's `references/` directory (folders exclude hidden entries, `node_modules`, and `__pycache__`).
- Image files passed directly in `references` are shown to the agent alongside the prompt or steering message.

## Steering, cancelling, and detached runs

- `steer-3d-model` and `cancel-3d-model` act on a running model from any process by writing control files inside `runs/<run_id>/` polled every second. Both fail with `not-running` when no run is active.
- Passing `detach=True` (`--detach`) starts the run in a child process that survives after the caller exits, returning once the agent is running. A detached `ModelRun` handle follows the run through `events.jsonl` and control files. `detach=True` cannot be combined with an injected `intelligence` object.
- `stopped_by_signals(run)` cancels a foreground run on process-terminating signals (`Ctrl+C`, console close) so its session stays resumable and child processes do not outlive the caller.
- `timeout_seconds` (`None` by default, meaning no limit) stops a run as `timed-out` after the given number of seconds; its session can still be resumed.

## Activity and tool calls

`read-3d-model-activity` provides one provider-independent view of every run on a model, safe to poll while runs write. Each provider's native events remain untouched in `runs/<run_id>/events.jsonl` and are translated through `interface.agent_steps(agent_provider)`.

Activity entry kinds (`ActivityEntry.kind`):

- `request`: A run's prompt (`mode`, `references`, `resumed`, `agent_provider`, `model`, `session_id`) and `origin`.
- `said`: Text spoken by the agent.
- `reasoning`: Agent began reasoning.
- `thought`: Reasoning summary when provided.
- `composing`: In-progress tool call being streamed (`id`, `name`, `target`, `characters`; reported about once per second on `claude`).
- `tool`: Tool invocation summary (`id`, `name`, `target`).
- `tool-result`: Tool completion (`id`, `failed`).
- `usage`: Cumulative session usage at turn end (`session_id`, plus `cost_usd` on `claude` or `tokens` on `codex`).
- `steered`: Steering message (`origin`, optional `references`).
- `checked`: End-of-run check report sent to the agent (`report` path or `error`).
- `ended`: Run termination (`status`, `error`, `files`).

`read-3d-model-tool-call` retrieves the full `input` arguments and text `output` (with images omitted) of any `tool` entry by `run_id` and `call_id`.

Activity, runs, and session copies are stored under `.modeling-3d/<name>/`. See [Storage](../06-storage.md#model-directory-modeling-3dname).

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


async def rig_3d_model(
    name: str,
    prompt: str | None = None,
    workspace: Path | None = None,
    references: list[Path] | None = None,
    resume_session: bool | str = False,
    agent_provider: AgentProvider | None = None,
    model: str | None = None,
    reasoning_effort: ReasoningEffort = DEFAULT_REASONING_EFFORT,
    timeout_seconds: int | None = None,
    origin: str | None = None,
    detach: bool = False,
    intelligence: Intelligence | None = None,
) -> ModelRun: ...


async def color_3d_model(
    name: str,
    prompt: str | None = None,
    workspace: Path | None = None,
    references: list[Path] | None = None,
    resume_session: bool | str = False,
    agent_provider: AgentProvider | None = None,
    model: str | None = None,
    reasoning_effort: ReasoningEffort = DEFAULT_REASONING_EFFORT,
    timeout_seconds: int | None = None,
    origin: str | None = None,
    detach: bool = False,
    intelligence: Intelligence | None = None,
) -> ModelRun: ...


async def detail_3d_model(
    name: str,
    prompt: str | None = None,
    workspace: Path | None = None,
    references: list[Path] | None = None,
    resume_session: bool | str = False,
    agent_provider: AgentProvider | None = None,
    model: str | None = None,
    reasoning_effort: ReasoningEffort = DEFAULT_REASONING_EFFORT,
    timeout_seconds: int | None = None,
    origin: str | None = None,
    detach: bool = False,
    intelligence: Intelligence | None = None,
) -> ModelRun: ...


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

- `create_3d_model`, `rig_3d_model`, `color_3d_model`, and `detail_3d_model` return a `ModelRun` once the agent starts. `DEFAULT_REASONING_EFFORT` is `"xhigh"`. `rig_3d_model`, `color_3d_model`, and `detail_3d_model` match `name` case-insensitively and raise `no-such-model` or `not-built` if the model does not exist or has no `model.glb`.
- `ModelRun` exposes:
  - Attributes: `name`, `directory`, `run_id`, and `session_id` (`None` until the agent provider assigns one).
  - `events()`: Async iterator yielding `ModelEvent` items (`started`, `agent`, `steered`, `checked`, and terminal `finished` or `failed`).
  - `steer(message, references=None)`: Sends a steering message under the run's `origin`.
  - `cancel()`: Stops the run and its child processes.
  - `result()`: Waits for and returns `ModelResult` (`name`, `directory`, `run_id`, `status`, `text`, `error`, `session_id`, `agent_provider`, `files`, `next`). `status` is `done`, `failed`, `cancelled`, or `timed-out`; `next` holds the CLI command to continue in the same session and mode.
- `read_3d_model_activity` requires the model's exact directory name casing and returns `ModelActivity` (`model`, `entries`, `cursor`). Passing a cursor from another model raises `bad-cursor`.
- `read_3d_model_tool_call` requires exact name casing and returns `ToolCall` (`name`, `input`, `output`, `failed`). Raises `no-such-tool-call` if the call does not exist.

## CLI

See [CLI overview](../04-cli.md) for `--workspace`, budget syntax, `CLAUDE_CODE_SESSION_ID` origin, and exit codes.

### `create-3d-model`

Streams one `ModelEvent` JSON line per event to stdout, ending with `finished` or `failed`. Exits `0` when status is `done`, `1` otherwise. With `--detach`, prints the `started` event and exits `0`. `Ctrl+C` stops the run cleanly.

```bash
modeling-3d create-3d-model <prompt> --name <name> [options]
```

- `<prompt>`: Description of what to build or change.
- `--name <name>`: Model path inside `.modeling-3d/` (creates parent folders such as `animals/bear` if missing; edits an existing model matching case-insensitively).
- `--reference <path>`: Repeatable file or folder path.
- `--max-triangles <n|none>`, `--max-draw-calls <n|none>`, `--screen-size <smallest-largest|none>`: Model budgets.
- `--resume-session true|false|<session-id>`: Session continuation (default `false`).
- `--agent-provider codex|claude` (defaults to `codex`, or first installed), `--model <id>`, `--reasoning-effort <level>` (defaults to `xhigh`): Provider and model selection (see [Providers](providers.md)).
- `--timeout-seconds <n>`: Optional run time limit in whole seconds.
- `--detach`: Run in a background process that survives caller exit.

Runs take minutes, so start foreground runs in the background with redirected output or use `--detach`, then follow `runs/<run_id>/events.jsonl` and steer or cancel from another shell:

```bash
modeling-3d create-3d-model "A low poly bear" --name bear > bear.jsonl 2> bear.err &
modeling-3d steer-3d-model --name bear --message "Rounder ears"
```

### `rig-3d-model`, `color-3d-model`, `detail-3d-model`

Stream events and exit the same way as `create-3d-model`, taking an optional `<prompt>` and all the same options except budgets (each stage works to the model's existing budgets):

```bash
modeling-3d rig-3d-model [prompt] --name <name> [options]
modeling-3d color-3d-model [prompt] --name <name> [options]
modeling-3d detail-3d-model [prompt] --name <name> [options]
```

### `steer-3d-model`

Sends a message and optional references to the active run. Prints nothing; exits `1` when nothing is running.

```bash
modeling-3d steer-3d-model --name <name> --message <text> [--reference <path>]... [--workspace <dir>]
```

### `cancel-3d-model`

Stops the active run cleanly. Prints nothing; exits `1` when nothing is running.

```bash
modeling-3d cancel-3d-model --name <name> [--workspace <dir>]
```

### `read-3d-model-activity`

Prints `ModelActivity` as JSON. Pass `--after` with the previous `cursor` to read only new entries.

```bash
modeling-3d read-3d-model-activity --name <name> [--after <cursor>] [--workspace <dir>]
```

### `read-3d-model-tool-call`

Prints `ToolCall` as JSON for one `tool` entry in the model's activity.

```bash
modeling-3d read-3d-model-tool-call --name <name> --run <run-id> --id <call-id> [--workspace <dir>]
```
