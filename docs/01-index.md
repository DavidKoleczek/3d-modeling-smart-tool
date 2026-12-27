# Documentation

Documentation for 3D Modeling, a 3D model creation and editing workspace exposed as a Python library, CLI, and MCP App.

- [Vision](00-vision.md): What 3D Modeling is, its goals, and its principles.
- [Getting started](02-getting-started.md): Install the tool, check agent providers, open the app, and create a first 3D model.

## Features

Each feature page covers behavior, Python library API, and CLI commands for that area.

- [Modeling workflow](features/modeling.md): Creating, shaping, rigging, coloring, and detailing 3D models, budgets, sessions, references, steering, cancelling, and activity.
- [Checks](features/checks.md): Measuring models against budgets and workflow rules, and the glTF custom property contracts for motions, palettes, and surface detail.
- [App](features/app.md): Browser and MCP App views, 3D viewport, appearance presets, rig and surface inspection, markup, composer, reference library, and keyboard shortcuts.
- [Model management](features/model-management.md): Listing, viewing, renaming, moving, and deleting models, and organizing folders.
- [Workspaces](features/workspaces.md): How projects store models in `.modeling-3d/`, `.gitignore` opt-in rules, project `AGENTS.md` guidance, Blender builds, and Blender on `PATH`.
- [Providers](features/providers.md): Agent providers (Codex and Claude), the `Intelligence` protocol, intelligence models, and reasoning efforts.

## Interfaces and internals

- [Library overview](03-library.md): Python conventions (`modeling_3d.lib`), error handling, function directory, and manifest/skill helpers.
- [CLI overview](04-cli.md): Help, version, shared flags, output conventions, exit codes, and command directory.
- [MCP App reference](05-mcp-app.md): The app's MCP server tools, view-only tools, model and reference resources, and error reasons.
- [Storage](06-storage.md): Every file and directory written in a workspace, user config, state, and temp folders.
- [Windows app](07-windows-app.md): The installer, the tray icon, updates, and command-line setup.

## Development

- [Contributing](../CONTRIBUTING.md): Development setup, test markers, frontend and Windows app builds, releases, and conformance checks.
