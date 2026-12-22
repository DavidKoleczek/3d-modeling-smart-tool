`create-3d-model` has an agent create a 3D model, or change one, as a Blender script. The agent
writes `model.py`, builds `model.glb` with it, renders the result, looks at the renders, and fixes
what does not match, until it is done. Every model has a name, unique in its workspace. Naming a
model that exists changes it; any other name creates a new model.

This is the shape of the model, built from named parts, with no materials unless the request asks
for them, and small marks such as screws and seams left to its surface detail. Rigging it to move,
coloring it by role, and painting its surface detail are stages of their own, `rig-3d-model`,
`color-3d-model`, and `detail-3d-model`, which a run never moves on to by itself. Changing the
shape of a rigged, colored, or detailed model keeps its rig, colors, and detail working.

The agent has `check-3d-model` as a skill and is told to check the model before it finishes. If it
finishes without a check of the `model.glb` it left, the run checks it once and sends it the
report to act on, as a `checked` event.

The agent runs in the workspace, the top-level directory of the user's project: it reads the
project's docs, conventions, and assets for context, and writes only in the model's directory.
An `AGENTS.md` in the workspace's `.modeling-3d` is the project's guidance for every model there,
such as which way models face, their roles and palette, and the budgets for each kind of model. A
fresh session is told to read it, and the request decides over it.

A models directory the tool makes gets a `.gitignore` of its own, which commits only `AGENTS.md`
and each opted-in model's `model.json`, `model.py`, `validate.py`, and `README.md`. Opt a model
in with a line like `!/bear/` in it, or `!/animals/bear/` for one in a folder, after the lines the tool
keeps there for the folder. A directory that already holds models is left as it is.

Blender comes from PyPI through uv, so no Blender install is needed. The first build downloads it,
about 340 MB, into uv's cache. Building runs on Windows, Linux x64, and macOS on Apple silicon.

A run takes minutes. Start it in the background, follow its output, and steer it from another
shell with `steer-3d-model`. Stop it with `cancel-3d-model`, or Ctrl+C in its own terminal.
For a run that should go on by itself, such as one the person follows in the app, pass
`--detach`: it prints the `started` event and returns once the agent runs, and the run goes on in
a process of its own. Follow it with `read-3d-model-activity`.

The person may have changed or steered a model in the app. Read its activity with
`read-3d-model-activity --name <name>` before changing it.

```bash
# a new model, from a description and a reference image
modeling-3d create-3d-model "A low poly brown bear like the image" --name bear --reference bear.png > bear.jsonl &

# a model within budgets, seen from 40 to 240 pixels long
modeling-3d create-3d-model "A delivery truck" --name truck --max-triangles 2000 \
    --max-draw-calls 2 --screen-size 40-240

# a model for an offline render, with no budgets
modeling-3d create-3d-model "A detailed chess set" --name chess --max-triangles none \
    --max-draw-calls none --screen-size none

# a change, in a fresh session that reads its model.py
modeling-3d create-3d-model "Make it a polar bear" --name bear

# a change that continues the session that built it
modeling-3d create-3d-model "Make the snout longer" --name bear --resume-session true

# a change that goes back to an earlier session, by its id
modeling-3d create-3d-model "Put the ears back how they were" --name bear --resume-session 5f0e...

# a cub from the bear's files, left running on its own
modeling-3d create-3d-model "A cub like this bear" --name cub --detach \
    --reference .modeling-3d/bear/model.py --reference .modeling-3d/bear/renders/front.png
```

```python
from pathlib import Path

from modeling_3d.lib import create_3d_model

run = await create_3d_model("A low poly brown bear like the image", name="bear", references=[Path("bear.png")])
async for event in run.events():
    print(event.kind, event.text)
await run.steer("Make the ears rounder.")  # while it runs
result = await run.result()
result.status, result.directory, result.files
```

To open a model in Blender, run its `model.py` with `--blend <path>`, or import `model.glb`.
`modeling-3d add-blender-to-path` makes an installed Blender a `blender` command.

## Changing a model

Name a model that exists, ignoring case, to change it. To make a new model instead, choose a
name no model has; `list-3d-models` lists the names taken.

A change starts a fresh agent session. It reads `model.py`, which holds the whole model as named
parts, so it loses only the conversation, and starts from a small context instead of one full of
earlier renders.

`--resume-session` continues a session instead, so the agent keeps the conversation:

- `true`: the last one. Use it for a follow-up soon after the last run, when the request refers
  back to the conversation ("put the ears back how they were"), or when the last run was cut short.
  A model without a session changes in a fresh one.
- A session id: an earlier session of the model, to go back to what it knew then. Each run's
  session is its `session_id` in the model's `runs.json`; `read-3d-model-activity --name <name>`
  gives it on each request, beside that request's prompt, and `list-3d-models` gives the one
  `true` continues as `last_session`, and whether it can go on here as `resumable`.

