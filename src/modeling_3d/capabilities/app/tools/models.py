"""MCP view tool definitions for models, generation runs, checks, and activity."""

from mcp.types import Tool

from modeling_3d.capabilities.app.tools.common import APP_ONLY, RUN_PROPERTIES, SHOWN

LIST_MODELS = Tool(
    name="list_3d_models",
    description="The models in the app's workspace, newest first, with their state, the folders they are in, and the "
    "one viewed last. Called by the view.",
    input_schema={"type": "object", "properties": {**SHOWN}},
    _meta=APP_ONLY,
)
VIEW_MODEL = Tool(
    name="view_3d_model",
    description="Record a model in the app's workspace as the one viewed last, and return its summary. Called by the "
    "view.",
    input_schema={"type": "object", "properties": {"name": {"type": "string"}, **SHOWN}, "required": ["name"]},
    _meta=APP_ONLY,
)
RENAME_MODEL = Tool(
    name="rename_3d_model",
    description="Rename a model in the app's workspace, or move it to another folder, by the path in its new name: "
    "its directory, the records that name it, and the person's pins of it. Return its summary under the new name. "
    "Called by the view.",
    input_schema={
        "type": "object",
        "properties": {"name": {"type": "string"}, "new_name": {"type": "string"}, **SHOWN},
        "required": ["name", "new_name"],
    },
    _meta=APP_ONLY,
)
DELETE_MODEL = Tool(
    name="delete_3d_model",
    description="Delete a model in the app's workspace and everything in its folder, for good, stopping a run working "
    "on it first. Called by the view.",
    input_schema={"type": "object", "properties": {"name": {"type": "string"}, **SHOWN}, "required": ["name"]},
    _meta=APP_ONLY,
)
CREATE_MODEL = Tool(
    name="create_3d_model",
    description="Create a model in the app's workspace, or change the shape of the one by that name, in a run of its "
    "own that outlives this server; return the model's summary once its agent runs. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {
            "prompt": {"type": "string"},
            **RUN_PROPERTIES,
            "max_triangles": {"type": ["integer", "null"], "description": "Null for no budget; left out, the default"},
            "max_draw_calls": {"type": ["integer", "null"], "description": "As for max_triangles"},
            "screen_size": {
                "type": ["array", "null"],
                "items": {"type": "integer"},
                "minItems": 2,
                "maxItems": 2,
                "description": "The smallest and largest it is on screen, in pixels along its longest side at 1080p; "
                "as for max_triangles",
            },
        },
        "required": ["prompt", "name"],
    },
    _meta=APP_ONLY,
)
RIG_MODEL = Tool(
    name="rig_3d_model",
    description="Rig a built model in the app's workspace, to its own budgets, in a run of its own that outlives this "
    "server; return the model's summary once its agent runs. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {
            "prompt": {"type": "string", "description": "Left out, the agent works out what moves"},
            **RUN_PROPERTIES,
        },
        "required": ["name"],
    },
    _meta=APP_ONLY,
)
COLOR_MODEL = Tool(
    name="color_3d_model",
    description="Color a built model in the app's workspace by role, to its own budgets, in a run of its own that "
    "outlives this server; return the model's summary once its agent runs. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {
            "prompt": {"type": "string", "description": "Left out, the agent works out the roles and colors"},
            **RUN_PROPERTIES,
        },
        "required": ["name"],
    },
    _meta=APP_ONLY,
)
DETAIL_MODEL = Tool(
    name="detail_3d_model",
    description="Paint the surface detail of a built model in the app's workspace, to its own budgets, in a run of its "
    "own that outlives this server; return the model's summary once its agent runs. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {
            "prompt": {"type": "string", "description": "Left out, the agent works out what to paint"},
            **RUN_PROPERTIES,
        },
        "required": ["name"],
    },
    _meta=APP_ONLY,
)
CHECK_MODEL = Tool(
    name="check_3d_model",
    description="Check a model in the app's workspace against its own budgets, and return the report, which is also "
    'kept in its checks/report.json. A check that takes a while returns {"checking": true} first; calling again '
    "waits on the same check. Called by the view.",
    input_schema={"type": "object", "properties": {"name": {"type": "string"}, **SHOWN}, "required": ["name"]},
    _meta=APP_ONLY,
)
STEER_MODEL = Tool(
    name="steer_3d_model",
    description="Send a message to the agent working on a model in the app's workspace. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "message": {"type": "string"},
            "uploads": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Uploads from `upload_reference`, each a file or a folder to send with the message",
            },
            **SHOWN,
        },
        "required": ["name", "message"],
    },
    _meta=APP_ONLY,
)
CANCEL_MODEL = Tool(
    name="cancel_3d_model",
    description="Stop the run working on a model in the app's workspace. Called by the view.",
    input_schema={"type": "object", "properties": {"name": {"type": "string"}, **SHOWN}, "required": ["name"]},
    _meta=APP_ONLY,
)
READ_ACTIVITY = Tool(
    name="read_3d_model_activity",
    description="A model's summary and its activity, or only what came after the cursor `after`. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {"name": {"type": "string"}, "after": {"type": "string"}, **SHOWN},
        "required": ["name"],
    },
    _meta=APP_ONLY,
)
READ_TOOL_CALL = Tool(
    name="read_3d_model_tool_call",
    description="One tool call of a model's agent in full, by the `run_id` and `call_id` of its entry in the model's "
    "activity. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "run_id": {"type": "string"},
            "call_id": {"type": "string"},
            **SHOWN,
        },
        "required": ["name", "run_id", "call_id"],
    },
    _meta=APP_ONLY,
)
