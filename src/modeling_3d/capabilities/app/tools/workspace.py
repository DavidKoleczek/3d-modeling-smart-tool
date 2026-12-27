"""MCP view tool definitions for settings, activity step states, workspaces, and agent providers."""

from mcp.types import Tool

from modeling_3d.capabilities.app.tools.common import APP_ONLY, SHOWN

LIST_AGENT_PROVIDERS = Tool(
    name="list_agent_providers",
    description="Each agent provider, whether it is installed, and whether and how it is signed in. Called by the "
    "view.",
    input_schema={"type": "object", "properties": {}},
    _meta=APP_ONLY,
)
READ_SETTINGS = Tool(
    name="read_app_settings",
    description="How the person set up the app: theme, viewport tools, and pane sizes, the same in every workspace. "
    "Called by the view.",
    input_schema={"type": "object", "properties": {}},
    _meta=APP_ONLY,
)
SAVE_SETTINGS = Tool(
    name="save_app_settings",
    description="Keep the app's settings for the person, replacing the ones kept before, and return them. Called by "
    "the view.",
    input_schema={
        "type": "object",
        "properties": {"settings": {"type": "object", "description": "As `read_app_settings` returns them"}},
        "required": ["settings"],
    },
    _meta=APP_ONLY,
)
READ_STEPS = Tool(
    name="read_activity_steps",
    description="By model id, the groups of steps the person opened or closed in each model's activity in the app's "
    "workspace. Called by the view.",
    input_schema={"type": "object", "properties": {**SHOWN}},
    _meta=APP_ONLY,
)
SAVE_STEP = Tool(
    name="save_activity_step",
    description="Keep a group of steps in a model's activity as opened or closed, and return every model's, as "
    "`read_activity_steps` does. Those of models no longer in the app's workspace are forgotten. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {
            "model_id": {"type": "string", "description": "The model's `id`, which stays the same when it is renamed"},
            "group": {"type": "string", "description": "The group of steps, by the view's key for it"},
            "open": {"type": "boolean"},
            **SHOWN,
        },
        "required": ["model_id", "group", "open"],
    },
    _meta=APP_ONLY,
)
READ_WORKSPACES = Tool(
    name="read_app_workspaces",
    description="The workspace the app shows, null before one is picked or once its folder is gone, and the workspaces "
    "opened in the app, newest first, each with whether it is still a folder. Called by the view.",
    input_schema={"type": "object", "properties": {}},
    _meta=APP_ONLY,
)
OPEN_WORKSPACE = Tool(
    name="open_app_workspace",
    description="Show the models in another workspace, keep it as the one opened last, and return what "
    "`read_app_workspaces` does. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "The project's top-level directory; its .modeling-3d opens the project too",
            }
        },
        "required": ["path"],
    },
    _meta=APP_ONLY,
)
CHOOSE_WORKSPACE = Tool(
    name="choose_app_workspace",
    description="Ask the person in their platform's folder dialog for a workspace, opened beside the one shown or "
    "opened last, and return its path, or null when they cancel. Called by the view, to open it.",
    input_schema={
        "type": "object",
        "properties": {
            "new": {
                "type": "boolean",
                "description": "True to ask for a folder for a new workspace, which is made when it is not there yet",
            }
        },
    },
    _meta=APP_ONLY,
)
FORGET_WORKSPACE = Tool(
    name="forget_app_workspace",
    description="Drop a workspace from those the app offers to switch to, leaving its folder as it is, and return "
    "what `read_app_workspaces` does. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {"path": {"type": "string", "description": "As `read_app_workspaces` returns it"}},
        "required": ["path"],
    },
    _meta=APP_ONLY,
)
