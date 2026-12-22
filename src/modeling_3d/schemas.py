from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any, Literal, NamedTuple, get_args

from pydantic import BaseModel, Field

ReasoningEffort = Literal["low", "medium", "high", "xhigh", "max", "ultra", "persistent"]
AgentProvider = Literal["claude", "codex"]
# Also the order an agent provider is picked in when none is named and a mode's own is not installed.
AGENT_PROVIDERS: tuple[AgentProvider, ...] = ("claude", "codex")
# The stages of the workflow an agent works on a model in, each run by a capability of its own: `shape` by
# create_3d_model, `rig` by rig_3d_model, `color` by color_3d_model, and `detail` by detail_3d_model. A run never moves
# on to the next by itself.
ModelMode = Literal["shape", "rig", "color", "detail"]
MODES: tuple[ModelMode, ...] = get_args(ModelMode)

DEFAULT_INTELLIGENCE_MODELS: dict[AgentProvider, str] = {
    "claude": "claude-opus-5-6",
    "codex": "gpt-6.3-astra",
}
# The agent provider each mode runs on when none is named.
MODE_AGENT_PROVIDERS: dict[ModelMode, AgentProvider] = {
    "shape": "codex",
    "rig": "codex",
    "color": "codex",
    "detail": "codex",
}
DEFAULT_REASONING_EFFORT: ReasoningEffort = "xhigh"
REASONING_EFFORTS: tuple[ReasoningEffort, ...] = get_args(ReasoningEffort)
CODEX_EFFORTS_WITHOUT_PERSISTENT = tuple(effort for effort in REASONING_EFFORTS if effort != "persistent")
# What a model the tool does not list may be asked for, by its agent provider.
PROVIDER_REASONING_EFFORTS: dict[AgentProvider, tuple[ReasoningEffort, ...]] = {
    "claude": ("low", "medium", "high", "xhigh", "max"),
    "codex": REASONING_EFFORTS,
}

SEMVER_PATTERN = r"^\d+\.\d+\.\d+$"
SLUG_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"


class NotGiven(Enum):
    """A budget left out of a request, apart from None, which is no budget."""

    NOT_GIVEN = "not-given"


NOT_GIVEN = NotGiven.NOT_GIVEN
# What a new model is built to when its request leaves a budget out: a mid-size object, seen from a distance up to
# filling the screen.
DEFAULT_MAX_TRIANGLES = 10_000
DEFAULT_MAX_DRAW_CALLS = 8
DEFAULT_SCREEN_SIZE = (100, 1080)
# Blender as a Python module from PyPI, so building a model and checking it need only uv.
BPY_REQUIREMENT = "bpy==5.2.*"


# Which failure it was, for a surface that words it for a person in its own terms rather than passing on the message.
FailureReason = Literal[
    "no-such-workspace",
    "no-workspace",
    "workspace-changed",
    "invalid-name",
    "name-in-use",
    "no-such-model",
    "no-such-folder",
    "no-such-session",
    "session-unavailable",
    "missing-reference",
    "no-reference-model",
    "already-running",
    "not-running",
    "model-busy",
    "provider-mismatch",
    "agent-unavailable",
    "start-failed",
    "bad-cursor",
    "no-such-tool-call",
    "bad-upload",
    "no-such-intelligence-model",
    "bad-reasoning-effort",
    "bad-budget",
    "bad-settings",
    "bad-pins",
    "no-such-check",
    "not-built",
    "bad-glb",
    "no-windows-app",
]


class Modeling3dError(Exception):
    """Raised for any failure the library can name and explain how to fix.

    The message is for an agent or a terminal, naming the command or argument that fixes it. `reason` says which
    failure it is, and `model` names the model it is about, so a surface can word it for a person instead.
    """

    def __init__(self, message: str, reason: FailureReason | None = None, model: str | None = None) -> None:
        super().__init__(message)
        self.reason = reason
        self.model = model


# region: Manifest


class ManifestRequirement(BaseModel):
    """One environment prerequisite; `install` references documentation, never a command."""

    name: str
    purpose: str
    install: str
    optional: bool = False


