<h1 align="center">3D Modeling Smart Tool</h1>

<p align="center">Describe a 3D model. Watch it get built. Point at what to change.</p>

<p align="center">
  <a href="https://davidkoleczek.github.io/3d-modeling-smart-tool/">Website</a> |
  <a href="https://davidkoleczek.github.io/3d-modeling-smart-tool/evals/">Evaluations</a> |
  <a href="docs/01-index.md">Documentation</a> |
  <a href="https://github.com/DavidKoleczek/3d-modeling-smart-tool/releases/latest">Releases</a>
</p>

https://github.com/user-attachments/assets/f14b810a-2bac-4d3e-ab58-33be142ec987

3D Modeling is a [Smart Tool](https://github.com/microsoft/amplifier-smart-tools) for creating and editing 3D models. Drive it from a coding agent like Codex or Claude Code, from the command line, from Python, or through the bundled app.

## Quickstart

1. Ask your agent:

   > Go to https://github.com/DavidKoleczek/3d-modeling-smart-tool and install it.

   On Windows, you can install the [desktop app](https://github.com/DavidKoleczek/3d-modeling-smart-tool/releases/latest) instead. Make sure [Codex](https://developers.openai.com/codex/auth) or [Claude](https://code.claude.com/docs/en/agent-sdk/quickstart) is signed in.

1. Start your agent in your project directory and ask for a model:

   > Open the 3D modeling app and make a low poly brown bear like bear.png.

   > Rig the delivery truck so the tailgate swings down 90 degrees, then color it and add surface detail.

   > Check the bear against a 2,000 triangle budget and make the ears rounder.

## Features

- Four-stage workflow: Separate commands for shape (`create-3d-model`), rigging (`rig-3d-model`), role-based palettes (`color-3d-model`), and surface detail (`detail-3d-model`).
- Reproducible Blender scripts: Agents write `model.py` scripts that install `bpy` through `uv`, so no local Blender installation is needed.
- Budget and workflow checks: `check-3d-model` measures triangle counts, draw calls, curve accuracy, buried faces, motion sweeps, palettes, and detail UVs with renders at target on-screen sizes.
- Interactive app: Inspect models in 3D, pose rigs, preview color schemes and detail, draw markup boxes to point at changes, and steer or start runs live. Runs in a browser, inline in [MCP Apps](https://github.com/modelcontextprotocol/ext-apps) hosts, or from the Windows tray.
- Project workspaces: Models live in `.modeling-3d/` so your models stay consistent.

## Usage

Start the app from any directory:

```bash
# Open the app in a browser (reopens the last workspace, or pass --workspace <dir>)
modeling-3d app

# Run the MCP server over stdio for an MCP Apps host (see modeling-3d mcp --help)
modeling-3d mcp
```

Run workspace commands from your project root (or pass `--workspace <dir>`):

```bash
# Create a model with budgets
modeling-3d create-3d-model "A delivery truck" --name truck --max-triangles 2000 --max-draw-calls 2 --screen-size 40-240

# Steer or cancel an active run
modeling-3d steer-3d-model --name truck --message "Make the cab taller"
modeling-3d cancel-3d-model --name truck

# Rig, color, detail, and check a model
modeling-3d rig-3d-model --name truck
modeling-3d color-3d-model --name truck
modeling-3d detail-3d-model --name truck
modeling-3d check-3d-model --name truck

# List models or inspect run activity
modeling-3d list-3d-models
modeling-3d read-3d-model-activity --name truck
```

Run `modeling-3d -h` for all commands, or `modeling-3d <command> --help` for full usage. Every capability except `mcp` is also available in Python through `modeling_3d.lib`.

## Installation

### Windows app

Download [Modeling3DSetup.exe](https://github.com/DavidKoleczek/3d-modeling-smart-tool/releases/latest) to install the CLI, Agent Skill, and tray app with automatic update checks. See [Windows app](docs/07-windows-app.md).

### Manual install

Prerequisites:

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Node.js](https://nodejs.org/), for installing the Agent Skill via `npx skills`
- For model-backed commands, [Codex](https://developers.openai.com/codex/auth) or [Claude](https://code.claude.com/docs/en/agent-sdk/quickstart) authentication

Listing, organizing, checks, and the app require no agent provider.

```bash
# Install the Agent Skill
npx skills add DavidKoleczek/3d-modeling-smart-tool

# Install the CLI with both providers (or [codex], [claude], or no extra)
uv tool install "modeling-3d[all] @ git+https://github.com/DavidKoleczek/3d-modeling-smart-tool"

# Verify provider installation and sign-in
modeling-3d list-agent-providers
```

For hosts that render [MCP Apps](https://github.com/modelcontextprotocol/ext-apps), register `modeling-3d mcp` (see `modeling-3d mcp --help`).

### Python library

```bash
uv add "modeling-3d[all] @ git+https://github.com/DavidKoleczek/3d-modeling-smart-tool"
```

### Update and uninstall

The Windows app updates from its tray menu or settings and uninstalls from Windows installed apps. For manual installs:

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

- [Documentation index](docs/01-index.md): All guides and reference pages.
- [Getting started](docs/02-getting-started.md): Install and create a first model.
- [CLI overview](docs/04-cli.md): Shared flags, exit codes, and command directory.
- [Library overview](docs/03-library.md): Python API conventions and function directory.
- [Windows app](docs/07-windows-app.md): Desktop installer, tray app, and updates.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE).
