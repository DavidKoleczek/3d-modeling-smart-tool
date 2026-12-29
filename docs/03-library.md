# Library overview

Every capability in 3D Modeling lives in `modeling_3d.lib`. The CLI and stdio MCP adapter (`modeling_3d.adapters.mcp`) wrap the library directly without adding capabilities of their own.

## Conventions

- `workspace: Path | None = None`: Accepted by every workspace function. Defaults to the current working directory (except `app_server`, which defaults to the last opened workspace). Passing `.modeling-3d` resolves to its parent directory.
- `Modeling3dError` (from `modeling_3d.schemas`): Raised on recoverable failures with a message describing the cause and fix, a `reason: FailureReason | None` code, and an optional `model: str | None`.
- `NOT_GIVEN` (from `modeling_3d.schemas`): Sentinel for omitted budget arguments (`max_triangles`, `max_draw_calls`, `screen_size`), distinct from `None` (no budget).

## Capabilities

Signatures and return types are documented on each feature page:

- [Modeling workflow](features/modeling.md#python-api): `create_3d_model`, `rig_3d_model`, `color_3d_model`, `detail_3d_model`, `ModelRun`, `steer_3d_model`, `cancel_3d_model`, `stopped_by_signals`, `read_3d_model_activity`, `read_3d_model_tool_call`
- [Checks](features/checks.md#python-api): `check_3d_model`
- [App](features/app.md#python-api): `app_server`, `AppServer`, `app_view`, `modeling_3d.adapters.mcp.run_stdio`
- [Model management](features/model-management.md#python-api): `list_3d_models`, `view_3d_model`, `rename_3d_model`, `delete_3d_model`, `create_folder`, `move_folder`, `delete_folder`
- [Workspaces](features/workspaces.md#python-api): `add_blender_to_path`
- [Providers](features/providers.md#python-api): `list_agent_providers`, `list_intelligence_models`, `Intelligence` protocol

## Metadata helpers

```python
def load_manifest() -> Manifest: ...
def skill(capability: str | None = None) -> str: ...
def version() -> str: ...
```

- `load_manifest`: Parses the packaged `SMART_TOOL.md` into a `Manifest`.
- `skill`: Returns the tool's skill, or a single capability's skill when `capability` is passed.
- `version`: Returns the installed package version string.