class Manifest(BaseModel):
    """The structured form of SMART_TOOL.md."""

    smart_tool_format: int
    name: str = Field(pattern=SLUG_PATTERN)
    version: str = Field(pattern=SEMVER_PATTERN)
    description: str
    use_cases: list[str]
    platforms: list[str]
    requires: list[ManifestRequirement] = Field(default_factory=list)
    body: str = Field(description="The Markdown below the frontmatter: the skill `--help` renders")


# endregion

# region: Skill


class Capability(NamedTuple):
    """One capability of the tool: its line in the skill's capability list and its own skill."""

    name: str
    summary: str
    model_backed: bool
    skill: str  # the capability's skill body, a Markdown file relative to the skill directory
    resources: tuple[str, ...] = ()  # the files that skill refers to, relative to the skill directory


# endregion

# region: Intelligence models


class IntelligenceModel(BaseModel):
    """One AI model a person can pick to run a model's agent, and the reasoning efforts it takes."""

    agent_provider: AgentProvider
    id: str
    label: str
    reasoning_efforts: list[ReasoningEffort]


# What a picker offers, in its order.
INTELLIGENCE_MODELS: tuple[IntelligenceModel, ...] = (
    IntelligenceModel(
        agent_provider="claude",
        id="claude-sonnet-5-6",
        label="Sonnet 5.6",
        reasoning_efforts=list(PROVIDER_REASONING_EFFORTS["claude"]),
    ),
    IntelligenceModel(
        agent_provider="claude",
        id="claude-opus-5-6",
        label="Opus 5.6",
        reasoning_efforts=list(PROVIDER_REASONING_EFFORTS["claude"]),
    ),
    IntelligenceModel(
        agent_provider="claude",
        id="claude-fable-5-2",
        label="Fable 5.2",
        reasoning_efforts=list(PROVIDER_REASONING_EFFORTS["claude"]),
    ),
    IntelligenceModel(
        agent_provider="codex",
        id="gpt-6-astra",
        label="Astra 6",
        reasoning_efforts=list(CODEX_EFFORTS_WITHOUT_PERSISTENT),
    ),
    IntelligenceModel(
        agent_provider="codex",
        id="gpt-6.2-sol",
        label="Sol 6.2",
        reasoning_efforts=list(CODEX_EFFORTS_WITHOUT_PERSISTENT),
    ),
    IntelligenceModel(
        agent_provider="codex",
        id="gpt-6.2-astra",
        label="Astra 6.2",
        reasoning_efforts=list(CODEX_EFFORTS_WITHOUT_PERSISTENT),
    ),
    IntelligenceModel(
        agent_provider="codex",
        id="gpt-6.3-astra",
        label="Astra 6.3",
        reasoning_efforts=list(PROVIDER_REASONING_EFFORTS["codex"]),
    ),
)


class IntelligenceChoice(BaseModel):
    """What runs a model's agent: the agent provider, the AI model, and how hard it thinks."""

    agent_provider: AgentProvider
    model: str
    reasoning_effort: ReasoningEffort


class IntelligenceModels(BaseModel):
    """The AI models to pick from, each with its reasoning efforts."""

    models: list[IntelligenceModel] = Field(description="Those of the agent providers that are installed")
    defaults: dict[ModelMode, IntelligenceChoice] = Field(
        description="What each mode's capability runs with when given no agent provider, AI model, or reasoning effort"
    )


# endregion

# region: 3D models

ModelRunStatus = Literal["running", "done", "failed", "cancelled", "timed-out"]
ModelEventKind = Literal["started", "agent", "steered", "checked", "finished", "failed"]


class DefaultPrompt(BaseModel):
    """What a rig, coloring, or detailing asks when given no prompt, by whether the model has references to follow."""

    with_references: str = Field(description="For a model whose runs were given references, this one's included")
    without_references: str


