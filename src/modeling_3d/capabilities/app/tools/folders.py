"""MCP view tool definitions for organizing model folders and opening app directories."""

from mcp.types import Tool

from modeling_3d.capabilities.app.tools.common import APP_ONLY, SHOWN

CREATE_FOLDER = Tool(
    name="create_folder",
    description="Make a folder to organize the models in the app's workspace in, and any above it, and return its name. "
    "Called by the view.",
    input_schema={
        "type": "object",
        "properties": {"name": {"type": "string", "description": "Such as `props` or `props/kitchen`"}, **SHOWN},
        "required": ["name"],
    },
    _meta=APP_ONLY,
)
MOVE_FOLDER = Tool(
    name="move_folder",
    description="Give a folder of models in the app's workspace another name, which moves everything in it, and return "
    "that name. Fails while a run works on a model in it. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {"name": {"type": "string"}, "new_name": {"type": "string"}, **SHOWN},
        "required": ["name", "new_name"],
    },
    _meta=APP_ONLY,
)
DELETE_FOLDER = Tool(
    name="delete_folder",
    description="Delete a folder in the app's workspace and every model in it, for good, stopping the runs working on "
    "them first, and return in `left` any other files in it, which stay. Called by the view.",
    input_schema={"type": "object", "properties": {"name": {"type": "string"}, **SHOWN}, "required": ["name"]},
    _meta=APP_ONLY,
)
SAVE_CLOSED_FOLDERS = Tool(
    name="save_closed_folders",
    description="Keep which folders of models the person closed in the app's workspace, replacing those kept before, "
    "and return them. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {"folders": {"type": "array", "items": {"type": "string"}}, **SHOWN},
        "required": ["folders"],
    },
    _meta=APP_ONLY,
)
READ_FOLDERS = Tool(
    name="read_app_folders",
    description="Where the app keeps the person's settings, the workspace it shows, and that workspace's models, the "
    "two null before one is picked. Called by the view.",
    input_schema={"type": "object", "properties": {**SHOWN}},
    _meta=APP_ONLY,
)
OPEN_FOLDER = Tool(
    name="open_app_folder",
    description="Open the folder of the person's settings, the app's workspace, its models, one model, or a folder of "
    "models in their file manager. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {
            "folder": {"type": "string", "enum": ["settings", "workspace", "models", "model", "model-folder"]},
            "name": {"type": "string", "description": "The model, for `model`, or the folder, for `model-folder`"},
            **SHOWN,
        },
        "required": ["folder"],
    },
    _meta=APP_ONLY,
)
