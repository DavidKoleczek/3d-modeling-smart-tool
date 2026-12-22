"""The app's MCP server: the tool that opens the app, the tools its view calls, and the view as an MCP App resource."""

import asyncio
import base64
import binascii
from collections.abc import Awaitable, Callable, Mapping
import concurrent.futures
import contextlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
import threading
import time
from typing import Any, Protocol
from urllib.parse import unquote
import uuid

from mcp import MCPError
from mcp.server import Server, ServerRequestContext
from mcp.server.apps import APP_MIME_TYPE, EXTENSION_ID, client_supports_apps
from mcp.types import (
    INVALID_PARAMS,
    BlobResourceContents,
    CallToolRequestParams,
    CallToolResult,
    ElicitRequest,
    ElicitRequestURLParams,
    ElicitResult,
    InputRequiredResult,
    ListResourcesResult,
    ListResourceTemplatesResult,
    ListToolsResult,
    PaginatedRequestParams,
    ReadResourceRequestParams,
    ReadResourceResult,
    TextContent,
    TextResourceContents,
)

from modeling_3d.capabilities.app import windows_app
from modeling_3d.capabilities.app.pins import (
    app_state_path,
    check_pins,
    clear_unpinned,
    keep,
    list_folder,
    read_app_state,
    remember,
    used_here,
    write_app_state,
)
from modeling_3d.capabilities.app.server import App, serve_app, view
from modeling_3d.capabilities.app.settings import read_app_settings, save_app_settings
from modeling_3d.capabilities.app.steps import read_activity_steps, save_activity_step
from modeling_3d.capabilities.app.tools import (
    CANCEL_MODEL,
    CHANGE_WINDOWS_APP,
    CHECK_FOR_UPDATE,
    CHECK_MODEL,
    CHOOSE_FILES,
    CHOOSE_FOLDER,
    CHOOSE_INTELLIGENCE,
    CHOOSE_WORKSPACE,
    COLOR_MODEL,
    CREATE_FOLDER,
    CREATE_MODEL,
    DELETE_FOLDER,
    DELETE_MODEL,
    DETAIL_MODEL,
    FORGET_WORKSPACE,
    INSTALL_AGENT_PROVIDER,
    INSTALL_SKILL,
    INSTALL_UPDATE,
    KEEP_UPLOAD,
    LIST_AGENT_PROVIDERS,
    LIST_FOLDER,
    LIST_INTELLIGENCE,
    LIST_MODELS,
    LIST_SKILL_AGENTS,
    MODEL_FILE,
    MODEL_FILE_PREFIX,
    MOVE_FOLDER,
    OPEN_APP,
    OPEN_FOLDER,
    OPEN_WORKSPACE,
    READ_ACTIVITY,
    READ_FOLDERS,
    READ_LIBRARY,
    READ_SETTINGS,
    READ_STEPS,
    READ_TOOL_CALL,
    READ_WINDOWS_APP,
    READ_WORKSPACES,
    REFERENCE_FILE,
    REFERENCE_FILE_PREFIX,
    REMOVE_SKILL,
    RENAME_MODEL,
    RIG_MODEL,
    SAVE_CLOSED_FOLDERS,
    SAVE_PINS,
    SAVE_SETTINGS,
    SAVE_STEP,
    STAGE_FILES,
    STEER_MODEL,
    UPLOAD_REFERENCE,
    VIEW,
    VIEW_META,
    VIEW_MODEL,
    VIEW_TOOLS,
    VIEW_URI,
)
from modeling_3d.capabilities.app.windows_app import WindowsAppAddress
from modeling_3d.capabilities.app.workspaces import (
    default_folder,
    forget_workspace,
    last_workspace,
    make_workspace,
    read_app_workspaces,
    record_workspace,
)
from modeling_3d.schemas import (
    DEFAULT_REASONING_EFFORT,
    MODELS_FOLDER,
    NOT_GIVEN,
    AgentProviders,
    AppFolders,
    AppIntelligence,
    AppLibrary,
    AppPins,
    AppState,
    AppSteps,
    AppWorkspaces,
    DefaultPrompt,
    IntelligenceChoice,
    IntelligenceModels,
    ModelActivity,
    ModelCheck,
    Modeling3dError,
    ModelListing,
    ModelMode,
    ModelSummary,
    ReferenceFolderPage,
    StagedReference,
    ToolCall,
)