A continued session runs on the agent provider that made it, with any of its models; a fresh
one can use any. A session that last rigged the model can go on shaping it, and is told this
mode's instructions as it does.

A continued session already has what earlier requests gave it, so it is sent only what is set in this call: the prompt, any new references, and any budgets passed. Leave the budgets out unless you want them to change.

## Budgets

Every model is built to budgets, which the agent checks the model against and reports on:

- `--max-triangles N`: the most triangles.
- `--max-draw-calls N`: the most draw calls, one for each material on each mesh object.
- `--screen-size SMALLEST-LARGEST`: the smallest and largest the model is on screen, in pixels
  along its longest side at 1080p, such as `40-240`. It sets how small detail can be and how many
  sides round parts need.

Choose numbers that make sense for the task at hand: what the model is, how much of the screen
it takes, and how many others like it are drawn at once. Work the screen size out from how the
project shows the model: smallest from its farthest camera, largest from its closest view, such
as a thumbnail or a close-up. Look for budgets in the project's guidance and docs first,
such as an `AGENTS.md` in the models directory. A new model given none gets general defaults,
which are unlikely to fit it.

Pass `none` for no budget, such as all three for a model not meant for a real-time renderer.
With no budgets at all, the agent gets no budget instructions. A change keeps the model's
budgets when they are left out, and `none` removes one.

## Arguments

- `PROMPT`: what to build, or what to change.
- `--name NAME`: required. The model's name, which its directory takes. A model by that name in
  the workspace is changed; any other name creates one. Letters, digits, `.`, `_`, and `-`, starting
  with a letter or digit. One in a folder has the folder first, such as `animals/bear`, and a folder
  that is not there is made.
- `--workspace DIR`: the top-level directory of the project, where the agent runs and whose
  `.modeling-3d` holds the models; the working directory when omitted.
- `--reference PATH`: a file or folder to work from, repeatable: an image, a model, another
  model's `model.py`, `model.glb`, or render, or a folder of them. Each is copied into the model's
  `references/`, a folder whole but for its hidden folders, `node_modules`, and `__pycache__`, and
  images are also shown to the agent with the prompt.
- `--max-triangles N|none`, `--max-draw-calls N|none`, `--screen-size SMALLEST-LARGEST|none`:
  the model's budgets. See Budgets.
- `--resume-session S`: for a model that exists, `false` (the default) for a fresh session, `true`
  to continue its last one, or the id of one of its sessions. See Changing a model.
- `--agent-provider P`: `codex` or `claude`. All four modes default to `codex` when installed,
  otherwise `claude`. Continuing a session uses its own agent provider.
- `--model M`: the agent provider's default when omitted, `gpt-6.3-astra` for `codex` and
  `claude-opus-5-6` for `claude`. `list-intelligence-models` lists the ones to pick from.
- `--reasoning-effort E`: `low`, `medium`, `high`, `xhigh` (the default), or `max`. Codex
  models also take `ultra`, and `gpt-6.3-astra` takes `persistent` for long tasks.
  `list-intelligence-models` lists each model's efforts.
- `--timeout-seconds N`: stop the run after this many seconds, a positive whole number.
  Omit it for no time limit. A stopped run's session can still be resumed.
- `--detach`: run in a process of its own, which outlives this command, and exit once the agent
  runs.

Run from Claude Code, the request is recorded as from `claude-code:<session id>`, from
`CLAUDE_CODE_SESSION_ID`, so the model's activity shows which session asked.

## Result

One JSON line per event on stdout. `kind` is one of:

- `started`: the request in `data`, with `mode` `shape`
- `agent`: one message from the agent, as its provider gave it, with the provider's name for it in
  `text`
- `steered`
- `checked`: the report of the check sent to the agent as it finished, in `text`, and in `data`
  where it is kept, or the `error` that stopped it
- `finished`
- `failed`

The last line is `finished` or `failed`. Its `data` is the result: `status` (`done`, `failed`,
`cancelled`, or `timed-out`), `directory`, `files`, the agent's final message in `text`, `error`,
`session_id`, and in `next` the command that goes on changing the model. Exits 0 when `status` is
`done`, otherwise 1. With `--detach`, the one line is `started`, whose `data` holds the request,
and it exits 0.

The model's directory, `<workspace>/.modeling-3d/<name>/`:

```
model.json        marks it as a model made by modeling-3d
runs.json         every run, its status, process, and session; not committed
model.py          the Blender script, with inline dependencies; `uv run --script model.py` rebuilds everything
model.py.lock     the locked dependencies
model.glb         the model
renders/          the renders the agent looked at
references/       the references given
sessions/         a copy of each agent session, which a resume can also start from
runs/<run id>/    events.jsonl, the same events as stdout; process.log, what a detached run's process printed
```
