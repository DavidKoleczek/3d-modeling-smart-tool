# Getting started

Install 3D Modeling, verify your agent providers, and open the app or create a first 3D model.

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Node.js](https://nodejs.org/), for installing the Agent Skill with `npx skills`
- For model-backed capabilities, at least one agent provider:
  - `codex`: the [Codex CLI](https://github.com/openai/codex) signed in with ChatGPT or an API key. See [authentication](https://developers.openai.com/codex/auth).
  - `claude`: `ANTHROPIC_API_KEY` or another supported [Claude Agent SDK authentication](https://code.claude.com/docs/en/agent-sdk/quickstart) method.

No local Blender installation is required. Generated `model.py` scripts download Blender as a Python module (`bpy`) through `uv` on the first build (about 340 MB). Deterministic capabilities (listing, organizing, checking mesh metrics, and serving the app) need no agent provider.

## Install

On Windows, the [Windows app](07-windows-app.md) installs everything below.

1. Install the CLI with the agent provider extras you want (`all`, `codex`, or `claude`), or with no extra for deterministic features only:

   ```bash
   uv tool install "modeling-3d[all] @ git+https://github.com/DavidKoleczek/3d-modeling-smart-tool"
   ```

1. Optionally install the Agent Skill so coding agents know how to drive the tool:

   ```bash
   npx skills add DavidKoleczek/3d-modeling-smart-tool
   ```

1. To use 3D Modeling as a Python library in a project, add it as a dependency:

   ```bash
   uv add "modeling-3d[all] @ git+https://github.com/DavidKoleczek/3d-modeling-smart-tool"
   ```

## Check agent providers

Verify which agent providers are installed and signed in:

```bash
modeling-3d list-agent-providers
```

Each installed agent provider ships its own runtime and reads credentials from where Codex or Claude Code stores them. See [Providers](features/providers.md) for provider selection and model options.

## Open the app

Start the app in a browser from any directory:

```bash
modeling-3d app --workspace /path/to/project
```

Omit `--workspace` to reopen the last workspace, or pick one inside the app. See [App](features/app.md) for serving the app in the background or over stdio as an MCP App.

## Create a 3D model

Run `create-3d-model` from your project's top-level directory. An agent writes `model.py`, builds `model.glb`, renders views, checks the result against budgets, and saves everything in `.modeling-3d/<name>/`:

```bash
modeling-3d create-3d-model "A low poly brown bear" --name bear
```

Pass `--reference` to attach concept images or existing models, and pass `--max-triangles`, `--max-draw-calls`, and `--screen-size` to set budgets for the target use.

Once the shape looks right, advance through the remaining stages as needed:

```bash
modeling-3d rig-3d-model --name bear
modeling-3d color-3d-model --name bear
modeling-3d detail-3d-model --name bear
modeling-3d check-3d-model --name bear
```

## Next steps

- Learn how projects store models and `.gitignore` rules in [Workspaces](features/workspaces.md).
- Explore the four-stage [Modeling workflow](features/modeling.md) and [Checks](features/checks.md).
- Browse the [CLI overview](04-cli.md) or [Library overview](03-library.md).