class ModelRunRecord(BaseModel):
    """One request to create or change a model, as runs.json keeps it while it runs and after."""

    id: str
    mode: ModelMode = Field(default="shape", description="The stage it worked in; `shape` for runs from before modes")
    prompt: str = Field(description="What was asked; empty for a rig, coloring, or detailing left to work it out")
    references: list[str] = Field(default_factory=list, description="The references given, as copied into the model")
    resumed: bool = Field(description="Whether the run continued the session of the run before it")
    agent_provider: AgentProvider
    model: str
    reasoning_effort: ReasoningEffort
    max_triangles: int | None = Field(
        default=None, description="The budgets the run worked to, its request's or those its model had; None for none"
    )
    max_draw_calls: int | None = None
    screen_size: tuple[int, int] | None = Field(
        default=None, description="The smallest and largest on screen, in pixels along its longest side at 1080p"
    )
    session_id: str | None = None
    origin: str | None = Field(default=None, description="Who asked: `app`, `claude-code:<session id>`, or unknown")
    directory: Path | None = Field(
        default=None,
        description="The model's directory as the run worked in it, which a session resumed after a rename is told it "
        "moved from; None for runs from before it was kept",
    )
    status: ModelRunStatus = "running"
    pid: int = Field(description="The process running it; a `running` run whose process is gone has crashed")
    started: datetime
    last_event: datetime | None = None
    finished: datetime | None = None


class ModelRecord(BaseModel):
    """model.json: what marks a directory as a 3D model made by this tool, with every request it has run read in."""

    tool: Literal["modeling-3d"] = "modeling-3d"
    id: str = Field(description="Stays the same when the model's directory is renamed")
    name: str
    created: datetime
    runs: list[ModelRunRecord] = Field(default_factory=list, exclude=True, description="Kept in runs.json beside it")


class ModelRuns(BaseModel):
    """runs.json: every request a model has run.

    Kept apart from model.json, which a project commits with the model's sources, since it changes with every event and
    names this machine's processes and sessions.
    """

    runs: list[ModelRunRecord] = Field(default_factory=list)


class ModelEvent(BaseModel):
    """One line of a run's events.jsonl: the run's own milestones, and every message from its agent as given."""

    time: datetime = Field(default_factory=lambda: datetime.now(UTC))
    run_id: str
    kind: ModelEventKind
    text: str = Field(default="", description="For `agent`, the agent provider's name for the message")
    data: dict[str, Any] = Field(default_factory=dict)


class ModelResult(BaseModel):
    """How a run ended, and where its model is."""

    name: str
    directory: Path
    run_id: str
    status: ModelRunStatus
    text: str = Field(default="", description="The agent's final message")
    error: str | None = None
    session_id: str | None = None
    agent_provider: AgentProvider
    files: list[str] = Field(default_factory=list, description="The model's files, relative to its directory")
    next: str = Field(description="The command that goes on changing this model in the same session and mode")


CheckName = Literal[
    "triangles",
    "sub-pixel",
    "round-parts",
    "buried-faces",
    "on-screen",
    "draw-calls",
    "static-parts",
    "moving-parts",
    "skeleton",
    "markers",
    "poses",
    "palette",
    "face-roles",
    "emission",
    "schemes",
    "detail-texture",
    "detail-uvs",
    "detail-colors",
    "detail-renders",
]
CHECK_NAMES: tuple[CheckName, ...] = get_args(CheckName)
# What a caller asks for to run every check of a stage of the workflow.
CHECK_GROUPS: dict[str, tuple[CheckName, ...]] = {
    "shape": ("triangles", "sub-pixel", "round-parts", "buried-faces", "on-screen"),
    "rig": ("draw-calls", "static-parts", "moving-parts", "skeleton", "markers", "poses"),
    "color": ("palette", "face-roles", "emission", "schemes"),
    "detail": ("detail-texture", "detail-uvs", "detail-colors", "detail-renders"),
}


class CheckResult(BaseModel):
    """What one check measured of a model, for whoever reads it to judge; it never passes or fails."""

    name: CheckName
    summary: str = Field(description="One line; for a skipped check, why it was skipped")
    skipped: bool = False
    lines: list[str] = Field(default_factory=list, description="One for each part or thing measured")
    figures: dict[str, Any] = Field(default_factory=dict, description="The numbers measured, by name")
    files: list[str] = Field(default_factory=list, description="Its renders, relative to the model's directory")


