# App

The 3D Modeling app provides a workspace model explorer, interactive 3D viewport, renders and checks inspector, visual markup tool, and activity composer. Its interface is built as an [MCP App](https://github.com/modelcontextprotocol/ext-apps): a single compiled HTML view that communicates exclusively with its host over MCP.

## Serving modes

- Browser host (`modeling-3d app` or `app_server().open()`): Serves a browser page on `127.0.0.1` (choosing a free port if none is given) that talks to the server at `/mcp` and embeds the view behind a sandbox proxy on a second port, providing a separate origin as required by the MCP Apps specification.
- MCP App over stdio (`modeling-3d mcp` or `run_stdio()`): Exposes the MCP server on stdin and stdout for MCP clients. Hosts that render MCP Apps display the view inline; other hosts can call `open_app` to launch the browser host and receive its URL.
- Windows app: Serves the browser host from the system tray. See [Windows app](../07-windows-app.md).
- Multiple transports can share one `AppServer` instance and state.
- If the server temporarily stops answering, the browser view reports it once and in the top bar for as long as it lasts, stays open for inspection, queues workspace reads and local UI actions until the server responds on the same port again (refusing model mutations while disconnected), and reloads automatically if the returning server runs a different version of the tool.

## Workspaces in the app

- Started without `--workspace`, the browser app reopens the most recently opened workspace that still exists, or prompts to pick or create one.
- `modeling-3d mcp` defaults to the current working directory.
- Switching workspaces updates the recent list (up to 20 workspaces, shared across app instances) without writing anything into the opened folder. Missing folders are marked so they can be forgotten.
- Every view call includes the workspace it displays; if another view or `open_app` switched the server, stale calls fail with `workspace-changed` and the view follows the switch.
- Folder and file dialogs use Tk in the Python runtime running the app.

## 3D viewport, renders, and checks

The app polls `list_3d_models`, opens on `last_viewed`, and reloads `model.glb` whenever `built` changes. Picking a model calls `view_3d_model`. External calls to `view_3d_model` bring that model into view; starting a run does not steal focus unless the user created the model in the app. Models are tracked by stable `id`, so external renames preserve selection and drafts.

- 3D view (`1`): Interactive orbit viewer with grid (`G`), wireframe (`W`), bounding dimensions (`D`), and model stats computed from the loaded GLB.
- Appearance menu: Switches between `Auto` (clay where GLB materials are absent, original materials elsewhere), `Clay`, `Studio`, `Dramatic`, `Flat` (unlit colors), `Technical` (clay with creases), and `Classic`. Adjusts lighting, ambient occlusion, material, edges, background, floor shadow, and grid, or resets the preset. Saved per model `id` in `app-settings.json`; new models start in `Auto`. Appearance changes also apply to stills captured for markup.
- Rig panel (`R`): Marks empties, pivots, slide paths, and turn axes, and provides pose sliders for slides, hinges, and spins, switches for hideable parts, and pickers for swap groups. Bone-driven hideable parts shrink their bone so skinned geometry hides cleanly.
- Surface panel (`S`): Inspects color and detail together or separately (detail shown on mid gray). Reads `palette` and `detail` glTF extras from the loaded GLB, lists each role's swatch, triangle share, emission state, and detail texel density, switches color schemes live, highlights hovered roles, shows the role under the pointer, and previews edited swatch colors live with a Send action that opens the composer in Color mode without modifying model files.
- Markup (`M`): Lets the user draw labeled boxes directly on the 3D view and attach the annotated stills and notes straight into the composer message.
- Renders (`2`): Displays images rendered by the agent in a filmstrip with full-size inspection (`Left` / `Right` to step through).
- Checks (`3`): Displays the latest `checks/report.json` grouped by stage, with check renders, an indicator when `model.glb` has changed since the last check, and a button to re-run checks.

## Composer, activity, and reference library

- Activity pane (`]`): Polls `read_3d_model_activity`, showing each run's stage, check feedback, reasoning, and tool steps. Expanding a step fetches full arguments and output on demand via `read_3d_model_tool_call`. Reference images and agent-inspected images open full size. Session cost (`claude`) or token total (`codex`) is summed below the composer.
- Creating models (`N`): Prompts default to the last creation prompt in the workspace. In the app, new models default to 1 draw call and no triangle or screen-size budget unless set under Advanced; edit requests with blank budget fields preserve the model's budgets.
- Stage and session controls: Pick `Shape`, `Rig`, `Color`, or `Detail` (defaulting to the model's last run mode; switching to `Rig`, `Color`, or `Detail` fills its default prompt). After a run completes, a bar above the composer offers the next stage. Follow-up runs resume the model's session unless switched off, changed to another provider, or switched to another stage; fresh sessions inherit the references from the last fresh session.
- All runs launched from the app detach with `origin="app"` so they outlive the server. Active runs can be steered (with images) or cancelled from the composer.
- Reference library: Offers pinned references, workspace models, up to 50 recently used references, pinned folders (browsed in pages or opened in a file dialog), pinned prompts, drag-and-drop or clipboard uploads, and OS file dialogs.

## Model explorer

- Lists models and folders in `Your models` (`[`), toggleable between details rows and preview grids, sorted by name or latest updated.
- Supports inline rename (`F2`), drag-and-drop or cut/paste moves, folder creation, opening folders in the OS file manager, and confirmed deletion (`Delete`, stopping any active run first).
- Models and folders with an active run or in-app check cannot be renamed or moved until it finishes.

## Keyboard shortcuts

Single-key shortcuts act only when focus is outside text inputs, dialogs, menus, and listboxes:

- `F`: Fit the model in view.
- `G`: Toggle grid.
- `W`: Toggle wireframe.
- `D`: Toggle dimensions.
- `R`: Toggle rig overlay and posing panel.
- `S`: Toggle surface (colors, schemes, detail) panel.
- `M`: Toggle markup mode.
- `1`, `2`, `3`: Switch between 3D, Renders, and Checks views.
- `Left`, `Right`: Previous or next render.
- `[`, `]`: Toggle Your models or Activity pane.
- `N`: New model dialog.
- `/`: Focus model search.
- `F2`: Rename selected model or folder.
- `Delete`: Delete selected model or folder.
- `?`: Open keyboard shortcuts list.
- `Esc`: Close dialog or exit markup mode.

## Settings

Theme (`system`, `light`, `dark`), pane and dialog sizes, list views and sort orders, viewport toggles, and per-model appearances are stored globally per user. Settings also list installed agent providers and sign-in status (plus version, updates, startup toggle, skill agents, and provider installation when launched by the [Windows app](../07-windows-app.md)).

See [MCP App reference](../05-mcp-app.md) and [Storage](../06-storage.md).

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

- `app_server` returns an `AppServer` wrapping a low-level MCP SDK `Server`. When `workspace` is omitted, it defaults to the last opened workspace that still exists, or `None` until picked in the app. When started by the Windows app, `app_server` consumes its IPC address from the environment so child processes (such as model agents) cannot reach it.
- `open(port)` starts the browser host and sandbox proxy on `127.0.0.1` in daemon threads (picking a free port when `port` is `None`), records the workspace as opened last, and returns `App` (with `App.url`); calling again returns the already-open `App`. Raises `Modeling3dError` if `port` is in use.
- `close()` stops the browser host and clears unconsumed uploads.
- `app_view` returns the compiled HTML for `ui://modeling-3d/app`. Raises `Modeling3dError` naming the build command when the view is not compiled.

In `modeling_3d.adapters.mcp`:

```python
def run_stdio(workspace: Path | None = None) -> None: ...
```

Runs `app_server(workspace).server` over stdio until the client disconnects, closing any browser host opened via `open_app`. Defaults `workspace` to the current working directory.

## CLI

See [CLI overview](../04-cli.md) for shared conventions and exit codes.

### `app`

Serves the app in a browser page on `127.0.0.1`, prints its URL, and runs until `Ctrl+C` (exits `0`). Runs started in the app continue after stopping.

```bash
modeling-3d app [--port <n>] [--workspace <dir>]
```

- `--port`: Port to bind; chooses a free port when omitted. Exits `1` if the port is in use.
- `--workspace`: Workspace to open; defaults to the last opened workspace.

### `mcp`

Runs the app's MCP server over stdio until the client disconnects. Writes only MCP protocol messages to stdout.

```bash
modeling-3d mcp [--workspace <dir>]
```

- `--workspace`: Workspace to show; defaults to the current working directory.
