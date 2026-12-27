"""MCP view tool definitions for reference uploads, pins, pinned folders, and intelligence model choices."""

from mcp.types import Tool

from modeling_3d.capabilities.app.tools.common import APP_ONLY, SHOWN
from modeling_3d.schemas import MODES, REASONING_EFFORTS

STAGED_FILES = (
    "Each is remembered as used in the app's workspace once a request or steering message sends it. Return them, each "
    "with its path, whether it is a file or a folder, its size, and a preview of an image as a data URL."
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
        "properties": {"paths": {"type": "array", "items": {"type": "string"}, "minItems": 1}},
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