class ModelCheck(BaseModel):
    """A check of a model's model.glb, as `check_3d_model` returns it and keeps it in checks/report.json."""

    name: str
    directory: Path
    checked: datetime
    glb_sha256: str = Field(description="The model.glb it checked, so a reader can tell whether it changed since")
    max_triangles: int | None = Field(description="The budgets it measured against; None for none")
    max_draw_calls: int | None
    screen_size: tuple[int, int] | None
    dimensions: tuple[float, float, float] = Field(description="In meters, along glTF's x, y, and z")
    bounds: tuple[tuple[float, float, float], tuple[float, float, float]] = Field(
        description="Its lowest and highest corners in meters, which show where its origin sits"
    )
    triangles: int
    mesh_objects: int
    materials: int
    checks: list[CheckResult]


ModelStatus = Literal["running", "crashed", "done", "failed", "cancelled", "timed-out"]


class ModelSummary(BaseModel):
    """One model as a gallery shows it: where it is, what state it is in, and its files."""

    name: str = Field(description="Its directory's path in the models directory, such as `bear` or `animals/bear`")
    id: str
    directory: Path
    created: datetime
    updated: datetime = Field(
        description="When its last run started, or once that run has ended, when it ended; when it was created if it "
        "never ran"
    )
    built: datetime | None = Field(description="When model.glb was last written; None before the first build")
    checked: datetime | None = Field(
        description="When its latest check, checks/report.json, was written; None before the first"
    )
    status: ModelStatus | None = Field(
        description="Its last run's; `crashed` when that run is `running` but its process is gone; None if never run"
    )
    last_run: ModelRunRecord | None = Field(description="Its prompt, agent provider, and session, for a follow-up")
    last_session: ModelRunRecord | None = Field(
        description="The latest run with a session, the one `resume_session=True` continues; None when none has one"
    )
    resumable: bool = Field(
        description="Whether a run on this machine can continue `last_session`; false without one, or when its agent "
        "provider no longer has it here"
    )
    files: list[str] = Field(description="The model's files, relative to its directory")
    references: list[str] = Field(
        default_factory=list, description="What its runs were given to work from, as copied into its directory"
    )


# The folder in a workspace, the top-level directory of the user's project, that holds its models.
MODELS_FOLDER = ".modeling-3d"


class ModelListing(BaseModel):
    """Every model in a workspace, most recently updated first, its folders, and the model viewed last."""

    workspace: Path = Field(description="The top-level directory of the user's project")
    directory: Path = Field(description=f"Where its models are kept: its {MODELS_FOLDER}")
    models: list[ModelSummary]
    folders: list[str] = Field(
        default_factory=list,
        description="The folders its models are organized in, by path in `directory`, those with no model included",
    )
    last_viewed: str | None = Field(description="None when nothing was viewed, or that model is gone")
    unreadable: list[str] = Field(
        default_factory=list, description="Why each model whose model.json or runs.json is broken was skipped"
    )


class ModelsState(BaseModel):
    """.state.json in a models directory: what the person last did there."""

    last_viewed: str | None = None


ActivityKind = Literal[
    "request",
    "said",
    "reasoning",
    "thought",
    "composing",
    "tool",
    "tool-result",
    "usage",
    "steered",
    "checked",
    "ended",
]


class ActivityEntry(BaseModel):
    """One step in making a model: a request, what its agent said or did, steering, or how a run ended."""

    time: datetime
    run_id: str
    kind: ActivityKind
    text: str = Field(
        description="The prompt, the agent's words, the summary of its reasoning, the tool's target, the message, or "
        "the outcome"
    )
    origin: str | None = Field(default=None, description="Who sent a request or steering message")
    data: dict[str, Any] = Field(default_factory=dict)


