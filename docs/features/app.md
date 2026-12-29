# App

The 3D Modeling app combines a workspace model explorer, interactive 3D viewport, renders and checks viewer, visual markup tool, and activity composer. It is built as an [MCP App](https://github.com/modelcontextprotocol/ext-apps) that communicates with its host over MCP.

## Serving modes

- Browser (`modeling-3d app` or `app_server().open()`): Serves a browser page on `127.0.0.1` (picking a free port when omitted) and embeds the view behind a sandbox proxy on a second port as required by the MCP Apps spec.
- MCP over stdio (`modeling-3d mcp` or `run_stdio()`): Exposes the MCP server on stdin and stdout. Hosts with MCP Apps support embed the view inline; other hosts can call `open_app` to launch the browser host.
- Windows tray app: Serves the browser host from the system tray. See [Windows app](../07-windows-app.md).

If the server temporarily disconnects, the browser view stays open for inspection, queues read operations until the server returns, refuses model edits while disconnected, and reloads automatically if the returning server runs a new version.

## Workspaces

Started without `--workspace`, the browser app reopens the last workspace that still exists or prompts you to pick one. `modeling-3d mcp` defaults to the current working directory.

Switching workspaces updates a shared list of up to 20 recent workspaces without modifying files inside the opened folder.

## Viewport, renders, and checks

The app watches workspace changes, opens on `last_viewed`, and reloads `model.glb` whenever a model rebuilds.

- 3D view (`1`): Orbit viewer with grid (`G`), wireframe (`W`), bounding dimensions (`D`), and mesh stats.
- Appearance menu: Presets (`Auto`, `Clay`, `Studio`, `Dramatic`, `Flat`, `Technical`, `Classic`) with lighting, ambient occlusion, material, edge, and background controls. Saved per model in `app-settings.json` and applied to markup stills.
- Rig panel (`R`): Displays markers, pivots, slide paths, and turn axes, with sliders for slides, hinges, and spins, switches for hideable parts, and pickers for swap groups.
- Surface panel (`S`): Toggles color and detail independently, switches color schemes live from glTF `palette` extras, highlights roles on hover, and lets you preview swatch edits and send them to the composer in Color mode without modifying files.
- Markup (`M`): Draw labeled boxes directly on the 3D view and attach annotated stills to the composer.
- Renders (`2`): Filmstrip of agent renders with full-size view (`Left` and `Right` to step through).
- Checks (`3`): Displays `checks/report.json` grouped by stage, check renders, an indicator when `model.glb` is newer than the last check, and a button to re-run checks.

## Composer, activity, and references

- Activity pane (`]`): Streams each run's stage, reasoning, tool steps, check reports, and session cost or token totals. Expanding a tool step loads full arguments and output on demand.
- New models (`N`): Defaults to 1 draw call and no triangle or screen-size limit unless configured under Advanced. Edit requests with blank budget fields keep the model's existing budgets.
- Stages and sessions: Select `Shape`, `Rig`, `Color`, or `Detail`. Follow-up runs resume the previous session unless switched off, changed to another provider, or changed to another stage.
- Detached runs: Runs started from the app detach with `origin="app"` so they continue after the server stops. Active runs can be steered (including with images) or cancelled from the composer.
- Reference library: Pinned references, workspace models, up to 50 recent references, pinned folders, pinned prompts, drag-and-drop or clipboard uploads, and OS file pickers.

## Model explorer

`Your models` (`[`) lists models and folders in detail or preview grid mode, sorted by name or last updated. It supports inline rename (`F2`), drag-and-drop or cut/paste moves, folder creation, opening folders in the OS file manager, and confirmed deletion (`Delete`, stopping any active run first).

## Keyboard shortcuts

Active when focus is outside text fields, dialogs, menus, and listboxes:

- `F`: Fit model in view
- `G`: Toggle grid
- `W`: Toggle wireframe
- `D`: Toggle dimensions
- `R`: Toggle rig panel and overlay
- `S`: Toggle surface panel
- `M`: Toggle markup mode
- `1`, `2`, `3`: Switch between 3D, Renders, and Checks
- `Left`, `Right`: Previous or next render
- `[`, `]`: Toggle Your models or Activity pane
- `N`: New model dialog
- `/`: Focus model search
- `F2`: Rename selected model or folder
- `Delete`: Delete selected model or folder
- `?`: Open shortcuts list
- `Esc`: Close dialog or exit markup mode

See [MCP App reference](../05-mcp-app.md) and [Storage](../06-storage.md) for settings and workspace state files.

## Python API

In `modeling_3d.lib`:

```python
def app_server(workspace: Path | None = None) -> AppServer: ...
def app_view() -> str: ...


class AppServer:
    server: Server
    workspace: Path | None

    def open(self, port: int | None = None) -> App: ...
    def close(self) -> None: ...
```

- `app_server`: Returns an `AppServer` wrapping an MCP SDK `Server`. Defaults to the last opened workspace when `workspace` is omitted.
- `open(port)`: Starts the browser host and sandbox proxy on `127.0.0.1` in daemon threads (choosing a free port when omitted) and returns `App` with `App.url`.
- `close()`: Stops the browser host and clears unconsumed uploads.
- `app_view`: Returns the compiled HTML for `ui://modeling-3d/app`.

In `modeling_3d.adapters.mcp`:

```python
def run_stdio(workspace: Path | None = None) -> None: ...
```

Runs `app_server(workspace).server` over stdio until the client disconnects, defaulting `workspace` to the current directory.

## CLI

See [CLI overview](../04-cli.md) for exit codes.

### `app`

Starts the browser host on `127.0.0.1`, prints its URL, and runs until `Ctrl+C`.

```bash
modeling-3d app [--port <n>] [--workspace <dir>]
```

- `--port`: Port to bind (chooses a free port when omitted).
- `--workspace`: Workspace to open (defaults to the last opened workspace).

### `mcp`

Runs the MCP server over stdio until the client disconnects.

```bash
modeling-3d mcp [--workspace <dir>]
```

- `--workspace`: Workspace to show (defaults to the current directory).
