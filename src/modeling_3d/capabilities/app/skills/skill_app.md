`app` serves the app, named 3D Modeling, in a browser page on this machine, prints its URL, and keeps serving until interrupted. Only this machine can reach it.

The app opens on the workspace opened last, or asks for one: the workspaces opened in it, newest
first, and the platform's folder dialog, to open a folder or to make a new one. The top bar names
the workspace, and clicking it switches to another. Runs go on whatever it shows. The workspaces
opened, the last 20, are kept in `app-workspaces.json` beside the settings.

It shows the models in one workspace as a file manager does, in the folders they are in, each folder
by name or the latest changed first: as details, each with a small render, its state, its stage, and
when it was last updated, or as a grid of renders. It opens on the model viewed last and renders it
in 3D, with a grid, mesh edges, and dimension lines in meters to switch on, or shows the renders the
agent made of it, in a strip with the one picked large below. It reloads the model each time a run
rebuilds its GLB. `view-3d-model` from another shell brings a model up in it. Beside the model is
its activity: each request and steering message with who sent it, what the agent said and did, and
how each run ended. Each step opens to the call in full, as `read-3d-model-tool-call` gives it. The
agent's reasoning and the calls it is still writing out, such as a long file, show as they happen,
and reasoning opens to its summary once done. Reference images and the images the agent looked at
open large. Under the composer is the model's folder, which opens in the person's file manager, and
what its agents have cost or used in tokens in all, as of the end of each turn.

The person works there without an agent session. New model starts one from a prompt and
references: files, folders, and models in the workspace. With a model in view, what they write
asks for a change, continuing the model's session unless they switch that off or pick a model of
another agent provider, or steers the run working on it, which Stop ends.
Both pick the AI model and reasoning effort the next run uses, from those
`list-intelligence-models` offers, starting on the mode's default. The app remembers the pick for
each mode in the workspace in `.app-state/app.json` beside the models; a pick made while a run works applies to the next one.
Runs started there go on after the app stops. Nothing done in the app is sent to an agent
session; a session sees it with `read-3d-model-activity`.
Models and folders are dragged into folders, or cut and pasted, renamed in place, and deleted once
the person confirms it, from a right click or the keys a file manager has, as `rename-3d-model`,
`move-folder`, `delete-3d-model`, and `delete-folder` do. Moving or renaming one waits for a run on it
to be stopped; Delete stops it.

Under Advanced, New model starts with one draw call and no triangle or screen size budget.
For a change, empty fields keep the model's budgets.

New model starts from the last prompt a model was created from there, and picks references with a
click from a library: what the person pinned, the models in the workspace, the last 50 files and
folders sent from there or given to its models, and pinned folders, each of which shows the files in
it and in the folders in it, or opens the platform's file dialog in it. Prompts can be pinned too,
and show as buttons under the prompt. When a change turns to a fresh agent session, by its mode or
Continue session, the references the last fresh session started with are put in again. Pins, what
was used, and the folders of models closed in the list are kept for the workspace alone, in
`.modeling-3d/.app-state/app.json`, with dropped or pasted files that are pinned copied into
`.modeling-3d/.app-state/pins/`. The steps opened or closed in each model's activity are kept for
the workspace too, in `.modeling-3d/.app-state/steps.json`.

How the person set the app up, its theme, pane and dialog sizes, how the lists show and are ordered,
and viewport tools, is theirs in every workspace, kept in `app-settings.json` in their config
directory: `%APPDATA%\modeling-3d` on Windows, `~/Library/Application Support/modeling-3d` on macOS,
and `$XDG_CONFIG_HOME/modeling-3d` or `~/.config/modeling-3d` on Linux. The app's Settings shows
that folder, the workspace, and its `.modeling-3d`, and opens each in the file manager.

When the app stops, an open page says that it is not running, and keeps what the person changes in
it. It goes on by itself once the app runs on the same port again, so pass `--port` to have a page
outlast a restart.

The app's view is an MCP App. The page hosts it the way Claude or VS Code would inline, for
agents that cannot. `mcp`'s `open_app` tool serves the same app from inside a session.

```bash
# the workspace opened last, on a free port; prints the URL, then blocks until Ctrl+C
modeling-3d app

# another project's, on a fixed port so a bookmark keeps working
modeling-3d app --workspace ~/projects/garden --port 8788
```

```python
from pathlib import Path

from modeling_3d.lib import app_server, app_view

app = app_server(Path("~/projects/garden").expanduser())
app.open().url  # the browser host page, which reaches app.server at its own /mcp
app.close()
app_view()  # the view's HTML, the MCP App resource
```

`open` returns once the page is listening, so the URL answers at once, and serves from daemon
threads until `close` or the process exits.

## Arguments

- `--port N`: the port to bind on `127.0.0.1`. A free one is chosen when omitted.
- `--workspace DIR`: the top-level directory of the project, whose `.modeling-3d` holds the
  models to show; the one opened last when omitted, or none until the person picks one.

## Result

The URL on stdout, `http://127.0.0.1:<port>`, then nothing more while it serves. Uvicorn writes
only warnings and errors to stderr.
