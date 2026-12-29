# Contributing to 3D Modeling

## Prerequisites

- [Git](https://git-scm.com/)
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [prek](https://github.com/j178/prek): Install with `uv tool install prek` (upgrade with `uv tool upgrade prek`).
- [Node.js](https://nodejs.org/) 22+ and [pnpm](https://pnpm.io/installation), optional: needed for `app/` and `site/website/`.
- [Rust](https://rustup.rs/), optional: needed for `windows/`.
- [Codex](https://developers.openai.com/codex/auth) or [Claude](https://code.claude.com/docs/en/agent-sdk/quickstart) authentication, optional: needed to run model-backed capabilities or evaluations.

## Setup

1. Clone the repository and enter its root directory.

1. Run the setup script to install the Python environment, precommit hooks, frontend dependencies, Windows app crates, `reference/` clones, and the `site/` worktree for the `website` branch:

   ```bash
   uv run setup-for-dev.py
   ```

   Pass `--no-website` to skip mounting `site/` and installing website dependencies.

Run all commands below from the repository root unless noted otherwise.

## Precommit hooks

```bash
prek install --allow-missing-config
prek run --all-files
```

`--allow-missing-config` lets commits inside the `site/` worktree succeed while keeping all hooks active on `main`.

## Python library

```bash
# Sync environment with lockfile
uv sync --frozen --all-extras --all-groups

# Upgrade dependencies and lockfile
uv sync -U --all-extras --all-groups

# Lint, format (including Markdown code blocks), and type check
uv run ruff check --fix --config pyproject.toml
uv run ruff format --config pyproject.toml
uv run ty check .

# Run tests
uv run pytest
```

The default test run skips slow tests that spawn subprocesses or wait out real timeouts. Run the matching marker whenever you change code it covers:

- `mcp_process`: `adapters/mcp.py`, the `mcp` command, `open_app`, and exposed MCP tools.
- `detached`: `background.py`, `detach.py`, detached run startup in `create.py`, `DetachedRun` in `runs.py`, and app run tools.
- `real_timeout`: Run and agent provider timeout handling.

```bash
uv run pytest -m detached              # one marker
uv run pytest -m ""                    # all tests
uv run pytest -n 0 tests/test_app.py   # single process for debugging
```

Mark any new test that starts a subprocess or waits on wall-clock time with one of these markers, or register a new marker in `pyproject.toml`.

## App frontend

`app/` contains the Vite, React, TypeScript, Tailwind, and Base UI frontend in two compiled outputs vendored into the package so the tool runs without Node.js:

- MCP App view: `mcp_app.html` compiles to `src/modeling_3d/capabilities/app/static/view/mcp_app.html`.
- Browser host and sandbox proxy: `app/host/` compiles to `src/modeling_3d/capabilities/app/static/host/`.

Light and dark design tokens live in `app/src/theme.css` and are mapped to Tailwind in `app/src/index.css`. Precommit hooks (`app-lint`, `app-format`, `app-typecheck`, `app-build`) run through `uv run build-app.py` when `app/` changes and skip cleanly if `pnpm` is unavailable.

```bash
# Install frontend dependencies
pnpm --dir app install --frozen-lockfile

# Run the app server; rebuild the changed side and reload the browser
uv run modeling-3d app --port 5199
pnpm --dir app build        # host page and sandbox
pnpm --dir app build:view   # MCP App view

# Lint, format, and type check
pnpm --dir app check

# Check and build both outputs into the package
uv run build-app.py
```

## Windows app

`windows/` contains the Rust installer and tray app described in [docs/07-windows-app.md](docs/07-windows-app.md).

Format, lint, test, and build `windows/target/release/Modeling3DSetup.exe`:

```bash
uv run build-windows.py
```

Use `--sandbox` to test installation and updates without touching the real install. Sandbox registry entries go to `HKCU\Software\Modeling3DSandbox`, while the `uv` cache and Python runtimes are shared.

```powershell
# Open setup UI
windows\target\release\Modeling3DSetup.exe --sandbox temp\windows-sandbox

# Non-interactive install (`| Out-Host` waits for exit and prints output)
windows\target\release\Modeling3DSetup.exe --sandbox temp\windows-sandbox --install --workspace temp\windows-sandbox\workspace --desktop-shortcut | Out-Host

# Launch tray app
temp\windows-sandbox\install\Modeling3D.exe --sandbox temp\windows-sandbox

# Uninstall
windows\target\release\Modeling3DSetup.exe --sandbox temp\windows-sandbox --uninstall --quiet | Out-Host
```

To test updates in a sandbox, set `MODELING_3D_SANDBOX_RELEASE` to an HTTP endpoint returning GitHub's latest release JSON payload.

VS Code launch configurations are provided for `Windows app (sandbox)` and `Windows app tray (sandbox)`.

## Website and evaluations

The website (`site/website/`) and evaluations (`site/evaluations/`) live on the orphan `website` branch rather than `main`, keeping large evaluation binaries and website assets out of tool installs. Locally, `website` is mounted as a gitignored worktree at `site/`.

`uv run setup-for-dev.py` mounts `site/` by default. To mount it manually:

```bash
git fetch origin website:website
git worktree add site website
```

### Website

`site/website/` is the standalone [Astro](https://docs.astro.build) site for GitHub Pages. Use its npm scripts rather than invoking `astro` directly:

```bash
pnpm --dir site/website install --frozen-lockfile

# Serve locally at http://localhost:4321/3d-modeling-smart-tool/
pnpm --dir site/website dev

# Build to site/website/dist/ and preview
pnpm --dir site/website build
pnpm --dir site/website preview
```

Pushing to the `website` branch builds and deploys `website/dist/` via `site/.github/workflows/website.yml` (with GitHub Pages source set to GitHub Actions and `website` allowed in the `github-pages` environment). The workflow can also be triggered manually from the GitHub Actions tab.

### Evaluations

Task definitions live in `site/evaluations/tasks/` with reference images and seed models in `site/evaluations/tasks/assets/`. Run a task from the repository root so `uv` uses `main`'s environment and package:

```bash
uv run site/evaluations/run.py 01-asphalt-super-late-model --model gpt-6.3-astra --reasoning-effort low
```

Each task executes in a fresh temporary directory and writes its output to `site/evaluations/results/<task>/<model>-<effort>/` (`result.json`, `model.py`, the final `model.glb` and `model-detail.png`, and gitignored intermediate stage outputs under `stages/`).
Agent renders are omitted so models can be compared under uniform lighting and camera angles. Re-running the same task, model, and effort replaces the previous result.

Commit and push website or evaluation changes from inside `site/` so they go to the `website` branch:

```bash
git -C site status
git -C site add .
git -C site commit -m "update evaluations"
git -C site push origin website
```

## Conformance

Run the [Amplifier Smart Tool conformance kit](https://github.com/microsoft/amplifier-smart-tools/tree/main/conformance) against this repository:

```bash
uv run -- uv run --no-project https://raw.githubusercontent.com/microsoft/amplifier-smart-tools/main/conformance/run.py .
```

## Releases

Publishing a release is triggered by a version bump on `main`:

1. Bump the version in `pyproject.toml` and `uv.lock`:

   ```bash
   uv version --bump patch
   ```

1. Set the matching version in `src/modeling_3d/SMART_TOOL.md` and `skills/modeling-3d/SKILL.md`.
1. Run `prek run --all-files` and `uv run pytest`, then commit and push to `main`.

The Release workflow verifies `uv.lock` and the vendored app build, builds `Modeling3DSetup.exe`, and publishes the `v<version>` release. Installed Windows apps detect updates within a day.

## References and dependencies

- `reference/` holds gitignored reference clones managed by `uv run setup-for-dev.py`.
- `.agents/skills/dependency-update/SKILL.md` documents the procedure for updating Python, frontend, Rust, and workflow dependencies.
