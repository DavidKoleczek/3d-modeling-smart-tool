"""The app's MCP server: the tool that opens the app, the tools its view calls, and the view as an MCP App resource."""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
import contextlib
from dataclasses import dataclass
import json
from pathlib import Path, PurePosixPath
import threading
from typing import Any, Protocol
from urllib.parse import unquote
import uuid

from mcp import MCPError
from mcp.server import Server, ServerRequestContext
from mcp.server.apps import APP_MIME_TYPE, EXTENSION_ID, client_supports_apps
from mcp.types import (
    INVALID_PARAMS,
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

from modeling_3d.capabilities.app import resources, windows_app
from modeling_3d.capabilities.app.checks import CheckRunner
from modeling_3d.capabilities.app.server import App, serve_app, view
from modeling_3d.capabilities.app.settings import read_app_settings, save_app_settings
from modeling_3d.capabilities.app.state import AppStateStore
from modeling_3d.capabilities.app.steps import read_activity_steps, save_activity_step
from modeling_3d.capabilities.app.tools.common import (
    MODEL_FILE,
    MODEL_FILE_PREFIX,
    OPEN_APP,
    REFERENCE_FILE,
    REFERENCE_FILE_PREFIX,
    VIEW,
    VIEW_META,
    VIEW_URI,
)
from modeling_3d.capabilities.app.tools.folders import (
    CREATE_FOLDER,
    DELETE_FOLDER,
    MOVE_FOLDER,
    OPEN_FOLDER,
    READ_FOLDERS,
    SAVE_CLOSED_FOLDERS,
)
from modeling_3d.capabilities.app.tools.library import (
    CHOOSE_FILES,
    CHOOSE_FOLDER,
    CHOOSE_INTELLIGENCE,
    KEEP_UPLOAD,
    LIST_FOLDER,
    LIST_INTELLIGENCE,
    READ_LIBRARY,
    SAVE_PINS,
    STAGE_FILES,
    UPLOAD_REFERENCE,
)
from modeling_3d.capabilities.app.tools.models import (
    CANCEL_MODEL,
    CHECK_MODEL,
    COLOR_MODEL,
    CREATE_MODEL,
    DELETE_MODEL,
    DETAIL_MODEL,
    LIST_MODELS,
    READ_ACTIVITY,
    READ_TOOL_CALL,
    RENAME_MODEL,
    RIG_MODEL,
    STEER_MODEL,
    VIEW_MODEL,
)
from modeling_3d.capabilities.app.tools.registry import VIEW_TOOLS
from modeling_3d.capabilities.app.tools.windows import (
    CHANGE_WINDOWS_APP,
    CHECK_FOR_UPDATE,
    INSTALL_AGENT_PROVIDER,
    INSTALL_SKILL,
    INSTALL_UPDATE,
    LIST_SKILL_AGENTS,
    READ_WINDOWS_APP,
    WINDOWS_APP_TOOLS,
)
from modeling_3d.capabilities.app.tools.workspace import (
    CHOOSE_WORKSPACE,
    FORGET_WORKSPACE,
    LIST_AGENT_PROVIDERS,
    OPEN_WORKSPACE,
    READ_SETTINGS,
    READ_STEPS,
    READ_WORKSPACES,
    SAVE_SETTINGS,
    SAVE_STEP,
)
from modeling_3d.capabilities.app.uploads import UploadStore, staged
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
    AppSteps,
    AppWorkspaces,
    DefaultPrompt,
    IntelligenceModels,
    ModelActivity,
    ModelCheck,
    Modeling3dError,
    ModelListing,
    ModelMode,
    ModelSummary,
    ToolCall,
)

# A model's own files that stand for it as a reference, beside its first render: its script and its GLB.
REFERENCE_TYPES = (".py", ".glb")
CHOOSE_TITLE = "Choose references"
CHOOSE_FOLDER_TITLE = "Choose a folder to pin"
DROP_INSTEAD = "Drop or paste the files onto the app instead."
CHOOSE_WORKSPACE_TITLE = "Choose a workspace, your project's top-level folder"
NEW_WORKSPACE_TITLE = "Choose or make a folder for the new workspace"
WORKSPACE_INSTEAD = "Start the app on the folder instead, with `modeling-3d app --workspace <folder>`."
# The key `open_app` files its request to open the browser under, when the client answers by retrying the call.
OPEN_REQUEST = "open"
# Who the model's activity shows as asking, for everything done in the app.
ORIGIN = "app"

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


