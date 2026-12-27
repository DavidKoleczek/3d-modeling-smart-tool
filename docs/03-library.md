# Library overview

Every capability of 3D Modeling lives in `modeling_3d.lib`. The CLI and the stdio MCP adapter (`modeling_3d.adapters.mcp`) are thin wrappers over it and add no capability of their own.

## Conventions

- `workspace: Path | None = None`: Accepted by every function that operates on workspace models. Defaults to the current working directory (except `app_server`, which defaults to the last opened workspace). Passing a path to `.modeling-3d` resolves to its parent workspace. See [Workspaces](features/workspaces.md).
- `Modeling3dError` (from `modeling_3d.schemas`): Raised on recoverable failures with a message naming the cause and remedy, a stable `reason: FailureReason | None` attribute, and an optional `model: str | None` attribute. A workspace path that is not a directory raises `no-such-workspace`.
- `NOT_GIVEN` (from `modeling_3d.schemas`): Sentinel for omitted budget arguments (`max_triangles`, `max_draw_calls`, `screen_size`), distinguishing an omitted budget from `None` (explicitly no budget).

## Capabilities

Detailed signatures, return fields, and error reasons are on each feature page:

- [Modeling workflow](features/modeling.md#python-api): `create_3d_model`, `rig_3d_model`, `color_3d_model`, `detail_3d_model`, `ModelRun`, `steer_3d_model`, `cancel_3d_model`, `stopped_by_signals`, `read_3d_model_activity`, `read_3d_model_tool_call`.
- [Checks](features/checks.md#python-api): `check_3d_model`.
- [App](features/app.md#python-api): `app_server`, `AppServer`, `app_view`, and `modeling_3d.adapters.mcp.run_stdio`.
- [Model management](features/model-management.md#python-api): `list_3d_models`, `view_3d_model`, `rename_3d_model`, `delete_3d_model`, `create_folder`, `move_folder`, `delete_folder`.
- [Workspaces](features/workspaces.md#python-api): `add_blender_to_path`.
- [Providers](features/providers.md#python-api): `list_agent_providers`, `list_intelligence_models`, and the `Intelligence` protocol in `modeling_3d.intelligence.interface`.

## Manifest, skill, and version

Smart Tool metadata and self-documentation helpers in `modeling_3d.lib`:

```python
def load_manifest() -> Manifest: ...
def skill(capability: str | None = None) -> str: ...
def version() -> str: ...
```

- `load_manifest` parses the packaged `SMART_TOOL.md` into `Manifest` (`smart_tool_format`, `name`, `version`, `description`, `use_cases`, `platforms`, `requires`, and Markdown `body`).
- `skill` returns the rendered tool skill (manifest body, capability list, skill directory, repository URL, version, and skill resources), or one capability's skill when `capability` is named. Raises `Modeling3dError` listing valid names for unknown capabilities.
- `version` returns the installed package version string from package metadata.

Capabilities are registered in `CAPABILITIES` in `modeling_3d.core.skill` as `Capability` named tuples:

```python
class Capability(NamedTuple):
    name: str
    summary: str
    model_backed: bool
    skill: str
    resources: tuple[str, ...] = ()
```

- `name` and `summary`: Command name and one-line summary in the tool's capability list.
- `model_backed`: Whether the capability calls an AI model (`model-backed` vs `deterministic`).
- `skill`: Package-relative path to the capability's Markdown skill body (without frontmatter, title, or kind line).
- `resources`: Package-relative paths listed under `<skill_resources>` when non-empty.

## Adding a capability

1. Place the capability's code under `src/modeling_3d/capabilities/<name>/`, with its prompts, templates, and `skill_<capability>.md` anywhere under that folder.
1. Register a `Capability` row in `CAPABILITIES` in `src/modeling_3d/core/skill.py`.
1. Add a facade function in `src/modeling_3d/lib.py` (`lib.py` is the only module that imports from `capabilities/<name>/`). Model-backed capabilities state that they are model-backed, accept `agent_provider`, `model`, `reasoning_effort`, and `intelligence`, and default `model` to the agent provider's entry in `DEFAULT_INTELLIGENCE_MODELS` and `reasoning_effort` to `DEFAULT_REASONING_EFFORT` from `modeling_3d.schemas`.
1. Document the capability's behavior, Python signature, and CLI invocation on the matching page in `docs/features/`, and link it from `docs/03-library.md` and `docs/04-cli.md`.
