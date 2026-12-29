import type { APIRoute } from "astro";
import {
  AMPLIFIER_SMART_TOOLS_URL,
  DOCS_URL,
  RELEASES_URL,
  REPO_URL,
  SEO_DESCRIPTION,
  SITE_NAME,
  absoluteUrl,
} from "../lib/site";

export const GET: APIRoute = ({ site }) => {
  const siteUrl = absoluteUrl("", site);
  const evalsUrl = absoluteUrl("evals/", site);
  const docsBase = `${REPO_URL}/blob/main/docs`;

  const body = `# ${SITE_NAME}

> ${SEO_DESCRIPTION}

3D Modeling is an open-source (MIT) [Amplifier Smart Tool](${AMPLIFIER_SMART_TOOLS_URL}) for creating and editing 3D models with coding agents. Models are built as reproducible Blender Python scripts (\`model.py\`) inside a project's \`.modeling-3d/\` workspace and inspected or steered in an interactive 3D app.

- Website: ${siteUrl}
- Evaluations (studio renders and interactive 3D models): ${evalsUrl}
- Repository: ${REPO_URL}
- Documentation index: ${DOCS_URL}
- Latest releases (including Windows installer): ${RELEASES_URL}

## Core capabilities

- Four-stage modeling workflow: Separate commands for shape (\`create-3d-model\`), rigging (\`rig-3d-model\`), role-based color palettes (\`color-3d-model\`), and surface detail (\`detail-3d-model\`).
- Reproducible Blender scripts: Agents write standalone \`model.py\` scripts that install \`bpy\` via \`uv\`, so no separate local Blender installation is needed.
- Budget and geometry checks: \`check-3d-model\` verifies triangle counts, draw calls, curve accuracy, buried faces, motion sweeps, palettes, and detail UVs with renders at target on-screen sizes.
- Interactive 3D app: Inspect models in 3D, pose rigs, preview color schemes and surface detail, draw markup boxes to point at exact changes, and steer or start agent runs live. Runs in a browser (\`modeling-3d app\`), inline in MCP App hosts (\`modeling-3d mcp\`), or from the Windows tray.
- Project workspaces: Models, scripts, renders, and history live in \`.modeling-3d/\` so assets stay consistent across a project.

## Interfaces

- Coding agents: Agent Skill (\`npx skills add DavidKoleczek/3d-modeling-smart-tool\`) plus MCP App server (\`modeling-3d mcp\`) for Codex, Claude Code, and other MCP App hosts.
- Windows desktop app: Standalone installer (\`Modeling3DSetup.exe\`) bundling the CLI, Agent Skill, and tray app with automatic update checks.
- CLI: \`modeling-3d\` (\`app\`, \`mcp\`, \`create-3d-model\`, \`rig-3d-model\`, \`color-3d-model\`, \`detail-3d-model\`, \`check-3d-model\`, \`steer-3d-model\`, \`cancel-3d-model\`, \`list-3d-models\`, \`read-3d-model-activity\`).
- Python library: \`modeling_3d.lib\` exposes every capability programmatically except \`mcp\`.

## Installation

Windows desktop app (recommended on Windows):

- Download \`Modeling3DSetup.exe\` from ${RELEASES_URL}

Agent Skill and CLI (Windows, macOS, Linux):

\`\`\`bash
npx skills add DavidKoleczek/3d-modeling-smart-tool
uv tool install "modeling-3d[all] @ git+https://github.com/DavidKoleczek/3d-modeling-smart-tool"
\`\`\`

Python library:

\`\`\`bash
uv add "modeling-3d[all] @ git+https://github.com/DavidKoleczek/3d-modeling-smart-tool"
\`\`\`

## Documentation

- [Documentation index](${docsBase}/01-index.md): All guides and reference pages.
- [Vision](${docsBase}/00-vision.md): Goals, user flows, and principles.
- [Getting started](${docsBase}/02-getting-started.md): Install and create a first model.
- [Modeling](${docsBase}/features/modeling.md): Shape, rigging, palettes, detail, and steering.
- [Checks](${docsBase}/features/checks.md): Triangle budgets, draw calls, geometry, motion, and UV checks.
- [App](${docsBase}/features/app.md): Browser and MCP App 3D viewport, markup boxes, and live activity.
- [Model management](${docsBase}/features/model-management.md): Listing, renaming, deleting, and organizing models.
- [Workspaces](${docsBase}/features/workspaces.md): How \`.modeling-3d/\` stores scripts, scenes, and GLBs.
- [Providers](${docsBase}/features/providers.md): Codex and Claude agent provider setup.
- [CLI overview](${docsBase}/04-cli.md): Shared flags, exit codes, and command directory.
- [Library overview](${docsBase}/03-library.md): Python \`modeling_3d.lib\` API conventions and functions.
- [MCP App reference](${docsBase}/05-mcp-app.md): MCP server tools and views.
- [Windows app](${docsBase}/07-windows-app.md): Desktop installer, tray app, and updates.

## Common questions

- Do I need Blender installed? No. Generated \`model.py\` scripts install the \`bpy\` Python package automatically through \`uv\`.
- Which agent providers are supported? OpenAI Codex (\`codex\`) and Claude Agent SDK (\`claude\`).
- Which commands work without a model provider? Listing, organizing, running \`check-3d-model\`, and viewing models in the app are deterministic and require no model provider.
- Which platforms are supported? Windows, macOS, and Linux for the CLI, Python library, browser app, and MCP App. The standalone tray app installer is Windows-specific.
- Where can I see example outputs? The evaluations page at ${evalsUrl} provides studio renders, triangle counts, timing, token usage, and interactive 3D viewers for benchmark tasks.
- What is the license? MIT License (free and open source).
`;

  return new Response(body, {
    headers: {
      "Content-Type": "text/plain; charset=utf-8",
    },
  });
};