class Started(Protocol):
    """What the view needs of a started run: the model it works on."""

    name: str


@dataclass(frozen=True)
class AppCapabilities:
    """The library capabilities and OS helpers wired into `AppServer`, keeping it a thin surface."""

    list_models: Callable[[Path], ModelListing]
    view_model: Callable[[str, Path], ModelSummary]
    rename_model: Callable[[str, str, Path], ModelSummary]
    delete_model: Callable[[str, Path], None]
    create_folder: Callable[[str, Path], str]
    move_folder: Callable[[str, str, Path], str]
    delete_folder: Callable[[str, Path], list[str]]
    create_model: Callable[..., Awaitable[Started]]
    rig_model: Callable[..., Awaitable[Started]]
    color_model: Callable[..., Awaitable[Started]]
    detail_model: Callable[..., Awaitable[Started]]
    check_model: Callable[[str, Path], ModelCheck]
    steer_model: Callable[[str, str, Path, str, list[Path]], None]
    cancel_model: Callable[[str, Path], None]
    read_activity: Callable[[str, Path, str | None], ModelActivity]
    read_tool_call: Callable[[str, str, str, Path], ToolCall]
    list_intelligence: Callable[[], IntelligenceModels]
    list_agent_providers: Callable[[], AgentProviders]
    default_prompts: Mapping[ModelMode, DefaultPrompt]
    settings_path: Path
    workspaces_path: Path
    open_folder: Callable[[Path], None]
    choose_files: Callable[[Path, str, str], list[Path]]
    choose_folder: Callable[[Path, str, str, bool], Path | None]
    windows_app: WindowsAppAddress | None