# region: The model files the view reads
# What the view reads of a model: its GLB, its renders, and its reference images. The rest, such as model.py and its
# sessions, stays put.
MODEL_FILE_TYPES = {
    ".glb": "model/gltf-binary",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
# And its latest check: the report, and the renders beside it.
CHECK_FILE = re.compile(r"checks/(report\.json|[A-Za-z0-9._-]+\.png)")
# endregion

# region: Checks
# How long a call to check a model waits for it. Blender can take longer than a host waits for a call, the first time
# above all, when uv downloads it, so a call returns before then and the view calls again for the same check.
CHECK_WAIT_SECONDS = 20
# endregion

# region: Uploads
# Where references the view sends wait for the request that takes them, shared by every app on this machine. Each upload
# has a folder of its own there, under the view's id for it.
UPLOADS = Path(tempfile.gettempdir()) / "modeling-3d-uploads"
UPLOAD_ID = re.compile(r"[0-9a-f]{16,64}")
# An upload never taken, such as one whose app was killed, is cleared by the next app to start after this long.
UPLOAD_LIFETIME_SECONDS = 24 * 60 * 60
# A model's own files that stand for it as a reference, beside its first render: its script and its GLB.
REFERENCE_TYPES = (".py", ".glb")
# A file chosen in the file dialog comes back with a preview when it is an image the view shows, up to this size, as
# the view previews one it sends.
PREVIEW_TYPES = {
    **{suffix: kind for suffix, kind in MODEL_FILE_TYPES.items() if kind.startswith("image/")},
    ".gif": "image/gif",
}
PREVIEW_BYTES = 8 * 1024 * 1024
CHOOSE_TITLE = "Choose references"
CHOOSE_FOLDER_TITLE = "Choose a folder to pin"
# What to do when the file dialog cannot show.
DROP_INSTEAD = "Drop or paste the files onto the app instead."
CHOOSE_WORKSPACE_TITLE = "Choose a workspace, your project's top-level folder"
NEW_WORKSPACE_TITLE = "Choose or make a folder for the new workspace"
WORKSPACE_INSTEAD = "Start the app on the folder instead, with `modeling-3d app --workspace <folder>`."
# What a folder staged from this machine leaves out: what a folder reference leaves out when it is copied in, hidden
# folders and tool caches, along with hidden files.
STAGE_SKIPPED = shutil.ignore_patterns(".*", "node_modules", "__pycache__")
# endregion

# region: The Windows app
WINDOWS_APP_TOOLS = {
    tool.name
    for tool in (
        READ_WINDOWS_APP,
        CHANGE_WINDOWS_APP,
        CHECK_FOR_UPDATE,
        INSTALL_UPDATE,
        INSTALL_AGENT_PROVIDER,
        LIST_SKILL_AGENTS,
        INSTALL_SKILL,
        REMOVE_SKILL,
    )
}
# endregion

# region: What the app keeps and who it acts as
# The key `open_app` files its request to open the browser under, when the client answers by retrying the call.
OPEN_REQUEST = "open"
# Who the model's activity shows as asking, for everything done in the app.
ORIGIN = "app"
# endregion

# region: The host agent's instructions
SEES_THE_APP = (
    "Nothing they do there is sent to you: see the models and their state with `modeling-3d list-3d-models`, and what "
    "was asked of one and what its agent did with `modeling-3d read-3d-model-activity --name <name>`."
)
INSTRUCTIONS = f"""\
3D Modeling has an app where the user watches the models in one workspace being made, and creates, changes, steers, \
and stops them. A workspace is the top-level directory of the user's project, whose .modeling-3d holds its models, \
and the user can switch workspaces in the app. Call `open_app` when they ask for it. \
`modeling-3d view-3d-model --name <name>` brings a model up in it.

{SEES_THE_APP} Read a model's activity before acting on it, since they may have changed or steered it in the app."""
# endregion


class Started(Protocol):
    """What the view needs of a run `create_model`, `rig_model`, `color_model`, or `detail_model` started: the model
    it works on."""

    name: str


class AppServer:
    """The app's MCP server, and the browser host page once it is open.

    Serve `server` over any MCP transport. Several at once share this state, so the browser host page reaches the
    same server the agent's session does. The capabilities the view calls are passed in, so this stays a surface.
    """

    def __init__(
        self,
        server_name: str,
        version: str,
        workspace: Path | None,
        list_models: Callable[[Path], ModelListing],
        view_model: Callable[[str, Path], ModelSummary],
        rename_model: Callable[[str, str, Path], ModelSummary],
        delete_model: Callable[[str, Path], None],
        create_folder: Callable[[str, Path], str],
        move_folder: Callable[[str, str, Path], str],
        delete_folder: Callable[[str, Path], list[str]],
        create_model: Callable[..., Awaitable[Started]],
        rig_model: Callable[..., Awaitable[Started]],
        color_model: Callable[..., Awaitable[Started]],
        detail_model: Callable[..., Awaitable[Started]],
        check_model: Callable[[str, Path], ModelCheck],
        steer_model: Callable[[str, str, Path, str, list[Path]], None],
        cancel_model: Callable[[str, Path], None],
        read_activity: Callable[[str, Path, str | None], ModelActivity],
        read_tool_call: Callable[[str, str, str, Path], ToolCall],
        list_intelligence: Callable[[], IntelligenceModels],
        list_agent_providers: Callable[[], AgentProviders],
        default_prompts: Mapping[ModelMode, DefaultPrompt],
        settings_path: Path,
        workspaces_path: Path,
        open_folder: Callable[[Path], None],
        choose_files: Callable[[Path, str, str], list[Path]],
        choose_folder: Callable[[Path, str, str, bool], Path | None],
        windows_app: WindowsAppAddress | None,
    ) -> None:
        # None until one is picked, when none was given and none opened before is still a folder.
        self.workspace = workspace if workspace is not None else last_workspace(workspaces_path)
        self.settings_path = settings_path
        self.workspaces_path = workspaces_path
        self._open_folder = open_folder
        self._choose_files = choose_files
        self._choose_folder = choose_folder
        # Where the Windows app that started this server listens, which only it knows; None when another started it.
        self._windows_app = windows_app
        # Whether a file or folder dialog is showing, so a second click doesn't show another.
        self._choosing = False
        self._list_models = list_models
        self._view_model = view_model
        self._rename_model = rename_model
        self._delete_model = delete_model
        self._create_folder = create_folder
        self._move_folder = move_folder
        self._delete_folder = delete_folder
        # What starts a run in each mode.
        self._starts: dict[ModelMode, Callable[..., Awaitable[Started]]] = {
            "shape": create_model,
            "rig": rig_model,
            "color": color_model,
            "detail": detail_model,
        }
        self._check_model = check_model
        # By model directory, the check under way, or ended and not yet given to a call.
        self._checks: dict[Path, concurrent.futures.Future[ModelCheck]] = {}
        self._steer_model = steer_model
        self._cancel_model = cancel_model
        self._read_activity = read_activity
        self._read_tool_call = read_tool_call
        self._list_intelligence = list_intelligence
        self._list_agent_providers = list_agent_providers
        self._default_prompts = dict(default_prompts)
        self._lock = threading.Lock()
        # Each upload no request took yet, with the file or folder on this machine it was staged from, to remember as
        # used once a request or steering message sends it; None for one the view sent.
        self._uploads: dict[str, Path | None] = {}
        self._app: App | None = None
        clear_old_uploads(time.time())
        self._offered = False
        self.server = Server(
            server_name,
            version=version,
            instructions=INSTRUCTIONS,
            on_list_tools=self._list_tools,
            on_call_tool=self._call_tool_or_explain,
            on_list_resources=self._list_resources,
            on_list_resource_templates=self._list_resource_templates,
            on_read_resource=self._read_resource,
        )
        self.server.extensions[EXTENSION_ID] = {}

    def open(self, port: int | None = None) -> App:
        """Serve the browser host page, unless it already is, and return it, keeping its workspace as opened last."""
        with self._lock:
            if self._app is None:
                self._app = serve_app(self.server, port)
            app = self._app
        self._record()
        return app

    def close(self) -> None:
        """Stop serving the browser host page, if it was opened, and clear the uploads no request took."""
        with self._lock:
            if self._app is not None:
                self._app.stop()
                self._app = None
            for upload in self._uploads:
                shutil.rmtree(UPLOADS / upload, ignore_errors=True)
            self._uploads.clear()

    def _for_call(self, arguments: dict[str, Any]) -> Path | None:
        """The workspace the app shows as a call arrives, which the call works in to its end, refusing a call sent for
        another, as one on its way while the app switched."""
        shown = self.workspace
        sent = arguments.get("workspace")
        if sent is not None and (shown is None or Path(sent) != shown):
            raise Modeling3dError(
                f"The app now shows {shown or 'no workspace'}, so this call, sent for {sent}, was not made. Read "
                "`read_app_workspaces`, and call again for the workspace it shows.",
                "workspace-changed",
            )
        return shown

    def _switch(self, workspace: Path) -> None:
        """Show the models in `workspace`, or in the workspace of the models directory it names."""
        # Listed first, so a path the app cannot show is refused before the app switches to it.
        self.workspace = self._list_models(workspace).workspace

    def _record(self) -> None:
        """Keep the workspace the app shows as the one opened last, for the next app to open on and to offer."""
        if self.workspace is None:
            return
        # Losing it costs only an entry in what the app offers to switch to, so an app that cannot keep it still opens.
        with self._lock, contextlib.suppress(OSError):
            record_workspace(self.workspace, self.workspaces_path)

    def _workspaces(self) -> AppWorkspaces:
        return read_app_workspaces(self.workspace, self.workspaces_path)

    def _forget(self, workspace: Path) -> AppWorkspaces:
        try:
            with self._lock:
                forget_workspace(workspace.resolve(), self.workspaces_path)
        except OSError as error:
            raise Modeling3dError(
                f"Could not forget {workspace} in {self.workspaces_path}: {error}. Check that the folder can be "
                "written."
            ) from None
        return self._workspaces()

    async def _list_tools(
        self, ctx: ServerRequestContext[Any], params: PaginatedRequestParams | None
    ) -> ListToolsResult:
        # Tools only the view calls stay hidden from clients that would show them to the model.
        return ListToolsResult(tools=[OPEN_APP, *VIEW_TOOLS] if client_supports_apps(ctx) else [OPEN_APP])

    async def _list_resources(
        self, ctx: ServerRequestContext[Any], params: PaginatedRequestParams | None
    ) -> ListResourcesResult:
        return ListResourcesResult(resources=[VIEW] if client_supports_apps(ctx) else [])

    async def _list_resource_templates(
        self, ctx: ServerRequestContext[Any], params: PaginatedRequestParams | None
    ) -> ListResourceTemplatesResult:
        templates = [MODEL_FILE, REFERENCE_FILE] if client_supports_apps(ctx) else []
        return ListResourceTemplatesResult(resource_templates=templates)

    async def _read_resource(
        self, ctx: ServerRequestContext[Any], params: ReadResourceRequestParams
    ) -> ReadResourceResult:
        if params.uri == VIEW_URI:
            contents = TextResourceContents(uri=VIEW_URI, mime_type=APP_MIME_TYPE, text=view(), _meta=VIEW_META)
            return ReadResourceResult(contents=[contents])
        for prefix, read in ((MODEL_FILE_PREFIX, self._model_file), (REFERENCE_FILE_PREFIX, self._reference_file)):
            if params.uri.startswith(prefix):
                try:
                    # A read carries no arguments, so it is of the workspace shown as it arrives.
                    return await asyncio.to_thread(read, params.uri, _needed(self.workspace))
                except Modeling3dError as error:
                    raise MCPError(INVALID_PARAMS, str(error)) from None
        raise MCPError(
            INVALID_PARAMS,
            f"'{params.uri}' is not a resource of this server. It has {VIEW_URI}, each model's GLB, renders, and "
            f"reference images at {MODEL_FILE.uri_template}, and the images the app offers to work from at "
            f"{REFERENCE_FILE.uri_template}.",
        )

    def _model_file(self, uri: str, workspace: Path) -> ReadResourceResult:
        name, _, path = (unquote(part) for part in uri.removeprefix(MODEL_FILE_PREFIX).partition("/"))
        summary = self._summary(name, workspace)
        # Only what the model's summary lists, and what is in the folders it was given, so no other path in the
        # directory can be read through this.
        listed = [*summary.files, *summary.references]
        readable = [file for file in listed if PurePosixPath(file).suffix.lower() in MODEL_FILE_TYPES]
        checked = CHECK_FILE.fullmatch(path) is not None and (summary.directory / path).is_file()
        if path not in readable and not _in_reference_folder(summary, path) and not checked:
            raise Modeling3dError(
                f"{path!r} is not a file the app reads from model {name}. It has: {', '.join(readable) or 'none yet'}."
            )
        data = base64.b64encode((summary.directory / path).read_bytes()).decode("ascii")
        mime_type = MODEL_FILE_TYPES.get(PurePosixPath(path).suffix.lower(), "application/json")
        return ReadResourceResult(contents=[BlobResourceContents(uri=uri, mime_type=mime_type, blob=data)])

    def _reference_file(self, uri: str, workspace: Path) -> ReadResourceResult:
        path = Path(unquote(uri.removeprefix(REFERENCE_FILE_PREFIX)))
        kind = PREVIEW_TYPES.get(path.suffix.lower())
        if kind is None or not self._in_library(path, workspace / MODELS_FOLDER):
            raise Modeling3dError(
                f"{path} is not an image the app offers to work from. Pin it, pin the folder it is in, or choose it."
            )
        try:
            if path.stat().st_size > PREVIEW_BYTES:
                raise Modeling3dError(f"{path} is too large to preview; it can still be worked from.")
            data = base64.b64encode(path.read_bytes()).decode("ascii")
        except OSError as error:
            raise Modeling3dError(
                f"Could not read {path}: {error}. If it moved, add it again from where it is now.", "missing-reference"
            ) from None
        return ReadResourceResult(contents=[BlobResourceContents(uri=uri, mime_type=kind, blob=data)])

    def _in_library(self, path: Path, models: Path) -> bool:
        """Whether the app's library in the models directory `models` offers `path`: pinned, in a folder pinned to show
        its files, used there, or given to a model there, in its references/."""
        # The rest compares paths as they are written, so one that climbs out of a folder would pass for one in it.
        if ".." in path.parts:
            return False
        state = self._app_state(models)
        if any(reference.path == path for reference in state.pins.references):
            return True
        if any(folder.shows == "files" and path.is_relative_to(folder.path) for folder in state.pins.folders):
            return True
        if path in state.used:
            return True
        # A model may be in folders there, so its references/ is at any depth.
        return path.is_relative_to(models) and "references" in path.relative_to(models).parts[1:-1]

    async def _call_tool_or_explain(
        self, ctx: ServerRequestContext[Any], params: CallToolRequestParams
    ) -> CallToolResult | InputRequiredResult:
        # A low-level handler's exception is a protocol error the model never reads, so a named failure is a result.
        try:
            return await self._call_tool(ctx, params)
        except Modeling3dError as error:
            # Which failure it was rides along, so the view words it for the person rather than showing the message,
            # which names commands and arguments for an agent.
            return CallToolResult(
                content=[TextContent(type="text", text=str(error))],
                structured_content={"reason": error.reason, "model": error.model},
                is_error=True,
            )

    async def _call_tool(
        self, ctx: ServerRequestContext[Any], params: CallToolRequestParams
    ) -> CallToolResult | InputRequiredResult:
        arguments = params.arguments or {}
        if params.name == OPEN_APP.name:
            return await self._open_app(ctx, params)
        # Those that work in no workspace, so are never refused for one.
        if params.name == UPLOAD_REFERENCE.name:
            received = await asyncio.to_thread(
                self._receive, arguments["upload"], arguments["path"], arguments["offset"], arguments["data"]
            )
            return _structured({"received": received})
        if params.name == STAGE_FILES.name:
            return await self._staged_references([Path(path) for path in arguments["paths"]])
        if params.name == READ_SETTINGS.name:
            settings = await asyncio.to_thread(read_app_settings, self.settings_path)
            return _structured(settings.model_dump(mode="json"))
        if params.name == SAVE_SETTINGS.name:
            settings = await asyncio.to_thread(save_app_settings, arguments["settings"], self.settings_path)
            return _structured(settings.model_dump(mode="json"))
        if params.name == LIST_AGENT_PROVIDERS.name:
            providers = await asyncio.to_thread(self._list_agent_providers)
            return _structured(providers.model_dump(mode="json"))
        if params.name in WINDOWS_APP_TOOLS:
            return await self._ask_windows_app(params.name, arguments)
        if params.name == READ_WORKSPACES.name:
            workspaces = await asyncio.to_thread(self._workspaces)
            return _structured(workspaces.model_dump(mode="json"))
        if params.name == OPEN_WORKSPACE.name:
            await asyncio.to_thread(self._switch, Path(arguments["path"]))
            await asyncio.to_thread(self._record)
            workspaces = await asyncio.to_thread(self._workspaces)
            return _structured(workspaces.model_dump(mode="json"))
        if params.name == CHOOSE_WORKSPACE.name:
            new = arguments.get("new", False)
            opened = await asyncio.to_thread(default_folder, self.workspace, self.workspaces_path)
            title = NEW_WORKSPACE_TITLE if new else CHOOSE_WORKSPACE_TITLE
            folder = await self._in_dialog(lambda: self._choose_folder(opened, title, WORKSPACE_INSTEAD, not new))
            if folder is not None and new:
                await asyncio.to_thread(make_workspace, folder)
            return _structured({"path": str(folder.resolve()) if folder else None})
        if params.name == FORGET_WORKSPACE.name:
            workspaces = await asyncio.to_thread(self._forget, Path(arguments["path"]))
            return _structured(workspaces.model_dump(mode="json"))
        shown = self._for_call(arguments)
        if params.name == READ_FOLDERS.name:
            models = None if shown is None else shown / MODELS_FOLDER
            folders = AppFolders(settings=self.settings_path.parent, workspace=shown, models=models)
            return _structured(folders.model_dump(mode="json"))
        if params.name == OPEN_FOLDER.name:
            folder = await asyncio.to_thread(self._folder, arguments["folder"], arguments.get("name"), shown)
            await asyncio.to_thread(self._open_folder, folder)
            return _structured({"opened": str(folder)})
        workspace = await asyncio.to_thread(_needed, shown)
        models = workspace / MODELS_FOLDER
        if params.name == LIST_MODELS.name:
            listing = await asyncio.to_thread(self._list_models, workspace)
            return _structured(listing.model_dump(mode="json"))
        if params.name == VIEW_MODEL.name:
            summary = await asyncio.to_thread(self._view_model, arguments["name"], workspace)
            return _structured(summary.model_dump(mode="json"))
        if params.name == CREATE_MODEL.name:
            return await self._start(arguments, "shape", workspace)
        if params.name == RIG_MODEL.name:
            return await self._start(arguments, "rig", workspace)
        if params.name == COLOR_MODEL.name:
            return await self._start(arguments, "color", workspace)
        if params.name == DETAIL_MODEL.name:
            return await self._start(arguments, "detail", workspace)
        if params.name == CHECK_MODEL.name:
            return await self._check(arguments["name"], workspace)
        if params.name == STEER_MODEL.name:
            return await self._steer(arguments, workspace)
        if params.name == RENAME_MODEL.name:
            summary = await asyncio.to_thread(self._rename, arguments["name"], arguments["new_name"], workspace)
            return _structured(summary.model_dump(mode="json"))
        if params.name == DELETE_MODEL.name:
            await asyncio.to_thread(self._delete, arguments["name"], workspace)
            return _text(f"Deleted {arguments['name']}.")
        if params.name == CREATE_FOLDER.name:
            made = await asyncio.to_thread(self._create_folder, arguments["name"], workspace)
            return _structured({"name": made})
        if params.name == MOVE_FOLDER.name:
            moved = await asyncio.to_thread(self._move, arguments["name"], arguments["new_name"], workspace)
            return _structured({"name": moved})
        if params.name == DELETE_FOLDER.name:
            left = await asyncio.to_thread(self._delete_all, arguments["name"], workspace)
            return _structured({"left": left})
        if params.name == SAVE_CLOSED_FOLDERS.name:
            closed = list(dict.fromkeys(arguments["folders"]))
            await asyncio.to_thread(self._update_state, lambda _: {"closed_folders": closed}, models)
            return _structured({"folders": closed})
        if params.name == CANCEL_MODEL.name:
            await asyncio.to_thread(self._cancel_model, arguments["name"], workspace)
            return _text("Stopping; the model's activity shows the run end.")
        if params.name == READ_ACTIVITY.name:
            activity = await asyncio.to_thread(
                self._read_activity, arguments["name"], workspace, arguments.get("after")
            )
            return _structured(activity.model_dump(mode="json"))
        if params.name == READ_TOOL_CALL.name:
            call = await asyncio.to_thread(
                self._read_tool_call, arguments["name"], arguments["run_id"], arguments["call_id"], workspace
            )
            return _structured(call.model_dump(mode="json"))
        if params.name == LIST_INTELLIGENCE.name:
            options = await asyncio.to_thread(self._intelligence, models)
            return _structured(options.model_dump(mode="json"))
        if params.name == CHOOSE_INTELLIGENCE.name:
            options = await asyncio.to_thread(
                self._choose, arguments["mode"], arguments["model"], arguments["reasoning_effort"], models
            )
            return _structured(options.model_dump(mode="json"))
        if params.name == READ_STEPS.name:
            steps = await asyncio.to_thread(read_activity_steps, models)
            return _structured(steps.model_dump(mode="json"))
        if params.name == SAVE_STEP.name:
            steps = await asyncio.to_thread(
                self._save_step, arguments["model_id"], arguments["group"], arguments["open"], workspace
            )
            return _structured(steps.model_dump(mode="json"))
        if params.name == CHOOSE_FILES.name:
            directory = arguments.get("directory")
            opened = Path(directory).expanduser() if directory else await asyncio.to_thread(self._last_folder, models)
            chosen = await self._in_dialog(lambda: self._choose_files(opened, CHOOSE_TITLE, DROP_INSTEAD))
            staged = await self._staged_references(chosen)
            if chosen:
                folder = chosen[0].parent.resolve()
                await asyncio.to_thread(self._update_state, lambda _: {"last_folder": folder}, models)
            return staged
        if params.name == CHOOSE_FOLDER.name:
            opened = await asyncio.to_thread(self._last_folder, models)
            folder = await self._in_dialog(
                lambda: self._choose_folder(opened, CHOOSE_FOLDER_TITLE, DROP_INSTEAD, True)
            )
            return _structured({"path": str(folder.resolve()) if folder else None})
        if params.name == READ_LIBRARY.name:
            library = await asyncio.to_thread(self._library, workspace)
            return _structured(library.model_dump(mode="json"))
        if params.name == SAVE_PINS.name:
            pins = await asyncio.to_thread(self._save_pins, arguments["pins"], models)
            return _structured(pins.model_dump(mode="json"))
        if params.name == LIST_FOLDER.name:
            page = await asyncio.to_thread(
                self._pinned_folder, Path(arguments["path"]), arguments.get("after"), models
            )
            return _structured(page.model_dump(mode="json"))
        if params.name == KEEP_UPLOAD.name:
            kept = await asyncio.to_thread(self._keep, arguments["upload"], models)
            return _structured({"path": str(kept)})
        known = ", ".join(tool.name for tool in [OPEN_APP, *VIEW_TOOLS])
        raise Modeling3dError(f"'{params.name}' is not a tool of this server. The tools are: {known}.")

    async def _ask_windows_app(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        """Ask the Windows app that started this server what the view asked it, which none other can answer."""
        address = self._windows_app
        if name == READ_WINDOWS_APP.name:
            found = await asyncio.to_thread(windows_app.state, address)
            return _structured({"windows_app": found.model_dump(mode="json") if found else None})
        if name == LIST_SKILL_AGENTS.name:
            agents = await asyncio.to_thread(windows_app.list_agents, address)
            return _structured(agents.model_dump(mode="json"))
        if name == CHANGE_WINDOWS_APP.name:
            changed = await asyncio.to_thread(windows_app.change, address, arguments.get("start_at_sign_in"))
        elif name == CHECK_FOR_UPDATE.name:
            changed = await asyncio.to_thread(windows_app.check_for_update, address)
        elif name == INSTALL_UPDATE.name:
            changed = await asyncio.to_thread(windows_app.install_update, address)
        elif name == INSTALL_AGENT_PROVIDER.name:
            changed = await asyncio.to_thread(windows_app.install_agent_provider, address, arguments["agent_provider"])
        elif name == INSTALL_SKILL.name:
            changed = await asyncio.to_thread(
                windows_app.install_skill, address, arguments["agents"], arguments["mode"]
            )
        else:
            changed = await asyncio.to_thread(windows_app.remove_skill, address)
        return _structured(changed.model_dump(mode="json"))

    async def _start(self, arguments: dict[str, Any], mode: ModelMode, workspace: Path) -> CallToolResult:
        """Start a run that shapes, rigs, or colors the model in `workspace`, with what the view sent."""
        models = workspace / MODELS_FOLDER
        uploads: list[str] = arguments.get("uploads") or []
        references = [await asyncio.to_thread(_staged, upload) for upload in uploads]
        references += await asyncio.to_thread(
            self._model_references, arguments.get("reference_models") or [], workspace
        )
        start = self._starts[mode]
        created = mode == "shape" and not (models / arguments["name"]).exists()
        # Only shaping takes budgets; the other modes work to the model's own.
        budgets: dict[str, Any] = {}
        if mode == "shape":
            screen_size = arguments.get("screen_size", NOT_GIVEN)
            budgets = {
                "max_triangles": arguments.get("max_triangles", NOT_GIVEN),
                "max_draw_calls": arguments.get("max_draw_calls", NOT_GIVEN),
                "screen_size": (screen_size[0], screen_size[1]) if isinstance(screen_size, list) else screen_size,
            }
        run = await start(
            prompt=arguments.get("prompt"),
            name=arguments["name"],
            workspace=workspace,
            references=references,
            resume_session=arguments.get("resume_session", False),
            agent_provider=arguments.get("agent_provider"),
            model=arguments.get("model"),
            reasoning_effort=arguments.get("reasoning_effort", DEFAULT_REASONING_EFFORT),
            origin=ORIGIN,
            detach=True,
            **budgets,
        )
        await asyncio.to_thread(self._remember_sent, uploads, models)
        # Cleared only once the run has started, having copied them into the model: a request that is refused is
        # usually sent again, with the same references.
        await self._clear(uploads)
        if created:
            await asyncio.to_thread(self._update_state, lambda _: {"last_prompt": arguments["prompt"]}, models)
        # Not recorded as viewed: the run starts long after it is asked for, by when the person may be viewing another.
        summary = await asyncio.to_thread(self._summary, run.name, workspace)
        return _structured(summary.model_dump(mode="json"))

    async def _check(self, name: str, workspace: Path) -> CallToolResult:
        """The report of the model's check under way, or of a new one, once it ends or the call has waited long enough.

        Each check runs to its end in a thread of its own, so one a call stopped waiting on is there for the next call.
        """
        target = workspace / MODELS_FOLDER / name
        with self._lock:
            future = self._checks.get(target)
            if future is None:
                future = self._checks[target] = concurrent.futures.Future()
                threading.Thread(target=self._run_check, args=(name, workspace, future), daemon=True).start()
        done, _ = await asyncio.to_thread(concurrent.futures.wait, [future], CHECK_WAIT_SECONDS)
        if not done:
            return _structured({"checking": True})
        with self._lock:
            if self._checks.get(target) is future:
                del self._checks[target]
        return _structured({"report": future.result().model_dump(mode="json")})

    def _rename(self, name: str, new_name: str, workspace: Path) -> ModelSummary:
        self._not_checking(name, "renamed", workspace)
        return self._rename_model(name, new_name, workspace)

    def _delete(self, name: str, workspace: Path) -> None:
        self._not_checking(name, "deleted", workspace)
        self._delete_model(name, workspace)

    def _move(self, folder: str, new_name: str, workspace: Path) -> str:
        for name in self._inside(folder, workspace):
            self._not_checking(name, "moved", workspace)
        return self._move_folder(folder, new_name, workspace)

    def _delete_all(self, folder: str, workspace: Path) -> list[str]:
        for name in self._inside(folder, workspace):
            self._not_checking(name, "deleted", workspace)
        return self._delete_folder(folder, workspace)

    def _inside(self, folder: str, workspace: Path) -> list[str]:
        return [
            model.name for model in self._list_models(workspace).models if model.name.startswith(f"{folder}/")
        ]

    def _not_checking(self, name: str, done: str, workspace: Path) -> None:
        """Refuse while the model's check runs, since it writes into the model's directory and cannot be stopped."""
        target = workspace / MODELS_FOLDER / name
        with self._lock:
            future = self._checks.get(target)
            if future is not None and not future.done():
                raise Modeling3dError(
                    f"Model {name} is being checked in the app, so it cannot be {done} now. Try again once the "
                    "check ends.",
                    "model-busy",
                    name,
                )
            # One that ended unread is of the model as it was, and must not answer for another by its name.
            self._checks.pop(target, None)

    def _run_check(self, name: str, workspace: Path, future: concurrent.futures.Future[ModelCheck]) -> None:
        try:
            future.set_result(self._check_model(name, workspace))
        except Exception as error:
            future.set_exception(error)

    async def _steer(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        uploads: list[str] = arguments.get("uploads") or []
        references = [await asyncio.to_thread(_staged, upload) for upload in uploads]
        await asyncio.to_thread(
            self._steer_model, arguments["name"], arguments["message"], workspace, ORIGIN, references
        )
        await asyncio.to_thread(self._remember_sent, uploads, workspace / MODELS_FOLDER)
        # As for a request: kept until the message has them, since one that is refused is usually sent again.
        await self._clear(uploads)
        return _text("Sent; the model's activity shows it once its agent has it.")

    async def _in_dialog[Chosen](self, ask: Callable[[], Chosen]) -> Chosen:
        """What the person chose in the dialog `ask` shows, one dialog at a time."""
        with self._lock:
            if self._choosing:
                raise Modeling3dError("A file dialog is already showing. Choose there or cancel it, then try again.")
            self._choosing = True
        try:
            return await asyncio.to_thread(ask)
        finally:
            with self._lock:
                self._choosing = False

    async def _staged_references(self, paths: list[Path]) -> CallToolResult:
        files = [await asyncio.to_thread(self._stage, path) for path in paths]
        return _structured({"files": [file.model_dump(mode="json") for file in files]})

    def _library(self, workspace: Path) -> AppLibrary:
        state = self._app_state(workspace / MODELS_FOLDER)
        return AppLibrary(
            **dict(state.pins),
            used=used_here(state.used, self._list_models(workspace).models),
            last_prompt=state.last_prompt,
            closed_folders=state.closed_folders,
            default_prompts=self._default_prompts,
        )

    def _pinned_folder(self, path: Path, after: str | None, models: Path) -> ReferenceFolderPage:
        pinned = [folder.path for folder in self._app_state(models).pins.folders if folder.shows == "files"]
        if path not in pinned:
            raise Modeling3dError(
                f"{path} is not a folder pinned to show its files. Those pinned so are: "
                f"{', '.join(str(folder) for folder in pinned) or 'none'}."
            )
        return list_folder(path, after)

    def _save_pins(self, pins: dict[str, Any], models: Path) -> AppPins:
        """Keep `pins` for the models directory `models`, replacing those kept before, and clear what was kept for
        pins gone."""
        checked = check_pins(pins)
        self._update_state(lambda state: {"pins": checked}, models)
        clear_unpinned(models, checked)
        return checked

    def _save_step(self, model_id: str, group: str, opened: bool, workspace: Path) -> AppSteps:
        """Keep a group of steps in a model's activity as opened or closed, one change at a time."""
        models = {model.id for model in self._list_models(workspace).models}
        with self._lock:
            return save_activity_step(workspace / MODELS_FOLDER, model_id, group, opened, models)

    def _keep(self, upload: str, models: Path) -> Path:
        return keep(_staged(upload), models)

    def _last_folder(self, models: Path) -> Path:
        """Where the file dialogs open: where files were last chosen from, while it is there, else the home folder."""
        folder = self._app_state(models).last_folder
        return folder if folder is not None and folder.is_dir() else Path.home()

    def _remember_sent(self, uploads: list[str], models: Path) -> None:
        """Remember what the sent `uploads` were staged from on this machine as used in the models directory
        `models`, so what is picked and left out again is not."""
        with self._lock:
            sources = [source for upload in uploads if (source := self._uploads.get(upload)) is not None]
        if sources:
            self._update_state(lambda state: {"used": remember(state.used, sources)}, models)

    def _update_state(self, change: Callable[[AppState], dict[str, Any]], models: Path) -> None:
        """Change what the app remembers in the models directory `models`, one change at a time."""
        with self._lock:
            state = self._app_state(models)
            try:
                write_app_state(models, state.model_copy(update=change(state)))
            except OSError as error:
                raise Modeling3dError(
                    f"Could not save what the app remembers to {app_state_path(models)}: {error}. Check that the "
                    "folder can be written."
                ) from None

    def _stage(self, path: Path) -> StagedReference:
        """Stage a file or folder on this machine as an upload of its own, with a preview when it is an image."""
        source = path.expanduser().resolve()
        if not source.is_file() and not source.is_dir():
            raise Modeling3dError(
                f"{path} is not a file or a folder on this machine. If it moved, add it again from where it is now.",
                "missing-reference",
            )
        upload = uuid.uuid4().hex
        target = _upload_folder(upload) / source.name
        try:
            target.parent.mkdir(parents=True)
            with self._lock:
                self._uploads[upload] = source
            if source.is_dir():
                shutil.copytree(source, target, ignore=STAGE_SKIPPED)
                held = [file for file in target.rglob("*") if file.is_file()]
                size, files, preview = sum(file.stat().st_size for file in held), len(held), None
            else:
                shutil.copy2(source, target)
                size, files = target.stat().st_size, 1
                kind = PREVIEW_TYPES.get(source.suffix.lower())
                preview = (
                    f"data:{kind};base64,{base64.b64encode(target.read_bytes()).decode('ascii')}"
                    if kind and size <= PREVIEW_BYTES
                    else None
                )
        except OSError as error:
            raise Modeling3dError(f"Could not take {path}: {error}. Add it again, or drop it onto the app.") from None
        return StagedReference(
            upload=upload,
            name=source.name,
            path=source,
            kind="folder" if source.is_dir() else "file",
            size=size,
            files=files,
            preview=preview,
        )

    async def _clear(self, uploads: list[str]) -> None:
        for upload in uploads:
            await asyncio.to_thread(shutil.rmtree, UPLOADS / upload, True)
            with self._lock:
                self._uploads.pop(upload, None)

    def _receive(self, upload: str, path: str, offset: int, data: str) -> int:
        """Write a piece of an upload's file at `offset`, and return how much of the file has arrived."""
        folder = _upload_folder(upload)
        parts = re.split(r"[\\/]", path)
        if any(part in ("", ".", "..") or ":" in part or "\0" in part for part in parts):
            raise Modeling3dError(
                f"The reference {path!r} is not a file's name or its path in a folder. Add it again.", "bad-upload"
            )
        try:
            piece = base64.b64decode(data, validate=True)
        except binascii.Error:
            raise Modeling3dError(
                f"The reference {path} did not arrive as base64. Add it again.", "bad-upload"
            ) from None
        target = folder.joinpath(*parts)
        try:
            arrived = target.stat().st_size if target.is_file() else 0
            if offset > arrived:
                raise Modeling3dError(
                    f"A piece of {path} arrived at byte {offset}, but only {arrived} bytes had. Send it from byte "
                    f"{arrived}.",
                    "bad-upload",
                )
            with self._lock:
                self._uploads.setdefault(upload, None)
            target.parent.mkdir(parents=True, exist_ok=True)
            # A piece sent again, after a reply that never came back, lands where it did the first time.
            with target.open("r+b" if offset > 0 else "wb") as file:
                file.seek(offset)
                file.write(piece)
                file.truncate()
                return file.tell()
        except OSError as error:
            raise Modeling3dError(
                f"Could not keep the reference {path}: {error}. Add it again.", "bad-upload"
            ) from None

    def _intelligence(self, models: Path) -> AppIntelligence:
        options = self._list_intelligence()
        offered = {
            mode: choice
            for mode, choice in self._app_state(models).last_intelligence.items()
            if any(
                model.id == choice.model and choice.reasoning_effort in model.reasoning_efforts
                for model in options.models
            )
        }
        return AppIntelligence(models=options.models, defaults=options.defaults, chosen=offered)

    def _choose(self, mode: ModelMode, model: str, reasoning_effort: str, models: Path) -> AppIntelligence:
        options = self._list_intelligence()
        picked = next((candidate for candidate in options.models if candidate.id == model), None)
        if picked is None:
            known = ", ".join(candidate.id for candidate in options.models) or "none"
            raise Modeling3dError(
                f"{model!r} is not a model the app offers. It offers: {known}.", "no-such-intelligence-model"
            )
        effort = next((candidate for candidate in picked.reasoning_efforts if candidate == reasoning_effort), None)
        if effort is None:
            raise Modeling3dError(
                f"{reasoning_effort!r} is not a reasoning effort {picked.id} takes. Pass one of: "
                f"{', '.join(picked.reasoning_efforts)}.",
                "bad-reasoning-effort",
            )
        choice = IntelligenceChoice(agent_provider=picked.agent_provider, model=picked.id, reasoning_effort=effort)
        self._update_state(lambda state: {"last_intelligence": {**state.last_intelligence, mode: choice}}, models)
        return self._intelligence(models)

    def _app_state(self, models: Path) -> AppState:
        """What the person pinned, picked, and used in the app in the models directory `models`; nothing when it was
        never written or cannot be read."""
        return read_app_state(models) or AppState()

    def _folder(self, folder: str, name: str | None, shown: Path | None) -> Path:
        if folder == "settings":
            return self.settings_path.parent
        if folder == "workspace":
            return _needed(shown)
        if folder == "models":
            return _needed(shown) / MODELS_FOLDER
        if folder == "model-folder" and name is not None:
            listing = self._list_models(_needed(shown))
            if name not in listing.folders:
                raise Modeling3dError(
                    f"There is no folder named {name!r} in {listing.directory}. The folders there: "
                    f"{', '.join(listing.folders) or 'none'}.",
                    "no-such-folder",
                    name,
                )
            return listing.directory / name
        if folder != "model" or name is None:
            raise Modeling3dError(
                f"There is no app folder {folder!r}{'' if name is None else f' named {name!r}'}. Pass `settings`, "
                "`workspace`, `models`, or `model` or `model-folder` with its `name`."
            )
        return self._summary(name, _needed(shown)).directory

    def _summary(self, name: str, workspace: Path) -> ModelSummary:
        listing = self._list_models(workspace)
        summary = next((model for model in listing.models if model.name == name), None)
        if summary is None:
            known = ", ".join(model.name for model in listing.models) or "none"
            raise Modeling3dError(
                f"There is no model named {name!r} in {listing.directory}. The models there: {known}.",
                "no-such-model",
                name,
            )
        return summary

    def _model_references(self, names: list[str], workspace: Path) -> list[Path]:
        """The files that stand for each named model in `workspace` as a reference: its script, its GLB, and its first
        render."""
        models = {model.name: model for model in self._list_models(workspace).models}
        paths: list[Path] = []
        for name in names:
            files = models[name].files if name in models else []
            own = [file for file in files if PurePosixPath(file).suffix in REFERENCE_TYPES]
            if not own:
                raise Modeling3dError(
                    f"There is no built model named {name!r} in {workspace / MODELS_FOLDER} to work from.",
                    "no-reference-model",
                    name,
                )
            renders = [file for file in files if file.startswith("renders/") and _image(file)]
            paths += [models[name].directory / file for file in [*own, *renders[:1]]]
        return paths

    async def _open_app(
        self, ctx: ServerRequestContext[Any], params: CallToolRequestParams
    ) -> CallToolResult | InputRequiredResult:
        workspace = (params.arguments or {}).get("workspace")
        if workspace is not None:
            await asyncio.to_thread(self._switch, Path(workspace))
        app = await asyncio.to_thread(self.open)
        embedded = client_supports_apps(ctx)
        answer = (params.input_responses or {}).get(OPEN_REQUEST)
        opened = isinstance(answer, ElicitResult) and answer.action == "accept"
        if not embedded and not self._offered and _takes_url_elicitation(ctx):
            self._offered = True
            message = "Open the 3D Modeling app to watch the work and steer it."
            elicitation_id = str(uuid.uuid4())
            # Before 2026-07-28 the server asks mid-call; from it on, the server returns the question and the client
            # retries the call with the answer.
            if not ctx.session.can_send_request:
                request = ElicitRequestURLParams(message=message, url=app.url, elicitation_id=elicitation_id)
                return InputRequiredResult(input_requests={OPEN_REQUEST: ElicitRequest(params=request)})
            try:
                response = await ctx.session.elicit_url(message, app.url, elicitation_id)
            except MCPError:
                response = None
            opened = response is not None and response.action == "accept"
        if embedded:
            where = f"The app is shown to the user inline, and at {app.url} for a browser."
        elif opened:
            where = f"The user opened the app at {app.url}."
        else:
            where = f"Give the user this URL to open the app: {app.url}"
        if self.workspace is None:
            return _text(
                f"{where} It shows no workspace yet: the user picks one there, or call `open_app` again with "
                "`workspace`."
            )
        # The session's commands run in its own project, so they need the workspace named when the app shows another.
        elsewhere = self.workspace != Path.cwd().resolve()
        commands = f' Pass `--workspace "{self.workspace}"` to those commands for its models.' if elsewhere else ""
        return _text(
            f"{where} It shows the models in the workspace {self.workspace}. There the user creates models, asks for "
            f"changes, and steers and stops runs themselves. {SEES_THE_APP}{commands}"
        )


def _needed(workspace: Path | None) -> Path:
    """`workspace`, refusing a call that needs one before one is picked, or once its folder is gone, which a write
    there would make again, empty."""
    if workspace is None:
        raise Modeling3dError(
            "The app shows no workspace yet. Pick one in it, or open it with `workspace` naming the project's "
            "top-level directory.",
            "no-workspace",
        )
    if not workspace.is_dir():
        raise Modeling3dError(
            f"The workspace {workspace} is no longer a folder. Pick another in the app, or open it with `workspace`.",
            "no-such-workspace",
        )
    return workspace


def _upload_folder(upload: str) -> Path:
    if not UPLOAD_ID.fullmatch(upload):
        raise Modeling3dError(
            f"{upload!r} is not an upload id: name each upload with 16 to 64 lowercase hex digits.", "bad-upload"
        )
    return UPLOADS / upload


def _staged(upload: str) -> Path:
    """The file or folder an upload holds, as a reference to work from."""
    folder = _upload_folder(upload)
    held = list(folder.iterdir()) if folder.is_dir() else []
    if len(held) != 1:
        raise Modeling3dError(
            f"The upload {upload} holds {'more than one file or folder' if held else 'nothing'}; uploads are cleared "
            "when the app closes. Add the reference again.",
            "bad-upload",
        )
    return held[0]


def clear_old_uploads(now: float) -> None:
    """Clear the uploads apps left behind, such as one that was killed, once they are past their lifetime at `now`."""
    if not UPLOADS.is_dir():
        return
    for folder in UPLOADS.iterdir():
        with contextlib.suppress(OSError):
            if now - folder.stat().st_mtime > UPLOAD_LIFETIME_SECONDS:
                shutil.rmtree(folder, ignore_errors=True)


def _in_reference_folder(summary: ModelSummary, path: str) -> bool:
    """Whether `path` is a file the view reads inside one of the folders the model was given, which it lists alone."""
    if PurePosixPath(path).suffix.lower() not in MODEL_FILE_TYPES:
        return False
    target = (summary.directory / path).resolve()
    return target.is_file() and any(
        target.is_relative_to((summary.directory / folder).resolve())
        for folder in summary.references
        if folder.endswith("/")
    )


def _image(path: str) -> bool:
    return MODEL_FILE_TYPES.get(PurePosixPath(path).suffix.lower(), "").startswith("image/")


def _text(text: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=text)])


def _structured(structured: dict[str, Any]) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=json.dumps(structured))], structured_content=structured
    )


def _takes_url_elicitation(ctx: ServerRequestContext[Any]) -> bool:
    capabilities = ctx.session.client_capabilities
    return (
        capabilities is not None and capabilities.elicitation is not None and capabilities.elicitation.url is not None
    )
