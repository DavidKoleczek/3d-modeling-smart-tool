"""What the app's MCP server offers: the tool that opens the app, the tools its view calls, and its resources."""

from typing import Any

from mcp.server.apps import APP_MIME_TYPE
from mcp.types import Resource, ResourceTemplate, Tool

from modeling_3d.schemas import AGENT_PROVIDERS, MODES, REASONING_EFFORTS, SKILL_MODES

VIEW_URI = "ui://modeling-3d/app"
MODEL_FILE_PREFIX = "modeling-3d://models/"
REFERENCE_FILE_PREFIX = "modeling-3d://references/"
APP_ONLY = {"ui": {"resourceUri": VIEW_URI, "visibility": ["app"]}}
# Copy buttons in the view write to the clipboard, which a sandboxed frame may only do when its host allows it.
VIEW_META = {"ui": {"permissions": {"clipboardWrite": {}}}}
# What each view tool that works in the app's workspace takes, so a call sent as the app switched is refused rather
# than made in the other workspace.
SHOWN: dict[str, Any] = {
    "workspace": {
        "type": "string",
        "description": "The workspace the view shows, as `read_app_workspaces` returns it; a call for another fails "
        "with reason `workspace-changed`",
    }
}
OPEN_APP = Tool(
    name="open_app",
    description="Show the 3D Modeling app, where the user watches the models in a workspace being made, and creates, "
    "changes, and steers them, and return its browser URL. Hosts that render MCP Apps show it inline. Opening it "
    "again returns the same URL.",
    input_schema={
        "type": "object",
        "properties": {
            "workspace": {
                "type": "string",
                "description": "The top-level directory of the project whose models to show, kept in its "
                ".modeling-3d; absolute or relative to where this server started. Omit it to keep the current "
                "one, the working directory at first.",
            }
        },
    },
    _meta={"ui": {"resourceUri": VIEW_URI}},
)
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
# What every request that starts a run on a model takes, whatever its mode.
RUN_PROPERTIES: dict[str, Any] = {
    "name": {"type": "string"},
    "resume_session": {"type": ["boolean", "string"]},
    "agent_provider": {"type": "string", "enum": list(AGENT_PROVIDERS)},
    "model": {"type": "string"},
    "reasoning_effort": {"type": "string", "enum": list(REASONING_EFFORTS)},
    "reference_models": {
        "type": "array",
        "items": {"type": "string"},
        "description": "Models in the app's workspace, whose script, GLB, and first render are references",
    },
    "uploads": {
        "type": "array",
        "items": {"type": "string"},
        "description": "Uploads from `upload_reference`, each a file or a folder to work from",
    },
    **SHOWN,
}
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
UPLOAD_REFERENCE = Tool(
    name="upload_reference",
    description="Receive a piece of a file the person added to work from, written at `offset` into the upload named "
    "`upload`, and return how much of the file has arrived. `create_3d_model` takes the upload once every piece has. "
    "Called by the view.",
    input_schema={
        "type": "object",
        "properties": {
            "upload": {"type": "string", "description": "An id of the view's own, in hex, one per file or folder"},
            "path": {"type": "string", "description": "The file's name, or its path in the folder added"},
            "offset": {"type": "integer", "minimum": 0},
            "data": {"type": "string", "description": "Base64"},
        },
        "required": ["upload", "path", "offset", "data"],
    },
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
LIST_INTELLIGENCE = Tool(
    name="list_intelligence_models",
    description="The AI models and reasoning efforts to pick from, what each mode runs with when given none, and what "
    "the person picked last for each mode in the app's workspace. Called by the view.",
    input_schema={"type": "object", "properties": {**SHOWN}},
    _meta=APP_ONLY,
)
CHOOSE_INTELLIGENCE = Tool(
    name="choose_intelligence_model",
    description="Remember an AI model and reasoning effort as the ones the person picked last for the mode in the "
    "app's workspace, and return what can be picked. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {
            "mode": {"type": "string", "enum": list(MODES)},
            "model": {"type": "string"},
            "reasoning_effort": {"type": "string", "enum": list(REASONING_EFFORTS)},
            **SHOWN,
        },
        "required": ["mode", "model", "reasoning_effort"],
    },
    _meta=APP_ONLY,
)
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
STAGED_FILES = (
    "Each is remembered as used in the app's workspace once a request or steering message sends it. Return them, each "
    "with its path, whether it is a file or a folder, its size, and a preview of an image as a data URL."
)
CHOOSE_FILES = Tool(
    name="choose_reference_files",
    description="Ask the person for files to work from in their platform's file dialog, and stage each one chosen as "
    "an upload `create_3d_model` takes, as though the view had sent it, remembering where they were chosen from. "
    f"{STAGED_FILES} None when the person cancels. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {
            "directory": {
                "type": "string",
                "description": "An absolute path to the folder to open at; left out, where files were last chosen from",
            },
            **SHOWN,
        },
    },
    _meta=APP_ONLY,
)
STAGE_FILES = Tool(
    name="stage_reference_files",
    description="Stage files and folders on this machine, by absolute path, each as an upload `create_3d_model` "
    f"takes, as though the view had sent it, such as a pinned reference or one a model was given. {STAGED_FILES} "
    "Called by the view.",
    input_schema={
        "type": "object",
        "properties": {
            "paths": {"type": "array", "items": {"type": "string"}, "minItems": 1},
        },
        "required": ["paths"],
    },
    _meta=APP_ONLY,
)
CHOOSE_FOLDER = Tool(
    name="choose_reference_folder",
    description="Ask the person for a folder in their platform's folder dialog, opened where files were last chosen "
    "from, and return its path, or null when they cancel. Called by the view, to pin the folder or work from it.",
    input_schema={"type": "object", "properties": {**SHOWN}},
    _meta=APP_ONLY,
)
READ_LIBRARY = Tool(
    name="read_app_library",
    description="What the app offers to start a request from: the references, folders, and prompts the person pinned "
    "in the app's workspace; what was used there, newest first, at most 50; and what the last model created there was "
    "asked. Called by the view.",
    input_schema={"type": "object", "properties": {**SHOWN}},
    _meta=APP_ONLY,
)
SAVE_PINS = Tool(
    name="save_app_pins",
    description="Keep the references, folders, and prompts the person pinned in the app's workspace, replacing those "
    "kept before, and return them. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {
            "pins": {
                "type": "object",
                "description": "`references`, `folders`, and `prompts`, as `read_app_library` returns them",
            },
            **SHOWN,
        },
        "required": ["pins"],
    },
    _meta=APP_ONLY,
)
LIST_FOLDER = Tool(
    name="list_reference_folder",
    description="The files in a folder the person pinned to show its files, and in the folders in it: those in a "
    "folder by name, then each folder in it the same way, leaving out hidden ones and tool caches. A page of at most "
    "500 comes at a time, with where the next starts in `after`, null for the last. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "The pinned folder's path"},
            "after": {"type": "string", "description": "The `after` of the page before; left out for the first"},
            **SHOWN,
        },
        "required": ["path"],
    },
    _meta=APP_ONLY,
)
KEEP_UPLOAD = Tool(
    name="keep_upload",
    description="Keep a copy of an upload in the app's workspace, so a file or folder they dropped or pasted can be "
    "pinned by its path there, and return that path. It is cleared once unpinned. Called by the view.",
    input_schema={
        "type": "object",
        "properties": {"upload": {"type": "string", "description": "An upload whose every piece has arrived"}, **SHOWN},
        "required": ["upload"],
    },
    _meta=APP_ONLY,
)
# What the tools for the Windows app say of themselves, which only it can answer.
FOR_WINDOWS_APP = "Fails unless the Windows app started this server. Called by the view."
READ_WINDOWS_APP = Tool(
    name="read_windows_app",
    description="What the Windows app that started this server is like: its version, a newer one to update to, "
    "whether it starts when the person signs in, and who its Agent Skill is installed for; null when the server was "
    "started any other way. Called by the view.",
    input_schema={"type": "object", "properties": {}},
    _meta=APP_ONLY,
)
CHANGE_WINDOWS_APP = Tool(
    name="change_windows_app",
    description="Change the settings given of the Windows app, leaving the others, and return what "
    f"`read_windows_app` does. {FOR_WINDOWS_APP}",
    input_schema={
        "type": "object",
        "properties": {
            "start_at_sign_in": {"type": "boolean", "description": "Whether it starts when the person signs in"}
        },
    },
    _meta=APP_ONLY,
)
CHECK_FOR_UPDATE = Tool(
    name="check_for_update",
    description="Have the Windows app look for a newer version now, and return what `read_windows_app` does, with "
    f"it in `update`. {FOR_WINDOWS_APP}",
    input_schema={"type": "object", "properties": {}},
    _meta=APP_ONLY,
)
INSTALL_UPDATE = Tool(
    name="install_update",
    description="Have the Windows app download the newer version and install it, which ends this server once it has "
    "answered, and starts the new one on the same port when done. Return what `read_windows_app` does. "
    f"{FOR_WINDOWS_APP}",
    input_schema={"type": "object", "properties": {}},
    _meta=APP_ONLY,
)
INSTALL_AGENT_PROVIDER = Tool(
    name="install_agent_provider",
    description="Have the Windows app install the tool again with an agent provider it lacks, in a window of its own "
    "that asks about anything running from the tool first, which ends this server once it has answered, and starts "
    f"it again on the same port when done. Return what `read_windows_app` does. {FOR_WINDOWS_APP}",
    input_schema={
        "type": "object",
        "properties": {"agent_provider": {"type": "string", "enum": list(AGENT_PROVIDERS)}},
        "required": ["agent_provider"],
    },
    _meta=APP_ONLY,
)
LIST_SKILL_AGENTS = Tool(
    name="list_skill_agents",
    description="The agents the Windows app's Agent Skill can be installed for, as the skills CLI lists them, with "
    "those on this computer that have it. The first call gets the skills CLI ready, which can take minutes. "
    f"{FOR_WINDOWS_APP}",
    input_schema={"type": "object", "properties": {}},
    _meta=APP_ONLY,
)
INSTALL_SKILL = Tool(
    name="install_skill",
    description="Have the Windows app install its Agent Skill in the shared folder and for these agents, and take it "
    f"from the others, and return what `read_windows_app` does. {FOR_WINDOWS_APP}",
    input_schema={
        "type": "object",
        "properties": {
            "agents": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Ids from `list_skill_agents`; those that read the shared folder have it anyway",
            },
            "mode": {
                "type": "string",
                "enum": list(SKILL_MODES),
                "description": "How an agent with a folder of its own gets it: a link to the shared copy, or a copy",
            },
        },
        "required": ["agents", "mode"],
    },
    _meta=APP_ONLY,
)
REMOVE_SKILL = Tool(
    name="remove_skill",
    description="Have the Windows app remove its Agent Skill from every agent, and return what `read_windows_app` "
    f"does. {FOR_WINDOWS_APP}",
    input_schema={"type": "object", "properties": {}},
    _meta=APP_ONLY,
)
VIEW_TOOLS = [
    LIST_MODELS,
    VIEW_MODEL,
    RENAME_MODEL,
    DELETE_MODEL,
    CREATE_FOLDER,
    MOVE_FOLDER,
    DELETE_FOLDER,
    SAVE_CLOSED_FOLDERS,
    CREATE_MODEL,
    RIG_MODEL,
    COLOR_MODEL,
    DETAIL_MODEL,
    CHECK_MODEL,
    UPLOAD_REFERENCE,
    STEER_MODEL,
    CANCEL_MODEL,
    READ_ACTIVITY,
    READ_TOOL_CALL,
    LIST_INTELLIGENCE,
    CHOOSE_INTELLIGENCE,
    LIST_AGENT_PROVIDERS,
    READ_SETTINGS,
    SAVE_SETTINGS,
    READ_STEPS,
    SAVE_STEP,
    READ_FOLDERS,
    OPEN_FOLDER,
    READ_WORKSPACES,
    OPEN_WORKSPACE,
    CHOOSE_WORKSPACE,
    FORGET_WORKSPACE,
    CHOOSE_FILES,
    STAGE_FILES,
    CHOOSE_FOLDER,
    READ_LIBRARY,
    SAVE_PINS,
    LIST_FOLDER,
    KEEP_UPLOAD,
    READ_WINDOWS_APP,
    CHANGE_WINDOWS_APP,
    CHECK_FOR_UPDATE,
    INSTALL_UPDATE,
    INSTALL_AGENT_PROVIDER,
    LIST_SKILL_AGENTS,
    INSTALL_SKILL,
    REMOVE_SKILL,
]
VIEW = Resource(uri=VIEW_URI, name="3D Modeling app", mime_type=APP_MIME_TYPE)
MODEL_FILE = ResourceTemplate(
    name="Model file",
    uri_template=f"{MODEL_FILE_PREFIX}{{name}}/{{+path}}",
    description="A model's GLB, one of its renders, a reference image it was given, or its latest check's report or "
    "renders, as base64, for the app's view.",
)
REFERENCE_FILE = ResourceTemplate(
    name="Reference file",
    uri_template=f"{REFERENCE_FILE_PREFIX}{{+path}}",
    description="An image the app offers to work from, by its absolute path, as base64, for the app's view: one the "
    "person pinned, one in a folder they pinned to show its files, or one used in the app's workspace.",
)
