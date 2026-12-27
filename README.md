<h1 align="center">3D Modeling Smart Tool</h1>

<p align="center">Describe a 3D model. Watch it get built. Point at what to change.</p>

https://github.com/user-attachments/assets/f14b810a-2bac-4d3e-ab58-33be142ec987

3D Modeling is a [Smart Tool](https://github.com/microsoft/amplifier-smart-tools) that creates and edits 3D models.
Drive it from a coding agent like Codex or Claude Code, or directly through the bundled app.

## Quickstart

1. Ask your agent:

   > Go to https://github.com/DavidKoleczek/3d-modeling-smart-tool and install it.

   On Windows, you can install the [desktop app](https://github.com/DavidKoleczek/3d-modeling-smart-tool/releases/latest) instead. Make sure at least one agent provider is signed in: [Codex](https://developers.openai.com/codex/auth) or [Claude](https://code.claude.com/docs/en/agent-sdk/quickstart) (see [Installation](#installation) for details).

   If your agent renders [MCP Apps](https://github.com/modelcontextprotocol/ext-apps), it also registers `modeling-3d mcp` so the app opens inline.

1. Start your agent in your project's top-level directory and ask for a model:

   > Open the 3D modeling app and make a low poly brown bear like bear.png.

   > Rig the delivery truck so the tailgate swings down 90 degrees, then color it and add surface detail.

   > Check the bear against a 2,000 triangle budget and make the ears rounder.

## How it works

Every command works in a workspace (the top-level directory of your project) and keeps models in `.modeling-3d/`.
A generated `.modeling-3d/.gitignore` ignores binaries, renders, and run logs while letting you opt in reproducible model sources (`model.py`, `model.json`). An optional `.modeling-3d/AGENTS.md` sets project-wide modeling guidance.

- Four-stage workflow: Agents build and edit models as Blender scripts (`model.py`) in four explicit stages: `create-3d-model` (shape), `rig-3d-model` (pivots, motions, skeletons, markers), `color-3d-model` (role-based palette and color schemes), and `detail-3d-model` (grayscale surface detail). Scripts install Blender (`bpy`) automatically through `uv`, so no local Blender installation is needed.
- Checks: `check-3d-model` measures triangle counts, draw calls, curve accuracy, buried faces, motion sweeps, palettes, and detail UVs against your budgets, with renders at your target on-screen sizes.
- App: Inspect models in 3D, pose rigs, preview color schemes and surface detail, draw markup boxes to point at what to change, and steer or launch runs live. It runs in a browser, inline in hosts that render [MCP Apps](https://github.com/modelcontextprotocol/ext-apps), or from the Windows system tray, and stays in sync with any agent or CLI command.

## Command line

Launch the app from any directory:

```bash
# Serve the app in your browser (reopens the last workspace, or pass --workspace <dir>)
modeling-3d app

# Serve the app over stdio for an MCP App host (see modeling-3d mcp --help)
modeling-3d mcp
```

Workspace commands (default to the current directory, or pass `--workspace <dir>`):

```bash
# Build within triangle, draw call, and on-screen size budgets
modeling-3d create-3d-model "A delivery truck" --name truck --max-triangles 2000 --max-draw-calls 2 --screen-size 40-240

# Steer or cancel an active run from another shell
modeling-3d steer-3d-model --name bear --message "Make the ears rounder"
modeling-3d cancel-3d-model --name bear

# Advance a built model through rig, color, and surface detail
modeling-3d rig-3d-model --name truck
modeling-3d color-3d-model --name truck
modeling-3d detail-3d-model --name truck

# Measure a model against its budgets and workflow rules
modeling-3d check-3d-model --name truck

# List models in the workspace or read a model's activity
modeling-3d list-3d-models
modeling-3d read-3d-model-activity --name bear
```

Run `modeling-3d -h` for every command, or `modeling-3d <command> --help` for full usage.
Every capability except `mcp` is also available in Python through `modeling_3d.lib`.

## Installation

### Windows app

Download [Modeling3DSetup.exe](https://github.com/DavidKoleczek/3d-modeling-smart-tool/releases/latest) to install the tool, the skill, and a tray app with automatic update checks. See [Windows app](docs/07-windows-app.md).

### Manual install

Prerequisites:

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Node.js](https://nodejs.org/), for the `npx skills` commands
- For model-backed capabilities, at least one agent provider:
  - `codex`: the [Codex CLI](https://github.com/openai/codex) signed in with ChatGPT or an API key. See [authentication](https://developers.openai.com/codex/auth).
  - `claude`: `ANTHROPIC_API_KEY`, or another supported [Claude Agent SDK authentication](https://code.claude.com/docs/en/agent-sdk/quickstart) method.

Building models needs no local Blender installation. Listing, organizing, mesh checks, and serving the app need no agent provider.

Install the Agent Skill and the CLI:

```bash
# Install the Agent Skill so your coding agent knows how to use it
npx skills add DavidKoleczek/3d-modeling-smart-tool

# Install the CLI with both agent providers (or [codex], [claude], or no extra)
uv tool install "modeling-3d[all] @ git+https://github.com/DavidKoleczek/3d-modeling-smart-tool"

# Check provider installation and sign-in status
modeling-3d list-agent-providers
```

If your agent renders [MCP Apps](https://github.com/modelcontextprotocol/ext-apps), register `modeling-3d mcp` as an MCP server (`modeling-3d mcp --help` has the configuration).
Optionally install the Smart Tools skill so your agent knows about Smart Tools: `npx skills add microsoft/amplifier-smart-tools`.

### Python library

```bash
uv add "modeling-3d[all] @ git+https://github.com/DavidKoleczek/3d-modeling-smart-tool"
```

### Update and uninstall

The Windows app updates from its tray icon or settings, and uninstalls from Windows installed apps. Otherwise:

```bash
# Update
npx skills update modeling-3d   # add -g for global installs
uv tool upgrade modeling-3d

# Uninstall
npx skills remove modeling-3d   # add -g for global installs
uv tool uninstall modeling-3d
claude mcp remove modeling-3d   # or: codex mcp remove modeling-3d
```

## Documentation

- [Documentation index](docs/01-index.md): All guides, feature pages, and references.
- [Getting started](docs/02-getting-started.md): Walkthrough from install to your first 3D model.
- [CLI overview](docs/04-cli.md): Flags, exit codes, and full command directory.
- [Library overview](docs/03-library.md): Python API conventions and function directory.
- [Windows app](docs/07-windows-app.md): Desktop installer, tray icon, and updates.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup and test commands.

## License

[MIT](LICENSE).
