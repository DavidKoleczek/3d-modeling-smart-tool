# Getting started

Install 3D Modeling, verify your agent provider, and create a first 3D model.

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Node.js](https://nodejs.org/), for installing the Agent Skill via `npx skills`
- For model-backed commands, at least one agent provider:
  - `codex`: [Codex CLI](https://github.com/openai/codex) signed in with ChatGPT or an API key ([auth docs](https://developers.openai.com/codex/auth))
  - `claude`: `ANTHROPIC_API_KEY` or another supported [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/quickstart) authentication method

No local Blender installation is needed. Generated `model.py` scripts install Blender (`bpy`) through `uv` on first build (about 340 MB). Deterministic commands (listing, organizing, checks, and the app) need no agent provider.

## Install

On Windows, the [Windows app](07-windows-app.md) installs everything below.

1. Install the CLI with the provider extras you want (`all`, `codex`, `claude`, or no extra for deterministic commands only):

   ```bash
   uv tool install "modeling-3d[all] @ git+https://github.com/DavidKoleczek/3d-modeling-smart-tool"
   ```

1. Install the Agent Skill so coding agents know how to drive the tool:

   ```bash
   npx skills add DavidKoleczek/3d-modeling-smart-tool
   ```

1. To use the Python library in a project, add it as a dependency:

   ```bash
   uv add "modeling-3d[all] @ git+https://github.com/DavidKoleczek/3d-modeling-smart-tool"
   ```

## Check agent providers

```bash
modeling-3d list-agent-providers
```

See [Providers](features/providers.md) for provider selection, model IDs, and reasoning efforts.

## Open the app

```bash
modeling-3d app --workspace /path/to/project
```

Omit `--workspace` to reopen the last workspace or pick one in the app. See [App](features/app.md) for MCP App setup and shortcuts.

## Create a 3D model

Run `create-3d-model` from your project root. The agent writes `model.py`, exports `model.glb`, renders previews, runs checks, and saves everything in `.modeling-3d/<name>/`:

```bash
modeling-3d create-3d-model "A low poly brown bear" --name bear
```

Use `--reference` to pass concept art or existing models, and `--max-triangles`, `--max-draw-calls`, and `--screen-size` to set budgets.

Once the shape is ready, run the remaining stages as needed:

```bash
modeling-3d rig-3d-model --name bear
modeling-3d color-3d-model --name bear
modeling-3d detail-3d-model --name bear
modeling-3d check-3d-model --name bear
```

## Next steps

- [Workspaces](features/workspaces.md): `.modeling-3d/` layout, `.gitignore`, and project guidance.
- [Modeling workflow](features/modeling.md): Stages, budgets, sessions, and steering.
- [CLI overview](04-cli.md) and [Library overview](03-library.md): Full command and API directories.