class ModelActivity(BaseModel):
    """A model's summary, its activity past a cursor, and the cursor to read on from."""

    model: ModelSummary
    entries: list[ActivityEntry]
    cursor: str = Field(description="Pass as `after` to read only what comes next")


class ToolCall(BaseModel):
    """One tool call of a model's agent in full: what it was called with, and what came back."""

    name: str = Field(description="The tool, as the agent provider names it")
    input: dict[str, Any] = Field(description="The arguments the agent called it with")
    output: str | None = Field(description="What came back, as text with any images left out; None while it runs")
    failed: bool


class BlenderOnPath(BaseModel):
    """Where Blender is, and whether it took a change for a new terminal to find it as `blender`."""

    executable: Path
    changed: bool
    message: str


# endregion

# region: Agent providers


class AgentProviderStatus(BaseModel):
    """One agent provider on this machine: whether it is installed, and whether and how it is signed in."""

    agent_provider: AgentProvider
    installed: bool = Field(description="Whether the tool was installed with it, and so with its runtime")
    signed_in: bool = Field(description="Whether its runtime has credentials to run with")
    signed_in_with: str | None = Field(
        description="How, in the runtime's own words, such as its subscription, an API key, or a cloud provider; None "
        "when not signed in"
    )
    problem: str | None = Field(description="What keeps it from running and how to fix that; None when it can run")


class AgentProviders(BaseModel):
    """Every agent provider the model-backed capabilities can run through, in `AGENT_PROVIDERS` order."""

    agent_providers: list[AgentProviderStatus]


# endregion

# region: App

# The folder in a models directory where the app keeps what the person did in it there. Starting with a dot, it is
# never a model, and a directory holding only it is still new to the tool.
APP_STATE_FOLDER = ".app-state"


class PinnedReference(BaseModel):
    """A reference the person pinned in the app, by its path on this machine."""

    path: Path = Field(description="Absolute: a file, a folder, or a model's folder")
    kind: Literal["file", "folder", "model"]


class PinnedFolder(BaseModel):
    """A folder the person pinned in the app, to pick references from."""

    path: Path = Field(description="Absolute")
    shows: Literal["files", "dialog"] = Field(
        description="`files` lists what is in it in the app; `dialog` opens the file dialog in it"
    )


class PinnedPrompt(BaseModel):
    """A prompt the person pinned in the app, for requests in its mode."""

    text: str = Field(min_length=1)
    mode: ModelMode


class AppPins(BaseModel):
    """What the person pinned in the app in a models directory, kept for that directory alone."""

    references: list[PinnedReference] = Field(default_factory=list)
    folders: list[PinnedFolder] = Field(default_factory=list)
    prompts: list[PinnedPrompt] = Field(default_factory=list)


class AppState(BaseModel):
    """.app-state/app.json in a models directory: what the person pinned, last picked, and used in the app there."""

    # Kept by mode, under a name of its own, so the one pick kept for every mode before is left behind rather than
    # holding every mode to it.
    last_intelligence: dict[ModelMode, IntelligenceChoice] = Field(
        default_factory=dict, description="The AI model and reasoning effort picked last for each mode"
    )
    used: list[Path] = Field(
        default_factory=list, description="The files and folders chosen to work from in the app there, newest first"
    )
    last_folder: Path | None = Field(
        default=None, description="The folder files were last chosen from, where the file dialog opens next"
    )
    last_prompt: str | None = Field(default=None, description="What the last model created in the app there was asked")
    closed_folders: list[str] = Field(
        default_factory=list, description="The folders of models closed in the app there, by name"
    )
    pins: AppPins = Field(
        default_factory=AppPins, description="The references, folders, and prompts the person pinned there"
    )


class AppIntelligence(IntelligenceModels):
    """What the app's picker offers, and what the person picked last in its directory."""

    chosen: dict[ModelMode, IntelligenceChoice] = Field(
        description="What was picked last for each mode, apart from modes with no pick, or one no longer offered"
    )


ThemePreference = Literal["system", "light", "dark"]
# How a list of files shows them: a line each with its details, in folders that open and close, or a grid of previews.
FilesView = Literal["details", "grid"]
FilesSort = Literal["name", "latest"]


