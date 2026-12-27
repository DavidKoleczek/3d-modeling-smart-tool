"""Shared MCP App tool metadata, resource URIs, and common schema fragments."""

from typing import Any

from mcp.server.apps import APP_MIME_TYPE
from mcp.types import Resource, ResourceTemplate, Tool

from modeling_3d.schemas import AGENT_PROVIDERS, REASONING_EFFORTS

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