class AppServer:
    """The app's MCP server, and the browser host page once it is open.

    Serve `server` over any MCP transport. Several at once share this state, so the browser host page reaches the
    same server the agent's session does. The capabilities the view calls are passed in, so this stays a surface.
    """

    def __init__(self, server_name: str, version: str, workspace: Path | None, capabilities: AppCapabilities) -> None:
        self._caps = capabilities
        # None until one is picked, when none was given and none opened before is still a folder.
        self.workspace = workspace if workspace is not None else last_workspace(capabilities.workspaces_path)
        self.settings_path = capabilities.settings_path
        self.workspaces_path = capabilities.workspaces_path
        self._starts: dict[ModelMode, Callable[..., Awaitable[Started]]] = {
            "shape": capabilities.create_model,
            "rig": capabilities.rig_model,
            "color": capabilities.color_model,
            "detail": capabilities.detail_model,
        }
        self._lock = threading.Lock()
        self._choosing = False
        self._uploads = UploadStore(self._lock)
        self._checks = CheckRunner(capabilities.check_model, self._lock)
        self._state = AppStateStore(
            capabilities.list_models, capabilities.list_intelligence, capabilities.default_prompts, self._lock
        )
        self._app: App | None = None
        self._offered = False
        self._global_handlers: dict[str, Callable[[dict[str, Any]], Awaitable[CallToolResult]]] = {
            UPLOAD_REFERENCE.name: self._handle_upload,
            STAGE_FILES.name: self._handle_stage_files,
            READ_SETTINGS.name: self._handle_read_settings,
            SAVE_SETTINGS.name: self._handle_save_settings,
            LIST_AGENT_PROVIDERS.name: self._handle_list_agent_providers,
            READ_WORKSPACES.name: self._handle_read_workspaces,
            OPEN_WORKSPACE.name: self._handle_open_workspace,
            CHOOSE_WORKSPACE.name: self._handle_choose_workspace,
            FORGET_WORKSPACE.name: self._handle_forget_workspace,
        }
        self._workspace_handlers: dict[str, Callable[[dict[str, Any], Path], Awaitable[CallToolResult]]] = {
            LIST_MODELS.name: self._handle_list_models,
            VIEW_MODEL.name: self._handle_view_model,
            CREATE_MODEL.name: lambda args, ws: self._start(args, "shape", ws),
            RIG_MODEL.name: lambda args, ws: self._start(args, "rig", ws),
            COLOR_MODEL.name: lambda args, ws: self._start(args, "color", ws),
            DETAIL_MODEL.name: lambda args, ws: self._start(args, "detail", ws),
            CHECK_MODEL.name: self._handle_check_model,
            STEER_MODEL.name: self._steer,
            RENAME_MODEL.name: self._handle_rename_model,
            DELETE_MODEL.name: self._handle_delete_model,
            CREATE_FOLDER.name: self._handle_create_folder,
            MOVE_FOLDER.name: self._handle_move_folder,
            DELETE_FOLDER.name: self._handle_delete_folder,
            SAVE_CLOSED_FOLDERS.name: self._handle_save_closed_folders,
            CANCEL_MODEL.name: self._handle_cancel_model,
            READ_ACTIVITY.name: self._handle_read_activity,
            READ_TOOL_CALL.name: self._handle_read_tool_call,
            LIST_INTELLIGENCE.name: self._handle_list_intelligence,
            CHOOSE_INTELLIGENCE.name: self._handle_choose_intelligence,
            READ_STEPS.name: self._handle_read_steps,
            SAVE_STEP.name: self._handle_save_step,
            CHOOSE_FILES.name: self._handle_choose_files,
            CHOOSE_FOLDER.name: self._handle_choose_folder,
            READ_LIBRARY.name: self._handle_read_library,
            SAVE_PINS.name: self._handle_save_pins,
            LIST_FOLDER.name: self._handle_list_folder,
            KEEP_UPLOAD.name: self._handle_keep_upload,
        }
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
        self._uploads.clear_all()

    # region: MCP registration and routing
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
        if params.uri.startswith(MODEL_FILE_PREFIX):
            try:
                workspace = _needed(self.workspace)
                name = unquote(params.uri.removeprefix(MODEL_FILE_PREFIX).partition("/")[0])
                summary = await asyncio.to_thread(self._summary, name, workspace)
                return await asyncio.to_thread(resources.read_model_file, params.uri, summary)
            except Modeling3dError as error:
                raise MCPError(INVALID_PARAMS, str(error)) from None
        if params.uri.startswith(REFERENCE_FILE_PREFIX):
            try:
                workspace = _needed(self.workspace)
                state = await asyncio.to_thread(self._state.state, workspace / MODELS_FOLDER)
                return await asyncio.to_thread(resources.read_reference_file, params.uri, workspace, state)
            except Modeling3dError as error:
                raise MCPError(INVALID_PARAMS, str(error)) from None
        raise MCPError(
            INVALID_PARAMS,
            f"'{params.uri}' is not a resource of this server. It has {VIEW_URI}, each model's GLB, renders, and "
            f"reference images at {MODEL_FILE.uri_template}, and the images the app offers to work from at "
            f"{REFERENCE_FILE.uri_template}.",
        )

    async def _call_tool_or_explain(
        self, ctx: ServerRequestContext[Any], params: CallToolRequestParams
    ) -> CallToolResult | InputRequiredResult:
        # A low-level handler's exception is a protocol error the model never reads, so a named failure is a result.
        try:
            return await self._call_tool(ctx, params)
        except Modeling3dError as error:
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
        if params.name in WINDOWS_APP_TOOLS:
            return await self._ask_windows_app(params.name, arguments)
        if (global_handler := self._global_handlers.get(params.name)) is not None:
            return await global_handler(arguments)
        shown = self._for_call(arguments)
        if params.name == READ_FOLDERS.name:
            models = None if shown is None else shown / MODELS_FOLDER
            return _structured(
                AppFolders(settings=self.settings_path.parent, workspace=shown, models=models).model_dump(mode="json")
            )
        if params.name == OPEN_FOLDER.name:
            folder = await asyncio.to_thread(self._folder, arguments["folder"], arguments.get("name"), shown)
            await asyncio.to_thread(self._caps.open_folder, folder)
            return _structured({"opened": str(folder)})
        workspace = await asyncio.to_thread(_needed, shown)
        if (workspace_handler := self._workspace_handlers.get(params.name)) is not None:
            return await workspace_handler(arguments, workspace)
        known = ", ".join(tool.name for tool in [OPEN_APP, *VIEW_TOOLS])
        raise Modeling3dError(f"'{params.name}' is not a tool of this server. The tools are: {known}.")

    # endregion

    # region: Global tool handlers
    async def _handle_upload(self, arguments: dict[str, Any]) -> CallToolResult:
        received = await asyncio.to_thread(
            self._uploads.receive, arguments["upload"], arguments["path"], arguments["offset"], arguments["data"]
        )
        return _structured({"received": received})

    async def _handle_stage_files(self, arguments: dict[str, Any]) -> CallToolResult:
        return await self._staged_references([Path(path) for path in arguments["paths"]])

    async def _handle_read_settings(self, arguments: dict[str, Any]) -> CallToolResult:
        settings = await asyncio.to_thread(read_app_settings, self.settings_path)
        return _structured(settings.model_dump(mode="json"))

    async def _handle_save_settings(self, arguments: dict[str, Any]) -> CallToolResult:
        settings = await asyncio.to_thread(save_app_settings, arguments["settings"], self.settings_path)
        return _structured(settings.model_dump(mode="json"))

    async def _handle_list_agent_providers(self, arguments: dict[str, Any]) -> CallToolResult:
        providers = await asyncio.to_thread(self._caps.list_agent_providers)
        return _structured(providers.model_dump(mode="json"))

    async def _handle_read_workspaces(self, arguments: dict[str, Any]) -> CallToolResult:
        workspaces = await asyncio.to_thread(self._workspaces)
        return _structured(workspaces.model_dump(mode="json"))

    async def _handle_open_workspace(self, arguments: dict[str, Any]) -> CallToolResult:
        await asyncio.to_thread(self._switch, Path(arguments["path"]))
        await asyncio.to_thread(self._record)
        workspaces = await asyncio.to_thread(self._workspaces)
        return _structured(workspaces.model_dump(mode="json"))

    async def _handle_choose_workspace(self, arguments: dict[str, Any]) -> CallToolResult:
        new = arguments.get("new", False)
        opened = await asyncio.to_thread(default_folder, self.workspace, self.workspaces_path)
        title = NEW_WORKSPACE_TITLE if new else CHOOSE_WORKSPACE_TITLE
        folder = await self._in_dialog(lambda: self._caps.choose_folder(opened, title, WORKSPACE_INSTEAD, not new))
        if folder is not None and new:
            await asyncio.to_thread(make_workspace, folder)
        return _structured({"path": str(folder.resolve()) if folder else None})

    async def _handle_forget_workspace(self, arguments: dict[str, Any]) -> CallToolResult:
        workspaces = await asyncio.to_thread(self._forget, Path(arguments["path"]))
        return _structured(workspaces.model_dump(mode="json"))

    async def _ask_windows_app(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        address = self._caps.windows_app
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

    # endregion

    # region: Workspace-scoped tool handlers
    async def _handle_list_models(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        listing = await asyncio.to_thread(self._caps.list_models, workspace)
        return _structured(listing.model_dump(mode="json"))

    async def _handle_view_model(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        summary = await asyncio.to_thread(self._caps.view_model, arguments["name"], workspace)
        return _structured(summary.model_dump(mode="json"))

    async def _handle_check_model(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        return _structured(await self._checks.check(arguments["name"], workspace))

    async def _handle_rename_model(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        summary = await asyncio.to_thread(self._rename, arguments["name"], arguments["new_name"], workspace)
        return _structured(summary.model_dump(mode="json"))

    async def _handle_delete_model(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        await asyncio.to_thread(self._delete, arguments["name"], workspace)
        return _text(f"Deleted {arguments['name']}.")

    async def _handle_create_folder(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        made = await asyncio.to_thread(self._caps.create_folder, arguments["name"], workspace)
        return _structured({"name": made})

    async def _handle_move_folder(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        moved = await asyncio.to_thread(self._move, arguments["name"], arguments["new_name"], workspace)
        return _structured({"name": moved})

    async def _handle_delete_folder(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        left = await asyncio.to_thread(self._delete_all, arguments["name"], workspace)
        return _structured({"left": left})

    async def _handle_save_closed_folders(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        closed = list(dict.fromkeys(arguments["folders"]))
        await asyncio.to_thread(self._state.update, lambda _: {"closed_folders": closed}, workspace / MODELS_FOLDER)
        return _structured({"folders": closed})

    async def _handle_cancel_model(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        await asyncio.to_thread(self._caps.cancel_model, arguments["name"], workspace)
        return _text("Stopping; the model's activity shows the run end.")

    async def _handle_read_activity(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        activity = await asyncio.to_thread(
            self._caps.read_activity, arguments["name"], workspace, arguments.get("after")
        )
        return _structured(activity.model_dump(mode="json"))

    async def _handle_read_tool_call(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        call = await asyncio.to_thread(
            self._caps.read_tool_call, arguments["name"], arguments["run_id"], arguments["call_id"], workspace
        )
        return _structured(call.model_dump(mode="json"))

    async def _handle_list_intelligence(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        options = await asyncio.to_thread(self._state.intelligence, workspace / MODELS_FOLDER)
        return _structured(options.model_dump(mode="json"))

    async def _handle_choose_intelligence(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        options = await asyncio.to_thread(
            self._state.choose_intelligence,
            arguments["mode"],
            arguments["model"],
            arguments["reasoning_effort"],
            workspace / MODELS_FOLDER,
        )
        return _structured(options.model_dump(mode="json"))

    async def _handle_read_steps(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        steps = await asyncio.to_thread(read_activity_steps, workspace / MODELS_FOLDER)
        return _structured(steps.model_dump(mode="json"))

    async def _handle_save_step(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        steps = await asyncio.to_thread(
            self._save_step, arguments["model_id"], arguments["group"], arguments["open"], workspace
        )
        return _structured(steps.model_dump(mode="json"))

    async def _handle_choose_files(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        models = workspace / MODELS_FOLDER
        directory = arguments.get("directory")
        opened = Path(directory).expanduser() if directory else await asyncio.to_thread(self._state.last_folder, models)
        chosen = await self._in_dialog(lambda: self._caps.choose_files(opened, CHOOSE_TITLE, DROP_INSTEAD))
        result = await self._staged_references(chosen)
        if chosen:
            folder = chosen[0].parent.resolve()
            await asyncio.to_thread(self._state.update, lambda _: {"last_folder": folder}, models)
        return result

    async def _handle_choose_folder(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        opened = await asyncio.to_thread(self._state.last_folder, workspace / MODELS_FOLDER)
        folder = await self._in_dialog(lambda: self._caps.choose_folder(opened, CHOOSE_FOLDER_TITLE, DROP_INSTEAD, True))
        return _structured({"path": str(folder.resolve()) if folder else None})

    async def _handle_read_library(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        library = await asyncio.to_thread(self._state.library, workspace)
        return _structured(library.model_dump(mode="json"))

    async def _handle_save_pins(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        pins = await asyncio.to_thread(self._state.save_pins, arguments["pins"], workspace / MODELS_FOLDER)
        return _structured(pins.model_dump(mode="json"))

    async def _handle_list_folder(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        page = await asyncio.to_thread(
            self._state.pinned_folder, Path(arguments["path"]), arguments.get("after"), workspace / MODELS_FOLDER
        )
        return _structured(page.model_dump(mode="json"))

    async def _handle_keep_upload(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        kept = await asyncio.to_thread(self._state.keep_upload, arguments["upload"], workspace / MODELS_FOLDER)
        return _structured({"path": str(kept)})

    async def _start(self, arguments: dict[str, Any], mode: ModelMode, workspace: Path) -> CallToolResult:
        """Start a run that shapes, rigs, colors, or details the model in `workspace`, with what the view sent."""
        models = workspace / MODELS_FOLDER
        uploads: list[str] = arguments.get("uploads") or []
        references = [await asyncio.to_thread(staged, upload) for upload in uploads]
        references += await asyncio.to_thread(
            self._model_references, arguments.get("reference_models") or [], workspace
        )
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
        run = await self._starts[mode](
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
        await asyncio.to_thread(self._state.remember_used, self._uploads.sources_for(uploads), models)
        # Cleared only once the run has started, having copied them into the model: a request that is refused is
        # usually sent again, with the same references.
        await self._uploads.clear(uploads)
        if created:
            await asyncio.to_thread(self._state.update, lambda _: {"last_prompt": arguments["prompt"]}, models)
        summary = await asyncio.to_thread(self._summary, run.name, workspace)
        return _structured(summary.model_dump(mode="json"))

    async def _steer(self, arguments: dict[str, Any], workspace: Path) -> CallToolResult:
        uploads: list[str] = arguments.get("uploads") or []
        references = [await asyncio.to_thread(staged, upload) for upload in uploads]
        await asyncio.to_thread(
            self._caps.steer_model, arguments["name"], arguments["message"], workspace, ORIGIN, references
        )
        await asyncio.to_thread(
            self._state.remember_used, self._uploads.sources_for(uploads), workspace / MODELS_FOLDER
        )
        await self._uploads.clear(uploads)
        return _text("Sent; the model's activity shows it once its agent has it.")

    # endregion

    # region: Internal helpers and open_app
    def _for_call(self, arguments: dict[str, Any]) -> Path | None:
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
        self.workspace = self._caps.list_models(workspace).workspace

    def _record(self) -> None:
        if self.workspace is None:
            return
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

    def _rename(self, name: str, new_name: str, workspace: Path) -> ModelSummary:
        self._checks.require_not_checking(name, "renamed", workspace)
        return self._caps.rename_model(name, new_name, workspace)

    def _delete(self, name: str, workspace: Path) -> None:
        self._checks.require_not_checking(name, "deleted", workspace)
        self._caps.delete_model(name, workspace)

    def _move(self, folder: str, new_name: str, workspace: Path) -> str:
        for name in self._inside(folder, workspace):
            self._checks.require_not_checking(name, "moved", workspace)
        return self._caps.move_folder(folder, new_name, workspace)

    def _delete_all(self, folder: str, workspace: Path) -> list[str]:
        for name in self._inside(folder, workspace):
            self._checks.require_not_checking(name, "deleted", workspace)
        return self._caps.delete_folder(folder, workspace)

    def _inside(self, folder: str, workspace: Path) -> list[str]:
        return [
            model.name for model in self._caps.list_models(workspace).models if model.name.startswith(f"{folder}/")
        ]

    async def _in_dialog[Chosen](self, ask: Callable[[], Chosen]) -> Chosen:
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
        files = [await asyncio.to_thread(self._uploads.stage, path) for path in paths]
        return _structured({"files": [file.model_dump(mode="json") for file in files]})

    def _save_step(self, model_id: str, group: str, opened: bool, workspace: Path) -> AppSteps:
        models = {model.id for model in self._caps.list_models(workspace).models}
        with self._lock:
            return save_activity_step(workspace / MODELS_FOLDER, model_id, group, opened, models)

    def _folder(self, folder: str, name: str | None, shown: Path | None) -> Path:
        if folder == "settings":
            return self.settings_path.parent
        if folder == "workspace":
            return _needed(shown)
        if folder == "models":
            return _needed(shown) / MODELS_FOLDER
        if folder == "model-folder" and name is not None:
            listing = self._caps.list_models(_needed(shown))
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
        listing = self._caps.list_models(workspace)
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
        models = {model.name: model for model in self._caps.list_models(workspace).models}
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
            renders = [file for file in files if file.startswith("renders/") and resources.is_image(file)]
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
        elsewhere = self.workspace != Path.cwd().resolve()
        commands = f' Pass `--workspace "{self.workspace}"` to those commands for its models.' if elsewhere else ""
        return _text(
            f"{where} It shows the models in the workspace {self.workspace}. There the user creates models, asks for "
            f"changes, and steers and stops runs themselves. {SEES_THE_APP}{commands}"
        )

    # endregion


def _needed(workspace: Path | None) -> Path:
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