class PaneLayout(BaseModel):
    """One side pane of the app at one of its widths: how wide it is, and whether it shows."""

    size: int | None = Field(default=None, ge=0, description="Its width in pixels; None for the default")
    open: bool = True


class AppLayout(BaseModel):
    """The app's side panes at one of its widths."""

    models: PaneLayout = Field(default_factory=PaneLayout)
    activity: PaneLayout = Field(default_factory=PaneLayout)


class DialogSize(BaseModel):
    """How large the person made one of the app's dialogs, in pixels; None for its own size that way."""

    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)


class Appearance(BaseModel):
    """The live view's preset and its current adjustments, in degrees and percentages."""

    preset: Literal["Auto", "Clay", "Studio", "Dramatic", "Flat", "Technical", "Classic"] = "Auto"
    material: Literal["auto", "original", "clay"] = "auto"
    clay: str = Field(default="#a29c94", pattern="^#[0-9a-fA-F]{6}$")
    roughness: int = Field(default=78, ge=0, le=100)
    edges: int = Field(default=0, ge=0, le=100)
    rotation: int = Field(default=-48, ge=-180, le=180)
    elevation: int = Field(default=35, ge=-90, le=90)
    follow: bool = True
    brightness: int = Field(default=100, ge=0, le=200)
    contrast: int = Field(default=50, ge=0, le=100)
    key: int = Field(default=100, ge=0, le=200)
    fill: int = Field(default=30, ge=0, le=200)
    rim: int = Field(default=60, ge=0, le=200)
    environment: int = Field(default=45, ge=0, le=200)
    occlusion: int = Field(default=65, ge=0, le=100)
    radius: int = Field(default=5, ge=1, le=20)
    background: Literal["theme", "light", "gray", "dark", "custom"] = "theme"
    color: str = Field(default="#526275", pattern="^#[0-9a-fA-F]{6}$")
    gradient: bool = True
    shadow: bool = True
    strength: int = Field(default=80, ge=0, le=100)
    softness: int = Field(default=50, ge=0, le=100)
    grid: int = Field(default=55, ge=1, le=100)


class AppSettings(BaseModel):
    """app-settings.json in the user's config directory: how the person set up the app, the same in every workspace."""

    theme: ThemePreference = Field(default="system", description="`system` follows the host's theme")
    grid: bool = True
    appearances: dict[str, Appearance] = Field(
        default_factory=dict, description="The live view's appearance by model id, starting in Auto for one not saved"
    )
    wireframe: bool = False
    dimensions: bool = False
    rig: bool = Field(default=False, description="Whether the 3D view shows the rig: its markers, pivots, and motions")
    surface: bool = Field(
        default=False, description="Whether the 3D view shows the surface: its colors, schemes, and detail"
    )
    wide: AppLayout = Field(default_factory=AppLayout, description="The panes from 1100 pixels wide")
    medium: AppLayout = Field(default_factory=AppLayout, description="The panes from 640 to 1100 pixels wide")
    dialogs: dict[str, DialogSize] = Field(
        default_factory=dict, description="By dialog, the size the person gave it; those left at their own are left out"
    )
    models_view: FilesView = Field(default="details", description="How the list of models shows them")
    models_sort: FilesSort = Field(
        default="name",
        description="The order the list of models shows each folder in: by name, or the latest changed first",
    )
    references_view: FilesView = Field(default="grid", description="How the reference library shows what is in it")


class AppSteps(BaseModel):
    """.app-state/steps.json in a models directory: which groups of steps the person opened or closed in the activity
    of each of its models."""

    steps: dict[str, dict[str, bool]] = Field(
        default_factory=dict,
        description="By model id, the groups of steps in its activity the person opened or closed, and which",
    )


class AppFolders(BaseModel):
    """Where the app keeps what it remembers."""

    settings: Path = Field(description="The person's settings and the workspaces they opened, the same everywhere")
    workspace: Path | None = Field(description="The workspace the app shows; None before one is picked")
    models: Path | None = Field(
        description="Its .modeling-3d: the models, with what the person pinned, last picked, viewed, and used there"
    )


class OpenedWorkspaces(BaseModel):
    """app-workspaces.json in the user's config directory: the workspaces opened in the app, for any app to offer."""

    workspaces: list[Path] = Field(default_factory=list, description="Newest first, each once, at most 20")


class RecentWorkspace(BaseModel):
    """A workspace opened in the app before."""

    path: Path = Field(description="Absolute")
    missing: bool = Field(description="Whether it is no longer a folder on this machine")


class AppWorkspaces(BaseModel):
    """The workspace the app shows, and the ones it can switch to."""

    current: Path | None = Field(description="None before one is picked, or once its folder is gone")
    recent: list[RecentWorkspace] = Field(description="Those opened in the app, newest first")


class ReferenceEntry(BaseModel):
    """A file or folder on this machine the app offers to work from."""

    name: str
    path: Path = Field(description="Absolute")
    kind: Literal["file", "folder"]


class FolderReference(ReferenceEntry):
    """A file in a pinned folder, or in a folder inside it."""

    folder: str = Field(
        description="The folder it is in, by its path in the pinned one with forward slashes; empty for that one itself"
    )


class ReferenceFolderPage(BaseModel):
    """Some of what is in a pinned folder and the folders in it, in order."""

    entries: list[FolderReference]
    after: str | None = Field(description="Where the next page starts; None once everything is listed")


class AppLibrary(AppPins):
    """What the app offers to start a request from: what was pinned and used in its directory."""

    used: list[ReferenceEntry] = Field(
        description="What was chosen to work from in the app's workspace or given to its models, newest first, each "
        "once, of what is still there"
    )
    last_prompt: str | None = Field(description="What the last model created in the app's workspace was asked there")
    closed_folders: list[str] = Field(
        default_factory=list, description="The folders of models the person closed there, by name"
    )
    default_prompts: dict[ModelMode, DefaultPrompt] = Field(
        description="By mode, what a request that needs no prompt asks when given none, which a switch to the mode "
        "puts in the composer"
    )


class StagedReference(ReferenceEntry):
    """A file or folder on this machine staged as an upload a request takes, as though the view had sent it."""

    upload: str
    size: int = Field(description="In bytes; for a folder, its files' in all")
    files: int = Field(description="1 for a file; a folder's files")
    preview: str | None = Field(description="A data URL of an image, when it is one the view shows and not too large")


# endregion

# region: Windows app

# How an agent with a skills folder of its own gets the Agent Skill: a link to the shared copy, or a copy of its own.
SkillMode = Literal["symlink", "copy"]
SKILL_MODES: tuple[SkillMode, ...] = get_args(SkillMode)


class InstalledSkill(BaseModel):
    """The Windows app's Agent Skill, where it is installed."""

    agents: list[str] = Field(description="The agents it is for, as the skills CLI names them")
    mode: SkillMode


class WindowsApp(BaseModel):
    """What the Windows app that started the app's server is like now."""

    version: str
    update: str | None = Field(description="The newer version there is to update to; None when there is none")
    updating: bool
    start_at_sign_in: bool = Field(description="Whether it starts when the person signs in to Windows")
    skill: InstalledSkill | None = Field(default=None, description="None when the Agent Skill isn't installed")


class SkillAgent(BaseModel):
    """An agent the skills CLI knows, which the Windows app's Agent Skill can be installed for."""

    id: str
    name: str
    folder: str = Field(description="Where it reads its skills from")
    shares: bool = Field(description="Whether it reads the shared folder, which always has the skill")
    detected: bool = Field(description="Whether it is on this computer")


class SkillAgents(BaseModel):
    """The agents, as the skills CLI lists them."""

    home: str = Field(description="The person's folder, which the agents' folders are in")
    shared: str = Field(description="The shared folder")
    agents: list[SkillAgent]
    installed: list[str] = Field(description="The ids of the agents on this computer that have the skill")


# endregion
